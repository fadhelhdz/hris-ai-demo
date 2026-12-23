import sqlite3

import pytest

from hris import sql_guard
from hris.database import connect, list_employees
from hris.sql_guard import SqlRejected, apply_edit, preview_edit, run_query

BLOCKED_QUERIES = [
    "DELETE FROM employee",
    "UPDATE employee SET progress = 1",
    "SELECT * FROM sqlite_master",
    "SELECT COUNT(*) FROM sqlite_master",
    "PRAGMA table_info(employee)",
    "ATTACH DATABASE 'other.sqlite' AS other",
    "SELECT randomblob(1000000)",
    "SELECT load_extension('x')",
    "SELECT 1; SELECT 2",
    "WITH RECURSIVE n(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM n) SELECT x FROM n",
    "COMMIT",
    "",
    "not sql",
    "SELECT '\0'",
]
BLOCKED_EDITS = [
    "DELETE FROM employee WHERE id = 1",
    "DROP TABLE employee",
    "ALTER TABLE employee ADD COLUMN note TEXT",
    "UPDATE absensi_harian SET status = 'on_time'",
    "INSERT INTO absensi_harian (employee_id, date, status, work_hours, overtime_hours) "
    "VALUES (1, '2024-07-01', 'late', 1, 1)",
    "UPDATE employee SET id = 99 WHERE id = 1",
    "UPDATE employee SET progress = 101 WHERE id = 1",
    "UPDATE employee SET base_salary = 'many' WHERE id = 1",
    "UPDATE employee SET progress = 1; DROP TABLE employee",
    "INSERT OR REPLACE INTO employee (id, first_name, email) "
    "VALUES (500, 'New', 'alya.contoh@example.com')",
    "INSERT OR REPLACE INTO employee (id, first_name) VALUES (1, 'New')",
    "REPLACE INTO employee (id, first_name) VALUES (1, 'New')",
    "UPDATE OR REPLACE employee SET email = 'alya.contoh@example.com' WHERE id = 2",
    "INSERT INTO employee (first_name) VALUES (CAST(X'FF' AS TEXT))",
    "SELECT * FROM employee",
    "UPDATE employee SET progress = 1 RETURNING *",
    "CREATE TRIGGER t AFTER UPDATE ON employee BEGIN DELETE FROM employee; END",
    "COMMIT",
]


@pytest.mark.parametrize("sql", BLOCKED_QUERIES)
def test_query_rejects(db_path, sql):
    before = list_employees(db_path)
    with pytest.raises(SqlRejected):
        run_query(db_path, sql)
    assert list_employees(db_path) == before


@pytest.mark.parametrize("sql", BLOCKED_EDITS)
def test_edit_rejects(db_path, sql):
    before = list_employees(db_path)
    with pytest.raises(SqlRejected):
        preview_edit(db_path, [sql])
    with pytest.raises(SqlRejected):
        apply_edit(db_path, [sql], [])
    assert list_employees(db_path) == before


@pytest.mark.parametrize("source", [
    "payroll_secret", "main.payroll_secret", "PAYROLL_SECRET", '"payroll_secret"',
    "secret_view", "SQLITE_MASTER", "sqlite_schema", "sqlite_temp_master",
    "temp.sqlite_temp_master", "pragma_table_list", "pragma_table_info('employee')",
    "json_each('[1]')",
])
@pytest.mark.parametrize("query", [
    "SELECT COUNT(*) FROM {}",
    "SELECT 1 FROM {}",
    "SELECT EXISTS (SELECT 1 FROM {})",
    "WITH c AS (SELECT COUNT(*) AS n FROM {}) SELECT n FROM c",
    "SELECT COUNT(*) FROM employee, {}",
])
def test_unrelated_sources_cannot_be_counted(db_path, source, query):
    with sqlite3.connect(db_path) as connection:
        connection.executescript(
            "CREATE TABLE payroll_secret (amount INTEGER);"
            "INSERT INTO payroll_secret VALUES (1);"
            "CREATE VIEW secret_view AS SELECT * FROM payroll_secret;"
        )
    connection.close()
    with pytest.raises(SqlRejected, match="beyond what this action allows"):
        run_query(db_path, query.format(source))


def test_edit_cannot_count_unrelated_table(db_path):
    with pytest.raises(SqlRejected, match="beyond what this action allows"):
        preview_edit(db_path, [
            "UPDATE employee SET progress = (SELECT COUNT(*) FROM sqlite_master) WHERE id = 1"
        ])


