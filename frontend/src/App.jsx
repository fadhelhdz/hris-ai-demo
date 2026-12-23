import React, { useEffect, useState } from 'react';
import { Navigate, NavLink, Route, Routes } from 'react-router-dom';
import { getData } from './api';
import Attendance from './Attendance';
import Employees from './Employees';
import Evaluation from './Evaluation';

const PAGES = [
  { path: '/employees', label: 'Employees', icon: 'account-group' },
  { path: '/evaluation', label: 'Evaluation', icon: 'chart-line' },
  { path: '/attendance', label: 'Attendance', icon: 'calendar-check' },
];

export default function App() {
  const [config, setConfig] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    getData('config').then(setConfig, (reason) => setError(reason.message));
  }, []);

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Main">
        <div className="brand">HRIS AI</div>
        {PAGES.map(({ path, label, icon }) => (
          <NavLink key={path} to={path}>
            {label}
            <i className={`mdi mdi-${icon}`} aria-hidden="true" />
          </NavLink>
        ))}
        {config && (
          <span className="mode">{config.mode === 'demo' ? 'Offline demo' : 'Gemini mode'}</span>
        )}
      </nav>
      <main>
        {error && <div className="alert alert-danger" role="alert">{error}</div>}
        {config && (
          <Routes>
            <Route path="/employees" element={<Employees examples={config.edit_examples} />} />
            <Route path="/evaluation" element={<Evaluation examples={config.question_examples} />} />
            <Route path="/attendance" element={<Attendance />} />
            <Route path="*" element={<Navigate to="/employees" replace />} />
          </Routes>
        )}
        <footer>
          Interface adapted from{' '}
          <a href="https://github.com/BootstrapDash/Purple-React">Purple React</a> by BootstrapDash.
          All records are synthetic.
        </footer>
      </main>
    </div>
  );
}
