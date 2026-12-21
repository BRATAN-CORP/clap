# Changelog

## 0.233.0

The composition ceiling epoch — six waves closing the config-tool, keyval and zig-driver surfaces, measured end-to-end: **gtk 2332/2372 with every core library of the composition green** (gtk-4, both gdk backends, gsk-2, glib/gio/pango/harfbuzz/cairo/gstreamer-core — the remainder is documented host noise: nasm relocation, zig libFuzzer, rust toolchain, qt), **qemu 169/232 and rising** (9 two days ago — the entire system-emulation universe now exists: qemu-system-x86_64, qemu-img, qemu-io, qemu-nbd), **pipewire 723/725, wlroots 146/146, weston 159/159** all stable through every wave:

- **hybrid configure+meson trees get their config-host.mak synthesized** — qemu's meson.build reads keyval.load(config-host.mak) at line 32 before any target truth, and the file is the output of ./configure — a shell script clap does not run. the keyval module now really parses KEY=value make files, and adoption writes the default host-native configuration (TARGET_DIRS for the host cpu's softmmu and linux-user targets) whenever the tree carries a configure script beside meson.build. the system-emulation universe exists at all instead of the root meson silently starving on empty target_dirs
- **zig -isystem resolution shim** — zig cc diverges from gcc/clang twice over: builtin system directories precede user -isystem directories, and the mere presence of -isystem for a path poisons even a plain -I of the same path. qemu's vendored linux-headers lost to the host's older kernel headers under zig where gcc honors the tree's intent in both orders; the only spelling zig resolves like gcc is a plain -I with the -isystem form removed. unblocked qemuutil and the 155-target cascade behind it
- **sourceset positional deps are content** — meson truth: sourceset.add positional arguments are unconditional content, so add(nettle, files(...)) adds both the dependency and the sources with any found() gating spelled by the tree. treating the leading dep as a pure condition dropped it from the entries entirely — no crypto library ever reached a qemu link line, the 46-target nettle/gmp cascade behind qemu-img/qemu-io/qemu-pr-helper
- **config-tool dependency method** — dependency('llvm', method: 'config-tool') probes the <name>-config binary with the version constraint honored, cflags/libs extracted from --cflags/--libs output. mesa's llvm chain and every config-tool-spelled dependency answers honestly instead of silently not-found
- **first_supported_link_argument** — the link-argument sibling of first_supported_argument: first spelling the linker accepts wins, empty when none do
- **subprojects declaring rust answer honestly absent** — dependency probes through both fallback binding paths answer not-found for rust-language subprojects since clap carries no rust toolchain, exactly like meson without rustc

host provisioning note of the epoch: hand-written .pc files for source-built dependencies must carry the upstream feature variables — gtk reads epoxy_has_egl through pkg-config and a bare provisioned pc silently disabled the entire egl universe, the single largest gtk class at 330 targets.

Suite: 1533 tests green.


## 0.232.0

The probe truth epoch — six waves closing the deepest standing composition mysteries, measured end-to-end: **gstreamer 1920/1955** (1865 before — the egl detection cascade dead), **qemu 143/174** (9 two days ago — the qapi/tracetool chain fully alive), **mesa 147/186** with the loader and vtn classes collapsing. validation fleet stable through every wave: wlroots 146/146, wayfire 198/198, weston 159/159, pipewire at ceiling:

- **has_header is a preprocess-only existence probe** — meson's own template is the __has_include spell and its docstring promises true whenever the file exists, even when the header cannot compile semantically. EGL/eglext.h references EGLDisplay without including egl.h first, so the full-compile probe always failed and every egl detection chain in every composition answered false — the root of the gstgl 45-target class and the gtk egl cascade, the deepest standing composition mystery. check_header keeps the compile semantics — the pair are meson truth in opposite directions
- **generator outputs reconcile with their materialized location** — qemu's qapi-gen spells `-o qapi` and writes every declared output one directory deeper than meson declares; the tracetool chain reading qapi_files[i] trace-events resolved the declared path, silently never ran, and no per-module trace header ever materialized. generated include surfaces derive from the materialized location exactly so — the crypto/block class behind 32 cascading targets
- **the wayland scanner helpers are the unstable-wayland module** — mesa imports exactly that spelling and every find_protocol/scan_xml call answered a noop; no client-protocol header ever materialized, the entire 50-target loader_wayland_helper class
- **get_supported_function_attributes probes with meson's TU shapes** — mesa derives its entire HAVE_FUNC_ATTRIBUTE_* define surface from exactly this method, and without HAVE_FUNC_ATTRIBUTE_NORETURN every switch-defaulting vtn unit dies on -Werror=return-type. probes carry the autoconf-archive spellings verbatim and all fourteen mesa attributes answer true under zig exactly as clang
- **scalar-or-list kwargs normalize** — a bare-string args: '-I/foo' iterated character-wise through the flatten and probes carried garbage flags
- **backslash-newline continuation applies at any depth** — qemu chains feature methods across five lines as `get_option('modules') \` + `.require(...)` with the dot opening the next line; the depth-0 newline ended the statement and enable_modules never assigned, flowing an empty CONFIG_MODULES into config-host.h
- **wraps materialize under their directory key** — mesa's wayland-protocols lives in subprojects/wayland-protocols-1.50, not the bare project name
- **CI provisioning truth** — glib's codegen tools on ubuntu-24.04 ship in libglib2.0-dev-bin, verified against packages.ubuntu.com filelists; the coverage gate measures green at 75%

Suite: 1525 tests green.


## 0.231.0

The object truth epoch — the wave-111 rearchitecture finally lands: whole-linked static donors contribute their objects, compiled inside the donor with the donor's own flags, never recompiled units inside the consumer. validated end-to-end on the deepest composition fleet yet: **wlroots 146/146, weston 159/159, wayfire 198/198** all stable through the rearchitecture, **cairo 24/24, dav1d 15/15, orc 38/38, pixman 63/63, seatd 7/7, wayland 33/33** revalidated green, **xkbcommon 68/68 and epoxy 20/20 perfect first try**, **glib 477/479 first try** (the entire base library of the GNOME stack converts — both remainders are documented harness noise), pipewire 723/725 at its documented noise ceiling:

- **link_whole/objects: embed donor archives whole** — `-Wl,--whole-archive` triplets replace the source splice entirely. x264's depth libraries compile the same sources twice with different -DBIT_DEPTH exactly so; the splice both lost the depth flags and collided duplicate units onto one object, and libx264.so materializes for the first time. static libraries compile position-independent by default (meson b_staticpic=true) exactly because their objects may end inside shared libraries
- **zero-source composition targets are real** — openh264 spells library() with nothing but link_whole of its four donor archives, gtk-4 composes libgtk-4.so the same way. extraction keeps them when the whole-archive channel carries their substance, and the manifest validator accepts whole-archive compositions
- **whole-archive donors are ordering edges** — the build orders topologically by link entries alone, so a composition consumer whose only reference was the archive path could link before the donor existed; the plain archive joining the link line beside the whole-archive reference pulls nothing. donor archive naming mirrors the builder exactly — no doubled lib prefix
- **both_libraries answer get_static_lib()/get_shared_lib()** — vmaf spells link_with: libvmaf.get_static_lib() for every test harness, and library() under default_library=both resolves the static flavor
- **static library dependencies propagate link truth transitively** — libnice's crypto dependency cascades through 43 gstreamer targets exactly so
- **override-registered codegen tools fall back to host binaries of the same name** — glib-compile-resources is a full libglib link uncompilable mid-configure in any ordering, and gtk's entire xml→gresource→resources.c/h→blob objcopy chain materializes through the host tool
- **dependencies: of static libraries propagate through the static closure** — meson truth: archives never link anything inside themselves, so every consumer of the closure needs the leaf libraries

Suite: 1437 tests green.


## 0.230.0

The linker truth epoch — nine waves closing the variable-binding, dependency-splice and shared-link visibility surfaces, measured end-to-end: **weston 55 → 155/159** (remaining four are documented host noise — epoxy too old for one gl-renderer typedef, freerdp/systemd optional features honestly absent), **wayfire 198/198 absolutely complete again**, **gstreamer 1122 → 1900/2096**, **pipewire 722/724** (both remainders documented host-truth noise), **wlroots 146/146**, gtk 2005/2446 mid-composition. the host itself is now partially provisioned by clap-built artifacts — wayland 1.26.90 system libraries and the wayland-protocols enum headers were built by clap and installed from clap's own output:

- **zig shared links spell -lgcc_s** — zig cc does not bake compiler-rt/libunwind into shared libraries, and its libunwind symbols are hidden visibility, so every undefined _Unwind_* reference (rust archives, c++ exception frames) stayed a dynamic undefined no consumer could satisfy: ld.lld errored 'non-exported symbol _Unwind_Resume is referenced by DSO' on all 301 gtk composition consumers of libaccesskit-c-0.18.so. verified on native, musl and cross-aarch64 targets alike — zig maps the spelling internally
- **declare_dependency(sources:) splices custom_target outputs into consumers** — weston's dep_client_buffer carries the linux-dmabuf generated protocol.c exactly so; the plain-text splice never matched a GeneratedFile and 46 harness test executables missed every zwp_linux interface symbol
- **explicit fallback variable binding** — dependency('aml1', fallback: ['aml', 'aml_dep']) answers the subproject's exported variable, not just override registrations; weston's vnc backend spells exactly so
- **disabled-feature required never probes** — libtheora spells dependency('cairo', required: get_option('telemetry')) with telemetry defaulting to disabled; probing anyway defined HAVE_CAIRO against a compile line missing the cairo include surface and killed every decoder unit
- **@BASENAME@/@PLAINNAME@ substitute inside custom_target command arguments** — weston drives glslang with --variable-name @BASENAME@ exactly so; the literal text landed inside the generated spv header as a broken C identifier
- **nasm_args scopes to assembler units** — pure-asm targets take target-level arguments, mixed targets seed per-file; x264's depth libraries archive with correct BIT_DEPTH separation end-to-end
- **cpp_args never leak into C units** — libweston spells cpp_args: '-std=c++17' on 80 C units and clang refuses the flag in C mode outright; 93 of 104 weston failures cascaded off that one flag
- **generator() arguments flatten nested lists** — x264 spells arguments: [asflags, '-DBIT_DEPTH=...'] with asflags itself a list; the unflattened python repr killed every nasm include path
- **declare_dependency(link_with:) accepts custom-target donors** — accesskit-c's consumer-facing library is a custom_target copying the cargo-built rust archive; a MesonTarget-only filter dropped the archive off every consumer link line

Suite: 1425 tests green.


## 0.229.0

The breadth epoch — four waves closing the protocol-generation and archive-truth surfaces, and the validation roster exploding: **wayfire 205/205 absolutely complete** (every protocol plugin, the compositor binary, nested wlroots+wayland+xkbcommon, the cmake bridge), **harfbuzz 172/172 perfect**, **pixman 63/63, wayland 33/33, seatd 7/7 first-try perfect**, **vpx 29/30** with the entire nasm simd layer linked end-to-end. stable through every wave: wlroots 136/136, pipewire 720/722, cairo 24/24, dav1d 15/15, orc 38/38, libinput 41/41, json-glib 19/19, libsoup 50/57 (zig-libFuzzer noise):

- **generator process() inputs resolve against the calling meson.build's source directory** — the generator runs inside the build mirror, so a bare 'gtk-shell.xml' (wayfire's in-tree protocols and vpx's asm sources spell exactly so) opened nothing and the generation silently never happened
- **version-rejected dependencies answer no pkgconfig variables** — pkg-config --variable ignores version constraints, so wayfire read the host 1.25 wayland-protocols pkgdatadir through a '>= 1.37'-rejected probe and generated exactly the protocols the old version ships, silently missing everything newer
- **dual-root trees adopt meson-first** — harfbuzz spells both meson.build and CMakeLists.txt at the root; its contributed cmake extracted zero targets against the meson interpreter's 172, and cmake-primary trees essentially never grow a root meson.build
- **target_machine is the host machine without a cross file** — vpx probes target_machine.cpu_family() to pick elf64 over elf32 for the entire nasm simd layer, and the unresolved object silently answered 32-bit objects on x86_64 hosts, incompatible with every link
- **static archives swallow object files riding the link_flags channel** — generator-produced objects (vpx's whole nasm simd layer) reached shared/executable link lines but the archive itself shipped without a single simd symbol; libvpx-sse2.a archives 13 asm objects where it archived zero, in both the ninja and direct build paths
- **gnome.mkenums carries identifier_prefix/symbol_prefix onto the glib-mkenums command line** — harfbuzz spells 'hb_'/'hb_gobject' exactly so; without them every type define double-substitutes into HB_X_T_TYPE_HB_X garbage and the tree's own post-processing chain has nothing correct to repair. validated end-to-end: hb-gobject-enums.h carries exactly HB_GOBJECT_TYPE_MEMORY_MODE
- **per-file manifest keys merge when splice spellings collide** — TOML declares a table key exactly once; gtkapplication-dbus.c spliced through two spellings relativizing onto one key made the entire 1058-target gtk manifest unparseable before a single compile ran

Suite: 1415 tests green.


## 0.228.0

The codegen truth epoch — twenty waves closing the generator, assembler and compile-truth surfaces, measured: wlroots 136/136, wayfire 154/154, pipewire 720/722 stable through every wave, cairo 24/24 revalidated, **dav1d converts 15/15 end-to-end** (libdav1d.so carries zero undefined symbols, the cli executes), **orc converts 38/38 end-to-end** (orcc builds, every example chain generates and compiles), **libsoup converts 50/57** after honest host provisioning (remaining 7 are zig-host noise — zig ships no libFuzzer runtime and real meson+zig fails identically):

- **generator()-produced .o/.obj outputs are link inputs, not compile units** — dav1d assembles its entire x86 simd layer through nasm_gen.process() exactly so; extraction routes generated objects into link_flags, and the generator substitutes @DEPFILE@/@EXTRA_ARGS@ honestly instead of passing literal placeholder tokens that kill the assembler invocation outright
- **deferred codegen** — meson truth: all compilation is build-time, after the whole configure surface exists. a tree spelling configure_file after its subdir() lines (orc writes config.h on the root script's last line exactly so) left every codegen tool uncompilable at the moment of use; generation now defers to end-of-configure and retries with the full surface materialized
- **codegen tool compiles carry the units' own compile truth** — leaf library include_directories and c_args plus project arguments reach the compile line (orc gates every config.h include behind HAVE_CONFIG_H spelled through add_project_arguments; orc's units spell <orc/orcutils.h> resolvable only through the library's own include surface)
- **custom_target[i] indexing on single-output targets** — accesskit-c spells rust_artifacts[0] for its cargo-built staticlib exactly so; without indexing the donor never reached the link_whole channel and 291 gtk targets carried undefined accesskit symbols
- **dropped targets surface their missing dependency** — a target dropping for an unresolvable required dependency was silent; libsoup's main library vanished from the manifest because the host lacked libnghttp2, invisible until deep inspection. drops now name the target and the dependency to install, printed as warnings at adopt
- **static library link edges propagate transitively** — archives never link inside themselves in meson, so a static donor's link_with entries move onto the consumer at splice time and the projection expands static closures breadth-first; gtk's libgsk_f16c objects (-mf16c intrinsics) now reach libgtk-4.so's link, killing the 293-target float_to_half4_f16c cascade
- **spliced units carry donor compile truth per-file** — clang diagnostic truth: a blanket -Wno-error does not demote what a specific -Werror=vla promoted, only the exact -Wno-error=vla does; splice records donor c_args and per-spelling -Werror neutralizers into the manifest's per-file channel (the sysprof-inside-pango class)
- **link-args probe honesty** — has_link_argument/get_supported_link_arguments probe-link a trivial program with the flag: zig lld rejects -Wl,-Bsymbolic-functions which bfd accepts, and version-script probes (libva's chain) now answer what the linker actually does; cc.links probes compile with the caller's args end-to-end
- **gnome.gdbus_codegen accepts xml positional and via sources:** — gtk master spells one shape, gtk 4.14 the other; the positional form silently generated nothing before
- **configure_file output_format 'nasm' renders %define** + add_languages('nasm') answers honestly; nasm-assembled units compile through the host nasm end-to-end
- **link_whole accepts file donors** — accesskit-c's cargo custom_target staticlib embeds through -Wl,--whole-archive triplets; meson-info/intro-buildoptions.json materializes at adopt (fontconfig's cutout.py chain reads it)
- **compile_resources c_name propagates** — gdk spells c_name: '_gdk' and every consumer of libgtk-4.so fell on the missing _gdk_register_resource symbol without it (the 293-target resource class)
- **the option surface** — array-valued options parse, cc.has_header_symbol/has_header_macro probe verbatim meson truth (types compile as empty declarations), get_define reads preprocessor -dM truth

Suite: 1409 tests green.


## 0.227.0

The composition identity epoch — seven waves closing the probe-truth surface and the deepest structural root cause of the gtk endgame. measured: wlroots 136/136 and wayfire 154/154 stable through every wave, pipewire 718/722 stable, gstreamer's core green end-to-end standalone, and the gtk composition's gstreamer core executing for the first time — gstreamer-1.0, gstbase-1.0 and gstcoreelements materialize inside the gtk tree, 893 previously-invisible targets entering the manifest:

- **subproject identity is the resolved directory, never the bare name** — gtk's gstreamer-full.wrap materializes the meta repo at subprojects/gstreamer while the meta's own core lives at subprojects/gstreamer/subprojects/gstreamer: both spell the name 'gstreamer', and the name-keyed cache answered the meta repo for the core, so the core never executed — zero gstreamer-1.0 targets in the whole manifest, every plugin compiling without the core include surface. cache, scopes and version stamps key on the resolved directory now
- **meson.override_dependency stamps the declaring project's version at registration** — the fallback-path stamping never fires for override short-circuit resolutions; gst-plugins-good gates its g_memdup2 compat macro on gio_dep.version() >= 2.67.4, the empty answer convicted the compare, and the compat macro textually replaced glib's real declaration inside nested glib headers in every consumer compile (the 332-unit gstrfuncs cascade)
- **assert() is real** — aborts evaluation on false instead of passing silently; trees gate probe truths on it
- **cc.has_member/has_members compile member-touching translation units** — the false stub wrote libcheck's timespec/itimerspec compat redefinitions into every consumer (the libcheck → gstcheck cascade)
- **bool carries to_int()/to_string()** — fontconfig spells iconv_dep.found().to_int() into conf.set; a bare #define is a compile error under '#if USE_ICONV'
- **extraction emission hygiene** — c_args drop None atoms instead of stringifying a literal 'None' token zig reads as an input file (vpx's googletest harness); include entries dropping the empty string the tree root relativizes into — gstreamer's gstmsdk carried one and the project validator killed the whole 2400-target manifest before the first compile
- **subdir_done() unwinds to the file boundary** (carried in 0.226.0's measurement window, landed here in truth) — every host-gated directory in every tree executed its dead region before; the moltenvk override poisoning gtk's glslc probe chain is dead, and gtk's gskresources generates end-to-end

Suite: 1390 tests green.


## 0.226.0

The compositor epoch — ten waves closing the wayfire endgame and the cmake bridge, measured: **wayfire converts end-to-end, 154 of 154 targets green (BUILD-EXIT:0)** — the compositor binary, every plugin, the nested wlroots/wayland/xkbcommon universe and the wf-json/yyjson dependency chain. pipewire grows 676 to 718 of 722 as the nested abseil-cpp universe materializes. wayfire is the second fully-converted compositor tree after wlroots 136/136:

- **cmake.subproject bridge** — meson's cmake module configures the subproject with real cmake and exposes its targets as dependencies; clap speaks both languages natively, so the bridge runs clap's own cmake target extraction over subprojects/<name>/CMakeLists.txt and splices the discovered targets into the meson manifest with their include surface. wf-json's chain — cmake.subproject('yyjson', options:) then sub_proj.dependency('yyjson') — resolves end to end, unblocking the 11-target wfjson cascade that was the last wayfire frontier
- **declare_dependency(link_whole: x) propagates through the dependency channel** — wayfire spells libwayfire = declare_dependency(link_whole: libwayfire_sta) and the executable consumes only the dependency; the splice read only the target kwarg channel and the wayfire binary compiled main.cpp alone, every wf:: symbol undefined at link. the executable source list grows 5 to 70 units
- **dependency.as_link_whole()** — promotes the link_with surface to whole-archive embedding exactly as meson spells it; wayfire consumes json.as_link_whole() inside libwayfire's dependencies
- **#mesondefine number-zero always defines** — a number conf value writes '#define KEY 0' even at zero; python's 0 == False convicted the integer as boolean-false and wrote #undef, leaving WF_HAS_XWAYLAND undeclared in every plugin compile
- **wrap fetch matches directory-spelling candidates** — meson truth: the wrap's filename is the subproject name and the directory key only renames the extraction — webrtc-audio-processing nests abseil-cpp.wrap whose directory spells abseil-cpp-20240722.0, so the [provide]-driven candidate named after the directory found no <candidate>.wrap and the nested absl universe never fetched at all
- **[provide] binding fires regardless of directory-spelling mismatch** — gtk's libtiff.wrap spells directory = tiff-4.7.0 while the tree on disk is subprojects/libtiff; the binding never fired, libtiff-4 probed unfound, and the required-drop rule ate libgdk out of the gtk manifest entirely. dependency() positional multi-name fallbacks — dependency('libtiff-4', 'tiff') probes each in order exactly as meson since 0.60
- **project-boundary include truth** — subproject targets never see the parent project's build root: wayfire's .clap-meson/config.h shadowed wlroots' own config.h in composition, and both the configure-output union and the build-dir ancestor walk now stop at the longest project-scope ancestor of the target
- **the link_whole splice carries the donor's dependency include closure** — units compile inside the static target with its full compile surface in meson, so splicing them into the consumer must travel the includes their dependencies carry; gdktiff.c inside gtk-4 sees tiffio.h exactly so
- **gnome.compile_resources source_dir accepts lists** — each entry its own --sourcedir flag exactly as gsk spells [meson.current_build_dir(), meson.current_source_dir()]; gskresources.c generates at 3.8MB
- **declare_dependency bare-string includes pin the declaring directory** — libtiff spells include_directories: 'libtiff' relative to its own meson.build, not the consumer's
- **objects: kwarg and extract_all_objects** — wlroots builds its internal test harness library out of lib_wlr's objects exactly so

Suite: 1385 tests green.


## 0.225.0

The whale epoch — thirteen waves closing the libxkbcommon parser codegen chain, the wayland scanner composition, and the probe-truth surface. measured: libwlroots-0.21.so archives (9.1MB, 1221 exported symbols, the whole wayland compositor library), wlroots 70 to 109 of 135 targets green, xkbcommon's undefined 'parse' class dead:

- **meson f-strings** — f'xkeyboard-config-@v@' substitutes @name@ from scope; the f-prefix lexed as a bare name token and every such spelling was a parse failure cascading the file silent
- **line continuations** — backslash-newline inside brackets vanishes whole; the bracketed-newline fold stranded the backslash as a lone token, lex-erroring xkbcommon's tools/ subtree out of existence
- **files() arrays in fs methods** — files() returns a list even for one file and fs.relative_to/friends mean the scalar path; the list wholesale stringified a repr into the yacc wrapper argv, so bison could never open its input and parser.c never materialized — the undefined 'parse' symbol in xkbcommon's test-internal library
- **generator().process()** — runs the captured program per input with @INPUT@/@OUTPUT@/@BASENAME@ substitution and yields generated files; xkbcommon drives wayland-scanner for xdg-shell exactly so
- **program.version()** — parses the first dotted number out of the --version banner; the bison gate in the yacc chain
- **has_header_symbol answers true for macros** — sys/sysmacros.h's major/makedev are function-like macros and the address-of probe shape answered false for every macro, un-defining MAJOR_IN_SYSMACROS in libdrm and cascading undefined makedev references across wlroots' drm backend — the class previously believed zig glibc noise was this
- **the link_whole splice carries the static target's implicit own dir** — every meson target implicitly compiles with its own source dir and build mirror on the include path; gtkcssenumtypes.c spells <gtkcss.h> in angle brackets resolved exactly through gtk/css, and the splice moving the unit into the consumer must travel the dir with it — without it gtk-4 died at unit 63 of 914 and 588 downstream link errors cascaded
- **wayland module staging protocols** — find_protocol answers staging/<name>/<name>-v<version>.xml; gtk's gdk backend reaches ext-background-effect, xdg-system-bell and cursor-shape exactly so. scan_xml resolves the scanner through the composition's program overrides before the host PATH
- **fallback dependency version truth** — InternalDep.version() answers the fallback subproject's project() version; wlroots gates HAVE_LIBLIFTOFF_0_5 on libliftoff.version() >= 0.5.0 picking the four-argument liftoff_output_apply prototype exactly so
- **gnome codegen through the composition's own tools** — glib-genmarshal/glib-mkenums/gdbus-codegen resolve through meson.override_find_program before the host PATH; gtk runs its tree's own glib codegen, never a host 2.72 that predates the prototypes wholesale
- **drop rule consults dependency overrides** — circular compositions substitute host answers with the composition's own; targets must never drop for a host-negative probe the tree itself overrides
- **project arguments precede target c_args** — glib's gnulib spells -Wno-format-nonliteral per-target against the project's -Werror=format=2 exactly so; the inverted order re-enabled what the suppression disabled
- **meson.project_source_root() is subproject-scoped** — longest-prefix project scope match; wayland-protocols' pkgdatadir depends on it, wlroots' client-protocol headers 13 to 56
- **comma-list c_std picks the first non-none candidate** — wlroots 'c23,c11' and libxkbcommon 'gnu99,c99' are ordered preference lists, not literal standard names

Suite: 1371 tests green.

## 0.224.0

The scoped-truth epoch — six waves completing the wayland/scanner composition chain and the compile-line surface, measured against wlroots, pipewire and the gtk universe:

- **get_variable(pkgconfig:, internal:) answers internal variables** — wayland registers its scanner override carrying variables: {'wayland_scanner': 'wayland-scanner'}, and every wayland-protocols-style consumer reaches the composition's own built scanner through exactly this spelling; list-form 'key=value' variables parse into the same lookup surface
- **configure_file(format: 'cmake@'/'cmake')** — cmake-style templates process: '#cmakedefine KEY rest' becomes '#define KEY rest' when truthy and '/* #undef KEY */' otherwise, '#cmakedefine01' becomes 1/0. libtiff materializes tiffconf.h this way and a raw copy left literal directives the compiler rejects — 532 of gtk's composition errors were exactly this one file
- **project(default_options:) pins scoped options, c_std/cpp_std ride onto targets** — strict ISO mode undefines the nonstandard builtin macros (unix, linux) the gnu dialect predefines; seatd's union member literally named 'unix' compiles only through -std=c11 as real meson spells it. the scoped walk stops at the owning project boundary — a parent's strict spelling never propagates into nested subprojects, where it would strangle glibc feature visibility
- **fs.replace_suffix with empty replacement strips the suffix whole** — gtk's shader codegen spells fs.replace_suffix(shader, '') + 'op.c' expecting 'gskgpucompositeop.c'; a trailing dot corrupted every generated filename away from the include spelling inside the generated source, killing gtk-4 at unit 12 of 914
- **force-include compile flags survive** — add_project_arguments('-include', builddir/'config.h') arranges glibc feature visibility (O_CLOEXEC, open_memstream, asprintf) in libdrm and across the ecosystem; non-define project arguments now ride onto targets as ordered paired flag tokens
- **diagnostics truth** — the bare 'error' substring fallback no longer promotes compiler source-echo lines into phantom error entries: identifiers containing 'error' (filter_io_changed_error) are source text, not diagnostics

## 0.223.0

The composition-machinery epoch — eight correctness waves converging on the gtk endgame, with wlroots and pipewire converted along the way:

- **link_whole source splicing** — meson truth: link_whole embeds the whole-linked static libraries' objects inside the consumer. gtk spells shared_library('gtk-4') with no sources of its own, composing the shared library entirely out of link_whole: [libgtk_static, libgtk_css, libgtk_svg, libgdk, libgsk]; the zero-source target dropped out of extraction and libgtk-4 never existed. extraction now splices recursively with a cycle guard — gtk-4 carries 911 units in the adopted manifest
- **configure_file output keeps the input's execute permission** — glib materializes gdbus-codegen from an executable .in and registers meson.override_find_program with it, so composition consumers run the configured script directly as a program. the modeless copy was not executable and every atspi gdbus-codegen output in gtk silently never generated — 42 outputs now materialize
- **break/continue in foreach** — control-flow sentinels unwind nested blocks (if inside foreach exactly so) past the error-swallowing eval guard; pipewire's gstreamer dependency walk depends on break
- **wrapdb patch zip overlay** — lua upstream ships only a Makefile; the wrapdb patch carries the meson build system itself. wireplumber's lua subproject materializes with meson.build and the wplua module family compiles — pipewire tree-wide errors 48 to 10
- **@BASENAME@/@PLAINNAME@ substitute in custom_target output spellings** — wlroots and gtk's gdk wayland backend spell every protocol codegen output as '@BASENAME@-protocol.c'; without the substitution every output collapsed onto one literal file. 970 of the 1027 remaining gtk composition errors were this one class
- **import_module() modern spelling** — meson renamed import(); wireplumber spells only the new form
- **gnome.gdbus_codegen module method** — drives gdbus-codegen over xml sources producing <name>.c/<name>.h — wireplumber's reserve-device module exactly so
- **dependency(kwargs: dict) expansion + fallback default_options pinning** — wlroots assembles wayland_kwargs once and spells every wayland-family probe through the expansion; tests=false on the wayland-protocols fallback suppresses the data-only package's scan/test harness inside consumer compositions

measured: gtk composition tree-wide errors 13657 → 1027 across the epoch; wlroots converts first-pass (258 targets); pipewire at 10 residual errors of host-provisioning truth. cairo/fribidi regression fleet byte-stable through every wave. Suite: 1348 tests green.

## 0.222.0

The dependency-resolution epoch — five correctness waves that together unblock the gtk composition's deepest chain:

- **version-aware dependency cache** — meson truth: dependency() reevaluates at every spelling. the cache keyed by bare name collapsed differing version constraints into one entry, so pango asking glib-2.0 >= 2.82 against a 2.72 host poisoned cairo's own >= 2.14 lookup inside the gtk composition — cairo's gobject feature died and cairo-gobject never materialized. the cache key now carries the constraint, negative system probes never cache at all (a fallback may execute later in the evaluation), and meson.override_dependency registrations live in their own authoritative registry consulted before any cache entry
- **array-form dependency() spelling** — dependency(['freetype2', 'freetype']) tries alternatives in order exactly like meson; the array collapsed into a repr'd string as the lookup name and silently answered not-found, killing the whole pangoft2 backend of the gtk composition. libpangoft2-1.0 materializes in-tree now
- **dict literals with computed keys** — the parse-time dict keyed itself by the key node tuple; any method-call key ('x-@0@'.format(v)) is a tuple with an args list inside, unhashable, and every glib/gobject/gmodule/gio test-harness dict died at parse time
- **fs module paths resolve against the source tree, never the process cwd** — same collapse class as find_program: 64 phantom error()s across wayland-protocols' stable/staging/unstable/experimental gates in the gtk composition
- **init --adopt --force wipes .clap-meson** — generated artifacts are fossils of the interpreter version that produced them, and the codegen cache skips outputs that already exist; a stale artifact otherwise survives exactly the upgrade meant to fix it. compiled objects under bin/ survive — the incremental loop stays fast
- **project arguments are per-project** — add_project_arguments applies to the spelling project's own targets created after the call, never to siblings or children. gtk's GLIB_VERSION_MAX_ALLOWED=2_90 pin leaked into cairo-gobject compiled against host glib 2.72 headers that never heard of 2_90 — the availability macros collapsed and the cascade blocked cairo-gobject and everything above it
- census-surface batch: GeneratedFile.found(), SystemDep.get_variable(pkgconfig:), python language_version()

measured on the gtk composition: tree-wide errors 13657 to 902 across the wave, all 1262 targets extracting, gtk's own tools linking. Suite: 1333 tests green.

## 0.221.0

The composition-correctness wave — three classes of silent codegen failure found and killed, plus adoption iteration economics:

- **find_program path spellings never resolve cwd-relative** — shutil.which on a slash-containing spelling (build-aux/meson/gen-visibility-macros.py) "found" the script relative to the process cwd when clap init ran from the tree root, pinning a relative path every subdir'd custom_target then resolved against its own directory. Every such codegen silently no-opped in every meson tree adopted the natural way — gtk's gdkversionmacros.h and gdk-visibility.h never generated in-tree. Path-component spellings now resolve against the source dir exclusively, and codegen stderr is captured into warnings instead of swallowed — the silent except that hid this class for weeks is gone
- **options are scoped per project** — meson namespaces options per project: get_option inside a subproject answers its own meson.options default, never the parent's same-named one; subproject(default_options:) pins override the subproject's own defaults exactly like the -D command line. glib's subproject('gvdb', default_options: {'tests': false}) no longer materializes gvdb test targets inside every composition
- **full_path() on generated outputs** — the missing method stringified None into replace.py dictionaries; every wayland-protocols generated test unit carried `#include "None"` (127 compile failures inside the gtk composition)
- **gnome.mkenums resolves configure_file-copied templates** — harfbuzz's hb-gobject-enums chain (mkenums → fix_get_types → hb-gobject-structs) no longer collapses on a python-repr template path
- **clap init --adopt --force** — re-translate a tree after upgrading clap without losing generated build-tree artifacts; incremental adoption cycles cost minutes instead of hours
- gtk's gdkversionmacros generation now executes end-to-end in real adoptions; pipewire and cairo regressions byte-stable through the wave

Suite: 1326 tests green.

## 0.220.0

meson trees now materialize and correctly evaluate their entire dependency universes:

- **per-subproject variable scope isolation** — nested subproject execution no longer overwrites parent variables mid-flight (glib's configinc inside gtk); the foundational correctness fix for deep composition
- **wrap [provide] both forms** — variable bindings (pangocairo → libpangocairo_dep) and dependency_names overrides (gdk-pixbuf, graphene, epoxy)
- **bare-sha wrap-git fetches** — pinned commit revisions clone via fetch+checkout FETCH_HEAD
- **copylib declaration-dir pinning** — declare_dependency(sources:) resolves against the declaring directory; at-spi2-core end-to-end zero-error (libatspi, libatk, bus-launcher, 25 artifacts)
- **pkg-config version constraint truth** — '>=10.32' spacing normalized; glib's pcre2 version probe now resolves against satisfying hosts
- **dict merging and the fs module** — c_standards += {std: arg} merges, fs.name/replace_suffix/relative_to/exists answer real paths
- gtk's composition universe materializes end-to-end for the first time: glib+harfbuzz+cairo+pango+gdk-pixbuf+graphene+libepoxy+wayland+libtiff all evaluate and build inside one tree

## 0.219.0

The composition wave: meson trees now materialize their own dependency universe. Subprojects resolve against the project spelling them (nested subprojects live in their parent's own subprojects/ directory); .wrap files are fetched at adoption time — wrap-file downloads verify their sha256 and unpack, wrap-git pins shallow-clone their revision — so a tree carrying its dependencies as wraps builds against ITS OWN versions rather than the host's. The pango proof: glib, harfbuzz, cairo and fontconfig materialize inside the pango tree and libpango-1.0.so, libpangocairo-1.0.so, libcairo.so with its satellite family, the full harfbuzz family and the entire glib stack all archive in one build — 43 artifacts deep. Underneath: the dependency() fallback shares the subproject evaluation cache (execute-once across both spellings); the root build directory no longer shadows a subproject's own config.h inside its units; kwargs: dictionaries expand as keyword arguments exactly like meson; method calls expand keywords into **kwargs signatures (find_library required:false was invisible — the required-drop rule silently ate targets); bare @OUTPUT@ in multi-output custom targets expands as one argv element per output (fontconfig's makealias was overwriting the generated fontconfig.h with its own tail header); cc.preprocess runs the compiler's -E at adoption time with linemarkers stripped for downstream grammar tools; feature options answer the enabled/disabled/allowed tri-state truthfully. fontconfig converts end-to-end as a standalone tree as well: shared + static + fc-cache/fc-cat/fc-conflist + the test-binary family. Suite: 1320 tests green.

## 0.218.0

The gstreamer wave: the core of the multimedia framework underneath linux audio/video converts — libgstreamer-1.0.so archives with all 78 core units zero-error, alongside libgstbase, libgstcontroller, libgstapp, libgstnet, libgsttag, libgstrtsp-1.0.so, libgstmpegts and dozens of plugin libraries, out of a mono-repo adoption extracting 2285 native meson targets. The machinery underneath: a root meson.build now outranks any nested CMakeLists.txt (meson trees routinely carry cmake fragments inside subproject wraps); artifact-level collisions rename positionally when the lib prefix normalization would overwrite one library with another; subproject-scoped options — every subproject's own meson.options answers get_option inside that tree, so gstreamer's memory-alignment switch reaches its config.h; include order is compile truth — a target's own build ancestry precedes the tree-wide union so a sibling subproject's config.h never shadows it; custom_target inputs that are themselves configure_file outputs resolve to their build-tree path (the bison/flex grammar chain); and indexed @OUTPUT0@/@OUTPUT1@ substitution in every codegen execution branch. Also catalogued: libdisplay-info (the edid parser underneath every wayland compositor) full conversion with both diagnostic tools, and libslirp (qemu's user-mode networking) archiving zero-error. Suite: 1320 tests green.

## 0.217.0

The glib epoch: the foundation of the GNOME ecosystem converts end-to-end — libglib-2.0.so archives with 1971 exported symbols alongside libgio-2.0.so, libgobject-2.0.so, libgmodule-2.0.so, libgthread-2.0.so, libgirepository-2.0.so and libgnulib.a. The machinery underneath: real subproject support (subproject() executes the subproject's meson.build in the same interpreter universe, meson.override_dependency registers what it declares, and dependency() resolves those declarations before any pkg-config lookup); declare_dependency(sources:) splicing copylib units into every consumer; directory-scoped project() versions so a subproject never clobbers the main tree's version; a critical lexer fix — triple-quoted strings never matched because the single-quote alternative came first in the regex, silently evaporating every triple-quoted block in every meson tree since the first wave; compute_int compile-time constant evaluation; the iconv builtin dependency (in libc on glibc, no pkg-config file exists); feature-auto dependency truth; eager find_program resolution; fs.copyfile; gnome.mkenums with tree-carried templates and gnome.genmarshal through the host glib-genmarshal; and the gdbus xml-to-c codegen chain executing through the tree's own generated gdbus-codegen driver. Also converted in the wave: libass (the subtitle renderer inside mpv/vlc/ffmpeg) and libdrm (the direct rendering manager interface underneath every linux gpu stack), plus libepoxy closing to zero errors through the lexer fix alone. Suite: 1320 tests green.

## 0.216.0

The meson epoch: clap now natively interprets the meson build language — the second build-system class after cmake — with a full lexer, parser, and evaluator for the actual language (ternary operators, path-joining `/`, string methods, foreach/if regions, configuration_data objects, method kwargs). Adoption of meson-only trees needs zero configuration: `clap init --adopt` interprets the tree, evaluates probes against the real host with the zig toolchain (has_function honoring dependencies:, cc.links compiling files() objects, pkg-config truth for dependency(), linker probes for find_library), generates configure_file outputs in both template and whole-header forms, and executes compile-then-run codegen — custom_target commands whose tool is a target the tree itself builds get compiled with zig at adoption and run, exactly the trust contract of cmake -P script execution. The gnome module's mkenums_simple executes real glib-mkenums with meson's exact template wiring. Flagship conversions proven end to end: cairo (libcairo.so — the 2D graphics library underneath the linux desktop), dav1d (libdav1d.so, 5.7MB, plus CLI and fuzzers — the production AV1 decoder), wayland (both client and server libraries plus wayland-scanner generating protocol headers at adoption), libxkbcommon, fribidi (all six unicode tables generated by the tree's own compile-then-run gen tools), pixman (libpixman-1.so with mmx/sse2 simd archives), libepoxy (GL dispatch units generated from the tree's registry-driven python generators), json-glib (with glib-mkenums enum generation), libxmlb, and libevdev. Dependency composition reaches meson trees too: unfound optional dependencies drop their targets exactly like -Dfeature=disabled, python-module custom targets execute with @OUTDIR@ substitution, and generated .c outputs compile as units in their targets. Suite: 1320 tests green.

## 0.215.0

Chained-codegen evaluation-depth wave: libzip closes its final meter — the zipsh shell's command table generates with all 47 command entries through the full macro → cmake_parse_arguments → foreach → string-escape → -D-define → real cmake -P script chain, and the clap-built zipsh interprets add/cat/stat against real archives end to end. Four interlocking truths landed: string(REPLACE) executes in the sequential evaluator as plain literal replacement; if-regions with statically-decidable conditions (IS_ABSOLUTE, NOT, DEFINED, STREQUAL/EQUAL/MATCHES, host-platform vocabulary) execute exactly one branch, so negative-branch assignments no longer poison the running state; cmake_parse_arguments bindings emit as set() lines at the command's own position with IN LISTS positions protected as variable names, feeding the foreach unroller's positional replay exactly like cmake's own scope; and the custom-command scan unrolls and sequentially evaluates before extraction, with rooted OUTPUT spellings relativizing and define escaping collapsing for direct execvp invocation. Also in the wave: leveldb closes end-to-end through dependency composition — the full test target builds against clap-built googletest archives and runs 213 tests across 27 suites, closing the host-truth class of test harnesses entirely; macro codegen truth — variable-spelled cmake_parse_arguments lists resolve backward against their set() lines and the custom-command scan reads spliced+inlined text; .lib-suffixed link spellings convict off posix as the unambiguous msvc linker input they are; and the accumulator self-shadowing fix that frees libzip's conditional source surface. Catalog additions: libucl zero-edit, libdeflate, gifsicle.

## 0.214.0

Generated-source and system-library truth wave: pcre2 closes end-to-end — rc=0 with zero errors, both libraries and all three binaries, pcre2test matching regexes with correct capture groups — and curl master closes end-to-end: the clap-built curl 8.24.1-DEV answers HTTP 200 on real HTTPS through OpenSSL with libpsl linked. Three layers of generated-source truth landed: PROJECT_BINARY_DIR anchors enter the target-extraction capture vocabulary as the root constants cmake defines them to be; configure-output basenames exempt generated sources from the adoption-time existence filter; and configure outputs join the build's missing-sources exemption because the same build materializes them before compile. configure_file extraction now scans the evaluated text, so convicted-dead conditional arms stop overwriting each other's outputs — pcre2's EBCDIC chain copies the C-locale chartables exactly. And the find-module idiom translates namespaced imported targets spelled X::libY to the system library Y, because that is precisely what the module exists to import.

## 0.213.0

ZeroMQ composition wave: czmq+libzmq closes end-to-end — comp-czmq links rc=0 and the binary runs zsock_new/zsock_destroy against the clap-built composition, a production messaging stack with a C++ core behind a C API. Three truths landed: C++ probes compile as C++ everywhere — extraction carries lang for check_include_file_cxx and check_include_files(LANGUAGE CXX), the accumulation compile writes its probe with the driver's language suffix (zig c++ reads .c files as C exactly like clang), and the probe cache key includes the language so an answer never crosses the boundary; unconditional-region stripping now keeps multiline string content exactly when the command owning the string survives — libzmq's CACHE STRING description lost its closing line and the unterminated quote swallowed the entire ZMQ_USE_CV_IMPL_STL11 chain into a phantom string; and cmake's linker-language truth crosses the dependency boundary — a C executable whose dependency archives carry C++ objects links with the C++ driver, because the objects reference the C++ runtime the C driver never pulls.

## 0.212.0

Amalgam-truth and evaluation-position wave: lz4 and zstd close end-to-end — both CLIs roundtrip compression byte-exact — after amalgam-inclusion conviction learned that only unconditional textual inclusion drops a unit (lz4hc.c's partial inclusion of lz4.c inside #ifndef LZ4_SRC_INCLUDED with LZ4_COMMONDEFS_ONLY carries only static helpers; lacc-style -DAMALGAMATION includes never fire in a clap build). The evaluator gains two position-discipline truths: conditionally-assigned cache-bool declarations no longer seed as position-zero facts, and external_assigned protection no longer covers names the file under evaluation assigns itself — a variable the text assigns is position-bound, and seeding it early re-poisons the very gates that produce it. curl 8.11's CA-bundle autodetect chain now executes correctly in exact-input replication.

## 0.211.0

Composition-closeout wave: cpr+curl — the flagship C++ dependency stack — builds end-to-end from git pins, the consumer binary answering `cpr::Get` through the clap-built libcurl. Cross-dependency include wiring lets sibling dependencies see each other's headers; the project-named variable family (`cpr_VERSION`, `cpr_BINARY_DIR`) seeds exactly like cmake; math(EXPR) reads hex literals; dependency interface surfaces honor target-level scope truth; `cmake_dependent_option` evaluates variable-held defaults and bare conditions; `check_struct_has_member` reads quoted member spellings; and dependency system link libraries propagate to consumers because zig's lld does not walk DT_NEEDED chains through system search paths.

## 0.210.0

Probe-isolation and adoption-truth wave: try_compile source probes no longer receive foreign `-D` defines (cmake truth: only CMAKE_REQUIRED_DEFINITIONS reaches them), fixing the inverted HAVE_IN_ADDR_T answer that buried curl 8.11 under typedef collisions — curl 8.11.1 now builds end-to-end with a byte-correct generated curl_config.h. Compile-probe result variables join the evaluation vocabulary so unexecutable probes convict undecidable instead of executing inverted. Build-time probe answers now override baked-empty SIZEOF fragments, adoption of large trees runs 2.4x faster (libwebsockets 2m35s to 1m5s), plain `clap build` honors the delegation placeholder, export headers anchor at PROJECT_BINARY_DIR correctly, and probe facts reconcile after final-pass extraction corrections.

## 0.209.0

The codegen-trigger wave.

- **The cmake codegen executor runs on file(WRITE) vocabulary, not only missing inputs**: freetype's ftconfig.h chain never configure_file()s at all — cmake file(READ)s builds/unix/ftconfig.h.in, string(REGEX REPLACE)s the probe-conditional undef lines (HAVE_FCNTL_H/HAVE_UNISTD_H) and file(WRITE)s the result over the include path. The executor already interpreted exactly that shape; only the trigger missed it. freetype — the font rendering library behind virtually every screen on earth — builds end-to-end through extraction: libfreetype.a with the probe-corrected ftconfig.h.
- **Foreign-cpu-architecture directory partitions convict**: units under a directory named for a non-host cpu architecture (arm/aarch64/riscv/mips/powerpc/sparc/loongarch/s390 and family) compile only on that host — openh264's codec/common/loongarch reaches for LASX intrinsics no other target's compiler defines, and upstream's cmake gates the directory on the host processor exactly. The host's own family stays.
- **The real-world catalog keeps growing**: opus (libopus.a), little-cms (extraction), double-conversion (extraction), gflags, harfbuzz and bullet3 through the delegation shape, libpcap and wolfssl through delegation, libsoundio through extraction, and libqrencode's two-level dependency composition generating real PNG QR codes — all validated end-to-end in this window.

## 0.208.0

The conviction-cascade wave.

- **Non-product directory conviction everywhere**: targets whose every unit lives under test/example/sample/benchmark directories are never product artifacts — the cmake-target scan, the adoption flat-scan, and the blind tree expansion behind `clap build .` all hold the same truth, case-insensitively. box2d, chipmunk, rpmalloc, unqlite and clipper2 validate end-to-end on this wave alone.
- **Embedded cross-SDK port units convict by directory name**: units under esp32/rp2040/stm32/nrf5 paths exist only for their cross toolchain (ESP-IDF's driver/ledc.h, the Pico SDK's hardware/adc.h), and units under cmake/ are probe scaffolding, never product code (openjpeg's TestWindowsFSeek.c).
- **The autotools wave**: m4 bareword invocation needs no parentheses (`m4_define([MC_MAJOR], 2)` expands inside bare text exactly like the parenthesized form), unbracketed literal bodies capture, quoted AC_DEFINE values carry their quotes into config.h as the C string literal, and `-fcommon` joins the adopted-tree dialect leniency — pre-C99 tentative definitions are the commons contract every autotools-era tree was written against.
- **string(TIMESTAMP) is configure-time truth**: cmake stamps the date the configure runs and adoption IS the configure step, so hyperscan's BUILD_DATE substitutes exactly today. Embedded references inside captured scalars expand recursively — `set(HS_VERSION ${HS_MAJOR_VERSION}...)` carries the digits, never the reference spelling. hyperscan's hs_version.h generates with correct substitution and all four libraries archive.
- New validated catalog members: **libtomcrypt** (composition-proven against libtommath — SHA-256 digests correct), **zip**, **printf**, **box2d**, **unqlite**, **clipper2**, **chipmunk**, **rpmalloc**, **torsion**, **qrcodegen**, **jsoncpp**.

## 0.207.0

The positional-truth wave.

- **Variable-spelled target names resolve positionally**: cmake is sequential, and a reused scratch variable (tidy re-sets `name` for every target it declares) resolves to the assignment live at each call site — the file-final answer collapsed every target in the tree into one blob. HTML Tidy builds end-to-end: libtidy-static.a plus a working `tidy` binary.
- **Mutation-stream literals carrying embedded references survive extraction** (`minizip${MZ_LIB_SUFFIX}` no longer silently empties), and a positionally-replayed empty list expands away inside a larger token exactly like cmake's empty string.
- **configure_file entries with empty endpoints never reach the manifest** — foreach-routed copies whose loop variable never resolves (libgit2's `${HEADER_RELATIVE}.tmp` pipeline) are convicted instead of writing malformed manifests the builder rightfully refuses. libgit2 now archives libgit2.a + libllhttp.a.
- **Empty-valued defines are real defines**: `-DNAME=` passes through verbatim and the preprocessor expands NAME to nothing (libgit2's `add_definitions(-DPCRE2_EXPORT=)` visibility-suppression idiom).
- New validated catalog members: **tidy**, **sod**, **uriparser**, **vorbis** (composition-proven against libogg).

## 0.206.0

The composition-layout wave.

- **install-layout shadows close the dependency-layout gap**: consumers spell headers by the INSTALLED layout (`<cjson/cJSON.h>`) while vendored dependencies carry the tree layout — the install(FILES..DESTINATION) rules in the dependency's own cmake materialize as flattened copies under `.clap-install-shadow/` exactly like install() places them. mosquitto+cjson composes end to end through `clap add --git`.
- **quoted-define unescape in every define channel**: cmake unescapes `\"` inside add_definitions arguments — `-DVERSION=\"2.1.4\"` is a string literal, never backslash fragments; grouping-quote stripping no longer amputates escaped payload quotes.
- **the dep-provided link sweep**: a sibling target's propagated libraries can spell the dependency's own target names — once the dependency answers the name, every `-l` spelling of it leaves the link line; the archive already links.
- **OpenSSL::SSL carries crypto transitively** — the imported-target interface chain is cmake truth; BN_* symbols resolve exactly because the import chain links it.
- **the gnu dialect truth**: C_EXTENSIONS/CXX_EXTENSIONS default ON in cmake — C_STANDARD 90 compiles as gnu90, not strict c90; inline and the posix feature macros exist exactly there. kzip closes end to end.
- **cmake math(EXPR) truth**: integer division truncates like C, variables substitute from the running state, OUTPUT_FORMAT HEXADECIMAL emits the hex spelling — libde265's NUMERIC_VERSION BCD chain computes, and the H.265 codec archives end to end.
- **project() version visibility**: the version family (including bare PROJECT_VERSION and PROJECT_NAME) reaches every directory cmake enters — libssh's subdirectory templates substitute, and libssh archives end to end.
- **configured-output collision-shadow conviction**: a configured output landing beside the tree's own headers never drags its directory into the include surface when a system-header collision lives there — libssh's include/libssh/poll.h no longer shadows `<poll.h>`.
- **configure templates carrying binary fragments survive** — surrogateescape round-trips non-utf8 bytes exactly where the strict read crashed the whole step; PROJ's libproj.a archives.
- catalog additions validated end to end: libssh, libde265, kzip, nanopb, libtelnet, mosquitto (composition), portaudio, libsamplerate.

## 0.205.0

The dependency-composition wave.

- **cmake git dependencies adopt through the full translation machinery**: the flat heuristic adoption guessed what the cmake tree declares — which units the library ships, what the configure templates substitute, which probes answer the conditional chains. jansson-as-a-git-dependency poisoned its json_int_t with the windows spelling exactly because the region-blind capture is all the flat path ever had. now the same target extraction, probe fixed-point, and configure truth the main-tree adoption runs applies to every cmake dependency, and the consumer picks the library target and builds exactly it. validated end to end: jansson into hoel, re2+abseil regression byte-exact, zydis+zycore composition closing with libZydis.a.
- **configure_file truth in dependency manifests**: a dependency's generated headers are its interface — orcania-cfg.h is included by orcania.h itself. variable-spelled configure paths (${INC_DIR}/x.h.in into ${PROJECT_BINARY_DIR}/x.h) resolve statically, generated-header directories join the include surface, and substitutions scope to what the template references.
- **executable targets drop out of dependency manifests** — a dependency exists to be linked, not run; the library composition is the reviewable artifact.
- catalog additions validated end to end: capstone (zero-edit), zydis (composition).

## 0.204.0

The composition-truth wave.

- **TARGET_PROPERTY generator expressions resolve at generate time**: $<TARGET_PROPERTY:name,COMPILE_DEFINITIONS> collects every definition onto the named target first exactly like cmake — glog's object-library ferry composition works.
- **check_include_file_cxx enters the probe vocabulary** — glog's entire posix feature surface (HAVE_UNISTD_H and family) seeds, and every library unit compiles cleanly.
- **set_property(TARGET t APPEND PROPERTY SOURCES) is target_sources** spelled through the property surface — mbedtls 2.x programs carry their test-support units; ssl_client2 links end to end.
- **$<TARGET_OBJECTS:name> composes across files** — the tree-wide declared vocabulary proves the object target exists exactly like target_sources already trusts.
- **foreign-platform conviction inside cmake extraction** — evaluation over-includes platform if-arms it cannot prove; a unit including unguarded windows.h compiles on posix exactly nowhere, and the depth-zero conviction drops it exactly like autotools adoption already did.
- **export-header truth**: project-named binary-dir anchors strip, and the no-export macro family derives from the BASE_NAME stem independently of EXPORT_MACRO_NAME exactly like cmake's module.
- catalog addition validated end to end: lunasvg.

## 0.203.0

The inclusion-truth wave.

- **headers are includers too**: a tree header reaching for a sibling-dir header by quoted spelling earns the include root exactly like a source does — monocypher rc=0 end to end.
- **language bindings leave the coverage denominator**: bindings/ units (jni/qml glue) are harness exactly like tests — czmq's correct 42-unit extraction no longer reads as thin.
- **if(TARGET x) convicts against the tree-wide declared vocabulary** — flac rc=0 end to end, protobuf's positive half byte-exact.
- **unguarded windows.h convicts foreign on posix hosts** — same class as emscripten.h/freertos.h.
- catalog additions validated end to end: flac, monocypher, fastpfor, yyjson, jsonc, mpc, libjson, orcania.

## 0.202.0

The reachability wave.

- **aux_source_directory rewrite + list(REMOVE_ITEM) execution**: the cmake builtin glob rewrites to the file(GLOB) vocabulary, and REMOVE_ITEM executes in all three truth layers (capture walk, positional replay, sequential evaluator) with same-file spelling comparison — zlog rc=0, both libraries carry exactly their 23 units.
- **add_subdirectory reachability closure**: cmake execution is reachability — files no chain references never enter the build. cgreen's dead-leaf samples/ no longer invents uncompilable targets; vendored-dependency consumption (protobuf/abseil) intact.
- **sequential dir-define substitution**: add_definitions(-DVERSION="${APPLICATION_VERSION}") computes through the evaluator exactly like cmake.
- **variable-spelled target_compile_features**: coro's ${PROJECT_NAME} spelling resolves the cxx_std_20 floor — coro rc=0 (C++20 concepts).
- catalog additions validated end to end: zlog, cgreen, coro, csiphash, http-parser, libaco, json11, json-c, libdnet, lsqpack, sha2cdy, tinybignum, t1ha, tomlc99, tinydir, qlibc, yyjson.

## 0.201.0

The configure-generation truth wave: `file(STRINGS path var LIMIT_COUNT n)` captures the tree's static version files (paho-mqtt-c's BUILD_TIMESTAMP chain — the eclipse MQTT client now adopts and builds end to end), foreach unroll condition substitution treats regex-carrying iteration values as opaque text (pcre2 no longer crashes adoption with a python escape error), and included cmake modules evaluate `CMAKE_CURRENT_LIST_DIR` at the module's own directory exactly as cmake parses it (open62541's architecture-header generation chain). Validated end to end on this release: paho-mqtt-c rc=0 joins the catalog alongside the 86-tree green sweep.

## 0.200.0

The scope-truth and generator-expression wave.

- **PARENT_SCOPE writes are not local writes** — cmake scope truth is that set(X value PARENT_SCOPE) writes only the parent scope and leaves the file-local binding unchanged. the positional mutation stream recorded the export as a local reset, and libwebsockets — inlining export_to_parent_intermediate() into set(SOURCES ${SOURCES} PARENT_SCOPE) at file scope — had its library target hollowed from 152 units to the single file-local append.
- **mutation-only streams inherit the scope** — list(APPEND) mutates the variable's current value, the inherited scope included; the positional replay now seeds append-only streams from the inherited preset instead of starting from empty. libwebsockets' lib/CMakeLists.txt appends one display unit onto the 173 its children export, and the replay answered that one as the whole library.
- **config-conditional generator expressions evaluate at capture time** — for a single-config build with no build type $<CONFIG:Release> is FALSE exactly like cmake at generate time. IF/AND/OR/NOT/BOOL/EQUAL/STREQUAL/CONFIG/BUILD_INTERFACE evaluate nesting-aware; mimalloc's unity-or-full-sources choice resolves to the full 32-unit library and mimalloc joins the catalog end-to-end.
- **macro-ness is definition-site truth** — a macro body's PARENT_SCOPE exports survive inlining exactly like cmake's caller-scope semantics; functions keep the stripping behavior the wiredtiger composition needs.
- **tree-declared names are internal link edges** — a target name declared anywhere in the tree resolves as an inter-target edge, never a linker path; cmake resolves names against its target namespace first.
- catalog additions this wave: **mimalloc**, **munit**, **patchelf**, **picohttpparser**, **fmt**, **spdlog**, **cpu_features**, **log.c**, **tiny-regex-c**, **catch2** — all validated end to end.

## 0.199.0

The scope-inheritance and self-hosting wave: capnp compiles its own schemas.

- **capture sees the parent scope** — cmake executes parent scopes before children exist, so a variable the parent computed from its own directory anchors is already expanded when the child file runs. the per-file capture now inherits ancestor values nearest-scope-first at capture time; catch2 extraction zero -> 2 targets with 101/101 units voted.
- **.c++ suffix truth** — capnp spells every translation unit .c++ and the suffix vocabulary omitted it everywhere: extraction was zero targets, it is now 19 targets with 148/160 units voted.
- **compile_features propagate as usage requirements** — target_compile_features(t PUBLIC cxx_std_N) floors the target's standard and consumers compile at the highest requirement in their link closure. kj declares cxx_std_23 and never touches CMAKE_CXX_STANDARD.
- **quoted-define unescaping** — inside a quoted cmake argument the backslash is the escape character: VERSION=\"2.0-dev\" reaches the preprocessor as a clean quoted string instead of a stray-escape syntax error.
- **quadratic conviction scan eliminated** — the dead-pin scan searched the evaluated text once per assigned name; wolfssl's 6185-line CMakeLists hung the pipeline outright. one pass now collects surviving assignments and membership is exact-name. adoption infinite hang -> 80 seconds.
- **capnp self-hosts end to end** — the clap-built capnp_tool compiles a schema and emits correct C++ codegen through the equally clap-built capnpc_cpp plugin. 34 artifacts build; the only remaining failures are test units requiring cmake-time codegen execution, the documented self-hosting frontier.

## 0.198.0

The cross-file and coverage-truth wave.

- **cross-file target truth** — modern cmake splits a target across files: a bare add_library() declaration in the root (valid since cmake 3.11) plus target_sources() contributions in subdirectories. the parse layer now creates declaration stubs when target_sources references externally-declared names, and duplicate same-name extractions union their sources, link edges, defines and object refs instead of first-wins. nng extracts and libnng.a archives; the nng/libwebsockets/civetweb/libcoap zero-extraction class cracks open.
- **find_library seeds the linkable name** — a system library found in a standard linker path links as -l<name> exactly, so the inherited variable now carries the library name instead of a truthy placeholder that dissolved the edge. physicsfs closes end to end: the test binary links system readline.
- **conditional-content genex in capture** — `$<$<BOOL:${WIN32}>:content>` resolves the operand through captured variables first, then host truth (WIN32/APPLE/CYGWIN/MSVC/MINGW false, UNIX/LINUX true on this host); false branches contribute nothing instead of poisoning the list with literal genex text.
- **catastrophic-evaluation guard in the subdirectory scan** — macro-inlined expansion can corrupt region balancing and the evaluation then massacres the file; an evaluation that destroys depth-zero text (output under a third of a large input) is broken, not thorough, and the raw text survives instead.
- **coverage-vote truth** — unittest/unittests/fuzztest join the source-scan harness vocabulary matching the cmake scan, and vendored copies (third_party/deps/vendor/...) no cmake file references no longer count against extraction coverage: civetweb bundles four duktape versions for downstream consumers and compiles none, and counting them convicted an extraction that was already the byte-exact cmake truth. civetweb extraction zero -> correct; libcoap zero-extraction -> compile stage.
- catalog additions this wave: libogg, libxmp, libconfig, physicsfs, tinyalsa — all validated end to end.

## 0.197.0

The codegen-executor wave: the generate_cmakein class closes end to end.

- **`execute_cmake_codegen` interprets the static-transform subset of cmake as ordered writes** — file(STRINGS) a template into a list, foreach-line a string(REGEX REPLACE), file(APPEND) the result, file(REMOVE) resets the accumulator. byte-accurate against zlib-ng's real transform.
- **probe-conditional branch selection**: a variable convicted in both arms of if/else is no longer a coin flip — the derivation idioms if(NOT PROBE) set(X 1) and if(PROBE) set(X 1) resolve against host probe answers. zlib-ng's zconf-ng.h carries the byte-correct inactive NEED_PTRDIFF_T branch exactly as real cmake configures.
- **missing configure inputs survive for the codegen trigger** — generated intermediates never exist at scan time by construction.
- builtin binary/source dir anchors seed into configure-parse presets; the empty-value set(VAR "" CACHE) idiom convicts certainly-empty; the scalar-fallback scan folds case like cmake does.
- **zlib-ng 2.2 validated end to end** — libzlib.so and libzlibstatic.a archive with zero compile errors; libsrtp joins the catalog zero-edit.

## 0.196.0

2026-12-18

The linkage-vocabulary wave: nghttp3 closes end-to-end, protobuf-c extraction from zero to the full graph.

- **nghttp3 closes end-to-end** — libnghttp3.so, the static archive and the qpack example binary link with zero errors. cmake's legacy directory-scoped `link_libraries()` command applies its edges to every target the directory creates, and it is now in the extraction vocabulary exactly with that scope; system-library items flow into the libraries surface.
- **Recursive use-site expansion** — cmake expands captured values recursively at the use site: mbedtls's `${MBEDTLS_TARGET_PREFIX}mbedtls` target-name derivation now resolves instead of staying a literal reference forever, and never-assigned nested names are default-build empty exactly as cmake reads them.
- **get_filename_component PATH/NAME modes** — protobuf-c's MAIN_DIR derivation resolves; extraction went from zero targets to the full graph and libprotobuf-c.a archives end-to-end. PATH-family modes are pure string manipulation in cmake; only ABSOLUTE/REALPATH resolve against the base directory.
- enet joins the validated catalog (zero-edit, libenet.a clean); ngtcp2's core library archives (the crypto helper layer is host truth — gnutls is not on the host).

## 0.195.0

2026-12-18

The serialization-format wave: simdjson and cmark close end-to-end, flatc validated.

- **simdjson closes end-to-end** — `libsimdjson.a` archives from the fastest JSON parser's cmake truth, zero-edit. Configured-output directories are a necessary include surface but never a complete one: they now union into the derivation result instead of shadowing it wholesale, and a lone `.` no longer suppresses every real include root.
- **System-collision directories never earn include roots** — a directory carrying a header whose basename collides with the system vocabulary (libxml2's `include/private/string.h`) is a shadow trap under global flags; the headers inside stay reachable through their prefix spellings exactly as cmake's per-target scoping intends. libxml2 and simdjson both hold.
- **cmark closes end-to-end** — `cmark_exe` renders markdown to HTML; variable-held `BASE_NAME` in `generate_export_header` now resolves through the captured variables, falling back to the target name.
- **flatc validated** — the flatbuffers compiler compiles schemas to C++ codegen; documented in REAL_WORLD_BUILDS.

## 0.194.0

### cmake truth — the configure and capture chains

- **libxml2 closes end-to-end**: xmllint builds zero-edit, parses XML, and
  reports the math-derived version 21600. four layers: if(X MATCHES) carries
  CMAKE_MATCH side effects in the configure capture; depth-zero file(READ)
  and math(EXPR) outputs seed the conviction evaluation exactly like set();
  the seed scan reads variable names case-faithfully (cmake is case-
  sensitive — VERSION-style uppercase names never seeded before, in every
  tree); unconditional math outputs ride the capture preset like CMAKE_MATCH
  because the multiline arithmetic spelling does not survive evaluation
  textually.

- **libzip's library archives in full**: big literal source lists are cmake
  house style — ZIP_SOURCES spans 115 lines one token per line — and the
  quote-corruption guard read exactly that shape as corruption, collapsing
  the zip target to the conditional-append stragglers. the discriminator is
  content shape: list bodies carry only bare tokens, corruption carries
  command text and prose.

- **defined-empty variables expand to emptiness in embedded scalar
  position**: set(X "" CACHE ...) captures as the empty list because cmake's
  empty string IS the empty list — but expand_embedded read empty-list as
  unembeddable and left the reference verbatim, killing every target whose
  name derives through it (minizip-ng's MINIZIP_TARGET). undefined variables
  already expanded empty; defined-empty now joins them.

validated: suite 1258/1258, the twenty-plus-tree fleet green including
libxml2 rc=0, lz4/curl/xz/libwebp/zstd/expat/libzmq/jansson/libevent/libpng/
pcre2.

## 0.193.0

### cmake truth — anchor-derived glob patterns resolve

- **variable-held option defaults convict**: lz4 spells
  option(LZ4_BUILD_CLI "doc" ${LZ4_BUILD_CLI_DEFAULT}) — the seed scan
  matched no literal default and seeded OFF regardless, poisoning the name
  before the positional handlers could expand the variable; every if()
  below convicted false and the executable targets dropped out of
  extraction entirely. lz4 now extracts lz4cli + lz4_shared, and the CLI
  roundtrips compression byte-exact. valueless options keep their absent-
  default OFF truth exactly as before.


- **the anchor vocabulary is list-typed**: capture seeded the source-dir
  anchor family as bare strings while every consumer expects lists — a
  string reads its own length as the element count in expand_embedded, the
  variable survived verbatim into the pattern, and every
  ${CMAKE_CURRENT_SOURCE_DIR}-derived glob silenced to zero targets
  extracted. lz4 derives its whole tree this way; extraction now finds the
  library targets the patterns name.


## 0.192.0

### adoption truth — vendored cmake never constitutes the project, composition convicts by compilability

- **configured outputs anchor at the project root**: cmake puts the binary
  directory on the include path, and clap's tree-rooted output layout makes
  the project root that anchor — libcbor generates cbor/configuration.h
  precisely because consumers spell it "cbor/configuration.h", and without
  the root on the compile line every configured consumer failed its first
  include. any configure output carrying a directory prefix now earns the
  root include automatically.

- **carrier includes feed derivation**: composition excludes carriers from
  the library sources, and derivation scanned only what remained — a header
  named exclusively by a carrier (redis-cli's linenoise.h) never earned its
  directory and the composed tool failed its first include. the include set
  is project-global either way, so carriers scan beside the library units.

- **vendored-cmake recognition**: a tree whose cmake files live only inside
  vendored-dependency directories (deps/, third_party/, vendor/ and kin) is
  not a cmake project — redis carries no cmake of its own yet deps/hiredis
  ships one, and reading the tree as cmake-shaped adopted the dependency
  while a hundred first-party units went dark. vendored cmake files still
  feed extraction once a project's own cmake convicts the tree, so
  protobuf's vendored abseil composition is preserved exactly.
- **foreign-toolchain include conviction**: directories naming another
  platform's compiler compatibility layer (msvc, win32, windows) never earn
  include roots — jemalloc's msvc_compat/C99 carries a stdint.h that shadowed
  the real one on every compile line in the tree.
- **composition convicts by compilability**: a main-carrier whose
  unconditional includes resolve nowhere — not in the tree, not on the host
  — is an alternate build flavour for a platform binding the host lacks
  (htop's pcp-htop.c needing pcp/pmapi.h, mongoose's pcap tutorials), not a
  tool this tree can ship here. multi-carrier composition now discriminates
  exactly: htop/mongoose/htslib2/jq stay green while lua's lua+luac compose.

## 0.191.0

### dependencies — multi-library projects compose as a whole

- **multi-target path/git dependencies compose**: a dependency building
  several library targets no longer errors demanding a single pick — every
  library target builds, every archive links, and the consumer's `libraries`
  entries naming the dependency's own targets resolve to those archives
  instead of hunting system libraries nothing installed. the abseil shape
  (one cmake project, ninety-three libraries) is the canonical citizen:
  re2 — Google's regex engine — builds end-to-end against a git-pinned
  abseil-cpp with `clap add --git` + `clap build`, and a compiled
  RE2::FullMatch consumer executes correctly. static archives pull only
  what the link references, so whole-composition costs nothing at runtime.
- **external-dependency guidance at adoption**: cmake link entries naming
  targets the tree does not carry are never system libraries — the adoption
  now ends with the exact provisioning command (`clap add --git
  https://github.com/abseil/abseil-cpp`) instead of a link failure the user
  has to decode.
- **multi-tool trees compose every entry point**: several unconditional
  main() carriers no longer elect one survivor and drop the rest — each
  carrier composes as its own executable target over the shared library.
  lua is the canonical shape: lua.c beside luac.c now adopts to
  liblua.a plus working `lua` and `luac` binaries — the interpreter runs
  scripts and the compiler produces bytecode, where every earlier version
  silently dropped the compiler.

## 0.190.0

### adoption truth — the entry-point scan reads the preprocessor it scans

A heuristic-adoption release closing the conditional-entry-point class: units
whose main() hides behind preprocessor conditions now convict by the same
rules the platform's own preprocessor would apply.

- **bounded-preprocessor carrier scan**: the main() carrier scan no longer
  reads raw text — it evaluates `#if`/`#elif`/`#ifdef` positionally with
  boolean algebra over file-local macros and host truth (`__linux__`,
  `_WIN32` and kin). undefined identifiers read as false exactly as the
  preprocessor's zero-rule demands; undecidable positions stay conditional
  and the unit stays a library citizen instead of vanishing. sqlite3 — the
  most-deployed C library in existence — now adopts to a working `sqlite3`
  shell binary: `select 1+1, sqlite_version()` answers `2|3.51.2` from a
  clap-built executable where every earlier version dropped the shell
  because SQLITE_CDECL-decorated entry spelling hid behind conditions.
- **self-defined truthy macros convict**: a `#define` in fully-live position
  feeds the scan's own macro table, so `SQLITE_OS_UNIX 1`-style self-evident
  truths resolve instead of staying unknown.

## 0.189.0

### adoption truth — foreign platforms convict themselves, tools stop vanishing

A heuristic-adoption release: trees that are not cmake-shaped now adopt with
materially more honest target composition.

- **foreign-platform conviction**: a unit including an sdk-only header
  (emscripten.h, FreeRTOS.h, mgos.h, Arduino, ESP sdk) at preprocessor depth
  zero is the platform binding itself, not portable code — it drops out of
  the adoption instead of failing the build for a host it can never compile
  on. guarded mentions inside `#ifdef` compatibility sections stay. assembler
  units carrying arm-only directives (`.thumb`, `.eabi_attribute`) drop on
  non-arm hosts. mjs's fatal-include count fell from eight to two; duktape's
  emscripten layer is closed.
- **prefix-anchored include roots**: a dir-shaped include spelling
  (`"common/cs_dbg.h"`) now anchors at the header's host directory minus the
  spelling's own prefix — mjs's `src/common/cs_dbg.h` earns `-Isrc` instead
  of `-Isrc/common`, which left the compiler hunting
  `common/common/cs_dbg.h` forever.
- **library-plus-cli composition**: trees carrying library units beside cli
  harnesses no longer lose the tool. the static library stays free of entry
  points and every harness unit composes as its own executable target
  linking it — zopfli now adopts to libzopfli.a + libzopflipng.a plus working
  zopfli/zopflipng command-line binaries whose gzip output python-gzip reads
  back byte-exactly, where earlier versions produced the library alone and
  the compressor dropped out silently.

## 0.188.0

### regression anatomy — WiredTiger extraction restored, control flow scopes correctly

A patch release carrying three extraction-truth fixes discovered by
whole-catalog certification after 0.187.0:

- **WiredTiger extraction restored end-to-end** (68 targets, wt_objs carries
  all 231 filelist units, the wt binary reports WiredTiger 12.0.0 and
  materializes real databases). The regression mechanism was isolated offline
  against pipeline-exact inputs: the drop-dead evaluation pass truncated at
  the first unresolvable foreach — parse_filelist_source's loop over the
  file(READ) filelist — and 400k of mostly unconditional top-level text
  collapsed to 93k. Depth-zero statements can never be dead, so dead-region
  elimination is now treated as trustworthy only when proportionate; a
  pass that destroys two thirds of a file hands the scan the preserved truth
  instead, the project's documented honest direction of over-include.
- **return() scopes to the file it executes in** — an included module's
  top-level return ends the module, never the includer. The guard transform
  now runs per-file before include splicing instead of over the merged text,
  and tracks function/macro definition nesting so a definition body's own
  guard clause is never read as file control flow.
- **variable-indirect add_subdirectory descent**: shallow same-file
  set(VAR literal) assignments resolve in descent tokens, restoring edges
  like googletest's add_subdirectory(\${gtest_dir}) — the googletest/cmocka
  validation tree builds rc=0.

Plus a flaky-test race fix (pid file existence-versus-content under xdist
load) and distribution manifest repins.


## 0.187.0

### the cmake truth cascade — five flagship trees close end-to-end

The largest cmake-adoption wave in the project's history: 78 commits of
extraction truth, each validated against the behavior of real cmake. Five
flagship trees now build end-to-end from a zero-setup adoption:

- **protobuf**: protoc 39.0-dev compiles and runs — verified generating correct
  C++ and Python code from real .proto files. 206+ artifacts including
  libprotobuf, libprotoc and the upb plugins, with the full abseil-cpp
  dependency truth extracted (93 abseil libraries, interface chains resolved
  through merged-tree forwarding to fixpoint)
- **xz**: liblzma archives all 81 codec units and the xz CLI compresses with
  byte-exact roundtrips — python-lzma decodes clap-built xz output, real
  format interoperability
- **WiredTiger** (MongoDB's storage engine, 231 core units): the wt CLI
  creates real databases, 57 csuite executables and 23 examples build, the
  30MB shared library links — the deepest cmake tree in the validation
  catalog, rc=0 tree-wide
- **libwebp**: 23 artifacts, libwebp.a carries all 110 composed objects,
  cwebp compresses real PNGs into valid RIFF/WEBP files
- **zstd** and **quickjs**: zstd 1.6.0 CLI functional with exact roundtrips;
  qjs executes JavaScript

The general mechanisms, each one a class across every cmake tree:

- cmake imperative truth: positional freeze (values bind at the position of
  assignment, not the last write), cache first-write semantics, function
  scope per invocation, PARSE_ARGV binding at inline time, return() control
  flow at both function and file level, the empty if() conviction verified
  against live cmake ground truth
- host truth as configure truth: find_library/find_path/pkg-config answers
  probed against the real host, DEFINED ENV{} read from the process
  environment, string(COMPARE) computed through positional facts
- object composition is embedding: TARGET_OBJECTS flatten wholesale into the
  composite archive exactly the way cmake archives them, never interface
  forwarding; interface libraries forward all link edges to consumers
  through chains to fixpoint
- scope truth: per-target usage requirements (PRIVATE compiles in,
  PUBLIC/INTERFACE propagate), descent-chain variable inheritance instead of
  flat sideways leakage, conviction converging before dead regions drop
- performance: memoized function inlining, fixpoint evaluation and comment
  stripping — the adoption pipeline multiplies its scan passes over the same
  text, and the cache collapses them

Honest closures: libdeflate and fmt11 reproduce faithfully with bare zig
outside clap — toolchain incompatibilities in the pinned sources, not clap
bugs, verified by reproduction.

## 0.186.0

### conviction truth — the libzmq closure

**libzmq closes end-to-end**: libzmq.so, libzmq-static.a, libobjects.a and
benchmark_radix_tree all build — rc=0 tree-wide. platform.hpp carries exact
host truth: ZMQ_USE_BUILTIN_SHA1 defined, ZMQ_USE_GNUTLS correctly undefined on
a host without gnutls headers, sha1.c in the source list, wss_engine correctly
absent.

The general mechanisms, each one a class across all cmake trees:

- convergent conviction: a variable the text assigns but whose every assignment
  vanishes from the converged evaluation output is undefined in the real
  configure — yet the unknown-chain over-include fed those dead assignments
  into the fact stream, inverting cascades (zmq's `set(ZMQ_USE_GNUTLS 1)`
  inside the never-taken `if(GNUTLS_FOUND)` became fact and killed the
  builtin-sha1 chain). dead names are pinned as defined-empty plain facts —
  the evidence is the converged output itself
- quoted find_package scanning: `find_package("GnuTLS" 3.6.7)` is cmake-standard
  spelling, and missing the quote meant the host-absence answer never seeded
- evaluation facts seed only from unconditional assignments: a scalar the tree
  only ever assigns inside a conditional is a proposition the region evaluation
  itself must decide, not a configure-time constant
- harness directory exclusion is consistent: unittests/ escaped the skip while
  tests/ did not, so zmq's unit-test executables extracted while their
  testutil-static/unity link targets (declared in the skipped directory) fell
  through to bogus system-library flags

Regression-validated across the catalog: c-ares, curl, xz, libevent,
libarchive, libjpeg-turbo, libwebp all hold.

## 0.185.0

### program-order cmake truth — options, codegen, and the libzip closure

**libzip closes**: ziptool creates real zip archives python's zipfile reads back,
zipcmp and ziptool link and run. **fmt adopts natively**: the fmt static library
extracts with exactly the cmake-truth source set of the default non-modular build.

The general mechanisms, each one a class across all cmake trees:

- `add_custom_command` invoking cmake itself in script mode is exact-vocabulary
  codegen: the interpreter of the script is cmake, no approximation exists, and
  adoption IS the configure step — libzip's zip_err_str.c error-table generation
  is the canonical shape. gated on a host cmake binary: without one the output
  honestly stays unwritten
- `${CMAKE_CURRENT_BINARY_DIR}` seeds in configure capture — clap configures
  in-tree, so generated-source references spelling the anchor resolve into
  target unit lists exactly
- program-order option resolution: `option()` inside conditional branches was
  read region-blind and last-wins, so the arm cmake never executes decided the
  polarity. the sequential walk judges region conditions against the facts
  accumulated above them — libzmq's `if(EXISTS .git)` drafts cascade resolves
  to the exact truth of a git checkout
- preset precedence flips to cmake truth: `option()` is a no-op when the
  variable already exists — the first executed declaration creates the cache
  entry and later declarations cannot move it
- options seed configure-capture evaluation facts: `option()` is not an
  assignment shape so the capture scan never sees it, and every `if(<option>)`
  compound convicted dead there even where the target-source evaluation kept
  the region live
- nested variable indirection in condition evaluation: `if(NOT ${${AML_IF}})`
  expands the inner reference first and the expansion names the variable the
  outer reference reads — cmake_parse_arguments-style wrappers dispatch through
  exactly this shape. fires only on true nesting: a flat `${VERSION}` stays a
  reference the comparison machinery reads by name
- C++20 module units exclude from the confidence vote denominator: a module
  unit is never part of the default-build product (the pinned toolchain does
  not compile modules, and cmake truth agrees — fmt's module unit only builds
  with FMT_MODULE=ON)

Breadth validation against the wave: msgpack-c, pigz, rabbitmq-c, libucl, htop,
htslib, libpng, libsodium, snappy, utf8proc, libyaml, zopfli all adopt and build
clean — the catalog of validated cmake trees keeps growing.

## 0.184.0

### the curl and libarchive closures — cmake probe-truth parity

**curl fully closes**: the curl binary itself links with zero errors and answers
HTTP 200 on real network requests. **libarchive fully closes**: all six targets
build (libarchive.so/libarchive_static.a, bsdcat/bsdcpio/bsdtar/bsdunzip) and
bsdtar is behaviorally validated — creates and reads real tar archives, version
string byte-exact host truth.

The general mechanisms, each one a class across all cmake trees:

- project-defined `check_function_exists_*` probe macros extract pre-inline —
  the naming contract is the extraction (first positional the function, second
  the result variable), because the macro body expands to try_compile machinery
  the probe grammar does not speak and inlining erased the question entirely
- probe emission cap raised 256 → 1024: glibc function probes scanned first
  occupied the early positions and symbol probes were silently cut off
- feature-test defines (`-D_XOPEN_SOURCE`, `-D_GNU_SOURCE` family) filter out
  of probe compile flags — cmake compiles probes against CMAKE_REQUIRED_FLAGS
  alone, and libarchive's struct tm probes are the canonical disproof: strict
  XOPEN exposes `__tm_gmtoff` where the default world exposes `tm_gmtoff`,
  both answers inverted when probes answered for the wrong world
- `file(STRINGS)`/`file(READ)` resolve variable-held paths through embedded
  expansion, REGEX clause optional per cmake truth — libarchive's version
  chain (`build/version` 3009000 → VERSION=3.9.0 → BSDCAT_VERSION_STRING)
  resolves byte-exactly into the generated config.h
- standalone nested cmake projects excluded from adoption: a CMakeLists with
  its own `cmake_minimum_required` + `project()` that no add_subdirectory
  references is a separate project living inside the checkout (libarchive's
  build/la-lint clang-tooling utility), gated on the root CMakeLists existing
  so zstd's build/cmake shape — where the nested file IS the build system —
  survives
- multi-library find_package modules seed per-library variables —
  FindOpenSSL's `OPENSSL_CRYPTO_LIBRARY`/`OPENSSL_SSL_LIBRARY` spellings are
  exactly what real consumers (libarchive's crypto composition) read; without
  them EVP symbols compiled in while `-lcrypto` never reached the link line
- FindLibLZMA stem entry (lzma/lzma.h) — libarchive's xz filter composition
  resolves on hosts carrying liblzma


## 0.183.0

### cmake extraction correctness — the libevent wave

- cmake comments strip BEFORE multiline joining (comments end at the physical newline even inside one command; joining first glued comment text inline and jammed every following command onto one mega-line) — libevent probe extraction 80 → 133
- the comment stripper is bracket-argument aware — probe sources ride in `[[ ]]` literals and stripping inside them corrupted structure into a minutes-long join pathology
- probe header-compile filtering answers through the cached oracle in both loops — adoption of accumulation-heavy trees drops from minutes to seconds
- string(TOUPPER) execution skips variable-referenced input in substitution AND capture — uppercasing a reference spelling stored the reference itself, collapsing every derive-a-name probe to a lowercase name nothing consumes (libevent's entire foreach-over-list probe surface)
- the union scan reads self-referential `set(X ${X} item)` accumulation, and substitution expands text-assigned variables empty before their first assignment — cmake's own bootstrap truth for the idiom; probe headers now carry the real accumulated list
- libevent core library validated end to end: event-config.h carries real host truth, backend units compose through probe-conditioned gates, and `event_base_get_method()` answers epoll at runtime
- CTest literal test filter applies the same case-sensitive substring rule as the direct path (#1538)

## 0.182.1

hotfix: `clap --version` reports the release version again — the 0.182.0
bump updated pyproject but not `__init__.__version__`, the exact drift the
sync test exists to catch. plus the extraction wave below.

### extraction wave

- generator-expression wrappers capture as literal cmake text — `$<BUILD_INTERFACE:...>` include surfaces (rabbitmq-c's PUBLIC_INCLUDE_DIRS) no longer capture empty
- CMAKE_CURRENT_BINARY_DIR/CMAKE_BINARY_DIR/PROJECT_BINARY_DIR seed to the in-tree source root — build-interface spellings resolve
- generate_export_header honours BASE_NAME — rabbitmq-c's AMQP_EXPORT macros generate under the name consumers guard on — and emits the composite DEPRECATED_EXPORT/DEPRECATED_NO_EXPORT fixed vocabulary
- rabbitmq-c validated end-to-end: connection create/destroy roundtrips correctly

## 0.182.0

### cmake evaluator correctness

- undefined variable references expand to empty, not their literal — the self-referential shy-set cache idiom `set(V "${V}" CACHE ...)` no longer reads truthy on the second pass and resurrects regions already decided dead (#1520)

### adoption extraction truths

- COMPILE_FLAGS surfaces yield only macro-shaped tokens as defines — `-fPIC` no longer renders as `-D-fPIC` and breaks the command line; sqlitecpp validated end-to-end (#1521)
- cmake-declared harness targets drop when stem-named and framework-evidenced; C++20 module implementation units (first token `module;`) are never part of a traditional-library build; inclusion-amalgamation harnesses (a unit textually `#include`-ing a sibling .c) exclude by main evidence — snappy, semver build end-to-end (#1522)
- tree-declared non-imported target names veto system-library translation — a consumer's edge to an interface flags shell (simdjson-internal-flags) no longer sends the linker hunting a library that exists nowhere; the framework tree itself is exempt from harness filtering; unity-build products (gtest-all.cc) stay canonical — simdjson validated end-to-end, googletest restored (#1523)

### autoconf extraction truths

- the AC_DEFINE/AC_LIBOBJ couple gates compat units on the real probe variable — tmux's base64 compat unit binds to HAVE_B64_NTOP, not a stem-derived guess no probe declares (#1524)

### Validation

- simdjson: libsimdjson.a parses real JSON correctly end-to-end
- sqlitecpp: in-memory database insert/select roundtrips correctly
- semver, utf8proc, snappy: zero-error builds restored or newly validated

## 0.181.0

### cmake evaluator correctness wave

- escape-aware quote lexing in the multiline joiner: `\"` inside C probe bodies is string content, not a delimiter — wedged quote state no longer jams following commands into scan-invisible mega-lines
- probe facts thread into configure extraction capture, and region-discriminated capture skips assignments inside unevaluated if/endif chains — the shim contract becomes structural rather than accidental
- probe-vocabulary discrimination: HAVE_/_FOUND-shaped names are exempt from undefined-is-false conviction only when genuinely probe vocabulary; in a probe-answering world a probe-shaped name absent from the probe set is ordinary derived state
- position-correct conviction: the assigned_names shield no longer protects assignments inside regions evaluation already proved dead — libzip's crypto backend chain resolves on the actual host (only zip_crypto_openssl.c compiles, zipmerge/ziptool link)

### adoption truths

- harness cmake directories (ossfuzz/fuzz/benchmark/demo/testing) never declare product targets — libzip's fuzzer targets stop extracting as phantom build failures
- automake conditionals whose test rides an AC_ARG_ENABLE variable gate on the feature, not a dangling probe spelling
- namespaced imported targets learn BZip2::BZip2, LibLZMA::LibLZMA and zstd spellings — compression backends link the system libraries find_package located
- amalgamation detection generalizes beyond the tree root — duktape's four spellings of one library collapse correctly

### autoconf extraction truths

- configure.ac literal probes beat template-derived reconstruction (ncursesw/curses.h slash spellings probe correctly)
- AC_DEFINE quoting is part of the value — CONFIGDIR-style string literal defines parse as expressions again
- makefile += appends instead of overwriting — htop's linux platform routing becomes visible
- AC_ARG_WITH/AC_ARG_ENABLE default-action assignments extracted from macro arguments — htop compiles with zero errors end-to-end

## 0.180.0

### Fixed

- **cmake probe pipeline ordering** (#1506): the sequential substitution now literalizes computationally-derived probe names before the post-inline scan — libevent's `CHECK_INCLUDE_FILE_CONCAT` derive-a-name family (`string(REGEX REPLACE)` → `string(TOUPPER)` → concatenation leaving `${HAVE_FILE_DEF}` at call sites) extracts and executes: 80 probes where 39 survived, all 42 `EVENT__HAVE_*_H` accumulative header probes. The regression the probe-visibility wave introduced closes: libevent is back to its documented 8-error openssl-samples frontier with clean compilation
- **probe re-extraction unions across iteration passes** (#1504): probes discovered on earlier passes are never dropped when a later pass loses them to evaluation artifacts — extraction is monotonically accumulative
- **cmake function collection reads the spliced stream** (#1505): macros defined in `include()`d modules (libevent's `cmake/Macros.cmake`) are visible to inlining — they were invisible when collection read raw files while splicing concatenated modules into the top-level stream
- **`option()` help-text quoting** (#1503): multiword help strings no longer leak their second word as the default value when no explicit default follows — xz's `option(ENABLE_SMALL "Reduce code size...")` seeded the literal string "code" (truthy!) and poisoned the whole evaluation. Any cmake tree with multiword option docs and absent defaults was exposed
- **probe extraction reads the spliced stream** (#1502): probes living inside `include()`d cmake modules (xz's tuklib cascades) extract and execute; `../`-prefixed includes re-anchor to the correct directory
- **drop_dead rescue counts `option()`** (#1501): options mutated only inside dead regions no longer convict the option itself — pcre2grep extracts, builds and runs (capture groups correct, version 10.44 exact)

### Validation

- pcre2grep: extraction + build + capture-group correctness end-to-end
- lsqpack: zero-error build
- xz: zero-error end-to-end (xzdec byte-exact roundtrip) — the lexer-wave regression is closed at root
- libevent: clean compilation; the partial-probe-truth poisoning class (35 partial `EVENT__HAVE` defines with zero header-family defines) is closed by the pipeline ordering fix

## 0.179.0

### adoption — file(GLOB) evaluation, lexer fidelity, probe strictness consistency: pcre2/expat/qlibc/c-ares/libwebp validate

The cmake evaluation layer closes three independent correctness classes, and the validated-tree catalog crosses eighty: **pcre2** builds succeed end-to-end (`pcre2test` matches capture groups correctly), **expat** validates (`xmlwf` validates real XML), **qlibc** and **google benchmark** extract through nested-foreach glob construction, **c-ares** resolves real DNS through `adig`, **googletest** runs consumer suites to PASSED, **libwebp** round-trips encode/decode.

- **cmake: paren-in-comment lexing + case-insensitive option seeding** — comments carry no command structure and cmake is case-insensitive; the joiners honored neither, and pcre2's commented open paren plus uppercase `OPTION` spelling left every feature default unseeded. Width co-gating is consistent now: `SUPPORT_PCRE2_16/32` defines and width libraries read one truth. **pcre2 builds succeed end-to-end** — `pcre2test` links and matches capture groups correctly.

- **cmake: `file(GLOB)` evaluates against the tree** — projects computing source lists through glob patterns built in nested foreach loops (qlibc canonical) extracted nothing; the loops now unroll depth-aware, list accumulation splices whole, and the glob executes with cmake's own recursion semantics. **qlibc validates end-to-end**: four targets, zero errors, containers API correct.


- **probes: dialect leniency no longer leaks into probe compilation** — adopted-tree leniency flags (`-Wno-implicit-function-declaration` and friends) were reaching probe compilations, where they contradict the strict answers the adoption scan recorded: expat's `HAVE_ARC4RANDOM_BUF` answered one way at adoption and the other at build, so `xmlparse.c` compiled a call to a wrapper unit that had never entered the target. Probes now compile strict everywhere — one question, one truth. **expat validates end-to-end**: `libexpat.a` builds, `xmlwf` links and validates real XML documents.

## 0.178.0

### adoption — xz builds with zero errors end-to-end: endianness, struct probes and multiline options close

xz validates completely: zero compile errors across every target, `xzdec` decodes a python-lzma stream byte-exact, and the `xz` CLI itself round-trips compression byte-exact — the CLI units were the pollution victims all along. Three mechanisms, each a general cmake shape:

- **test_big_endian thread-through**: the variable is host truth for the whole file, but the sequential evaluator probes each condition against a fragment that never carries the call — extraction could never fire, so `if(WORDS_BIGENDIAN)` survived unknown and the big-endian define family leaked onto little-endian hosts. The walker now scans the file's vocabulary once and threads it through evaluation.
- **check_struct_has_member as a full probe kind**: extraction, execution and manifest round-trip. The compile test uses the null-cast sizeof chain — `((struct stat *)0)->st_atim.tv_nsec` compiles exactly when every segment of the dot-walk exists. On linux `st_atim.tv_nsec` answers true, the BSD `st_atimespec`/`st_atimensec` spellings answer false, and only the true one reaches targets.
- **multi-line option() docstrings join before seeding**: xz's valueless `option(ENABLE_SMALL "docstring spanning two lines")` never closed its quote on one line, went unknown, and `if(ENABLE_SMALL)` over-included BOTH arms — emitting `-DHAVE_SMALL` while still compiling the full-size tables the small build replaces, which is exactly the fastpos_table.c compile death.

### adoption — directory-define evaluation respects probe answers

A define gated on `if(PROBE_RESULT)` must strip when the probe answered false on this host. The directory-define scan evaluated the conditional text blind — probe facts never reached the evaluation — so xz's tuklib_add_definition_if chain emitted `HAVE_OPTRESET` (BSD-only, does not compile against glibc) into every linux target. The evaluation now carries the executed probe answers; unknown conditions stay over-inclusive exactly as before.

## 0.177.0

### adoption — makefile rule-line votes, LIBS extraction and union-resolution: pigz validates end-to-end

pigz spells its object dependencies on the rule line itself (`pigz: pigz.o yarn.o try.o`) rather than through a variable — a scan that only reads variable assignments never saw them, and the link starved. Rule-line dependency objects now vote for compilation, `LIBS`/`LDLIBS` -l tokens reach the manifest libraries, and automake conditional regions resolve across the union of every assignment, because membership asks "built in ANY configuration" where pruning is destructive and over-inclusion is safe. The repair surfaced a newline-eating assignment scan that had been load-bearing on htop by accident — fixed honestly, htop stays zero-error. **pigz validates: compresses to gzip python's zlib reads byte-exact, decompresses back round-trip.**

### adoption — angled in-tree includes earn their host directory

`<whereami.h>` spelled angle-bracketed beside its source never resolves source-relative — the host directory joins the include set when the tree carries the header, and subdir-shaped spellings (`<rabbitmq-c/amqp.h>`) resolve against the parent of the header's subdir. **whereami validates zero-edit.**

### cmake parse — quote-aware call-site scanning in function inlining: the expat configure chain lands

macro invocations carrying parens inside quoted arguments — expat's `expat_shy_set(... "Make use of arc4random function (ON|OFF|AUTO) ...")` — truncated at the first inner paren under the naive regex scan, and the dangling tail's unbalanced quote corrupted every region depth downstream: the evaluator stripped the entire copy_bool expansion wholesale. The replacement scanner walks the call text quote-aware, the way cmake sees it. **expat's adopted manifest now carries XML_GE=1, XML_DTD=1, XML_NS=1 and XML_CONTEXT_BYTES=1024 — the full feature-macro family correct end-to-end.**

### adoption — amalgamation overlap detection: mongoose validates end-to-end

mongoose ships the amalgamation at the tree root AND the split units it was concatenated from in `src/` — globbing both links every symbol twice, and the build died with hundreds of duplicate-symbol errors. The evidence chain is exact: a root-level `.c` sharing the tree's name, large enough to be a concatenation, carrying the function definitions of several split units. Overlapping definitions cannot coexist in one link, so the split units are the same code spelled twice and the amalgamation is the canonical distribution — adoption drops the overlapped units. **mongoose validates: zero compile errors, `mg_str` API correct.**

### adoption — empty submodules earn a named warning instead of garbage errors

Trees vendor dependencies as git submodules, and a clone without `--recurse-submodules` leaves them empty: htslib's units then fail on htscodecs headers and snappy's on third_party googletest with errors that name nothing real. Adoption now parses `.gitmodules` and warns exactly which submodules are empty and how to clone properly.

### adoption — cmake NONE/-NOTFOUND sentinels never reach include directories

libevent's `LIB_OUTER_INCLUDES` carries the literal token `NONE` as a sentinel, and cmake's own `-NOTFOUND` spellings are the failure values of find_* probes — both leaked into the include path as `-I<tree>/NONE`. The extraction filters both spellings.

### adoption — implicit-function-declaration leniency for adopted trees

kubazip's zip.c calls posix functions with `<unistd.h>` gated behind a macro nothing defines — gcc silently linked the implicit declarations for decades and the upstream contract is exactly that. clang16 makes them hard errors, so adopted trees gain `-Wno-implicit-function-declaration` alongside the existing leniency flags. User projects stay strict. **kubazip validates: python's stdlib zipfile reads the archive byte-exact.**

### adoption — demo/ directories join the skip vocabulary; breadth validations continue

`demo/` is the same non-product shape as `examples/` and joins the skip vocabulary. The breadth sweep validated **ryu** (shortest-roundtrip float formatting correct), **cJSON** (upstream test suite passes), **sds**, **json-c** (parses correctly through the real API) and **iniparser** end-to-end.

### adoption — bare example/bench/demo stems and hyphenated harness spellings join the exclusion

linenoise's `example.c` and libuev's `src/bench.c` are harness mains sitting beside the library sources: their presence in the glob flipped artifact inference to executable and linked the benchmark as the product. Bare stems join the suffix exclusion, and hyphenated spellings normalize before matching — `linenoise-test.c` is the same harness as `linenoise_test.c`. linenoise now adopts as exactly what it is: `artifact = "static"`, `sources = ["linenoise.c"]`, and the build produces `libpt-linenoise.a`.

## 0.176.0

### cmake probes — check_linker_flag extraction and execution

`check_linker_flag` is fixed-vocabulary cmake: the question is whether the linker accepts the flag at all, answered by linking a trivial translation unit with it — zstd's noexecstack asm gate is the canonical usage. The probe is pass-through honest exactly like cmake's own check: gnu ld tolerates unknown `-z` keywords with a warning, and both answer true there. Direct statement-level calls extract as a new `linker_flag` probe kind.

### autotools adoption — config.h synthesizes even when the tree probes nothing

probe-less autotools trees are the same autoheader shape: libuev declares `config.h` in `AC_CONFIG_HEADERS`, every unit includes it, and `configure.ac` carries zero `AC_CHECK` probes — autoheader still emits the template, empty or not. The synthesis condition required a non-empty probe set, so the header never materialized and every unit failed at the include. Zero probes means an empty template, not no template. **libuev validates: zero compile errors end-to-end.**

### adoption — harness-stem units never enter flat source discovery

units named `*_test`, `*_unittest`, `*_benchmark`, `*_bench` or `test_*` are harness code even when they live at the tree root: they need test harnesses the tree does not vendor and fail the adoption build for units nobody ships. snappy's `snappy_unittest.cc` is the canonical shape. cmake-extraction paths compose target sources upstream-explicitly and never read this scan, so deliberate upstream test targets are unaffected. **snappy validates: `libsnappy.a` roundtrips compression byte-exact** (175000 → 8313 bytes).

### adoption breadth — fuzzing/reference-projects skip; msgpack-c and libtommath validated

Fuzzing harnesses and vendor reference-projects are never product units: inih's `fuzzing/inihfuzz.c` carries its own main and mongoose's `reference-projects/` are stm32 example firmware — both corrupted the adoption when globbed in, and both directory names now join the skip vocabulary alongside `fuzz/` and `examples/`. Two more trees validated end-to-end in the breadth sweep: **msgpack-c** (pack/unpack roundtrip correct) and **libtommath** (bignum arithmetic correct across limb boundaries).

## 0.175.0

### c-ares probe chain lands — 39 → 3 compile errors

Three mechanisms close the type-probe chain end-to-end. The sequential evaluator's assignment pattern now tolerates close-parens inside quoted values — probe-source accumulation spells `int main() {` inside the quotes, and a naked `[^)]` stopped at the first paren, silently dropping the assignment and truncating every probe at the includes. Source-kind probes gain the same tolerant header filtering the symbol and type-size probes already carried: the superset accumulation unions windows-only headers onto a linux probe, and the faithful build-time reading compiles exactly the headers that compile, dropping unexpanded `${...}` corruption unconditionally. Result: every struct/type probe answers correctly — `HAVE_STRUCT_TIMEVAL` and family emit true, the redefinition cascade is gone, and c-ares drops from 39 compile errors to 3. Honest remainder: the `SEND_TYPE_ARG1` derivation chain loses its cross-reference expansion in configure capture (the assignment arms evaluate but the reference reads empty), and the shared target waits on it.


### probe pipeline — union append-scan defeats the save/restore epilogue clobber

c-ares snapshots `CMAKE_EXTRA_INCLUDE_FILES`, appends per-probe-header through the detection chain, then restores the original — last-wins capture reads the restored empty value, and every type probe lost its include context. The probe pipeline now union-scans every `list(APPEND)` regardless of position: evaluation already convicted false branches away, and the build-time probe executor filters missing headers tolerantly, so the union is safe over-inclusion exactly where last-wins is wrong. c-ares probe content now carries the full posix header chain; the remaining class (self-referential `SET(X "${X} more")` accumulation truncating before the probe body) is the documented positional-capture frontier.


### simdjson core validated — codegen-accumulator call-site rewriting

simdjson never invokes `target_include_directories` in the static text: `simdjson_add_props` accumulates the command as a string, writes it to a generated script with `file(WRITE)`, and `include()`s that script later — the include surface exists only as runtime-generated content. Adoption now detects the accumulation shape generically (the command parameter referenced inside an accumulated string, never in statement position) and rewrites the call sites as direct invocations — exactly what the generated script performs. Two splice-class fixes landed with it: builtin-module filtering no longer convicts tree-local `cmake/...` paths that share the `CMAKE` prefix, and module resolution probes the including file's own directory before walking upward. **simdjson validates: `libsimdjson.a` parses real JSON correctly** (DOM roundtrip, correct values). Honest remainder: developer-mode benchmark/test units want their own harness headers (`counters/`, external `nlohmann/json.hpp`) — the core library is the validation.


### cmake adoption — include() textual splicing closes the module-variable class

`include()` is textual inclusion in cmake: a tree-local module's statements execute inline at the include position, and trees keep decisive vocabulary in exactly those modules — zstd's `AddZstdCompilationFlags` carries the entire compiler-flag and ASM-feature chain. Adoption now splices tree-local modules inline before every scan (cached per file), resolving the conventional module layouts (`CMakeModules/`, `cmake/`, nested roots) with cycle protection. Builtin cmake modules (`Check*`/`Find*`/`GNUInstallDirs` family) stay untouched — they are cmake's own machinery and the probe extraction reads their invocation forms directly. zstd validates end-to-end through the spliced stream: zero compile errors, portable build roundtrips compression byte-exact.



### curl validated — escaped literal quotes survive capture; libdeflate validated zero-edit

- `set(OS "\"${CMAKE_SYSTEM_NAME}\"")` assigns its value with the quotes included — curl's `#cmakedefine OS ${OS}` template expects exactly that, and the capture's defensive quote-stripping consumed them as if they were cmake grouping quotes. Escaped literal quotes now survive as value content. curl's compile errors dropped to zero across the library and tool units; a consumer links the 170-object `libcurl` archive and `curl_version()` answers correctly. The honest remainder is the `hugehelp.c` code-generation frontier (perl-driven custom commands), which gates only the CLI tool's manual compression. libdeflate validates zero-edit alongside: zero compile errors, deflate roundtrip byte-exact — a pure beneficiary of the accumulated probe and dialect waves.

### zstd nested-cmake-root adoption — get_filename_component capture, escaping-path rooting, uppercase .S assembly

- zstd's cmake lives entirely at `build/cmake` and derives its source root procedurally: `get_filename_component(ZSTD_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../.." ABSOLUTE)`. Three mechanisms closed: the static path normalization now captures (the whole `LIBRARY_DIR`/glob chain materializes), extraction rooting re-roots escaping sources as the `../` spellings the build resolves instead of dropping them, and `.S` uppercase assembler-with-preprocessing joins the compilable suffixes (it was documented in the comment and missing from the set). Result: 4 targets extract, `libzstd_static.a` archives the full 38-unit library. Two further mechanisms closed the tree end-to-end: `add_compile_options` carrying `-D` tokens joins the directory-define extraction, and directory definitions apply to targets in the SAME file exactly like children (they only reached descendants before). **zstd validates end-to-end: zero compile errors, the portable build roundtrips compression byte-exact with correct version** — the honest remainder is the amd64 assembly acceleration behind an include-module option chain.

## 0.174.0

### Directory-scoped defines inherit parent-to-child exactly — sibling subtrees never cross-contaminate

- `add_definitions` inside a subdirectory now reaches that subtree's targets and its children only. The accumulation was a single flat list across the whole tree: curl's `lib/` adds `BUILDING_LIBCURL` for the library targets, and the leak carried it into `src/`'s tool units, where it undefines the curlx macro aliases the tool headers need — curl's tool compile errors dropped 16 → 5 on exactly this fix. xz and libevent regression-checked clean.


### curl's curl_internal_test probes extract through the CMAKE_FLAGS wrapper

- `try_compile` probes whose selector rides inside `-DCOMPILE_DEFINITIONS:STRING=-DTESTNAME` (curl's entire `CurlTests.c` vocabulary — the nonblocking/socket probe family) never matched the direct-keyword extraction, so the probes never ran and the macro's own if/else set-cascade wrote static inverted literals no build-time probe could correct. 25 additional probes now extract and answer against the host toolchain exactly: `HAVE_FCNTL_O_NONBLOCK` answers true and every `IOCTLSOCKET` variant answers false on linux, which selects the correct `nonblock.c` arm. curl's compile errors dropped 16 → 5 across this wave; the remainder is the escaped-quote capture class (`set(OS "\"Linux\"")` losing its literal quotes) and is honestly open.

### libwebp validated end-to-end — object-composition archives, Makefile.am source contracts, hygienic function inlining, and case-honest cmakedefine truthiness

- **libwebp validates end-to-end: zero compile errors, `libwebp.a` composes from the object-library members, and a consumer encodes a real lossless RIFF stream and decodes it back byte-exact.** libwebp's build is the hardest cmake composition shape yet adopted: source lists live in automake `Makefile.am` files the cmake script parses at configure time, the final library is pure `$<TARGET_OBJECTS:...>` composition over object libraries, and probe outcomes gate the dialect. Five mechanisms closed:
- **cmake object composition is physical linking**: `add_library(webp $<TARGET_OBJECTS:webpdecode> $<TARGET_OBJECTS:webpdsp> ...)` means the member objects physically enter the aggregate archive. Extraction now carries object libraries as static archives with link edges, pure-composition targets root correctly, and the build merges member objects into the aggregate archive (`ar x` + per-archive member prefixing + batched re-archiving) — the linking truth cmake itself implements.
- **`parse_makefile_am` emulation**: libwebp's cmake reads its source lists out of `Makefile.am` files with upstream's own regex. The emulation contract executes exactly that scan per call site — repeated calls for the same output variable accumulate, exactly cmake's semantics — and seeds the extraction presets.
- **emulation presets are authoritative over capture re-derivation**: once the emulation contract has executed the procedural computation, the inlined body's capture-time re-derivation is strictly weaker (foreach-loop appends over `file(READ)` data are opaque, and the body's scratch variables share names across expansions — contamination, not truth) and no longer overwrites it. `set(X ... PARENT_SCOPE)` writes never create the variable in the captured scope either — cmake's own semantics — the export path for these contracts is the preset, not the capture.
- **paren-balance joining in the extraction evaluator**: a cmake command IS its balanced parens — walking unjoined physical lines mis-tracks the region nesting of everything after the first multiline command, and pcre2's library targets vanished through exactly that. The extraction path now joins the way the cmake lexer itself does; unparseable multiline conditions still evaluate unknown and over-include, which is the honest direction.
- **multiline command fragments no longer crash the sequential evaluator**: a continuation line carrying only the closing paren reached the assignment walker as a pseudo-command and broke re-adoption of every tree whose `set(` spans lines (jansson, pcre2) — a regression the sequential evaluator wave had introduced.
- **cmakedefine false-spellings are case-insensitive**- **cmakedefine false-spellings are case-insensitive** — the preprocessor truth cmake implements. `#cmakedefine` treated the string `FALSE` as true through a case-sensitive exclusion check, and `#define WORDS_BIGENDIAN 1` landed on a little-endian host: the decoder read every bitstream byte-swapped. x86_64 hosts also seed `CMAKE_C_BYTE_ORDER` as `LITTLE_ENDIAN` host truth, so the selection chain evaluates the correct arm in the first place. The false-spelling bug touched every cmakedefine tree — this fix is generically load-bearing far beyond libwebp.


### lcms2 validated end-to-end — PARENT_SCOPE exports in flattened inline scope, walker fact hygiene

- **PARENT_SCOPE exports capture in flattened inline scope**: cmake function-to-function exports (`set(X ... PARENT_SCOPE)` inside a helper the caller inlines) are the only way values escape — lcms2's entire modular shape (`lcms2_add_library` consuming `_lcms2_collect_sources`' exports) extracts now: 4 targets, both width libraries with the full 26-unit core, and **lcms2 validates end-to-end** (white-point conversion correct, sRGB profile creates, version 2.20 exact). The positional replay layer respects preset authority exactly like the capture layer does — libwebp's byte-exact roundtrip holds with zero sharpyuv contamination. The regression battery is unchanged: xz/jansson/libucl/htop zero errors, libevent at its documented frontier.
- **the sequential walker strips PARENT_SCOPE metadata from facts**: `set(X 0 PARENT_SCOPE)` recorded `0;PARENT_SCOPE` as the fact value — truthy through every false-spelling check, inverting every conditional consumer below.
- lcms2 remainder, honest: probe-conditional define accuracy inside nested module-function control flow (`HAVE_GMTIME_S`, `WORDS_BIGENDIAN` defines) and variable-held consumer link edges — the library itself is validated correct.

### xz validated end-to-end — the sequential program-order evaluator closes the NLS cascade

- **xz 5.x validates end-to-end: zero compile errors, `xzdec` decodes a real python-lzma stream byte-exact.** The last remainder was the NLS cascade, and its root cause was the deepest evaluator bug yet found: the scan-evaluate fixpoint *oscillated* on self-referential cascades — `if(ENABLE_NLS AND ...) set(ENABLE_NLS OFF)` consumes its own evidence, because once OFF applies the cascade region strips and the rescan forgets the mutation ever happened, flipping the facts ON/OFF/ON across rounds.
- **the conditional evaluator is now a single-pass program-order walk** — cmake's actual execution model. Arm conditions evaluate in order against facts accumulated from the lines above them; the first true arm inlines, unknown chains pass through verbatim for later rounds. Position discipline is the whole point: a mutation never poisons its own enclosing gate, so curl's `if(NOT CURL_DISABLE_LDAP) ... set(CURL_DISABLE_LDAP ON CACHE BOOL "" FORCE)` chain survives exactly the way the real configure executes it, while xz's cascade still propagates OFF to every region below the mutation.
- **the walk learns the assignment vocabulary as it goes**: `option()` (forward-seeded at top level only — cache entries are order-independent in practice, but an option inside `if(WIN32)` executes conditionally and stays undefined on linux), `cmake_dependent_option`'s fixed module semantics, valueless cache declarations reading false, multiline commands joined by paren balance with quoted-scalar newlines preserved whole.
- **fixpoint rounds re-seed with position discipline**: facts the text itself assigns are position-bound and never become position-zero seeds again — enrichment is limited to names the text never assigns, so scan feedback can never re-poison an already-decided gate.
- regression battery clean end-to-end: xz/jq/htop/jansson/miniz/libucl/pcre2 all at zero compile errors.

### libjpeg-turbo compiles with zero errors — adopted-tree dialect leniency and quote-aware region tracking

- **libjpeg-turbo's compile errors are zero**: every translation unit including the 12/16-bit multi-precision variants compiles. Three mechanisms closed:
- **adopted-tree dialect leniency**: clang 16+ (the bundled zig cc) promotes incompatible function-pointer assignments and loose pointer conversions to hard errors, while gcc — the reference toolchain the cmake/autotools ecosystem is written against — keeps them warnings. libjpeg-turbo's multi-precision simd dispatch is correct upstream code that simply predates the tightening. Adopted trees now compile with `-Wno-incompatible-function-pointer-types -Wno-incompatible-pointer-types -Wno-int-conversion`; user-authored projects keep full strictness. Leniency here is fidelity to the upstream toolchain contract, not laxness.
- **quote-aware region tracking in the unconditional filter**: probe bodies carry C source whose own `if`/`endif` spellings are string content, not cmake commands — they moved the region depth and swallowed every top-level assignment after the first probe (libjpeg-turbo's `THREAD_LOCAL` selection vanished, and the raw-text fallback then substituted the dead MSVC arm `__declspec(thread)`). Escaped quotes inside strings are handled exactly.
- the remaining libjpeg-turbo boundary is honest and documented: the `jsimd_*` symbols are NASM assembly objects, and clap ships no assembler path — the undefined references at link are exactly the extern boundary, not an extraction gap.

### nano 9.3 validated end-to-end — shell-variable-indirect defines and default-on feature semantics

- **nano 9.3 validates end-to-end: zero compile errors, the binary answers its version.** Two autotools mechanisms closed:
- **shell-variable-indirect define values**: autoconf projects compute flag spellings in shell variables and define through the indirection — nano's `nano_reg_extended` holding `REG_EXTENDED` or `REG_EXTENDED | REG_ENHANCED` depending on the enhanced-regex probe. The assignments are static text; last-wins reads the else-branch bias, which is the minimal-host answer — correct on glibc where `REG_ENHANCED` does not exist.
- **the enable-feature idiom is autoconf's default-on shape**: `if test "x$enable_x" != xno` gating `AC_DEFINE` means the feature is ON unless the user disabled it, and adoption carries no user args. Features proven default-on this way write `["default"]` in the manifest's `[features]` table — a non-empty value now means default-enabled at build time, riding the compile line as `ENABLE_<NAME>` exactly the way the preprocessor contract expects. Opt-in features stay empty exactly as before; the review edit is one line either direction.
- **xxhash 0.8.3 validated end-to-end**: zero-edit adoption, zero compile errors, and `xxhsum`'s hash output matches the reference implementation byte-exact.

### Derive-a-value probe loops execute — libjpeg-turbo's jconfigint.h emits, 159 → 58 errors

- **first-match probe loop extraction**: `foreach(V ${LIST})` around a source-compiles probe with `if(PROBE) set(TARGET ${V}) break()` is fixed cmake vocabulary in everything but name — the first candidate whose probe compiles wins, which is exactly cmake's semantics (libjpeg-turbo derives `INLINE`/`HIDDEN`/`THREAD_LOCAL` exactly this way). Static extraction cannot model `break()`, but adoption's probes already execute against the host toolchain — so each candidate is compile-probed in list order and the first passing one binds. Candidate lists assemble through mutation-order tracking with quote-aware tokenization: `inline __attribute__((always_inline))` is one candidate, parens and spaces and all.
- **the configure-value charset admits parens**: INLINE-class values are code fragments — the fossil filter's charset excluded `()` and first-match bindings died at the gate.
- **libjpeg-turbo 159 → 58 errors**: `jconfigint.h` emits with correct `INLINE`/`HIDDEN`/`THREAD_LOCAL` substitutions — the 146-file not-found class is closed. Documented remainder: the multi-precision compilation model (same sources compiled per `BITS_IN_JSAMPLE` variant) and the archive naming composition.

### Evaluator correctness wave — assignment-shadows-option scoping, false-spelling normalization, EXISTS evaluation

- **cmake scoping truth — assignments shadow options**: a `set()` after `option()` creates the normal variable every later `if()` reads, exactly the way cmake scoping works — the assignment now wins the lookup over the cache entry. xz's `ENABLE_NLS` cascade (option ON, then `set OFF` inside the gettext-missing branch) is the canonical shape this unlocks.
- **false-spelling normalization for list-wrapped values**: preset probe facts travel as adoption's list-wrapped scalars (`["0"]`), and a bare non-empty list is truthy in python regardless of what the scalar inside it says — the false scalar (`OFF`/`FALSE`/`NO`/`0`/empty/`-NOTFOUND`) now decides, never the container.
- **`if(EXISTS path)` evaluation**: resolves against the host filesystem the way cmake's own check does, with `${CMAKE_CURRENT_SOURCE_DIR}`-style prefixes stripping to the adoption root — the xz NLS cascade hinges on `po/uk.gmo` being absent.
- **fact-scan last-wins**: when the unconditional text assigns the same variable twice, the later assignment wins the fact scan — cmake's imperative execution order, previously first-wins.
- **`intl` in the find_package stem table** — gettext's library probes resolve to the host stem.


### Added

- autotools adoption: makefile-generated headers the git tree never ships
  are synthesized — the version header sed'ed from the distribution version
  (jq's src/version.h, resolved through git describe exactly as upstream's
  own primary path does), the git-conditional revision stub (nano's
  revision.h — empty is literally correct when every consumer is
  ifdef-guarded), the static-echo fallback file (jq's config_opts.inc), and
  the sed stringification embed (jq's builtin.inc generated from builtin.jq
  at adoption time). **jq validates end-to-end: zero compile errors, real
  JSON processing, correct describe-derived version.**

- autotools adoption: AC_C_BIGENDIAN extraction — endianness is a target
  truth probed by compiling against the target compiler, so cross builds
  answer for the target. jq's IEEE_8087/IEEE_MC68k pair materializes and
  jv_dtoa.c (David Gay's dtoa, which refuses to compile without exactly one
  endianness define) builds clean.

- autotools adoption: -DHAVE_CONFIG_H rides the compile line whenever
  AC_CONFIG_HEADERS exists — automake's DEFS contract that units gate their
  config.h inclusion on; the package substitution family (VERSION,
  PACKAGE_STRING, PACKAGE_NAME) lands in synthesized config headers.

- automake _SOURCES variable indirection resolves one-assignment-deep —
  jq's libjq_la_SOURCES = ${LIBJQ_SRC} collapses without it, and the vote
  falling under the stem minimum means pruning never engages.

### Fixed

- adoption: example/test program mains no longer link-collide with the real
  entry point — when the makefile vote carries an entry of its own, a main
  the vote omits is upstream's own evidence the unit is not the default
  build (jq's decNumber/example1.c against src/main.c).

- adoption: configure outputs at the project root put the root on the
  include line when units live in subdirectories — nano's src/ units
  include <config.h> through a chain _derive_include_dirs cannot see before
  substitution exists.

- check validation: mixed-case define names (jq's IEEE_MC68k) are legal —
  autoconf documents the spelling.

- validation: sqlite3 amalgamation adopts zero-edit and the clap-compiled
  object itself answers real database operations — in-memory database,
  table creation, insert, SELECT returning the correct row through the full
  parser/planner/vdbe stack.

### Added

- `clap init --adopt` extracts value-carrying `AC_DEFINE` literals whose values are quoted strings (htop's `COPYRIGHT` shape) into the configure substitution family, with the autoheader template emitting the matching `#undef` vocabulary
- `clap init --adopt` resolves the autoconf directory family (`sysconfdir`, `datadir`, `localstatedir` and the rest) in makefile `-D` define tokens to their fixed defaults, with correct shell-quote processing — `-DSYSCONFDIR="\"$(sysconfdir)\""` yields the string literal the compiler sees
- `clap init --adopt` reads `AC_CHECK_HEADER` actions carrying `AC_DEFINE` as probe renames — htop's `sys/sysmacros.h` probe answers `MAJOR_IN_SYSMACROS` exactly as the source reads it
- `clap init --adopt` pairs `AC_RUN_IFELSE` runtime probes with their success-branch defines as compile-and-link function probes — htop's `sched_setaffinity` probe answers `HAVE_AFFINITY` truthfully per host
- `clap init --adopt` understands negated automake conditionals (`if !HTOP_PCP`) with correct polarity through `else` branches — default-build units stay ungated while the inverted branch carries the feature gate
- `clap init --adopt` prefers probe gates over feature gates for `default=check` autoconf features — affinity compiles exactly when its probe passes, matching upstream's default behavior
- `clap init --adopt` resolves conditional gates by exact path before stem, so same-stem platform variants (`linux/Platform.c` next to `pcp/Platform.c`) no longer inherit each other's gates
- community showcase: Signal Bloom demoscene production (blessblissmari, [issue #1393](https://github.com/BRATAN-CORP/clap/issues/1393)) — preview video and poster on the demos page, rendered with the project's own capture build
- cmake extraction reads `set_target_properties(... COMPILE_DEFINITIONS ...)` — pcre2's per-width contract (`PCRE2_CODE_UNIT_WIDTH=8`) lands on the width-variant targets exactly as upstream spells it
- cmake extraction resolves the bare-name forwarder through both suffix spellings — libevent's `event_openssl_static` underscore shape and pcre2's `pcre2-8-static` hyphen shape are the same cmake pattern, and consumers linking the bare name now resolve to the static variant in both
- cmake adoption seeds the configure.ac `m4_define` version vocabulary — trees that read their versions out of configure.ac at configure time (pcre2's file(STRINGS) regex loop) get the static truth directly: `PCRE2_MAJOR`/`PCRE2_MINOR` substitute into pcre2.h and the pkg-config templates
- cmake adoption probes `find_file`/`find_library` against the host search space and seeds the answer into region evaluation — libucl's `HAVE_FETCH_H` correctly stays false on linux (no fetch.h exists there), so the fetch-dependent code never compiles, matching cmake's own conclusion exactly
- host-probe seeds participate in dead-region evaluation inside parse_cmake_targets — a seeded false answer kills the region's list mutations instead of surviving as unknown
- validated: **libucl builds end-to-end with zero errors** — libucl.a parses real UCL configuration with correct value extraction
- the find_package stem table learns BZip2 (`bz2`/`bzlib.h`), readline, and ncurses — the stems are fixed cmake module vocabulary, and without them the variable seeding answered the wrong host truth
- validated: **pcre2 10.44 builds end-to-end with zero errors** — both width libraries, the posix wrapper, and the pcre2grep/pcre2test frontends link against host readline/bzip2; pcre2grep matches with capture groups and pcre2test answers interactive match queries, version strings exact
- validated: **htop 3.3.0 builds end-to-end through `clap init --adopt` with zero compile errors** — the binary reports the correct version and copyright string

## 0.173.0

### Added

- cmake adoption: embedded ${VAR} references inside target_compile_definitions
  values expand through the capture — xz's PACKAGE="${TRANSLATION_DOMAIN}"
  spelling materializes; unresolvable references stay absent rather than
  poisoning compile lines with literal $ text.

- cmake adoption: CMAKE_USE_WIN32_THREADS_INIT/CMAKE_USE_PTHREADS_INIT are
  host truths — FindThreads module outputs are never assigned in the tree,
  so static evaluation collapsed xz's threading selection both ways and
  MYTHREAD_VISTA leaked onto linux builds (GetTickCount64 in compile lines).
  the outputs are platform constants exactly like WIN32/UNIX.

- autotools adoption: project-local m4_define/AC_DEFUN macro expansion —
  probe ladders live inside project macros (htop's HTOP_CHECK_LIB nested
  ncurses fallback chains), and every probe inside a macro body is invisible
  until the invocation expands. positional parameters substitute with m4's
  eager argument semantics, expansion recurses to a fixed point with a hard
  cap, and self-referential macros terminate.


## 0.172.0

### Added

- examples: Horizon, a one-file terminal sunrise demo.
- docs: bilingual homepage quick-start with copyable installation steps,
  a runnable first-ten-minutes tutorial, and a roadmap organized around
  first-project acceptance checks.

### Fixed

- configure probes require a real link-time function reference and resolve
  search libraries as alternatives, so `-O2` optimization no longer folds
  a probe call away and false-negatives the symbol — the working library
  is selected and propagated.
- watch mode preserves program arguments after `--` across rebuilds and
  rediscovers inputs: newly added sources, new test directories, and
  inputs that temporarily disappear mid-edit all restart correctly.
- multi-profile builds keep each member's output distinct, thread the
  effective mode into local libraries, and invalidate cached transitive
  archive paths after configuration switches.
- adoption discovers sources and includes relative to the project root
  uniformly, names the adopted directory in its next commands, and keeps
  explicit CMake projects available.
- the Zig bootstrap reports verified transfer progress during the first
  download instead of sitting silent.
- `clap cmake run` and CTest honor CLAP's execution time limits.
- dependency `add` reuses verified downloads instead of fetching twice,
  and `update` returns one machine-readable result.
- generated starters no longer use reserved CMake target names, build out
  of the box, and keep their sources visible to git.
- scaffold and template instructions print runnable, pasteable commands.
- recursive matrix and multi-target builds emit one grouped JSON document.
- CLI argument errors stay machine-readable under `--json`.
- bracketed project paths stay literal when resolving source globs.
- pkg-config flag parsing preserves escaped UTF-8 bytes.
- inspect reports the actual default artifact paths and platform sources.
- install/dist package fresh build outputs and emit one JSON result.
- the object cache restores the exact matching Ninja variant without
  touching no-op rebuilds, and dependency verification is reused within
  one build with Ninja timing deltas reported.
- direct JUnit XML reports stay valid when test output contains control
  characters.
- VS Code launch configurations point at real native artifacts and retain
  user-edited options.
- the demos gallery loads videos on demand instead of autoplaying all of
  them, and the first steps sit above the gallery.
- platform validation verifies real portable output without Windows-only
  fixture assumptions, and the winget draft stays aligned to the published
  release.

## 0.171.0

### Added

- autotools adoption: autoheader synthesis — most autotools projects
  generate config.h.in at autoreconf time so a git checkout carries no
  template, yet every unit includes config.h. when configure.ac declares
  AC_CONFIG_HEADERS and no template ships, adoption writes the probe
  vocabulary as #undef lines (exactly what autoheader emits) into
  .clap-templates/ and configures against it — htop's tree is the canonical
  shape.

- autotools adoption: the manual AC_LINK_IFELSE ladder extraction — LIBS
  flipped to -l<lib> before a link test whose body calls exactly one
  function probes function-in-library exactly like AC_SEARCH_LIBS, and the
  AC_DEFINE in the enclosing region names the outcome variable (tmux's
  b64_ntop → HAVE_B64_NTOP with resolv).

- autotools adoption: AC_LIBOBJ extraction with exact conditional semantics —
  occurrences inside shell conditionals or m4 action arms are probe-gated
  compile-the-fallback contracts (tmux's strtonum/recallocarray/vis family),
  while top-level unconditional invocations (tmux's getopt — upstream
  distrusts every host implementation) mean always-compile and are never
  probe-gated or pruned. hyphenated unit names (imsg-buffer) extract.
- autotools adoption: singular nested AC_CHECK_HEADER/AC_CHECK_FUNC probes
  extract — tmux's ncurses.h probe inside the found_ncurses shell ladder
  answers truthfully per host whatever the shell logic around it decides.
- autotools adoption: automake conditional regions (`if ENABLE_SIXEL` …
  `endif`) are the truth of feature-gated sources — tmux gates image.c AND
  image-sixel.c behind sixel while stem heuristics only ever caught the one
  named after the feature. condition names normalize onto declared probe
  spellings (HAVE_SYSTEMD resolves to the HAVE_LIBSYSTEMD the package probe
  actually declares).
- autotools adoption: AM_CPPFLAGS -D flags extract with shell-quote
  adjacency semantics (`-DTMUX_VERSION='"@VERSION@"'` renders the C string
  correctly), AC_INIT seeds the VERSION/PACKAGE substitution family, and
  conditional-region flags (-DDEBUG, solaris-only -D_XPG6) correctly stay
  out. make-variable expansions drop as configure-time knowledge.
- autotools adoption: automake grammar stems vote — foo.y compiles to a
  generated foo.c the link consumes, and release tarballs ship it
  pregenerated exactly so the build needs no yacc.
- autotools adoption: platform-stem reclassification never overrides the
  makefile's unconditional core vote — tmux's cmd-list-windows.c is about
  tmux panes, not the operating system.
- autotools adoption: #undef template scan + probe cap alignment — per-file
  gates convict honestly whatever the probe count (tmux's config family
  alone is twenty-plus deep).

### Validation

- tmux 3.5a release tarball: the full 150-unit tree compiles end-to-end
  through the declarative adoption — zero compile errors, probe-conditional
  compat selection working (13 units the platform provides dropped at build
  time). remainder: the AC_LINK_IFELSE -lresolv ladder for b64_ntop —
  procedural configure-time probe chains, the named frontier.

## 0.170.0

### Added

- adoption staleness signal: extracted manifests now carry
  `adopted_with = "<version>"` in the project table, and `clap doctor`
  surfaces when the manifest was written by an older clap — extraction
  improves release over release, and stale manifests silently debugging
  old output was a real trap found while regression-testing the validated
  tree inventory.

- cmake adoption: the coverage gate reads unity includes spelled with angle
  brackets — simdjson's amalgamated shape (`#include <to_chars.cpp>`) is the
  same one-translation-unit idiom as the quoted form — and no longer counts
  units living in conventionally non-product directories (tests/, examples/,
  benchmark/, fuzz/...) against extraction coverage: those build behind
  option gates a correct extraction drops. simdjson 3.10.1's tree is the
  canonical shape — a handful of product units against hundreds of harness
  files — and now extracts its full target set instead of falling back to
  the passthrough.

- yyjson validation wave: the upstream cmake tree adopts with zero
  compile errors and the parse/serialize roundtrip passes, and the
  existing curated pin's declarative flow (init → `clap add yyjson` →
  build → run) was verified end-to-end printing the same roundtrip.

## 0.169.0

### Fixed

- cmake extraction: the bare-name forwarder class — consumers linking a plain library name that aliases a static/shared pair through a zero-artifact interface target (libevent's `event_openssl`) — rewrite to the static variant at scan level and in the adoption pipeline instead of dangling. (libevent's openssl samples additionally need the macro-parameter-conditional edge extraction, which remains the documented per-callsite depth.)

- cmake adoption: SOLARIS joins the host-false platform constants — libevent's `if(SOLARIS)` socket/nsl link libraries no longer reach linux link lines, so all five shared libraries (`libevent*_shared.so`) build and the sample/benchmark binaries link end-to-end (hello-world, dns-example, bench_http, ...). link edges dedupe first-occurrence-order — libevent's per-variable target_link_libraries expansions triplicated every edge.

## 0.168.0

### Fixed

- cmake adoption: `check_type_size` probes now carry positional `CMAKE_EXTRA_INCLUDE_FILES` (set replaces, list(APPEND) accumulates — curl's curl/system.h → curl/curl.h sequencing) and positional `CMAKE_REQUIRED_INCLUDES` as probe compile `-I` flags, and the `<VAR>_CODE` fragment materializes at configure emission — `#define SIZEOF_CURL_OFF_T 8` renders into curl_config.h. `project(<NAME>)` seeds `<NAME>_SOURCE_DIR` even without a VERSION argument (curl spells `project(CURL C)`). curl 8.x compile errors 272 → 30; the remainder is honest external boundaries (libpsl absent on host, nghttp2 as an external dependency) plus the documented unguarded-find_package class.
- cmake extraction + builder: compile definitions with quoted values containing spaces survive whole — `PACKAGE_NAME="XZ Utils"` is one define whose value is a string literal; whitespace-splitting or quote-stripping concatenated fragments into every compile line. xz 5.6.3 validated end-to-end: liblzma.a roundtrips compression byte-exact, the xzdec CLI builds and decodes a real xz stream produced by python-lzma. (The NLS probe-dependent chain — GETTEXT_FOUND gating PACKAGE/LOCALEDIR — remains the documented procedural feature-selection remainder.)
- cmake extraction: foreach loop variables in rolled loops are bindings, not variables — membership tests (`FILTER IN_LIST FILTERS`) stay unknown so iteration bodies survive evaluation; unrolled iterations substitute values textually. xz's encoder selection loop was being stripped wholesale.
- cmake extraction: `add_compile_definitions` scans unrolled + sequentialized text — computed define names (`HAVE_ENCODER_${ENCODER_UPPER}` via per-iteration `string(TOUPPER)`) materialize as literals. xz's liblzma now compiles with the real encoder vocabulary and a consumer compresses/decompresses roundtrip-exact. `add_compile_definitions`/`add_definitions` join the foreach-unroll target vocabulary so define-spelling loops are not dropped as noise.
- cmake adoption: point-in-time foreach unrolling — cmake is imperative and a variable unset AFTER the loop still holds its accumulated value AT the loop position. libevent builds FILES_TO_CHECK through list(APPEND), iterates it, then unsets it; every flat capture reads the post-unset emptiness and the derive-a-name probe loop never materialized. the positional fallback replays the mutations up to the loop's own position. libevent 2.1.12: 20 → 116 probe variables extracted, 1178 compile errors → 29, and the core/extra/openssl archives build end-to-end.
- cmake adoption: `if(X IN_LIST Y)` evaluation — cmake's list membership test resolves against semicolon-joined list facts after foreach unrolling, and the bare loop-variable token inside conditions substitutes the iteration's value (cmake dereferences bare condition tokens exactly). xz's encoder/filter selection is the canonical shape. the facts scan captures multi-token list values and cuts cache declarations at the CACHE keyword — joining keyword tokens would convict valueless declarations true.
- cmake adoption: `add_compile_definitions` extraction — the modern spelling (bare names, no -D prefix) carried xz's entire baseline vocabulary (HAVE_STDINT_H and friends), and a scan knowing only legacy add_definitions compiled every unit against the missing-feature fallback path.
- cmake adoption: `option(X "doc")` without a default value reads OFF exactly as cmake defines it — the form spells with line-continuation docstrings and nothing after (xz's ENABLE_SMALL), and reading it as unknown baked dead feature defines into compile lines.
- cmake adoption: conviction in extraction — a variable neither probed nor assigned anywhere in the tree is cmake-false exactly. probe outcomes carry answers through probe_facts, and genuinely-declared knobs (option, cmake_dependent_option, any set anywhere) stay protected by the assigned-names scan; what convicts is only the truly undefined. xz's threading selection baked MYTHREAD_WIN95 and MYTHREAD_POSIX together because CMAKE_USE_WIN32_THREADS_INIT (a FindThreads output never assigned on linux) survived unknown. xz 5.6.3: 247 compile errors → 12, liblzma.a builds; libuv's uv_run_tests still enumerates the full TAP plan of 440 under conviction.

### Added

- validated: nghttp2 1.64.0 — the core library builds zero-error and a consumer creates a real HTTP/2 session through the clap-built archive (settings frame serializes, version tuple correct). the nghttpx server sources stay an honest external boundary (libev/libevent are system dependencies). PACKAGE_VERSION_NUM computes exactly: the sequential evaluator seeds the project() version family, the HexVersion nibble walk evaluates end-to-end through function inlining, RANGE unroll, math(EXPR) and string(SUBSTRING), and the configure-capture inheritance harvests the computed literal across the parent-child file boundary — overwriting the "0x" fossil the flat capture seeds, which is not a captured value at all.

## 0.167.0

### Fixed

- cmake adoption: configure_file scalar capture admits variable references that compose anchors and literals — libyaml's `set(config_h ${CMAKE_CURRENT_BINARY_DIR}/include/config.h)` idiom resolves, the build-dir prefix strip re-runs after substitution, and the config header materializes: libyaml builds zero-edit and its parser roundtrips a document correctly.

- cmake adoption: `foreach(i RANGE ...)` with literal numeric bounds unrolls with exact cmake semantics (one argument 0..n, two start..stop inclusive, three with step) — non-literal bounds stay rolled honestly.

- the sequential evaluator computes math(EXPR) integer arithmetic and string(SUBSTRING) extraction over the running state — the unrolled-loop accumulation chains (nghttp2's HexVersion nibble walk) evaluate end-to-end: version 1.4.0 produces 0x010400 exactly.

- cmake adoption: `generate_export_header(${PROJECT_NAME})` — variable-held target names resolve through the capture instead of skipping the emission. miniz validates zero-edit: the library builds and roundtrips compress/uncompress byte-exact.

### Added

- validated zero-edit: libyaml 0.2.5 — the parser roundtrips a document through the clap-built archive with correct scalar events.

## 0.166.0

### Fixed

- cmake adoption: point-in-time variable resolution — cmake is imperative and the value of a variable at the place a target consumes it is whatever the assignments above produced. libuv spells the contract in a comment of its own ("use ${uv_test_sources} now to get the runner skeleton, before the actual tests are added"): the benchmark target composes the pre-append value exactly, and flat last-wins capture corrupted the composition both ways. set/list(APPEND)/unset mutations now replay up to the consumption point, engaged only for variables mutated at least twice in the file. libuv's uv_run_tests and uv_run_benchmarks_a both build end-to-end — all four test binaries link and launch, the runner enumerating its full TAP plan of 440 tests.
- cmake adoption: the elseif-chain evaluator resurrection — once any arm of an if/elseif/else chain matched, the else arm still emitted content (the per-arm decision inversion ignored chain state), corrupting every probe-selection chain both ways. jansson's strtoll/strtol selection is the canonical shape.
- cmake adoption: probe answers now feed the configure-capture evaluation — probe-conditional value selection (`if(HAVE_STRTOLL) set(X strtoll)`) resolves exactly once instead of over-including both arms into last-wins corruption. probe-gated deferred substitution forms (`Y = "@PROBE@"`) keep precedence over static capture where the idiom expresses them — they are the cross-compile truth per-target.
- cmake adoption: escaped-quote scalars capture correctly — cmake unescapes `set(X "\"lld\"")` to the five characters `"lld"`, and the capture tokenizer was blind to the escape layer.
- cmake adoption: check_type_size probes derive `HAVE_<var>` alongside the width — cmake sets it exactly when the type exists, and nothing else in the vocabulary produces it.
- cmake adoption: `file(COPY header DESTINATION dir)` extraction — the header-staging idiom (jansson's jansson.h) emits as a configure pair, byte-identical for substitution-free content.
- configure emission: variables whose every assignment died inside probe-killed regions read as certainly empty — cmake never executes the dead assignment, so the substitution is empty exactly. jansson validates end-to-end: 20 targets, zero compile errors, the library roundtrips pack/serialize/parse correctly.
- docs: the parity checker no longer reads prose sentences inside console blocks ("clap evaluates …", "curl 8.x is the deepest …") as invocations — a clap line only counts when its second token is a real subcommand or a flag. the check is wired into ci-local now.

### Added

- validated zero-edit: brotli 1.1 — four cmake targets translate natively and build clean, the clap-built cli compresses and decompresses byte-identical, and a consumer linking the three archives roundtrips byte-exact through BrotliEncoderCompress/BrotliDecoderDecompress.

## 0.165.0

### Fixed

- cmake capture: quoted scalars containing parentheses — libzip's `set(X "#if !defined(Y)\n#include <inttypes.h>")` shape — no longer truncate at the preprocessor paren; a quote-aware scanner reads the whole value, and a substitution-free single quoted scalar captures verbatim instead of being retyped as empty.
- check_symbol_exists with a bare (unquoted) single header is the same probe as the quoted spelling — every unquoted probe was silently invisible before.
- bundled compat copies of cmake's probe modules (libzip's cmake-compat/CheckSymbolExists.cmake) no longer inline over the probe call sites: the check_* family is fixed vocabulary, and expanding it destroyed the very lines the probe scanner reads.
- configure emission escapes newlines in substitution values — multiline preprocessor fragments are valid TOML now.
- windows-only system libraries (bcrypt, ws2_32, gdi32, ...) extract with the schema's `windows:` prefix instead of landing on every platform's link line — the over-inclusive if(WIN32) region no longer poisons linux links.

### Added

- curated pins: `double-conversion` (Google's exact binary-decimal floating-point conversion, v3.3.0) and `lz4` (v1.10.0 — the frame API including the streaming layer). both verified end-to-end through the declarative pin flow: fetch-pin-build-run with byte-exact roundtrips.

### Fixed

- configure emission reads quoted multiline scalars directly from the tree: cmake reads `set(X "line1\nline2")` as one string value and substitution consumes exactly it, while the capture layer keeps its single-token noise discipline. the fossil exclusion applies identically — punctuation remnants of invisible computations still drop to the honest review gate.

## 0.164.0

### Fixed

- probe answers flow into the directory-inheritance capture evaluation, and CheckTypeSize probes now seed the `HAVE_<VAR>` boolean the cmake module contract defines beside the width — libzip's typedef chain (`if(HAVE_INT8_T_LIBZIP)` selecting the substitution type family) is exactly this shape, and unevaluated it last-wins corrupted every typedef. the configure emission gate also recognizes the valueless `set(X)` idiom as certainly-empty (cmake reads it as the empty value), which unblocked zipconf.h emission: typedefs substitute correctly; the documented remainder is the multi-line include-chain capture.

### Fixed

- capture seeds `CMAKE_CURRENT_LIST_DIR` beside `CMAKE_CURRENT_SOURCE_DIR` — the modern target_include_directories spelling `$<BUILD_INTERFACE:${CMAKE_CURRENT_LIST_DIR}/include>` (spdlog, fmt) anchors on it, and unseeded the include surface of the whole compiled-library family stayed invisible.

## 0.163.0

### Fixed

- `cmake_dependent_option` resolves against host platform constants in the extraction-time option scan — glfw's entire backend selection (`GLFW_BUILD_WIN32`/`COCOA`/`X11`/`WAYLAND` gating on `WIN32`/`APPLE`/`UNIX`) is this idiom, and unresolved it over-included every platform's sources into every host's build. win32/cocoa units now drop on linux exactly as cmake configures them; x11/wayland stay, matching the host truth.

### Fixed

- adoption performance: target extraction no longer expands target-free foreach noise — libpng's pngsuite multiplication is 104 test-generation instances with thirteen nested loops each and zero target vocabulary, and the combinatorial text explosion cost 25 seconds of regex scanning per file. loops whose bodies carry no target-relevant commands stay rolled for extraction (the capture already read their variable truth from the rolled form). parse_cmake_targets on libpng: 25.5s → 0.2s, same ten targets; extraction verified byte-identical in shape across curl/libxml2/libevent/libuv/expat/snappy.

### Fixed

- inter-target link closure now propagates system libraries: lld validates transitive shared-library symbols at executable link time, so every consumer of png_shared needs its z on the link line — DT_NEEDED alone does not satisfy the linker. libpng validates end-to-end: `pngtest` reads real PNG files exit 0 and the upstream `pngvalid --standard` suite passes against the clap build.

### Added

- find_package host resolution seeds the conventional library variables (`ZLIB_LIBRARY`, `ZLIB_LIBRARIES`) with the system stem — the pre-namespaced-cmake idiom `target_link_libraries(x ${ZLIB_LIBRARY})` resolves exactly the way the real Find module assigns it.

## 0.162.0

### Added

- capture seeds `CMAKE_SYSTEM_NAME` host truth and executes `string(REGEX MATCH pattern out input)` derivations — libevent's solaris platform-link vocabulary derives exactly this way, and the no-match empty result is the cmake-false conviction the evaluation layer consumes.

### Fixed

- regression: libevent adoption restored. The multi-line if-condition join introduced in the find_package wave is configure-capture machinery — convicting dead chains is what capture is for — but it leaked into the over-include target-extraction path, where an evaluated joined condition drops exactly the source accumulation the honest static read must keep. The extraction path now evaluates without joining while the capture path keeps it; curl's ldap chain (234/237 units, CURL_DISABLE_LDAP emitted) and libevent (33 targets, 28/38) both verified intact.

## 0.161.0

### Fixed

- configure_file extraction cap raised 6 → 32: foreach-driven configure families (nghttp2's sixteen-entry loop) are all static writes; six was simply too few for real trees.
- capture now seeds the `CMAKE_PROJECT_*` family (`CMAKE_PROJECT_NAME`, `CMAKE_PROJECT_VERSION` and components) mirroring the top-level `project()` decomposition — libzip's config.h.in substitution chain reads exactly these, and the configure output previously dropped for invisible variables.

### Added

- cmake `generate_export_header()` emission: the GenerateExportHeader module's output is deterministic fixed vocabulary (visibility macros gated on the target's STATIC_DEFINE), and the header simply does not exist without it — libcbor's `cbor_export.h` is the canonical consumer. The standard template now emits at adoption per declared target, honoring EXPORT_FILE_NAME with binary-dir prefix resolution.

### Added

- lz4 validated end-to-end in REAL_WORLD_BUILDS — zero-edit adoption, cli roundtrip, and python-lz4 interop evidence.

## 0.160.0

### Fixed

- cmake include-directory extraction: `$<BUILD_INTERFACE:...>` wrappers now unwrap before variable expansion — the canonical modern spelling `$<BUILD_INTERFACE:${SOURCES_DIR}/..>` (catch2's public include surface) previously dropped the entry silently because expansion skipped genex-wrapped tokens. Dot segments (`/..`) in resolved include paths now normalize exactly like the filesystem reads them.
- configure_file pair extraction: `${SOURCES_DIR}/x.h.in`-style variable-held INPUT paths now resolve through the substitution vocabulary before invisibility is decided — previously the dollar-rejection fired first and the pair dropped silently. Parent-scope scalars participate in configure-file path substitution (add_subdirectory trees declare path vocabulary at the root and consume it in children — catch2's exact shape), and `configure_file` outputs anchored at `${PROJECT_BINARY_DIR}`/`${CMAKE_BINARY_DIR}` now root at the project root rather than the declaring file's directory, matching cmake's binary-tree truth.
- `$<BOOL:...>` generator expressions inside `add_definitions` now resolve statically through the variable capture — flatbuffers' `FLATBUFFERS_LOCALE_INDEPENDENT` idiom previously passed literal genex text to the preprocessor and every consumer unit failed with invalid-token errors. Unresolvable operands drop the define honestly rather than emitting poison.

### Added

- Catch2 v3.7.1 validated end-to-end in REAL_WORLD_BUILDS — consumer test cases report all-passed against clap-built libraries.
- flatbuffers v24.3.25 validated — flatc links, consumer serialization roundtrips correctly.


## 0.159.1

### Fixed

- zig debug builds no longer trap misaligned word loads: compression and hashing fast paths load machine words at arbitrary byte offsets because x86 has always permitted it — zopfli's lz77 match loop is the canonical example — and no other toolchain traps it. `-fno-sanitize=alignment` joins the documented de-facto-ABI flag family (`-fwrapv`, pointer-overflow, null) that keeps zero-setup builds compatible with correct-in-practice systems C. zopfli builds zero-edit (4 targets, both binaries) and its gzip output reads back through independent implementations.


## 0.159.0

### Fixed

- compound condition evaluation is paren-aware: cmake's grouping parentheses are structure, and the naive keyword split mangled parenthesized terms into unbalanced fragments — `if((A MATCHES x) OR (B STREQUAL y AND ...))` read unknown, so every arm of an elseif chain survived and the flat capture corrupted overwritten variables last-wins. libssh2's visibility chain is the canonical shape: clang's visibility attribute lost to SunPro's `__global` in every compile. splitting is now paren-depth-aware with proper three-valued short-circuiting, `NOT (A OR B)` evaluates the group before negating, and `CMAKE_C_COMPILER_ID`/`CMAKE_CXX_COMPILER_ID` join the host-truth comparison vocabulary — the pinned toolchain is zig cc, clang in driver truth, exactly what the manifest's compile lines invoke.



### Added

- variable-held option defaults resolve through the boolean scalar stream: `option(X "doc" ${VAR})` is canonical cmake — libuv derives its freertos option from `${uv__freertos_default}`, itself the product of the if/else override idiom — and the scan read only literal ON/OFF before, leaving the option unevaluated and the false-gated region alive to corrupt downstream assignments. the resolution reads plain boolean `set()` assignments in order with last-wins semantics, which is exactly the override idiom's truth: the else-arm assigns the default. **libuv translates natively and builds**: both libraries (shared+static) plus the test runners — 2 errors in 211 units, the remainder being the benchmark target's test-file composition — and a linked consumer runs the event loop correctly (timer fires, correct version string).


## 0.158.0

### Added

- probe-gated emission reads the full rename idiom family: the bare no-else form (`if(HAVE_X) set(Y 1)` — the canonical cmakedefine pattern where probe-false means the variable never exists) and the value-carrying form (`if(HAVE_TLS) set(SPEC___THREAD __thread)` — json-c maps probes onto non-boolean substitution values, spelled in the manifest as a conditional reference that resolves per-target at build time). platform-dead alternative arms (`elseif(MSVC)`) read as cmake reads them on the host — absent. the cmakedefine decision itself now resolves nested probe references, so a renamed `#cmakedefine RENAMED` defines or undefs by the probe's actual answer in both directions instead of guessing truthy on the literal reference spelling. json-c builds end to end (zero errors, both archives plus the json_parse binary) and a linked consumer roundtrips parse/serialize correctly.


## 0.157.1

### Fixed

- `--version` reports the released version again: `__init__.__version__` drifted from pyproject at 0.157.0 and the wheel shipped reporting itself as 0.156.0 — a packaging test now pins the sync.
- the cmake inheritance capture reads probe-gated assignments honestly: it ran in drop_dead semantics where unknown probe branches convicted instead of surviving for the unconditional filter, and windows-only `CARES_HAVE_*` constants baked into c-ares's configure entries on a linux host.


## 0.157.0

### Added

- `find_package(X)` answers join the evaluation facts as configure-time host truth: the find module searches the system filesystem procedurally, and the static host probe is the same filesystem truth — library AND header both present in the system search space, with a pkg-config witness as a second independent vote and a curated stem table for the mismatches (OpenSSL→ssl, ZLIB→z). the answers feed source selection and configure capture alike — unlike probe answers they are not build-time-per-target. curl's ldap chain closes end to end: LDAP absent on the host → CURL_DISABLE_LDAP emits as `#define CURL_DISABLE_LDAP 1` and the ldap translation units compile to their correct empty bodies. the remainder is the documented next class: unguarded `find_package(X REQUIRED)` where the tree never checks X_FOUND at all (curl's libpsl) — real cmake fails configure there, and the honest emulation shape is open.
- the evaluator reads multi-line if-conditions: cmake ends a condition at the balancing parenthesis, not the newline — curl spells its TLS backend selection across five lines and a line-oriented reader saw a malformed region that never died. option()/set() scans read conditionally-executed text now: declarations inside host-dead regions do not exist on this host (curl's `option(USE_WIN32_LDAP ON)` inside `if(WIN32 AND NOT WINDOWS_STORE)` is undefined on linux, and scanning it raw poisoned the whole ldap chain), and cache-bool assignments scan at region depth zero only — a conditional `set(X ON CACHE BOOL "" FORCE)` executing inside the very gate it would decide dead-drops its own chain when read as a fact. configure entry emission counts `#cmakedefine VAR` lines as variable references — curl's curl_config template spells half its surface in that form and captured static values never reached the entry before.

- the undefined-variable conviction scopes to configure capture only, and gains tree-wide vision: `include()` is textual inclusion in cmake — a tree module's assignments execute in the same stream as the including file — so the conviction scan now unions assigned names across every CMakeLists in the tree, `*_FOUND` names join the probe-backed carve-out (they answer at configure time through find_package, the exact same class as HAVE_ answering at build time), and target extraction never convicts at all. extraction is over-inclusive by design — a feature branch surviving as unknown keeps its units visible to the coverage gate, and names like curl's BUILD_SHARED_LIBS a real configure answers at -D time are legitimately unassigned in the tree's own text. curl translates natively again (5 targets, 234/237 units) while libxml2's xmlversion emission is unaffected — capture keeps the conviction because host truth is exactly what a configure entry carries.

- the sequential-evaluator frontier closes: `cmake_dependent_option` joins the option vocabulary with exact module semantics (the condition holds → the normal default, otherwise the forced value, evaluated recursively over the option space), an undefined variable in a bare `if()` convicts false by language definition when no assignment anywhere in the text names it (probe-backed HAVE_ names stay unknown — they answer at build time), and `[[...]]` bracket-argument quoting strips before the regex engine sees a MATCHES pattern. libxml2's xmlversion configure entry now emits — the whole twenty-variable surface resolves with correct cmake truth: WITH_ZLIB=0 (dependent OFF-default), WITH_READER/SCHEMAS=1 (dependent ON-defaults), LIBXML_VERSION_NUMBER=21600, MODULE_EXTENSION=.so. probe answers deliberately stay out of configure-capture evaluation because they are build-time truth per target — collapsing their branches would bake host truth into a manifest whose point is target-independent deferral; the probe-gated extraction owns that surface instead.
- the library-affix family seeds as platform-fixed vocabulary: `CMAKE_SHARED_LIBRARY_SUFFIX` is `.so`/`.dylib`/`.dll` by platform definition and no probe computes it — libxml2's MODULE_EXTENSION chain ends here, closing the last unknown variable of the xmlversion template surface.
- `math(EXPR)` evaluates multi-line expressions and operands feeding on indirections: cmake tokenizes the expression on whitespace (a newline inside the quoted form is a separator exactly like a space — libxml2 spells its version arithmetic across four lines), and expressions consuming MATCHES-chain variables are invisible at scan time because the reference has not resolved yet — a post-resolution pass evaluates exactly when cmake would. libxml2's LIBXML_VERSION_NUMBER resolves to the correct 21600 against the real tree.

## 0.156.0

### Added

- configure capture unrolls foreach loops BEFORE evaluating conditionals: a conditional inside a loop body spells its variable as `${VAR}` until the loop expands, so evaluation-before-unrolling read every per-iteration condition as unknowable and dropped whole families — libxml2's one-zero WITH_* idiom is thirty-one configure variables in a single loop.
- `if(x MATCHES regex)` capture groups bind `CMAKE_MATCH_1..n` exactly as cmake does, closing the version-chain idiom: libxml2 reads its VERSION file, splits major/minor/micro through one MATCHES, and the assignments feeding on the groups resolve through whole-token indirection — which required two evaluator truths: a `${REF}` comparison input no dictionary knows is unknown rather than false (cmake expands the reference; testing the literal spelling was dropping capture-scoped branches as dead), and whole-token references survive capture verbatim for late resolution (expanding an undefined-at-scan-time variable to the empty string is correct at use time but destroys indirection at capture time). unresolved references expand empty exactly as cmake reads them.
- well-known namespaced imported targets translate to the system libraries they are by definition: `ZLIB::ZLIB` is the system zlib find_package located, so the link translation is `z` exactly — libxml2's xmllint and runtest binaries link end to end. unknown namespaces stay invisible as before.

## 0.155.0

### Added

- variable-held foreach lists unroll for LINK extraction exactly like they already did for sources: `foreach(PROGRAM ${PROGRAMS}) target_link_libraries(...)` iterating a list accumulated across the file (libxml2 links every tool to its library inside exactly such a loop) now yields the edges — `xmllint → LibXml2` resolves and libxml2's compile errors are zero across the tree, the remainder being the documented external-dependency boundary (system zlib).
- `#cmakedefine` substitution preserves the template's own text after the variable — cmake's exact semantics: `#cmakedefine X "@X@"` emits the value INSIDE the template's quotes, and raw-value emission was landing path values as bare tokens no C translation unit can read (libxml2's SYSCONFDIR). path values join the configure-capture charset (slashes are what installation paths are made of). libxml2's library archives end to end — libLibXml2.a — with the remainder in the tools' link membership.
- `math(EXPR)` joins the sequential capture: integer arithmetic over statically-known literals (libxml2 derives its version number and soname chain exactly this way) evaluates with anything non-arithmetic staying invisible, and GNUInstallDirs' `CMAKE_INSTALL_FULL_*` constants seed as the fixed cmake vocabulary they are — the default prefix is /usr/local by definition and trees that override it re-assign and win.

## 0.154.0

### Added

- `unset(X [CACHE])` joins the sequential capture as the anti-assignment it is: curl's CA chain unsets the `"auto"` sentinel before its procedural autodetect, and whatever the chain never re-assigns now stays absent — `#undef CURL_CA_PATH`, the correct conservative output — instead of substituting a bare sentinel that breaks compilation. curl's compile errors fall to one root cause: the `find_package(LDAP)` module chain, the documented procedural frontier.
- `try_compile` of a literal source file with `-DTESTNAME` selectors extracts as a source probe with the selector pre-defined — curl's `curl_internal_test` guard-collection shape (CurlTests.c holds every fragment behind its own ifdef, the define picks the program). the whole unix feature-test family — nonblocking-io flavors, strerror_r flavor detection, gethostbyname variants — answers at build time for the first time: curl's compile errors fall 11 → 3, `libcurltool.a` archives and the `curlinfo` tool binary links, with the entire remainder in the documented CA-autodetect fossil. probe sources emit as TOML literal strings — ascii-art backslashes are not escapes. `set_property(DIRECTORY ... INCLUDE_DIRECTORIES)` extraction, the exotic-platform constants (AMIGA/Haiku/BSD family) convicting dead library accumulation, and tree anchors inheriting root-ward correctly (`PROJECT_SOURCE_DIR` is a root constant, not per-directory). `if(EXISTS path)` evaluates against the host filesystem — cmake's own configure-time semantics exactly.
- the sequential evaluator reads `file(STRINGS)` with its REGEX filter and `string(REGEX REPLACE)` with capture-group backreferences — the version-extraction chain nearly every cmake tree uses to pull its version out of a header or configure.ac (`file(STRINGS xxhash.h V REGEX ...)` feeding `string(REGEX REPLACE ... "\\1" ...)`) resolves statically for the first time.
- compound conditional evaluation short-circuits correctly: `FALSE AND x` is false regardless of x (`if(WIN32 AND NOT WINDOWS_STORE)` on linux — WINDOWS_STORE statically unknowable no longer rescues the branch), and OR mirrors. platform-dead library accumulations nested inside unknown outer branches strip for the first time.
- the inheritance capture reads conditionally-evaluated text exactly like the target scan does: cross-file list variables (curl's `CURL_LIBS` accumulating in the root, consumed in `lib/`) no longer sweep dead-platform libraries into child link lines — CoreFoundation/wldap32 off the linux link entirely.
## 0.153.0

### Added

- probe extraction evaluates conditionals a second time after macro inlining: branches that lived inside macro bodies (c-ares's `CARES_EXTRAINCLUDE_IFSET` expanding to `if(HAVE_X) list(APPEND ...)` at every call site) never saw the first pass, so the include accumulation they build only convicts once probe facts feed the post-inline evaluation.
- platform-dead detection is nesting-aware: a `set()`/`list(APPEND)` inside any provably-false branch convicts however deep it nests, because the false ancestor strips the whole subtree — curl's CoreFoundation/CoreServices link flags live three levels inside `if(APPLE)`. else/elseif flip semantics track per-level truth; unknowns never convict.
- multi-target builds configure ONCE per tree, cmake semantics exactly: probe answers and configure outputs compute on the first target and every sibling reuses them. per-target rewrites raced the units — curl's `curl_config.h` regenerated three times a build and compiles drew whichever generation their scheduling met (a `${SIZEOF_CURL_SOCKET_T_CODE}` literal mid-write). curl's compile errors fall 48 → 12, the remainder being the documented configure-value-chain fossils and feature-selection boundary.
- the sequential cmake evaluator matches commands case-insensitively (`SET`/`LIST(APPEND`/`string(TOUPPER` — cmake commands are case-insensitive and c-ares spells everything uppercase), and foreach unrolling accepts the `endforeach(var)` spelling that repeats the loop variable. both were silent dead spots for uppercase house styles.
## 0.152.0

### Added

- configure emission follows cmake's documented empty-substitution semantics: a variable no command anywhere in the tree's raw text ever names is certainly undefined and materializes as an explicit empty substitution (c-ares's `GETNAMEINFO_QUAL_ARG1`), while variables the tree assigns through computation the capture cannot follow still gate honestly for review. type-valued constants carrying `*` (`struct sockaddr *` — the socket API type chains) pass the capture filter, and explicit empty assignments (`set(X)`) substitute empty. c-ares's `ares_config.h` entry now emits with correct derivation-chain values (`GETHOSTNAME_TYPE_ARG2 = size_t`).
- foreach unrolling no longer rewrites loops inside macro/function DEFINITIONS — those are templates cmake executes at call time with call-time bindings, and unrolling them at definition time mangled bodies before inlining ever ran. c-ares's `CARES_TYPE_EXISTS` family inlines for the first time: probe coverage grows 48 → 121 with the source-compile and symbol kinds present (`HAVE_SOCKLEN_T` et al answer through real compilation).
- `check_include_files` extracts unquoted single-header spellings (`CHECK_INCLUDE_FILES (sys/types.h HAVE_SYS_TYPES_H)` — the c-ares house style) alongside the quoted list form: probe coverage grows 8 → 48 on c-ares.
- `project()` seeds `PROJECT_NAME`/`PROJECT_BINARY_DIR`/`CMAKE_BINARY_DIR` into the adoption inheritance: variable-named targets (`add_library(${PROJECT_NAME} ...)` — the c-ares spelling) resolve instead of dropping wholesale. c-ares moves from full passthrough to 94/94 units voting with three translated targets.
- cmake comment stripping is quote-aware everywhere: `#` opens a comment only outside quotes — probe epilogue values carry literal preprocessor lines (curl's `set(_source_epilogue "#undef inline")`) and the naive stripper ate the closing quote with them, unbalancing every line after. curl's epilogue accumulation now resolves into probe sources end-to-end.
- the probe extraction itself iterates inside the fixed-point evaluator: answers re-feed conditional evaluation during extraction, since probes decide other probes' contents upstream (curl's `curl_add_header_include` epilogue macro).
- tail pinning in tolerant probe filtering is include-kind logic exactly: a symbol probe's subject is the symbol and its tail header is just another passenger — curl's `proto/bsdsocket.h` no longer poisons `HAVE_RECV` (compile errors 193 → 48, `sread`/`timeval` error classes gone entirely).

## 0.151.0

### Added

- the fixed-point probe evaluator: cmake adoption now answers extracted probes against the host toolchain before scanning targets — iterating up to three passes so cross-probe definitions (`_GNU_SOURCE` feeding later probes' visibility) stabilize — and feeds the answers into conditional evaluation. platform-dead assignments (a variable whose every `set()` lives inside a non-nested provably-false host branch, like libevent's `if(WIN32 AND NOT CYGWIN) set(EVENT__HAVE_WEPOLL 1)`) read as cmake-false instead of unknown, so the windows epoll shim no longer sweeps into the linux build. libevent's core libraries archive end-to-end (libevent_static.a et al, compile errors 36 → 30 with the remainder in test binaries).
- include-kind probes now tolerant-filter their header accumulation too: upstream accumulation idioms (libevent's `EVENT_INCLUDES`) only ever list headers that individually compile, and the queried header rides the tail of the check — filtering keeps the tail pinned so a genuinely missing header still answers false while solaris/bsd passengers drop out. libevent's `EVENT__HAVE_SYS_RANDOM_H` answers correctly and the compile-error count falls 246 → 36.
- probe vars referenced by configure templates survive emission even when underscore-led (`_GNU_SOURCE` in libevent's evconfig-private template), and the project validator accepts underscore-led check names — feature-test macros are exactly this shape.
- directory-scoped compile definitions (`set_property(DIRECTORY ... COMPILE_DEFINITIONS)`, `add_definitions`) now flow to `add_subdirectory` children in cmake's exact inheritance order — curl's tree-wide `HAVE_CONFIG_H` shape; the scan runs on conditionally-evaluated text and variable-valued definitions drop honestly.
- the sequential cmake evaluator joins multi-line quoted strings into logical lines and tokenizes quote-aware — accumulation chains like curl's probe epilogues resolve their values instead of breaking at the first newline or space.
- probe extraction unrolls foreach loops a second time after macro inlining — loops living inside macro bodies (libevent's `CHECK_SYMBOLS_EXIST` iterating its parameter) become literal only once the call site expands; libevent's extraction grows 75 → 132 probes including the epoll family.
- type-size probe candidates now span struct-plausible widths (20–128): `check_type_size("struct sockaddr_in6" ...)` answers 28 instead of false-negative — narrow-power candidates made every struct presence probe answer no wholesale, which is what libevent's ipv6 fallback definitions fed on.

## 0.150.0

### Added
- the sequential cmake evaluator tracks `list(APPEND)` accumulation with quote-aware expansion (semicolon-joined inside quotes, tokenizing outside) — curl's `check_symbol_exists("recv" "${CURL_INCLUDES}" ...)` probe family resolves its include lists.
- probe extraction cap raised to 256 checks (curl carries 121).
- symbol/function probes tolerant-filter their header accumulation at build time, same contract type-size probes already carried: amigaos/windows headers riding a superset accumulation drop out instead of false-negativing the probe. include-kind probes are excluded — check_include_files is an AND-combination question.

- cmake adoption composes object libraries through variables: `list(APPEND OBJS $<TARGET_OBJECTS:util>)` collections now survive capture, and `add_library(final ${OBJS})` resolves the composition edges the direct-spelling path already handled — the curl/libgit2 library shape.
- Makefile.inc nested variable expansion: `CSOURCES = $(LIB_CFILES) ...` composes against assignments read in order, which is exact make semantics. curl's lib/Makefile.inc yields its full 193-file canonical source list.
- type-size probes now generate cmake's `VAR_CODE` fragments (`#define SIZEOF_CURL_OFF_T 8`) into configure_file templates — the CheckTypeSize output shape curl's curl_config.h consumes.

### Fixed

- probe header filtering no longer uses `-fsyntax-only`: zig cc materializes objects through its cache even in syntax-only mode and errors on the rename, so every accumulated header read as uncompilable and type-size probes with header requirements false-negatived. SIZEOF_CURL_OFF_T now answers 8.

## 0.149.0

### Added

- cmake adoption: the sequential substitution evaluator — cmake is imperative, so a variable's value at a use site is whatever the assignments above produced; the derive-a-name probe idiom (libevent's `foreach(FILE ${FILES_TO_CHECK})` + `string(REGEX REPLACE)`/`TOUPPER` macro chain) now extracts with correct per-file probe names
- cmake adoption: `string(TOUPPER)` and `string(REGEX REPLACE)` join the capture vocabulary
- probes: `type_size` carries CMAKE_EXTRA_INCLUDE_FILES, tolerantly filtered at build time — the faithful reading of upstream's own probe-dependent accumulation
- validation: libevent translates 25 targets with 77 probes (previously a passthrough wall)

### Fixed

- cmake adoption: loop unrolling ordered before function inlining — inline-first nested `${${FILE}}`
- cmake adoption: comments inside cmake_parse_arguments invocations are not tokens
- probes: conditional branches evaluate in the probe pipeline — windows-only headers never reach linux probes
- probes: empty variable-held probe sources never extract

## 0.148.0

### Added

- multi-target: transitive static link edges flatten in post-order — a tool linking a support library that links a core library now receives every archive in the chain, in the order static archive resolution requires
- cmake adoption: `file(READ)` and `string(STRIP)` capture — the version-file chain (libxml2's `project(x VERSION ${VERSION})` resolves)

## 0.147.0

### Added

- cmake adoption: `cmake_parse_arguments` evaluates statically — the fixed CMakeParseArguments vocabulary (options bind TRUE/FALSE, one-value and multi-value keywords bind their token lists); fmt's `add_module_library` fallback source set extracts exactly
- cmake adoption: `configure_file` output locations routed through variable-held path components resolve when the variable is statically knowable — leveldb's `${PROJECT_BINARY_DIR}/${LEVELDB_PORT_CONFIG_DIR}/...` shape
- validation: leveldb adopts natively and the database roundtrips put/get against the clap-built static library
- validation: libgit2 extraction reaches 252/287 units with all bundled dependency libraries building; the procedural feature-selection modules and object-list composition indirection are documented as the honest frontier

### Fixed

- cmake adoption: the scalar-constant capture accepts slashes — paths are exactly what configure output locations are made of, and excluding the slash made every such constant invisible

## 0.146.0

### Added

- cmake adoption: `$<TARGET_OBJECTS:name>` composition translates — object targets extract as static libraries keeping their own compile flags, consumers gain link edges; libjpeg-turbo's 12/16-bit precision variants compile correctly
- cmake adoption: PUBLIC/INTERFACE compile definitions propagate through link edges — cmake's exact interface semantics, statically resolved
- cmake adoption: `set_property(TARGET ... COMPILE_FLAGS)` extraction with -D prefix stripping
- cmake adoption: `foreach(x IN LISTS var)` / `IN ITEMS` spellings unroll correctly

### Fixed

- cmake adoption: foreach keywords IN/LISTS were iterated as items, forging targets literally named "IN"/"LISTS" (mbedtls fuzz targets)

### Validated

- libjpeg-turbo: clap-built libjpeg compresses and decompresses a real image end to end
- mbedtls builds every target again after the IN LISTS fix

## 0.145.0

### Added

- cmake adoption: `target_compile_options` literal -D tokens extract into defines — cmocka's HAVE_CONFIG_H shape
- cmake adoption: valueless cache declarations (`set(X CACHE PATH "doc")`) evaluate false per cmake truthiness
- cmake adoption: `check_cxx_source_compiles` extraction — probes carry lang = "cxx" and compile through the C++ driver
- cmake adoption: emission cap rises 12 → 64 targets — real trees carry dozens of legitimate targets

### Fixed

- cmake adoption: nested foreach loops past the growth budget stay rolled instead of exploding — libjpeg-turbo adoption completes in seconds instead of hanging
- cmake adoption: link edges validate against emitted targets, not everything extraction saw
- probes: probe translation units scan raw text — comment-stripping silently ate every #include inside probe snippets, answering false for the wrong reason

### Validated

- freetype 2.13.3 zero-edit: libfreetype.a rasterizes real glyphs from DejaVuSans
- cmocka: real cmocka test groups run green
- expat upstream test suite: 3624 checks, 0 failures against the clap build
- snappy: correct intrinsic detection, compression round-trips byte-exact

## 0.144.0

### Added

- cmake adoption: literal-list `foreach` loops unroll statically with exact cmake semantics — nghttp2 configures a dozen outputs through one loop
- cmake adoption: type-size probes answer widths compile-only through the array-bound trick — cross-safe where a run-probe is impossible by construction
- cmake adoption: `check_c_source_compiles` extracts verbatim translation units as source probes
- cmake adoption: probe-gated assignments (`if(HAVE_X) set(Y 1) else() set(Y 0)`) resolve at build time per-target through nested substitution
- autotools adoption: AC_SUBST vocabulary extraction — libsodium 1.0.20 adopts with zero review edits
- configure: the `${VAR}` template spelling substitutes alongside `@VAR@` matching cmake semantics — snappy's preprocessor-position constants
- configure: probe-copy assignments (`set(X ${PROBE})`) adopt as nested references
- cmake adoption: `set_property(TARGET ... COMPILE_DEFINITIONS)` extraction — zstd's frugal variant shape

### Fixed

- cmake adoption: macro arguments containing backslashes no longer crash inlining (open62541)
- cmake adoption: degenerate substitution fossils (`"0x"` from unevaluated math) drop instead of poisoning templates
- manifests: dangling link edges to targets extraction did not retain drop instead of failing validation
- type_size probes pass manifest validation (kind vocabulary mismatch)

## 0.143.0

### Added

- **autotools adoption: AC_SUBST substitution vocabulary** — AC_INIT's version and AC_SUBST-exported shell constants substitute per-entry; exported-but-unassigned variables expand empty per autoconf truth. Validated: libsodium 1.0.20 builds zero-edit, blake2b digest matches reference.

### Fixed

- macro arguments with backslashes crashed cmake adoption outright (regex replacement escapes in inline_cmake_functions) — lambda replacements are immune. Found breadth-validating open62541.


## 0.142.0

### Added

- **cmake adoption: foreach unrolling** — literal-list foreach loops unroll statically with exact cmake semantics; nghttp2's dozen configure_file outputs extract through one loop.
- **cmake adoption: dangling-edge drop and honest degenerate fossils** — link edges to targets the extraction did not keep drop instead of invalidating the manifest; math(EXPR)/HexVersion fossils like "0x" fall to honest review instead of substituting wrong. Validated on nghttp2 1.61.0: libnghttp2 shared+static build with one documented review line.

### Fixed

- type_size probe entries pass manifest validation (the kind tuple now admits them).


## 0.141.0

### Added

- **feature detection: source-compile probes** — `check_c_source_compiles` extraction carries the probe translation unit verbatim; `[[check]]` gains a source kind. Probe-gated value assignments (`if(HAVE_X) set(Y 1) else() set(Y 0)`) substitute through nested resolution at build time, per-target.
- **feature detection: type-size probes** — `check_type_size` extraction answers type widths compile-only through the array-bound trick, cross-safe where run-probes are impossible. Value probes emit `VAR=value` on the compile line and substitute into configure templates.


## 0.140.0

### Added

- **cmake adoption: list composition and elseif chains** — `file(GLOB_RECURSE)` with the RELATIVE keyword, `target_link_libraries` variable-held edges expanding as lists, `${VAR}`-wrapped variables in string comparisons, proper elseif chain evaluation, contradictory probe define dedup first-write-wins. Validated on brotli 1.1.0: four targets build and the CLI round-trips compression byte-identical.
- **cmake adoption: Makefile.inc extraction** — the make-syntax source lists curl and libssh2 share extract as directory-local variables feeding the cmake capture.
- **cmake adoption: compile-line probe defines** — a probe no cmakedefine template consumes carries its answer on the compile line, the cmake echo of autoconf's @DEFS@ idiom (xz's tuklib shape).


## 0.139.0

**Probe-driven cmake configuration: expat builds with a generated config header.** The deepest class the cmake frontier named — the `ConfigureChecks.cmake` idiom — now extracts natively. `check_include_file`/`check_function_exists`/`check_symbol_exists`/`check_library_exists` become `[[check]]` probes that answer at build time against the target toolchain, and `configure_file` templates consuming them through `#cmakedefine` lines substitute probe outcomes directly. The conditional evaluator learned the vocabulary real trees actually use: cache-form boolean and string options, cmake's literal-string truth for undefined words in comparisons, the fresh-configure answer of `if(DEFINED X)`, `test_big_endian` (every clap target is little-endian today), `CMAKE_SYSTEM_PROCESSOR` host truth, and iterative evaluation resolving assignment-fed chains like expat's unicode selection. Assignments inside probe-dependent branches never become substitution facts — expat's `set(off_t long)` inside `if(NOT HAVE_OFF_T)` is the compat shim that would break system headers if written unconditionally. Validated end to end on **expat 2.6.4**: `expat_config.h` generates with 25 correct defines (BYTEORDER endianness-selected, XML_CONTEXT_BYTES through the shy-set indirection), libexpat.a and xmlwf build, and xmlwf accepts valid XML while rejecting broken input with expat's own error message. Also in this wave: **libpng 1.6.44** — the prebuilt-config class — adopts with `pnglibconf.h` generated at the tree root and writes real PNGs, and configure substitution values are now per-entry in the manifest (TOML attaches a trailing shared table to the last array element only).

## 0.138.0

**The cmake macro wall falls: user-defined function inlining.** googletest was the documented honest-passthrough case — `cxx_library` lives in `cmake/internal_utils.cmake` and nothing in the tree spells `add_library` directly. The extraction now collects `function()`/`macro()` definitions tree-wide (including `*.cmake` includes), inlines call sites with positional parameter and `ARGN` substitution, resolves nested calls, and understands unity-include trees. Validated end to end on **googletest 1.15** (all four libraries native, a test binary passes its assertions), **mbedtls 3.6.2** (three crypto libraries, SHA-256 correct), **zstd 1.5.6** (cmake entirely at `build/cmake`, CLI round-trips byte-identical), **yaml-cpp 0.8.0** (29 C++ units), **pugixml**, and **libuv 1.49**. Along the way: `file(GLOB)` expands at adoption time, parent-scope variables flow into `add_subdirectory` children, `string(APPEND)` concatenation, cmake's empty-string truth for undefined variables, `CACHE`-form truncation, interface forwarders as aliases, target_sources attachment, dashed variable names, glob wildcards, and TOML escaping in the manifest. The passthrough remains the honest answer for trees like fmt that script beyond the fixed vocabulary.

## 0.137.0

cmake adoption crosses two more real-tree barriers. **zstd 1.5.6** translates natively — the tree whose cmake lives entirely at `build/cmake` with no root CMakeLists — and its CLI binary compresses and decompresses byte-identical: `file(GLOB)` expands at adoption time, parent-scope `set()` variables flow into `add_subdirectory` children (the `LIBRARY_DIR` shape), embedded `${VAR}/path` tokens resolve, capture became one ordered pass because cmake is imperative, and variable-indirect link edges (`target_link_libraries(zstd ${PROGRAMS_ZSTD_LINK_TARGET})`) resolve. cmake presence is now a tree property, and build-output detection keys on `CMakeCache.txt` rather than directory names.

cmake adoption crosses the platform-conditional barrier: `if(WIN32)`/`if(UNIX)` blocks, compound `OR`/`AND` forms and `CMAKE_SYSTEM_NAME STREQUAL`/`MATCHES` comparisons now evaluate against host truth, so win32 and unix units no longer compile together into nothing. `list(APPEND)` composition resolves — half the ecosystem builds source lists this way — and variable-referenced defines and system libraries (`${uv_defines}`/`${uv_libraries}`) ride through it. `target_include_directories` is now authoritative over header derivation: the derivation step was adding `include/uv` for libuv, whose own `errno.h` then shadowed the system header and broke every compile. Validated end to end on **libuv 1.49.2** — the static library builds natively with correct defines and zero wrong-platform units.

## 0.136.0

**CMake adoption completes its vocabulary: `configure_file` extraction generates version/config headers in the build, and the namespaced alias link spelling resolves.**

0.135 taught adoption the cmake target structure. 0.136 closes the two gaps real trees hit next: generated headers (cmark's version header generates in the build now, no manual step) and the `ns::target` alias spelling cmake itself recommends (tinyxml2's upstream test suite executes — Pass 508, Fail 0).

### `configure_file` extraction — cmake's template half

- `configure_file(input output)` entries write as `[[configure]]` with their static substitution space: `project(x VERSION a.b.c)` decomposes into the `PROJECT_VERSION_*` family, single-token `set()` scalars participate, and `${CMAKE_CURRENT_BINARY_DIR}` output prefixes normalize in-tree since clap configures in-tree.
- **The honesty gate is total coverage**: an entry writes only when every `@VAR@` the template references is statically known — a substitution that guessed would write a wrong header silently. Templates naming computed variables print what they need and stay manual.
- Validated on cmark 0.31.1: 21/21 units voted, the version header generates in the build, the executable converts real markdown. The only remaining manual step is the `GenerateExportHeader` module output — genuinely beyond the fixed vocabulary.

### Namespaced alias link spelling

- `target_link_libraries(x tinyxml2::tinyxml2)` is the spelling cmake itself recommends — the ALIAS names its base target, and the link edge is the truth about the dependency either way.
- Validated on tinyxml2 10.0.0: the translation carries the link edge, and the upstream test suite executes — **Pass 508, Fail 0**.

### Validation evidence

- cmark 0.31.1 (subdirectory structure, 18 library units, real markdown conversion), tinyxml2 10.0.0 (508 upstream tests green), cJSON 1.7.18, hiredis 1.x — all natively translated, built and executed with no system cmake in the loop. googletest and pugixml correctly fall back to the passthrough — custom macros and cache-variable scripting are beyond the fixed vocabulary, as designed.
- Full suite 655 passed locally.

## 0.135.0

**The cmake half of the world adopts natively: `add_executable`/`add_library` translate into `[[targets]]` with their link edges — no system cmake in the loop, and the translation cross-compiles where the passthrough never could.**

0.134 taught adoption the autotools vocabulary. 0.135 closes the other half: cmake is the commonest build system in modern C/C++, and depending on the system cmake contradicted the zero-setup premise the project exists on. The extraction stays inside the fixed vocabulary honestly — trees that glob or script beyond it fall back to the passthrough, and the adoption message says which world the tree lives in.

### Native CMakeLists translation

- `clap init --adopt` in a cmake tree now translates the target structure instead of delegating: `add_executable`/`add_library` become `[[targets]]` entries with kinds and sources, `set()` indirection resolves — including *variable-named* targets, since cmake canonically names targets through constants — and `target_link_libraries` edges between extracted targets become inter-target `link` entries.
- **The accumulation idiom resolves**: cmake builds source lists by self-reference — `set(VAR ${VAR} x.c)` — and the naive capture dropped the entire list the moment the accumulation line overwrote it. hiredis composes `hiredis_sources` exactly this way.
- **Static/shared variant pairs dedupe**: cmake ships both spellings inside if/else branches the extraction cannot evaluate, and they are the same target twice.
- **The confidence gate is honest**: the translation is written when extraction accounts for at least half the discovered units — the vote prints in the adoption message. Trees whose CMakeLists glob or script beyond the fixed vocabulary (googletest's custom macros are the canonical shape) fall back to the cmake passthrough.

### Subdirectory recursion and cross-file structure

- Every CMakeLists.txt in the tree votes — `add_subdirectory` is how real cmake projects structure themselves. Each file's source paths resolve against its own directory and re-root at the project; paths escaping the project root stay invisible honestly, since they name units outside the tree the manifest can pin.
- **Cross-file link edges resolve**: the canonical layout defines the library in `lib/CMakeLists.txt` and links it from `src/CMakeLists.txt` — pass one discovers the target names the whole tree declares, pass two resolves the references.
- **Derived includes ride the translation**: cross-directory quoted includes (`#include "core.h"` reaching `lib/core.h` from `src/app.c`) derive into the project's includes, sharing the header-resolution logic the makefile-shaped adoption uses.

### Library-priority voting for foreign dependencies

- A cmake dependency's membership is what its *library* targets link. The flat union swept test-executable helper units into the consumer's library; now library targets vote with priority. Foreign-adopted cJSON writes exactly `cJSON.c` + `cJSON_Utils.c` — the precise membership.

### Validation evidence

- **cJSON 1.7.18**: three targets translated (`cjson`/`cjson_utils` libraries, `cJSON_test` with its link edge), built, the test executable runs green.
- **hiredis 1.x**: `libhiredis` + `libhiredis_ssl` + the test binary build natively with correct inter-target links — the accumulation idiom was found and fixed on this tree.
- **googletest** correctly falls back to the passthrough: custom macros (`cxx_library`) are beyond the fixed vocabulary, and the honest answer is what the adoption prints.
- Full suite 652 passed locally.

## 0.134.0

**Adoption reads the tree the way the tree reads itself: configure.ac probes, platform-named units, the makefile's own source selection, probe-conditional compat units — and the probes stop serializing on one compiler.**

0.133 brought feature detection. 0.134 teaches adoption the rest of the autotools vocabulary and proves it where it matters: tmux 3.4 builds from a zero-edit adoption and runs real terminal sessions, redis 7.2.4 selects exactly the units upstream's own makefile selects. Every automation below writes reviewable manifest text — the maintainer's review step gets shorter, never less honest.

### Adoption reads `configure.ac` — the `@DEFS@` half of autoconf

- Trees that never substitute a `config.h` — tmux is the canonical shape — feed probe results straight onto the compile line. `AC_CHECK_HEADERS`/`AC_CHECK_FUNCS`/`AC_REPLACE_FUNCS` extraction is now joined by the library cousins: `AC_SEARCH_LIBS` probes the bare libc link first and chains candidates on failure exactly as configure does; `AC_CHECK_LIB` keeps through-this-library-only semantics (`forkpty` in libutil is the probe that shape exists for). With no template in the tree, checks write `define = true` and results ride the compile line as `-DHAVE_*`.
- **Function probes use autoconf's own link semantics** — a deliberate fake declaration, never execution — because `flock` lives in `sys/file.h` and configure.ac never tells you that. A strict-prototype probe is wrong for every function no default header declares.
- **Platform-named units are no longer a review edit**: `osdep-linux.c` names its platform in the filename, so adoption writes it into the platform source tables — posix/unix aliases land in both unix tables, platforms clap does not target drop out with a printed note instead of poisoning every build.

### Probe-conditional sources — the `AC_REPLACE_FUNCS` shape automated

```toml
[[check]]
function = "strlcpy"

[per-file."compat/strlcpy.c"]
unless = "HAVE_STRLCPY"
```

- A compat unit compiles exactly when the platform fails the probe — the wiring autoconf expresses through makefile substitution, expressed directly on the unit it concerns. `unless` drops the unit when the probe answers true; `if` inverts the sense. A conditional naming a probe no `[[check]]` declares fails the build loud — a typo must never silently compile the fallback forever.
- **Adoption writes the wiring itself**: when `configure.ac` carries `AC_REPLACE_FUNCS` and the tree ships `compat/<func>.c`, the conditional lands in the written manifest — tmux gets 21 of them automatically, and glibc-provided fallbacks simply never compile.

### Makefile-informed source selection

- Hand-written makes carry upstream's own selection in object-list variables (`REDIS_SERVER_OBJ`); automake carries it even more literally in `*_SOURCES` — with real automake semantics honored: `EXTRA_` variables are distribution-only and never vote, which is what keeps tmux's `compat/*.[ch]` distribution glob from flooding the manifest with openbsd-only units. Unvoted units drop with a printed review note; when no extraction vocabulary exists the glob stands — a wrong guess is worse than an honest extra unit. Validated on the real redis tree: 96 units matching upstream's own selection.
- Two correctness fixes the real trees exposed: pruning subtracts rather than filtering by vote (probe-selected compat units and entry points are immune by principle), and the manifest always follows the refined source list.
- Adoption also writes the root include the tree actually needs — sources in subdirectories including root-level headers (the `-I$(srcdir)` shape) failed the first compile of every zero-edit adoption.

### Parallel feature probes

- Probes are subprocess-bound and independent, yet they serialized through one compiler at a time while fifteen cores idled. They now fan out across a thread pool sized by cpu count: tmux's 56-probe cold configure measures **2.53s → 0.67s (3.8x)**. Cache keying is unchanged — warm no-op builds still pay nothing — and probe semantics are bit-identical.

### VS Code launch configurations follow the real artifacts

- F5 was configured against a guessed `main` binary that multi-target projects never write. Configurations now derive from the project: one entry per executable target at `bin/<name>` with libraries correctly skipped, the configured output honored for single-target projects. Merge semantics unchanged — user entries win.

### Probes write the link contract, adoption reads pkg-config

- `AC_SEARCH_LIBS`/`AC_CHECK_LIB` probes that answer in a candidate library now append the library to the link line automatically — chain-aware: a search probe stops at the first candidate that resolves, so `flock` answering in libc links nothing (no overlinking libbsd) while `forkpty` in libutil writes exactly `-lutil`.
- **`AC_USE_SYSTEM_EXTENSIONS`/`AC_GNU_SOURCE` extraction**: most of the autotools world compiles with `_GNU_SOURCE` because configure.ac asks for it; the manifest now carries `defines = ["_GNU_SOURCE"]` — tmux's `vasprintf` failure class disappears without a manual edit.
- **`PKG_CHECK_MODULES` extraction**: modules the host pkg-config resolves write into `packages` (version constraints never leak as module names); modules configure.ac names but the host cannot resolve print as a review note — alternatives probed through shell fallbacks admit no static truth, and host resolution is the honest answer because adoption is a host-local operation.
- **`[[check]] package` probes**: pkg-config presence probed at build time — a documented host truth. Adoption emits one per module configure.ac names and gates stem-matched integration units on them: `compat/systemd.c` compiles exactly when libsystemd IS present — the inverse shape of a REPLACE shim. On tmux 3.4 zero-edit adoption, every failure class except the upstream `--enable-sixel` feature toggle is now automated away.

### Optional features — the `AC_ARG_ENABLE` shape

```toml
[features]
sixel = []

[per-file."image-sixel.c"]
feature = "sixel"
```

```
clap build --features sixel
```

- The last structural adoption gap closed: opt-in capabilities. Units gate on declared features, `--features` enables at build time, and every enabled feature rides the compile line as `-DENABLE_<NAME>` — the preprocessor contract autoconf trees write their `#ifdef`s against. Unknown feature names fail loud with the declared list.
- Adoption extracts `AC_ARG_ENABLE` — opt-in by construction, because default-on versus default-off is buried in shell action scripts and admits no static truth. Stem-matched units (`sixel.c` outright, `image-sixel.c` by suffix) gate themselves in the written manifest. On tmux 3.4 the sixel failure class — previously the largest manual edit — is structural now.

### Dependency adoption reads CMakeLists.txt

- Foreign dependency adoption compiled every non-main unit in the tree — utilities, alternative backends, platform units the library never ships. CMake trees declare membership literally, and now it votes: `add_executable`/`add_library`/`target_sources` resolve through `set()` indirection, every CMakeLists.txt in the tree votes (`add_subdirectory` is how real cmake projects structure themselves), headers drop out, generator expressions stay invisible by design. Validated end-to-end on cJSON 1.7.18 as a path dependency.

### Validation evidence

- **tmux 3.4 runs real sessions** — zero-edit adoption carries the selection, conditionals, platform tables and includes; the remaining review edits are the genuinely ambiguous tail, documented line by line in REAL_WORLD_BUILDS. The link surfaced a real toolchain boundary worth knowing: zig's lld cannot resolve glibc's versioned `__b64_ntop` through the shared libresolv while the static archive links fine.
- redis 7.2.4, ninja 1.12.1, zlib 1.3.1, lua 5.4 proofs stand from prior releases; the redis manifest now derives from the makefile rather than a hand-written unit list.

## 0.133.0


**Projects select sources per platform; feature detection arrives — the autoconf/cmake shape, honestly; adoption of real trees becomes zero-edit.**

0.132 made consumption precise. 0.133 closes the two structural gaps every real-world adoption surfaced: platform-specific translation units, and the config.h machinery half the C ecosystem is built on. Both were proven against ninja and zlib before they shipped.

### Platform-specific sources

```toml
[project.platform.linux]
sources = ["subprocess-posix.cc"]

[project.platform.windows]
sources = ["subprocess-win32.cc", "getopt.c"]
```

- Real projects select translation units per platform — ninja keeps `subprocess-posix.cc` beside `subprocess-win32.cc`, and that shape had no expression. Override sources merge into the build when the **target** platform matches: globs expand like base sources, unmatched patterns fail loudly, and cross-building for windows on a linux host takes the windows units — the answer follows the target, not the host.
- **Proof in the wild**: ninja 1.12.1's manifest re-shaped to platform selection builds for linux in seconds, and the windows cross-build produces `ninja-windows-x86_64.exe` which executes under wine and reports `1.12.1`.
- Two bugs surfaced and died with the feature: the build source list was captured before platform overrides merged (even a correct implementation would have compiled nothing), and `std = "c++17"` rode onto C edges in mixed-language projects — clang rejects it as invalid-for-C. Standards naming the other language no longer apply cross-language; `c_std`/`cpp_std` state both levels precisely.

### Configure-time feature detection

```toml
[[configure]]
input = "config.h.in"
output = "config.h"

[[check]]
include = "pthread.h"

[[check]]
function = "strlcpy"

[[check]]
library = "m"

[[check]]
symbol = "EPOLLIN"
headers = ["sys/epoll.h"]
var = "HAVE_EPOLL"
```

- **`[[check]]` probes the TARGET toolchain with compile-only tests** — never execution, because a cross-compiled probe cannot run on the host and the answer must be true for the target. `include`/`function`/`symbol`/`library` kinds cover the autoconf vocabulary; function and library probes link rather than compile, because a header may declare what the library does not ship.
- **`[[configure]]` substitutes results into templates** using the dialect real projects already ship: `@VAR@`, `#cmakedefine`, `#cmakedefine01`, and autoconf's bare `#undef` lines — cmake and autotools trees both adopt without translation.
- Compile failure means `0` — glibc genuinely has no strlcpy, and a probe that lied about it would break every downstream `#ifdef`. Probes cache keyed by content plus compiler plus flags, so no-op builds re-probe nothing; substitution writes with restat semantics, so unchanged output never re-stamps and downstream compile edges stay asleep.
- Verified cross: `EPOLLIN` probes present on linux and correctly absent targeting windows; `pthread.h` honestly present under zig's windows target because the probe actually compiled.

### Zero-edit adoption

`clap init --adopt` now reads the tree's build contract instead of just its sources:

- **`*.h.cmakein` / `*.h.in` templates write their own `[[configure]]` entries** — the cmakein dialect wins when both claim one output (zlib ships both for zconf.h), and the check set derives from the template itself: `Z_HAVE_UNISTD_H` means probing `unistd.h`, vendor prefix and all.
- **Conditional mains stop disqualifying library units.** zlib's `inflate.c` carries `int main` under `#ifdef TEST` in the file that *is* the compression engine; the old heuristic excluded it and adopted a library missing its heart.
- **Trees with no unconditional main adopt as static libraries** instead of failing their first build with a missing entry point.
- **Proof**: fresh zlib 1.3.1 unpack → `clap init --adopt` → `clap build` → `libzlib.a` with zero hand edits; a consumer program compresses and decompresses a roundtrip through the auto-adopted archive, and the windows cross-build compresses under wine into streams system gzip reads back byte-perfect.

### Per-target pch/unity opt-outs

`pch = false` and `unity = false` are now valid inside `[[targets]]` — the merge wiring existed but the key whitelist rejected the form. redis 7.2.4 is the proof of need: redis-cli.c re-declares statics that server.h exports non-static, so pre-including the server pch into the cli target is a compile error in upstream's own code. The cli target opts out; the server keeps both. Full server+cli+deps cold build lands in about two seconds and the binaries answer real RESP traffic.

### Validation-driven fixes

Building zlib through the new machinery caught what fixtures did not: configure's parse block clobbered the project's `output_value` in shared scope (every multi-target project using `[[configure]]` died on a phantom error), and `link = ["core"]` resolved the archive without flowing the sibling's declared includes into the consumer compile — subdirectory consumers failed "header not found" unless the shell accidentally added the working directory.

### CI honesty

The docs-examples workflow pre-warms the pinned toolchain outside the timed examples — the first compile in the job used to pay the zig download inside the example's own 300-second budget, failing `run main.c` for network weather rather than anything the code did.

## 0.132.0

**Dependencies declare what consumers receive; release builds optimize across units; the toolchain tells the truth about its edges.**

0.131 made projects consumable. 0.132 makes consumption precise, compilation faster, and the platform matrix honest — every claim below is validated either in the suite or by direct probing of the bundled toolchain.

### Interface metadata

```toml
# in the dependency's own clap.toml
[interface]
includes = ["include", "src"]
defines = ["CORE_BUILD"]
link = ["m"]
```

- **A library declares its own surface** — consumers stop guessing by convention. Public headers living in `src/` instead of `include/`, compile definitions consumers need, system libraries the link requires: all flow transitively through path and git dependencies.
- **Declared replaces convention, never extends it** — the `[interface]` table is the whole truth when present, so a library can *narrow* what consumers see; absent it, the `include/` convention applies exactly as before.
- Verified end to end with a compile-time `#error` guard: the consumer compiles only because the define arrived.

### Link-time optimization

```toml
lto = true    # thin by default; "full" for whole-program
```

- Compile edges emit LLVM bitcode, the linker optimizes across translation units — verified end to end: bitcode objects in the ninja tree, running binaries, aarch64-linux and wasm32-wasi cross-builds.
- **The guard is the honest part.** Probing the bundled zig toolchain surfaced two upstream limitations: windows targets lose compiler-rt symbols under LTO resolution even for an empty `main`, and macOS targets do not link through lld at all. Both now fail loudly naming the boundary instead of dumping forty cryptic undefined-symbol lines; gcc and MSVC get their dialect spellings.

### Unity builds

```toml
unity = true    # batches of 8, or set a number
```

- Translation units batch into generated `#include` sources — measured **2.7x faster full builds** on a 41-unit project sharing heavy headers (0.50s → 0.19s), with incremental cost unchanged because ninja still rebuilds only the touched batch.
- Correctness rides the preprocessor's own tracking: depfiles name every batch member. Batches are per-language, content-compared before writing so no-op builds stay no-op.
- The honest caveat, surfaced by the benchmark itself: unity exposes non-idempotent headers — a header without an include guard multiply-defines inside a batch, the same caveat cmake documents. Real headers are guarded; sloppy ones fail loudly, which is correct.

### Per-file flag overrides

```toml
[per-file."src/hot.c"]
flags = ["-O3", "-ffast-math"]
```

- The one special file every real project has — third-party code needing warnings off, the hot loop needing `-O3` — gets its flags on exactly one compile edge, visible in the ninja graph itself.
- Overrides opt out of unity batching automatically: batching would average the specialty away. Cache keys derive from the edge's own flags, so overridden objects never mix with the default-flagged rest.

### Windows truth, round three

- Six validation reds triaged — all six were tests being unix citizens rather than product bugs: zig+windows LTO is upstream-broken so positive LTO tests skip on win32 by design, unity assertions globbed `.o` where windows objects end `.obj`, codegen tests drove generation through `./gen.sh` on a host with no shell, and the response-file test expected unescaped backslashes where clang-family response files require them doubled.


### Build performance

- **Object-cache validation stops re-hashing the world** — unchanged mtime+size means unchanged content in the correctness model ninja itself uses; the hash is the referee only when timestamps moved. Validation cost on realistic trees dropped ~10x.
- **Template data lazy-loading** — 609KB of arcade literals no longer construct at module import: 14ms off *every* clap invocation, measured.

### Platform truth

- **macOS shared libraries actually link now.** Native validation caught what no Linux run can: `ld` on macOS errors on `-soname` outright — the flag is ELF-only. The same redistribution mechanism is spelled `-install_name,@rpath/` there, `@loader_path` where ELF says `$ORIGIN`. Verified by cross-compiling a real Mach-O dylib that previously hard-failed.
- **Windows link edges collapse into response files** near the CreateProcess command-line limit; **generate commands wrap `cmd /c` explicitly** because modern ninja shells nothing on Windows — confirmed in ninja's own source. Both fixes came out of native Windows validation triage, as did the file-URI portability of git-dependency fixtures (`Path.as_uri()` is the only correct spelling).
- **The examples tree is source again** — 37 committed build artifacts (ninja trees, compile databases embedding foreign absolute paths, five binaries) purged; CI's examples-smoke failure was the symptom, the fix is verified by the full documented-examples pass.

### Smaller truths

- `clap remove` strips the inline entries `clap add` writes — add/remove are now actually inverse.
- `clap test -k` filtering reaches browser-wasm test backends, not only native.
- `[[generate]]` header outputs ride compile edges as implicit inputs — order-only inputs order the first build but never propagate rebuilds, a ninja semantics trap now regression-locked in both directions.

## 0.131.0

**Projects depending on projects: path dependencies, git dependencies, and libraries that install.**

The dependency workflow grew the shape real codebases have. Vendored single-file and archive pins cover third-party libraries; they never covered *your* projects — the sibling library checkout, the monorepo, the pinned upstream you do not control but build from source. 0.131 closes that, and makes libraries first-class installable artifacts on the way.

### Path dependencies

```toml
[dependencies]
core = { path = "../core" }
```

- **Sibling clap projects build in place, incrementally, for the consumer's target** — cross-compiling the consumer cross-compiles the dependency. Nothing is vendored or copied: the tree is the source of truth.
- **`include/` flows into the compile** — the same convention `clap install` consumes, so a project is consumable both ways — and the produced archive links directly by path.
- **Editing a dependency rebuilds it *and* relinks the consumer** — direct archives in link flags are now real inputs of the ninja link edge. The same staleness bug class lived in the multi-target `link` feature; both are fixed and regression-locked.
- **Transitive path dependencies flatten** — static archives never embed, so a dependency's own dependencies join the consumer's link. Cycles fail loudly naming the cycle; depending on an executable project is refused with the requirement.
- **Multi-target dependencies** resolve their single library target automatically, or narrow with `target = "<name>"`; explicit output overrides are followed exactly.
- **`clap watch` follows dependency trees** — editing the dependency restarts the consumer through the full rebuild-relink chain.

### Git dependencies

```toml
[dependencies]
pinned = { git = "https://github.com/example/core", ref = "v1.0.0" }
```

The versioned answer, same machinery: `clap sync` materializes the pin into the cache, the build consumes it with exactly the in-place semantics of path dependencies.

- **Honest pinning in both directions** — the ref resolves against the remote itself at sync time (`ls-remote` answers what branches and re-pushed tags mean *now*), and the checkout is immutable between syncs: builds never fetch, so offline builds and CI are reproducible by construction. A 40-hex sha pin is immutable even across syncs.
- **Updates arrive deliberately** — re-running `clap sync` after upstream movement re-resolves and the next build picks up the change visibly.
- **Resolutions record into `clap.lock.json`** — commit it and upstream movement becomes a reviewable diff line instead of an invisible one; records merge into the same file the pkg-config lock workflow already uses.
- **Transitive git dependencies materialize at the consumer's sync** — a git dependency's own git pins are cloned recursively, because the dependency lives in the cache and nobody runs sync inside a cache; verified through a two-level git-in-git chain.

### `clap add` for project dependencies

```bash
clap add ../core                                 # path dependency, no hand-edited toml
clap add --git https://github.com/example/core   # git dependency
```

`clap add` writes the project-dependency forms in one command: the path form verifies the target is a clap project and derives the name from its own clap.toml; the git form resolves the remote's current HEAD commit when no `--ref` is given — a pin that moves by itself is not a pin — and clones in the same command.

### `compile_commands.json` on every project build

clangd understands a clap project without a single flag: single-target projects write the database straight to the project root, multi-target projects merge every target's fragment there. Entries carry the exact compile lines, so dependency `include/` flags land in the database and clangd resolves path/git dependency headers out of the box. The write is silent — a byproduct like object files.

### `clap install` for libraries

- **Static/shared targets install meaningfully**: the artifact into `<prefix>/lib`, the project's `include/` tree into `<prefix>/include` preserving structure, and a pkg-config entry into `<prefix>/lib/pkgconfig/<name>.pc` — downstream consumers link with `pkg-config --cflags --libs <name>`.
- Verified by the loop the feature exists for: install a library, compile a downstream consumer against the installed header and the installed archive, run it.

### Shared dependencies that redistribute

The dependency wave made libraries consumable; 0.131 makes them shippable:

- **Shared artifacts build with `-Wl,-soname`** — without it consumers record the literal build-tree path, chaining the binary to where it was compiled forever (and because names containing a slash are never searched, rpath alone was dead weight).
- **Consumers link with `$ORIGIN` rpath and the shared artifact copies beside the binary on every platform** — windows because the loader knows no other way, linux because a dist'd binary moves machines.
- **`clap dist` packs the adjacent dlls/sos into the archives** — multi-target included — so the extracted release actually starts. Verified by execution at every step: relocated linux binaries running with the original tree hidden, windows zips extracted into a clean directory running under wine.

### Foreign dependency adoption

The dependency workflow no longer requires clap projects. A tree without clap.toml is adopted automatically — clap writes the file around the discovered sources: every `main()`-carrying unit drops out (a dependency exists to be linked, not run — this is how `lua.c`/`luac.c` stay out of liblua), `include/` and the root become the include path, and the written clap.toml is the reviewable artifact. Both forms verified end to end: a foreign tree and a tagged git repository link and execute.

### Header-only dependencies

The stb/nlohmann shape — half the ecosystem is headers with nothing to compile. Adoption writes an empty-sources static project; resolution recognizes the interface library and skips the build entirely while includes flow. No archive exists or is needed.

### Test workflow honesty

- **`clap test -k PATTERN`** filters test files by name substring — the pytest reflex — and a pattern matching nothing exits loudly instead of reading as a green run.
- **A test whose build fails surfaces the compiler diagnostics** under the FAIL line instead of an empty "test failed" — the detail reads "build failed" when the binary never ran.
- **`compile_commands.json` survives test runs** — the test compilation merges into the database keyed by absolute path instead of clobbering it: build and test halves coexist, entries for deleted sources drop out, and clangd never goes blind between a build and a test.
- **`clap remove` actually removes inline-form pins** — the section-aware stripping covers both dependency syntaxes, and the roundtrip is honest.

### Platform correctness

- **Windows-host builds repaired end to end** — the windows validation wave caught what only real windows execution can: modern ninja invokes rule commands through CreateProcess directly (no cmd /c anywhere in the chain — shell builtins simply do not exist there), so every `[[generate]]` step died before starting; windows paths written into clap.toml by `clap add` were TOML escape introducers and corrupted the file. Both fixed at the root, plus test-suite portability — validation evidence 554 passed on real windows.
- **Cross-compile artifact suffixes follow the target, not the host** — native Windows validation of 0.130.0 caught every cross-compile on a Windows host producing `.exe`-suffixed Linux binaries. Exactly what the validation workflow exists for.
- **Dependencies follow target-table cross pins** — a target table can pin the cross triple with no `--target` on the command line, and the dependency built for the host while the consumer linked for aarch64. Mixed-architecture projects (firmware plus its host tools) now cross-compile their dependencies correctly.
- **Dev-table path/git dependencies resolve in test builds** — test-only libraries in project form are exactly as legitimate as vendored doctest, with the same scope rule: production builds never see them.
- **Target outputs cannot collide** — two targets writing one output path fail loudly naming both offenders.
- **`clap clean --cache` covers the gitdeps clone cache** — dependency clones are reproducible from the pins exactly like toolchains and objects.

## 0.130.0

**Multi-target projects: one clap.toml, every artifact your project really has.**

clap.toml described exactly one artifact per project — the structural frontier of the whole design. Real projects are a server and its client, a library and its tools; every build system since make exists because one artifact is never the whole story. `[[targets]]` closes it:

```toml
[[targets]]
name = "core"
artifact = "static"
sources = ["src/core/*.c"]

[[targets]]
name = "server"
sources = ["src/server/*.c"]
link = ["core"]
```

- **Inherit project defaults, replace per key** — the only semantics you can predict without reading the implementation; sharing common sources is one glob line away.
- **`clap build` compiles every target** into `bin/<name>` (static/shared gain the conventional lib prefix); `clap build --only server` narrows. Each target compiles in its own scoped build directory — two targets may compile one source with different flags and never mix objects.
- **`link = ["core"]` wires sibling libraries in** — topological build order, automatic transitive dependency builds even under `--only`, and cycles/unknown names/non-library links fail loudly naming the real mistake.
- **`clap run` knows what running means** — the single executable target runs unprompted; several executables teach `--only` in the error itself.
- **Tests link the code under test** — tests/ executables compile every target's non-main translation units as support code, the same semantics single-artifact projects always had.
- **One compile_commands.json for clangd** — per-target databases merge at the project root, deduplicated first-wins exactly like clangd itself treats duplicates.
- **`clap init --template multi`** scaffolds the whole layout — core library, server, client, headers, a passing test — discoverable in one command.
- **Inter-target links cross-compile correctly** — `link` edges resolve to the exact archive path the sibling build produced, never `-l` search: library naming conventions differ per target platform and only the real path is always correct. `clap build --profile windows-x86_64` in a linked project produces `server.exe` + `client.exe` + `libcore.lib` with no flag surgery.
- **`clap dist` packs the whole toolbox** — every executable target joins the per-platform archives; the release of a multi-target project is all of it, not a lottery of which binary overwrote the others last.
- **`clap install` understands the layout** — every executable target lands in the prefix; libraries stay behind as build inputs, and compile_commands fragments are never again mistaken for the artifact.
- **VS Code grows the same surface** — `clap vscode` emits `CLAP: Build <name>` per target and `CLAP: Run <name>` for executables.
- **The `examples/multitarget` tree** ships the pattern as living code, built and run by the documentation verifier on every pass.
- Loud rejections everywhere silence would lie: duplicate target names, unknown keys, project.output shared across targets.

Schema, inspect JSON, and the configuration documentation in both languages grew with the feature; eighteen regression tests guard the matrix.

**`[[generate]]` — generated sources as first-class citizens of the build graph.** Real projects generate code: version stamps, embedded assets, protocol bindings. Until now the answer was a manual step the build did not know about — forget it once and the binary ships stale, wire it wrong and every build recompiles the world. The output joins the project sources and compiles like a hand-written file, inheriting through `[[targets]]` like everything else; the command runs exactly when the output is missing or an input is newer, because ninja tracks the staleness and a no-op build stays a no-op. Outputs must stay inside the project and be compilable — escaping paths and header-only outputs fail loudly with the reason.

**`clap embed` — binary assets as C arrays, zero setup.** Games and wasm modules cannot read files at runtime — assets compile in or they do not exist. `clap embed sprite.png` writes a compilable `.c`/`.h` pair next to the asset: byte array plus size, identifiers sanitized from the file name, verified end to end by compiling and running the result. Pairs with `[[generate]]` for automatic regeneration when the asset changes.

## 0.129.0

**Ten new machines, best scores in the doorways, and a coverage badge that answers in one svg.**

**wasm-crossing — the thirteenth machine: the crossing never waits.** Every machine before it waits for you — the lanes are data-driven conveyors, pure tables of speed and spacing, and the world needs no objects at all: each vehicle, each log is modular arithmetic, a formula not a list. The road kills, the river drowns, the logs carry without asking — timing is not a reflex but reading a system that does not care about you.

**wasm-platform — the fourteenth machine: the jump is designed, not derived.** Gravity is weaker while you hold the button, so the same press means a hop or a leap. Coyote time forgives the late press — walk off the edge and the jump still works for six frames. The input buffer remembers the early one. The ferry carries you because standing on it means inheriting its velocity. The canonical game-feel curriculum since 1985, in pure C.

**wasm-shmup — the fifteenth machine: the camera moves, not you.** The cavern is a pure function of scroll-x, regenerated forever, stored nowhere. Your dart is seven pixels wide but only the center two kill you — the kindest lie in games. Bullets come from a fixed pool whose capacity IS the fire rate; waves are timing data.

**wasm-plasma — the sixteenth machine: not a game at all.** The demoscene answer — every pixel a sum of sines pushed through a palette lookup table, arithmetic cheap enough that 1991 did it in real time on a 7 MHz Amiga. The sine is built by series only where the series converges, mirrored by symmetry — the artifact IS the math — and the palette cycles for free because modular arithmetic is free.

**wasm-missile — the seventeenth machine: the prediction machine.** You do not aim at the target but at where it WILL BE — the interceptor flies to a point and the explosion waits there. The blast is the weapon and the missile only the trigger: a warhead caught in a blast dies in a blast of its own, chains of area denial. Trajectories are parametric lerp walked by t; the terrain remembers every impact. The cold-war truth of 1980 included: the machine cannot be won, only lasted. The debugging was the lesson — blast radius by integer division is zero for the first two frames of life, and a death condition of zero killed every explosion at birth; the native gcc harness with print-traces found what the browser never could say.

**wasm-boulder — the eighteenth machine: the mountain is a cellular automaton.** Every machine before this one moves what you command; the boulder cave moves on its own. A grid of cells, a bottom-up scan, three rules: rocks fall into empty, roll off each other, crush what stands beneath. Scan order IS the physics — iterate the wrong direction and rocks teleport through each other in a single frame. The machine conserves its memory — rocks are never created or destroyed, only moved, and the correctness test is a conservation law. The attract pilot pathfinds by flood because greedy manhattan is a statue factory: it oscillated in place, pushed immovable rocks, froze against geometry — the flood never lies about reachability.

**wasm-lightcycle — the nineteenth machine: the arena is memory.** Every machine before it forgets the previous frame; the lightcycle is played entirely in what you leave behind — the trail IS the game state, the wall is the past. The enemy is a survival heuristic in forty lines — count the open run ahead, turn toward the most of it — and the coiling emerges, never programmed. Sub-cell accumulation reconciles continuous motion with a discrete grid: fixed-point fractions commit a wall segment at each boundary crossing.

**wasm-sokoban — the twentieth machine: the machine with no clock.** Every other machine in the arcade is a race; sokoban is pure thought — nothing moves unless you do, the enemy is not time but the irreversible. The level is data, not code; input is edge-triggered verbs, not polled state. Deadlock detection is the machine respecting your time — it grieves in red the moment you kill a crate — undo is just memory, and the attract pilot solves because it never sabotages: walking into a crate IS a push, so even wandering refuses what opens the distance. Monotonic progress is a solve, verified across twelve random seeds.

**wasm-qix — the twenty-first machine: you own what you enclose.** Every other machine is about position; qix is about territory. The line you draw is the only time you are mortal — risk is not a stat, it is a duration. Scoring is a flood fill: close the line, flood from the qix, every unreachable cell is yours — the fill IS the judge. Never cross your own line — the rule of 1981 in one byte per cell. The debugging was the geometry lesson: the down-leg counted one row short of the wall and rectangles hung open forever — contact closes, counting strands.

**The arcade hall reads your best scores.** The gallery doorways now read the same localStorage keys the machines write — your best rides in the cabinet card like the high-score table on a real machine, except the table is yours alone.

**Coverage wears a badge.** Every coverage report now writes a shields-style svg beside the html — the ratio baked into a color-tiered badge with zero services and zero network. Pin it in your readme; it never lies because it is regenerated every time the truth changes.

**wasm-centipede — the twenty-second machine: the enemy is a data structure.** Every other enemy is a point or a swarm of points; the centipede is a SEQUENCE — ten segments sharing one direction, each reading the mushroom maze ahead. Shoot the middle and it does not die: it becomes two organisms, because a sequence cut in half is two sequences. The mushroom field is a read-write medium — health, cover and terrain in one byte per cell, both sides editing. Descent is the level clock — time is not a timer, it is geometry. Splitting is the difficulty curve — a hit is progress locally and escalation globally. And the bolt economy of 1981: one at a time, volume is the strategy.

**The arcade is twenty-two machines.** Every one self-playing in attract mode, every one pure C, every one passing its own browser tests through clap itself. `pip install clap-compiler` and `clap play` is the whole funnel.


## 0.128.0

**Three new machines, an arcade that plays itself in its doorways, and coverage you can finally read line by line.**

**wasm-racer — the tenth machine: the third dimension is one pinhole.** Every machine before it was flat — grid, vector, ring, maze. The road is pseudo-3D the way 1986 did it: no gpu, no polygons, just scanlines and one pinhole camera. Road width grows linearly down the screen because 1/z is linear in screen-y; curves are accumulated curvature walked bottom-to-top once per frame. Centrifugal drift pushes with the square of your speed — you do not hold the racing line, you negotiate it — and the engine note is the speed, pitch as telemetry.

**wasm-lander — the eleventh machine: physics is the gameplay.** The oldest game in the arcade: gravity never stops, thrust costs fuel, and the score is literally the fuel you did not burn. No floats anywhere — fixed-point integration, the way the guidance computer did it with fifteen-bit words. The attract autopilot is a proportional controller in fifteen lines — kill the drift, center over the pad, flare at the end — the same loop the astronauts flew by hand. Verified live: the autopilot scored 190, a real landing with fuel to spare.

**wasm-dungeon — the twelfth machine: the dungeon is not drawn, it is generated.** Rogue (1980) taught the medium that content can be an algorithm. Rooms and corridors grown from the seed at runtime, integer bresenham line-of-sight, and the fog of war as memory: sight is bright, memory dim, the rest does not exist. Monsters are not one brain but a switch statement; the attract autopilot explores by flood fill over the remembered map toward the nearest frontier. Depth is the score.

**Bare `clap play` opens the arcade hall.** The machine argument was mandatory — know the roster or get an argparse error. Now the zero-files funnel needs zero documentation: one dark-phosphor page, every cabinet a card with its teaching lesson, and warm cabinets PLAYING THEIR ATTRACT MODES LIVE in the gallery — the machine's own page embedded with the chrome injected away server-side, no shell edits, no second runtime, future machines embed themselves the day they exist. Cold machines compile on demand: the first visit answers a self-reloading interstitial while exactly one build thread warms the cache — a hundred refreshes still cause exactly one compile.

**The hall meets you where you are.** Every cabinet card now carries its conversion line — the exact `clap init` incantation for that machine — and the hall prints a QR code in your terminal when it can, so the phone on the couch opens the same arcade. The hall also earned its own proof card on the demos page: five cabinets playing themselves in their doorways, the wall of sound included.

**The coverage report annotates every source line.** The html report answered which FILE was cold, never which LINE. Now every source renders line by line beneath the summary: covered lines carry hit counts on green, uncovered lines the gcov `#####` marker on red, non-code lines dim. Same parser, same max-merge as the cobertura xml.

**The arcade is twelve machines, every one self-playing, every one pure C.** `clap play` is one command from pip-install to the whole hall. The drift lock now guards twelve machines across every surface — and caught the tutorial enumeration missing dungeon within minutes of its integration.


## 0.127.0

**Two machines join the arcade, and Windows coverage tells the truth.**

**wasm-synth — the seventh machine: the keyboard is the instrument.** The bottom letter row is a piano in C — every key a `tone(freq, ms)` of exactly that pitch, equal temperament as twelve integer ratios and a shift, no floats anywhere; verified against the concert pitch to within a hertz. The ribbon above the keys is the instrument remembering its own voice, and attract mode is a pentatonic random walk — a walk on a pentatonic ladder cannot hit a wrong note, which is why wind chimes are tuned the way they are. On a touchscreen the shell maps your taps through the same keyboard geometry the game draws.

**wasm-simon — the eighth machine: the game the tone contract was always heading for.** Four pads, four pitches, the machine plays a growing sequence and you repeat it — the sequence is data and memory is the game. The show phase quickens as the sequence deepens, exactly like the toy of 1978; a wrong pad answers with the three-note descending slide; attract mode is the machine playing against itself perfectly, because its memory is perfect and yours is not. Traced verification caught two real bugs before shipping: an initial sequence of zero was a deadlock, and the show phase consumed the echo position, leaving the pilot nothing to repeat.

**Windows gcov speaks CRLF, and now the coverage report listens.** MinGW gcov terminates its lines with carriage returns; the parser matched a bare newline and read zero files from `.gcov` artifacts that visibly existed — coverage on Windows silently reported nothing. Byte-level probe evidence captured on a real runner, the parser fixed, and a regression test now feeds the exact probed byte sequence through it. Windows validation of main is green end to end.

**The drift lock: one test guards every machine on every surface.** Eight machines times a dozen registration surfaces — the vscode picker, the arcade switchers in both languages, the tutorials, the command references, the embedded copies on the site — is a distributed system that drifts. The test that scans them all caught its first real drift within a day: the Russian README had never received the synth enumeration. And the coverage ratchet is now in CI with the measurement following subprocess-driven invocations — naive coverage of this suite lies systematically, ours does not.


## 0.126.2

**Patch: the infinite hang is dead.**

Every build clap drives goes through one process-capture primitive, and that primitive had a silent killer: it waited for pipe EOF, and pipe EOF waits on every inherited file descriptor — including grandchildren the build tool spawned. A compiler driver worker or cache helper outliving the build meant `clap` simply never returned. No timeout, no error, no escape — on any platform, for any user. Fixed at the root: the capture now waits for the direct child's exit and nothing else, with output draining on bounded threads. Verified both directions: a synthetic lingering-grandchild tree returns in seconds with output intact; normal captures stay byte-complete.

The hunt for this bug also hardened the whole testing story honestly:

- **zero network in the test suite**: the pinned zig toolchain is now materialized physically in every test's cache — subprocess-driven tests no longer re-download 55 MB inside their own timeout budgets, and on CI the machine cache is reused outright
- **zig's own compilation cache is cached in CI** — the libc++-per-cold-run cost that used to exceed even honest minute-scale budgets is now a cache hit
- **every test has a hard per-test timeout in CI** — a hang now names itself with a stack dump instead of stalling a job for an invisible hour

## 0.126.1

**Patch: the contract completed, the funnel closed.**

**tone is the whole contract — the import declaration reaches all six machines.** Every shell registered tone(freq, ms) in the env object since 0.126.0, but only the three musical machines carried the import declaration in game.c — a user of the snake template who wanted a melody first had to learn the wasm import incantation, exactly the friction the contract exists to remove. Now all six declare it; dead in games that never call it, a few bytes in the import table. Caught by a new regression test that pins the shape in both directions — the kind of test that exists because the contract is the product. The landing embeds refreshed byte-for-byte from the rebuilt machines.

**clap play prints the conversion path.** The point of the instant arcade is the funnel, and the funnel now says its line out loud: `like the machine? it is yours in one command: clap init mygame --template wasm-tetris` — the exact template name from the machine map, printed before the server blocks.

**Test infrastructure, honestly costed.** The doctest flake class is dead at both ends: the pinned header bootstraps once per session instead of once per test (same shape as the zig shim), and the heavyweight compile tests carry budgets matched to measured reality — a doctest hello-world is ~40 cpu-seconds of template work because zig compiles the c++ stdlib it ships per translation unit, and under -n4 xdist on a 4-vcpu runner the wall clock stretches an order of magnitude beyond the uncontended number.
## 0.126.0

**The arcade sings, and one command rolls it up to your browser.**

**`clap play` — the instant arcade, zero files in your directory.** `pip install clap-compiler && clap play tetris`. No scaffolding, no project directory, nothing written where you stand: the machine materializes inside the clap cache, compiles once per clap version, and the browser opens on it — warm runs are sub-second. `--host lan` prints the scan-to-play QR like any served machine, so one command puts a cabinet in the hands of everyone in the room. Machines: snake, pong, breakout, tetris, invaders, asteroids — the same six templates, the same contract. Tests pin the promise: the working directory stays byte-identical, the artifact lands in the cache, the second run never touches the compiler.

**tone(freq, ms) — the sixth shape of the browser contract, and the arcade sings.** `beep` was the fixed vocabulary of event sounds; `tone` is the open one: one oscillator of exactly the requested pitch and length — melodies are data in the game, the page is the speaker. All six shells carry it; games that never call it pay nothing. And the canonical machines now play their canonical music, composed in pure C:

- **wasm-tetris plays korobeiniki** — a (frequency, duration) table and a monophonic sequencer stepping one note per frame budget, the folk tune every tetris since 1989 is legally distinct from but spiritually identical to. Verified with an oscillator spy in real chromium: the first twelve notes match the score exactly.
- **wasm-invaders plays the four-note bass loop** — the accelerating thump that invented tension in video games. The interval collapses from the same alien count that drives the grid speed: a full armada marches once a second, the last invader sprints seven times a second.
- **wasm-asteroids plays the heartbeat** — lub-dub at 73/55 Hz, the interval shrinking as the rock field thins, because the silence of space needed a pulse in 1979 and it still does.

The demo proof page carries the recording with sound — a muted korobeiniki is not a proof of anything.

**Two gamepads, one pong.** Plug in a second pad and it takes the left paddle through the same key contract as WASD — two players, two controllers, zero keyboard. One pad alone stays on the right, because the solo game is human-on-the-right against the machine. Verified with two injected standard gamepads in headed chromium: pad zero moved the left paddle, pad one the right.

**Fixes with teeth.** The zig test-cache amplification is dead: the suite used to re-download the 55 MB toolchain per test under the isolation fixture, multiplying network flake surface by the number of tests — now one session bootstrap plus instant link-in, the full suite runs twice as fast with zero flakes. The docs parity gate now kills the 404 class entirely: every asset reference and embed target in both languages is verified to exist on disk, including the wasm binary each embedded shell fetches — the class that bit production twice cannot recur.

## 0.125.0

**The arcade complete at six machines, scan-to-play, and the console comes to the page.**

**wasm-tetris — the fourth machine.** `clap init game --template wasm-tetris` scaffolds tetris in freestanding WebAssembly: pieces as 4×4 rotation bitmaps in data, the seven-bag randomizer of the modern guideline, scanline clear detection and compaction, wall kicks, a next-piece preview, scoring that rewards the riskier clears, levels that accelerate the fall — and an attract mode whose autopilot evaluates placements the way a chess engine evaluates positions, in eighty lines of plain C. Verified end to end in real browsers: brick settling frame over frame, score digits in the framebuffer, touch drags and hard drops through CDP emulation, gamepad steering through the same key contract as everything else.

**wasm-invaders — the moving-armada machine.** `clap init game --template wasm-invaders` scaffolds space invaders: the alien grid is one organism that slides as a body, steps down at the walls and quickens as it thins — the 1978 hardware made that acceleration a rendering side effect, here it is simply the design. Shields erode pixel by pixel under fire from both directions because they did then; the cannon holds one bullet at a time, which is the entire economy of the original; the mystery ufo crosses on a slow timer and is worth a hundred. The attract autopilot tracks the lowest alien column and fires imperfectly — a demo, not a solver — and an unattended machine never stays dark: death in attract re-attracts after a beat.

**wasm-asteroids — the vector machine.** `clap init game --template wasm-asteroids` scaffolds asteroids, and everything about it is a different branch of the family: lines instead of tiles. The ship is a triangle of bresenham strokes, rocks are irregular polygon loops whose shape is their seed data, the world is a torus — fly off the right edge, arrive from the left. Angles are binary radians, 256 around the circle so wraparound is free, sine as a quarter wave mirrored four ways, zero floats anywhere. Inertia is the game: thrust adds velocity along the heading and velocity never dies on its own, so every shot is a bet placed seconds ahead. Large rocks split to medium to small exactly like 1979; bullets are life-limited because range is a resource.

**The landing arcade seats six, and the cabinet fills the room.** The switcher gains invaders and asteroids, every machine byte-identical to what the current templates scaffold — and one more control on the deck expands the whole cabinet fullscreen, esc to leave. Verified in real chromium on the built site: fullscreenElement true, handler wired, zero errors.

**print(ptr, len) joins the game contract — the machines speak.** A fifth import shape alongside keys, beep, score and entropy: the game passes a pointer and a length, the page prints. Every machine now announces itself — `snake ready`, `pong ready`, `breakout ready`, `tetris ready`, `invaders ready`, `asteroids ready` — and the page is the console: the last few prints linger in a small corner overlay and fade, because printf debugging should not require opening a second tool. Verified live in Chromium: the line appears at full opacity on load and is gone again seconds later.

**`clap run --host lan` prints a scan-to-play QR code.** Phone playtesting was one flag away; now it is one scan away. Typing an ip on a touchscreen keyboard was the last friction in the lan loop — the server prints a QR alongside the lan url, point the phone camera at the terminal and the game opens. The encoder is in-tree pure python (~300 lines, byte mode, error-correction level M): zero-setup means the QR costs no install. Verified against a real decoder before shipping; the suite pins it with structural checks, a zigzag roundtrip back to the exact codewords, the spec format-bit table, and frozen reed-solomon vectors from an independent implementation. Details that matter: the QR encodes the shorter root url because every byte is matrix size, and the terminal cells carry explicit ansi colors so the polarity is correct on dark and light themes alike — an inverted QR is one half the scanners refuse.

**Fixes with teeth.** The breakout gamepad never actually moved the paddle — the wiring existed for snake and pong but the breakout shell read the wrong buttons; found by playing it, fixed, verified. The vscode extension picks up all four arcade templates — the template-drift lock in CI caught the missing one, exactly the job it exists for.

## 0.124.0

**The browser arcade: three machines, one contract.**

**wasm-pong — a second browser-game template.** `clap init game --template wasm-pong` scaffolds pong in freestanding WebAssembly: continuous fixed-point physics where snake taught grid logic (positions scaled by 256, sub-pixel motion without a single float). Paddle english: where the ball meets the paddle decides the return angle, the oldest trick in video games. The opponent is six lines of AI in C — chase when the ball approaches, drift home when it leaves, deliberately beatable.

**wasm-breakout — the third classic.** `clap init game --template wasm-breakout` scaffolds breakout: the tile-map lesson, a field of data the ball destroys piece by piece. Row index doubling as palette, top rows worth more because risk is rewarded. The bottom wall is the only one missing; the ball rides the paddle during the serve; a vertical rally is a deadlock the game refuses; lives as visible pips.

**The full control arc.** Symmetric hot-join in pong — arrows grab the right paddle, WASD the left, each side independently human or AI; solo is grabbing either, two players one keyboard is grabbing both, attract is grabbing neither. Touch in continuous games is drag-and-hold on your half of the screen — two thumbs on one touchscreen is a real two-player game. All three machines play themselves in attract mode until the first input grabs them, forever.

**Juice as a teaching artifact — and each machine speaks its own paradigm.** The snake's apple breathes on a pulse and eating blooms white, the pulse peak exactly the design palette so rendering tests stay exact. On death the snake unravels: grid erosion, one cell every three frames sweeping head to tail, the eroding cell in checkerboard dropout at half brightness. Pong renders with phosphor persistence — the framebuffer decays instead of clearing and the ball leaves a fading trail, the reason CRTs looked smooth — with distinct voices: paddles high, walls mid, a point low. Breakout destruction bursts into sparks of the brick's own palette raining toward the player in fixed-point gravity, the hit cell fading as a white afterimage — a fixed particle pool, zero allocation, because the map is data and so is the wreckage.

**The landing becomes an arcade.** The homepage embed is now a cabinet switcher — snake, pong or breakout in the same frame, behind CSS scanlines, each the real template artifact compiled from pure C. New proof-page recordings: pong attract, snake juice, breakout attract, breakout juice, all captured live in Chromium.

Verified throughout in real wasm execution and real browsers: attract self-play with zero input, exact pixels-per-frame grabs on both paddles, drag-and-hold through CDP touch emulation, brick destruction frame over frame, erosion cadence pixel by pixel, and the sterile pip-install verification of the whole chain.


## 0.123.0

- **Attract mode — the machine plays itself.** Arcade canon: an unattended machine is never dark. Until the first direction keypress the scaffolded snake is driven by a small greedy autopilot written in C — the page never learns what a snake is, the purity story holds. The first direction key ends the demo forever, including a key pressed during the attract death frame, which restarts as a human round; every round still waits for its first keypress and death in a human round stays dead, because the auto-restart is strictly an attract behavior. The embedded game on the project site is now a living arcade screen the moment it scrolls into view — verified on the production page in real Chromium, frame signatures moving with zero input.
- **WASD controls, and input taps shorter than a tick are no longer dropped.** Desktop players reach for both arrows and wasd — both now work. Verifying the mapping exposed a real input bug: keys were only sampled once per logic tick (~100ms), so shorter taps silently dropped. Input is now sampled every animation frame into a pending direction — the polled key contract has no event queue, so the game buffers taps itself. Verified in real wasm execution: a 4-frame W tap turns the snake.
- **Space pauses — edge-triggered, in the game.** A held spacebar toggles exactly once per press (the state-vs-event lesson keyboard code gets wrong), the dimming happens in the framebuffer rather than the dom, and the pause state resets with the round. The page hint teaches the whole contract now: arrows or wasd, space pauses, enter or a tap restarts.
- **Sprites decoded in C, demonstrated not assigned.** The wasm-game apple is bit-packed 2-bits-per-pixel data — eight u16 rows, sixteen bytes for the whole bitmap, the way real consoles stored graphics — decoded at draw time through a palette with a transparent index. Verified pixel-exact in real wasm execution: the framebuffer carries exactly the bitmap design's counts of body (32), shaded (9) and stem (2) pixels. The scaffold's own test suite covers the decode, teaching how graphics are tested — exact predicted counts, not pixel-by-eye.
- **The death frame renders the final score in the framebuffer itself.** A 3x5 bit-packed font — five bytes per digit — decoded and scaled in C, centered in white, gold on a win. The game's own output tells the whole story even where the dom line is absent: embeds, itch.io fullscreen, future non-browser runtimes. Verified pixel-exact: a straight run into the wall dies at length 3 and the framebuffer carries exactly 90 lit digit pixels.
- **Entropy through the contract — food stops being deterministic.** Freestanding wasm has no clock and no randomness; the scaffold seeded its generator with a fixed constant, so the first food in every session of every user landed at the same cell. `random_seed` joins the contract as the fourth import shape: the page supplies one seed, the game stretches it into every random decision it ever makes. Verified in real wasm execution: different seeds place food differently, the same seed reproduces.
- **`clap run --host lan`: phone playtesting.** The scaffold ships swipe and tap controls but a desktop browser can only fake a touchscreen. `--host lan` binds the dev server to the external interface and prints the lan url a phone on the same network opens. Strictly opt-in — the default stays localhost-only because a dev server serving the project directory is a real attack surface; verified both directions.
- **Generated CI deploys browser games to GitHub Pages.** A wasm-game project's scaffolded workflow now publishes the exact dist zip — unpacked at the site root — on every push to main: the game is live continuously, not only on tags. The honest caveats are in the generated comments: the one-time Settings → Pages toggle, and that private-repo pages is a paid feature.
- **`clap init` prints the next command.** The output used to stop at the file list; now it names the command that produces the magic moment — `clap run` for apps and games, `clap test` for the test templates — aimed at the target directory.
- **Native Windows fully green at suite scale: 490 tests, zero failures.** The full pytest suite now passes end-to-end on a real windows-latest runner with zero failures — and the toolchain cache finally works across runs (it had never saved before: backslash paths silently do not match the cache action's glob). Combined with macOS aarch64 green on the same code, the behavior matrix is machine-verified on all three desktop platforms.
- **Browser tests serialize across parallel CI workers.** Four xdist workers each spawning chromium on a four-core runner starved each other past the deadline — green suites read as harness timeouts. Browser-module tests now hold a machine-wide file lock while driving the browser; stress-proven 4/4 parallel runs green.
- **Smaller real fixes.** Two games scaffolded from the wasm template no longer share one high score when hosted on the same origin — the best-score key carries the project name. The unit suite runs on all four vcpus of the runner (`-n 4`), cutting CI unit jobs from 11+ minutes to about four.
- Docs: the wasm tutorial tracks the four-shape contract, attract mode, wasd and pause in both languages; the commands reference covers pages deploys and lan playtests; the landing embed rebuilds from the final template with captions that tell the truth about a game that is already playing itself.

## 0.122.0

- **Browser tests for freestanding wasm modules — `clap test` runs them in a real browser.** A wasm-game project's `test_*.c` files now compile into a test variant of the module and every exported `int test_*()` runs in headless Chromium: nonzero is failure, output lines come back as the verdict. A fresh scaffold passes 2/2 out of the box; a failing test exits nonzero with the test's own message. The driving channel is deterministic by construction — the harness POSTs verdicts back to the test server and the driver waits for the request, replacing the virtual-time-budget guesswork that read green suites as "0/0" under parallel CI load (stress-proven: 6/6 green under deliberate CPU saturation). The contract matches native tests exactly: `--json` emits the same shape, `--junit-xml` writes per-testcase XML for CI, and tests can speak through a third import — `env.print(ptr, len)` — so a failing test says what it saw instead of a bare verdict. The scaffolded workflow in wasm-game projects now runs `clap test` in CI, not just the build.
- **The input triad closes: gamepad steering through the same key contract.** The scaffolded page polls the standard-mapping Gamepad API and presses the same keys the keyboard does — d-pad or left stick steers, start or the bottom face button restarts. Zero new imports, zero contract change: the game never knows how a key was produced. Verified in Chromium with a fake standard gamepad — the snake turns with the same tile-exact geometry as keyboard input. Keyboard, touch swipe, gamepad: closed.
- **Attract mode — the snake waits for the first key.** The scaffolded snake used to move the instant the page loaded: spawn center, dead against the right wall about a second later — every new player died their first death while still reading the controls. The snake now waits for the first arrow input before moving, and `reset()` returns to the same waiting state. Beyond player experience this is what makes embedding the game honest: an unattended iframe shows a living game, not a corpse.
- **A tap restarts the round — mobile has no enter key.** Death on a phone was a dead end: the restart hint said enter/space and mobile keyboards don't exist. A tap (touch with less than 24px of travel) now presses the restart key through the same contract — verified with real touch emulation.
- **The landing page embeds the playable game itself.** The wasm-game section replaces its recorded gameplay video with the actual scaffolded game — the exact `index.html` + `snake.wasm` that `clap init` produces — in a lazy iframe that loads when scrolled into view. Visitors play the compiler's output on the landing page. The strongest possible proof is the artifact itself.
- **The sokol template is a real game now.** What shipped as a pulsing clear color is a playable breakout-style paddle: mouse/touch steering, ball physics, lives, game-over and restart — and the input harness covers it the same as the snake. Two real bugs fixed along the way: the sokol matrix accumulation missing its per-frame `sgl_defaults()` reset, and game time racing on high-refresh displays without vsync.
- **`clap run --watch` no longer spams browser tabs.** Every save respawned the server and opened another copy of the game; now the original tab live-reloads itself — three restarts, one tab, verified.
- **The game page fits phones.** The fixed 480px canvas overflowed a portrait phone viewport by 46px; it now scales to `min(480px, 92vw)` with input and rendering untouched.
- **First full-suite validation on native Windows: 485/486 green.** Real windows-latest runner, real python 3.11: 486 tests, the single failure being a cold-cache toolchain download expiring a test budget rather than a product defect (fixed in this cycle by scaling windows test timeouts). The workflow is reproducible and in the repo. Along the way the iterations fixed real product bugs: `clap init --adopt` wrote backslashes into clap.toml that are invalid TOML escapes, the console codepage mangled unicode diagnostics, and `clap install` produced binaries Windows could not execute for want of the `.exe` suffix it omitted.
- **Smaller real fixes.** `clap doctor` reports the browser-test capability like every other optional runtime. `clap search` stops truncating mid-word and repeating pin names. Toolchain downloads show live progress instead of minutes of silence. `clap init` reports created files relative to the working directory — the output the landing page always promised.

## 0.121.0

- **Live reload for browser modules.** `clap run --watch` in a wasm-game project now closes the loop completely: save game.c, and the browser tab reloads itself in about a second. The dev server injects a tiny polling script into the HTML it serves and answers a reload token derived from the build artifact; every watch-mode rebuild restarts the server on the same stable port with a new token, the page sees the change and refreshes. Verified in real Chromium by navigation events — edit to reload in ~1.2s.
- **Sound through the same import contract.** The wasm-game template gains `beep(kind)` — one more wasm import, same shape as input: the game decides WHEN (eating, dying, winning), the page decides HOW (two WebAudio oscillator blips, zero audio assets). Verified in Chromium by counting oscillator creations.
- **Touch controls and tap-proof input.** Swipe steering for phones — thirty lines of page glue, zero game logic, because the contract never cared how a key was produced. And every key is now held a beat past its release: input is sampled once per game tick, so a tap shorter than a tick used to vanish — verified failing before, passing after.
- **Persistence completes the contract triad.** `report_score(n)` — the third shape of the browser contract: the game reports the score it computed, the page keeps the best in localStorage and shows it in plain DOM. The canvas belongs to the game, the page chrome to the page. Verified in Chromium: death stores the best length, reload still shows it.
- **`clap dist` ships browser games properly.** A freestanding wasm project used to be cross-compiled to native targets — meaningless for a libc-less module — now it packs the actual ship artifact: `index.html` flat at the zip root next to the wasm, the exact upload format itch.io and static hosts expect, sha256-checksummed like every other archive.
- **Native Windows validation, first-ever full suite run.** The entire pytest suite now runs on real Windows (public-repo runners make it free); the first pass found and fixed real product bugs: `clap init --adopt` wrote backslashes into clap.toml that are invalid TOML escapes, the console codepage mangled unicode diagnostics, and `clap install` produced binaries Windows could not execute without the `.exe` suffix it omitted. The toolchain is now cached across validation runs.
- **Reproducible browser evidence.** `scripts/verify_browser_wasm.py` — the harness that steers the snake in real Chromium and asserts on head positions — ships in the repo, so the gameplay claims are machine-checkable rather than handwritten.
- **VS Code: every template in the quick-pick.** The init quick-pick offered 8 of the 14 templates the CLI has; now all of them, plus a drift-lock test that fails CI if the two ever diverge again.

## 0.120.0

- **The browser is now a compilation target.** `clap init game --template wasm-game` scaffolds a complete browser game whose entire logic — input, rules, rendering — is C compiled to freestanding WebAssembly: a playable snake in about 220 lines of dependency-free C drawing its own framebuffer, paired with thirty lines of JavaScript glue that blits pixels onto a canvas and reports which keys are held. No libc, no WASI, no JavaScript game logic, no bundler, no frameworks. The contract is plain wasm attributes — imports for what the page provides, exports for what it calls — so the same shape extends to sound, persistence, and gamepads one small import at a time. Verified end-to-end in real Chromium: held arrow keys steer the snake exactly as the C rules say (evidence in PLATFORM_VALIDATION).
- **`clap run` knows what running a browser module means.** A freestanding wasm module is not an executable — no WASI, no entrypoint a runtime could call; the page is the runtime. Previously `clap run` in such a project fell through to wasmtime and died inside import resolution with a low-level error. Now it does exactly what you would type next: builds, serves the project on an ephemeral localhost port, and opens the browser — Ctrl+C stops the server. `clap test` on a freestanding project fails honestly with actionable guidance instead of the same raw error, and the wasmtime launcher never claims browser modules.

## 0.119.0

- **Misspelled flags now suggest the right spelling.** `clap build main.c --santiize undefined` used to die with a bare `unrecognized arguments` — a dead end one character away from a real flag. The error now offers the closest match (`did you mean --sanitize?`) scoped to the subcommand you actually invoked: suggestions only come from the flags that command accepts, so a build-only flag is never suggested inside `clap test` output. Garbage input with no close match keeps the plain error — the suggestion appears only when it is genuinely helpful.
- **Missing input files report themselves as missing — before anything else.** Two adjacent dead ends fixed: `clap test missing.cpp` used to fall through with an empty file list and blame the user with `No source files` instead of naming the real problem, and `clap run missing.c` printed a `Checking and building…` progress line before discovering the file did not exist — reading as if the build started and lost files mid-way. Both paths now fail immediately with `source file not found: <name>`, listing every missing file when several are passed.
- **`clap inspect` accepts `--json` as a documented no-op.** Inspect output is machine-readable JSON by design; agents following the repo's own "always pass --json" guidance were rewarded with an unrecognized-argument error for doing the right thing. The flag is now accepted for interface uniformity.
- **VS Code: `CLAP: Doctor` command.** The environment diagnostics — toolchain resolution, cross-run emulators, cache state — are now a palette command in the extension alongside Analyze, ending the last case where reaching for a terminal was the only way to answer "why doesn't my build work".
- Infrastructure: every documented example in the command reference is now execution-verified by a CI harness (`scripts/verify_docs_examples.py` — the harness caught five real docs/CLI contract bugs before it was itself merged, all fixed in this release cycle), and post-release musl sweep evidence is recorded: 80/84 pins compile+execute as fully static binaries on both x86_64 and aarch64, the four exceptions being inherent to windowing/Vulkan in static executables.

## 0.118.0

- **GLFW joins the curated registry — the 82nd pin, and the first with per-platform source sets.** glfw is *the* windowing library for OpenGL/Vulkan development, and it is genuinely multi-file platform code: win32 and X11 backends are disjoint translation units, so the pin model learned `platform:` prefixes in `sources` (mirroring the long-standing syntax of `defines` and `links`) — `windows:src/win32_window.c` compiles only when the target platform matches. Verified before pinning at the strictest standard the registry has: the full sweep re-run — 82/82 pins compile+execute natively, 80/80 portable pins green through the windows-wine sweep, and the contract binary prints the real version string (`glfw 3.4.0 Win32 WGL` — the Windows binary reporting its actual backend, executed under wine).
- **New template: `clap init <name> --template imgui-app` — the canonical Dear ImGui desktop app in one command.** imgui has been a pin since 0.116.0, but wiring it into a windowed app by hand means reverse-engineering the glfw+OpenGL3 backend plumbing. One command now scaffolds a working tool window — demo widgets, color edit, fps counter — with the full stack (glfw windowing, imgui core, both official backends) compiling from vendored source as part of the project. Verified end-to-end: the Windows PE binary runs its render loop under wine. Scaffolding it surfaced two genuine schema defects no test had caught — the validator rejected `archive_root`/`hint`, keys `clap add` itself writes, and the loader dropped them on round-trip; both fixed with regression tests.
- **New template: `clap init <name> --template opengl-app` — a shader triangle with no loader library.** Most minimal OpenGL examples secretly require glad/glew/gl3w — one more dependency before the first triangle. This template needs none: core-profile entry points load through `glfwGetProcAddress` (exactly what glfw is for), with the GL types and the three 1.1-era entry points declared manually — load-bearing, not stylistic, because Mesa's gl.h declares the modern functions too and would collide. Both windowed binaries verified rendering under xvfb, native and wine.
- **Zero-setup Vulkan: `volk` + `vulkan-headers` pins, and pin companions.** volk — the standard Vulkan meta-loader — resolves the driver *at runtime* via dlopen/LoadLibrary: no Vulkan SDK install, no link-time libvulkan, exactly clap's zero-setup shape. Because volk cannot compile without the Khronos headers, curated pins may now declare `requires = [...]`: `clap add volk` writes vulkan-headers in the same atomic edit — a project never exists with volk pinned but uncompilable. Execution-level evidence on both targets: the contract binary initializes the real Vulkan driver natively and as a PE32+ under wine. Closes the Vulkan half of #868 (OpenGL was the glfw pin).
- **`--analyze` no longer analyzes vendored dependency sources.** Findings in pinned code cannot be fixed, only upgraded — the analyzer now skips `vendor/` exactly like compilers skip system headers. On dependency-heavy projects (an imgui-app scaffold compiles 30+ vendored units) this removes most of the analysis time *and* all of the noise: the imgui scaffold went from 20 un-actionable findings to a clean signal. Verified both directions: a null dereference planted in vendor/ is silent, the same bug in main.c still fails the analysis.
- **`clap test` now has a wall-clock timeout — hanging tests fail loudly instead of hanging CI forever.** A test binary that infinite-loops or blocks previously gave no verdict at all: the process just never exited, discovered when the CI job hit its own timeout with zero diagnostics. Every direct test binary now runs under a 300-second default budget (`--timeout N` per invocation, `CLAP_TEST_TIMEOUT` environment-wide, `--timeout 0` disables), enforced tree-wide so tests running under the qemu/wine cross launchers cannot escape as grandchildren — `subprocess.run`'s own timeout would only kill the direct child. JSON reports `run.timed_out` with the actionable error; `clap run` accepts the same flag with no default limit, since interactive programs legitimately run until quit.
- **VS Code: `CLAP: Analyze` command.** The deep static analysis that shipped in 0.117.0 is now a first-class palette command in the extension — findings land as editor squiggles through the existing compiler-diagnostics pipeline with zero new parsing, exactly as the format was designed for.
- **The generated `.gitignore` covers cross-compilation artifacts.** Projects scaffolded before this release accumulated `myapp-windows-x86_64.exe` and friends as untracked noise; new scaffolds ignore the per-target artifact names, `*.exe`, `*.pdb`, and `*.wasm`.
- **Russian documentation completes the user-facing set**: the Troubleshooting reference (the page read *while stuck*) and the Library recipes cookbook — 380 lines of faithful translation including the honest evaluated-and-rejected registry list.
- Infrastructure: CI pytest parallelism capped at 2 workers (oversubscribed xdist was starving network-heavy tests past their timeouts — the systematic 300s doctest failures), the macOS validation workflow parallelized at the proven-safe worker count, second green full-suite dispatch recorded.

## 0.117.0

- **New: `clap build --analyze` runs the deep static analyzer instead of building.** Compiler warnings end where real bugs begin — a null dereference reachable only on one path, use of an uninitialized variable, a dead store that hides a logic error. `--analyze` drives the serious machinery that already ships inside the toolchains clap resolves: the clang static analyzer for zig/clang (`--analyze`), GCC's `-fanalyzer`, MSVC's `/analyze` — zero extra installs, same zero-setup promise. Findings arrive as ordinary diagnostics with the checker name attached (`core.NullDereference`, `-Wanalyzer-null-dereference`), so the JSON contract carries them as structured objects — file, line, column, checker, message — under a new additive `analysis` key; a CI gate never has to regex raw text. The feature needed real driver surgery behind the scenes: zig mis-pipelines `--analyze` (it treats the analyzer report as an object file and the link always fails), so clap filters the noise and recomputes the verdict from the actual analysis output; zig's compilation cache does not replay analyzer warnings on cache hits, so each run uses a throwaway cache directory — repeated runs of the same buggy file must produce the same findings, and now they do. Six regression tests cover null dereference detection, clean-code passes, multi-segment checker ids, idempotence across runs, compile-error passthrough, and tolerance of ordinary warnings.
- **Dear ImGui joins the curated registry — the 81st pin, and the most-requested shape of UI library.** imgui is the immediate-mode UI the tools and game audience reaches for first, and it is real multi-file C++: the core sources compile from the pinned upstream archive with zero user flags. Verified before pinning exactly like raylib was: the contract program creates a context, renders two frames (the first frame emits no geometry — the contract knows why and renders the second), and asserts the draw data is real — compiled, linked and executed natively, plus the full windows-wine sweep: 79/79 portable pins execute green.
- **`--target` accepts the documented profile names.** The flag is documented as taking a raw triple, but the only target names users ever learn are the profile names — every guide says `windows-x86_64`. Passing one reached zig verbatim and died with `error: unknown architecture: 'windows'`, a message pointing nowhere near the mistake. Profile spellings are never valid triples, so accepting them is unambiguous — verified end-to-end: `clap run main.c --target windows-x86_64` cross-compiles a real PE32+ and executes it through the wine transparency.

## 0.116.0

- **The raylib game template is now playable out of the box.** `clap init <name> --template raylib-game` previously scaffolded a bouncing ball — a screensaver that demonstrated the render loop but not input, and input is what a game template exists to teach. The scaffold is now a complete paddle game: arrows or A/D move the paddle, hit position steers the bounce, misses cost lives, enter restarts. Verified before release exactly like every template claim: the scaffolded project compiles all of raylib from source and links, the windowed loop survives the full observation window under xvfb, the cross-build produces a real PE32+ Windows executable, and the game tutorial's tune-the-physics exercise compiles and runs as written. Both game tutorials (EN/RU) now teach tuning a working game's physics as the first lesson — a smaller step from a running game than adding input to a bouncing ball.

## 0.115.0

- **The default ninja build path now streams per-edge progress live.** 0.114.0's per-file progress covered only the threadpool fallback — but ninja is what real builds use, so a raylib-sized first build still sat behind a bare heartbeat exactly where it mattered. Human-mode builds now print each edge as ninja starts it (`compiling rcore.c`, `linking game`) with ninja's own `[x/y]` counters, ending at the link edge. JSON mode is byte-identical to before: the streaming reader drains stdout on a thread and captures every line verbatim for diagnostics, so machine consumers see no difference.
- **Native PowerShell completion.** The Windows-first audience had no completion at all — bash, zsh and fish only. `clap completion powershell` emits a native `Register-ArgumentCompleter` script generated from the same argparse metadata as the POSIX shells, so it cannot drift when the CLI surface changes, and it completes registry pin names the same way: `clap add sq<TAB>` completes `sqlite`. Install is one line — `clap completion powershell >> $PROFILE` — verified against real PowerShell 7.4.6 before release.

## 0.114.0

- **Multi-TU builds and `--check` runs now report per-file compile progress.** A raylib-sized dependency compiles for minutes, and the generic heartbeat could not distinguish progress from a hang — now each translation unit reports as it finishes (`[3/9] rcore.c` on stderr), in completion order under parallel compilation with ordered counters. Human mode only; JSON output stays machine-clean. Covers both the threadpool compile path and `clap build --check`.

## 0.113.0

- **New template: `clap init <name> --template raylib-game` scaffolds a windowed raylib game in one command.** raylib is the library the game-template audience actually starts with, and the scaffold carries the full pin — all eight translation units, extra_includes, per-platform defines and links — so `clap sync && clap run` compiles the entire library from source and opens a bouncing-ball window with zero flags. Verified end-to-end before release: the scaffolded project builds native and cross-compiles to a real Windows executable, and both binaries run their windowed render loops for the full observation window — native under xvfb, the PE under wine (evidence in PLATFORM_VALIDATION). The generated CI is honest exactly like the sokol game template's: no macOS in the matrix, and the ubuntu step installs the X11/GL/ALSA dev packages including the extension headers raylib's glfw requires.
- **The honest comparison now exists in Russian** — the page that answers "why not gcc / CMake / Meson / xmake" was English-only while the publication drafts target the habr audience.

## 0.112.0

- **raylib joins the curated registry — the eightieth pin, and the largest proof the registry model carries.** raylib 5.5 is the beginner-friendly game library the game-template audience actually asks for, and it is not a single header: eight translation units including the glfw-in-one-file wrapper compile from source through `clap add raylib` with zero user flags. Verified end-to-end before pinning: native `clap run` executes raylib math and text routines through the real compiled objects; the x86_64-windows-gnu cross produces a real PE32+ that executes under wine with the same output; the registry contract passes compiled+executed on both targets because the link step forces resolution of every windowing symbol. Honest boundaries are in the pin description: Linux needs the X11/GL dev packages plus the extension headers (libxrandr/libxinerama/libxcursor/libxi), musl static linking is impossible for the same reason as sokol, and macOS is excluded because its frameworks are Apple SDK territory.
- **New dependency key `extra_includes`** — raylib needs both `src` (raylib.h) and `src/external/glfw/include` (glfw3.h) on the include path, and dependencies previously allowed exactly one include root. The key flows through clap.toml validation, `clap add` serialization, scaffold rendering, the editors' JSON schema, and build include resolution. The schema/parser drift lock caught the schema side before release — the test exists for exactly that.

## 0.111.0

- **New template: `clap init <name> --template game` scaffolds a real windowed sokol app.** The first external feature request asked for sokol — the pin shipped in 0.110.0, but a pin alone still left the user to reverse-engineer the SOKOL_IMPL wiring, backend selection and system library links. One command now produces a working graphics application: sokol_app opens the window, sokol_gfx renders an animated clear loop, and the clap.toml already carries the full pin — `clap sync && clap run` and a window appears. Verified end-to-end before release: the scaffolded project builds native and cross-compiles to a Windows executable with zero additional setup, and both binaries run their windowed frame loops — GL natively, D3D11 through wine — evidence in PLATFORM_VALIDATION. The generated `--ci` workflow is honest about the pin's platform coverage: the matrix drops macOS (the Metal backend needs the Apple SDK zig cannot carry) and installs the X11/GL/ALSA dev packages on Linux, because shipping out-of-the-box-failing CI is exactly the class of bug this project exists to eliminate.
- **The scaffold pin renderer now carries the full pin payload.** `_curated_pin_block` copied only file_path/archive_root/hint — any pin whose essence is its defines and system library links (sokol being exactly that) could not have been scaffolded correctly. The renderer now mirrors what `clap add` writes: sources, defines, links, platforms and include all travel into the scaffolded clap.toml, generated from the registry itself so scaffolding can never drift from the pin.

## 0.110.0

- **sokol joins the curated registry — the 79th pin, and the first external feature request.** sokol's single-file headers are exactly what the registry exists for: cross-platform graphics, windowing, audio and timing in plain C, commit-pinned, zero manual flags. Verification before pinning established the honest platform shape: Windows cross-compiles are genuinely zero-setup — zig's bundled mingw headers and import libraries cover the win32/d3d11 surface, and a sokol_app+sokol_gfx program compiles, links, and executes through wine with nothing installed beyond clap itself. Linux native works through zig's native mode but needs the usual X11/GL/ALSA dev packages, which the pin description states rather than implies. macOS is excluded honestly — the Metal backend needs the Apple SDK zig does not ship. The pin selects the correct backend per platform and links system libraries automatically; the user writes `SOKOL_IMPL` in one translation unit and nothing else.
- **The registry contract harness gains a `preamble` key** for raw lines before the include — contracts needing multiple defines or a specific include order (sokol requires `SOKOL_IMPL` before every header) were impossible to express before.

## 0.109.0

- **Fixed: `clap test` no longer reports success when a cmake project registers zero tests.** ctest exits 0 when nothing is registered, so clap inherited a vacuous green — "tests passed" for a run that executed nothing, verified against the real Catch2 default build where ctest counts zero cases. Silent false confidence in test results is the exact failure class this project exists to eliminate. clap now passes `--no-tests=error` to ctest, so a zero-test run fails loudly and the user learns their registration is missing instead of trusting a green light that executed nothing. Found by probing clap against real-world cmake projects rather than synthetic fixtures — the same probe series that validated fmtlib and Catch2 building end-to-end.
- **`--cmake-arg` help now documents the equals form for dash-leading values.** `--cmake-arg -DFOO=ON` fails with argparse's confusing "expected one argument" — argparse treats the dash-leading value as another flag, and the cmake define shape is the single most common value users pass. The help text on all three commands now shows `--cmake-arg=-DFOO=ON` instead of leaving the workaround to be discovered by failure.

## 0.108.0

- **Fixed: wine's own diagnostics no longer pollute program output in cross-run.** wine writes its internal chatter — RPC faults, missing-gecko notices — to the same stderr the program uses, so a `clap run` through wine showed wine's noise interleaved with the program's output and read as breakage in the user's own binary. The launcher now sets `WINEDEBUG=-all` for the child process: wine's diagnostic channels are silenced while the program's own stderr passes through untouched. Found the way most of this project's real bugs are found — recording the proof demo for the feature and watching what the terminal actually showed.
- **New proof demos on the site: Windows cross-run and sanitizers.** The winecross demo shows the full arc in one terminal — `uname` says Linux, one `clap run` compiles a Windows PE and executes it through wine, `file(1)` proves the PE32+ artifact. The sanitize demo shows the contrast that makes sanitizers matter: a release build prints silently-corrupted garbage from an off-by-one, and the same binary under `--sanitize undefined` panics with the index, the type, and the exact source line. Both honest about their boundaries — the sanitize demo uses `--release` because zig debug builds already trap UB by default.

## 0.107.0

- **Debug builds no longer abort inside idiomatic library C.** zig cc enables UB sanitizer traps in unoptimized builds unlike every other toolchain, and the null-member-access trap fired on the intrusive-list `container_of` idiom universal in systems C — quickjs's eval roundtrip aborted under debug musl builds on both architectures, the one failure execution-verification found in the musl sweeps. A genuine NULL dereference faults deterministically at the hardware level anyway, so the trap added no signal while breaking correct-in-practice library code the user did not write. zig builds now disable it alongside the pointer-overflow trap clap already disabled, quickjs passes debug-musl on both architectures — the musl sweeps are a perfect 78/78 executed — and the pin's former caveat is removed as obsolete.
- **`clap test` accepts `--sanitize`.** Running tests under instrumentation is the primary sanitizer use case, yet the flag existed only on build/run — the resolution logic always read it generically; the parser simply never exposed it, the same gap shape `--profile` once had. Verified both directions: a division by zero in a test traps and fails the suite under `--sanitize undefined`; clean tests pass with the same flag.

## 0.106.0

- **Windows PE binaries execute transparently through wine in `clap run` and `clap test`.** The cross-run matrix had one empty cell: qemu-user covers foreign Linux architectures, wasmtime covers wasm — but Windows artifacts hit the honest refusal even on machines where wine could smoke-test them. With wine64 installed, the exact PE artifact a Windows user receives — linked against the real mingw runtime — runs in the same command that builds it. The evidence value is presented honestly everywhere the feature surfaces, because wine is API emulation rather than real Windows: the doctor cross-run line reads `(API emulation, smoke-test only)`, the install hint names wine64 as a smoke test rather than a validation substitute, and the cross-compilation guide spells out what a passing wine run does and does not prove. Without wine the honest refusal stands unchanged.

## 0.105.0

- **Registry verification now executes contracts instead of only compiling them — across every target family this project supports.** A green sweep used to mean "the library's API links"; contracts always encoded correctness in their exit codes, but nothing ran them. The harness now executes whatever the host can run: native directly, wasm through wasmtime, x86_64-musl natively (static ELF on the same architecture), aarch64-musl through qemu-user, and x86_64-windows-gnu under wine — API emulation, but the exact PE artifact a Windows user receives, linked against the real mingw runtime. First full runs: native 78/78 executed, wasm 60/62 executed, musl 77/78 executed identically on both architectures, windows 76/76 executed. Evidence and per-target caveats in PLATFORM_VALIDATION.
- **Execution-verification immediately caught three contracts that could never have passed** — invisible to compile-verify for months: tinyxml2 was fed malformed XML, stb-c-lexer hung forever on a documented end-pointer contract, and cwalk asserted POSIX forward slashes where the library correctly emits Windows backslashes by design. All three fixed and now passing executed on their targets.
- **tinydir is honestly annotated as not wasm-compatible.** It compiles fine for wasm32-wasi, but its core directory iteration fails at runtime under WASI readdir semantics — exactly the failure class execution-verification exists to catch. `clap build --profile wasm` now fails fast with the reason instead of producing a broken binary; `clap search --platform wasm` reports 61 pins.
- **quickjs carries a documented musl-debug caveat**: zig's debug-mode safety instrumentation aborts on quickjs's intrusive-list idiom under musl targets (both architectures, same root cause). Release builds are verified working — use `--release` for static musl binaries embedding quickjs, the natural choice for distribution anyway.
- **Fixed: the benchmark harness crashed whenever the caller had PYTHONPATH set** — the common case for anyone benchmarking a source checkout.
- **Project-shaped examples now ship .gitignore files** covering vendored deps, build directories, and the binaries clap writes beside the project, so building an example in place no longer dirties the tree.


## 0.104.0

- **`clap search --platform <name>` answers "which libraries can my target use" in one command.** The sweep-derived platform annotations were enforced at build time; now they are queryable at search time. `--platform wasm` lists exactly the sixty-two pins the sweep proved compatible — the regression test locks the count to the evidence — and the header names the filter, because a bare count would read as the whole registry.
- **Fixed: transparent wasm execution denied programs their own files.** WASI's default sandbox allows no filesystem access at all, so a freshly built program reading its own data files — the normal thing a devtool user runs — failed with an error invisible in the source. The jsontool example demonstrated it live: correct build, correct execution, "cannot read sample.json". The wasmtime launcher now preopens the working directory, matching what native execution already means; jsontool parses real JSON inside wasm through the transparent path, and the greatest test scaffold passes `clap test --profile wasm` — a complete test-driven loop executing in wasmtime.
- **Evidence: macOS cross-compile verified for nearly the whole registry.** The platform annotations claimed macOS support without a sweep behind them. The x86_64-macos sweep compile-verifies 76/78 pins; the two failures are vendor-SDK boundaries (CoreAudio frameworks are not redistributable, cfmakeraw is absent from zig's bundled macOS libc), not pin defects — recorded with exactly that distinction in PLATFORM_VALIDATION.

## 0.103.0

- **The registry knows its wasm boundaries, and says so before you build.** The wasm32-wasi compatibility sweep (62/78 pins compile-verify, evidence in PLATFORM_VALIDATION) now lives in the pins themselves: the fourteen libraries that cannot build for wasm — missing signals, threads, or C++ exception runtime in WASI — declare their platforms, so `clap build --profile wasm` fails fast with the honest reason instead of a compile error deep inside the library. The platform mapper returned "unknown" for wasm targets, so the refusal used to name nothing; it names wasm now. The registry catalog renders the annotations on both languages — compatibility is visible before anyone types a command. Execution evidence closed the loop for the compatible set: cjson and sqlite both ran real work inside wasmtime-executed modules through transparent `clap run --profile wasm`.

## 0.102.0

- **WebAssembly is a first-class target, not an accident.** The landing promised wasm for months while nothing implemented, named, tested, or documented it — zig's generic passthrough happened to produce valid modules, which is luck rather than a feature. `--profile wasm` targets wasm32-wasi with `.wasm` artifact naming, and the evidence goes past compilation: a module computing a checksum at runtime was built through the profile and executed in wasmtime, stdout reading back the value only a running module produces (PLATFORM_VALIDATION).
- **`clap run` and `clap test` execute wasm modules transparently through wasmtime**, the same contract qemu-user provides for foreign Linux architectures. Two compounding defects made this impossible before: wasm32 fell through the host-match check to True, so the module was exec'd as a native binary; and the foreign-target launcher only knew qemu. `clap doctor` reports wasmtime availability on the cross-run lines, and the failure hint names the runtime instead of dead-ending.
- **`clap test` accepts `--profile`** like build, run, dist, and install — cross-testing no longer requires knowing the raw target triple. The resolution logic already read the value generically; the parser simply never exposed it.
- **Fixed: `clap test` invoked from outside the project directory missed the project's support sources** — they were discovered relative to the working directory instead of the test file's project.
- **Fixed: `clap run .` in a configured project tree-expanded everything under the directory into the link**, dragging tests/ in and failing with duplicate main(). Configured project sources now win over blind expansion.

## 0.101.0

- **Fixed: tests could not use compiled dependencies at all.** Test binaries linked project support sources but silently dropped the dependency translation units, so any project whose library code lives in a compiled pin — cjson, sqlite, yaml, most of the registry — failed to link its tests. The header-only test frameworks (doctest, greatest) masked the hole completely. Dependency sources now join the test link with the same main()-exclusion project sources get, and a regression test builds a real cjson-backed test end to end.
- **Fixed: `clap init --adopt` found no sources in any project under a directory named examples/, tests/, docs/, or build/.** The skip filter matched absolute path parts instead of project-relative ones, so `~/examples/myproject` was unadoptable no matter what it contained.
- **Fixed: the generated doctest CI failed on its first run for every user.** `clap init --template doctest --ci` wrote a workflow running `clap run test_math.cpp`, but the template puts the test in `tests/` — the generated pipeline was broken out of the box. It now matches the greatest shape: `clap sync && clap test`. All three defects were caught by the demo recordings failing end to end, which is what the recordings are for.
- **The registry reaches seventy-eight pins.** `argparse-c` — cofyc/argparse — fills the C-side argument-parsing gap: Windows has no getopt, and the existing argparse pin is the modern C++ one. The semantic contract parses real boolean/integer/string options and verifies all three values; the pin is commit-pinned and verified natively, cross to Windows, and on musl.
- **New example: jsontool** — a real CLI utility composing three pins (argparse-c for the command line, cjson for the document, tests linking both dependency sources). Building it is what surfaced the adopt and test-linking defects.
- **Every demo re-recorded in true color.** All thirty-six proof-page recordings now render through the RGB-direct pipeline — saturated terminal colors survive instead of collapsing to grayscale — and posters are the true final frames. The search demo matches the live 78-pin registry. Platform validation recorded: native 78/78, Windows 76/76 plus two honest POSIX skips.


## 0.100.0

- **Compiler errors are colorized at presentation time.** ninja always pipes compiler output, so clang/gcc never detect a terminal — and zig cc strips color even when forced — which meant diagnostics arrived monochrome as a structural accident rather than a choice. clap now colorizes at print time: bold file:line:column locations, red errors, yellow warnings, cyan notes, green caret lines. Active only on a real terminal with NO_COLOR unset; piped output and JSON mode remain byte-exact. This is the piece the "errors you can actually read" claim was missing.
- **Shell completions now offer registry pin names** for `add`, `search`, `remove`, and `update` — in generated bash, zsh, and fish scripts alike, covered by the first test the completion surface ever had.
- **Fixed: the doctest example pinned the test framework into production dependencies** — the exact mistake dev-dependencies exist to prevent. Templates and tutorial were corrected in the dev-scope wave but examples/ was missed; the example now pins dev-scoped and its README explains why.
- **The demo pipeline renders true color.** Recordings are now rendered to mp4 directly from RGB frames instead of converting quantized GIFs — saturated ANSI colors survive instead of collapsing to gray — and the renderer no longer drops the background of space-only cells, so bar-style terminal UI actually appears. The termui demo (a full-screen termbox2 UI animating itself in true color) joins the proof page, and every tutorial section embeds its matching recording.
- **Fixed: not a single video ever played on the deployed documentation site.** The lazy-video loader copied root-absolute data-src paths verbatim, but data-src is a custom attribute the site generator never rewrites with the project base path — every recording 404'd since the site exists; only posters rendered. The theme now resolves video sources against the deployment base. All thirty-eight recordings play.


## 0.99.0

- **The registry reaches seventy-seven pins — markdown and terminal UI arrive.** `md4c` is the first markdown library in the registry: the fast CommonMark-compliant parser behind editors and static-site tooling, verified parsing a real document through its callback API on all three targets, zero defines. `termbox2` closes the terminal-UI gap — full-screen TUI in one header — with the strongest verification contract in the registry: instead of the compile-only ceiling interactive libraries usually get, the test allocates a real pseudo-terminal in-process, initializes the library on it, renders a probe string, and reads the emitted byte stream back — the entire rendering pipeline exercised headlessly. termbox2 is POSIX-only by design and says so through its platforms key, joining linenoise as the registry's second honest exclusion.
- **The landing page was rebuilt for humans.** It had grown into a wall of thirteen terminal videos and registry-internal jargon; a first-time visitor could not tell what the project is. The rewritten landing answers three questions in plain language — what problem it solves, what you get, how to try it in sixty seconds — with exactly one video (the cold-start). All thirty-seven feature recordings moved to a dedicated proof page organized into seven themed groups, most of them surfaced for the first time. The Russian landing, which had drifted to half the content, is a full mirror again.

## 0.98.0

- **The registry reaches seventy-five pins.** `spdlog` — the standard fast C++ logging library — joins `logc` (its C counterpart): header-only by default in modern releases, so the pin carries zero defines and users write zero flags. Verified through the real API on native, musl, and Windows cross-compile; the registry contract exercises level filtering semantically (after `set_level(warn)`, info is filtered while err passes) rather than compile-only linkage.
- **Fixed: README images rendered broken on the PyPI project page.** PyPI renders the long description verbatim, and every embedded image — the icon plus both demo GIFs — used a repository-relative path, so the most-visited project page after the GitHub landing showed broken media. All image references are now absolute URLs, and a regression test rejects relative image references in either README so it cannot silently return.

## 0.97.0

- **The registry reaches seventy-four pins — with two embeddable language runtimes.** `lua` joins `quickjs`: the classic embeddable scripting runtime with the full standard library, verified executing real Lua in-process on all three targets. The pin enumerates the 32 runtime sources explicitly because globbing would link the interpreter's own mains into every user binary.
- **`libyaml` — the reference YAML parser.** YAML was the largest uncovered format in the registry. The pin carries the version macros upstream generates with autotools, so users write zero flags; verified parsing a real document natively, on musl, and cross-compiled for Windows.
- **Fixed: dependency values with quotes or backslashes wrote invalid TOML.** String-valued defines (like libyaml's `YAML_VERSION_STRING`) exposed that the clap.toml writer never escaped embedded quotes — the written config was unparseable. The writer now serializes through a proper TOML basic-string escaper. Caught by the registry verifier before it ever shipped — the gate working as designed.

## 0.96.2

- **Dependency scope is visible without `--json`.** `clap deps` printed identical lines for production and dev dependencies — you could not tell whether doctest would reach your production binary in the default output. Dev-scoped entries now carry a `[dev]` annotation.
- **The registry reaches seventy-two pins.** `wyhash` — the fastest non-cryptographic hash in one header, with the `wyrand` deterministic PRNG inside: the registry's first pseudo-random generator, verified live on all three targets (hash of the empty string plus bit-identical PRNG sequences from identical seeds).

## 0.96.1

- **The test templates now scaffold the correct dependency scope.** `clap init --template greatest` pinned its test framework into production `[dependencies]` — vendored, include-pathed and compiled into shipping binaries, the exact mistake dev-dependencies exist to prevent. Both test templates now emit `[dev-dependencies]`, and the doctest template additionally moved to the modern shape: a real `main.cpp` plus `tests/` discovered by bare `clap test`, replacing the bootstrap-era layout where the test file was the main artifact. The emitted pins are generated from the curated registry at runtime, so scaffolds can never drift from what `clap add` would write.
- **`clap add` nudges test frameworks toward `--dev`.** Adding a testing-category pin without `--dev` prints a one-line note that dev-dependencies keep it out of production builds — the feature is no longer invisible unless you already knew it existed.
- **Full-registry sweep evidence at seventy-one pins** is recorded in `docs/PLATFORM_VALIDATION.md`: 71/71 native with live semantic contracts, 70/70 Windows cross-compile with the one honest linenoise skip.

## 0.96.0

- **`[dev-dependencies]` — test-only libraries never reach production binaries.** The missing half of the dependency model: `clap add doctest` used to pin test harnesses into `[dependencies]` — vendored, include-pathed, and compiled into production artifacts like any shipping library. The dev table has identical shape and rules, but the scope contract is ironclad: production builds see only `[dependencies]` — a production source including a dev-dependency header fails to compile — while test builds see both tables. `clap add --dev` pins into the dev table in one command, `clap sync` vendors both, `clap deps` reports scope per entry, `clap remove` finds either table, `clap update` rewrites pins in the table they live in, and declaring the same name in both tables is a configuration error. Proven end-to-end in both directions and locked by regression tests.
- **The registry reaches seventy-one pins.** `fast-obj` — the fast Wavefront OBJ loader in one header; the contract writes a real cube OBJ and reads it back (five positions, two faces) on all three targets.

## 0.95.0

- **The registry reaches seventy curated pins.** New since 0.94.0:
  - `par-shapes` — procedural mesh generation in one header; the contract proves a subdivided sphere carries exactly 642 points, 1280 triangles, and unit-length normals
  - `tomlplusplus` — the standard TOML parser for C++17, header-only, verified through a real document parse on all three targets (tomlc99 covers C; this is the C++ answer)
- **New demo on the site** — `clap search` discovering the registry, one word adding what it found, and the parse answering `search-found=42`, recorded against the released 0.94.0.
- **The microui rejection is documented with its root cause** — the command arena is misaligned by construction, so zig's debug build traps it correctly; a pin whose hello-world crashes in the default profile is no pin at all.

## 0.94.0

- **`clap search` — discover the registry without leaving the terminal.** Sixty-eight curated pins existed behind `clap add <name>`, but nothing surfaced them in the CLI. `clap search` lists the registry grouped by category with one-line descriptions, filters by name/description/category substring, honestly annotates platform-restricted pins, exits non-zero on a miss with the owner/repo fallback pointed out, and speaks `--json` like everything else. Bare `clap add` now shares the same renderer instead of its own wall-of-text duplicate.
- **The registry reaches sixty-eight pins.** `handmademath` — the standard game-math library for C++, verified by a dot product computing exactly 32 and a translation matrix moving the origin to (1, 2, 3) on all three targets.
- **The include hint for `clap add fmt` is fixed** — it suggested `<fmt/fmt-c.h>`, the experimental C API, purely because fmt-c.h sorts before format.h. Pins may now declare their canonical header explicitly; the declaration wins only when the file genuinely exists in the vendored tree, otherwise the heuristic takes over. Caught live by the 0.93.0 sterile verification.

## 0.93.0

- **Every curated pin now proves its semantics, not just its compilation.** Gap analysis found pins whose verification compiled a trivial main and nothing more — including sqlite. Nineteen contracts were written or upgraded: sqlite now round-trips real SQL in memory, qoi round-trips pixels bit-identically, stb-image decodes an embedded PNG to exact pixel values, dr-wav parses a hand-crafted RIFF stream, and every other contract exercises the real API. The pins where compile-plus-link is the honest ceiling — the ones needing compressed media, font files, or a GPU — are documented as exactly that.
- **The registry reaches sixty-seven pins.** New since 0.92.0:
  - `fmt` — the standard modern C++ formatting library, header-only with the `FMT_HEADER_ONLY` define carried by the pin itself
  - `flecs` — the fast entity component system; the pin links `dbghelp` and `ws2_32` on Windows by itself
  - `cute-c2` — 2D collision detection in one header
- **The verifier learned realistic usage contracts** — a `preincludes` key tests headers the way users actually include them.
- **Full-registry sweep with semantics included: 65/65 native, 64/64 for Windows** — recorded in the platform validation log.

## 0.92.0

- **The registry reaches sixty-four curated pins.** New since 0.91.0:
  - `yyjson` — the fastest JSON library for C, read-path verified natively, cross-compiled for Windows, and against musl
  - `base64` (b64.c) — encode/decode verified through the `NDI=` test vector on all three targets; the pin honestly documents that the header needs standard includes first
  - `cwalk` — portable path manipulation, verified by collapsing a real `..` segment and splitting a basename
- **The pin registry is now a browsable catalog** — every pin grouped by category with its honest description on the documentation site, generated from the registry itself with a drift test that makes a stale page impossible.
- **The verifier learned realistic usage contracts** — a new `preincludes` key tests headers the way users actually include them, and `inih` gained the parsing-semantics contract it never had.
- **New demo on the site** — `cpp-httplib` server and client round-tripping in one process, recorded against the released build.

## 0.91.0

- **Version reporting is fixed and test-locked.** The `__version__` constant drifted from the package metadata in the 0.89.0/0.90.0 bumps, so those wheels report `clap 0.88.0` — cosmetic, but wrong. Both files now move in one commit and the consistency test gates it.
- **`tinyxml2` joins the registry (61 pins)** — the standard small XML parser for C++, filling the XML gap in serialization. Verified natively, cross-compiled for Windows, and against musl.
- **README images repaired** — the VitePress migration moved the demo media; the repository front page renders again.

## 0.90.0

- **The registry reaches sixty curated pins.** New since 0.89.0:
  - `cpp-httplib` — the most-used C++ HTTP library: server and client in one header, verified by a real in-process round-trip, cross-compiled for Windows with the `ws2_32` link handled by the pin
  - `optparse` — getopt-style option parsing with long options in one header
  - `whereami` — portable discovery of the running executable's path
  - `tinydir` — portable directory reading, dirent and Win32 behind one API
- **Release sdists are now reproducible** — the pipeline normalizes tar member metadata after build, so a rerun or rebuild produces byte-identical artifacts and the GitHub/PyPI consistency gate can never again fail on a false positive. Root-caused on 0.89.0, fixed for every release after it.
- **The library recipes document the evaluated-and-rejected candidates** — ubench, tinycthread, miniz 3.x and the deprecated stb entries, each with the upstream root cause and the condition under which the pin becomes possible.

## 0.89.0

- **The documentation site is rebuilt on VitePress** — [bratan-corp.github.io/clap](https://bratan-corp.github.io/clap/) now has real navigation (grouped sidebar, full-text search, syntax highlighting, page outlines) instead of bare Jekyll pages, in both languages. Dead links now fail the deploy instead of shipping: the checker immediately caught six repo-relative links that never resolved and one demo poster that never existed.
- **Two new curated pins, the registry reaches 56:**
  - `tomlc99` — TOML parsing in C, the format clap itself is configured in
  - `tinyobjloader` — Wavefront OBJ loading in C++
- **Include hints prefer exact stem matches** — `clap add quickjs` no longer suggests `<quickjs-atom.h>` over `<quickjs.h>`; substring matches used to win purely by alphabetical order.
- Sweep evidence stands at 53/53 portable pins compile-verified for `x86_64-windows`, with aarch64-linux runtime-proven through qemu.

## 0.88.0

- **zig no longer traps pointer-overflow in C debug builds.** Real-world libraries do sizing passes with NULL+offset arithmetic that is never dereferenced — utf8proc's two-pass normalization is the canonical example — and no other toolchain traps it. `-fno-sanitize=pointer-overflow` joins `-fwrapv` in the zig base command, same reasoning: a zero-setup build aborting inside correct-in-practice library code the user did not write is not a feature.
- **Five new curated pins, the registry reaches 54:**
  - `xxhash` — extremely fast hashing, verified against the published test vector
  - `lz4` — block compression plus the high-compression variant
  - `zstd` — one-shot Zstandard over the globbed library tree, asm disabled with the documented switch so the pin stays portable to every target
  - `utf8proc` — Unicode normalization and case mapping, NFC output verified byte-exact
  - `quickjs` — the crown jewel: a full embeddable JavaScript engine (ES2023) in five translation units, verified by evaluating arithmetic through a real runtime — natively and cross-compiled for Windows
- **zip-smoke harness fix** — the smoke invoked `smoke.exe` but the scaffolded binary is `hello.exe`; everything before that line passed on real Windows. The gate is accurate from this release on.

## 0.87.0

- **Dependencies can declare the platforms they build for.** `platforms = ["linux", "macos"]` makes a build targeting anything else fail before compiling — `dependency 'linenoise' supports only linux, macos — it cannot build for windows` — instead of dying deep inside system headers. The linenoise pin is the first user: POSIX terminals only, and now it says so. `clap add` writes the key through; the schema validates entries.
- **Full-registry Windows cross-compile sweep: 48/48.** `verify_registry.py` learned `CLAP_REGISTRY_TARGET` — every pin's contract now cross-compiles for a named target in one command. The sweep caught two real defects, both fixed in this release: mbedtls needs `bcrypt` on Windows (its entropy comes from `BCryptGenRandom`, the pin now links it alongside ws2_32), and linenoise needed the platforms declaration above. The final sweep is clean: 48 of 48 portable pins compile-verify for `x86_64-windows`, linenoise skips honestly, and the numbers are recorded in PLATFORM_VALIDATION.md. The registry verifier skips platform-excluded pins instead of reporting fake failures.
- **aarch64-linux is runtime-proven.** `clap run --target aarch64-linux` executes the cross-built binary transparently through qemu-user — program output actually printed on the host, not just compile/link validation.
- **`clap add sokol-time` — cross-platform monotonic timing, 49th curated pin.** Single header, `SOKOL_IMPL` contract verified end-to-end.

## 0.86.0

- **Platform-prefixed dependency defines** — `defines = ["linux:FOO=1"]` applies only when the target platform matches, cross-builds included, mirroring what `links` already did. The zip pin is the proof: `ZIP_HAVE_SYMLINK` must reach strict POSIX toolchains (its unistd include declares `ftruncate`) but Windows must never see it — symlink does not exist there. Verified in both directions: native Linux roundtrip correct, `--target x86_64-windows` produces the exe, and the release pipeline's real-Windows smoke now gates it.
- **`clap add picohttpparser` — the HTTP parser behind h2o, 48th curated pin.** Two files, zero dependencies; a real GET request round-trips through the parser byte-exact.

## 0.85.0

- **Fixed positional-directory builds resolving the wrong project.** `clap build <dir>` / `clap run <dir>` invoked from inside a different project silently loaded the cwd project first: dependencies, include flags and the output root came from wherever the user happened to stand while sources came from the positional tree. The positional tree now wins — it is the project the user explicitly named.
- **`clap add zip` — zip archive reading and writing, 47th curated pin.** kuba--/zip v0.3.9 in a single .c; the pin carries upstream's documented `ZIP_HAVE_SYMLINK=1` switch whose unistd include is what declares `ftruncate` on strict toolchains — without it zip.c does not compile under zig cc. Round-trip verified end-to-end.

## 0.84.0

- **`clap add mbedtls` — TLS 1.2/1.3 and the full PSA crypto library, 46th curated pin.** The framework submodule upstream warns about is only needed for its own tests: the library is 109 self-contained sources that compile standalone, proven by correct SHA-256 output through the real build. The pin links ws2_32 on Windows for the TLS socket layer automatically.
- **Dependency sources accept glob patterns** — `sources = ["library/*.c"]` compiles whole trees in one entry: deterministically sorted, containment-checked so patterns cannot escape the vendored tree, and empty matches fail honestly instead of silently linking nothing.
- **Curated pins with declared sources no longer noise-warn** about files the curator deliberately left out (mongoose's MCU drivers); shorthand adds still teach the sources line, exactly as designed.
- **Schema consistency**: `links`/`github` dependency keys are in the project schema, and the anti-drift test now extracts the parser allowlist mechanically — a hardcoded expectation is itself a drift vector.

## 0.83.0

- **`clap add owner/repo@ref` — version pinning through tags and branches.** Annotated tags peel to the tagged commit (the tag object itself has no tarball), and the pin records its intent as `github = "owner/repo@ref"` so `clap update` tracks the ref rather than HEAD: version-pinned dependencies stay put while upstream moves on. The github key outranks curated-name matching because explicit pinning intent beats the registry.
- **Dependencies can express system link libraries.** Dependency blocks accept `links = [...]` with plain names applied everywhere or `windows:`/`linux:`/`macos:` prefixes filtered by the target platform — cross-builds included. The mongoose pin carries `links = ["windows:ws2_32"]`: Windows builds link the socket library automatically, Linux builds link nothing extra, zero flags either way. Proven both directions: without the key the Windows cross-build fails with undefined socket symbols.
- **The release smoke on real Windows now gates dependency links** — `clap add mongoose` must build and run or the release stops.
- **Mongoose demo on the site** — a real HTTP server answering curl in one dependency, both languages.

## 0.82.0

- **`clap update` tracks GitHub-shorthand pins.** Dependencies added via `clap add owner/repo` re-resolve HEAD on update: drift is reported with the moved-ahead notice, `--apply` repins to the new commit, and pins already current say so. Non-GitHub URLs report honestly as untracked.
- **`clap init` in a directory with existing sources points at `--adopt`.** Scaffolding a sample project over real code silently ignored it; init now prints the honest pointer instead.
- **Registry: `clap add mongoose`** — embedded HTTP/WebSocket server and client in two files, proven serving real requests before pinning. New category: networking. **`clap add tinyexpr`** — math expression evaluation at runtime. **`clap add qoi`** — lossless image codec in one header. Forty-five curated pins across eight categories.

## 0.81.0

- **`clap add owner/repo` — GitHub shorthand beyond the curated registry.** Resolves HEAD through `git ls-remote` (no API rate limits) and pins that exact commit's tarball: the pin stays reproducible because the commit hash is baked into the URL and SHA-256 verified on every sync. When the vendored tree ships compilable `.c` files the pin does not cover, add prints the exact `sources = [...]` line for the dependency block. Unresolvable repos fail honestly with the full-URL fallback.
- **Canonical includes for src-nested tarballs.** The include-root heuristic no longer treats `src/` as a namespace — `clap add rxi/vec` now advises `<vec.h>` instead of `<src/vec.h>`. Namespaced layouts (`nlohmann/json.hpp`) are unaffected.
- **Registry: `clap add monocypher`** — NaCl-grade cryptography in two files (Blake2b, ChaCha20-Poly1305, Ed25519; no dependencies, no heap). New category: cryptography. **`clap add utest`** — googletest-style unit testing in one header. **`clap add utf8`** — codepoint-aware UTF-8 string handling. **`clap add vec`** — type-generic dynamic arrays. Forty-two curated pins.

## 0.80.0

- **The curated registry is categorized.** Every pin now carries a category, and bare `clap add` groups the thirty-eight pins under them (testing, serialization, data structures, audio, graphics and media, cli and utilities) so the growing registry stays scannable; `--json` output gains a `category` field per entry.
- **Registry: `clap add logc`** — minimal structured logging for C (rxi log.c): `log_info`/`log_warn`/`log_error` with timestamps and file:line. Verified end-to-end through the real callback API. Thirty-eight curated pins.

## 0.79.0

- **Assembly sources are first-class.** `.s`/`.S` files compile and link like any other unit — the language-standard flag is skipped, everything else is transparent. Adoption discovers them. This unblocks the zstd class of projects (hand-written asm for hot paths): zstd 1.5.7 now adopts with a single honest exclude line for the optional zlib-wrapper shim, builds with zig, and compresses with a byte-identical roundtrip — verbatim transcript in REAL_WORLD_BUILDS.md.
- **Adoption says what it derived.** Include directories written into `clap.toml` are now printed with the why, instead of requiring a diff to discover.

## 0.78.0

- **`clap init --adopt` now handles real multi-directory trees.** Discovery recurses the whole project (skipping tests/examples/contrib/bench/fuzz/docs — not part of the artifact) instead of stopping at the top level, and every quoted include is resolved against the tree's headers: directories needed for compilation land in `includes = [...]` automatically. Proven on lz4 v1.10.0 with zero edits: 12 sources across `lib/` and `programs/`, `includes = ["lib"]` derived, builds with zig, binary compresses and roundtrips byte-identical.
- **Foreign-architecture glibc binaries now warn before they fail.** Running a `--profile linux-arm64` build under qemu used to die with a bare `Could not open '/lib/ld-linux-aarch64.so.1'`; clap now detects the missing loader beforehand and points at the musl profile (static, runs anywhere) or the target's glibc loader package.
- **Registry: `clap add stb-leakcheck`** — malloc/free leak reporter with file+line diagnostics; verified that leaks are reported and clean programs stay silent. Thirty-five curated pins.

## 0.77.0

- **`clap init --adopt` no longer leaves broken projects in multi-tool trees.** A codebase shipping several `main()` carriers (lua/luac is the canonical case) could never link as adopted — the warning was accurate but the default was broken. Adopt now keeps the likely primary entry point (stem matching the project name, then shortest stem) and excludes the rest from `sources` with exact swap instructions. Lua 5.4.7 adopts and builds with zero manual edits.
- **Registry grows to 34 curated pins** — stb-connected-components, incremental grid connectivity for pathfinding. The first pin that cannot compile without configuration: it carries its required grid-size defines through the dependency-defines machinery, so user code needs zero configuration.

- **Failing tests in multi-file runs now show their output** — `clap test a.c b.c` surfaces the failing test's stdout/stderr (first 40 lines each) instead of only the verdict.

## 0.76.0

- **Registry grows to 33 curated pins** — stb-easy-font (bitmap-font text renderer) and stb-dxt (DXT texture compression), both compile-verified in the release gate alongside every other pin.
- **Single-file tests now print a verdict.** A successful `clap test foo.c` used to print nothing but the build line — indistinguishable from nothing happening. The non-JSON path now prints a compact `PASS`/`FAIL` line with the test name and exit code to stderr, keeping stdout clean for pipelines. `clap run` and JSON output are unchanged.
- **Windows release smoke now covers the library story** — the portable zip validates `--template library` end-to-end on every release: scaffold, green test, artifact build.
- **Examples**: asciiart (image-to-ASCII on the stb-image pin) joins synth and zcat; the library example carries the test the 0.75.0 story promises.

## 0.75.0

- **Library projects are testable.** `clap test` in a static/shared library project no longer fails with an artifact error — tests are exactly how you verify a library, since the artifact itself cannot run. Direct file compilation (`run`/`test` with explicit files) now always produces an executable; the project's artifact type governs only `clap build`.
- **Single-test invocations link project code too.** `clap test tests/foo.c` — or a `tests/` directory holding exactly one test — now wires the project's support sources into the link, same as multi-test runs. Previously only the multi-file path did, so single-test invocations failed with undefined symbols the moment a test exercised real project code.
- **`--template library` scaffolds a tested library.** New projects ship `tests/test_greeting.c` exercising the library through its public header — green out of the box with bare `clap test`.
- **Fixes.** Static/shared library outputs no longer double the `lib` prefix when the project name already starts with one (`libtest` builds `libtest.a`, not `liblibtest.a`). The no-tests error in a library project now tells you what to do instead of citing an internal artifact concept.

## 0.74.0

- **Tests link project code now.** A test in `tests/` can call into real project sources — every project source except the `main()` carriers links into each test executable. The testing model is no longer toy-scale: write library code, write tests that exercise it, run `clap test`.
- Bare `clap test` in a project with a `tests/` directory runs the tests (0.73.1 refined the discovery; this release completes the story).
- New project template: `clap init app --template greatest` scaffolds C unit testing with real assertions — scaffold, `clap sync`, `clap test`, zero arguments to green.
- New example: `examples/synth` — stb-hexwave and dr-wav composing into a tiny synthesizer that renders an A-major triad to a valid WAV, verified end-to-end in CI.

## 0.73.1

- **Hotfix**: the tinycthread pin is removed — the release-time registry gate caught it failing on systems with current glibc development headers (a typedef collision the development machine could not reproduce). A pin that breaks on the most common Linux platform contradicts what the registry promises; modern systems have native C11 threads regardless.
- Bare `clap test` in a project with a `tests/` directory now runs the tests instead of building and running the main binary — `clap run` remains the way to execute the program itself. Projects without tests keep the previous smoke behavior.
- Release wheels are now bit-reproducible (SOURCE_DATE_EPOCH pinned to the tag commit), and the release verify job checks the invariant that matters — GitHub and PyPI serving byte-identical artifacts — instead of failing cosmetically when duplicate tag events race.
- New curated pins: dr-wav, dr-mp3, dr-flac (the dr_libs audio family), stb-hexwave (bandlimited oscillator), greatest (unit testing for C), linenoise and sds (the redis ecosystem classics). Registry at 31 pins, all gate-verified.
- New end-to-end coverage: greatest tests compile and run through `clap test tests` in both directions — green passes, red fails.

## 0.73.0

- Dependencies can now carry configuration macros: curated pins (and hand-written entries) may declare `defines = [...]`, applied to the whole build. The new zlib pin uses it to compile gz io correctly under zig.
- New curated pins: zlib (full deflate/inflate compiled in), nuklear (immediate-mode GUI), tinycthread (C11 threads) — registry now at 25 compile-verified libraries.
- `clap init --adopt` now warns when several discovered sources define their own `main()` — adopt keeps building everything, and previously lua-style trees failed the link with duplicate symbols and no explanation.
- REAL_WORLD_BUILDS documents the adopt-path validation against Lua 5.4.7: 33 sources, zero flags, correct interpreter binary.

## 0.72.0

- **Registry grows to 22 curated pins**: parson (lightweight JSON with a mutation API), stb-perlin (improved Perlin noise), stb-c-lexer (fast single-file tokenizer), and khash (the klib type-generic hash tables). Every pin's semantics verified live before pinning — noise nonzero, JSON parsed, hash table reads back what it wrote.
- **`scripts/verify_registry.py`** — one command compile-and-link-verifies every curated pin end to end (fresh project, `clap add`, canonical include, real zig build), with per-pin contract knowledge: implementation defines, language, macro-template instantiation for libraries like khash where a bare include proves nothing.
- **Releases are now gated on registry verification** — all 22 pins must compile and link on real zig before a release can pass. A broken pin can never ship unnoticed again.
- Honesty fix the verifier caught on its first full sweep: stb_vorbis has no `STB_VORBIS_IMPLEMENTATION` macro (unlike the rest of the stb family — its implementation compiles unconditionally). The registry description sent users hunting for a macro that does not exist; it now states the real contract.
- Include hints now cover single-.c libraries: `clap add stb-vorbis` prints `#include <stb_vorbis.c>` — the stb-family oddball whose implementation file is itself the canonical include.
- **VS Code extension 0.7.0**: Add Dependency now inserts `#include <hint>` at the cursor when the active editor is a C/C++ file — using the `include_hint` the CLI emits since 0.71. From picking a library to compiling code in one gesture.

## 0.71.3

- CI-only release: fixes the extended Windows zip-smoke test harness itself (a .NET/PowerShell path-resolution gotcha in the test script — the product was never affected). Content identical to 0.71.2; exists so the full release gate runs green end to end.

## 0.71.2

- Hotfix: `clap cmake` invoked outside a CMake project crashed with AttributeError instead of erroring politely — a regression in 0.71.1's dependency-sources fix on the fallthrough path. Regression test included.
- `clap add` in a CMake-only project now explains the honest boundary (FetchContent / find_package) instead of claiming no project exists.

## 0.71.1

- **Fix: `clap run .` / `clap build .` now compile dependency sources** — passing the project directory (the form every doc shows) silently dropped vendored libraries from the build graph and the link failed with undefined symbols, while bare `clap run` worked. Directory positionals now mean project mode; explicit file positionals keep exact control.
- `clap add --json` carries `include_hint` for agent consumers.
- Schema and documentation drift fixes: `file_path` in project-v1.json with an anti-drift regression test, registry count corrections.
- CI hardening: the real-Windows zip smoke test now exercises the dependency lifecycle (curated pin, library compile, include resolution) on every release.

## 0.71.0

- `clap add` now prints the exact `#include` line for the vendored layout — no more guessing whether it is cJSON.h, json.hpp, or nlohmann/json.hpp.
- Single-file curated pins can preserve namespaced layouts (`file_path`): `nlohmann-json` and `argparse` now vendor so the idiomatic `<nlohmann/json.hpp>` / `<argparse/argparse.hpp>` includes compile — previously they were flattened and the canonical form failed.
- Registry grows to 18 curated pins: **stb-rect-pack** — rectangle packer for font atlases and sprite sheets, verified end-to-end.

## 0.70.0

- Registry grows to 17 curated pins: **cgltf** — the single-header glTF 2.0 loader, verified end-to-end (`clap add cgltf` → sync → parse real assets).

## 0.69.2

- Curated libraries — `clap add <name>` pins one with a verified hash:

  argparse       modern C++ argument parser, single header (v3.2)
  cglm           optimized math library for graphics, header-only (v0.9.6)
  cjson          ultralightweight JSON parser in C (v1.7.18)
  doctest        single-header C++ test framework (v2.4.11)
  fastnoiselite  procedural noise generation for C++, header-only
  inih           simple .INI file parser for C (r63)
  miniaudio      audio playback/capture in one header — define MINIAUDIO_IMPLEMENTATION in one .c file
  nlohmann-json  JSON for Modern C++, single header (v3.11.3)
  sqlite         SQLite amalgamation, the whole database in one .c (3.51.1)
  stb-ds         dynamic arrays and hash maps for C — define STB_DS_IMPLEMENTATION in one .c file
  stb-image      image loading (jpeg/png/...) — define STB_IMAGE_IMPLEMENTATION in one .c file
  stb-image-write image writing (png/jpg/bmp) — define STB_IMAGE_WRITE_IMPLEMENTATION in one .c file
  stb-truetype   font rasterization — define STB_TRUETYPE_IMPLEMENTATION in one .c file
  stb-vorbis     ogg vorbis decoding — include the .c with STB_VORBIS_IMPLEMENTATION defined
  tiny-regex     small portable regex engine for C, ~500 lines
  uthash         hash tables and linked lists for C structs, header-only (v2.3.0)

Or pass any https URL: clap add https://example.com/lib.tar.gz
Already have pins? `clap update` refreshes the stale ones. with a near-miss curated name now suggests the likely pins (`clap add json` → cjson, nlohmann-json) instead of only listing everything.

## 0.69.1

- **Fix: `clap init --ci` release automation actually fires.** The generated workflow triggered only on branch pushes while its release job gated on tag refs — pushing `v*` ran nothing, making the 0.65.0 release automation structurally dead for every generated project. End-to-end validation in a real repository caught it: tag pushes produced zero release runs before the fix, and the corrected workflow now builds the cross-compiled release matrix and attaches archives to the GitHub release. The template emits `tags: ['v*']` alongside the branch trigger.
- Registry grows to 16 curated pins: `cglm` (optimized graphics math, header-only), verified end-to-end through the zig toolchain before pinning.

## 0.69.0

- **`clap update` closes the dependency lifecycle** (add → sync → remove → update): reports curated pins that drifted behind the registry, `--apply` re-pins and re-vendors through the same verify-before-write machinery as `clap add --force`. The bare command never mutates; `--json` emits exactly one document for tooling. Custom sources pinned under curated names (forks, alternate artifacts like sqlite full-source vs amalgamation) are detected by upstream identity and left untouched, and TOML rewriting validates its output before writing — a loud refusal instead of silent corruption.
- **zig ecosystem compatibility fix**: zig cc/c++ enable UB-sanitizer traps in unoptimized builds — unlike gcc, clang and msvc — so correct programs using libraries that hash with intentional signed overflow (noise generation, hash tables) aborted on first use with a zig runtime panic. clap now compiles zig toolchains with `-fwrapv` by default, restoring the de-facto standard wrapping semantics while keeping zig's other runtime checks intact.
- **Registry grows to 15 curated pins**: `uthash` (hash tables and linked lists for C structs) and `fastnoiselite` (procedural noise generation for C++) — both verified end-to-end through the zig toolchain before pinning.

## 0.68.0

- **`clap add --json` machine-readable registry listing** — bare `clap add --json` prints the curated registry as JSON, so editors and scripts can enumerate pins without scraping human output. The VS Code extension (0.5.0) consumes this: its dependency picker now reflects the live registry instead of a hardcoded copy that kept drifting.

## 0.67.0

- **Registry grows to 13 curated pins**: `tiny-regex` (small portable regex engine for C, ~500 lines) and `inih` (simple INI parser). Both verified end-to-end before pinning — compiled with zero flags through `clap add` and exercised for real semantics (regex capture positions, INI handler round-trips).

## 0.66.1

- **Hotfix: `clap install` actually exists now.** 0.66.0's release notes advertised it, but the command registration and tests were lost to a working-tree accident before the commit — installing 0.66.0 gave you an `invalid choice` error instead of the feature. This release ships the complete implementation with its regression tests, and the release process gained a guard against the class of mistake.

## 0.66.0

- **`clap install`** — build the project in release mode and copy the binary into `~/.local/bin` (or `<prefix>/bin` with `--prefix`), with a PATH hint when the directory is not on your PATH. The single-platform companion of `clap dist`: dist packages archives for distribution, install puts the binary on this machine. `--profile` selects a cross target, `--json` reports the destination.

## 0.65.0

- **`clap init --ci` now generates release automation** for executable templates (c/cpp/mixed): pushing a `v*` tag cross-compiles the release matrix with `clap dist` and attaches the archives + checksums to a GitHub release, no extra configuration. Library/test templates don't get the job (there is nothing to package). Generated `.gitignore` now excludes `dist/`.

## 0.64.0

- **`clap dist` — one-command release packaging.** Cross-compiles the project for a target matrix (default: linux-x86_64-musl, linux-arm64-musl, windows-x86_64 — all static or self-contained), packs each binary into a per-target `.tar.gz`/`.zip` with LICENSE/README when present, and writes `dist/checksums.txt` with SHA-256 digests. Windows payloads always carry the `.exe` suffix; failing targets don't block the rest and are reported at the end. `--profile` repeats customize the matrix, `--outdir` relocates the output.
- **New `[project] version` key in clap.toml** (default `0.1.0`) — used by `clap dist` for archive names.

## 0.63.0

### Added

- Registry: stb-ds — dynamic arrays and hash maps for C (`arrput`/`arrlen`/hashmaps with zero hand-rolled realloc), eleven curated pins total, compile-verified live before commit.
- Bare `clap` with no arguments now prints the full help plus a getting-started line and exits zero instead of erroring on missing arguments — friendlier very first touch.


## 0.62.0

### Added

- Bare `clap test` now auto-discovers the conventional `tests/` layout: when no project sources exist and tests/ holds test files, they run as independent executables with zero arguments — exactly what `clap init --template test` scaffolds. The 0.61.0 hint graduated into the behavior itself.


## 0.61.0

### Fixed

- Bare `clap test` in a project that keeps tests in the conventional `tests/` directory (including everything `clap init --template test` scaffolds) now ends with a pointer to the working command — `clap test tests` — instead of a dead-end "No source files". Found while writing the tutorial, independently confirmed by native Windows validation.
- `clap test --help` now documents what the positional paths are (files or recursively-expanded directories) and spells out the conventional-layout invocation; previously discovery rules existed nowhere but inside the error message.


## 0.60.0

### Added

- Registry: stb-truetype (font rasterization) and stb-vorbis (ogg vorbis decoding) — ten curated pins total, each compile-verified live before commit.


## 0.59.0

### Changed

- Build progress no longer echoes full compiler command lines: ninja edges carry descriptions, so output reads `compiling main.c` / `linking main` and compiler diagnostics dominate failure output — much friendlier first-build-failure experience. `--verbose` still prints exact commands on demand.

### Fixed

- `clap run` on a library project (artifact = static/shared) now refuses with a clear explanation instead of trying to execute a `.a` archive. Found while QA-ing the examples end-to-end.

### Added

- CI: examples-smoke job — the documented example projects are exercised on every change so the examples can never silently rot.


## 0.58.0

### Added

- `clap init` scaffolds a `.gitignore` covering build artifacts, the vendored dependency tree (with the explanation that `clap sync` reproduces it from pins), and the binary itself. Existing .gitignore files are never touched; `init --adopt` still writes only clap.toml.
- `clap doctor` reports dependency sync health: vendored/synced counts plus the names of drifted or missing dependencies with the remedy. Verified against deliberately corrupted vendored files.
- Curated registry round 2: `clap add stb-image-write` (image writing) and `clap add miniaudio` (audio playback/capture, 4MB single header). Registry is now eight libraries, all hash-verified.

### Performance

- CLI startup import cost down ~34% (80ms → 53ms measured): urllib.request is now deferred in the doctest bootstrap so invocations that never download anything skip the http import chain.

## 0.57.0

### Added

- `clap remove` — the inverse of `clap add`: unpins a dependency from clap.toml and deletes its vendored tree in one step (`--keep-files` unpin only). Refuses with a listing of what IS declared when the name is wrong.
- Curated registry grew: `clap add argparse` (modern C++ argument parser, v3.2) and `clap add stb-image` (image loading). Both pins hash-verified against live downloads.
- Bare `clap add` with no arguments now lists the curated registry — the names were previously undiscoverable without reading source.
- `clap init --adopt` respects an existing CMakeLists.txt: cmake projects adopt as cmake projects (no parallel direct-sources config silently bypassing the build logic).

### Docs

- IDE integration guide: clangd IntelliSense from the real build flags via compile_commands.json — VS Code, neovim, CLion.

## 0.56.0

### Added

- `clap init` refusal now teaches the remedy: when the conflicting files are C/C++ sources, the error message names `clap init --adopt .` explicitly — the adoption feature is discoverable at the exact moment it is needed. Verified live.

### Improved

- `clap init --adopt` discovers nested `src/` trees recursively (build/vendor/out noise excluded) instead of only the top level of `src/` — real codebases keep sources in `src/core/util/`-style hierarchies. Top-level discovery stays deliberately non-recursive so scratch directories are not swallowed.


## 0.55.0

### Added

- `clap init --adopt` — adopt an existing codebase without scaffolding over it: discovers top-level and `src/` sources, writes only `clap.toml` (with `include/` detection), refuses nothing but an existing `clap.toml`. Plain `clap init` in a directory with sources still refuses, but now the exact remedy exists.
- Curated dependency registry — `clap add doctest`, `clap add cjson`, `clap add sqlite`, `clap add nlohmann-json` pin and vendor well-known libraries without any URL hunting. Every curated pin was hash-verified against the real download before shipping, and downloaded bytes are re-verified against the pin at add time: the registry is a convenience, never a trust root. Compiled entries (cjson, sqlite) carry their `sources` so the library links into the build with zero flags — verified end-to-end live (`clap add cjson` then `clap run` prints real cJSON output). Live verification caught the curated-name derivation bug before release; four tests pin the behavior including tamper-refusal.


## 0.54.0

### Added

- qemu-user cross-execution: `clap run`/`clap test` for foreign-architecture Linux targets execute the artifact on Linux hosts — transparently through binfmt_misc when registered, or through the `qemu-<arch>` binary otherwise. Without qemu-user the refusal now names the exact install command. Cross-compile becomes cross-run: an x86_64 host prints real output from a freshly built aarch64 static binary, verified end-to-end.
- `setup-clap` composite GitHub Action at `BRATAN-CORP/clap/.github/actions/setup-clap`: installs clap-compiler from PyPI and caches the private zig toolchain per-OS. `clap init --ci` now generates workflows that use it, pinned to the generating release with a matching explicit version input.

### Documentation

- Single-file dependency provenance semantics documented: the payload hash is the source of truth, the sidecar is metadata, and `clap sync` repairs it in place — closing the loop on the macOS 0.53.0 validation finding.
- Cross-compilation guide: cross-run realities, wasm32-wasi verified as a working zig target (C to WebAssembly, runs in Node.js WASI), compiled-dependencies demo and recipes.

## 0.53.0

### Added

- Compiled dependency sources: a `sources` key in a dependency table names files inside the vendored tree that compile and link into the project — compiled libraries like cJSON or the SQLite amalgamation now build with zero configuration, verified end-to-end against the real cJSON v1.7.18 release. Path traversal in source entries is rejected at config load; missing files fail the build with the exact remedy.

### Fixed

- Single-file dependency pins are verified against the vendored payload itself rather than the provenance sidecar, and `clap sync` repairs missing or stale provenance in place. Previously, tampered or corrupted metadata made `clap deps` report drift that `clap sync` could never repair — found by macOS platform validation of 0.52.0.

## 0.52.0

### Added

- Declarative vendored dependencies: the `[dependencies]` table in `clap.toml` pins libraries by URL and SHA-256 once, and `clap sync` downloads, verifies, and extracts them into `vendor/<name>/` — idempotently, repairing drift with the configuration as the source of truth, always hash-verifying before any existing tree is touched. Archives and single files are both supported. Builds add every synced dependency's include root automatically, so `#include <doctest.h>` compiles with zero flags; a declared-but-missing or pin-drifted dependency fails the build with the exact `clap sync` remedy instead of a misleading missing-header error. `clap deps` now reports vendored dependency sync status alongside pkg-config and vcpkg, and `clap add <url>` pins a dependency in one step — it downloads the file, computes the SHA-256 itself, appends the `[dependencies]` table to `clap.toml`, and vendors it immediately.

## 0.51.0

### Added

- `clap vendor --list` inventories everything vendored so far: archives report their source URL, pinned hash, and file count from their marker; single files report a live-computed hash and the recorded URL. One command answers "what exactly is in vendor/".
- `clap vendor` now writes a `.clap-vendor-<name>.json` provenance sidecar for single-file downloads, recording the source URL and verified SHA-256 — the same trust model archives already had.
- `clap vendor --force` replaces an existing vendored dependency: the new download is fully hash-verified before anything existing is touched, so a botched upgrade can never destroy a working pin. Previously replacement required manual deletion.

## 0.50.0

### Added

- `clap targets` lists the documented build profiles and cross-compilation presets with their meanings, notes that arbitrary Zig/Clang triples work via `--target`, and `--json` exposes the same information to agents. The presets previously existed but were invisible without reading the source.
- New cross-compilation profiles `linux-x86_64-musl` and `linux-arm64-musl`: fully static Linux binaries with zero runtime dependencies, verified end to end — the x86-64 musl artifact is `statically linked` per `file`, `ldd` reports `not a dynamic executable`, and the binary executes unchanged on any same-architecture Linux. The documented distribution answer for Linux deployment.

## 0.49.0

### Added

- `clap build` and `clap run` accept directories as positional inputs: `clap build src/` expands the tree recursively into its source files, skipping hidden entries and noise directories (`build/`, `vendor/`, `.git`, `node_modules`, `__pycache__`) so artifacts and vendored dependencies never leak into the link. Glob patterns (`clap build "src/**/*.c"`) expand cross-platform — essential on PowerShell, which performs no shell globbing. Duplicate inputs collapse before compiling.

### Fixed

- `clap vendor` gains the conventional `-o` short form for `--output`, and its usage hint now suggests `main.cpp` when the vendored file is a C++ header instead of unconditionally saying `main.c`.

## 0.48.1

### Fixed

- `clap vendor` success output for extracted archives now suggests an include root that actually compiles: conventional `include/`/`single_include/` trees are detected, single-child chains are descended, and the previous extraction-root hint (which failed the very first build for archives like nlohmann/json) is gone. Found by macOS platform validation of 0.48.0.

## 0.48.0

- Object-cache entries are integrity-verified at lookup time: a corrupted or truncated cached object previously passed dependency validation, was copied into the build, and failed the link with an error that never mentioned the cache. Corrupt entries are now removed and the translation unit recompiles.
- `clap vendor` extracts archives atomically: an interrupted extraction no longer leaves a partial directory that every later run refuses to touch.

## 0.47.0

- `clap vendor` now accepts `.zip`/`.tar.gz`/`.tgz`/`.tar.xz`/`.tar.bz2` archives in addition to single headers: the archive blob is SHA-256-verified exactly as pinned, then extracted into `vendor/<name>/` with path-traversal/link protection and a `.clap-vendor.json` idempotency marker.

- Object-cache population no longer spawns a Python wrapper per translation unit: cache misses compile directly through Ninja and are stored into the cache once per build from the main process, removing the per-file interpreter startup cost from cache-populating builds. Cache validation now also covers translation units whose object file already exists, so stale objects are recompiled instead of silently trusted.
- Recorded the `clap init --ci` demo segment and documented it on the project site.

### VS Code extension 0.2.9/0.2.10

- 0.2.10: Test Results no longer shows raw doctest XML; enriched Marketplace metadata.

- Test Explorer now discovers individual doctest `TEST_CASE`s inside each test file and reports per-case pass/fail with the failing assertion expression and source location, using doctest's XML reporter through `clap test <file> -- --reporters=xml` in a single build/run per file. Files without doctest cases keep the previous per-file behavior.

## 0.46.0

### Added

- Added `clap vendor URL --sha256 HEX`: downloads a single-header library into `vendor/` with mandatory SHA-256 verification — fail-closed on mismatch, idempotent on re-run, refusal to overwrite a differently-hashed file. Vendoring plus `-I vendor` is the honest zero-setup answer for header-only dependencies beyond the auto-bootstrapped doctest.
- Added multi-profile matrix builds: repeating `--profile` on `clap build` produces one profile-suffixed binary per target in a single invocation (for example Windows, macOS, and Linux cross binaries from one command); `run`/`test` and `--target` combinations fail fast with actionable errors.
- Added `clap init --ci`, which generates a GitHub Actions workflow building and testing the project on Linux, Windows, and macOS runners with the published pip package.
- Added an 81-second recorded VS Code extension demo (`docs/assets/vscode-demo.mp4`) showing real one-click run, Test Explorer discovery/execution, and compiler diagnostics, embedded in the project site.
- Added matrix-build and honest UBSan demo segments; the montage and site now contrast silent release-mode garbage with the exact-line sanitizer diagnostic.

### Fixed

- VS Code Test Explorer (extension 0.2.8): captured test output is now attached to test runs so the Test Results panel shows real output instead of "did not record any output", and discovery refreshes when a test source is saved.

## 0.45.0

### Added

- Added zero-setup UBSan: `--sanitize undefined` now works with the pinned Zig toolchain through Zig's native undefined-behaviour runtime, producing precise runtime diagnostics; AddressSanitizer still requires `--system` with GCC or Clang because Zig does not ship the ASan runtime.
- Added VS Code Test Explorer integration (extension 0.2.7): direct test executables are discovered by `tests/` layout and `test_*`/`*_test` naming, runnable in the native testing UI with per-test pass/fail and output.
- Added `clap init --template doctest` scaffolding a runnable assertion-based test project.
- Added zero-setup [doctest](https://github.com/doctest/doctest) support: sources including `<doctest/doctest.h>` trigger a pinned, SHA-256-verified single-header bootstrap into the user cache and receive the include path automatically, with fail-closed offline diagnostics.
- Added VS Code debugger launch configuration generation to `clap vscode`: gdb/lldb `cppdbg` entries where a debugger exists, `cppvsdbg` on Windows, merged without clobbering user configurations, with a `CLAP: Build` pre-launch task.
- Added `--watch`/`-w` to `clap build`, `clap run`, and `clap test`: sources, headers, CMake files, and project configuration are polled for changes, builds restart automatically, and a still-running program's process tree is terminated before rebuilding.

- Added `packaging/winget/build_portable.py`, which assembles a self-contained Windows portable zip (embedded CPython 3.12.8, exact PyPI wheel, win_amd64 CMake/Ninja binaries, native `clap.exe` launcher cross-compiled with pinned Zig) as the truthful artifact path for a future winget manifest; validated on stripped-PATH Windows.

### Fixed

- Reduced fixed startup overhead by lazy-importing `urllib.request`, `tarfile`, `zipfile`, `xml.etree`, `html`, and `concurrent.futures`; measured module import drops from ~47ms to ~30ms and the system-compiler no-op direct build median from ~0.077s to ~0.063s.
- Fixed the Snap build by declaring `python3.12` stage-packages and validated the resulting snap end to end in a managed core24 LXD instance.
- Fixed the release workflow tag pattern so `vscode-v*` extension tags no longer trigger failing release runs.
- Fixed VS Code interactive-terminal focus/duplication defects and the Windows PowerShell invocation parse error in extension 0.2.6.


## 0.44.0

### Changed

- Direct object-cache hits are now restored while generating the Ninja graph, avoiding one Python wrapper process per cache-hit object file.

### Added

- Added VS Code integrated-terminal execution for `CLAP: Run`, enabled by default through `clap.runInTerminal`, so stdin-driven console programs can receive keyboard input.

- Accepted `--ignore-lock` as a clearer alias for `--no-lock` on direct build/run/test commands.
- Improved missing-pkg-config diagnostics and `clap deps` remediation so a missing executable is distinguished from a package that merely cannot be found through `PKG_CONFIG_PATH`.
- Recorded native Windows/macOS pkg-config zlib validation evidence and made no-op direct-build progress wording less misleading.

- Added VS Code post-build follow-through actions so a successful build can continue directly to Run or Run Tests without opening the command palette.

- Made the VS Code status item show active command progress as a spinner and become a click-to-cancel action while CLAP work is running.

- Added a VS Code Getting Started walkthrough for install, project creation, workspace configuration, one-click build, run, and test flows; successful workspace configuration now offers Build Now/Open tasks.json follow-through.

- Added secret-safe manual publication workflows for npm and Open VSX so both credential-blocked channels can be submitted immediately after maintainer accounts/tokens exist.

- Updated package-home documentation and badges for the now-published VS Code Marketplace extension and Scoop package, plus the submitted-but-moderated Chocolatey package and remaining credential-blocked channels.

- Added a manual, environment-protected Chocolatey publication workflow for backfilling an already released PyPI version without rerunning release jobs.

- Improved VS Code extension UX with one-click editor-title build/run buttons, icons, and a status-bar item that starts a build; rewrote the Marketplace page as a user-facing guide with working absolute screenshot links.

- Published the VS Code extension to the Visual Studio Marketplace through GitHub OIDC Trusted Publishing.

- Added a Trusted Publishing workflow for the VS Code extension using GitHub OIDC, manual/`vscode-v*` triggers, extension tests, and no long-lived Marketplace PAT.

- Added a VS Code `CLAP: New Project from Template` command with template selection, safe argument passing, output capture, and an open-folder action.

- Added an original CLAP icon for the VS Code extension, using the familiar clapping-hands emoji style on a dark VS Code-style rounded square.

- Added a package publication setup guide separating account/credential requirements from validated draft evidence.

- Added multi-root VS Code workspace handling: commands follow the active editor folder, task discovery is folder-qualified, the status item identifies the active root, and independent roots can run commands concurrently while same-root overlap remains guarded.

- Recorded native Windows/macOS validation evidence for the published 0.43.0 PyPI release and made the packaging update helper keep clean-machine demo plus release-verification pins synchronized.

- Restored the Windows clean-machine first-run demo as a versioned PowerShell script plus documentation, with honest fresh-VM validation caveats.

### Fixed

- Fixed Chocolatey duplicate detection so an empty Atom feed is not incorrectly treated as an already published package in both release and manual publication workflows.

- Corrected a PowerShell variable-reference parse error in the Chocolatey publication-state step that would have made the credential-free skip path unreachable.

- Included the required Twemoji CC-BY attribution inside the packaged VS Code extension, not only in repository documentation assets.

- Corrected package status documentation for the already-existing public legacy Scoop bucket and pending legacy winget submission without presenting them as current-release coverage.

- Made tagged-release Chocolatey publication conditional: the package is always built for validation, but missing `CHOCOLATEY_API_KEY` now skips publication successfully instead of failing otherwise-complete releases.

- Corrected the Docker packaging validation harness to install the PKGBUILD Python build backend dependencies explicitly and to pass the expected Nix version from the host because the minimal Nix image lacks `sed`.

## 0.43.0

### Fixed

- Human-readable build failures now include compiler output captured on stdout as well as stderr, so default Ninja builds surface the real compiler diagnostics needed by editor problem matchers instead of only printing `Build failed`.
- Corrected the Nix draft to use the Nix Python `cmake`/`ninja` distributions as propagated runtime inputs; the draft now explicitly disables the irrelevant CMake configure phase while keeping Python runtime dependency checking satisfied. Docker-based Nix validation passed build, version, doctor CMake/Ninja detection, and a private-Zig compile smoke.

- Corrected the Chocolatey draft to use Chocolatey's `Install-BinFile`/`Uninstall-BinFile` shim generation instead of manually writing and deleting files in the central bin directory. Real Chocolatey 2.7.5 validation on Windows Server 2022 passed install, shim execution, compile smoke, and uninstall cleanup.

### Added

- Added a native VS Code task provider for CLAP build/run/test/coverage and maintenance commands, including extension-host validation, stable task labels, build/test groups, shared-terminal presentation, and compiler problem matchers where useful.
- The VS Code extension now activates for CLAP, CMake, and ordinary C/C++ workspaces; refreshes status from project/source file watchers; guards overlapping commands; provides cancellable process-tree-aware execution; and offers a settings shortcut when the configured executable is missing.
- Added MSVC-style compiler diagnostic parsing to the VS Code extension alongside GCC/Clang-style output.
- Added real-CLAP VS Code extension-host validation covering actual build/test/run/configure behavior, generated tasks, compilation database output, and JUnit output.

- `clap deps` now reports dependency-lock package-set staleness with declared/locked package counts and fails dependency inspection when a valid lock no longer matches the project package set.

- Added a release verification guide covering exact artifact hashes, post-install version consistency, provenance verification, and maintainer release checks.

- Added a `clap init --template test` direct test project template with two runnable independent test executables and usage documentation.

- `clap test` now expands explicit glob patterns such as `"tests/*.c"` deterministically inside CLAP, making the same command usable on Windows without shell globbing.
- `clap test --fail-fast` now stops sequential independent direct tests after the first failure and maps to CTest `--stop-on-failure` for CMake projects; the option is explicitly rejected for parallel direct tests.
- Added `examples/tests/README.md` documenting sequential, parallel, directory, glob, and JUnit direct-test workflows.
- `clap doctor` now reports pkg-config availability/version plus object-cache entry and byte usage alongside compiler/CMake/Ninja diagnostics.

### Changed

- Generated VS Code tasks now use process execution rather than shell execution and include dedicated coverage-report and workspace-configuration tasks.
- Local VS Code extension packaging now excludes source/tests/scripts/source maps and produces a smaller runtime-only `.vsix`.
- Corrected the README package-status table to distinguish validated unpublished Homebrew/Scoop/Chocolatey/npm/AUR/Nix drafts from placeholders and blocked winget/Snap work.
- Recorded native Windows GCC/MinGW coverage validation, including report artifacts, nonzero line/branch rates, and the explicit pinned-Zig unsupported control.
- Added a repeatable local Docker validation script for the Arch/AUR and Nix packaging drafts, explicitly limited to validation rather than publication.
- Added a functional regression test that runs the packaging pin-update script against a copied packaging tree and verifies every draft format is rewritten consistently.
- Refreshed the roadmap and platform evidence after packaging validation, including an explicit explanation of why Snap remains an unvalidated draft rather than a silently assumed package.
- Refreshed measured performance evidence after object-cache pruning batching; results remain within noise of prior measurements and preserve the fixed-cost cache-hit interpretation.
- Added native Windows/macOS PyPI 0.42.0 release validation evidence covering install, version, init/run, and parallel direct-test directory workflows.

- Direct and CMake object-cache builds now defer per-object cache eviction scans to one parent-level prune per Ninja/CMake invocation, reducing scaling overhead for many translation units while preserving bounded cache cleanup.
- Packaging drafts are now pinned to the published 0.42.0 source/wheel artifacts and hashes through the mechanical update script.

## 0.42.0

### Fixed

- Corrected the Scoop draft to depend on Scoop CMake and Ninja as well as Python after native Windows validation showed that extracting the wheel bypasses pip’s runtime dependency installation.

- Corrected the Homebrew formula draft for current Homebrew Python virtualenv APIs after native macOS validation exposed a missing virtualenv mixin, deprecated formula lookup style, and manual pip invocation incompatible with Homebrew’s --without-pip virtualenvs; native Homebrew install/test/audit validation now passes.

### Added

- Added a Scoop manifest draft pinned to the published 0.41.0 PyPI wheel, using Scoop’s Python dependency plus a generated PowerShell launcher rather than pretending the wheel is a native installer.

- `clap deps` now emits concrete `recommended_action` guidance in schema-versioned JSON and human output for lock drift, missing pkg-config packages, unlocked dependencies, missing manual paths, and absent/invalid locks.

- Added an honest Homebrew formula draft pinned to the published 0.41.0 PyPI source archive; it is locally inspectable but not submitted or published.

- Added native macOS/Windows PyPI 0.41.0 smoke-validation evidence covering install/version/init/run/completions, coverage behavior, timings, and leftover-process checks.

- Added real VS Code extension-host validation using `@vscode/test-electron`: the scaffold is launched in a temporary workspace, command registration is verified, and build/configure invocations are validated through a fake local executable; command handlers now return success booleans to programmatic callers.
- `clap deps` now reports vcpkg prerequisite guidance for missing `pkg-config` on POSIX systems and for MSVC-required Windows triplets, based on real manifest-mode validation findings.
- Added `windows-arm64` and `linux-arm64` build profiles for Zig/Clang AArch64 cross-compilation targets, validated by real ELF/PE ARM64 artifact inspection.
- Added transparent unpublished npm and Chocolatey packaging drafts plus an honest winget design note; both drafts pin the published wheel and preserve SHA-256 verification.
- Added `scripts/update_packaging.py` to refresh all packaging drafts and their consistency tests from published PyPI artifact URLs and SHA-256 metadata instead of editing hashes manually.
- The VS Code extension now parses GCC/Clang-style compiler output into native source-located diagnostics; extension-host validation covers diagnostic publication with a synthetic warning.
- `clap test` can now build/run multiple independent direct test binaries in parallel with `-j/--jobs`; result ordering, JUnit output, coverage aggregation, and failure reporting remain deterministic.
- `clap test tests/` now expands direct `.c`/`.cpp` children of conventional `test`/`tests` directories when those directories are not themselves CLAP/CMake projects.
- `clap vscode` now recommends Even Better TOML and conservatively merges a `clap.toml` schema association into `.vscode/settings.json` while preserving unrelated settings.

### Changed

- AUR, Snap, and Nix packaging drafts are now pinned to the published 0.41.0 source archive and its SHA-256 hash; the Snap draft now declares the archive checksum explicitly.

## 0.41.0

### Added

- Added self-contained HTML coverage summaries (`index.html`) to direct, aggregate multi-test, and CMake coverage report directories.
- Added direct Ninja parallel scaling benchmark scenarios for 33 independent translation units (`parallel-j1` and `parallel-j4`).
- Added repeatable benchmark scenario selection so maintainers can iterate one measurement without paying for the full matrix.
- Added Taplo-compatible project-schema hints to `clap.toml` files generated by `clap init`.
- Added versioned `schema/lock-v1.json` for pkg-config dependency lock files and tightened malformed empty package/version validation.
- Added `--coverage-fail-under` and `--coverage-branch-fail-under` CI quality gates for direct, aggregate multi-test, and CMake coverage reports.
- Added `clap completion bash|zsh|fish`, generating shell completions from live argparse metadata so command/flag completion does not drift from the installed CLI.
- Added `schema/project-v1.json`, a versioned JSON Schema for `clap.toml` project configuration, covering platform overrides, dependency metadata, artifact types, cache/SBOM/compile-command settings, and validation examples.
- `--timing` for direct Ninja builds now reports conservative per-edge `timing_steps` in JSON and human output, distinguishing compile/link/archive work that actually ran from no-op rebuild cache reuse.
- Added a source-built VS Code extension scaffold in `editors/vscode` with Command Palette build/run/test/coverage/dependency/toolchain commands, workspace status from `clap inspect`, TypeScript compilation/tests, local `.vsix` packaging instructions, and explicit non-Marketplace positioning.

### Fixed

- Empty single-string project list values such as `flags = ""` are now rejected consistently instead of being accepted while empty array items were rejected.
- Direct coverage builds no longer duplicate `--coverage` on link command lines; compile and link commands each receive the instrumentation flag exactly once.

### Changed

- AUR, Snap, and Nix packaging drafts are now pinned to the published 0.40.0 source archive and its SHA-256 hash.

## 0.40.0

### Added

- Coverage reports now include compiler-reported branch coverage in text/JSON summaries and Cobertura `condition-coverage` XML attributes, with CI consumption guidance in `docs/COVERAGE.md`.
- `docs/PLATFORM_VALIDATION.md` now includes warm-cache phase-level Linux, macOS, and Windows timing evidence for direct compile, no-op rebuild, CMake configure/build, and CTest phases.
- `--object-cache` now works for GCC/Clang/Zig CMake builds through compiler launchers, preserves dependency/coverage sidecar validation, and measurably avoids heavy recompilation after deleting a CMake build directory.
- Platform validation JSON now preserves CLAP phase timing (`toolchain`, `compile`, `run`, `total`) for successful CLI scenarios, making cross-platform timing evidence comparable instead of wall-clock-only.
- `scripts/benchmark.py` now measures raw compiler and raw CMake comparison baselines beside CLAP direct/CMake workflows, and `docs/PERFORMANCE.md` documents how to interpret the overhead and cache-hit measurements.
- Added `docs/COMPILE_COMMANDS.md` with clangd, VS Code, analyzer, and AI-agent workflows for compilation databases.
- Platform validation evidence now includes recorded Linux, macOS, and Windows baseline results in `docs/PLATFORM_VALIDATION.md`.
- Added `scripts/validate_platform.py`, a cross-platform end-to-end validation harness with JSON output for direct/CMake builds, Unicode paths, process-tree termination, toolchain verification, coverage, optional deep paths, and isolated cold-cache runs.
- Coverage reports now include Cobertura-style `coverage.xml` alongside `.gcov`, text, and JSON summaries; aggregate multi-test XML merges line hits by source file.
- `--coverage` and `--coverage-report` now work for GCC/Clang CMake builds, tests, and executable runs. CLAP injects coverage flags without discarding user CMake flag definitions, recursively reads coverage data from the CMake build tree, and excludes compiler-probe artifacts from summaries.

### Changed

- AUR, Snap, and Nix packaging drafts are now pinned to the published 0.39.0 source archive and its SHA-256 hash.

### Fixed

- Platform validation now handles Windows console encoding and process-launch failures robustly, orders doctor after bootstrap, validates deep paths from a short working directory as documented, and reports unsupported deep-path creation as an environment skip on Windows.
- The platform validation harness now fails fast with an explicit editable-install instruction when runtime dependencies are missing instead of repeating confusing per-command import errors.
- The terminal demo now uses the published PyPI package installation command instead of a stale repository URL.

## 0.39.0

### Fixed

- Object-cache hits now restore GCC/Clang `.gcno` coverage notes alongside objects, so `--object-cache` no longer breaks later coverage-report generation.
- `clap build --check` now works with the pinned Zig toolchain by compiling to temporary objects instead of using Zig 0.17.1's broken `-fsyntax-only` object-cache path; no project object files are left behind.

### Changed

- Object-cache compiler wrapper startup now avoids importing the full toolchain/download stack, reducing measured small-project cache-hit rebuild time locally from 0.1505s to 0.127s (about 16%).
- AUR, Snap, and Nix packaging drafts are now pinned to the published 0.38.0 source archive and its SHA-256 hash.

### Added

- Added documented zlib/pkg-config and fmt/vcpkg dependency examples, including lock/deps workflows and explicit external prerequisites.
- `clap toolchain verify` now checks cached toolchain executables, completion markers, pinned archive hashes, and host executable version probes in human or JSON output; interrupted temporary download/extract directories are excluded from integrity failures and reported separately for cleanup with `clap toolchain prune`.
- Multiple independent direct test binaries now support `--coverage`/`--coverage-report`, using isolated object directories, per-test gcov reports, and an explicit aggregate coverage summary.
- Added `[project.platform.windows|linux|macos]` additive dependency metadata for platform-specific flags, include/library paths, defines, libraries, and pkg-config packages on host or cross-target builds.
- Added a troubleshooting guide covering reproduced cold-start, toolchain, coverage/sanitizer, object-cache, Windows path, interruption, autodiscovery, dependency-lock, and vcpkg failure modes.
- Generated VS Code workspace tasks now also cover JUnit test reports, dependency status, toolchain information, and cleanup in addition to build/run/test/inspect.
- `clap inspect` now reports project object-cache configuration plus cache locations, entry count, byte usage, and the configured object-cache size limit for editor and agent integrations.
- Added a `cmake-library` project template that scaffolds a static library, public header, CTest executable, and nested CMake layout.

## 0.38.0

### Added

- Added opt-in `--object-cache`/`project.object_cache` content-addressed object reuse for direct GCC/Clang/Zig Ninja builds, with dependency-content validation, bounded cache eviction, and `clap clean --cache` cleanup.
- Added `scripts/benchmark.py` and `docs/PERFORMANCE.md` for reproducible local cold/no-op/incremental/coverage timing measurements.
- `clap deps` now reports pkg-config lock status/version drift, manual dependency paths, and vcpkg triplet state in human or schema-versioned JSON output.
- `--coverage-report [DIR]` now generates `.gcov` files plus text and JSON line-coverage summaries for direct GCC/Clang Ninja builds.
- `--timing` now reports toolchain, compile, run, and total phase timings in human output and JSON build results.
- `clap toolchain list/info/delete/prune` now manages cached compiler toolchains without manual cache-directory surgery.
- Runnable examples now cover zero-config autodiscovery, static library artifacts, and multiple independent direct test binaries.

### Changed

- GitHub CI is now limited to fast Linux unit/packaging/cross-compile checks by default, with native Windows smoke manual-only and a reproducible `scripts/ci-local.sh` local validation gate.
- CI now cancels superseded runs for the same workflow/ref, reducing stale runner pressure from rapid PR merges.
- AUR, Snap, and Nix packaging drafts are now pinned to the published 0.37.0 source archive and its SHA-256 hash.

### Fixed

- Sanitizers now reject Zig upfront with an actionable GCC/Clang message instead of failing later with missing sanitizer runtime symbols.

- `--coverage` now rejects Zig upfront with an actionable GCC/Clang message instead of failing later with undefined LLVM gcov runtime symbols.

- Documentation now consistently uses the published PyPI package for Windows quickstarts, accurately describes native CTest JUnit output, and documents the supported workflow plus unavoidable OS limitation for very deep Windows paths.
- CMake test JUnit output now delegates per-test reporting to CTest `--output-junit` when available instead of collapsing the whole run into one synthetic testcase, with a fallback report if CTest cannot write the file.
- macOS unit CI now uses the stable `macos-15` runner instead of the repeatedly capacity-starved macOS 26 runner pool.
- Windows direct and Ninja builds now use a short child-process working directory, absolute Ninja paths, and extended executable image paths when project paths exceed `MAX_PATH`, allowing builds in deep directories instead of failing before compiler startup.
- Zero-config autodiscovery now orders the unique entrypoint before sibling sources, so default executable names do not depend on alphabetical source ordering.
- `clap inspect` now reports the same conservatively autodiscovered source files that zero-config direct builds use when no `clap.toml` exists, and autodiscovered default outputs stay inside the discovered project root instead of the caller's unrelated working directory.
- Release artifact verification now explicitly targets the workflow repository when downloading GitHub release assets, so the verify job no longer depends on an implicit git checkout.

## 0.37.0

### Fixed

- Interrupting direct or CMake compiler invocations now terminates the controlled compiler process tree instead of potentially leaving Zig/Clang/Ninja child processes running.

- Compiler subprocess output and console reporting now tolerate non-UTF-8 Windows code pages instead of crashing when project paths contain Unicode characters.

### Changed

- AUR, Snap, and Nix packaging drafts are now pinned to the published 0.36.0 source archive instead of the stale 0.17.0 snapshot.

### Added

- Direct builds now conservatively autodiscover simple zero-config layouts: a unique root or `src/` entrypoint with sibling sources, or exactly one source file, while ambiguous projects still require explicit files or `clap.toml`.

- Tagged releases now extract the matching `CHANGELOG.md` section and merge it into maintainer-owned GitHub release notes automatically and idempotently alongside artifact hashes.

- `clap vscode` now writes mergeable VS Code tasks, Microsoft C/C++ IntelliSense configuration, and extension recommendations without overwriting unrelated workspace settings.

- vcpkg integration now supports `VCPKG_ROOT`, `--vcpkg-root`, triplets, direct include/library paths, and standard CMake toolchain injection for `find_package`/manifest-mode projects.

- Tagged release workflows now verify that GitHub release assets and PyPI artifacts exactly match the locally built SHA-256 hashes after publication.

- `clap lock` now records resolved pkg-config versions and compile/link flags in `clap.lock.json`; direct builds automatically verify and reuse that lock unless `--no-lock` is passed.

- `clap test` now accepts multiple direct source files, builds each as an independent executable under `.clap-tests/`, aggregates results, and emits multi-case JUnit XML.

- `clap inspect` output now has a formal additive-stable JSON Schema at `schema/inspect-v1.json`, validated in tests for editor and agent integrations.

- README now explicitly positions CLAP against CMake, Meson, and XMake for users evaluating the project from package registries and awesome lists.

- Release builds now create GitHub artifact attestations for source/wheel distributions and request PyPI attestations during trusted publishing.

- `--coverage` now enables compiler coverage instrumentation for direct GCC/Clang builds, with MSVC rejected explicitly instead of silently misconfigured.

- `clap inspect` now emits stable additive JSON metadata (`schema_version: 1`) about the discovered project, outputs, profiles, dependencies, and available toolchain for editor and agent integrations.

- `clap test --junit-xml PATH` now writes JUnit XML reports for direct executable tests and CMake/CTest runs so CI systems can ingest test results.

- The release workflow now appends SHA-256 artifact hashes to maintainer-owned GitHub release notes automatically after uploading distributions.

## 0.36.0

### Fixed

- `clap bootstrap --warmup` now reports toolchain preparation and cache warmup progress immediately instead of staying silent through the long first Windows warmup.

### Added

- `--package` and `project.packages` now import compile/link flags from `pkg-config`, providing the first reproducible system dependency layer.

- `--profile` now provides built-in `debug`, `release`, `windows-x86_64`, `linux-x86_64`, `macos-x86_64`, and `macos-arm64` presets with separate default output names for cross/profile builds.

- `clap bootstrap --warmup` can precompile minimal C and C++ programs after toolchain installation, moving the one-time Zig runtime cache cost out of the first real project build.

### Changed

- Direct builds now use the bundled Ninja dependency automatically when it is available, making ordinary `clap build` and `clap run` incremental without requiring `--ninja`. `--no-ninja` preserves the legacy immediate compile/link behavior, and `ninja = false` in `clap.toml` explicitly opts a project out.

## 0.35.3

### Fixed

- The CLI and runtime-reported package version now stay in sync with the actual package metadata. Release regression coverage compares the two version sources so a published wheel cannot again report the previous version.

## 0.35.2

### Fixed

- First-run toolchain preparation and direct builds now explain long operations instead of sitting silently. The first native Zig build on Windows can spend a minute or more warming the compiler runtime cache, so CLAP reports progress while that happens. Interrupting a build now exits cleanly with status 130 and terminates the child compiler instead of printing a Python traceback.

## 0.35.1

### Fixed

- Explicit source files once again use a `clap.toml` project in the current working directory before falling back to project discovery beside those files. This preserves the established invocation pattern while still supporting direct tests of project directories from outside the project.

## 0.35.0

### Added

- `project.exclude_sources` now filters exact files or glob matches out of `project.sources`, making recursive source globs practical for projects with generated files, fixtures, or test-only sources.

## 0.34.0

### Added

- `clap test` now works for direct source files and executable `clap.toml` projects: it builds the executable, runs it, supports program arguments after `--`, and uses the program exit code as the test result. Project discovery also works when the project directory is passed from outside that directory, and default direct artifacts are written inside the project root.

## 0.33.0

### Added

- `project.sources` now supports deterministic glob patterns, including recursive `**` patterns. Duplicate matches are collapsed while preserving order, and a pattern with no matches is a clear project configuration error.

## 0.32.0

### Added

- Assembly artifacts now support the MSVC backend using documented `/FA` and `/Fa` listing options. The companion object file required by MSVC is kept in a hidden `.clap-assembly-objects` directory, and Windows native CI verifies the MSVC assembly path end to end.

## 0.31.1

### Fixed

- Shared-library builds now compile objects as position-independent code with `-fPIC` on Zig, GCC, and Clang, in both direct and Ninja modes.
- `python -m clap_compiler` now has the module entry point promised by the documentation.

## 0.31.0

### Added

- Preprocessed artifacts now support the MSVC backend using the documented `/P` and `/Fi` compiler options. Windows native CI verifies the MSVC preprocessing path end to end.

## 0.30.0

### Added

- `--artifact preprocess` now emits `.i` preprocessed sources for direct and Ninja builds on Zig, GCC, and Clang backends, including multi-source output directories. The MSVC backend rejects this mode explicitly rather than guessing at incompatible listing flags.

## 0.29.1

### Documentation

- Added contributor and security policies plus structured GitHub bug report, feature request, and pull request templates.

## 0.29.0

### Added

- `--artifact asm` now emits `.s` assembly files for direct and Ninja builds on Zig, GCC, and Clang backends, including multi-source output directories. The MSVC backend rejects this mode explicitly because it has no clean assembly-only compile operation.

## 0.28.0

### Added

- `release` and `debug` booleans in `clap.toml` now provide project-wide optimization defaults. CLI `--release` and `--debug` remain explicit overrides, and invalid simultaneous project defaults are rejected.

## 0.27.0

### Added

- `compile_commands` and `sbom` booleans in `clap.toml` now enable project-wide editor metadata and SPDX SBOM generation for direct builds. Explicit CLI output paths still take precedence.

## 0.26.0

### Added

- `clap build --dry-run` now constructs and reports exact direct compile/link command plans without writing output artifacts. JSON results mark dry runs with `dry_run: true`; incompatible run, Ninja, SBOM, check, and compilation database modes are rejected clearly.

## 0.25.0

### Added

- `--compile-commands-output` selects an explicit compilation database path and implies compilation database generation.

### Fixed

- `clap init` templates now use portable `warnings = true` configuration instead of hard-coded GCC-style warning flags, keeping generated projects portable to MSVC.

## 0.24.2

### Fixed

- Concurrent first-run toolchain bootstraps are now serialized with a cross-platform cache lock. A process that waited for another bootstrap revalidates the completed cache instead of downloading Zig again.

## 0.24.1

### Fixed

- Object-file artifacts now use `.obj` for Windows cross-compilation targets instead of blindly following the host OS.

### Infrastructure

- Mandatory CI now builds and inspects the Debian package draft and syntax-checks the AUR packaging draft. Windows cross smoke coverage also verifies object artifacts.

## 0.24.0

### Added

- `clap.toml` now supports project-wide `compiler`, `ninja`, and `jobs` defaults. Explicit CLI compiler and job options still take precedence.

## 0.23.0

### Added

- JSON results now expose the full ordered `commands` list for compile, link, CMake configure/build/install, and CTest steps.
- `--verbose` prints exact commands in human-readable direct and CMake builds.

## 0.22.0

### Added

- `--warnings` enables a portable warning set (`-Wall -Wextra` or MSVC `/W4`), and `--warnings-as-errors` maps to `-Werror` or `/WX`.
- `warnings` and `warnings_as_errors` are now supported in `clap.toml` for project-wide defaults.

## 0.21.0

### Added

- `clap build --check` now performs syntax-only compilation without linking or writing artifacts. Multi-file checks compile in parallel with the correct C, C++, or MSVC syntax-check mode.

## 0.20.0

### Added

- Direct builds now support portable `--sanitize` options and `sanitizers` in `clap.toml`. GCC/Clang receive `-fsanitize=...`; MSVC supports and validates `/fsanitize=address`.

## 0.19.1

### Fixed

- `clap init --template cmake` now sanitizes directory names into valid CMake project/target names when they contain spaces or punctuation.

## 0.19.0

### Changed

- Default Unix library artifacts now use conventional `lib` prefixes (`libutil.a`, `libutil.so`, `libutil.dylib`). Explicit `-o` paths are still respected exactly, and Windows names remain `util.lib`/`util.dll`.
- Project artifact defaults now distinguish the project name from an explicit `output` path, so library naming also works for `clap.toml` projects.

### Added

- Windows cross smoke now covers static and shared library artifacts in addition to executables.

## 0.18.0

### Added

- `clap clean --cache` now removes downloaded private compiler toolchains in addition to project build outputs, making it easy to reclaim the Zig cache when it is no longer needed.

## 0.17.1

### Fixed

- `clap.toml` now rejects unknown `[project]` keys instead of silently ignoring typos.
- AUR and Nix packaging drafts now point at the published 0.17.0 source archive with its real hashes.

## 0.17.0

### Added

- `python -m clap_compiler` now works like the `clap` console command.
- Packaging scaffolding now includes a locally validated Debian package builder plus honest AUR, Nix, and Snap drafts instead of empty placeholders.

## 0.16.1

### Fixed

- CMake cache validation now honors exact user overrides for `CMAKE_SYSTEM_NAME` and `CMAKE_SYSTEM_PROCESSOR`, avoiding repeated cache resets for manually configured cross-builds.

## 0.16.0

### Added

- Direct multi-source builds now compile translation units as separate objects in parallel. `-j`/`--jobs` is meaningful without `--ninja`, while Ninja remains the incremental backend.

## 0.15.0

### Added

- `clap.toml` now supports `artifact = "exe"`, `"object"`, `"static"`, or `"shared"` for direct projects. Command-line `--artifact` remains the explicit override.

## 0.14.0

### Added

- `clap init` now supports `--template c`, `--template cpp`, `--template mixed`, and `--template cmake` starting points while keeping strict overwrite protection.

## 0.13.0

### Added

- Direct builds can now emit `object`, `static`, and `shared` artifacts through `--artifact`, including sensible platform suffixes.
- Static libraries are archived through `zig ar`, MSVC `lib.exe`, or system `ar` depending on the active toolchain.
- Artifact builds compose with `--ninja` and keep incremental object rebuilds.

## 0.12.0

### Added

- Direct builds now support separate `--c-std` and `--cpp-std` options (plus `c_std` and `cpp_std` in `clap.toml`) so mixed C/C++ projects can use the correct language mode for every source file.
- Mixed MSVC builds now compile C and C++ files as separate objects before linking, making per-language flags meaningful there too.

## 0.11.0

### Added

- `clap test` now forwards `-j`/`--jobs` to CTest itself as well as the build and accepts exact repeated `--ctest-arg` arguments for filters, timeouts, and other CTest controls.

## 0.10.1

### Fixed

- `clap test` now refuses to run CTest for a non-host cross-compiled CMake target after building it, instead of failing later with confusing executable errors.

## 0.10.0

### Added

- `clap cmake --install` now runs the CMake install step after a successful build, and `--prefix` configures the installation prefix without manually writing `-DCMAKE_INSTALL_PREFIX`.

## 0.9.0

### Added

- `-j`/`--jobs` now controls parallelism for direct Ninja builds and CMake builds, including `clap test`.

## 0.8.1

### Fixed

- relative `-I`, `-L`, `/I`, and `/LIBPATH:` search paths forwarded through raw compiler/linker flags are now resolved against the invocation directory before Ninja or compilation-database generation, so they no longer break when Ninja runs from `.clap-ninja`.

## 0.8.0

### Added

- direct builds now support portable `-I`/`--include`, `-D`/`--define`, `--library`, and `--library-path` options translated to GCC/Clang or MSVC syntax;
- `clap.toml` supports `includes`, `defines`, `libraries`, and `library_paths` for small projects;
- include and library search paths are resolved to absolute paths so they work correctly when Ninja runs from its generated build directory.

## 0.7.0

### Added

- direct builds now support explicit linker-only flags through repeated `--link-flag` options and `link_flags` in `clap.toml`;
- Ninja and mixed-language builds keep those flags out of per-object compile commands and pass them only to the final link;
- SPDX dependency scanning sees both compiler and linker flags.

## 0.6.1

### Fixed

- `clap run .` now reports a clear cross-target error for CMake projects instead of trying to execute a foreign binary on the host. Linux-to-Windows CI covers this failure path.

## 0.6.0

### Added

- CMake projects now accept `--target` for Zig/Clang cross-compilation. CLAP configures the matching CMake system name and processor, propagates the target through compile and link flags, and uses static-library compiler checks so Windows executables can be built from Linux or macOS without a manual CMake toolchain file.
- CMake cache validation now detects target changes and reconfigures instead of mixing native and cross artifacts.
- Linux-to-Windows CI now smoke-tests a real CMake cross-build in addition to a direct source build.

## 0.5.0

### Added

- `clap doctor --probe` now performs real compile health checks by building minimal C and C++ programs with the selected toolchain in a temporary directory.
- doctor output now includes CMake, CTest, and Ninja versions alongside their paths, in both human and JSON modes.

## 0.4.9

### Fixed

- cached Zig toolchains are now validated by executing `zig version` and comparing it with the pinned version before use. Corrupt or replaced cache entries are ignored and can be bootstrapped again instead of poisoning every build.

## 0.4.8

### Fixed

- CMake build directories are now reconfigured when the selected compiler, compiler driver mode, or generator no longer matches the existing CMake cache, instead of silently reusing stale configuration. Explicit CMake compiler and generator overrides passed with `--cmake-arg` are respected.

## 0.4.7

### Added

- `clap cmake` and `clap test` now accept `--release` and `--debug`, mapping them to the standard CMake `Release` and `Debug` build types. CMake projects reached through `clap build .` or `clap run .` use the same controls.

## 0.4.6

### Fixed

- CMake executable execution, SBOM artifact checksums, and SBOM source paths now resolve File API paths relative to the correct top-level directories, including targets defined in subdirectories. SBOM file paths now use portable forward slashes on every platform.

## 0.4.5

### Added

- `clap run .` now works for CMake projects with one executable target, including `--` program arguments; multi-target projects can use `--cmake-target`.

## 0.4.4

### Added

- direct Ninja builds now use compiler dependency files and rebuild objects when included headers change.

## 0.4.3

### Added

- `clap clean` removes CLAP-generated `.clap-ninja` and CMake build directories;
- `clap doctor` reports resolved CMake, CTest, and Ninja paths for environment debugging.

## 0.4.2

### Added

- `clap test` configures and builds a CMake project, then runs CTest through the pinned CMake package.

## 0.4.1

### Added

- direct builds can generate `.clap-ninja/build.ninja` and compile/link through Ninja with `--ninja`, including mixed C/C++ projects;
- Windows CI now also smoke-tests direct MSVC compilation through Ninja;
- `--compile-commands` writes a clangd-compatible compilation database for direct builds, and CMake builds export one automatically.

## 0.4.0

### Added

- SPDX 2.3 SBOM generation for direct builds and CMake projects (`--sbom`);
- CMake File API metadata collection so target, source, artifact, and dependency data comes from CMake itself;
- real install/export/`find_package` CMake coverage adapted from `pr0g/cmake-examples`;
- Visual Studio MSVC discovery through `vswhere` with the correct `vcvars` environment, including CMake use;
- Windows CI smoke coverage for direct MSVC and CMake+MSVC builds.

### Fixed

- `--cmake-arg` now forwards one exact argument to CMake, so Windows paths are not mangled by POSIX shell escaping.

## 0.3.0

The first public-shaped release: CLAP is now explicitly a zero-setup C/C++ compiler frontend, not a language experiment.

### Added

- pinned Zig 0.17.1 bootstrap with SHA-256 and exact-size verification;
- safe archive extraction with path traversal checks;
- direct C, C++, and mixed C/C++ builds;
- `clap.toml` project configuration;
- `doctor`, `bootstrap`, and `init` commands;
- CMake project support through pinned Python `cmake` and `ninja` packages;
- structured `--json` output for editors and automation;
- Windows, Linux, and macOS CI, including Windows native and cross-compile smoke tests;
- bilingual documentation, runnable examples, and release packaging workflow.

### Fixed

- C sources are no longer compiled as C++ when a system compiler is used;
- relative executables now run correctly on Linux and macOS;
- Windows outputs receive `.exe` where appropriate;
- Windows fallback prefers GNU compilers before a potentially mismatched Clang/MSVC installation.

## Before 0.3.0

The repository contained a very small proof of concept and a short-lived `.clap` syntax experiment. That direction was removed: CLAP is a compiler frontend, not another programming language.
