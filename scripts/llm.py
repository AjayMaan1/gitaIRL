#!/usr/bin/env python3
"""
Single LLM entry point for the pipeline.

All scripts call `call_claude(prompt)` / `call_claude_json(prompt)` from here.

Backends (GITA_LLM_BACKEND):
    cli        (default)  `claude -p` — or CLAUDE_CMD / JUDGE_CMD — with the prompt on stdin.
                          Bills to the Claude Code subscription. Tests swap in tests/stub_claude.py.
    anthropic             the Anthropic SDK (pip install anthropic, ANTHROPIC_API_KEY). No process spawn
                          per call (saves the CLI boot on every one of ~100 calls). Bills per token.

Model routing (per role, optional):
    call_claude_json(prompt, model=role_model("extraction"))
    `role_model(name)` reads GITA_MODEL_<NAME> then reviewers.json "models".<name>; None = backend default.
    With the CLI backend a model is passed as `--model <m>`; with the SDK as the request model.
    Any routed role changes behaviour → it must re-qualify (scripts/qualify_reviewers.py).

Prompt transport for the CLI: stdin by default (no 128 KiB argv limit); GITA_LLM_PROMPT_VIA=argv restores
the old contract (tests/stub_claude.py accepts both).
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path
from typing import Any, Optional


class LLMError(RuntimeError):
    """Raised when the LLM call fails or returns unusable output."""


def backend() -> str:
    return os.environ.get("GITA_LLM_BACKEND", "cli").strip().lower()


def role_model(name: str) -> Optional[str]:
    """Model override for a role: env GITA_MODEL_<NAME> > reviewers.json models.<name> > None."""
    env = os.environ.get(f"GITA_MODEL_{name.upper()}")
    if env:
        return env.strip() or None
    try:
        reg = json.loads((Path(__file__).resolve().parent / "data" / "reviewers.json").read_text())
        m = (reg.get("models") or {}).get(name)
        return str(m).strip() if m else None
    except (OSError, json.JSONDecodeError):
        return None


def _command(judge: bool = False, model: Optional[str] = None) -> list[str]:
    """Generator command by default; JUDGE_CMD (if set) for blind judge roles; --model when routed."""
    if judge and os.environ.get("JUDGE_CMD"):
        cmd = shlex.split(os.environ["JUDGE_CMD"])
    else:
        cmd = shlex.split(os.environ.get("CLAUDE_CMD", "claude -p"))
    if model and "stub_claude" not in " ".join(cmd):
        cmd += ["--model", model]
    return cmd


def _prompt_via() -> str:
    return os.environ.get("GITA_LLM_PROMPT_VIA", "stdin").strip().lower()


def _call_cli(prompt: str, timeout: int, judge: bool, model: Optional[str]) -> str:
    via_argv = _prompt_via() == "argv"
    cmd = _command(judge, model) + ([prompt] if via_argv else [])
    try:
        result = subprocess.run(cmd, input=None if via_argv else prompt, capture_output=True, text=True,
                                timeout=timeout)
    except FileNotFoundError as e:
        raise LLMError(f"LLM command not found: {cmd[0]} ({e})") from e
    except subprocess.TimeoutExpired as e:
        raise LLMError(f"LLM call timed out after {timeout}s") from e
    if result.returncode != 0:
        raise LLMError(f"LLM command failed (exit {result.returncode}): {result.stderr.strip()[:300]}")
    return result.stdout.strip()


_SDK_CLIENT = None


def _call_sdk(prompt: str, timeout: int, judge: bool, model: Optional[str]) -> str:
    global _SDK_CLIENT
    try:
        import anthropic  # type: ignore
    except ImportError as e:
        raise LLMError("GITA_LLM_BACKEND=anthropic needs `pip install anthropic`") from e
    if _SDK_CLIENT is None:
        _SDK_CLIENT = anthropic.Anthropic(timeout=timeout, max_retries=2)
    use_model = model or (os.environ.get("GITA_JUDGE_MODEL") if judge else None) \
        or os.environ.get("GITA_MODEL", "claude-sonnet-4-5")
    try:
        msg = _SDK_CLIENT.messages.create(model=use_model, max_tokens=int(os.environ.get("GITA_MAX_TOKENS", "4096")),
                                          messages=[{"role": "user", "content": prompt}])
    except Exception as e:  # noqa: BLE001
        raise LLMError(f"Anthropic SDK call failed: {e}") from e
    return "".join(getattr(b, "text", "") for b in msg.content).strip()


def call_claude(prompt: str, timeout: int = 120, judge: bool = False, model: Optional[str] = None) -> str:
    """Call the configured LLM (CLI or SDK) and return the raw text."""
    if backend() == "anthropic":
        return _call_sdk(prompt, timeout, judge, model)
    return _call_cli(prompt, timeout, judge, model)


def extract_json(text: str) -> Any:
    """Extract JSON from a response that may contain markdown code fences."""
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0].strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Last resort: find the outermost object/array
        start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
        if start < 0:
            raise
        return json.loads(text[start:])


def call_claude_json(prompt: str, timeout: int = 120, retries: int = 1, judge: bool = False,
                     model: Optional[str] = None) -> Any:
    """Call the LLM and parse JSON, retrying once on parse failure."""
    last: Optional[Exception] = None
    for _ in range(retries + 1):
        try:
            return extract_json(call_claude(prompt, timeout=timeout, judge=judge, model=model))
        except (json.JSONDecodeError, LLMError) as e:
            last = e
    raise LLMError(f"LLM returned unparseable JSON: {last}")


def call_claude_vision_json(prompt: str, image_paths: list[str], timeout: int = 180, model: Optional[str] = None) -> Any:
    """Vision call: the model sees the image(s) and returns JSON.

    SDK backend: images are sent as base64 content blocks.
    CLI backend: `claude -p` can read local files itself; the prompt lists the paths and the command gets the
    flags in GITA_CLI_VISION_FLAGS (default `--allowedTools Read`). The test stub answers by marker."""
    paths = [str(Path(p).resolve()) for p in image_paths]
    if backend() == "anthropic":
        return extract_json(_call_sdk_vision(prompt, paths, timeout, model))
    listing = "\n".join(f"  - {p}" for p in paths)
    full = f"{prompt}\n\nIMAGE FILES (read each one with your file-reading tool before answering):\n{listing}"
    via_argv = _prompt_via() == "argv"
    cmd = _command(False, model)
    if "stub_claude" not in " ".join(cmd):
        cmd += shlex.split(os.environ.get("GITA_CLI_VISION_FLAGS", "--allowedTools Read"))
    cmd += [full] if via_argv else []
    try:
        result = subprocess.run(cmd, input=None if via_argv else full, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise LLMError(f"LLM command not found: {cmd[0]} ({e})") from e
    except subprocess.TimeoutExpired as e:
        raise LLMError(f"vision call timed out after {timeout}s") from e
    if result.returncode != 0:
        raise LLMError(f"vision call failed (exit {result.returncode}): {result.stderr.strip()[:300]}")
    return extract_json(result.stdout.strip())


def _call_sdk_vision(prompt: str, paths: list[str], timeout: int, model: Optional[str]) -> str:
    import base64
    import mimetypes
    global _SDK_CLIENT
    try:
        import anthropic  # type: ignore
    except ImportError as e:
        raise LLMError("GITA_LLM_BACKEND=anthropic needs `pip install anthropic`") from e
    if _SDK_CLIENT is None:
        _SDK_CLIENT = anthropic.Anthropic(timeout=timeout, max_retries=2)
    content: list[dict] = []
    for p in paths:
        mime = mimetypes.guess_type(p)[0] or "image/png"
        content.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                     "data": base64.b64encode(Path(p).read_bytes()).decode()}})
    content.append({"type": "text", "text": prompt})
    use_model = model or os.environ.get("GITA_VISION_MODEL") or os.environ.get("GITA_MODEL", "claude-sonnet-4-5")
    try:
        msg = _SDK_CLIENT.messages.create(model=use_model, max_tokens=int(os.environ.get("GITA_MAX_TOKENS", "4096")),
                                          messages=[{"role": "user", "content": content}])
    except Exception as e:  # noqa: BLE001
        raise LLMError(f"Anthropic SDK vision call failed: {e}") from e
    return "".join(getattr(b, "text", "") for b in msg.content).strip()


def call_judge_json(prompt: str, timeout: int = 120, retries: int = 1, model: Optional[str] = None) -> Any:
    """Blind judge roles (entailment, fidelity judge, red team, philologist, agreement)."""
    return call_claude_json(prompt, timeout=timeout, retries=retries, judge=True, model=model)
