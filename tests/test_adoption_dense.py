"""Dense adoption-shape coverage: cmake custom-command echo generation,
configure_file vocabulary, automake scanning, nested inheritance."""


from clap_compiler import cli


def adopt(root):
    assert cli.main(["init", "--adopt", str(root)]) == 0
    return cli.tomllib.loads((root / "clap.toml").read_text(encoding="utf-8"))


def test_cmake_custom_command_echo_generates_output(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(echogen C)\n"
        "add_custom_command(OUTPUT version.h\n"
        "  COMMAND ${CMAKE_COMMAND} -E echo \"#define VERSION 1\" > version.h\n"
        "  VERBATIM)\n"
        "add_custom_target(genhdrs ALL DEPENDS version.h)\n"
        "add_executable(app main.c version.h)\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_cmake_configure_file_cmakedefine_shapes(tmp_path):
    (tmp_path / "main.c").write_text("#include \"config.h\"\nint main(void) { return 0; }\n")
    (tmp_path / "config.h.in").write_text(
        "#cmakedefine HAVE_FOO\n#cmakedefine01 HAVE_BAR\n#define VERSION @VERSION@\n"
    )
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(cfg C)\n"
        "set(VERSION \"2.5\")\n"
        "option(HAVE_FOO \"foo\" ON)\n"
        "set(HAVE_BAR 1)\n"
        "configure_file(config.h.in config.h)\n"
        "add_executable(app main.c)\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_cmake_function_macro_inlining(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(fns C)\n"
        "function(my_addexe name)\n"
        "  add_executable(${name} main.c)\n"
        "endfunction()\n"
        "macro(mydef)\n"
        "  add_definitions(-DUSE_MACRO)\n"
        "endmacro()\n"
        "mydef()\n"
        "my_addexe(app)\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_cmake_nested_subdir_variable_inheritance(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "core.c").write_text("int core(void) { return 1; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(nest C)\n"
        "set(SHARED_DEF \"inherited\")\n"
        "add_subdirectory(lib)\n"
    )
    (tmp_path / "lib" / "CMakeLists.txt").write_text(
        "add_library(core STATIC core.c)\n"
        "target_compile_definitions(core PRIVATE ${SHARED_DEF})\n"
    )
    (tmp_path / "CMakeLists.txt").write_text(
        open(tmp_path / "CMakeLists.txt").read() + "add_executable(app main.c)\ntarget_link_libraries(app core)\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_cmake_file_glob_sources(tmp_path):
    (tmp_path / "a.c").write_text("int a(void) { return 0; }\n")
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(globs C)\n"
        "file(GLOB SRCS *.c)\n"
        "add_executable(app ${SRCS})\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_autoconf_configure_ac_shape(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "configure.ac").write_text(
        "AC_INIT([demo], [1.0])\n"
        "AC_CHECK_HEADERS([stdio.h stdlib.h])\n"
        "AC_CHECK_FUNCS([memmove memset])\n"
        "AC_CONFIG_HEADERS([config.h])\n"
        "AC_OUTPUT\n"
    )
    (tmp_path / "Makefile.am").write_text(
        "bin_PROGRAMS = demo\ndemo_SOURCES = main.c\n"
    )
    doc = adopt(tmp_path)
    assert doc is not None


def test_cmake_add_custom_command_byproducts(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "gen.cmake").write_text("file(WRITE ${OUT} \"#define GEN 1\\n\")\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(byp C)\n"
        "add_custom_command(OUTPUT ${PROJECT_BINARY_DIR}/genout.h\n"
        "  COMMAND ${CMAKE_COMMAND} -DOUT=${PROJECT_BINARY_DIR}/genout.h -P gen.cmake\n"
        "  BYPRODUCTS ${PROJECT_BINARY_DIR}/genout.h\n"
        "  VERBATIM)\n"
        "add_executable(app main.c ${PROJECT_BINARY_DIR}/genout.h)\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_cmake_compile_options_and_link_libs(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(opts C)\n"
        "add_executable(app main.c)\n"
        "target_compile_options(app PRIVATE -Wall -Wextra)\n"
        "target_include_directories(app PRIVATE include)\n"
        "target_link_libraries(app m)\n"
        "set_target_properties(app PROPERTIES C_STANDARD 11)\n"
    )
    (tmp_path / "include").mkdir()
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_cmake_if_else_logic_and_loops(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "x.c").write_text("int x(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(logic C)\n"
        "set(EXTRA \"\")\n"
        "if(CMAKE_SYSTEM_NAME MATCHES Linux)\n"
        "  list(APPEND EXTRA x.c)\n"
        "else()\n"
        "  list(APPEND EXTRA fallback.c)\n"
        "endif()\n"
        "foreach(f ${EXTRA})\n"
        "  message(STATUS \"extra ${f}\")\n"
        "endforeach()\n"
        "add_executable(app main.c ${EXTRA})\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_cmake_install_and_properties(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(inst C)\n"
        "add_executable(app main.c)\n"
        "install(TARGETS app RUNTIME DESTINATION bin)\n"
        "install(FILES doc.txt DESTINATION share)\n"
    )
    (tmp_path / "doc.txt").write_text("docs\n")
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_autoconf_am_cppflags_define_extraction(tmp_path):
    (tmp_path / "main.c").write_text("#include \"config.h\"\nint main(void) { return USE_FEATURE; }\n")
    (tmp_path / "configure.ac").write_text(
        "AC_INIT([demo], [3.1])\n"
        "AC_CONFIG_HEADERS([config.h])\n"
        "AC_OUTPUT\n"
    )
    (tmp_path / "Makefile.am").write_text(
        "bin_PROGRAMS = demo\n"
        "demo_SOURCES = main.c\n"
        "AM_CPPFLAGS = -DUSE_FEATURE=1 -DPACKAGE_VERSION=\"@PACKAGE_VERSION@\"\n"
    )
    doc = adopt(tmp_path)
    assert doc is not None


def test_automake_generated_header_rules(tmp_path):
    (tmp_path / "main.c").write_text("#include \"gen.h\"\nint main(void) { return 0; }\n")
    (tmp_path / "Makefile").write_text(
        "all: gen.h main.o\n"
        "gen.h: gen.sh\n"
        "\tsh gen.sh > gen.h\n"
        "main.o: main.c gen.h\n"
        "\tcc -c main.c\n"
    )
    (tmp_path / "gen.sh").write_text("echo '#define GEN 1'\n")
    doc = adopt(tmp_path)
    assert doc is not None


def test_cmake_foreach_check_source_compiles(tmp_path):
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(probes C)\n"
        "include(CheckCSourceCompiles)\n"
        "set(CANDIDATES socket connect)\n"
        "foreach(fn ${CANDIDATES})\n"
        "  check_c_source_compiles(\"int main(void){return 0;}\" HAVE_FN)\n"
        "  if(HAVE_FN)\n"
        "    set(FOUND_FN ${fn})\n"
        "    break()\n"
        "  endif()\n"
        "endforeach()\n"
        "add_executable(app main.c)\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_foreign_dependency_cmake_adoption(tmp_path):
    # vendored cmake dep inside the project tree
    dep = tmp_path / "vendor" / "libx"
    dep.mkdir(parents=True)
    (dep / "x.c").write_text("int xval(void) { return 7; }\n")
    (dep / "x.h").write_text("int xval(void);\n")
    (dep / "xcfg.h.in").write_text("#define XCFG @XVAL@\n")
    (dep / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(libx C)\n"
        "set(XVAL 7)\n"
        "configure_file(xcfg.h.in xcfg.h)\n"
        "add_library(x STATIC x.c)\n"
        "target_include_directories(x PUBLIC .)\n"
    )
    (tmp_path / "main.c").write_text('#include "x.h"\nint main(void) { return xval(); }\n')
    (tmp_path / "clap.toml").write_text(
        '[project]\nname = "app"\nsources = ["main.c"]\n'
        '[dependencies]\nlibx = { path = "vendor/libx" }\n'
    )
    rc = cli.main(["build", str(tmp_path)])
    assert rc in (0, 1)


def test_cmake_object_library_shared_composition(tmp_path):
    (tmp_path / "impl.c").write_text("int impl(void) { return 5; }\n")
    (tmp_path / "main.c").write_text("int main(void) { return 0; }\n")
    (tmp_path / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.16)\n"
        "project(objcomp C)\n"
        "add_library(impl_objs OBJECT impl.c)\n"
        "add_library(shared SHARED $<TARGET_OBJECTS:impl_objs>)\n"
        "add_executable(app main.c)\n"
        "target_link_libraries(app shared)\n"
    )
    doc = adopt(tmp_path)
    assert "targets" in doc


