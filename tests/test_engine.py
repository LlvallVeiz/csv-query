"""Engine tests: filtering, aggregates, grouping, joins, errors."""

import os
import unittest

from csvquery import run_query
from csvquery.engine import QueryError
from csvquery.loader import LoadError, load_csv
from csvquery.parser import ParseError

try:
    from tests.helpers import EXAMPLES, CsvTestCase
except ImportError:  # `discover -s tests` imports test modules top-level
    from helpers import EXAMPLES, CsvTestCase


class TestWhere(CsvTestCase):
    def names(self, sql):
        result = self.run_in(sql)
        return [row[result.columns.index("name")] for row in result.rows]

    def test_comparison_operators(self):
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE salary = 60000"),
            ["Cy"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE salary != 60000"),
            ["Ann", "Bo", "Ed"])  # NULL salary row is excluded, not !=
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE salary < 60000"),
            ["Bo"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE salary <= 60000"),
            ["Bo", "Cy"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE salary > 60000"),
            ["Ann", "Ed"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE salary >= 70000"),
            ["Ann", "Ed"])

    def test_and_or_not_parentheses(self):
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE dept = 'Eng' "
                       "AND salary > 60000"),
            ["Ann", "Ed"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE dept = 'Ops' "
                       "OR salary = 90000"),
            ["Cy", "Di", "Ed"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE NOT dept = 'Eng'"),
            ["Cy", "Di"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE "
                       "(dept = 'Eng' OR dept = 'Ops') AND salary < 60000"),
            ["Bo"])

    def test_like(self):
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE name LIKE 'A%'"),
            ["Ann"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE name LIKE '%n'"),
            ["Ann"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE name LIKE '_o'"),
            ["Bo"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE name NOT LIKE 'A%'"),
            ["Bo", "Cy", "Di", "Ed"])

    def test_in_list(self):
        self.assertEqual(
            self.names("SELECT name FROM staff.csv "
                       "WHERE dept IN ('Eng', 'Ops') ORDER BY name"),
            ["Ann", "Bo", "Cy", "Di", "Ed"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv "
                       "WHERE salary IN (50000, 90000)"),
            ["Bo", "Ed"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv "
                       "WHERE dept NOT IN ('Eng')"),
            ["Cy", "Di"])

    def test_is_null(self):
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE salary IS NULL"),
            ["Di"])
        self.assertEqual(
            self.names("SELECT name FROM staff.csv "
                       "WHERE salary IS NOT NULL ORDER BY id"),
            ["Ann", "Bo", "Cy", "Ed"])

    def test_string_comparison(self):
        self.assertEqual(
            self.names("SELECT name FROM staff.csv WHERE name < 'C'"),
            ["Ann", "Bo"])

    def test_where_on_missing_file(self):
        with self.assertRaises(LoadError):
            self.run_in("SELECT * FROM nope.csv")


class TestAggregates(CsvTestCase):
    def test_known_math_on_employees(self):
        emp = os.path.join(EXAMPLES, "employees.csv")
        result = run_query(
            "SELECT COUNT(*), COUNT(salary), SUM(salary), AVG(salary), "
            f"MIN(salary), MAX(salary) FROM {emp}")
        row = result.rows[0]
        self.assertEqual(row[0], 10)          # COUNT(*): all rows
        self.assertEqual(row[1], 9)           # COUNT(salary): NULL skipped
        self.assertEqual(row[2], 575000)      # SUM of the 9 known salaries
        self.assertAlmostEqual(row[3], 575000 / 9)  # AVG over non-NULL only
        self.assertEqual(row[4], 45000)       # MIN
        self.assertEqual(row[5], 95000)       # MAX

    def test_aggregates_on_staff(self):
        result = self.run_in(
            "SELECT COUNT(*), SUM(salary), AVG(salary) FROM staff.csv")
        count, total, avg = result.rows[0]
        self.assertEqual(count, 5)
        self.assertEqual(total, 70000 + 50000 + 60000 + 90000)
        self.assertAlmostEqual(avg, 270000 / 4)

    def test_count_star_on_empty_result(self):
        result = self.run_in(
            "SELECT COUNT(*) FROM staff.csv WHERE salary > 1000000")
        self.assertEqual(result.rows, [[0]])

    def test_sum_on_string_column_errors(self):
        with self.assertRaises(QueryError):
            self.run_in("SELECT SUM(name) FROM staff.csv")

    def test_aggregate_outside_group_context(self):
        # Bare column next to an aggregate without GROUP BY is an error.
        with self.assertRaises(QueryError):
            self.run_in("SELECT name, COUNT(*) FROM staff.csv")


class TestGroupBy(CsvTestCase):
    def test_group_counts_and_sums(self):
        result = self.run_in(
            "SELECT dept, COUNT(*) AS n, SUM(salary) AS total "
            "FROM staff.csv GROUP BY dept ORDER BY dept")
        by_dept = {row[0]: (row[1], row[2]) for row in result.rows}
        self.assertEqual(by_dept["Eng"], (3, 210000))
        self.assertEqual(by_dept["Ops"], (2, 60000))  # NULL salary skipped

    def test_having(self):
        result = self.run_in(
            "SELECT dept, SUM(salary) AS total FROM staff.csv "
            "GROUP BY dept HAVING SUM(salary) > 100000")
        self.assertEqual([row[0] for row in result.rows], ["Eng"])

    def test_having_with_count(self):
        result = self.run_in(
            "SELECT dept, COUNT(*) AS n FROM staff.csv "
            "GROUP BY dept HAVING COUNT(*) >= 3")
        self.assertEqual([row[0] for row in result.rows], ["Eng"])

    def test_group_by_employees(self):
        emp = os.path.join(EXAMPLES, "employees.csv")
        result = run_query(
            "SELECT dept, COUNT(*) FROM "
            f"{emp} GROUP BY dept ORDER BY dept")
        counts = dict(result.rows)
        self.assertEqual(counts, {
            "Engineering": 3, "Finance": 1, "HR": 1,
            "Marketing": 2, "Sales": 2, "Support": 1})


class TestOrderLimit(CsvTestCase):
    def test_order_by_desc_limit(self):
        result = self.run_in(
            "SELECT name, salary FROM staff.csv "
            "ORDER BY salary DESC LIMIT 2")
        self.assertEqual([r[0] for r in result.rows], ["Ed", "Ann"])

    def test_order_by_asc_nulls_last(self):
        result = self.run_in(
            "SELECT name FROM staff.csv ORDER BY salary ASC")
        self.assertEqual([r[0] for r in result.rows],
                         ["Bo", "Cy", "Ann", "Ed", "Di"])  # NULL last

    def test_order_by_column_not_in_select(self):
        result = self.run_in(
            "SELECT name FROM staff.csv ORDER BY salary DESC LIMIT 1")
        self.assertEqual(result.rows, [["Ed"]])

    def test_order_by_alias(self):
        result = self.run_in(
            "SELECT name, salary AS pay FROM staff.csv "
            "ORDER BY pay DESC LIMIT 1")
        self.assertEqual(result.rows, [["Ed", 90000]])

    def test_limit_zero(self):
        result = self.run_in("SELECT name FROM staff.csv LIMIT 0")
        self.assertEqual(result.rows, [])

    def test_multi_key_order(self):
        result = self.run_in(
            "SELECT name, dept FROM staff.csv "
            "ORDER BY dept ASC, name DESC")
        self.assertEqual([r[0] for r in result.rows],
                         ["Ed", "Bo", "Ann", "Di", "Cy"])


class TestSelectStar(CsvTestCase):
    def test_star_returns_all_columns(self):
        result = self.run_in("SELECT * FROM staff.csv")
        self.assertEqual(result.columns, ["id", "name", "dept", "salary"])
        self.assertEqual(len(result.rows), 5)
        self.assertEqual(result.rows[0], [1, "Ann", "Eng", 70000])

    def test_star_with_join_disambiguates(self):
        emp = os.path.join(EXAMPLES, "employees.csv")
        dept = os.path.join(EXAMPLES, "departments.csv")
        result = run_query(
            "SELECT * FROM "
            f"{emp} JOIN {dept} ON employees.dept = departments.dept")
        # 'dept' exists in both tables: shown qualified in the output.
        self.assertIn("employees.dept", result.columns)
        self.assertIn("departments.dept", result.columns)
        self.assertEqual(len(result.rows), 10)


class TestJoin(CsvTestCase):
    def setUp(self):
        super().setUp()
        self.depts = self._write("depts.csv",
                                 "dept,location\nEng,Berlin\nOps,Paris\n")

    def test_hash_join(self):
        result = self.run_in(
            "SELECT name, location FROM staff.csv "
            "JOIN depts.csv ON staff.dept = depts.dept ORDER BY name")
        self.assertEqual(result.rows, [
            ["Ann", "Berlin"], ["Bo", "Berlin"], ["Cy", "Paris"],
            ["Di", "Paris"], ["Ed", "Berlin"]])

    def test_join_drops_unmatched(self):
        self._write("tiny.csv", "dept,location\nEng,Berlin\n")
        result = self.run_in(
            "SELECT name FROM staff.csv "
            "JOIN tiny.csv ON staff.dept = tiny.dept ORDER BY name")
        self.assertEqual([r[0] for r in result.rows], ["Ann", "Bo", "Ed"])

    def test_ambiguous_bare_column_errors(self):
        with self.assertRaises(QueryError):
            self.run_in(
                "SELECT dept FROM staff.csv "
                "JOIN depts.csv ON staff.dept = depts.dept")

    def test_qualified_column_resolves(self):
        result = self.run_in(
            "SELECT staff.dept, depts.location FROM staff.csv "
            "JOIN depts.csv ON staff.dept = depts.dept ORDER BY staff.dept")
        self.assertEqual(result.rows[0], ["Eng", "Berlin"])

    def test_join_with_aliases(self):
        result = self.run_in(
            "SELECT s.name, d.location FROM staff.csv AS s "
            "JOIN depts.csv AS d ON s.dept = d.dept ORDER BY s.name")
        self.assertEqual(len(result.rows), 5)

    def test_unknown_column_errors(self):
        with self.assertRaises(QueryError):
            self.run_in("SELECT nosuchcol FROM staff.csv")
        with self.assertRaises(QueryError):
            self.run_in("SELECT * FROM staff.csv WHERE nosuchcol = 1")

    def test_unknown_table_errors(self):
        with self.assertRaises(QueryError):
            self.run_in("SELECT ghost.name FROM staff.csv")

    def test_bad_syntax_errors(self):
        with self.assertRaises(ParseError):
            self.run_in("SELECT name FROM staff.csv WHERE")


class TestTypeInference(CsvTestCase):
    def test_types(self):
        table = load_csv(self.mixed)
        self.assertIs(table.types["price"], float)
        self.assertIs(table.types["rating"], int)
        self.assertIs(table.types["item"], str)
        self.assertIs(table.types["note"], str)

    def test_empty_cell_is_null(self):
        table = load_csv(self.mixed)
        self.assertIsNone(table.rows[2]["note"])
        self.assertEqual(table.rows[0]["price"], 1.5)

    def test_float_column_query(self):
        result = self.run_in(
            "SELECT item FROM mixed.csv WHERE price > 1.0 ORDER BY price")
        self.assertEqual([r[0] for r in result.rows], ["apple", "cherry"])

    def test_missing_file(self):
        with self.assertRaises(LoadError):
            load_csv(os.path.join(self.dir, "does-not-exist.csv"))

    def test_header_required(self):
        empty = self._write("empty.csv", "")
        with self.assertRaises(LoadError):
            load_csv(empty)


if __name__ == "__main__":
    unittest.main()
