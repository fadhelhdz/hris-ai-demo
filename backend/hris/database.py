"""Synthetic SQLite database: schema, seed data and fixed read queries."""

import argparse
import random
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE employee (
    id INTEGER PRIMARY KEY,
    first_name TEXT NOT NULL CHECK (length(first_name) BETWEEN 1 AND 50),
    last_name TEXT CHECK (length(last_name) <= 50),
    email TEXT UNIQUE CHECK (length(email) <= 100),
    gender TEXT CHECK (gender IN ('Female', 'Male')),
    role TEXT CHECK (length(role) <= 50),
    company TEXT CHECK (length(company) <= 100),
    working_hours INTEGER CHECK (working_hours BETWEEN 0 AND 80), -- per week
    base_salary INTEGER CHECK (base_salary BETWEEN 0 AND 1000000000), -- monthly, IDR
    progress INTEGER CHECK (progress BETWEEN 0 AND 100) -- percent, higher is better
) STRICT;

CREATE TABLE absensi_harian ( -- daily attendance
    id INTEGER PRIMARY KEY,
    employee_id INTEGER NOT NULL REFERENCES employee (id),
    date TEXT NOT NULL, -- YYYY-MM-DD
    status TEXT NOT NULL CHECK (status IN ('on_time', 'late', 'leave', 'absent')),
    work_hours REAL NOT NULL,
    overtime_hours REAL NOT NULL,
    UNIQUE (employee_id, date)
) STRICT;
"""

EMPLOYEE_COLUMNS = (
    "id", "first_name", "last_name", "email", "gender",
    "role", "company", "working_hours", "base_salary", "progress",
)
COMPANIES = ("Example Studio", "Example Retail", "Example Logistics")
ROLES = {"Manager": 14, "Engineer": 11, "HR": 9, "Sales": 8, "Operations": 7, "Admin": 6}
PEOPLE = (
    ("Alya", "Contoh", "Female"), ("Bagas", "Sampel", "Male"),
    ("Citra", "Demo", "Female"), ("Damar", "Fiktif", "Male"),
    ("Elok", "Contoh", "Female"), ("Fikri", "Sampel", "Male"),
    ("Gita", "Demo", "Female"), ("Haris", "Fiktif", "Male"),
    ("Intan", "Contoh", "Female"), ("Joko", "Sampel", "Male"),
    ("Kirana", "Demo", "Female"), ("Luthfi", "Fiktif", "Male"),
    ("Maya", "Contoh", "Female"), ("Naufal", "Sampel", "Male"),
    ("Olivia", "Demo", "Female"), ("Pandu", "Fiktif", "Male"),
    ("Qonita", "Contoh", "Female"), ("Rizal", "Sampel", "Male"),
    ("Sekar", "Demo", "Female"), ("Teguh", "Fiktif", "Male"),
    ("Utami", "Contoh", "Female"), ("Vino", "Sampel", "Male"),
    ("Wulan", "Demo", "Female"), ("Yoga", "Fiktif", "Male"),
)
FIRST_DAY = date(2024, 6, 1)
LAST_DAY = date(2024, 6, 30)


def connect(db_path, read_only=False):
    uri = Path(db_path).resolve().as_uri() + ("?mode=ro" if read_only else "?mode=rw")
    connection = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=5)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def synthetic_rows():
    """Return the same employees and attendance on every call."""
    # random() is the only generator method whose sequence Python guarantees.
    draw = random.Random(2024).random
    roles = list(ROLES)
    employees, attendance = [], []
    for index, (first_name, last_name, gender) in enumerate(PEOPLE):
        role = roles[(index // len(COMPANIES)) % len(roles)]
        employees.append((
            index + 1, first_name, last_name,
            f"{first_name}.{last_name}@example.com".lower(), gender, role,
            COMPANIES[index % len(COMPANIES)],
            (35, 40, 45)[int(draw() * 3)],
            (ROLES[role] * 10 + int(draw() * 20)) * 100_000,
            20 + int(draw() * 76),
        ))
        lateness = 0.05 + draw() * 0.2
        for offset in range((LAST_DAY - FIRST_DAY).days + 1):
            day = FIRST_DAY + timedelta(days=offset)
            if day.weekday() >= 5:
                continue
            roll, overtime = draw(), draw()
            if roll < 0.03:
                status = "absent"
            elif roll < 0.08:
                status = "leave"
            elif roll < 0.08 + lateness:
                status = "late"
            else:
                status = "on_time"
            present = status in ("on_time", "late")
            attendance.append((
                index + 1, day.isoformat(), status,
                (7.0 if status == "late" else 8.0) if present else 0.0,
                float(int(overtime * 7) - 3) if present and overtime > 0.5 else 0.0,
            ))
    return employees, attendance


def create_database(db_path):
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    employees, attendance = synthetic_rows()
    with closing(sqlite3.connect(db_path)) as connection:
        connection.executescript(
            "DROP TABLE IF EXISTS absensi_harian; DROP TABLE IF EXISTS employee;" + SCHEMA
        )
        connection.executemany(
            f"INSERT INTO employee VALUES ({', '.join('?' * 10)})", employees
        )
        connection.executemany(
            "INSERT INTO absensi_harian "
            "(employee_id, date, status, work_hours, overtime_hours) VALUES (?, ?, ?, ?, ?)",
            attendance,
        )
        connection.commit()


def ensure_database(db_path):
    if not Path(db_path).exists():
        create_database(db_path)


def parse_day(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD.")
    return value


def list_employees(db_path):
    with closing(connect(db_path, read_only=True)) as connection:
        rows = connection.execute(
            f"SELECT {', '.join(EMPLOYEE_COLUMNS)} FROM employee ORDER BY id"
        )
        return [dict(row) for row in rows]


def list_attendance(db_path, day):
    with closing(connect(db_path, read_only=True)) as connection:
        rows = connection.execute(
            """
            SELECT a.id, a.employee_id, e.first_name, e.last_name, e.company,
                   a.date, a.status, a.work_hours, a.overtime_hours
            FROM absensi_harian AS a JOIN employee AS e ON e.id = a.employee_id
            WHERE a.date = ? ORDER BY e.id
            """,
            (day,),
        )
        return [dict(row) for row in rows]


def describe(db_path):
    """Describe the schema and category values for a prompt, without employee rows."""
    with closing(connect(db_path, read_only=True)) as connection:
        values = {
            column: [row[0] for row in connection.execute(
                f"SELECT DISTINCT {column} FROM employee "
                f"WHERE {column} IS NOT NULL ORDER BY 1 LIMIT 50"
            )]
            for column in ("company", "role")
        }
    return (
        f"{SCHEMA.strip()}\n\n"
        f"employee.company values: {', '.join(values['company'])}\n"
        f"employee.role values: {', '.join(values['role'])}\n"
        f"Attendance covers {FIRST_DAY} to {LAST_DAY}, weekdays only."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Recreate the synthetic demo database.")
    default = Path(__file__).resolve().parent.parent / "instance" / "hris_demo.sqlite"
    parser.add_argument("--path", type=Path, default=default)
    path = parser.parse_args().path
    create_database(path)
    print(f"Created {path}")
