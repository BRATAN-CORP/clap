import os
import time
from argparse import Namespace

import pytest

from clap_compiler import cli


def _candidates(directory, *files, action="run"):
    return cli._watch_candidates(Namespace(directory=directory, files=files, action=action))


def _touch(root, names):
    paths = {root / name for name in names}
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("/* fixture */\n")
    return paths


@pytest.mark.parametrize("name", ["build-workspace", "ordinary", "bin"])
def test_watch_excludes_output_directories_not_input_names(tmp_path, name):
    root = tmp_path / name / "project"
    inputs = _touch(root, ["main.c", "builder.c", "build.h", "builders/part.c++", "include/header.hpp"])
    _touch(root, [
        "build/main.c", "build-debug/probe.cpp", "cmake-build-release/config.h",
        ".clap-ninja-core/unity.c", ".git/test.c", "node_modules/demo/example.c",
    ])
    assert _candidates(root) == inputs


def test_watch_keeps_inputs_visible_while_manifest_is_incomplete(tmp_path):
    source = tmp_path / "main.c"
    source.write_text("int main(void) { return 0; }\n")
    config = tmp_path / "clap.toml"
    config.write_text("[project")
    assert _candidates(tmp_path) == {source, config}


def test_watch_keeps_parent_manifest_visible_from_explicit_source(tmp_path):
    (source,) = _touch(tmp_path, ["src/main.c"])
    config = tmp_path / "clap.toml"
    config.write_text("[project")
    assert _candidates(tmp_path, source) == {source, config}


def test_watch_explicit_source_includes_project_headers_and_configuration(tmp_path):
    inputs = _touch(tmp_path, ["src/main.c", "include/helper.h"])
    config = tmp_path / "clap.toml"
    config.write_text('[project]\nsources = ["src/main.c"]\nincludes = ["include"]\n')
    assert _candidates(tmp_path, tmp_path / "src/main.c") == inputs | {config}


def test_watch_templates_and_generators_not_their_outputs(tmp_path):
    inputs = _touch(tmp_path, ["main.c", "config.h.in", "tools/gen.py"])
    _touch(tmp_path, ["config.h", "generated.c"])
    config = tmp_path / "clap.toml"
    config.write_text(
        '[project]\nsources = ["main.c"]\n'
        '[[configure]]\ninput = "config.h.in"\noutput = "config.h"\n'
        '[[generate]]\ncommand = "generate"\ninputs = ["tools/gen.py"]\noutput = "generated.c"\n'
    )
    assert _candidates(tmp_path) == inputs | {config}


def test_watch_test_dependencies_are_scoped_and_transitive(tmp_path):
    app = tmp_path / "app"
    base = tmp_path / "base"
    core = tmp_path / "core"
    prod = _touch(app, ["main.c"])
    dev = _touch(core, ["core.c"]) | _touch(base, ["include/base.h"])
    _touch(base, ["bin/obj.c", ".clap-ninja/unity.c"])
    (app / "clap.toml").write_text(
        '[project]\nsources = ["main.c"]\n'
        '[dev-dependencies]\ncore = { path = "../core" }\n'
    )
    (core / "clap.toml").write_text(
        '[project]\nartifact = "static"\nsources = ["core.c"]\n'
        '[dependencies]\nbase = { path = "../base" }\n'
    )
    (base / "clap.toml").write_text('[project]\nartifact = "static"\nsources = []\n')
    assert _candidates(app) == prod | {app / "clap.toml"}
    assert _candidates(app, action="test") == prod | dev | {
        app / "clap.toml", core / "clap.toml", base / "clap.toml",
    }


def _mark_changed(directory):
    # Avoid sleeping on filesystems with coarse timestamp resolution. The
    # stamp must come from the real clock rather than the directory's own
    # mtime: a bumped mtime in the future is reset backward when a child is
    # created, so directory.mtime + 4 can reproduce the exact stamp an
    # earlier bump already recorded — the watcher would see no difference.
    stamp = time.time() + 8
    os.utime(directory, (stamp, stamp))


