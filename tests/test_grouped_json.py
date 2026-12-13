"""A single --json invocation must produce a single parseable report."""

import json
from pathlib import Path
import shutil

import pytest

from clap_compiler.cli import main


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    if not any(shutil.which(name) for name in ("gcc", "clang", "cl", "cc")):
        pytest.skip("needs a system compiler")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "clap.toml").write_text(
        '[project]\nname = "demo"\n'
        '[[targets]]\nname = "core"\nartifact = "static"\nsources = ["core.c"]\n'
        '[[targets]]\nname = "app"\nsources = ["app.c"]\nlink = ["core"]\n'
    )
    (tmp_path / "core.c").write_text("int answer(void){return 42;}\n")
    (tmp_path / "app.c").write_text(
        '#include <stdio.h>\nint answer(void);\n'
        'int main(void){printf("answer %d\\n", answer());return 0;}\n'
    )
    return tmp_path


def report(capsys, *args, status=0):
    assert main([*args, "--system", "--offline", "--json"]) == status
    return json.loads(capsys.readouterr().out)


def test_build_json_combines_targets_in_dependency_order(workspace, capsys):
    data = report(capsys, "build")
    assert data["success"] is True
    assert [row["name"] for row in data["targets"]] == ["core", "app"]
    for row in data["targets"]:
        assert row["exit_code"] == 0
        assert row["result"]["success"] is True
        assert Path(row["result"]["output"]).is_file()


def test_matrix_json_keeps_nested_target_reports(workspace, capsys):
    data = report(capsys, "build", "--profile", "debug", "--profile", "release")
    assert data["success"] is True
    assert [row["name"] for row in data["profiles"]] == ["debug", "release"]
    for row in data["profiles"]:
        assert row["exit_code"] == 0
        assert [child["name"] for child in row["result"]["targets"]] == ["core", "app"]


def test_run_json_keeps_the_program_result_at_the_top_level(workspace, capsys):
    data = report(capsys, "run", "--only", "app")
    assert data["success"] is True
    assert data["run"]["stdout"].strip() == "answer 42"
    assert data["run"]["exit_code"] == 0
    assert Path(data["output"]).is_file()
    assert [row["name"] for row in data["dependencies"]] == ["core"]


def test_run_json_stops_after_failed_prerequisite(workspace, capsys):
    (workspace / "core.c").write_text("#error broken core\n")
    data = report(capsys, "run", "--only", "app", status=1)
    assert data["success"] is False
    assert "core" in data["error"]
    assert data["run"] is None
    item, = data["dependencies"]
    assert item["name"] == "core" and item["exit_code"] != 0
    assert item["result"]["success"] is False


def test_build_json_keeps_successes_alongside_failures(workspace, capsys):
    (workspace / "app.c").write_text("#error broken application\n")
    data = report(capsys, "build", status=1)
    assert data["success"] is False
    assert "app" in data["error"]
    core, app = data["targets"]
    assert core["exit_code"] == 0 and core["result"]["success"] is True
    assert app["exit_code"] != 0 and app["result"]["success"] is False
    assert any("broken application" in item["message"] for item in app["result"]["diagnostics"])


def test_run_json_keeps_the_program_exit_code(workspace, capsys):
    (workspace / "app.c").write_text("int main(void){return 9;}\n")
    data = report(capsys, "run", "--only", "app", status=1)
    assert data["success"] is False
    assert data["run"]["exit_code"] == 9
    assert data["dependencies"][0]["exit_code"] == 0


def test_matrix_json_preserves_child_errors_and_codes(workspace, capsys):
    data = report(
        capsys, "build", "absent.c", "--profile", "debug", "--profile", "release", status=1
    )
    assert data["success"] is False
    assert len(data["profiles"]) == 2
    for row in data["profiles"]:
        assert row["exit_code"] == 2
        assert "absent.c" in row["result"]["error"]


def test_one_target_json_stays_flat(workspace, capsys):
    data = report(capsys, "build", "--only", "core")
    assert data["success"] is True
    assert Path(data["output"]).is_file()
    assert "targets" not in data and "profiles" not in data
