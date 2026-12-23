"""Requests the offline assistant supports, with hand-written SQL.

The UI shows the same requests as clickable examples in both modes.
"""


def _money(value):
    return f"Rp {value:,.0f}".replace(",", ".")


EDIT_EXAMPLES = {
    "Tambah karyawan baru bernama Dimas Uji, posisi Manager, gaji 10 juta di Example Studio": [
        "INSERT INTO employee (first_name, last_name, role, base_salary, company) "
        "VALUES ('Dimas', 'Uji', 'Manager', 10000000, 'Example Studio')"
    ],
    "Promosikan Joko Sampel menjadi Operations dengan kenaikan gaji 4 juta": [
        "UPDATE employee SET role = 'Operations', base_salary = base_salary + 4000000 "
        "WHERE first_name = 'Joko' AND last_name = 'Sampel'"
    ],
    "Tambah progres sebesar 5 untuk semua karyawan di Example Retail": [
        "UPDATE employee SET progress = MIN(progress + 5, 100) WHERE company = 'Example Retail'"
    ],
    "Set Kirana Demo's working hours to 45 and email to kirana@example.com": [
        "UPDATE employee SET working_hours = 45, email = 'kirana@example.com' "
        "WHERE first_name = 'Kirana' AND last_name = 'Demo'"
    ],
    "Add employee Rani Uji (rani.uji@example.com, HR) and raise Maya Contoh's salary by 500000": [
        "INSERT INTO employee (first_name, last_name, email, role) "
        "VALUES ('Rani', 'Uji', 'rani.uji@example.com', 'HR')",
        "UPDATE employee SET base_salary = base_salary + 500000 "
        "WHERE first_name = 'Maya' AND last_name = 'Contoh'",
    ],
}

QUESTION_EXAMPLES = {
    "Siapa karyawan dengan progres terendah?": (
        "SELECT first_name || ' ' || last_name AS name, progress FROM employee "
        "WHERE progress = (SELECT MIN(progress) FROM employee) ORDER BY id",
        lambda rows: "Progres terendah: "
        + ", ".join(f"{name} ({progress}%)" for name, progress in rows) + ".",
    ),
    "Berapa total jam lembur di bulan Juni 2024?": (
        "SELECT SUM(overtime_hours) AS total_overtime_hours FROM absensi_harian "
        "WHERE date BETWEEN '2024-06-01' AND '2024-06-30'",
        lambda rows: f"Total lembur pada Juni 2024 adalah {rows[0][0]:g} jam.",
    ),
    "Which employee was late most often?": (
        "SELECT e.first_name || ' ' || e.last_name AS name, COUNT(*) AS late_days "
        "FROM absensi_harian AS a JOIN employee AS e ON e.id = a.employee_id "
        "WHERE a.status = 'late' GROUP BY e.id "
        "HAVING COUNT(*) = (SELECT MAX(days) FROM (SELECT COUNT(*) AS days "
        "FROM absensi_harian WHERE status = 'late' GROUP BY employee_id)) ORDER BY e.id",
        lambda rows: "Most late arrivals: "
        + ", ".join(f"{name} ({days} days)" for name, days in rows) + ".",
    ),
    "What is the average salary for each role?": (
        "SELECT role, ROUND(AVG(base_salary)) AS average_salary FROM employee "
        "WHERE role IS NOT NULL AND base_salary IS NOT NULL GROUP BY role "
        "ORDER BY average_salary DESC",
        lambda rows: "Average monthly salary by role: "
        + "; ".join(f"{role} {_money(salary)}" for role, salary in rows) + ".",
    ),
    "Who was on leave on 19 June 2024?": (
        "SELECT e.first_name || ' ' || e.last_name AS name "
        "FROM absensi_harian AS a JOIN employee AS e ON e.id = a.employee_id "
        "WHERE a.status = 'leave' AND a.date = '2024-06-19' ORDER BY e.id",
        lambda rows: "On leave on 19 June 2024: " + ", ".join(row[0] for row in rows) + "."
        if rows else "Nobody was on leave on 19 June 2024.",
    ),
}