def test_watch_notices_test_files_in_existing_and_new_directories(tmp_path):
    _touch(tmp_path, ["main.c", "tests/test_first.c"])
    inputs = cli._WatchInputs(Namespace(directory=tmp_path, action="test"))
    assert not inputs.changed()
    for path in ["tests/test_next.c", "tests/more/test_nested.c"]:
        _touch(tmp_path, [path])
        _mark_changed(tmp_path / "tests")
        assert inputs.changed()
        assert tmp_path / path in inputs.paths
        assert not inputs.changed()


def test_watch_finds_the_first_source_without_restart_noise(tmp_path):
    inputs = cli._WatchInputs(Namespace(directory=tmp_path, action="build"))
    assert not inputs.paths
    _touch(tmp_path, ["notes.txt", "build/ignored.c"])
    _mark_changed(tmp_path)
    assert not inputs.changed()
    _touch(tmp_path, ["main.c"])
    _mark_changed(tmp_path)
    assert inputs.changed()
    assert inputs.paths == {tmp_path / "main.c"}


def test_watch_rechecks_membership_not_just_directory_timestamps(tmp_path):
    _touch(tmp_path, ["main.c", "config.h.in"])
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources = ["main.c"]\n'
        '[[configure]]\ninput = "config.h.in"\noutput = "config.h"\n'
    )
    inputs = cli._WatchInputs(Namespace(directory=tmp_path, action="run"))
    original = inputs.paths.copy()
    _touch(tmp_path, ["config.h", "build/main.c", "build-debug/compiler.h", "command.log"])
    _mark_changed(tmp_path)
    assert not inputs.changed()
    assert inputs.paths == original


def test_watch_rediscovers_temporarily_missing_inputs(tmp_path):
    (source,) = _touch(tmp_path, ["main.c"])
    inputs = cli._WatchInputs(Namespace(directory=tmp_path, action="run"))
    moved = source.rename(tmp_path / "main.tmp")
    _mark_changed(tmp_path)
    assert inputs.changed()
    assert not inputs.changed()
    moved.rename(source)
    _mark_changed(tmp_path)
    assert inputs.changed()
    assert not inputs.changed()


def test_watch_only_rescans_when_directory_entries_change(tmp_path, monkeypatch):
    _touch(tmp_path, ["main.c", "tests/test.c"])
    inputs = cli._WatchInputs(Namespace(directory=tmp_path, action="test"))

    def fail(*args):
        pytest.fail("idle poll should not repeat project discovery")

    monkeypatch.setattr(cli, "_watch_candidates", fail)
    assert not inputs.changed()
    assert not inputs.changed()


@pytest.mark.parametrize("absolute", [True, False])
def test_watch_excludes_custom_cmake_directory_not_its_neighbors(tmp_path, absolute):
    source = _touch(tmp_path, ["CMakeLists.txt", "main.c", "out/helpers.cmake"])
    build_dir = tmp_path / "out" / "debug"
    args = Namespace(
        directory=tmp_path, action="test",
        build_dir=build_dir if absolute else build_dir.relative_to(tmp_path),
    )
    inputs = cli._WatchInputs(args)
    _touch(build_dir, ["cmake_install.cmake", "generated.h"])
    _mark_changed(tmp_path / "out")
    assert not inputs.changed()
    assert inputs.paths == source
    _touch(tmp_path / "out", ["more.cmake"])
    _mark_changed(tmp_path / "out")
    assert inputs.changed()


def test_watch_does_not_exclude_a_direct_project_by_cmake_option(tmp_path):
    source = _touch(tmp_path, ["CMakeLists.txt", "main.c", "lib/helper.c"])
    manifest = tmp_path / "clap.toml"
    manifest.write_text('[project]\nsources = ["main.c", "lib/helper.c"]\n')
    args = Namespace(directory=tmp_path, action="run", build_dir=tmp_path / "lib")
    assert cli._watch_candidates(args) == source | {manifest}
