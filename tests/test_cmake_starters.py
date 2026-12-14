import json
import shutil

import pytest

from clap_compiler import cli


@pytest.mark.parametrize(
    "name",
    [
        "test", "all", "clean", "help", "install", "preinstall", "edit_cache",
        "rebuild_cache", "codegen", "ALL_BUILD", "RUN_TESTS", "INSTALL", "ZERO_CHECK",
    ],
)
def test_cmake_starter_escapes_only_the_reserved_target(tmp_path, name):
    for template in ("cmake", "cmake-library"):
        root = tmp_path / template / name
        assert cli.main(["init", str(root), "--template", template]) == 0
        text = (root / "CMakeLists.txt").read_text(encoding="utf-8")
        assert f"project({name} C)" in text
        if template == "cmake":
            assert f"add_executable(clap_{name} main.c)" in text
            assert f"add_test(NAME {name} COMMAND clap_{name})" in text
        else:
            assert f"add_library(clap_{name} STATIC" in text
            assert f"target_link_libraries(clap_{name}-test PRIVATE clap_{name})" in text


def test_cmake_starter_checks_the_normalized_library_name(tmp_path):
    root = tmp_path / "edit-cache"
    assert cli.main(["init", str(root), "--template", "cmake-library"]) == 0
    text = (root / "CMakeLists.txt").read_text(encoding="utf-8")
    assert "project(edit-cache C)" in text
    assert "add_library(clap_edit_cache STATIC" in text


@pytest.mark.parametrize("template", ["cmake", "cmake-library"])
def test_cmake_starter_named_test_passes_ctest(tmp_path, monkeypatch, capsys, template):
    if not shutil.which("gcc"):
        pytest.skip("gcc unavailable")
    pytest.importorskip("cmake")
    pytest.importorskip("ninja")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["init", "test", "--template", template]) == 0
    capsys.readouterr()
    assert cli.main(["test", "test", "--system", "--compiler", "gcc", "--offline", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["success"] and "100% tests passed" in result["stdout"]
