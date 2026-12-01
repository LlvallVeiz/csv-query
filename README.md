# csv-query

A tiny SQL-like query engine for CSV files. Point it at a `.csv` file and
query it as if it were a database table — no server, no dependencies,
Python standard library only.

```bash
python -m csvquery "SELECT name, salary FROM employees.csv WHERE dept = 'Eng' ORDER BY salary DESC"
```

## Features

- **SQL subset** — `SELECT`, `WHERE`, `GROUP BY`, `HAVING`, `ORDER BY`,
  `LIMIT`, one inner `JOIN`, and aggregates.
- **Real parser** — a tokenizer plus a recursive-descent parser, with
  clear error messages for bad queries, unknown columns, and type errors.
- **Typed CSV loading** — each column is inferred as `int`, `float`, or
  `str`; empty cells become `NULL`.
- **Hash join** — inner joins on equality, with column disambiguation.
- **Three output formats** — aligned table (default), CSV, and JSON.
- **REPL** — an interactive prompt for trying queries.

## Requirements

Python 3.12+. Nothing else — the standard library only.

## Quick start

```bash
# All employees, highest paid first
python -m csvquery "SELECT name, salary FROM examples/employees.csv ORDER BY salary DESC"

# JSON output
python -m csvquery "SELECT dept, COUNT(*) AS n FROM examples/employees.csv GROUP BY dept" --format json

# Run every query in a file (statements separated by ';')
python -m csvquery -f examples/queries.sql

# Interactive prompt
python -m csvquery repl
```

`cli.py` at the repository root is a convenience wrapper for the same
commands (`python cli.py "..."`). Queries resolve CSV paths relative to
the current working directory.

## Query grammar

```
SELECT <cols | *> FROM <file.csv>
  [JOIN <file.csv> ON <a.col> = <b.col>]
  [WHERE <expr>]
  [GROUP BY <cols>]
  [HAVING <expr>]
  [ORDER BY <col> [ASC | DESC] [, ...]]
  [LIMIT n]
```

- **Columns** — bare (`name`) or qualified (`employees.name`); tables can
  be aliased with `AS` (`FROM employees.csv AS e`). A bare name that exists
  in more than one joined table is ambiguous and must be qualified.
- **WHERE expressions** — comparisons `= != < <= > >=`, `AND` / `OR` /
  `NOT`, parentheses, string literals in single quotes (`'it''s'` escapes
  a quote), numbers, `IS NULL` / `IS NOT NULL`, `IN ('a', 'b')`, and
  `LIKE` with `%` (any run) and `_` (one character) wildcards.
- **Aggregates** — `COUNT(*)`, `COUNT(col)`, `SUM`, `AVG`, `MIN`, `MAX`,
  with optional `AS alias`. `COUNT(col)` and the other aggregates skip
  `NULL` values; `SUM`/`AVG` on a non-numeric column is an error.
- **GROUP BY / HAVING** — `HAVING` uses the same expression language,
  evaluated over aggregates (e.g. `HAVING AVG(salary) > 60000`).
- **ORDER BY** — any column (even one not in the `SELECT` list), a
  selected alias, or an aggregate; `NULL`s always sort last.
- **LIMIT** — a non-negative integer.

Comparisons involving `NULL` are never true — use `IS NULL` to test for
missing values. `SELECT *` cannot be combined with aggregates.

## Examples (using the sample data)

```sql
-- Engineers, highest paid first
SELECT name, salary FROM examples/employees.csv
WHERE dept = 'Engineering' ORDER BY salary DESC;

-- Headcount and payroll per department
SELECT dept, COUNT(*) AS headcount, SUM(salary) AS payroll
FROM examples/employees.csv GROUP BY dept ORDER BY payroll DESC;

-- Departments averaging over 60000
SELECT dept, AVG(salary) AS avg_salary FROM examples/employees.csv
GROUP BY dept HAVING AVG(salary) > 60000;

-- Employees with no recorded salary
SELECT name, dept FROM examples/employees.csv WHERE salary IS NULL;

-- Join employees to their department's location and budget
SELECT name, employees.dept, location, budget FROM examples/employees.csv
JOIN examples/departments.csv ON employees.dept = departments.dept
ORDER BY name;

-- Top 3 earners
SELECT name, salary FROM examples/employees.csv
ORDER BY salary DESC LIMIT 3;
```

All of these (and more) live in [`examples/queries.sql`](examples/queries.sql).
Sample data: [`examples/employees.csv`](examples/employees.csv) (10 rows:
`id, name, dept, salary, hire_date` — one row has an empty salary) and
[`examples/departments.csv`](examples/departments.csv) (10 rows:
`dept, location, budget`).

## Project layout

```
csvquery/
  lexer.py    Tokenizer (keywords, identifiers, paths, strings, numbers)
  parser.py   Recursive-descent parser + AST nodes
  loader.py   CSV loading with per-column type inference
  engine.py   Execution: hash join, WHERE, GROUP BY, aggregates, sorting
  output.py   Table / CSV / JSON rendering
  cli.py      Argument parsing, --format, -f file, REPL
  __main__.py `python -m csvquery` entry point
cli.py        Convenience wrapper (python cli.py "...")
examples/     Sample CSVs + queries.sql
tests/        unittest suite (parser, engine, output, CLI)
```

## Tests

```bash
python -m unittest discover -s tests -v
```

73 tests, all passing. They cover the parser (known statements and syntax
errors), every `WHERE` operator including `LIKE`/`IN`/`IS NULL`,
aggregate math on known values (e.g. `SUM(salary) = 575000` over the
sample data), `GROUP BY` + `HAVING`, `ORDER BY` + `LIMIT`, hash-join
correctness, type inference, error cases (unknown column, bad syntax,
missing file), output shapes (table/CSV/JSON), and CLI smoke tests
(query arg, `-f` file, `--format`, REPL).

## Limitations

- One optional `JOIN`, equality keys only, inner join only.
- No arithmetic expressions, no subqueries, no `UNION`.
- No `DISTINCT`, no `UPDATE`/`INSERT` — this is a read-only query tool.
- `LIKE` is case-sensitive; dates compare as strings (`YYYY-MM-DD`
  sorts and compares correctly in that format).
- Filenames must be valid identifiers/paths (letters, digits, `_`, `-`,
  `.`, `/`); quote unusual column names with double quotes.
```

## License

MIT.
