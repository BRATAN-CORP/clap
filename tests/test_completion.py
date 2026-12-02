import shlex
import shutil
import subprocess

import pytest

from clap_compiler.cli import _parser, main
from clap_compiler.completion import completion_spec, generate_completion


def test_completion_spec_tracks_commands_options_and_nested_actions():
    spec = completion_spec(_parser())
    assert {
        "build",
        "run",
        "cmake",
        "test",
        "toolchain",
        "completion",
    }.issubset(spec)
    build_flags = {
        flag for option in spec["build"]["options"] for flag in option["flags"]
    }
    assert "--coverage-report" in build_flags
    assert "--object-cache" in build_flags
    assert "--timing" in build_flags
    assert set(spec["toolchain"]["commands"]) == {
        "list",
        "info",
        "verify",
        "prune",
        "delete",
    }
    delete_values = {
        flag
        for option in spec["toolchain"]["commands"]["delete"]["options"]
        if option["takes_value"]
        for flag in option["flags"]
    }
    assert {"--version", "--platform"}.issubset(delete_values)
    assert spec["completion"]["positional_choices"] == ["bash", "zsh", "fish"]


def test_completion_generation_is_deterministic_and_covers_all_shells():
    parser = _parser()
    for shell in ("bash", "zsh", "fish"):
        first = generate_completion(shell, parser)
        second = generate_completion(shell, parser)
        assert first == second
        assert "coverage-report" in first
        assert "toolchain" in first
    assert generate_completion("bash", parser).endswith("complete -F _clap_complete clap\n")
    assert generate_completion("zsh", parser).startswith("#compdef clap\n")
    assert "complete -c clap" in generate_completion("fish", parser)


def test_completion_cli_prints_selected_shell(capsys):
    assert main(["completion", "bash"]) == 0
    output = capsys.readouterr().out
    assert output.startswith("# bash completion for clap")
    assert "--object-cache" in output


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash is unavailable")
def test_generated_bash_completion_runtime_behavior(tmp_path):
    script = tmp_path / "clap.bash"
    script.write_text(generate_completion("bash", _parser()), encoding="utf-8")
    subprocess.run(["bash", "-n", str(script)], check=True)

    def complete(words, cword):
        array = "(" + " ".join(shlex.quote(word) for word in words) + ")"
        command = (
            f"source {shlex.quote(str(script))}; "
            f"COMP_WORDS={array}; COMP_CWORD={cword}; _clap_complete; "
            'printf "%s\\n" "${COMPREPLY[@]}"'
        )
        completed = subprocess.run(
            ["bash", "-c", command],
            check=True,
            capture_output=True,
            text=True,
        )
        return [line for line in completed.stdout.splitlines() if line]

    build_options = complete(["clap", "build", "--"], 2)
    assert "--coverage-report" in build_options
    assert "--object-cache" in build_options
    assert complete(["clap", "tool"], 1) == ["toolchain"]
    assert complete(["clap", "toolchain", ""], 2) == [
        "list",
        "info",
        "verify",
        "prune",
        "delete",
    ]
    assert complete(["clap", "completion", ""], 2) == ["bash", "zsh", "fish"]
    assert complete(["clap", "build", "--compiler", ""], 3) == []
