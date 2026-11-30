import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import __version__
from .models import Toolchain

SPDX_VERSION = "SPDX-2.3"
NOASSERTION = "NOASSERTION"

_INCLUDE = re.compile(r"^\s*#\s*include\s*[<\"]([^>\"]+)[>\"]", re.MULTILINE)

_STANDARD_HEADERS = {
    "algorithm",
    "array",
    "atomic",
    "bitset",
    "cassert",
    "cctype",
    "cerrno",
    "cfenv",
    "cfloat",
    "chrono",
    "cinttypes",
    "ciso646",
    "climits",
    "clocale",
    "cmath",
    "codecvt",
    "complex",
    "condition_variable",
    "csetjmp",
    "csignal",
    "cstdarg",
    "cstdbool",
    "cstddef",
    "cstdint",
    "cstdio",
    "cstdlib",
    "cstring",
    "ctgmath",
    "ctime",
    "cuchar",
    "cwchar",
    "cwctype",
    "deque",
    "exception",
    "execution",
    "filesystem",
    "forward_list",
    "fstream",
    "functional",
    "future",
    "initializer_list",
    "iomanip",
    "ios",
    "iosfwd",
    "iostream",
    "istream",
    "iterator",
    "limits",
    "list",
    "locale",
    "map",
    "memory",
    "memory_resource",
    "mutex",
    "new",
    "numeric",
    "optional",
    "ostream",
    "queue",
    "random",
    "ratio",
    "regex",
    "scoped_allocator",
    "set",
    "shared_mutex",
    "sstream",
    "stack",
    "stdexcept",
    "streambuf",
    "string",
    "string_view",
    "strstream",
    "system_error",
    "thread",
    "tuple",
    "type_traits",
    "typeindex",
    "typeinfo",
    "unordered_map",
    "unordered_set",
    "utility",
    "valarray",
    "variant",
    "vector",
    "assert.h",
    "ctype.h",
    "errno.h",
    "fenv.h",
    "float.h",
    "inttypes.h",
    "iso646.h",
    "limits.h",
    "locale.h",
    "math.h",
    "setjmp.h",
    "signal.h",
    "stdalign.h",
    "stdarg.h",
    "stdatomic.h",
    "stdbool.h",
    "stddef.h",
    "stdint.h",
    "stdio.h",
    "stdlib.h",
    "stdnoreturn.h",
    "string.h",
    "tgmath.h",
    "threads.h",
    "time.h",
    "uchar.h",
    "wchar.h",
    "wctype.h",
    "windows.h",
    "winsock.h",
    "winsock2.h",
    "unistd.h",
    "pthread.h",
    "dlfcn.h",
}


class SbomError(RuntimeError):
    pass


def _sha256(path: Path) -> Optional[str]:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _spdx_id(prefix: str, value: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9.-]", "-", value).strip("-.")[:48] or "item"
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
    return f"SPDXRef-{prefix}-{slug}-{digest}"


def _package(
    name: str,
    identifier: str,
    version: Optional[str] = None,
    filename: Optional[str] = None,
    checksum: Optional[str] = None,
    comment: Optional[str] = None,
) -> dict:
    result = {
        "SPDXID": identifier,
        "name": name,
        "versionInfo": version or NOASSERTION,
        "downloadLocation": NOASSERTION,
        "filesAnalyzed": False,
        "licenseConcluded": NOASSERTION,
        "licenseDeclared": NOASSERTION,
        "copyrightText": NOASSERTION,
    }
    if filename:
        result["packageFileName"] = filename
    if checksum:
        result["checksums"] = [{"algorithm": "SHA256", "checksumValue": checksum}]
    if comment:
        result["comment"] = comment
    return result


def _file_entry(path: Path, base: Path) -> dict:
    try:
        name = str(path.relative_to(base))
    except ValueError:
        name = str(path)
    checksum = _sha256(path)
    result = {
        "SPDXID": _spdx_id("File", str(path)),
        "fileName": name,
        "licenseConcluded": NOASSERTION,
        "copyrightText": NOASSERTION,
    }
    if checksum:
        result["checksums"] = [{"algorithm": "SHA256", "checksumValue": checksum}]
    return result


