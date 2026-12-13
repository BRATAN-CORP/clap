"""Usage errors must keep the machine-readable contract before a build starts."""

import json

import pytest

from clap_compiler.cli import main


@pytest.mark.parametrize(("argv", "expected"), [
    (["build", "main.c", "--santiize", "undefined", "--json"], "did you mean --sanitize?"),
    (["run", "--profile", "windows", "--json"], "windows-x86_64"),
    (["test", "--json", "--timeout", "never"], "never"),
    (["toolchain", "verifyy", "--json"], "verifyy"),
    (["toolchain", "delete", "--json", "--platform"], "--platform"),
    (["buid", "--json"], "buid"),
])
def test_json_usage_errors(argv, expected, capsys):
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert output.err == ""
    report = json.loads(output.out)
    assert report["success"] is False
    assert expected in report["error"]
    assert "usage:" not in report["error"]


@pytest.mark.parametrize("command", ["run", "test", "build"])
def test_json_after_separator_is_not_a_clap_flag(command, capsys):
    with pytest.raises(SystemExit) as exc:
        main([command, "--santiize", "--", "--json"])
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "usage:" in output.err
    assert "--santiize" in output.err
