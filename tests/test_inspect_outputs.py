import json
from pathlib import Path

import jsonschema
import pytest

from clap_compiler import cli


@pytest.fixture
def inspect_project(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "discover", lambda *args, **kwargs: (None, None))
    monkeypatch.setenv("CLAP_CACHE", str(tmp_path / "empty-cache"))
    schema = json.loads(
        (Path(__file__).parents[1] / "schema/inspect-v1.json").read_text()
    )

    def inspect(config):
        (tmp_path / "clap.toml").write_text(config, encoding="utf-8")
        assert cli.main(["inspect", str(tmp_path), "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        jsonschema.validate(data, schema)
        return data["project"]

    return inspect


def test_inspect_resolves_platform_sources_for_each_target(tmp_path, inspect_project):
    for name in ("main.c", "ship.c", "skip.c", "win.c", "linux.c"):
        (tmp_path / name).touch()
    report = inspect_project(
        '[project]\nname="suite"\ntarget="x86_64-linux-musl"\n'
        'sources=["main.c","skip.c","ship.c"]\n'
        '[project.platform.linux]\nsources=["linux.c"]\n'
        'exclude_sources=["skip.c","ship.c"]\n'
        '[project.platform.windows]\nsources=["win.c"]\n'
        'exclude_sources=["skip.c"]\nflags=["-O2","-g"]\n'
        '[[targets]]\nname="core"\nartifact="static"\n'
        '[[targets]]\nname="gui"\ntarget="x86_64-windows-gnu"\n'
        'sources=["main.c"]\noutput="stage/host tool"\n'
    )

    def paths(*names):
        return [str(tmp_path / name) for name in names]

    assert report["sources"] == paths("main.c", "linux.c")
    assert report["output"] is None
    overrides = report["platform_overrides"]
    assert overrides["linux"]["exclude_sources"] == paths("ship.c", "skip.c")
    assert overrides["windows"]["sources"] == paths("win.c")
    assert overrides["windows"]["flags"] == ["-O2", "-g"]
    library, gui = report["targets"]
    assert library["sources"] == paths("main.c", "linux.c")
    assert library["output"] == str(tmp_path / "bin/libcore.a")
    assert gui["sources"] == paths("main.c", "win.c")
    assert gui["output"] == str(tmp_path / "stage/host tool.exe")


@pytest.mark.parametrize(
    "target,artifact,output,expected",
    [
        ("x86_64-windows-gnu", "exe", "tool", "tool.exe"),
        ("x86_64-windows-gnu", "exe", "tool.EXE", "tool.EXE"),
        ("x86_64-linux-musl", "shared", "plugin", "plugin.so"),
        ("wasm32-freestanding", "exe", "module", "module.wasm"),
        ("x86_64-linux-musl", "object", "objects", "objects"),
    ],
)
def test_inspect_resolves_configured_output(
    tmp_path, inspect_project, target, artifact, output, expected
):
    for name in ("one.c", "two.c"):
        (tmp_path / name).touch()
    report = inspect_project(
        '[project]\nsources=["one.c","two.c"]\n'
        f'target="{target}"\nartifact="{artifact}"\noutput="{output}"\n'
    )
    assert report["output"] == str(tmp_path / expected)


def test_inspect_reports_target_expansion_errors_as_json(tmp_path, capsys):
    (tmp_path / "clap.toml").write_text(
        '[project]\nname="suite"\n[[targets]]\nname="gui"\nsources=["none/*.c"]\n'
    )
    assert cli.main(["inspect", str(tmp_path)]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["success"] is False
    assert "targets.gui.sources" in result["error"]


def test_inspect_uses_the_materialized_source_language(
    tmp_path, inspect_project, monkeypatch
):
    calls = []

    def discover(*args, **kwargs):
        calls.append((kwargs["cpp"], kwargs["allow_download"]))
        return None, None

    monkeypatch.setattr(cli, "discover", discover)
    (tmp_path / "main.cpp").touch()
    inspect_project(
        '[project]\nname="suite"\n[[targets]]\nname="cpp"\nsources=["main.cpp"]\n'
    )
    assert calls == [(True, False)]
