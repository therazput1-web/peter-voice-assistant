"""Section 11 item 11.2 — WebArena adapter tests.

Pure mapping tests: a real task dict copied from the harness repo's
``config_files/test.raw.json`` shape (task_id 0, shopping_admin),
the MockBrowserDriver (no real browser, no network), and a fake
accessibility-tree resolver. Nothing here runs WebArena.
"""

from __future__ import annotations

import pytest

from peter.computer.browser import MockBrowserDriver
from peter.external_benchmarks import webarena
from peter.external_benchmarks.webarena import (
    UnsupportedActionError,
    WebArenaError,
    evaluate_string_match,
    map_action_to_driver,
    parse_action,
    parse_task,
    resolve_start_url,
    summarize_results,
)

#: Task 0 from the harness's test.raw.json (values verbatim).
RAW_TASK_0 = {
    "sites": ["shopping_admin"],
    "task_id": 0,
    "require_login": True,
    "storage_state": "./.auth/shopping_admin_state.json",
    "start_url": "__SHOPPING_ADMIN__",
    "geolocation": None,
    "intent_template": "What is the top-{{n}} best-selling product in {{year}}",
    "instantiation_dict": {"n": 1, "year": 2022},
    "intent": "What is the top-1 best-selling product in 2022",
    "require_reset": False,
    "eval": {
        "eval_types": ["string_match"],
        "reference_answers": {"exact_match": "Quest Lumaflex\u2122 Band"},
        "reference_url": "",
        "program_html": [],
        "string_note": "",
        "reference_answer_raw_annotation": "Quest Lumaflex\u2122 Band",
    },
    "intent_template_id": 279,
}

RAW_TASK_3 = {
    "sites": ["shopping_admin"],
    "task_id": 3,
    "require_login": True,
    "storage_state": "./.auth/shopping_admin_state.json",
    "start_url": "__SHOPPING_ADMIN__",
    "intent": "What are the top-2 best-selling product in 2022",
    "require_reset": False,
    "eval": {
        "eval_types": ["string_match"],
        "reference_answers": {
            "must_include": ["Quest Lumaflex\u2122 Band", "Sprite Stasis Ball 65 cm"]
        },
        "reference_url": "",
        "program_html": [],
    },
}


def test_parse_raw_task_0() -> None:
    task = parse_task(RAW_TASK_0)
    assert task.task_id == 0
    assert task.intent == "What is the top-1 best-selling product in 2022"
    assert task.start_url == "__SHOPPING_ADMIN__"
    assert task.sites == ("shopping_admin",)
    assert task.require_login is True
    assert task.require_reset is False
    assert task.storage_state == "./.auth/shopping_admin_state.json"
    assert task.eval_types == ("string_match",)
    assert task.reference_answers == {"exact_match": "Quest Lumaflex\u2122 Band"}
    assert task.instantiation_dict == {"n": 1, "year": 2022}


def test_parse_generated_config_aliases() -> None:
    # Per-task configs from scripts/generate_test_data.py use "id"
    # and an "evaluators" list instead of "task_id" / "eval".
    task = parse_task({
        "id": 7,
        "intent": "Tell me the full address of all international airports",
        "start_url": "__MAP__",
        "evaluators": [{"func": "string_match"}],
    })
    assert task.task_id == 7
    assert task.eval_types == ("string_match",)


def test_parse_task_rejects_bad_input() -> None:
    with pytest.raises(WebArenaError):
        parse_task({"intent": "x", "start_url": "__MAP__"})  # no task_id
    with pytest.raises(WebArenaError):
        parse_task({"task_id": 1, "start_url": "__MAP__"})  # no intent
    with pytest.raises(WebArenaError):
        parse_task({"task_id": 1, "intent": "x"})  # no start_url
    with pytest.raises(WebArenaError):
        parse_task({"task_id": "1", "intent": "x", "start_url": "__MAP__"})
    with pytest.raises(WebArenaError):
        parse_task("not a dict")  # type: ignore[arg-type]


def test_resolve_start_url_placeholder() -> None:
    task = parse_task(RAW_TASK_0)
    env = {"SHOPPING_ADMIN": "http://shopping-admin.test:7780/admin"}
    assert resolve_start_url(task, env) == "http://shopping-admin.test:7780/admin"


def test_resolve_start_url_missing_env() -> None:
    task = parse_task(RAW_TASK_0)
    with pytest.raises(WebArenaError, match="SHOPPING_ADMIN"):
        resolve_start_url(task, {})


def test_resolve_start_url_literal_passthrough() -> None:
    task = parse_task({**RAW_TASK_0, "start_url": "https://example.test/shop"})
    assert resolve_start_url(task, {}) == "https://example.test/shop"


def test_resolve_start_url_rejects_non_http() -> None:
    task = parse_task({**RAW_TASK_0, "start_url": "file:///etc/passwd"})
    with pytest.raises(ValueError):
        resolve_start_url(task, {})


