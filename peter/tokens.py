"""Token usage + monthly API cost controls (P4.1 P3 item 88).

Before this module the only token accounting was a reporting stub:
``peter.analytics`` summed token counts from trace entries, and no
turn ever recorded any ("0 turns recorded token counts"). There was
no monthly total, no cost, no cap and no alert anywhere.

:class:`TokenLedger` is the ledger that fixes the recording half.
It is a small SQLite database (stdlib only) at
``~/.peter/token_usage.db`` — never in the repo — with one row per
LLM call:

* ``provider`` / ``model`` — which backend answered ("local",
  "gemini", ...); the model name when the provider reports one.
* ``prompt_tokens`` / ``completion_tokens`` — NULL when the provider
  does not report them. A NULL is recorded honestly as unknown; it
  is NEVER estimated from characters, so a monthly total is always
  "tokens actually reported", and ``calls_with_unknown_tokens`` says
  how many calls contributed nothing to it.

The other half — where counts come from — is the choke point in
:meth:`peter.brain.Brain.ask` (and the assistant's own LLM calls,
``peter.assistant``): after a provider answers, the wrapper reads
the provider's ``last_usage`` attribute when it has one
(:func:`usage_from_provider`) and records it. No provider in the
repo exposes ``last_usage`` today — ``peter.providers`` returns
plain strings, ``peter.llm.LocalLLM.ask`` discards llama.cpp's
usage dict, and ``peter.gemini.ask_gemini`` discards Gemini's
``usageMetadata`` — so live calls currently record with unknown
counts until those modules expose usage (out of this slice's scope:
``llm.py`` / ``providers.py`` / ``gemini.py`` belong to other P3
workers). The ledger, the cap and the cost math are fully wired and
verified with providers that DO report usage; the gap is named in
:func:`monthly_totals`'s ``unknown_calls`` and in the tracker row,
not hidden.

Monthly cap + cost:

* :meth:`TokenLedger.set_monthly_cap` — a token budget for the
  current month (None = no cap, the default: nothing changes
  behaviour until the user sets one). :meth:`cap_status` reports
  used / remaining / alert (80% by default) / exceeded, and
  :meth:`check_before_call` is the enforcement point the brain
  consults before spending: it refuses (allowed=False) only when a
  cap is set AND already exceeded. A cap can only ever bite on
  tokens actually recorded — unknown-count calls cannot count
  against it, and the status says so.
* :meth:`TokenLedger.set_rates` / :meth:`monthly_cost` — cost from
  recorded tokens and caller-configured per-1k-token rates, in USD.
  NO rates are built in and none are invented: without a configured
  rate for a provider, its tokens are reported as unpriced and the
  month's cost is None with a note saying which providers lack
  rates. Rates come from the provider's documented pricing, set by
  the user (or a later config step) — never guessed here.
  :meth:`TokenLedger.daily_cost_breakdown` and
  :meth:`TokenLedger.cost_by_model` aggregate the same recorded
  rows per day and per (provider, model); both report unpriced
  tokens as unknown cost, never as $0.
"""

from __future__ import annotations

import datetime
import os
import sqlite3

#: Default ledger location: the user's own profile folder, never the
#: repo. Override by passing ``db_path`` (tests use a temp file).
DEFAULT_PATH = os.path.join(os.path.expanduser("~"), ".peter",
                            "token_usage.db")

#: Fraction of the cap at which the status flips to "alert".
DEFAULT_ALERT_FRACTION = 0.8

