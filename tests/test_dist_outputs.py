import hashlib
import json
import tarfile
import zipfile
from pathlib import Path

from clap_compiler import cli
from clap_compiler.cli import main


def test_dist_uses_the_built_target_not_an_old_bin_file(tmp_path, capsys):
    (tmp_path / "main.c").write_text("int main(void){return 0;}\n")
    (tmp_path / "clap.toml").write_text(
        '[project]\nname="suite"\n'
        '[[targets]]\nname="server"\nsources=["main.c"]\noutput="stage/host service"\n'
    )
    (tmp_path / "bin").mkdir()
    stale = tmp_path / "bin/server"
    stale.write_bytes(b"old binary")
    keep = tmp_path / "dist/.staging/keep"
    keep.parent.mkdir(parents=True)
    keep.write_text("untouched")
    assert (
        main(["dist", str(tmp_path), "--profile", "linux-x86_64-musl", "--json"]) == 0
    )
    report = json.loads(capsys.readouterr().out)
    artifact = report["artifacts"][0]
    with tarfile.open(artifact["archive"]) as archive:
        assert (
            archive.extractfile("server").read()
            == (tmp_path / "stage/host service").read_bytes()
        )
    assert keep.read_text() == "untouched" and stale.read_bytes() == b"old binary"


def test_dist_collects_one_copy_of_a_shared_dependency(tmp_path, capsys, monkeypatch):
    (tmp_path / "main.c").touch()
    (tmp_path / "clap.toml").write_text(
        '[project]\nname="tools"\nsources=["main.c"]\n'
        '[[targets]]\nname="core"\nartifact="shared"\n'
        '[[targets]]\nname="server"\nlink=["core"]\n'
        '[[targets]]\nname="client"\nlink=["core"]\n'
    )
    (tmp_path / "bin").mkdir()
    for name in ("server", "client", "libcore.so", "previous.dll"):
        (tmp_path / "bin" / name).write_bytes(b"fixture")
    monkeypatch.setattr(cli, "main", lambda argv: 0)
    assert main(["dist", str(tmp_path), "--profile", "linux-x86_64", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    with tarfile.open(report["artifacts"][0]["archive"]) as archive:
        assert sorted(archive.getnames()) == ["client", "libcore.so", "server"]


def test_dist_web_respects_module_path_and_updates_checksum(tmp_path, capsys):
    (tmp_path / "main.c").write_text("int answer(void){return 42;}\n")
    (tmp_path / "clap.toml").write_text(
        '[project]\nname="web"\nsources=["main.c"]\noutput="modules/answer"\n'
        'target="wasm32-freestanding"\nflags=["-nostdlib"]\n'
        'link_flags=["-nostdlib","-Wl,--no-entry","-Wl,--export=answer"]\n'
    )
    (tmp_path / "web.wasm").write_bytes(b"old module")
    (tmp_path / "index.html").write_text(
        '<script>fetch("modules/answer.wasm")</script>'
    )
    for _ in range(2):
        assert main(["dist", str(tmp_path), "--json"]) == 0
        report = json.loads(capsys.readouterr().out)
        archive = Path(report["archives"][0])
        checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
        assert Path(report["checksums"]).read_text().splitlines() == [
            f"{checksum}  {archive.name}"
        ]
        with zipfile.ZipFile(archive) as web:
            assert sorted(web.namelist()) == ["index.html", "modules/answer.wasm"]
            assert (
                web.read("modules/answer.wasm")
                == (tmp_path / "modules/answer.wasm").read_bytes()
            )


def test_dist_rejects_unknown_profile_before_staging(tmp_path, capsys):
    source = tmp_path / "main.c"
    source.touch()
    output = tmp_path / "out"
    assert (
        main(
            [
                "dist",
                str(source),
                "--profile",
                "unknown",
                "--outdir",
                str(output),
                "--json",
            ]
        )
        == 2
    )
    assert "profile" in json.loads(capsys.readouterr().out)["error"]
    assert not output.exists()
