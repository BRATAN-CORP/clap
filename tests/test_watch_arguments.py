import sys

import pytest

from clap_compiler import cli


def _watch_child(monkeypatch, argv):
    calls = []

    def capture(command, **kwargs):
        calls.append(command)
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_watch_candidates", lambda args, visited: set())
    monkeypatch.setattr(cli.subprocess, "Popen", capture)
    assert cli.main(argv) == 130
    assert len(calls) == 1
    assert calls[0][:3] == [sys.executable, "-m", "clap_compiler"]
    return calls[0][3:]


@pytest.mark.parametrize("action, flag", [("run", "--watch"), ("test", "-w")])
def test_watch_program_arguments(monkeypatch, action, flag):
    tail = ["two words", "--watch", "-w", "--json", "--", "Привет", ""]
    plain = [action, "main.c", "--offline"]
    assert _watch_child(monkeypatch, [*plain, flag, "--", *tail]) == [*plain, "--", *tail]


def test_watch_preserves_build_separator(monkeypatch):
    assert _watch_child(monkeypatch, ["build", "-w", "--", "-w"]) == ["build", "--", "-w"]


@pytest.mark.parametrize(
    ("action", "flag", "remaining"),
    [
        ("run", "--wat", []),
        ("test", "-ww", []),
        ("run", "-wIheaders", ["-Iheaders"]),
        ("test", "-wj2", ["-j2"]),
    ],
)
def test_watch_child_handles_parser_accepted_spellings(monkeypatch, action, flag, remaining):
    assert _watch_child(monkeypatch, [action, "main.c", flag]) == [action, "main.c", *remaining]