_SCHEMA = """
CREATE TABLE IF NOT EXISTS token_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    source TEXT NOT NULL DEFAULT 'brain'
);
CREATE TABLE IF NOT EXISTS token_config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def usage_from_provider(provider) -> tuple[int | None, int | None]:
    """(prompt_tokens, completion_tokens) a provider reports, or (None, None).

    Reads the provider's ``last_usage`` attribute when it has one —
    a dict with ``prompt_tokens`` / ``completion_tokens`` (llama.cpp
    usage dicts and Gemini ``usageMetadata`` both use those names).
    A provider without it reports nothing, and the call is recorded
    with unknown counts rather than an invented number.
    """
    usage = getattr(provider, "last_usage", None)
    if not isinstance(usage, dict):
        return None, None
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    try:
        prompt = int(prompt) if prompt is not None else None
    except (TypeError, ValueError):
        prompt = None
    try:
        completion = int(completion) if completion is not None else None
    except (TypeError, ValueError):
        completion = None
    if prompt is not None and prompt < 0:
        prompt = None
    if completion is not None and completion < 0:
        completion = None
    return prompt, completion


def _month_key(year: int | None, month: int | None) -> str:
    now = datetime.datetime.now()
    year = now.year if year is None else year
    month = now.month if month is None else month
    return f"{year:04d}-{month:02d}"


class TokenLedger:
    """One row per LLM call + monthly cap / cost, in SQLite."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or DEFAULT_PATH
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        """Close the database connection."""
        try:
            self.conn.close()
        except sqlite3.Error:
            pass

    # -- recording ---------------------------------------------------
    def record(self, provider: str, model: str | None = None,
               prompt_tokens: int | None = None,
               completion_tokens: int | None = None,
               source: str = "brain") -> int:
        """Record one LLM call. Returns the row id.

        Token counts may be None (unknown — the provider did not
        report them). Negative counts are rejected: a negative token
        count is a bug, not a usage record.
        """
        for name, value in (("prompt_tokens", prompt_tokens),
                            ("completion_tokens", completion_tokens)):
            if value is not None and int(value) < 0:
                raise ValueError(f"{name} must be >= 0, got {value!r}")
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor = self.conn.execute(
            "INSERT INTO token_calls"
            " (ts, provider, model, prompt_tokens, completion_tokens,"
            " source) VALUES (?, ?, ?, ?, ?, ?)",
            (ts, str(provider), model,
             None if prompt_tokens is None else int(prompt_tokens),
             None if completion_tokens is None else int(completion_tokens),
             str(source or "brain")),
        )
        self.conn.commit()
        return int(cursor.lastrowid or 0)

    def record_from_provider(self, provider, model: str | None = None,
                             source: str = "brain") -> int:
        """Record a call from a provider object (brain choke point).

        Reads ``last_usage`` via :func:`usage_from_provider`; a
        provider that reports nothing is still recorded, with unknown
        counts — the call happened, and the ledger says the tokens
        are unknown instead of silently dropping the call.
        """
        prompt, completion = usage_from_provider(provider)
        name = getattr(provider, "name", None) or "unknown"
        return self.record(name, model=model, prompt_tokens=prompt,
                           completion_tokens=completion, source=source)

    # -- monthly totals ----------------------------------------------
    def monthly_totals(self, year: int | None = None,
                       month: int | None = None) -> dict:
        """Recorded tokens for one month (this month by default).

        Only tokens providers actually reported are summed; calls
        with unknown counts are counted separately in
        ``calls_with_unknown_tokens`` so a total of 0 never looks
        like "no usage" when calls happened but reported nothing.
        """
        key = _month_key(year, month)
        row = self.conn.execute(
            "SELECT COUNT(*) AS calls,"
            " COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,"
            " COALESCE(SUM(completion_tokens), 0) AS completion_tokens,"
            " COALESCE(SUM(CASE WHEN prompt_tokens IS NULL"
            " AND completion_tokens IS NULL THEN 1 ELSE 0 END), 0)"
            " AS unknown_calls"
            " FROM token_calls WHERE strftime('%Y-%m', ts) = ?",
            (key,),
        ).fetchone()
        prompt = int(row["prompt_tokens"])
        completion = int(row["completion_tokens"])
        return {
            "year": int(key[:4]),
            "month": int(key[5:7]),
            "calls": int(row["calls"]),
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
            "calls_with_unknown_tokens": int(row["unknown_calls"]),
            "note": (
                f"{int(row['unknown_calls'])} call(s) this month "
                "reported no token counts, so they contribute 0 to "
                "the totals above."
            ) if int(row["unknown_calls"]) else None,
        }

    # -- cap -----------------------------------------------------------
    def set_monthly_cap(self, tokens: int | None) -> None:
        """Monthly token budget (None clears it — no cap)."""
        if tokens is not None and int(tokens) < 0:
            raise ValueError(f"cap must be >= 0, got {tokens!r}")
        if tokens is None:
            self.conn.execute(
                "DELETE FROM token_config WHERE key = 'monthly_cap'")
        else:
            self.conn.execute(
                "INSERT INTO token_config(key, value) VALUES"
                " ('monthly_cap', ?) ON CONFLICT(key) DO UPDATE SET"
                " value = excluded.value", (str(int(tokens)),))
        self.conn.commit()

    @property
    def monthly_cap(self) -> int | None:
        """The configured monthly cap, or None when unset."""
        row = self.conn.execute(
            "SELECT value FROM token_config WHERE key = 'monthly_cap'"
        ).fetchone()
        if row is None:
            return None
        try:
            return int(row["value"])
        except ValueError:
            return None

    def set_alert_fraction(self, fraction: float) -> None:
        """Fraction of the cap that triggers the alert (default 0.8)."""
        if not 0.0 < float(fraction) <= 1.0:
            raise ValueError(f"alert fraction must be in (0, 1], got {fraction!r}")
        self.conn.execute(
            "INSERT INTO token_config(key, value) VALUES"
            " ('alert_fraction', ?) ON CONFLICT(key) DO UPDATE SET"
            " value = excluded.value", (str(float(fraction)),))
        self.conn.commit()

    @property
    def alert_fraction(self) -> float:
        """The configured alert fraction (0.8 when unset)."""
        row = self.conn.execute(
            "SELECT value FROM token_config WHERE key = 'alert_fraction'"
        ).fetchone()
        if row is None:
            return DEFAULT_ALERT_FRACTION
        try:
            value = float(row["value"])
        except ValueError:
            return DEFAULT_ALERT_FRACTION
        return value if 0.0 < value <= 1.0 else DEFAULT_ALERT_FRACTION

    def cap_status(self, year: int | None = None,
                   month: int | None = None) -> dict:
        """Cap state for one month: used / remaining / alert / exceeded."""
        totals = self.monthly_totals(year, month)
        cap = self.monthly_cap
        used = totals["total_tokens"]
        if cap is None:
            return {
                "cap": None, "used": used,
                "remaining": None, "alert": False, "exceeded": False,
                "unknown_calls": totals["calls_with_unknown_tokens"],
                "note": ("No monthly cap is set, so nothing is "
                         "enforced. Set one with set_monthly_cap()."),
            }
        alert_at = cap * self.alert_fraction
        return {
            "cap": cap,
            "used": used,
            "remaining": max(0, cap - used),
            "alert": used >= alert_at,
            "exceeded": used >= cap,
            "unknown_calls": totals["calls_with_unknown_tokens"],
            "note": (
                f"{totals['calls_with_unknown_tokens']} call(s) this "
                "month reported no token counts, so they do not "
                "count against the cap."
            ) if totals["calls_with_unknown_tokens"] else None,
        }

    def check_before_call(self, provider: str | None = None,
                          year: int | None = None,
                          month: int | None = None) -> tuple[bool, str]:
        """Enforcement point: may the next LLM call be spent?

        Returns ``(True, "")`` when there is no cap or it is not
        exceeded. Returns ``(False, reason)`` when a set cap is
        already exceeded — the caller (the brain) must refuse the
        call instead of spending more. This can only bite on tokens
        actually recorded; unknown-count calls never trip it, and the
        reason says so when any exist.
        """
        status = self.cap_status(year, month)
        if status["cap"] is None or not status["exceeded"]:
            return True, ""
        reason = (
            f"Monthly token cap reached: {status['used']} of "
            f"{status['cap']} tokens used"
        )
        if status["unknown_calls"]:
            reason += (
                f" ({status['unknown_calls']} call(s) reported no "
                "token counts and are not included)"
            )
        return False, reason

    # -- cost ------------------------------------------------------------
    def set_rates(self, rates: dict) -> None:
        """Per-provider rates in USD per 1,000 tokens.

        ``rates`` maps a provider name to ``{"prompt_per_1k": x,
        "completion_per_1k": y}`` — e.g. ``{"gemini":
        {"prompt_per_1k": 0.10, "completion_per_1k": 0.40}}``.
        Rates come from the provider's documented pricing and are
        set by the user; this module ships with NO rates and invents
        none — an unconfigured provider's tokens are unpriced.
        """
        import json

        for provider, rate in (rates or {}).items():
            prompt = float(rate.get("prompt_per_1k", 0.0))
            completion = float(rate.get("completion_per_1k", 0.0))
            if prompt < 0 or completion < 0:
                raise ValueError(f"rates must be >= 0, got {rate!r}")
        self.conn.execute(
            "INSERT INTO token_config(key, value) VALUES ('rates', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (json.dumps(rates or {}),))
        self.conn.commit()

    @property
    def rates(self) -> dict:
        """Configured rates ({} when none are set)."""
        import json

        row = self.conn.execute(
            "SELECT value FROM token_config WHERE key = 'rates'"
        ).fetchone()
        if row is None:
            return {}
        try:
            rates = json.loads(row["value"])
        except ValueError:
            return {}
        return rates if isinstance(rates, dict) else {}

    def _cost_for(self, provider: str, prompt_tokens: int,
                  completion_tokens: int) -> float | None:
        """Cost in USD for one provider's tokens, or None if unpriced.

        Returns None only when no rate is configured for the
        provider — a configured rate of 0.0 prices the tokens at
        $0.00, which is a real (free-tier) price, not "unknown".
        """
        rate = self.rates.get(provider)
        if not isinstance(rate, dict):
            return None
        return round(
            (prompt_tokens / 1000.0) * float(rate.get("prompt_per_1k", 0.0))
            + (completion_tokens / 1000.0)
            * float(rate.get("completion_per_1k", 0.0)),
            4,
        )

    def daily_cost_breakdown(self, year: int | None = None,
                             month: int | None = None) -> list[dict]:
        """Tokens + cost per day for one month (this month by default).

        One row per day that has at least one recorded call:
        ``date``, ``calls``, ``prompt_tokens``,
        ``completion_tokens``, ``total_tokens``, ``cost_usd`` (None
        when that day's tokens are all unpriced — the cost is
        unknown, not zero), ``unpriced_tokens`` and
        ``unpriced_providers``. Days with no calls have no row;
        a day is never invented. Costs come only from rates set
        with :meth:`set_rates` — no rate is ever invented here.
        """
        key = _month_key(year, month)
        rows = self.conn.execute(
            "SELECT date(ts) AS day, provider,"
            " COUNT(*) AS calls,"
            " COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,"
            " COALESCE(SUM(completion_tokens), 0) AS completion_tokens"
            " FROM token_calls WHERE strftime('%Y-%m', ts) = ?"
            " GROUP BY day, provider ORDER BY day",
            (key,),
        ).fetchall()
        by_day: dict[str, dict] = {}
        for row in rows:
            day = str(row["day"])
            entry = by_day.setdefault(day, {
                "date": day, "calls": 0, "prompt_tokens": 0,
                "completion_tokens": 0, "total_tokens": 0,
                "cost_usd": None, "unpriced_tokens": 0,
                "unpriced_providers": [],
            })
            prompt = int(row["prompt_tokens"])
            completion = int(row["completion_tokens"])
            entry["calls"] += int(row["calls"])
            entry["prompt_tokens"] += prompt
            entry["completion_tokens"] += completion
            entry["total_tokens"] += prompt + completion
            cost = self._cost_for(str(row["provider"]), prompt, completion)
            if cost is None:
                entry["unpriced_tokens"] += prompt + completion
                entry["unpriced_providers"].append(str(row["provider"]))
            else:
                entry["cost_usd"] = round(
                    (entry["cost_usd"] or 0.0) + cost, 4)
        for entry in by_day.values():
            entry["unpriced_providers"] = sorted(set(entry["unpriced_providers"]))
        return [by_day[day] for day in sorted(by_day)]

    def cost_by_model(self, year: int | None = None,
                      month: int | None = None) -> list[dict]:
        """Tokens + cost per (provider, model) for one month.

        Same honesty rules as :meth:`daily_cost_breakdown`: a
        model whose provider has no configured rate reports
        ``cost_usd`` None and its tokens under
        ``unpriced_tokens``. ``model`` is ``"unknown"`` when the
        provider never reported one. Rows are sorted by total
        tokens, largest first.
        """
        key = _month_key(year, month)
        rows = self.conn.execute(
            "SELECT provider, model,"
            " COUNT(*) AS calls,"
            " COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,"
            " COALESCE(SUM(completion_tokens), 0) AS completion_tokens"
            " FROM token_calls WHERE strftime('%Y-%m', ts) = ?"
            " GROUP BY provider, model ORDER BY provider, model",
            (key,),
        ).fetchall()
        out: list[dict] = []
        for row in rows:
            prompt = int(row["prompt_tokens"])
            completion = int(row["completion_tokens"])
            provider = str(row["provider"])
            cost = self._cost_for(provider, prompt, completion)
            out.append({
                "provider": provider,
                "model": row["model"] or "unknown",
                "calls": int(row["calls"]),
                "prompt_tokens": prompt,
                "completion_tokens": completion,
                "total_tokens": prompt + completion,
                "cost_usd": cost,
                "unpriced_tokens": 0 if cost is not None else prompt + completion,
            })
        out.sort(key=lambda r: (-r["total_tokens"], r["provider"], r["model"]))
        return out

    def monthly_cost(self, year: int | None = None,
                     month: int | None = None) -> dict:
        """Cost of one month's recorded tokens, in USD.

        ``cost_usd`` is None when no rate is configured for ANY
        provider used that month — the cost is unknown, not zero,
        and the note names the unpriced providers. Priced providers
        contribute their exact cost; unpriced providers' tokens are
        counted separately in ``unpriced_tokens``.
        """
        key = _month_key(year, month)
        rows = self.conn.execute(
            "SELECT provider,"
            " COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,"
            " COALESCE(SUM(completion_tokens), 0) AS completion_tokens"
            " FROM token_calls WHERE strftime('%Y-%m', ts) = ?"
            " GROUP BY provider",
            (key,),
        ).fetchall()
        rates = self.rates
        cost = 0.0
        priced_tokens = 0
        unpriced_tokens = 0
        unpriced_providers: list[str] = []
        for row in rows:
            prompt = int(row["prompt_tokens"])
            completion = int(row["completion_tokens"])
            rate = rates.get(row["provider"])
            if not isinstance(rate, dict):
                unpriced_tokens += prompt + completion
                unpriced_providers.append(row["provider"])
                continue
            prompt_rate = float(rate.get("prompt_per_1k", 0.0))
            completion_rate = float(rate.get("completion_per_1k", 0.0))
            cost += (prompt / 1000.0) * prompt_rate
            cost += (completion / 1000.0) * completion_rate
            priced_tokens += prompt + completion
        return {
            "year": int(key[:4]),
            "month": int(key[5:7]),
            "cost_usd": round(cost, 4) if priced_tokens else None,
            "priced_tokens": priced_tokens,
            "unpriced_tokens": unpriced_tokens,
            "unpriced_providers": sorted(set(unpriced_providers)),
            "note": (
                "No per-token rates are configured for: "
                + ", ".join(sorted(set(unpriced_providers)))
                + ". Cost covers only priced providers; set rates "
                "with set_rates() from the provider's documented "
                "pricing."
            ) if unpriced_providers else None,
        }
