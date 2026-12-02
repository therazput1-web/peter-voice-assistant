"""Section 11 item 11.1 — GAIA adapter tests.

Pure adapter tests: scoring, extraction, subset selection, file
classification, and the loader's gated-download behaviour. No
network, no real model, no real dataset: the loader is exercised
with injected fake downloaders/readers, and the runner's
question path with a fake ``run_fn``. Nothing here runs GAIA.
"""

from __future__ import annotations

import os

import pytest

from evals.benchmarks import run_gaia
from evals.benchmarks.run_gaia import _QuestionTimeout, run_one_question
from peter.external_benchmarks import gaia
from peter.external_benchmarks.gaia import (
    ADAPTER_VERSION,
    GAIA_CONFIG,
    GAIA_REPO,
    GAIA_REVISION,
    SUBSET_N,
    SUBSET_SEED,
    GaiaDownloadError,
    GaiaError,
)


def _rows(n: int = 30, level: int = 1) -> list[dict]:
    """Synthetic validation rows (task ids sort lexicographically)."""
    return [
        {
            "task_id": f"task-{i:02d}",
            "Question": f"What is {i} plus {i}?",
            "Level": level,
            "Final answer": str(2 * i),
            "file_name": "",
        }
        for i in range(n)
    ]


# --- normalisation / scoring -------------------------------------------


def test_normalize_answer_case_whitespace_punctuation() -> None:
    assert gaia.normalize_answer("  The  Quick, Brown Fox! ") == "quick brown fox"
    assert gaia.normalize_answer("NEW YORK") == "new york"


def test_normalize_answer_thousands_and_currency() -> None:
    assert gaia.normalize_answer("1,000") == "1000"
    assert gaia.normalize_answer("$5") == "5"
    assert gaia.normalize_answer("4.6") == "4.6"
    assert gaia.normalize_answer("An 1,234,567") == "1234567"


def test_normalize_answer_articles() -> None:
    assert gaia.normalize_answer("The Eiffel Tower") == "eiffel tower"
    assert gaia.normalize_answer("A cat") == "cat"


def test_score_answer_exact_and_variants() -> None:
    assert gaia.score_answer("90", "90") is True
    assert gaia.score_answer("  90 people ", "90 PEOPLE") is True
    assert gaia.score_answer("1,000", "1000") is True
    assert gaia.score_answer("$5", "5") is True


def test_score_answer_numeric_trailing_zero() -> None:
    assert gaia.score_answer("4.60", "4.6") is True
    assert gaia.score_answer("4.6", "4.7") is False


def test_score_answer_mismatch() -> None:
    assert gaia.score_answer("91", "90") is False
    assert gaia.score_answer("Paris", "London") is False
    assert gaia.score_answer("", "90") is False
    assert gaia.score_answer("90", "") is False


def test_score_answer_lists_order_insensitive() -> None:
    assert gaia.score_answer("red, blue", "Blue, red") is True
    assert gaia.score_answer("red, blue", "red, green") is False
    assert gaia.score_answer("red; blue", "blue, red") is True


def test_score_answer_single_comma_is_not_a_list() -> None:
    # "Paris, France" vs "Paris" must not pass as a list overlap.
    assert gaia.score_answer("Paris, France", "Paris") is False


# --- final-answer extraction -------------------------------------------


def test_extract_final_answer_marker() -> None:
    reply = (
        "I searched the web and found the enrolment.\n"
        "FINAL ANSWER: 90"
    )
    assert gaia.extract_final_answer(reply) == "90"


def test_extract_final_answer_last_marker_wins() -> None:
    reply = "FINAL ANSWER: 41\nHmm, let me double-check.\nFINAL ANSWER: 90"
    assert gaia.extract_final_answer(reply) == "90"


def test_extract_final_answer_marker_case_insensitive() -> None:
    assert gaia.extract_final_answer("final answer: Paris") == "Paris"


def test_extract_final_answer_fallback_last_line() -> None:
    reply = "From the web: the enrolment was 90.\nThe answer is 90."
    assert gaia.extract_final_answer(reply) == "The answer is 90."


def test_extract_final_answer_fallback_strips_path_prefix() -> None:
    assert gaia.extract_final_answer("From the web: 90") == "90"
    assert gaia.extract_final_answer("From on-device AI: 90") == "90"


def test_extract_final_answer_empty() -> None:
    assert gaia.extract_final_answer("") == ""
    assert gaia.extract_final_answer("   \n  ") == ""


# --- subset selection ----------------------------------------------------


def test_select_subset_deterministic() -> None:
    rows = _rows()
    first = gaia.select_subset(rows, level=1, n=SUBSET_N, seed=SUBSET_SEED)
    second = gaia.select_subset(rows, level=1, n=SUBSET_N, seed=SUBSET_SEED)
    assert [r["task_id"] for r in first] == [r["task_id"] for r in second]
    assert len(first) == SUBSET_N


def test_select_subset_different_seed_differs() -> None:
    rows = _rows()
    one = [r["task_id"] for r in gaia.select_subset(rows, seed=1)]
    two = [r["task_id"] for r in gaia.select_subset(rows, seed=2)]
    assert one != two