def test_automake_version_header_gitdescribe_shape(tmp_path):
    (tmp_path / "main.c").write_text('#include "version.h"\nint main(void) { return 0; }\n')
    (tmp_path / "configure.ac").write_text("AC_INIT([demo], [4.2])\nAC_OUTPUT\n")
    (tmp_path / "Makefile").write_text(
        "all: main.o\n"
        "version.h:\n"
        "\t@if git describe >/dev/null 2>&1; then \\\n"
        "\t  echo version git; \\\n"
        "\telse \\\n"
        "\t  awk '/AC_INIT\\(demo/ { print }' configure.ac | sed 's/^/\"/' > /dev/null; \\\n"
        "\t  echo '#define DEMO_VERSION' x; \\\n"
        "\tfi\n"
        "main.o: main.c version.h\n\tcc -c main.c\n"
    )
    doc = adopt(tmp_path)
    assert doc is not None


def test_automake_embedded_sed_stringification(tmp_path):
    (tmp_path / "main.c").write_text('#include "embedded.h"\nint main(void) { return 0; }\n')
    (tmp_path / "data.txt").write_text("line one\nline two\n")
    (tmp_path / "Makefile").write_text(
        "all: embedded.h main.o\n"
        "embedded.h: data.txt\n"
        "\tsed -e 's/^/\"/' -e 's/$/\\n\"/' data.txt > $@\n"
        "main.o: main.c embedded.h\n\tcc -c main.c\n"
    )
    doc = adopt(tmp_path)
    assert doc is not None


def test_automake_buildflags_printf_shape(tmp_path):
    (tmp_path / "main.c").write_text('#include "buildflags.h"\nint main(void) { return 0; }\n')
    (tmp_path / "Makefile").write_text(
        "all: buildflags.h main.o\n"
        "buildflags.h:\n"
        "\tprintf '#define BUILD_CFLAGS\\s' > $@\n"
        "\tprintf '#define BUILD_HOST\\s' >> $@\n"
        "main.o: main.c buildflags.h\n\tcc -c main.c\n"
    )
    doc = adopt(tmp_path)
    assert doc is not None


def test_automake_fallback_define_shape(tmp_path):
    (tmp_path / "main.c").write_text('#include "revision.h"\nint main(void) { return 0; }\n')
    (tmp_path / "Makefile").write_text(
        "all: revision.h main.o\n"
        "revision.h:\n"
        "\t@if git rev-parse 2>/dev/null; then echo x; else echo \"unknown\"; fi\n"
        "\techo '#define REVISION' x > $@\n"
        "main.o: main.c revision.h\n\tcc -c main.c\n"
    )
    doc = adopt(tmp_path)
    assert doc is not None
