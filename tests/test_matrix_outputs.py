import json
import subprocess

import pytest

from clap_compiler import cli


MATRIX = ["--profile", "debug", "--profile", "release"]


@pytest.fixture
def project(tmp_path, monkeypatch):
    (tmp_path / "main.c").write_text(
        "#include <stdio.h>\nint main(void){\n"
        '#ifdef NDEBUG\nputs("release");\n#else\nputs("debug");\n#endif\n'
        "return 0;}\n"
    )
    (tmp_path / "clap.toml").write_text(
        '[project]\nname="suite"\nsources=["main.c"]\noutput="stage/user app"\n'
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def linked(project):
    (project / "clap.toml").write_text(
        '[project]\nname="suite"\n'
        '[[targets]]\nname="core"\nartifact="static"\nsources=["core.c"]\n'
        '[[targets]]\nname="app"\nsources=["main.c"]\nlink=["core"]\n'
    )
    (project / "core.c").write_text(
        "#ifdef NDEBUG\nint value(void){return 73;}\n"
        "#else\nint value(void){return 42;}\n#endif\n"
    )
    (project / "main.c").write_text(
        "#include <stdio.h>\nint value(void);\n"
        'int main(void){printf("%d\\n",value()); return 0;}\n'
    )
    return project


def run(program):
    return subprocess.check_output([str(program)], text=True).strip()


def test_matrix_keeps_both_configured_outputs_and_single_build_name(project):
    suffix = cli._artifact_suffix("exe", None)
    assert cli.main(["build", "--profile", "release"]) == 0
    original = project / f"stage/user app{suffix}"
    initial = original.read_bytes()
    assert cli.main(["build", *MATRIX]) == 0
    for name in ("debug", "release"):
        assert run(project / f"stage/user app-{name}{suffix}") == name
    assert original.read_bytes() == initial


def test_matrix_links_profile_specific_siblings(linked):
    assert cli.main(["build", *MATRIX, "--only", "app"]) == 0
    for name, value in (("debug", "42"), ("release", "73")):
        archive = "libcore-" + name + cli._artifact_suffix("static", None)
        program = "app-" + name + cli._artifact_suffix("exe", None)
        assert (linked / "bin" / archive).is_file()
        assert run(linked / "bin" / program) == value


@pytest.mark.parametrize("selection", [MATRIX, []])
def test_matrix_rejects_one_output_for_several_products(linked, selection, capsys):
    keep = linked / "keep"
    keep.write_text("unchanged")
    assert cli.main(["build", *selection, "--output", str(keep), "--json"]) == 2
    assert "--output" in json.loads(capsys.readouterr().out)["error"]
    assert keep.read_text() == "unchanged"


def test_matrix_only_output_belongs_to_selected_target_not_its_library(linked):
    program = linked / ("custom" + cli._artifact_suffix("exe", None))
    assert cli.main(["build", "--only", "app", "--output", str(program)]) == 0
    assert run(program) == "42"
    assert (linked / ("bin/libcore" + cli._artifact_suffix("static", None))).is_file()


def test_matrix_rejects_collision_after_target_suffix(project, capsys):
    (project / "clap.toml").write_text(
        '[project]\nsources=["main.c"]\n'
        '[[targets]]\nname="client"\noutput="bin/tool"\n'
        '[[targets]]\nname="server"\noutput="bin/tool.exe"\n'
    )
    assert cli.main(["build", "--profile", "windows-x86_64", "--json"]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert "client" in error and "server" in error and "tool.exe" in error
    assert not (project / "bin/tool.exe").exists()


def test_matrix_selected_output_must_not_replace_its_link_input(linked, capsys):
    library = linked / ("bin/libcore" + cli._artifact_suffix("static", None))
    assert cli.main(["build", "--only", "app", "-o", str(library), "--json"]) == 2
    error = json.loads(capsys.readouterr().out)["error"]
    assert "core" in error and "app" in error and "output" in error
    assert not library.exists()


def test_matrix_only_ignores_collisions_between_unselected_targets(project, capsys):
    (project / "clap.toml").write_text(
        '[project]\nsources=["main.c"]\n'
        '[[targets]]\nname="client"\noutput="bin/tool"\ntarget="x86_64-windows-gnu"\n'
        '[[targets]]\nname="server"\noutput="bin/tool.exe"\ntarget="x86_64-windows-gnu"\n'
        '[[targets]]\nname="native"\n'
    )
    assert cli.main(["run", "--only", "native", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["run"]["stdout"].strip() == "debug"
    assert not (project / "bin/tool.exe").exists()
