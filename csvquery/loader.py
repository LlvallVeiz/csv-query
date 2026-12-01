"""CSV loading with per-column type inference.

Each column is inspected across all rows and given one type:

* ``int``    — every non-empty value parses as an integer
* ``float``  — every non-empty value parses as a number (at least one float)
* ``str``    — anything else (mixed content, dates, names, ...)

Empty cells become ``None`` (SQL NULL). A header row is required; a
file with no header or no data rows is rejected with a clear error.
"""

from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field


class LoadError(Exception):
    """Raised when a CSV file cannot be loaded (missing, malformed)."""


@dataclass
class Table:
    """An in-memory CSV table: typed rows plus schema metadata."""

    label: str                      # table label used to qualify columns
    filename: str
    columns: list[str]              # header names, in file order
    types: dict[str, type]          # inferred Python type per column
    rows: list[dict[str, object]] = field(default_factory=list)
    # Rows keyed by qualified name "label.column" (plus bare "column"
    # when it is unambiguous across the tables of a query) are built
    # by the engine; here rows use the plain header names.

    def __len__(self) -> int:
        return len(self.rows)


def _infer_type(values: list[str]) -> type:
    non_empty = [v for v in values if v != ""]
    if not non_empty:
        return str
    try:
        for v in non_empty:
            int(v)
        return int
    except ValueError:
        pass
    try:
        for v in non_empty:
            float(v)
        return float
    except ValueError:
        pass
    return str


def _convert(raw: str, typ: type):
    if raw == "":
        return None
    if typ is int:
        return int(raw)
    if typ is float:
        return float(raw)
    return raw


def load_csv(path: str, label: str | None = None) -> Table:
    """Read *path* and return a typed :class:`Table`.

    Raises :class:`LoadError` if the file is missing, unreadable,
    has no header row, or has no data rows.
    """
    if not os.path.isfile(path):
        raise LoadError(f"file not found: {path}")
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            try:
                header = next(reader)
            except StopIteration:
                raise LoadError(f"file is empty (no header row): {path}")
            rows_raw = [row for row in reader if row]
    except UnicodeDecodeError as exc:
        raise LoadError(f"file is not valid UTF-8: {path} ({exc})") from exc
    except OSError as exc:
        raise LoadError(f"cannot read file {path}: {exc}") from exc

    header = [h.strip() for h in header]
    if not header or all(h == "" for h in header):
        raise LoadError(f"file has no header row: {path}")
    if len(set(header)) != len(header):
        dupes = sorted({h for h in header if header.count(h) > 1})
        raise LoadError(
            f"duplicate column name(s) in header of {path}: {', '.join(dupes)}")
    if not rows_raw:
        raise LoadError(f"file has a header but no data rows: {path}")

    # Normalize ragged rows: pad short rows, reject long ones.
    width = len(header)
    normalized: list[list[str]] = []
    for lineno, row in enumerate(rows_raw, start=2):
        if len(row) > width:
            raise LoadError(
                f"{path} line {lineno}: {len(row)} values but header has "
                f"{width} columns")
        normalized.append([c.strip() for c in row] + [""] * (width - len(row)))

    columns_values = {
        col: [row[i] for row in normalized] for i, col in enumerate(header)
    }
    types = {col: _infer_type(vals) for col, vals in columns_values.items()}
    rows = [
        {col: _convert(row[i], types[col]) for i, col in enumerate(header)}
        for row in normalized
    ]
    stem = os.path.splitext(os.path.basename(path))[0]
    return Table(
        label=label or stem,
        filename=path,
        columns=header,
        types=types,
        rows=rows,
    )
