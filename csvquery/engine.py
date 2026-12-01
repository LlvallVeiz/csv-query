"""Query execution engine.

Pipeline: load CSVs -> hash join -> WHERE -> GROUP BY / aggregates ->
HAVING -> projection -> ORDER BY -> LIMIT.

Rows are plain dicts keyed by qualified column name (``"label.col"``).
Bare column references are resolved against the loaded tables; a bare
name that exists in more than one table is ambiguous and must be
qualified. ``NULL`` (Python ``None``) follows SQL-ish rules: any
comparison involving NULL is false (use ``IS NULL`` to test for it),
and aggregates skip NULLs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import parser as P
from .loader import Table, load_csv


class QueryError(Exception):
    """Raised for semantic errors: unknown/ambiguous columns, type errors."""


@dataclass
class Result:
    """A finished query result: column names plus rows of values."""

    columns: list[str]
    rows: list[list[object]] = field(default_factory=list)

    def as_dicts(self) -> list[dict[str, object]]:
        return [dict(zip(self.columns, row)) for row in self.rows]


# ------------------------------------------------------------------ helpers

def _like_regex(pattern: str) -> re.Pattern:
    """Translate a SQL LIKE pattern (% and _) into a regex."""
    parts = []
    for ch in pattern:
        if ch == "%":
            parts.append(".*")
        elif ch == "_":
            parts.append(".")
        else:
            parts.append(re.escape(ch))
    return re.compile("^" + "".join(parts) + "$", re.DOTALL)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _compare(op: str, left: object, right: object) -> bool:
    """SQL comparison; NULL on either side is never true."""
    if left is None or right is None:
        return False
    if op in ("<", "<=", ">", ">="):
        if _is_number(left) != _is_number(right):
            raise QueryError(
                f"cannot compare {type(left).__name__} with "
                f"{type(right).__name__} using '{op}'")
        try:
            result = {"<": left < right, "<=": left <= right,
                      ">": left > right, ">=": left >= right}[op]
        except TypeError as exc:
            raise QueryError(
                f"cannot compare {left!r} with {right!r} using '{op}'") from exc
        return bool(result)
    if op == "=":
        return left == right
    if op in ("!=", "<>"):
        return left != right
    raise QueryError(f"unknown comparison operator {op!r}")


def _contains_aggregate(node: object) -> bool:
    if isinstance(node, P.Aggregate):
        return True
    if isinstance(node, P.Binary):
        return _contains_aggregate(node.left) or _contains_aggregate(node.right)
    if isinstance(node, P.UnaryNot):
        return _contains_aggregate(node.expr)
    if isinstance(node, (P.IsNull,)):
        return _contains_aggregate(node.expr)
    if isinstance(node, P.InList):
        return _contains_aggregate(node.expr)
    if isinstance(node, P.Like):
        return _contains_aggregate(node.expr)
    return False


# ------------------------------------------------------------------- engine

class Engine:
    def __init__(self):
        self.tables: list[Table] = []
        # bare column name -> list of qualified keys "label.col"
        self._bare_index: dict[str, list[str]] = {}

    # -- loading -------------------------------------------------------
    def _load(self, ref: P.TableRef) -> Table:
        table = load_csv(ref.filename, label=ref.label)
        return table

    def _register(self, table: Table) -> None:
        for col in table.columns:
            key = f"{table.label}.{col}"
            self._bare_index.setdefault(col, []).append(key)

    # -- column resolution ---------------------------------------------
    def resolve(self, col: P.Column) -> str:
        """Map a column reference to its qualified key, or raise."""
        if col.table:
            key = f"{col.table}.{col.name}"
            for table in self.tables:
                if table.label == col.table:
                    if col.name in table.columns:
                        return key
                    raise QueryError(
                        f"unknown column '{col}' (table '{col.table}' has no "
                        f"column '{col.name}')")
            raise QueryError(f"unknown table '{col.table}'")
        candidates = self._bare_index.get(col.name, [])
        if not candidates:
            raise QueryError(f"unknown column '{col.name}'")
        if len(candidates) > 1:
            qualified = ", ".join(candidates)
            raise QueryError(
                f"ambiguous column '{col.name}' — qualify it: {qualified}")
        return candidates[0]

    # -- expression evaluation -----------------------------------------
    def eval_expr(self, node, row: dict, group_rows: list[dict] | None = None):
        if isinstance(node, P.Literal):
            return node.value
        if isinstance(node, P.Column):
            if group_rows is not None and node not in self._group_keys:
                raise QueryError(
                    f"column '{node}' must appear in GROUP BY or be inside "
                    f"an aggregate function")
            return row[self.resolve(node)]
        if isinstance(node, P.Aggregate):
            if group_rows is None:
                raise QueryError(
                    f"aggregate {node} used outside GROUP BY / aggregate query")
            return self._eval_aggregate(node, group_rows)
        if isinstance(node, P.UnaryNot):
            value = self.eval_expr(node.expr, row, group_rows)
            return None if value is None else (not value)
        if isinstance(node, P.IsNull):
            value = self.eval_expr(node.expr, row, group_rows)
            return (value is not None) if node.negated else (value is None)
        if isinstance(node, P.InList):
            value = self.eval_expr(node.expr, row, group_rows)
            if value is None:
                return False
            found = any(value == item for item in node.values)
            return (not found) if node.negated else found
        if isinstance(node, P.Like):
            value = self.eval_expr(node.expr, row, group_rows)
            if value is None:
                return False
            matched = _like_regex(node.pattern).match(str(value)) is not None
            return (not matched) if node.negated else matched
        if isinstance(node, P.Binary):
            if node.op == "AND":
                left = self.eval_expr(node.left, row, group_rows)
                if left is False:
                    return False
                right = self.eval_expr(node.right, row, group_rows)
                if right is False:
                    return False
                if left is None or right is None:
                    return None
                return True
            if node.op == "OR":
                left = self.eval_expr(node.left, row, group_rows)
                if left is True:
                    return True
                right = self.eval_expr(node.right, row, group_rows)
                if right is True:
                    return True
                if left is None or right is None:
                    return None
                return False
            left = self.eval_expr(node.left, row, group_rows)
            right = self.eval_expr(node.right, row, group_rows)
            return _compare(node.op, left, right)
        raise QueryError(f"unsupported expression {node!r}")

    def _eval_aggregate(self, node: P.Aggregate, group_rows: list[dict]):
        func = node.func
        if func == "COUNT" and node.arg == "*":
            return len(group_rows)
        key = self.resolve(node.arg)  # type: ignore[arg-type]
        values = [row[key] for row in group_rows]
        non_null = [v for v in values if v is not None]
        if func == "COUNT":
            return len(non_null)
        if not non_null:
            return None
        if func in ("SUM", "AVG"):
            for v in non_null:
                if not _is_number(v):
                    raise QueryError(
                        f"{func}() requires numeric values, but column "
                        f"'{node.arg}' contains {v!r}")
            total = sum(non_null)
            return total / len(non_null) if func == "AVG" else total
        if func == "MIN":
            return min(non_null)
        if func == "MAX":
            return max(non_null)
        raise QueryError(f"unknown aggregate function {func!r}")

    # -- main entry point ----------------------------------------------
    def execute(self, query: P.Query) -> Result:
        self.tables = []
        self._bare_index = {}
        self._group_keys: set[P.Column] = set(query.group_by)

        from_table = self._load(query.from_table)
        self.tables.append(from_table)
        self._register(from_table)

        # Build combined rows, keyed by "label.col".
        rows: list[dict] = []
        for raw in from_table.rows:
            rows.append({f"{from_table.label}.{c}": v
                         for c, v in raw.items()})

        if query.join:
            join_table = self._load(query.join.table)
            if join_table.label == from_table.label:
                raise QueryError(
                    f"table label '{join_table.label}' is used twice — "
                    f"give the joined table an alias")
            self.tables.append(join_table)
            self._register(join_table)
            left_key = self.resolve(query.join.left)
            right_key = self.resolve(query.join.right)
            # Hash join: index the right (joined) table on its key.
            index: dict[object, list[dict]] = {}
            for raw in join_table.rows:
                key_value = raw[query.join.right.name]
                index.setdefault(key_value, []).append(raw)
            joined: list[dict] = []
            for row in rows:
                matches = index.get(row[left_key])
                if matches is None:
                    continue  # inner join drops non-matching rows
                for raw in matches:
                    merged = dict(row)
                    merged.update({f"{join_table.label}.{c}": v
                                   for c, v in raw.items()})
                    joined.append(merged)
            rows = joined

        # WHERE
        if query.where is not None:
            rows = [r for r in rows
                    if self.eval_expr(query.where, r) is True]

        has_aggregates = (
            any(_contains_aggregate(item.expr) for item in query.select)
            or (query.having is not None
                and _contains_aggregate(query.having)))
        if query.select_star and has_aggregates:
            raise QueryError("SELECT * cannot be combined with aggregates")

        # GROUP BY / aggregates
        if query.group_by or has_aggregates:
            groups: dict[tuple, list[dict]] = {}
            order: list[tuple] = []
            for row in rows:
                key = tuple(row[self.resolve(c)] for c in query.group_by)
                if key not in groups:
                    groups[key] = []
                    order.append(key)
                groups[key].append(row)
            if not rows and not query.group_by:
                # Aggregate over an empty set still yields one row
                # (e.g. COUNT(*) = 0).
                groups[()] = []
                order.append(())
            grouped_rows: list[tuple[list[dict], dict]] = []
            for key in order:
                group = groups[key]
                representative = group[0] if group else {
                    f"{t.label}.{c}": None
                    for t in self.tables for c in t.columns}
                grouped_rows.append((group, representative))
            # HAVING (evaluated per group, aggregates allowed)
            if query.having is not None:
                grouped_rows = [
                    (g, rep) for g, rep in grouped_rows
                    if self.eval_expr(query.having, rep, g) is True]
            out_columns, out_rows = self._project_aggregate(
                query, grouped_rows)
            # ORDER BY for aggregate queries can only reference selected
            # columns / aliases, so it sorts the projected output.
            if query.order_by:
                out_rows = self._sort_projected(query, out_columns, out_rows)
        else:
            # ORDER BY on a plain (non-aggregate) query may reference any
            # column, even one not in the SELECT list: sort the raw rows
            # first, except for keys that are SELECT aliases, which can
            # only be resolved after projection.
            alias_names = {item.output_name() for item in query.select}
            pre = [it for it in query.order_by
                   if isinstance(it.column, P.Aggregate)
                   or not (it.column.table is None
                           and it.column.name in alias_names)]
            post = [it for it in query.order_by if it not in pre]
            if pre:
                rows = self._sort_raw(pre, rows)
            out_columns, out_rows = self._project_rows(query, rows)
            if post:
                out_rows = self._sort_projected(query, out_columns,
                                                out_rows, only=post)

        # LIMIT
        if query.limit is not None:
            out_rows = out_rows[:query.limit]

        return Result(out_columns, out_rows)

    # -- projection ------------------------------------------------------
    def _project_rows(self, query: P.Query, rows: list[dict]):
        if query.select_star:
            columns = self._star_columns()
            out_rows = [[row[key] for key in columns] for row in rows]
            display = [self._display_name(key) for key in columns]
            return display, out_rows
        columns = [item.output_name() for item in query.select]
        out_rows = []
        for row in rows:
            out_rows.append([self.eval_expr(item.expr, row)
                             for item in query.select])
        return columns, out_rows

    def _project_aggregate(self, query: P.Query, grouped_rows):
        columns = [item.output_name() for item in query.select]
        out_rows = []
        for group, representative in grouped_rows:
            out_rows.append([self.eval_expr(item.expr, representative, group)
                             for item in query.select])
        return columns, out_rows

    def _star_columns(self) -> list[str]:
        keys = []
        for table in self.tables:
            keys.extend(f"{table.label}.{c}" for c in table.columns)
        return keys

    def _display_name(self, qualified_key: str) -> str:
        bare = qualified_key.split(".", 1)[1]
        if len(self._bare_index.get(bare, [])) > 1:
            return qualified_key  # ambiguous: keep the qualifier
        return bare

    # -- sorting ---------------------------------------------------------
    @staticmethod
    def _sort_keyed(pairs, rows):
        """Stable multi-key sort of *rows* by *pairs* of (key_fn, desc).

        NULLs always sort last, in either direction. ``list.sort`` with
        ``reverse=True`` keeps equal elements in their original order,
        so applying keys last-to-first gives correct multi-key order.
        """
        for key_fn, descending in reversed(pairs):
            nulls = [r for r in rows if key_fn(r) is None]
            non_null = [r for r in rows if key_fn(r) is not None]
            non_null.sort(key=key_fn, reverse=descending)
            rows = non_null + nulls
        return rows

    def _sort_raw(self, items: list[P.OrderItem], rows: list[dict]):
        pairs = []
        for item in items:
            if isinstance(item.column, P.Aggregate):
                raise QueryError(
                    f"ORDER BY {item.column} requires a GROUP BY or "
                    f"aggregate query")
            key = self.resolve(item.column)
            pairs.append((lambda r, k=key: r[k], item.descending))
        return self._sort_keyed(pairs, rows)

    def _sort_projected(self, query: P.Query, out_columns, out_rows,
                        only: list[P.OrderItem] | None = None):
        items = only if only is not None else query.order_by
        alias_map = {item.output_name(): i
                     for i, item in enumerate(query.select)}
        pairs = []
        for item in items:
            if isinstance(item.column, P.Aggregate):
                # ORDER BY COUNT(*) etc.: match the aggregate's output name.
                name = str(item.column)
                if name not in out_columns:
                    raise QueryError(
                        f"ORDER BY {name} is not in the SELECT list — "
                        f"order by a selected column or alias")
                index = out_columns.index(name)
            else:
                name = item.column.name
                if item.column.table is None and name in alias_map:
                    index = alias_map[name]
                elif item.column.table is None and name in out_columns:
                    index = out_columns.index(name)
                else:
                    raise QueryError(
                        f"ORDER BY column '{item.column}' is not in the "
                        f"SELECT list — order by a selected column or alias")
            pairs.append((lambda r, i=index: r[i], item.descending))
        return self._sort_keyed(pairs, out_rows)


def run_query(source: str) -> Result:
    """Parse and execute *source*, returning a :class:`Result`."""
    query = P.parse(source)
    return Engine().execute(query)
