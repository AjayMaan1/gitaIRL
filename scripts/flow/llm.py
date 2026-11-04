"""
One bounded async LLM client for the whole pipeline.

Why this exists
  * today every call is `subprocess.run(["claude", "-p", <17KB prompt>])` from ~10 call sites, each stage
    with its own (or no) concurrency; the prompt travels in argv (128 KiB hard limit per arg on Linux)
  * there is no global concurrency bound, no budget, no telemetry, no retry policy shared across stages

Backends
  * CliBackend      — any CLI (`claude -p`, `tests/stub_claude.py`); prompt via stdin by default, argv optional
  * AnthropicBackend — the SDK, if installed (python -m pip install anthropic). No process spawn per call.

Both are async; the client owns a semaphore, so 50 concurrent `await llm.json(...)` calls never exceed
`max_concurrency` in-flight requests regardless of which node issued them.

Legacy bridge
  `install_sync_bridge(llm)` monkeypatches `scripts/llm.call_claude` so that unmodified stage modules
  (screen_variants, review_variants, lock_verse_meaning, ...) route through this client when they are
  run inside `asyncio.to_thread`. That gives the concurrency bound + telemetry without touching them.
"""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol


class LLMError(RuntimeError):
    pass


class Backend(Protocol):
    async def complete(self, prompt: str, *, timeout: float, model: Optional[str] = None) -> str: ...
    async def complete_vision(self, prompt: str, image_paths: list[str], *, timeout: float,
                              model: Optional[str] = None) -> str: ...


@dataclass
class CliBackend:
    """Run a CLI per call. `via="stdin"` avoids the per-argument size limit; `via="argv"` matches the
    existing stub/tests contract (prompt as last argv)."""
    cmd: list[str]
    via: str = "stdin"

    @classmethod
    def from_env(cls, var: str = "CLAUDE_CMD", default: str = "claude -p", via: Optional[str] = None) -> "CliBackend":
        cmd = shlex.split(os.environ.get(var, default))
        # Same switch as scripts/llm.py: stdin by default (no 128 KiB argv limit); GITA_LLM_PROMPT_VIA=argv to
        # restore the old contract. The test stub accepts both.
        if via is None:
            via = os.environ.get("GITA_LLM_PROMPT_VIA", "stdin").strip().lower()
        return cls(cmd, "argv" if via == "argv" else "stdin")

    async def complete(self, prompt: str, *, timeout: float, model: Optional[str] = None) -> str:
        argv = list(self.cmd)
        if model and not any("stub_claude" in c for c in argv):
            argv += ["--model", model]                      # per-role routing (scripts/llm.py role_model)
        argv += [prompt] if self.via == "argv" else []
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE if self.via == "stdin" else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as e:
            raise LLMError(f"LLM command not found: {argv[0]}") from e
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(prompt.encode() if self.via == "stdin" else None), timeout=timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise LLMError(f"LLM call timed out after {timeout}s")
        if proc.returncode != 0:
            raise LLMError(f"LLM command failed (exit {proc.returncode}): {err.decode(errors='replace')[-300:]}")
        return out.decode(errors="replace").strip()

    async def complete_vision(self, prompt: str, image_paths: list[str], *, timeout: float,
                              model: Optional[str] = None) -> str:
        """`claude -p` reads the files itself (GITA_CLI_VISION_FLAGS, default --allowedTools Read)."""
        listing = "\n".join(f"  - {p}" for p in image_paths)
        full = f"{prompt}\n\nIMAGE FILES (read each one with your file-reading tool before answering):\n{listing}"
        argv = list(self.cmd)
        if not any("stub_claude" in c for c in argv):
            if model:
                argv += ["--model", model]
            argv += shlex.split(os.environ.get("GITA_CLI_VISION_FLAGS", "--allowedTools Read"))
        argv += [full] if self.via == "argv" else []
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, stdin=asyncio.subprocess.PIPE if self.via == "stdin" else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except FileNotFoundError as e:
            raise LLMError(f"LLM command not found: {argv[0]}") from e
        try:
            out, err = await asyncio.wait_for(proc.communicate(full.encode() if self.via == "stdin" else None), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise LLMError(f"vision call timed out after {timeout}s")
        if proc.returncode != 0:
            raise LLMError(f"vision call failed (exit {proc.returncode}): {err.decode(errors='replace')[-300:]}")
        return out.decode(errors="replace").strip()


@dataclass
class AnthropicBackend:
    """GITA_LLM_BACKEND=anthropic. No process per call; bills per token (see PERFORMANCE-PLAN A1)."""
    model: str = os.environ.get("GITA_MODEL", "claude-sonnet-4-5")
    max_tokens: int = int(os.environ.get("GITA_MAX_TOKENS", "4096"))

    def __post_init__(self):
        try:
            from anthropic import AsyncAnthropic  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise LLMError("pip install anthropic to use AnthropicBackend") from e
        self._client = AsyncAnthropic(max_retries=2)

    async def complete(self, prompt: str, *, timeout: float, model: Optional[str] = None) -> str:
        try:
            msg = await asyncio.wait_for(
                self._client.messages.create(model=model or self.model, max_tokens=self.max_tokens,
                                             messages=[{"role": "user", "content": prompt}]),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            raise LLMError(f"LLM call timed out after {timeout}s")
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"Anthropic SDK call failed: {e}") from e
        return "".join(getattr(b, "text", "") for b in msg.content).strip()

    async def complete_vision(self, prompt: str, image_paths: list[str], *, timeout: float,
                              model: Optional[str] = None) -> str:
        import base64
        import mimetypes
        from pathlib import Path as _P
        content: list[dict] = []
        for p in image_paths:
            mime = mimetypes.guess_type(p)[0] or "image/png"
            content.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                         "data": base64.b64encode(_P(p).read_bytes()).decode()}})
        content.append({"type": "text", "text": prompt})
        use_model = model or os.environ.get("GITA_VISION_MODEL") or self.model
        try:
            msg = await asyncio.wait_for(
                self._client.messages.create(model=use_model, max_tokens=self.max_tokens,
                                             messages=[{"role": "user", "content": content}]), timeout=timeout)
        except asyncio.TimeoutError:
            raise LLMError(f"vision call timed out after {timeout}s")
        except Exception as e:  # noqa: BLE001
            raise LLMError(f"Anthropic SDK vision call failed: {e}") from e
        return "".join(getattr(b, "text", "") for b in msg.content).strip()