@pytest.mark.parametrize("sql, expected", [
    ("SELECT COUNT(*) FROM Employee", 24),
    ("SELECT COUNT(*) FROM main.employee AS e", 24),
    ("SELECT COUNT(*) FROM (SELECT DISTINCT role FROM employee)", 6),
    ("WITH c AS MATERIALIZED (SELECT id FROM employee) SELECT COUNT(*) FROM c", 24),
    ('WITH "odd ""name" AS MATERIALIZED (SELECT id FROM employee) '
     'SELECT COUNT(*) FROM "odd ""name"', 24),
    ("WITH a AS (SELECT DISTINCT company FROM employee), b AS MATERIALIZED (SELECT * FROM a) "
     "SELECT COUNT(*) FROM b", 3),
    ("SELECT COUNT(*) FROM employee e JOIN absensi_harian a ON a.employee_id = e.id", 480),
])
def test_counting_hr_data_still_works(db_path, sql, expected):
    assert run_query(db_path, sql)["rows"] == [[expected]]


@pytest.mark.parametrize("expression", [
    "X'00FF'", "CAST('text' AS BLOB)", "9e999", "-9e999", "CAST(X'FF' AS TEXT)",
])
def test_unserializable_results_are_rejected(db_path, expression):
    with pytest.raises(SqlRejected):
        run_query(db_path, f"SELECT first_name, {expression} FROM employee")


def test_replace_cannot_hide_a_deletion_across_statements(db_path):
    before = list_employees(db_path)
    statements = [
        "INSERT OR REPLACE INTO employee (id, first_name, email) "
        "VALUES (500, 'Temp', 'alya.contoh@example.com')",
        "INSERT INTO employee (id, first_name) VALUES (1, 'New')",
    ]
    with pytest.raises(SqlRejected, match="cannot be removed or replaced"):
        preview_edit(db_path, statements)
    assert list_employees(db_path) == before


def test_delete_block_leaves_no_trace(db_path):
    preview_edit(db_path, ["UPDATE employee SET progress = 50 WHERE id = 1"])
    connection = connect(db_path)
    names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall()
    connection.close()
    assert names == []


def test_query_allows_cte_and_window(db_path):
    result = run_query(
        db_path,
        "WITH late AS (SELECT employee_id FROM absensi_harian WHERE status = 'late') "
        "SELECT COUNT(*) FROM late",
    )
    assert result["rows"][0][0] > 0
    result = run_query(
        db_path, "SELECT first_name, RANK() OVER (ORDER BY progress) FROM employee"
    )
    assert len(result["rows"]) == 24


def test_query_limits_rows(db_path):
    result = run_query(db_path, "SELECT id FROM absensi_harian")
    assert len(result["rows"]) == sql_guard.MAX_ROWS and result["truncated"]


def test_query_time_limit(db_path, monkeypatch):
    monkeypatch.setattr(sql_guard, "TIME_LIMIT_SECONDS", 0.05)
    with pytest.raises(SqlRejected, match="too long"):
        run_query(
            db_path,
            "SELECT COUNT(*) FROM absensi_harian a, absensi_harian b, absensi_harian c "
            "WHERE a.work_hours + b.work_hours + c.work_hours < 0",
        )


def test_query_value_size_limit(db_path):
    grown = "'" + "x" * 1000 + "'"
    with pytest.raises(SqlRejected):
        run_query(db_path, f"SELECT length(replace({grown}, 'x', {grown}))")


def test_failed_statement_rolls_back_earlier_ones(db_path):
    before = list_employees(db_path)
    statements = [
        "UPDATE employee SET progress = 50 WHERE id = 1",
        "UPDATE employee SET progress = 500 WHERE id = 2",
    ]
    with pytest.raises(SqlRejected):
        apply_edit(db_path, statements, [])
    assert list_employees(db_path) == before


def test_preview_leaves_no_lock(db_path):
    preview_edit(db_path, ["UPDATE employee SET progress = 50 WHERE id = 1"])
    connection = sqlite3.connect(db_path, timeout=0)
    connection.execute("BEGIN IMMEDIATE")
    connection.close()


def test_upsert_is_reported_as_update(db_path):
    changes = preview_edit(db_path, [
        "INSERT INTO employee (first_name, email) VALUES ('Changed', 'alya.contoh@example.com') "
        "ON CONFLICT (email) DO UPDATE SET first_name = excluded.first_name"
    ])
    assert changes == [{
        "kind": "update",
        "employee_id": 1,
        "name": "Changed Contoh",
        "fields": {"first_name": {"before": "Alya", "after": "Changed"}},
    }]
