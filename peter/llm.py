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

log = logging.getLogger(__name__)

# Where the one-time model download lives (home folder, never the repo).
MODEL_BASE = os.path.join(os.path.expanduser("~"), ".peter", "models")

#: Recommended model: Qwen2.5-1.5B-Instruct, Q4_K_M quantisation.
#: ~1.0 GB — the biggest model that still runs comfortably on a laptop
#: and on a modern phone (needs ~2 GB free RAM while answering).
RECOMMENDED_MODEL = {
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

#: Chat template for Qwen2.5-Instruct models (ChatML). The model was
#: trained on this format; a plain prompt gets rambling completions.
CHAT_TEMPLATE = (
    "<|im_start|>system\n{system}<|im_end|>\n"
    "<|im_start|>user\n{user}<|im_end|>\n"
    "<|im_start|>assistant\n"
)
STOP_TOKENS = ["<|im_end|>", "<|endoftext|>"]

DEFAULT_SYSTEM_PROMPT = (
    "You are Peter, a helpful personal voice assistant for Alex, a BCA "
    "student in India. Answer briefly, in 2-3 short sentences. Reply in "
    "the same language as the question (Roman Hindi or English). Never "
    "invent facts about Alex or his life."
)


def build_prompt_for_bench(
    user_text: str, system: str | None = None
) -> str:
    """ChatML prompt for a question (module-level, for bench scripts)."""
    return CHAT_TEMPLATE.format(
        system=system or DEFAULT_SYSTEM_PROMPT,
        user=(user_text or "").strip(),
    )


def find_model(model_dir: str | None = None) -> str | None:
    """Path of a downloaded GGUF model, or None.

    Checks the explicit directory first, then ``~/.peter/models/``.
    The recommended file wins; any other ``*.gguf`` in the folder is
    accepted so Alex can drop in a different small instruct model.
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
        """Load the model into memory (once). Returns success."""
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
        except Exception as exc:  # noqa: BLE001 - bad file, OOM, ...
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
        from Alex's notes and in context, instead of from nothing
        (v3.6.0 A3). Either may be empty/None.
        """
        user = (user_text or "").strip()
        parts = []
        if grounding:
            parts.append(
                "Notes from Alex's own files (answer using these when "
                f"they are relevant):\n{grounding}"
            )
        if history:
            lines = []
            for turn in history[-6:]:
                role = "Alex" if turn.get("role") == "user" else "Peter"
                lines.append(f"{role}: {turn.get('text', '')}")
            if lines:
                parts.append("Recent conversation:\n" + "\n".join(lines))
        parts.append(user)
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
    ) -> str | None:
        """Ask the model one question. Returns the answer or None.

        Returns None (never a fake answer) when the model is missing,
        the backend is missing, loading fails, or the model replies
        with nothing usable.
        """
        if not (prompt or "").strip():
            return None
        if not self.load():
            return None
        try:
            result = self._llm(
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
        except Exception:
            log.exception("On-device LLM failed.")
            return None
        if not text:
            return None
        # Drop a prompt echo if the backend returned one anyway.
        if text.startswith("<|im_start|>"):
            text = text.split("<|im_start|>", 1)[-1].strip()
        return text or None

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
        """
        if not (prompt or "").strip():
            return
        if not self.load():
            return
        try:
            stream = self._llm(
                self.build_prompt(
                    prompt, system=system, grounding=grounding, history=history
                ),
                max_tokens=max_tokens,
                temperature=temperature,
                stop=STOP_TOKENS,
                echo=False,
                stream=True,
            )
        except Exception:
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
        except Exception:
            log.exception("On-device LLM streaming failed.")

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
