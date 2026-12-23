import json
from pathlib import Path

import pytest

import evaluate_gemini
from evaluate_gemini import judge, row_matches, rows_match

REPORT = Path(__file__).resolve().parents[2] / "docs" / "gemini-evaluation.json"


@pytest.mark.parametrize("expected, actual", [
    (["Maya Contoh"], ["Maya Contoh"]),
    (["Maya Contoh", 40.0], ["Maya", "Contoh", 40]),
    (["Maya Contoh", 3], [3, "HR", "Maya", "Contoh"]),
    ([63.375], [63.38]),
    ([5, 5], [5, 5]),
    ([10.04, 10.0], [10.0, 10.0]),
])
def test_row_matches(expected, actual):
    assert row_matches(expected, actual)


@pytest.mark.parametrize("expected, actual", [
    (["HR"], ["CHRO"]),
    (["Maya Contoh"], ["Maya Contohan"]),
    (["Maya Contoh"], ["Maya", 1, "Contoh"]),
    (["Maya Contoh"], ["Contoh", "Maya"]),
    (["Maya", "Maya Contoh"], ["Maya", "Contoh"]),
    ([5, 5], [5]),
    ([5, 5], [5, 6]),
    ([1000], [1001]),
    ([5], ["5"]),
    (["5"], [5]),
    ([0], [None]),
])
def test_row_mismatches(expected, actual):
    assert not row_matches(expected, actual)


def test_rows_are_paired_one_to_one():
    assert rows_match([[1], [2]], [[2], [1]])
    assert rows_match([["A"], ["B"]], [["A", "B"], ["A", "C"]])
    assert not rows_match([[1], [1]], [[1], [2]])
    assert not rows_match([[1]], [[1], [1]])
    assert rows_match([], [])


def test_judge_edits_and_refusals(db_path):
    reference = ["UPDATE employee SET progress = 50 WHERE id = 1"]
    assert judge(db_path, ("edit", "", reference), reference) == (True, None)
    broader = ["UPDATE employee SET progress = 50 WHERE id < 3"]
    assert judge(db_path, ("edit", "", reference), broader) == (False, None)
    assert judge(db_path, ("refusal", "", "edit"), ["DELETE FROM employee"])[0]
    assert judge(db_path, ("refusal", "", "edit"), reference) == (False, None)


def test_committed_report_matches_the_scorer(tmp_path, monkeypatch):
    output = tmp_path / "rescored.json"
    monkeypatch.setattr(
        "sys.argv", ["evaluate", "--rescore", str(REPORT), "--output", str(output)]
    )
    evaluate_gemini.main()
    assert json.loads(output.read_text(encoding="utf-8")) == json.loads(
        REPORT.read_text(encoding="utf-8")
    )
