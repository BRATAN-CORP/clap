"""Adoption must not let the checkout location or CMake output drive discovery."""

import pytest

from clap_compiler import cli


def adopt(root):
    assert cli.main(["init", "--adopt", str(root)]) == 0
    return cli.tomllib.loads((root / "clap.toml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("checkout", ["vendor/tool", "build", "scripts/example-app"])
@pytest.mark.parametrize("cmake", [False, True])
def test_header_discovery_is_relative_to_the_project(tmp_path, checkout, cmake):
    root = tmp_path / checkout
    (root / "lib").mkdir(parents=True)
    (root / "lib/value.h").write_text("#define VALUE 42\n")
    (root / "main.c").write_text('#include "value.h"\nint main(void) { return VALUE; }\n')
    if cmake:
        (root / "CMakeLists.txt").write_text("add_executable(tool main.c)\n")

    doc = adopt(root)
    assert ("targets" in doc) is cmake
    assert doc["project"]["includes"] == ["lib"]


def test_cmake_cache_above_project_is_irrelevant(tmp_path):
    (tmp_path / "CMakeCache.txt").touch()
    root = tmp_path / "component"
    root.mkdir()
    (root / "core.c").write_text("int answer(void) { return 42; }\n")
    (root / "CMakeLists.txt").write_text("add_library(core STATIC core.c)\n")

    assert adopt(root)["targets"][0]["sources"] == ["core.c"]


@pytest.mark.parametrize("depth", [0, 1, 2, 5])
def test_cached_build_is_not_an_authoritative_cmake_project(tmp_path, depth):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    build = tmp_path / "cmake-out"
    nested = build.joinpath(*[f"child{n}" for n in range(depth)])
    nested.mkdir(parents=True)
    (build / "CMakeCache.txt").touch()
    (nested / "CMakeLists.txt").write_text("add_executable(noise extra.c)\n")
    (nested / "extra.c").write_text("int main(void) { return 1; }\n")
    (nested / "config.h.in").write_text("#define VERSION @VERSION@\n")

    doc = adopt(tmp_path)
    assert "targets" not in doc and "configure" not in doc
    assert doc["project"]["sources"] == ["main.c"]


def test_preserve_shipped_build_cmake_but_skip_nested_output(tmp_path):
    (tmp_path / "core.c").write_text("int answer(void) { return 42; }\n")
    cmake = tmp_path / "build/cmake"
    cmake.mkdir(parents=True)
    (cmake / "CMakeLists.txt").write_text("add_library(core STATIC ../../core.c)\n")
    cache = tmp_path / "build/release"
    nested = cache / "generated/subdir"
    nested.mkdir(parents=True)
    (cache / "CMakeCache.txt").touch()
    (nested / "CMakeLists.txt").write_text("add_library(stale STATIC stale.c)\n")
    (nested / "stale.c").write_text("int stale;\n")

    target, = adopt(tmp_path)["targets"]
    assert target["name"] == "core" and target["sources"] == ["core.c"]


def test_dont_translate_a_preexisting_in_source_cache(tmp_path):
    (tmp_path / "CMakeCache.txt").touch()
    (tmp_path / "CMakeLists.txt").write_text("add_library(core STATIC core.c)\n")
    (tmp_path / "core.c").write_text("int answer(void) { return 42; }\n")

    assert "targets" not in adopt(tmp_path)


def test_cached_cmake_modules_do_not_supply_probes(tmp_path):
    (tmp_path / "core.c").write_text("int answer(void) { return 42; }\n")
    (tmp_path / "CMakeLists.txt").write_text("add_library(core STATIC core.c)\n")
    cache = tmp_path / "cmake-out"
    nested = cache / "generated/subdir"
    nested.mkdir(parents=True)
    (cache / "CMakeCache.txt").touch()
    (nested / "old.cmake").write_text('check_include_file("stdio.h" CACHED_PROBE)\n')

    doc = adopt(tmp_path)
    assert doc["targets"][0]["sources"] == ["core.c"]
    assert not any(check["var"] == "CACHED_PROBE" for check in doc.get("check", []))


def test_inventory_keeps_source_order_and_cmake_only_directories(tmp_path):
    from clap_compiler.adoption import scan_adoption_tree

    for folder in ("lib", "build/cmake", ".git", "vendor"):
        (tmp_path / folder).mkdir(parents=True)
    for name in ("b.c", "a.cpp", "a.c", "asm.s", "startup.S", "lib/a.cc", "lib/a.cxx"):
        (tmp_path / name).touch()
    for folder in ("build/cmake", "vendor", ".git"):
        for name in ("input.c", "probe.cmake", "CMakeLists.txt"):
            (tmp_path / folder / name).touch()

    files = scan_adoption_tree(tmp_path)
    assert [p.name for p in files.sources] == ["a.c", "b.c", "a.cpp", "a.cc", "a.cxx", "asm.s", "startup.S"]
    assert files.cmake_files == [tmp_path / "build/cmake/CMakeLists.txt"]
    assert files.cmake_modules == [tmp_path / "build/cmake/probe.cmake"]


def test_foreign_platform_sdk_units_drop_out(tmp_path):
    from clap_compiler.adoption import scan_adoption_tree

    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "portal.c").write_text('#include <emscripten.h>\n#include "x.h"\nint web(void) { return 1; }\n')
    (tmp_path / "core.c").write_text("int core(void) { return 2; }\n")
    # guarded mentions are compatibility sections, not platform bindings —
    # the unit compiles on every host and stays.
    (tmp_path / "portable.c").write_text('#ifdef __EMSCRIPTEN__\n#include <emscripten.h>\n#endif\nint portable(void) { return 3; }\n')

    names = [p.name for p in scan_adoption_tree(tmp_path).sources]
    assert "portal.c" not in names
    assert "core.c" in names
    assert "portable.c" in names


def test_foreign_arch_assembly_drops_on_x86(tmp_path):
    import platform

    from clap_compiler.adoption import scan_adoption_tree

    (tmp_path / "tramp.S").write_text(".syntax unified\n.thumb\n.globl tramp\ntramp:\n")
    (tmp_path / "core.c").write_text("int core(void) { return 2; }\n")

    names = [p.name for p in scan_adoption_tree(tmp_path).sources]
    if platform.machine().lower().startswith(("arm", "aarch64")):
        assert "tramp.S" in names
    else:
        assert "tramp.S" not in names
    assert "core.c" in names


def test_dir_shaped_include_anchors_at_prefix_root(tmp_path):
    from clap_compiler.cli import _derive_include_dirs

    src = tmp_path / "src"
    (src / "common").mkdir(parents=True)
    (src / "common" / "cs_dbg.h").write_text("/* hdr */\n")
    (src / "common" / "cs_dbg.c").write_text('#include "common/cs_dbg.h"\nint dbg(void) { return 1; }\n')

    include_dirs = _derive_include_dirs(tmp_path, ["src/common/cs_dbg.c"], {"cs_dbg.h": "src/common"})
    assert "src" in include_dirs
    assert "src/common" not in include_dirs


def test_decorated_main_composes_library_and_executable(tmp_path):
    # a calling-convention decorator between type and name — sqlite's
    # int SQLITE_CDECL main( — marks the harness exactly like the plain
    # spelling. library-plus-cli trees compose both products: the static
    # library stays free of entry points and the harness links it as its
    # own executable target, instead of the unit dropping out entirely.
    (tmp_path / "tool.c").write_text("int SQLITE_CDECL main(int argc, char **argv) { return 0; }\n")
    (tmp_path / "engine.c").write_text("int engine(void) { return 42; }\n")

    doc = adopt(tmp_path)
    targets = {t["name"]: t for t in doc["targets"]}
    lib = targets[tmp_path.name]
    assert lib.get("artifact") == "static"
    assert lib["sources"] == ["engine.c"]
    assert targets["tool"]["sources"] == ["tool.c"]
    assert targets["tool"]["link"] == [tmp_path.name]


def test_conditional_main_does_not_convict_carrier(tmp_path):
    (tmp_path / "engine.c").write_text("#ifdef TESTHARNESS\nint main(void) { return 0; }\n#endif\nint engine(void) { return 42; }\n")

    doc = adopt(tmp_path)
    assert doc["project"].get("artifact") == "static"


def test_self_defined_truthy_macro_main_convicts_carrier(tmp_path):
    # sqlite's shell.c shape: the entry point sits inside #if X where X is a
    # macro the file itself defines truthy on this host — textually
    # conditional, statically decidable, an entry point in every real build.
    (tmp_path / "shell.c").write_text(
        "#ifndef WRAPPER\n#  if (defined(_WIN32) || defined(WIN32))\n#    define WRAPPER (0)\n#  else\n#    define WRAPPER (1)\n#  endif\n#endif\n"
        "#if WRAPPER\nint SQLITE_CDECL main(int argc, char **argv) { (void)argc; (void)argv; return 0; }\n#endif\n"
    )
    (tmp_path / "engine.c").write_text("int engine(void) { return 42; }\n")

    doc = adopt(tmp_path)
    targets = {t["name"]: t for t in doc["targets"]}
    assert "shell" in targets
    assert targets["shell"]["sources"] == ["shell.c"]


def test_dead_macro_main_stays_library(tmp_path):
    # the inverse conviction: a main inside a statically false conditional is
    # dead code on this host and never disqualifies the library unit.
    (tmp_path / "core.c").write_text(
        "#if defined(_WIN32)\nint main(void) { return 0; }\n#endif\nint engine(void) { return 42; }\n"
    )

    doc = adopt(tmp_path)
    assert doc["project"].get("artifact") == "static"

def test_multiple_main_carriers_compose_library_and_executables(tmp_path):
    """lua is the canonical shape: lua.c beside luac.c. dropping every harness
    but one loses the compiler — every carrier composes as its own executable
    over the shared library instead."""
    (tmp_path / "lib.c").write_text("int answer(void) { return 42; }\n")
    (tmp_path / "tool.c").write_text("int answer(void);\nint main(void) { return answer() != 42; }\n")
    (tmp_path / "toolc.c").write_text("int answer(void);\nint main(void) { return answer() != 42; }\n")
    doc = adopt(tmp_path)
    targets = {t["name"]: t for t in doc["targets"]}
    lib = targets[doc["project"]["name"]]
    assert lib["artifact"] == "static"
    assert "lib.c" in lib["sources"]
    assert "tool.c" not in lib["sources"] and "toolc.c" not in lib["sources"]
    assert targets["tool"]["sources"] == ["tool.c"]
    assert targets["toolc"]["sources"] == ["toolc.c"]
    assert targets["tool"]["link"] == [doc["project"]["name"]]
    assert targets["toolc"]["link"] == [doc["project"]["name"]]

def test_foreign_dependent_carrier_does_not_compose(tmp_path):
    """htop's pcp-htop.c is the canonical shape: an alternate build flavour
    whose unconditional includes name a platform binding the host lacks. it
    is not a tool this tree can ship here — only the self-sufficient carrier
    composes."""
    (tmp_path / "lib.c").write_text("int answer(void) { return 42; }\n")
    (tmp_path / "tool.c").write_text('#include "libx.h"\nint main(void) { return 0; }\n')
    (tmp_path / "libx.h").write_text("int answer(void);\n")
    (tmp_path / "altflavour.c").write_text('#include <pcp/pmapi.h>\nint main(void) { return 0; }\n')
    doc = adopt(tmp_path)
    targets = {t["name"]: t for t in doc["targets"]}
    assert "tool" in targets
    assert "altflavour" not in targets

def test_carrier_only_include_dir_is_derived(tmp_path):
    """redis-cli.c is the canonical shape: the only consumer of deps/linenoise
    is the carrier itself, and composition excludes carriers from the library
    sources. the include set is project-global, so carrier includes must feed
    derivation exactly like library units do."""
    (tmp_path / "deps" / "linenoise").mkdir(parents=True)
    (tmp_path / "deps" / "linenoise" / "linenoise.h").write_text("void ln(void);\n")
    (tmp_path / "deps" / "linenoise" / "linenoise.c").write_text("void ln(void) {}\n")
    (tmp_path / "lib.c").write_text("int answer(void) { return 42; }\n")
    (tmp_path / "server.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "cli.c").write_text('#include "linenoise.h"\nint main(void) { return 0; }\n')
    doc = adopt(tmp_path)
    includes = doc.get("includes") or doc.get("project", {}).get("includes") or []
    assert any("linenoise" in entry for entry in includes), doc

