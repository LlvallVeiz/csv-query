"""csv-query: a tiny SQL-like query engine for CSV files (stdlib only)."""

from .engine import Engine, QueryError, Result, run_query
from .loader import LoadError, Table, load_csv
from .parser import ParseError, parse

__all__ = [
    "Engine", "QueryError", "Result", "run_query",
    "LoadError", "Table", "load_csv",
    "ParseError", "parse",
]

__version__ = "0.1.0"
