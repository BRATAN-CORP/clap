"""Lightweight cache-location helpers shared by toolchains and object caching."""

import os
import sys
from pathlib import Path


def cache_root() -> Path:
    override = os.environ.get("CLAP_CACHE")
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Local") / "CLAP"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "CLAP"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "clap"
