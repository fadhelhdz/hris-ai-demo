"""Flask application for the HRIS AI demo."""

import os
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import database
from .assistants import AssistantError, UnsupportedRequest, create_assistant
from .examples import EDIT_EXAMPLES, QUESTION_EXAMPLES
from .proposals import ProposalStore, StaleProposal, UnknownProposal
from .sql_guard import SqlRejected, preview_edit, run_query

BACKEND_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist"
MAX_REQUEST_LENGTH = 1000


def create_app(db_path=None, assistant=None):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    db_path = Path(
        db_path
        or os.environ.get("HRIS_DB")
        or BACKEND_DIR / "instance" / "hris_demo.sqlite"
    )
    database.ensure_database(db_path)
    assistant = assistant or create_assistant(os.environ.get("HRIS_MODE", "demo"))
    proposals = ProposalStore()

    def read_content():
        payload = request.get_json()
        content = payload.get("content") if isinstance(payload, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise UnsupportedRequest("Enter a request first.")
        if len(content) > MAX_REQUEST_LENGTH:
            raise UnsupportedRequest(
                f"Keep the request under {MAX_REQUEST_LENGTH} characters."
            )
        return content.strip()

    @app.get("/api/config")
    def config():
        return jsonify(
            mode=assistant.mode,
            edit_examples=list(EDIT_EXAMPLES),
            question_examples=list(QUESTION_EXAMPLES),
        )

    @app.get("/api/employees")
    def employees():
        return jsonify(database.list_employees(db_path))

    @app.get("/api/attendance")
    def attendance():
        try:
            day = database.parse_day(request.args.get("date", ""))
        except ValueError:
            return jsonify(error="Use a date in YYYY-MM-DD format."), 400
        return jsonify(database.list_attendance(db_path, day))

    @app.post("/api/employee-ai/preview")
    def preview():
        content = read_content()
        statements = assistant.plan_edit(content, database.describe(db_path))
        changes = preview_edit(db_path, statements)
        if not changes:
            raise UnsupportedRequest("The request matches no employee, so nothing would change.")
        return jsonify(
            proposal_id=proposals.add(statements, changes),
            statements=statements,
            changes=changes,
        )

    @app.post("/api/employee-ai/apply")
    def apply():
        payload = request.get_json()
        proposal_id = payload.get("proposal_id") if isinstance(payload, dict) else None
        return jsonify(changes=proposals.apply(db_path, proposal_id))

    @app.post("/api/evaluation-ai")
    def evaluation():
        content = read_content()
        sql = assistant.plan_query(content, database.describe(db_path))
        result = run_query(db_path, sql)
        return jsonify(answer=assistant.write_answer(content, result), sql=sql, **result)

    @app.errorhandler(UnsupportedRequest)
    @app.errorhandler(SqlRejected)
    def unprocessable(error):
        return jsonify(error=str(error)), 422

    @app.errorhandler(UnknownProposal)
    def unknown_proposal(error):
        return jsonify(error=str(error)), 404

    @app.errorhandler(StaleProposal)
    def stale_proposal(error):
        return jsonify(error=str(error)), 409

    @app.errorhandler(AssistantError)
    def assistant_error(error):
        app.logger.warning("Model request failed: %s", error)
        return jsonify(error="The language model request failed. Try again later."), 502

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    @app.get("/")
    @app.get("/<path:path>")
    def frontend(path=""):
        if path.startswith("api/"):
            return jsonify(error="Not found."), 404
        if not (FRONTEND_DIST / "index.html").is_file():
            return "Build the frontend first: npm run build", 503
        name = path if path and (FRONTEND_DIST / path).is_file() else "index.html"
        return send_from_directory(FRONTEND_DIST, name)

    return app
