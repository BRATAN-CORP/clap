# Real-world builds

These notes record specific builds, not a guarantee for every checkout.
A working library does not mean all of its tools or tests built. Check the
version, target list and any remaining steps before reusing a recipe.

- **gtk through full composition** (meson) — the composition ceiling proof: gtk master carrying its ENTIRE dependency universe as nested subprojects (glib, pango, harfbuzz, cairo, fontconfig, fribidi, gdk-pixbuf, epoxy, gobject-introspection, plus the nested gstreamer-full meta-tree with its own universe inside) converts 2332 of 2372 targets in one adoption. every core library of the composition archives green: libgtk-4.so itself, both gdk backends (wayland and x11), gsk, the complete glib/gio/pango/harfbuzz/cairo stack, and gstreamer-core inside the same tree. the remainder is documented host noise — nasm relocation against non-PIC assembly, zig shipping no libFuzzer runtime, the rust toolchain honestly absent, qt not provisioned. hybrid configure+meson truth: trees whose meson.build reads keyval files their ./configure would have written get the host-native configuration synthesized at adoption.

- **qemu through full composition** (meson) — the hybrid configure+meson proof: qemu's meson.build reads keyval.load(config-host.mak) — the output of its ./configure shell script — at line 32 before any target truth, and adoption synthesizes the host-native TARGET_DIRS so the system-emulation universe exists at all. 219 of 232 targets convert: qemuutil/qom/system/archive chain complete, qemu-img, qemu-io, qemu-nbd all link and the crypto backend (nettle/gcrypt/gmp transitive closure through sourceset-collected dependencies) reaches every final link. the remainder is the per-target-arch machine composition chain (qemu-system-x86_64 itself) plus documented leaf noise.

- **gstreamer standalone universe** (meson) — 1928 of 1955 targets convert in one adoption, core/gstbase/gstpbutils and the plugin universe green. the remainder is documented noise: zig libFuzzer harnesses, x264 nasm relocation, the rust toolchain honestly absent, qt not provisioned.

- **wayfire** (meson) — absolutely complete again at 198 of 198: the compositor binary, every plugin, nested wlroots/wayland/xkbcommon, and the wf-json/yyjson cmake-bridged dependency universe. revalidated green through the probe-truth and composition-ceiling epochs.

- **weston** (meson) — absolutely complete at 159 of 159 including the gl-renderer egl surface, revalidated through every wave of both epochs.

- **wlroots** (meson) — 146 of 146 stable through every wave of both epochs; the reference compositor library remains the deepest always-green regression tree.

- **pango through full composition** (meson) — the deepest composition proof: pango carrying its own dependency universe as subprojects (glib, harfbuzz, cairo, fontconfig wraps) materializes every layer at adoption time and builds against ITS OWN versions, not the host's. `libpango-1.0.so`, `libpangocairo-1.0.so`, `libcairo.so` with the cairo satellite family, the full harfbuzz family (`subset`/`cairo`/`icu`/`gpu`/`raster`/`vector`), and the entire glib stack (`glib`/`gio`/`gobject`/`gmodule`/`gthread`/`girepository`/`gnulib`) all archive inside one tree — 43 built artifacts where the host previously answered a fraction of the version constraints. wrap-file downloads are sha256-verified; wrap-git pins shallow-clone their revision.

- **fontconfig** (meson) — end-to-end: `libfontconfig.so` + static archive + `fc-cache`/`fc-cat`/`fc-conflist` tools + the test-binary family. Multi-output codegen (makealias), gperf grammar chains fed through `cc.preprocess`, and the kwargs-expansion idiom all execute at adoption time.

- **libinput** (meson) — end-to-end: `libinput.so` + the `libinput` CLI binary both archive/link in one build (the same-stem library/executable pair every input-stack tree spells). Probe chain includes libevdev/libwacom/mtdev system wiring.

- **gdk-pixbuf** (meson) — end-to-end: `libgdk_pixbuf-2.0.so` zero-error, all five tools link, gif/png loader plugins archive, and the clap-built `gdk-pixbuf-query-loaders` runs and emits the loader module cache. Host glib correctly answers the dependency (no fallback cascade) once `type_name()` tells the truth.

- **at-spi2-core** (meson) — end-to-end zero-error: `libatspi.so` + `libatk-1.0.so` + `at-spi-bus-launcher` + the bridge/test library family. Copylib dependencies (declare_dependency(sources:)) pin their declaration directory, so dbind splices into consumers anywhere in the tree.

- **expat** (cmake, in `expat/` subdirectory) — zero-edit adoption: `libexpat.a` builds, `xmlwf` links and validates real XML documents. Probe answers are strict and consistent between adoption and build. Residue: fuzz targets (protobuf-generated harness) and the cross-endian test unit stay outside — harness noise, documented honestly.

- **qlibc** (cmake) — zero-edit adoption: `file(GLOB)` source construction extracts natively, four targets build with zero errors, containers API verified correct (qlisttbl lookup).

- **c-ares** (cmake) — zero-edit adoption: `libc-ares` builds, `adig`/`ahost` link and perform real DNS resolution with correct NOERROR answers.

- **google benchmark** (cmake) — zero-edit adoption: `libbenchmark.a`/`libbenchmark_main.a` build with zero errors through `file(GLOB)` source extraction with `list(REMOVE_ITEM)` separation; a consumer benchmark runs with real timings.

- **googletest** (cmake) — zero-edit adoption: gtest/gmock libraries build with zero errors; a consumer test binary runs suites to PASSED.

## googletest, mbedtls, zstd — the macro wall falls

The hardest cmake trees hide every target behind wrapper macros, glob their sources, or keep cmake itself in a subdirectory. googletest was the documented passthrough case: `cxx_library` lives in `cmake/internal_utils.cmake` and nothing spells `add_library` directly. The extraction now inlines user-defined functions (positional parameters and `ARGN`, nested calls), expands `file(GLOB)` at adoption time, threads parent-scope variables into `add_subdirectory` children, and understands unity-include trees.

```console
$ clap init --adopt .
Created clap.toml translating 4 cmake target(s) natively (4 of 4 units voted) — review, then: clap build .
$ clap build
Built bin/libgtest.a with zig (private)
Built bin/libgmock.a with zig (private)
$ zig c++ tests.cc -Igoogletest/include bin/libgtest.a -lpthread -o tests
$ ./tests
[==========] 2 tests from 1 test suite ran. (0 ms total)
[  PASSED  ] 2 tests.
```

Validated end to end:

