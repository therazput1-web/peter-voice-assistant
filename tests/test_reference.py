"""Anaphora / reference resolution (Phase 2, A2.5)."""

from peter.reference import RecentState, resolve


def _state(**kwargs):
    return RecentState(**kwargs)


def test_call_last_contact() -> None:
    state = _state(last_contact={"name": "Mom", "number": "9876543210"})
    result = resolve("usko call karo", state)
    assert result is not None
    assert result["action"] == "call"
    assert result["target"]["name"] == "Mom"
    assert "Mom" in result["note"]


def test_call_without_contact_is_none() -> None:
    assert resolve("usko call karo", _state()) is None


def test_call_needs_pronoun() -> None:
    state = _state(last_contact={"name": "Mom", "number": "1"})
    assert resolve("call mom", state) is None  # a name, not a reference


def test_delete_last_expense() -> None:
    state = _state(last_expense={"id": 3, "amount": 100.0, "note": "chai"})
    result = resolve("wahi wala kharcha delete karo", state)
    assert result is not None
    assert result["action"] == "delete_expense"
    assert result["target"]["id"] == 3
    assert "100" in result["note"]


def test_delete_expense_variants() -> None:
    state = _state(last_expense={"id": 1, "amount": 50.0, "note": "bus"})
    assert resolve("us kharche ko hatao", state)["action"] == "delete_expense"
    assert resolve("wo wala kharcha mitao", state)["action"] == "delete_expense"


def test_delete_expense_without_expense_is_none() -> None:
    assert resolve("wahi wala kharcha delete karo", _state()) is None


def test_delete_last_deadline() -> None:
    state = _state(last_deadline={"id": 2, "title": "DBMS", "due": "2026-12-10"})
    result = resolve("wahi wala deadline delete karo", state)
    assert result is not None
    assert result["action"] == "delete_deadline"
    assert result["target"]["title"] == "DBMS"


def test_weather_last_city() -> None:
    state = _state(last_city="Delhi")
    result = resolve("uska mausam kaisa hai", state)
    assert result is not None
    assert result["action"] == "weather_city"
    assert result["target"] == "Delhi"


def test_weather_without_city_is_none() -> None:
    assert resolve("uska mausam kaisa hai", _state()) is None


def test_remind_about_last_topic() -> None:
    state = _state(last_topic="DBMS assignment")
    result = resolve("usko yaad dilao", state)
    assert result is not None
    assert result["action"] == "remind_about"
    assert result["target"] == "DBMS assignment"


def test_plain_query_is_none() -> None:
    state = _state(last_contact={"name": "Mom", "number": "1"},
                   last_expense={"id": 1, "amount": 5.0, "note": "x"})
    assert resolve("what is the time", state) is None
    assert resolve("", state) is None


def test_state_from_store(tmp_path) -> None:
    from peter.store import PeterStore

    store = PeterStore(str(tmp_path / "peter.db"))
    store.conn.execute(
        "INSERT INTO expenses(amount, note, date, created_at) "
        "VALUES (250, 'books', '2026-11-30', '2026-11-30 10:00:00')"
    )
    store.conn.execute(
        "INSERT INTO contacts(name, phone) VALUES ('Mom', '9876543210')"
    )
    store.conn.commit()
    state = RecentState.from_store(store)
    assert state.last_expense["note"] == "books"
    assert state.last_contact["name"] == "Mom"
    result = resolve("wahi wala kharcha delete karo", state)
    assert result["action"] == "delete_expense"
    store.close()