def _document(
    name: str,
    packages: List[dict],
    files: List[dict],
    relationships: List[dict],
    seed: str,
) -> dict:
    namespace = "https://spdx.org/spdxdocs/clap-compiler-" + str(
        uuid.uuid5(uuid.NAMESPACE_URL, seed)
    )
    document = {
        "spdxVersion": SPDX_VERSION,
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": name,
        "documentNamespace": namespace,
        "creationInfo": {
            "created": datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
            "creators": [f"Tool: clap-compiler-{__version__}"],
        },
        "packages": packages,
        "relationships": relationships,
    }
    if files:
        document["files"] = files
    return document


def _write(destination: Path, document: dict) -> Path:
    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return destination


def _toolchain_package_and_relationships(
    toolchain: Optional[Toolchain], target_ids: Iterable[str]
) -> Tuple[List[dict], List[dict]]:
    if not toolchain:
        return [], []
    identifier = _spdx_id("Package-toolchain", toolchain.compiler)
    package = _package(
        toolchain.name,
        identifier,
        version=toolchain.version if toolchain.version != "unknown" else None,
        filename=toolchain.compiler,
        checksum=_sha256(Path(toolchain.compiler)),
        comment=f"Compiler toolchain source: {toolchain.source}",
    )
    relationships = [
        {
            "spdxElementId": identifier,
            "relatedSpdxElement": target,
            "relationshipType": "BUILD_TOOL_OF",
        }
        for target in target_ids
    ]
    return [package], relationships


def _link_libraries(flags: Sequence[str]) -> List[str]:
    libraries = []
    iterator = iter(range(len(flags)))
    skip = False
    for index in iterator:
        if skip:
            skip = False
            continue
        flag = flags[index]
        value = None
        if flag == "-l" and index + 1 < len(flags):
            value = flags[index + 1]
            skip = True
        elif flag.startswith("-l") and len(flag) > 2:
            value = flag[2:]
        elif flag.lower().endswith(".lib"):
            value = Path(flag).name[:-4]
        if value:
            value = value.removeprefix(":")
            value = re.sub(r"^lib", "", value)
            value = re.sub(
                r"\.(a|so|dylib|lib)(\..*)?$", "", value, flags=re.IGNORECASE
            )
            if value and value not in libraries:
                libraries.append(value)
    return libraries


def _include_dependencies(sources: Sequence[Path]) -> List[str]:
    dependencies = []
    for source in sources:
        try:
            text = source.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for include in _INCLUDE.findall(text):
            root = include.split("/", 1)[0]
            if include in _STANDARD_HEADERS or root in _STANDARD_HEADERS:
                continue
            name = root or include
            if name not in dependencies:
                dependencies.append(name)
    return dependencies


def _external_packages(
    names: Iterable[str], comment: str
) -> Tuple[Dict[str, dict], List[dict]]:
    packages = {}
    result = []
    for name in sorted(set(names)):
        identifier = _spdx_id("Package-external", name)
        package = _package(name, identifier, comment=comment)
        packages[name] = package
        result.append(package)
    return packages, result