def test_select_subset_filters_level_and_caps_n() -> None:
    rows = _rows(10, level=1) + _rows(5, level=2)
    chosen = gaia.select_subset(rows, level=1, n=20, seed=7)
    assert len(chosen) == 10
    assert all(r["Level"] == 1 for r in chosen)
    chosen2 = gaia.select_subset(rows, level=2, n=3, seed=7)
    assert len(chosen2) == 3


def test_select_subset_sorted_pool_before_shuffle() -> None:
    # Reversing the input order must not change the selection.
    rows = _rows()
    forward = [r["task_id"] for r in gaia.select_subset(rows, seed=3)]
    backward = [r["task_id"] for r in gaia.select_subset(list(reversed(rows)), seed=3)]
    assert forward == backward


# --- question classification ---------------------------------------------


def test_file_type_of() -> None:
    assert gaia.file_type_of(None) == "none"
    assert gaia.file_type_of("") == "none"
    assert gaia.file_type_of("report.pdf") == "pdf"
    assert gaia.file_type_of("data.xlsx") == "spreadsheet"
    assert gaia.file_type_of("chart.png") == "image"
    assert gaia.file_type_of("clip.mp3") == "audio"
    assert gaia.file_type_of("notes.txt") == "text"
    assert gaia.file_type_of("script.py") == "code"
    assert gaia.file_type_of("bundle.zip") == "archive"
    assert gaia.file_type_of("weird.xyz") == "other"


def test_classify_question() -> None:
    plain = gaia.classify_question(_rows(1)[0])
    assert plain == {"task_id": "task-00", "level": 1, "needs_file": False,
                     "file_name": None, "file_type": "none"}
    with_file = gaia.classify_question(
        {"task_id": "abc", "Level": 1, "file_name": "sheet.xlsx"})
    assert with_file["needs_file"] is True
    assert with_file["file_name"] == "sheet.xlsx"
    assert with_file["file_type"] == "spreadsheet"


def test_build_gaia_prompt() -> None:
    prompt = gaia.build_gaia_prompt("What is 2+2?")
    assert "What is 2+2?" in prompt
    assert "FINAL ANSWER:" in prompt
    noted = gaia.build_gaia_prompt("What is in the file?",
                                   "The file could not be downloaded.")
    assert "could not be downloaded" in noted


# --- loader (injected fakes, no network) ---------------------------------


def test_load_validation_rows_with_fakes(tmp_path) -> None:
    rows = _rows(3)

    def fake_downloader(repo_file: str, token=None) -> str:
        assert repo_file == gaia.GAIA_VALIDATION_FILE
        return str(tmp_path / "metadata.level1.parquet")

    result = gaia.load_validation_rows(
        downloader=fake_downloader,
        parquet_reader=lambda path: [dict(r) for r in rows],
    )
    assert len(result) == 3
    assert result[0]["task_id"] == "task-00"


def test_load_validation_rows_missing_columns() -> None:
    def fake_downloader(repo_file: str, token=None) -> str:
        return "/nonexistent/metadata.level1.parquet"

    with pytest.raises(GaiaError, match="missing columns"):
        gaia.load_validation_rows(
            downloader=fake_downloader,
            parquet_reader=lambda path: [{"task_id": "x"}],
        )


def test_load_validation_rows_gated_401() -> None:
    def gated_downloader(repo_file: str, token=None) -> str:
        exc = RuntimeError("401 Client Error: Unauthorized for url")
        raise exc

    with pytest.raises(GaiaDownloadError) as excinfo:
        gaia.load_validation_rows(downloader=gated_downloader)
    assert excinfo.value.status == 401
    assert "gated" in str(excinfo.value)
    assert "HF_TOKEN" in str(excinfo.value)


def test_validation_file_info_sha256(tmp_path) -> None:
    target = tmp_path / "metadata.level1.parquet"
    target.write_bytes(b"fake-parquet-bytes")

    def fake_downloader(repo_file: str, token=None) -> str:
        return str(target)

    import hashlib

    info = gaia.validation_file_info(downloader=fake_downloader)
    assert info["sha256"] == hashlib.sha256(b"fake-parquet-bytes").hexdigest()
    assert info["path"] == str(target)


def test_dataset_identity_pinned() -> None:
    identity = gaia.dataset_identity()
    assert identity["repo"] == GAIA_REPO
    assert identity["config"] == GAIA_CONFIG
    assert identity["revision"] == GAIA_REVISION
    assert identity["validation_file"] == gaia.GAIA_VALIDATION_FILE


def test_summarize_results() -> None:
    assert gaia.summarize_results([])["score"] is None
    summary = gaia.summarize_results([
        {"passed": True, "level": 1, "attachment_unavailable": False},
        {"passed": False, "level": 1, "attachment_unavailable": True},
        {"passed": False, "level": 1, "attachment_unavailable": False},
    ])
    assert summary == {"attempted": 3, "passed": 1, "score": round(1 / 3, 4),
                       "by_level": {"1": {"total": 3, "passed": 1}},
                       "attachments_unavailable": 1}


