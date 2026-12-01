"""Parser + tokenizer tests: known statements parse, bad ones fail."""

import unittest

from csvquery.lexer import LexError, tokenize
from csvquery.parser import (
    Aggregate, Binary, Column, InList, IsNull, Like, ParseError, UnaryNot,
    parse,
)

try:
    from tests.helpers import CsvTestCase
except ImportError:  # `discover -s tests` imports test modules top-level
    from helpers import CsvTestCase


class TestTokenizer(unittest.TestCase):
    def test_keywords_case_insensitive(self):
        kinds = [t.kind for t in tokenize("select * from x.csv where a = 1")]
        self.assertEqual(
            kinds,
            ["SELECT", "STAR", "FROM", "IDENT", "WHERE", "IDENT", "OP",
             "NUMBER", "EOF"])

    def test_filename_and_qualified_column_are_single_tokens(self):
        tokens = tokenize("SELECT e.name FROM examples/employees.csv")
        values = [t.value for t in tokens]
        self.assertEqual(values[1], "e.name")
        self.assertEqual(values[3], "examples/employees.csv")

    def test_numbers_int_and_float(self):
        tokens = tokenize("1 2.5 0.75")
        self.assertEqual([t.value for t in tokens[:3]], [1, 2.5, 0.75])
        self.assertIsInstance(tokens[0].value, int)
        self.assertIsInstance(tokens[1].value, float)

    def test_string_escape(self):
        tokens = tokenize("'it''s'")
        self.assertEqual(tokens[0].value, "it's")

    def test_unterminated_string(self):
        with self.assertRaises(LexError):
            tokenize("'abc")

    def test_unexpected_character(self):
        with self.assertRaises(LexError):
            tokenize("SELECT @ FROM x.csv")


class TestParser(CsvTestCase):
    def test_select_star(self):
        q = parse("SELECT * FROM staff.csv")
        self.assertTrue(q.select_star)
        self.assertEqual(q.from_table.filename, "staff.csv")
        self.assertIsNone(q.where)

    def test_select_list_with_aliases(self):
        q = parse("SELECT name, salary AS pay, COUNT(*) AS n FROM staff.csv")
        self.assertEqual(len(q.select), 3)
        self.assertEqual(q.select[0].expr, Column(None, "name"))
        self.assertEqual(q.select[1].alias, "pay")
        self.assertEqual(q.select[2].expr, Aggregate("COUNT", "*"))
        self.assertEqual(q.select[2].alias, "n")

    def test_qualified_columns(self):
        q = parse("SELECT e.name, d.budget FROM staff.csv e")
        self.assertEqual(q.select[0].expr, Column("e", "name"))
        self.assertEqual(q.from_table.alias, "e")

    def test_join(self):
        q = parse(
            "SELECT name FROM staff.csv "
            "JOIN departments.csv ON staff.dept = departments.dept")
        self.assertIsNotNone(q.join)
        self.assertEqual(q.join.table.filename, "departments.csv")
        self.assertEqual(q.join.left, Column("staff", "dept"))
        self.assertEqual(q.join.right, Column("departments", "dept"))

    def test_join_requires_equality(self):
        with self.assertRaises(ParseError):
            parse("SELECT * FROM a.csv JOIN b.csv ON a.id > b.id")

    def test_where_operators(self):
        q = parse("SELECT * FROM staff.csv WHERE salary >= 50000 "
                  "AND NOT (dept = 'Eng' OR dept != 'Ops')")
        self.assertIsInstance(q.where, Binary)  # top-level AND
        self.assertEqual(q.where.op, "AND")
        self.assertIsInstance(q.where.right, UnaryNot)

    def test_where_like_in_is_null(self):
        q = parse("SELECT * FROM staff.csv WHERE name LIKE 'A%' "
                  "AND dept IN ('Eng', 'Ops') AND salary IS NOT NULL")
        self.assertIsInstance(q.where, Binary)
        # Walk the AND chain: leftmost predicate is the LIKE.
        node = q.where
        while isinstance(node, Binary) and node.op == "AND":
            node = node.left
        self.assertIsInstance(node, Like)
        self.assertEqual(node.pattern, "A%")

        q2 = parse("SELECT * FROM staff.csv WHERE salary IS NULL")
        self.assertIsInstance(q2.where, IsNull)
        self.assertFalse(q2.where.negated)

        q3 = parse("SELECT * FROM staff.csv WHERE dept NOT IN ('Eng')")
        self.assertIsInstance(q3.where, InList)
        self.assertTrue(q3.where.negated)

    def test_group_by_having_order_limit(self):
        q = parse(
            "SELECT dept, COUNT(*) FROM staff.csv GROUP BY dept "
            "HAVING COUNT(*) > 1 ORDER BY dept ASC, COUNT(*) DESC LIMIT 5")
        self.assertEqual(q.group_by, [Column(None, "dept")])
        self.assertIsInstance(q.having, Binary)
        self.assertEqual(len(q.order_by), 2)
        self.assertFalse(q.order_by[0].descending)
        self.assertTrue(q.order_by[1].descending)
        self.assertEqual(q.limit, 5)

    def test_aggregates(self):
        q = parse("SELECT SUM(salary), AVG(salary), MIN(salary), "
                  "MAX(salary), COUNT(salary) FROM staff.csv")
        funcs = [item.expr.func for item in q.select]
        self.assertEqual(funcs, ["SUM", "AVG", "MIN", "MAX", "COUNT"])

    def test_empty_query(self):
        with self.assertRaises(ParseError):
            parse("")
        with self.assertRaises(ParseError):
            parse("   ")

    def test_bad_syntax(self):
        with self.assertRaises(ParseError):
            parse("SELECT FROM staff.csv")
        with self.assertRaises(ParseError):
            parse("SELECT name staff.csv")
        with self.assertRaises(ParseError):
            parse("SELECT name FROM staff.csv ORDER")
        with self.assertRaises(ParseError):
            parse("SELECT name FROM staff.csv LIMIT two")

    def test_trailing_garbage(self):
        with self.assertRaises(ParseError):
            parse("SELECT name FROM staff.csv LIMIT 1 2")
        with self.assertRaises(ParseError):
            parse("SELECT name FROM staff.csv ORDER BY name FOO")

    def test_table_alias_bare_and_as(self):
        q1 = parse("SELECT * FROM staff.csv s")
        q2 = parse("SELECT * FROM staff.csv AS s")
        self.assertEqual(q1.from_table.alias, "s")
        self.assertEqual(q2.from_table.alias, "s")


if __name__ == "__main__":
    unittest.main()
