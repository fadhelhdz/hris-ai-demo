import React from 'react';

export default function PromptForm({ label, examples, value, onChange, onSubmit, busy, action }) {
  const submit = (event) => {
    event.preventDefault();
    onSubmit();
  };

  return (
    <form onSubmit={submit}>
      <label htmlFor="prompt">{label}</label>
      <textarea
        id="prompt"
        className="form-control"
        rows="3"
        maxLength="1000"
        value={value}
        disabled={busy}
        onChange={(event) => onChange(event.target.value)}
      />
      <div className="examples">
        {examples.map((example) => (
          <button key={example} type="button" disabled={busy} onClick={() => onChange(example)}>
            {example}
          </button>
        ))}
      </div>
      <button type="submit" className="btn btn-gradient" disabled={busy || !value.trim()}>
        {busy ? 'Working…' : action}
      </button>
    </form>
  );
}