# --- runner: one question with a fake run_fn ------------------------------


def _fake_run(reply: str, status: str | None = "done"):
    def _run(prompt: str) -> dict:
        return {"reply": reply, "agent_status": status, "steps": []}

    return _run


def test_run_one_question_pass(tmp_path) -> None:
    row = _rows(1)[0]  # "What is 0 plus 0?", expected "0"
    result = run_one_question(
        _fake_run("Working it out.\nFINAL ANSWER: 0"), row,
        timeout_s=60, project_tmp=str(tmp_path))
    assert result["passed"] is True
    assert result["predicted"] == "0"
    assert result["task_id"] == "task-00"
    assert result["attachment_unavailable"] is False


def test_run_one_question_wrong_answer_fails(tmp_path) -> None:
    row = _rows(1)[0]
    result = run_one_question(
        _fake_run("FINAL ANSWER: 42"), row,
        timeout_s=60, project_tmp=str(tmp_path))
    assert result["passed"] is False
    assert result["predicted"] == "42"


def test_run_one_question_loop_not_done_fails_even_if_right(tmp_path) -> None:
    row = _rows(1)[0]
    result = run_one_question(
        _fake_run("FINAL ANSWER: 0", status="needs_clarification"), row,
        timeout_s=60, project_tmp=str(tmp_path))
    assert result["passed"] is False
    assert "needs_clarification" in result["detail"]


def test_run_one_question_timeout_is_a_failure_not_a_crash(tmp_path) -> None:
    def slow(prompt: str) -> dict:
        raise _QuestionTimeout("exceeded 5s")

    row = _rows(1)[0]
    result = run_one_question(slow, row, timeout_s=5,
                              project_tmp=str(tmp_path))
    assert result["passed"] is False
    assert "timeout" in result["detail"]


def test_run_one_question_error_is_a_failure_not_a_crash(tmp_path) -> None:
    def broken(prompt: str) -> dict:
        raise RuntimeError("boom")

    row = _rows(1)[0]
    result = run_one_question(broken, row, timeout_s=60,
                              project_tmp=str(tmp_path))
    assert result["passed"] is False
    assert "RuntimeError" in result["detail"]


def test_run_one_question_missing_attachment_still_runs(tmp_path) -> None:
    row = dict(_rows(1)[0])
    row["file_name"] = "sheet.xlsx"

    def gated(repo_file: str, token=None) -> str:
        raise RuntimeError("401 Client Error: Unauthorized")

    result = run_one_question(
        _fake_run("FINAL ANSWER: 0"), row, timeout_s=60,
        project_tmp=str(tmp_path), attachment_downloader=gated)
    assert result["needs_file"] is True
    assert result["attachment_unavailable"] is True
    assert result["attachment_available"] is False
    assert result["passed"] is True  # right answer still counts


def test_run_one_question_attachment_downloaded(tmp_path) -> None:
    src = tmp_path / "sheet.xlsx"
    src.write_bytes(b"fake-xlsx")
    row = dict(_rows(1)[0])
    row["file_name"] = "sheet.xlsx"

    def downloader(repo_file: str, token=None) -> str:
        assert repo_file.endswith("sheet.xlsx")
        return str(src)

    project_tmp = tmp_path / "project"
    project_tmp.mkdir()
    result = run_one_question(
        _fake_run("FINAL ANSWER: 0"), row, timeout_s=60,
        project_tmp=str(project_tmp), attachment_downloader=downloader)
    assert result["attachment_available"] is True
    assert result["attachment_unavailable"] is False
    assert (project_tmp / "sheet.xlsx").exists()


# --- runner: blocked report ------------------------------------------------


def test_run_blocked_when_dataset_gated(monkeypatch) -> None:
    monkeypatch.setattr(
        run_gaia, "resolve_model",
        lambda name: {"name": "fake.gguf", "path": "/fake.gguf", "size_mb": 1.0})
    monkeypatch.setattr(
        gaia, "load_validation_rows",
        lambda **kwargs: (_ for _ in ()).throw(
            GaiaDownloadError("gated (HTTP 401)", status=401)))

    report = run_gaia.run(level=1, n=20, seed=SUBSET_SEED, token=None)
    assert report["status"] == "blocked"
    assert report["summary"]["score"] is None
    assert report["summary"]["attempted"] == 0
    assert report["results"] == []
    assert report["blocker"]["status"] == 401
    assert "HF_TOKEN" in report["blocker"]["unblock"]
    assert report["subset"]["task_ids"] is None
    assert report["adapter_version"] == ADAPTER_VERSION
    assert "SUBSET" in report["notes"][1]


def test_resolve_model_missing_file(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(os.path, "expanduser", lambda p: str(tmp_path))
    with pytest.raises(GaiaError, match="not found"):
        run_gaia.resolve_model("no-such-model.gguf")


def test_adapter_version_recorded() -> None:
    assert ADAPTER_VERSION == "1.0.0"
    assert run_gaia.RUNNER_VERSION == "1.0.0"
