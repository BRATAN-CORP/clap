import glob
import re
import os
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Dict, List, Optional

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.9-3.10
    import tomli as tomllib


class ProjectError(ValueError):
    pass


@dataclass
class Project:
    root: Path
    config_path: Path
    name: str = "main"
    sources: List[Path] = field(default_factory=list)
    output: Optional[Path] = None
    flags: List[str] = field(default_factory=list)
    link_flags: List[str] = field(default_factory=list)
    includes: List[str] = field(default_factory=list)
    defines: List[str] = field(default_factory=list)
    libraries: List[str] = field(default_factory=list)
    library_paths: List[str] = field(default_factory=list)
    packages: List[str] = field(default_factory=list)
    vcpkg_root: Optional[str] = None
    vcpkg_triplet: Optional[str] = None
    std: Optional[str] = None
    c_std: Optional[str] = None
    cpp_std: Optional[str] = None
    artifact: str = "exe"
    sanitizers: List[str] = field(default_factory=list)
    warnings: bool = False
    warnings_as_errors: bool = False
    target: Optional[str] = None
    compiler: Optional[str] = None
    ninja: Optional[bool] = None
    jobs: Optional[int] = None
    compile_commands: bool = False
    sbom: bool = False
    object_cache: bool = False
    release: bool = False
    debug: bool = False
    platform_overrides: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)
    dependencies: Dict[str, Dict[str, str]] = field(default_factory=dict)
    dev_dependencies: Dict[str, Dict[str, str]] = field(default_factory=dict)
    version: str = "0.1.0"
    targets: List[Dict] = field(default_factory=list)
    link: List[str] = field(default_factory=list)
    generate: List[Dict] = field(default_factory=list)
    configure: List[Dict] = field(default_factory=list)
    checks: List[Dict] = field(default_factory=list)
    lto: Optional[str] = None
    unity: Optional[int] = None
    per_file: Dict[str, Dict] = field(default_factory=dict)
    features: list = field(default_factory=list)
    feature_defaults: dict = field(default_factory=dict)

    interface_includes: List[str] = field(default_factory=list)
    interface_defines: List[str] = field(default_factory=list)
    interface_link: List[str] = field(default_factory=list)
    interface_declared: bool = False
    adopted_with: Optional[str] = None
    pch: Optional[str] = None


# Keys a [[targets]] entry may override; anything else in the table is a typo
# and must fail loudly instead of being silently ignored.
TARGET_ALLOWED_KEYS = {
    "name",
    "sources",
    "exclude_sources",
    "entry",
    "output",
    "flags",
    "link_flags",
    "includes",
    "interface_includes",
    "defines",
    "libraries",
    "library_paths",
    "packages",
    "std",
    "c_std",
    "cpp_std",
    "artifact",
    "sanitizers",
    "target",
    "release",
    "debug",
    "link",
    "lto",
    "unity",
    "pch",
}


def _source_glob(root: Path, pattern: str) -> List[Path]:
    """Only the source expression is a pattern; the checkout path is literal."""
    paths = (root / match for match in glob.iglob(pattern, root_dir=root, recursive=True))
    return sorted(path.resolve() for path in paths if path.is_file())


