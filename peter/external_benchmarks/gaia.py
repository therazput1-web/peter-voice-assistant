"""GAIA adapter (PETER 5.0 Section 11, item 11.1).

Maps Peter onto the official GAIA protocol (Mialon et al., arXiv
2311.12983) as far as this VM allows. GAIA is 466 real-world
questions with one short, unambiguous answer each, in three
difficulty levels (Level 1: no tool or one tool, at most ~5 steps;
Level 2: ~5-10 steps, several tools; Level 3: arbitrarily long).
Scoring is quasi-exact match on the final answer only — the
reasoning trace is not graded. Humans score 92% overall; GPT-4
with plugins scored 15% (paper, 2023).

What this module does (pure, stdlib-only at import time):

* :func:`normalize_answer` / :func:`score_answer` — the
  quasi-exact-match scorer, implemented from the paper's
  description (case/punctuation/whitespace-insensitive, thousands
  separators and trailing-zero numbers normalised, list answers
  compared as multisets). The official scorer has no single public
  reference implementation, so the normalisation steps are listed
  in :func:`normalize_answer`'s docstring and any deviation is a
  documented interpretation, not the official code.
* :func:`extract_final_answer` — pulls the ``FINAL ANSWER: ...``
  line out of Peter's reply (falling back to the last non-empty
  line when Peter does not follow the marker instruction).
* :func:`select_subset` — deterministic subset selection: Level 1
  validation questions, fixed seed, fixed N. The reported score
  is ALWAYS a subset score, never the full GAIA score.
* :func:`classify_question` — what a question needs (attached
  file? which type?) so the report can say honestly which
  questions Peter could not even attempt as specified.
* :func:`load_validation_rows` — downloads the public validation
  split from Hugging Face (``huggingface_hub`` + ``pyarrow``,
  both imported lazily so the pure helpers stay unit-testable
  without them).

It does NOT run GAIA. A real run is ``evals/benchmarks/run_gaia.py``.

Dataset access (checked 2026-12-02): ``gaia-benchmark/GAIA`` is
gated on Hugging Face — the validation parquet returns HTTP 401
without an account that has accepted the gating terms, and this
VM has no Hugging Face token (``HF_TOKEN`` unset, no token file
in ``~/.cache/huggingface``). Until a token is supplied the
dataset cannot be downloaded here, so no GAIA score exists; the
loader raises :class:`GaiaDownloadError` with the exact status
and the unblock steps instead of inventing data. See
``docs/external-benchmarks/gaia-setup.md``.

Reshare rule (from the dataset's gating terms): do NOT commit a
completed GAIA report — which contains validation questions and
answers — to the public repo, and do not reshare the validation
set in crawlable form. The runner records this in every report.
"""

from __future__ import annotations

import hashlib
import random
import re
import unicodedata

#: Hugging Face dataset (public page, gated download).
GAIA_REPO = "gaia-benchmark/GAIA"
GAIA_DATASET_URL = "https://huggingface.co/datasets/gaia-benchmark/GAIA"
GAIA_PAPER = "https://arxiv.org/abs/2311.12983"
GAIA_PAPER_ID = "2311.12983"

#: Config / file for the public validation split, Level 1.
GAIA_CONFIG = "2023_level1"
GAIA_VALIDATION_FILE = "2023/validation/metadata.level1.parquet"
GAIA_VALIDATION_DIR = "2023/validation"

#: Dataset revision (commit sha) recorded from the Hugging Face API
#: on 2026-12-02. Pinning it makes a future run reproducible — and
#: makes a silent dataset change detectable.
GAIA_REVISION = "682dd723ee1e1697e00360edccf2366dc8418dd9"

#: Paper-reported totals (Mialon et al. 2023): 466 questions total,
#: 166 in the public validation split (the rest is the hidden test
#: set behind the leaderboard). Level counts are for the full set.
GAIA_TOTAL_QUESTIONS = 466
GAIA_VALIDATION_QUESTIONS = 166

#: This adapter's version — recorded in every report.
ADAPTER_VERSION = "1.0.0"

#: The documented subset: Level 1 validation questions, first 20
#: of a seeded shuffle. The seed and N are part of the subset
#: definition; changing any of them defines a different subset.
SUBSET_LEVEL = 1
SUBSET_N = 20
SUBSET_SEED = 20261202
SUBSET_SPLIT = "validation"

#: Columns the loader requires in the validation parquet.
REQUIRED_COLUMNS = ("task_id", "Question", "Level", "Final answer")

