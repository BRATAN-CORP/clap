from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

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
    std: Optional[str] = None
    c_std: Optional[str] = None
    cpp_std: Optional[str] = None
    artifact: str = "exe"
    sanitizers: List[str] = field(default_factory=list)
    warnings: bool = False
    warnings_as_errors: bool = False
    target: Optional[str] = None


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
        return [value]
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item for item in value
    ):
        raise ProjectError(f"{key} must be a string or a list of strings")
    return list(value)


def _bool(value, key: str) -> bool:
    if not isinstance(value, bool):
        raise ProjectError(f"{key} must be true or false")
    return value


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
        "entry",
        "output",
        "flags",
        "link_flags",
        "includes",
        "defines",
        "libraries",
        "library_paths",
        "std",
        "c_std",
        "cpp_std",
        "artifact",
        "sanitizers",
        "warnings",
        "warnings_as_errors",
        "target",
    }
    unknown = sorted(set(section) - allowed)
    if unknown:
        raise ProjectError(
            f"{config_path}: unknown [project] keys: " + ", ".join(unknown)
        )

    root = config_path.parent
    name = _string(section.get("name", "main"), "project.name")
    source_values = section.get("sources", section.get("entry", []))
    sources = [
        (root / source).resolve()
        for source in _string_list(source_values, "project.sources")
    ]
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
    if std is not None:
        std = _string(std, "project.std")
    if c_std is not None:
        c_std = _string(c_std, "project.c_std")
    if cpp_std is not None:
        cpp_std = _string(cpp_std, "project.cpp_std")
    artifact = _string(artifact, "project.artifact")
    if artifact not in {"exe", "object", "static", "shared"}:
        raise ProjectError(
            "project.artifact must be one of: exe, object, static, shared"
        )
    if target is not None:
        target = _string(target, "project.target")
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
        std,
        c_std,
        cpp_std,
        artifact,
        sanitizers,
        warnings,
        warnings_as_errors,
        target,
    )
