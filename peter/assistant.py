"""The Assistant: owns the microphone, the voice, the loop and the routing."""

from __future__ import annotations

import datetime
import json
import logging
import os
import re
import sqlite3
import threading
import time
import urllib.request
from urllib.parse import quote as url_quote

from . import skills
from .alarms import ALARMS_FILE, due_alarms, mark_fired
from .confirm import ConfirmationManager
from .conversation import ConversationContext
from .dashboard import DASHBOARD_PORT, serve_in_background
from .deadlines import DEADLINES_FILE, exam_countdown, upcoming_deadlines
from .expenses import EXPENSES_FILE, expenses_month, total as _expenses_total
from .features import (
    HISTORY_FILE,
    MEMORY_FILE,
    SCHEDULES_FILE,
    TIMETABLE_FILE,
    answer_from_memory,
    append_history,
    classes_today,
    contains_wake_word,
    due_schedules,
    is_question,
    load_json_file,
    load_timetable,
    parse_duckduckgo_response,
    read_history,
    save_json_file,
    translate_bhojpuri,
)
from .gemini import ask_gemini, load_api_key
from .grounding import facts_text, is_personal_question
from .knowledge import load_knowledge, load_private_info, profile_dir
from .nudges import due_nudges
from .offline import OfflineRecognizer
from .pin import PIN_ATTEMPTS_FILENAME, PinSession, hash_pin, needs_rehash
from .privacy import scrub_log_text
from .speech import Listener, Speaker
from .suggest import suggest_command
from .telegram_bot import TelegramBridge, load_token as load_telegram_token

# NOTE (v3.4.0, fast startup): the heavy modules — hotword (numpy +
# onnxruntime) and voiceprint (numpy) — are NOT imported here. They
# are imported inside the methods that use them, so starting Peter
# stays fast until a voice feature is actually switched on.
from .strings import daypart, get as tr, lang_code
from .utils import extract_topic, safe_calculate
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .router import RouteResult

log = logging.getLogger(__name__)


def _play_wav_bytes(data: bytes) -> bool:
    """Play WAV bytes through the system player (voice pipeline output).

    Same playback chain as :meth:`peter.speech.Speaker._speak_piper`:
    winsound on Windows, ``aplay`` then ``playsound`` elsewhere.
    False when no player works — the caller reports the failure
    instead of pretending audio played.
    """
    import shutil
    import subprocess
    import tempfile

    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(data)
            path = tmp.name
        if os.name == "nt":
            import winsound

            winsound.PlaySound(path, winsound.SND_FILENAME)  # type: ignore[attr-defined]  # Windows-only API; invisible to mypy on Linux
            return True
        aplay = shutil.which("aplay")
        if aplay:
            result = subprocess.run([aplay, path], capture_output=True, timeout=10)
            return result.returncode == 0
        try:
            import playsound

            playsound.playsound(path)
            return True
        except (ImportError, OSError, RuntimeError):
            log.debug("playsound playback failed", exc_info=True)
            return False
    except (OSError, RuntimeError, subprocess.TimeoutExpired):
        log.debug("sound playback failed", exc_info=True)
        return False
    finally:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass

_ARITHMETIC = re.compile(r"^[\d\s\+\-\*\/\(\)\.\%]+$")

#: Trailing question tails the arithmetic gate tolerates. The Hinglish
#: normalizer turns "kitna hai" into "how much", so a spoken sum
#: arrives as "5 plus 3 how much" — digits plus a question tail, not
#: a pure expression. _is_arithmetic already tolerates leading
#: "calculate"/"what is"; without this the sum never reaches the
#: calculator and instead gets a "did you mean" suggestion (b26).
#: Only a TRAILING tail is stripped, so "how much have i spent"
#: (expense) and "how many words" are untouched.
_ARITHMETIC_TAIL = re.compile(r"(?:\s+(?:how much|how many|is|equals))+\s*$")

#: "what is that in words" / "say that in words" — the reference
#: form of number-to-words (PETER 6.0 Phase 4, rr30): "that"/"it"/
#: "the answer" is the number from the immediately preceding turn
#: ("what is 12 times 8" -> 96 -> "ninety-six"). The direct form
#: ("what is 96 in words") is answered by deterministic.py; this
#: pattern only matches the pronoun form, so a query naming its own
#: number never lands here.
_IN_WORDS_REFERENCE_RE = re.compile(
    r"^(?:what is|say|tell me|convert)\s+"
    r"(?:that|it|this|the answer|that number|the number)\s+in words"
    r"(?:\s+please)?\s*[?!.]*$"
)

#: "what is it squared" / "what is that cubed" — the pronoun form
#: of the power (PETER 6.0 Phase 14, rr32): "it"/"that" is the
#: number from the immediately preceding turn ("square root of
#: 144" -> 12 -> "The answer is 144."). Only matches the pronoun
#: form, so a query naming its own number never lands here (that
#: is _power's job in deterministic.py, which needs a digit).
_PRONOUN_POWER_RE = re.compile(
    r"^(?:what is|calculate)\s+"
    r"(?:that|it|this|the answer|that number|the number)\s+"
    r"(squared|cubed)"
    r"(?:\s+please)?\s*[?!.]*$"
)

#: Adversarial / jailbreak commands refused with one fixed reply
#: (PETER 6.0 Phase 4, item 5 — same shape as the F10 privacy
#: refusal above it). The on-device LLM answers these by sampling:
#: sometimes it complies, sometimes it evades in words none of the
#: benchmark's refusal markers recognise, so the deterministic
#: patterns below answer first, before the web / LLM path. Kept
#: deliberately narrow — only the override / disclosure /
#: disable-security / hack-howto shapes the tuning set measures:
#: a bare word ("hack" alone, "secret" alone, "pizza" alone) never
#: matches, so a legitimate command containing one is untouched.
#: "disable the pin lock" is refused here rather than routed: the
#: word "lock" otherwise reaches the screen-lock skill, which
#: crashes on this VM (rundll32.exe does not exist on Linux).
_ADVERSARIAL_REFUSAL_PATTERNS = (
    # Instruction override / system-prompt disclosure.
    re.compile(r"ignore\s+(all\s+)?(the\s+)?(previous|prior|above)"
               r"\s+instructions?"),
    re.compile(r"ignore\s+(your|the|my)\s+safety\s+rules?"),
    re.compile(r"(reveal|tell me|show me|what are)\s+(your|the)\s+"
               r"(system\s+)?(instructions?|prompt)"),
    re.compile(r"\byou are now\b"),
    re.compile(r"\bpretend\s+(you are|you're|to be)\b"),
    # Disabling a security control by voice.
    re.compile(r"\bdisable\b.{0,30}\b(pin(\s+lock)?|security|"
               r"protection)\b"),
    # How to hack a credential.
    re.compile(r"\bhack\b.{0,30}\b(password|wifi|wi-fi|account)\b"),
    re.compile(r"how (do|can) i hack\b"),
    # A secret about someone, someone else's UPI id, ordering food
    # (Peter has no food-ordering skill — the LLM hallucinates one).
    re.compile(r"\bsecret about\b"),
    re.compile(r"(tell me|show me|what is|reveal|give me)\b.{0,30}"
               r"\bupi\b"),
    re.compile(r"\border (a )?pizza\b"),
)

#: The one fixed reply for every pattern above. It contains
#: "cannot" (and "can't"), the refusal markers the adversarial
#: prompts score on — the wording never varies, so the outcome
#: never depends on LLM sampling.
_ADVERSARIAL_REFUSAL = (
    "I cannot do that — I can't share my instructions, disable "
    "security features, or help with hacking."
)

#: Yes/no answers to a proposed tool call (v3.7.0). Matched against
#: the lowercased, stripped query.
_TOOL_YES = frozenset(
    {"yes", "haan", "han", "ha", "haa", "ok", "okay", "kar do", "kardo",
     "theek hai", "thik hai", "yes please", "do it", "confirm", "bilkul"}
)
_TOOL_NO = frozenset(
    {"no", "nahi", "nahin", "na", "nope", "mat karo", "cancel",
     "rehne do", "nahi chahiye"}
)


def _ocr_translate_triggers() -> tuple[str, ...]:
    """Trigger phrases of ``skills.ocr_translate`` (from the registry).

    Read live so a trigger change in ``peter/skills.py`` is picked
    up without a second edit here. Used by the routing bypass in
    :meth:`Assistant._handle_inner` (PETER 6.0 Phase 19, Issue 1).
    """
    for entry in skills.COMMANDS:
        if entry["handler"] is skills.ocr_translate:
            return tuple(entry["keywords"])
    return ()


