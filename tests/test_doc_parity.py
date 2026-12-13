import json
from html import escape
from pathlib import Path

import pytest


def page(keys, commands):
    data = {
        "answers": {key: {"out": f"output for {key}"} for key in keys},
        "autoplay": [{"cmd": key} for key in commands],
    }
    block = escape(json.dumps(data, indent=1), quote=False)
    return f"<div data-shell><pre data-shell-data hidden>\n{block}\n</pre></div>"


@pytest.fixture
def check(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import check_doc_parity as parity

    monkeypatch.setattr(parity, "DOCS", tmp_path)
    (tmp_path / "ru").mkdir()

    def compare(en, ru):
        (tmp_path / "index.md").write_text(en, encoding="utf-8")
        (tmp_path / "ru" / "index.md").write_text(ru, encoding="utf-8")
        code = parity.main()
        return code, capsys.readouterr().out

    return compare


def test_multiline_shell_answers_are_compared_as_json(check):
    en = page(["help", "clap run"], ["clap run"])
    code, output = check(en, page(["clap run"], ["clap run"]))
    assert code == 1
    assert "missing in ru: help" in output


def test_shell_translates_output_not_commands(check):
    en = page(["help", "clap run"], ["help", "clap run"])
    ru = en.replace("output for", "ответ для")
    assert check(en, ru)[0] == 0
    code, output = check(en, page(["help", "clap run"], ["clap run", "help"]))
    assert code == 1
    assert "autoplay" in output


@pytest.mark.parametrize("broken", [
    "<div data-shell></div>",
    page(["help"], ["clap run"]),
    page(["help"], ["help"]).replace('"out":', '"missing":'),
    page(["help"], ["help"]).replace("output for", "output &quot;for"),
])
def test_broken_shell_fails_even_when_both_pages_match(check, broken):
    code, output = check(broken, broken)
    assert code == 1
    assert "shell" in output


def test_non_shell_fences_do_not_swallow_commands(check):
    examples = "```c\nclap run not-a-command.c\n```\n\n```bash\nclap play snake\n```\n"
    assert check(examples, examples.replace("not-a-command.c", "ignored.c"))[0] == 0
    code, output = check(examples, examples.replace("snake", "plasma"))
    assert code == 1
    assert "clap play snake" in output


def test_repeated_commands_and_powershell_blocks_count(check):
    en = "```powershell\nclap --version\nclap --version\n```\n"
    ru = en.replace("clap --version\n", "", 1)
    code, output = check(en, ru)
    assert code == 1
    assert "missing in ru: clap --version" in output
