import argparse
import copy
import difflib as _difflib
import glob
import hashlib
import contextlib
import io
import json
import math
import os
import platform
import re
from dataclasses import replace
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
from pathlib import Path, PurePosixPath
from typing import Optional

from . import __version__
from .builder import (
    _base_command,
    analyze as analyze_sources,
    build,
    check as check_sources,
    define_flag,
    include_flag,
    is_cpp_file,
    library_flag,
    library_path_flag,
    ninja_build_dir,
    write_compilation_database,
    SOURCE_SUFFIXES,
)
from .cmake_backend import build_cmake, find_cmake, find_ctest, find_ninja, test_cmake
from .completion import generate_completion
from .object_cache import _sha256_file, max_cache_bytes
from .doctest_dev import doctest_include_dir, uses_doctest
from .processes import (
    _controlled_popen_kwargs,
    run_captured,
    short_process_cwd,
    terminate_process_tree,
    windows_executable_image,
)
from .project import ProjectError, _source_glob, _target_platform, apply_platform_overrides, load_project, materialize_targets, order_targets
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

def __getattr__(name):
    """lazy access to the template payload data: 600KB of arcade/game/browser
    literals live in template_data so importing cli does not construct them on
    every invocation. any attribute missing here is looked up there once, then
    cached into this module's namespace."""
    if name.startswith(("WASM_", "GAME_TEMPLATE", "RAYLIB_TEMPLATE", "IMGUI_TEMPLATE", "OPENGL_TEMPLATE", "ARCADE_", "HALL_", "_BROWSER_TEST")):
        from . import template_data
        try:
            value = getattr(template_data, name)
        except AttributeError:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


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
    "double-conversion": {
        "url": "https://github.com/google/double-conversion/archive/refs/tags/v3.3.0.tar.gz",
        "category": "cli and utilities",
        "sha256": "04ec44461850abbf33824da84978043b22554896b552c5fd11a9c5ae4b4d296e",
        "sources": ["double-conversion/bignum.cc", "double-conversion/bignum-dtoa.cc", "double-conversion/cached-powers.cc", "double-conversion/double-to-string.cc", "double-conversion/fast-dtoa.cc", "double-conversion/fixed-dtoa.cc", "double-conversion/string-to-double.cc", "double-conversion/strtod.cc"],
        "include": "",
        "description": "double-conversion — Google's exact binary-decimal floating-point conversion library for C++ (the V8/SpiderMonkey strtod), verified by a StringToDouble/DoubleToString roundtrip through the pinned sources (v3.3.0)",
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
    "lz4": {
        "url": "https://github.com/lz4/lz4/archive/refs/tags/v1.10.0.tar.gz",
        "category": "serialization",
        "sha256": "537512904744b35e232912055ccf8ec66d768639ff3abe5788d90d792ec5f48b",
        "sources": ["lib/lz4.c", "lib/lz4hc.c", "lib/lz4frame.c", "lib/xxhash.c"],
        "include": "lib",
        "description": "lz4 — extremely fast compression in C; the frame API roundtrip was verified byte-identical through the pinned sources (v1.10.0)",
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


# Recursive builds parse fresh command lines but share one option tree.
# The parser keeps diagnostic state, so never reuse it across threads or
# independent calls to main(). Standalone introspection still gets a copy.
_parser_scope = threading.local()


def _parser() -> argparse.ArgumentParser:
    current = getattr(_parser_scope, "parser", None)
    if current is not None:
        return current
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
                type=_timeout_value,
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
        command.add_argument(
            "--features",
            default="",
            metavar="LIST",
            help="comma-separated optional features to enable — units gated with "
            "per-file feature = compile only then, and ENABLE_<FEATURE> rides the compile line",
        )
        command.add_argument(
            "--only",
            metavar="NAME",
            help="multi-target projects only: build or run just the [[targets]] entry named NAME "
            "(default: build compiles every target; run/test need exactly one)",
        )
        command.add_argument("-o", "--output", type=Path)
        command.add_argument("--compiler", help="compiler executable or name")
        command.add_argument(
            "--offline", action="store_true", help="never download a toolchain"
        )
        command.add_argument(
            "--system", action="store_true", help="prefer an installed system compiler"
        )
        command.add_argument(
            "--serial",
            action="store_true",
            help="build multi-target projects one target at a time instead of scheduling independent targets in parallel",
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
            "--lto",
            nargs="?",
            const="thin",
            choices=["thin", "full"],
            help="link-time optimization: thin (default) or full — objects carry bitcode and the linker optimizes across translation units",
        )
        command.add_argument(
            "--profile",
            action="append",
            choices=sorted(BUILD_PROFILES),
            help="build preset: debug, release, or a documented cross target; repeat for a multi-target matrix build",
        )
        command.add_argument(
            "--unity",
            nargs="?",
            const=8,
            type=int,
            metavar="N",
            help="unity build: batch N translation units per generated unity source (default 8) — fewer compiler invocations, shared header parsing",
        )
        command.add_argument(
            "--pch",
            metavar="HEADER",
            help="precompile HEADER once and force-include it in every compile edge — the heavy prologue parsed once instead of per translation unit",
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
        "--features",
        default="",
        metavar="LIST",
        help="comma-separated optional features to enable for the test build",
    )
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
        type=_timeout_value,
        default=None,
        metavar="SECONDS",
        help="per-test limit in seconds (direct default 300, CTest keeps its own default; "
        "0 disables the CLAP limit; overrides CLAP_TEST_TIMEOUT)",
    )
    test.add_argument(
        "-k",
        "--filter",
        dest="test_filter",
        metavar="PATTERN",
        help="run test files or CTest tests whose names contain PATTERN (literal, case-sensitive substring)",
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
    embed = sub.add_parser(
        "embed", help="embed binary assets as C arrays — zero-setup assets for wasm and games"
    )
    embed.add_argument("files", nargs="+", type=Path)
    embed.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="where to write the generated .c/.h pair (default: next to the asset)",
    )
    embed.add_argument(
        "--name",
        default=None,
        help="override the C symbol prefix (default: derived from the file name)",
    )
    embed.add_argument("--json", action="store_true", help="emit machine-readable output")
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
        choices=["c", "cpp", "mixed", "library", "multi", "cmake", "cmake-library", "test", "doctest", "greatest", "game", "raylib-game", "imgui-app", "opengl-app", "wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban", "wasm-qix", "wasm-centipede"],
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
    init.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing clap.toml — the adoption iteration loop: re-translate after upgrading clap without losing generated build-tree artifacts",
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
    add.add_argument("--git", action="store_true", help="treat the argument as a git dependency: a clap project cloned into the cache and built in place, instead of a vendored archive")
    add.add_argument("--ref", help="git ref to pin (tag, branch, or commit) — with --git; defaults to the remote's current HEAD commit")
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
    install_cmd.add_argument("--only", default=None, help="install only this executable or library target")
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
    if hasattr(_parser_scope, "parser"):
        _parser_scope.parser = parser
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


def _read_ninja_log(log: Path) -> bytes:
    try:
        return log.read_bytes()
    except OSError:
        return b""


def _ninja_timing_steps(output: Path, sources, artifact: str, log: Path, before: bytes):
    # The log records file mtimes, not invocation times. Timestamp units and
    # epochs vary by host, and a no-op build can immediately follow a real one.
    current = _read_ninja_log(log)
    if current.startswith(before):
        rows = current[len(before):].splitlines()
    else:
        # Ninja occasionally compacts old records instead of appending.
        old = set(before.splitlines())
        rows = (row for row in current.splitlines() if row not in old)
    build_dir = log.parent
    output_resolved = output.resolve()
    steps = []
    for row in rows:
        line = row.decode("utf-8", errors="replace")
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 5:
            continue
        try:
            start_ms, end_ms, _ = map(int, fields[:3])
        except ValueError:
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
        object_match = re.search(r"(?:^|[/\\])obj[/\\](\d+)-[^/\\]+$", target_name)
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


def _timeout_value(value):
    message = f"expected a finite number of seconds, got {value!r}"
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(message) from exc
    if not math.isfinite(seconds):
        raise argparse.ArgumentTypeError(message)
    return seconds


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
            check=False,
        )
    except OSError as exc:
        raise ValueError(f"pkg-config could not be executed: {exc}") from exc
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(
            f"pkg-config package not found or invalid: {package}"
            + (f" ({detail})" if detail else "")
        )
    # pkgconf can escape the individual bytes of a UTF-8 path. Preserve
    # those bytes until shlex removes the intervening backslashes.
    errors = "surrogateescape" if option in {"--cflags", "--libs"} else "replace"
    return completed.stdout.decode("utf-8", errors=errors)


def _pkg_config_words(package, option):
    words = shlex.split(_pkg_config_output(package, option))
    return [
        word.encode("utf-8", errors="surrogateescape").decode("utf-8", errors="replace")
        for word in words
    ]


def _pkg_config_flags(packages):
    compile_flags = []
    linker_flags = []
    for package in packages:
        compile_flags.extend(_pkg_config_words(package, "--cflags"))
        linker_flags.extend(_pkg_config_words(package, "--libs"))
    return compile_flags, linker_flags


def _package_lock_path(project) -> Optional[Path]:
    return project.root / "clap.lock.json" if project else None


def _read_package_lock(lock_path: Path):
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid dependency lock {lock_path}: {exc}") from exc
    if (
        not isinstance(data, dict)
        or data.get("schema_version") != 1
        or not isinstance(data.get("packages"), dict)
    ):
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
            "cflags": _pkg_config_words(package, "--cflags"),
            "libs": _pkg_config_words(package, "--libs"),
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


def _positional_glob(path: Path):
    """Treat existing paths as literals, including the directory before a glob."""
    raw = str(path)
    if not glob.has_magic(raw) or path.exists():
        return None
    for parent in path.parents:
        if parent.is_dir():
            return str(Path(glob.escape(str(parent))) / path.relative_to(parent))
    return raw


def _expand_source_arguments(values):
    """Expand glob patterns and directories in positional source arguments.

    Directories expand recursively to their source files, skipping hidden
    directories and common noise trees (build output, vendored code) that
    would otherwise be swept into the link.
    """
    noise_dirs = {"build", "vendor", ".git", "node_modules", "__pycache__"}
    # the non-product conviction is the same truth the adoption scan holds:
    # a unit under test/, example/ or cmake/ is a harness or a probe, never
    # the product — and a blind tree expansion that sweeps it in links the
    # harness's own main() against the user's (datasketches' catch_runner).
    noise_dirs |= {"test", "tests", "testing", "example", "examples", "sample", "samples", "benchmark", "benchmarks", "cmake"}
    expanded = []
    for value in values or []:
        path = Path(value)
        pattern = _positional_glob(path)
        if pattern is not None:
            matches = sorted(
                Path(match)
                for match in glob.iglob(pattern, recursive=True)
                if _is_source_file(Path(match))
            )
            expanded.extend(matches if matches else [path])
            continue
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
        # A manifest output is a stem unless it already has the artifact
        # suffix. Explicit -o names above and multi-file directories stay exact.
        output = project.output
        suffix = _artifact_suffix(artifact, target)
        directory = artifact in {"object", "asm", "preprocess"} and len(sources) > 1
        if suffix and not directory and not output.name.lower().endswith(suffix):
            return Path(str(output) + suffix)
        return output
    windows = _windows_for_target(target)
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
        elif _darwin_for_target(target):
            suffix = ".dylib"
        else:
            suffix = ".so"
    else:
        wasm = bool(target and "wasm" in target.lower())
        suffix = ".wasm" if wasm else (".exe" if windows else "")
    return (base / (stem + suffix)).resolve()


def _windows_for_target(target):
    """an explicit target triple decides platform-ness; only a native build
    (no target) inherits the host. keying off os.name first makes every
    cross-compile on a windows host produce .exe-suffixed linux binaries —
    the failure windows validation caught in dist."""
    if target:
        return "windows" in target.lower()
    return os.name == "nt"


def _darwin_for_target(target):
    if target:
        return "darwin" in target.lower() or "apple" in target.lower() or "macos" in target.lower()
    return sys.platform == "darwin"




def _per_file_flags(project) -> dict:
    """Resolve [per-file] override tables into a build-input mapping: keys are
    project-relative in the toml (portable, reviewable) and absolute for the
    builder's edge lookup. Overrides naming files the project does not compile
    are typos the build should not silently ignore — but sources are globbed,
    so membership is only checked when the key matches nothing at build time;
    the builder simply never looks the key up then. Here the resolution is
    purely mechanical."""
    if project is None or not getattr(project, "per_file", None):
        return {}
    resolved = {}
    for rel, table in project.per_file.items():
        resolved[(project.root / rel).resolve()] = list(table.get("flags", []))
    return resolved



def _pch_path(args, project):
    """Resolve the precompiled header: --pch beats config. The path is
    project-relative in the toml and absolute for the builder, matching how
    every other project input crosses the cli boundary."""
    cli_value = getattr(args, "pch", None)
    value = cli_value if cli_value is not None else (project.pch if project else None)
    if not value:
        return None
    candidate = Path(value)
    if not candidate.is_absolute():
        base = project.root if project else Path.cwd()
        candidate = base / candidate
    if not candidate.is_file():
        raise ProjectError(f"precompiled header not found: {value}")
    return candidate.resolve()


def _unity_batch_size(args, project) -> int:
    """Resolve the unity batch size: CLI beats config, true means the cmake-
    style default of eight translation units per batch — large enough to
    amortize header parsing, small enough that one edited file does not
    recompile the whole project."""
    cli_value = getattr(args, "unity", None)
    value = cli_value if cli_value is not None else (project.unity if project else None)
    if value is None or value is False:
        return 0
    if value is True:
        return 8
    return value


def _artifact_suffix(artifact, target):
    windows = _windows_for_target(target)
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
        if _darwin_for_target(target):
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


def _browser_test_cases(passed, failed, harness_errors, logs):
    """Use one set of verdicts for the JSON and JUnit reports."""

    def case(name, verdict, success):
        log = logs.get(name)
        entry = {
            "name": name,
            "success": success,
            "stdout": verdict + ("\n" + log if log else ""),
        }
        if not success:
            entry["error"] = verdict
        return entry

    cases = [case(name, f"PASS {name}", True) for name in passed]
    cases.extend(case(line.rsplit(" ", 1)[-1], line, False) for line in failed)
    if harness_errors:
        cases.append(case("browser_harness", "; ".join(harness_errors), False))
    return cases


def _run_browser_tests(args, project, result, test_sources, module_path):
    """Compile a browser-module test variant, drive it in headless chromium,
    collect the verdicts the harness POSTs back.


    Returns (success, human_lines, json_payload) or None when the path cannot
    run at all (no browser) — the caller then keeps the honest guidance error.
    """
    from .template_data import (_BROWSER_TEST_HTML)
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
    from .template_data import (WASM_ASTEROIDS_GAME_C, WASM_ASTEROIDS_INDEX_HTML, WASM_ASTEROIDS_TEST_C, WASM_BOULDER_GAME_C, WASM_BOULDER_INDEX_HTML, WASM_BOULDER_TEST_C, WASM_BREAKOUT_GAME_C, WASM_BREAKOUT_INDEX_HTML, WASM_BREAKOUT_TEST_C, WASM_CENTIPEDE_GAME_C, WASM_CENTIPEDE_INDEX_HTML, WASM_CENTIPEDE_TEST_C, WASM_CROSSING_GAME_C, WASM_CROSSING_INDEX_HTML, WASM_CROSSING_TEST_C, WASM_DUNGEON_GAME_C, WASM_DUNGEON_INDEX_HTML, WASM_DUNGEON_TEST_C, WASM_INVADERS_GAME_C, WASM_INVADERS_INDEX_HTML, WASM_INVADERS_TEST_C, WASM_LANDER_GAME_C, WASM_LANDER_INDEX_HTML, WASM_LANDER_TEST_C, WASM_LIGHTCYCLE_GAME_C, WASM_LIGHTCYCLE_INDEX_HTML, WASM_LIGHTCYCLE_TEST_C, WASM_MAZE_GAME_C, WASM_MAZE_INDEX_HTML, WASM_MAZE_TEST_C, WASM_MISSILE_GAME_C, WASM_MISSILE_INDEX_HTML, WASM_MISSILE_TEST_C, WASM_PLASMA_GAME_C, WASM_PLASMA_INDEX_HTML, WASM_PLASMA_TEST_C, WASM_PLATFORM_GAME_C, WASM_PLATFORM_INDEX_HTML, WASM_PLATFORM_TEST_C, WASM_PONG_GAME_C, WASM_PONG_INDEX_HTML, WASM_PONG_TEST_C, WASM_QIX_GAME_C, WASM_QIX_INDEX_HTML, WASM_QIX_TEST_C, WASM_RACER_GAME_C, WASM_RACER_INDEX_HTML, WASM_RACER_TEST_C, WASM_SHMUP_GAME_C, WASM_SHMUP_INDEX_HTML, WASM_SHMUP_TEST_C, WASM_SIMON_GAME_C, WASM_SIMON_INDEX_HTML, WASM_SIMON_TEST_C, WASM_SOKOBAN_GAME_C, WASM_SOKOBAN_INDEX_HTML, WASM_SOKOBAN_TEST_C, WASM_SYNTH_GAME_C, WASM_SYNTH_INDEX_HTML, WASM_SYNTH_TEST_C, WASM_TEMPLATE_GAME_C, WASM_TEMPLATE_INDEX_HTML, WASM_TEMPLATE_README, WASM_TEMPLATE_TEST_C, WASM_TETRIS_GAME_C, WASM_TETRIS_INDEX_HTML, WASM_TETRIS_README, WASM_TETRIS_TEST_C)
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
    if template == "wasm-qix":
        return (WASM_QIX_GAME_C, WASM_QIX_TEST_C, WASM_QIX_INDEX_HTML, WASM_QIX_README), "qix.wasm", '"qix-best"'
    if template == "wasm-centipede":
        return (WASM_CENTIPEDE_GAME_C, WASM_CENTIPEDE_TEST_C, WASM_CENTIPEDE_INDEX_HTML, WASM_CENTIPEDE_README), "centipede.wasm", '"centipede-best"'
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
    "qix": "wasm-qix",
    "centipede": "wasm-centipede",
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

WASM_MACHINE_LESSONS["qix"] = (
    "you own what you enclose — every other machine is about position, qix is about territory: the playfield is owned or unowned and you change it by drawing. the line you draw is the only time you are mortal — risk is not a stat, it is a duration. scoring is a flood fill: close the line, flood from the qix, and every cell it cannot reach is yours — the fill IS the judge. the enemy is the anti-fill, opposition by existence. and the rule of 1981 holds in one byte per cell: never cross your own line."
)

WASM_MACHINE_LESSONS["centipede"] = (
    "the enemy is a data structure — the centipede is a sequence, not an object: ten segments sharing a direction, and cutting the middle does not kill it, it makes two organisms, because a sequence cut in half is two sequences. the grid is a read-write medium — mushrooms are health, cover and terrain in one byte, both sides editing. descent is the level clock — time is not a timer, it is geometry. and splitting is the difficulty curve: a hit is progress locally and escalation globally."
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
    if project is not None and project.adopted_with:
        # extraction improves release over release; a manifest written by an
        # older clap may miss what the current one recovers. the stamp makes
        # the staleness visible instead of silently debugging old output.
        data["adoption"] = {
            "adopted_with": project.adopted_with,
            "current": __version__,
            "stale": project.adopted_with != __version__,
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
        adoption = data.get("adoption")
        if adoption:
            if adoption["stale"]:
                print(
                    f"adopted with: clap {adoption['adopted_with']} (current {adoption['current']}"
                    " — extraction has improved; consider re-running `clap init --adopt`)"
                )
            else:
                print(f"adopted with: clap {adoption['adopted_with']} (current)")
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
                live_cflags = _pkg_config_words(package, "--cflags")
                live_libs = _pkg_config_words(package, "--libs")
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
            if entry.get("kind") in {"path", "git"}:
                label = "path" if entry["kind"] == "path" else "git"
                print(f"  {entry['name']}: {entry['status']}{scope} ({label}: {entry['path']})")
                if entry["status"] != "synced":
                    if entry["kind"] == "git":
                        print("    action: run `clap sync`")
                    else:
                        print("    action: restore the dependency tree or fix the path in clap.toml")
            else:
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
        targets = []
        if project is not None:
            # Build expands targets before merging platform sources: each
            # target may replace the source list and choose a different OS.
            if project.targets:
                targets = [
                    apply_platform_overrides(candidate, candidate.target)
                    for candidate in materialize_targets(project)
                ]
            project = apply_platform_overrides(project, project.target)
    except ProjectError as exc:
        _print_error(str(exc), True)
        return 2
    sources = project.sources if project else _discover_source_files(directory)
    cpp = any(is_cpp_file(path) for path in sources) or any(
        is_cpp_file(path) for candidate in targets for path in candidate.sources
    )
    preferred_compiler = project.compiler if project else None
    toolchain, bootstrap_error = discover(
        preferred_compiler,
        allow_download=False,
        cpp=cpp,
        prefer_system=False,
    )
    artifact = project.artifact if project else "exe"
    target = project.target if project else None
    output = (
        str(_default_output(sources, None, project, artifact, target, base=directory))
        if sources and not targets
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
            "configure": [
                {"input": entry["input"], "output": entry["output"], "vars": entry.get("vars", {})}
                for entry in (project.configure if project else [])
            ],
            "checks": [
                {key: value for key, value in check.items() if value not in (None, [], {})}
                for check in (project.checks if project else [])
            ],
            "packages": project.packages if project else [],
            "vcpkg_root": project.vcpkg_root if project else None,
            "vcpkg_triplet": project.vcpkg_triplet if project else None,
            "object_cache": project.object_cache if project else False,
            "platform_overrides": {
                platform: {
                    key: sorted(map(str, values)) if isinstance(values, set) else list(map(str, values))
                    for key, values in override.items()
                }
                for platform, override in (project.platform_overrides.items() if project else [])
            },
            "generate": [
                {
                    "output": str(entry["output"]),
                    "command": entry["command"],
                    "inputs": [str(dep) for dep in entry.get("inputs", [])],
                }
                for entry in (project.generate if project else [])
            ],
            # agents read inspect to understand the project before acting —
            # an inspect blind to the dependency tables sends them rebuilding
            # what sync already knows. same shape `clap deps --json` reports.
            "dependencies": _dependency_status(project, include_dev=True) if project else [],
            "profiles": sorted(BUILD_PROFILES),
            "targets": [
                {
                    "name": candidate.name,
                    "artifact": candidate.artifact,
                    "sources": [str(path) for path in candidate.sources],
                    "output": str(_default_output(
                        candidate.sources, None, candidate, candidate.artifact, candidate.target
                    )),
                }
                for candidate in targets
            ],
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


def _vscode_tasks(project=None):
    tasks = [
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
    if project is not None and project.targets:
        for target in project.targets:
            name = target.get("name")
            if not name:
                continue
            tasks.append(
                {
                    "label": f"CLAP: Build {name}",
                    "type": "process",
                    "command": "clap",
                    "args": ["build", "--only", name],
                    "problemMatcher": "$gcc",
                }
            )
            if target.get("artifact", project.artifact) == "exe":
                tasks.append(
                    {
                        "label": f"CLAP: Run {name}",
                        "type": "process",
                        "command": "clap",
                        "args": ["run", "--only", name],
                        "problemMatcher": "$gcc",
                    }
                )
    return tasks


def _merge_vscode_tasks(existing, project=None):
    data = dict(existing)
    tasks = data.get("tasks", [])
    if not isinstance(tasks, list):
        raise ValueError("cannot safely merge tasks.json with non-list tasks")
    labels = {task["label"] for task in _vscode_tasks(project)}
    merged = [
        task
        for task in tasks
        if not (isinstance(task, dict) and task.get("label") in labels)
    ]
    merged.extend(_vscode_tasks(project))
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


def _merge_vscode_launch(existing, project=None, root=None):
    generated = _vscode_launch_configurations(project, root)
    if not generated["configurations"]:
        return existing or {}
    if not existing:
        return generated
    configs = existing.get("configurations")
    if not isinstance(configs, list):
        raise ValueError("cannot safely merge launch.json with non-list configurations")
    # Refresh the executable and debugger wiring, not the user's arguments,
    # environment, working directory or adapter-specific options.
    managed = {"name", "type", "request", "program", "preLaunchTask", "MIMode", "miDebuggerPath"}
    by_name = {entry["name"]: entry for entry in generated["configurations"]}
    updated = set()
    merged = []
    for entry in configs:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            raise ValueError("cannot safely merge launch.json with an invalid configuration")
        replacement = by_name.get(entry["name"])
        if replacement is None:
            merged.append(entry)
        elif entry["name"] in updated:
            raise ValueError(f"cannot safely merge duplicate launch.json entries for {entry['name']}")
        else:
            updated.add(entry["name"])
            replacement.update({k: v for k, v in entry.items() if k not in managed})
    merged.extend(generated["configurations"])
    existing = dict(existing)
    existing["configurations"] = merged
    existing["version"] = existing.get("version", "0.2.0")
    return existing


def _vscode_launch_configurations(project=None, root=None):
    """Point each native debugger at the same output as its build task."""
    root = project.root if project else (root or Path.cwd())
    programs = []
    candidates = materialize_targets(project) if project else [None]
    for candidate in candidates:
        target = candidate.target if candidate else None
        if candidate and (candidate.artifact != "exe" or not _target_matches_host(target)):
            continue
        sources = candidate.sources if candidate else _discover_source_files(root)
        if not sources:
            continue
        output = _default_output(sources, None, candidate, "exe", target, base=root)
        suffix = _artifact_suffix("exe", target)
        if suffix and not output.name.lower().endswith(suffix):
            output = Path(str(output) + suffix)
        try:
            relative = Path(os.path.relpath(output, root)).as_posix()
            program = "${workspaceFolder}/" + relative
        except ValueError:  # an explicit output on another Windows drive
            program = str(output)
        name = candidate.name if candidate else sources[0].stem
        task = f"CLAP: Build {name}" if project and project.targets else "CLAP: Build"
        programs.append((name, program, task))

    configurations = []
    def _entries(engine, extra, label):
        out = []
        for target_name, program_path, task in programs:
            name = f"CLAP: Debug {target_name} ({label})" if len(programs) > 1 else f"CLAP: Debug ({label})"
            entry = {
                "name": name,
                "type": engine,
                "request": "launch",
                "program": program_path,
                "args": [],
                "stopAtEntry": False,
                "cwd": "${workspaceFolder}",
                "environment": [],
                "preLaunchTask": task,
            }
            entry.update(extra)
            out.append(entry)
        return out
    if os.name == "nt":
        configurations.extend(_entries("cppvsdbg", {"console": "integratedTerminal"}, "cppvsdbg"))
    else:
        for debugger in ("gdb", "lldb"):
            path = shutil.which(debugger)
            if path:
                configurations.extend(_entries(
                    "cppdbg",
                    {"externalConsole": False, "MIMode": debugger, "miDebuggerPath": path},
                    debugger,
                ))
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
        project = load_project(root) if (root / "clap.toml").is_file() else None
        documents = {
            "tasks": _merge_vscode_tasks(_read_json_object(paths["tasks"]), project),
            "launch": _merge_vscode_launch(_read_json_object(paths["launch"]), project, root),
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
    except ProjectError as exc:
        _print_error(str(exc), use_json)
        return 2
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
                    "tasks": [task["label"] for task in _vscode_tasks(project)],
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

# cmake target prefixes that name a project, not a system library — the
# repositories that provision them through multi-library composition.
_EXTERNAL_DEPENDENCY_REPOS = {
    "absl_": ("abseil-cpp", "https://github.com/abseil/abseil-cpp"),
}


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




WASM_INVADERS_README = '# invaders — built with clap\n\nSpace invaders in freestanding WebAssembly: the alien grid moves as one organism, shields erode pixel by pixel under fire from both directions, and the cannon holds one bullet at a time — input, rules and rendering are all C. The browser only copies the framebuffer, reports keys, and beeps.\n\n```\nclap build   # produces invaders.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows or WASD steer the cannon, Space fires, P pauses, Enter restarts. On touch: drag steers, a tap fires. A connected gamepad works too — d-pad or stick, either face button fires. Until you press a key the machine plays itself — attract mode — and your first key takes over for good.\n\nThe interesting parts, if you are reading the source: the grid\'s speed is a function of how few aliens remain (the original made acceleration a hardware side effect; here it is simply the design), the shields are destructible data rather than sprites, the four-note bass loop accelerates on the same alien count as the grid itself (the tone import — one oscillator per step, the loop is data in C), and the attract autopilot is deliberately imperfect — it is a demo, not a solver.\n'




WASM_ASTEROIDS_README = '# asteroids — built with clap\n\nAsteroids in freestanding WebAssembly: the vector machine of the arcade. The ship is a triangle of bresenham strokes, rocks are irregular polygon loops, and the world is a torus — fly off the right edge, arrive from the left. Inertia is the game: thrust adds velocity along the heading, velocity never dies on its own, and every shot is a bet placed seconds ahead. Input, rules and rendering are all C; the browser only copies the framebuffer, reports keys, and beeps.\n\n```\nclap build   # produces asteroids.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows or WASD rotate and thrust, Space fires, P pauses, Enter restarts. On touch: drag rotates, a tap fires, a held drag upward burns. A connected gamepad works too. Until you press a key the machine plays itself — attract mode — and your first key takes over for good.\n\nThe interesting parts, if you are reading the source: angles are binary radians (0–255 around the circle, so wraparound is free), the sine table is a quarter wave mirrored four ways, rock shapes are radius perturbations seeded per rock so the shape is the data, large rocks split into medium into small exactly like 1979, and the heartbeat is the tension curve of the cabinet: two alternating low pulses through the tone import, the interval collapsing as the field thins.\n'




WASM_SYNTH_README = '# synth — built with clap\n\nA synthesizer in freestanding WebAssembly: the seventh machine of the arcade, and the proof that the tone contract is open. The other machines play their own music; this one is the instrument itself. The bottom letter row is a piano — a s d f g h j k are the white keys, w e t y u the black ones — and every press is a `tone()` of exactly that pitch. Above the keyboard, the ribbon: a scrolling history of everything played, pitch vertical, time horizontal, the instrument remembering its own voice.\n\n```\nclap build   # produces synth.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows shift the octave two up and two down. On touch, tap the piano keys directly — the shell maps the tap back through the same keyboard geometry the game draws and injects the keycode, so the game never knows the difference; the top corners shift octave. On a gamepad the shoulder buttons shift octaves and the face buttons play a power chord, which is exactly as musical as a gamepad gets.\n\nThe interesting parts, if you are reading the source: equal temperament without floats is twelve ratios and a shift — the octave part of the frequency exponent is a bare bit shift, and inside one octave the twelve semitone ratios are integer constants times 1024, worst error under a hertz. Until you touch it the machine plays itself: attract mode is a random walk on a pentatonic ladder, and a random walk on a pentatonic ladder cannot hit a wrong note — which is why wind chimes are tuned the way they are. Polyphony is free: the shell spawns one oscillator per tone() call, and chords are just overlapping decays.\n'




WASM_SIMON_README = '# simon — built with clap\n\nSimon in freestanding WebAssembly: the memory machine of 1978, and the game the tone contract was always heading for. Four pads, four pitches — the machine plays a growing sequence and you repeat it. Every pad is a `tone()` of its own frequency; the sequence is data; memory is the game. Input, rules and rendering are all C; the browser only copies the framebuffer, reports keys, and sounds the oscillators.\n\n```\nclap build   # produces simon.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nQ W A S are the four pads in the toy\'s own square layout. On touch, tap the pads directly — the shell repeats the game\'s own ring geometry and injects the keycode, so the game never knows the difference; a tap outside the ring restarts. On a gamepad the four face buttons are the four pads in the same diamond. Enter restarts after a mistake.\n\nThe interesting parts, if you are reading the source: the four pitches are the first four pentatonic steps above C4 because this family speaks pentatonic; the error voice is a three-note descending slide, the anti-arpeggio. The show phase shortens as the sequence grows — the machine speeds up exactly like the toy, pressure rising with your own memory. The ring is drawn in polar coordinates — the one machine where angle and radius are the honest shape. And attract mode is the machine playing against itself perfectly, because simon is the one arcade game where the attract IS the gameplay: the machine\'s memory is perfect, yours is not.\n'




WASM_MAZE_README = '# maze — built with clap\n\nThe chase machine in freestanding WebAssembly: eat the dots, read the four personalities. Every other machine in the arcade family has an enemy that is a system — gravity, swarm, inertia; the maze ghost is a character, and the canonical lesson of 1980 is that four personalities fit in a handful of lines: red targets your tile directly, pink targets four tiles ahead of your facing, blue mirrors red through the pivot two tiles ahead of you, and orange chases until he gets close, then loses his nerve and retreats to his corner. Scatter waves break the hunt to the corners — the breather that makes the game fair. Energizers invert it: frightened, blue, the chain 200/400/800/1600.\n\n```\nclap build   # produces maze.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nArrows or WASD turn the hunter; on touch, swipe a direction; on a gamepad the dpad and the left stick are the four directions. After game over any direction restarts.\n\nThe interesting parts, if you are reading the source: movement is tile-constrained continuous — micro-steps of a quarter pixel, decisions exactly at tile centers, blocked entities stopping exactly at centers so a reconsider always finds them centered. The maze is an original layout — the genre is canonical, the map is ours. And attract mode plays the hunter too: flee close hunters, seek dots, never reverse unless cornered — imperfect memory against perfect hunters, which is exactly the drama the machine was built for.\n'



WASM_RACER_README = '# racer — built with clap\n\nThe road machine in freestanding WebAssembly: the third dimension the arcade was missing, projected the way 1986 did it — no gpu, no polygons, just scanlines and one pinhole. Road width grows linearly down the screen because 1/z is linear in screen-y; curves are the accumulation of segment curvature between you and the horizon. The engine note is the speed; the stripes are the speedometer you feel.\n\n```\nclap build   # produces racer.wasm + the index.html shell\nclap run     # serves the folder and opens your browser\nclap test    # runs the exported test_* functions in headless chromium\nclap dist    # packs the itch.io zip\n```\n\nUp is gas, down is brake, left and right steer. The curves push back with centrifugal drift at speed — you do not hold the racing line, you negotiate it. Traffic is not decoration: rear-ending a purple car costs you the speed you earned. On touch, swipe to steer; on a gamepad the dpad and left stick steer.\n\nThe interesting parts, if you are reading the source: the whole projection is one loop — `compute_road` walks scanlines bottom-to-top accumulating curvature into the centerline, and everything else (traffic, trees, signs) projects through the same pinhole. The track is a hand-shaped loop of 96 segments: sweepers, an ess, one hairpin. Attract mode drives — hold the center, lift for traffic, never panic — imperfectly mortal against a course that never ends.\n'




WASM_LANDER_README = '# lander — built with clap\n\nThe physics machine in freestanding WebAssembly: lunar lander, the oldest\ngame in the arcade. Gravity pulls, thrust costs fuel, and the only score\nthat matters is how softly you touch the pad — every drop of fuel you do\nnot burn is a point. No floats anywhere: fixed-point integration, the way\nthe guidance computer did it with 15-bit words.\n\n## run it\n\n```\nclap run\n```\n\nthen open the printed URL. up is thrust — the one engine — left and right\nare the reaction jets. land gentle, on the green.\n\n## test it\n\n```\nclap test\n```\n\nfour browser tests verify the machine: the moon is below, the pad is\npainted green, gravity moves the ship, and rounds end — the attract\nautopilot (a proportional controller in fifteen lines) lands or crashes\ninside the window.\n'




WASM_DUNGEON_README = '# dungeon — built with clap\n\nThe memory machine in freestanding WebAssembly: a roguelike, the genre\nthat taught the medium content can be an algorithm. The dungeon is not\ndrawn, it is generated — rooms and corridors grown from the seed at\nruntime — and the fog of war means you see what your torch touches,\nremember dimly what you have seen, and the rest does not exist. Depth\nis the score.\n\n## run it\n\n```\nclap run\n```\n\nthen open the printed URL. arrow keys or wasd to walk — into a monster\nto fight it, onto the gold stairs to descend. enter or a tap restarts.\n\n## test it\n\n```\nclap test\n```\n\nfour browser tests verify the machine: the dungeon is generated, the\ntorch lights the player, memory outlives sight (the fog of war), and\nthe attract autopilot explores — a bfs over the remembered map toward\nthe nearest frontier, forty lines.\n'




WASM_CROSSING_README = '# crossing — built with clap\n\nThe timing machine in freestanding WebAssembly: the world moves without\nyou. Every machine before this one waits for you — the crossing never\nwaits: lanes are data-driven conveyors moving at their own speeds in\ntheir own directions, and you are the only thing in the world that\nstands still. The road kills, the river drowns, the logs carry without\nasking. Fill the five lilypads.\n\n## run it\n\n```\nclap run\n```\n\nthen open the printed URL. arrow keys or wasd to hop — one tile at a\ntime. enter or a tap restarts.\n\n## test it\n\n```\nclap test\n```\n\nfour browser tests verify the machine: the world moves without input,\nthe river is water AND logs, the frog is green, and the crossing is\nlethal — the attract pilot dies or fills a home inside the window.\n'




WASM_PLATFORM_README = '# platform — the jump machine\n\na platformer in freestanding C, compiled to WebAssembly. the lesson is\nthe jump itself: it is not physics, it is a designed curve.\n\n## what it teaches\n\n- **the jump arc is designed, not derived.** gravity while rising with\n  the button held is weaker than gravity falling — the same press can\n  mean a small hop or a full leap. mario did this in 1985; every good\n  platformer since does it.\n- **coyote time.** the jump still works for a few frames after you walk\n  off an edge — because the player meant to jump, and the machine can\n  afford to believe them.\n- **input buffering.** press jump a few frames before you land and the\n  press is remembered, not dropped. forgiveness in both directions of\n  time.\n- **the moving platform carries you.** standing on the ferry means your\n  position inherits its velocity — the mount-and-carry problem in twenty\n  lines.\n- fixed-point physics, no floats — positions in 8.8 fixed point.\n- the world is a tilemap in data: solid, coin, spike, goal. coins spin\n  by oscillating width; the door glows when the last coin is gone.\n\n## controls\n\narrows or wasd to run, up or space to jump. collect every coin to open\nthe door; spikes and the void reset the run. enter restarts.\n\n## the contract\n\nsame as every machine: `init`, `step`, `framebuffer` exported;\n`key_state`, `tone`, `random_seed`, `print` imported. the browser only\ncopies the framebuffer, reports keys, and sounds the oscillators.\n'




WASM_SHMUP_README = '# shmup — the scroll machine\n\na scrolling shooter in freestanding C, compiled to WebAssembly. the\nlesson is that the camera never waits: the world scrolls past at its\nown pace whether you move or not.\n\n## what it teaches\n\n- **scrolling is the camera moving, not the world.** terrain is a pure\n  function of scroll-x, regenerated forever, never stored. the cavern\n  is a formula, not a list.\n- **the hitbox is smaller than the sprite.** your dart is seven pixels\n  wide but only the center two kill you. every bullet-hell lives on\n  this lie, and it is the kindest lie in games.\n- **bullets come from a fixed pool.** no allocation, ever — the pool\'s\n  capacity IS the fire rate, and when it is full the trigger does\n  nothing. the constraint is the design.\n- **enemy waves are timing data, not objects.** a table of scroll\n  positions and formations, read once, looping deeper forever.\n- parallax is the same formula at three speeds. no storage anywhere.\n\n## controls\n\narrows or wasd to move, space or z to fire — the trigger is not a\ndecision. the cave kills, the weavers aim, ramming kills you both.\nenter restarts.\n\n## the contract\n\nsame as every machine: `init`, `step`, `framebuffer` exported;\n`key_state`, `tone`, `report_score`, `random_seed`, `print` imported.\nthe browser only copies the framebuffer, reports keys, and sounds the\noscillators.\n'




WASM_PLASMA_README = '# plasma — the demoscene machine\n\nnot a game — the machine as art object. every pixel is a sum of sines\npushed through a palette lookup table, computed with arithmetic cheap\nenough that 1991 did it in real time on a 7 MHz amiga.\n\n## what it teaches\n\n- **the lookup table is the oldest optimization.** never compute what\n  you can remember — one 256-entry sine table replaces all the math.\n  and the sine is built by series only where the series converges,\n  then mirrored by symmetry: the artifact IS the math, fix the math.\n- **the palette is data, not color.** the plasma\'s life is a 256-entry\n  gradient rotated by addition — cycling is free because modular\n  arithmetic is free.\n- **interference is the whole visual.** two waves are boring; four\n  waves at irrational ratios never repeat — the same reason chord\n  ratios sound like something.\n- **the visitor steers the flow.** the frequencies are the piece.\n\n## controls\n\narrows bend the frequencies, space mutates the interference. touch\nanywhere to mutate. the drone you hear tracks the field you see —\npitch as telemetry.\n\n## the contract\n\nsame as every machine: `init`, `step`, `framebuffer` exported;\n`key_state`, `tone`, `report_score`, `random_seed`, `print` imported.\n'
WASM_MISSILE_README = '# wasm-missile — the machine of predicted interception\n\nyou do not aim at the target — you aim at where it WILL BE. the crosshair\nis a prediction, not a direction: the interceptor flies to a point and\nthe explosion waits there. and the cold-war truth of 1980: the machine\ncannot be won, only lasted.\n\n## what it teaches\n\n- **prediction is the whole game** — the blast takes a second to bloom,\n  the interceptor takes a second to arrive, and the warhead never stops\n  falling. aim at where it will be, or do not aim at all.\n- **the explosion is the weapon, the missile is the trigger** — area\n  denial chains: a warhead caught in a blast dies in a blast of its own.\n  one good interception is worth five.\n- **the trajectory is parametric** — ballistic paths as straight lerp\n  walked by t. no physics, no integration: just time along a segment,\n  for the warheads, the interceptors, and the trails that draw them.\n- **you defend the civilian geometry** — six cities, the battery, and\n  the ground itself. the terrain remembers: every impact eats the\n  silhouette you are standing on.\n- **the machine cannot be won** — every wave ends the same way. the\n  question is how long the defense holds. some machines teach you how\n  to win; this one teaches you what defense costs.\n\n## play it\n\n```\nclap init missile --template wasm-missile\ncd missile\nclap run\n```\n\narrow keys move the crosshair, space fires. the blast forgives what the\ntiming does not — aim ahead, trust the chain.\n'
WASM_BOULDER_README = '# wasm-boulder — the machine that is a cellular automaton\n\nevery machine before this one moves what you command: the ball, the ship,\nthe cycle. the boulder cave moves on its own — the rocks obey no one,\nthey obey the scan order. the mountain is a machine that runs whether\nor not you do, and it does not know you are in it.\n\n## what it teaches\n\n- **the world is a cellular automaton** — no physics engine, no velocity\n  vectors: a grid of cells, a bottom-up scan, and three rules. rocks fall\n  into empty, roll off each other, crush what stands beneath. the whole\n  mountain is forty lines of iteration.\n- **scan order IS the physics** — scan bottom-up and each rock moves once\n  per pass; scan top-down and rocks teleport to the floor in a single\n  frame. the order of iteration is not an implementation detail, it is\n  the law of the world.\n- **the automaton conserves its memory** — rocks are never created or\n  destroyed, only moved. the correctness test is a conservation law:\n  count the mass twice, far apart, and the number must hold.\n- **the enemy is gravity, the weapon is time** — you cannot fight the\n  mountain. you dig under a rock and step away, and the mountain does\n  the rest. the player does not attack; the player rearranges what falls.\n- **pathfinding is a flood** — the attract pilot does not plan: it pours\n  water over the cave from its own feet and walks downhill toward the\n  gems. BFS is forty lines, and it never lies about reachability.\n\n## play it\n\n```\nclap init boulder --template wasm-boulder\ncd boulder\nclap run\n```\n\narrow keys dig — through dirt, into gems, away from what hangs above.\ncollect the quota and the exit opens in the deep corner. the mountain\nkeeps its own time.\n'
WASM_LIGHTCYCLE_README = '# wasm-lightcycle — the machine where the arena is memory\n\nevery machine before this one forgets the previous frame: the ball is\nhere now, the formation is there now. the lightcycle is played entirely\nin what you leave behind — the trail IS the game state, the wall is the\npast, and the arena is not a backdrop but a memory that fills up.\n\n## what it teaches\n\n- **the arena is memory** — one byte per cell, and every cell you ever\n  entered stays occupied. the game state is not a position but a\n  history; collision is reading your own past.\n- **the enemy is a survival heuristic, not a planner** — count the open\n  run ahead, prefer the direction with the most of it, weight the exits\n  one turn deep. forty lines of arithmetic that play a game looking\n  exactly like intelligence — the coiling behavior emerges, it is never\n  programmed.\n- **grid and continuous motion reconcile through sub-cell accumulation** —\n  the cycle moves in fixed-point fractions of a cell and commits a wall\n  segment at each boundary crossing. motion continuous, collision\n  discrete: the conversion is the whole design.\n- **the victory is outlasting** — there is no score for speed, no bonus\n  for risk: you win by existing one frame longer than the machine, and\n  survival accumulates across rounds.\n\n## play it\n\n```\nclap init lightcycle --template wasm-lightcycle\ncd lightcycle\nclap run\n```\n\narrow keys turn — never reverse, the trail behind is certain death.\nthe cyan cycle is you, the orange one is the machine, and the arena\nremembers you both.\n'
WASM_SOKOBAN_README = '# wasm-sokoban — the machine with no clock\n\nevery machine in the arcade is a race: the automaton breathes, the rocks\nfall, the crossing never waits. sokoban is the proof that a game can be\npure thought — nothing moves unless you do, there is no frame budget\nbecause there are no frames that matter. the enemy is not time but the\nirreversible: push a crate into a corner and it is dead weight forever.\n\n## what it teaches\n\n- **the level is data, not code** — ascii rows, `#` wall `.` goal `$`\n  crate `@` worker. the parser is the level editor; the warehouse is a\n  string literal.\n- **input as events, not state** — nothing polls key_state here: moves\n  happen on the EDGE of the key, once per press. the continuous input\n  stream becomes discrete verbs at the boundary.\n- **deadlock detection is the machine respecting your time** — a crate\n  in a corner it can never leave is a lost level pretending to be\n  playable. the machine grieves in red the moment you kill one — it\n  knows you have lost before you do.\n- **undo is just memory** — the tape of positions is small because the\n  world is small. rewind is free when state is data. z or u rewinds,\n  r restarts the room.\n- **never sabotage** — the attract pilot\'s one virtue: walking into a\n  crate IS a push, so even wandering refuses directions that open the\n  distance or kill the crate. monotonic progress is a solve.\n\n## play it\n\n```\nclap init sokoban --template wasm-sokoban\ncd sokoban\nclap run\n```\n\narrow keys push. z undoes, r restarts the room. eight warehouses of\nincreasing malice, each a sentence in the language of corners. the\nmachine keeps no time — only you do.\n'
WASM_QIX_README = '# wasm-qix — the machine where you own what you enclose\n\nevery other machine is about position: where the ship is, where the frog\nis. qix is about TERRITORY — the playfield is owned or unowned, and you\nchange the ownership by drawing. the line you draw is the only time you\nare mortal: finished, it becomes wall and everything the qix cannot\nreach becomes yours. interrupted, you die. risk is not a stat, it is a\nduration.\n\n## what it teaches\n\n- **territory as a flood fill** — scoring is not counting, it is asking\n  the maze which side the enemy is on. close the line, flood from the\n  qix, and every open cell it cannot reach is yours. the fill IS the\n  judge.\n- **the drawing line is the vulnerability window** — safe on the wall,\n  mortal in the open. the game is not dodging; it is choosing how long\n  to be exposed.\n- **the enemy is the anti-fill** — the qix does not chase you, it\n  contaminates the side you do not get. opposition by existence.\n- **never cross your own line** — the rule of 1981, one byte per cell,\n  and the whole geometry of honesty.\n- **the win is 75%** — claim three quarters of the field and the cabinet\n  pays out and deals a fresh one. territory, unlike score, is not a\n  number: it is the board itself.\n\n## play it\n\n```\nclap init qix --template wasm-qix\ncd qix\nclap run\n```\n\narrow keys move. on the wall you are safe; step into the open and the\nwhite-hot line behind you is the time you have left. close the loop and\nthe flood decides what you own.\n'
WASM_CENTIPEDE_README = '# wasm-centipede — the machine where the enemy is a data structure\n\nevery other enemy in the arcade is a point or a swarm of points. the\ncentipede is a SEQUENCE — ten segments sharing one direction, each reading\nthe maze ahead. shoot the middle and it does not die: it becomes two\norganisms, because a sequence cut in half is two sequences.\n\n## what it teaches\n\n- **the organism as parallel data** — no centipede object exists: there\n  are segments with positions and directions, and the organism is the\n  interpretation. cutting it is not a special case — it is what cutting\n  a sequence means.\n- **the grid as a read-write medium** — mushrooms are health, cover and\n  terrain in one byte per cell, and both sides edit the field: your bolts\n  erode them, dead segments seed new ones. the maze you end with is not\n  the maze you started with.\n- **descent as the level clock** — every row the organism drops is a row\n  of your safety spent. time is not a timer; it is geometry.\n- **splitting as the difficulty curve** — a hit is progress locally and\n  escalation globally: two heads cover more rows than one.\n- **the bolt economy of 1981** — one bolt at a time. volume is the\n  strategy; the trigger is not a decision.\n\n## play it\n\n```\nclap init centipede --template wasm-centipede\ncd centipede\nclap run\n```\n\narrows strafe and climb in the bottom band, space or z fires. the organism\nreads the maze you are rewriting — write it well.\n'


RAYLIB_TEMPLATE_README = "# raylib game project\n\nA windowed game scaffolded on the curated raylib pin — the full library (windowing,\ndrawing, audio, input) compiles from source as part of your project. Everything is wired\nalready: the pin carries the right defines per platform and links the system libraries\nitself.\n\n```bash\nclap sync    # fetch the pinned raylib source once (~40 MB — it is the whole library)\nclap run     # build all eight raylib modules plus your game, open the window\n```\n\nCross-compile a Windows .exe from this machine with zero extra setup:\n\n```bash\nclap build --profile windows-x86_64\n```\n\nHonest platform notes: Linux builds need the X11/GL dev packages plus the extension\nheaders (libx11-dev libxi-dev libxcursor-dev libxrandr-dev libxinerama-dev libgl-dev\nlibasound2-dev on Debian/Ubuntu) — windowing libraries are the system's own. macOS is\nnot covered by the pin: its frameworks are Apple SDK territory the downloaded toolchain\ncannot carry.\n\nWhere to go from here: sprites with DrawTexture, sound with LoadSound/PlaySound, gamepad\ninput with GetGamepadAxisMovement — raylib cheatsheet at raylib.com/cheatsheet.\n"

def _init_path_argument(path: str, *, powershell: bool) -> str:
    """Quote a project directory for the shell that will read the hint."""
    if path.startswith("-"):
        path = (".\\" if powershell else "./") + path
    if not powershell:
        return shlex.quote(path)
    if re.fullmatch(r"[A-Za-z0-9_./:\\-]+", path):
        return path
    # PowerShell also recognizes typographic apostrophes as delimiters.
    escaped = re.sub(r"['\u2018-\u201b]", lambda quote: quote.group() * 2, path)
    return "'" + escaped + "'"




_SPLICED_CACHE = {}

def spliced_cmake_text(cmake_file):
    """cmake_file.read_text + textual include() splicing — tree-local
    modules execute inline at the include position exactly as cmake
    performs them, so every downstream scan reads the same stream cmake
    would. cached by path+mtime: the adoption pipeline reads each file
    at a dozen scan sites."""
    try:
        key = (str(cmake_file), cmake_file.stat().st_mtime)
    except OSError:
        key = (str(cmake_file), 0)
    cached = _SPLICED_CACHE.get(key)
    if cached is not None:
        return cached
    from .cmake_parse import splice_cmake_includes, rewrite_codegen_accumulator_calls
    try:
        text = cmake_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        raise
    # the root file's own top-level return guards end the root file —
    # module-level guards are consumed inside splice_cmake_includes before
    # the merge, exactly where cmake scopes them.
    from .cmake_parse import apply_return_guard_semantics as _apply_return_guard
    spliced = rewrite_codegen_accumulator_calls(splice_cmake_includes(_apply_return_guard(text), cmake_file.parent))
    from .cmake_parse import rewrite_aux_source_directory as _rewrite_aux
    spliced = _rewrite_aux(spliced)
    if len(_SPLICED_CACHE) < 4096:
        _SPLICED_CACHE[key] = spliced
    return spliced


def _adopt_meson_tree(directory: Path, toml_path: Path, project_name: str, force: bool = False):
    """Adopt a meson.build tree through the meson interpreter. Returns the
    process exit code when the translation wrote a manifest, None when the
    tree could not be translated and the caller should fall through."""
    from .meson_parse import Interpreter, extract_targets
    if force:
        # the force iteration loop exists for interpreter upgrades: every
        # generated artifact under .clap-meson is a fossil of the interpreter
        # version that produced it, and the codegen cache skips outputs that
        # already exist — so a stale artifact survives adoption after exactly
        # the upgrade meant to fix it. the compiled objects under bin/ are
        # the incremental state worth keeping; generated meson artifacts are
        # pure function of the tree plus the interpreter and must re-execute.
        import shutil as _shutil
        meson_build_dir = directory / ".clap-meson"
        if meson_build_dir.is_dir():
            _shutil.rmtree(meson_build_dir, ignore_errors=True)
    # hybrid configure+meson trees (qemu exactly so) read config-host.mak —
    # the output of their ./configure shell script — before any target truth,
    # and die without it exactly like real meson does. clap's zero-setup
    # truth: when the tree carries a configure script next to meson.build,
    # synthesize the default host-native configuration so the system
    # emulation universe exists at all. the values mirror what ./configure
    # writes for a default invocation; TARGET_DIRS carries the host cpu's
    # softmmu and linux-user targets, the sane product default.
    configure_script = directory / "configure"
    meson_dir = directory / ".clap-meson"
    config_host_mak = meson_dir / "config-host.mak"
    meson_text = ""
    try:
        meson_text = (directory / "meson.build").read_text(errors="replace")
    except Exception:
        pass
    if (
        configure_script.is_file()
        and os.access(configure_script, os.X_OK)
        and "config-host.mak" in meson_text
        and not config_host_mak.exists()
    ):
        import platform
        cpu = platform.machine() or "x86_64"
        mkvenv = directory / "python" / "scripts" / "mkvenv.py"
        ensuregroup = "python3 %s ensuregroup" % mkvenv if mkvenv.is_file() else ""
        meson_dir.mkdir(parents=True, exist_ok=True)
        config_host_mak.write_text(
            "TARGET_DIRS=%s-softmmu %s-linux-user\n" % (cpu, cpu)
            + "MESON=meson\n"
            + "MKVENV_ENSUREGROUP=%s\n" % ensuregroup
            + "GENISOIMAGE=\n"
        )
    interp = Interpreter(directory)
    try:
        interp.run()
    except Exception as exc:
        print(f"warning: meson translation incomplete ({exc})", file=sys.stderr)
    extracted = extract_targets(interp)
    if not extracted:
        print(
            "warning: meson.build found but no compilable targets extracted — "
            "the project file carries no target truth clap can use.",
            file=sys.stderr,
        )
        return None
    build_root_rel = ".clap-meson"
    chunks = []
    for target in extracted:
        kind = {"executable": "exe"}.get(target["artifact"], target["artifact"])
        lines = [f'[[targets]]\nname = "{target["name"]}"']
        if kind != "exe":
            lines.append(f'artifact = "{kind}"')
        quoted_sources = ", ".join(f'"{unit}"' for unit in target["sources"])
        lines.append(f"sources = [{quoted_sources}]")
        # meson compile-line truth: build directories precede source
        # directories, so a generated config.h always shadows a stale or
        # skeleton one sitting in the source tree.
        incs = []
        for extra in (target.get("meson_build_include"),):
            if extra and extra not in incs and extra not in (".", ""):
                incs.append(extra)
        for path in target["includes"]:
            # an empty entry is not include truth — it is what the tree
            # root relativizes into, and the project validator rightly
            # rejects the spelling; the root never needs an include entry
            # because no compile roots there.
            if path and path not in incs:
                incs.append(path)
        # the bare build root trails the target's own ancestry: extraction
        # already carries every nearer build dir, and a root-level config.h
        # must never shadow the subproject's own inside its units (pango's
        # config.h was winning over glib's inside gnulib compiles).
        if build_root_rel not in incs:
            incs.append(build_root_rel)
        for path in target.get("system_includes", []):
            if path not in incs:
                incs.append(path)
        if incs:
            lines.append("includes = [" + ", ".join(f'"{d}"' for d in incs) + "]")
        if target.get("defines"):
            quoted_defines = ", ".join(
                '"' + define.replace("\\", "\\\\").replace('"', '\\"') + '"'
                for define in target["defines"]
            )
            lines.append(f"defines = [{quoted_defines}]")
        if target.get("link"):
            lines.append("link = [" + ", ".join(f'"{link}"' for link in target["link"]) + "]")
        if target.get("libraries"):
            lines.append("libraries = [" + ", ".join(f'"{lib}"' for lib in target["libraries"]) + "]")
        if target.get("link_flags"):
            quoted_link_flags = ", ".join(
                '"' + str(flag).replace("\\", "\\\\").replace('"', '\\"') + '"'
                for flag in target["link_flags"]
            )
            lines.append(f"link_flags = [{quoted_link_flags}]")
        # meson compile-line truth: c_std/cpp_std scoped per project ride
        # onto the target — strict ISO mode undefines the unix/linux builtin
        # macros the gnu dialect predefines, and seatd's union member named
        # 'unix' compiles only through the -std spelling real meson passes.
        if target.get("c_std"):
            lines.append(f'c_std = "{target["c_std"]}"')
        if target.get("cpp_std"):
            lines.append(f'cpp_std = "{target["cpp_std"]}"')
        # meson compile-line truth: non-define compile arguments (the
        # '-include' + path force-include of a generated config.h above all)
        # ride onto the target as flags, paired tokens in order.
        if target.get("flags"):
            quoted_flags = ", ".join(
                '"' + str(flag).replace("\\", "\\\\").replace('"', '\\"') + '"'
                for flag in target["flags"]
            )
            lines.append(f"flags = [{quoted_flags}]")
        chunks.append("\n".join(lines))
    targets_block = "\n\n".join(chunks)
    # meson compile truth: units spliced out of whole-linked static donors
    # compile inside the donor with the donor's own flags in real meson —
    # the per-file channel carries that surface onto exactly those units
    # (donor c_args verbatim, -Wno-error when the donor project never opted
    # into -Werror). the splice recording lives on the interpreter.
    per_file_chunks = []
    splice_per_file = getattr(interp, "_splice_per_file", None) or {}
    # TOML truth: a table key declares exactly once — two splice recordings
    # spelling the same unit through different paths (absolute donor-side,
    # relative consumer-side) relativize onto one key, and the manifest is
    # invalid the moment both emit. merge flags union-style in first-spelling
    # order; the payload semantics are additive neutralizers, never order.
    merged_per_file = {}
    for src_key in sorted(splice_per_file):
        flags = splice_per_file[src_key]
        if not flags:
            continue
        rel_key = src_key
        try:
            rel_key = Path(src_key).resolve().relative_to(directory.resolve()).as_posix() if Path(src_key).is_absolute() else src_key
        except (ValueError, OSError):
            rel_key = src_key
        if rel_key.startswith("..") or Path(rel_key).is_absolute():
            continue
        bucket = merged_per_file.setdefault(rel_key, [])
        for flag in flags:
            if flag not in bucket:
                bucket.append(flag)
    for rel_key in sorted(merged_per_file):
        quoted_pf = ", ".join(
            '"' + str(flag).replace("\\", "\\\\").replace('"', '\\"') + '"'
            for flag in merged_per_file[rel_key]
        )
        per_file_chunks.append(f'[per-file."{rel_key}"]\nflags = [{quoted_pf}]')
    per_file_block = ("\n\n" + "\n\n".join(per_file_chunks) + "\n") if per_file_chunks else "\n"
    toml_path.write_text(
        f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nadopted_with = "{__version__}"\nwarnings = true\n\n{targets_block}\n{per_file_block}',
        encoding="utf-8",
    )
    print(f"Created {toml_path} translating {len(extracted)} meson target(s) natively — review, then: clap build .")
    if interp.warnings:
        dropped = [w for w in interp.warnings if w.startswith("target '")]
        for line in dropped[:20]:
            print(f"warning: {line}", file=sys.stderr)
        rest = len(interp.warnings) - len(dropped)
        if rest > 0:
            print(
                f"note: {rest} meson construct(s) untranslated (codegen, custom targets) — "
                "targets referencing generated sources may be partial",
                file=sys.stderr,
            )
    return 0

def _init(directory: Path, template: str = "c", ci: bool = False, adopt: bool = False, force: bool = False) -> int:
    from .template_data import (GAME_TEMPLATE_MAIN_C, IMGUI_TEMPLATE_MAIN_CPP, OPENGL_TEMPLATE_MAIN_C, RAYLIB_TEMPLATE_MAIN_C)
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    project_name = directory.name or "hello-clap"

    def _display_path(path: Path) -> str:
        # users think in paths relative to where they stand — absolute paths
        # wrap across terminal lines and drown the information in noise
        try:
            relative = os.path.relpath(path, Path.cwd())
        except ValueError:
            return str(path)  # different drive on windows
        return str(path) if relative.startswith(".." + os.sep) or relative == ".." else relative

    shown = _display_path(directory)
    powershell = sys.platform == "win32"
    argument = _init_path_argument(shown, powershell=powershell)
    shell_label = " (PowerShell)" if powershell else ""
    if adopt:
        toml_path = directory / "clap.toml"
        if toml_path.exists() and not force:
            print(f"Refusing to overwrite: {toml_path}", file=sys.stderr)
            return 1
        from .adoption import scan_adoption_tree

        inputs = scan_adoption_tree(directory)
        discovered = inputs.sources
        # submodule absence is a recurring adoption corruption: htslib's
        # cram units include ../htscodecs/ headers from a submodule that a
        # shallow or submodule-less clone leaves empty, snappy's test targets
        # reference third_party/benchmark the same way — and the failure
        # surfaces as compile errors in units whose sources are fine. the
        # honest answer is a loud warning at adoption time: the tree is
        # genuinely unbuildable without the submodule content, and guessing
        # conviction is worse than telling the user exactly what to clone.
        gitmodules = directory / ".gitmodules"
        if gitmodules.is_file():
            try:
                import re as _re_sub
                submodule_paths = _re_sub.findall(r"(?m)^\s*path\s*=\s*(\S+)", gitmodules.read_text(encoding="utf-8", errors="ignore"))
                empty_submodules = []
                for sub_path in submodule_paths:
                    sub_dir = directory / sub_path
                    if not sub_dir.is_dir() or not any(sub_dir.iterdir()):
                        empty_submodules.append(sub_path)
                if empty_submodules:
                    print(
                        "warning: empty submodules detected — clone with --recurse-submodules: " + ", ".join(sorted(empty_submodules)),
                        file=sys.stderr,
                    )
            except OSError:
                pass
        # vendored cmake never constitutes the project: redis carries no
        # cmake of its own yet deps/hiredis ships one, and reading the tree
        # as cmake-shaped would adopt the dependency while the actual project
        # — a hundred first-party units of makefile-shaped c — went dark.
        # a cmake file outside the vendored vocabulary, or at the root,
        # is what convicts the tree as cmake; vendored ones still feed the
        # extraction once the tree is convicted (protobuf's vendored abseil
        # is the canonical consumer).
        _VENDORED_DIR_NAMES = {"deps", "third_party", "third-party", "vendor", "external", "extern", "3rdparty", "submodules"}
        def _is_project_cmake(cmake_files):
            for cf in cmake_files:
                try:
                    rel = cf.parent.relative_to(directory)
                except ValueError:
                    continue
                if not rel.parts or not set(rel.parts) & _VENDORED_DIR_NAMES:
                    return True
            return False
        _root_meson = directory / "meson.build"
        _has_project_cmake = bool(inputs.cmake_files) and _is_project_cmake(inputs.cmake_files)
        if _root_meson.is_file():
            # a root meson.build outranks CMakeLists.txt wherever the cmake
            # file sits: dual-root trees in the wild are meson-primary ports
            # of the freedesktop universe (harfbuzz spells both exactly so,
            # and its contributed cmake carries a fraction of the target
            # truth) while cmake-primary trees essentially never grow a root
            # meson.build. meson extraction that yields nothing falls through
            # to the cmake path below regardless.
            _has_project_cmake = False
        if _root_meson.is_file() and not _has_project_cmake:
            # meson is the second build-system truth the adoption speaks.
            # like the cmake path the interpreter executes the tree's own
            # logic — configure_file outputs materialize under .clap-meson/
            # exactly where meson's build dir would carry them.
            _meson_rc = _adopt_meson_tree(directory, toml_path, project_name, force=force)
            if _meson_rc is not None:
                return _meson_rc
        if inputs.cmake_files and _is_project_cmake(inputs.cmake_files):
            # two honest ways to adopt a cmake tree. the passthrough delegates
            # to the system cmake — but that needs cmake installed, which is
            # the zero-setup premise the project exists to remove, and it
            # cross-compiles nothing. native translation reads the fixed
            # vocabulary per target: add_executable/add_library target
            # structure with set() indirection maps onto [[targets]], and
            # target_link_libraries naming a sibling target becomes the
            # inter-target link. the confidence gate is coverage: when the
            # extraction cannot account for half the discovered units the
            # tree is using globbing or scripting the fixed vocabulary
            # cannot see, and the passthrough is the honest answer.
            from .cmake_parse import parse_cmake_targets
            # every CMakeLists.txt in the tree votes — add_subdirectory is
            # how real cmake projects structure themselves, and each file's
            # source paths resolve against its own directory. paths escaping
            # the project root (build/cmake pointing at ../../lib, zstd's
            # shape) stay invisible honestly — they name units outside the
            # tree the manifest can pin.
            # Keep the existing passthrough for in-source builds. Caches
            # outside the checkout never classify this tree as build output.
            in_source_build = (directory / "CMakeCache.txt").is_file()
            cmake_files = [] if in_source_build else inputs.cmake_files
            # pass one discovers the target names the whole tree declares —
            # pass two resolves cross-file link edges against them, because
            # add_subdirectory trees define the library in one CMakeLists
            # and link it from a sibling.
            # directory-scope inheritance: options declared closer to the
            # root are visible in children — merge root-first so nearer
            # declarations override, matching cmake's own scoping.
            from .cmake_parse import parse_cmake_options, evaluate_cmake_options
            # program-order option resolution: the unordered scan reads
            # every option() in the file including arms that never execute —
            # libzmq's if(ENABLE_DRAFTS) option(ENABLE_WS ON) else()
            # option(ENABLE_WS OFF) reads last-wins OFF while cmake executes
            # exactly one arm. cmake_sequential_facts walks the text the way
            # cmake executes it — conditions judge against facts accumulated
            # above them, option() lands only where its region is live — so
            # its answer decides polarity for every option the file declares,
            # and the unordered scan only fills declarations the walk could
            # not reach (inside macro bodies, multiline shapes).
            from .cmake_parse import cmake_sequential_facts
            merged_options = {}
            # conviction vocabulary for the program-order walk: a variable no
            # assignment anywhere in the tree ever names is certainly
            # undefined at every point, and cmake reads undefined as false —
            # libwebsockets gates its entire ESP32 chain on ESP_PLATFORM,
            # which the tree never assigns on a linux host; feeding the
            # then-arm anyway poisoned LWS_WITH_ESP32 and the platform
            # cascade downstream of it. names the tree does assign keep the
            # conservative both-arms feeding the chain resolution needs.
            from .cmake_parse import scan_cmake_assigned_names as _scan_assigned_opt
            _options_tree_assigned = set()
            for cmake_file in cmake_files:
                try:
                    _options_tree_assigned.update(_scan_assigned_opt(spliced_cmake_text(cmake_file)))
                except OSError:
                    continue
            for cmake_file in cmake_files:
                try:
                    file_text = spliced_cmake_text(cmake_file)
                except OSError:
                    continue
                # wrapper-declared configuration only exists inside function
                # bodies: wiredtiger's config_bool() spells its option truth
                # as set(NAME default CACHE BOOL) in the body, and the scan
                # below can only see it once the callsites inline. the splice
                # already carries the definitions; the extraction scan does
                # exactly this inlining for its own vocabulary.
                from .cmake_parse import extract_cmake_functions as _opt_extract_fns, inline_cmake_functions as _opt_inline_fns
                _opt_fns = _opt_extract_fns(file_text)
                if _opt_fns:
                    file_text = _opt_inline_fns(file_text, _opt_fns)
                blind = parse_cmake_options(file_text)
                try:
                    seq = cmake_sequential_facts(file_text, preset=merged_options, external_assigned=_options_tree_assigned, convict_undefined=True)
                except OSError:
                    seq = {}
                for key, blind_value in blind.items():
                    if key in merged_options:
                        continue
                    seq_value = seq.get(key)
                    seq_upper = str(seq_value).upper() if seq_value is not None else None
                    if seq_upper in ("1", "ON", "TRUE", "YES"):
                        merged_options[key] = True
                    elif seq_upper in ("0", "OFF", "FALSE", "NO"):
                        merged_options[key] = False
                    else:
                        merged_options[key] = blind_value
                # variable-held option defaults never scan blindly —
                # option(LWS_WITH_MBEDTLS "..." ${LWS_MBEDTLS_DEFAULT}) has
                # no literal polarity — but the program-order walk resolves
                # the default variable exactly the way cmake's execution
                # does. a declaration the walk answered belongs in the
                # vocabulary: without it the name convicts unknown in every
                # consumer, and the dead sibling branch's interior sets
                # poison the fact stream (lws's mbedtls arm feeding
                # set(chose_ssl 1) and killing the openssl composition).
                # include(CTest) is module truth: cmake's CTest module defines
                # BUILD_TESTING ON at the point of inclusion, and every
                # if(BUILD_TESTING) below it — xz's entire tests/tests.cmake
                # target family — reads live. the tree never declares the
                # name itself, so conviction otherwise kills the region in
                # exactly the extractions that should keep it.
                if re.search(r'(?im)^\s*include\s*\(\s*"?CTest"?\s*\)', file_text):
                    merged_options.setdefault("BUILD_TESTING", True)
                # a CACHE BOOL set() is cmake's option truth spelled without
                # the option() keyword — wiredtiger's whole configuration is
                # declared this way through its config_bool() wrapper, whose
                # inlined body is literally
                # set(WITH_PIC ON CACHE BOOL "..."). treating only literal
                # option() as a declaration convicts every such variable
                # unknown and drops the regions they gate (wt_objs and with
                # it the entire target family).
                decl_spans = list(re.finditer(r'(?im)^\s*option\s*\(\s*"?([A-Za-z0-9_]+)"?', file_text))
                decl_spans += list(re.finditer(r'(?im)^\s*set\s*\(\s*([A-Za-z0-9_]+)\s+[^)\n]*\sCACHE\s+BOOL\s', file_text))
                for decl_match in decl_spans:
                    decl_name = decl_match.group(1)
                    if decl_name in merged_options:
                        continue
                    seq_value = seq.get(decl_name)
                    seq_upper = str(seq_value).upper() if seq_value is not None else None
                    if seq_upper in ("1", "ON", "TRUE", "YES"):
                        merged_options[decl_name] = True
                    elif seq_upper in ("0", "OFF", "FALSE", "NO"):
                        merged_options[decl_name] = False
            # option-gated subtrees: if(CMARK_LIB_FUZZER) add_subdirectory(fuzz)
            # is how cmake trees gate entire target families — a false-gated
            # subdirectory's targets do not exist in the default build. diff
            # the add_subdirectory vocabulary before and after evaluation;
            # directories that drop out exclude their CMakeLists from the scan.
            excluded_subdirs = set()
            from .cmake_parse import extract_cmake_functions as _extract_fns, inline_cmake_functions as _inline_fns
            _evaluated_cache = {}
            for cmake_file in cmake_files:
                try:
                    raw_text = spliced_cmake_text(cmake_file)
                except OSError:
                    continue
                # macro-indirect descent is how real trees gate platform
                # subtrees: libwebsockets writes
                # if(LWS_PLAT_FREERTOS) add_subdir_include_dirs(plat/freertos)
                # where the macro body holds the literal add_subdirectory —
                # the literal scan sees nothing to drop and the dead
                # platform's units flood the extraction. inlining first
                # surfaces the descent inside its conditional region, and
                # the evaluation drops it exactly. macros travel downward
                # through the tree, so the vocabulary is the file's own plus
                # every ancestor's up to the root.
                macro_vocab = {}
                try:
                    dir_resolved = directory.resolve()
                    ancestors = []
                    for p in [cmake_file.parent] + list(cmake_file.parent.parents):
                        try:
                            p_resolved = p.resolve()
                        except OSError:
                            continue
                        if p_resolved != dir_resolved and dir_resolved not in p_resolved.parents:
                            continue
                        candidate = p / "CMakeLists.txt"
                        if candidate.is_file() and candidate != cmake_file:
                            ancestors.append(candidate)
                        if p_resolved == dir_resolved:
                            break
                    lineage = [cmake_file] + ancestors
                except OSError:
                    lineage = [cmake_file]
                for source in lineage:
                    try:
                        if source.is_file():
                            for fname, fdef in _extract_fns(spliced_cmake_text(source) if source.name == "CMakeLists.txt" else source.read_text(encoding="utf-8", errors="ignore")).items():
                                macro_vocab.setdefault(fname, fdef)
                    except OSError:
                        continue
                if macro_vocab:
                    raw_text = _inline_fns(raw_text, macro_vocab)
                # the fixpoint walker, not the single pass: an empty true
                # arm (the guard-clause shape the return transform produces)
                # drops its else exactly there, and the descent diff is only
                # as honest as the evaluation it reads.
                from .cmake_parse import evaluate_cmake_fixpoint as _eval_fix_sub
                evaluated = _eval_fix_sub(raw_text, preset=merged_options, external_assigned=_options_tree_assigned, convict_undefined=True, preserve_unknown=True)
                # catastrophic evaluation is broken for the file, never
                # thorough: macro-inlined expansion can corrupt region
                # balancing (civetweb's add_c_compiler_flag nesting), and a
                # verdict that destroys depth-zero unconditional text proves
                # it. this scan exists to spare directories cmake would not
                # build — when the evaluation cannot be trusted, everything
                # is live, which is the honest over-include exactly as the
                # parse-level guard documents.
                if len(raw_text) > 2000 and len(evaluated) * 3 < len(raw_text):
                    evaluated = raw_text
                _evaluated_cache[cmake_file] = (raw_text, evaluated)
                sub_pattern = re.compile(r"(?im)^\s*add_subdirectory\s*\(\s*([A-Za-z0-9_./+-]+)")
                raw_subs = {m.group(1) for m in sub_pattern.finditer(raw_text)}
                live_subs = {m.group(1) for m in sub_pattern.finditer(evaluated)}
                for dropped in raw_subs - live_subs:
                    # a dropped add_subdirectory is only evidence when nothing
                    # else in the tree references the directory: googletest is
                    # dropped from the root's else-arm yet enters the build
                    # through googlemock's variable-indirect add_subdirectory.
                    # scanning a dead dir over-includes honestly; dropping a
                    # live one loses real targets silently.
                    referenced_elsewhere = False
                    for other_file in cmake_files:
                        if other_file == cmake_file:
                            continue
                        try:
                            # the reference must be LIVE to count: a mention
                            # inside the other file's own dead regions is the
                            # same corpse — libwebsockets names plat/freertos
                            # in sibling files exclusively inside the
                            # platform-dead conditionals that gate the descent
                            # itself. googletest's protection survives exactly
                            # because googlemock's reference is live text.
                            other_texts = _evaluated_cache.get(other_file)
                            if other_texts is None:
                                other_raw = spliced_cmake_text(other_file)
                                other_evaluated = evaluate_cmake_options(other_raw, preset=merged_options, external_assigned=_options_tree_assigned, convict_undefined=True)
                                other_texts = (other_raw, other_evaluated)
                                _evaluated_cache[other_file] = other_texts
                            # only a live descent resurrects the directory:
                            # the exclusion decides whether the directory's
                            # own CMakeLists participates in the build, and a
                            # file that merely spells the path in include
                            # directories or source lists never executes the
                            # directory's cmake file — secure-streams carries
                            # a stale plat/freertos include path exactly this
                            # way. googletest's protection is unchanged
                            # because googlemock's reference IS a descent.
                            # variable-indirect descent is how the gtest
                            # monorepo actually spells it: googlemock writes
                            # set(gtest_dir ../googletest) then
                            # add_subdirectory("${gtest_dir}" ...) — the
                            # literal scan matches nothing, the protection
                            # never fires, and the sibling half of the tree
                            # silent-drops out of the extraction. the idiom's
                            # variable is a shallow same-file literal; resolve
                            # exactly that shape and no deeper.
                            resolved_matches = list(sub_pattern.finditer(other_texts[1]))
                            for var_match in re.finditer(r'(?im)^\s*add_subdirectory\s*\(\s*"?\$\{([A-Za-z0-9_]+)\}', other_texts[1]):
                                var_name = var_match.group(1)
                                shallow = re.search(r'(?im)^\s*set\s*\(\s*' + re.escape(var_name) + r'\s+([A-Za-z0-9_./+-]+)', other_texts[1])
                                if shallow:
                                    class _ShallowMatch:
                                        def __init__(self, value):
                                            self._value = value
                                        def group(self, _index):
                                            return self._value
                                    resolved_matches.append(_ShallowMatch(shallow.group(1)))
                            for live_match in resolved_matches:
                                try:
                                    if (other_file.parent / live_match.group(1)).resolve() == (cmake_file.parent / dropped).resolve():
                                        referenced_elsewhere = True
                                        break
                                except OSError:
                                    continue
                        except OSError:
                            continue
                    if not referenced_elsewhere:
                        excluded_subdirs.add((cmake_file.parent / dropped).resolve())
            if excluded_subdirs:
                cmake_files = [
                    cf for cf in cmake_files
                    if not any(
                        cf.parent.resolve() == excl or excl in cf.parent.resolve().parents
                        for excl in excluded_subdirs
                    )
                ]
            # standalone nested projects: a CMakeLists carrying its own
            # cmake_minimum_required + project() pair that no add_subdirectory
            # in the tree references is not part of this build — it is a
            # separate project that happens to live inside the checkout.
            # libarchive's build/la-lint is the canonical instance: a
            # clang-tooling developer utility with its own find_package(Clang
            # REQUIRED) that upstream never wires into the main build, and
            # scanning it invents an uncompilable target out of thin air.
            root_cmake = directory / "CMakeLists.txt"
            standalone_excluded = []
            if root_cmake.is_file():
                # the gate is the root's existence: when the tree has no root
                # CMakeLists the nested standalone IS the build system —
                # zstd's build/cmake shape is the canonical instance — and
                # excluding it erases the project entirely.
                sub_ref_pattern = re.compile(r"(?im)^\s*add_subdirectory\s*\(\s*\"?([A-Za-z0-9_./+-]+)")
                referenced_dirs = set()
                for cmake_file in cmake_files:
                    try:
                        for sub_match in sub_ref_pattern.finditer(spliced_cmake_text(cmake_file)):
                            referenced_dirs.add((cmake_file.parent / sub_match.group(1)).resolve())
                    except OSError:
                        continue
                # cmake execution is reachability: the root file's
                # add_subdirectory edges are the ONLY way a file enters the
                # build, and the closure is transitive — cgreen's samples/
                # carries a CMakeLists upstream never wires in (its sample
                # does not even link the library), and scanning it invents
                # an uncompilable executable out of a dead leaf. walk the
                # chain from the root exactly like cmake does.
                reachable_dirs = {root_cmake.parent.resolve()}
                frontier = [root_cmake.parent.resolve()]
                while frontier:
                    current = frontier.pop()
                    current_file = None
                    for cmake_file in cmake_files:
                        if cmake_file.parent.resolve() == current:
                            current_file = cmake_file
                            break
                    if current_file is None:
                        continue
                    try:
                        for sub_match in sub_ref_pattern.finditer(spliced_cmake_text(current_file)):
                            child = (current_file.parent / sub_match.group(1)).resolve()
                            if child not in reachable_dirs:
                                reachable_dirs.add(child)
                                frontier.append(child)
                    except OSError:
                        continue
                for cmake_file in cmake_files:
                    if cmake_file.resolve() == root_cmake.resolve():
                        continue
                    if cmake_file.parent.resolve() in referenced_dirs:
                        continue
                    try:
                        head_text = cmake_file.read_text(encoding="utf-8", errors="ignore")[:4000]
                    except OSError:
                        continue
                    if re.search(r"(?im)^\s*cmake_minimum_required\s*\(", head_text) and re.search(r"(?im)^\s*project\s*\(", head_text):
                        standalone_excluded.append(cmake_file)
                    elif cmake_file.parent.resolve() not in reachable_dirs:
                        # no project() of its own but unreachable through the
                        # add_subdirectory chain — a dead leaf exactly like
                        # cgreen's samples/. the vendored-dependency exception
                        # below still applies: anything the live tree consumes
                        # by name survives.
                        standalone_excluded.append(cmake_file)
            if standalone_excluded:
                # a vendored dependency is not a standalone utility: protobuf
                # never add_subdirectory()s third_party/abseil-cpp — it
                # find_package()s or FetchContent()s abseil — yet the vendored
                # copy IS the dependency the build consumes, and every cmake
                # file in the tree links absl:: target names. the tell is in
                # the including tree's own text: find_package/FetchContent
                # naming the project, or namespaced target spellings in any
                # consumer outside the nested subtree. libarchive's la-lint
                # fails every one of these checks exactly as a developer
                # utility should.
                consumed_roots = set()
                # the scan is pairwise over every excluded project x every
                # cmake file, and lws's hundreds of minimal-example projects
                # made the naive shape quadratic — minutes of pure scanning.
                # inverted, it is linear: each file is read once and scanned
                # once for every consumption spelling it carries, and the
                # per-project verdicts become set membership. the evidence
                # vocabulary is the tree's own: find_package/FetchContent
                # naming the project, or namespaced target spellings.
                evidence_names = {}
                evidence_texts = {}
                mention_probe = re.compile(
                    r'(?i)(?:find_package\s*\(\s*"?([A-Za-z0-9_+-]+)|FetchContent_Declare\s*\(\s*"?([A-Za-z0-9_+-]+)|([A-Za-z0-9_+-]+)::)'
                )
                scan_file_parents = {}
                for scan_file in cmake_files:
                    try:
                        scan_file_parents[scan_file] = scan_file.parent.resolve()
                        evidence_texts[scan_file] = spliced_cmake_text(scan_file)
                    except OSError:
                        evidence_texts[scan_file] = ""
                    names = evidence_names.setdefault(scan_file, set())
                    for mention in mention_probe.finditer(evidence_texts[scan_file]):
                        for group in mention.groups():
                            if group:
                                names.add(group)
                for excluded_file in standalone_excluded:
                    try:
                        head_text = excluded_file.read_text(encoding="utf-8", errors="ignore")[:4000]
                    except OSError:
                        continue
                    proj_match = re.search(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_+-]+)", head_text)
                    proj_name = proj_match.group(1) if proj_match else excluded_file.parent.name
                    nested_root = excluded_file.parent.resolve()
                    # the FetchContent/vendored-namespace conventions name the
                    # dependency interchangeably by its project() and by the
                    # directory it lives in — protobuf writes
                    # FetchContent_Declare(googletest) while the nested root
                    # declares project(googletest-distribution), and abseil
                    # consumers spell absl:: target names. both spellings are
                    # the tree's own consumption vocabulary.
                    consumption_names = {proj_name, excluded_file.parent.name}
                    for other_file in cmake_files:
                        if other_file == excluded_file:
                            continue
                        resolved_parent = scan_file_parents.get(other_file)
                        if resolved_parent is not None and (resolved_parent == nested_root or nested_root in resolved_parent.parents):
                            continue
                        if evidence_names.get(other_file, set()) & consumption_names:
                            consumed_roots.add(excluded_file)
                            break
                standalone_excluded = [cf for cf in standalone_excluded if cf not in consumed_roots]
            if standalone_excluded:
                # exclusion is subtree-consistent: the nested project's root
                # file carries the variables every child directory inherits
                # (abseil's ABSL_COMMON_INCLUDE_DIRS lives exactly there), so
                # dropping the root while scanning the children is a
                # guaranteed-broken half-state — the children either stand
                # with their root or fall with it.
                excluded_roots = [cf.parent.resolve() for cf in standalone_excluded]
                parent_resolutions = {}
                def _resolved_parent(cf):
                    resolved = parent_resolutions.get(cf)
                    if resolved is None:
                        resolved = parent_resolutions[cf] = cf.parent.resolve()
                    return resolved
                cmake_files = [
                    cf for cf in cmake_files
                    if not any(
                        _resolved_parent(cf) == excl_root or excl_root in _resolved_parent(cf).parents
                        for excl_root in excluded_roots
                    )
                ]
            # user-defined function vocabulary — googletest's cxx_library
            # lives in cmake/internal_utils.cmake and every target in the
            # tree is created through it. definitions collect across both
            # CMakeLists.txt files and the *.cmake includes they pull in;
            # call sites inline before any parsing pass.
            from .cmake_parse import extract_cmake_functions, inline_cmake_functions, unroll_cmake_foreach, substitute_cmake_sequential
            cmake_functions = {}
            function_sources = list(cmake_files)
            if not in_source_build:
                function_sources.extend(inputs.cmake_modules)
            # the probe-command family is fixed vocabulary, not user
            # functions: a bundled compat copy (libzip carries cmake-compat/
            # CheckSymbolExists.cmake for ancient cmakes) defines the same
            # macro, and inlining it rewrites every check_symbol_exists call
            # site into the module body — destroying the very lines
            # parse_cmake_checks scans for.
            probe_builtin_names = {
                "check_symbol_exists", "check_include_file", "check_include_files",
                "check_include_file_cxx", "check_cxx_symbol_exists",
                "check_function_exists", "check_library_exists", "check_type_size",
                "check_c_source_compiles", "check_cxx_source_compiles",
                "check_struct_has_member", "check_c_source_runs",
                # parse_makefile_am is an emulated contract exactly like the
                # probe builtins: clap reads the Makefile.am truth directly
                # through emulate_parse_makefile_am, and inlining the macro
                # body — ten thousand characters of regex string surgery per
                # call site — corrupts the target scan wholesale (libwebp
                # extracted 2 of 28 targets until the body was excluded).
                "parse_makefile_am",
            }
            for source_file in function_sources:
                try:
                    # the spliced stream for CMakeLists files exactly like
                    # the probe scan: macros defined in include()d modules
                    # execute inline at the include position in cmake, and
                    # a raw read never contains them — libevent's
                    # CHECK_INCLUDE_FILE_CONCAT lives in cmake/Macros.cmake
                    # pulled in by include(Macros), and every header probe
                    # in the tree is spelled through it.
                    fn_text = spliced_cmake_text(source_file) if source_file.name == "CMakeLists.txt" else source_file.read_text(encoding="utf-8", errors="ignore")
                    for fname, fdef in extract_cmake_functions(fn_text).items():
                        if fname.lower() in probe_builtin_names:
                            continue
                        cmake_functions.setdefault(fname, fdef)
                except OSError:
                    continue

            from .cmake_parse import parse_cmake_checks
            from .cmake_parse import capture_cmake_variables as _capture_vars


            def _union_append_scan(text, probe_vars):
                """list-append union scan for the probe pipeline: capture is
                last-wins, and the save/restore epilogue idiom (c-ares
                snapshots CMAKE_EXTRA_INCLUDE_FILES and restores it after
                detection) clobbers the accumulated value before the capture
                reads it. the probe-content truth is the union of everything
                ever appended — evaluation already convicted the false
                branches away, and the build-time probe executor filters
                missing headers tolerantly, so the union is safe over-
                inclusion exactly where last-wins is wrong."""
                import re as _re_union
                unions = {}
                for am in _re_union.finditer(r'(?im)^\s*list\s*\(\s*append\s+([A-Za-z0-9_]+)\s+([^)]+?)\s*\)', text):
                    uname, uvals = am.group(1), am.group(2)
                    additions = [v.strip().strip('"') for v in uvals.split() if v.strip() and not v.strip().startswith("$") and v.strip().upper() not in ("PARENT_SCOPE", "CACHE", "STRING", "BOOL", "PATH", "FILEPATH", "FORCE", "INTERNAL")]
                    if additions:
                        bucket = unions.setdefault(uname, [])
                        for a in additions:
                            if a not in bucket:
                                bucket.append(a)
                # the self-referential set-accumulation idiom: libevent builds
                # EVENT_INCLUDES through set(X ${X} newitem) inside the
                # probe-conditioned include-concat macro — never a list(APPEND
                # in sight, so the append scan reads nothing and the probe
                # headers carry the raw ${EVENT_INCLUDES} reference into
                # execution where it compiles as a literal broken header.
                # the accumulation truth is the same union: everything ever
                # appended, with the self-reference itself filtered out.
                for sm in _re_union.finditer(r'(?im)^\s*set\s*\(\s*([A-Za-z0-9_]+)\s+((?:[^")]|"[^"]*")*?)\s*\)', text):
                    sname, svals = sm.group(1), sm.group(2)
                    if "${" + sname + "}" not in svals:
                        continue
                    additions = [v.strip().strip('"') for v in svals.replace(";", " ").split() if v.strip() and not v.strip().startswith("$") and v.strip().upper() not in ("PARENT_SCOPE", "CACHE", "STRING", "BOOL", "PATH", "FILEPATH", "FORCE", "INTERNAL")]
                    if additions:
                        bucket = unions.setdefault(sname, [])
                        for a in additions:
                            if a not in bucket:
                                bucket.append(a)
                for uname, additions in unions.items():
                    existing = probe_vars.get(uname)
                    if existing is None:
                        probe_vars[uname] = additions
                    else:
                        merged = list(existing) if isinstance(existing, list) else [existing]
                        changed = False
                        for a in additions:
                            if a not in merged:
                                merged.append(a)
                                changed = True
                        if changed:
                            probe_vars[uname] = merged
                return probe_vars

            compile_probe_vocab = set()

            def _extract_probes(facts):
                probes = []
                seen = set()
                for probe_source in function_sources:
                    try:
                        # the spliced stream, not the raw file: xz's tuklib
                        # probes live inside cmake/tuklib_*.cmake modules
                        # pulled in by include(), and a raw read of the root
                        # CMakeLists never contains them — the physmem/cpucores
                        # cascades went completely unprobed exactly here.
                        probe_text = spliced_cmake_text(probe_source) if probe_source.name == "CMakeLists.txt" else probe_source.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    # probes hiding behind the derive-a-name idiom — libevent's
                    # foreach(FILE ${FILES_TO_CHECK}) CHECK_INCLUDE_FILE_CONCAT —
                    # only exist after the same pipeline the target scan sees:
                    # inline the macros, unroll the loops, substitute the
                    # single-valued variables the capture knows.
                    # ordering matters: unroll BEFORE inlining — the loop body
                    # passes ${FILE} as the macro argument, and inlining first
                    # would nest the substitution into ${${FILE}}; unrolling
                    # first makes every call site's argument literal.
                    # conditional branches evaluate first — a windows-only header
                    # inside if(_MSC_VER) must never reach a linux probe. the
                    # facts argument carries probe answers on iteration passes
                    # past the first — curl's epilogue accumulation decides
                    # probe contents conditionally on other probes' answers.
                    from .cmake_parse import evaluate_cmake_fixpoint as _eval_fix
                    probe_text = _eval_fix(probe_text, preset={**merged_options, **_probe_lib_preset}, probe_facts=facts or None, external_assigned=_options_tree_assigned, convict_undefined=True)
                    probe_vars = _union_append_scan(probe_text, _capture_vars(probe_text, base_dir=probe_source.parent))
                    probe_text = unroll_cmake_foreach(probe_text, variables={k: v for k, v in probe_vars.items() if v})
                    # project-defined check_function_exists_* macros —
                    # libarchive's CHECK_FUNCTION_EXISTS_GLIBC family — expand
                    # to try_compile machinery the probe grammar does not
                    # speak, so inlining erases the question entirely. the
                    # naming contract is the extraction: first positional is
                    # the function, second the result variable, exactly like
                    # the cmake builtin they wrap. the glibc-stub nuance they
                    # add — answering false for functions that are merely
                    # stubs — is a legacy-glibc concern modern hosts do not
                    # carry, so the plain function-probe reading is the honest
                    # approximation. scanned pre-inline because the inliner
                    # replaces the call with the body.
                    import re as _re_cfe
                    for cfe_match in _re_cfe.finditer(r'(?im)^\s*check_function_exists_[a-z0-9_]+\s*\(\s*"?([A-Za-z0-9_]+)"?\s+([A-Za-z0-9_]+)', probe_text):
                        if cfe_match.group(2) not in seen:
                            seen.add(cfe_match.group(2))
                            probes.append({"kind": "function", "subject": cfe_match.group(1), "var": cfe_match.group(2)})
                    probe_text = inline_cmake_functions(probe_text, cmake_functions)
                    # scan once right after inlining, before the second
                    # evaluation pass: evaluation joins multiline commands
                    # into single logical lines, and when region markers
                    # drop the surrounding commands can jam onto one physical
                    # line — invisible to the line-anchored probe scanner.
                    # xz's tuklib physmem/cpucores cascades (five sequential
                    # check_c_source_compiles inside one function body)
                    # vanish exactly this way. unioning both scans is safe:
                    # a probe that survives either pass is real cmake
                    # vocabulary, and execution answers it honestly either way.
                    # substitute BEFORE scanning: the derive-a-name idiom
                    # leaves the probe variable itself variable-held
                    # (${HAVE_FILE_DEF} in libevent's concat macro) until the
                    # sequential substitution literalizes the
                    # string(REGEX REPLACE/TOUPPER) chain, and the probe
                    # scanner honestly rejects variable-held names.
                    probe_text = substitute_cmake_sequential(probe_text, base_dir=probe_source.parent, preset={**merged_options, **_probe_lib_preset})
                    from .cmake_parse import scan_compile_probe_vars as _scan_cpvars
                    compile_probe_vocab.update(_scan_cpvars(probe_text))
                    for probe in parse_cmake_checks(probe_text, base_dir=probe_source.parent):
                        if probe["var"] not in seen:
                            seen.add(probe["var"])
                            probes.append(probe)
                    # inlining introduces conditionals that lived inside macro
                    # bodies — c-ares's CARES_EXTRAINCLUDE_IFSET expands to
                    # if(HAVE_X) list(APPEND ...) at every call site, and those
                    # branches never saw the first evaluation pass. convicting
                    # them here (with the same probe facts) is what grows the
                    # probe include accumulation on iteration passes.
                    probe_text = _eval_fix(probe_text, preset={**merged_options, **_probe_lib_preset}, probe_facts=facts or None, external_assigned=_options_tree_assigned, convict_undefined=True)
                    probe_vars = _union_append_scan(probe_text, _capture_vars(probe_text, base_dir=probe_source.parent))
                    # inlining exposes loops that lived INSIDE macro bodies —
                    # libevent's CHECK_SYMBOLS_EXIST iterates its own parameter,
                    # which only becomes a literal foreach after the call site
                    # expands. a second unroll with the refreshed capture is the
                    # exact semantics: the loop is ordinary cmake at that point.
                    probe_text = unroll_cmake_foreach(probe_text, variables={k: v for k, v in probe_vars.items() if v})

                    # sequential substitution IS the semantics — a flat pass
                    # would mislabel every reassigned loop variable backwards
                    # (libevent's HAVE_FILE_DEF chain), so the sequential
                    # evaluator is the only substitution this text sees.
                    probe_text = substitute_cmake_sequential(probe_text, base_dir=probe_source.parent, preset={**merged_options, **_probe_lib_preset})
                    compile_probe_vocab.update(_scan_cpvars(probe_text))
                    for probe in parse_cmake_checks(probe_text, base_dir=probe_source.parent):
                        if probe["var"] not in seen:
                            seen.add(probe["var"])
                            probes.append(probe)
                return probes

            # find_package library results are host truth the probe pipeline's
            # branch decisions read exactly like the target scan does: the
            # OpenSSL-found composition (LIB_LIST insertion inside
            # if(OPENSSL_LIBRARIES)) convicts away entirely when the variable
            # is unknown, and every downstream probe dies with it. seeding the
            # stem vocabulary here mirrors the inherited_vars seeding the
            # target scan already carries — same host filesystem truth.
            from .cmake_parse import find_package_library_stem as _probe_find_stem, find_package_library_stems as _probe_find_stems, scan_find_packages
            _probe_lib_preset = {}
            # find_package presence is host truth the FIRST extraction pass
            # already needs: lws gates its openssl composition behind
            # if(NOT OPENSSL_FOUND) convicting the wrong shape when the
            # answer only arrives on re-probe passes — the region structure
            # ossifies around the first pass's ignorance. the scan is cheap
            # (filesystem probes against a handful of module stems) and the
            # facts merge with probe answers on later passes identically.
            from .cmake_parse import resolve_find_package_host as _probe_find_host
            _find_facts_early = {}
            for cmake_file in cmake_files:
                try:
                    for package in scan_find_packages(spliced_cmake_text(cmake_file)):
                        stem = _probe_find_stem(package)
                        found = _probe_find_host(package)
                        answer = "1" if found else "0"
                        _find_facts_early[f"{package.upper()}_FOUND"] = answer
                        _find_facts_early[f"{package}_FOUND"] = answer
                        if not stem:
                            continue
                        upper = package.upper()
                        _probe_lib_preset.setdefault(f"{upper}_LIBRARY", stem)
                        _probe_lib_preset.setdefault(f"{upper}_LIBRARIES", ";".join(_probe_find_stems(package) or [stem]))
                except OSError:
                    continue

            cmake_probes = _extract_probes(_find_facts_early)
            seen_probe_vars = {p["var"] for p in cmake_probes}

            # the fixed-point probe evaluator: probe answers decide source
            # selection (libevent's if(EVENT__HAVE_WEPOLL) adding the windows
            # shim) exactly the way they decide it upstream, and a static
            # adoption cannot know them without asking the compiler. adoption
            # is already host-truth doctrine — the written manifest is the
            # host build exactly — so answering probes against the host
            # toolchain here is consistent, and the build-time probes still
            # re-verify every answer for the actual target. probes answer
            # each other (a true _GNU_SOURCE flips other probes' header
            # visibility), so the iteration feeds true answers back as -D
            # flags until the set stabilizes — three passes is past every
            # real chain, and the content-keyed cache keeps repeats cheap.
            probe_facts = {}
            try:
                from .toolchains import cached_zig
                from .configure import run_checks
                import tempfile as _tempfile
                zig_path = cached_zig()
                if zig_path and cmake_probes:
                    compiler_command = [zig_path, "cc"]
                    cache_dir = Path(_tempfile.gettempdir()) / "clap-adopt-probes"
                    cache_dir.mkdir(parents=True, exist_ok=True)
                    cache_path = cache_dir / "probe-cache.json"
                    flags = []
                    for _pass in range(3):
                        answers = run_checks(cmake_probes, compiler_command, list(flags), cache_path)
                        if answers == probe_facts and _pass > 0:
                            break
                        probe_facts = dict(answers)
                        flags = [f"-D{var}=1" for var, answer in sorted(answers.items()) if answer == "1"]
                        # re-extract with the answers in hand: probes decide
                        # other probes' contents upstream (curl's epilogue
                        # accumulation appends headers conditionally on what
                        # earlier probes found), so the extraction itself is
                        # a fixed-point question. converged answers with a
                        # changed extraction keep iterating; the pass cap
                        # bounds the cost exactly like the answer loop does.
                        reprobes = _extract_probes(probe_facts)
                        # union, never replace: the facts-carrying evaluation
                        # convicts regions that were unknowable on the first
                        # pass, and a probe extracted once is real cmake
                        # vocabulary however later passes re-read the text —
                        # execution answers it honestly either way. libevent's
                        # accumulative header family (42 EVENT__HAVE_*_H
                        # probes through the CHECK_INCLUDE_FILE_CONCAT
                        # derive-a-name macro) extracted on pass one and then
                        # dropped out of the pass-two re-extraction exactly
                        # here, leaving the generated event-config.h full of
                        # false undefs.
                        if reprobes:
                            known = {p["var"]: i for i, p in enumerate(cmake_probes)}
                            replaced = False
                            for rp in reprobes:
                                if rp["var"] not in known:
                                    cmake_probes.append(rp)
                                    known[rp["var"]] = len(cmake_probes) - 1
                                elif rp != cmake_probes[known[rp["var"]]]:
                                    # whole-dict comparison: an include-kind
                                    # probe's subject is the header name alone
                                    # and the accumulation chain lives in the
                                    # headers list — subject-only comparison
                                    # never fires for exactly the probes the
                                    # fixed-point exists to correct. facts-
                                    # informed re-extraction is strictly
                                    # better informed than the facts-less first
                                    # pass: conditional accumulation gates only
                                    # convict once earlier answers exist, so a
                                    # same-var probe whose body grew (c-ares's
                                    # type-exists sources gaining the header
                                    # accumulation) must replace the stunted
                                    # first-pass spelling — unioning the var
                                    # alone would freeze the wrong probe and
                                    # lock its false answer into the loop.
                                    cmake_probes[known[rp["var"]]] = rp
                                    replaced = True
                            if replaced:
                                probe_facts = {}
            except Exception:
                probe_facts = {}
            # a final-pass replacement leaves the facts wiped: the wipe exists
            # to deny convergence on facts that produced a corrected extraction,
            # but when the pass cap lands exactly on the correcting pass the
            # bake downstream reads an empty truth — every type-size fragment
            # renders blank even though the probes answered. curl-8.11's probe
            # set mutates on all three passes exactly this way. the answering
            # pass is content-cached for every unchanged probe, so the cost of
            # the reconciliation is only the genuinely replaced probes.
            if not probe_facts and cmake_probes:
                try:
                    if zig_path:
                        probe_facts = run_checks(cmake_probes, compiler_command, list(flags), cache_path)
                except Exception:
                    probe_facts = {}
            # derive-a-value probe loops are fixed cmake vocabulary in
            # everything but name: foreach(V ${LIST}) around a source-compiles
            # probe, then if(PROBE) set(TARGET ${V}) break() — the first
            # candidate whose probe compiles wins, which is exactly cmake's
            # own semantics. libjpeg-turbo derives INLINE/HIDDEN this way and
            # the entire tree's jconfigint.h emission hinges on the answer.
            # static extraction cannot model break(), but the probes execute
            # against the host toolchain already — so probe each candidate in
            # list order and bind the first passing one.
            firstmatch_bindings = {}
            try:
                if zig_path:
                    for cmake_file in cmake_files[:8]:
                        try:
                            fm_text = spliced_cmake_text(cmake_file)
                        except OSError:
                            continue
                        for fm in re.finditer(
                            r'(?ims)foreach\s*\(\s*([A-Za-z0-9_]+)\s+\$\{([A-Za-z0-9_]+)\}\s*\)(.*?)endforeach',
                            fm_text,
                        ):
                            loop_var, list_var, loop_body = fm.group(1), fm.group(2), fm.group(3)
                            probe_match = re.search(
                                r'check_(?:c|cxx)_source_compiles\s*\(\s*"((?:[^"\\]|\\.)*)"\s+([A-Za-z0-9_]+)',
                                loop_body,
                            )
                            set_match = re.search(
                                r'if\s*\(\s*([A-Za-z0-9_]+)\s*\)\s*set\s*\(\s*([A-Za-z0-9_]+)\s+\$\{' + re.escape(loop_var) + r'\}\s*\)\s*break\s*\(',
                                loop_body,
                            )
                            if not probe_match or not set_match or set_match.group(1) != probe_match.group(2):
                                continue
                            target_var = set_match.group(2)
                            if target_var in firstmatch_bindings:
                                continue
                            code_template = probe_match.group(1).replace('\\n', '\n').replace('\\"', '"')
                            # candidate list assembly in mutation order: the
                            # initial set() list, list(INSERT ... 0) entries
                            # prepending, list(APPEND) entries appending —
                            # exactly cmake's list semantics read statically.
                            # quote-aware tokenization is load-bearing here:
                            # the candidates are strings with spaces and
                            # parens — "inline __attribute__((always_inline))"
                            # truncates to nonsense under a paren-bound regex
                            # or a whitespace split. the semicolon is cmake's
                            # own list separator inside quoted scalars.
                            def _fm_tokens(text_fragment):
                                tokens = []
                                for piece in re.finditer(r'"([^"]*)"|(\S+)', text_fragment):
                                    token = piece.group(1) if piece.group(1) is not None else piece.group(2)
                                    for sub in token.split(";"):
                                        if sub and not sub.startswith("$"):
                                            tokens.append(sub)
                                return tokens

                            initial = []
                            inserts = []
                            appends = []
                            init_match = re.search(r'(?im)^\s*set\s*\(\s*' + re.escape(list_var) + r'\s+([^\n]*)', fm_text)
                            if init_match:
                                initial = [t for t in _fm_tokens(init_match.group(1)) if t != ")"]
                            for mut in re.finditer(r'(?im)^\s*list\s*\(\s*(INSERT|APPEND)\s+' + re.escape(list_var) + r'\s+([^\n]*)', fm_text):
                                tokens = [t for t in _fm_tokens(mut.group(2)) if t not in ("0", ")")]
                                if mut.group(1) == "INSERT":
                                    # INSERT <list> 0 <items> — each insertion
                                    # lands ahead of the previous one.
                                    inserts = tokens + inserts
                                else:
                                    appends.extend(tokens)
                            candidates = inserts + initial + appends
                            if not candidates:
                                continue
                            fm_probes = []
                            for cand_index, candidate in enumerate(candidates):
                                instantiated = code_template.replace("${" + loop_var + "}", candidate)
                                fm_probes.append({
                                    "kind": "source",
                                    "subject": instantiated,
                                    "var": f"__CLAP_FIRSTMATCH_{target_var}_{cand_index}",
                                })
                            fm_answers = run_checks(fm_probes, compiler_command, [], cache_path)
                            for cand_index, candidate in enumerate(candidates):
                                if fm_answers.get(f"__CLAP_FIRSTMATCH_{target_var}_{cand_index}") == "1":
                                    firstmatch_bindings[target_var] = candidate
                                    break
            except Exception:
                firstmatch_bindings = {}

            # find_package(X) answers are configure-time host truth — the
            # find module searches the system filesystem procedurally, and
            # the static host probe is the same filesystem truth. unlike
            # probe answers they are not build-time-per-target: they belong
            # in capture evaluation exactly as much as in source selection.
            from .cmake_parse import scan_find_packages, resolve_find_package_host
            find_facts = {}
            for cmake_file in cmake_files:
                try:
                    for package in scan_find_packages(spliced_cmake_text(cmake_file)):
                        found = resolve_find_package_host(package)
                        answer = "1" if found else "0"
                        find_facts[f"{package.upper()}_FOUND"] = answer
                        find_facts[f"{package}_FOUND"] = answer
                except OSError:
                    continue
            probe_facts = {**find_facts, **probe_facts}
            # CheckTypeSize's module contract: a successful width probe also
            # defines HAVE_<VAR> — libzip's typedef chain reads exactly those
            # booleans (if(HAVE_INT8_T_LIBZIP) selects int8_t), and without
            # the boolean the chain survives unevaluated into last-wins
            # corruption. a failed/absent probe reads false the same way.
            for probe in cmake_probes:
                if probe.get("kind") == "type_size":
                    answer = probe_facts.get(probe["var"], "")
                    probe_facts.setdefault("HAVE_" + probe["var"], "1" if answer and answer != "0" else "0")
            seen_probe_vars = {p["var"] for p in cmake_probes}

            # directory-scope inheritance: a parent CMakeLists' variables are
            # visible in its add_subdirectory children — zstd defines
            # LIBRARY_DIR at the cmake root and every target path derives
            # from it. files process root-first and each depth accumulates
            # the shallower vocabulary. siblings over-share slightly, which
            # is the honest over-include direction for an adoption artifact.
            from .cmake_parse import capture_cmake_variables
            depth_ordered = sorted(
                cmake_files,
                key=lambda cf: len(cf.parent.relative_to(directory).parts),
            )
            inherited_vars = {}
            # the decided options are configure-time truth for every file in
            # the tree: if(NOT LWS_ONLY_SSPC) only convicts when the option's
            # decided value is visible, and the capture that feeds both
            # inheritance and the upward export overlay dies unknown-region
            # without it — libwebsockets' entire SOURCES accumulation lived
            # behind exactly such gates.
            for opt_key, opt_value in merged_options.items():
                inherited_vars.setdefault(opt_key, ["1" if opt_value else "0"])
            # project() names the project for the whole tree — c-ares spells
            # every library target ${PROJECT_NAME}, and without the seed the
            # variable-named-target resolution drops them wholesale. cmake
            # scopes project() globally per directory, and a subdirectory
            # re-projecting overrides through ordinary capture order.
            for cmake_file in depth_ordered:
                try:
                    proj = re.search(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_+-]+)", spliced_cmake_text(cmake_file))
                except OSError:
                    proj = None
                if proj:
                    inherited_vars.setdefault("PROJECT_NAME", [proj.group(1)])
                    # PROJECT_BINARY_DIR is the configure-time build root —
                    # c-ares writes ares_config.h there verbatim. adoption is
                    # an in-tree operation, so the build root reads as the
                    # project root exactly the way CMAKE_BINARY_DIR-relative
                    # outputs already land in-tree.
                    inherited_vars.setdefault("PROJECT_BINARY_DIR", [str(directory)])
                    inherited_vars.setdefault("CMAKE_BINARY_DIR", [str(directory)])
                    # PROJECT_SOURCE_DIR is the project() directory — the
                    # tree root here — for every file in the descent chain.
                    # without the seed the file-local approximation anchored
                    # public include surfaces at src/lib, and c-ares' entire
                    # interface (include/ares.h) vanished from extraction.
                    inherited_vars.setdefault("PROJECT_SOURCE_DIR", [str(directory)])
                    inherited_vars.setdefault("CMAKE_SOURCE_DIR", [str(directory)])
                    break
            # the configure.ac version vocabulary: cmake trees that also
            # ship autotools read their version truth out of configure.ac's
            # m4_define lines at configure time (pcre2's file(STRINGS)
            # regex loop is the canonical shape) — but the m4_define lines
            # are static text, so the honest extraction reads them directly
            # instead of simulating the loop. uppercase seeding matches the
            # cmake loop's own string(TOUPPER) spelling.
            configure_ac_path = directory / "configure.ac"
            if configure_ac_path.is_file():
                try:
                    ac_text_probe = configure_ac_path.read_text(encoding="utf-8", errors="ignore")
                    for m4_match in re.finditer(r"(?m)^\s*m4_define\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*\[([^\]]*)\]", ac_text_probe):
                        inherited_vars.setdefault(m4_match.group(1).upper(), [m4_match.group(2)])
                except OSError:
                    pass
            # find_file/find_library/find_path are host probes with static
            # answers: the file either exists in the system search space or
            # it does not, and IF(VAR) downstream reads exactly that truth.
            # seeding the host answer keeps fetch.h-class optionals honest —
            # absent on linux means the guard stays false and the code it
            # protects never compiles, matching cmake's own conclusion.
            for fm_var, fm_value in firstmatch_bindings.items():
                inherited_vars.setdefault(fm_var, [fm_value])
            import os as _os_probe
            for cmake_file in cmake_files[:6]:
                try:
                    probe_text = spliced_cmake_text(cmake_file)
                    # the find directives a tree writes inside its own
                    # helper functions exist only after inlining —
                    # wiredtiger's wt_find_library wraps find_library in a
                    # macro every third-party probe dispatches through, and
                    # the host answer seeding below is blind to the wrapped
                    # spelling. inlining is cheap here: the function
                    # vocabulary is already built for the adoption itself.
                    if cmake_functions:
                        probe_text = inline_cmake_functions(probe_text, cmake_functions)
                        # the wrapped spellings hold their targets in
                        # function-local temporaries — wt_find_library emits
                        # find_library(${_name_upper}_LIBRARY ${_libname}),
                        # and only the sequential substitution resolves the
                        # derivation chain into the literal qpl the scan
                        # below can probe the host for.
                        probe_text = substitute_cmake_sequential(probe_text, base_dir=cmake_file.parent)
                except OSError:
                    continue
                for ff in re.finditer(r"(?im)^\s*find_file\s*\(\s*([A-Za-z0-9_]+)\s+(?:NAMES?\s+)?([A-Za-z0-9_./+-]+)", probe_text):
                    var_name, file_name = ff.group(1), ff.group(2)
                    hit = any(_os_probe.path.exists(_os_probe.path.join(d, file_name)) for d in ("/usr/include", "/usr/local/include"))
                    inherited_vars[var_name] = ["1"] if hit else []
                for fl in re.finditer(r"(?im)^\s*find_library\s*\(\s*([A-Za-z0-9_]+)\s+(?:NAMES?\s+)?([A-Za-z0-9_./+-]+)", probe_text):
                    var_name, lib_name = fl.group(1), fl.group(2)
                    hit = any(
                        _os_probe.path.exists(_os_probe.path.join(d, "lib" + lib_name + suffix))
                        for d in ("/usr/lib/x86_64-linux-gnu", "/usr/lib", "/usr/local/lib", "/lib/x86_64-linux-gnu")
                        for suffix in (".so", ".a")
                    )
                    # cmake seeds the PATH, and the path is what consumers
                    # expand into link lines — but a system library in the
                    # standard linker search paths links by name exactly
                    # (-lreadline finds the same .so the path would), so
                    # the name is the honest host truth here. seeding a
                    # truthy placeholder instead poisoned every consumer:
                    # physicsfs linked "1" into nothing and lost readline.
                    inherited_vars[var_name] = [lib_name] if hit else []
                for fp in re.finditer(r"(?im)^\s*find_path\s*\(\s*([A-Za-z0-9_]+)\s+(?:NAMES?\s+)?([A-Za-z0-9_./+-]+)", probe_text):
                    # find_path is the header twin of find_library — the
                    # wrapped probe idiom (wt_find_library) gates its
                    # imported-target composition on BOTH answers, and an
                    # unseeded path variable strands the whole conjunction
                    # unknown even when the library answer convicted.
                    var_name, header_name = fp.group(1), fp.group(2)
                    hit = any(
                        _os_probe.path.exists(_os_probe.path.join(d, header_name))
                        for d in ("/usr/include", "/usr/local/include")
                    )
                    inherited_vars[var_name] = ["1"] if hit else []
                import subprocess as _sp_probe
                for pc in re.finditer(r"(?im)^\s*pkg_check_modules\s*\(\s*([A-Za-z0-9_]+)\s+([^\n)]*)\)", probe_text):
                    # pkg_check_modules(VAR ... <module>) — the answer is
                    # the host pkg-config database. the module list sits at
                    # the tail after the keywords; probing every token is
                    # the honest read since modules are ANDed by pkg-config.
                    var_name = pc.group(1)
                    tokens = [t for t in pc.group(2).split() if t not in (
                        "QUIET", "REQUIRED", "IMPORTED_TARGET", "GLOBAL", "NO_CMAKE_PATH",
                        "NO_CMAKE_ENVIRONMENT_PATH", "IMPORTED_TARGET_SUFFIX",
                    ) and not t.startswith("$") and re.match(r"^[A-Za-z0-9_./+-]+$", t)]
                    modules = [t for t in tokens if not re.match(r"^[<>=]", t) and t not in ("STATIC", "LTO")]
                    if not modules:
                        continue
                    hit = True
                    for module in modules:
                        try:
                            if _sp_probe.run(["pkg-config", "--exists", module], capture_output=True, timeout=5).returncode != 0:
                                hit = False
                                break
                        except (OSError, _sp_probe.TimeoutExpired):
                            hit = False
                            break
                    inherited_vars[var_name + "_FOUND"] = ["1"] if hit else []
            # a found package seeds its conventional library variables with
            # the system stem — target_link_libraries(png ${ZLIB_LIBRARY})
            # is the canonical idiom, and the real FindZLIB module assigns
            # exactly that path. the stem form (-lz) is the portable truth
            # for the host system search space.
            from .cmake_parse import find_package_library_stem as _find_stem
            for cmake_file in depth_ordered:
                try:
                    for package in scan_find_packages(spliced_cmake_text(cmake_file)):
                        stem = _find_stem(package)
                        if stem:
                            upper = package.upper()
                            inherited_vars.setdefault(f"{upper}_LIBRARY", [stem])
                            # the plural is the module's full link set —
                            # OpenSSL seeds ssl+crypto, single-library
                            # modules seed their stem alone.
                            from .cmake_parse import find_package_library_stems as _find_stems
                            stems = _find_stems(package) or [stem]
                            inherited_vars.setdefault(f"{upper}_LIBRARIES", stems)
                            # multi-library modules also seed per-library
                            # variables — FindOpenSSL sets OPENSSL_SSL_LIBRARY
                            # and OPENSSL_CRYPTO_LIBRARY alongside the plural,
                            # and libarchive's crypto composition reads exactly
                            # the per-library spelling. cmake truth assigns the
                            # library path; the stem is the portable truth for
                            # the host system search space exactly as above.
                            if len(stems) > 1:
                                for per_stem in stems:
                                    inherited_vars.setdefault(f"{upper}_{per_stem.upper()}_LIBRARY", [per_stem])
                                    # the plural per-library spelling is the
                                    # same module truth — FindOpenSSL exports
                                    # OPENSSL_CRYPTO_LIBRARIES alongside the
                                    # singular, and picotls links exactly that
                                    # spelling. it is a list-valued variable
                                    # in cmake, hence the list seed.
                                    inherited_vars.setdefault(f"{upper}_{per_stem.upper()}_LIBRARIES", [per_stem])
                except OSError:
                    continue
            # include() is textual inclusion in cmake: assignments made in a
            # tree module execute in the same stream as the including file.
            # the tree-wide union of assigned names feeds the conviction
            # rule so per-file scans never convict a name a module owns.
            from .cmake_parse import scan_cmake_assigned_names as _scan_assigned
            tree_assigned = set()
            for cmake_file in depth_ordered:
                try:
                    tree_assigned.update(_scan_assigned(spliced_cmake_text(cmake_file)))
                except OSError:
                    continue
            file_vars = {}
            file_captures = {}
            file_exports = {}
            for cmake_file in depth_ordered:
                file_vars[cmake_file] = dict(inherited_vars)
                try:
                    # the curl/libssh2 shape: the canonical source list lives
                    # in Makefile.inc next to the cmake file, included through
                    # a configure-time conversion step. the make-syntax
                    # assignment vocabulary is fixed — read it directly as
                    # directory-local presets.
                    preset = dict(inherited_vars)
                    makefile_inc = cmake_file.parent / "Makefile.inc"
                    if makefile_inc.is_file():
                        from .cmake_parse import parse_makefile_inc
                        for key, value in parse_makefile_inc(makefile_inc.read_text(encoding="utf-8", errors="ignore")).items():
                            preset.setdefault(key, value)
                        file_vars[cmake_file] = dict(preset)
                    # the parse_makefile_am contract: libwebp's cmake reads
                    # its source lists out of the automake files at configure
                    # time. the emulation is upstream-faithful by construction
                    # — same regexes, same limitations.
                    try:
                        from .cmake_parse import emulate_parse_makefile_am
                        for key, value in emulate_parse_makefile_am(spliced_cmake_text(cmake_file), cmake_file.parent).items():
                            preset.setdefault(key, value)
                            file_vars[cmake_file] = dict(preset)
                    except OSError:
                        pass
                    # the inheritance capture reads conditionally-evaluated
                    # text exactly like the target scan does — otherwise dead
                    # branches accumulate into inherited list variables (curl's
                    # CURL_LIBS swept CoreFoundation/wldap32 into every child
                    # target's link line on linux).
                    from .cmake_parse import evaluate_cmake_fixpoint as _eval_fix_inh, cmake_unconditional_text as _uncond_inh
                    # probe-gated assignments inside unknown regions must not
                    # exist in the inheritance at all: real cmake executes
                    # set() conditionally, and reading the unevaluated survival
                    # invents values — c-ares baked windows-only CARES_HAVE_
                    # constants into every configure entry exactly this way.
                    # same contract as configure capture: convict what the
                    # tree never assigns, then drop what stays unknown.
                    _inh_inlined = inline_cmake_functions(spliced_cmake_text(cmake_file), cmake_functions)
                    _inh_uncond = _uncond_inh(_eval_fix_inh(_inh_inlined, preset=preset, preserve_unknown=True, probe_facts=probe_facts, external_assigned=tree_assigned, convict_undefined=True, probe_vocabulary=(frozenset(probe_facts) | frozenset(compile_probe_vocab)) if probe_facts is not None else None))
                    export_names = set()
                    # cmake execution truth: a child scope is born with every
                    # parent variable already expanded at the parent's own
                    # execution point. capturing the child without that
                    # inheritance expands embedded parent references to empty
                    # — catch2's set(SOURCES_DIR ${CATCH_DIR}/src/catch2) in
                    # the root was correct, but the child's ${SOURCES_DIR}/
                    # benchmark entries baked as /benchmark/... because the
                    # capture ran before the descent overlay existed. depth
                    # ordering guarantees ancestors captured already; thread
                    # their values into the capture preset, nearest scope
                    # first, exactly like the later descent overlay.
                    _capture_preset = dict(preset)
                    try:
                        _anc_chain = []
                        _cursor = cmake_file.parent.resolve()
                        while True:
                            _parent = _cursor.parent
                            if _parent == _cursor:
                                break
                            _anc_chain.append(_parent)
                            _cursor = _parent
                            if _parent == directory.resolve():
                                break
                        _by_dir = {}
                        for _done_file, _done_cap in file_captures.items():
                            _by_dir.setdefault(_done_file.parent.resolve(), _done_cap)
                        for _anc in _anc_chain:
                            _anc_cap = _by_dir.get(_anc)
                            if not _anc_cap:
                                continue
                            for _ak, _av in _anc_cap.items():
                                _capture_preset.setdefault(_ak, list(_av) if isinstance(_av, list) else _av)
                    except OSError:
                        pass
                    captured = capture_cmake_variables(
                        _inh_uncond,
                        base_dir=cmake_file.parent,
                        preset_vars=_capture_preset,
                        probe_facts=probe_facts,
                        export_names=export_names,
                    )
                    # the filelist-manifest truth is evaluation-independent —
                    # the manifest file and the host tags are fixed — but the
                    # evaluation consumes the very foreach shape the
                    # recognition reads, so it must be harvested from the
                    # pre-evaluation stream: wiredtiger's wt_sources exists
                    # only here, and every target spelled through it is
                    # hollow without the supplement.
                    from .cmake_parse import capture_cmake_filelist_manifests as _fl_inh
                    _fl_vars = dict(captured)
                    _fl_vars.setdefault("CMAKE_CURRENT_LIST_DIR", [str(cmake_file.parent)])
                    _fl_vars.setdefault("CMAKE_CURRENT_SOURCE_DIR", [str(cmake_file.parent)])
                    for _fl_key, _fl_entries in _fl_inh(_inh_inlined, base_dir=cmake_file.parent, variables=_fl_vars).items():
                        _fl_existing = captured.get(_fl_key)
                        if not _fl_existing or not any(str(v).strip() for v in _fl_existing):
                            captured[_fl_key] = _fl_entries
                    # the sequential harvest for inheritance: accumulation
                    # chains compute only under ordered evaluation, and the
                    # variables they produce travel exactly through the
                    # parent-child inheritance — nghttp2's PACKAGE_VERSION_NUM
                    # is computed in the root file (the HexVersion nibble
                    # walk) and consumed by configure_file in lib/includes.
                    # harvest-only-missing, same contract as the configure
                    # capture's own sequential pass.
                    from .cmake_parse import substitute_cmake_sequential as _seq_inh, unroll_cmake_foreach as _unroll_inh
                    _inh_unrolled = _unroll_inh(_inh_uncond, variables={k: v[0] if isinstance(v, list) and len(v) == 1 else v for k, v in captured.items()})
                    _inh_seq = _seq_inh(_inh_unrolled, base_dir=cmake_file.parent)
                    if _inh_seq != _inh_unrolled:
                        for seq_key, seq_values in capture_cmake_variables(_inh_seq, base_dir=cmake_file.parent, preset_vars=preset).items():
                            if len(seq_values) != 1:
                                continue
                            # harvest over the missing AND over the
                            # unresolvable: the flat capture of an
                            # accumulation chain reads the accumulator's
                            # final mutation as indirection junk or the "0x"
                            # fossil the math chain seeds — neither is a
                            # captured value, and the sequential truth is
                            # exact where it computes.
                            existing = captured.get(seq_key)
                            existing_flat = [str(v) for v in existing] if existing else []
                            fossil = len(existing_flat) == 1 and existing_flat[0] in ("0x", "")
                            if existing is None or fossil or any("$" in v for v in existing_flat):
                                captured[seq_key] = seq_values
                    # plain set() variables never escape their directory
                    # scope sideways — only the descent-chain rebuild below
                    # propagates them, exactly the way cmake scopes nested
                    # directories. the shared pool keeps probe seeds and
                    # option truth plus explicit PARENT_SCOPE exports.
                    for key, value in captured.items():
                        if key in export_names:
                            inherited_vars.setdefault(key, value)
                    # the file's own capture belongs in its own scan preset:
                    # file_vars was snapshotted from the parent inheritance
                    # before this file executed, and while most variable-held
                    # source lists resolve through the scan's internal
                    # capture, evaluation-independent harvested truth — the
                    # filelist manifests — exists in no text the scan ever
                    # reads. setdefault keeps the parent's nearer truth for
                    # same-named scalars, matching the inheritance contract.
                    _own_scan = file_vars.get(cmake_file)
                    if _own_scan is not None:
                        for key, value in captured.items():
                            _own_scan.setdefault(key, value)
                    file_captures[cmake_file] = captured
                    file_exports[cmake_file] = export_names
                except OSError:
                    continue
            # cmake scoping truth: a subdirectory inherits its PARENT chain's
            # scope at descent time — never a sibling's. the flat
            # inherited_vars accumulation above leaks every captured variable
            # sideways into unrelated directories (src/utilities' sources
            # list landed in test/utility and wiredtiger's test_util target
            # rooted zero real files), so the per-file baseline is rebuilt
            # along the actual descent chain: probe seeds first, then each
            # ancestor's capture root-downward, the nearest scope winning.
            _base_seeds = {}
            for _seed_key, _seed_value in inherited_vars.items():
                _base_seeds[_seed_key] = list(_seed_value) if isinstance(_seed_value, list) else _seed_value
            _dir_captures = {}
            for _cf, _cap in file_captures.items():
                _dir_captures[_cf.parent.resolve()] = _cap
            for cmake_file in depth_ordered:
                try:
                    ancestors = []
                    cursor = cmake_file.parent.resolve()
                    while True:
                        parent = cursor.parent
                        if parent == cursor:
                            break
                        ancestors.append(parent)
                        cursor = parent
                        if parent == directory.resolve():
                            break
                except OSError:
                    continue
                baseline = {key: (list(value) if isinstance(value, list) else value) for key, value in _base_seeds.items()}
                chain = [anc for anc in reversed(ancestors) if anc in _dir_captures]
                for anc in chain:
                    for key, value in _dir_captures[anc].items():
                        baseline[key] = list(value) if isinstance(value, list) else value
                own = file_captures.get(cmake_file) or {}
                for key, value in own.items():
                    baseline.setdefault(key, list(value) if isinstance(value, list) else value)
                overlay = file_vars.get(cmake_file)
                if overlay is not None:
                    for key, value in baseline.items():
                        overlay.setdefault(key, value)
            tree_exported = {}
            # upward export flow: cmake executes add_subdirectory children in
            # a child scope and mutations escape only through explicit
            # set(X ... PARENT_SCOPE) exports — libwebsockets accumulates its
            # whole SOURCES list in lib/core+misc+system children and consumes
            # it in lib/CMakeLists.txt's add_library, libjpeg-turbo gates
            # SIMD in a child the same way. the flat per-file scan never ran
            # the child stream, so the parent's ${SOURCES} read empty and the
            # target harvest dropped the library wholesale. overlay every
            # descendant capture into the ancestor's preset: setdefault keeps
            # the file's own anchors dominant, lists concatenate across
            # siblings in scan order — the over-include direction the rest of
            # the inheritance contract already chose deliberately.
            for cmake_file in depth_ordered:
                try:
                    ancestor_parts = len(cmake_file.parent.relative_to(directory).parts)
                except ValueError:
                    continue
                descendants = [
                    other for other in depth_ordered
                    if other != cmake_file
                    and len(other.parent.relative_to(directory).parts) > ancestor_parts
                    and cmake_file.parent in other.parent.parents
                ]
                if not descendants:
                    continue
                overlay = file_vars.get(cmake_file)
                if overlay is None:
                    continue
                upward = {}
                for desc in descendants:
                    desc_exports = file_exports.get(desc) or set()
                    for key, value in (file_captures.get(desc) or {}).items():
                        if key.startswith("CMAKE_") or key.startswith("PROJECT"):
                            continue
                        if key not in desc_exports:
                            # cmake truth is exact here: a child-scope
                            # mutation escapes upward only through an
                            # explicit set(X ... PARENT_SCOPE) — everything
                            # else dies with the child scope when the
                            # add_subdirectory returns. flooding the parent
                            # with child-local helpers corrupts same-named
                            # parent variables (jpeg-turbo's WITH_SIMD reads
                            # the export, not the child's scratch).
                            continue
                        if key in upward:
                            merged = list(upward[key])
                            for piece in value:
                                if piece not in merged:
                                    merged.append(piece)
                            upward[key] = merged
                        else:
                            upward[key] = list(value)
                for key, value in upward.items():
                    tree_exported.setdefault(key, value)
                    # accumulation lists merge — the parent's own appends and
                    # every descendant export are the same list in cmake's
                    # execution order, and setdefault would strand the child
                    # pieces behind the parent's partial first-seed. scalars
                    # keep the parent's own reading (setdefault semantics):
                    # a same-named scalar in parent scope is the nearer truth.
                    existing = overlay.get(key)
                    if existing is None:
                        overlay[key] = list(value)
                    elif len(value) > 1 or len(existing) > 1:
                        merged = list(existing)
                        for piece in value:
                            if piece not in merged:
                                merged.append(piece)
                        overlay[key] = merged
                    else:
                        # scalar exports override: everything in the preset
                        # is inherited seed or option default, never the
                        # parent file's own truth (that lives in its text),
                        # and the export is the execution's final answer —
                        # jpeg-turbo's set(WITH_SIMD 0 PARENT_SCOPE) must
                        # defeat the option default TRUE exactly here.
                        overlay[key] = list(value)
            all_target_names = set()
            # tree-wide alias truth: add_library(x ALIAS y) declarations resolve
            # cross-file consumer edges — the namespace heuristic is a guess,
            # the declaration is the tree's own spelling.
            tree_aliases = {}
            for _alias_file in cmake_files:
                try:
                    _alias_text = spliced_cmake_text(_alias_file)
                    # macro-generated aliases exist only past inlining and
                    # evaluation: abseil declares add_library(absl::strings
                    # ALIAS absl_strings) inside absl_cc_library with both
                    # sides variable-held, and the namespace-base heuristic
                    # can never guess it — the target is absl_strings, not
                    # strings. the fixpoint is memoized against the same
                    # inlined text the target scan evaluates anyway, so the
                    # harvest costs the expansion once per tree, not per pass.
                    _alias_inlined = inline_cmake_functions(_alias_text, cmake_functions)
                    if _alias_inlined != _alias_text:
                        from .cmake_parse import evaluate_cmake_fixpoint as _eval_for_alias
                        _alias_text = substitute_cmake_sequential(_eval_for_alias(_alias_inlined, convict_undefined=True, drop_dead=True))
                    for _am in re.finditer(r'(?im)^\s*add_library\s*\(\s*([A-Za-z0-9_:+.-]+)\s+ALIAS\s+([A-Za-z0-9_:+.-]+)', _alias_text):
                        # over-include order-of-text: mutually exclusive
                        # if/else alias branches both match, and cmake's
                        # execution picks exactly one — wiredtiger's
                        # if(TARGET) guard falls to the else branch whose
                        # spelling is the LATER one, so last-writer-wins is
                        # the honest approximation where setdefault would
                        # take the dead branch.
                        tree_aliases[_am.group(1)] = _am.group(2)
                except OSError:
                    continue
            for cmake_file in depth_ordered:
                try:
                    for target in parse_cmake_targets(
                        inline_cmake_functions(spliced_cmake_text(cmake_file), cmake_functions),
                        base_dir=cmake_file.parent,
                        preset_vars=file_vars.get(cmake_file),
                        probe_facts=probe_facts,
                        external_assigned=tree_assigned,
                        # the name harvest must convict exactly what the target
                        # scan convicts: option-gated library declarations
                        # (c-ares's IF(CARES_SHARED) add_library) are invisible
                        # without the options, every cross-file link edge to
                        # them then fails the literal fallback, and the system-
                        # library scan downstream eats the sibling name into a
                        # bogus -l flag.
                        external_options=merged_options,
                        # interface shells harvest too: a consumer files away
                        # from the declaration links absl::absl_check exactly,
                        # and the cross-file resolution needs the zero-source
                        # target in the vocabulary before the tree-wide
                        # forwarding expansion can rewrite the edge onto the
                        # artifact-carrying leaves.
                        include_interface=True,
                    ):
                        all_target_names.add(target["name"])
                except OSError:
                    continue
            # tree-wide raw declaration vocabulary: the names the tree
            # declares as targets anywhere, dead regions included — a
            # consumer's guarded reference to one of them is never a
            # system library, and the classification needs the raw scan
            # because the live extraction correctly omits the dead ones.
            tree_declared_names = set()
            # the raw vocabulary scan reads every CMakeLists.txt in the tree —
            # harness-skipped files included — because its purpose is exactly
            # the names live extraction never reaches: windows_shim is declared
            # in a directory that correctly stays skipped on linux, and that
            # is precisely why its references must not decay into -l phantoms.
            for _decl_file in directory.rglob("CMakeLists.txt"):
                try:
                    _decl_text = _decl_file.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for _dm in re.finditer(r"(?im)^\s*add_(?:library|executable)\s*\(\s*([A-Za-z0-9_+.-]+)([^)]*)", _decl_text):
                    if "IMPORTED" not in _dm.group(2).upper():
                        tree_declared_names.add(_dm.group(1))
            # echo-only custom commands are fixed-vocabulary codegen: curl's
            # perl-less fallback writes tool_hugehelp.c as a sequence of
            # cmake -E echo lines into a redirection, and the output unit is
            # ordinary source the target list names explicitly. any command
            # in the block that is not an echo (perl/python/shell) is real
            # codegen clap does not execute, and the output stays unwritten —
            # the define gating it upstream is the tree's own honest answer.
            # macro-wrapped codegen is invisible in the raw file spelling:
            # libzip's generate_command_table macro body holds the actual
            # add_custom_command, and only the inlined text carries it with
            # the invocation's literal arguments bound. harvesting the
            # vocabulary tree-wide mirrors how macros travel downward.
            from .cmake_parse import extract_cmake_functions as _cc_extract, inline_cmake_functions as _cc_inline
            _cc_vocab = {}
            for _vf in depth_ordered:
                try:
                    _cc_vocab.update(_cc_extract(spliced_cmake_text(_vf)))
                except OSError:
                    continue
            for cmake_file in depth_ordered:
                try:
                    cc_text = spliced_cmake_text(cmake_file)
                except OSError:
                    continue
                cc_text = _cc_inline(cc_text, _cc_vocab)
                # codegen define values are computed chains: libzip's
                # -DSOURCES=${SOURCES_ABS_ESCAPED} resolves through a
                # foreach accumulation plus a string(REPLACE) escaping —
                # straight-line exact once the loops are replayed and the
                # fixed-vocabulary assignments evaluated in order, which is
                # precisely what the unroll+sequential pair already proves
                # in the probe pipeline.
                from .cmake_parse import unroll_cmake_foreach as _cc_unroll, substitute_cmake_sequential as _cc_seq
                try:
                    cc_text = _cc_unroll(cc_text, variables={})
                except Exception:
                    cc_text = cc_text  # unroll failure keeps the inlined text
                # anchor truth is split in cmake: PROJECT_SOURCE_DIR is the
                # tree root wherever the file lives, while
                # CMAKE_CURRENT_SOURCE_DIR is the file's own directory — the
                # -P script path in libzip spells the first and the output
                # paths spell the second, so seeding both from one guess
                # misplaces every subdir file's references.
                try:
                    cc_text = _cc_seq(cc_text, base_dir=cmake_file.parent, preset={
                        "PROJECT_SOURCE_DIR": str(directory),
                        "CMAKE_SOURCE_DIR": str(directory),
                        "CMAKE_BINARY_DIR": str(directory),
                        "PROJECT_BINARY_DIR": str(directory),
                    })
                except Exception:
                    # an evaluation blowup in one file is not a verdict on the
                    # rest of the tree — the inlined text still carries the
                    # literal-argument blocks for every other file.
                    pass
                for cc_match in re.finditer(r"(?is)add_custom_(?:command|target)\s*\(", cc_text):
                    depth_cc = 0
                    scan_pos = cc_match.end() - 1
                    block_end = None
                    in_quotes_cc = False
                    pos = scan_pos
                    while pos < len(cc_text):
                        ch = cc_text[pos]
                        if ch == "\\":
                            pos += 2
                            continue
                        if ch == '"':
                            in_quotes_cc = not in_quotes_cc
                        elif not in_quotes_cc:
                            if ch == "(":
                                depth_cc += 1
                            elif ch == ")":
                                depth_cc -= 1
                                if depth_cc == 0:
                                    block_end = pos
                                    break
                        pos += 1
                    if block_end is None:
                        continue
                    block = cc_text[cc_match.end():block_end]
                    output_match = re.match(r'\s*(?i:OUTPUT)\s+"?((?:\$\{[A-Za-z0-9_]+\}/)?[A-Za-z0-9_./+@-]+)"?', block)
                    if not output_match:
                        # add_custom_target carries no OUTPUT token — the
                        # script-mode codegen shape names its artifact in the
                        # -DOUT define or the BYPRODUCTS list instead:
                        # libwebsockets' lws_build_hash.h is the canonical
                        # shape, a custom target rerunning git describe at
                        # build time.
                        out_define = re.search(r'"?-DOUT=\$\{(?:PROJECT|CMAKE_CURRENT)_BINARY_DIR\}/([A-Za-z0-9_.+@-]+)"?', block)
                        byproducts = re.search(r'(?is)\bBYPRODUCTS\s+"?\$\{(?:PROJECT|CMAKE_CURRENT)_BINARY_DIR\}/([A-Za-z0-9_.+@-]+)"?', block)
                        derived = (out_define or byproducts)
                        if not derived:
                            continue
                        output_name = derived.group(1)
                    else:
                        output_name = output_match.group(1)
                    # binary-dir anchored outputs land next to the declaring
                    # file in clap's in-tree configure truth — the same
                    # rooting configure_file outputs already follow.
                    for anchor_prefix in ("${CMAKE_CURRENT_BINARY_DIR}/", "${CMAKE_CURRENT_SOURCE_DIR}/", "${PROJECT_BINARY_DIR}/"):
                        if output_name.startswith(anchor_prefix):
                            output_name = output_name[len(anchor_prefix):]
                            break
                    # post-evaluation outputs arrive rooted: the sequential
                    # pass resolves ${CMAKE_CURRENT_BINARY_DIR}/x.h into the
                    # absolute spelling, which is the same artifact the
                    # anchor-prefix stripping above handles for the
                    # unevaluated spelling. rooting back under the declaring
                    # directory recovers the plain relative name both mean.
                    if output_name.startswith("/"):
                        for root_anchor in (str(cmake_file.parent) + "/", str(directory) + "/"):
                            if output_name.startswith(root_anchor):
                                output_name = output_name[len(root_anchor):]
                                break
                    if "/" in output_name or output_name.startswith(".") or "$" in output_name:
                        continue
                    echo_steps = []
                    echo_only = True
                    for cmd_match in re.finditer(r'(?is)\bCOMMAND\s+(.*?)(?=\bCOMMAND\s+|\bDEPENDS\s+|\bVERBATIM|\bWORKING_DIRECTORY|\bMAIN_DEPENDENCY|\bBYPRODUCTS|\bCOMMENT|\bALL\b|$)', block):
                        cmd_text = cmd_match.group(1).strip()
                        echo_match = re.match(
                            r'^"?\$\{CMAKE_COMMAND\}"?\s+-E\s+echo\s+((?:[^>]|>(?!>))*)(>>?)\s*"?([A-Za-z0-9_./+@-]+)"?\s*$',
                            cmd_text,
                        )
                        if not echo_match:
                            echo_only = False
                            break
                        payload_raw = echo_match.group(1).strip()
                        redirect = echo_match.group(2)
                        target_name = echo_match.group(3)
                        if target_name != output_name:
                            echo_only = False
                            break
                        payload_parts = re.findall(r'"((?:[^"\\]|\\.)*)"', payload_raw)
                        if payload_parts:
                            payload = " ".join(payload_parts)
                        else:
                            payload = payload_raw.strip()
                        payload = payload.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
                        echo_steps.append((redirect, payload))
                    if not echo_only or not echo_steps:
                        # cmake -P script codegen: the custom command invokes
                        # cmake itself in script mode — zip_err_str.c is the
                        # canonical shape (libzip parses its own headers into
                        # the error-string table). cmake IS the exact
                        # interpreter of that script, and adoption is the
                        # configure step: running it reproduces the truth
                        # with zero approximation. the trust contract is the
                        # same one adoption already holds — the tree's probe
                        # translation units compile and link here, and cmake
                        # configure of this tree would execute the script
                        # verbatim. gated on a host cmake binary: without one
                        # the output honestly stays unwritten.
                        pcs_defines = []
                        pcs_script = None
                        pcs_only = True
                        for cmd_match in re.finditer(r'(?is)\bCOMMAND\s+(.*?)(?=\bCOMMAND\s+|\bDEPENDS\s+|\bVERBATIM|\bWORKING_DIRECTORY|\bMAIN_DEPENDENCY|\bBYPRODUCTS|\bCOMMENT|\bALL\b|$)', block):
                            cmd_text = cmd_match.group(1).strip()
                            normalized_cmd = re.sub(r"\s+", " ", cmd_text)
                            pcs_match = re.match(
                                r'^"?\$\{CMAKE_COMMAND\}"?\s+((?:"?-D[^"\s]+"?\s+)*)"?-P"?\s+"?([^"\s]+\.cmake)"?\s*$',
                                normalized_cmd,
                            )
                            if not pcs_match:
                                pcs_only = False
                                break
                            for def_match in re.finditer(r'"?(-D[^"\s]+)"?', pcs_match.group(1) or ""):
                                pcs_defines.append(def_match.group(1)[2:])
                            pcs_script = pcs_match.group(2)
                        # interpreter-script codegen: the custom command
                        # runs the tree's own perl/python generator —
                        # mbedtls's generate_errors.pl scanning its headers
                        # into error.c is the canonical shape. the trust
                        # contract is the same one cmake -P already holds:
                        # cmake configure of this tree would execute the
                        # script verbatim, and adoption is the configure
                        # step. gated on the script existing in-tree, every
                        # argument literal after evaluation, and the output
                        # artifact inside the tree — anything else stays
                        # honestly unwritten.
                        script_invocations = []
                        script_only = True
                        for cmd_match in re.finditer(r'(?is)\bCOMMAND\s+(.*?)(?=\bCOMMAND\s+|\bDEPENDS\s+|\bVERBATIM|\bWORKING_DIRECTORY|\bMAIN_DEPENDENCY|\bBYPRODUCTS|\bCOMMENT|\bALL\b|$)', block):
                            normalized_script_cmd = re.sub(r"\s+", " ", cmd_match.group(1).strip())
                            script_match = re.match(
                                r'^"?(?:\$\{(?:[A-Za-z0-9_]*(?:PERL|PYTHON)[A-Za-z0-9_]*)\}|perl|python3?|/usr/bin/(?:perl|python3?))"?\s+"?([^"\s]+\.(?:pl|py))"?\s*(.*?)$',
                                normalized_script_cmd,
                            )
                            if not script_match:
                                script_only = False
                                break
                            script_args = script_match.group(2).strip()
                            if "${" in script_match.group(1) or (script_args and "${" in script_args):
                                script_only = False
                                break
                            script_invocations.append((script_match.group(1), script_args))
                        if script_only and script_invocations and not (pcs_only and pcs_script):
                            import shutil as _shutil2
                            for script_rel, script_args in script_invocations:
                                try:
                                    script_candidate = Path(script_rel)
                                    if not script_candidate.is_absolute():
                                        script_candidate = (cmake_file.parent / script_rel)
                                    resolved_script = script_candidate.resolve()
                                    if not resolved_script.is_file():
                                        alt = (directory / script_rel).resolve()
                                        if alt.is_file():
                                            resolved_script = alt
                                        else:
                                            continue
                                    if not str(resolved_script).startswith(str(directory.resolve())):
                                        continue
                                    interpreter = "perl" if script_rel.endswith(".pl") else "python3"
                                    if not _shutil2.which(interpreter):
                                        continue
                                    argv = [interpreter, str(resolved_script)]
                                    for arg_piece in re.finditer(r'"((?:\\.|[^"\\])*)"|(\S+)', script_args):
                                        piece = arg_piece.group(1) if arg_piece.group(1) is not None else arg_piece.group(2)
                                        if piece:
                                            argv.append(piece)
                                    out_path = cmake_file.parent / output_name
                                    if out_path.exists():
                                        continue
                                    subprocess.run(
                                        argv,
                                        cwd=str(cmake_file.parent),
                                        capture_output=True,
                                        timeout=120,
                                    )
                                except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
                                    continue
                        if pcs_only and pcs_script:
                            import shutil as _shutil
                            cmake_bin = _shutil.which("cmake")
                            if cmake_bin:
                                try:
                                    out_path = cmake_file.parent / output_name
                                    if not out_path.exists():
                                        script_path = pcs_script
                                        for prefix in ("${PROJECT_SOURCE_DIR}/", "${CMAKE_SOURCE_DIR}/", "${CMAKE_CURRENT_SOURCE_DIR}/"):
                                            if script_path.startswith(prefix):
                                                script_path = script_path[len(prefix):]
                                                break
                                        resolved_script = (directory / script_path).resolve() if not script_path.startswith("/") else Path(script_path)
                                        if not resolved_script.is_file():
                                            resolved_script = (cmake_file.parent / script_path).resolve()
                                        if resolved_script.is_file():
                                            env_args = [cmake_bin]
                                            for define in pcs_defines:
                                                define = define.strip('"')
                                                # the tree spells its own
                                                # anchors as variable
                                                # references — libzip passes
                                                # -DPROJECT_SOURCE_DIR=
                                                # ${PROJECT_SOURCE_DIR} — and
                                                # the script mode interpreter
                                                # reads them as cmake
                                                # variables, not environment.
                                                # adoption's anchor truth is
                                                # the tree root exactly.
                                                define = define.replace("${PROJECT_SOURCE_DIR}", str(directory))
                                                define = define.replace("${CMAKE_SOURCE_DIR}", str(directory))
                                                define = define.replace("${PROJECT_BINARY_DIR}", str(cmake_file.parent))
                                                define = define.replace("${CMAKE_CURRENT_BINARY_DIR}", str(cmake_file.parent))
                                                define = define.replace("${CMAKE_CURRENT_SOURCE_DIR}", str(cmake_file.parent))
                                                if "=" in define and "$" not in define:
                                                    # the \; escaping in the
                                                    # tree's spelling exists
                                                    # for the OUTER cmake
                                                    # custom-command layer —
                                                    # the list survives being
                                                    # one shell argument that
                                                    # way. invoking cmake -P
                                                    # directly through execvp
                                                    # has no such layer: the
                                                    # script's IN LISTS split
                                                    # needs bare semicolons.
                                                    define = define.replace("\\\\;", ";").replace("\\;", ";")
                                                    env_args.append("-D" + define)
                                            env_args.extend(["-P", str(resolved_script)])
                                            subprocess.run(
                                                env_args,
                                                cwd=str(cmake_file.parent),
                                                capture_output=True,
                                                timeout=120,
                                                env={**__import__("os").environ,
                                                     "PROJECT_SOURCE_DIR": str(directory),
                                                     "CMAKE_CURRENT_BINARY_DIR": str(cmake_file.parent)},
                                            )
                                except (OSError, subprocess.SubprocessError):
                                    pass
                        continue
                    content = ""
                    for redirect, payload in echo_steps:
                        if redirect == ">":
                            content = payload + "\n"
                        else:
                            content += payload + "\n"
                    try:
                        out_path = cmake_file.parent / output_name
                        if not out_path.exists():
                            out_path.write_text(content, encoding="utf-8")
                    except OSError:
                        continue

            cmake_targets = []
            dir_defines_map = {}
            live_cmake_texts = []
            raw_cmake_texts = []
            # generated-source truth: a unit cmake itself materializes at
            # configure time does not exist when adoption scans the tree, and
            # an existence filter blind to generation drops it — pcre2's
            # ${PROJECT_BINARY_DIR}/src/pcre2_chartables.c resolves correctly
            # and still dies because the copy has not run yet. the basenames
            # every configure_file in the tree writes are the generated
            # vocabulary: a missing unit spelling one of them is a generated
            # source, not a typo. the scan is deliberately region-blind —
            # over-inclusion here only ever keeps a unit whose generation
            # never fires, and the build names that honestly.
            generated_basenames = set()
            for _cf in depth_ordered:
                try:
                    _raw_for_generated = spliced_cmake_text(_cf)
                except OSError:
                    continue
                for _gen_match in re.finditer(r"(?im)^\s*configure_file\s*\((.*?)\)", _raw_for_generated, re.S):
                    _gen_tokens = [tok.strip().strip('"') for tok in re.split(r"\s+", _gen_match.group(1).strip()) if tok.strip()]
                    if len(_gen_tokens) >= 2:
                        # variable anchors do not change the basename —
                        # ${PROJECT_BINARY_DIR}/src/pcre2_chartables.c generates
                        # pcre2_chartables.c exactly like a literal spelling.
                        generated_basenames.add(Path(_gen_tokens[1]).name)
            for cmake_file in depth_ordered:
                try:
                    raw_cmake_texts.append(spliced_cmake_text(cmake_file))
                    file_text_inlined = inline_cmake_functions(spliced_cmake_text(cmake_file), cmake_functions)
                    parse_preset = dict(file_vars.get(cmake_file) or {})
                    # an accumulator the file itself assigns must not arrive
                    # seeded: the scan recomputes it through the file's own
                    # ordered assignments, and the frozen inherited capture —
                    # which the own-scan merge writes back into file_vars —
                    # shadowed exactly that recomputation, so libzip's
                    # ZIP_SOURCES read as the unconditional prefix and every
                    # conditional unit (crypto, aes, the algorithm family)
                    # dropped out of the extraction. scalar facts are
                    # unaffected: write-once derivations, never chains.
                    _own_assigned = set()
                    for _oam in re.finditer(r"(?im)^\s*set\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)", file_text_inlined):
                        _own_assigned.add(_oam.group(1))
                    for _oam in re.finditer(r"(?im)^\s*list\s*\(\s*(?:APPEND|INSERT|PREPEND|REMOVE_ITEM|REMOVE_AT|REMOVE_DUPLICATES|TRANSFORM)\s+([A-Za-z_][A-Za-z0-9_]*)", file_text_inlined):
                        _own_assigned.add(_oam.group(1))
                    parse_preset = {
                        _pk: _pv for _pk, _pv in parse_preset.items()
                        if not (isinstance(_pv, list) and len(_pv) != 1 and _pk in _own_assigned)
                    }
                    file_targets = parse_cmake_targets(
                        file_text_inlined,
                        root_dir=directory,
                        external_names=all_target_names,
                        external_options=merged_options,
                        external_aliases=tree_aliases,
                        external_declared=tree_declared_names,
                        base_dir=cmake_file.parent,
                        preset_vars=parse_preset,
                        probe_facts=probe_facts,
                        external_assigned=tree_assigned,
                        include_interface=True,
                    )
                except OSError:
                    continue
# directory-scoped defines flow downward through the tree in
                # cmake execution order: the root file's add_definitions and
                # set_property(DIRECTORY) reach targets in add_subdirectory
                # children. depth ordering processes parents first, so the
                # accumulation is the exact inheritance. curl's HAVE_CONFIG_H
                # arrives at lib/ and src/ targets exactly this way.
                # directory-scoped defines inherit parent-to-child exactly —
                # a sibling directory's definitions never cross over. curl's
                # lib/ adds BUILDING_LIBCURL for the library targets, and a
                # flat accumulation leaked it into src/'s tool units, where
                # it undefines the curlx macro aliases the tool headers need.
                inherited_dir_defines = []
                try:
                    for ancestor in [cmake_file.parent] + list(cmake_file.parent.parents):
                        for define in dir_defines_map.get(ancestor, []):
                            if define not in inherited_dir_defines:
                                inherited_dir_defines.append(define)
                except OSError:
                    pass
                for target in file_targets:
                    target_defines = target.setdefault("defines", [])
                    for define in inherited_dir_defines:
                        if define not in target_defines:
                            target_defines.append(define)
                try:
                    from .cmake_parse import parse_cmake_dir_defines, evaluate_cmake_fixpoint
                    # the scan runs on conditionally-evaluated text, same as
                    # target extraction itself — windows-only definitions
                    # inside if(WIN32) arms must never reach a linux target.
                    # probe answers are configure-time host truth exactly
                    # here: a define gated on if(PROBE_RESULT) must strip
                    # when the probe answered false on this host, not
                    # over-include — xz's tuklib_add_definition_if chain
                    # emitted HAVE_OPTRESET (a BSD-only symbol) into every
                    # linux target because the evaluation ran blind.
                    # the dir scan reads the file with the same cross-file
                    # truth the target scan gets: file_vars carries the parent
                    # files' post-conviction state — root assignments inside
                    # host-dead arms never happened (curl's HAVE_MANUAL_TOOLS
                    # when perl is absent), and the child file's gates convict
                    # against exactly that world.
                    _ev_text = evaluate_cmake_fixpoint(file_text_inlined, preset=file_vars.get(cmake_file), preserve_unknown=True, probe_facts=probe_facts, external_assigned=tree_assigned, convict_undefined=True, probe_vocabulary=(frozenset(probe_facts) | frozenset(compile_probe_vocab)) if probe_facts is not None else None)
                    live_cmake_texts.append(_ev_text)
                    own_defines = parse_cmake_dir_defines(_ev_text)
                    if own_defines:
                        bucket = dir_defines_map.setdefault(cmake_file.parent, [])
                        for define in own_defines:
                            if define not in bucket:
                                bucket.append(define)
                        # cmake applies directory definitions to targets in
                        # the SAME directory exactly like children — zstd's
                        # add_compile_options(-DZSTD_DISABLE_ASM) lives in the
                        # same file as the library targets, and the inherited-
                        # only application never reached them.
                        for target in file_targets:
                            target_defines = target.setdefault("defines", [])
                            for define in own_defines:
                                if define not in target_defines:
                                    target_defines.append(define)
                except OSError:
                    pass
                for target in file_targets:
                    rooted = []
                    for unit in target["sources"]:
                        candidate = (cmake_file.parent / unit).resolve()
                        try:
                            rel = candidate.relative_to(directory.resolve()).as_posix()
                        except ValueError:
                            # cmake roots live inside the tree in real projects
                            # — zstd's whole cmake build sits at build/cmake
                            # while the sources are ../../lib away. escaping
                            # the adopt root is the tree's own shape, not an
                            # error: re-root as the ../ spelling the build
                            # resolves against the manifest directory exactly.
                            import os as _os
                            rel = _os.path.relpath(str(candidate), str(directory.resolve())).replace(_os.sep, "/")
                        if rel and ((directory / rel).is_file() or Path(rel).name in generated_basenames):
                            # a C++20 module implementation unit — first
                            # non-comment token `module;` — is the alternative
                            # compilation surface of a modules build (fmt's
                            # src/fmt.cc behind FMT_MODULE=OFF), never part of
                            # the traditional-library build clap adopts, and
                            # the units cannot compile as plain translation
                            # units at all.
                            try:
                                unit_head = (directory / rel).read_text(encoding="utf-8", errors="ignore")[:4000]
                            except OSError:
                                unit_head = ""
                            import re as _re_module
                            head_stripped = _re_module.sub(r"//[^\n]*|/\*.*?\*/", "", unit_head, flags=_re_module.S)
                            if _re_module.match(r"\s*module\s*;", head_stripped):
                                continue
                            rooted.append(rel)
                    if rooted or target.get("object_refs") or (target.get("link") and target["kind"] != "exe" and not target["sources"]):
                        # pure object-composition targets root no literal
                        # unit — libwebp's webp is add_library(webp genex...)
                        # whose only nominal source is a configure-time stub
                        # cmake itself generates. the object edges are the
                        # substance; an empty source list is honest.
                        # zero-source libraries carrying link edges are the
                        # interface shells — they must reach the merged set
                        # so the tree-wide forwarding expansion can rewrite
                        # consumer edges through them; the expansion itself
                        # drops them before emission.
                        target["sources"] = rooted
                        cmake_targets.append(target)
            # dedupe static/shared variant pairs — cmake ships both spellings
            # inside if/else branches the extraction cannot evaluate, and
            # they are the same target twice.
            deduped = []
            seen_target_names = set()
            deduped_by_name = {}
            for target in cmake_targets:
                if target["name"] in seen_target_names:
                    # same-name entries are one cmake target whose truth the
                    # files split: the root declares bare, subdirectories
                    # append through target_sources — nng's shape. first-wins
                    # kept the hollow declaration and dropped the substance;
                    # union carries every contribution exactly like cmake's
                    # single target object does.
                    surviving = deduped_by_name[target["name"]]
                    for unit in target.get("sources", []):
                        if unit not in surviving["sources"]:
                            surviving["sources"].append(unit)
                    for edge in target.get("link", []):
                        if edge not in surviving.get("link", []):
                            surviving.setdefault("link", []).append(edge)
                    for define in target.get("defines", []):
                        if define not in surviving.get("defines", []):
                            surviving.setdefault("defines", []).append(define)
                    for ref in target.get("object_refs", []):
                        if ref not in surviving.get("object_refs", []):
                            surviving.setdefault("object_refs", []).append(ref)
                    continue
                seen_target_names.add(target["name"])
                deduped_by_name[target["name"]] = target
                deduped.append(target)
            cmake_targets = deduped
            # cross-file interface forwarding: a zero-source library IS an
            # interface target in cmake truth and forwards ALL its link edges
            # to consumers — but the per-file expansion inside parse cannot
            # see chains whose hops live in different CMakeLists files
            # (abseil's absl_check → check_impl → check_op chain versus
            # libprotobuf linking absl::absl_check from protobuf's own cmake
            # directory). with the tree merged, expand zero-source library
            # edges through chains to fixpoint so consumer edges name only
            # artifact-carrying targets, then drop the shells themselves —
            # they carry no artifact and the manifest never writes them.
            tree_forwarders = {}
            for target in cmake_targets:
                if not target["sources"] and target.get("link") and target["kind"] != "exe" and not target.get("object_refs"):
                    tree_forwarders[target["name"]] = list(target["link"])
            if tree_forwarders:
                def expand_tree_forwarded(edge, depth=0):
                    if depth > 16 or edge not in tree_forwarders:
                        return [edge]
                    expanded = []
                    for inner in tree_forwarders[edge]:
                        expanded.extend(expand_tree_forwarded(inner, depth + 1))
                    return expanded
                for target in cmake_targets:
                    rewritten = []
                    for edge in target.get("link", []):
                        rewritten.extend(expand_tree_forwarded(edge))
                    seen_forwarded = set()
                    target["link"] = [edge for edge in rewritten if not (edge in seen_forwarded or seen_forwarded.add(edge))]
                cmake_targets = [target for target in cmake_targets if target["sources"] or target.get("object_refs") or target["kind"] == "exe"]
            # object composition flattens into real archive units: cmake's
            # composite library IS an archive containing the object files
            # wholesale — TARGET_OBJECTS embeds, it does not link. the leaf
            # object libraries still build as their own archives (siblings
            # like libwebp's webpdecoder compose subsets of the same leaf
            # units), but the composite must carry the units itself or the
            # archive exists with none of the symbols consumers link it for.
            composed_by_name = {target["name"]: target for target in cmake_targets}
            def flatten_object_units(composite, depth=0):
                if depth > 8:
                    return []
                units = []
                for ref in composite.get("object_refs", []):
                    leaf = composed_by_name.get(ref)
                    if leaf is None:
                        continue
                    units.extend(leaf.get("sources", []))
                    units.extend(flatten_object_units(leaf, depth + 1))
                return units
            for target in cmake_targets:
                if target.get("object_refs") and not target["sources"]:
                    flattened = flatten_object_units(target)
                    seen_units = set()
                    target["sources"] = [unit for unit in flattened if not (unit in seen_units or seen_units.add(unit))]
                    embedded = set(target.get("object_refs", []))
                    target["link"] = [edge for edge in target.get("link", []) if edge not in embedded]
            # harness targets upstream declares in its own cmake — snappy's
            # snappy_unittest/snappy_benchmark link gtest/gmock/benchmark the
            # tree does not vendor as a buildable sibling — are never product
            # artifacts, exactly the discrimination the flat scan already
            # applies to harness stems. the cmake-path evidence is the link
            # edge: a harness-stemmed target linking a test framework is a
            # harness regardless of where upstream declared it.
            framework_edges = {"gtest", "gtest_main", "gmock", "gmock_main", "gmock_main_a", "benchmark", "benchmark_main", "check", "cmocka", "criterion", "catch2", "catch2withmain", "doctest"}
            def _is_harness_target(target):
                normalized = target["name"].replace("-", "_").lower()
                stemmed = (normalized.endswith(("_test", "_unittest", "_benchmark", "_bench"))
                           or normalized.startswith("test_")
                           or normalized in ("bench", "example", "demo", "test", "tests", "unittest"))
                if not stemmed:
                    return False
                edges = {edge.lower() for edge in target.get("link", [])}
                if edges & framework_edges:
                    return True
                # framework evidence in the units themselves: the unittest
                # translation unit includes gtest even when the link edge
                # naming differs (gmock_main vs gmock_main_a variants).
                import re as _re_fw
                for unit in target.get("sources", []):
                    try:
                        unit_text = (directory / unit).read_text(encoding="utf-8", errors="ignore")[:6000]
                    except OSError:
                        continue
                    if _re_fw.search(r'include\s*[<"](?:gtest|benchmark|cmocka|check|criterion|catch2?|doctest)', unit_text):
                        return True
                return False
            # the framework tree itself is the exception to harness
            # filtering: googletest's own gtest/gmock targets are stem-named
            # and framework-included because they ARE the framework — the
            # evidence that convicts a consumer's harness is the tree's own
            # product here. when the tree declares any framework-named target
            # of its own, harness filtering does not apply at all.
            tree_is_framework = bool({target["name"].lower() for target in cmake_targets} & framework_edges)
            if not tree_is_framework:
                cmake_targets = [target for target in cmake_targets if not _is_harness_target(target)]
            # a target whose EVERY unit lives under test-directory vocabulary
            # is test infrastructure regardless of what it links: mbedtls's
            # mbedtls_test/mbedtls_test_helpers draw entirely from
            # framework/tests/src and tests/src, they exist only to serve the
            # test runners, and they need generated harness headers the static
            # tree cannot carry. product code never lives wholly inside
            # tests/ — the upstream layout itself is the evidence.
            def _all_units_under_test_dirs(target):
                units = target.get("sources", [])
                if not units:
                    return False
                for unit in units:
                    parts = unit.replace("\\", "/").split("/")
                    # case-insensitive exactly like the filesystems the trees
                    # develop on — clipper2 spells its harness directory
                    # Tests/ and the capital letter is not a product signal.
                    # examples/samples are the same non-product truth as
                    # test harnesses: they exist to demonstrate the library,
                    # they frequently need generated assets the static tree
                    # cannot carry (box2d's shaders_embedded.h), and product
                    # code never lives wholly inside them — the product is
                    # what the examples demonstrate.
                    if not any(part.lower() in ("test", "tests", "testing", "example", "examples", "sample", "samples", "cmake") for part in parts[:-1]):
                        return False
                return True
            cmake_targets = [target for target in cmake_targets if not _all_units_under_test_dirs(target)]
            # tree-declared target names are never system libraries, however
            # the declaration is spelled: an add_library(x INTERFACE) flags
            # shell — simdjson-internal-flags, declared inside an include()ed
            # developer-options module the per-file parse never reads —
            # legitimately extracts as no artifact, and a consumer's edge to
            # it is an in-tree reference. emitting it as a system -l sends
            # the linker hunting a library that exists nowhere. imported
            # targets are the exception: add_library(z STATIC IMPORTED) is
            # precisely a system library wearing a target name.
            tree_declared_names = set()
            import re as _re_decl
            for cmake_source in list(inputs.cmake_files) + list(inputs.cmake_modules) + list(directory.rglob("CMakeLists.txt")):
                try:
                    decl_text = cmake_source.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for decl in _re_decl.finditer(r"add_(?:library|executable)\s*\(\s*([^\s)]+)([^)]*)", decl_text, _re_decl.S | _re_decl.I):
                    if "IMPORTED" not in decl.group(2).upper()[:200]:
                        tree_declared_names.add(decl.group(1).strip().strip('"'))
            if tree_declared_names:
                kept_target_names = {target["name"] for target in cmake_targets}
                for target in cmake_targets:
                    libs = target.get("libraries", [])
                    if libs:
                        target["libraries"] = [
                            lib for lib in libs
                            if lib not in tree_declared_names or lib in kept_target_names
                        ]
            # link edges naming targets the extraction did not keep are
            # dangling — nghttp2's neverbleed lives behind a conditional the
            # evaluation cannot prove, and a written manifest referencing a
            # nonexistent sibling fails validation for no authored reason.
            # dropping the edge is the honest approximation: the review step
            # sees what remains.
            # edges must validate against the targets the manifest actually
            # writes — emission truncates at twelve, and libjpeg-turbo's
            # object-library targets past the cutoff would otherwise leave
            # dangling references the validation gate rejects.
            emitted_names = {target["name"] for target in cmake_targets[:512]}
            # foreign-platform conviction on extracted sources: evaluation
            # over-includes the arms of platform if-chains it cannot prove,
            # and the windows arm of ebur128's once-selection compiles
            # unguarded windows.h on posix exactly nowhere — cmake never
            # compiles it here either. the depth-zero unguarded-include
            # conviction is the same truth autotools adoption already
            # applies; a unit the host cannot compile is never the honest
            # extraction answer.
            from .adoption import _foreign_platform_unit
            for target in cmake_targets:
                kept_sources = []
                for unit in target.get("sources", []):
                    candidates = [directory / unit, directory / unit.lstrip("./")]
                    unit_path = next((cand for cand in candidates if cand.is_file()), None)
                    if unit_path is not None and _foreign_platform_unit(unit_path):
                        continue
                    kept_sources.append(unit)
                target["sources"] = kept_sources
            for target in cmake_targets:
                rewritten = []
                for edge in target.get("link", []):
                    if edge in emitted_names:
                        rewritten.append(edge)
                        continue
                    # the bare-name forwarder class: cmake trees alias a
                    # static/shared pair under the plain library name —
                    # libevent's add_library(event_openssl INTERFACE)
                    # forwarding onto whichever variant — and consumers link
                    # the bare name exactly. when the forwarder itself stays
                    # invisible (an interface target is no artifact), the
                    # honest rewrite is the static variant: adoption's static
                    # archives are what a consumer links in the static build.
                    for static_suffix in ("_static", "-static"):
                        static_variant = edge + static_suffix
                        if static_variant in emitted_names:
                            rewritten.append(static_variant)
                            break
                target["link"] = rewritten
            main_probe = re.compile(r"(?m)^\s*(?:int|auto)\s+main\s*\(")
            non_main_units = []
            for path in discovered:
                try:
                    if not main_probe.search(path.read_text(encoding="utf-8", errors="ignore")):
                        non_main_units.append(path)
                except OSError:
                    pass
            # unity-include units are not independent compilation units —
            # googletest compiles gtest-all.cc alone because it #includes
            # gtest.cc and family, and a coverage gate that counts the
            # included family as missing misjudges the extraction. a unit
            # another unit includes by name drops out of the denominator.
            # the naive shape asked every unit's name against every other
            # unit's text — quadratic in a thousand-unit tree (lws scans were
            # minutes). inverted it is linear: each unit is read once, every
            # include spelling it carries is one regex pass, and the verdict
            # for a unit is set membership on its own stem.
            include_scan = re.compile(r'include\s*[<"]([^<">]+)[">]')
            included_names = set()
            for other in non_main_units:
                try:
                    other_text = other.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for inc_match in include_scan.finditer(other_text):
                    inc_path = inc_match.group(1)
                    included_names.add(inc_path)
                    included_names.add(inc_path.rsplit("/", 1)[-1])
            def is_included_unit(unit_path):
                stem = unit_path.name
                return stem in included_names
            non_main_units = [path for path in non_main_units if not is_included_unit(path)]
            # trees carry their tests, examples, benchmarks and fuzzers in
            # conventionally named directories, and those units are never part
            # of the product targets a passing extraction would compile —
            # extraction correctly drops them behind their option gates, and
            # counting them in the denominator convicts honest extractions.
            # simdjson's tree is the canonical shape: a handful of product
            # units under src/ against hundreds under tests/ and benchmark/.
            aux_dirs = {"test", "tests", "testing", "example", "examples", "benchmark", "benchmarks", "fuzz", "fuzzing", "ossfuzz", "doc", "docs", "demo", "demos", "binding", "bindings", "jni"}
            # compound names carry the same harness meaning through a
            # separator — libwebsockets keeps ~500 example units under
            # minimal-examples/ and minimal-examples-lowlevel/, and exact
            # matching reads them as product denominator. word-split the
            # component: a part is harness when any of its dash/underscore/dot
            # words is an aux word, so testutil or contest never convict.
            def is_aux_part(part):
                lowered = part.lower()
                if lowered in aux_dirs:
                    return True
                words = re.split(r"[-_.]", lowered)
                return any(word in aux_dirs for word in words)
            _directory_resolved = directory.resolve()
            def is_aux_unit(path):
                # the harness verdict belongs to the tree's own layout only:
                # parts above the project root are the host's directory names
                # (pytest's tmp lives under test_* exactly), never the
                # project's harness.
                try:
                    rel_parts = path.resolve().relative_to(_directory_resolved).parts
                except (ValueError, OSError):
                    rel_parts = path.parts
                # exact matches keep the historical contract on every part
                # (a unit literally named test.c was always harness); the
                # word-split extension applies to directory components only,
                # where the compound spellings live.
                if any(part.lower() in aux_dirs for part in rel_parts):
                    return True
                return any(is_aux_part(part) for part in rel_parts[:-1])
            non_main_units = [
                path for path in non_main_units
                if not is_aux_unit(path)
            ]
            # C++20 module units are never part of the default-build product
            # the extraction writes: the pinned toolchain does not compile
            # modules, and cmake truth agrees — fmt's src/fmt.cc only enters
            # the build when FMT_MODULE=ON, which is not the default. counting
            # them in the denominator convicts honest extractions exactly the
            # way test directories did. a line-anchored module declaration is
            # the unit's own evidence.
            import re as _re_modunit
            def is_module_unit(path):
                try:
                    head = (directory / path).read_text(encoding="utf-8", errors="ignore")[:4000]
                except OSError:
                    return False
                return bool(_re_modunit.search(r"(?m)^\s*(?:export\s+)?module\s+[A-Za-z0-9_.]+\s*;", head))
            non_main_units = [path for path in non_main_units if not is_module_unit(path)]
            # the host-truth denominator: a unit whose name appears in the
            # tree's raw cmake text but survives only inside host-dead
            # regions is conditional compilation that real cmake would never
            # compile on this host — libwebsockets carries mbedtls/schannel/
            # gnutls/windows alternatives exactly this way, and counting the
            # dead alternatives convicts correct extractions. a unit absent
            # from the raw text entirely is the opposite evidence — globbing
            # or scripting the scan cannot see, exactly the blindness the
            # vote exists to catch — so it stays in the denominator.
            if live_cmake_texts or raw_cmake_texts:
                live_blob = "\n".join(live_cmake_texts)
                raw_blob = "\n".join(raw_cmake_texts)
                non_main_units = [
                    path for path in non_main_units
                    if path.name in live_blob or path.name not in raw_blob
                ]
                # vendored copies no cmake file references are external
                # assets, never scan blindness: civetweb bundles four duktape
                # versions and three lua trees for downstream consumers, the
                # default build compiles none of them, and counting them
                # against coverage convicts an extraction that is already
                # the byte-exact cmake truth (the library is civetweb.c).
                non_main_units = [
                    path for path in non_main_units
                    if not (set(path.parts) & _VENDORED_DIR_NAMES and path.name not in raw_blob)
                ]
            # units inside subtrees the extraction deliberately excluded —
            # standalone nested projects with their own project() the root
            # never references, vendored copies — are not scan blindness:
            # the extraction made the affirmative correct judgment that they
            # are not part of this build. libwebsockets ships hundreds of
            # minimal-examples programs each carrying its own project()
            # declaration, and counting those units in the denominator
            # convicts an extraction that already carries the library's full
            # 173-unit composition byte-exact.
            try:
                _excluded_unit_roots = [cf.parent.resolve() for cf in standalone_excluded]
            except NameError:
                _excluded_unit_roots = []
            if _excluded_unit_roots:
                # resolve once per unit, not once per unit per root — the
                # pairwise shape multiplied a filesystem round-trip by every
                # excluded project in the tree.
                non_main_units = [
                    path for path in non_main_units
                    if not any(
                        resolved_unit == root or root in resolved_unit.parents
                        for root in _excluded_unit_roots
                        for resolved_unit in [(directory / path).resolve()]
                    )
                ]
            # stem membership is a set lookup, not a pairwise scan: units x
            # targets x sources was cubic in the cmake truth of a large tree.
            voted_stems = {
                Path(unit).stem
                for target in cmake_targets
                for unit in target["sources"]
            }
            voted = sum(
                1 for path in non_main_units
                if Path(path).stem in voted_stems
            )
            confident = bool(cmake_targets) and (not non_main_units or voted >= max(1, len(non_main_units) // 2))
            # A CMake entry point can live under build/cmake. Do not guess
            # when several independent trees have no common CMakeLists.txt.
            cmake_dir = directory
            if cmake_files and not (directory / "CMakeLists.txt").is_file():
                cmake_dir = Path(os.path.commonpath([cf.parent for cf in cmake_files]))
            cmake_hint = None
            if (cmake_dir / "CMakeLists.txt").is_file():
                cmake_arg = _init_path_argument(_display_path(cmake_dir), powershell=powershell)
                cmake_hint = f"clap cmake {cmake_arg}"
            if not confident:
                toml_path.write_text(
                    f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nwarnings = true\n',
                    encoding="utf-8",
                )
                print(f"Created {toml_path} for the existing CMake project (CMakeLists.txt drives the build)")
                if cmake_files:
                    # zero extracted targets means the heuristic fallback
                    # would compile harness and bench units as product code —
                    # wiredtiger's tree is exactly this shape. loud beats
                    # silently wrong.
                    print(
                        "warning: no CMake targets could be extracted from this tree — "
                        "the project file carries no target truth, and a plain "
                        "`clap build` would guess at sources. `clap cmake` is the "
                        "honest path for this tree.",
                        file=sys.stderr,
                    )
                if cmake_hint:
                    print(f"Next{shell_label}: {cmake_hint}")
                else:
                    print("Choose a directory containing CMakeLists.txt for clap cmake.")
                return 0
            # compile_features are usage requirements: a PUBLIC cxx_std_N on
            # a library floors every consumer's standard, and cmake compiles
            # each translation unit at the highest requirement in its link
            # closure. capnp's kj declares cxx_std_23 and kj consumers never
            # spell any standard of their own — without the propagation they
            # compile at the toolchain default and the c++20-gated headers
            # error out before the first unit finishes.
            import re as _re_std
            _std_num = {}
            for _t in cmake_targets:
                for _key in ("cpp_std",):
                    _v = _t.get(_key)
                    if _v:
                        _m = _re_std.search(r"(\d+)", str(_v))
                        if _m:
                            _std_num[_t["name"]] = int(_m.group(1))
            def _std_closure(root, graph):
                best = _std_num.get(root, 0)
                seen = set()
                stack = list((graph.get(root) or {}).get("link") or [])
                while stack:
                    dep = stack.pop()
                    if dep in seen:
                        continue
                    seen.add(dep)
                    best = max(best, _std_num.get(dep, 0))
                    stack.extend((graph.get(dep) or {}).get("link") or [])
                return best
            _graph = {t["name"]: t for t in cmake_targets}
            for _t in cmake_targets:
                _best = _std_closure(_t["name"], _graph)
                if _best:
                    _cur = _std_num.get(_t["name"], 0)
                    if _best > _cur:
                        _t["cpp_std"] = f"c++{_best}"
            chunks = []
            for target in cmake_targets[:512]:
                lines = [f'[[targets]]\nname = "{target["name"]}"']
                if target["kind"] != "exe":
                    lines.append(f'artifact = "{target["kind"]}"')
                quoted_sources = ", ".join(f'"{unit}"' for unit in target["sources"])
                lines.append(f"sources = [{quoted_sources}]")
                if target.get("defines"):
                    # TOML escaping is not optional — mbedtls spells defines
                    # as MBEDTLS_CONFIG_FILE="${...}" and the quotes are
                    # part of the value.
                    quoted_defines = ", ".join(
                        '"' + define.replace('\\', '\\\\').replace('"', '\\"') + '"'
                        for define in target["defines"]
                    )
                    lines.append(f"defines = [{quoted_defines}]")
                if target.get("libraries"):
                    quoted_libs = ", ".join(f'"{lib}"' for lib in target["libraries"])
                    lines.append(f"libraries = [{quoted_libs}]")
                if target["link"]:
                    quoted_links = ", ".join(f'"{link}"' for link in target["link"])
                    lines.append(f"link = [{quoted_links}]")
                if target.get("c_std"):
                    lines.append(f'c_std = "{target["c_std"]}"')
                if target.get("cpp_std"):
                    lines.append(f'cpp_std = "{target["cpp_std"]}"')
                chunks.append("\n".join(lines))
            targets_block = "\n\n".join(chunks)
            # configure_file() extraction — the template half of cmake's
            # configure step. variables merge across the tree because cmake
            # scopes project() globally; an entry writes only when every
            # @VAR@ the template references is statically known, since a
            # substitution that guessed would write a wrong header silently.
            from .cmake_parse import parse_cmake_configure_files
            configure_vars = {}
            evaluated_tree_parts = []
            evaluated_by_file = {}
            configure_assigned = set()
            configure_pairs = []
            # include()d modules execute their configure_file commands inline
            # in cmake truth, exactly like the includer's own text — but the
            # module's input templates resolve against the MODULE's directory
            # (CMAKE_CURRENT_LIST_DIR), which inlining into the includer
            # would re-anchor at the wrong path. scan the modules the tree
            # actually includes: open62541's arch/posix/posix.cmake carries
            # the umbrella architecture header generation nothing else can see.
            _module_by_stem = {}
            for _mod in (inputs.cmake_modules or []):
                _module_by_stem.setdefault(_mod.stem, _mod)
            _included_modules = []
            try:
                _all_cmake_text = "\n".join(
                    spliced_cmake_text(_cf) for _cf in cmake_files[:64]
                )
            except OSError:
                _all_cmake_text = ""
            for _inc in re.findall(r"(?im)^\s*include\s*\(\s*\"?([A-Za-z0-9_+.\/${}-]+)", _all_cmake_text):
                _stem = _inc.strip().strip('"').split("/")[-1]
                if _stem.endswith(".cmake"):
                    _stem = _stem[:-len(".cmake")]
                _hit = _module_by_stem.get(_stem)
                if _hit is not None and _hit not in _included_modules and _hit not in cmake_files:
                    _included_modules.append(_hit)
            configure_scan_files = list(cmake_files) + _included_modules
            for cmake_file in configure_scan_files:
                try:
                    cmake_text = spliced_cmake_text(cmake_file)
                    parse_preset = dict(file_vars.get(cmake_file) or {})
                    # the binary/source anchors are cmake builtins — never
                    # set() in any file, so the capture vocabulary cannot
                    # carry them, yet configure_file spells them constantly
                    # (zlib-ng's zconf chain input). seed the builtins exactly
                    # as cmake does: current = the file's own directory.
                    for _anchor in ("CMAKE_CURRENT_BINARY_DIR", "CMAKE_CURRENT_SOURCE_DIR", "CMAKE_CURRENT_LIST_DIR"):
                        parse_preset.setdefault(_anchor, [str(cmake_file.parent)])
                    for _anchor in ("CMAKE_BINARY_DIR", "CMAKE_SOURCE_DIR", "PROJECT_BINARY_DIR", "PROJECT_SOURCE_DIR"):
                        parse_preset.setdefault(_anchor, [str(directory)])
                    # project() executes once in the root file, yet its
                    # version family is visible in every directory cmake
                    # enters — include/libssh/CMakeLists.txt substitutes
                    # @libssh_VERSION_MAJOR@ without ever naming project().
                    # seed the tree-wide scan outcome into each file exactly
                    # like the binary/source anchors.
                    for _proj in re.finditer(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_+-]+)[^)\n]*?\bVERSION\s+([0-9]+)\.([0-9]+)(?:\.([0-9]+))?", _all_cmake_text):
                        _pname = _proj.group(1)
                        parse_preset.setdefault(_pname + "_VERSION_MAJOR", [_proj.group(2)])
                        parse_preset.setdefault(_pname + "_VERSION_MINOR", [_proj.group(3)])
                        parse_preset.setdefault(_pname + "_VERSION_PATCH", [_proj.group(4) or "0"])
                        parse_preset.setdefault("PROJECT_VERSION_MAJOR", [_proj.group(2)])
                        parse_preset.setdefault("PROJECT_VERSION_MINOR", [_proj.group(3)])
                        parse_preset.setdefault("PROJECT_VERSION_PATCH", [_proj.group(4) or "0"])
                        parse_preset.setdefault("PROJECT_VERSION", [
                            ".".join(part for part in (_proj.group(2), _proj.group(3), _proj.group(4)) if part)
                        ])
                        parse_preset.setdefault("PROJECT_NAME", [_proj.group(1)])
                        break
                    parsed = parse_cmake_configure_files(cmake_text, preset_vars=parse_preset)
                except OSError:
                    continue
                # the shallow scan inside parse_cmake_configure_files is
                # deliberately NOT merged: it is orderless and blind to
                # conditionals, so a compat-shim assignment inside a probe
                # branch (expat's off_t) would leak through it. the ordered
                # capture below is a strict superset of its vocabulary.
                # the full capture vocabulary participates — expat's
                # PACKAGE_* chain resolves only through ordered capture with
                # project() seeding and whole-token resolution, none of which
                # the shallow single-token scan can see.
                try:
                    from .cmake_parse import evaluate_cmake_fixpoint, cmake_unconditional_text, unroll_cmake_foreach
                    # unroll BEFORE the fixpoint: a conditional inside a
                    # foreach body spells its variable as ${VAR} until the
                    # loop expands, so evaluation-before-unrolling reads
                    # every per-iteration condition as unknowable and drops
                    # the whole family — libxml2's one-zero WITH_* idiom,
                    # thirty-one configure variables in a single loop. the
                    # first capture exists only to feed the unroller's
                    # variable dictionary; the second reads the truth.
                    inlined_text = inline_cmake_functions(cmake_text, cmake_functions)
                    seed_capture = capture_cmake_variables(inlined_text, base_dir=cmake_file.parent, preset_vars=file_vars.get(cmake_file))
                    unrolled_text = unroll_cmake_foreach(inlined_text, variables={k: v for k, v in seed_capture.items() if v})
                    # the fixpoint decides far more when it reads the truth
                    # the adoption already knows: probe answers convict the
                    # shim branches (expat's off_t shim is FALSE on this host,
                    # not unknowable), and the seed capture's scalars decide
                    # the version-chain MATCHES — cmake expands the reference
                    # before comparing, exactly this. the seed then seeds the
                    # second capture as well, because an evaluated-true if
                    # unwraps without leaving the CMAKE_MATCH extraction
                    # anything to scan.
                    # probe answers deliberately stay OUT of configure-capture
                    # evaluation: a probe outcome is build-time truth per
                    # target, and collapsing its branches to the host answer
                    # here would bake host truth into a manifest whose whole
                    # point is target-independent deferral — the probe-gated
                    # and probe-copy extractions below own exactly that
                    # surface. static configure-time facts are the seed
                    # capture's scalars and nothing else. probe-dependent
                    # branches simply stay unknown, which the unconditional
                    # filter drops — the shim protection never needed probe
                    # conviction in the first place.
                    evaluation_facts = dict(find_facts)
                    # probe answers ARE configure-time host truth — the
                    # probe-conditional value selection idiom (jansson's
                    # if(HAVE_STRTOLL) set(JSON_STRTOINT strtoll) chains)
                    # resolves exactly once, and an unknown chain either
                    # over-includes both arms into a last-wins corruption or
                    # convicts the true branch dead. probe_facts carries
                    # every answer the fixed-point probe passes computed.
                    for probe_key, probe_answer in probe_facts.items():
                        evaluation_facts.setdefault(probe_key, probe_answer)
                    # region blindness is capture's contract for the unroll
                    # vocabulary but poison for conviction truth: a scalar the
                    # tree only ever assigns inside a conditional is not a
                    # fact — zmq's set(ZMQ_USE_GNUTLS 1) lives inside
                    # if(GNUTLS_FOUND), and seeding it made NOT ZMQ_USE_GNUTLS
                    # convict false on a host where gnutls headers do not
                    # exist, killing the builtin-sha1 cascade that is the
                    # real answer. static depth is the honest discriminator:
                    # unconditional assignments are configure-time constants,
                    # conditional ones are propositions the region evaluation
                    # itself must decide.
                    unconditional_assigns = set()
                    unconditional_math_outputs = set()
                    _depth = 0
                    for seed_line in inlined_text.split("\n"):
                        head = seed_line.strip().lower()
                        if head.startswith(("if", "if ")) and "(" in head:
                            _depth += 1
                        elif head.startswith(("endif",)):
                            _depth = max(0, _depth - 1)
                        elif _depth == 0:
                            # variable names are case-sensitive in cmake — the
                            # keyword matching lowercases, but the capture must
                            # read the original spelling or VERSION-style names
                            # never seed.
                            original = seed_line.strip()
                            assign_match = re.match(r'(?i)(?:set|option)\s*\(\s*"?([A-Za-z0-9_+-]+)', original)
                            if assign_match:
                                unconditional_assigns.add(assign_match.group(1))
                            # file(READ) and math(EXPR) outputs at depth zero
                            # are configure-time constants exactly like set() —
                            # libxml2's VERSION file read seeds the MATCHES
                            # conviction the whole version triple depends on.
                            read_match = re.match(r'(?i)file\s*\(\s*READ\s+"?[^"\s)]+"?\s+"?([A-Za-z0-9_+-]+)', original)
                            if read_match:
                                unconditional_assigns.add(read_match.group(1))
                            math_match = re.match(r'(?i)math\s*\(\s*EXPR\s+"?([A-Za-z0-9_+-]+)', original)
                            if math_match:
                                unconditional_assigns.add(math_match.group(1))
                                unconditional_math_outputs.add(math_match.group(1))
                    for seed_key, seed_values in seed_capture.items():
                        if len(seed_values) == 1 and seed_key in unconditional_assigns:
                            evaluation_facts.setdefault(seed_key, seed_values[0])
                    # option() declarations are configure-time static truth
                    # exactly like probe answers — and the capture scan never
                    # sees them, because option() is not an assignment shape.
                    # without them every if(<option>) compound convicts dead
                    # here even where the target-source evaluation — which
                    # does carry the options — keeps the region live, and the
                    # capture loses precisely the assignments the live region
                    # executes. libzmq's if(ENABLE_WS AND NOT ZMQ_USE_NSS)
                    # set(ZMQ_USE_BUILTIN_SHA1 1) is the canonical loss.
                    # position discipline, same truth the fixpoint rounds
                    # already enforce: a variable the tree assigns inside a
                    # conditional is position-bound — seeding it as a
                    # position-zero fact re-poisons the very gate that
                    # produces it. curl's CA-bundle autodetect is the
                    # canonical victim: set(CURL_CA_BUNDLE_SET TRUE CACHE
                    # BOOL) only executes at the END of the detection chain,
                    # but the cache-bool option harvest reads it region-blind
                    # and seeds it true, so if(CURL_CA_BUNDLE_SET AND ...)
                    # — the skip-detection gate ABOVE the chain — convicts
                    # true in every round, the chain never executes, and the
                    # capture falls back to the "auto" declaration. names
                    # only ever assigned unconditionally are configure-time
                    # constants and keep their seeds.
                    conditionally_assigned = set()
                    _ca_depth = 0
                    for ca_line in inlined_text.split("\n"):
                        ca_head = ca_line.strip().lower()
                        if ca_head.startswith(("if", "if ")) and "(" in ca_head:
                            _ca_depth += 1
                        elif ca_head.startswith("endif"):
                            _ca_depth = max(0, _ca_depth - 1)
                        elif _ca_depth > 0:
                            ca_match = re.match(r'(?i)set\s*\(\s*"?([A-Za-z0-9_+-]+)', ca_line.strip())
                            if ca_match:
                                conditionally_assigned.add(ca_match.group(1))
                    for opt_key, opt_value in merged_options.items():
                        if opt_key in conditionally_assigned:
                            continue
                        evaluation_facts.setdefault(opt_key, "1" if opt_value else "0")
                    # child-scope exports are the execution's final answer and
                    # override every seed: jpeg-turbo's simd/ child kills
                    # WITH_SIMD through set(WITH_SIMD 0 PARENT_SCOPE) when nasm
                    # is absent, and the parent's configure_file(jconfigint.h)
                    # runs after the add_subdirectory returns — the flat scan
                    # cannot sequence the mutation mid-stream, but every
                    # consumer that matters reads the post-subdir state.
                    for export_key, export_values in tree_exported.items():
                        if len(export_values) == 1:
                            evaluation_facts[export_key] = export_values[0]
                    # the seed presets ONLY the match-group family: everything
                    # else it carries is raw-scan truth including exactly the
                    # shim pollution the evaluation above convicts, and the
                    # whole point of the second pass is that convicted
                    # assignments stay out. CMAKE_MATCH_n cannot re-extract
                    # here because an evaluated-true if unwraps without
                    # leaving the extraction anything to scan.
                    # unconditional math(EXPR) outputs ride the preset exactly
                    # like CMAKE_MATCH: the multiline spelling of the arithmetic
                    # (libxml2's version-number computation) does not survive
                    # evaluation textually, but the seed capture already evaluated
                    # it — and a depth-zero math output is a configure-time
                    # constant, never shim pollution.
                    match_seed = {k: v for k, v in seed_capture.items() if k.startswith("CMAKE_MATCH_") or k in unconditional_math_outputs}
                    inherited = dict(file_vars.get(cmake_file) or {})
                    inherited.update(match_seed)
                    # project() executes once in the root file, yet its
                    # version family is visible in every directory cmake
                    # enters — include/libssh/CMakeLists.txt substitutes
                    # @libssh_VERSION_MAJOR@ without ever naming project(),
                    # and the capture vocabulary of that file cannot carry
                    # what it never saw. seed the tree-wide scan exactly
                    # like the binary/source anchors.
                    for _proj in re.finditer(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_+-]+)[^)\n]*?\bVERSION\s+([0-9]+)\.([0-9]+)(?:\.([0-9]+))?", _all_cmake_text):
                        _pname = _proj.group(1)
                        inherited.setdefault(_pname + "_VERSION_MAJOR", [_proj.group(2)])
                        inherited.setdefault(_pname + "_VERSION_MINOR", [_proj.group(3)])
                        inherited.setdefault(_pname + "_VERSION_PATCH", [_proj.group(4) or "0"])
                        inherited.setdefault("PROJECT_VERSION_MAJOR", [_proj.group(2)])
                        inherited.setdefault("PROJECT_VERSION_MINOR", [_proj.group(3)])
                        inherited.setdefault("PROJECT_VERSION_PATCH", [_proj.group(4) or "0"])
                        # the bare family is the same builtin truth: project()
                        # defines PROJECT_VERSION as the full string and
                        # PROJECT_NAME as the declared name in every directory
                        # cmake enters — sndfile's PACKAGE_NAME indirection
                        # resolves through exactly these.
                        inherited.setdefault("PROJECT_VERSION", [
                            ".".join(part for part in (_proj.group(2), _proj.group(3), _proj.group(4)) if part)
                        ])
                        inherited.setdefault("PROJECT_NAME", [_proj.group(1)])
                        break
                    evaluated_file_text = evaluate_cmake_fixpoint(unrolled_text, preserve_unknown=True, probe_facts=evaluation_facts, external_assigned=tree_assigned, convict_undefined=True, probe_vocabulary=(frozenset(probe_facts) | frozenset(compile_probe_vocab)) if probe_facts is not None else None)
                    evaluated_tree_parts.append(evaluated_file_text)
                    evaluated_by_file[cmake_file] = evaluated_file_text
                    captured = capture_cmake_variables(
                        cmake_unconditional_text(evaluated_file_text),
                        base_dir=cmake_file.parent,
                        preset_vars=inherited or None,
                        # substitution is the strict contract: a value that
                        # only exists inside a chain evaluation could not
                        # convict is the compat shim, never the default-build
                        # truth — expat's if(NOT HAVE_OFF_T) set(off_t long)
                        # must not reach the generated header.
                        skip_unknown_regions=True,
                    )
                    for key, values in captured.items():
                        configure_assigned.update(captured)
                        if not any(v.strip() for v in values):
                            # set(X) / set(X "") assigns emptiness — cmake's
                            # substitution for it is the empty string exactly
                            # (c-ares's RECVFROM_QUAL_ARG5), not an unknown.
                            configure_vars.setdefault(key, "")
                        elif len(values) == 1 and re.match(r'^[A-Za-z0-9_.+ */():,-]+$', values[0].replace(chr(34), "")) and not re.match(r"^[^A-Za-z0-9]*$|^0x$", values[0]):
                            # degenerate fossils — "0x" is what a math(EXPR)/HexVersion
                            # chain leaves when the computation itself is invisible, and
                            # a valueless punctuation string substitutes wrong silently.
                            # dropping them lets the coverage gate flag the template for
                            # honest review instead.
                            configure_vars.setdefault(key, values[0])
                except OSError:
                    pass
            # included .cmake modules carry their own set() vocabulary —
            # expat's BYTEORDER selection lives in ConfigureChecks.cmake,
            # inside the test_big_endian conditional the evaluator now
            # answers. ordering across files is unknowable statically, so
            # first-writer-wins is the honest approximation: sibling modules
            # practically never assign the same variable different values.
            for module_source in function_sources:
                if module_source in cmake_files:
                    continue
                try:
                    captured = capture_cmake_variables(
                        cmake_unconditional_text(evaluate_cmake_fixpoint(inline_cmake_functions(module_source.read_text(encoding="utf-8", errors="ignore"), cmake_functions), preserve_unknown=True)),
                        base_dir=module_source.parent,
                    )
                    for key, values in captured.items():
                        configure_assigned.update(captured)
                        if len(values) == 1 and re.match(r"^[A-Za-z0-9_.+:/* -]+$", values[0]) and "$" not in values[0]:
                            configure_vars.setdefault(key, values[0])
                except OSError:
                    continue
            for cmake_file in cmake_files:
                try:
                    parsed = {"files": []}
                    cmake_text = spliced_cmake_text(cmake_file)
                    parse_preset = dict(file_vars.get(cmake_file) or {})
                    # the binary/source anchors are cmake builtins — never
                    # set() in any file, so the capture vocabulary cannot
                    # carry them, yet configure_file spells them constantly
                    # (zlib-ng's zconf chain input). seed the builtins exactly
                    # as cmake does: current = the file's own directory.
                    for _anchor in ("CMAKE_CURRENT_BINARY_DIR", "CMAKE_CURRENT_SOURCE_DIR"):
                        parse_preset.setdefault(_anchor, [str(cmake_file.parent)])
                    for _anchor in ("CMAKE_BINARY_DIR", "CMAKE_SOURCE_DIR", "PROJECT_BINARY_DIR", "PROJECT_SOURCE_DIR"):
                        parse_preset.setdefault(_anchor, [str(directory)])
                    # the evaluated text is the cmake-truthful scan surface:
                    # convicted-dead conditional arms no longer execute their
                    # configure_file calls — pcre2's EBCDIC chain copies the
                    # right chartables variant exactly because the dead elseif
                    # arms stopped overwriting it — while unknown conditions
                    # stay visible through preserve_unknown.
                    parse_text = evaluated_by_file.get(cmake_file) or cmake_text
                    parsed = parse_cmake_configure_files(parse_text, preset_vars=parse_preset)
                except OSError:
                    continue
                for inp, out in parsed["files"]:
                    if inp.startswith("__clap_root__/"):
                        in_path = (directory / inp[len("__clap_root__/"):]).resolve()
                    else:
                        in_path = (cmake_file.parent / inp).resolve()
                    try:
                        in_rel = in_path.relative_to(directory.resolve()).as_posix()
                    except ValueError:
                        continue
                    # a missing input is NOT a dead pair: generated
                    # intermediates (zlib-ng's zconf-ng.h.cmakein, written by
                    # the file(APPEND) codegen chain) do not exist at scan
                    # time by construction. the pair survives so the codegen
                    # trigger can see it; the write loop skips whatever stays
                    # missing after generation, exactly like cmake erroring
                    # on a genuinely absent template.
                    # cmake writes configure_file output into the build tree
                    # mirroring the source structure: the output lands in
                    # the binary dir OF THE CMAKE FILE THAT DECLARES IT, not
                    # next to the input — libpng's input lives in scripts/
                    # but the header must land at the root where pngpriv.h
                    # includes it.
                    try:
                        cmake_rel = cmake_file.parent.relative_to(directory).as_posix()
                    except ValueError:
                        continue
                    out_path = Path(out.replace("\\", "/"))
                    if out_path.is_absolute():
                        # preset substitution can resolve binary-dir anchors
                        # into real absolute host paths (protobuf's
                        # ${protobuf_BINARY_DIR}/cmake/... chain) — the output
                        # still means the in-project binary location, so root-
                        # anchor it when it lands inside the project.
                        try:
                            out = "__clap_root__/" + out_path.resolve().relative_to(directory.resolve()).as_posix()
                        except ValueError:
                            continue
                    if out.startswith("__clap_root__/"):
                        # PROJECT_BINARY_DIR-anchored outputs root at the project root
                        # regardless of which child file declares them.
                        out_rel = out[len("__clap_root__/"):].replace("\\", "/")
                    else:
                        out_rel = out.replace("\\", "/") if cmake_rel == "." else str(Path(cmake_rel) / out).replace("\\", "/")
                    # a substitution that empties either endpoint is never a
                    # real configure pair — libgit2's foreach-routed
                    # ${HEADER_RELATIVE}.tmp pipeline substitutes the loop
                    # variable away to nothing through the preset vocabulary,
                    # and the malformed empty output makes the builder refuse
                    # the whole manifest. cmake errors on exactly these shapes
                    # at runtime; the honest static answer is to drop the pair.
                    if in_rel.strip() and out_rel.strip():
                        configure_pairs.append((in_rel, out_rel))
                # file(COPY header DESTINATION dir) — the copy idiom projects
                # use to stage public headers into the binary include tree
                # (jansson's jansson.h is the canonical shape). a single-file
                # copy of substitution-free content is byte-identical to a
                # configure pass over it, which is exactly why so many trees
                # use configure_file COPYONLY for the same job — emitting it
                # as a configure pair is cmake-truthful, not a workaround.
                # files carrying @VAR@ tokens stay out: those are templates
                # in disguise and the copy semantics would corrupt them.
                for copy_match in re.finditer(
                    r'(?im)^\s*file\s*\(\s*COPY\s+"?([^"\s)]+)"?\s+DESTINATION\s+"?([^"\s)]+)"?\s*\)',
                    cmake_text,
                ):
                    copy_src, copy_dest = copy_match.group(1), copy_match.group(2)
                    for anchor_name, anchor_path in (("CMAKE_CURRENT_SOURCE_DIR", cmake_file.parent),):
                        copy_src = copy_src.replace("${" + anchor_name + "}", str(anchor_path))
                    copy_dest = copy_dest.replace("${CMAKE_CURRENT_BINARY_DIR}", "").replace("${PROJECT_BINARY_DIR}", "")
                    src_path = Path(copy_src) if Path(copy_src).is_absolute() else (cmake_file.parent / copy_src)
                    try:
                        src_rel = src_path.resolve().relative_to(directory.resolve()).as_posix()
                    except ValueError:
                        continue
                    if not src_path.is_file():
                        continue
                    try:
                        content_probe = src_path.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    if re.search(r"@[A-Za-z0-9_]+@", content_probe):
                        continue
                    dest_clean = copy_dest.strip("/").replace("\\", "/")
                    out_copy = (dest_clean + "/" + src_path.name) if dest_clean else src_path.name
                    configure_pairs.append((src_rel, out_copy))
            # generate_export_header(target) — cmake's GenerateExportHeader
            # module emits a deterministic export-macro header per target;
            # the content is fixed vocabulary (visibility attributes on
            # gcc-shaped compilers, dllimport/export on windows) gated on the
            # target's STATIC_DEFINE. libcbor's cbor_export.h is the canonical
            # consumer — the header simply does not exist without the module,
            # and writing anything but the standard template would be a guess.
            for cmake_file in cmake_files:
                try:
                    geh_text = spliced_cmake_text(cmake_file)
                except OSError:
                    continue
                geh_capture = None
                for geh in re.finditer(r"(?im)^\s*generate_export_header\s*\((.*?)\)", geh_text, re.S):
                    tokens = geh.group(1).split()
                    if not tokens:
                        continue
                    target_name = tokens[0].strip().strip('"')
                    if target_name.startswith("$"):
                        # variable-held target names resolve through the same
                        # capture the rest of adoption trusts — miniz spells
                        # generate_export_header(${PROJECT_NAME}) exactly.
                        if geh_capture is None:
                            try:
                                geh_capture = capture_cmake_variables(geh_text, base_dir=cmake_file.parent)
                            except Exception:
                                geh_capture = {}
                        whole_ref = re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", target_name)
                        if whole_ref:
                            ref_values = geh_capture.get(whole_ref.group(1), [])
                            if len(ref_values) == 1:
                                target_name = ref_values[0]
                    if not re.match(r"^[A-Za-z0-9_+-]+$", target_name):
                        continue
                    export_rel = target_name.lower() + "_export.h"
                    export_root_anchored = False
                    efn = re.search(r"EXPORT_FILE_NAME\s+(\S+)", geh.group(1))
                    if efn:
                        export_rel = efn.group(1).strip().strip('"')
                        for binprefix in ("${CMAKE_CURRENT_BINARY_DIR}/", "${PROJECT_BINARY_DIR}/", "${CMAKE_BINARY_DIR}/"):
                            if export_rel.startswith(binprefix):
                                # the binary-dir anchor decides where the header
                                # lands: CURRENT is the file's own directory
                                # mirrored into the build, PROJECT/CMAKE are the
                                # build ROOT — which in the adoption reading is
                                # the tree root, never the subdirectory the
                                # generate call happens to sit in. cpr's
                                # ${PROJECT_BINARY_DIR}/cpr_generated_includes/cpr/cprexport.h
                                # is the canonical spelling: written beside the
                                # configure outputs at the root, included as
                                # <cpr/cprexport.h> through the root-level dir.
                                export_root_anchored = binprefix != "${CMAKE_CURRENT_BINARY_DIR}/"
                                export_rel = export_rel[len(binprefix):]
                                break
                        else:
                            # project-named binary dirs — glog spells
                            # EXPORT_FILE_NAME ${glog_BINARY_DIR}/glog/export.h,
                            # the same build-root anchor under the project's
                            # own variable name.
                            binvar = re.match(r"^\$\{[A-Za-z0-9_+-]*BINARY_DIR\}/", export_rel)
                            if binvar:
                                export_root_anchored = True
                                export_rel = export_rel[binvar.end():]
                        if export_rel.startswith("$"):
                            continue
                    # BASE_NAME overrides the macro stem: rabbitmq-c spells
                    # generate_export_header(rabbitmq BASE_NAME AMQP) and
                    # every consumer guards on AMQP_EXPORT — the target name
                    # is only the default. STATIC_DEFINE likewise renames
                    # the static-gate macro when the project spells its own.
                    base_match = re.search(r"BASE_NAME\s+(\S+)", geh.group(1))
                    base_name = base_match.group(1) if base_match else target_name
                    if base_name.startswith("$"):
                        # variable-held BASE_NAME — cmark spells
                        # generate_export_header(cmark BASE_NAME ${PROJECT_NAME})
                        # and the macro stem is the capture's answer, never the
                        # literal reference.
                        if geh_capture is None:
                            try:
                                geh_capture = capture_cmake_variables(geh_text, base_dir=cmake_file.parent)
                            except Exception:
                                geh_capture = {}
                        whole_ref = re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", base_name.strip().strip('"'))
                        if whole_ref:
                            ref_values = geh_capture.get(whole_ref.group(1), [])
                            if len(ref_values) == 1:
                                base_name = ref_values[0]
                            elif whole_ref.group(1) == "PROJECT_NAME":
                                # PROJECT_NAME resolves in the root scope the
                                # capture cannot see from here — but the
                                # canonical spelling BASE_NAME ${PROJECT_NAME}
                                # names the project after the target in every
                                # fleet tree, which is exactly the default.
                                base_name = target_name
                    macro = re.sub(r"[^A-Za-z0-9]", "_", base_name).upper()
                    # EXPORT_MACRO_NAME overrides the macro stem outright:
                    # libebml spells generate_export_header(ebml
                    # EXPORT_MACRO_NAME EBML_DLL_API) and the consumers
                    # compile against exactly that spelling, never the
                    # target-derived default.
                    macro_match = re.search(r"EXPORT_MACRO_NAME\s+(\S+)", geh.group(1))
                    export_name = macro + "_EXPORT"
                    if macro_match:
                        # the export macro is the exact spelling — cmake names
                        # the file's central define EBML_DLL_API itself. the
                        # no-export/deprecated family keeps deriving from the
                        # BASE_NAME stem: glog's EXPORT_MACRO_NAME GLOG_EXPORT
                        # still pairs with GLOG_NO_EXPORT, never
                        # GLOG_EXPORT_NO_EXPORT.
                        export_name = re.sub(r"[^A-Za-z0-9]", "_", macro_match.group(1)).upper()
                    try:
                        cmake_rel = cmake_file.parent.relative_to(directory).as_posix()
                    except ValueError:
                        continue
                    out_dir = directory if (cmake_rel == "." or export_root_anchored) else cmake_file.parent
                    out_path = out_dir / export_rel
                    guard = macro + "_EXPORT_H"
                    header_text = (
                        f"#ifndef {guard}\n#define {guard}\n\n"
                        f"#ifdef {macro}_STATIC_DEFINE\n"
                        f"#  define {export_name}\n"
                        f"#  define {macro}_NO_EXPORT\n"
                        f"#else\n"
                        f"#  ifndef {export_name}\n"
                        f"#    if defined(_WIN32) || defined(__CYGWIN__)\n"
                        f"#      define {export_name} __declspec(dllexport)\n"
                        f"#    else\n"
                        f"#      define {export_name} __attribute__((visibility(\"default\")))\n"
                        f"#    endif\n"
                        f"#  endif\n"
                        f"#  ifndef {macro}_NO_EXPORT\n"
                        f"#    if defined(_WIN32) || defined(__CYGWIN__)\n"
                        f"#      define {macro}_NO_EXPORT\n"
                        f"#    else\n"
                        f"#      define {macro}_NO_EXPORT __attribute__((visibility(\"hidden\")))\n"
                        f"#    endif\n"
                        f"#  endif\n"
                        f"#endif\n\n"
                        f"#ifndef {macro}_DEPRECATED\n"
                        f"#  if defined(_WIN32) || defined(__CYGWIN__)\n"
                        f"#    define {macro}_DEPRECATED __declspec(deprecated)\n"
                        f"#  else\n"
                        f"#    define {macro}_DEPRECATED __attribute__((__deprecated__))\n"
                        f"#  endif\n"
                        f"#endif\n\n"
                        f"/* the composite spellings are the module's own fixed vocabulary:\n"
                        f"   DEPRECATED_EXPORT is EXPORT + DEPRECATED in one marker, and\n"
                        f"   rabbitmq-c's amqp.h annotates its legacy surface exactly this way. */\n"
                        f"#ifndef {macro}_DEPRECATED_EXPORT\n"
                        f"#  define {macro}_DEPRECATED_EXPORT {export_name} {macro}_DEPRECATED\n"
                        f"#endif\n"
                        f"#ifndef {macro}_DEPRECATED_NO_EXPORT\n"
                        f"#  define {macro}_DEPRECATED_NO_EXPORT {macro}_NO_EXPORT {macro}_DEPRECATED\n"
                        f"#endif\n\n"
                        f"#endif /* {guard} */\n"
                    )
                    try:
                        out_path.parent.mkdir(parents=True, exist_ok=True)
                        out_path.write_text(header_text, encoding="utf-8")
                    except OSError:
                        continue
            # probe-gated value assignments: cmake's if/else idiom mapping a
            # probe outcome onto a differently-named substitution variable —
            #   if(HAVE_ATOMIC_BUILTINS) set(JSON_HAVE_ATOMIC_BUILTINS 1)
            #   else() set(JSON_HAVE_ATOMIC_BUILTINS 0)
            # jansson's whole config header is written in this shape. the
            # substitution value names the probe variable, and the nested
            # resolution in substitute_template fills it at build time when
            # the probe has answered — per-target, which a static guess at
            # adoption time never could be.
            probe_gated = re.compile(
                r"(?ims)^\s*if\s*\(\s*([A-Za-z0-9_]+)\s*\)\s*\n"
                r"\s*set\s*\(\s*([A-Za-z0-9_]+)\s+([A-Za-z0-9_.+-]+)\s*\)\s*\n"
                r"((?:(?:\s*#\s*)?\s*else(?:if\s*\([^\n]*\)|\s*\(\s*\))\s*\n(?:\s*set\s*\([^\n]*\)\s*\n)?)*?)"
                r"\s*endif\s*\("
            )
            probe_copy = re.compile(
                r"(?im)^\s*set\s*\(\s*([A-Za-z0-9_]+)\s+\$\{([A-Za-z0-9_]+)\}\s*\)"
            )
            for cmake_file in cmake_files:
                try:
                    raw_text = spliced_cmake_text(cmake_file)
                except OSError:
                    continue
                for copy_match in probe_copy.finditer(raw_text):
                    # set(X ${PROBE}) copies the probe outcome under another
                    # name — snappy's _01 constants for preprocessor positions.
                    # the nested substitution resolves it at build time.
                    subst_name, probe_name = copy_match.group(1), copy_match.group(2)
                    # probe-copy beats a captured empty: set(X ${PROBE}) reads
                    # empty statically only because the probe has not answered
                    # yet — the nested reference is the faithful deferral.
                    if probe_name in seen_probe_vars:
                        configure_vars[subst_name] = f"@{probe_name}@"
                for gate_match in probe_gated.finditer(raw_text):
                    probe_var, subst_var, true_value, alt_blob = gate_match.groups()
                    # the alternative arms are platform fallbacks (elseif(MSVC))
                    # or an explicit else — extract the plain-else fallback
                    # value when one exists; platform-dead arms on a linux
                    # host leave the variable undefined exactly as cmake does.
                    false_value = None
                    else_fb = re.search(
                        r"(?im)^\s*else\s*\(\s*\)\s*\n\s*set\s*\(\s*" + re.escape(subst_var) + r"\s+([A-Za-z0-9_.+-]+)\s*\)",
                        alt_blob or "",
                    )
                    if else_fb:
                        false_value = else_fb.group(1)
                    if probe_var in seen_probe_vars:
                        if true_value == "1" and (false_value == "0" or false_value is None):
                            configure_vars[subst_var] = f"@{probe_var}@"
                        elif false_value is None:
                            # probe gate carrying a non-boolean value —
                            # json-c maps HAVE___THREAD onto SPEC___THREAD
                            # as __thread, not a boolean. the conditional
                            # form resolves at build time per-target.
                            configure_vars[subst_var] = f"@{probe_var}?{true_value}@"
                        else:
                            configure_vars[subst_var] = None
                        if configure_vars[subst_var] is None:
                            del configure_vars[subst_var]
            # CheckTypeSize's module contract, second half: the probe writes
            # a <VAR>_CODE fragment — the #define line itself — which the
            # template consumes verbatim as ${SIZEOF_CURL_OFF_T_CODE}. the
            # fragment is probe-derived truth: the answered width renders
            # the define, an unanswered probe renders cmake's empty
            # substitution exactly. curl's curl_off_t typedef chain is the
            # canonical consumer — without the fragment the whole offset
            # type family compiles into type-specifier garbage.
            for probe in cmake_probes:
                if probe.get("kind") != "type_size":
                    continue
                answer = probe_facts.get(probe["var"], "")
                if answer and answer != "0":
                    configure_vars[probe["var"] + "_CODE"] = "#define {} {}".format(probe["var"], answer)
                    configure_vars.setdefault(probe["var"], answer)
                else:
                    configure_vars[probe["var"] + "_CODE"] = ""
            configure_block = ""
            var_pattern = re.compile(r"(?:@|\$\{)([A-Za-z0-9_]+)(?:@|\})")
            all_cmake_raw = "\n".join(
                source.read_text(encoding="utf-8", errors="ignore")
                for source in list(cmake_files) + list(function_sources)
                if source.is_file()
            )
            # file(APPEND) codegen accumulation: zlib-ng's generate_cmakein
            # shape — file(STRINGS) a template, foreach-line string(REGEX
            # REPLACE), file(APPEND) the result — is static text all the way
            # down, and cmake executes it as ordered writes. the trigger is
            # honest: only when a configure input is missing does the tree
            # need codegen to produce it. scan each file's evaluated and
            # substituted text in order — file(REMOVE) resets the accumulator
            # exactly like cmake — and write the accumulated content before
            # the configure scan reads it.
            missing_inputs = [
                in_rel for in_rel, _ in configure_pairs[:32]
                if in_rel and not (directory / in_rel).is_file()
            ]
            # the trigger is not only missing configure inputs: freetype's
            # ftconfig.h chain never configure_file()s at all — it file(WRITE)s
            # the probe-rewritten template over its own include path. any tree
            # spelling the file(WRITE/APPEND) codegen vocabulary deserves the
            # scan; the executor writes only what it can prove, so trees whose
            # codegen is opaque simply produce nothing.
            if missing_inputs or re.search(r"(?im)^\s*file\s*\(\s*(?:WRITE|APPEND)\s", all_cmake_raw):
                from .cmake_parse import (
                    substitute_cmake_sequential as _seq_codegen,
                    evaluate_cmake_fixpoint as _eval_codegen,
                    inline_cmake_functions as _inline_codegen,
                    execute_cmake_codegen as _exec_codegen,
                )
                generated = {}
                for cmake_file in depth_ordered:
                    try:
                        codegen_text = _seq_codegen(
                            _eval_codegen(
                                _inline_codegen(spliced_cmake_text(cmake_file), cmake_functions),
                                convict_undefined=True,
                                drop_dead=True,
                            ),
                            base_dir=cmake_file.parent,
                        )
                    except (OSError, ValueError, TypeError):
                        continue
                    # the codegen executor interprets the static-transform
                    # subset — file(STRINGS) a template, foreach-line a regex
                    # replace, file(APPEND) the result — exactly as cmake's
                    # ordered writes. loop variables resolve inside the
                    # executor; path anchors seed from the capture truth.
                    seed = {}
                    for anchor_name, anchor_val in (
                        ("CMAKE_CURRENT_BINARY_DIR", str(cmake_file.parent)),
                        ("CMAKE_CURRENT_SOURCE_DIR", str(cmake_file.parent)),
                        ("CMAKE_BINARY_DIR", str(directory)),
                        ("CMAKE_SOURCE_DIR", str(directory)),
                        ("PROJECT_BINARY_DIR", str(directory)),
                        ("PROJECT_SOURCE_DIR", str(directory)),
                    ):
                        seed[anchor_name] = os.path.relpath(anchor_val, str(cmake_file.parent)) if anchor_val != str(cmake_file.parent) else "."
                    for var_name, var_val in (file_vars.get(cmake_file) or {}).items():
                        if var_val:
                            seed.setdefault(var_name, var_val[0] if isinstance(var_val, list) else var_val)
                    # probe answers are configure-time host truth exactly like
                    # the anchors: freetype's ftconfig chain convicts
                    # if(HAVE_FCNTL_H) before rewriting the template's undef
                    # lines, and a seed without the probe outcome drops the
                    # whole feature-test family to undef.
                    for probe_key, probe_answer in probe_facts.items():
                        seed.setdefault(probe_key, probe_answer)
                    try:
                        produced = _exec_codegen(codegen_text, base_dir=cmake_file.parent, seed_vars=seed)
                    except (OSError, ValueError, TypeError, re.error):
                        continue
                    for produced_path, produced_text in produced.items():
                        # rebase the file-local relative path onto the project
                        # directory; depth order keeps parent-before-child
                        # append ordering for the rare cross-file collision.
                        if str(cmake_file.parent) != str(directory):
                            rebased = os.path.normpath(os.path.join(
                                os.path.relpath(str(cmake_file.parent), str(directory)), produced_path
                            )).replace(os.sep, "/")
                        else:
                            rebased = produced_path
                        if rebased.startswith(".."):
                            continue
                        generated[rebased] = generated.get(rebased, "") + produced_text
                for rel_path, gen_text in generated.items():
                    try:
                        target = directory / rel_path
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(gen_text, encoding="utf-8")
                    except OSError:
                        continue
            written_pairs = []
            for in_rel, out_rel in configure_pairs[:32]:
                # the cap is noise control, not architecture: foreach-driven
                # configure families (nghttp2's sixteen-entry loop) are all
                # static writes, and six was simply too few for real trees.
                try:
                    template_text = (directory / in_rel).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                # cmakedefine/#undef lines consume probe outcomes or static
                # values when they exist, and cmake's own semantics say an
                # undefined variable there means undef — never a blocking
                # unknown. only @VAR@ substitution in ordinary lines needs
                # static coverage, because that one guesses wrong silently.
                conditional_vars = set()
                for template_line in template_text.splitlines():
                    if template_line.strip().startswith(("#cmakedefine", "#undef")):
                        conditional_vars.update(var_pattern.findall(template_line))
                referenced = set(var_pattern.findall(template_text))
                strict_referenced = referenced - conditional_vars
                # probe-backed variables count as known: a cmakedefine line
                # consumes the probe outcome at build time, which is the
                # substitution value — HAVE_DLFCN_H never has a static answer
                # and never needs one.
                # CheckTypeSize fragments are probe-derived too: VAR_CODE is
                # cmake's own spelling for the #define line the probe answer
                # generates — never a static value, never unknown.
                probe_derived = {v + "_CODE" for v in seen_probe_vars}
                # cmake substitutes undefined variables with EMPTY in @VAR@
                # lines — the documented semantic. a variable is certainly
                # undefined when no set() anywhere in the tree's raw text ever
                # names it (c-ares's GETNAMEINFO_QUAL_ARG1) — extraction gaps
                # cannot fake that, because the scan is textually exhaustive.
                # those materialize as explicit empty substitutions. the gate
                # keeps its teeth for everything else: variables the tree does
                # assign but whose value stays invisible guess wrong silently.
                missing = strict_referenced - set(configure_vars) - seen_probe_vars - probe_derived
                evaluated_tree_text = "\n".join(evaluated_tree_parts)
                certainly_empty = {
                    v for v in missing
                    if not re.search(r"(?im)^\s*[a-z_]+\s*\([^)\n]*\b" + re.escape(v) + r"\b", all_cmake_raw)
                    # the valueless set() idiom: libzip's nullable support
                    # probe gates `set(ZIP_NULLABLE_DEFINES)` — cmake reads a
                    # valueless set as the empty value, so the substitution
                    # is certainly empty even though the tree does assign.
                    or re.search(r'(?im)^\s*set\s*\(\s*"?' + re.escape(v) + r'"?\s*\)', all_cmake_raw)
                    # the empty-value idiom: `set(VAR "" CACHE STRING ...)`
                    # — zlib-ng's ZLIB_SYMBOL_PREFIX — defines the name as
                    # cmake-empty exactly like the valueless form; the CACHE
                    # tail is metadata, not value.
                    or re.search(r'(?im)^\s*set\s*\(\s*"?' + re.escape(v) + r'"?\s+""\s*(?:CACHE|\))', all_cmake_raw)
                    # dead-region assignments never execute: jansson's
                    # set(JSON_SSIZE ...) lives inside if(NOT HAVE_SSIZE_T)
                    # which the probe answers kill on every posix host, so
                    # the variable is unassigned at configure time exactly —
                    # cmake substitutes empty. the evaluated text is the
                    # truth of what survives, and a variable whose every
                    # assignment died with its region is certainly empty.
                    or (
                        evaluated_tree_text
                        and not re.search(r"(?im)^\s*[a-z_]+\s*\([^)\n]*\b" + re.escape(v) + r"\b", evaluated_tree_text)
                    )
                }
                for v in certainly_empty:
                    configure_vars.setdefault(v, "")
                # quoted multiline scalars: cmake reads set(X "line1\nline2")
                # as ONE string value, and configure substitution consumes
                # exactly it — libzip's types-include chain selects the
                # stdint/inttypes include block this way. the capture layer
                # keeps its single-token noise discipline; the emission gate
                # reads the quoted literal directly because a quoted cmake
                # string is scalar truth, never a list.
                still_missing = missing - certainly_empty
                # probe-conditional branch selection: zlib-ng convicts
                # ZCONF_PTRDIFF_LINE in both arms of if(NEED_PTRDIFF_T)/else —
                # either static pick is a coin flip, but the host probe chain
                # convicts the condition exactly: the derivation idiom
                # if(NOT HAVE_PTRDIFF_T) set(NEED_PTRDIFF_T 1) makes the
                # derived name false exactly when the probe answers true, and
                # the plain if(PROBE) set(X 1) idiom mirrors it directly.
                def _branch_probe_truth(cond_var):
                    def _truthy(val):
                        return bool(val) and str(val).upper() not in ("", "0", "OFF", "FALSE", "NO")
                    if cond_var in probe_facts:
                        return _truthy(probe_facts[cond_var])
                    for derived_match in re.finditer(
                        r"(?ims)^\s*if\s*\(\s*(NOT\s+)?([A-Za-z0-9_]+)\s*\)(.*?)^\s*endif",
                        all_cmake_raw,
                    ):
                        body = derived_match.group(3)
                        if not re.search(r'(?im)^\s*set\s*\(\s*"?' + re.escape(cond_var) + r'\b', body):
                            continue
                        probe_name = derived_match.group(2)
                        if probe_name not in probe_facts:
                            continue
                        probe_truth = _truthy(probe_facts[probe_name])
                        return (not probe_truth) if derived_match.group(1) else probe_truth
                    return None
                for v in list(still_missing):
                    branch_match = re.search(
                        r'(?ims)^\s*if\s*\(\s*([A-Za-z0-9_]+)\s*\)\s*\n\s*set\s*\(\s*"?'
                        + re.escape(v)
                        + r'"?\s+"((?:[^"\\]|\\.){1,500})"\s*\)\s*\n?\s*else\s*\(\s*\)\s*\n\s*set\s*\(\s*"?'
                        + re.escape(v)
                        + r'"?\s+"((?:[^"\\]|\\.){1,500})"\s*\)',
                        all_cmake_raw,
                    )
                    if branch_match:
                        branch_truth = _branch_probe_truth(branch_match.group(1))
                        if branch_truth is not None:
                            chosen = branch_match.group(2) if branch_truth else branch_match.group(3)
                            configure_vars.setdefault(v, chosen)
                            still_missing.discard(v)
                            continue
                for v in list(still_missing):
                    qm = re.search(
                        r'(?ims)^\s*set\s*\(\s*"?' + re.escape(v) + r'"?\s+"((?:[^"\\]|\\.){1,2000})"\s*\)',
                        all_cmake_raw,
                    )
                    if qm and len(qm.group(1).splitlines()) <= 16 and not re.match(r"^[^A-Za-z0-9]*$|^0x$", qm.group(1)):
                        # the fossil exclusion applies here exactly like the
                        # capture path: a punctuation remnant of an invisible
                        # computation substitutes wrong silently — dropping
                        # keeps the honest review gate instead.
                        # cmake unescapes the scalar at assignment time —
                        # set(X "\"lld\"") assigns the five characters
                        # "lld" (quotes included), which is exactly what
                        # jansson's JSON_INTEGER_FORMAT substitution needs:
                        # a backslash surviving into the define is wrong C.
                        raw_scalar = qm.group(1)
                        unescaped = ""
                        i = 0
                        while i < len(raw_scalar):
                            if raw_scalar[i] == chr(92) and i + 1 < len(raw_scalar) and raw_scalar[i + 1] in (chr(34), chr(92)):
                                unescaped += raw_scalar[i + 1]
                                i += 2
                            else:
                                unescaped += raw_scalar[i]
                                i += 1
                        configure_vars.setdefault(v, unescaped)
                        still_missing.discard(v)
                unknown = still_missing
                if unknown:
                    print(
                        f"configure_file output {out_rel} references variables the extraction cannot see "
                        f"({', '.join(sorted(unknown)[:4])}) — write the substitution in the review step"
                    )
                    continue
                written_pairs.append((in_rel, out_rel))
            if written_pairs:
                entries = []
                for in_rel, out_rel in written_pairs:
                    # vars are per-entry in the schema — a [configure.vars]
                    # table attaches to the entry it follows in TOML, so
                    # writing one shared table after the array would send
                    # every substitution value to the last entry only.
                    # scoping each entry to the vars its own template
                    # references keeps the artifact readable besides.
                    try:
                        entry_text = (directory / in_rel).read_text(encoding="utf-8", errors="ignore")
                        # cmakedefine lines are variable references exactly
                        # like @VAR@ — curl's curl_config template spells
                        # half its surface as #cmakedefine CURL_DISABLE_LDAP
                        # and a scan blind to the form never carries the
                        # captured static values into the entry.
                        cmakedefine_refs = set()
                        for entry_line in entry_text.splitlines():
                            cm_match = re.match(r"^\s*#\s*cmakedefine\d*\s+([A-Za-z0-9_]+)", entry_line)
                            if cm_match:
                                cmakedefine_refs.add(cm_match.group(1))
                        entry_vars = sorted((set(var_pattern.findall(entry_text)) | cmakedefine_refs) & set(configure_vars))
                    except OSError:
                        entry_vars = []
                    chunk = f'[[configure]]\ninput = "{in_rel}"\noutput = "{out_rel}"'
                    if entry_vars:
                        var_lines = "\n".join(
                            '{} = "{}"'.format(name, configure_vars[name].replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace('"', '\\"'))
                            for name in entry_vars
                        )
                        chunk += f"\n[configure.vars]\n{var_lines}"
                    entries.append(chunk)
                configure_block = "\n\n" + "\n\n".join(entries) + "\n"
            # underscore-led probe vars are normally internal noise, but a
            # #cmakedefine line that names one makes it a configuration
            # output — libevent's _GNU_SOURCE is exactly this: the probe
            # answer decides whether evconfig-private.h carries the feature
            # test macro every glibc-facing unit needs.
            template_consumed_vars = set()
            for in_rel, _out in written_pairs:
                try:
                    for template_line in (directory / in_rel).read_text(encoding="utf-8", errors="ignore").splitlines():
                        if template_line.strip().startswith(("#cmakedefine", "#undef")):
                            template_consumed_vars.update(var_pattern.findall(template_line))
                except OSError:
                    continue
            if cmake_probes:
                # the ConfigureChecks half of the cmake world: probes the
                # template consumes answer at build time against the target
                # toolchain, exactly like the autotools adoption path. only
                # probes a written configure entry or a define actually
                # references earn their place — scanning every *.cmake in
                # the tree would otherwise carry dead module probes along.
                probe_chunks = []
                # compile-definition positions across the tree: the only way
                # a probe variable becomes a -D in real cmake. scanned loose —
                # the spelling family is small and fixed-vocabulary.
                import re as _re_cdef
                compile_definition_vars = set()
                for cmake_file in cmake_files:
                    try:
                        cdef_text = spliced_cmake_text(cmake_file) if cmake_file.name == "CMakeLists.txt" else cmake_file.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    for cdef_match in _re_cdef.finditer(r'(?im)^\s*(?:add_definitions|add_compile_definitions|target_compile_definitions)\s*\(([^)\n]+)', cdef_text):
                        for token in cdef_match.group(1).split():
                            token = token.strip().strip('"')
                            if token.startswith("-D"):
                                token = token[2:]
                            token = token.split("=")[0]
                            if token and _re_cdef.match(r"^[A-Z][A-Z0-9_]+$", token):
                                compile_definition_vars.add(token)
                template_consumed_vars = set()
                cmakedefine_pattern = re.compile(r"(?im)^\s*#\s*cmakedefine[01 ]+([A-Za-z0-9_]+)")
                for in_rel, _ in written_pairs:
                    try:
                        template_body = (directory / in_rel).read_text(encoding="utf-8", errors="ignore")
                        template_consumed_vars.update(var_pattern.findall(template_body))
                        template_consumed_vars.update(cmakedefine_pattern.findall(template_body))
                    except OSError:
                        pass
                for probe in cmake_probes[:1024]:
                    if not re.match(r"^[A-Z][A-Z0-9_]*$", probe["var"]) and probe["var"] not in template_consumed_vars:
                        continue  # project-validation shape — underscore-led internals stay unwritten unless a template consumes them
                    if not probe["subject"].strip().strip('"'):
                        continue  # variable-held sources that never resolved are not probes
                    if probe["kind"] == "source":
                        # the probe translation unit is multiline by nature.
                        # TOML literal strings carry backslashes verbatim —
                        # curl's CurlTests.c ascii art is invalid inside a
                        # basic string precisely because \ starts an escape
                        # there; the basic-string fallback escapes both the
                        # delimiter and every backslash.
                        if "'''" not in probe["subject"]:
                            lines = ["[[check]]", "source = '''" + probe["subject"] + "'''", f'var = "{probe["var"]}"']
                        else:
                            snippet = probe["subject"].replace("\\", "\\\\").replace('"""', '\\"""')
                            lines = ["[[check]]", f'source = """{snippet}"""', f'var = "{probe["var"]}"']
                    else:
                        lines = ["[[check]]", f'{probe["kind"]} = "{probe["subject"]}"', f'var = "{probe["var"]}"']
                    if probe["kind"] == "struct_member" and probe.get("struct_type"):
                        lines.append(f'struct_type = "{probe["struct_type"]}"')
                    if probe.get("headers") and probe["kind"] != "include":
                        lines.append("headers = [" + ", ".join(f'"{h}"' for h in probe["headers"]) + "]")
                    elif probe.get("headers") and len(probe["headers"]) > 1:
                        lines.append("headers = [" + ", ".join(f'"{h}"' for h in probe["headers"]) + "]")
                    if probe.get("link"):
                        # a namespaced X::Y spelling is a find_package imported
                        # target, never a linker spelling — upstream cmake
                        # resolves it through the package's import machinery,
                        # and the host library it lands on is fixed truth for
                        # the canonical packages. unknown namespaces carry no
                        # such truth: the entry drops rather than writing a
                        # -lX::Y the linker answers with failure — libssh's
                        # OpenSSL::Crypto-constrained probes answered false
                        # for strtoull on a host where the function exists
                        # exactly here.
                        namespaced_link_truth = {
                            "OpenSSL::Crypto": "crypto",
                            "OpenSSL::SSL": "ssl",
                            "ZLIB::ZLIB": "z",
                            "Threads::Threads": "pthread",
                            "CURL::libcurl": "curl",
                        }
                        resolved_link = []
                        for lib in probe["link"]:
                            if "::" in lib:
                                mapped = namespaced_link_truth.get(lib)
                                if mapped and mapped not in resolved_link:
                                    resolved_link.append(mapped)
                            elif lib not in resolved_link:
                                resolved_link.append(lib)
                        if resolved_link:
                            lines.append("link = [" + ", ".join(f'"{lib}"' for lib in resolved_link) + "]")
                    if probe.get("defines"):
                        lines.append("defines = [" + ", ".join(f'"{d}"' for d in probe["defines"]) + "]")
                    if probe.get("lang") == "cxx":
                        lines.append('lang = "cxx"')
                    if probe["var"] not in template_consumed_vars and probe["var"] in compile_definition_vars:
                        # cmake never puts a probe answer on the compile line
                        # by itself: the define exists only when the tree
                        # spells it in a compile-definition position, exactly
                        # like a template consume. libwebsockets/libzip shape
                        # the counterproof — HAVE_GETOPT read only in if()
                        # source-selection must never reach the compile line:
                        # zipmerge.c's #ifndef guard expects the macro
                        # undefined in every real cmake build and includes
                        # the compatible local header exactly then.
                        lines.append("define = true")
                    probe_chunks.append("\n".join(lines))
                configure_block += "\n" + "\n\n".join(probe_chunks) + "\n"
            all_target_sources = sorted({unit for target in cmake_targets for unit in target["sources"]})
            # cmake-declared includes are authoritative — the derivation is
            # the fallback guess. libuv shows why the guess is dangerous:
            # it adds include/uv for the bare-header spellings, and uv's
            # own errno.h shadows the system one, breaking every compile.
            from .cmake_parse import parse_cmake_include_dirs, parse_cmake_target_include_dirs
            declared_includes = []
            scoped_target_includes = {}
            for cmake_file in cmake_files:
                try:
                    # region truth first: include_directories inside dead
                    # platform regions — libwebsockets' win32port helpers
                    # behind if(WIN32) — must never reach a linux compile
                    # line, exactly like the sources they shadow. and
                    # foreach-held declarations only exist after unrolling:
                    # xz's tests spell target_include_directories inside
                    # foreach(TEST IN LISTS ...) — the derive-a-name idiom.
                    from .cmake_parse import evaluate_cmake_fixpoint as _eval_inc
                    inc_text = _eval_inc(
                        inline_cmake_functions(spliced_cmake_text(cmake_file), cmake_functions),
                        preset={**merged_options, **_probe_lib_preset},
                        probe_facts=probe_facts or None,
                        external_assigned=tree_assigned,
                        convict_undefined=True,
                    )
                    inc_vars = _union_append_scan(inc_text, _capture_vars(inc_text, base_dir=cmake_file.parent))
                    inc_text = unroll_cmake_foreach(inc_text, variables={k: v for k, v in inc_vars.items() if v})
                    for scoped_name, scoped_scopes in parse_cmake_target_include_dirs(inc_text, base_dir=cmake_file.parent, preset_vars=file_vars.get(cmake_file)).items():
                        scoped_bucket = scoped_target_includes.setdefault(scoped_name, {"private": [], "interface": []})
                        for scope_key in ("private", "interface"):
                            for scoped_dir in scoped_scopes.get(scope_key, []):
                                pair = (scoped_dir, cmake_file.parent)
                                if pair not in scoped_bucket[scope_key]:
                                    scoped_bucket[scope_key].append(pair)
                    for inc in parse_cmake_include_dirs(inc_text, base_dir=cmake_file.parent, preset_vars=file_vars.get(cmake_file), include_target_scoped=False):
                        # relative spellings are anchored at the declaring
                        # file's directory in cmake — include_directories(../test)
                        # inside bin/CMakeLists.txt names <root>/test, and a
                        # manifest that carries the literal ../test either
                        # escapes the tree or misses the headers entirely
                        # (lsqpack's interop binaries died exactly here).
                        if not inc.startswith("/") and not inc.startswith("$"):
                            # EVERY relative spelling anchors at the declaring
                            # file's directory in cmake truth — not only the
                            # parenthesized ../ shapes: libwebsockets writes
                            # include_directories(./async-dns) inside
                            # lib/system/CMakeLists.txt meaning
                            # lib/system/async-dns, and a verbatim passthrough
                            # compiles -I<root>/async-dns, a directory that
                            # does not exist, while the private headers sit
                            # exactly where cmake anchored them.
                            try:
                                rel_dir = cmake_file.parent.resolve().relative_to(directory.resolve()).as_posix()
                            except ValueError:
                                rel_dir = ""
                            import posixpath as _posix_inc
                            inc = _posix_inc.normpath(_posix_inc.join(rel_dir, inc)) if rel_dir else _posix_inc.normpath(inc)
                        if inc not in declared_includes:
                            declared_includes.append(inc)
                except OSError:
                    continue
            # absolute spellings arrive through project()-anchor expansion —
            # normalize them back to tree-relative, dropping anything that
            # escapes the adopted tree (the install interface names where
            # headers GO, not where they ARE).
            rooted_includes = []
            for inc in declared_includes:
                if inc.startswith("/"):
                    try:
                        inc = Path(inc).resolve().relative_to(directory.resolve()).as_posix()
                    except ValueError:
                        continue
                if inc and inc not in rooted_includes:
                    rooted_includes.append(inc)
            declared_includes = rooted_includes
            cmake_include_dirs = declared_includes or _derive_include_dirs(directory, all_target_sources, inputs.headers)
            for _, out_rel in written_pairs:
                # configured-output dirs are a necessary include surface but
                # never a complete one — folding them into declared_includes
                # before the or-shadow let a lone "." suppress the entire
                # derivation, and simdjson's library compiled with neither
                # include/ nor src/ exactly that way. they union into the
                # result instead.
                out_dir = str(Path(out_rel).parent).replace("\\", "/")
                if not out_dir:
                    out_dir = "."
                # a configured output lands next to the tree's own headers
                # when the project mirrors its source layout into the binary
                # tree — libssh generates include/libssh/libssh_version.h
                # exactly where include/libssh/poll.h already lives. joining
                # that directory project-wide shadows the system poll.h for
                # every angled <poll.h> in the compile exactly like the
                # libxml2 string.h trap — the output stays reachable through
                # the spelling consumers actually use (libssh/libssh_version.h
                # resolves through the include/ root already present).
                shadowed = False
                if out_dir not in ("", "."):
                    try:
                        for existing in (directory / out_dir).glob("*.h"):
                            if Path("/usr/include", existing.name).is_file() or any(
                                (multiarch / existing.name).is_file()
                                for multiarch in Path("/usr/include").glob("*-linux-gnu")
                            ):
                                shadowed = True
                                break
                    except OSError:
                        pass
                if not shadowed and out_dir not in cmake_include_dirs:
                    cmake_include_dirs.append(out_dir)
            includes_line = ""
            if cmake_include_dirs:
                includes_line = "includes = [" + ", ".join(f'"{d}"' for d in cmake_include_dirs) + "]\n"
            # per-target scope is cmake's exact truth: target_include_directories
            # belongs to the named target's own compile line, never to its
            # siblings. ninja's libninja-re2c is the only target cmake gives
            # -Isrc — leaking it project-wide shadowed the bundled getopt.h
            # over the system header for every other target in the tree.
            if scoped_target_includes:
                import posixpath as _posix_scoped

                def _root_scoped_includes(pairs):
                    rooted = []
                    for scoped_dir, anchor_parent in pairs:
                        inc_value = scoped_dir
                        if not inc_value.startswith("/") and not inc_value.startswith("$"):
                            try:
                                rel_anchor = anchor_parent.resolve().relative_to(directory.resolve()).as_posix()
                            except ValueError:
                                rel_anchor = ""
                            inc_value = _posix_scoped.normpath(_posix_scoped.join(rel_anchor, inc_value)) if rel_anchor else _posix_scoped.normpath(inc_value)
                        if inc_value.startswith("/"):
                            try:
                                inc_value = Path(inc_value).resolve().relative_to(directory.resolve()).as_posix()
                            except ValueError:
                                continue
                        if inc_value and not inc_value.startswith("$") and inc_value not in rooted:
                            rooted.append(inc_value)
                    return rooted

                # object-composition compile truth: a composite embedding
                # $<TARGET_OBJECTS:leaf> units compiles them with the LEAF's
                # compile surface in cmake — the objects never recompile per
                # consumer. the flatten carries the units into the composite,
                # so the composite's compile line must carry the leaf's
                # scoped includes or libre's re-shared compiles re-objs'
                # units with neither include/ nor anything else.
                object_refs_by_name = {}
                for _tgt in cmake_targets:
                    if isinstance(_tgt, dict) and _tgt.get("object_refs"):
                        object_refs_by_name[_tgt["name"]] = list(_tgt["object_refs"])
                rewritten = []
                for chunk in targets_block.split("\n\n"):
                    name_match = re.search(r'(?m)^name = "([^"]+)"', chunk)
                    chunk_name = name_match.group(1) if name_match else None
                    scoped_entry = scoped_target_includes.get(chunk_name) if chunk_name else None
                    leaf_pairs = []
                    for _leaf in object_refs_by_name.get(chunk_name, []):
                        _leaf_entry = scoped_target_includes.get(_leaf)
                        if _leaf_entry:
                            leaf_pairs.extend(_leaf_entry["private"] + _leaf_entry["interface"])
                    if not scoped_entry and not leaf_pairs:
                        rewritten.append(chunk)
                        continue
                    own_rooted = _root_scoped_includes((scoped_entry["private"] + scoped_entry["interface"]) if scoped_entry else [])
                    for _leaf_pair in leaf_pairs:
                        if _leaf_pair not in (scoped_entry["private"] + scoped_entry["interface"] if scoped_entry else []):
                            own_rooted.extend(x for x in _root_scoped_includes([_leaf_pair]) if x not in own_rooted)
                    consumer_rooted = _root_scoped_includes(scoped_entry["interface"] if scoped_entry else [])
                    # the project-level set is directory-global truth in cmake
                    # (include_directories applies to every target in scope)
                    # plus the generated-configure output dirs — clap target
                    # keys replace rather than append, so the scoped override
                    # must carry the union or the target loses ares_config.h
                    # and its siblings the moment any scoped dir exists.
                    for proj_inc in cmake_include_dirs or []:
                        if proj_inc not in own_rooted:
                            own_rooted.append(proj_inc)
                    # own-compile truth is PRIVATE+PUBLIC — the target reads its
                    # whole declared surface; consumer truth is PUBLIC+INTERFACE
                    # alone, and serialization keeps the channels separate so
                    # link-time propagation never leaks a private directory into
                    # a sibling's compile line.
                    if own_rooted:
                        chunk = chunk + "\nincludes = [" + ", ".join(f'"{d}"' for d in own_rooted) + "]"
                    if own_rooted or consumer_rooted:
                        chunk = chunk + "\ninterface_includes = [" + ", ".join(f'"{d}"' for d in consumer_rooted) + "]"
                    rewritten.append(chunk)
                targets_block = "\n\n".join(rewritten)
            toml_path.write_text(
                f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nadopted_with = "{__version__}"\n{includes_line}warnings = true\n\n{targets_block}\n{configure_block}',
                encoding="utf-8",
            )
            print(
                f"Created {toml_path} translating {len(cmake_targets)} cmake target(s) natively "
                f"({voted} of {len(non_main_units)} units voted) — review, then{shell_label}: clap build {argument}"
            )
            if cmake_hint:
                print(f"CMake passthrough{shell_label}: {cmake_hint}")
            # external-dependency honesty: link entries that are cmake target
            # names from a project this tree does not carry will never resolve
            # as system libraries — -labsl_strings finds nothing on any host.
            # the multi-library composition mechanism answers them exactly,
            # but only once the dependency is pinned, so the honest adoption
            # ends with the provisioning command, not a link failure.
            sibling_names = {t.get("name") for t in cmake_targets if isinstance(t, dict)}
            external_hints = {}
            for target in cmake_targets:
                if not isinstance(target, dict):
                    continue
                for lib in target.get("libraries", []) or []:
                    if not isinstance(lib, str) or lib in sibling_names:
                        continue
                    for prefix, (dep_name, dep_url) in _EXTERNAL_DEPENDENCY_REPOS.items():
                        if lib.startswith(prefix) or lib == prefix.rstrip("_"):
                            external_hints.setdefault(dep_name, dep_url)
            if external_hints:
                print(
                    "note: this tree links cmake targets from external project(s) it does not carry — "
                    "the libraries entries are target references, not system libraries.",
                    file=sys.stderr,
                )
                for dep_name, dep_url in sorted(external_hints.items()):
                    print(f"  provision with: clap add --git {dep_url}", file=sys.stderr)
            return 0
        if not discovered:
            print(
                f"No C/C++ sources found to adopt. For a fresh scaffold{shell_label}: clap init {argument}",
                file=sys.stderr,
            )
            return 2
        main_pattern = re.compile(r"(?m)^\s*(?:int|auto)\s+main\s*\(")
        ifdef_close = re.compile(r"^\s*#\s*endif")

        def _main_is_unconditional(text: str, main_start: int) -> bool:
            # zlib keeps `int main` inside inflate.c under #ifdef TEST — a unit
            # test entry point compiled out by default, in a file that is
            # library code in every real build. treating that file as a main
            # carrier excludes the compression engine itself from the library,
            # which is the worst adoption outcome available: it links nothing
            # and the failure only surfaces at first use. a main inside an
            # unclosed preprocessor conditional is conditional code, and
            # conditional mains do not disqualify library units.
            #
            # the scan is a bounded preprocessor: sqlite's shell.c gates its
            # entry point on #if SQLITE_SHELL_IS_UTF8, a macro the file itself
            # defines to 1 on every non-windows host — textually conditional,
            # statically decidable. frames evaluate positionally: defined()
            # over macros seen so far, host truth for platform macros, boolean
            # algebra over both. anything undecidable stays conditional — the
            # honest direction, since a maybe-conditional main never convicts
            # library code.
            host_defined = {"__linux__", "__unix__", "__GNUC__", "__clang__", "__posix__"}
            if os.name == "nt":
                host_defined = {"_WIN32", "WIN32"}
            defines = {}

            def _eval_expr(expr):
                # recursive descent over the preprocessor boolean grammar:
                # defined(X), bare identifiers, integer literals, ! && || and
                # parentheses. answers True, False, or None when anything is
                # not statically decidable.
                tokens = re.findall(r"defined\s*\(\s*[A-Za-z_][A-Za-z0-9_]*\s*\)|[A-Za-z_][A-Za-z0-9_]*|\d+|&&|\|\||[()!]", expr)
                pos = [0]

                def peek():
                    return tokens[pos[0]] if pos[0] < len(tokens) else None

                def take():
                    token = peek()
                    pos[0] += 1
                    return token

                def parse_primary():
                    token = take()
                    if token is None:
                        return None
                    if token == "!":
                        value = parse_primary()
                        return None if value is None else (not value)
                    if token == "(":
                        value = parse_or()
                        if take() != ")":
                            return None
                        return value
                    defined_match = re.match(r"defined\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*\)", token)
                    if defined_match:
                        name = defined_match.group(1)
                        return name in defines or name in host_defined
                    if token.isdigit():
                        return int(token) != 0
                    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", token):
                        if token in defines:
                            return bool(defines[token])
                        if token in host_defined:
                            return True
                        # an undefined identifier in #if arithmetic is 0 by
                        # the preprocessor's own rules, not unknown — sqlite
                        # gates entry points on #if !SQLITE_OS_WINRT, true on
                        # every host exactly because the macro is absent.
                        return False
                    return None

                def parse_and():
                    left = parse_primary()
                    while peek() == "&&":
                        take()
                        right = parse_primary()
                        if left is False or right is False:
                            left = False
                        elif left is None or right is None:
                            left = None
                        else:
                            left = left and right
                    return left

                def parse_or():
                    left = parse_and()
                    while peek() == "||":
                        take()
                        right = parse_and()
                        if left is True or right is True:
                            left = True
                        elif left is None or right is None:
                            left = None
                        else:
                            left = left or right
                    return left

                if not tokens:
                    return None
                return parse_or()

            # frames: (parent_live, branch_live, condition) — live values are
            # True, False, or None when the condition cannot be decided.
            frames = []
            define_match = re.compile(r"^\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(?\s*(-?\d+)\s*\)?)?\s*$")
            undef_match = re.compile(r"^\s*#\s*undef\s+([A-Za-z_][A-Za-z0-9_]*)")
            if_match = re.compile(r"^\s*#\s*if\s+(.+)$")
            ifdef_match = re.compile(r"^\s*#\s*ifdef\s+([A-Za-z_][A-Za-z0-9_]*)")
            ifndef_match = re.compile(r"^\s*#\s*ifndef\s+([A-Za-z_][A-Za-z0-9_]*)")
            else_match = re.compile(r"^\s*#\s*else\b")
            elif_match = re.compile(r"^\s*#\s*elif\b")

            def fully_live():
                return all(frame[1] is True for frame in frames)

            for line in text[:main_start].splitlines():
                innermost = frames[-1][1] if frames else True
                parent_live = innermost if innermost is not None else None
                hit = ifndef_match.match(line) or ifdef_match.match(line)
                if hit:
                    name = hit.group(1)
                    present = name in defines or name in host_defined
                    cond = present if ifdef_match.match(line) else (not present)
                    if parent_live is True:
                        live = cond
                    elif parent_live is False:
                        live = False
                    else:
                        live = None if cond else False
                    frames.append([parent_live, live, cond])
                    continue
                hit = if_match.match(line)
                if hit and not else_match.match(line) and not elif_match.match(line):
                    cond = _eval_expr(hit.group(1))
                    if parent_live is True:
                        live = cond
                    elif parent_live is False:
                        live = False
                    else:
                        live = None if cond is not False else False
                    frames.append([parent_live, live, cond])
                    continue
                if elif_match.match(line) or else_match.match(line):
                    if frames:
                        frame = frames[-1]
                        cond = frame[2]
                        flipped = None if cond is None else (not cond)
                        frame[1] = None if flipped is None else (flipped if frame[0] else False)
                    continue
                if ifdef_close.match(line):
                    if frames:
                        frames.pop()
                    continue
                if fully_live():
                    hit = define_match.match(line)
                    if hit:
                        defines[hit.group(1)] = int(hit.group(2)) if hit.group(2) is not None else 1
                    elif undef_match.match(line):
                        defines.pop(undef_match.match(line).group(1), None)
            return not frames or all(frame[1] is True for frame in frames)

        main_carriers = []
        for path in discovered:
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            # every spelling is evidence, not just the first: sqlite's shell.c
            # carries a conditional plain main for one build flavour at line
            # five thousand and the real decorated entry point thirty thousand
            # lines later — the first match answering conditional must not
            # acquit the rest, exactly the standard the library-exclusion
            # pass already holds.
            if any(
                _main_is_unconditional(text, match.start())
                for match in main_pattern.finditer(text)
            ):
                main_carriers.append(path.relative_to(directory).as_posix())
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
        # several unconditional entry points are not a configuration error —
        # they are a multi-tool tree. lua ships lua.c beside luac.c exactly,
        # and dropping every harness but one loses the compiler. the carriers
        # compose instead: each becomes its own executable target over the
        # library the non-carrier units build, the same shape harnesses
        # already compose in library-first trees.
        multi_composition_carriers = list(main_carriers) if len(main_carriers) > 1 else []
        if multi_composition_carriers:
            excluded_mains = list(main_carriers)
        excluded_set = set(excluded_mains)
        sources = sorted(
            path.relative_to(directory).as_posix()
            for path in discovered
            if path.relative_to(directory).as_posix() not in excluded_set
        )
        # directory-vocabulary conviction in the flat scan exactly like the
        # cmake-target conviction: units under test/example/sample/benchmark
        # directories are never the product — they need generated harness
        # headers, framework dependencies, and asset pipelines the static
        # tree cannot carry, and their inclusion breaks the build for every
        # consumer of the actual library. the guard is the small-tree truth:
        # when the conviction would empty the selection entirely the tree's
        # whole content lives there and the glob stands — a wrong guess is
        # worse than an honest extra unit.
        def _non_product_dir(unit):
            parts = unit.replace("\\", "/").split("/")
            return any(
                part.lower() in ("test", "tests", "testing", "example", "examples", "sample", "samples", "benchmark", "benchmarks", "cmake")
                for part in parts[:-1]
            )
        convicted_sources = [unit for unit in sources if not _non_product_dir(unit)]
        if convicted_sources:
            sources = convicted_sources
        # makefile-informed pruning: hand-written makes carry upstream's own
        # source selection in object-list variables (redis REDIS_SERVER_OBJ is
        # the canonical shape), and globbing every .c in the tree pulls units
        # the project never compiles — benchmark tools, test harnesses,
        # alternative implementations. parse simple VAR = obj.o assignments
        # (backslash continuations, $(VAR) indirection — fixed vocabulary, the
        # same way configure.ac extraction works), and any object stem named
        # by any variable votes for its source. sources no variable votes for
        # drop out with a review note. when extraction finds nothing — pattern
        # rules, recursive invocations, generated lists — the glob stands,
        # because a wrong guess is worse than an honest extra unit.
        def _makefile_object_stems(root):
            # automake carries the selection literally: *_SOURCES variables
            # list the very files, sometimes tree-relative globs — tmux's
            # dist_tmux_SOURCES is the canonical shape. @SUBST@ tokens are
            # configure-time knowledge, honestly unresolvable here.
            for am in sorted(root.glob("*.am")) + sorted(root.glob("src/*.am")):
                try:
                    am_text = am.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                am_text = re.sub(r"#[^\n]*", "", am_text)
                am_text = re.sub(r"\\\n", " ", am_text)
                # variable indirection is automake's everyday shape — jq writes
                # libjq_la_SOURCES = ${LIBJQ_SRC} and defines the list fifty
                # lines up. resolve one-assignment-deep the same way the plain
                # makefile branch does, or the vote collapses to the two
                # literal programs and pruning never engages.
                # conditional regions corrupt the flat assignment table:
                # htop assigns myhtopplatsources once per platform inside
                # if HTOP_* blocks, and last-wins flat capture would resolve
                # every reference to the unsupported fallback. the vote is
                # about the unconditional selection, so the table is built
                # from text with conditional regions stripped out — platform
                # resolution is the platform mechanism's business now.
                # the vote itself scans the FULL text though, conditional
                # regions included: a unit named in any configuration's
                # _SOURCES is a real build input in that configuration —
                # htop's pcp/ units live inside if HTOP_PCP, and an
                # unconditional-only vote convicts them for a configuration
                # choice, which is never adoption's call. resolution still
                # uses the unconditional table exclusively, so fallback
                # corruption stays out exactly as before.
                unconditional_lines = []
                skip_depth = 0
                for am_line in am_text.splitlines():
                    stripped_am = am_line.strip()
                    if re.match(r"^if\s+!?[A-Z][A-Z0-9_]*$", stripped_am):
                        skip_depth += 1
                        continue
                    if stripped_am == "endif":
                        skip_depth = max(0, skip_depth - 1)
                        continue
                    if stripped_am == "else":
                        continue
                    if skip_depth == 0:
                        unconditional_lines.append(am_line)
                am_unconditional = "\n".join(unconditional_lines)
                am_assignments = {}
                for assign in re.finditer(r"(?m)^([A-Za-z_][A-Za-z0-9_]*)[ \t]*[:+]?=[ \t]*(.+)$", am_unconditional):
                    am_assignments[assign.group(1)] = assign.group(2).strip()
                # union-resolution for membership: a variable assigned once
                # per platform inside conditional regions — htop's
                # myhtopplatsources = $(linux_platform_sources) with the
                # linux_platform_sources assignment itself conditional — is
                # every one of its alternatives depending on configuration.
                # the vote asks "is this unit built in ANY configuration",
                # so resolution unions every assignment in the full file:
                # over-inclusion is the safe direction exactly where pruning
                # is destructive.
                am_union = {}
                for union_assign in re.finditer(r"(?m)^([A-Za-z_][A-Za-z0-9_]*)[ \t]*[:+]?=[ \t]*(.+)$", am_text):
                    am_union.setdefault(union_assign.group(1), []).append(union_assign.group(2).strip())
                def _am_resolve(value, depth=0):
                    if depth > 10:
                        return value
                    def _am_sub(m):
                        key = m.group(1) or m.group(2)
                        if key in am_union:
                            return " ".join(am_union[key])
                        return am_assignments.get(key, m.group(0))
                    expanded = re.sub(r"\$\(([A-Za-z0-9_]+)\)|\$\{([A-Za-z0-9_]+)\}", _am_sub, value)
                    return _am_resolve(expanded, depth + 1) if expanded != value else value
                am_stems = set()
                for match in re.finditer(r"(?m)^([A-Za-z0-9_]*_SOURCES)[ \t]*[:+]?=[ \t]*(.+)$", am_text):
                    # automake semantics, not a guess: EXTRA_ variables are
                    # distribution-only — the tree ships those units for
                    # conditional compilation the makefile never performs by
                    # default, so they must not vote. tmux's compat/*.[ch]
                    # glob is exactly this shape.
                    if "EXTRA" in match.group(1):
                        continue
                    for token in _am_resolve(match.group(2)).split():
                        if "@" in token:
                            continue
                        if "*" in token:
                            for hit in sorted(root.glob(token)):
                                if hit.suffix.lower() in (".c", ".cc", ".cpp", ".cxx", ".c++"):
                                    am_stems.add(hit.stem)
                            continue
                        if token.endswith((".c", ".cc", ".cpp", ".cxx", ".c++", ".C")):
                            stem = Path(token).stem
                            if re.match(r"^[A-Za-z0-9_+.-]+$", stem):
                                am_stems.add(stem)
                        elif token.endswith((".y", ".l")):
                            # automake grammar semantics: foo.y compiles to a
                            # generated foo.c which is the unit the link
                            # consumes — release tarballs ship it pregenerated
                            # exactly so the build needs no yacc. voting the
                            # stem adopts the pregenerated unit where it ships.
                            stem = Path(token).stem
                            if re.match(r"^[A-Za-z0-9_+.-]+$", stem):
                                am_stems.add(stem)
                if len(am_stems) >= 3:
                    return am_stems
            for candidate in (root / "GNUmakefile", root / "makefile", root / "Makefile", root / "src" / "Makefile"):
                if not candidate.is_file():
                    continue
                try:
                    text = candidate.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                # strip comments, join continuations
                text = re.sub(r"#[^\n]*", "", text)
                text = re.sub(r"\\\n", " ", text)
                # include chains are make semantics exactly — and the
                # generated-forwarder shape with them: htslib's `include
                # htscodecs.mk` names a file configure generates whose
                # default content the Makefile's own rule spells out
                # (`include htscodecs_bundled.mk`). when the include target
                # is absent and a rule generating it exists, the echo lines
                # of that rule ARE the included content — the makefile
                # itself is the evidence.
                include_texts = []
                seen_inc = set()
                inc_queue = list(re.finditer(r"(?m)^\s*-?include\s+([A-Za-z0-9_./+-]+)", text))
                while inc_queue and len(seen_inc) < 5:
                    inc_match = inc_queue.pop(0)
                    inc_name = inc_match.group(1)
                    if inc_name in seen_inc:
                        continue
                    seen_inc.add(inc_name)
                    inc_path = root / inc_name
                    inc_text = None
                    if inc_path.is_file():
                        try:
                            inc_text = inc_path.read_text(encoding="utf-8", errors="ignore")
                        except OSError:
                            inc_text = None
                    if inc_text is None:
                        # the generation-rule fallback: a rule named exactly
                        # the include target whose recipe echo/printf lines
                        # carry literal `include other.mk` content forwards
                        # the chain — htslib's htscodecs.mk is this shape.
                        gen_rule = re.search(r"(?m)^" + re.escape(inc_name) + r"\s*:.*$", text)
                        if gen_rule:
                            rule_start = gen_rule.end()
                            recipe_lines = []
                            for after_line in text[rule_start:].splitlines()[1:12]:
                                if after_line.startswith("\t") or after_line.startswith("    "):
                                    recipe_lines.append(after_line.strip())
                                elif after_line.strip() and not after_line.startswith(("\t", " ")):
                                    break
                            forward = []
                            for recipe in recipe_lines:
                                for echo_match in re.finditer(r"echo\s+'([^']*include[^']*)'", recipe):
                                    forward.append(echo_match.group(1))
                            for fwd in forward:
                                fwd_match = re.search(r"include\s+\S*?([A-Za-z0-9_./+-]+\.mk)", fwd)
                                if fwd_match:
                                    fwd_path = root / fwd_match.group(1)
                                    if fwd_path.is_file():
                                        try:
                                            inc_text = fwd_path.read_text(encoding="utf-8", errors="ignore")
                                        except OSError:
                                            inc_text = None
                                        break
                    if inc_text:
                        inc_text = re.sub(r"#[^\n]*", "", inc_text)
                        inc_text = re.sub(r"\\\n", " ", inc_text)
                        include_texts.append(inc_text)
                        for nested in re.finditer(r"(?m)^\s*-?include\s+([A-Za-z0-9_./+-]+)", inc_text):
                            inc_queue.append(nested)
                for inc_text in include_texts:
                    text = text + "\n" + inc_text
                assignments = {}
                for match in re.finditer(r"(?m)^([A-Za-z_][A-Za-z0-9_]*)[ \t]*[:+]?=[ \t]*(.+)$", text):
                    assignments.setdefault(match.group(1), match.group(2).strip())
                # resolve $(VAR)/${VAR} indirection, bounded passes.
                # substitution references are make's own vocabulary:
                # $(HTSCODECS_SOURCES:.c=.o) rewrites every element's suffix
                # exactly, and htslib's object list exists nowhere else.
                def _resolve(value, depth=0):
                    if depth > 10:
                        return value
                    def _sub(m):
                        return assignments.get(m.group(1) or m.group(2), m.group(0))
                    expanded = re.sub(r"\$\(([A-Za-z0-9_]+):\.([A-Za-z0-9_]+)=\.([A-Za-z0-9_]+)\)", lambda m: " ".join(
                        (el[:-(len(m.group(2)) + 1)] + "." + m.group(3)) if el.endswith("." + m.group(2)) else el
                        for el in assignments.get(m.group(1), m.group(0)).split()), value)
                    expanded = re.sub(r"\$\(([A-Za-z0-9_]+)\)|\$\{([A-Za-z0-9_]+)\}", _sub, expanded)
                    return _resolve(expanded, depth + 1) if expanded != value else value
                stems = set()
                for var, raw in assignments.items():
                    resolved = _resolve(raw)
                    for token in resolved.split():
                        if token.endswith((".o", ".obj")):
                            stem = Path(token).stem
                            if re.match(r"^[A-Za-z0-9_+.-]+$", stem):
                                stems.add(stem)
                # target dependency lines are make's own selection vocabulary:
                # pigz writes `pigz: pigz.o yarn.o try.o $(ZOP)` with the
                # objects spelled on the rule line itself, never inside a
                # variable — scanning assignments alone misses every literal
                # one. a prerequisite object is a unit the build compiles by
                # make semantics exactly, so it votes the same way.
                for rule in re.finditer(r"(?m)^([A-Za-z0-9_.+-]+)\s*:(?!=)(.*)$", text):
                    for token in _resolve(rule.group(2)).split():
                        if token.endswith((".o", ".obj")):
                            stem = Path(token).stem
                            if re.match(r"^[A-Za-z0-9_+.-]+$", stem):
                                stems.add(stem)
                if len(stems) >= 3:
                    return stems
            return set()

        def _makefile_link_libraries(root):
            # the makefile's own link vocabulary: LIBS/LDLIBS-style variables
            # spell exactly what the default link consumes — pigz's
            # `LIBS=-lm -lpthread -lz` is the canonical shape. these are
            # system libraries the linker resolves by name, the same
            # semantics the manifest's libraries list carries, so the
            # translation is honest rather than a guess.
            libs = []
            for candidate in (root / "GNUmakefile", root / "makefile", root / "Makefile", root / "src" / "Makefile"):
                if not candidate.is_file():
                    continue
                try:
                    text = candidate.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                text = re.sub(r"#[^\n]*", "", text)
                text = re.sub(r"\\\n", " ", text)
                assignments = {}
                for match in re.finditer(r"(?m)^([A-Za-z_][A-Za-z0-9_]*)[ \t]*[:+]?=[ \t]*(.+)$", text):
                    assignments[match.group(1)] = match.group(2).strip()
                for var in ("LIBS", "LDLIBS", "LDLIBS", "EXTRA_LIBS"):
                    raw = assignments.get(var)
                    if not raw:
                        continue
                    for token in raw.split():
                        if token.startswith("-l") and len(token) > 2:
                            name = token[2:]
                            if re.match(r"^[A-Za-z0-9_+.-]+$", name) and name not in libs:
                                libs.append(name)
                        elif re.match(r"^lib([A-Za-z0-9_+.-]+)\.(a|so)$", token):
                            name = re.match(r"^lib([A-Za-z0-9_+.-]+)\.(a|so)$", token).group(1)
                            if name not in libs:
                                libs.append(name)
                if libs:
                    return libs
            return libs

        makefile_voted = None
        object_stems = _makefile_object_stems(directory)
        if object_stems:
            stem_index = {}
            for rel in sources:
                stem_index.setdefault(Path(rel).stem, []).append(rel)
            voted = set()
            for stem in object_stems:
                for rel in stem_index.get(stem, []):
                    voted.add(rel)
            makefile_voted = voted
        quoted = ", ".join(f'"{name}"' for name in sources)
        # carriers compose as their own executables but share the project's
        # include set — a header only a carrier names (redis-cli's linenoise.h)
        # still must resolve or the composed tool never compiles. scanning the
        # carriers beside the library units is exact here: the emitted includes
        # are project-global either way.
        include_dirs = _derive_include_dirs(directory, list(sources) + list(main_carriers), inputs.headers)
        includes = ""
        if include_dirs:
            includes = "includes = [" + ", ".join(f'"{d}"' for d in include_dirs) + "]\n"
        makefile_libraries = _makefile_link_libraries(directory)
        libraries_line = ""
        if makefile_libraries:
            libraries_line = "libraries = [" + ", ".join(f'"{lib}"' for lib in makefile_libraries) + "]\n"
        # configure templates are part of the tree's build contract — a cmakein
        # or .h.in that never substitutes is a header full of literal @VARS@ the
        # compiler chokes on. detect them and write the [[configure]] entries
        # adoption would otherwise demand by hand, deriving the probe set from
        # the template itself: the HAVE_FOO_H / HAVE_BAR conventions are strong
        # enough that the template literally names the checks it needs.
        configure_block = ""
        found_templates = inputs.templates
        derived_checks = []
        seen_check_vars = set()
        configure_entries = []
        claimed_outputs = set()
        def _template_preference(template):
            # both dialects often ship side by side targeting the same output
            # (zlib carries zconf.h.in AND zconf.h.cmakein) — the cmakein form
            # is the dialect written for substitution engines, the plain .in
            # is autoconf's; when they collide the cmakein wins, and a second
            # claimant for the same output is dropped rather than clobbering.
            return 0 if template.name.endswith(".cmakein") else 1
        found_templates.sort(key=_template_preference)
        for template in found_templates[:4]:
            rel_template = template.relative_to(directory).as_posix()
            if template.name.endswith(".cmakein"):
                out_name = template.name[: -len(".cmakein")]
            elif template.name.endswith(".in"):
                out_name = template.name[: -len(".in")]
            else:
                out_name = template.name
            rel_output = (template.parent.relative_to(directory) / out_name).as_posix()
            if rel_output in claimed_outputs:
                continue
            claimed_outputs.add(rel_output)
            configure_entries.append((rel_template, rel_output))
            try:
                template_text = template.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for var in re.findall(r"(?:#cmakedefine(?:01)?|#undef)\s+([A-Z][A-Z0-9_]+)", template_text):
                if var in seen_check_vars:
                    continue
                seen_check_vars.add(var)
                # the convention carries vendor prefixes — zlib writes
                # Z_HAVE_UNISTD_H where autoconf writes HAVE_UNISTD_H — so the
                # anchor is the HAVE_ infix, not the string start. SYS_/bits of
                # the name map to sys/ paths the same way either dialect means.
                include_match = re.search(r"(?:^|_)HAVE_([A-Z0-9_]+)_H$", var)
                if include_match:
                    stem = include_match.group(1)
                    if stem.startswith("SYS_"):
                        header = "sys/" + stem[len("SYS_"):].lower().replace("_", "/") + ".h"
                    else:
                        header = stem.lower() + ".h"
                    derived_checks.append(("include", header, var))
                elif re.search(r"(?:^|_)HAVE_[A-Z0-9_]+$", var) and not var.endswith(("_H", "_HPP")):
                    func = re.search(r"(?:^|_)HAVE_([A-Z0-9_]+)$", var).group(1).lower()
                    derived_checks.append(("function", func, var))
        # autoconf's other shape: configure.ac carries the probe set literally.
        # AC_CHECK_HEADERS/AC_CHECK_FUNCS/AC_REPLACE_FUNCS are fixed-vocabulary
        # macros — parsing them recovers exactly what a configure run probes,
        # no m4 understanding required. when the tree never ships a config.h
        # template the defines travel on the compile line instead (the @DEFS@
        # idiom — tmux's shape), which is what define = true means.
        autoconf_checks = []
        ac_wants_gnu_source = False
        ac_packages = []
        ac_features = []
        ac_result = {}
        configure_ac = directory / "configure.ac"
        if configure_ac.is_file():
            try:
                from .configure import parse_configure_ac
                ac_text = configure_ac.read_text(encoding="utf-8", errors="ignore")
                # AC_USE_SYSTEM_EXTENSIONS is fixed vocabulary: on glibc it
                # is what puts _GNU_SOURCE on every compile line, and without
                # it vasprintf/ppoll/signalfd probes false-negative while the
                # units using them fail on implicit declarations.
                ac_wants_gnu_source = "AC_USE_SYSTEM_EXTENSIONS" in ac_text or "AC_GNU_SOURCE" in ac_text
                ac_result = parse_configure_ac(ac_text)
                ac_packages = ac_result.get("packages", [])
                ac_features = list(ac_result.get("features", []))
                # A template names the result, not the library or headers
                # needed to obtain it. Prefer an explicit link check over a
                # guessed function of the same name, still writing it once.
                linked_vars = {
                    probe["var"] for probe in ac_result["checks"][:256] if probe.get("link")
                }
                derived_checks = [
                    item for item in derived_checks
                    if item[0] != "function" or item[2] not in linked_vars
                ]
                # configure.ac's literal probes are the authored truth — the
                # template-derived reconstruction guesses subject spellings
                # (HAVE_NCURSESW_CURSES_H unmangles to ncursesw_curses.h
                # while autoconf means ncursesw/curses.h), so a var configure
                # probes explicitly must never be suppressed by the template
                # guessing the same name worse.
                for probe in ac_result["checks"]:
                    autoconf_checks.append(probe)
            except OSError:
                pass
        # the autoheader shape: most autotools projects generate config.h.in
        # at autoreconf time, so a git checkout carries no template at all —
        # yet every unit does #include "config.h" and the probes adoption
        # extracted are exactly the content autoheader would template. when
        # configure.ac declares the header and no template ships, synthesis
        # is not a guess: #undef lines for the probe set are literally what
        # autoheader emits, and clap's configure substitution answers them
        # against the target exactly like a configure run.
        # probe-less autotools trees are the same shape: autoheader emits
        # config.h even when configure.ac probes nothing — libuev declares
        # the header, every unit includes it, and zero probes means an
        # empty template, not no template. the synthesis is still exactly
        # what autoheader emits: the guard plus whatever undefs the probe
        # set carries, empty when the set is empty.
        if ac_result and ac_result.get("config_headers"):
            for config_header in ac_result["config_headers"]:
                header_name = Path(config_header).name
                template_candidates = [
                    directory / (config_header + ".in"),
                    directory / (config_header + ".in.in"),
                    directory / header_name.replace(".h", "") / (config_header + ".in"),
                ]
                if any(candidate.is_file() for candidate in template_candidates):
                    continue
                if any(entry[1] == config_header for entry in configure_entries):
                    continue
                template_dir = directory / ".clap-templates"
                try:
                    template_dir.mkdir(exist_ok=True)
                    template_path = template_dir / (header_name + ".in")
                    undef_lines = []
                    seen_undef = set()
                    for probe in autoconf_checks:
                        var = probe.get("var", "")
                        if var and re.match(r"^[A-Z][A-Z0-9_]*$", var) and var not in seen_undef:
                            seen_undef.add(var)
                            undef_lines.append("#undef " + var)
                    # value-carrying literal defines are autoheader vocabulary
                    # too — the #undef line is exactly what autoheader writes
                    # for htop's COPYRIGHT, and substitution answers it from
                    # the static value configure.ac carries.
                    for literal_name in (ac_result.get("literal_defines", {}) if ac_result else {}):
                        if literal_name not in seen_undef:
                            seen_undef.add(literal_name)
                            undef_lines.append("#undef " + literal_name)
                    header_guard = "// synthesized by clap adoption: the tree carries no " + header_name + ".in\n"
                    header_guard += "// because autoheader generates it at autoreconf time.\n"
                    header_guard += "// the #undef set is the probe vocabulary configure.ac declares.\n"
                    # the package family is not probe vocabulary — autoconf
                    # substitutes it into every config header unconditionally,
                    # and units printing their version read exactly these.
                    package_lines = []
                    for package_var in ("PACKAGE", "PACKAGE_NAME", "PACKAGE_VERSION", "PACKAGE_STRING", "PACKAGE_TARNAME", "VERSION"):
                        package_lines.append("#define " + package_var + ' "@' + package_var + '@"')
                    undef_lines = package_lines + undef_lines
                    template_path.write_text(header_guard + "\n".join(undef_lines) + "\n", encoding="utf-8")
                    rel_synth = ".clap-templates/" + header_name + ".in"
                    configure_entries.append((rel_synth, config_header))
                except OSError:
                    pass
        # makefile-generated headers the git tree never ships: jq's
        # src/version.h is a sed of the distribution VERSION, nano's
        # revision.h is git-conditional with an empty touch fallback. both
        # are configure outputs in everything but name — synthesis writes
        # the template the upstream recipe implies and the substitution
        # engine answers it exactly like the makefile rule would have.
        if ac_result and not ac_result.get("_generated_scanned"):
            try:
                from .configure import scan_generated_headers
                am_files = list(directory.glob("Makefile.am")) + sorted(directory.glob("*/Makefile.am"))
                # plain makefiles carry the same generated-header rules —
                # htslib's version.h is an echo of PACKAGE_VERSION in the
                # top-level Makefile, and the platform-spelling chain
                # applies exactly like the flag extraction above.
                if (directory / "Makefile").is_file():
                    am_files.append(directory / "Makefile")
                else:
                    import platform as _plat_gen
                    host_mk = {"Linux": "linux", "Darwin": "macos"}.get(_plat_gen.system())
                    if host_mk and (directory / f"Makefile.{host_mk}").is_file():
                        am_files.append(directory / f"Makefile.{host_mk}")
                for am_file in am_files[:4]:
                    try:
                        am_text = am_file.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    scan = scan_generated_headers(am_text)
                    if not scan:
                        continue
                    try:
                        am_rel = am_file.parent.relative_to(directory)
                    except ValueError:
                        continue
                    for target, info in scan.items():
                        rel_output = target if str(am_rel) == "." else (am_rel / target).as_posix()
                        if (directory / rel_output).exists():
                            continue
                        if any(entry[1] == rel_output for entry in configure_entries):
                            continue
                        basename = Path(target).name
                        # include evidence: at least one adopted unit must
                        # actually include the header, otherwise the rule
                        # serves a build adoption never performs.
                        evidence = False
                        for rel in sources[:64]:
                            try:
                                unit_text = (directory / rel).read_text(encoding="utf-8", errors="ignore")
                            except OSError:
                                continue
                            if '"' + basename + '"' in unit_text or '"' + target + '"' in unit_text:
                                evidence = True
                                break
                        if not evidence:
                            continue
                        if info["kind"] == "embedded":
                            # the transformation is final content, not a
                            # template — nothing substitutes, so the output
                            # the makefile would write is written directly.
                            from .configure import stringify_c_lines
                            input_rel = re.sub(r"^\$\(srcdir\)/|^\$\{srcdir\}/|^\$\(top_srcdir\)/|^\$\{top_srcdir\}/", "", info["input"])
                            input_abs = (am_file.parent / input_rel) if not input_rel.startswith("/") else Path(input_rel)
                            if not input_abs.is_file():
                                input_abs = directory / input_rel
                            try:
                                transformed = stringify_c_lines(input_abs.read_text(encoding="utf-8", errors="ignore"))
                            except OSError:
                                continue
                            try:
                                out_abs = directory / rel_output
                                out_abs.parent.mkdir(parents=True, exist_ok=True)
                                out_abs.write_text(
                                    "// generated by clap adoption from " + input_rel + " — the makefile's\n"
                                    "// own sed stringification, performed once at adoption time.\n"
                                    + transformed, encoding="utf-8")
                                if "/" in rel_output and "." not in include_dirs:
                                    include_dirs.insert(0, ".")
                                    includes = "includes = [" + ", ".join(f'"{d}"' for d in include_dirs) + "]\n"
                            except OSError:
                                pass
                            continue
                        template_dir = directory / ".clap-templates"
                        try:
                            template_rel = (Path(".clap-templates") / (rel_output + ".in")).as_posix()
                            template_abs = directory / template_rel
                            template_abs.parent.mkdir(parents=True, exist_ok=True)
                            if info["kind"] == "version":
                                # the version value itself resolves in upstream's
                                # own order of preference: the distribution version
                                # literal when configure.ac carries one, git
                                # describe otherwise — jq spells its AC_INIT as a
                                # m4 indirection over scripts/version, whose only
                                # truthful input is exactly this describe.
                                version_value = ""
                                ac_vars_now = ac_result.get("vars", {}) if ac_result else {}
                                candidate = ac_vars_now.get("VERSION", "")
                                if candidate and candidate[0].isdigit():
                                    version_value = candidate
                                else:
                                    try:
                                        import subprocess as _sp
                                        described = _sp.run(
                                            ["git", "describe", "--tags", "--always"],
                                            cwd=str(directory), capture_output=True, text=True, timeout=10,
                                        )
                                        if described.returncode == 0:
                                            raw_version = described.stdout.strip()
                                            digit_at = next((i for i, ch in enumerate(raw_version) if ch.isdigit()), -1)
                                            if digit_at >= 0:
                                                version_value = raw_version[digit_at:]
                                    except (OSError, ValueError):
                                        pass
                                if not version_value:
                                    continue
                                body = "// synthesized by clap adoption: the makefile generates this header\n"
                                body += "// from the distribution version; the git-describe path is the\n"
                                body += "// upstream primary, this sed fallback is what release tarballs ship.\n"
                                body += "#define " + info["define"] + " \"" + version_value + "\"\n"
                            elif info["kind"] == "version-acinit":
                                # the makefile's own documented fallback:
                                # awk-extracting the AC_INIT version out of
                                # the component's configure.ac. in an adoption
                                # tree the submodule carries no git metadata,
                                # so the fallback is not second-best truth —
                                # it is the only truth upstream ships.
                                version_value = ""
                                search_dir = (directory / rel_output).parent
                                for _up in range(4):
                                    candidate_ac = search_dir / "configure.ac"
                                    if candidate_ac.is_file():
                                        try:
                                            ac_text = candidate_ac.read_text(encoding="utf-8", errors="ignore")
                                        except OSError:
                                            ac_text = ""
                                        acinit = re.search(r"AC_INIT\(\s*\[?[A-Za-z0-9_.+-]+\]?\s*,\s*\[?([0-9][A-Za-z0-9.+-]*)", ac_text)
                                        if acinit:
                                            version_value = acinit.group(1)
                                            break
                                    if search_dir == directory or search_dir.parent == search_dir:
                                        break
                                    search_dir = search_dir.parent
                                if not version_value:
                                    continue
                                body = "// synthesized by clap adoption: the makefile's own fallback for this\n"
                                body += "// header is the AC_INIT version awk-extracted from configure.ac —\n"
                                body += "// in an adoption tree the git-describe primary cannot answer.\n"
                                body += "#define " + info["define"] + " \"" + version_value + "\"\n"
                            elif info["kind"] == "buildflags":
                                body = "// synthesized by clap adoption: the makefile printf-records the\n"
                                body += "// build flags into this header — version-reporting evidence whose\n"
                                body += "// honest adoption content is the same defines with empty flags.\n"
                                for flag_define in info["defines"]:
                                    body += "#define " + flag_define + ' ""\n'
                            elif info["kind"] == "fallback":
                                body = "// synthesized by clap adoption: the makefile pipes a probe result\n"
                                body += "// through sed into this file, and the probe's absent-branch is a\n"
                                body += "// static echo — the fallback text is the entire honest content.\n"
                                body += "#define " + info["define"] + " \"" + info["value"] + "\"\n"
                            else:
                                body = "// synthesized by clap adoption: the makefile writes this header only\n"
                                body += "// when git describe succeeds and touches an empty file otherwise —\n"
                                body += "// every consumer is ifdef-guarded, so empty is the correct content.\n"
                            template_abs.write_text(body, encoding="utf-8")
                            configure_entries.append((template_rel, rel_output))
                            # a unit including "src/version.h" resolves it against
                            # the project root, and the output does not exist at
                            # adoption time for _derive_include_dirs to see —
                            # the configure entry IS the evidence the root belongs
                            # on the include line.
                            if "/" in rel_output and "." not in include_dirs:
                                include_dirs.insert(0, ".")
                                includes = "includes = [" + ", ".join(f'"{d}"' for d in include_dirs) + "]\n"
                            elif "/" not in rel_output and str(am_rel) != ".":
                                sub = str(am_rel)
                                if sub not in include_dirs:
                                    include_dirs.append(sub)
                                    includes = "includes = [" + ", ".join(f'"{d}"' for d in include_dirs) + "]\n"
                        except OSError:
                            continue
            except ImportError:
                pass
        # config.h lives at the project root while the units including it
        # sit in src/ — quoted or angle, neither resolves without the root
        # on the include line, and _derive_include_dirs cannot see a file
        # that only exists after substitution.
        if configure_entries and any("/" in rel for rel in sources[:64]):
            root_outputs = any("/" not in entry[1] for entry in configure_entries)
            if root_outputs and "." not in include_dirs:
                include_dirs.insert(0, ".")
                includes = "includes = [" + ", ".join(f'"{d}"' for d in include_dirs) + "]\n"
        if configure_entries or autoconf_checks or ac_packages:
            chunks = []
            ac_subst_vars = dict(ac_result.get("vars", {})) if ac_result else {}
            if ac_result:
                for literal_name, literal_value in ac_result.get("literal_defines", {}).items():
                    ac_subst_vars.setdefault(literal_name, literal_value)
            ac_var_ref = re.compile(r"@([A-Za-z0-9_]+)@")
            for rel_template, rel_output in configure_entries:
                chunk = f'[[configure]]\ninput = "{rel_template}"\noutput = "{rel_output}"'
                try:
                    template_body = (directory / rel_template).read_text(encoding="utf-8", errors="ignore")
                    entry_vars = sorted(set(ac_var_ref.findall(template_body)) & set(ac_subst_vars))
                    # #undef lines name substitution values too — a literal
                    # define like htop's COPYRIGHT carries no @VAR@ spelling,
                    # yet substitution can only answer the line when the value
                    # travels in configure.vars.
                    undef_refs = re.findall(r"(?m)^#undef\s+([A-Za-z_][A-Za-z0-9_]*)", template_body)
                    for undef_var in undef_refs:
                        if undef_var in ac_subst_vars and undef_var not in entry_vars:
                            entry_vars.append(undef_var)
                    entry_vars.sort()
                except OSError:
                    entry_vars = []
                if entry_vars:
                    var_lines = "\n".join(f"{name} = " + _toml_basic_string(ac_subst_vars[name]) for name in entry_vars)
                    chunk += f"\n[configure.vars]\n{var_lines}"
                chunks.append(chunk + "\n")
            configure_probe_vars = {probe["var"] for probe in autoconf_checks}
            for kind, subject, var in derived_checks[:128]:
                if var in configure_probe_vars:
                    continue
                chunks.append(f'[[check]]\n{kind} = "{subject}"\nvar = "{var}"\n')
            # the cap is noise control, not architecture: probe compiles are
            # cheap and cached, and per-file gates convict honestly whatever
            # the cost — tmux's AC_REPLACE_FUNCS family alone is twenty-one
            # probes deep before the header and function families start, and
            # a probe dropped past a low cutoff strands its gate dangling.
            # the define=true decision is autoconf truth, not template
            # counting: AC_CONFIG_HEADERS sends probe results into config.h
            # substitution, its absence sends them onto the compile line via
            # @DEFS@. jq carries generated version templates yet has no
            # config_headers at all — the templates existing says nothing
            # about where IEEE_8087 belongs.
            # a shipped autoconf-dialect template is the same evidence the
            # declaration carries: config.h.in only exists to be substituted.
            # dialect is content, not filename — jq's config-cmake.h.in ends
            # in .h.in yet speaks #cmakedefine, it is cmake's template wearing
            # an autoconf-ish name, and no jq unit includes config.h at all:
            # for jq the compile line is the only delivery that lands.
            ships_autoconf_template = False
            for template in (found_templates or [])[:6]:
                if not template.name.endswith(".in") or template.name.endswith(".cmakein"):
                    continue
                try:
                    if "#undef" in template.read_text(encoding="utf-8", errors="ignore"):
                        ships_autoconf_template = True
                        break
                except OSError:
                    continue
            ac_defines_to_compile_line = bool(ac_result) and not ac_result.get("config_headers") and not ships_autoconf_template and not ships_autoconf_template
            for probe in autoconf_checks[:256]:
                lines = ["[[check]]", f'{probe["kind"]} = "{probe["subject"]}"', f'var = "{probe["var"]}"']
                if ac_defines_to_compile_line or not configure_entries:
                    lines.append("define = true")
                for key in ("headers", "link"):
                    if probe.get(key):
                        names = ", ".join(_toml_basic_string(name) for name in probe[key])
                        lines.append(f"{key} = [{names}]")
                if probe.get("search"):
                    lines.append("search = true")
                chunks.append("\n".join(lines) + "\n")
            for pkg in ac_packages[:8]:
                # every module configure.ac names earns a probe — even the
                # ones the host cannot resolve right now, because the probe
                # answers at build time and a false answer is exactly the
                # truth a gated compat unit needs. this is different from the
                # packages line, where an unresolvable module would hard-fail
                # the build.
                pkg_var = "HAVE_" + re.sub(r"[^A-Z0-9]", "_", pkg.upper())
                chunks.append(f'[[check]]\npackage = "{pkg}"\nvar = "{pkg_var}"\n')
            configure_block = "\n" + "\n".join(chunks)
        # platform-named units are the tree telling you the selection out
        # loud: osdep-linux.c, subprocess-win32.cc, posix-shim.c. adoption
        # writes them as platform sources instead of base units — compiling
        # osdep-darwin.c on linux is never the right default, which is why
        # the posix/unix alias lands in both unix platform tables and units
        # for platforms clap does not target drop out with a review note
        # rather than silently poisoning every build.
        platform_token_map = {
            "linux": ["linux"],
            "macos": ["macos"],
            "windows": ["windows"],
            "posix": ["linux", "macos"],
            "unix": ["linux", "macos"],
        }
        token_aliases = {
            "darwin": "macos", "macosx": "macos", "osx": "macos",
            "win32": "windows", "cygwin": "windows", "mingw": "windows",
        }
        unsupported_tokens = {"freebsd", "netbsd", "openbsd", "dragonfly", "aix", "hpux", "sunos", "solaris", "haiku"}
        base_sources = []
        platform_units = {}
        dropped_platform_units = []
        for rel in sources:
            stem = Path(rel).stem.lower()
            segments = [seg for seg in re.split(r"[-_]", stem) if seg]
            token = segments[-1] if segments else ""
            token = token_aliases.get(token, token)
            # a unit the makefile votes into the unconditional core selection
            # is upstream truth that beats the stem vocabulary: tmux's
            # cmd-list-windows.c is about tmux panes, not the operating
            # system — the stem heuristic is only ever a fallback guess.
            if makefile_voted and rel in makefile_voted:
                base_sources.append(rel)
                continue
            if token in platform_token_map and len(segments) >= 2:
                for platform_name in platform_token_map[token]:
                    platform_units.setdefault(platform_name, []).append(rel)
            elif token in unsupported_tokens and len(segments) >= 2:
                dropped_platform_units.append(rel)
            else:
                base_sources.append(rel)
        # automake conditional regions are the truth of feature-gated
        # sources: tmux spells it `if ENABLE_SIXEL / dist_tmux_SOURCES +=
        # image.c image-sixel.c / endif` — BOTH units are gated, and a stem
        # heuristic only ever catches the one named after the feature. parse
        # the if/endif regions of every *.am file here so the per-file gates
        # below carry what upstream wrote.
        am_conditional_sources = {}
        for am in sorted(directory.glob("*.am")) + sorted(directory.glob("src/*.am")):
            try:
                am_raw = am.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            am_raw = re.sub(r"#[^\n]*", "", am_raw)
            am_raw = re.sub(r"\\\n", " ", am_raw)
            cond_stack = []
            for line in am_raw.splitlines():
                stripped_line = line.strip()
                negated_if = re.match(r"^if\s+(!?)([A-Z][A-Z0-9_]*)$", stripped_line)
                if negated_if:
                    # polarity is the gate's direction: if HTOP_PCP tokens are
                    # pcp's, but if !HTOP_PCP tokens are the default build and
                    # carry no gate at all — htop.c lives exactly there. else
                    # flips the sign, so the pcp-htop.c side of the negated
                    # region IS the feature-gated one.
                    polarity = -1 if negated_if.group(1) == "!" else 1
                    cond_stack.append([negated_if.group(2), polarity])
                    continue
                if stripped_line == "endif":
                    if cond_stack:
                        cond_stack.pop()
                    continue
                if stripped_line == "else":
                    if cond_stack:
                        cond_stack[-1][1] = -cond_stack[-1][1]
                    continue
                if stripped_line.startswith("if "):
                    continue
                src_match = re.match(r"^[A-Za-z0-9_]*_SOURCES\s*[:+]?=\s*(.+)$", stripped_line)
                if src_match and cond_stack and "EXTRA" not in stripped_line.split("=")[0]:
                    if cond_stack[-1][1] > 0:
                        for token in src_match.group(1).split():
                            if token.endswith((".c", ".cc", ".cpp", ".cxx", ".c++")) and "@" not in token:
                                am_conditional_sources[token] = cond_stack[-1][0]
                    continue
                # the indirect form: htop assigns myhtopplatsources =
                # $(linux_platform_sources) inside if HTOP_LINUX — the variable
                # itself is defined unconditionally higher up. whatever the
                # variable is named, tokens resolving to .c paths inside a
                # conditional region are conditional sources.
                indirect = re.match(r"^[A-Za-z0-9_]+\s*[:+]?=\s*(.+)$", stripped_line)
                if indirect and cond_stack and cond_stack[-1][1] > 0:
                    # += is append in makefile semantics: htop defines
                    # linux_platform_sources unconditionally and EXTENDS it
                    # inside if HAVE_DELAYACCT — overwriting the base with
                    # the extension resolves the variable to one unit and
                    # every real platform unit stays invisible.
                    am_assignments_here = {}
                    for assign in re.finditer(r"(?m)^([A-Za-z0-9_]+)\s*([:+]?)=\s*(.+)$", am_raw):
                        if assign.group(2) == "+" and assign.group(1) in am_assignments_here:
                            am_assignments_here[assign.group(1)] += " " + assign.group(3).strip()
                        else:
                            am_assignments_here[assign.group(1)] = assign.group(3).strip()
                    def _cond_resolve(value, depth=0):
                        if depth > 6:
                            return value
                        expanded = re.sub(r"\$\(([A-Za-z0-9_]+)\)|\$\{([A-Za-z0-9_]+)\}",
                                          lambda m: am_assignments_here.get(m.group(1) or m.group(2), m.group(0)), value)
                        return _cond_resolve(expanded, depth + 1) if expanded != value else value
                    for token in _cond_resolve(indirect.group(1)).split():
                        if token.endswith((".c", ".cc", ".cpp", ".cxx", ".c++")) and "@" not in token:
                            am_conditional_sources.setdefault(token, cond_stack[-1][0])
        # probe-conditional compat units: when configure.ac says REPLACE and
        # the tree ships <func>.c (usually under compat/), the unit compiles
        # exactly when the probe fails — the wiring autoconf expresses through
        # makefile substitution lands as per-file unless entries, reviewable
        # in the written manifest like everything else adoption writes.
        replace_vars = {
            probe["subject"]: probe["var"]
            for probe in autoconf_checks if probe.get("replace")
        }
        # the AC_DEFINE/AC_LIBOBJ couple: tmux's b64_ntop ladder ends with
        # AC_DEFINE(HAVE_B64_NTOP) in the yes-arm and AC_LIBOBJ(base64) in
        # the no-arm — the compat unit gates on the ladder probe's variable,
        # not on a stem-derived guess no probe declares (HAVE_BASE64).
        # extraction records the coupling exactly and the gate is the
        # couple's truth.
        if ac_result and ac_result.get("libobj_gate_vars"):
            for stem, coupled in ac_result["libobj_gate_vars"].items():
                replace_vars[stem] = coupled
        # the LIBOBJ dedupe interplay: AC_SEARCH_LIBS(fdforkpty, util) plants
        # HAVE_FDFORKPTY first, the conditional AC_LIBOBJ(fdforkpty) dedupes
        # away — but the compile-the-fallback contract is exactly the same.
        # a function probe whose subject names a unit under compat/ is that
        # contract: upstream ships the shim precisely for when the probe
        # fails. the probe itself is the truthful gate either way.
        for probe in autoconf_checks:
            if probe.get("kind") == "function" and not probe.get("replace"):
                subject = probe["subject"]
                if subject not in replace_vars:
                    compat_candidate = f"compat/{subject}.c"
                    if (directory / compat_candidate).is_file():
                        replace_vars[subject] = probe["var"]
        conditional_block = ""
        # pkg-config module integration units are the inverse shape of
        # REPLACE shims: compat/systemd.c compiles exactly when libsystemd
        # IS present — it is the integration, not the fallback. the stem
        # match (module name minus the lib prefix) is how autotools trees
        # name these units, and the probe the manifest already carries
        # answers the gate at build time.
        pkg_gate_vars = {}
        for pkg in ac_packages[:8]:
            stem = pkg.lower()
            if stem.startswith("lib"):
                stem = stem[3:]
            pkg_gate_vars[stem] = "HAVE_" + re.sub(r"[^A-Z0-9]", "_", pkg.upper())
        feature_gates = {}
        for feature in ac_features[:12]:
            feature_gates[feature] = feature
        if replace_vars or pkg_gate_vars or feature_gates:
            cond_chunks = []
            # automake condition names normalize onto the vocabulary the
            # manifest already carries: ENABLE_<feature>/WITH_<feature> name
            # AC_ARG_ENABLE features, HAVE_<x> names a probe outcome exactly.
            # a HAVE_-spelled automake conditional can still be a feature in
            # disguise: htop writes AM_CONDITIONAL([HAVE_BACKTRACE_SCREEN],
            # [test "$enable_backtrace" != no]) — the conditional's own test
            # rides an AC_ARG_ENABLE variable, so the honest gate is the
            # feature, not a probe no configure check ever declares.
            am_enable_tests = {}
            for configure_name in ("configure.ac", "configure.in"):
                configure_path = directory / configure_name
                if configure_path.is_file():
                    try:
                        configure_src = configure_path.read_text(encoding="utf-8", errors="ignore")
                    except OSError:
                        continue
                    for amc in re.finditer(r"AM_CONDITIONAL\(\[?([A-Z][A-Z0-9_]*)\]?\s*,\s*\[?([^\]\n]+)", configure_src):
                        enable_ref = re.search(r"enable_([A-Za-z0-9_]+)", amc.group(2))
                        if enable_ref:
                            am_enable_tests[amc.group(1)] = enable_ref.group(1).lower().replace("_", "-")
                    break
            def _cond_gate(cond):
                if cond in am_enable_tests and am_enable_tests[cond] in feature_gates:
                    return ("feature", am_enable_tests[cond])
                for prefix in ("ENABLE_", "WITH_", "BUILD_", "USE_"):
                    if cond.startswith(prefix):
                        candidate = cond[len(prefix):].lower()
                        if candidate in feature_gates:
                            return ("feature", candidate)
                # project-prefixed feature conditionals: htop gates the pcp
                # build variant behind HTOP_PCP while AC_ARG_ENABLE names the
                # feature plainly — the suffix is the spelling agreement.
                for feature in feature_gates:
                    if cond == feature.upper() or cond.endswith("_" + feature.upper()):
                        return ("feature", feature)
                if cond.startswith("HAVE_"):
                    return ("if", cond)
                return (None, None)

            # the automake conditional and the pkg-config probe often spell
            # the same outcome differently: tmux gates on HAVE_SYSTEMD while
            # the package probe emits HAVE_LIBSYSTEMD. the manifest can only
            # gate on a var some [[check]] declares, so the gate resolves to
            # the declared spelling — a dangling gate name is a manifest
            # validation error, rightly.
            declared_probe_vars = {probe["var"] for probe in autoconf_checks if probe.get("var")}
            for pkg in ac_packages[:8]:
                declared_probe_vars.add("HAVE_" + re.sub(r"[^A-Z0-9]", "_", pkg.upper()))
            def _resolve_probe_spelling(cond):
                if cond in declared_probe_vars:
                    return cond
                if cond.startswith("HAVE_"):
                    rest = cond[len("HAVE_"):]
                    for variant in ("HAVE_LIB" + rest,):
                        if variant in declared_probe_vars:
                            return variant
                return cond
            # platform conditionals are not probe gates: HTOP_LINUX is true
            # because the target IS linux, not because anything probes. the
            # honest translation is clap's own platform mechanism — linux
            # units join the linux platform sources, units of platforms clap
            # does not target drop out exactly like upstream's default build
            # never compiles them here.
            am_platform_tokens = {}
            platform_cond_names = {"LINUX": "linux", "DARWIN": "macos", "MACOS": "macos", "OSX": "macos", "WINDOWS": "windows", "WIN32": "windows", "MSVC": "windows"}
            other_platform_marks = ("FREEBSD", "NETBSD", "OPENBSD", "DRAGONFLYBSD", "SOLARIS", "SUNOS", "AIX", "HPUX", "HAIKU", "QNX", "UNSUPPORTED")
            def _platform_cond_target(cond):
                for mark, platform_name in platform_cond_names.items():
                    if cond == mark or cond.endswith("_" + mark):
                        return platform_name
                for mark in other_platform_marks:
                    if cond == mark or cond.endswith("_" + mark):
                        return "unsupported"
                return None
            am_conditional_probe = {}
            for am_token, am_cond in am_conditional_sources.items():
                target = _platform_cond_target(am_cond)
                if target:
                    am_platform_tokens[am_token] = target
                else:
                    am_conditional_probe[am_token] = am_cond
            am_gated = {}
            am_gated_exact = {}
            for am_token, am_cond in am_conditional_probe.items():
                am_stem = Path(am_token).stem
                kind, value = _cond_gate(am_cond)
                if kind:
                    am_gated[am_stem] = (kind, value)
                    am_gated_exact[am_token] = (kind, value)
            for rel in base_sources:
                stem = Path(rel).stem.lower()
                # the automake conditional region is upstream truth and beats
                # every stem heuristic — tmux gates image.c AND image-sixel.c
                # behind ENABLE_SIXEL while only the latter's stem hints at it.
                # exact paths beat stems: pcp/Platform.c is pcp-gated while
                # linux/Platform.c is platform-routed, and both share the stem
                # Platform — reading the stem alone gates every platform
                # variant behind one feature.
                exact_stem = Path(rel).stem
                exact_known_for_stem = any(Path(token).stem == exact_stem for token in am_gated_exact)
                if rel in am_gated_exact:
                    kind, value = am_gated_exact[rel]
                elif exact_stem in am_gated and not exact_known_for_stem:
                    # stem fallback applies only when no exact path claims the
                    # stem — tmux's image.c is the shape the fallback exists
                    # for, a bare stem with no path-qualified spelling.
                    kind, value = am_gated[exact_stem]
                else:
                    kind = None
                if kind:
                    if kind == "if":
                        value = _resolve_probe_spelling(value)
                    cond_chunks.append(f'[per-file."{rel}"]\n{kind} = "{value}"\n')
                elif stem in replace_vars:
                    cond_chunks.append(f'[per-file."{rel}"]\nunless = "{replace_vars[stem]}"\n')
                elif stem in pkg_gate_vars:
                    cond_chunks.append(f'[per-file."{rel}"]\nif = "{pkg_gate_vars[stem]}"\n')
                else:
                    # feature-gated units name themselves after the feature —
                    # sixel.c outright, image-sixel.c by suffix. stem matching
                    # is exactly how autotools trees spell the integration.
                    for feature in feature_gates:
                        if stem == feature or stem.endswith("-" + feature) or stem.endswith("_" + feature):
                            # default=check features are probe-decided, not
                            # user-decided: htop enables affinity whenever
                            # sched_setaffinity links, and the extracted probe
                            # spells exactly that truth. preferring the probe
                            # gate over the feature gate keeps the default
                            # build faithful — opt-in features without a probe
                            # still gate on the feature.
                            probe_spelling = "HAVE_" + re.sub(r"[^A-Z0-9]", "_", feature.upper())
                            if probe_spelling in declared_probe_vars:
                                cond_chunks.append(f'[per-file."{rel}"]\nif = "{probe_spelling}"\n')
                            else:
                                cond_chunks.append(f'[per-file."{rel}"]\nfeature = "{feature}"\n')
                            break
            if cond_chunks:
                conditional_block = "\n\n" + "\n\n".join(cond_chunks)
            # the platform-conditional move lands after every gate decision:
            # a linux unit is linux's regardless of probes, and an unsupported
            # platform's unit is simply not part of any build clap performs.
            if am_platform_tokens:
                moved = []
                for rel in list(base_sources):
                    token_hit = am_platform_tokens.get(rel)
                    if token_hit is None:
                        # tokens are makefile-relative; a unit nested under the
                        # am file's directory matches by suffix when the exact
                        # path misses.
                        for token, target in am_platform_tokens.items():
                            if rel.endswith(token) or rel.endswith("/" + token):
                                token_hit = target
                                break
                    if token_hit is None:
                        continue
                    moved.append(rel)
                    if token_hit != "unsupported":
                        platform_units.setdefault(token_hit, [])
                        if rel not in platform_units[token_hit]:
                            platform_units[token_hit].append(rel)
                if moved:
                    base_sources = [rel for rel in base_sources if rel not in moved]
                # upstream's include truth is -I$(top_srcdir)/$(platform): the
                # platform directory IS the include path, and the flat basename
                # resolution grabbing whichever Platform.h sorts first (darwin
                # beating linux on a linux build) is exactly the corruption the
                # platform mechanism exists to prevent. platform-named dirs
                # leave the base includes; each lands on its own platform's.
                platform_dirs = set()
                for token, target in am_platform_tokens.items():
                    if "/" in token:
                        platform_dirs.add(token.split("/")[0])
                if platform_dirs:
                    include_dirs[:] = [d for d in include_dirs if d not in platform_dirs]
                    includes = ""
                    if include_dirs:
                        includes = "includes = [" + ", ".join(f'"{d}"' for d in include_dirs) + "]\n"
                    for token, target in am_platform_tokens.items():
                        if target == "unsupported" or "/" not in token:
                            continue
                        platform_units.setdefault(target + "_includes", [])
                        inc_dir = token.split("/")[0]
                        if inc_dir not in platform_units[target + "_includes"]:
                            platform_units[target + "_includes"].append(inc_dir)
        # the [features] table itself: every AC_ARG_ENABLE extracted, opt-in
        # by construction because default-on versus default-off is buried in
        # shell action scripts and admits no static truth — a feature that
        # was really default-on is a one-line review edit, never a wrong
        # silent default.
        features_block = ""
        if ac_features:
            # the != xno idiom is static proof a feature defaults ON — nano's
            # entire feature surface is this shape, and the opt-in default
            # would silently drop the very units upstream ships. the proof
            # travels as ["default"]: opt-in stays empty exactly as before.
            ac_literal_defines = ac_result.get("literal_defines", {}) if ac_result else {}
            lines = ["[features]"]
            for feature in ac_features[:12]:
                enable_spelling = "ENABLE_" + feature.upper().replace("-", "_")
                if ac_literal_defines.get(enable_spelling) == "1":
                    lines.append(f'{feature} = ["default"]')
                else:
                    lines.append(f"{feature} = []")
            features_block = "\n" + "\n".join(lines) + "\n"
        # unconditional AC_LIBOBJ units compile ALWAYS — upstream's
        # dist_EXTRA compat glob ships them exactly because configure
        # substitutes them into the build unconditionally. immunity from the
        # makefile vote pruning is the same contract, with no probe gate.
        unconditional_libobj_stems = {
            stem.lower()
            for stem in (ac_result.get("unconditional_libobjs", []) if ac_result else [])
        }
        replace_stems = set(replace_vars) | set(pkg_gate_vars) | unconditional_libobj_stems | {
            # feature-gated and pkg-gated units share the immunity: upstream's
            # makefile object list votes for the default build, and an opt-in
            # or integration unit absent from it is correct — not dead weight.
            stem
            for rel in base_sources
            for stem in [Path(rel).stem.lower()]
            if any(stem == f or stem.endswith("-" + f) or stem.endswith("_" + f) for f in feature_gates)
        }
        if makefile_voted:
            # two immunities, both principled: probe-selected compat units
            # (upstream never lists them in _SOURCES precisely because
            # configure picks them), and entry points — the artifact contract
            # is not the makefile selection's business.
            main_stems = {Path(rel).stem for rel in main_carriers}
            # entry-point immunity is not blanket: upstream's default `make`
            # never builds the examples and test programs a tree ships, and
            # their mains carry exactly the same `int main` the real one
            # does — jq's decNumber/example1.c link-collides with src/main.c.
            # when the vote carries at least one main of its own, a main the
            # vote does NOT carry is upstream's own evidence the unit is not
            # the default build, and the immunity would only protect breakage.
            # makefile_voted is a set of relative paths, main_stems a set of
            # stems — the intersection has to speak one language or it is
            # always empty and the refinement never engages.
            voted_stems = {Path(rel).stem for rel in makefile_voted}
            # the platform-conditional entry point is invisible to the
            # main-carrier scan — jq spells its linux main inside the #else
            # of a WIN32 shim, so detection never marks it. the stem "main"
            # is the universal spelling though, and a vote carrying it is the
            # same evidence: this tree's entry point is spoken for, and the
            # example programs the vote omits are not it.
            voted_mains = main_stems & voted_stems
            if voted_mains:
                main_stems = voted_mains
            elif "main" in voted_stems:
                main_stems = {"main"}
            pruned = [
                rel for rel in base_sources
                if rel not in makefile_voted
                and Path(rel).stem.lower() not in replace_stems
                and Path(rel).stem not in main_stems
            ]
            if pruned:
                # prune by subtraction, not by vote-membership: immunity means
                # the unit stays even though no makefile object voted for it.
                base_sources = [rel for rel in base_sources if rel not in pruned]
                print(
                    f"makefile selection: {len(pruned)} unit(s) no object list votes for dropped "
                    f"({', '.join(pruned[:4])}{'…' if len(pruned) > 4 else ''}) — review clap.toml"
                )
        # the amalgam-inclusion exclusion, universal C truth: when a retained
        # unit textually #includes another source unit, the inclusion carries
        # every symbol already — compiling the included unit independently
        # duplicates them all at link. lacc is the canonical shape: the
        # makefile compiles ONLY src/lacc.c with -DAMALGAMATION, and lacc.c
        # includes the thirty backend/parser units inside the conditional.
        # the harness filter cannot see it (the main discrimination misreads
        # the amalgam CLI as a test runner), and does not need to: the
        # evidence here is the including unit itself being retained.
        inclusion_dropped = []
        include_unit_re = re.compile(r'^\s*#\s*include\s*"([^"]+\.(?:c|cc|cpp|cxx|m|mm))"', re.MULTILINE)
        cond_re = re.compile(r'^\s*#\s*(?:if|ifdef|ifndef)\b')
        cond_end_re = re.compile(r'^\s*#\s*endif\b')
        for including_rel in list(base_sources):
            try:
                including_text = (directory / including_rel).read_text(encoding="utf-8", errors="ignore")[:65536]
            except OSError:
                continue
            includer_dir = Path(including_rel).parent
            # only unconditional includes convict: a conditional inclusion is
            # either a build-flag amalgamation that never fires in this build
            # (lacc's -DAMALGAMATION units must compile independently here) or
            # a partial-inclusion idiom — lz4hc.c defines LZ4_COMMONDEFS_ONLY
            # and includes lz4.c inside #ifndef LZ4_SRC_INCLUDED, carrying only
            # static helpers and zero duplicate external symbols, exactly the
            # shape where lz4.c must still compile as its own translation unit.
            depth = 0
            inc_lines = []
            for inc_line in including_text.splitlines():
                if cond_re.match(inc_line):
                    depth += 1
                elif cond_end_re.match(inc_line):
                    depth = max(0, depth - 1)
                elif depth == 0:
                    inc_lines.append(inc_line)
            for inc_match in include_unit_re.finditer("\n".join(inc_lines)):
                resolved = (includer_dir / inc_match.group(1)).as_posix()
                for candidate in list(base_sources):
                    if candidate == including_rel or candidate in inclusion_dropped:
                        continue
                    cand_norm = Path(candidate).as_posix()
                    if cand_norm == resolved or cand_norm.endswith("/" + inc_match.group(1)) or cand_norm == inc_match.group(1):
                        inclusion_dropped.append(candidate)
        if inclusion_dropped:
            base_sources = [rel for rel in base_sources if rel not in inclusion_dropped]
            print(
                f"amalgam inclusion: {len(inclusion_dropped)} unit(s) textually included by a retained unit dropped "
                f"({', '.join(inclusion_dropped[:4])}{'…' if len(inclusion_dropped) > 4 else ''}) — review clap.toml"
            )
        platform_block = ""
        if platform_units:
            chunks = []
            for platform_name in ("windows", "linux", "macos"):
                units = platform_units.get(platform_name)
                if not units:
                    continue
                quoted_units = ", ".join(f'"{unit}"' for unit in units)
                block_text = f'[project.platform.{platform_name}]\nsources = [{quoted_units}]\n'
                plat_includes = platform_units.get(platform_name + "_includes")
                if plat_includes:
                    quoted_inc = ", ".join(f'"{d}"' for d in plat_includes)
                    block_text += f'includes = [{quoted_inc}]\n'
                chunks.append(block_text)
            platform_block = "\n\n" + "\n\n".join(chunks)
        # a tree with no unconditional main is a library — defaulting the
        # artifact to exe would produce a link error about a missing entry
        # point on the very first build, which is adoption failing at the
        # exact moment it promised zero setup. zlib is the canonical shape:
        # fifteen units of library code, mains only under test ifdefs.
        composition_exe_units = []
        if multi_composition_carriers:
            # every carrier composes as its own executable over the library —
            # none embeds, so the tree's artifact is the library itself and
            # the carriers leave the base sources entirely. the discrimination
            # is compilability: a carrier whose unconditional includes resolve
            # nowhere — not in the tree, not on the host — is an alternate
            # build flavour for a platform binding the host lacks (htop's
            # pcp-htop.c needing pcp/pmapi.h, mongoose's pcap tutorials), not
            # a tool this tree can ship here. lua's lua.c and luac.c include
            # only in-tree headers, and compose exactly.
            composition_exe_units.extend(
                carrier for carrier in multi_composition_carriers
                if _carrier_includes_resolve(directory / carrier, directory, inputs.headers)
            )
            main_carriers = []
        artifact_line = "" if main_carriers else 'artifact = "static"\n'

        # a static library carrying an unconditional main is always a mistake —
        # the first consumer link duplicates the entry point. sqlite's shell.c
        # is the canonical shape: the CLI harness beside the amalgamation, its
        # main spelled `int SQLITE_CDECL main(` with a calling-convention
        # decorator the strict pattern never matched, so the entry-point scan
        # saw no carriers and inferred the library correctly while the harness
        # stayed in the sources. decorated mains never belong in static
        # library units regardless of how they are spelled.
        if not main_carriers:
            wide_main_pattern = re.compile(r"(?m)^\s*(?:int|auto)\s+(?:[A-Za-z_][A-Za-z0-9_]*\s+)*main\s*\(")
            library_main_units = []
            for source_name in base_sources:
                try:
                    unit_text = (directory / source_name).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                # every spelling is evidence, not just the first: sqlite's
                # shell.c carries a conditional plain main for one build
                # flavour and the real decorated entry point later — the
                # first match answering conditional must not acquit the rest.
                if any(
                    _main_is_unconditional(unit_text, wide_match.start())
                    for wide_match in wide_main_pattern.finditer(unit_text)
                ):
                    library_main_units.append(source_name)
            if library_main_units:
                base_sources = [name for name in base_sources if name not in set(library_main_units)]
                if base_sources:
                    # dropping the harness loses the tool — the correct shape
                    # for library-plus-cli trees is both products: the static
                    # library stays clean of entry points, and every harness
                    # unit composes as its own executable target linking it.
                    composition_exe_units.extend(library_main_units)
                else:
                    print(
                        "excluded main-bearing units that cannot link inside a static library: "
                        + ", ".join(library_main_units[:6])
                    )
        # base_sources is the authority after every refinement — platform
        # separation, makefile pruning — so the manifest always follows it,
        # not the pre-split glob the quoted string was first built from.
        quoted = ", ".join(f'"{source}"' for source in base_sources)
        sources = base_sources
        if platform_units:
            quoted = ", ".join(f'"{source}"' for source in base_sources)
            sources = base_sources
        # AC_INIT seeds the package substitution family — autoconf defines
        # VERSION/PACKAGE_VERSION/PACKAGE_NAME/PACKAGE from it, and the .am
        # CPPFLAGS substitution (@VERSION@ in tmux's -DTMUX_VERSION) consumes
        # exactly those.
        ac_init_vars = {}
        if configure_ac.is_file():
            try:
                init_match = re.search(
                    r"AC_INIT\(\s*\[?([A-Za-z0-9_.+-]+)\]?\s*,\s*\[?([A-Za-z0-9_.+-]+)\]?",
                    ac_text,
                )
                if init_match:
                    ac_init_vars = {
                        "PACKAGE_NAME": init_match.group(1),
                        "PACKAGE": init_match.group(1),
                        "VERSION": init_match.group(2),
                        "PACKAGE_VERSION": init_match.group(2),
                        "PACKAGE_STRING": init_match.group(1) + " " + init_match.group(2),
                    }
            except (OSError, NameError):
                pass
        # AM_CPPFLAGS -D flags are the compile definitions automake carries
        # outside configure substitution: tmux's -DTMUX_VERSION='"@VERSION@"'
        # is the canonical shape. tokens carrying an unresolvable @SUBST@ are
        # configure-time knowledge and honestly drop.
        am_define_tokens = []
        # plain-makefile flag truth is the same fixed vocabulary automake
        # speaks — entr's Makefile.linux carries CPPFLAGS += -D_GNU_SOURCE
        # -D_LINUX_PORT and the base Makefile.bsd writes -DRELEASE in the
        # compile recipe itself. the chain matters because platform files
        # include the base: Makefile.linux says `include Makefile.bsd` and
        # the flags union exactly like make unions them. makefile-local
        # variables resolve one substitution deep — RELEASE = 5.9 feeding
        # -DRELEASE=\"${RELEASE}\" is static text either way.
        def _plain_makefile_texts():
            seen_mk = set()
            queue = []
            if (directory / "Makefile").is_file():
                queue.append(directory / "Makefile")
            else:
                # the configure-copies-the-platform-file shape: entr's
                # configure is cp Makefile.linux Makefile, so the platform
                # spelling for the host IS the makefile truth.
                import platform as _plat_mk
                host_mk = {"Linux": "linux", "Darwin": "macos"}.get(_plat_mk.system())
                if host_mk and (directory / f"Makefile.{host_mk}").is_file():
                    queue.append(directory / f"Makefile.{host_mk}")
            while queue and len(seen_mk) < 6:
                mk = queue.pop(0)
                if mk in seen_mk or not mk.is_file():
                    continue
                seen_mk.add(mk)
                try:
                    mk_text = mk.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for inc in re.finditer(r"(?m)^\s*-?include\s+([A-Za-z0-9_./+-]+)", mk_text):
                    candidate = directory / inc.group(1)
                    if candidate.is_file() and candidate not in seen_mk:
                        queue.append(candidate)
                yield mk_text
        mk_assignments = {}
        mk_flag_lines = []
        for mk_text in _plain_makefile_texts():
            mk_clean = re.sub(r"#[^\n]*", "", mk_text)
            mk_clean = re.sub(r"\\\n", " ", mk_clean)
            for assign in re.finditer(r"(?m)^([A-Za-z_][A-Za-z0-9_]*)[ \t]*[:+]?=[ \t]*(.+)$", mk_clean):
                mk_assignments.setdefault(assign.group(1), assign.group(2).strip())
            for mk_line in mk_clean.splitlines():
                stripped_mk = mk_line.strip()
                is_flag_assign = re.match(r"^(?:[A-Za-z_][A-Za-z0-9_]*_)?(?:CPPFLAGS|CFLAGS|DEFINES)\s*\+?=", stripped_mk)
                is_compile_recipe = "-D" in stripped_mk and re.search(r"\$[{(]CC[)}]|\bcc\b|\$[{(]CPP[)}]", stripped_mk) and "=" not in stripped_mk.split("-D")[0]
                if is_flag_assign or is_compile_recipe:
                    mk_flag_lines.append(stripped_mk)
        def _mk_expand(value, depth=0):
            if depth > 4:
                return value
            expanded = re.sub(r"\$\(([A-Za-z0-9_]+)\)|\$\{([A-Za-z0-9_]+)\}",
                              lambda m: mk_assignments.get(m.group(1) or m.group(2), m.group(0)), value)
            return _mk_expand(expanded, depth + 1) if expanded != value else value
        for flag_src in mk_flag_lines:
            assign_strip = re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*\+?=", flag_src)
            if assign_strip:
                flag_src = flag_src[assign_strip.end():]
            for token in _mk_expand(flag_src).split():
                if not token.startswith("-D"):
                    continue
                define_token = token[2:]
                if "$" in define_token:
                    continue
                define_token = define_token.replace('\\"', '"').strip()
                define_token = define_token.replace("'", "")
                if define_token and re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=.*)?$", define_token, re.S) and define_token not in am_define_tokens:
                    am_define_tokens.append(define_token)
        for am in sorted(directory.glob("*.am")) + sorted(directory.glob("src/*.am")):
            try:
                am_flags_text = am.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            am_flags_text = re.sub(r"#[^\n]*", "", am_flags_text)
            am_flags_text = re.sub(r"\\\n", " ", am_flags_text)
            flag_region_depth = 0
            for flag_line in am_flags_text.splitlines():
                flag_line = flag_line.strip()
                if re.match(r"^if\s+!?[A-Z][A-Z0-9_]*$", flag_line):
                    flag_region_depth += 1
                    continue
                if flag_line == "endif":
                    flag_region_depth = max(0, flag_region_depth - 1)
                    continue
                if flag_region_depth:
                    # conditional-region flags are not static truth — tmux's
                    # -DDEBUG and solaris-only -D_XPG6 live exactly there.
                    continue
                match = re.match(r"^(?:AM_CPPFLAGS|AM_CFLAGS|CPPFLAGS)\s*\+?=\s*(.+)$", flag_line)
                if not match:
                    continue
                for token in match.group(1).split():
                    if not token.startswith("-D"):
                        continue
                    define_token = token[2:]
                    def _am_sub(m):
                        return ac_init_vars.get(m.group(1), m.group(0))
                    define_token = re.sub(r"@([A-Za-z0-9_]+)@", _am_sub, define_token)
                    if "@" in define_token:
                        continue
                    if "$" in define_token:
                        # the autoconf directory family is fixed vocabulary with
                        # fixed defaults — sysconfdir is ${prefix}/etc and prefix
                        # is /usr/local unless the builder says otherwise, which
                        # adoption has no channel for. everything else carrying
                        # shell expansion is configure-runtime knowledge and out.
                        autoconf_dirs = {
                            "prefix": "/usr/local",
                            "sysconfdir": "{prefix}/etc",
                            "datadir": "{prefix}/share",
                            "localstatedir": "{prefix}/var",
                            "localedir": "{prefix}/share/locale",
                            "libdir": "{prefix}/lib",
                            "bindir": "{prefix}/bin",
                            "sbindir": "{prefix}/sbin",
                            "libexecdir": "{prefix}/libexec",
                            "includedir": "{prefix}/include",
                            "infodir": "{prefix}/share/info",
                            "mandir": "{prefix}/share/man",
                            "sharedstatedir": "{prefix}/com",
                        }
                        resolved_dirs = True
                        dir_token = define_token
                        for _hop in range(4):
                            dir_ref = re.search(r"\$\((\w+)\)|\$\{(\w+)\}", dir_token)
                            if not dir_ref:
                                break
                            dir_name = dir_ref.group(1) or dir_ref.group(2)
                            dir_value = autoconf_dirs.get(dir_name)
                            if dir_value is None:
                                resolved_dirs = False
                                break
                            dir_value = dir_value.replace("{prefix}", autoconf_dirs["prefix"])
                            dir_token = dir_token[:dir_ref.start()] + dir_value + dir_token[dir_ref.end():]
                        if resolved_dirs and "$" not in dir_token:
                            # the makefile escapes quotes for the shell; clap's
                            # compile line is direct exec, so the escape becomes
                            # the literal quote the macro value needs.
                            # shell quoting is not decoration removal: the
                            # outer unescaped quotes are shell grouping and
                            # vanish, the escaped ones are the macro's literal
                            # quotes and stay — -DSYSCONFDIR="\"X\"" means
                            # the compiler sees SYSCONFDIR as the string "X".
                            define_token = dir_token.replace('\\"', "\x01").replace('"', "").replace("\x01", '"')
                        else:
                            continue
                    define_token = define_token.strip()
                    # shell quoting is adjacency-concatenation: the literal
                    # spelling -DX='"value"' strips every single quote and the
                    # compiler sees -DX="value" — tmux's TMUX_VERSION exactly.
                    define_token = define_token.replace("'", "")
                    if define_token and re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=.*)?$", define_token, re.S) and define_token not in am_define_tokens:
                        am_define_tokens.append(define_token)
        gnu_defines_list = []
        if ac_wants_gnu_source:
            gnu_defines_list.append("_GNU_SOURCE")
        # HAVE_CONFIG_H is automake's own compile-line contract: DEFS carries
        # it on every unit whenever AC_CONFIG_HEADERS exists, and the units
        # gate their config.h inclusion on exactly it — without the define
        # the header substitution produced is never read.
        if ac_result and ac_result.get("config_headers"):
            gnu_defines_list.append("HAVE_CONFIG_H")
        gnu_defines_list.extend(t for t in am_define_tokens if t not in gnu_defines_list)
        gnu_defines = ""
        if gnu_defines_list:
            escaped = []
            for token in gnu_defines_list:
                token_toml = token.replace("\\", "\\\\").replace('"', '\\"')
                escaped.append(f'"{token_toml}"')
            gnu_defines = "defines = [" + ", ".join(escaped) + "]\n"
        packages_line = ""
        if ac_packages:
            # pkg-config modules admit no static truth about alternatives —
            # tmux probes ncurses variants inside shell fallbacks, and writing
            # every candidate would fail the build on whichever the host
            # lacks. adoption resolves against the host pkg-config: modules
            # that answer write into packages, the rest print as a review
            # note. host-relative truth is exactly right here because
            # adoption is a host-local operation.
            import shutil as _shutil
            import subprocess as _sp
            resolvable = []
            skipped = []
            if _shutil.which("pkg-config"):
                for pkg in ac_packages:
                    probe = _sp.run(["pkg-config", "--exists", pkg], capture_output=True, check=False)
                    (resolvable if probe.returncode == 0 else skipped).append(pkg)
            else:
                skipped = list(ac_packages)
            if resolvable:
                quoted_packages = ", ".join(f'"{pkg}"' for pkg in resolvable[:8])
                packages_line = f"packages = [{quoted_packages}]\n"
            if skipped:
                print(
                    "pkg-config modules configure.ac names but the host cannot resolve — review: "
                    + ", ".join(skipped)
                )
        if composition_exe_units:
            # library-plus-cli composition: the library is a sibling target so
            # the executables can link it — the root project itself is not a
            # linkable name, only [[targets]] are. shared configuration stays
            # at project level where every target inherits it.
            lib_block = (
                f'[[targets]]\nname = "{project_name}"\nartifact = "static"\nsources = [{quoted}]\n'
            )
            exe_blocks = []
            used_stems = {project_name}
            for exe_unit in composition_exe_units:
                stem = Path(exe_unit).stem.replace("-", "_")
                exe_name = stem
                suffix = 2
                while exe_name in used_stems:
                    exe_name = f"{stem}{suffix}"
                    suffix += 1
                used_stems.add(exe_name)
                exe_blocks.append(
                    f'[[targets]]\nname = "{exe_name}"\nsources = ["{exe_unit}"]\nlink = ["{project_name}"]\n'
                )
            targets_block = lib_block + "\n" + "\n".join(exe_blocks)
            toml_path.write_text(
                f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nadopted_with = "{__version__}"\n{includes}{libraries_line}{gnu_defines}{packages_line}warnings = true\n{configure_block}{platform_block}{features_block}{conditional_block}\n{targets_block}',
                encoding="utf-8",
            )
        else:
            toml_path.write_text(
                f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nadopted_with = "{__version__}"\n{artifact_line}sources = [{quoted}]\n{includes}{libraries_line}{gnu_defines}{packages_line}warnings = true\n{configure_block}{platform_block}{features_block}{conditional_block}',
                encoding="utf-8",
            )
        total_units = len(sources) + sum(len(units) for units in platform_units.values())
        print(f"Created {toml_path} adopting {total_units} existing source file(s)")
        if dropped_platform_units:
            print(
                "dropped units naming platforms clap does not target — restore any you need: "
                + ", ".join(dropped_platform_units[:8])
            )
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
        if excluded_mains and not multi_composition_carriers:
            print(
                "multiple sources define main() — kept only the likely entry point, excluded:",
                file=sys.stderr,
            )
            for name in excluded_mains:
                print(f"  {name}", file=sys.stderr)
        if multi_composition_carriers:
            print(
                "this tree has several entry points — each composes as its own executable target "
                "over the shared library: " + ", ".join(multi_composition_carriers),
                file=sys.stderr,
            )
        print(f"Review the list, then{shell_label}: clap build {argument}")
        return 0

    def cmake_target(name):
        # CMP0037, CMP0171 and CTest (enabled by both starters) reserve
        # target names, not project names. Check after any sanitization.
        reserved = {
            "all", "clean", "help", "install", "preinstall", "test",
            "edit_cache", "rebuild_cache", "codegen",
            "ALL_BUILD", "INSTALL", "RUN_TESTS", "ZERO_CHECK",
        }
        return "clap_" + name if name in reserved else name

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
    elif template == "multi":
        files = {
            "src/core/greet.c": '#include "greet.h"\n\nconst char *greet(void) {\n    return "hello from the core library";\n}\n',
            "include/greet.h": "#ifndef GREET_H\n#define GREET_H\n\nconst char *greet(void);\n\n#endif\n",
            "src/server/main.c": '#include <stdio.h>\n#include "greet.h"\n\nint main(void) {\n    printf("server: %s\\n", greet());\n    return 0;\n}\n',
            "src/client/main.c": '#include <stdio.h>\n#include "greet.h"\n\nint main(void) {\n    printf("client: %s\\n", greet());\n    return 0;\n}\n',
            "tests/test_greet.c": '#include <string.h>\n#include "greet.h"\n\nint main(void) {\n    return strstr(greet(), "core library") ? 0 : 1;\n}\n',
            "clap.toml": f'{PROJECT_SCHEMA_HINT}[project]\nname = "{project_name}"\nincludes = ["include"]\n{warning_flags}\n\n[[targets]]\nname = "core"\nartifact = "static"\nsources = ["src/core/*.c"]\n\n[[targets]]\nname = "server"\nsources = ["src/server/*.c"]\nlink = ["core"]\n\n[[targets]]\nname = "client"\nsources = ["src/client/*.c"]\nlink = ["core"]\n',
            "README.md": "# multi-target project\n\nOne library and two executables that link it — the layout real projects grow into.\n\n```bash\nclap build               # compiles every target into bin/\nclap run --only server   # builds the library, then builds and runs one executable\nclap test                # the tests in tests/ link the library code\n```\n\n`core` is a static library; `server` and `client` declare `link = [\"core\"]` so the library builds before anything that links it — in topological order, automatically. See docs/CONFIGURATION.md for the full multi-target reference.\n",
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
    elif template in {"wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban", "wasm-qix", "wasm-centipede"}:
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
        target_name = cmake_target(cmake_name)
        files = {
            "main.c": c_source,
            "CMakeLists.txt": f"cmake_minimum_required(VERSION 3.20)\nproject({cmake_name} C)\n\nadd_executable({target_name} main.c)\nenable_testing()\nadd_test(NAME {cmake_name} COMMAND {target_name})\n",
        }
    elif template == "cmake-library":
        cmake_name = (
            re.sub(r"[^A-Za-z0-9_.+-]", "-", project_name).strip("-.") or "clap-library"
        )
        target_name = re.sub(r"[^A-Za-z0-9_]", "_", cmake_name).strip("_") or "clap_library"
        if target_name[0].isdigit():
            target_name = "lib_" + target_name
        target_name = cmake_target(target_name)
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
    "wasm-qix": "clap test",
    "wasm-centipede": "clap test",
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
        if template in {"wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban", "wasm-qix", "wasm-centipede"}:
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
        if template in {"c", "cpp", "mixed", "wasm-game", "wasm-pong", "wasm-breakout", "wasm-tetris", "wasm-invaders", "wasm-asteroids", "wasm-synth", "wasm-simon", "wasm-maze", "wasm-racer", "wasm-lander", "wasm-dungeon", "wasm-crossing", "wasm-platform", "wasm-shmup", "wasm-plasma", "wasm-missile", "wasm-boulder", "wasm-lightcycle", "wasm-sokoban", "wasm-qix", "wasm-centipede"}:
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
        if not (directory / "clap.toml").exists() and any(
            name.endswith((".c", ".cpp", ".cc", ".cxx", ".c++")) for name in existing
        ):
            shell = " in PowerShell" if powershell else ""
            hint = f"\nThis looks like an existing codebase. Run `clap init --adopt {argument}`{shell} to write only clap.toml around your sources."
        print("Refusing to overwrite: " + ", ".join(existing) + hint, file=sys.stderr)
        return 1
    gitignore_path = directory / ".gitignore"
    if not gitignore_path.exists():
        def literal(value):
            return re.sub(r"([\\*?\[\] ])", r"\\\1", value)

        # Only root outputs are named after the project. A bare "src" or
        # "tests" pattern can otherwise hide the entire generated tree.
        name = literal(project_name)
        outputs = []
        if template == "library":
            archive = name if name.startswith("lib") else "lib" + name
            outputs = [f"{archive}.a", f"{name}.lib"]
            for profile in BUILD_PROFILES:
                if profile.startswith("windows-"):
                    outputs.append(f"{name}-{profile}.lib")
                else:
                    outputs.append(f"{archive}-{profile}.a")
                    if profile in {"debug", "release"}:
                        outputs.append(f"{name}-{profile}.lib")
        elif template not in {"cmake", "cmake-library", "multi", "test"}:
            roots = {Path(path).parts[0].casefold() for path in files}
            if project_name.casefold() not in roots:
                outputs.append(name)
            outputs.append(f"{name}.exe")
            # Profile names precede the final suffix, even for a dotted
            # project name such as app.v2.
            stem, suffix = literal(directory.stem), literal(directory.suffix)
            outputs.extend(f"{stem}-{profile}{suffix}" for profile in ("debug", "release"))
            outputs.append(f"{name}-windows-*")
            outputs.extend(f"{stem}-{platform}-*{suffix}" for platform in ("linux", "macos"))
            outputs.append(f"{name}-wasm32-*")
        patterns = "".join(f"/{output}\n" for output in outputs)
        files[".gitignore"] = (
            "# CLAP build artifacts\n"
            "build/\n"
            ".clap-ninja/\n"
            ".clap-ninja-*/\n"
            "bin/\n"
            "compile_commands.json\n"
            "compile_commands-*.json\n"
            "\n"
            "# vendored dependencies — `clap sync` reproduces them from clap.toml pins\n"
            "vendor/\n"
            "\n"
            "# the binary itself, plus cross-compilation artifacts — profile outputs\n"
            "# are <name>-<profile> next to the project, and debug info follows on windows\n"
            f"{patterns}"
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

    print("Created " + ", ".join(_display_path(paths[name]) for name in files))
    # Give commands that work from the caller's directory. Separate lines
    # work in Windows PowerShell 5.1 as well as shells supporting &&.
    # CMake detection for build/run needs an explicit directory, even here.
    suffix = "" if shown == "." and template not in {"cmake", "cmake-library"} else f" {argument}"
    commands = []
    if template in {"doctest", "greatest", "game", "raylib-game", "imgui-app", "opengl-app"}:
        commands.append(f"clap sync{suffix}")
    if template in {"test", "doctest", "greatest"}:
        commands.append(f"clap test{suffix}")
    elif template in {"library", "cmake-library"}:
        commands.append(f"clap build{suffix}")
    elif template == "multi":
        # The server also builds the shared dependency. Bare run is ambiguous.
        commands.append(f"clap run{suffix} --only server")
    else:
        commands.append(f"clap run{suffix}")
    label = f"next{shell_label}: "
    print(label + ("\n" + " " * len(label)).join(commands))
    stray = sorted({p.name for p in preexisting if p.name not in files})
    if stray:
        print(
            "note: this directory already had sources not covered by the scaffold ("
            + ", ".join(stray[:4]) + ("…" if len(stray) > 4 else "")
            + "). To adopt sources in a directory without a clap.toml, use `clap init --adopt` instead of scaffolding.",
            file=sys.stderr,
        )
    return 0


def _remove_tree(path: Path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _embed_symbol_stem(path: Path) -> str:
    stem = re.sub(r"[^A-Za-z0-9_]", "_", path.stem)
    if stem and stem[0].isdigit():
        stem = "_" + stem
    return stem or "asset"


def _embed(args) -> int:
    output_dir = args.output_dir
    written = []
    for asset in args.files:
        asset = Path(asset)
        if not asset.is_file():
            _print_error(f"embed: not a file: {asset}", args.json)
            return 2
        if len(args.files) > 1 and args.name:
            _print_error("embed: --name only makes sense for a single asset", args.json)
            return 2
        stem = args.name or _embed_symbol_stem(asset)
        target_dir = Path(output_dir) if output_dir else asset.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        data = asset.read_bytes()
        c_path = target_dir / f"{stem}.c"
        h_path = target_dir / f"{stem}.h"
        guard = re.sub(r"[^A-Z0-9]", "_", stem.upper()) + "_H"
        rows = []
        for offset in range(0, len(data), 12):
            chunk = data[offset : offset + 12]
            rows.append("    " + ", ".join(f"0x{byte:02x}" for byte in chunk) + ",")
        body = "\n".join(rows)
        c_path.write_text(
            f"/* generated by clap embed from {asset.name} — regenerate, do not edit */\n"
            f'#include "{stem}.h"\n\n'
            f"const unsigned char {stem}_data[] = {{\n{body}\n}};\n"
            f"const unsigned int {stem}_size = {len(data)}u;\n",
            encoding="utf-8",
        )
        h_path.write_text(
            f"/* generated by clap embed from {asset.name} — regenerate, do not edit */\n"
            f"#ifndef {guard}\n#define {guard}\n\n"
            f"extern const unsigned char {stem}_data[];\n"
            f"extern const unsigned int {stem}_size;\n\n"
            f"#endif\n",
            encoding="utf-8",
        )
        written.append({"asset": str(asset), "c": str(c_path), "h": str(h_path), "bytes": len(data)})
    if args.json:
        print(json.dumps({"success": True, "embedded": written}, ensure_ascii=False, indent=2))
    else:
        for item in written:
            print(f"embedded {item['asset']} ({item['bytes']} bytes):")
            print(f"  {item['c']}")
            print(f"  {item['h']}")
        print("compile the .c with your project — declare with the .h")
    return 0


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
        # gitdeps are reproducible from the pins exactly like toolchains and
        # objects — a cache clean that leaves dependency clones behind is not
        # a clean slate.
        candidates.extend([cache_root() / "toolchains", cache_root() / "objects", cache_root() / "gitdeps"])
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


def _junit_text(value):
    # XML 1.0 cannot represent these characters even as numeric references.
    # Escape only at the XML boundary; JSON and terminal logs stay intact.
    return re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]",
        lambda match: f"\\u{ord(match[0]):04x}",
        str(value),
    )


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
        attributes = {"classname": "clap", "name": _junit_text(case.get("name") or "test")}
        if case.get("time") is not None:
            attributes["time"] = f"{float(case['time']):.6f}"
        testcase = ET.SubElement(suite, "testcase", attributes)
        stdout = _junit_text(case.get("stdout") or "")
        stderr = _junit_text(case.get("stderr") or "")
        if not case.get("success"):
            message = _junit_text(case.get("error") or case.get("message") or "")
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

def _cmake_project_path(path: Path, *, explicit: bool = False) -> Optional[Path]:
    candidate = path.resolve()
    if candidate.is_file():
        candidate = candidate.parent
    if not (candidate / "CMakeLists.txt").is_file():
        return None
    if not explicit and (candidate / "clap.toml").is_file():
        # Implicit build/run/test prefer the reviewed manifest; an explicit
        # clap cmake still selects CMake even after clap init --adopt.
        # A tree carrying both manifests is a clap
        # project that happens to ship a CMakeLists for other consumers — the
        # foreign-adoption workflow writes exactly such trees into libraries
        # like hiredis, and driving them through cmake ignores the reviewed
        # layout the clap.toml pins (or fails outright on ancient
        # cmake_minimum_required versions modern cmake refuses).
        # the intentionally-empty manifest pins nothing, though: adoption
        # writes exactly name+warnings for a cmake tree the extraction
        # cannot faithfully translate, and a manifest without sources or
        # targets keys is a placeholder, not a review — delegating to the
        # real cmake is precisely what the empty manifest means.
        try:
            placeholder_doc = tomllib.loads((candidate / "clap.toml").read_text(encoding="utf-8"))
            placeholder_table = placeholder_doc.get("project", {})
        except Exception:
            placeholder_table = {"sources": True}
            placeholder_doc = {}
        # [[targets]] arrays are top-level TOML, not project-section keys —
        # the reviewed shape check must look at both levels.
        if "sources" in placeholder_table or "entry" in placeholder_table or "targets" in placeholder_table or placeholder_doc.get("targets"):
            return None
    return candidate


def _cmake_input(args) -> Optional[Path]:
    if args.action == "test":
        paths = getattr(args, "paths", None)
        if paths is not None and len(paths) > 1:
            return None
        return _cmake_project_path(args.directory)
    if args.action == "cmake":
        return _cmake_project_path(args.directory, explicit=True)
    if args.action not in {"build", "run"}:
        return None
    if len(args.files) == 1:
        return _cmake_project_path(args.files[0])
    if not args.files:
        # plain `clap build` in a delegation-shaped tree: init wrote the
        # placeholder manifest precisely because the extraction could not
        # faithfully translate the cmake, and the empty manifest is the
        # reviewed decision that the real cmake drives this tree. without
        # the consultation the build fell through to the flat scan and
        # errored on no sources — or worse, guessed at harness units.
        directory = getattr(args, "directory", None) or Path(".")
        candidate = Path(directory).resolve()
        if candidate.is_file():
            candidate = candidate.parent
        if (candidate / "clap.toml").is_file():
            return _cmake_project_path(candidate)
    return None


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


def _cmake(args, source: Optional[Path], program_args=None) -> int:
    total_started = time.monotonic()
    timing = {}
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
    if args.action == "test" and not any(
        item == "--timeout" or item.startswith("--timeout=") for item in ctest_args
    ):
        # An explicit limit is a CTest default. Do not impose the direct
        # test runner's 300s default on projects with their own test policy.
        timeout = _execution_timeout_seconds(args, test_default=None)
        if timeout:
            ctest_args.extend(["--timeout", str(timeout)])
    test_filter = getattr(args, "test_filter", None)
    if args.action == "test" and test_filter:
        # CTest's -R takes a regex, but CLAP's -k is a literal substring.
        # Use CTest's regex metacharacters, not Python's re.escape rules.
        pattern = "".join(
            "\\" + ch if ch in r"\.^$*+?()[]|" else ch for ch in test_filter
        )
        ctest_args.extend(["-R", f"({pattern})"])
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
            command = [*(cmake_run_prefix or []), str(executable), *(program_args or [])]
            timeout = _execution_timeout_seconds(args)
            run_started = time.monotonic()
            try:
                if timeout:
                    code, stdout, stderr, timed_out = _execute_test_process(
                        command, None, Path.cwd(), None, capture=args.json, timeout=timeout
                    )
                else:
                    # Preserve normal terminal and signal handling for interactive runs.
                    completed = subprocess.run(
                        command, capture_output=args.json, text=True, encoding="utf-8",
                        errors="replace", check=False,
                    )
                    code, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
                    timed_out = False
            except OSError as exc:
                result.success = False
                result.error = f"Could not execute {executable}: {exc}"
                if not args.json:
                    print(result.error, file=sys.stderr)
                    return 1
            else:
                timing["run"] = round(time.monotonic() - run_started, 6)
                result.success = code == 0 and not timed_out
                if timed_out:
                    result.error = f"program exceeded --timeout {timeout:g} seconds"
                if not args.json and not coverage_report:
                    if timed_out:
                        print(result.error, file=sys.stderr)
                    if getattr(args, "timing", False):
                        timing["total"] = round(time.monotonic() - total_started, 6)
                        _print_timing(timing)
                    return 124 if timed_out else code
                run_result = {
                    "exit_code": code,
                    "stdout": stdout or "",
                    "stderr": stderr or "",
                    "time": timing["run"],
                }
                if timed_out:
                    run_result["timed_out"] = True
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
            # ninja re-emits failed compile output on its own stdout — the
            # subprocess stderrs merge there, never into cmake's stderr, so a
            # build-phase failure carries its diagnostics in stdout exactly.
            # SDL's wayland-scanner errors surfaced as a bare "CMake build
            # failed" before this ordering; the tail cap keeps the failure
            # readable when the log is thousands of units deep.
            failure_text = result.stderr or ""
            if not failure_text and result.stdout:
                stdout_lines = result.stdout.splitlines()
                failure_text = "\n".join(stdout_lines[-120:])
            print(
                failure_text or result.error or "CMake build failed", file=sys.stderr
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
    windows = _windows_for_target(target)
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
        "diagnostics": payload.get("diagnostics") or [],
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
        path = Path(value)
        pattern = _positional_glob(path)
        if pattern is not None:
            matches = sorted(
                Path(match)
                for match in glob.iglob(pattern, recursive=True)
                if Path(match).is_file()
            )
            if matches:
                expanded.extend(matches)
                continue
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
    if project is not None and project.targets:
        # Multi-target projects keep their sources in the target tables, so the
        # project-level list is usually empty — but tests still need the code
        # under test. Every target's non-main translation units are support
        # code here: the test supplies its own main and links everything else,
        # exactly like the single-artifact semantics.
        try:
            materialized = materialize_targets(project)
        except ProjectError:
            return []
        pooled = []
        for candidate in materialized:
            for source in candidate.sources:
                if source not in pooled:
                    pooled.append(source)
        if pooled:
            project = replace(project, sources=pooled)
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


def _filter_test_files(files, pattern):
    """pytest -k semantics at the granularity clap tests have: the file. a
    substring match against the file name — the test author's naming is the
    interface, so the filter honors it verbatim (case-sensitive)."""
    if not pattern:
        return list(files)
    return [path for path in files if pattern in Path(path).name]


def _run_multiple_direct_tests(args, program_args, files) -> int:
    import concurrent.futures

    files = [path.resolve() for path in files]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        _print_error("test source file not found: " + ", ".join(missing), args.json)
        return 2
    filtered = _filter_test_files(files, getattr(args, "test_filter", None))
    if getattr(args, "test_filter", None) and not filtered:
        _print_error(
            f"no test files match -k {args.test_filter!r} — the filter matched none of {len(files)} discovered test files",
            args.json,
        )
        return 2
    files = filtered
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
                    else (
                        # exit_code None means the binary never ran — the build
                        # itself failed, and that is what the report must say.
                        "build failed"
                        if any(
                            isinstance(d, dict) and d.get("severity") == "error"
                            for d in case.get("diagnostics") or []
                        )
                        else "test failed"
                    )
                )
                print(f"FAIL {case['name']}: {detail}")
                # a test that never ran because its build failed carries the
                # compiler's own verdicts — without them the report is "test
                # failed" with zero information, undebuggable by construction.
                for diagnostic in case.get("diagnostics") or []:
                    if not isinstance(diagnostic, dict):
                        continue
                    if diagnostic.get("severity") not in ("error", "warning"):
                        continue
                    location = ""
                    if diagnostic.get("file"):
                        location = str(diagnostic["file"])
                        if diagnostic.get("line"):
                            location += f":{diagnostic['line']}"
                        location += ": "
                    print(f"  {diagnostic['severity']}: {location}{diagnostic.get('message', '')}")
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
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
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
        if dep.get("git"):
            # git dependencies: the review question is whether the ref would
            # resolve elsewhere today — answered read-only against the remote
            # itself, compared with the sha the last sync recorded in the lock.
            # applying means re-syncing, deliberately, exactly as documented.
            ref = dep.get("ref") or ""
            locked = None
            lock_path = project.root / "clap.lock.json"
            if lock_path.is_file():
                try:
                    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
                    records = lock_data.get("dependencies") if isinstance(lock_data, dict) else None
                    record = records.get(name) if isinstance(records, dict) else None
                    if isinstance(record, dict) and isinstance(record.get("resolved_sha"), str):
                        locked = record["resolved_sha"]
                except (OSError, ValueError):
                    locked = None
            probe = None
            git_exe = shutil.which("git")
            if git_exe and re.fullmatch(r"[0-9a-fA-F]{40}", ref.lower()) is None:
                try:
                    probe = subprocess.run(
                        [git_exe, "ls-remote", dep["git"], f"refs/tags/{ref}", f"refs/heads/{ref}"],
                        capture_output=True, text=True, timeout=30,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    probe = None
            elif git_exe:
                probe = "sha-pin"
            if probe == "sha-pin" or (ref and re.fullmatch(r"[0-9a-fA-F]{40}", ref.lower())):
                current.append(name)
                continue
            resolved = None
            if probe is not None and probe.returncode == 0:
                # tags preferred over branches, mirroring materialization
                lines = [line.split() for line in probe.stdout.strip().splitlines() if line.strip()]
                tag_hit = next((sha for sha, r in lines if r == f"refs/tags/{ref}"), None)
                branch_hit = next((sha for sha, r in lines if r == f"refs/heads/{ref}"), None)
                resolved = tag_hit or branch_hit
            if resolved is None:
                non_curated.append(name)
            elif locked and resolved != locked:
                updates.append({
                    "name": name,
                    "git": dep["git"],
                    "ref": ref,
                    "locked": locked,
                    "available": resolved,
                    "kind": "git",
                })
            elif locked is None:
                # never synced or lock absent — nothing to compare honestly
                non_curated.append(name)
            else:
                current.append(name)
            continue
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
                if item.get("kind") == "git":
                    print(f"  {item['name']}: {item['ref']} would resolve {(item.get('available') or '?')[:12]} (locked {(item.get('locked') or '?')[:12]}) — upstream moved")
                elif item.get("github") and item.get("ref"):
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
    errors = []

    def apply_step(command, *values):
        # The outer update owns stdout. Keep nested sync/add failures in its
        # report rather than printing a second JSON document.
        if not args.json:
            return command(*values)
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            rc = command(*values)
        if rc:
            try:
                result = json.loads(sink.getvalue())
            except ValueError:
                return rc
            if not isinstance(result, dict):
                return rc
            if result.get("error"):
                errors.append(result["error"])
            errors.extend(f["error"] for f in result.get("failures", []) if f.get("error"))
        return rc

    git_items = [item for item in updates if item.get("kind") == "git"]
    if git_items:
        # applying a git update is re-materializing the pin — the exact sync
        # machinery, no second implementation.
        sync_rc = apply_step(_sync, args)
        if sync_rc == 0:
            applied.extend(item["name"] for item in git_items)
        else:
            failures.extend(item["name"] for item in git_items)
        updates = [item for item in updates if item.get("kind") != "git"]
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
            add_args.append("--json")
        rc = apply_step(main, add_args)
        if rc != 0:
            failures.append(item["name"])
        else:
            applied.append(item["name"])
    error = "failed to update: " + ", ".join(failures)
    if args.json:
        report["applied"] = not failures
        report["results"] = {"updated": applied, "failed": failures}
        if failures:
            report.update(success=False, error=error)
            if errors:
                report["results"]["errors"] = errors
        print(json.dumps(report, indent=2))
    elif failures:
        _print_error(error, False)
    return 1 if failures else 0



def _package_build(argv, use_json):
    # The outer command owns stdout in JSON mode. Keep build diagnostics
    # available on stderr instead of mixing progress with the result.
    if use_json:
        with redirect_stdout(sys.stderr):
            return main(argv)
    return main(argv)


def _packaged_target(candidate, profile):
    """Read the materialized build path; retain the public target name."""
    target = BUILD_PROFILES.get(profile, {}).get("target") or candidate.target
    suffix = _artifact_suffix(candidate.artifact, target)
    source = candidate.output
    if suffix and not source.name.lower().endswith(suffix):
        source = Path(str(source) + suffix)
    name = candidate.name
    if candidate.artifact in {"static", "shared"} and not name.startswith("lib"):
        name = "lib" + name
    if suffix and not name.lower().endswith(suffix):
        name += suffix
    return source, name


def _install(args) -> int:
    try:
        with contextlib.ExitStack() as stack:
            return _install_artifacts(args, stack)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    except OSError as exc:
        _print_error(f"could not install: {exc}", args.json)
        return 1


def _install_artifacts(args, stack) -> int:
    if args.profile is not None and args.profile not in BUILD_PROFILES:
        _print_error(f"unknown build profile: {args.profile}", args.json)
        return 2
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
    if project is not None and project.targets:
        materialized = materialize_targets(project)
        selected = [
            candidate for candidate in materialized
            if candidate.artifact in {"exe", "static", "shared"}
        ]
        if args.only is not None:
            all_names = [candidate.name for candidate in materialized]
            if args.only not in all_names:
                _print_error(
                    f"no target named '{args.only}' — declared targets: {', '.join(all_names)}",
                    args.json,
                )
                return 2
            selected = [candidate for candidate in selected if candidate.name == args.only]
            if not selected:
                _print_error(
                    f"target '{args.only}' is not an installable artifact — nothing to install from it",
                    args.json,
                )
                return 2
        if not selected:
            _print_error(
                "this project has no installable targets — executables and libraries install, object/asm artifacts do not",
                args.json,
            )
            return 2
    elif project is not None and project.artifact in {"object", "asm", "preprocess"}:
        _print_error(
            f"clap install copies executables and libraries; this project's artifact is '{project.artifact}'",
            args.json,
        )
        return 2
    name = project.name if project is not None else files[0].stem
    prefix = (args.prefix or (Path.home() / ".local")).expanduser().resolve()
    bin_dir = prefix / "bin"
    binaries = []
    lib_entries = []
    if project is not None and project.targets:
        argv = ["build", str(directory), "--release"]
        if args.profile:
            argv.extend(["--profile", args.profile])
        if args.only:
            argv.extend(["--only", args.only])
        if _package_build(argv, args.json) != 0:
            _print_error("build failed — nothing installed", args.json)
            return 1
        # Resolve every requested output before copying anything. A stale
        # bin/<target> from an older configuration is never a fallback.
        planned = set()
        for candidate in selected:
            source, filename = _packaged_target(candidate, args.profile)
            directory_name = "bin" if candidate.artifact == "exe" or filename.lower().endswith(".dll") else "lib"
            destination = prefix / directory_name / filename
            if destination in planned:
                _print_error(f"multiple targets install to {destination} — nothing installed", args.json)
                return 1
            planned.add(destination)
            if not source.is_file():
                _print_error(f"missing output for {candidate.name}: {source} — nothing installed", args.json)
                return 1
            if candidate.artifact == "exe":
                binaries.append((source, filename))
            else:
                lib_entries.append((source, filename, candidate.artifact, candidate.name))
    else:
        bin_dir.mkdir(parents=True, exist_ok=True)
        staging = Path(stack.enter_context(
            tempfile.TemporaryDirectory(prefix=".clap-staging-", dir=bin_dir)
        ))
        output_base = staging / name
        argv = ["build"]
        argv.extend(str(f) for f in files)
        if not files:
            argv.append(str(directory))
        argv.extend(["--release", "--output", str(output_base)])
        if args.profile:
            argv.extend(["--profile", args.profile])
        rc = _package_build(argv, args.json)
        single_kind = project.artifact if project is not None else "exe"
        target = BUILD_PROFILES.get(args.profile, {}).get("target") or (project.target if project else None)
        suffix = _artifact_suffix(single_kind, target)
        binary = output_base if output_base.is_file() else Path(str(output_base) + suffix)
        if rc != 0 or not binary.is_file():
            _print_error("build failed — nothing installed", args.json)
            return 1
        if single_kind in {"static", "shared"}:
            stem = name if name.startswith("lib") else "lib" + name
            lib_entries.append((binary, stem + suffix, single_kind, name))
        else:
            filename = name if name.lower().endswith(suffix) else name + suffix
            binaries.append((binary, filename))
    bin_dir.mkdir(parents=True, exist_ok=True)
    lib_dir = prefix / "lib"
    destinations = []
    for source_binary, binary_name in binaries:
        destination = bin_dir / binary_name
        shutil.copy2(source_binary, destination)
        if os.name != "nt":
            destination.chmod(destination.stat().st_mode | 0o111)
        destinations.append(destination)
    pkgconfig_paths = []
    header_dests = []
    if lib_entries:
        lib_dir.mkdir(parents=True, exist_ok=True)
        for source_lib, lib_name_out, kind, target_name in lib_entries:
            # a shared library's runtime artifact belongs next to executables
            # on windows; everywhere else the whole artifact lives in lib/.
            if kind == "shared" and lib_name_out.lower().endswith(".dll"):
                destination = bin_dir / lib_name_out
            else:
                destination = lib_dir / lib_name_out
            shutil.copy2(source_lib, destination)
            destinations.append(destination)
        # public headers: the project include/ tree is the convention every
        # clap project already compiles against — install its contents as-is.
        include_root = (project.root / "include") if project is not None else None
        if include_root is not None and include_root.is_dir():
            include_dir = prefix / "include"
            for header in sorted(p for p in include_root.rglob("*") if p.is_file()):
                destination = include_dir / header.relative_to(include_root)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(header, destination)
                header_dests.append(destination)
            destinations.extend(header_dests)
        # pkg-config entries let downstream builds find the library without
        # knowing where the prefix landed.
        pc_dir = lib_dir / "pkgconfig"
        pc_dir.mkdir(parents=True, exist_ok=True)
        version = getattr(project, "version", None) or "0.0.0"
        for _, lib_name_out, kind, target_name in lib_entries:
            link_stem = lib_name_out
            for tail in (".a", ".lib", ".so", ".dylib", ".dll"):
                if link_stem.lower().endswith(tail):
                    link_stem = link_stem[: -len(tail)]
                    break
            if link_stem.startswith("lib"):
                link_stem = link_stem[3:]
            pc_path = pc_dir / f"{target_name}.pc"
            pc_path.write_text(
                f"prefix={prefix}\n"
                f"libdir=${{prefix}}/lib\n"
                f"includedir=${{prefix}}/include\n"
                f"\n"
                f"Name: {target_name}\n"
                f"Description: {target_name} library, installed by clap\n"
                f"Version: {version}\n"
                f'Libs: -L"${{libdir}}" -l{link_stem}\n'
                'Cflags: -I"${includedir}"\n',
                encoding="utf-8",
            )
            pkgconfig_paths.append(pc_path)
            destinations.append(pc_path)
    path_entries = os.environ.get("PATH", "").split(os.pathsep)
    on_path = any(Path(entry).resolve() == bin_dir for entry in path_entries if entry)
    if args.json:
        print(json.dumps({"installed": [str(d) for d in destinations], "on_path": on_path}, indent=2))
    else:
        for destination in destinations:
            print(f"installed {destination}")
        if lib_entries:
            pc_hint = pkgconfig_paths[0].parent if pkgconfig_paths else lib_dir / "pkgconfig"
            print(
                f"note: consumers can link via pkg-config — add {pc_hint} to PKG_CONFIG_PATH",
                file=sys.stderr,
            )
        if binaries and not on_path:
            print(
                f"note: {bin_dir} is not on your PATH — add it to run `{binaries[0][1]}` from anywhere",
                file=sys.stderr,
            )
    return 0



def _dist(args) -> int:
    try:
        with contextlib.ExitStack() as stack:
            return _dist_artifacts(args, stack)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    except (OSError, UnicodeError) as exc:
        _print_error(f"could not pack archives: {exc}", args.json)
        return 1


def _dist_artifacts(args, stack) -> int:
    """Build the release matrix and pack one archive per profile."""
    import filecmp
    import hashlib
    import tarfile
    import zipfile

    profiles = list(dict.fromkeys(args.profile or ["linux-x86_64-musl", "linux-arm64-musl", "windows-x86_64"]))
    for profile in profiles:
        if profile not in BUILD_PROFILES:
            _print_error(f"unknown build profile: {profile}", args.json)
            return 2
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
        rc = _package_build(["build", str(root), "--release"], args.json)
        artifact_file = _default_output(project.sources, None, project, "exe", project.target)
        if not artifact_file.name.lower().endswith(".wasm"):
            artifact_file = Path(str(artifact_file) + ".wasm")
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
        if not artifact_file.is_relative_to(root):
            _print_error("web module output must be inside the project to preserve its URL", args.json)
            return 2
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(index_file, "index.html")
            zf.write(artifact_file, artifact_file.relative_to(root).as_posix())
            for extra in extras:
                zf.write(extra, extra.name)
        digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        checksums = outdir / "checksums.txt"
        lines = checksums.read_text(encoding="utf-8").splitlines() if checksums.exists() else []
        lines = [line for line in lines if line.partition("  ")[2] != archive_path.name]
        lines.append(f"{digest}  {archive_path.name}")
        checksums.write_text("\n".join(lines) + "\n", encoding="utf-8")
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

    if project is not None and not project.targets and project.artifact != "exe":
        _print_error(
            f"clap dist packages executables; this project's artifact is '{project.artifact}'",
            args.json,
        )
        return 2

    name = project.name if project is not None else files[0].stem
    version = project.version if project is not None else "0.1.0"
    root = project.root if project is not None else directory.resolve()
    outdir = (args.outdir or (root / "dist")).resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    staging = Path(stack.enter_context(
        tempfile.TemporaryDirectory(prefix=".clap-dist-", dir=outdir)
    ))

    extras = []
    for extra in ("LICENSE", "LICENSE.md", "LICENSE.txt", "README.md"):
        candidate = root / extra
        if candidate.is_file():
            extras.append(candidate)

    built = []
    failures = []
    multi_exe_targets = []
    if project is not None and project.targets:
        multi_exe_targets = [
            candidate for candidate in materialize_targets(project) if candidate.artifact == "exe"
        ]
        if not multi_exe_targets:
            _print_error(
                "clap dist packages executables; no [[targets]] entry builds one",
                args.json,
            )
            return 2
    for profile in profiles:
        target_dir = staging / profile
        target_dir.mkdir(parents=True, exist_ok=True)
        if not args.json:
            print(f"=== dist: {profile} ===")
        # Keep the canonical archive name separate from the actual output
        # path. Never try an older bin/<name> if this build used an override.
        produced = {}
        for candidate in multi_exe_targets or [None]:
            target = BUILD_PROFILES[profile].get("target")
            if candidate:
                target = target or candidate.target
                argv = ["build", str(directory), "--profile", profile, "--release", "--only", candidate.name]
                binary, filename = _packaged_target(candidate, profile)
            else:
                target = target or (project.target if project else None)
                binary = target_dir / name
                suffix = _artifact_suffix("exe", target)
                filename = name if name.lower().endswith(suffix) else name + suffix
                argv = ["build", *(str(f) for f in files)] if files else ["build", str(directory)]
                argv.extend(["--profile", profile, "--release", "--output", str(binary)])
            rc = _package_build(argv, args.json)
            if rc != 0:
                break
            if not candidate and not binary.is_file():
                binary = target_dir / filename
            if not binary.is_file() or filename in produced:
                rc = 1
                break
            produced[filename] = binary
            # Two executables can share a runtime. Copy it once, never pull
            # in another platform's sidecars, and do not silently replace it.
            if candidate and not candidate.link and not candidate.dependencies:
                continue
            for shared in binary.parent.glob("*" + _artifact_suffix("shared", target)):
                if not shared.is_file():
                    continue
                previous = produced.setdefault(shared.name, shared)
                if previous != shared and not filecmp.cmp(previous, shared, shallow=False):
                    rc = 1
                    break
            if rc != 0:
                break
        if rc != 0 or not produced:
            failures.append(profile)
            continue
        payload = staging / f"payload-{profile}"
        payload.mkdir()
        for filename, binary in produced.items():
            shutil.copy2(binary, payload / filename)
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



def _execution_timeout_seconds(args, *, test_default: Optional[float] = 300.0) -> Optional[float]:
    """Resolve the wall-clock limit for executing a built artifact.

    Direct test execution defaults to 300 seconds — an infinite-loop test must fail loudly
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
                value = _timeout_value(environment_value)
            except argparse.ArgumentTypeError:
                value = None
    if value is None:
        value = test_default if getattr(args, "action", None) == "test" else None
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
    except BaseException:
        # The managed child is in a separate process group; an interrupt
        # delivered to CLAP will not necessarily reach it.
        terminate_process_tree(process)
        raise



def _profiled_project(project, profile):
    """Keep the original output directory and suffix for each matrix member."""
    path = project.output
    return replace(project, output=path.with_name(f"{path.stem}-{profile}{path.suffix}"))


def _check_target_outputs(targets, args, selected):
    # The manifest parser can reject identical stems, but only the build
    # knows whether e.g. tool and tool.exe resolve to the same file.
    seen = {}
    profile = BUILD_PROFILES.get(args.profile or "", {})
    for candidate in targets:
        if args.output and candidate.name == selected:
            output = args.output.resolve()
        else:
            output = candidate.output
            target = args.target or profile.get("target") or candidate.target
            suffix = _artifact_suffix(candidate.artifact, target)
            directory = candidate.artifact in {"object", "asm", "preprocess"} and len(candidate.sources) > 1
            if suffix and not directory and not output.name.lower().endswith(suffix):
                output = Path(str(output) + suffix)
        if output in seen:
            raise ProjectError(
                f"targets {seen[output]!r} and {candidate.name!r} share output {output} — "
                "choose distinct output paths"
            )
        seen[output] = candidate.name


def _merge_target_compilation_databases(materialized, project) -> None:
    """clangd reads one compile_commands.json at the project root; multi-target
    builds write per-target databases because each target is its own
    compilation. When the target builds produced them, merge every entry into
    the canonical file — a source compiled differently per target keeps its
    first entry, which is exactly how clangd treats duplicates anyway."""
    try:
        fragments = []
        for candidate in materialized:
            if candidate.output is None:
                continue
            fragment = candidate.output.parent / f"compile_commands-{candidate.name}.json"
            if fragment.is_file():
                try:
                    entries = json.loads(fragment.read_text(encoding="utf-8"))
                    if isinstance(entries, list):
                        fragments.extend(entries)
                except (OSError, ValueError):
                    continue
        if not fragments:
            return
        seen = set()
        merged = []
        for entry in fragments:
            key = (entry.get("file"), entry.get("output"))
            if key in seen:
                continue
            seen.add(key)
            merged.append(entry)
        destination = project.root / "compile_commands.json"
        destination.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    except OSError:
        pass


def _git_dep_cache_path(name, dep):
    """where a git dependency materializes: keyed by url so two projects
    pinning the same library share one checkout, suffixed by name so two
    different forks-as-dependencies never collide."""
    digest = hashlib.sha1(dep["git"].encode("utf-8")).hexdigest()[:12]
    return cache_root() / "gitdeps" / f"{name}-{digest}"


def _materialize_git_dependency(name, dep, offline=False):
    """clone or refresh a git dependency into the cache and check out the
    pinned ref. returns (checkout_path, resolved_sha, error)."""
    destination = _git_dep_cache_path(name, dep)
    git = shutil.which("git")
    if git is None:
        return None, None, "git executable not found on PATH — git dependencies materialize through git"
    if not destination.is_dir():
        if offline:
            return None, None, (
                f"git dependency '{name}' is not materialized and --offline forbids cloning — "
                "run `clap sync` online first"
            )
        destination.parent.mkdir(parents=True, exist_ok=True)
        clone = subprocess.run(
            [git, "clone", "--quiet", dep["git"], str(destination)],
            capture_output=True, text=True,
        )
        if clone.returncode != 0:
            return None, None, f"git clone of '{name}' failed: {(clone.stderr or '').strip()[:200]}"
    # resolve the ref against the remote itself: a branch moves, a tag can be
    # re-pushed, and only ls-remote answers what the ref means upstream right
    # now. a 40-hex ref is immutable by construction and skips the question.
    ref = dep["ref"]
    resolved_sha = None
    is_sha_pin = len(ref) == 40 and all(ch in "0123456789abcdef" for ch in ref.lower())
    if is_sha_pin:
        resolved_sha = ref.lower()
    elif not offline:
        remote = subprocess.run(
            [git, "-C", str(destination), "ls-remote", "origin", ref],
            capture_output=True, text=True,
        )
        exact = None
        for line in remote.stdout.splitlines():
            sha_part, _, refname = line.partition("\t")
            if refname in {f"refs/heads/{ref}", f"refs/tags/{ref}", ref}:
                exact = sha_part
                if refname == f"refs/tags/{ref}":
                    break
        if exact is None and remote.returncode == 0 and remote.stdout.strip():
            exact = remote.stdout.splitlines()[0].partition("\t")[0]
        if exact:
            resolved_sha = exact
    if resolved_sha is None:
        if offline:
            # offline sync cannot ask the remote what the ref means — fall
            # back to whatever the local clone already knows.
            local = subprocess.run(
                [git, "-C", str(destination), "rev-parse", "--verify", f"{ref}^{{commit}}"],
                capture_output=True, text=True,
            )
            if local.returncode == 0:
                resolved_sha = local.stdout.strip()
        if resolved_sha is None:
            return None, None, (
                f"git dependency '{name}' ref '{ref}' does not resolve upstream — "
                "check the ref or run `clap sync` online"
            )
    if not offline:
        subprocess.run(
            [git, "-C", str(destination), "fetch", "--quiet", "origin",
             "+refs/heads/*:refs/remotes/origin/*", "+refs/tags/*:refs/tags/*"],
            capture_output=True, text=True,
        )
    checkout = subprocess.run(
        [git, "-C", str(destination), "checkout", "--quiet", "--force", "--detach", resolved_sha],
        capture_output=True, text=True,
    )
    if checkout.returncode != 0:
        return None, None, (
            f"git dependency '{name}' cannot check out {resolved_sha[:10]} — "
            f"{(checkout.stderr or '').strip()[:160]}"
        )
    # a detached checkout is the point: the dependency is a pinned input,
    # never a working tree the build secretly edits.
    return destination, resolved_sha, None


_path_dep_cache = {}


def _has_uncoditional_main(text: str) -> bool:
    """whether a source file carries a main() the default build compiles.
    regex-only detection false-positives on conditional test harnesses —
    hiredis's sds.c keeps its int main inside #ifdef SDS_TEST_MAIN, and
    compiling the unit into a library is correct exactly because the
    harness is not in the default build. the heuristic is the preprocessor's
    own simplest truth: a branch gated on a symbol the file itself never
    defines is dead in the default build."""
    probe = re.compile(r"^\s*(?:int|auto)\s+main\s*\(")
    defined_here = set(re.findall(r"(?m)^\s*#\s*define\s+([A-Za-z0-9_]+)", text))
    stack = []  # per-nesting-level dead flags; dead if ANY level is dead
    for line in text.splitlines():
        directive = re.match(r"\s*#\s*(ifdef|ifndef|if|elif|else|endif)\b\s*([A-Za-z0-9_]+)?", line)
        if directive:
            kind, symbol = directive.group(1), directive.group(2)
            if kind in ("ifdef", "ifndef", "if"):
                dead = bool(kind == "ifdef" and symbol and symbol not in defined_here)
                stack.append(dead)
            elif kind in ("elif", "else"):
                # branch alternation inside a level whose guard was dead —
                # the inverse might be live, and unknown is the honest answer.
                if stack:
                    stack[-1] = False
            elif kind == "endif" and stack:
                stack.pop()
            continue
        if any(stack):
            continue  # inside a dead branch — test harnesses live here
        if probe.match(line):
            return True
    return False


def _carrier_includes_resolve(carrier_path: Path, root: Path, header_index) -> bool:
    """a composition carrier is worth building only when its own translation
    unit can compile here: every unconditional (preprocessor depth-zero)
    include must resolve inside the tree or against the host's system
    headers. guarded compatibility includes are the platform's own business —
    they never testify either way."""
    try:
        text = carrier_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    depth = 0
    spellings = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("#"):
            continue
        body = stripped[1:].strip()
        if re.match(r"(?:if|ifdef|ifndef)\b", body):
            depth += 1
        elif body.startswith("endif"):
            depth = max(0, depth - 1)
        elif depth == 0:
            match = re.match(r'include\s*[<"]([^>"]+)[>"]', body)
            if match:
                spellings.append(match.group(1))
    for spelling in spellings:
        normalized = spelling.replace("\\", "/")
        # source-relative resolution is the compiler's first answer for
        # quoted spellings and never convicts.
        if (carrier_path.parent / normalized).is_file() or (root / normalized).is_file():
            continue
        base = Path(normalized).name
        if header_index.get(base):
            continue
        # the host system headers are the fixed vocabulary every libc
        # carries — the multiarch layout probe exactly like derivation.
        if (Path("/usr/include") / normalized).is_file() or (Path("/usr/local/include") / normalized).is_file():
            continue
        if any((multiarch / normalized).is_file() for multiarch in Path("/usr/include").glob("*-linux-gnu")):
            continue
        # zig's bundled libc carries the fixed system vocabulary even when
        # the host probe distro-layout differs — the honest approximation is
        # the same vocabulary the derivation already trusts.
        if base in {"stdio.h", "stdlib.h", "string.h", "strings.h", "ctype.h", "errno.h", "math.h", "time.h", "signal.h", "assert.h", "limits.h", "stdarg.h", "stddef.h", "stdint.h", "stdbool.h", "inttypes.h", "fcntl.h", "unistd.h", "locale.h", "wchar.h", "wctype.h", "float.h", "iso646.h", "setjmp.h", "complex.h", "tgmath.h", "fenv.h", "stdnoreturn.h", "threads.h", "stdatomic.h", "stdbit.h", "stdckdint.h", "stdalign.h"}:
            continue
        if normalized.split("/")[0] in {"sys", "arpa", "netinet", "net", "linux", "bits"}:
            continue
        return False
    return True


def _derive_include_dirs(directory: Path, sources, header_index):
    """Resolve quoted includes in the given sources against the tree's
    headers; directories holding otherwise-unresolvable headers become the
    include set so the adoption compiles without a flag hunt. Shared by the
    makefile-shaped adoption and the cmake-native translation — a target
    structure without include paths is only half the translation."""
    include_dirs = []
    if (directory / "include").is_dir():
        include_dirs.append("include")

    def _is_system_header(spelling):
        # multiarch layout: ubuntu keeps sys/time.h under
        # /usr/include/x86_64-linux-gnu/sys/, and a flat /usr/include probe
        # misses it — mutex.cc's <sys/time.h> then read as an in-tree
        # spelling and dragged abseil's absl/time onto every compile line
        # through the basename collision with time.h. the toolchain's own
        # bundled libc carries these headers too; the host probe is the
        # adoption-time approximation of exactly that fixed vocabulary.
        if Path("/usr/include", spelling).is_file() or Path("/usr/local/include", spelling).is_file():
            return True
        for multiarch in Path("/usr/include").glob("*-linux-gnu"):
            if (multiarch / spelling).is_file():
                return True
        return False

    include_pattern = re.compile(r'^\s*#\s*include\s*"([^"]+)"', re.M)
    # angled includes naming in-tree headers are the install-shaped spelling
    # building in-tree: whereami.c spells <whereami.h> with the header
    # beside it, and the tree is its own consumer. system headers never
    # match a tree file, so scanning them is exact rather than noisy.
    angled_pattern = re.compile(r'^\s*#\s*include\s*<([^>]+)>', re.M)
    needed = set()
    scan_units = list(sources)
    # headers are includers too: a tree header reaching for a sibling-dir
    # header by quoted spelling resolves exactly like a source's include —
    # monocypher's src/optional/monocypher-ed25519.h includes "monocypher.h"
    # one directory up, the .c itself only includes its own sibling header,
    # and a scan blind to headers never earns src/. upstream makefiles pass
    # -Isrc for exactly this graph.
    for header_base, header_dir in header_index.items():
        header_rel = header_base if header_dir in ("", ".") else header_dir + "/" + header_base
        if header_rel not in scan_units:
            scan_units.append(header_rel)
    for rel in scan_units:
        source_path = directory / rel
        try:
            text = source_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        # angled in-tree spellings never resolve source-relative — that is
        # the whole semantic difference from quoted includes — so they earn
        # their host directory when the tree carries them. the exception is
        # shadowing: when the same spelling names a real system header, the
        # in-tree copy is almost always a foreign-platform shim the host
        # build must never see — ninja bundles getopt.h for win32 exactly
        # this way, and earning its directory put the shim ahead of the
        # system header on every compile line in the tree.
        for angled in angled_pattern.findall(text):
            if _is_system_header(angled):
                continue
            if (source_path.parent / angled).is_file() and not (directory / angled).is_file():
                host = str((source_path.parent / angled).parent.relative_to(directory).as_posix())
                if host and host != ".":
                    needed.add(host)
                continue
            # subdir-shaped angled spellings — <rabbitmq-c/amqp.h> — resolve
            # against the PARENT of the header's subdirectory: the include
            # root is the directory the spelling itself is relative to, not
            # the directory holding the file.
            angled_dir = Path(angled).parent.as_posix()
            base_hit = header_index.get(Path(angled).name)
            if base_hit and angled_dir != "." and base_hit.endswith(angled_dir):
                root_dir = base_hit[: -len(angled_dir)].rstrip("/")
                if root_dir and root_dir != ".":
                    needed.add(root_dir)
        for name in include_pattern.findall(text) + [
            angled for angled in angled_pattern.findall(text)
            # the shadow exemption binds here exactly like the first pass:
            # <time.h> is a system spelling the host resolves, and a tree
            # carrying a same-named header (abseil's absl/time/time.h) must
            # never earn its directory from it — the -I would shadow the
            # system header for every libcxx consumer in the compile.
            if not _is_system_header(angled)
            # a dir-shaped angled spelling (<sys/time.h>) names exactly that
            # path — matching it by bare basename against any time.h in the
            # tree is the collision that put abseil's shim directory ahead
            # of the system header. only the root-relative existence test
            # and — for basename-only spellings — the index apply.
            and ((directory / angled).is_file() or (Path(angled).parent.as_posix() == "." and header_index.get(Path(angled).name)))
        ]:
            base = Path(name).name
            if (source_path.parent / name).is_file():
                continue
            if (directory / name).is_file():
                needed.add(".")
                continue
            host_dir = header_index.get(base)
            if host_dir and host_dir != ".":
                # dir-shaped spellings ("common/cs_dbg.h") name the path the
                # compiler must find UNDER the include root: the root is the
                # header's host directory minus the spelling's own prefix —
                # mjs's src/common/cs_dbg.h reached as "common/cs_dbg.h"
                # anchors at src/, and adding src/common itself still leaves
                # the compiler hunting common/common/cs_dbg.h.
                spelling_dir = Path(name).parent.as_posix()
                if spelling_dir != "." and host_dir.endswith(spelling_dir):
                    root_dir = host_dir[: -len(spelling_dir)].rstrip("/")
                    if root_dir:
                        needed.add(root_dir)
                        continue
                if spelling_dir != ".":
                    # the spelling's prefix does not match the header host —
                    # no honest anchor exists, and adding the host directory
                    # compiles nothing while shadowing same-named headers.
                    continue
                needed.add(host_dir)
    for extra in sorted(needed, key=lambda d: (d != ".", d)):
        # foreign-toolchain compat directories exist exclusively for another
        # platform's compiler — jemalloc's msvc_compat/C99 carries a stdint.h
        # that shadows the real one the moment its directory reaches a compile
        # line. the host build must never see them regardless of which quoted
        # include earned them.
        segments = {part.lower() for part in Path(extra).parts}
        if segments & {"msvc", "msvc_compat", "win32", "windows", "visualc"}:
            continue
        # a directory carrying a basename collision with the system header
        # vocabulary is a shadow trap for every consumer compiled with the
        # global flag set: libxml2's include/private holds a string.h, and
        # test programs spelling <string.h> for libc resolve the private
        # copy instead. the headers inside stay reachable through their
        # prefix spellings (private/string.h) exactly like cmake's per-target
        # scoping intends — the directory itself never earns a root.
        shadowing = False
        try:
            for header_file in (directory / extra).glob("*.h"):
                if _is_system_header(header_file.name):
                    shadowing = True
                    break
        except OSError:
            pass
        if shadowing:
            continue
        if extra not in include_dirs:
            include_dirs.append(extra)
    return include_dirs


def _adopt_foreign_dependency(dep_root: Path, name: str):
    """Adopt a dependency tree that has no clap.toml by writing one.

    Most C libraries in the wild are not clap projects — refusing them
    outright would wall the dependency workflow off from the actual
    ecosystem. The adoption reuses the init --adopt heuristics with one
    dependency-specific difference: EVERY main()-carrying translation unit
    drops out, because a dependency exists to be linked, not run — the lua
    tree keeps lua.c/luac.c out of liblua exactly this way. The written file
    is the reviewable artifact: pin the layout by editing it.
    """
    skip_dirs = {
        "build", "vendor", ".git", "out", ".clap-ninja", "__pycache__", "node_modules",
        "test", "tests", "testing", "example", "examples", "contrib", "bench", "benchmarks",
        "ossfuzz", "fuzz", "doc", "docs", ".github", "cmake", "scripts", "tools",
    }
    if (dep_root / "CMakeLists.txt").is_file():
        # a cmake tree carries target truth the flat adoption can only guess
        # at: which units the library ships, what the configure templates
        # substitute, which probes answer the conditional chains. the full
        # adoption machinery answers all of it, and the dependency consumer
        # already speaks multi-target projects — it picks the library target
        # and builds exactly it, so the test executables the translation
        # faithfully carries never cost the consumer a compile. falling
        # through to the flat path when the translation stays unconfident
        # keeps the heuristic answer for trees cmake cannot describe.
        try:
            init_rc = _init(dep_root, adopt=True)
        except (OSError, ValueError, TypeError):
            init_rc = 1
        if init_rc == 0 and (dep_root / "clap.toml").is_file():
            try:
                written = (dep_root / "clap.toml").read_text(encoding="utf-8", errors="ignore")
            except OSError:
                written = ""
            if "[[targets]]" in written or "sources" in written:
                # a dependency exists to be linked, not run — the executable
                # targets the translation faithfully carries are noise in a
                # dependency manifest: never built (the consumer picks the
                # library target exactly), yet they crowd the reviewable
                # artifact. library and object-composition targets stay —
                # anything without an explicit artifact line is the exe
                # default, and artifact = "exe" is the same truth spelled.
                if "[[targets]]" in written:
                    head, rest = written.split("[[targets]]", 1)
                    blocks = rest.split("[[targets]]")
                    kept = []
                    for block in blocks:
                        artifact_match = re.search(r'(?im)^artifact\s*=\s*"([a-z]+)"', block)
                        artifact = artifact_match.group(1) if artifact_match else "exe"
                        if artifact != "exe":
                            kept.append(block)
                    if kept:
                        # configure blocks trail the targets in the written
                        # layout — the last block carries them verbatim, and
                        # dropping it whole would erase the configure truth.
                        tail = kept[-1]
                        configure_at = tail.find("[[configure]]")
                        if configure_at >= 0:
                            kept[-1], configure_tail = tail[:configure_at], tail[configure_at:]
                        else:
                            configure_tail = ""
                        written = head + "[[targets]]" + "[[targets]]".join(kept) + configure_tail
                        try:
                            (dep_root / "clap.toml").write_text(written, encoding="utf-8")
                        except OSError:
                            pass
                return 1
    discovered = []
    for pattern in ("*.c", "*.cpp", "*.cc", "*.cxx"):
        discovered.extend(sorted(dep_root.rglob(pattern)))
    discovered = [
        path
        for path in discovered
        if not any(part in skip_dirs for part in path.relative_to(dep_root).parts)
    ]
    sources = []
    from .adoption import _foreign_platform_unit as _foreign_dep_unit
    for path in discovered:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if _has_uncoditional_main(text):
            continue
        # the foreign-platform conviction is the dependency scan's truth too:
        # opus's celt/arm units compile only on arm hosts exactly like the
        # main-tree scan, and a dependency manifest carrying them breaks the
        # consumer's build for units nobody links on this host.
        if _foreign_dep_unit(path):
            continue
        sources.append(path.relative_to(dep_root).as_posix())
    # cmake trees declare the library membership literally — compiling every
    # non-main unit in the tree sweeps in utilities, alternative backends and
    # platform units the library never ships. when the tree carries a
    # CMakeLists.txt, its add_library/add_executable vocabulary votes the
    # membership down to what the project itself says it is.
    # every CMakeLists.txt in the tree votes — add_subdirectory is how real
    # cmake projects structure themselves, and each file's paths resolve
    # against its own directory. a unit is matched by stem, which keeps the
    # vote robust against the relative-path spelling differences between
    # cmake declarations and the discovered set.
    from .cmake_parse import (
        parse_cmake_sources, parse_cmake_targets, capture_cmake_variables,
        extract_cmake_functions, inline_cmake_functions,
    )
    # the same machinery the main-tree translation uses: user functions
    # inline, variables thread parent-scope into children, globs expand
    # against the dependency's own directories. hiredis loses sds.c without
    # it — the stem vote is only as good as the resolution behind it.
    cmake_functions = {}
    fn_sources = []
    try:
        fn_sources = [cf for cf in sorted(dep_root.rglob("CMakeLists.txt"))]
        fn_sources.extend(sorted(dep_root.rglob("*.cmake")))
    except OSError:
        pass
    probe_builtin_names = {
        "check_symbol_exists", "check_include_file", "check_include_files",
        "check_include_file_cxx", "check_cxx_symbol_exists",
        "check_function_exists", "check_library_exists", "check_type_size",
        "check_c_source_compiles", "check_cxx_source_compiles",
        "check_struct_has_member", "check_c_source_runs",
    }
    for source_file in fn_sources:
        try:
            for fname, fdef in extract_cmake_functions(source_file.read_text(encoding="utf-8", errors="ignore")).items():
                if fname.lower() in probe_builtin_names:
                    continue
                cmake_functions.setdefault(fname, fdef)
        except OSError:
            continue
    cmake_files = [
        cf for cf in sorted(dep_root.rglob("CMakeLists.txt"))
        if not any(part in skip_dirs for part in cf.parent.relative_to(dep_root).parts)
    ]
    depth_ordered = sorted(cmake_files, key=lambda cf: len(cf.parent.relative_to(dep_root).parts))
    inherited_vars = {}
    file_vars = {}
    for cmake_file in depth_ordered:
        file_vars[cmake_file] = dict(inherited_vars)
        try:
            captured = capture_cmake_variables(
                inline_cmake_functions(spliced_cmake_text(cmake_file), cmake_functions),
                base_dir=cmake_file.parent,
                preset_vars=inherited_vars,
            )
            for key, value in captured.items():
                inherited_vars.setdefault(key, value)
        except OSError:
            continue
    cmake_stems = set()
    lib_stems = set()
    for cmake_file in depth_ordered:
        try:
            cmake_text = inline_cmake_functions(spliced_cmake_text(cmake_file), cmake_functions)
        except OSError:
            continue
        cmake_units = parse_cmake_sources(cmake_text)
        cmake_stems.update(Path(unit).stem for unit in cmake_units)
        # the library targets vote with priority: a dependency exists to be
        # linked, and the flat union sweeps in test executables' units —
        # cjson's test.c compiles into the consumer's library under the
        # flat vote. library membership is the precise answer.
        for target in parse_cmake_targets(cmake_text, base_dir=cmake_file.parent, preset_vars=file_vars.get(cmake_file)):
            if target["kind"] != "exe":
                lib_stems.update(Path(unit).stem for unit in target["sources"])
    if lib_stems:
        cmake_stems = lib_stems
    if cmake_stems:
        voted = [rel for rel in sources if Path(rel).stem in cmake_stems]
        if voted:
            sources = voted
    includes = []
    if (dep_root / "include").is_dir():
        includes.append("include")
    includes.append(".")
    if not sources:
        # the header-only shape — stb, nlohmann, half the C++ ecosystem:
        # nothing to compile, everything to include. an empty-sources static
        # project is the honest spelling of an interface library; resolution
        # recognizes it and skips the build entirely.
        has_headers = any(
            header
            for pattern in ("*.h", "*.hpp", "*.hh", "*.hxx")
            for header in dep_root.rglob(pattern)
            if not any(part in skip_dirs for part in header.relative_to(dep_root).parts)
        )
        if not has_headers:
            return None
        quoted_includes_only = ", ".join(f'"{item}"' for item in includes)
        toml_text = (
            "# adopted by clap as a header-only dependency — review and pin the layout\n"
            "[project]\n"
            f'name = "{name}"\n'
            'artifact = "static"\n'
            "sources = []\n"
            f"includes = [{quoted_includes_only}]\n"
        )
        try:
            (dep_root / "clap.toml").write_text(toml_text, encoding="utf-8")
        except OSError:
            return "unwritable"
        return 0
    # configure_file truth: a dependency's generated headers are as much
    # its interface as its sources — orcania-cfg.h is included by orcania.h
    # itself, and a flat adoption that never materializes it leaves the
    # consumer's compile dead on the first line. the same extraction the
    # main-tree translation runs applies here verbatim: configure pairs
    # from every reachable cmake file, substitutions scoped to what the
    # template references, values from the capture layer.
    from .cmake_parse import parse_cmake_configure_files
    configure_chunks = []
    seen_outputs = set()
    var_pattern = re.compile(r"(?:@|\$\{)([A-Za-z0-9_]+)(?:@|\})")
    for cmake_file in depth_ordered:
        try:
            cmake_text = inline_cmake_functions(spliced_cmake_text(cmake_file), cmake_functions)
        except OSError:
            continue
        # file_vars carries the INHERITED vocabulary only — the file's own
        # capture lands in the children, never in itself. configure paths
        # are spelled through the file's own set() constants constantly
        # (orcania's INC_DIR exactly), so the preset is the file's own
        # capture layered over the inheritance.
        preset = {}
        for key, value in (file_vars.get(cmake_file) or {}).items():
            if isinstance(value, list):
                if len(value) == 1:
                    preset[key] = value[0]
            elif isinstance(value, str):
                preset[key] = value
        try:
            own_capture = capture_cmake_variables(cmake_text, base_dir=cmake_file.parent, preset_vars=preset)
        except (ValueError, TypeError, OSError):
            own_capture = {}
        for key, value in own_capture.items():
            if isinstance(value, list):
                if len(value) == 1:
                    preset[key] = value[0]
            elif isinstance(value, str):
                preset[key] = value
        try:
            parsed = parse_cmake_configure_files(cmake_text, preset_vars=preset)
        except (ValueError, TypeError):
            continue
        pairs = parsed.get("files") or []
        captured_vars = dict(parsed.get("vars") or {})
        for key, value in preset.items():
            captured_vars.setdefault(key, value)
        def _subst_path(spell):
            # configure_file spells paths through variables constantly —
            # orcania's ${INC_DIR}/orcania-cfg.h.in is the canonical shape.
            # the capture anchors resolve absolutely; the binary-dir family
            # roots at the tree exactly like the main-tree translation,
            # because adoption writes the outputs in place of a build dir.
            def _rep(match):
                var = match.group(1)
                if var.endswith("BINARY_DIR") or var in ("PROJECT_BINARY_DIR", "CMAKE_BINARY_DIR"):
                    return str(cmake_file.parent if var == "CMAKE_CURRENT_BINARY_DIR" else dep_root)
                value = captured_vars.get(var)
                if isinstance(value, list):
                    value = value[0] if len(value) == 1 else None
                if value is None or "$" in str(value):
                    return match.group(0)
                return str(value)
            return re.sub(r"\$\{([A-Za-z0-9_+-]+)\}", _rep, spell)

        for in_spell, out_spell in pairs:
            if not in_spell or not out_spell:
                continue
            in_spell = _subst_path(in_spell)
            out_spell = _subst_path(out_spell)
            if "$" in in_spell or "$" in out_spell:
                continue
            # the parse sentinel marks tree-root-anchored outputs —
            # cmake's ${PROJECT_BINARY_DIR}/x.h lands at the root exactly
            # because adoption writes in place of a build dir.
            if out_spell.startswith("__clap_root__/"):
                out_spell = out_spell[len("__clap_root__/"):]
            if in_spell.startswith("__clap_root__/"):
                in_spell = str(dep_root) + "/" + in_spell[len("__clap_root__/"):]
            in_abs = Path(in_spell) if os.path.isabs(in_spell) else (cmake_file.parent / in_spell).resolve()
            try:
                in_rel = in_abs.relative_to(dep_root.resolve()).as_posix()
            except ValueError:
                continue
            if not (dep_root / in_rel).is_file():
                continue
            out_abs = Path(out_spell) if os.path.isabs(out_spell) else (cmake_file.parent / out_spell).resolve()
            try:
                out_rel = out_abs.relative_to(dep_root.resolve()).as_posix()
            except ValueError:
                out_rel = out_spell
            if out_rel in seen_outputs or out_rel.endswith((".cmake", ".pc")):
                continue
            seen_outputs.add(out_rel)
            # a header generated into a subdirectory is include surface the
            # tree never carries literally — jansson's jansson_config.h lands
            # in include/ exactly because cmake adds the binary include dir
            # to every compile line. adoption writes in place of the binary
            # dir, so the output's directory joins the includes.
            if out_rel.endswith((".h", ".hpp")) and "/" in out_rel:
                out_dir = out_rel.rsplit("/", 1)[0]
                if out_dir not in includes:
                    includes.append(out_dir)
            try:
                template_text = (dep_root / in_rel).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            cmakedefine_refs = set()
            for entry_line in template_text.splitlines():
                cm_match = re.match(r"^\s*#\s*cmakedefine\d*\s+([A-Za-z0-9_]+)", entry_line)
                if cm_match:
                    cmakedefine_refs.add(cm_match.group(1))
            entry_vars = sorted((set(var_pattern.findall(template_text)) | cmakedefine_refs) & set(captured_vars))
            # a value still carrying ${...} is an unresolved derivation, not
            # truth — substituting it verbatim writes the literal reference
            # into the generated header, which is worse than the honest
            # cmake-default empty.
            entry_vars = [v for v in entry_vars if "${" not in str(captured_vars[v])]
            chunk = f'[[configure]]\ninput = "{in_rel}"\noutput = "{out_rel}"'
            if entry_vars:
                var_lines = "\n".join(
                    '{} = "{}"'.format(
                        var_name,
                        str(captured_vars[var_name]).replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace('"', '\\"'),
                    )
                    for var_name in entry_vars
                )
                chunk += f"\n[configure.vars]\n{var_lines}"
            configure_chunks.append(chunk)
    configure_suffix = ""
    if configure_chunks:
        configure_suffix = "\n\n" + "\n\n".join(configure_chunks) + "\n"
    quoted = ", ".join(f'"{source}"' for source in sources)
    quoted_includes = ", ".join(f'"{item}"' for item in includes)
    toml_text = (
        "# adopted by clap as a dependency — review and pin the layout\n"
        "[project]\n"
        f'name = "{name}"\n'
        'artifact = "static"\n'
        f"sources = [{quoted}]\n"
        f"includes = [{quoted_includes}]\n"
    )
    if configure_suffix:
        toml_text = toml_text.rstrip("\n") + "\n" + configure_suffix
    try:
        (dep_root / "clap.toml").write_text(toml_text, encoding="utf-8")
    except OSError:
        return "unwritable"
    return len(sources)


def _interface_surface(dep_project, dep_root):
    """what a dependency hands its consumers. the default is the convention —
    include/ when the tree has one — because most libraries grow that shape
    on their own. a declared [interface] table REPLACES the convention guess:
    the dependency author knows the public layout better than any heuristic,
    and zero convention guesses is the frontier the dependency workflow ends
    at. includes resolve against the dependency root; defines and link
    libraries propagate verbatim."""
    if getattr(dep_project, "interface_declared", False):
        includes = [str(dep_root / entry) for entry in dep_project.interface_includes]
    else:
        # cmake extraction writes scope truth at the TARGET level: cpr's
        # interface_includes carries cpr_generated_includes because consumers
        # spell <cpr/cprver.h> against the configure output. when any library
        # target carries scope information (a list — even empty — rather than
        # the None absence marker), the union of those lists IS the consumer
        # surface; the include/-plus-root convention is the fallback for
        # manifests that never knew scopes.
        includes = []
        scoped = []
        any_scoped = False
        # single-target projects carry interface_includes on the project
        # object itself, where the empty-list default means "never declared"
        # rather than explicit-empty scope truth — reading it as scope
        # information would silence the include/ convention every flat
        # adoption depends on. only a real targets table carries the
        # None-or-list distinction honestly.
        try:
            from .project import materialize_targets as _mt_surface
            surface_targets = _mt_surface(dep_project) if dep_project.targets else []
        except Exception:
            surface_targets = []
        for surface_target in surface_targets:
            surface_iface = getattr(surface_target, "interface_includes", None)
            if surface_iface is not None:
                any_scoped = True
                for entry in surface_iface:
                    if entry not in scoped:
                        scoped.append(entry)
        if any_scoped:
            includes = [str(dep_root / entry) for entry in scoped]
        else:
            include_root = dep_root / "include"
            if include_root.is_dir():
                includes.append(str(include_root))
            # the dependency's own project-level includes are consumer
            # truth ahead of the bare root: googletest compiles against
            # googlemock/include + googletest/include, and consumers
            # spelling <gmock/gmock.h> need exactly those roots — the
            # dep root alone resolves nothing inside the subdirectories.
            for proj_entry in getattr(dep_project, "includes", None) or []:
                resolved_entry = dep_root / proj_entry
                if resolved_entry.is_dir() and str(resolved_entry) not in includes:
                    includes.append(str(resolved_entry))
            includes.append(str(dep_root))
    shadow = _install_shadow_include_root(dep_root)
    if shadow is not None and str(shadow) not in includes:
        includes.append(str(shadow))
    # a dependency's system link libraries are consumer truth in clap's
    # world regardless of cmake's PRIVATE scoping: static archives record
    # no link at all, and zig's lld does not walk a shared library's
    # DT_NEEDED chain through system search paths the way gnu ld does —
    # libcurl_shared.so carries NEEDED libssl.so.3 yet the final link
    # still fails undefined on BIO_free unless -lssl rides the line.
    # extraction writes the target-level libraries entries exactly for
    # this; interface_link remains the authored-override channel.
    dep_syslinks = []
    try:
        from .project import materialize_targets as _mt_links
        link_targets = _mt_links(dep_project) if dep_project.targets else [dep_project]
    except Exception:
        link_targets = [dep_project]
    for link_target in link_targets:
        if getattr(link_target, "artifact", "exe") not in {"static", "shared"}:
            continue
        for entry in getattr(link_target, "libraries", None) or []:
            if entry not in dep_syslinks:
                dep_syslinks.append(entry)
    merged_links = list(dep_project.interface_link) if dep_project.interface_link else dep_syslinks
    return includes, list(dep_project.interface_defines), merged_links


def _install_shadow_include_root(dep_root):
    """cmake install(FILES x.h DESTINATION include/cjson) is the tree's own
    declaration of its INSTALLED header layout — cJSON ships cJSON.h at its
    root yet consumers spell <cjson/cJSON.h> exactly because the install
    rule places it there. vendored composition has no install step, so the
    spelling resolves nowhere without help. materialize the layout as
    copies under .clap-install-shadow/ exactly as install() would flatten
    them, and hand consumers the shadow root as an additional include
    surface — the in-tree spelling keeps resolving through the real roots
    ahead of it."""
    import re as _re
    import shutil as _shutil
    shadow_root = dep_root / ".clap-install-shadow"
    try:
        cmake_files = [p for p in dep_root.rglob("CMakeLists.txt") if ".clap" not in p.parts and len(p.relative_to(dep_root).parts) <= 4]
    except OSError:
        return None
    materialized = False
    prefix_pattern = _re.compile(
        r"^(?:\$\{CMAKE_INSTALL_(?:FULL_)?INCLUDEDIR\}|\$\{CMAKE_INSTALL_PREFIX\}/\S*|include)/?"
    )
    for cmake_file in cmake_files[:24]:
        try:
            text = cmake_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in _re.finditer(r'(?is)\binstall\s*\(\s*FILES\s+([^)]+?)\s+DESTINATION\s+["\']?([^\s")\']+)', text):
            names_blob = match.group(1)
            dest = match.group(2).strip().strip('"').strip("'")
            suffix = prefix_pattern.sub("", dest)
            suffix = suffix.strip("/")
            for token in _re.findall(r"[A-Za-z0-9_+./-]+\.(?:h|hpp|hxx|hh)", names_blob):
                if token.startswith("$") or "/" in token.strip("./"):
                    # subdir spellings install into the destination wholesale
                    # exactly like bare ones — only the basename matters for
                    # the flattened layout, but the source resolution must
                    # stay relative to the rule's own directory.
                    pass
                candidate = cmake_file.parent / token
                if not candidate.is_file():
                    continue
                target_dir = shadow_root / suffix if suffix else shadow_root
                try:
                    target_dir.mkdir(parents=True, exist_ok=True)
                    target_file = target_dir / Path(token).name
                    if not target_file.is_file() or target_file.read_bytes() != candidate.read_bytes():
                        _shutil.copyfile(candidate, target_file)
                    materialized = True
                except OSError:
                    continue
    if not materialized:
        return None
    return shadow_root


def _requested_build_mode(args):
    """An explicit optimization flag overrides the current build profile."""
    if args.release:
        return "release"
    if args.debug:
        return "debug"
    profile = BUILD_PROFILES.get(getattr(args, "profile", None) or "", {})
    return next((mode for mode in ("release", "debug") if profile.get(mode)), None)


def _dependency_composition_is_cpp(project, _depth=0) -> bool:
    """cmake's linker-language truth extended across the dependency boundary:
    a C executable whose dependency archives contain C++ objects links with
    the C++ driver, because those objects reference the C++ runtime the C
    driver never pulls. the sibling-link closure covers intra-project edges;
    this walk answers the same question for path/git dependencies — czmq is a
    C library but comp-czmq still links libzmq's C++ objects, and the link
    fails with undefined std::__1 symbols under the C driver."""
    if project is None or _depth > 8:
        return False
    try:
        if getattr(project, "targets", None):
            from .project import materialize_targets as _mt

            candidates = _mt(project)
        else:
            candidates = [project]
    except Exception:
        candidates = [project]
    for candidate in candidates:
        if any(is_cpp_file(Path(str(unit))) for unit in getattr(candidate, "sources", []) or []):
            return True
    for name, entry in (getattr(project, "dependencies", None) or {}).items():
        if not isinstance(entry, dict):
            continue
        dep_root = None
        if entry.get("path"):
            dep_root = Path(entry["path"])
        elif entry.get("git"):
            cached = _git_dep_cache_path(name, entry)
            if (cached / "clap.toml").is_file():
                dep_root = cached
        if dep_root is None or not dep_root.is_dir():
            continue
        dep_project = load_project(dep_root)
        if dep_project is not None and _dependency_composition_is_cpp(dep_project, _depth + 1):
            return True
    return False


def _resolve_path_dependencies(project, args, target, dependencies=None):
    """build a project's path dependencies in place and flatten their
    archives/includes into the consuming build.

    a path dependency is another clap project next door — the monorepo and
    sibling-checkout shape real C projects actually have. nothing is vendored
    or copied: the dependency is built where it lives, incrementally, for the
    same target as the consumer, and its archive links directly. returns
    (include_dirs, archive_paths, defines, link_libraries, provided_names, error)
    where provided_names is the set of library target names the dependencies
    built — the consumer drops matching `libraries` entries because the
    archives carry those symbols. `dependencies` is the scoped table —
    test builds pass the merged production+dev view because test-only libraries
    in project form are exactly as legitimate as vendored doctest."""
    entries = []
    for name, entry in (dependencies if dependencies is not None else project.dependencies or {}).items():
        if not isinstance(entry, dict):
            continue
        if entry.get("path"):
            entries.append((name, entry))
        elif entry.get("git"):
            # git dependencies are path dependencies whose tree lives in the
            # cache: sync materializes them, the build consumes exactly the
            # same in-place semantics. unmaterialized means unsynced.
            cached = _git_dep_cache_path(name, entry)
            if not (cached / "clap.toml").is_file() and (cached / ".git").exists():
                # materialized but foreign — adopt in place the same way sync
                # would have; the cache tree is ours to write.
                adopted = _adopt_foreign_dependency(cached, name)
                if not isinstance(adopted, int):
                    return [], [], [], [], set(), (
                        f"git dependency '{name}' materialized at {cached} but has no clap.toml "
                        "and no adoptable C/C++ sources"
                    )
            if not (cached / "clap.toml").is_file():
                return [], [], [], [], set(), f"git dependency '{name}' is not materialized — run `clap sync`"
            resolved_entry = dict(entry)
            resolved_entry["resolved_path"] = str(cached)
            entries.append((name, resolved_entry))
    if not entries:
        return [], [], [], [], set(), None
    include_dirs = []
    archives = []
    defines = []
    link_libraries = []
    provided = set()
    chain = os.environ.get("CLAP_DEP_CHAIN", "")
    chain_items = [item for item in chain.split(os.pathsep) if item]
    mode = _requested_build_mode(args)
    configuration = (target, mode)
    for name, entry in entries:
        dep_root = Path(entry["resolved_path"])
        # Cached results contain transitive archive paths too. Rebuilding
        # any library in place for another profile can invalidate every
        # consumer. Detach the entire old memo, including recursive writers.
        if configuration not in _path_dep_cache:
            _path_dep_cache.clear()
            _path_dep_cache[configuration] = {}
        memo = _path_dep_cache[configuration]
        cache_key = (str(dep_root), entry.get("target"))
        if cache_key in memo:
            cached_includes, cached_archives, cached_defines, cached_links, cached_provided = memo[cache_key]
            include_dirs.extend(cached_includes)
            archives.extend(cached_archives)
            defines.extend(cached_defines)
            link_libraries.extend(cached_links)
            provided.update(cached_provided)
            continue
        if str(dep_root) in chain_items:
            here = str((project.root or Path.cwd()).resolve())
            cycle = " -> ".join([*chain_items, here, str(dep_root)])
            return [], [], [], [], set(), f"dependency cycle involving '{name}': {cycle}"
        if not dep_root.is_dir():
            return [], [], [], [], set(), f"dependency '{name}' path does not exist: {dep_root}"
        if not (dep_root / "clap.toml").is_file():
            adopted = _adopt_foreign_dependency(dep_root, name)
            if adopted is None:
                return [], [], [], [], set(), (
                    f"dependency '{name}' path has no clap.toml and no adoptable C/C++ sources: {dep_root} — "
                    "run clap init --adopt there to pin the layout by hand"
                )
            if adopted == "unwritable":
                return [], [], [], [], set(), (
                    f"dependency '{name}' path has no clap.toml and the tree is not writable: {dep_root} — "
                    "run clap init --adopt there yourself, or make the tree writable"
                )
            if not getattr(args, "json", False):
                print(
                    f"dependency '{name}' is not a clap project — adopted {adopted} sources as a static library "
                    f"(wrote {dep_root / 'clap.toml'}; review and pin the layout)",
                    file=sys.stderr,
                )
        dep_project = load_project(dep_root)
        if dep_project is None:
            return [], [], [], [], set(), f"dependency '{name}' at {dep_root} has no clap.toml"
        # pick the library target: explicit target key wins; otherwise a
        # single-target project is itself the library, and a multi-target
        # project must have exactly one library target or name it.
        dep_target_name = entry.get("target")
        lib_target_project = dep_project
        only_args = []
        if dep_project.targets:
            from .project import materialize_targets as _mt

            candidates = _mt(dep_project)
            lib_candidates = [c for c in candidates if c.artifact in {"static", "shared"}]
            if dep_target_name is not None:
                matched = [c for c in candidates if c.name == dep_target_name]
                if not matched:
                    names = ", ".join(c.name for c in candidates)
                    return [], [], [], [], set(), f"dependency '{name}' has no target named '{dep_target_name}' — declared: {names}"
                if matched[0].artifact not in {"static", "shared"}:
                    return [], [], [], [], set(), (
                        f"dependency '{name}' target '{dep_target_name}' is a {matched[0].artifact} — "
                        "only static/shared library targets can be linked as dependencies"
                    )
                chosen = matched[0]
            elif len(lib_candidates) == 1:
                chosen = lib_candidates[0]
            elif not lib_candidates:
                return [], [], [], [], set(), (
                    f"dependency '{name}' builds no library target — "
                    "path dependencies must produce a static or shared library"
                )
            else:
                # several library targets and no explicit pick: the dependency
                # composes as a whole — abseil's ninety-three libraries are the
                # canonical shape. every library target builds, every archive
                # links, and the target names answer the consumer's `libraries`
                # entries that named them. static archives pull only what the
                # link references, so the over-link costs nothing at runtime.
                chosen = None
            lib_target_project = chosen
            only_args = ["--only", chosen.name] if chosen is not None else []
        elif dep_project.artifact not in {"static", "shared"}:
            return [], [], [], [], set(), (
                f"dependency '{name}' builds a {dep_project.artifact} artifact — "
                "path dependencies must be static or shared library projects"
            )
        if lib_target_project is not None and not lib_target_project.sources:
            # an interface dependency — the header-only shape: nothing to
            # compile, everything to include. the include dirs flow exactly
            # like a built library's; no archive exists or is needed.
            dep_includes, dep_defines, dep_links = _interface_surface(dep_project, dep_root)
            transitive_includes, transitive_archives, transitive_defines, transitive_links, transitive_provided, transitive_error = _resolve_path_dependencies(
                dep_project, args, target
            )
            if transitive_error:
                return [], [], [], [], set(), transitive_error
            dep_includes.extend(transitive_includes)
            dep_defines.extend(transitive_defines)
            dep_links.extend(transitive_links)
            memo[cache_key] = (dep_includes, list(transitive_archives), dep_defines, dep_links, set(transitive_provided))
            include_dirs.extend(dep_includes)
            archives.extend(transitive_archives)
            defines.extend(dep_defines)
            link_libraries.extend(dep_links)
            provided.update(transitive_provided)
            continue
        # build the dependency in place, for the consumer's target — its own
        # incremental cache makes repeat resolution nearly free.
        argv = ["build", str(dep_root)]
        # cross-dep include wiring: a dependency whose compilation needs a
        # sibling dependency's headers (cpr spelling #include <curl/curl.h>)
        # receives every include surface resolved so far. cmake scopes this
        # through target usage-requirements; clap's dependency unit is the
        # whole archive, so the union is the honest approximation of the
        # composition — collisions across deps are loud compile errors,
        # never silent shadowing.
        for _sibling_include in include_dirs:
            argv.extend(["--include", str(_sibling_include)])
        # the dependency builds for the consumer's EFFECTIVE target — the
        # resolved triple, not the raw flags: a target table can pin the
        # cross triple with no --target anywhere on the command line, and a
        # host-architecture dependency archive is a link failure, not a
        # fallback.
        if target:
            argv.extend(["--target", target])
        # Forward the resolved mode, not a profile name: a nested --profile
        # would rename the archive and the consumer would link the wrong path.
        if mode:
            argv.append(f"--{mode}")
        if getattr(args, "offline", False):
            argv.append("--offline")
        argv.extend(only_args)
        os.environ["CLAP_DEP_CHAIN"] = os.pathsep.join([*chain_items, str((project.root or Path.cwd()).resolve())])
        # the dependency build is machinery, not the consumer's story: its
        # chatter is captured and only surfaces when the build fails. test
        # builds depend on this literally — interleaved progress lines corrupt
        # the test-result stream the parser reads.
        captured = io.StringIO()
        try:
            with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
                rc = main(argv)
        finally:
            if chain:
                os.environ["CLAP_DEP_CHAIN"] = chain
            else:
                os.environ.pop("CLAP_DEP_CHAIN", None)
        if rc != 0:
            sys.stderr.write(captured.getvalue())
            return [], [], [], [], set(), f"dependency '{name}' failed to build — its output is above"
        # locate the produced archives exactly where the dependency's own
        # layout puts them. materialized targets carry their output resolution —
        # explicit overrides included — so the override is followed rather
        # than guessed; single-target projects answer through _default_output.
        # a composed multi-library dependency resolves every library target's
        # archive; a single pick resolves exactly its own.
        if dep_project.targets:
            if lib_target_project is not None:
                resolving = [lib_target_project]
            else:
                resolving = [c for c in candidates if c.artifact in {"static", "shared"}]
        else:
            resolving = [lib_target_project]
        resolved_archives = []
        for resolved_target in resolving:
            suffix = _artifact_suffix(resolved_target.artifact, target)
            if dep_project.targets:
                archive = resolved_target.output
            else:
                archive = _default_output(
                    resolved_target.sources, None, resolved_target,
                    resolved_target.artifact, target,
                )
            # the builder appends the artifact suffix to any output that lacks
            # it — explicit overrides included — so resolution must mirror that
            # exactly, single-target and multi-target alike.
            if suffix and not archive.name.lower().endswith(suffix):
                archive = Path(str(archive) + suffix)
            if not archive.is_file():
                return [], [], [], [], set(), (
                    f"dependency '{name}' built successfully but its archive is not at {archive} — "
                    "this is a clap bug: the dependency layout resolution disagrees with the build"
                )
            resolved_archives.append(str(archive))
        dep_includes, dep_defines, dep_links = _interface_surface(dep_project, dep_root)
        dep_archives = list(resolved_archives)
        dep_provided = {c.name for c in resolving if dep_project.targets}
        # static archives do not link: a path dependency's own path
        # dependencies must flatten into the consumer or the symbols never
        # resolve. recursion is cycle-guarded by the same chain.
        transitive_includes, transitive_archives, transitive_defines, transitive_links, transitive_provided, transitive_error = _resolve_path_dependencies(
            dep_project, args, target
        )
        if transitive_error:
            return [], [], [], [], set(), transitive_error
        dep_includes.extend(transitive_includes)
        dep_defines.extend(transitive_defines)
        dep_links.extend(transitive_links)
        dep_archives.extend(transitive_archives)
        dep_provided.update(transitive_provided)
        memo[cache_key] = (dep_includes, dep_archives, dep_defines, dep_links, set(dep_provided))
        include_dirs.extend(dep_includes)
        archives.extend(dep_archives)
        defines.extend(dep_defines)
        link_libraries.extend(dep_links)
        provided.update(dep_provided)
    return include_dirs, archives, defines, link_libraries, provided, None


def _merge_object_composition(target_project, materialized_by_name, toolchain):
    """cmake object-library composition: a static target with no sources of
    its own whose link edges are sibling static targets is the extraction of
    add_library(x $<TARGET_OBJECTS:...>) — cmake physically links the object
    files into the consumer, so the honest archive contains the members of
    its composition. extraction keeps the edges as links (the compile-flag
    separation is the part that matters), and the merge here restores the
    physical composition: one archive a consumer can link exactly the way
    cmake's aggregate links. recursive because object libraries compose
    object libraries; diamond-safe because archive members pull once."""
    import tempfile as _tempfile
    output = getattr(target_project, "output", None)
    if output is None:
        return
    output = Path(output)
    if not output.suffix:
        output = Path(str(output) + ".a")
    collected = []
    seen = set()

    def visit(name):
        if name in seen:
            return
        seen.add(name)
        sibling = materialized_by_name.get(name)
        if sibling is None or getattr(sibling, "artifact", "exe") != "static":
            return
        sib_out = getattr(sibling, "output", None)
        if sib_out:
            for candidate in (Path(sib_out), Path(str(sib_out) + ".a"), Path(str(sib_out) + ".lib")):
                if candidate.is_file():
                    collected.append(candidate)
                    break
        for edge in getattr(sibling, "link", []) or []:
            visit(edge)

    for edge in getattr(target_project, "link", []) or []:
        visit(edge)
    if not collected:
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    with _tempfile.TemporaryDirectory() as tmp:
        objects = []
        for archive_index, archive in enumerate(collected):
            member_dir = Path(tmp) / f"a{archive_index}"
            member_dir.mkdir()
            extract = subprocess.run(
                [str(toolchain.compiler), "ar", "x", str(archive.resolve())],
                cwd=member_dir, capture_output=True,
            )
            if extract.returncode != 0:
                continue
            for member in sorted(member_dir.iterdir()):
                if member.suffix in (".o", ".obj"):
                    renamed = member_dir / f"{archive_index}-{member.name}"
                    member.rename(renamed)
                    objects.append(renamed)
        if not objects:
            return
        batch = 200
        for start in range(0, len(objects), batch):
            chunk = objects[start:start + batch]
            subprocess.run(
                [str(toolchain.compiler), "ar", "rcs", str(output), *[str(obj) for obj in chunk]],
                capture_output=True, check=True,
            )


def _link_shared_composition(target_project, materialized_by_name, toolchain):
    """the shared half of object composition: add_library(x SHARED
    $<TARGET_OBJECTS:...>) links the object library's units INTO the shared
    object unconditionally — archive as-needed semantics would drop every
    member (nothing references them inside the link yet), so the composition
    links with whole-archive exactly the way cmake physically places the
    objects on the link line. libzmq is the canonical tree: libzmq.so is
    empty of sources and its entire substance is the objects target.
    libraries and link flags of the composition target ride the final line
    exactly as they would in a unit-bearing link."""
    output = getattr(target_project, "output", None)
    if output is None:
        return
    output = Path(output)
    if not output.suffix:
        output = Path(str(output) + ".so")
    collected = []
    seen = set()

    def visit(name):
        if name in seen:
            return
        seen.add(name)
        sibling = materialized_by_name.get(name)
        if sibling is None or getattr(sibling, "artifact", "exe") != "static":
            return
        sib_out = getattr(sibling, "output", None)
        if sib_out:
            for candidate in (Path(sib_out), Path(str(sib_out) + ".a"), Path(str(sib_out) + ".lib")):
                if candidate.is_file():
                    collected.append(candidate)
                    break
        for edge in getattr(sibling, "link", []) or []:
            visit(edge)

    cpp_composition = False
    for edge in getattr(target_project, "link", []) or []:
        visit(edge)
    if not collected:
        return
    # the driver language follows the composition's translation units — a C++
    # object library links with the C++ driver exactly like a unit-bearing
    # target would, because the objects carry references to the C++ runtime.
    for name in seen:
        sibling = materialized_by_name.get(name)
        if sibling is None:
            continue
        for unit in getattr(sibling, "sources", []) or []:
            if str(unit).endswith((".cpp", ".cc", ".cxx", ".c++", ".C")):
                cpp_composition = True
                break
    output.parent.mkdir(parents=True, exist_ok=True)
    compiler = str(toolchain.compiler)
    driver_args = [compiler, "c++" if cpp_composition else "cc"]
    libraries = []
    for lib in getattr(target_project, "libraries", []) or []:
        libraries.append(f"-l{lib}" if not lib.startswith("-") else lib)
    for path in getattr(target_project, "library_paths", []) or []:
        libraries.append(f"-L{path}")
    link_flags = [flag for flag in (getattr(target_project, "link_flags", []) or [])]
    whole = []
    for archive in collected:
        whole.extend(["-Wl,--whole-archive", str(archive.resolve()), "-Wl,--no-whole-archive"])
    command = [
        *driver_args,
        "-shared",
        f"-Wl,-soname,{output.name}",
        *whole,
        "-o", str(output),
        *link_flags,
        *libraries,
    ]
    result = subprocess.run(command, capture_output=True)
    if result.returncode != 0:
        # fall back to the plain archive placement — some linkers in the
        # supported matrix order whole-archive flags differently, and a
        # composition that links either way is better than one that fails.
        fallback = [
            *driver_args,
            "-shared",
            f"-Wl,-soname,{output.name}",
            *[str(archive.resolve()) for archive in collected],
            "-o", str(output),
            *link_flags,
            *libraries,
        ]
        subprocess.run(fallback, capture_output=True, check=True)


class _ThreadAwareStdout:
    """stdout proxy routing writes per-thread.

    redirect_stdout is process-global: concurrent target builds that capture
    their JSON report through it stomp one another — every capture ends up in
    whichever StringIO was installed last. the parallel target scheduler
    installs this proxy once; worker threads register their own capture on
    the thread-local slot and the write path dispatches accordingly, while
    every other thread (including the main one) passes straight through.
    """

    def __init__(self, wrapped):
        self._wrapped = wrapped
        self._local = threading.local()

    def _target(self):
        capture = getattr(self._local, "capture", None)
        return capture if capture is not None else self._wrapped

    def write(self, data):
        return self._target().write(data)

    def writelines(self, lines):
        return self._target().writelines(lines)

    def flush(self):
        target = self._target()
        flush = getattr(target, "flush", None)
        if flush is not None:
            return flush()
        return None

    def __getattr__(self, name):
        return getattr(self._wrapped, name)


def _build_child(args, program_args, **kwargs):
    """Keep recursive builds from printing consecutive JSON documents."""
    if not args.json:
        return _build_or_run(args, program_args, **kwargs), None

    if (
        isinstance(sys.stdout, _ThreadAwareStdout)
        and threading.current_thread() is not threading.main_thread()
    ):
        captured = io.StringIO()
        sys.stdout._local.capture = captured
        try:
            status = _build_or_run(args, program_args, **kwargs)
        finally:
            sys.stdout._local.capture = None
    else:
        captured = io.StringIO()
        with redirect_stdout(captured):
            status = _build_or_run(args, program_args, **kwargs)
    try:
        report = json.loads(captured.getvalue())
    except json.JSONDecodeError:
        report = None
    if not isinstance(report, dict):
        return status or 1, {
            "success": False,
            "error": "child build did not return a JSON object",
            "stdout": captured.getvalue(),
        }
    return status, report


def _finish_build_group(key, reports, failures, use_json):
    prefix = "matrix build" if key == "profiles" else "multi-target build"
    if failures:
        error = f"{prefix} failed for: " + ", ".join(failures)
    if use_json:
        payload = {"success": not failures, key: reports}
        if failures:
            payload["error"] = error
        if key == "dependencies":
            payload["run"] = None  # a failed prerequisite prevented execution
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif failures:
        print(error, file=sys.stderr)
    return 1 if failures else 0


def _build_or_run(args, program_args, project_override=None, siblings=None, configure_memo=None) -> int:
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
            if getattr(args, "output", None):
                _print_error(
                    "--output names one file; omit it when building multiple --profile selections",
                    args.json,
                )
                return 2
            args.profile_matrix = True
            if getattr(args, "target", None):
                _print_error(
                    "--target cannot be combined with multiple --profile selections",
                    args.json,
                )
                return 2
            failures = []
            reports = []
            for name in profiles:
                sub_args = argparse.Namespace(**vars(args))
                sub_args.profile = name
                if not args.json:
                    print(f"=== profile {name} ===")
                result, report = _build_child(sub_args, program_args)
                if args.json:
                    reports.append({"name": name, "exit_code": result, "result": report})
                if result != 0:
                    failures.append(name)
            return _finish_build_group("profiles", reports, failures, args.json)
        args.profile = profiles[0] if profiles else None

    total_started = time.monotonic()
    timing = {}
    project_start = (
        args.files[0]
        if getattr(args, "files", None)
        else getattr(args, "directory", Path.cwd())
    )
    try:
        project = project_override or load_project(project_start) or load_project(Path.cwd())
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2

    matrix = getattr(args, "profile_matrix", False)
    if matrix and project_override is None and project and project.output:
        project = _profiled_project(project, args.profile)

    # Passing directories means "build this project tree" — positional expansion
    # must not silently drop dependency sources, or `clap run .` fails to link
    # while bare `clap run` works. Passing explicit files keeps exact control.
    positional_files = getattr(args, "files", None) or []
    files_are_all_directories = bool(positional_files) and all(Path(value).is_dir() for value in positional_files)
    if positional_files and args.action in {"build", "run"}:
        if files_are_all_directories and project is not None and (project.sources or project.targets):
            # A configured project already says what its sources are — expanding
            # the tree blindly would pull tests/ and every stray file into the
            # link (duplicate main). Bare `clap run .` must behave like `clap run`.
            positional_files = []
            args.files = []
        elif (
            files_are_all_directories
            and project is not None
            and not project.sources
            and not project.targets
            and any((Path(value).resolve() / "CMakeLists.txt").is_file() for value in positional_files)
        ):
            # the intentionally-empty manifest is adoption's honest answer
            # for a cmake tree the extraction cannot faithfully translate —
            # and sweeping the tree blindly compiles probe scaffolding
            # (openjpeg's cmake/TestWindowsFSeek.c), mbed-era adapters and
            # every harness main() into one nonsense link. the empty
            # manifest already says what the truth is: clap cmake drives
            # this tree, and the build must say so instead of guessing.
            positional_files = []
            args.files = []
        else:
            args.files = _expand_source_arguments(positional_files)
            positional_files = args.files
    if (
        project is not None
        and project.targets
        and project_override is None
        and not positional_files
        # test discovery has its own semantics — tests/ executables are
        # independent of the shipped targets, and intercepting them here would
        # demand --only for a selection that means nothing to a test run.
        and args.action in {"build", "run"}
    ):
        try:
            materialized = order_targets(materialize_targets(project))
            if matrix:
                # Rename before constructing the sibling map so link inputs
                # point at this profile's libraries, not at a previous build.
                materialized = [_profiled_project(item, args.profile) for item in materialized]
        except ProjectError as exc:
            _print_error(str(exc), args.json)
            return 2
        # zero-config-discoverable entry points that no target covers compile
        # into nothing — a silent lie, the exact thing this tool exists to kill.
        # warn loudly and name the file; the remedy is one more target entry.
        covered = set()
        for candidate in materialized:
            covered.update(candidate.sources)
        orphaned = []
        for probe in _discover_source_files(project.root):
            if probe in covered:
                continue
            try:
                if "main" in probe.stem or "int main" in probe.read_text(encoding="utf-8", errors="ignore")[:4000]:
                    orphaned.append(probe)
            except OSError:
                continue
        if orphaned and not args.json:
            print(
                "warning: entry-point sources no target covers — they compile into nothing: "
                + ", ".join(str(p.relative_to(project.root)) for p in orphaned[:4])
                + " — give them a [[targets]] entry or move them out of the source tree",
                file=sys.stderr,
            )
        by_name = {candidate.name: candidate for candidate in materialized}
        only = getattr(args, "only", None)
        if only is not None:
            matched = [candidate for candidate in materialized if candidate.name == only]
            if not matched:
                names = ", ".join(candidate.name for candidate in materialized)
                _print_error(
                    f"no target named {only!r} — this project declares: {names}",
                    args.json,
                )
                return 2
            needed = {only}
            frontier = [only]
            while frontier:
                current = frontier.pop()
                for dependency in by_name[current].link:
                    if dependency not in needed:
                        needed.add(dependency)
                        frontier.append(dependency)
            materialized = [candidate for candidate in materialized if candidate.name in needed]
        run_target = None
        if args.action in {"run", "test"}:
            exe_targets = [candidate for candidate in materialized if candidate.artifact == "exe"]
            if only is not None:
                run_target = by_name[only]
                if run_target.artifact != "exe":
                    _print_error(
                        f"nothing to {args.action} — target {only!r} builds a {run_target.artifact} artifact, not an executable",
                        args.json,
                    )
                    return 2
            elif len(exe_targets) == 1:
                # A library-plus-tool layout should not force --only on every
                # run: exactly one executable means run can only mean that one.
                run_target = exe_targets[0]
            elif len(exe_targets) > 1:
                names = ", ".join(candidate.name for candidate in exe_targets)
                _print_error(
                    f"this project builds {len(exe_targets)} executable targets ({names}) — "
                    f"pick one with `clap {args.action} --only <name>`",
                    args.json,
                )
                return 2
            else:
                _print_error(
                    f"nothing to {args.action} — no target builds an executable",
                    args.json,
                )
                return 2
        selected = run_target.name if run_target is not None else only
        if args.output and len(materialized) > 1 and not selected:
            _print_error("--output names one product; select a target with --only", args.json)
            return 2
        try:
            _check_target_outputs(materialized, args, selected)
        except ProjectError as exc:
            _print_error(str(exc), args.json)
            return 2
        if len(materialized) > 1 or run_target is not None:
            failures = []
            reports = []
            # one configuration per tree, cmake semantics exactly: probe
            # answers and outputs are shared while their inputs agree.
            # Remember only the most recent variant so switching back
            # restores the shared header for that target.
            if configure_memo is None:
                configure_memo = {}
            build_queue = [
                candidate for candidate in materialized
                if not (run_target is not None and candidate.name == run_target.name)
            ]

            def _build_target_job(target_project):
                sub_args = argparse.Namespace(**vars(args))
                if target_project.name != selected:
                    sub_args.output = None
                if run_target is not None:
                    # dependency targets are build-only even when the action is
                    # run — a library has no main() to execute.
                    sub_args.action = "build"
                if not args.json:
                    print(f"=== target {target_project.name} ===")
                result, report = _build_child(
                    sub_args, program_args, project_override=target_project,
                    siblings=by_name, configure_memo=configure_memo,
                )
                if (
                    result == 0
                    and not target_project.sources
                    and getattr(target_project, "artifact", "exe") in ("static", "shared")
                    and getattr(target_project, "link", None)
                ):
                    # object-composition extraction: the target's substance is
                    # its sibling archives. merge them physically so consumers
                    # link exactly what cmake's aggregate would have given.
                    # this belongs inside the job: a dependent target building
                    # concurrently in the parallel phase needs the merged
                    # archive to already exist when its own link runs — the
                    # topological schedule guarantees the donors finished, so
                    # merging here preserves exact serial-order semantics.
                    try:
                        from .toolchains import cached_zig as _cached_zig
                        zig_path = _cached_zig()
                        if zig_path:
                            class _MergeToolchain:
                                compiler = zig_path
                            if getattr(target_project, "artifact", "exe") == "shared":
                                _link_shared_composition(target_project, by_name, _MergeToolchain)
                            else:
                                _merge_object_composition(target_project, by_name, _MergeToolchain)
                    except Exception as composition_exc:
                        # composition is load-bearing for aggregate targets —
                        # a silent failure surfaces later as a cryptic missing
                        # artifact at final link time (wiredtiger_shared's
                        # phantom output was exactly this shape), so the
                        # diagnostic belongs in the report the consumer reads.
                        composition_error = f"{type(composition_exc).__name__}: {composition_exc}"
                        print(f"warning: {target_project.name}: composition failed: {composition_error}", file=sys.stderr)
                        if isinstance(report, dict):
                            report["composition_error"] = composition_error
                return result, report

            def _dependency_names(candidate):
                return [edge for edge in (getattr(candidate, "link", None) or []) if edge in by_name]

            job_results = {}
            # topological parallel scheduling: a target is ready exactly when
            # every sibling it links has finished — meson-scale compositions
            # are mostly independent leaf targets (gstreamer's thousands of
            # small plugins), and serializing them behind one another leaves
            # most of the machine idle for the majority of the build. workers
            # stay few enough that each target's own ninja parallelism still
            # means something: over-subscription costs less than serialization.
            parallel_workers = 1
            if len(build_queue) > 1 and not getattr(args, "serial", False):
                parallel_workers = max(2, min(4, (os.cpu_count() or 2) // 2))
            if parallel_workers > 1 and getattr(project, "checks", None):
                # probe answers feed one shared configure header; when targets
                # diverge in probe-affecting inputs (library search paths,
                # search-linked libraries) each sibling rewrites the header
                # with its own truth — a race parallel scheduling cannot win.
                # identical inputs converge on identical answers, so uniform
                # projects still build in parallel. meson-adopted trees bake
                # their probe answers at adoption time and carry no runtime
                # checks at all, which keeps the big compositions parallel.
                divergence_keys = {
                    (
                        tuple(sorted(getattr(candidate, "library_paths", None) or [])),
                        tuple(sorted(getattr(candidate, "link", None) or [])),
                    )
                    for candidate in build_queue
                }
                if len(divergence_keys) > 1:
                    parallel_workers = 1
            if parallel_workers > 1 and build_queue:
                if not isinstance(sys.stdout, _ThreadAwareStdout):
                    sys.stdout = _ThreadAwareStdout(sys.stdout)
                import concurrent.futures as _cf
                completed_names = set()
                pending = list(build_queue)
                in_flight = {}
                with _cf.ThreadPoolExecutor(max_workers=parallel_workers) as pool:
                    while pending or in_flight:
                        ready = [
                            candidate for candidate in pending
                            if all(edge in completed_names for edge in _dependency_names(candidate))
                        ]
                        if not ready and not in_flight:
                            # a link cycle or a missing-edge shape order_targets
                            # already rejects — unreachable in practice, but a
                            # defensive serial drain beats a deadlock forever.
                            ready = pending[:1]
                        for candidate in ready:
                            pending.remove(candidate)
                            in_flight[pool.submit(_build_target_job, candidate)] = candidate
                        done, _pending_futs = _cf.wait(in_flight, return_when=_cf.FIRST_COMPLETED)
                        for fut in done:
                            candidate = in_flight.pop(fut)
                            name, result, report = candidate.name, *fut.result()
                            job_results[name] = (result, report)
                            completed_names.add(name)
            else:
                for target_project in build_queue:
                    result, report = _build_target_job(target_project)
                    job_results[target_project.name] = (result, report)

            for target_project in build_queue:
                result, report = job_results[target_project.name]
                if args.json:
                    reports.append({"name": target_project.name, "exit_code": result, "result": report})
                if result != 0:
                    failures.append(target_project.name)
            if failures or run_target is None:
                if not failures:
                    _merge_target_compilation_databases(materialized, project)
                key = "dependencies" if run_target is not None else "targets"
                return _finish_build_group(key, reports, failures, args.json)
            if reports:
                # A run still exposes the executable, diagnostics and program
                # output at the top level, just as a single-file run does.
                status, report = _build_child(
                    args, program_args, project_override=run_target,
                    siblings=by_name, configure_memo=configure_memo,
                )
                report["dependencies"] = reports
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return status
        return _build_or_run(args, program_args, project_override=run_target or materialized[0], siblings=by_name, configure_memo=configure_memo)

    project_base_sources_snapshot = list(project.sources) if project else None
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
    # A status pass can hash large headers and walk archive trees. Share it
    # within this target only; the next build (including watch) must check again.
    include_dev = args.action == "test"
    scoped_dependencies = _active_dependencies(project, include_dev) if project is not None else {}
    statuses = None
    if (not positional_files or files_are_all_directories) and any(
        dep.get("sources") for dep in scoped_dependencies.values()
    ):
        statuses = _dependency_status(project, include_dev)
        dependency_sources, dependency_source_problems = _dependency_source_paths(
            project, include_dev=include_dev, target=target, statuses=statuses
        )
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
                    if not sources and not (project is not None and project.targets):
                        print(
                            f"No project sources found — running the tests in {tests_dir} as independent executables",
                            file=sys.stderr,
                        )
                    elif project is not None and project.targets and not sources:
                        print(
                            f"Running the tests in {tests_dir} linked against the targets' code",
                            file=sys.stderr,
                        )
                    else:
                        print(
                            f"Running the tests in {tests_dir} as independent executables",
                            file=sys.stderr,
                        )
                return _run_multiple_direct_tests(args, program_args, discovered_tests)
    if not sources and project is not None and project.artifact in ("static", "shared") and getattr(project, "link", None):
        # object-composition target: the extraction of cmake's
        # add_library(x $<TARGET_OBJECTS:...>) shape — no translation units
        # of its own, the substance arrives when the group merge assembles
        # the archive out of the composition members (static) or links them
        # into the shared object (shared). a successful no-op here is exactly
        # cmake's own ordering: object libraries build first, the aggregate
        # "builds" trivially once they exist.
        if args.json:
            print(json.dumps({"success": True, "composition": True}, ensure_ascii=False, indent=2))
        elif not args.json:
            print(f"Composition target {project.name} — members assemble from linked archives")
        return 0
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
        if project is not None and (project.root / "CMakeLists.txt").is_file():
            hint += " This tree carries a CMakeLists.txt the extraction could not faithfully translate — `clap cmake` drives it with the real cmake."
        _print_error(
            "No source files. Pass files, define project.sources in clap.toml, "
            "or use one unambiguous main.c/main.cpp-style file in the project root or src/."
            + hint,
            args.json,
        )
        return 2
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
        if not positional_files and project.sources:
            # the override may append platform-specific sources — real projects
            # select units per platform (subprocess-posix.cc next to
            # subprocess-win32.cc, the shape ninja's tree keeps) — so the build
            # list must be re-derived after the merge, not captured before it.
            # positional files keep exact control by contract and never merge.
            base_project_sources = list(project_base_sources_snapshot) if project_base_sources_snapshot is not None else []
            if list(project.sources) != base_project_sources:
                # swap exactly the project-source slice, preserving dependency
                # units merged in between: overrides can remove as well as add
                # (per-platform exclude_sources subtracts win32 units a glob
                # adoption picked up), and testing membership only for additions
                # misses every removal — the win32 object compiled into posix
                # builds in exactly that shape.
                sources = [
                    source for source in sources if source not in base_project_sources
                ] + [source for source in project.sources]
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
    if profile_name and not args.output and not (project and project.output):
        output = output.with_name(f"{output.stem}-{profile_name}{output.suffix}")
    cpp = any(is_cpp_file(path) for path in sources)
    if not cpp and project is not None and project.link and siblings:
        # cmake's linker-language truth: the driver is the highest-preference
        # language among the target's own sources AND every static library it
        # links — a C executable linking a C++ archive links with the C++
        # driver, because the archive's objects reference the C++ runtime
        # the C driver never pulls. edlib's helloWorld.c → edlib.cpp shape
        # is exactly this, and real cmake links it with CXX.
        closure_seen = set()

        def _cpp_closure(root):
            for dep in getattr(siblings.get(root), "link", []) or []:
                if dep not in closure_seen:
                    closure_seen.add(dep)
                    _cpp_closure(dep)

        link_roots = []
        for dependency in project.link:
            if dependency not in closure_seen:
                closure_seen.add(dependency)
                link_roots.append(dependency)
            _cpp_closure(dependency)
        for dep_name in closure_seen:
            sibling = siblings.get(dep_name)
            if sibling is None:
                continue
            if any(is_cpp_file(Path(str(unit))) for unit in getattr(sibling, "sources", []) or []):
                cpp = True
                break
    if not cpp and project is not None and getattr(project, "dependencies", None):
        # the same linker-language truth across the dependency boundary: the
        # sibling closure cannot see path/git dependencies, but their archives
        # link exactly like sibling ones. comp-czmq is the anatomy — main.c is
        # C, czmq is C, yet the link references libzmq's C++ objects and the C
        # driver leaves every std::__1 symbol undefined.
        if _dependency_composition_is_cpp(project):
            cpp = True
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
    sibling_shared_artifacts = []
    deferred_sibling_includes = []
    if project is not None and project.link and siblings:
        # inter-target links resolve to direct archive paths — never -l search:
        # the library naming convention differs per target platform (libcore.a
        # vs core.lib) and only the exact path the sibling build produced is
        # always correct. archives belong after the object files, which is
        # exactly where link flags already go.
        # static archives do not link — when the sibling the target links
        # itself links another sibling, the consumer needs that archive too.
        # the closure walks transitive edges depth-first so dependents always
        # precede their dependencies on the link line, which is the order
        # static archive resolution requires (snappy's tool → test_support →
        # snappy chain is exactly this shape).
        ordered_dependencies = []
        ordered_seen = set()

        def ordered_closure(root):
            # depth-first post-order: dependencies land on the link line
            # before the archives that need them — the order static archive
            # resolution requires.
            root_sibling = siblings.get(root)
            root_is_shared = root_sibling is not None and getattr(root_sibling, "artifact", None) in ("shared",)
            for dep in getattr(root_sibling, "link", []) or []:
                if dep in ordered_seen:
                    continue
                dep_sibling = siblings.get(dep)
                dep_is_static = dep_sibling is not None and getattr(dep_sibling, "artifact", None) == "static"
                if root_is_shared and dep_is_static:
                    # meson/cmake absorption truth: a static archive linked
                    # into a shared library is consumed WHOLE into the shared
                    # object — its objects become part of the .so and the
                    # dependency edge terminates there. propagating the
                    # archive past the shared boundary puts it on consumer
                    # link lines where its internal cross-references resolve
                    # against symbols the .so keeps hidden (fontconfig's
                    # patternlib internal IA__Fc* anatomy exactly).
                    continue
                ordered_closure(dep)
            if root not in ordered_seen:
                ordered_seen.add(root)
                ordered_dependencies.append(root)

        for dependency in project.link:
            ordered_closure(dependency)

        for dependency in ordered_dependencies:
            sibling = siblings.get(dependency)
            if sibling is None or sibling.output is None:
                continue
            dep_suffix = _artifact_suffix(sibling.artifact, target)
            dep_path = sibling.output
            if dep_suffix and not dep_path.name.lower().endswith(dep_suffix):
                dep_path = Path(str(dep_path) + dep_suffix)
            link_flags.append(str(dep_path))
            if dep_suffix in (".so", ".dylib") or dep_path.name.lower().endswith((".so", ".dylib")) or ".so." in dep_path.name:
                sibling_shared_artifacts.append(str(dep_path))
            # linking a library means including its headers — the consumer's
            # compile cannot guess where the sibling keeps them, and "it built
            # on linux because the shell happened to add cwd" is exactly the
            # kind of accidental truth this tool exists to kill. the sibling's
            # declared includes flow into the compile, the same contract
            # path-dependencies already keep.
            # cmake's scope truth: a PRIVATE include never crosses the link
            # edge — only the interface surface propagates. manifests that
            # carry interface_includes (cmake extraction writes exactly that
            # split) propagate it alone; legacy manifests without the key
            # keep the historical everything-propagates contract.
            sibling_interface = getattr(sibling, "interface_includes", None)
            propagated_includes = sibling_interface if sibling_interface is not None else (getattr(sibling, "includes", []) or [])
            # cmake compile-line truth: the consumer's own include dirs precede
            # the usage-requirements crossing the link edge. deferring the
            # append keeps that order — a sibling's config.h must never shadow
            # the consumer's own (gstreamer's core config.h was winning over
            # gst-plugins-base units inside their own compilation).
            for sibling_include in propagated_includes:
                # the sibling's manifest entries are tree-relative exactly like
                # the consumer's own — passing them verbatim hands zig a path
                # it resolves against the process cwd, which is whatever
                # directory the user invoked from. wave-138 made this load-
                # bearing: whole-archive donors joined the link closure, and
                # glib-2.0 compiles only because its donor libcharset's
                # private include reaches the compile line.
                sibling_include_text = str(sibling_include)
                rooted_sibling_include = (
                    sibling_include_text
                    if Path(sibling_include_text).is_absolute()
                    else str((Path(project.root) / sibling_include_text).resolve())
                )
                flag = include_flag(toolchain, rooted_sibling_include)
                if flag not in flags and flag not in deferred_sibling_includes:
                    deferred_sibling_includes.append(flag)
            # system libraries propagate exactly like the archives do: lld
            # validates transitive shared-library symbols at executable link
            # time, so libpng's z must reach every consumer of png_shared —
            # the DT_NEEDED entry alone does not satisfy the linker.
            for sibling_library in getattr(sibling, "libraries", []) or []:
                bare_sibling = _platform_library_name(sibling_library, _target_platform(target))
                if bare_sibling is None:
                    continue
                lib_flag = library_flag(toolchain, bare_sibling)
                if lib_flag not in link_flags:
                    link_flags.append(lib_flag)
    dep_shared_artifacts = list(sibling_shared_artifacts)
    if sibling_shared_artifacts and any(
        not artifact.lower().endswith(".dll") for artifact in sibling_shared_artifacts
    ):
        # the same relocatable-runtime contract as path dependencies, applied
        # to inter-target links: consumer and sibling both land in bin/, so
        # $ORIGIN (@loader_path on macos) finds the shared library no matter
        # where the tree moves or what cwd the binary is launched from.
        rpath_flag = (
            "-Wl,-rpath,@loader_path"
            if _target_platform(target) == "macos"
            else "-Wl,-rpath,$ORIGIN"
        )
        if rpath_flag not in link_flags and not _windows_for_target(target):
            link_flags.append(rpath_flag)
    dep_provided = set()
    if project is not None and any(
        isinstance(entry, dict) and (entry.get("path") or entry.get("git"))
        for entry in (scoped_dependencies or {}).values()
    ):
        # Resolving a path or git dependency may adopt it and create clap.toml.
        # Do not let a pre-adoption status survive into flag resolution.
        statuses = None
        dep_includes, dep_archives, dep_defines, dep_links, dep_provided, dep_error = _resolve_path_dependencies(project, args, target, dependencies=scoped_dependencies)
        if dep_error is not None:
            _print_error(dep_error, args.json)
            return 2
        for dep_include in dep_includes:
            flags.append(include_flag(toolchain, dep_include))
        for dep_define in dep_defines:
            flag = define_flag(toolchain, dep_define)
            if flag not in flags:
                flags.append(flag)
        for dep_link in dep_links:
            flag = library_flag(toolchain, dep_link)
            if flag not in link_flags:
                link_flags.append(flag)
        for dep_archive in dep_archives:
            if dep_archive not in link_flags:
                link_flags.append(dep_archive)
        if dep_provided:
            # a sibling target's propagated libraries entries can spell the
            # dependency's own target names — mosquitto_pub links
            # libmosquitto.a whose libraries carry "cjson", and the sibling
            # propagation emitted -lcjson before the dependency resolution
            # ran. the archive already links; the -l spelling sends the
            # linker hunting a system library nothing installed. the
            # project.libraries loop filters its own entries above; the
            # sibling channel predates resolution, so the sweep is the
            # honest single point: once the dependency answers the name,
            # every -l spelling of it leaves the link line.
            provided_flags = {library_flag(toolchain, name) for name in dep_provided}
            provided_flags.update(
                library_flag(toolchain, bare)
                for name in dep_provided
                for bare in [_platform_library_name(name, _target_platform(target))]
                if bare is not None
            )
            link_flags[:] = [flag for flag in link_flags if flag not in provided_flags]
        dep_shared_artifacts.extend(
            archive for archive in dep_archives
            if archive.lower().endswith((".dll", ".so", ".dylib"))
            or ".so." in archive
        )
        if any(not archive.lower().endswith(".dll") for archive in dep_shared_artifacts):
            # ELF full-path NEEDED only works while the tree never moves —
            # a dist'd binary moves machines. $ORIGIN rpath plus a copy of
            # the shared library beside the executable is the relocatable
            # answer every linux distribution of bundled libraries uses.
            rpath_flag = (
                "-Wl,-rpath,@loader_path"
                if _target_platform(target) == "macos"
                else "-Wl,-rpath,$ORIGIN"
            )
            if rpath_flag not in link_flags and not _windows_for_target(target):
                link_flags.append(rpath_flag)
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
    mode = _requested_build_mode(args)
    release_requested = mode == "release"
    debug_requested = mode == "debug"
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
        dialect_leniency_flags = []
        if project is not None and project.adopted_with:
            # Adopted trees are written against their own toolchain dialect:
            # the cmake/autotools ecosystem assumes gcc semantics, where
            # incompatible function-pointer assignments (libjpeg-turbo's
            # multi-precision simd dispatch) and loose pointer conversions
            # are warnings. clang 16+ (the bundled zig cc) promotes them to
            # hard errors by default, which no upstream CI ever agreed to.
            # The tree carries upstream's own warning posture — leniency
            # here is fidelity, not laxness, and it never applies to
            # user-authored projects.
            # implicit function declarations are the same contract breach:
            # kubazip's zip.c calls ftruncate/unlink/symlink with unistd.h
            # gated behind a feature macro the upstream build never actually
            # defines — every gcc build in history implicit-declared them
            # and linked fine, and clang 16+ hard-errors the unit. the
            # leniency is upstream-fidelity exactly like the pointer set.
            dialect_leniency_flags = [
                "-Wno-incompatible-function-pointer-types",
                "-Wno-incompatible-pointer-types",
                "-Wno-int-conversion",
                "-Wno-implicit-function-declaration",
                # tentative definitions are the pre-C99 commons contract:
                # a header spelling `int x;` without extern produces one
                # tentative definition per translation unit, and gcc before
                # version 10 merged them all into a single common symbol —
                # the exact linker behavior every autotools-era tree was
                # written against (twemcache's nbyte_primary/nbyte_old).
                # clang since 11 and gcc since 10 both default fno-common,
                # turning upstream's own era into duplicate-symbol errors.
                "-fcommon",
            ]
            flags.extend(dialect_leniency_flags)
        if release_enabled:
            flags.extend(["-O2", "-DNDEBUG"])
        if debug_enabled:
            flags.append("-g")

    lto_mode = getattr(args, "lto", None) or (project.lto if project else None)
    if lto_mode and toolchain.name == "zig" and _target_platform(target) in {"windows", "macos"}:
        # upstream zig limitations, verified directly against the bundled
        # toolchain: windows targets lose compiler-rt symbols under LTO
        # resolution (lld-link undefined frexpl/lrintl even for an empty main),
        # macos targets do not link through lld at all ("LTO requires using
        # LLD"). ELF and wasm targets work — the guard is exactly that shape,
        # and the error names the boundary instead of the linker dumping forty
        # undefined symbols that say nothing about the real cause.
        _print_error(
            f"lto is unsupported for {_target_platform(target)} targets with the bundled zig toolchain — "
            "upstream zig resolves compiler-rt incorrectly under LTO there; ELF and wasm targets work",
            args.json,
        )
        return 2
    if lto_mode:
        if toolchain.name == "msvc":
            flags.append("/GL")
            link_flags.append("/LTCG")
        elif toolchain.name == "gcc":
            # gcc has no thin mode — its -flto is jobserver-aware whole-program
            # optimization; both spellings map onto it rather than failing a
            # valid build over a dialect difference.
            flags.append("-flto")
            link_flags.append("-flto")
        else:
            flags.append("-flto=thin" if lto_mode == "thin" else "-flto")
            link_flags.append("-flto=thin" if lto_mode == "thin" else "-flto")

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
        # configured outputs write into the tree root, and consumers spell
        # them with their directory prefix — libcbor's configuration.h is
        # generated to cbor/configuration.h exactly because every common.h
        # include spells it "cbor/configuration.h". cmake's truth is the
        # binary directory itself on the include path; the tree-rooted output
        # layout makes the project root that anchor, and it must reach the
        # compile line or every configured consumer fails its first include.
        if any(
            Path(entry.get("output", "")).parent.as_posix() not in ("", ".")
            for entry in (project.configure or [])
        ):
            root_flag = include_flag(toolchain, str(project.root.resolve()))
            if root_flag not in flags:
                flags.append(root_flag)
        if statuses is None:
            statuses = _dependency_status(project, include_dev) if scoped_dependencies else []
        if scoped_dependencies:
            dependency_includes, dependency_problems = _dependency_include_paths(
                project, include_dev=include_dev, statuses=statuses
            )
            if dependency_problems:
                _print_error("; ".join(dependency_problems), args.json)
                return 2
            for dependency_include in dependency_includes:
                flags.append(include_flag(toolchain, dependency_include))
        for deferred_flag in deferred_sibling_includes:
            if deferred_flag not in flags:
                flags.append(deferred_flag)
        for definition in project.defines:
            flags.append(define_flag(toolchain, definition))
        for definition in _dependency_defines(project, target, include_dev=include_dev, statuses=statuses):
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
            if library in dep_provided:
                # a path/git dependency builds this target and its archive
                # already links — the cmake target reference was never a
                # system library, and emitting -l for it sends the linker
                # hunting a library nothing installed.
                continue
            bare = _platform_library_name(library, _target_platform(target))
            if bare is not None:
                link_flags.append(library_flag(toolchain, bare))
        for dependency_library in _dependency_link_libraries(project, target, include_dev=include_dev, statuses=statuses):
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

    generated_outputs = (
        {entry["output"] for entry in project.generate} if project and project.generate else set()
    )
    if project and getattr(project, "configure", None):
        # configure_file outputs are generated exactly like codegen outputs —
        # the materialization runs a few lines below inside the same build,
        # so a target source spelled through the binary-dir anchor
        # (pcre2's ${PROJECT_BINARY_DIR}/src/pcre2_chartables.c) is present
        # by compile time by construction.
        for _conf_entry in project.configure:
            if isinstance(_conf_entry, dict) and _conf_entry.get("output"):
                _conf_out = Path(_conf_entry["output"])
                if not _conf_out.is_absolute() and project.root is not None:
                    _conf_out = Path(project.root) / _conf_out
                generated_outputs.add(_conf_out.resolve())
    missing_sources = [
        str(path)
        for path in sources
        if not Path(path).is_file() and Path(path).resolve() not in generated_outputs
    ]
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

    timing_log = None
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
        resolved_pch = _pch_path(args, project)
        if project and (project.configure or project.checks) and not getattr(args, "dry_run", False):
            # configure-time feature detection runs before the build: compile-only
            # probes against the TARGET toolchain answer what the platform provides,
            # results cache keyed by content+compiler+flags so no-op builds pay
            # nothing, and template substitution writes config headers with restat
            # semantics — unchanged output does not re-stamp, so downstream compile
            # edges keyed on mtime correctly stay asleep.
            from .builder import normalize_search_path_flags
            from .configure import run_checks, run_configure
            probe_cpp = False
            compiler_command = _base_command(toolchain, probe_cpp, target)
            object_dir_for_cache = (project.root / ".clap-ninja") if project.root else Path(".clap-ninja")
            # Search the same directories as the final link, but never
            # import its libraries: that would bias the probe itself.
            library_flags = [
                flag for flag in normalize_search_path_flags(link_flags, Path.cwd())
                if flag.startswith("-L") and len(flag) > 2
            ]
            probe_meta: dict = {}
            memo_key = str(project.root.resolve()) if project.root else "."
            signature = (tuple(compiler_command), tuple(flags), tuple(library_flags))
            cached = configure_memo.get(memo_key) if configure_memo is not None else None
            if cached and cached[0] == signature:
                _, check_values, probe_meta = cached
                configure_already_written = True
            else:
                # probes answer questions about the toolchain, not about the
                # source dialect: -Wno-implicit-function-declaration leniency
                # would convict undeclared functions into existence (expat's
                # arc4random_buf under zig glibc) and contradict the strict
                # answers the adoption scan already recorded — units and
                # defines must read one consistent truth.
                # feature-test defines (-D_XOPEN_SOURCE, -D_GNU_SOURCE family)
                # belong to the compile line, never the probe line: cmake
                # truth compiles probes against CMAKE_REQUIRED_FLAGS alone,
                # which is why upstream answers measure the default header-
                # exposure environment. libarchive's struct tm probes are the
                # canonical disproof — under strict -D_XOPEN_SOURCE=500 glibc
                # exposes __tm_gmtoff instead of tm_gmtoff, the probe answered
                # for the strict world, and the units (compiling with the
                # generated config.h's _GNU_SOURCE) live in the default one:
                # both answers inverted, iso9660 uncompilable. ABI-affecting
                # defines like -D_FILE_OFFSET_BITS stay — they change what the
                # type is, not what the header exposes.
                import re as _re_ftm
                _feature_test_define = _re_ftm.compile(
                    r"^-D(__EXTENSIONS__|_ATFILE_SOURCE|_BSD_SOURCE|_DARWIN_C_SOURCE|_DEFAULT_SOURCE|_GNU_SOURCE|_POSIX_C_SOURCE|_POSIX_SOURCE|_SVID_SOURCE|_XOPEN_SOURCE)(=\S*)?$"
                )
                probe_flags = [f for f in flags if f not in dialect_leniency_flags and not _feature_test_define.match(f)]
                check_values = run_checks(
                    project.checks,
                    compiler_command,
                    probe_flags,
                    object_dir_for_cache / "configure-cache.json",
                    target=target,
                    probe_meta=probe_meta,
                    library_flags=library_flags,
                ) if project.checks else {}
                if configure_memo is not None:
                    configure_memo[memo_key] = signature, check_values, probe_meta
                configure_already_written = False
            # Every sibling needs the same link decision, not just the
            # boolean answer. A search selects one library, or none for libc.
            for check in project.checks:
                link_libs = check.get("link") or []
                if not link_libs or str(check_values.get(check["var"], "0")) not in {"1", "true", "yes", "on"}:
                    continue
                if check.get("search"):
                    index = probe_meta.get(check["var"], {}).get("chain") or 0
                    needed = [link_libs[index - 1]] if 0 < index <= len(link_libs) else []
                else:
                    needed = link_libs
                for lib in needed:
                    flag = f"-l{lib}"
                    if flag not in link_flags:
                        link_flags.append(flag)
            written = run_configure(project.configure, check_values, project.root) if project.configure and not configure_already_written else []
            if written and not args.json:
                for path in written:
                    print(f"configured {path.relative_to(project.root)}")
            # the @DEFS@ output shape: checks marked define = true emit their
            # result straight onto the compile line instead of into a header —
            # the tree never includes a config.h because it never had one
            # (tmux is the canonical project). absent probes emit nothing, the
            # autoconf semantic exactly: undefined means no.
            for check in project.checks:
                if not check.get("define"):
                    continue
                probe_answer = str(check_values.get(check["var"], "0"))
                if check["kind"] == "type_size":
                    # value probes emit the answer itself — SIZEOF_SIZE_T=8,
                    # not mere presence: the consumer tests the width.
                    if probe_answer in {"0", ""}:
                        continue
                    flag = define_flag(toolchain, f'{check["var"]}={probe_answer}')
                else:
                    if probe_answer not in {"1", "true", "yes", "on"}:
                        continue
                    flag = define_flag(toolchain, check["var"])
                if flag not in flags:
                    flags.append(flag)
        # probe-conditional sources — the AC_REPLACE_FUNCS shape automated:
        # a compat unit whose per-file entry names `unless = "HAVE_X"` drops
        # out when the platform probe answers yes, exactly the conditional
        # compilation upstream wires through makefile substitution. `if`
        # inverts the sense. a unit naming a probe no check declares falls
        # loud — a typo must not silently compile the fallback forever. the
        # filter runs outside the configure guard: conditionals may be the
        # project's only probe consumers.
        if project and project.per_file and any(
            (e.get("if") or e.get("unless")) for e in project.per_file.values()
        ):
            probe_var_names = {c["var"] for c in project.checks}
            try:
                values = check_values
            except (NameError, UnboundLocalError):
                values = {}
            kept = []
            dropped = []
            for src in sources:
                rel = str(src)
                try:
                    if Path(src).is_absolute():
                        rel = str(Path(src).relative_to(project.root))
                except ValueError:
                    pass
                rel = PurePosixPath(rel).as_posix()
                entry = project.per_file.get(rel)
                cond_var = None
                sense = None
                if entry:
                    if entry.get("unless"):
                        cond_var, sense = entry["unless"], "unless"
                    elif entry.get("if"):
                        cond_var, sense = entry["if"], "if"
                if cond_var is None:
                    kept.append(src)
                    continue
                if cond_var not in probe_var_names:
                    raise ProjectError(
                        f"per-file.{rel}.{sense} names probe {cond_var} but no [[check]] declares it"
                    )
                probe_true = str(values.get(cond_var, "0")) in {"1", "true", "yes", "on"}
                include = (not probe_true) if sense == "unless" else probe_true
                if include:
                    kept.append(src)
                else:
                    dropped.append(rel)
            if dropped and not args.json:
                print(f"probe-conditional: dropped {len(dropped)} compat unit(s) the platform provides")
            sources[:] = kept
        # optional features — the AC_ARG_ENABLE shape: units gated with
        # per-file feature = compile only when the feature is enabled, and
        # every enabled feature rides the compile line as ENABLE_<NAME>
        # because that is the preprocessor contract autoconf trees write
        # their #ifdefs against. unknown feature names fail loud — a typo
        # must never read as "feature absent".
        requested_features = []
        raw_features = getattr(args, "features", "") or ""
        if raw_features.strip():
            requested_features = [f.strip() for f in raw_features.split(",") if f.strip()]
        declared = set(project.features) if project and getattr(project, "features", None) else set()
        unknown = [f for f in requested_features if f not in declared]
        if unknown:
            raise ProjectError(
                "--features names undeclared feature(s): " + ", ".join(unknown)
                + (" — declared: " + ", ".join(sorted(declared)) if declared else " — the project declares no [features]")
            )
        if project and project.per_file and any(
            e.get("feature") for e in project.per_file.values()
        ):
            enabled = set(requested_features)
            # a feature whose table value is non-empty is default-enabled —
            # adoption writes ["default"] only when the autoconf != xno idiom
            # proves the upstream default statically, and the review edit
            # stays one line either direction.
            for feature_name in getattr(project, "feature_defaults", {}) or {}:
                enabled.add(feature_name)
            kept = []
            dropped_features = []
            for src in sources:
                rel = str(src)
                try:
                    if Path(src).is_absolute():
                        rel = str(Path(src).relative_to(project.root))
                except ValueError:
                    pass
                rel = PurePosixPath(rel).as_posix()
                entry = project.per_file.get(rel)
                gate = entry.get("feature") if entry else None
                if gate is None or gate in enabled:
                    kept.append(src)
                else:
                    dropped_features.append(rel)
            if dropped_features and not args.json:
                print(f"features: {len(dropped_features)} unit(s) gated off (enable with --features)")
            sources[:] = kept
        default_enabled_features = sorted((getattr(project, "feature_defaults", {}) or {}).keys())
        for feature in set(requested_features) | set(default_enabled_features):
            define = "ENABLE_" + feature.upper().replace("-", "_")
            flag = define_flag(toolchain, define)
            if flag not in flags:
                flags.append(flag)
        build_tag = project.name if project_override is not None else None
        if getattr(args, "timing", False) and ninja_setting is not False and not getattr(args, "dry_run", False):
            timing_log = ninja_build_dir(output.resolve(), build_tag) / ".ninja_log"
            before_log = _read_ninja_log(timing_log)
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
                build_tag=build_tag,
                generate=project.generate if project else None,
                unity=_unity_batch_size(args, project),
                per_file_flags=_per_file_flags(project),
                pch=resolved_pch,
                cpp_override=cpp,
            )
    timing["compile"] = round(time.monotonic() - compile_started, 6)
    timing_steps = []
    if timing_log is not None and result.output:
        timing_steps = _ninja_timing_steps(result.output, sources, artifact, timing_log, before_log)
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
        # project-context builds always feed clangd: the database is already
        # computed for the build itself, and an editor that needs a flag
        # before it understands the project is not zero-setup.
        or project is not None
    )
    if result.success and dep_shared_artifacts and result.output:
        # windows has no full-path NEEDED mechanism the way ELF records one:
        # the loader searches beside the executable and in PATH, so a shared
        # dependency must travel to the binary or the binary cannot start.
        # and even where full-path NEEDED exists it only works while the tree
        # never moves — a dist'd binary moves machines. copying beside the
        # executable plus $ORIGIN rpath is the relocatable answer.
        output_path = Path(result.output)
        for shared_artifact in dep_shared_artifacts:
            source = Path(shared_artifact)
            destination = output_path.parent / source.name
            try:
                if source.is_file() and source.resolve() != destination.resolve():
                    shutil.copy2(source, destination)
            except OSError:
                pass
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
                destination=getattr(args, "compile_commands_output", None)
                or (
                    output.parent / f"compile_commands-{project.name}.json"
                    if project_override is not None and project is not None
                    # single-target project builds write the canonical database
                    # clangd reads — at the project root regardless of where
                    # the artifact itself is directed.
                    else (project.root / "compile_commands.json" if project is not None else None)
                ),
                pch=_pch_path(args, project),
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
        # the same -k contract the native runner honors — filtering is a
        # workflow feature, not a per-backend accident.
        test_files = _filter_test_files(test_files, getattr(args, "test_filter", None))
        browser = _find_headless_browser()
        if not test_files:
            if getattr(args, "test_filter", None):
                _print_error(
                    f"no test files match -k {args.test_filter!r} — the filter matched none of the discovered browser test files",
                    args.json,
                )
            else:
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
                    if not (passed or failed or harness_errors):
                        harness_errors.append("NO_TESTS")
                    result.success = test_success and not failed and not harness_errors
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
                    cases = _browser_test_cases(passed, failed, harness_errors, test_logs)
                    junit_path = None
                    if getattr(args, "junit_xml", None):
                        try:
                            junit_path = str(_write_junit_xml_cases(args.junit_xml, cases))
                        except OSError as exc:
                            result.success = False
                            result.error = f"JUnit XML generation failed: {exc}"
                            if not args.json:
                                print(result.error, file=sys.stderr)
                    if not args.json and not getattr(args, "junit_xml", None):
                        for ln in test_lines:
                            print(ln)
                            name = ln[5:] if ln.startswith("PASS ") else ln.rsplit(" ", 1)[-1]
                            log = test_logs.get(name)
                            if log:
                                for log_line in log.rstrip().splitlines():
                                    print(f"  {log_line}")
                        print(f"{len(passed)}/{len(cases)} browser tests passed")
                    # Browser tests are complete; skip native execution.
                    if args.json:
                        print(json.dumps({
                            "action": "test",
                            "success": result.success,
                            "total": len(cases),
                            "passed": len(passed),
                            "failed": len(cases) - len(passed),
                            "tests": cases,
                            "browser_tests": run_result["browser_tests"],
                            "junit_xml": junit_path,
                            "error": result.error,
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
            if compile_commands_path and (
                args.compile_commands or getattr(args, "compile_commands_output", None)
            ):
                # default-on project databases are a byproduct like object
                # files — silent. the confirmation is earned when the user
                # asked for the database explicitly.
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
    ".c", ".cc", ".cpp", ".cxx", ".c++",
    ".h", ".hh", ".hpp", ".hxx", ".h++", ".cmake",
}
_WATCH_SKIP_DIRS = {
    ".git", ".svn", ".hg", "build", ".clap", "node_modules", "__pycache__", "CMakeFiles",
}
_WATCH_BUILD_PREFIXES = ("build-", "build_", "cmake-build-", ".clap-ninja", ".clap-unity")


def _watch_tree(root, visited, excluded, *, dependency=False):
    # Prune output directories before descent. Names above the selected root
    # and filenames such as builder.c or build.h are never directory filters.
    if root in visited:
        return
    for directory, children, names in os.walk(root):
        directory = Path(directory)
        visited.add(directory)
        children[:] = [
            name for name in children
            if name not in _WATCH_SKIP_DIRS and not name.startswith(_WATCH_BUILD_PREFIXES)
            and not (dependency and name == "bin")
            and directory / name not in excluded
        ]
        for name in names:
            if (
                name in {"CMakeLists.txt", "clap.toml", "clap.lock.json"}
                or os.path.splitext(name)[1].lower() in _WATCH_SOURCE_EXTENSIONS
            ):
                path = directory / name
                if path.is_file():
                    yield path


def _watch_project(root, watched):
    try:
        return load_project(root)
    except (OSError, ProjectError, SystemExit):
        # The child reports the error. Keep watching while a save is in
        # progress so fixing a partial manifest can restart the build.
        from .project import find_config

        manifest = find_config(root)
        if manifest is not None:
            watched.add(manifest)
        return None


def _watch_candidates(args, visited=None) -> set:
    """Collect source inputs from the selected projects and local dependencies."""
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

    watched = set()
    generated = set()
    dependency_roots = set()

    def collect(project, include_dev=False):
        watched.add(project.config_path)
        for entry in project.generate:
            watched.update(entry["inputs"])
            generated.add(entry["output"])
        for entry in project.configure:
            watched.add((project.root / entry["input"]).resolve())
            generated.add((project.root / entry["output"]).resolve())
        for name, entry in _active_dependencies(project, include_dev).items():
            if entry.get("path") and entry.get("resolved_path"):
                dep_root = Path(entry["resolved_path"])
            elif entry.get("git"):
                dep_root = _git_dep_cache_path(name, entry)
            else:
                continue
            if dep_root in dependency_roots or not dep_root.is_dir():
                continue
            dependency_roots.add(dep_root)
            if (dep_root / "clap.toml").is_file():
                nested = _watch_project(dep_root, watched)
                if nested is not None:
                    collect(nested)

    excluded = set()
    build_dir = getattr(args, "build_dir", None)
    for root in sorted(roots):
        if build_dir is not None and _cmake_project_path(root):
            # CMake writes .cmake files during its own configure step.
            excluded.add((root / build_dir).resolve())
        project = _watch_project(root, watched)
        if project is not None:
            # An explicit translation unit still uses its project's headers.
            roots.add(project.root)
            collect(project, include_dev=getattr(args, "action", None) == "test")
    if visited is None:
        visited = set()
    for root in sorted(roots):
        watched.update(_watch_tree(root, visited, excluded))
    for root in sorted(dependency_roots - roots):
        watched.update(_watch_tree(root, visited, excluded, dependency=True))
    return seeds | (watched - generated)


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


class _WatchInputs:
    """Rescan changed directories, but restart only for changed inputs."""

    def __init__(self, args):
        self.args = args
        self.refresh()
        self.snapshot = _watch_snapshot(self.paths)

    def refresh(self):
        directories = set()
        try:
            self.paths = _watch_candidates(self.args, directories)
        except OSError:
            self.paths = set()
            directories.clear()
        self.directories = _watch_snapshot(directories)

    def changed(self):
        # Creating a build directory or a log also changes its parent's
        # timestamp. Use that only to rediscover inputs, never as a trigger.
        if not self.directories or _watch_snapshot(self.directories) != self.directories:
            self.refresh()
        updated = _watch_changed(self.snapshot, self.paths)
        if updated is None:
            return False
        self.snapshot = updated
        return True


def _watch_child_options(argv):
    """Remove only the watch switches that argparse consumed."""
    child = []
    for index, token in enumerate(argv):
        if token == "--":
            # Build accepts literal filenames after the option terminator.
            child.extend(argv[index:])
            break
        if token.startswith("--") and "--watch".startswith(token):
            # argparse accepts unambiguous long-option abbreviations.
            continue
        if token.startswith("-w"):
            # Repeated or grouped short options, e.g. -ww or -wj2.
            rest = token[1:].lstrip("w")
            if not rest:
                continue
            token = "-" + rest
        child.append(token)
    return child


def _watch_mode(args, argv, program_args=()) -> int:
    """Restart the plain (non-watch) command whenever a watched file changes.

    The child is spawned as a controlled process tree so a rebuild while a
    program is still running terminates the whole tree, matching ordinary
    Ctrl+C interruption semantics.
    """
    child_argv = _watch_child_options(argv)
    if child_argv == argv:
        _print_error("use --watch as a separate CLAP option", args.json)
        return 2
    invocation = [sys.executable, "-m", "clap_compiler", *child_argv]
    # Keep program arguments literal and out of the watcher's status line.
    if program_args:
        invocation.extend(["--", *program_args])
    command_line = " ".join(child_argv)
    spawn_count = 0
    while True:
        # A saved source can introduce another header, and a saved manifest
        # can add a dependency. Discover those inputs before the next build.
        inputs = _WatchInputs(args)
        if not spawn_count:
            print(f"Watching for changes ({len(inputs.paths)} files). Press Ctrl+C to stop.", file=sys.stderr)
        child_env = dict(os.environ)
        if spawn_count:
            child_env["CLAP_WATCH_RESTART"] = "1"
        child = subprocess.Popen(invocation, env=child_env, **_controlled_popen_kwargs())
        spawn_count += 1
        restart = False
        try:
            while child.poll() is None:
                time.sleep(0.4)
                if inputs.changed():
                    print("Change detected; restarting...", file=sys.stderr)
                    terminate_process_tree(child)
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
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
            if inputs.changed():
                print("Change detected; restarting...", file=sys.stderr)
                time.sleep(0.2)
                # Coalesce bursts of writes (save-all, formatter) into one restart.
                while True:
                    time.sleep(0.2)
                    if not inputs.changed():
                        break
                break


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
    import urllib.request

    try:
        request = urllib.request.Request(url, headers={"User-Agent": "clap-compiler"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read()
    except (OSError, ValueError) as exc:
        raise ValueError(f"download failed: {exc}") from exc
    return _verify_vendor_payload(data, sha256)


def _verify_vendor_payload(data: bytes, sha256: str) -> bytes:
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
        if dep.get("path") or dep.get("git"):
            # path and git dependencies are built in place — nothing is
            # vendored, nothing can drift. the only difference is where the
            # tree lives: next door, or materialized in the cache by sync.
            if dep.get("git"):
                dep_root = _git_dep_cache_path(name, dep)
                kind = "git"
            else:
                dep_root = Path(dep["resolved_path"])
                kind = "path"
            include_root = dep_root / "include"
            entries.append({
                "name": name,
                "path": str(dep_root),
                "include_root": str(include_root) if include_root.is_dir() else None,
                "status": "synced" if (dep_root / "clap.toml").is_file() else "missing",
                "scope": "dev" if name in project.dev_dependencies else "production",
                "kind": kind,
            })
            continue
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
                file_name = dep["url"].split("?")[0].rstrip("/").rsplit("/", 1)[-1]
                target = _dependency_file_target(destination, dep, file_name)
                pin_matches = target.is_file() and _sha256_file(target) == dep["sha256"]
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


def _dependency_inputs(project, include_dev, statuses):
    """Pair a target's sync results with the declarations in the same scope."""
    active = _active_dependencies(project, include_dev)
    if statuses is None:
        statuses = _dependency_status(project, include_dev=True) if include_dev else _dependency_status(project)
    for entry in statuses:
        yield entry, active[entry["name"]]


def _dependency_include_paths(project, include_dev=False, *, statuses=None):
    """Resolve declared dependencies to include directories.

    Returns (include_dirs, problems). A dependency that is missing from vendor/
    or whose recorded pin no longer matches clap.toml is a hard problem: the
    build contract in clap.toml cannot be satisfied silently.
    """
    includes: list = []
    problems: list = []
    for entry, dep in _dependency_inputs(project, include_dev, statuses):
        if entry["status"] == "missing" and entry.get("kind") == "path":
            problems.append(
                f"dependency {entry['name']!r} is a path dependency but its tree is not there: {entry['path']}"
            )
        elif entry["status"] == "missing":
            problems.append(
                f"dependency {entry['name']!r} is declared in clap.toml but not vendored — run `clap sync`"
            )
        elif entry["status"] == "drifted":
            problems.append(
                f"vendor/{entry['name']} does not match the pin declared in clap.toml — run `clap sync` to repair it"
            )
        else:
            if entry["include_root"]:
                includes.append(entry["include_root"])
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
    """Drop a dependency in either spelling: the [dependencies.<name>] table
    form (scalar keys, block ends at the next header) or the inline form
    `name = { ... }` inside [dependencies]/[dev-dependencies] — which is what
    clap add writes, so remove must understand it or the workflow round-trips
    into a lie."""
    lines = text.splitlines(keepends=True)
    header_re = re.compile(r"^\[(?:dev-)?dependencies\." + re.escape(name) + r"\]\s*(#.*)?$")
    section_re = re.compile(r"^\[(dev-)?dependencies\]\s*(#.*)?$")
    any_header_re = re.compile(r"^\[")
    inline_re = re.compile(r"^" + re.escape(name) + r"\s*=")
    out = []
    skipping = False
    in_deps_section = False
    for line in lines:
        stripped = line.strip()
        if header_re.match(stripped):
            skipping = True
            continue
        if skipping and stripped.startswith("["):
            skipping = False
        if any_header_re.match(stripped):
            in_deps_section = bool(section_re.match(stripped))
        if in_deps_section and inline_re.match(stripped):
            continue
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


def _add_write_block(args, project, name, block, kind):
    """shared tail of `clap add` for the project-dependency forms: replace or
    refuse on collision exactly like the vendored form, then persist."""
    existing = project.dependencies.get(name) or project.dev_dependencies.get(name)
    if existing and not args.force:
        _print_error(
            f"{name!r} is already declared in clap.toml; pass --force to replace the pin",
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
    block = f"[{table_key}.{name}]\n" + block
    text = text.rstrip("\n") + "\n\n" + block
    try:
        config_path.write_text(text + "\n", encoding="utf-8")
    except OSError as exc:
        _print_error(f"cannot write {config_path}: {exc}", args.json)
        return 2
    return 0


def _add_path_dependency(args, dep_path) -> int:
    """`clap add ../core` — the sibling-project form. Nothing downloads and
    nothing vendors: the pin is the path itself, and the dependency builds in
    place on the consumer's next build."""
    directory = args.directory.resolve()
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    if project is None:
        _print_error("no clap.toml found — run `clap init` first, then add dependencies to the project", args.json)
        return 2
    dep_project = load_project(dep_path)
    if dep_project is None:
        _print_error(
            f"{dep_path} is not a clap project — path dependencies point at sibling clap projects; "
            "run `clap init --adopt` inside it first, or pin the library as a vendored url instead",
            args.json,
        )
        return 2
    name = args.name or dep_project.name
    if not name or any(sep in name for sep in ("/", "\\", "..")) or name.startswith("."):
        _print_error(f"dependency name {name!r} is invalid; pass --name with a plain directory-safe name", args.json)
        return 2
    try:
        rel = os.path.relpath(dep_path, directory)
    except ValueError:
        # windows: different drives cannot be relative — keep the absolute path
        rel = str(dep_path)
    rel = rel.replace(os.sep, "/")
    block = f"path = {_toml_basic_string(rel)}\n"
    rc = _add_write_block(args, project, name, block, "path")
    if rc != 0:
        return rc
    result = {"name": name, "kind": "path", "path": rel, "status": "pinned"}
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"pinned {name} as a path dependency ({rel}) — it builds in place on your next `clap build`")
    return 0


def _add_git_dependency(args, url) -> int:
    """`clap add --git <url>` — the cloned-project form. Without --ref the
    remote's current HEAD commit is pinned, because a pin that moves by itself
    is not a pin."""
    directory = args.directory.resolve()
    try:
        project = load_project(directory)
    except ProjectError as exc:
        _print_error(str(exc), args.json)
        return 2
    if project is None:
        _print_error("no clap.toml found — run `clap init` first, then add dependencies to the project", args.json)
        return 2
    if not url:
        _print_error("--git needs the repository url: clap add --git https://github.com/example/core --ref v1.0.0", args.json)
        return 2
    if not (url.startswith("https://") or url.startswith("git@") or url.startswith("file://")):
        _print_error("git dependency URLs must use https, ssh (git@…) or file — the clone must be authenticated or local", args.json)
        return 2
    ref = getattr(args, "ref", None)
    if not ref:
        try:
            probe = subprocess.run(
                ["git", "ls-remote", url, "HEAD"],
                capture_output=True, text=True, timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            probe = None
        if probe is None or probe.returncode != 0 or not probe.stdout.strip():
            _print_error(
                f"could not resolve the remote HEAD of {url} — pass --ref with a tag, branch or commit explicitly",
                args.json,
            )
            return 1
        ref = probe.stdout.split()[0]
    name = args.name or url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git").lower()
    if not name or any(sep in name for sep in ("/", "\\", "..")) or name.startswith("."):
        _print_error(f"dependency name {name!r} is invalid; pass --name with a plain directory-safe name", args.json)
        return 2
    block = f"git = {_toml_basic_string(url)}\nref = {_toml_basic_string(ref)}\n"
    rc = _add_write_block(args, project, name, block, "git")
    if rc != 0:
        return rc
    # one-command form means the pin is usable immediately — materialize now
    # exactly like the vendored form vendors on add.
    dep = {"git": url, "ref": ref}
    cache_path, sha, error = _materialize_git_dependency(name, dep, offline=getattr(args, "offline", False))
    if error:
        _print_error(f"pinned in clap.toml but the first clone failed: {error} — `clap sync` retries", args.json)
        return 1
    result = {"name": name, "kind": "git", "git": url, "ref": ref, "resolved_sha": sha, "status": "materialized"}
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"pinned {name} as a git dependency ({ref} → {sha[:12]}) and cloned it into the cache")
    return 0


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
    # sibling-project forms dispatch before url interpretation: an existing
    # directory is a path dependency (`clap add ../core`), and --git opts into
    # the cloned-project form. neither downloads bytes into vendor/.
    if getattr(args, "git", False):
        return _add_git_dependency(args, url)
    if url and "://" not in url and not re.fullmatch(r"[A-Za-z0-9_.-]+", url):
        candidate_path = (Path.cwd() / url).resolve() if not Path(url).is_absolute() else Path(url)
        if candidate_path.is_dir():
            return _add_path_dependency(args, candidate_path)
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
    # The first response already supplied the pin. Reuse those exact bytes
    # only for this add, not for companions or another version of the pin.
    prefetched = {(name, url, sha256): data}
    if args.json:
        # agents need the hint as much as humans do: capture the sync document,
        # augment it with the include hint, and emit exactly one json document
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            result = _sync(args, prefetched=prefetched)
        try:
            document = json.loads(captured.getvalue())
        except json.JSONDecodeError:
            print(captured.getvalue(), end="")
            return result
    else:
        result = _sync(args, prefetched=prefetched)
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


def _dependency_defines(project, target=None, include_dev=False, *, statuses=None):
    """Preprocessor defines dependencies ask for, filtered to the target platform.

    Entries are plain defines (`FOO=1` — applies everywhere) or platform-prefixed
    (`linux:FOO=1` — only when the target is Linux). This is how a pin like zip
    expresses that strict POSIX toolchains need ZIP_HAVE_SYMLINK for the unistd
    include while Windows must not see it — symlink does not exist there.
    """
    platform_name = _target_platform(target)
    defines = []
    for entry, dep in _dependency_inputs(project, include_dev, statuses):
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


def _platform_library_name(library, platform_name):
    """a target-library entry may carry the platform prefix the schema uses
    for dependency links (`windows:bcrypt`); adopted cmake trees emit exactly
    that spelling for windows-only system libraries whose if(WIN32) region
    stayed unknown at extraction. the prefix filters by platform and never
    reaches the linker verbatim."""
    if ":" in library:
        prefix, bare = library.split(":", 1)
        if prefix in ("windows", "linux", "macos"):
            if prefix != platform_name:
                return None
            return bare
    return library


def _dependency_link_libraries(project, target=None, include_dev=False, *, statuses=None):
    """System libraries dependencies ask the linker for, filtered to the target platform.

    Entries are plain library names (`ws2_32` — applies everywhere) or
    platform-prefixed (`windows:ws2_32` — only when the target is Windows).
    This is how a pin like mongoose expresses that its sockets need ws2_32 on
    Windows and nothing elsewhere, without forcing users to learn link flags.
    """
    platform_name = _target_platform(target)
    libraries = []
    for entry, dep in _dependency_inputs(project, include_dev, statuses):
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


def _dependency_source_paths(project, include_dev=False, target=None, *, statuses=None):
    """Compilable sources contributed by declared dependencies.

    `sources` entries in a dependency table name files inside the vendored tree
    that must be compiled and linked into the project — the difference between
    header-only consumption (doctest) and compiled libraries (cJSON, SQLite).
    """
    paths = []
    problems = []
    platform_name = _target_platform(target)
    for entry, dep in _dependency_inputs(project, include_dev, statuses):
        if not dep.get("sources"):
            continue
        vendor_root = (project.root / "vendor" / entry["name"]).resolve()
        for relative in dep["sources"]:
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
                matches = _source_glob(vendor_root, relative)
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


def _materialize_git_dependencies_transitive(checkout, offline, depth=0):
    """a git dependency's own git dependencies must materialize too — the
    consumer's sync is the only sync there is, because the dependency lives
    in the cache and nobody runs sync inside a cache. recursion depth is
    bounded by the dependency chain itself; cycles in git space resolve to
    the same url-keyed checkout, so already-materialized entries cost one
    ls-remote and nothing more."""
    if depth > 8:
        return ["transitive git dependency chain deeper than 8 levels — this is almost certainly a cycle or a mistake"]
    errors = []
    nested_project = load_project(checkout)
    if nested_project is None:
        return errors
    tables = [nested_project.dependencies or {}, nested_project.dev_dependencies or {}]
    for table in tables:
        for name, entry in table.items():
            if not isinstance(entry, dict) or not entry.get("git"):
                continue
            nested_checkout, _sha, error = _materialize_git_dependency(name, entry, offline=offline)
            if error is not None:
                errors.append(f"transitive git dependency '{name}' of {checkout.name}: {error}")
                continue
            if (nested_checkout / "clap.toml").is_file():
                errors.extend(_materialize_git_dependencies_transitive(nested_checkout, offline, depth + 1))
    return errors


def _record_git_dependency_lock(project, git_results):
    """write resolved git dependency shas into clap.lock.json so the movement
    upstream refs make at sync time is reviewable in the diff — the lock is
    the difference between "the pin moved" being a visible reviewed line and
    being invisible. merges into an existing lock file, preserving the
    pkg-config package section and anything else already recorded."""
    if not git_results:
        return
    lock_path = project.root / "clap.lock.json"
    data = {}
    if lock_path.is_file():
        try:
            data = json.loads(lock_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
    if not data:
        data = {"schema_version": 1, "clap": __version__}
    dependencies = data.get("dependencies")
    if not isinstance(dependencies, dict):
        dependencies = {}
    for entry in git_results:
        dependencies[entry["name"]] = {
            "git": entry["git"],
            "ref": entry["ref"],
            "resolved_sha": entry["resolved_sha"],
        }
    data["dependencies"] = dependencies
    try:
        lock_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass


def _sync(args, *, prefetched=None) -> int:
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
        if dep.get("path"):
            # path dependencies are built in place — nothing is vendored.
            # sync verifies the tree is a clap project and moves on.
            dep_root = Path(dep["resolved_path"])
            if (dep_root / "clap.toml").is_file():
                results.append({"name": name, "status": "up-to-date", "path": str(dep_root), "kind": "path"})
            else:
                adopted = _adopt_foreign_dependency(dep_root, name)
                if isinstance(adopted, int):
                    results.append({"name": name, "status": "adopted", "path": str(dep_root), "kind": "path"})
                else:
                    failures.append({"name": name, "error": f"path dependency tree is not a clap project and has no adoptable sources: {dep_root}"})
            continue
        if dep.get("git"):
            checkout, resolved_sha, git_error = _materialize_git_dependency(
                name, dep, offline=getattr(args, "offline", False)
            )
            if git_error is not None:
                failures.append({"name": name, "error": git_error})
            elif not (checkout / "clap.toml").is_file():
                adopted = _adopt_foreign_dependency(checkout, name)
                if isinstance(adopted, int):
                    for transitive_error in _materialize_git_dependencies_transitive(
                        checkout, getattr(args, "offline", False)
                    ):
                        failures.append({"name": name, "error": transitive_error})
                    results.append({
                        "name": name, "status": "adopted", "path": str(checkout),
                        "kind": "git", "resolved_sha": resolved_sha, "ref": dep["ref"],
                    })
                else:
                    failures.append({
                        "name": name,
                        "error": f"git dependency at {checkout} has no clap.toml and no adoptable sources",
                    })
            else:
                for transitive_error in _materialize_git_dependencies_transitive(
                    checkout, getattr(args, "offline", False)
                ):
                    failures.append({"name": name, "error": transitive_error})
                results.append({
                    "name": name, "status": "synced", "path": str(checkout),
                    "kind": "git", "resolved_sha": resolved_sha, "ref": dep["ref"],
                })
            continue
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
            key = (name, url, sha256)
            if prefetched is not None and key in prefetched:
                data = _verify_vendor_payload(prefetched[key], sha256)
            else:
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
    _record_git_dependency_lock(project, [
        {
            "name": entry["name"],
            "git": all_dependencies[entry["name"]]["git"],
            "ref": entry["ref"],
            "resolved_sha": entry["resolved_sha"],
        }
        for entry in results
        if entry.get("kind") == "git" and entry.get("resolved_sha")
    ])
    success = not failures
    if args.json:
        print(json.dumps({"success": success, "synced": results, "failures": failures}, indent=2))
    else:
        for entry in results:
            suffix = " (already up to date)" if entry["status"] == "up-to-date" else ""
            if entry.get("kind") == "path":
                print(f"{entry['name']}: path dependency at {entry['path']}{suffix}")
            elif entry.get("kind") == "git":
                sha = (entry.get("resolved_sha") or "unknown")[:10]
                print(f"{entry['name']}: git dependency at {entry['path']} ({entry.get('ref')} → {sha}){suffix}")
            else:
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

    def parse_known_args(self, args=None, namespace=None):
        # argparse enters subcommands through parse_known_args, not parse_args.
        # Invalid values can fail there before --json has even been parsed.
        self._clap_invoked_argv = list(sys.argv[1:] if args is None else args)
        return super().parse_known_args(self._clap_invoked_argv, namespace)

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
        argv = getattr(self, "_clap_invoked_argv", ())
        options = argv[:argv.index("--")] if "--" in argv else argv
        if "--json" in options:
            _print_error(message, True)
            self.exit(2)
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
    if not os.environ.get("CLAP_DEP_CHAIN"):
        # a fresh top-level invocation: dependency resolution from previous
        # invocations must not suppress the rebuild that notices edits. the
        # cache repopulates inside this build and still dedupes targets.
        _path_dep_cache.clear()
    outermost = not hasattr(_parser_scope, "parser")
    if outermost:
        _parser_scope.parser = None
    try:
        return _main(argv)
    except KeyboardInterrupt:
        print("Interrupted; stopped the running compiler.", file=sys.stderr)
        return 130
    finally:
        if outermost:
            del _parser_scope.parser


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
        print("New here? Try:\n  clap init hello\n  clap run hello")
        return 0
    program_args = []
    if argv and argv[0] in {"run", "test"} and "--" in argv:
        separator = argv.index("--")
        program_args = argv[separator + 1 :]
        argv = argv[:separator]
    args = _parser().parse_args(argv)
    # argparse may hand out a list default by reference. Mutating flags in
    # one nested invocation must not change the defaults for the next one.
    for name, value in vars(args).items():
        if isinstance(value, list):
            setattr(args, name, value.copy())
    if getattr(args, "watch", False):
        return _watch_mode(args, argv, program_args)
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
        return _init(args.directory, args.template, ci=getattr(args, "ci", False), adopt=getattr(args, "adopt", False), force=getattr(args, "force", False))
    if args.action == "embed":
        return _embed(args)
    if args.action == "clean":
        return _clean(args)
    if args.action == "vendor":
        return _vendor(args)
    if args.action == "completion":
        pin_names = sorted(CURATED_DEPENDENCIES)
        script = generate_completion(
            args.shell, _parser(),
            positional_extra={"add": pin_names, "search": pin_names, "remove": pin_names, "update": pin_names},
        )
        # POSIX shells consume redirected scripts as bytes. In particular,
        # Git Bash treats a Windows CRLF after an opening brace as syntax.
        buffer = getattr(sys.stdout, "buffer", None)
        if args.shell != "powershell" and buffer is not None and not sys.stdout.isatty():
            buffer.write(script.encode("utf-8"))
        else:
            print(script, end="")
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
    if cmake_source or args.action == "cmake":
        return _cmake(args, cmake_source, program_args)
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
    try:
        return _build_or_run(args, program_args)
    except ProjectError as exc:
        _print_error(str(exc), getattr(args, "json", False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
