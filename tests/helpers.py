"""Shared fixtures for the csv-query test suite."""

import os
import tempfile
import unittest

from csvquery import run_query

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")
STAFF_CSV = """\
id,name,dept,salary
1,Ann,Eng,70000
2,Bo,Eng,50000
3,Cy,Ops,60000
4,Di,Ops,
5,Ed,Eng,90000
"""

MIXED_CSV = """\
item,price,rating,note
apple,1.5,5,fresh
banana,0.75,4,ripe
cherry,2.25,3,
"""


class CsvTestCase(unittest.TestCase):
    """Base case: a temp dir with small CSVs, cleaned up afterwards."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.staff = self._write("staff.csv", STAFF_CSV)
        self.mixed = self._write("mixed.csv", MIXED_CSV)

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, name, content):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return path

    def run_sql(self, sql):
        return run_query(sql)

    def run_in(self, sql):
        """Run *sql* with relative filenames resolved inside the temp dir."""
        cwd = os.getcwd()
        os.chdir(self.dir)
        try:
            return run_query(sql)
        finally:
            os.chdir(cwd)
