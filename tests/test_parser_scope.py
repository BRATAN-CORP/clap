from pathlib import Path

import pytest

from clap_compiler import cli


@pytest.fixture
def roots(monkeypatch):
    constructed = []
    original = cli._ClapArgumentParser.__init__

    def observe(self, *args, **kwargs):
        original(self, *args, **kwargs)
        if self.prog == "clap":
            constructed.append(self)

    monkeypatch.setattr(cli._ClapArgumentParser, "__init__", observe)
    return constructed


def test_parser_reused_for_nested_distribution_builds(tmp_path, roots):
    (tmp_path / "main.c").write_text("int main(void){return 0;}\n")
    (tmp_path / "clap.toml").write_text(
        '[project]\nname="suite"\nsources=["main.c"]\n'
        '[[targets]]\nname="first"\n[[targets]]\nname="second"\n'
    )
    assert cli.main(["dist", str(tmp_path), "--profile", "linux-x86_64-musl"]) == 0
    assert (tmp_path / "dist/suite-0.1.0-linux-x86_64-musl.tar.gz").is_file()
    assert len(roots) == 1


def test_parser_nested_builds_have_private_lists(tmp_path, roots, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.c").touch()
    values = []

    def build(args, program_args, *rest, **kwargs):
        values.append((args.files.copy(), args.define.copy()))
        args.files.clear()
        args.define.append("PRIVATE")
        return 0

    def install(args):
        for extra in ([], ["-D", "EXPLICIT"], []):
            assert cli.main(["build", "main.c", *extra]) == 0
        return 0

    monkeypatch.setattr(cli, "_build_or_run", build)
    monkeypatch.setattr(cli, "_install", install)
    assert cli.main(["install"]) == 0
    expected = [Path("main.c")]
    assert values == [(expected, []), (expected, ["EXPLICIT"]), (expected, [])]
    assert len(roots) == 1


def test_parser_completion_and_errors_end_their_scope(roots, capsys):
    assert cli.main(["completion", "bash"]) == 0
    assert "clap" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exc:
        cli.main(["build", "--releasex"])
    assert exc.value.code == 2
    assert "--release" in capsys.readouterr().err
    assert cli.main(["targets", "--json"]) == 0
    assert len(roots) == 3
    assert len({id(root) for root in roots}) == 3


def test_parser_introspection_does_not_share_mutable_state():
    assert cli._parser() is not cli._parser()


def test_parser_recursive_scope_is_local_to_this_thread(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    def install(args):
        parent = cli._parser()
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(cli._parser).result(timeout=10) is not parent
        assert cli._parser() is parent
        return 0

    monkeypatch.setattr(cli, "_install", install)
    assert cli.main(["install"]) == 0