#: File extensions GAIA attaches, mapped to a coarse type for the
#: report's "what Peter could not do" breakdown.
FILE_TYPES = {
    ".pdf": "pdf",
    ".xlsx": "spreadsheet",
    ".xls": "spreadsheet",
    ".csv": "spreadsheet",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".mp3": "audio",
    ".m4a": "audio",
    ".mov": "video",
    ".txt": "text",
    ".py": "code",
    ".zip": "archive",
    ".docx": "document",
    ".pptx": "document",
    ".json": "data",
    ".jsonld": "data",
    ".xml": "data",
    ".pdb": "data",
}

#: Marker the GAIA prompt asks Peter to end with, so the final
#: answer can be extracted mechanically.
FINAL_ANSWER_MARKER = "FINAL ANSWER:"

#: Lines starting with one of these are Peter's path prefixes, not
#: answers; the extraction fallback strips them.
_REPLY_PREFIXES = ("From the web:", "From on-device AI:")

_FINAL_ANSWER_RE = re.compile(
    r"final\s+answer\s*[:\-]\s*(?P<answer>.+)", re.IGNORECASE)
_THOUSANDS_RE = re.compile(r"(?<=\d),(?=\d)")
_NON_ANSWER_CHARS_RE = re.compile(r"[^a-z0-9\s.%\-]")
_DECIMAL_POINT_RE = re.compile(r"(?<!\d)\.|\.(?!\d)")


class GaiaError(ValueError):
    """Bad GAIA data or configuration (not a download failure)."""


