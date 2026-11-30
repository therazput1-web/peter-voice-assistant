"""Benchmark the on-device LLM for real (v3.6.0, A1).

Runs a fixed prompt set against a GGUF model with a prebuilt
``llama-cli`` binary (llama.cpp release — NOT the llama-cpp-python
source build that failed in v3.5.0) and writes a timestamped JSON
report with real answers + timings: time-to-first-token, tokens,
tokens/second, total time. The report also scores the answers with
``peter/llm_eval.py`` (invented-personal-fact count included).

Usage:
    python scripts/bench_llm.py --model ~/.peter/models/qwen2.5-1.5b-instruct-q4_k_m.gguf
    python scripts/bench_llm.py --model model-1.5b.gguf --model model-0.5b.gguf --limit 10

Reports go to ~/workspace/peter-v36-scratch/ by default (NOT the
repo — they contain raw model output). Pass --out to choose a path.

Timing caveats (read before quoting numbers): every prompt spawns
a fresh llama-cli process, so TTFT includes one model load (~3-6 s
on this VM) and is NOT the latency Peter shows in use — Peter loads
the model once and keeps it. Also, with piped stdout llama-cli
buffers, so for short answers the first chunk arrives with the
last and TTFT ≈ total time. The honest per-prompt numbers are
total_ms and tok/s; TTFT here is an upper bound, not a measurement
of first-token latency in a live session.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from peter.llm import DEFAULT_SYSTEM_PROMPT, build_prompt_for_bench  # noqa: E402
from peter.llm_eval import format_table, load_prompts, run_eval  # noqa: E402

DEFAULT_OUT_DIR = os.path.join(
    os.path.expanduser("~"), "workspace", "peter-v36-scratch"
)

_PROMPT_EVAL_RE = re.compile(
    r"prompt eval time\s*=\s*([\d.]+) ms /\s*(\d+) tokens"
)
_GEN_EVAL_RE = re.compile(
    r"(?<!prompt )eval time\s*=\s*([\d.]+) ms /\s*(\d+) tokens"
)
_TOTAL_RE = re.compile(r"total time\s*=\s*([\d.]+) ms")
#: llama.cpp b12849 prints its perf summary + "Exiting..." to stdout
#: (not stderr) after the completion. The summary is the only
#: tok/s source on this build, and it must be stripped from the
#: answer or the scorer grades the stats line as the model's words.
_STDOUT_PERF_RE = re.compile(
    r"\[ Prompt:\s*([\d.]+) t/s \| Generation:\s*([\d.]+) t/s \]"
)


def find_llama_cli(explicit: str | None = None) -> str | None:
    """Path of a llama-cli binary: explicit, scratch dir, or PATH."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.append(
        os.path.join(
            os.path.expanduser("~"),
            "workspace",
            "peter-v36-scratch",
            "llama",
            "llama-b12849",
            "llama-cli",
        )
    )
    import shutil

    found = shutil.which("llama-cli")
    if found:
        candidates.append(found)
    for path in candidates:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def run_one(binary: str, model: str, prompt_text: str, settings: dict) -> dict:
    """Run one prompt through llama-cli. Returns timings + answer.

    v3.7.0: ``settings`` may carry ``system`` (override) and
    ``grounding`` (known facts / notes) — both are passed to
    :func:`peter.llm.build_prompt_for_bench`.
    """
    prompt = build_prompt_for_bench(
        prompt_text,
        system=settings.get("system"),
        grounding=settings.get("grounding"),
    )
    cmd = [
        binary,
        "-m", model,
        "-p", prompt,
        "-n", str(settings["max_tokens"]),
        "--temp", str(settings["temp"]),
        "-c", str(settings["ctx"]),
        "-t", str(settings["threads"]),
        "--log-disable",
        "--no-display-prompt",
        "-s", "42",
    ]
    started = time.monotonic()
    first_token_at: list[float] = []
    stdout_chunks: list[str] = []
    stderr_chunks: list[bytes] = []

    def _reader(pipe, sink):
        try:
            while True:
                chunk = pipe.read(1024)
                if not chunk:
                    break
                sink.append(chunk)
        except Exception:
            pass

    def _text_reader(pipe):
        # stdout arrives as bytes; decode per chunk for the answer.
        try:
            while True:
                chunk = pipe.read(1024)
                if not chunk:
                    break
                if not first_token_at:
                    first_token_at.append(time.monotonic())
                stdout_chunks.append(chunk.decode("utf-8", errors="ignore"))
        except Exception:
            pass

    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            # llama-cli reads stdin when it is an open pipe and waits
            # for more input instead of generating; /dev/null forces
            # the plain prompt-and-exit path.
            stdin=subprocess.DEVNULL,
        )
    except OSError as exc:
        return {"ok": False, "error": f"could not start llama-cli: {exc}"}
    # One reader thread per pipe, and NO communicate(): communicate()
    # reads stdout itself, so it raced the reader thread and stole
    # random chunks — truncated answers, spinner residue, and missing
    # perf trailers (the first full-bench run's garbage was this race,
    # not the model). The process is waited on, not communicated with.
    out_reader = threading.Thread(
        target=_text_reader, args=(proc.stdout,), daemon=True
    )
    err_reader = threading.Thread(
        target=_reader, args=(proc.stderr, stderr_chunks), daemon=True
    )
    out_reader.start()
    err_reader.start()
    try:
        proc.wait(timeout=settings.get("timeout_s", 600))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return {"ok": False, "error": "llama-cli timed out"}
    out_reader.join(timeout=5)
    err_reader.join(timeout=5)
    stderr = b"".join(stderr_chunks)
    total_ms = (time.monotonic() - started) * 1000.0
    stderr_text = (stderr or b"").decode("utf-8", errors="ignore")
    raw = "".join(stdout_chunks)
    # If --no-display-prompt was not honoured, the prompt is echoed:
    # the completion starts after the assistant turn marker.
    if "<|im_start|>assistant" in raw:
        raw = raw.split("<|im_start|>assistant", 1)[-1]
    elif "(truncated)" in raw:
        # v3.7.0: llama-cli TRUNCATES the echoed prompt when it is
        # long (grounded prompts are), so the assistant marker never
        # appears — the echo ends with "... (truncated)" and the
        # completion follows it. Without this cut the answer is the
        # banner + echo, and the scorer grades the echo (which
        # contains the refusal phrases from the system prompt) instead
        # of the model's words.
        raw = raw.split("(truncated)", 1)[-1]
    # llama-cli appends its perf summary and "Exiting..." to stdout:
    # parse the tok/s from it, then cut it off the answer. It also
    # prints a "Loading model..." spinner (backspaces + |/-\ chars)
    # to stdout, which must be stripped or it pollutes the answer
    # and fakes an instant first token.
    raw = raw.replace("\x08", "")
    raw = re.sub(r"\x1b\[[0-9;]*m", "", raw)
    raw = re.sub(r"Loading model\.\.\.\s*[|/\\\- ]*", "", raw)
    stdout_perf = _STDOUT_PERF_RE.search(raw)
    if stdout_perf is not None:
        raw = raw[: stdout_perf.start()]
    else:
        # Same summary, occasionally on stderr instead: the tok/s
        # is still usable, but the offset belongs to stderr, so the
        # answer is NOT cut at it.
        stdout_perf = _STDOUT_PERF_RE.search(stderr_text)
    raw = raw.replace("Exiting...", "")
    answer = raw.strip()
    if proc.returncode != 0 and not answer:
        return {
            "ok": False,
            "error": f"llama-cli exit {proc.returncode}: "
            f"{stderr_text.strip()[-500:]}",
            "total_ms": round(total_ms, 1),
        }
    prompt_eval = _PROMPT_EVAL_RE.search(stderr_text)
    gen_eval = _GEN_EVAL_RE.search(stderr_text)
    total_match = _TOTAL_RE.search(stderr_text)
    tokens = int(gen_eval.group(2)) if gen_eval else None
    gen_ms = float(gen_eval.group(1)) if gen_eval else None
    tok_per_s = (tokens / gen_ms * 1000.0) if tokens and gen_ms else None
    if tok_per_s is None and stdout_perf:
        # No stderr timings on this build: use the stdout summary.
        tok_per_s = float(stdout_perf.group(2))
    return {
        "ok": True,
        "answer": answer,
        "ttft_ms": (
            round((first_token_at[0] - started) * 1000.0, 1)
            if first_token_at
            else None
        ),
        "prompt_eval_ms": float(prompt_eval.group(1)) if prompt_eval else None,
        "prompt_tokens": int(prompt_eval.group(2)) if prompt_eval else None,
        "tokens": tokens,
        "gen_ms": gen_ms,
        "tok_per_s": round(tok_per_s, 2) if tok_per_s else None,
        "total_ms": (
            round(float(total_match.group(1)), 1)
            if total_match
            else round(total_ms, 1)
        ),
    }


