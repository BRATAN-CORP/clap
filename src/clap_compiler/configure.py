"""Configure-time feature detection — the autoconf/cmake shape, honestly.

Real C projects gate their code on what the target platform provides:
HAVE_PTHREAD_H, HAVE_STRLCPY, config.h substitution. Adopting them
without this machinery means hand-editing headers, which is exactly the
zero-setup promise broken. The checks here are compile-only probes —
never execution — because the answer must be true for the TARGET, and a
cross-compiled probe cannot run on the host. That is the same contract
autoconf discovered forty years ago, kept deliberately.

Results cache keyed by probe content plus compiler plus flags: a no-op
build pays nothing, a changed toolchain or flag set re-probes honestly —
the cache cannot lie about a world that no longer exists.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Dict, List, Optional


def _probe_source(check: Dict) -> str:
    """The smallest translation unit whose compilation answers the question."""
    headers = list(check.get("headers", []))
    lines = []
    if check["kind"] == "include":
        lines.append(f"#include <{check['subject']}>")
        lines.append("int main(void) { return 0; }")
    elif check["kind"] == "function":
        for header in headers:
            lines.append(f"#include <{header}>")
        # no prototype needed on purpose: the check is whether the linker-level
        # symbol the compiler accepts exists — taking the address is the strict
        # form because implicit declarations died in C99 and a mere call would
        # false-positive on compilers that still warn-and-continue.
        lines.append("int main(void) {")
        lines.append(f"    void *p = (void *)&{check['subject']};")
        lines.append("    return p != 0;")
        lines.append("}")
    elif check["kind"] == "library":
        # AC_CHECK_LIB's shape: the question is not whether a header exists
        # but whether the linker resolves the library at all — probing the
        # link is the only honest answer, since a library can be present
        # and still wrong for the target.
        lines.append("int main(void) { return 0; }")
    elif check["kind"] == "symbol":
        for header in headers:
            lines.append(f"#include <{header}>")
        lines.append("int main(void) {")
        lines.append(f"    return (int){check['subject']} == 0 ? 0 : 0;")
        lines.append("}")
    return "\n".join(lines) + "\n"


def _cache_key(compiler: List[str], flags: List[str], check: Dict, probe: str) -> str:
    digest = hashlib.sha256()
    digest.update("\x00".join(compiler).encode())
    digest.update(b"\x00")
    digest.update("\x00".join(flags).encode())
    digest.update(b"\x00")
    digest.update(check["kind"].encode())
    digest.update(check["subject"].encode())
    digest.update(probe.encode())
    return digest.hexdigest()[:24]


def run_checks(
    checks: List[Dict],
    compiler_command: List[str],
    compile_flags: List[str],
    cache_path: Path,
    target: Optional[str] = None,
) -> Dict[str, str]:
    """Compile-only probes against the TARGET toolchain, cached by content.

    A probe compiles and links — include/symbol answers live in the compile,
    but a function answer is a link question: the header may declare what the
    library does not ship. Compile failures and link failures both mean 0,
    which is the autoconf semantics and the only honest one.
    """
    cache: Dict[str, str] = {}
    if cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cache = {}
    results: Dict[str, str] = {}
    dirty = False
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    for check in checks:
        probe = _probe_source(check)
        key = _cache_key(compiler_command, compile_flags, check, probe)
        if key in cache:
            results[check["var"]] = cache[key]
            continue
        suffix = ".c"
        probe_source = cache_path.parent / f"probe-{key}{suffix}"
        probe_object = cache_path.parent / f"probe-{key}.o"
        probe_binary = cache_path.parent / f"probe-{key}.bin"
        probe_source.write_text(probe, encoding="utf-8")
        outcome = "0"
        try:
            if check["kind"] == "function":
                command = [
                    *compiler_command,
                    *compile_flags,
                    str(probe_source),
                    "-o",
                    str(probe_binary),
                ]
            elif check["kind"] == "library":
                command = [
                    *compiler_command,
                    *compile_flags,
                    str(probe_source),
                    f"-l{check['subject']}",
                    "-o",
                    str(probe_binary),
                ]
            else:
                command = [
                    *compiler_command,
                    *compile_flags,
                    "-c",
                    str(probe_source),
                    "-o",
                    str(probe_object),
                ]
            completed = subprocess.run(
                command,
                capture_output=True,
                timeout=60,
                check=False,
            )
            outcome = "1" if completed.returncode == 0 else "0"
        except (OSError, subprocess.SubprocessError):
            outcome = "0"
        finally:
            for artifact in (probe_source, probe_object, probe_binary):
                try:
                    artifact.unlink()
                except OSError:
                    pass
        cache[key] = outcome
        results[check["var"]] = outcome
        dirty = True
    if dirty:
        cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")
    return results


def substitute_template(template: str, values: Dict[str, str]) -> str:
    """cmake-compatible substitution: @VAR@, #cmakedefine, #cmakedefine01.

    The cmake dialect is the one real projects actually ship — sqlite,
    redis's dependencies, half the autotools world writes templates in a
    shape close enough that supporting exactly these three forms covers
    the adopting-a-project case without inventing a new template language.
    """
    truthy = {"1", "true", "yes", "on"}
    output_lines = []
    for line in template.splitlines():
        stripped = line.strip()
        if stripped.startswith("#cmakedefine01"):
            var = stripped.split(None, 1)[1].strip() if len(stripped.split(None, 1)) > 1 else ""
            value = values.get(var, "0")
            output_lines.append(f"#define {var} {1 if value.lower() in truthy else 0}")
            continue
        if stripped.startswith("#undef") and len(stripped.split()) == 2:
            # autoconf templates carry bare #undef lines for exactly the same
            # purpose as cmakedefine — configure replaces them with the define
            # or leaves them commented. supporting the dialect is what makes
            # .in-only trees (the autotools half of the world) adoptable.
            var = stripped.split(None, 1)[1].strip()
            value = values.get(var)
            if value is not None and value.lower() in truthy or (value is not None and value not in {"0", "false", "no", "off", ""}):
                output_lines.append(f"#define {var} 1" if value.lower() in truthy else f"#define {var} {value}")
            else:
                output_lines.append(f"/* #undef {var} */")
            continue
        if stripped.startswith("#cmakedefine"):
            rest = stripped[len("#cmakedefine"):].strip()
            parts = rest.split(None, 1)
            var = parts[0] if parts else ""
            if var in values and values[var].lower() in truthy or (var in values and values[var] not in {"0", "false", "no", "off", ""}):
                if len(parts) > 1 and parts[1]:
                    output_lines.append(f"#define {var} {values[var]}")
                else:
                    output_lines.append(f"#define {var}")
            else:
                output_lines.append(f"/* #undef {var} */")
            continue
        for var, value in values.items():
            line = line.replace(f"@{var}@", value)
        output_lines.append(line)
    return "\n".join(output_lines) + "\n"


def run_configure(
    entries: List[Dict],
    values: Dict[str, str],
    project_root: Path,
) -> List[Path]:
    written = []
    for entry in entries:
        template_path = project_root / entry["input"]
        output_path = project_root / entry["output"]
        merged = dict(entry.get("vars", {}))
        merged.update(values)
        text = substitute_template(template_path.read_text(encoding="utf-8"), merged)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        # restat semantics: unchanged content does not rewrite the file, so
        # downstream compile edges keyed on mtime stay no-op — a configure
        # that re-stamps an identical header rebuilds the world for nothing.
        if output_path.is_file() and output_path.read_text(encoding="utf-8") == text:
            continue
        output_path.write_text(text, encoding="utf-8")
        written.append(output_path)
    return written
