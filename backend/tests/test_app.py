import pytest

from hris import create_app, database
from hris.assistants import AssistantError, DemoAssistant, create_assistant
from hris.examples import EDIT_EXAMPLES, QUESTION_EXAMPLES
from hris.proposals import LIFETIME_SECONDS, ProposalStore, UnknownProposal


def preview(client, content):
    return client.post("/api/employee-ai/preview", json={"content": content})


def test_seed_is_synthetic_and_repeatable(db_path):
    employees = database.list_employees(db_path)
    assert database.synthetic_rows() == database.synthetic_rows()
    assert len(employees) == 24
    assert all(row["email"].endswith("@example.com") for row in employees)


def test_attendance_by_day(client):
    assert len(client.get("/api/attendance?date=2024-06-03").json) == 24
    assert client.get("/api/attendance?date=2024-06-02").json == []
    for value in ("", "2024-6-3", "20240603", "x' OR 1=1"):
        assert client.get("/api/attendance", query_string={"date": value}).status_code == 400


@pytest.mark.parametrize("content", EDIT_EXAMPLES)
def test_edit_example_previews_then_applies(client, content):
    before = client.get("/api/employees").json
    proposal = preview(client, content)
    assert proposal.status_code == 200, proposal.json
    assert client.get("/api/employees").json == before

    body = {"proposal_id": proposal.json["proposal_id"]}
    applied = client.post("/api/employee-ai/apply", json=body)
    assert applied.json["changes"] == proposal.json["changes"]
    after = {row["id"]: row for row in client.get("/api/employees").json}
    for change in applied.json["changes"]:
        for column, values in change["fields"].items():
            assert after[change["employee_id"]][column] == values["after"]
    assert client.post("/api/employee-ai/apply", json=body).status_code == 404


@pytest.mark.parametrize("content", QUESTION_EXAMPLES)
def test_question_example(client, content):
    response = client.post("/api/evaluation-ai", json={"content": content})
    assert response.status_code == 200, response.json
    for row in response.json["rows"]:
        if isinstance(row[0], str):
            assert row[0] in response.json["answer"]


def test_answer_follows_the_database(client, db_path):
    with database.connect(db_path) as connection:
        connection.execute("UPDATE employee SET progress = 1 WHERE first_name = 'Yoga'")
    connection.close()
    response = client.post(
        "/api/evaluation-ai", json={"content": "Siapa karyawan dengan progres terendah?"}
    )
    assert response.json["answer"] == "Progres terendah: Yoga Fiktif (1%)."


def test_stale_preview_is_not_applied(client, db_path):
    proposal = preview(client, "Promosikan Joko Sampel menjadi Operations dengan kenaikan gaji 4 juta")
    with database.connect(db_path) as connection:
        connection.execute("UPDATE employee SET base_salary = 1 WHERE first_name = 'Joko'")
    connection.close()
    response = client.post(
        "/api/employee-ai/apply", json={"proposal_id": proposal.json["proposal_id"]}
    )
    assert response.status_code == 409
    joko = next(r for r in client.get("/api/employees").json if r["first_name"] == "Joko")
    assert joko["base_salary"] == 1


def test_expired_preview(db_path):
    now = [0]
    store = ProposalStore(clock=lambda: now[0])
    proposal_id = store.add(["UPDATE employee SET progress = 1"], [])
    now[0] = LIFETIME_SECONDS + 1
    with pytest.raises(UnknownProposal):
        store.apply(db_path, proposal_id)


@pytest.mark.parametrize("path", ["/api/employee-ai/preview", "/api/evaluation-ai"])
def test_bad_requests(client, path):
    assert client.post(path, json={"content": "delete everyone"}).status_code == 422
    assert client.post(path, json={"content": " "}).status_code == 422
    assert client.post(path, json=["content"]).status_code == 422
    assert client.post(path, json={"content": "x" * 1001}).status_code == 422
    assert client.post(path, data="content=x").status_code == 415


def test_apply_ignores_client_sql(client):
    response = client.post(
        "/api/employee-ai/apply",
        json={"proposal_id": ["x"], "statements": ["UPDATE employee SET progress = 0"]},
    )
    assert response.status_code == 404


def test_model_failure_is_generic(db_path):
    class Failing(DemoAssistant):
        def plan_query(self, content, schema):
            raise AssistantError("internal detail")

    client = create_app(db_path, Failing()).test_client()
    response = client.post("/api/evaluation-ai", json={"content": "x"})
    assert response.status_code == 502 and "internal detail" not in response.text


@pytest.mark.parametrize("sql", ["SELECT X'00'", "SELECT 9e999"])
def test_unserializable_result_is_a_clean_error(db_path, sql):
    class Fixed(DemoAssistant):
        def plan_query(self, content, schema):
            return sql

        def write_answer(self, content, result):
            raise AssertionError("The result must be rejected first.")

    client = create_app(db_path, Fixed()).test_client()
    response = client.post("/api/evaluation-ai", json={"content": "x"})
    assert response.status_code == 422
    assert "binary or non-finite" in response.json["error"]


def test_schema_description_has_no_employee_rows(db_path):
    description = database.describe(db_path)
    assert "Example Studio" in description
    assert "@example.com" not in description and "Alya" not in description


def test_gemini_settings_are_named_when_missing(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "model")
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        create_assistant("gemini")
    with pytest.raises(RuntimeError, match="HRIS_MODE"):
        create_assistant("other")
