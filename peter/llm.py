"""On-device LLM brain (v3.5.0) — a small model that runs on this device.

Peter answers from its own skills first, then the free DuckDuckGo web
search. Only when both fail does it ask a small language model that
runs locally with llama.cpp (``llama-cpp-python``) — no cloud, no API
key, nothing leaves the device. The model is downloaded ONCE to
``~/.peter/models/`` (see :func:`download_instructions`) and is never
in the repo.

The model is lazy-loaded: importing this module never loads anything
heavy, and the model file is only opened on the first question that
actually needs it, so Peter's startup stays fast.

If ``llama-cpp-python`` or the model file is missing, :class:`LocalLLM`
reports itself unavailable and the caller falls back to Gemini (when
opted in) or says it does not know — a missing model is never faked.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from .grounding import (
    GIBBERISH_CLARIFICATION,
    GROUNDED_SYSTEM_PROMPT,
    guard_answer,
    is_gibberish_query,
    is_personal_question,
)

log = logging.getLogger(__name__)

# Where the one-time model download lives (home folder, never the repo).
MODEL_BASE = os.path.join(os.path.expanduser("~"), ".peter", "models")

#: Recommended model: Qwen2.5-1.5B-Instruct, Q4_K_M quantisation.
#: ~1.0 GB — the biggest model that still runs comfortably on a laptop
#: and on a modern phone (needs ~2 GB free RAM while answering).
RECOMMENDED_MODEL: dict[str, Any] = {
    "name": "Qwen2.5-1.5B-Instruct (Q4_K_M)",
    "repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
    "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
    "size_bytes": 1117320736,
    "size_human": "~1.0 GB",
    "url": (
        "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/"
        "resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf"
    ),
}

#: Smaller fallback for low-RAM phones: Qwen2.5-0.5B-Instruct, Q4_K_M.
#: ~380 MB. Answers are shorter and weaker than the 1.5B model, but it
#: runs on ~1 GB free RAM.
SMALL_MODEL = {
    "name": "Qwen2.5-0.5B-Instruct (Q4_K_M)",
    "repo": "bartowski/Qwen2.5-0.5B-Instruct-GGUF",
    "file": "Qwen2.5-0.5B-Instruct-Q4_K_M.gguf",
    "size_bytes": 397808192,
    "size_human": "~380 MB",
    "url": (
        "https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/"
        "resolve/main/Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"
    ),
}

#: Bigger on-device option (PETER 4.1, item 63): Qwen2.5-3B-Instruct,
#: Q4_K_M. ~1.9 GB. It fits a 6 GB phone ONLY with headroom — it
#: needs roughly 3 GB free RAM while answering and answers more
#: slowly than the 1.5B model, so it is an option, not the default.
#: ``size_bytes`` is an ESTIMATE (3.09B params at Q4_K_M density),
#: not a measured download: no model was downloaded in this VM, so
#: the file size, the speed and any quality gain over the 1.5B model
#: are all unverified until a real phone run measures them.
QWEN_3B_MODEL = {
    "name": "Qwen2.5-3B-Instruct (Q4_K_M)",
    "repo": "Qwen/Qwen2.5-3B-Instruct-GGUF",
    "file": "qwen2.5-3b-instruct-q4_k_m.gguf",
    "size_bytes": 1920000000,
    "size_estimated": True,
    "size_human": "~1.9 GB (estimate)",
    "url": (
        "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/"
        "resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf"
    ),
    "phone_note": (
        "Fits a 6 GB phone with caveats: needs ~3 GB free RAM while "
        "answering and is slower than the 1.5B model. Quality gain "
        "over 1.5B not measured — not downloaded or run here."
    ),
}

#: Second on-device family (PETER 4.1, item 63): Gemma 2B instruct,
#: Q4_K_M. ~1.6 GB (estimate, same caveat as the 3B entry: no
#: download was made, so size/speed/quality are unverified here).
#: Gemma needs a ``.task`` conversion for MediaPipe in-app use; the
#: GGUF below is the llama.cpp (Termux/laptop) form. Independent
#: comparisons put Gemma 2B roughly on par with Qwen2.5-1.5B, not
#: ahead of it — it is an alternative, not an upgrade.
GEMMA_2B_MODEL = {
    "name": "Gemma 2B instruct (Q4_K_M)",
    "repo": "bartowski/gemma-2-2b-it-GGUF",
    "file": "gemma-2-2b-it-Q4_K_M.gguf",
    "size_bytes": 1600000000,
    "size_estimated": True,
    "size_human": "~1.6 GB (estimate)",
    "url": (
        "https://huggingface.co/bartowski/gemma-2-2b-it-GGUF/"
        "resolve/main/gemma-2-2b-it-Q4_K_M.gguf"
    ),
    "phone_note": (
        "Fits a 6 GB phone with caveats (needs ~2-3 GB free RAM "
        "while answering). GGUF form is for llama.cpp; in-app "
        "MediaPipe use needs a .task conversion. Not downloaded "
        "or run here."
    ),
}

#: Every on-device model Peter knows, in preference order for a
#: general question (1.5B default, 0.5B low-RAM fallback, 3B and
#: Gemma 2B as larger alternatives). Filenames must stay in sync
#: with ``KNOWN_LOCAL_MODELS`` in :mod:`peter.model_selector`
#: (tests enforce this).
LOCAL_MODEL_OPTIONS = (RECOMMENDED_MODEL, SMALL_MODEL, QWEN_3B_MODEL,
                       GEMMA_2B_MODEL)

#: Models deliberately NOT registered as usable on the phone
#: (PETER 4.1, item 63). A 7B Q4_K_M model is a ~4.7 GB file and
#: needs ~5 GB+ runtime RAM — it does not fit a 6 GB phone, full
#: stop. It is listed here so the exclusion is explicit and so a
#: future "just add 7B" change has to argue with this note first.
#: (On a laptop with 16 GB RAM a 7B would run; the exclusion is
#: about the phone, not about the model family.)
RULED_OUT_LOCAL_MODELS = {
    "qwen2.5-7b-instruct-q4_k_m.gguf": (
        "7B Q4_K_M (~4.7 GB file, ~5 GB+ runtime RAM) does not fit "
        "a 6 GB phone — ruled out as a phone model."
    ),
}

#: Chat template for Qwen2.5-Instruct models (ChatML). The model was
#: trained on this format; a plain prompt gets rambling completions.
CHAT_TEMPLATE = (
    "<|im_start|>system\n{system}<|im_end|>\n"
    "<|im_start|>user\n{user}<|im_end|>\n"
    "<|im_start|>assistant\n"
)
STOP_TOKENS = ["<|im_end|>", "<|endoftext|>"]

DEFAULT_SYSTEM_PROMPT = (
    "You are Peter, a helpful personal voice assistant. Answer briefly, "
    "in 2-3 short sentences. Reply in the same language as the question "
    "(Roman Hindi or English). Never invent facts about the user or "
    "their life."
)


def build_prompt_for_bench(
    user_text: str, system: str | None = None, grounding: str | None = None
) -> str:
    """ChatML prompt for a question (module-level, for bench scripts).

    v3.7.0: ``grounding`` (known facts about the user + their notes) is
    prepended as the facts block, and a personal question gets the
    strict grounded system prompt unless the caller passes its own.
    """
    user = (user_text or "").strip()
    if system is None and is_personal_question(user):
        system = GROUNDED_SYSTEM_PROMPT
    if grounding and is_personal_question(user):
        # The facts block is ONLY for questions about the user. For a
        # general question it backfires: the model reads "the ONLY
        # facts you know" and refuses things it actually knows
        # (v3.7.0 eval: "What is the capital of France?" -> "I do
        # not know"). General questions get no facts block at all.
        user = (
            "Facts about the user — the ONLY facts you may use to answer "
            "questions about the user. If the answer is not here, say you "
            f"do not know:\n{grounding}\n\n{user}"
        )
    return CHAT_TEMPLATE.format(
        system=system or DEFAULT_SYSTEM_PROMPT,
        user=user,
    )


def find_model(model_dir: str | None = None) -> str | None:
    """Path of a downloaded GGUF model, or None.

    Checks the explicit directory first, then ``~/.peter/models/``.
    The recommended file wins; any other ``*.gguf`` in the folder is
    accepted so the user can drop in a different small instruct model.
    """
    candidates: list[str] = []
    if model_dir:
        candidates.append(model_dir)
    candidates.append(MODEL_BASE)
    for directory in candidates:
        preferred = os.path.join(directory, RECOMMENDED_MODEL["file"])
        if os.path.isfile(preferred):
            return preferred
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            continue
        for name in names:
            if name.lower().endswith(".gguf"):
                return os.path.join(directory, name)
    return None


def backend_available(llama_cls=None) -> bool:
    """True when ``llama_cpp`` can be imported (or a fake was injected)."""
    if llama_cls is not None:
        return True
    try:
        import llama_cpp  # noqa: F401

        return True
    except ImportError:
        return False


def download_instructions() -> str:
    """One-time setup steps (laptop + Termux phone) for the README/reply."""
    return (
        "1. Install the runner:\n"
        "   Laptop:  pip install llama-cpp-python\n"
        "   Phone (Termux):  pkg install cmake clang\n"
        "                    pip install llama-cpp-python\n"
        "   (On the phone there is no prebuilt wheel, so pip compiles\n"
        "   llama.cpp — it takes a while and needs a charger plugged in.)\n"
        "2. Download the model ONCE (~1.0 GB) into ~/.peter/models/:\n"
        "   Laptop:  mkdir -p ~/.peter/models && cd ~/.peter/models\n"
        "            curl -L -o qwen2.5-1.5b-instruct-q4_k_m.gguf "
        f"{RECOMMENDED_MODEL['url']}\n"
        "   Phone (Termux): same commands — the file goes to the same\n"
        "   ~/.peter/models/ folder on the phone.\n"
        "   Low-RAM phone? Use the ~380 MB model instead:\n"
        f"   {SMALL_MODEL['url']}\n"
        "3. Just ask Peter a question he cannot answer another way —\n"
        "   the model loads on first use. The laptop runs it best\n"
        "   (more RAM/CPU); the phone works but answers more slowly."
    )


class LocalLLM:
    """A small on-device instruct model, loaded lazily on first use.

    ``llama_cls`` is an injectable ``llama_cpp.Llama`` replacement —
    tests pass a fake so no real model is ever needed in the suite.
    """

    def __init__(
        self,
        model_path: str | None = None,
        model_dir: str | None = None,
        n_ctx: int = 2048,
        n_threads: int | None = None,
        llama_cls=None,
        verbose: bool = False,
    ):
        self.model_path = model_path or find_model(model_dir)
        self.n_ctx = n_ctx
        self.n_threads = n_threads or (os.cpu_count() or 4)
        self._llama_cls = llama_cls
        self._llm = None
        self._load_error: str | None = None
        self.verbose = verbose
        #: Serialises every call into the shared ``llama_cpp.Llama``
        #: instance (PETER 6.0 Phase 14, workstream 1). A llama.cpp
        #: context is NOT thread-safe: two threads calling
        #: ``llama_decode`` on the same context concurrently corrupt
        #: its KV-cache/batch state and die with SIGSEGV — caught
        #: twice on 9 Dec 2026, both times with two benchmark worker
        #: threads inside ``llama_cpp/_internals.py:329 decode``
        #: (an attempt abandoned by the benchmark's 120 s timeout
        #: keeps generating while the next prompt starts a second
        #: call on the same instance). ``llama-cpp-python`` 0.3.38
        #: holds no lock of its own, so this one is the guard. An
        #: ``RLock`` (not ``Lock``) because :meth:`ask` /
        #: :meth:`ask_stream` call :meth:`load` while holding it.
        #: A waiting caller blocks until the running generation
        #: finishes — it never enters native code concurrently, so
        #: the worst case under load is a slow/timeout answer, never
        #: a segfault. Single-threaded callers are unaffected (an
        #: uncontended lock costs ~100 ns).
        self._lock = threading.RLock()
        if self.model_path is None:
            self._load_error = "no-model"

    @property
    def error(self) -> str | None:
        """Why the LLM is unavailable ("no-model" / "no-backend" / ...)."""
        if self.model_path is None:
            return "no-model"
        if self._load_error:
            return self._load_error
        return None

    def available(self) -> bool:
        """True when a model file exists AND the backend can be imported.

        Does NOT load the model — safe to call at startup and on every
        question. The model itself loads only inside :meth:`ask`.
        """
        if self.model_path is None:
            return False
        if self._llama_cls is not None:
            return True
        return backend_available()

    def load(self) -> bool:
        """Load the model into memory (once). Returns success.

        The creation itself runs under :attr:`_lock`: two threads
        loading at once must not build two ``Llama`` instances and
        race on ``self._llm`` (Phase 14 — same shared-state hazard
        as the concurrent-decode segfault).
        """
        if self._llm is not None:
            return True
        with self._lock:
            if self._llm is not None:
                return True
            if not self.available():
                if self.model_path is None:
                    self._load_error = "no-model"
                elif self._llama_cls is None:
                    self._load_error = "no-backend"
                return False
            try:
                cls = self._llama_cls
                if cls is None:
                    from llama_cpp import Llama

                    cls = Llama
                self._llm = cls(
                    model_path=self.model_path,
                    n_ctx=self.n_ctx,
                    n_threads=self.n_threads,
                    verbose=self.verbose,
                )
            except (OSError, RuntimeError, ValueError, AttributeError, TypeError) as exc:
                self._load_error = f"load-failed: {exc}"
                log.warning("Could not load the on-device model: %s", exc)
                return False
            return True

    def build_prompt(
        self,
        user_text: str,
        system: str | None = None,
        grounding: str | None = None,
        history: list[dict] | None = None,
    ) -> str:
        """Wrap a question in the model's chat template.

        ``grounding`` is retrieved second-brain text (the user's own
        notes) and ``history`` is the last few conversation turns —
        both are prepended to the user message so the model answers
        from the user's notes and in context, instead of from nothing
        (v3.6.0 A3). Either may be empty/None.
        """
        user = (user_text or "").strip()
        personal = is_personal_question(user)
        parts = []
        if grounding:
            if personal:
                # Grounding-first (v3.7.0): for questions about the user
                # the grounding IS the facts — labelled as the only
                # source, not as "notes that may be relevant".
                parts.append(
                    "Facts about the user — the ONLY facts you may use to "
                    "answer questions about the user. If the answer is not "
                    f"here, say you do not know:\n{grounding}"
                )
            else:
                # Second-brain notes may contain pasted web/document
                # text: untrusted content is wrapped, never bare
                # instructions (S5.7). The model answers from the
                # notes only when they are relevant.
                from .injection import wrap_untrusted

                parts.append(
                    "Notes from the user's own files (answer using these when "
                    "they are relevant):\n"
                    + wrap_untrusted("second-brain notes", grounding)
                )
        if history:
            lines = []
            for turn in history[-6:]:
                role = "User" if turn.get("role") == "user" else "Peter"
                lines.append(f"{role}: {turn.get('text', '')}")
            if lines:
                parts.append("Recent conversation:\n" + "\n".join(lines))
        parts.append(user)
        if system is None and personal:
            system = GROUNDED_SYSTEM_PROMPT
        return CHAT_TEMPLATE.format(
            system=system or DEFAULT_SYSTEM_PROMPT,
            user="\n\n".join(parts),
        )

    def ask(
        self,
        prompt: str,
        system: str | None = None,
        max_tokens: int = 256,
        temperature: float = 0.7,
        grounding: str | None = None,
        history: list[dict] | None = None,
        guard_personal: bool = True,
    ) -> str | None:
        """Ask the model one question. Returns the answer or None.

        Returns None (never a fake answer) when the model is missing,
        the backend is missing, loading fails, or the model replies
        with nothing usable.

        ``guard_personal`` runs the v3.7.0 personal-fact guard on the
        answer (default on). :meth:`ask_tool_call` passes False: a
        tool call is structured JSON validated by
        :mod:`peter.function_calling`, never a spoken personal claim
        — and the guard's refusal replacement would corrupt the JSON
        (e.g. "remember my favourite colour is blue" is a personal
        question, but its tool call is not a personal-fact claim).
        """
        if not (prompt or "").strip():
            return None
        if is_gibberish_query(prompt):
            # Gibberish guard (PETER 5.0 Phase 3 task 3.3): never
            # spend a model call on input with no recognisable
            # intent — the small model answers it confidently with
            # words echoed from earlier turns (b30). A clarification
            # is the honest reply, and it keeps the caller from
            # falling through to Gemini for the same nonsense.
            return GIBBERISH_CLARIFICATION
        # The whole call runs under _lock (Phase 14): the shared
        # Llama instance must never be entered by two threads at
        # once — concurrent llama_decode segfaults (see _lock).
        with self._lock:
            if not self.load():
                return None
            llm = self._llm
            if llm is None:
                # Unreachable: load() returning True means _llm is set.
                return None
            try:
                result = llm(
                    self.build_prompt(
                        prompt, system=system, grounding=grounding, history=history
                    ),
                    max_tokens=max_tokens,
                    temperature=temperature,
                    stop=STOP_TOKENS,
                    echo=False,
                )
                choices = (result or {}).get("choices") or []
                text = (choices[0].get("text") or "").strip() if choices else ""
            except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
                log.exception("On-device LLM failed.")
                return None
        if not text:
            return None
        # Drop a prompt echo if the backend returned one anyway.
        if text.startswith("<|im_start|>"):
            text = text.split("<|im_start|>", 1)[-1].strip()
        if not text:
            return None
        # Hard personal-fact guard (v3.7.0): for a question about
        # the user, any specific claim the grounding does not support is
        # replaced with an honest "I don't know" — the model is never
        # trusted on personal facts, whatever it generated. Skipped
        # for tool calls (guard_personal=False): see the docstring.
        if guard_personal:
            text, _blocked = guard_answer(prompt, text, grounding or "")
        return text or None

    def ask_tool_call(
        self,
        prompt: str,
        grounding: str | None = None,
        history: list[dict] | None = None,
    ) -> tuple[str, dict] | None:
        """Ask the model for ONE tool call (v3.7.0 single-tool, v3.8.0 multi-tool).

        Two paths, by intent (see :mod:`peter.function_calling`):
        - The thirty-four multi-tool tools (``MULTI_TOOL_TOOLS``): the
          model is asked with the shipped 34-tool grouped prompt
          (:func:`build_multi_tool_prompt`, config D34 — 27/27
          value-exact on the real Qwen2.5-1.5B at temp 0.0 on the
          probed prompts, measured 2 Dec 2026; the probe was
          incomplete, see ``evals/reports/tools-2026-12-02.json``)
          and chooses among the thirty-four itself; keyword
          routing does NOT pre-select one. The answer is validated
          with ``allowed=MULTI_TOOL_TOOLS``.
        - ``remember`` / ``add_reminder``: single-tool-only
          (keyword-routed, as in v3.7.0) — their free-text args are
          what the model gets wrong in multi-tool prompts, so they
          are never listed there.

        The model is asked at temperature 0.0 (deterministic). The
        reply is parsed and validated by
        :mod:`peter.function_calling`; returns ``(action,
        cleaned_args)`` or None when the model did not produce a
        valid tool call. The caller must still confirm
        consequential calls with the user before executing — a valid
        call is not yet an authorised one.
        """
        from .function_calling import (
            MULTI_TOOL_TOOLS,
            TOOL_PROMPTS,
            build_multi_tool_prompt,
            parse_tool_call,
            tool_for_intent,
            validate_tool_call,
        )

        if not (prompt or "").strip():
            return None
        action_hint = tool_for_intent(prompt)
        if action_hint is None:
            return None
        if action_hint in MULTI_TOOL_TOOLS:
            # Multi-tool path (v3.8.0 6-tool, P4.1 P3 14-tool): the
            # model chooses among the tools; the keyword hint only
            # decided that this request is a multi-tool request, not
            # which tool it is.
            text = self.ask(
                prompt,
                system=build_multi_tool_prompt(),
                max_tokens=120,
                temperature=0.0,
                grounding=grounding,
                history=history,
                # Tool-call JSON is validated by function_calling, not
                # by the personal-fact guard (which would replace the
                # JSON with a refusal for personal wordings like
                # "remember my favourite colour").
                guard_personal=False,
            )
            if not text:
                return None
            parsed = parse_tool_call(text)
            action, cleaned, _error = validate_tool_call(
                parsed, allowed=MULTI_TOOL_TOOLS
            )
            if action is None or cleaned is None:
                return None
            return action, cleaned
        # Single-tool path (v3.7.0, unchanged): remember / add_reminder.
        text = self.ask(
            prompt,
            system=TOOL_PROMPTS[action_hint],
            max_tokens=120,
            temperature=0.0,
            grounding=grounding,
            history=history,
            # Tool-call JSON is validated by function_calling, not
            # by the personal-fact guard (which would replace the
            # JSON with a refusal for personal wordings like
            # "remember my favourite colour").
            guard_personal=False,
        )
        if not text:
            return None
        parsed = parse_tool_call(text)
        action, cleaned, _error = validate_tool_call(parsed)
        if action is None or cleaned is None:
            return None
        if action != action_hint:
            # The model was offered exactly one tool; a different
            # action is a routing error, not a tool call. Never act
            # on it — the caller falls back to the chat answer.
            return None
        return action, cleaned

    def ask_stream(
        self,
        prompt: str,
        system: str | None = None,
        max_tokens: int = 150,
        temperature: float = 0.7,
        grounding: str | None = None,
        history: list[dict] | None = None,
    ):
        """Yield the answer as text deltas, as the model generates it.

        Voice answers are capped at ~150 tokens by default (v3.6.0
        A5): shorter answers are faster *and* better voice UX. The
        caller speaks the first complete sentence while generation
        continues. Yields nothing when the model/backend is missing
        or streaming is unsupported — the caller then falls back to
        :meth:`ask` (whole answer, then speak).

        WARNING (v3.7.0): this path is NOT guarded by the
        personal-fact check — a sentence already spoken cannot be
        un-spoken. Callers must use :meth:`ask` (guarded) for any
        question about the user; see ``Assistant._ask_llm``.
        """
        if not (prompt or "").strip():
            return
        if is_gibberish_query(prompt):
            # Same gibberish guard as :meth:`ask` (see there): the
            # streaming path is the one the assistant actually uses,
            # so the guard must live here too, not only in ask().
            yield GIBBERISH_CLARIFICATION
            return
        # Held for the WHOLE stream (Phase 14): generation happens
        # lazily as chunks are consumed, so releasing after the
        # ``llm(...)`` call would let a second thread enter
        # llama_decode while this one is still generating — the
        # exact concurrent-decode segfault (see _lock). The
        # try/finally also releases it if the caller abandons the
        # generator mid-stream (GeneratorExit at the yield) or the
        # generator is garbage-collected.
        self._lock.acquire()
        try:
            if not self.load():
                return
            llm = self._llm
            if llm is None:
                # Unreachable: load() returning True means _llm is set.
                return
            try:
                stream = llm(
                    self.build_prompt(
                        prompt, system=system, grounding=grounding, history=history
                    ),
                    max_tokens=max_tokens,
                    temperature=temperature,
                    stop=STOP_TOKENS,
                    echo=False,
                    stream=True,
                )
            except (RuntimeError, OSError, ValueError, AttributeError, TypeError):
                log.exception("On-device LLM streaming failed.")
                return
            try:
                for chunk in stream:
                    choices = (chunk or {}).get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("text") or choices[0].get("delta") or {}
                    if isinstance(delta, dict):
                        text = delta.get("content") or ""
                    else:
                        text = delta
                    if text:
                        yield text
            except (AttributeError, TypeError, KeyError, IndexError, ValueError, RuntimeError):
                log.exception("On-device LLM streaming failed.")
        finally:
            self._lock.release()

    def stream_sentences(
        self,
        prompt: str,
        system: str | None = None,
        max_tokens: int = 150,
        temperature: float = 0.7,
        grounding: str | None = None,
        history: list[dict] | None = None,
    ):
        """Yield complete sentences as soon as the model finishes them.

        The last (possibly partial) sentence is yielded at the end.
        The caller speaks each yielded sentence straight away, so the
        user hears the first sentence while the model is still
        generating the rest (v3.6.0 A5).
        """
        import re

        buffer = ""
        for delta in self.ask_stream(
            prompt,
            system=system,
            max_tokens=max_tokens,
            temperature=temperature,
            grounding=grounding,
            history=history,
        ):
            buffer += delta
            while True:
                match = re.search(r"[.!?](\s|$)", buffer)
                if not match:
                    break
                end = match.start() + 1
                sentence = buffer[:end].strip()
                buffer = buffer[match.end() :].lstrip()
                if sentence:
                    yield sentence
        tail = buffer.strip()
        if tail:
            yield tail

    def status(self) -> dict:
        """Plain facts about the LLM for status replies / debugging."""
        return {
            "available": self.available(),
            "model": self.model_path,
            "model_name": (
                os.path.basename(self.model_path) if self.model_path else None
            ),
            "backend": (
                "llama-cpp-python"
                if backend_available(self._llama_cls)
                else "missing"
            ),
            "loaded": self._llm is not None,
            "error": self.error,
        }