def materialize_targets(project: Project) -> List[Project]:
    """Expand a project's [[targets]] array into one Project per target.

    A target key replaces the project-level value entirely when present;
    absent keys inherit. Replacement (not merging) is the rule because it is
    the only semantics a user can predict without reading the implementation —
    sharing common sources is one glob line away.
    """
    if not project.targets:
        return [project]
    materialized = []
    for target_table in project.targets:
        target_name = target_table["name"]
        updates: Dict = {"name": target_name, "targets": []}
        root = project.root

        def expand(values, key: str, require_match: bool) -> List[Path]:
            expanded = []
            for source in _string_list(values, key):
                if glob.has_magic(source):
                    matches = _source_glob(root, source)
                    if require_match and not matches:
                        raise ProjectError(
                            f"{project.config_path}: targets.{target_name}.{key} pattern matched no files: {source}"
                        )
                    expanded.extend(matches)
                else:
                    expanded.append((root / source).resolve())
            return list(dict.fromkeys(expanded))

        if "sources" in target_table or "entry" in target_table:
            source_values = target_table.get("sources", target_table.get("entry", []))
            sources = expand(source_values, "sources", require_match=True)
        else:
            sources = list(project.sources)
        # generated compilable sources compile into every target: generation is a
        # project concern and a target overriding its sources must not silently
        # orphan the generated files — the only semantics where [[generate]]
        # always works. headers join nothing: they are included, not compiled —
        # their ordering rides the ninja graph instead.
        from pathlib import PurePosixPath as _PPP
        compilable_suffixes = {".c", ".cc", ".cpp", ".cxx", ".C".lower()}
        for entry in project.generate:
            if _PPP(entry["output"]).suffix.lower() not in compilable_suffixes:
                continue
            if entry["output"] not in sources:
                sources.append(entry["output"])
        if "exclude_sources" in target_table:
            excluded = set(expand(target_table["exclude_sources"], "exclude_sources", require_match=False))
        elif sources is not project.sources:
            # Replacement sources must not inherit exclusions written against
            # the project-level list — a target listing its files explicitly
            # means exactly those files.
            excluded = set()
        else:
            excluded = None
        if excluded is not None:
            sources = [source for source in sources if source not in excluded]
        whole_archive = any("--whole-archive" in str(flag) for flag in (target_table.get("link_flags") or []))
        if not sources and not target_table.get("link") and not whole_archive:
            raise ProjectError(
                f"{project.config_path}: targets.{target_name} has no sources — "
                "list them or inherit project.sources by omitting the key"
            )
        updates["sources"] = sources

        if "output" in target_table:
            updates["output"] = (root / _string(target_table["output"], f"targets.{target_name}.output")).resolve()
        else:
            # A project-level output path shared by every target would overwrite
            # itself, and a bare <root>/<name> collides with the conventional
            # src-layout directories targets are usually named after. Multi-target
            # artifacts default to bin/<name> — predictable, collision-free, and
            # one directory holds everything the project produces.
            stem = target_name
            target_artifact = target_table.get("artifact", project.artifact)
            if target_artifact in {"static", "shared"} and not stem.startswith("lib"):
                stem = "lib" + stem
            updates["output"] = (root / "bin" / stem).resolve()

        for key in ("flags", "link_flags", "includes", "defines", "libraries", "library_paths", "packages", "sanitizers"):
            if key in target_table:
                updates[key] = _string_list(target_table[key], f"targets.{target_name}.{key}")
        if "interface_includes" in target_table:
            updates["interface_includes"] = _string_list(target_table["interface_includes"], f"targets.{target_name}.interface_includes")
        else:
            # None is the absence marker: a target whose table never mentions
            # interface_includes carries no scope information, and consumers
            # fall back to the legacy everything-propagates contract. an
            # explicit empty list means the opposite — extraction knew the
            # scopes and nothing propagates.
            updates["interface_includes"] = None
        for key in ("std", "c_std", "cpp_std", "target"):
            if key in target_table:
                updates[key] = _string(target_table[key], f"targets.{target_name}.{key}")
        if "artifact" in target_table:
            artifact = _string(target_table["artifact"], f"targets.{target_name}.artifact")
            if artifact not in {"exe", "object", "static", "shared", "asm", "preprocess"}:
                raise ProjectError(
                    f"targets.{target_name}.artifact must be one of: exe, object, static, shared, asm, preprocess"
                )
            updates["artifact"] = artifact
        if "lto" in target_table:
            updates["lto"] = _lto(target_table["lto"], project.config_path, f"targets.{target_name}.lto")
        if "pch" in target_table:
            updates["pch"] = _pch(target_table["pch"], project.config_path, f"targets.{target_name}.pch")
        if "unity" in target_table:
            updates["unity"] = _unity(target_table["unity"], project.config_path, f"targets.{target_name}.unity")
        for key in ("release", "debug"):
            if key in target_table:
                updates[key] = _bool(target_table[key], f"targets.{target_name}.{key}")
        if "link" in target_table:
            updates["link"] = _string_list(target_table["link"], f"targets.{target_name}.link")
        if updates.get("release", project.release) and updates.get("debug", project.debug):
            raise ProjectError(f"targets.{target_name}: release and debug cannot both be true")
        materialized.append(replace(project, **updates))
    return materialized


def order_targets(materialized: List[Project]) -> List[Project]:
    """Topologically sort materialized targets by their `link` edges so every
    linked library builds before the target that links it. Unknown names and
    cycles fail loudly — a silent unordered build would fail at the linker with
    a message that says nothing about the real mistake."""
    by_name = {candidate.name: candidate for candidate in materialized}
    for candidate in materialized:
        for dependency in candidate.link:
            if dependency not in by_name:
                raise ProjectError(
                    f"targets.{candidate.name}.link names unknown target {dependency!r} — "
                    "link entries must be names of sibling [[targets]]"
                )
            if dependency == candidate.name:
                raise ProjectError(f"targets.{candidate.name} cannot link itself")
            dep_artifact = by_name[dependency].artifact
            if dep_artifact not in {"static", "shared"}:
                raise ProjectError(
                    f"targets.{candidate.name}.link: {dependency!r} builds a {dep_artifact} artifact — "
                    "only static and shared libraries can be linked"
                )
    ordered: List[Project] = []
    permanent = set()
    temporary = set()

    def visit(node: Project, chain: tuple):
        if node.name in permanent:
            return
        if node.name in temporary:
            cycle = " -> ".join(chain + (node.name,))
            raise ProjectError(f"targets form a link cycle: {cycle}")
        temporary.add(node.name)
        for dependency in node.link:
            visit(by_name[dependency], chain + (node.name,))
        temporary.discard(node.name)
        permanent.add(node.name)
        ordered.append(node)

    for candidate in materialized:
        visit(candidate, ())
    return ordered


def find_config(start: Path) -> Optional[Path]:
    current = start.resolve()
    if current.is_file():
        current = current.parent
    while True:
        candidate = current / "clap.toml"
        if candidate.is_file():
            return candidate
        if current.parent == current:
            return None
        current = current.parent


