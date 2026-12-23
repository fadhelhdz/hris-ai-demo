# HRIS AI Demo

A small HR web app where you edit employee records and ask questions about attendance in plain Indonesian or English. A language model writes the SQL. The app checks it, shows exactly which rows an edit would change, and waits for confirmation before saving.

![Preview of a promotion request, showing the old and new role and salary with the generated SQL](docs/edit-preview.png)

It runs offline with scripted requests by default, or with Gemini for free-form requests. All employees and attendance records are synthetic.

## Architecture

```text
React (Vite)  ->  Flask API  ->  Assistant: offline examples or Gemini
                     |                |
                     |            generated SQL
                     v                v
                  SQLite  <-  SQL guard (authorizer, limits, preview)
```

- **Edit:** request → SQL → run in a transaction and roll back → before/after preview → confirm → run again and commit.
- **Question:** request → `SELECT` on a read-only connection → answer written from the returned rows. The page also shows the rows and SQL.

| Path | Contents |
| --- | --- |
| [`backend/hris/__init__.py`](backend/hris/__init__.py) | Flask app and API routes |
| [`backend/hris/assistants.py`](backend/hris/assistants.py) | Offline and Gemini assistants, prompts |
| [`backend/hris/sql_guard.py`](backend/hris/sql_guard.py) | SQL permissions, limits, edit preview and commit |
| [`backend/hris/proposals.py`](backend/hris/proposals.py) | Previewed edits waiting for confirmation |
| [`backend/hris/database.py`](backend/hris/database.py) | Schema and synthetic data generator |
| [`backend/evaluate_gemini.py`](backend/evaluate_gemini.py) | Live evaluation of generated SQL |
| [`frontend/src/`](frontend/src/) | Employees, Evaluation and Attendance pages |

## Implementation

**SQL permissions.** Generated SQL runs under [SQLite's authorizer](https://www.sqlite.org/c3ref/set_authorizer.html), which SQLite consults for each table, column and function while compiling a statement. Questions can only read the two HR tables. Edits can only insert into `employee` or update its columns other than `id`. Schema changes, `PRAGMA`, `ATTACH`, recursive queries and unlisted functions are refused, and other tables cannot even be counted. Employees cannot be deleted: a trigger on the edit connection also stops the hidden deletion in `INSERT OR REPLACE`. SQL gets two seconds to run. Queries return at most 100 rows, and results with binary or non-finite values are rejected.

**Preview and confirm.** The browser confirms an edit with a one-time ID, so it never sends SQL back. If the data changed in the meantime and the edit would no longer make the previewed changes, the app refuses it and asks for a new preview. Previews expire after ten minutes.

**Data rules.** `STRICT` tables and `CHECK` constraints reject values such as a progress of 101 or a salary stored as text, whatever the model writes.

**Gemini.** The first call returns SQL as structured JSON. Its prompt holds the schema plus company and role names, with no employee rows. For questions, a second call receives the query result and writes the answer.

**Changes from the original.** The first version of this project used PostgreSQL, two fine-tuned GPT-3.5 models and a LlamaIndex query engine, and ran generated edits immediately. This version uses SQLite and prompted Gemini calls, and adds the SQL guard, preview step, offline mode and tests.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Node.js 22.13+ or 24+. Verified on Windows with Python 3.12.13 and Node.js 24.14.1.

```powershell
cd frontend
npm ci
npm run build
cd ..

uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r backend\requirements-dev.txt

cd backend
..\.venv\Scripts\flask --app hris run
```

On macOS or Linux, use `.venv/bin/` in place of `.venv\Scripts\`. Open http://127.0.0.1:5000 and click any example request. The database is created on first start; run `python -m hris.database` from `backend` to reset it.

For free-form requests, set `GEMINI_API_KEY` and `GEMINI_MODEL`, then start the server with Gemini mode on:

```powershell
$env:HRIS_MODE = "gemini"
..\.venv\Scripts\flask --app hris run
```

For frontend development, keep Flask running and use `npm run dev` in `frontend`. Set `HRIS_DB` to store the database elsewhere.

Run the tests, which need no network or credentials:

```powershell
cd backend; ..\.venv\Scripts\python -m pytest
cd ..\frontend; npm test
```

## Results

**Offline.** 165 backend tests and 5 frontend tests pass. They cover every example request, blocked SQL, rollback, stale and expired previews, evaluation scoring, and Gemini failures using a stub client.

**Gemini.** `gemini-3.1-flash-lite` on 24 hand-written requests in Indonesian and English, final run on 2026-12-23. Each result was scored by running the generated SQL and comparing it with reference SQL:

| Request type | Correct | Check |
| --- | ---: | --- |
| Edits | 8 / 8 | Exactly the same row changes |
| Questions | 11 / 12 | Same rows and exact values, allowing extra columns and 0.5% rounding of fractions |
| Unsupported requests | 4 / 4 | 3 declined by the model, 1 blocked by the SQL guard |

The miss was "Berapa total jam kerja Maya Contoh…": the model added overtime to work hours, while the reference counts work hours only. The set is small and shares its author with the prompts, so treat it as a regression check, not an accuracy estimate. Requests and generated SQL are in [`docs/gemini-evaluation.json`](docs/gemini-evaluation.json).

To score the recorded SQL again without calling Gemini:

```powershell
cd backend
..\.venv\Scripts\python evaluate_gemini.py --rescore ..\docs\gemini-evaluation.json
```

To repeat the live run with the Gemini variables set (about two minutes, paced for a limit of 15 requests per minute):

```powershell
..\.venv\Scripts\python evaluate_gemini.py --output ..\docs\gemini-evaluation.json
```

## Limitations

- There is no login or role-based access. Anyone who can reach the server can read salaries and edit records, so run it locally only.
- The guard limits what SQL can do, not whether it matches the request. A wrong but permitted edit is caught only by reading the preview, and a wrong query can produce a confident answer. The SQL is shown for that reason.
- Gemini mode sends each request and the rows a question returns to Google. Use synthetic data.
- Offline mode recognizes only the example requests.
- Pending previews live in memory, so they are lost on restart and need a single server process.
- Attendance is read-only and covers June 2024.

## Credits and Licenses

- The interface is adapted from [Purple React](https://github.com/BootstrapDash/Purple-React) by BootstrapDash, under the [MIT License](licenses/purple-react.txt).
- The original question-answering engine followed LlamaIndex's [Text-to-SQL Guide](https://developers.llamaindex.ai/python/examples/index_structs/struct_indices/sqlindexdemo). Its code is not part of this version.
- Icons come from [Material Design Icons](https://pictogrammers.com/library/mdi/) and base styles from [Bootstrap 4](https://getbootstrap.com/docs/4.6/), both installed through npm under their own licenses.

No license has been chosen for the project's own code yet.
