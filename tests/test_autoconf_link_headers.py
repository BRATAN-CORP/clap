"""Literal link tests must keep the declaration that names the exported symbol."""

import pytest

from clap_compiler import cli, configure
from clap_compiler.project import load_project


LADDER = """
LIBS="$OLD_LIBS -llanswer"
AC_LINK_IFELSE([AC_LANG_PROGRAM([
    #include <sys/types.h>
    # include <compat/alias-api.h>
    #include <sys/types.h>
], [clap_alias_public();])], [found=yes], [found=no])
AC_DEFINE([HAVE_CLAP_ALIAS_PUBLIC], [1])
"""


def test_link_ladder_preserves_headers_in_order_and_leading_l():
    check, = configure.parse_configure_ac(LADDER)["checks"]
    assert check["link"] == ["lanswer"]
    assert check["headers"] == ["sys/types.h", "compat/alias-api.h"]


def test_link_ladder_ignores_nonliteral_includes():
    text = LADDER.replace(
        "# include <compat/alias-api.h>",
        '#include GENERATED\n#include <$HEADER>\n#include "local.h"',
    )
    check, = configure.parse_configure_ac(text)["checks"]
    assert check["headers"] == ["sys/types.h"]


@pytest.mark.parametrize("with_header", [False, True])
def test_adopt_keeps_one_declared_alias_check(tmp_path, monkeypatch, with_header):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "configure.ac").write_text(LADDER)
    if with_header:
        (tmp_path / "config.h.in").write_text("#undef HAVE_CLAP_ALIAS_PUBLIC\n")
    assert cli.main(["init", "--adopt", "."]) == 0
    check, = load_project(tmp_path).checks
    assert check["subject"] == "clap_alias_public"
    assert check["var"] == "HAVE_CLAP_ALIAS_PUBLIC"
    assert check["link"] == ["lanswer"]
    assert check["headers"] == ["sys/types.h", "compat/alias-api.h"]
    assert check["define"] is not with_header


def test_template_guess_does_not_drop_explicit_library(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "configure.ac").write_text("AC_CHECK_LIB(util, forkpty)\n")
    (tmp_path / "config.h.in").write_text("#undef HAVE_FORKPTY\n")
    assert cli.main(["init", "--adopt", "."]) == 0
    check, = load_project(tmp_path).checks
    assert check["var"] == "HAVE_FORKPTY"
    assert check["link"] == ["util"]
    assert not check["define"]
