"""Recursive-descent parser for the csv-query SQL subset.

Grammar (keywords case-insensitive)::

    query      := SELECT select_list FROM table_ref
                  [JOIN table_ref ON column_ref = column_ref]
                  [WHERE expr] [GROUP BY column_ref [, ...]]
                  [HAVING expr] [ORDER BY order_item [, ...]] [LIMIT n]
    select_list:= * | select_item [, select_item ...]
    select_item:= expr [AS alias]
    table_ref  := filename [AS alias] | filename alias
    order_item := column_ref [ASC | DESC] | alias [ASC | DESC]
    expr       := or_expr
    or_expr    := and_expr (OR and_expr)*
    and_expr   := not_expr (AND not_expr)*
    not_expr   := NOT not_expr | predicate
    predicate  := primary [comp_op primary
                          | [NOT] IN '(' literal [, ...] ')'
                          | [NOT] LIKE string
                          | IS [NOT] NULL]
    primary    := literal | column_ref | aggregate | '(' expr ')'
    aggregate  := COUNT '(' '*' | column_ref ')' | SUM|AVG|MIN|MAX '(' column_ref ')'
    column_ref := [table '.'] column
    literal    := NUMBER | STRING | NULL

Only a subset of SQL is supported on purpose: no arithmetic, no
subqueries, no UNION, one optional JOIN, equality join keys only.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .lexer import KEYWORDS, LexError, Token, tokenize


class ParseError(Exception):
    """Raised when the query text is not a valid query."""


# ---------------------------------------------------------------- AST nodes

@dataclass(frozen=True)
class Literal:
    value: object


@dataclass(frozen=True)
class Column:
    table: str | None   # table alias/name, or None for a bare reference
    name: str

    def __str__(self) -> str:
        return f"{self.table}.{self.name}" if self.table else self.name


@dataclass(frozen=True)
class Aggregate:
    func: str           # COUNT, SUM, AVG, MIN, MAX
    arg: Column | str   # Column, or "*" for COUNT(*)

    def __str__(self) -> str:
        return f"{self.func}({self.arg})"


@dataclass(frozen=True)
class Binary:
    op: str             # AND, OR, =, !=, <, <=, >, >=
    left: object
    right: object


@dataclass(frozen=True)
class UnaryNot:
    expr: object


@dataclass(frozen=True)
class IsNull:
    expr: object
    negated: bool = False


@dataclass(frozen=True)
class InList:
    expr: object
    values: tuple
    negated: bool = False


@dataclass(frozen=True)
class Like:
    expr: object
    pattern: str
    negated: bool = False


@dataclass(frozen=True)
class SelectItem:
    expr: object        # Column, Aggregate, or Literal (rare)
    alias: str | None = None

    def output_name(self) -> str:
        if self.alias:
            return self.alias
        if isinstance(self.expr, Column):
            return self.expr.name
        return str(self.expr)


@dataclass(frozen=True)
class TableRef:
    filename: str
    alias: str | None = None

    @property
    def label(self) -> str:
        """Name used to qualify columns: the alias, else the file stem."""
        if self.alias:
            return self.alias
        stem = self.filename.rsplit("/", 1)[-1]
        return stem[:-4] if stem.lower().endswith(".csv") else stem


@dataclass(frozen=True)
class Join:
    table: TableRef
    left: Column
    right: Column


@dataclass(frozen=True)
class OrderItem:
    column: Column | Aggregate
    descending: bool = False


@dataclass
class Query:
    select: list[SelectItem] = field(default_factory=list)
    select_star: bool = False
    from_table: TableRef | None = None
    join: Join | None = None
    where: object | None = None
    group_by: list[Column] = field(default_factory=list)
    having: object | None = None
    order_by: list[OrderItem] = field(default_factory=list)
    limit: int | None = None


# ------------------------------------------------------------------- parser

class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    # -- token helpers -------------------------------------------------
    def peek(self) -> Token:
        return self.tokens[self.pos]

    def next(self) -> Token:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def at(self, kind: str) -> bool:
        return self.peek().kind == kind

    def accept(self, kind: str) -> Token | None:
        if self.at(kind):
            return self.next()
        return None

    def expect(self, kind: str, what: str | None = None) -> Token:
        if not self.at(kind):
            tok = self.peek()
            raise ParseError(
                f"expected {what or kind} but found {tok.value!r} "
                f"at offset {tok.pos}")
        return self.next()

    def expect_keyword(self, keyword: str) -> Token:
        return self.expect(keyword, f"keyword {keyword}")

    # -- top level -----------------------------------------------------
    def parse_query(self) -> Query:
        q = Query()
        self.expect_keyword("SELECT")
        if self.accept("STAR"):
            q.select_star = True
        else:
            q.select.append(self.parse_select_item())
            while self.accept("COMMA"):
                q.select.append(self.parse_select_item())
        self.expect_keyword("FROM")
        q.from_table = self.parse_table_ref()
        if self.accept("JOIN"):
            join_table = self.parse_table_ref()
            self.expect_keyword("ON")
            left = self.parse_column()
            op = self.expect("OP", "comparison operator")
            if op.value != "=":
                raise ParseError(
                    f"JOIN condition must use '=', found {op.value!r} "
                    f"at offset {op.pos}")
            right = self.parse_column()
            q.join = Join(join_table, left, right)
        if self.accept("WHERE"):
            q.where = self.parse_expr()
        if self.accept("GROUP"):
            self.expect_keyword("BY")
            q.group_by.append(self.parse_column())
            while self.accept("COMMA"):
                q.group_by.append(self.parse_column())
        if self.accept("HAVING"):
            q.having = self.parse_expr()
        if self.accept("ORDER"):
            self.expect_keyword("BY")
            q.order_by.append(self.parse_order_item())
            while self.accept("COMMA"):
                q.order_by.append(self.parse_order_item())
        if self.accept("LIMIT"):
            tok = self.expect("NUMBER", "integer LIMIT")
            if not isinstance(tok.value, int) or tok.value < 0:
                raise ParseError(
                    f"LIMIT must be a non-negative integer, got {tok.value!r}")
            q.limit = tok.value
        self.expect("EOF", "end of query")
        return q

    def parse_select_item(self) -> SelectItem:
        expr = self.parse_expr()
        alias = None
        if self.accept("AS"):
            alias = self.expect("IDENT", "alias").value
        elif self.at("IDENT"):
            # Bare alias, e.g. SELECT salary s FROM ...
            alias = self.next().value
        return SelectItem(expr, alias)

    def parse_table_ref(self) -> TableRef:
        tok = self.expect("IDENT", "table filename")
        filename = str(tok.value)
        alias = None
        if self.accept("AS"):
            alias = self.expect("IDENT", "table alias").value
        elif self.at("IDENT"):
            alias = self.next().value
        return TableRef(filename, alias)

    def parse_order_item(self) -> OrderItem:
        if self.peek().kind in ("COUNT", "SUM", "AVG", "MIN", "MAX"):
            col: Column | Aggregate = self.parse_aggregate()
        else:
            col = self.parse_column()
        descending = False
        if self.accept("DESC"):
            descending = True
        else:
            self.accept("ASC")
        return OrderItem(col, descending)

    # -- expressions ---------------------------------------------------
    def parse_expr(self):
        return self.parse_or()

    def parse_or(self):
        node = self.parse_and()
        while self.accept("OR"):
            node = Binary("OR", node, self.parse_and())
        return node

    def parse_and(self):
        node = self.parse_not()
        while self.accept("AND"):
            node = Binary("AND", node, self.parse_not())
        return node

    def parse_not(self):
        if self.accept("NOT"):
            return UnaryNot(self.parse_not())
        return self.parse_predicate()

    def parse_predicate(self):
        node = self.parse_primary()
        # IS [NOT] NULL
        if self.accept("IS"):
            negated = bool(self.accept("NOT"))
            self.expect_keyword("NULL")
            return IsNull(node, negated)
        # [NOT] IN (list)
        negated = bool(self.accept("NOT"))
        if self.accept("IN"):
            self.expect("LPAREN", "'(' after IN")
            values = [self.parse_literal_value()]
            while self.accept("COMMA"):
                values.append(self.parse_literal_value())
            self.expect("RPAREN", "')' after IN list")
            return InList(node, tuple(values), negated)
        if self.accept("LIKE"):
            tok = self.expect("STRING", "LIKE pattern string")
            return Like(node, str(tok.value), negated)
        if negated:
            tok = self.peek()
            raise ParseError(
                f"NOT must be followed by IN or LIKE, found {tok.value!r} "
                f"at offset {tok.pos}")
        if self.at("OP"):
            op = self.next().value
            return Binary(op, node, self.parse_primary())
        return node

    def parse_literal_value(self):
        tok = self.next()
        if tok.kind == "NUMBER":
            return tok.value
        if tok.kind == "STRING":
            return tok.value
        if tok.kind == "NULL":
            return None
        raise ParseError(
            f"expected a literal value but found {tok.value!r} "
            f"at offset {tok.pos}")

    def parse_primary(self):
        tok = self.peek()
        if tok.kind == "LPAREN":
            self.next()
            node = self.parse_expr()
            self.expect("RPAREN", "')'")
            return node
        if tok.kind in ("COUNT", "SUM", "AVG", "MIN", "MAX"):
            return self.parse_aggregate()
        if tok.kind == "NUMBER":
            self.next()
            return Literal(tok.value)
        if tok.kind == "STRING":
            self.next()
            return Literal(tok.value)
        if tok.kind == "NULL":
            self.next()
            return Literal(None)
        if tok.kind == "IDENT":
            return self.parse_column()
        raise ParseError(
            f"unexpected token {tok.value!r} at offset {tok.pos}")

    def parse_aggregate(self) -> Aggregate:
        func = self.next().kind
        self.expect("LPAREN", "'(' after aggregate function")
        if func == "COUNT" and self.accept("STAR"):
            arg: Column | str = "*"
        else:
            arg = self.parse_column()
        self.expect("RPAREN", "')' after aggregate argument")
        return Aggregate(func, arg)

    def parse_column(self) -> Column:
        first = self.expect("IDENT", "column name").value
        first = str(first)
        if "." in first:
            # Lexer kept "table.column" as one token.
            table, name = first.split(".", 1)
            return Column(table, name)
        if self.accept("DOT"):
            # Spaced form: table . column
            second = self.expect("IDENT", "column name after '.'").value
            return Column(first, str(second))
        return Column(None, first)


def parse(source: str) -> Query:
    """Tokenize and parse *source* into a :class:`Query`.

    Raises :class:`LexError` or :class:`ParseError` with a human-readable
    message on invalid input.
    """
    if not source or not source.strip():
        raise ParseError("empty query")
    try:
        tokens = tokenize(source)
    except LexError:
        raise
    return Parser(tokens).parse_query()


__all__ = [
    "KEYWORDS", "ParseError", "Literal", "Column", "Aggregate", "Binary",
    "UnaryNot", "IsNull", "InList", "Like", "SelectItem", "TableRef",
    "Join", "OrderItem", "Query", "Parser", "parse",
]
