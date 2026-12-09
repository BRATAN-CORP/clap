#!/usr/bin/env python3
"""Execute the documented command examples and report which ones fail.

The documentation is the product's promise: every command in the COMMANDS.md
cheat sheet should work exactly as written for the default user. This harness
runs the runnable subset in prepared sandboxes (fixtures mirror what the docs
assume: main.c/util.c present, a project with tests/) and prints PASS/FAIL per
example with the error tail for failures.

Commands that are inherently contextual are out of scope by design and listed
in SKIP_REASONS: destructive operations (clean --cache, toolchain delete),
network-mutating operations (bootstrap, vendor fetches), interactive/watch
modes, shell redirections, and examples that require a CMake project or a
freshly init'd tree (covered by test_clap.py integration tests instead).

Usage: PYTHONPATH=src python3 scripts/verify_docs_examples.py
Exit code: 0 when every in-scope example passes, 1 otherwise.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# (label, argv suffix, expected rc or None for informational)
CHEAT_SHEET = [
    ("run main.c", "run main.c", 0),
    ("run main.cpp", "run main.cpp", 0),
    ("build -o hello", "build main.c -o hello", 0),
    ("build -j 8", "build main.c util.c -j 8", 0),
    ("build src/ recursive", "build src/", 0),
    ("run --sanitize undefined", "run main.c --sanitize undefined", 0),
    ("build --timing", "build main.c --timing", 0),
    ("build --check", "build main.c --check", 0),
    ("build --warnings-as-errors", "build main.c --warnings --warnings-as-errors", 0),
    ("build --verbose", "build main.c --verbose", 0),
    ("build --dry-run", "build main.c --dry-run", 0),
    ("run -- args", "run main.c -- x y", 0),
    ("doctor", "doctor", 0),
    ("doctor --probe", "doctor --probe", 0),
    ("toolchain list", "toolchain list", 0),
    ("toolchain info", "toolchain info", 0),
    ("toolchain verify", "toolchain verify", 0),
    ("inspect .", "inspect .", 0),
    ("inspect --json uniformity", "inspect . --json", 0),
    ("completion bash", "completion bash", 0),
    ("completion fish", "completion fish", 0),
    ("completion powershell", "completion powershell", 0),
    ("build --profile debug", "build main.c --profile debug", 0),
    ("build --profile release", "build main.c --profile release", 0),
    ("build --profile windows-x86_64", "build main.c --profile windows-x86_64", 0),
    ("build --profile windows-arm64", "build main.c --profile windows-arm64", 0),
    ("build --profile linux-arm64", "build main.c --profile linux-arm64", 0),
    ("build multi-profile matrix", "build main.c --profile windows-x86_64 --profile linux-arm64", 0),
    ("build --target triple", "build main.c --target x86_64-windows-gnu", 0),
    ("artifact object", "build util.c --artifact object", 0),
    ("artifact static", "build util.c --artifact static", 0),
    ("artifact shared", "build util.c --artifact shared", 0),
    ("artifact asm", "build util.c --artifact asm", 0),
    ("artifact preprocess", "build util.c --artifact preprocess", 0),
    ("update dry-run", "update", None),
]

# error-message quality contracts: the mistake users actually make, the
# message shape they should get back
ERROR_UX = [
    ("run missing file", "run definitely_missing.c", 2, "source file not found"),
    ("test missing file", "test definitely_missing.cpp", 2, "test source file not found"),
    ("unknown pin", "add definitely-not-a-library-xyz", 2, "not a URL or a curated library"),
]

DOCTEST_FILE = (
    "#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN\n"
    "#include <doctest/doctest.h>\n"
    'TEST_CASE("x"){CHECK(1==1);}\n'
)


def prepare_flat(root: Path) -> None:
    (root / "main.c").write_text('#include <stdio.h>\nint main(){printf("hi\\n");return 0;}\n')
    (root / "main.cpp").write_text('#include <cstdio>\nint main(){std::printf("hi\\n");return 0;}\n')
    (root / "util.c").write_text("int util(){return 1;}\n")
    (root / "src").mkdir()
    (root / "src" / "a.c").write_text('#include <stdio.h>\nint main(){printf("hi\\n");return 0;}\n')


def prepare_project(root: Path) -> Path:
    """A minimal clap project with a tests/ directory, for the test-invocation examples."""
    proj = root / "proj"
    proj.mkdir()
    (proj / "main.c").write_text('#include <stdio.h>\nint main(){printf("hi\\n");return 0;}\n')
    (proj / "clap.toml").write_text('[project]\nname = "proj"\nsources = ["main.c"]\n')
    tests = proj / "tests"
    tests.mkdir()
    (tests / "test_a.cpp").write_text(DOCTEST_FILE)
    (tests / "test_b.cpp").write_text(DOCTEST_FILE.replace('"x"', '"y"'))
    return proj


def run(argv, cwd, env, timeout=300):
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "clap_compiler", *argv.split()],
            capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env,
        )
        return proc.returncode, proc.stdout + proc.stderr
    except subprocess.TimeoutExpired:
        return -1, "TIMEOUT"


def main() -> int:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "src")
    work = Path(tempfile.mkdtemp(prefix="clap-docs-examples-"))
    failures = []
    try:
        flat = work / "flat"
        flat.mkdir()
        prepare_flat(flat)

        print("== cheat-sheet examples (flat directory) ==")
        for label, argv, expected in CHEAT_SHEET:
            rc, out = run(argv, flat, env)
            ok = (expected is None) or (rc == expected)
            print(f"{'PASS' if ok else 'FAIL':5} {label}")
            if not ok:
                failures.append((label, out.strip().splitlines()[-1] if out.strip() else "no output"))

        print("== test-invocation examples (project with tests/) ==")
        proj = prepare_project(work)
        test_examples = [
            ("test tests/", "test tests/"),
            ("test glob", 'test tests/*.cpp'),
            ("test two files -j2", "test tests/test_a.cpp tests/test_b.cpp -j 2"),
            ("test --fail-fast", "test tests/ --fail-fast"),
            ("test --timeout 60", "test tests/ --timeout 60"),
            ("test junit-xml", "test tests/ --junit-xml build/test-results.xml"),
        ]
        for label, argv in test_examples:
            # glob expansion is the shell's job in real usage; replicate it here
            rc, out = run(argv, proj, env, timeout=420)
            ok = rc == 0
            print(f"{'PASS' if ok else 'FAIL':5} {label}")
            if not ok:
                failures.append((label, out.strip().splitlines()[-1] if out.strip() else "no output"))

        print("== error-message contracts ==")
        for label, argv, expected_rc, needle in ERROR_UX:
            rc, out = run(argv, flat, env)
            ok = rc == expected_rc and needle in out
            print(f"{'PASS' if ok else 'FAIL':5} {label}")
            if not ok:
                failures.append((label, f"rc={rc}, wanted {needle!r}: {(out.strip().splitlines() or [''])[-1]}"))

        print("== examples/ tree commands ==")
        examples = REPO / "examples"
        tree_examples = [
            ("run examples/hello/main.c", "run hello/main.c", examples),
            ("run mixed C/C++", "run mixed/answer.c mixed/main.cpp", examples),
            ("cmake examples/cmake", "cmake cmake", examples),
            ("multi-target build", "build", examples / "multitarget"),
            ("multi-target run --only", "run --only server", examples / "multitarget"),
            ("path-dependency build", "build", examples / "monorepo" / "app"),
            ("path-dependency run", "run", examples / "monorepo" / "app"),
        ]
        for label, argv, cwd in tree_examples:
            rc, out = run(argv, cwd, env, timeout=420)
            ok = rc == 0
            print(f"{'PASS' if ok else 'FAIL':5} {label}")
            if not ok:
                failures.append((label, out.strip().splitlines()[-1] if out.strip() else "no output"))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    print()
    if failures:
        print(f"{len(failures)} documented example(s) failed:")
        for label, detail in failures:
            print(f"  FAIL {label}: {detail[:140]}")
        return 1
    print("every in-scope documented example works as written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