class GaiaDownloadError(GaiaError):
    """The dataset (or an attachment) could not be downloaded.

    ``status`` is the HTTP status when one was observed (401 means
    the gated dataset needs an accepted-terms Hugging Face token).
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def dataset_identity() -> dict:
    """The pinned dataset identity, for reports and setup docs."""
    return {
        "repo": GAIA_REPO,
        "url": GAIA_DATASET_URL,
        "paper": GAIA_PAPER,
        "config": GAIA_CONFIG,
        "revision": GAIA_REVISION,
        "validation_file": GAIA_VALIDATION_FILE,
        "total_questions": GAIA_TOTAL_QUESTIONS,
        "validation_questions": GAIA_VALIDATION_QUESTIONS,
    }


def normalize_answer(text: str) -> str:
    """Normalise one answer for quasi-exact comparison.

    Steps, in order:

    1. Unicode NFKC (curly quotes, full-width digits, etc.).
    2. Lower-case, strip surrounding whitespace.
    3. Remove thousands separators (``1,000`` -> ``1000``).
    4. Drop a leading article (``a`` / ``an`` / ``the``).
    5. Drop every character except letters, digits, spaces, ``%``,
       ``-`` and a decimal point between digits (so ``$5`` -> ``5``,
       ``90 people`` stays ``90 people``, ``4.6`` stays ``4.6``).
    6. Collapse runs of whitespace to one space.

    This is an implementation of the paper's "quasi-exact match
    with type-specific normalisation", not the official scorer
    (no single public reference implementation exists); the steps
    are listed here so a reader can see exactly what was compared.
    """
    value = unicodedata.normalize("NFKC", str(text)).strip().lower()
    value = _THOUSANDS_RE.sub("", value)
    for article in ("the ", "an ", "a "):
        if value.startswith(article):
            value = value[len(article):]
            break
    value = _NON_ANSWER_CHARS_RE.sub(" ", value)
    value = _DECIMAL_POINT_RE.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip()


def _as_number(value: str) -> float | None:
    """Parse a normalised string as a number, or None."""
    cleaned = value.rstrip("%").strip()
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _list_parts(text: str) -> list[str] | None:
    """Split a raw answer on commas/semicolons, or None if not a list.

    Returns None when the answer has fewer than two parts, so a
    plain answer containing one comma (e.g. a date) is not treated
    as a list.
    """
    parts = [p.strip() for p in re.split(r"[,;]", text) if p.strip()]
    return parts if len(parts) >= 2 else None


def score_answer(predicted: str, expected: str) -> bool:
    """Quasi-exact match between a predicted and an expected answer.

    True when the normalised strings are equal, when both parse as
    the same number (``4.60`` == ``4.6``), or — for list answers —
    when both split into the same multiset of normalised parts
    (order-insensitive; the official scorer's list handling is not
    published, so this is a documented interpretation).
    """
    predicted_norm = normalize_answer(predicted)
    expected_norm = normalize_answer(expected)
    if predicted_norm == expected_norm:
        return True
    predicted_num = _as_number(predicted_norm)
    expected_num = _as_number(expected_norm)
    if predicted_num is not None and expected_num is not None:
        return predicted_num == expected_num
    predicted_parts = _list_parts(predicted)
    expected_parts = _list_parts(expected)
    if predicted_parts is not None and expected_parts is not None:
        return sorted(map(normalize_answer, predicted_parts)) == sorted(
            map(normalize_answer, expected_parts)
        )
    return False


def extract_final_answer(reply: str) -> str:
    """Extract Peter's final answer from a reply.

    Takes the text after the LAST ``FINAL ANSWER:`` marker (the
    instruction in :func:`build_gaia_prompt` asks Peter to end
    with exactly that line). When Peter does not use the marker —
    tool replies generally do not — falls back to the last
    non-empty line with Peter's path prefix stripped. Returns
    ``""`` for an empty reply. The fallback is deliberately dumb:
    a reply that never states a short answer scores as whatever
    its last line says, which is usually a miss, not a pass.
    """
    text = (reply or "").strip()
    if not text:
        return ""
    matches = list(_FINAL_ANSWER_RE.finditer(text))
    if matches:
        # The marker's match is one line: take it to end-of-line.
        start = matches[-1].start("answer")
        end = text.find("\n", start)
        answer = text[start:] if end == -1 else text[start:end]
        return answer.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    last = lines[-1]
    for prefix in _REPLY_PREFIXES:
        if last.startswith(prefix):
            last = last[len(prefix):].strip()
            break
    return last


def file_type_of(file_name: str | None) -> str:
    """Coarse type of a GAIA attachment (``"none"`` when there is none)."""
    if not file_name:
        return "none"
    suffix = "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    return FILE_TYPES.get(suffix, "other")


def classify_question(row: dict) -> dict:
    """What a GAIA question needs, from its metadata row.

    ``needs_file`` is True when the row names an attachment: Peter
    cannot answer that question as specified without the file, and
    the runner must record whether the file was actually available
    (it is gated like the rest of the dataset). ``file_type`` is
    the coarse attachment kind for the report breakdown.
    """
    file_name = (row.get("file_name") or "").strip() or None
    return {
        "task_id": str(row.get("task_id", "")),
        "level": int(row.get("Level", 0)),
        "needs_file": file_name is not None,
        "file_name": file_name,
        "file_type": file_type_of(file_name),
    }


def select_subset(rows: list[dict], level: int = SUBSET_LEVEL,
                  n: int = SUBSET_N, seed: int = SUBSET_SEED) -> list[dict]:
    """Deterministic subset: ``level`` questions, ``n`` of them, seeded.

    The pool is sorted by ``task_id`` first so the selection does
    not depend on parquet row order, then shuffled with
    ``random.Random(seed)`` and capped at ``n``. Same rows + same
    seed always give the same task IDs in the same order; a
    different seed or N defines a different subset (record it).
    """
    pool = [row for row in rows if int(row.get("Level", 0)) == level]
    pool.sort(key=lambda row: str(row.get("task_id", "")))
    chosen = random.Random(seed).sample(pool, min(n, len(pool)))
    return chosen


def build_gaia_prompt(question: str, file_note: str | None = None) -> str:
    """Wrap a GAIA question with the answer-format instruction.

    Peter is asked to research the question (web search, files,
    reasoning — whatever he has) and to end with exactly one line
    ``FINAL ANSWER: <short answer>`` and nothing after it, so the
    answer can be extracted mechanically. ``file_note`` states the
    attachment situation (e.g. unavailable because the dataset is
    gated); it is included rather than hidden so Peter does not
    hallucinate file contents he never saw.
    """
    prompt = (
        "Answer this question by researching it. Use web search and "
        "any tools you have, and reason step by step. Give the final "
        "answer as one short value (a name, a number, or a short list) "
        "on its own last line in exactly this format:\n"
        f"{FINAL_ANSWER_MARKER} <answer>\n"
        "Do not write anything after the final answer line.\n\n"
        f"Question: {question}"
    )
    if file_note:
        prompt += f"\n\nNote: {file_note}"
    return prompt


def _download(repo_file: str, *, token: str | None,
              cache_dir: str | None, revision: str = GAIA_REVISION,
              downloader=None) -> str:
    """Download one dataset file; wrap failures in GaiaDownloadError."""
    if downloader is not None:
        try:
            return str(downloader(repo_file, token=token))
        except Exception as exc:  # noqa: BLE001 — re-wrapped below
            raise GaiaDownloadError(
                f"could not download {GAIA_REPO}/{repo_file}: {exc}. "
                "If this is HTTP 401, the dataset is gated: accept the "
                "terms at " + GAIA_DATASET_URL + " with a Hugging Face "
                "account and set HF_TOKEN (see "
                "docs/external-benchmarks/gaia-setup.md).",
                status=_http_status(exc),
            ) from exc
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise GaiaDownloadError(
            "huggingface_hub is not installed; the GAIA loader needs it "
            "(install it into an isolated venv, never into the shared "
            "test venv — see docs/external-benchmarks/gaia-setup.md)."
        ) from exc
    try:
        return str(hf_hub_download(
            repo_id=GAIA_REPO, filename=repo_file, repo_type="dataset",
            revision=revision, token=token, cache_dir=cache_dir,
        ))
    except Exception as exc:  # noqa: BLE001 — re-wrapped below
        raise GaiaDownloadError(
            f"could not download {GAIA_REPO}/{repo_file}: {exc}. "
            "If this is HTTP 401, the dataset is gated: accept the "
            "terms at " + GAIA_DATASET_URL + " with a Hugging Face "
            "account and set HF_TOKEN (see "
            "docs/external-benchmarks/gaia-setup.md).",
            status=_http_status(exc),
        ) from exc


def _http_status(exc: Exception) -> int | None:
    """Best-effort HTTP status from an exception (None when unknown)."""
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if isinstance(status, int):
        return status
    text = str(exc)
    match = re.search(r"\b(401|403|404|429|500|502|503)\b", text)
    return int(match.group(1)) if match else None


def _read_parquet(path: str, parquet_reader=None) -> list[dict]:
    """Read a parquet file into row dicts (pyarrow, lazily imported)."""
    if parquet_reader is not None:
        rows = parquet_reader(path)
        return [dict(row) for row in rows]
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise GaiaDownloadError(
            "pyarrow is not installed; the GAIA loader needs it to read "
            "the validation parquet (install it into an isolated venv, "
            "never into the shared test venv — see "
            "docs/external-benchmarks/gaia-setup.md)."
        ) from exc
    return [dict(row) for row in pq.read_table(path).to_pylist()]


def validation_file_info(*, token: str | None = None,
                         cache_dir: str | None = None,
                         downloader=None) -> dict:
    """Local path + SHA-256 of the downloaded validation parquet.

    Downloads (cached after the first call) so a completed report
    can record the exact file hash. Raises
    :class:`GaiaDownloadError` like :func:`load_validation_rows`.
    ``downloader`` is an injectable callable for tests.
    """
    path = _download(GAIA_VALIDATION_FILE, token=token,
                     cache_dir=cache_dir, downloader=downloader)
    return {"path": path, "sha256": sha256_file(path)}


def load_validation_rows(*, token: str | None = None,
                         cache_dir: str | None = None,
                         revision: str = GAIA_REVISION,
                         downloader=None,
                         parquet_reader=None) -> list[dict]:
    """Download the Level 1 validation parquet and return its rows.

    Each row keeps the dataset's own keys (``task_id``,
    ``Question``, ``Level``, ``Final answer``, ``file_name``, ...).
    Raises :class:`GaiaDownloadError` (gated / network / missing
    dependency) or :class:`GaiaError` (unexpected columns).
    ``downloader`` / ``parquet_reader`` are injectable callables
    for tests — production callers leave them as None.
    """
    path = _download(GAIA_VALIDATION_FILE, token=token,
                     cache_dir=cache_dir, revision=revision,
                     downloader=downloader)
    rows = _read_parquet(path, parquet_reader=parquet_reader)
    if rows:
        missing = [c for c in REQUIRED_COLUMNS if c not in rows[0]]
        if missing:
            raise GaiaError(
                f"validation parquet {GAIA_VALIDATION_FILE} is missing "
                f"columns: {', '.join(missing)} (found: "
                f"{', '.join(sorted(rows[0]))}). The dataset schema "
                "may have changed — update the adapter, do not guess."
            )
    return rows


def attachment_local_path(file_name: str, *, token: str | None = None,
                         cache_dir: str | None = None,
                         downloader=None) -> str:
    """Download one validation attachment; returns its local path.

    Attachments live under ``2023/validation/<file_name>`` in the
    dataset repo and are gated exactly like the parquet.
    """
    return _download(f"{GAIA_VALIDATION_DIR}/{file_name}", token=token,
                     cache_dir=cache_dir, downloader=downloader)


def sha256_file(path: str) -> str:
    """SHA-256 hex digest of a file (for the report's file hashes)."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def summarize_results(results: list[dict]) -> dict:
    """Roll-up for a list of per-question result dicts.

    ``score`` is the subset accuracy (passed / attempted) or None
    when nothing was attempted. It is a SUBSET score by
    construction — the caller must label it as such.
    """
    attempted = len(results)
    passed = sum(1 for r in results if r.get("passed"))
    by_level: dict[str, dict] = {}
    for result in results:
        bucket = by_level.setdefault(str(result.get("level", "?")),
                                     {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(bool(result.get("passed")))
    return {
        "attempted": attempted,
        "passed": passed,
        "score": round(passed / attempted, 4) if attempted else None,
        "by_level": by_level,
        "attachments_unavailable": sum(
            1 for r in results if r.get("attachment_unavailable")),
    }