def extract_json(text: str) -> Any:
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        if start < 0:
            raise
        return json.loads(text[start:])


@dataclass
class Telemetry:
    calls: int = 0
    failures: int = 0
    retries: int = 0
    seconds: float = 0.0
    prompt_bytes: int = 0
    max_in_flight: int = 0
    by_tag: dict[str, int] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        return {"calls": self.calls, "failures": self.failures, "retries": self.retries,
                "wall_seconds_in_llm": round(self.seconds, 2), "prompt_bytes": self.prompt_bytes,
                "max_in_flight": self.max_in_flight, "by_tag": dict(sorted(self.by_tag.items()))}


class AsyncLLM:
    def __init__(self, backend: Backend, *, judge_backend: Optional[Backend] = None,
                 max_concurrency: int = 8, default_timeout: float = 120.0, max_calls: Optional[int] = None):
        self.backend = backend
        self.judge_backend = judge_backend or backend
        self.sem = asyncio.Semaphore(max_concurrency)
        self.default_timeout = default_timeout
        self.max_calls = max_calls          # hard budget: a runaway repair loop cannot burn the account
        self.telemetry = Telemetry()
        self._in_flight = 0
        self._lock = threading.Lock()

    async def text(self, prompt: str, *, judge: bool = False, timeout: Optional[float] = None, tag: str = "",
                   model: Optional[str] = None) -> str:
        if self.max_calls is not None and self.telemetry.calls >= self.max_calls:
            raise LLMError(f"LLM call budget exhausted ({self.max_calls})")
        backend = self.judge_backend if judge else self.backend
        async with self.sem:
            with self._lock:
                self._in_flight += 1
                self.telemetry.max_in_flight = max(self.telemetry.max_in_flight, self._in_flight)
                self.telemetry.calls += 1
                self.telemetry.prompt_bytes += len(prompt)
                if tag:
                    self.telemetry.by_tag[tag] = self.telemetry.by_tag.get(tag, 0) + 1
            t0 = time.perf_counter()
            try:
                return await backend.complete(prompt, timeout=timeout or self.default_timeout, model=model)
            except Exception:
                with self._lock:
                    self.telemetry.failures += 1
                raise
            finally:
                with self._lock:
                    self._in_flight -= 1
                    self.telemetry.seconds += time.perf_counter() - t0

    async def json(self, prompt: str, *, judge: bool = False, retries: int = 1,
                   timeout: Optional[float] = None, tag: str = "", model: Optional[str] = None) -> Any:
        last: Optional[Exception] = None
        for attempt in range(retries + 1):
            try:
                return extract_json(await self.text(prompt, judge=judge, timeout=timeout, tag=tag, model=model))
            except (json.JSONDecodeError, LLMError) as e:
                last = e
                if attempt < retries:
                    with self._lock:
                        self.telemetry.retries += 1
                    await asyncio.sleep(min(2 ** attempt, 8))
        raise LLMError(f"LLM returned unparseable JSON: {last}")


    async def vision_json(self, prompt: str, image_paths: list[str], *, timeout: Optional[float] = None,
                          tag: str = "vision", model: Optional[str] = None) -> Any:
        """Same semaphore/budget/telemetry as text calls; the backend decides how images travel."""
        if self.max_calls is not None and self.telemetry.calls >= self.max_calls:
            raise LLMError(f"LLM call budget exhausted ({self.max_calls})")
        async with self.sem:
            with self._lock:
                self._in_flight += 1
                self.telemetry.max_in_flight = max(self.telemetry.max_in_flight, self._in_flight)
                self.telemetry.calls += 1
                self.telemetry.prompt_bytes += len(prompt)
                self.telemetry.by_tag[tag] = self.telemetry.by_tag.get(tag, 0) + 1
            t0 = time.perf_counter()
            try:
                return extract_json(await self.backend.complete_vision(prompt, image_paths,
                                                                       timeout=timeout or self.default_timeout, model=model))
            except Exception:
                with self._lock:
                    self.telemetry.failures += 1
                raise
            finally:
                with self._lock:
                    self._in_flight -= 1
                    self.telemetry.seconds += time.perf_counter() - t0


