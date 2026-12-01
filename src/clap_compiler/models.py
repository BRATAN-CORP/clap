from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class Toolchain:
    name: str
    compiler: str
    linker: Optional[str] = None
    version: str = "unknown"
    source: str = "system"
    environment: Optional[Dict[str, str]] = None


@dataclass
class Diagnostic:
    severity: str
    message: str
    file: Optional[str] = None
    line: Optional[int] = None
    column: Optional[int] = None
    code: Optional[str] = None


@dataclass
class BuildResult:
    success: bool
    command: List[str] = field(default_factory=list)
    output: Optional[Path] = None
    diagnostics: List[Diagnostic] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    toolchain: Optional[Toolchain] = None
    error: Optional[str] = None
    commands: List[List[str]] = field(default_factory=list)
    timing: Dict[str, float] = field(default_factory=dict)
