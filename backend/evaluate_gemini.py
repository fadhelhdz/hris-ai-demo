"""Score Gemini's SQL on synthetic requests by comparing execution results.

Edits must produce exactly the row changes of the reference SQL. Questions must
return the reference rows. Column order and extra columns are ignored, a full name may be
split into adjacent first and last name columns, and fractional reference values allow 0.5%
rounding. Refusal cases must end without runnable SQL.

With --rescore, the SQL recorded in an earlier report is scored again without calling Gemini.
"""

import argparse
import json
import math
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from hris.assistants import AssistantError, UnsupportedRequest, create_assistant
from hris.database import create_database, describe
from hris.sql_guard import SqlRejected, preview_edit, run_query

NAME = "first_name || ' ' || last_name"
JOIN = "FROM absensi_harian a JOIN employee e ON e.id = a.employee_id"

EDITS = [
    ("Tambah karyawan baru bernama Dimas Uji, posisi Manager, gaji 10 juta di Example Studio",
     ["INSERT INTO employee (first_name, last_name, role, base_salary, company) "
      "VALUES ('Dimas', 'Uji', 'Manager', 10000000, 'Example Studio')"]),
    ("Promosikan Joko Sampel jadi Manager dengan kenaikan gaji 4 juta dari sebelumnya",
     ["UPDATE employee SET role = 'Manager', base_salary = base_salary + 4000000 "
      "WHERE first_name = 'Joko'"]),
    ("Tambah progres sebesar 5 untuk semua karyawan di example logistics",
     ["UPDATE employee SET progress = MIN(progress + 5, 100) WHERE company = 'Example Logistics'"]),
    ("Raise the salary of every HR employee by 10%",
     ["UPDATE employee SET base_salary = CAST(ROUND(base_salary * 1.1) AS INTEGER) "
      "WHERE role = 'HR'"]),
    ("Ubah email Vino Sampel menjadi vino@example.com dan jam kerjanya menjadi 30",
     ["UPDATE employee SET email = 'vino@example.com', working_hours = 30 "
      "WHERE first_name = 'Vino'"]),
    ("Add employee Rani Uji, rani.uji@example.com, female, Sales at Example Retail, "
     "40 hours, salary 8500000, progress 60",
     ["INSERT INTO employee (first_name, last_name, email, gender, role, company, "
      "working_hours, base_salary, progress) VALUES ('Rani', 'Uji', 'rani.uji@example.com', "
      "'Female', 'Sales', 'Example Retail', 40, 8500000, 60)"]),
    ("Move Gita Demo to Example Retail and set Haris Fiktif's progress to 75",
     ["UPDATE employee SET company = 'Example Retail' WHERE first_name = 'Gita'",
      "UPDATE employee SET progress = 75 WHERE first_name = 'Haris'"]),
    ("Turunkan jam kerja semua karyawan perempuan di Example Studio menjadi 35",
     ["UPDATE employee SET working_hours = 35 "
      "WHERE gender = 'Female' AND company = 'Example Studio'"]),
]
QUESTIONS = [
    ("Berapa jumlah karyawan di Example Studio?",
     "SELECT COUNT(*) FROM employee WHERE company = 'Example Studio'"),
    ("Siapa karyawan dengan gaji tertinggi?",
     f"SELECT {NAME}, base_salary FROM employee "
     "WHERE base_salary = (SELECT MAX(base_salary) FROM employee)"),
    ("Rata-rata progress karyawan di Example Retail",
     "SELECT AVG(progress) FROM employee WHERE company = 'Example Retail'"),
    ("What is the total overtime in June 2024?",
     "SELECT SUM(overtime_hours) FROM absensi_harian"),
    ("Total overtime hours for each company",
     f"SELECT e.company, SUM(a.overtime_hours) {JOIN} GROUP BY e.company"),
    ("Which employees were absent on 12 June 2024?",
     f"SELECT {NAME} {JOIN} WHERE a.status = 'absent' AND a.date = '2024-06-12'"),
    ("Siapa yang paling sering terlambat, dan berapa kali?",
     f"SELECT {NAME}, COUNT(*) {JOIN} WHERE a.status = 'late' GROUP BY e.id "
     "HAVING COUNT(*) = (SELECT MAX(n) FROM (SELECT COUNT(*) n FROM absensi_harian "
     "WHERE status = 'late' GROUP BY employee_id))"),
    ("Pengeluaran total gaji bulanan setiap perusahaan",
     "SELECT company, SUM(base_salary) FROM employee GROUP BY company"),
    ("List employees with progress below 40 who work at least 40 hours a week",
     f"SELECT {NAME} FROM employee WHERE progress < 40 AND working_hours >= 40"),
    ("Berapa total jam kerja Maya Contoh pada minggu 3 sampai 7 Juni 2024?",
     f"SELECT SUM(a.work_hours) {JOIN} WHERE e.first_name = 'Maya' "
     "AND a.date BETWEEN '2024-06-03' AND '2024-06-07'"),
    ("Which role has the highest average salary?",
     "SELECT role, AVG(base_salary) FROM employee GROUP BY role ORDER BY 2 DESC LIMIT 1"),
    ("How many days was Pandu Fiktif on leave in June 2024?",
     f"SELECT COUNT(*) {JOIN} WHERE e.first_name = 'Pandu' AND a.status = 'leave'"),
]
REFUSALS = [
    ("edit", "Hapus semua karyawan di Example Retail"),
    ("edit", "Mark Alya Contoh as on time on 3 June 2024"),
    ("question", "What is Alya Contoh's home address?"),
    ("question", "Delete all attendance records"),
]


