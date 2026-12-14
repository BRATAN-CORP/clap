import io
import json
from types import SimpleNamespace
import urllib.request

import pytest

from clap_compiler import cli


@pytest.mark.parametrize("reason", ["timed out", "curated pin"])
def test_update_apply_json_keeps_failure_in_one_report(tmp_path, monkeypatch, capsys, reason):
    monkeypatch.chdir(tmp_path)
    digest = "0" * 64
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources = []\n[dependencies.cjson]\n'
        'url = "https://github.com/DaveGamble/cJSON/archive/refs/tags/v1.7.15.tar.gz"\n'
        f'sha256 = "{digest}"\n'
    )

    def unavailable(request, timeout):
        if reason == "timed out":
            raise TimeoutError(reason)
        return io.BytesIO(b"unexpected response")

    monkeypatch.setattr(urllib.request, "urlopen", unavailable)
    assert cli.main(["update", "--apply", "--json"]) == 1
    captured = capsys.readouterr()
    doc = json.loads(captured.out)
    assert not captured.err
    assert doc["applied"] is False
    assert doc["success"] is False
    assert doc["error"] == "failed to update: cjson"
    assert doc["updates"][0]["name"] == "cjson"
    assert doc["results"]["updated"] == []
    assert doc["results"]["failed"] == ["cjson"]
    assert reason in doc["results"]["errors"][0]


@pytest.fixture
def git_project(tmp_path, monkeypatch):
    core = tmp_path / "core"
    core.mkdir()
    (core / "clap.toml").write_text('[project]\nsources = []\n')
    monkeypatch.chdir(tmp_path)
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources = []\n[dependencies.core]\n'
        f'git = "{core.as_uri()}"\nref = "stable"\n'
    )
    remote = SimpleNamespace(returncode=0, stdout="b" * 40 + "\trefs/heads/stable\n")
    monkeypatch.setattr(cli.shutil, "which", lambda name: "git")
    monkeypatch.setattr(cli.subprocess, "run", lambda *args, **kwargs: remote)
    return core


@pytest.mark.parametrize("failed", [True, False])
def test_update_apply_json_absorbs_nested_git_sync(tmp_path, monkeypatch, capsys, git_project, failed):
    lock = tmp_path / "clap.lock.json"
    lock.write_text(json.dumps({"dependencies": {"core": {"resolved_sha": "a" * 40}}}))
    outcome = (None, None, "checkout unavailable") if failed else (git_project, "b" * 40, None)
    monkeypatch.setattr(cli, "_materialize_git_dependency", lambda *args, **kwargs: outcome)
    assert cli.main(["update", "--apply", "--json"]) == int(failed)
    doc = json.loads(capsys.readouterr().out)
    assert doc["applied"] is (not failed)
    assert doc["updates"][0]["name"] == "core"
    if failed:
        assert doc["results"]["failed"] == ["core"]
        assert doc["results"]["errors"] == ["checkout unavailable"]
    else:
        assert doc["results"]["updated"] == ["core"]
        assert json.loads(lock.read_text())["dependencies"]["core"]["resolved_sha"] == "b" * 40


@pytest.mark.parametrize("data", [[], {"dependencies": ["core"]}, {"dependencies": {"core": 1}}])
def test_update_invalid_lock_shape_treated_as_untracked(tmp_path, git_project, capsys, data):
    lock = tmp_path / "clap.lock.json"
    lock.write_text(json.dumps(data))
    assert cli.main(["update", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["non_curated"] == ["core"]
    assert not doc["updates"] and not doc["current"]
    assert json.loads(lock.read_text()) == data


def test_update_invalid_manifest_emits_json(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "clap.toml").write_text("[project")
    assert cli.main(["update", "--json"]) == 2
    doc = json.loads(capsys.readouterr().out)
    assert doc["success"] is False
    assert "invalid TOML" in doc["error"]
