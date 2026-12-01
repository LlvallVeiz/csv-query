"""Output-format tests: table / CSV / JSON shape and NULL handling."""

import csv
import io
import json
import unittest

from csvquery.engine import Result
from csvquery.output import format_csv, format_json, format_result, format_table

try:
    from tests.helpers import CsvTestCase
except ImportError:  # `discover -s tests` imports test modules top-level
    from helpers import CsvTestCase


class TestOutput(unittest.TestCase):
    def setUp(self):
        self.result = Result(
            ["name", "salary", "dept"],
            [["Ann", 70000, "Eng"], ["Di", None, "Ops"]])

    def test_table_alignment(self):
        text = format_table(self.result)
        lines = text.splitlines()
        self.assertEqual(lines[0].split("|")[0].strip(), "name")
        # Header, separator and data rows share the same column widths.
        self.assertTrue(all(len(line) == len(lines[0]) for line in lines[:4]))
        self.assertIn("NULL", text)          # NULL renders visibly
        self.assertIn("(2 rows)", text)
        self.assertIn("Ann", text)
        self.assertIn("70000", text)

    def test_table_single_row_label(self):
        text = format_table(Result(["a"], [[1]]))
        self.assertIn("(1 row)", text)

    def test_csv_round_trip(self):
        text = format_csv(self.result)
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(rows[0], ["name", "salary", "dept"])
        self.assertEqual(rows[1], ["Ann", "70000", "Eng"])
        self.assertEqual(rows[2], ["Di", "", "Ops"])  # NULL -> empty cell

    def test_json_shape(self):
        data = json.loads(format_json(self.result))
        self.assertEqual(data, [
            {"name": "Ann", "salary": 70000, "dept": "Eng"},
            {"name": "Di", "salary": None, "dept": "Ops"},
        ])

    def test_format_result_dispatch(self):
        self.assertIn("Ann", format_result(self.result, "table"))
        self.assertIn("Ann", format_result(self.result, "csv"))
        self.assertIn("Ann", format_result(self.result, "json"))
        with self.assertRaises(ValueError):
            format_result(self.result, "xml")

    def test_empty_result(self):
        empty = Result(["name"], [])
        self.assertIn("(0 rows)", format_table(empty))
        self.assertEqual(format_csv(empty).strip(), "name")
        self.assertEqual(json.loads(format_json(empty)), [])


class TestOutputEndToEnd(CsvTestCase):
    def test_cli_formats_match_engine(self):
        result = self.run_in("SELECT name FROM staff.csv LIMIT 1")
        self.assertEqual(json.loads(format_json(result)),
                         [{"name": "Ann"}])


if __name__ == "__main__":
    unittest.main()
