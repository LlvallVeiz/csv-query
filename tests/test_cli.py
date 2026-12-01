"""CLI smoke tests: query arg, -f file, --format, repl, error paths."""

import contextlib
import io
import json
import os
import unittest
from unittest import mock

from csvquery.cli import main

try:
    from tests.helpers import EXAMPLES, CsvTestCase
except ImportError:  # `discover -s tests` imports test modules top-level
    from helpers import EXAMPLES, CsvTestCase


def run_cli(argv):
    """Run main(argv), capturing stdout/stderr; return (code, out, err)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class TestCli(CsvTestCase):
    def setUp(self):
        super().setUp()
        self._old_cwd = os.getcwd()
        os.chdir(self.dir)  # so relative staff.csv resolves

    def tearDown(self):
        os.chdir(self._old_cwd)
        super().tearDown()

    def test_query_arg_table(self):
        code, out, err = run_cli(
            ["SELECT name FROM staff.csv WHERE dept = 'Eng' ORDER BY name"])
        self.assertEqual(code, 0)
        self.assertIn("Ann", out)
        self.assertIn("Bo", out)
        self.assertIn("Ed", out)

    def test_query_with_format_json(self):
        emp = os.path.join(EXAMPLES, "employees.csv")
        code, out, err = run_cli(
            ["SELECT name, salary FROM " + emp + " LIMIT 1", "--format", "json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(len(data), 1)
        self.assertEqual(set(data[0]), {"name", "salary"})

    def test_query_with_format_csv(self):
        emp = os.path.join(EXAMPLES, "employees.csv")
        code, out, err = run_cli(
            ["SELECT COUNT(*) AS n FROM " + emp, "--format", "csv"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip().splitlines(), ["n", "10"])

    def test_query_from_file(self):
        query_file = self._write("q.sql",
                                 "SELECT name FROM staff.csv LIMIT 2;")
        code, out, err = run_cli(["-f", query_file])
        self.assertEqual(code, 0)
        self.assertIn("Ann", out)
        self.assertIn("Bo", out)

    def test_query_file_missing(self):
        code, out, err = run_cli(["-f", "nope.sql"])
        self.assertEqual(code, 1)
        self.assertIn("error", err)

    def test_bad_query_returns_error(self):
        code, out, err = run_cli(["SELECT name FROM staff.csv WHERE"])
        self.assertEqual(code, 1)
        self.assertIn("error", err)

    def test_missing_csv_returns_error(self):
        code, out, err = run_cli(["SELECT * FROM ghost.csv"])
        self.assertEqual(code, 1)
        self.assertIn("error", err)

    def test_no_args_prints_help(self):
        code, out, err = run_cli([])
        self.assertEqual(code, 2)
        self.assertIn("usage", out.lower())

    def test_repl_runs_query_then_exits(self):
        emp = os.path.join(EXAMPLES, "employees.csv")
        inputs = [f"SELECT COUNT(*) AS n FROM {emp};", "exit"]
        with mock.patch("builtins.input", side_effect=inputs):
            code, out, err = run_cli(["repl"])
        self.assertEqual(code, 0)
        self.assertIn("10", out)

    def test_repl_help_and_empty_lines(self):
        inputs = ["help", "", "exit"]
        with mock.patch("builtins.input", side_effect=inputs):
            code, out, err = run_cli(["repl"])
        self.assertEqual(code, 0)
        self.assertIn("SELECT", out)


if __name__ == "__main__":
    unittest.main()
