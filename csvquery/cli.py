"""Command-line interface for csv-query.

Usage::

    python -m csvquery "SELECT name, salary FROM employees.csv WHERE dept = 'Eng'"
    python -m csvquery -f query.sql --format json
    python -m csvquery repl
    python -m csvquery repl --format csv

In the REPL, type a query (ending with ``;`` or Enter on an empty
line to run), ``help`` for the grammar summary, or ``exit`` / Ctrl-D
to quit. Queries run relative to the current working directory, so
``cd`` into the folder holding your CSV files first.
"""

from __future__ import annotations

import argparse
import sys

from .engine import QueryError, run_query
from .lexer import LexError
from .loader import LoadError
from .output import format_result
from .parser import ParseError


def _run_one(query: str, fmt: str) -> int:
    try:
        result = run_query(query)
    except (LexError, ParseError, QueryError, LoadError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(format_result(result, fmt))
    return 0


def _repl(fmt: str) -> int:
    print("csv-query REPL — type a query, 'help' for the grammar, "
          "'exit' to quit.")
    buffer = ""
    while True:
        try:
            prompt = "csv> " if not buffer else " ... "
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        stripped = line.strip()
        if not buffer and stripped.lower() in ("exit", "quit"):
            return 0
        if not buffer and stripped.lower() == "help":
            print(_HELP_TEXT)
            continue
        if not buffer and stripped == "":
            continue
        buffer += line + "\n"
        # Run when the statement looks complete: ends with ';' or the
        # user pressed Enter on an empty line after typing something.
        if stripped.endswith(";") or stripped == "":
            query = buffer.rstrip().rstrip(";").strip()
            buffer = ""
            if query:
                _run_one(query, fmt)


_HELP_TEXT = """\
Grammar (subset of SQL):
  SELECT <cols | *> FROM <file.csv>
    [JOIN <file.csv> ON <a.col> = <b.col>]
    [WHERE <expr>] [GROUP BY <cols>] [HAVING <expr>]
    [ORDER BY <col> [ASC|DESC] [, ...]] [LIMIT n]

WHERE expressions: = != < <= > >=, AND OR NOT, ( ), 'strings', numbers,
IS NULL / IS NOT NULL, IN ('a', 'b'), LIKE 'Eng%' (% any, _ one char).
Aggregates: COUNT(*) COUNT(col) SUM AVG MIN MAX, with AS alias.
Columns: bare (name) or qualified (employees.name); tables aliased with AS.
"""

HELP_EPILOG = """\
examples:
  python -m csvquery "SELECT * FROM examples/employees.csv"
  python -m csvquery -f examples/queries.sql --format json
  python -m csvquery repl
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="csv-query",
        description="Run SQL-like queries over CSV files (Python stdlib only).",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "query", nargs="?", default=None,
        help="query to run, e.g. \"SELECT * FROM employees.csv\"")
    parser.add_argument(
        "-f", "--file", metavar="QUERY.sql", default=None,
        help="read the query from a file instead of the command line")
    parser.add_argument(
        "--format", choices=["table", "csv", "json"], default="table",
        help="output format (default: table)")
    parser.add_argument(
        "command", nargs="?", default=None, choices=["repl"],
        help="'repl' starts the interactive query prompt")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "repl" or args.query == "repl":
        return _repl(args.format)
    if args.file:
        try:
            with open(args.file, encoding="utf-8") as fh:
                query = fh.read()
        except OSError as exc:
            print(f"error: cannot read query file {args.file}: {exc}",
                  file=sys.stderr)
            return 1
        # A query file may hold several statements separated by ';'.
        # Run each non-empty statement in order.
        statements = [s.strip() for s in query.split(";") if s.strip()]
        if not statements:
            print("error: query file contains no statements", file=sys.stderr)
            return 1
        code = 0
        for statement in statements:
            rc = _run_one(statement, args.format)
            code = code or rc
        return code
    if args.query:
        return _run_one(args.query, args.format)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