def write_direct_sbom(
    sources: Sequence[Path],
    output: Path,
    toolchain: Optional[Toolchain],
    destination: Path,
    flags: Optional[Sequence[str]] = None,
    target: Optional[str] = None,
    std: Optional[str] = None,
) -> Path:
    sources = [Path(source).resolve() for source in sources]
    output = Path(output).resolve()
    base = output.parent
    target_id = _spdx_id("Package-target", str(output))
    target_comment = "Direct CLAP build"
    if target or std:
        target_comment += "; " + ", ".join(
            part
            for part in (
                f"target={target}" if target else "",
                f"std={std}" if std else "",
            )
            if part
        )
    target_package = _package(
        output.name,
        target_id,
        filename=str(output),
        checksum=_sha256(output),
        comment=target_comment,
    )
    files = [_file_entry(source, base) for source in sources]
    dependency_names = _link_libraries(list(flags or [])) + _include_dependencies(
        sources
    )
    external_by_name, external_packages = _external_packages(
        dependency_names,
        "Dependency inferred from compiler flags or non-standard #include usage; exact package provenance is not resolved",
    )
    relationships = [
        {
            "spdxElementId": "SPDXRef-DOCUMENT",
            "relatedSpdxElement": target_id,
            "relationshipType": "DESCRIBES",
        }
    ]
    for file_entry in files:
        relationships.append(
            {
                "spdxElementId": target_id,
                "relatedSpdxElement": file_entry["SPDXID"],
                "relationshipType": "GENERATED_FROM",
            }
        )
    for name, package in external_by_name.items():
        relationships.append(
            {
                "spdxElementId": target_id,
                "relatedSpdxElement": package["SPDXID"],
                "relationshipType": "DEPENDS_ON",
            }
        )
    toolchain_packages, toolchain_relationships = _toolchain_package_and_relationships(
        toolchain, [target_id]
    )
    packages = [target_package, *external_packages, *toolchain_packages]
    relationships.extend(toolchain_relationships)
    seed = json.dumps([str(output), *map(str, sources)], sort_keys=True)
    document = _document(
        f"CLAP build SBOM for {output.name}", packages, files, relationships, seed
    )
    return _write(destination, document)


def _latest_file(directory: Path, pattern: str) -> Optional[Path]:
    matches = sorted(
        directory.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True
    )
    return matches[0] if matches else None


def read_cmake_codemodel(build_dir: Path) -> dict:
    reply = Path(build_dir) / ".cmake" / "api" / "v1" / "reply"
    index_path = _latest_file(reply, "index-*.json")
    if not index_path:
        raise SbomError(f"CMake File API reply not found in {reply}")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    objects = index.get("objects", [])
    codemodel_name = next(
        (item.get("jsonFile") for item in objects if item.get("kind") == "codemodel"),
        None,
    )
    if not codemodel_name:
        raise SbomError("CMake File API reply does not contain a codemodel")
    codemodel_path = reply / codemodel_name
    return json.loads(codemodel_path.read_text(encoding="utf-8"))


def _load_cmake_targets(build_dir: Path, codemodel: dict) -> Tuple[str, List[dict]]:
    reply = Path(build_dir) / ".cmake" / "api" / "v1" / "reply"
    configurations = codemodel.get("configurations", [])
    if not configurations:
        raise SbomError("CMake codemodel has no configurations")
    configuration = configurations[0]
    project_name = (configuration.get("projects") or [{}])[0].get(
        "name", "cmake-project"
    )
    targets = []
    for reference in configuration.get("targets", []):
        target_path = reply / reference["jsonFile"]
        target = json.loads(target_path.read_text(encoding="utf-8"))
        target["_codemodelId"] = reference.get("id", target.get("id"))
        targets.append(target)
    return project_name, targets


def _cmake_external_name(fragment: str) -> Optional[str]:
    fragment = fragment.strip()
    if not fragment or "$<" in fragment:
        return None
    if fragment.startswith("-"):
        if fragment.startswith("-l"):
            fragment = fragment[2:]
        elif fragment in {"-lm", "-ldl", "-lpthread"}:
            fragment = fragment[2:]
        else:
            return None
    if not fragment:
        return None
    fragment = fragment.removeprefix(":")
    if "/" in fragment or "\\" in fragment:
        fragment = Path(fragment).name
    fragment = re.sub(r"^lib", "", fragment)
    fragment = re.sub(
        r"\.(a|so|dylib|lib|dll)(\..*)?$", "", fragment, flags=re.IGNORECASE
    )
    return fragment or None