# ── Legacy bridge ────────────────────────────────────────────────────────────

def install_sync_bridge(llm: AsyncLLM, loop: asyncio.AbstractEventLoop) -> None:
    """
    Route the existing synchronous `scripts/llm.call_claude` through `llm`.

    Stage modules that still call `call_claude_json(...)` synchronously are executed inside
    `asyncio.to_thread(...)` by the orchestrator; from that worker thread we submit the coroutine to the
    main loop and block on the future. Net effect: the global semaphore, budget and telemetry apply to
    legacy code paths too, with zero edits to those modules.
    """
    import llm as legacy  # scripts/llm.py

    def call_claude(prompt: str, timeout: int = 120, judge: bool = False, model: Optional[str] = None) -> str:
        try:
            on_loop_thread = asyncio.get_running_loop() is loop     # blocking the MAIN loop would deadlock
        except RuntimeError:
            on_loop_thread = False
        if on_loop_thread:
            # A sync LLM call issued ON the event-loop thread (e.g. lock_verse_meaning.philology_gate called
            # directly inside a coroutine). Blocking here would deadlock the loop, so fall back to a direct
            # synchronous call. It bypasses the semaphore; nodes should run such code via asyncio.to_thread.
            import warnings
            warnings.warn("sync LLM call on the event-loop thread; run this stage in a thread", RuntimeWarning, stacklevel=2)
            return _sync_complete(llm, prompt, judge, timeout, model)
        fut = asyncio.run_coroutine_threadsafe(
            llm.text(prompt, judge=judge, timeout=timeout, tag=_tag_for(prompt), model=model), loop)
        try:
            return fut.result()
        except LLMError as e:
            raise legacy.LLMError(str(e)) from e

    legacy.call_claude = call_claude  # call_claude_json / call_judge_json resolve it at call time

    def call_claude_vision_json(prompt: str, image_paths: list, timeout: int = 180, model: Optional[str] = None) -> Any:
        try:
            asyncio.get_running_loop()
            on_main = asyncio.get_running_loop() is loop
        except RuntimeError:
            on_main = False
        if on_main:
            raise legacy.LLMError("vision call issued on the event-loop thread; run the stage in a thread")
        tag = "image_qa" if prompt.startswith("IMAGE REVIEW") else ("sheet_qa" if prompt.startswith("CONTACT SHEET") else "vision")
        fut = asyncio.run_coroutine_threadsafe(
            llm.vision_json(prompt, [str(p) for p in image_paths], timeout=timeout, tag=tag, model=model), loop)
        try:
            return fut.result()
        except LLMError as e:
            raise legacy.LLMError(str(e)) from e

    legacy.call_claude_vision_json = call_claude_vision_json


_TAGS = (("FIDELITY JUDGE", "judge"), ("RED TEAM", "red_team"), ("ADJUDICAT", "adjudicate"), ("STEP: EXTRACT", "extract"),
         ("STEP: JUDGE SCRIPTURAL", "entail_scriptural"), ("STEP: JUDGE APPLICATIVE", "entail_applicative"),
         ("ANGLE FIT", "angle_fit"), ("VISUAL EDITOR", "visual_editor"), ("APPLICATION LENS", "lock_application"),
         ("PHILOLOG", "lock_philology"), ("AGREEMENT", "lock_agreement"), ("SYNTHES", "lock_synthesis"),
         ("ENTAILMENT CHECK", "entail"), ("PAIRWISE", "pairwise"))


def _tag_for(prompt: str) -> str:
    head = prompt[:400].upper()
    for needle, tag in _TAGS:
        if needle in head:
            return tag
    if "EXPERT" in head or "TRADITION" in head:
        return "lock_lens"
    if "VARIANT" in head or "HOOK" in head:
        return "writer"
    return "other"


def _sync_complete(llm: AsyncLLM, prompt: str, judge: bool, timeout: int, model: Optional[str] = None) -> str:
    import subprocess
    backend = llm.judge_backend if judge else llm.backend
    if not isinstance(backend, CliBackend):
        import llm as legacy
        return legacy.call_claude(prompt, timeout=timeout, judge=judge, model=model)   # SDK path is sync-safe
    argv = list(backend.cmd)
    if model and not any("stub_claude" in c for c in argv):
        argv += ["--model", model]
    argv += [prompt] if backend.via == "argv" else []
    res = subprocess.run(argv, input=None if backend.via == "argv" else prompt, capture_output=True, text=True, timeout=timeout)
    llm.telemetry.calls += 1
    tag = _tag_for(prompt) + "(sync)"
    llm.telemetry.by_tag[tag] = llm.telemetry.by_tag.get(tag, 0) + 1
    if res.returncode != 0:
        raise LLMError(f"LLM command failed (exit {res.returncode}): {res.stderr.strip()[:300]}")
    return res.stdout.strip()
