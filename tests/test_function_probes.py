"""A declaration is not evidence that the final linker can resolve a symbol."""

import json
import shutil
import subprocess

import pytest

from clap_compiler import cli, configure


@pytest.mark.skipif(not shutil.which("gcc"), reason="requires GCC")
@pytest.mark.parametrize("flags", [["-O0"], ["-O2"]])
def test_probe_links_required_symbols_even_after_optimization(
    tmp_path, flags, monkeypatch
):
    (tmp_path / "decl.h").write_text("int clap_fixture_declared(void);\n")
    checks = [
        {"kind": "function", "subject": "clap_fixture_missing", "var": "MISSING"},
        {
            "kind": "function",
            "subject": "clap_fixture_declared",
            "headers": ["decl.h"],
            "var": "DECLARED",
        },
        {
            "kind": "function",
            "subject": "puts",
            "headers": ["stdio.h"],
            "var": "PROVIDED",
        },
    ]
    cache = tmp_path / "checks.json"
    expected = {"MISSING": "0", "DECLARED": "0", "PROVIDED": "1"}
    assert configure.run_checks(checks, ["gcc"], flags, cache) == expected

    def unexpected(*args, **kwargs):
        pytest.fail("warm probe unexpectedly invoked a compiler")

    monkeypatch.setattr(configure, "_execute_probe", unexpected)
    assert configure.run_checks(checks, ["gcc"], flags, cache) == expected


@pytest.mark.skipif(not shutil.which("gcc"), reason="requires GCC")
def test_missing_function_keeps_its_fallback_source(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "clap.toml").write_text(
        '[project]\nname = "portable"\nsources = ["main.c", "fallback.c"]\n'
        'flags = ["-O2"]\n'
        '[[check]]\nfunction = "clap_fixture_answer"\nvar = "HAVE_ANSWER"\n'
        '[per-file."fallback.c"]\nunless = "HAVE_ANSWER"\n'
    )
    (tmp_path / "main.c").write_text(
        "#include <stdio.h>\nint clap_fixture_answer(void);\n"
        'int main(void) { printf("%d\\n", clap_fixture_answer()); return 0; }\n'
    )
    (tmp_path / "fallback.c").write_text(
        "int clap_fixture_answer(void) { return 42; }\n"
    )
    for _ in range(2):
        assert cli.main(["run", ".", "--offline", "--compiler", "gcc", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["run"]["stdout"].strip() == "42"


def test_extract_library_probes_preserves_literal_candidates_only():
    result = configure.parse_configure_ac(
        "AC_SEARCH_LIBS(alpha, first second, [found=yes])\n"
        "AC_SEARCH_LIBS([beta], [first \\\n  second third])\n"
        "AC_CHECK_LIB([math-lib], [gamma])\n"
        "AC_SEARCH_LIBS(delta, first $other)\n"
        "AC_SEARCH_LIBS([epsilon], [$choices])\n"
    )
    assert {
        c["subject"]: (c["link"], c.get("search", False)) for c in result["checks"]
    } == {
        "alpha": (["first", "second"], True),
        "beta": (["first", "second", "third"], True),
        "gamma": (["math-lib"], False),
    }


@pytest.fixture
def local_library(tmp_path, monkeypatch):
    if not shutil.which("gcc") or not shutil.which("ar"):
        pytest.skip("requires GCC and ar")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "answer.c").write_text("int clap_fixture_answer(void) { return 42; }\n")
    subprocess.run(["gcc", "-c", "answer.c", "-o", "answer.o"], check=True)
    subprocess.run(["ar", "rcs", "libanswer.a", "answer.o"], check=True)
    return tmp_path


def test_required_libraries_cannot_succeed_through_a_prefix(local_library):
    check = {
        "kind": "function",
        "subject": "clap_fixture_answer",
        "link": ["answer", "clap_fixture_absent"],
        "var": "HAVE_ANSWER",
    }
    cache = local_library / "checks.json"
    assert configure.run_checks([check], ["gcc"], ["-L."], cache) == {
        "HAVE_ANSWER": "0"
    }


@pytest.mark.parametrize("first", ["", '"clap_fixture_absent", '])
def test_search_links_winning_candidate_for_each_sibling(local_library, first):
    (local_library / "clap.toml").write_text(
        '[project]\nname = "portable"\n'
        '[[check]]\nfunction = "clap_fixture_answer"\nvar = "HAVE_ANSWER"\n'
        f'link = [{first}"answer"]\nsearch = true\ndefine = true\n'
        '[[targets]]\nname = "left"\nsources = ["left.c"]\n'
        '[[targets]]\nname = "right"\nsources = ["right.c"]\n'
    )
    for name in ("left", "right"):
        (local_library / f"{name}.c").write_text(
            "#ifndef HAVE_ANSWER\n#error no usable library\n#endif\n"
            "int clap_fixture_answer(void);\n"
            "int main(void) { return clap_fixture_answer() != 42; }\n"
        )
    for _ in range(2):
        args = ["build", ".", "--offline", "--compiler", "gcc", "--library-path", "."]
        assert cli.main(args) == 0
        for name in ("left", "right"):
            subprocess.run([local_library / "bin" / name], check=True)


def test_target_library_paths_restore_header_with_link_choice(local_library):
    (local_library / "empty").mkdir()
    (local_library / "config.h.in").write_text("#cmakedefine01 HAVE_ANSWER\n")
    manifest = (
        '[project]\nname = "portable"\n'
        '[[configure]]\ninput = "config.h.in"\noutput = "config.h"\n'
        '[[check]]\nfunction = "clap_fixture_answer"\nvar = "HAVE_ANSWER"\n'
        'link = ["answer"]\nsearch = true\n'
    )
    for name in ("left", "middle", "right"):
        present = name != "middle"
        directory = "." if present else "empty"
        manifest += (
            f'[[targets]]\nname = "{name}"\nsources = ["{name}.c"]\n'
            f'library_paths = ["{directory}"]\n'
        )
        result = "clap_fixture_answer() != 42" if present else "0"
        (local_library / f"{name}.c").write_text(
            '#include "config.h"\n'
            f"#if HAVE_ANSWER != {int(present)}\n#error stale configuration\n#endif\n"
            "int clap_fixture_answer(void);\n"
            f"int main(void) {{ return {result}; }}\n"
        )
    (local_library / "clap.toml").write_text(manifest)
    for _ in range(2):
        assert cli.main(["build", ".", "--offline", "--compiler", "gcc"]) == 0
        assert "#define HAVE_ANSWER 1" in (local_library / "config.h").read_text()
