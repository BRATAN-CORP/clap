import json
import xml.etree.ElementTree as ET

import pytest

from clap_compiler import cli
from clap_compiler.models import BuildResult, Toolchain


def test_junit_escapes_xml_controls_without_losing_valid_text(tmp_path):
    output = "☀ café <&>\tline\n\x1b[32mgreen\x1b[0m\x00after"
    case = {
        "name": "case\u000b1",
        "success": False,
        "error": "failed\x07",
        "stdout": output,
        "stderr": "detail\ud800\ufffe\uffff",
    }
    path = cli._write_junit_xml_cases(tmp_path / "report.xml", [case])
    test = ET.parse(path).find("testcase")
    assert test.get("name") == r"case\u000b1"
    assert test.find("failure").get("message") == r"failed\u0007"
    assert test.findtext("failure") == r"detail\ud800\ufffe\uffff"
    assert test.findtext("system-err") == test.findtext("failure")
    assert test.findtext("system-out") == (
        "☀ café <&>\tline\n" + r"\u001b[32mgreen\u001b[0m\u0000after"
    )
    assert case["stdout"] == output


@pytest.fixture
def browser_report(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "clap.toml").write_text(
        '[project]\nsources=["main.c"]\ntarget="wasm32-freestanding"\n'
    )
    (tmp_path / "main.c").touch()
    (tmp_path / "test_module.c").touch()
    compiler = Toolchain("zig", "zig")
    monkeypatch.setattr(cli, "discover", lambda *args, **kwargs: (compiler, None))
    monkeypatch.setattr(cli, "_find_headless_browser", lambda: "chromium")
    monkeypatch.setattr(
        cli, "build", lambda sources, output, *a, **k: BuildResult(True, output=output)
    )

    def run(success, lines, *, blocked=False):
        monkeypatch.setattr(cli, "_run_browser_tests", lambda *args: (success, lines))
        report = tmp_path / "web.xml"
        if blocked:
            report.mkdir()
        status = cli.main(["test", "--json", "--junit-xml", str(report)])
        data = json.loads(capsys.readouterr().out)
        return status, data, report

    return run


def test_junit_browser_verdicts_share_json_counts_and_logs(browser_report):
    raw = "\x1b[31mred\x00end"
    status, data, path = browser_report(
        False,
        ["PASS test_one", "FAIL rc=7 test_two", "LOG test_two " + raw.encode().hex()],
    )
    assert status == 1 and not data["success"]
    assert data["junit_xml"] == str(path)
    assert data["tests"][1]["stdout"].endswith(raw)
    suite = ET.parse(path).getroot()
    assert [case.get("name") for case in suite] == [
        case["name"] for case in data["tests"]
    ]
    assert suite.get("tests") == str(data["total"]) == "2"
    assert suite.get("failures") == str(data["failed"]) == "1"
    assert suite[1].findtext("system-out").endswith(r"\u001b[31mred\u0000end")


@pytest.mark.parametrize("line", ["NO_TESTS", "HARNESS_ERROR module failed", None])
def test_junit_browser_harness_failure_is_a_failed_json_case(browser_report, line):
    status, data, path = browser_report(False, [line] if line else [])
    line = line or "NO_TESTS"
    assert status == 1 and not data["success"]
    assert data["total"] == data["failed"] == 1 and data["passed"] == 0
    assert data["error"] == line
    test = ET.parse(path).find("testcase")
    assert test.get("name") == data["tests"][0]["name"] == "browser_harness"
    assert test.find("failure").get("message") == line


def test_junit_browser_report_write_failure_is_machine_readable(browser_report):
    status, data, path = browser_report(True, ["PASS test_one"], blocked=True)
    assert status == 1 and not data["success"]
    assert "JUnit XML" in data["error"] and data["junit_xml"] is None
    assert data["passed"] == 1 and data["failed"] == 0
    assert path.is_dir()