- **googletest 1.15** (four libraries, assertions pass)
- **pixman** (the pixel-composition library underneath cairo and X — libpixman-1.so plus the mmx/sse2 simd archives build zero-error with 206 exported symbols)
- **libxmlb** (the compressed XML library underneath fwupd and appstream — full zero-error conversion with no clap changes needed)
- **glib** (the foundation of the entire GNOME/gtk ecosystem — the full stack archives: libglib-2.0.so with 1971 exported symbols, libgobject-2.0.so, libgmodule-2.0.so, libgthread-2.0.so, libgio-2.0.so, libgirepository-2.0.so and libgnulib.a. The gvdb copylib resolves through real subproject machinery with meson.override_dependency, the gdbus xml-to-c codegen chain executes through the tree's own generated gdbus-codegen driver, and version-scoped visibility macros generate through the tree's python tools)
- **libdrm** (the direct rendering manager interface underneath every linux gpu stack — libdrm.so archives zero-error; optional dependencies like valgrind no longer poison their consumers when absent)
- **libass** (the subtitle renderer inside mpv, vlc, and ffmpeg — libass.so archives zero-error with the x86 nasm path correctly disabled, matching meson's own answer when the assembler is unavailable to the pipeline)
- **cairo** (the 2D graphics library underneath GTK, firefox, and the linux desktop — libcairo.so archives zero-error with pthread and atomic config probes resolved against host libraries; the xlib/xrender backends compile through dependency-aware function probes)
- **libevdev** (the kernel-evdev wrapper underneath libinput and every linux input stack — libevdev.so archives zero-error with event-names.h generated at adoption by the tree's own python generator)
- **json-glib** (GNOME's JSON-GLib serialization library — libjson-glib-1.0.so archives and the json-glib-validate tool runs; enum-type registration units generated at adoption through the real glib-mkenums)
- **libepoxy** (the GL dispatch library — libepoxy.so archives with the gl/egl/glx dispatch units generated at adoption from the tree's own registry-driven python generators)
- **wayland** (the display-server protocol itself: libwayland-client.so, libwayland-server.so and wayland-scanner all build, and the scanner — compiled at adoption through the compile-then-run machinery — generates the tree's own protocol headers from wayland.xml)
- **libxkbcommon** (the keyboard-composition library every wayland and X11 stack links — libxkbcommon.so archives zero-error through meson adoption, with unfound optional dependencies dropping their targets exactly like -Dfeature=disabled users get)
- **dav1d** (the production AV1 decoder — libdav1d.so plus the dav1d CLI and both fuzzers build zero-error through meson adoption, with project-wide arguments, per-target source-directory includes and pkg-config dependency truth all executing; the CLI runs and demands input honestly)
- **fribidi** (the first meson-native tree: the meson interpreter executes the build logic — all six unicode tab files generate at adoption by compiling and running the tree's own gen-*-tab tools, and libfribidi.so plus the test binaries build zero-error with the reorder/par-direction tests passing)
- **inih** (the tiny INI parser archives both its C core and C++ INIReader into one library zero-error)
- **mbedtls 3.6.2 and 2.28** (the full production program suite builds — 48 binaries in 2.28, 47 in 3.6 — through the interpreter-script codegen execution: error.c/version_features.c/ssl_debug_helpers_generated.c generate at adoption from the tree's own perl and python generators, and the clap-built strerror resolves error codes through the generated tables; the honest remainder is the tests/ harness-composition edge)
- **zstd 1.5.6** (the nested-cmake-root shape — cmake lives entirely at `build/cmake` and derives its source root procedurally; zero compile errors, the portable library roundtrips compression byte-exact)
- **simdjson** (core library — `libsimdjson.a` parses real JSON correctly through the codegen-accumulator shape)
- **cwalk** (zero-edit — basename/join correct)
- **googletest+googlemock** (gmock expectation framework validates: EXPECT_CALL/WillOnce roundtrip passes)
- **double-conversion** (zero-edit)
- **zlib 1.3.1** (roundtrip byte-exact, correct version)
- **zopfli** (the CLI compresses and system gzip decompresses byte-exact — full interop)
- **msgpack-c** (pack/unpack roundtrip correct)
- **libtommath** (bignum arithmetic correct)
- **snappy** (compression roundtrip byte-exact, 175000 → 8313 bytes)
- **libuev**
- **lua 5.5** (the interpreter executes real Lua code — `print(1+1)` evaluates correctly)
- **linenoise** (link-validated, correct static artifact inference)
- **frozen** (json_scanf extracts correct values)
- **microui** (zero-error library, correct static inference)
- **pdjson** (streaming parse correct)
- **parson** (roundtrip correct)
- **tinyexpr** (arithmetic evaluation correct)
- **cJSON** (roundtrip correct and the upstream test suite passes against the clap-built library)
- **ryu** (shortest-roundtrip float formatting correct)
- **mongoose** (the amalgamation validates — overlap detection drops the duplicated split units)
- **kubazip** (python's stdlib zipfile reads the archive byte-exact)
- **sds**
- **json-c** (parses correctly through the real API)
- **iniparser**
- **yaml-cpp 0.8.0** (29 C++ units, the parse binary round-trips YAML)
- **pugixml** (library builds, attributes parse)
- **libuv 1.49** (all four test binaries — uv_run_tests, uv_run_tests_a, uv_run_benchmarks_a — link and launch, the runner enumerating its full TAP plan of 440 tests)
- **brotli 1.1** (the CLI compresses and decompresses byte-identical and the library archives roundtrip byte-exact through the encode/decode API)
- **jansson 2.14** (20 targets, zero compile errors, the library roundtrips pack/serialize/parse correctly)
- **miniz 3.0.2** (zero-edit, compress/uncompress byte-exact)
- **libyaml 0.2.5** (the parser roundtrips a document with correct scalar events)
- **xz 5.6.3** (zero compile errors across every target — liblzma roundtrips byte-exact, xzdec decodes a real python-lzma stream byte-exact, and the xz CLI itself round-trips compression byte-exact; test_big_endian thread-through, struct-member probes and multi-line option seeding closed the pollution story)
- **utf8proc** (zero-edit, NFC normalization roundtrips)
- **nano 9.3** (the binary answers its version — shell-variable-indirect defines and default-on feature semantics)
- **xxhash 0.8.3** (xxhsum matches the reference implementation byte-exact)
- **lcms2 2.20** (the fully-modular cmake shape — every target inside module functions exporting through PARENT_SCOPE; core library validated: white-point conversion correct, sRGB profile creates)
- **libjpeg-turbo** (zero compile errors across all multi-precision variants via adopted-tree dialect leniency; the remaining link boundary is the NASM assembly simd objects — clap ships no assembler path)
- **libwebp** (the hardest composition shape yet: source lists parsed out of automake `Makefile.am` files at configure time, pure `$<TARGET_OBJECTS:>` aggregate composition — a consumer encodes a lossless RIFF stream and decodes it byte-exact)
- **curl 8.10** (fully closed — the curl binary itself links with zero errors and answers HTTP 200 on real network requests; the largest cmake probe vocabulary yet adopted, multi-line paren-delimited commands, conviction threading and echo-codegen all general mechanisms)
- **curl 8.11.1** (fully closed like 8.10, plus composition: a consumer project pins curl as a `clap add --git` dependency, links against it automatically and answers `curl_version()` byte-correct — the try_compile probe-isolation wave killed the inverted HAVE_IN_ADDR_T answer that buried 8.11 under typedef collisions)
- **cpr 1.11.2 + curl 8.11.1 composition** (the flagship C++ stack: both pinned as git dependencies, the consumer binary answers `cpr::Get` through the clap-built libcurl — cross-dependency include wiring, the project-named variable family, dependent-option evaluation, struct-member probe spelling and dependency system-link propagation all closed for this shape)
- **libcoap 4.3.x** (zero-edit adoption: `libcoap-3.a` archives with zero errors — the cross-file target-merge wave closed what was a zero-passthrough tree)
- **assimp** (the 40+-format 3D asset importer builds end-to-end through the delegation path — clap.toml drives the existing CMakeLists with the private zig toolchain)
- **curl master (8.24.1-DEV)** (zero-edit adoption of the development tree: zero errors, the clap-built binary answers HTTP 200 on real HTTPS through OpenSSL with libpsl linked — the find-module namespaced-import idiom `X::libY` translates to system library Y exactly)
- **pcre2** (the reference regex library fully closed: zero errors across all five artifacts — both library widths and pcre2test/pcre2grep/pcre2posix_test — pcre2test matches real patterns with correct capture groups; generated-source truth in three layers: root-anchored PROJECT_BINARY_DIR resolution, configure-output exemption from the existence filter, and the build-time missing-sources exemption)
- **zeromq/libzmq + czmq composition** (a consumer project pins both as git dependencies and the binary runs zsock_new/zsock_destroy through the clap-built composition — a production messaging stack with a C++ core behind a C API; the linker-language truth crosses the dependency boundary exactly like cmake)
- **snappy** (zero errors including the test tool)
- **libssh2** (zero errors — the SSH client library archives shared and static)
- **libzip** (libzip.a archives; the zipsh CLI edge is readline link propagation)
- **leveldb** (libleveldb.a archives; the test binaries edge is gtest — host truth)
- **nghttp2** (libnghttp2.so with zero errors — a consumer compiles, links and runs against it reporting the correct version)
- **quickjs-ng** (qjs executes real JavaScript — closures, arithmetic and array methods evaluate correctly)
- **harfbuzz** (the text shaper's libraries archive through the delegation path)
- **libdeflate 1.x** (zero-edit, zero compile errors, deflate roundtrip byte-exact)
- **libucl 0.10** (zero-edit cmake extraction — `libucl.a` plus the ucl_tool/ucl_chargen/ucl_objdump utilities all build with zero errors; the universal configuration language parser behind rspamd and a generation of mail infrastructure)
- **pigz** (the makefile rule-line vote shape — compresses to gzip python's zlib reads byte-exact and decompresses back round-trip)
- **whereami** (zero-edit, angled in-tree include resolution)
- **dyad** (static-perfect adoption, the stream API works)
- **tinycthread** (thrd_create/join runs a real thread)
- **tinyspline** (ts_bspline_new answers TS_SUCCESS)
- **sqlitecpp** (in-memory database insert/select roundtrips correctly — COMPILE_FLAGS macro-shape filtering keeps `-fPIC` out of the define surface)
- **semver** (the inclusion-amalgamation harness shape — semver_unit.c carrying `#include "semver.c"` is a test runner, never a translation unit)
- **cblosc** (lz4 roundtrip byte-exact, 4000 → 1244 bytes)
- **jq 1.x** (zero compile errors, the binary evaluates real queries — `.a[1]` over `{"a": [1,2,3]}` answers `2`; the harness-stem/no-main discrimination keeps jq_test.c, which upstream's own LIBJQ_SRC votes for)
- **libzip** (the crypto backend chain resolves on the actual host — only `zip_crypto_openssl.c` compiles — and zipmerge/ziptool link; the honest remainder is the `zip_err_str.c` custom-command codegen)
- **entr** (the plain-makefile include-chain shape — Makefile.linux unions Makefile.bsd flags exactly like make does; the binary answers release 5.9)
- **cello** (the object system works through the clap-built library — String new/len correct)
- **htop 3.x** (zero compile errors end-to-end — automake += append semantics, AC_ARG default actions, and slash-spelling probe subjects; the honest remainder is the procedural pkg-config curses ladder at link time))
- **libssh2 1.11** (the crypto-backend selection shape — LIBSSH2_OPENSSL extraction exact, `libssh2_version()` answers `1.11.1_DEV` through the clap-built static archive)
- **libsodium** (the large autotools probe surface — SHA-256("abc") hashes byte-exact against the reference through the clap-built static archive)
- **libpng 1.6.44** (version exact, write struct creates — validated linking against the clap-built zlib archive, the manifest carrying the honest external `z` dependency exactly as upstream)
- **cmocka** (the cmake test framework itself)
- **htslib** (the makefile include-chain shape — adoption follows `-include` into chained fragments with generation-rule fallback, substitution references resolve per-element, and the AC_INIT version fallback synthesizes htscodecs version.h exactly; the library builds end-to-end and `htscodecs_version()` answers `1.6.7` byte-exact)
- **boringssl** (googles production TLS library — the bssl CLI computes correct SHA-256 digests through the clap-built libcrypto, zero compile errors across the whole tree)
- **nghttp3** (the HTTP/3 library — shared and static archives link and the qpack example binary runs, directory-scoped link_libraries wiring)
- **enet** (zero-edit)
- **wslay** (zero-edit)
- **libvterm** (zero-edit)
- **zlib-ng 2.2** (the generate_cmakein codegen chain closed end to end — file(STRINGS)/foreach/regex-replace/file(APPEND) executes as ordered writes exactly like cmake, probe-conditional branch selection picks the byte-correct NEED_PTRDIFF_T arm; `libzlib.so` and `libzlibstatic.a` archive with zero compile errors)
- **libsrtp** (zero-edit)
- **libogg** (zero-edit)
- **libxmp** (zero-edit)
- **libconfig** (zero-edit)
- **tinyalsa** (zero-edit)
- **cglm** (zero-edit)
- **libxlsxwriter** (zero-edit)
- **libcpuid** (zero-edit)
- **libspng** (zero-edit)
- **streamvbyte** (zero-edit)
- **heatshrink** (zero-edit)
- **libhydrogen** (zero-edit)
- **edlib** (the linker-language composition truth — the C example links the C++ archive with the CXX driver and answers the correct edit distance)
- **kcp** (zero-edit)
- **libfixmath** (zero-edit)
- **oatpp** (zero-edit — the full C++ web framework)
- **picotls** (a full TLS 1.3 stack — the cli binary runs linked against system OpenSSL through the plural per-library find_package seeding)
- **physicsfs** (the find_library link-name truth — test binary links system readline by name)
- **catch2** (the test framework itself — parent-scope capture inheritance and the absolute PROJECT_BINARY_DIR anchor close it end to end)
- **fmt** (zero-edit — the format API roundtrips `fmt::format` output exactly through the clap-built libfmt.a)
- **spdlog** (zero-edit — the full C++ logging library archives)
- **cpu_features** (zero-edit)
- **logc** (zero-edit)
- **tiny-regex-c** (zero-edit)
- **mimalloc** (microsoft's performance allocator — the config-conditional genex composition resolves the full 32-unit library, zero compile errors)
- **munit** (zero-edit)
- **patchelf** (zero-edit)
- **picohttpparser** (zero-edit)
- **quickjs-ng** (the next-generation quickjs fork — 9 artifacts zero-edit)
- **tiny-AES-c** (zero-edit)
- **stb** (zero-edit)
- **cpputest** (zero-edit — the C/C++ test framework)
- **vec** (zero-edit)
- **map** (zero-edit)
- **rxini** (zero-edit)
- **c-algorithms** (zero-edit)
- **paho-mqtt-c** (the eclipse MQTT client — the file(STRINGS) version-file chain seeds BUILD_TIMESTAMP so the generated VersionInfo.h lands and every compile unit finds it)
- **tgc** (zero-edit)
- **libatomic_ops** (zero-edit)
- **libharu** (the PDF generation library — zero-edit)
- **cgreen** (the C/C++ unit-test framework — add_subdirectory reachability closure plus sequential dir-define substitution; the library archives with its version define exactly as upstream spells it)
- **csiphash** (zero-edit)
- **http-parser** (zero-edit — the node.js HTTP parser)
- **libaco** (zero-edit — the asymmetric coroutine library)
- **json11** (zero-edit)
- **libdnet** (zero-edit)
- **coro** (the C++20 coroutine library — variable-spelled target_compile_features resolves the cxx_std_20 floor through project())
- **lsqpack** (zero-edit — the HTTP/3 qpack library)
- **sha2cdy** (zero-edit)
- **tinybignum** (zero-edit)
- **t1ha** (zero-edit — the fast hash)
- **tomlc99** (zero-edit)
- **tinydir** (zero-edit)
- **qlibc** (zero-edit — the general-purpose C library)
- **flac** (the reference lossless-audio codec — if(TARGET x) convicts against the tree-wide declared vocabulary, so the phantom win_utf8_io edge upstream never declares anywhere drops exactly like cmake)
- **monocypher** (the header-as-includer truth — a tree header reaching for a sibling-dir header earns the include root exactly like a source does)
- **yyjson** (zero-edit — the fast JSON library)
- **jsonc** (zero-edit)
- **mpc** (zero-edit — the parser combinator library)
- **libjson** (zero-edit)
- **orcania** (zero-edit)
- **fastpfor** (zero-edit — the integer compression library)
- **lunasvg** (zero-edit — the C++ SVG rendering library)
- **md4c** (zero-edit — the fast markdown parser)
- **capstone** (zero-edit — the disassembly framework)
- **libssh** (the SSH client/server library — the configured-output collision-shadow conviction keeps include/libssh out of the include surface so system <poll.h> resolves, and the project() version family reaches subdirectory configure templates; libssh.a archives end to end)
- **libde265** (the H.265 codec — math(EXPR) integer division, variable substitution, and OUTPUT_FORMAT HEXADECIMAL close the NUMERIC_VERSION BCD chain; libde265.a archives end to end)
- **kzip** (the C_EXTENSIONS-default-ON dialect truth — gnu90 carries inline and the posix feature macros strict c90 hides; libzip.a archives end to end)
- **nanopb** (zero-edit — the embedded protobuf implementation)
- **libtelnet** (zero-edit)
- **mosquitto** (the eclipse MQTT broker end to end — broker, clients and libmosquitto.a with cjson composed through `clap add --git`; install-layout shadows, quoted-define unescape, the dep-provided link sweep and the OpenSSL transitive closure in one wave)
- **portaudio** (zero-edit — the cross-platform audio I/O library)
- **libsamplerate** (zero-edit)
- **chipmunk** (zero-edit — the 2D physics library)
- **rpmalloc** (zero-edit — the lock-free memory allocator)
- **box2d** (zero-edit — the 2D physics engine behind a generation of games)
- **unqlite** (zero-edit — the embedded NoSQL database)
- **clipper2** (zero-edit — the polygon boolean-operation library)
- **libtomcrypt** (composition-proven — the cryptographic library archives with libtommath composed through `clap add --git`, and the result computes correct SHA-256 digests)
- **zip** (kuba--/zip — zero-edit)
- **printf** (mpaland/printf — zero-edit, the embedded printf implementation)
- **uriparser** (zero-edit — the RFC 3986 URI parser)
- **tidy** (zero-edit — HTML Tidy builds end-to-end: libtidy-static.a plus a working `tidy` binary that tidies malformed markup, through positional resolution of variable-spelled target names)
- **sod** (zero-edit — the embedded computer-vision library)
- **vorbis** (the reference lossy-audio codec — all three libraries archive with libogg composed through `clap add --git`, the install-shadow resolving `<ogg/ogg.h>` exactly as the install layout spells it)
- **tomlcpp** (zero-edit)
- **kilo** (zero-edit — antirez's terminal text editor builds as a working binary)
- **dmt** (zero-edit)
- **open62541** (`clap cmake` — the OPC UA industrial IoT stack, libopen62541.a)
- **box2c** and **microui** (extraction)
- **meshoptimizer** (extraction — the GPU geometry optimization library, libmeshoptimizer.a)
- **inih** and **argparse**
- **SDL3** (delegation — the game-development multimedia layer, libSDL3.so with the full X11/GL runtime)
- **zxing-cpp** (delegation — the barcode scanning library, libZXing.so) and **crypto++** (the veteran cryptography library, a 67MB archive)
- **double-conversion** (extraction) and **gflags** (delegation — the numeric-formatting core and the command-line flags library behind much of Google's open source)
- **little-cms** (extraction — the color management engine of the open-source graphics stack, liblcms2_static.a)
- **freetype** (extraction — the font rendering library behind virtually every screen on earth: libfreetype.a with the probe-corrected ftconfig.h)
- **opus** (the reference audio codec of the modern internet, libopus.a)
- **harfbuzz** and **bullet3** (delegation — the text-shaping library behind every modern browser and the physics engine behind a generation of games: libharfbuzz.a and libBulletDynamics.a both real)
- **libpcap** and **wolfssl** (the delegation shape again — tcpdump's capture library and the embedded TLS stack both build through real cmake with the pinned zig toolchain: libpcap.a and libwolfssl.so)
- **croaring** (zero-edit — the compressed-bitmap library archives end to end)
- **libsoundio** (the legacy-link-keyword truth — LINK_PUBLIC/LINK_PRIVATE convicted as specifiers; libsoundio_static.a plus the unit_tests and latency binaries)
- **libqrencode** (two-level composition proven — libpng and zlib both pinned through `clap add --git`, and the `qrenc` binary generates real PNG QR codes byte-valid)
- **openjpeg** and **libmdbx** (the delegation shape — adoption's intentionally-empty manifest for a cmake tree the extraction cannot faithfully translate now delegates `clap build` to the real cmake with the pinned zig toolchain transparently: libopenjp2.so/libopenjp2.a and the mdbx library build with zero orchestration)
- **jsoncpp** (zero-edit — object and static archives of the full C++ JSON library)
- **torsion** (zero-edit — the bcoin crypto library)
- **qrcodegen** (zero-edit — the QR Code generator library and demo binary)
- **zydis** (the dependency-composition shape — zycore pinned through `clap add --git` and libZydis.a archives end to end)
- **zlog** (the thread-safe C logging library — aux_source_directory rewrite plus list(REMOVE_ITEM) execution drop the windows-only unit exactly as cmake does; both libraries carry their 23 units and the config checker links)
- **libarchive 3.9** (fully closed — all six targets build: `libarchive.so`/`libarchive_static.a` and the bsdcat/bsdcpio/bsdtar/bsdunzip CLI tools; bsdtar creates and reads real tar archives and answers its version byte-exact host truth `bsdtar 3.9.0 - libarchive 3.9.0dev zlib/1.2.11 liblzma/5.2.5 bz2lib/1.0.8 openssl/3.0.2`; the layer stack: probe-truth environment parity with cmake's own configure semantics, project-macro probe extraction, version-file chain resolution, standalone nested project exclusion, and per-library find_package seeding)



## protobuf, WiredTiger, xz — the cmake truth cascade

The deepest cmake trees in the ecosystem nest three machineries at once:
user-defined macros generating targets, platform-conditional host truth,
and cross-file variable scoping. protobuf + abseil-cpp + upb is the hardest
shape validated: `protoc` — the protobuf compiler itself, a 130MB binary —
builds from a zero-edit adoption and compiles real `.proto` files:

```console
$ clap init --adopt .
Created clap.toml translating 103 cmake target(s) natively — review, then: clap build .
$ clap build   # 206+ artifacts: libprotobuf.a, libprotoc.a, protoc-gen-upb, ...
$ ./bin/protoc --version
protoc 39.0-dev
$ ./bin/protoc --cpp_out=. example.proto && ls example.pb.cc
example.pb.cc
```

The layers that fell, each a general cmake semantic: `cmake_parse_arguments`
binding per invocation (200 `absl_cc_library` bodies no longer share one
global variable scope — every target compiles its own sources, not the last
call's), colon truth in capture (`absl::strings` namespaced names survive),
interface libraries forwarding transitive usage requirements exactly as cmake
resolves them, empty `if()` convicting false (verified against a live cmake
configure), cross-file expansion through the merged tree, positional embedded
expansion, and vendored-dependency recognition (abseil is the dependency, not
a standalone project — protobuf consumes it through the same tree).

**WiredTiger** — MongoDB's storage engine, the deepest conditional-compilation
tree validated — closes end-to-end: 187 artifacts, the `wt` CLI creates real
databases, examples read and write data, 46 csuite configurations run green:

```console
$ ./bin/wt -V
WiredTiger 12.0.0: (November 15, 2024)
$ mkdir db && ./bin/wt -h db create -c "key_format=S,value_format=S" table:t
$ ls db
WiredTiger  WiredTiger.basecfg  WiredTiger.lock  WiredTiger.turtle  ...
```

The mechanism stack underneath: positional freeze (cmake copies a variable's
value at the assignment position, never the final binding), function scope
per invocation, cache first-write semantics, `return()` control flow,
descent-chain inheritance (parent→child scoping, siblings never bleed
sideways), loop-carried facts for foreach accumulation, file-level return
guards, and dead-region evaluation that drops host-dead platform alternatives
exactly where cmake's own evaluator would.

**xz 5.6+** closes the same cascade class from the autotools side: liblzma
archives every codec unit (lzma/lzma2/delta both directions), the xz CLI
roundtrips byte-exact, and python's lzma module decodes clap-built xz output
— format interoperability, not just self-consistency.

**flatbuffers** (flatc compiles schemas to C++ codegen — the full tree carries JNI and self-hosting test codegen the host cannot satisfy, but the compiler itself is functional), **libxml2** (zero-edit, xmllint parses and reports the math-derived version — the file(READ)/math(EXPR) configure chain convicts), **lz4** (zero-edit, the CLI roundtrips compression byte-exact — variable-held option defaults convict), **zstd**, **quickjs** (qjs executes real JavaScript), **libwebp** (23
artifacts, cwebp compresses PNG to valid RIFF/WEBP), **lua 5.4** (lua + luac
compose as separate tools over the shared library — multi-carrier composition),
**re2** (composes against the abseil dependency added declaratively —
`clap add --git` + `clap build`, RE2::FullMatch runs), **htslib** with
htscodecs, **libevent**, **pcre2**, **libcbor** (configured outputs anchor
at the project root — cmake's binary-dir include truth), **snappy**,
**tinyxml2**, **oniguruma**, **parson** — all validated zero-edit on the
reference Linux host, the catalog growing per release.

## hiredis and cJSON — cmake trees without cmake

cmake is the other half of the C ecosystem, and the zero-setup premise is that the pinned toolchain suffices — no system cmake in the loop. `clap init --adopt` reads the fixed vocabulary per target now: `add_executable`/`add_library` translate into `[[targets]]`, `set()` indirection resolves (including the accumulation idiom `set(VAR ${VAR} x.c)` and variable-named targets), and `target_link_libraries` edges between extracted targets become inter-target `link` entries.

```console
$ git clone --depth 1 https://github.com/redis/hiredis && cd hiredis
$ clap init --adopt .
Created clap.toml translating 3 cmake target(s) natively — review, then: clap build .
$ cat clap.toml
[project]
name = "hiredis"
warnings = true

[[targets]]
name = "hiredis-test"
sources = ["test.c"]
link = ["hiredis", "hiredis_ssl"]

[[targets]]
name = "hiredis"
artifact = "static"
sources = ["alloc.c", "async.c", "hiredis.c", "net.c", "read.c", "sds.c", "sockcompat.c"]

[[targets]]
name = "hiredis_ssl"
artifact = "static"
sources = ["ssl.c"]
link = ["hiredis"]
$ clap build
Built bin/libhiredis.a with zig (private)
Built bin/libhiredis_ssl.a with zig (private)
Built bin/hiredis-test with zig (private)
```

The same extraction handles cJSON 1.7.18: three targets translated (`cjson`, `cjson_utils`, `cJSON_test` with its link edge), built, and the test executable runs green. Trees whose CMakeLists glob or script beyond the fixed vocabulary fall back to the cmake passthrough honestly — the vote printed in the adoption message says which world the tree lives in.

cmark 0.31.1 — the reference CommonMark implementation — is the deepest proof: `src/CMakeLists.txt` subdirectory structure, variable-named targets, 18 library units. The translation carries four targets (`cmark` static library, `cmark_exe`, `api_test`, `cmark-fuzz`) with correct cross-file link edges, and the built executable converts real markdown:

```console
$ clap init --adopt .
Created clap.toml translating 4 cmake target(s) natively — review, then: clap build .
$ clap build
Built bin/libcmark.a with zig (private)
Built bin/cmark_exe with zig (private)
$ echo '# hello *world*' | ./bin/cmark_exe
<h1>hello <em>world</em></h1>
```

And the proof that matters most for the zero-setup premise — the translation cross-compiles where the cmake passthrough never could:

```console
$ clap build --profile windows-x86_64
Built bin/libcmark.lib with zig (private)
Built bin/cmark_exe.exe with zig (private)
$ echo '# wine *proof*' | wine bin/cmark_exe.exe
<h1>wine <em>proof</em></h1>
```

The one manual step names the next frontier honestly: cmark generates `cmark_export.h`/`cmark_version.h` through cmake's `configure_file`, and extraction does not read that vocabulary yet — two small headers written by hand, everything else machine-translated. The fuzz target stays honest too: it has no `main` of its own (afl provides it), so it fails the link exactly as it should.

## xz 5.6.3 — computed define names, quoted values, and the encoder vocabulary

xz is the tree where cmake's imperative nature bites hardest in the smallest
space: the encoder selection loop computes the define NAME per iteration —
`string(TOUPPER)` feeding `add_compile_definitions("HAVE_ENCODER_${ENCODER_UPPER}")`
— so the define vocabulary literally does not exist in any flat reading of the
file. Three extraction truths fell here, each one general:

- **foreach loop variables are bindings, not variables.** Inside a rolled loop
  the membership test `if(ENCODER IN_LIST SUPPORTED_FILTERS)` has no static
  answer at all — convicting the literal name stripped every iteration body
  before unrolling could materialize it. Rolled-loop variables are now
  protected exactly, and unrolled iterations substitute the value textually.
- **define-spelling scans read the unrolled + sequentialized text.** The
  per-iteration `string(TOUPPER)` chain only materializes under ordered
  evaluation; `HAVE_ENCODER_LZMA1` and the whole encoder/decoder family now
  emit into the manifest as literals.
- **quoted define values with spaces survive whole.** `PACKAGE_NAME="XZ Utils"`
  is one define whose value is a string literal — whitespace tokenization must
  respect the quotes, and the payload quotes must reach the compile line or
  every printf in the tree concatenates string fragments into garbage.

The result: `liblzma.a` builds with the real encoder vocabulary and compresses
plus decompresses roundtrip-exact through a consumer binary, and the xzdec CLI
builds and **decodes a genuine xz stream produced by python-lzma** — full
interop, zero edits, zero compile errors. The NLS chain — the last documented
remainder — closed with the deepest evaluator fix yet: xz's cascade
`if(ENABLE_NLS AND NOT GETTEXT_FOUND AND NOT EXISTS ...) set(ENABLE_NLS OFF)`
is *self-referential*, and the scan-evaluate fixpoint oscillated on it because
applying the mutation strips the very region that produced it. Real cmake
never re-evaluates — it executes top to bottom exactly once — and the
sequential program-order fact walk now reproduces exactly that, so the cascade
resolves OFF the way upstream's own configure decides.

## zstd 1.5.7 — assembly in the tree, one honest line

[zstd](https://github.com/facebook/zstd) is a harder case than lz4: the Huffman decoder ships hand-written x86-64 assembly (`lib/decompress/huf_decompress_amd64.S`) that the C side references — projects like this were unadoptable before assembly sources became first-class.

```console
$ curl -sL https://github.com/facebook/zstd/archive/refs/tags/v1.5.7.tar.gz | tar xz
$ cd zstd-1.5.7 && clap init --adopt .
Created clap.toml adopting 57 existing source file(s)
  …
derived include directories from the tree's headers: lib — written into includes so quoted includes across directories compile
$ echo 'exclude_sources = ["zlibWrapper/*.c"]' >> clap.toml
$ clap build
Built zstd-1.5.7 with zig (private)
$ cat lib/common/*.c lib/compress/*.c > big.bin && ./zstd-1.5.7 big.bin
big.bin              : 21.56%   (   898 KiB =>    193 KiB, big.bin.zst)
$ ./zstd-1.5.7 -q -d -f big.bin.zst -o out.bin; cmp big.bin out.bin && echo identical
identical
$ ./zstd-1.5.7 --version
*** Zstandard CLI (64-bit) v1.5.7, by Yann Collet ***
```

The one line is honest boundary, not a hack: `zlibWrapper/` is an optional shim that wraps *external* zlib — nothing in the zstd tree provides those symbols, because they are not zstd. The makefile links real zlib when building the gz-enabled CLI; adoption writes the baseline and one glob exclude drops the shim. Assembly needed zero configuration: the `.S` file was discovered, compiled without a language-standard flag and linked like any other unit.

## google/benchmark 1.9.1

`git clone --depth 1 --branch v1.9.1 https://github.com/google/benchmark.git`, `clap init --adopt .`, `clap build .` — zero edits, zero compile errors. `libbenchmark.a`/`libbenchmark_main.a` archive; consumer evidence: a `BENCHMARK`-registered benchmark executes through the clap-built archives, the harness detecting host CPU topology and caches correctly.

## quickjs-ng 0.10.0 (partial)

`git clone --depth 1 --branch v0.10.0 https://github.com/quickjs-ng/quickjs.git`, `clap init --adopt .`, `clap build .` — zero edits. Thirteen targets extract; `libqjs.a` archives, the `hello` binary executes JavaScript end-to-end (prints its greeting), the `qjsc` compiler builds. Honest remainder: the `qjs` interpreter link pulls an optional `mimalloc-static` the host does not carry (the canonical optional-dependency over-include class), and the interpreter's `main` unit sits behind configure-time generation.

## glfw 3.4 (partial)

`git clone --depth 1 --branch 3.4 https://github.com/glfw/glfw.git`, `clap init --adopt .` — zero edits, correct platform selection: win32/cocoa units drop on linux exactly as cmake configures them (the cmake_dependent_option resolution), x11/wayland stay. Honest remainder: the validation host carries X11 dev headers but not wayland — real cmake configure fails identically there, so the adoption truthfully cannot do better.

## double-conversion 3.3.0

`git clone --depth 1 --branch v3.3.0 https://github.com/google/double-conversion.git`, `clap init --adopt .`, `clap build .` — zero edits, zero compile errors. `libdouble-conversion.a` archives; consumer evidence: `StringToDoubleConverter` parses `3.14159` and `DoubleToStringConverter::EcmaScriptConverter` formats `2.718281828` correctly through the clap-built archive.

## c-blosc 1.21.5

`git clone --depth 1 --branch v1.21.5 https://github.com/Blosc/c-blosc.git`, `clap init --adopt .`, `clap build .` — zero edits, zero compile errors, eleven targets including the internal zlib. `libblosc_static.a` archives; consumer evidence: `blosc_compress`/`blosc_decompress` roundtrip 1000 bytes to 534 (LZ4+shuffle) byte-identical through the clap-built archive.

## libpng 1.6.44

`git clone --depth 1 --branch v1.6.44 https://github.com/pnggroup/libpng.git`, `clap init --adopt .`, `clap build .` — zero edits. Ten targets extract including the png_shared/png_static pair and the test binaries; the shared library carries libz in DT_NEEDED, pngvalid/pngtest link through the propagated system-library closure, and the upstream validation suite passes: `pngvalid --standard` exits 0, `pngtest contrib/pngsuite/basn0g01.png` parses a real PNG exit 0.

## lz4 1.10.0 as a multi-target project — the lib/programs shape, declared honestly

lz4's real shape is a static library and a CLI linking it — the makefile knows, and now clap.toml can say it. Twenty lines of configuration, zero edits to the tree, verified end to end:

```toml
[[targets]]
name = "lz4lib"
artifact = "static"
sources = ["lib/*.c"]
includes = ["lib"]

[[targets]]
name = "lz4"
sources = ["programs/*.c"]
includes = ["lib"]
link = ["lz4lib"]
```

```console
$ clap build
Built bin/liblz4lib.a with zig (private)
Built bin/lz4 with zig (private)
$ cat lib/*.c > big.bin && ./bin/lz4 -q -f big.bin big.zst
$ ./bin/lz4 -q -d -f big.zst out.bin && cmp big.bin out.bin && echo identical
identical
$ ./bin/lz4 --version
*** lz4 v1.10.0 64-bit single-thread, by Yann Collet ***
```

The `link` edge resolves to the exact archive the sibling build produced — the same tree cross-compiles to windows with `--profile windows-x86_64` and links `liblz4lib.lib` with no flag surgery.


## jq — zero-edit, real JSON processing end-to-end

jq is the autotools stress test people actually reach for: m4-indirected
versioning, generated headers everywhere, a hand-written dtoa needing an
endianness define, per-program source lists hidden behind variable
indirection. adoption reads all of it:

- `src/version.h` and `src/config_opts.inc` are makefile-generated files the
  git tree never ships — synthesized exactly as the makefile rules specify
  (the version resolves through `git describe`, which is upstream's own
  primary path), and `src/builtin.inc` is the sed stringification of
  `builtin.jq` performed once at adoption time
- `AC_C_BIGENDIAN` is fixed vocabulary: the probe compiles against the
  target compiler, so `-DIEEE_8087` lands on the compile line and jv_dtoa.c
  — David Gay's dtoa, which refuses to compile without exactly one
  endianness define — builds clean
- automake `_SOURCES` variable indirection resolves (`libjq_la_SOURCES =
  ${LIBJQ_SRC}`), and the example programs the default build never compiles
  drop out instead of link-colliding their mains with the real one

the clap-built binary answers real queries: `echo '{"a":42}' | jq .a`
prints 42, and `--version` reports `jq-1.7.1` — the describe-derived
string, not a placeholder.

## nano — one frontier error remaining

nano adopts with the full generated-header chain: `revision.h` synthesized
empty exactly as the makefile's no-git fallback specifies (every consumer
is ifdef-guarded), the autoheader template carries the package substitution
family (`VERSION`, `PACKAGE_STRING` — the names units printf), and
`-DHAVE_CONFIG_H` rides the compile line the way automake's DEFS always
intended. one honest error remains: `NANO_REG_EXTENDED` is a value-carrying
define whose value is a shell variable selected by a compile probe —
connecting probe outcomes to shell-variable branch selection is the next
procedural frontier, and it is named here rather than guessed.


## sqlite3 amalgamation — zero-edit, database operations verified

sqlite is the most deployed C library in existence, and the amalgamation
tarball is what its users actually adopt: two files, no build system of
its own. heuristic adoption compiles both units clean with zero errors —
and the clap-compiled object itself answers real database operations:
in-memory database, table creation, insert, `SELECT` returns the correct
row through the full parser/planner/vdbe stack (`sqlite 3.51.1 select: 42`).

the one review edit the heuristic cannot make: `shell.c` carries the CLI's
`main` and `sqlite3.c` the library — adoption sees two files and builds
one archive, while the real project separates them into library plus CLI.
splitting the target is exactly the class of decision the review step
exists for.


## libsodium — zero-edit, consumer roundtrip

libsodium is the modern crypto baseline — a large flat tree of C units
with no generated sources in its git checkout. adoption extracts and
builds it with zero hand edits: the static archive compiles clean, and a
consumer program linking against it initializes the library and reports
the correct primitive constants (`crypto_secretbox_keybytes` = 32,
`crypto_hash_sha256_bytes` = 32).


## zlib 1.3.1 — configure-time feature detection against real cmake templates

The most linked C library in existence, adopted through the configure machinery. zlib's `zconf.h.cmakein` is a real cmake template — `#cmakedefine Z_HAVE_UNISTD_H` gates whether `gzlib.c` may call `lseek`, and getting it wrong is not a warning but a hard error under ISO C99.

```toml
[project]
name = "zlib"
artifact = "static"
includes = ["."]
sources = ["adler32.c", "compress.c", "crc32.c", "deflate.c", "gzclose.c", "gzlib.c", "gzread.c", "gzwrite.c", "infback.c", "inffast.c", "inflate.c", "inftrees.c", "trees.c", "uncompr.c", "zutil.c"]

[[configure]]
input = "zconf.h.cmakein"
output = "zconf.h"

[[check]]
include = "unistd.h"
var = "Z_HAVE_UNISTD_H"

[[targets]]
name = "minigzip"
artifact = "exe"
sources = ["test/minigzip.c"]
link = ["zlib"]

[[targets]]
name = "zlib"
```

The proof is the gzip format itself, which does not forgive: `minigzip` compressed real data and python's gzip module read it back **byte-identical**. The windows cross-build produced `minigzip.exe` which compressed under wine into streams system gzip read back byte-perfect — compile-only probes answering correctly for a target that never executes on the host. The adoption also surfaced two real bugs fixed in the same wave: configure's parse block clobbering the project's `output_value` in shared scope, and `link` resolving archives without flowing the sibling's includes into the consumer compile.

## redis 7.2.4 — the whole dependency wave against a real server

redis is the hardest adoption shape in the tree so far: 94 server translation units, four vendored libraries that are *not* clap projects (lua, hiredis, hdr_histogram, fpconv, linenoise), a shell-script codegen step, and a multi-binary layout. The whole thing builds from one `clap.toml` and answers the real protocol:

```toml
[project]
name = "redis"
sources = [ /* the 93 server units from the makefile's REDIS_SERVER_OBJ */ ]
includes = ["../deps/lua/src", "../deps/hiredis", "../deps/hdr_histogram", "../deps/linenoise", "../deps/fpconv"]
defines = ["_GNU_SOURCE"]
libraries = ["m", "pthread", "dl"]
std = "c11"
unity = true

[dependencies]
lua = { path = "../deps/lua" }
hiredis = { path = "../deps/hiredis" }
hdr = { path = "../deps/hdr_histogram" }
fpconv = { path = "../deps/fpconv" }
linenoise = { path = "../deps/linenoise" }

[[generate]]
output = "release.h"
command = "sh mkreleasehdr.sh"
inputs = ["mkreleasehdr.sh"]

[[targets]]
name = "redis-server"

[[targets]]
name = "redis-cli"
sources = [ /* the 17 cli units */ ]
```

```console
$ clap build
Built bin/redis-server with zig (private)
Built bin/redis-cli with zig (private)
$ ./bin/redis-server --port 7788 &
$ printf 'PING\r\n' | nc localhost 7788
+PONG
$ printf 'SET foo bar\r\nGET foo\r\n' | nc localhost 7788
+OK
$3
bar
$ ./bin/redis-cli --version
redis-cli 7.2.4
```

Every mechanism the dependency wave shipped earns its place in this one project:

- **Foreign adoption** wrote reviewable clap.toml files into all five vendored trees automatically — main()-carrying units (lua.c, luac.c, hiredis's test.c) dropped out as designed. Two trees needed one review edit each, which is exactly the workflow: lua's `etc/` holds meta-files that are not the library (all.c is a hand-written unity build!), and redis's vendored hdr_histogram needs `-DHDR_MALLOC_INCLUDE` pointing at redis's own allocator shim.
- **`[[generate]]`** drives `mkreleasehdr.sh` — the generated header orders every compile behind it through the ninja graph, no manual dependency bookkeeping.
- **`unity = true`** compiles 94 units as 14 batches — and exposed the classic unity hazard in the wild: feature-test macros. anet.c defines them before its includes, but in a batch the first file's system headers already locked the feature set. The honest fix is project-level `-D_GNU_SOURCE`, which is what most glibc-targeting projects do anyway.
- **`clap.toml` beats `CMakeLists.txt`** — hiredis ships both, and before this fix the cmake path silently drove adopted trees into ancient `cmake_minimum_required` failures.
- **per-target `pch = false` / `unity = false`** exist because of this exact tree: redis-cli.c re-declares statics (`dictSdsHash` and friends) that server.h exports non-static, so pre-including the server pch — or batching the cli units — into the cli target is a compile error *in upstream's own code*, not a clap opinion. The cli target opts out of both; the server keeps them. Full cold build of server+cli+deps lands in about two seconds with pch on versus 2.1 without — pch matters less here than in template-heavy C++ (4.3x there) because redis is C and unity already amortizes the prologue, and the docs say so rather than inflating the number.


## lz4 1.10.0 — a multi-directory production tool, zero edits


[lz4](https://github.com/lz4/lz4) is the canonical lib/programs-shaped C project: the library in `lib/`, the CLI in `programs/`, glued by a makefile passing `-Ilib`. Exactly the shape adoption used to miss.

```console
$ curl -sL https://github.com/lz4/lz4/archive/refs/tags/v1.10.0.tar.gz | tar xz
$ cd lz4-1.10.0 && clap init --adopt .
Created clap.toml adopting 12 existing source file(s)
  lib/lz4.c
  programs/lz4cli.c
  …
Review the list, then: clap build .
$ cat clap.toml | grep includes
includes = ["lib"]
$ clap build
Built lz4-1.10.0 with zig (private)
$ cat lib/*.c > bigfile.bin && ./lz4-1.10.0 -f bigfile.bin bigfile.lz4
Compressed 346375 bytes into 123772 bytes ==> 35.73%
$ ./lz4-1.10.0 -f -d bigfile.lz4 roundtrip.bin
bigfile.lz4                    : decoded 346375 bytes
$ cmp bigfile.bin roundtrip.bin && echo identical
identical
```

No Makefile reading, no `-I` flags, no source list by hand: adoption recursed the tree, skipped the tests/examples/bench directories that are not part of the artifact, resolved every quoted include against the tree's headers and derived `includes = ["lib"]` on its own.

## SQLite — the most deployed database in the world

The [SQLite amalgamation](https://www.sqlite.org/download.html) is a single
translation unit of about 260,000 lines plus a shell. Zero build-system files,
zero flags — `clap init --adopt` discovers both sources on its own:

```console
$ unzip sqlite-amalgamation-3510100.zip && cd sqlite-amalgamation-3510100
$ clap init --adopt .
Created clap.toml adopting 2 existing source file(s)
  shell.c
  sqlite3.c
Review the list, then: clap build .
$ clap build
Checking and building 2 source file(s) with zig...
Built ./sqlite-amalgamation-3510100 with zig (private)
```

About seven seconds for the debug build on an 8-core Linux VM. The result is a
working database shell, verified against real SQL:

```console
$ echo 'SELECT sqlite_version(); CREATE TABLE t(x); INSERT INTO t VALUES (42); SELECT x*2 FROM t;' | ./sqlite-amalgamation-3510100
3.51.1
84
```

No `configure`, no `Makefile`, no Tcl — the pinned toolchain already provides
everything the amalgamation needs. Explicit-file invocation works too when you
do not want a project: `clap build sqlite3.c shell.c -o sqlite3 --profile release`.

## Lua — a complete language interpreter

Lua ships as plain C89 sources with a hand-written Makefile. CLAP does not
need the Makefile:

```console
$ tar xzf lua-5.4.8.tar.gz && cd lua-5.4.8/src
$ clap build lapi.c lauxlib.c lbaselib.c lcode.c lcorolib.c lctype.c ldblib.c \
    ldebug.c ldo.c ldump.c lfunc.c lgc.c linit.c liolib.c llex.c lmathlib.c \
    lmem.c loadlib.c lobject.c lopcodes.c loslib.c lparser.c lstate.c \
    lstring.c lstrlib.c ltable.c ltablib.c ltm.c lua.c lundump.c lutf8lib.c \
    lvm.c lzio.c -o lua --profile release
Checking and building 34 source file(s) with zig...
Built ./lua with zig (private)
```

About 4 seconds, incremental rebuilds are near-instant thanks to the object
cache. The interpreter runs immediately:

```console
$ ./lua -e 'print("lua says: "..(2+3))'
lua says: 5
```

The adoption path works too — point `clap init --adopt` at an unpacked release
tree and it writes only clap.toml around the discovered sources. The Lua tree
ships two entry points (lua.c for the interpreter, luac.c for the compiler) —
and since multi-target projects exist, the honest layout declares all of it:
the interpreter and the compiler linking one shared static library, exactly
what the makefile knows. Verified against lua-5.4.7 end to end — bytecode
compiler and interpreter both real:

```toml
[[targets]]
name = "lualib"
artifact = "static"
sources = ["src/*.c"]
exclude_sources = ["src/lua.c", "src/luac.c", "src/onelua.c"]

[[targets]]
name = "lua"
sources = ["src/lua.c"]
link = ["lualib"]

[[targets]]
name = "luac"
sources = ["src/luac.c"]
link = ["lualib"]
```

```console
$ clap build
Built bin/liblualib.a with zig (private)
Built bin/lua with zig (private)
Built bin/luac with zig (private)
$ ./bin/lua -e "print('hello from lua', 2^10)"
hello from lua	1024.0
$ echo 'return 1+1' > chunk.lua && ./bin/luac -o chunk.out chunk.lua && ls chunk.out
chunk.out
```

The single-artifact adoption still works when that is what the tree is:

```console
$ clap init --adopt .   # then remove src/luac.c from sources
$ clap build
Checking and building 33 source file(s) with zig...
Built ./lua-5.4.7 with zig (private)
$ ./lua-5.4.7 -e "print('hello from lua', 2^10, string.format('%.3f', math.pi))"
hello from lua	1024.0	3.142
$ ./lua-5.4.7 -v
Lua 5.4.7  Copyright (C) 1994-2024 Lua.org, PUC-Rio
```

## tmux 3.4 — autoconf's other half, the @DEFS@ shape

tmux is the canonical autotools terminal application — and it never substitutes a config.h. The probes feed `-DHAVE_*` flags straight onto the compile line through `@DEFS@`, the sources test `#ifdef` against nothing but the command line. Adoption now reads this shape directly:

```console
$ clap init --adopt .
Created clap.toml adopting 151 existing source file(s)
$ grep -c '\[\[check\]\]' clap.toml
54
```

**54 probes extracted from the real configure.ac** — `AC_CHECK_HEADERS`, `AC_CHECK_FUNCS`, `AC_REPLACE_FUNCS`, and the library cousins `AC_SEARCH_LIBS`/`AC_CHECK_LIB` that probe a function *through* a library (`forkpty` lives in libutil; a plain function probe false-negatives because `-lutil` never reaches the default link). Since the tree ships no template, every check writes `define = true` — the compile-line output shape the tree means.

Two honest boundaries the tree itself draws:

- **Function probes use autoconf's own link semantics** — a deliberate fake declaration, never execution — because `flock` lives in `sys/file.h` and configure.ac never tells you that. A strict-prototype probe is wrong for every function no default header declares.
- **platform-named units are no longer a review edit at all** — `osdep-linux.c`/`osdep-darwin.c` name their platform in the filename, so adoption writes them into the platform source tables directly: posix/unix aliases land in both unix tables, and platforms clap does not target (the BSDs, aix, sunos) drop out with a printed note rather than poisoning every build. What remains manual is only what is genuinely ambiguous — `osdep-unknown.c` is the fallback, not a platform.

```console
$ ./tmux-3.4 -V
tmux 3.4
$ ./tmux-3.4 new-session -d -s proof 'echo works'
# a real tmux server, running real sessions
```

**The full build works** — the units compile clean, the link closes, and the binary runs real sessions. What the automation now carries without a single hand edit: the makefile's own source selection (automake `*_SOURCES` with correct `EXTRA_` semantics — the `compat/*.[ch]` distribution glob never votes), 21 probe-conditional compat units wired straight out of `AC_REPLACE_FUNCS` so glibc-provided fallbacks simply never compile, the platform tables, the root include, `_GNU_SOURCE` out of `AC_USE_SYSTEM_EXTENSIONS`, the pkg-config modules out of `PKG_CHECK_MODULES` (libevent/ncurses write themselves; libutf8proc and libsystemd print as a review note), the probe-chain link libraries, and the pkg-integration unit gates — `compat/systemd.c` compiles exactly when libsystemd is present, so its missing-header failure class is gone entirely. The review edits that remain are the genuinely ambiguous tail: the off-by-default sixel units removed (an upstream `--enable-sixel` feature toggle — honestly outside static extraction), configure-custom probes (`getdelim`, `curses.h`, `HAVE_B64_NTOP`) and the `TMUX_VERSION` define added by hand — and one genuinely interesting discovery at the bottom of the link: zig's lld cannot resolve glibc's *versioned* `__b64_ntop` through the shared libresolv, while the static archive links fine. That is a toolchain boundary, not a clap one, and the honest fix is one `link_flags` line pointing at `libresolv.a` — documented because every zig-cc user adopting autotools networking code will meet it.

- **`AC_SEARCH_LIBS` order matters**: the bare libc link answers first, candidate libraries chain on failure — `flock` lives in libc itself, and requiring libbsd for it false-negatives every system without one. Search-derived probes write `search = true`; `AC_CHECK_LIB` keeps through-this-library-only semantics.
## htop 3.3.0 — autotools, autoheader shape

htop is the canonical autoheader consumer: `configure.ac` declares
`AC_CONFIG_HEADERS([config.h])` but the git checkout carries no
`config.h.in` — autoheader generates it at autoreconf time. Every unit
does `#include "config.h"`, so heuristic adoption without a template
hard-errors on the first compile line.

Adoption synthesizes the template: the probe vocabulary extracted from
`configure.ac` is exactly what autoheader would emit as `#undef` lines,
so clap writes them into `.clap-templates/config.h.in` and configures
against it. The result is what a configure run produces — probe answers
against the target, not guesses.

The m4 macro layer reads now: htop's ncurses detection lives in
`m4_define`d helper macros (`HTOP_CHECK_LIB` nested fallback chains)
which clap expands with eager m4 semantics, so the ncursesw probes reach
the link line. `clap init --adopt` on the htop 3.3.0 tree compiles every
unit of the default linux build with **zero errors** and links the real
binary: `./htop --version` reports `htop 3.3.0` with the copyright
string configure substitution carried. The machine-readable details
behind that result: value-carrying literal defines (`COPYRIGHT`), the
autoconf directory family (`sysconfdir` and siblings), probe renames in
`AC_CHECK_HEADER` actions (`MAJOR_IN_SYSMACROS`), `AC_RUN_IFELSE` probes
read as compile-and-link truths (`HAVE_AFFINITY`), negated automake
conditionals with correct polarity (`if !HTOP_PCP` gates the pcp build
variant, not the default one), and platform-conditional source routing
(`linux/Platform.c` joins the linux build while the other platform
variants drop exactly like upstream's default never compiles them).

The honest remainder: the pcp build variant (`--enable-pcp`) gates
behind its feature flag and needs the performance-co-pilot headers clap
does not provide — opt-in, off by default, exactly as upstream.

## pcre2 10.44 — cmake, per-width compile model

pcre2 compiles the same core sources once per character width, spelling
the contract through `set_target_properties(... COMPILE_DEFINITIONS
PCRE2_CODE_UNIT_WIDTH=8)` and linking consumers against ALIAS-forwarded
bare names (`pcre2-8` for `pcre2-8-static`). Adoption reads both shapes:
the width define lands on the variant targets, the forwarder resolves
through either separator spelling, and the version truth comes straight
out of configure.ac's static `m4_define` lines — the same lines the
upstream cmake file regex-loops at configure time. `clap init --adopt`
builds the libraries with zero compile errors: libpcre2-8 and the posix
wrapper archive cleanly, and a consumer compiles and matches with correct
capture groups. The honest remainder is a conviction-consistency gap in
the test frontends: upstream's zero-edit default builds only the 8-bit
width, and the target extraction reads that exactly — but the configure
side still convicts the width options differently, so `SUPPORT_PCRE2_16/32`
land in config.h while the 16/32-bit libraries correctly stay absent and
pcre2test's link references them. The consistency gap between the two
evaluation paths is the named frontier.

## nano — autotools + gnulib

nano extracts and compiles nearly the whole tree (3 residual errors).
The remainder is gnulib machinery: `revision.h` is generated by the
release tooling, and gnulib module sources (`canonicalize-lgpl`,
`getdelim`, ...) enter through the gnulib submodule rather than the
tree itself — an external-dependency class, not an extraction gap.



## What this demonstrates

- **No per-project setup** — if it is C or C++, `clap build` compiles it.
- **Real optimization** — `--profile release` passes `-O2` class flags to the
  pinned Clang-based toolchain; these are production binaries, not toys.
- **Reproducibility** — the same pinned Zig/Clang version builds these
  projects bit-for-bit the same way on Windows, Linux, and macOS hosts.
- **Cross-compilation** — add `--profile windows-x86_64` and the same command
  produces a Windows `.exe` of SQLite or Lua from a Linux or macOS host.

Projects with their own generated build systems (autotools, CMake) can still
be driven through `clap build --backend cmake` where a project ships a
`CMakeLists.txt` — see [the CMake examples](https://github.com/BRATAN-CORP/clap/tree/main/examples/cmake).
libpng's configure story is the prebuilt-config class — cmake copies
`scripts/pnglibconf.h.prebuilt` into the binary tree with no substitution
at all. clap's configure_file extraction now strips the in-tree noise
prefixes (`${CMAKE_CURRENT_SOURCE_DIR}/`) off inputs and lands outputs in
the binary dir of the declaring cmake file — the tree root for libpng —
rather than next to the input:

```
$ clap init --adopt libpng-1.6.44 && clap build libpng-1.6.44
Created libpng-1.6.44/clap.toml translating 10 cmake target(s) natively
Built 3 target(s)
$ ls pnglibconf.h bin/libpng_static.a
pnglibconf.h  bin/libpng_static.a
$ ./pngtest
png written, version: 1.6.44   # real 79-byte PNG written through png_write_row
```
expat's configure story is the probe-driven class — the one the cmake
frontier documentation named as the wall. `ConfigureChecks.cmake` probes
eleven headers and five symbols through cmake's fixed-vocabulary module
commands, `test_big_endian` selects BYTEORDER, the shy-set macro idiom
declares every option through a user macro wrapping cache-form set(), and
`expat_config.h.cmake` consumes the lot through cmakedefine lines. clap
now reads all of it: probe extraction emits `[[check]]` entries that
answer at build time against the target toolchain, the conditional
evaluator understands cache-form options, string-literal comparisons,
the fresh-configure DEFINED answer and CMAKE_SYSTEM_PROCESSOR, and the
iterative evaluation resolves assignment-fed conditionals like expat's
unicode chain. assignments inside probe-dependent branches never become
substitution facts — `set(off_t long)` lives inside `if(NOT HAVE_OFF_T)`,
and writing it unconditionally would break the system headers:

```
$ clap init --adopt libexpat-R_2_6_4/expat && clap build expat
Created expat/clap.toml translating 5 cmake target(s) natively
configured expat_config.h          # 25 defines — BYTEORDER 1234, XML_CONTEXT_BYTES 1024
Built 3 target(s)
$ ./bin/xmlwf valid.xml && echo ok ; ./bin/xmlwf broken.xml
ok
broken.xml:2:0: no element found   # exit 2 — expat's own checker, correct answer
```
brotli's shape exercises the list-composition half of cmake: sources glob
recursively per directory, the link contract travels as a variable-held
list (`target_link_libraries(brotli ${BROTLI_LIBRARIES})` — cmake semantics
expand every item as its own edge), and the platform defines chain through
`elseif` arms. all three read now — plus `Makefile.inc`, the make-syntax
source-list shape curl and libssh2 share, which extracts as directory-local
variables:

```
$ clap init --adopt brotli-1.1.0 && clap build brotli-1.1.0
Created brotli-1.1.0/clap.toml translating 4 cmake target(s) natively
Built 4 target(s)
$ ./bin/brotli -f payload.txt -o payload.br && ./bin/brotli -d -f payload.br -o back.txt
$ cmp payload.txt back.txt && echo byte-identical
byte-identical
```

## zopfli — gzip interop with the canonical fast-path shape

zopfli is the shape that exercises real-world C most honestly: its
match loop loads machine words at arbitrary byte offsets, the
compression fast path universal in systems C. builds zero-edit — four
targets, both binaries — and the evidence is interoperation:

```
$ clap init --adopt zopfli && clap build zopfli
Created zopfli/clap.toml translating 4 cmake target(s) natively
Built 4 target(s)
$ ./bin/zopfli --gzip payload.txt
$ python3 -c "import gzip; print(gzip.open('payload.txt.gz','rb').read())"
zopfli test payload zopfli test payload
```

## pugixml — zero-edit, the consumer roundtrip answers correct

pugixml builds with no review edits: the static archive compiles clean
and a linked consumer parses with correct attribute typing. the single
remainder is the fuzz target — `fuzzer/FuzzedDataProvider.h` is
libFuzzer's own header, an external dependency boundary exactly like
nghttp2's apps layer.

```
$ clap init --adopt pugixml && clap build pugixml
Created pugixml/clap.toml translating 2 cmake target(s) natively
Built 1 target(s)
$ ./consumer   # links libpugixml-static.a
pugixml roundtrip ok
```

## libuv — the event loop library builds and runs

libuv is the event-loop substrate of Node.js and the deepest
conditional-composition tree in the validated set: twenty-one
platform-gated `list(APPEND)` blocks compose the source list, and the
feature options derive their defaults through the if/else override
idiom (`option(X "doc" ${var})`). both libraries build — shared and
static — plus the test runners, and a linked consumer runs the loop:

```
$ clap init --adopt libuv && clap build libuv
Created libuv/clap.toml translating 5 cmake target(s) natively
Built 4 target(s)
$ ./consumer   # links libuv_a.a, arms a timer on the default loop
libuv event loop ok: timer fired, uv version 1.53.1-dev
```

the honest remainder: the benchmark target's test-file composition
(2 units of 211) duplicates `main` against the test runner shape —
the library targets themselves are exact.

## zlib 1.3.1 — gzip compatibility

Run this from the parent of the unpacked `zlib/` tree:

```bash
clap init --adopt zlib && clap build zlib
```

CLAP 0.171.0 on Linux translated four targets from zlib 1.3.1: `zlib`,
`zlibstatic`, `example` and `minigzip`. With a local `payload.txt`, verify the
result using Python's independent gzip reader:

```bash
zlib/bin/minigzip < payload.txt > payload.gz
python3 -c "import gzip, pathlib; assert gzip.decompress(pathlib.Path('payload.gz').read_bytes()) == pathlib.Path('payload.txt').read_bytes()"
```

## tinyxml2 11.0.0 — parse, print and read back

```bash
clap init --adopt tinyxml2 && clap build tinyxml2
```

For this release, CLAP 0.171.0 on Linux built `bin/libtinyxml2.a`, not
`xmltest`. A separate C++ consumer linked against that archive parsed an XML
document, read an integer attribute, printed the document and parsed the same
value back.

## json-c — probe-renamed configuration end to end

json-c writes its public config header in the rename idiom: probes answer
`HAVE_INTTYPES_H`, and the template consumes `JSON_C_HAVE_INTTYPES_H`,
mapped through `if(HAVE_INTTYPES_H) set(JSON_C_HAVE_INTTYPES_H 1)` — the
canonical cmake pattern with no else arm, where probe-false means the
variable simply never exists. The adoption layer now reads all three
shapes of this idiom: the explicit 1/0 else, the bare no-else form, and
the value-carrying form where the probe gates a non-boolean — json-c maps
`HAVE___THREAD` onto `SPEC___THREAD` as `__thread` (with a platform-dead
`elseif(MSVC)` alternative), and the manifest carries it as a conditional
substitution that resolves per-target at build time. The cmakedefine
decision itself resolves nested probe references, which is what makes a
renamed `#define`/`#undef` honest in both directions.

```
$ clap init --adopt json-c && clap build json-c
Created json-c/clap.toml translating 3 cmake target(s) natively
Built 3 target(s)
$ ./consumer   # links libjson-c.a, parses {"a":[1,2,3],"b":"hi"}
json-c roundtrip ok: { "a": [ 1, 2, 3 ], "b": "hi" }
```

## curl — the composition frontier, mapped

curl 8.x is the deepest cmake tree in the validated set and now the best
map of where the machinery ends. What reads today: the canonical source
list lives in `lib/Makefile.inc` in make syntax with nested `$(VAR)`
composition (193 files, expands exactly), object-library composition
through list variables (`list(APPEND LIB_OBJECTS $<TARGET_OBJECTS:x>)`
feeding the final `add_library`) resolves into link edges, and the
configure template's `${SIZEOF_*_CODE}` fragments — cmake CheckTypeSize's
generated `#define` lines — substitute from the compile-only width probes.
Six targets translate natively including the curl tool itself, and the
bulk of the library units compile.

What honestly remains: curl accumulates its probe include list through
`check_include_file_concat_curl` — a project macro that appends each
discovered header into `CURL_INCLUDES` *inside the probe logic*, so the
symbol probes (`HAVE_RECV` and family) are probe-dependent in their very
questions, not just their answers. That is a build-time conditional
evaluator of full cmake semantics — the named frontier, same class as
libgit2's feature selection. Progress since: the socket-probe family now reads — `list(APPEND)`
accumulation resolves through the sequential evaluator with exact
cmake quote semantics, accumulated probe headers tolerant-filter at
build time, and `HAVE_RECV` answers correctly. What honestly remains
is the RECV_TYPE_ARG/SEND_TYPE_ARG family: curl iterates type
candidates *inside probe logic* (compile-test each type, keep the one
that works), which is probe-iteration in the questions themselves.

**Update — the typedef chain breaks through.** Three more extraction truths
fell, all general. `check_type_size` probes now carry *positional* context:
`CMAKE_EXTRA_INCLUDE_FILES` and `CMAKE_REQUIRED_INCLUDES` obey exact cmake
semantics (`set` replaces, `list(APPEND)` accumulates), so the `curl_off_t`
width probe compiles through the project's own `curl/system.h` with the
project include root on the compile line — exactly the way curl sequences it.
And the `<VAR>_CODE` fragment — the `#define` line cmake's CheckTypeSize
module generates — materializes at configure emission:
`#define SIZEOF_CURL_OFF_T 8` now renders into `curl_config.h` verbatim.
Compile errors dropped 272 to 30; what remains is honest external boundary —
libpsl absent on the host, nghttp2 as an external dependency, the `curlx_dynbuf`
visibility chain, and the documented unguarded-`find_package(X REQUIRED)`
emulation class.

**Update — the single-configuration fix.** The deepest correctness bug
hiding in the curl tree turned out to be clap's own, not curl's:
multi-target builds re-ran configure per target, so `curl_config.h`
regenerated three times in one build and compile units drew whichever
generation their scheduling met — forty of the forty-eight errors were
units reading `${SIZEOF_CURL_SOCKET_T_CODE}` as a literal mid-rewrite.
cmake configures a tree once, and now so does clap: probe answers and
configure outputs compute on the first target and siblings reuse them.
Compile errors fell 48 → 12; the remainder is the documented frontier —
`CURL_CA_PATH`-style autodetect chains (cmake probes the host filesystem
for CA paths through `if(EXISTS)` logic) and framework-link feature
selection.

**Update — the conditional-evaluation wave.** Two linked fixes in how
clap evaluates cmake conditionals pushed the remainder down further:
compound evaluation now short-circuits the way cmake does (`FALSE AND x`
is false regardless of what x is — the win32-only branch of curl's
library accumulation was surviving into linux extraction because an
unresolvable conjunct was rescuing the whole branch), and the cross-file
inheritance capture reads the conditionally-evaluated text exactly like
the target scan does, so dead-platform libraries no longer enter
`CURL_LIBS` at all. The linux link line is clean of CoreFoundation,
CoreServices and wldap32 entirely. Then the fragment-probe frontier
itself fell: `curl_internal_test` turned out to be `try_compile` of a
guard-collection file — CurlTests.c holds every test program behind
its own ifdef and `-DTESTNAME` selects one — which translates exactly
into a source probe with the selector pre-defined. The whole unix
feature-test family (nonblocking-io flavors, strerror_r flavor
detection, gethostbyname variants) now answers at build time, compile
errors stand at 3, `libcurltool.a` archives and the `curlinfo` tool
binary links. The named remainder is down to one line: the CA-path
autodetect chain — curl probes the host filesystem through foreach +
`if(EXISTS)` + cache-variable unset/set chains whose final value flows
into `CURL_CA_PATH` — plus the `find_package(LDAP)` module chain that
decides `CURL_DISABLE_LDAP` procedurally: procedural configure-time
logic, one class, documented here rather than hidden.

libgit2 shares the composition half of this frontier and now shows it
clearly: the util/object libraries build (`libutil.a` plus five more
dep archives), the composition chains resolve — what remains is
libgit2's procedural feature selection (`CRYPT_OPENSSL`/`mbedtls`/
regex-backend detection inside cmake modules), the same named class.

## utf8proc — the single-target library shape end to end

utf8proc 2.9.0 adopts with every unit voting and the library builds clean;
a consumer decoding "Hello" through `utf8proc_iterate` reads back the right
codepoint. The smallest cmake trees are now zero-review adoptions.

## yyjson — zero-edit adoption, now a curated pin

yyjson 0.10.0 adopts with one target and zero compile errors; the
`yyjson_read`/`yyjson_mut_write` roundtrip passes byte expectations
(sum aggregation across a parsed array serializes back correctly).
The declarative pin flow was verified end-to-end as well: a fresh
scaffold, `clap add yyjson`, build and run print the same passing
roundtrip against the curated pin.

## libsodium — 126 units of real cryptography through autotools adoption

libsodium 1.0.20 adopts its whole library — 126 units through the
autotools extraction — and the archive compiles clean. A consumer linking
it computes `crypto_generichash` over "abc" and the blake2b digest matches
the reference — with zero review edits: `AC_INIT`'s version and the
`AC_SUBST`-exported shell constants substitute through the static
extraction, and exported-but-conditionally-assigned variables expand
empty exactly the way autoconf's default path means.
## snappy — the ${VAR} template dialect and probe-copy constants

snappy 1.2.1 exercises two shapes nothing else in the validated set had:
its public stubs header writes probe outcomes straight into preprocessor
expressions through cmake's `${VAR}` substitution spelling (not the @VAR@
form), and the values arrive through copy assignments —
`set(HAVE_SYS_UIO_H_01 ${HAVE_SYS_UIO_H})` — that rename probe outcomes
for preprocessor consumption. libsnappy.a builds and a consumer
round-trips compression correctly.
## zstd frugal — set_property compile definitions

zstd's frugal variant carries its compile definitions through
`set_property(TARGET ... APPEND PROPERTY COMPILE_DEFINITIONS "A;B")`
rather than target_compile_definitions — without the extraction the
frugal binary links against bench symbols that its sources were
supposed to compile out. Both spellings now feed the same per-target
define tables; zstd-frugal links and the round-trip stays byte-exact.
## expat tests — variable-held foreach lists and the -D prefix

expat's test targets receive XML_TESTING inside
`foreach(_target ${_EXPAT_TEST_TARGETS})` — a variable-held list — and
write the define with a leading `-D`. By the definitions scan the
variable vocabulary is complete, so variable-held loops unroll there,
and the `-D` prefix strips the way cmake strips it. expat now builds
every extracted target including the test runners.

The upstream test runner built this way passes its own suite:
**3624 checks, 0 failures** — the strongest evidence class available,
the library's own authors' tests executing against a clap-built binary.
## freetype — font rasterization end to end

freetype 2.13.3 adopts with zero review edits: 48 of 51 units vote,
libfreetype.a builds, and a consumer initializes the library, loads
DejaVuSans, and rasterizes the glyph 'A' to a real bitmap — actual font
rendering, the strongest evidence class short of the upstream suite.
## cmocka — compile-options defines and valueless cache knobs

cmocka carries HAVE_CONFIG_H inside `target_compile_options` rather
than the definitions spelling, and gates its platform shim behind
`set(X CACHE PATH "doc")` — a valueless cache declaration that cmake
truthiness reads as false. Both shapes now extract correctly: the
library builds and a consumer runs real cmocka test groups green.
## libjpeg-turbo — the growth budget and the emission cutoff

libjpeg-turbo 3.0.4 surfaced three honest extraction limits at once.
Adoption used to hang: the benchmark generation nests foreach loops
three deep with bodies in the tens of kilobytes, and a faithful static
unroll explodes combinatorially — loops past the growth budget now
stay rolled, and adoption completes in seconds (48 targets translated).
Link edges now validate against the targets the manifest actually
writes — extraction saw turbojpeg but the twelve-target emission
cutoff dropped it, leaving references validation rejected; the cutoff
itself rose to 64 because real trees carry dozens of legitimate
targets. What honestly remains manual: the version-number padding is
procedural string formatting (a user function zero-padding digits),
and the 12/16-bit object-library composition behind $<TARGET_OBJECTS>
generator expressions — both documented review-step classes.
## snappy revisited — C++ probes and the comment-stripping trap

snappy's intrinsic probes are C++ translation units — check_cxx_source_compiles
now extracts with lang = "cxx" and compiles through the C++ driver, since
a C compile answers false for the wrong reason. worse, the probe scan ran
over the comment-stripped text whose # handling destroys preprocessor
lines inside the snippets — every probe's #include silently vanished.
probe sources now scan the raw text. libsnappy.a builds with correct
intrinsic detection and compression round-trips byte-exact.

### fmt — extraction correct through `cmake_parse_arguments`, compile blocked by upstream header hygiene

fmt 11.x dispatches its library sources through `add_module_library`, a project
function that parses its arguments with the fixed cmake vocabulary command
`cmake_parse_arguments`. The extraction now evaluates that command exactly —
options bind TRUE/FALSE, one-value and multi-value keywords bind their token
lists — and the inlined body yields the correct fallback source set
(`src/format.cc`, `src/os.cc`; the module interface `src/fmt.cc` correctly
excluded). The confidence gate honestly passes the tree through regardless,
because fmt's gtest-based test suite does not translate and dominates the
unit vote — the library target itself extracts cleanly. Compiling the correct
source set then surfaces an upstream header-hygiene boundary rather than an
extraction gap: `format.h` uses `malloc`/`free` without including `<cstdlib>`,
relying on transitive includes that glibc/libc++ happen to leak but zig's
bundled libc++ does not — one forced include (`-include cstdlib`) compiles
clean, proving the boundary is the header assumption, not the translation.

### leveldb — the database roundtrip

leveldb (google's embedded kv store) adopts natively — three targets translate
with 62 of 69 units voting — and the static library builds end to end. A
consumer opening a real database, writing `key → value` and reading it back
roundtrips correctly. The adoption surfaced two extraction gaps the tree
genuinely exercises: `configure_file` output locations routed through
variable-held path components (`${PROJECT_BINARY_DIR}/${LEVELDB_PORT_CONFIG_DIR}/...`,
where the variable is a statically-knowable path constant) now resolve through
the capture, and the capture itself learned that slashes are legitimate in
scalar constants exactly because paths are what configure output locations
are made of. The test suite target correctly stays a validation boundary —
it links gtest/gmock, an external dependency no adoption can conjure.

### libgit2 — extraction reaches the deps, object-composition indirection is the frontier

libgit2 adopts with nine targets and 252 of 287 units voting; every bundled
dependency library (llhttp, reftable, xdiff, zlib, ntlmclient with a review-step
crypto backend choice) builds. Two genuinely procedural shapes keep the core
library a review exercise rather than a zero-edit build, and both are named
honestly: feature selection runs through cmake modules (`SelectHTTPSBackend`)
that compute the seventy-odd `GIT_*` backend booleans procedurally — the same
documented class as tmux's curses probes — and the final library is composed
through object-list indirection (`list(APPEND LIBGIT2_OBJECTS $<TARGET_OBJECTS:util> ...)`
propagated `PARENT_SCOPE` into a differently-named final `add_library`), a
composition chain one level deeper than the direct-spelling TARGET_OBJECTS
support. The units compile; the composition is what review writes.

### libxml2 — upstream regression suite green end to end

libxml2 reads its version at configure time: `file(READ "VERSION" VERSION)`,
`string(STRIP ...)`, then `project(libxml2 VERSION ${VERSION})` — fixed cmake
vocabulary, captured in file order. The full chain closed across several
machinery waves: `math(EXPR)` evaluates multi-line expressions over indirection
operands (LIBXML_VERSION_NUMBER=21600 correct), the library-affix family seeds
as platform-fixed vocabulary (MODULE_EXTENSION=.so), `cmake_dependent_option`
joins the option vocabulary, and the undefined-variable conviction — scoped to
configure capture exactly — resolves the WITH_* feature booleans with correct
cmake truth.

Every target builds: the library archive, xmllint, xmlcatalog, and the whole
test layer. xmllint parses documents end to end (valid input exits 0, broken
input fails with libxml2's own parser errors), and **the upstream regression
suite — `runtest`, written by libxml2's own authors — reports 3926 tests with
no errors** against the clap-built artifacts. That is the strongest validation
shape this project documents: not a clap-written smoke test but the library's
own test corpus.

### c-ares — probe extraction coverage and cmake-faithful configure emission

c-ares was a full passthrough wall: every library target spells
`add_library(${PROJECT_NAME} ...)` — a variable-named target whose
indirection is a cmake builtin rather than a `set()` constant — and its probe
surface hides inside `CARES_TYPE_EXISTS` macro bodies. Three machinery waves
opened it. `project()` now seeds `PROJECT_NAME`/`PROJECT_BINARY_DIR` into the
adoption inheritance, so the variable-named targets resolve (zero targets →
94/94 units voting). Foreach unrolling learned never to rewrite loops inside
macro *definitions* — those are templates cmake executes at call time — which
unmangled the type-existence macro bodies: probe coverage went 8 → 121 with
the source-compile and symbol kinds present. And configure emission adopted
cmake's documented empty-substitution semantics exactly: a variable no
command anywhere in the tree ever names (c-ares's `GETNAMEINFO_QUAL_ARG1`)
materializes as explicit emptiness instead of blocking the entry, while
assigned-but-unresolvable variables still gate for honest review.

The result: `ares_config.h` emits with correct derivation-chain values —
modern c-ares derives its socket API types from plain probe-boolean
conditionals (`size_t` when `HAVE_SSIZE_T` holds), no candidate iteration.
The honest remainder is the include-accumulation depth: the type-existence
probes compile their subject against headers accumulated through probe-
conditioned appends, a fixed-point one level deeper than the evaluator
currently iterates, so `HAVE_SOCKLEN_T` false-negatives and the tree compiles
with redefinition noise rather than clean. The machinery boundary is named
precisely; nothing is hand-patched.

### libevent — the derive-a-name probe idiom, machinery crossed

libevent builds its probe surface through the canonical cmake idiom that was
entirely invisible before this wave: `foreach(FILE ${FILES_TO_CHECK})` calling
a user macro that derives each probe variable name with `string(REGEX REPLACE)`
and `string(TOUPPER)` — control flow over data, exactly. Three machinery pieces
crossed it: comments inside `cmake_parse_arguments` invocations (the macro
documents its lists inline), loop unrolling ordered BEFORE function inlining
(inline-first nests `${${FILE}}`), and a sequential substitution evaluator —
cmake is imperative, so a variable's value at a use site is whatever the
assignments above produced; flat capture mislabels every reassigned loop
variable backwards. The extraction now recovers 77 probes with correct
per-file names (`EVENT__HAVE_STDINT_H` and family), 25 targets translate, and
the libraries compile — the residual is probe-semantics depth (the ipv6
fallback types activate when their detection probes disagree), the documented
review class.

**Update — the core libraries build and run, zero edits.** Three later waves
closed the residual. Tolerant include-probe filtering with tail pinning made
`EVENT__HAVE_SYS_RANDOM_H` answer correctly through the `EVENT_INCLUDES`
accumulation (upstream only ever lists headers that individually compile; the
queried header rides the tail). `_GNU_SOURCE` survived emission into the
generated `evconfig-private.h` once underscore-led probe vars referenced by
configure templates stopped filtering out. And the fixed-point probe
evaluator — adoption answers the extracted probes against the host toolchain
before scanning targets, iterating until cross-probe definitions stabilize —
plus platform-dead source selection (`if(WIN32 AND NOT CYGWIN)
set(EVENT__HAVE_WEPOLL 1)` is cmake-false on a linux host, so the windows
epoll shim no longer sweeps into linux objects) turned source selection
correct. The result: `libevent_static.a` and the core/extra/pthreads archives
build end-to-end, and a consumer running a real event loop — timerfd through
epoll, callback firing, `event_base_dispatch` returning — executes against
them. The documented remainder is the test-binary layer (regress/bench want
openssl and the feature-selection modules), the same dependency-boundary
class as everywhere. — and the wave after closed the user-facing half: point-in-time foreach unrolling (a variable unset AFTER the loop still holds its accumulated value AT the loop position — libevent builds FILES_TO_CHECK, iterates it, then unsets it) recovered the full probe surface at 116 variables, and SOLARIS joining the host-false platform constants kept solaris-only socket/nsl libraries off linux link lines. The result now: all five `libevent*_shared.so` shared libraries build, the static archives build, and the sample and benchmark binaries — hello-world, dns-example, bench_http, http-server and family — link end-to-end. The residual is the regress-test suite binaries, whose openssl link closure wants the plural `OPENSSL_LIBRARIES` find-module shape (ssl+crypto as a pair), the documented find-module-depth class.

## Catch2 v3.7.1 — validated

Catch2 is the canonical modern C++ test framework — the adoption shape that exercises subdirectory-scope inheritance hardest: the root declares the path vocabulary (`SOURCES_DIR`), children consume it for both the public include surface (`$<BUILD_INTERFACE:${SOURCES_DIR}/..>`) and the configure-generated user config header.

```
git clone --depth 1 --branch v3.7.1 https://github.com/catchorg/Catch2.git
cd Catch2
clap init --adopt .
clap build .
```

Both libraries archive (`libCatch2.a`, `libCatch2WithMain.a`) and the configure-generated `catch_user_config.hpp` lands at the root-anchored `generated-includes/` exactly where cmake's binary tree would put it. Validation evidence: consumer test cases compiled against the clap-built libraries report `All tests passed (3 assertions in 2 test cases)` — real Catch2 test macros executing. The single remaining error is `tools/misc/coverage-helper.cpp`'s `_popen` — a windows-developer-tool spelling outside the library surface.

## flatbuffers v24.3.25 — validated

```
git clone --depth 1 --branch v24.3.25 https://github.com/google/flatbuffers.git
cd flatbuffers
clap init --adopt .
clap build .
```

The `flatc` schema compiler binary links and `libflatbuffers.a` archives; validation evidence: a consumer serializes a buffer through the clap-built library and reads a correct non-empty result. The remaining errors are the self-hosting codegen family — test headers generated by running flatc on `.fbs` schemas — the named codegen frontier class.

## lz4 v1.10.0 — validated, zero-edit

```
git clone --depth 1 --branch v1.10.0 https://github.com/lz4/lz4.git
cd lz4
clap init --adopt .
clap build .
```

Zero errors out of the box: `lz4cli`, `liblz4_static.a`, `liblz4_shared.so` all build with no manifest edits. Validation evidence: cli compress/decompress roundtrip is byte-exact, and the reference python lz4 bindings decompress clap-built-lz4 output correctly — cross-implementation interop.

## cJSON v1.7.18 — validated, zero-edit

```
git clone --depth 1 --branch v1.7.18 https://github.com/DaveGamble/cJSON.git
cd cJSON
clap init --adopt .
clap build .
```

Zero errors: `libcjson.a`, `cJSON_test`, `fuzz_main` all build with no manifest edits. Validation evidence: a consumer parses `{"a":[1,2,3]}`, duplicates the array into a new object, and serializes back to `{"copy":[1,2,3]}` exactly.

## hiredis v1.2.0 — validated, zero-edit

```
git clone --depth 1 --branch v1.2.0 https://github.com/redis/hiredis.git
cd hiredis
clap init --adopt .
clap build .
```

Zero errors: `libhiredis.a` and `hiredis-test` build with no manifest edits. Validation evidence: consumer creates a redisContext and a redisReader through the clap-built library without fault.

## libcbor v0.11.0 — validated

```
git clone --depth 1 --branch v0.11.0 https://github.com/PJK/libcbor.git
cd libcbor
clap init --adopt .
clap build .
```

Zero errors: `libcbor.a` archives with the export header emitted by the GenerateExportHeader translation. Validation evidence: a consumer serializes uint32(42) through the clap-built library and `cbor_load` reads it back correctly.

## brotli — zero-edit, cli and library both roundtrip

brotli 1.1 adopts with no review edits: four cmake targets (the encoder,
decoder and common archives plus the `brotli` cli) translate natively and
build clean. The clap-built cli compresses and decompresses byte-identical,
and a consumer linking the three archives roundtrips through the
`BrotliEncoderCompress`/`BrotliDecoderDecompress` pair byte-exact (51 input
bytes to 29 compressed and back). brotli's cmake is the modern composed
shape — object-free library decomposition with per-target include surfaces —
and the point-in-time variable semantics carry its source lists exactly.

## simdjson — validated end to end

simdjson's tree is the interface-flags frontier closed generically: a
consumer's link edge to `simdjson-internal-flags` — an
`add_library(INTERFACE)` flags shell declared inside an include()ed
developer-options module — is an in-tree reference, and tree-declared
non-imported target names now veto the system-library translation that
used to send the linker hunting a library existing nowhere. Harness
targets upstream declares in its own cmake drop when stem-named and
framework-evidenced. `libsimdjson.a` builds zero-error and parses real
JSON correctly (array iteration sums validated). The honest remainder
is the tools variant wanting the external cxxopts dependency — an
upstream dependency, not an extraction gap.

## libevent — core library validated end to end, probes reach the template

libevent 2.2 adopts and the core library builds zero-error: `event-config.h`
carries the real host truth (`EVENT__HAVE_CLOCK_GETTIME`/`GETTIMEOFDAY`/
`STRTOK_R` all defined, no windows fallthrough), the backend units
`select.c`/`poll.c`/`epoll.c` compose into the core archive through the
probe-conditioned `if(EVENT__HAVE_*)` gates, and behavioral validation is
runtime-exact: a consumer's `event_base_get_method()` answers **epoll** on
linux. The path here ran through three generic extraction mechanisms:

- cmake comments end at the physical newline even inside multiline commands,
  so comment stripping precedes every multiline join — otherwise per-flag
  comment lines inside one append jam the entire probe surface onto one
  mega-line invisible to the line-anchored scanner
- `string(TOUPPER "${VAR}" ...)` inside a rolled foreach cannot execute —
  uppercasing the reference spelling is a no-op that stores the reference
  itself, collapsing every derive-a-name probe to a lowercase name nothing
  consumes; both substitution and capture now skip the assignment until the
  post-unroll pass makes the input literal
- the self-referential accumulation idiom `set(X ${X} item)` is the union of
  everything ever appended, and text-assigned variables expand empty before
  their first assignment — cmake's own bootstrap truth for exactly this idiom

The honest remainder is the sample composition: the conditional
`if(${ssl}) target_link_libraries(... event_openssl)` inside the sample
macro's unrolled instances extracts into the text but does not yet reach the
link edges, so openssl-carrying samples miss the library at link time.

## leveldb — validated end to end through dependency composition

[leveldb](https://github.com/google/leveldb) extracts completely out of the
box: the library archives as `libleveldb.a`, the `leveldbutil` CLI builds,
and the entire unit-test target extracts with its `gtest`/`gmock` link
requirements intact. The test suite's only gap was the harness itself —
googletest is not a system library anywhere. Composition closes it:
`clap add --git https://github.com/google/googletest.git` pins and clones
the dependency, `clap sync` materializes it, and the build compiles the
full 24-file test target against the dependency's own project-level
include surface (the `googlemock/include` shape — see the composition
notes in the changelog). Behavioral proof: the clap-built `leveldb_tests`
binary registers and runs 213 tests across 27 suites through clap-built
googletest archives. The one remaining target (`db_bench_sqlite3`) wants
`-lbenchmark` plus sqlite3 — google-benchmark composes the same way, and
the residual edge is the duplicate-main shape of linking a benchmark
harness into a binary that carries its own.

## libzip — validated end to end, cli tools write real archives

[libzip](https://github.com/libzip/libzip) extracts its full conditional
source surface: the crypto backend (`zip_crypto_openssl.c`), the winzip
aes units, and the compression algorithm family all live behind the
root-derived `if(HAVE_CRYPTO)` / `if(HAVE_LIBBZ2)` cascade — the tree
shape where a parent file derives feature switches through its own
find_package chain and child directories accumulate sources behind them.
`libzip.a` archives with zero errors and all four cli tools — `ziptool`,
`zipcmp`, `zipmerge`, `zipsh` — build and run. behavioral proof across
implementations: a clap-built `ziptool` writes a zip archive that the
system `unzip` reads back with correct contents. the zipsh shell's
command table — the chained-codegen shape where a function-wrapped
`add_custom_command` passes a foreach-accumulated, string-escaped source
list through `-D` defines into a real `cmake -P` script that regexes the
command definitions back out of the sources — generates with all 47
command entries, and the clap-built zipsh interprets `add`/`cat`/`stat`
against real archives end to end.

## pipewire — validated end to end, zero-edit

[pipewire](https://gitlab.freedesktop.org/pipewire/pipewire) — the audio/video server underneath every modern linux desktop — converts through the meson interpreter with zero edits: `libpipewire-0.3.so` archives, the `pipewire` daemon binary links and every `pw-*` tool builds (pw-mon, pw-dump, pw-cli, pw-top), plus the spa plugin family and pipewire modules — 490+ artifacts tree-wide. the conversion needed the nested declare_dependency closure (pipewire_dep chains spa_dep), probe args truth (`-D_GNU_SOURCE` deciding memfd_create exactly like the glibc contract), and the intl/atomic builtin-dependency answers. remainder classified: host avdecc header skews and long-tail plugin deps.

## gstreamer — the core library archives, zero-edit

[gstreamer](https://gitlab.freedesktop.org/gstreamer/gstreamer) — the multimedia framework underneath linux audio/video — converts through the meson interpreter as a full mono-repo: adoption extracts 2285 native targets across the core and every plugin subproject. `libgstreamer-1.0.so` archives with all 78 core units compiling zero-error — including the flex/bison parser chain, where configure_file output feeds custom_target input and the indexed `@OUTPUT0@`/`@OUTPUT1@` codegen writes `lex.priv_gst_parse_yy.c` and `grammar.tab.c` exactly as meson drives it — plus `libgstbase-1.0.so`, `libgstcontroller-1.0.so`, `libgstapp`, `libgstnet`, `libgsttag`, `libgstrtsp-1.0.so`, `libgstmpegts` and dozens of plugin libraries. remainder classified: the gl library's window-system probing depth and long-tail plugin deps.

## libdisplay-info — validated end to end, zero-edit

[libdisplay-info](https://gitlab.freedesktop.org/emersion/libdisplay-info) — the edid/displayid parser underneath every wayland compositor — converts through the meson interpreter with zero edits: `libdisplay-info.so` archives with zero errors and both diagnostic tools (`di-edid-decode`, `di-print`) build and link.

## libslirp — library archives zero-error

[libslirp](https://gitlab.freedesktop.org/slirp/libslirp) — qemu's user-mode networking stack — converts zero-edit: `libslirp.so` archives with zero compile errors. remainder classified: the test harness links internal symbols the shared library does not export (meson links tests against an internal static variant clap does not yet model).

## libdeflate — validated end to end, zero-edit

[libdeflate](https://github.com/ebiggers/libdeflate) — the high-performance
compression library — adopts and builds with zero errors: both cli tools
(`libdeflate-gzip`, `libdeflate-gunzip`) plus the shared library.
behavioral proof across implementations: the clap-built gunzip correctly
decompresses an archive written by the system gzip, and the
gzip→gunzip roundtrip through clap-built binaries is byte-exact.

## gifsicle — cli tools build zero-error

[gifsicle](https://github.com/kohler/gifsicle) adopts zero-edit and builds
its tool family (giftoc and the library archive) with zero errors.
