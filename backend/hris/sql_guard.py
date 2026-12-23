"""Run model-written SQL under SQLite's authorizer.

SQLite calls the authorizer for every table, column and function a statement
touches while compiling it, so the rules hold however the SQL is phrased.
"""

import math
import sqlite3
import time
from contextlib import closing

from .database import EMPLOYEE_COLUMNS, connect

TABLES = {"employee", "absensi_harian"}
EDITABLE_COLUMNS = set(EMPLOYEE_COLUMNS) - {"id"}
FUNCTIONS = {
    "abs", "avg", "cast", "coalesce", "count", "date", "dense_rank", "group_concat",
    "ifnull", "iif", "instr", "length", "like", "lower", "max", "min", "nullif", "rank",
    "replace", "round", "row_number", "strftime", "substr", "substring", "sum", "total",
    "trim", "upper",
}
MAX_STATEMENTS = 10
MAX_ROWS = 100
MAX_VALUE_BYTES = 100_000
TIME_LIMIT_SECONDS = 2.0


class SqlRejected(Exception):
    """The statement is not allowed or cannot run."""


def _names_database_object(db_path, name):
    """Return whether SQLite itself resolves a name to a table, view or virtual table."""
    quoted = name.replace('"', '""')
    with closing(connect(db_path, read_only=True)) as connection:
        try:
            connection.execute(f'EXPLAIN SELECT 1 FROM "{quoted}"')
        except sqlite3.OperationalError as error:
            return not str(error).startswith("no such table")
    return True


def _may_read(db_path, table, column, database):
    if table.lower() in TABLES:
        return True
    # COUNT(*) and similar reads report the source name with an empty column, and an
    # unqualified table looks the same as a CTE. Only a CTE has no object behind its name.
    return not column and database is None and not _names_database_object(db_path, table)


def _authorizer(db_path, allow_edit):
    def authorize(action, first, second, database, _source):
        if action == sqlite3.SQLITE_SELECT:
            allowed = True
        elif action == sqlite3.SQLITE_READ:
            allowed = _may_read(db_path, first, second, database)
        elif action == sqlite3.SQLITE_FUNCTION:
            allowed = second.lower() in FUNCTIONS
        elif action == sqlite3.SQLITE_INSERT:
            allowed = allow_edit and first == "employee"
        elif action == sqlite3.SQLITE_UPDATE:
            allowed = allow_edit and first == "employee" and second in EDITABLE_COLUMNS
        else:
            allowed = False
        return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY

    return authorize


def _guard(connection, db_path, allow_edit):
    deadline = time.monotonic() + TIME_LIMIT_SECONDS
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
    connection.set_authorizer(_authorizer(db_path, allow_edit))
    connection.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)


def _rejection(error):
    message = str(error)
    if "prohibited" in message or "not authorized" in message:
        return SqlRejected("The generated SQL goes beyond what this action allows.")
    if message == "interrupted":
        return SqlRejected("The generated SQL took too long.")
    if isinstance(error, sqlite3.IntegrityError):
        return SqlRejected(f"The change breaks a data rule: {message}")
    return SqlRejected("The generated SQL is not valid for this database.")


def _is_serializable(value):
    return not isinstance(value, bytes) and not (
        isinstance(value, float) and not math.isfinite(value)
    )


def _block_deletes(connection):
    """Abort any row deletion, including the implicit one in REPLACE conflict handling.

    The authorizer does not report that deletion, and SQLite only fires delete
    triggers for it when recursive triggers are on.
    """
    connection.execute("PRAGMA recursive_triggers = ON")
    connection.execute(
        "CREATE TEMP TRIGGER block_employee_delete BEFORE DELETE ON main.employee "
        "BEGIN SELECT RAISE(ABORT, 'employees cannot be removed or replaced'); END"
    )


def run_query(db_path, sql):
    """Run one SELECT on a read-only connection."""
    with closing(connect(db_path, read_only=True)) as connection:
        _guard(connection, db_path, allow_edit=False)
        try:
            cursor = connection.execute(sql)
            if cursor.description is None:
                raise SqlRejected("The generated SQL is not a query.")
            rows = cursor.fetchmany(MAX_ROWS + 1)
        except (sqlite3.Error, sqlite3.Warning, ValueError) as error:
            raise _rejection(error) from error
    if not all(_is_serializable(value) for row in rows for value in row):
        raise SqlRejected("The query returned binary or non-finite values.")
    return {
        "columns": [column[0] for column in cursor.description],
        "rows": [list(row) for row in rows[:MAX_ROWS]],
        "truncated": len(rows) > MAX_ROWS,
    }


def _snapshot(connection):
    rows = connection.execute(f"SELECT {', '.join(EMPLOYEE_COLUMNS)} FROM employee")
    return {row["id"]: dict(row) for row in rows}


def _diff(before, after):
    if before.keys() - after.keys():
        raise SqlRejected("The generated SQL would remove employees.")
    changes = []
    for employee_id, row in sorted(after.items()):
        old = before.get(employee_id)
        fields = {
            column: {"before": old[column] if old else None, "after": row[column]}
            for column in EMPLOYEE_COLUMNS
            if column != "id" and (row[column] != old[column] if old else row[column] is not None)
        }
        if fields:
            changes.append({
                "kind": "update" if old else "insert",
                "employee_id": employee_id,
                "name": " ".join(filter(None, (row["first_name"], row["last_name"]))),
                "fields": fields,
            })
    return changes


def _run_edit(db_path, statements, should_commit):
    if not statements or len(statements) > MAX_STATEMENTS:
        raise SqlRejected(f"An edit needs 1 to {MAX_STATEMENTS} statements.")
    with closing(connect(db_path)) as connection:
        _block_deletes(connection)
        connection.execute("BEGIN IMMEDIATE")
        try:
            before = _snapshot(connection)
            _guard(connection, db_path, allow_edit=True)
            for statement in statements:
                cursor = connection.execute(statement)
                if cursor.description is not None:
                    raise SqlRejected("The generated SQL is not an edit.")
            connection.set_authorizer(None)
            connection.set_progress_handler(None, 0)
            changes = _diff(before, _snapshot(connection))
            if should_commit(changes):
                connection.execute("COMMIT")
            return changes
        except (sqlite3.Error, sqlite3.Warning, ValueError) as error:
            raise _rejection(error) from error
        finally:
            connection.set_authorizer(None)
            connection.set_progress_handler(None, 0)
            if connection.in_transaction:
                connection.execute("ROLLBACK")


def preview_edit(db_path, statements):
    """Return the row changes an edit would make, then roll it back."""
    return _run_edit(db_path, statements, lambda changes: False)


def apply_edit(db_path, statements, expected_changes):
    """Commit an edit if it still makes the expected changes. Return whether it did."""
    return _run_edit(
        db_path, statements, lambda changes: changes == expected_changes
    ) == expected_changes
