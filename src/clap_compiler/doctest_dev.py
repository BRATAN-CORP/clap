"""Pinned doctest single-header bootstrap.

doctest is a single self-contained header; CLAP downloads it once into the
user cache with SHA-256 verification, exactly like the Zig toolchain, and
injects the include directory automatically when a translation unit includes
<doctest/doctest.h>. No git submodule, no system package, no manual setup.
"""

import hashlib
from pathlib import Path

DOCTEST_VERSION = "2.4.11"
DOCTEST_URL = "https://raw.githubusercontent.com/doctest/doctest/v2.4.11/doctest/doctest.h"
DOCTEST_SHA256 = "44faa038e9c3f9728efbda143748d01124ea0a27f4bf78f35a15d8fab2e039fb"


def doctest_include_dir(cache_root: Path, allow_download: bool = True):
    """Return the include directory that contains ``doctest/doctest.h``.

    Downloads and hash-verifies the pinned header on first use. Returns None
    when the header is unavailable and downloads are disabled or fail.
    """
    root = Path(cache_root) / "doctest" / DOCTEST_VERSION
    header = root / "doctest" / "doctest.h"
    if header.is_file():
        if _sha256(header) == DOCTEST_SHA256:
            return root
        header.unlink()
    if not allow_download:
        return None
    try:
        root.mkdir(parents=True, exist_ok=True)
        (root / "doctest").mkdir(parents=True, exist_ok=True)
        import urllib.request

        with urllib.request.urlopen(DOCTEST_URL, timeout=30) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != DOCTEST_SHA256:
            return None
        header.write_bytes(data)
    except OSError:
        return None
    return root if header.is_file() else None


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


_DOCTEST_INCLUDE_NEEDLE = "doctest/doctest.h"


def uses_doctest(source: Path) -> bool:
    """Cheap textual probe: does this translation unit include doctest?"""
    try:
        text = Path(source).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return _DOCTEST_INCLUDE_NEEDLE in text