def _string(value, key: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProjectError(f"{key} must be a non-empty string")
    return value


def _string_list(value, key: str) -> List[str]:
    if isinstance(value, str):
        if not value:
            raise ProjectError(f"{key} must be a non-empty string or a list of non-empty strings")
        return [value]
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise ProjectError(f"{key} must be a non-empty string or a list of non-empty strings")
    return list(value)


def _bool(value, key: str) -> bool:
    if not isinstance(value, bool):
        raise ProjectError(f"{key} must be true or false")
    return value


def _positive_int(value, key: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ProjectError(f"{key} must be a positive integer")
    return value


def _parse_dependency_table(data: dict, table_key: str, config_path: Path) -> Dict[str, Dict[str, str]]:
    dependencies_table = data.get(table_key, {})
    if not isinstance(dependencies_table, dict):
        raise ProjectError(f"{config_path}: [{table_key}] must be a table of tables")
    parsed: Dict[str, Dict[str, str]] = {}
    for dep_name, dep in dependencies_table.items():
        if not dep_name or any(sep in dep_name for sep in ("/", "\\", "..")):
            raise ProjectError(
                f"{config_path}: dependency name {dep_name!r} is invalid; use a plain directory-safe name"
            )
        if not isinstance(dep, dict):
            raise ProjectError(f"{config_path}: {table_key}.{dep_name} must be a table")
        unknown_dep_keys = sorted(set(dep) - {"url", "sha256", "include", "extra_includes", "sources", "file_path", "defines", "links", "github", "platforms", "archive_root", "hint", "path", "target", "git", "ref"})
        if unknown_dep_keys:
            raise ProjectError(
                f"{config_path}: unknown dependencies.{dep_name} keys: " + ", ".join(unknown_dep_keys)
            )
        dep_github = dep.get("github")
        dep_git = dep.get("git")
        if dep_git is not None:
            dep_git = _string(dep_git, f"{table_key}.{dep_name}.git")
            if not dep_git.startswith(("https://", "git@", "file://")):
                raise ProjectError(
                    f"{config_path}: {table_key}.{dep_name}.git must be an https, ssh, or file clone URL — "
                    "unauthenticated transports are not dependency sources"
                )
            if dep.get("url") or dep.get("sha256") or dep.get("path"):
                raise ProjectError(
                    f"{config_path}: {table_key}.{dep_name} cannot combine git with url/sha256/path — "
                    "one dependency, one source of truth"
                )
            dep_ref = dep.get("ref")
            if dep_ref is None:
                raise ProjectError(
                    f"{config_path}: {table_key}.{dep_name}.ref is required for git dependencies — "
                    "an unpinned moving target is not a dependency, it is a surprise"
                )
            dep_ref = _string(dep_ref, f"{table_key}.{dep_name}.ref")
            if not dep_ref:
                raise ProjectError(f"{config_path}: {table_key}.{dep_name}.ref must not be empty")
            entry = {"git": dep_git, "ref": dep_ref}
            dep_target = dep.get("target")
            if dep_target is not None:
                entry["target"] = _string(dep_target, f"{table_key}.{dep_name}.target")
            parsed[dep_name] = entry
            continue
        dep_path = dep.get("path")
        if dep_path is not None:
            dep_path = _string(dep_path, f"{table_key}.{dep_name}.path")
            if not dep_path:
                raise ProjectError(f"{config_path}: {table_key}.{dep_name}.path must not be empty")
            if dep.get("url") or dep.get("sha256"):
                raise ProjectError(
                    f"{config_path}: {table_key}.{dep_name} cannot combine path with url/sha256 — "
                    "a path dependency is built in place, nothing is downloaded"
                )
            entry = {"path": dep_path}
            dep_target = dep.get("target")
            if dep_target is not None:
                entry["target"] = _string(dep_target, f"{table_key}.{dep_name}.target")
            dep_base = config_path.parent
            resolved_dep = (dep_base / dep_path).resolve() if not os.path.isabs(dep_path) else Path(dep_path).resolve()
            entry["resolved_path"] = str(resolved_dep)
            parsed[dep_name] = entry
            continue
        dep_url = _string(dep.get("url", ""), f"{table_key}.{dep_name}.url")
        if not dep_url.startswith("https://"):
            raise ProjectError(
                f"{config_path}: {table_key}.{dep_name}.url must use https so downloads are authenticated"
            )
        dep_sha = _string(dep.get("sha256", ""), f"{table_key}.{dep_name}.sha256").lower()
        if len(dep_sha) != 64 or any(ch not in "0123456789abcdef" for ch in dep_sha):
            raise ProjectError(
                f"{config_path}: {table_key}.{dep_name}.sha256 must be a 64-character lowercase hex digest"
            )
        dep_include = dep.get("include")
        if dep_include is not None:
            dep_include = _string(dep_include, f"{table_key}.{dep_name}.include")
        entry = {"url": dep_url, "sha256": dep_sha}
        if dep_github is not None:
            entry["github"] = _string(dep_github, f"{table_key}.{dep_name}.github")
        if dep_include:
            entry["include"] = dep_include
        for passthrough in ("archive_root", "hint"):
            if dep.get(passthrough) is not None:
                entry[passthrough] = _string(dep[passthrough], f"{table_key}.{dep_name}.{passthrough}")
        dep_extra_includes = dep.get("extra_includes")
        if dep_extra_includes is not None:
            if not isinstance(dep_extra_includes, list) or not all(isinstance(x, str) for x in dep_extra_includes):
                raise ValueError(f"{table_key}.{dep_name}.extra_includes must be a list of strings")
            entry["extra_includes"] = list(dep_extra_includes)
        dep_file_path = dep.get("file_path")
        if dep_file_path is not None:
            dep_file_path = _string(dep_file_path, f"{table_key}.{dep_name}.file_path")
            fparts = dep_file_path.replace("\\", "/").split("/")
            if dep_file_path.startswith(("/", "\\")) or any(part in ("..", "") for part in fparts):
                raise ProjectError(
                    f"{config_path}: {table_key}.{dep_name}.file_path must be a relative path inside the dependency tree"
                )
            entry["file_path"] = dep_file_path
        dep_sources = dep.get("sources")
        if dep_sources is not None:
            source_list = _string_list(dep_sources, f"{table_key}.{dep_name}.sources")
            for source_entry in source_list:
                if source_entry.startswith(("/", "\\")) or ".." in source_entry.split("/"):
                    raise ProjectError(
                        f"{config_path}: {table_key}.{dep_name}.sources entries must be relative paths inside the dependency tree"
                    )
            entry["sources"] = source_list
        dep_defines = dep.get("defines")
        if dep_defines is not None:
            define_list = _string_list(dep_defines, f"{table_key}.{dep_name}.defines")
            for define_entry in define_list:
                define_name = define_entry.split(":", 1)[-1].split("=", 1)[0]
                if not define_name or any(ch.isspace() for ch in define_name):
                    raise ProjectError(
                        f"{config_path}: {table_key}.{dep_name}.defines entries must name a macro, optionally platform-prefixed as windows:NAME, linux:NAME, or macos:NAME"
                    )
                if ":" in define_entry:
                    prefix = define_entry.split(":", 1)[0]
                    if prefix not in {"windows", "linux", "macos"}:
                        raise ProjectError(
                            f"{config_path}: {table_key}.{dep_name}.defines platform prefix {prefix!r} is unsupported; use windows, linux, or macos"
                        )
            entry["defines"] = define_list
        dep_links = dep.get("links")
        if dep_links is not None:
            link_list = _string_list(dep_links, f"{table_key}.{dep_name}.links")
            for link_entry in link_list:
                library_name = link_entry.split(":", 1)[-1]
                if not library_name or any(ch.isspace() for ch in library_name):
                    raise ProjectError(
                        f"{config_path}: {table_key}.{dep_name}.links entries must name a library, optionally platform-prefixed as windows:name, linux:name, or macos:name"
                    )
                if ":" in link_entry:
                    prefix = link_entry.split(":", 1)[0]
                    if prefix not in {"windows", "linux", "macos"}:
                        raise ProjectError(
                            f"{config_path}: {table_key}.{dep_name}.links platform prefix {prefix!r} is unsupported; use windows, linux, or macos"
                        )
            entry["links"] = link_list
        dep_platforms = dep.get("platforms")
        if dep_platforms is not None:
            platform_list = _string_list(dep_platforms, f"{table_key}.{dep_name}.platforms")
            for platform_entry in platform_list:
                if platform_entry not in {"windows", "linux", "macos"}:
                    raise ProjectError(
                        f"{config_path}: {table_key}.{dep_name}.platforms entry {platform_entry!r} is unsupported; use windows, linux, or macos"
                    )
            entry["platforms"] = platform_list
        parsed[dep_name] = entry

    return parsed


def load_project(start: Path) -> Optional[Project]:
    config_path = find_config(start)
    if not config_path:
        return None
    try:
        data = tomllib.loads(config_path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ProjectError(f"{config_path}: invalid TOML: {exc}") from exc
    section = data.get("project", {})
    if not isinstance(section, dict):
        raise ProjectError(f"{config_path}: [project] must be a table")
    allowed = {
        "name",
        "sources",
        "exclude_sources",
        "entry",
        "output",
        "flags",
        "link_flags",
        "includes",
        "defines",
        "libraries",
        "library_paths",
        "packages",
        "vcpkg_root",
        "vcpkg_triplet",
        "std",
        "c_std",
        "cpp_std",
        "artifact",
        "sanitizers",
        "warnings",
        "warnings_as_errors",
        "target",
        "compiler",
        "ninja",
        "jobs",
        "compile_commands",
        "sbom",
        "object_cache",
        "release",
        "debug",
        "platform",
        "version",
        "lto",
        "unity",
        "pch",
        "adopted_with",
    }
    unknown = sorted(set(section) - allowed)
    if unknown:
        raise ProjectError(
            f"{config_path}: unknown [project] keys: " + ", ".join(unknown)
        )

    root = config_path.parent
    name = _string(section.get("name", "main"), "project.name")

    def expand_paths(values, key: str, require_match: bool) -> List[Path]:
        expanded = []
        for source in _string_list(values, key):
            if glob.has_magic(source):
                matches = _source_glob(root, source)
                if require_match and not matches:
                    raise ProjectError(
                        f"{config_path}: {key} pattern matched no files: {source}"
                    )
                expanded.extend(matches)
            else:
                expanded.append((root / source).resolve())
        return list(dict.fromkeys(expanded))

    source_values = section.get("sources", section.get("entry", []))
    sources = expand_paths(source_values, "project.sources", require_match=True)
    excluded = set(
        expand_paths(
            section.get("exclude_sources", []),
            "project.exclude_sources",
            require_match=False,
        )
    )
    sources = [source for source in sources if source not in excluded]
    output_value = section.get("output")
    output = (
        (root / _string(output_value, "project.output")).resolve()
        if output_value
        else None
    )
    flags = _string_list(section.get("flags", []), "project.flags")
    link_flags = _string_list(section.get("link_flags", []), "project.link_flags")
    includes = _string_list(section.get("includes", []), "project.includes")
    defines = _string_list(section.get("defines", []), "project.defines")
    libraries = _string_list(section.get("libraries", []), "project.libraries")
    library_paths = _string_list(
        section.get("library_paths", []), "project.library_paths"
    )
    packages = _string_list(section.get("packages", []), "project.packages")
    dependencies = _parse_dependency_table(data, "dependencies", config_path)
    dev_dependencies = _parse_dependency_table(data, "dev-dependencies", config_path)
    overlap = sorted(set(dependencies) & set(dev_dependencies))
    if overlap:
        raise ProjectError(
            f"{config_path}: dependency names declared in both [dependencies] and [dev-dependencies]: "
            + ", ".join(overlap)
            + " — a name means one thing; pick the table that matches its use"
        )
    platform_table = section.get("platform", {})
    if not isinstance(platform_table, dict):
        raise ProjectError(f"{config_path}: project.platform must be a table")
    platform_overrides = {}
    platform_keys = {
        "flags",
        "link_flags",
        "includes",
        "defines",
        "libraries",
        "library_paths",
        "packages",
        "sources",
        "exclude_sources",
    }
    for platform_name, override in platform_table.items():
        if platform_name not in {"windows", "linux", "macos"}:
            raise ProjectError(
                f"{config_path}: project.platform.{platform_name} is unsupported; use windows, linux, or macos"
            )
        if not isinstance(override, dict):
            raise ProjectError(
                f"{config_path}: project.platform.{platform_name} must be a table"
            )
        unknown_platform_keys = sorted(set(override) - platform_keys)
        if unknown_platform_keys:
            raise ProjectError(
                f"{config_path}: unknown project.platform.{platform_name} keys: "
                + ", ".join(unknown_platform_keys)
            )
        platform_values = {
            key: _string_list(
                override.get(key, []), f"project.platform.{platform_name}.{key}"
            )
            for key in sorted(platform_keys)
            if key in override
        }
        # platform sources are real sources: globs expand against the project
        # tree exactly like base sources, so a windows unit selection spells
        # itself the same way the base list does. a pattern matching nothing
        # fails loudly — a typo'd platform file is a missing object at link
        # time otherwise, the worst shape of configuration error.
        if "sources" in platform_values:
            platform_values["sources"] = expand_paths(
                platform_values["sources"],
                f"project.platform.{platform_name}.sources",
                require_match=True,
            )
        if "exclude_sources" in platform_values:
            platform_values["exclude_sources"] = set(expand_paths(
                platform_values["exclude_sources"],
                f"project.platform.{platform_name}.exclude_sources",
                require_match=False,
            ))
        platform_overrides[platform_name] = platform_values
    configure_table = data.get("configure", [])
    if isinstance(configure_table, dict):
        configure_table = [configure_table]
    if not isinstance(configure_table, list) or not all(isinstance(item, dict) for item in configure_table):
        raise ProjectError(f"{config_path}: [[configure]] must be an array of tables")
    validated_configure = []
    for entry in configure_table:
        input_value = entry.get("input")
        if not isinstance(input_value, str) or not input_value.strip():
            raise ProjectError(f"{config_path}: every [[configure]] entry needs an input template path")
        configure_output = entry.get("output")
        if not isinstance(configure_output, str) or not configure_output.strip():
            raise ProjectError(f"{config_path}: every [[configure]] entry needs an output path")
        for value, kind in ((input_value, "input"), (configure_output, "output")):
            # normalize first: cmake's own path arithmetic collapses
            # algebra/cuda/../../x into x, and a path whose dot-dots cancel
            # inside the tree never leaves the project — osqp writes its
            # algebra outputs exactly this way. the containment verdict
            # belongs to the resolved path, never the raw spelling.
            import posixpath
            normalized = posixpath.normpath(value)
            rel = Path(normalized)
            if rel.is_absolute() or ".." in rel.parts:
                raise ProjectError(f"{config_path}: configure {kind} {value!r} must stay inside the project")
            if kind == "input" and not (root / rel).is_file():
                raise ProjectError(f"{config_path}: configure input template not found: {value!r}")
            if normalized != value:
                if kind == "input":
                    input_value = normalized
                else:
                    configure_output = normalized
        raw_vars = entry.get("vars", {})
        if not isinstance(raw_vars, dict) or not all(isinstance(k, str) and isinstance(v, (str, int, bool)) for k, v in raw_vars.items()):
            raise ProjectError(f"{config_path}: configure vars must be a table of string/integer/boolean values")
        validated_configure.append({
            "input": input_value,
            "output": configure_output,
            "vars": {key: str(value) for key, value in raw_vars.items()},
        })

    check_table = data.get("check", [])
    if isinstance(check_table, dict):
        check_table = [check_table]
    if not isinstance(check_table, list) or not all(isinstance(item, dict) for item in check_table):
        raise ProjectError(f"{config_path}: [[check]] must be an array of tables")
    validated_checks = []
    seen_check_vars = set()
    import re as _re
    for entry in check_table:
        kinds = [kind for kind in ("include", "function", "symbol", "library", "package", "source", "type_size", "endian_big", "endian_little", "struct_member", "linker_flag") if kind in entry]
        if len(kinds) != 1:
            raise ProjectError(f"{config_path}: every [[check]] entry needs exactly one of include/function/symbol/library/package/source/type_size/endian_big/endian_little/struct_member/linker_flag")
        kind = kinds[0]
        subject = entry[kind]
        if not isinstance(subject, str) or not subject.strip():
            raise ProjectError(f"{config_path}: check {kind} must name a non-empty header/function/symbol")
        headers = entry.get("headers", [])
        if isinstance(headers, str):
            headers = [headers]
        if not isinstance(headers, list) or not all(isinstance(h, str) for h in headers):
            raise ProjectError(f"{config_path}: check headers must be a list of header paths")
        if kind == "include":
            default_var = "HAVE_" + _re.sub(r"[^A-Z0-9]", "_", subject.upper())
        else:
            default_var = "HAVE_" + _re.sub(r"[^A-Z0-9]", "_", subject.upper())
        var = entry.get("var", default_var)
        # leading-underscore vars are legal configuration: feature test
        # macros are exactly that shape (_GNU_SOURCE is the canonical one),
        # and libevent's cmake probes them under their own names.
        # mixed-case tails are rare but real upstream spelling — jq's
        # AC_C_BIGENDIAN branch defines IEEE_MC68k, and rejecting the case
        # would reject the macro autoconf itself documents.
        if not isinstance(var, str) or not _re.match(r"^_?[A-Z][A-Za-z0-9_]*$", var):
            raise ProjectError(f"{config_path}: check var {var!r} must be an UPPER_SNAKE_CASE define name")
        if var in seen_check_vars:
            raise ProjectError(f"{config_path}: duplicate check var {var!r}")
        seen_check_vars.add(var)
        define_flag_value = entry.get("define", False)
        if not isinstance(define_flag_value, bool):
            raise ProjectError(f"{config_path}: check define must be true or false")
        link_libs = entry.get("link", [])
        if isinstance(link_libs, str):
            link_libs = [link_libs]
        if not isinstance(link_libs, list) or not all(isinstance(lib, str) for lib in link_libs):
            raise ProjectError(f"{config_path}: check link must be a library name or list of names")
        if link_libs and kind != "function":
            raise ProjectError(f"{config_path}: check link only means anything on function probes — AC_CHECK_LIB's shape")
        validated_checks.append({
            "kind": kind,
            "subject": subject.strip(),
            "headers": headers,
            "var": var,
            # autoconf's other output shape: instead of a config.h the project
            # compiles with -DHAVE_* straight from the probe results (the
            # @DEFS@ idiom — tmux is the canonical tree). define = true marks
            # the probe for compile-line emission instead of substitution.
            "define": define_flag_value,
            "link": link_libs,
            "lang": entry.get("lang", "c"),
            # AC_SEARCH_LIBS tries a bare link, then each candidate alone.
            # Without search, the entire link list is required together.
            "search": bool(entry.get("search", False)),
        })
        check_defines = entry.get("defines", [])
        if isinstance(check_defines, str):
            check_defines = [check_defines]
        if isinstance(check_defines, list) and check_defines and all(isinstance(d, str) for d in check_defines):
            validated_checks[-1]["defines"] = check_defines
        if kind == "struct_member":
            struct_type = entry.get("struct_type", "")
            if not isinstance(struct_type, str) or not struct_type.strip():
                raise ProjectError(f"{config_path}: struct_member check {var!r} needs a struct_type naming the aggregate")
            validated_checks[-1]["struct_type"] = struct_type.strip()
    vcpkg_root = section.get("vcpkg_root")
    vcpkg_triplet = section.get("vcpkg_triplet")
    if vcpkg_root is not None:
        vcpkg_root = _string(vcpkg_root, "project.vcpkg_root")
    if vcpkg_triplet is not None:
        vcpkg_triplet = _string(vcpkg_triplet, "project.vcpkg_triplet")
    std = section.get("std")
    c_std = section.get("c_std")
    cpp_std = section.get("cpp_std")
    artifact = section.get("artifact", "exe")
    sanitizers = _string_list(section.get("sanitizers", []), "project.sanitizers")
    warnings = _bool(section.get("warnings", False), "project.warnings")
    warnings_as_errors = _bool(
        section.get("warnings_as_errors", False), "project.warnings_as_errors"
    )
    target = section.get("target")
    compiler = section.get("compiler")
    ninja = _bool(section["ninja"], "project.ninja") if "ninja" in section else None
    jobs_value = section.get("jobs")
    jobs = _positive_int(jobs_value, "project.jobs") if jobs_value is not None else None
    compile_commands = _bool(
        section.get("compile_commands", False), "project.compile_commands"
    )
    sbom = _bool(section.get("sbom", False), "project.sbom")
    object_cache = _bool(section.get("object_cache", False), "project.object_cache")
    release = _bool(section.get("release", False), "project.release")
    version = section.get("version", "0.1.0")
    if not isinstance(version, str) or not version.strip():
        raise ProjectError("project.version must be a non-empty string")
    debug = _bool(section.get("debug", False), "project.debug")
    if release and debug:
        raise ProjectError("project.release and project.debug cannot both be true")
    if std is not None:
        std = _string(std, "project.std")
    if c_std is not None:
        c_std = _string(c_std, "project.c_std")
    if cpp_std is not None:
        cpp_std = _string(cpp_std, "project.cpp_std")
    artifact = _string(artifact, "project.artifact")
    if artifact not in {"exe", "object", "static", "shared", "asm", "preprocess"}:
        raise ProjectError(
            "project.artifact must be one of: exe, object, static, shared, asm, preprocess"
        )
    if target is not None:
        target = _string(target, "project.target")
    if compiler is not None:
        compiler = _string(compiler, "project.compiler")
    targets_table = data.get("targets", [])
    if not isinstance(targets_table, list) or not all(isinstance(item, dict) for item in targets_table):
        raise ProjectError(f"{config_path}: [[targets]] must be an array of tables")
    seen_target_names = set()
    for target_table in targets_table:
        target_name = target_table.get("name")
        if not isinstance(target_name, str) or not target_name.strip():
            raise ProjectError(f"{config_path}: every [[targets]] entry needs a non-empty name")
        if any(sep in target_name for sep in ("/", "\\", "..")):
            raise ProjectError(
                f"{config_path}: target name {target_name!r} is invalid; use a plain directory-safe name"
            )
        if target_name in seen_target_names:
            raise ProjectError(f"{config_path}: duplicate target name {target_name!r}")
        seen_target_names.add(target_name)
        unknown_target_keys = sorted(set(target_table) - TARGET_ALLOWED_KEYS)
        if unknown_target_keys:
            raise ProjectError(
                f"{config_path}: unknown targets.{target_name} keys: " + ", ".join(unknown_target_keys)
            )
    if targets_table and output_value:
        raise ProjectError(
            f"{config_path}: project.output cannot be combined with [[targets]] — "
            "a single output path shared by every target would overwrite itself; set output per target"
        )
    seen_target_outputs = {}
    for target_table in targets_table:
        target_output = target_table.get("output")
        if isinstance(target_output, str):
            resolved_output = str((root / target_output).resolve()) if not os.path.isabs(target_output) else str(Path(target_output).resolve())
        else:
            stem = target_table["name"]
            artifact_kind = target_table.get("artifact", artifact or "exe")
            if artifact_kind in {"static", "shared"} and not stem.startswith("lib"):
                stem = "lib" + stem
            resolved_output = str((root / "bin" / stem).resolve())
            # artifact-kind truth: a shared library and an executable sharing
            # a stem never collide on disk — libinput.so and libinput coexist
            # in every meson tree spelling both. the collision guard compares
            # what the build actually writes, suffix included.
            if artifact_kind == "shared":
                resolved_output += ".so"
            elif artifact_kind == "static":
                resolved_output += ".a"
        previous = seen_target_outputs.get(resolved_output)
        if previous is not None:
            raise ProjectError(
                f"{config_path}: targets {previous!r} and {target_table['name']!r} share output {resolved_output} — "
                "one would overwrite the other on every build"
            )
        seen_target_outputs[resolved_output] = target_table["name"]
    generate_table = data.get("generate", [])
    if not isinstance(generate_table, list) or not all(isinstance(item, dict) for item in generate_table):
        raise ProjectError(f"{config_path}: [[generate]] must be an array of tables")
    SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".c++"}
    seen_outputs = set()
    validated_generate = []
    for entry in generate_table:
        if not isinstance(entry.get("command"), str) or not entry["command"].strip():
            raise ProjectError(f"{config_path}: every [[generate]] entry needs a non-empty command")
        output_value = entry.get("output")
        if not isinstance(output_value, str) or not output_value.strip():
            raise ProjectError(f"{config_path}: every [[generate]] entry needs an output path")
        output_path = Path(output_value)
        if output_path.is_absolute() or ".." in output_path.parts:
            raise ProjectError(
                f"{config_path}: generate output {output_value!r} must stay inside the project"
            )
        resolved_output = (root / output_path).resolve()
        if not resolved_output.is_relative_to(root.resolve()):
            raise ProjectError(
                f"{config_path}: generate output {output_value!r} escapes the project"
            )
        HEADER_SUFFIXES = {".h", ".hh", ".hpp", ".hxx"}
        if resolved_output.suffix.lower() not in SOURCE_SUFFIXES | HEADER_SUFFIXES:
            raise ProjectError(
                f"{config_path}: generate output {output_value!r} is neither a compilable source nor a header — "
                "code generation produces .c/.cpp files or .h/.hpp headers"
            )
        if resolved_output in seen_outputs:
            raise ProjectError(f"{config_path}: duplicate generate output {output_value!r}")
        seen_outputs.add(resolved_output)
        inputs_value = entry.get("inputs", [])
        if isinstance(inputs_value, str):
            inputs_value = [inputs_value]
        if not isinstance(inputs_value, list) or not all(isinstance(i, str) for i in inputs_value):
            raise ProjectError(f"{config_path}: generate inputs must be a string or list of strings")
        validated_generate.append(
            {
                "command": entry["command"],
                "output": resolved_output,
                "inputs": [(root / i).resolve() for i in inputs_value],
                "cwd": root.resolve(),
            }
        )
        # generated sources compile like hand-written ones: they join the project
        # sources so targets inherit them through the ordinary materialize path.
        # generated HEADERS join nothing — they are included, not compiled; the
        # builder orders every compile behind their generation instead.
        if resolved_output.suffix.lower() in SOURCE_SUFFIXES and resolved_output not in sources:
            sources.append(resolved_output)
    interface_table = data.get("interface", {}) or {}
    if not isinstance(interface_table, dict):
        raise ProjectError("interface must be a table")
    for key in interface_table:
        if key not in {"includes", "defines", "link"}:
            raise ProjectError(
                "unknown interface key '" + str(key) + "' — the interface table declares what "
                "consumers receive: includes, defines, link"
            )
    interface_includes = _string_list(interface_table.get("includes", []), "interface.includes")
    interface_defines = _string_list(interface_table.get("defines", []), "interface.defines")
    interface_link = _string_list(interface_table.get("link", []), "interface.link")
    for entry in interface_includes:
        if os.path.isabs(entry) or ".." in PurePosixPath(entry).parts:
            raise ProjectError(
                "interface.includes entries must stay inside the project — got '" + entry + "'"
            )
    interface_declared = bool(interface_table)
    features_raw = data.get("features", {})
    if not isinstance(features_raw, dict):
        raise ProjectError(f"{config_path}: [features] must be a table")
    feature_names = []
    for feature_name in features_raw:
        if not isinstance(feature_name, str) or not re.match(r"^[a-z][a-z0-9_-]*$", feature_name):
            raise ProjectError(f"{config_path}: feature name {feature_name!r} must be lowercase-kebab or snake_case")
        feature_names.append(feature_name)

    per_file_raw = data.get("per-file", {})
    if not isinstance(per_file_raw, dict):
        raise ProjectError(f"{config_path}: [per-file] must be a table")
    per_file = {}
    for file_key, file_table in per_file_raw.items():
        if not isinstance(file_table, dict):
            raise ProjectError(f"{config_path}: per-file.{file_key} must be a table")
        unknown_file_keys = sorted(set(file_table) - {"flags", "if", "unless", "feature"})
        if unknown_file_keys:
            raise ProjectError(
                f"{config_path}: unknown per-file.{file_key} keys: " + ", ".join(unknown_file_keys)
            )
        if os.path.isabs(file_key) or ".." in PurePosixPath(file_key).parts:
            raise ProjectError(
                f"{config_path}: per-file.{file_key} must name a project-relative file inside the tree"
            )
        if_key = file_table.get("if")
        unless_key = file_table.get("unless")
        for cond_key, cond_val in (("if", if_key), ("unless", unless_key)):
            if cond_val is not None and not isinstance(cond_val, str):
                raise ProjectError(f"{config_path}: per-file.{file_key}.{cond_key} must be a probe variable name string")
        if if_key and unless_key:
            raise ProjectError(f"{config_path}: per-file.{file_key} cannot carry both if and unless — one condition per unit")
        feature_key = file_table.get("feature")
        if feature_key is not None:
            if not isinstance(feature_key, str):
                raise ProjectError(f"{config_path}: per-file.{file_key}.feature must be a feature name string")
            if feature_key not in feature_names:
                raise ProjectError(
                    f"{config_path}: per-file.{file_key}.feature names {feature_key!r} but no [features] table declares it"
                )
        per_file[file_key] = {
            "flags": _string_list(file_table.get("flags", []), f"per-file.{file_key}.flags"),
            "if": if_key,
            "unless": unless_key,
            "feature": feature_key,
        }

    return Project(
        root,
        config_path,
        name,
        sources,
        output,
        flags,
        link_flags,
        includes,
        defines,
        libraries,
        library_paths,
        packages,
        vcpkg_root,
        vcpkg_triplet,
        std,
        c_std,
        cpp_std,
        artifact,
        sanitizers,
        warnings,
        warnings_as_errors,
        target,
        compiler,
        ninja,
        jobs,
        compile_commands,
        sbom,
        object_cache,
        release,
        debug,
        platform_overrides,
        dependencies,
        dev_dependencies=dev_dependencies,
        version=version,
        targets=targets_table,
        generate=validated_generate,
        configure=validated_configure,
        checks=validated_checks,
        unity=_unity(section.get("unity"), config_path, "project.unity"),
        per_file=per_file,
        features=feature_names,
        feature_defaults={name: value for name, value in features_raw.items() if value},
        pch=_pch(section.get("pch"), config_path, "project.pch"),
        interface_includes=interface_includes,
        interface_defines=interface_defines,
        interface_link=interface_link,
        interface_declared=interface_declared,
        lto=_lto(section.get("lto"), config_path, "project.lto"),
        adopted_with=section.get("adopted_with"),
    )


def _lto(value, config_path, key):
    """Normalize the lto setting: true means thin (the modern default — full
    LTO's whole-program memory cost is a build-time regression most projects
    never opted into), false or absent means off. Anything else fails loudly:
    a misspelled mode must not silently disable the optimization."""
    if value is None or value is False:
        return None
    if value is True:
        return "thin"
    if isinstance(value, str) and value in {"thin", "full"}:
        return value
    raise ProjectError(
        f"{config_path}: {key} must be true, false, \"thin\", or \"full\" — got {value!r}"
    )


def _unity(value, config_path, key):
    """Normalize the unity setting: true means the cmake-style default batch
    of eight translation units, an integer sets the batch size directly,
    false or absent compiles every file its own unit. Zero and negatives are
    rejected — a batch of nothing is a typo, not a choice."""
    if value is None or value is False:
        return None
    if value is True:
        return 8
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    raise ProjectError(
        f"{config_path}: {key} must be true, false, or a positive batch size — got {value!r}"
    )



def _pch(value, config_path, key):
    """precompiled header: the heavy prologue every translation unit shares —
    standard library, platform headers, the project's own stable core. parsed
    once, reused everywhere. the value is a project-relative header path;
    anything fancier is a design smell, not a feature gap."""
    if value in (None, False):
        return None
    if not isinstance(value, str) or not value.strip():
        raise ProjectError(f"{key} in {config_path} must be a project-relative header path")
    import os
    from pathlib import PurePosixPath
    if os.path.isabs(value) or ".." in PurePosixPath(value).parts:
        raise ProjectError(f"{key} in {config_path} must stay inside the project tree")
    suffix = PurePosixPath(value).suffix.lower()
    if suffix not in {".h", ".hh", ".hpp", ".hxx"}:
        raise ProjectError(f"{key} in {config_path} must name a header (.h/.hh/.hpp/.hxx), got {value}")
    return value


def _target_platform(target: Optional[str] = None) -> str:
    if target:
        normalized = target.lower()
        if "windows" in normalized or normalized.startswith("win"):
            return "windows"
        if "darwin" in normalized or "macos" in normalized or "apple" in normalized:
            return "macos"
        if "linux" in normalized:
            return "linux"
        if "wasm" in normalized:
            return "wasm"
        return "unknown"
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    return "unknown"


def apply_platform_overrides(project: Project, target: Optional[str] = None) -> Project:
    platform_name = _target_platform(target)
    override = project.platform_overrides.get(platform_name)
    if not override:
        return project
    updates = {}
    exclusions = set()
    for key, values in override.items():
        if key == "exclude_sources":
            # exclusion subtracts — it cannot ride the append merge every other
            # key uses. glob-adopted trees need exactly this: sources = ["*.c"]
            # picks up the win32 units, and the posix build must subtract them
            # rather than re-listing the whole tree by hand.
            exclusions.update(values)
            continue
        updates[key] = [*getattr(project, key), *values]
    if exclusions:
        merged_sources = updates.get("sources", list(project.sources))
        updates["sources"] = [source for source in merged_sources if source not in exclusions]
    return replace(project, **updates)