def test_parse_action_click_type_goto_stop() -> None:
    click = parse_action("click [12]")
    assert (click.verb, click.element_id) == ("click", 12)
    typed = parse_action("type [12] [hello world]")
    assert (typed.verb, typed.element_id, typed.text) == ("type", 12, "hello world")
    goto = parse_action("goto [https://example.test/shop]")
    assert (goto.verb, goto.url) == ("goto", "https://example.test/shop")
    stop = parse_action("stop [Quest Lumaflex Band]")
    assert (stop.verb, stop.text) == ("stop", "Quest Lumaflex Band")


def test_parse_action_rejects_malformed() -> None:
    with pytest.raises(WebArenaError):
        parse_action("click [abc]")
    with pytest.raises(WebArenaError):
        parse_action("type [12]")
    with pytest.raises(WebArenaError):
        parse_action("dance [12]")
    with pytest.raises(WebArenaError):
        parse_action("")


def test_map_click_and_type_through_mock_driver() -> None:
    driver = MockBrowserDriver()
    driver.add_page(
        "https://example.test/shop",
        text="Search the shop",
        elements={"search-box": {"text": "Search", "tag": "input"}},
    )
    driver.open_url("https://example.test/shop")
    resolver = {12: "#search-box"}.get
    assert map_action_to_driver(parse_action("click [12]"), driver, resolver)["ok"] is True
    assert driver.clicks == ["#search-box"]
    result = map_action_to_driver(parse_action("type [12] [yoga ball]"), driver, resolver)
    assert result["ok"] is True
    assert driver.find_element("#search-box")["value"] == "yoga ball"


def test_map_action_without_resolver_reports_unmapped() -> None:
    driver = MockBrowserDriver()
    driver.add_page("https://example.test/shop")
    driver.open_url("https://example.test/shop")
    result = map_action_to_driver(parse_action("click [99]"), driver, None)
    assert result["ok"] is False
    assert "99" in result["error"]


def test_map_unsupported_actions_report_the_gap() -> None:
    driver = MockBrowserDriver()
    for raw in ("scroll [down]", "hover [3]", "press [Enter]", "go_back", "new_tab"):
        result = map_action_to_driver(parse_action(raw), driver, None)
        assert result["ok"] is False
        assert "unsupported" in result


def test_map_stop_returns_the_answer_without_touching_the_driver() -> None:
    driver = MockBrowserDriver()
    result = map_action_to_driver(parse_action("stop [Quest Lumaflex Band]"), driver, None)
    assert result == {"ok": True, "stopped": True, "answer": "Quest Lumaflex Band"}
    assert driver.current_url() == ""


def test_map_goto_validates_the_url() -> None:
    driver = MockBrowserDriver()
    with pytest.raises(ValueError):
        map_action_to_driver(parse_action("goto [javascript:alert(1)]"), driver, None)


def test_evaluate_string_match_exact() -> None:
    ref = {"exact_match": "Quest Lumaflex\u2122 Band"}
    assert evaluate_string_match("Quest Lumaflex\u2122 Band", ref)["passed"] is True
    assert evaluate_string_match("Some other product", ref)["passed"] is False


def test_evaluate_string_match_must_include() -> None:
    ref = {"must_include": ["Quest Lumaflex\u2122 Band", "Sprite Stasis Ball 65 cm"]}
    good = "Top sellers: Quest Lumaflex\u2122 Band and Sprite Stasis Ball 65 cm"
    assert evaluate_string_match(good, ref)["passed"] is True
    assert evaluate_string_match("Only Quest Lumaflex\u2122 Band", ref)["passed"] is False


def test_evaluate_string_match_fuzzy() -> None:
    ref = {"fuzzy_match": ["There is no airport within 5 km"]}
    answer = "there is no airport within 5 km of Carnegie Mellon University"
    assert evaluate_string_match(answer, ref)["passed"] is True
    assert evaluate_string_match("Pittsburgh International Airport", ref)["passed"] is False


def test_summarize_results() -> None:
    rows = [
        {"task_id": 0, "passed": True},
        {"task_id": 1, "passed": False},
        {"task_id": 2, "passed": True},
    ]
    summary = summarize_results(rows)
    assert summary["benchmark"] == "webarena"
    assert summary["tasks_run"] == 3
    assert summary["passed"] == 2
    assert summary["success_rate"] == pytest.approx(2 / 3)


def test_summarize_results_rejects_empty_and_bad_rows() -> None:
    with pytest.raises(WebArenaError):
        summarize_results([])
    with pytest.raises(WebArenaError):
        summarize_results([{"task_id": 0, "passed": "yes"}])


def test_harness_constants() -> None:
    assert webarena.WEBARENA_REPO == "https://github.com/web-arena-x/webarena"
    assert webarena.WEBARENA_COMMIT == "dce04686a56253aefba7b18a4fa0937cf1dc987b"
    assert webarena.WEBARENA_LICENSE == "Apache-2.0"
    assert webarena.WEBARENA_TASK_COUNT == 812
    assert webarena.SITE_PLACEHOLDERS["__SHOPPING_ADMIN__"] == "SHOPPING_ADMIN"


def test_unsupported_action_error_is_a_value_error() -> None:
    assert issubclass(UnsupportedActionError, WebArenaError)
    assert issubclass(WebArenaError, ValueError)