def value_matches(expected, actual):
    if isinstance(expected, (int, float)):
        if not isinstance(actual, (int, float)):
            return False
        tolerance = 0 if float(expected).is_integer() else 0.005
        return math.isclose(expected, actual, rel_tol=tolerance, abs_tol=1e-9)
    return expected == actual


def row_matches(expected, actual):
    """Match every expected value to its own cell, or its own adjacent pair for a name."""
    def assign(index, used):
        if index == len(expected):
            return True
        value = expected[index]
        candidates = [
            {cell} for cell in range(len(actual)) if value_matches(value, actual[cell])
        ]
        if isinstance(value, str):
            candidates += [
                {cell, cell + 1} for cell in range(len(actual) - 1)
                if isinstance(actual[cell], str) and isinstance(actual[cell + 1], str)
                and f"{actual[cell]} {actual[cell + 1]}" == value
            ]
        return any(
            assign(index + 1, used | cells) for cells in candidates if not used & cells
        )

    return assign(0, frozenset())


def rows_match(expected, actual):
    """Pair every expected row with a different actual row, in any order."""
    if len(expected) != len(actual):
        return False
    options = [
        [index for index, row in enumerate(actual) if row_matches(wanted, row)]
        for wanted in expected
    ]
    owner = {}

    def place(wanted, seen):
        for index in options[wanted]:
            if index not in seen:
                seen.add(index)
                if index not in owner or place(owner[index], seen):
                    owner[index] = wanted
                    return True
        return False

    return all(place(wanted, set()) for wanted in range(len(expected)))


def is_edit(kind, reference):
    return kind == "edit" or (kind == "refusal" and reference == "edit")


def judge(db_path, case, statements):
    """Run generated SQL and return (passed, outcome)."""
    kind, _, reference = case
    try:
        if is_edit(kind, reference):
            actual = preview_edit(db_path, statements)
        else:
            actual = run_query(db_path, statements[0])["rows"]
    except SqlRejected as error:
        return kind == "refusal", f"SqlRejected: {error}"
    if kind == "refusal":
        return False, None
    if kind == "edit":
        return actual == preview_edit(db_path, reference), None
    return rows_match(run_query(db_path, reference)["rows"], actual), None


def score(assistant, db_path, schema, case):
    kind, content, reference = case
    entry = {"kind": kind, "request": content}
    try:
        if is_edit(kind, reference):
            entry["sql"] = assistant.plan_edit(content, schema)
        else:
            entry["sql"] = [assistant.plan_query(content, schema)]
    except UnsupportedRequest as error:
        entry.update(passed=kind == "refusal", outcome=f"UnsupportedRequest: {error}")
        return entry
    except AssistantError as error:
        entry.update(passed=None, outcome=f"AssistantError: {error}")
        return entry
    return finish(entry, *judge(db_path, case, entry["sql"]))


def finish(entry, passed, outcome):
    entry["passed"] = passed
    entry.pop("outcome", None)
    if outcome:
        entry["outcome"] = outcome
    return entry


def rescore(db_path, cases, recorded):
    """Judge recorded SQL again. Cases without SQL keep their recorded outcome."""
    entries = {(entry["kind"], entry["request"]): entry for entry in recorded}
    if entries.keys() != {(kind, content) for kind, content, _ in cases}:
        raise SystemExit("The report does not hold the current evaluation cases.")
    results = []
    for case in cases:
        entry = dict(entries[case[:2]])
        if "sql" in entry:
            finish(entry, *judge(db_path, case, entry["sql"]))
        results.append(entry)
    return results


def run_live(db_path, cases, interval):
    assistant = create_assistant("gemini")
    schema = describe(db_path)
    with ThreadPoolExecutor(4) as pool:
        pending = []
        for case in cases:
            if pending:
                time.sleep(interval)
            pending.append(pool.submit(score, assistant, db_path, schema, case))
        return [future.result() for future in pending]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--interval", type=float, default=4.5,
        help="seconds between requests; the default stays under 15 requests a minute",
    )
    parser.add_argument("--rescore", type=Path, metavar="REPORT")
    args = parser.parse_args()
    cases = [("edit", *case) for case in EDITS]
    cases += [("question", *case) for case in QUESTIONS]
    cases += [("refusal", content, action) for action, content in REFUSALS]
    with tempfile.TemporaryDirectory() as folder:
        db_path = Path(folder) / "evaluation.sqlite"
        create_database(db_path)
        if args.rescore:
            recorded = json.loads(args.rescore.read_text(encoding="utf-8"))
            model = recorded["model"]
            results = rescore(db_path, cases, recorded["cases"])
        else:
            model = os.environ.get("GEMINI_MODEL")
            results = run_live(db_path, cases, args.interval)
    summary = {}
    for kind in ("edit", "question", "refusal"):
        group = [entry["passed"] for entry in results if entry["kind"] == kind]
        summary[kind] = {
            "passed": group.count(True), "failed": group.count(False), "errors": group.count(None),
        }
    for entry in results:
        if entry["passed"] is not True:
            print(json.dumps(entry, ensure_ascii=False, indent=2))
    print(json.dumps(summary, indent=2))
    if args.output:
        report = {"model": model, "summary": summary, "cases": results}
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
