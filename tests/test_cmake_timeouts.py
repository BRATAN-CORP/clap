import json
from pathlib import Path
import sys

import pytest

from clap_compiler import cli
from clap_compiler.models import BuildResult, Toolchain


@pytest.fixture
def cmake_project(tmp_path, monkeypatch):
    (tmp_path / "CMakeLists.txt").write_text("cmake_minimum_required(VERSION 3.20)\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CLAP_TEST_TIMEOUT", raising=False)
    monkeypatch.setattr(cli, "discover", lambda *a, **k: (Toolchain("gcc", "gcc"), None))
    monkeypatch.setattr(
        cli, "build_cmake", lambda *a, **k: BuildResult(True, output=tmp_path / "build")
    )
    monkeypatch.setattr(cli, "_cmake_executables", lambda _: {"sample": Path(sys.executable)})


@pytest.mark.parametrize("as_json", [True, False])
def test_cmake_run_honors_timeout(cmake_project, capsys, as_json):
    args = ["run", ".", "--offline", "--timeout", "0.1"]
    if as_json:
        args.append("--json")
    # Bounded even if the timeout is broken.
    status = cli.main([*args, "--", "-c", "import time; time.sleep(0.65)"])
    captured = capsys.readouterr()
    if as_json:
        result = json.loads(captured.out)
        assert status == 1 and not result["success"]
        assert result["run"]["timed_out"] is True
        assert result["run"]["exit_code"] is None
        assert result["timing"]["run"] > 0
        assert "exceeded --timeout" in result["error"]
    else:
        assert status == 124
        assert "exceeded --timeout" in captured.err


@pytest.mark.parametrize("flags", [[], ["--timeout", "0"], ["--timeout", "10"]])
def test_cmake_run_preserves_arguments_and_exit_codes(cmake_project, capsys, flags):
    args = ["run", ".", "--offline", *flags]
    script = "import sys; print(sys.argv[1]); sys.exit(7)"
    assert cli.main([*args, "--json", "--", "-c", script, "two words"]) == 1
    run = json.loads(capsys.readouterr().out)["run"]
    assert run["exit_code"] == 7
    assert run["stdout"].strip() == "two words"
    assert "timed_out" not in run
    assert cli.main([*args, "--", "-c", "import sys; sys.exit(7)"]) == 7


@pytest.mark.parametrize(
    "flags,environment,expected",
    [
        ([], None, []),
        ([], "bad", []),
        ([], "1.5", ["--timeout", "1.5"]),
        (["--timeout", "0"], "1.5", []),
        (["--timeout", "2.5"], "1.5", ["--timeout", "2.5"]),
        (["--timeout", "0.5", "--ctest-arg=--timeout", "--ctest-arg=6"], None, ["--timeout", "6"]),
    ],
)
def test_ctest_timeout_defaults(cmake_project, monkeypatch, tmp_path, flags, environment, expected):
    calls = []

    def test_cmake(*args, **kwargs):
        calls.append(kwargs["ctest_args"])
        return BuildResult(True, output=tmp_path / "build")

    monkeypatch.setattr(cli, "test_cmake", test_cmake)
    if environment is not None:
        monkeypatch.setenv("CLAP_TEST_TIMEOUT", environment)
    assert cli.main(["test", ".", "--offline", "--json", *flags]) == 0
    assert calls == [expected]


def test_interrupted_managed_run_reaps_its_child(monkeypatch, tmp_path):
    class Interrupted:
        def communicate(self, timeout):
            raise KeyboardInterrupt

    child = Interrupted()
    reaped = []
    monkeypatch.setattr(cli.subprocess, "Popen", lambda *a, **kw: child)
    monkeypatch.setattr(cli, "terminate_process_tree", reaped.append)
    with pytest.raises(KeyboardInterrupt):
        cli._execute_test_process(["sample"], None, tmp_path, None, capture=True, timeout=1)
    assert reaped == [child]


@pytest.mark.parametrize(
    "command,value", [("test", "nan"), ("run", "Infinity"), ("test", "-inf"), ("run", "1e999")]
)
def test_nonfinite_runtime_limit_is_a_usage_error(command, value, capsys):
    with pytest.raises(SystemExit) as exc:
        cli._parser().parse_args([command, "--timeout=" + value])
    assert exc.value.code == 2
    assert "finite number of seconds" in capsys.readouterr().err


@pytest.mark.parametrize("value", ["nan", "inf", "1e999"])
def test_nonfinite_environment_does_not_disable_the_default(value, monkeypatch):
    monkeypatch.setenv("CLAP_TEST_TIMEOUT", value)
    args = cli._parser().parse_args(["test"])
    assert cli._execution_timeout_seconds(args) == 300
    assert cli._execution_timeout_seconds(args, test_default=None) is None
