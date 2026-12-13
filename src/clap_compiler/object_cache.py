"""Opt-in content-addressed object cache used by direct Ninja builds."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .cache_paths import cache_root

CACHE_VERSION = 1
DEFAULT_MAX_BYTES = 512 * 1024 * 1024


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        # One bounded buffer for large vendor headers and cached objects alike.
        buffer = bytearray(128 * 1024)
        view = memoryview(buffer)
        while size := handle.readinto(buffer):
            digest.update(view[:size])
    return digest.hexdigest()


def lookup_key(
    *,
    compiler: str,
    compiler_version: str,
    cpp: bool,
    target,
    std,
    flags,
    source: Path,
    environment=None,
) -> str:
    source = Path(source).resolve()
    compile_environment = os.environ if environment is None else environment
    environment_input = {
        name: compile_environment.get(name)
        for name in (
            "CPATH",
            "C_INCLUDE_PATH",
            "CPLUS_INCLUDE_PATH",
            "OBJC_INCLUDE_PATH",
            "OBJCPLUS_INCLUDE_PATH",
        )
        if compile_environment.get(name) is not None
    }
    payload = {
        "version": CACHE_VERSION,
        "environment": environment_input,
        "compiler": str(compiler),
        "compiler_version": compiler_version,
        "cpp": bool(cpp),
        "target": target,
        "std": std,
        "flags": [str(flag) for flag in flags],
        "source_suffix": source.suffix,
        "source_sha256": _sha256_file(source),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _sha256_bytes(encoded)


def cache_directory(root: Path, key: str) -> Path:
    return Path(root) / "objects" / key[:2] / key


def max_cache_bytes() -> int:
    value = os.environ.get("CLAP_OBJECT_CACHE_MAX_BYTES")
    if not value:
        return DEFAULT_MAX_BYTES
    try:
        parsed = int(value)
    except ValueError:
        return DEFAULT_MAX_BYTES
    return max(parsed, 0)


def _split_make_paths(text: str):
    text = text.replace("\\\r\n", " ").replace("\\\n", " ")
    match = re.search(r"(?<!\\):\s+", text)
    if not match:
        return []
    text = text[match.end() :]
    paths = []
    current = []
    index = 0
    while index < len(text):
        char = text[index]
        if char.isspace():
            if current:
                paths.append("".join(current))
                current = []
            index += 1
            continue
        if char == "\\" and index + 1 < len(text) and text[index + 1] in {" ", "\\", "#", ":"}:
            current.append(text[index + 1])
            index += 2
            continue
        current.append(char)
        index += 1
    if current:
        paths.append("".join(current))
    return paths


def read_dependencies(depfile: Path, source_dir: Path):
    try:
        text = Path(depfile).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    dependencies = []
    for value in _split_make_paths(text):
        path = Path(value)
        if not path.is_absolute():
            path = Path(source_dir) / path
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path.absolute()
        dependencies.append(resolved)
    return list(dict.fromkeys(dependencies))


def _dependency_metadata(depfile: Path, depfile_base: Path, portability_root: Path = None):
    entries = []
    depfile_base = Path(depfile_base).resolve()
    source_root = Path(portability_root or depfile_base).resolve()
    for path in read_dependencies(depfile, depfile_base):
        if not path.is_file():
            return None
        try:
            stored_path = str(path.relative_to(source_root))
        except ValueError:
            stored_path = str(path)
        stat = path.stat()
        entries.append({
            "path": stored_path,
            "sha256": _sha256_file(path),
            "mtime_ns": stat.st_mtime_ns,
            "size": stat.st_size,
        })
    return entries


def _read_metadata(directory: Path):
    try:
        data = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if data.get("version") != CACHE_VERSION or not isinstance(data.get("dependencies"), list):
        return None
    return data


def _dependencies_match(dependencies, portability_root: Path) -> bool:
    for entry in dependencies:
        if not isinstance(entry, dict):
            return False
        path = Path(entry.get("path") or "")
        if not path.is_absolute():
            path = Path(portability_root) / path
        try:
            stat = path.stat()
        except OSError:
            return False
        # fast path: unchanged mtime+size means unchanged content in every
        # build-system correctness model that matters here — ninja's entire
        # incremental design trusts mtime alone, ccache's direct mode trusts
        # mtime+size the same way. re-hashing every header of every translation
        # unit on every build IS the fixed cost of cached builds; the hash is
        # still the referee whenever the timestamps moved (rewriting identical
        # content must not invalidate — it does not, because the content hash
        # still matches).
        if (
            entry.get("mtime_ns") is not None
            and stat.st_mtime_ns == entry.get("mtime_ns")
            and stat.st_size == entry.get("size")
        ):
            continue
        try:
            if _sha256_file(path) != entry.get("sha256"):
                return False
        except OSError:
            return False
    return True


def _coverage_note_path(object_file: Path) -> Path:
    return Path(object_file).with_suffix(".gcno")


def _command_needs_coverage_note(command) -> bool:
    return any(
        part == "--coverage" or part.startswith("--coverage=") or part == "-ftest-coverage"
        for part in command
    )


def _same_contents(local, cached):
    # A previous build can leave a different variant at this exact path.
    # Compare in bounded chunks; equal sizes or mtimes alone are insufficient.
    try:
        with local.open("rb") as left, cached.open("rb") as right:
            while True:
                block = left.read(128 * 1024)
                if block != right.read(128 * 1024):
                    return False
                if not block:
                    return True
    except OSError:
        return False


def find_cached_object(
    root: Path,
    key: str,
    object_file: Path,
    depfile: Path,
    source_dir: Path,
    require_coverage_note: bool = False,
    portability_root: Path = None,
    validate_only: bool = False,
    preserve_matching: bool = False,
) -> bool:
    directory = cache_directory(root, key)
    if not directory.is_dir():
        return False
    candidates = []
    for variant in directory.iterdir():
        if not variant.is_dir():
            continue
        metadata = _read_metadata(variant)
        if not metadata or not (variant / "object").is_file():
            continue
        if require_coverage_note and not (variant / "coverage-note").is_file():
            continue
        recorded_hash = metadata.get("object_sha256")
        if recorded_hash:
            try:
                object_stat = (variant / "object").stat()
                untouched = (
                    metadata.get("object_mtime_ns") is not None
                    and object_stat.st_mtime_ns == metadata.get("object_mtime_ns")
                    and object_stat.st_size == metadata.get("object_size")
                )
                if not untouched and _sha256_file(variant / "object") != recorded_hash:
                    # Corrupted or truncated cache entry: linking it would fail
                    # opaquely, so ignore the variant and let the source be
                    # recompiled and re-stored.
                    shutil.rmtree(variant, ignore_errors=True)
                    continue
            except OSError:
                continue
        candidates.append((variant.stat().st_mtime, variant, metadata))
    for _, variant, metadata in sorted(candidates, reverse=True):
        if not _dependencies_match(
            metadata["dependencies"], portability_root or source_dir
        ):
            continue
        if validate_only:
            return True
        if preserve_matching and _same_contents(object_file, variant / "object"):
            if not require_coverage_note or _same_contents(
                _coverage_note_path(object_file), variant / "coverage-note"
            ):
                return True
        try:
            shutil.copyfile(variant / "object", object_file)
            if (variant / "depfile").is_file():
                shutil.copyfile(variant / "depfile", depfile)
            elif depfile.exists():
                depfile.unlink()
            coverage_note = _coverage_note_path(object_file)
            if (variant / "coverage-note").is_file():
                shutil.copyfile(variant / "coverage-note", coverage_note)
            elif coverage_note.exists():
                coverage_note.unlink()
        except OSError:
            return False
        try:
            os.utime(variant, None)
        except OSError:
            pass
        return True
    return False


def store_cached_object(
    root: Path,
    key: str,
    object_file: Path,
    depfile: Path,
    source_dir: Path,
    portability_root: Path = None,
) -> None:
    dependencies = _dependency_metadata(depfile, source_dir, portability_root)
    if dependencies is None:
        return
    content_identity = [
        {"path": entry["path"], "sha256": entry["sha256"]} for entry in dependencies
    ]
    variant_payload = json.dumps(content_identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    variant_key = _sha256_bytes(variant_payload)
    destination = cache_directory(root, key) / variant_key
    temporary = None
    try:
        cache_directory(root, key).parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(
            tempfile.mkdtemp(prefix=".tmp-", dir=str(cache_directory(root, key).parent))
        )
        shutil.copyfile(object_file, temporary / "object")
        if depfile.is_file():
            shutil.copyfile(depfile, temporary / "depfile")
        coverage_note = _coverage_note_path(object_file)
        if coverage_note.is_file():
            shutil.copyfile(coverage_note, temporary / "coverage-note")
        object_stat = (temporary / "object").stat()
        metadata = {
            "version": CACHE_VERSION,
            "created_at": time.time(),
            "dependencies": dependencies,
            "object_sha256": _sha256_file(temporary / "object"),
            "object_mtime_ns": object_stat.st_mtime_ns,
            "object_size": object_stat.st_size,
        }
        (temporary / "meta.json").write_text(
            json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            shutil.rmtree(destination)
        os.replace(temporary, destination)
    except OSError:
        if temporary is not None:
            shutil.rmtree(temporary, ignore_errors=True)
        return
    if os.environ.get("CLAP_OBJECT_CACHE_DEFER_PRUNE") != "1":
        try:
            prune_cache(root)
        except OSError:
            pass


def _entry_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        if item.is_file() and not item.is_symlink():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


def prune_cache(root: Path) -> None:
    objects_root = Path(root) / "objects"
    limit = max_cache_bytes()
    entries = []
    total = 0
    for meta in objects_root.glob("*/*/*/meta.json"):
        directory = meta.parent
        try:
            mtime = meta.stat().st_mtime
        except OSError:
            continue
        size = _entry_size(directory)
        total += size
        entries.append((mtime, size, directory))
    if total <= limit:
        return
    for _, size, directory in sorted(entries):
        shutil.rmtree(directory, ignore_errors=True)
        total -= size
        if total <= limit:
            break


def _resolve_compile_path(value: str, cwd: Path) -> str:
    path = Path(value)
    if not path.is_absolute():
        path = cwd / path
    try:
        return str(path.resolve())
    except OSError:
        return str(path.absolute())


def _normalized_launcher_flags(arguments, cwd: Path):
    path_value_flags = {"-I", "-isystem", "-iquote", "-idirafter", "-include", "-imacros"}
    concatenated_path_flags = ("-I", "-isystem", "-iquote", "-idirafter")
    normalized = []
    source = None
    object_file = None
    depfile = None
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "-c" and index + 1 < len(arguments):
            source = Path(_resolve_compile_path(arguments[index + 1], cwd))
            index += 2
            continue
        if argument == "-o" and index + 1 < len(arguments):
            object_file = Path(_resolve_compile_path(arguments[index + 1], cwd))
            index += 2
            continue
        if argument == "-MF" and index + 1 < len(arguments):
            depfile = Path(_resolve_compile_path(arguments[index + 1], cwd))
            index += 2
            continue
        if argument.startswith("-MF") and len(argument) > 3:
            depfile = Path(_resolve_compile_path(argument[3:], cwd))
            index += 1
            continue
        if argument == "-MT" and index + 1 < len(arguments):
            index += 2
            continue
        if argument.startswith("-MT") and len(argument) > 3:
            index += 1
            continue
        if argument in path_value_flags and index + 1 < len(arguments):
            normalized.extend(
                [argument, _resolve_compile_path(arguments[index + 1], cwd)]
            )
            index += 2
            continue
        matched_concatenated = False
        for prefix in concatenated_path_flags:
            if argument.startswith(prefix) and len(argument) > len(prefix):
                normalized.append(prefix + _resolve_compile_path(argument[len(prefix):], cwd))
                matched_concatenated = True
                break
        if matched_concatenated:
            index += 1
            continue
        normalized.append(argument)
        index += 1
    return source, object_file, depfile, normalized


def _launcher_command(command, compiler_version: str, language: str) -> int:
    if len(command) < 2:
        return 2
    cwd = Path.cwd()
    compile_input = list(command[1:])
    compiler_name = Path(command[0]).name.lower()
    if compiler_name.startswith("zig") and compile_input[:1] in (["cc"], ["c++"]):
        compile_input = compile_input[1:]
    source, object_file, depfile, flags = _normalized_launcher_flags(compile_input, cwd)
    if not source or not object_file or not depfile or not source.is_file():
        completed = subprocess.run(command, check=False)
        return completed.returncode
    key = lookup_key(
        compiler=command[0],
        compiler_version=compiler_version,
        cpp=language == "cxx",
        target=None,
        std=None,
        flags=flags,
        source=source,
        environment=os.environ,
    )
    root = cache_root()
    object_file.parent.mkdir(parents=True, exist_ok=True)
    depfile.parent.mkdir(parents=True, exist_ok=True)
    try:
        cache_hit = find_cached_object(
            root,
            key,
            object_file,
            depfile,
            cwd,
            require_coverage_note=_command_needs_coverage_note(command),
            portability_root=source.parent,
        )
    except Exception:
        cache_hit = False
    if cache_hit:
        return 0
    completed = subprocess.run(command, check=False)
    if completed.returncode == 0 and object_file.is_file() and depfile.is_file():
        try:
            store_cached_object(
                root,
                key,
                object_file,
                depfile,
                cwd,
                portability_root=source.parent,
            )
        except Exception:
            pass
    return completed.returncode


def _wrapper(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launcher", action="store_true")
    parser.add_argument("--compiler-version")
    parser.add_argument("--language", choices=["c", "cxx"])
    parser.add_argument("--lookup-key")
    parser.add_argument("--object", type=Path)
    parser.add_argument("--depfile", type=Path)
    parser.add_argument("--source-dir", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("missing compiler command after --")
    if args.launcher:
        if not args.compiler_version or not args.language:
            parser.error("--launcher requires --compiler-version and --language")
        return _launcher_command(command, args.compiler_version, args.language)
    missing = [
        name
        for name, value in (
            ("--lookup-key", args.lookup_key),
            ("--object", args.object),
            ("--depfile", args.depfile),
            ("--source-dir", args.source_dir),
        )
        if value is None
    ]
    if missing:
        parser.error("missing required arguments: " + ", ".join(missing))
    root = cache_root()
    args.object.parent.mkdir(parents=True, exist_ok=True)
    args.depfile.parent.mkdir(parents=True, exist_ok=True)
    try:
        cache_hit = find_cached_object(
            root,
            args.lookup_key,
            args.object,
            args.depfile,
            args.source_dir,
            require_coverage_note=_command_needs_coverage_note(command),
        )
    except Exception:
        cache_hit = False
    if cache_hit:
        return 0
    completed = subprocess.run(command, check=False)
    if completed.returncode == 0 and args.object.is_file():
        try:
            store_cached_object(
                root, args.lookup_key, args.object, args.depfile, args.source_dir
            )
        except Exception:
            pass
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(_wrapper(sys.argv[1:]))
