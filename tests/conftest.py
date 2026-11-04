"""
Shared fixtures. Every test runs against:
  * the offline dataset mirror in tests/fixtures/dataset (GITA_DATASET_DIR)
  * a temporary output dir (GITA_OUTPUT_DIR) and tracker (GITA_TRACKER_PATH)
  * the deterministic LLM stub (CLAUDE_CMD=python3 tests/stub_claude.py)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"

# Session-wide temp output so that in-process imports of output_paths see a safe directory.
_SESSION_TMP = Path(tempfile.mkdtemp(prefix="gita-tests-"))
os.environ.setdefault("GITA_OUTPUT_DIR", str(_SESSION_TMP / "output"))
os.environ.setdefault("GITA_TRACKER_PATH", str(_SESSION_TMP / "tracker.json"))
os.environ.setdefault("GITA_HISTORY_PATH", str(_SESSION_TMP / "creation-history.json"))
os.environ.setdefault("GITA_PREFS_PATH", str(_SESSION_TMP / "user-preferences.json"))
os.environ.setdefault("GITA_QUALIFICATION_PATH", str(_SESSION_TMP / "reviewer-qualification.json"))
os.environ["STUB_GOLDEN_FILE"] = str(ROOT / "tests" / "golden" / "golden-set.json")
os.environ["GITA_DATASET_DIR"] = str(FIXTURES / "dataset")
os.environ["CLAUDE_CMD"] = f"{sys.executable} {ROOT / 'tests' / 'stub_claude.py'}"
os.environ.setdefault("FIDELITY_MODE", "enforce")
sys.path.insert(0, str(SCRIPTS))


def _fresh_tracker(path: Path, ch=2, vs=47):
    t = json.loads((SCRIPTS / "data" / "verse-tracker.json").read_text())
    t.update({"current_chapter": ch, "current_verse": vs, "last_run": "2000-01-01", "history": []})
    path.write_text(json.dumps(t))


@pytest.fixture(scope="session", autouse=True)
def qualified_reviewers():
    """Run the qualification harness once per session (with the stub) so gate roles may gate in tests."""
    qpath = Path(os.environ["GITA_QUALIFICATION_PATH"])
    if not qpath.exists():
        cmd = [sys.executable, str(SCRIPTS / "qualify_reviewers.py"), "--limit", "6"]
        res = subprocess.run(cmd, capture_output=True, text=True, env=os.environ, cwd=ROOT, timeout=900)
        assert res.returncode == 0, res.stdout + res.stderr
    return qpath


@pytest.fixture
def env(tmp_path):
    """Per-test isolated environment dict for subprocess runs."""
    out = tmp_path / "output"
    out.mkdir()
    tracker = tmp_path / "tracker.json"
    _fresh_tracker(tracker)
    e = dict(os.environ)
    e.update({
        "GITA_OUTPUT_DIR": str(out),
        "GITA_TRACKER_PATH": str(tracker),
        "GITA_HISTORY_PATH": str(tmp_path / "creation-history.json"),
        "GITA_PREFS_PATH": str(tmp_path / "user-preferences.json"),
        "GITA_DATASET_DIR": str(FIXTURES / "dataset"),
        "CLAUDE_CMD": f"{sys.executable} {ROOT / 'tests' / 'stub_claude.py'}",
        "FIDELITY_MODE": "enforce",
        "STUB_DUMP_DIR": str(tmp_path / "prompts"),
        "GITA_QUALIFICATION_PATH": os.environ["GITA_QUALIFICATION_PATH"],
        "STUB_GOLDEN_FILE": os.environ["STUB_GOLDEN_FILE"],
    })
    for k in list(e):
        if k.startswith("STUB_") and k not in ("STUB_DUMP_DIR", "STUB_GOLDEN_FILE"):
            e.pop(k)
    e["_OUT"] = str(out)
    e["_TMP"] = str(tmp_path)
    return e


def run_script(name, *args, env=None, check=False, timeout=300):
    cmd = [sys.executable, str(SCRIPTS / name), *[str(a) for a in args]]
    clean = {k: v for k, v in (env or os.environ).items() if not k.startswith("_")}
    res = subprocess.run(cmd, capture_output=True, text=True, env=clean, cwd=ROOT, timeout=timeout)
    if check and res.returncode != 0:
        raise AssertionError(f"{name} failed ({res.returncode})\nSTDOUT:\n{res.stdout[-3000:]}\nSTDERR:\n{res.stderr[-3000:]}")
    return res


def load_json(path):
    return json.loads(Path(path).read_text())


def dump_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2))


def prompts_containing(env, marker):
    d = Path(env["STUB_DUMP_DIR"])
    if not d.exists():
        return []
    return [p.read_text() for p in sorted(d.iterdir()) if marker in p.read_text()]


def run_to_variants(env, ch=2, vs=47):
    run_script("fetch_gita_verse.py", "--chapter", ch, "--verse", vs, env=env, check=True)
    run_script("lock_verse_meaning.py", "--chapter", ch, "--verse", vs, env=env, check=True)
    run_script("generate_text_variants.py", "--chapter", ch, "--verse", vs, env=env, check=True)


def run_to_reviewed(env, ch=2, vs=47):
    run_to_variants(env, ch, vs)
    run_script("screen_variants.py", "--chapter", ch, "--verse", vs, "--repair", env=env, check=True)
    run_script("review_variants.py", "--chapter", ch, "--verse", vs, env=env, check=True)


def run_to_certified(env, ch=2, vs=47, select="psychology,short-form"):
    run_to_reviewed(env, ch, vs)
    run_script("create_version_jsons.py", "--chapter", ch, "--verse", vs, "--select", select, env=env, check=True)
    return run_script("qa_content.py", "--chapter", ch, "--verse", vs, env=env)


pytest.run_script = run_script
pytest.load_json = load_json
pytest.dump_json = dump_json
pytest.prompts_containing = prompts_containing
pytest.run_to_variants = run_to_variants
pytest.run_to_certified = run_to_certified
pytest.run_to_reviewed = run_to_reviewed
