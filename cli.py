#!/usr/bin/env python3
"""Convenience wrapper so the tool also runs as ``python cli.py ...``."""

from csvquery.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
