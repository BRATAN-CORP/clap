import json
import subprocess

import pytest

from clap_compiler import cli


@pytest.fixture
def local_library(tmp_path, monkeypatch):
    core = tmp_path / "core"
    core.mkdir()
    (core / "clap.toml").write_text(
        '[project]\nname="core"\nartifact="static"\nsources=["value.c"]\n'
    )
    (core / "value.c").write_text(
        "#ifdef NDEBUG\nint value(void){return 73;}\n"
        "#else\nint value(void){return 42;}\n#endif\n"
    )
    app = tmp_path / "app"
    app.mkdir()
    (app / "clap.toml").write_text(
        '[project]\nname="client"\nsources=["main.c"]\n'
        '[dependencies]\ncore={path="../core"}\n'
    )
    (app / "main.c").write_text(
        "#include <stdio.h>\nint value(void);\n"
        "int main(void){\n"
        "#ifdef NDEBUG\nint expected=73;\n#else\nint expected=42;\n#endif\n"
        'printf("value:%d\\n",value()); return value()!=expected;}\n'
    )
    monkeypatch.chdir(app)
    return app, core


@pytest.mark.parametrize(
    "profile,flags,expected",
    [
        ("debug", [], "value:42"),
        ("release", [], "value:73"),
        ("release", ["--debug"], "value:42"),
        ("debug", ["--release"], "value:73"),
    ],
)
def test_path_dependency_native_profile_reaches_library(
    local_library, profile, flags, expected, capsys
):
    assert cli.main(["run", "--profile", profile, *flags, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["run"]["stdout"].strip() == expected


def test_path_dependency_matrix_reconfigures_the_library(local_library):
    app, _ = local_library
    assert (
        cli.main(
            [
                "build",
                "--profile",
                "debug",
                "--profile",
                "release",
                "--profile",
                "debug",
            ]
        )
        == 0
    )
    suffix = cli._artifact_suffix("exe", None)
    for name, result in (("debug", "value:42"), ("release", "value:73")):
        program = app / f"client-{name}{suffix}"
        assert subprocess.check_output([str(program)], text=True).strip() == result


@pytest.fixture
def two_libraries(local_library):
    app, core = local_library
    (core / "clap.toml").write_text(
        '[project]\nname="toolkit"\n'
        '[[targets]]\nname="alpha"\nartifact="static"\nsources=["a.c"]\n'
        '[[targets]]\nname="beta"\nartifact="static"\nsources=["b.c"]\n'
    )
    (core / "a.c").write_text("int a(void){return 17;}\n")
    (core / "b.c").write_text("int b(void){return 25;}\n")
    return app


def test_path_dependency_links_two_targets_from_one_tree(two_libraries, capsys):
    (two_libraries / "clap.toml").write_text(
        '[project]\nsources=["main.c"]\n[dependencies]\n'
        'left={path="../core",target="alpha"}\n'
        'right={path="../core",target="beta"}\n'
    )
    (two_libraries / "main.c").write_text(
        "int a(void); int b(void); int main(void){return a()+b()!=42;}\n"
    )
    assert cli.main(["run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["run"]["exit_code"] == 0


def test_path_dependency_ambiguous_library_names_compose(two_libraries, capsys):
    """several library targets and no explicit pick compose as a whole — the
    abseil shape, where a cmake dependency IS its ninety-three libraries.
    static archives pull only what the link references, so composing costs
    nothing and the consumer never names a target table."""
    (two_libraries / "main.c").write_text(
        "int a(void); int b(void); int main(void){return a()+b()!=42;}\n"
    )
    assert cli.main(["run", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["run"]["exit_code"] == 0


def test_path_dependency_revalidates_flattened_archives_after_mode_switch(
    local_library, tmp_path, monkeypatch, capsys
):
    """B caches A's path, but another consumer can rebuild A in place."""
    direct, _ = local_library
    wrapper = tmp_path / "wrapper"
    wrapper.mkdir()
    (wrapper / "clap.toml").write_text(
        '[project]\nname="wrapper"\nartifact="static"\nsources=["wrapper.c"]\n'
        '[dependencies]\ncore={path="../core"}\n'
    )
    (wrapper / "wrapper.c").write_text(
        "int value(void); int wrapped(void){return value();}\n"
    )
    indirect = tmp_path / "indirect"
    indirect.mkdir()
    (indirect / "clap.toml").write_text(
        '[project]\nname="indirect"\nsources=["main.c"]\n'
        '[dependencies]\nwrapper={path="../wrapper"}\n'
    )
    (indirect / "main.c").write_text(
        "#include <stdio.h>\nint wrapped(void);\n"
        'int main(void){printf("value:%d\\n",wrapped());return 0;}\n'
    )
    # Keep one enclosing build's dependency memo across nested CLI calls.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CLAP_DEP_CHAIN", str(tmp_path / "parent"))
    monkeypatch.setattr(cli, "_path_dep_cache", {})
    for project, profile, expected in (
        (indirect, "debug", 42),
        (direct, "release", 73),
        (indirect, "debug", 42),
        (indirect, "release", 73),
        (direct, "debug", 42),
        (indirect, "release", 73),
    ):
        assert cli.main(["run", str(project), "--profile", profile, "--json"]) == 0
        data = json.loads(capsys.readouterr().out)
        assert data["run"]["stdout"].strip() == f"value:{expected}"
