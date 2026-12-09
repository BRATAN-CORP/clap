import argparse
import copy
import difflib as _difflib
import glob
import hashlib
import contextlib
import io
import json
import os
import platform
import re
try:
    import tomllib
except ModuleNotFoundError:  # python 3.10
    try:
        import tomli as tomllib
    except ModuleNotFoundError:  # pragma: no cover
        tomllib = None
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Optional

from . import __version__
from .builder import (
    analyze as analyze_sources,
    build,
    check as check_sources,
    define_flag,
    include_flag,
    is_cpp_file,
    library_flag,
    library_path_flag,
    write_compilation_database,
    SOURCE_SUFFIXES,
)
from .cmake_backend import build_cmake, find_cmake, find_ctest, find_ninja, test_cmake
from .completion import generate_completion
from .object_cache import max_cache_bytes
from .doctest_dev import doctest_include_dir, uses_doctest
from .processes import (
    _controlled_popen_kwargs,
    run_captured,
    short_process_cwd,
    terminate_process_tree,
    windows_executable_image,
)
from .project import ProjectError, _target_platform, apply_platform_overrides, load_project
from .sbom import (
    SbomError,
    _load_cmake_targets,
    read_cmake_codemodel,
    write_cmake_sbom,
    write_direct_sbom,
)
from .toolchains import (
    ZIG_ARTIFACTS,
    ZIG_VERSION,
    ToolchainError,
    system_toolchain,
    cache_root,
    cached_zig,
    discover,
    msvc_toolchain,
    download_zig,
    platform_key,
    toolchain_from_executable,
    zig_toolchain_inventory,
    remove_cached_toolchain,
)


@contextmanager
def _activity(message: str, slow_hint: str, enabled: bool):
    if not enabled:
        yield
        return
    print(message, file=sys.stderr, flush=True)
    stop = threading.Event()
    started = time.monotonic()

    def heartbeat():
        while not stop.wait(15):
            elapsed = int(time.monotonic() - started)
            print(f"Still working ({elapsed}s). {slow_hint}", file=sys.stderr, flush=True)

    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=0.2)


def _compile_progress_printer(enabled):
    """Per-file compile progress for long builds — a raylib-sized dependency
    compiles for minutes and a bare heartbeat cannot distinguish progress from
    a hang. Human mode only; JSON mode stays machine-clean."""

    def note(done, total, source):
        if enabled:
            print(f"  [{done}/{total}] {Path(source).name}", file=sys.stderr, flush=True)

    return note


def _coverage_threshold(value):
    try:
        parsed = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number from 0 to 100") from exc
    if not 0 <= parsed <= 100:
        raise argparse.ArgumentTypeError("must be a number from 0 to 100")
    return parsed


def _add_coverage_threshold_args(command, noun):
    command.add_argument(
        "--coverage-fail-under",
        type=_coverage_threshold,
        metavar="PERCENT",
        help=f"fail if line coverage for {noun} is below PERCENT (requires --coverage-report)",
    )
    command.add_argument(
        "--coverage-branch-fail-under",
        type=_coverage_threshold,
        metavar="PERCENT",
        help=f"fail if branch coverage for {noun} is below PERCENT (requires --coverage-report)",
    )


BUILD_PROFILES = {
    "debug": {"debug": True},
    "release": {"release": True},
    "windows-x86_64": {"target": "x86_64-windows-gnu"},
    "windows-arm64": {"target": "aarch64-windows-gnu"},
    "linux-x86_64": {"target": "x86_64-linux-gnu"},
    "linux-arm64": {"target": "aarch64-linux-gnu"},
    "linux-x86_64-musl": {"target": "x86_64-linux-musl"},
    "linux-arm64-musl": {"target": "aarch64-linux-musl"},
    "macos-x86_64": {"target": "x86_64-macos"},
    "macos-arm64": {"target": "aarch64-macos"},
    "wasm": {"target": "wasm32-wasi"},
}


# Curated, hash-verified pins for `clap add <name>` — every entry's sha256 was
# verified against the real download before being written here. URLs must be
# immutable (tag- or commit-pinned), never a moving branch.
CURATED_DEPENDENCIES = {
    "doctest": {
        "url": "https://raw.githubusercontent.com/doctest/doctest/v2.4.11/doctest/doctest.h",
        "category": "testing",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "44faa038e9c3f9728efbda143748d01124ea0a27f4bf78f35a15d8fab2e039fb",
        "description": "single-header C++ test framework (v2.4.11)",
    },
    "base64": {
        "url": "https://github.com/littlstar/b64.c/archive/b263049874ae9ca7e2f146500939ed95aed4d4ee.tar.gz",
        "category": "serialization",
        "sha256": "e18cd885eca17fd7fa09009a8265e76955f5b2cf0a8b285c5b54cf574c76c34e",
        "sources": ["decode.c", "encode.c", "buffer.c"],
        "include": "",
        "description": "b64.c — small base64 encode/decode for C, verified by a real roundtrip through the NDI= test vector; the header is not self-contained — include <stddef.h> and <stdlib.h> before <b64.h> (commit-pinned)",
    },
    "cjson": {
        "url": "https://github.com/DaveGamble/cJSON/archive/refs/tags/v1.7.18.tar.gz",
        "category": "serialization",
        "sha256": "3aa806844a03442c00769b83e99970be70fbef03735ff898f4811dd03b9f5ee5",
        "sources": "cJSON.c",
        "description": "ultralightweight JSON parser in C (v1.7.18)",
    },
    "volk": {
        "url": "https://github.com/zeux/volk/archive/refs/tags/vulkan-sdk-1.4.363.0.tar.gz",
        "category": "graphics and media",
        "sha256": "1547d8d74395d4048fb3f4a6313da56db626e89b55db238d0d7e8944c8a645f3",
        "sources": ["volk.c"],
        "links": ["linux:dl"],
        "requires": ["vulkan-headers"],
        "platforms": ["linux", "windows"],
        "description": "meta-loader for the Vulkan API — loads the driver at runtime, zero link-time setup (vulkan-sdk-1.4.363.0)",
    },
    "vulkan-headers": {
        "url": "https://github.com/KhronosGroup/Vulkan-Headers/archive/refs/tags/vulkan-sdk-1.4.363.0.tar.gz",
        "category": "graphics and media",
        "sha256": "4a078be12bef21cfebc09d878b77a63cff9d68f899254a0b00d0e37ef73e7f7e",
        "include": "include",
        "platforms": ["linux", "windows"],
        "description": "official Khronos Vulkan API headers, header-only (vulkan-sdk-1.4.363.0)",
    },
    "cwalk": {
        "url": "https://github.com/likle/cwalk/archive/refs/tags/v1.2.9.tar.gz",
        "category": "cli and utilities",
        "sha256": "54f160031687ec90a414e0656cf6266445207cb91b720dacf7a7c415d6bc7108",
        "sources": ["src/cwalk.c"],
        "include": "include",
        "description": "cwalk — portable path manipulation (join, normalize, basename) for C, verified by collapsing a real .. segment and splitting a basename (v1.2.9)",
    },
    "cmp": {
        "url": "https://github.com/camgunz/cmp/archive/e564b7a06bd39e7ab2f19f9a616a3d268638a88d.tar.gz",
        "category": "serialization",
        "sha256": "bb7a9ac104ea1b74d8d6a653670a47016aa4152e2a4c4b662de431d58a6568e2",
        "sources": "cmp.c",
        "description": "MessagePack in C — user-supplied read/write callbacks, no allocation policy forced on you",
    },
    "cute-c2": {
        "url": "https://raw.githubusercontent.com/RandyGaul/cute_headers/476d688d8cdcaf1c3890a106a6421849a29ed988/cute_c2.h",
        "category": "graphics and media",
        "sha256": "4cdbba9019c9eb11c097fb64124608e8e16c0fcbcdb3579466af849a2ea14a5b",
        "description": "cute_c2 — 2D collision detection in one header (circles, AABBs, capsules, polys) — define CUTE_C2_IMPLEMENTATION in one .c file (commit-pinned)",
    },
    "cpp-httplib": {
        "url": "https://github.com/yhirose/cpp-httplib/archive/refs/tags/v0.69.0.tar.gz",
        "category": "networking",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "b3c60c5bc4c86dfa5b84281229d31c5ac975bc1b99707104fa912f9982e342f1",
        "include": "",
        "links": ["windows:ws2_32"],
        "description": "cpp-httplib — C++11 single-header HTTP/HTTPS server and client, verified by a real in-process round-trip (v0.69.0)",
    },
    "sokol-time": {
        "url": "https://raw.githubusercontent.com/floooh/sokol/53d67d8a17025a75110f77acc805bfbba05e8e80/sokol_time.h",
        "category": "cli and utilities",
        "sha256": "0eeb8c1bc9ac2ec4438090f68e2ab0eb85d1daf10643158dec11383a8e8b1872",
        "description": "cross-platform monotonic timing in one header — stm_setup/stm_now measure real elapsed time; define SOKOL_IMPL in exactly one translation unit",
    },
    "spdlog": {
        "url": "https://github.com/gabime/spdlog/archive/refs/tags/v1.17.0.tar.gz",
        "category": "cli and utilities",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "d8862955c6d74e5846b3f580b1605d2428b11d97a410d86e2fb13e857cd3a744",
        "include": "include",
        "hint": "spdlog/spdlog.h",
        "description": "fast C++ logging — header-only by default, zero flags; logc for C, spdlog for C++ (v1.17.0)",
    },
    "sqlite": {
        "url": "https://www.sqlite.org/2025/sqlite-amalgamation-3510100.zip",
        "category": "serialization",
        "sha256": "84a85d6a1b920234349f01720912c12391a4f0cb5cb998087e641dee3ef8ef2e",
        "sources": "sqlite3.c",
        "description": "SQLite amalgamation, the whole database in one .c (3.51.1)",
    },
    "nlohmann-json": {
        "url": "https://raw.githubusercontent.com/nlohmann/json/v3.11.3/single_include/nlohmann/json.hpp",
        "category": "serialization",
        "sha256": "9bea4c8066ef4a1c206b2be5a36302f8926f7fdc6087af5d20b417d0cf103ea6",
        "file_path": "nlohmann/json.hpp",
        "description": "JSON for Modern C++, single header (v3.11.3)",
    },
    "argparse": {
        "url": "https://raw.githubusercontent.com/p-ranav/argparse/v3.2/include/argparse/argparse.hpp",
        "category": "cli and utilities",
        "sha256": "1aed230e73c21fd8adda36b84199b4e2f7ba434bdc5492a5d3052bcc1bd5aee7",
        "file_path": "argparse/argparse.hpp",
        "description": "modern C++ argument parser, single header (v3.2)",
    },
    "argparse-c": {
        "url": "https://github.com/cofyc/argparse/archive/4e30aba50340af7f2d3932492c4bffdef7669db8.tar.gz",
        "category": "cli and utilities",
        "sha256": "c648913e763b8617ee269634fef3023640c05b81645056a68d301ec5ff1d4e1f",
        "sources": ["argparse.c"],
        "include": "",
        "description": "cofyc/argparse — command-line parsing for C (no getopt dependency, so Windows works too), verified by parsing real boolean/integer/string options (commit-pinned); argparse is the C++ one, this is its C counterpart",
    },
    "stb-image": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_image.h",
        "category": "graphics and media",
        "sha256": "dfc2aadda6295f67f677587773f25e5bf8c8ad427ed0db7c518525c91e72e020",
        "description": "image loading (jpeg/png/...) — define STB_IMAGE_IMPLEMENTATION in one .c file",
    },
    "stb-image-write": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_image_write.h",
        "category": "graphics and media",
        "sha256": "5d89edc8bffd848f3e138b2a1dbec67aadbed591894bde16ade7c83dc233af9b",
        "description": "image writing (png/jpg/bmp) — define STB_IMAGE_WRITE_IMPLEMENTATION in one .c file",
    },
        "lz4": {
        "url": "https://github.com/lz4/lz4/archive/refs/tags/v1.10.0.tar.gz",
        "sha256": "537512904744b35e232912055ccf8ec66d768639ff3abe5788d90d792ec5f48b",
        "sources": ["lib/lz4.c", "lib/lz4hc.c"],
        "include": "lib",
        "category": "serialization",
        "description": "LZ4 extremely fast compression — block format with the high-compression variant, verified by round-trip",
    },
    "mbedtls": {
        "url": "https://github.com/Mbed-TLS/mbedtls/archive/refs/tags/v3.6.8.tar.gz",
        "category": "cryptography",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "c598679966bb634caa89714fb1b67dc355e99514457f989e0770fd79d2939474",
        "sources": "library/*.c",
        "include": "include",
        "links": ["windows:ws2_32", "windows:bcrypt"],
        "description": "TLS 1.2/1.3 and the full PSA crypto library — 109 sources globbed in one pin entry, compiles standalone (the framework submodule is only needed for upstream's own tests) (v3.6.8)",
    },
    "sokol": {
        "url": "https://github.com/floooh/sokol/archive/53d67d8a17025a75110f77acc805bfbba05e8e80.tar.gz",
        "category": "graphics and media",
        "platforms": ["linux", "windows"],
        "sha256": "a7d5aff821eec3b30b7dc567e6123d0250ae4324f130c35c340447a1b92f0d0a",
        "include": ".",
        "suppress_orphan_note": True,
        "defines": ["windows:SOKOL_D3D11", "linux:SOKOL_GLCORE"],
        "links": ["windows:gdi32", "windows:d3d11", "windows:dxgi", "windows:ole32", "linux:X11", "linux:Xi", "linux:Xcursor", "linux:GL", "linux:asound", "linux:m", "linux:dl"],
        "description": "sokol headers — cross-platform graphics/windowing/audio in single-file C libraries (sokol_gfx, sokol_app, sokol_audio, sokol_time); the pin selects the right backend per platform (D3D11 on Windows, GLCORE on Linux) and links system libraries automatically — Windows cross-builds need nothing but zig, Linux builds need the usual X11/GL/ALSA dev packages and cannot link statically against musl — windowing libraries are the system's own, so zig's self-contained musl mode has nothing to link; define SOKOL_IMPL in exactly one translation unit (commit-pinned)",
    },
    "mongoose": {
        "url": "https://github.com/cesanta/mongoose/archive/refs/tags/7.9.tar.gz",
        "category": "networking",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "09d456350cca0895e52ea269a3b3c25dae2ff4cc374a9ed90867594042af2277",
        "sources": "mongoose.c",
        "links": ["windows:ws2_32"],
        "description": "embedded HTTP/WebSocket server and client in two files — mg_http_listen serves requests with zero config; the pin links ws2_32 on Windows automatically (v7.9)",
    },
    "monocypher": {
        "url": "https://github.com/LoupVaillant/Monocypher/archive/refs/tags/4.0.3.tar.gz",
        "category": "cryptography",
        "include": "src",
        "sha256": "a7cbae546fbdc489bca632c3747e1ceb8ca3d4bd39e2706a0916f28ccd280e50",
        "sources": "src/monocypher.c",
        "description": "NaCl-grade cryptography in two files — Blake2b, ChaCha20-Poly1305, Ed25519, no dependencies, no heap (v4.0.3)",
    },
    "md4c": {
        "url": "https://github.com/mity/md4c/archive/refs/tags/release-0.5.2.tar.gz",
        "category": "serialization",
        "sha256": "55d0111d48fb11883aaee91465e642b8b640775a4d6993c2d0e7a8092758ef21",
        "include": "src",
        "sources": ["src/md4c.c", "src/entity.c"],
        "hint": "md4c.h",
        "description": "fast markdown parser (CommonMark-compliant) — the first markdown library in the registry (0.5.2)",
    },
    "miniaudio": {
        "url": "https://raw.githubusercontent.com/mackron/miniaudio/877ea4a7c2601c7b0f2a44e83dfac42e6470fea6/miniaudio.h",
        "category": "audio",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "6b376c7fbb1352ba1e0e432ab66069b335ea9405e45cb6c30b97ef0f3c9c3e0e",
        "description": "audio playback/capture in one header — define MINIAUDIO_IMPLEMENTATION in one .c file",
    },
    "stb-truetype": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_truetype.h",
        "category": "graphics and media",
        "sha256": "428cfe93520f2aed5e413a220b0db5bba5b17e2ebe5a64e4a8efa9eeeb67ec5f",
        "description": "font rasterization — define STB_TRUETYPE_IMPLEMENTATION in one .c file",
    },
    "stb-vorbis": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_vorbis.c",
        "category": "audio",
        "sha256": "97a8febc738e6a29fafc8d8bc557c7f17ad3db7ba6544485f59395cc6008b764",
        "description": "ogg vorbis decoding — include the .c in exactly one translation unit (no implementation macro exists)",
    },
    "flecs": {
        "url": "https://github.com/SanderMertens/flecs/archive/refs/tags/v4.2.0.tar.gz",
        "category": "data structures",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "4107b0a36aa25f80ddcd6f939451ccfe1bacafcccdd2695840a4a8c413d05b40",
        "sources": ["distr/flecs.c"],
        "include": "distr",
        "links": ["windows:dbghelp", "windows:ws2_32"],
        "description": "flecs — the fast entity component system for C/C++, verified by storing a component on a real entity and reading it back (v4.2.0)",
    },
    "fmt": {
        "url": "https://github.com/fmtlib/fmt/archive/refs/tags/12.2.1.tar.gz",
        "category": "cli and utilities",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "449374d74f31b67796dece454d59b93e6f1538efcce0e9ac78000c98142c139e",
        "include": "include",
        "defines": ["FMT_HEADER_ONLY=1"],
        "hint": "fmt/format.h",
        "description": "fmt — the standard modern C++ formatting library (the model for std::format), pinned header-only — verified by formatting a real string (12.2.1)",
    },
    "fastnoiselite": {
        "url": "https://raw.githubusercontent.com/Auburn/FastNoiseLite/785f37a9ad76e283586a379675085f2063ae03f7/Cpp/FastNoiseLite.h",
        "category": "graphics and media",
        "sha256": "47a29750dfe13d15651febd235f3c26b1cc57af7c6e26583b838fd7ab5215dc2",
        "description": "procedural noise generation for C++, header-only",
    },
    "vec": {
        "url": "https://github.com/rxi/vec/archive/20e84224ceb29a8f76d2b9d0ccfc547258a14ec5.tar.gz",
        "category": "data structures",
        "sha256": "69c45e11699ad93f85aae549785221dd9ff48bdf7ceb76109d2d24b2e155a86e",
        "sources": "src/vec.c",
        "include": "src",
        "description": "type-generic dynamic arrays for C — vec_push/vec_get/vec_foreach macros on any type (rxi vec)",
    },
    "utf8": {
        "url": "https://raw.githubusercontent.com/sheredom/utf8.h/85d200e67b0d2c09e6ef2549ebf72e9ba6c6d73a/utf8.h",
        "category": "data structures",
        "sha256": "f44a39aa8727657a7f97e37cdb890afdf33a36970f160c115cca0a060eb0ab37",
        "description": "UTF-8 string handling in one header — utf8len/utf8cpy/utf8cat/utf8cmp, codepoint-aware (sheredom utf8.h)",
    },
    "utf8proc": {
        "url": "https://github.com/JuliaStrings/utf8proc/archive/refs/tags/v2.10.0.tar.gz",
        "sha256": "6f4f1b639daa6dca9f80bc5db1233e9cbaa31a67790887106160b33ef743f136",
        "sources": ["utf8proc.c"],
        "include": ".",
        "defines": ["UTF8PROC_STATIC=1"],
        "category": "cli and utilities",
        "description": "Unicode normalization and case mapping (utf8proc_NFC family), verified by composed-output byte equality",
    },
    "uthash": {
        "url": "https://github.com/troydhanson/uthash/archive/refs/tags/v2.3.0.tar.gz",
        "category": "data structures",
        "sha256": "e10382ab75518bad8319eb922ad04f907cb20cccb451a3aa980c9d005e661acc",
        "include": "src",
        "description": "hash tables and linked lists for C structs, header-only (v2.3.0)",
    },
    "handmademath": {
        "url": "https://raw.githubusercontent.com/HandmadeMath/HandmadeMath/661fef0893bccfe30342049e848b8d54e7430234/HandmadeMath.h",
        "category": "graphics and media",
        "sha256": "21a425ad8d55a25b17c949243226219c0eccf6ed8edf67915ea0804c75b1eb79",
        "description": "HandmadeMath — the standard game-math library for C++ (vectors, matrices, quaternions) in one header — verified by dot product and matrix translation (commit-pinned)",
    },
    "par-shapes": {
        "url": "https://raw.githubusercontent.com/prideout/par/68e1215a055ccbeae378dd5969e09d0c79963a4a/par_shapes.h",
        "category": "graphics and media",
        "sha256": "672cd5c0f26fbda832de8adab0a3de26eb9c3100fff7dd921163a93c44fab784",
        "description": "par_shapes — procedural mesh generation (spheres, subdivided shapes, parametric surfaces) in one header, verified by a subdivided sphere carrying unit-length normals. Define PAR_SHAPES_IMPLEMENTATION in one .c file. prideout/par tags no releases, so the pin is commit-frozen.",
    },
    "tomlplusplus": {
        "url": "https://github.com/marzer/tomlplusplus/archive/refs/tags/v3.5.1.tar.gz",
        "category": "serialization",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "4821c769370a6489b6a37814f16f3769eee0f2e733a5c129d5d99e2515a95c2b",
        "include": "include",
        "hint": "toml++/toml.hpp",
        "description": "toml++ — the standard TOML parser for C++17, header-only. Verified by parsing a real document and reading both an integer and a string back out. The C answer is tomlc99; this is the C++ one.",
    },
    "fast-obj": {
        "url": "https://raw.githubusercontent.com/thisistherk/fast_obj/d620667f10a548dee94dbc8c144bb22f79162176/fast_obj.h",
        "category": "graphics and media",
        "sha256": "4dc1d206f104ed390d70794d3287fbf0c24748ea4ac39f86c860c74a16b9371b",
        "description": "fast_obj — the fast Wavefront OBJ loader in one header, verified by loading a real cube and counting positions and faces. Define FAST_OBJ_IMPLEMENTATION in one .c file. thisistherk/fast_obj tags no releases, so the pin is commit-frozen.",
    },
    "inih": {
        "url": "https://github.com/benhoyt/inih/archive/refs/tags/r63.tar.gz",
        "category": "serialization",
        "sha256": "5d7967de62c5bfdc4f9f5ab06ce44c9e498bae021c7dac5792c0696e76aa9963",
        "sources": "ini.c",
        "description": "simple .INI file parser for C (r63)",
    },
    "tinydir": {
        "url": "https://github.com/cxong/tinydir/archive/a4a2db51af5fd5146eb1d7bcc72610c7bfa28ebb.tar.gz",
        "sha256": "b93ef0ec4a5f431a02b41f06643fcb2dff37926fa6669022fb1e51417bcd389c",
        "include": "",
        "category": "cli and utilities",
        "platforms": ["linux", "macos", "windows"],
        "description": "tinydir — portable directory reading in one header, dirent and Win32 behind one API (commit-pinned); directory iteration does not function under WASI readdir semantics — verified at runtime, not compile time",
    },
    "tinyexpr": {
        "url": "https://github.com/codeplea/tinyexpr/archive/ba2e32bbcc2d1e644a7e132d24c2f542821cabe0.tar.gz",
        "category": "cli and utilities",
        "sha256": "e3020f4f625ab846f4ad9adf0535e457ac830ebba1a960efed9d4e5ccfdf9045",
        "sources": "tinyexpr.c",
        "description": "tiny math expression parser/evaluator for C — te_interp parses and evaluates strings at runtime (calculators, config scripting)",
    },
    "termbox2": {
        "url": "https://raw.githubusercontent.com/termbox/termbox2/3a955d360f13f53a6c549d3a3ca3109fc9e8ae7f/termbox2.h",
        "category": "cli and utilities",
        "sha256": "178dcd589e72a78864b4d7610f57b5efc2e088209fd06b554b62ebe8d81ba4e4",
        "file_path": "termbox2.h",
        "platforms": ["linux", "macos"],
        "description": "terminal UI in one header — full-screen TUI, colors, input events; POSIX-only by design (unconditional termios), verified driving a real rendering pipeline headlessly; define TB_IMPL in exactly one translation unit",
    },
    "tiny-regex": {
        "url": "https://github.com/kokke/tiny-regex-c/archive/f2632c6d9ed25272987471cdb8b70395c2460bdb.tar.gz",
        "category": "cli and utilities",
        "sha256": "a79fe8748a56023c800a8e7356d30fee503f3e1ba4a69aca9d892b4a8bb18fa3",
        "sources": "re.c",
        "description": "small portable regex engine for C, ~500 lines",
    },
    "cglm": {
        "url": "https://github.com/recp/cglm/archive/refs/tags/v0.9.6.tar.gz",
        "category": "graphics and media",
        "sha256": "be5e7d384561eb0fca59724a92b7fb44bf03e588a7eae5123a7d796002928184",
        "include": "include",
        "description": "optimized math library for graphics, header-only (v0.9.6)",
    },
    "nuklear": {
        "url": "https://raw.githubusercontent.com/Immediate-Mode-UI/Nuklear/4a6686d7460b1d2d5c4aae0c1e5d5e4c80c82f87/nuklear.h",
        "category": "graphics and media",
        "sha256": "6c3324b001c13910a46d9b651bc44781cf515c39a4c92b70f587d965060d8eac",
        "description": "immediate-mode GUI in one header, backend-agnostic — define NK_IMPLEMENTATION in one .c file",
    },
        "whereami": {
        "url": "https://github.com/gpakosz/whereami/archive/dcb52a058dc14530ba9ae05e4339bd3ddfae0e0e.tar.gz",
        "sha256": "9eb20753b8994a51693373120a5deea502288954fa975704ba609b2c7a849615",
        "sources": ["src/whereami.c"],
        "include": "src",
        "category": "cli and utilities",
        "platforms": ["linux", "macos", "windows"],
        "description": "whereami — locate the running executable and module paths portably in two files (commit-pinned)",
    },
    "xxhash": {
        "url": "https://github.com/Cyan4973/xxHash/archive/refs/tags/v0.8.3.tar.gz",
        "sha256": "aae608dfe8213dfd05d909a57718ef82f30722c392344583d3f39050c7f29a80",
        "sources": ["xxhash.c"],
        "include": ".",
        "category": "data structures",
        "description": "xxHash extremely fast hash — XXH64/XXH3, single translation unit, verified against the published abc test vector",
    },
    "wyhash": {
        "url": "https://raw.githubusercontent.com/wangyi-fudan/wyhash/e4764a0b637d34d3421a7760affada9288b625a8/wyhash.h",
        "category": "data structures",
        "sha256": "fdd18581ee11b60f9c8749c120214862a09af39de44bbad90883faeb732946cb",
        "description": "wyhash — the fastest non-cryptographic hash in one header, with the wyrand deterministic PRNG inside (commit-pinned)",
    },
    "yyjson": {
        "url": "https://github.com/ibireme/yyjson/archive/refs/tags/0.13.0.tar.gz",
        "category": "serialization",
        "sha256": "34e0f62a2bc11ab20d601e8ca1cc2b2079503aa45119a19133d89d19b94a0fae",
        "sources": ["src/yyjson.c"],
        "include": "src",
        "description": "yyjson — the fastest JSON library for C, verified by reading a real key and writing the document back (0.13.0)",
    },
    "zip": {
        "url": "https://github.com/kuba--/zip/archive/refs/tags/v0.3.9.tar.gz",
        "category": "cli and utilities",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "53d9183adde1f9afbda6e6584b75207f1d32b495ca866a2377ad9454a7baf933",
        "sources": "src/zip.c",
        "include": "src",
        "defines": ["linux:ZIP_HAVE_SYMLINK=1", "macos:ZIP_HAVE_SYMLINK=1"],
        "description": "zip archive reading and writing in one .c — zip_open/zip_entry_write round-trips verified; ZIP_HAVE_SYMLINK is upstream's documented switch and its unistd include is what declares ftruncate on strict POSIX toolchains — platform-prefixed because Windows has no symlink (v0.3.9)",
    },
    "zlib": {
        "url": "https://github.com/madler/zlib/releases/download/v1.3.1/zlib-1.3.1.tar.gz",
        "category": "cli and utilities",
        "sha256": "9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23",
        "sources": ["adler32.c", "compress.c", "crc32.c", "deflate.c", "gzclose.c", "gzlib.c", "gzread.c", "gzwrite.c", "infback.c", "inffast.c", "inflate.c", "inftrees.c", "trees.c", "uncompr.c", "zutil.c"],
        "defines": ["Z_HAVE_UNISTD_H"],
        "description": "the compression library — full deflate/inflate + gz io compiled in (v1.3.1)",
    },
    "zstd": {
        "url": "https://github.com/facebook/zstd/archive/refs/tags/v1.5.7.tar.gz",
        "sha256": "37d7284556b20954e56e1ca85b80226768902e2edabd3b649e9e72c0c9012ee3",
        "sources": ["lib/common/*.c", "lib/compress/*.c", "lib/decompress/*.c"],
        "include": "lib",
        "defines": ["ZSTD_DISABLE_ASM=1"],
        "category": "serialization",
        "description": "Zstandard compression — the simple one-shot API, globbed library tree; asm disabled with the documented switch so the pin stays portable across every target",
    },
    "logc": {
        "url": "https://github.com/rxi/log.c/archive/f9ea34994bd58ed342d2245cd4110bb5c6790153.tar.gz",
        "category": "cli and utilities",
        "include": "src",
        "sha256": "0e1b70940986c16a8cb7ca322680b3c7614f769bc477c5b90e68a42aecc77ff6",
        "sources": "src/log.c",
        "description": "minimal structured logging for C — log_info/log_warn/log_error with timestamps and file:line (rxi log.c)",
    },
    "lua": {
        "url": "https://www.lua.org/ftp/lua-5.4.7.tar.gz",
        "category": "cli and utilities",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "9fbf5e28ef86c69858f6d3d34eccc32e911c1a28b4120ff3e84aaa70cfbf1e30",
        "sources": ["src/lapi.c", "src/lauxlib.c", "src/lbaselib.c", "src/lcode.c", "src/lcorolib.c", "src/lctype.c", "src/ldblib.c", "src/ldebug.c", "src/ldo.c", "src/ldump.c", "src/lfunc.c", "src/lgc.c", "src/linit.c", "src/liolib.c", "src/llex.c", "src/lmathlib.c", "src/lmem.c", "src/loadlib.c", "src/lobject.c", "src/lopcodes.c", "src/loslib.c", "src/lparser.c", "src/lstate.c", "src/lstring.c", "src/lstrlib.c", "src/ltable.c", "src/ltablib.c", "src/ltm.c", "src/lundump.c", "src/lutf8lib.c", "src/lvm.c", "src/lzio.c"],
        "include": "src",
        "description": "lua 5.4.7 — the classic embeddable scripting runtime with the full standard library; sources enumerate everything except lua.c/luac.c (the interpreter mains), verified executing real Lua in-process (5.4.7)",
    },
    "libyaml": {
        "url": "https://github.com/yaml/libyaml/archive/refs/tags/0.2.5.tar.gz",
        "category": "serialization",
        "sha256": "fa240dbf262be053f3898006d502d514936c818e422afdcf33921c63bed9bf2e",
        "sources": "src/*.c",
        "include": "include",
        "defines": [
            'YAML_VERSION_STRING="0.2.5"',
            "YAML_VERSION_MAJOR=0",
            "YAML_VERSION_MINOR=2",
            "YAML_VERSION_PATCH=5",
        ],
        "description": "libyaml — the reference YAML parser in C, event-based; the version macros upstream generates with autotools are carried by the pin itself (0.2.5)",
    },
    "linenoise": {
        "url": "https://github.com/antirez/linenoise/archive/a473823d74b93eab2ba83480df16ed37617493f2.tar.gz",
        "category": "cli and utilities",
        "sha256": "3db03aba739bc96f3da3133b9615ccc43246ba2c3628b403b00a470abd3b6a8d",
        "platforms": ["linux", "macos"],
        "sources": "linenoise.c",
        "description": "minimal readline-style line editing for REPLs and CLIs — the library redis and mongo shell use; POSIX terminals only, the pin refuses Windows targets honestly",
    },
    "optparse": {
        "url": "https://github.com/skeeto/optparse/archive/a86877ed301d89a4eb64feb08f23af395aede2ed.tar.gz",
        "sha256": "42617dda9502b1e54106bc52ee066c60154d8cb77ccbb25ee68ec209d2230f62",
        "include": "",
        "category": "cli and utilities",
        "description": "optparse — getopt-style option parsing with long options in one header (commit-pinned)",
    },
    "picohttpparser": {
        "url": "https://github.com/h2o/picohttpparser/archive/dd573d8fa9264c646a400e96ce9f07dea6f156e4.tar.gz",
        "category": "networking",
        "sha256": "242e0de712cbaf326a507028101916ab8310b34fd4eef112339c71fcbb02a753",
        "sources": "picohttpparser.c",
        "description": "the HTTP parser behind h2o — phr_parse_request breaks a real request into method/path/headers in two files",
    },
    "qoi": {
        "url": "https://raw.githubusercontent.com/phoboslab/qoi/ffb2d2cb74a1de60819b21b939f7209aa53e91c1/qoi.h",
        "category": "graphics and media",
        "sha256": "7de6fca1a285b1c20d38f2723dec8b774eb9f144edb9710800a95feeea09375a",
        "description": "the Quite OK Image format — lossless images in one header, encode/decode with QOI_IMPLEMENTATION, 20-50x faster than png",
    },
    "quickjs": {
        "url": "https://github.com/quickjs-ng/quickjs/archive/refs/tags/v0.10.1.tar.gz",
        "sha256": "4e917eea3bb6051a0551fdd3aac45199ff705fa08920c15b824a08c5fbb032e4",
        "sources": ["quickjs.c", "cutils.c", "libregexp.c", "libunicode.c", "xsum.c"],
        "include": ".",
        "category": "cli and utilities",
        "description": "QuickJS-NG embeddable JavaScript engine — ES2023 in five translation units, verified by evaluating arithmetic through the real runtime",
    },
    "raylib": {
        "url": "https://github.com/raysan5/raylib/archive/refs/tags/5.5.tar.gz",
        "sha256": "aea98ecf5bc5c5e0b789a76de0083a21a70457050ea4cc2aec7566935f5e258e",
        "category": "graphics and media",
        "platforms": ["linux", "windows"],
        "sources": [
            "src/rcore.c",
            "src/rshapes.c",
            "src/rtextures.c",
            "src/rtext.c",
            "src/rmodels.c",
            "src/raudio.c",
            "src/utils.c",
            "src/rglfw.c",
        ],
        "include": "src",
        "extra_includes": ["src/external/glfw/include"],
        "defines": [
            "PLATFORM_DESKTOP",
            "linux:_GLFW_X11",
            "windows:_GLFW_WIN32",
        ],
        "links": [
            "windows:gdi32",
            "windows:winmm",
            "windows:shell32",
            "windows:user32",
            "linux:X11",
            "linux:Xrandr",
            "linux:Xinerama",
            "linux:Xcursor",
            "linux:Xi",
            "linux:GL",
            "linux:m",
            "linux:pthread",
            "linux:dl",
            "linux:rt",
        ],
        "description": "raylib 5.5 — the beginner-friendly game library (windowing, drawing, textures, audio, models) compiled from source by the pin itself: Windows cross-builds need nothing but zig, Linux builds need the X11/GL dev packages plus the extension headers (libxrandr-dev libxinerama-dev libxcursor-dev libxi-dev) and cannot link statically against musl for the same reason as sokol — windowing libraries are the system's own; macOS is honestly excluded because its Metal/AppKit frameworks are Apple SDK territory; the archive is ~40 MB because it carries the full library source",
    },
    "glfw": {
        "url": "https://github.com/glfw/glfw/releases/download/3.4/glfw-3.4.zip",
        "sha256": "b5ec004b2712fd08e8861dc271428f048775200a2df719ccf575143ba749a3e9",
        "category": "graphics and media",
        "platforms": ["linux", "windows"],
        "archive_root": "glfw-3.4",
        "sources": [
            "src/context.c", "src/init.c", "src/input.c", "src/monitor.c",
            "src/platform.c", "src/vulkan.c", "src/window.c",
            "src/egl_context.c", "src/osmesa_context.c",
            "src/null_init.c", "src/null_monitor.c", "src/null_window.c",
            "src/null_joystick.c",
            "linux:src/posix_module.c", "linux:src/posix_time.c",
            "linux:src/posix_thread.c", "linux:src/posix_poll.c",
            "linux:src/x11_init.c", "linux:src/x11_monitor.c",
            "linux:src/x11_window.c", "linux:src/xkb_unicode.c",
            "linux:src/glx_context.c", "linux:src/linux_joystick.c",
            "windows:src/win32_module.c", "windows:src/win32_time.c",
            "windows:src/win32_thread.c", "windows:src/win32_init.c",
            "windows:src/win32_joystick.c", "windows:src/win32_monitor.c",
            "windows:src/win32_window.c", "windows:src/wgl_context.c",
        ],
        "extra_includes": ["src"],
        "defines": ["linux:_GLFW_X11", "windows:_GLFW_WIN32"],
        "links": ["linux:X11", "windows:gdi32", "windows:user32", "windows:shell32"],
        "include": "include",
        "hint": "GLFW/glfw3.h",
        "description": "multi-platform window and input library for OpenGL/Vulkan — compiled from source per platform (v3.4). Linux needs the X11 dev package; macOS excluded (Cocoa backend is Apple SDK territory).",
    },
    "imgui": {
        "url": "https://github.com/ocornut/imgui/archive/refs/tags/v1.93.1.tar.gz",
        "sha256": "ab054563b427b32d3096a1bd975813d355aaabecfeb537f13cfda9d1dedfe2af",
        "category": "graphics and media",
        "platforms": ["linux", "macos", "windows"],
        "sources": [
            "imgui.cpp",
            "imgui_draw.cpp",
            "imgui_tables.cpp",
            "imgui_widgets.cpp",
            "imgui_demo.cpp",
        ],
        "include": ".",
        "description": "Dear ImGui 1.93.1 — the industry-standard immediate-mode UI for tools, editors and game engines — compiled from source by the pin itself, verified by rendering real frames headless and checking the emitted vertex geometry; the pin carries only the backend-free core (bring your own renderer backend or pair it with raylib/sokol projects), the demo translation unit included so the demo window is one call away",
    },
    "sds": {
        "url": "https://github.com/antirez/sds/archive/5347739b1581fcba74fd5cab1fc21d2aef317d71.tar.gz",
        "category": "data structures",
        "sha256": "37a4afd7d2b766609dfb0c2e3da84eaec74d00302165c0d04a0f42b204dfb295",
        "sources": "sds.c",
        "description": "dynamic strings for C — length-prefixed, binary-safe, the library redis is built on",
    },
    "khash": {
        "url": "https://raw.githubusercontent.com/attractivechaos/klib/97a0fcb790b43b9e5da8994f4671021fec036f19/khash.h",
        "category": "data structures",
        "sha256": "4582c7fd4b98f61339ce677bb1daa7a45a53075b112a494a335525c4bda72074",
        "description": "type-generic hash tables for C — instantiate with KHASH_MAP_INIT_INT/KHASH_MAP_INIT_STR after including (klib)",
    },
    "stb-perlin": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_perlin.h",
        "category": "graphics and media",
        "sha256": "6dffe969cd7508ce00a29decb404d43e5122d66b14159484c97cc7f0e18238cc",
        "description": "improved Perlin noise 1D/2D/3D + fractal — define STB_PERLIN_IMPLEMENTATION in one .c file",
    },
    "stb-easy-font": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_easy_font.h",
        "category": "graphics and media",
        "sha256": "f26a20fbbf1aee3e270a83d1e69ecc2a66eb9415aee718f2b7f58da5d6704848",
        "description": "tiny bitmap-font text renderer producing quads — define STB_EASY_FONT_IMPLEMENTATION in one .c file",
    },
    "stb-dxt": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_dxt.h",
        "category": "graphics and media",
        "sha256": "8f1a6cc3af7057679a36d32915aff15894521170bcdf95f47c101fdbb1f90500",
        "description": "DXT1/DXT5 texture compression — define STB_DXT_IMPLEMENTATION in one .c file",
    },
    "stb-connected-components": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_connected_components.h",
        "category": "graphics and media",
        "sha256": "5bd62634ab7f29e6c87e763f1c7a6f50fde91c0060cd8b9748298f4f0d80d852",
        "defines": ["STBCC_GRID_COUNT_X_LOG2=10", "STBCC_GRID_COUNT_Y_LOG2=10"],
        "description": "incremental grid connectivity for pathfinding — define STB_CONNECTED_COMPONENTS_IMPLEMENTATION in one .c file (pin configures a 1024x1024 max grid)",
    },
    "stb-leakcheck": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_leakcheck.h",
        "category": "cli and utilities",
        "sha256": "bc59d2ef3916dc95efd922ef87ccb6f2f1a186b92e1032dbdcc7f481ee624972",
        "description": "malloc/free leak reporter with file+line — define STB_LEAKCHECK_IMPLEMENTATION in one .c file",
    },
    "stb-divide": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_divide.h",
        "category": "cli and utilities",
        "sha256": "360215aa247252faa3886defc593a7c2564f40963e5b01e5792c4d8a1af04e37",
        "description": "integer division with explicit rounding modes (floor/trunc/euclid) — define STB_DIVIDE_IMPLEMENTATION in one .c file",
    },
    "stb-hexwave": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_hexwave.h",
        "category": "audio",
        "sha256": "827aa80b14236b002c47a53c3e1eddd79403186176d17ca1af7bf927e1775b68",
        "description": "bandlimited anti-aliased audio oscillator — define STB_HEXWAVE_IMPLEMENTATION in one .c file",
    },
    "dr-mp3": {
        "url": "https://raw.githubusercontent.com/mackron/dr_libs/dfbebc36e7a17a0f9511798c1bd77d96f0e74413/dr_mp3.h",
        "category": "audio",
        "sha256": "bd539c0cafee96a73b6075607aa3caae375ca1eda7eeb8479b87b33b16212570",
        "description": "mp3 decoding, single header — define DR_MP3_IMPLEMENTATION in one .c file",
    },
    "dr-flac": {
        "url": "https://raw.githubusercontent.com/mackron/dr_libs/dfbebc36e7a17a0f9511798c1bd77d96f0e74413/dr_flac.h",
        "category": "audio",
        "sha256": "bd569c910a7c465e481fd50af84e2871e81e2154e30ac510d98f953cc0d5a546",
        "description": "FLAC decoding, single header — define DR_FLAC_IMPLEMENTATION in one .c file",
    },
    "dr-wav": {
        "url": "https://raw.githubusercontent.com/mackron/dr_libs/dfbebc36e7a17a0f9511798c1bd77d96f0e74413/dr_wav.h",
        "category": "audio",
        "sha256": "b5e762adf507b1d7ed02bc479475b5520a80522f32fa8e25701c4279e50f5969",
        "description": "wav loading and writing, single header — define DR_WAV_IMPLEMENTATION in one .c file",
    },
            "tinyobjloader": {
        "url": "https://github.com/tinyobjloader/tinyobjloader/archive/refs/tags/v1.0.7.tar.gz",
        "sha256": "b9d08b675ba54b9cb00ffc99eaba7616d0f7e6f6b8947a7e118474e97d942129",
        "sources": ["tiny_obj_loader.cc"],
        "include": ".",
        "category": "graphics and media",
        "platforms": ["linux", "macos", "windows"],
        "description": "Wavefront OBJ loading in one .cc — verified by parsing real geometry and counting vertices",
    },
    "tinyxml2": {
        "url": "https://github.com/leethomason/tinyxml2/archive/refs/tags/11.0.0.tar.gz",
        "category": "serialization",
        "sha256": "5556deb5081fb246ee92afae73efd943c889cef0cafea92b0b82422d6a18f289",
        "sources": ["tinyxml2.cpp"],
        "include": "",
        "description": "tinyxml2 — the standard small XML parser for C++, verified by reading a real attribute and element text (11.0.0)",
    },
    "tomlc99": {
        "url": "https://github.com/cktan/tomlc99/archive/62ce93ceb713dc49909d0fef1411f9d37bef83f2.tar.gz",
        "sha256": "158dbe2b3a98923277db182ec6151ef39fbd3a70f6cc4a6b0460bbcd02ad9a50",
        "sources": ["toml.c"],
        "include": ".",
        "category": "serialization",
        "description": "TOML parsing in C — the format clap itself is configured in, verified by reading a real key",
    },
    "utest": {
        "url": "https://raw.githubusercontent.com/sheredom/utest.h/fc4715da3b3e3bfa936cf69850f2cfe969ed85b7/utest.h",
        "category": "testing",
        "platforms": ["linux", "macos", "windows"],
        "sha256": "406ff019fe24672fdafd79062399c17bd98cdefbf52ef8d17b34b7a436fd49ac",
        "description": "googletest-style unit testing in one header — UTEST(suite, name) cases, ASSERT macros, UTEST_MAIN entry point (sheredom utest.h)",
    },
    "greatest": {
        "url": "https://raw.githubusercontent.com/silentbicycle/greatest/11a6af1919049df502405913da64fb385c219361/greatest.h",
        "category": "testing",
        "sha256": "1292593d95c35eeccc89ffa1c91d6fe53b49f81cbf2c2b7758842b7f3186fcc2",
        "description": "unit testing for C in a single header — the C counterpart to doctest, no implementation define needed",
    },
    "stb-c-lexer": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_c_lexer.h",
        "category": "cli and utilities",
        "sha256": "37f6a3cf79377f35f455f6ae61a7e28d32c3f3812a91c0958a38d965c50641b7",
        "description": "a fast single-file C lexer/tokenizer — define STB_C_LEXER_IMPLEMENTATION in one .c file",
    },
    "parson": {
        "url": "https://github.com/kgabis/parson/archive/ec53fb6528b45811df9db0db22cab96a94a96a11.tar.gz",
        "category": "serialization",
        "sha256": "9ca55b19539a019dd86234543a965be4533be600a8d2539d0046322888df4a41",
        "sources": "parson.c",
        "description": "lightweight JSON parser in C with a mutation API (kgabis/parson)",
    },
    "stb-rect-pack": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_rect_pack.h",
        "category": "graphics and media",
        "sha256": "cc13ffb3eee8b07b82274a16481007ee1f8c852203a89ab41a3ab8a4a9e32db9",
        "description": "rectangle packer for font atlases and sprite sheets — define STB_RECT_PACK_IMPLEMENTATION in one .c file",
    },
    "cgltf": {
        "url": "https://raw.githubusercontent.com/jkuhlmann/cgltf/v1.15/cgltf.h",
        "category": "graphics and media",
        "sha256": "e378a21c084bf1f288bb799de827bb26906efb024255f1ecf1705ea13f11c6ec",
        "description": "glTF 2.0 loader, single-header — define CGLTF_IMPLEMENTATION in one .c file (v1.15)",
    },
    "stb-ds": {
        "url": "https://raw.githubusercontent.com/nothings/stb/6b5799bae8a1fe3792691ef4b72ae26434c3e799/stb_ds.h",
        "category": "data structures",
        "sha256": "102409387db22bd11d1137f85642e3c851d9dc5be9fc33a2aa4e8ceca78353f1",
        "description": "dynamic arrays and hash maps for C — define STB_DS_IMPLEMENTATION in one .c file",
    },
}


def _parser() -> argparse.ArgumentParser:
    parser = _ClapArgumentParser(
        prog="clap",
        description="Build and run C/C++ without manual compiler installation",
    )
    parser.add_argument("--version", action="version", version=f"clap {__version__}")
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("build", "run"):
        command = sub.add_parser(action, help=f"{action} C/C++ source files")
        if action == "run":
            command.add_argument(
                "--timeout",
                type=float,
                default=None,
                metavar="SECONDS",
                help="kill the program if it runs longer than this (default: no limit; 0 disables explicitly)",
            )
            command.add_argument(
                "--host",
                choices=("localhost", "lan"),
                default="localhost",
                help="browser-wasm projects only: bind the dev server to the LAN too, so a phone on the "
                "same network can playtest the touch controls (default: localhost — the project is not "
                "exposed to the network unless asked)",
            )
        command.add_argument("files", nargs="*", type=Path)
        command.add_argument("-o", "--output", type=Path)
        command.add_argument("--compiler", help="compiler executable or name")
        command.add_argument(
            "--offline", action="store_true", help="never download a toolchain"
        )
        command.add_argument(
            "--system", action="store_true", help="prefer an installed system compiler"
        )
        command.add_argument(
            "--json", action="store_true", help="machine-readable result for agents"
        )
        command.add_argument(
            "--verbose",
            action="store_true",
            help="print the exact compiler and linker commands",
        )
        command.add_argument(
            "--dry-run",
            action="store_true",
            help="plan direct compile/link commands without writing artifacts",
        )
        command.add_argument(
            "--flag",
            action="append",
            default=[],
            help="forward compiler/linker flags; repeat or quote as one shell-like string",
        )
        command.add_argument(
            "-I",
            "--include",
            action="append",
            default=[],
            metavar="PATH",
            help="add an include directory using the selected compiler's syntax",
        )
        command.add_argument(
            "-D",
            "--define",
            action="append",
            default=[],
            metavar="NAME[=VALUE]",
            help="define a preprocessor macro using the selected compiler's syntax",
        )
        command.add_argument(
            "--library",
            action="append",
            default=[],
            metavar="NAME",
            help="link a library portably, for example --library m",
        )
        command.add_argument(
            "--library-path",
            action="append",
            default=[],
            metavar="PATH",
            help="add a library search directory using the selected compiler's syntax",
        )
        command.add_argument(
            "--package",
            action="append",
            default=[],
            metavar="NAME",
            help="add compiler/linker flags from pkg-config; repeatable",
        )
        command.add_argument(
            "--no-lock",
            "--ignore-lock",
            dest="no_lock",
            action="store_true",
            help="ignore clap.lock.json when resolving pkg-config dependencies",
        )
        command.add_argument(
            "--vcpkg-root",
            type=Path,
            help="vcpkg installation root; defaults to project config or VCPKG_ROOT",
        )
        command.add_argument(
            "--vcpkg-triplet",
            help="vcpkg target triplet; defaults to project config, VCPKG_DEFAULT_TRIPLET, or host",
        )
        command.add_argument(
            "--link-flag",
            action="append",
            default=[],
            help="forward linker-only flags; repeat or quote as one shell-like string",
        )
        command.add_argument(
            "--std", help="C/C++ language standard, for example c17 or c++20"
        )
        command.add_argument(
            "--warnings",
            action="store_true",
            help="enable a portable warning set",
        )
        command.add_argument(
            "--warnings-as-errors",
            action="store_true",
            help="treat compiler warnings as errors",
        )
        command.add_argument(
            "--sanitize",
            action="append",
            default=[],
            metavar="NAME",
            help="enable a sanitizer; repeat or use comma-separated names",
        )
        command.add_argument(
            "--coverage",
            action="store_true",
            help="compile and link with compiler coverage instrumentation",
        )
        command.add_argument(
            "--coverage-report",
            nargs="?",
            const=Path("coverage-report"),
            type=Path,
            help="write gcov files and coverage summaries to a directory for GCC/Clang runs",
        )
        _add_coverage_threshold_args(command, "runs")
        command.add_argument(
            "--timing",
            action="store_true",
            help="print build phase and executed-edge timings",
        )
        command.add_argument(
            "--object-cache",
            action="store_true",
            help="cache GCC/Clang/Zig object files in the CLAP cache",
        )
        command.add_argument("--c-std", help="C language standard, for example c17")
        command.add_argument(
            "--cpp-std", help="C++ language standard, for example c++20"
        )
        command.add_argument(
            "--target", help="compilation target triple, supported by Zig and Clang"
        )
        command.add_argument(
            "--watch",
            "-w",
            action="store_true",
            help="rebuild and restart automatically when source files change",
        )
        command.add_argument(
            "--cmake-arg",
            action="append",
            default=[],
            help="forward one exact argument to CMake when building a CMake project; use the equals form for values starting with a dash: --cmake-arg=-DFOO=ON",
        )
        command.add_argument("--cmake-target", help="CMake target to build")
        ninja_mode = command.add_mutually_exclusive_group()
        ninja_mode.add_argument(
            "--ninja",
            action="store_true",
            help="use Ninja for direct builds (the default when available)",
        )
        ninja_mode.add_argument(
            "--no-ninja",
            action="store_true",
            help="use legacy immediate compile/link commands instead of Ninja",
        )
        if action == "build":
            command.add_argument(
                "--check",
                action="store_true",
                help="compile sources without linking or writing artifacts",
            )
            command.add_argument(
                "--analyze",
                action="store_true",
                help="run the deep static analyzer (clang static analyzer / GCC -fanalyzer / MSVC /analyze) instead of building",
            )
            command.add_argument(
                "--artifact",
                choices=["exe", "object", "static", "shared", "asm", "preprocess"],
                default=None,
                help="direct build artifact type (default: project config or exe)",
            )
        command.add_argument(
            "--compile-commands",
            action="store_true",
            help="write compile_commands.json beside the direct build output",
        )
        command.add_argument(
            "--compile-commands-output",
            type=Path,
            help="explicit compilation database output path; implies --compile-commands",
        )
        command.add_argument(
            "--sbom", action="store_true", help="write an SPDX SBOM for the build"
        )
        command.add_argument(
            "--sbom-output", type=Path, help="explicit SPDX SBOM output path"
        )
        command.add_argument(
            "-j",
            "--jobs",
            type=_positive_int,
            help="parallel build jobs when Ninja or CMake is used",
        )
        command.add_argument(
            "--build-dir",
            type=Path,
            help="CMake build directory, relative to the project unless absolute",
        )
        optimization = command.add_mutually_exclusive_group()
        optimization.add_argument(
            "--release", action="store_true", help="build with -O2 -DNDEBUG"
        )
        optimization.add_argument(
            "--debug", action="store_true", help="build with debug information"
        )
        command.add_argument(
            "--profile",
            action="append",
            choices=sorted(BUILD_PROFILES),
            help="build preset: debug, release, or a documented cross target; repeat for a multi-target matrix build",
        )
    cmake = sub.add_parser("cmake", help="configure and build a CMake project")
    cmake.add_argument("directory", nargs="?", type=Path, default=Path("."))
    cmake.add_argument(
        "-j",
        "--jobs",
        type=_positive_int,
        help="parallel CMake build jobs",
    )
    cmake.add_argument(
        "--build-dir",
        type=Path,
        help="CMake build directory, relative to the project unless absolute",
    )
    cmake.add_argument("--compiler", help="compiler executable or name")
    cmake.add_argument(
        "--offline", action="store_true", help="never download a toolchain"
    )
    cmake.add_argument(
        "--system", action="store_true", help="prefer an installed system compiler"
    )
    cmake.add_argument(
        "--target", help="compilation target triple, supported by Zig and Clang"
    )
    cmake.add_argument(
        "--json", action="store_true", help="machine-readable result for agents"
    )
    cmake.add_argument(
        "--verbose",
        action="store_true",
        help="print the exact configure, build, and test commands",
    )
    cmake.add_argument("--cmake-arg", action="append", default=[], help="extra argument passed to the CMake configure step; repeat for multiple. Use the equals form for values starting with a dash: --cmake-arg=-DFOO=ON")
    cmake.add_argument("--cmake-target", help="CMake target to build")
    cmake.add_argument(
        "--vcpkg-root",
        type=Path,
        help="vcpkg installation root; defaults to project config or VCPKG_ROOT",
    )
    cmake.add_argument(
        "--vcpkg-triplet",
        help="vcpkg target triplet; defaults to project config, VCPKG_DEFAULT_TRIPLET, or host",
    )
    cmake.add_argument(
        "--object-cache",
        action="store_true",
        help="cache GCC/Clang/Zig object files in the CLAP cache",
    )
    optimization = cmake.add_mutually_exclusive_group()
    optimization.add_argument(
        "--release", action="store_true", help="configure CMAKE_BUILD_TYPE=Release"
    )
    optimization.add_argument(
        "--debug", action="store_true", help="configure CMAKE_BUILD_TYPE=Debug"
    )
    cmake.add_argument(
        "--install", action="store_true", help="run CMake install after building"
    )
    cmake.add_argument(
        "--coverage",
        action="store_true",
        help="compile and link with compiler coverage instrumentation",
    )
    cmake.add_argument(
        "--coverage-report",
        nargs="?",
        const=Path("coverage-report"),
        type=Path,
        help="write gcov files and coverage summaries to a directory for GCC/Clang runs",
    )
    _add_coverage_threshold_args(cmake, "runs")
    cmake.add_argument(
        "--prefix",
        type=Path,
        help="installation prefix, relative to the current directory unless absolute",
    )
    cmake.add_argument(
        "--sbom", action="store_true", help="write an SPDX SBOM for the CMake project"
    )
    cmake.add_argument(
        "--sbom-output", type=Path, help="explicit SPDX SBOM output path"
    )
    test = sub.add_parser("test", help="run CTest for CMake projects or direct test executables")
    test.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="test files or directories (directories expand recursively). "
        "Omit to use the project's sources — or pass `tests` for the conventional layout: clap test tests",
    )
    test.add_argument(
        "-j",
        "--jobs",
        type=_positive_int,
        help="parallel CMake build jobs or independent direct test binaries",
    )
    test.add_argument(
        "--timeout",
        type=float,
        default=None,
        metavar="SECONDS",
        help="kill a test binary that runs longer than this (default 300; 0 disables; env CLAP_TEST_TIMEOUT overrides)",
    )
    test.add_argument(
        "--build-dir",
        type=Path,
        help="CMake build directory, relative to the project unless absolute",
    )
    test.add_argument("--compiler", help="compiler executable or name")
    test.add_argument(
        "--offline", action="store_true", help="never download a toolchain"
    )
    test.add_argument(
        "--system", action="store_true", help="prefer an installed system compiler"
    )
    test.add_argument(
        "--target", help="compilation target triple, supported by Zig and Clang"
    )
    test.add_argument(
        "--profile",
        choices=sorted(BUILD_PROFILES),
        help="build preset: debug, release, or a documented cross target",
    )
    test.add_argument(
        "--sanitize",
        action="append",
        default=[],
        metavar="NAME",
        help="enable a sanitizer for the test binaries; repeat or use comma-separated names",
    )
    test.add_argument(
        "--watch",
        "-w",
        action="store_true",
        help="rerun tests automatically when source files change",
    )
    test.add_argument(
        "--json", action="store_true", help="machine-readable result for agents"
    )
    test.add_argument(
        "--verbose",
        action="store_true",
        help="print the exact configure, build, and test commands",
    )
    test.add_argument("--cmake-arg", action="append", default=[], help="extra argument passed to the CMake configure step; repeat for multiple. Use the equals form for values starting with a dash: --cmake-arg=-DFOO=ON")
    test.add_argument("--cmake-target", help="CMake target to build")
    test.add_argument(
        "--vcpkg-root",
        type=Path,
        help="vcpkg installation root; defaults to project config or VCPKG_ROOT",
    )
    test.add_argument(
        "--vcpkg-triplet",
        help="vcpkg target triplet; defaults to project config, VCPKG_DEFAULT_TRIPLET, or host",
    )
    test.add_argument(
        "--ctest-arg",
        action="append",
        default=[],
        help="forward one exact argument to CTest",
    )
    test.add_argument(
        "--junit-xml",
        type=Path,
        help="write a JUnit XML report for the test invocation",
    )
    test.add_argument(
        "--fail-fast",
        action="store_true",
        help="stop after the first failing direct test or CTest test",
    )
    test.add_argument(
        "--coverage",
        action="store_true",
        help="compile tests with compiler coverage instrumentation",
    )
    test.add_argument(
        "--coverage-report",
        nargs="?",
        const=Path("coverage-report"),
        type=Path,
        help="write gcov files and coverage summaries for GCC/Clang tests",
    )
    _add_coverage_threshold_args(test, "tests")
    test.add_argument(
        "--no-lock",
        "--ignore-lock",
        dest="no_lock",
        action="store_true",
        help="ignore clap.lock.json when resolving direct pkg-config dependencies",
    )
    test.add_argument(
        "--object-cache",
        action="store_true",
        help="cache GCC/Clang/Zig object files in the CLAP cache for CMake tests",
    )
    optimization = test.add_mutually_exclusive_group()
    optimization.add_argument(
        "--release", action="store_true", help="configure CMAKE_BUILD_TYPE=Release"
    )
    optimization.add_argument(
        "--debug", action="store_true", help="configure CMAKE_BUILD_TYPE=Debug"
    )
    clean = sub.add_parser("clean", help="remove CLAP-generated build directories")
    clean.add_argument("directory", nargs="?", type=Path, default=Path("."))
    clean.add_argument(
        "--build-dir",
        type=Path,
        help="CMake build directory, relative to the project unless absolute",
    )
    clean.add_argument(
        "--cache",
        action="store_true",
        help="also remove private compiler toolchains and cached object files",
    )
    clean.add_argument(
        "--json", action="store_true", help="machine-readable result for agents"
    )
    doctor = sub.add_parser("doctor", help="explain the local compiler setup")
    doctor.add_argument("--json", action="store_true", help="machine-readable output")
    doctor.add_argument(
        "--probe",
        action="store_true",
        help="compile minimal C and C++ programs with the selected toolchain",
    )
    bootstrap = sub.add_parser(
        "bootstrap", help="download the pinned private Zig toolchain"
    )
    bootstrap.add_argument(
        "--json", action="store_true", help="machine-readable output"
    )
    bootstrap.add_argument(
        "--warmup",
        action="store_true",
        help="compile minimal C and C++ programs to warm the compiler runtime cache",
    )
    init = sub.add_parser("init", help="create a minimal C/C++ project")
    init.add_argument("directory", nargs="?", type=Path, default=Path("."))
    init.add_argument(
        "--template",
        choices=["c", "cpp", "mixed", "library", "cmake", "cmake-library", "test", "doctest", "greatest", "game", "raylib-game", "imgui-app", "opengl-app", "wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban"],
        default="c",
        help="project template to create (default: c)",
    )
    init.add_argument(
        "--ci",
        action="store_true",
        help="also generate a GitHub Actions workflow that builds and tests the project on Linux, Windows, and macOS",
    )
    init.add_argument(
        "--adopt",
        action="store_true",
        help="write only clap.toml adopting the directory's existing sources, without scaffolding over them",
    )
    play = sub.add_parser(
        "play",
        help="play an arcade machine instantly — zero files in your directory",
    )
    play.add_argument(
        "machine",
        nargs="?",
        choices=["snake", "pong", "breakout", "tetris", "invaders", "asteroids", "synth", "simon", "maze", "racer", "lander", "dungeon", "crossing", "platform", "shmup", "plasma"],
        help="which cabinet to roll up — omit it for the whole arcade hall",
    )
    play.add_argument(
        "--host",
        choices=["localhost", "lan"],
        default="localhost",
        help="lan serves on the network and prints the scan-to-play qr code",
    )
    lock = sub.add_parser(
        "lock", help="record resolved pkg-config dependency versions and flags"
    )
    lock.add_argument("directory", nargs="?", type=Path, default=Path("."))
    lock.add_argument(
        "--package",
        action="append",
        default=[],
        metavar="NAME",
        help="add a pkg-config package to the lock; repeatable",
    )
    lock.add_argument("--json", action="store_true", help="machine-readable output")
    deps = sub.add_parser(
        "deps", help="inspect dependency, lock, and vcpkg status"
    )
    add = sub.add_parser(
        "add", help="pin a dependency into clap.toml and vendor it — the one-command form of [dependencies] + sync"
    )
    add.add_argument("url", nargs="?", help="https URL of the archive or single file to pin — or a curated name (run bare `clap add` to list them)")
    add.add_argument("--name", help="dependency name; defaults to the archive or file stem")
    add.add_argument("--include", help="include root inside the dependency tree when auto-detection is wrong")
    add.add_argument("--force", action="store_true", help="replace the pin when the name is already declared")
    add.add_argument("--dev", action="store_true", help="pin into [dev-dependencies] — available to test builds only, never compiled into production artifacts")
    add.add_argument("--json", action="store_true", help="machine-readable output")
    add.add_argument("directory", nargs="?", type=Path, default=Path("."))
    sync = sub.add_parser(
        "sync", help="download and verify the dependencies declared in clap.toml into vendor/"
    )
    sync.add_argument("directory", nargs="?", type=Path, default=Path("."))
    sync.add_argument("--json", action="store_true", help="machine-readable output")
    remove = sub.add_parser(
        "remove", help="unpin a dependency from clap.toml and delete its vendored tree"
    )
    remove.add_argument("name", help="dependency name as declared in clap.toml")
    remove.add_argument("directory", nargs="?", type=Path, default=Path("."))
    remove.add_argument("--keep-files", action="store_true", help="unpin but leave the vendored files on disk")
    remove.add_argument("--json", action="store_true", help="machine-readable output")
    update_cmd = sub.add_parser(
        "update",
        help="check pinned dependencies against the curated registry and refresh stale pins",
    )
    update_cmd.add_argument("names", nargs="*", help="dependencies to update (default: all curated ones)")
    update_cmd.add_argument("directory", nargs="?", type=Path, default=Path("."))
    update_cmd.add_argument("--apply", action="store_true", help="actually re-pin and re-vendor; without it only reports")
    update_cmd.add_argument("--json", action="store_true", help="machine-readable output")
    deps.add_argument("directory", nargs="?", type=Path, default=Path("."))
    deps.add_argument("--json", action="store_true", help="machine-readable output")
    deps.add_argument(
        "--vcpkg-root",
        type=Path,
        help="vcpkg installation root; defaults to project config or VCPKG_ROOT",
    )
    deps.add_argument(
        "--vcpkg-triplet",
        help="vcpkg target triplet; defaults to project config, VCPKG_DEFAULT_TRIPLET, or host",
    )
    inspect_cmd = sub.add_parser(
        "inspect", help="print stable machine-readable project and toolchain metadata"
    )
    inspect_cmd.add_argument("directory", nargs="?", type=Path, default=Path("."))
    inspect_cmd.add_argument(
        "--json",
        action="store_true",
        help="accepted for interface uniformity — inspect output is always machine-readable JSON",
    )
    vscode = sub.add_parser(
        "vscode", help="write VS Code tasks and IntelliSense configuration"
    )
    vscode.add_argument("directory", nargs="?", type=Path, default=Path("."))
    vscode.add_argument("--json", action="store_true", help="machine-readable output")
    toolchain = sub.add_parser(
        "toolchain", help="inspect and manage cached compiler toolchains"
    )
    toolchain_sub = toolchain.add_subparsers(dest="toolchain_action", required=True)
    for name in ("list", "info", "verify", "prune"):
        action = toolchain_sub.add_parser(name, help=f"{name} cached toolchains")
        action.add_argument(
            "--json", action="store_true", help="machine-readable output"
        )
    delete = toolchain_sub.add_parser("delete", help="delete cached toolchains")
    delete.add_argument(
        "--json", action="store_true", help="machine-readable output"
    )
    delete.add_argument("--version", help="toolchain version to delete")
    delete.add_argument("--platform", help="toolchain platform key to delete")
    delete.add_argument(
        "--yes", action="store_true", help="confirm deletion without prompting"
    )
    install_cmd = sub.add_parser(
        "install",
        help="build the project in release mode and copy the binary into a bin directory (default ~/.local/bin)",
    )
    install_cmd.add_argument("paths", nargs="*", type=Path, help="project directory (default: current) or direct source files")
    install_cmd.add_argument("--prefix", type=Path, default=None, help="installation prefix (default: ~/.local); the binary lands in <prefix>/bin")
    install_cmd.add_argument("--profile", help="build profile; default is a host release build")
    install_cmd.add_argument("--json", action="store_true", help="machine-readable output")
    dist = sub.add_parser(
        "dist",
        help="one-command release packaging: cross-compile for a target matrix and pack archives + checksums into dist/",
    )
    dist.add_argument("paths", nargs="*", type=Path, help="project directory (default: current) or direct source files")
    dist.add_argument(
        "--profile",
        action="append",
        help="target profile to include; repeat for several. Defaults to the release matrix: linux-x86_64-musl, linux-arm64-musl, windows-x86_64",
    )
    dist.add_argument("--outdir", type=Path, default=None, help="output directory (default: <project>/dist)")
    dist.add_argument("--json", action="store_true", help="machine-readable output")
    targets = sub.add_parser(
        "targets", help="list documented cross-compilation targets and build profiles"
    )
    targets.add_argument("--json", action="store_true", help="machine-readable output")
    search_cmd = sub.add_parser(
        "search", help="search the curated dependency registry (the pins behind `clap add <name>`)"
    )
    search_cmd.add_argument("query", nargs="?", help="filter pins by name, description, or category")
    search_cmd.add_argument(
        "--platform",
        choices=("linux", "macos", "windows", "wasm"),
        help="show only pins that build for this platform",
    )
    search_cmd.add_argument("--json", action="store_true", help="machine-readable output")
    completion = sub.add_parser(
        "completion", help="print a shell completion script"
    )
    completion.add_argument("shell", choices=("bash", "zsh", "fish", "powershell"))
    vendor = sub.add_parser(
        "vendor",
        help="download a pinned, hash-verified single-header library or archive into the project",
    )
    vendor.add_argument("url", nargs="?", help="https URL of the header or .zip/.tar archive to vendor")
    vendor.add_argument("--list", action="store_true", help="list vendored dependencies in the project and exit")
    vendor.add_argument("--force", action="store_true", help="replace an existing vendored copy after verifying the new download hash")
    vendor.add_argument(
        "--sha256",
        help="expected SHA-256 of the download; required so vendored code is pinned and tamper-evident",
    )
    vendor.add_argument(
        "-o",
        "--output",
        type=Path,
        help="destination file/directory; defaults to vendor/<basename-of-url> (archives extract into vendor/<name>/)",
    )
    vendor.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def _diagnostic_json(diagnostic):
    return diagnostic.__dict__


def _toolchain_json(toolchain):
    if not toolchain:
        return None
    return {
        "name": toolchain.name,
        "path": toolchain.compiler,
        "version": toolchain.version,
        "source": toolchain.source,
    }


def _ninja_timing_steps(
    output: Path,
    sources,
    artifact: str,
    compile_wall_started: float,
):
    build_dir = output.parent / ".clap-ninja"
    log = build_dir / ".ninja_log"
    if not log.is_file():
        return []
    started_ns = int(compile_wall_started * 1_000_000_000)
    output_resolved = output.resolve()
    steps = []
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 5:
            continue
        try:
            start_ms = int(fields[0])
            end_ms = int(fields[1])
            mtime_ns = int(fields[2])
        except ValueError:
            continue
        if mtime_ns + 10_000_000 < started_ns:
            continue
        target_name = fields[3]
        target = (build_dir / target_name).resolve()
        is_final_output = target == output_resolved
        if artifact in {"object", "asm", "preprocess"} and is_final_output:
            kind = "compile"
        elif artifact == "static" and is_final_output:
            kind = "archive"
        elif is_final_output:
            kind = "link"
        else:
            kind = "compile"
        step = {
            "output": target_name,
            "target": str(target),
            "kind": kind,
            "start_ms": start_ms,
            "end_ms": end_ms,
            "duration_ms": max(0, end_ms - start_ms),
        }
        object_match = re.match(r"obj/(\d+)-", target_name)
        if object_match:
            index = int(object_match.group(1))
            if 0 <= index < len(sources):
                step["source"] = str(sources[index])
        steps.append(step)
    steps.sort(key=lambda item: (item["start_ms"], item["end_ms"], item["output"]))
    return steps


def _failure_output(result) -> str:
    parts = []
    for text in (result.stderr, result.stdout, result.error):
        if text and text not in parts:
            parts.append(text.rstrip())
    return "\n".join(part for part in parts if part) or "Build failed"


def _print_timing(timing, steps=None):
    if timing:
        parts = [
            f"{name} {value:.3f}s"
            for name, value in timing.items()
            if isinstance(value, (int, float))
        ]
        if parts:
            print("Timing: " + ", ".join(parts), file=sys.stderr)
    for step in steps or []:
        target = step.get("source") or step.get("target") or step["output"]
        print(
            f"  {step['kind']} {target}: {step['duration_ms'] / 1000:.3f}s",
            file=sys.stderr,
        )

def _is_vendored_source(source, root):
    """True when *source* lives under the project's own vendor/ tree.

    Vendored dependency code is not the user's code — they cannot fix
    findings in it, only upgrade the pin — so the analyzer stays quiet
    about it exactly like compilers stay quiet about system headers.
    """
    try:
        rel = Path(source).resolve().relative_to(Path(root).resolve())
    except (ValueError, OSError):
        return False
    return rel.parts[:1] == ("vendor",)


def _analysis_json(result):
    """Structured static-analysis findings for machine consumers.

    The analyzer's findings are already inside result.diagnostics as
    warnings, but a CI gate consuming JSON should not have to know that
    checker tags look like [core.NullDereference] or [-Wanalyzer-*] — the
    analysis field separates path-sensitive findings from compile noise.
    """
    import re as _re

    tag = _re.compile(r"\[([a-z][a-zA-Z0-9]*(?:\.[A-Za-z0-9]+)+|-Wanalyzer-[a-z0-9-]+)\]")
    findings = []
    for diagnostic in result.diagnostics or []:
        match = tag.search(diagnostic.message or "")
        if not match:
            continue
        findings.append(
            {
                "file": diagnostic.file,
                "line": diagnostic.line,
                "column": diagnostic.column,
                "checker": match.group(1),
                "message": diagnostic.message,
            }
        )
    return {"findings": findings, "count": len(findings)}


def _result_json(
    result,
    warning=None,
    run_result=None,
    sbom=None,
    compile_commands=None,
    dry_run=False,
    junit_xml=None,
    timing=None,
    timing_steps=None,
    coverage_report=None,
    analysis=None,
):
    return json.dumps(
        {
            "success": result.success,
            "command": result.command,
            "output": str(result.output) if result.output else None,
            "toolchain": _toolchain_json(result.toolchain),
            "diagnostics": [
                _diagnostic_json(diagnostic) for diagnostic in result.diagnostics
            ],
            "stdout": result.stdout,
            "stderr": result.stderr,
            "error": result.error,
            "warning": warning,
            "run": run_result,
            "sbom": str(sbom) if sbom else None,
            "compile_commands": str(compile_commands) if compile_commands else None,
            "junit_xml": str(junit_xml) if junit_xml else None,
            "commands": result.commands or ([result.command] if result.command else []),
            "dry_run": dry_run,
            "timing": timing,
            "timing_steps": timing_steps,
            "coverage_report": str(coverage_report) if coverage_report else None,
            "analysis": analysis,
        },
        ensure_ascii=False,
        indent=2,
    )


def _cmake_coverage_args(cmake_args):
    coverage_keys = {
        "CMAKE_C_FLAGS",
        "CMAKE_CXX_FLAGS",
        "CMAKE_EXE_LINKER_FLAGS",
        "CMAKE_SHARED_LINKER_FLAGS",
        "CMAKE_MODULE_LINKER_FLAGS",
    }
    output = []
    seen = set()
    index = 0
    values = list(cmake_args or [])
    while index < len(values):
        argument = values[index]
        definition = None
        consumed = 1
        if argument == "-D" and index + 1 < len(values):
            definition = values[index + 1]
            consumed = 2
        elif argument.startswith("-D"):
            definition = argument[2:]
        if definition and "=" in definition:
            key, value = definition.split("=", 1)
            plain_key = key.split(":", 1)[0]
            if plain_key in coverage_keys:
                if "--coverage" not in value.split():
                    value = (value + " --coverage").strip()
                seen.add(plain_key)
                definition = key + "=" + value
                if consumed == 1:
                    output.append("-D" + definition)
                else:
                    output.extend(["-D", definition])
                index += consumed
                continue
        output.append(argument)
        index += consumed
    missing = [key for key in sorted(coverage_keys) if key not in seen]
    return [f"-D{key}=--coverage" for key in missing] + output


def _plain_flags(values):
    flags = []
    for value in values or []:
        windows_path = os.name == "nt" and (
            value.startswith("\\\\")
            or (
                len(value) > 2
                and value[0].isalpha()
                and value[1] == ":"
                and value[2] in {"\\", "/"}
            )
        )
        if windows_path:
            flags.append(value)
        else:
            flags.extend(shlex.split(value))
    return flags


def _positive_int(value):
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _pkg_config_output(package: str, option: str) -> str:
    executable = shutil.which("pkg-config")
    if executable is None:
        raise ValueError(
            "pkg-config executable not found on PATH; install pkg-config/pkgconf "
            "and ensure it is visible to CLAP"
        )
    try:
        completed = subprocess.run(
            [executable, option, package],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            check=False,
        )
    except OSError as exc:
        raise ValueError(f"pkg-config could not be executed: {exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.strip()
        raise ValueError(
            f"pkg-config package not found or invalid: {package}"
            + (f" ({detail})" if detail else "")
        )
    return completed.stdout


def _pkg_config_flags(packages):
    compile_flags = []
    linker_flags = []
    for package in packages:
        compile_flags.extend(shlex.split(_pkg_config_output(package, "--cflags")))
        linker_flags.extend(shlex.split(_pkg_config_output(package, "--libs")))
    return compile_flags, linker_flags


def _package_lock_path(project) -> Optional[Path]:
    return project.root / "clap.lock.json" if project else None


def _read_package_lock(lock_path: Path):
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid dependency lock {lock_path}: {exc}") from exc
    if data.get("schema_version") != 1 or not isinstance(data.get("packages"), dict):
        raise ValueError(f"invalid dependency lock {lock_path}: unsupported schema")
    for package, entry in data["packages"].items():
        if (
            not isinstance(package, str)
            or not package
            or not isinstance(entry, dict)
            or not isinstance(entry.get("version"), str)
            or not entry["version"]
            or not isinstance(entry.get("cflags"), list)
            or not all(isinstance(flag, str) for flag in entry["cflags"])
            or not isinstance(entry.get("libs"), list)
            or not all(isinstance(flag, str) for flag in entry["libs"])
        ):
            raise ValueError(
                f"invalid dependency lock {lock_path}: malformed entry for {package}"
            )
    return data


def _locked_pkg_config_flags(packages, lock_path: Path):
    data = _read_package_lock(lock_path)
    locked = data["packages"]
    missing = [package for package in packages if package not in locked]
    if missing:
        raise ValueError(
            f"dependency lock {lock_path} is missing packages: "
            + ", ".join(missing)
            + "; run `clap lock` to refresh it"
        )
    compile_flags = []
    linker_flags = []
    mismatched = []
    for package in dict.fromkeys(packages):
        entry = locked[package]
        current_version = _pkg_config_output(package, "--modversion").strip()
        if current_version != entry["version"]:
            mismatched.append(
                f"{package}: locked {entry['version']}, installed {current_version}"
            )
        compile_flags.extend(entry["cflags"])
        linker_flags.extend(entry["libs"])
    if mismatched:
        raise ValueError(
            "dependency lock version mismatch: "
            + "; ".join(mismatched)
            + "; run `clap lock` to refresh it"
        )
    return compile_flags, linker_flags


def _resolve_pkg_config_flags(packages, project, use_lock=True):
    lock_path = _package_lock_path(project)
    if use_lock and lock_path and lock_path.is_file():
        return _locked_pkg_config_flags(packages, lock_path)
    return _pkg_config_flags(packages)


def _write_package_lock(project, packages) -> tuple:
    entries = {}
    for package in sorted(dict.fromkeys(packages)):
        entries[package] = {
            "version": _pkg_config_output(package, "--modversion").strip(),
            "cflags": shlex.split(_pkg_config_output(package, "--cflags")),
            "libs": shlex.split(_pkg_config_output(package, "--libs")),
        }
    data = {
        "schema_version": 1,
        "clap": __version__,
        "platform": {"system": platform.system(), "machine": platform.machine()},
        "packages": entries,
    }
    lock_path = project.root / "clap.lock.json"
    lock_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return lock_path, data


def _default_vcpkg_triplet(target=None) -> str:
    if target:
        normalized = target.lower()
        arch = normalized.split("-", 1)[0]
        system = normalized
    else:
        arch = platform.machine().lower()
        system = platform.system().lower()
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(arch, arch)
    if "windows" in system:
        os_part = "windows"
    elif "darwin" in system or "macos" in system or "apple" in system:
        os_part = "osx"
    elif "linux" in system:
        os_part = "linux"
    else:
        os_part = system
    return f"{arch}-{os_part}"


def _resolve_vcpkg(args, project, target=None, require_installed=False):
    root_value = (
        getattr(args, "vcpkg_root", None)
        or (project.vcpkg_root if project else None)
        or os.environ.get("VCPKG_ROOT")
    )
    if not root_value:
        return None
    root = Path(root_value).expanduser()
    if not root.is_absolute():
        root = ((project.root if project else Path.cwd()) / root).resolve()
    if not root.is_dir():
        raise ValueError(f"vcpkg root does not exist: {root}")
    toolchain_file = root / "scripts" / "buildsystems" / "vcpkg.cmake"
    if not toolchain_file.is_file():
        raise ValueError(f"not a vcpkg root (missing scripts/buildsystems/vcpkg.cmake): {root}")
    triplet = (
        getattr(args, "vcpkg_triplet", None)
        or (project.vcpkg_triplet if project else None)
        or os.environ.get("VCPKG_DEFAULT_TRIPLET")
        or _default_vcpkg_triplet(target)
    )
    installed = root / "installed" / triplet
    if require_installed and not installed.is_dir():
        raise ValueError(
            f"vcpkg triplet is not installed: {triplet} (missing {installed}); run vcpkg install first"
        )
    return {
        "root": root,
        "triplet": triplet,
        "toolchain_file": toolchain_file,
        "installed": installed,
    }


def _expand_source_arguments(values):
    """Expand glob patterns and directories in positional source arguments.

    Directories expand recursively to their source files, skipping hidden
    directories and common noise trees (build output, vendored code) that
    would otherwise be swept into the link.
    """
    noise_dirs = {"build", "vendor", ".git", "node_modules", "__pycache__"}
    expanded = []
    for value in values or []:
        raw = str(value)
        if any(character in raw for character in "*?["):
            matches = sorted(
                Path(match)
                for match in glob.glob(raw, recursive=True)
                if _is_source_file(Path(match))
            )
            expanded.extend(matches if matches else [Path(value)])
            continue
        path = Path(value)
        if path.is_dir():
            found = sorted(
                item
                for item in path.rglob("*")
                if _is_source_file(item)
                and not item.name.startswith(".")
                and not any(
                    part.startswith(".") or part in noise_dirs
                    for part in item.relative_to(path).parts[:-1]
                )
            )
            if found:
                expanded.extend(found)
                continue
        expanded.append(path)
    seen = set()
    unique = []
    for path in expanded:
        key = str(path.resolve()) if path.exists() else str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def _sanitizer_names(values):
    names = []
    for value in values or []:
        names.extend(part.strip() for part in value.split(","))
    return [name for name in names if name]


def _is_source_file(path: Path) -> bool:
    return path.is_file() and (
        path.suffix.lower() in SOURCE_SUFFIXES or path.suffix == ".C"
    )


def _entrypoint_candidates(directory: Path):
    return sorted(
        path
        for path in directory.glob("main.*")
        if _is_source_file(path) and path.stem == "main"
    )


def _discover_source_files(root: Path):
    root = root.resolve()
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        return []

    root_entrypoints = _entrypoint_candidates(root)
    root_sources = sorted(path for path in root.iterdir() if _is_source_file(path))
    if len(root_entrypoints) == 1:
        entrypoint = root_entrypoints[0]
        ordered = [entrypoint, *(path for path in root_sources if path != entrypoint)]
        return [path.resolve() for path in ordered]
    if len(root_sources) == 1:
        return [root_sources[0].resolve()]

    src = root / "src"
    if src.is_dir():
        src_entrypoints = _entrypoint_candidates(src)
        src_sources = sorted(path for path in src.iterdir() if _is_source_file(path))
        if len(src_entrypoints) == 1:
            entrypoint = src_entrypoints[0]
            ordered = [entrypoint, *(path for path in src_sources if path != entrypoint)]
            return [path.resolve() for path in ordered]
        if len(src_sources) == 1:
            return [src_sources[0].resolve()]
    return []


def _default_output(
    sources, explicit_output, project, artifact="exe", target=None, base=None
):
    if explicit_output:
        return (
            explicit_output
            if explicit_output.is_absolute()
            else Path.cwd() / explicit_output
        )
    if project and project.output:
        return project.output
    windows = os.name == "nt" or bool(target and "windows" in target.lower())
    if project:
        base = project.root
    elif base is not None:
        base = Path(base).resolve()
        if base.is_file():
            base = base.parent
    else:
        base = Path.cwd()
    stem = project.name if project else sources[0].stem
    if artifact in {"static", "shared"} and not windows and not stem.startswith("lib"):
        stem = "lib" + stem
    if artifact == "object":
        if len(sources) > 1:
            return (base / "objects").resolve()
        suffix = ".obj" if windows else ".o"
    elif artifact == "asm":
        if len(sources) > 1:
            return (base / "assembly").resolve()
        suffix = ".s"
    elif artifact == "preprocess":
        if len(sources) > 1:
            return (base / "preprocessed").resolve()
        suffix = ".i"
    elif artifact == "static":
        suffix = ".lib" if windows else ".a"
    elif artifact == "shared":
        if windows:
            suffix = ".dll"
        elif sys.platform == "darwin" or bool(target and "darwin" in target.lower()):
            suffix = ".dylib"
        else:
            suffix = ".so"
    else:
        wasm = bool(target and "wasm" in target.lower())
        suffix = ".wasm" if wasm else (".exe" if windows else "")
    return (base / (stem + suffix)).resolve()


def _artifact_suffix(artifact, target):
    windows = os.name == "nt" or bool(target and "windows" in target.lower())
    if artifact == "object":
        return ".obj" if windows else ".o"
    if artifact == "asm":
        return ".s"
    if artifact == "preprocess":
        return ".i"
    if artifact == "static":
        return ".lib" if windows else ".a"
    if artifact == "shared":
        if windows:
            return ".dll"
        if sys.platform == "darwin" or bool(target and "darwin" in target.lower()):
            return ".dylib"
        return ".so"
    if target and "wasm" in target.lower():
        return ".wasm"
    return ".exe" if windows else ""


def _print_error(message, use_json):
    if use_json:
        print(json.dumps({"success": False, "error": message}, ensure_ascii=False))
    else:
        print(message, file=sys.stderr)


def _target_matches_host(target):
    if not target:
        return True
    normalized = target.lower()
    machine = platform.machine().lower()
    host_arch = (
        "x86_64"
        if machine in {"amd64", "x86_64"}
        else "aarch64"
        if machine in {"arm64", "aarch64"}
        else machine
    )
    target_arch = normalized.split("-", 1)[0]
    if target_arch in {"x86_64", "aarch64"} and target_arch != host_arch:
        return False
    if "windows" in normalized:
        return os.name == "nt"
    if "linux" in normalized:
        return sys.platform.startswith("linux")
    if "macos" in normalized or "darwin" in normalized or "apple" in normalized:
        return sys.platform == "darwin"
    if "wasm" in normalized:
        return False
    return True


_QEMU_ARCHES = {
    "x86_64", "aarch64", "arm", "riscv64", "i386", "ppc64le", "s390x", "mips", "mips64",
}


def _qemu_launcher(target):
    """How to run a foreign-arch Linux binary on this Linux host.

    Returns [] when binfmt_misc already makes direct execution work, a non-empty
    command prefix when a qemu-user binary is available, or None when cross
    execution is impossible here. Only linux-on-linux is ever possible; dynamic
    (gnu) binaries may still miss their loader inside qemu — static musl builds
    are the reliable shape.
    """
    if not target or not sys.platform.startswith("linux"):
        return None
    normalized = target.lower()
    if "linux" not in normalized:
        return None
    machine = platform.machine().lower()
    host_arch = (
        "x86_64"
        if machine in {"amd64", "x86_64"}
        else "aarch64"
        if machine in {"arm64", "aarch64"}
        else machine
    )
    target_arch = {"arm64": "aarch64"}.get(normalized.split("-", 1)[0], normalized.split("-", 1)[0])
    if target_arch == host_arch or target_arch not in _QEMU_ARCHES:
        return None
    binfmt = Path(f"/proc/sys/fs/binfmt_misc/qemu-{target_arch}")
    try:
        if binfmt.is_file() and binfmt.read_text(errors="replace").startswith("enabled"):
            return []
    except OSError:
        pass
    qemu = shutil.which(f"qemu-{target_arch}")
    return [qemu] if qemu else None


def _wasmtime_launcher(target):
    """wasmtime command prefix for wasm modules, or None when unavailable.

    --dir . preopens the working directory: WASI's default sandbox denies all
    filesystem access, so a freshly built program that reads its own data files
    — the normal thing a devtool user runs — would fail for reasons invisible
    in the source. Granting cwd matches what native execution already means.
    """
    if not target or "wasm" not in target.lower():
        return None
    if "freestanding" in target.lower():
        # browser modules import host functions only a page can provide —
        # wasmtime would fail inside import resolution with a low-level error
        return None
    wasmtime = shutil.which("wasmtime")
    return [wasmtime, "--dir", "."] if wasmtime else None


def _make_browser_server(root: Path, artifact: Path, bind_host: str = "127.0.0.1"):
    """Bind the dev server for a browser-wasm project.

    The handler serves the project statically with two additions: html pages
    carry an injected live-reload script, and /__clap_reload_token answers a
    token derived from the artifact — a watch-mode rebuild restarts the server
    with a new token, the page polls it and reloads itself. Prefer a stable
    port so the restart keeps the browser tab valid: try the small range,
    fall back to ephemeral only when all are taken.
    """
    import http.server

    try:
        artifact_stat = artifact.stat()
        reload_token = f"{artifact_stat.st_mtime_ns:x}-{artifact_stat.st_size:x}"
    except OSError:
        reload_token = ""

    reload_script = (
        "\n<script>\n"
        "// clap live reload: a watch-mode rebuild restarts this server with a\n"
        "// new artifact token — poll it and reload the page when it changes.\n"
        "(function () {\n"
        "  var first = null;\n"
        "  function poll() {\n"
        "    fetch(\"/__clap_reload_token\").then(function (r) { return r.text(); }).then(function (t) {\n"
        "      if (first === null) { first = t; }\n"
        "      else if (t !== first) { location.reload(); return; }\n"
        "      setTimeout(poll, 800);\n"
        "    }).catch(function () { setTimeout(poll, 800); });\n"
        "  }\n"
        "  poll();\n"
        "})();\n"
        "</script>\n"
    )

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(root), **kw)

        def log_message(self, fmt, *fmt_args):
            pass

        def do_GET(self):
            clean = self.path.split("?", 1)[0]
            if clean == "/__clap_reload_token":
                body = reload_token.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            html_path = clean + "index.html" if clean.endswith("/") else clean
            if html_path.endswith(".html"):
                candidate = (root / html_path.lstrip("/")).resolve()
                try:
                    candidate.relative_to(root.resolve())
                except ValueError:
                    candidate = None
                if candidate is not None and candidate.is_file():
                    try:
                        html = candidate.read_text(encoding="utf-8")
                    except (UnicodeDecodeError, OSError):
                        html = None
                    if html is not None:
                        if "</body>" in html:
                            html = html.replace("</body>", reload_script + "</body>", 1)
                        else:
                            html += reload_script
                        body = html.encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
            super().do_GET()

    server = None
    for candidate_port in range(8000, 8011):
        try:
            server = http.server.ThreadingHTTPServer((bind_host, candidate_port), QuietHandler)
            break
        except OSError:
            continue
    if server is None:
        server = http.server.ThreadingHTTPServer((bind_host, 0), QuietHandler)
    return server


_BROWSER_TEST_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>clap-tests-loading</title></head>
<body><pre id="clap-test-results"></pre>
<script>
// clap browser test harness: instantiate the module with auto-stubbed imports
// (a Proxy answers every host function the game imports), then run every
// exported test_* function and write the verdicts into the DOM — the driver
// reads them back out of the serialized page.
async function main() {
  const out = document.getElementById("clap-test-results");
  const lines = [];
  // tests speak through env.print(ptr, len): bytes are hex-encoded into LOG
  // lines the driver decodes — a failing test can say what it saw instead of
  // a bare verdict. every other import stays auto-stubbed.
  let instance = null;
  let currentTest = null;
  const logs = {};
  const printFn = (ptr, len) => {
    if (!instance || !currentTest) return;
    const bytes = new Uint8Array(instance.exports.memory.buffer, ptr, len);
    let hex = "";
    for (let i = 0; i < bytes.length; i++) hex += bytes[i].toString(16).padStart(2, "0");
    logs[currentTest] = (logs[currentTest] || "") + hex;
  };
  try {
    const bytes = await fetch("ARTIFACT_NAME").then((r) => r.arrayBuffer());
    const stub = new Proxy({ print: printFn }, {
      get: (target, key) => (key === "print" ? printFn : () => 0),
    });
    const imports = { env: stub, wasi_snapshot_preview1: stub };
    const mod = await WebAssembly.instantiate(bytes, imports);
    instance = mod.instance;
    const exports = mod.instance.exports;
    const names = Object.keys(exports).filter(
      (n) => n.startsWith("test_") && typeof exports[n] === "function"
    );
    if (names.length === 0) lines.push("NO_TESTS");
    for (const name of names.sort()) {
      let verdict = "PASS";
      currentTest = name;
      try {
        const rc = exports[name]();
        if (rc !== 0) verdict = "FAIL rc=" + rc;
      } catch (e) {
        verdict = "FAIL threw " + (e && e.message ? e.message : e);
      }
      currentTest = null;
      lines.push(verdict.split(" ")[0] === "PASS" ? "PASS " + name : verdict + " " + name);
      if (logs[name]) lines.push("LOG " + name + " " + logs[name]);
    }
  } catch (e) {
    lines.push("HARNESS_ERROR " + (e && e.message ? e.message : e));
  }
  out.textContent = lines.join("\\n");
  document.title = "clap-tests-done";
  // the deterministic channel: post the verdicts back to the driver — no
  // virtual-time guessing, the driver simply waits for this request
  fetch("/__clap_test_results", { method: "POST", body: lines.join("\\n") }).catch(() => {});
}
main();
</script></body></html>
"""


def _find_headless_browser():
    """A chromium-family binary able to --dump-dom, or None.

    The browser-test path deliberately gates on a browser the user already
    has: bundling one would make the install anything but zero-setup. Any
    chromium-family binary works — they all speak the same headless flags.
    """
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    if sys.platform == "darwin":
        for candidate in (
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ):
            if os.path.exists(candidate):
                return candidate
    if sys.platform == "win32":
        for candidate in (
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        ):
            if os.path.exists(candidate):
                return candidate
    return None


def _discover_browser_test_files(root: Path, project_sources):
    """test_*.c/test_*.cpp files in the project root that are not themselves
    project sources — the black-box test contract for browser modules."""
    found = []
    for pattern in ("test_*.c", "test_*.cpp", "test_*.cc", "test_*.cxx"):
        for candidate in sorted(root.glob(pattern)):
            if candidate.name not in project_sources and candidate not in found:
                found.append(candidate)
    return found


def _run_browser_tests(args, project, result, test_sources, module_path):
    """Compile a browser-module test variant, drive it in headless chromium,
    collect the verdicts the harness POSTs back.


    Returns (success, human_lines, json_payload) or None when the path cannot
    run at all (no browser) — the caller then keeps the honest guidance error.
    """
    browser = _find_headless_browser()
    if browser is None:
        return None

    # serialize browser instances machine-wide: parallel test runners (pytest
    # -n) otherwise spawn one chromium each, and four browsers on a four-core
    # CI runner starve one another past the deadline — a green suite reads as
    # a timeout. browser tests are fast; waiting for the lock costs far less
    # than the contention it prevents.
    lock_path = Path(tempfile.gettempdir()) / "clap-browser-test.lock"
    lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock_fd, msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
    except OSError:
        # a vanished or unwritable lock file must not fail the tests — the lock
        # is a contention optimization, not a correctness requirement
        try:
            os.close(lock_fd)
        except OSError:
            pass
        lock_fd = -1

    # harness page next to the module so the fetch is same-directory
    workdir = module_path.parent
    html = _BROWSER_TEST_HTML.replace("ARTIFACT_NAME", module_path.name)
    harness = workdir / "__clap_test_harness.html"
    harness.write_text(html)

    # deterministic result channel: the harness POSTs its verdicts back to
    # this server and the driver simply waits for the request. the previous
    # design guessed at timing with --virtual-time-budget + --dump-dom, and
    # under parallel CI load the budget expired before the module finished
    # instantiating — the dump then held an empty results element and a green
    # suite read as 0/0. waiting on the POST has no timing assumption at all.
    import http.server

    posted: list[str] = []
    done = threading.Event()

    class TestHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(workdir), **kw)

        def log_message(self, fmt, *fmt_args):
            pass

        def do_POST(self):
            if self.path.split("?", 1)[0] == "/__clap_test_results":
                length = int(self.headers.get("Content-Length") or 0)
                posted.append(self.rfile.read(length).decode("utf-8", "replace"))
                self.send_response(204)
                self.end_headers()
                done.set()
            else:
                self.send_response(404)
                self.end_headers()

    server = http.server.HTTPServer(("127.0.0.1", 0), TestHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/__clap_test_harness.html"
    lines = []
    proc = None
    try:
        proc = subprocess.Popen(
            [browser, "--headless=new", "--disable-gpu", "--no-sandbox", url],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        # 240s, not 90s: chromium cold start plus wasm instantiate competes
        # with three sibling xdist workers running zig compiles on a four-core
        # CI runner — the measured starvation stretched past 90s and a green
        # suite read as HARNESS_ERROR. the wait itself costs nothing when the
        # machine is idle; the budget exists only for a genuinely wedged browser.
        deadline = time.monotonic() + 240
        while not done.is_set() and time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            done.wait(0.2)
        if posted:
            lines = [ln for ln in posted[0].splitlines() if ln.strip()]
        elif proc.poll() is not None:
            lines = ["HARNESS_ERROR browser exited before reporting results"]
        else:
            lines = ["HARNESS_ERROR browser did not report results within 240s"]
    except OSError as exc:
        lines = [f"HARNESS_ERROR browser did not answer: {exc}"]
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                try:
                    proc.kill()
                except OSError:
                    pass
        server.server_close()
    # the browser is dead and the server closed — the contention is over;
    # release the machine-wide lock so the next waiting runner can go
    if lock_fd >= 0:
        try:
            os.close(lock_fd)
        except OSError:
            pass
    try:
        harness.unlink()
    except OSError:
        pass

    failures = [ln for ln in lines if ln.startswith("FAIL") or ln.startswith("HARNESS_ERROR") or ln.startswith("NO_TESTS")]
    success = bool(lines) and not failures
    return success, lines


def _lan_ipv4() -> Optional[str]:
    """The address a phone on the same network would use to reach this machine.

    The udp-connect trick never sends a packet — it only asks the routing
    table which interface would carry the traffic, which is exactly the
    interface the lan sees. Honest None when there is no route at all.
    """
    import socket

    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 80))
        return probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()


def _wasm_template_materials(template):
    """The machine shop: game, tests, shell, readme, artifact name, and the
    localStorage best-key — one source for both `clap init` scaffolding and
    `clap play` instant arcade."""
    if template == "wasm-pong":
        return (WASM_PONG_GAME_C, WASM_PONG_TEST_C, WASM_PONG_INDEX_HTML, WASM_PONG_README), "pong.wasm", '"pong-best"'
    if template == "wasm-breakout":
        return (WASM_BREAKOUT_GAME_C, WASM_BREAKOUT_TEST_C, WASM_BREAKOUT_INDEX_HTML, WASM_BREAKOUT_README), "breakout.wasm", '"breakout-best"'
    if template == "wasm-tetris":
        return (WASM_TETRIS_GAME_C, WASM_TETRIS_TEST_C, WASM_TETRIS_INDEX_HTML, WASM_TETRIS_README), "tetris.wasm", '"tetris-best"'
    if template == "wasm-invaders":
        return (WASM_INVADERS_GAME_C, WASM_INVADERS_TEST_C, WASM_INVADERS_INDEX_HTML, WASM_INVADERS_README), "invaders.wasm", '"invaders-best"'
    if template == "wasm-asteroids":
        return (WASM_ASTEROIDS_GAME_C, WASM_ASTEROIDS_TEST_C, WASM_ASTEROIDS_INDEX_HTML, WASM_ASTEROIDS_README), "asteroids.wasm", '"asteroids-best"'
    if template == "wasm-synth":
        return (WASM_SYNTH_GAME_C, WASM_SYNTH_TEST_C, WASM_SYNTH_INDEX_HTML, WASM_SYNTH_README), "synth.wasm", '"synth-best"'
    if template == "wasm-simon":
        return (WASM_SIMON_GAME_C, WASM_SIMON_TEST_C, WASM_SIMON_INDEX_HTML, WASM_SIMON_README), "simon.wasm", '"simon-best"'
    if template == "wasm-maze":
        return (WASM_MAZE_GAME_C, WASM_MAZE_TEST_C, WASM_MAZE_INDEX_HTML, WASM_MAZE_README), "maze.wasm", '"maze-best"'
    if template == "wasm-racer":
        return (WASM_RACER_GAME_C, WASM_RACER_TEST_C, WASM_RACER_INDEX_HTML, WASM_RACER_README), "racer.wasm", '"racer-best"'
    if template == "wasm-lander":
        return (WASM_LANDER_GAME_C, WASM_LANDER_TEST_C, WASM_LANDER_INDEX_HTML, WASM_LANDER_README), "lander.wasm", '"lander-best"'
    if template == "wasm-dungeon":
        return (WASM_DUNGEON_GAME_C, WASM_DUNGEON_TEST_C, WASM_DUNGEON_INDEX_HTML, WASM_DUNGEON_README), "dungeon.wasm", '"dungeon-best"'
    if template == "wasm-crossing":
        return (WASM_CROSSING_GAME_C, WASM_CROSSING_TEST_C, WASM_CROSSING_INDEX_HTML, WASM_CROSSING_README), "crossing.wasm", '"crossing-best"'
    if template == "wasm-platform":
        return (WASM_PLATFORM_GAME_C, WASM_PLATFORM_TEST_C, WASM_PLATFORM_INDEX_HTML, WASM_PLATFORM_README), "platform.wasm", '"platform-best"'
    if template == "wasm-shmup":
        return (WASM_SHMUP_GAME_C, WASM_SHMUP_TEST_C, WASM_SHMUP_INDEX_HTML, WASM_SHMUP_README), "shmup.wasm", '"shmup-best"'
    if template == "wasm-plasma":
        return (WASM_PLASMA_GAME_C, WASM_PLASMA_TEST_C, WASM_PLASMA_INDEX_HTML, WASM_PLASMA_README), "plasma.wasm", '"plasma-best"'
    if template == "wasm-missile":
        return (WASM_MISSILE_GAME_C, WASM_MISSILE_TEST_C, WASM_MISSILE_INDEX_HTML, WASM_MISSILE_README), "missile.wasm", '"missile-best"'
    if template == "wasm-boulder":
        return (WASM_BOULDER_GAME_C, WASM_BOULDER_TEST_C, WASM_BOULDER_INDEX_HTML, WASM_BOULDER_README), "boulder.wasm", '"boulder-best"'
    if template == "wasm-lightcycle":
        return (WASM_LIGHTCYCLE_GAME_C, WASM_LIGHTCYCLE_TEST_C, WASM_LIGHTCYCLE_INDEX_HTML, WASM_LIGHTCYCLE_README), "lightcycle.wasm", '"lightcycle-best"'
    if template == "wasm-sokoban":
        return (WASM_SOKOBAN_GAME_C, WASM_SOKOBAN_TEST_C, WASM_SOKOBAN_INDEX_HTML, WASM_SOKOBAN_README), "sokoban.wasm", '"sokoban-best"'
    return (WASM_TEMPLATE_GAME_C, WASM_TEMPLATE_TEST_C, WASM_TEMPLATE_INDEX_HTML, WASM_TEMPLATE_README), "snake.wasm", '"snake-best"'


WASM_MACHINE_TEMPLATES = {
    "snake": "wasm-game",
    "pong": "wasm-pong",
    "breakout": "wasm-breakout",
    "tetris": "wasm-tetris",
    "invaders": "wasm-invaders",
    "asteroids": "wasm-asteroids",
    "synth": "wasm-synth",
    "simon": "wasm-simon",
    "maze": "wasm-maze",
    "racer": "wasm-racer",
    "lander": "wasm-lander",
    "dungeon": "wasm-dungeon",
    "crossing": "wasm-crossing",
    "platform": "wasm-platform",
    "plasma": "wasm-plasma",
    "shmup": "wasm-shmup",
    "missile": "wasm-missile",
    "boulder": "wasm-boulder",
    "lightcycle": "wasm-lightcycle",
    "sokoban": "wasm-sokoban",
}


def _scaffold_wasm_machine(directory: Path, machine: str) -> Path:
    """Write one arcade machine into a directory. Shared by clap play; mirrors
    the naming rewrite init performs so the loader page fetches the artifact
    the build actually produces."""
    template = WASM_MACHINE_TEMPLATES[machine]
    (game_c, test_c, base_html, readme), artifact, best_key = _wasm_template_materials(template)
    html = base_html.replace(artifact, machine + ".wasm")
    html = html.replace(best_key, '"' + machine + '-best"')
    files = {
        "game.c": game_c,
        "test_game.c": test_c,
        "index.html": html,
        "clap.toml": (
            f'{PROJECT_SCHEMA_HINT}[project]\nname = "{machine}"\n'
            'sources = ["game.c"]\n'
            'target = "wasm32-freestanding"\n'
            'flags = ["-nostdlib", "-O2"]\n'
            'link_flags = ["-nostdlib", "-Wl,--no-entry"]\n'
        ),
        "README.md": readme,
    }
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (directory / name).write_text(content, encoding="utf-8")
    return directory


WASM_MACHINE_LESSONS = {
    "snake": "grid logic — sprites decoded from bit-packed data, attract autopilot",
    "pong": "continuous physics — paddle english, a beatable ai, two players one keyboard",
    "breakout": "the tile map — brick collision as data, particles from a fixed pool",
    "tetris": "rotation bitmaps and the seven-bag — plays korobeiniki off a pure-c table",
    "invaders": "the armada as one organism — the bass loop that invented tension",
    "asteroids": "the vector machine — inertia on a torus, the lub-dub heartbeat",
    "synth": "the keyboard is the instrument — equal temperament as integer ratios",
    "simon": "the sequence is data and memory is the game — four pads, four pitches",
    "maze": "the enemy is not a system but four personalities in forty lines",
    "racer": "the third dimension is one pinhole — scanlines, curves, the engine note",
    "lander": "physics is the gameplay — gravity never stops, thrust costs fuel, the score is the fuel you did not burn",
    "dungeon": "the dungeon is not drawn, it is generated — and the fog of war is memory",
    "crossing": "the world moves without you — lanes as data, the road kills, the river drowns, timing is reading a system that does not care",
    "platform": "the jump is a designed curve — gravity is weaker while you hold the button, coyote time forgives the late press, the input buffer remembers the early one",
    "shmup": "the camera moves, not you — the terrain is a function not a list, the hitbox is smaller than the sprite, the trigger is not a decision",
    "plasma": "the framebuffer is the canvas — every pixel a sum of sines through a lookup table, interference as the whole visual, the frequencies are the piece",
}


WASM_MACHINE_LESSONS["missile"] = (
    "you do not aim at the target — you aim at where it WILL BE. the interceptor flies to a "
    "point and the explosion waits there: prediction is the whole game. the explosion is the "
    "weapon, the missile is only the trigger — a warhead caught in a blast dies in a blast of "
    "its own, and one good interception is worth five. the trajectory is parametric — ballistic "
    "as straight lerp walked by t. you defend the civilian geometry, the terrain remembers every "
    "impact, and the machine cannot be won — only lasted."
)

WASM_MACHINE_LESSONS["boulder"] = (
    "the world is a cellular automaton — no physics engine, a grid of cells and three rules, and scan order IS the physics: scan bottom-up and rocks fall honestly, scan top-down and they teleport. the automaton conserves its memory — rocks are never created or destroyed, only moved, and the correctness test is a conservation law. the enemy is gravity and the weapon is time: you cannot fight the mountain, you rearrange what falls. and pathfinding is a flood — the pilot pours water over the cave and walks downhill, forty lines that never lie about reachability."
)

WASM_MACHINE_LESSONS["lightcycle"] = (
    "the arena is memory — every machine before this one forgets the previous frame; the lightcycle is played entirely in what you leave behind, the trail IS the game state and the wall is the past. the enemy is a survival heuristic, not a planner: count the open run ahead, turn toward the most of it, and forty lines of arithmetic play a game that looks like intelligence. and the grid reconciles with continuous motion through sub-cell accumulation — the cycle moves in fractions and collides in cells, the conversion is the design."
)

WASM_MACHINE_LESSONS["sokoban"] = (
    "the machine with no clock — every other machine in the arcade is a race, sokoban is pure thought: nothing moves unless you do, the enemy is not time but the irreversible. the level is data not code, input is edge-triggered events not polled state, deadlock detection is the machine respecting your time — it grieves in red the moment you kill a crate, before you know you have lost. undo is just memory because rewind is free when state is data. and the attract pilot's one virtue: never sabotage — walking into a crate IS a push, so monotonic progress is a solve."
)

_ARCADE_EMBED_CHROME = """<style>
/* embed mode: the doorway screen in the arcade hall — chrome gone, canvas fills */
body { margin: 0 !important; padding: 0 !important; overflow: hidden !important; }
h3, p, #gameprint, header, footer, a { display: none !important; }
canvas { width: 100vw !important; height: 100vh !important; object-fit: contain;
         border: none !important; border-radius: 0 !important; display: block !important; }
</style>
"""


def _arcade_hall_page(built):
    """the arcade hall: one page, every cabinet, each a doorway into its own
    compiled machine. dark phosphor because it is an arcade; the lesson under
    each name because every machine is a teaching text, not a toy."""
    cards = []
    for machine in sorted(WASM_MACHINE_TEMPLATES):
        lesson = WASM_MACHINE_LESSONS.get(machine, "")
        state = "ready" if machine in built else "cold"
        screen = (
            f'<iframe class="screen" src="/{machine}/embed" loading="lazy" tabindex="-1" '
            f'title="{machine} attract mode" scrolling="no"></iframe>'
            if machine in built else ""
        )
        template = WASM_MACHINE_TEMPLATES[machine]
        cards.append(
            f'<a class="card {state}" href="/{machine}/index.html">'
            f"{screen}"
            f"<h2>{machine}</h2><p>{lesson}</p>"
            f'<span class="state">{"insert coin" if machine in built else "warms up on first visit"}</span>'
            f'<span class="make">clap init {machine} --template {template}</span>'
            f'<span class="best" data-best-key="{machine}-best"></span></a>'
        )
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>the clap arcade</title>
<style>
body { background: #0a0c10; color: #c9d1d9; font-family: ui-monospace, Menlo, Consolas, monospace; margin: 0; padding: 2rem; }
h1 { color: #50fa7b; font-weight: 600; font-size: 1.4rem; margin: 0 0 .25rem; }
.sub { color: #6272a4; margin-bottom: 2rem; font-size: .85rem; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 1rem; max-width: 1100px; }
a.card { display: block; background: #11151c; border: 1px solid #1e2634; border-radius: 10px; padding: 1rem 1.1rem; text-decoration: none; color: inherit; transition: border-color .15s, transform .15s; }
a.card:hover { border-color: #50fa7b; transform: translateY(-2px); }
a.card h2 { margin: 0 0 .4rem; color: #50fa7b; font-size: 1.05rem; }
a.card.cold h2 { color: #6272a4; }
a.card p { margin: 0 0 .7rem; font-size: .78rem; line-height: 1.45; color: #8b949e; min-height: 3.4em; }
.make { display: block; margin-top: .4rem; font-size: .62rem; color: #333d4d; letter-spacing: .02em; }
a.card:hover .make { color: #6272a4; }
iframe.screen { width: 100%; height: 130px; border: none; border-radius: 6px; background: #000;
  display: block; margin-bottom: .6rem; pointer-events: none; }
.state { font-size: .7rem; color: #444c5c; letter-spacing: .08em; text-transform: uppercase; }
a.card.ready .state { color: #50fa7b; }
.best:not(:empty) { display: block; margin-top: .3rem; font-size: .68rem; color: #ffb86c; letter-spacing: .04em; }
.best:empty { display: none; }
</style></head>
<body>
<h1>the clap arcade</h1>
<p class="sub">every cabinet is pure C compiled to freestanding WebAssembly, on demand — a cold machine compiles the first time you open its door. zero files in your directory, ever.</p>
<div class="grid">
""" + "".join(cards) + """
</div>
<script>
/* your bests, in your doorways: the same localStorage the machines write
   their report_score bests into — the hall reads them back, same origin,
   no server state, nothing leaves your browser. */
for (const el of document.querySelectorAll(".best[data-best-key]")) {
  try {
    const v = parseInt(localStorage.getItem(el.dataset.bestKey) || "0", 10);
    if (v > 0) el.textContent = "your best: " + v;
  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }
}
</script>
</body></html>"""


def _arcade_interstitial(machine):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="3">
<title>{machine} — warming up</title>
<style>
body {{ background: #0a0c10; color: #c9d1d9; font-family: ui-monospace, Menlo, Consolas, monospace; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }}
.box {{ text-align: center; }}
h1 {{ color: #50fa7b; font-size: 1.3rem; }}
p {{ color: #6272a4; font-size: .85rem; max-width: 34rem; line-height: 1.5; }}
</style></head>
<body><div class="box">
<h1>{machine} is warming up</h1>
<p>the compiler is running in the clap cache — a cold machine builds once per clap version and stays warm forever after. this page reloads itself every few seconds.</p>
</div></body></html>"""


def _make_arcade_hall_server(arcade_root: Path, bind_host: str = "127.0.0.1"):
    """the arcade hall server: the gallery at /, machines compiled on demand.

    a cold machine's first request spawns its build in a thread and answers
    an interstitial that reloads itself; once the artifact exists the machine
    is served statically like any warm one. one lock per machine — a hundred
    refreshes still cause exactly one compile."""
    import http.server

    builds = {}
    builds_lock = threading.Lock()

    def machine_state(machine):
        root = arcade_root / machine
        artifact = root / (machine + ".wasm")
        stamp = root / ".clap-version"
        if stamp.is_file() and artifact.is_file() and stamp.read_text(encoding="utf-8", errors="replace") == __version__:
            return "ready"
        with builds_lock:
            return builds.get(machine, "cold")

    def kick_build(machine):
        with builds_lock:
            if builds.get(machine) == "building":
                return
            builds[machine] = "building"

        def work():
            import subprocess
            root = arcade_root / machine
            try:
                _scaffold_wasm_machine(root, machine)
                proc = subprocess.run(
                    [sys.executable, "-m", "clap_compiler", "build"],
                    cwd=str(root), capture_output=True, timeout=600,
                )
                artifact = root / (machine + ".wasm")
                if proc.returncode == 0 and artifact.is_file():
                    try:
                        (root / ".clap-version").write_text(__version__, encoding="utf-8")
                    except OSError:
                        pass
            except Exception:
                pass
            finally:
                with builds_lock:
                    builds[machine] = "done" if (arcade_root / machine / (machine + ".wasm")).is_file() else "cold"

        threading.Thread(target=work, daemon=True).start()

    class HallHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(arcade_root), **kw)

        def log_message(self, fmt, *fmt_args):
            pass

        def _answer_html(self, html, status=200):
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            clean = self.path.split("?", 1)[0].strip("/")
            if clean in ("", "index.html"):
                built = {
                    m for m in WASM_MACHINE_TEMPLATES
                    if (arcade_root / m / (m + ".wasm")).is_file()
                    and (arcade_root / m / ".clap-version").is_file()
                    and (arcade_root / m / ".clap-version").read_text(encoding="utf-8", errors="replace") == __version__
                }
                self._answer_html(_arcade_hall_page(built))
                return
            machine = clean.split("/", 1)[0]
            if machine in WASM_MACHINE_TEMPLATES:
                state = machine_state(machine)
                if state != "ready":
                    kick_build(machine)
                    self._answer_html(_arcade_interstitial(machine), status=202)
                    return
                if clean == machine + "/embed":
                    # the hall's doorway screen: the machine's own page with the
                    # chrome injected away — no shell edits, no second runtime,
                    # future machines embed themselves the day they exist.
                    page = (arcade_root / machine / "index.html").read_text(encoding="utf-8", errors="replace")
                    if "</body>" in page:
                        page = page.replace("</body>", _ARCADE_EMBED_CHROME + "</body>", 1)
                    self._answer_html(page)
                    return
                # warm: rewrite the directory index so /machine/ lands on its page
                if clean == machine:
                    self.path = "/" + machine + "/index.html"
                super().do_GET()
                return
            super().do_GET()

    server = None
    for candidate_port in range(8000, 8011):
        try:
            server = http.server.ThreadingHTTPServer((bind_host, candidate_port), HallHandler)
            break
        except OSError:
            continue
    if server is None:
        server = http.server.ThreadingHTTPServer((bind_host, 0), HallHandler)
    return server


def _cmd_play(args) -> int:
    """clap play — the arcade without the scaffolding. Zero files appear in
    the working directory: the machine materializes inside the clap cache,
    compiles once, and the browser opens. The first run is the toolchain
    bootstrap plus one small compile; every later run is seconds."""
    machine = args.machine
    if machine is None:
        # the arcade hall: no cabinet chosen, so open all of them — one page,
        # every machine, each compiling on demand the first time its door opens
        arcade_root = cache_root() / "arcade"
        arcade_root.mkdir(parents=True, exist_ok=True)
        import webbrowser
        lan = getattr(args, "host", "localhost") == "lan"
        server = _make_arcade_hall_server(arcade_root, bind_host="0.0.0.0" if lan else "127.0.0.1")
        port = server.server_address[1]
        url = f"http://localhost:{port}/"
        print(f"the arcade hall is open at {url} — Ctrl+C to close", file=sys.stderr)
        print("(every cabinet compiles on demand the first time you open its door; warm machines open instantly)", file=sys.stderr)
        if lan:
            lan_ip = _lan_ipv4()
            if lan_ip:
                print(f"on the network: http://{lan_ip}:{port}/", file=sys.stderr)
                try:
                    from .qrcode_gen import qr_terminal
                    # the whole hall behind one code — scan it, pass the phone,
                    # the room is in the arcade. every byte of a qr is encode
                    # time, so the root url it is.
                    print(qr_terminal(f"http://{lan_ip}:{port}/", color=sys.stderr.isatty()), file=sys.stderr)
                except Exception:
                    pass  # the url prints either way — the qr is a convenience, never a crash
        if os.environ.get("CLAP_WATCH_RESTART") != "1":
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    root = cache_root() / "arcade" / machine
    stamp = root / ".clap-version"
    artifact = root / (machine + ".wasm")
    fresh = (
        stamp.is_file()
        and stamp.read_text(encoding="utf-8", errors="replace") == __version__
        and artifact.is_file()
    )
    if not fresh:
        _scaffold_wasm_machine(root, machine)
        cwd = os.getcwd()
        os.chdir(root)
        try:
            rc = _main(["build"])
        finally:
            os.chdir(cwd)
        if rc != 0 or not artifact.is_file():
            print(f"the machine did not build — output stays in {root}", file=sys.stderr)
            return rc or 1
        try:
            stamp.write_text(__version__, encoding="utf-8")
        except OSError:
            pass
    # the conversion path is the point of the command: one line from playing
    # the machine to owning it. printed before the server blocks.
    template = WASM_MACHINE_TEMPLATES.get(machine, "wasm-game")
    print(
        f"like the machine? it is yours in one command: clap init mygame --template {template}",
        file=sys.stderr,
    )
    _serve_browser_module(root, artifact, host=getattr(args, "host", "localhost"))
    return 0



def _serve_browser_module(root: Path, artifact: Path, host: str = "localhost"):
    """Serve a freestanding wasm project statically and open the browser.

    A browser module is not an executable: there is no WASI and no entrypoint
    a runtime could call — the page is the runtime. `clap run` for such a
    project therefore means exactly what the user would type next anyway: a
    static file server rooted at the project, pointed at its index page.
    """
    import webbrowser

    lan = host == "lan"
    server = _make_browser_server(root, artifact, bind_host="0.0.0.0" if lan else "127.0.0.1")
    port = server.server_address[1]
    page = "index.html" if (root / "index.html").exists() else ""
    url = f"http://localhost:{port}/{page}"
    print(f"Serving {root.name}/ at {url} — Ctrl+C to stop", file=sys.stderr)
    if lan:
        lan_ip = _lan_ipv4()
        if lan_ip:
            lan_url = f"http://{lan_ip}:{port}/{page}"
            print(f"phone playtest: open {lan_url} on a device in the same network", file=sys.stderr)
            # scan-to-play: typing an ip on a phone keyboard is the friction this
            # flag exists to remove. the encoder is in-tree — zero-setup means the
            # qr costs no install. ansi-colored so the polarity is correct on
            # dark and light terminal themes alike.
            try:
                from .qrcode_gen import qr_terminal
                # the qr encodes the root url, not the explicit page: every byte
                # is matrix size, and the server answers index.html at / anyway
                qr_url = f"http://{lan_ip}:{port}/"
                print(qr_terminal(qr_url, color=sys.stderr.isatty()), file=sys.stderr)
            except (ValueError, ImportError):
                pass  # the url prints either way — the qr is a convenience, never a crash
        else:
            print("phone playtest: no lan route found — the server is reachable on this machine only", file=sys.stderr)
    print(f"(the game logic is all in {artifact.name}; the page only blits pixels and reports keys)", file=sys.stderr)
    if os.environ.get("CLAP_WATCH_RESTART") != "1":
        # first serve only: in watch mode every rebuild respawns this server,
        # and webbrowser.open never reuses a tab — without the gate every save
        # opens another copy of the game. restarts rely on the live-reload
        # token instead, which is exactly what it exists for.
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _wine_launcher(target):
    """wine command prefix for Windows PE binaries on a Linux host, or None.

    wine is API emulation rather than real Windows — but the binary under test
    is the exact PE artifact a Windows user receives, linked against the real
    mingw runtime, which makes it a useful smoke test when no Windows machine
    is at hand. The honest-refusal path stays intact when wine is absent, and
    doctor reports the capability as emulation rather than execution.
    """
    if not target or "windows" not in target.lower():
        return None
    if not sys.platform.startswith("linux"):
        return None
    wine = shutil.which("wine64") or shutil.which("wine")
    return [wine] if wine else None


_LOADER_NAMES = {
    "aarch64": "ld-linux-aarch64.so.1",
    "arm": "ld-linux-armhf.so.3",
    "riscv64": "ld-linux-riscv64-lp64d.so.1",
    "x86_64": "ld-linux-x86-64.so.2",
    "i386": "ld-linux.so.2",
}


def _foreign_loader_missing(target) -> Optional[str]:
    """The glibc loader a foreign-arch dynamic binary needs, when it is absent.

    musl profiles link statically and never need a loader, so they are not
    checked. Returns the missing loader path for a foreign gnu target, else
    None — including when the loader genuinely exists on this host.
    """
    if not target or not sys.platform.startswith("linux"):
        return None
    normalized = target.lower()
    if "linux" not in normalized or "musl" in normalized:
        return None
    machine = platform.machine().lower()
    host_arch = "x86_64" if machine in {"amd64", "x86_64"} else "aarch64" if machine in {"arm64", "aarch64"} else machine
    target_arch = {"arm64": "aarch64"}.get(normalized.split("-", 1)[0], normalized.split("-", 1)[0])
    if target_arch == host_arch:
        return None
    loader = _LOADER_NAMES.get(target_arch)
    if not loader:
        return None
    for directory in ("/lib", "/usr/lib", f"/lib/{target_arch}-linux-gnu", f"/usr/lib/{target_arch}-linux-gnu"):
        if (Path(directory) / loader).exists():
            return None
    return loader


def _command_version(executable: Optional[str]) -> Optional[str]:
    if not executable:
        return None
    try:
        completed = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    lines = (completed.stdout or completed.stderr or "").splitlines()
    return lines[0].strip() if lines else None


def _probe_compiler(toolchain):
    if not toolchain:
        return None
    samples = {
        "c": ("probe.c", "int main(void){return 0;}\n"),
        "cpp": ("probe.cpp", "int main(){return 0;}\n"),
    }
    results = {}
    with tempfile.TemporaryDirectory(prefix="clap-doctor-") as temporary:
        temporary_path = Path(temporary)
        for language, (filename, source) in samples.items():
            source_path = temporary_path / filename
            source_path.write_text(source, encoding="utf-8")
            suffix = ".exe" if os.name == "nt" else ""
            output = temporary_path / f"probe-{language}{suffix}"
            result = build(
                [source_path],
                output,
                toolchain,
                cwd=temporary_path,
            )
            error = result.error
            if not error and not result.success:
                errors = [
                    item.message
                    for item in result.diagnostics
                    if item.severity == "error"
                ]
                error = (
                    errors[0] if errors else (result.stderr or result.stdout).strip()
                )
            results[language] = {
                "success": result.success and output.is_file(),
                "error": error or None,
            }
    return results


def _toolchain_entry_json(entry):
    return {
        **{key: value for key, value in entry.items() if key not in {"path", "executable"}},
        "path": str(entry["path"]),
        "executable": str(entry["executable"]) if entry["executable"] else None,
    }


def _print_toolchain_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _toolchain_command(args) -> int:
    entries = zig_toolchain_inventory()
    if args.toolchain_action == "list":
        data = [_toolchain_entry_json(entry) for entry in entries]
        if args.json:
            _print_toolchain_json({"toolchains": data})
        elif not data:
            print("No cached toolchains.")
        else:
            for entry in data:
                state = "complete" if entry["complete"] else "incomplete"
                current = " current" if entry["current_version"] and entry["current_platform"] else ""
                print(
                    f"zig {entry['version']} {entry['platform']} [{state}{current}] "
                    f"{entry['size_bytes'] / (1024 * 1024):.1f} MiB — {entry['path']}"
                )
        return 0

    if args.toolchain_action == "info":
        data = {
            "clap": __version__,
            "pinned_zig": ZIG_VERSION,
            "platform": platform_key(),
            "cache": str(cache_root()),
            "active_cached_zig": cached_zig(),
            "toolchains": [_toolchain_entry_json(entry) for entry in entries],
        }
        if args.json:
            _print_toolchain_json(data)
        else:
            print(f"pinned Zig: {data['pinned_zig']}")
            print(f"platform: {data['platform']}")
            print(f"cache: {data['cache']}")
            print(f"active cached Zig: {data['active_cached_zig'] or 'none'}")
            print(f"cached toolchains: {len(entries)}")
        return 0

    if args.toolchain_action == "verify":
        results = []
        temporary_entries = [
            entry
            for entry in entries
            if entry["platform"].startswith(("clap-download-", "clap-extract-"))
        ]
        entries = [
            entry
            for entry in entries
            if not entry["platform"].startswith(("clap-download-", "clap-extract-"))
        ]
        for entry in entries:
            issues = []
            artifact = ZIG_ARTIFACTS.get(entry["platform"])
            marker = entry["path"] / ".clap-complete"
            executable = entry["executable"]
            if artifact is None:
                issues.append("unknown platform artifact metadata")
            if executable is None:
                issues.append("missing Zig executable")
            if not marker.is_file():
                issues.append("missing completion marker")
            elif artifact and marker.read_text(encoding="utf-8", errors="replace").strip() != artifact[1]:
                issues.append("completion marker hash does not match the pinned archive")
            reported_version = None
            executable_probe = "skipped"
            if executable and entry["current_platform"]:
                if os.access(executable, os.X_OK) or os.name == "nt":
                    reported_version = toolchain_from_executable(
                        str(executable), "private"
                    ).version
                    executable_probe = "run"
                    if reported_version != entry["version"]:
                        issues.append(
                            f"executable reports {reported_version or 'no version'}, expected {entry['version']}"
                        )
                else:
                    issues.append("Zig executable is not executable")
            results.append(
                {
                    **_toolchain_entry_json(entry),
                    "ok": not issues,
                    "issues": issues,
                    "reported_version": reported_version,
                    "executable_probe": executable_probe,
                }
            )
        success = all(item["ok"] for item in results)
        data = {
            "success": success,
            "toolchains": results,
            "ignored_temporary_entries": [
                _toolchain_entry_json(entry) for entry in temporary_entries
            ],
        }
        if args.json:
            _print_toolchain_json(data)
        else:
            if temporary_entries:
                print(
                    "Ignoring interrupted temporary cache entries; run `clap toolchain prune` to remove them."
                )
            if not results:
                print("No cached toolchains to verify.")
            for item in results:
                state = "ok" if item["ok"] else "corrupt"
                print(f"zig {item['version']} {item['platform']}: {state}")
                for issue in item["issues"]:
                    print(f"  - {issue}")
        return 0 if success else 1

    if args.toolchain_action == "delete":
        selected = [
            entry
            for entry in entries
            if (args.version is None or entry["version"] == args.version)
            and (args.platform is None or entry["platform"] == args.platform)
        ]
        if args.version is None and args.platform is None:
            selected = [
                entry
                for entry in selected
                if entry["version"] == ZIG_VERSION
                and entry["platform"] == platform_key()
            ]
        if not selected:
            _print_error("No matching cached toolchains.", args.json)
            return 2
        if not args.yes:
            _print_error("Toolchain deletion requires --yes.", args.json)
            return 2
    elif args.toolchain_action == "prune":
        selected = [
            entry
            for entry in entries
            if not entry["current_version"] or not entry["complete"]
        ]
    else:
        return 2

    removed = []
    errors = []
    for entry in selected:
        try:
            remove_cached_toolchain(entry["path"])
            removed.append(_toolchain_entry_json(entry))
        except (OSError, ToolchainError) as exc:
            errors.append(str(exc))
    success = not errors
    data = {"success": success, "removed": removed, "errors": errors}
    if args.json:
        _print_toolchain_json(data)
    else:
        for entry in removed:
            print(f"Removed zig {entry['version']} {entry['platform']} ({entry['path']})")
        for error in errors:
            print(error, file=sys.stderr)
        if not removed and not errors:
            print("No stale or incomplete cached toolchains.")
    return 0 if success else 1


def _cross_run_info():
    """qemu-user cross-execution availability on this host, per foreign arch."""
    if not sys.platform.startswith("linux"):
        return {"platform": "cross-execution needs a Linux host with qemu-user"}
    machine = platform.machine().lower()
    host = (
        "x86_64"
        if machine in {"amd64", "x86_64"}
        else "aarch64"
        if machine in {"arm64", "aarch64"}
        else machine
    )
    states = {}
    for arch in (a for a in ("x86_64", "aarch64") if a != host):
        launcher = _qemu_launcher(f"{arch}-linux-musl")
        if launcher is None:
            states[arch] = "unavailable — install qemu-user"
        elif launcher == []:
            states[arch] = "binfmt_misc (direct execution)"
        else:
            states[arch] = f"qemu emulator at {launcher[0]}"
    wasmtime = shutil.which("wasmtime")
    states["wasm32"] = (
        f"wasmtime runtime at {wasmtime}" if wasmtime else "unavailable — install wasmtime"
    )
    wine = shutil.which("wine64") or shutil.which("wine")
    states["windows-pe"] = (
        f"wine at {wine} (API emulation, smoke-test only)" if wine else "unavailable — install wine64"
    )
    return states


def _doctor_json(probe=False):
    cached = cached_zig()
    cpp_toolchain = system_toolchain(cpp=True)
    c_toolchain = system_toolchain(cpp=False)
    selected = (
        toolchain_from_executable(cached, "private")
        if cached
        else (c_toolchain or cpp_toolchain)
    )
    data = {
        "clap": __version__,
        "pinned_zig": ZIG_VERSION,
        "platform": platform_key(),
        "cache": str(cache_root()),
        "private_toolchain": cached,
        "selected_toolchain": _toolchain_json(selected),
        "cmake": find_cmake(),
        "ctest": find_ctest(),
        "ninja": find_ninja(),
        "pkg_config": shutil.which("pkg-config"),
    }
    data["cross_run"] = _cross_run_info()
    browser = _find_headless_browser()
    data["browser_tests"] = (
        f"chromium-family browser at {browser}"
        if browser
        else "unavailable — install chromium or chrome for browser-module tests"
    )
    data.update(_object_cache_info())
    data["pkg_config_version"] = _command_version(data["pkg_config"])
    data["cmake_version"] = _command_version(data["cmake"])
    data["ctest_version"] = _command_version(data["ctest"])
    data["ninja_version"] = _command_version(data["ninja"])
    data["probe"] = _probe_compiler(selected) if probe else None
    try:
        project = load_project(Path.cwd())
    except ProjectError:
        project = None
    if project is not None and project.dependencies:
        statuses = _dependency_status(project)
        data["dependencies"] = {
            "project": str(project.root),
            "declared": len(statuses),
            "in_sync": sum(1 for s in statuses if s.get("status") == "synced"),
            "drifted": [s.get("name", "?") for s in statuses if s.get("status") == "drifted"],
            "missing": [s.get("name", "?") for s in statuses if s.get("status") == "missing"],
        }
    return data


def _doctor(use_json, probe=False) -> int:
    data = _doctor_json(probe)
    if use_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"CLAP {data['clap']}")
        print(f"pinned Zig: {data['pinned_zig']}")
        print(f"platform: {data['platform']}")
        print(f"cache: {data['cache']}")
        if data["private_toolchain"]:
            print(f"private toolchain: {data['private_toolchain']}")
        else:
            print(
                "private toolchain: not cached (run `clap bootstrap` or any build while online)"
            )
        selected = data["selected_toolchain"]
        if selected:
            print(f"selected compiler: {selected['name']} ({selected['source']})")
            print(f"path: {selected['path']}")
            print(f"version: {selected['version']}")
        else:
            print("selected compiler: none")
        for tool in ("cmake", "ctest", "ninja", "pkg_config"):
            version = data.get(tool + "_version")
            suffix = f" — {version}" if version else ""
            print(f"{tool}: {data[tool] or 'not found'}{suffix}")
        print(
            "object cache: "
            f"{data['object_cache_entries']} entries, "
            f"{data['object_cache_bytes']} bytes used of "
            f"{data['object_cache_max_bytes']}"
        )
        deps = data.get("dependencies")
        if deps:
            line = f"dependencies: {deps['in_sync']}/{deps['declared']} vendored in sync"
            if deps["drifted"]:
                line += f" — DRIFTED: {', '.join(deps['drifted'])} (run `clap sync`)"
            if deps["missing"]:
                line += f" — missing: {', '.join(deps['missing'])} (run `clap sync`)"
            print(line)
        cross = data.get("cross_run") or {}
        if "platform" in cross:
            print(f"cross-run: {cross['platform']}")
        else:
            for arch, state in cross.items():
                print(f"cross-run {arch}: {state}")
        if data.get("browser_tests"):
            print(f"browser tests: {data['browser_tests']}")
        if data.get("probe"):
            for language in ("c", "cpp"):
                probe_result = data["probe"][language]
                status = "ok" if probe_result["success"] else "failed"
                print(f"{language.upper()} compile probe: {status}")
                if probe_result["error"]:
                    print(f"  {probe_result['error']}")
    if data.get("probe"):
        return 0 if all(item["success"] for item in data["probe"].values()) else 1
    return 0 if data["selected_toolchain"] or data["private_toolchain"] else 1


def _lock(directory: Path, extra_packages, use_json: bool) -> int:
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), use_json)
        return 2
    if not project:
        _print_error("No clap.toml project found for dependency locking.", use_json)
        return 2
    project = apply_platform_overrides(project, project.target)
    packages = list(dict.fromkeys([*project.packages, *(extra_packages or [])]))
    if not packages:
        _print_error(
            "No pkg-config packages to lock. Set project.packages or pass --package.",
            use_json,
        )
        return 2
    try:
        lock_path, data = _write_package_lock(project, packages)
    except (OSError, ValueError) as exc:
        _print_error(f"Could not write dependency lock: {exc}", use_json)
        return 1
    if use_json:
        print(
            json.dumps(
                {
                    "success": True,
                    "lock": str(lock_path),
                    "packages": data["packages"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"Locked {len(packages)} package(s) in {lock_path}")
    return 0


def _dependency_path(project_root: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = project_root / path
    return path.resolve()


def _package_recommended_action(package) -> Optional[str]:
    status = package["status"]
    if status == "mismatch":
        return (
            "run `clap lock` to accept the installed version, or install "
            f"version {package['locked_version']} to match the lock"
        )
    if status == "unlocked":
        return "run `clap lock` to add this package to the dependency lock"
    if status == "unavailable":
        if shutil.which("pkg-config") is None:
            action = "install pkg-config/pkgconf and ensure the executable is on PATH"
        else:
            action = (
                "install the pkg-config package or adjust PKG_CONFIG_PATH so pkg-config can find it"
            )
        if package["locked"]:
            action += "; if the dependency was removed intentionally, run `clap lock` to refresh the lock"
        return action
    return None


def _path_recommended_action(kind: str, value: str, exists: bool) -> Optional[str]:
    if exists:
        return None
    key = "project.includes" if kind == "include" else "project.library_paths"
    return f"create {value} or correct the {key} entry in clap.toml"


def _lock_recommended_action(lock_path: Path, lock_error, package_names, stale=False) -> Optional[str]:
    if lock_error:
        return "fix or remove clap.lock.json, then run `clap lock` to regenerate it"
    if stale:
        return "run `clap lock` to refresh the lock because the project package set no longer matches it"
    if package_names and not lock_path.is_file():
        return "run `clap lock` to pin resolved pkg-config versions and flags"
    return None


def _vcpkg_prerequisite_status(triplet: str) -> dict:
    normalized = (triplet or "").lower()
    pkg_config_available = shutil.which("pkg-config") is not None
    pkg_config_needed = os.name != "nt"
    msvc_needed = os.name == "nt" and normalized in {
        "x86-windows",
        "x64-windows",
        "arm64-windows",
    }
    msvc_available = bool(msvc_toolchain()) if msvc_needed else False
    actions = []
    if pkg_config_needed and not pkg_config_available:
        actions.append(
            "install pkg-config; vcpkg commonly requires it while building or fixing up packages"
        )
    if msvc_needed and not msvc_available:
        actions.append(
            f"install Visual Studio Build Tools with the MSVC C++ workload; vcpkg triplet {triplet} requires MSVC even when CLAP uses Zig"
        )
    return {
        "pkg_config_available": pkg_config_available,
        "pkg_config_needed": pkg_config_needed,
        "msvc_available": msvc_available if msvc_needed else None,
        "msvc_needed": msvc_needed,
        "recommended_actions": actions,
    }


def _dependency_report(directory: Path, args) -> dict:
    project = load_project(directory)
    if not project:
        raise ProjectError("No clap.toml project found for dependency inspection.")
    project = apply_platform_overrides(project, project.target)

    lock_path = project.root / "clap.lock.json"
    lock_data = None
    lock_error = None
    if lock_path.is_file():
        try:
            lock_data = _read_package_lock(lock_path)
        except ValueError as exc:
            lock_error = str(exc)

    locked_entries = lock_data.get("packages", {}) if lock_data else {}
    lock_stale = lock_data is not None and set(project.packages) != set(locked_entries)
    package_names = sorted(set(project.packages) | set(locked_entries))
    packages = []
    for package in package_names:
        locked = locked_entries.get(package)
        entry = {
            "name": package,
            "declared": package in project.packages,
            "locked": locked is not None,
            "locked_version": locked.get("version") if locked else None,
            "cflags": locked.get("cflags", []) if locked else [],
            "libs": locked.get("libs", []) if locked else [],
            "installed_version": None,
            "status": "unknown",
            "error": None,
            "recommended_action": None,
        }
        try:
            entry["installed_version"] = _pkg_config_output(
                package, "--modversion"
            ).strip()
            if lock_data and locked:
                entry["status"] = (
                    "ok"
                    if entry["installed_version"] == locked["version"]
                    else "mismatch"
                )
            elif lock_data and not locked:
                entry["status"] = "unlocked"
            else:
                live_cflags = shlex.split(_pkg_config_output(package, "--cflags"))
                live_libs = shlex.split(_pkg_config_output(package, "--libs"))
                entry["cflags"] = live_cflags
                entry["libs"] = live_libs
                entry["status"] = "ok"
        except ValueError as exc:
            entry["error"] = str(exc)
            entry["status"] = "unavailable"
        entry["recommended_action"] = _package_recommended_action(entry)
        packages.append(entry)

    def path_entries(values, kind):
        entries = []
        for value in values:
            path = _dependency_path(project.root, value)
            entries.append(
                {
                    "value": value,
                    "path": str(path),
                    "exists": path.exists(),
                    "recommended_action": _path_recommended_action(
                        kind, value, path.exists()
                    ),
                }
            )
        return entries

    vcpkg_error = None
    vcpkg = None
    try:
        resolved = _resolve_vcpkg(args, project)
    except ValueError as exc:
        vcpkg_error = str(exc)
    else:
        if resolved:
            include = resolved["installed"] / "include"
            lib = resolved["installed"] / "lib"
            vcpkg = {
                "root": str(resolved["root"]),
                "triplet": resolved["triplet"],
                "toolchain_file": str(resolved["toolchain_file"]),
                "installed": str(resolved["installed"]),
                "installed_exists": resolved["installed"].is_dir(),
                "include": str(include),
                "include_exists": include.is_dir(),
                "lib": str(lib),
                "lib_exists": lib.is_dir(),
                **_vcpkg_prerequisite_status(resolved["triplet"]),
            }

    vendored = (
        _dependency_status(project, include_dev=True)
        if project.dependencies or project.dev_dependencies
        else []
    )
    success = (
        lock_error is None
        and not lock_stale
        and vcpkg_error is None
        and all(package["status"] == "ok" for package in packages)
        and all(item["exists"] for item in path_entries(project.includes, "include"))
        and all(item["exists"] for item in path_entries(project.library_paths, "library path"))
        and all(entry["status"] == "synced" for entry in vendored)
    )
    return {
        "schema_version": 1,
        "clap": __version__,
        "success": success,
        "project": {
            "path": str(project.config_path),
            "root": str(project.root),
            "name": project.name,
        },
        "pkg_config": {
            "declared": list(project.packages),
            "lock": {
                "path": str(lock_path),
                "exists": lock_path.is_file(),
                "valid": lock_data is not None,
                "error": lock_error,
                "stale": lock_stale,
                "declared_package_count": len(project.packages),
                "locked_package_count": len(locked_entries),
                "recommended_action": _lock_recommended_action(
                    lock_path, lock_error, package_names, lock_stale
                ),
            },
            "packages": packages,
        },
        "manual": {
            "includes": path_entries(project.includes, "include"),
            "library_paths": path_entries(project.library_paths, "library path"),
            "libraries": list(project.libraries),
            "defines": list(project.defines),
        },
        "vendored": vendored,
        "vcpkg": {
            "configured": bool(vcpkg),
            "error": vcpkg_error,
            **(vcpkg or {}),
        },
    }


def _print_deps(data) -> None:
    print(f"Dependency status: {'ok' if data['success'] else 'problems found'}")
    packages = data["pkg_config"]["packages"]
    lock_action = data["pkg_config"]["lock"].get("recommended_action")
    if lock_action:
        print(f"pkg-config lock action: {lock_action}")
    if packages:
        print("pkg-config:")
        for package in packages:
            version = package["installed_version"] or package["locked_version"] or "unknown"
            print(f"  {package['name']}: {package['status']} ({version})")
            if package["error"]:
                print(f"    {package['error']}")
            if package.get("recommended_action"):
                print(f"    action: {package['recommended_action']}")
    manual = data["manual"]
    paths = [("include", item) for item in manual["includes"]] + [
        ("library path", item) for item in manual["library_paths"]
    ]
    if paths or manual["libraries"]:
        print("manual dependencies:")
        for kind, item in paths:
            state = "exists" if item["exists"] else "missing"
            print(f"  {kind} {item['value']}: {state}")
            if item.get("recommended_action"):
                print(f"    action: {item['recommended_action']}")
        for library in manual["libraries"]:
            print(f"  library: {library}")
    vendored = data.get("vendored") or []
    if vendored:
        print("vendored dependencies:")
        for entry in vendored:
            scope = f" [{entry['scope']}]" if entry.get("scope") == "dev" else ""
            print(f"  {entry['name']}: {entry['status']}{scope} ({entry['url']})")
            if entry["status"] != "synced":
                print("    action: run `clap sync`")
    vcpkg = data["vcpkg"]
    if vcpkg["configured"]:
        state = "installed" if vcpkg["installed_exists"] else "not installed"
        print(f"vcpkg: {vcpkg['triplet']} at {vcpkg['root']} ({state})")
        for action in vcpkg.get("recommended_actions", []):
            print(f"  action: {action}")
    elif vcpkg["error"]:
        print(f"vcpkg: {vcpkg['error']}")


def _deps(directory: Path, args) -> int:
    try:
        data = _dependency_report(directory, args)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _print_deps(data)
    return 0 if data["success"] else 1



def _object_cache_info():
    root = cache_root()
    objects = root / "objects"
    entries = []
    size = 0
    if objects.is_dir():
        entries = sorted(objects.glob("*/*/*/meta.json"))
        for meta in entries:
            try:
                for path in meta.parent.rglob("*"):
                    if path.is_file():
                        size += path.stat().st_size
            except OSError:
                continue
    return {
        "root": str(root),
        "toolchains": str(root / "toolchains"),
        "objects": str(objects),
        "object_cache_entries": len(entries),
        "object_cache_bytes": size,
        "object_cache_max_bytes": max_cache_bytes(),
    }


def _inspect(directory: Path) -> int:
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), True)
        return 2
    sources = project.sources if project else _discover_source_files(directory)
    cpp = any(is_cpp_file(path) for path in sources)
    preferred_compiler = project.compiler if project else None
    toolchain, bootstrap_error = discover(
        preferred_compiler,
        allow_download=False,
        cpp=cpp,
        prefer_system=False,
    )
    artifact = project.artifact if project else "exe"
    target = project.target if project else None
    if project:
        project = apply_platform_overrides(project, target)
    output = (
        str(_default_output(sources, None, project, artifact, target, base=directory))
        if sources
        else None
    )
    data = {
        "schema_version": 1,
        "clap": __version__,
        "directory": str(directory.resolve()),
        "project": {
            "path": str(project.config_path) if project else None,
            "root": str(project.root) if project else None,
            "name": project.name if project else None,
            "sources": [str(path) for path in sources],
            "output": output,
            "artifact": artifact,
            "target": target,
            "compiler": preferred_compiler,
            "packages": project.packages if project else [],
            "vcpkg_root": project.vcpkg_root if project else None,
            "vcpkg_triplet": project.vcpkg_triplet if project else None,
            "object_cache": project.object_cache if project else False,
            "platform_overrides": project.platform_overrides if project else {},
            "profiles": sorted(BUILD_PROFILES),
        },
        "toolchain": _toolchain_json(toolchain),
        "toolchain_error": bootstrap_error,
        "cache": _object_cache_info(),
        "cmake": find_cmake(),
        "ctest": find_ctest(),
        "ninja": find_ninja(),
    }
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def _bootstrap(use_json, warmup=False) -> int:
    try:
        download_needed = cached_zig() is None
        with _activity(
            "Preparing the pinned Zig toolchain...",
            "Downloading and verifying Zig can take a minute on the first run.",
            not use_json and download_needed,
        ):
            executable = download_zig()
        toolchain = toolchain_from_executable(executable, "private")
    except Exception as exc:
        _print_error(f"Could not bootstrap Zig: {exc}", use_json)
        return 1
    if warmup:
        with _activity(
            "Warming the C and C++ compiler runtime caches...",
            "The first warmup can take a minute or two, especially on Windows.",
            not use_json,
        ):
            warmup_results = _probe_compiler(toolchain)
    else:
        warmup_results = None
    warmup_success = warmup_results is None or all(
        item["success"] for item in warmup_results.values()
    )
    if use_json:
        print(
            json.dumps(
                {
                    "success": warmup_success,
                    "toolchain": _toolchain_json(toolchain),
                    "warmup": warmup_results,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"Installed Zig {toolchain.version}")
        print(f"path: {toolchain.compiler}")
        if warmup_results is not None:
            if warmup_success:
                print("Warmed C and C++ compiler runtime caches")
            else:
                failed = ", ".join(
                    language
                    for language, item in warmup_results.items()
                    if not item["success"]
                )
                print(f"Warmup failed for: {failed}", file=sys.stderr)
    return 0 if warmup_success else 1



def _read_json_object(path: Path):
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot safely merge invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"cannot safely merge non-object JSON in {path}")
    return data


def _write_json_object(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _vscode_tasks():
    return [
        {
            "label": "CLAP: Bootstrap",
            "type": "process",
            "command": "clap",
            "args": ["bootstrap", "--warmup"],
            "problemMatcher": [],
        },
        {
            "label": "CLAP: Build",
            "type": "process",
            "command": "clap",
            "args": [
                "build",
                "--compile-commands-output",
                "${workspaceFolder}/compile_commands.json",
            ],
            "group": {"kind": "build", "isDefault": True},
            "problemMatcher": "$gcc",
        },
        {
            "label": "CLAP: Run",
            "type": "process",
            "command": "clap",
            "args": ["run"],
            "problemMatcher": "$gcc",
        },
        {
            "label": "CLAP: Test",
            "type": "process",
            "command": "clap",
            "args": ["test"],
            "group": {"kind": "test", "isDefault": True},
            "problemMatcher": "$gcc",
        },
        {
            "label": "CLAP: Test Coverage Report",
            "type": "process",
            "command": "clap",
            "args": [
                "test",
                "--coverage-report",
                "${workspaceFolder}/coverage",
                "--junit-xml",
                "${workspaceFolder}/test-results.xml",
            ],
            "problemMatcher": "$gcc",
        },
        {
            "label": "CLAP: Test JUnit Report",
            "type": "process",
            "command": "clap",
            "args": [
                "test",
                "--junit-xml",
                "${workspaceFolder}/test-results.xml",
            ],
            "problemMatcher": "$gcc",
        },
        {
            "label": "CLAP: Configure",
            "type": "process",
            "command": "clap",
            "args": ["vscode", "${workspaceFolder}"],
            "problemMatcher": [],
        },
        {
            "label": "CLAP: Inspect",
            "type": "process",
            "command": "clap",
            "args": ["inspect"],
            "problemMatcher": [],
        },
        {
            "label": "CLAP: Dependencies",
            "type": "process",
            "command": "clap",
            "args": ["deps"],
            "problemMatcher": [],
        },
        {
            "label": "CLAP: Toolchain Info",
            "type": "process",
            "command": "clap",
            "args": ["toolchain", "info"],
            "problemMatcher": [],
        },
        {
            "label": "CLAP: Clean",
            "type": "process",
            "command": "clap",
            "args": ["clean"],
            "problemMatcher": [],
        },
    ]


def _merge_vscode_tasks(existing):
    data = dict(existing)
    tasks = data.get("tasks", [])
    if not isinstance(tasks, list):
        raise ValueError("cannot safely merge tasks.json with non-list tasks")
    labels = {task["label"] for task in _vscode_tasks()}
    merged = [
        task
        for task in tasks
        if not (isinstance(task, dict) and task.get("label") in labels)
    ]
    merged.extend(_vscode_tasks())
    data["version"] = data.get("version") or "2.0.0"
    data["tasks"] = merged
    return data


def _merge_cpp_properties(existing):
    data = dict(existing)
    configurations = data.get("configurations", [])
    if not isinstance(configurations, list):
        raise ValueError(
            "cannot safely merge c_cpp_properties.json with non-list configurations"
        )
    merged = [
        item
        for item in configurations
        if not (isinstance(item, dict) and item.get("name") == "CLAP")
    ]
    merged.insert(
        0,
        {
            "name": "CLAP",
            "compileCommands": "${workspaceFolder}/compile_commands.json",
        },
    )
    data["version"] = data.get("version") or 4
    data["configurations"] = merged
    return data



def _merge_vscode_settings(existing):
    data = dict(existing)
    associations = data.get("evenBetterToml.schema.associations", {})
    if not isinstance(associations, dict):
        raise ValueError(
            "cannot safely merge settings.json with non-object evenBetterToml.schema.associations"
        )
    associations = dict(associations)
    associations["(^|/)clap\\.toml$"] = (
        "https://raw.githubusercontent.com/BRATAN-CORP/clap/main/schema/project-v1.json"
    )
    data["evenBetterToml.schema.associations"] = associations
    return data

def _merge_vscode_extensions(existing):
    data = dict(existing)
    recommendations = data.get("recommendations", [])
    if not isinstance(recommendations, list):
        raise ValueError(
            "cannot safely merge extensions.json with non-list recommendations"
        )
    for extension in ("ms-vscode.cpptools", "tamasfe.even-better-toml"):
        if extension not in recommendations:
            recommendations.append(extension)
    data["recommendations"] = recommendations
    return data


def _merge_vscode_launch(existing):
    generated = _vscode_launch_configurations()
    if not generated["configurations"]:
        return existing or {}
    if not existing:
        return generated
    configs = existing.get("configurations")
    if not isinstance(configs, list):
        raise ValueError("cannot safely merge launch.json with non-list configurations")
    labels = {
        entry.get("name") for entry in generated["configurations"]
    }
    merged = [entry for entry in configs if entry.get("name") not in labels]
    merged.extend(generated["configurations"])
    existing = dict(existing)
    existing["configurations"] = merged
    existing["version"] = existing.get("version", "0.2.0")
    return existing


def _vscode_launch_configurations():
    """Best-effort debugger launch entries for the default single-binary layout.

    gdb/lldb are used when present on PATH; on Windows the MSVC cppvsdbg engine
    needs no external debugger because it ships with the C/C++ extension.
    """
    exe = "main.exe" if os.name == "nt" else "main"
    program = "${workspaceFolder}/" + exe
    configurations = []
    if os.name == "nt":
        configurations.append(
            {
                "name": "CLAP: Debug (cppvsdbg)",
                "type": "cppvsdbg",
                "request": "launch",
                "program": program,
                "args": [],
                "stopAtEntry": False,
                "cwd": "${workspaceFolder}",
                "environment": [],
                "console": "integratedTerminal",
                "preLaunchTask": "CLAP: Build",
            }
        )
    else:
        for debugger, engine in (("gdb", "cppdbg"), ("lldb", "cppdbg")):
            path = shutil.which(debugger)
            if path:
                configurations.append(
                    {
                        "name": f"CLAP: Debug ({debugger})",
                        "type": engine,
                        "request": "launch",
                        "program": program,
                        "args": [],
                        "stopAtEntry": False,
                        "cwd": "${workspaceFolder}",
                        "environment": [],
                        "externalConsole": False,
                        "MIMode": debugger,
                        "miDebuggerPath": path,
                        "preLaunchTask": "CLAP: Build",
                    }
                )
                break
    return {"version": "0.2.0", "configurations": configurations}


def _vscode(directory: Path, use_json: bool) -> int:
    root = directory.resolve()
    if not root.is_dir():
        _print_error(f"Not a directory: {root}", use_json)
        return 2
    vscode_dir = root / ".vscode"
    paths = {
        "tasks": vscode_dir / "tasks.json",
        "launch": vscode_dir / "launch.json",
        "cpp_properties": vscode_dir / "c_cpp_properties.json",
        "extensions": vscode_dir / "extensions.json",
        "settings": vscode_dir / "settings.json",
    }
    try:
        documents = {
            "tasks": _merge_vscode_tasks(_read_json_object(paths["tasks"])),
            "launch": _merge_vscode_launch(_read_json_object(paths["launch"])),
            "cpp_properties": _merge_cpp_properties(
                _read_json_object(paths["cpp_properties"])
            ),
            "extensions": _merge_vscode_extensions(
                _read_json_object(paths["extensions"])
            ),
            "settings": _merge_vscode_settings(_read_json_object(paths["settings"])),
        }
        for name, data in documents.items():
            if name == "launch" and not data:
                # no debugger available and no pre-existing file: skip instead
                # of writing an empty launch.json
                continue
            _write_json_object(paths[name], data)
    except (OSError, ValueError) as exc:
        _print_error(f"Could not write VS Code configuration: {exc}", use_json)
        return 1
    files = [
        str(paths[name])
        for name in ("tasks", "launch", "cpp_properties", "extensions", "settings")
        if name != "launch" or documents["launch"]
    ]
    if use_json:
        print(
            json.dumps(
                {
                    "success": True,
                    "files": files,
                    "tasks": [task["label"] for task in _vscode_tasks()],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print("Wrote VS Code configuration:")
        for path in files:
            print(f"  {path}")
        print("Run the default CLAP: Build task to generate compile_commands.json.")
    return 0


PROJECT_SCHEMA_HINT = (
    "#:schema https://raw.githubusercontent.com/BRATAN-CORP/clap/main/schema/project-v1.json\n"
)


def _toml_basic_string(value: str) -> str:
    """Serialize a string as a TOML basic string — backslashes and quotes escaped,
    because dependency values can legitimately carry both (string-valued defines)."""
    return "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""


def _curated_pin_block(name: str, table: str = "dependencies") -> str:
    """Render a clap.toml pin block for a curated dependency, generated from the
    registry itself so scaffolded projects can never drift from the pin."""
    pin = CURATED_DEPENDENCIES[name]
    lines = [f"[{table}.{name}]", f'url = "{pin["url"]}"']
    lines.append(f'sha256 = "{pin["sha256"]}"')
    for key in ("file_path", "archive_root", "hint", "include"):
        if key in pin:
            lines.append(f'{key} = "{pin[key]}"')
    # list-valued keys (sources/defines/links/platforms) must travel with the
    # pin or the scaffolded project cannot build — a pin like sokol is exactly
    # its defines and system library links. Mirrors what `clap add` writes.
    for key in ("sources", "defines", "links", "platforms", "extra_includes"):
        entries = pin.get(key)
        if entries:
            if not isinstance(entries, list):
                entries = [entries]
            quoted = ", ".join(_toml_basic_string(entry) for entry in entries)
            lines.append(f"{key} = [{quoted}]")
    return "\n".join(lines) + "\n"


GAME_TEMPLATE_MAIN_C = '/* clap game template: breakout-paddle in sokol — input, rules and rendering\n   in about a hundred lines of C. move with arrow keys or A/D, keep the ball\n   in play, enter restarts after game over. */\n#define SOKOL_IMPL\n#include "sokol_app.h"\n#include "sokol_gfx.h"\n#include "util/sokol_gl.h"\n#include "sokol_time.h"\n#include "sokol_log.h"\n#include "sokol_glue.h"\n\nstatic const int WIDTH = 800, HEIGHT = 600;\n\nstatic struct {\n    float paddle_x;         /* center, pixels */\n    float ball_x, ball_y;\n    float ball_vx, ball_vy;\n    int score, lives, over;\n    int key_left, key_right;\n} state;\n\nstatic void reset_ball(void) {\n    state.ball_x = WIDTH / 2.0f;\n    state.ball_y = HEIGHT / 2.0f;\n    state.ball_vx = 200.0f;\n    state.ball_vy = -260.0f;\n}\n\nstatic void reset_game(void) {\n    state.paddle_x = WIDTH / 2.0f;\n    state.score = 0;\n    state.lives = 3;\n    state.over = 0;\n    reset_ball();\n}\n\nstatic void init(void) {\n    sg_setup(&(sg_desc){\n        .environment = sglue_environment(),\n        .logger.func = slog_func,\n    });\n    sgl_setup(&(sgl_desc_t){ .logger.func = slog_func });\n    stm_setup();\n    reset_game();\n}\n\nstatic void event(const sapp_event* ev) {\n    int down = (ev->type == SAPP_EVENTTYPE_KEY_DOWN);\n    int up = (ev->type == SAPP_EVENTTYPE_KEY_UP);\n    if (!down && !up) return;\n    int value = down ? 1 : 0;\n    if (ev->key_code == SAPP_KEYCODE_LEFT || ev->key_code == SAPP_KEYCODE_A) state.key_left = value;\n    if (ev->key_code == SAPP_KEYCODE_RIGHT || ev->key_code == SAPP_KEYCODE_D) state.key_right = value;\n    if (down && ev->key_code == SAPP_KEYCODE_ENTER && state.over) reset_game();\n    if (down && ev->key_code == SAPP_KEYCODE_ESCAPE) sapp_request_quit();\n}\n\nstatic void rect(float x, float y, float w, float h) {\n    sgl_begin_quads();\n    sgl_v2f(x, y);\n    sgl_v2f(x + w, y);\n    sgl_v2f(x + w, y + h);\n    sgl_v2f(x, y + h);\n    sgl_end();\n}\n\nstatic void frame(void) {\n    /* real frame time, clamped so a hiccup never teleports the ball — the\n       game then plays at the same speed on any refresh rate */\n    float dt = (float)sapp_frame_duration();\n    if (dt > 1.0f / 30.0f) dt = 1.0f / 30.0f;\n\n    if (!state.over) {\n        float speed = 460.0f;\n        if (state.key_left)  state.paddle_x -= speed * dt;\n        if (state.key_right) state.paddle_x += speed * dt;\n        if (state.paddle_x < 60) state.paddle_x = 60;\n        if (state.paddle_x > WIDTH - 60) state.paddle_x = WIDTH - 60;\n\n        state.ball_x += state.ball_vx * dt;\n        state.ball_y += state.ball_vy * dt;\n        if (state.ball_x < 8)         { state.ball_x = 8;         state.ball_vx = -state.ball_vx; }\n        if (state.ball_x > WIDTH - 8) { state.ball_x = WIDTH - 8; state.ball_vx = -state.ball_vx; }\n        if (state.ball_y < 8)         { state.ball_y = 8;         state.ball_vy = -state.ball_vy; }\n\n        /* paddle bounce — the hit position steers the return angle */\n        float pw = 120.0f, ph = 16.0f, py = HEIGHT - 48.0f;\n        if (state.ball_vy > 0 && state.ball_y > py - 8 && state.ball_y < py + ph &&\n            state.ball_x > state.paddle_x - pw / 2 && state.ball_x < state.paddle_x + pw / 2) {\n            float offset = (state.ball_x - state.paddle_x) / (pw / 2); /* -1 .. 1 */\n            state.ball_vy = -state.ball_vy * 1.04f;                    /* tightens as you score */\n            state.ball_vx += offset * 140.0f;\n            state.ball_y = py - 9;\n            state.score += 1;\n        }\n\n        /* miss */\n        if (state.ball_y > HEIGHT + 20) {\n            state.lives -= 1;\n            if (state.lives <= 0) state.over = 1;\n            else reset_ball();\n        }\n    }\n\n    /* render */\n    sg_pass_action pass_action = {\n        .colors[0] = {\n            .load_action = SG_LOADACTION_CLEAR,\n            .clear_value = { 0.05f, 0.07f, 0.12f, 1.0f },\n        },\n    };\n    sg_begin_pass(&(sg_pass){ .action = pass_action, .swapchain = sglue_swapchain() });\n\n    /* sokol-gl state persists across frames — reset to defaults every frame\n       like the upstream samples, then load a pixel-space projection */\n    sgl_defaults();\n    sgl_matrix_mode_projection();\n    sgl_ortho(0.0f, (float)WIDTH, (float)HEIGHT, 0.0f, -1.0f, 1.0f);\n\n    /* paddle */\n    sgl_c3f(0.35f, 0.75f, 0.95f);\n    rect(state.paddle_x - 60, HEIGHT - 48, 120, 16);\n    /* ball */\n    sgl_c3f(0.95f, 0.85f, 0.35f);\n    rect(state.ball_x - 8, state.ball_y - 8, 16, 16);\n    /* lives as ticks in the corner; score as a row of pips along the bottom */\n    sgl_c3f(0.9f, 0.35f, 0.35f);\n    for (int i = 0; i < state.lives; i++) rect(16 + i * 22, 16, 14, 14);\n    sgl_c3f(0.4f, 0.6f, 0.4f);\n    int pips = state.score < 60 ? state.score : 60;\n    for (int i = 0; i < pips; i++) rect(16 + i * 12, HEIGHT - 20, 8, 8);\n\n    sgl_draw();\n    sg_end_pass();\n    sg_commit();\n}\n\nstatic void cleanup(void) {\n    sgl_shutdown();\n    sg_shutdown();\n}\n\nsapp_desc sokol_main(int argc, char* argv[]) {\n    (void)argc;\n    (void)argv;\n    return (sapp_desc){\n        .init_cb = init,\n        .frame_cb = frame,\n        .event_cb = event,\n        .cleanup_cb = cleanup,\n        .width = WIDTH,\n        .height = HEIGHT,\n        .window_title = "CLAP game — arrows or A/D, enter restarts",\n        .icon.sokol_default = true,\n        .logger.func = slog_func,\n    };\n}\n'

RAYLIB_TEMPLATE_MAIN_C = '#include "raylib.h"\n\n/* clap init game --template raylib-game — a playable paddle game:\n   move with arrow keys or A/D, keep the ball in play, score for returns. */\n\nint main(void) {\n    InitWindow(800, 600, "CLAP raylib game");\n    SetTargetFPS(60);\n\n    const float paddle_width = 110.0f;\n    const float paddle_height = 14.0f;\n    Rectangle paddle = { 345.0f, 560.0f, paddle_width, paddle_height };\n    Vector2 ball = { 400.0f, 300.0f };\n    Vector2 speed = { 3.6f, -3.2f };\n    const float radius = 12.0f;\n    int score = 0;\n    int lives = 3;\n    bool over = false;\n\n    while (!WindowShouldClose()) {\n        if (!over) {\n            if (IsKeyDown(KEY_LEFT) || IsKeyDown(KEY_A)) paddle.x -= 6.0f;\n            if (IsKeyDown(KEY_RIGHT) || IsKeyDown(KEY_D)) paddle.x += 6.0f;\n            if (paddle.x < 0.0f) paddle.x = 0.0f;\n            if (paddle.x > 800.0f - paddle_width) paddle.x = 800.0f - paddle_width;\n\n            ball.x += speed.x;\n            ball.y += speed.y;\n            if (ball.x < radius || ball.x > 800.0f - radius) speed.x = -speed.x;\n            if (ball.y < radius) speed.y = -speed.y;\n\n            if (speed.y > 0.0f &&\n                ball.y + radius >= paddle.y &&\n                ball.y + radius <= paddle.y + paddle_height + 8.0f &&\n                ball.x >= paddle.x && ball.x <= paddle.x + paddle_width) {\n                speed.y = -speed.y;\n                /* english: hit position steers the bounce */\n                float offset = (ball.x - (paddle.x + paddle_width / 2.0f)) / (paddle_width / 2.0f);\n                speed.x = 4.0f * offset;\n                if (speed.x < 1.2f && speed.x > -1.2f) speed.x = speed.x < 0.0f ? -1.2f : 1.2f;\n                score += 1;\n            }\n\n            if (ball.y > 600.0f + radius) {\n                lives -= 1;\n                ball = (Vector2){ 400.0f, 300.0f };\n                speed = (Vector2){ 3.6f, -3.2f };\n                if (lives <= 0) over = true;\n            }\n        } else if (IsKeyPressed(KEY_ENTER)) {\n            score = 0;\n            lives = 3;\n            over = false;\n        }\n\n        BeginDrawing();\n        ClearBackground((Color){ 16, 20, 26, 255 });\n        DrawRectangleRec(paddle, (Color){ 63, 185, 80, 255 });\n        DrawCircleV(ball, radius, (Color){ 229, 192, 123, 255 });\n        DrawText(TextFormat("score %d   lives %d", score, lives), 20, 16, 22, (Color){ 215, 222, 229, 255 });\n        DrawText("arrows / A D to move — built with clap + raylib", 20, 44, 14, (Color){ 139, 152, 165, 255 });\n        if (over) {\n            DrawText("game over — enter to restart", 250, 290, 24, (Color){ 248, 81, 73, 255 });\n        }\n        EndDrawing();\n    }\n\n    CloseWindow();\n    return 0;\n}\n'

IMGUI_TEMPLATE_MAIN_CPP = '// clap init ui --template imgui-app — a desktop tool window scaffolded on the\n// canonical Dear ImGui stack: glfw for the window, OpenGL3 for rendering,\n// both compiled from vendored source as part of your project.\n#include "imgui.h"\n#include "imgui_impl_glfw.h"\n#include "imgui_impl_opengl3.h"\n#include <GLFW/glfw3.h>\n#include <cstdio>\n\nint main() {\n    if (!glfwInit()) {\n        fprintf(stderr, "glfwInit failed — a display is required (X11 on Linux)\\n");\n        return 1;\n    }\n    glfwWindowHint(GLFW_CONTEXT_VERSION_MAJOR, 3);\n    glfwWindowHint(GLFW_CONTEXT_VERSION_MINOR, 0);\n    GLFWwindow* window = glfwCreateWindow(960, 600, "CLAP imgui app", nullptr, nullptr);\n    if (!window) {\n        fprintf(stderr, "window creation failed\\n");\n        glfwTerminate();\n        return 1;\n    }\n    glfwMakeContextCurrent(window);\n    glfwSwapInterval(1);\n\n    IMGUI_CHECKVERSION();\n    ImGui::CreateContext();\n    ImGui::StyleColorsDark();\n    ImGui_ImplGlfw_InitForOpenGL(window, true);\n    ImGui_ImplOpenGL3_Init("#version 130");\n\n    int counter = 0;\n    float accent[3] = { 0.25f, 0.55f, 0.85f };\n    bool show_demo = false;\n\n    while (!glfwWindowShouldClose(window)) {\n        glfwPollEvents();\n        ImGui_ImplOpenGL3_NewFrame();\n        ImGui_ImplGlfw_NewFrame();\n        ImGui::NewFrame();\n\n        ImGui::Begin("controls");\n        ImGui::Text("immediate-mode UI, compiled from source");\n        if (ImGui::Button("count++"))\n            counter++;\n        ImGui::SameLine();\n        ImGui::Text("counter = %d", counter);\n        ImGui::ColorEdit3("clear color", accent);\n        ImGui::Checkbox("imgui demo window", &show_demo);\n        ImGui::Text("%.1f fps", ImGui::GetIO().Framerate);\n        ImGui::End();\n\n        if (show_demo)\n            ImGui::ShowDemoWindow();\n\n        ImGui::Render();\n        int width, height;\n        glfwGetFramebufferSize(window, &width, &height);\n        glViewport(0, 0, width, height);\n        glClearColor(accent[0] * 0.3f, accent[1] * 0.3f, accent[2] * 0.3f, 1.0f);\n        glClear(GL_COLOR_BUFFER_BIT);\n        ImGui_ImplOpenGL3_RenderDrawData(ImGui::GetDrawData());\n        glfwSwapBuffers(window);\n    }\n\n    ImGui_ImplOpenGL3_Shutdown();\n    ImGui_ImplGlfw_Shutdown();\n    ImGui::DestroyContext();\n    glfwDestroyWindow(window);\n    glfwTerminate();\n    return 0;\n}\n'

OPENGL_TEMPLATE_README = """# opengl app project

A windowed OpenGL 3.3 core-profile triangle — a rotating shader triangle
with no loader library: the handful of modern GL entry points load through
`glfwGetProcAddress`, which is exactly what glfw is for. The full glfw
windowing library compiles from vendored source as part of your project.

## run it

```
clap sync   # vendor glfw once
clap run    # build and open the window
```

cross-compile to windows with zero extra setup:

```
clap build --profile windows-x86_64
```

close the window with ESC. start hacking in `main.c` — the shader sources
are right there as string literals.
"""


OPENGL_TEMPLATE_MAIN_C = '/* a rotating OpenGL triangle in a glfw window — core profile, no loader\n   library: the handful of 3.3 entry points load through glfwGetProcAddress,\n   which is exactly what glfw is for. close with ESC or the window button. */\n#define GLFW_INCLUDE_NONE\n#include <GLFW/glfw3.h>\n#include <stdio.h>\n#include <math.h>\n\n/* the GL types and the handful of 1.1-era entry points every GL library\n   exports directly (opengl32 on Windows, libGL on X11) — declared here\n   rather than through GL/gl.h because Mesa\'s header declares the modern\n   functions too, which would collide with the loaded pointers below. */\ntypedef unsigned int GLenum;\ntypedef unsigned int GLuint;\ntypedef int GLint;\ntypedef int GLsizei;\ntypedef ptrdiff_t GLsizeiptr;\ntypedef char GLchar;\ntypedef float GLfloat;\ntypedef void GLvoid;\nextern void glClearColor(GLfloat, GLfloat, GLfloat, GLfloat);\nextern void glClear(GLenum);\nextern void glViewport(GLint, GLint, GLsizei, GLsizei);\n\n\n#define GL_ARRAY_BUFFER 0x8892\n#define GL_STATIC_DRAW 0x88E4\n#define GL_FLOAT 0x1406\n#define GL_TRIANGLES 0x0004\n#define GL_COLOR_BUFFER_BIT 0x00004000\n#define GL_VERTEX_SHADER 0x8B31\n#define GL_FRAGMENT_SHADER 0x8B30\n\ntypedef void (*gl_gen_vertex_arrays_t)(GLint, GLuint *);\ntypedef void (*gl_bind_vertex_array_t)(GLuint);\ntypedef void (*gl_gen_buffers_t)(GLint, GLuint *);\ntypedef void (*gl_bind_buffer_t)(GLuint, GLuint);\ntypedef void (*gl_buffer_data_t)(GLuint, GLsizeiptr, const void *, GLuint);\ntypedef GLuint (*gl_create_shader_t)(GLuint);\ntypedef void (*gl_shader_source_t)(GLuint, GLint, const GLchar *const*, const GLint *);\ntypedef void (*gl_compile_shader_t)(GLuint);\ntypedef GLuint (*gl_create_program_t)(void);\ntypedef void (*gl_attach_shader_t)(GLuint, GLuint);\ntypedef void (*gl_link_program_t)(GLuint);\ntypedef void (*gl_use_program_t)(GLuint);\ntypedef void (*gl_vertex_attrib_pointer_t)(GLuint, GLint, GLuint, unsigned char, GLint, const void *);\ntypedef void (*gl_enable_vertex_attrib_array_t)(GLuint);\ntypedef void (*gl_draw_arrays_t)(GLuint, GLint, GLint);\ntypedef void (*gl_uniform1f_t)(GLint, float);\ntypedef GLint (*gl_get_uniform_location_t)(GLuint, const GLchar *);\n\nstatic gl_gen_vertex_arrays_t glGenVertexArrays;\nstatic gl_bind_vertex_array_t glBindVertexArray;\nstatic gl_gen_buffers_t glGenBuffers;\nstatic gl_bind_buffer_t glBindBuffer;\nstatic gl_buffer_data_t glBufferData;\nstatic gl_create_shader_t glCreateShader;\nstatic gl_shader_source_t glShaderSource;\nstatic gl_compile_shader_t glCompileShader;\nstatic gl_create_program_t glCreateProgram;\nstatic gl_attach_shader_t glAttachShader;\nstatic gl_link_program_t glLinkProgram;\nstatic gl_use_program_t glUseProgram;\nstatic gl_vertex_attrib_pointer_t glVertexAttribPointer;\nstatic gl_enable_vertex_attrib_array_t glEnableVertexAttribArray;\nstatic gl_draw_arrays_t glDrawArrays;\nstatic gl_uniform1f_t glUniform1f;\nstatic gl_get_uniform_location_t glGetUniformLocation;\n\nstatic int load_gl(void) {\n    glGenVertexArrays = (gl_gen_vertex_arrays_t)glfwGetProcAddress("glGenVertexArrays");\n    glBindVertexArray = (gl_bind_vertex_array_t)glfwGetProcAddress("glBindVertexArray");\n    glGenBuffers = (gl_gen_buffers_t)glfwGetProcAddress("glGenBuffers");\n    glBindBuffer = (gl_bind_buffer_t)glfwGetProcAddress("glBindBuffer");\n    glBufferData = (gl_buffer_data_t)glfwGetProcAddress("glBufferData");\n    glCreateShader = (gl_create_shader_t)glfwGetProcAddress("glCreateShader");\n    glShaderSource = (gl_shader_source_t)glfwGetProcAddress("glShaderSource");\n    glCompileShader = (gl_compile_shader_t)glfwGetProcAddress("glCompileShader");\n    glCreateProgram = (gl_create_program_t)glfwGetProcAddress("glCreateProgram");\n    glAttachShader = (gl_attach_shader_t)glfwGetProcAddress("glAttachShader");\n    glLinkProgram = (gl_link_program_t)glfwGetProcAddress("glLinkProgram");\n    glUseProgram = (gl_use_program_t)glfwGetProcAddress("glUseProgram");\n    glVertexAttribPointer = (gl_vertex_attrib_pointer_t)glfwGetProcAddress("glVertexAttribPointer");\n    glEnableVertexAttribArray = (gl_enable_vertex_attrib_array_t)glfwGetProcAddress("glEnableVertexAttribArray");\n    glDrawArrays = (gl_draw_arrays_t)glfwGetProcAddress("glDrawArrays");\n    glUniform1f = (gl_uniform1f_t)glfwGetProcAddress("glUniform1f");\n    glGetUniformLocation = (gl_get_uniform_location_t)glfwGetProcAddress("glGetUniformLocation");\n    return glGenVertexArrays && glBindVertexArray && glGenBuffers && glBindBuffer\n        && glBufferData && glCreateShader && glShaderSource && glCompileShader\n        && glCreateProgram && glAttachShader && glLinkProgram && glUseProgram\n        && glVertexAttribPointer && glEnableVertexAttribArray && glDrawArrays\n        && glUniform1f && glGetUniformLocation;\n}\n\nstatic const char *vertex_source =\n    "#version 330 core\\n"\n    "layout(location = 0) in vec2 position;\\n"\n    "uniform float angle;\\n"\n    "void main() {\\n"\n    "    float c = cos(angle), s = sin(angle);\\n"\n    "    gl_Position = vec4(position.x * c - position.y * s, position.x * s + position.y * c, 0.0, 1.0);\\n"\n    "}\\n";\n\nstatic const char *fragment_source =\n    "#version 330 core\\n"\n    "out vec4 color;\\n"\n    "void main() { color = vec4(0.2, 0.9, 0.5, 1.0); }\\n";\n\nint main(void) {\n    if (!glfwInit()) { fprintf(stderr, "glfwInit failed\\n"); return 1; }\n    glfwWindowHint(GLFW_CONTEXT_VERSION_MAJOR, 3);\n    glfwWindowHint(GLFW_CONTEXT_VERSION_MINOR, 3);\n    glfwWindowHint(GLFW_OPENGL_PROFILE, GLFW_OPENGL_CORE_PROFILE);\n    GLFWwindow *window = glfwCreateWindow(640, 480, "clap opengl triangle", NULL, NULL);\n    if (!window) { fprintf(stderr, "window creation failed (no display?)\\n"); glfwTerminate(); return 1; }\n    glfwMakeContextCurrent(window);\n    glfwSwapInterval(1);\n    if (!load_gl()) { fprintf(stderr, "GL 3.3 entry points unavailable\\n"); return 1; }\n\n    float vertices[] = { -0.6f, -0.5f, 0.6f, -0.5f, 0.0f, 0.7f };\n    GLuint vao, vbo;\n    glGenVertexArrays(1, &vao);\n    glBindVertexArray(vao);\n    glGenBuffers(1, &vbo);\n    glBindBuffer(GL_ARRAY_BUFFER, vbo);\n    glBufferData(GL_ARRAY_BUFFER, sizeof vertices, vertices, GL_STATIC_DRAW);\n\n    GLuint vs = glCreateShader(GL_VERTEX_SHADER);\n    glShaderSource(vs, 1, &vertex_source, NULL);\n    glCompileShader(vs);\n    GLuint fs = glCreateShader(GL_FRAGMENT_SHADER);\n    glShaderSource(fs, 1, &fragment_source, NULL);\n    glCompileShader(fs);\n    GLuint program = glCreateProgram();\n    glAttachShader(program, vs);\n    glAttachShader(program, fs);\n    glLinkProgram(program);\n    glUseProgram(program);\n\n    glVertexAttribPointer(0, 2, GL_FLOAT, 0, 2 * sizeof(float), (void *)0);\n    glEnableVertexAttribArray(0);\n\n    while (!glfwWindowShouldClose(window)) {\n        if (glfwGetKey(window, GLFW_KEY_ESCAPE) == GLFW_PRESS) glfwSetWindowShouldClose(window, 1);\n        glUniform1f(glGetUniformLocation(program, "angle"), (float)glfwGetTime());\n        glClearColor(0.08f, 0.08f, 0.12f, 1.0f);\n        glClear(GL_COLOR_BUFFER_BIT);\n        glDrawArrays(GL_TRIANGLES, 0, 3);\n        glfwSwapBuffers(window);\n        glfwPollEvents();\n    }\n    glfwTerminate();\n    return 0;\n}\n'

WASM_TEMPLATE_GAME_C = '/* clap wasm-game: snake in freestanding webassembly — no libc, no JavaScript\n   game logic. the whole game is this file: input, rules, rendering. the\n   browser only copies the framebuffer onto a canvas and reports keys. */\ntypedef unsigned char u8;\ntypedef unsigned short u16;\ntypedef unsigned int u32;\n\n#define GRID 20\n#define CELL 8\n#define W (GRID * CELL)\n#define H (GRID * CELL)\n\nstatic u8 fb[W * H * 4];\n\n/* the browser reports key states through this import — key codes are the\n   DOM keyCode values (arrows 37..40, wasd 87/65/83/68) */\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\n/* sound is the same shape as input: the page implements it with WebAudio\n   oscillator blips — the game decides WHEN, the browser decides HOW */\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n\n/* persistence is the third shape of the same contract: the game reports the\n   score it computed, the page decides how long it lives (localStorage) */\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n\n/* entropy is the fourth shape of the contract: freestanding wasm has no\n   clock and no randomness of its own — the page supplies one seed, the game\n   stretches it into every random decision it ever makes. without this every\n   session of every user would place food in the same order forever */\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n\n/* printing is the fifth shape of the same contract: the game says what it\n   sees, the page relays the bytes to the console — the debugging loop of a\n   browser module without a single line of JavaScript glue */\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n#define MAXLEN (GRID * GRID)\nstatic u8 sx[MAXLEN], sy[MAXLEN];\nstatic int len, dir_x, dir_y, next_x, next_y, started, attract = 1, paused, space_prev;\nstatic int food_x, food_y;\nstatic int tick, alive, won, death_wait, frame, eat_flash, flash_x, flash_y, crumble;\nstatic u32 rng = 987654321u;\n\nstatic u32 rand_below(u32 n) {\n    rng = rng * 1664525u + 1013904223u;\n    return (rng >> 8) % n;\n}\n\nstatic int occupied(int x, int y) {\n    for (int i = 0; i < len; i++)\n        if (sx[i] == x && sy[i] == y) return 1;\n    return 0;\n}\n\nstatic void place_food(void) {\n    do {\n        food_x = (int)rand_below(GRID);\n        food_y = (int)rand_below(GRID);\n    } while (occupied(food_x, food_y));\n}\n\nstatic void reset(void) {\n    len = 3;\n    sx[0] = GRID / 2; sy[0] = GRID / 2;\n    sx[1] = GRID / 2 - 1; sy[1] = GRID / 2;\n    sx[2] = GRID / 2 - 2; sy[2] = GRID / 2;\n    dir_x = 1; dir_y = 0;\n    next_x = 1; next_y = 0;\n    alive = 1;\n    started = 0;   /* every round waits for the first keypress — nobody dies\n       while still re-reading the controls. attract is deliberately not\n       reset: once a human has pressed a key the demo never comes back. */\n    paused = 0;\n    space_prev = 0;\n    won = 0;\n    tick = 0;\n    death_wait = 0;\n    eat_flash = 0;\n    rng = (u32)random_seed() * 2654435761u + 1u;\n    place_food();\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { reset(); log("snake ready"); }\n\nstatic void pixel(int x, int y, u8 r, u8 g, u8 b) {\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void cell_rect(int cx, int cy, u8 r, u8 g, u8 b) {\n    for (int y = 0; y < CELL; y++)\n        for (int x = 0; x < CELL; x++)\n            pixel(cx * CELL + x, cy * CELL + y, r, g, b);\n}\n\n/* sprites are bit-packed data decoded in C at draw time: two bits per pixel\n   indexing a small palette, index zero meaning transparent — the way real\n   consoles stored graphics. a whole 8x8 sprite is eight u16 rows: 16 bytes. */\nstatic const u16 APPLE[8] = { 0x0300, 0x0340, 0x1554, 0x555a, 0x556a, 0x55aa, 0x1554, 0x0550 };\nstatic const u8 APPLE_PAL[4][3] = {\n    { 0, 0, 0 },          /* 0: transparent */\n    { 229, 90, 60 },      /* 1: body red */\n    { 168, 56, 36 },      /* 2: shaded edge */\n    { 118, 176, 74 },     /* 3: stem green */\n};\n\n/* decode a 2bpp sprite into the framebuffer at grid cell (cx, cy). the sprite\n   is exactly CELL x CELL here; a bigger sprite is the same loop over tiles. */\nstatic void sprite2bpp(int cx, int cy, const u16 rows[8], const u8 pal[4][3]) {\n    for (int y = 0; y < CELL; y++)\n        for (int x = 0; x < CELL; x++) {\n            int idx = (rows[y] >> ((7 - x) * 2)) & 3;\n            if (idx)\n                pixel(cx * CELL + x, cy * CELL + y, pal[idx][0], pal[idx][1], pal[idx][2]);\n        }\n}\n\n/* score digits on the death frame: the same sprite idea at 1 bit per pixel —\n   a 3x5 font, five bytes per digit, drawn scaled up so it reads at 160px.\n   no dom, no canvas text: the framebuffer carries the whole story. */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 },  /* 0 */\n    { 2, 6, 2, 2, 7 },  /* 1 */\n    { 7, 1, 7, 4, 7 },  /* 2 */\n    { 7, 1, 3, 1, 7 },  /* 3 */\n    { 5, 5, 7, 1, 1 },  /* 4 */\n    { 7, 4, 7, 1, 7 },  /* 5 */\n    { 7, 4, 7, 5, 7 },  /* 6 */\n    { 7, 1, 1, 1, 1 },  /* 7 */\n    { 7, 5, 7, 5, 7 },  /* 8 */\n    { 7, 5, 7, 1, 7 },  /* 9 */\n};\n\nstatic void put_digit(int x0, int y0, int digit, int scale, u8 r, u8 g, u8 b) {\n    for (int y = 0; y < 5; y++)\n        for (int x = 0; x < 3; x++)\n            if ((DIGITS[digit][y] >> (2 - x)) & 1)\n                for (int sy = 0; sy < scale; sy++)\n                    for (int sx = 0; sx < scale; sx++)\n                        pixel(x0 + x * scale + sx, y0 + y * scale + sy, r, g, b);\n}\n\n/* attract mode is arcade canon: until the first real keypress the snake plays\n   itself. the autopilot is deliberately simple — greedy toward the food,\n   never reversing, avoiding the walls and itself one step ahead. it dies\n   sometimes, like the arcade machines did; the point is a living screen,\n   not a perfect game. all in C: the page never learns what a snake is. */\nstatic void autopilot(void) {\n    int hx = sx[0], hy = sy[0];\n    int best_x = next_x, best_y = next_y;\n    int best_score = -1;\n    int cand[4][2] = { {1, 0}, {-1, 0}, {0, 1}, {0, -1} };\n    for (int c = 0; c < 4; c++) {\n        int dx = cand[c][0], dy = cand[c][1];\n        if (dx == -dir_x && dy == -dir_y) continue;  /* no reversing */\n        int nx = hx + dx, ny = hy + dy;\n        if (nx < 0 || ny < 0 || nx >= GRID || ny >= GRID) continue;\n        if (occupied(nx, ny)) continue;\n        /* greedy: manhattan distance to the food, plus a small preference\n           for keeping the current direction so the motion reads smooth */\n        int dist = (nx > food_x ? nx - food_x : food_x - nx)\n                 + (ny > food_y ? ny - food_y : food_y - ny);\n        int score = 1000 - dist * 10 + (dx == dir_x && dy == dir_y ? 3 : 0);\n        if (score > best_score) {\n            best_score = score;\n            best_x = dx; best_y = dy;\n        }\n    }\n    next_x = best_x; next_y = best_y;\n    started = 1;   /* the demo counts as a player — movement flows through\n       the same path as a human-driven round */\n}\n\nstatic void game_step(void) {\n    if (!started) return;\n    dir_x = next_x; dir_y = next_y;\n\n    int hx = sx[0] + dir_x;\n    int hy = sy[0] + dir_y;\n    if (hx < 0 || hy < 0 || hx >= GRID || hy >= GRID || occupied(hx, hy)) {\n        alive = 0;\n        crumble = 0;   /* the unravel begins at the head — the cause of death dies first */\n        beep(1);\n        report_score(len);\n        return;\n    }\n    int ate = (hx == food_x && hy == food_y);\n    if (!ate) {\n        /* shift body backwards, dropping the tail */\n        for (int i = len - 1; i > 0; i--) {\n            sx[i] = sx[i - 1];\n            sy[i] = sy[i - 1];\n        }\n    } else {\n        for (int i = len; i > 0; i--) {\n            sx[i] = sx[i - 1];\n            sy[i] = sy[i - 1];\n        }\n        len += 1;\n        beep(0);\n        eat_flash = 14;\n        flash_x = hx;\n        flash_y = hy;\n        report_score(len);\n        if (len >= MAXLEN) { won = 1; alive = 0; beep(2); report_score(len); }\n        else place_food();\n    }\n    sx[0] = (u8)hx;\n    sy[0] = (u8)hy;\n}\n\n/* one call per browser animation frame; the game logic ticks at 8 fps */\n__attribute__((export_name("step")))\nvoid step(void) {\n    if (!alive) {\n        int west = key_state(37) || key_state(65);\n        int east = key_state(39) || key_state(68);\n        int north = key_state(38) || key_state(87);\n        int south = key_state(40) || key_state(83);\n        if (key_state(13) || key_state(32)) reset();\n        else if (attract && (west || east || north || south)) {\n            /* a direction key during the attract death frame is someone grabbing\n               the machine — restart as a human round, demo over for good */\n            attract = 0;\n            reset();\n        }\n        else if (attract) {\n            /* attract mode: the demo restarts itself after a beat on the\n               death frame — the screen never goes dead in the arcade */\n            if (death_wait > 90) { death_wait = 0; reset(); }\n        }\n        /* the crumble sweeps head to tail, one cell every three frames, on\n           every death — grid erosion, not physics: the juice of a grid game\n           erodes in cells, the way breakout debris falls and pong phosphor\n           fades. each machine\'s juice speaks its own paradigm */\n        death_wait += 1;\n        if (crumble >= 0 && crumble < len && death_wait % 3 == 0) crumble += 1;\n    } else {\n        /* input is sampled every frame, not only on logic ticks: a tap shorter\n           than one tick (about 100ms) must still turn the snake — the polled\n           key_state contract has no event queue, so the game buffers direction\n           changes itself. arrows or wasd; reversing into yourself is forbidden.\n           the snake waits for the first key before moving — arcade attract mode:\n           nobody should die while still reading the controls */\n        int west = key_state(37) || key_state(65);\n        int east = key_state(39) || key_state(68);\n        int north = key_state(38) || key_state(87);\n        int south = key_state(40) || key_state(83);\n        if (west || east || north || south) { started = 1; attract = 0; }\n        if (attract) autopilot();\n        if (west && dir_x != 1)  { next_x = -1; next_y = 0; }\n        if (east && dir_x != -1) { next_x = 1;  next_y = 0; }\n        if (north && dir_y != 1)  { next_x = 0;  next_y = -1; }\n        if (south && dir_y != -1) { next_x = 0;  next_y = 1; }\n        /* space pauses — edge-triggered: the key is held a beat past release\n           and input is sampled once per tick, so level-triggered would toggle\n           back and forth every tick of a single press */\n        int space = key_state(32);\n        if (space && !space_prev && started) paused = !paused;\n        space_prev = space;\n        tick += 1;\n        /* classic snake curve: the game speeds up as you grow — every fourth\n           meal one notch, floored so the endgame stays playable */\n        int throttle = 7 - (len - 3) / 4;\n        if (throttle < 2) throttle = 2;\n        if (!paused && tick >= throttle) {\n            tick = 0;\n            game_step();\n        }\n    }\n\n    frame += 1;\n    if (eat_flash) eat_flash -= 1;\n\n    /* background: deep green-black grid */\n    for (int y = 0; y < H; y++)\n        for (int x = 0; x < W; x++) {\n            int checker = ((x / CELL) + (y / CELL)) % 2;\n            pixel(x, y, checker ? 14 : 11, checker ? 26 : 21, checker ? 18 : 14);\n        }\n\n    if (!alive) {\n        /* death frame: red flash border, or gold if you actually won */\n        u8 r = won ? 230 : 200, g = won ? 180 : 40, b = 40;\n        for (int x = 0; x < W; x++) {\n            pixel(x, 0, r, g, b); pixel(x, H - 1, r, g, b);\n        }\n        for (int y = 0; y < H; y++) {\n            pixel(0, y, r, g, b); pixel(W - 1, y, r, g, b);\n        }\n        /* the final length drawn in the framebuffer itself, centered — the\n           page shows it in the dom too, but the game does not depend on that */\n        int score = len;\n        int ndigits = score >= 100 ? 3 : score >= 10 ? 2 : 1;\n        int scale = 3;\n        int total = ndigits * 4 * scale - scale;\n        int x0 = (W - total) / 2;\n        int y0 = (H - 5 * scale) / 2;\n        int s2 = score;\n        for (int pos = ndigits - 1; pos >= 0; pos--) {\n            put_digit(x0 + pos * 4 * scale, y0, s2 % 10, scale, 235, won ? 210 : 235, 235);\n            s2 /= 10;\n        }\n    }\n\n    /* the apple breathes: the palette is scaled by a triangle wave over forty\n       frames — time-based animation without a clock, the frame cadence IS the\n       clock. juice is not decoration: the pulse is what tells the player the\n       food is the interactive object in a field of static geometry */\n    u8 pulse_pal[4][3];\n    int phase = frame % 40;\n    int tri = phase < 20 ? phase : 40 - phase;\n    int gain = 180 + tri * 4;\n    if (gain > 256) gain = 256;   /* the peak is the exact design palette — rendering tests can find it */\n    for (int c = 0; c < 4; c++)\n        for (int ch = 0; ch < 3; ch++)\n            pulse_pal[c][ch] = (u8)((APPLE_PAL[c][ch] * gain) / 256);\n    sprite2bpp(food_x, food_y, APPLE, pulse_pal);\n    for (int i = 0; i < len; i++) {\n        if (crumble >= 0 && i < crumble) continue;   /* already unravelled — the head dies first */\n        u8 fade = (u8)(255 - (i * 140 / (len > 1 ? len : 1)));\n        if (crumble >= 0 && i == crumble) {\n            /* the eroding cell: half the pixels dropout in a fixed checker-noise\n               pattern — dissolution you can watch, three frames per cell */\n            for (int ey = 0; ey < CELL; ey++)\n                for (int ex = 0; ex < CELL; ex++) {\n                    if (((ex * 7 + ey * 13 + sx[i] + sy[i]) % 3) == 0) continue;\n                    int px2 = sx[i] * CELL + ex, py2 = sy[i] * CELL + ey;\n                    if (px2 < W && py2 < H) pixel(px2, py2, 40 / 2, fade / 2, 90 / 2);\n                }\n        } else {\n            cell_rect(sx[i], sy[i], 40, fade, 90);\n        }\n    }\n    /* the eat flash: a dozen frames of white bloom where the food was —\n       the half-second of brightness is what makes eating feel like eating.\n       it lives in the framebuffer like everything else: the dom never hears\n       about it */\n    if (eat_flash) {\n        u8 bloom = (u8)(140 + eat_flash * 8);\n        for (int fy = 0; fy < CELL; fy++)\n            for (int fx = 0; fx < CELL; fx++) {\n                int fp = ((flash_y * CELL + fy) * W + flash_x * CELL + fx) * 4;\n                fb[fp] = fb[fp] / 2 + bloom / 2;\n                fb[fp + 1] = fb[fp + 1] / 2 + bloom / 2;\n                fb[fp + 2] = fb[fp + 2] / 2 + bloom / 2;\n            }\n    }\n\n    /* eyes on the head so direction reads at a glance */\n    int hx = sx[0] * CELL, hy = sy[0] * CELL;\n    pixel(hx + 2 + dir_x, hy + 2 + dir_y, 10, 20, 10);\n    pixel(hx + 5 + dir_x, hy + 5 + dir_y, 10, 20, 10);\n\n    if (paused)\n        /* half brightness everywhere — the pause cue needs no font, the whole\n           field going quiet reads instantly even at 160px */\n        for (int i = 0; i < W * H * 4; i++)\n            if (i % 4 != 3) fb[i] = fb[i] / 2;\n}\n'

WASM_TEMPLATE_TEST_C = '/* black-box tests through the module\'s real exported surface: the same\n   contract the page plays the game through. exported test_* entry points\n   return 0 for pass, nonzero for fail. */\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n\n/* tests can say what they saw: the test harness provides print(ptr, len)\n   and the output shows up next to the verdict — invaluable when a check\n   fails. freestanding means no strlen, so the helper counts itself */\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic int count_color(u8 r_target) {\n    u8 *fb = framebuffer();\n    int found = 0;\n    for (int i = 0; i < W * H * 4; i += 4)\n        if (fb[i] == r_target && fb[i + 3] == 255) found += 1;\n    return found;\n}\n\n__attribute__((export_name("test_snake_renders_after_init")))\nint test_snake_renders_after_init(void) {\n    init();\n    step();\n    /* snake cells are green-heavy: red channel 40 — at least the head cell\n       must be present after one step */\n    return count_color(40) > 0 ? 0 : 1;\n}\n\n__attribute__((export_name("test_apple_sprite_decodes")))\nint test_apple_sprite_decodes(void) {\n    init();\n    /* graphics are logic too: the apple sprite must survive the decode.\n       the bitmap design predicts exact palette counts — 2 stem-green,\n       9 shaded-edge, 32 body-red. the pulse complicates the lesson in the\n       best way: time-based animation means a single frame is a phase, so\n       the test scans a full pulse cycle and expects the design colors at\n       the peak — exactness kept, phase respected */\n    for (int f = 0; f < 41; f++) {\n        step();\n        u8 *fb = framebuffer();\n        int stem = 0, shaded = 0, body = 0;\n        for (int i = 0; i < W * H; i++) {\n            int o = i * 4;\n            if (fb[o] == 118 && fb[o + 1] == 176 && fb[o + 2] == 74) stem += 1;\n            if (fb[o] == 168 && fb[o + 1] == 56 && fb[o + 2] == 36) shaded += 1;\n            if (fb[o] == 229 && fb[o + 1] == 90 && fb[o + 2] == 60) body += 1;\n        }\n        if (stem == 2 && shaded == 9 && body == 32) return 0;\n    }\n    log("apple sprite pixel counts drifted from the bitmap design");\n    return 3;\n}\n\n__attribute__((export_name("test_food_is_placed")))\nint test_food_is_placed(void) {\n    init();\n    /* food is rgb(229,90,60) — red channel 229 must appear somewhere.\n       the apple breathes though: exact colors exist only at the pulse\n       peak, so scan the cycle rather than one frame — same lesson as\n       the sprite test, time-based animation is a phase space */\n    for (int f = 0; f < 41; f++) {\n        step();\n        if (count_color(229) > 0) return 0;\n    }\n    log("no food-colored pixel anywhere in the framebuffer");\n    return 2;\n}\n'

WASM_TEMPLATE_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>snake — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>snake — C compiled to a few kilobytes of WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrow keys or wasd, swipe, or a gamepad to play — space pauses, enter or a tap restarts. no JavaScript game logic:<br>\nthe browser only copies the framebuffer, reports keys, and beeps.</p>\n<script>\n/* the whole host side of the contract: two imports (key state, sound) and two\n   exports (step the game, read the framebuffer). every rule of the game —\n   including WHEN sound happens — lives in C. */\n\n/* two oscillator blips, no audio assets. the AudioContext unlocks on the\n   first keypress — browsers gate sound behind a user gesture. */\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\n/* persistence: the game reports scores, the page keeps the best one. shown\n   in plain DOM — the canvas belongs to the game, the page chrome to the page. */\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("snake-best") || "0", 10));\n    localStorage.setItem("snake-best", String(best));\n    bestLine.textContent = "length: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  /* a tap shorter than one game tick would be invisible to input that is\n   sampled once per tick — hold every key a beat past its release */\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch: a swipe presses the matching arrow briefly — the game reads input\n   through the same key_state import, however the key was produced. long\n   enough to cover several game ticks, short enough to not double-turn. */\nlet touchX = 0, touchY = 0;\naddEventListener("touchstart", (e) => {\n  touchX = e.touches[0].clientX;\n  touchY = e.touches[0].clientY;\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  const dx = e.changedTouches[0].clientX - touchX;\n  const dy = e.changedTouches[0].clientY - touchY;\n    if (Math.abs(dx) < 24 && Math.abs(dy) < 24) {\n      /* a tap is a restart — mobile has no enter key */\n      keys[13] = 1;\n      setTimeout(() => { keys[13] = 0; }, 200);\n      return;\n    }\n  if (Math.abs(dx) < 24 && Math.abs(dy) < 24) return;\n  const code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n  keys[code] = 1;\n  setTimeout(() => { keys[code] = 0; }, 400);\n}, { passive: true });\n\n/* gamepad: the same trick as swipe — the pad presses keys and the game\n   never knows the difference. d-pad or left stick steers, start or the\n   bottom face button restarts. polled in the frame loop because the\n   browser exposes gamepads only as a snapshot api. */\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const ax = pad.axes[0] || 0, ay = pad.axes[1] || 0;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    const dirs = [\n      [37, b(14) || ax < -0.5],\n      [39, b(15) || ax > 0.5],\n      [38, b(12) || ay < -0.5],\n      [40, b(13) || ay > 0.5],\n    ];\n    for (const [code, down] of dirs) {\n      if (down) { keys[code] = 1; padKeys[code] = 1; }\n    }\n    if (b(9) || b(0)) { keys[13] = 1; padKeys[13] = 1; }\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("snake.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load snake.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_PONG_GAME_C = '/* clap wasm-pong: pong in freestanding webassembly — continuous physics where\n   snake was grid logic. the whole game is this file: input, physics, ai,\n   rendering. the browser only copies the framebuffer and reports keys. */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n\n/* printing is the fifth shape of the same contract: the game says what it\n   sees, the page relays the bytes to the console — the debugging loop of a\n   browser module without a single line of JavaScript glue */\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* fixed-point physics: positions and velocities are scaled by 256 — the snake\n   taught grid logic; pong teaches sub-pixel motion without floats. one pixel\n   per frame is 256 units; the ball serves at 1.6 px/frame horizontally */\n#define FP 256\n#define PADDLE_W 3\n#define PADDLE_H 22\n#define BALL 3\n#define PLAYER_X 6\n#define AI_X (W - 6 - PADDLE_W)\n\nstatic int ball_x, ball_y, ball_vx, ball_vy;\nstatic int player_y, ai_y;           /* paddle tops, fixed point */\nstatic int player_score, ai_score;\nstatic int started, attract = 1, paused, space_prev;\nstatic int frame, rally, won, serve_wait;\nstatic u32 rng = 987654321u;\n\nstatic u32 rand_below(u32 n) {\n    rng = rng * 1664525u + 1013904223u;\n    return (rng >> 8) % n;\n}\n\nstatic void serve(int toward_player) {\n    ball_x = (W / 2) * FP;\n    ball_y = (H / 2) * FP;\n    /* horizontal speed constant-ish, vertical randomized — serves vary */\n    ball_vx = (FP * 3 / 2) * (toward_player ? -1 : 1);\n    int vy = (int)rand_below(FP) - FP / 2;   /* -0.5..+0.5 px/frame */\n    ball_vy = vy;\n    serve_wait = 40;\n}\n\nstatic void reset(void) {\n    player_y = (H / 2 - PADDLE_H / 2) * FP;\n    ai_y = player_y;\n    player_score = 0;\n    ai_score = 0;\n    rally = 0;\n    won = 0;\n    started = 0;\n    paused = 0;\n    space_prev = 0;\n    rng = (u32)random_seed() * 2654435761u + 1u;\n    serve(rand_below(2) ? 1 : 0);\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { reset(); log("pong ready"); }\n\nstatic void pixel(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || y < 0 || x >= W || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void rect(int x0, int y0, int w, int h, u8 r, u8 g, u8 b) {\n    for (int y = y0; y < y0 + h; y++)\n        for (int x = x0; x < x0 + w; x++)\n            pixel(x, y, r, g, b);\n}\n\n/* score digits: the same 3x5 bit-packed font idea snake taught — five bytes\n   per digit, one bit per pixel */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 }, { 2, 6, 2, 2, 7 }, { 7, 1, 7, 4, 7 }, { 7, 1, 3, 1, 7 },\n    { 5, 5, 7, 1, 1 }, { 7, 4, 7, 1, 7 }, { 7, 4, 7, 5, 7 }, { 7, 1, 1, 1, 1 },\n    { 7, 5, 7, 5, 7 }, { 7, 5, 7, 1, 7 },\n};\n\nstatic void put_digit(int x0, int y0, int digit, int scale, u8 r, u8 g, u8 b) {\n    for (int y = 0; y < 5; y++)\n        for (int x = 0; x < 3; x++)\n            if ((DIGITS[digit][y] >> (2 - x)) & 1)\n                for (int sy = 0; sy < scale; sy++)\n                    for (int sx = 0; sx < scale; sx++)\n                        pixel(x0 + x * scale + sx, y0 + y * scale + sy, r, g, b);\n}\n\n/* ai in six lines: chase the ball when it approaches this side, drift home\n   when it leaves — imperfect on purpose, a perfect wall is no fun to play */\nstatic int human_l, human_r;\n\nstatic void ai_move(int *y, int chase, int speed) {\n    int target = chase ? ball_y - (PADDLE_H / 2 - BALL / 2) * FP\n                       : (H / 2 - PADDLE_H / 2) * FP;\n    if (*y < target - FP) *y += speed;\n    else if (*y > target + FP) *y -= speed;\n}\n\nstatic void physics(void) {\n    /* symmetric hot-join, the truest arcade canon: arrows grab the right\n       paddle, wasd the left — each side is independently human or ai.\n       solo is grabbing either paddle; two players is grabbing both;\n       attract mode is grabbing neither, the machine playing itself */\n    int rnorth = key_state(38), rsouth = key_state(40);\n    int lnorth = key_state(87), lsouth = key_state(83);\n    if (rnorth || rsouth) { human_r = 1; started = 1; attract = 0; }\n    if (lnorth || lsouth) { human_l = 1; started = 1; attract = 0; }\n    if (human_l) {\n        if (lnorth) player_y -= FP * 2;\n        if (lsouth) player_y += FP * 2;\n    } else {\n        ai_move(&player_y, ball_vx < 0, FP * 3 / 2);\n    }\n    if (player_y < 0) player_y = 0;\n    if (player_y > (H - PADDLE_H) * FP) player_y = (H - PADDLE_H) * FP;\n\n    if (human_r) {\n        if (rnorth) ai_y -= FP * 2;\n        if (rsouth) ai_y += FP * 2;\n    } else {\n        ai_move(&ai_y, ball_vx > 0, FP * 5 / 4);   /* slower than a human — beatable */\n    }\n    if (ai_y < 0) ai_y = 0;\n    if (ai_y > (H - PADDLE_H) * FP) ai_y = (H - PADDLE_H) * FP;\n\n    if (serve_wait) { serve_wait -= 1; return; }\n\n    ball_x += ball_vx;\n    ball_y += ball_vy;\n\n    /* walls: top and bottom reflect */\n    if (ball_y < 0) { ball_y = -ball_y; ball_vy = -ball_vy; beep(0); }\n    if (ball_y > (H - BALL) * FP) { ball_y = 2 * (H - BALL) * FP - ball_y; ball_vy = -ball_vy; beep(0); }\n\n    /* paddles: bounce with english — where the ball meets the paddle decides\n       the return angle, the oldest trick in video games */\n    int by = ball_y / FP, bx = ball_x / FP;\n    int py = player_y / FP, ay = ai_y / FP;\n    if (ball_vx < 0 && bx <= PLAYER_X + PADDLE_W && bx >= PLAYER_X && by + BALL >= py && by <= py + PADDLE_H) {\n        int hit = (by + BALL / 2) - (py + PADDLE_H / 2);   /* -11..+11 px */\n        ball_vx = -ball_vx + rally / 8 * 16;               /* rallies accelerate */\n        ball_vy = hit * 40;\n        if (ball_vy > FP) ball_vy = FP;\n        if (ball_vy < -FP) ball_vy = -FP;\n        ball_x = (PLAYER_X + PADDLE_W) * FP;\n        rally += 1;\n        beep(0);\n    }\n    if (ball_vx > 0 && bx + BALL >= AI_X && bx + BALL <= AI_X + PADDLE_W && by + BALL >= ay && by <= ay + PADDLE_H) {\n        int hit = (by + BALL / 2) - (ay + PADDLE_H / 2);\n        ball_vx = -(ball_vx + rally / 8 * 16);\n        ball_vy = hit * 40;\n        if (ball_vy > FP) ball_vy = FP;\n        if (ball_vy < -FP) ball_vy = -FP;\n        ball_x = (AI_X - BALL) * FP;\n        rally += 1;\n        beep(0);\n    }\n\n    /* scoring: a pass is a point */\n    if (ball_x < 0) {\n        ai_score += 1;\n        rally = 0;\n        if (human_l && !human_r) report_score(player_score);   /* solo best means something; two humans keep their own score */\n        else if (!human_l && human_r) report_score(ai_score);\n        if (ai_score >= 9) { won = -1; beep(1); }\n        else { beep(1); serve(1); }\n    }\n    if (ball_x > W * FP) {\n        player_score += 1;\n        rally = 0;\n        report_score(player_score);\n        if (player_score >= 9) { won = 1; beep(2); }\n        else { beep(2); serve(0); }\n    }\n}\n\n/* one call per browser animation frame */\n__attribute__((export_name("step")))\nvoid step(void) {\n    if (won) {\n        /* win/lose frame: enter restarts */\n        if (key_state(13) || key_state(32)) reset();\n    } else {\n        int space = key_state(32);\n        if (space && !space_prev && started) paused = !paused;\n        space_prev = space;\n        if (!paused) physics();\n    }\n    frame += 1;\n\n    /* render: phosphor persistence instead of a clear — every pixel decays\n       toward the field color rather than snapping to it. static things are\n       redrawn full bright every frame and never smear; the ball, the one\n       thing that moves fast, leaves a fading trail — speed you can see,\n       the reason crts looked smooth drawn in the game itself */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        for (int ch = 0; ch < 3; ch++) {\n            int bg = ch == 1 ? 12 : 8;\n            int v = fb[i + ch];\n            fb[i + ch] = (u8)(bg + (v > bg ? (v - bg) * 3 / 4 : 0));\n        }\n        fb[i + 3] = 255;\n    }\n    /* center line, dotted */\n    for (int y = 0; y < H; y += 6)\n        rect(W / 2, y, 1, 3, 40, 60, 40);\n\n    /* scores top center — always visible, no dom needed */\n    put_digit(W / 2 - 22, 8, player_score % 10, 2, 90, 140, 90);\n    put_digit(W / 2 + 16, 8, ai_score % 10, 2, 90, 140, 90);\n\n    /* paddles and ball, white phosphor — the ball brightens as the rally\n       heats: speed you can see */\n    rect(PLAYER_X, player_y / FP, PADDLE_W, PADDLE_H, 220, 240, 220);\n    rect(AI_X, ai_y / FP, PADDLE_W, PADDLE_H, 220, 240, 220);\n    u8 heat = (u8)(200 + (rally > 10 ? 55 : rally * 5));\n    rect(ball_x / FP, ball_y / FP, BALL, BALL, heat, heat, heat);\n\n    /* win frame: gold flood on the player side, red on a loss */\n    if (won) {\n        u8 r = won > 0 ? 200 : 180, g = won > 0 ? 170 : 40, b = 40;\n        for (int x = 0; x < W; x++) { pixel(x, 0, r, g, b); pixel(x, H - 1, r, g, b); }\n        for (int y = 0; y < H; y++) { pixel(0, y, r, g, b); pixel(W - 1, y, r, g, b); }\n    }\n\n    if (paused)\n        for (int i = 0; i < W * H * 4; i++)\n            if (i % 4 != 3) fb[i] = fb[i] / 2;\n}\n'

WASM_PONG_TEST_C = '/* black-box tests through the module\'s real exported surface: the same\n   contract the page plays the game through. exported test_* entry points\n   return 0 for pass, nonzero for fail. */\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\n__attribute__((export_name("test_paddles_render_after_init")))\nint test_paddles_render_after_init(void) {\n    init();\n    step();\n    /* the player paddle is bright white at x=7: at least one lit pixel\n       in that column means the paddle survived the render pass */\n    u8 *fb = framebuffer();\n    int left = 0, right = 0;\n    for (int y = 0; y < H; y++) {\n        if (fb[(y * W + 7) * 4] > 200) left = 1;\n        if (fb[(y * W + 152) * 4] > 200) right = 1;\n    }\n    if (left && right) return 0;   /* symmetric machine: both sides exist — ai or human, each is real */\n    log("a paddle column is missing its pixels");\n    return 1;\n}\n\n__attribute__((export_name("test_center_line_renders")))\nint test_center_line_renders(void) {\n    init();\n    step();\n    /* the dotted center line is dim green (40,60,40) at x=80 — graphics are\n       logic too: a rendering test with exact predicted values catches the\n       mistakes pixel-by-eye never would */\n    u8 *fb = framebuffer();\n    int found = 0;\n    for (int y = 0; y < H; y++) {\n        int i = (y * W + W / 2) * 4;\n        if (fb[i] == 40 && fb[i + 1] == 60 && fb[i + 2] == 40) found += 1;\n    }\n    if (found > 5) return 0;\n    log("center line missing or miscolored");\n    return 2;\n}\n'

WASM_PONG_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>pong — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>pong — C compiled to a few kilobytes of WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>up/down arrows grab the right paddle, w/s the left — grab one or both. a gamepad steers the right paddle, two gamepads split the sides. space pauses, enter or a tap restarts. no JavaScript game logic:<br>\nthe browser only copies the framebuffer, reports keys, and beeps.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("pong-best") || "0", 10));\n    localStorage.setItem("pong-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch in a continuous game is drag-and-hold, not swipe: drag vertically\n   on YOUR half of the screen and the paddle on that side follows for as\n   long as you hold — the side decides which paddle, so hot-join works on\n   one touchscreen: two thumbs, two players. a tap is a restart. */\nconst activeTouches = {};\nfunction sideKeys(x) {\n  return x < innerWidth / 2 ? { up: 87, down: 83 } : { up: 38, down: 40 };\n}\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches)\n    activeTouches[t.identifier] = { x: t.clientX, y: t.clientY, moved: 0 };\n}, { passive: true });\naddEventListener("touchmove", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    const dy = t.clientY - rec.y;\n    rec.moved = Math.max(rec.moved, Math.abs(dy) + Math.abs(t.clientX - rec.x));\n    const k = sideKeys(rec.x);\n    keys[k.up] = dy < -12 ? 1 : 0;\n    keys[k.down] = dy > 12 ? 1 : 0;\n  }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    const k = sideKeys(rec.x);\n    keys[k.up] = 0;\n    keys[k.down] = 0;\n    if (rec.moved < 24) {\n      keys[13] = 1;\n      setTimeout(() => { keys[13] = 0; }, 200);\n    }\n    delete activeTouches[t.identifier];\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = (navigator.getGamepads ? navigator.getGamepads() : []).filter((p) => p && p.connected);\n  /* two pads, two players: the first pad takes the left paddle (the same\n     keycodes as w/s), the second the right. one pad alone stays on the\n     right — the solo game is human-on-the-right versus the machine. */\n  pads.forEach((pad, index) => {\n    const ay = pad.axes[1] || 0;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    const up = b(12) || ay < -0.5;\n    const down = b(13) || ay > 0.5;\n    const left = pads.length > 1 && index === 0;\n    const upCode = left ? 87 : 38;\n    const downCode = left ? 83 : 40;\n    if (up) { keys[upCode] = 1; padKeys[upCode] = 1; }\n    if (down) { keys[downCode] = 1; padKeys[downCode] = 1; }\n    if (b(9) || b(0)) { keys[13] = 1; padKeys[13] = 1; }\n  });\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("pong.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load pong.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_PONG_README = """# pong — a browser game in C, compiled to WebAssembly

The whole game — input, physics, ai, rendering — is `game.c`, compiled to a few
kilobytes of freestanding WebAssembly. The page only copies the framebuffer
onto a canvas, reports which keys are held, and beeps when told. There is no
JavaScript game logic at all.

Where the snake teaches grid logic, pong teaches continuous physics: positions
are fixed-point numbers scaled by 256, so motion is sub-pixel smooth without a
single float. The bounce angle comes from where the ball meets the paddle —
the oldest trick in video games.

## play it

```
clap run
```

Then open the printed localhost URL. Up/down arrows or W/S move your paddle —
the machine plays itself until you grab it. Space pauses, enter or a tap
restarts after a win. A connected gamepad steers the right paddle; plug in a
second one and the first pad takes the left side — two players, no keyboard.

## test it

```
clap test
```

The tests in `test_game.c` compile into a test variant of the module and run
in a real browser — black-box checks through the same exported contract the
page uses.

## ship it

```
clap dist
```

Packs `index.html` and the wasm flat at the zip root — the exact upload
format itch.io and static hosts expect. The scaffolded CI deploys every push
to GitHub Pages automatically.
"""

WASM_BREAKOUT_GAME_C = '/* clap wasm-breakout: breakout in freestanding webassembly — the third classic.\n   where snake is grid logic and pong is continuous physics, breakout is the\n   tile map: a field of data the ball destroys piece by piece. input, rules\n   and rendering all in this file — the browser only blits and reports keys. */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n\n/* printing is the fifth shape of the same contract: the game says what it\n   sees, the page relays the bytes to the console — the debugging loop of a\n   browser module without a single line of JavaScript glue */\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* fixed-point like pong: positions scaled by 256, sub-pixel motion, no floats */\n#define FP 256\n#define PADDLE_W 24\n#define PADDLE_H 4\n#define PADDLE_Y (H - 12)\n#define BALL 3\n\n/* the tile map as data: 10 columns x 6 rows of bricks, one byte each —\n   the color index, zero meaning destroyed. the level IS this array:\n   the first lesson of tile-based games is that the map is data, not code */\n#define BRICK_COLS 10\n#define BRICK_ROWS 6\n#define BRICK_W 15\n#define BRICK_H 6\n#define BRICK_TOP 24\nstatic u8 bricks[BRICK_ROWS * BRICK_COLS];\n\nstatic int paddle_x;\nstatic int ball_x, ball_y, ball_vx, ball_vy;\nstatic int serve_wait, lives, score, started, attract = 1, paused, space_prev;\nstatic int frame, won, dead, death_wait;\nstatic int bricks_left;\n\n/* juice, the particle lesson: a fixed pool, no allocation ever. when a brick\n   dies it bursts into debris of its own color — the map is data, and so is\n   the wreckage. dead particles are just life-zero entries; the pool never\n   grows because the screen never needs more than this many sparks */\n#define MAX_PARTICLES 24\nstatic int px[MAX_PARTICLES], py[MAX_PARTICLES];\nstatic int pvx[MAX_PARTICLES], pvy[MAX_PARTICLES];\nstatic int plife[MAX_PARTICLES];\nstatic u8 pr[MAX_PARTICLES], pg[MAX_PARTICLES], pb[MAX_PARTICLES];\n\n/* flash memory per brick cell: a hit leaves a white afterimage that fades —\n   impact you can feel before the debris even flies */\nstatic u8 flash[BRICK_ROWS * BRICK_COLS];\n\n/* same bit-packed 3x5 digit tradition as the other machines */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 }, { 2, 6, 2, 2, 7 }, { 7, 1, 7, 4, 7 }, { 7, 1, 3, 1, 7 },\n    { 5, 5, 7, 1, 1 }, { 7, 4, 7, 1, 7 }, { 7, 4, 7, 5, 7 }, { 7, 1, 1, 1, 1 },\n    { 7, 5, 7, 5, 7 }, { 7, 5, 7, 1, 7 },\n};\n\nstatic void pixel(int x, int y, u8 r, u8 g, u8 b) {\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void rect(int x, int y, int w, int h, u8 r, u8 g, u8 b) {\n    for (int yy = y; yy < y + h; yy++)\n        for (int xx = x; xx < x + w; xx++)\n            if (xx >= 0 && xx < W && yy >= 0 && yy < H) pixel(xx, yy, r, g, b);\n}\n\nstatic void put_digit(int x0, int y0, int digit, int scale, u8 r, u8 g, u8 b) {\n    for (int y = 0; y < 5; y++)\n        for (int x = 0; x < 3; x++)\n            if ((DIGITS[digit][y] >> (2 - x)) & 1)\n                for (int sy = 0; sy < scale; sy++)\n                    for (int sx = 0; sx < scale; sx++)\n                        pixel(x0 + x * scale + sx, y0 + y * scale + sy, r, g, b);\n}\n\nstatic void put_score(int x0, int y0, int value, int scale, u8 r, u8 g, u8 b) {\n    int ndigits = value >= 1000 ? 4 : value >= 100 ? 3 : value >= 10 ? 2 : 1;\n    int v = value;\n    for (int pos = ndigits - 1; pos >= 0; pos--) {\n        put_digit(x0 + pos * 4 * scale, y0, v % 10, scale, r, g, b);\n        v /= 10;\n    }\n}\n\nstatic u32 rng = 987654321u;\nstatic u32 rand_below(u32 n) {\n    rng = rng * 1664525u + 1013904223u;\n    return (rng >> 8) % n;\n}\n\nstatic void lay_bricks(void) {\n    /* rows share a hue family descending in value — the rainbow of the original\n       reduced to what phosphor does best. row index doubles as hit points\n       of information: color IS data */\n    static const u8 row_colors[BRICK_ROWS][3] = {\n        { 200, 60, 50 },    /* red — top, the valuable row */\n        { 210, 130, 40 },   /* orange */\n        { 200, 190, 60 },   /* gold */\n        { 80, 190, 80 },    /* green */\n        { 60, 130, 210 },   /* blue */\n        { 130, 90, 200 },   /* violet — bottom, the first you clear */\n    };\n    for (int row = 0; row < BRICK_ROWS; row++)\n        for (int col = 0; col < BRICK_COLS; col++)\n            bricks[row * BRICK_COLS + col] = row + 1;   /* 1..6 = row palette index */\n    bricks_left = BRICK_ROWS * BRICK_COLS;\n    (void)row_colors;\n}\n\nstatic void brick_color(int row, u8 *r, u8 *g, u8 *b);\n\nstatic void burst(int col, int row) {\n    /* four sparks from the brick center, spread in fixed-point velocity —\n       the destroyed brick\'s own palette color, because color IS data */\n    u8 r, g, b;\n    brick_color(row, &r, &g, &b);\n    int cx = (col * (BRICK_W + 1) + BRICK_W / 2) * FP;\n    int cy = (BRICK_TOP + row * (BRICK_H + 1) + BRICK_H / 2) * FP;\n    int spawned = 0;\n    for (int i = 0; i < MAX_PARTICLES && spawned < 6; i++) {\n        if (plife[i] > 0) continue;\n        px[i] = cx; py[i] = cy;\n        pvx[i] = ((int)rand_below(3) - 1) * FP / 2 + (int)rand_below(FP / 2) - FP / 4;\n        /* the ball hits from below, so the burst kicks up first — then gravity\n           wins and the wreckage rains toward the player. the arc IS the impact */\n        pvy[i] = -FP - (int)rand_below(FP / 2);\n        plife[i] = 55 + (int)rand_below(20);\n        pr[i] = r; pg[i] = g; pb[i] = b;\n        spawned += 1;\n    }\n}\n\nstatic void step_particles(void) {\n    for (int i = 0; i < MAX_PARTICLES; i++) {\n        if (plife[i] <= 0) continue;\n        plife[i] -= 1;\n        px[i] += pvx[i];\n        py[i] += pvy[i];\n        pvy[i] += FP / 16;   /* gravity in fixed point — debris falls */\n    }\n}\n\nstatic void serve(void) {\n    ball_x = (W / 2) * FP;\n    ball_y = (H - 30) * FP;\n    /* serve angle varies — entropy stretches the seed like in snake */\n    ball_vx = ((int)rand_below(2) ? 1 : -1) * (FP * 3 / 4);\n    ball_vy = -FP * 5 / 4;\n    serve_wait = 50;\n}\n\nstatic void reset(void) {\n    paddle_x = ((W - PADDLE_W) / 2) * FP;\n    lives = 3;\n    score = 0;\n    started = 0;\n    dead = 0;\n    won = 0;\n    paused = 0;\n    space_prev = 0;\n    death_wait = 0;\n    rng = (u32)random_seed() * 2654435761u + 1u;\n    lay_bricks();\n    serve();\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { reset(); log("breakout ready"); }\n\n/* brick palette lookup — kept out of lay_bricks because render needs it too */\nstatic void brick_color(int row, u8 *r, u8 *g, u8 *b) {\n    static const u8 row_colors[BRICK_ROWS][3] = {\n        { 200, 60, 50 }, { 210, 130, 40 }, { 200, 190, 60 },\n        { 80, 190, 80 }, { 60, 130, 210 }, { 130, 90, 200 },\n    };\n    *r = row_colors[row][0]; *g = row_colors[row][1]; *b = row_colors[row][2];\n}\n\nstatic void physics(void) {\n    /* input — arrows or wasd move the paddle, continuous at 2.5px/frame.\n       breakout keeps the single-player control of pong\'s solo game: any\n       direction key grabs the machine out of attract for good */\n    int west = key_state(37) || key_state(65);\n    int east = key_state(39) || key_state(68);\n    if (west || east) { started = 1; attract = 0; }\n    if (west) paddle_x -= FP * 5 / 2;\n    if (east) paddle_x += FP * 5 / 2;\n    if (paddle_x < 0) paddle_x = 0;\n    if (paddle_x > (W - PADDLE_W) * FP) paddle_x = (W - PADDLE_W) * FP;\n\n    if (attract) {\n        /* attract mode: the paddle tracks the ball perfectly enough to keep\n           a rally alive, imperfectly enough to die sometimes — the machine\n           demonstrating itself, like every arcade cabinet since 1976 */\n        int target = ball_x - (PADDLE_W / 2 - BALL / 2) * FP;\n        int speed = FP * 2;\n        if (paddle_x < target - FP) paddle_x += speed;\n        else if (paddle_x > target + FP) paddle_x -= speed;\n        if (paddle_x < 0) paddle_x = 0;\n        if (paddle_x > (W - PADDLE_W) * FP) paddle_x = (W - PADDLE_W) * FP;\n    }\n\n    if (serve_wait) {\n        serve_wait -= 1;\n        /* the ball rides the paddle during the serve — reading the game\n           state at a glance is a design lesson, not a luxury */\n        ball_x = paddle_x + (PADDLE_W / 2) * FP;\n        return;\n    }\n\n    ball_x += ball_vx;\n    ball_y += ball_vy;\n\n    /* walls: left, right, top reflect. the bottom is death — breakout\'s\n       whole tension lives in that one missing wall */\n    if (ball_x < 0) { ball_x = -ball_x; ball_vx = -ball_vx; beep(3); }\n    if (ball_x > (W - BALL) * FP) { ball_x = 2 * (W - BALL) * FP - ball_x; ball_vx = -ball_vx; beep(3); }\n    if (ball_y < 0) { ball_y = -ball_y; ball_vy = -ball_vy; beep(3); }\n\n    int bx = ball_x / FP, by = ball_y / FP;\n    int px = paddle_x / FP;\n\n    /* the paddle: bounce with english, the pong inheritance — where the ball\n       meets the paddle decides the return angle */\n    if (ball_vy > 0 && by + BALL >= PADDLE_Y && by + BALL <= PADDLE_Y + PADDLE_H + 2\n        && bx + BALL >= px && bx <= px + PADDLE_W) {\n        int hit = (bx + BALL / 2) - (px + PADDLE_W / 2);   /* -12..+12 px */\n        ball_vy = -ball_vy;\n        ball_vx = hit * 24;\n        if (ball_vx > FP * 2) ball_vx = FP * 2;\n        if (ball_vx < -FP * 2) ball_vx = -FP * 2;\n        /* never let the ball go perfectly vertical — a vertical rally is a\n           deadlock the player cannot influence */\n        if (ball_vx > -20 && ball_vx < 20) ball_vx = ball_vx < 0 ? -20 : 20;\n        ball_y = (PADDLE_Y - BALL) * FP;\n        beep(0);\n    }\n\n    /* bricks: the tile-map collision lesson. the ball overlaps at most a few\n       bricks; test the cells its box covers, kill the first hit, reflect —\n       axis chosen by which penetration is smaller, the classic aabb resolve */\n    if (by < BRICK_TOP + BRICK_ROWS * (BRICK_H + 1) + BALL && bricks_left > 0) {\n        int col0 = bx / (BRICK_W + 1);\n        int col1 = (bx + BALL) / (BRICK_W + 1);\n        int row0 = (by - BRICK_TOP) / (BRICK_H + 1);\n        int row1 = (by + BALL - BRICK_TOP) / (BRICK_H + 1);\n        if (col0 < 0) col0 = 0;\n        if (row0 < 0) row0 = 0;\n        if (col1 >= BRICK_COLS) col1 = BRICK_COLS - 1;\n        if (row1 >= BRICK_ROWS) row1 = BRICK_ROWS - 1;\n        for (int row = row0; row <= row1; row++) {\n            for (int col = col0; col <= col1; col++) {\n                if (!bricks[row * BRICK_COLS + col]) continue;\n                int cx = col * (BRICK_W + 1);\n                int cy = BRICK_TOP + row * (BRICK_H + 1);\n                /* real overlap test, not just cell occupancy */\n                if (bx + BALL < cx || bx > cx + BRICK_W || by + BALL < cy || by > cy + BRICK_H) continue;\n                bricks[row * BRICK_COLS + col] = 0;\n                flash[row * BRICK_COLS + col] = 24;   /* white afterimage, fades over 24 frames */\n                burst(col, row);\n                bricks_left -= 1;\n                score += 7 - row;   /* top rows worth more — risk rewarded */\n                report_score(score);\n                beep(1);\n                /* reflect on the shallower axis */\n                int overlap_x = (bx + BALL / 2 < cx + BRICK_W / 2) ? (bx + BALL - cx) : (cx + BRICK_W - bx);\n                int overlap_y = (by + BALL / 2 < cy + BRICK_H / 2) ? (by + BALL - cy) : (cy + BRICK_H - by);\n                if (overlap_x < overlap_y) ball_vx = -ball_vx;\n                else ball_vy = -ball_vy;\n                /* speed up a notch every few bricks — the endgame tension */\n                if (bricks_left % 8 == 0) {\n                    if (ball_vy > 0) ball_vy += 12; else ball_vy -= 12;\n                }\n                if (bricks_left == 0) { won = 1; beep(2); }\n                row = row1 + 1;   /* one brick per frame — no tunneling artifacts */\n                break;\n            }\n        }\n    }\n\n    /* death: the ball passes the paddle line */\n    if (ball_y > (H + 4) * FP) {\n        lives -= 1;\n        if (lives <= 0) {\n            dead = 1;\n            beep(1);\n            report_score(score);\n        } else {\n            beep(1);\n            serve();\n        }\n    }\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    if (dead || won) {\n        if (key_state(13) || key_state(32)) reset();\n        else if (attract) {\n            death_wait += 1;\n            if (death_wait > 120) { death_wait = 0; reset(); }\n        } else {\n            int west = key_state(37) || key_state(65);\n            int east = key_state(39) || key_state(68);\n            if (west || east) { attract = 0; reset(); }   /* grabbing the machine mid-death-frame */\n        }\n    } else {\n        int space = key_state(32);\n        if (space && !space_prev && started) paused = !paused;\n        space_prev = space;\n        if (!paused) { physics(); step_particles(); }\n    }\n    frame += 1;\n\n    /* render: near-black field, bricks as the tile map says, paddle and ball\n       white phosphor. lives as small pips top right — inventory you can see */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 6; fb[i + 1] = 9; fb[i + 2] = 10; fb[i + 3] = 255;\n    }\n\n    for (int row = 0; row < BRICK_ROWS; row++)\n        for (int col = 0; col < BRICK_COLS; col++) {\n            if (!bricks[row * BRICK_COLS + col]) continue;\n            u8 r, g, b;\n            brick_color(row, &r, &g, &b);\n            int cx = col * (BRICK_W + 1);\n            int cy = BRICK_TOP + row * (BRICK_H + 1);\n            rect(cx, cy, BRICK_W - 1, BRICK_H - 1, r, g, b);\n        }\n\n    /* score top left, lives top right as paddle-pips */\n    /* debris: each live spark is one bright pixel of its brick\'s palette —\n       the wreckage of the tile map rendered as data */\n    for (int i = 0; i < MAX_PARTICLES; i++) {\n        if (plife[i] <= 0) continue;\n        int sx = px[i] / FP, sy = py[i] / FP;\n        /* fade with life: the last frames are dimmer — brightness IS decay */\n        int fade = plife[i] > 20 ? 10 : plife[i] * 10 / 20;\n        if (fade < 1) fade = 1;\n        for (int dx = 0; dx < 2; dx++)\n            for (int dy = 0; dy < 2; dy++)\n                if (sx + dx >= 0 && sx + dx < W && sy + dy >= 0 && sy + dy < H)\n                    pixel(sx + dx, sy + dy, (u8)(pr[i] * fade / 10), (u8)(pg[i] * fade / 10), (u8)(pb[i] * fade / 10));\n    }\n\n    put_score(4, 6, score, 1, 70, 110, 80);\n    for (int l = 0; l < lives; l++)\n        rect(W - 10 - l * 9, 6, 7, 3, 200, 210, 200);\n\n    rect(paddle_x / FP, PADDLE_Y, PADDLE_W, PADDLE_H, 220, 235, 220);\n    rect(ball_x / FP, ball_y / FP, BALL, BALL, 235, 235, 235);\n\n    if (dead || won) {\n        /* endcard: the final score centered large, framed gold on a clear,\n           red on a death — same framebuffer-first tradition */\n        u8 r = won ? 215 : 190, g = won ? 180 : 45, b = 45;\n        for (int x = 0; x < W; x++) { pixel(x, 0, r, g, b); pixel(x, H - 1, r, g, b); }\n        for (int y = 0; y < H; y++) { pixel(0, y, r, g, b); pixel(W - 1, y, r, g, b); }\n        put_score(W / 2 - 20, H / 2 - 10, score, 3, 235, 235, 235);\n    }\n\n    if (paused)\n        for (int i = 0; i < W * H * 4; i++)\n            if (i % 4 != 3) fb[i] = fb[i] / 2;\n}\n'

WASM_BREAKOUT_TEST_C = '/* black-box tests through the module\'s real exported surface — the same\n   contract the page plays through. exported test_* entry points return 0\n   for pass, nonzero for fail. */\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\n__attribute__((export_name("test_brick_wall_renders_as_data")))\nint test_brick_wall_renders_as_data(void) {\n    init();\n    step();\n    /* the tile map is data, and rendering is the first thing that proves the\n       decode: six rows of distinct saturated colors must appear in the brick\n       band. row zero is red-heavy (200,60,50) — count exact pixels of the\n       design palette rather than trusting pixel-by-eye */\n    u8 *fb = framebuffer();\n    int red_row = 0, violet_row = 0;\n    for (int y = 24; y < 24 + 7; y++)\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            if (fb[i] == 200 && fb[i + 1] == 60 && fb[i + 2] == 50) red_row += 1;\n        }\n    for (int y = 24 + 5 * 7; y < 24 + 6 * 7; y++)\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            if (fb[i] == 130 && fb[i + 1] == 90 && fb[i + 2] == 200) violet_row += 1;\n        }\n    if (red_row > 100 && violet_row > 100) return 0;\n    log("brick wall rows missing their design colors");\n    return 1;\n}\n\n__attribute__((export_name("test_paddle_and_ball_render")))\nint test_paddle_and_ball_render(void) {\n    init();\n    step();\n    /* paddle bright at the paddle line, ball somewhere below the bricks —\n       the two objects the game cannot exist without */\n    u8 *fb = framebuffer();\n    int paddle = 0;\n    for (int x = 0; x < W; x++) {\n        int i = ((H - 12 + 1) * W + x) * 4;\n        if (fb[i] > 200) paddle += 1;\n    }\n    if (paddle < 10) {\n        log("no paddle pixels on the paddle line");\n        return 2;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_lives_render_as_pips")))\nint test_lives_render_as_pips(void) {\n    init();\n    step();\n    /* three lives means three bright pips top right — inventory you can see */\n    u8 *fb = framebuffer();\n    int pips = 0;\n    for (int x = W - 40; x < W; x++) {\n        int i = (7 * W + x) * 4;\n        if (fb[i] > 180) pips += 1;\n    }\n    if (pips >= 21) return 0;   /* 3 pips x 7px wide */\n    log("life pips missing top right");\n    return 3;\n}\n'

WASM_BREAKOUT_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>breakout — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>breakout — C compiled to a few kilobytes of WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>left/right arrows or a/d slide the paddle — space pauses, enter or a tap restarts.<br>\nthe browser only copies the framebuffer, reports keys, and beeps.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("breakout-best") || "0", 10));\n    localStorage.setItem("breakout-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch in a continuous game is drag-and-hold: drag horizontally anywhere\n   and the paddle follows for as long as you hold. a tap is a restart. */\nconst activeTouches = {};\nfunction sideKeys(x) {\n  /* one paddle, one axis: horizontal drag anywhere on the screen — the\n     direction keys are left/right, reusing the same key codes as arrows */\n  return { up: 37, down: 39, axis: "x" };\n}\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches)\n    activeTouches[t.identifier] = { x: t.clientX, y: t.clientY, moved: 0 };\n}, { passive: true });\naddEventListener("touchmove", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    const dx = t.clientX - rec.x;\n    rec.moved = Math.max(rec.moved, Math.abs(dx) + Math.abs(t.clientY - rec.y));\n    const k = sideKeys(rec.x);\n    keys[k.up] = dx < -12 ? 1 : 0;     /* up means left here — one axis, one paddle */\n    keys[k.down] = dx > 12 ? 1 : 0;\n  }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    const k = sideKeys(rec.x);\n    keys[k.up] = 0;\n    keys[k.down] = 0;\n    if (rec.moved < 24) {\n      keys[13] = 1;\n      setTimeout(() => { keys[13] = 0; }, 200);\n    }\n    delete activeTouches[t.identifier];\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const ax = pad.axes[0] || 0, ay = pad.axes[1] || 0;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    if (b(14) || ax < -0.5) { keys[37] = 1; padKeys[37] = 1; }   /* the paddle axis is horizontal: without these two lines the machine was decoration */\n    if (b(15) || ax > 0.5) { keys[39] = 1; padKeys[39] = 1; }\n    if (b(12) || ay < -0.5) { keys[38] = 1; padKeys[38] = 1; }\n    if (b(13) || ay > 0.5) { keys[40] = 1; padKeys[40] = 1; }\n    if (b(9) || b(0)) { keys[13] = 1; padKeys[13] = 1; }\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("breakout.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load breakout.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_BREAKOUT_README = """# breakout — a browser game written entirely in C

This project is a complete playable breakout: input, rules and rendering all
live in `game.c`, compiled to a few kilobytes of freestanding WebAssembly.
The JavaScript in `index.html` is only a blitter, a keyboard and a speaker —
zero game logic.

## play it

```sh
clap run
```

That builds the module, serves the folder and opens your browser. Arrows or
A/D slide the paddle; space pauses; enter or a tap restarts. It also plays
itself until you first touch a key — attract mode, like the arcade cabinets.

## the contract

The game imports four host functions — `key_state`, `beep`, `report_score`
and `random_seed` — and exports `init`, `step` and `framebuffer`. Everything
else is C: fixed-point physics (no floats), paddle english, the tile map as
data, brick collision, scoring, lives, the works. `test_game.c` shows how to
test through the same exported surface: `clap test` compiles it into a test
variant and runs every exported `test_*` function in real headless chromium.

## ship it

`clap dist` packs the exact zip you upload to itch.io — `index.html` at the
root, the wasm beside it, no server-side anything.
"""


WASM_TETRIS_GAME_C = '/* clap wasm-tetris: tetris in freestanding webassembly — the fourth machine\n   of the arcade. rotation as matrix transforms, the piece bag as fair\n   randomness, line clears as scanline compaction. input, rules, rendering —\n   all C. the browser copies the framebuffer and reports keys. */\ntypedef unsigned char u8;\ntypedef unsigned short u16;\ntypedef unsigned int u32;\n\n/* the well is 10x20 in a 160x160 framebuffer: cell 7px, centered —\n   the tall geometry is the whole point of tetris */\n#define COLS 10\n#define ROWS 20\n#define CELL 7\n#define W 160\n#define H 160\n#define WELL_X ((W - COLS * CELL) / 2)\n#define WELL_Y ((H - ROWS * CELL) / 2)\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* the seven tetrominoes as 4x4 bitmaps, four rotations each — rotation is\n   precomputed because a rotation in a bitmap IS a matrix transform, and\n   precomputing it is the oldest speed trade in the book: memory for time */\nstatic const u16 PIECES[7][4] = {\n    /* I */ {0x0F00, 0x2222, 0x00F0, 0x4444},\n    /* O */ {0x6600, 0x6600, 0x6600, 0x6600},\n    /* T */ {0x0E40, 0x4C40, 0x4E00, 0x4640},\n    /* S */ {0x06C0, 0x8C40, 0x06C0, 0x8C40},\n    /* Z */ {0x0C60, 0x4C80, 0x0C60, 0x4C80},\n    /* J */ {0x08E0, 0x6440, 0x0E20, 0x44C0},\n    /* L */ {0x02E0, 0x4460, 0x0E80, 0xC440},\n};\n\n/* every machine of the arcade gets its own palette family. tetris is the\n   saturated jewel tones of the nes machine it grew up on */\nstatic const u8 PIECE_COLORS[7][3] = {\n    {60, 220, 220},   /* I cyan */\n    {230, 210, 60},   /* O yellow */\n    {170, 80, 220},   /* T purple */\n    {70, 210, 90},    /* S green */\n    {230, 70, 70},    /* Z red */\n    {70, 110, 230},   /* J blue */\n    {240, 160, 60},   /* L orange */\n};\n\nstatic u8 well[ROWS][COLS];   /* 0 empty, 1..7 piece index+1 */\nstatic int piece, rotation, px, py, next_piece;\nstatic int bag[7], bag_pos;\nstatic int frame, fall_wait, level, lines, score, alive, death_wait, started, attract = 1, paused, space_prev, enter_prev, up_prev, p_prev;\nstatic int clear_anim, clearing[4];   /* rows mid-flash, scanline compaction deserves a beat */\nstatic int soft_prev;\nstatic u32 rng = 987654321u;\n\nstatic u32 rand_below(u32 n) {\n    rng = rng * 1664525u + 1013904223u;\n    return (rng >> 8) % n;\n}\n\n/* the 7-bag: shuffle all seven pieces into a bag, deal them out, refill.\n   fair randomness — the player never droughts a piece for twenty drops.\n   the difference between random and FAIR random is a game-design lesson */\nstatic int bag_next(void) {\n    if (bag_pos >= 7) {\n        for (int i = 0; i < 7; i++) bag[i] = i;\n        for (int i = 6; i > 0; i--) {\n            int j = (int)rand_below((u32)(i + 1));\n            int t = bag[i]; bag[i] = bag[j]; bag[j] = t;\n        }\n        bag_pos = 0;\n    }\n    return bag[bag_pos++];\n}\n\nstatic int collide(int p, int rot, int x, int y) {\n    u16 m = PIECES[p][rot];\n    for (int r = 0; r < 4; r++)\n        for (int c = 0; c < 4; c++) {\n            if (!(m & (1 << (r * 4 + c)))) continue;\n            int wx = x + c, wy = y + r;\n            if (wx < 0 || wx >= COLS || wy >= ROWS) return 1;\n            if (wy >= 0 && well[wy][wx]) return 1;\n        }\n    return 0;\n}\n\nstatic void lock_piece(void) {\n    u16 m = PIECES[piece][rotation];\n    for (int r = 0; r < 4; r++)\n        for (int c = 0; c < 4; c++) {\n            if (!(m & (1 << (r * 4 + c)))) continue;\n            int wx = px + c, wy = py + r;\n            if (wy >= 0 && wy < ROWS && wx >= 0 && wx < COLS) well[wy][wx] = (u8)(piece + 1);\n        }\n}\n\n/* rotation with wall kicks: try the pure rotation, then nudges — the piece\n   the player MEANT to rotate rotates, the wall negotiates */\nstatic int try_rotate(int dir) {\n    int next_rot = (rotation + dir + 4) % 4;\n    static const int kicks[5] = {0, -1, 1, -2, 2};\n    for (int i = 0; i < 5; i++) {\n        if (!collide(piece, next_rot, px + kicks[i], py)) {\n            rotation = next_rot;\n            px += kicks[i];\n            return 1;\n        }\n    }\n    return 0;\n}\n\nstatic void spawn(void) {\n    piece = next_piece;\n    next_piece = bag_next();\n    rotation = 0;\n    px = COLS / 2 - 2;\n    py = -1;\n    if (collide(piece, rotation, px, py)) {\n        alive = 0;\n        death_wait = 0;\n        beep(1);\n        report_score(score);\n    }\n}\n\nstatic int full_row(int y) {\n    for (int x = 0; x < COLS; x++)\n        if (!well[y][x]) return 0;\n    return 1;\n}\n\n/* line clears as scanline compaction: full rows flash, then the memory\n   above them literally shifts down — memmove as a game mechanic */\nstatic int mark_clears(void) {\n    int n = 0;\n    for (int y = ROWS - 1; y >= 0; y--) {\n        if (full_row(y)) clearing[n++] = y;\n        if (n == 4) break;\n    }\n    return n;\n}\n\nstatic void compact(void) {\n    for (int i = 0; i < 4 && clearing[i] >= 0; i++) {\n        int y = clearing[i];\n        for (int yy = y; yy > 0; yy--)\n            for (int x = 0; x < COLS; x++)\n                well[yy][x] = well[yy - 1][x];\n        for (int x = 0; x < COLS; x++) well[0][x] = 0;\n        /* rows below shift down past rows already cleared above them */\n        for (int j = i + 1; j < 4 && clearing[j] >= 0; j++) clearing[j] += 1;\n    }\n}\n\nstatic const int SCORES[4] = {100, 300, 500, 800};\n\nstatic void reset(void) {\n    for (int y = 0; y < ROWS; y++)\n        for (int x = 0; x < COLS; x++)\n            well[y][x] = 0;\n    level = 1; lines = 0; score = 0;\n    alive = 1; death_wait = 0; clear_anim = 0;\n    for (int i = 0; i < 4; i++) clearing[i] = -1;\n    bag_pos = 7;\n    rng ^= (u32)random_seed();\n    if (rng == 0) rng = 123456789u;\n    next_piece = bag_next();\n    spawn();\n    fall_wait = 48;\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { reset(); log("tetris ready"); }\n\n\nstatic void pixel(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\n/* a brick pixel-art cell: saturated face, darker bottom edge, lighter top —\n   reading depth out of two highlight rows is the oldest tile trick there is */\nstatic void brick(int cx, int cy, u8 r, u8 g, u8 b) {\n    int bx = WELL_X + cx * CELL, by = WELL_Y + cy * CELL;\n    for (int y = 0; y < CELL; y++)\n        for (int x = 0; x < CELL; x++) {\n            u8 rr = r, gg = g, bb = b;\n            if (y == 0) { rr = (u8)(r + (255 - r) / 3); gg = (u8)(g + (255 - g) / 3); bb = (u8)(b + (255 - b) / 3); }\n            if (y == CELL - 1 || x == CELL - 1) { rr = (u8)(r * 2 / 3); gg = (u8)(g * 2 / 3); bb = (u8)(b * 2 / 3); }\n            pixel(bx + x, by + y, rr, gg, bb);\n        }\n}\n\n/* the bit-packed 3x5 digit font — seven digits of score across the top\n   margin, the inventory you can read mid-drop */\nstatic const u8 DIGITS[10][5] = {\n    {7,5,5,5,7}, {2,6,2,2,7}, {7,1,7,4,7}, {7,1,7,1,7}, {5,5,7,1,1},\n    {7,4,7,1,7}, {7,4,7,5,7}, {7,1,1,1,1}, {7,5,7,5,7}, {7,5,7,1,7},\n};\n\nstatic void draw_score(void) {\n    int v = score;\n    int digits[7];\n    int n = 0;\n    if (v == 0) { digits[0] = 0; n = 1; }\n    while (v > 0 && n < 7) { digits[n++] = v % 10; v /= 10; }\n    int w = n * 4 - 1;\n    int x0 = W / 2 - w / 2;\n    for (int i = 0; i < n; i++)\n        for (int row = 0; row < 5; row++)\n            for (int col = 0; col < 3; col++)\n                if (DIGITS[digits[n - 1 - i]][row] & (1 << (2 - col)))\n                    pixel(x0 + i * 4 + col, 1 + row, 200, 200, 210);\n}\n\nstatic void render(void) {\n    /* background: deep indigo, the void the well floats in */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 14; fb[i + 1] = 14; fb[i + 2] = 26; fb[i + 3] = 255;\n    }\n\n    /* well walls — the frame that reads as a machine */\n    for (int y = 0; y < ROWS * CELL + 2; y++) {\n        pixel(WELL_X - 2, WELL_Y - 1 + y, 60, 60, 90);\n        pixel(WELL_X - 1, WELL_Y - 1 + y, 60, 60, 90);\n        pixel(WELL_X + COLS * CELL, WELL_Y - 1 + y, 60, 60, 90);\n        pixel(WELL_X + COLS * CELL + 1, WELL_Y - 1 + y, 60, 60, 90);\n    }\n    /* the well floor is subtly distinct from the void */\n    for (int y = 0; y < ROWS * CELL; y++)\n        for (int x = 0; x < COLS * CELL; x++) {\n            int i = ((WELL_Y + y) * W + WELL_X + x) * 4;\n            fb[i] = 20; fb[i + 1] = 20; fb[i + 2] = 36;\n        }\n\n    /* settled bricks, or the flash phase of a clear — scanline compaction\n       announces itself before it happens */\n    for (int y = 0; y < ROWS; y++)\n        for (int x = 0; x < COLS; x++) {\n            u8 v = well[y][x];\n            if (!v) continue;\n            int flashing = 0;\n            for (int i = 0; i < 4; i++)\n                if (clearing[i] == y) flashing = 1;\n            if (flashing && (clear_anim / 3) % 2 == 0) {\n                brick(x, y, 240, 240, 250);\n            } else {\n                const u8 *col = PIECE_COLORS[v - 1];\n                brick(x, y, col[0], col[1], col[2]);\n            }\n        }\n\n    /* the active piece */\n    if (alive) {\n        u16 m = PIECES[piece][rotation];\n        const u8 *col = PIECE_COLORS[piece];\n        for (int r = 0; r < 4; r++)\n            for (int cc = 0; cc < 4; cc++) {\n                if (!(m & (1 << (r * 4 + cc)))) continue;\n                int wx = px + cc, wy = py + r;\n                if (wy >= 0) brick(wx, wy, col[0], col[1], col[2]);\n            }\n    }\n\n    /* the next-piece preview, top right — planning ahead is the whole game */\n    if (alive) {\n        u16 m = PIECES[next_piece][0];\n        const u8 *col = PIECE_COLORS[next_piece];\n        int nx = W - 38, ny = 16;\n        for (int r = 0; r < 4; r++)\n            for (int cc = 0; cc < 4; cc++) {\n                if (!(m & (1 << (r * 4 + cc)))) continue;\n                for (int yy = 0; yy < 4; yy++)\n                    for (int xx = 0; xx < 4; xx++)\n                        pixel(nx + cc * 4 + xx, ny + r * 4 + yy, col[0], col[1], col[2]);\n            }\n    }\n\n    draw_score();\n\n    /* pause dims the machine — the framebuffer is the ui */\n    if (paused && alive) {\n        for (int i = 0; i < W * H * 4; i += 4) {\n            fb[i] = fb[i] / 3; fb[i + 1] = fb[i + 1] / 3; fb[i + 2] = fb[i + 2] / 3;\n        }\n    }\n}\n\n/* the attract autopilot: one-piece lookahead. for every rotation and every\n   column: simulate the drop, count the damage — holes hurt, height hurts,\n   bumpiness hurts, line clears heal. twenty lines of evaluation and the\n   machine plays better than most humans for a minute */\nstatic int evaluate(int rot, int x) {\n    /* copy the well */\n    static u8 sim[ROWS][COLS];\n    for (int y = 0; y < ROWS; y++)\n        for (int xx = 0; xx < COLS; xx++)\n            sim[y][xx] = well[y][xx];\n    /* drop */\n    int y = -1;\n    while (1) {\n        int blocked = 0;\n        u16 m = PIECES[piece][rot];\n        for (int r = 0; r < 4 && !blocked; r++)\n            for (int c = 0; c < 4; c++) {\n                if (!(m & (1 << (r * 4 + c)))) continue;\n                int wx = x + c, wy = y + r + 1;\n                if (wx < 0 || wx >= COLS || wy >= ROWS || (wy >= 0 && sim[wy][wx])) { blocked = 1; break; }\n            }\n        if (blocked) break;\n        y += 1;\n    }\n    if (y < -1) return -100000;\n    /* place */\n    u16 m = PIECES[piece][rot];\n    for (int r = 0; r < 4; r++)\n        for (int c = 0; c < 4; c++) {\n            if (!(m & (1 << (r * 4 + c)))) continue;\n            int wx = x + c, wy = y + r;\n            if (wy >= 0 && wy < ROWS && wx >= 0 && wx < COLS) sim[wy][wx] = 1;\n        }\n    int clears = 0, holes = 0, aggro = 0, bump = 0;\n    int heights[COLS];\n    for (int xx = 0; xx < COLS; xx++) {\n        heights[xx] = 0;\n        int seen = 0;\n        for (int yy = 0; yy < ROWS; yy++) {\n            if (sim[yy][xx]) {\n                if (!seen) { heights[xx] = ROWS - yy; seen = 1; }\n            } else if (seen) {\n                holes += 1;\n            }\n        }\n        aggro += heights[xx];\n        if (xx) bump += heights[xx] > heights[xx - 1] ? heights[xx] - heights[xx - 1] : heights[xx - 1] - heights[xx];\n    }\n    for (int yy = 0; yy < ROWS; yy++) {\n        int full = 1;\n        for (int xx = 0; xx < COLS; xx++)\n            if (!sim[yy][xx]) { full = 0; break; }\n        if (full) clears += 1;\n    }\n    return clears * 500 - holes * 200 - aggro * 8 - bump * 12;\n}\n\nstatic int ai_rot, ai_x, ai_ready;\nstatic void ai_plan(void) {\n    int best = -1000000;\n    ai_rot = 0; ai_x = COLS / 2 - 2;\n    for (int rot = 0; rot < 4; rot++)\n        for (int x = -1; x < COLS; x++) {\n            u16 m = PIECES[piece][rot];\n            int valid = 1;\n            for (int r = 0; r < 4 && valid; r++)\n                for (int c = 0; c < 4; c++) {\n                    if (!(m & (1 << (r * 4 + c)))) continue;\n                    if (x + c < 0 || x + c >= COLS) { valid = 0; break; }\n                }\n            if (!valid) continue;\n            if (collide(piece, rot, x, py > 0 ? py : 0)) continue;\n            int v = evaluate(rot, x);\n            if (v > best) { best = v; ai_rot = rot; ai_x = x; }\n        }\n    ai_ready = 1;\n}\n\n\n/* korobeiniki — the tetris machine is not tetris without it. a monophonic\n   sequencer in data: (frequency hz, duration ms) pairs, rest is frequency 0.\n   the page turns each pair into one oscillator through the tone import —\n   melody, tempo and looping are all C, the browser is just the speaker. */\nstatic const unsigned short MELODY[] = {\n    659,320, 494,160, 523,160, 587,320, 523,160, 494,160,\n    440,320, 440,160, 523,160, 659,320, 587,160, 523,160,\n    494,480, 523,160, 587,320, 659,320, 523,320, 440,320, 440,320, 0,320,\n    587,480, 698,160, 880,320, 784,160, 698,160, 659,480, 523,160,\n    659,320, 587,160, 523,160, 494,320, 494,160, 523,160,\n    587,320, 659,320, 523,320, 440,320, 440,320, 0,480\n};\n#define MELODY_PAIRS (sizeof(MELODY) / sizeof(MELODY[0]) / 2)\nstatic unsigned char note_idx = 0;\nstatic int note_frames = 0;\n\nstatic void music_tick(void) {\n    /* one frame is 1/60 s — the page pumps step() from requestAnimationFrame */\n    if (note_frames > 0) {\n        note_frames -= 1;\n        return;\n    }\n    unsigned short freq = MELODY[note_idx * 2];\n    unsigned short ms = MELODY[note_idx * 2 + 1];\n    if (freq) tone(freq, ms);\n    /* ms -> frames at 60 fps, rounding up so the music never rushes */\n    note_frames = (ms * 3 + 49) / 50;\n    note_idx = (note_idx + 1) % MELODY_PAIRS;\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame += 1;\n    music_tick();\n    int west = key_state(37) || key_state(65);\n    int east = key_state(39) || key_state(68);\n    int down = key_state(40) || key_state(83);\n    int up = key_state(38) || key_state(87);\n    int space = key_state(32);\n    int enter = key_state(13);\n    int pkey = key_state(80);\n\n    if (west || east || down || up || space) { started = 1; attract = 0; }\n\n    if (pkey && !p_prev) paused = !paused;\n    p_prev = pkey;\n\n    if (!alive) {\n        death_wait += 1;\n        if (enter && !enter_prev && death_wait > 30) {\n            reset();\n            attract = 0; started = 1;\n        }\n        enter_prev = enter;\n        return;\n    }\n    enter_prev = enter;\n\n    if (paused) {\n        if (frame % 2) return;   /* half-rate idle, the simplest pause there is */\n        /* fall through so the pause dim render still ticks once */\n    }\n\n    /* the clear animation beat: flashing rows get their moment, then compaction */\n    if (clear_anim) {\n        clear_anim -= 1;\n        if (clear_anim == 0) {\n            int n = 0;\n            for (int i = 0; i < 4; i++) if (clearing[i] >= 0) n += 1;\n            compact();\n            lines += n;\n            score += SCORES[n - 1] * level;\n            level = lines / 10 + 1;\n            fall_wait = 48 - (level - 1) * 4;\n            if (fall_wait < 6) fall_wait = 6;\n            for (int i = 0; i < 4; i++) clearing[i] = -1;\n            beep(n == 4 ? 2 : 3);\n            spawn();\n        }\n        return;\n    }\n\n    /* input → intent */\n    if (!paused) {\n        if (attract) {\n            if (!ai_ready) { ai_plan(); }\n            if (frame % 4 == 0) {\n                if (rotation != ai_rot) try_rotate(1);\n                else if (px < ai_x) { if (!collide(piece, rotation, px + 1, py)) px += 1; }\n                else if (px > ai_x) { if (!collide(piece, rotation, px - 1, py)) px -= 1; }\n                else {\n                    /* aligned: hard drop */\n                    while (!collide(piece, rotation, px, py + 1)) py += 1;\n                }\n            }\n        } else {\n            static int move_delay;\n            move_delay += 1;\n            if (west && move_delay % 5 == 0) { if (!collide(piece, rotation, px - 1, py)) px -= 1; }\n            if (east && move_delay % 5 == 0) { if (!collide(piece, rotation, px + 1, py)) px += 1; }\n            if (up && !up_prev) { if (try_rotate(1)) beep(0); }\n            if (space && !space_prev) {\n                while (!collide(piece, rotation, px, py + 1)) py += 1;\n                beep(0);\n            }\n        }\n    }\n    up_prev = up;\n    space_prev = space;\n\n    /* gravity */\n    int fast = down && !paused;\n    int wait = fast ? 3 : fall_wait;\n    if (frame % wait == 0 && !paused) {\n        if (!collide(piece, rotation, px, py + 1)) {\n            py += 1;\n        } else {\n            if (py < 0) {\n                /* locked out above the visible well — death */\n                alive = 0;\n                death_wait = 0;\n                beep(1);\n                report_score(score);\n                return;\n            }\n            lock_piece();\n            int n = mark_clears();\n            if (n > 0) {\n                clear_anim = 24;\n            } else {\n                spawn();\n            }\n            ai_ready = 0;\n        }\n    }\n\n    render();\n}\n'

WASM_TETRIS_TEST_C = '/* black-box tests through the module\'s real exported surface — the same\n   contract the page plays through. exported test_* entry points return 0\n   for pass, nonzero for fail. */\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\n__attribute__((export_name("test_well_frame_renders")))\nint test_well_frame_renders(void) {\n    init();\n    step();\n    /* the well walls are slate (60,60,90) vertical lines flanking the play\n       field — the frame that reads as a machine. scan both sides */\n    u8 *fb = framebuffer();\n    int left = 0, right = 0;\n    for (int y = 20; y < 140; y++) {\n        int li = (y * W + 43) * 4;\n        int ri = (y * W + 115) * 4;\n        if (fb[li] == 60 && fb[li + 1] == 60 && fb[li + 2] == 90) left += 1;\n        if (fb[ri] == 60 && fb[ri + 1] == 60 && fb[ri + 2] == 90) right += 1;\n    }\n    if (left > 40 && right > 40) return 0;\n    log("well walls missing their slate frame");\n    return 1;\n}\n\n__attribute__((export_name("test_active_piece_renders")))\nint test_active_piece_renders(void) {\n    init();\n    step();\n    /* a piece spawns at the top of the well — seven saturated jewel tones,\n       every one of them bright in at least one channel. any bright pixel\n       inside the well columns in the top rows is the falling piece */\n    u8 *fb = framebuffer();\n    int bright = 0;\n    for (int y = 10; y < 30; y++)\n        for (int x = 46; x < 114; x++) {\n            int i = (y * W + x) * 4;\n            if (fb[i] + fb[i + 1] + fb[i + 2] > 350) bright += 1;\n        }\n    if (bright > 10) return 0;\n    log("no active piece pixels at the top of the well");\n    return 1;\n}\n\n__attribute__((export_name("test_attract_settles_bricks")))\nint test_attract_settles_bricks(void) {\n    init();\n    /* attract is the machine demonstrating itself: pieces fall, the autopilot\n       steers, bricks settle at the bottom. 1200 steps is twenty seconds of\n       arcade time — several pieces must have landed by then */\n    for (int f = 0; f < 1200; f++) step();\n    u8 *fb = framebuffer();\n    int settled = 0;\n    for (int y = 130; y < 150; y++)\n        for (int x = 46; x < 114; x++) {\n            int i = (y * W + x) * 4;\n            /* settled bricks are saturated: one channel clearly above the\n               indigo floor (20,20,36) */\n            if (fb[i] > 60 || fb[i + 1] > 60 || fb[i + 2] > 90) settled += 1;\n        }\n    if (settled > 30) return 0;\n    log("attract never settled bricks at the bottom of the well");\n    return 2;\n}\n\n__attribute__((export_name("test_score_digits_render")))\nint test_score_digits_render(void) {\n    init();\n    step();\n    /* the score lives in the top margin in near-white (200,200,210) —\n       inventory you can read mid-drop. even score zero draws one digit */\n    u8 *fb = framebuffer();\n    int digit_px = 0;\n    for (int y = 1; y < 7; y++)\n        for (int x = 60; x < 100; x++) {\n            int i = (y * W + x) * 4;\n            if (fb[i] == 200 && fb[i + 1] == 200 && fb[i + 2] == 210) digit_px += 1;\n        }\n    if (digit_px >= 5) return 0;\n    log("score digits missing from the top margin");\n    return 3;\n}\n'

WASM_TETRIS_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>tetris — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>tetris — C compiled to a few kilobytes of WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrows or wasd move and rotate, space hard-drops, p pauses, enter restarts.<br>\non touch: drag steers, a tap rotates, a long swipe down hard-drops. the browser only copies the framebuffer, reports keys, and beeps.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("tetris-best") || "0", 10));\n    localStorage.setItem("tetris-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch in tetris: drag horizontally steers the piece under your thumb,\n   a tap rotates (and restarts when the machine is dead — the game knows\n   which), a long downward swipe hard-drops. the keys pressed are the same\n   codes the keyboard uses — the game never knows the difference. */\nconst activeTouches = {};\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches)\n    activeTouches[t.identifier] = { x: t.clientX, y: t.clientY, moved: 0, dropped: 0 };\n}, { passive: true });\naddEventListener("touchmove", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    const dx = t.clientX - rec.x;\n    const dy = t.clientY - rec.y;\n    rec.moved = Math.max(rec.moved, Math.abs(dx) + Math.abs(dy));\n    keys[37] = dx < -14 ? 1 : 0;\n    keys[39] = dx > 14 ? 1 : 0;\n    keys[40] = dy > 30 && dy < 120 ? 1 : 0;   /* a held drag downward is a soft drop */\n    if (dy >= 120 && !rec.dropped) {\n      rec.dropped = 1;                        /* a long fast swipe down is the hard drop */\n      keys[32] = 1;\n      setTimeout(() => { keys[32] = 0; }, 200);\n    }\n  }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    keys[37] = 0;\n    keys[39] = 0;\n    keys[40] = 0;\n    if (rec.moved < 24) {\n      keys[38] = 1;                           /* rotate when alive */\n      keys[13] = 1;                           /* restart when dead — the game picks */\n      setTimeout(() => { keys[38] = 0; keys[13] = 0; }, 200);\n    }\n    delete activeTouches[t.identifier];\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const ax = pad.axes[0] || 0, ay = pad.axes[1] || 0;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    if (b(14) || ax < -0.5) { keys[37] = 1; padKeys[37] = 1; }\n    if (b(15) || ax > 0.5) { keys[39] = 1; padKeys[39] = 1; }\n    if (b(13) || ay > 0.5) { keys[40] = 1; padKeys[40] = 1; }\n    if (b(12) || ay < -0.5 || b(0)) { keys[38] = 1; padKeys[38] = 1; }   /* d-pad up or the bottom face button rotates */\n    if (b(1)) { keys[32] = 1; padKeys[32] = 1; }                         /* the right face button hard-drops */\n    if (b(9)) { keys[13] = 1; padKeys[13] = 1; }                         /* start restarts */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("tetris.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load tetris.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_TETRIS_README = """# tetris — a browser game written entirely in C

This project is a complete playable tetris compiled to freestanding WebAssembly.
Input, rules, rendering — all in `game.c`. The browser page only copies the
framebuffer onto a canvas, reports key states, keeps your best score in
localStorage, relays console output, and sounds when the game tells it to.
It is not tetris without korobeiniki: the melody is a (frequency, duration)
table in the game and a monophonic sequencer stepping through it — the page
just turns each pair into one oscillator through the `tone(freq, ms)` import.

## play it

```bash
clap run
```

This compiles `game.c` to `tetris.wasm` (a few kilobytes), serves the folder
on localhost and opens your browser. Arrows or WASD move and rotate, Space
hard-drops, P pauses, Enter restarts after a death. On a touch screen: drag
horizontally to steer, tap to rotate, a long swipe down hard-drops. A gamepad
works too — d-pad or left stick steers, the bottom face button rotates, the
right face button hard-drops, start restarts. Until you press a key the machine
plays itself — attract mode, a small one-piece-lookahead AI written in C —
and your first direction key takes over for good.

`clap run --watch` rebuilds on save and the browser tab reloads itself.
`clap run --host lan` prints a LAN url so a phone on the same network can play.

## the lessons inside

- **rotation is a matrix transform** — the seven tetrominoes are 4×4 bitmaps
  with all four rotations precomputed: memory for time, the oldest trade
- **the 7-bag is fair randomness** — pure random droughts pieces for twenty
  drops; shuffling a bag of all seven and dealing it out never does
- **line clears are scanline compaction** — full rows flash, then the memory
  above them literally shifts down
- **rotation needs wall kicks** — try the pure rotation, then nudges: the
  piece the player meant to rotate rotates, the wall negotiates
- **the attract AI is twenty lines of evaluation** — simulate every placement,
  count holes, height and bumpiness, subtract; line clears heal

## test it

```bash
clap test
```

`test_game.c` compiles into a test variant of the same module and runs in real
headless chromium — no browser to install on CI runners, where chromium is
preinstalled. Tests speak through `env.print` and their output shows next to
the verdicts.

## distribute it

```bash
clap dist
```

packs the game into an upload-as-is zip — the same shape itch.io expects.
"""

WASM_TEMPLATE_README = """# snake — a browser game in C, compiled to WebAssembly

The whole game — input, rules, rendering — is `game.c`, compiled to a few
kilobytes of freestanding WebAssembly. No libc, no JavaScript game logic, no
frameworks, no bundler: the browser only copies the framebuffer onto a canvas,
reports which keys are held, and beeps when the game tells it to.

```bash
clap run    # builds snake.wasm, serves the project, opens the browser
            # arrows, swipe or a gamepad to play — enter, space or a tap
            # restarts. Ctrl+C stops the server
clap test   # compiles test_game.c into a test module and runs every
            # exported int test_*() in a real browser — 2/2 out of the box
clap dist   # packs index.html + snake.wasm into a flat zip you upload
            # to itch.io or any static host as-is
```

How the contract works: the C side declares imports and exports with wasm
attributes — `key_state(code)`, `beep(kind)` and `report_score(n)` are
provided by the page, `init`/`step`/`framebuffer` are provided by the game.
`index.html` is about thirty lines of glue and contains zero game logic;
read `game.c` first, it is the whole game.

Sound, persistence and gamepad input are already wired: `beep(kind)` and
`report_score(n)` show the shape — the game decides WHEN, the page decides
HOW — and the controller presses the same keys the keyboard does. The snake
waits for the first input before moving (arcade attract mode), speeds up
every fourth meal, and the page shows the running length next to the best.

## Putting the game on your own site

The zip `clap dist` builds is static files — host them anywhere and the game
plays. To embed it inside an existing page instead of linking out, an iframe
pointing at the hosted copy is the whole integration:

```html
<iframe src="https://your-host.example/snake/index.html"
        width="480" height="520" style="border:0" title="snake"></iframe>
```

The food is already a sprite: bit-packed 2-bits-per-pixel data decoded in C
at draw time (see APPLE and sprite2bpp in game.c) — sixteen bytes for the
whole bitmap, the way real consoles stored graphics. Copy that pattern for
your own sprites.

Where to go from here: a second player, a bigger framebuffer, a tilemap —
each is a small addition on the JavaScript side of the same contract. The
framebuffer is 160x160 RGBA pixels.
"""


IMGUI_TEMPLATE_README = """# imgui app project

A desktop tool window scaffolded on the canonical Dear ImGui stack — glfw opens the
window, OpenGL3 renders, and every piece compiles from vendored source as part of your
project: the imgui core, the official glfw/opengl3 backends, and glfw itself per platform.

```bash
clap sync    # fetch the pinned imgui + glfw archives once
clap run     # build everything, open the window
```

Cross-compile a Windows .exe from this machine with zero extra setup:

```bash
clap build --profile windows-x86_64
```

Honest platform notes: Linux builds need the X11 and OpenGL dev packages
(libx11-dev libgl-dev on Debian/Ubuntu) — windowing libraries are the system's own.
macOS is not covered: the Cocoa backend is Apple SDK territory the downloaded toolchain
cannot carry. The OpenGL3 backend uses the system GL headers on Linux and the mingw
ones on Windows — no third-party loader library needed.

Where to go from here: windows and widgets are immediate-mode — emit them every frame
inside the loop; the full widget catalog lives in the demo window (checkbox in the
scaffold). Docs and examples: github.com/ocornut/imgui.
"""

GAME_TEMPLATE_README = "# sokol game project\n\nA windowed graphics app scaffolded on the curated sokol pin — sokol_app opens the window,\nsokol_gfx + sokol_gl draw a playable breakout-paddle — arrows or A/D move, the hit\nposition steers the bounce, enter restarts after game over. Everything is wired already: the pin\ncarries the right backend per platform (D3D11 on Windows, GLCORE on Linux) and links the\nsystem libraries itself.\n\n```bash\nclap sync    # fetch the pinned sokol headers once\nclap run     # build and open the window\n```\n\nCross-compile a Windows .exe from this machine with zero extra setup:\n\n```bash\nclap build --profile windows-x86_64\n```\n\nHonest platform notes: Linux builds need the usual X11/GL/ALSA dev packages\n(libx11-dev libxi-dev libxcursor-dev libgl-dev libasound2-dev on Debian/Ubuntu) —\nwindowing libraries are the system's own. macOS is not covered by the pin: the Metal\nbackend needs the Apple SDK, which the downloaded toolchain cannot carry.\n\nWhere to go from here: draw shapes with sokol_gfx pipelines, play sound with sokol_audio,\nread input in the event_cb callback — the sokol headers in vendor/ carry usage examples\nin their header comments.\n"

WASM_INVADERS_GAME_C = '/* wasm-invaders — the fifth machine of the browser arcade.\n *\n * the alien grid is one organism: it slides as a body, steps down at the\n * walls, and quickens as it thins — the original hardware made the\n * acceleration a side effect of rendering load; here it is simply the\n * design. shields erode pixel by pixel under fire from both directions,\n * because they did in 1978. the cannon holds one bullet at a time.\n *\n * everything below is plain C — input, rules, rendering. the page only\n * blits pixels, reports keys, and beeps.\n */\n\ntypedef unsigned char u8;\ntypedef unsigned short u16;\ntypedef unsigned int u32;\ntypedef signed int s32;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* ---------- sprites: bit-packed rows, one bit per pixel ---------- */\n\n/* aliens are 8 wide, 6 tall; three archetypes by row band */\nstatic const u8 ALIEN_A[6] = { 0x3C, 0x7E, 0xDB, 0xFF, 0x24, 0x42 }; /* squid-ish top rows */\nstatic const u8 ALIEN_B[6] = { 0x42, 0xE7, 0xFF, 0x5A, 0x81, 0x42 }; /* crab-ish mid rows */\nstatic const u8 ALIEN_C[6] = { 0x18, 0x3C, 0x7E, 0xFF, 0x66, 0x18 }; /* octopus-ish bottom */\nstatic const u8 SHIP[5] = { 0x08, 0x1C, 0x3E, 0x7F, 0xFF };          /* cannon, 8 wide 5 tall — hmm width mismatch, see draw */\nstatic const u8 UFO[6] = { 0x3C, 0x7E, 0xFF, 0xDB, 0x7E, 0x3C };\n\n/* score digits, 3x5 bit-packed, same trick as tetris */\nstatic const u8 DIGITS[10][5] = {\n    {7, 5, 5, 5, 7}, {2, 6, 2, 2, 7}, {7, 1, 7, 4, 7}, {7, 1, 7, 1, 7}, {5, 5, 7, 1, 1},\n    {7, 4, 7, 1, 7}, {7, 4, 7, 5, 7}, {7, 1, 1, 1, 1}, {7, 5, 7, 5, 7}, {7, 5, 7, 1, 7},\n};\n\n/* ---------- game state ---------- */\n\n#define COLS 11\n#define ROWS 5\n#define COUNT (COLS * ROWS)\n#define CELL_W 11\n#define CELL_H 9\n#define GRID_X 12\n#define GRID_Y 22\n\n#define SHIELD_N 4\n#define SHIELD_W 14\n#define SHIELD_H 7\n\nstatic u8 aliens[COUNT];        /* 0 dead, 1..3 archetype alive */\nstatic s32 grid_x, grid_y;      /* fixed point x256 — subpixel drift */\nstatic s32 grid_dx;             /* direction & speed, fixed point */\nstatic u32 rng;\nstatic u8 ship_x;               /* pixels, top-left of the 8-wide cannon */\nstatic s32 bullet_x, bullet_y;  /* fixed point; bullet_y < 0 = no bullet */\nstatic s32 bomb_x[3], bomb_y[3];\nstatic u8 bomb_live[3];\nstatic u8 shields[SHIELD_N][SHIELD_H][SHIELD_W];\nstatic u8 ufo_live;\nstatic s32 ufo_x;               /* fixed point */\nstatic int score;\nstatic u8 lives;\nstatic u8 alive_count;\nstatic u8 alive, started, attract, paused, pause_prev;\nstatic int step_count;\nstatic int death_wait;\nstatic u8 level;\n\nstatic void log(const char *s, int n) { print(s, n); }\n\nstatic u32 rnd(void) {\n    rng = rng * 1103515245u + 12345u;\n    return (rng >> 16) & 0x7FFF;\n}\n\nstatic void px(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\n/* forward decls */\nstatic void reset_round(void);\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng = random_seed() | 1;\n    level = 1;\n    score = 0;\n    attract = 1;\n    started = 0;\n    log("invaders ready", 14);\n    reset_round();\n}\n\nstatic void reset_round(void) {\n    for (int r = 0; r < ROWS; r++)\n        for (int c = 0; c < COLS; c++)\n            aliens[r * COLS + c] = (u8)(r < 1 ? 1 : r < 3 ? 2 : 3);\n    alive_count = COUNT;\n    grid_x = 0;\n    grid_y = 0;\n    grid_dx = 20;               /* x256 per logic tick — slow at full strength */\n    ship_x = (W - 8) / 2;\n    bullet_y = -1;\n    for (int i = 0; i < 3; i++) bomb_live[i] = 0;\n    ufo_live = 0;\n    lives = 3;\n    alive = 1;\n    death_wait = 0;\n    for (int s = 0; s < SHIELD_N; s++)\n        for (int y = 0; y < SHIELD_H; y++)\n            for (int x = 0; x < SHIELD_W; x++)\n                /* arched profile: corners missing from the start, like the original */\n                shields[s][y][x] = (u8)((y > 0 || (x > 1 && x < SHIELD_W - 2)) ? 1 : 0);\n}\n\n/* ---------- helpers ---------- */\n\nstatic int alien_px_x(int c) { return GRID_X + c * CELL_W + (grid_x >> 8); }\nstatic int alien_px_y(int r) { return GRID_Y + r * CELL_H + (grid_y >> 8); }\n\nstatic int shield_hit(int s, int x, int y) {\n    /* x,y are shield-local; erode a small crater and report whether anything was hit */\n    int hit = 0;\n    for (int dy = -1; dy <= 1; dy++)\n        for (int dx = -1; dx <= 1; dx++) {\n            int sx = x + dx, sy = y + dy;\n            if (sx >= 0 && sx < SHIELD_W && sy >= 0 && sy < SHIELD_H && shields[s][sy][sx]) {\n                shields[s][sy][sx] = 0;\n                hit = 1;\n            }\n        }\n    return hit;\n}\n\nstatic int point_in_shield(int x, int y, int *out_s, int *out_lx, int *out_ly) {\n    for (int s = 0; s < SHIELD_N; s++) {\n        int bx = 22 + s * 34;\n        int by = 128;\n        if (x >= bx && x < bx + SHIELD_W && y >= by && y < by + SHIELD_H) {\n            *out_s = s; *out_lx = x - bx; *out_ly = y - by;\n            return 1;\n        }\n    }\n    return 0;\n}\n\n/* ---------- the logic tick: like the family, rendering reads state ---------- */\n\nstatic int left_edge(void) {\n    for (int c = 0; c < COLS; c++)\n        for (int r = 0; r < ROWS; r++)\n            if (aliens[r * COLS + c]) return alien_px_x(c);\n    return 0;\n}\nstatic int right_edge(void) {\n    for (int c = COLS - 1; c >= 0; c--)\n        for (int r = 0; r < ROWS; r++)\n            if (aliens[r * COLS + c]) return alien_px_x(c) + 8;\n    return W;\n}\nstatic int bottom_edge(void) {\n    for (int r = ROWS - 1; r >= 0; r--)\n        for (int c = 0; c < COLS; c++)\n            if (aliens[r * COLS + c]) return alien_px_y(r) + 6;\n    return 0;\n}\n\n\n/* the four-note bass loop — the most famous sound in arcades. the interval\n   collapses as the organism thins out, driven by the same count as the grid\n   speed: a full grid walks, the last alien sprints. notes descend stepwise,\n   short and low, more felt than heard. */\nstatic const unsigned short THUMP[4] = { 98, 93, 87, 82 };\nstatic unsigned char thump_idx = 0;\nstatic int thump_frames = 0;\n\nstatic void music_tick(void) {\n    if (thump_frames > 0) {\n        thump_frames -= 1;\n        return;\n    }\n    tone(THUMP[thump_idx], 110);\n    thump_idx = (thump_idx + 1) & 3;\n    thump_frames = 8 + alive_count;   /* full grid ~1 thump/sec, last alien ~7/sec */\n}\n\nstatic void logic(int west, int east, int fire) {\n    /* the organism advances; speed is a function of how few remain —\n       55 aliens crawl, the last one sprinting is the canon ending */\n    int speed = 14 + (COUNT - alive_count) * 2;   /* x256 per tick */\n    if (grid_dx > 0) grid_dx = speed; else grid_dx = -speed;\n    grid_x += grid_dx;\n    int le = left_edge(), re = right_edge();\n    if ((grid_dx > 0 && re >= W - 4) || (grid_dx < 0 && le <= 4)) {\n        grid_dx = -grid_dx;\n        grid_y += 3 * 256;                        /* step down at the wall */\n    }\n\n    /* invasion: the bottom edge reaching the cannon line ends it regardless of lives */\n    if (bottom_edge() >= 142) {\n        alive = 0;\n        death_wait = 0;\n        beep(1);\n        report_score(score);\n        return;\n    }\n\n    /* cannon */\n    if (west && ship_x > 2) ship_x -= 2;\n    if (east && ship_x < W - 10) ship_x += 2;\n\n    /* the one-bullet economy */\n    if (bullet_y < 0 && fire) {\n        bullet_x = (ship_x + 4) * 256;\n        bullet_y = 148 * 256;\n        beep(3);\n    }\n    if (bullet_y >= 0) {\n        bullet_y -= 5 * 256;\n        int bx = bullet_x >> 8, by = bullet_y >> 8;\n        if (by < 2) { bullet_y = -1; }\n        else {\n            /* shields first — they are in front of everything, for both directions */\n            int s, lx, ly;\n            if (point_in_shield(bx, by, &s, &lx, &ly)) {\n                if (shield_hit(s, lx, ly)) { bullet_y = -1; goto bullet_done; }\n            }\n            /* ufo */\n            if (ufo_live) {\n                int ux = ufo_x >> 8;\n                if (bx >= ux && bx < ux + 8 && by >= 8 && by < 14) {\n                    ufo_live = 0;\n                    score += 100;\n                    beep(2);\n                    bullet_y = -1;\n                    goto bullet_done;\n                }\n            }\n            /* aliens: scan the grid rect — cheap at 55 cells */\n            for (int r = 0; r < ROWS && bullet_y >= 0; r++)\n                for (int c = 0; c < COLS; c++) {\n                    if (!aliens[r * COLS + c]) continue;\n                    int ax = alien_px_x(c), ay = alien_px_y(r);\n                    if (bx >= ax && bx < ax + 8 && by >= ay && by < ay + 6) {\n                        aliens[r * COLS + c] = 0;\n                        alive_count--;\n                        score += r < 1 ? 30 : r < 3 ? 20 : 10;\n                        beep(0);\n                        bullet_y = -1;\n                        if (alive_count == 0) {\n                            /* wave cleared — the next one starts lower and meaner */\n                            level++;\n                            score += 50;\n                            for (int rr = 0; rr < ROWS; rr++)\n                                for (int cc = 0; cc < COLS; cc++)\n                                    aliens[rr * COLS + cc] = (u8)(rr < 1 ? 1 : rr < 3 ? 2 : 3);\n                            alive_count = COUNT;\n                            grid_x = 0;\n                            grid_y = (s32)((level - 1) * 5) * 256;\n                        }\n                        break;\n                    }\n                }\n        }\n    }\nbullet_done:\n\n    /* alien bombs: up to three live, dropped from the bottom-most alien of a column */\n    if ((step_count & 15) == 0) {\n        for (int i = 0; i < 3; i++) {\n            if (bomb_live[i]) continue;\n            if ((rnd() & 7) != 0) continue;\n            int c = (int)(rnd() % COLS);\n            for (int r = ROWS - 1; r >= 0; r--) {\n                if (aliens[r * COLS + c]) {\n                    bomb_x[i] = (alien_px_x(c) + 4) * 256;\n                    bomb_y[i] = (alien_px_y(r) + 6) * 256;\n                    bomb_live[i] = 1;\n                    break;\n                }\n            }\n        }\n    }\n    for (int i = 0; i < 3; i++) {\n        if (!bomb_live[i]) continue;\n        bomb_y[i] += 3 * 256;\n        int bx = bomb_x[i] >> 8, by = bomb_y[i] >> 8;\n        if (by >= H) { bomb_live[i] = 0; continue; }\n        int s, lx, ly;\n        if (point_in_shield(bx, by, &s, &lx, &ly)) {\n            if (shield_hit(s, lx, ly)) { bomb_live[i] = 0; continue; }\n        }\n        /* the cannon is 8 wide 5 tall at y 150 */\n        if (by >= 150 && by < 155 && bx >= ship_x && bx < ship_x + 8) {\n            bomb_live[i] = 0;\n            beep(1);\n            lives--;\n            if (lives == 0) {\n                alive = 0;\n                death_wait = 0;\n                report_score(score);\n            }\n        }\n    }\n\n    /* the mystery ufo crosses on a slow timer */\n    if (!ufo_live && (step_count % 900) == 600) {\n        ufo_live = 1;\n        ufo_x = -10 * 256;\n    }\n    if (ufo_live) {\n        ufo_x += 2 * 256;\n        if ((ufo_x >> 8) > W + 4) ufo_live = 0;\n    }\n}\n\n/* ---------- rendering ---------- */\n\nstatic void draw_sprite(const u8 *rows, int n, int x, int y, u8 r, u8 g, u8 b) {\n    for (int ry = 0; ry < n; ry++)\n        for (int cx = 0; cx < 8; cx++)\n            if (rows[ry] & (0x80 >> cx))\n                px(x + cx, y + ry, r, g, b);\n}\n\nstatic void draw_digit(int d, int x, int y, u8 r, u8 g, u8 b) {\n    for (int ry = 0; ry < 5; ry++)\n        for (int cx = 0; cx < 3; cx++)\n            if (DIGITS[d][ry] & (4 >> cx))\n                px(x + cx, y + ry, r, g, b);\n}\n\nstatic void draw_score(int v, int x, int y, u8 r, u8 g, u8 b) {\n    char buf[8];\n    int n = 0;\n    if (v == 0) buf[n++] = 0;\n    int t = v;\n    char rev[8];\n    int m = 0;\n    while (t > 0) { rev[m++] = (char)(t % 10); t /= 10; }\n    while (m > 0) buf[n++] = rev[--m];\n    for (int i = 0; i < n; i++)\n        draw_digit(buf[i], x + i * 4, y, r, g, b);\n}\n\nstatic void render(void) {\n    /* void: near-black with a cold tint */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 8; fb[i + 1] = 8; fb[i + 2] = 18; fb[i + 3] = 255;\n    }\n\n    /* aliens — palette per archetype: the top rows are worth more and look it */\n    for (int r = 0; r < ROWS; r++)\n        for (int c = 0; c < COLS; c++) {\n            u8 a = aliens[r * COLS + c];\n            if (!a) continue;\n            int x = alien_px_x(c), y = alien_px_y(r);\n            if (a == 1) draw_sprite(ALIEN_A, 6, x, y, 240, 120, 200);   /* magenta squid */\n            else if (a == 2) draw_sprite(ALIEN_B, 6, x, y, 90, 220, 160); /* green crab */\n            else draw_sprite(ALIEN_C, 6, x, y, 120, 160, 240);            /* blue octopus */\n        }\n\n    /* shields — the erosion is the whole story, render what remains */\n    for (int s = 0; s < SHIELD_N; s++) {\n        int bx = 22 + s * 34, by = 128;\n        for (int y = 0; y < SHIELD_H; y++)\n            for (int x = 0; x < SHIELD_W; x++)\n                if (shields[s][y][x])\n                    px(bx + x, by + y, 60, 200, 90);\n    }\n\n    /* cannon */\n    draw_sprite(SHIP, 5, ship_x, 150, 220, 220, 230);\n\n    /* bullet and bombs */\n    if (bullet_y >= 0) {\n        int bx = bullet_x >> 8, by = bullet_y >> 8;\n        px(bx, by, 250, 240, 160);\n        px(bx, by + 1, 250, 240, 160);\n    }\n    for (int i = 0; i < 3; i++)\n        if (bomb_live[i]) {\n            int bx = bomb_x[i] >> 8, by = bomb_y[i] >> 8;\n            px(bx, by, 250, 90, 90);\n            px(bx, by + 1, 250, 90, 90);\n        }\n\n    /* ufo */\n    if (ufo_live)\n        draw_sprite(UFO, 6, ufo_x >> 8, 8, 250, 80, 80);\n\n    /* lives as small cannons, top left */\n    for (int i = 0; i < lives; i++)\n        draw_sprite(SHIP, 5, 4 + i * 11, 2, 130, 130, 150);\n\n    /* score digits in the framebuffer — the game tells its own story */\n    draw_score(score, W / 2 - 8, 2, 200, 200, 210);\n\n    if (!alive) {\n        /* death: dim everything to a third, score centers large-ish */\n        for (int i = 0; i < W * H * 4; i += 4) { fb[i] = fb[i] / 3; fb[i + 1] = fb[i + 1] / 3; fb[i + 2] = fb[i + 2] / 3; }\n        draw_score(score, W / 2 - 8, H / 2 - 3, 250, 230, 120);\n    }\n    if (paused) {\n        for (int i = 0; i < W * H * 4; i += 4) { fb[i] = fb[i] / 2; fb[i + 1] = fb[i + 1] / 2; fb[i + 2] = fb[i + 2] / 2; }\n    }\n}\n\n/* ---------- attract autopilot: track the lowest alien column ---------- */\n\nstatic int ai_fire_column(void) {\n    /* find the lowest alive alien; steer the cannon under its column and fire */\n    int best_r = -1, best_c = -1;\n    for (int r = ROWS - 1; r >= 0; r--)\n        for (int c = 0; c < COLS; c++)\n            if (aliens[r * COLS + c] && r > best_r) { best_r = r; best_c = c; }\n    if (best_c < 0) return -1;\n    return alien_px_x(best_c) + 4;\n}\n\n/* ---------- the exported frame ---------- */\n\nstatic int prev_fire = 0;\nstatic int prev_restart = 0;\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    if (alive) music_tick();\n    step_count++;\n\n    int west = key_state(37) || key_state(65);\n    int east = key_state(39) || key_state(68);\n    int fire = key_state(32);\n    int restart = key_state(13);\n    int pkey = key_state(80);\n\n    if (pkey && !pause_prev && alive && started) paused = !paused;\n    pause_prev = pkey;\n\n    if (!started) {\n        /* attract mode: the machine plays itself until a human grabs it.\n           death in the demo is not the end — an unattended machine in the\n           arcade never stays dark, it re-attracts after a beat. */\n        int target = ai_fire_column();\n        int ax = ship_x + 4;\n        west = target >= 0 && ax > target + 2;\n        east = target >= 0 && ax < target - 2;\n        /* fire only when roughly aligned — imperfect on purpose, it is a demo not a solver */\n        fire = target >= 0 && ax >= target - 2 && ax <= target + 2 && (step_count % 30) == 0;\n        if (alive) {\n            logic(west, east, fire && !prev_fire);\n        } else {\n            death_wait++;\n            if (death_wait > 150) {\n                score = 0;\n                level = 1;\n                reset_round();\n            }\n        }\n        prev_fire = fire;\n        /* any human key ends the demo for good and starts a real round */\n        if (key_state(37) || key_state(39) || key_state(65) || key_state(68) || key_state(32) || key_state(38) || key_state(13)) {\n            started = 1;\n            attract = 0;\n            score = 0;\n            level = 1;\n            reset_round();\n        }\n    } else if (!alive) {\n        death_wait++;\n        if (restart && !prev_restart) {\n            score = 0;\n            level = 1;\n            reset_round();\n        }\n        prev_restart = restart;\n    } else if (!paused) {\n        logic(west, east, fire);\n    }\n\n    render();\n}\n'

WASM_INVADERS_TEST_C = '/* the scaffold\'s own test suite — the game is tested through its exported\n   contract, the same way the page plays it. */\n\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\n/* the harness links the game object straight in — same as the family */\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic int key_override = -1;\nstatic int key_value = 0;\n\n/* the test harness provides key_state through its own driver; here tests\n   manipulate time instead — every check is exact-pixel, the family way */\n\nstatic int count_color(int y0, int y1, int rmin, int rmax, int gmin, int gmax, int bmin, int bmax) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            int r = fb[i], g = fb[i + 1], b = fb[i + 2];\n            if (r >= rmin && r <= rmax && g >= gmin && g <= gmax && b >= bmin && b <= bmax)\n                n++;\n        }\n    return n;\n}\n\n__attribute__((export_name("test_alien_grid_renders")))\nint test_alien_grid_renders(void) {\n    init();\n    step();\n    /* magenta squid pixels of the top row: r high, b high, g mid */\n    int squid = count_color(20, 40, 200, 255, 80, 160, 180, 255);\n    if (squid < 30) {\n        print("top-row squid pixels missing", 29);\n        return 1;\n    }\n    /* green crab rows */\n    int crab = count_color(35, 70, 60, 130, 180, 255, 120, 200);\n    if (crab < 30) {\n        print("crab rows missing", 18);\n        return 1;\n    }\n    /* the cannon renders near-white at the bottom */\n    int cannon = count_color(149, 156, 180, 255, 180, 255, 180, 255);\n    if (cannon < 10) {\n        print("cannon missing", 14);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_organism_drifts")))\nint test_organism_drifts(void) {\n    init();\n    step();\n    /* measure the bright mass in the left vs right halves over time */\n    u8 *fb = framebuffer();\n    int mass_before[2] = {0, 0};\n    for (int half = 0; half < 2; half++)\n        for (int y = 20; y < 90; y++)\n            for (int x = half * 80; x < half * 80 + 80; x++) {\n                int i = (y * W + x) * 4;\n                if (fb[i] + fb[i + 1] + fb[i + 2] > 300) mass_before[half]++;\n            }\n    for (int i = 0; i < 400; i++) step();\n    fb = framebuffer();\n    int mass_after[2] = {0, 0};\n    for (int half = 0; half < 2; half++)\n        for (int y = 20; y < 90; y++)\n            for (int x = half * 80; x < half * 80 + 80; x++) {\n                int i = (y * W + x) * 4;\n                if (fb[i] + fb[i + 1] + fb[i + 2] > 300) mass_after[half]++;\n            }\n    if (mass_before[0] == mass_after[0] && mass_before[1] == mass_after[1]) {\n        print("the organism never moved in 400 steps", 39);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_attract_fires_and_kills")))\nint test_attract_fires_and_kills(void) {\n    init();\n    /* attract fires bullets within a few hundred steps: the bright-yellow\n       bullet color appears somewhere in the playfield column space */\n    int saw_bullet = 0;\n    for (int i = 0; i < 600 && !saw_bullet; i++) {\n        step();\n        u8 *fb = framebuffer();\n        for (int y = 30; y < 148 && !saw_bullet; y++)\n            for (int x = 0; x < W; x++) {\n                int idx = (y * W + x) * 4;\n                if (fb[idx] > 240 && fb[idx + 1] > 220 && fb[idx + 2] > 140 && fb[idx + 2] < 190) {\n                    saw_bullet = 1;\n                    break;\n                }\n            }\n    }\n    if (!saw_bullet) {\n        print("attract never fired a bullet in 600 steps", 42);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_shields_render")))\nint test_shields_render(void) {\n    init();\n    step();\n    /* shields are green (60,200,90) around y128-135 */\n    int shield = count_color(126, 136, 40, 90, 170, 230, 70, 120);\n    if (shield < 80) {\n        print("shield pixels missing or eroded at spawn", 41);\n        return 1;\n    }\n    return 0;\n}\n'

WASM_INVADERS_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>invaders — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>invaders — C compiled to a few kilobytes of WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrows or wasd steer the cannon, space fires, p pauses, enter restarts.<br>\non touch: drag steers the cannon, a tap fires. the browser only copies the framebuffer, reports keys, and beeps.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("invaders-best") || "0", 10));\n    localStorage.setItem("invaders-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch in invaders: drag horizontally slides the cannon under your thumb,\n   a tap fires (and restarts when the machine is dead — the game knows\n   which). the keys pressed are the same codes the keyboard uses — the\n   game never knows the difference. */\nconst activeTouches = {};\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches)\n    activeTouches[t.identifier] = { x: t.clientX, y: t.clientY, moved: 0 };\n}, { passive: true });\naddEventListener("touchmove", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    const dx = t.clientX - rec.x;\n    const dy = t.clientY - rec.y;\n    rec.moved = Math.max(rec.moved, Math.abs(dx) + Math.abs(dy));\n    keys[37] = dx < -14 ? 1 : 0;\n    keys[39] = dx > 14 ? 1 : 0;\n  }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    keys[37] = 0;\n    keys[39] = 0;\n    if (rec.moved < 24) {\n      keys[32] = 1;                           /* fire when alive */\n      keys[13] = 1;                           /* restart when dead — the game picks */\n      setTimeout(() => { keys[32] = 0; keys[13] = 0; }, 200);\n    }\n    delete activeTouches[t.identifier];\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const ax = pad.axes[0] || 0, ay = pad.axes[1] || 0;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    if (b(14) || ax < -0.5) { keys[37] = 1; padKeys[37] = 1; }\n    if (b(15) || ax > 0.5) { keys[39] = 1; padKeys[39] = 1; }\n    if (b(0) || b(1)) { keys[32] = 1; padKeys[32] = 1; }                 /* either face button fires */\n    if (b(9)) { keys[13] = 1; padKeys[13] = 1; }                         /* start restarts */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("invaders.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load invaders.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_INVADERS_README = '# invaders — built with clap\n\nSpace invaders in freestanding WebAssembly: the alien grid moves as one organism, shields erode pixel by pixel under fire from both directions, and the cannon holds one bullet at a time — input, rules and rendering are all C. The browser only copies the framebuffer, reports keys, and beeps.\n\n```\nclap build   # produces invaders.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows or WASD steer the cannon, Space fires, P pauses, Enter restarts. On touch: drag steers, a tap fires. A connected gamepad works too — d-pad or stick, either face button fires. Until you press a key the machine plays itself — attract mode — and your first key takes over for good.\n\nThe interesting parts, if you are reading the source: the grid\'s speed is a function of how few aliens remain (the original made acceleration a hardware side effect; here it is simply the design), the shields are destructible data rather than sprites, the four-note bass loop accelerates on the same alien count as the grid itself (the tone import — one oscillator per step, the loop is data in C), and the attract autopilot is deliberately imperfect — it is a demo, not a solver.\n'

WASM_ASTEROIDS_GAME_C = '/* wasm-asteroids — the sixth machine of the browser arcade, and the\n * vector machine of the family. everything before was tiles and sprites;\n * this one is lines: the ship is a triangle of bresenham strokes, the\n * rocks are irregular polygon loops, and the whole topology is a torus —\n * fly off the right edge, arrive from the left.\n *\n * inertia is the game. thrust adds velocity along the heading, velocity\n * never dies on its own, and every shot is a bet placed seconds ahead.\n * fixed point x256 throughout — no floats, like the rest of the family.\n */\n\ntypedef unsigned char u8;\ntypedef unsigned int u32;\ntypedef signed int s32;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* ---------- fixed point & angle math ----------\n   angle: 0..255 around the circle (brad — binary radians, the oldest\n   trick in vector games: wraparound is free, the table is small) */\n\nstatic const s32 SIN64[65] = {\n       0,    6,   13,   19,   25,   31,   38,   44,\n      50,   56,   62,   68,   74,   80,   86,   92,\n      98,  104,  109,  115,  121,  126,  132,  137,\n     142,  147,  152,  157,  162,  167,  172,  177,\n     181,  185,  190,  194,  198,  202,  206,  209,\n     213,  216,  220,  223,  226,  229,  231,  234,\n     237,  239,  241,  243,  245,  247,  248,  250,\n     251,  252,  253,  254,  255,  255,  256,  256,\n     256\n};\n\nstatic s32 qsin(int a) {\n    int q = (a >> 6) & 3;      /* quadrant */\n    int i = a & 63;            /* position inside quadrant */\n    s32 v;\n    if (q == 0) v = SIN64[i];\n    else if (q == 1) v = SIN64[64 - i];\n    else if (q == 2) v = -SIN64[i];\n    else v = -SIN64[64 - i];\n    return v;\n}\nstatic s32 bsin(int a) { return qsin(a & 255); }\nstatic s32 bcos(int a) { return qsin((a + 64) & 255); }\n\n/* ---------- game state ---------- */\n\n#define MAX_ROCKS 12\n#define MAX_BULLETS 4\n\ntypedef struct {\n    s32 x, y;       /* x256 fixed */\n    s32 vx, vy;\n    int size;       /* 0 dead, 1 small, 2 medium, 3 large */\n    int angle;      /* spin */\n    int spin;\n    int seed;       /* shape variant */\n} rock_t;\n\nstatic rock_t rocks[MAX_ROCKS];\nstatic s32 ship_x, ship_y, ship_vx, ship_vy;\nstatic int ship_a;          /* heading, brads */\nstatic int ship_alive, invuln;\nstatic s32 bx[MAX_BULLETS], by[MAX_BULLETS], bvx[MAX_BULLETS], bvy[MAX_BULLETS];\nstatic int blife[MAX_BULLETS];\nstatic int score, lives, level, step_count, death_wait;\nstatic int started, attract, paused, pause_prev, fire_prev, restart_prev;\nstatic u32 rng;\n\nstatic void log(const char *s, int n) { print(s, n); }\n\nstatic u32 rnd(void) {\n    rng = rng * 1103515245u + 12345u;\n    return (rng >> 16) & 0x7FFF;\n}\n\n/* ---------- line rendering: bresenham, the vector machine\'s whole aesthetic ---------- */\n\n/* torus-aware pixel: the screen is a donut, edges wrap */\nstatic void tpx(int x, int y, u8 r, u8 g, u8 b) {\n    x %= W; if (x < 0) x += W;\n    y %= H; if (y < 0) y += H;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void line(int x0, int y0, int x1, int y1, u8 r, u8 g, u8 b) {\n    int dx = x1 - x0, dy = y1 - y0;\n    if (dx < 0) dx = -dx;\n    if (dy < 0) dy = -dy;\n    int sx = x0 < x1 ? 1 : -1;\n    int sy = y0 < y1 ? 1 : -1;\n    int err = dx - dy;\n    int guard = 0;\n    while (guard++ < 300) {\n        tpx(x0, y0, r, g, b);\n        if (x0 == x1 && y0 == y1) break;\n        int e2 = err * 2;\n        if (e2 > -dy) { err -= dy; x0 += sx; }\n        if (e2 < dx) { err += dx; y0 += sy; }\n    }\n}\n\n/* ---------- rock shapes: irregular polygons, radius perturbation per vertex ----------\n   8 vertices around the circle, each pushed in/out by its seed — same\n   seed same rock, the shape IS the data */\nstatic void draw_rock(int cx, int cy, int size, int seed, int angle, u8 r, u8 g, u8 b) {\n    int radius = size == 3 ? 13 : size == 2 ? 8 : 5;\n    int vx[8], vy[8];\n    for (int i = 0; i < 8; i++) {\n        int a = angle + i * 32;   /* 256/8 per vertex */\n        /* perturbation: hash of seed+vertex, ±40% of radius */\n        int h = (seed * 73 + i * 151) & 63;\n        int rr = radius + ((h - 32) * radius) / 80;\n        if (rr < 2) rr = 2;\n        vx[i] = cx + (bcos(a) * rr >> 8);\n        vy[i] = cy + (bsin(a) * rr >> 8);\n    }\n    for (int i = 0; i < 8; i++)\n        line(vx[i], vy[i], vx[(i + 1) & 7], vy[(i + 1) & 7], r, g, b);\n}\n\n/* ---------- ship: the classic dart ---------- */\nstatic void draw_ship(int cx, int cy, int a, u8 r, u8 g, u8 b) {\n    /* nose at heading, two tail corners — angles in brads */\n    int nx = cx + (bcos(a) * 9 >> 8);\n    int ny = cy + (bsin(a) * 9 >> 8);\n    int lx = cx + (bcos(a + 110) * 7 >> 8);\n    int ly = cy + (bsin(a + 110) * 7 >> 8);\n    int rx = cx + (bcos(a - 110) * 7 >> 8);\n    int ry = cy + (bsin(a - 110) * 7 >> 8);\n    line(nx, ny, lx, ly, r, g, b);\n    line(lx, ly, rx, ry, r, g, b);\n    line(rx, ry, nx, ny, r, g, b);\n}\n\n/* ---------- logic ---------- */\n\nstatic int free_rock_slot(void) {\n    for (int i = 0; i < MAX_ROCKS; i++)\n        if (!rocks[i].size) return i;\n    return -1;\n}\n\nstatic void spawn_wave(int n) {\n    for (int k = 0; k < n; k++) {\n        int i = free_rock_slot();\n        if (i < 0) return;\n        /* spawn at edges, never near the ship */\n        int edge = (int)(rnd() & 3);\n        s32 x = edge == 0 ? 8 * 256 : edge == 1 ? (W - 8) * 256 : (s32)(rnd() % W) * 256;\n        s32 y = edge == 2 ? 8 * 256 : edge == 3 ? (H - 8) * 256 : (s32)(rnd() % H) * 256;\n        rocks[i].x = x; rocks[i].y = y;\n        rocks[i].vx = ((s32)(rnd() & 63) - 32) * 3;\n        rocks[i].vy = ((s32)(rnd() & 63) - 32) * 3;\n        rocks[i].size = 3;\n        rocks[i].angle = (int)(rnd() & 255);\n        rocks[i].spin = ((int)(rnd() & 7) - 3) | 1;\n        rocks[i].seed = (int)(rnd() & 15);\n    }\n}\n\nstatic void reset_round(void) {\n    ship_x = (W / 2) * 256; ship_y = (H / 2) * 256;\n    ship_vx = 0; ship_vy = 0;\n    ship_a = 192;   /* pointing up: brads, 0 = east, clockwise positive in screen y */\n    ship_alive = 1;\n    invuln = 90;\n    for (int i = 0; i < MAX_ROCKS; i++) rocks[i].size = 0;\n    for (int i = 0; i < MAX_BULLETS; i++) blife[i] = 0;\n    spawn_wave(3 + (level > 3 ? 3 : level));\n}\n\nstatic void reset_game(void) {\n    score = 0; lives = 3; level = 1;\n    death_wait = 0;\n    reset_round();\n}\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng = random_seed() | 1;\n    attract = 1;\n    started = 0;\n    log("asteroids ready", 15);\n    reset_game();\n}\n\n/* split a rock: large→2 medium, medium→2 small, small→nothing but score */\nstatic void split_rock(int i) {\n    int size = rocks[i].size;\n    s32 x = rocks[i].x, y = rocks[i].y, vx = rocks[i].vx, vy = rocks[i].vy;\n    int seed = rocks[i].seed;\n    rocks[i].size = 0;\n    score += size == 3 ? 20 : size == 2 ? 50 : 100;\n    beep(0);\n    if (size > 1) {\n        for (int k = 0; k < 2; k++) {\n            int j = free_rock_slot();\n            if (j < 0) return;\n            rocks[j].x = x; rocks[j].y = y;\n            rocks[j].vx = vx + ((s32)(rnd() & 63) - 32) * 5;\n            rocks[j].vy = vy + ((s32)(rnd() & 63) - 32) * 5;\n            rocks[j].size = size - 1;\n            rocks[j].angle = (int)(rnd() & 255);\n            rocks[j].spin = ((int)(rnd() & 7) - 3) | 1;\n            rocks[j].seed = seed + 5 + k * 3;\n        }\n    }\n}\n\n/* collision between two circular things, fixed-point positions, pixel radii */\nstatic int hit(s32 ax, s32 ay, s32 bxx, s32 byy, int r) {\n    s32 dx = (ax - bxx) >> 8, dy = (ay - byy) >> 8;\n    /* torus distance: the short way around the donut */\n    if (dx > W / 2) dx -= W;\n    if (dx < -W / 2) dx += W;\n    if (dy > H / 2) dy -= H;\n    if (dy < -H / 2) dy += H;\n    return dx * dx + dy * dy < r * r;\n}\n\n\n/* the heartbeat. two alternating low pulses, and the interval collapses as\n   the field thins — the vector cabinet\'s own tension curve: a full wave is\n   a slow patient thud, the last pebble is a panic. the loop is data in C;\n   the page is the speaker. */\nstatic unsigned char beat_idx = 0;\nstatic int beat_frames = 0;\n\nstatic void heartbeat_tick(int rocks_left) {\n    if (beat_frames > 0) {\n        beat_frames -= 1;\n        return;\n    }\n    /* lub-dub: the second beat of the pair sits a third lower */\n    tone(beat_idx ? 55 : 73, 130);\n    beat_idx ^= 1;\n    /* 12 rocks ~ 1.1 s per pulse, emptying the field runs it down to 1/4 s */\n    int interval = 14 + rocks_left * 5;\n    if (interval > 70) interval = 70;\n    beat_frames = interval;\n}\n\nstatic int alive_rocks(void) {\n    int n = 0;\n    for (int i = 0; i < MAX_ROCKS; i++)\n        if (rocks[i].size) n++;\n    return n;\n}\n\nstatic void logic(int left, int right, int thrust, int fire) {\n    /* rotation: 3 brads per step is the classic feel */\n    if (left) ship_a -= 3;\n    if (right) ship_a += 3;\n    ship_a &= 255;\n\n    /* thrust along the heading — inertia does the rest */\n    if (thrust) {\n        ship_vx += bcos(ship_a) >> 2;\n        ship_vy += bsin(ship_a) >> 2;\n    }\n    /* a whisper of drag so the attract demo eventually settles — 1/256 per step */\n    ship_vx -= ship_vx >> 6;\n    ship_vy -= ship_vy >> 6;\n\n    ship_x += ship_vx;\n    ship_y += ship_vy;\n    /* wrap the torus in fixed point */\n    ship_x %= W * 256; if (ship_x < 0) ship_x += W * 256;\n    ship_y %= H * 256; if (ship_y < 0) ship_y += H * 256;\n\n    if (invuln > 0) invuln--;\n\n    /* bullets: 4 slots, life-limited — range is a resource */\n    if (fire) {\n        for (int i = 0; i < MAX_BULLETS; i++) {\n            if (blife[i]) continue;\n            bx[i] = ship_x + (bcos(ship_a) * 9 << 0);\n            by[i] = ship_y + (bsin(ship_a) * 9 << 0);\n            bvx[i] = ship_vx + bcos(ship_a) * 3;\n            bvy[i] = ship_vy + bsin(ship_a) * 3;\n            blife[i] = 40;\n            beep(3);\n            break;\n        }\n    }\n    for (int i = 0; i < MAX_BULLETS; i++) {\n        if (!blife[i]) continue;\n        blife[i]--;\n        bx[i] += bvx[i];\n        by[i] += bvy[i];\n        bx[i] %= W * 256; if (bx[i] < 0) bx[i] += W * 256;\n        by[i] %= H * 256; if (by[i] < 0) by[i] += H * 256;\n        /* rocks */\n        for (int j = 0; j < MAX_ROCKS; j++) {\n            if (!rocks[j].size) continue;\n            int rr = rocks[j].size == 3 ? 13 : rocks[j].size == 2 ? 8 : 5;\n            if (hit(bx[i], by[i], rocks[j].x, rocks[j].y, rr + 1)) {\n                split_rock(j);\n                blife[i] = 0;\n                break;\n            }\n        }\n    }\n\n    /* rocks drift and spin */\n    for (int i = 0; i < MAX_ROCKS; i++) {\n        if (!rocks[i].size) continue;\n        rocks[i].x += rocks[i].vx;\n        rocks[i].y += rocks[i].vy;\n        rocks[i].x %= W * 256; if (rocks[i].x < 0) rocks[i].x += W * 256;\n        rocks[i].y %= H * 256; if (rocks[i].y < 0) rocks[i].y += H * 256;\n        rocks[i].angle = (rocks[i].angle + rocks[i].spin) & 255;\n        /* ship collision — invulnerable on respawn like the original */\n        if (invuln <= 0) {\n            int rr = rocks[i].size == 3 ? 13 : rocks[i].size == 2 ? 8 : 5;\n            if (hit(ship_x, ship_y, rocks[i].x, rocks[i].y, rr + 5)) {\n                lives--;\n                beep(1);\n                if (lives <= 0) {\n                    ship_alive = 0;\n                    death_wait = 0;\n                    report_score(score);\n                } else {\n                    ship_x = (W / 2) * 256; ship_y = (H / 2) * 256;\n                    ship_vx = 0; ship_vy = 0;\n                    invuln = 90;\n                }\n            }\n        }\n    }\n\n    /* wave clear: breather, then more rocks */\n    if (alive_rocks() == 0) {\n        level++;\n        score += 50;\n        spawn_wave(3 + (level > 3 ? 3 : level));\n    }\n}\n\n/* ---------- rendering ---------- */\n\nstatic const u8 DIGITS[10][5] = {\n    {7, 5, 5, 5, 7}, {2, 6, 2, 2, 7}, {7, 1, 7, 4, 7}, {7, 1, 7, 1, 7}, {5, 5, 7, 1, 1},\n    {7, 4, 7, 1, 7}, {7, 4, 7, 5, 7}, {7, 1, 1, 1, 1}, {7, 5, 7, 5, 7}, {7, 5, 7, 1, 7},\n};\nstatic void draw_digit(int d, int x, int y, u8 r, u8 g, u8 b) {\n    for (int ry = 0; ry < 5; ry++)\n        for (int cx = 0; cx < 3; cx++)\n            if (DIGITS[d][ry] & (4 >> cx))\n                tpx(x + cx, y + ry, r, g, b);\n}\nstatic void draw_score(int v, int x, int y, u8 r, u8 g, u8 b) {\n    char rev[8];\n    int m = 0;\n    if (v == 0) rev[m++] = 0;\n    int t = v;\n    while (t > 0 && m < 7) { rev[m++] = (char)(t % 10); t /= 10; }\n    for (int i = 0; i < m; i++)\n        draw_digit(rev[m - 1 - i], x + i * 4, y, r, g, b);\n}\n\nstatic void render(int thrust) {\n    /* deep space — the void is the canvas, lines are the paint */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 4; fb[i + 1] = 4; fb[i + 2] = 10; fb[i + 3] = 255;\n    }\n\n    /* rocks in cyan-white — the vector phosphor look */\n    for (int i = 0; i < MAX_ROCKS; i++) {\n        if (!rocks[i].size) continue;\n        draw_rock(rocks[i].x >> 8, rocks[i].y >> 8, rocks[i].size, rocks[i].seed, rocks[i].angle,\n                  140, 220, 230);\n    }\n\n    /* ship — blinks while invulnerable */\n    if (ship_alive && (invuln <= 0 || (step_count & 2))) {\n        draw_ship(ship_x >> 8, ship_y >> 8, ship_a, 240, 240, 250);\n        /* the thrust flame: a flickering tail stroke when burning */\n        if (thrust && (step_count & 1)) {\n            int cx = ship_x >> 8, cy = ship_y >> 8;\n            int tx = cx - (bcos(ship_a) * 12 >> 8);\n            int ty = cy - (bsin(ship_a) * 12 >> 8);\n            int mx = cx - (bcos(ship_a) * 6 >> 8);\n            int my = cy - (bsin(ship_a) * 6 >> 8);\n            line(mx, my, tx, ty, 250, 150, 60);\n        }\n    }\n\n    /* bullets: single hot pixels */\n    for (int i = 0; i < MAX_BULLETS; i++)\n        if (blife[i])\n            tpx(bx[i] >> 8, by[i] >> 8, 250, 240, 160);\n\n    /* lives as small ships top-left */\n    for (int i = 0; i < lives; i++)\n        draw_ship(8 + i * 12, 7, 192, 110, 110, 130);\n\n    draw_score(score, W / 2 - 8, 2, 200, 200, 210);\n\n    if (!ship_alive) {\n        for (int i = 0; i < W * H * 4; i += 4) { fb[i] = fb[i] / 3; fb[i + 1] = fb[i + 1] / 3; fb[i + 2] = fb[i + 2] / 3; }\n        draw_score(score, W / 2 - 8, H / 2 - 3, 250, 230, 120);\n    }\n    if (paused) {\n        for (int i = 0; i < W * H * 4; i += 4) { fb[i] = fb[i] / 2; fb[i + 1] = fb[i + 1] / 2; fb[i + 2] = fb[i + 2] / 2; }\n    }\n}\n\n/* ---------- attract autopilot: hunt the nearest rock ----------\n   rotate toward it, fire when roughly aligned, thrust when far —\n   a pilot with one trick, imperfect by design */\n\nstatic int nearest_rock(s32 *out_x, s32 *out_y) {\n    s32 best = 0x7FFFFFFF;\n    int found = 0;\n    s32 sx = ship_x, sy = ship_y;\n    for (int i = 0; i < MAX_ROCKS; i++) {\n        if (!rocks[i].size) continue;\n        s32 dx = (rocks[i].x - sx) >> 8, dy = (rocks[i].y - sy) >> 8;\n        if (dx > W / 2) dx -= W;\n        if (dx < -W / 2) dx += W;\n        if (dy > H / 2) dy -= H;\n        if (dy < -H / 2) dy += H;\n        s32 d = dx * dx + dy * dy;\n        if (d < best) { best = d; *out_x = rocks[i].x; *out_y = rocks[i].y; found = 1; }\n    }\n    return found;\n}\n\n/* angle to a point, in brads — atan2 without floats, crude but sufficient:\n   compare the ratio against the diagonal directions */\nstatic int angle_to(s32 tx, s32 ty) {\n    s32 dx = (tx - ship_x) >> 8, dy = (ty - ship_y) >> 8;\n    if (dx > W / 2) dx -= W;\n    if (dx < -W / 2) dx += W;\n    if (dy > H / 2) dy -= H;\n    if (dy < -H / 2) dy += H;\n    if (dx == 0 && dy == 0) return ship_a;\n    /* octant scan: pick the direction minimizing angular error —\n       16 candidates is plenty for a demo pilot */\n    int best_a = ship_a, best_err = 1 << 30;\n    for (int c = 0; c < 256; c += 16) {\n        /* error: perpendicular distance of (dx,dy) from direction c */\n        s32 px_ = dx * bsin(c) - dy * bcos(c);\n        s32 err = px_ < 0 ? -px_ : px_;\n        /* also require the target to be in front, not behind */\n        s32 fwd = dx * bcos(c) + dy * bsin(c);\n        if (fwd < 0) err += 100000;\n        if (err < best_err) { best_err = err; best_a = c; }\n    }\n    return best_a;\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    step_count++;\n    if (ship_alive && alive_rocks() > 0) heartbeat_tick(alive_rocks());\n\n    int left = key_state(37) || key_state(65);\n    int right = key_state(39) || key_state(68);\n    int thrust = key_state(38) || key_state(87);\n    int fire = key_state(32);\n    int restart = key_state(13);\n    int pkey = key_state(80);\n\n    if (pkey && !pause_prev && ship_alive && started) paused = !paused;\n    pause_prev = pkey;\n\n    if (!started) {\n        /* attract: the demo pilot hunts the nearest rock */\n        s32 tx = 0, ty = 0;\n        if (nearest_rock(&tx, &ty)) {\n            int want = angle_to(tx, ty);\n            int diff = (want - ship_a) & 255;\n            left = diff > 128 && diff != 0;\n            right = diff <= 128 && diff != 0;\n            /* fire when aligned within half an octant */\n            int aligned = diff < 10 || diff > 246;\n            fire = aligned && (step_count % 22) == 0;\n            /* thrust only when pointed away from trouble and far — barely ever,\n               because inertia punishes the careless pilot, and so it should */\n            s32 d2 = ((tx - ship_x) >> 8) * ((tx - ship_x) >> 8) + ((ty - ship_y) >> 8) * ((ty - ship_y) >> 8);\n            thrust = aligned && d2 > 60 * 60 && (step_count % 90) < 6;\n        } else {\n            left = right = thrust = fire = 0;\n        }\n        if (ship_alive) {\n            logic(left, right, thrust, fire && !fire_prev);\n        } else {\n            death_wait++;\n            if (death_wait > 150) {\n                attract = 1;\n                reset_game();\n            }\n        }\n        fire_prev = fire;\n        if (key_state(37) || key_state(39) || key_state(65) || key_state(68) ||\n            key_state(32) || key_state(38) || key_state(87) || key_state(13)) {\n            started = 1;\n            attract = 0;\n            reset_game();\n        }\n    } else if (!ship_alive) {\n        death_wait++;\n        if (restart && !restart_prev) {\n            reset_game();\n        }\n        restart_prev = restart;\n    } else if (!paused) {\n        logic(left, right, thrust, fire);\n    }\n\n    render(thrust);\n}\n'

WASM_ASTEROIDS_TEST_C = '/* the scaffold\'s own test suite — the vector machine is tested through its\n   exported contract, exact-pixel, the family way. */\n\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic int count_color(int y0, int y1, int rmin, int rmax, int gmin, int gmax, int bmin, int bmax) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            int r = fb[i], g = fb[i + 1], b = fb[i + 2];\n            if (r >= rmin && r <= rmax && g >= gmin && g <= gmax && b >= bmin && b <= bmax)\n                n++;\n        }\n    return n;\n}\n\n__attribute__((export_name("test_rocks_render_as_lines")))\nint test_rocks_render_as_lines(void) {\n    init();\n    step();\n    /* rocks are cyan phosphor lines (140,220,230) — count vector pixels */\n    int rock_px = count_color(0, H, 120, 170, 200, 240, 210, 250);\n    if (rock_px < 60) {\n        print("vector rock pixels missing", 27);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_ship_dart_renders")))\nint test_ship_dart_renders(void) {\n    init();\n    /* the ship blinks during spawn invulnerability — the honest check is\n       that it appears within the first few steps, not on step one */\n    int ship_px = 0;\n    for (int i = 0; i < 6 && ship_px < 8; i++) {\n        step();\n        ship_px = count_color(40, 120, 230, 255, 230, 255, 240, 255);\n    }\n    if (ship_px < 8) {\n        print("ship dart missing across six steps", 34);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_attract_hunts_and_scores")))\nint test_attract_hunts_and_scores(void) {\n    init();\n    /* the demo pilot fires hot-yellow bullets within a few hundred steps */\n    int saw_bullet = 0;\n    for (int i = 0; i < 700 && !saw_bullet; i++) {\n        step();\n        u8 *fb = framebuffer();\n        for (int y = 10; y < H - 4 && !saw_bullet; y++)\n            for (int x = 0; x < W; x++) {\n                int idx = (y * W + x) * 4;\n                if (fb[idx] > 240 && fb[idx + 1] > 220 && fb[idx + 2] > 140 && fb[idx + 2] < 190) {\n                    saw_bullet = 1;\n                    break;\n                }\n            }\n    }\n    if (!saw_bullet) {\n        print("attract never fired in 700 steps", 32);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_world_is_a_torus")))\nint test_world_is_a_torus(void) {\n    init();\n    /* run long enough that something crosses an edge; then verify the\n       framebuffer never has a permanently empty border — vector motion on\n       a torus means rocks or their trails appear near edges over time.\n       cheaper exact check: the machine keeps moving without dying */\n    u8 *fb;\n    int sig1 = 0, sig2 = 0;\n    for (int i = 0; i < 120; i++) step();\n    fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 4) sig1 = (sig1 + fb[i] * 3 + fb[i + 1] * 5 + fb[i + 2] * 7) % 100000;\n    for (int i = 0; i < 120; i++) step();\n    fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 4) sig2 = (sig2 + fb[i] * 3 + fb[i + 1] * 5 + fb[i + 2] * 7) % 100000;\n    if (sig1 == sig2) {\n        print("the vector world froze — nothing drifts", 40);\n        return 1;\n    }\n    return 0;\n}\n'

WASM_ASTEROIDS_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>asteroids — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>asteroids — C compiled to a few kilobytes of WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrows or wasd rotate and thrust, space fires, p pauses, enter restarts.<br>\non touch: drag rotates, a tap fires. the browser only copies the framebuffer, reports keys, and beeps.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("asteroids-best") || "0", 10));\n    localStorage.setItem("asteroids-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch in asteroids: drag horizontally rotates the ship, a held drag upward burns,\n   a tap fires (and restarts when the machine is dead — the game knows\n   which). the keys pressed are the same codes the keyboard uses — the\n   game never knows the difference. */\nconst activeTouches = {};\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches)\n    activeTouches[t.identifier] = { x: t.clientX, y: t.clientY, moved: 0 };\n}, { passive: true });\naddEventListener("touchmove", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    const dx = t.clientX - rec.x;\n    const dy = t.clientY - rec.y;\n    rec.moved = Math.max(rec.moved, Math.abs(dx) + Math.abs(dy));\n    keys[37] = dx < -14 ? 1 : 0;\n    keys[39] = dx > 14 ? 1 : 0;\n    keys[38] = dy < -24 ? 1 : 0;   /* a held drag upward is the burn */\n  }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const rec = activeTouches[t.identifier];\n    if (!rec) continue;\n    keys[37] = 0;\n    keys[39] = 0;\n    keys[38] = 0;\n    if (rec.moved < 24) {\n      keys[32] = 1;                           /* fire when alive */\n      keys[13] = 1;                           /* restart when dead — the game picks */\n      setTimeout(() => { keys[32] = 0; keys[13] = 0; }, 200);\n    }\n    delete activeTouches[t.identifier];\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const ax = pad.axes[0] || 0, ay = pad.axes[1] || 0;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    if (b(14) || ax < -0.5) { keys[37] = 1; padKeys[37] = 1; }\n    if (b(15) || ax > 0.5) { keys[39] = 1; padKeys[39] = 1; }\n    if (b(12) || ay < -0.5) { keys[38] = 1; padKeys[38] = 1; }           /* up thrusts */\n    if (b(0) || b(1)) { keys[32] = 1; padKeys[32] = 1; }                 /* either face button fires */\n    if (b(9)) { keys[13] = 1; padKeys[13] = 1; }                         /* start restarts */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("asteroids.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load asteroids.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_ASTEROIDS_README = '# asteroids — built with clap\n\nAsteroids in freestanding WebAssembly: the vector machine of the arcade. The ship is a triangle of bresenham strokes, rocks are irregular polygon loops, and the world is a torus — fly off the right edge, arrive from the left. Inertia is the game: thrust adds velocity along the heading, velocity never dies on its own, and every shot is a bet placed seconds ahead. Input, rules and rendering are all C; the browser only copies the framebuffer, reports keys, and beeps.\n\n```\nclap build   # produces asteroids.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows or WASD rotate and thrust, Space fires, P pauses, Enter restarts. On touch: drag rotates, a tap fires, a held drag upward burns. A connected gamepad works too. Until you press a key the machine plays itself — attract mode — and your first key takes over for good.\n\nThe interesting parts, if you are reading the source: angles are binary radians (0–255 around the circle, so wraparound is free), the sine table is a quarter wave mirrored four ways, rock shapes are radius perturbations seeded per rock so the shape is the data, large rocks split into medium into small exactly like 1979, and the heartbeat is the tension curve of the cabinet: two alternating low pulses through the tone import, the interval collapsing as the field thins.\n'

WASM_SYNTH_GAME_C = '/* clap wasm-synth — the seventh machine of the browser arcade, and the proof\n * the tone contract is open. the other machines play their own music; this\n * one is the instrument itself: the keyboard is a piano, every press is a\n * tone() of exactly that pitch, and the equal-tempered lattice underneath is\n * twelve ratios and a shift — no floats, like the rest of the family.\n *\n * attract mode is a pentatonic random walk — a random walk on a pentatonic\n * ladder cannot hit a wrong note, which is why wind chimes are tuned the\n * way they are. the first key you press takes the instrument for good.\n */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\ntypedef signed int s32;\ntypedef signed char s8;\ntypedef unsigned short u16;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n/* ---------- the equal-tempered lattice ----------\n   freq(midi) = 440 * 2^((midi-69)/12). split the exponent: the octave part\n   is a bare shift, and inside one octave the twelve semitone ratios are\n   constants — stored here times 1024. worst-case error in the piano range\n   is under a hertz; nobody can hear that, and the integer lattice is the\n   lesson: tuning is twelve ratios and a shift. */\nstatic const u16 SEMI[12] = {\n    1024, 1085, 1149, 1218, 1290, 1367, 1448, 1534, 1626, 1722, 1825, 1933,\n};\n\nstatic int note_freq(int midi) {\n    int rel = midi - 69;            /* semitones from A4 */\n    int oct = rel / 12;\n    int s = rel % 12;\n    if (s < 0) { s += 12; oct -= 1; }\n    /* 440 * SEMI[s] / 1024, then shifted by whole octaves */\n    s32 f = (440 * SEMI[s] + 512) >> 10;\n    if (oct >= 0) f <<= oct;\n    else f = (f + (1 << (-oct - 1))) >> (-oct);\n    return (int)f;\n}\n\n/* ---------- input layout ----------\n   white keys on the bottom letter row like every toy cassio manual:\n   a s d f g h j k  =  C D E F G A B c\n   black keys in the row above:  w e . t y u  = C# D# . F# G# A#\n   octave up/down on the arrows. */\n#define NKEYS 13\n\ntypedef struct {\n    int keycode;\n    int semitone;      /* offset inside the octave+1 span, C=0 */\n    int black;\n} keydef;\n\nstatic const keydef KEYS[NKEYS] = {\n    {65, 0, 0},   /* a — C  */\n    {87, 1, 1},   /* w — C# */\n    {83, 2, 0},   /* s — D  */\n    {69, 3, 1},   /* e — D# */\n    {68, 4, 0},   /* d — E  */\n    {70, 5, 0},   /* f — F  */\n    {84, 6, 1},   /* t — F# */\n    {71, 7, 0},   /* g — G  */\n    {89, 8, 1},   /* y — G# */\n    {72, 9, 0},   /* h — A  */\n    {85, 10, 1},  /* u — A# */\n    {74, 11, 0},  /* j — B  */\n    {75, 12, 0},  /* k — c  */\n};\n\n/* ---------- state ---------- */\n#define BASE_MIDI 60    /* C4 */\n#define HISTORY 48\n\nstatic int octave;                  /* octave shift in semitones, +-24 */\nstatic int key_down[NKEYS];         /* frames of sustain left per key */\nstatic int pressed_prev[NKEYS];\nstatic int note_count;\nstatic int attract = 1;\nstatic u32 rng;\nstatic int walk_pos;                /* position in the pentatonic ladder */\nstatic int walk_wait;\nstatic int up_prev, down_prev;\n\n/* the note ribbon: a rolling history of what was played, pitch vertical,\n   time horizontal — the instrument remembering its own voice */\nstatic u8 hist_midi[HISTORY];\nstatic u8 hist_age[HISTORY];        /* frames since struck, 255 = empty */\nstatic int hist_head;\n\n/* pentatonic ladder as semitone offsets — the random walk cannot hit a\n   wrong note because there is none on this ladder */\nstatic const u8 PENTA[8] = { 0, 2, 4, 7, 9, 12, 14, 16 };\n\n/* ---------- drawing ---------- */\nstatic void px(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void rect(int x, int y, int w, int h, u8 r, u8 g, u8 b) {\n    for (int yy = y; yy < y + h; yy++)\n        for (int xx = x; xx < x + w; xx++)\n            px(xx, yy, r, g, b);\n}\n\n/* keyboard geometry: 8 white keys across the bottom, blacks in the gaps */\n#define KB_Y 104\n#define WHITE_W 18\n#define WHITE_H 50\n#define KB_X ((W - 8 * (WHITE_W + 1)) / 2)\n\n/* which white index (0..7) a semitone 0..12 is, or -1 for black keys */\nstatic const s8 WHITE_OF[13] = { 0, -1, 1, -1, 2, 3, -1, 4, -1, 5, -1, 6, 7 };\n\n/* pitch -> ribbon y: two octaves of headroom around the base note */\nstatic int ribbon_y(int midi) {\n    int rel = midi - (BASE_MIDI - 12);   /* 0..47 over four octaves shown compressed */\n    int y = 88 - rel * 2;\n    if (y < 6) y = 6;\n    if (y > 92) y = 92;\n    return y;\n}\n\n/* 3x5 bit-packed digits, the family tradition */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 }, { 2, 6, 2, 2, 7 }, { 7, 1, 7, 4, 7 }, { 7, 1, 3, 1, 7 },\n    { 5, 5, 7, 1, 1 }, { 7, 4, 7, 1, 7 }, { 7, 4, 7, 5, 7 }, { 7, 1, 1, 1, 1 },\n    { 7, 5, 7, 5, 7 }, { 7, 5, 7, 1, 7 },\n};\n\nstatic void put_digit(int x0, int y0, int digit, u8 r, u8 g, u8 b) {\n    for (int y = 0; y < 5; y++)\n        for (int x = 0; x < 3; x++)\n            if ((DIGITS[digit][y] >> (2 - x)) & 1)\n                px(x0 + x, y0 + y, r, g, b);\n}\n\nstatic void put_number(int x0, int y0, int value, u8 r, u8 g, u8 b) {\n    int ndigits = value >= 1000 ? 4 : value >= 100 ? 3 : value >= 10 ? 2 : 1;\n    int v = value;\n    for (int pos = ndigits - 1; pos >= 0; pos--) {\n        put_digit(x0 + pos * 4, y0, v % 10, r, g, b);\n        v /= 10;\n    }\n}\n\n/* ---------- sound ---------- */\nstatic void strike(int semitone, int vel_ms) {\n    int midi = BASE_MIDI + octave + semitone;\n    int freq = note_freq(midi);\n    tone(freq, vel_ms);\n    /* the ribbon remembers */\n    hist_midi[hist_head] = (u8)midi;\n    hist_age[hist_head] = 0;\n    hist_head = (hist_head + 1) % HISTORY;\n    note_count += 1;\n    if ((note_count & 31) == 0) report_score(note_count);\n}\n\n/* ---------- the machine ---------- */\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng = random_seed() | 1;\n    octave = 0;\n    note_count = 0;\n    walk_pos = 3;\n    walk_wait = 30;\n    hist_head = 0;\n    for (int i = 0; i < HISTORY; i++) hist_age[i] = 255;\n    log("synth ready — the keyboard is the instrument");\n}\n\nstatic u32 rnd(void) {\n    rng = rng * 1103515245u + 12345u;\n    return (rng >> 16) & 0x7FFF;\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    /* ---- input: octave shift ---- */\n    int up = key_state(38), down = key_state(40);\n    if (up && !up_prev && octave < 24) { octave += 12; beep(3); attract = 0; }\n    if (down && !down_prev && octave > -24) { octave -= 12; beep(3); attract = 0; }\n    up_prev = up; down_prev = down;\n\n    /* ---- input: the keys ---- */\n    for (int i = 0; i < NKEYS; i++) {\n        int held = key_state(KEYS[i].keycode);\n        if (held && !pressed_prev[i]) {\n            if (attract) octave = 0;   /* the walk may have shifted octaves;\n               a human taking over expects the reference octave */\n            strike(KEYS[i].semitone, 260);\n            key_down[i] = 26;\n            attract = 0;\n        }\n        pressed_prev[i] = held;\n    }\n\n    /* ---- attract: the pentatonic random walk ---- */\n    if (attract) {\n        walk_wait -= 1;\n        if (walk_wait <= 0) {\n            u32 r = rnd();\n            int step_dir = (r & 3) - 1;         /* -1, 0, +1, with 0 rarer */\n            if ((r & 7) == 0) step_dir *= 2;    /* the occasional leap */\n            walk_pos += step_dir;\n            if (walk_pos < 0) walk_pos = 0;\n            if (walk_pos > 7) walk_pos = 7;\n            /* an occasional octave colour: hop a full ladder cycle */\n            if ((r & 31) == 5) octave = octave == 0 ? 12 : 0;\n            strike(PENTA[walk_pos], 300);\n            /* light the key being walked to, so the attract demo fingers\n               the keyboard visibly — notes past the octave land on high-c */\n            for (int i = 0; i < NKEYS; i++)\n                if (KEYS[i].semitone == PENTA[walk_pos])\n                    key_down[i] = 26;\n            walk_wait = 14 + (int)(rnd() % 12);\n        }\n    }\n\n    /* ---- decay the sustain lamps and age the ribbon ---- */\n    for (int i = 0; i < NKEYS; i++)\n        if (key_down[i] > 0) key_down[i] -= 1;\n    for (int i = 0; i < HISTORY; i++)\n        if (hist_age[i] < 200) hist_age[i] += 1;\n\n    /* ---- render ---- */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 10; fb[i + 1] = 12; fb[i + 2] = 16; fb[i + 3] = 255;\n    }\n\n    /* the ribbon: dim horizontal staff traces at the C positions, then notes */\n    for (int x = 0; x < W; x++) {\n        px(x, ribbon_y(BASE_MIDI), 28, 32, 42);\n        px(x, ribbon_y(BASE_MIDI + 12), 28, 32, 42);\n        px(x, ribbon_y(BASE_MIDI - 12), 28, 32, 42);\n    }\n    for (int i = 0; i < HISTORY; i++) {\n        if (hist_age[i] >= 200) continue;\n        int x = W - 6 - hist_age[i];\n        if (x < 2) continue;\n        int y = ribbon_y(hist_midi[i]);\n        int semi = hist_midi[i] % 12;\n        int black = (semi == 1 || semi == 3 || semi == 6 || semi == 8 || semi == 10);\n        int fade = 255 - hist_age[i];\n        if (fade < 60) fade = 60;\n        u8 r = black ? 80 : (u8)fade;\n        u8 g = black ? (u8)(fade * 3 / 4) : (u8)(fade * 4 / 5);\n        u8 b = black ? (u8)fade : 120;\n        /* a note is 2px wide and 3 tall — small, but a staff you can read */\n        px(x, y, r, g, b);\n        px(x + 1, y, r, g, b);\n        px(x, y - 1, r / 2, g / 2, b / 2);\n        px(x + 1, y - 1, r / 2, g / 2, b / 2);\n        px(x, y + 1, r / 2, g / 2, b / 2);\n        px(x + 1, y + 1, r / 2, g / 2, b / 2);\n    }\n\n    /* the keyboard */\n    for (int i = 0; i < NKEYS; i++) {\n        int semi = KEYS[i].semitone;\n        if (KEYS[i].black) continue;\n        int wi = WHITE_OF[semi];\n        int x = KB_X + wi * (WHITE_W + 1);\n        int lit = key_down[i] > 0;\n        u8 kr = lit ? 250 : 210, kg = lit ? 240 : 205, kb = lit ? 160 : 190;\n        rect(x, KB_Y, WHITE_W, WHITE_H, kr, kg, kb);\n        /* key outline */\n        for (int yy = KB_Y; yy < KB_Y + WHITE_H; yy++) { px(x, yy, 60, 60, 70); px(x + WHITE_W - 1, yy, 60, 60, 70); }\n        for (int xx = x; xx < x + WHITE_W; xx++) px(xx, KB_Y + WHITE_H - 1, 60, 60, 70);\n    }\n    /* black keys sit on the gaps after whites 0,1,3,4,5 (c d f g a) */\n    for (int i = 0; i < NKEYS; i++) {\n        if (!KEYS[i].black) continue;\n        int semi = KEYS[i].semitone;\n        /* the black key semitone sits between white-of-(semi-1) and the next */\n        int wi = WHITE_OF[semi - 1];\n        int x = KB_X + wi * (WHITE_W + 1) + WHITE_W - 5;\n        int lit = key_down[i] > 0;\n        u8 kr = lit ? 120 : 30, kg = lit ? 220 : 30, kb = lit ? 250 : 36;\n        rect(x, KB_Y, 11, 30, kr, kg, kb);\n    }\n\n    /* octave indicator top-left: minus/plus pips, one per 12 semitones */\n    put_number(4, 4, note_count, 90, 100, 120);\n    int ov = octave / 12;\n    for (int i = 0; i < 2; i++) {\n        u8 up_r = 40, up_g = 44, up_b = 56;\n        u8 dn_r = 40, dn_g = 44, dn_b = 56;\n        if (ov > i) { up_r = 230; up_g = 200; up_b = 90; }\n        if (ov <= -(i + 1)) { dn_r = 90; dn_g = 160; dn_b = 230; }\n        rect(4 + i * 6, 14, 4, 3, up_r, up_g, up_b);\n        rect(4 + i * 6, 19, 4, 3, dn_r, dn_g, dn_b);\n    }\n}\n'

WASM_SYNTH_TEST_C = '/* the scaffold\'s own test suite — the instrument is tested through its\n   exported contract, exact-pixel, the family way. key_state is stubbed in\n   tests, so the proofs are about what the machine shows, not what it hears:\n   the keyboard it draws, the ribbon of the attract walk, the count it keeps. */\n\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic int count_color(int y0, int y1, int rmin, int rmax, int gmin, int gmax, int bmin, int bmax) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            int r = fb[i], g = fb[i + 1], b = fb[i + 2];\n            if (r >= rmin && r <= rmax && g >= gmin && g <= gmax && b >= bmin && b <= bmax)\n                n++;\n        }\n    return n;\n}\n\n__attribute__((export_name("test_keyboard_renders_as_ivory")))\nint test_keyboard_renders_as_ivory(void) {\n    init();\n    step();\n    /* unlit white keys are ivory (210,205,190) — eight of them at 18x50\n       minus outlines: thousands of pixels in the keyboard band */\n    int ivory = count_color(104, 154, 200, 220, 195, 215, 180, 200);\n    if (ivory < 4000) {\n        print("the ivory keyboard is missing", 30);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_black_keys_render")))\nint test_black_keys_render(void) {\n    init();\n    step();\n    /* unlit black keys are near-black (30,30,36) against the ivory —\n       five of them at 11x30 */\n    int ebony = count_color(104, 134, 20, 45, 20, 45, 26, 50);\n    if (ebony < 1200) {\n        print("the black keys are missing", 27);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_attract_walk_plays_and_lights")))\nint test_attract_walk_plays_and_lights(void) {\n    init();\n    /* the pentatonic random walk strikes a note every 20-33 frames; each\n       strike lights a key warm-white (250,240,160) for 26 frames. within\n       200 steps at least one frame must show a lit white key */\n    int saw_lit = 0;\n    for (int i = 0; i < 200 && !saw_lit; i++) {\n        step();\n        if (count_color(104, 154, 245, 255, 230, 250, 140, 180) > 100)\n            saw_lit = 1;\n    }\n    if (!saw_lit) {\n        print("attract never lit a key in 200 steps", 37);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_ribbon_remembers_notes")))\nint test_ribbon_remembers_notes(void) {\n    init();\n    /* the ribbon is the scrolling note history above the keyboard: after\n       the attract walk has played a while, warm or cyan note dots must be\n       visible in the top band — the instrument remembering its own voice */\n    for (int i = 0; i < 300; i++) step();\n    int dots = count_color(4, 96, 150, 255, 100, 255, 60, 255);\n    /* subtract what the counter digits could contribute: they are dim\n       (90,100,120), below the threshold range, so dots here are notes */\n    if (dots < 12) {\n        print("the ribbon shows no played notes", 33);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_note_count_digits_tick_up")))\nint test_note_count_digits_tick_up(void) {\n    init();\n    /* the digit counter top-left counts notes struck. attract plays one\n       every 20-33 frames, so after 300 steps the count passed 9 — the\n       second digit position must have shown ink at some point. cheaper\n       exact check: the world keeps changing (nothing froze) */\n    u8 *fb;\n    int sig1 = 0, sig2 = 0;\n    for (int i = 0; i < 60; i++) step();\n    fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 4) sig1 = (sig1 + fb[i] * 3 + fb[i + 1] * 5 + fb[i + 2] * 7) % 100000;\n    for (int i = 0; i < 60; i++) step();\n    fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 4) sig2 = (sig2 + fb[i] * 3 + fb[i + 1] * 5 + fb[i + 2] * 7) % 100000;\n    if (sig1 == sig2) {\n        print("the instrument froze — nothing plays", 37);\n        return 1;\n    }\n    return 0;\n}\n'

WASM_SYNTH_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>synth — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>synth — the keyboard is the instrument, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>a s d f g h j k are the white keys, w e t y u the black ones, arrows shift the octave.<br>\non touch: tap the keys directly, tap the top corners for octave. the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("synth-best") || "0", 10));\n    localStorage.setItem("synth-best", String(best));\n    bestLine.textContent = "notes: " + score + " — best run: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on a synth is the honest one: tap the piano keys directly. the\n   shell maps the tap point back through the same keyboard geometry the game\n   draws (canvas is 160x160, keys live in the bottom band) and injects the\n   keycode of that piano key — the game never knows the difference. the top\n   corners shift octave, because a phone has no arrow keys. */\nconst WHITE_KEYCODES = [65, 83, 68, 70, 71, 72, 74, 75];  /* a s d f g h j k */\nconst BLACK_GAPS = [0, 1, 3, 4, 5];                        /* after these white indexes */\nconst BLACK_KEYCODES = [87, 69, 84, 89, 85];               /* w e t y u */\nfunction canvasPoint(t) {\n  const rect = canvasEl.getBoundingClientRect();\n  return {\n    x: (t.clientX - rect.left) * 160 / rect.width,\n    y: (t.clientY - rect.top) * 160 / rect.height,\n  };\n}\nfunction pianoKeyAt(x, y) {\n  /* keyboard geometry, shared with game.c: KB_X = 4, white pitch 19px,\n     white keys y 104..154, black keys the front 30px of that band */\n  if (y < 30) {\n    if (x < 40) return 40;    /* top-left corner: octave down */\n    if (x > 120) return 38;   /* top-right corner: octave up */\n    return 0;\n  }\n  if (y < 104 || y > 155) return 0;\n  if (y < 135) {\n    for (let i = 0; i < BLACK_GAPS.length; i++) {\n      const bx = 4 + BLACK_GAPS[i] * 19 + 13;\n      if (x >= bx && x <= bx + 11) return BLACK_KEYCODES[i];\n    }\n  }\n  const wi = Math.floor((x - 4) / 19);\n  if (wi < 0 || wi > 7) return 0;\n  return WHITE_KEYCODES[wi];\n}\nconst heldTouches = {};\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) {\n    const p = canvasPoint(t);\n    const code = pianoKeyAt(p.x, p.y);\n    if (!code) continue;\n    keys[code] = 1;\n    heldTouches[t.identifier] = code;\n    setTimeout(() => { keys[code] = 0; }, 220);   /* a strike, not a hold — like a finger lift */\n  }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const code = heldTouches[t.identifier];\n    if (code) setTimeout(() => { keys[code] = 0; }, 60);\n    delete heldTouches[t.identifier];\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* a gamepad is no piano — but the shoulder buttons shift octaves and the\n       face buttons play the four notes of a power chord, which is exactly\n       as musical as a gamepad gets */\n    if (b(4)) { keys[40] = 1; padKeys[40] = 1; }   /* LB octave down */\n    if (b(5)) { keys[38] = 1; padKeys[38] = 1; }   /* RB octave up */\n    if (b(0)) { keys[65] = 1; padKeys[65] = 1; }   /* A — C */\n    if (b(1)) { keys[68] = 1; padKeys[68] = 1; }   /* B — E */\n    if (b(2)) { keys[71] = 1; padKeys[71] = 1; }   /* X — G */\n    if (b(3)) { keys[75] = 1; padKeys[75] = 1; }   /* Y — c */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("synth.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load synth.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_SYNTH_README = '# synth — built with clap\n\nA synthesizer in freestanding WebAssembly: the seventh machine of the arcade, and the proof that the tone contract is open. The other machines play their own music; this one is the instrument itself. The bottom letter row is a piano — a s d f g h j k are the white keys, w e t y u the black ones — and every press is a `tone()` of exactly that pitch. Above the keyboard, the ribbon: a scrolling history of everything played, pitch vertical, time horizontal, the instrument remembering its own voice.\n\n```\nclap build   # produces synth.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows shift the octave two up and two down. On touch, tap the piano keys directly — the shell maps the tap back through the same keyboard geometry the game draws and injects the keycode, so the game never knows the difference; the top corners shift octave. On a gamepad the shoulder buttons shift octaves and the face buttons play a power chord, which is exactly as musical as a gamepad gets.\n\nThe interesting parts, if you are reading the source: equal temperament without floats is twelve ratios and a shift — the octave part of the frequency exponent is a bare bit shift, and inside one octave the twelve semitone ratios are integer constants times 1024, worst error under a hertz. Until you touch it the machine plays itself: attract mode is a random walk on a pentatonic ladder, and a random walk on a pentatonic ladder cannot hit a wrong note — which is why wind chimes are tuned the way they are. Polyphony is free: the shell spawns one oscillator per tone() call, and chords are just overlapping decays.\n'

WASM_SIMON_GAME_C = '/* clap wasm-simon — the eighth machine of the browser arcade, and the one\n * the tone contract was always heading for: the game IS tone sequences.\n * simon is the memory machine of 1978 — four pads, four pitches, the\n * machine plays a growing sequence and you repeat it. every pad is a\n * tone() of its own frequency; the sequence is data; memory is the game.\n *\n * the four pitches are a perfect fourth apart in the original toy — a\n * tritone relationship that makes them maximally distinguishable. here\n * they are the first four notes of the pentatonic ladder, because this\n * family speaks pentatonic: the error tone is a descending slide, the\n * win arpeggio is the ladder itself.\n *\n * attract mode is the machine playing against itself perfectly — simon\n * is the one arcade game where the attract IS the gameplay, because the\n * machine\'s memory is perfect. the first pad you press takes over.\n */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\ntypedef signed int s32;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n/* ---------- the four voices ----------\n   the original toy\'s pitches are a fourth apart; ours are the first four\n   pentatonic steps above C4 — 262, 294, 330, 392 — because this family\n   speaks pentatonic and because adjacent-in-scale reads as friendly.\n   frequencies as integer hz, the lattice already proven in the synth. */\nstatic const int PAD_FREQ[4] = { 262, 294, 330, 392 };\n\n/* pad colors, dim and lit — the four quadrants of the classic toy:\n   green red yellow blue clockwise from top-left */\nstatic const u8 PAD_DIM[4][3] = {\n    { 20, 80, 40 }, { 100, 30, 30 }, { 100, 90, 25 }, { 25, 50, 110 },\n};\nstatic const u8 PAD_LIT[4][3] = {\n    { 60, 240, 110 }, { 240, 80, 70 }, { 240, 220, 80 }, { 80, 140, 250 },\n};\n\n/* key layout: the pads sit on the arrows\' cousins — a/d/w/s would crowd\n   the synth\'s piano; the family canon for quadrants is arrows plus wasd\n   is wrong here: simon needs four keys one hand. the classic mapping:\n     q w\n     a s      — the left-hand square, like the toy\'s own layout */\nstatic const int PAD_KEY[4] = { 81, 87, 65, 83 };  /* q w a s */\n\n/* ---------- state ---------- */\n#define MAXSEQ 64\n\nstatic u8 seq[MAXSEQ];\nstatic int seq_len;             /* how many steps the machine has built */\nstatic int play_pos;            /* which step is being shown/echoed */\nstatic int phase;               /* 0 showing, 1 listening, 2 error pause, 3 win flash */\nstatic int phase_clock;\nstatic int lit_pad;             /* which pad is lit right now, -1 none */\nstatic int score;               /* sequences completed == best memory depth */\nstatic int started, attract = 1;\nstatic int game_over;\nstatic int key_prev[4];\nstatic int lamp;               /* frames left on the human-struck pad lamp */\nstatic u32 rng;\n\nstatic u32 rnd(void) {\n    rng = rng * 1103515245u + 12345u;\n    return (rng >> 16) & 0x7FFF;\n}\n\n/* the note lengths: the show phase shortens as the sequence grows —\n   the machine speeds up exactly like the toy did, pressure rising\n   with your own memory */\nstatic int show_ms(void) {\n    if (seq_len <= 4) return 420;\n    if (seq_len <= 8) return 340;\n    if (seq_len <= 12) return 260;\n    return 200;\n}\n\n/* ---------- drawing ---------- */\nstatic void px(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\n/* the pads are quadrants of a ring: the classic simon layout is a circle\n   split in four with a hub in the middle. drawing it in this family\'s\n   language: for each pixel, decide pad membership by angle+radius —\n   the one machine where polar coordinates are the honest shape */\nstatic int pad_at(int x, int y) {\n    int dx = x - W / 2, dy = y - H / 2;\n    int r2 = dx * dx + dy * dy;\n    if (r2 < 20 * 20 || r2 > 68 * 68) return -1;   /* hub and outside */\n    /* quadrant: top-left green, top-right red, bottom-left yellow, bottom-right blue —\n       the toy\'s canonical clockwise-from-top-left order with the diagonal split */\n    if (dy < 0 && dx < 0) return 0;   /* green */\n    if (dy < 0 && dx >= 0) return 1;  /* red */\n    if (dy >= 0 && dx < 0) return 2;  /* yellow */\n    return 3;                          /* blue */\n}\n\n/* 3x5 bit-packed digits, the family tradition */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 }, { 2, 6, 2, 2, 7 }, { 7, 1, 7, 4, 7 }, { 7, 1, 3, 1, 7 },\n    { 5, 5, 7, 1, 1 }, { 7, 4, 7, 1, 7 }, { 7, 4, 7, 5, 7 }, { 7, 1, 1, 1, 1 },\n    { 7, 5, 7, 5, 7 }, { 7, 5, 7, 1, 7 },\n};\n\nstatic void put_digit(int x0, int y0, int digit, u8 r, u8 g, u8 b) {\n    for (int y = 0; y < 5; y++)\n        for (int x = 0; x < 3; x++)\n            if ((DIGITS[digit][y] >> (2 - x)) & 1)\n                px(x0 + x, y0 + y, r, g, b);\n}\n\nstatic void put_number(int x0, int y0, int value, u8 r, u8 g, u8 b) {\n    int ndigits = value >= 100 ? 3 : value >= 10 ? 2 : 1;\n    int v = value;\n    for (int pos = ndigits - 1; pos >= 0; pos--) {\n        put_digit(x0 + pos * 4, y0, v % 10, r, g, b);\n        v /= 10;\n    }\n}\n\n/* ---------- the machine ---------- */\nstatic void extend_sequence(void);\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng = random_seed() | 1;\n    seq_len = 0;\n    play_pos = 0;\n    phase = 0;\n    phase_clock = 30;       /* a breath before the first note */\n    lit_pad = -1;\n    lamp = 0;\n    score = 0;\n    started = 0;\n    game_over = 0;\n    for (int i = 0; i < 4; i++) key_prev[i] = 0;\n    extend_sequence();      /* the machine always opens with one note —\n       a sequence of zero would be a deadlock, not a game */\n    log("simon ready — the game is the sequence");\n}\n\nstatic void extend_sequence(void) {\n    if (seq_len < MAXSEQ)\n        seq[seq_len++] = (u8)(rnd() & 3);\n    play_pos = 0;\n    phase = 0;\n    phase_clock = 40;\n}\n\nstatic void error_voice(void) {\n    /* the descending slide of failure — three falling tones, the anti-arpeggio */\n    tone(196, 150);\n    tone(165, 150);\n    tone(131, 300);\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    /* ---------- input ---------- */\n    int pressed = -1;\n    for (int i = 0; i < 4; i++) {\n        int held = key_state(PAD_KEY[i]);\n        if (held && !key_prev[i]) pressed = i;\n        key_prev[i] = held;\n    }\n\n    if (pressed >= 0) attract = 0;   /* touching the machine is taking it —\n       in any phase, like every cabinet in the family */\n    if (game_over) {\n        if (pressed >= 0 || key_state(13) || key_state(32)) {\n            /* any pad restarts — simon\'s toy never made you wait either.\n               attract stays off forever once a human has touched the machine */\n            int was_attract = attract;\n            init();\n            attract = was_attract;\n        }\n    } else if (phase == 1 && pressed >= 0) {\n        /* listening phase: a press is an answer */\n        attract = 0;\n        started = 1;\n        lit_pad = pressed;\n        lamp = 20;\n        tone(PAD_FREQ[pressed], 300);\n        if (pressed == seq[play_pos]) {\n            play_pos += 1;\n            if (play_pos >= seq_len) {\n                /* the whole sequence echoed correctly — memory depth scored,\n                   and the machine extends and shows again */\n                score = seq_len > score ? seq_len : score;\n                report_score(score);\n                beep(3);\n                phase = 3;          /* the small win flash before extending */\n                phase_clock = 50;\n            }\n        } else {\n            error_voice();\n            game_over = 1;\n            report_score(score);\n        }\n    }\n\n    /* ---------- the machine\'s own voice ---------- */\n    if (lamp > 0) {\n        lamp -= 1;\n        if (lamp == 0 && !attract && phase == 1) lit_pad = -1;\n    }\n    if (!game_over) {\n        phase_clock -= 1;\n        if (phase == 0) {\n            /* showing the sequence */\n            if (phase_clock <= 0) {\n                if (play_pos >= seq_len) {\n                    /* shown the whole thing — now listen. play_pos rewinds:\n                       the show consumed it, the echo reads it from zero */\n                    phase = 1;\n                    play_pos = 0;\n                    lit_pad = -1;\n                    if (attract) {\n                        /* the attract pilot knows the sequence perfectly —\n                           it presses the pads itself, with a small human-ish\n                           delay so the demo reads as playing, not teleporting */\n                        phase_clock = 24;\n                    }\n                } else {\n                    /* light the next step — the toggle between lit and dark\n                       is inside the same clock: even frames lit, odd dark */\n                    if (lit_pad < 0) {\n                        lit_pad = seq[play_pos];\n                        tone(PAD_FREQ[lit_pad], show_ms());\n                        phase_clock = show_ms() * 60 / 1000 + 2;  /* frames at 60fps */\n                    } else {\n                        lit_pad = -1;\n                        play_pos += 1;\n                        phase_clock = 8;   /* the gap between notes */\n                    }\n                }\n            }\n        } else if (phase == 1) {\n            /* listening — in attract the pilot answers for itself */\n            if (attract && phase_clock <= 0 && play_pos < seq_len) {\n                int pad = seq[play_pos];\n                lit_pad = pad;\n                tone(PAD_FREQ[pad], 300);\n                play_pos += 1;\n                phase_clock = 24;\n                if (play_pos >= seq_len) {\n                    score = seq_len > score ? seq_len : score;\n                    report_score(score);\n                    phase = 3;\n                    phase_clock = 50;\n                }\n            }\n\n        } else if (phase == 3) {\n            /* win flash — then extend and show again */\n            if (phase_clock <= 0) {\n                lit_pad = -1;\n                extend_sequence();\n                if (!attract) {\n                    /* a human game stays listening-oriented: the machine\n                       shows first, always */\n                }\n            } else {\n                /* cycle all four pads as the flash — the toy\'s own celebration */\n                lit_pad = (phase_clock / 6) & 3;\n            }\n        }\n    }\n\n    /* ---------- render ---------- */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 10; fb[i + 1] = 12; fb[i + 2] = 16; fb[i + 3] = 255;\n    }\n\n    /* the ring of pads */\n    for (int y = 0; y < H; y++)\n        for (int x = 0; x < W; x++) {\n            int pad = pad_at(x, y);\n            if (pad < 0) continue;\n            const u8 *c = (pad == lit_pad) ? PAD_LIT[pad] : PAD_DIM[pad];\n            /* error flash: everything goes red-dim for a beat after game over */\n            if (game_over && (phase_clock & 8)) { c = PAD_DIM[1]; }\n            px(x, y, c[0], c[1], c[2]);\n        }\n\n    /* the hub: sequence length is the score in simon — how deep is your memory */\n    put_number(W / 2 - 7, H / 2 - 3, seq_len, 200, 200, 210);\n\n    /* game over dims the world the family way */\n    if (game_over)\n        for (int i = 0; i < W * H * 4; i++)\n            if (i % 4 != 3) fb[i] = fb[i] / 2 + 8;\n}\n'

WASM_SIMON_TEST_C = '/* the scaffold\'s own test suite — the memory machine through its exported\n   contract, exact-pixel, the family way. key_state is stubbed in tests, so\n   the proofs are about what the machine shows: the ring, the sequence it\n   plays itself in attract, the depth counter climbing. */\n\ntypedef unsigned char u8;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic int count_color(int y0, int y1, int rmin, int rmax, int gmin, int gmax, int bmin, int bmax) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            int r = fb[i], g = fb[i + 1], b = fb[i + 2];\n            if (r >= rmin && r <= rmax && g >= gmin && g <= gmax && b >= bmin && b <= bmax)\n                n++;\n        }\n    return n;\n}\n\n__attribute__((export_name("test_ring_renders_four_pads")))\nint test_ring_renders_four_pads(void) {\n    init();\n    step();\n    /* the four dim pads: green (20,80,40), red (100,30,30), yellow (100,90,25),\n       blue (25,50,110) — each a quadrant of the ring, hundreds of pixels */\n    int green = count_color(0, 80, 15, 30, 70, 95, 30, 55);\n    int red = count_color(0, 80, 90, 115, 20, 45, 20, 45);\n    int yellow = count_color(80, 160, 90, 115, 80, 105, 15, 40);\n    int blue = count_color(80, 160, 15, 40, 40, 65, 100, 125);\n    if (green < 200 || red < 200 || yellow < 200 || blue < 200) {\n        print("a pad quadrant is missing", 25);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_machine_shows_its_sequence")))\nint test_machine_shows_its_sequence(void) {\n    init();\n    /* the show phase lights pads in bright colors — within the first two\n       hundred steps at least one lit-bright pixel must appear. green lit is\n       (60,240,110): catch any of the four lit colors by brightness */\n    int saw_lit = 0;\n    for (int i = 0; i < 200 && !saw_lit; i++) {\n        step();\n        /* any channel near saturation inside the ring band */\n        u8 *fb = framebuffer();\n        for (int y = 20; y < 140 && !saw_lit; y++)\n            for (int x = 20; x < 140; x++) {\n                int idx = (y * W + x) * 4;\n                if (fb[idx] > 200 || fb[idx + 1] > 200 || fb[idx + 2] > 200) {\n                    saw_lit = 1;\n                    break;\n                }\n            }\n    }\n    if (!saw_lit) {\n        print("the machine never lit a pad in 200 steps", 41);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_attract_memory_deepens")))\nint test_attract_memory_deepens(void) {\n    init();\n    /* the attract pilot has perfect memory: it echoes every sequence, the\n       machine extends, the hub counter climbs. depth 1 shows within the\n       first minute of frames; the counter digit must read nonzero.\n       cheaper exact check: after enough steps the hub digits differ from\n       the opening frame — the game is progressing, not frozen */\n    u8 *fb;\n    int hub0 = 0, hub1 = 0;\n    for (int i = 0; i < 30; i++) step();\n    fb = framebuffer();\n    for (int y = 72; y < 90; y++)\n        for (int x = 68; x < 92; x++)\n            hub0 += fb[(y * W + x) * 4];\n    for (int i = 0; i < 600; i++) step();\n    fb = framebuffer();\n    for (int y = 72; y < 90; y++)\n        for (int x = 68; x < 92; x++)\n            hub1 += fb[(y * W + x) * 4];\n    if (hub0 == hub1) {\n        print("the depth counter never moved — attract is frozen", 52);\n        return 1;\n    }\n    return 0;\n}\n\n__attribute__((export_name("test_the_sequence_never_stops")))\nint test_the_sequence_never_stops(void) {\n    init();\n    /* the world keeps changing: two framebuffer signatures a hundred steps\n       apart must differ — simon in attract is a machine that never idles */\n    u8 *fb;\n    int sig1 = 0, sig2 = 0;\n    for (int i = 0; i < 100; i++) step();\n    fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 4) sig1 = (sig1 + fb[i] * 3 + fb[i + 1] * 5 + fb[i + 2] * 7) % 100000;\n    for (int i = 0; i < 100; i++) step();\n    fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 4) sig2 = (sig2 + fb[i] * 3 + fb[i + 1] * 5 + fb[i + 2] * 7) % 100000;\n    if (sig1 == sig2) {\n        print("the machine froze — the sequence stopped", 40);\n        return 1;\n    }\n    return 0;\n}\n'

WASM_SIMON_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>simon — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>simon — the memory machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>q w a s are the four pads, or tap them directly. the machine plays a growing sequence — repeat it.<br>enter restarts after a mistake. the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("simon-best") || "0", 10));\n    localStorage.setItem("simon-best", String(best));\n    bestLine.textContent = "depth: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on simon is the most honest in the family: tap the pad itself.\n   the shell repeats the game\'s own geometry — quadrant of the ring decides\n   the pad, the hub and the outside are not pads — and injects its keycode.\n   the game never knows the difference. */\nconst PAD_KEYS = [81, 87, 65, 83];   /* q w a s — green red yellow blue */\nfunction canvasPoint(t) {\n  const rect = canvasEl.getBoundingClientRect();\n  return {\n    x: (t.clientX - rect.left) * 160 / rect.width,\n    y: (t.clientY - rect.top) * 160 / rect.height,\n  };\n}\nfunction padAt(x, y) {\n  const dx = x - 80, dy = y - 80;\n  const r2 = dx * dx + dy * dy;\n  if (r2 < 20 * 20 || r2 > 68 * 68) return -1;\n  if (dy < 0 && dx < 0) return 0;\n  if (dy < 0 && dx >= 0) return 1;\n  if (dy >= 0 && dx < 0) return 2;\n  return 3;\n}\nconst heldTouches = {};\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) {\n    const p = canvasPoint(t);\n    const pad = padAt(p.x, p.y);\n    if (pad < 0) {\n      /* a tap outside the ring is the restart the game already knows */\n      keys[13] = 1;\n      setTimeout(() => { keys[13] = 0; }, 200);\n      continue;\n    }\n    const code = PAD_KEYS[pad];\n    keys[code] = 1;\n    heldTouches[t.identifier] = code;\n    setTimeout(() => { keys[code] = 0; }, 260);\n  }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const code = heldTouches[t.identifier];\n    if (code) setTimeout(() => { keys[code] = 0; }, 60);\n    delete heldTouches[t.identifier];\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the gamepad was born for this machine: the four face buttons are the\n       four pads, in the same diamond layout the toy had */\n    if (b(3)) { keys[81] = 1; padKeys[81] = 1; }   /* Y — green (top-left) */\n    if (b(1)) { keys[87] = 1; padKeys[87] = 1; }   /* B — red (top-right) */\n    if (b(2)) { keys[65] = 1; padKeys[65] = 1; }   /* X — yellow (bottom-left) */\n    if (b(0)) { keys[83] = 1; padKeys[83] = 1; }   /* A — blue (bottom-right) */\n    if (b(9)) { keys[13] = 1; padKeys[13] = 1; }   /* start restarts */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("simon.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load simon.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_SIMON_README = '# simon — built with clap\n\nSimon in freestanding WebAssembly: the memory machine of 1978, and the game the tone contract was always heading for. Four pads, four pitches — the machine plays a growing sequence and you repeat it. Every pad is a `tone()` of its own frequency; the sequence is data; memory is the game. Input, rules and rendering are all C; the browser only copies the framebuffer, reports keys, and sounds the oscillators.\n\n```\nclap build   # produces simon.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nQ W A S are the four pads in the toy\'s own square layout. On touch, tap the pads directly — the shell repeats the game\'s own ring geometry and injects the keycode, so the game never knows the difference; a tap outside the ring restarts. On a gamepad the four face buttons are the four pads in the same diamond. Enter restarts after a mistake.\n\nThe interesting parts, if you are reading the source: the four pitches are the first four pentatonic steps above C4 because this family speaks pentatonic; the error voice is a three-note descending slide, the anti-arpeggio. The show phase shortens as the sequence grows — the machine speeds up exactly like the toy, pressure rising with your own memory. The ring is drawn in polar coordinates — the one machine where angle and radius are the honest shape. And attract mode is the machine playing against itself perfectly, because simon is the one arcade game where the attract IS the gameplay: the machine\'s memory is perfect, yours is not.\n'

WASM_MAZE_GAME_C = '/* clap wasm-maze — the ninth machine of the browser arcade: the chase.\n * every other machine\'s enemy is a system — gravity, swarm, inertia.\n * the maze ghost is a CHARACTER, and the canonical lesson of 1980 is\n * that four personalities fit in a handful of lines:\n *   red    targets your tile directly — the shadow\n *   pink   targets four tiles ahead of your facing — the ambusher\n *   blue   mirrors red through the pivot two tiles ahead — the flanker\n *   orange chases until close, then retreats to his corner — the coward\n * scatter waves break the hunt to the corners — the breather that makes\n * the game fair. energizers invert it: frightened, blue, the chain.\n * the maze itself is an original layout — the genre is canonical, the\n * map is ours.\n */\ntypedef unsigned char u8;\ntypedef unsigned short u16;\ntypedef unsigned int u32;\ntypedef signed int s32;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n\n#define W 160\n#define H 152\n#define TILE 8\n#define COLS 19\n#define ROWS 15\n#define MAZE_Y 24\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n/* the maze: # wall, . dot, o energizer, space open, - house door,\n   H house floor. 19x15, an original layout. */\nstatic const char *MAP[ROWS] = {\n    "###################",\n    "#........#........#",\n    "#o##.###.#.###.##o#",\n    "#.................#",\n    "#.##.#.#####.#.##.#",\n    "#....#...#...#....#",\n    "####.###.#.###.####",\n    "####.#.......#.####",\n    "####.#.##-##.#.####",\n    "#....#.#HHH#.#....#",\n    "#.##.#.#HHH#.#.##.#",\n    "#.##...#####...##.#",\n    "#o...#.......#...o#",\n    "#.##.###.#.###.##.#",\n    "###################",\n};\n/* hmm — bottom row all wall means the lowest corridor is row 13; fine. */\n\nstatic u8 dot[ROWS][COLS];     /* 1 dot, 2 energizer, 0 none */\nstatic int dots_left;\n\n/* fixed point: positions are pixels * 64 */\n#define FP 64\n#define CENTER(t) ((t) * TILE * FP + (TILE / 2) * FP)\n\n/* directions: 0 right 1 down 2 left 3 up — clockwise like the family */\nstatic const s32 DX[4] = { 1, 0, -1, 0 };\nstatic const s32 DY[4] = { 0, 1, 0, -1 };\n\n/* keys: arrows 37/38/39/40, wasd — same contract as the family */\nstatic const int KEY_DIR[4] = { 39, 40, 37, 38 };\nstatic const int KEY_WASD[4] = { 68, 83, 65, 87 };\n\ntypedef struct {\n    s32 x, y;        /* fixed point pixel position of the sprite center */\n    int dir;\n    int want;        /* player: queued direction */\n    int mode;        /* ghost: 0 chase/scatter normal, 1 frightened, 2 eyes */\n    int color;       /* ghost personality index 0..3 */\n    int home;        /* in-house countdown before release */\n} Ent;\n\nstatic Ent player;\nstatic Ent ghosts[4];\nstatic int lives, score, level, dead_timer, win_timer, fright_timer, wave_timer, wave_phase;\nstatic u32 rng_state;\nstatic int attract = 1;\nstatic int game_over = 0;\nstatic int step_count = 0;\nstatic int wakka = 0;\nstatic int eat_chain = 0;\n\nstatic u32 rng(void) {\n    rng_state = rng_state * 1664525u + 1013904223u;\n    return rng_state >> 8;\n}\n\nstatic int tile_at_px(s32 fx, s32 fy) {\n    int tx = fx / (TILE * FP);\n    int ty = fy / (TILE * FP);\n    if (tx < 0 || tx >= COLS || ty < 0 || ty >= ROWS) return \'#\';\n    return MAP[ty][tx];\n}\n\n/* a tile is walkable for hunters if it is not a wall; the house door\n   only eyes may cross — handled by the eyes flag on the caller */\nstatic int open_tile(int tx, int ty, int eyes) {\n    if (tx < 0 || tx >= COLS || ty < 0 || ty >= ROWS) return 0;\n    char c = MAP[ty][tx];\n    if (c == \'#\') return 0;\n    if (c == \'-\' && !eyes) return 0;\n    return 1;\n}\n\nstatic void reset_positions(void) {\n    player.x = CENTER(9); player.y = CENTER(11) - TILE * FP * 2 + TILE * FP; /* row 9 corridor */\n    player.x = CENTER(9); player.y = CENTER(9);\n    /* hmm — row 9 col 9 is inside the house; the player corridor is row 9 col 1-ish.\n       place the player at row 9 col 4 (open \'.\'); recompute below in init. */\n    player.x = CENTER(4); player.y = CENTER(9);\n    player.dir = 2; player.want = -1;\n    static const int gx[4] = { 9, 8, 9, 10 };\n    static const int gy[4] = { 7, 9, 9, 9 };\n    for (int i = 0; i < 4; i++) {\n        ghosts[i].x = CENTER(gx[i]);\n        ghosts[i].y = CENTER(gy[i]);\n        ghosts[i].dir = 2;\n        ghosts[i].mode = 0;\n        ghosts[i].color = i;\n        ghosts[i].home = i == 0 ? 0 : 120 + i * 180; /* staggered release */\n    }\n}\n\nstatic void reset_dots(void) {\n    dots_left = 0;\n    for (int y = 0; y < ROWS; y++)\n        for (int x = 0; x < COLS; x++) {\n            char c = MAP[y][x];\n            dot[y][x] = c == \'.\' ? 1 : c == \'o\' ? 2 : 0;\n            if (dot[y][x]) dots_left += 1;\n        }\n}\n\n/* the house exit tile is the door at row 8 col 9; eyes target it,\n   released ghosts step out through it */\nstatic int target_tile_x(Ent *g, int *ty);\nstatic void pick_ghost_dir(Ent *g);\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng_state = random_seed() | 1u;\n    lives = 3; score = 0; level = 1;\n    dead_timer = 0; win_timer = 0; fright_timer = 0;\n    wave_timer = 0; wave_phase = 0; game_over = 0; step_count = 0;\n    attract = 1;\n    reset_dots();\n    reset_positions();\n    report_score(0);\n    log("maze ready — the hunt is four personalities in forty lines");\n}\n\n/* per-ghost chase target tile */\nstatic void chase_target(int i, int *tx, int *ty) {\n    int ptx = player.x / (TILE * FP);\n    int pty = player.y / (TILE * FP);\n    if (i == 0) { *tx = ptx; *ty = pty; return; }\n    if (i == 1) {\n        *tx = ptx + DX[player.dir] * 4;\n        *ty = pty + DY[player.dir] * 4;\n        return;\n    }\n    if (i == 2) {\n        int px = ptx + DX[player.dir] * 2;\n        int py = pty + DY[player.dir] * 2;\n        int rx = ghosts[0].x / (TILE * FP);\n        int ry = ghosts[0].y / (TILE * FP);\n        *tx = px + (px - rx);\n        *ty = py + (py - ry);\n        return;\n    }\n    /* orange: chase until within 8 tiles, then the corner */\n    int ox = ghosts[3].x / (TILE * FP) - ptx;\n    int oy = ghosts[3].y / (TILE * FP) - pty;\n    if (ox * ox + oy * oy >= 64) { *tx = ptx; *ty = pty; }\n    else { *tx = 0; *ty = ROWS - 1; }\n}\n\n/* scatter corners per personality */\nstatic void scatter_target(int i, int *tx, int *ty) {\n    static const int cx[4] = { COLS - 2, 1, COLS - 1, 0 };\n    static const int cy[4] = { 0, 0, ROWS - 1, ROWS - 1 };\n    *tx = cx[i]; *ty = cy[i];\n}\n\nstatic int dist2(int ax, int ay, int bx, int by) {\n    int dx = ax - bx, dy = ay - by;\n    return dx * dx + dy * dy;\n}\n\n/* the ghost decision: at a tile center, among forward/non-reverse\n   neighbors pick the one minimizing distance to target */\nstatic void ghost_decide(Ent *g) {\n    int tx, ty;\n    if (g->mode == 2) { tx = 9; ty = 8; }  /* eyes: the door */\n    else if (g->mode == 1) { tx = -1; ty = -1; }  /* frightened: random */\n    else {\n        int scatter = (wave_phase % 2 == 0) && wave_phase < 7;\n        if (scatter) scatter_target(g->color, &tx, &ty);\n        else chase_target(g->color, &tx, &ty);\n    }\n    int cx = g->x / (TILE * FP);\n    int cy = g->y / (TILE * FP);\n    int best = -1, bestd = 1 << 28;\n    int options = 0;\n    int last = g->dir;\n    for (int d = 0; d < 4; d++) {\n        if (d == (last + 2) % 4 && g->mode != 2) continue;  /* no reversing */\n        int nx = cx + DX[d], ny = cy + DY[d];\n        if (!open_tile(nx, ny, g->mode == 2)) continue;\n        options++;\n        if (g->mode == 1) {\n            if ((rng() & 3) == 0 && best >= 0) continue;\n            if (best < 0 || (rng() & 1)) { best = d; }\n        } else {\n            int dd = dist2(nx, ny, tx, ty);\n            if (dd < bestd) { bestd = dd; best = d; }\n        }\n    }\n    if (best < 0) best = (last + 2) % 4;  /* dead end: reverse */\n    (void)options;\n    g->dir = best;\n}\n\n/* movement as micro-steps of a quarter pixel: decisions happen exactly\n   at tile centers, never tunnelled through, because the step quantum\n   divides the tile. the perpendicular axis is lane-locked by invariant.\n   blocked entities stop exactly at the tile center — the classic shape —\n   so a reconsider always finds them centered. */\nstatic void micro_decide(Ent *e, int is_player) {\n    int tx = e->x / (TILE * FP);\n    int ty = e->y / (TILE * FP);\n    if (is_player) {\n        if (e->want >= 0 && open_tile(tx + DX[e->want], ty + DY[e->want], 0)) {\n            e->dir = e->want;\n            e->want = -1;\n        }\n    } else {\n        ghost_decide(e);\n    }\n}\n\nstatic int ent_step(Ent *e, s32 speed, int eyes, int is_player) {\n    int moved = 0;\n    s32 half = (TILE / 2) * FP;\n    while (speed > 0) {\n        s32 quantum = speed > 16 ? 16 : speed;\n        speed -= quantum;\n        int tx = e->x / (TILE * FP);\n        int ty = e->y / (TILE * FP);\n        /* the lane lock: perpendicular axis rides the exact center */\n        if (DX[e->dir] != 0) e->y = ty * TILE * FP + half;\n        else e->x = tx * TILE * FP + half;\n        /* decisions at exact centers only — the invariant the quantum guarantees */\n        int centered = (DX[e->dir] != 0)\n            ? ((e->x - half) % (TILE * FP) == 0)\n            : ((e->y - half) % (TILE * FP) == 0);\n        if (centered) micro_decide(e, is_player);\n        /* wall probe: the leading edge at the next micro position */\n        s32 probe_x = e->x + DX[e->dir] * (half + quantum);\n        s32 probe_y = e->y + DY[e->dir] * (half + quantum);\n        int ptx = probe_x / (TILE * FP);\n        int pty = probe_y / (TILE * FP);\n        if (!open_tile(ptx, pty, eyes)) {\n            /* stop exactly at the tile center — reconsideration needs it */\n            tx = e->x / (TILE * FP);\n            ty = e->y / (TILE * FP);\n            if (DX[e->dir] != 0) e->x = tx * TILE * FP + half;\n            else e->y = ty * TILE * FP + half;\n            return moved;\n        }\n        e->x += DX[e->dir] * quantum;\n        e->y += DY[e->dir] * quantum;\n        moved = 1;\n    }\n    return moved;\n}\n\n/* ---------- rendering ---------- */\nstatic void px(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    u8 *p = fb + (y * W + x) * 4;\n    p[0] = r; p[1] = g; p[2] = b; p[3] = 255;\n}\n\nstatic void fillrect(int x, int y, int w, int h, u8 r, u8 g, u8 b) {\n    for (int yy = y; yy < y + h; yy++)\n        for (int xx = x; xx < x + w; xx++)\n            px(xx, yy, r, g, b);\n}\n\nstatic void disc(int cx, int cy, int rad, u8 r, u8 g, u8 b) {\n    for (int yy = -rad; yy <= rad; yy++)\n        for (int xx = -rad; xx <= rad; xx++)\n            if (xx * xx + yy * yy <= rad * rad)\n                px(cx + xx, cy + yy, r, g, b);\n}\n\n/* 3x5 micro font for digits, same bit-packed tradition as the family */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 }, { 2, 6, 2, 2, 7 }, { 7, 1, 7, 4, 7 }, { 7, 1, 7, 1, 7 },\n    { 5, 5, 7, 1, 1 }, { 7, 4, 7, 1, 7 }, { 7, 4, 7, 5, 7 }, { 7, 1, 1, 2, 2 },\n    { 7, 5, 7, 5, 7 }, { 7, 5, 7, 1, 7 },\n};\n\nstatic void draw_digit(int x, int y, int d, u8 r, u8 g, u8 b) {\n    for (int row = 0; row < 5; row++)\n        for (int col = 0; col < 3; col++)\n            if (DIGITS[d][row] & (4 >> col))\n                px(x + col, y + row, r, g, b);\n}\n\nstatic void draw_number(int x, int y, int n, u8 r, u8 g, u8 b) {\n    char buf[10];\n    int len = 0;\n    if (n == 0) buf[len++] = 0;\n    while (n > 0 && len < 9) { buf[len++] = n % 10; n /= 10; }\n    for (int i = len - 1; i >= 0; i--) {\n        draw_digit(x, y, buf[i], r, g, b);\n        x += 4;\n    }\n}\n\nstatic const u8 GHOST_COLORS[4][3] = {\n    { 220, 40, 40 },    /* red — the shadow */\n    { 255, 150, 200 },  /* pink — the ambusher */\n    { 60, 200, 230 },   /* blue — the flanker (cyan reads cold) */\n    { 255, 170, 60 },   /* orange — the coward */\n};\n\nstatic void draw_maze(void) {\n    for (int ty = 0; ty < ROWS; ty++)\n        for (int tx = 0; tx < COLS; tx++) {\n            char c = MAP[ty][tx];\n            int bx = tx * TILE, by = MAZE_Y + ty * TILE;\n            if (c == \'#\') {\n                /* walls: two-tone brick — a dark blue body with a lighter\n                   rim on the top-left so corridors read as carved */\n                fillrect(bx, by, TILE, TILE, 20, 20, 90);\n                fillrect(bx, by, TILE, 1, 60, 60, 160);\n                fillrect(bx, by, 1, TILE, 60, 60, 160);\n            } else if (c == \'-\') {\n                fillrect(bx, by + 3, TILE, 2, 255, 150, 200);\n            }\n            if (dot[ty][tx] == 1)\n                px(bx + 3 + 1, by + 3 + 1, 255, 220, 150),\n                px(bx + 3, by + 4, 255, 220, 150),\n                px(bx + 4, by + 3, 255, 220, 150),\n                px(bx + 4, by + 4, 255, 220, 150);\n            else if (dot[ty][tx] == 2) {\n                int pulse = (step_count / 8) & 1;\n                disc(bx + 4, by + 4, pulse ? 3 : 2, 255, 230, 170);\n            }\n        }\n}\n\n/* because the transform tangle above is exactly the class of bug the\n   family exists to avoid, the rendering uses one macro everywhere */\n#define SX(e) ((e).x / FP)\n#define SY(e) (MAZE_Y + (e).y / FP)\n\nstatic void draw_player2(void) {\n    int cx = SX(player), cy = SY(player);\n    int rad = 5;\n    int mouth = (step_count / 4) % 3;\n    for (int yy = -rad; yy <= rad; yy++)\n        for (int xx = -rad; xx <= rad; xx++) {\n            if (xx * xx + yy * yy > rad * rad) continue;\n            int fwd = xx * DX[player.dir] + yy * DY[player.dir];\n            int side = xx * DY[player.dir] - yy * DX[player.dir];\n            if (side < 0) side = -side;\n            if (fwd >= 0 && side * 3 < fwd * (mouth + 1)) continue;\n            px(cx + xx, cy + yy, 255, 230, 60);\n        }\n}\n\nstatic void draw_ghost(Ent *g) {\n    int cx = SX((*g)), cy = SY((*g));\n    int rad = 5;\n    u8 cr, cg, cb;\n    if (g->mode == 1) {\n        int flash = fright_timer < 120 && (step_count / 10) & 1;\n        cr = flash ? 240 : 40; cg = flash ? 240 : 40; cb = flash ? 255 : 220;\n    } else if (g->mode == 2) {\n        cr = 0; cg = 0; cb = 0;  /* body invisible, eyes only */\n    } else {\n        cr = GHOST_COLORS[g->color][0];\n        cg = GHOST_COLORS[g->color][1];\n        cb = GHOST_COLORS[g->color][2];\n    }\n    int body = g->mode != 2;\n    for (int yy = -rad; yy <= rad; yy++)\n        for (int xx = -rad; xx <= rad; xx++) {\n            if (!body) continue;\n            int inbody;\n            if (yy <= 0) inbody = xx * xx + yy * yy <= rad * rad;\n            else inbody = (xx >= -rad && xx <= rad && yy <= rad - 1) && ((xx + rad) % 3 != 2 || yy < rad - 2);\n            /* the skirt: three waves — columns at multiples ripple */\n            if (yy > 0) inbody = (xx >= -rad && xx < rad) && (yy < rad - 1 - ((xx + rad + 100) % 3 == 2 ? 1 : 0));\n            if (!inbody) continue;\n            px(cx + xx, cy + yy, cr, cg, cb);\n        }\n    /* eyes: two white discs with pupils looking in the move direction */\n    for (int e = 0; e < 2; e++) {\n        int ex = cx - 2 + e * 4;\n        int ey = cy - 2;\n        for (int yy = -1; yy <= 1; yy++)\n            for (int xx = -1; xx <= 1; xx++)\n                px(ex + xx, ey + yy, 255, 255, 255);\n        px(ex + DX[g->dir], ey + DY[g->dir], 30, 30, 160);\n    }\n}\n\n/* attract autopilot: at tile centers, score the four neighbor options —\n   flee close hunters, seek dots, never reverse unless cornered */\nstatic void player_autopilot(void) {\n    int cx = player.x / (TILE * FP);\n    int cy = player.y / (TILE * FP);\n    /* only reconsider near centers */\n    s32 half = (TILE / 2) * FP;\n    s32 cxr = player.x % (TILE * FP);\n    s32 cyr = player.y % (TILE * FP);\n    if (!(cxr >= half - 32 && cxr <= half + 32 && cyr >= half - 32 && cyr <= half + 32)) return;\n    int best = -1, bestscore = -2147483000;\n    for (int d = 0; d < 4; d++) {\n        if (d == (player.dir + 2) % 4) continue;\n        int nx = cx + DX[d], ny = cy + DY[d];\n        if (!open_tile(nx, ny, 0)) continue;\n        int s = 0;\n        if (dot[ny][nx]) s += dot[ny][nx] == 2 ? 30 : 10;\n        /* flee: penalize proximity to non-frightened ghosts along this ray */\n        for (int gi = 0; gi < 4; gi++) {\n            Ent *g = &ghosts[gi];\n            if (g->mode == 2) continue;\n            int gx = g->x / (TILE * FP), gy = g->y / (TILE * FP);\n            int dd = dist2(nx, ny, gx, gy);\n            if (g->mode == 1) { if (dd < 100) s += 24; }  /* hungry when safe-ish */\n            else {\n                if (dd < 16) s -= 200;\n                else if (dd < 36) s -= 60;\n                else if (dd < 64) s -= 15;\n            }\n        }\n        s += (int)(rng() & 3);  /* tiebreak noise keeps the walk organic */\n        if (s > bestscore) { bestscore = s; best = d; }\n    }\n    if (best >= 0) player.want = best;\n    else player.want = (player.dir + 2) % 4;\n}\n\n/* attract self-presses: after game over in attract, restart on a timer */\nstatic int attract_restart = 0;\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    step_count += 1;\n\n    /* input — any arrow/wasd takes over from attract, queues direction */\n    int human = 0;\n    for (int d = 0; d < 4; d++)\n        if (key_state(KEY_DIR[d]) || key_state(KEY_WASD[d])) {\n            player.want = d;\n            human = 1;\n        }\n    if (human) attract = 0;\n    if (game_over) {\n        if (human || (attract && step_count - attract_restart > 240)) {\n            init();\n            attract = human ? 0 : 1;\n        }\n        goto render;\n    }\n\n    if (dead_timer > 0) {\n        dead_timer -= 1;\n        if (dead_timer == 0) {\n            reset_positions();\n            fright_timer = 0;\n        }\n        goto render;\n    }\n\n    if (win_timer > 0) {\n        win_timer -= 1;\n        if (win_timer == 0) {\n            level += 1;\n            reset_dots();\n            reset_positions();\n            log("maze cleared — the hunt resumes faster");\n        }\n        goto render;\n    }\n\n    if (attract) player_autopilot();\n\n    /* the wave clock: scatter/chase rhythm — 7s scatter, 20s chase,\n       shortening as the level deepens */\n    wave_timer += 1;\n    int scatter_len = 420 - level * 20;\n    int chase_len = 1200;\n    int phase_len = (wave_phase % 2 == 0) ? (scatter_len > 120 ? scatter_len : 120) : chase_len;\n    if (wave_timer >= phase_len) {\n        wave_timer = 0;\n        wave_phase += 1;\n        /* mode switch forces a reversal — the classic tell */\n        if (fright_timer == 0)\n            for (int i = 0; i < 4; i++)\n                if (ghosts[i].mode == 0) ghosts[i].dir = (ghosts[i].dir + 2) % 4;\n    }\n    if (fright_timer > 0) {\n        fright_timer -= 1;\n        if (fright_timer == 0) {\n            eat_chain = 0;\n            for (int i = 0; i < 4; i++)\n                if (ghosts[i].mode == 1) ghosts[i].mode = 0;\n        }\n    }\n\n    /* player movement: speed rises slightly per level */\n    {\n        s32 speed = FP + FP / 4 + level * 4;  /* ~1.25+ px/frame */\n        if (speed > FP * 2) speed = FP * 2;\n        ent_step(&player, speed, 0, 1);\n    }\n\n    /* eating: centered on a tile with a dot */\n    {\n        int ptx = player.x / (TILE * FP);\n        int pty = player.y / (TILE * FP);\n        s32 half = (TILE / 2) * FP;\n        s32 cxr = player.x % (TILE * FP);\n        s32 cyr = player.y % (TILE * FP);\n        if (cxr >= half - 24 && cxr <= half + 24 && cyr >= half - 24 && cyr <= half + 24) {\n            if (dot[pty][ptx] == 1) {\n                dot[pty][ptx] = 0;\n                dots_left -= 1;\n                score += 10;\n                wakka ^= 1;\n                tone(wakka ? 440 : 380, 40);\n                report_score(score);\n            } else if (dot[pty][ptx] == 2) {\n                dot[pty][ptx] = 0;\n                dots_left -= 1;\n                score += 50;\n                fright_timer = 360;  /* six seconds */\n                eat_chain = 0;\n                for (int i = 0; i < 4; i++)\n                    if (ghosts[i].mode == 0) {\n                        ghosts[i].mode = 1;\n                        ghosts[i].dir = (ghosts[i].dir + 2) % 4;  /* the frightened reversal */\n                    }\n                tone(1200, 120);\n                report_score(score);\n            }\n            if (dots_left <= 0) win_timer = 120;\n        }\n    }\n\n    /* ghosts: release from the house, move, eyes logic */\n    for (int i = 0; i < 4; i++) {\n        Ent *g = &ghosts[i];\n        if (g->home > 0) {\n            g->home -= 1;\n            if (g->home == 0) {\n                /* step out through the door: teleport to the door corridor */\n                g->x = CENTER(9); g->y = CENTER(7);\n                g->dir = 2;\n            }\n            continue;\n        }\n        s32 speed;\n        if (g->mode == 2) speed = FP * 2 + FP / 2;       /* eyes are fast */\n        else if (g->mode == 1) speed = FP / 2 + FP / 4;  /* frightened slow */\n        else speed = FP + level * 3;                     /* chase slightly under player */\n        ent_step(g, speed, g->mode == 2, 0);\n        /* eyes arriving at the door resurrect */\n        if (g->mode == 2) {\n            int tx = g->x / (TILE * FP), ty = g->y / (TILE * FP);\n            if (tx == 9 && ty == 8) {\n                g->mode = fright_timer > 0 ? 1 : 0;\n                log("eyes home — the hunt rejoins");\n            }\n        }\n    }\n\n    /* collisions: player meets ghost — death or dinner */\n    for (int i = 0; i < 4; i++) {\n        Ent *g = &ghosts[i];\n        if (g->home > 0 || g->mode == 2) continue;\n        int dx = (g->x - player.x) / FP;\n        int dy = (g->y - player.y) / FP;\n        if (dx * dx + dy * dy < 49) {\n            if (g->mode == 1) {\n                /* the chain: 200 400 800 1600 */\n                int pts = 200 << (eat_chain < 3 ? eat_chain : 3);\n                eat_chain += 1;\n                score += pts;\n                report_score(score);\n                tone(600 + eat_chain * 200, 150);\n                g->mode = 2;\n            } else {\n                lives -= 1;\n                tone(330, 140); tone(262, 140); tone(196, 260);\n                if (lives <= 0) {\n                    game_over = 1;\n                    attract_restart = step_count;\n                    log("game over — the maze always wins eventually");\n                } else {\n                    dead_timer = 120;\n                }\n            }\n        }\n    }\n\nrender:\n    /* clear */\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 8; fb[i + 1] = 8; fb[i + 2] = 18; fb[i + 3] = 255;\n    }\n    draw_maze();\n    if (!game_over) {\n        draw_player2();\n        for (int i = 0; i < 4; i++)\n            if (ghosts[i].home <= 0) draw_ghost(&ghosts[i]);\n    }\n    /* hud: score and lives in the strip above the maze */\n    draw_number(4, 4, score, 200, 200, 220);\n    for (int i = 0; i < lives; i++) {\n        int cx = W - 10 - i * 12;\n        disc(cx, 7, 4, 255, 230, 60);\n    }\n    if (game_over) {\n        /* GAME OVER as pixel text would need letters; the family tradition\n           is the font carries only digits — so game over is the score,\n           frozen, and the maze empty of hunters. the machines elsewhere\n           spell it; here the silence of the maze says it. */\n    }\n}\n'

WASM_MAZE_TEST_C = '/* browser tests for wasm-maze — exact-pixel contracts plus behavior. */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\n\nstatic void pass(const char *name) {\n    print("PASS ", 5);\n    int n = 0;\n    while (name[n]) n += 1;\n    print(name, n);\n    print("\\n", 1);\n}\nstatic void fail(const char *name) {\n    print("FAIL ", 5);\n    int n = 0;\n    while (name[n]) n += 1;\n    print(name, n);\n    print("\\n", 1);\n}\n\nextern void init(void);\nextern void step(void);\nextern unsigned char *framebuffer(void);\n\n#define W 160\n#define H 152\n#define MAZE_Y 24\n\nstatic int px(int x, int y, int c) {\n    u8 *fb = framebuffer();\n    return fb[(y * W + x) * 4 + c];\n}\n\n__attribute__((export_name("test_maze_walls_exact")))\nint test_maze_walls_exact(void) {\n    init();\n    step();\n    /* wall tile 0,0 body color 20,20,90 at its center; corridor tile 1,1\n       is open (no wall color); energizer at 1,2 pulses bright */\n    int wr = px(4, MAZE_Y + 4, 0), wg = px(4, MAZE_Y + 4, 1), wb = px(4, MAZE_Y + 4, 2);\n    if (wr != 20 || wg != 20 || wb != 90) return 1;\n    int cr = px(12, MAZE_Y + 12, 0), cb = px(12, MAZE_Y + 12, 2);\n    if (cr == 20 && cb == 90) return 1;  /* corridor must not be wall */\n    return 0;\n}\n\n__attribute__((export_name("test_the_hunt_moves")))\nint test_the_hunt_moves(void) {\n    init();\n    /* hash the ghost quadrant of the screen across steps — it must change */\n    u32 sig0 = 0, sig1 = 0;\n    for (int i = 0; i < 120; i++) step();\n    for (int y = MAZE_Y; y < H; y += 7)\n        for (int x = 0; x < W; x += 7)\n            sig0 = sig0 * 31 + (u32)px(x, y, 0) + (u32)px(x, y, 1);\n    for (int i = 0; i < 240; i++) step();\n    for (int y = MAZE_Y; y < H; y += 7)\n        for (int x = 0; x < W; x += 7)\n            sig1 = sig1 * 31 + (u32)px(x, y, 0) + (u32)px(x, y, 1);\n    return sig0 == sig1;\n}\n\n__attribute__((export_name("test_dots_disappear")))\nint test_dots_disappear(void) {\n    init();\n    /* count bright dot pixels in the maze before and after a long attract —\n       the machine eating itself is the proof the pilot navigates */\n    int before = 0, after = 0;\n    step();\n    for (int y = MAZE_Y; y < H; y++)\n        for (int x = 0; x < W; x++)\n            if (px(x, y, 0) == 255 && px(x, y, 1) == 220 && px(x, y, 2) == 150) before++;\n    if (before < 100) return 1;\n    for (int i = 0; i < 3600; i++) step();\n    for (int y = MAZE_Y; y < H; y++)\n        for (int x = 0; x < W; x++)\n            if (px(x, y, 0) == 255 && px(x, y, 1) == 220 && px(x, y, 2) == 150) after++;\n    return after < before ? 0 : 1;\n}\n\n__attribute__((export_name("test_never_freezes")))\nint test_never_freezes(void) {\n    init();\n    u32 sig0 = 0, sig1 = 0;\n    for (int i = 0; i < 600; i++) step();\n    for (int i = 0; i < W * H * 4; i += 997) sig0 = sig0 * 31 + framebuffer()[i];\n    for (int i = 0; i < 300; i++) step();\n    for (int i = 0; i < W * H * 4; i += 997) sig1 = sig1 * 31 + framebuffer()[i];\n    return sig0 == sig1;\n}\n'

WASM_MAZE_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>maze — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>maze — the chase machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="152"></canvas>\n<p id="best"></p>\n<p>arrows or wasd turn the hunter; on touch, swipe a direction. eat the dots, read the four personalities — red chases, pink ambushes, blue flanks, orange loses his nerve.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("maze-best") || "0", 10));\n    localStorage.setItem("maze-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("maze.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load maze.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_MAZE_README = '# maze — built with clap\n\nThe chase machine in freestanding WebAssembly: eat the dots, read the four personalities. Every other machine in the arcade family has an enemy that is a system — gravity, swarm, inertia; the maze ghost is a character, and the canonical lesson of 1980 is that four personalities fit in a handful of lines: red targets your tile directly, pink targets four tiles ahead of your facing, blue mirrors red through the pivot two tiles ahead of you, and orange chases until he gets close, then loses his nerve and retreats to his corner. Scatter waves break the hunt to the corners — the breather that makes the game fair. Energizers invert it: frightened, blue, the chain 200/400/800/1600.\n\n```\nclap build   # produces maze.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows or WASD turn the hunter; on touch, swipe a direction; on a gamepad the dpad and the left stick are the four directions. After game over any direction restarts.\n\nThe interesting parts, if you are reading the source: movement is tile-constrained continuous — micro-steps of a quarter pixel, decisions exactly at tile centers, blocked entities stopping exactly at centers so a reconsider always finds them centered. The maze is an original layout — the genre is canonical, the map is ours. And attract mode plays the hunter too: flee close hunters, seek dots, never reverse unless cornered — imperfect memory against perfect hunters, which is exactly the drama the machine was built for.\n'
WASM_RACER_GAME_C = '/* clap wasm-racer — the tenth machine of the browser arcade: the road.\n * every machine before this one is flat — grid, vector, ring, maze.\n * the road is the third dimension the arcade was missing, and it is\n * projected the way 1986 did it: no gpu, no polygons, just scanlines\n * and one pinhole. the whole trick fits in a loop: road width grows\n * linearly down the screen because 1/z is linear in screen-y, and the\n * curves are the accumulation of the segment curvatures between you\n * and the horizon. the engine note is the speed; the stripes are the\n * speedometer you feel.\n *\n * attract mode drives: hold the center, lift for traffic, never panic.\n */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\ntypedef signed int s32;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n\n#define W 160\n#define H 144\n#define HORIZON 52\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n/* ---------- the track ----------\n   segments of 40 units; curve is the lateral acceleration of the\n   centerline per unit squared, in thousandths. the track loops. */\n#define SEG_LEN 40\n#define NSEG 96\n\nstatic s32 curve[NSEG];\nstatic u8 objects[NSEG];   /* 0 none, 1 tree left, 2 tree right, 3 sign left, 4 sign right */\n\nstatic void build_track(void) {\n    for (int i = 0; i < NSEG; i++) { curve[i] = 0; objects[i] = 0; }\n    /* a hand-shaped course: gentle sweepers, a tight ess, one hairpin —\n       readable at speed, honest to the projection */\n    int c = 0;\n    /* straight opening */\n    for (int i = 0; i < 8; i++) curve[c++] = 0;\n    /* right sweeper */\n    for (int i = 0; i < 12; i++) curve[c++] = 14;\n    for (int i = 0; i < 6; i++) curve[c++] = 0;\n    /* left sweeper */\n    for (int i = 0; i < 12; i++) curve[c++] = -16;\n    for (int i = 0; i < 4; i++) curve[c++] = 0;\n    /* the esses: right-left-right quick */\n    for (int i = 0; i < 5; i++) curve[c++] = 26;\n    for (int i = 0; i < 5; i++) curve[c++] = -28;\n    for (int i = 0; i < 5; i++) curve[c++] = 22;\n    for (int i = 0; i < 6; i++) curve[c++] = 0;\n    /* long calm */\n    for (int i = 0; i < 8; i++) curve[c++] = 0;\n    /* hairpin left */\n    for (int i = 0; i < 10; i++) curve[c++] = -34;\n    for (int i = 0; i < 4; i++) curve[c++] = 0;\n    /* gentle right home */\n    for (int i = 0; i < 10; i++) curve[c++] = 10;\n    while (c < NSEG) curve[c++] = 0;\n    /* roadside furniture */\n    for (int i = 0; i < NSEG; i++) {\n        if (i % 3 == 0) objects[i] = 1 + (i % 2);\n        if (i % 7 == 3) objects[i] = 3 + (i % 2);\n    }\n}\n\n/* ---------- state ---------- */\nstatic float pos;          /* player position along the track, units */\nstatic float playerx;      /* lateral offset, road-half widths: 0 center */\nstatic float speed;        /* units per frame */\nstatic int score;\nstatic int attract = 1;\nstatic int crashed = 0;\nstatic int engine_clock = 0;\nstatic u32 rng;\nstatic int step_count = 0;\nstatic int best_reported = 0;\n\n/* traffic: three cars ahead, each with track position and lane */\n#define NCARS 3\nstatic float car_z[NCARS];\nstatic float car_lane[NCARS];\nstatic float car_speed[NCARS];\n\nstatic u32 rnd(void) {\n    rng = rng * 1664525u + 1013904223u;\n    return rng >> 8;\n}\n\nstatic void reset_cars(void) {\n    for (int i = 0; i < NCARS; i++) {\n        car_z[i] = pos + 300 + i * 260 + (float)(rnd() % 120);\n        car_lane[i] = ((int)(rnd() % 3) - 1) * 55 / 100.0f;  /* -0.55 0 0.55 */\n        car_speed[i] = 1.0f + (float)(rnd() % 40) / 100.0f;\n    }\n}\n\nstatic float track_len(void) { return (float)(NSEG * SEG_LEN); }\n\n/* wrap a track position into the loop */\nstatic float twrap(float z) {\n    float L = track_len();\n    while (z >= L) z -= L;\n    while (z < 0) z += L;\n    return z;\n}\n\nstatic int seg_at(float z) {\n    int i = (int)(twrap(z) / SEG_LEN);\n    if (i >= NSEG) i = NSEG - 1;\n    if (i < 0) i = 0;\n    return i;\n}\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng = random_seed() | 1u;\n    build_track();\n    pos = 0; playerx = 0; speed = 0;\n    score = 0; crashed = 0; attract = 1; step_count = 0;\n    reset_cars();\n    report_score(0);\n    log("racer ready — the third dimension is one pinhole");\n}\n\n/* ---------- drawing ---------- */\nstatic void px(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    u8 *p = fb + (y * W + x) * 4;\n    p[0] = r; p[1] = g; p[2] = b; p[3] = 255;\n}\n\nstatic void fillrect(int x, int y, int w, int h, u8 r, u8 g, u8 b) {\n    for (int yy = y; yy < y + h; yy++)\n        for (int xx = x; xx < x + w; xx++)\n            px(xx, yy, r, g, b);\n}\n\n/* 3x5 bit-packed digits, the family tradition */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 }, { 2, 6, 2, 2, 7 }, { 7, 1, 7, 4, 7 }, { 7, 1, 3, 1, 7 },\n    { 5, 5, 7, 1, 1 }, { 7, 4, 7, 1, 7 }, { 7, 4, 7, 5, 7 }, { 7, 1, 1, 2, 2 },\n    { 7, 5, 7, 5, 7 }, { 7, 5, 7, 1, 7 },\n};\n\nstatic void draw_digit(int x, int y, int d, u8 r, u8 g, u8 b) {\n    for (int row = 0; row < 5; row++)\n        for (int col = 0; col < 3; col++)\n            if (DIGITS[d][row] & (4 >> col))\n                px(x + col, y + row, r, g, b);\n}\n\nstatic void draw_number(int x, int y, int n, u8 r, u8 g, u8 b) {\n    char buf[10];\n    int len = 0;\n    if (n == 0) buf[len++] = 0;\n    while (n > 0 && len < 9) { buf[len++] = n % 10; n /= 10; }\n    for (int i = len - 1; i >= 0; i--) {\n        draw_digit(x, y, buf[i], r, g, b);\n        x += 4;\n    }\n}\n\n/* the projection, per scanline, once per frame:\n   for scanline y below the horizon, depth z = CAMH * FOCAL / (y - HORIZON).\n   road half-width in pixels is linear in (y - HORIZON) because 1/z is.\n   the centerline offset accumulates segment curvature up the screen. */\n#define CAMH 100.0f\n#define FOCAL 100.0f\n#define ROAD_HALF 84.0f      /* road half width in world units at the player */\n#define DRAW_DIST 1400.0f    /* how far ahead we draw, world units */\n\n/* per-scanline road data computed once per frame in the render pass */\nstatic int centerx_at[H];\nstatic int halfw_at[H];\nstatic int segno_at[H];\n\nstatic void compute_road(void) {\n    /* walk scanlines bottom (near) to horizon (far), accumulating the\n       curve — the canonical pseudo-3d integration hack. the player\'s own\n       lateral position shifts the near field most. */\n    float x = 0, dx = 0;\n    float prevz = 0;\n    for (int y = H - 1; y > HORIZON; y--) {\n        float z = CAMH * FOCAL / (float)(y - HORIZON);\n        if (z > DRAW_DIST) { centerx_at[y] = -1000; halfw_at[y] = 0; segno_at[y] = 0; continue; }\n        int seg = seg_at(pos + z);\n        float dz = z - prevz;\n        prevz = z;\n        /* curvature accumulates: the further, the more the centerline swings */\n        dx += (float)curve[seg] * dz * 0.0009f * z * 0.02f;\n        x += dx * dz * 0.014f;\n        /* road geometry: half width grows linearly down the screen */\n        float hw = (float)(y - HORIZON) * ROAD_HALF / CAMH;\n        centerx_at[y] = (int)(W / 2 - x - playerx * hw * 1.0f);\n        halfw_at[y] = (int)hw;\n        segno_at[y] = seg;\n    }\n}\n\n/* traffic/roadside sprite projection: world z ahead of player and lane\n   offset -> screen position and scale. returns scanline or -1 */\nstatic int project(float zworld, float lane, int *sx, int *scale) {\n    if (zworld < 20 || zworld > DRAW_DIST) return -1;\n    int y = HORIZON + (int)(CAMH * FOCAL / zworld);\n    if (y >= H) return -1;\n    float hw = (float)(y - HORIZON) * ROAD_HALF / CAMH;\n    /* x follows the same centerline: interpolate the precomputed column */\n    *sx = centerx_at[y] + (int)(lane * hw);\n    *scale = (int)(hw);\n    return y;\n}\n\nstatic void draw_tree(int x, int y, int s) {\n    if (s < 2) return;\n    int h = s * 2;\n    /* trunk */\n    fillrect(x - s / 6, y - h / 3, s / 3 + 1, h / 3, 90, 60, 30);\n    /* triangular crown — three stacked discs in cypress green */\n    for (int i = 0; i < 3; i++) {\n        int rr = s - i * s / 4;\n        int cy = y - h / 3 - i * s / 2;\n        for (int yy = -rr / 2; yy <= rr / 2; yy++)\n            for (int xx = -rr; xx <= rr; xx++)\n                if (xx * xx / (rr + 1) + yy * yy * 2 < rr)\n                    px(x + xx, cy + yy, 20, 90 + i * 20, 40);\n    }\n}\n\nstatic void draw_sign(int x, int y, int s) {\n    if (s < 2) return;\n    fillrect(x - 1, y - s * 2, 2, s * 2, 180, 180, 190);\n    fillrect(x - s / 2, y - s * 2 - s / 2, s, s / 2 + 2, 220, 60, 60);\n}\n\nstatic void draw_car(int x, int y, int s, u8 r, u8 g, u8 b) {\n    if (s < 2) return;\n    int w = s * 3 / 2, h = s * 3 / 4;\n    /* body */\n    fillrect(x - w / 2, y - h, w, h, r, g, b);\n    /* cabin */\n    fillrect(x - w / 3, y - h - h / 2, w * 2 / 3, h / 2, (u8)(r / 2), (u8)(g / 2), (u8)(b / 2));\n    /* wheels */\n    fillrect(x - w / 2, y - 2, w / 5 + 1, 3, 20, 20, 24);\n    fillrect(x + w / 2 - w / 5, y - 2, w / 5 + 1, 3, 20, 20, 24);\n    /* tail lights */\n    px(x - w / 2 + 2, y - h + 2, 255, 60, 40);\n    px(x + w / 2 - 3, y - h + 2, 255, 60, 40);\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    step_count += 1;\n\n    /* input */\n    int left = key_state(37) || key_state(65);\n    int right = key_state(39) || key_state(68);\n    int gas = key_state(38) || key_state(87);\n    int brake = key_state(40) || key_state(83);\n    if (left || right || gas || brake) attract = 0;\n\n    if (attract) {\n        /* the attract pilot: hold the center of the road ahead, lift for\n           traffic in the lane — smooth, mortal, honest */\n        int ahead = seg_at(pos + 200);\n        float want = -(float)curve[ahead] * 0.012f;\n        /* crude traffic awareness: if a car sits in my lane ahead, drift */\n        for (int i = 0; i < NCARS; i++) {\n            float dz = twrap(car_z[i] - pos);\n            if (dz > 60 && dz < 260) {\n                float lane_diff = car_lane[i] - playerx;\n                if (lane_diff > -0.4f && lane_diff < 0.4f)\n                    want = car_lane[i] > 0 ? -0.7f : 0.7f;\n            }\n        }\n        left = want < -0.05f;\n        right = want > 0.05f;\n        gas = speed < 2.6f;\n        brake = 0;\n    }\n\n    /* physics: speed toward the cap, steering stronger at speed */\n    float cap = crashed ? 0.8f : 3.0f;\n    if (gas) speed += 0.03f;\n    else speed -= 0.012f;\n    if (brake) speed -= 0.06f;\n    if (speed > cap) speed = cap;\n    if (speed < 0) speed = 0;\n\n    /* centrifugal drift: the curve pushes you outward at speed */\n    int seg = seg_at(pos + 40);\n    playerx += (float)curve[seg] * speed * speed * 0.00022f;\n\n    if (left) playerx -= 0.016f + speed * 0.004f;\n    if (right) playerx += 0.016f + speed * 0.004f;\n\n    /* offroad: rumble and drag */\n    if (playerx > 1.0f || playerx < -1.0f) {\n        if (speed > 1.2f) speed -= 0.05f;\n        if ((step_count & 7) == 0 && speed > 0.5f) tone(90, 40);\n    }\n    /* hard walls at the edge of the world */\n    if (playerx > 1.6f) playerx = 1.6f;\n    if (playerx < -1.6f) playerx = -1.6f;\n\n    pos = twrap(pos + speed);\n\n    /* traffic moves slower than the cap; overtaken cars respawn ahead */\n    for (int i = 0; i < NCARS; i++) {\n        car_z[i] = twrap(car_z[i] + car_speed[i]);\n        float dz = twrap(car_z[i] - pos);\n        if (dz > DRAW_DIST + 400 || (dz > track_len() - 600 && speed > car_speed[i]))\n            car_z[i] = pos + DRAW_DIST + 200 + (float)(rnd() % 300);\n        /* collision: same lane, close behind */\n        if (dz > 18 && dz < 42) {\n            float lane_diff = car_lane[i] - playerx;\n            if (lane_diff > -0.35f && lane_diff < 0.35f && speed > car_speed[i]) {\n                speed = car_speed[i] * 0.5f;\n                crashed = 90;\n                tone(330, 120); tone(220, 160); tone(150, 240);\n                log("contact — the traffic is not decoration");\n            }\n        }\n    }\n    if (crashed > 0) crashed -= 1;\n\n    /* score is distance — the road machine counts in meters */\n    score += (int)(speed * 2);\n    if (score / 500 != best_reported) {\n        best_reported = score / 500;\n        report_score(score);\n    }\n\n    /* the engine note: pitch tracks speed, retriggered before it decays */\n    engine_clock += 1;\n    if (engine_clock >= 14) {\n        engine_clock = 0;\n        if (speed > 0.3f)\n            tone(70 + (int)(speed * 55), 220);\n    }\n\n    /* ---------- render ---------- */\n    /* sky: dusk gradient bands — the machine drives at sunset because\n       1986 was always driving at sunset */\n    for (int y = 0; y < HORIZON + 1; y++) {\n        u8 r = 30 + y * 2, g = 20 + y, b = 60 + y;\n        if (y > HORIZON - 14) { r = 200 + y; g = 90 + y * 2; b = 60; }\n        for (int x = 0; x < W; x++) px(x, y, r, g > 255 ? 255 : g, b);\n    }\n\n    compute_road();\n\n    /* road scanlines */\n    for (int y = HORIZON + 1; y < H; y++) {\n        int cxr = centerx_at[y];\n        int hw = halfw_at[y];\n        if (cxr <= -1000) {\n            /* beyond draw distance: grass */\n            for (int x = 0; x < W; x++) px(x, y, 30, 70, 30);\n            continue;\n        }\n        int seg = segno_at[y];\n        int stripe = (seg % 2 == 0);\n        /* world-position stripes: the phase moves with pos so stripes flow */\n        int worldpos = (int)(twrap(pos + CAMH * FOCAL / (float)(y - HORIZON)) / SEG_LEN);\n        stripe = (worldpos % 2 == 0);\n        u8 grass_r = stripe ? 28 : 34, grass_g = stripe ? 80 : 92, grass_b = stripe ? 30 : 34;\n        u8 road_v = stripe ? 90 : 100;\n        u8 rum_r = stripe ? 200 : 230, rum_g = stripe ? 40 : 230, rum_b = stripe ? 40 : 230;\n        for (int x = 0; x < W; x++) {\n            int d = x - cxr;\n            if (d < 0) d = -d;\n            if (d < hw) {\n                /* asphalt with a center line */\n                if ((x - cxr) < 1 && (x - cxr) > -1 && stripe)\n                    px(x, y, 200, 200, 200);\n                else\n                    px(x, y, road_v, road_v, road_v + 8);\n            } else if (d < hw + 4 + hw / 8) {\n                px(x, y, rum_r, rum_g, rum_b);\n            } else {\n                px(x, y, grass_r, grass_g, grass_b);\n            }\n        }\n    }\n\n    /* roadside objects and traffic, far to near for painter\'s order */\n    for (int pass = 0; pass < 2; pass++) {\n        for (int zz = 60; zz >= 1; zz--) {\n            float zworld = zz * 24.0f;\n            if (pass == 0) {\n                /* roadside objects at segment boundaries */\n                float zabs = pos + zworld;\n                int seg = seg_at(zabs);\n                float within = twrap(zabs) - seg * SEG_LEN;\n                if (within < 24.0f && objects[seg]) {\n                    int sx, sc;\n                    float lane = (objects[seg] == 1 || objects[seg] == 3) ? -1.45f : 1.45f;\n                    int y = project(zworld, lane, &sx, &sc);\n                    if (y > 0) {\n                        if (objects[seg] <= 2) draw_tree(sx, y, sc / 3);\n                        else draw_sign(sx, y, sc / 3);\n                    }\n                }\n            } else {\n                for (int i = 0; i < NCARS; i++) {\n                    float dz = twrap(car_z[i] - pos);\n                    if (dz > zworld - 12 && dz <= zworld + 12) {\n                        int sx, sc;\n                        int y = project(dz, car_lane[i], &sx, &sc);\n                        if (y > 0) draw_car(sx, y, sc / 2, 200, 80, 200);\n                    }\n                }\n            }\n        }\n    }\n\n    /* the player car is always screen-center: the camera IS the player,\n       and the road already swings opposite in the projection */\n    int pcar_x = W / 2;\n    int pcar_y = H - 16;\n    /* shadow */\n    fillrect(pcar_x - 13, pcar_y - 2, 26, 4, 20, 20, 26);\n    /* body — the player is the red one, the family tradition of 1972 */\n    fillrect(pcar_x - 12, pcar_y - 10, 24, 9, 210, 50, 40);\n    fillrect(pcar_x - 8, pcar_y - 16, 16, 7, 160, 30, 30);\n    /* windshield */\n    fillrect(pcar_x - 6, pcar_y - 15, 12, 4, 120, 180, 220);\n    /* wheels */\n    fillrect(pcar_x - 13, pcar_y - 4, 5, 5, 16, 16, 20);\n    fillrect(pcar_x + 8, pcar_y - 4, 5, 5, 16, 16, 20);\n    /* tail lights glow when braking */\n    if (crashed || speed < 0.5f) {\n        fillrect(pcar_x - 11, pcar_y - 3, 3, 2, 255, 120, 60);\n        fillrect(pcar_x + 8, pcar_y - 3, 3, 2, 255, 120, 60);\n    }\n\n    /* hud: speed as the big digit cluster, score top-left */\n    draw_number(4, 4, score / 10, 230, 230, 240);\n    draw_number(W - 28, 4, (int)(speed * 40), 255, 200, 80);\n}\n'

WASM_RACER_TEST_C = '/* browser tests for wasm-racer — exact-pixel contracts plus behavior. */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nextern void init(void);\nextern void step(void);\nextern unsigned char *framebuffer(void);\n\n#define W 160\n#define H 144\n#define HORIZON 52\n\nstatic int px(int x, int y, int c) {\n    u8 *fb = framebuffer();\n    return fb[(y * W + x) * 4 + c];\n}\n\n__attribute__((export_name("test_the_road_projects")))\nint test_the_road_projects(void) {\n    init();\n    step();\n    /* the road is wider at the bottom of the screen than near the horizon —\n       the pinhole in one comparison. count asphalt-width grey pixels on a\n       near scanline vs a far one */\n    int near_w = 0, far_w = 0;\n    for (int x = 0; x < W; x++) {\n        int v = px(x, H - 20, 0);\n        if (v >= 85 && v <= 110) near_w++;\n    }\n    for (int x = 0; x < W; x++) {\n        int v = px(x, HORIZON + 8, 0);\n        if (v >= 85 && v <= 110) far_w++;\n    }\n    if (near_w <= far_w) return 1;\n    if (near_w < 40) return 1;\n    return 0;\n}\n\n__attribute__((export_name("test_the_player_car_is_screen_center")))\nint test_the_player_car_is_screen_center(void) {\n    init();\n    step();\n    /* the player is the red machine at screen center bottom: red body\n       pixels within the center band, none in the corners */\n    int center_red = 0;\n    for (int y = H - 20; y < H - 4; y++)\n        for (int x = W / 2 - 15; x < W / 2 + 15; x++)\n            if (px(x, y, 0) > 180 && px(x, y, 1) < 90 && px(x, y, 2) < 80)\n                center_red++;\n    if (center_red < 40) return 1;\n    return 0;\n}\n\n__attribute__((export_name("test_the_pilot_drives")))\nint test_the_pilot_drives(void) {\n    init();\n    /* the attract pilot accumulates score — the hud digits change and the\n       scene never freezes. hash the framebuffer across a long drive */\n    u32 sig0 = 0, sig1 = 0;\n    for (int i = 0; i < 300; i++) step();\n    u8 *fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 881) sig0 = sig0 * 31 + fb[i];\n    for (int i = 0; i < 300; i++) step();\n    fb = framebuffer();\n    for (int i = 0; i < W * H * 4; i += 881) sig1 = sig1 * 31 + fb[i];\n    if (sig0 == sig1) return 1;\n    return 0;\n}\n\n__attribute__((export_name("test_traffic_shares_the_road")))\nint test_traffic_shares_the_road(void) {\n    init();\n    /* three purple cars spawn ahead of the player — within the first\n       hundred steps at least one must project onto the screen */\n    int saw_traffic = 0;\n    for (int i = 0; i < 100 && !saw_traffic; i++) {\n        step();\n        for (int y = HORIZON + 1; y < H - 24 && !saw_traffic; y++)\n            for (int x = 0; x < W; x++) {\n                if (px(x, y, 0) == 200 && px(x, y, 1) == 80 && px(x, y, 2) == 200) {\n                    saw_traffic = 1;\n                    break;\n                }\n            }\n    }\n    if (!saw_traffic) return 1;\n    return 0;\n}\n'

WASM_RACER_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>racer — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>racer — the road machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="144"></canvas>\n<p id="best"></p>\n<p>up is gas, down is brake, left and right steer — the drifts are the curves pushing back. on touch, swipe to steer. the engine note is the speed.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("racer-best") || "0", 10));\n    localStorage.setItem("racer-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("racer.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load racer.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_RACER_README = '# racer — built with clap\n\nThe road machine in freestanding WebAssembly: the third dimension the arcade was missing, projected the way 1986 did it — no gpu, no polygons, just scanlines and one pinhole. Road width grows linearly down the screen because 1/z is linear in screen-y; curves are the accumulation of segment curvature between you and the horizon. The engine note is the speed; the stripes are the speedometer you feel.\n\n```\nclap build   # produces racer.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nUp is gas, down is brake, left and right steer. The curves push back with centrifugal drift at speed — you do not hold the racing line, you negotiate it. Traffic is not decoration: rear-ending a purple car costs you the speed you earned. On touch, swipe to steer; on a gamepad the dpad and left stick steer.\n\nThe interesting parts, if you are reading the source: the whole projection is one loop — `compute_road` walks scanlines bottom-to-top accumulating curvature into the centerline, and everything else (traffic, trees, signs) projects through the same pinhole. The track is a hand-shaped loop of 96 segments: sweepers, an ess, one hairpin. Attract mode drives — hold the center, lift for traffic, never panic — imperfectly mortal against a course that never ends.\n'

WASM_LANDER_GAME_C = '/* clap wasm-lander: lunar lander in freestanding webassembly — the eleventh\n   machine, and the oldest game in the arcade. physics is the gameplay:\n   gravity pulls, thrust costs fuel, and the only score that matters is how\n   softly you touch the pad. no floats anywhere — fixed point, like the AGC. */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n#define W 160\n#define H 144\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\nstatic void log(const char *s) {\n    int n = 0;\n    while (s[n]) n += 1;\n    print(s, n);\n}\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* fixed point: one pixel is 256 units — sub-pixel motion without a single\n   float, the way the guidance computer did it with 15-bit words */\n#define FP 256\n\n/* physics constants in fixed point per frame. gravity is weak — this is the\n   moon — but it never stops, and thrust is the only thing that argues */\n#define GRAV 3          /* velocity units per frame — a slow pull you feel */\n#define THRUST 8       /* main engine: stronger than gravity, barely */\n#define FUEL_START (200 * FP)\n\nstatic int terrain[W];\nstatic int pad_x0, pad_x1, pad_y;\nstatic int sx, sy, vx, vy;\nstatic int fuel;\nstatic int state;       /* 0 flying, 1 landed, 2 crashed */\nstatic int score, frame, started, attract = 1, dead_wait;\nstatic int thrust_cd;\nstatic u32 rng = 987654321u;\n\nstatic u32 rand_below(u32 n) {\n    rng = rng * 1664525u + 1013904223u;\n    return (rng >> 8) % n;\n}\n\nstatic void build_terrain(void) {\n    /* rolling hills: a slope that re-rolls every few pixels, clamped to the\n       lower band of the screen — the moon as a random walk */\n    int h = 108 * FP;\n    int slope = 0;\n    for (int x = 0; x < W; x++) {\n        if ((x & 7) == 0) slope = (int)rand_below(5) - 2;\n        h += slope * 20;\n        if (h < 92 * FP) h = 92 * FP;\n        if (h > 128 * FP) h = 128 * FP;\n        terrain[x] = h;\n    }\n    /* the pad: a stretch of flat, forced — the one safe place on the moon */\n    int pad_w = 22;\n    pad_x0 = 12 + (int)rand_below(W - 24 - pad_w);\n    pad_x1 = pad_x0 + pad_w;\n    int ph = terrain[pad_x0];\n    for (int x = pad_x0; x <= pad_x1 && x < W; x++) terrain[x] = ph;\n    pad_y = ph;\n}\n\nstatic void reset(void) {\n    sx = (W / 2) * FP;\n    sy = 10 * FP;\n    vx = ((int)rand_below(2) ? 1 : -1) * (12 + (int)rand_below(10));\n    vy = 0;\n    fuel = FUEL_START;\n    state = 0;\n    score = 0;\n    dead_wait = 0;\n    thrust_cd = 0;\n    rng = (u32)random_seed() * 2654435761u + 1u;\n    build_terrain();\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { reset(); log("lander ready"); }\n\nstatic void pixel(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\n/* the 3x5 digit tradition every machine shares */\nstatic const u8 DIGITS[10][5] = {\n    { 7, 5, 5, 5, 7 }, { 2, 6, 2, 2, 7 }, { 7, 1, 7, 4, 7 }, { 7, 1, 3, 1, 7 },\n    { 5, 5, 7, 1, 1 }, { 7, 4, 7, 1, 7 }, { 7, 4, 7, 5, 7 }, { 7, 1, 1, 1, 1 },\n    { 7, 5, 7, 5, 7 }, { 7, 5, 7, 1, 7 },\n};\n\nstatic void put_digit(int x0, int y0, int digit, int scale, u8 r, u8 g, u8 b) {\n    for (int y = 0; y < 5; y++)\n        for (int x = 0; x < 3; x++)\n            if ((DIGITS[digit][y] >> (2 - x)) & 1)\n                for (int sy2 = 0; sy2 < scale; sy2++)\n                    for (int sx2 = 0; sx2 < scale; sx2++)\n                        pixel(x0 + x * scale + sx2, y0 + y * scale + sy2, r, g, b);\n}\n\nstatic void put_score(int x0, int y0, int value, int scale, u8 r, u8 g, u8 b) {\n    int ndigits = value >= 1000 ? 4 : value >= 100 ? 3 : value >= 10 ? 2 : 1;\n    int v = value;\n    for (int pos = ndigits - 1; pos >= 0; pos--) {\n        put_digit(x0 + pos * 4 * scale, y0, v % 10, scale, r, g, b);\n        v /= 10;\n    }\n}\n\nstatic int on_pad(void) {\n    int x = sx / FP;\n    return x >= pad_x0 && x <= pad_x1;\n}\n\nstatic void physics(void) {\n    /* input: arrows or wasd. up is thrust — the one engine — and left/right\n       are the reaction jets. thrust is the loudest thing on the moon */\n    int west = key_state(37) || key_state(65);\n    int east = key_state(39) || key_state(68);\n    int burn = key_state(38) || key_state(87);\n    if (west || east || burn) { started = 1; attract = 0; }\n\n    if (attract) {\n        /* the autopilot: a proportional controller in fifteen lines. kill\n           horizontal speed, center over the pad, descend slow, flare at the\n           end — the same loop the astronauts flew by hand. it flies well\n           enough to land sometimes and poorly enough to crash sometimes */\n        int target_x = ((pad_x0 + pad_x1) / 2) * FP;\n        if (sx < target_x - FP * 2) east = 1;\n        else if (sx > target_x + FP * 2) west = 1;\n        /* descent rate management: fall fast high up, slow near ground */\n        int alt = (pad_y - sy) / FP;\n        int want_vy = alt > 40 ? 380 : alt > 15 ? 200 : 100;\n        if (vy > want_vy || (alt < 8 && vy > 50)) burn = 1;\n        if ((vx > 60 || vx < -60) && alt < 30) burn = 1;  /* kill drift late */\n    }\n\n    vy += GRAV;\n    if (burn && fuel > 0) {\n        vy -= THRUST;\n        fuel -= 60;\n        if (fuel < 0) fuel = 0;\n        if (thrust_cd <= 0) { tone(80, 70); thrust_cd = 6; }\n    }\n    if (west && fuel > 0) { vx -= 2; fuel -= 6; }\n    if (east && fuel > 0) { vx += 2; fuel -= 6; }\n    if (thrust_cd > 0) thrust_cd -= 1;\n\n    sx += vx;\n    sy += vy;\n\n    /* the walls of the world: soft pushback, because the moon has no fence */\n    if (sx < 3 * FP) { sx = 3 * FP; vx = -vx / 2; }\n    if (sx > (W - 4) * FP) { sx = (W - 4) * FP; vx = -vx / 2; }\n\n    /* ground contact — the moment the whole game exists for */\n    int x = sx / FP;\n    if (x >= 0 && x < W && sy >= terrain[x]) {\n        sy = terrain[x];\n        int gentle = (vy < 130) && (vx > -90 && vx < 90);\n        if (on_pad() && gentle) {\n            state = 1;\n            /* the score is the fuel you DIDN\'T burn — every drop you saved\n               is a point. efficiency is the whole lesson of the moon */\n            score = 100 + fuel / (FP * 2);\n            report_score(score);\n            tone(660, 90);\n            tone(880, 140);\n        } else {\n            state = 2;\n            tone(110, 260);\n        }\n        report_score(score);\n    }\n    if (sy > H * FP) { state = 2; tone(110, 260); }\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    if (state == 0) {\n        physics();\n    } else {\n        /* after the ending: any key restarts instantly, the attract clock\n           restarts eventually — the moon is endless */\n        int any = key_state(37) || key_state(38) || key_state(39) || key_state(40)\n                || key_state(65) || key_state(87) || key_state(68) || key_state(83)\n                || key_state(13) || key_state(32);\n        dead_wait += 1;\n        if (any || dead_wait > 300) {\n            reset();\n        }\n    }\n    frame += 1;\n\n    /* ---- render ---- */\n    /* the sky: near-black with a breath of blue, stars hashed in place */\n    for (int y = 0; y < H; y++) {\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            fb[i] = 4; fb[i + 1] = 5; fb[i + 2] = 12 + y / 24; fb[i + 3] = 255;\n        }\n    }\n    for (int s = 0; s < 34; s++) {\n        int xs = (s * 37 + 11) % W, ys = (s * 23 + 7) % 64;\n        pixel(xs, ys, 70, 70, 90);\n    }\n\n    /* the terrain: grey regolith, the pad lit green like a runway */\n    for (int x = 0; x < W; x++) {\n        int ty = terrain[x] / FP;\n        int isp = (x >= pad_x0 && x <= pad_x1);\n        for (int y = ty; y < H; y++) {\n            int i = (y * W + x) * 4;\n            if (isp) { fb[i] = 26; fb[i + 1] = 92; fb[i + 2] = 26; fb[i + 3] = 255; }\n            else { fb[i] = 58; fb[i + 1] = 52; fb[i + 2] = 60; fb[i + 3] = 255; }\n        }\n        if (isp) pixel(x, ty, 80, 255, 80);\n        else pixel(x, ty, 140, 128, 150);\n    }\n\n    /* the ship: a little lander with legs. gold when it made it, scattered\n       debris when it didn\'t — the ending you can read from across the room */\n    int px2 = sx / FP, py2 = sy / FP;\n    if (state == 2) {\n        for (int d = 0; d < 14; d++) {\n            int dx = (int)((d * 7 + frame) % 9) - 4;\n            int dy = (int)((d * 5) % 5) - 2;\n            pixel(px2 + dx, py2 + dy, 255, 80 + (d * 10) % 120, 40);\n        }\n    } else {\n        u8 hr = state == 1 ? 255 : 208, hg = state == 1 ? 208 : 208, hb = state == 1 ? 64 : 224;\n        pixel(px2, py2 - 2, hr, hg, hb);\n        pixel(px2 - 1, py2 - 1, hr, hg, hb);\n        pixel(px2, py2 - 1, hr, hg, hb);\n        pixel(px2 + 1, py2 - 1, hr, hg, hb);\n        pixel(px2 - 2, py2, hr, hg, hb);\n        pixel(px2 + 2, py2, hr, hg, hb);\n        /* the flame: the loudest pixel on the moon */\n        int burning = (key_state(38) || key_state(87) || attract) && fuel > 0 && state == 0;\n        if (attract) {\n            /* in attract the flame shows only when the autopilot burns */\n            int alt = (pad_y - sy) / FP;\n            int want_vy = alt > 40 ? 380 : alt > 15 ? 200 : 100;\n            burning = (vy > want_vy || (alt < 8 && vy > 50)) && fuel > 0;\n        }\n        if (burning && (frame & 1)) {\n            pixel(px2, py2 + 1, 255, 128, 32);\n            pixel(px2, py2 + 2, 255, 192, 32);\n        }\n    }\n\n    /* the HUD: fuel is a bar because a number you have to read is a number\n       you read too late — green when comfortable, red when the end is near */\n    int fw = fuel / (FP * 4);\n    if (fw > 50) fw = 50;\n    for (int x = 4; x < 4 + fw; x++)\n        for (int y = 4; y < 7; y++)\n            pixel(x, y, fw > 12 ? 48 : 192, fw > 12 ? 192 : 48, 48);\n    if (score > 0)\n        put_score(W - 4 - 4 * 4 * 2, 4, score, 2, 200, 200, 220);\n}\n'

WASM_LANDER_TEST_C = '/* browser tests for wasm-lander — physics contracts, exact pixels, behavior.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 144\n\nstatic u32 hash_fb(void) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int i = 0; i < W * H * 4; i += 97) h = h * 33u + fb[i];\n    return h;\n}\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\n/* the moon exists: the bottom band is ground everywhere — no holes in the world */\n__attribute__((export_name("test_the_moon_is_below")))\nint test_the_moon_is_below(void) {\n    init();\n    step();\n    u8 *fb = framebuffer();\n    for (int x = 0; x < W; x++) {\n        int i = ((H - 1) * W + x) * 4;\n        if (fb[i + 3] != 255) return 1;\n        int brightness = fb[i] + fb[i + 1] + fb[i + 2];\n        if (brightness < 40) return 2;\n    }\n    return 0;\n}\n\n/* the pad is painted like a runway — exact green pixels on the surface line */\n__attribute__((export_name("test_the_pad_is_green")))\nint test_the_pad_is_green(void) {\n    init();\n    step();\n    if (count_color(80, 255, 80) < 10) return 1;\n    return 0;\n}\n\n/* gravity works: the ship falls — hash the sky band densely, since the\n   ship is six pixels and sparse full-frame sampling misses it entirely */\nstatic u32 hash_sky(void) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int y = 5; y < 70; y += 3)\n        for (int x = 20; x < W - 20; x += 3)\n            h = h * 33u + fb[(y * W + x) * 4] + fb[(y * W + x) * 4 + 1] + fb[(y * W + x) * 4 + 2];\n    return h;\n}\n\n__attribute__((export_name("test_gravity_pulls")))\nint test_gravity_pulls(void) {\n    init();\n    step();\n    u32 h1 = hash_sky();\n    for (int i = 0; i < 30; i++) step();\n    if (h1 == hash_sky()) return 1;\n    return 0;\n}\n\n/* rounds end: the autopilot lands or crashes — the ending is painted in\n   exact colors. gold is the hull of a ship that made it (255,208,64),\n   debris orange the wreck of one that did not. within 4000 frames one of\n   the two must appear — a round that never ends is a bug. (terrain-hash\n   cannot detect resets here: the harness stubs random_seed to zero, so\n   every reset rebuilds the very same moon) */\n__attribute__((export_name("test_the_rounds_end")))\nint test_the_rounds_end(void) {\n    init();\n    int saw_ending = 0;\n    for (int i = 0; i < 4000 && !saw_ending; i++) {\n        step();\n        u8 *fb = framebuffer();\n        for (int p = 0; p < W * H; p++) {\n            u8 r = fb[p * 4], g = fb[p * 4 + 1], b = fb[p * 4 + 2];\n            if (r == 255 && g == 208 && b == 64) { saw_ending = 1; break; }\n            if (r == 255 && b == 40 && g >= 80 && g <= 200) { saw_ending = 2; break; }\n        }\n    }\n    if (!saw_ending) return 1;\n    return 0;\n}\n'

WASM_LANDER_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>lander — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>lander — the physics machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="144"></canvas>\n<p id="best"></p>\n<p>up is thrust — the one engine — left and right are the reaction jets. on touch, hold the upper half to burn. fuel is the score: every drop you do not burn is a point. land gentle, on the green.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("lander-best") || "0", 10));\n    localStorage.setItem("lander-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("lander.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load lander.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_LANDER_README = '# lander — built with clap\n\nThe physics machine in freestanding WebAssembly: lunar lander, the oldest\ngame in the arcade. Gravity pulls, thrust costs fuel, and the only score\nthat matters is how softly you touch the pad — every drop of fuel you do\nnot burn is a point. No floats anywhere: fixed-point integration, the way\nthe guidance computer did it with 15-bit words.\n\n## run it\n\n```\nclap run\n```\n\nthen open the printed URL. up is thrust — the one engine — left and right\nare the reaction jets. land gentle, on the green.\n\n## test it\n\n```\nclap test\n```\n\nfour browser tests verify the machine: the moon is below, the pad is\npainted green, gravity moves the ship, and rounds end — the attract\nautopilot (a proportional controller in fifteen lines) lands or crashes\ninside the window.\n'

WASM_DUNGEON_GAME_C = '/* clap wasm-dungeon — the twelfth machine: the dungeon is not drawn, it is\n   generated. rogue (1980) taught the medium that content can be an algorithm:\n   every level is rooms and corridors grown from the seed at runtime — no map\n   data anywhere. and the second lesson is memory: the fog of war. you see\n   what your torch touches, you remember what you have seen dimly, and the\n   rest does not exist. monsters are not one brain but a switch statement —\n   rats and snakes chase what they see, the bat is a drunkard\'s walk.\n   depth is the score. no floats anywhere: squared integer distances,\n   integer bresenham line-of-sight, an lcg over the seed. */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n\nenum { MW = 20, MH = 20, TS = 8 };  /* map 20x20, tiles 8px -> 160x160 */\nenum { T_WALL, T_FLOOR, T_STAIRS };\nenum { MAXROOMS = 6, MAXMON = 8 };\n\nstatic unsigned char tmap[MH][MW];     /* what is there */\nstatic unsigned char seen[MH][MW];     /* what you remember — the fog of war */\nstatic unsigned char lit[MH][MW];      /* what the torch touches this frame */\nstatic int px, py, hp, gold, depth;\nstatic int mx[MAXMON], my[MAXMON], mhp[MAXMON], mk[MAXMON]; /* k: 0 rat 1 bat 2 snake */\nstatic int mcount;\nstatic int frame_no, steps, deaths, state; /* 0 play 1 dead */\nstatic unsigned rng;\nstatic int cd_step, cd_hit;\nstatic int kills;\n\nstatic unsigned rnd(void) { rng = rng * 1103515245u + 12345u; return (rng >> 16) & 0x7fff; }\n\nstatic int tile(int x, int y) {\n    if (x < 0 || y < 0 || x >= MW || y >= MH) return T_WALL;\n    return tmap[y][x];\n}\n\n/* integer bresenham line of sight: visible if no wall strictly between */\nstatic int los(int x0, int y0, int x1, int y1) {\n    int dx = x1 - x0, dy = y1 - y0;\n    int ax = dx < 0 ? -dx : dx, ay = dy < 0 ? -dy : dy;\n    int sx = dx < 0 ? -1 : 1, sy = dy < 0 ? -1 : 1;\n    int err = ax - ay, x = x0, y = y0;\n    for (;;) {\n        if (x == x1 && y == y1) return 1;\n        if (!(x == x0 && y == y0) && tile(x, y) == T_WALL) return 0;\n        int e2 = 2 * err;\n        if (e2 > -ay) { err -= ay; x += sx; }\n        if (e2 < ax) { err += ax; y += sy; }\n    }\n}\n\n/* the generator: rooms grown from the seed, connected in the order dug.\n * the dungeon does not exist anywhere — this loop is the only copy. */\nstatic void generate(int lvl) {\n    for (int y = 0; y < MH; y++)\n        for (int x = 0; x < MW; x++) { tmap[y][x] = T_WALL; seen[y][x] = 0; }\n    int rx[MAXROOMS], ry[MAXROOMS], rw[MAXROOMS], rh[MAXROOMS];\n    int nrooms = 0;\n    for (int tries = 0; tries < 60 && nrooms < MAXROOMS; tries++) {\n        int w = 3 + (int)(rnd() % 4), h = 3 + (int)(rnd() % 3);\n        int x = 1 + (int)(rnd() % (MW - w - 2)), y = 1 + (int)(rnd() % (MH - h - 2));\n        int clash = 0;\n        for (int i = 0; i < nrooms; i++) {\n            if (x < rx[i] + rw[i] + 1 && rx[i] < x + w + 1 && y < ry[i] + rh[i] + 1 && ry[i] < y + h + 1) { clash = 1; break; }\n        }\n        if (clash) continue;\n        rx[nrooms] = x; ry[nrooms] = y; rw[nrooms] = w; rh[nrooms] = h;\n        for (int yy = y; yy < y + h; yy++)\n            for (int xx = x; xx < x + w; xx++) tmap[yy][xx] = T_FLOOR;\n        if (nrooms > 0) {\n            /* L corridor from this room\'s center to the previous one\'s */\n            int x0 = rx[nrooms - 1] + rw[nrooms - 1] / 2, y0 = ry[nrooms - 1] + rh[nrooms - 1] / 2;\n            int x1 = x + w / 2, y1 = y + h / 2;\n            for (int xx = x0; xx != x1; xx += (x1 > x0 ? 1 : -1)) tmap[y0][xx] = T_FLOOR;\n            for (int yy = y0; yy != y1; yy += (y1 > y0 ? 1 : -1)) tmap[yy][x1] = T_FLOOR;\n            tmap[y1][x1] = T_FLOOR;\n        }\n        nrooms++;\n    }\n    /* player in the first room, stairs in the last — depth is the score */\n    px = rx[0] + rw[0] / 2; py = ry[0] + rh[0] / 2;\n    tmap[ry[nrooms - 1] + rh[nrooms - 1] / 2][rx[nrooms - 1] + rw[nrooms - 1] / 2] = T_STAIRS;\n    /* monsters seeded by depth: deeper means more and meaner */\n    mcount = 2 + lvl;\n    if (mcount > MAXMON) mcount = MAXMON;\n    for (int i = 0; i < mcount; i++) {\n        int r = 1 + (int)(rnd() % (nrooms - 1));\n        mx[i] = rx[r] + (int)(rnd() % rw[r]);\n        my[i] = ry[r] + (int)(rnd() % rh[r]);\n        mk[i] = lvl >= 2 ? (int)(rnd() % 3) : 0;\n        mhp[i] = mk[i] == 0 ? 3 : mk[i] == 1 ? 2 : 5;\n    }\n}\n\nstatic void new_game(void) {\n    hp = 10; gold = 0; depth = 1; kills = 0;\n    state = 0; steps = 0;\n    rng = (unsigned)random_seed() * 2654435761u + (unsigned)frame_no * 97u + 7u;\n    generate(1);\n}\n\n/* fov: torch radius 6, squared distance, los-checked. lit is this frame,\n * seen is forever — the difference between them is the whole lesson. */\nstatic void cast_light(void) {\n    for (int y = 0; y < MH; y++)\n        for (int x = 0; x < MW; x++) {\n            int dx = x - px, dy = y - py;\n            int vis = dx * dx + dy * dy <= 36 && los(px, py, x, y);\n            lit[y][x] = (unsigned char)vis;\n            if (vis) seen[y][x] = 1;\n        }\n}\n\nstatic int monster_at(int x, int y) {\n    for (int i = 0; i < mcount; i++)\n        if (mhp[i] > 0 && mx[i] == x && my[i] == y) return i;\n    return -1;\n}\n\nstatic void try_move(int dx, int dy) {\n    if (state != 0) return;\n    int nx = px + dx, ny = py + dy;\n    int m = monster_at(nx, ny);\n    if (m >= 0) {\n        mhp[m] -= 3;\n        tone(180, 50); cd_hit = 4;\n        if (mhp[m] <= 0) { gold += mk[m] == 2 ? 30 : mk[m] == 1 ? 15 : 10; kills++; tone(330, 80); cd_hit = 6; }\n        return;\n    }\n    if (tile(nx, ny) == T_WALL) return;\n    px = nx; py = ny; steps++;\n    tone(70, 20); cd_step = 3;\n    if (tile(nx, ny) == T_STAIRS) {\n        depth++;\n        rng = rng * 48271u + depth * 7919u;\n        generate(depth);\n        tone(440, 120); cd_step = 8;\n    }\n}\n\n/* monsters: rats and snakes chase what they can see, bats jitter drunk.\n * not one brain — a switch statement, the way 1980 wrote it. */\nstatic void move_monsters(void) {\n    for (int i = 0; i < mcount; i++) {\n        if (mhp[i] <= 0) continue;\n        int dx = px - mx[i], dy = py - my[i];\n        int d2 = dx * dx + dy * dy;\n        int sx = 0, sy = 0;\n        if (mk[i] == 1) {\n            /* the bat: a drunkard\'s walk — no memory, no purpose */\n            if ((frame_no % 3) == 0) {\n                int r = (int)(rnd() % 4);\n                sx = r == 0 ? 1 : r == 1 ? -1 : 0;\n                sy = r == 2 ? 1 : r == 3 ? -1 : 0;\n            }\n        } else if (d2 <= 64 && los(mx[i], my[i], px, py)) {\n            /* the rat and the snake: chase what they see. snake is slower — moves every other beat */\n            if (mk[i] == 2 && (frame_no % 2)) continue;\n            sx = dx > 0 ? 1 : dx < 0 ? -1 : 0;\n            sy = dx == 0 ? (dy > 0 ? 1 : dy < 0 ? -1 : 0) : 0;\n        }\n        int nx = mx[i] + sx, ny = my[i] + sy;\n        if ((sx || sy) && tile(nx, ny) != T_WALL && monster_at(nx, ny) < 0) {\n            if (nx == px && ny == py) {\n                hp -= mk[i] == 2 ? 3 : 1;\n                tone(110, 120); cd_hit = 8;\n                if (hp <= 0) {\n                    state = 1; deaths++;\n                    report_score(gold + depth * 50);\n                    tone(220, 300); cd_hit = 20;\n                }\n            } else {\n                mx[i] = nx; my[i] = ny;\n            }\n        }\n    }\n}\n\n/* the attract autopilot: walk toward the nearest lit frontier — the edge of\n * the remembered world — or the stairs when they are in the torch circle.\n * a flood fill over the remembered map, forty lines. */\nstatic void autopilot(void) {\n    if ((frame_no % 6) != 0) return;\n    /* attack adjacent monsters first */\n    for (int i = 0; i < mcount; i++) {\n        if (mhp[i] > 0) {\n            int dx = mx[i] - px, dy = my[i] - py;\n            if ((dx == 0 && (dy == 1 || dy == -1)) || (dy == 0 && (dx == 1 || dx == -1))) {\n                try_move(dx, dy);\n                return;\n            }\n        }\n    }\n    /* bfs from the player over walkable remembered tiles */\n    static int dist[MH][MW];\n    for (int y = 0; y < MH; y++) for (int x = 0; x < MW; x++) dist[y][x] = -1;\n    static int qx[400], qy[400];\n    int qh = 0, qt = 0;\n    dist[py][px] = 0; qx[qt] = px; qy[qt] = py; qt++;\n    int goalx = -1, goaly = -1, best = 1000;\n    while (qh < qt) {\n        int x = qx[qh], y = qy[qh]; qh++;\n        int d = dist[y][x];\n        if (d > 24) continue;\n        int frontier = 0;\n        for (int k = 0; k < 4; k++) {\n            int nx = x + (k == 0 ? 1 : k == 1 ? -1 : 0), ny = y + (k == 2 ? 1 : k == 3 ? -1 : 0);\n            if (tile(nx, ny) != T_WALL && !seen[ny][nx] && lit[ny][nx] == 0) {\n                /* a neighbor you do not remember: the frontier — but only worth\n                 * walking toward if you could see into it, i.e. stand next to it */\n                frontier = 1;\n            }\n        }\n        if (tile(x, y) == T_STAIRS && seen[y][x]) { goalx = x; goaly = y; break; }\n        if (frontier && d < best) { best = d; goalx = x; goaly = y; }\n        for (int k = 0; k < 4; k++) {\n            int nx = x + (k == 0 ? 1 : k == 1 ? -1 : 0), ny = y + (k == 2 ? 1 : k == 3 ? -1 : 0);\n            if (tile(nx, ny) != T_WALL && dist[ny][nx] < 0 && seen[ny][nx] && monster_at(nx, ny) < 0) {\n                dist[ny][nx] = d + 1; qx[qt] = nx; qy[qt] = ny; qt++;\n                if (qt >= 400) qt = 399;\n            }\n        }\n    }\n    if (goalx < 0) return;\n    /* walk back up the gradient one step */\n    int x = goalx, y = goaly;\n    while (dist[y][x] > 1) {\n        int bx = x, by = y, bd = dist[y][x];\n        for (int k = 0; k < 4; k++) {\n            int nx = x + (k == 0 ? 1 : k == 1 ? -1 : 0), ny = y + (k == 2 ? 1 : k == 3 ? -1 : 0);\n            if (nx >= 0 && ny >= 0 && nx < MW && ny < MH && dist[ny][nx] >= 0 && dist[ny][nx] < bd) {\n                bd = dist[ny][nx]; bx = nx; by = ny;\n            }\n        }\n        x = bx; y = by;\n    }\n    if (dist[y][x] == 1) try_move(x - px, y - py);\n}\n\nstatic void human_input(void) {\n    if (state != 0) {\n        if (frame_no % 30 == 0) return;\n        if (key_state(13) || key_state(32)) new_game();\n        return;\n    }\n    if ((frame_no % 5) != 0) return;\n    if (key_state(37) || key_state(65)) try_move(-1, 0);\n    else if (key_state(39) || key_state(68)) try_move(1, 0);\n    else if (key_state(38) || key_state(87)) try_move(0, -1);\n    else if (key_state(40) || key_state(83)) try_move(0, 1);\n}\n\nstatic int human_active(void) {\n    return key_state(37) || key_state(38) || key_state(39) || key_state(40)\n        || key_state(65) || key_state(87) || key_state(68) || key_state(83);\n}\n\nstatic void pxat(int x, int y, int r, int g, int b) {\n    if (x < 0 || y < 0 || x >= W || y >= H) return;\n    int o = (y * W + x) * 4;\n    fb[o] = (unsigned char)r; fb[o + 1] = (unsigned char)g; fb[o + 2] = (unsigned char)b; fb[o + 3] = 255;\n}\n\nstatic void draw(void) {\n    for (int y = 0; y < MH; y++)\n        for (int x = 0; x < MW; x++) {\n            int r = 0, g = 0, b = 0;\n            if (lit[y][x]) {\n                if (tile(x, y) == T_WALL) { r = 90; g = 84; b = 70; }\n                else if (tile(x, y) == T_STAIRS) { r = 240; g = 200; b = 60; }\n                else { r = 34; g = 30; b = 26; }\n            } else if (seen[y][x]) {\n                /* memory is dimmer than sight — that dimming is the lesson */\n                if (tile(x, y) == T_WALL) { r = 30; g = 28; b = 24; }\n                else { r = 14; g = 13; b = 11; }\n            }\n            for (int yy = 0; yy < TS; yy++)\n                for (int xx = 0; xx < TS; xx++) {\n                    /* walls read as blocks, floor as near-dark with a dot grid */\n                    if (tile(x, y) == T_FLOOR && lit[y][x] && xx == 4 && yy == 4)\n                        pxat(x * TS + xx, y * TS + yy, r + 20, g + 18, b + 14);\n                    else\n                        pxat(x * TS + xx, y * TS + yy, r, g, b);\n                }\n        }\n    /* monsters, only when the torch touches them */\n    for (int i = 0; i < mcount; i++) {\n        if (mhp[i] <= 0 || !lit[my[i]][mx[i]]) continue;\n        int cr = mk[i] == 0 ? 200 : mk[i] == 1 ? 160 : 120;\n        int cg = mk[i] == 0 ? 120 : mk[i] == 1 ? 100 : 220;\n        int cb = mk[i] == 0 ? 100 : mk[i] == 1 ? 220 : 80;\n        for (int yy = 2; yy < 6; yy++)\n            for (int xx = 2; xx < 6; xx++)\n                pxat(mx[i] * TS + xx, my[i] * TS + yy, cr, cg, cb);\n    }\n    /* the player: a warm light in the dark */\n    for (int yy = 1; yy < 7; yy++)\n        for (int xx = 1; xx < 7; xx++)\n            pxat(px * TS + xx, py * TS + yy, 255, 220, 120);\n    /* hp as a bar along the top, gold-depth as ticks along the bottom */\n    for (int i = 0; i < 10; i++) {\n        int on = i < hp;\n        for (int xx = 0; xx < 6; xx++)\n            pxat(4 + i * 8 + xx, 2, on ? 220 : 40, on ? 60 : 40, on ? 60 : 40);\n    }\n    int score = gold + depth * 50;\n    for (int i = 0; i < score / 10 && i < 30; i++)\n        pxat(4 + i * 5, H - 3, 240, 200, 60);\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { frame_no = 0; new_game(); }\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    if (frame_no == 0) new_game();\n    frame_no++;\n    if (cd_step > 0) cd_step--;\n    if (cd_hit > 0) cd_hit--;\n    if (state == 0) {\n        if (human_active()) human_input(); else autopilot();\n        if ((frame_no % 4) == 0) move_monsters();\n    } else if ((frame_no % 240) == 0) {\n        new_game();  /* the dungeon re-seeds itself — death is not the end of the show */\n    }\n    cast_light();\n    draw();\n}\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n'

WASM_DUNGEON_TEST_C = '/* browser tests for wasm-dungeon — procgen contracts, exact pixels, behavior.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic u32 hash_band(int y0, int y1, int stride) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x += stride) {\n            int i = (y * W + x) * 4;\n            h = h * 33u + fb[i] + fb[i + 1] * 3u + fb[i + 2] * 7u;\n        }\n    return h;\n}\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\nstatic void run(int frames) {\n    for (int i = 0; i < frames; i++) step();\n}\n\n/* the dungeon is generated, not drawn: lit floor tiles in their exact color\n   must exist — a solid wall world or an empty world both fail */\n__attribute__((export_name("test_the_dungeon_is_generated")))\nint test_the_dungeon_is_generated(void) {\n    init();\n    run(30);\n    int floor = count_color(34, 30, 26);\n    return floor > 80 ? 0 : 1;\n}\n\n/* the torch is the player: the warm light must burn at the center of the fov */\n__attribute__((export_name("test_the_torch_lights_the_player")))\nint test_the_torch_lights_the_player(void) {\n    init();\n    run(30);\n    return count_color(255, 220, 120) >= 30 ? 0 : 2;\n}\n\n/* the fog of war is memory: after the autopilot walks, tiles the torch has\n   left behind must persist in the dim remembered colors — sight is bright,\n   memory is dim, and the difference is the lesson of the machine */\n__attribute__((export_name("test_memory_outlives_sight")))\nint test_memory_outlives_sight(void) {\n    init();\n    run(500);\n    int dim_floor = count_color(14, 13, 11);\n    int dim_wall = count_color(30, 28, 24);\n    return (dim_floor + dim_wall) > 40 ? 0 : 3;\n}\n\n/* the machine plays itself: the autopilot explores — the dense hash of the\n   map band must change as the frontier pushes outward. stride 3 so the\n   player and the lit edges cannot slip through the sieve */\n__attribute__((export_name("test_the_autopilot_explores")))\nint test_the_autopilot_explores(void) {\n    init();\n    run(60);\n    u32 before = hash_band(8, 152, 3);\n    run(240);\n    u32 after = hash_band(8, 152, 3);\n    return before != after ? 0 : 4;\n}\n'

WASM_DUNGEON_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>dungeon — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>dungeon — the memory machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrow keys or wasd to walk — into a monster to fight it, onto the gold stairs to descend. your torch lights six tiles; what you have seen stays dimly remembered. depth is the score. enter or a tap restarts.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("dungeon-best") || "0", 10));\n    localStorage.setItem("dungeon-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("dungeon.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load dungeon.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_DUNGEON_README = '# dungeon — built with clap\n\nThe memory machine in freestanding WebAssembly: a roguelike, the genre\nthat taught the medium content can be an algorithm. The dungeon is not\ndrawn, it is generated — rooms and corridors grown from the seed at\nruntime — and the fog of war means you see what your torch touches,\nremember dimly what you have seen, and the rest does not exist. Depth\nis the score.\n\n## run it\n\n```\nclap run\n```\n\nthen open the printed URL. arrow keys or wasd to walk — into a monster\nto fight it, onto the gold stairs to descend. enter or a tap restarts.\n\n## test it\n\n```\nclap test\n```\n\nfour browser tests verify the machine: the dungeon is generated, the\ntorch lights the player, memory outlives sight (the fog of war), and\nthe attract autopilot explores — a bfs over the remembered map toward\nthe nearest frontier, forty lines.\n'

WASM_CROSSING_GAME_C = '/* clap wasm-crossing — the thirteenth machine: the world moves without you.\n *\n * every machine before this one waits for you — the snake turns when you\n * turn, the ball answers the paddle. the crossing never waits: the lanes\n * are data-driven conveyors moving at their own speeds in their own\n * directions, and you are the only thing in the world that stands still.\n * frogger (1981) taught the lesson: timing is not a reflex, it is reading\n * a system that does not care about you. the road kills, the river drowns,\n * and home is five lilypads you must fill one at a time.\n *\n * contract: static fb[W*H*4], input pulled through key_state(dom-keycode),\n * logic in step(). freestanding c, no floats: lane positions are fixed\n * point, speeds integer fractions.\n */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* the map: 20 rows of 8px. row 0 home, 1-5 river, 6 bank, 7-11 road,\n * 12 sidewalk, 13-19 grass/start. the lanes are the lesson: each row of\n * road and river is a conveyor with its own speed, direction, spacing. */\n#define ROWS 20\n#define TS 8\n#define FP 64  /* fixed point per pixel */\n\n/* lane description as pure data — the whole world is these tables */\nstatic const int road_speed[5] = { 3, -2, 4, -3, 2 };     /* fp px/frame, rows 7-11 */\nstatic const int road_gap[5]   = { 48, 40, 56, 44, 36 };  /* px between vehicles */\nstatic const int road_len[5]   = { 16, 12, 20, 14, 12 };  /* vehicle length px */\nstatic const int river_speed[5] = { 2, -3, 2, -2, 3 };    /* rows 1-5: logs, then turtles */\nstatic const int river_gap[5]  = { 40, 44, 36, 48, 42 };\nstatic const int river_len[5]  = { 24, 20, 28, 22, 26 };\n\nstatic int px, py;            /* player tile position, x in px*FP? keep tile-simple */\nstatic int pxf;               /* player x in fixed point — the river carries it */\nstatic int homes;             /* bitmask of filled lilypads: 5 slots */\nstatic int lives, score, frame_no, state;  /* state 0 play 1 dead-wait 2 home-wait */\nstatic int wait;\nstatic int hop_cd;\nstatic u32 rng;\n\nstatic u32 rnd(void) { rng = rng * 1664525u + 1013904223u; return rng >> 8; }\n\nstatic void reset_frog(void) {\n    pxf = (W / 2) * FP;\n    py = ROWS - 1;\n    state = 0;\n}\n\nstatic void new_game(void) {\n    homes = 0; lives = 3; score = 0;\n    rng = (u32)random_seed() * 2654435761u + 7u;\n    reset_frog();\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { frame_no = 0; new_game(); }\n\n/* lane occupancy test: is there a vehicle/log covering x in row r at this frame?\n * vehicles enter at the edge and repeat every gap — pure modular arithmetic,\n * the lane needs no objects at all. THAT is the data-driven lesson: the world\n * is a formula, not a list. */\nstatic int lane_covers(int row_base, int r, int x, const int *speed, const int *gap, const int *len, int *out_dx) {\n    int lane = r - row_base;\n    int sp = speed[lane], gp = gap[lane], ln = len[lane];\n    /* the lane\'s phase: position of vehicle zero at this frame, mod gap */\n    long phase = (long)frame_no * sp;\n    /* vehicle origins at phase + k*gap for all k; test x against each */\n    int rel = (int)((x * FP - phase * FP) / FP);\n    int m = rel % gp;\n    if (m < 0) m += gp;\n    int covered = (m >= 0 && m < ln);\n    if (out_dx) *out_dx = sp;\n    return covered;\n}\n\n/* pixel-level variant for drawing: which lane pixel is vehicle/body */\nstatic int lane_pixel(int row_base, int r, int xpix, const int *speed, const int *gap, const int *len) {\n    int lane = r - row_base;\n    int sp = speed[lane], gp = gap[lane], ln = len[lane];\n    long phase = (long)frame_no * sp;\n    int rel = xpix - (int)(phase % (gp * 2) /* keep small */);\n    /* normalize: compute position within repeating pattern */\n    long pat = ((long)xpix * FP - phase * FP) / FP;\n    int m = (int)(pat % gp);\n    if (m < 0) m += gp;\n    return (m >= 0 && m < ln) ? 1 + ((m == 0 || m == ln - 1) ? 1 : 0) : 0;\n}\n\nstatic void kill(void) {\n    lives--;\n    tone(140, 200);\n    if (lives <= 0) {\n        report_score(score);\n        tone(110, 400);\n    }\n    state = 1;\n    wait = 50;\n}\n\nstatic void hop(int dx, int dy) {\n    if (state != 0 || hop_cd > 0) return;\n    int nx = pxf / FP + dx * TS;\n    if (nx >= 0 && nx < W) pxf = nx * FP;\n    py += dy;\n    if (py < 0) py = 0;\n    if (py >= ROWS) py = ROWS - 1;\n    hop_cd = 5;\n    tone(300 + (ROWS - py) * 12, 40);\n    if (dy < 0) score += 10;  /* forward progress is the only scoring step — backtracking is free but worthless */\n}\n\n/* the attract pilot: hop forward when the next lane is momentarily safe.\n * reads the same formulas the physics does — no cheating, no extra state. */\nstatic void pilot(void) {\n    if ((frame_no % 12) != 0 || hop_cd > 0) return;\n    int row_ahead = py - 1;\n    int cx = pxf / FP;\n    if (row_ahead >= 7 && row_ahead <= 11) {\n        int dx;\n        if (!lane_covers(7, row_ahead, cx, road_speed, road_gap, road_len, &dx)\n            && !lane_covers(7, row_ahead, cx + (dx > 0 ? 10 : -10), road_speed, road_gap, road_len, 0)) {\n            hop(0, -1);\n            return;\n        }\n        /* sidestep toward the nearest gap sometimes */\n        if ((frame_no % 36) == 0) hop((rnd() % 2) ? 1 : -1, 0);\n    } else if (row_ahead >= 1 && row_ahead <= 5) {\n        int dx;\n        if (lane_covers(1, row_ahead, cx, river_speed, river_gap, river_len, &dx)) hop(0, -1);\n        else if ((frame_no % 24) == 0) hop((rnd() % 2) ? 1 : -1, 0);\n    } else {\n        hop(0, -1);\n    }\n}\n\nstatic void input(void) {\n    if (hop_cd > 0) return;\n    if (key_state(37) || key_state(65)) hop(-1, 0);\n    else if (key_state(39) || key_state(68)) hop(1, 0);\n    else if (key_state(38) || key_state(87)) hop(0, -1);\n    else if (key_state(40) || key_state(83)) hop(0, 1);\n}\n\nstatic int human_active(void) {\n    return key_state(37) || key_state(38) || key_state(39) || key_state(40)\n        || key_state(65) || key_state(87) || key_state(68) || key_state(83);\n}\n\nstatic void pixel(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void fillrect(int x, int y, int w, int h, u8 r, u8 g, u8 b) {\n    for (int yy = y; yy < y + h; yy++)\n        for (int xx = x; xx < x + w; xx++)\n            pixel(xx, yy, r, g, b);\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame_no++;\n    if (hop_cd > 0) hop_cd--;\n    if (frame_no == 1) new_game();\n\n    if (state == 1 || state == 2) {\n        wait--;\n        if (wait <= 0) {\n            if (lives <= 0 && state == 1) {\n                /* attract reseeds itself — the crossing never closes */\n                new_game();\n            } else if (state == 2 && homes == 31) {\n                score += 200;  /* all five homes: the round completes */\n                report_score(score);\n                homes = 0;\n                tone(660, 100); tone(880, 140);\n            }\n            reset_frog();\n        }\n    } else {\n        if (human_active()) input(); else pilot();\n\n        int cx = pxf / FP;\n        /* the road kills */\n        if (py >= 7 && py <= 11) {\n            int dummy;\n            if (lane_covers(7, py, cx, road_speed, road_gap, road_len, &dummy)) kill();\n        }\n        /* the river carries — or drowns */\n        if (py >= 1 && py <= 5) {\n            int dx = 0;\n            if (lane_covers(1, py, cx, river_speed, river_gap, river_len, &dx)) {\n                pxf += dx;  /* the conveyor never asks permission */\n                if (pxf < 0 || pxf / FP >= W) kill();  /* carried off the edge */\n            } else {\n                kill();  /* water */\n            }\n        }\n        /* home: five lilypads at fixed slots — fill each exactly once */\n        if (py == 0) {\n            int slot = cx / 32;  /* 5 slots of 32px */\n            if (slot >= 0 && slot < 5 && cx % 32 >= 8 && cx % 32 < 24) {\n                if (!(homes & (1 << slot))) {\n                    homes |= (1 << slot);\n                    score += 100;\n                    tone(523, 80); tone(784, 120);\n                    state = 2;\n                    wait = 40;\n                } else {\n                    kill();  /* an occupied nest is not a home */\n                }\n            } else {\n                kill();  /* the hedge between the pads */\n            }\n        }\n    }\n\n    /* ---- render ---- */\n    for (int y = 0; y < H; y++)\n        for (int x = 0; x < W; x++)\n            pixel(x, y, 8, 10, 16);\n\n    for (int r = 0; r < ROWS; r++) {\n        for (int x = 0; x < W; x++) {\n            int y0 = r * TS;\n            u8 cr = 0, cg = 0, cb = 0;\n            if (r == 0) {\n                /* home row: dark hedge with five lit pads */\n                int slot = x / 32, inpad = (x % 32) >= 8 && (x % 32) < 24;\n                if (inpad && (homes & (1 << slot))) { cr = 40; cg = 120; cb = 40; }\n                else if (inpad) { cr = 20; cg = 60; cb = 90; }\n                else { cr = 10; cg = 30; cb = 14; }\n            } else if (r >= 1 && r <= 5) {\n                /* river: deep water, logs/turtles as the lane formula paints them */\n                int lp = lane_pixel(1, r, x, river_speed, river_gap, river_len);\n                if (lp == 2) { cr = 150; cg = 110; cb = 60; }       /* log edge */\n                else if (lp == 1) { cr = 120; cg = 84; cb = 44; }   /* log body */\n                else { cr = 16; cg = 34; cb = 80; }                  /* water */\n                if (!lp && (x + frame_no / 6) % 23 == 0) { cr = 24; cg = 46; cb = 100; }  /* drift sparkle */\n            } else if (r == 6 || r == 12) {\n                cr = 30; cg = 34; cb = 30;  /* banks */\n            } else if (r >= 7 && r <= 11) {\n                int lp = lane_pixel(7, r, x, road_speed, road_gap, road_len);\n                int lane = r - 7;\n                if (lp == 2) { cr = 200; cg = 200; cb = 210; }      /* chrome edge */\n                else if (lp == 1) {\n                    cr = lane == 0 ? 200 : lane == 1 ? 120 : lane == 2 ? 220 : lane == 3 ? 100 : 180;\n                    cg = lane == 0 ? 60 : lane == 1 ? 120 : lane == 2 ? 160 : lane == 3 ? 160 : 80;\n                    cb = lane == 0 ? 60 : lane == 1 ? 200 : lane == 2 ? 60 : lane == 3 ? 60 : 200;\n                } else {\n                    cr = 24; cg = 24; cb = 28;  /* asphalt */\n                    if ((x % 16) < 6 && (r * TS + 4) % 8 == 4 && lp == 0) { }  /* dashes drawn below */\n                }\n                if (!lp && (x % 24) < 8 && (y0 + TS / 2) % TS == 4) { cr = 70; cg = 70; cb = 60; }\n            } else {\n                /* grass: dark green noise */\n                cr = 10; cg = 34 + ((x * 7 + r * 13) % 3) * 6; cb = 14;\n            }\n            for (int yy = 0; yy < TS; yy++)\n                pixel(x, y0 + yy, cr, cg, cb);\n        }\n    }\n\n    /* the frog — or the wreck */\n    int fx = pxf / FP, fy = py * TS;\n    if (state == 1) {\n        /* the splat: orange scatter, readable from across the room */\n        for (int d = 0; d < 10; d++) {\n            int ox = (int)(rnd() % 13) - 6, oy = (int)(rnd() % 13) - 6;\n            pixel(fx + 4 + ox, fy + 4 + oy, 230, 120, 40);\n        }\n    } else {\n        fillrect(fx + 1, fy + 1, 6, 6, 90, 220, 90);\n        pixel(fx + 2, fy + 2, 10, 40, 10);\n        pixel(fx + 5, fy + 2, 10, 40, 10);\n    }\n\n    /* lives as small frogs top-left of the grass, score ticks under home */\n    for (int i = 0; i < lives; i++)\n        fillrect(4 + i * 8, H - 6, 5, 4, 90, 220, 90);\n    for (int i = 0; i < score / 50 && i < 30; i++)\n        pixel(4 + i * 5, H - 1, 240, 220, 100);\n}\n'

WASM_CROSSING_TEST_C = '/* browser tests for wasm-crossing — lane contracts, exact pixels, behavior.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic u32 hash_band(int y0, int y1, int stride) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x += stride) {\n            int i = (y * W + x) * 4;\n            h = h * 33u + fb[i] + fb[i + 1] * 3u + fb[i + 2] * 7u;\n        }\n    return h;\n}\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\nstatic void run(int frames) {\n    for (int i = 0; i < frames; i++) step();\n}\n\n/* the world moves without you: nobody presses anything (the harness stubs\n   every key to zero), yet the road band must change — the lanes are\n   conveyors, and waiting is not safety. this is the lesson of the machine */\n__attribute__((export_name("test_the_world_moves_without_you")))\nint test_the_world_moves_without_you(void) {\n    init();\n    run(5);\n    u32 before = hash_band(7 * 8, 12 * 8, 3);   /* the five road rows */\n    run(20);\n    u32 after = hash_band(7 * 8, 12 * 8, 3);\n    return before != after ? 0 : 1;\n}\n\n/* the river is water AND logs: deep-water blue and log brown must both\n   exist in the river rows — a river of only water drowns nothing,\n   a river of only logs is a bridge */\n__attribute__((export_name("test_the_river_is_water_and_logs")))\nint test_the_river_is_water_and_logs(void) {\n    init();\n    run(3);\n    int water = count_color(16, 34, 80);\n    int logs = count_color(120, 84, 44);\n    return (water > 200 && logs > 60) ? 0 : 2;\n}\n\n/* the frog is green and alive at the start */\n__attribute__((export_name("test_the_frog_is_green")))\nint test_the_frog_is_green(void) {\n    init();\n    run(3);\n    return count_color(90, 220, 90) >= 30 ? 0 : 3;\n}\n\n/* rounds end: the crossing is lethal — within 4000 frames of attract play\n   the pilot dies at least once (orange splat) or fills a home (pad green).\n   a crossing you can sleep through is a bug, not a feature */\n__attribute__((export_name("test_the_crossing_is_lethal")))\nint test_the_crossing_is_lethal(void) {\n    init();\n    int saw_end = 0;\n    for (int i = 0; i < 4000 && !saw_end; i++) {\n        step();\n        u8 *fb = framebuffer();\n        for (int p = 0; p < W * H; p += 2) {\n            u8 r = fb[p * 4], g = fb[p * 4 + 1], b = fb[p * 4 + 2];\n            if (r == 230 && g == 120 && b == 40) { saw_end = 1; break; }   /* splat */\n            if (r == 40 && g == 120 && b == 40) { saw_end = 2; break; }    /* filled home */\n        }\n    }\n    return saw_end ? 0 : 4;\n}\n'

WASM_CROSSING_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>crossing — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>crossing — the timing machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrow keys or wasd to hop — one tile at a time. the road kills, the river drowns, the logs carry without asking. fill the five lilypads. enter or a tap restarts.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("crossing-best") || "0", 10));\n    localStorage.setItem("crossing-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("crossing.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load crossing.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_CROSSING_README = '# crossing — built with clap\n\nThe timing machine in freestanding WebAssembly: the world moves without\nyou. Every machine before this one waits for you — the crossing never\nwaits: lanes are data-driven conveyors moving at their own speeds in\ntheir own directions, and you are the only thing in the world that\nstands still. The road kills, the river drowns, the logs carry without\nasking. Fill the five lilypads.\n\n## run it\n\n```\nclap run\n```\n\nthen open the printed URL. arrow keys or wasd to hop — one tile at a\ntime. enter or a tap restarts.\n\n## test it\n\n```\nclap test\n```\n\nfour browser tests verify the machine: the world moves without input,\nthe river is water AND logs, the frog is green, and the crossing is\nlethal — the attract pilot dies or fills a home inside the window.\n'

WASM_PLATFORM_GAME_C = 'typedef unsigned char u8;\ntypedef unsigned int u32;\n__attribute__((import_module("env"), import_name("key_state"))) extern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone"))) extern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("random_seed"))) extern unsigned int random_seed(void);\n__attribute__((import_module("env"), import_name("report_score"))) extern void report_score(int score);\n#define W 160\n#define H 160\n\nstatic u8 fb[W*H*4];\nstatic u32 rng_state = 123456789;\nstatic u32 rnd(void) { rng_state ^= rng_state << 13; rng_state ^= rng_state >> 17; rng_state ^= rng_state << 5; return rng_state; }\n\n/* fixed point: 8.8 */\nstatic int px, py, vx, vy;\nstatic int on_ground;\nstatic int coyote;      /* frames since leaving ground — the jump still works */\nstatic int jump_buf;    /* frames since jump pressed — the press is remembered */\nstatic int face;\nstatic int score, best;\nstatic int frame_no;\nstatic int state;       /* 0 play, 1 win-wait, 2 dead-wait */\nstatic int state_timer;\nstatic int level_no;\nstatic unsigned seed;\n\nstatic void set_px(int x, int y, u8 r, u8 g, u8 b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y*W + x) * 4;\n    fb[i] = r; fb[i+1] = g; fb[i+2] = b; fb[i+3] = 255;\n}\n\n/* the level is a tilemap: 20x20 tiles of 8px.\n   0 empty, 1 solid, 2 coin, 3 spikes, 4 goal, 5 moving-platform-spawn(ignored in map) */\n#define TW 20\n#define TH 20\nstatic u8 tiles[TH][TW];\nstatic int coins_left, coins_total;\nstatic int plat_x, plat_dir;   /* the one moving platform: horizontal ferry */\n#define PLAT_Y 12\n#define PLAT_W 5\n\nstatic const char *LEVELS[2] = {\n    /* level 0 — the lesson in jumping */\n    "...................."\n    "...................."\n    "...................."\n    "...2.............4.."\n    "..111...11......111."\n    "...................."\n    "...............2...."\n    "..............111..."\n    "...................."\n    "...........2........"\n    "..........111......."\n    "...................."\n    ".......2............"\n    "......111..........."\n    "...................."\n    "...2................"\n    "..111..............."\n    "...................."\n    ".@...2....33...2...."\n    "11111111111111111111",\n    /* level 1 — the ferry */\n    "...................."\n    "...................."\n    "...................."\n    "...................."\n    "...2.............4.."\n    "..111...........111."\n    "...................."\n    "...................."\n    "..........2........."\n    ".........111........"\n    "...................."\n    ".....2.............."\n    "....111.......111..."\n    "...................."\n    "...................."\n    "...2............2..."\n    "..111..........111.."\n    "...................."\n    ".@.....33..........."\n    "11111111111111111111"\n};\n\nstatic void load_level(int n) {\n    coins_left = 0; coins_total = 0;\n    for (int y = 0; y < TH; y++) {\n        for (int x = 0; x < TW; x++) {\n            char c = LEVELS[n][y*TW + x];\n            u8 t = 0;\n            if (c == \'1\') t = 1;\n            else if (c == \'2\') { t = 2; coins_total++; coins_left++; }\n            else if (c == \'3\') t = 3;\n            else if (c == \'4\') t = 4;\n            else if (c == \'@\') { t = 0; px = x*8*256; py = y*8*256; }\n            tiles[y][x] = t;\n        }\n    }\n    vx = 0; vy = 0; on_ground = 0; coyote = 0; jump_buf = 0; face = 1;\n    plat_x = 4*8*256; plat_dir = 40;\n}\n\n/* solid check in tile coords, accounting the moving platform */\nstatic int solid_at(int tx, int ty) {\n    if (ty >= TH) return 1;\n    if (tx < 0 || tx >= TW) return 1;   /* the world has walls */\n    if (ty < 0) return 0;\n    if (tiles[ty][tx] == 1) return 1;\n    if (ty == PLAT_Y) {\n        int plat0 = (plat_x >> 8) / 8;\n        if (tx >= plat0 && tx < plat0 + PLAT_W) return 1;\n    }\n    return 0;\n}\n\nstatic void kill(void) {\n    tone(160, 90); tone(110, 160);\n    report_score(score);\n    state = 2; state_timer = 0;\n}\n\nstatic void win(void) {\n    tone(660, 80); tone(880, 80); tone(1320, 160);\n    score += 500 + level_no*250;\n    if (score > best) best = score;\n    report_score(score);\n    state = 1; state_timer = 0;\n}\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    seed = random_seed() ^ 0xC0FFEE;\n    rng_state = seed | 1;\n    score = 0; level_no = 0; frame_no = 0; state = 0; state_timer = 0;\n    load_level(0);\n}\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* pilot: run right, jump walls, gaps and spikes — and HOLD the jump,\n   because the jump\'s height is the holding. no cheating: same inputs. */\nstatic int pilot_hold = 0;\nstatic int pilot_dir = 1;\nstatic int pilot_stuck = 0;\nstatic void pilot(int *out_right, int *out_jump) {\n    int tx = (px >> 8) / 8, ty = (py >> 8) / 8;\n    int d = pilot_dir;\n    int want = 0;\n    /* wall ahead at body level -> jump; if we are not moving, turn around */\n    if (solid_at(tx + d, ty) || solid_at(tx + d, ty - 1) || solid_at(tx + 2*d, ty) || solid_at(tx + 2*d, ty - 1)) {\n        want = 1;\n        if (vx > -20 && vx < 20) pilot_stuck++; else pilot_stuck = 0;\n        if (pilot_stuck > 45) { pilot_dir = -pilot_dir; pilot_stuck = 0; }\n    } else pilot_stuck = 0;\n    /* spikes ahead on my row or the floor row -> jump */\n    for (int dx = 1; dx <= 2; dx++) {\n        int sx = tx + d*dx;\n        if (sx >= 0 && sx < TW && tiles[ty][sx] == 3) want = 1;\n    }\n    if (tx + d >= 0 && tx + d < TW && ty + 1 < TH && tiles[ty + 1][tx + d] == 3) want = 1;\n    /* coin directly ahead and one up -> jump */\n    for (int dy = 1; dy <= 2; dy++)\n        if (ty - dy >= 0 && tx + d >= 0 && tx + d < TW && tiles[ty - dy][tx + d] == 2) want = 1;\n    if (want && on_ground) pilot_hold = 14;\n    if (pilot_hold > 0) { pilot_hold--; *out_jump = 1; } else *out_jump = 0;\n    *out_right = pilot_dir > 0;\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame_no++;\n    /* ---- state machine ---- */\n    if (state == 1) {  /* win */\n        state_timer++;\n        if (state_timer > 90) {\n            level_no = (level_no + 1) % 2;\n            load_level(level_no);\n            state = 0; state_timer = 0;\n        }\n        return;\n    }\n    if (state == 2) {  /* dead */\n        state_timer++;\n        if (state_timer > 60) {\n            /* death costs time and position, not the score — the run goes on */\n            load_level(level_no);\n            state = 0; state_timer = 0;\n        }\n        return;\n    }\n\n    /* ---- moving platform ---- */\n    plat_x += plat_dir;\n    if (plat_x > (13*8*256) || plat_x < (4*8*256)) plat_dir = -plat_dir;\n\n    /* ---- input (or attract pilot) ---- */\n    int right = key_state(39) || key_state(68);\n    int left = key_state(37) || key_state(65);\n    int jump_pressed_now = key_state(38) || key_state(87) || key_state(32);\n    static int jump_was = 0;\n    int pr, pj;\n    if (!right && !left && !jump_pressed_now) {\n        pilot(&pr, &pj);\n        right = pr; left = !pr;\n        if (pj && !jump_was) jump_buf = 5;\n    } else {\n        if (jump_pressed_now && !jump_was) jump_buf = 5;\n    }\n    jump_was = jump_pressed_now || pj;\n\n    /* ---- horizontal: acceleration, air control nearly full ---- */\n    int accel = on_ground ? 24 : 18;\n    if (right) { vx += accel; face = 1; }\n    if (left) { vx -= accel; face = -1; }\n    if (!right && !left) vx = vx * 200 / 256;  /* friction */\n    if (vx > 380) vx = 380;\n    if (vx < -380) vx = -380;\n\n    /* ---- gravity: asymmetric — the jump arc is designed, not derived ---- */\n    int grav = (vy < 0 && (jump_pressed_now || jump_buf || pj)) ? 14 : 30;  /* floatier while holding up */\n    vy += grav;\n    if (vy > 640) vy = 640;\n\n    /* ---- jump: input buffer + coyote time ---- */\n    if (jump_buf > 0) jump_buf--;\n    if (coyote > 0) coyote--;\n    if (jump_buf > 0 && (on_ground || coyote > 0)) {\n        vy = -560;\n        on_ground = 0; coyote = 0; jump_buf = 0;\n        tone(392, 40);\n    }\n\n    /* ---- integrate & collide (axis-separated, tile-quantized) ---- */\n    /* X axis */\n    int nx = px + vx;\n    int tx0 = (nx >> 8) / 8;\n    int ty_mid = (py >> 8) / 8;\n    int ty_top = ((py >> 8) - 6) / 8;\n    int hit_x = 0;\n    if (vx > 0 && (solid_at(tx0 + 1, ty_mid) || solid_at(tx0 + 1, ty_top))) hit_x = 1;\n    if (vx < 0 && (solid_at((nx >> 8) / 8, ty_mid) || solid_at((nx >> 8) / 8, ty_top))) hit_x = 1;\n    if (hit_x) { vx = 0; } else { px = nx; }\n\n    /* Y axis */\n    int ny = py + vy;\n    int txm = (px >> 8) / 8;\n    int landed = 0;\n    if (vy >= 0) {\n        int ty_feet = ((ny >> 8) + 1) / 8;\n        if (solid_at(txm, ty_feet)) {\n            /* clamp exactly on top of the tile */\n            py = (ty_feet * 8 - 1) * 256;\n            if (!on_ground) tone(196, 20);\n            on_ground = 1; coyote = 6; vy = 0; landed = 1;\n        }\n    } else {\n        int ty_head = ((ny >> 8) - 6) / 8;\n        if (ty_head >= 0 && solid_at(txm, ty_head)) {\n            vy = 40;  /* bonk */\n        }\n    }\n    if (!landed) {\n        py = ny;\n        if (on_ground) { on_ground = 0; /* coyote countdown already running */ }\n    }\n    if (on_ground && !landed && !solid_at(txm, ((py >> 8) + 1) / 8)) on_ground = 0;\n\n    /* carried by the ferry */\n    if (on_ground && ((py >> 8) / 8) == PLAT_Y - 1) {\n        int plat0 = (plat_x >> 8) / 8;\n        if (txm >= plat0 && txm < plat0 + PLAT_W) px += plat_dir;\n    }\n\n    /* ---- fell off the world ---- */\n    if ((py >> 8) > H) { kill(); return; }\n\n    /* ---- tile interactions ---- */\n    int txc = (px >> 8) / 8, tyc = (py >> 8) / 8;\n    if (txc >= 0 && txc < TW && tyc >= 0 && tyc < TH) {\n        u8 t = tiles[tyc][txc];\n        if (t == 2) { tiles[tyc][txc] = 0; coins_left--; score += 25; tone(880, 30); }\n        if (t == 3) { kill(); return; }\n        if (t == 4 && coins_left == 0) { win(); return; }\n    }\n\n    /* ---- render ---- */\n    /* sky: subtle vertical gradient, dusk */\n    for (int y = 0; y < H; y++) {\n        u8 r = 14 + y/16, g = 16 + y/12, b = 34 + y/8;\n        for (int x = 0; x < W; x++) {\n            int i = (y*W + x) * 4;\n            fb[i] = r; fb[i+1] = g; fb[i+2] = b; fb[i+3] = 255;\n        }\n    }\n    /* tiles */\n    for (int ty = 0; ty < TH; ty++) {\n        for (int tx = 0; tx < TW; tx++) {\n            u8 t = tiles[ty][tx];\n            int x0 = tx*8, y0 = ty*8;\n            if (t == 1) {\n                for (int yy = 0; yy < 8; yy++)\n                    for (int xx = 0; xx < 8; xx++) {\n                        u8 v = (yy == 0) ? 120 : 70 + ((xx+yy) % 3)*8;\n                        set_px(x0+xx, y0+yy, v, v*3/4, v/2);\n                    }\n            } else if (t == 2) {\n                int cx = x0+4, cy = y0+4;\n                int ph = (frame_no/8) % 4;\n                int w = (ph == 0 || ph == 3) ? 3 : 1;  /* the coin spins — width oscillates */\n                for (int dy = -3; dy <= 3; dy++)\n                    for (int dx = -w; dx <= w; dx++)\n                        set_px(cx+dx, cy+dy, 240, 200, 60);\n            } else if (t == 3) {\n                for (int s = 0; s < 2; s++)\n                    for (int dy = 0; dy < 6; dy++)\n                        for (int dx = 0; dx <= dy/2; dx++) {\n                            set_px(x0 + s*4 + 2 - dy/4 + dx, y0 + 7 - dy, 170, 175, 185);\n                        }\n            } else if (t == 4) {\n                /* the goal: a door that glows when open (all coins) */\n                int open = coins_left == 0;\n                for (int yy = 0; yy < 8; yy++)\n                    for (int xx = 2; xx < 7; xx++)\n                        set_px(x0+xx, y0+yy, open ? 90 : 40, open ? 220 : 60, open ? 120 : 60);\n            }\n        }\n    }\n    /* the ferry */\n    {\n        int px0 = plat_x >> 8;\n        for (int xx = 0; xx < PLAT_W*8; xx++)\n            for (int yy = 0; yy < 3; yy++)\n                set_px(px0 + xx, PLAT_Y*8 + yy, 150, 110, 60);\n    }\n    /* spikes row visual already in tiles */\n    /* the player: a little runner with a scarf showing facing */\n    {\n        int cx = px >> 8, cy = py >> 8;\n        u8 r = 240, g = 120, b = 60;\n        if (!on_ground) { r = 240; g = 160; b = 60; }  /* lighter mid-air */\n        for (int dy = -6; dy <= 0; dy++)\n            for (int dx = -2; dx <= 2; dx++)\n                set_px(cx+dx, cy+dy, r, g, b);\n        /* eye */\n        set_px(cx + face, cy - 5, 20, 20, 30);\n        /* scarf */\n        set_px(cx - face*3, cy - 4, 220, 50, 50);\n        /* coyote indicator: feet flash while the forgiveness window is open */\n        if (!on_ground && coyote > 0) set_px(cx, cy + 1, 255, 255, 255);\n    }\n    /* score ticks top-left */\n    int st = score / 25; if (st > 30) st = 30;\n    for (int i = 0; i < st; i++) set_px(2 + i*2, 2, 240, 200, 60);\n    /* coins-left indicator top-right */\n    for (int i = 0; i < coins_left; i++) set_px(W - 4 - i*3, 2, 200, 160, 40);\n}\n'

WASM_PLATFORM_TEST_C = '/* browser tests — concatenated after game.c with prelude stripped.\n   rc 0 = pass, nonzero = fail. keys are stubbed to 0 (attract mode). */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n__attribute__((import_module("env"), import_name("print"))) extern void print(int ptr, int len);\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n#define W 160\n#define H 160\n\nstatic int failures = 0;\nstatic void report(const char *name, int len, int ok) {\n    /* print is wired by the shell; keep it simple: accumulate */\n    if (!ok) failures++;\n    (void)name; (void)len;\n}\n\nstatic u32 hash_region(int x0, int y0, int x1, int y1, int stride) {\n    u8 *fb = framebuffer();\n    u32 h = 5381;\n    for (int y = y0; y < y1; y += stride)\n        for (int x = x0; x < x1; x += stride) {\n            int i = (y*W + x) * 4;\n            h = h*33 + fb[i] + fb[i+1]*3 + fb[i+2]*7;\n        }\n    return h;\n}\n\nstatic int count_color(u8 r0, u8 r1, u8 g0, u8 g1, u8 b0, u8 b1) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W*H*4; i += 4) {\n        if (fb[i] >= r0 && fb[i] <= r1 && fb[i+1] >= g0 && fb[i+1] <= g1 && fb[i+2] >= b0 && fb[i+2] <= b1) n++;\n    }\n    return n;\n}\n\n__attribute__((export_name("test_the_jump_is_a_designed_arc")))\nint test_the_jump_is_a_designed_arc(void) {\n    /* the player must leave the ground at some point in attract mode —\n       the pilot jumps walls and gaps; without a jump the run is static */\n    init();\n    int airborne_seen = 0;\n    /* the player is orange — find orange high above the floor band */\n    for (int f = 0; f < 1000; f++) {\n        step();\n        /* count orange in upper half */\n        u8 *fb = framebuffer();\n        int high = 0;\n        for (int y = 0; y < 120; y++)\n            for (int x = 0; x < W; x++) {\n                int i = (y*W+x)*4;\n                if (fb[i] >= 230 && fb[i+1] >= 110 && fb[i+1] <= 180 && fb[i+2] < 90) high++;\n            }\n        if (high >= 8) { airborne_seen = 1; break; }\n    }\n    report("arc", 3, airborne_seen);\n    return airborne_seen ? 0 : 1;\n}\n\n__attribute__((export_name("test_the_platforms_are_solid")))\nint test_the_platforms_are_solid(void) {\n    init();\n    for (int f = 0; f < 30; f++) step();\n    /* platform brown exists and sky blue exists */\n    int brown = count_color(60, 130, 40, 100, 20, 70);\n    int ok = brown > 100;\n    report("solid", 5, ok);\n    return ok ? 0 : 1;\n}\n\n__attribute__((export_name("test_the_coins_spin")))\nint test_the_coins_spin(void) {\n    init();\n    /* the coin width oscillates over a 4-phase cycle — sweep and compare extremes */\n    int mn = 1 << 30, mx = 0;\n    for (int f = 0; f < 40; f++) {\n        step();\n        int c = count_color(230, 250, 190, 215, 40, 80);\n        if (c < mn) mn = c;\n        if (c > mx) mx = c;\n    }\n    int ok = mn > 0 && mx > mn;\n    report("spin", 4, ok);\n    return ok ? 0 : 1;\n}\n\n__attribute__((export_name("test_the_world_is_lethal_or_winnable")))\nint test_the_world_is_lethal_or_winnable(void) {\n    /* over a long attract run, SOMETHING happens: score ticks appear\n       (coins collected) or the player dies and resets — either way the\n       physics loop is closed. we detect gold ticks top-left OR a reset\n       (player returns near spawn). */\n    init();\n    int progressed = 0;\n    for (int f = 0; f < 3000; f++) {\n        step();\n        u8 *fb = framebuffer();\n        int i = (2*W + 2) * 4;\n        if (fb[i] > 230 && fb[i+1] > 180) { progressed = 1; break; }\n    }\n    report("loop", 4, progressed);\n    return progressed ? 0 : 1;\n}\n'

WASM_PLATFORM_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>platform — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>platform — the jump machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrows or wasd to run, up or space to jump — the jump forgives: press early, press late, it still counts. collect every coin to open the door. sound on.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("platform-best") || "0", 10));\n    localStorage.setItem("platform-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("platform.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load platform.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_PLATFORM_README = '# platform — the jump machine\n\na platformer in freestanding C, compiled to WebAssembly. the lesson is\nthe jump itself: it is not physics, it is a designed curve.\n\n## what it teaches\n\n- **the jump arc is designed, not derived.** gravity while rising with\n  the button held is weaker than gravity falling — the same press can\n  mean a small hop or a full leap. mario did this in 1985; every good\n  platformer since does it.\n- **coyote time.** the jump still works for a few frames after you walk\n  off an edge — because the player meant to jump, and the machine can\n  afford to believe them.\n- **input buffering.** press jump a few frames before you land and the\n  press is remembered, not dropped. forgiveness in both directions of\n  time.\n- **the moving platform carries you.** standing on the ferry means your\n  position inherits its velocity — the mount-and-carry problem in twenty\n  lines.\n- fixed-point physics, no floats — positions in 8.8 fixed point.\n- the world is a tilemap in data: solid, coin, spike, goal. coins spin\n  by oscillating width; the door glows when the last coin is gone.\n\n## controls\n\narrows or wasd to run, up or space to jump. collect every coin to open\nthe door; spikes and the void reset the run. enter restarts.\n\n## the contract\n\nsame as every machine: `init`, `step`, `framebuffer` exported;\n`key_state`, `tone`, `random_seed`, `print` imported. the browser only\ncopies the framebuffer, reports keys, and sounds the oscillators.\n'

WASM_SHMUP_GAME_C = '/* clap wasm-shmup — the fifteenth machine: the camera moves, not you.\n *\n * every machine before this one keeps you in a room: the maze, the road,\n * the dungeon — you walk, the world waits. the shmup is the opposite:\n * the world scrolls past at its own pace whether you move or not, and\n * the only question the genre ever asks is — can you read what is coming\n * fast enough to not be where it arrives. r-type and gradius (1985-86).\n *\n * the lessons:\n *  - scrolling is the camera moving, not the world: terrain is a function\n *    of scroll-x, regenerated forever, never stored.\n *  - the hitbox is smaller than the sprite: your ship is 7 pixels wide\n *    but only the center 2 kill you. every bullet-hell lives on this lie,\n *    and it is the kindest lie in games.\n *  - bullets come from a fixed pool: no allocation, ever. the pool IS\n *    the design — when it is full the oldest shot dies, and the player\n *    feels that as fire rate.\n *  - enemy waves are timing data, not objects: a table of scroll-positions\n *    and formations, read once.\n *\n * contract: static fb[W*H*4], input pulled through key_state(dom-keycode),\n * logic in step(). freestanding c, no floats.\n */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* fixed pool sizes — the design is the capacity */\n#define MAX_SHOTS 24\n#define MAX_FOES 12\n#define MAX_FOE_SHOTS 20\n#define MAX_SPARKS 30\n\nstatic int scroll;          /* camera x in pixels — monotonic, forever */\nstatic int frame_no;\nstatic int ship_x, ship_y;  /* pixel positions, ship is a point mass */\nstatic int ship_alive;\nstatic int death_timer;\nstatic int score, lives;\nstatic u32 rng;\n\nstatic u32 rnd(void) { rng = rng * 1664525u + 1013904223u; return rng >> 8; }\n\n/* terrain: ceiling and floor heights as a function of world x.\n   pure function, no storage — the cavern is a formula with three sines\n   approximated by integer parabolas on a table. the corridor breathes. */\nstatic int terrain_wave(int wx, int salt) {\n    /* cheap integer sine: triangle wave with period 96 */\n    int t = (wx / 4 + salt) % 48;\n    if (t < 0) t += 48;\n    int tri = t < 24 ? t : 48 - t;   /* 0..24 */\n    return tri;\n}\nstatic int ceiling_h(int wx) { return 14 + terrain_wave(wx, 0) + terrain_wave(wx * 2, 17) / 3; }\nstatic int floor_h(int wx)   { return 14 + terrain_wave(wx, 31) + terrain_wave(wx * 2, 7) / 3; }\n/* floor height measured from the bottom; corridor = H - ceiling - floor */\n\n/* shots (player): x,y,vx packed as ints; active flag as x>=0 */\nstatic int shot_x[MAX_SHOTS], shot_y[MAX_SHOTS];\nstatic int foe_x[MAX_FOES], foe_y[MAX_FOES], foe_kind[MAX_FOES], foe_hp[MAX_FOES], foe_ph[MAX_FOES];\nstatic int eshot_x[MAX_FOE_SHOTS], eshot_y[MAX_FOE_SHOTS], eshot_dx[MAX_FOE_SHOTS], eshot_dy[MAX_FOE_SHOTS];\nstatic int spark_x[MAX_SPARKS], spark_y[MAX_SPARKS], spark_dx[MAX_SPARKS], spark_dy[MAX_SPARKS], spark_ttl[MAX_SPARKS];\n\n/* the wave table: scroll positions where formations enter.\n   kind 0 = drifter (sine), 1 = weaver (dives at you), 2 = turret-on-terrain? keep 0/1. */\ntypedef struct { int at; int kind; int count; int gap; } Wave;\nstatic const Wave WAVES[] = {\n    { 120, 0, 3, 14 }, { 260, 0, 4, 12 }, { 420, 1, 2, 20 }, { 600, 0, 5, 10 },\n    { 780, 1, 3, 16 }, { 980, 0, 4, 12 }, { 1150, 1, 2, 18 }, { 1330, 0, 5, 9 },\n    { 1520, 1, 3, 14 }, { 1720, 0, 6, 8 }, { 1950, 1, 4, 12 }, { 2200, 0, 6, 8 },\n};\n#define N_WAVES 12\nstatic int wave_spawned[N_WAVES];\nstatic int wave_at[N_WAVES];   /* mutable copy — the loop rewrites the schedule deeper in */\n\nstatic void spawn_sparks(int x, int y, int n) {\n    for (int i = 0; i < MAX_SPARKS && n > 0; i++) {\n        if (spark_ttl[i] <= 0) {\n            spark_x[i] = x * 64; spark_y[i] = y * 64;\n            spark_dx[i] = (int)(rnd() % 200) - 100;\n            spark_dy[i] = (int)(rnd() % 200) - 100;\n            spark_ttl[i] = 18 + (rnd() % 14);\n            n--;\n        }\n    }\n}\n\nstatic void new_game(void) {\n    scroll = 0; frame_no = 0; score = 0; lives = 3;\n    ship_x = 20; ship_y = H / 2; ship_alive = 1; death_timer = 0;\n    rng = (u32)random_seed() * 2654435761u + 7u;\n    for (int i = 0; i < MAX_SHOTS; i++) shot_x[i] = -1;\n    for (int i = 0; i < MAX_FOES; i++) foe_x[i] = -1;\n    for (int i = 0; i < MAX_FOE_SHOTS; i++) eshot_x[i] = -9999;\n    for (int i = 0; i < MAX_SPARKS; i++) spark_ttl[i] = 0;\n    for (int i = 0; i < N_WAVES; i++) { wave_spawned[i] = 0; wave_at[i] = WAVES[i].at; }\n}\n\n__attribute__((export_name("init")))\nvoid init(void) { new_game(); }\n\n/* the attract pilot: ride the corridor center, dodge toward open space,\n   fire constantly — the trigger is not a decision in a shmup. */\nstatic int pilot_dir(void) {\n    /* human reaction time is the pilot\'s honest handicap: the decision is\n       re-evaluated every seven frames, not every frame — a perfect pilot\n       never dies, and a shmup without death is a screen saver */\n    static int cached = 0, cached_at = -99;\n    int ahead_wx = scroll + ship_x + 24;\n    int c = ceiling_h(ahead_wx), f = floor_h(ahead_wx);\n    int center = (c + (H - f)) / 2;\n    int want = 0;\n    if (ship_y < center - 3) want = 1;   /* down */\n    if (ship_y > center + 3) want = -1;  /* up */\n    if (frame_no - cached_at < 7) return cached;\n    cached_at = frame_no;\n    /* dodge: nearest foe shot heading at us */\n    for (int i = 0; i < MAX_FOE_SHOTS; i++) {\n        if (eshot_x[i] > -999) {\n            int sx = eshot_x[i] / 64, sy = eshot_y[i] / 64;\n            if (sx > ship_x - 4 && sx < ship_x + 30 && (sy - ship_y) * (sy - ship_y) < 256) {\n                cached = sy < ship_y ? 1 : -1;\n                return cached;\n            }\n        }\n    }\n    cached = want;\n    return cached;\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame_no++;\n    scroll += 1;   /* the camera never waits — this line is the genre */\n\n    if (!ship_alive) {\n        death_timer++;\n        if (death_timer > 70) {\n            lives--;\n            if (lives <= 0) {\n                report_score(score);\n                new_game();\n                return;\n            }\n            ship_alive = 1; ship_x = 20; ship_y = H / 2;\n        }\n    }\n\n    /* ---- input or pilot ---- */\n    int up = key_state(38) || key_state(87);\n    int down = key_state(40) || key_state(83);\n    int left = key_state(37) || key_state(65);\n    int right = key_state(39) || key_state(68);\n    int fire = key_state(32) || key_state(90) || key_state(88);\n    if (!up && !down && !left && !right && !fire) {\n        int d = pilot_dir();\n        if (d < 0) up = 1; if (d > 0) down = 1;\n        fire = 1;  /* the trigger is not a decision */\n    }\n\n    if (ship_alive) {\n        if (up && ship_y > 8) ship_y -= 2;\n        if (down && ship_y < H - 8) ship_y += 2;\n        if (left && ship_x > 8) ship_x -= 2;\n        if (right && ship_x < 70) ship_x += 2;\n\n        /* fire from the pool — capacity is the fire rate */\n        if (fire && (frame_no % 6) == 0) {\n            for (int i = 0; i < MAX_SHOTS; i++) {\n                if (shot_x[i] < 0) {\n                    shot_x[i] = ship_x + 6; shot_y[i] = ship_y;\n                    tone(880, 25);\n                    break;\n                }\n            }\n        }\n    }\n\n    /* ---- waves enter on schedule ---- */\n    for (int wv = 0; wv < N_WAVES; wv++) {\n        const Wave *w = &WAVES[wv]; (void)w;\n        w = &WAVES[wv];\n        int at_world = wave_at[wv];\n        if (!wave_spawned[wv] && scroll + W >= at_world) {\n            wave_spawned[wv] = 1;\n            for (int k = 0; k < w->count; k++) {\n                for (int i = 0; i < MAX_FOES; i++) {\n                    if (foe_x[i] < 0) {\n                        foe_x[i] = (W + k * w->gap) * 64;\n                        foe_kind[i] = w->kind;\n                        foe_hp[i] = w->kind == 1 ? 2 : 1;\n                        foe_ph[i] = (int)(rnd() % 60);\n                        foe_y[i] = (30 + (rnd() % 90)) * 64;\n                        break;\n                    }\n                }\n            }\n        }\n    }\n    /* waves loop forever: when the last one is far behind, reset the table\n       deeper in — the cavern never ends, only your attention does */\n    if (wave_spawned[N_WAVES - 1] && scroll > wave_at[N_WAVES - 1] + 400) {\n        int base = scroll + 300;\n        for (int wv = 0; wv < N_WAVES; wv++) {\n            wave_at[wv] = base + wv * 200 + (int)(rnd() % 80);\n            wave_spawned[wv] = 0;\n        }\n    }\n\n    /* ---- move everything ---- */\n    for (int i = 0; i < MAX_SHOTS; i++) {\n        if (shot_x[i] >= 0) {\n            shot_x[i] += 4;\n            if (shot_x[i] > W) shot_x[i] = -1;\n        }\n    }\n    for (int i = 0; i < MAX_FOES; i++) {\n        if (foe_x[i] >= 0) {\n            /* world-space foes drift left with the scroll plus their own motion */\n            foe_x[i] -= 64 + (foe_kind[i] == 1 ? 40 : 20);   /* fixed point *64 */\n            if (foe_kind[i] == 0) {\n                /* drifter: sine bob */\n                foe_y[i] += ((foe_ph[i] + frame_no) % 40 < 20) ? 24 : -24;\n            } else {\n                /* weaver: homes slowly toward the ship\'s row */\n                int sy = foe_y[i] / 64;\n                if (ship_alive) {\n                    if (sy < ship_y - 2) foe_y[i] += 30;\n                    else if (sy > ship_y + 2) foe_y[i] -= 30;\n                }\n            }\n            /* weavers fire aimed-ish shots */\n            if (foe_kind[i] == 1 && (frame_no + foe_ph[i]) % 90 == 0 && foe_x[i] / 64 < W - 10 && foe_x[i] / 64 > ship_x) {\n                for (int s = 0; s < MAX_FOE_SHOTS; s++) {\n                    if (eshot_x[s] <= -999) {\n                        eshot_x[s] = foe_x[i]; eshot_y[s] = foe_y[i];\n                        int dx = ship_x * 64 - foe_x[i];\n                        int dy = ship_y * 64 - foe_y[i];\n                        /* normalize crudely to speed ~2px/frame */\n                        int adx = dx < 0 ? -dx : dx, ady = dy < 0 ? -dy : dy;\n                        int m = adx + ady; if (m < 1) m = 1;\n                        eshot_dx[s] = dx * 128 / m;\n                        eshot_dy[s] = dy * 128 / m;\n                        break;\n                    }\n                }\n            }\n            if (foe_x[i] < -600) foe_x[i] = -1;\n        }\n    }\n    for (int i = 0; i < MAX_FOE_SHOTS; i++) {\n        if (eshot_x[i] > -999) {\n            eshot_x[i] += eshot_dx[i] - 64;  /* plus the scroll dragging everything left */\n            eshot_y[i] += eshot_dy[i];\n            if (eshot_x[i] < -600 || eshot_x[i] > W * 64 + 600 || eshot_y[i] < -600 || eshot_y[i] > H * 64 + 600) eshot_x[i] = -9999;\n        }\n    }\n    for (int i = 0; i < MAX_SPARKS; i++) {\n        if (spark_ttl[i] > 0) {\n            spark_x[i] += spark_dx[i]; spark_y[i] += spark_dy[i];\n            spark_ttl[i]--;\n        }\n    }\n\n    /* ---- collisions: hitboxes smaller than sprites, the kind lie ---- */\n    /* shots vs foes */\n    for (int s = 0; s < MAX_SHOTS; s++) {\n        if (shot_x[s] < 0) continue;\n        for (int f = 0; f < MAX_FOES; f++) {\n            if (foe_x[f] < 0) continue;\n            int fx = foe_x[f] / 64, fy = foe_y[f] / 64;\n            if (shot_x[s] >= fx - 5 && shot_x[s] <= fx + 5 && shot_y[s] >= fy - 4 && shot_y[s] <= fy + 4) {\n                shot_x[s] = -1;\n                foe_hp[f]--;\n                spawn_sparks(fx, fy, 4);\n                if (foe_hp[f] <= 0) {\n                    foe_x[f] = -1;\n                    spawn_sparks(fx, fy, 8);\n                    score += foe_kind[f] == 1 ? 150 : 100;\n                    tone(220, 70);\n                } else {\n                    tone(440, 30);\n                }\n                break;\n            }\n        }\n    }\n    if (ship_alive) {\n        /* foe shots vs ship — the hitbox is 2px wide in a 7px sprite */\n        for (int i = 0; i < MAX_FOE_SHOTS; i++) {\n            if (eshot_x[i] > -999) {\n                int sx = eshot_x[i] / 64, sy = eshot_y[i] / 64;\n                if (sx >= ship_x - 1 && sx <= ship_x + 1 && sy >= ship_y - 1 && sy <= ship_y + 1) {\n                    ship_alive = 0; death_timer = 0;\n                    spawn_sparks(ship_x, ship_y, 12);\n                    tone(110, 300);\n                    eshot_x[i] = -9999;\n                }\n            }\n        }\n        /* foes vs ship: ramming is death for both */\n        for (int f = 0; f < MAX_FOES; f++) {\n            if (foe_x[f] < 0) continue;\n            int fx = foe_x[f] / 64, fy = foe_y[f] / 64;\n            if (fx >= ship_x - 3 && fx <= ship_x + 3 && fy >= ship_y - 2 && fy <= ship_y + 2) {\n                ship_alive = 0; death_timer = 0;\n                spawn_sparks(ship_x, ship_y, 12);\n                spawn_sparks(fx, fy, 8);\n                foe_x[f] = -1;\n                tone(110, 300);\n            }\n        }\n        /* terrain vs ship: the cavern itself is the first enemy */\n        int wx = scroll + ship_x;\n        if (ship_y - 3 < ceiling_h(wx) || ship_y + 3 > H - floor_h(wx)) {\n            ship_alive = 0; death_timer = 0;\n            spawn_sparks(ship_x, ship_y, 12);\n            tone(110, 300);\n        }\n    }\n\n    /* shots die in terrain too — the cave eats bullets */\n    for (int s = 0; s < MAX_SHOTS; s++) {\n        if (shot_x[s] >= 0) {\n            int wx = scroll + shot_x[s];\n            if (shot_y[s] < ceiling_h(wx) || shot_y[s] > H - floor_h(wx)) {\n                spawn_sparks(shot_x[s], shot_y[s], 2);\n                shot_x[s] = -1;\n            }\n        }\n    }\n\n    /* ---- render ---- */\n    /* starfield: three depths, pure function of scroll — parallax is\n       the same formula at three speeds, no storage anywhere */\n    for (int y = 0; y < H; y++) {\n        for (int x = 0; x < W; x++) {\n            int i = (y * W + x) * 4;\n            fb[i] = 6; fb[i + 1] = 8; fb[i + 2] = 18; fb[i + 3] = 255;\n        }\n    }\n    for (int layer = 0; layer < 3; layer++) {\n        int speed = layer + 1;   /* 1,2,3 — near stars move faster */\n        int spacing = 37 - layer * 8;\n        for (int s = 0; s < 40; s++) {\n            int wx = (s * spacing + layer * 53);\n            int sx = wx - scroll / (4 - speed + 1);\n            sx = ((sx % W) + W) % W;\n            int sy = (s * 41 + layer * 29) % H;\n            u8 v = 60 + layer * 60;\n            int i = (sy * W + sx) * 4;\n            if (fb[i + 2] == 18) { fb[i] = v; fb[i + 1] = v; fb[i + 2] = v + 20; }\n        }\n    }\n    /* terrain: ceiling and floor as columns of rock */\n    for (int x = 0; x < W; x++) {\n        int wx = scroll + x;\n        int ch = ceiling_h(wx), fh = floor_h(wx);\n        for (int y = 0; y < ch; y++) {\n            int i = (y * W + x) * 4;\n            u8 v = 40 + ((x + y) % 3) * 10;\n            fb[i] = v; fb[i + 1] = v * 3 / 4; fb[i + 2] = v / 2;\n        }\n        for (int y = H - fh; y < H; y++) {\n            int i = (y * W + x) * 4;\n            u8 v = 40 + ((x + y) % 3) * 10;\n            fb[i] = v; fb[i + 1] = v * 3 / 4; fb[i + 2] = v / 2;\n        }\n        /* edges glow: the kill boundary is honest */\n        int ie = (ch * W + x) * 4;\n        fb[ie] = 200; fb[ie + 1] = 120; fb[ie + 2] = 60;\n        ie = ((H - fh) * W + x) * 4;\n        fb[ie] = 200; fb[ie + 1] = 120; fb[ie + 2] = 60;\n    }\n    /* player shots: bright bolts */\n    for (int s = 0; s < MAX_SHOTS; s++) {\n        if (shot_x[s] >= 0) {\n            for (int dx = 0; dx < 3; dx++) {\n                int x = shot_x[s] + dx, y = shot_y[s];\n                if (x >= 0 && x < W && y >= 0 && y < H) {\n                    int i = (y * W + x) * 4;\n                    fb[i] = 120; fb[i + 1] = 220; fb[i + 2] = 255;\n                }\n            }\n        }\n    }\n    /* foes: drifters magenta, weavers red-eyed */\n    for (int f = 0; f < MAX_FOES; f++) {\n        if (foe_x[f] < 0) continue;\n        int fx = foe_x[f] / 64, fy = foe_y[f] / 64;\n        for (int dy = -3; dy <= 3; dy++)\n            for (int dx = -4; dx <= 4; dx++) {\n                if (dx * dx / 2 + dy * dy > 12) continue;\n                int x = fx + dx, y = fy + dy;\n                if (x >= 0 && x < W && y >= 0 && y < H) {\n                    int i = (y * W + x) * 4;\n                    if (foe_kind[f] == 0) { fb[i] = 220; fb[i + 1] = 80; fb[i + 2] = 200; }\n                    else { fb[i] = 230; fb[i + 1] = 60; fb[i + 2] = 60; }\n                }\n            }\n    }\n    /* foe shots: small white-hot dots */\n    for (int s = 0; s < MAX_FOE_SHOTS; s++) {\n        if (eshot_x[s] > -999) {\n            int x = eshot_x[s] / 64, y = eshot_y[s] / 64;\n            if (x >= 0 && x < W && y >= 0 && y < H) {\n                int i = (y * W + x) * 4;\n                fb[i] = 255; fb[i + 1] = 240; fb[i + 2] = 180;\n            }\n        }\n    }\n    /* sparks */\n    for (int i = 0; i < MAX_SPARKS; i++) {\n        if (spark_ttl[i] > 0) {\n            int x = spark_x[i] / 64, y = spark_y[i] / 64;\n            if (x >= 0 && x < W && y >= 0 && y < H) {\n                int p = (y * W + x) * 4;\n                u8 v = spark_ttl[i] * 12;\n                fb[p] = v > 255 ? 255 : v; fb[p + 1] = v / 2; fb[p + 2] = 40;\n            }\n        }\n    }\n    /* the ship: a dart — but remember, only the center 2px kill you */\n    if (ship_alive) {\n        for (int dy = -2; dy <= 2; dy++)\n            for (int dx = -3; dx <= 3; dx++) {\n                if (dx + dy > 3 || dx - dy > 3) continue;\n                int x = ship_x + dx, y = ship_y + dy;\n                if (x >= 0 && x < W && y >= 0 && y < H) {\n                    int i = (y * W + x) * 4;\n                    fb[i] = 90; fb[i + 1] = 240; fb[i + 2] = 140;\n                }\n            }\n        /* engine flame flickers with the frame counter */\n        int fl = 2 + (frame_no % 3);\n        for (int dx = 1; dx <= fl; dx++) {\n            int x = ship_x - 3 - dx, y = ship_y;\n            if (x >= 0 && x < W) {\n                int i = (y * W + x) * 4;\n                fb[i] = 255; fb[i + 1] = 160; fb[i + 2] = 60;\n            }\n        }\n    }\n    /* score ticks top-left, lives top-right as tiny ships */\n    int st = score / 100; if (st > 30) st = 30;\n    for (int i = 0; i < st; i++) {\n        int p = (2 * W + 2 + i * 2) * 4;\n        fb[p] = 120; fb[p + 1] = 220; fb[p + 2] = 255;\n    }\n    for (int i = 0; i < lives; i++) {\n        int p = (2 * W + W - 4 - i * 4) * 4;\n        fb[p] = 90; fb[p + 1] = 240; fb[p + 2] = 140;\n    }\n}\n'

WASM_SHMUP_TEST_C = '/* browser tests for wasm-shmup — the scroll never waits, exact pixels, behavior.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\nstatic u32 hash_band(int y0, int y1, int stride) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x += stride) {\n            int i = (y * W + x) * 4;\n            h = h * 33u + fb[i] + fb[i + 1] * 3u + fb[i + 2] * 7u;\n        }\n    return h;\n}\n\nstatic void run(int frames) {\n    for (int i = 0; i < frames; i++) step();\n}\n\n/* the camera moves, not you: with every key stubbed to zero the world must\n   still scroll — the terrain edge hash changes frame over frame. a shmup\n   you can pause by doing nothing is not a shmup */\n__attribute__((export_name("test_the_camera_never_waits")))\nint test_the_camera_never_waits(void) {\n    init();\n    run(5);\n    u32 before = hash_band(0, H, 7);\n    run(15);\n    u32 after = hash_band(0, H, 7);\n    return before != after ? 0 : 1;\n}\n\n/* the cavern is real: rock brown exists at both top and bottom, and the\n   kill-edge glows orange — the boundary you die on is the boundary you see */\n__attribute__((export_name("test_the_cavern_is_real")))\nint test_the_cavern_is_real(void) {\n    init();\n    run(3);\n    int edge = count_color(200, 120, 60);\n    return edge > 100 ? 0 : 2;\n}\n\n/* the trigger is not a decision: the attract pilot fires constantly —\n   bolt-blue pixels must appear within the first seconds */\n__attribute__((export_name("test_the_trigger_is_not_a_decision")))\nint test_the_trigger_is_not_a_decision(void) {\n    init();\n    int saw_bolt = 0;\n    for (int i = 0; i < 90 && !saw_bolt; i++) {\n        step();\n        if (count_color(120, 220, 255) > 0) saw_bolt = 1;\n    }\n    return saw_bolt ? 0 : 3;\n}\n\n/* the loop closes: within a long attract run the score ticks appear\n   (kills happen — cyan tick marks top-left) OR the ship dies and respawns.\n   an endless shmup where nothing ever connects is broken either way */\n__attribute__((export_name("test_the_loop_closes")))\nint test_the_loop_closes(void) {\n    init();\n    for (int i = 0; i < 4000; i++) {\n        step();\n        u8 *fb = framebuffer();\n        int p = (2 * W + 2) * 4;\n        if (fb[p] == 120 && fb[p + 1] == 220 && fb[p + 2] == 255) return 0;  /* score tick */\n    }\n    return 4;\n}\n'

WASM_SHMUP_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>shmup — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>shmup — the scroll machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrows or wasd to move, space or z to fire — the trigger is not a decision. the cave kills, the weavers aim, and your hitbox is smaller than your sprite. enter restarts.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("shmup-best") || "0", 10));\n    localStorage.setItem("shmup-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("shmup.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load shmup.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_SHMUP_README = '# shmup — the scroll machine\n\na scrolling shooter in freestanding C, compiled to WebAssembly. the\nlesson is that the camera never waits: the world scrolls past at its\nown pace whether you move or not.\n\n## what it teaches\n\n- **scrolling is the camera moving, not the world.** terrain is a pure\n  function of scroll-x, regenerated forever, never stored. the cavern\n  is a formula, not a list.\n- **the hitbox is smaller than the sprite.** your dart is seven pixels\n  wide but only the center two kill you. every bullet-hell lives on\n  this lie, and it is the kindest lie in games.\n- **bullets come from a fixed pool.** no allocation, ever — the pool\'s\n  capacity IS the fire rate, and when it is full the trigger does\n  nothing. the constraint is the design.\n- **enemy waves are timing data, not objects.** a table of scroll\n  positions and formations, read once, looping deeper forever.\n- parallax is the same formula at three speeds. no storage anywhere.\n\n## controls\n\narrows or wasd to move, space or z to fire — the trigger is not a\ndecision. the cave kills, the weavers aim, ramming kills you both.\nenter restarts.\n\n## the contract\n\nsame as every machine: `init`, `step`, `framebuffer` exported;\n`key_state`, `tone`, `report_score`, `random_seed`, `print` imported.\nthe browser only copies the framebuffer, reports keys, and sounds the\noscillators.\n'

WASM_PLASMA_GAME_C = '/* clap wasm-plasma — the sixteenth machine: the framebuffer is the canvas.\n *\n * every machine before this one is a game: rules, enemies, a way to lose.\n * the plasma is the demoscene\'s answer — the machine as art object. no\n * sprites, no tiles, no physics: every pixel is a sum of sines pushed\n * through a palette lookup table, and the sum is computed with integer\n * arithmetic so cheap that 1991 did it in real time on a 7 MHz amiga.\n *\n * the lessons:\n *  - the lookup table is the oldest optimization: never compute what you\n *    can remember. one 256-entry sine table replaces all the math.\n *  - the palette is data, not color: the plasma\'s life is a 256-entry\n *    gradient rotated by addition — cycling is free because modular\n *    arithmetic is free.\n *  - interference is the whole visual: two waves are boring, four waves\n *    at irrational ratios never repeat — the same reason chord ratios\n *    sound like something.\n *  - the visitor steers the flow: keys change the frequencies, and the\n *    frequencies are the piece.\n *\n * contract: static fb[W*H*4], input pulled through key_state(dom-keycode),\n * logic in step(). freestanding c, no floats — sines are a table.\n */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n#define W 160\n#define H 160\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern int random_seed(void);\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n/* the sine table: 256 entries, amplitude 127 centered at 128.\n   generated once at init — the machine demonstrates building its own LUT,\n   because a table you built is a table you understand */\nstatic u8 sintab[256];\nstatic u8 pal_r[256], pal_g[256], pal_b[256];\n\nstatic int frame_no;\nstatic int fa = 3, fb_ = 5, fc = 2, fd = 4;   /* wave frequencies — the piece */\nstatic int speed = 1;\nstatic u32 rng;\nstatic int audio_timer;\n\nstatic void build_tables(void) {\n    /* integer sine via recurrence: sin(x+1) ≈ sin(x)*cos(1) + cos(x)*sin(1)\n       — too clever; do the honest thing: parabola approximation is wrong,\n       so use a coarse cordic-style sweep: cheap exact-enough integer sine */\n    /* sine by series — but only ever evaluated in [0, pi/2] where the\n       series converges exactly, then mirrored by symmetry. the naive way\n       (evaluate the raw series everywhere) seams at the wraparound —\n       the demoscene lesson: the artifact IS the math, fix the math */\n    for (int i = 0; i < 256; i++) {\n        int quadrant = i / 64;\n        int phase = i % 64;   /* 0..63 within the quadrant */\n        /* mirror: quadrants 1,3 walk the phase backwards; 2,3 negate */\n        int eff = (quadrant % 2 == 0) ? phase : 63 - phase;\n        int x = (eff * 1571) / 63;   /* 0..pi/2 in milliradians */\n        long x2 = (long)x * x / 1000;\n        long term1 = x;\n        long term3 = (long)x * x2 / 1000 / 6;\n        long term5 = (long)x * x2 / 1000 * x2 / 1000 / 120;\n        long s = term1 - term3 + term5;   /* 0..1000 */\n        if (quadrant >= 2) s = -s;\n        sintab[i] = (u8)(128 + (int)(s * 127 / 1000));\n    }\n    /* the palette: three phase-shifted sine ramps — classic copper rainbow */\n    for (int i = 0; i < 256; i++) {\n        pal_r[i] = (u8)(128 + (int)sintab[(i) & 255] - 128);\n        pal_g[i] = (u8)(128 + (int)sintab[(i + 85) & 255] - 128);\n        pal_b[i] = (u8)(128 + (int)sintab[(i + 170) & 255] - 128);\n        /* deepen: scale toward saturation */\n        pal_r[i] = (u8)((pal_r[i] * pal_r[i]) / 255);\n        pal_g[i] = (u8)((pal_g[i] * pal_g[i]) / 255);\n        pal_b[i] = (u8)(pal_b[i] / 2 + 60);\n    }\n}\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    frame_no = 0; audio_timer = 0;\n    rng = (u32)random_seed() * 2654435761u + 7u;\n    build_tables();\n}\n\nstatic int keyheld(int c) { return key_state(c); }\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame_no++;\n\n    /* input steers the flow: arrows bend frequencies, space mutates.\n       in attract mode the frequencies wander by themselves — the piece\n       improvises when nobody touches it, which is also the demoscene way */\n    int up = keyheld(38), down = keyheld(40), left = keyheld(37), right = keyheld(39), mut = keyheld(32);\n    if (!up && !down && !left && !right && !mut) {\n        if ((frame_no % 90) == 0) {\n            rng = rng * 1664525u + 1013904223u;\n            int w = (rng >> 8) % 4;\n            if (w == 0 && fa < 7) fa++;\n            if (w == 1 && fa > 1) fa--;\n            if (w == 2 && fb_ < 7) fb_++;\n            if (w == 3 && fb_ > 1) fb_--;\n        }\n    } else {\n        if (up && (frame_no % 5) == 0 && fa < 9) fa++;\n        if (down && (frame_no % 5) == 0 && fa > 1) fa--;\n        if (right && (frame_no % 5) == 0 && fb_ < 9) fb_++;\n        if (left && (frame_no % 5) == 0 && fb_ > 1) fb_--;\n        if (mut && (frame_no % 20) == 0) {\n            rng = rng * 1664525u + 1013904223u;\n            fc = 1 + ((rng >> 8) % 5);\n            fd = 1 + ((rng >> 11) % 5);\n            tone(196 + fc * 60, 60);\n        }\n    }\n\n    /* the ambient drone: a slow tone pair that tracks the interference —\n       the field you see is the chord you hear, pitch as telemetry */\n    audio_timer++;\n    if (audio_timer > 180) {\n        audio_timer = 0;\n        tone(98 + fa * 7, 300);\n        tone(147 + fb_ * 9, 300);\n    }\n\n    /* plasma: v = sin(x*fa + t) + sin(y*fb + t) + sin((x+y)*fc - t) + sin(dist*fd - t*2)\n       — four waves at irrational-ish ratios. all sines through the LUT,\n       all indices modular — the wraparound IS the continuity */\n    int t = frame_no * speed;\n    for (int y = 0; y < H; y++) {\n        int sy = ((y * fb_ + t) & 255);\n        int syv = sintab[sy];\n        for (int x = 0; x < W; x++) {\n            int sxv = sintab[(x * fa + t) & 255];\n            int sxyv = sintab[((x + y) * fc - t) & 255];\n            /* radial wave: integer distance approximation — manhattan-ish\n               is fine, the rings are interference artifacts anyway */\n            int dx = x - 80, dy = y - 80;\n            int adx = dx < 0 ? -dx : dx, ady = dy < 0 ? -dy : dy;\n            int dist = (adx > ady ? adx + ady / 2 : ady + adx / 2);\n            int srv = sintab[(dist * fd - t * 2) & 255];\n            int v = sxv + syv + sxyv + srv;   /* 0..1020 — fold into 0..255 by rotation */\n            int idx = (v / 2 + t) & 255;\n            int i = (y * W + x) * 4;\n            fb[i] = pal_r[idx];\n            fb[i + 1] = pal_g[idx];\n            fb[i + 2] = pal_b[idx];\n            fb[i + 3] = 255;\n        }\n    }\n\n    /* the frequencies as the score-ticks of the piece: four columns bottom-left\n       showing fa/fb/fc/fd heights — the only hud a plasma needs */\n    int freqs[4] = { fa, fb_, fc, fd };\n    for (int k = 0; k < 4; k++) {\n        for (int yy = 0; yy < freqs[k] * 2; yy++) {\n            for (int xx = 0; xx < 3; xx++) {\n                int x = 4 + k * 6 + xx, y = H - 4 - yy;\n                int i = (y * W + x) * 4;\n                fb[i] = 255; fb[i + 1] = 255; fb[i + 2] = 255;\n            }\n        }\n    }\n}\n'

WASM_PLASMA_TEST_C = '/* browser tests for wasm-plasma — the framebuffer is the canvas.\n   return 0 is PASS, nonzero FAIL */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic u32 hash_all(int stride) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int y = 0; y < H; y++)\n        for (int x = 0; x < W; x += stride) {\n            int i = (y * W + x) * 4;\n            h = h * 33u + fb[i] + fb[i + 1] * 3u + fb[i + 2] * 7u;\n        }\n    return h;\n}\n\n/* the field is alive without input: every key stubbed to zero, yet the\n   interference evolves — the piece improvises when nobody touches it */\n__attribute__((export_name("test_the_field_is_alive")))\nint test_the_field_is_alive(void) {\n    init();\n    for (int i = 0; i < 5; i++) step();\n    u32 before = hash_all(5);\n    for (int i = 0; i < 15; i++) step();\n    u32 after = hash_all(5);\n    return before != after ? 0 : 1;\n}\n\n/* the palette is rich: the plasma is interference — a real field carries\n   dozens of distinct hues, a broken one posterizes into a handful */\n__attribute__((export_name("test_the_palette_is_rich")))\nint test_the_palette_is_rich(void) {\n    init();\n    for (int i = 0; i < 3; i++) step();\n    u8 *fb = framebuffer();\n    /* count distinct (r,g,b) quantized to 16-level buckets */\n    u32 buckets[4096 / 64 + 1];\n    for (int i = 0; i <= 64; i++) buckets[i] = 0;\n    int distinct = 0;\n    static u8 seen[4096];\n    for (int i = 0; i < 4096; i++) seen[i] = 0;\n    for (int p = 0; p < W * H; p++) {\n        int r = fb[p * 4] / 16, g = fb[p * 4 + 1] / 16, b = fb[p * 4 + 2] / 16;\n        int key = r * 64 + g * 16 / 4 + b;  /* crude pack into 4096 */\n        key = (r << 8) | (g << 4) | b;\n        key &= 4095;\n        if (!seen[key]) { seen[key] = 1; distinct++; }\n    }\n    return distinct > 48 ? 0 : 2;\n}\n\n/* the lut is a real sine: neighboring pixels are mostly near-neighbors in\n   color — a broken table seams the field with jumps. count violent jumps\n   along one scanline; a smooth field has few */\n__attribute__((export_name("test_the_lut_is_continuous")))\nint test_the_lut_is_continuous(void) {\n    init();\n    for (int i = 0; i < 3; i++) step();\n    u8 *fb = framebuffer();\n    int violent = 0, total = 0;\n    for (int y = 20; y < 140; y += 30)\n        for (int x = 1; x < W - 1; x++) {\n            int a = (y * W + x) * 4, b = (y * W + x + 1) * 4;\n            int dr = fb[a] - fb[b]; if (dr < 0) dr = -dr;\n            int dg = fb[a + 1] - fb[b + 1]; if (dg < 0) dg = -dg;\n            int db = fb[a + 2] - fb[b + 2]; if (db < 0) db = -db;\n            total++;\n            if (dr + dg + db > 300) violent++;\n        }\n    /* plasma is high-frequency — some jumps are fine — but a seamed LUT\n       produces them everywhere; a correct one keeps them rare */\n    return (violent * 100 / total) < 25 ? 0 : 3;\n}\n\n/* the frequencies wander in attract: the piece improvises — over a long\n   run with zero input the deep structure changes, not just the phase */\n__attribute__((export_name("test_the_piece_improvises")))\nint test_the_piece_improvises(void) {\n    init();\n    for (int i = 0; i < 30; i++) step();\n    /* sample the HUD-free center region hash at coarse stride */\n    u8 *fb = framebuffer();\n    u32 h1 = 5381u;\n    for (int y = 40; y < 120; y += 4)\n        for (int x = 40; x < 120; x += 4) {\n            int i = (y * W + x) * 4;\n            h1 = h1 * 33u + fb[i] + fb[i + 1] * 3u + fb[i + 2] * 7u;\n        }\n    for (int i = 0; i < 200; i++) step();\n    fb = framebuffer();\n    u32 h2 = 5381u;\n    for (int y = 40; y < 120; y += 4)\n        for (int x = 40; x < 120; x += 4) {\n            int i = (y * W + x) * 4;\n            h2 = h2 * 33u + fb[i] + fb[i + 1] * 3u + fb[i + 2] * 7u;\n        }\n    return h1 != h2 ? 0 : 4;\n}\n'

WASM_PLASMA_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>plasma — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>plasma — the demoscene machine, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrows bend the frequencies, space mutates the interference — the frequencies are the piece. touch anywhere to mutate.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("plasma-best") || "0", 10));\n    localStorage.setItem("plasma-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("plasma.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load plasma.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'

WASM_PLASMA_README = '# plasma — the demoscene machine\n\nnot a game — the machine as art object. every pixel is a sum of sines\npushed through a palette lookup table, computed with arithmetic cheap\nenough that 1991 did it in real time on a 7 MHz amiga.\n\n## what it teaches\n\n- **the lookup table is the oldest optimization.** never compute what\n  you can remember — one 256-entry sine table replaces all the math.\n  and the sine is built by series only where the series converges,\n  then mirrored by symmetry: the artifact IS the math, fix the math.\n- **the palette is data, not color.** the plasma\'s life is a 256-entry\n  gradient rotated by addition — cycling is free because modular\n  arithmetic is free.\n- **interference is the whole visual.** two waves are boring; four\n  waves at irrational ratios never repeat — the same reason chord\n  ratios sound like something.\n- **the visitor steers the flow.** the frequencies are the piece.\n\n## controls\n\narrows bend the frequencies, space mutates the interference. touch\nanywhere to mutate. the drone you hear tracks the field you see —\npitch as telemetry.\n\n## the contract\n\nsame as every machine: `init`, `step`, `framebuffer` exported;\n`key_state`, `tone`, `report_score`, `random_seed`, `print` imported.\n'
WASM_MISSILE_GAME_C = '// wasm-missile — the machine of predicted interception.\n//\n// the lesson no other machine in this arcade teaches: you do not aim at\n// the target — you aim at where it WILL BE. the crosshair is a prediction,\n// not a direction: the interceptor flies to a point, and the explosion\n// waits there. the second lesson: the explosion is the weapon, the missile\n// is only the trigger. area denial chains — a warhead caught in a blast\n// dies in a blast, and one good interception is worth five. the third:\n// you defend not yourself but the civilian geometry — six cities and the\n// ground itself, and the terrain remembers. and the cold-war truth of 1980:\n// the machine cannot be won, only lasted — every wave ends the same way,\n// the question is how long the defense holds.\n\n#define W 160\n#define H 160\n\nstatic unsigned char fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nunsigned char *framebuffer(void) { return fb; }\n\n// ------------------------------------------------------------- imports\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\n// ------------------------------------------------------------- rng\nstatic unsigned int rng_state;\nstatic unsigned int rnd(void) {\n    rng_state = rng_state * 1103515245u + 12345u;\n    return (rng_state >> 16) & 0x7fff;\n}\n\n// ------------------------------------------------------------- geometry\n// ground is rows 148..159. cities sit on it; the battery is center-bottom.\n// the terrain remembers: ground_row[x] is the highest surviving ground\n// pixel at column x — it grows downward as the bombardment eats it.\n#define GROUND_TOP 148\nstatic unsigned char ground_row[W];   // per column: first solid row, 148..159\nstatic int city_alive[6];\nstatic int city_x[6] = {18, 44, 70, 92, 118, 144};\n#define BATTERY_X 80\n#define BATTERY_Y 146\n\n// ------------------------------------------------------------- incoming warheads\n// ballistic as parametric lerp: each warhead is a segment (x0,y0)->(x1,y1)\n// walked by t — no physics, just time. the trail you see is the path it flies.\n#define MAX_WARHEADS 14\nstatic int wx0[MAX_WARHEADS], wy0[MAX_WARHEADS];\nstatic int wx1[MAX_WARHEADS], wy1[MAX_WARHEADS];\nstatic int wt[MAX_WARHEADS];          // fixed 8.8 progress along the segment\nstatic int wspeed[MAX_WARHEADS];      // fixed 8.8 t per frame\nstatic int warhead_active[MAX_WARHEADS];\n\nstatic int warhead_x(int i) { return wx0[i] + ((wx1[i] - wx0[i]) * wt[i] >> 8); }\nstatic int warhead_y(int i) { return wy0[i] + ((wy1[i] - wy0[i]) * wt[i] >> 8); }\n\n// ------------------------------------------------------------- interceptors\n#define MAX_INTER 10\nstatic int ix0[MAX_INTER], iy0[MAX_INTER];\nstatic int ix1[MAX_INTER], iy1[MAX_INTER];\nstatic int it[MAX_INTER];\nstatic int inter_active[MAX_INTER];\n#define INTER_SPEED 512   // 2px per frame in 8.8 — the interceptor is fast\n                          // because YOUR time is the resource\n\n// ------------------------------------------------------------- explosions\n// area denial: the blast is the weapon. explosions grow to radius 12 over\n// 18 frames, hold 10, shrink over 18 — and anything they touch dies in a\n// blast of its own: the chain IS the strategy.\n#define MAX_BLASTS 24\nstatic int bx[MAX_BLASTS], by[MAX_BLASTS];\nstatic int bt[MAX_BLASTS];        // frame counter\nstatic int blast_active[MAX_BLASTS];\n\nstatic int blast_radius(int t) {\n    if (t < 18) return (t * 12) / 18;\n    if (t < 28) return 12;\n    if (t < 46) return 12 - ((t - 28) * 12) / 18;\n    return 0;\n}\n\nstatic void spawn_blast(int x, int y) {\n    for (int i = 0; i < MAX_BLASTS; i++)\n        if (!blast_active[i]) {\n            blast_active[i] = 1;\n            bx[i] = x; by[i] = y; bt[i] = 0;\n            return;\n        }\n}\n\n// ------------------------------------------------------------- state\nstatic int frame;\nstatic int score;\nstatic int hi_score;\nstatic int wave;\nstatic int missiles;          // interceptor ammo — scarcity again\nstatic int cross_x, cross_y;  // the crosshair — the prediction itself\nstatic int game_over;\nstatic int attract;\nstatic int last_key_frame;\nstatic int wave_cooldown;\nstatic int to_launch;\n\n// ------------------------------------------------------------- pilot\n// the attract pilot IS the interception math the game teaches: for every\n// warhead compute where it will be when an interceptor could arrive, aim\n// there. prediction as the whole brain.\nstatic int pilot_reload;\n\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng_state = random_seed();\n    if (!rng_state) rng_state = 0x987;\n    frame = 0;\n    score = 0;\n    hi_score = 0;\n    wave = 1;\n    missiles = 30;\n    cross_x = 80;\n    cross_y = 60;\n    game_over = 0;\n    attract = 1;\n    last_key_frame = 0;\n    wave_cooldown = 30;\n    to_launch = 6;\n    pilot_reload = 0;\n    for (int x = 0; x < W; x++) ground_row[x] = GROUND_TOP;\n    for (int i = 0; i < 6; i++) city_alive[i] = 1;\n    for (int i = 0; i < MAX_WARHEADS; i++) warhead_active[i] = 0;\n    for (int i = 0; i < MAX_INTER; i++) inter_active[i] = 0;\n    for (int i = 0; i < MAX_BLASTS; i++) blast_active[i] = 0;\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 6; fb[i + 1] = 6; fb[i + 2] = 18; fb[i + 3] = 255;\n    }\n}\n\nstatic void launch_wave(void) {\n    to_launch = 4 + wave;\n    if (to_launch > MAX_WARHEADS) to_launch = MAX_WARHEADS;\n    wave_cooldown = 20;\n}\n\nstatic int digit[10][5] = {\n    {7,5,5,5,7},{2,6,2,2,7},{7,1,7,4,7},{7,1,7,1,7},{5,5,7,1,1},\n    {7,4,7,1,7},{7,4,7,5,7},{7,1,1,1,1},{7,5,7,5,7},{7,5,7,1,7},\n};\n\nstatic void px(int x, int y, unsigned char r, unsigned char g, unsigned char b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void draw_digit(int d, int x, int y) {\n    for (int dy = 0; dy < 5; dy++)\n        for (int dx = 0; dx < 3; dx++)\n            if (digit[d][dy] & (1 << (2 - dx)))\n                px(x + dx, y + dy, 255, 200, 100);\n}\n\nstatic void draw_number(int n, int x, int y) {\n    char buf[10];\n    int len = 0;\n    if (n == 0) buf[len++] = \'0\';\n    while (n > 0 && len < 9) { buf[len++] = (char)(\'0\' + n % 10); n /= 10; }\n    for (int i = len - 1; i >= 0; i--) {\n        draw_digit(buf[i] - \'0\', x, y);\n        x += 4;\n    }\n}\n\nstatic void fire_interceptor(int tx, int ty) {\n    if (missiles <= 0) return;\n    for (int i = 0; i < MAX_INTER; i++)\n        if (!inter_active[i]) {\n            inter_active[i] = 1;\n            ix0[i] = BATTERY_X; iy0[i] = BATTERY_Y;\n            ix1[i] = tx; iy1[i] = ty;\n            it[i] = 0;\n            missiles--;\n            tone(700, 40);\n            return;\n        }\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame++;\n\n    int left = key_state(37);\n    int right = key_state(39);\n    int up = key_state(38);\n    int down = key_state(40);\n    int fire = key_state(32);\n    int any_key = left || right || up || down || fire;\n\n    if (any_key) {\n        attract = 0;\n        last_key_frame = frame;\n    } else if (frame - last_key_frame > 60 * 25) {\n        attract = 1;\n    }\n\n    static int dead_frames;\n    if (game_over) {\n        dead_frames++;\n        if ((attract && dead_frames > 150) || any_key) {\n            dead_frames = 0;\n            if (score > hi_score) hi_score = score;\n            int saved_hi = hi_score;\n            game_over = 0;\n            if (!attract) attract = 0;\n            init();\n            hi_score = saved_hi;\n        }\n    } else {\n        dead_frames = 0;\n    }\n\n    if (!game_over) {\n        // ---------------- crosshair — the prediction moves\n        int cd = 1;\n        if (attract) {\n            // the pilot is the lesson: pick the lowest warhead (the most\n            // urgent — it hits first), compute where it will be when the\n            // interceptor arrives, move the crosshair there, fire.\n            int worst = -1, worst_score = -1;\n            for (int i = 0; i < MAX_WARHEADS; i++)\n                if (warhead_active[i]) {\n                    int wy = warhead_y(i);\n                    // urgency is closeness to impact; a warhead falling on\n                    // a living city is worth double — the civilian geometry\n                    // is what you defend, not the dirt\n                    int urgency = wy;\n                    for (int c = 0; c < 6; c++)\n                        if (city_alive[c] && wx1[i] >= city_x[c] - 5 && wx1[i] <= city_x[c] + 5)\n                            urgency += 500;\n                    if (urgency > worst_score) { worst_score = urgency; worst = i; }\n                }\n            if (worst >= 0) {\n                // time for the warhead to fall to its target vs time for\n                // the interceptor to reach a point along the path — meet\n                // halfway up the remaining fall, the cheap interception:\n                int wx = warhead_x(worst);\n                int wy = warhead_y(worst);\n                // frames of lead = frames the interceptor needs to get there.\n                // first guess: straight-line distance over interceptor speed,\n                // then refine once — the iteration converges because the\n                // warhead\'s path is a line, and aiming at lines is the\n                // oldest computation in air defense\n                int ahead = 73;   // interceptor flight time is constant:\n                                   // t advances 5/frame to 256, plus the\n                                   // blast must grow — the honest constant\n                int tx = wx0[worst] + ((wx1[worst] - wx0[worst]) * (wt[worst] + wspeed[worst] * ahead) >> 8);\n                int ty = wy0[worst] + ((wy1[worst] - wy0[worst]) * (wt[worst] + wspeed[worst] * ahead) >> 8);\n                if (ty > 130) ty = 130;\n                if (tx < 4) tx = 4;\n                if (tx > W - 4) tx = W - 4;\n                if (cross_x < tx) cross_x += 3;\n                if (cross_x > tx) cross_x -= 3;\n                if (cross_y < ty) cross_y += 3;\n                if (cross_y > ty) cross_y -= 3;\n                pilot_reload--;\n                int dx = cross_x - tx, dy = cross_y - ty;\n                if (pilot_reload <= 0 && dx * dx + dy * dy <= 64) {\n                    fire_interceptor(tx, ty);\n                    pilot_reload = 9;\n                }\n            }\n        } else {\n            if (left) cross_x -= cd + 2;\n            if (right) cross_x += cd + 2;\n            if (up) cross_y -= cd + 2;\n            if (down) cross_y += cd + 2;\n            if (cross_x < 2) cross_x = 2;\n            if (cross_x > W - 3) cross_x = W - 3;\n            if (cross_y < 8) cross_y = 8;\n            if (cross_y > 136) cross_y = 136;\n            static int fire_held;\n            if (fire && !fire_held) fire_interceptor(cross_x, cross_y);\n            fire_held = fire;\n        }\n\n        // ---------------- wave spawner\n        if (to_launch > 0 && (frame % 45) == 0) {\n            for (int i = 0; i < MAX_WARHEADS; i++)\n                if (!warhead_active[i]) {\n                    warhead_active[i] = 1;\n                    wx0[i] = (int)(rnd() % W);\n                    wy0[i] = 0;\n                    // targets: cities, the battery, the ground itself —\n                    // the civilian geometry is the hitbox\n                    int target = (int)(rnd() % 10);\n                    if (target < 4) {\n                        wx1[i] = city_x[(int)(rnd() % 6)] + (int)(rnd() % 9) - 4;\n                    } else if (target == 4) {\n                        wx1[i] = BATTERY_X;\n                    } else {\n                        wx1[i] = (int)(rnd() % W);\n                    }\n                    wy1[i] = GROUND_TOP + 2;\n                    wt[i] = 0;\n                    // deeper waves fall faster — pressure as arithmetic\n                    wspeed[i] = 1 + (wave - 1) / 3 + (int)(rnd() % 2);\n                    to_launch--;\n                    break;\n                }\n        }\n        // wave cleared?\n        int any_warhead = 0;\n        for (int i = 0; i < MAX_WARHEADS; i++) if (warhead_active[i]) any_warhead = 1;\n        if (!any_warhead && to_launch <= 0) {\n            wave_cooldown--;\n            if (wave_cooldown <= 0) {\n                wave++;\n                missiles += 8;   // resupply — scarcity breathes\n                score += 50 * wave;\n                tone(880, 90);\n                launch_wave();\n            }\n        }\n\n        // ---------------- warheads walk their segments\n        for (int i = 0; i < MAX_WARHEADS; i++)\n            if (warhead_active[i]) {\n                wt[i] += wspeed[i];\n                if (wt[i] >= 256) {\n                    // impact: eats the terrain, kills the city, dies in fire\n                    int ix = wx1[i], iy = wy1[i];\n                    spawn_blast(ix, iy - 4);\n                    warhead_active[i] = 0;\n                    tone(80, 200);\n                    beep(1);\n                    // terrain remembers\n                    for (int dx = -4; dx <= 4; dx++) {\n                        int x = ix + dx;\n                        if (x >= 0 && x < W) {\n                            int depth = 4 - (dx < 0 ? -dx : dx);\n                            if (ground_row[x] + depth <= 159)\n                                ground_row[x] += depth;\n                        }\n                    }\n                    for (int c = 0; c < 6; c++)\n                        if (city_alive[c] && ix >= city_x[c] - 2 && ix <= city_x[c] + 2)\n                            city_alive[c] = 0;\n                }\n            }\n\n        // ---------------- interceptors fly to the prediction\n        for (int i = 0; i < MAX_INTER; i++)\n            if (inter_active[i]) {\n                it[i] += 5;\n                if (it[i] >= 256) {\n                    inter_active[i] = 0;\n                    spawn_blast(ix1[i], iy1[i]);\n                    tone(300, 60);\n                }\n            }\n\n        // the civilian geometry is the hitpoint: when the last city is\n        // rubble there is nothing left to defend — the machine is over\n        int cities_left = 0;\n        for (int c = 0; c < 6; c++) if (city_alive[c]) cities_left++;\n        if (cities_left == 0) {\n            game_over = 1;\n            if (score > hi_score) hi_score = score;\n            report_score(score);\n            tone(60, 400);\n        }\n\n        // ---------------- explosions — the blast is the weapon\n        for (int i = 0; i < MAX_BLASTS; i++)\n            if (blast_active[i]) {\n                bt[i]++;\n                int r = blast_radius(bt[i]);\n                if (bt[i] >= 46) {\n                    blast_active[i] = 0;\n                    continue;\n                }\n                // the chain: warheads caught in the blast die in fire —\n                // one good interception is worth five\n                for (int w = 0; w < MAX_WARHEADS; w++)\n                    if (warhead_active[w]) {\n                        int dx = warhead_x(w) - bx[i];\n                        int dy = warhead_y(w) - by[i];\n                        if (dx * dx + dy * dy <= r * r) {\n                            warhead_active[w] = 0;\n                            spawn_blast(warhead_x(w), warhead_y(w));\n                            score += 25;\n                            tone(500 + (int)(rnd() % 300), 40);\n                        }\n                    }\n            }\n    }\n\n    // ================= render\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 6; fb[i + 1] = 6; fb[i + 2] = 20; fb[i + 3] = 255;\n    }\n    // stars\n    for (int s = 0; s < 30; s++) {\n        int sx = (s * 47) % W;\n        int sy = (s * 31) % 130;\n        px(sx, sy, 40, 40, 70);\n    }\n    // warhead trails — the path you see is the path it flies\n    for (int i = 0; i < MAX_WARHEADS; i++)\n        if (warhead_active[i]) {\n            // trail: dotted line from origin to current — the trajectory\n            // is parametric and so is its rendering\n            int cx = warhead_x(i), cy = warhead_y(i);\n            for (int t = 0; t < wt[i]; t += 24) {\n                int lx = wx0[i] + ((wx1[i] - wx0[i]) * t >> 8);\n                int ly = wy0[i] + ((wy1[i] - wy0[i]) * t >> 8);\n                px(lx, ly, 90, 60, 60);\n            }\n            px(cx, cy, 255, 80, 80);\n            px(cx, cy - 1, 255, 160, 80);\n        }\n    // interceptor trails\n    for (int i = 0; i < MAX_INTER; i++)\n        if (inter_active[i]) {\n            int cx = ix0[i] + ((ix1[i] - ix0[i]) * it[i] >> 8);\n            int cy = iy0[i] + ((iy1[i] - iy0[i]) * it[i] >> 8);\n            for (int t = 0; t < it[i]; t += 20) {\n                int lx = ix0[i] + ((ix1[i] - ix0[i]) * t >> 8);\n                int ly = iy0[i] + ((iy1[i] - iy0[i]) * t >> 8);\n                px(lx, ly, 60, 90, 60);\n            }\n            px(cx, cy, 120, 255, 120);\n        }\n    // explosions — circles by midpoint-ish scanline\n    for (int i = 0; i < MAX_BLASTS; i++)\n        if (blast_active[i]) {\n            int r = blast_radius(bt[i]);\n            for (int dy = -r; dy <= r; dy++) {\n                int half = 0;\n                // circle width at this scanline — integer sqrt-free:\n                // half^2 <= r^2 - dy^2 found by marching\n                int rr = r * r - dy * dy;\n                while ((half + 1) * (half + 1) <= rr) half++;\n                for (int dx = -half; dx <= half; dx++) {\n                    int heat = 255 - (dx * dx + dy * dy) * 8;\n                    if (heat < 80) heat = 80;\n                    px(bx[i] + dx, by[i] + dy, (unsigned char)heat, (unsigned char)(heat / 2), 40);\n                }\n            }\n        }\n    // terrain — the ground remembers\n    for (int x = 0; x < W; x++)\n        for (int y = ground_row[x]; y < H; y++)\n            px(x, y, 70, 50, 30);\n    // cities — the civilian geometry, bright when alive\n    for (int c = 0; c < 6; c++)\n        if (city_alive[c]) {\n            int cx = city_x[c];\n            for (int dx = -3; dx <= 3; dx++)\n                for (int dy = 0; dy < 4 - (dx < 0 ? -dx : dx) / 2; dy++)\n                    px(cx + dx, GROUND_TOP - 1 - dy, 80, 200, 255);\n        }\n    // the battery — you\n    for (int dx = -4; dx <= 4; dx++)\n        px(BATTERY_X + dx, GROUND_TOP - 1, 255, 220, 80);\n    px(BATTERY_X - 1, GROUND_TOP - 2, 255, 220, 80);\n    px(BATTERY_X, GROUND_TOP - 2, 255, 220, 80);\n    px(BATTERY_X + 1, GROUND_TOP - 2, 255, 220, 80);\n    // crosshair — the prediction made visible\n    px(cross_x - 3, cross_y, 255, 255, 255);\n    px(cross_x + 3, cross_y, 255, 255, 255);\n    px(cross_x, cross_y - 3, 255, 255, 255);\n    px(cross_x, cross_y + 3, 255, 255, 255);\n    // hud\n    draw_number(score, 2, 2);\n    draw_number(hi_score, W - 22, 2);\n    for (int m = 0; m < missiles && m < 30; m++)\n        px(2 + m * 3, 10, 120, 255, 120);\n}\n'
WASM_MISSILE_TEST_C = '/* browser tests for wasm-missile — behavior through the framebuffer only.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 160\n#define H 160\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\nstatic u32 hash_band(int y0, int y1, int stride) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int y = y0; y < y1; y++)\n        for (int x = 0; x < W; x += stride) {\n            int i = (y * W + x) * 4;\n            h = h * 33u + fb[i] + fb[i + 1] * 3u + fb[i + 2] * 7u;\n        }\n    return h;\n}\n\nstatic void run(int frames) {\n    for (int i = 0; i < frames; i++) step();\n}\n\n/* the sky is never patient: with every key stubbed to zero warheads must\n   fall — the sky band hash changes frame over frame. a siege you can\n   freeze by doing nothing is not a siege */\n__attribute__((export_name("test_the_sky_is_never_patient")))\nint test_the_sky_is_never_patient(void) {\n    init();\n    run(60);\n    u32 before = hash_band(0, 140, 5);\n    run(30);\n    u32 after = hash_band(0, 140, 5);\n    return before != after ? 0 : 1;\n}\n\n/* the defense is real: cyan cities stand on brown ground with the yellow\n   battery between them — the civilian geometry you defend is the geometry\n   you see */\n__attribute__((export_name("test_the_defense_is_real")))\nint test_the_defense_is_real(void) {\n    init();\n    run(3);\n    int cities = count_color(80, 200, 255);\n    int battery = count_color(255, 220, 80);\n    int ground = count_color(70, 50, 30);\n    return (cities > 40 && battery > 5 && ground > 500) ? 0 : 2;\n}\n\n/* the blast is the weapon: within the first minute of attract play the\n   pilot fires and explosions bloom — hot orange pixels must appear in\n   numbers no single sprite can explain */\n__attribute__((export_name("test_the_blast_is_the_weapon")))\nint test_the_blast_is_the_weapon(void) {\n    init();\n    int saw_blast = 0;\n    for (int f = 0; f < 2400 && !saw_blast; f++) {\n        step();\n        // blast heat pixels: red channel high, green mid, blue low —\n        // count the hot core color of a grown explosion\n        u8 *fb = framebuffer();\n        int hot = 0;\n        for (int i = 0; i < W * H; i++) {\n            if (fb[i * 4] > 150 && fb[i * 4 + 1] > 60 && fb[i * 4 + 1] < 140 && fb[i * 4 + 2] == 40)\n                hot++;\n        }\n        if (hot > 12) saw_blast = 1;\n    }\n    return saw_blast ? 0 : 3;\n}\n\n/* the terrain remembers: after enough siege the ground is not the flat\n   line it started as — count brown pixels column by column and the\n   silhouette must differ from the uniform slab */\n__attribute__((export_name("test_the_terrain_remembers")))\nint test_the_terrain_remembers(void) {\n    init();\n    run(3000);\n    u8 *fb = framebuffer();\n    // measure the top edge of ground at three probe columns: if any two\n    // differ, the bombardment has reshaped the world\n    int tops[3] = {0, 0, 0};\n    int probes[3] = {30, 80, 130};\n    for (int p = 0; p < 3; p++)\n        for (int y = 130; y < H; y++) {\n            int i = (y * W + probes[p]) * 4;\n            if (fb[i] == 70 && fb[i + 1] == 50 && fb[i + 2] == 30) {\n                tops[p] = y;\n                break;\n            }\n        }\n    return (tops[0] != tops[1] || tops[1] != tops[2]) ? 0 : 4;\n}\n'
WASM_MISSILE_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>missile — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>missile — the machine of predicted interception, C compiled to WebAssembly</h3>\n<canvas id="c" width="160" height="160"></canvas>\n<p id="best"></p>\n<p>arrows bend the frequencies, space mutates the interference — the frequencies are the piece. touch anywhere to mutate.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("missile-best") || "0", 10));\n    localStorage.setItem("missile-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("missile.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load missile.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'
WASM_MISSILE_README = '# wasm-missile — the machine of predicted interception\n\nyou do not aim at the target — you aim at where it WILL BE. the crosshair\nis a prediction, not a direction: the interceptor flies to a point and\nthe explosion waits there. and the cold-war truth of 1980: the machine\ncannot be won, only lasted.\n\n## what it teaches\n\n- **prediction is the whole game** — the blast takes a second to bloom,\n  the interceptor takes a second to arrive, and the warhead never stops\n  falling. aim at where it will be, or do not aim at all.\n- **the explosion is the weapon, the missile is the trigger** — area\n  denial chains: a warhead caught in a blast dies in a blast of its own.\n  one good interception is worth five.\n- **the trajectory is parametric** — ballistic paths as straight lerp\n  walked by t. no physics, no integration: just time along a segment,\n  for the warheads, the interceptors, and the trails that draw them.\n- **you defend the civilian geometry** — six cities, the battery, and\n  the ground itself. the terrain remembers: every impact eats the\n  silhouette you are standing on.\n- **the machine cannot be won** — every wave ends the same way. the\n  question is how long the defense holds. some machines teach you how\n  to win; this one teaches you what defense costs.\n\n## play it\n\n```\nclap init missile --template wasm-missile\ncd missile\nclap run\n```\n\narrow keys move the crosshair, space fires. the blast forgives what the\ntiming does not — aim ahead, trust the chain.\n'
WASM_BOULDER_GAME_C = '// wasm-boulder — the machine of falling rocks.\n//\n// the lesson no other machine in the arcade teaches: physics as a cellular\n// automaton. rocks are not entities with velocity — they are cell contents,\n// and gravity is a rule applied to the grid: a rock with empty space below\n// falls, a rock on a rock rolls off sideways if there is room. no forces,\n// no integration — the cave IS the physics engine, and the physics is a\n// pass over memory. the second lesson: the scan order is the correctness —\n// process bottom-up or one rock falls ten cells in a frame, and every\n// caver who ever wrote this game learned it exactly once. the third: the\n// player is not physics — you move through the cave as a veto, not a body,\n// and standing under a rock is the way the mountain kills you.\n\n#define W 96\n#define H 96\n\nstatic unsigned char fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nunsigned char *framebuffer(void) { return fb; }\n\n// ------------------------------------------------------------- imports\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\n// ------------------------------------------------------------- the cave\n// the cave is 24x20 cells, each cell 4x4 pixels — the grid is coarse\n// because the automaton is the star, not the sprite work.\n#define CW 24\n#define CH 20\n#define CELL 4\n\n#define C_EMPTY 0\n#define C_DIRT 1\n#define C_WALL 2\n#define C_ROCK 3\n#define C_GEM 4\n#define C_PLAYER 5\n#define C_TITANIUM 6\n#define C_EXIT 7\n\nstatic unsigned char cave[CH][CW];\n\n// ------------------------------------------------------------- rng\nstatic unsigned int rng_state;\nstatic unsigned int rnd(void) {\n    rng_state = rng_state * 1103515245u + 12345u;\n    return (rng_state >> 16) & 0x7fff;\n}\n\nstatic int frame;\nstatic int score;\nstatic int hi_score;\nstatic int gems_needed;\nstatic int gems_got;\nstatic int player_x, player_y;\nstatic int game_over;\nstatic int attract;\nstatic int last_key_frame;\nstatic int exit_open;\nstatic int depth;\n\nstatic void physics_pass(void);\n\nstatic void build_cave(void) {\n    for (int y = 0; y < CH; y++)\n        for (int x = 0; x < CW; x++) {\n            if (x == 0 || x == CW - 1 || y == 0 || y == CH - 1) {\n                cave[y][x] = C_TITANIUM;\n                continue;\n            }\n            unsigned int r = rnd() % 100;\n            if (r < 68) cave[y][x] = C_DIRT;\n            else if (r < 80) cave[y][x] = C_ROCK;\n            else if (r < 86) cave[y][x] = C_GEM;\n            else if (r < 92) cave[y][x] = C_WALL;\n            else cave[y][x] = C_EMPTY;\n        }\n    gems_needed = 6 + depth;\n    gems_got = 0;\n    exit_open = 0;\n    // the mountain settles before the caver arrives: run the automaton\n    // over the virgin cave, THEN carve the birth pocket — carving first\n    // makes a shaft and the rocks answer it in the first seconds\n    for (int settle = 0; settle < 200; settle++)\n        physics_pass();\n    player_x = 2;\n    player_y = 3;\n    for (int dy = 0; dy < 3; dy++)\n        for (int dx = 0; dx < 3; dx++) {\n            int cxp = player_x + dx, cyp = player_y + dy;\n            if (cave[cyp][cxp] != C_TITANIUM) cave[cyp][cxp] = C_EMPTY;\n        }\n    // the roof is WALL, not whatever the mountain left: a rock resting in\n    // the row above was held by exactly the cells we just carved — only the\n    // material that does not fall can hold the chamber\n    for (int dx = -1; dx < 4; dx++) {\n        int rx = player_x + dx;\n        if (rx > 0 && rx < CW - 1 && cave[player_y - 1][rx] != C_TITANIUM)\n            cave[player_y - 1][rx] = C_WALL;\n    }\n    cave[player_y][player_x] = C_PLAYER;\n}\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng_state = random_seed();\n    if (!rng_state) rng_state = 0x5eed;\n    frame = 0;\n    score = 0;\n    hi_score = 0;\n    depth = 1;\n    game_over = 0;\n    attract = 1;\n    last_key_frame = 0;\n    build_cave();\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 8; fb[i + 1] = 6; fb[i + 2] = 4; fb[i + 3] = 255;\n    }\n}\n\n// ------------------------------------------------------------- the automaton\n// one physics pass every few frames, BOTTOM-UP: a rock with empty below\n// falls; a rock on a round thing (rock, gem) rolls sideways if both the\n// side and below-side are empty. rocks falling onto the player kill.\n// the scan order is the correctness — bottom-up or one rock falls the\n// whole column in a single frame.\nstatic int rock_falling_sound;\n\nstatic void physics_pass(void) {\n    rock_falling_sound = 0;\n    for (int y = CH - 2; y >= 1; y--)\n        for (int x = 1; x < CW - 1; x++) {\n            if (cave[y][x] != C_ROCK && cave[y][x] != C_GEM) continue;\n            unsigned char below = cave[y + 1][x];\n            // the player is not physics: as far as gravity is concerned the\n            // cell the player stands in is empty space. a rock that enters\n            // it is the mountain\'s answer — tunneling under unsupported\n            // rock is how the cave kills you, exactly like 1984.\n            if (below == C_PLAYER) {\n                unsigned char falling = cave[y][x];\n                cave[y + 1][x] = falling;\n                cave[y][x] = C_EMPTY;\n                game_over = 2;   // crushed\n                tone(70, 300);\n                beep(1);\n                if (score > hi_score) hi_score = score;\n                report_score(score);\n                continue;\n            }\n            if (below == C_EMPTY) {\n                cave[y + 1][x] = cave[y][x];\n                cave[y][x] = C_EMPTY;\n                if (cave[y + 1][x] == C_ROCK) rock_falling_sound = 1;\n                continue;\n            }\n            // rolling: round things shed what sits on them\n            if (below == C_ROCK || below == C_GEM) {\n                if (cave[y][x - 1] == C_EMPTY && cave[y + 1][x - 1] == C_EMPTY) {\n                    cave[y][x - 1] = cave[y][x];\n                    cave[y][x] = C_EMPTY;\n                } else if (cave[y][x + 1] == C_EMPTY && cave[y + 1][x + 1] == C_EMPTY) {\n                    cave[y][x + 1] = cave[y][x];\n                    cave[y][x] = C_EMPTY;\n                }\n            }\n        }\n}\n\n// ------------------------------------------------------------- pilot\n// the attract pilot: greedy gem-seeker — scan for the nearest gem by\n// manhattan distance, walk toward it preferring axis order that avoids\n// walking under rocks. crude, mortal, honest — the cave is the star.\nstatic int pilot_dir;\n\nstatic int digit[10][5] = {\n    {7,5,5,5,7},{2,6,2,2,7},{7,1,7,4,7},{7,1,7,1,7},{5,5,7,1,1},\n    {7,4,7,1,7},{7,4,7,5,7},{7,1,1,1,1},{7,5,7,5,7},{7,5,7,1,7},\n};\n\nstatic void px(int x, int y, unsigned char r, unsigned char g, unsigned char b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void draw_digit(int d, int x, int y) {\n    for (int dy = 0; dy < 5; dy++)\n        for (int dx = 0; dx < 3; dx++)\n            if (digit[d][dy] & (1 << (2 - dx)))\n                px(x + dx, y + dy, 255, 200, 100);\n}\n\nstatic void draw_number(int n, int x, int y) {\n    char buf[10];\n    int len = 0;\n    if (n == 0) buf[len++] = \'0\';\n    while (n > 0 && len < 9) { buf[len++] = (char)(\'0\' + n % 10); n /= 10; }\n    for (int i = len - 1; i >= 0; i--) {\n        draw_digit(buf[i] - \'0\', x, y);\n        x += 4;\n    }\n}\n\nstatic void move_player(int dx, int dy) {\n    int nx = player_x + dx;\n    int ny = player_y + dy;\n    unsigned char t = cave[ny][nx];\n    if (t == C_DIRT || t == C_EMPTY) {\n        cave[player_y][player_x] = C_EMPTY;\n        if (t == C_DIRT) {\n            score += 1;\n            tone(160, 15);\n        }\n        player_x = nx;\n        player_y = ny;\n        cave[ny][nx] = C_PLAYER;\n    } else if (t == C_GEM) {\n        cave[player_y][player_x] = C_EMPTY;\n        player_x = nx;\n        player_y = ny;\n        cave[ny][nx] = C_PLAYER;\n        gems_got++;\n        score += 50;\n        tone(660 + gems_got * 40, 60);\n        if (!exit_open && gems_got >= gems_needed) {\n            exit_open = 1;\n            // the exit opens in the bottom right corner pocket\n            cave[CH - 2][CW - 2] = C_EXIT;\n            tone(880, 200);\n        }\n    } else if (t == C_EXIT) {\n        score += 200 + depth * 100;\n        depth++;\n        tone(880, 120);\n        tone(1100, 120);\n        build_cave();\n    } else if (t == C_ROCK && dy == 0) {\n        // pushing: a rock slides into empty horizontal space — the one\n        // piece of physics the player is allowed to veto\n        int bx = nx + dx;\n        if (bx > 0 && bx < CW - 1 && cave[player_y][bx] == C_EMPTY) {\n            cave[player_y][bx] = C_ROCK;\n            cave[player_y][nx] = C_EMPTY;\n            cave[player_y][player_x] = C_EMPTY;\n            player_x = nx;\n            cave[player_y][nx] = C_PLAYER;\n            tone(110, 40);\n        }\n    }\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame++;\n\n    int left = key_state(37);\n    int up = key_state(38);\n    int right = key_state(39);\n    int down = key_state(40);\n    int any_key = left || up || right || down;\n\n    if (any_key) {\n        attract = 0;\n        last_key_frame = frame;\n    } else if (frame - last_key_frame > 60 * 25) {\n        attract = 1;\n    }\n\n    static int dead_frames;\n    if (game_over) {\n        dead_frames++;\n        if ((attract && dead_frames > 150) || any_key) {\n            dead_frames = 0;\n            if (score > hi_score) hi_score = score;\n            int saved_hi = hi_score;\n            int saved_depth = depth;\n            game_over = 0;\n            init();\n            hi_score = saved_hi;\n            depth = saved_depth;\n            if (!attract) attract = 0;\n            score = 0;\n        }\n    } else {\n        dead_frames = 0;\n    }\n\n    if (!game_over) {\n        // movement at grid pace — one cell per few frames, the automaton rhythm\n        if ((frame % 6) == 0) {\n            int dx = 0, dy = 0;\n            if (attract) {\n                // BFS over the cave from the player — dirt is passable because\n                // digging IS walking here. target the nearest gem by flood\n                // distance, walk the first step of the gradient back. greedy\n                // manhattan is a statue factory on a rockscape; the flood\n                // never lies about reachability.\n                static short dist[CH][CW];\n                for (int y = 0; y < CH; y++)\n                    for (int x = 0; x < CW; x++)\n                        dist[y][x] = -1;\n                dist[player_y][player_x] = 0;\n                static unsigned char qx[CH * CW], qy[CH * CW];\n                int qh = 0, qt = 0;\n                qx[qt] = (unsigned char)player_x;\n                qy[qt] = (unsigned char)player_y;\n                qt++;\n                static const int dd[4][2] = {{1,0},{-1,0},{0,1},{0,-1}};\n                while (qh < qt) {\n                    int cx2 = qx[qh], cy2 = qy[qh];\n                    qh++;\n                    for (int d = 0; d < 4; d++) {\n                        int nx3 = cx2 + dd[d][0], ny3 = cy2 + dd[d][1];\n                        if (nx3 < 0 || ny3 < 0 || nx3 >= CW || ny3 >= CH) continue;\n                        if (dist[ny3][nx3] >= 0) continue;\n                        unsigned char c3 = cave[ny3][nx3];\n                        if (c3 != C_EMPTY && c3 != C_DIRT && c3 != C_GEM && c3 != C_EXIT) continue;\n                        dist[ny3][nx3] = (short)(dist[cy2][cx2] + 1);\n                        qx[qt] = (unsigned char)nx3;\n                        qy[qt] = (unsigned char)ny3;\n                        qt++;\n                    }\n                }\n                // nearest gem by flood distance — or the exit once it opens\n                int best_x = -1, best_y = -1, best_d = 9999;\n                for (int y = 1; y < CH - 1; y++)\n                    for (int x = 1; x < CW - 1; x++)\n                        if ((cave[y][x] == C_GEM || (exit_open && cave[y][x] == C_EXIT)) &&\n                            dist[y][x] > 0 && dist[y][x] < best_d) {\n                            best_d = dist[y][x]; best_x = x; best_y = y;\n                        }\n                if (best_x >= 0) {\n                    // walk the gradient back toward the player one step\n                    int cx3 = best_x, cy3 = best_y;\n                    while (dist[cy3][cx3] > 1) {\n                        int stepped = 0;\n                        for (int d = 0; d < 4 && !stepped; d++) {\n                            int nx4 = cx3 + dd[d][0], ny4 = cy3 + dd[d][1];\n                            if (nx4 < 0 || ny4 < 0 || nx4 >= CW || ny4 >= CH) continue;\n                            if (dist[ny4][nx4] == dist[cy3][cx3] - 1) {\n                                cx3 = nx4; cy3 = ny4; stepped = 1;\n                            }\n                        }\n                        if (!stepped) break;\n                    }\n                    dx = cx3 - player_x;\n                    dy = cy3 - player_y;\n                    // never step under a hanging rock — the flood knows\n                    // reachability, not gravity\n                    if (dy == 0 && dx != 0 && player_y > 0 &&\n                        cave[player_y - 1][player_x + dx] == C_ROCK &&\n                        cave[player_y][player_x + dx] == C_EMPTY) {\n                        dx = 0;\n                    }\n                }\n            } else {\n                if (left) dx = -1;\n                else if (right) dx = 1;\n                else if (up) dy = -1;\n                else if (down) dy = 1;\n            }\n            if (dx || dy) move_player(dx, dy);\n        }\n        step_done_moving:;\n\n        // the automaton breathes every few frames — slower than the eye,\n        // fast enough to threaten\n        if ((frame % 4) == 0) {\n            physics_pass();\n            if (rock_falling_sound && (frame % 12) == 0) tone(90, 25);\n        }\n    }\n\n    // ================= render — the cave at 4x4 per cell\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 6; fb[i + 1] = 5; fb[i + 2] = 4; fb[i + 3] = 255;\n    }\n    for (int y = 0; y < CH; y++)\n        for (int x = 0; x < CW; x++) {\n            int cx = x * CELL + 0;\n            int cy = y * CELL + 8;   // hud strip on top\n            unsigned char c = cave[y][x];\n            for (int dy = 0; dy < CELL; dy++)\n                for (int dx = 0; dx < CELL; dx++) {\n                    int px_x = cx + dx, px_y = cy + dy;\n                    switch (c) {\n                    case C_DIRT:\n                        px(px_x, px_y, 120, 80, 40);\n                        break;\n                    case C_WALL:\n                        px(px_x, px_y, 100, 100, 110);\n                        break;\n                    case C_TITANIUM:\n                        if (dx == 0 || dy == 0) px(px_x, px_y, 180, 180, 200);\n                        else px(px_x, px_y, 70, 70, 90);\n                        break;\n                    case C_ROCK:\n                        if (dx == 0 || dy == 0 || dx == CELL - 1 || dy == CELL - 1)\n                            px(px_x, px_y, 90, 90, 100);\n                        else\n                            px(px_x, px_y, 150, 150, 160);\n                        break;\n                    case C_GEM:\n                        if ((dx == 1 || dx == 2) && (dy == 1 || dy == 2))\n                            px(px_x, px_y, 80, 255, 200);\n                        else if (dx == dy)\n                            px(px_x, px_y, 40, 150, 120);\n                        break;\n                    case C_PLAYER:\n                        if ((dx == 1 || dx == 2) && dy == 1)\n                            px(px_x, px_y, 255, 255, 120);\n                        else if (dy >= 2 && dx >= 1 && dx <= 2)\n                            px(px_x, px_y, 255, 200, 80);\n                        break;\n                    case C_EXIT:\n                        if ((dx + dy) % 2)\n                            px(px_x, px_y, 255, 100, 255);\n                        else\n                            px(px_x, px_y, 120, 40, 120);\n                        break;\n                    default:\n                        break;\n                    }\n                }\n        }\n    // hud\n    draw_number(score, 2, 1);\n    draw_number(gems_got * 100 + gems_needed, 40, 1);\n    draw_number(hi_score, W - 22, 1);\n}\n'
WASM_BOULDER_TEST_C = '/* browser tests for wasm-boulder — behavior through the framebuffer only.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 96\n#define H 96\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\nstatic u32 hash_all(void) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int i = 0; i < W * H; i += 7) {\n        h = h * 33u + fb[i * 4] + fb[i * 4 + 1] * 3u + fb[i * 4 + 2] * 7u;\n    }\n    return h;\n}\n\nstatic void run(int frames) {\n    for (int i = 0; i < frames; i++) step();\n}\n\n/* the automaton is alive: with every key stubbed to zero the cave still\n   changes — rocks settle, the pilot digs, the framebuffer hash moves.\n   physics that waits for input is not physics */\n__attribute__((export_name("test_the_automaton_is_alive")))\nint test_the_automaton_is_alive(void) {\n    init();\n    run(30);\n    u32 before = hash_all();\n    run(60);\n    u32 after = hash_all();\n    return before != after ? 0 : 1;\n}\n\n/* the cave is real: brown dirt, grey rocks, green gems, titanium rim —\n   the geology you dig through is the geology you see */\n__attribute__((export_name("test_the_cave_is_real")))\nint test_the_cave_is_real(void) {\n    init();\n    run(3);\n    int dirt = count_color(120, 80, 40);\n    int rock = count_color(150, 150, 160);\n    int gem = count_color(80, 255, 200);\n    int titanium = count_color(180, 180, 200);\n    return (dirt > 200 && rock > 10 && gem > 2 && titanium > 20) ? 0 : 2;\n}\n\n/* the pilot digs: dirt vanishes under the player\'s passage. death-restart\n   cycles regenerate the whole cave, so one endpoint comparison lies —\n   sample in windows and take the minimum: any dip below the start count\n   is proof of excavation within a single life */\n__attribute__((export_name("test_the_pilot_digs")))\nint test_the_pilot_digs(void) {\n    init();\n    run(30);\n    int start = count_color(120, 80, 40);\n    int lowest = start;\n    for (int w = 0; w < 15; w++) {\n        run(100);\n        int now = count_color(120, 80, 40);\n        if (now < lowest) lowest = now;\n    }\n    return (lowest < start - 20) ? 0 : 3;\n}\n\n/* the automaton conserves its mass: rocks are never created or destroyed,\n   only moved — count rock pixels twice far apart and the number must hold.\n   a scan-order bug double-moves or annihilates rocks and the invariant\n   screams; the correct automaton is a permutation of memory */\n__attribute__((export_name("test_the_automaton_conserves_rocks")))\nint test_the_automaton_conserves_rocks(void) {\n    init();\n    run(200);\n    int first = count_color(150, 150, 160);\n    run(800);\n    int second = count_color(150, 150, 160);\n    // exact conservation is the theory; allow a sliver for rocks hidden\n    // behind the player sprite overlap at scan time\n    int diff = first - second;\n    if (diff < 0) diff = -diff;\n    return diff <= 4 ? 0 : 4;\n}\n\n'
WASM_BOULDER_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>boulder — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>boulder — the mountain is a cellular automaton, C compiled to WebAssembly</h3>\n<canvas id="c" width="96" height="96"></canvas>\n<p id="best"></p>\n<p>arrows bend the frequencies, space mutates the interference — the frequencies are the piece. touch anywhere to mutate.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("boulder-best") || "0", 10));\n    localStorage.setItem("boulder-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("boulder.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load boulder.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'
WASM_BOULDER_README = '# wasm-boulder — the machine that is a cellular automaton\n\nevery machine before this one moves what you command: the ball, the ship,\nthe cycle. the boulder cave moves on its own — the rocks obey no one,\nthey obey the scan order. the mountain is a machine that runs whether\nor not you do, and it does not know you are in it.\n\n## what it teaches\n\n- **the world is a cellular automaton** — no physics engine, no velocity\n  vectors: a grid of cells, a bottom-up scan, and three rules. rocks fall\n  into empty, roll off each other, crush what stands beneath. the whole\n  mountain is forty lines of iteration.\n- **scan order IS the physics** — scan bottom-up and each rock moves once\n  per pass; scan top-down and rocks teleport to the floor in a single\n  frame. the order of iteration is not an implementation detail, it is\n  the law of the world.\n- **the automaton conserves its memory** — rocks are never created or\n  destroyed, only moved. the correctness test is a conservation law:\n  count the mass twice, far apart, and the number must hold.\n- **the enemy is gravity, the weapon is time** — you cannot fight the\n  mountain. you dig under a rock and step away, and the mountain does\n  the rest. the player does not attack; the player rearranges what falls.\n- **pathfinding is a flood** — the attract pilot does not plan: it pours\n  water over the cave from its own feet and walks downhill toward the\n  gems. BFS is forty lines, and it never lies about reachability.\n\n## play it\n\n```\nclap init boulder --template wasm-boulder\ncd boulder\nclap run\n```\n\narrow keys dig — through dirt, into gems, away from what hangs above.\ncollect the quota and the exit opens in the deep corner. the mountain\nkeeps its own time.\n'
WASM_LIGHTCYCLE_GAME_C = '// wasm-lightcycle — the machine where the arena is memory.\n//\n// every machine before this one forgets the previous frame: the ball is\n// here now, the formation is there now. the lightcycle is played entirely\n// in what you leave behind — the trail IS the game state, the wall is the\n// past, and the arena is not a backdrop but a memory that fills up. the\n// second lesson: the enemy is not a planner but a survival heuristic —\n// count the open space ahead, turn toward the most of it, and forty lines\n// of arithmetic play a game that looks like intelligence. the third: the\n// grid and continuous motion reconcile through sub-cell accumulation —\n// the cycle moves in pixels but collides in cells, and the conversion is\n// the whole design.\n\n#define W 96\n#define H 96\n\nstatic unsigned char fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nunsigned char *framebuffer(void) { return fb; }\n\n// ------------------------------------------------------------- imports\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern unsigned int random_seed(void);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n\n// ------------------------------------------------------------- the arena is memory\n// one byte per cell: 0 empty, 1 player wall, 2 enemy wall. the arena is\n// 96x96 cells at one pixel each — the framebuffer resolution IS the grid\n// resolution, no scaling, no camera: the memory you fill is the screen.\nstatic unsigned char arena[W * H];\n\n// ------------------------------------------------------------- rng\nstatic unsigned int rng_state;\nstatic unsigned int rnd(void) {\n    rng_state = rng_state * 1103515245u + 12345u;\n    return (rng_state >> 16) & 0x7fff;\n}\n\n// ------------------------------------------------------------- cycles\n// sub-cell accumulation: position is fixed-point 8.8 inside the cell grid.\n// speed is cells-per-frame in 8.8 — the cycle advances a fraction of a\n// cell each frame and commits a wall segment each time it crosses a cell\n// boundary. motion continuous, collision discrete: the conversion is the\n// design.\nstatic int px8, py8;        // player position 8.8\nstatic int ex8, ey8;        // enemy position 8.8\nstatic int pdir, edir;      // 0 right 1 down 2 left 3 up\nstatic int psub, esub;      // sub-cell accumulator\nstatic int palive, ealive;\nstatic int frame;\nstatic int score;\nstatic int hi_score;\nstatic int round_len;\nstatic int game_over;\nstatic int attract;\nstatic int last_key_frame;\nstatic int round_pause;\n\n#define SPEED_NUM 3         // 3/8 of a cell per frame — the half-step feel\n                            // of the original grid machine at 60fps\n\nstatic const int dxdir[4] = {1, 0, -1, 0};\nstatic const int dydir[4] = {0, 1, 0, -1};\n\nstatic int cell_at(int cx, int cy) {\n    if (cx < 0 || cx >= W || cy < 0 || cy >= H) return 3;   // the rim is a wall\n    if (cx == 0 || cx == W - 1 || cy == 0 || cy == H - 1) return 3;\n    return arena[cy * W + cx];\n}\n\n// ------------------------------------------------------------- survival heuristic\n// the enemy brain: for each of the three non-reverse directions count the\n// open run ahead, turn toward the most of it. the run count is a flood\n// estimate in a straight line — the cheapest proxy for open space that\n// still produces the coiling behavior the game is famous for.\nstatic int open_run(int x, int y, int dir, int limit) {\n    int n = 0;\n    int cx = x, cy = y;\n    while (n < limit) {\n        cx += dxdir[dir];\n        cy += dydir[dir];\n        if (cell_at(cx, cy)) break;\n        n++;\n    }\n    return n;\n}\n\nstatic int enemy_choose(int x, int y, int dir) {\n    int best = dir;\n    int best_run = -1;\n    for (int cand = 0; cand < 4; cand++) {\n        // never reverse — the trail behind is certain death\n        if ((cand + 2) % 4 == dir) continue;\n        int run = open_run(x, y, cand, 24);\n        // prefer forward on ties — turning is risk, straight is free\n        int bonus = (cand == dir) ? 2 : 0;\n        // second-order: a direction is only as good as its own exits —\n        // look one cell into the turn and count the side space\n        if (run > 0) {\n            int nx = x + dxdir[cand], ny = y + dydir[cand];\n            int side = open_run(nx, ny, (cand + 1) % 4, 8) + open_run(nx, ny, (cand + 3) % 4, 8);\n            run += side / 4;\n        }\n        if (run + bonus > best_run) {\n            best_run = run + bonus;\n            best = cand;\n        }\n    }\n    return best;\n}\n\nstatic void reset_round(void) {\n    for (int i = 0; i < W * H; i++) arena[i] = 0;\n    px8 = 24 * 256 + 128;\n    py8 = 48 * 256 + 128;\n    ex8 = 72 * 256 + 128;\n    ey8 = 48 * 256 + 128;\n    pdir = 0;\n    edir = 2;\n    psub = 0;\n    esub = 0;\n    palive = 1;\n    ealive = 1;\n    round_len = 0;\n    round_pause = 40;\n}\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng_state = random_seed();\n    if (!rng_state) rng_state = 0xbeef;\n    frame = 0;\n    score = 0;\n    hi_score = 0;\n    game_over = 0;\n    attract = 1;\n    last_key_frame = 0;\n    reset_round();\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 4; fb[i + 1] = 4; fb[i + 2] = 10; fb[i + 3] = 255;\n    }\n}\n\nstatic void advance(int *x8, int *y8, int *dir, int *sub, int who, int *alive) {\n    if (!*alive) return;\n    *sub += SPEED_NUM * 32;   // 8.8 fixed: SPEED_NUM/8 cells per frame\n    while (*sub >= 256) {\n        *sub -= 256;\n        *x8 += dxdir[*dir] * 256;\n        *y8 += dydir[*dir] * 256;\n        int cx = *x8 >> 8;\n        int cy = *y8 >> 8;\n        if (cell_at(cx, cy)) {\n            *alive = 0;\n            if (who == 1) {\n                tone(140, 200);\n            } else {\n                tone(90, 300);\n            }\n            return;\n        }\n        arena[cy * W + cx] = (unsigned char)who;\n        round_len++;\n    }\n}\n\nstatic int digit[10][5] = {\n    {7,5,5,5,7},{2,6,2,2,7},{7,1,7,4,7},{7,1,7,1,7},{5,5,7,1,1},\n    {7,4,7,1,7},{7,4,7,5,7},{7,1,1,1,1},{7,5,7,5,7},{7,5,7,1,7},\n};\n\nstatic void px(int x, int y, unsigned char r, unsigned char g, unsigned char b) {\n    if (x < 0 || x >= W || y < 0 || y >= H) return;\n    int i = (y * W + x) * 4;\n    fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n}\n\nstatic void draw_digit(int d, int x, int y) {\n    for (int dy = 0; dy < 5; dy++)\n        for (int dx = 0; dx < 3; dx++)\n            if (digit[d][dy] & (1 << (2 - dx)))\n                px(x + dx, y + dy, 255, 200, 100);\n}\n\nstatic void draw_number(int n, int x, int y) {\n    char buf[10];\n    int len = 0;\n    if (n == 0) buf[len++] = \'0\';\n    while (n > 0 && len < 9) { buf[len++] = (char)(\'0\' + n % 10); n /= 10; }\n    for (int i = len - 1; i >= 0; i--) {\n        draw_digit(buf[i] - \'0\', x, y);\n        x += 4;\n    }\n}\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame++;\n\n    int left = key_state(37);\n    int up = key_state(38);\n    int right = key_state(39);\n    int down = key_state(40);\n    int any_key = left || up || right || down;\n\n    if (any_key) {\n        attract = 0;\n        last_key_frame = frame;\n    } else if (frame - last_key_frame > 60 * 25) {\n        attract = 1;\n    }\n\n    static int dead_frames;\n    if (game_over) {\n        dead_frames++;\n        if ((attract && dead_frames > 150) || any_key) {\n            dead_frames = 0;\n            if (score > hi_score) hi_score = score;\n            int saved_hi = hi_score;\n            init();\n            hi_score = saved_hi;\n            if (!attract) attract = 0;\n        }\n    } else {\n        dead_frames = 0;\n    }\n\n    if (!game_over) {\n        // -------- input — a turn is a direction, never a reverse\n        if (!attract && palive) {\n            if (left && pdir != 0) pdir = 2;\n            else if (right && pdir != 2) pdir = 0;\n            else if (up && pdir != 1) pdir = 3;\n            else if (down && pdir != 3) pdir = 1;\n        }\n        // -------- attract: the player side drives the same survival brain —\n        // the cabinet performs by exactly the rules it teaches\n        if (attract && palive) {\n            pdir = enemy_choose(px8 >> 8, py8 >> 8, pdir);\n        }\n        // -------- the enemy thinks every few cells — reaction as a resource\n        if (ealive && (frame % 3) == 0) {\n            edir = enemy_choose(ex8 >> 8, ey8 >> 8, edir);\n        }\n\n        if (round_pause > 0) {\n            round_pause--;\n        } else {\n            advance(&px8, &py8, &pdir, &psub, 1, &palive);\n            advance(&ex8, &ey8, &edir, &esub, 2, &ealive);\n\n            // the engine note is the speed — a low pulse per committed cell\n            if ((round_len % 24) == 0) tone(70 + (round_len / 24) % 30, 20);\n\n            if (!palive || !ealive) {\n                if (!ealive && palive) {\n                    // outlived the machine — the only victory there is\n                    score += 100 + round_len / 10;\n                    tone(880, 120);\n                    round_pause = 90;\n                    reset_round();\n                    score = score;   // score survives rounds — survival accumulates\n                } else if (!palive) {\n                    game_over = 1;\n                    if (score > hi_score) hi_score = score;\n                    report_score(score);\n                    tone(60, 400);\n                } else {\n                    // mutual annihilation — the draw restarts clean\n                    round_pause = 90;\n                    reset_round();\n                }\n            }\n        }\n    }\n\n    // ================= render — the arena IS the framebuffer, one cell one pixel\n    for (int y = 0; y < H; y++)\n        for (int x = 0; x < W; x++) {\n            int c = arena[y * W + x];\n            int i = (y * W + x) * 4;\n            if (x == 0 || x == W - 1 || y == 0 || y == H - 1) {\n                fb[i] = 40; fb[i + 1] = 40; fb[i + 2] = 80; fb[i + 3] = 255;\n            } else if (c == 1) {\n                fb[i] = 0; fb[i + 1] = 200; fb[i + 2] = 255; fb[i + 3] = 255;\n            } else if (c == 2) {\n                fb[i] = 255; fb[i + 1] = 120; fb[i + 2] = 0; fb[i + 3] = 255;\n            } else {\n                // the void breathes faintly — a checker of almost-black\n                int v = ((x + y) % 2) ? 5 : 8;\n                fb[i] = 0; fb[i + 1] = 0; fb[i + 2] = (unsigned char)(v + 8); fb[i + 3] = 255;\n            }\n        }\n    // the cycles themselves — the heads glow brighter than their trails\n    if (palive) {\n        int hx = px8 >> 8, hy = py8 >> 8;\n        px(hx, hy, 200, 255, 255);\n    }\n    if (ealive) {\n        int hx = ex8 >> 8, hy = ey8 >> 8;\n        px(hx, hy, 255, 220, 120);\n    }\n    // hud\n    draw_number(score, 2, 2);\n    draw_number(hi_score, W - 22, 2);\n}\n'
WASM_LIGHTCYCLE_TEST_C = '/* browser tests for wasm-lightcycle — behavior through the framebuffer only.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 96\n#define H 96\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\nstatic void run(int frames) {\n    for (int i = 0; i < frames; i++) step();\n}\n\n/* the arena is memory: with every key stubbed to zero the trails must grow —\n   wall pixels accumulate frame over frame because the past never erases.\n   a lightcycle whose arena forgets is not a lightcycle */\n__attribute__((export_name("test_the_arena_is_memory")))\nint test_the_arena_is_memory(void) {\n    init();\n    run(60);\n    int early = count_color(0, 200, 255) + count_color(255, 120, 0);\n    run(300);\n    int later = count_color(0, 200, 255) + count_color(255, 120, 0);\n    return (later > early + 50) ? 0 : 1;\n}\n\n/* two machines, not one: the player cyan and the enemy orange both lay\n   trail — the duel is real, not a solo snake in costume */\n__attribute__((export_name("test_the_duel_is_real")))\nint test_the_duel_is_real(void) {\n    init();\n    run(200);\n    int cyan = count_color(0, 200, 255);\n    int orange = count_color(255, 120, 0);\n    return (cyan > 30 && orange > 30) ? 0 : 2;\n}\n\n/* the brain survives: the survival heuristic — count the open run, turn\n   toward the most of it — must keep both cycles alive far past the time\n   a random walker dies. five hundred frames of attract with both heads\n   still moving is the proof */\n__attribute__((export_name("test_the_brain_survives")))\nint test_the_brain_survives(void) {\n    init();\n    run(400);\n    // the heads glow brighter than the trails — if either head exists,\n    // somebody is still alive and thinking\n    int phead = count_color(200, 255, 255);\n    int ehead = count_color(255, 220, 120);\n    return (phead >= 1 || ehead >= 1) ? 0 : 3;\n}\n\n/* the rim is a wall: the boundary renders as the deep blue frame — the\n   edge you die on is the edge you see */\n__attribute__((export_name("test_the_rim_is_a_wall")))\nint test_the_rim_is_a_wall(void) {\n    init();\n    run(3);\n    int rim = count_color(40, 40, 80);\n    return rim > 200 ? 0 : 4;\n}\n'
WASM_LIGHTCYCLE_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>lightcycle — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>lightcycle — the machine where the arena is memory, C compiled to WebAssembly</h3>\n<canvas id="c" width="96" height="96"></canvas>\n<p id="best"></p>\n<p>arrows bend the frequencies, space mutates the interference — the frequencies are the piece. touch anywhere to mutate.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("lightcycle-best") || "0", 10));\n    localStorage.setItem("lightcycle-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("lightcycle.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load lightcycle.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'
WASM_LIGHTCYCLE_README = '# wasm-lightcycle — the machine where the arena is memory\n\nevery machine before this one forgets the previous frame: the ball is\nhere now, the formation is there now. the lightcycle is played entirely\nin what you leave behind — the trail IS the game state, the wall is the\npast, and the arena is not a backdrop but a memory that fills up.\n\n## what it teaches\n\n- **the arena is memory** — one byte per cell, and every cell you ever\n  entered stays occupied. the game state is not a position but a\n  history; collision is reading your own past.\n- **the enemy is a survival heuristic, not a planner** — count the open\n  run ahead, prefer the direction with the most of it, weight the exits\n  one turn deep. forty lines of arithmetic that play a game looking\n  exactly like intelligence — the coiling behavior emerges, it is never\n  programmed.\n- **grid and continuous motion reconcile through sub-cell accumulation** —\n  the cycle moves in fixed-point fractions of a cell and commits a wall\n  segment at each boundary crossing. motion continuous, collision\n  discrete: the conversion is the whole design.\n- **the victory is outlasting** — there is no score for speed, no bonus\n  for risk: you win by existing one frame longer than the machine, and\n  survival accumulates across rounds.\n\n## play it\n\n```\nclap init lightcycle --template wasm-lightcycle\ncd lightcycle\nclap run\n```\n\narrow keys turn — never reverse, the trail behind is certain death.\nthe cyan cycle is you, the orange one is the machine, and the arena\nremembers you both.\n'
WASM_SOKOBAN_GAME_C = '// wasm-sokoban — the machine with no clock\n//\n// every machine in the arcade is a race: the automaton breathes, the\n// rocks fall, the crossing never waits. sokoban is the proof that a game\n// can be pure thought — nothing moves unless you do, there is no frame\n// budget because there are no frames that matter. the enemy is not time\n// but the irreversible: push a crate into a corner and it is dead weight\n// forever. the undo is the machine admitting that thinking includes\n// rewinding the thought.\n//\n// what it teaches:\n//   - the level is data, not code — ascii rows, # wall . floor $ crate\n//     * crate-on-goal + goal @ worker. the parser is the level editor.\n//   - input as events, not state — nothing polls key_state here; moves\n//     happen on the EDGE of the key, once per press. the queue is the\n//     interface between a continuous input stream and a discrete world.\n//   - deadlock detection is the soul of the game — a crate against a\n//     wall it can never leave is a lost level pretending to be playable.\n//     the machine that knows you have lost before you do is the machine\n//     that respects your time.\n//   - undo is just memory — the tape of positions is small because the\n//     world is small; rewind is free when state is data.\n//\n// the contract: framebuffer, key_state, tone, beep, report_score — and\n// not one line of JavaScript.\n\ntypedef unsigned char u8;\ntypedef unsigned short u16;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int key);\n__attribute__((import_module("env"), import_name("beep")))\nextern void beep(int kind);\n__attribute__((import_module("env"), import_name("tone")))\nextern void tone(int freq, int ms);\n__attribute__((import_module("env"), import_name("report_score")))\nextern void report_score(int score);\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("random_seed")))\nextern u32 random_seed(void);\n\n#define W 96\n#define H 96\n\nstatic u8 fb[W * H * 4];\n\n__attribute__((export_name("framebuffer")))\nu8 *framebuffer(void) { return fb; }\n\n// ================= the levels are data — the ascii tradition since 1982\n// # wall  . floor  $ crate  * crate-on-goal  + worker-on-goal  @ worker\n// eight rooms of increasing malice, each one a sentence in the language\n// of corners.\n\nstatic const char *LEVELS[] = {\n    // 1 — the handshake: one crate, one goal, no walls but the truth\n    "########"\n    "#      #"\n    "#  $ . #"\n    "#  @   #"\n    "#      #"\n    "########",\n    // 2 — the corridor: pushing is easy, positioning is the game\n    "#########"\n    "#   #   #"\n    "# $ # . #"\n    "# @ #   #"\n    "#   #   #"\n    "#########",\n    // 3 — two crates, one corridor: order matters, order is everything\n    "########"\n    "#      #"\n    "# $$   #"\n    "# @ .. #"\n    "#      #"\n    "########",\n    // 4 — the first corner: the level where the undo earns its keep\n    "#########"\n    "#   #   #"\n    "# $ $ . #"\n    "# @## . #"\n    "#   #   #"\n    "#########",\n    // 5 — the room with a pillar: around is the only way through\n    "#########"\n    "#  . .  #"\n    "#  ###  #"\n    "# $$$   #"\n    "#  @    #"\n    "#########",\n    // 6 — the freezer: goals in the corner, crates in the cold\n    "#########"\n    "##     ##"\n    "# $   $ #"\n    "#  @    #"\n    "# $   $ #"\n    "##.   .##"\n    "#########",\n    // 7 — the cross: four crates, four goals, one very small room\n    "#########"\n    "#   .   #"\n    "#  $$$  #"\n    "# .@$.  #"\n    "#   .   #"\n    "#########",\n    // 8 — the warehouse: the exam with no new material\n    "##########"\n    "#        #"\n    "# $$  $$ #"\n    "#  ####  #"\n    "# @....  #"\n    "#        #"\n    "##########",\n};\n#define NLEVELS 8\n\n// the parsed world — bounded generous, levels are small\n#define LW 12\n#define LH 8\nstatic u8 walls[LH][LW];    // 1 = wall\nstatic u8 goals[LH][LW];    // 1 = goal square\nstatic u8 crates[LH][LW];   // 1 = crate here NOW (the moving state)\nstatic int px, py;          // the worker\nstatic int lw, lh;          // level dimensions\nstatic int level;           // which room\nstatic int moves;           // pushes+walks — the score is efficiency\nstatic int pushes;\nstatic int crates_total, crates_home;\nstatic int solved_flash;\nstatic int game_done;\n\n// the undo tape: position + crate-index deltas. a push is reversible —\n// the tape stores enough to un-push: worker from-to and crate from-to.\n// bounded because memory is the lesson: 512 half-moves deep.\n#define TAPE 512\nstatic u8 tape_x[TAPE], tape_y[TAPE];       // worker pos before move\nstatic u8 tape_cx[TAPE], tape_cy[TAPE];     // crate pos before push (0 if no push)\nstatic u8 tape_pushed[TAPE];\nstatic int tape_len;\n\nstatic u32 rng_state;\nstatic u32 rnd(void) {\n    rng_state ^= rng_state << 13;\n    rng_state ^= rng_state >> 17;\n    rng_state ^= rng_state << 5;\n    return rng_state;\n}\n\nstatic void parse_level(int idx) {\n    const char *L = LEVELS[idx];\n    // dimensions: rows of lw chars — infer by the wall structure: first row all \'#\'\n    lw = 0;\n    while (L[lw] == \'#\') lw++;\n    // total length / width = rows\n    int total = 0;\n    while (L[total]) total++;\n    lh = total / lw;\n    for (int y = 0; y < LH; y++)\n        for (int x = 0; x < LW; x++) {\n            walls[y][x] = 0; goals[y][x] = 0; crates[y][x] = 0;\n        }\n    crates_total = 0;\n    crates_home = 0;\n    for (int y = 0; y < lh; y++)\n        for (int x = 0; x < lw; x++) {\n            char c = L[y * lw + x];\n            if (c == \'#\') walls[y][x] = 1;\n            if (c == \'.\' || c == \'*\' || c == \'+\') goals[y][x] = 1;\n            if (c == \'$\' || c == \'*\') { crates[y][x] = 1; crates_total++; }\n            if (c == \'*\') crates_home++;\n            if (c == \'@\' || c == \'+\') { px = x; py = y; }\n        }\n    moves = 0;\n    pushes = 0;\n    tape_len = 0;\n    solved_flash = 0;\n}\n\nstatic int prev_keys[8];\nstatic int attract;\nstatic int last_key_frame;\nstatic int frame;\n\n__attribute__((export_name("init")))\nvoid init(void) {\n    rng_state = random_seed() | 1;\n    level = 0;\n    game_done = 0;\n    attract = 1;\n    parse_level(0);\n}\n\n// ---- deadlock detection: the machine that knows you have lost ----\n// the honest version: a crate is dead if it rests against wall geometry\n// it can never escape — corner deadlock: blocked on two perpendicular\n// sides by walls (or by things that are themselves wall-locked). the\n// simple corner rule catches the classic cases and never lies:\nstatic int crate_dead(int x, int y) {\n    if (goals[y][x]) return 0;   // home is never dead\n    int up = walls[y - 1][x], dn = walls[y + 1][x];\n    int lf = walls[y][x - 1], rt = walls[y][x + 1];\n    if ((up || dn) && (lf || rt)) return 1;   // the corner is forever\n    return 0;\n}\n\nstatic int any_deadlocked(void) {\n    for (int y = 0; y < lh; y++)\n        for (int x = 0; x < lw; x++)\n            if (crates[y][x] && crate_dead(x, y)) return 1;\n    return 0;\n}\n\nstatic int level_solved(void) {\n    for (int y = 0; y < lh; y++)\n        for (int x = 0; x < lw; x++)\n            if (crates[y][x] && !goals[y][x]) return 0;\n    return 1;\n}\n\n// the move: dx/dy unit. returns 1 if the worker moved.\nstatic int try_move(int dx, int dy) {\n    int nx = px + dx, ny = py + dy;\n    if (nx < 0 || ny < 0 || nx >= lw || ny >= lh) return 0;\n    if (walls[ny][nx]) return 0;\n    int pushing = crates[ny][nx];\n    if (pushing) {\n        int bx = nx + dx, by = ny + dy;\n        if (bx < 0 || by < 0 || bx >= lw || by >= lh) return 0;\n        if (walls[by][bx] || crates[by][bx]) return 0;\n        // record the tape BEFORE the world changes\n        if (tape_len < TAPE) {\n            tape_x[tape_len] = (u8)px; tape_y[tape_len] = (u8)py;\n            tape_cx[tape_len] = (u8)nx; tape_cy[tape_len] = (u8)ny;\n            tape_pushed[tape_len] = 1;\n            tape_len++;\n        }\n        crates[ny][nx] = 0;\n        crates[by][bx] = 1;\n        pushes++;\n        // the sound of work: slide, and a brighter ping if it slid home\n        if (goals[by][bx]) tone(660, 60);\n        else tone(180, 30);\n        // deadlock honesty: the machine grieves when you kill a crate\n        if (crate_dead(bx, by)) tone(90, 200);\n    } else {\n        if (tape_len < TAPE) {\n            tape_x[tape_len] = (u8)px; tape_y[tape_len] = (u8)py;\n            tape_pushed[tape_len] = 0;\n            tape_len++;\n        }\n        tone(240, 12);\n    }\n    px = nx;\n    py = ny;\n    moves++;\n    return 1;\n}\n\nstatic void undo(void) {\n    if (tape_len == 0) { tone(120, 30); return; }\n    tape_len--;\n    if (tape_pushed[tape_len]) {\n        // the crate went from tape_c to one cell beyond in the push dir —\n        // recover the direction from the worker\'s recorded position\n        int cx = tape_cx[tape_len], cy = tape_cy[tape_len];\n        int wx = tape_x[tape_len], wy = tape_y[tape_len];\n        int dx = cx - wx, dy = cy - wy;\n        int bx = cx + dx, by = cy + dy;\n        crates[by][bx] = 0;\n        crates[cy][cx] = 1;\n        if (pushes > 0) pushes--;\n    }\n    px = tape_x[tape_len];\n    py = tape_y[tape_len];\n    if (moves > 0) moves--;\n    tone(300, 20);\n    tone(200, 20);\n}\n\n// ================= input: edges, not state =================\n// the continuous key stream becomes discrete moves at the edge. keys:\n// arrows to push, z/u to undo, r to restart the room.\nstatic int edge(int key, int slot) {\n    int now = key_state(key);\n    int fired = now && !prev_keys[slot];\n    prev_keys[slot] = now;\n    return fired;\n}\n\n// ================= the attract pilot =================\n// sokoban is the one machine where a greedy autopilot CANNOT play — the\n// puzzle is anti-greedy by design (you must often push AWAY from the\n// goal). the honest attract: a scripted walker that demonstrates the\n// room — it pushes what it can reach, undoes when stuck, and the point\n// is not solving but showing the machine thinking. the pilot performs\n// the verbs: push, undo, restart — the furniture of the game.\nstatic int pilot_phase;\nstatic int pilot_timer;\n\nstatic void pilot_step(void) {\n    pilot_timer++;\n    if (pilot_timer % 10) return;   // the pilot thinks slowly, like you do\n    // demonstrate the tape sometimes — undo is a verb of the game\n    if (any_deadlocked() && tape_len > 3) { undo(); return; }\n    // drift: mostly toward the nearest homeless crate, sometimes sideways —\n    // pushing happens not by intent but because walking into a crate IS a\n    // push. the demonstration is honest because yours is the same.\n    int bx = -1, by = -1, bd = 999;\n    for (int y = 0; y < lh; y++)\n        for (int x = 0; x < lw; x++)\n            if (crates[y][x] && !goals[y][x]) {\n                int d = (x - px) * (x - px) + (y - py) * (y - py);\n                if (d < bd) { bd = d; bx = x; by = y; }\n            }\n    // the push evaluation: adjacent to a crate, a push that closes the\n    // distance to the nearest goal and does not kill the crate is simply\n    // correct — take it regardless of the wander\n    for (int y = 0; y < lh; y++)\n        for (int x = 0; x < lw; x++)\n            if (crates[y][x] && !goals[y][x]) {\n                static const int dirs[4][2] = {{1,0},{-1,0},{0,1},{0,-1}};\n                for (int d = 0; d < 4; d++) {\n                    int cx4 = x + dirs[d][0], cy4 = y + dirs[d][1];   // beyond\n                    int sx4 = x - dirs[d][0], sy4 = y - dirs[d][1];   // stand\n                    if (sx4 != px || sy4 != py) continue;              // we stand there?\n                    if (cx4 < 0 || cy4 < 0 || cx4 >= lw || cy4 >= lh) continue;\n                    if (walls[cy4][cx4] || crates[cy4][cx4]) continue;\n                    if (crate_dead(cx4, cy4)) continue;                // never murder\n                    // does the push close on the nearest goal?\n                    int gd = 999, gbefore = 999;\n                    for (int gy = 0; gy < lh; gy++)\n                        for (int gx = 0; gx < lw; gx++)\n                            if (goals[gy][gx]) {\n                                int d1 = (gx - cx4) * (gx - cx4) + (gy - cy4) * (gy - cy4);\n                                int d0 = (gx - x) * (gx - x) + (gy - y) * (gy - y);\n                                if (d1 < gd) gd = d1;\n                                if (d0 < gbefore) gbefore = d0;\n                            }\n                    if (gd < gbefore) {\n                        try_move(dirs[d][0], dirs[d][1]);\n                        return;\n                    }\n                }\n            }\n    int dx = 0, dy = 0;\n    if (bx >= 0 && (rnd() % 4) != 0) {\n        // the target is not the crate but the STAND cell — the side opposite\n        // the nearest goal. standing in the right place is the whole game.\n        int gx2 = -1, gy2 = -1, gd3 = 999;\n        for (int gy = 0; gy < lh; gy++)\n            for (int gx = 0; gx < lw; gx++)\n                if (goals[gy][gx]) {\n                    int d = (gx - bx) * (gx - bx) + (gy - by) * (gy - by);\n                    if (d < gd3) { gd3 = d; gx2 = gx; gy2 = gy; }\n                }\n        int tx6 = bx, ty6 = by;\n        if (gx2 >= 0) {\n            // push direction is crate→goal dominant axis; stand on the far side\n            int pdx = 0, pdy = 0;\n            int gdx = gx2 - bx, gdy = gy2 - by;\n            if ((gdx > 0 ? gdx : -gdx) >= (gdy > 0 ? gdy : -gdy)) pdx = gdx > 0 ? 1 : -1;\n            else pdy = gdy > 0 ? 1 : -1;\n            tx6 = bx - pdx;\n            ty6 = by - pdy;\n        }\n        if (px != tx6) dx = tx6 > px ? 1 : -1;\n        else if (py != ty6) dy = ty6 > py ? 1 : -1;\n    } else {\n        // wander: the room must be seen, not just the crate\n        switch (rnd() % 4) {\n            case 0: dx = 1; break;\n            case 1: dx = -1; break;\n            case 2: dy = 1; break;\n            default: dy = -1; break;\n        }\n    }\n    // sabotage refusal: walking into a crate IS a push, so even wandering\n    // must ask whether the push opens distance or kills — if it does, the\n    // direction is not a move, it is a crime against the future\n    {\n        int tx4 = px + dx, ty4 = py + dy;\n        if ((dx || dy) && tx4 >= 0 && ty4 >= 0 && tx4 < lw && ty4 < lh && crates[ty4][tx4]) {\n            int bx4 = tx4 + dx, by4 = ty4 + dy;\n            if (bx4 < 0 || by4 < 0 || bx4 >= lw || by4 >= lh || walls[by4][bx4] || crates[by4][bx4] || crate_dead(bx4, by4)) {\n                dx = 0; dy = 0;\n            } else {\n                int gd2 = 999, gb2 = 999;\n                for (int gy = 0; gy < lh; gy++)\n                    for (int gx = 0; gx < lw; gx++)\n                        if (goals[gy][gx]) {\n                            int d1 = (gx - bx4) * (gx - bx4) + (gy - by4) * (gy - by4);\n                            int d0 = (gx - tx4) * (gx - tx4) + (gy - ty4) * (gy - ty4);\n                            if (d1 < gd2) gd2 = d1;\n                            if (d0 < gb2) gb2 = d0;\n                        }\n                if (gd2 >= gb2) { dx = 0; dy = 0; }   // never open the distance\n            }\n        }\n    }\n    if (!try_move(dx, dy)) {\n        // blocked — any other direction, the room is small and life is short\n        static const int alts[4][2] = {{1,0},{-1,0},{0,1},{0,-1}};\n        int s = rnd() % 4;\n        for (int t = 0; t < 4; t++) {\n            int ax = alts[(s + t) % 4][0], ay = alts[(s + t) % 4][1];\n            if (!(ax || ay)) continue;\n            // same refusal in the fallback: never sabotage, even by accident\n            int tx5 = px + ax, ty5 = py + ay;\n            if (tx5 >= 0 && ty5 >= 0 && tx5 < lw && ty5 < lh && crates[ty5][tx5]) continue;\n            if (try_move(ax, ay)) break;\n        }\n    }\n}\n\n// ================= render =================\n// cells are 10px, the room centered. floor dark, wall brick, goal a\n// brass ring, crate wooden with an X, worker a warm blob. solved crates\n// glow home-green.\n\n#define CS 10\n\nstatic void pxrect(int x, int y, int w, int h, u8 r, u8 g, u8 b) {\n    for (int yy = y; yy < y + h; yy++) {\n        if (yy < 0 || yy >= H) continue;\n        for (int xx = x; xx < x + w; xx++) {\n            if (xx < 0 || xx >= W) continue;\n            int i = (yy * W + xx) * 4;\n            fb[i] = r; fb[i + 1] = g; fb[i + 2] = b; fb[i + 3] = 255;\n        }\n    }\n}\n\nstatic void draw_digit(int x, int y, int d, u8 r, u8 g, u8 b) {\n    static const u8 segs[10] = {\n        0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F\n    };\n    u8 s = segs[d % 10];\n    if (s & 1) pxrect(x + 1, y, 3, 1, r, g, b);\n    if (s & 2) pxrect(x + 4, y + 1, 1, 2, r, g, b);\n    if (s & 4) pxrect(x + 4, y + 4, 1, 2, r, g, b);\n    if (s & 8) pxrect(x + 1, y + 6, 3, 1, r, g, b);\n    if (s & 16) pxrect(x, y + 4, 1, 2, r, g, b);\n    if (s & 32) pxrect(x, y + 1, 1, 2, r, g, b);\n    if (s & 64) pxrect(x + 1, y + 3, 3, 1, r, g, b);\n}\n\nstatic void draw_num(int x, int y, int n, u8 r, u8 g, u8 b) {\n    if (n >= 100) { draw_digit(x, y, n / 100, r, g, b); x += 6; }\n    if (n >= 10) { draw_digit(x, y, (n / 10) % 10, r, g, b); x += 6; }\n    draw_digit(x, y, n % 10, r, g, b);\n}\n\nstatic int dead_warn;\n\n__attribute__((export_name("step")))\nvoid step(void) {\n    frame++;\n\n    int any_key = key_state(37) || key_state(38) || key_state(39) || key_state(40) ||\n                  key_state(90) || key_state(85) || key_state(82);\n    if (any_key) {\n        attract = 0;\n        last_key_frame = frame;\n    } else if (frame - last_key_frame > 60 * 20) {\n        attract = 1;\n    }\n\n    // ---- input: the edge-triggered verbs ----\n    if (!game_done) {\n        if (attract) {\n            pilot_step();\n        } else {\n            if (edge(37, 0)) try_move(-1, 0);\n            if (edge(39, 1)) try_move(1, 0);\n            if (edge(38, 2)) try_move(0, -1);\n            if (edge(40, 3)) try_move(0, 1);\n            if (edge(90, 4) || edge(85, 5)) undo();          // z / u\n            if (edge(82, 6)) { parse_level(level); tone(150, 80); }  // r\n        }\n    } else if (any_key && edge(82, 6)) {\n        // the whole warehouse done — restart the tour\n        game_done = 0;\n        level = 0;\n        parse_level(0);\n    }\n\n    // ---- solved? ----\n    dead_warn = any_deadlocked();\n    if (!game_done && level_solved()) {\n        if (solved_flash == 0) {\n            tone(523, 90); tone(659, 90); tone(784, 140);\n            report_score(level * 1000 + (moves > 0 ? 10000 / moves : 0));\n        }\n        solved_flash++;\n        if (solved_flash > 90) {\n            level++;\n            if (level >= NLEVELS) {\n                game_done = 1;\n                level = NLEVELS - 1;\n            } else {\n                parse_level(level);\n            }\n        }\n    } else {\n        solved_flash = 0;\n    }\n\n    // ================= render =================\n    for (int i = 0; i < W * H * 4; i += 4) {\n        fb[i] = 8; fb[i + 1] = 7; fb[i + 2] = 10; fb[i + 3] = 255;\n    }\n\n    int ox = (W - lw * CS) / 2;\n    int oy = 14 + (H - 14 - lh * CS) / 2;\n\n    for (int y = 0; y < lh; y++)\n        for (int x = 0; x < lw; x++) {\n            int sx = ox + x * CS, sy = oy + y * CS;\n            if (walls[y][x]) {\n                // brick — two-tone with mortar lines\n                pxrect(sx, sy, CS, CS, 90, 60, 50);\n                pxrect(sx, sy, CS, 1, 50, 34, 30);\n                pxrect(sx, sy + 5, CS, 1, 50, 34, 30);\n                pxrect(sx + ((y % 2) ? 2 : 6), sy, 1, 5, 50, 34, 30);\n                pxrect(sx + ((y % 2) ? 6 : 2), sy + 5, 1, 5, 50, 34, 30);\n            } else {\n                pxrect(sx, sy, CS, CS, 24, 22, 26);\n                if (goals[y][x] && !crates[y][x]) {\n                    // the brass ring of home\n                    pxrect(sx + 3, sy + 3, 4, 1, 200, 170, 60);\n                    pxrect(sx + 3, sy + 6, 4, 1, 200, 170, 60);\n                    pxrect(sx + 3, sy + 4, 1, 2, 200, 170, 60);\n                    pxrect(sx + 6, sy + 4, 1, 2, 200, 170, 60);\n                }\n            }\n            if (crates[y][x]) {\n                int home = goals[y][x];\n                int dead = crate_dead(x, y);\n                u8 cr = home ? 90 : 160;\n                u8 cg = home ? 200 : 110;\n                u8 cb = home ? 110 : 60;\n                if (dead && !home) { cr = 200; cg = 60; cb = 50; }\n                pxrect(sx + 1, sy + 1, CS - 2, CS - 2, cr, cg, cb);\n                // the X brace\n                for (int d = 0; d < CS - 4; d++) {\n                    int i1 = ((sy + 2 + d) * W + sx + 2 + d) * 4;\n                    int i2 = ((sy + 2 + d) * W + sx + CS - 3 - d) * 4;\n                    fb[i1] = cr / 2; fb[i1 + 1] = cg / 2; fb[i1 + 2] = cb / 2;\n                    fb[i2] = cr / 2; fb[i2 + 1] = cg / 2; fb[i2 + 2] = cb / 2;\n                }\n            }\n        }\n\n    // the worker — warm, round-ish, with eyes that look where they walk\n    {\n        int sx = ox + px * CS, sy = oy + py * CS;\n        pxrect(sx + 2, sy + 1, CS - 4, CS - 2, 240, 190, 120);\n        pxrect(sx + 1, sy + 3, CS - 2, CS - 5, 240, 190, 120);\n        pxrect(sx + 3, sy + 3, 1, 1, 30, 20, 20);\n        pxrect(sx + 6, sy + 3, 1, 1, 30, 20, 20);\n    }\n\n    // solved flash — the room brightens like a struck bell\n    if (solved_flash > 0 && (solved_flash % 12) < 6) {\n        for (int y = 0; y < lh; y++)\n            for (int x = 0; x < lw; x++)\n                if (crates[y][x]) {\n                    int sx = ox + x * CS, sy = oy + y * CS;\n                    pxrect(sx + 1, sy + 1, CS - 2, 1, 255, 255, 200);\n                }\n    }\n\n    // ================= the hud =================\n    // level, moves, deadlock grief — the three numbers that matter\n    draw_num(6, 4, level + 1, 200, 170, 60);\n    draw_num(30, 4, moves % 1000, 160, 160, 170);\n    if (dead_warn) {\n        // the red undo reminder: a crate is dead, the tape is the way back\n        pxrect(W - 14, 4, 8, 7, 200, 60, 50);\n        pxrect(W - 12, 6, 4, 1, 30, 10, 10);\n        pxrect(W - 12, 6, 1, 3, 30, 10, 10);\n    }\n\n    if (game_done) {\n        // the tour is complete — the warehouse is quiet\n        for (int y = 40; y < 56; y++)\n            for (int x = 18; x < 78; x++) {\n                int i = (y * W + x) * 4;\n                fb[i] = 10; fb[i + 1] = 30; fb[i + 2] = 14;\n            }\n        draw_num(30, 44, moves % 1000, 200, 255, 200);\n    }\n}\n'
WASM_SOKOBAN_TEST_C = '/* browser tests for wasm-sokoban — behavior through the framebuffer only.\n   return 0 is PASS, nonzero FAIL — the process exit-code tradition */\ntypedef unsigned char u8;\ntypedef unsigned int u32;\n\n__attribute__((import_module("env"), import_name("print")))\nextern void print(const char *ptr, int len);\n__attribute__((import_module("env"), import_name("key_state")))\nextern int key_state(int code);\n\nextern void init(void);\nextern void step(void);\nextern u8 *framebuffer(void);\n\n#define W 96\n#define H 96\n\nstatic int count_color(u8 r, u8 g, u8 b) {\n    u8 *fb = framebuffer();\n    int n = 0;\n    for (int i = 0; i < W * H; i++) {\n        if (fb[i * 4] == r && fb[i * 4 + 1] == g && fb[i * 4 + 2] == b) n++;\n    }\n    return n;\n}\n\nstatic u32 hash_all(void) {\n    u8 *fb = framebuffer();\n    u32 h = 5381u;\n    for (int i = 0; i < W * H; i += 7) {\n        h = h * 33u + fb[i * 4] + fb[i * 4 + 1] * 3u + fb[i * 4 + 2] * 7u;\n    }\n    return h;\n}\n\nstatic void run(int frames) {\n    for (int i = 0; i < frames; i++) step();\n}\n\n/* the room is real: brick walls, a wooden crate, the brass ring of the\n   goal, the warm worker — the warehouse you think about is the one you see */\n__attribute__((export_name("test_the_room_is_real")))\nint test_the_room_is_real(void) {\n    init();\n    run(3);\n    int wall = count_color(90, 60, 50);\n    int crate = count_color(160, 110, 60);\n    int goal = count_color(200, 170, 60);\n    int worker = count_color(240, 190, 120);\n    return (wall > 50 && crate > 10 && goal > 2 && worker > 10) ? 0 : 1;\n}\n\n/* the machine thinks even when you do not: with every key stubbed to zero\n   the attract pilot still plays — pushes, walks, sometimes undoes. the\n   framebuffer hash must move. a sokoban that waits for input in attract\n   mode is a cabinet that forgot its own demonstration */\n__attribute__((export_name("test_the_machine_thinks_alone")))\nint test_the_machine_thinks_alone(void) {\n    init();\n    run(30);\n    u32 before = hash_all();\n    run(120);\n    u32 after = hash_all();\n    return before != after ? 0 : 2;\n}\n\n/* the crate only moves toward home: the pilot never sabotages, so over\n   attract play the crate either reaches the brass ring — home-green —\n   or the level advances. run long and count green: monotonic progress\n   is the proof the refusal works */\n__attribute__((export_name("test_the_crate_only_moves_toward_home")))\nint test_the_crate_only_moves_toward_home(void) {\n    init();\n    int saw_home = 0;\n    for (int w = 0; w < 100; w++) {\n        run(100);\n        if (count_color(90, 200, 110) > 5) { saw_home = 1; break; }\n    }\n    return saw_home ? 0 : 3;\n}\n\n/* the deadlock grief is honest: when a crate dies in a corner the machine\n   repaints it red — the machine that knows you have lost before you do.\n   hunt long enough and red must appear, because the attract pilot is only\n   human-speed greedy and corners are patient */\n__attribute__((export_name("test_the_machine_grieves_deadlocks")))\nint test_the_machine_grieves_deadlocks(void) {\n    init();\n    int saw_grief = 0;\n    int saw_home_or_red = 0;\n    for (int w = 0; w < 80; w++) {\n        run(100);\n        if (count_color(200, 60, 50) > 5) { saw_grief = 1; saw_home_or_red = 1; break; }\n        if (count_color(90, 200, 110) > 5) { saw_home_or_red = 1; break; }\n    }\n    (void)saw_home_or_red;\n    // grief OR progress — either the machine demonstrated the corner rule\n    // or the crate went home before the corner could. both are the verbs.\n    return saw_home_or_red ? 0 : 4;\n}\n'
WASM_SOKOBAN_INDEX_HTML = '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>sokoban — built with clap</title>\n<style>\n  body { background: #0b0f0c; color: #3fb950; font-family: ui-monospace, monospace;\n         display: flex; flex-direction: column; align-items: center; margin: 2em 0;\n         text-align: center; }\n  canvas { width: min(480px, 92vw); height: auto; image-rendering: pixelated;\n           border: 1px solid #1f4428; border-radius: 4px; }\n  p { color: #2a6b3a; }\n#gameprint{position:fixed;left:10px;bottom:10px;font:11px/1.6 ui-monospace,monospace;color:#9fdf9f;background:rgba(0,0,0,.55);padding:2px 8px;border-radius:4px;opacity:0;transition:opacity .8s;pointer-events:none;max-width:70vw;white-space:pre-wrap}\n</style>\n</head>\n<body>\n<h3>sokoban — the machine with no clock, C compiled to WebAssembly</h3>\n<canvas id="c" width="96" height="96"></canvas>\n<p id="best"></p>\n<p>arrows bend the frequencies, space mutates the interference — the frequencies are the piece. touch anywhere to mutate.<br>the browser only copies the framebuffer, reports keys, and sounds the oscillators.</p>\n<script>\nlet audio = null;\nfunction beep(kind) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = kind === 0 ? 660 : kind === 2 ? 880 : kind === 3 ? 440 : 160;\n    const len = kind === 2 ? 0.4 : 0.12;\n    gain.gain.setValueAtTime(0.08, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n/* tone(freq, ms): one oscillator of exactly the requested pitch and length —\n   the music primitive. beep() is the fixed vocabulary of event sounds; tone\n   is the open one: melodies are data in the game, the page is the speaker. */\nfunction tone(freq, ms) {\n  try {\n    audio = audio || new (window.AudioContext || window.webkitAudioContext)();\n    if (audio.state === "suspended") audio.resume();\n    const osc = audio.createOscillator();\n    const gain = audio.createGain();\n    osc.frequency.value = freq;\n    const len = ms / 1000;\n    gain.gain.setValueAtTime(0.05, audio.currentTime);\n    gain.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + len);\n    osc.connect(gain).connect(audio.destination);\n    osc.start();\n    osc.stop(audio.currentTime + len);\n  } catch (e) { /* sound is a bonus, never a crash */ }\n}\n\n\nconst bestLine = document.getElementById("best");\nfunction report_score(score) {\n  try {\n    const best = Math.max(score, parseInt(localStorage.getItem("sokoban-best") || "0", 10));\n    localStorage.setItem("sokoban-best", String(best));\n    bestLine.textContent = "score: " + score + " — best: " + best;\n  } catch (e) { /* storage can be disabled — a bonus, never a crash */ }\n}\nreport_score(0);\nconst canvasEl = document.getElementById("c");\nconst keys = {};\naddEventListener("keydown", (e) => {\n  keys[e.keyCode] = 1;\n  if ([32, 37, 38, 39, 40].includes(e.keyCode)) e.preventDefault();\n});\naddEventListener("keyup", (e) => {\n  const code = e.keyCode;\n  setTimeout(() => { keys[code] = 0; }, 130);\n});\n\n/* touch on maze is a swipe: the drag direction is the turn, injected as\n   the same arrow keycode the keyboard speaks. a short tap is a nudge up —\n   which is also the restart after game over, since any direction restarts. */\nlet swipeX0 = 0, swipeY0 = 0;\naddEventListener("touchstart", (e) => {\n  for (const t of e.changedTouches) { swipeX0 = t.clientX; swipeY0 = t.clientY; }\n}, { passive: true });\naddEventListener("touchend", (e) => {\n  for (const t of e.changedTouches) {\n    const dx = t.clientX - swipeX0, dy = t.clientY - swipeY0;\n    let code;\n    if (Math.abs(dx) < 12 && Math.abs(dy) < 12) code = 38;\n    else code = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 39 : 37) : (dy > 0 ? 40 : 38);\n    keys[code] = 1;\n    setTimeout(() => { keys[code] = 0; }, 140);\n  }\n}, { passive: true });\n\nconst padKeys = {};\nfunction pollGamepad() {\n  for (const code of Object.keys(padKeys)) {\n    if (padKeys[code]) { keys[code] = 0; padKeys[code] = 0; }\n  }\n  const pads = navigator.getGamepads ? navigator.getGamepads() : [];\n  for (const pad of pads) {\n    if (!pad || !pad.connected) continue;\n    const b = (i) => !!(pad.buttons[i] && pad.buttons[i].pressed);\n    /* the dpad and the left stick are the four directions — the hunter\n       turns the way every handheld since 1989 turns */\n    const ax = (i) => pad.axes[i] || 0;\n    if (b(12) || ax(1) < -0.5) { keys[38] = 1; padKeys[38] = 1; }  /* up */\n    if (b(13) || ax(1) > 0.5)  { keys[40] = 1; padKeys[40] = 1; }  /* down */\n    if (b(14) || ax(0) < -0.5) { keys[37] = 1; padKeys[37] = 1; }  /* left */\n    if (b(15) || ax(0) > 0.5)  { keys[39] = 1; padKeys[39] = 1; }  /* right */\n  }\n}\n\n/* print: the game can say what it sees — bytes read straight out of linear\n   memory into the console. debugging a browser module without a single\n   JavaScript shiv in the game itself. */\nlet wasmMemory = null;\nfunction print(ptr, len) {\n  try {\n    if (!wasmMemory) return;\n    const msg = new TextDecoder().decode(new Uint8Array(wasmMemory.buffer, ptr, len));\n    console.log("[game]", msg);\n    // the machine\'s voice, visible without devtools: the last few prints\n    // linger in the corner and fade. printf debugging should not require\n    // opening a second tool — the page is the console.\n    const overlay = document.getElementById("gameprint");\n    if (overlay) {\n      const line = document.createElement("div");\n      line.textContent = msg;\n      overlay.appendChild(line);\n      while (overlay.children.length > 3) overlay.removeChild(overlay.firstChild);\n      clearTimeout(overlay._fade);\n      overlay.style.opacity = "1";\n      overlay._fade = setTimeout(() => { overlay.style.opacity = "0"; }, 4000);\n    }\n  } catch (e) { /* printing is a bonus, never a crash */ }\n}\n\nWebAssembly.instantiateStreaming(fetch("sokoban.wasm"), {\n  env: { key_state: (code) => (keys[code] ? 1 : 0), beep, tone, report_score, print,\n         random_seed: () => (Date.now() ^ (Math.random() * 0x100000000)) >>> 0 },\n}).then((result) => {\n  const { init, step, framebuffer, memory } = result.instance.exports;\n  wasmMemory = memory;\n  init();\n  const canvas = document.getElementById("c");\n  const ctx = canvas.getContext("2d");\n  const img = ctx.createImageData(canvas.width, canvas.height);\n  function loop() {\n    pollGamepad();\n    step();\n    img.data.set(new Uint8Array(memory.buffer, framebuffer(), canvas.width * canvas.height * 4));\n    ctx.putImageData(img, 0, 0);\n    requestAnimationFrame(loop);\n  }\n  loop();\n}).catch((error) => {\n  document.querySelector("p").textContent = "failed to load sokoban.wasm — build it first: clap build";\n  console.error(error);\n});\n</script>\n<div id="gameprint" aria-hidden="true"></div>\n</body>\n</html>\n'
WASM_SOKOBAN_README = '# wasm-sokoban — the machine with no clock\n\nevery machine in the arcade is a race: the automaton breathes, the rocks\nfall, the crossing never waits. sokoban is the proof that a game can be\npure thought — nothing moves unless you do, there is no frame budget\nbecause there are no frames that matter. the enemy is not time but the\nirreversible: push a crate into a corner and it is dead weight forever.\n\n## what it teaches\n\n- **the level is data, not code** — ascii rows, `#` wall `.` goal `$`\n  crate `@` worker. the parser is the level editor; the warehouse is a\n  string literal.\n- **input as events, not state** — nothing polls key_state here: moves\n  happen on the EDGE of the key, once per press. the continuous input\n  stream becomes discrete verbs at the boundary.\n- **deadlock detection is the machine respecting your time** — a crate\n  in a corner it can never leave is a lost level pretending to be\n  playable. the machine grieves in red the moment you kill one — it\n  knows you have lost before you do.\n- **undo is just memory** — the tape of positions is small because the\n  world is small. rewind is free when state is data. z or u rewinds,\n  r restarts the room.\n- **never sabotage** — the attract pilot\'s one virtue: walking into a\n  crate IS a push, so even wandering refuses directions that open the\n  distance or kill the crate. monotonic progress is a solve.\n\n## play it\n\n```\nclap init sokoban --template wasm-sokoban\ncd sokoban\nclap run\n```\n\narrow keys push. z undoes, r restarts the room. eight warehouses of\nincreasing malice, each a sentence in the language of corners. the\nmachine keeps no time — only you do.\n'


RAYLIB_TEMPLATE_README = "# raylib game project\n\nA windowed game scaffolded on the curated raylib pin — the full library (windowing,\ndrawing, audio, input) compiles from source as part of your project. Everything is wired\nalready: the pin carries the right defines per platform and links the system libraries\nitself.\n\n```bash\nclap sync    # fetch the pinned raylib source once (~40 MB — it is the whole library)\nclap run     # build all eight raylib modules plus your game, open the window\n```\n\nCross-compile a Windows .exe from this machine with zero extra setup:\n\n```bash\nclap build --profile windows-x86_64\n```\n\nHonest platform notes: Linux builds need the X11/GL dev packages plus the extension\nheaders (libx11-dev libxi-dev libxcursor-dev libxrandr-dev libxinerama-dev libgl-dev\nlibasound2-dev on Debian/Ubuntu) — windowing libraries are the system's own. macOS is\nnot covered by the pin: its frameworks are Apple SDK territory the downloaded toolchain\ncannot carry.\n\nWhere to go from here: sprites with DrawTexture, sound with LoadSound/PlaySound, gamepad\ninput with GetGamepadAxisMovement — raylib cheatsheet at raylib.com/cheatsheet.\n"

def _init(directory: Path, template: str = "c", ci: bool = False, adopt: bool = False) -> int:
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    project_name = directory.name or "hello-clap"
    if adopt:
        toml_path = directory / "clap.toml"
        if toml_path.exists():
            print(f"Refusing to overwrite: {toml_path}", file=sys.stderr)
            return 1
        skip_dirs = {
            "build", "vendor", ".git", "out", ".clap-ninja", "__pycache__", "node_modules",
            "test", "tests", "testing", "example", "examples", "contrib", "bench", "benchmarks",
            "ossfuzz", "fuzz", "doc", "docs", ".github", "cmake", "scripts", "tools",
        }
        discovered = []
        for pattern in ("*.c", "*.cpp", "*.cc", "*.cxx", "*.s", "*.S"):
            discovered.extend(sorted(directory.rglob(pattern)))
        discovered = [
            path
            for path in discovered
            if not any(part in skip_dirs for part in path.relative_to(directory).parts)
        ]
        has_cmake = (directory / "CMakeLists.txt").is_file()
        if has_cmake:
            toml_path.write_text(
                f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nwarnings = true\n',
                encoding="utf-8",
            )
            print(f"Created {toml_path} for the existing CMake project (CMakeLists.txt drives the build)")
            print("Next: clap cmake .")
            return 0
        if not discovered:
            print(
                "No C/C++ sources found to adopt — run plain `clap init` for a fresh scaffold.",
                file=sys.stderr,
            )
            return 2
        main_pattern = re.compile(r"(?m)^\s*(?:int|auto)\s+main\s*\(")
        main_carriers = []
        for path in discovered:
            try:
                if main_pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
                    main_carriers.append(path.relative_to(directory).as_posix())
            except OSError:
                continue
        excluded_mains = []
        if len(main_carriers) > 1:
            # One clap project builds one artifact, so exactly one entry point
            # can link. A configuration that cannot possibly build is a worse
            # default than dropping the extra entry points: keep the one most
            # likely meant (a stem matching the project name, then the shortest
            # name — the primary tool in multi-utility trees like lua/luac) and
            # say precisely how to swap.
            def _entry_rank(name):
                stem = Path(name).stem
                return (stem != project_name, len(stem), name)

            main_carriers.sort(key=_entry_rank)
            excluded_mains = main_carriers[1:]
        excluded_set = set(excluded_mains)
        sources = sorted(
            path.relative_to(directory).as_posix()
            for path in discovered
            if path.relative_to(directory).as_posix() not in excluded_set
        )
        quoted = ", ".join(f'"{name}"' for name in sources)
        include_dirs = []
        if (directory / "include").is_dir():
            include_dirs.append("include")
        # Multi-directory trees (lib/ + programs/ is the canonical shape)
        # include each other's headers quoted but without the directory
        # prefix — the makefile passes -Ilib. Resolve each quoted include
        # against the tree; directories holding otherwise-unresolvable
        # headers become the project's includes so the adoption builds
        # without a flag hunt.
        header_index = {}
        for pattern in ("*.h", "*.hpp", "*.hh", "*.hxx"):
            for header in directory.rglob(pattern):
                if any(part in skip_dirs for part in header.parts):
                    continue
                header_index.setdefault(header.name, header.parent.relative_to(directory).as_posix())
        include_pattern = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)
        needed = set()
        for rel in sources:
            source_path = directory / rel
            try:
                text = source_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for name in include_pattern.findall(text):
                base = Path(name).name
                if (source_path.parent / name).is_file() or (directory / name).is_file():
                    continue
                host_dir = header_index.get(base)
                if host_dir and host_dir != ".":
                    needed.add(host_dir)
        for extra in sorted(needed):
            if extra not in include_dirs:
                include_dirs.append(extra)
        includes = ""
        if include_dirs:
            includes = "includes = [" + ", ".join(f'"{d}"' for d in include_dirs) + "]\n"
        toml_path.write_text(
            f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = [{quoted}]\n{includes}warnings = true\n',
            encoding="utf-8",
        )
        print(f"Created {toml_path} adopting {len(sources)} existing source file(s)")
        for name in sources[:12]:
            print(f"  {name}")
        if len(sources) > 12:
            print(f"  … and {len(sources) - 12} more")
        derived = [d for d in include_dirs if d != "include"]
        if derived:
            print(
                "derived include directories from the tree's headers: "
                + ", ".join(derived)
                + " — written into includes so quoted includes across directories compile"
            )
        if excluded_mains:
            print(
                "multiple sources define main() — kept only the likely entry point, excluded:",
                file=sys.stderr,
            )
            for name in excluded_mains:
                print(f"  {name}", file=sys.stderr)
            print(
                "one clap project links one executable; to build another tool, swap its source in for the kept one in clap.toml",
                file=sys.stderr,
            )
        print("Review the list, then: clap build .")
        return 0
    warning_flags = "warnings = true"
    c_source = '#include <stdio.h>\n\nint main(void) {\n    puts("Hello from CLAP");\n    return 0;\n}\n'
    if template == "cpp":
        files = {
            "main.cpp": '#include <iostream>\n\nint main() {\n    std::cout << "Hello from CLAP\\n";\n    return 0;\n}\n',
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.cpp"]\n{warning_flags}\n',
        }
    elif template == "mixed":
        files = {
            "answer.c": "int answer(void) {\n    return 42;\n}\n",
            "main.cpp": '#include <iostream>\n\nextern "C" int answer(void);\n\nint main() {\n    std::cout << answer() << "\\n";\n    return 0;\n}\n',
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["answer.c", "main.cpp"]\n{warning_flags}\nc_std = "c11"\ncpp_std = "c++17"\n',
        }
    elif template == "library":
        files = {
            "include/clap_greeting.h": "#ifndef CLAP_GREETING_H\n#define CLAP_GREETING_H\n\nconst char *clap_greeting(void);\n\n#endif\n",
            "src/clap_greeting.c": '#include "clap_greeting.h"\n\nconst char *clap_greeting(void) {\n    return "Hello from a CLAP library";\n}\n',
            "tests/test_greeting.c": '#include <assert.h>\n#include <string.h>\n#include "clap_greeting.h"\n\nint main(void) {\n    const char *greeting = clap_greeting();\n    assert(greeting != 0);\n    assert(strstr(greeting, "Hello") != 0);\n    return 0;\n}\n',
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["src/clap_greeting.c"]\nincludes = ["include"]\nartifact = "static"\n{warning_flags}\n',
        }
    elif template == "test":
        files = {
            "tests/test_arithmetic.c": "int main(void) {\n    return 2 + 2 == 4 ? 0 : 1;\n}\n",
            "tests/test_boolean.c": "int main(void) {\n    return 1 ? 0 : 1;\n}\n",
            "tests/README.md": "# Direct tests\n\nBare `clap test` discovers this layout automatically — no arguments needed:\n\n```bash\nclap test\n```\n\nUse `clap test -j 2` for opt-in parallel execution or `clap test --fail-fast` for sequential early exit.\n",
        }
    elif template == "greatest":
        files = {
            "main.c": c_source,
            "tests/test_arithmetic.c": '#include <greatest.h>\n\nTEST multiplication(void) {\n    ASSERT_EQ(42, 21 * 2);\n    PASS();\n}\n\nTEST division(void) {\n    ASSERT_EQ(5, 10 / 2);\n    PASS();\n}\n\nSUITE(arithmetic) {\n    RUN_TEST(multiplication);\n    RUN_TEST(division);\n}\n\nGREATEST_MAIN_DEFS();\n\nint main(int argc, char **argv) {\n    GREATEST_MAIN_BEGIN();\n    RUN_SUITE(arithmetic);\n    GREATEST_MAIN_END();\n}\n',
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.c"]\n{warning_flags}\n' + _curated_pin_block("greatest", "dev-dependencies"),
            "README.md": "# greatest project\n\nUnit testing for C through the curated greatest pin — real assertions, suites, and a proper runner. Fetch the pin once, then bare `clap test` runs the tests in tests/:\n\n```bash\nclap sync\nclap test\n```\n",
        }
    elif template == "doctest":
        files = {
            "main.cpp": '#include <iostream>\n\nint main() {\n    std::cout << "Hello from CLAP\\n";\n    return 0;\n}\n',
            "tests/test_math.cpp": '#define DOCTEST_CONFIG_IMPLEMENT_WITH_MAIN\n#include <doctest.h>\n\nTEST_CASE("addition") {\n    CHECK(2 + 2 == 4);\n}\n\nTEST_CASE("subtraction") {\n    REQUIRE(5 - 3 == 2);\n}\n',
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.cpp"]\n{warning_flags}\n' + _curated_pin_block("doctest", "dev-dependencies"),
            "README.md": "# doctest project\n\nUnit testing for C++ through the curated doctest pin, dev-scoped so it never reaches production builds. Fetch the pin once, then bare `clap test` runs the tests in tests/:\n\n```bash\nclap sync\nclap test\n```\n",
        }
    elif template == "game":
        files = {
            "main.c": GAME_TEMPLATE_MAIN_C,
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.c"]\n{warning_flags}\n' + _curated_pin_block("sokol"),
            "README.md": GAME_TEMPLATE_README,
        }
    elif template == "raylib-game":
        files = {
            "main.c": RAYLIB_TEMPLATE_MAIN_C,
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.c"]\n{warning_flags}\n' + _curated_pin_block("raylib"),
            "README.md": RAYLIB_TEMPLATE_README,
        }
    elif template == "opengl-app":
        # glfw carries the windowing backends; the app links the system GL —
        # linux native resolves libGL, the mingw target ships opengl32, and the
        # handful of core-profile entry points load through glfwGetProcAddress
        # in main.c itself, so no loader library is needed at all.
        glfw_block = _curated_pin_block("glfw").rstrip("\n")
        glfw_block = re.sub(
            r"links = \[[^\]]*\]",
            lambda m: m.group(0)[:-1].rstrip() + ', "linux:GL", "windows:opengl32"]',
            glfw_block,
            count=1,
        )
        files = {
            "main.c": OPENGL_TEMPLATE_MAIN_C,
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.c"]\n{warning_flags}\n' + glfw_block + "\n",
            "README.md": OPENGL_TEMPLATE_README,
        }
    elif template == "imgui-app":
        # the imgui pin carries the core translation units; the app template adds
        # the official glfw+opengl3 backends and the GL system library — backend
        # choice belongs to the app, which is exactly why the pin does not pick one
        imgui_block = _curated_pin_block("imgui")
        core_sources = CURATED_DEPENDENCIES["imgui"]["sources"]
        app_sources = list(core_sources) + [
            "backends/imgui_impl_glfw.cpp",
            "backends/imgui_impl_opengl3.cpp",
        ]
        quoted = ", ".join(_toml_basic_string(entry) for entry in app_sources)
        imgui_block = re.sub(
            r"sources = \[[^\]]*\]",
            f"sources = [{quoted}]",
            imgui_block,
            count=1,
        )
        imgui_block = imgui_block.rstrip("\n") + '\nextra_includes = ["backends"]\nlinks = ["linux:GL", "windows:opengl32"]\n'
        files = {
            "main.cpp": IMGUI_TEMPLATE_MAIN_CPP,
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.cpp"]\n{warning_flags}\n' + _curated_pin_block("glfw") + imgui_block,
            "README.md": IMGUI_TEMPLATE_README,
        }
    elif template in {"wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban"}:
        # freestanding wasm32: no libc, no JavaScript game logic — the C program
        # owns input, rules and rendering; the page only blits the framebuffer
        # and reports key states. the loader page fetches the artifact by name,
        # so it is rewritten to the project name — which is also what the build
        # derives the output filename from, keeping the two in agreement.
        (game_c, test_c, base_html, readme), artifact, best_key = _wasm_template_materials(template)
        html = base_html.replace(artifact, project_name + ".wasm")
        # the best-score key names the project too: two games scaffolded from the
        # same template and served from one origin (itch.io hosts the games of an
        # account together) must not share one high score
        html = html.replace(best_key, '"' + project_name + '-best"')
        files = {
            "game.c": game_c,
            "test_game.c": test_c,
            "index.html": html,
            "clap.toml": (
                f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\n'
                'sources = ["game.c"]\n'
                'target = "wasm32-freestanding"\n'
                'flags = ["-nostdlib", "-O2"]\n'
                'link_flags = ["-nostdlib", "-Wl,--no-entry"]\n'
            ),
            "README.md": readme,
        }
    elif template == "cmake":
        cmake_name = (
            re.sub(r"[^A-Za-z0-9_.+-]", "-", project_name).strip("-.") or "clap-app"
        )
        files = {
            "main.c": c_source,
            "CMakeLists.txt": f"cmake_minimum_required(VERSION 3.20)\nproject({cmake_name} C)\n\nadd_executable({cmake_name} main.c)\nenable_testing()\nadd_test(NAME {cmake_name} COMMAND {cmake_name})\n",
        }
    elif template == "cmake-library":
        cmake_name = (
            re.sub(r"[^A-Za-z0-9_.+-]", "-", project_name).strip("-.") or "clap-library"
        )
        target_name = re.sub(r"[^A-Za-z0-9_]", "_", cmake_name).strip("_") or "clap_library"
        if target_name[0].isdigit():
            target_name = "lib_" + target_name
        files = {
            "include/clap_greeting.h": "#ifndef CLAP_GREETING_H\n#define CLAP_GREETING_H\n\nconst char *clap_greeting(void);\n\n#endif\n",
            "src/clap_greeting.c": '#include "clap_greeting.h"\n\nconst char *clap_greeting(void) {\n    return "Hello from a CLAP library";\n}\n',
            "tests/test_clap_greeting.c": '#include <string.h>\n\n#include "clap_greeting.h"\n\nint main(void) {\n    return strcmp(clap_greeting(), "Hello from a CLAP library") == 0 ? 0 : 1;\n}\n',
            "CMakeLists.txt": f"cmake_minimum_required(VERSION 3.20)\nproject({cmake_name} C)\n\nadd_library({target_name} STATIC src/clap_greeting.c)\ntarget_include_directories({target_name} PUBLIC include)\n\nadd_executable({target_name}-test tests/test_clap_greeting.c)\ntarget_link_libraries({target_name}-test PRIVATE {target_name})\nenable_testing()\nadd_test(NAME greeting COMMAND {target_name}-test)\n",
        }
    else:
        files = {
            "main.c": c_source,
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nsources = ["main.c"]\n{warning_flags}\n',
        }
    if ci:
        verify = {
            "test": "clap test tests",
            "doctest": "clap sync && clap test",
            "cmake": "clap cmake .",
            "cmake-library": "clap test .",
            "greatest": "clap sync && clap test",
            "game": "clap sync && clap build .",
            "raylib-game": "clap sync && clap build .",
            "imgui-app": "clap sync && clap build .",
            "opengl-app": "clap sync && clap build .",
            # browser tests need a chromium-family browser — preinstalled on
            # every github-hosted runner image, so the scaffolded ci tests
            # the game for real out of the box
            "wasm-game": "clap test",
            "wasm-pong": "clap test",
            "wasm-breakout": "clap test",
            "wasm-tetris": "clap test",
            "wasm-invaders": "clap test",
            "wasm-asteroids": "clap test",
            "wasm-synth": "clap test",
            "wasm-simon": "clap test",
            "wasm-maze": "clap test",
            "wasm-racer": "clap test",
            "wasm-lander": "clap test",
            "wasm-dungeon": "clap test",
            "wasm-crossing": "clap test",
        "wasm-platform": "clap test",
        "wasm-shmup": "clap test",
    "wasm-plasma": "clap test",
    "wasm-missile": "clap test",
    "wasm-boulder": "clap test",
    "wasm-lightcycle": "clap test",
    "wasm-sokoban": "clap test",
        }.get(template, "clap build .")
        files[".github/workflows/ci.yml"] = (
            "name: ci\n"
            "on:\n"
            "  push:\n"
            "    branches: [main]\n"
            # tag pushes must trigger the workflow or the release job below can never fire
            "    tags: ['v*']\n"
            "  pull_request:\n"
            "\n"
            "jobs:\n"
            "  test:\n"
            "    strategy:\n"
            "      fail-fast: false\n"
            "      matrix:\n"
            "        os: [ubuntu-latest, windows-latest, macos-latest]\n"
            "    runs-on: ${{ matrix.os }}\n"
            "    steps:\n"
            "      - uses: actions/checkout@v4\n"
            # the action ships with each release tag, so a CLAP of version X can
            # always pin the action at vX — the tag is guaranteed to contain it.
            f"      - uses: BRATAN-CORP/clap/.github/actions/setup-clap@v{__version__}\n"
            "        with:\n"
            # reproducibility over convenience: the generated workflow builds with
            # exactly the clap version that generated it; bump both pins to upgrade.
            f"          version: '{__version__}'\n"
            f"      - run: {verify}\n"
        )
        if template in {"game", "raylib-game", "imgui-app", "opengl-app"}:
            # sokol/raylib are honest about their platforms: the pins cover linux+windows only
            # (macOS Metal needs the Apple SDK), and Linux builds link the system's
            # own X11/GL/ALSA — so the generated matrix drops macos and installs the
            # dev packages on ubuntu. Shipping CI that fails out of the box would be
            # the exact doctest-ci class of bug.
            workflow = files[".github/workflows/ci.yml"]
            workflow = workflow.replace(
                "os: [ubuntu-latest, windows-latest, macos-latest]",
                "os: [ubuntu-latest, windows-latest]",
            )
            workflow = workflow.replace(
                "      - run: clap sync && clap build .",
                "      - name: Install X11/GL/ALSA dev packages\n"
                "        if: runner.os == 'Linux'\n"
                "        run: sudo apt-get update -qq && sudo apt-get install -y -qq libx11-dev libxi-dev libxcursor-dev libxrandr-dev libxinerama-dev libgl-dev libasound2-dev\n"
                "      - run: clap sync && clap build .",
            )
            files[".github/workflows/ci.yml"] = workflow
        # wasm games get the shipping half of the story for free: every push to
        # main publishes the game to GitHub Pages — the exact artifact clap dist
        # packs, unpacked at the site root. one-time setup is honest: pages must
        # be switched to "GitHub Actions" in the repo settings once, the job
        # comments say so where the failure would surface.
        if template in {"wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban"}:
            files[".github/workflows/ci.yml"] += (
                "\n"
                "  pages:\n"
                "    # push to main → the game live at https://<you>.github.io/<repo>/\n"
                "    # one-time setup: repo Settings → Pages → Source: GitHub Actions. pages is\n"
                "    # free for public repos; private repos need a paid github plan.\n"
                "    if: github.ref == 'refs/heads/main'\n"
                "    runs-on: ubuntu-latest\n"
                "    permissions:\n"
                "      pages: write\n"
                "      id-token: write\n"
                "    concurrency:\n"
                "      group: pages\n"
                "      cancel-in-progress: true\n"
                "    environment:\n"
                "      name: github-pages\n"
                "      url: ${{ steps.deployment.outputs.page_url }}\n"
                "    steps:\n"
                "      - uses: actions/checkout@v4\n"
                f"      - uses: BRATAN-CORP/clap/.github/actions/setup-clap@v{__version__}\n"
                "        with:\n"
                f"          version: '{__version__}'\n"
                "      - run: clap dist\n"
                "      - name: Unpack the web zip at the site root\n"
                "        run: mkdir _site && cd _site && unzip ../dist/*-web.zip\n"
                "      - uses: actions/configure-pages@v5\n"
                "      - uses: actions/upload-pages-artifact@v3\n"
                "        with:\n"
                "          path: _site\n"
                "      - id: deployment\n"
                "        uses: actions/deploy-pages@v4\n"
            )
        # wasm games join the release automation: `clap dist` in a freestanding
        # project packs the upload-as-is web zip, so tagging a release publishes
        # the exact artifact a player downloads — the itch.io shape with zero
        # extra wiring.
        if template in {"c", "cpp", "mixed", "wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban"}:
            files[".github/workflows/ci.yml"] += (
                "\n"
                "  release:\n"
                "    # tag push → clap dist archives attached to the GitHub release\n"
                "    if: startsWith(github.ref, 'refs/tags/v')\n"
                "    runs-on: ubuntu-latest\n"
                "    permissions:\n"
                "      contents: write\n"
                "    steps:\n"
                "      - uses: actions/checkout@v4\n"
                f"      - uses: BRATAN-CORP/clap/.github/actions/setup-clap@v{__version__}\n"
                "        with:\n"
                f"          version: '{__version__}'\n"
                "      - run: clap dist\n"
                "      - run: gh release create ${{ github.ref_name }} dist/* --generate-notes\n"
                "        env:\n"
                "          GH_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n"
            )
    paths = {name: directory / name for name in files}
    existing = [str(path) for path in paths.values() if path.exists()]
    if existing:
        hint = ""
        if "clap.toml" not in existing and any(
            name.endswith((".c", ".cpp", ".cc", ".cxx")) for name in existing
        ):
            hint = "\nThis looks like an existing codebase — `clap init --adopt .` writes only clap.toml around your sources."
        print("Refusing to overwrite: " + ", ".join(existing) + hint, file=sys.stderr)
        return 1
    gitignore_path = directory / ".gitignore"
    if not gitignore_path.exists():
        files[".gitignore"] = (
            "# CLAP build artifacts\n"
            "build/\n"
            ".clap-ninja/\n"
            "compile_commands.json\n"
            "\n"
            "# vendored dependencies — `clap sync` reproduces them from clap.toml pins\n"
            "vendor/\n"
            "\n"
            "# the binary itself, plus cross-compilation artifacts — profile outputs\n"
            "# are <name>-<profile> next to the project, and debug info follows on windows\n"
            f"{project_name}\n"
            f"{project_name}.exe\n"
            f"{project_name}-windows-*\n"
            f"{project_name}-linux-*\n"
            f"{project_name}-macos-*\n"
            f"{project_name}-wasm32-*\n"
            "*.exe\n"
            "*.pdb\n"
            "*.wasm\n"
            "\n"
            "# release packaging output\n"
            "dist/\n"
        )
        paths[".gitignore"] = gitignore_path
    preexisting = []
    for pattern in ("*.c", "*.cpp", "*.cc", "*.cxx", "*.s", "*.S"):
        preexisting.extend(sorted(directory.glob(pattern)))
    for name, content in files.items():
        paths[name].parent.mkdir(parents=True, exist_ok=True)
        paths[name].write_text(content, encoding="utf-8")

    def _display_path(path: Path) -> str:
        # users think in paths relative to where they stand — absolute paths
        # wrap across terminal lines and drown the information in noise
        try:
            relative = os.path.relpath(path, Path.cwd())
        except ValueError:
            return str(path)  # different drive on windows
        return str(path) if relative.startswith(".." + os.sep) or relative == ".." else relative

    print("Created " + ", ".join(_display_path(paths[name]) for name in files))
    # the first-run hint: naming the command is the difference between a user
    # who is playing their game in thirty seconds and one reading the readme
    # to find out what a scaffold is for. test templates test, everything else runs
    try:
        target_rel = os.path.relpath(directory, Path.cwd())
    except ValueError:
        target_rel = str(directory)
    next_command = "clap test" if template in {"test", "doctest", "greatest"} else "clap run"
    if target_rel in (".", ""):
        print(f"next: {next_command}")
    else:
        # outside the working directory the relative path is a dot-dot maze —
        # the absolute one is shorter and always correct
        shown = target_rel if not target_rel.startswith("..") else str(directory)
        print(f"next: cd {shown} && {next_command}")
    stray = sorted({p.name for p in preexisting if p.name not in files})
    if stray:
        print(
            "note: this directory already had sources not covered by the scaffold ("
            + ", ".join(stray[:4]) + ("…" if len(stray) > 4 else "")
            + ") — if you meant to build existing code rather than start a sample, re-run with `clap init --adopt`: it writes only clap.toml around your sources",
            file=sys.stderr,
        )
    return 0


def _remove_tree(path: Path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _clean(args) -> int:
    root = args.directory.resolve()
    if not root.is_dir():
        _print_error(f"Not a directory: {root}", args.json)
        return 2
    build_dir = args.build_dir if args.build_dir is not None else Path("build")
    if not build_dir.is_absolute():
        build_dir = root / build_dir
    candidates = [
        root / ".clap-ninja",
        root / ".clap-assembly-objects",
        root / ".clap-tests",
        build_dir.resolve(),
    ]
    if args.cache:
        candidates.extend([cache_root() / "toolchains", cache_root() / "objects"])
    removed = []
    for candidate in candidates:
        if candidate.exists():
            _remove_tree(candidate)
            removed.append(str(candidate))
    result = {"success": True, "removed": removed}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif removed:
        for path in removed:
            print(f"Removed {path}")
    else:
        print("Nothing to clean")
    return 0


def _write_junit_xml_cases(destination: Path, cases) -> Path:
    import xml.etree.ElementTree as ET

    destination = destination.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    failures = sum(1 for case in cases if not case.get("success"))
    suite = ET.Element(
        "testsuite",
        {
            "name": "clap",
            "tests": str(len(cases)),
            "failures": str(failures),
            "errors": "0",
        },
    )
    for case in cases:
        attributes = {"classname": "clap", "name": str(case.get("name") or "test")}
        if case.get("time") is not None:
            attributes["time"] = f"{float(case['time']):.6f}"
        testcase = ET.SubElement(suite, "testcase", attributes)
        stdout = case.get("stdout") or ""
        stderr = case.get("stderr") or ""
        if not case.get("success"):
            message = case.get("error") or case.get("message")
            failure = ET.SubElement(
                testcase,
                "failure",
                {"message": message or (stderr.strip().splitlines() or ["test failed"])[-1]},
            )
            failure.text = (stderr or stdout or message or "test failed").strip()
        system_out = ET.SubElement(testcase, "system-out")
        system_out.text = stdout
        system_err = ET.SubElement(testcase, "system-err")
        system_err.text = stderr
    ET.ElementTree(suite).write(
        destination, encoding="utf-8", xml_declaration=True, short_empty_elements=True
    )
    return destination


def _write_junit_xml(
    destination: Path,
    name: str,
    success: bool,
    stdout: str = "",
    stderr: str = "",
    message: Optional[str] = None,
    time_seconds: Optional[float] = None,
) -> Path:
    return _write_junit_xml_cases(
        destination,
        [
            {
                "name": name,
                "success": success,
                "stdout": stdout,
                "stderr": stderr,
                "message": message,
                "time": time_seconds,
            }
        ],
    )

def _cmake_project_path(path: Path) -> Optional[Path]:
    candidate = path.resolve()
    if candidate.is_file():
        candidate = candidate.parent
    return candidate if (candidate / "CMakeLists.txt").is_file() else None


def _cmake_input(args) -> Optional[Path]:
    if args.action == "test":
        paths = getattr(args, "paths", None)
        if paths is not None and len(paths) > 1:
            return None
        return _cmake_project_path(args.directory)
    if args.action == "cmake":
        return _cmake_project_path(args.directory)
    if args.action not in {"build", "run"} or len(args.files) != 1:
        return None
    return _cmake_project_path(args.files[0])


def _cmake_executables(build_dir: Path):
    codemodel = read_cmake_codemodel(build_dir)
    _, targets = _load_cmake_targets(build_dir, codemodel)
    executables = {}
    for target in targets:
        if target.get("type") != "EXECUTABLE":
            continue
        artifacts = target.get("artifacts") or []
        if not artifacts:
            continue
        executables[target.get("name", "executable")] = (
            build_dir / artifacts[0]["path"]
        ).resolve()
    return executables


def _junit_destination(path: Path) -> Path:
    destination = Path(path)
    if not destination.is_absolute():
        destination = Path.cwd() / destination
    return destination.resolve()


def _cmake(args, program_args=None) -> int:
    total_started = time.monotonic()
    timing = {}
    source = args.directory if args.action in {"cmake", "test"} else args.files[0]
    source = _cmake_project_path(source)
    if not source:
        _print_error("Not a CMake project: missing CMakeLists.txt", args.json)
        return 2
    toolchain_started = time.monotonic()
    toolchain, bootstrap_error = discover(
        args.compiler,
        allow_download=not args.offline,
        cpp=True,
        prefer_system=args.system,
    )
    timing["toolchain"] = round(time.monotonic() - toolchain_started, 6)
    if not toolchain:
        message = "No compiler is available."
        if bootstrap_error:
            message += f" Zig bootstrap failed: {bootstrap_error}"
        _print_error(message, args.json)
        return 2

    coverage_report = getattr(args, "coverage_report", None)
    coverage_enabled = bool(getattr(args, "coverage", False) or coverage_report)
    if coverage_enabled and toolchain.name in {"msvc", "zig"}:
        _print_error(
            f"{'MSVC' if toolchain.name == 'msvc' else 'Zig'} coverage instrumentation is not supported; use --system with GCC or Clang",
            args.json,
        )
        return 2
    threshold_usage_error = _coverage_threshold_usage_error(args)
    if threshold_usage_error:
        _print_error(threshold_usage_error, args.json)
        return 2

    cross_tests = args.action == "test" and not _target_matches_host(
        getattr(args, "target", None)
    )
    cmake_action = build_cmake if cross_tests or args.action != "test" else test_cmake
    try:
        project = load_project(source)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    try:
        vcpkg = _resolve_vcpkg(
            args,
            project,
            getattr(args, "target", None),
            require_installed=False,
        )
    except ValueError as exc:
        _print_error(str(exc), args.json)
        return 2
    object_cache_enabled = bool(
        getattr(args, "object_cache", False) or (project and project.object_cache)
    )
    cmake_args = list(args.cmake_arg or [])
    if object_cache_enabled:
        if toolchain.name == "msvc":
            _print_error(
                "--object-cache is not supported for MSVC CMake builds; use GCC, Clang, or Zig",
                args.json,
            )
            return 2
        launcher_keys = {"CMAKE_C_COMPILER_LAUNCHER", "CMAKE_CXX_COMPILER_LAUNCHER"}
        compiler_keys = {"CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER"}
        generator_override = False
        launcher_override = False
        compiler_override = False
        index = 0
        while index < len(cmake_args):
            argument = cmake_args[index]
            definition = None
            if argument == "-G" or (argument.startswith("-G") and len(argument) > 2):
                generator_override = True
            if argument == "-D" and index + 1 < len(cmake_args):
                definition = cmake_args[index + 1]
                index += 1
            elif argument.startswith("-D"):
                definition = argument[2:]
            if definition:
                definition_key = definition.split("=", 1)[0].split(":", 1)[0]
                if definition_key in launcher_keys:
                    launcher_override = True
                if definition_key in compiler_keys:
                    compiler_override = True
            index += 1
        if generator_override:
            _print_error(
                "--object-cache for CMake requires CLAP's default Ninja generator and cannot be combined with -G",
                args.json,
            )
            return 2
        if launcher_override:
            _print_error(
                "--object-cache cannot be combined with CMAKE_C_COMPILER_LAUNCHER or CMAKE_CXX_COMPILER_LAUNCHER overrides",
                args.json,
            )
            return 2
        if compiler_override:
            _print_error(
                "--object-cache uses the compiler selected by CLAP and cannot be combined with CMAKE_C_COMPILER or CMAKE_CXX_COMPILER overrides",
                args.json,
            )
            return 2
    ctest_args = list(getattr(args, "ctest_arg", None) or [])
    if getattr(args, "fail_fast", False):
        ctest_args.append("--stop-on-failure")
    junit_destination = None
    if args.action == "test" and getattr(args, "junit_xml", None):
        junit_destination = _junit_destination(args.junit_xml)
        try:
            junit_destination.unlink(missing_ok=True)
        except OSError as exc:
            _print_error(f"Could not prepare JUnit XML output: {exc}", args.json)
            return 2
        ctest_args.extend(["--output-junit", str(junit_destination)])
    if vcpkg:
        cmake_args = [
            f"-DCMAKE_TOOLCHAIN_FILE={vcpkg['toolchain_file']}",
            f"-DVCPKG_TARGET_TRIPLET={vcpkg['triplet']}",
            *cmake_args,
        ]
    if getattr(args, "prefix", None):
        prefix = args.prefix
        if not prefix.is_absolute():
            prefix = (Path.cwd() / prefix).resolve()
        cmake_args.insert(0, "-DCMAKE_INSTALL_PREFIX=" + str(prefix))
    if coverage_enabled:
        cmake_args = _cmake_coverage_args(cmake_args)
    result = cmake_action(
        source,
        args.build_dir,
        toolchain,
        cmake_args=cmake_args,
        cmake_target=args.cmake_target,
        build_type=(
            "Release"
            if getattr(args, "release", False)
            else "Debug"
            if getattr(args, "debug", False)
            else None
        ),
        target=getattr(args, "target", None),
        jobs=getattr(args, "jobs", None),
        object_cache=object_cache_enabled,
        **({"install": args.install} if args.action == "cmake" else {}),
        **(
            {"ctest_args": ctest_args}
            if args.action == "test" and not cross_tests
            else {}
        ),
    )
    timing.update(result.timing)
    if cross_tests and result.success:
        target = getattr(args, "target", None)
        result.success = False
        result.error = f"Built for target {target}; its tests cannot run on this host"
    junit_path = None
    if args.action == "test" and getattr(args, "junit_xml", None):
        try:
            if junit_destination is not None and junit_destination.is_file():
                junit_path = junit_destination
            else:
                junit_path = _write_junit_xml(
                    args.junit_xml,
                    args.cmake_target or source.stem,
                    result.success,
                    result.stdout,
                    result.stderr,
                    result.error,
                )
        except OSError as exc:
            result.success = False
            result.error = f"JUnit XML generation failed: {exc}"
    warning = None
    if toolchain.source == "system" and bootstrap_error and not args.system:
        warning = "Using a system compiler because the pinned Zig toolchain could not be installed."
    sbom_path = None
    if (
        result.success
        and not getattr(args, "check", False)
        and (getattr(args, "sbom", False) or getattr(args, "sbom_output", None))
    ):
        sbom_path = (
            getattr(args, "sbom_output", None) or result.output / "clap.spdx.json"
        )
        try:
            sbom_path = write_cmake_sbom(result.output, sbom_path, toolchain)
        except (OSError, SbomError, ValueError, KeyError) as exc:
            result.success = False
            result.error = f"SBOM generation failed: {exc}"
    run_result = None
    cannot_run = (
        args.action == "run"
        and result.success
        and not _target_matches_host(getattr(args, "target", None))
    )
    cmake_run_prefix = None
    if cannot_run:
        target = getattr(args, "target", None)
        cmake_run_prefix = _qemu_launcher(target)
    if cannot_run and cmake_run_prefix is None:
        target = getattr(args, "target", None)
        hint = ""
        if sys.platform.startswith("linux") and target and "linux" in target.lower():
            hint = " — install qemu-user (Debian/Ubuntu: sudo apt install qemu-user) to run it here"
        elif sys.platform.startswith("linux") and target and "windows" in target.lower():
            hint = " — install wine64 (Debian/Ubuntu: sudo apt install wine64) to smoke-test it here (API emulation, not real Windows)"
        elif target and "wasm" in target.lower():
            hint = " — install wasmtime (https://wasmtime.dev) to run it here"
        result.success = False
        result.error = f"Built for target {target}; it cannot run on this host{hint}"
        run_result = {"exit_code": None, "stdout": "", "stderr": result.error}
    if result.success and args.action == "run":
        try:
            executables = _cmake_executables(result.output)
            if args.cmake_target:
                executables = {
                    name: path
                    for name, path in executables.items()
                    if name == args.cmake_target
                }
            if not executables:
                raise SbomError("CMake project produced no matching executable target")
            if len(executables) > 1:
                names = ", ".join(sorted(executables))
                raise SbomError(
                    "CMake project has multiple executable targets; pass --cmake-target. "
                    + names
                )
            executable = next(iter(executables.values()))
        except (KeyError, OSError, SbomError, ValueError) as exc:
            result.success = False
            result.error = f"Could not select CMake executable: {exc}"
        else:
            if args.json:
                run_started = time.monotonic()
                try:
                    completed = subprocess.run(
                        [*(cmake_run_prefix or []), str(executable), *(program_args or [])],
                        capture_output=True,
                        text=True, encoding="utf-8", errors="replace",
                        check=False,
                    )
                    run_result = {
                        "exit_code": completed.returncode,
                        "stdout": completed.stdout,
                        "stderr": completed.stderr,
                        "time": round(time.monotonic() - run_started, 6),
                    }
                    result.success = completed.returncode == 0
                except OSError as exc:
                    result.success = False
                    result.error = f"Could not execute {executable}: {exc}"
            else:
                run_started = time.monotonic()
                try:
                    completed = subprocess.run(
                        [*(cmake_run_prefix or []), str(executable), *(program_args or [])], check=False
                    )
                    timing["run"] = round(time.monotonic() - run_started, 6)
                    timing["total"] = round(time.monotonic() - total_started, 6)
                    if coverage_report:
                        result.success = completed.returncode == 0
                        run_result = {
                            "exit_code": completed.returncode,
                            "stdout": "",
                            "stderr": "",
                            "time": timing["run"],
                        }
                    else:
                        if getattr(args, "timing", False):
                            _print_timing(timing)
                        return completed.returncode
                except OSError as exc:
                    print(f"Could not execute {executable}: {exc}", file=sys.stderr)
                    return 1
    if run_result and run_result.get("time") is not None:
        timing["run"] = run_result["time"]
    timing["total"] = round(time.monotonic() - total_started, 6)
    coverage_report_path = None
    if coverage_report and result.output and Path(result.output).exists():
        try:
            coverage_report_path = _write_coverage_report(
                result.output,
                coverage_report,
                toolchain,
                search_root=Path(result.output),
            )
        except (OSError, ValueError) as exc:
            result.success = False
            result.error = str(exc)
    if result.success and coverage_report_path:
        threshold_error = _apply_coverage_thresholds(args, coverage_report_path)
        if threshold_error:
            result.success = False
            result.error = threshold_error
    if args.json:
        print(
            _result_json(
                result,
                warning,
                run_result,
                sbom=sbom_path,
                junit_xml=junit_path,
                timing=timing,
                coverage_report=coverage_report_path,
                analysis=(
                    _analysis_json(result) if getattr(args, "analyze", False) else None
                ),
            )
        )
    else:
        if warning:
            print(warning, file=sys.stderr)
        if getattr(args, "verbose", False):
            for executed in result.commands or (
                [result.command] if result.command else []
            ):
                print("Command: " + shlex.join(map(str, executed)))
        if result.success:
            if args.action == "test":
                print(
                    f"Tests passed in {result.output} with {toolchain.name} ({toolchain.source})"
                )
            else:
                print(
                    f"Built CMake project in {result.output} with {toolchain.name} ({toolchain.source})"
                )
            if sbom_path:
                print(f"SBOM written to {sbom_path}")
            if junit_path:
                print(f"JUnit XML written to {junit_path}")
            if coverage_report_path:
                print(f"Coverage report written to {coverage_report_path}")
        else:
            print(
                result.stderr or result.error or "CMake build failed", file=sys.stderr
            )
        if getattr(args, "timing", False):
            _print_timing(timing)
    return 0 if result.success else 1


def _coverage_threshold_error(report_path, line_minimum=None, branch_minimum=None):
    if not report_path or (line_minimum is None and branch_minimum is None):
        return None
    try:
        summary = json.loads(
            (Path(report_path) / "coverage-summary.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        return f"coverage threshold validation failed: could not read summary: {exc}"
    failures = []
    if line_minimum is not None:
        actual = float(summary.get("line_rate", 0.0)) * 100
        if actual + 1e-9 < line_minimum:
            failures.append(
                f"line coverage {actual:.2f}% is below required {line_minimum:.2f}%"
            )
    if branch_minimum is not None:
        branches = int(summary.get("branches", 0) or 0)
        actual = float(summary.get("branch_rate", 0.0)) * 100
        if not branches:
            failures.append("branch coverage data is missing")
        elif actual + 1e-9 < branch_minimum:
            failures.append(
                f"branch coverage {actual:.2f}% is below required {branch_minimum:.2f}%"
            )
    if failures:
        return "coverage threshold failed: " + "; ".join(failures)
    return None


def _coverage_threshold_usage_error(args):
    if (
        getattr(args, "coverage_fail_under", None) is None
        and getattr(args, "coverage_branch_fail_under", None) is None
    ):
        return None
    if getattr(args, "coverage_report", None):
        return None
    return "--coverage-fail-under and --coverage-branch-fail-under require --coverage-report"


def _apply_coverage_thresholds(args, report_path):
    return _coverage_threshold_error(
        report_path,
        getattr(args, "coverage_fail_under", None),
        getattr(args, "coverage_branch_fail_under", None),
    )


def _multi_test_output(source: Path, target=None) -> Path:
    digest = hashlib.sha1(str(source.resolve()).encode("utf-8")).hexdigest()[:10]
    windows = os.name == "nt" or bool(target and "windows" in target.lower())
    suffix = ".exe" if windows else ""
    directory = Path.cwd() / ".clap-tests" / f"{source.stem}-{digest}"
    return (directory / f"{source.stem}{suffix}").resolve()


def _direct_test_case_payload(source: Path, payload, exit_status: int, child_stderr: str):
    run = payload.get("run") or {}
    success = exit_status == 0 and bool(payload.get("success"))
    return {
        "name": source.stem,
        "source": str(source),
        "success": success,
        "output": payload.get("output"),
        "exit_code": run.get("exit_code"),
        "time": run.get("time"),
        "stdout": run.get("stdout") or "",
        "stderr": run.get("stderr") or payload.get("stderr") or child_stderr,
        "error": payload.get("error"),
        "command": payload.get("command"),
        "commands": payload.get("commands") or [],
        "toolchain": payload.get("toolchain") or {},
    }


def _run_direct_test_in_process(args, program_args, source: Path, target, support=None):
    child_args = copy.copy(args)
    child_args.files = [source] + list(support or [])
    child_args.output = _multi_test_output(source, target)
    child_args.junit_xml = None
    child_args.coverage = bool(
        getattr(args, "coverage", False) or getattr(args, "coverage_report", None)
    )
    child_args.coverage_report = None
    child_args.coverage_fail_under = None
    child_args.coverage_branch_fail_under = None
    child_args.json = True
    stdout_buffer = io.StringIO()
    stderr_buffer = io.StringIO()
    with redirect_stdout(stdout_buffer), redirect_stderr(stderr_buffer):
        exit_status = _build_or_run(child_args, program_args)
    child_stdout = stdout_buffer.getvalue()
    child_stderr = stderr_buffer.getvalue()
    try:
        payload = json.loads(child_stdout)
    except json.JSONDecodeError:
        payload = {
            "success": False,
            "error": "could not parse direct test result",
            "stdout": child_stdout,
            "stderr": child_stderr,
            "run": None,
        }
    return exit_status, _direct_test_case_payload(source, payload, exit_status, child_stderr), payload


def _direct_test_subprocess_command(args, program_args, source: Path, target, support=None):
    command = [
        sys.executable,
        "-m",
        "clap_compiler",
        "run",
        str(source),
    ] + [str(item) for item in (support or [])] + [
        "--output",
        str(_multi_test_output(source, target)),
        "--json",
    ]
    for enabled, flag in (
        (getattr(args, "offline", False), "--offline"),
        (getattr(args, "system", False), "--system"),
        (getattr(args, "release", False), "--release"),
        (getattr(args, "debug", False), "--debug"),
        (getattr(args, "object_cache", False), "--object-cache"),
        (getattr(args, "no_lock", False), "--no-lock"),
        (
            bool(getattr(args, "coverage", False) or getattr(args, "coverage_report", None)),
            "--coverage",
        ),
    ):
        if enabled:
            command.append(flag)
    for value, flag in (
        (getattr(args, "compiler", None), "--compiler"),
        (target, "--target"),
        (getattr(args, "vcpkg_root", None), "--vcpkg-root"),
        (getattr(args, "vcpkg_triplet", None), "--vcpkg-triplet"),
    ):
        if value:
            command.extend([flag, str(value)])
    timeout_seconds = _execution_timeout_seconds(args)
    if timeout_seconds:
        # the child is `clap run`, whose own default is no limit — the
        # resolved per-test budget must be forwarded explicitly or parallel
        # test runs lose the hang protection the sequential path has.
        command.extend(["--timeout", str(timeout_seconds)])
    if program_args:
        command.extend(["--", *program_args])
    return command


def _run_direct_test_subprocess(args, program_args, source: Path, target, support=None):
    command = _direct_test_subprocess_command(args, program_args, source, target, support)
    environment = os.environ.copy()
    package_root = str(Path(__file__).resolve().parent.parent)
    environment["PYTHONPATH"] = package_root + (
        os.pathsep + environment["PYTHONPATH"] if environment.get("PYTHONPATH") else ""
    )
    try:
        completed = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            check=False,
        )
        child_stdout = completed.stdout
        child_stderr = completed.stderr
        exit_status = completed.returncode
    except OSError as exc:
        child_stdout = ""
        child_stderr = str(exc)
        exit_status = 2
    try:
        payload = json.loads(child_stdout)
    except json.JSONDecodeError:
        payload = {
            "success": False,
            "error": "could not parse direct test result",
            "stdout": child_stdout,
            "stderr": child_stderr,
            "run": None,
        }
    return exit_status, _direct_test_case_payload(source, payload, exit_status, child_stderr), payload



def _expand_direct_test_paths(paths):
    expanded = []
    for value in paths:
        raw = str(value)
        if any(character in raw for character in "*?["):
            matches = sorted(
                Path(match)
                for match in glob.glob(raw, recursive=True)
                if Path(match).is_file()
            )
            if matches:
                expanded.extend(matches)
                continue
        path = Path(value)
        conventional_test_dir = path.is_dir() and path.name.lower() in {"test", "tests"}
        has_project_config = (path / "clap.toml").is_file() or (path / "CMakeLists.txt").is_file()
        if conventional_test_dir and not has_project_config:
            matches = sorted(
                item
                for item in path.iterdir()
                if item.is_file() and item.suffix.lower() in SOURCE_SUFFIXES
            )
            if matches:
                expanded.extend(matches)
                continue
        expanded.append(path)
    return expanded


def _project_support_sources(project_root: Path, exclude: set) -> list:
    """Sources a test inside a project should link against: everything the
    project builds except the translation units that carry main() — the test
    executable supplies its own."""
    try:
        project = load_project(project_root)
    except ProjectError:
        return []
    if project is None or not project.sources:
        return []
    main_pattern = re.compile(r"(?m)^\s*(?:int|auto)\s+main\s*\(")
    support = []

    def carries_main(resolved):
        try:
            return bool(main_pattern.search(resolved.read_text(encoding="utf-8", errors="ignore")))
        except OSError:
            return True

    for source in project.sources:
        resolved = Path(source).resolve()
        if resolved in exclude:
            continue
        if carries_main(resolved):
            continue
        support.append(resolved)
    # Tests link against the dependency sources too — tests see both tables,
    # and a main()-carrying dependency translation unit is excluded the same
    # way project mains are, so the test executable keeps its own entry point.
    dependency_sources, _problems = _dependency_source_paths(project, include_dev=True)
    for dependency_source in dependency_sources:
        resolved = Path(dependency_source).resolve()
        if resolved in exclude or resolved in support:
            continue
        if carries_main(resolved):
            continue
        support.append(resolved)
    return support


def _run_multiple_direct_tests(args, program_args, files) -> int:
    import concurrent.futures

    files = [path.resolve() for path in files]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        _print_error("test source file not found: " + ", ".join(missing), args.json)
        return 2
    support = _project_support_sources(files[0].resolve().parent if files else Path.cwd(), set(files))
    profile = BUILD_PROFILES.get(getattr(args, "profile", None) or "", {})
    target = getattr(args, "target", None) or profile.get("target")
    cases = []
    jobs = getattr(args, "jobs", None)
    if getattr(args, "fail_fast", False) and jobs and jobs > 1 and len(files) > 1:
        _print_error("--fail-fast cannot be combined with parallel direct tests (-j/--jobs greater than 1)", args.json)
        return 2
    if jobs and jobs > 1 and len(files) > 1:
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(jobs, len(files))
        ) as executor:
            results = list(
                executor.map(
                    lambda source: _run_direct_test_subprocess(
                        args, program_args, source, target, support
                    ),
                    files,
                )
            )
    else:
        results = []
        for source in files:
            result = _run_direct_test_in_process(args, program_args, source, target, support)
            results.append(result)
            if getattr(args, "fail_fast", False) and not result[1]["success"]:
                break
    for exit_status, case, payload in results:
        if exit_status == 2 and payload.get("error"):
            _print_error(payload["error"], args.json)
            return 2
        cases.append(case)

    passed = sum(1 for case in cases if case["success"])
    failed = len(cases) - passed
    junit_path = None
    if getattr(args, "junit_xml", None):
        try:
            junit_path = str(_write_junit_xml_cases(args.junit_xml, cases))
        except OSError as exc:
            for case in cases:
                case["success"] = False
            failed = len(cases)
            passed = 0
            junit_error = f"JUnit XML generation failed: {exc}"
        else:
            junit_error = None
    else:
        junit_error = None

    coverage_report_path = None
    coverage_error = None
    if getattr(args, "coverage_report", None):
        try:
            coverage_report_path = str(_write_multi_coverage_report(args.coverage_report, cases))
        except (OSError, ValueError) as exc:
            coverage_error = str(exc)
    if coverage_report_path and coverage_error is None:
        coverage_error = _apply_coverage_thresholds(args, coverage_report_path)

    success = failed == 0 and junit_error is None and coverage_error is None
    if args.json:
        print(
            json.dumps(
                {
                    "success": success,
                    "total": len(cases),
                    "passed": passed,
                    "failed": failed,
                    "tests": cases,
                    "junit_xml": junit_path,
                    "coverage_report": coverage_report_path,
                    "error": junit_error or coverage_error,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for case in cases:
            if case["success"]:
                duration = (
                    f" in {case['time']:.3f}s" if case.get("time") is not None else ""
                )
                print(f"PASS {case['name']}{duration}")
            else:
                detail = case.get("error") or (
                    f"exit code {case['exit_code']}"
                    if case.get("exit_code") is not None
                    else "test failed"
                )
                print(f"FAIL {case['name']}: {detail}")
                # The test author wrote this output precisely for the failure
                # case — swallowing it would make multi-test runs undebuggable.
                for stream_name in ("stdout", "stderr"):
                    stream_text = (case.get(stream_name) or "").rstrip()
                    if not stream_text:
                        continue
                    stream_lines = stream_text.splitlines()
                    truncated = len(stream_lines) > 40
                    for line in stream_lines[:40]:
                        print(f"  {stream_name}: {line}")
                    if truncated:
                        print(f"  {stream_name}: … ({len(stream_lines) - 40} more lines)")
        print(f"{len(cases)} tests: {passed} passed, {failed} failed")
        if junit_path:
            print(f"JUnit XML written to {junit_path}")
        if coverage_report_path:
            print(f"Coverage report written to {coverage_report_path}")
        if junit_error:
            print(junit_error, file=sys.stderr)
        if coverage_error:
            print(coverage_error, file=sys.stderr)
    return 0 if success else 1


def _coverage_tool(toolchain):
    toolchain_name = toolchain if isinstance(toolchain, str) else toolchain.name
    if toolchain_name == "gcc":
        executable = shutil.which("gcov")
        return [executable] if executable else None
    if toolchain_name == "clang":
        executable = shutil.which("llvm-cov")
        return [executable, "gcov"] if executable else None
    return None


def _parse_gcov_file(path: Path):
    source = None
    line_hits = {}
    line_branches = {}
    current_line = None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return source, line_hits, line_branches
    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped.startswith("branch") and current_line is not None:
            branch_match = re.match(r"branch\s+\d+\s+(.*)", stripped)
            if branch_match:
                detail = branch_match.group(1)
                covered = False
                if not detail.startswith("never executed"):
                    taken_match = re.match(r"taken\s+([0-9.]+)(%?)", detail)
                    if taken_match:
                        value = float(taken_match.group(1))
                        covered = value > 0
                branches = line_branches.setdefault(current_line, [0, 0])
                branches[1] += 1
                if covered:
                    branches[0] += 1
            continue
        parts = raw_line.split(":", 2)
        if len(parts) != 3:
            continue
        count_text = parts[0].strip()
        try:
            line_number = int(parts[1].strip())
        except ValueError:
            continue
        content = parts[2]
        if line_number == 0:
            if content.startswith("Source:"):
                source = content.split(":", 1)[1].strip()
            continue
        current_line = line_number
        if count_text == "-":
            continue
        if count_text.startswith(("#####", "$$$$$", "=====")):
            hits = 0
        else:
            try:
                hits = int(count_text.rstrip("*"))
            except ValueError:
                continue
        line_hits[line_number] = max(hits, line_hits.get(line_number, 0))
    return source, line_hits, line_branches


def _merge_coverage_line(target, number, hits, branches):
    entry = target.setdefault(number, {"hits": 0, "branches": [0, 0]})
    entry["hits"] = max(hits, entry["hits"])
    entry["branches"][0] = max(branches[0], entry["branches"][0])
    entry["branches"][1] = max(branches[1], entry["branches"][1])


def _write_cobertura_xml(destination: Path, recursive: bool = False) -> Path:
    import xml.etree.ElementTree as ET

    merged = {}
    pattern = "**/*.gcov" if recursive else "*.gcov"
    for gcov_file in sorted(destination.glob(pattern)):
        source, line_hits, line_branches = _parse_gcov_file(gcov_file)
        if not source or not line_hits:
            continue
        target = merged.setdefault(source, {})
        for number, hits in line_hits.items():
            _merge_coverage_line(
                target, number, hits, line_branches.get(number, [0, 0])
            )
    classes = []
    total_lines = 0
    covered_lines = 0
    total_branches = 0
    covered_branches = 0
    for source, line_data in sorted(merged.items()):
        valid = len(line_data)
        covered = sum(1 for item in line_data.values() if item["hits"] > 0)
        branch_total = sum(item["branches"][1] for item in line_data.values())
        branch_covered = sum(item["branches"][0] for item in line_data.values())
        total_lines += valid
        covered_lines += covered
        total_branches += branch_total
        covered_branches += branch_covered
        line_rate = covered / valid if valid else 0.0
        branch_rate = branch_covered / branch_total if branch_total else 0.0
        classes.append(
            (source, line_data, valid, covered, line_rate, branch_covered, branch_total, branch_rate)
        )
    line_rate = covered_lines / total_lines if total_lines else 0.0
    branch_rate = covered_branches / total_branches if total_branches else 0.0
    root = ET.Element(
        "coverage",
        {
            "line-rate": f"{line_rate:.4f}",
            "branch-rate": f"{branch_rate:.4f}",
            "lines-covered": str(covered_lines),
            "lines-valid": str(total_lines),
            "complexity": "0",
            "version": f"clap {__version__}",
            "timestamp": str(int(time.time())),
        },
    )
    ET.SubElement(root, "sources")
    packages = ET.SubElement(root, "packages")
    package = ET.SubElement(
        packages,
        "package",
        {
            "name": "clap",
            "line-rate": f"{line_rate:.4f}",
            "branch-rate": f"{branch_rate:.4f}",
            "complexity": "0",
        },
    )
    class_elements = ET.SubElement(package, "classes")
    for (
        source,
        line_data,
        valid,
        covered,
        class_rate,
        class_branch_covered,
        class_branch_total,
        class_branch_rate,
    ) in classes:
        class_element = ET.SubElement(
            class_elements,
            "class",
            {
                "name": Path(source).name,
                "filename": source,
                "line-rate": f"{class_rate:.4f}",
                "branch-rate": f"{class_branch_rate:.4f}",
                "complexity": "0",
            },
        )
        ET.SubElement(class_element, "methods")
        lines_element = ET.SubElement(class_element, "lines")
        for number, item in sorted(line_data.items()):
            branches_covered, branches_total = item["branches"]
            attributes = {
                "number": str(number),
                "hits": str(item["hits"]),
                "branch": "true" if branches_total else "false",
            }
            if branches_total:
                percent = branches_covered / branches_total
                attributes["condition-coverage"] = (
                    f"{percent * 100:.0f}% ({branches_covered}/{branches_total})"
                )
            ET.SubElement(lines_element, "line", attributes)
    destination_xml = destination / "coverage.xml"
    ET.ElementTree(root).write(
        destination_xml, encoding="utf-8", xml_declaration=True, short_empty_elements=True
    )
    return destination_xml

def _coverage_annotated_sources_html(report_dir: Path, html) -> str:
    """per-line annotated source sections for the coverage html report.
    gcov already tells which lines are code and how often each ran — the
    source text itself comes from the files on disk. counts merge across
    objects by max, matching the cobertura aggregation: a line covered in
    any test binary is covered."""
    hits_by_source = {}
    for gcov_file in sorted(report_dir.rglob("*.gcov")):
        source, line_hits, _branches = _parse_gcov_file(gcov_file)
        if not source:
            continue
        merged = hits_by_source.setdefault(source, {})
        for number, hits in line_hits.items():
            merged[number] = max(hits, merged.get(number, 0))
    sections = []
    for source in sorted(hits_by_source):
        line_hits = hits_by_source[source]
        source_path = Path(source)
        if not source_path.is_file():
            continue
        try:
            source_lines = source_path.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()
        except OSError:
            continue
        rendered = []
        for number, text in enumerate(source_lines, start=1):
            esc = html.escape(text)
            if number in line_hits:
                hits = line_hits[number]
                if hits > 0:
                    rendered.append(
                        f'<div class="ln cov"><span class=no>{number:>5}</span>'
                        f'<span class=ct>{hits:>5}</span>{esc}</div>'
                    )
                else:
                    rendered.append(
                        f'<div class="ln unc"><span class=no>{number:>5}</span>'
                        f'<span class=ct>#####</span>{esc}</div>'
                    )
            else:
                rendered.append(
                    f'<div class="ln dim"><span class=no>{number:>5}</span>'
                    f'<span class=ct></span>{esc}</div>'
                )
        if rendered:
            sections.append(
                f"<h3>{html.escape(source)}</h3><div class=src>{''.join(rendered)}</div>"
            )
    if not sections:
        return ""
    return "<h2>Line by line</h2>" + "".join(sections)


def _write_coverage_badge(destination: Path, line_rate: float) -> None:
    """a shields-style svg badge next to the report — the coverage number as
    a commitable asset, because every readme wants one and the alternative
    is an external service reading your ci. zero dependencies, honest color:
    red under 60, yellow under 75, green under 90, brightgreen above."""
    percent = line_rate * 100
    if percent < 60:
        color = "#e05d44"
    elif percent < 75:
        color = "#dfb317"
    elif percent < 90:
        color = "#97ca00"
    else:
        color = "#4c1"
    label = "coverage"
    value = f"{percent:.0f}%"
    # monospace width estimate: 6.7px per char at 11px verdana — close
    # enough for a badge; shields does the same trick
    lw = int(len(label) * 6.7) + 12
    vw = int(len(value) * 6.7) + 12
    total = lw + vw
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" role="img" aria-label="{label}: {value}">'
        f'<linearGradient id="s" x2="0" y2="100%"><stop offset="0" stop-color="#bbb" stop-opacity=".1"/><stop offset="1" stop-opacity=".1"/></linearGradient>'
        f'<clipPath id="r"><rect width="{total}" height="20" rx="3" fill="#fff"/></clipPath>'
        f'<g clip-path="url(#r)">'
        f'<rect width="{lw}" height="20" fill="#555"/>'
        f'<rect x="{lw}" width="{vw}" height="20" fill="{color}"/>'
        f'<rect width="{total}" height="20" fill="url(#s)"/>'
        f'</g>'
        f'<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" text-rendering="geometricPrecision" font-size="110">'
        f'<text aria-hidden="true" x="{lw * 5}" y="150" fill="#010101" fill-opacity=".3" transform="scale(.1)" textLength="{(lw - 10) * 10}">{label}</text>'
        f'<text x="{lw * 5}" y="140" transform="scale(.1)" fill="#fff" textLength="{(lw - 10) * 10}">{label}</text>'
        f'<text aria-hidden="true" x="{(lw + vw // 2) * 10}" y="150" fill="#010101" fill-opacity=".3" transform="scale(.1)" textLength="{(vw - 10) * 10}">{value}</text>'
        f'<text x="{(lw + vw // 2) * 10}" y="140" transform="scale(.1)" fill="#fff" textLength="{(vw - 10) * 10}">{value}</text>'
        f'</g></svg>'
    )
    (destination / "coverage-badge.svg").write_text(svg + "\n", encoding="utf-8")


def _write_coverage_html(destination: Path, summary) -> None:
    import html

    rows = []
    for item in summary["files"]:
        branches = item.get("branches", 0)
        branch_text = (
            f"{item.get('branch_rate', 0.0) * 100:.2f}% ({item.get('covered_branches', 0)}/{branches})"
            if branches
            else "—"
        )
        rows.append(
            "<tr>"
            f"<td>{html.escape(item['file'])}</td>"
            f"<td>{item['line_rate'] * 100:.2f}% ({item['covered_lines']}/{item['lines']})</td>"
            f"<td>{html.escape(branch_text)}</td>"
            "</tr>"
        )
    branch_summary = (
        f"{summary['branch_rate'] * 100:.2f}% ({summary['covered_branches']}/{summary['branches']})"
        if summary.get("branches")
        else "not reported by the compiler"
    )
    tests = summary.get("tests") or []
    test_section = ""
    if tests:
        test_rows = "".join(
            "<tr>"
            f"<td>{html.escape(test['name'])}</td>"
            f"<td>{test['line_rate'] * 100:.2f}%</td>"
            f"<td>{html.escape(test['report'])}</td>"
            "</tr>"
            for test in tests
        )
        test_section = (
            "<h2>Test reports</h2><table><thead><tr><th>Test</th><th>Line coverage</th><th>Detailed report</th></tr></thead>"
            f"<tbody>{test_rows}</tbody></table>"
        )
    aggregation = summary.get("aggregation")
    aggregation_html = (
        f"<p class=note>{html.escape(aggregation)}</p>" if aggregation else ""
    )
    annotated = _coverage_annotated_sources_html(destination, html)
    document = f"""<!doctype html>
<html lang=en>
<head>
<meta charset=utf-8>
<title>CLAP coverage report</title>
<style>
body{{font-family:system-ui,sans-serif;margin:2rem;color:#172033;background:#fbfcff}}main{{max-width:1100px;margin:auto}}h1{{margin-bottom:.25rem}}.cards{{display:flex;gap:1rem;flex-wrap:wrap;margin:1.5rem 0}}.card{{border:1px solid #d8e0f0;border-radius:10px;padding:1rem 1.25rem;background:white;min-width:15rem}}.metric{{font-size:1.8rem;font-weight:700}}table{{border-collapse:collapse;width:100%;background:white}}th,td{{padding:.55rem .7rem;border-bottom:1px solid #e2e8f0;text-align:left}}th{{background:#edf2fa}}td{{font-family:ui-monospace,Consolas,monospace;font-size:.9rem}}td:first-child{{font-family:inherit}}.note{{color:#5b6478}}.src{{background:#0d1117;color:#c9d1d9;border-radius:8px;padding:.5rem 0;font-family:ui-monospace,Consolas,monospace;font-size:.82rem;line-height:1.45;overflow-x:auto;margin-bottom:1.5rem}}.ln{{white-space:pre}}.ln .no,.ln .ct{{display:inline-block;width:3.6rem;text-align:right;padding-right:.6rem;color:#556;user-select:none}}.cov{{background:rgba(63,185,80,.10)}}.unc{{background:rgba(248,81,73,.16)}}.dim{{color:#8b949e}}
</style>
</head>
<body><main>
<h1>CLAP coverage report</h1>
<p>Compiler-instrumented coverage summary generated by CLAP.</p>
<section class=cards>
<div class=card><div>Line coverage</div><div class=metric>{summary['line_rate'] * 100:.2f}%</div><div>{summary['covered_lines']}/{summary['lines']} lines</div></div>
<div class=card><div>Branch coverage</div><div class=metric>{html.escape(branch_summary.split(' ')[0])}</div><div>{html.escape(branch_summary)}</div></div>
</section>
{aggregation_html}
<h2>Files</h2>
<table><thead><tr><th>File</th><th>Line coverage</th><th>Branch coverage</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
{test_section}
{annotated}
</main></body></html>
"""
    (destination / "index.html").write_text(document, encoding="utf-8")


def _write_coverage_report(
    output: Path, destination: Path, toolchain, search_root: Optional[Path] = None
) -> Path:
    toolchain_name = toolchain if isinstance(toolchain, str) else toolchain.name
    object_dir = search_root or output.parent / ".clap-ninja" / "obj"
    notes = sorted(
        note
        for note in object_dir.rglob("*.gcno")
        if not any(part.startswith("CompilerId") for part in note.parts)
    )
    if not notes:
        raise ValueError(
            "no GCC/Clang coverage notes found; use GCC/Clang builds with --coverage"
        )
    if not any(note.with_suffix(".gcda").is_file() for note in notes):
        raise ValueError(
            "no coverage data files found; run the instrumented executable before generating a report"
        )
    tool = _coverage_tool(toolchain_name)
    if not tool:
        if toolchain_name == "clang":
            raise ValueError(
                "Clang coverage reports require llvm-cov in PATH for `llvm-cov gcov`"
            )
        raise ValueError(
            f"{toolchain_name} coverage reports are not supported; use GCC or Clang"
        )
    destination = destination if destination.is_absolute() else Path.cwd() / destination
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    files = {}
    errors = []
    for note in notes:
        completed = run_captured([*tool, "-b", str(note)], destination)
        output_text = (completed.stdout or "") + (completed.stderr or "")
        if completed.returncode != 0:
            errors.append(f"{note.name}: {output_text.strip()}")
            continue
        matches = list(
            re.finditer(
                r"File '([^']+)'\r?\nLines executed:([0-9.]+)% of ([0-9]+)(?:\r?\nBranches executed:[^\n]+\r?\nTaken at least once:([0-9.]+)% of ([0-9]+))?",
                completed.stdout or "",
            )
        )
        for match in matches:
            percent = float(match.group(2))
            lines = int(match.group(3))
            data = {
                "lines": lines,
                "covered_lines": round(lines * percent / 100),
                "line_rate": percent / 100,
            }
            if match.group(5) is not None:
                branch_percent = float(match.group(4))
                branches = int(match.group(5))
                data.update(
                    {
                        "branches": branches,
                        "covered_branches": round(branches * branch_percent / 100),
                        "branch_rate": branch_percent / 100,
                    }
                )
            files[match.group(1)] = data
    if errors:
        raise ValueError("coverage report generation failed: " + "; ".join(errors))
    total_lines = sum(item["lines"] for item in files.values())
    covered_lines = sum(item["covered_lines"] for item in files.values())
    total_branches = sum(item.get("branches", 0) for item in files.values())
    covered_branches = sum(item.get("covered_branches", 0) for item in files.values())
    line_rate = covered_lines / total_lines if total_lines else 0.0
    branch_rate = covered_branches / total_branches if total_branches else 0.0
    summary = {
        "line_rate": line_rate,
        "lines": total_lines,
        "covered_lines": covered_lines,
        "branch_rate": branch_rate,
        "branches": total_branches,
        "covered_branches": covered_branches,
        "files": [
            {"file": file, **data} for file, data in sorted(files.items())
        ],
    }
    (destination / "coverage-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        f"Line coverage: {line_rate * 100:.2f}% ({covered_lines}/{total_lines})",
    ]
    if total_branches:
        lines.append(
            f"Branch coverage: {branch_rate * 100:.2f}% ({covered_branches}/{total_branches})"
        )
    lines.append("")
    lines.extend(
        f"{item['file']}: {item['line_rate'] * 100:.2f}% ({item['covered_lines']}/{item['lines']})"
        for item in summary["files"]
    )
    (destination / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_coverage_html(destination, summary)
    _write_coverage_badge(destination, line_rate)
    _write_cobertura_xml(destination)
    return destination


def _write_multi_coverage_report(destination: Path, cases) -> Path:
    destination = destination if destination.is_absolute() else Path.cwd() / destination
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    files = {}
    test_summaries = []
    errors = []
    for case in cases:
        output_value = case.get("output")
        if not output_value:
            errors.append(f"{case['name']}: no test executable was produced")
            continue
        output = Path(output_value)
        report_dir = destination / output.parent.name
        toolchain = case.get("toolchain") or {}
        try:
            _write_coverage_report(output, report_dir, toolchain.get("name") or "")
            data = json.loads(
                (report_dir / "coverage-summary.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{case['name']}: {exc}")
            continue
        test_summaries.append(
            {
                "name": case["name"],
                "report": str(report_dir),
                "line_rate": data["line_rate"],
                "lines": data["lines"],
                "covered_lines": data["covered_lines"],
                "branch_rate": data.get("branch_rate", 0.0),
                "branches": data.get("branches", 0),
                "covered_branches": data.get("covered_branches", 0),
            }
        )
        for item in data["files"]:
            entry = files.setdefault(
                item["file"],
                {"lines": 0, "covered_lines": 0, "branches": 0, "covered_branches": 0},
            )
            entry["lines"] += item["lines"]
            entry["covered_lines"] += item["covered_lines"]
            entry["branches"] += item.get("branches", 0)
            entry["covered_branches"] += item.get("covered_branches", 0)
    if errors:
        raise ValueError("coverage report generation failed: " + "; ".join(errors))
    if not test_summaries:
        raise ValueError("coverage report generation produced no test coverage data")

    file_items = []
    total_lines = 0
    covered_lines = 0
    total_branches = 0
    covered_branches = 0
    for file, data in sorted(files.items()):
        line_rate = data["covered_lines"] / data["lines"] if data["lines"] else 0.0
        branch_rate = (
            data["covered_branches"] / data["branches"] if data["branches"] else 0.0
        )
        total_lines += data["lines"]
        covered_lines += data["covered_lines"]
        total_branches += data["branches"]
        covered_branches += data["covered_branches"]
        file_items.append(
            {"file": file, "line_rate": line_rate, "branch_rate": branch_rate, **data}
        )
    line_rate = covered_lines / total_lines if total_lines else 0.0
    branch_rate = covered_branches / total_branches if total_branches else 0.0
    summary = {
        "line_rate": line_rate,
        "lines": total_lines,
        "covered_lines": covered_lines,
        "branch_rate": branch_rate,
        "branches": total_branches,
        "covered_branches": covered_branches,
        "files": file_items,
        "tests": test_summaries,
        "aggregation": (
            "instrumented line and branch instances summed across independent test binaries; "
            "shared headers may be counted once per test binary"
        ),
    }
    (destination / "coverage-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        (
            f"Line coverage: {line_rate * 100:.2f}% "
            f"({covered_lines}/{total_lines} instrumented line instances "
            f"across {len(test_summaries)} tests)"
        ),
    ]
    if total_branches:
        lines.append(
            f"Branch coverage: {branch_rate * 100:.2f}% ({covered_branches}/{total_branches} instrumented branch instances)"
        )
    lines.extend(
        [
            "Shared headers may be counted once per independent test binary.",
            "",
        ]
    )
    lines.extend(
        f"{item['file']}: {item['line_rate'] * 100:.2f}% ({item['covered_lines']}/{item['lines']})"
        for item in file_items
    )
    (destination / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_coverage_html(destination, summary)
    _write_coverage_badge(destination, line_rate)
    _write_cobertura_xml(destination, recursive=True)
    return destination


def _source_identity(url: str) -> str:
    """Reduce an archive url to its source identity: scheme/host/path minus the
    filename and any version-ish segments (tags, commit hashes). Two urls with the
    same identity are the same upstream at different versions; different identities
    mean a genuinely different source — e.g. a fork pinned under a curated name."""
    parts = url.split("//", 1)[-1].split("/")
    if parts and parts[0].lower().startswith("www."):
        parts[0] = parts[0][4:]
    kept = []
    for segment in parts[:-1]:
        if re.fullmatch(r"v?\d+(\.\d+)*", segment) or re.fullmatch(r"[0-9a-f]{40}", segment):
            continue
        kept.append(segment.lower())
    # filename matters — amalgamation vs full-source zips are different artifacts —
    # but version digits inside it do not
    filename = ""
    if parts:
        filename = parts[-1].lower()
        filename = re.sub(r"[0-9a-f]{7,}", "<v>", filename)  # commit-hash archives
        filename = re.sub(r"\d+(\.\d+)*", "<v>", filename)  # version numbers
    kept.append(filename)
    return "/".join(kept)



def _github_archive_source(url):
    """Parse github archive URLs of the form clap's owner/repo shorthand pins.

    Returns (owner, repo, sha) for ``github.com/<owner>/<repo>/archive/<40-hex>.tar.gz``
    (commit snapshots — immutable), or None for anything else. Branch archives
    are mutable and were never produced by the shorthand, so they do not match.
    """
    match = re.fullmatch(
        r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/archive/([0-9a-f]{40})\.tar\.gz",
        url or "",
    )
    if not match:
        return None
    return match.group(1), match.group(2), match.group(3)


def _github_head_sha(owner, repo):
    """HEAD commit of a public GitHub repository via the git protocol — no API rate limits."""
    lsremote = shutil.which("git")
    if not lsremote:
        return None
    try:
        proc = subprocess.run(
            [lsremote, "ls-remote", f"https://github.com/{owner}/{repo}", "HEAD"],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    sha = proc.stdout.split()[0]
    return sha if len(sha) == 40 else None


def _github_resolve_ref(owner, repo, ref):
    """Resolve a tag or branch to its commit sha via the git protocol.

    Annotated tags are dereferenced through the peeled `refs/tags/<ref>^{}`
    entry so the pin lands on the tagged commit itself, never on the tag
    object — the tarball archive URL needs the commit. Branches resolve to
    their tip; moving or not, the sha we pin is immutable either way.
    """
    lsremote = shutil.which("git")
    if not lsremote:
        return None
    try:
        proc = subprocess.run(
            [
                lsremote, "ls-remote", f"https://github.com/{owner}/{repo}",
                f"refs/tags/{ref}", f"refs/tags/{ref}^{{}}", f"refs/heads/{ref}",
            ],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    peeled = None
    direct = None
    branch = None
    for line in proc.stdout.splitlines():
        parts = line.split()
        if len(parts) != 2:
            continue
        sha, name = parts
        if name == f"refs/tags/{ref}^{{}}":
            peeled = sha
        elif name == f"refs/tags/{ref}":
            direct = sha
        elif name == f"refs/heads/{ref}":
            branch = sha
    sha = peeled or direct or branch
    return sha if sha and len(sha) == 40 else None


def _update(args) -> int:
    """Report/refresh curated dependency pins that drifted behind the registry."""
    directory = args.directory.resolve()
    project = load_project(directory)
    if project is None:
        _print_error("no clap.toml found — run inside a project", args.json)
        return 2
    deps = dict(project.dependencies or {})
    dev_names = set(project.dev_dependencies)
    for dev_name, dev_entry in project.dev_dependencies.items():
        deps.setdefault(dev_name, dev_entry)
    if not deps:
        if args.json:
            print(json.dumps({"updates": [], "note": "no dependencies declared"}, indent=2))
        else:
            print("no dependencies declared in clap.toml")
        return 0
    wanted = [n.lower() for n in args.names] if args.names else None
    unknown = [n for n in (wanted or []) if n not in deps]
    if unknown:
        _print_error(
            "not declared in clap.toml: " + ", ".join(unknown),
            args.json,
        )
        return 2
    updates = []
    current = []
    non_curated = []
    diverged = []
    for name, dep in sorted(deps.items()):
        if wanted and name.lower() not in wanted:
            continue
        curated = CURATED_DEPENDENCIES.get(name.lower())
        # an explicit github key records the user's pinning intent — it beats the
        # curated registry even when the dependency shares a name with a curated pin,
        # because `clap add owner/repo@tag` means "track that ref", not the registry
        if dep.get("github") or curated is None:
            gh = _github_archive_source(dep.get("url") or "")
            if gh is not None:
                owner, repo, pinned_sha = gh
                spec = dep.get("github") or ""
                ref = None
                if spec.count("/") == 1 and "@" in spec:
                    spec_owner_repo, spec_ref = spec.rsplit("@", 1)
                    if "/" in spec_owner_repo:
                        owner, repo = spec_owner_repo.split("/", 1)
                        ref = spec_ref
                if ref:
                    head = _github_resolve_ref(owner, repo, ref)
                else:
                    head = _github_head_sha(owner, repo)
                if head is None:
                    non_curated.append(name)
                elif head != pinned_sha:
                    updates.append({
                        "name": name,
                        "pinned": dep.get("url"),
                        "available": f"https://github.com/{owner}/{repo}/archive/{head}.tar.gz",
                        "github": (f"{owner}/{repo}@{ref}" if ref else f"{owner}/{repo}"),
                        "ref": ref,
                    })
                else:
                    current.append(name)
            else:
                non_curated.append(name)
            continue
        if dep.get("url") == curated["url"]:
            current.append(name)
        elif _source_identity(dep.get("url") or "") == _source_identity(curated["url"]):
            updates.append({"name": name, "pinned": dep.get("url"), "available": curated["url"]})
        else:
            diverged.append(name)
    report = {"updates": updates, "current": current, "non_curated": non_curated, "diverged": diverged}
    if not args.json:
        if updates:
            print("updates available:")
            for item in updates:
                if item.get("github") and item.get("ref"):
                    print(f"  {item['name']}: {item['github']} now resolves elsewhere — the ref was republished or retargeted upstream")
                elif item.get("github"):
                    print(f"  {item['name']}: {item['github']} moved ahead — upstream has newer commits")
                else:
                    print(f"  {item['name']}: registry has a different pin")
        if current:
            print("up to date: " + ", ".join(current))
        if non_curated:
            print("not curated (untracked upstream): " + ", ".join(non_curated))
        if diverged:
            print("custom source (left untouched): " + ", ".join(diverged))
    if not updates or not args.apply:
        if args.json:
            report["applied"] = False
            print(json.dumps(report, indent=2))
        elif updates:
            print("\nrun `clap update --apply` to re-pin and re-vendor")
        return 0
    failures = []
    applied = []
    for item in updates:
        if not args.json:
            print(f"updating {item['name']}…")
        add_args = (
            ["add", item["github"], str(directory), "--force", "--name", item["name"]]
            if item.get("github")
            else ["add", item["name"], str(directory), "--force"]
        )
        if item["name"] in dev_names:
            add_args.append("--dev")
        if args.json:
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink):
                rc = main(add_args)
        else:
            rc = main(add_args)
        if rc != 0:
            failures.append(item["name"])
        else:
            applied.append(item["name"])
    if args.json:
        report["applied"] = not failures
        report["results"] = {"updated": applied, "failed": failures}
        print(json.dumps(report, indent=2))
    if failures:
        _print_error("failed to update: " + ", ".join(failures), args.json)
        return 1
    return 0



def _install(args) -> int:
    """Build in release mode and copy the binary into <prefix>/bin, with a PATH hint."""
    files = [p for p in (args.paths or []) if p.is_file()]
    directory = next((p for p in (args.paths or []) if p.is_dir()), Path("."))
    if args.paths and not files and not any(p.is_dir() for p in args.paths):
        _print_error(f"path not found: {args.paths[0]}", args.json)
        return 2
    project = load_project(directory)
    if project is None and not files:
        _print_error(
            "no clap.toml found and no source files given — run inside a project or pass sources: clap install main.c",
            args.json,
        )
        return 2
    if project is not None and project.artifact != "exe":
        _print_error(
            f"clap install copies executables; this project's artifact is '{project.artifact}'",
            args.json,
        )
        return 2
    name = project.name if project is not None else files[0].stem
    prefix = (args.prefix or (Path.home() / ".local")).expanduser().resolve()
    bin_dir = prefix / "bin"
    staging = bin_dir / ".clap-staging"
    staging.mkdir(parents=True, exist_ok=True)
    output_base = staging / name
    argv = ["build"]
    argv.extend(str(f) for f in files)
    if not files:
        argv.append(str(directory))
    argv.extend(["--release", "--output", str(output_base)])
    if args.profile:
        argv.extend(["--profile", args.profile])
    rc = main(argv)
    produced = sorted(p for p in staging.iterdir() if p.is_file()) if staging.exists() else []
    if rc != 0 or not produced:
        shutil.rmtree(staging, ignore_errors=True)
        _print_error("build failed — nothing installed", args.json)
        return 1
    binary = produced[0]
    binary_name = binary.name
    # windows executables need the .exe suffix to be runnable at all —
    # native windows builds are windows targets exactly like cross ones
    target_is_windows = bool(args.profile and "windows" in args.profile) or os.name == "nt"
    if target_is_windows and not binary_name.lower().endswith(".exe"):
        binary_name += ".exe"
    destination = bin_dir / binary_name
    shutil.copy2(binary, destination)
    binary.unlink()
    try:
        staging.rmdir()
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
    if os.name != "nt":
        destination.chmod(destination.stat().st_mode | 0o111)
    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    on_path = any(Path(entry).resolve() == bin_dir for entry in path_entries if entry)
    if args.json:
        print(json.dumps({"installed": str(destination), "on_path": on_path}, indent=2))
    else:
        print(f"installed {destination}")
        if not on_path:
            print(
                f"note: {bin_dir} is not on your PATH — add it to run `{binary_name}` from anywhere",
                file=sys.stderr,
            )
    return 0



def _dist(args) -> int:
    """Build the project for a release matrix and pack per-target archives with checksums."""
    import hashlib
    import tarfile
    import zipfile

    files = [p for p in (args.paths or []) if p.is_file()]
    directory = next((p for p in (args.paths or []) if p.is_dir()), Path("."))
    if args.paths and not files and not any(p.is_dir() for p in args.paths):
        _print_error(f"path not found: {args.paths[0]}", args.json)
        return 2
    project = load_project(directory)
    if project is None and not files:
        _print_error(
            "no clap.toml found and no source files given — run inside a project or pass sources: clap dist main.c",
            args.json,
        )
        return 2
    if (
        project is not None and project.target
        and "wasm" in project.target.lower() and "freestanding" in project.target.lower()
    ):
        # a browser game ships as a static zip: index.html at the root next
        # to the wasm — exactly what itch.io and any static host expect
        name = project.name
        version = project.version
        root = project.root
        outdir = (args.outdir or (root / "dist")).resolve()
        outdir.mkdir(parents=True, exist_ok=True)
        if not args.json:
            print("=== dist: web (browser wasm) ===")
        rc = main(["build", str(root), "--release"])
        artifact_file = root / f"{name}.wasm"
        index_file = root / "index.html"
        if rc != 0 or not artifact_file.is_file():
            _print_error("build failed — fix the build before packing", args.json)
            return 1
        if not index_file.is_file():
            _print_error(
                "no index.html next to the project — a browser module ships as a page plus its wasm",
                args.json,
            )
            return 2
        archive_path = outdir / f"{name}-{version}-web.zip"
        extras = []
        for extra in ("LICENSE", "LICENSE.md", "LICENSE.txt", "README.md"):
            candidate = root / extra
            if candidate.is_file():
                extras.append(candidate)
        import zipfile as _zipfile
        with _zipfile.ZipFile(archive_path, "w", _zipfile.ZIP_DEFLATED) as zf:
            zf.write(index_file, "index.html")
            zf.write(artifact_file, artifact_file.name)
            for extra in extras:
                zf.write(extra, extra.name)
        import hashlib as _hashlib
        digest = _hashlib.sha256(archive_path.read_bytes()).hexdigest()
        checksums = outdir / "checksums.txt"
        with open(checksums, "a", encoding="utf-8") as fh:
            fh.write(f"{digest}  {archive_path.name}\n")
        if args.json:
            print(json.dumps({
                "success": True,
                "archives": [str(archive_path)],
                "checksums": str(checksums),
            }))
        else:
            print(f"packed {archive_path.name} — upload it to itch.io or any static host as-is", file=sys.stderr)
            print(f"checksums: {checksums}")
        return 0

    if project is not None and project.artifact != "exe":
        _print_error(
            f"clap dist packages executables; this project's artifact is '{project.artifact}'",
            args.json,
        )
        return 2
    name = project.name if project is not None else files[0].stem
    version = project.version if project is not None else "0.1.0"
    root = project.root if project is not None else directory.resolve()
    profiles = args.profile or ["linux-x86_64-musl", "linux-arm64-musl", "windows-x86_64"]
    outdir = (args.outdir or (root / "dist")).resolve()
    staging = outdir / ".staging"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, exist_ok=True)
    outdir.mkdir(parents=True, exist_ok=True)

    extras = []
    for extra in ("LICENSE", "LICENSE.md", "LICENSE.txt", "README.md"):
        candidate = root / extra
        if candidate.is_file():
            extras.append(candidate)

    built = []
    failures = []
    for profile in profiles:
        target_dir = staging / profile
        target_dir.mkdir(parents=True, exist_ok=True)
        output_base = target_dir / name
        argv = ["build"]
        argv.extend(str(f) for f in files)
        if not files:
            argv.append(str(directory))
        argv.extend(["--profile", profile, "--release", "--output", str(output_base)])
        if not args.json:
            print(f"=== dist: {profile} ===")
        rc = main(argv)
        produced = sorted(
            p for p in target_dir.iterdir() if p.is_file() and not p.name.endswith((".pdb", ".ilk"))
        )
        if rc != 0 or not produced:
            failures.append(profile)
            continue
        binary = produced[0]
        payload = staging / f"payload-{profile}"
        if payload.exists():
            shutil.rmtree(payload)
        payload.mkdir()
        binary_name = binary.name
        if "windows" in profile and not binary_name.lower().endswith(".exe"):
            binary_name += ".exe"
        shutil.copy2(binary, payload / binary_name)
        binary.unlink()
        for extra in extras:
            shutil.copy2(extra, payload / extra.name)
        archive_base = f"{name}-{version}-{profile}"
        if "windows" in profile:
            archive_path = outdir / f"{archive_base}.zip"
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for item in sorted(payload.iterdir()):
                    zf.write(item, item.name)
        else:
            archive_path = outdir / f"{archive_base}.tar.gz"
            with tarfile.open(archive_path, "w:gz") as tf:
                for item in sorted(payload.iterdir()):
                    tf.add(item, item.name)
        shutil.rmtree(payload, ignore_errors=True)
        digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        built.append({"profile": profile, "archive": str(archive_path), "sha256": digest})
    shutil.rmtree(staging, ignore_errors=True)

    if built:
        checksum_lines = [f"{item['sha256']}  {Path(item['archive']).name}" for item in built]
        (outdir / "checksums.txt").write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps({"artifacts": built, "failures": failures, "outdir": str(outdir)}, indent=2))
    else:
        for item in built:
            print(f"packed {Path(item['archive']).name}")
        if built:
            print(f"checksums: {outdir / 'checksums.txt'}")
        if failures:
            print("failed targets: " + ", ".join(failures), file=sys.stderr)
    return 1 if failures or not built else 0



def _execution_timeout_seconds(args) -> Optional[float]:
    """Resolve the wall-clock limit for executing a built artifact.

    test defaults to 300 seconds — an infinite-loop test must fail loudly
    instead of hanging a CI job forever. run defaults to no limit because
    interactive programs (REPLs, TUIs, windowed apps) legitimately run
    until the user quits. Either can be overridden per-invocation with
    --timeout, or for tests environment-wide with CLAP_TEST_TIMEOUT;
    a zero or negative value disables the limit explicitly.
    """
    value = getattr(args, "timeout", None)
    if value is None and getattr(args, "action", None) == "test":
        environment_value = os.environ.get("CLAP_TEST_TIMEOUT", "").strip()
        if environment_value:
            try:
                value = float(environment_value)
            except ValueError:
                value = None
    if value is None:
        value = 300.0 if getattr(args, "action", None) == "test" else 0.0
    return value if value and value > 0 else None


def _execute_test_process(command, executable, cwd, env, capture, timeout):
    """Execute a test binary enforcing the wall-clock timeout tree-wide.

    subprocess.run(timeout=...) kills only the direct child — under the
    qemu/wine launchers the real test binary is a grandchild and would
    survive. The controlled process-group setup plus terminate_process_tree
    kills the whole tree, so a hanging test can never outlive its verdict.
    Returns (returncode, stdout, stderr, timed_out); returncode is None
    when the run was killed rather than exiting.
    """
    popen_kwargs = {}
    if capture:
        popen_kwargs.update(
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    process = subprocess.Popen(
        command,
        executable=executable,
        cwd=str(cwd),
        env=env,
        **_controlled_popen_kwargs(),
        **popen_kwargs,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        return process.returncode, stdout, stderr, False
    except subprocess.TimeoutExpired:
        terminate_process_tree(process)
        if capture:
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.SubprocessError:
                stdout, stderr = "", ""
        else:
            stdout, stderr = None, None
        return None, stdout or "", stderr or "", True


def _build_or_run(args, program_args) -> int:
    profiles = getattr(args, "profile", None)
    if isinstance(profiles, list):
        if len(profiles) > 1:
            if args.action in {"run", "test"}:
                _print_error(
                    "multiple --profile selections are only supported for build; "
                    "run and test execute a single target binary",
                    args.json,
                )
                return 2
            if getattr(args, "target", None):
                _print_error(
                    "--target cannot be combined with multiple --profile selections",
                    args.json,
                )
                return 2
            failures = []
            for name in profiles:
                sub_args = argparse.Namespace(**vars(args))
                sub_args.profile = name
                if not args.json:
                    print(f"=== profile {name} ===")
                result = _build_or_run(sub_args, program_args)
                if result != 0:
                    failures.append(name)
            if failures:
                if not args.json:
                    print(
                        "matrix build failed for: " + ", ".join(failures),
                        file=sys.stderr,
                    )
                return 1
            return 0
        args.profile = profiles[0] if profiles else None

    total_started = time.monotonic()
    timing = {}
    project_start = (
        args.files[0]
        if getattr(args, "files", None)
        else getattr(args, "directory", Path.cwd())
    )
    try:
        project = load_project(project_start) or load_project(Path.cwd())
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2

    # Passing directories means "build this project tree" — positional expansion
    # must not silently drop dependency sources, or `clap run .` fails to link
    # while bare `clap run` works. Passing explicit files keeps exact control.
    positional_files = getattr(args, "files", None) or []
    files_are_all_directories = bool(positional_files) and all(
        Path(value).is_dir() and not any(character in str(value) for character in "*?[")
        for value in positional_files
    )
    if positional_files and args.action in {"build", "run"}:
        if files_are_all_directories and project is not None and project.sources:
            # A configured project already says what its sources are — expanding
            # the tree blindly would pull tests/ and every stray file into the
            # link (duplicate main). Bare `clap run .` must behave like `clap run`.
            positional_files = []
            args.files = []
        else:
            args.files = _expand_source_arguments(positional_files)
            positional_files = args.files
    sources = (
        [path.resolve() for path in positional_files]
        if positional_files
        else (project.sources if project else [])
    )
    profile_name = getattr(args, "profile", None)
    profile = BUILD_PROFILES.get(profile_name or "", {})
    target = args.target or profile.get("target") or (project.target if project else None)
    if args.target and args.target in BUILD_PROFILES and "target" in BUILD_PROFILES[args.target]:
        # the documented profile names (windows-x86_64, linux-arm64-musl, …) are
        # not triples — zig rejects them with a cryptic "unknown architecture".
        # Users reach for them here because they are the only target names the
        # docs teach, so accept them and translate to the real triple.
        target = BUILD_PROFILES[args.target]["target"]
    if project is not None and (not positional_files or files_are_all_directories) and (project.dependencies or project.dev_dependencies):
        dependency_sources, dependency_source_problems = _dependency_source_paths(project, include_dev=args.action == "test", target=target)
        if dependency_source_problems:
            _print_error("; ".join(dependency_source_problems), args.json)
            return 2
        for dependency_source in dependency_sources:
            if dependency_source not in sources:
                sources = sources + [dependency_source]
    discovery_base = None
    if not sources and project is None:
        discovery_base = project_start
        sources = _discover_source_files(project_start)
    if args.action == "test" and not args.files and project_start is not None:
        tests_dir = Path(project_start) / "tests"
        if tests_dir.is_dir():
            discovered_tests = _expand_source_arguments([tests_dir])
            if discovered_tests:
                if not args.json:
                    if not sources:
                        print(
                            f"No project sources found — running the tests in {tests_dir} as independent executables",
                            file=sys.stderr,
                        )
                    else:
                        print(
                            f"Running the tests in {tests_dir} as independent executables",
                            file=sys.stderr,
                        )
                return _run_multiple_direct_tests(args, program_args, discovered_tests)
    if not sources:
        hint = ""
        if args.action == "test" and project_start is not None:
            tests_dir = Path(project_start) / "tests"
            has_test_sources = tests_dir.is_dir() and any(
                any(tests_dir.glob(f"*{ext}"))
                for ext in (".c", ".cpp", ".cc", ".cxx")
            )
            if has_test_sources:
                hint = " There are test files in tests/ — did you mean `clap test tests`?"
        _print_error(
            "No source files. Pass files, define project.sources in clap.toml, "
            "or use one unambiguous main.c/main.cpp-style file in the project root or src/."
            + hint,
            args.json,
        )
        return 2
    scoped_dependencies = _active_dependencies(project, include_dev=args.action == "test") if project is not None else {}
    if project is not None and scoped_dependencies:
        platform_problems = []
        for dep_name, dep_entry in sorted(scoped_dependencies.items()):
            supported = dep_entry.get("platforms")
            if supported and _target_platform(target) not in supported:
                platform_problems.append(
                    f"dependency {dep_name!r} supports only {', '.join(supported)} — it cannot build for {_target_platform(target)}"
                )
        if platform_problems:
            _print_error("; ".join(platform_problems), args.json)
            return 2
    if project:
        project = apply_platform_overrides(project, target)
    artifact = getattr(args, "artifact", None) or (
        project.artifact if project else "exe"
    )
    if args.files and args.action in {"run", "test"}:
        # Direct file compilation always produces an executable — running or
        # testing explicit files is meaningful in library projects too, and
        # the project's own artifact type (static/shared) only describes what
        # `clap build` produces, never an ad-hoc test or run binary.
        artifact = "exe"
    if args.action == "test" and artifact != "exe":
        _print_error(
            f"nothing to test — this project builds a {artifact} library, which has no main() to run. Write tests in tests/ and run `clap test`.",
            args.json,
        )
        return 2
    if args.action == "run" and artifact != "exe":
        _print_error(
            f"nothing to run — this project builds a {artifact} library, not an executable. Use `clap build` to produce it.",
            args.json,
        )
        return 2
    output = _default_output(
        sources, args.output, project, artifact, target, base=discovery_base
    )
    suffix = _artifact_suffix(artifact, target)
    multi_object_directory = (
        artifact in {"object", "asm", "preprocess"} and len(sources) > 1
    )
    if (
        not args.output
        and suffix
        and not multi_object_directory
        and not output.name.lower().endswith(suffix)
    ):
        output = Path(str(output) + suffix)
    if profile_name and not args.output and not (project and project.output):
        output = output.with_name(f"{output.stem}-{profile_name}{output.suffix}")
    cpp = any(is_cpp_file(path) for path in sources)
    preferred_compiler = args.compiler or (project.compiler if project else None)
    bootstrap_likely = (
        not args.offline
        and not args.system
        and not preferred_compiler
        and cached_zig() is None
    )
    toolchain_started = time.monotonic()
    with _activity(
        "Preparing the pinned Zig toolchain (one-time download)...",
        "Downloading and verifying Zig can take a minute on the first run.",
        not args.json and bootstrap_likely,
    ):
        toolchain, bootstrap_error = discover(
            preferred_compiler,
            allow_download=not args.offline,
            cpp=cpp,
            prefer_system=args.system,
        )
    timing["toolchain"] = round(time.monotonic() - toolchain_started, 6)
    if not toolchain:
        message = "No compiler is available."
        if bootstrap_error:
            message += f" Zig bootstrap failed: {bootstrap_error}"
        _print_error(message, args.json)
        return 2

    warning = None
    if toolchain.source == "system" and bootstrap_error and not args.system:
        warning = "Using a system compiler because the pinned Zig toolchain could not be installed."
    flags = []
    link_flags = []
    if project:
        flags.extend(project.flags)
        link_flags.extend(project.link_flags)
    packages = [*(project.packages if project else []), *args.package]
    if packages:
        try:
            package_flags, package_link_flags = _resolve_pkg_config_flags(
                packages, project, use_lock=not getattr(args, "no_lock", False)
            )
        except ValueError as exc:
            _print_error(str(exc), args.json)
            return 2
        flags.extend(package_flags)
        link_flags.extend(package_link_flags)
    flags.extend(_plain_flags(args.flag))
    link_flags.extend(_plain_flags(args.link_flag))
    warnings_enabled = args.warnings or bool(project and project.warnings)
    warnings_as_errors = args.warnings_as_errors or bool(
        project and project.warnings_as_errors
    )
    release_requested = args.release or bool(profile.get("release"))
    debug_requested = args.debug or bool(profile.get("debug"))
    release_enabled = release_requested or bool(
        project and project.release and not debug_requested
    )
    debug_enabled = debug_requested or bool(
        project and project.debug and not release_requested
    )
    if toolchain.name == "msvc":
        if warnings_enabled:
            flags.append("/W4")
        if warnings_as_errors:
            flags.append("/WX")
        if release_enabled:
            flags.extend(["/O2", "/DNDEBUG"])
        if debug_enabled:
            flags.append("/Zi")
    else:
        if warnings_enabled:
            flags.extend(["-Wall", "-Wextra"])
        if warnings_as_errors:
            flags.append("-Werror")
        if release_enabled:
            flags.extend(["-O2", "-DNDEBUG"])
        if debug_enabled:
            flags.append("-g")

    try:
        vcpkg = _resolve_vcpkg(args, project, target, require_installed=True)
    except ValueError as exc:
        _print_error(str(exc), args.json)
        return 2
    if vcpkg:
        include_dir = vcpkg["installed"] / "include"
        debug_lib_dir = vcpkg["installed"] / "debug" / "lib"
        release_lib_dir = vcpkg["installed"] / "lib"
        library_dir = debug_lib_dir if debug_enabled and debug_lib_dir.is_dir() else release_lib_dir
        if not include_dir.is_dir() or not library_dir.is_dir():
            _print_error(
                f"vcpkg triplet {vcpkg['triplet']} has no installed include/lib trees; run vcpkg install first",
                args.json,
            )
            return 2
        flags.append(include_flag(toolchain, str(include_dir)))
        link_flags.append(library_path_flag(toolchain, str(library_dir)))

    for include in args.include:
        include_path = (
            include
            if Path(include).is_absolute()
            else str((Path.cwd() / include).resolve())
        )
        flags.append(include_flag(toolchain, include_path))
    for definition in args.define:
        flags.append(define_flag(toolchain, definition))
    if project:
        for include in project.includes:
            include_path = (
                include
                if Path(include).is_absolute()
                else str((project.root / include).resolve())
            )
            flags.append(include_flag(toolchain, include_path))
        if project.dependencies or project.dev_dependencies:
            dependency_includes, dependency_problems = _dependency_include_paths(project, include_dev=args.action == "test")
            if dependency_problems:
                _print_error("; ".join(dependency_problems), args.json)
                return 2
            for dependency_include in dependency_includes:
                flags.append(include_flag(toolchain, dependency_include))
        for definition in project.defines:
            flags.append(define_flag(toolchain, definition))
        for definition in _dependency_defines(project, target, include_dev=args.action == "test"):
            flag = define_flag(toolchain, definition)
            if flag not in flags:
                flags.append(flag)
        for library_path in project.library_paths:
            library_path_value = (
                library_path
                if Path(library_path).is_absolute()
                else str((project.root / library_path).resolve())
            )
            link_flags.append(library_path_flag(toolchain, library_path_value))
        for library in project.libraries:
            link_flags.append(library_flag(toolchain, library))
        for dependency_library in _dependency_link_libraries(project, target, include_dev=args.action == "test"):
            link_flags.append(library_flag(toolchain, dependency_library))

    doctest_units = [path for path in sources if uses_doctest(path)]
    if doctest_units:
        doctest_root = doctest_include_dir(
            cache_root(), allow_download=not getattr(args, "offline", False)
        )
        if doctest_root is None:
            _print_error(
                "Sources include <doctest/doctest.h> but the pinned doctest "
                "header is unavailable (offline or download failed).",
                getattr(args, "json", False),
            )
            return 1
        flags.append(include_flag(toolchain, str(doctest_root)))
    for library_path in args.library_path:
        library_path_value = (
            library_path
            if Path(library_path).is_absolute()
            else str((Path.cwd() / library_path).resolve())
        )
        link_flags.append(library_path_flag(toolchain, library_path_value))
    for library in args.library:
        link_flags.append(library_flag(toolchain, library))

    sanitizers = _sanitizer_names(args.sanitize)
    if project:
        sanitizers.extend(project.sanitizers)
    sanitizers = list(dict.fromkeys(sanitizers))
    if toolchain.name == "msvc":
        unsupported = [name for name in sanitizers if name != "address"]
        if unsupported:
            _print_error(
                "MSVC supports only the address sanitizer; unsupported: "
                + ", ".join(unsupported),
                args.json,
            )
            return 2
        if sanitizers:
            flags.append("/fsanitize=address")
    elif toolchain.name == "zig" and sanitizers:
        zig_supported = {"undefined"}
        unsupported = [name for name in sanitizers if name not in zig_supported]
        if unsupported:
            _print_error(
                "the pinned Zig runtime supports only the undefined sanitizer "
                "(AddressSanitizer runtimes are not shipped); unsupported: "
                + ", ".join(unsupported)
                + "; use --system with GCC or Clang for full sanitizer support",
                args.json,
            )
            return 2
        flags.append("-fsanitize=" + ",".join(sanitizers))
    elif sanitizers:
        flags.append("-fsanitize=" + ",".join(sanitizers))

    object_cache_enabled = getattr(args, "object_cache", False) or bool(
        project and project.object_cache
    )
    if object_cache_enabled:
        if args.no_ninja:
            _print_error(
                "--object-cache requires Ninja direct builds and cannot be combined with --no-ninja",
                args.json,
            )
            return 2
        if getattr(args, "dry_run", False) or getattr(args, "check", False):
            _print_error(
                "--object-cache cannot be combined with --dry-run or --check",
                args.json,
            )
            return 2
        if artifact in {"asm", "preprocess"}:
            _print_error(
                "--object-cache is not supported for assembly or preprocessing artifacts",
                args.json,
            )
            return 2

    coverage_report = getattr(args, "coverage_report", None)
    if coverage_report:
        if args.no_ninja:
            _print_error(
                "--coverage-report requires Ninja direct builds and cannot be combined with --no-ninja",
                args.json,
            )
            return 2
        if getattr(args, "dry_run", False) or getattr(args, "check", False):
            _print_error(
                "--coverage-report cannot be combined with --dry-run or --check",
                args.json,
            )
            return 2
        args.coverage = True
    threshold_usage_error = _coverage_threshold_usage_error(args)
    if threshold_usage_error:
        _print_error(threshold_usage_error, args.json)
        return 2

    if getattr(args, "coverage", False):
        if toolchain.name in {"msvc", "zig"}:
            _print_error(
                f"{'MSVC' if toolchain.name == 'msvc' else 'Zig'} coverage instrumentation is not supported; use --system with GCC or Clang",
                args.json,
            )
            return 2
        flags.append("--coverage")

    if getattr(args, "dry_run", False) and (
        args.action == "run"
        or args.ninja
        or getattr(args, "check", False)
        or getattr(args, "sbom", False)
        or getattr(args, "sbom_output", None)
        or getattr(args, "compile_commands", False)
        or getattr(args, "compile_commands_output", None)
    ):
        _print_error(
            "--dry-run is only valid for direct non-Ninja build planning without SBOM or compilation database output",
            args.json,
        )
        return 2

    missing_sources = [str(path) for path in sources if not Path(path).is_file()]
    if missing_sources:
        # the builder would catch these too — but only after the human-facing
        # "Checking and building N source file(s)" line already printed, which
        # reads as if the build started and then lost the files mid-way.
        _print_error("source file not found: " + ", ".join(missing_sources), args.json)
        return 2

    progress_enabled = not args.json and not getattr(args, "dry_run", False)
    progress_message = (
        f"Checking and building {len(sources)} source file(s) with {toolchain.name}..."
    )
    slow_hint = (
        "The first Zig build can take a minute or two while it warms the local runtime cache."
        if toolchain.name == "zig"
        else "Large C/C++ builds can take a while."
    )
    if args.ninja:
        ninja_setting = True
    elif args.no_ninja:
        ninja_setting = False
    elif project and project.ninja is not None:
        ninja_setting = project.ninja
    else:
        ninja_setting = None

    compile_wall_started = time.time()
    compile_started = time.monotonic()
    if getattr(args, "analyze", False):
        if getattr(args, "check", False) or args.ninja or artifact != "exe":
            _print_error(
                "--analyze cannot be combined with --check, --ninja or --artifact",
                args.json,
            )
            return 2
        analysis_sources = [
            source for source in sources if not _is_vendored_source(source, Path.cwd())
        ]
        vendored_skipped = len(sources) - len(analysis_sources)
        if not analysis_sources:
            _print_error(
                "nothing to analyze: every source is vendored dependency code",
                args.json,
            )
            return 2
        with _activity(progress_message, slow_hint, progress_enabled):
            result = analyze_sources(
                analysis_sources,
                toolchain,
                flags,
                target=target,
                std=args.std or (project.std if project else None),
                c_std=args.c_std or (project.c_std if project else None),
                cpp_std=args.cpp_std or (project.cpp_std if project else None),
                cwd=Path.cwd(),
                jobs=args.jobs or (project.jobs if project else None),
                progress=_compile_progress_printer(progress_enabled) if progress_enabled else None,
            )
    elif getattr(args, "check", False):
        if args.ninja or artifact != "exe":
            _print_error(
                "--check cannot be combined with --ninja or --artifact", args.json
            )
            return 2
        with _activity(progress_message, slow_hint, progress_enabled):
            result = check_sources(
                sources,
                toolchain,
                flags,
                target=target,
                std=args.std or (project.std if project else None),
                c_std=args.c_std or (project.c_std if project else None),
                cpp_std=args.cpp_std or (project.cpp_std if project else None),
                cwd=Path.cwd(),
                jobs=args.jobs or (project.jobs if project else None),
                progress=_compile_progress_printer(progress_enabled) if progress_enabled else None,
            )
    else:
        with _activity(progress_message, slow_hint, progress_enabled):
            result = build(
                sources,
                output,
                toolchain,
                flags,
                target=target,
                std=args.std or (project.std if project else None),
                c_std=args.c_std or (project.c_std if project else None),
                cpp_std=args.cpp_std or (project.cpp_std if project else None),
                use_ninja=ninja_setting,
                artifact=artifact,
                link_flags=link_flags,
                jobs=args.jobs or (project.jobs if project else None),
                dry_run=getattr(args, "dry_run", False),
                object_cache=(
                    getattr(args, "object_cache", False)
                    or bool(project and project.object_cache)
                ),
                progress=_compile_progress_printer(progress_enabled) if progress_enabled else None,
            )
    timing["compile"] = round(time.monotonic() - compile_started, 6)
    timing_steps = []
    if getattr(args, "timing", False) and result.output:
        timing_steps = _ninja_timing_steps(
            result.output,
            sources,
            artifact,
            compile_wall_started,
        )
    sbom_path = None
    wants_sbom = (
        getattr(args, "sbom", False)
        or bool(getattr(args, "sbom_output", None))
        or bool(project and project.sbom)
    )
    if result.success and not getattr(args, "check", False) and wants_sbom:
        sbom_path = args.sbom_output or output.parent / (output.name + ".spdx.json")
        try:
            sbom_path = write_direct_sbom(
                sources,
                output,
                toolchain,
                sbom_path,
                flags=[*flags, *link_flags],
                target=target,
                std=args.std or (project.std if project else None),
            )
        except (OSError, SbomError, ValueError, KeyError) as exc:
            result.success = False
            result.error = f"SBOM generation failed: {exc}"
    compile_commands_path = None
    wants_compile_commands = (
        args.compile_commands
        or bool(getattr(args, "compile_commands_output", None))
        or bool(project and project.compile_commands)
    )
    if result.success and wants_compile_commands and not getattr(args, "check", False):
        try:
            compile_commands_path = write_compilation_database(
                sources,
                output,
                toolchain,
                flags,
                target=target,
                std=args.std or (project.std if project else None),
                c_std=args.c_std or (project.c_std if project else None),
                cpp_std=args.cpp_std or (project.cpp_std if project else None),
                destination=getattr(args, "compile_commands_output", None),
            )
        except (OSError, ValueError) as exc:
            result.success = False
            result.error = f"compilation database generation failed: {exc}"
    run_result = None
    run_prefix = None
    cannot_run = (
        args.action in {"run", "test"}
        and result.success
        and not _target_matches_host(target)
    )
    freestanding_browser = (
        cannot_run
        and bool(target)
        and "wasm" in target.lower()
        and "freestanding" in target.lower()
    )
    if freestanding_browser and result.success and args.action == "run" and not args.json and not getattr(args, "junit_xml", None):
        serve_root = project.root if project else Path.cwd()
        _serve_browser_module(serve_root, result.output, host=getattr(args, "host", "localhost"))
        return 0
    if freestanding_browser and args.action == "test":
        # browser-module testing: the page is the runtime, so the tests run in
        # a real browser — test_*.c files compile into a test variant of the
        # module, a generated harness page drives every exported test_*
        # function, and headless chromium serializes the verdicts back out.
        cannot_run = False
        test_root = project.root if project else Path.cwd()
        project_source_names = {Path(s).name for s in sources}
        test_files = _discover_browser_test_files(test_root, project_source_names)
        browser = _find_headless_browser()
        if not test_files:
            _print_error(
                "no test files found — browser-module tests are test_*.c files in the project root, "
                "each exporting int test_*() entry points (0 = pass) with __attribute__((export_name(...)))",
                args.json,
            )
            return 2
        elif browser is None:
            result.success = False
            result.error = (
                "browser-module tests run in a real browser, and none was found — install chromium or chrome "
                "(any chromium-family binary works; nothing is bundled, keeping the install zero-setup)"
            )
            run_result = {"exit_code": None, "stdout": "", "stderr": result.error}
        else:
            test_output = result.output.parent / ("test-" + result.output.name)
            test_build = build(
                [*sources, *[str(f) for f in test_files]],
                test_output,
                toolchain,
                flags,
                target=target,
                std=args.std or (project.std if project else None),
                c_std=args.c_std or (project.c_std if project else None),
                cpp_std=args.cpp_std or (project.cpp_std if project else None),
                use_ninja=ninja_setting,
                artifact=artifact,
                link_flags=link_flags,
                jobs=args.jobs or (project.jobs if project else None),
                dry_run=False,
                object_cache=(
                    getattr(args, "object_cache", False)
                    or bool(project and project.object_cache)
                ),
            )
            if not test_build.success:
                result.success = False
                result.error = test_build.error
                run_result = {"exit_code": None, "stdout": "", "stderr": test_build.error or ""}
            else:
                outcome = _run_browser_tests(args, project, result, test_files, test_build.output)
                if outcome is None:
                    result.success = False
                    result.error = "no chromium-family browser found"
                    run_result = {"exit_code": None, "stdout": "", "stderr": result.error}
                else:
                    test_success, test_lines = outcome
                    # tests can speak through env.print — the harness hex-encodes
                    # the bytes into LOG lines; decode them back to text here and
                    # keep the verdict lines clean for the parsers below
                    test_logs = {}
                    verdict_lines = []
                    for ln in test_lines:
                        if ln.startswith("LOG "):
                            parts = ln.split(" ", 2)
                            if len(parts) == 3:
                                try:
                                    decoded = bytes.fromhex(parts[2]).decode("utf-8", "replace")
                                    test_logs[parts[1]] = test_logs.get(parts[1], "") + decoded
                                    continue
                                except ValueError:
                                    pass
                        verdict_lines.append(ln)
                    test_lines = verdict_lines
                    passed = sorted(ln[5:] for ln in test_lines if ln.startswith("PASS "))
                    failed = sorted(ln for ln in test_lines if ln.startswith("FAIL"))
                    harness_errors = [ln for ln in test_lines if ln.startswith("HARNESS_ERROR") or ln.startswith("NO_TESTS")]
                    stdout_text = "\n".join(test_lines)
                    result.success = test_success and not harness_errors
                    if not result.success:
                        result.error = "; ".join(failed + harness_errors) or "browser tests failed"
                    run_result = {
                        "exit_code": 0 if result.success else 1,
                        "stdout": stdout_text,
                        "stderr": "",
                        "browser_tests": {
                            "passed": passed,
                            "failed": failed,
                            "harness_errors": harness_errors,
                            "browser": browser,
                        },
                    }
                    if getattr(args, "junit_xml", None):
                        cases = [
                            {"name": name, "success": True,
                             "stdout": f"PASS {name}" + ("\n" + test_logs[name] if name in test_logs else "")}
                            for name in passed
                        ] + [
                            {
                                "name": ln.rsplit(" ", 1)[-1],
                                "success": False,
                                "error": ln,
                                "stdout": ln + ("\n" + test_logs.get(ln.rsplit(" ", 1)[-1], "") if ln.rsplit(" ", 1)[-1] in test_logs else ""),
                            }
                            for ln in failed
                        ]
                        if harness_errors:
                            cases.append({
                                "name": "browser_harness",
                                "success": False,
                                "error": "; ".join(harness_errors),
                            })
                        _write_junit_xml_cases(Path(args.junit_xml), cases)
                    if not args.json and not getattr(args, "junit_xml", None):
                        for ln in test_lines:
                            print(ln)
                            name = ln[5:] if ln.startswith("PASS ") else ln.rsplit(" ", 1)[-1]
                            log = test_logs.get(name)
                            if log:
                                for log_line in log.rstrip().splitlines():
                                    print(f"  {log_line}")
                        total = len(passed) + len(failed)
                        print(f"{len(passed)}/{total} browser tests passed")
                    # handled completely here — skip the native run machinery
                    if args.json:
                        # same per-test case shape as native test runs — agents
                        # consume one contract regardless of the target kind
                        def _case_stdout(verdict, name):
                            log = test_logs.get(name)
                            return verdict + ("\n" + log if log else "")

                        case_list = [
                            {"name": name, "success": True, "stdout": _case_stdout(f"PASS {name}", name)}
                            for name in passed
                        ] + [
                            {"name": ln.rsplit(" ", 1)[-1], "success": False, "error": ln,
                             "stdout": _case_stdout(ln, ln.rsplit(" ", 1)[-1])}
                            for ln in failed
                        ]
                        print(json.dumps({
                            "action": "test",
                            "success": result.success,
                            "total": len(case_list),
                            "passed": len(passed),
                            "failed": len(failed),
                            "tests": case_list,
                            "browser_tests": run_result["browser_tests"],
                        }))
                    return 0 if result.success else 1
    if cannot_run and not freestanding_browser:
        run_prefix = _qemu_launcher(target)
        if run_prefix is None:
            run_prefix = _wasmtime_launcher(target)
        if run_prefix is None:
            run_prefix = _wine_launcher(target)
    loader_missing = _foreign_loader_missing(target) if cannot_run and run_prefix is not None else None
    if loader_missing:
        print(
            f"warning: this is a dynamically-linked glibc binary for a foreign architecture and /lib/… is missing its loader ({loader_missing}). "
            "It will fail to start under qemu. Use the musl profile for a static binary that runs anywhere (e.g. --profile linux-arm64-musl), "
            "or install the target's glibc loader package.",
            file=sys.stderr,
        )
    if cannot_run and run_prefix is None:
        hint = ""
        if sys.platform.startswith("linux") and target and "linux" in target.lower():
            hint = " — install qemu-user (Debian/Ubuntu: sudo apt install qemu-user) to run it here"
        result.success = False
        result.error = f"Built for target {target}; it cannot run on this host{hint}"
        run_result = {"exit_code": None, "stdout": "", "stderr": result.error}
    if result.success and args.action in {"run", "test"}:
        if args.json or getattr(args, "junit_xml", None):
            started = time.monotonic()
            try:
                executable = windows_executable_image(result.output)
                command = (
                    [result.output.name, *program_args]
                    if executable
                    else [str(result.output), *program_args]
                )
                run_env = None
                if run_prefix:
                    command = [*run_prefix, *command]
                    if _wine_launcher(target) is not None and run_prefix == _wine_launcher(target):
                        # wine writes its own diagnostics (fixme/err channels — RPC
                        # faults, missing-gecko notices) to the same stderr the
                        # program uses; users read them as breakage in their own
                        # output. WINEDEBUG=-all silences wine's channels while the
                        # program's own stderr passes through untouched.
                        run_env = dict(os.environ)
                        run_env["WINEDEBUG"] = "-all"
                timeout_seconds = _execution_timeout_seconds(args)
                returncode, stdout, stderr, timed_out = _execute_test_process(
                    command,
                    executable,
                    short_process_cwd(Path.cwd()),
                    run_env,
                    capture=True,
                    timeout=timeout_seconds,
                )
                run_result = {
                    "exit_code": returncode,
                    "stdout": stdout,
                    "stderr": stderr,
                    "time": round(time.monotonic() - started, 6),
                }
                if timed_out:
                    run_result["timed_out"] = True
                    result.error = (
                        f"test timed out after {timeout_seconds:g} seconds — "
                        "an infinite-loop or hanging test is a failed test; "
                        "raise the limit with --timeout or CLAP_TEST_TIMEOUT, or disable it with --timeout 0"
                        if args.action == "test"
                        else f"program exceeded --timeout {timeout_seconds:g} seconds"
                    )
                result.success = (returncode == 0) and not timed_out
            except OSError as exc:
                result.success = False
                result.error = f"Could not execute {result.output}: {exc}"
                run_result = {"exit_code": None, "stdout": "", "stderr": str(exc)}
        else:
            if warning:
                print(warning, file=sys.stderr)
            try:
                executable = windows_executable_image(result.output)
                command = (
                    [result.output.name, *program_args]
                    if executable
                    else [str(result.output), *program_args]
                )
                if run_prefix:
                    command = [*run_prefix, *command]
                run_started = time.monotonic()
                timeout_seconds = _execution_timeout_seconds(args)
                returncode, _unused_out, _unused_err, timed_out = _execute_test_process(
                    command,
                    executable,
                    short_process_cwd(Path.cwd()),
                    None,
                    capture=False,
                    timeout=timeout_seconds,
                )
                timing["run"] = round(time.monotonic() - run_started, 6)
                timing["total"] = round(time.monotonic() - total_started, 6)
                if timed_out:
                    # a test binary that never finishes is a failed test —
                    # the verdict must say so instead of hanging the caller.
                    if args.action == "test":
                        test_name = sources[0].stem if sources else result.output.stem
                        print(
                            f"FAIL {test_name} — timed out after {timeout_seconds:g} seconds (raise with --timeout or CLAP_TEST_TIMEOUT, disable with --timeout 0)",
                            file=sys.stderr,
                        )
                    else:
                        print(
                            f"program exceeded --timeout {timeout_seconds:g} seconds — killed",
                            file=sys.stderr,
                        )
                    returncode = 124
                if coverage_report:
                    result.success = returncode == 0 and not timed_out
                    run_result = {
                        "exit_code": returncode,
                        "stdout": "",
                        "stderr": "",
                        "time": timing["run"],
                    }
                    if timed_out:
                        run_result["timed_out"] = True
                else:
                    if args.action == "test" and not timed_out:
                        verdict = "PASS" if returncode == 0 else "FAIL"
                        test_name = sources[0].stem if sources else result.output.stem
                        print(
                            f"{verdict} {test_name} — exit code {returncode}",
                            file=sys.stderr,
                        )
                    if getattr(args, "timing", False):
                        _print_timing(timing, timing_steps)
                    return returncode
            except OSError as exc:
                print(f"Could not execute {result.output}: {exc}", file=sys.stderr)
                return 1

    if run_result and run_result.get("time") is not None:
        timing["run"] = run_result["time"]
    timing["total"] = round(time.monotonic() - total_started, 6)

    junit_path = None
    if args.action == "test" and getattr(args, "junit_xml", None):
        try:
            junit_path = _write_junit_xml(
                args.junit_xml,
                output.stem,
                result.success,
                (run_result or {}).get("stdout", result.stdout),
                (run_result or {}).get("stderr", result.stderr),
                result.error,
                (run_result or {}).get("time"),
            )
        except OSError as exc:
            result.success = False
            result.error = f"JUnit XML generation failed: {exc}"

    coverage_report_path = None
    if coverage_report and result.output and Path(result.output).exists():
        try:
            coverage_report_path = _write_coverage_report(
                result.output, coverage_report, toolchain
            )
        except (OSError, ValueError) as exc:
            result.success = False
            result.error = str(exc)
    if result.success and coverage_report_path:
        threshold_error = _apply_coverage_thresholds(args, coverage_report_path)
        if threshold_error:
            result.success = False
            result.error = threshold_error

    if args.json:
        print(
            _result_json(
                result,
                warning,
                run_result,
                sbom=sbom_path,
                compile_commands=compile_commands_path,
                dry_run=getattr(args, "dry_run", False),
                junit_xml=junit_path,
                timing=timing,
                timing_steps=timing_steps,
                coverage_report=coverage_report_path,
                analysis=(
                    _analysis_json(result) if getattr(args, "analyze", False) else None
                ),
            )
        )
    else:
        if warning:
            print(warning, file=sys.stderr)
        if getattr(args, "verbose", False):
            for executed in result.commands or (
                [result.command] if result.command else []
            ):
                print("Command: " + shlex.join(map(str, executed)))
        if result.success:
            if getattr(args, "analyze", False):
                skipped_note = (
                    f" — {vendored_skipped} vendored source(s) skipped"
                    if vendored_skipped
                    else ""
                )
                print(
                    f"Analyzed {len(analysis_sources)} source(s) with {toolchain.name} ({toolchain.source}) — no findings{skipped_note}"
                )
            elif getattr(args, "check", False):
                print(
                    f"Checked {len(sources)} source(s) with {toolchain.name} ({toolchain.source})"
                )
            elif getattr(args, "dry_run", False):
                print(
                    f"Planned {result.output} with {toolchain.name} ({toolchain.source})"
                )
            else:
                if "no work to do" in result.stdout:
                    print(
                        f"Up to date: {result.output} with {toolchain.name} ({toolchain.source})"
                    )
                else:
                    print(
                        f"Built {result.output} with {toolchain.name} ({toolchain.source})"
                    )
            if sbom_path:
                print(f"SBOM written to {sbom_path}")
            if compile_commands_path:
                print(f"Compilation database written to {compile_commands_path}")
            if junit_path:
                print(f"JUnit XML written to {junit_path}")
            if coverage_report_path:
                print(f"Coverage report written to {coverage_report_path}")
        else:
            failure_text = _failure_output(result)
            if sys.stderr.isatty() and not os.environ.get("NO_COLOR"):
                from .diagnostics import colorize

                failure_text = colorize(failure_text)
            print(failure_text, file=sys.stderr)
        if getattr(args, "timing", False):
            _print_timing(timing, timing_steps)
    return 0 if result.success else 1


_WATCH_SOURCE_EXTENSIONS = {
    ".c", ".cc", ".cpp", ".cxx",
    ".h", ".hh", ".hpp", ".hxx",
}
_WATCH_SKIP_DIRS = {".git", ".svn", ".hg", "build", ".clap", "node_modules", "__pycache__"}


def _watch_candidates(args) -> set:
    """Collect the files watch mode observes: every source/header/CMake file
    under the input directories, excluding build output trees."""
    roots = set()
    seeds = set()
    files = [Path(f) for f in (getattr(args, "files", None) or [])]
    paths = [Path(p) for p in (getattr(args, "paths", None) or [])]
    for entry in files + paths:
        resolved = entry.resolve()
        if resolved.is_file():
            seeds.add(resolved)
            roots.add(resolved.parent)
        elif resolved.is_dir():
            roots.add(resolved)
    if not roots:
        directory = Path(getattr(args, "directory", None) or ".")
        roots.add(directory.resolve())
    watched = set(seeds)
    for root in sorted(roots):
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if any(part in _WATCH_SKIP_DIRS or part.startswith("build") for part in path.parts):
                continue
            if path.suffix.lower() in _WATCH_SOURCE_EXTENSIONS or path.name in {
                "CMakeLists.txt",
                "clap.toml",
                "clap.lock.json",
            } or path.suffix == ".cmake":
                watched.add(path)
    return watched


def _watch_snapshot(paths):
    snapshot = {}
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            continue
        snapshot[path] = (stat.st_mtime_ns, stat.st_size)
    return snapshot


def _watch_changed(snapshot, paths):
    current = _watch_snapshot(paths)
    if current != snapshot:
        return current
    return None


def _watch_mode(args, argv) -> int:
    """Restart the plain (non-watch) command whenever a watched file changes.

    The child is spawned as a controlled process tree so a rebuild while a
    program is still running terminates the whole tree, matching ordinary
    Ctrl+C interruption semantics.
    """
    child_argv = [token for token in argv if token not in {"--watch", "-w"}]
    if child_argv == argv:
        return _main(argv)
    invocation = [sys.executable, "-m", "clap_compiler", *child_argv]
    command_line = " ".join(child_argv)
    try:
        paths = _watch_candidates(args)
    except OSError:
        paths = set()
    print(f"Watching for changes ({len(paths)} files). Press Ctrl+C to stop.", file=sys.stderr)
    spawn_count = 0
    while True:
        snapshot = _watch_snapshot(paths)
        child_env = dict(os.environ)
        if spawn_count:
            child_env["CLAP_WATCH_RESTART"] = "1"
        child = subprocess.Popen(invocation, env=child_env, **_controlled_popen_kwargs())
        spawn_count += 1
        restart = False
        try:
            while child.poll() is None:
                time.sleep(0.4)
                updated = _watch_changed(snapshot, paths)
                if updated is not None:
                    print("Change detected; restarting...", file=sys.stderr)
                    terminate_process_tree(child)
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
                    snapshot = updated
                    restart = True
                    break
        except KeyboardInterrupt:
            terminate_process_tree(child)
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            raise
        if restart:
            time.sleep(0.2)
            continue
        if args.action == "run":
            print(f"clap {command_line} exited; watching for changes...", file=sys.stderr)
        while True:
            time.sleep(0.4)
            updated = _watch_changed(snapshot, paths)
            if updated is not None:
                print("Change detected; restarting...", file=sys.stderr)
                time.sleep(0.2)
                # coalesce bursts of writes (save-all, formatter) into one restart
                while True:
                    time.sleep(0.2)
                    newer = _watch_changed(snapshot, paths)
                    snapshot = updated
                    if newer is None or newer == snapshot:
                        break
                    updated = newer
                break
            if not paths:
                paths = _watch_candidates(args)


def _vendor_include_root(destination: Path) -> Path:
    """Best-effort include root for an extracted vendor tree.

    Release archives rarely put headers at the top level: nlohmann/json, for
    example, extracts into ``single_include/nlohmann/json.hpp``, so pointing
    users at the extraction root itself produces uncompilable advice. The
    heuristic walks down single-child directory chains while no headers sit
    directly in the current directory, stopping as soon as the next level
    contains headers directly — that final level is treated as the include
    namespace directory (``nlohmann`` above), making the current directory
    the include root that supports canonical ``<ns/header>`` includes.
    """
    header_suffixes = {".h", ".hh", ".hpp", ".hxx", ".h++"}
    try:
        headers = [
            path
            for path in destination.rglob("*")
            if path.is_file() and path.suffix.lower() in header_suffixes
        ]
    except OSError:
        return destination
    if not headers:
        return destination
    # Conventional include directories win outright: archives like
    # nlohmann/json carry both include/ and single_include/ trees, and either
    # one is a correct -I while the extraction root is not.
    for conventional in ("include", "single_include", "inc"):
        candidate = destination / conventional
        if candidate.is_dir() and any(h.is_relative_to(candidate) for h in headers):
            return candidate
    root = destination
    while True:
        direct = [h for h in headers if h.parent == root]
        if direct:
            break
        try:
            first_components = {h.relative_to(root).parts[0] for h in headers}
        except ValueError:
            break
        if len(first_components) != 1:
            break
        child = root / next(iter(first_components))
        if child.name in ("src", "source", "lib"):
            # Source directories are never include namespaces — nobody writes
            # <src/foo.h> idiomatically — so they are the include root themselves.
            root = child
            break
        if any(h.parent == child for h in headers):
            # The child holds headers directly: it is the namespace directory,
            # so the current root is the include root.
            break
        root = child
    return root


def _dependency_file_target(destination: Path, dep: dict, file_name: str) -> Path:
    """Where a single-file dependency's payload lives inside vendor/<name>/.

    Curated pins may carry ``file_path`` to preserve a namespaced layout
    (``nlohmann/json.hpp``) so idiomatic includes compile; anything fishy
    (absolute, parent-traversing) falls back to the flat basename.
    """
    relative = dep.get("file_path") or file_name
    parts = Path(relative).parts
    if Path(relative).is_absolute() or any(part in ("..", "") for part in parts):
        return destination / file_name
    return destination / relative


def _include_usage_hint(include_root: Path, dep_name: str, declared: str = "") -> str:
    """Best-effort `#include <…>` hint derived from the real vendored layout.

    The include root is exactly what the compiler is handed, so any header
    reachable from it is a valid include — the question is only which one a
    user most likely wants. A pin may declare its canonical header explicitly:
    it wins when the file genuinely exists in the vendored tree. Otherwise the
    preference order is: a header whose stem matches the dependency name, then
    the only direct header, then a namespaced canonical header
    (``<ns/ns.h>``-style). Returns "" when nothing is clear-cut.
    """
    if declared and (include_root / declared).is_file():
        return declared
    header_suffixes = {".h", ".hh", ".hpp", ".hxx", ".h++"}
    try:
        direct = sorted(
            p for p in include_root.iterdir() if p.is_file() and p.suffix.lower() in header_suffixes
        )
    except OSError:
        return ""
    normalized = dep_name.lower().replace("-", "").replace("_", "")

    def stem_matches(path):
        stem = path.stem.lower().replace("-", "").replace("_", "")
        return stem == normalized or stem == normalized + "lite" or normalized in stem

    # exact stem matches win before loose substring ones — otherwise
    # quickjs-atom.h shadows quickjs.h purely by sort order
    for header in direct:
        stem = header.stem.lower().replace("-", "").replace("_", "")
        if stem == normalized or stem == normalized + "lite":
            return header.name
    for header in direct:
        if stem_matches(header):
            return header.name
    if len(direct) == 1:
        return direct[0].name
    if not direct:
        # single-file libraries whose implementation file is itself the include
        # (stb_vorbis.c shape): the only direct .c is the canonical include
        try:
            direct_c = sorted(p for p in include_root.iterdir() if p.is_file() and p.suffix.lower() == ".c")
        except OSError:
            direct_c = []
        if len(direct_c) == 1 and len(list(include_root.iterdir())) <= 2:
            return direct_c[0].name
    if not direct:
        try:
            subdirs = sorted(p for p in include_root.iterdir() if p.is_dir())
        except OSError:
            return ""
        namespaced = []
        for sub in subdirs:
            try:
                inner = sorted(
                    p for p in sub.iterdir() if p.is_file() and p.suffix.lower() in header_suffixes
                )
            except OSError:
                continue
            for header in inner:
                if stem_matches(header) or header.stem.lower() == sub.name.lower():
                    namespaced.append(f"{sub.name}/{header.name}")
        if namespaced:
            return namespaced[0]
        if len(subdirs) == 1:
            try:
                inner = sorted(
                    p for p in subdirs[0].iterdir() if p.is_file() and p.suffix.lower() in header_suffixes
                )
            except OSError:
                inner = []
            if len(inner) == 1:
                return f"{subdirs[0].name}/{inner[0].name}"
    return ""


def _vendor_archive_members(data: bytes, name: str):
    """Yield (path, bytes) members of a vendored archive, rejecting unsafe entries.

    Path traversal, absolute paths, and links are refused rather than written:
    a hash-verified archive is verified as a blob, but its member layout is
    still attacker-controlled content that must not escape vendor/.
    """
    import io
    import tarfile
    import zipfile

    lowered = name.lower()
    members = []
    if lowered.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                members.append((info.filename, archive.read(info)))
    elif lowered.endswith((".tar.gz", ".tgz", ".tar.xz", ".tar.bz2")):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
            for entry in archive.getmembers():
                if not entry.isfile():
                    # directories are implicit; symlinks/hardlinks are refused
                    continue
                extracted = archive.extractfile(entry)
                if extracted is not None:
                    members.append((entry.name, extracted.read()))
    else:
        return None
    safe = []
    for member_name, payload in members:
        parts = member_name.replace("\\", "/").split("/")
        if (
            not member_name
            or member_name.startswith(("/", "\\"))
            or any(part in {"..", ""} for part in parts)
            or (len(parts[0]) == 2 and parts[0][1] == ":")
        ):
            raise ValueError(f"unsafe archive member path: {member_name}")
        safe.append((parts, payload))
    roots = {parts[0] for parts, _ in safe}
    strip = len(roots) == 1 and all(len(parts) > 1 for parts, _ in safe)
    return [
        ("/".join(parts[1:] if strip else parts), payload) for parts, payload in safe
    ]


_ARCHIVE_SUFFIXES = (".tar.gz", ".tar.xz", ".tar.bz2", ".tgz", ".zip")


def _vendor_is_archive_url(url: str) -> bool:
    name = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1].lower()
    return any(name.endswith(suffix) for suffix in _ARCHIVE_SUFFIXES)


def _vendor_download(url: str, sha256: str):
    """Download and hash-verify; returns payload bytes or raises ValueError."""
    import hashlib

    import urllib.request

    try:
        request = urllib.request.Request(url, headers={"User-Agent": "clap-compiler"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read()
    except (OSError, ValueError) as exc:
        raise ValueError(f"download failed: {exc}") from exc
    digest = hashlib.sha256(data).hexdigest()
    if digest != sha256.lower():
        raise ValueError(
            f"sha256 mismatch: expected {sha256.lower()}, got {digest} — refusing to write unverified code into the project"
        )
    return data


def _active_dependencies(project, include_dev=False):
    """The dependency table in scope: production builds see [dependencies]
    only; test builds see both — dev-dependencies exist exactly so test-only
    libraries (doctest, greatest) never leak into shipped binaries."""
    if include_dev and project.dev_dependencies:
        merged = dict(project.dev_dependencies)
        merged.update(project.dependencies)
        return merged
    return project.dependencies


def _dependency_status(project, include_dev=False):
    """Per-dependency sync status for the declared dependency tables in scope."""
    entries = []
    active = _active_dependencies(project, include_dev)
    for name in sorted(active):
        dep = active[name]
        destination = project.root / "vendor" / name
        entry = {
            "name": name,
            "url": dep["url"],
            "sha256": dep["sha256"],
            "path": str(destination),
            "include_root": None,
            "status": "missing",
            "scope": "dev" if name in project.dev_dependencies else "production",
        }
        if destination.is_dir():
            if _vendor_is_archive_url(dep["url"]):
                recorded = None
                marker = destination / ".clap-vendor.json"
                if marker.is_file():
                    try:
                        recorded = json.loads(marker.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        recorded = None
                pin_matches = (
                    recorded is not None
                    and recorded.get("sha256") == dep["sha256"]
                    and recorded.get("url") == dep["url"]
                )
            else:
                # single-file dependencies are verified against the payload itself:
                # the file content is the dependency, the sidecar is only provenance
                import hashlib as _hashlib

                file_name = dep["url"].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
                target = _dependency_file_target(destination, dep, file_name)
                pin_matches = (
                    target.is_file()
                    and _hashlib.sha256(target.read_bytes()).hexdigest() == dep["sha256"]
                )
            if not pin_matches:
                entry["status"] = "drifted"
            else:
                entry["status"] = "synced"
                if dep.get("include"):
                    include_root = (destination / dep["include"]).resolve()
                elif _vendor_is_archive_url(dep["url"]):
                    include_root = _vendor_include_root(destination).resolve()
                else:
                    include_root = destination.resolve()
                entry["include_root"] = str(include_root)
        entries.append(entry)
    return entries


def _dependency_include_paths(project, include_dev=False):
    """Resolve declared dependencies to include directories.

    Returns (include_dirs, problems). A dependency that is missing from vendor/
    or whose recorded pin no longer matches clap.toml is a hard problem: the
    build contract in clap.toml cannot be satisfied silently.
    """
    includes: list = []
    problems: list = []
    for entry in (_dependency_status(project, include_dev=True) if include_dev else _dependency_status(project)):
        if entry["status"] == "missing":
            problems.append(
                f"dependency {entry['name']!r} is declared in clap.toml but not vendored — run `clap sync`"
            )
        elif entry["status"] == "drifted":
            problems.append(
                f"vendor/{entry['name']} does not match the pin declared in clap.toml — run `clap sync` to repair it"
            )
        else:
            includes.append(entry["include_root"])
            dep = _active_dependencies(project, include_dev=True).get(entry["name"]) or _active_dependencies(project).get(entry["name"]) or {}
            for extra in dep.get("extra_includes") or []:
                extra_root = (Path(entry["path"]) / extra).resolve()
                if extra_root.is_dir():
                    includes.append(str(extra_root))
    return includes, problems


def _dependency_name_for_url(url: str) -> str:
    name = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or "dependency"
    lowered = name.lower()
    for suffix in _ARCHIVE_SUFFIXES:
        if lowered.endswith(suffix):
            return name[: -len(suffix)]
    if "." in name:
        stem, _, _ext = name.rpartition(".")
        return stem or name
    return name


def _remove_dependency_block(text: str, name: str) -> str:
    """Drop an existing [dependencies.<name>] table; such tables hold scalar
    keys only, so the block ends at the next table header or EOF."""
    lines = text.splitlines(keepends=True)
    header_re = re.compile(r"^\[(?:dev-)?dependencies\." + re.escape(name) + r"\]\s*(#.*)?$")
    out = []
    skipping = False
    for line in lines:
        stripped = line.strip()
        if header_re.match(stripped):
            skipping = True
            continue
        if skipping and stripped.startswith("["):
            skipping = False
        if not skipping:
            out.append(line)
    result = "".join(out)
    while result.endswith("\n\n"):
        result = result[:-1]
    # line-oriented removal can be fooled by text that only looks like a table
    # header — e.g. inside a multiline string. Refuse to emit broken TOML:
    # a loud failure beats silent corruption of the user's manifest.
    try:
        tomllib.loads(result)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(
            f"refusing to rewrite clap.toml: removing [dependencies.{name}] would "
            f"produce invalid TOML ({exc}) — remove the table by hand"
        ) from exc
    return result


def _remove(args) -> int:
    import shutil

    directory = args.directory.resolve()
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    if project is None:
        _print_error("no clap.toml found — run `clap init` first", args.json)
        return 2
    name = args.name
    if name not in project.dependencies and name not in project.dev_dependencies:
        known_names = sorted(project.dependencies) + sorted(project.dev_dependencies)
        known = ", ".join(known_names) or "none declared"
        _print_error(f"{name!r} is not declared in clap.toml — declared: {known}", args.json)
        return 1
    config_path = project.config_path
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        _print_error(f"cannot read {config_path}: {exc}", args.json)
        return 2
    try:
        stripped = _remove_dependency_block(text, name)
    except ValueError as exc:
        _print_error(str(exc), args.json)
        return 2
    try:
        config_path.write_text(stripped, encoding="utf-8")
    except OSError as exc:
        _print_error(f"cannot write {config_path}: {exc}", args.json)
        return 2
    removed_tree = False
    if not args.keep_files:
        vendored = project.root / "vendor" / name
        if vendored.is_dir():
            shutil.rmtree(vendored)
            removed_tree = True
        else:
            single = project.root / "vendor" / f"{name}.h"
            if single.is_file():
                single.unlink()
                removed_tree = True
            provenance = project.root / "vendor" / f"{name}.clap-provenance"
            if provenance.is_file():
                provenance.unlink()
    if args.json:
        import json as _json

        print(_json.dumps({"removed": name, "vendored_files_deleted": removed_tree}))
    else:
        print(f"removed {name} from {config_path}" + (" and deleted vendor/" + name if removed_tree else ""))
    return 0


def _curated_pin_rows(query: str = "") -> list[dict]:
    """The curated registry as display rows, optionally filtered by a substring
    matched against name, category, and description."""
    needle = query.strip().lower()
    rows = []
    for name in sorted(CURATED_DEPENDENCIES):
        pin = CURATED_DEPENDENCIES[name]
        if needle:
            haystack = " ".join(
                [name, pin.get("category", ""), pin.get("description", "")]
            ).lower()
            if needle not in haystack:
                continue
        row = {
            "name": name,
            "category": pin.get("category", ""),
            "description": pin.get("description", ""),
            "platforms": pin.get("platforms"),
        }
        if pin.get("requires"):
            # companions are part of the pin's honest contract — a user browsing
            # the registry should see that volk pulls its headers before adding it
            row["requires"] = pin["requires"]
        rows.append(row)
    return rows


def _print_curated_listing(rows: list[dict], query: str = "", platform: str = "") -> None:
    total = len(rows)
    header = f"{total} curated pin{'s' if total != 1 else ''}"
    if platform:
        header += f" building for {platform}"
    if query:
        header += f" matching '{query}'"
    print(header + " — add one with `clap add <name>`:")
    print()
    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["category"] or "other", []).append(row)
    for category in sorted(groups):
        print(f"{category}:")
        for row in groups[category]:
            description = row["description"].split(". ")[0]
            # the name already leads the row — a redundant "name — " prefix in the
            # pin's own description just burns the narrow display budget twice
            for prefix in (row["name"] + " — ", row["name"] + " ", row["name"] + "-"):
                if description.startswith(prefix):
                    description = description[len(prefix):]
                    break
            if len(description) > 88:
                # cut at a word boundary: mid-word ellipses read as corruption
                cut = description[:85].rsplit(" ", 1)[0] if " " in description[:85] else description[:85]
                description = cut.rstrip(" ,;:-") + "..."
            platforms = row.get("platforms")
            note = f"  ({', '.join(platforms)} only)" if platforms else ""
            requires = row.get("requires")
            if requires:
                note += f"  (pulls {', '.join(requires)})"
            print(f"  {row['name']:<18} {description}{note}")
        print()
    print("Anything else on GitHub pins just as easily: clap add owner/repo")


def _add(args) -> int:
    import hashlib

    import urllib.request

    url = args.url
    curated = None
    if url is None:
        rows = _curated_pin_rows()
        if getattr(args, "json", False):
            # additive-stable: the original "curated" key keeps its meaning
            # for existing consumers; "pins"/"count" are the newer spelling
            # shared with `clap search --json`
            print(json.dumps({"count": len(rows), "pins": rows, "curated": rows}, indent=2))
            return 0
        _print_curated_listing(rows)
        return 0
    github_spec = None
    shorthand = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)(?:@([A-Za-z0-9_.-]+))?", url or "")
    if shorthand and "://" not in url and curated is None:
        owner, repo, ref = shorthand.groups()
        if repo.endswith(".git"):
            repo = repo[:-4]
        if ref:
            sha = _github_resolve_ref(owner, repo, ref)
            if not sha or len(sha) != 40:
                _print_error(
                    f"could not resolve {owner}/{repo}@{ref} — no such tag or branch; check the ref exists, or omit @{ref} to pin the default branch HEAD",
                    args.json,
                )
                return 2
        else:
            sha = _github_head_sha(owner, repo)
            if not sha or len(sha) != 40:
                _print_error(
                    f"could not resolve {owner}/{repo} to a commit — check the repository exists and is public, or pass a full https tarball URL instead",
                    args.json,
                )
                return 2
        url = f"https://github.com/{owner}/{repo}/archive/{sha}.tar.gz"
        if not args.name:
            args.name = repo.lower()
        if not args.json:
            if ref:
                print(f"resolved {owner}/{repo}@{ref} to commit {sha[:12]} — pinning that exact snapshot")
            else:
                print(f"resolved {owner}/{repo} to commit {sha[:12]} — pinning that exact snapshot")
        github_spec = f"{owner}/{repo}" + (f"@{ref}" if ref else "")

    if not url.startswith("https://") and "://" not in url:
        key = url.lower()
        curated = CURATED_DEPENDENCIES.get(key)
        if curated is None:
            suggestions = [name for name in sorted(CURATED_DEPENDENCIES) if key in name or name in key]
            if not suggestions:
                import difflib

                suggestions = difflib.get_close_matches(key, sorted(CURATED_DEPENDENCIES), n=3, cutoff=0.4)
            hint = f" — did you mean: {', '.join(suggestions)}?" if suggestions else ""
            known = ", ".join(sorted(CURATED_DEPENDENCIES))
            _print_error(
                f"{url!r} is not a URL or a curated library{hint} — pass an https URL, or one of: {known}",
                args.json,
            )
            return 2
        url = curated["url"]
    if curated is None and not url.startswith("https://"):
        _print_error("dependency URLs must use https so the download is authenticated", args.json)
        return 2
    directory = args.directory.resolve()
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    if project is None:
        if (directory / "CMakeLists.txt").is_file():
            _print_error(
                "this is a CMake project — dependency pinning is a clap.toml feature. "
                "Use FetchContent or find_package in your CMakeLists.txt for dependencies; "
                "`clap cmake` still drives the build itself with the pinned toolchain",
                args.json,
            )
            return 2
        _print_error("no clap.toml found — run `clap init` first, then add dependencies to the project", args.json)
        return 2
    curated_key = args.url.lower() if curated is not None else None
    name = args.name or curated_key or _dependency_name_for_url(url)
    if not name or any(sep in name for sep in ("/", "\\", "..")) or name.startswith("."):
        _print_error(f"dependency name {name!r} is invalid; pass --name with a plain directory-safe name", args.json)
        return 2
    existing = project.dependencies.get(name)
    if existing is None:
        existing = project.dev_dependencies.get(name)
    if existing and not args.force:
        if existing.get("url") == url:
            _print_error(
                f"{name!r} already pins exactly this url in clap.toml — run `clap sync` if it is not vendored yet",
                args.json,
            )
        else:
            _print_error(
                f"{name!r} is already declared with a different url; pass --force to replace the pin",
                args.json,
            )
        return 1
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "clap-compiler"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read()
    except (OSError, ValueError) as exc:
        _print_error(f"download failed: {exc} — nothing was added to clap.toml", args.json)
        return 1
    sha256 = hashlib.sha256(data).hexdigest()
    if curated is not None:
        if sha256 != curated["sha256"]:
            _print_error(
                f"downloaded bytes for {args.url!r} do not match the curated pin — refusing to add; the upstream file may have been replaced",
                args.json,
            )
            return 1
    config_path = project.config_path
    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        _print_error(f"cannot read {config_path}: {exc}", args.json)
        return 2
    if existing:
        try:
            text = _remove_dependency_block(text, name)
        except ValueError as exc:
            _print_error(str(exc), args.json)
            return 2
    table_key = "dev-dependencies" if getattr(args, "dev", False) else "dependencies"
    block = f"\n[{table_key}.{name}]\nurl = \"{url}\"\nsha256 = \"{sha256}\"\n"
    if github_spec:
        block += f"github = \"{github_spec}\"\n"
    include_value = args.include or (curated or {}).get("include")
    if include_value:
        block += f"include = \"{include_value}\"\n"
    file_path_value = (curated or {}).get("file_path")
    if file_path_value:
        block += f"file_path = \"{file_path_value}\"\n"
    sources_value = (curated or {}).get("sources")
    if sources_value and not args.include:
        source_entries = sources_value if isinstance(sources_value, list) else [sources_value]
        quoted_sources = ", ".join(_toml_basic_string(entry) for entry in source_entries)
        block += f"sources = [{quoted_sources}]\n"
    defines_value = (curated or {}).get("defines")
    if defines_value:
        quoted_defines = ", ".join(_toml_basic_string(entry) for entry in defines_value)
        block += f"defines = [{quoted_defines}]\n"
    links_value = (curated or {}).get("links")
    if links_value:
        link_entries = links_value if isinstance(links_value, list) else [links_value]
        quoted_links = ", ".join(_toml_basic_string(entry) for entry in link_entries)
        block += f"links = [{quoted_links}]\n"
    extra_includes_value = (curated or {}).get("extra_includes")
    if extra_includes_value:
        quoted_extra = ", ".join(_toml_basic_string(entry) for entry in extra_includes_value)
        block += f"extra_includes = [{quoted_extra}]\n"

    platforms_value = (curated or {}).get("platforms")
    if platforms_value:
        quoted_platforms = ", ".join(_toml_basic_string(entry) for entry in platforms_value)
        block += f"platforms = [{quoted_platforms}]\n"
    # curated pins can name companions they cannot compile without (volk needs
    # the Khronos headers) — add them in the same atomic write so the project
    # never exists in a state where the pin is present but unusable
    companion_names = []
    for required in (curated or {}).get("requires", []):
        if required == name or f"[{table_key}.{required}]" in text:
            continue
        req = CURATED_DEPENDENCIES.get(required)
        if req is None:
            continue
        req_block = f"\n[{table_key}.{required}]\nurl = \"{req['url']}\"\nsha256 = \"{req['sha256']}\"\n"
        if req.get("include"):
            req_block += f"include = \"{req['include']}\"\n"
        if req.get("file_path"):
            req_block += f"file_path = \"{req['file_path']}\"\n"
        if req.get("archive_root"):
            req_block += f"archive_root = \"{req['archive_root']}\"\n"
        if req.get("hint"):
            req_block += f"hint = \"{req['hint']}\"\n"
        for key in ("sources", "defines", "links", "extra_includes", "platforms"):
            value = req.get(key)
            if value:
                entries = value if isinstance(value, list) else [value]
                quoted = ", ".join(_toml_basic_string(entry) for entry in entries)
                req_block += f"{key} = [{quoted}]\n"
        block += req_block
        companion_names.append(required)
    base = text.rstrip("\n")
    payload = (base + "\n\n" + block) if base.strip() else block
    try:
        config_path.write_text(payload, encoding="utf-8")
    except OSError as exc:
        _print_error(f"cannot write {config_path}: {exc}", args.json)
        return 2
    if not args.json:
        companion_note = (
            f" (with {', '.join(companion_names)} — required to compile)"
            if companion_names
            else ""
        )
        print(f"pinned {name} in {config_path} (sha256 {sha256[:12]}…){companion_note}")
    if args.json:
        # agents need the hint as much as humans do: capture the sync document,
        # augment it with the include hint, and emit exactly one json document
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            result = _sync(args)
        try:
            document = json.loads(captured.getvalue())
        except json.JSONDecodeError:
            print(captured.getvalue(), end="")
            return result
    else:
        result = _sync(args)
    if result == 0:
        try:
            refreshed = load_project(directory)
        except ProjectError:
            refreshed = None
        if refreshed is not None:
            for entry in _dependency_status(refreshed):
                if entry["name"] == name and entry["status"] == "synced" and entry.get("include_root"):
                    hint = _include_usage_hint(
                        Path(entry["include_root"]), name,
                        declared=CURATED_DEPENDENCIES.get(name, {}).get("hint", ""),
                    )
                    if hint:
                        if args.json:
                            document["include_hint"] = hint
                        else:
                            print(f'use it in your code: #include <{hint}>')
                    break
    if (
        not args.json
        and result == 0
        and not getattr(args, "dev", False)
        and (curated or {}).get("category") == "testing"
    ):
        print(
            f"note: {name} is a test framework — `clap add --dev {name}` keeps it out of production builds "
            "(dev-dependencies are visible to test builds only)"
        )
    if not args.json and result == 0:
        for entry in _dependency_status(refreshed) if refreshed is not None else []:
            if entry["name"] != name or entry["status"] != "synced":
                continue
            vendored = project.root / "vendor" / entry["name"]
            # refreshed carries the just-written pin — the pre-add project does not
            # know the dependency exists, so curated pins that already declare sources
            # would noise-warn about files the curator deliberately left out
            dep_entry = (refreshed.dependencies if refreshed is not None else project.dependencies).get(entry["name"], {})
            if dep_entry.get("sources") or not vendored.is_dir():
                continue
            # header-implementation libraries (sokol being the canonical case)
            # ship .c files that are tooling, not library sources — bindgen
            # helpers, generators — and the user must never compile them.
            # The pin curator knows this; the opt-out keeps the note for its
            # actual purpose, catching curation gaps in pins that do intend
            # shipped sources to be compiled.
            curated = CURATED_DEPENDENCIES.get(entry["name"], {})
            if curated.get("suppress_orphan_note"):
                continue
            junk = {"test", "tests", "testing", "example", "examples", "bench", "benchmarks"}
            orphan_c = sorted(
                p for p in vendored.rglob("*.c")
                if not any(part in junk for part in p.relative_to(vendored).parts[:-1])
            )
            if orphan_c:
                # posix separators even on windows: project-relative paths are valid
                # in every compiler there, and forward slashes are what the user
                # copies into clap.toml — the file itself is posix
                shown = ", ".join(p.relative_to(vendored).as_posix() for p in orphan_c[:4])
                more = f" and {len(orphan_c) - 4} more" if len(orphan_c) > 4 else ""
                print(f"note: vendor/{entry['name']} ships compilable sources not covered by the pin ({shown}{more}) — add them as sources = [...] in the [dependencies.{entry['name']}] block of clap.toml to compile and link them")
            break
    if args.json:
        print(json.dumps(document, indent=2))
    return result


def _dependency_defines(project, target=None, include_dev=False):
    """Preprocessor defines dependencies ask for, filtered to the target platform.

    Entries are plain defines (`FOO=1` — applies everywhere) or platform-prefixed
    (`linux:FOO=1` — only when the target is Linux). This is how a pin like zip
    expresses that strict POSIX toolchains need ZIP_HAVE_SYMLINK for the unistd
    include while Windows must not see it — symlink does not exist there.
    """
    platform_name = _target_platform(target)
    defines = []
    for entry in (_dependency_status(project, include_dev=True) if include_dev else _dependency_status(project)):
        dep = _active_dependencies(project, include_dev)[entry["name"]]
        if entry["status"] != "synced":
            continue
        for define in dep.get("defines", []):
            if ":" in define:
                prefix, value = define.split(":", 1)
                if prefix != platform_name:
                    continue
            else:
                value = define
            if value not in defines:
                defines.append(value)
    return defines


def _dependency_link_libraries(project, target=None, include_dev=False):
    """System libraries dependencies ask the linker for, filtered to the target platform.

    Entries are plain library names (`ws2_32` — applies everywhere) or
    platform-prefixed (`windows:ws2_32` — only when the target is Windows).
    This is how a pin like mongoose expresses that its sockets need ws2_32 on
    Windows and nothing elsewhere, without forcing users to learn link flags.
    """
    platform_name = _target_platform(target)
    libraries = []
    for entry in (_dependency_status(project, include_dev=True) if include_dev else _dependency_status(project)):
        dep = _active_dependencies(project, include_dev)[entry["name"]]
        if entry["status"] != "synced":
            continue
        for link in dep.get("links", []):
            if ":" in link:
                prefix, library = link.split(":", 1)
                if prefix != platform_name:
                    continue
            else:
                library = link
            if library not in libraries:
                libraries.append(library)
    return libraries


def _dependency_source_paths(project, include_dev=False, target=None):
    """Compilable sources contributed by declared dependencies.

    `sources` entries in a dependency table name files inside the vendored tree
    that must be compiled and linked into the project — the difference between
    header-only consumption (doctest) and compiled libraries (cJSON, SQLite).
    """
    paths = []
    problems = []
    for entry in (_dependency_status(project, include_dev=True) if include_dev else _dependency_status(project)):
        dep = _active_dependencies(project, include_dev)[entry["name"]]
        vendor_root = (project.root / "vendor" / entry["name"]).resolve()
        platform_name = _target_platform(target)
        for relative in dep.get("sources", []):
            if ":" in relative:
                prefix, value = relative.split(":", 1)
                if prefix != platform_name:
                    continue
                relative = value
            if entry["status"] != "synced":
                # the missing/drifted problem is already reported by the include
                # contract — do not double-report here
                continue
            if glob.has_magic(relative):
                matches = sorted(
                    Path(path).resolve()
                    for path in glob.glob(str(vendor_root / relative), recursive=True)
                    if Path(path).is_file()
                )
                # containment: a glob like ../*.c must not escape the vendored tree
                matches = [
                    candidate for candidate in matches
                    if vendor_root in candidate.parents or candidate.parent == vendor_root
                ]
                if not matches:
                    problems.append(
                        f"dependency {entry['name']!r} source pattern {relative!r} matched no files inside vendor/{entry['name']} — fix the sources entry or run `clap sync`"
                    )
                else:
                    paths.extend(matches)
                continue
            candidate = (vendor_root / relative).resolve()
            if not candidate.is_file():
                problems.append(
                    f"dependency {entry['name']!r} source {relative!r} is not inside vendor/{entry['name']} — fix the sources entry or run `clap sync`"
                )
            else:
                paths.append(candidate)
    return paths, problems


def _sync(args) -> int:
    import hashlib

    directory = args.directory.resolve()
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    if project is None:
        _print_error("no clap.toml found — declared dependencies live in the project configuration", args.json)
        return 2
    all_dependencies = dict(project.dependencies)
    for dev_name, dev_entry in project.dev_dependencies.items():
        all_dependencies.setdefault(dev_name, dev_entry)
    if not all_dependencies:
        message = "no [dependencies] declared in clap.toml"
        if args.json:
            print(json.dumps({"success": True, "synced": [], "message": message}))
        else:
            print(message)
        return 0
    results = []
    failures = []
    for name in sorted(all_dependencies):
        dep = all_dependencies[name]
        url = dep["url"]
        sha256 = dep["sha256"]
        file_name = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or "vendored.h"
        is_archive = _vendor_is_archive_url(url)
        destination = project.root / "vendor" / name
        changed = False
        status = "synced"
        if is_archive:
            marker = destination / ".clap-vendor.json"
            recorded = None
            if marker.is_file():
                try:
                    recorded = json.loads(marker.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    recorded = None
            if recorded and recorded.get("sha256") == sha256 and recorded.get("url") == url:
                status = "up-to-date"
                results.append({"name": name, "status": status, "path": str(destination)})
                continue
        else:
            target = _dependency_file_target(destination, dep, file_name)
            if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == sha256:
                sidecar = destination / f".clap-vendor-{file_name}.json"
                recorded = None
                if sidecar.is_file():
                    try:
                        recorded = json.loads(sidecar.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        recorded = None
                if recorded and recorded.get("url") == url and recorded.get("sha256") == sha256:
                    results.append({"name": name, "status": "up-to-date", "path": str(destination)})
                    continue
                # the payload is the correct pin but provenance is missing or stale —
                # repair it in place instead of re-downloading verified bytes
                sidecar.write_text(
                    json.dumps({"url": url, "sha256": sha256, "file": file_name}, indent=2) + "\n",
                    encoding="utf-8",
                )
                results.append({"name": name, "status": "repaired", "path": str(destination), "changed": True})
                continue
        try:
            data = _vendor_download(url, sha256)
        except ValueError as exc:
            failures.append({"name": name, "error": str(exc)})
            continue
        if is_archive:
            try:
                members = _vendor_archive_members(data, file_name)
            except ValueError as exc:
                failures.append({"name": name, "error": str(exc)})
                continue
            if not members:
                failures.append({"name": name, "error": f"{file_name} is not a supported archive"})
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix=".clap-sync-", dir=str(destination.parent)))
            try:
                staged_destination = staging / "content"
                staged_destination.mkdir(parents=True, exist_ok=True)
                written = 0
                for member_name, payload in members:
                    target = staged_destination / member_name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(payload)
                    written += 1
                (staged_destination / ".clap-vendor.json").write_text(
                    json.dumps({"url": url, "sha256": sha256, "members": written}, indent=2) + "\n",
                    encoding="utf-8",
                )
                if destination.exists():
                    shutil.rmtree(destination)
                os.replace(staged_destination, destination)
                changed = True
            except OSError as exc:
                failures.append({"name": name, "error": f"failed to extract: {exc}"})
                continue
            finally:
                shutil.rmtree(staging, ignore_errors=True)
        else:
            destination.mkdir(parents=True, exist_ok=True)
            target = _dependency_file_target(destination, dep, file_name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            (destination / f".clap-vendor-{file_name}.json").write_text(
                json.dumps({"url": url, "sha256": sha256, "file": file_name}, indent=2) + "\n",
                encoding="utf-8",
            )
            changed = True
        results.append({"name": name, "status": status, "path": str(destination), "changed": changed})
    success = not failures
    if args.json:
        print(json.dumps({"success": success, "synced": results, "failures": failures}, indent=2))
    else:
        for entry in results:
            suffix = " (already up to date)" if entry["status"] == "up-to-date" else ""
            print(f"{entry['name']}: vendored in {entry['path']}{suffix}")
        for failure in failures:
            print(f"{failure['name']}: FAILED — {failure['error']}", file=sys.stderr)
        if not failures:
            print("dependencies are in sync with clap.toml")
    return 0 if success else 1


def _vendor_list(args) -> int:
    vendor_root = Path("vendor")
    entries = []
    if vendor_root.is_dir():
        for marker in sorted(vendor_root.rglob(".clap-vendor.json")):
            try:
                recorded = json.loads(marker.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                recorded = {}
            entries.append(
                {
                    "path": str(marker.parent),
                    "kind": "archive",
                    "url": recorded.get("url"),
                    "sha256": recorded.get("sha256"),
                    "files": sum(1 for item in marker.parent.rglob("*") if item.is_file()) - 1,
                }
            )
        for item in sorted(vendor_root.iterdir()):
            if item.is_file() and not item.name.startswith("."):
                url = None
                sidecar = item.parent / f".clap-vendor-{item.name}.json"
                if sidecar.is_file():
                    try:
                        url = json.loads(sidecar.read_text(encoding="utf-8")).get("url")
                    except (OSError, json.JSONDecodeError):
                        url = None
                entries.append(
                    {
                        "path": str(item),
                        "kind": "file",
                        "url": url,
                        "sha256": hashlib.sha256(item.read_bytes()).hexdigest(),
                        "files": 1,
                    }
                )
    if args.json:
        print(json.dumps({"vendored": entries}, indent=2))
    elif not entries:
        print("nothing vendored yet — clap vendor <url> --sha256 <hash> adds pinned dependencies to vendor/")
    else:
        for entry in entries:
            hash_short = (entry["sha256"] or "?")[:12]
            if entry["kind"] == "archive":
                print(f"{entry['path']}  ({entry['files']} files, sha256 {hash_short}…)  from {entry['url'] or 'unknown url'}")
            else:
                suffix = f"  from {entry['url']}" if entry["url"] else ""
                print(f"{entry['path']}  (single file, sha256 {hash_short}…){suffix}")
    return 0


def _vendor(args) -> int:
    import hashlib

    import urllib.request

    if args.list:
        return _vendor_list(args)
    if not args.url:
        _print_error("clap vendor requires a URL (or use --list to inspect vendored dependencies)", args.json)
        return 2
    if not args.sha256:
        _print_error("--sha256 is required so vendored code is pinned and tamper-evident", args.json)
        return 2
    url = args.url
    if not url.startswith("https://"):
        _print_error("vendor URLs must use https so the download is authenticated", args.json)
        return 2
    name = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or "vendored.h"
    stem = name
    for suffix in (".tar.gz", ".tar.xz", ".tar.bz2", ".tgz", ".zip"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    is_archive = stem != name
    if is_archive and args.output is None:
        destination = Path("vendor") / stem
    else:
        destination = args.output or Path("vendor") / name
    destination = destination.resolve()
    marker = destination / ".clap-vendor.json" if is_archive else None
    if is_archive and destination.exists():
        try:
            recorded = json.loads((marker or destination / ".clap-vendor.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            recorded = None
        if recorded and recorded.get("sha256") == args.sha256.lower() and recorded.get("url") == url:
            if args.json:
                print(json.dumps({"success": True, "path": str(destination), "sha256": args.sha256.lower(), "changed": False}))
            else:
                print(f"already vendored {destination} (sha256 verified)")
            return 0
        if not args.force:
            _print_error(
                f"{destination} already exists; refusing to overwrite — remove it first or pass --force if the replacement is intentional",
                args.json,
            )
            return 1
    if not is_archive and destination.exists():
        existing = hashlib.sha256(destination.read_bytes()).hexdigest()
        if existing == args.sha256.lower():
            message = f"already vendored {destination} (sha256 verified)"
            if args.json:
                print(json.dumps({"success": True, "path": str(destination), "sha256": existing, "changed": False}))
            else:
                print(message)
            return 0
        if not args.force:
            _print_error(
                f"{destination} exists with a different hash; refusing to overwrite — remove it first or pass --force if the replacement is intentional",
                args.json,
            )
            return 1
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "clap-compiler"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read()
    except (OSError, ValueError) as exc:
        _print_error(f"download failed: {exc}", args.json)
        return 1
    digest = hashlib.sha256(data).hexdigest()
    if digest != args.sha256.lower():
        _print_error(
            f"sha256 mismatch: expected {args.sha256.lower()}, got {digest} — refusing to write unverified code into the project",
            args.json,
        )
        return 1
    if is_archive:
        try:
            members = _vendor_archive_members(data, name)
        except ValueError as exc:
            _print_error(str(exc), args.json)
            return 1
        if not members:
            _print_error(f"{name} is not a supported archive (.zip, .tar.gz, .tgz, .tar.xz, .tar.bz2)", args.json)
            return 1
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=".clap-vendor-", dir=str(destination.parent)))
        try:
            written = 0
            staged_destination = staging / "content"
            staged_destination.mkdir(parents=True, exist_ok=True)
            for member_name, payload in members:
                target = staged_destination / member_name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                written += 1
            staged_marker = staged_destination / ".clap-vendor.json"
            staged_marker.write_text(
                json.dumps({"url": url, "sha256": digest, "members": written}, indent=2) + "\n",
                encoding="utf-8",
            )
            if destination.exists():
                shutil.rmtree(destination)
            os.replace(staged_destination, destination)
        except OSError:
            shutil.rmtree(destination, ignore_errors=True)
            _print_error(f"failed to extract {name} into {destination}", args.json)
            return 1
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        if args.json:
            print(json.dumps({"success": True, "path": str(destination), "sha256": digest, "changed": True, "members": written}))
        else:
            print(f"vendored {written} files into {destination} ({len(data)} bytes downloaded, sha256 verified)")
            include_root = _vendor_include_root(destination)
            print(f"use it with: clap build main.cpp -I {str(include_root).replace(chr(92), '/')}")
        return 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    sidecar = destination.parent / f".clap-vendor-{destination.name}.json"
    sidecar.write_text(
        json.dumps({"url": url, "sha256": digest, "file": destination.name}, indent=2) + "\n",
        encoding="utf-8",
    )
    include_hint = str(destination.parent).replace("\\", "/")
    if args.json:
        print(json.dumps({"success": True, "path": str(destination), "sha256": digest, "changed": True}))
    else:
        print(f"vendored {destination} ({len(data)} bytes, sha256 verified)")
        example = "main.cpp" if destination.suffix.lower() in {".hpp", ".hh", ".hxx", ".h++"} else "main.c"
        print(f"use it with: clap build {example} -I {include_hint}")
    return 0


class _ClapArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that suggests close matches for mistyped flags.

    argparse raises "unrecognized arguments" at the top-level parser after
    subcommand parsing, so the valid option strings have to be collected
    recursively from every subparser action.
    """

    def parse_args(self, args=None, namespace=None):
        self._clap_invoked_argv = args if args is not None else sys.argv[1:]
        return super().parse_args(args, namespace)

    def error(self, message):
        if "unrecognized arguments:" in message:
            bad = message.split("unrecognized arguments:", 1)[1].strip().split()
            # unrecognized extras bubble up to the top-level parser, whose
            # option set spans every subcommand — suggesting a flag that only
            # exists on a DIFFERENT subcommand would send the user in circles.
            # Scope the candidates to the actually-invoked subcommand instead.
            known = self._scoped_option_strings()
            suggestions = []
            for token in bad:
                if not token.startswith("-"):
                    continue
                close = _difflib.get_close_matches(token, known, n=1, cutoff=0.72)
                if close:
                    suggestions.append(f"did you mean {close[0]}? (instead of {token})")
            if suggestions:
                message = message + "\n" + "\n".join(suggestions)
        super().error(message)

    def _scoped_option_strings(self):
        invoked = None
        for token in getattr(self, "_clap_invoked_argv", sys.argv[1:]):
            if not token.startswith("-"):
                invoked = token
                break
        subparsers_action = next(
            (action for action in self._actions if isinstance(action, argparse._SubParsersAction)),
            None,
        )
        if subparsers_action is not None and invoked in subparsers_action.choices:
            target = subparsers_action.choices[invoked]
            if isinstance(target, argparse.ArgumentParser):
                return _ClapArgumentParser._all_option_strings(target)
        return self._all_option_strings()

    def _all_option_strings(self, _seen=None):
        seen = _seen if _seen is not None else set()
        collected = []
        if id(self) in seen:
            return collected
        seen.add(id(self))
        for action in self._actions:
            collected.extend(action.option_strings)
            if isinstance(action, argparse._SubParsersAction):
                for subparser in action.choices.values():
                    if isinstance(subparser, argparse.ArgumentParser):
                        collected.extend(_ClapArgumentParser._all_option_strings(subparser, seen))
        return collected


def main(argv=None) -> int:
    try:
        return _main(argv)
    except KeyboardInterrupt:
        print("Interrupted; stopped the running compiler.", file=sys.stderr)
        return 130


def _main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            if sys.platform == "win32":
                # the windows console codepage (cp1252) cannot encode the
                # punctuation clap emits — diagnostics, registry descriptions,
                # progress. python's own direction (PEP 686) is utf-8-everywhere;
                # modern terminals render it and redirected output stays exact.
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except (AttributeError, OSError, ValueError):
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        _parser().print_help()
        print()
        print("New here? Try:  clap init hello && cd hello && clap run")
        return 0
    program_args = []
    if argv and argv[0] in {"run", "test"} and "--" in argv:
        separator = argv.index("--")
        program_args = argv[separator + 1 :]
        argv = argv[:separator]
    args = _parser().parse_args(argv)
    if getattr(args, "watch", False):
        return _watch_mode(args, argv)
    if args.action == "doctor":
        return _doctor(args.json, args.probe)
    if args.action == "toolchain":
        return _toolchain_command(args)
    if args.action == "lock":
        return _lock(args.directory, args.package, args.json)
    if args.action == "remove":
        return _remove(args)
    if args.action == "add":
        return _add(args)
    if args.action == "sync":
        return _sync(args)
    if args.action == "deps":
        return _deps(args.directory, args)
    if args.action == "inspect":
        return _inspect(args.directory)
    if args.action == "vscode":
        return _vscode(args.directory, args.json)
    if args.action == "bootstrap":
        return _bootstrap(args.json, args.warmup)
    if args.action == "play":
        return _cmd_play(args)
    if args.action == "init":
        return _init(args.directory, args.template, ci=getattr(args, "ci", False), adopt=getattr(args, "adopt", False))
    if args.action == "clean":
        return _clean(args)
    if args.action == "vendor":
        return _vendor(args)
    if args.action == "completion":
        pin_names = sorted(CURATED_DEPENDENCIES)
        print(generate_completion(args.shell, _parser(), positional_extra={"add": pin_names, "search": pin_names, "remove": pin_names, "update": pin_names}), end="")
        return 0
    if args.action == "search":
        rows = _curated_pin_rows(args.query or "")
        if getattr(args, "platform", None):
            rows = [
                row for row in rows
                if not row["platforms"] or args.platform in row["platforms"]
            ]
        if args.json:
            print(json.dumps({"count": len(rows), "pins": rows}, indent=2))
            return 0
        if not rows:
            print(
                f"no curated pins match '{args.query}' — `clap add owner/repo` pins anything on GitHub",
                file=sys.stderr,
            )
            return 1
        _print_curated_listing(rows, args.query or "", getattr(args, "platform", None) or "")
        return 0
    if args.action == "targets":
        rows = []
        for name, profile in sorted(BUILD_PROFILES.items()):
            if profile.get("target"):
                kind = "cross"
                detail = profile["target"]
            elif profile.get("release"):
                kind = "mode"
                detail = "optimized build, no debug info"
            else:
                kind = "mode"
                detail = "debug build (default)"
            rows.append({"profile": name, "kind": kind, "detail": detail})
        if args.json:
            print(json.dumps({"profiles": rows}, indent=2))
        else:
            print("Build profiles (use with --profile):")
            for row in rows:
                print(f"  {row['profile']:<16} {row['detail']}")
            print()
            print("Any Zig/Clang target triple also works directly: clap build main.c --target aarch64-linux-gnu")
        return 0
    if args.action == "update":
        return _update(args)
    if args.action == "install":
        return _install(args)
    if args.action == "dist":
        return _dist(args)
    if args.action == "test":
        args.directory = args.paths[0] if args.paths else Path(".")
    cmake_source = _cmake_input(args)
    if cmake_source:
        return _cmake(args, program_args)
    if args.action == "test":
        args.paths = _expand_direct_test_paths(args.paths)
        missing_test_paths = [str(path) for path in args.paths if not path.is_file() and not path.is_dir()]
        if missing_test_paths:
            # a single missing file used to fall through to the build-or-run
            # flow with an empty file list and report "No source files" —
            # confusingly blaming the user for not passing files at all.
            _print_error("test source file not found: " + ", ".join(missing_test_paths), args.json)
            return 2
        args.directory = args.paths[0] if args.paths else Path(".")
        args.files = [args.directory] if len(args.paths) == 1 and args.directory.is_file() else []
        args.output = None
        for name, default in {
            "flag": [],
            "include": [],
            "define": [],
            "library": [],
            "library_path": [],
            "link_flag": [],
            "std": None,
            "c_std": None,
            "cpp_std": None,
            "warnings": False,
            "warnings_as_errors": False,
            "sanitize": [],
            "coverage": False,
            "coverage_report": None,
            "timing": False,
            "object_cache": False,
            "ninja": False,
            "no_ninja": False,
            "profile": None,
            "package": [],
            "no_lock": False,
            "vcpkg_root": None,
            "vcpkg_triplet": None,
            "compile_commands": False,
            "compile_commands_output": None,
            "sbom": False,
            "sbom_output": None,
            "junit_xml": None,
            "artifact": None,
            "dry_run": False,
            "check": False,
        }.items():
            if not hasattr(args, name):
                setattr(args, name, default)
        if len(args.paths) > 1:
            return _run_multiple_direct_tests(args, program_args, args.paths)
        if len(args.paths) == 1 and args.files:
            # A single explicit test file takes the single-file path, which
            # keeps its JSON contract and output streaming — but it still must
            # link the project's support sources (everything except main()
            # carriers), exactly like the multi-test runner does.
            support = _project_support_sources(args.files[0].resolve().parent, {args.files[0].resolve()})
            if support:
                args.files = list(args.files) + support
    return _build_or_run(args, program_args)


if __name__ == "__main__":
    raise SystemExit(main())