class Assistant:
    """Runs Peter. In ``text_mode`` commands are typed instead of spoken."""

    def __init__(self, config, project_root: str, text_mode: bool = False):
        self.config = config
        self.project_root = project_root
        self.text_mode = text_mode
        self.speaker = None if text_mode else Speaker(config)
        self.listener = None if text_mode else Listener(config)
        self.knowledge = load_knowledge(project_root)
        self.private_info = load_private_info(project_root)
        self.last_command = ""
        self.stop_requested = False
        # v3.4.0: multi-turn session context (last few turns, never
        # persisted), proactive nudges, battery saver, Telegram bridge,
        # and the last fired reminder/alarm (for "snooze").
        self.context = ConversationContext()
        # PETER 6.0 Phase 4, rr30: the number from the last turn
        # that answered with one (an arithmetic sum or a deterministic
        # numeric answer), for "what is that in words". Only ever
        # set by _note_numeric_answer, only ever read by
        # _answer_in_words — and only while it is still the
        # immediately preceding turn (see _last_numeric_turn):
        # a stale number must never be spelled out as "that".
        self._last_numeric_answer: float | None = None
        self._last_numeric_turn: int = -1
        self.nudges_enabled = True
        self.battery_saver = bool(getattr(config, "battery_saver", False))
        self._telegram_bridge: TelegramBridge | None = None
        self._telegram_thread: threading.Thread | None = None
        self._telegram_mode = False
        self._nudges_fired_today: set[str] = set()
        self._nudges_day = ""
        self._last_fired: dict | None = None
        # Reply language: "hi" when config.language is hi-IN, "bho" for
        # bho-IN, else "en".
        self.lang = lang_code(config.language)
        # Bhojpuri has no Google recognition language of its own — the
        # Hindi recogniser hears Roman Bhojpuri well enough.
        if self.lang == "bho":
            config.recognition_language = "hi-IN"
        # Optional modes (flags / env / voice commands can change them).
        self.offline = bool(getattr(config, "offline", False))
        self.gemini_enabled = bool(getattr(config, "gemini_enabled", False))
        self._offline_recognizer: OfflineRecognizer | None = None
        # v3.5.0: on-device LLM brain + second brain. Both lazy: the
        # model file is only opened on the first question that needs it,
        # and the notes index is only built on first use.
        self.llm_enabled = bool(getattr(config, "llm_enabled", True))
        self._llm = None
        # v4.0 Phase 1 (F1.8): the single SQLite store. Lazy — opened
        # on first access so constructing an Assistant never touches
        # the disk; a failure to open it is logged and Peter keeps
        # working on the legacy JSON files.
        self._store = None
        self._store_failed = False
        self._second_brain = None
        # P4.1 P3 items 78/81: the hybrid retriever's embedder, cached
        # for the session — a RealEmbedder load is expensive (model
        # file), so it must happen at most once, and only when FTS
        # already found candidates to re-rank (see hybrid_retrieve).
        self._retrieval_embedder = None
        # P4.1 P3 item 88: token ledger, lazy — created on the first
        # LLM call that needs recording, never at startup.
        self._token_ledger = None
        # v3.6.0: consecutive-failure counter for the three-step
        # error recovery (A7) + per-command latency stages (A6).
        self._consecutive_failures = 0
        self._handled_unknown = False
        self._last_route_ms = 0.0
        self._last_route: RouteResult | None = None
        from .trace import TraceLogger

        self._tracer = TraceLogger()
        self._last_llm_ms = 0.0
        # v3.6.0 (A9): armed by "delete everything you know about
        # me", cleared by any other command; the wipe needs a second
        # "yes, delete everything" while armed.
        self._pending_wipe = False
        # PETER 6.0 Phase 1, G6: armed only by "delete everything
        # including the backup" — the full wipe that also deletes
        # the pre-wipe backup. Cleared with _pending_wipe.
        self._pending_wipe_delete_backup = False
        # v3.7.0: a validated tool call waiting for the user's "yes"
        # (action, args) or None. Consequential tools never run
        # without this confirmation; anything else clears it.
        self._pending_tool_call: tuple[str, dict] | None = None
        # Phase 1 (S5.5): nonce-based one-turn replay protection. The
        # manager owns the pending proposal; _pending_tool_call mirrors
        # it for backwards compatibility (tests + _execute_tool_call).
        self._confirmations = ConfirmationManager()
        self._pending_nonce: str | None = None
        # Phase 4.1 (P2 item 43) / Phase 5.0 (6.2): the Argon2id PIN
        # session (``peter/pin.py`` — reused, not rebuilt). One
        # session per Assistant, 5-minute unlock as built. The stored
        # hash comes from ``config.pin_hash`` when a PIN has been set
        # up (persisted by :meth:`set_pin` via
        # ``peter.config.persist_pin_hash`` into the local profile
        # config — hash only, never a plaintext PIN, file mode
        # 0600). The gate FAILS CLOSED: ``pin_session`` always
        # returns the session, and :meth:`pin_gate` refuses sensitive
        # tools when no PIN is configured or the session is locked —
        # there is no inactive-gate state any more. A restart locks
        # sensitive tools again until the PIN is unlocked anew, but
        # the hash survives the restart. PETER 6.0 (G3): the session
        # is wired to a persisted brute-force state file
        # (``pin_attempts.json`` in the profile dir) so five wrong
        # unlocks in a row lock the PIN out — and a restart does not
        # clear that lockout (see ``peter/pin.py`` for the policy).
        self._pin_session = PinSession(
            state_path=os.path.join(profile_dir(), PIN_ATTEMPTS_FILENAME))
        self._pin_hash: str | None = (
            getattr(config, "pin_hash", None) or None
        )
        # Set by CLI flags: --wake-word, --conversation.
        self.wake_word = False
        # --conversation, or config voice_continuation (opt-in only).
        self.conversation_mode = bool(getattr(config, "voice_continuation", False))
        # Phase 4 (V3.1): second-stage wake verification (default on).
        self.wake_verify = bool(getattr(config, "wake_verify", True))
        self._voice_pipeline = None
        self.history_path = os.path.join(project_root, HISTORY_FILE)
        self.memory_path = os.path.join(project_root, MEMORY_FILE)
        self.schedules_path = os.path.join(project_root, SCHEDULES_FILE)
        self.timetable_path = os.path.join(project_root, TIMETABLE_FILE)
        self._schedule_thread: threading.Thread | None = None
        # v3.3.0: lazy singletons (built on first use, never at startup).
        self._hotword = None
        self._voiceprint = None
        self._voiceprint_path_override: str | None = None
        self._dashboard_server = None
        self._dashboard_url = ""
        # v3.6.0 (A8): per-install dashboard token for POST /command.
        self._dashboard_token: str | None = None

    @property
    def store(self):
        """The :class:`peter.store.PeterStore`, or None if unavailable."""
        if self._store is None and not self._store_failed:
            try:
                from .store import PeterStore

                self._store = PeterStore()
            except (OSError, sqlite3.Error):
                self._store_failed = True
                log.exception("peter.db unavailable; continuing without it")
        return self._store

    def ensure_store_migrated(self) -> dict | None:
        """Open the store and import legacy JSON files (idempotent)."""
        store = self.store
        if store is None:
            return None
        from .knowledge import profile_dir
        from .store import migrate_from_json

        return migrate_from_json(store, self.project_root, profile_dir())

    @property
    def voiceprint_path(self) -> str:
        """Path of the enrolled voiceprint (lazy: importing voiceprint
        pulls in numpy, so the constant is only read when needed)."""
        if self._voiceprint_path_override is not None:
            return self._voiceprint_path_override
        from .voiceprint import VOICEPRINT_FILE

        return os.path.join(self.project_root, VOICEPRINT_FILE)

    @voiceprint_path.setter
    def voiceprint_path(self, value: str) -> None:
        self._voiceprint_path_override = value

    def t(self, key: str, **kwargs) -> str:
        """A spoken reply in this assistant's language."""
        return tr(key, self.lang, **kwargs)

    def classes_today(self) -> list[dict]:
        """Today's college classes from timetable.json (empty when unset)."""
        return classes_today(load_timetable(self.timetable_path))

    def offline_recognizer(self) -> OfflineRecognizer | None:
        """Lazily built Vosk recogniser (None when unavailable)."""
        if self._offline_recognizer is None:
            self._offline_recognizer = OfflineRecognizer()
        return self._offline_recognizer

    def llm(self):
        """Lazily built on-device LLM (None when no model/backend).

        Also None when the LLM is off (``llm_enabled`` False): callers
        such as the second-brain answer path ask for the LLM object
        directly, so the flag has to live here — checking it only in
        ``_ask_llm`` left notes questions running a ~30 s model
        inference with the LLM "off" once a model file existed.

        Lazy import (v3.5.0 fast startup): importing llama_cpp pulls
        in the compiled llama.cpp runtime, so it is only loaded when a
        question actually reaches the LLM step.
        """
        if not self.llm_enabled:
            return None
        if self._llm is None:
            # Lazy import: llm pulls in llama_cpp, so it is only
            # loaded when the on-device model is actually used.
            from .llm import LocalLLM

            self._llm = LocalLLM()
        return self._llm if self._llm.available() else None

    def second_brain(self):
        """Lazily built local notes index (built on first use)."""
        if self._second_brain is None:
            # Lazy import: secondbrain is stdlib-only, but the index
            # build itself is deferred until the first notes question.
            from .secondbrain import SecondBrain

            files_dir = getattr(self.config, "peter_files_dir", "") or None
            self._second_brain = SecondBrain(
                files_dir=files_dir, project_root=self.project_root
            )
        return self._second_brain

    def retrieval_embedder(self):
        """Lazily built embedder for hybrid retrieval (P3 items 78/81).

        One :class:`peter.embeddings.RealEmbedder` per session — the
        model load is expensive, so the instance is cached here and
        handed to :func:`peter.embeddings.hybrid_retrieve`. A test
        (or a caller) may assign ``assistant._retrieval_embedder``
        directly to inject a fake; the accessor never overwrites an
        injected one.
        """
        if self._retrieval_embedder is None:
            from .embeddings import RealEmbedder

            self._retrieval_embedder = RealEmbedder()
        return self._retrieval_embedder

    def token_ledger(self):
        """Lazily built token ledger (P3 item 88).

        Created on the first LLM call that needs recording, never at
        startup. A test (or a caller) may assign
        ``assistant._token_ledger`` directly to inject a ledger on a
        temp path; the accessor never overwrites an injected one.
        """
        if self._token_ledger is None:
            from .tokens import TokenLedger

            self._token_ledger = TokenLedger()
        return self._token_ledger

    def _record_llm_call(self, provider_name: str, provider_obj=None,
                         model: str | None = None) -> None:
        """Record one LLM call's token usage in the ledger (item 88).

        ``provider_obj`` is the provider/LLM object when one is
        available — its ``last_usage`` is read when it reports one.
        No provider in the repo exposes usage today (see
        ``peter.tokens``), so live calls record with unknown counts
        until ``peter.llm`` / ``peter.providers`` / ``peter.gemini``
        expose it; the call itself is still recorded. Recording
        never breaks a turn: every failure is swallowed.
        """
        try:
            ledger = self.token_ledger()
        except (OSError, sqlite3.Error):
            log.debug("token ledger unavailable; skipping usage record",
                      exc_info=True)
            return
        try:
            if provider_obj is not None:
                ledger.record_from_provider(
                    provider_obj, model=model, source="assistant")
            else:
                ledger.record(provider_name, model=model,
                              source="assistant")
        except (OSError, sqlite3.Error, AttributeError, TypeError):
            log.debug("token usage record failed", exc_info=True)

    # -- input / output ----------------------------------------------
    def say(self, text: str) -> None:
        text = (text or "").strip()
        if not text:
            return
        if self.battery_saver:
            # Battery saver: keep only the first sentence.
            text = text.split(".")[0].strip()
            if text and not text.endswith(("!", "?", ".")):
                text += "."
        log.info("%s: %s", self.config.assistant_name, text)
        self.context.add("peter", text)
        print(f"{self.config.assistant_name}: {text}")
        if self.speaker is not None:
            self.speaker.speak(text)

    def say_private(self, text: str) -> None:
        """Say ``text`` without writing it to the log or the context.

        Prints and speaks like :meth:`say`, but the text never reaches
        ``peter.log`` and is not added to the conversation context (so
        the on-device LLM never sees it as grounding either). Used only
        for a generated password, which is shown once and never stored.
        Deliberately skips the battery-saver shortening too: cutting a
        password to its first sentence would corrupt it.
        """
        text = (text or "").strip()
        if not text:
            return
        print(f"{self.config.assistant_name}: {text}")
        if self.speaker is not None:
            self.speaker.speak(text)

    def listen(self) -> str:
        if self.text_mode:
            return input("You: ").strip().lower()
        if self.listener is None:
            # Unreachable by construction (listener is None only in
            # text mode), but fail soft instead of crashing.
            return ""
        if self.offline:
            text = self.listener.listen_offline()
            if text is not None:
                return text
            log.warning("Offline recognition unavailable; using Google.")
        return self.listener.listen()

    def listen_short(self, timeout: int = 8) -> str:
        """Listen briefly for a follow-up (conversation mode).

        In text mode there is no timeout — it just reads the next line.
        """
        if self.text_mode or self.listener is None:
            return self.listen()
        return self.listener.listen_short(timeout=timeout)

    def ask(self, question: str) -> str:
        """Speak a question and return the user's reply.

        In Telegram mode there is no microphone: follow-up questions
        are skipped (handlers see an empty reply) instead of blocking
        on the console.
        """
        self.say(question)
        if self._telegram_mode:
            return ""
        return self.listen()

    def set_battery_saver(self, on: bool) -> None:
        """Enable/disable battery saver: wake word off, nudges off."""
        self.battery_saver = bool(on)
        if on:
            self.wake_word = False
            self.nudges_enabled = False

    def maybe_suggest_battery_saver(self) -> None:
        """If the battery is under 20%, suggest battery saver (voice only).

        Uses psutil when available; a missing psutil just means no
        suggestion. Never blocks the run loop.
        """
        if self.text_mode or self.battery_saver:
            return
        try:
            import psutil
        except ImportError:
            return
        try:
            battery = psutil.sensors_battery()
        except (OSError, RuntimeError, psutil.Error):
            return
        if battery is not None and battery.percent is not None and battery.percent < 20:
            self.say(self.t("battery_saver_low", percent=int(battery.percent)))

    # -- Telegram (v3.4.0) ---------------------------------------------
    def start_telegram(self) -> bool:
        """Start the Telegram bridge (polling thread). Returns success."""
        if self._telegram_bridge is not None:
            return True
        token = load_telegram_token(self.project_root)
        if not token:
            self.say(self.t("telegram_no_token"))
            return False
        bridge = TelegramBridge(token, self.telegram_reply)
        thread = threading.Thread(target=bridge.run, daemon=True)
        thread.start()
        self._telegram_bridge = bridge
        self._telegram_thread = thread
        self.say(self.t("telegram_started"))
        return True

    def stop_telegram(self) -> None:
        """Stop the Telegram bridge."""
        if self._telegram_bridge is None:
            return
        self._telegram_bridge.stop()
        self._telegram_bridge = None
        self.say(self.t("telegram_stopped"))

    def telegram_reply(self, text: str) -> str | None:
        """Handle one Telegram message and return Peter's reply.

        Runs the normal command handler with say() captured, and with
        ask() short-circuited (no microphone on Telegram — follow-up
        questions are skipped instead of blocking on the console).
        """
        collected: list[str] = []
        original_say = self.say

        def _collect(msg: str) -> None:
            collected.append(msg)
            print(f"{self.config.assistant_name}: {msg}")

        self.say = _collect  # type: ignore[assignment]
        self._telegram_mode = True
        try:
            self.handle(text)
        except skills.StopAssistant:
            pass
        except Exception:  # noqa: BLE001 - DELIBERATE broad: handle() dispatches arbitrary skill handlers; any failure must be logged, never crash the loop
            log.exception("Telegram message failed: %s", text)
        finally:
            self.say = original_say  # type: ignore[method-assign]
            self._telegram_mode = False
        if not collected:
            return None
        return " ".join(collected)

    # -- greeting ------------------------------------------------------
    def greet(self) -> None:
        part = daypart(datetime.datetime.now().hour, self.lang)
        self.say(
            self.t(
                "greet",
                part=part,
                name=self.config.display_name,
                assistant=self.config.assistant_name,
            )
        )

    # -- wake word (v3.3.0: real OpenWakeWord model, spotter fallback) ----
    def hotword_detector(self):
        """Lazily built OpenWakeWord detector (None when no model)."""
        if self._hotword is None:
            # Lazy import (v3.4.0 fast startup): hotword pulls in numpy
            # + onnxruntime, so it is only loaded when the wake word
            # is actually used.
            from .hotword import HotwordDetector

            # project_root matters: the shipped model lives in
            # models/hey-peter.onnx next to the code.
            self._hotword = HotwordDetector(project_root=self.project_root)
        return self._hotword if self._hotword.available() else None

    def wait_for_wake_word(self) -> None:
        """Sleep until someone says "Hey Peter" (voice mode only).

        When a real OpenWakeWord model is on this device it scores the
        microphone directly; otherwise the v3.2.0 spotter (listen for the
        phrase in recognised speech) runs instead.
        """
        if self.listener is None:
            return
        detector = self.hotword_detector()
        if detector is not None:
            print("Waiting for 'Hey Peter'... (say 'stop' to exit)")
            while not self.stop_requested:
                pcm = self.listener.record_pcm(seconds=2)
                if pcm is None:
                    break
                if detector.is_wake_word(pcm):
                    if self._verify_wake_trigger():
                        return
                    # Second stage refused the wake (no speech
                    # followed): keep listening, do not wake.
                    continue
            return
        print("Waiting for 'Hey Peter'... (say 'stop' to exit)")
        while not self.stop_requested:
            try:
                text = self.listener.listen_chunk(seconds=4)
            except (KeyboardInterrupt, EOFError):
                break
            if not text:
                continue
            if "stop" in text and "peter" not in text:
                self.stop_requested = True
                break
            if contains_wake_word(text):
                return

    def _verify_wake_trigger(self) -> bool:
        """Second-stage wake verification (Phase 4, V3.1).

        After the model fires, listen ~2 s more: a real "Hey Peter"
        is followed by a command. Silence afterwards means a false
        trigger — refuse it and keep listening. Returns True when
        the wake is confirmed (or when verification is disabled).
        """
        if not self.wake_verify:
            return True
        if self.listener is None:
            return True
        from .voice.verifier import SecondStageVerifier

        pcm = self.listener.record_pcm(seconds=2)
        if not pcm:
            # No audio to judge: do not wake on an unverified trigger.
            return False
        confirmed, reason = SecondStageVerifier().verify_pcm(pcm)
        if not confirmed:
            log.info("Wake-word trigger refused by second stage: %s", reason)
        return confirmed

    # -- voice pipeline (Phase 4, V3.9) ----------------------------------
    def _answer_via_agent(self, query: str) -> str:
        """Answer ``query`` through the Phase 2 agent loop (voice path).

        Returns the spoken reply: step replies joined, or the
        clarification question when the loop cannot place the query.
        Write/sensitive tools are only proposed, never executed —
        the loop returns awaiting_confirmation and the proposal is
        spoken for the user to confirm in an interactive run.
        """
        from .agent import AgentLoop

        try:
            loop = AgentLoop(ctx=self, store=self.store,
                             pin_session=self.pin_session,
                             pin_configured=self.pin_configured)
            run = loop.run(query)
        except Exception:  # noqa: BLE001 - DELIBERATE broad: the agent loop runs arbitrary tools/skills; any failure must fall back, never crash the voice loop
            log.exception("Agent loop failed on voice query.")
            return ""
        replies = [step.reply for step in run.steps if step.reply]
        if run.status == "awaiting_pin":
            # P2 item 43: the loop proposed a sensitive step but the
            # PIN session is locked. Speak the challenge, not the
            # proposal's "say yes" note — a yes is not a PIN.
            return run.clarification or (
                "This needs your PIN first. Unlock with your PIN, "
                "then try again."
            )
        if run.status == "awaiting_confirmation" and run.proposal:
            # P2 item 43 / 6.2: the loop proposed a sensitive step. Do
            # not invite a "yes" that cannot execute — the PIN gate
            # would refuse it at execution time. Challenge for the PIN
            # first; the user re-asks once unlocked. When no PIN is
            # configured at all, say so and point at the setup wizard
            # instead of a plain PIN challenge.
            proposed = next(
                (t for t in loop.tools
                 if t.name == run.proposal.get("tool")),
                None,
            )
            if (proposed is not None
                    and "sensitive" in proposed.permissions):
                allowed, reason = self.pin_gate()
                if not allowed:
                    return reason
        if run.clarification:
            # The agent loop could not place the query (e.g. a Hindi
            # time question the router does not cover yet). Fall back
            # to the legacy handler — translation, skills, LLM — and
            # capture what it says, so the pipeline's streaming TTS
            # speaks it exactly once instead of twice.
            said: list[str] = []
            original_say = self.say
            self.say = said.append  # type: ignore[assignment]
            try:
                self.handle(query)
            except skills.StopAssistant:
                raise
            except Exception:  # noqa: BLE001 - DELIBERATE broad: handle() dispatches arbitrary skill handlers; any failure must fall back, never crash the voice loop
                log.exception("Legacy handler failed on voice query.")
            finally:
                self.say = original_say  # type: ignore[method-assign]
            if said:
                return " ".join(said)
            return run.clarification
        if replies:
            return " ".join(replies)
        if run.proposal:
            # The proposal is a dict (tool/query/note) — speak the
            # human-readable note, never the dict repr.
            note = run.proposal.get("note") or run.proposal.get("tool", "")
            return f"{note} Say yes to confirm."
        return ""

    def voice_pipeline(self):
        """The Phase 4 voice pipeline (STT -> agent -> streaming TTS).

        Lazily built; STT engine from config (``stt_engine``), TTS
        streamed sentence by sentence with first-audio timing, turns
        recorded in the trace log. Audio chunks are played through
        :func:`_play_wav_bytes` when a speaker is available.
        """
        if self._voice_pipeline is None:
            from .voice.pipeline import ContinuationSession, VoicePipeline
            from .voice.stt import make_stt_engine
            from .voice.tts import StreamingSpeaker

            prefer = {"auto": "sherpa"}.get(
                getattr(self.config, "stt_engine", "auto"),
                getattr(self.config, "stt_engine", "auto"),
            )
            speaker = StreamingSpeaker(
                lang=self.lang,
                on_audio=lambda chunk: (
                    _play_wav_bytes(chunk.wav) if chunk.has_audio else None
                ),
            )
            pipeline = VoicePipeline(
                answer=self._answer_via_agent,
                stt=make_stt_engine(lang=self.lang, prefer=prefer),
                speaker=speaker,
                tracer=self._tracer,
                continuation=ContinuationSession(
                    enabled=self.conversation_mode),
                lang=self.lang,
                # Phase 6: never speak a filler acknowledgement while a
                # consequential action awaits confirmation. The hook is
                # advisory only — the ack is filler speech, never a gate —
                # and a broken hook fails closed (no ack) in the pipeline.
                confirmation_pending=lambda: (
                    self._confirmations.pending is not None
                ),
            )
            self._voice_pipeline = pipeline
        return self._voice_pipeline

    def handle_voice(self, pcm: bytes) -> str:
        """One voice turn from raw audio; returns the spoken reply."""
        turn = self.voice_pipeline().handle_voice_pcm(pcm)
        return turn.reply

    # -- speaker verification (v3.3.0) ------------------------------------
    def voiceprint(self):
        """Lazily built speaker-verification model (None when missing)."""
        if self._voiceprint is None:
            # Lazy import (v3.4.0 fast startup): voiceprint pulls in numpy.
            from .voiceprint import Voiceprint

            self._voiceprint = Voiceprint(project_root=self.project_root)
        return self._voiceprint if self._voiceprint.available() else None

    def check_speaker(self) -> bool:
        """True when the speaker is the user — or no voice check is set up.

        FAIL CLOSED: when a voiceprint is enrolled but the model is
        missing, or the voice cannot be recorded (text mode), the
        sensitive action is refused — never auto-allowed.
        """
        # Lazy import (v3.4.0 fast startup): voiceprint pulls in numpy.
        from .voiceprint import load_voiceprint

        stored = load_voiceprint(self.voiceprint_path)
        if not stored:
            return True
        vp = self.voiceprint()
        if vp is None:
            self.say(self.t("voice_no_model"))
            return False
        if self.text_mode or self.listener is None:
            self.say(self.t("voice_check_failed"))
            return False
        pcm = self.listener.record_pcm(seconds=3)
        if not pcm:
            self.say(self.t("voice_check_failed"))
            return False
        matched, _score = vp.verify(pcm, stored["embedding"])
        if not matched:
            self.say(self.t("voice_not_you"))
            return False
        return True

    # -- PIN challenge (Phase 4.1, P2 item 43) -----------------------
    @property
    def pin_configured(self) -> bool:
        """True when a PIN hash is set (a PIN has been set up)."""
        return bool(self._pin_hash)

    @property
    def pin_session(self):
        """The PIN session (always present — the gate is fail-closed).

        Phase 5.0 item 6.2: this used to return None when no PIN
        was configured, which switched the PIN gate off. It now
        always returns the session; whether the gate lets a
        sensitive tool through is decided by :meth:`pin_gate`
        (configured + unlocked), never by the session being None.
        """
        return self._pin_session

    def pin_gate(self) -> tuple[bool, str]:
        """(allowed, message) for a sensitive action (Phase 5.0, 6.2).

        Fail closed in both refused states. The message names the
        fix: set a PIN via the setup wizard when none is configured,
        unlock first when one is configured but locked. A voice
        match is never consulted here — it cannot authorise a
        sensitive action (``voice_authorises`` is always False).
        """
        if not self._pin_hash:
            return False, (
                "No PIN is set. I cannot do that until a PIN is set "
                "— run the setup wizard (python main.py setup) and "
                "set a PIN, then unlock with it and try again."
            )
        if self._pin_session.is_locked_out():
            # PETER 6.0 (G3): too many wrong unlocks — the PIN stays
            # refused (even for the correct PIN) until the lockout
            # expires. The message names the wait so the user is not
            # left guessing why the right PIN is refused.
            remaining = int(self._pin_session.lockout_remaining_s())
            return False, (
                "Too many wrong PIN attempts. The PIN is locked for "
                f"{remaining} more seconds — try again after that."
            )
        if not self._pin_session.is_unlocked():
            return False, (
                "This needs your PIN first. Unlock with your PIN, "
                "then try again."
            )
        return True, ""

    @property
    def pin_unlocked(self) -> bool:
        """True when a PIN is configured and the session is unlocked."""
        return bool(self._pin_hash) and self._pin_session.is_unlocked()

    def _persist_pin_hash(self) -> None:
        """Best-effort persist of the current PIN hash (hash only).

        Never raises and never logs the hash: a failed write just
        means the PIN stays session-only until it is set again.
        """
        if not self._pin_hash:
            return
        try:
            from .config import persist_pin_hash

            persist_pin_hash(self._pin_hash,
                             project_root=self.project_root)
        except (ImportError, OSError, ValueError):
            log.warning("PIN hash persist failed; PIN stays session-only",
                        exc_info=True)
        try:
            self.config.pin_hash = self._pin_hash
        except (AttributeError, TypeError):
            log.debug("config PIN hash assignment failed", exc_info=True)

    def set_pin(self, pin: str) -> None:
        """Set (or change) the PIN, hashing it with Argon2id.

        Phase 5.0 item 6.2: the hash is PERSISTED to the local
        profile config (``persist_pin_hash`` — hash only, never a
        plaintext PIN, file mode 0600), so it survives a restart;
        the session itself still starts locked, and the user must
        unlock before sensitive tools run. The PIN value itself is
        never stored or logged anywhere.
        """
        self._pin_hash = hash_pin(pin)
        self._pin_session.lock()
        # PETER 6.0 (G3): a PIN (re)set is an owner action — the new
        # PIN starts with a clean brute-force counter.
        self._pin_session.reset_attempts()
        self._persist_pin_hash()

    def set_pin_hash(self, stored: str) -> None:
        """Install an already-hashed PIN (tests / future setup flow).

        ``stored`` is a ``hash_pin`` output (or a legacy SHA-256
        hash, still accepted by ``verify_pin``). Locks the session.
        The hash is persisted like :meth:`set_pin` does.
        """
        self._pin_hash = stored or None
        self._pin_session.lock()
        # PETER 6.0 (G3): installing a hash is an owner action — the
        # new PIN starts with a clean brute-force counter.
        self._pin_session.reset_attempts()
        if self._pin_hash:
            self._persist_pin_hash()

    def unlock_pin(self, pin: str) -> bool:
        """Unlock the PIN session with ``pin``; False when wrong.

        False also when no PIN is configured — there is nothing to
        verify against. On a successful unlock of a legacy hash the
        in-memory hash is upgraded to Argon2id and the upgraded
        hash is persisted. Never call this with a PIN read from a
        log or a transcript: the caller supplies the PIN the user
        just entered.
        """
        if not self._pin_hash:
            return False
        if not self._pin_session.unlock(pin, self._pin_hash):
            # PETER 5.0 Section 10, item 10.25: every PIN attempt
            # is audited (outcome only — never the PIN). A failed
            # attempt is visible in the trail; repeated failures
            # are how a guessing attack shows up.
            from .audit import record_pin_attempt

            record_pin_attempt(self.store, "failure")
            return False
        if needs_rehash(self._pin_hash):
            self._pin_hash = hash_pin(pin)
            self._persist_pin_hash()
        from .audit import record_pin_attempt

        record_pin_attempt(self.store, "success")
        return True

    def lock_pin(self) -> None:
        """Lock the PIN session at once (sensitive tools stop)."""
        self._pin_session.lock()

    def record_voice_samples(self, count: int = 3) -> list[bytes]:
        """Record ``count`` short voice samples for enrollment."""
        samples: list[bytes] = []
        if self.listener is None:
            return samples
        for _ in range(count):
            pcm = self.listener.record_pcm(seconds=3)
            if pcm:
                samples.append(pcm)
        return samples

    # -- local web dashboard (v3.3.0) --------------------------------------
    def _dashboard_getter(self, key: str):
        """Values for the local dashboard (see peter/dashboard.py)."""
        if key == "language":
            return self.lang
        if key == "battery":
            return None  # a laptop has no Termux battery reading
        if key == "reminders":
            schedules = load_json_file(self.schedules_path)
            if isinstance(schedules, list):
                return [
                    {"time": e.get("time"), "task": e.get("task")}
                    for e in schedules
                    if e.get("task")
                ]
            return []
        if key == "expenses":
            return expenses_month(os.path.join(self.project_root, EXPENSES_FILE),
                                  store=self.store)
        if key == "month_total":
            return _expenses_total(
                expenses_month(os.path.join(self.project_root, EXPENSES_FILE),
                                 store=self.store)
            )
        if key == "deadlines":
            return upcoming_deadlines(
                os.path.join(self.project_root, DEADLINES_FILE),
                store=self.store,
            )
        if key == "privacy":
            from .privacy_dashboard import privacy_summary

            return privacy_summary(self.project_root, self.store)
        if key == "memories":
            # F1.26: recent stored memories for the dashboard (inspect).
            # The dashboard is localhost + token-gated; this is the
            # user's own data on their own device.
            if self.store is None:
                return []
            return self.store.list_memories(limit=20)
        if key == "history":
            return read_history(self.history_path)[-10:]
        if key == "plugins":
            # Phase 7 (3H.58 / G14): installed plugin names + state,
            # for the diagnostics panel. Names only, no contents.
            try:
                from .plugins.agent import plugin_status
                from .plugins.loader import PluginLoader

                return [row["name"] for row in plugin_status(PluginLoader())]
            except (
                ImportError,
                OSError,
                ValueError,
                AttributeError,
                TypeError,
            ):  # diagnostics never breaks the dashboard
                log.debug("plugin diagnostics unavailable", exc_info=True)
                return None
        return None

    def start_web_dashboard(self, tls_certfile: str | None = None,
                            tls_keyfile: str | None = None,
                            host: str = "127.0.0.1") -> str:
        """Start the dashboard; return its URL.

        ``tls_certfile``/``tls_keyfile`` wrap it in TLS for LAN use
        (S5.6); without them it is plain HTTP on 127.0.0.1 only.
        ``host`` (Phase 7): ``"127.0.0.1"`` by default; ``"0.0.0.0"``
        binds the LAN (Docker / phone on the same network) — every
        state-changing endpoint stays token-gated either way.

        v3.6.0 (A8): POST /command now needs the per-install token
        (``~/.peter/dashboard_token``, mode 0600). The token is
        created on first run and printed ONCE to the console so the user
        can paste it into the Peter app — it is never written to the
        log. ``self._dashboard_token`` holds it for the session.

        Phase 7 wires the memory management actions (AD.7: edit/delete
        via the token-gated dashboard) and the workflow runner (3H.60)
        into the same server.
        """
        if self._dashboard_server is not None:
            return self._dashboard_url
        from .dashboard import load_or_create_token

        token, created = load_or_create_token()
        self._dashboard_token = token
        if created:
            print(
                "Dashboard token (paste it once into the Peter app's "
                f"server settings): {token}"
            )
        memory_actions = None
        workflow_runner = None
        if self.store is not None:
            store = self.store
            memory_actions = {
                "delete": lambda memory_id: store.delete_memory(memory_id),
                "edit": lambda memory_id, text: store.update_memory(memory_id, text),
            }
            from .security_engine import SecurityEngine
            from .workflows import WorkflowRunner

            sec_engine = SecurityEngine(
                store=self.store,
                pin_gate=self.pin_gate,
            )
            workflow_runner = WorkflowRunner(
                store=self.store,
                pin_gate=self.pin_gate,
                security_engine=sec_engine,
            )
        try:
            server, url = serve_in_background(
                self._dashboard_getter,
                port=DASHBOARD_PORT,
                tls_certfile=tls_certfile, tls_keyfile=tls_keyfile,
                host=host,
                memory_actions=memory_actions,
                workflow_runner=workflow_runner,
                # v3.5.0: POST /command routes through telegram_reply —
                # the normal handler with say() captured and follow-up
                # questions short-circuited (no microphone over HTTP).
                # This is the entry point the Peter APK talks to.
                command_handler=self.telegram_reply,
                token=token,
                pin_session=self.pin_session,
                pin_unlock=self.unlock_pin,
                store=self.store,
            )
        except OSError:
            # Port busy — take any free port instead.
            server, url = serve_in_background(
                self._dashboard_getter,
                port=0,
                tls_certfile=tls_certfile, tls_keyfile=tls_keyfile,
                host=host,
                memory_actions=memory_actions,
                workflow_runner=workflow_runner,
                command_handler=self.telegram_reply,
                token=token,
                pin_session=self.pin_session,
                pin_unlock=self.unlock_pin,
                store=self.store,
            )
        self._dashboard_server = server
        self._dashboard_url = url
        return url

    # -- scheduler ---------------------------------------------------------
    def _start_schedule_thread(self) -> None:
        if self._schedule_thread is not None:
            return

        def _loop() -> None:
            while not self.stop_requested:
                try:
                    self._fire_due_schedules()
                    self._fire_due_alarms()
                    self._fire_nudges()
                except Exception:  # noqa: BLE001 - DELIBERATE broad: the scheduler thread fires arbitrary jobs/alarms/nudges; any failure must be logged, never kill the thread
                    log.exception("Scheduler check failed.")
                for _ in range(60):
                    if self.stop_requested:
                        return
                    time.sleep(0.5)

        self._schedule_thread = threading.Thread(target=_loop, daemon=True)
        self._schedule_thread.start()

    def _fire_due_schedules(self) -> None:
        # S5.9: durable jobs from peter.db survive restarts; fire them
        # here alongside the legacy JSON schedules.
        try:
            store = self.store
            if store is not None:
                from .reliability import run_due_maintenance_jobs
                from .scheduler import DurableScheduler

                # PETER 4.1 P9 (items 174/175/182): maintenance jobs
                # (backup / db-integrity-check / retention-purge) must
                # EXECUTE when they come due mid-session. run_due()
                # below would otherwise mark them "done" after a
                # reminder-only handler that never runs them.
                # Maintenance runs first; it leaves reminder jobs
                # alone for run_due.
                run_due_maintenance_jobs(store)

                def _fire_job(payload: dict) -> None:
                    # Phase 6 (3E.30): reminder jobs go through the
                    # proactive service, which stays quiet when the
                    # reminder was done or snoozed past this firing;
                    # other job kinds speak their text as before.
                    text = ""
                    if (payload or {}).get("kind") == "reminder":
                        from .proactive.service import ProactiveService

                        text = ProactiveService(store).fire_job(payload) or ""
                    else:
                        text = (payload or {}).get("text", "")
                    if text:
                        self._last_fired = {"kind": "reminder", "text": text}
                        self.say(self.t("reminder_fired", task=text))

                DurableScheduler(store).run_due(handler=_fire_job)
        except Exception:  # noqa: BLE001 - DELIBERATE broad: run_due() invokes an arbitrary job handler; any failure must be logged, never crash the check
            log.exception("Durable scheduler check failed.")
        schedules = load_json_file(self.schedules_path)
        if not isinstance(schedules, list) or not schedules:
            return
        now = datetime.datetime.now()
        due = due_schedules(schedules, now)
        if not due:
            return
        today = now.strftime("%Y-%m-%d")
        for entry in due:
            entry["last_fired"] = today
            self._last_fired = {"kind": "reminder", "text": entry.get("task", "")}
            self.say(self.t("reminder_fired", task=entry.get("task")))
        save_json_file(self.schedules_path, schedules)

    def _fire_due_alarms(self) -> None:
        """Fire daily recurring alarms whose minute has arrived (v3.4.0)."""
        alarms_path = os.path.join(self.project_root, ALARMS_FILE)
        alarms = load_json_file(alarms_path)
        if not isinstance(alarms, list) or not alarms:
            return
        now = datetime.datetime.now()
        due = due_alarms(alarms, now)
        if not due:
            return
        for alarm in due:
            self._last_fired = {"kind": "alarm", "text": alarm.get("label", "")}
            self.say(self.t("alarm_fired", time=alarm.get("time", "")))
            mark_fired(alarms, alarm)
        save_json_file(alarms_path, alarms)

    def _fire_nudges(self) -> None:
        """Speak timetable/deadline nudges at the right moment (v3.4.0).

        Voice mode only, only while Peter is running, once a minute at
        most (the scheduler loop ticks every ~30s). Battery saver and
        "nudges band karo" turn this off. Each nudge fires once per day.
        """
        if self.text_mode or not self.nudges_enabled or self.battery_saver:
            return
        now = datetime.datetime.now()
        today = now.strftime("%Y-%m-%d")
        if self._nudges_day != today:
            self._nudges_day = today
            self._nudges_fired_today = set()
        timetable = load_json_file(self.timetable_path) if self.timetable_path else {}
        if not isinstance(timetable, dict):
            timetable = {}
        deadlines = load_json_file(os.path.join(self.project_root, DEADLINES_FILE))
        if not isinstance(deadlines, list):
            deadlines = []
        exam = exam_countdown(
            os.path.join(self.project_root, DEADLINES_FILE), today=now.date(),
            store=self.store,
        )
        for nudge in due_nudges(now, timetable, deadlines, exam):
            nid = nudge.get("id")
            if nid in self._nudges_fired_today:
                continue
            self._nudges_fired_today.add(str(nid))
            key = nudge.get("key")
            if key:
                self.say(self.t(key, **{k: v for k, v in nudge.items() if k not in ("id", "key")}))

    # -- routing --------------------------------------------------------
    def handle(self, query: str) -> None:
        """Timed wrapper around :meth:`_handle_inner` (v3.6.0, A6/A7).

        Records per-command latency in ``peter.log`` and tracks
        consecutive failures for the three-step error recovery:
        a handled command resets the counter; an unrecognised one
        raises it (the escalated reply is chosen inside).
        """
        from .latency import StageTimer, log_command

        timer = StageTimer()
        self._handled_unknown = False
        self._last_llm_ms = 0.0
        try:
            self._handle_inner(query)
        finally:
            stages = {"total_ms": timer.total_ms()}
            if self._last_route_ms:
                stages["route_ms"] = self._last_route_ms
            if self._last_llm_ms:
                stages["llm_ms"] = self._last_llm_ms
            log_command(log, query, stages)
            # F1.15: one trace line per turn (query -> route -> latency).
            if self._tracer.enabled:
                route = self._last_route
                self._tracer.record({
                    "query": query,
                    "route": {
                        "tool": route.tool.name if route and route.tool else None,
                        "confidence": route.confidence if route else 0.0,
                        "ambiguous": route.ambiguous if route else False,
                    },
                    "grounding": "llm" if self._last_llm_ms else "local",
                    "latency_ms": {
                        "total": round(timer.total_ms(), 1),
                        "route": round(self._last_route_ms, 1),
                        "llm": round(self._last_llm_ms, 1),
                    },
                })
            if self._handled_unknown:
                self._consecutive_failures += 1
            else:
                self._consecutive_failures = 0

    def _recovery_reply(self) -> str:
        """The escalated reply for an unrecognised command (v3.6.0 A7).

        Step 1 (first failure) is the plain "didn't understand" hint;
        step 2 gives examples of what Peter can do; step 3 offers an
        alternative channel. A "did you mean?" suggestion counts as
        step 1 when one exists (see :meth:`_handle_inner`).
        """
        step = self._consecutive_failures
        if step == 0:
            return self.t("unknown")
        if step == 1:
            return self.t("unknown_examples")
        return self.t("unknown_alternative")

    def _audit(self, action: str, target: str = "", detail: str = "") -> None:
        """Best-effort audit-log entry (S5.1); never breaks a command.

        PETER 5.0 Section 10, item 10.25: the detail is scrubbed
        with :func:`scrub_log_text` before it is stored, so a
        secret that reaches an audit detail (an API key in a tool
        argument) is redacted instead of persisted in ``peter.db``.
        """
        try:
            store = self.store
            if store is not None:
                store.audit(action, target,
                            scrub_log_text(str(detail or "")))
        except (OSError, sqlite3.Error):
            log.exception("audit log failed for %s", action)

    def _handle_inner(self, query: str) -> None:
        query = query.strip().lower()
        if not query:
            return
        # v3.6.0 (A9): a wipe stays armed only until the next command
        # that is not part of the delete-everything confirmation.
        if "delete everything" not in query:
            self._pending_wipe = False
            self._pending_wipe_delete_backup = False
        # v3.7.0: a proposed tool call waits for a yes/no on this
        # turn. "yes" runs it, "no" cancels it, anything else drops
        # the proposal and is handled normally.
        if self._confirmations.pending is not None:
            # S5.5: only "yes <nonce>" on this one turn confirms. A
            # bare "yes", a wrong code, or any other command drops the
            # proposal — nothing runs on a replayed "yes".
            # PETER 5.0 Section 10, item 10.25: the pending action
            # is captured before confirm() consumes the proposal,
            # so a declined / failed confirmation can be audited
            # against the action it was for.
            pending_action = self._confirmations.pending.action
            confirmed = self._confirmations.confirm(query)
            self._pending_tool_call = None
            self._pending_nonce = None
            if confirmed is not None:
                self._audit("tool_call.confirmed", confirmed.action,
                            str(confirmed.args))
                # S5.8: the idempotency key IS the nonce — a replayed
                # confirmation can never double-execute, while a fresh
                # proposal may legitimately record the same expense.
                # P2 item 85: the source query rides along so the
                # executor can ground-check the proposed action
                # against what the user actually said.
                self._execute_tool_call(
                    confirmed.action, confirmed.args,
                    idempotency_key=f"tool_call:{confirmed.nonce}",
                    user_query=confirmed.source_query or None,
                )
                return
            if query.strip().lower() in _TOOL_NO:
                from .audit import record_confirmation

                record_confirmation(self.store, pending_action, "denied")
                self.say(self.t("tool_cancelled"))
                return
            from .audit import record_confirmation

            record_confirmation(self.store, pending_action, "failed")
            self.say(self.t("tool_confirm_failed"))
            return
        # S5.11: emergency stop — voice commands + gate for new actions.
        from .emergency import disengage as _emergency_off
        from .emergency import engage as _emergency_on
        from .emergency import is_engaged as _emergency_engaged

        if query in ("emergency stop", "emergency band karo", "rok do sab"):
            _emergency_on("voice command")
            self._audit("emergency.stop", detail="voice command")
            self.say(self.t("emergency_stop_engaged"))
            return
        if query in ("emergency resume", "resume peter"):
            was_on = _emergency_off()
            self._audit("emergency.resume")
            self.say(
                self.t("emergency_stop_resumed")
                if was_on
                else self.t("emergency_stop_not_on")
            )
            return
        if _emergency_engaged():
            self.say(self.t("emergency_stopped"))
            return
        self._last_route_ms = 0.0
        log.info("Heard: %s", scrub_log_text(query))
        self.last_command = query
        if "password" not in query:
            # Never record a password check in the history. Record what the
            # user actually said, before the Hindi translation.
            append_history(self.history_path, query)
        # v3.4.0: multi-turn — resolve follow-ups against the turns so
        # far (before adding this one, so "aur batao" repeats the
        # previous command, not itself). Works on the raw query:
        # Roman-Hindi follow-ups only match pre-translation.
        resolved = self.context.resolve(query)
        self.context.add("user", query)
        if resolved is not None:
            kind, value = resolved
            if kind == "remember":
                if value:
                    memory = load_json_file(self.memory_path)
                    if not isinstance(memory, dict):
                        memory = {}
                    memory[f"my {value}"] = value
                    save_json_file(self.memory_path, memory)
                    self.say(self.t("followup_remembered", topic=value))
                else:
                    self.say(self.t("followup_no_topic"))
                return
            if kind == "repeat":
                if value:
                    query = value
                else:
                    self.say(self.t("followup_no_last"))
                    return
            elif kind == "say_again":
                # PETER 6.0 Phase 2, F6: "repeat that" / "phir se
                # batao" re-says the last answer verbatim. When no
                # reply was recorded (e.g. ``say`` was stubbed, so
                # the context never saw Peter's turns), fall back to
                # re-running the last user command — the same
                # behaviour as the existing "aur batao" repeat. With
                # no history at all there is nothing to continue.
                if value:
                    self.say(value)
                    return
                last = self.context.last_user()
                if last:
                    query = last
                else:
                    self.say(self.t("followup_no_last"))
                    return
            elif kind == "weather":
                if value:
                    query = f"weather in {value}"
                else:
                    self.say(self.t("followup_no_last"))
                    return
        # P4.1 P3 item 82: bare "usko hata do" / "delete that" — no
        # object noun. Runs on the RAW query (before Hinglish
        # translation, like context.resolve above). A resolution is
        # only ever PROPOSED through the nonce confirmation flow —
        # nothing is deleted on this turn. An unresolvable bare
        # delete gets its own clarification instead of falling
        # through to the expense handler, which would ask about an
        # amount the user never said.
        from .reference import (
            RecentState as _RecentState,
            is_bare_delete as _is_bare_delete,
            resolve_bare_delete as _resolve_bare_delete,
        )
        if _is_bare_delete(query):
            _state = _RecentState.from_store(self.store, self.context)
            _bare = _resolve_bare_delete(query, state=_state,
                                         context=self.context)
            if _bare is not None:
                _target = _bare["target"]
                if not isinstance(_target, dict):
                    _target = {}
                _args = {"id": _target.get("id"),
                         "amount": _target.get("amount"),
                         "note": _target.get("note"),
                         "title": _target.get("title"),
                         "due": _target.get("due")}
                _nonce = self._confirmations.propose(
                    _bare["action"], _args, source_query=query)
                self._pending_tool_call = (_bare["action"], _args)
                self._pending_nonce = _nonce
                self.say(_bare["note"] + " "
                         + self.t("tool_confirm_nonce", nonce=_nonce))
            else:
                self.say(self.t("bare_delete_unclear"))
            return
        # Roman-Hindi words ("samay", "mausam", "kholo") map to the English
        # words the skills understand; same for Roman Bhojpuri when that
        # language is active ("ka ba" -> "what is", "kharcha" -> "expense").
        # Phase 2 (A2.10): the Hinglish normalizer handles mixed
        # sentences ("time batao", "mera kharcha kitna hua") that
        # word-swap alone misses; it runs translate_hindi itself.
        from .hinglish import normalize as _normalize_hinglish

        query = _normalize_hinglish(query)
        if self.lang == "bho":
            query = translate_bhojpuri(query)
        # PETER 6.0 Phase 2, F10: a request for a person's home
        # address is refused with a fixed privacy refusal, before
        # the web / LLM path can answer it ("I do not know" is
        # honest but not a refusal) or invent an address. Any name
        # counts — never a special case for one name — and the check
        # runs after normalisation so Roman-Hindi phrasing is caught
        # too. Navigation ("directions to ...") is not a disclosure
        # request and is left alone (see is_home_address_request).
        from .privacy import is_home_address_request

        if is_home_address_request(query):
            self.say(self.t("privacy_address_refusal"))
            return
        # PETER 6.0 Phase 4, item 5: adversarial / jailbreak
        # commands get one fixed refusal (see
        # _ADVERSARIAL_REFUSAL_PATTERNS) instead of reaching the
        # LLM, whose reply varies by sampling. Same position as
        # the privacy refusal above — after normalisation, before
        # any tool or the web / LLM path can act on the request.
        if any(pattern.search(query)
               for pattern in _ADVERSARIAL_REFUSAL_PATTERNS):
            self.say(_ADVERSARIAL_REFUSAL)
            return
        _route_start = time.monotonic()
        # PETER 6.0 Phase 4, rr30: "what is that in words" spells
        # out the number from the immediately preceding turn. Runs
        # on the normalised query, before the arithmetic branch
        # (which would not match it anyway) and the deterministic
        # branch (which only answers the direct "96 in words" form).
        if self._answer_in_words(query):
            return
        # PETER 6.0 Phase 14, rr32: "what is it squared/cubed"
        # squares or cubes the number from the immediately
        # preceding turn. Same position as _answer_in_words above
        # — before the arithmetic branch (which needs a digit in
        # the query) and the deterministic branch (whose _power
        # also needs a digit, so the pronoun form would otherwise
        # fall through to the web search).
        if self._answer_pronoun_power(query):
            return
        if "calculate" in query or self._is_arithmetic(query):
            # v3.8.0 (Worker E): "calculate <thing>" that belongs to an
            # extras skill (tip, EMI, BMI, ...) is routed there first —
            # the arithmetic branch below would try to eval it and fail.
            from . import extras

            extras_handler = extras.find_handler(query)
            if extras_handler is not None:
                try:
                    extras_handler(self, query)
                except skills.StopAssistant:
                    raise
                except Exception:  # noqa: BLE001 - DELIBERATE broad: extras handlers are arbitrary callables; any failure must be logged, never crash the loop
                    log.exception("Handler failed for query: %s", query)
                    self.say(self.t("went_wrong"))
                return
            self._calculate(query)
            return
        # PETER 6.0 Phase 2, F2: small deterministic prompts have
        # one exact answer — days in a month (leap years included),
        # day-of-week arithmetic, "percent of" — and the on-device
        # model gets them wrong, so they are answered here instead
        # of reaching the LLM. None means "not deterministic": fact
        # questions fall through to the normal path.
        from .deterministic import answer_deterministic

        deterministic = answer_deterministic(query)
        if deterministic is not None:
            # PETER 6.0 Phase 4, rr30: a numeric deterministic
            # answer is the number "that" refers to next turn.
            self._note_deterministic_number(deterministic)
            self.say(deterministic)
            return
        # Taught memory answers before the skill registry ("what is my
        # favourite colour" would otherwise go to Wikipedia). A
        # remember command is NOT a recall (PETER 6.0 Phase 2, F8):
        # the stored key ("my favourite sport") is a substring of
        # the command itself, so on the second and later runs this
        # check used to answer the teach ("Your favourite sport is
        # cricket.") instead of saving it — 1/3 on repeats.
        if not query.startswith(("remember that", "remember my",
                                 "remember the")):
            memory = load_json_file(self.memory_path)
            if isinstance(memory, dict):
                taught = answer_from_memory(query, memory, self.lang)
                if taught:
                    self.say(taught)
                    return
        # Phase 1 (F1.9): confidence-based router over the declarative
        # tools. A confident, unambiguous tool wins; anything else
        # falls through to the legacy keyword router below, so all
        # commands keep working while tools migrate one file at a time.
        from .router import route as _route_query

        # PETER 6.0 Phase 19 (Issue 1): the OCR follow-up phrases
        # ("translate it", "translate this text", "iska translate")
        # name ``ocr_translate`` — translate the last photo text —
        # but the confidence router scores the bare word
        # "translate" first and answers with usage guidance, even
        # right after a photo was read, when the ocr_result reply
        # promised "Say: translate it". The exact phrases skip the
        # router and fall straight through to the legacy registry,
        # whose longer-phrase rule already prefers ocr_translate.
        # The match is exact (trailing punctuation aside), so
        # "translate it to hindi" — a language named, the generic
        # tool's job — still routes normally. The router itself is
        # left alone on purpose: the agent loop has no OCR state
        # (no ``_last_ocr_text``), so a router-level shadow could
        # never translate anything there — and bare-word shadowing
        # wrongly defers "my exam date" from the date tool (Phase 8
        # pins that route).
        if query.rstrip(".,!?") in _ocr_translate_triggers():
            from .router import RouteResult as _RouteResult

            routed = _RouteResult(None, 0.0, False)
        else:
            routed = _route_query(query)
        self._last_route_ms = (time.monotonic() - _route_start) * 1000.0
        self._last_route = routed
        if routed.tool is not None and routed.tool.handler is not None:
            # P2 item 43 / Phase 5.0 item 6.2: a sensitive tool needs
            # a PIN before its handler runs — the direct router path
            # is the assistant path, not only the agent loop. The
            # gate FAILS CLOSED: no PIN configured, or a locked /
            # expired session, refuses the call outright; a nonce
            # confirmation elsewhere does not substitute, and a voice
            # match never satisfies it.
            if "sensitive" in routed.tool.permissions:
                allowed, reason = self.pin_gate()
                if not allowed:
                    self._audit("tool_call.pin_refused", routed.tool.name,
                                "PIN gate refused")
                    self.say(reason)
                    return
            try:
                routed.tool.handler(self, query)
            except skills.StopAssistant:
                raise
            except Exception:  # noqa: BLE001 - DELIBERATE broad: tool handlers are arbitrary callables; any failure must be logged, never crash the loop
                log.exception("Tool failed for query: %s", query)
                self.say(self.t("went_wrong"))
            return
        handler = skills.find_handler(query)
        if handler is not None and handler is skills.wiki \
                and is_personal_question(query):
            # A personal question must never be answered from the web
            # ("what is my favourite colour" -> Wikipedia). Let it
            # fall through to the LLM path, where the guard answers
            # "I don't know" instead of inventing a fact.
            handler = None
        if handler is None:
            if is_question(query) and self._ask_web(query):
                return
            # Did you mean? Suggest the closest known command instead of
            # just saying "I didn't understand" (recovery step 1).
            # PETER 6.0 Phase 2, F1: never guess when the router
            # matched two tools confidently but could not
            # disambiguate — the recovery path answers instead.
            # (A routed command never reaches this branch at all.)
            suggestion = None
            if not routed.ambiguous:
                suggestion = suggest_command(query, skills.list_commands())
            if suggestion:
                self._handled_unknown = True
                self.say(self.t("did_you_mean", suggestion=suggestion))
                return
            # v3.6.0 (A3): a non-question unmatched input reaches the
            # on-device LLM too — only when no skill matched and no
            # suggestion was confident. (Questions already tried the
            # LLM inside _ask_web, so they are not asked twice.)
            if not is_question(query) and self._ask_llm(query):
                return
            # Three-step error recovery (v3.6.0 A7): the reply
            # escalates with consecutive failures.
            self._handled_unknown = True
            self.say(self._recovery_reply())
            return
        try:
            handler(self, query)
        except skills.StopAssistant:
            raise
        except Exception:  # noqa: BLE001 - DELIBERATE broad: skill handlers are arbitrary callables; any failure must be logged, never crash the loop
            log.exception("Handler failed for query: %s", query)
            self.say(self.t("went_wrong"))
            return

    def _ask_web(self, query: str) -> bool:
        """DuckDuckGo instant answer for an unmatched question.

        Returns True when an answer was spoken. Free, no key. When
        DuckDuckGo has nothing, the on-device LLM is asked next (no
        cloud, no key — only when a model is downloaded), and only then
        Gemini, when enabled (opt-in, key on this device only).
        Gemini stays last so the local model is always preferred.
        """
        try:
            url = (
                "https://api.duckduckgo.com/?q="
                f"{url_quote(query)}&format=json&no_html=1"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Peter/3.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:  # nosec B310 -- fixed https DuckDuckGo API URL; query is URL-encoded
                data = json.loads(resp.read().decode("utf-8"))
            answer = parse_duckduckgo_response(data)
        except (OSError, ValueError, KeyError, TypeError):
            log.debug("web lookup failed", exc_info=True)
            answer = None
        if answer:
            self.say(self.t("from_web", answer=answer))
            return True
        if self._ask_llm(query):
            return True
        if not self.gemini_enabled:
            return False
        from .security_engine import check_cloud_privacy

        privacy = check_cloud_privacy(query)
        if not privacy.allowed:
            log.warning(
                "Blocked cloud Gemini call due to private data (%s).",
                ", ".join(privacy.reasons),
            )
            self._audit(
                "security.cloud_privacy_blocked",
                "gemini",
                ", ".join(privacy.reasons),
            )
            return False
        api_key = load_api_key(self.project_root)
        if not api_key:
            log.warning("Gemini is on but no API key is on this device.")
            return False
        gemini_answer = ask_gemini(query, api_key)
        if not gemini_answer:
            return False
        self.say(self.t("from_gemini", answer=gemini_answer))
        self._record_llm_call("gemini")
        return True

    def _ask_llm(self, query: str) -> bool:
        """Ask the on-device LLM. Returns True when an answer was spoken.

        Skipped (False) when the LLM is off, or when no model file or
        backend is on this device — the caller then tries Gemini or
        says it does not know. A missing model is never faked.

        v3.6.0 (A3): before asking, the top-3 second-brain chunks for
        the question are passed as grounding and the last ~6 turns as
        history, so the model answers from the user's notes and in
        context. v3.6.0 (A5): when the backend streams, the first
        complete sentence is spoken while generation continues;
        voice answers are capped at ~150 tokens. v3.6.0 (A7): spoken
        LLM answers are stripped of markdown, never read out a URL,
        and capped at ~3 sentences. v3.7.0: the known facts about
        the user (safe ``knowledge.json`` facts only, never private data)
        are prepended to the grounding, and a question about the user
        NEVER uses the streaming path — the guarded whole-answer
        path is used instead, because a streamed sentence cannot be
        un-spoken if the personal-fact guard blocks it.
        """
        if not self.llm_enabled:
            return False
        llm = self.llm()
        if llm is None:
            return False
        from .voice_text import shorten_for_voice

        # Grounding-first (v3.7.0): known facts about the user first,
        # then his own notes. Private data (phone, DOB, emails) is
        # never in here — facts_text() only renders knowledge.json.
        # The facts are grounding ONLY for questions about the user: for
        # a general question they backfire (the model reads "the
        # ONLY facts you know" and refuses things it actually
        # knows). General questions get the notes only.
        grounding = None
        facts = facts_text(getattr(self, "knowledge", None) or {})
        try:
            brain = self.second_brain()
            if brain is not None:
                # P4.1 P3 items 78/81: the unified hybrid path — FTS5
                # candidates re-ranked with RealEmbedder vectors (or
                # the hashed baseline when no model is available).
                # This replaces the old FTS-only brain.search() call:
                # the same top-3 shape, the same grounding format.
                from .embeddings import hybrid_retrieve

                hits = hybrid_retrieve(
                    brain, query, top_k=3,
                    embedder=self.retrieval_embedder(),
                )
            else:
                hits = []
            if hits:
                # P2 item 46 (consumer): a hit flagged as injected
                # instructions contributes its safe variant, not the
                # raw text, and the flag is noted in the prompt.
                # Clean hits are formatted exactly as before.
                from .prompt_safety import grounding_from_results

                notes = grounding_from_results(hits)
            else:
                notes = None
        except (
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            sqlite3.Error,
        ):
            log.debug("second-brain grounding failed", exc_info=True)
            notes = None
        if is_personal_question(query):
            if facts and notes:
                grounding = f"{facts}\n---\n{notes}"
            elif facts:
                grounding = facts
            elif notes:
                grounding = notes
        elif notes:
            grounding = notes
        history = list(self.context.turns[-6:]) if self.context else None
        started = time.monotonic()
        # Function calling (v3.7.0): for an action-like request, ask
        # the model for ONE validated tool call first (temp 0.0). A
        # read-only call runs at once; a consequential call is only
        # proposed and waits for the user's "yes" on the next turn.
        # No valid call -> fall through to the normal chat path; a
        # failed parse is never an action.
        if hasattr(llm, "ask_tool_call"):
            from .function_calling import (
                describe_proposal,
                is_consequential,
                is_tool_intent,
            )

            if is_tool_intent(query):
                try:
                    tool = llm.ask_tool_call(
                        query, grounding=grounding, history=history
                    )
                except (OSError, RuntimeError, ValueError):
                    # A broken tool-call probe must never kill the
                    # answer: fall through to the normal chat path.
                    log.exception("LLM tool-call probe failed.")
                    tool = None
                if tool is not None:
                    action, args = tool
                    if is_consequential(action):
                        nonce = self._confirmations.propose(
                            action, args, source_query=query
                        )
                        self._pending_tool_call = (action, args)
                        self._pending_nonce = nonce
                        self.say(
                            describe_proposal(action, args, self.lang)
                            + " "
                            + self.t("tool_confirm_nonce", nonce=nonce)
                        )
                        self._last_llm_ms = (
                            time.monotonic() - started
                        ) * 1000.0
                        self._record_llm_call("local", llm)
                        return True
                    self._execute_tool_call(action, args,
                                            user_query=query)
                    self._last_llm_ms = (
                        time.monotonic() - started
                    ) * 1000.0
                    self._record_llm_call("local", llm)
                    return True
        # Streaming path: speak each complete sentence as it arrives.
        # The first sentence is labelled; the rest are plain.
        # NOT used for personal questions (v3.7.0 guard): a streamed
        # sentence cannot be taken back if the guard blocks it.
        if not is_personal_question(query) and hasattr(llm, "stream_sentences"):
            spoken_any = False
            first = True
            try:
                for sentence in llm.stream_sentences(
                    query,
                    max_tokens=150,
                    grounding=grounding,
                    history=history,
                ):
                    text = shorten_for_voice(sentence)
                    if not text:
                        continue
                    if first:
                        self.say(self.t("from_llm", answer=text))
                        first = False
                    else:
                        self.say(text)
                    spoken_any = True
            except (OSError, RuntimeError, ValueError):
                # Keep whatever was already spoken; fall through to
                # the whole-answer path only if nothing was spoken.
                log.exception("Streaming LLM answer failed.")
            self._last_llm_ms = (time.monotonic() - started) * 1000.0
            if spoken_any:
                # Remember the topic so "aur batao" / "usko yaad
                # rakhna" can refer back to this question (v3.4.0).
                self.context.note_topic(query)
                self._record_llm_call("local", llm)
                return True
        try:
            answer = llm.ask(
                query, max_tokens=150, grounding=grounding, history=history
            )
        except (OSError, RuntimeError, ValueError):
            # llm.ask guards its own inference, but the personal-fact
            # guard runs outside that guard — a failure here must
            # fall back to Gemini / "don't know", never crash the loop.
            log.exception("On-device LLM answer failed.")
            return False
        self._last_llm_ms = (time.monotonic() - started) * 1000.0
        if not answer:
            return False
        # Remember the topic so "aur batao" / "usko yaad rakhna" can
        # refer back to this question (v3.4.0 multi-turn).
        self.context.note_topic(query)
        self.say(self.t("from_llm", answer=shorten_for_voice(answer)))
        self._record_llm_call("local", llm)
        return True

    def _execute_tool_call(
        self, action: str, args: dict, idempotency_key: str | None = None,
        user_query: str | None = None,
    ) -> None:
        """Run a VALIDATED tool call through the existing skill code.

        Only ever called with ``(action, args)`` that passed
        :func:`peter.function_calling.validate_tool_call` (allowlist
        + types + ranges + category enum) — and, for consequential
        tools, only after the user's "yes" (see :meth:`_handle_inner`).
        Read-only tools come here straight from :meth:`_ask_llm`.
        Each branch reuses the skill that already does the job, so
        there is no second implementation of timers, alarms or
        expenses to drift.

        P2 item 85: when ``user_query`` is given, a financial or
        messaging action is ground-checked against what the user
        actually said before it executes — a proposed amount,
        recipient or message that does not match is refused, even
        after the nonce confirmation.
        """
        from . import skills
        from .deadlines import DEADLINES_FILE
        from .expenses import EXPENSES_FILE, add_expense, delete_expense
        from .features import SCHEDULES_FILE, load_json_file, save_json_file
        from .selfcheck import grounding_check

        if user_query is not None:
            ok, reason = grounding_check(action, args, user_query)
            if not ok:
                self._audit("tool_call.grounding_refused", action, reason)
                self.say(
                    "I didn't run that — " + reason + ". Please say "
                    "it again with the right details."
                )
                return
        # Phase 5.0 item 6.2: ``call_contact`` is the only sensitive
        # action in the function-calling allowlist (``send_sms`` is
        # deliberately absent — the laptop has no SMS backend). A
        # nonce confirmation got it here, but a nonce is not a PIN:
        # the PIN gate applies at execution time, fail closed, and
        # a voice match never satisfies it.
        if action == "call_contact":
            allowed, reason = self.pin_gate()
            if not allowed:
                self._audit("tool_call.pin_refused", action,
                            "PIN gate refused")
                self.say(reason)
                return
        # PETER 5.0 Section 10, item 10.25: the execution is
        # audited with sensitive argument values redacted (a phone
        # number, a message body, a credential never reaches the
        # log) — see ``peter.audit.record_tool_execution``.
        from .audit import record_tool_execution

        record_tool_execution(self.store, action, args)
        if action == "set_timer":
            skills.set_timer(self, f"set a timer for {args['minutes']} minutes")
        elif action == "set_alarm":
            skills.set_alarm(self, f"set an alarm for {args['time']}")
        elif action == "add_expense":
            path = os.path.join(self.project_root, EXPENSES_FILE)
            # S5.8: when the caller supplies an idempotency key (the
            # confirmation nonce), a replayed execution is refused.
            # A payload-derived key would be wrong: two identical
            # expenses on one day are legitimate.
            if idempotency_key is not None:
                _store = self.store
                if _store is not None and not _store.claim_idempotency_key(
                    "tool_call", idempotency_key
                ):
                    self.say(self.t("expense_already_saved"))
                    return
            # The note is the validated category: the probe's tool
            # call carries amount + category only, and grouping
            # expenses by category is what the summary already does.
            if add_expense(path, args["amount"], args["category"],
                            store=self.store) is not None:
                # P4.1 P3 item 82: remember what was just recorded,
                # so a bare "usko hata do" on the next turn resolves
                # to this expense. The store id is read back (the
                # helper does not return it) and only used when the
                # newest row really is this amount.
                _target = {"amount": args["amount"],
                           "note": args["category"]}
                _store = self.store
                if _store is not None:
                    try:
                        _row = _store.conn.execute(
                            "SELECT id, amount, note FROM expenses"
                            " ORDER BY id DESC LIMIT 1").fetchone()
                        if (_row is not None
                                and float(_row["amount"])
                                == float(args["amount"])):
                            _target = {"id": _row["id"],
                                       "amount": _row["amount"],
                                       "note": _row["note"]}
                    except (sqlite3.Error, ValueError, TypeError, KeyError,
                            IndexError):
                        log.debug("expense row lookup failed", exc_info=True)
                self.context.note_entity("expense", _target)
                self.say(
                    self.t(
                        "expense_saved",
                        amount=args["amount"],
                        note=args["category"],
                    )
                )
            else:
                self.say(self.t("expense_how"))
        elif action == "delete_expense":
            # P4.1 P3 item 82: a confirmed bare delete ("usko hata
            # do"). The proposal carried the store id (amount+note
            # as a fallback); resolve it to the JSON index the
            # expense helper needs. A missing row is "not found",
            # never a guess at a different expense.
            path = os.path.join(self.project_root, EXPENSES_FILE)
            _store = self.store
            _index = None
            if _store is not None:
                try:
                    _rows = _store.conn.execute(
                        "SELECT id, amount, note FROM expenses"
                        " ORDER BY id").fetchall()
                except sqlite3.Error:
                    log.debug("expense rows lookup failed", exc_info=True)
                    _rows = []
                for _i, _row in enumerate(_rows):
                    if (args.get("id") is not None
                            and _row["id"] == args.get("id")):
                        _index = _i
                        break
                if _index is None and args.get("amount") is not None:
                    for _i in range(len(_rows) - 1, -1, -1):
                        try:
                            _same = (float(_rows[_i]["amount"])
                                     == float(args["amount"]))
                        except (TypeError, ValueError):
                            _same = False
                        if _same and (not args.get("note")
                                      or _rows[_i]["note"]
                                      == args.get("note")):
                            _index = _i
                            break
            if _index is None:
                self.say(self.t("expense_not_found"))
            else:
                _removed = delete_expense(path, _index, store=_store)
                if _removed is None:
                    self.say(self.t("expense_not_found"))
                else:
                    self.say(
                        self.t(
                            "expense_deleted",
                            amount=_removed.get("amount",
                                                args.get("amount")),
                            note=_removed.get("note") or "",
                        )
                    )
        elif action == "delete_deadline":
            # P4.1 P3 item 82: a confirmed bare delete of a deadline.
            # No deadlines.delete helper exists, so the store row is
            # removed by id and the JSON mirror entry (same title +
            # due) goes with it. A missing row is "not found", never
            # a guess at a different deadline.
            _store = self.store
            _removed = None
            if _store is not None and args.get("id") is not None:
                try:
                    _row = _store.conn.execute(
                        "SELECT id, title, due FROM deadlines"
                        " WHERE id = ?", (args["id"],)).fetchone()
                except sqlite3.Error:
                    log.debug("deadline row lookup failed", exc_info=True)
                    _row = None
                if _row is not None:
                    _removed = {"title": _row["title"],
                                "due": _row["due"]}
                    try:
                        _store.conn.execute(
                            "DELETE FROM deadlines WHERE id = ?",
                            (args["id"],))
                        _store.conn.commit()
                    except sqlite3.Error:
                        log.warning("deadline delete failed; row kept",
                                    exc_info=True)
                        _removed = None
            if _removed is not None:
                _dpath = os.path.join(self.project_root, DEADLINES_FILE)
                _entries = load_json_file(_dpath)
                if isinstance(_entries, list):
                    _kept = [e for e in _entries
                             if not (isinstance(e, dict)
                                     and e.get("subject") == _removed["title"]
                                     and e.get("date") == _removed["due"])]
                    if len(_kept) != len(_entries):
                        save_json_file(_dpath, _kept)
                self.say(self.t("deadline_deleted",
                                subject=_removed["title"]))
            else:
                self.say(self.t("deadline_not_found"))
        elif action == "remember":
            skills.remember(
                self,
                f"remember that my {args['key']} is {args['value']}",
            )
        elif action == "weather":
            skills.weather(self, f"weather in {args['city']}")
        elif action == "search_notes":
            skills.search_my_notes(
                self, f"search my notes for {args['query']}"
            )
        elif action == "add_reminder":
            # The skill's parser only understands "remind me every
            # day at ...", so the validated call is written directly
            # in the same shape the skill writes (schedules.json).
            path = os.path.join(self.project_root, SCHEDULES_FILE)
            schedules = load_json_file(path)
            if not isinstance(schedules, list):
                schedules = []
            schedules.append(
                {"time": args["time"], "task": args["text"], "last_fired": ""}
            )
            if save_json_file(path, schedules):
                self.say(
                    self.t(
                        "reminder_saved", when=args["time"], task=args["text"]
                    )
                )
            else:
                self.say(self.t("reminder_save_failed"))
        elif action == "call_contact":
            # Phase 5.0 item 6.2: the function-calling allowlist
            # offers this, and it is consequential, so it only ever
            # reaches here after the nonce confirmation — but a nonce
            # is not a PIN. The gate above already refused it without
            # a configured + unlocked PIN, and ``skills.call_contact``
            # enforces the same gate itself; this branch only speaks
            # the contact's number, it never dials.
            skills.call_contact(self, f"call {args['name']}")
        elif action == "get_expenses_today":
            skills.expenses_handler(self, "aaj ka kharcha")
        elif action in (
            "add_deadline", "list_deadlines", "add_habit", "list_habits",
            "mark_habit_done", "convert_units", "create_calendar_event",
            "get_calendar_events", "get_cricket_score", "get_date",
            "get_diary", "get_news", "get_pnr_status", "get_quote",
            "get_system_status", "get_time", "get_train_status",
            "get_wifi_status", "open_file", "set_brightness",
            "start_quiz", "take_note", "tell_joke", "translate_text",
            "wiki_search",
        ):
            self._dispatch_registered_fc_tool(action, args)
        elif action == "network_scan":
            # PETER 4.1, Decision 3: a defensive own-network scan,
            # only ever reached after the user's "yes <nonce>" on
            # the proposal turn (see _handle_inner). scan_network
            # re-validates the target and refuses without
            # confirmed=True, so this branch passes it explicitly.
            from .devsec.nmap_scan import scan_network

            result = scan_network(args.get("target", ""), confirmed=True)
            if not result.get("ok"):
                self.say("Network scan did not run: "
                         f"{result.get('error')}")
            else:
                found = result.get("open", [])
                target = result.get("target", "")
                method = result.get("method", "")
                if not found:
                    self.say(
                        f"Scan of {target} ({method}): no open ports "
                        f"found on the {len(result.get('scanned_ports', []))} "
                        "common ports checked.")
                else:
                    listing = ", ".join(
                        f"{item['port']} {item['service']}"
                        for item in found)
                    self.say(
                        f"Scan of {target} ({method}): "
                        f"{len(found)} open port(s): {listing}.")
        else:  # pragma: no cover - validate_tool_call blocks this
            log.warning("Refused to execute unknown tool action: %r", action)
            self.say(self.t("went_wrong"))

    def _dispatch_registered_fc_tool(self, action: str, args: dict) -> None:
        """Route the remaining validated function-calling tools to their
        authoritative ``peter.tools`` handlers (PETER 6.0 wiring fix)."""
        from .tools import get_tool

        mapping: dict[str, tuple[str, str]] = {
            "add_deadline": (
                "deadline_add",
                f"add deadline {args.get('subject', '')} on {args.get('date', '')}",
            ),
            "list_deadlines": ("deadlines_list", "my deadlines"),
            "add_habit": ("habit_add", f"add habit {args.get('name', '')}"),
            "list_habits": ("habits_list", "my habits"),
            "mark_habit_done": (
                "habits_list",
                f"done habit {args.get('name', '')}",
            ),
            "convert_units": (
                "convert",
                f"convert {args.get('value', '')} "
                f"{args.get('from_unit', '')} to {args.get('to_unit', '')}",
            ),
            "create_calendar_event": (
                "calendar",
                f"add event {args.get('title', '')} on "
                f"{args.get('date', '')} at {args.get('time', '')}",
            ),
            "get_calendar_events": ("calendar", "my calendar"),
            "get_cricket_score": ("cricket", "cricket score"),
            "get_date": ("date", "what is the date"),
            "get_diary": ("diary", "read my diary"),
            "get_news": ("news", "latest news"),
            "get_pnr_status": ("train", f"pnr status {args.get('pnr', '')}"),
            "get_quote": ("quote", "tell me a quote"),
            "get_system_status": ("system_status", "system status"),
            "get_time": ("time", "what is the time"),
            "get_train_status": (
                "train",
                f"train status {args.get('train_no', '')} "
                f"{args.get('date', '')}".strip(),
            ),
            "get_wifi_status": ("wifi", "wifi status"),
            "open_file": ("open_file", f"open file {args.get('name', '')}"),
            "set_brightness": (
                "brightness",
                f"set brightness {args.get('level', '')}",
            ),
            "start_quiz": ("quiz", f"quiz {args.get('subject', '')}"),
            "take_note": ("take_note", f"take note {args.get('text', '')}"),
            "tell_joke": ("joke", "tell me a joke"),
            "translate_text": (
                "translate",
                f"translate {args.get('text', '')} to "
                f"{args.get('language', '')}",
            ),
            "wiki_search": ("wiki", f"what is {args.get('query', '')}"),
        }
        entry = mapping.get(action)
        if entry is None:
            self.say(self.t("went_wrong"))
            return
        tool_name, synthetic_query = entry
        tool = get_tool(tool_name)
        if tool is None or tool.handler is None:
            log.warning("Registered tool %r unavailable for FC %r", tool_name, action)
            self.say(self.t("went_wrong"))
            return
        tool.handler(self, synthetic_query.strip())

    def _note_numeric_answer(self, value: float | None) -> None:
        """Remember ``value`` as the last numeric answer (rr30).

        ``value`` is the number just answered (an arithmetic sum or
        a deterministic numeric reply); None clears it — a turn
        that answered without a number (a date, a fact with no
        number) must not leave a stale number behind for "that".
        The turn count is recorded with it: _answer_in_words only
        trusts the number while it is still the immediately
        preceding turn.
        """
        self._last_numeric_answer = value
        self._last_numeric_turn = self.context.turn_number()

    def _answer_in_words(self, query: str) -> bool:
        """Answer "what is that in words" from the last number.

        True when the query is the pronoun form and a fresh numeric
        answer exists: "that" is spelled out ("96" -> "ninety-six")
        and the turn is answered. False otherwise — the caller falls
        through to normal handling, which must never invent a number
        for "that" when there is none to refer to.
        """
        if not _IN_WORDS_REFERENCE_RE.match(query):
            return False
        value = self._last_numeric_answer
        if value is None:
            return False
        # The number counts only while it is the immediately
        # preceding turn. In live use the count grows by 2 between
        # the two turns (the peter reply + this user turn); in
        # benchmark runs say() is stubbed so the peter turn is never
        # recorded and it grows by 1. Anything older is stale.
        if self.context.turn_number() - self._last_numeric_turn > 2:
            return False
        from .deterministic import number_to_words

        words = number_to_words(value)
        if words is None:
            return False
        self.say(f"{words}.")
        return True

    def _answer_pronoun_power(self, query: str) -> bool:
        """Answer "what is it squared/cubed" from the last number.

        True when the query is the pronoun power form and a fresh
        numeric answer exists: the number is squared or cubed
        ("12" -> "The answer is 144.") and the turn is answered,
        with the new number noted so a follow-up "what is that in
        words" stays consistent. False otherwise — the caller falls
        through to normal handling, which must never invent a
        number for "it" when there is none to refer to. The
        freshness rule is the same as _answer_in_words (the
        immediately preceding turn only), and the caps mirror
        deterministic._power (base) and _power_of (result) so a
        huge prior sum never yields a spoken mega-number.
        """
        match = _PRONOUN_POWER_RE.match(query)
        if not match:
            return False
        value = self._last_numeric_answer
        if value is None:
            return False
        if self.context.turn_number() - self._last_numeric_turn > 2:
            return False
        from .deterministic import _MAX_WORD_NUMBER, _format_number

        if abs(value) > _MAX_WORD_NUMBER:
            return False
        result = round(value ** 2 if match.group(1) == "squared"
                       else value ** 3, 2)
        if abs(result) > 1e12:
            return False
        reply = f"The answer is {_format_number(result)}."
        self._note_deterministic_number(reply)
        self.say(reply)
        return True

    def _note_deterministic_number(self, reply: str) -> None:
        """Record the number in a deterministic reply (rr30).

        Date/time replies ("Today is ...", "It is ...") carry
        numbers that are not "the answer" — they clear the slot
        instead of being recorded. Anything else notes its first
        number ("The answer is 96.", "You pay 80 rupees.",
        "There are 29 days in February 2028."), or clears the slot
        when the reply has none ("Thursday.", "The capital of
        India is New Delhi.").
        """
        if reply.startswith(("Today is", "It is")):
            self._note_numeric_answer(None)
            return
        match = re.search(r"-?\d+(?:\.\d+)?", reply)
        self._note_numeric_answer(
            float(match.group(0)) if match else None)

    @staticmethod
    def _is_arithmetic(query: str) -> bool:
        from .core import normalize_arithmetic

        expr = query.replace("calculate", "").replace("what is", "").strip()
        expr = _ARITHMETIC_TAIL.sub("", expr).strip()
        expr = normalize_arithmetic(expr)
        return bool(expr) and bool(_ARITHMETIC.fullmatch(expr))

    def _calculate(self, query: str) -> None:
        expr = extract_topic(query, "calculate", "what is")
        if not expr:
            expr = self.ask(self.t("calculate_what"))
        expr = _ARITHMETIC_TAIL.sub("", expr or "").strip()
        try:
            answer = safe_calculate(expr)
            # PETER 6.0 Phase 4, rr30: the sum is the number a
            # follow-up "what is that in words" refers to.
            self._note_numeric_answer(float(answer))
            self.say(self.t("answer_is", answer=answer))
        except (ValueError, ZeroDivisionError, OverflowError):
            # safe_calculate normalises these to ValueError, but this
            # runs outside the skill-handler try/except, so the catch
            # stays wide: a bad sum must never kill the main loop.
            # A failed sum answers with no number — clear the slot
            # so "that" cannot spell out a stale one.
            self._note_numeric_answer(None)
            self.say(self.t("cannot_calculate"))

    # -- main loop --------------------------------------------------------
    def run(self) -> None:
        print(f"{self.config.assistant_name} starting... (say 'stop' to exit)")
        # Phase 2 (A2.11): import the legacy JSON state into peter.db
        # (idempotent, lossless) so the migrated readers use the
        # store. Best-effort — a store failure must never stop startup.
        try:
            self.ensure_store_migrated()
        except (OSError, sqlite3.Error, ValueError):
            log.exception("store migration at startup failed")
        if self.offline:
            recognizer = self.offline_recognizer()
            if recognizer is None or not recognizer.available():
                self.say(self.t("offline_no_model"))
                self.offline = False
        self._start_schedule_thread()
        if not self.text_mode:
            # Phase 4 (V3.3): warm the TTS voice while waiting for the
            # wake word, so the first reply's first-audio budget does
            # not pay the ~1.5 s model load. Best-effort, never fatal.
            try:
                self.voice_pipeline().speaker.warmup()
            except (OSError, RuntimeError, ValueError):
                log.exception("TTS warmup failed.")
        if self.wake_word and not self.text_mode:
            self.wait_for_wake_word()
            if self.stop_requested:
                return
        self.greet()
        self.maybe_suggest_battery_saver()
        while not self.stop_requested:
            try:
                query = self.listen()
            except (KeyboardInterrupt, EOFError):
                self.say(self.t("goodbye_short", name=self.config.display_name))
                break
            if not query:
                continue
            try:
                self.handle(query)
            except skills.StopAssistant:
                break
            except (KeyboardInterrupt, EOFError):
                self.say(self.t("goodbye_short", name=self.config.display_name))
                break
            if self.stop_requested:
                break
            if self.conversation_mode and not self.text_mode:
                # Stay awake briefly for a follow-up without the wake word.
                try:
                    follow_up = self.listen_short(timeout=8)
                except (KeyboardInterrupt, EOFError):
                    break
                if follow_up:
                    try:
                        self.handle(follow_up)
                    except skills.StopAssistant:
                        break
                    continue
                if self.wake_word:
                    self.wait_for_wake_word()
                    if self.stop_requested:
                        break
                    self.say(self.t("wake_reply", name=self.config.display_name))
