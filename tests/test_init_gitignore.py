import os
import shutil
import subprocess

import pytest

from clap_compiler import cli


pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git unavailable")


def _git(root, *args, stdin=None):
    process = subprocess.run(
        ["git", *args],
        cwd=root,
        text=True,
        input=stdin,
        capture_output=True,
        env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
        timeout=15,
    )
    assert process.returncode == 0, process.stderr
    return set(process.stdout.rstrip("\x00").split("\x00"))


def _starter(root, template):
    assert cli.main(["init", str(root), "--template", template]) == 0
    files = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()}
    _git(root, "init", "-q")
    return files


@pytest.mark.parametrize(
    "template,name",
    [
        ("test", "tests"), ("doctest", "tests"), ("greatest", "tests"),
        ("multi", "src"), ("library", "include"), ("cmake-library", "tests"),
    ],
)
def test_starter_ignore_keeps_generated_files_visible(tmp_path, template, name):
    root = tmp_path / name
    files = _starter(root, template)
    assert _git(root, "ls-files", "--others", "--exclude-standard", "-z") == files


@pytest.mark.parametrize("name", ["app [2]", "#preview", "!preview", "app.v2"])
def test_starter_ignore_matches_only_root_binaries(tmp_path, name):
    root = tmp_path / name
    _starter(root, "c")
    wanted = {name, name + ".exe", root.stem + "-debug" + root.suffix}
    other = {"app 2", "nested/" + name, "preview"}
    items = "\x00".join(sorted(wanted | other)) + "\x00"
    assert _git(root, "check-ignore", "--no-index", "-z", "--stdin", stdin=items) == wanted


@pytest.mark.parametrize("name", ["alpha", "libalpha", "ui [2]"])
def test_starter_ignore_covers_static_library_outputs(tmp_path, name):
    root = tmp_path / name
    _starter(root, "library")
    archive = name if name.startswith("lib") else "lib" + name
    wanted = {archive + ".a", archive + "-release.a", name + ".lib", name + "-windows-x86_64.lib"}
    other = {"libother.a", "other.lib", "nested/" + archive + ".a"}
    items = "\x00".join(sorted(wanted | other)) + "\x00"
    assert _git(root, "check-ignore", "--no-index", "-z", "--stdin", stdin=items) == wanted
