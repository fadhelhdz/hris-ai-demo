import React, { useEffect, useState } from 'react';
import { getData } from './api';
import { fullName } from './format';
import PageHeader from './PageHeader';

const FIRST_DAY = '2024-06-01';
const LAST_DAY = '2024-06-30';
const STATUS = {
  on_time: ['On time', 'success'],
  late: ['Late', 'warning'],
  leave: ['Leave', 'info'],
  absent: ['Absent', 'danger'],
};

export function shiftDay(day, offset) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + offset);
  return date.toISOString().slice(0, 10);
}

export default function Attendance() {
  const [day, setDay] = useState('2024-06-03');
  const [rows, setRows] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let current = true;
    setRows(null);
    setError('');
    getData(`attendance?date=${day}`).then(
      (data) => current && setRows(data),
      (reason) => current && setError(reason.message),
    );
    return () => {
      current = false;
    };
  }, [day]);

  return (
    <>
      <PageHeader icon="calendar-check">Attendance</PageHeader>
      <div className="card">
        <div className="day-picker">
          <button
            type="button"
            className="btn btn-light"
            disabled={day <= FIRST_DAY}
            onClick={() => setDay(shiftDay(day, -1))}
          >
            Previous day
          </button>
          <input
            type="date"
            className="form-control"
            aria-label="Attendance date"
            min={FIRST_DAY}
            max={LAST_DAY}
            value={day}
            onChange={(event) => event.target.value && setDay(event.target.value)}
          />
          <button
            type="button"
            className="btn btn-light"
            disabled={day >= LAST_DAY}
            onClick={() => setDay(shiftDay(day, 1))}
          >
            Next day
          </button>
        </div>
        {error && <div className="alert alert-danger" role="alert">{error}</div>}
        {rows?.length === 0 && <p>No attendance records for {day}.</p>}
        {rows?.length > 0 && (
          <div className="table-responsive">
            <table className="table table-striped">
              <thead>
                <tr>
                  <th>Name</th><th>Company</th><th>Status</th>
                  <th>Work hours</th><th>Overtime hours</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{fullName(row)}</td>
                    <td>{row.company || '–'}</td>
                    <td>
                      <span className={`badge badge-${STATUS[row.status][1]}`}>
                        {STATUS[row.status][0]}
                      </span>
                    </td>
                    <td>{row.work_hours}</td>
                    <td>{row.overtime_hours}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
