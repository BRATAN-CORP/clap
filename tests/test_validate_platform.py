"""The cross-platform validation report should not pass on missing evidence."""

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def validator(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import validate_platform

    return validate_platform


def test_platform_probe_starts_in_a_clean_interpreter():
    # Test runners can import importlib.util before the script does.
    subprocess.run(
        [sys.executable, "-S", "-c", "import validate_platform as v; v.missing_cmake_runtime()"],
        cwd=SCRIPTS, check=True, timeout=30,
    )


@pytest.mark.parametrize("stdout", ["", "not json", "{}", "[]", "[42]", '"ok"', '{"success": true}{}'])
def test_invalid_report_is_a_failure_not_a_pass_or_traceback(validator, monkeypatch, tmp_path, stdout):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args, 0, stdout=stdout, stderr="")

    monkeypatch.setattr(validator.subprocess, "run", fake_run)
    rows = []
    validator.command_step(rows, "build", tmp_path, ["build", "--json"], 5)
    assert rows[-1]["status"] == "failed"
    assert "JSON" in rows[-1]["error"]


@pytest.mark.parametrize(("cmd", "payload", "exit_code", "message"), [
    ("doctor", {"success": True}, 0, "CLAP version"),
    ("build", {"success": False, "error": "failed to compile"}, 1, "failed to compile"),
    ("run", {"success": True, "run": None}, 0, "program run"),
])
def test_command_step_reports_why_evidence_failed(validator, monkeypatch, tmp_path, cmd, payload, exit_code, message):
    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args, exit_code, stdout=json.dumps(payload), stderr="")

    monkeypatch.setattr(validator.subprocess, "run", fake_run)
    rows = []
    validator.command_step(rows, cmd, tmp_path, [cmd, "--json"], 5, expected_stdout="42" if cmd == "run" else None)
    assert rows[-1]["status"] == "failed"
    assert message in rows[-1]["error"]


@pytest.mark.parametrize(("compiler", "answer", "passed"), [
    ("private", "42\n", True),
    ("system", "42\n", False),
    ("private", "17\n", False),
])
def test_cold_validation_requires_private_compiler_and_actual_answer(
    validator, monkeypatch, compiler, answer, passed
):
    environments = []
    monkeypatch.setenv("ZIG_GLOBAL_CACHE_DIR", "warm")
    monkeypatch.setenv("ZIG_LOCAL_CACHE_DIR", "warm")
    monkeypatch.setattr(validator, "coverage_toolchain", lambda: None)
    monkeypatch.setattr(validator, "process_tree_step", lambda results: None)

    def fake_cli(project, arguments, timeout, extra_env=None):
        environments.append(extra_env)
        data = {"success": True}
        if arguments[0] == "doctor":
            data = {"clap": "0.171.0", "selected_toolchain": {"source": compiler}}
        elif arguments[0] == "run":
            data["toolchain"] = {"name": "zig", "source": compiler}
            data["run"] = {"exit_code": 0, "stdout": answer}
        text = "clap 0.171.0" if arguments[0] == "--version" else json.dumps(data)
        return {"json": data, "stdout": text, "stderr": "", "exit_code": 0, "elapsed_seconds": 0.1}

    monkeypatch.setattr(validator, "run_cli", fake_cli)
    report = validator.validate(SimpleNamespace(cold_cache=True, offline=False, deep_path=False, timeout=1))
    direct = next(r for r in report["results"] if r["name"] == "direct-run")
    assert report["success"] is passed
    assert (direct["status"] == "passed") is passed
    if not passed:
        assert direct["error"]
    env = environments[0]
    assert all(e == env for e in environments)
    cache_paths = [Path(env[k]) for k in ("CLAP_CACHE", "ZIG_GLOBAL_CACHE_DIR", "ZIG_LOCAL_CACHE_DIR")]
    assert len(set(cache_paths)) == 3
    assert len({p.parent for p in cache_paths}) == 1
    assert all(p.is_absolute() and not p.exists() for p in cache_paths)
