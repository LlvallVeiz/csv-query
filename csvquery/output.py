"""Result rendering: aligned text table, CSV, and JSON."""

from __future__ import annotations

import csv
import io
import json

from .engine import Result


def _display(value: object) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, float):
        # Avoid trailing noise like 5500.000000000001 from AVG.
        text = f"{value:.6f}".rstrip("0").rstrip(".")
        return text if text not in ("", "-") else "0"
    return str(value)


def format_table(result: Result) -> str:
    """Render as an aligned text table with a header and separator."""
    headers = result.columns
    cells = [[_display(v) for v in row] for row in result.rows]
    widths = [len(h) for h in headers]
    for row in cells:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    lines = []
    lines.append(" | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)))
    lines.append("-+-".join("-" * w for w in widths))
    for row in cells:
        lines.append(" | ".join(
            cell.ljust(widths[i]) for i, cell in enumerate(row)))
    lines.append(f"({len(result.rows)} row{'s' if len(result.rows) != 1 else ''})")
    return "\n".join(lines)


def format_csv(result: Result) -> str:
    """Render as CSV text (header row + data rows, empty cell for NULL)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(result.columns)
    for row in result.rows:
        writer.writerow(["" if v is None else v for v in row])
    return buf.getvalue()


def format_json(result: Result) -> str:
    """Render as a JSON array of objects (NULL stays JSON null)."""
    return json.dumps(result.as_dicts(), indent=2, ensure_ascii=False)


def format_result(result: Result, fmt: str) -> str:
    fmt = fmt.lower()
    if fmt == "table":
        return format_table(result)
    if fmt == "csv":
        return format_csv(result)
    if fmt == "json":
        return format_json(result)
    raise ValueError(f"unknown format {fmt!r} (expected table, csv, or json)")
