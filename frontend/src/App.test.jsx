import { cleanup, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import App from './App';
import { shiftDay } from './Attendance';

const employee = {
  id: 1, first_name: 'Alya', last_name: null, email: null, gender: null, role: 'HR',
  company: 'Example Studio', working_hours: 40, base_salary: 9000000, progress: 80,
};
const changes = [{
  kind: 'update', employee_id: 1, name: 'Alya', fields: { progress: { before: 80, after: 85 } },
}];
let replies;
let requests;

beforeEach(() => {
  requests = [];
  replies = {
    config: { mode: 'demo', edit_examples: ['Add 5 progress'], question_examples: ['Who?'] },
    employees: [employee],
    'employee-ai/preview': { proposal_id: 'p1', statements: ['UPDATE employee'], changes },
    'employee-ai/apply': { changes },
    'evaluation-ai': {
      answer: 'It is Alya.', sql: 'SELECT 1', columns: ['name'], rows: [['Alya']], truncated: false,
    },
  };
  vi.stubGlobal('fetch', async (url, options) => {
    const path = url.replace('/api/', '');
    requests.push([path, options && JSON.parse(options.body)]);
    const reply = replies[path] ?? [];
    return { ok: !reply.error, status: reply.error ? 422 : 200, json: async () => reply };
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const open = (path) =>
  render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
const posted = (path) => requests.filter(([name]) => name === path).map(([, body]) => body);

test('an edit is applied only after its preview is confirmed', async () => {
  open('/employees');
  await userEvent.click(await screen.findByText('Add 5 progress'));
  await userEvent.click(screen.getByRole('button', { name: 'Preview' }));
  await screen.findByText('UPDATE employee');
  expect(posted('employee-ai/apply')).toEqual([]);
  await userEvent.click(screen.getByRole('button', { name: 'Apply changes' }));
  await screen.findByText('Updated 1 employee(s).');
  expect(posted('employee-ai/apply')).toEqual([{ proposal_id: 'p1' }]);
});

test('changing the request discards the preview', async () => {
  open('/employees');
  await userEvent.click(await screen.findByText('Add 5 progress'));
  await userEvent.click(screen.getByRole('button', { name: 'Preview' }));
  await screen.findByText('UPDATE employee');
  await userEvent.type(screen.getByRole('textbox'), ' more');
  expect(screen.queryByText('Apply changes')).toBeNull();
});

test('server errors are shown', async () => {
  replies['evaluation-ai'] = { error: 'Not supported.' };
  open('/evaluation');
  await userEvent.click(await screen.findByText('Who?'));
  await userEvent.click(screen.getByRole('button', { name: 'Ask' }));
  expect((await screen.findByRole('alert')).textContent).toBe('Not supported.');
});

test('an answer is shown with its rows and SQL', async () => {
  open('/evaluation');
  await userEvent.click(await screen.findByText('Who?'));
  await userEvent.click(screen.getByRole('button', { name: 'Ask' }));
  await screen.findByText('It is Alya.');
  screen.getByText('SELECT 1');
});

test('attendance moves one calendar day at a time', async () => {
  open('/attendance');
  await userEvent.click(await screen.findByText('Next day'));
  await screen.findByText('No attendance records for 2024-06-04.');
  expect(requests.at(-1)[0]).toBe('attendance?date=2024-06-04');
  expect(shiftDay('2024-03-01', -1)).toBe('2024-02-29');
});