def write_cmake_sbom(
    build_dir: Path, destination: Path, toolchain: Optional[Toolchain]
) -> Path:
    build_dir = Path(build_dir).resolve()
    codemodel = read_cmake_codemodel(build_dir)
    project_name, targets = _load_cmake_targets(build_dir, codemodel)
    source_root = Path(codemodel["paths"]["source"]).resolve()
    build_root = Path(codemodel["paths"]["build"]).resolve()

    project_id = _spdx_id("Package-project", project_name)
    project_package = _package(
        project_name,
        project_id,
        comment="CMake project described through the CMake File API",
    )
    packages = [project_package]
    files: List[dict] = []
    file_ids = set()
    relationships = [
        {
            "spdxElementId": "SPDXRef-DOCUMENT",
            "relatedSpdxElement": project_id,
            "relationshipType": "DESCRIBES",
        }
    ]
    target_ids = {}
    external_names = []
    external_fragments = []

    id_to_name = {target.get("_codemodelId"): target.get("name") for target in targets}
    for target in targets:
        name = target.get("name", "target")
        target_id = _spdx_id("Package-target", target.get("_codemodelId", name))
        target_ids[name] = target_id
        target_build = (
            build_root / target.get("paths", {}).get("build", ".")
        ).resolve()
        artifacts = target.get("artifacts", [])
        artifact_path = None
        checksum = None
        if artifacts:
            artifact_path = (target_build / artifacts[0].get("path", "")).resolve()
            checksum = _sha256(artifact_path)
        package = _package(
            name,
            target_id,
            filename=str(artifact_path) if artifact_path else target.get("nameOnDisk"),
            checksum=checksum,
            comment=f"CMake target type: {target.get('type', 'UNKNOWN')}",
        )
        packages.append(package)
        relationships.append(
            {
                "spdxElementId": project_id,
                "relatedSpdxElement": target_id,
                "relationshipType": "CONTAINS",
            }
        )
        for source in target.get("sources", []):
            source_path = (
                source_root
                / target.get("paths", {}).get("source", ".")
                / source.get("path", "")
            ).resolve()
            entry = _file_entry(source_path, source_root)
            if entry["SPDXID"] not in file_ids:
                file_ids.add(entry["SPDXID"])
                files.append(entry)
            relationships.append(
                {
                    "spdxElementId": target_id,
                    "relatedSpdxElement": entry["SPDXID"],
                    "relationshipType": "GENERATED_FROM",
                }
            )
        for dependency in target.get("dependencies", []):
            dependency_name = id_to_name.get(dependency.get("id"))
            if dependency_name:
                relationships.append(
                    {
                        "spdxElementId": target_id,
                        "relatedSpdxElement": _spdx_id(
                            "Package-target", dependency.get("id")
                        ),
                        "relationshipType": "DEPENDS_ON",
                    }
                )
        fragments = []
        for item in target.get("linkLibraries", []):
            if "fragment" in item:
                fragments.append(item["fragment"])
        for item in target.get("link", {}).get("commandFragments", []):
            if item.get("role") == "libraries":
                fragments.append(item.get("fragment", ""))
        for fragment in fragments:
            name_part = _cmake_external_name(fragment)
            if (
                name_part
                and name_part not in target_ids
                and name_part not in id_to_name.values()
            ):
                external_names.append(name_part)
                external_fragments.append((target_id, name_part))

    external_by_name, external_packages = _external_packages(
        external_names,
        "External library reported by the CMake link line; exact package provenance is not resolved",
    )
    packages.extend(external_packages)
    for target_id, name in external_fragments:
        package = external_by_name.get(name)
        if package:
            relationships.append(
                {
                    "spdxElementId": target_id,
                    "relatedSpdxElement": package["SPDXID"],
                    "relationshipType": "DEPENDS_ON",
                }
            )

    toolchain_packages, toolchain_relationships = _toolchain_package_and_relationships(
        toolchain, target_ids.values()
    )
    packages.extend(toolchain_packages)
    relationships.extend(toolchain_relationships)
    seed = json.dumps(codemodel, sort_keys=True)
    document = _document(
        f"CLAP CMake SBOM for {project_name}", packages, files, relationships, seed
    )
    return _write(destination, document)
