"""GeminiAssistant with a stub client; no request leaves the machine."""

import json
from types import SimpleNamespace

import pytest

from hris.assistants import AssistantError, GeminiAssistant, UnsupportedRequest


def assistant(reply):
    calls = []

    def generate_content(**kwargs):
        calls.append(kwargs)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(text=reply)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    return GeminiAssistant("unused", "test-model", client), calls


def plan(statements, reason=""):
    return json.dumps({"statements": statements, "reason": reason})


def test_plan_sends_schema_and_returns_sql():
    gemini, calls = assistant(plan(["SELECT 1"]))
    assert gemini.plan_query("question", "SCHEMA TEXT") == "SELECT 1"
    assert calls[0]["model"] == "test-model"
    assert "SCHEMA TEXT" in calls[0]["config"]["system_instruction"]


def test_refusal_shows_reason():
    gemini, _ = assistant(plan([], "No such data."))
    with pytest.raises(UnsupportedRequest, match="No such data."):
        gemini.plan_edit("request", "")


@pytest.mark.parametrize("reply", ["not json", "[]", '{"statements": "x", "reason": ""}', "", None])
def test_malformed_reply(reply):
    gemini, _ = assistant(reply)
    with pytest.raises(AssistantError):
        gemini.plan_edit("request", "")


def test_error_detail_is_dropped():
    gemini, _ = assistant(ValueError("secret-key"))
    with pytest.raises(AssistantError) as caught:
        gemini.plan_query("question", "")
    assert "secret-key" not in str(caught.value)
