import json
import subprocess

import pytest

from clap_compiler import cli


@pytest.mark.parametrize("escape_bytes", [True, False])
def test_pkg_config_roundtrips_utf8_paths(tmp_path, monkeypatch, capsys, escape_bytes):
    # Some pkgconf versions backslash-escape each non-ASCII *byte*.
    # Conventional output with normal UTF-8 needs to keep working as well.
    path = "Мой проект/日本語".encode()
    escaped = b"".join(
        (b"\\" if c == 32 or (escape_bytes and c >= 128) else b"") + bytes([c])
        for c in path
    )
    responses = {
        "--modversion": b"1.0\n",
        "--cflags": b"-I/" + escaped + b"/include -DFLAG=42\n",
        "--libs": b"-L/" + escaped + b"/lib -ltest\n",
    }

    def invoke(command, **kwargs):
        raw = responses[command[1]]
        if kwargs.get("text"):
            raw = raw.decode(kwargs["encoding"], kwargs["errors"])
        return subprocess.CompletedProcess(command, 0, stdout=raw, stderr=b"")

    monkeypatch.setattr(cli.shutil, "which", lambda name: "/tools/pkg-config")
    monkeypatch.setattr(cli.subprocess, "run", invoke)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources=["main.c"]\npackages=["sample"]\n'
    )
    flags = ["-I/Мой проект/日本語/include", "-DFLAG=42"]
    libs = ["-L/Мой проект/日本語/lib", "-ltest"]
    assert cli._pkg_config_flags(["sample"]) == (flags, libs)
    assert cli.main(["deps", "--json"]) == 0
    package = json.loads(capsys.readouterr().out)["pkg_config"]["packages"][0]
    assert (package["cflags"], package["libs"]) == (flags, libs)
    assert cli.main(["lock", "--json"]) == 0
    lock = tmp_path / "clap.lock.json"
    assert cli._locked_pkg_config_flags(["sample"], lock) == (flags, libs)


@pytest.mark.parametrize("contents", [b"[]", b"null", b"42", b"\xff"])
def test_bad_lock_returns_a_diagnostic_with_its_path(tmp_path, capsys, contents):
    (tmp_path / "main.c").touch()
    (tmp_path / "clap.toml").write_text('[project]\nsources=["main.c"]\n')
    path = tmp_path / "clap.lock.json"
    path.write_bytes(contents)
    assert cli.main(["deps", str(tmp_path), "--json"]) == 1
    lock = json.loads(capsys.readouterr().out)["pkg_config"]["lock"]
    assert not lock["valid"] and str(path) in lock["error"]
    assert path.read_bytes() == contents
