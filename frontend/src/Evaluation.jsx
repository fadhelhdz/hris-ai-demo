import React, { useState } from 'react';
import { postData } from './api';
import { formatField } from './format';
import PageHeader from './PageHeader';
import PromptForm from './PromptForm';

export default function Evaluation({ examples }) {
  const [prompt, setPrompt] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const ask = async () => {
    setBusy(true);
    setResult(null);
    setError('');
    try {
      setResult(await postData('evaluation-ai', { content: prompt }));
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader icon="chart-line">Evaluation AI</PageHeader>
      <div className="card">
        <PromptForm
          label="Ask about employees, attendance, overtime or salaries"
          examples={examples}
          value={prompt}
          onChange={setPrompt}
          onSubmit={ask}
          busy={busy}
          action="Ask"
        />
        {error && <div className="alert alert-danger" role="alert">{error}</div>}
        {result && (
          <section className="preview" aria-label="Answer">
            <p className="answer">{result.answer}</p>
            <div className="table-responsive">
              <table className="table table-sm">
                <thead>
                  <tr>{result.columns.map((column, index) => <th key={index}>{column}</th>)}</tr>
                </thead>
                <tbody>
                  {result.rows.map((row, index) => (
                    <tr key={index}>
                      {row.map((value, cell) => (
                        <td key={cell}>{formatField(result.columns[cell], value)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {result.truncated && <p>Only the first {result.rows.length} rows are shown.</p>}
            <pre>{result.sql}</pre>
          </section>
        )}
      </div>
    </>
  );
}
