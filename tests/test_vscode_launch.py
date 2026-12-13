import json
import os

import pytest

from clap_compiler import cli

SUFFIX = ".exe" if os.name == "nt" else ""


@pytest.fixture(autouse=True)
def debugger(monkeypatch):
    # Windows uses cppvsdbg; other platforms need a debugger on PATH.
    monkeypatch.setattr(
        cli.shutil, "which", lambda name: "/tools/gdb" if name == "gdb" else None
    )


def configure(root):
    assert cli.main(["vscode", str(root)]) == 0
    launch = root / ".vscode" / "launch.json"
    return (
        json.loads(launch.read_text(encoding="utf-8"))["configurations"]
        if launch.exists()
        else []
    )


def test_single_source_uses_selected_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.c").touch()
    root = tmp_path / "other project"
    (root / "src").mkdir(parents=True)
    (root / "src" / "report.c").touch()
    (entry,) = configure(root)
    assert entry["program"] == "${workspaceFolder}/report" + SUFFIX
    assert entry["preLaunchTask"] == "CLAP: Build"


def test_target_inherits_artifact_and_respects_output(tmp_path):
    (tmp_path / "app.c").touch()
    (tmp_path / "lib.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nartifact = "static"\nsources = ["lib.c"]\n'
        '[[targets]]\nname = "core"\n'
        '[[targets]]\nname = "server"\nartifact = "exe"\nsources = ["app.c"]\n'
        'output = "stage/host service"\nlink = ["core"]\n',
        encoding="utf-8",
    )
    (entry,) = configure(tmp_path)
    assert entry["program"] == "${workspaceFolder}/stage/host service" + SUFFIX
    assert entry["preLaunchTask"] == "CLAP: Build server"
    tasks = json.loads(
        (tmp_path / ".vscode" / "tasks.json").read_text(encoding="utf-8")
    )
    by_label = {t["label"]: t["args"] for t in tasks["tasks"]}
    assert by_label[entry["preLaunchTask"]] == ["build", "--only", "server"]
    assert "CLAP: Run core" not in by_label


@pytest.mark.parametrize(
    "extra",
    [
        'artifact = "static"',
        '[[targets]]\nname = "core"\nartifact = "shared"',
        'target = "wasm32-freestanding"',
    ],
)
def test_no_native_program_means_no_launch_file(tmp_path, extra):
    (tmp_path / "main.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources = ["main.c"]\n' + extra, encoding="utf-8"
    )
    assert configure(tmp_path) == []
    assert not (tmp_path / ".vscode" / "launch.json").exists()


def test_refresh_program_without_resetting_debug_options(tmp_path):
    (tmp_path / "main.c").touch()
    (entry,) = configure(tmp_path)
    options = {
        "args": ["--mode", "daily report"],
        "environment": [{"name": "MODE", "value": "test"}],
        "stopAtEntry": True,
        "cwd": "${workspaceFolder}/data",
    }
    entry.update(options)
    path = tmp_path / ".vscode" / "launch.json"
    path.write_text(json.dumps({"configurations": [entry]}), encoding="utf-8")
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources = ["main.c"]\noutput = "stage/tool"\n', encoding="utf-8"
    )
    (refreshed,) = configure(tmp_path)
    assert refreshed["program"] == "${workspaceFolder}/stage/tool" + SUFFIX
    assert {key: refreshed[key] for key in options} == options
    first = path.read_bytes()
    configure(tmp_path)
    assert path.read_bytes() == first


@pytest.mark.parametrize("broken", ["manifest", "launch"])
def test_invalid_input_fails_without_writing(tmp_path, capsys, broken):
    (tmp_path / "main.c").touch()
    vscode = tmp_path / ".vscode"
    vscode.mkdir()
    path = vscode / "launch.json"
    path.write_text('{"configurations":[null]}', encoding="utf-8")
    if broken == "manifest":
        (tmp_path / "clap.toml").write_text("[project", encoding="utf-8")
    rc = cli.main(["vscode", str(tmp_path), "--json"])
    assert rc == (2 if broken == "manifest" else 1)
    assert json.loads(capsys.readouterr().out)["success"] is False
    assert list(vscode.iterdir()) == [path]
    assert path.read_text(encoding="utf-8") == '{"configurations":[null]}'


def test_case_insensitive_windows_executable_suffix(tmp_path, monkeypatch):
    (tmp_path / "main.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources = ["main.c"]\ntarget = "x86_64-windows-gnu"\n'
        '[[targets]]\nname = "tool"\noutput = "stage/Report.EXE"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "_target_matches_host", lambda target: True)
    (entry,) = configure(tmp_path)
    assert entry["program"] == "${workspaceFolder}/stage/Report.EXE"


def test_ambiguous_named_launch_options_are_not_silently_combined(tmp_path, capsys):
    (tmp_path / "main.c").touch()
    (entry,) = configure(tmp_path)
    capsys.readouterr()
    path = tmp_path / ".vscode" / "launch.json"
    original = json.dumps({"configurations": [entry, {**entry, "args": ["other"]}]})
    path.write_text(original, encoding="utf-8")
    assert cli.main(["vscode", str(tmp_path), "--json"]) == 1
    assert "duplicate" in json.loads(capsys.readouterr().out)["error"]
    assert path.read_text(encoding="utf-8") == original
