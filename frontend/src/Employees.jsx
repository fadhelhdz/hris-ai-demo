import React, { useCallback, useEffect, useState } from 'react';
import { getData, postData } from './api';
import { formatField, formatSalary, fullName, groupBy } from './format';
import PageHeader from './PageHeader';
import PromptForm from './PromptForm';

function progressColor(progress) {
  if (progress <= 25) return 'bg-danger';
  if (progress <= 50) return 'bg-warning';
  if (progress <= 75) return 'bg-info';
  return 'bg-success';
}

function Preview({ proposal, busy, onApply, onCancel }) {
  return (
    <section className="preview" aria-label="Preview">
      <h2>Preview: {proposal.changes.length} employee(s) affected</h2>
      <div className="table-responsive">
        <table className="table table-sm">
          <thead>
            <tr><th>Employee</th><th>Field</th><th>Before</th><th>After</th></tr>
          </thead>
          <tbody>
            {proposal.changes.flatMap((change) =>
              Object.entries(change.fields).map(([field, { before, after }]) => (
                <tr key={`${change.employee_id}-${field}`}>
                  <td>{change.name}{change.kind === 'insert' && ' (new)'}</td>
                  <td>{field}</td>
                  <td>{formatField(field, before)}</td>
                  <td>{formatField(field, after)}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
      <pre>{proposal.statements.join(';\n')}</pre>
      <button type="button" className="btn btn-gradient" disabled={busy} onClick={onApply}>
        Apply changes
      </button>
      <button type="button" className="btn btn-light ml-2" disabled={busy} onClick={onCancel}>
        Cancel
      </button>
    </section>
  );
}

export default function Employees({ examples }) {
  const [employees, setEmployees] = useState([]);
  const [prompt, setPrompt] = useState('');
  const [proposal, setProposal] = useState(null);
  const [notice, setNotice] = useState(null);
  const [busy, setBusy] = useState(false);

  const run = useCallback(async (task) => {
    setBusy(true);
    setNotice(null);
    try {
      await task();
    } catch (error) {
      setNotice({ type: 'danger', text: error.message });
    } finally {
      setBusy(false);
    }
  }, []);

  const load = useCallback(async () => setEmployees(await getData('employees')), []);

  useEffect(() => {
    run(load);
  }, [run, load]);

  const changePrompt = (value) => {
    setPrompt(value);
    setProposal(null);
  };

  const preview = () =>
    run(async () => {
      setProposal(null);
      setProposal(await postData('employee-ai/preview', { content: prompt }));
    });

  const apply = () =>
    run(async () => {
      const { proposal_id } = proposal;
      setProposal(null);
      const { changes } = await postData('employee-ai/apply', { proposal_id });
      setPrompt('');
      await load();
      setNotice({ type: 'success', text: `Updated ${changes.length} employee(s).` });
    });

  return (
    <>
      <PageHeader icon="account-edit">Employee AI</PageHeader>
      <div className="card">
        <PromptForm
          label="Describe the employee data to add or change"
          examples={examples}
          value={prompt}
          onChange={changePrompt}
          onSubmit={preview}
          busy={busy}
          action="Preview"
        />
        {proposal && (
          <Preview
            proposal={proposal}
            busy={busy}
            onApply={apply}
            onCancel={() => setProposal(null)}
          />
        )}
        {notice && <div className={`alert alert-${notice.type}`} role="alert">{notice.text}</div>}
      </div>
      {groupBy(employees, 'company').map(([company, rows]) => (
        <div className="card" key={company}>
          <h2>{company}</h2>
          <div className="table-responsive">
            <table className="table table-striped">
              <thead>
                <tr>
                  <th>Name</th><th>Role</th><th>Hours/week</th><th>Gender</th>
                  <th>Email</th><th>Base salary</th><th>Progress</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{fullName(row)}</td>
                    <td>{row.role || '–'}</td>
                    <td>{row.working_hours ?? '–'}</td>
                    <td>{row.gender || '–'}</td>
                    <td>{row.email || '–'}</td>
                    <td>{formatSalary(row.base_salary)}</td>
                    <td>
                      {row.progress == null ? '–' : (
                        <div className="progress" title={`${row.progress}%`}>
                          <div
                            className={`progress-bar ${progressColor(row.progress)}`}
                            style={{ width: `${row.progress}%` }}
                            role="progressbar"
                            aria-label={`Progress of ${fullName(row)}`}
                            aria-valuenow={row.progress}
                            aria-valuemin="0"
                            aria-valuemax="100"
                          />
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </>
  );
}
