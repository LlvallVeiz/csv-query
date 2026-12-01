-- Example queries for csv-query. Run them with:
--   python -m csvquery -f examples/queries.sql
-- (run from the repository root so the examples/ paths resolve)

-- 1. All employees, every column
SELECT * FROM examples/employees.csv;

-- 2. Engineers, highest paid first
SELECT name, salary FROM examples/employees.csv
WHERE dept = 'Engineering' ORDER BY salary DESC;

-- 3. Employees hired before 2020 earning over 60000
SELECT name, dept, salary FROM examples/employees.csv
WHERE hire_date < '2020-01-01' AND salary > 60000;

-- 4. Headcount and payroll per department
SELECT dept, COUNT(*) AS headcount, SUM(salary) AS payroll
FROM examples/employees.csv GROUP BY dept ORDER BY payroll DESC;

-- 5. Departments with an average salary above 60000
SELECT dept, AVG(salary) AS avg_salary FROM examples/employees.csv
GROUP BY dept HAVING AVG(salary) > 60000;

-- 6. Employees whose name starts with a letter A–C (LIKE)
SELECT name, dept FROM examples/employees.csv
WHERE name LIKE 'A%' OR name LIKE 'B%' OR name LIKE 'C%';

-- 7. Staff in Sales or HR (IN)
SELECT name, dept, salary FROM examples/employees.csv
WHERE dept IN ('Sales', 'HR') ORDER BY name;

-- 8. Employees with no recorded salary (NULL)
SELECT name, dept FROM examples/employees.csv WHERE salary IS NULL;

-- 9. Join: each employee with their department's location and budget
SELECT name, employees.dept, location, budget FROM examples/employees.csv
JOIN examples/departments.csv ON employees.dept = departments.dept
ORDER BY name;

-- 10. Top 3 earners
SELECT name, salary FROM examples/employees.csv
ORDER BY salary DESC LIMIT 3;
