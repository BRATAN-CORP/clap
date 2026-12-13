"""A bracket in an existing path is not a pattern in a neighbouring tree."""

import json
import shutil

import pytest

from clap_compiler import cli
from clap_compiler.project import apply_platform_overrides, load_project, materialize_targets


@pytest.fixture
def checkout(tmp_path):
    # Both subtrees exist: matching the wrong one must not look like success.
    for name in ("work [v]", "work v"):
        root = tmp_path / name
        (root / "src").mkdir(parents=True)
        for file in ("main.c", "drop.c", "extra.cpp"):
            (root / "src" / file).touch()
    return tmp_path / "work [v]"


def test_project_target_and_platform_globs_stay_in_checkout(checkout):
    (checkout / "clap.toml").write_text(
        '[project]\nsources = ["src/**/*.c"]\nexclude_sources = ["src/d*.c"]\n'
        '[project.platform.windows]\nsources = ["src/*.cpp"]\n'
        '[[targets]]\nname = "demo"\nsources = ["src/[dm]*.c"]\n'
        'exclude_sources = ["src/d*.c"]\n',
        encoding="utf-8",
    )
    project = load_project(checkout)
    main = (checkout / "src/main.c").resolve()
    assert project.sources == [main]
    assert materialize_targets(project)[0].sources == [main]
    assert apply_platform_overrides(project, "x86_64-windows-gnu").sources == [
        main, (checkout / "src/extra.cpp").resolve(),
    ]


def test_vendored_glob_stays_in_checkout(checkout, monkeypatch):
    (checkout / "clap.toml").write_text(
        '[project]\nsources = ["src/main.c"]\n[dependencies.fake]\n'
        'url = "https://example.test/fake.tar.gz"\n'
        f'sha256 = "{"ab" * 32}"\nsources = ["lib/*.c"]\n',
        encoding="utf-8",
    )
    dep = checkout / "vendor/fake/lib/code.c"
    dep.parent.mkdir(parents=True)
    dep.touch()
    monkeypatch.setattr(cli, "_dependency_status", lambda project: [{"name": "fake", "status": "synced"}])
    assert cli._dependency_source_paths(load_project(checkout)) == ([dep.resolve()], [])


@pytest.mark.parametrize("expand", [cli._expand_source_arguments, cli._expand_direct_test_paths])
def test_literal_source_and_glob_arguments(checkout, expand):
    src = checkout / "src"
    assert expand([src / "main.c"]) == [src / "main.c"]
    assert expand([src / "[dm]*.c"]) == [src / "drop.c", src / "main.c"]
    # Preserve pattern matching on the directory component when no literal exists.
    assert expand([checkout.parent / "work [vw]" / "src/main.c"]) == [
        checkout.parent / "work v/src/main.c",
    ]


def test_run_configured_directory_with_brackets(checkout, monkeypatch, capsys):
    if not any(shutil.which(exe) for exe in ("gcc", "clang", "cl")):
        pytest.skip("requires a system compiler")
    (checkout / "clap.toml").write_text(
        '[project]\nname = "app"\nsources = ["src/main.c"]\n', encoding="utf-8",
    )
    (checkout / "src/main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
    (checkout / "src/drop.c").write_text("#error not a project source\n", encoding="utf-8")
    monkeypatch.chdir(checkout.parent)
    code = cli.main(["run", checkout.name, "--offline", "--system", "--json"])
    output = capsys.readouterr()
    assert code == 0, output
    assert json.loads(output.out)["run"]["exit_code"] == 0
