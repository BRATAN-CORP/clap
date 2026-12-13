import json
import os
import subprocess
from pathlib import Path

import pytest

from clap_compiler import cli
from clap_compiler.cli import main


def test_install_reads_declared_outputs_not_stale_default_paths(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "core.c").write_text("int answer(void){return 42;}\n")
    (tmp_path / "server.c").write_text(
        "#include <stdio.h>\nint answer(void);\n"
        'int main(void){printf("service:%d\\n",answer());return 0;}\n'
    )
    (tmp_path / "clap.toml").write_text(
        '[project]\nname="suite"\n'
        '[[targets]]\nname="core"\nartifact="static"\nsources=["core.c"]\n'
        'output="artifacts/reusable"\n'
        '[[targets]]\nname="server"\nsources=["server.c"]\nlink=["core"]\n'
        'output="stage/host service"\n'
    )
    exe = ".exe" if os.name == "nt" else ""
    lib = ".lib" if os.name == "nt" else ".a"
    (tmp_path / "bin").mkdir()
    stale = tmp_path / "bin" / ("server" + exe)
    stale.write_bytes(b"old build path")
    prefix = tmp_path / "local prefix"
    assert main(["install", "--prefix", str(prefix), "--json"]) == 0
    installed = json.loads(capsys.readouterr().out)["installed"]
    server = prefix / "bin" / ("server" + exe)
    archive = prefix / "lib" / ("libcore" + lib)
    assert set(map(Path, installed)) == {
        server,
        archive,
        prefix / "lib/pkgconfig/core.pc",
    }
    assert (
        archive.read_bytes()
        == (tmp_path / "artifacts" / ("reusable" + lib)).read_bytes()
    )
    assert (
        server.read_bytes()
        == (tmp_path / "stage" / ("host service" + exe)).read_bytes()
    )
    metadata = (prefix / "lib/pkgconfig/core.pc").read_text(encoding="utf-8")
    assert 'Libs: -L"${libdir}" -lcore' in metadata
    assert 'Cflags: -I"${includedir}"' in metadata
    assert stale.read_bytes() == b"old build path"
    assert (
        subprocess.check_output([str(server)], text=True, timeout=30).strip()
        == "service:42"
    )


def test_install_preflights_all_requested_targets(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources=["main.c"]\n'
        '[[targets]]\nname="ready"\n'
        '[[targets]]\nname="missing"\noutput="stage/missing"\n'
    )
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / ("ready.exe" if os.name == "nt" else "ready")).touch()
    # Simulate a successful build that left only the first artifact.
    monkeypatch.setattr(cli, "main", lambda argv: 0)
    prefix = tmp_path / "prefix"
    assert main(["install", "--prefix", str(prefix), "--json"]) == 1
    failure = json.loads(capsys.readouterr().out)
    assert not failure["success"] and "missing" in failure["error"]
    assert not (prefix / "bin").exists()


def test_single_install_does_not_reuse_or_delete_an_existing_staging_folder(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "example.c").write_text("int main(void){return 0;}\n")
    prefix = tmp_path / "prefix"
    keep = prefix / "bin" / ".clap-staging" / "keep.txt"
    keep.parent.mkdir(parents=True)
    keep.write_text("untouched")
    assert main(["install", "example.c", "--prefix", str(prefix), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert Path(report["installed"][0]).is_file()
    assert keep.read_text() == "untouched"
    assert not list(keep.parent.parent.glob(".clap-staging-*"))


@pytest.mark.parametrize("profile", [None, "windows-x86_64"])
def test_install_uses_effective_windows_target_and_existing_suffix(
    tmp_path, monkeypatch, capsys, profile
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources=["main.c"]\n'
        '[[targets]]\nname="tool"\noutput="stage/custom.EXE"\n'
        + ('target="x86_64-windows-gnu"\n' if not profile else "")
    )
    (tmp_path / "stage").mkdir()
    (tmp_path / "stage" / "custom.EXE").write_bytes(b"expected")
    monkeypatch.setattr(cli, "main", lambda argv: 0)
    prefix = tmp_path / "out"
    args = ["install", "--prefix", str(prefix), "--only", "tool", "--json"]
    if profile:
        args += ["--profile", profile]
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["installed"] == [str(prefix / "bin" / "tool.exe")]
    assert (prefix / "bin" / "tool.exe").read_bytes() == b"expected"


def test_install_bad_manifest_is_an_error_document(tmp_path, capsys):
    (tmp_path / "clap.toml").write_text("[project")
    prefix = tmp_path / "prefix"
    assert main(["install", str(tmp_path), "--prefix", str(prefix), "--json"]) == 2
    assert not json.loads(capsys.readouterr().out)["success"]
    assert not prefix.exists()


def test_install_unknown_profile_is_an_error_document(tmp_path, capsys):
    source = tmp_path / "main.c"
    source.touch()
    prefix = tmp_path / "prefix"
    assert (
        main(
            [
                "install",
                str(source),
                "--profile",
                "unknown",
                "--prefix",
                str(prefix),
                "--json",
            ]
        )
        == 2
    )
    failure = json.loads(capsys.readouterr().out)
    assert not failure["success"] and "profile" in failure["error"]
    assert not prefix.exists()


def test_install_target_names_must_not_collide_after_normalization(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "lib.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nartifact = "static"\nsources = ["lib.c"]\n'
        '[[targets]]\nname="core"\noutput="first"\n'
        '[[targets]]\nname="libcore"\noutput="second"\n'
    )
    suffix = ".lib" if os.name == "nt" else ".a"
    for stem in ("first", "second"):
        (tmp_path / (stem + suffix)).touch()
    monkeypatch.setattr(cli, "main", lambda argv: 0)
    prefix = tmp_path / "prefix"
    assert main(["install", "--prefix", str(prefix), "--json"]) == 1
    assert "multiple targets" in json.loads(capsys.readouterr().out)["error"]
    assert not prefix.exists()