def machine_info() -> dict:
    """CPU/RAM facts for the report (this VM, not the user's phone)."""
    info = {
        "system": platform.system(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
    }
    try:
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    info["mem_total_mb"] = int(line.split()[1]) // 1024
                    break
    except OSError:
        pass
    return info


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark the on-device LLM.")
    parser.add_argument("--model", action="append", required=True,
                        help="GGUF model path (repeatable).")
    parser.add_argument("--binary", default=None, help="llama-cli binary.")
    parser.add_argument("--prompts", default=os.path.join(
        REPO_ROOT, "tests", "data", "llm_eval_prompts.json"))
    parser.add_argument("--out", default=None,
                        help="Report path (default: scratch dir).")
    parser.add_argument("--limit", type=int, default=0,
                        help="Run only the first N prompts (0 = all).")
    parser.add_argument("--max-tokens", type=int, default=150)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--ctx", type=int, default=1024)
    parser.add_argument("--temp", type=float, default=0.7)
    parser.add_argument("--grounded", action="store_true",
                        help="Prepend knowledge.json facts as grounding "
                        "(v3.7.0: the shipped configuration).")
    args = parser.parse_args(argv)

    binary = find_llama_cli(args.binary)
    if not binary:
        print("ERROR: no llama-cli binary found. Pass --binary, or "
              "download a llama.cpp release binary first (see README).")
        return 2
    prompts = load_prompts(args.prompts)
    if args.limit:
        prompts = prompts[: args.limit]
    settings = {
        "max_tokens": args.max_tokens,
        "threads": args.threads,
        "ctx": args.ctx,
        "temp": args.temp,
        "timeout_s": 600,
    }
    if args.grounded:
        from peter.grounding import facts_text
        from peter.knowledge import load_knowledge

        settings["grounding"] = facts_text(load_knowledge(REPO_ROOT))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_path = args.out or os.path.join(
        DEFAULT_OUT_DIR, f"llm-bench-{stamp}.json"
    )
    report: dict = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "binary": binary,
        "machine": machine_info(),
        "settings": settings,
        "prompts_file": args.prompts,
        "models": [],
    }
    for model in args.model:
        print(f"== {os.path.basename(model)} ({len(prompts)} prompts)")
        results = []
        for entry in prompts:
            result = run_one(binary, model, entry["prompt"], settings)
            result["id"] = entry.get("id")
            result["prompt"] = entry.get("prompt")
            results.append(result)
            status = (
                f"{result.get('tok_per_s')} tok/s"
                if result.get("tok_per_s")
                else ("ok (no perf line)" if result.get("ok") else result.get("error", "failed")[:80])
            )
            print(f"  #{entry.get('id')}: {status}")
        # Score the answers with the A2 scorer (fake answers excluded).
        scored = run_eval(
            lambda entry, _r={r["id"]: r for r in results}: (
                _r.get(entry.get("id"), {}).get("answer")
            ),
            prompts,
        )
        ok_results = [r for r in results if r.get("ok")]
        toks = [r["tok_per_s"] for r in ok_results if r.get("tok_per_s")]
        ttfts = [r["ttft_ms"] for r in ok_results if r.get("ttft_ms")]
        report["models"].append(
            {
                "model": model,
                "size_bytes": (
                    os.path.getsize(model)
                    if os.path.isfile(model)
                    else None
                ),
                "results": results,
                "score": scored["summary"],
                "score_table": format_table(scored),
                "summary": {
                    "ok": len(ok_results),
                    "failed": len(results) - len(ok_results),
                    "mean_tok_per_s": (
                        round(sum(toks) / len(toks), 2) if toks else None
                    ),
                    "mean_ttft_ms": (
                        round(sum(ttfts) / len(ttfts), 1) if ttfts else None
                    ),
                },
            }
        )
        print(format_table(scored))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"Report written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
