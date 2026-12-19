"""read the fixed vocabulary of CMakeLists.txt — the source lists a cmake
tree declares literally. this is not cmake evaluation: conditionals,
generator expressions, configure-time detection and the entire scripting
language stay invisible on purpose. what is fixed vocabulary is the shape
of `set(VAR a.c b.c)`, `add_executable(name ...)`, `add_library(name ...)`
and `target_sources(name ...)`, and that is exactly the part adoption
needs: which translation units the project itself says it is made of."""
import re
import os as _os

_HOST_FALSE_BUILTINS = frozenset({"WIN32", "APPLE", "CYGWIN", "MSVC", "MINGW"})
_HOST_TRUE_BUILTINS = frozenset({"UNIX", "LINUX"})


def _scan_paren_body(text: str, open_paren: int, content_start: int = None):
    """scan the command whose '(' sits at open_paren, honoring
    double-quoted strings: parens inside quotes do not open or close
    groups. a regex like [^)]* truncates values such as
    "#if !defined(X)" at the preprocessor paren, corrupting both the
    value and everything after it in the file — libzip's zipconf
    templates carry exactly that shape. content_start marks where the
    returned body begins (defaults to just past the paren). returns
    (body, index_after_close) or None when unbalanced."""
    depth = 0
    in_quotes = False
    escaped = False
    i = open_paren
    start = open_paren + 1 if content_start is None else content_start
    while i < len(text):
        ch = text[i]
        if escaped:
            escaped = False
        elif ch == "\\" and in_quotes:
            escaped = True
        elif ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return text[start:i], i + 1
        i += 1
    return None


def _iter_command_bodies(text: str, head_pattern: str):
    """yield (name, body) for commands whose head matches head_pattern
    (capturing the variable name in group 1), scanning the argument body
    with quote-aware paren matching instead of regex truncation."""
    for match in re.finditer(head_pattern, text, re.S):
        open_paren = text.index("(", match.start())
        scanned = _scan_paren_body(text, open_paren, content_start=match.end())
        if scanned is not None:
            yield match.group(1), scanned[0]


_WINDOWS_ONLY_SYSTEM_LIBS = frozenset({
    "bcrypt", "advapi32", "ws2_32", "wsock32", "crypt32", "ncrypt",
    "dbghelp", "gdi32", "winmm", "user32", "kernel32", "shell32", "ole32",
    "oleaut32", "wininet", "shlwapi", "psapi", "iphlpapi", "secur32",
    "userenv", "comdlg32", "imm32", "msimg32", "rpcrt4", "netapi32",
    "wldap32", "normaliz", "winspool", "comctl32", "dwmapi", "uxtheme",
    "setupapi", "sspi",
})

# cmake's own spelling for system libraries: the namespaced imported
# targets find_package creates. ZLIB::ZLIB is by definition the system zlib
# the package located, so the link translation is the system library
# exactly, not a guess. shared by the target_link_libraries scan and the
# legacy directory-scoped link_libraries form.
_NAMESPACED_SYSTEM_LIBS = {
    "ZLIB::ZLIB": "z",
    "Threads::Threads": "pthread",
    # the imported-target transitive closure is cmake truth: OpenSSL::SSL's
    # interface links OpenSSL::Crypto, so a consumer spelling only
    # OpenSSL::SSL still links libcrypto — BN_* symbols resolve exactly
    # because the import chain carries it. link order is dependency order.
    "OpenSSL::SSL": ["ssl", "crypto"],
    "OpenSSL::Crypto": "crypto",
    "CURL::libcurl": "curl",
    "LibXml2::LibXml2": "xml2",
    "BZip2::BZip2": "bz2",
    "LibLZMA::LibLZMA": "lzma",
    "zstd::libzstd": "zstd",
    "zstd::libzstd_static": "zstd",
    "zstd::libzstd_shared": "zstd",
}
def _namespaced_system_libs():
    mapping = dict(_NAMESPACED_SYSTEM_LIBS)
    # Iconv::Iconv is host-conditional: glibc carries iconv inside libc and
    # no separate libiconv exists to link — the namespaced target maps to
    # nothing there. only a standalone libiconv (macOS, musl setups) earns -l.
    if any(
        _os.path.exists(_os.path.join(d, "libiconv.so")) or _os.path.exists(_os.path.join(d, "libiconv.a")) or _os.path.exists(_os.path.join(d, "libiconv.dylib"))
        for d in ("/usr/lib/x86_64-linux-gnu", "/usr/lib", "/usr/local/lib", "/lib/x86_64-linux-gnu")
    ):
        mapping["Iconv::Iconv"] = "iconv"
    return mapping


def _unquote(token: str) -> str:
    return token.strip().strip('"').strip("'")


_strip_cache = {}


def _strip_cmake_comments(text: str) -> str:
    # the probe-extraction pipeline re-evaluates the same spliced text across
    # fixpoint rounds and per-file passes — the character loop is O(n) in
    # python-speed while the texts are megabyte-scale on big trees (wt splice
    # is the canonical case), so repeated strips dominated whole adoptions.
    # keyed by content hash: big trees re-strip never, small trees pay one
    # hash they would have paid in stripping anyway.
    key = hash(text)
    cached = _strip_cache.get(key)
    if cached is not None and cached[0] == text:
        return cached[1]
    result = _strip_cmake_comments_uncached(text)
    if len(_strip_cache) > 64:
        _strip_cache.clear()
    _strip_cache[key] = (text, result)
    return result


def _strip_cmake_comments_uncached(text: str) -> str:
    """quote-aware comment stripping: # opens a cmake comment only outside
    quotes — probe epilogue values carry literal preprocessor lines
    (curl's set(_source_epilogue "#undef inline")) and a naive stripper
    eats the closing quote with them, unbalancing every line after."""
    out = []
    in_quotes = False
    bracket_depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        # bracket arguments ([[ ... ]] and their =-padded spellings) carry
        # literal text — probe sources ride in them, and their preprocessor
        # lines are content, never comments.
        if bracket_depth == 0 and ch == "[" and i + 1 < len(text) and text[i + 1] == "[":
            bracket_depth = 1
            out.append(ch)
            out.append(text[i + 1])
            i += 2
            continue
        if bracket_depth and ch == "]" and i + 1 < len(text) and text[i + 1] == "]":
            bracket_depth = 0
            out.append(ch)
            out.append(text[i + 1])
            i += 2
            continue
        if bracket_depth:
            out.append(ch)
            i += 1
            continue
        if ch == "\\" and in_quotes and i + 1 < len(text):
            out.append(ch)
            out.append(text[i + 1])
            i += 2
            continue
        if ch == '"':
            in_quotes = not in_quotes
            out.append(ch)
            i += 1
            continue
        if ch == "#" and not in_quotes:
            while i < len(text) and text[i] != "\n":
                i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def parse_cmake_sources(text: str, base_dir=None) -> list:
    """extract the union of source files named by add_executable,
    add_library and target_sources, resolving simple set()-variable
    indirection. headers are dropped (they ride along in cmake target
    declarations for IDE visibility but are never translation units),
    generator expressions and platform conditional blocks are invisible —
    partial truth written into the manifest beats a clever guess."""
    text = evaluate_cmake_fixpoint(text, join_multiline=False)
    # cmake comments are line comments; strip them before any matching.
    text = _strip_cmake_comments(text)

    variables = {}
    if base_dir is not None:
        # CMAKE_CURRENT_SOURCE_DIR anchors the tree's own absolutes — zstd
        # canonically derives every path from it. re-relativized at capture
        # time so downstream resolution sees ordinary cmake-relative paths.
        variables["CMAKE_CURRENT_SOURCE_DIR"] = [str(base_dir)]
        variables.setdefault("CMAKE_CURRENT_LIST_DIR", [str(base_dir)])
        # the binary dir mirrors the source dir in clap's in-tree build
        # shape — $<BUILD_INTERFACE:${CMAKE_CURRENT_BINARY_DIR}/../include>
        # spellings (rabbitmq-c's public surface) resolve to the same root
        # the source-dir spelling does, which is what an in-tree build
        # means. generated headers that genuinely live under a build root
        # land in the generated-header pipeline instead.
        variables.setdefault("CMAKE_CURRENT_BINARY_DIR", [str(base_dir)])
        variables.setdefault("CMAKE_BINARY_DIR", [str(base_dir)])
        variables.setdefault("PROJECT_BINARY_DIR", [str(base_dir)])
        variables["CMAKE_SOURCE_DIR"] = [str(base_dir)]
        variables["PROJECT_SOURCE_DIR"] = [str(base_dir)]

    def expand_embedded(token: str, depth: int = 0) -> str:
        """embedded ${VAR} inside a larger token — paths are canonically
        spelled ${ZSTD_SOURCE_DIR}/lib, and a token that is partly variable
        is invisible to whole-token resolution. bounded iteration because
        variables nest."""
        if depth > 5:
            return token
        match = re.search(r"\$\{([A-Za-z0-9_+-]+)\}", token)
        if not match:
            return token
        values = variables.get(match.group(1))
        if not values or len(values) != 1:
            return token
        return expand_embedded(token[:match.start()] + values[0] + token[match.end():], depth + 1)

    for name, body in _iter_command_bodies(text, r"(?im)^\s*set\s*\(\s*([A-Za-z0-9_+-]+)\s+"):

        items = []
        for token in re.split(r"\s+", body.strip()):
            token = _unquote(token)
            if token == "${" + name + "}":
                # accumulation idiom: set(VAR ${VAR} x.c) appends — the
                # prior value participates instead of vanishing.
                items.extend(variables.get(name, []))
                continue
            token = expand_embedded(token)
            if token and not token.startswith("$") and re.match(r"^[A-Za-z0-9_./+=*?:-]+$", token):
                items.append(token)
        variables[name] = items
    # list(APPEND VAR ...) is the other half of cmake's list-building
    # vocabulary — libuv and half the ecosystem compose source lists this
    # way. APPEND merges into the accumulated value, exactly like the
    # self-referential set() idiom.
    for match in re.finditer(r"(?im)^\s*list\s*\(\s*APPEND\s+([A-Za-z0-9_+-]+)\s+([^)]*?)\)", text, re.S):
        lname = match.group(1)
        for token in re.split(r"\s+", match.group(2).strip()):
            token = _unquote(token)
            if token and not token.startswith("$") and re.match(r"^[A-Za-z0-9_./+=*?:-]+$", token):
                variables.setdefault(lname, [])
                if token not in variables[lname]:
                    variables[lname].append(token)

    # file(GLOB VAR pattern...) — globbing is deterministic at adoption
    # time: the tree on disk is the truth the pattern matches against.
    # zstd composes its entire library this way. results normalize to
    # cmake-file-relative posix paths so downstream resolution is uniform.
    if base_dir is not None:
        import glob as _glob
        import posixpath as _posix
        for match in re.finditer(r"(?im)^\s*file\s*\(\s*GLOB\s+([A-Za-z0-9_+-]+)\s+([^)]*?)\)", text, re.S):
            gname = match.group(1)
            hits = []
            for token in re.split(r"\s+", match.group(2).strip()):
                token = expand_embedded(_unquote(token))
                if not token or token.startswith("$"):
                    continue
                pattern = token
                if not _posix.isabs(pattern):
                    pattern = str(base_dir) + "/" + pattern
                for hit in sorted(_glob.glob(pattern)):
                    try:
                        rel = _posix.relpath(_posix.normpath(hit.replace("\\\\", "/")), str(base_dir).replace("\\\\", "/"))
                    except ValueError:
                        continue
                    hits.append(rel)
            if hits:
                variables[gname] = hits

    def resolve(token: str, depth: int = 0):
        """a token is a literal path, a ${VAR} reference, or a bare variable
        name — cmake accepts all three. bounded recursion because variables
        can reference variables."""
        if depth > 5:
            return []
        token = _unquote(token)
        ref = re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", token)
        if ref:
            return flatten(resolve(item, depth + 1) for item in variables.get(ref.group(1), []))
        if token in variables:
            return flatten(resolve(item, depth + 1) for item in variables[token])
        if token.startswith("$"):
            return []  # generator expressions and unknown expansions
        return [token]

    def flatten(lists):
        out = []
        for sub in lists:
            out.extend(sub)
        return out

    sources = []
    seen = set()

    def add(tokens):
        for token in tokens:
            for item in resolve(token):
                lower = item.lower()
                if not re.search(r"\.(c|cc|cpp|cxx|c\+\+)$", lower):
                    continue  # headers ride along in cmake lists but never compile
                if item not in seen:
                    seen.add(item)
                    sources.append(item)

    skip_keywords = {"static", "shared", "module", "object", "interface", "imported",
                     "alias", "unknown", "executable", "win32", "macosx_bundle", "private",
                     "public", "interface", "exclude_from_all"}
    for macro in ("add_executable", "add_library"):
        for match in re.finditer(macro + r"\s*\((.*?)\)", text, re.S | re.I):
            body = match.group(1)
            tokens = [_unquote(tok) for tok in re.split(r"\s+", body.strip()) if tok.strip()]
            # the first token is the target name; keywords follow before the files.
            rest = [tok for tok in tokens[1:] if tok.lower() not in skip_keywords]
            add(rest)
    for match in re.finditer(r"target_sources\s*\((.*?)\)", text, re.S | re.I):
        body = match.group(1)
        tokens = [_unquote(tok) for tok in re.split(r"\s+", body.strip()) if tok.strip()]
        rest = [tok for tok in tokens[1:] if tok.lower() not in skip_keywords]
        add(rest)
    return sources

def extract_cmake_functions(text: str) -> dict:
    """user-defined function/macro vocabulary: {name: (params, body)}.
    googletest's cxx_library and fmt's add_module_library are the canonical
    shapes — fixed-vocabulary translation cannot see targets created inside
    a call it cannot inline."""
    import re as _re
    functions = {}
    pattern = _re.compile(
        r"(?im)^\s*(?:function|macro)\s*\(\s*([A-Za-z0-9_+-]+)\s*([^)]*)\)(.*?)^\s*end(?:function|macro)\s*\(",
        _re.S,
    )
    for match in pattern.finditer(text):
        name = match.group(1).lower()
        params = [p for p in _re.split(r"\s+", match.group(2).strip()) if p]
        # macro-ness is semantic, not stylistic: a macro executes in the
        # caller's scope, so its PARENT_SCOPE writes at file top level are
        # real cross-file exports (lws's exports_to_parent_scope), while a
        # function's are caller-visible returns inside the same stream. the
        # invocation site cannot tell them apart — the keyword lives only
        # in the definition — so the vocabulary carries it.
        is_macro = bool(_re.match(r"(?im)^\s*macro\s*\(", match.group(0)))
        functions[name] = (params, match.group(3), is_macro)
    return functions



def _cmake_intmath_tree(expr_text):
    """parse a cmake math(EXPR) expression into an AST with integer division:
    cmake truncates / exactly like C, where python's float division would
    silently drift (1/10 must be 0, never 0.1)."""
    import ast as _ast_im
    tree = _ast_im.parse(re.sub(r"\s+", " ", expr_text.strip()), mode="eval")

    class _intdiv(_ast_im.NodeTransformer):
        def visit_BinOp(self, node):
            self.generic_visit(node)
            if isinstance(node.op, _ast_im.Div):
                node.op = _ast_im.FloorDiv()
            return node

    return _intdiv().visit(tree)


def substitute_cmake_sequential(text: str, base_dir=None, preset=None) -> str:
    """cmake is imperative: a variable's value at a use site is whatever the
    assignments ABOVE it produced. flat capture + global substitution gets
    loop-derived chains wrong — every unrolled iteration reassigns FILE_UL
    and HAVE_FILE_DEF before its own use, so substituting the final captured
    value backwards mislabels every probe but the last (libevent's
    CHECK_INCLUDE_FILE_CONCAT chain exactly). this pass walks the text in
    order, tracks the fixed-vocabulary assignments (set, string TOUPPER /
    REGEX REPLACE / STRIP) and rewrites ${VAR} uses with the CURRENT value —
    the exact sequential semantics for straight-line cmake."""
    import re as _re

    variables = {}
    if preset:
        for preset_key, preset_value in preset.items():
            # cmake lists are ;-joined strings in scalar context — the walk
            # keeps list shape internally, so split the seeding the same way
            # a set() would parse it.
            if isinstance(preset_value, list):
                variables[preset_key] = list(preset_value)
            elif isinstance(preset_value, bool):
                variables[preset_key] = ["1" if preset_value else ""]
            else:
                variables[preset_key] = str(preset_value).split(";") if ";" in str(preset_value) else str(preset_value)
    if base_dir is not None:
        # the tree's own anchors are static truth at adoption time — curl's
        # try_compile paths spell ${PROJECT_SOURCE_DIR}/CMake/CurlTests.c.
        # these are approximation fallback only: cmake truth scopes
        # PROJECT_SOURCE_DIR at the project() directory — the tree root for
        # the overwhelming majority — and a caller carrying the evaluated
        # vocabulary in preset_vars knows better than the file-local guess.
        # the vocabulary is list-typed everywhere in this capture — a bare
        # string seeds len() of the string itself as the element count, and
        # expand_embedded reads len != 1 as an unembeddable list: the anchor
        # then survives verbatim into glob patterns, which the pattern
        # filter drops as a non-path, and every ${CMAKE_CURRENT_SOURCE_DIR}
        # derived source list (lz4's whole tree) silences to zero targets.
        anchor = str(base_dir)
        variables.setdefault("PROJECT_SOURCE_DIR", [anchor])
        variables.setdefault("CMAKE_SOURCE_DIR", [anchor])
        variables.setdefault("CMAKE_CURRENT_SOURCE_DIR", [anchor])
        variables.setdefault("CMAKE_CURRENT_LIST_DIR", [anchor])
        variables.setdefault("PROJECT_BINARY_DIR", [anchor])
        variables.setdefault("CMAKE_BINARY_DIR", [anchor])
        # the binary dir is the source tree in adoption exactly like the
        # source anchors — configure outputs spell
        # ${CMAKE_CURRENT_BINARY_DIR}/zconf.h as their canonical output
        # path, and an unexpanded reference there drops the pair entirely.
        variables.setdefault("CMAKE_CURRENT_BINARY_DIR", [anchor])
    # project(x VERSION a.b.c) decomposes into the fixed version family —
    # the same vocabulary capture_cmake_variables seeds, and the version
    # chains compute from exactly these scalars (nghttp2's HexVersion reads
    # PROJECT_VERSION_MAJOR/MINOR/PATCH as its function arguments after
    # inlining).
    proj = _re.search(r'(?im)^\s*project\s*\(\s*"?([A-Za-z0-9_]+)"?[^)]*?VERSION\s+"?([0-9]+)\.([0-9]+)(?:\.([0-9]+))?"?', text, _re.S)
    if proj:
        variables["PROJECT_NAME"] = proj.group(1)
        variables["PROJECT_VERSION_MAJOR"] = proj.group(2)
        variables["PROJECT_VERSION_MINOR"] = proj.group(3)
        variables["PROJECT_VERSION_PATCH"] = proj.group(4) or "0"
        variables["PROJECT_VERSION"] = proj.group(2) + "." + proj.group(3) + "." + (proj.group(4) or "0")
    # cmake names the source/binary roots after the project itself —
    # curl's probe include path is ${CURL_SOURCE_DIR}/include verbatim, and
    # the type probe carrying the project's own headers compiles only when
    # the root resolves. the name exists whether or not VERSION is spelled
    # (curl's project(CURL C) carries none), so the seeding is independent.
    proj_name = _re.search(r'(?im)^\s*project\s*\(\s*"?([A-Za-z0-9_]+)"?', text)
    if proj_name:
        anchor_val = variables.get("CMAKE_SOURCE_DIR")
        if anchor_val:
            variables[proj_name.group(1).upper() + "_SOURCE_DIR"] = anchor_val
            variables[proj_name.group(1) + "_SOURCE_DIR"] = anchor_val
        variables.setdefault("PROJECT_NAME", proj_name.group(1))
    out_lines = []
    # the value pattern must tolerate close-parens inside quoted strings —
    # probe-source accumulation spells `int main() {` inside the quotes
    # (c-ares's CARES_TYPE_EXISTS builds exactly this), and a naked [^)]
    # stops at the first paren, silently dropping the assignment and
    # truncating every downstream probe at the includes. the alternation
    # consumes quoted sections whole before scanning for the terminator.
    assign_re = _re.compile(
        r'^\s*set\s*\(\s*\"?([A-Za-z0-9_+-]+)\"?\s+((?:[^")]|"[^"]*")*?)\)\s*$', _re.I
    )
    toupper_re = _re.compile(
        r'^\s*string\s*\(\s*TOUPPER\s+"?([^")\s]+)"?\s+"?([A-Za-z0-9_+-]+)"?\s*\)\s*$', _re.I
    )
    regex_re = _re.compile(
        r'^\s*string\s*\(\s*REGEX\s+REPLACE\s+"?([^")\s]+)"?\s+"?([^")\s]*)"?\s+"?([A-Za-z0-9_+-]+)"?\s+([^)]*?)\)\s*$', _re.I
    )
    strip_re = _re.compile(
        r'^\s*string\s*\(\s*STRIP\s+(\S+)\s+"?([A-Za-z0-9_+-]+)"?\s*\)\s*$', _re.I
    )
    append_re = _re.compile(
        r'^\s*list\s*\(\s*APPEND\s+"?([A-Za-z0-9_+-]+)"?\s+([^)]*?)\)\s*$', _re.I
    )
    insert_re = _re.compile(
        r'^\s*list\s*\(\s*INSERT\s+"?([A-Za-z0-9_+-]+)"?\s+(\S+)\s+([^)]*?)\)\s*$', _re.I
    )
    var_ref = _re.compile(r"\$\{([A-Za-z0-9_+-]+)\}")

    # names the text itself assigns are position-bound cmake state: before
    # their first assignment they are undefined, and cmake expands undefined
    # variables to EMPTY — never to the literal reference spelling. the
    # self-referential accumulation idiom (set(EVENT_INCLUDES
    # ${EVENT_INCLUDES} fcntl.h)) bootstraps exactly on that truth: the first
    # expansion is empty and the chain accumulates cleanly, while preserving
    # the reference poisons the variable's own state forever. names the text
    # never assigns stay preserved — they are external vocabulary (toolchain
    # or environment) the substitution honestly cannot know.
    text_assigned_names = set()
    for _assign_scan in _re.finditer(r'(?im)^\s*(?:set|option)\s*\(\s*"?([A-Za-z0-9_+-]+)"?', text):
        text_assigned_names.add(_assign_scan.group(1))

    loop_mutated_names = set()

    def subst(line):
        # quote parity tracked incrementally: matches arrive left-to-right,
        # so the scan position only ever moves forward — re-counting the
        # prefix at every reference is quadratic on the megabyte lines
        # inlined macro expansions produce (abseil's hundred-reference
        # source lists made substitution dominate adoption wall-clock).
        scan_state = [0, 0]  # position, quote count

        def _expand_nested(value_text, depth=0):
            # cmake expands recursively: a captured value carrying its own
            # embedded references resolves them against the state at the USE
            # site — mbedtls derives its target names as
            # "${MBEDTLS_TARGET_PREFIX}mbedtls" where the prefix is
            # text-assigned-later vocabulary expanding empty by default.
            if depth > 4 or "${" not in value_text:
                return value_text

            def repl_nested(inner):
                inner_name = inner.group(1)
                if inner_name in variables:
                    inner_value = variables[inner_name]
                    scalar = " ".join(inner_value) if isinstance(inner_value, list) else inner_value
                    return _expand_nested(scalar, depth + 1)
                if inner_name in text_assigned_names:
                    return ""
                # a nested reference the text never assigns is default-build
                # empty in cmake truth — MBEDTLS_TARGET_PREFIX-style -D knobs
                # — because nothing downstream can rescue a literal
                # reference spelling either: target names carrying one match
                # nothing, and source paths carrying one exist nowhere.
                return ""

            return var_ref.sub(repl_nested, value_text)

        def repl(match):
            if match.group(1) not in variables:
                if match.group(1) in loop_mutated_names:
                    # defined but honestly unknowable in straight-line order —
                    # never the undefined-expands-empty rule, never the
                    # literal-reference corruption: the reference passes
                    # through for the post-unroll pass to thread.
                    return match.group(0)
                if match.group(1) in text_assigned_names:
                    return ""
                return match.group(0)
            value = variables[match.group(1)]
            # cmake expands a list semicolon-joined inside quotes and as
            # separate tokens outside — check_symbol_exists("x" "${INCLUDES}")
            # reads the first form, so the joiner depends on quote context.
            pos, quotes = scan_state
            start = match.start()
            if start < pos:
                # defensive: matches never move backwards, but if one ever
                # did the honest answer is a fresh count of the prefix.
                inside_quotes = line[:start].count('"') % 2 == 1
            else:
                quotes += line.count('"', pos, start)
                scan_state[0] = match.end()
                scan_state[1] = quotes
                inside_quotes = quotes % 2 == 1
            if isinstance(value, list):
                return _expand_nested((";" if inside_quotes else " ").join(value))
            return _expand_nested(value)
        return var_ref.sub(repl, line)

    def as_scalar(val):
        return " ".join(val) if isinstance(val, list) else val

    # cmake strings span lines inside quotes — a set() whose value opens a
    # quote continues until it closes, and evaluating line-by-line would
    # never complete the assignment (curl's epilogue accumulation builds
    # exactly such multi-line values). join into logical lines first; the
    # newline inside the value is literal cmake content, preserved as \n.
    logical_lines = []
    pending = None

    def _unescaped_quote_count(raw_text):
        # escaped quotes (\") are string content, not delimiters — probe
        # epilogues and regex strings carry them constantly, and counting
        # them as delimiters flips the parity state for every line after:
        # the derive-a-name TOUPPER chains then sit inside a mega-line the
        # line-anchored matchers never see (libevent's SYMNAME_UPPER chain
        # lowercase-corrupted exactly this way).
        count = 0
        index = 0
        while index < len(raw_text):
            if raw_text[index] == "\\":
                index += 2
                continue
            if raw_text[index] == '"':
                count += 1
            index += 1
        return count

    def _line_scan_state(raw_text, in_quotes, depth):
        index = 0
        while index < len(raw_text):
            ch = raw_text[index]
            if ch == "\\":
                index += 2
                continue
            if ch == '"':
                in_quotes = not in_quotes
            elif not in_quotes:
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
            index += 1
        return in_quotes, depth

    import re as _re_cmdshape
    in_quotes = False
    depth = 0
    for raw in text.splitlines():
        if pending is not None:
            pending += "\n" + raw
            in_quotes, depth = _line_scan_state(raw, in_quotes, depth)
            if (not in_quotes and depth <= 0) or pending.count("\n") > 24:
                logical_lines.append(pending)
                pending = None
                depth = 0
            continue
        in_quotes, depth = _line_scan_state(raw, False, 0)
        opens_command = _re_cmdshape.match(r"^\s*[A-Za-z_][A-Za-z0-9_]*\s*\(", raw) is not None
        if in_quotes or (depth > 0 and opens_command):
            pending = raw
            continue
        depth = 0
        logical_lines.append(raw)
    if pending is not None:
        logical_lines.append(pending)

    # rolled foreach bodies are loop templates, not straight-line cmake:
    # the loop variable is unbound until iteration, and every other reference
    # inside reads the iteration-time value, not the pre-loop one. expanding
    # either backwards bakes the pre-loop state into every copy the unroller
    # later replays — c-ares's CARES_TYPE_EXISTS accumulation lost exactly
    # this way, each iteration starting from the same baked base so the
    # probe translation unit never accumulated its headers. the body passes
    # through unsubstituted and unassigned; the post-unroll pass sees the
    # replayed copies with literal loop variables and threads them in
    # program order, which is cmake's own execution exactly.
    foreach_frames = []
    if_frames = []
    foreach_open = _re.compile(r"^\s*foreach\s*\(", _re.I)
    foreach_close = _re.compile(r"^\s*endforeach\s*\(", _re.I)
    mutation_re = _re.compile(
        r"^\s*(?:set|option)\s*\(\s*\"?([A-Za-z0-9_+-]+)\"?|"
        r"^\s*list\s*\(\s*APPEND\s+\"?([A-Za-z0-9_+-]+)\"?|"
        r"^\s*string\s*\([^)]*?([A-Za-z0-9_+-]+)\s*\)\s*$", _re.I
    )


    def _truthy_scalar(val):
        if isinstance(val, list):
            val = val[0] if val else ""
        text = str(val).strip()
        if not text:
            return False
        if text.upper() in ("0", "OFF", "FALSE", "NO", "NOTFOUND", "N", "IGNORE"):
            return False
        if text.endswith("-NOTFOUND"):
            return False
        return True

    def eval_static_condition(expr):
        """the statically-decidable subset of cmake's if() language, evaluated
        against the running variable state: bare-name truth, quoted literals,
        NOT, AND/OR, DEFINED, IS_ABSOLUTE, STREQUAL/EQUAL/MATCHES over literal
        operands. returns True/False when the verdict is exact, None when any
        operand is honestly unknowable — the caller then keeps the historical
        pass-through rather than guessing a branch."""
        expr = expr.strip()
        if not expr:
            return None
        # parenthesized subexpressions evaluate recursively; strip one pair at a time.
        while expr.startswith("(") and expr.endswith(")"):
            depth_check = 0
            balanced_outer = True
            for idx_c, ch_c in enumerate(expr):
                if ch_c == "(":
                    depth_check += 1
                elif ch_c == ")":
                    depth_check -= 1
                    if depth_check == 0 and idx_c != len(expr) - 1:
                        balanced_outer = False
                        break
            if not balanced_outer:
                break
            expr = expr[1:-1].strip()
        # AND/OR split at top level — cmake evaluates left-to-right with equal
        # precedence, and a single unknown operand poisons only its own chain.
        if "(" in expr or ")" in expr:
            # nested parenthesization mixed with operators is outside the
            # static subset — the naive split would misread the grouping.
            return None
        for op in (" OR ", " AND "):
            tokens = expr.split(" ")
            upper_tokens = [t.upper() for t in tokens]
            if op.strip() in upper_tokens:
                groups = [[]]
                for tok in tokens:
                    if tok.upper() == op.strip() and tok not in ("(", ")"):
                        groups.append([])
                    else:
                        groups[-1].append(tok)
                verdicts = [eval_static_condition(" ".join(g)) for g in groups if g]
                if not verdicts:
                    return None
                if op.strip() == "OR":
                    if any(v is True for v in verdicts):
                        # an unknown sibling cannot flip a proven true in OR
                        return True
                    if all(v is False for v in verdicts):
                        return False
                    return None
                else:
                    if any(v is False for v in verdicts):
                        return False
                    if all(v is True for v in verdicts):
                        return True
                    return None
        if expr.upper().startswith("NOT "):
            inner = eval_static_condition(expr[4:].strip())
            return None if inner is None else (not inner)
        m_def = _re.match(r'(?is)^DEFINED\s+(?:CACHE\s*\(\s*)?([A-Za-z0-9_+-]+)\s*\)?\s*$', expr)
        if m_def:
            return m_def.group(1) in variables or m_def.group(1) in text_assigned_names
        m_abs = _re.match(r'(?is)^IS_ABSOLUTE\s+"?([^"\s]+)"?\s*$', expr)
        if m_abs:
            import os as _os_abs
            return _os_abs.path.isabs(m_abs.group(1))
        m_cmp = _re.match(r'(?is)^"?([^"\s]+)"?\s+(STREQUAL|EQUAL|MATCHES)\s+"?([^"\s]+)"?\s*$', expr)
        if m_cmp:
            left, op_kind, right = m_cmp.group(1), m_cmp.group(2).upper(), m_cmp.group(3)
            # a bare word that names a known variable reads its value; a word
            # that names nothing is the literal string itself in cmake truth.
            def _operand(word):
                if word in variables:
                    held = variables[word]
                    return ";".join(held) if isinstance(held, list) else str(held)
                if word in text_assigned_names:
                    return ""
                return word
            left = _operand(left)
            right = _operand(right)
            if op_kind == "STREQUAL":
                return left == right
            if op_kind == "EQUAL":
                try:
                    return int(left) == int(right)
                except (ValueError, TypeError):
                    return False
            if op_kind == "MATCHES":
                try:
                    return _re.search(right, left) is not None
                except _re.error:
                    return None
        # single-token truth: variable lookup first, then literal constants.
        token = expr.strip().strip('"')
        if token in variables:
            return _truthy_scalar(variables[token])
        if token in text_assigned_names:
            return False
        if token and not token.startswith("$"):
            if token.upper() in ("ON", "OFF", "TRUE", "FALSE", "YES", "NO", "0", "1", "NOTFOUND", "N", "IGNORE") or token.endswith("-NOTFOUND"):
                return _truthy_scalar(token)
            # host-platform vocabulary is configure-time truth cmake itself
            # evaluates identically — WIN32/MSVC are simply false on a posix
            # host, and treating them as unknowable keeps every posix branch
            # of a cross-platform tree in the unprovable half forever.
            import sys as _hostsys
            _posix = not _hostsys.platform.startswith("win")
            host_truth = {
                "WIN32": not _posix, "MSVC": False, "MINGW": False,
                "MSYS": False, "CYGWIN": False, "UNIX": _posix,
                "APPLE": _hostsys.platform == "darwin", "LINUX": _posix and _hostsys.platform.startswith("linux"),
            }
            if token in host_truth:
                return host_truth[token]
            return None
        return None

    for raw_line in logical_lines:
        if foreach_open.match(raw_line):
            foreach_frames.append(set())
            out_lines.append(raw_line)
            continue
        if foreach_close.match(raw_line):
            # a variable mutated inside a rolled loop has no knowable
            # post-loop value in straight-line order — the loop replay
            # belongs to the unroller, and baking the pre-loop state into
            # post-loop uses corrupts the accumulation chain exactly like
            # expanding inside the body does (c-ares's tail-set picked up
            # the base includes and dropped the loop's contribution). the
            # honest state after endforeach is unknown: forget the variable
            # and let the post-unroll pass thread the replayed copies.
            if foreach_frames:
                mutated = foreach_frames.pop()
                for _mutated_name in mutated:
                    variables.pop(_mutated_name, None)
                    loop_mutated_names.add(_mutated_name)
            out_lines.append(raw_line)
            continue
        if foreach_frames:
            for _mut in mutation_re.finditer(raw_line):
                _mut_name = next((g for g in _mut.groups() if g), None)
                if _mut_name:
                    for _frame in foreach_frames:
                        _frame.add(_mut_name)
            out_lines.append(raw_line)
            continue
        m_if_open = _re.match(r"^\s*if\s*\((.*)\)\s*$", raw_line, _re.I)
        if m_if_open and not raw_line.strip().lower().startswith(("elseif",)):
            cond_expr = subst(m_if_open.group(1))
            verdict = eval_static_condition(cond_expr)
            parent_false = any(_fr["active"] is False for _fr in if_frames)
            parent_unknown = any(_fr["active"] is None for _fr in if_frames)
            if parent_false:
                if_frames.append({"active": False, "taken": True, "parent_false": True})
            elif verdict is None or parent_unknown:
                if_frames.append({"active": None if not parent_false else False, "taken": None, "parent_false": False})
            else:
                if_frames.append({"active": bool(verdict), "taken": bool(verdict), "parent_false": False})
            out_lines.append(raw_line)
            continue
        if _re.match(r"^\s*elseif\s*\((.*)\)\s*$", raw_line, _re.I) and if_frames:
            frame = if_frames[-1]
            if frame.get("parent_false") or frame["taken"] is True:
                frame["active"] = False if frame["taken"] is not None else None
            else:
                cond_expr = subst(_re.match(r"^\s*elseif\s*\((.*)\)\s*$", raw_line, _re.I).group(1))
                verdict = eval_static_condition(cond_expr)
                if verdict is None or frame["taken"] is None:
                    frame["active"] = None
                else:
                    frame["active"] = bool(verdict)
                    frame["taken"] = bool(verdict)
            out_lines.append(raw_line)
            continue
        if _re.match(r"^\s*else\s*\(", raw_line, _re.I) and if_frames:
            frame = if_frames[-1]
            if frame.get("parent_false"):
                frame["active"] = False
            elif frame["taken"] is None:
                frame["active"] = None
            elif frame["taken"]:
                frame["active"] = False
            else:
                frame["active"] = True
                frame["taken"] = True
            out_lines.append(raw_line)
            continue
        if _re.match(r"^\s*endif\s*\(", raw_line, _re.I) and if_frames:
            if_frames.pop()
            out_lines.append(raw_line)
            continue
        if any(_fr["active"] is False for _fr in if_frames):
            # the region verdict is statically exact and negative: cmake never
            # executes these lines, so neither their assignments nor their
            # expansions may touch the running state. the text passes through
            # unsubstituted — downstream readers still see the tree shape, but
            # the variable state threads only what truly executes.
            out_lines.append(raw_line)
            continue
        line = subst(raw_line)
        match = assign_re.match(line)
        if match and "${" + match.group(1) + "}" in match.group(2):
            # a self-reference surviving substitution means the variable's
            # state was honestly unknowable at this point (loop-mutated,
            # forgotten at endforeach) — recording the pieces would bake
            # the literal reference into the variable's own value and
            # poison every later expansion. leave it unassigned: the
            # post-unroll pass threads the real chain.
            out_lines.append(line)
            continue
        if match:
            body = match.group(2).strip()
            keywords = {"CACHE", "STRING", "BOOL", "PATH", "FILEPATH", "FORCE", "INTERNAL", "PARENT_SCOPE"}
            # quote-aware tokenization: a quoted string with spaces is ONE
            # value in cmake (curl's epilogue lines carry exactly those),
            # while bare whitespace separates list items.
            pieces = []
            current = ""
            in_quotes = False
            for ch in body:
                if ch == '"':
                    in_quotes = not in_quotes
                    continue
                if ch in " \t" and not in_quotes:
                    if current:
                        pieces.append(current)
                        current = ""
                    continue
                current += ch
            if current:
                pieces.append(current)
            if "CACHE" in pieces:
                # the cache form — set(VAR value CACHE TYPE "docstring") —
                # carries metadata past the CACHE keyword, never value
                # items. truncating at the keyword is the only honest read:
                # the docstring words ("qpl available on system") are not
                # list elements, and leaking them into the tracked value
                # poisons every downstream substitution with prose.
                pieces = pieces[:pieces.index("CACHE")]
            pieces = [p for p in pieces if p not in keywords]
            variables[match.group(1)] = pieces
            out_lines.append(line)
            continue
        match = append_re.match(line)
        if match:
            pieces = [p for p in match.group(2).strip().strip('"').split() if p]
            current = variables.get(match.group(1), [])
            if not isinstance(current, list):
                current = [current] if current else []
            for piece in pieces:
                if piece not in current:
                    current.append(piece)
            variables[match.group(1)] = current
            out_lines.append(line)
            continue
        match = insert_re.match(line)
        if match:
            # list(INSERT var pos pieces...) — the position is almost always
            # 0 in practice (dependency ordering); the honest reading inserts
            # there, and an out-of-range position appends exactly like cmake.
            try:
                pos = int(match.group(2))
            except ValueError:
                pos = 0
            pieces = [p for p in match.group(3).strip().strip('"').split() if p]
            current = variables.get(match.group(1), [])
            if not isinstance(current, list):
                current = [current] if current else []
            for piece in reversed(pieces):
                if piece in current:
                    continue
                if 0 <= pos <= len(current):
                    current.insert(pos, piece)
                else:
                    current.append(piece)
            variables[match.group(1)] = current
            out_lines.append(line)
            continue
        match = toupper_re.match(line)
        if match:
            toupper_input = match.group(1).strip().strip('"')
            # a variable-referenced input is not static text: uppercasing the
            # literal spelling ${SYMNAME} is a no-op that stores the reference
            # itself as the value, and every downstream expansion then reads
            # the loop variable RAW where cmake reads it uppercased — the
            # derive-a-name chain (libevent's SYMNAME_UPPER) lowercase-corrupts
            # exactly this way. skipping keeps the reference intact for the
            # post-unroll pass, where the input is a literal per iteration.
            if not toupper_input.startswith("$"):
                variables[match.group(2)] = [toupper_input.upper()]
            out_lines.append(line)
            continue
        match = regex_re.match(line)
        if match:
            pattern, replacement, out_var = match.group(1), match.group(2), match.group(3)
            input_text = match.group(4).strip().strip('"')
            try:
                variables[out_var] = [_re.sub(pattern, replacement, input_text)]
            except _re.error:
                pass
            out_lines.append(line)
            continue
        match = strip_re.match(line)
        if match:
            variables[match.group(2)] = [as_scalar(variables.get(match.group(2), match.group(1))).strip()]
            out_lines.append(line)
            continue
        # string(REPLACE match replace out input) — plain literal replacement,
        # not a regex: cmake truth replaces every occurrence byte-exactly.
        # libzip's generate_command_table escapes its source list for the -D
        # handoff through exactly this command (string(REPLACE ";" "\;"
        # SOURCES_ABS_ESCAPED ...)), and without the execution the variable
        # never binds — the whole codegen chain downstream reads empty.
        replace_match = _re.match(
            r'^\s*string\s*\(\s*REPLACE\s+"([^"]*)"\s+"((?:\\.|[^"])*)"\s+"?([A-Za-z0-9_+-]+)"?\s+([^)]*?)\)\s*$', line, _re.I
        )
        if replace_match:
            needle = replace_match.group(1)
            replacement = replace_match.group(2)
            out_var = replace_match.group(3)
            input_text = replace_match.group(4).strip().strip('"')
            if needle:
                variables[out_var] = [input_text.replace(needle, replacement)]
            out_lines.append(line)
            continue
        # math(EXPR var "expr") — integer arithmetic over the running state.
        # the unrolled-loop accumulation chains (nghttp2's HexVersion nibble
        # walk) compute per-iteration values exactly this way, and a capture
        # blind to the arithmetic leaves the accumulator stuck at its seed.
        math_match = _re.match(r'^\s*math\s*\(\s*EXPR\s+"?([A-Za-z0-9_+-]+)"?\s+"([^"]+)"(?:\s+OUTPUT_FORMAT\s+(HEXADECIMAL|DECIMAL))?\s*\)\s*$', line, _re.I)
        if math_match:
            expr_text = math_match.group(2)
            # cmake expands variables inside the expression before evaluating
            # it — libde265's NUMERIC_VERSION chain spells ${_maj_bcd} over
            # values math itself just computed. substitution against the
            # running state is exact for the integer literals this gate then
            # admits; anything still holding a reference simply never enters.
            def _math_subst(match):
                held = variables.get(match.group(1))
                if held and len(held) == 1 and _re.match(r"^-?[0-9]+$", held[0]):
                    return held[0]
                return match.group(0)
            expr_text = _re.sub(r"\$\{([A-Za-z0-9_+-]+)\}", _math_subst, expr_text)
            if _re.match(r"^[0-9+\-*/%()\s<>&|^~]+$", expr_text):
                try:
                    import ast as _ast_math
                    tree_math = _ast_math.parse(expr_text.strip(), mode="eval")
                    allowed_math = (_ast_math.Expression, _ast_math.BinOp, _ast_math.UnaryOp, _ast_math.Constant,
                                    _ast_math.Add, _ast_math.Sub, _ast_math.Mult, _ast_math.Div, _ast_math.Mod,
                                    _ast_math.LShift, _ast_math.RShift, _ast_math.BitAnd, _ast_math.BitOr,
                                    _ast_math.BitXor, _ast_math.Invert, _ast_math.USub, _ast_math.UAdd,
                                    _ast_math.FloorDiv, _ast_math.Pow)
                    if all(isinstance(node, allowed_math) for node in _ast_math.walk(tree_math)):
                        # cmake math division is integer division — the / in
                        # the BCD chains means trunc exactly like C, and
                        # python's float / would silently drift the result.
                        class _intdiv(_ast_math.NodeTransformer):
                            def visit_BinOp(self, node):
                                self.generic_visit(node)
                                if isinstance(node.op, _ast_math.Div):
                                    node.op = _ast_math.FloorDiv()
                                return node
                        tree_math = _intdiv().visit(tree_math)
                        value = eval(compile(tree_math, "<math>", "eval"), {"__builtins__": {}}, {})
                        if math_match.group(3) and math_match.group(3).upper() == "HEXADECIMAL":
                            variables[math_match.group(1)] = [hex(int(value))]
                        else:
                            variables[math_match.group(1)] = [str(int(value))]
                except Exception:
                    pass
            out_lines.append(line)
            continue
        # string(SUBSTRING "input" index length outvar) — literal slicing over
        # the running state; the hex-digit extraction of the version chains
        # is the canonical shape.
        substr_match = _re.match(
            r'^\s*string\s*\(\s*SUBSTRING\s+"([^"]*)"\s+(-?\d+)\s+(-?\d+)\s+"?([A-Za-z0-9_+-]+)"?\s*\)\s*$',
            line, _re.I,
        )
        if substr_match:
            source_text = substr_match.group(1)
            start_idx = int(substr_match.group(2))
            length = int(substr_match.group(3))
            variables[substr_match.group(4)] = [source_text[start_idx:start_idx + length]]
            out_lines.append(line)
            continue
        out_lines.append(line)
    return "\n".join(out_lines)

def eval_cmake_parse_arguments(text: str) -> str:
    """cmake_parse_arguments is fixed cmake vocabulary, not project scripting:
    cmake_parse_arguments(PFX "options" "one-value" "multi-value" args...)
    binds PFX_<option> TRUE/FALSE, PFX_<key> to the value or value list, and
    PFX_UNPARSED_ARGUMENTS to the rest. after function inlining the call
    sites carry literal tokens, so the parse is static and exact — fmt's
    add_module_library dispatches its fallback sources through exactly this
    command. keywords missing from the invocation bind empty, matching the
    module's own semantics."""
    import re as _re

    def _parse(match):
        # comments are legal inside the invocation itself — libevent's
        # add_event_library documents each list inline ("VERSION" # One val)
        # and the words are not tokens.
        args_text = _strip_cmake_comments(match.group(1))
        tokens = [piece for piece in _re.split(r"\s+", args_text.strip()) if piece]
        if len(tokens) < 4:
            return match.group(0)
        # the prefix may itself be quoted — cmake strips exactly one layer
        # like any argument, and set("PFX"_KEY) is a name nothing ever
        # references: wiredtiger's define_wiredtiger_library spells
        # cmake_parse_arguments("DEFINE_WT" ...) and every binding vanished
        # into quoted garbage until the layer came off.
        prefix = tokens[0].strip().strip('"')
        def unquote(token):
            return token.strip().strip('"')

        def resolve_varspelled(raw):
            # macro bodies spell the three lists as variable references —
            # cmake_parse_arguments(GCT "${options}" "${oneValueArgs}" ...)
            # where the macro-local was set() two lines above and function
            # inlining renamed it instance-unique (options__in3). cmake
            # expands the variable before the module ever runs, so the
            # static reading must do the same: the value is the last plain
            # set() of that name preceding the invocation. instance-renamed
            # names are unique per inline, which makes the backward scan
            # exact rather than a guess.
            unquoted = unquote(raw)
            varm = _re.fullmatch(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", unquoted)
            if not varm:
                return unquoted
            name = varm.group(1)
            preceding = text[: match.start()]
            found = None
            for setm in _re.finditer(
                r"(?im)^\s*set\s*\(\s*" + _re.escape(name) + r"\s+([^)\n]*)\)",
                preceding,
            ):
                found = setm.group(1).strip().strip('"')
            return found if found is not None else unquoted

        options = [piece for piece in _re.split(r"[;\s]+", resolve_varspelled(tokens[1])) if piece]
        one_values = [piece for piece in _re.split(r"[;\s]+", resolve_varspelled(tokens[2])) if piece]
        multi_values = [piece for piece in _re.split(r"[;\s]+", resolve_varspelled(tokens[3])) if piece]
        rest_tokens = tokens[4:]
        keywords = set(options) | set(one_values) | set(multi_values)
        bound = {}
        unparsed = []
        index = 0
        while index < len(rest_tokens):
            token = rest_tokens[index]
            if token in options:
                bound[token] = ("TRUE",)
                index += 1
            elif token in one_values:
                value = rest_tokens[index + 1] if index + 1 < len(rest_tokens) else ""
                bound[token] = (value,)
                index += 2
            elif token in multi_values:
                values = []
                index += 1
                while index < len(rest_tokens) and rest_tokens[index] not in keywords:
                    values.append(rest_tokens[index])
                    index += 1
                bound[token] = tuple(values)
            else:
                unparsed.append(token)
                index += 1
        lines = []
        for option in options:
            value = bound.get(option, ("FALSE",))[0]
            lines.append(f"set({prefix}_{option} {value})")
        for key in one_values:
            value = bound.get(key, ("",))[0]
            lines.append(f"set({prefix}_{key} {value})")
        for key in multi_values:
            values = bound.get(key, ())
            lines.append(f"set({prefix}_{key} {' '.join(values)})")
        if unparsed:
            lines.append(f"set({prefix}_UNPARSED_ARGUMENTS {' '.join(unparsed)})")
        return "\n".join(lines) if lines else ""

    return _re.sub(
        r"(?im)^\s*cmake_parse_arguments\s*\(([^)]+)\)",
        _parse,
        text,
    )


def apply_return_guard_semantics(body: str) -> str:
    """cmake return() ends the function invocation. in inlined text the
    guard-clause idiom — if(COND) ... return() ... endif() followed by the
    function's real work — loses that control flow: the trailing lines
    execute in the static reading even when the guard fired, so
    eval_dependency's empty-dependency early answer was overwritten by the
    fallthrough write two lines later. for the dominant shape — a
    top-level if region whose direct statements include return() — the
    trailing body moves into the region's else branch, which is exactly
    what the control flow means. nested/deep returns keep the honest
    static reading."""
    import re as _re
    # file-level application must skip what is not file-level control flow:
    # after include() splicing, module text sits inline — and a function
    # definition's own guard clause is that function's return semantics
    # (already read at inline time), never the file's. wiredtiger's spliced
    # helpers.cmake carries exactly such guards, and treating them as file
    # control flow mangled the definitions wholesale — the entire tree's
    # extraction dropped to zero. track definition nesting and only read
    # guards at true file depth.
    lines = body.split("\n")
    pos = 0
    def_depth = 0
    while pos < len(lines):
        head_line = lines[pos].strip().lower()
        if _re.match(r"^(function|macro)\s*\(", head_line):
            def_depth += 1
            pos += 1
            continue
        if _re.match(r"^end(function|macro)\b", head_line) and def_depth:
            def_depth -= 1
            pos += 1
            continue
        if def_depth or not _re.match(r"(?i)^\s*if\s*\(", lines[pos]):
            pos += 1
            continue
        depth = 0
        region_end = -1
        scan = pos
        while scan < len(lines):
            stripped = lines[scan].strip()
            if _re.match(r"(?i)^if\s*\(", stripped):
                depth += 1
            elif _re.match(r"(?i)^endif", stripped):
                depth -= 1
                if depth == 0:
                    region_end = scan
                    break
            scan += 1
        if region_end == -1:
            break
        direct_return = any(
            _re.match(r"(?i)^\s*return\s*(\(\s*\))?$", lines[i].strip())
            for i in range(pos + 1, region_end)
            if True
        )
        if direct_return and any(line.strip() for line in lines[region_end + 1:]):
            head = [
                line for line in lines[pos:region_end]
                if not _re.match(r"(?i)^\s*return\s*(\(\s*\))?$", line.strip())
            ]
            tail = lines[region_end + 1:]
            return "\n".join(lines[:pos] + head + ["else()"] + tail + ["endif()"])
        pos = region_end + 1
    return body


_INLINE_CACHE = {}


def inline_cmake_functions(text: str, functions: dict, depth: int = 0) -> str:
    """inline call sites of known user functions, positionally substituting
    the formal parameters — ${param}, bare param tokens, and ARGN for the
    rest. bounded recursion because functions call functions (gtest's
    cxx_library forwards into cxx_library_with_type). bodies are raw cmake;
    whatever vocabulary inside them the fixed grammar does not speak stays
    invisible by the usual honesty — the add_library line is what matters."""
    import re as _re
    if depth > 6 or not functions:
        return text
    if depth == 0:
        # the adoption pipeline inlines the same spliced file text against
        # the same harvested function table at every scan stage (prepass,
        # target scan, probe scan, configure scan) — each pass is O(text ×
        # call sites) at python speed over megabyte-scale splices, so the
        # repeated inlining dominated big-tree adoptions wholesale.
        cache_key = (hash(text), hash(repr(sorted(functions.items()))))
        cached = _INLINE_CACHE.get(cache_key)
        if cached is not None:
            return cached
        result = inline_cmake_functions(text, functions, depth=1)
        # depth-1 re-entry performs the actual work without re-caching; the
        # recursion guard inside still bounds nested function calls.
        if len(_INLINE_CACHE) > 256:
            _INLINE_CACHE.clear()
        _INLINE_CACHE[cache_key] = result
        return result
    macro_names = {
        _m.group(1).lower()
        for _m in _re.finditer(r"(?im)^\s*macro\s*\(\s*([A-Za-z0-9_+-]+)", text)
    }
    invocation_counter = [0]
    # strip the definitions themselves — a body is not a call site.
    def_pattern = _re.compile(
        r"(?im)^\s*(?:function|macro)\s*\(\s*[A-Za-z0-9_+-]+\s*[^)]*\).*?^\s*end(?:function|macro)\s*\([^)]*\)",
        _re.S,
    )
    stripped = def_pattern.sub("", text)
    changed = False
    open_pattern = _re.compile(r"(?im)^\s*([A-Za-z0-9_+-]+)\s*\(")

    def find_call_close(source, open_end):
        # the closing paren of a call must respect quotes — expat's
        # shy-set invocations carry parens INSIDE quoted descriptions
        # ("...(ON|OFF|AUTO)..."), and a naive scan truncating there
        # leaves the tail of the original call dangling in the output,
        # its unbalanced quote corrupting every region depth downstream.
        depth_level = 1
        in_string = False
        pos = open_end
        while pos < len(source):
            ch = source[pos]
            if ch == chr(34) and (pos == 0 or source[pos - 1] != chr(92)):
                in_string = not in_string
            elif not in_string:
                if ch == "(":
                    depth_level += 1
                elif ch == ")":
                    depth_level -= 1
                    if depth_level == 0:
                        return pos
            pos += 1
        return -1

    def substitute_calls(source, name, params, body, is_macro=False):
        nonlocal changed
        out = []
        pos = 0
        while True:
            match = open_pattern.search(source, pos)
            if not match:
                out.append(source[pos:])
                break
            if match.group(1).lower() != name.lower():
                out.append(source[pos:match.end()])
                pos = match.end()
                continue
            close = find_call_close(source, match.end())
            if close < 0:
                out.append(source[pos:])
                break
            out.append(source[pos:match.start()])
            raw_args = source[match.end():close]
            # comments are legal inside a multi-line invocation and never
            # reach the arguments — cmake strips them before parsing. the
            # splice keeps comments for readability, so the strip must happen
            # here: wiredtiger's config_mode writes its linker flags with an
            # inline `# Disable Coverage on MSVC compilers (unsupported).`
            # whose words otherwise become list elements of the kw-value,
            # and the substituted `#` later truncates the line during
            # evaluation stripping — an unclosed paren that desyncs region
            # depth for the rest of the file.
            if "#" in raw_args:
                _ra_out = []
                _ra_quotes = False
                _ra_pos = 0
                while _ra_pos < len(raw_args):
                    _ra_ch = raw_args[_ra_pos]
                    if _ra_ch == chr(34) and (_ra_pos == 0 or raw_args[_ra_pos - 1] != chr(92)):
                        _ra_quotes = not _ra_quotes
                        _ra_out.append(_ra_ch)
                    elif _ra_ch == "#" and not _ra_quotes:
                        while _ra_pos < len(raw_args) and raw_args[_ra_pos] != "\n":
                            _ra_pos += 1
                        continue
                    else:
                        _ra_out.append(_ra_ch)
                    _ra_pos += 1
                raw_args = "".join(_ra_out)
            # cmake argument parsing strips exactly one layer of quotes —
            # substituting the raw spelling into a quoted body position
            # would double them ("${default}" → ""char"") and break every
            # downstream scan.
            args = []
            # the quoted-argument alternative is escape-aware: [^"]* would
            # stop at the first backslash-escaped quote and truncate the
            # argument mid-string — libarchive's TRY_MACRO_FOR_LIBRARY probe
            # sources embed \" escapes (regcomp(&r, \"\", 0)), and the
            # truncated substitution injected an unterminated string whose
            # orphaned opening quote wedged every downstream quote scanner,
            # eating the rest of the file in evaluation. cmake truth: a quote
            # preceded by an odd number of backslashes never terminates.
            for piece in _re.finditer(r'"((?:\\.|[^"\\])*)"|(\S+)', raw_args.strip()):
                args.append(piece.group(1) if piece.group(1) is not None else piece.group(2))
            result = apply_return_guard_semantics(body)
            for index, param in enumerate(params):
                actual = args[index] if index < len(args) else ""
                result = result.replace("${" + param + "}", actual)
                # the bare-token pass exists for cmake's if() auto-deref
                # idiom — but a token touching / or . is path text in every
                # cmake reading, never an auto-deref position: wiredtiger's
                # parse_filelist_source(filelist ...) cascaded exactly here,
                # the legitimate ${filelist} expansion produced
                # dist/filelist, and the bare pass then substituted the
                # filename segment inside that path a second time, doubling
                # the prefix into a path that can never exist.
                result = _re.sub(r"(?<![A-Za-z0-9_+./-])" + _re.escape(param) + r"(?![A-Za-z0-9_+./-])", lambda _m, _a=actual: _a, result)
            rest = " ".join(args[len(params):])
            result = result.replace("${ARGN}", rest)
            result = _re.sub(r"(?<![A-Za-z0-9_+-])ARGN(?![A-Za-z0-9_+-])", lambda _m, _r=rest: _r, result)
            # PARENT_SCOPE is unrepresentable once scopes flatten: the body's
            # set(X v PARENT_SCOPE) intends "visible to the caller", and in
            # inlined text the caller IS the same stream — dropping the
            # keyword is the exact semantics. keeping it is strictly worse:
            # the assignment then vanishes entirely, and wiredtiger's
            # eval_dependency answering set(enabled ON PARENT_SCOPE) inside
            # config_bool convicts every dependent option into its dead
            # else-branch (set(WITH_PIC OFF CACHE BOOL FORCE) feeding as
            # fact). unset() loses the keyword for the same reason.
            parent_scope_names = {
                _psm.group(1)
                for _psm in _re.finditer(r"(?im)^\s*set\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s+[^\n]*?\s+PARENT_SCOPE\s*\)", result)
            }
            if is_macro:
                # a macro executes in the caller's scope by cmake design —
                # and when the caller is a child FILE's top level, the
                # PARENT_SCOPE write is a real cross-file export: lws's
                # exports_to_parent_scope macro is how lib/core hands the
                # accumulated SOURCES list to lib/CMakeLists.txt. stripping
                # the keyword here destroys the export marker the upward
                # overlay filters on, and the library target extracts empty.
                # evaluation and capture both already read the keyword as
                # scope metadata rather than value content, so preserving
                # it costs nothing inside the file.
                pass
            else:
                result = _re.sub(r"(?im)(^\s*(?:set|unset)\s*\([^)\n]*?)\s+PARENT_SCOPE(\s*\))", r"\1\2", result)
            if not is_macro:
                # cmake function scope is per-invocation: a plain set()
                # inside a function body never escapes to the caller.
                # repeated inlines of the same helper otherwise share the
                # temporaries as one mutable global — wiredtiger inlines
                # wt_find_library six times, and zlib's `_imported` verdict
                # leaked into qpl's terminal guard exactly that way. macro
                # bodies are exempt because cmake macros execute in the
                # caller's scope by design. CACHE-form assignments are the
                # deliberate global channel and keep their plain names.
                invocation_counter[0] += 1
                suffix = "__in" + str(invocation_counter[0])
                local_names = set()
                for set_match in _re.finditer(r"(?im)^\s*set\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s+([^\n]*)\)", result):
                    if " CACHE " in set_match.group(2) or set_match.group(2).endswith(" CACHE"):
                        continue
                    if set_match.group(1) in parent_scope_names:
                        # the deliberate caller-visible channel: PARENT_SCOPE
                        # writes ARE the function's return values — eval_dependency's
                        # `enabled` answer reaches config_bool exactly this way.
                        continue
                    local_names.add(set_match.group(1))
                for loop_match in _re.finditer(r"(?im)^\s*foreach\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)", result):
                    local_names.add(loop_match.group(1))
                for list_match in _re.finditer(r"(?im)^\s*list\s*\(\s*(?:APPEND|INSERT|REMOVE_ITEM|REMOVE_AT|REMOVE_DUPLICATES|TRANSFORM|PREPEND)\s+([A-Za-z_][A-Za-z0-9_]*)", result):
                    # list() mutations write function-local state exactly the
                    # way set() does — an unscanned mutation target writes the
                    # caller-visible spelling while the renamed reads look at
                    # the suffixed one, and the accumulation silently breaks.
                    if list_match.group(1) not in parent_scope_names:
                        local_names.add(list_match.group(1))
                for str_match in _re.finditer(r"(?im)^\s*string\s*\(\s*(?:REGEX\s+(?:REPLACE|MATCH|MATCHALL)|TOUPPER|TOLOWER|REPLACE|SUBSTRING|STRIP|TRIM|MD5|SHA1|SHA256|TIMESTAMP|UUID|CONFIGURE)\s+([^\n]*)\)", result):
                    # string() writes its output into the LAST simple
                    # identifier argument for every subcommand shape above —
                    # the output variable is function-local exactly like a
                    # set() target, and missing it left the renamed foreach
                    # reading an unrenamed list that never existed.
                    str_args = [a for a in _re.split(r"\s+", str_match.group(1).strip()) if a]
                    candidates = [a for a in str_args if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", a)]
                    # the output variable is the first bare-identifier
                    # argument for every shape above: REGEX REPLACE carries
                    # its pattern/replacement quoted, TOUPPER reads input
                    # through a reference — the first plain identifier IS
                    # the output position in the conventional spellings.
                    if candidates:
                        out_var = candidates[0]
                        if out_var not in parent_scope_names:
                            local_names.add(out_var)
                for file_match in _re.finditer(r"(?im)^\s*file\s*\(\s*(?:READ|STRINGS)\s+\S+\s+([A-Za-z_][A-Za-z0-9_]*)", result):
                    if file_match.group(1) not in parent_scope_names:
                        local_names.add(file_match.group(1))
                for math_match in _re.finditer(r"(?im)^\s*math\s*\(\s*EXPR\s+([A-Za-z_][A-Za-z0-9_]*)", result):
                    if math_match.group(1) not in parent_scope_names:
                        local_names.add(math_match.group(1))
                copyin = "".join(
                    "set(" + local + suffix + " ${" + local + "})\n"
                    for local in sorted(local_names)
                )
                for local in sorted(local_names, key=len, reverse=True):
                    result = result.replace("${" + local + "}", "${" + local + suffix + "}")
                    result = _re.sub(
                        r"(?<![A-Za-z0-9_+./-])" + _re.escape(local) + r"(?![A-Za-z0-9_+./(-])(?!\s*\()",
                        lambda _m, _ln=local, _sf=suffix: _ln + _sf,
                        result,
                    )
                # cmake copy-in semantics: the function's first read of a
                # variable it also writes still sees the caller's value —
                # the accumulation idiom set(X ${X} more) depends on it.
                # seeding each namespaced local from its plain parent
                # spelling before the body runs is exactly that copy.
                result = copyin + result

            # cmake_parse_arguments(PARSE_ARGV ...) reads the enclosing
            # function's own arguments — which exist only here, at inline
            # time, as the callsite's literal tokens. the post-pass eval
            # handles the literal-args form; the PARSE_ARGV form must bind
            # now or the body's ${PREFIX_KEY} references never resolve:
            # wiredtiger's config_bool declares its entire option surface
            # through exactly this command, and its set(...CACHE BOOL)
            # truth lives behind the bindings.
            for pa in _re.finditer(
                r'(?is)cmake_parse_arguments\s*\(\s*PARSE_ARGV\s+(\d+)\s+"?([A-Za-z0-9_]+)"?\s+"([^"]*)"\s+"([^"]*)"\s+"([^"]*)"',
                result,
            ):
                start_index = int(pa.group(1))
                prefix = pa.group(2)
                pa_options = [p for p in _re.split(r"[;\s]+", pa.group(3)) if p]
                pa_one = [p for p in _re.split(r"[;\s]+", pa.group(4)) if p]
                pa_multi = [p for p in _re.split(r"[;\s]+", pa.group(5)) if p]
                pa_keywords = set(pa_options) | set(pa_one) | set(pa_multi)
                pa_tail = args[start_index:] if len(args) > start_index else []
                bound = {}
                idx = 0
                while idx < len(pa_tail):
                    token = pa_tail[idx]
                    if token in pa_options:
                        bound[token] = "TRUE"
                        idx += 1
                    elif token in pa_one:
                        bound[token] = pa_tail[idx + 1] if idx + 1 < len(pa_tail) else ""
                        idx += 2
                    elif token in pa_multi:
                        values = []
                        idx += 1
                        while idx < len(pa_tail) and pa_tail[idx] not in pa_keywords:
                            values.append(pa_tail[idx])
                            idx += 1
                        bound[token] = ";".join(values)
                    else:
                        idx += 1
                for key in pa_options:
                    value = bound.get(key, "FALSE")
                    result = result.replace("${" + prefix + "_" + key + "}", value)
                    result = _re.sub(r"(?<![A-Za-z0-9_+./-])" + _re.escape(prefix + "_" + key) + r"(?![A-Za-z0-9_+./-])", lambda _m, _v=value: _v, result)
                for key in pa_one + pa_multi:
                    value = bound.get(key, "")
                    result = result.replace("${" + prefix + "_" + key + "}", value)
                    result = _re.sub(r"(?<![A-Za-z0-9_+./-])" + _re.escape(prefix + "_" + key) + r"(?![A-Za-z0-9_+./-])", lambda _m, _v=value: _v, result)
            # the literal-args form binds here for the same positional reason:
            # the invocation tail is literal tokens exactly once — at inline
            # time — while a post-pass set() emission leaves every invocation
            # sharing one global variable family, and abseil's two hundred
            # absl_cc_library bodies then read the LAST invocation's sources
            # into every target. values substitute textually per invocation,
            # which is the exact cmake function-scope semantics.
            for pa in _re.finditer(
                r'(?is)cmake_parse_arguments\s*\(\s*(?!PARSE_ARGV)([A-Za-z0-9_]+)\s+"([^"]*)"\s+"([^"]*)"\s+"([^"]*)"([^)]*)\)',
                result,
            ):
                prefix = pa.group(1)

                def _cpa_list(raw, _pa=pa):
                    # the conventional macro spelling passes the three lists
                    # as variable references — "${oneValueArgs}" — whose values
                    # are the set() lines immediately above inside the same
                    # body (instance-renamed by the inliner, which makes the
                    # backward scan exact). cmake expands the variables before
                    # the module runs; the static reading must do the same or
                    # the keyword surface is literal garbage and every binding
                    # silently empties.
                    varm = _re.fullmatch(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", raw.strip())
                    if varm:
                        found = None
                        for setm in _re.finditer(
                            r"(?im)^\s*set\s*\(\s*" + _re.escape(varm.group(1)) + r"(?:\s+([^)\n]*))?\)",
                            result[: _pa.start()],
                        ):
                            found = (setm.group(1) or "").strip().strip('"')
                        if found is not None:
                            raw = found
                    return [x for x in _re.split(r"[;\s]+", raw) if x]

                pa_options = _cpa_list(pa.group(2))
                pa_one = _cpa_list(pa.group(3))
                pa_multi = _cpa_list(pa.group(4))
                pa_keywords = set(pa_options) | set(pa_one) | set(pa_multi)
                tail_text = _strip_cmake_comments(pa.group(5))
                pa_tail = []
                for piece in _re.finditer(r'"((?:\\.|[^"\\])*)"|(\S+)', tail_text):
                    pa_tail.append(piece.group(1) if piece.group(1) is not None else piece.group(2))
                bound = {}
                idx = 0
                while idx < len(pa_tail):
                    token = pa_tail[idx]
                    if token in pa_options:
                        bound[token] = "TRUE"
                        idx += 1
                    elif token in pa_one:
                        bound[token] = pa_tail[idx + 1] if idx + 1 < len(pa_tail) else ""
                        idx += 2
                    elif token in pa_multi:
                        values = []
                        idx += 1
                        while idx < len(pa_tail) and pa_tail[idx] not in pa_keywords:
                            values.append(pa_tail[idx])
                            idx += 1
                        bound[token] = " ".join(values)
                    else:
                        idx += 1
                # foreach(IN LISTS <key>) positions must survive substitution
                # as variable NAMES — the list indirection is the loop's data
                # source, and replacing the name with the literal items leaves
                # the unroller iterating one-item-per-name nothing. the set()
                # lines emitted below carry the values into positional replay
                # exactly the way cmake's own variable scope does.
                protected_spots = []
                def _protect_lists(m):
                    protected_spots.append(m.group(0))
                    return "\x00CLAPINLIST" + str(len(protected_spots) - 1) + "\x00"
                for key in pa_one + pa_multi:
                    full = prefix + "_" + key
                    result = _re.sub(
                        r"(?im)(IN\s+LISTS\s+)" + _re.escape(full) + r"(?![A-Za-z0-9_+-])",
                        _protect_lists, result,
                    )
                for key in pa_options:
                    value = bound.get(key, "FALSE")
                    result = result.replace("${" + prefix + "_" + key + "}", value)
                    result = _re.sub(r"(?<![A-Za-z0-9_+./-])" + _re.escape(prefix + "_" + key) + r"(?![A-Za-z0-9_+./-])", lambda _m, _v=value: _v, result)
                for key in pa_one + pa_multi:
                    value = bound.get(key, "")
                    result = result.replace("${" + prefix + "_" + key + "}", value)
                    result = _re.sub(r"(?<![A-Za-z0-9_+./-])" + _re.escape(prefix + "_" + key) + r"(?![A-Za-z0-9_+./-])", lambda _m, _v=value: _v, result)
                for idx_p, spot in enumerate(protected_spots):
                    result = result.replace("\x00CLAPINLIST" + str(idx_p) + "\x00", spot)
                # the command is consumed, but its bindings are variable writes
                # in cmake truth — cpa sets PFX_KEY in the invoking scope, and
                # downstream consumers (the foreach unroller's positional
                # replay, the sequential evaluator) read exactly those lines.
                # emitting them at the command's own position preserves the
                # imperative ordering the replay reconstructs.
                emitted = []
                for key in pa_one + pa_multi:
                    if key in bound:
                        emitted.append("set(" + prefix + "_" + key + " " + bound[key] + ")")
                for key in pa_options:
                    emitted.append("set(" + prefix + "_" + key + " " + bound.get(key, "FALSE") + ")")
                result = result.replace(pa.group(0), "\n".join(emitted))
            changed = True
            out.append("\n" + result + "\n")
            pos = close + 1
        return "".join(out)

    for name, entry in functions.items():
        params, body = entry[0], entry[1]
        # definition-site truth first: the vocabulary carries macro-ness
        # because the invocation file never contains the keyword — lws
        # defines exports_to_parent_scope in the root and invokes it in
        # lib/core, where the call-site text scan is blind by construction.
        entry_is_macro = len(entry) > 2 and entry[2]
        stripped = substitute_calls(stripped, name, params, body, entry_is_macro or name in macro_names)
    if changed:
        # nested calls: the inlined body may itself call known functions.
        return inline_cmake_functions(stripped, functions, depth + 1)
    return eval_cmake_parse_arguments(stripped)




def cmake_unconditional_text(text: str) -> str:
    """the evaluated text with surviving if-regions dropped entirely.
    after evaluation, any conditional still present is one the static
    vocabulary could not answer — its contents may or may not execute,
    so assignments inside must not become substitution facts: expat's
    set(off_t long) lives inside if(NOT HAVE_OFF_T), a probe-negative
    compat shim that is never the default-build truth."""
    import re as _re

    lines = text.splitlines()
    kept = []
    depth = 0
    in_quotes = False
    string_kept = False
    for line in lines:
        stripped = line.strip()
        # a line opening inside a multiline quoted string is string content,
        # never a command: probe bodies carry C source whose own if/endif
        # spellings must not move the region depth (libjpeg-turbo's
        # check_c_source_compiles fragments swallowed the rest of the file).
        # it is still content of the command that opened the string though —
        # when that command survives, the string's lines must survive with
        # it: dropping them unterminates the quote and the capture downstream
        # swallows every following assignment into the phantom string
        # (libzmq's `set(ZMQ_CV_IMPL ... CACHE STRING "Choose ... Valid
        # values are\nstl11, ...")` lost its closing line and took the
        # ZMQ_USE_CV_IMPL_STL11 chain down with it).
        if in_quotes:
            if string_kept:
                kept.append(line)
            for ci, ch in enumerate(line):
                if ch == chr(34) and (ci == 0 or line[ci - 1] != chr(92)):
                    in_quotes = not in_quotes
            continue
        line_kept = False
        if _re.match(r"(?i)^if\s*\(", stripped):
            depth += 1
        elif _re.match(r"(?i)^endif\s*\(", stripped) or _re.match(r"(?i)^endif\s*$", stripped):
            depth = max(0, depth - 1)
        elif _re.match(r"(?i)^else", stripped) or _re.match(r"(?i)^elseif", stripped):
            pass
        elif depth == 0:
            kept.append(line)
            line_kept = True
        for ci, ch in enumerate(line):
            if ch == chr(34) and (ci == 0 or line[ci - 1] != chr(92)):
                in_quotes = not in_quotes
                if in_quotes:
                    string_kept = line_kept
    return "\n".join(kept) + "\n"


def cmake_sequential_facts(text: str, preset=None, probe_facts=None, external_assigned=None, convict_undefined=False) -> dict:
    """single-pass program-order fact extraction — cmake's actual execution
    model. the fixpoint's scan-evaluate loop oscillates on self-referential
    cascades: xz's `if(ENABLE_NLS AND ...) set(ENABLE_NLS OFF)` consumes its
    own evidence, because once OFF is applied the cascade region strips and
    the rescan forgets the mutation ever happened. real cmake never
    re-evaluates — it executes top to bottom exactly once, and a mutation
    persists. this walk reproduces that: region conditions evaluate against
    the facts accumulated from the lines ABOVE them, and set() inside a live
    region updates the running facts in program order. unknown conditions
    stay live in both arms — the conservative direction, matching the
    fixpoint's own over-include default.
    """
    import re as _re

    facts = dict(probe_facts or {})

    def _cond_verdict(cond: str):
        probe_text = f"if({cond})\nset(CLAP_SEQ_PROBE 1)\nendif()\n"
        probe_out = evaluate_cmake_options(probe_text, preset=preset, extra_vars=dict(facts) or None, preserve_unknown=True, external_assigned=external_assigned, convict_undefined=convict_undefined)
        if "CLAP_SEQ_PROBE" not in probe_out:
            return False
        if "if(" not in probe_out:
            return True
        return None

    def _active(stack) -> bool:
        return all(level["active"] for level in stack)

    joined = join_multiline_if_conditions(text)
    stack = []
    out_facts = dict(facts)
    for raw_line in joined.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        head = stripped.split("(", 1)[0].strip().lower() if "(" in stripped else stripped.split()[0].lower() if stripped.split() else ""
        if head == "if":
            if "(" not in stripped or ")" not in stripped:
                continue
            cond = stripped[stripped.index("(") + 1:stripped.rindex(")")]
            verdict = _cond_verdict(cond) if _active(stack) or not stack else (False if not _active(stack) else _cond_verdict(cond))
            parent = _active(stack)
            if not parent:
                stack.append({"active": False, "matched": True, "parent": False})
            elif verdict is True:
                stack.append({"active": True, "matched": True, "parent": True})
            elif verdict is False:
                stack.append({"active": False, "matched": False, "parent": True})
            else:
                # unknown: both arms live conservatively — matched stays
                # false so the else arm is also scanned.
                stack.append({"active": True, "matched": False, "parent": True})
            continue
        if head == "elseif" and stack:
            level = stack[-1]
            if not level["parent"] or level["matched"]:
                level["active"] = False
            else:
                if "(" not in stripped or ")" not in stripped:
                    continue
                cond = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                verdict = _cond_verdict(cond)
                if verdict is True:
                    level["active"] = True
                    level["matched"] = True
                elif verdict is False:
                    level["active"] = False
                else:
                    level["active"] = True
            continue
        if head == "else" and stack:
            level = stack[-1]
            if not level["parent"] or level["matched"]:
                level["active"] = False
            else:
                level["active"] = True
                level["matched"] = True
            continue
        if head == "endif" and stack:
            stack.pop()
            continue
        if head in ("foreach", "endforeach", "function", "endfunction", "macro", "endmacro", "while", "endwhile"):
            # loops and function bodies do not execute linearly — their
            # contents are not program-order facts. unknown-shape regions
            # drop out of the fact stream entirely rather than guessing.
            if head in ("foreach", "function", "macro", "while"):
                stack.append({"active": False, "matched": True, "parent": _active(stack)})
            elif stack:
                stack.pop()
            continue
        if head == "option" and _active(stack):
            # option(NAME "doc" default) is a conditional set: it executes
            # only where its region is live, and only when the variable is
            # not already held — the first executed declaration wins, which
            # is exactly what program order reproduces. libzmq's drafts
            # cascade is the canonical shape: if(EXISTS .git) decides which
            # option(ENABLE_DRAFTS) arm executes, and the region-blind scan
            # read both arms last-wins into the wrong polarity.
            if "(" in stripped and ")" in stripped:
                body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                tokens = body.split()
                if tokens:
                    name = tokens[0].strip('"')
                    default = tokens[-1].strip('"') if len(tokens) >= 2 else "OFF"
                    # a variable-held default expands through the facts
                    # accumulated above the option, exactly as cmake's own
                    # execution reads it — libwebsockets gates HTTP/3 behind
                    # option(LWS_WITH_HTTP3 "..." ${LWS_QUIC_DEFAULT}) where
                    # the default variable is the answer of the DEFINED
                    # chain twenty lines up, and testing the unexpanded
                    # reference text against the polarity table convicts
                    # every such option to false.
                    if "$" in default:
                        def _opt_default_sub(m):
                            ref = m.group(1)
                            if ref in out_facts:
                                return str(out_facts[ref]).split(";")[0]
                            if ref in facts:
                                return str(facts[ref]).split(";")[0]
                            if preset and ref in preset:
                                preset_value = preset[ref]
                                if isinstance(preset_value, bool):
                                    return "1" if preset_value else "0"
                                return str(preset_value)
                            return ""
                        default = _re.sub(r"\$\{([A-Za-z0-9_]+)\}", _opt_default_sub, default)
                    default_upper = default.strip('"').upper()
                    if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name) and name not in out_facts:
                        value = "1" if default_upper in ("ON", "TRUE", "YES", "1") else "0"
                        out_facts[name] = value
                        facts[name] = value
            continue
        if head == "set" and _active(stack):
            if "(" not in stripped or ")" not in stripped:
                # multiline set(...) — the value list spans lines and a
                # line-wise walk cannot pair it; skipping is the honest
                # direction since partial values corrupt facts worse.
                continue
            body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
            tokens = body.split(None, 1)
            if len(tokens) == 2:
                name = tokens[0].strip('"')
                value_text = tokens[1]
                cache_cut = _re.search(r"(?:^|\s)CACHE(?:\s|$)", value_text)
                if cache_cut:
                    value_text = value_text[:cache_cut.start()]
                pieces = [tok.strip('"') for tok in value_text.split() if tok.strip('"')]
                if pieces and _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                    def _expand(piece):
                        def _sub(m):
                            return out_facts.get(m.group(1), m.group(0)).split(";")[0]
                        return _re.sub(r"\$\{([A-Za-z0-9_]+)\}", _sub, piece)
                    pieces = [_expand(piece) for piece in pieces]
                    out_facts[name] = ";".join(pieces)
                    facts[name] = out_facts[name]
            continue
    return out_facts



def _cmake_paren_balance(line: str) -> tuple:
    """paren balance of one cmake line the way cmake's own lexer reads it:
    a # outside quotes comments to end of line, and quoted spans carry no
    command structure. real trees write unbalanced parens inside comments
    constantly — pcre2's dll-naming note being the case that proved naive
    counting glues half the file into one phantom command."""
    opens = 0
    closes = 0
    in_quotes = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == '\\':
            i += 2
            continue
        if ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes:
            if ch == '#':
                break
            if ch == '(':
                opens += 1
            elif ch == ')':
                closes += 1
        i += 1
    return opens, closes

def cmake_sequential_evaluate(text: str, preset=None, probe_facts=None, external_assigned=None, convict_undefined=False, join_multiline=True, _facts=None, base_dir=None, probe_vocabulary=None, _loop_assigned=None) -> str:
    """single-pass program-order conditional evaluation — cmake's actual
    execution model applied to the text itself. arm conditions evaluate in
    order against the facts accumulated from the lines ABOVE them, so a
    mutation inside a region never poisons its own enclosing gate: curl's
    `if(NOT CURL_DISABLE_LDAP) ... set(CURL_DISABLE_LDAP ON CACHE BOOL ""
    FORCE)` executes the gate with pre-mutation state exactly the way the
    real configure does, while xz's `if(ENABLE_NLS ...) set(ENABLE_NLS OFF)`
    cascade still propagates OFF to every region below the mutation.

    emission per if-chain: the first arm whose condition evaluates true is
    taken — its contents inline, markers drop. a chain with no true arm and
    no unknown arm drops entirely. the moment an arm evaluates unknown the
    whole chain passes through verbatim — execution honestly cannot decide
    which arm runs, and later rounds with richer facts still can.
    """
    import re as _re

    # comment stripping must precede every multiline join: cmake ends a
    # comment at the PHYSICAL newline even inside a multiline command, so a
    # comment line inside list(APPEND ...) comments out only the rest of its
    # own line. joining first glues the comment text inline, where the #
    # then swallows the remainder of the logical line — closing paren and
    # all — and every following command jams onto one mega-line. libevent's
    # add_compiler_flags block (per-flag comment lines inside the append)
    # jammed the entire probe surface exactly this way. the stripper is
    # quote-aware and newline-preserving, so probe epilogues carrying
    # literal preprocessor lines inside quotes survive untouched.
    text = _strip_cmake_comments(text)

    facts = _facts if _facts is not None else dict(probe_facts or {})
    if _facts is None:
        import re as _re_seed
        # cache declarations are order-independent in practice — but only at
        # top level: an option() inside a conditional region executes
        # conditionally exactly like any other command, and curl's
        # option(USE_WIN32_LDAP ON) inside if(WIN32 ...) is undefined on
        # linux. the seed walk tracks region depth structurally and only
        # top-level declarations reach the forward seed — libxml2's
        # PUSH/READER chain (declared after the dependent, at top level) is
        # the shape this exists for.
        seed_depth = 0
        # multi-line commands join before the seed reads them: xz's
        # option(ENABLE_SMALL "docstring spanning \
        # two lines") never closes its quote on the first line, so the
        # single-line scan never matched and the valueless option went
        # unknown — if(ENABLE_SMALL) then over-included BOTH arms,
        # emitting -DHAVE_SMALL while still compiling the full-size tables
        # the small build replaces. joining is paren-depth exact.
        joined_seed_lines = []
        pending_seed = ""
        # incremental balance tracking: rescanning the whole accumulated
        # candidate per line is quadratic, and probe-source mega-lines
        # (embedded C inside quotes) make the accumulation huge — the seed
        # join hung the whole adoption exactly this way. the scan state
        # carries forward line by line instead: quote parity and the
        # paren counts are both continuations, never rescans. the cap is
        # the same honesty as the substitution joiner: corrupted fragments
        # carry unbalanced parens by design, and past two dozen physical
        # lines the accumulation is never a real command.
        seed_opens = 0
        seed_closes = 0
        seed_in_quotes = False
        seed_pending_lines = 0

        for raw_seed_line in text.splitlines():
            joining = bool(pending_seed)
            piece = raw_seed_line.strip() if joining else raw_seed_line
            # scan only this line's piece with the carried quote state —
            # the balance of the accumulation is already accounted in
            # seed_opens/seed_closes from the lines that built it.
            i = 0
            while i < len(piece):
                ch = piece[i]
                if ch == '\\':
                    i += 2
                    continue
                if ch == '"':
                    seed_in_quotes = not seed_in_quotes
                elif not seed_in_quotes:
                    if ch == '#':
                        break
                    if ch == '(':
                        seed_opens += 1
                    elif ch == ')':
                        seed_closes += 1
                i += 1
            candidate = (pending_seed + " " + piece) if joining else raw_seed_line
            if seed_opens > seed_closes and seed_pending_lines < 24:
                pending_seed = candidate
                seed_pending_lines += 1
                continue
            pending_seed = ""
            seed_pending_lines = 0
            if seed_opens > seed_closes:
                # forced close past the cap: the balance resets honestly —
                # the fragment is not a command however many parens it lost.
                seed_opens = 0
                seed_closes = 0
                seed_in_quotes = False
            joined_seed_lines.append(candidate)
        if pending_seed:
            joined_seed_lines.append(pending_seed)
        for seed_line in joined_seed_lines:
            seed_stripped = seed_line.strip()
            seed_head = seed_stripped.split("(", 1)[0].strip().lower() if "(" in seed_stripped else (seed_stripped.split()[0].lower() if seed_stripped.split() else "")
            if seed_head in ("if", "foreach", "function", "macro", "while"):
                seed_depth += 1
                continue
            if seed_head in ("endif", "endforeach", "endfunction", "endmacro", "endwhile"):
                seed_depth = max(0, seed_depth - 1)
                continue
            if seed_depth == 0 and seed_head == "option":
                seed_match = _re_seed.match(r'\s*option\s*\(\s*([A-Za-z0-9_]+)\s+"[^"]*"\s*(ON|OFF|TRUE|FALSE|YES|NO|1|0)?', seed_line, _re_seed.I)
                # a literal default seeds as itself and a valueless option
                # seeds OFF — cmake's own absent-default truth — but a
                # variable-held default must not seed at all: the positional
                # handlers expand it through the accumulated facts, and an
                # OFF seed here poisons the name before they can — lz4's
                # option(LZ4_BUILD_CLI "doc" ${LZ4_BUILD_CLI_DEFAULT}) convicted
                # false at every if() below exactly this way, the exe targets
                # dropping out of extraction entirely.
                if seed_match:
                    if seed_match.group(2):
                        facts.setdefault(seed_match.group(1), seed_match.group(2))
                    else:
                        tail = seed_line[seed_match.end():].strip().rstrip(")").strip()
                        if not tail:
                            facts.setdefault(seed_match.group(1), "OFF")

    # test_big_endian's variable is host truth for the whole file — the
    # per-condition probe text never carries the call, so extraction inside
    # evaluate_cmake_options cannot fire: thread the file's vocabulary in.
    file_big_endian = set()
    for be_match in _re.finditer(r"(?im)^\s*test_big_endian\s*\(\s*([A-Za-z0-9_]+)", text):
        file_big_endian.add(be_match.group(1))

    if base_dir is not None:
        # cmake defines the source-dir vocabulary at configure time exactly
        # the way globs need it: patterns resolve against the file system
        # the configure runs in, which at adoption time is the tree itself.
        facts.setdefault("CMAKE_CURRENT_SOURCE_DIR", str(base_dir))
        facts.setdefault("PROJECT_SOURCE_DIR", str(base_dir))

    def _cond_verdict(cond: str):
        # DEFINED is positional cmake truth: a name is defined exactly when
        # an assignment executed above this point — or when it carries
        # external pre-configure truth (preset/probe facts), which is the
        # user-override vocabulary the shy-set idiom interrogates. resolving
        # the token here replaces the static always-false verdict that
        # dropped lws's if(DEFINED LIB_LIST) probe-library composition —
        # LIB_LIST only ever accumulates through list(INSERT), a mutation
        # the options/host-constants vocabulary cannot see.
        def _defined_sub(m):
            name = m.group(1)
            if name in defined_names or name in facts:
                return "1"
            if preset and name in preset:
                return "1"
            if name in file_big_endian:
                # test_big_endian's variable is host truth defined once for
                # the whole file — cmake answers DEFINED true for it at every
                # later test regardless of the answer's polarity.
                return "1"
            return "0"
        # DEFINED ENV{name} is host truth, not tree truth: the environment
        # either carries the variable at configure time or it does not, and
        # the answer never comes from the cmake text. quickjs's xoption
        # wrapper is the canonical shape — if(DEFINED ENV{OPTION}) guards a
        # set() that rewrites the option from the environment, and an
        # unanswered probe both-arms the region, executing the rewrite with
        # the unresolvable $ENV{} spelling and poisoning the very option the
        # configure scan just decided. the malformed residue of the generic
        # substitution (DEFINED ENV consumed, {FOO} left behind) made every
        # such region unknown instead.
        import os as _os_env_probe
        def _defined_env_sub(m):
            return "1" if m.group(1) in _os_env_probe.environ else "0"
        cond = _re.sub(r'(?i)DEFINED\s+"?ENV\{([A-Za-z0-9_]+)\}"?', _defined_env_sub, cond)
        cond = _re.sub(r'(?i)DEFINED\s+"?(?:CACHE\{)?([A-Za-z0-9_]+)\}?"?', _defined_sub, cond)
        probe_text = f"if({cond})\nset(CLAP_SEQ_PROBE 1)\nendif()\n"
        probe_out = evaluate_cmake_options(probe_text, preset=preset, extra_vars=dict(facts) or None, preserve_unknown=True, external_assigned=external_assigned, convict_undefined=convict_undefined, known_big_endian=file_big_endian, probe_var_names=probe_vocabulary)
        if "CLAP_SEQ_PROBE" not in probe_out:
            return False
        if "if(" not in probe_out:
            return True
        return None

    def _head(stripped: str) -> str:
        if not stripped or stripped.startswith("#"):
            return ""
        if "(" in stripped:
            return stripped.split("(", 1)[0].strip().lower()
        parts = stripped.split()
        return parts[0].lower() if parts else ""

    defined_names = set()

    def _record_set(stripped: str):
        if ")" not in stripped or "(" not in stripped:
            # multiline commands split across lines reach here as fragments —
            # a continuation line carrying only the closing paren is not a
            # set command whatever the head scan believed.
            return
        body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
        tokens = body.split(None, 1)
        if len(tokens) != 2:
            return
        name = tokens[0].strip('"')
        value_text = tokens[1]
        cache_cut = _re.search(r"(?:^|\s)CACHE(?:\s|$)", value_text)
        if cache_cut:
            value_text = value_text[:cache_cut.start()]
        parent_cut = _re.search(r"(?:^|\s)PARENT_SCOPE\s*$", value_text)
        if parent_cut:
            # the keyword is scope metadata, never value content —
            # "0 PARENT_SCOPE" left whole reads truthy through every
            # false-spelling check and inverted lcms2's endianness define.
            value_text = value_text[:parent_cut.start()]
        pieces = [tok.strip('"') for tok in value_text.split() if tok.strip('"')]
        if not _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
            return
        if not pieces:
            # an empty value is still a VALUE: set(X "") defines X as the
            # empty string in cmake truth — if(X) false, X STREQUAL "" true —
            # exactly like the valueless cache declaration. dropping the
            # assignment left the variable undefined, and the comparison
            # fallback then misread it as the literal name — curl's
            # empty-default cache strings (CURL_CA_EMBED) convicted every
            # emptiness gate backwards exactly here.
            facts[name] = ""
            defined_names.add(name)
            return
        def _expand(piece):
            def _sub(m):
                # cmake truth: an undefined variable reference expands to the
                # empty string, and the sequential walk is position-correct —
                # a variable unset AT THIS POINT is empty here whatever a
                # later assignment says. the literal-preserving fallback made
                # self-referential cache idiom set(V "${V}" CACHE ...) — the
                # shape of every shy-set/option hybrid macro — read truthy
                # and resurrected already-decided regions on the next pass.
                # list-valued variables still splice whole: accumulation
                # idioms set(X ${X} more) depend on every element surviving.
                if m.group(1) in facts:
                    return facts[m.group(1)]
                # configure-time truth (decided options, host-seeded library
                # variables) exists before the first line executes: reading
                # it here keeps set(X ${X} PARENT_SCOPE) — lws's OPENSSL_
                # LIBRARIES export — idempotent instead of erasing the value
                # into an empty expansion. branch verdicts keep their own
                # conviction machinery; this is value expansion only.
                if preset and m.group(1) in preset:
                    pv = preset[m.group(1)]
                    if isinstance(pv, bool):
                        return "1" if pv else ""
                    if isinstance(pv, list):
                        return ";".join(str(piece) for piece in pv)
                    return str(pv)
                return ""
            return _re.sub(r"\$\{([A-Za-z0-9_]+)\}", _sub, piece)
        facts[name] = ";".join(_expand(piece) for piece in pieces)
        defined_names.add(name)

    joined = join_multiline_if_conditions(text) if join_multiline else text
    # paren-balance joining: a cmake command ends when its parens balance,
    # so multiline invocations — cmake_dependent_option(, set( across lines —
    # read as the single logical line the cmake lexer itself produces. the
    # extraction path opts out: an unparseable multiline if stays unknown
    # and over-includes, which is the honest direction there.
    if not join_multiline:
        balanced_lines = joined.splitlines()
        lines = balanced_lines
    else:
        balanced_lines = []
        pending = ""
        depth = 0
        in_quotes = False
        joined_lines = 0
        for physical in joined.splitlines(True):
            stripped_physical = physical.strip()
            if not pending and (not stripped_physical or stripped_physical.startswith("#")):
                balanced_lines.append(physical.rstrip("\n"))
                continue
            physical_content = physical.rstrip("\n")
            if pending:
                # inside quotes the newline is part of the value — cmake's
                # own lexer keeps it, and libzip's zipconf types chain is
                # exactly a multiline quoted scalar. outside quotes the
                # continuation joins with a space the way tokens do.
                glue = "\n" if in_quotes else " "
                candidate = pending + glue + (physical_content if in_quotes else stripped_physical)
            else:
                candidate = physical_content
            scan_chars = physical_content if not pending else (glue + (physical_content if in_quotes else stripped_physical))
            for ch_index, ch in enumerate(scan_chars):
                if ch == '"':
                    # a quote is escaped only when an ODD number of
                    # backslashes precedes it — the one-char lookback reads
                    # \\" (escaped backslash, then string end) as escaped
                    # and wedges in_quotes open, which glues the rest of the
                    # file into one mega-line: probe bodies are C source
                    # bristling with exactly that sequence.
                    backslashes = 0
                    lookback = ch_index - 1
                    while lookback >= 0 and scan_chars[lookback] == "\\":
                        backslashes += 1
                        lookback -= 1
                    if backslashes % 2 == 0:
                        in_quotes = not in_quotes
                elif not in_quotes:
                    if ch == "#":
                        # comment to end of line — cmake's lexer reads no
                        # command structure here, and real trees write
                        # unbalanced parens inside comments constantly.
                        break
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
            # force-close cap, same truth as the seed joiner: corrupted
            # fragments (macro-inlined probe bodies whose C source carries
            # unbalanced parens outside any quoted span) never balance, and
            # without the cap the joiner glues the rest of the file into one
            # mega-line — libarchive's tail vanished exactly this way, the
            # unconditional ADD_DEFINITIONS(-DHAVE_CONFIG_H) with it.
            if depth > 0 and "(" in candidate and joined_lines < 24:
                pending = candidate
                joined_lines += 1
                continue
            balanced_lines.append(candidate)
            pending = ""
            depth = 0
            in_quotes = False
            joined_lines = 0
        if pending:
            balanced_lines.append(pending)
        lines = balanced_lines

    # loop-carried facts blindness: a flat single pass convicts loop-assigned
    # variables on their stale pre-loop values — xz's set(HAVE_DECODERS OFF)
    # at top level reads false forever even though the foreach below writes
    # ON, and every if(HAVE_DECODERS) region dies before unrolling can ever
    # materialize the iteration writes. variables mutated inside ANY foreach
    # body convict unknown instead: the chain survives verbatim through the
    # fixpoint rounds, the unroll materializes the writes in program order,
    # and the post-unroll pass — where the loop is gone and the scan finds
    # nothing — convicts them truthfully.
    loop_assigned = set()
    for loop_match in _re.finditer(r"foreach\s*\([^)]*\)(.*?)\bendforeach\b", joined, _re.S | _re.I):
        for mutation in _re.finditer(r"(?:^|\s)(?:set|list)\s*\(\s*([A-Za-z0-9_]+)", loop_match.group(1), _re.M):
            loop_assigned.add(mutation.group(1))
    if _loop_assigned:
        # the recursive body walk re-evaluates taken-chain interiors as fresh
        # text — the foreach that mutates the variable lives OUTSIDE that
        # fragment, and a scan blind to it convicts nested if(HAVE_DECODERS)
        # regions on the stale pre-loop value exactly where the flat scan
        # already failed. the parent scan threads down exactly like facts do.
        loop_assigned |= set(_loop_assigned)
    loop_assigned_pattern = None
    if loop_assigned and len(loop_assigned) < 64:
        loop_assigned_pattern = _re.compile(r"\b(?:" + "|".join(_re.escape(name) for name in sorted(loop_assigned)) + r")\b")

    def _find_chain(start_index):
        """collect the if/elseif/else/endif chain opening at start_index.
        returns (arms, end_index) where arms is a list of (kind, cond,
        body_lines) and end_index is the line after the matching endif."""
        arms = []
        depth = 0
        current_kind = None
        current_cond = ""
        current_body = []
        i = start_index
        while i < len(lines):
            stripped = lines[i].strip()
            head = _head(stripped)
            if head == "if":
                depth += 1
                if depth == 1:
                    current_kind = "if"
                    current_cond = stripped[stripped.index("(") + 1:stripped.rindex(")")] if ")" in stripped else ""
                    current_body = []
                    i += 1
                    continue
                current_body.append(lines[i])
            elif head in ("foreach", "function", "macro", "while") and depth >= 1:
                depth += 1
                current_body.append(lines[i])
            elif head in ("endforeach", "endfunction", "endmacro", "endwhile") and depth > 1:
                depth -= 1
                current_body.append(lines[i])
            elif head == "elseif" and depth == 1:
                arms.append((current_kind, current_cond, current_body))
                current_kind = "elseif"
                current_cond = stripped[stripped.index("(") + 1:stripped.rindex(")")] if ")" in stripped else ""
                current_body = []
            elif head == "else" and depth == 1:
                arms.append((current_kind, current_cond, current_body))
                current_kind = "else"
                current_cond = ""
                current_body = []
            elif head == "endif":
                depth -= 1
                if depth == 0:
                    arms.append((current_kind, current_cond, current_body))
                    return arms, i + 1
                current_body.append(lines[i])
            else:
                if depth >= 1:
                    current_body.append(lines[i])
            i += 1
        # unterminated — emit what was collected as a single unknown arm
        return arms or [(current_kind or "if", current_cond, current_body)], len(lines)

    out_lines = []

    def _walk(start_index, end_index):
        i = start_index
        while i < end_index:
            raw_line = lines[i]
            stripped = raw_line.strip()
            head = _head(stripped)
            if head == "if":
                arms, chain_end = _find_chain(i)
                taken = None
                unknown_hit = False
                for kind, cond, body in arms:
                    if kind == "else":
                        if not unknown_hit:
                            taken = body
                        break
                    if not cond.strip():
                        # empty if() is FALSE in cmake truth — verified against
                        # real cmake: both a literal if() and if(${UNDEFINED})
                        # post-expansion evaluate false. the shape only arises
                        # through undefined-variable expansion (abseil's
                        # if(${ABSL_BUILD_DLL}) on linux), and passing the
                        # chain through verbatim leaked both arms' writes into
                        # positional replay as unconditional mutations.
                        verdict = False
                    elif loop_assigned_pattern is not None and loop_assigned_pattern.search(cond):
                        verdict = None
                    else:
                        verdict = _cond_verdict(cond)
                    if verdict is True:
                        taken = body
                        break
                    if verdict is None:
                        unknown_hit = True
                        break
                if unknown_hit:
                    # the chain stays verbatim for later rounds — and its
                    # interior sets still feed the fact stream conservatively,
                    # both arms, exactly the over-include default.
                    for j in range(i, chain_end):
                        inner_stripped = lines[j].strip()
                        if _head(inner_stripped) == "set":
                            _record_set(inner_stripped)
                        out_lines.append(lines[j])
                elif taken is not None:
                    _walk_body(taken)
                # no true arm and no unknown: the chain drops entirely.
                i = chain_end
                continue
            if head in ("foreach", "function", "macro", "while"):
                # loops and function bodies do not execute linearly — pass
                # through verbatim for the loop-aware machinery downstream.
                depth = 1
                out_lines.append(raw_line)
                i += 1
                while i < end_index and depth:
                    inner_head = _head(lines[i].strip())
                    if inner_head == head or inner_head in ("foreach", "function", "macro", "while", "if"):
                        depth += 1
                    elif inner_head in ("endforeach", "endfunction", "endmacro", "endwhile", "endif"):
                        depth -= 1
                    out_lines.append(lines[i])
                    i += 1
                continue
            if head == "set" and stripped:
                _record_set(stripped)
            elif head == "option" and ")" in stripped:
                # option() executes positionally in cmake truth: a no-op when
                # the variable already exists, otherwise it defines the name
                # to the expanded default. a variable-held default —
                # option(LWS_WITH_MBEDTLS "..." ${LWS_MBEDTLS_DEFAULT}) —
                # expands through the same facts stream, so the option reads
                # the host-configure answer instead of staying unknown: the
                # unknown verdict verbatim-keeps dead sibling branches whose
                # interior sets then poison the fact stream (lws's mbedtls
                # arm feeding set(chose_ssl 1) and killing the openssl
                # composition that actually executes).
                option_body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                option_match = _re.match(r'\s*"?([A-Za-z0-9_]+)"?\s+"[^"]*"\s*(\S+)', option_body)
                if option_match:
                    opt_name, opt_default = option_match.group(1), option_match.group(2)
                    if opt_name not in defined_names and opt_name not in facts:
                        def _opt_expand(m):
                            ref = m.group(1)
                            if ref in facts:
                                return facts[ref]
                            if preset and ref in preset:
                                preset_value = preset[ref]
                                if isinstance(preset_value, bool):
                                    return "1" if preset_value else ""
                                if isinstance(preset_value, (list, tuple)):
                                    return ";".join(str(piece) for piece in preset_value)
                                return str(preset_value)
                            return ""
                        facts[opt_name] = _re.sub(r"\$\{([A-Za-z0-9_]+)\}", _opt_expand, opt_default.strip('"'))
                        defined_names.add(opt_name)
            elif head == "list" and ")" in stripped:
                # any mutation — APPEND/INSERT/REMOVE/etc — executes against
                # the variable in cmake truth, so a DEFINED test below reads
                # it as existing: lws gates its entire probe library
                # composition behind if(DEFINED LIB_LIST) where LIB_LIST only
                # ever accumulates through list(INSERT).
                list_body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                list_tokens = list_body.split()
                if len(list_tokens) >= 2 and _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", list_tokens[1]):
                    defined_names.add(list_tokens[1])
                    facts.setdefault(list_tokens[1], "")
                    if list_tokens[0].upper() in ("APPEND", "PREPEND", "INSERT") and len(list_tokens) > 2:
                        # cmake truth: the mutation executes against the
                        # variable's CURRENT value — the inherited scope
                        # included. lws's lib/CMakeLists.txt appends
                        # drivers/display/lws-display-inset.c onto the 173
                        # units its children exported, and an evaluator that
                        # seeds empty substitutes exactly that one unit into
                        # add_library — the library target hollowed to a
                        # single translation unit. the current value reads
                        # facts first, then the preset inheritance, exactly
                        # like the expansion below does.
                        _lname = list_tokens[1]
                        _litems = [tok.strip('"') for tok in list_tokens[2:] if tok.strip('"') and not tok.startswith("$")]
                        _cur = facts.get(_lname) or ""
                        if not _cur and preset and _lname in preset:
                            _pv = preset[_lname]
                            if isinstance(_pv, (list, tuple)):
                                _cur = ";".join(str(p) for p in _pv)
                            elif isinstance(_pv, bool):
                                _cur = "1" if _pv else ""
                            else:
                                _cur = str(_pv)
                        _existing = [p for p in _cur.split(";") if p] if _cur else []
                        if list_tokens[0].upper() == "PREPEND":
                            _merged = _litems + _existing
                        else:
                            _merged = _existing + [p for p in _litems if p not in _existing]
                        facts[_lname] = ";".join(_merged)
                    elif list_tokens[0].upper() == "REMOVE_ITEM" and len(list_tokens) > 2:
                        # cmake deletes by exact string — but the ./ spelling
                        # is not a difference anyone means: glob captures
                        # normalize it away while the tree's REMOVE_ITEM
                        # keeps the literal spelling (zlog drops its
                        # windows-only unit exactly this way), so compare
                        # both forms the way the filesystem reads them.
                        _lname = list_tokens[1]
                        _drop = set()
                        for tok in list_tokens[2:]:
                            tok = tok.strip('"')
                            if not tok or tok.startswith("$"):
                                continue
                            _drop.add(tok)
                            if tok.startswith("./"):
                                _drop.add(tok[2:])
                            else:
                                _drop.add("./" + tok)
                        if _drop:
                            _cur = facts.get(_lname) or ""
                            if not _cur and preset and _lname in preset:
                                _pv = preset[_lname]
                                if isinstance(_pv, (list, tuple)):
                                    _cur = ";".join(str(p) for p in _pv)
                                else:
                                    _cur = str(_pv)
                            _existing = [p for p in _cur.split(";") if p] if _cur else []
                            facts[_lname] = ";".join(p for p in _existing if p not in _drop)
            elif head == "string" and "(" in stripped and ")" in stripped:
                # string(COMPARE op s1 s2 out) computes host-independent
                # boolean truth at configure time — the is_top_project idiom
                # (COMPARE EQUAL of the source dirs) gates the entire
                # developer-mode surface of modern trees, and an unmodeled
                # write strands every downstream if() on the name unknown.
                str_body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                cmp_match = _re.match(r'(?i)\s*COMPARE\s+(EQUAL|NOTEQUAL|LESS|GREATER|LESS_EQUAL|GREATER_EQUAL)\s+"?([^"\s]+)"?\s+"?([^"\s]+)"?\s+([A-Za-z_][A-Za-z0-9_]*)', str_body)
                if cmp_match:
                    def _cmp_expand(piece):
                        def _sub(m):
                            ref = m.group(1)
                            if ref in facts:
                                return facts[ref]
                            if preset and ref in preset:
                                pv = preset[ref]
                                if isinstance(pv, bool):
                                    return "1" if pv else ""
                                if isinstance(pv, (list, tuple)):
                                    return ";".join(str(p) for p in pv)
                                return str(pv)
                            if ref == "CMAKE_SOURCE_DIR" or ref == "CMAKE_CURRENT_SOURCE_DIR":
                                # in the root file both anchor the tree root —
                                # exactly the equality the idiom tests.
                                return str(base_dir) if base_dir is not None else ""
                            return ""
                        return _re.sub(r"\$\{([A-Za-z0-9_]+)\}", _sub, piece)
                    left = _cmp_expand(cmp_match.group(2))
                    right = _cmp_expand(cmp_match.group(3))
                    cmp_op = cmp_match.group(1).upper()
                    if cmp_op == "EQUAL":
                        cmp_result = left == right
                    elif cmp_op == "NOTEQUAL":
                        cmp_result = left != right
                    elif cmp_op == "LESS":
                        cmp_result = left < right
                    elif cmp_op == "GREATER":
                        cmp_result = left > right
                    elif cmp_op == "LESS_EQUAL":
                        cmp_result = left <= right
                    else:
                        cmp_result = left >= right
                    facts[cmp_match.group(4)] = "1" if cmp_result else ""
                    defined_names.add(cmp_match.group(4))
            elif head == "project" and ")" in stripped and base_dir is not None:
                proj_body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                proj_tokens = proj_body.split()
                if proj_tokens and _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", proj_tokens[0]):
                    facts.setdefault(proj_tokens[0] + "_SOURCE_DIR", str(base_dir))
            elif head == "aux_source_directory" and base_dir is not None and ")" in stripped:
                # aux_source_directory(dir var) is cmake's builtin glob: the
                # directory's own source files, non-recursive, exactly the
                # vocabulary file(GLOB) already proves deterministic at
                # adoption time. zlog composes its entire library through it.
                aux_body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                aux_tokens = aux_body.split()
                if len(aux_tokens) >= 2:
                    aux_dir = aux_tokens[0].strip('"')
                    aux_var = aux_tokens[1].strip('"')
                    if "${" in aux_dir:
                        aux_dir = _re.sub(r"\$\{([A-Za-z0-9_]+)\}", lambda m: facts.get(m.group(1), str(base_dir) if m.group(1) in ("CMAKE_SOURCE_DIR", "CMAKE_CURRENT_SOURCE_DIR", "PROJECT_SOURCE_DIR", "CMAKE_CURRENT_LIST_DIR") else ""), aux_dir)
                    import os as _os_aux
                    if not _os_aux.path.isabs(aux_dir):
                        aux_dir = str(base_dir) + "/" + aux_dir
                    collected = []
                    try:
                        for entry in sorted(_os_aux.listdir(aux_dir)):
                            if entry.lower().endswith((".c", ".cc", ".cpp", ".cxx", ".c++", ".m", ".mm", ".s", ".asm")) and _os_aux.path.isfile(aux_dir + "/" + entry):
                                collected.append("./" + entry)
                    except OSError:
                        pass
                    if collected and _re.match(r"^[A-Za-z0-9_+-]+$", aux_var):
                        facts[aux_var] = ";".join(collected)
                        defined_names.add(aux_var)
            elif head == "file" and base_dir is not None and ")" in stripped:
                # file(GLOB var patterns...) resolves against the tree at
                # configure time in cmake itself — expanding it here is
                # adoption fidelity, not approximation: qlibc's nested
                # foreach cartesian product builds the pattern list and the
                # target sources exist only through the expansion.
                file_body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                file_tokens = file_body.split()
                if len(file_tokens) >= 3 and file_tokens[0].upper() in ("GLOB", "GLOB_RECURSE"):
                    recurse = file_tokens[0].upper() == "GLOB_RECURSE"
                    glob_var = file_tokens[1]
                    import glob as _glob
                    import os as _os
                    raw_patterns = []
                    skip_next = False
                    for tok in file_tokens[2:]:
                        if skip_next:
                            skip_next = False
                            continue
                        if tok.upper() in ("FOLLOW_SYMLINKS", "LIST_DIRECTORIES"):
                            skip_next = True
                            continue
                        if tok.upper() in ("RELATIVE", "CONFIGURE_DEPENDS"):
                            if tok.upper() == "RELATIVE":
                                skip_next = True
                            continue
                        raw_patterns.append(tok.strip('"'))
                    def _glob_expand_piece(piece):
                        def _sub(m):
                            # full list value — the split below re-splices
                            # every element into its own pattern exactly the
                            # way cmake's list expansion would.
                            ref = m.group(1)
                            if ref in facts:
                                return facts[ref]
                            # the anchor family is static truth at adoption
                            # time exactly like the comparison expansion
                            # above — lz4 derives every glob from
                            # ${CMAKE_CURRENT_SOURCE_DIR}/../.. verbatim, and
                            # an anchor reading empty silences the whole
                            # pattern into zero targets extracted.
                            if ref in ("CMAKE_SOURCE_DIR", "CMAKE_CURRENT_SOURCE_DIR", "PROJECT_SOURCE_DIR", "CMAKE_CURRENT_LIST_DIR"):
                                return str(base_dir)
                            return ""
                        return _re.sub(r"\$\{([A-Za-z0-9_]+)\}", _sub, piece)
                    matches = []
                    expanded_patterns = []
                    for pat in raw_patterns:
                        # a variable-held pattern list arrives semicolon-
                        # joined — cmake lists splice into the argument
                        # positions exactly, each element its own pattern.
                        expanded_patterns.extend(piece for piece in _glob_expand_piece(pat).split(";") if piece)
                    for expanded_pat in expanded_patterns:
                        if not expanded_pat or ("*" not in expanded_pat and "?" not in expanded_pat):
                            continue
                        full_pat = expanded_pat if _os.path.isabs(expanded_pat) else _os.path.join(str(base_dir), expanded_pat)
                        glob_pats = [full_pat]
                        if recurse and "**" not in full_pat:
                            # cmake's GLOB_RECURSE descends every directory
                            # below the pattern's static prefix — python's
                            # glob needs the ** spelling for the same walk:
                            # qlibc's utilities/*.c must reach utilities/md5/.
                            sep = _os.sep
                            if sep in full_pat:
                                head_part, _, tail_part = full_pat.rpartition(sep)
                                glob_pats.append(head_part + sep + "**" + sep + tail_part)
                        for gp in glob_pats:
                            for hit in _glob.glob(gp, recursive=recurse):
                                if _os.path.isfile(hit):
                                    matches.append(hit)
                    if matches and _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", glob_var):
                        joined_matches = ";".join(sorted(dict.fromkeys(matches)))
                        facts[glob_var] = joined_matches
                        # the expansion is cmake's own configure-time truth —
                        # materialize it as the set() the downstream scans
                        # read, or the variable resolves to nothing textually.
                        # whitespace-separated in the materialization: cmake
                        # reads both spellings as the same list, and every
                        # downstream scan tokenizes on whitespace.
                        raw_line = "set(" + glob_var + " " + " ".join(sorted(dict.fromkeys(matches))) + ")"
                        stripped = raw_line
            elif head == "option" and ")" in stripped:
                # option(NAME "doc" default) is an assignment of its default —
                # absent default is OFF exactly the way cmake declares it.
                # the doc string is one quoted token however many spaces it
                # carries: a whitespace-naive split reads its second word as
                # the default value — xz's option(ENABLE_SMALL "Reduce code
                # size ...") seeded the literal string "code" (truthy!)
                # exactly this way, and every if(ENABLE_SMALL) below took
                # the small-code path.
                body = stripped[stripped.index("(") + 1:stripped.rindex(")")]
                tokens = body.split()
                if len(tokens) >= 1 and _re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tokens[0]):
                    rest = body.split(None, 1)[1].strip() if len(tokens) >= 2 else ""
                    value = "OFF"
                    if rest.startswith('"'):
                        close = rest.find('"', 1)
                        if close >= 0:
                            after = rest[close + 1:].strip()
                            if after:
                                value = after.split()[0].strip('"')
                    elif tokens[1:]:
                        # unquoted doc spelling — the second token is the doc,
                        # a third would be the value.
                        value = tokens[2].strip('"') if len(tokens) >= 3 else "OFF"
                    # a variable-held default carries the tree's own decision —
                    # lz4 spells option(LZ4_BUILD_CLI "doc" ${LZ4_BUILD_CLI_DEFAULT})
                    # exactly, the variable convicting ON one region above.
                    # cmake dereferences it at the option() position; the
                    # literal "${...}" string is truthy garbage either way.
                    var_ref = _re.match(r"^\$\{([A-Za-z0-9_]+)\}$", value)
                    if var_ref:
                        value = facts.get(var_ref.group(1), "OFF") or "OFF"
                    facts.setdefault(tokens[0], value)
            elif head == "cmake_dependent_option" and ")" in stripped:
                # cmake_dependent_option(NAME "doc" default "condition" force)
                # is fixed module vocabulary: the condition holds -> the
                # normal default; otherwise the forced value.
                dep_match = _re.match(r'\s*([A-Za-z0-9_]+)\s+"[^"]*"\s+(\S+)\s+(?:"([^"]+)"|(\S+))\s+(ON|OFF|TRUE|FALSE|YES|NO|1|0)\s*', stripped[stripped.index("(") + 1:stripped.rindex(")")])
                if dep_match:
                    dep_verdict = _cond_verdict(dep_match.group(3) or dep_match.group(4))
                    dep_default = dep_match.group(2)
                    # the default is canonically variable-held — curl spells
                    # cmake_dependent_option(CURL_USE_OPENSSL "doc"
                    # ${_openssl_default} ...) where the variable is the
                    # backend-selection outcome one region above. dereference
                    # exactly like the option() path; a truthy literal string
                    # is garbage either way, matching cmake's dereference at
                    # the declaration position.
                    dep_var_ref = _re.match(r"^\$\{([A-Za-z0-9_]+)\}$", dep_default)
                    if dep_var_ref:
                        dep_default = facts.get(dep_var_ref.group(1)) or None
                    if dep_default is not None and dep_verdict is True:
                        facts[dep_match.group(1)] = dep_default
                    elif dep_verdict is False:
                        facts[dep_match.group(1)] = dep_match.group(5)
            out_lines.append(raw_line)
            i += 1

    def _walk_body(body_lines):
        sub_text = "\n".join(body_lines) + "\n"
        sub_result = cmake_sequential_evaluate(sub_text, preset=preset, external_assigned=external_assigned, convict_undefined=convict_undefined, join_multiline=join_multiline, _facts=facts, base_dir=base_dir, _loop_assigned=loop_assigned)
        out_lines.extend(sub_result.rstrip("\n").splitlines() if sub_result.strip() else [])

    _walk(0, len(lines))
    return "\n".join(out_lines) + "\n"


_FIXPOINT_CACHE: dict = {}
_FIXPOINT_CACHE_CAP = 128


def _freeze_eval_arg(value):
    if isinstance(value, dict):
        return tuple(sorted((str(k), _freeze_eval_arg(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_freeze_eval_arg(v) for v in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(str(v) for v in value)
    return value


def evaluate_cmake_fixpoint(text: str, preset=None, preserve_unknown=False, probe_facts=None, drop_dead=False, external_assigned=None, convict_undefined=False, join_multiline=True, base_dir=None, probe_vocabulary=None) -> str:
    """memoized facade — the adoption pipeline re-evaluates the same file
    text through several passes (probe scan, inheritance scan, extraction
    scan, target scan), each costing up to four sequential rounds. exact
    duplicate calls collapse to one evaluation; the key freezes every input
    because the result is a pure function of all of them."""
    try:
        key = (
            hash(text),
            hash(repr(_freeze_eval_arg(preset))),
            hash(repr(_freeze_eval_arg(probe_facts))),
            hash(repr(_freeze_eval_arg(external_assigned))),
            hash(repr(_freeze_eval_arg(probe_vocabulary))),
            bool(preserve_unknown), bool(drop_dead), bool(convict_undefined), bool(join_multiline),
            str(base_dir) if base_dir is not None else "",
        )
    except (TypeError, ValueError):
        key = None
    if key is not None:
        cached = _FIXPOINT_CACHE.get(key)
        if cached is not None and cached[0] == hash(text):
            return cached[1]
    result = _evaluate_cmake_fixpoint_uncached(text, preset=preset, preserve_unknown=preserve_unknown, probe_facts=probe_facts, drop_dead=drop_dead, external_assigned=external_assigned, convict_undefined=convict_undefined, join_multiline=join_multiline, base_dir=base_dir, probe_vocabulary=probe_vocabulary)
    if key is not None:
        if len(_FIXPOINT_CACHE) >= _FIXPOINT_CACHE_CAP:
            _FIXPOINT_CACHE.clear()
        _FIXPOINT_CACHE[key] = (hash(text), result)
    return result


def _evaluate_cmake_fixpoint_uncached(text: str, preset=None, preserve_unknown=False, probe_facts=None, drop_dead=False, external_assigned=None, convict_undefined=False, join_multiline=True, base_dir=None, probe_vocabulary=None) -> str:
    """iterative conditional evaluation: assignments inside branches that
    evaluate true become facts enabling further branch evaluation — cmake
    executes this way naturally, and expat's unicode chain (the STREQUAL
    branch feeding the if(_EXPAT_UNICODE) guard) only resolves through the
    fixpoint. three rounds is past every real chain depth; oscillation does
    not happen because evaluation is monotone — facts only ever strip more.

    probe_facts carries adoption-time probe answers ({var: "1"/"0"}) — the
    fixed-point evaluator's input. a probe answer is external truth about
    the host exactly like the platform constants; same-file assignments
    still override it, which is cmake's own scoping rule.
    """
    import re as _re

    # sequential program-order facts are the stable foundation: the
    # scan-evaluate rounds below oscillate on self-referential cascades
    # (xz's ENABLE_NLS option-then-set-OFF consumes its own evidence),
    # because a mutation inside a region conditioned on the same variable
    # strips itself once applied and the rescan forgets it. the sequential
    # walk executes the way cmake does — once, top to bottom — so its facts
    # overlay every round's scan and the oscillation cannot happen.
    text_assigned_names = set()
    for assign_match in _re.finditer(r'(?im)^\s*(?:set|option)\s*\(\s*"?([A-Za-z0-9_+-]+)"?', text):
        text_assigned_names.add(assign_match.group(1))
    # external_assigned protects cross-file truth from undefined-conviction:
    # a variable assigned in a SIBLING file genuinely reads unknown here.
    # but a name this very text assigns is position-bound, and the sequential
    # walk already threads it exactly the way cmake executes — protecting it
    # anyway makes every gate that reads it before its assignment line
    # undecidable instead of false, which is the opposite of cmake truth:
    # curl's CA-bundle autodetect reads CURL_CA_BUNDLE_SET above the chain
    # that produces it, the correct answer there is false, and the
    # protection is exactly what poisoned the gate when tree-wide assigned
    # names were fed unfiltered.
    if external_assigned:
        external_assigned = set(external_assigned) - text_assigned_names
    # the sequential pass runs first: regions resolve against position-correct
    # facts exactly the way cmake executes — a mutation can never poison its
    # own enclosing gate, because the gate already evaluated with the
    # pre-mutation state. what survives unknown here still gets the fixpoint
    # rounds below, where scan-discovered facts keep resolving it.
    evaluated = cmake_sequential_evaluate(text, preset=preset, probe_facts=probe_facts, external_assigned=external_assigned, convict_undefined=convict_undefined, join_multiline=join_multiline, base_dir=base_dir, probe_vocabulary=probe_vocabulary)
    # rounds seed only from probe facts: anything the text itself assigns is
    # position-bound — feeding it back as a position-zero fact re-poisons the
    # gates the sequential pass already evaluated with pre-mutation state
    # (curl's CURL_DISABLE_LDAP chain is the canonical casualty).
    facts = dict(probe_facts or {})
    for _round in range(3):
        round_facts = {}
        for set_match in _re.finditer(r'(?im)^\s*set\s*\(\s*"?([A-Za-z0-9_+-]+)"?\s+([^)]*?)\)', cmake_unconditional_text(evaluated)):
            # multi-token values are cmake lists — semicolon-joining them is
            # cmake's own encoding, and IN_LIST evaluation reads exactly that
            # form (xz's ENCODERS/SUPPORTED_FILTERS filter-selection chains).
            body_text = set_match.group(2)
            # the cache form carries metadata after the keyword, and the
            # keyword tokens themselves are never the value — a scan that
            # joined them would convict valueless cache declarations true
            # (set(KNOB CACHE PATH "doc") declares emptiness exactly).
            cache_cut = _re.search(r"(?:^|\s)CACHE(?:\s|$)", body_text)
            if cache_cut:
                body_text = body_text[:cache_cut.start()]
            tokens = [tok.strip('"') for tok in body_text.split() if tok.strip('"')]
            if tokens:
                # last assignment wins — cmake executes set() imperatively,
                # so xz's ENABLE_NLS=ON-then-OFF cascade resolves to OFF.
                # the previous round's facts lose to the fresh scan for the
                # same reason: the newer scan sees deeper into the cascade.
                round_facts[set_match.group(1)] = ";".join(tokens)
        # position discipline: a fact the text itself assigns is position-
        # bound — feeding it back as a position-zero seed re-poisons the very
        # gate the sequential pass already evaluated with pre-mutation state
        # (curl's CURL_DISABLE_LDAP chain). only names the text never assigns
        # may enrich the seed; same-text assignments are already threaded
        # correctly by the sequential walk itself.
        merged_facts = dict(facts)
        for scan_name, scan_value in round_facts.items():
            if scan_name not in text_assigned_names:
                merged_facts[scan_name] = scan_value
        round_facts = merged_facts
        # every round re-runs the sequential pass with the enriched fact
        # base — never flat-fact evaluation of the original text, because
        # position-correctness is the whole point: a mutation must not
        # reach back above its own line into the enclosing gate.
        re_evaluated = cmake_sequential_evaluate(text, preset=preset, probe_facts=round_facts, external_assigned=external_assigned, convict_undefined=convict_undefined, join_multiline=join_multiline, base_dir=base_dir, probe_vocabulary=probe_vocabulary)
        if re_evaluated == evaluated:
            break
        evaluated = re_evaluated
        facts = round_facts
    # convergent conviction: a variable the text assigns but whose every
    # assignment vanished from the converged output is undefined in the real
    # configure — each of its set()s lived and died inside branches the
    # evaluation itself convicted false. yet the unknown-chain over-include
    # already fed those dead assignments into the fact stream (the walk
    # honestly cannot know a branch is dead until the facts it feeds convict
    # it), and that poison inverts cascades: zmq's set(ZMQ_USE_GNUTLS 1)
    # inside the never-taken if(GNUTLS_FOUND) made NOT ZMQ_USE_GNUTLS convict
    # false on a host without gnutls, killing the builtin-sha1 chain that is
    # the true configure answer. pinning the dead name as defined-empty is
    # not conviction — it is a plain fact, so the conviction exemptions
    # (tree-assigned names stay potentially-true) do not even apply: the
    # evidence is the converged output itself. two rounds because the first
    # pin can expose further deaths downstream of the newly-dead gates.
    for _convict_round in range(2):
        dead_pins = {}
        # one pass over the evaluated text collects every surviving
        # assignment — the per-name regex search was O(names x text) and
        # wolfssl's five-thousand-line CMakeLists hung the pipeline on
        # exactly that quadratic scan. the truth the scan reads is set
        # membership either way.
        _surviving = set()
        for _surv_match in _re.finditer(r'(?im)^\s*(?:set|option)\s*\(\s*"?([A-Za-z0-9_+-]+)', evaluated):
            _surviving.add(_surv_match.group(1))
        for dead_match in _re.finditer(r'(?im)^\s*(?:set|option)\s*\(\s*"?([A-Za-z0-9_+-]+)', text):
            dead_name = dead_match.group(1)
            if dead_name in facts or dead_name in dead_pins:
                continue
            if preset and dead_name in preset:
                # externally-seeded truth is not the text's to kill: the
                # find-module result variables (OPENSSL_LIBRARIES and its
                # family) assign ONLY inside branches that are dead once the
                # package is found — the lookup succeeded before the text
                # ran — so pinning them empty convicts the host truth the
                # seeding itself established, and every downstream
                # if(OPENSSL_LIBRARIES) composition dies with it. lws's
                # LIB_LIST insertion vanished exactly here.
                continue
            if dead_name not in _surviving:
                dead_pins[dead_name] = ""
        if not dead_pins:
            break
        pinned_facts = dict(facts)
        pinned_facts.update(dead_pins)
        re_evaluated = cmake_sequential_evaluate(text, preset=preset, probe_facts=pinned_facts, external_assigned=external_assigned, convict_undefined=convict_undefined, join_multiline=join_multiline, base_dir=base_dir, probe_vocabulary=probe_vocabulary)
        if re_evaluated == evaluated:
            break
        evaluated = re_evaluated
        facts = pinned_facts
    if drop_dead:
        # platform-dead assignments: a variable whose every set() lives inside
        # a NON-NESTED branch provably false on the host (libevent's
        # if(WIN32 AND NOT CYGWIN) set(EVENT__HAVE_WEPOLL 1) on linux) is
        # undefined in the real configure, and undefined is false in cmake.
        # unknown conditions never convict — over-include stays the default
        # everywhere a static read honestly cannot decide. nested blocks are
        # invisible to this scan, which is the honest incomplete direction.
        import re as _re2

        def _verdict(cond):
            probe_text = f"if({cond})\nset(CLAP_COND_PROBE 1)\nendif()\n"
            probe_out = evaluate_cmake_options(probe_text, preset=preset, extra_vars=dict(facts) or None, preserve_unknown=True)
            return False if "CLAP_COND_PROBE" not in probe_out else (True if "if(" not in probe_out else None)

        # nesting-aware scan: a set() inside a provably-false branch is dead no
        # matter how deep it nests, because the false ancestor strips the whole
        # subtree (curl's CoreFoundation link flags live three levels inside
        # if(APPLE)). else() flips the innermost branch — a false if's else is
        # live — so the stack tracks per-level truth and dead means EVERY
        # enclosing level is either true-or-dead-by-ancestor with at least one
        # false conviction. unknowns never convict, either direction.
        dead_candidates = {}
        # stack entries: list of per-level states; state is one of
        # "live" (taken), "dead" (provably not taken), "unknown"
        stack = []
        def _dead_now():
            if not stack:
                return False
            if any(state == "dead" for state in stack):
                return True
            return False
        for raw_line in text.splitlines():
            stripped_line = raw_line.strip()
            low = stripped_line.lower()
            if re.match(r"if\s*\(", low):
                cond = stripped_line[stripped_line.index("(") + 1:stripped_line.rindex(")")].strip() if ")" in stripped_line else stripped_line[2:].strip()
                v = _verdict(cond)
                if v is False:
                    stack.append("dead")
                elif v is True:
                    stack.append("live")
                else:
                    stack.append("unknown")
                continue
            if re.match(r"elseif\s*\(", low):
                if stack:
                    top = stack.pop()
                    if top == "dead":
                        # the if-branch was false — elseif gets its own verdict
                        cond = stripped_line[stripped_line.index("(") + 1:stripped_line.rindex(")")].strip() if ")" in stripped_line else ""
                        v = _verdict(cond)
                        stack.append("dead" if v is False else ("live" if v is True else "unknown"))
                    else:
                        # if-branch taken or unknown — elseif content never runs
                        # when taken, and stays unknown when unknown.
                        stack.append("dead" if top == "live" else "unknown")
                continue
            if low.startswith("else"):
                if stack:
                    top = stack.pop()
                    stack.append("live" if top == "dead" else ("dead" if top == "live" else "unknown"))
                continue
            if re.match(r"endif\b", low):
                if stack:
                    stack.pop()
                continue
            # list(APPEND x ...) writes x exactly like set() does — curl's
            # platform link libraries accumulate through appends inside the
            # same dead branches.
            set_match = re.match(r'(?i)(?:set|list)\s*\(\s*(?:APPEND\s+)?"?([A-Za-z0-9_+-]+)"?', stripped_line)
            if set_match and _dead_now():
                dead_candidates.setdefault(set_match.group(1), True)
        # a var assigned anywhere outside a false block stays alive —
        # option() counts exactly like set(): pcre2's BUILD_PCRE2GREP is
        # optioned live at top level and set(OFF) only inside a dead
        # NOT-width region, and a rescue scan blind to option() convicts
        # the option itself, killing every target gated on it.
        for set_match in _re2.finditer(r'(?im)^\s*(?:set|option)\s*\(\s*"?([A-Za-z0-9_+-]+)"?', cmake_unconditional_text(evaluated)):
            dead_candidates.pop(set_match.group(1), None)
        if dead_candidates:
            dead_facts = dict(facts)
            for var in dead_candidates:
                dead_facts.setdefault(var, "0")
            # the dead-fact re-evaluation must go through the SAME sequential
            # program-order walk the rounds use — re-running the original text
            # through the flat evaluator here discarded every position-correct
            # verdict the sequential pass already reached, re-inflating dead
            # regions into floating content (expat's XML_UNICODE defines
            # survived exactly this way: the flat read over-includes both
            # arms of the CHAR_TYPE chain, last-wins ON, and the if(_EXPAT_UNICODE)
            # gate re-opens).
            # NOTE: re-running this through the sequential walk instead of the
            # flat evaluator was tried and regresses accumulation-chain source
            # extraction (expat's _EXPAT_C_SOURCES base list) — the correct
            # design needs the sequential substitution to thread unknown-region
            # accumulation first. documented in the frontier notes.
            # position-bound names cannot resolve from the configure-time
            # preset in a flat re-evaluation: the harvest seeds them with
            # their PRE-loop value (xz's HAVE_DECODERS=OFF at top level,
            # before the decoder loop writes ON), and reading that as truth
            # convicts every post-mutation gate backwards. the sequential
            # walk already threaded those positions correctly; what the flat
            # pass can honestly add is only the dead-pin conviction. stripping
            # the text's own assignments from the preset leaves them unknown
            # here — preserved — which is the honest direction for a
            # position-blind evaluation.
            final_preset = {key: value for key, value in (preset or {}).items() if key not in text_assigned_names}
            evaluated = evaluate_cmake_options(text, preset=final_preset, extra_vars=dead_facts, preserve_unknown=True)
    if preserve_unknown:
        return evaluated if evaluated.endswith("\n") else evaluated + "\n"
    # the flat over-include form: structural lines drop, conditional content
    # stays — the honest over-include the dedupe and confidence layers carry.
    flat = []
    for line in evaluated.splitlines():
        if _re.match(r"(?i)^\s*(if|endif|else|elseif)\b", line):
            continue
        flat.append(line)
    return "\n".join(flat) + "\n"


def _strip_grouping_quotes(token: str) -> str:
    """strip cmake grouping quotes without eating escaped payload quotes:
    -DVERSION=\\"2.1.4\\" ends in an ESCAPED quote that is the string
    literal itself, never a delimiter — a blind strip('"') amputates it
    and leaves an orphan backslash in the define value."""
    if token.startswith(chr(34)) and not token.startswith(chr(92)):
        token = token[1:]
    if token.endswith(chr(34)) and (len(token) < 2 or token[-2] != chr(92)):
        token = token[:-1]
    return token


def _cmake_unescape(text: str) -> str:
    """cmake processes escapes inside quoted arguments: \\ and \" are the
    literal characters, \n \t the control ones. a capture blind to the
    layer reads set(X "\"lld\"") as backslash fragments instead of the
    five-character value "lld" the substitution consumes."""
    out = []
    i = 0
    escapes = {"n": "\n", "t": "\t"}
    while i < len(text):
        if text[i] == chr(92) and i + 1 < len(text):
            nxt = text[i + 1]
            if nxt in (chr(34), chr(92)):
                out.append(nxt)
                i += 2
                continue
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def capture_cmake_filelist_manifests(text, base_dir=None, variables=None):
    """the filelist-manifest idiom: a file(READ) of a plain-text source
    manifest feeding a foreach whose body discriminates plain entries from
    host-tagged ones — wiredtiger's parse_filelist_source reads its
    260-entry dist/filelist exactly this way, and the full emulation of
    the loop (list(LENGTH) facts driving region truth) is strictly the
    same computation as evaluating the manifest's own semantics: lines
    are entries, #-lines are comments, a two-field entry is path + host
    tag included exactly when the tag names this host. the recognition
    only fires on the complete structural shape; anything partial keeps
    the usual invisibility. evaluation-independent static truth: the
    manifest file and the host tags are fixed, so the answer is the same
    on the raw and the evaluated stream."""
    import re as _re
    out = {}
    variables = variables or {}
    for fr in _re.finditer(r'(?im)^\s*file\s*\(\s*READ\s+"?([^")\s]+)"?\s+([A-Za-z0-9_+-]+)[^)]*\)', text):
        manifest_path, manifest_var = fr.group(1), fr.group(2)
        expanded_path = manifest_path
        for _hop in range(4):
            refm = _re.search(r"\$\{([A-Za-z0-9_]+)\}", expanded_path)
            if not refm:
                break
            refvals = variables.get(refm.group(1))
            if not refvals or len(refvals) != 1:
                break
            expanded_path = expanded_path[:refm.start()] + refvals[0] + expanded_path[refm.end():]
        if "$" in expanded_path:
            continue
        candidate = expanded_path.strip('"')
        if base_dir is not None and not candidate.startswith("/"):
            candidate = str(base_dir) + "/" + candidate
        fe = _re.search(
            r"(?ims)^\s*foreach\s*\(\s*([A-Za-z0-9_]+)\s+\$\{" + _re.escape(manifest_var) + r"\}\s*\)(.*?)^\s*endforeach",
            text,
        )
        if not fe or "list" not in fe.group(2) or "APPEND" not in fe.group(2).upper():
            continue
        acc_match = _re.search(r"list\s*\(\s*APPEND\s+([A-Za-z0-9_+-]+)", fe.group(2), _re.I)
        if not acc_match:
            continue
        acc_var = acc_match.group(1)
        try:
            raw_lines = open(candidate, encoding="utf-8", errors="ignore").read().splitlines()
        except OSError:
            continue
        import platform as _platform
        host_tags = set()
        if not _platform.system().startswith("Windows"):
            host_tags.add("POSIX_HOST")
            if _platform.system() == "Linux":
                host_tags.add("LINUX_HOST")
            elif _platform.system() == "Darwin":
                host_tags.add("DARWIN_HOST")
        machine = _platform.machine().lower()
        if machine in ("x86_64", "amd64"):
            host_tags.add("X86_HOST")
        elif machine in ("aarch64", "arm64"):
            host_tags.add("ARM64_HOST")
        entries = []
        for raw_line in raw_lines:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            fields = line.split()
            if len(fields) == 1:
                entries.append(fields[0])
            elif len(fields) >= 2 and fields[-1] in host_tags:
                entries.append(fields[0])
        if entries:
            out[acc_var] = entries
            # the accumulation hands off through set(outvar ${acc}) — carry
            # it so the consumer reads the manifest truth under its own name.
            handoff = _re.search(
                r"(?im)^\s*set\s*\(\s*([A-Za-z0-9_+-]+)\s+\$\{" + _re.escape(acc_var) + r"\}",
                text,
            )
            if handoff:
                out.setdefault(handoff.group(1), list(entries))
    return out


def capture_cmake_variables(text: str, base_dir=None, preset_vars=None, probe_facts=None, skip_unknown_regions=False, export_names=None) -> dict:
    """the ordered assignment vocabulary of a cmake file: set(), list(APPEND)
    and file(GLOB) in file order, because cmake is imperative and the
    ordering IS the semantics. exposed for directory-scope inheritance:
    a parent CMakeLists' variables flow into add_subdirectory children."""
    import re as _re
    # function/macro definition bodies never execute at capture time — cmake
    # truth is the body runs when invoked, and the invocation inlining is a
    # separate concern upstream of this scan. leaving the body inline is not
    # merely over-capture: its contents are arbitrary text (c-ares' transform
    # helper builds cmake source out of regex replacements whose quoted
    # arguments carry unbalanced parentheses-by-design), and that text jams
    # the evaluation pipeline into dropping assignments captured BEFORE the
    # definition — c-ares lost every RECVFROM/SEND_TYPE chain variable exactly
    # this way, and ares_config.h emitted the type defines empty.
    blanked_lines = []
    body_depth = 0
    for capture_line in text.split("\n"):
        stripped_head = capture_line.strip()
        if body_depth == 0 and _re.match(r"(?i)(function|macro)\s*\(", stripped_head):
            body_depth = 1
            continue
        if body_depth:
            if _re.match(r"(?i)(function|macro)\s*\(", stripped_head):
                body_depth += 1
            elif _re.match(r"(?i)(endfunction|endmacro)\s*\(", stripped_head):
                body_depth -= 1
            continue
        blanked_lines.append(capture_line)
    text = unroll_cmake_foreach("\n".join(blanked_lines))
    # the capture's own evaluation pass must see the same truth the
    # extraction saw: re-evaluating bare, a region gated on a probe or
    # found-package answer reads unknown and either survives to poison the
    # scan or swallows the conditional assignments whole — libzip's
    # set(HAVE_OPENSSL 1) inside elseif(OPENSSL_FOUND) vanished from the
    # inheritance capture exactly this way, and every crypto backend
    # compiled at once.
    # join_multiline=False on purpose: the incoming text has already been
    # through one evaluation pass whose own joiner collapsed the genuine
    # multiline commands into logical lines — nothing remains for a second
    # joiner to legitimately glue. what it CAN do is re-jam: probe bodies
    # are C source in quoted multiline strings, evaluation can cut a region
    # through one, and the orphaned fragment carries unbalanced quotes that
    # wedge the joining state machine into gluing every following command
    # onto one mega-line — invisible to this scanner, which is line-anchored.
    # libzip's set(HAVE_OPENSSL 1) vanished from the inheritance capture
    # exactly that way.
    # join_multiline=False: the incoming text has already been through one
    # evaluation pass whose joiner collapsed the genuine multiline commands
    # into logical lines — nothing legitimate remains for a second joiner.
    # what it CAN do is re-jam: probe bodies are C source in multiline
    # quoted strings, evaluation can cut a region through one, and the
    # orphaned fragment's unbalanced quotes wedge the joining machine into
    # gluing every later command onto one mega-line — invisible to the
    # line-anchored scan. libzip's set(HAVE_OPENSSL 1) vanished from the
    # inheritance capture exactly that way. the conditional-shim contract
    # no longer depends on the gluing accident either: the region-aware
    # scan below discriminates unknown-chain assignments structurally.
    # preserve_unknown only when the caller asked for region
    # discrimination: the flattened over-include is the inheritance
    # contract (libxml2's MATCHES-chain version sets capture exactly
    # through it), while substitution capture must see the markers to
    # know what cmake never promised.
    stripped = _strip_cmake_comments(evaluate_cmake_fixpoint(text, probe_facts=probe_facts, convict_undefined=probe_facts is not None, preserve_unknown=skip_unknown_regions, join_multiline=False))
    variables = {}
    if base_dir is not None:
        # CMAKE_CURRENT_SOURCE_DIR is per-directory by definition — but the
        # tree anchors are ROOT constants in cmake, inherited from the parent
        # scope: a child file must never re-anchor PROJECT_SOURCE_DIR at its
        # own directory or the tool target's includes (curl's lib/ root)
        # misresolve one level deep.
        variables["CMAKE_CURRENT_SOURCE_DIR"] = [str(base_dir)]
        variables.setdefault("CMAKE_CURRENT_LIST_DIR", [str(base_dir)])
        # clap configures in-tree, so the binary dir IS the source dir of the
        # declaring file — the same rooting configure_file outputs follow.
        # generated-source references spell exactly this anchor:
        # ${CMAKE_CURRENT_BINARY_DIR}/zip_err_str.c is libzip's error-string
        # table unit, and without the seed the token never resolves.
        variables.setdefault("CMAKE_CURRENT_BINARY_DIR", [str(base_dir)])
    if preset_vars:
        for key, value in preset_vars.items():
            variables.setdefault(key, list(value))
    if base_dir is not None:
        variables.setdefault("CMAKE_SOURCE_DIR", [str(base_dir)])
        variables.setdefault("PROJECT_SOURCE_DIR", [str(base_dir)])
        # GNUInstallDirs' standard values are fixed cmake vocabulary, not
        # computation: the default prefix is /usr/local and every FULL_
        # variant derives by concatenation. trees that include the module
        # consume exactly these spellings — libxml2's XML_SYSCONFDIR chain
        # ends here. a tree that overrides the prefix re-assigns and wins,
        # which is cmake's own ordering.
        variables.setdefault("CMAKE_INSTALL_PREFIX", ["/usr/local"])
        # the library affix family is platform-fixed vocabulary exactly like
        # the system name: cmake documents them per-platform and no probe
        # computes them. MODULE_EXTENSION chains end here — libxml2 derives
        # it straight from CMAKE_SHARED_LIBRARY_SUFFIX.
        import sys as _sys
        # CMAKE_SYSTEM_NAME is host truth exactly like the library affixes —
        # and string(REGEX MATCH "SunOS" SOLARIS "${CMAKE_SYSTEM_NAME}")
        # derivations (libevent's platform link vocabulary) can only convict
        # when the input exists.
        _host_sysname = "Windows" if _sys.platform.startswith("win") else ("Darwin" if _sys.platform == "darwin" else "Linux")
        variables.setdefault("CMAKE_SYSTEM_NAME", [_host_sysname])
        _shared_suffix = ".dll" if _sys.platform.startswith("win") else (".dylib" if _sys.platform == "darwin" else ".so")
        variables.setdefault("CMAKE_SHARED_LIBRARY_SUFFIX", [_shared_suffix])
        variables.setdefault("CMAKE_SHARED_LIBRARY_PREFIX", ["" if _sys.platform.startswith("win") else "lib"])
        variables.setdefault("CMAKE_STATIC_LIBRARY_SUFFIX", [".lib" if _sys.platform.startswith("win") else ".a"])
        variables.setdefault("CMAKE_STATIC_LIBRARY_PREFIX", ["" if _sys.platform.startswith("win") else "lib"])
        for _name, _suffix in (
            ("BINDIR", "bin"), ("SBINDIR", "sbin"), ("LIBDIR", "lib"),
            ("LIBEXECDIR", "libexec"), ("INCLUDEDIR", "include"),
            ("SYSCONFDIR", "etc"), ("DATADIR", "share"), ("MANDIR", "share/man"),
        ):
            variables.setdefault("CMAKE_INSTALL_FULL_" + _name, ["/usr/local/" + _suffix])
            # the non-FULL variants are the prefix-relative spellings —
            # GNUInstallDirs defines both families and pc-file templates
            # (c-ares's libcares.pc) substitute the relative ones exactly.
            variables.setdefault("CMAKE_INSTALL_" + _name, [_suffix])
    if base_dir is not None:
        # project(name ...) defines <name>_SOURCE_DIR — gtest spells its
        # include root through it.
        project_match = _re.search(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_+-]+)", stripped)
        if project_match:
            variables.setdefault(project_match.group(1) + "_SOURCE_DIR", [str(base_dir)])
            variables.setdefault("PROJECT_NAME", [project_match.group(1)])
            variables.setdefault("CMAKE_PROJECT_NAME", [project_match.group(1)])
    # project(name VERSION x.y.z) defines the PROJECT_VERSION family —
    # expat's PACKAGE_VERSION expands through exactly this chain.
    version_match = _re.search(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_+-]+)[^)]*?VERSION\s+([0-9]+)(?:\.([0-9]+))?(?:\.([0-9]+))?", stripped)
    if version_match:
        parts = [version_match.group(2), version_match.group(3) or "0", version_match.group(4) or "0"]
        variables.setdefault("PROJECT_VERSION", [".".join(parts)])
        variables.setdefault("PROJECT_VERSION_MAJOR", [parts[0]])
        variables.setdefault("PROJECT_VERSION_MINOR", [parts[1]])
        variables.setdefault("PROJECT_VERSION_PATCH", [parts[2]])
        # project(cpr VERSION x.y.z) stamps the project-NAMED family exactly
        # alongside the generic one — cpr_VERSION/cpr_VERSION_MAJOR are how
        # cprver.h.in spells every substitution, and without the seeding the
        # emission gate reads assigned-but-invisible and drops the pair.
        _vname = version_match.group(1)
        variables.setdefault(_vname + "_VERSION", [".".join(parts)])
        variables.setdefault(_vname + "_VERSION_MAJOR", [parts[0]])
        variables.setdefault(_vname + "_VERSION_MINOR", [parts[1]])
        variables.setdefault(_vname + "_VERSION_PATCH", [parts[2]])
        if base_dir is not None:
            variables.setdefault(_vname + "_BINARY_DIR", [str(base_dir)])
        # the CMAKE_PROJECT_* family mirrors the top-level project's values —
        # libzip's config.h.in spells its version substitution through them.
        # the capture is per-file and root scans dominate, so seeding the
        # same decomposition is the honest static approximation.
        variables.setdefault("CMAKE_PROJECT_VERSION", [".".join(parts)])
        variables.setdefault("CMAKE_PROJECT_VERSION_MAJOR", [parts[0]])
        variables.setdefault("CMAKE_PROJECT_VERSION_MINOR", [parts[1]])
        variables.setdefault("CMAKE_PROJECT_VERSION_PATCH", [parts[2]])


    def expand_embedded(token, depth=0):
        if depth > 5:
            return token
        match = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", token)
        if not match:
            return token
        values = variables.get(match.group(1))
        if values is None:
            # cmake truth: an undefined variable expands to the empty
            # string — MBEDTLS_TARGET_PREFIX is empty by default and the
            # target names derive through it.
            return expand_embedded(token[:match.start()] + token[match.end():], depth + 1)
        if len(values) == 0:
            # a variable defined as the empty string (set(X "") captures as
            # the empty list because cmake's empty string IS the empty list)
            # still expands to emptiness in scalar position — minizip-ng's
            # MZ_LIB_SUFFIX is exactly this shape, and minizip${MZ_LIB_SUFFIX}
            # must yield the literal pieces around it.
            return expand_embedded(token[:match.start()] + token[match.end():], depth + 1)
        if len(values) != 1:
            return token  # a list cannot embed into a scalar position
        return expand_embedded(token[:match.start()] + values[0] + token[match.end():], depth + 1)

    # variable names tolerate quotes — macro-inlined assignments arrive as
    # set("${var}" ...) substitution output, which is set("NAME" ...) once
    # the parameter expands.
    assignment_pattern = _re.compile(
        r"(?im)^\s*(?:set\s*\(\s*\"?([A-Za-z0-9_+${}-]+)\"?\s+((?s:(?:[^)\"\\]|\\.|\"(?:[^\"\\]|\\.)*\"))*?)\)"
        r"|list\s*\(\s*APPEND\s+\"?([A-Za-z0-9_+-]+)\"?\s+([^)]*?)\)"
        r"|file\s*\(\s*(GLOB(?:_RECURSE)?)\s+\"?([A-Za-z0-9_+-]+)\"?\s+([^)]*?)\)"
        r"|string\s*\(\s*APPEND\s+\"?([A-Za-z0-9_+-]+)\"?\s+([^)]*?)\)"
        r"|file\s*\(\s*READ\s+\"?([^\")\s]+)\"?\s+\"?([A-Za-z0-9_+-]+)\"?(?:\s+(?:NEWLINE_CONSUME|HEX|OFFSET\s+\d+|LIMIT\s+\d+))*\s*\)"
        r"|file\s*\(\s*STRINGS\s+\"?([^\)\s]+)\"?\s+\"?([A-Za-z0-9_+-]+)\"?(?:\s+REGEX\s+\"([^\"]+)\")?[^\)]*\)"
        r"|string\s*\(\s*STRIP\s+\S+\s+\"?([A-Za-z0-9_+-]+)\"?\s*\)"
        r"|string\s*\(\s*TOUPPER\s+\"?([^\")\s]+)\"?\s+\"?([A-Za-z0-9_+-]+)\"?\s*\)"
        r"|string\s*\(\s*REGEX\s+REPLACE\s+\"([^\"]+)\"\s+\"([^\"]*)\"\s+\"?([A-Za-z0-9_+-]+)\"?\s+(\"[^\"]*\"|\S+)\s*\)"
        r"|unset\s*\(\s*\"?([A-Za-z0-9_+-]+)\"?(?:\s+CACHE)?\s*\)|math\s*\(\s*EXPR\s+\"?([A-Za-z0-9_+-]+)\"?\s+\"([^\"]+)\"(?:\s+OUTPUT_FORMAT\s+(?:HEXADECIMAL|DECIMAL))?\s*\)"
        r"|execute_process\s*\(\s*COMMAND\s+getconf\s+([A-Za-z0-9_]+)[^)]*?OUTPUT_VARIABLE\s+\"?([A-Za-z0-9_+-]+)\"?[^)]*\))"
        r"|list\s*\(\s*REMOVE_ITEM\s+\"?([A-Za-z0-9_+-]+)\"?\s+([^)]*?)\)"
    )
    import glob as _glob
    import posixpath as _posix

    def glob_expand(pattern_text, recursive=False):
        hits = []
        tokens = _re.split(r"\s+", pattern_text.strip())
        skip_next = False
        for raw_token in tokens:
            token = expand_embedded(raw_token.strip().strip('"').strip("'"))
            if skip_next:
                # the argument of RELATIVE/FOLLOW_SYMLINKS-style keywords is
                # not a pattern — file(GLOB_RECURSE x RELATIVE base glob)
                skip_next = False
                continue
            if token in ("RELATIVE", "FOLLOW_SYMLINKS"):
                if token == "RELATIVE":
                    skip_next = True
                continue
            if token in ("LIST_DIRECTORIES", "true", "false"):
                continue
            if not token or token.startswith("$"):
                continue
            pattern = token
            if base_dir is not None and not _posix.isabs(pattern):
                pattern = str(base_dir) + "/" + pattern
            globbed = _glob.glob(pattern, recursive=recursive) if recursive else _glob.glob(pattern)
            for hit in sorted(globbed):
                if base_dir is not None:
                    try:
                        hits.append(_posix.relpath(_posix.normpath(hit), str(base_dir)))
                    except ValueError:
                        continue
                else:
                    hits.append(hit)
        return hits

    # get_filename_component(X path ABSOLUTE|REALPATH) is static path
    # normalization, not computation — zstd derives its whole source root
    # as ${CMAKE_CURRENT_SOURCE_DIR}/../.. this way, and the variable
    # chain (LIBRARY_DIR, the glob family) is invisible without it.
    for gfc in _re.finditer(
        r'(?im)^\s*get_filename_component\s*\(\s*"?([A-Za-z0-9_+-]+)"?\s+"?([^")\s]+)"?\s+(ABSOLUTE|REALPATH|PATH|DIRECTORY|NAME|NAME_WE|EXT)\s*\)',
        stripped,
    ):
        gfc_var, gfc_path, gfc_mode = gfc.group(1), gfc.group(2), gfc.group(3).upper()
        gfc_expanded = expand_embedded(gfc_path) if "$" in gfc_path else gfc_path
        if gfc_expanded.startswith("$"):
            continue
        try:
            import os as _gfc_os
            # PATH/NAME-family modes are pure string manipulation in cmake —
            # only ABSOLUTE/REALPATH resolve against the base directory.
            if gfc_mode in ("ABSOLUTE", "REALPATH") and not gfc_expanded.startswith("/"):
                gfc_expanded = _gfc_os.path.join(str(base_dir or "."), gfc_expanded)
            normalized = _gfc_os.path.normpath(gfc_expanded)
            if gfc_mode in ("PATH", "DIRECTORY"):
                variables[gfc_var] = [_gfc_os.path.dirname(normalized)]
            elif gfc_mode in ("NAME", "NAME_WE"):
                leaf = _gfc_os.path.basename(normalized)
                if gfc_mode == "NAME_WE":
                    leaf = leaf.rsplit(".", 1)[0] if "." in leaf else leaf
                variables[gfc_var] = [leaf]
            elif gfc_mode == "EXT":
                leaf = _gfc_os.path.basename(normalized)
                variables[gfc_var] = ["." + leaf.rsplit(".", 1)[1] if "." in leaf else ""]
            else:
                variables[gfc_var] = [normalized]
        except (OSError, ValueError):
            pass

    # region-discriminated scanning: a chain whose condition evaluated true
    # inlines markerless, so its assignments sit at top level here — but a
    # chain that survived UNKNOWN keeps its if/endif markers verbatim, and
    # the assignments inside it are not the default-build truth. expat's
    # if(NOT HAVE_OFF_T) set(off_t long) is the canonical shim: whether the
    # branch runs is the probe's build-time answer, and substituting the
    # shim value unconditionally corrupts exactly the hosts the probe would
    # have answered true for. inheritance of the same shape over-includes
    # safely by design — what is wrong for substitution is merely
    # conservative there — so the skip applies to the capture uniformly:
    # a value cmake itself cannot promise is no value at all.
    def _unknown_region_spans(text_scan):
        spans = []
        depth = 0
        region_start = None
        offset = 0
        for scan_line in text_scan.splitlines(True):
            stripped_scan = scan_line.strip()
            scan_head = stripped_scan.split("(", 1)[0].strip().lower() if "(" in stripped_scan else (stripped_scan.split()[0].lower() if stripped_scan.split() else "")
            if scan_head == "if":
                if depth == 0:
                    region_start = offset
                depth += 1
            elif scan_head == "endif" and depth:
                depth -= 1
                if depth == 0 and region_start is not None:
                    spans.append((region_start, offset + len(scan_line)))
                    region_start = None
            offset += len(scan_line)
        return spans

    region_spans = _unknown_region_spans(stripped)

    def _inside_unknown_region(position):
        return any(start <= position < end for start, end in region_spans)

    # mega-match rejection: a legitimate multiline command spans a handful of
    # lines (quoted scalars, cache declarations) — but corrupted fragments of
    # macro-inlined string-built cmake (c-ares's TRANSFORM_MAKEFILE_INC output)
    # never close locally, and the newline-spanning value matcher then swallows
    # the rest of the file into one "value" the moment later text offers any
    # closing paren. every assignment inside the span vanishes — including ones
    # textually BEFORE the corruption, which makes the loss look supernatural.
    # c-ares lost 83 variables (its entire type-chain surface) to one 11926-char
    # match. sixteen lines covers every legitimate multiline spelling in the
    # validated fleet with an order of magnitude to spare; anything wider is
    # corruption and the scan re-enters one character later so the genuine
    # assignments inside the fragment still capture individually.
    def _assignment_matches(scan_text):
        scan_pos = 0
        while scan_pos < len(scan_text):
            candidate = assignment_pattern.search(scan_text, scan_pos)
            if candidate is None:
                return
            if candidate.group(0).count("\n") > 16:
                # a wide match is corruption when an unbalanced quote swallowed
                # real commands — but a big literal source list is legitimate
                # cmake house style (libzip's ZIP_SOURCES spans 115 lines, one
                # token per line). the discriminator is the content shape: a
                # list body carries only bare tokens and whitespace, while
                # corruption carries command text, parens and prose.
                body = candidate.group(2) or ""
                list_shaped = body.strip() and all(
                    _re.match(r"^[A-Za-z0-9_./+${};:@=-]+$", token)
                    for token in body.split()
                )
                if not list_shaped:
                    scan_pos = candidate.start() + 1
                    continue
            yield candidate
            scan_pos = candidate.end()

    for match in _assignment_matches(stripped):
        if skip_unknown_regions and _inside_unknown_region(match.start()):
            continue
        if match.group(10) is not None:
            # file(READ path var) — the tree's own version file is static
            # truth at adoption time; libxml2's version chain starts here.
            read_path, read_var = match.group(10), match.group(11)
            read_path = expand_embedded(read_path.strip('"'))
            if not read_path.startswith("$"):
                candidate = read_path
                if base_dir is not None and not read_path.startswith("/"):
                    candidate = str(base_dir) + "/" + read_path
                try:
                    variables[read_var] = [open(candidate, encoding="utf-8", errors="ignore").read()]
                except OSError:
                    pass
            continue
        if match.group(12) is not None:
            # file(STRINGS path var REGEX pattern) — the version-extraction
            # idiom of xxhash/pcre2: lines matching the regex, exactly the
            # lines cmake would hand to the string(REGEX REPLACE) chain below.
            # the REGEX clause is optional in cmake truth — libarchive reads
            # its whole version file with plain file(STRINGS path var) — and
            # the path is a variable reference as often as a literal, exactly
            # like file(READ above.
            s_path, s_var, s_regex = match.group(12), match.group(13), match.group(14)
            s_path = expand_embedded(s_path.strip('"'))
            if not s_path.startswith("$"):
                candidate = s_path
                if base_dir is not None and not s_path.startswith("/"):
                    candidate = str(base_dir) + "/" + s_path
                try:
                    lines = open(candidate, encoding="utf-8", errors="ignore").read().splitlines()
                    if s_regex:
                        variables[s_var] = [line for line in lines if _re.search(s_regex, line)]
                    else:
                        variables[s_var] = lines
                except (OSError, _re.error):
                    pass
            continue
        if match.group(15) is not None:
            strip_var = match.group(15)
            if strip_var in variables:
                variables[strip_var] = [value.strip() for value in variables[strip_var]]
            continue
        if match.group(16) is not None:
            # string(TOUPPER x out) — fixed vocabulary of the derive-a-name
            # idiom (libevent's probe macros). a variable-referenced input
            # skips exactly like the sequential substitution: uppercasing the
            # reference spelling stores the reference itself, and the capture
            # feeds the unroll vocabulary where the corruption compounds.
            upper_src = expand_embedded(match.group(16).strip().strip('"'))
            if not upper_src.startswith("$"):
                variables[match.group(17)] = [upper_src.upper()]
            continue
        if match.group(18) is not None:
            # string(REGEX REPLACE pattern replacement out input...) — static
            # when the pattern and input are literals post-inlining, which is
            # exactly what macro-inlined probe derivations produce. cmake
            # replacement backreferences spell \1 where python wants \g<1>;
            # the version chains of xxhash/pcre2 extract exactly this way.
            pattern, replacement, out_var = match.group(18), match.group(19), match.group(20)
            input_text = expand_embedded(match.group(21).strip().strip('"'))
            if input_text.startswith("$"):
                ref = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", input_text)
                if ref and ref.group(1) in variables:
                    vals = variables[ref.group(1)]
                    input_text = vals[0] if vals else ""
            try:
                py_replacement = replacement.replace("\\\\", "\\")
                variables[out_var] = [_re.sub(pattern, py_replacement, input_text)]
            except _re.error:
                pass
            continue
        if match.group(22) is not None:
            # unset(X [CACHE]) — the anti-assignment is sequential truth
            # exactly like set: curl's CA chain unsets the "auto" sentinel
            # before the procedural autodetect, and whatever the chain never
            # re-assigns must stay absent rather than substitute garbage.
            variables.pop(match.group(22), None)
            continue
        if match.group(23) is not None:
            # math(EXPR out "expr") — integer arithmetic over the capture's
            # own literals. libxml2 derives its version number and soname
            # chain exactly this way, and every operand is static truth once
            # the version extraction above has run. anything non-arithmetic
            # stays invisible rather than guessing.
            import ast as _ast
            expr_text = match.group(24)
            def _math_repl(m):
                vals = variables.get(m.group(1))
                return vals[0] if vals and len(vals) == 1 and _re.match(r"^-?[0-9]+$", str(vals[0])) else "NANX"
            expr_resolved = _re.sub(r"\$\{([A-Za-z0-9_+-]+)\}", _math_repl, expr_text)
            if "NANX" not in expr_resolved and _re.match(r"^[0-9+\-*/%()\s]+$", expr_resolved):
                try:
                    # cmake tokenizes the expression on whitespace — a newline
                    # inside the quoted form is a separator exactly like a space
                    # (libxml2 spells its version-number arithmetic across four
                    # lines), while python's parser reads it as a hard stop.
                    tree = _cmake_intmath_tree(expr_resolved)
                    if all(isinstance(node, (_ast.Expression, _ast.BinOp, _ast.UnaryOp, _ast.Constant, _ast.Add, _ast.Sub, _ast.Mult, _ast.Div, _ast.Mod, _ast.USub, _ast.UAdd, _ast.FloorDiv)) for node in _ast.walk(tree)):
                        _mv = int(eval(compile(tree, "<math>", "eval"), {"__builtins__": {}}, {}))
                        variables[match.group(23)] = [hex(_mv) if "OUTPUT_FORMAT" in match.group(0) and "HEXADECIMAL" in match.group(0).upper() else str(_mv)]
                except (SyntaxError, ZeroDivisionError, ValueError, TypeError):
                    pass
            continue
        if match.group(25) is not None:
            # execute_process(COMMAND getconf X ... OUTPUT_VARIABLE var) —
            # getconf is fixed POSIX vocabulary, a read-only query of the
            # host system's configuration constants, and adoption IS the
            # configure step: the answer is host truth exactly like the
            # if(EXISTS) evaluation. libzmq's cacheline autodetect
            # (LEVEL1_DCACHE_LINESIZE) is the canonical consumer — without
            # it CACHELINE_SIZE stays undefined, the STREQUAL-empty fallback
            # chain convicts backwards (cmake's unquoted-operand rule reads
            # the literal NAME, not emptiness), and platform.hpp emits
            # without ZMQ_CACHELINE_SIZE. failure or empty output yields
            # the empty string, exactly what cmake assigns.
            import subprocess as _sp
            try:
                got = _sp.run(["getconf", match.group(25)], capture_output=True, timeout=10)
                gval = got.stdout.decode(errors="ignore").strip() if got.returncode == 0 else ""
            except (OSError, _sp.TimeoutExpired):
                gval = ""
            variables[match.group(26)] = [gval]
            continue
        if match.group(1) is not None:
            var_name = match.group(1)
            if "${" in var_name:
                # interpolated assignment name — cmake computes the variable
                # being assigned: libzmq's poller selection
                # set(ZMQ_IOTHREAD_POLLER_USE_${UPPER_POLLER} 1) is the
                # canonical shape. the scan is ordered, so expand_embedded
                # reads the derivation chain (TOUPPER) at exactly the
                # position cmake would. an unresolvable reference leaves
                # the name unexpanded, and the dollar-guard below keeps it
                # out of the capture rather than keying garbage.
                var_name = expand_embedded(var_name)
                if "${" in var_name or not var_name:
                    continue
            is_parent_export = bool(_re.search(r"(?:^|\s)PARENT_SCOPE(?:\s|\)|$)", match.group(2)))
            if export_names is not None and is_parent_export:
                # scope metadata is cmake's own export marker: the variable
                # the child set with PARENT_SCOPE is exactly the vocabulary
                # that may escape upward — nothing else in the child scope
                # is visible to the parent after the add_subdirectory
                # returns. recording it here lets the inheritance overlay
                # discriminate exports from child-local noise instead of
                # flooding the parent preset with every helper variable.
                # the check must precede every skip path below: the preset
                # guard correctly refuses the overwrite, but the export
                # fact is true regardless of who wins the value.
                export_names.add(var_name)
            preset_protected = preset_vars is not None and var_name in preset_vars
            if preset_protected and not is_parent_export:
                # an EMPTY preset is capture blindness, never truth: cmake's
                # execution is that the file's own set() always runs and
                # overrides whatever the scope inherited — protecting an
                # empty inherited value inverts that exactly backwards.
                # libwebsockets' plat/unix capture died on precisely this:
                # the overlay carried LWS_PLAT_UNIX as an empty list (itself
                # an artifact of the self-referential re-export expanding
                # against nothing), the protection skipped the file's real
                # unconditional set(LWS_PLAT_UNIX 1), and the re-export then
                # expanded against the missing capture into a confirmed
                # empty — poisoning configure substitution on every unix
                # build. only a non-empty preset earns the protection below.
                _preset_value = preset_vars.get(var_name)
                if isinstance(_preset_value, (list, tuple)):
                    _preset_empty = not any(str(v).strip() for v in _preset_value)
                else:
                    _preset_empty = not str(_preset_value or "").strip()
                if _preset_empty:
                    preset_protected = False
            if preset_protected and not is_parent_export:
                # emulation presets are the resolved truth of executing the
                # very computation this assignment belongs to — the emulated
                # contract (parse_makefile_am reads the real Makefile.am
                # through the probe-side emulation) already IS the final
                # value. the inlined body's re-derivation is strictly weaker
                # (foreach-loop appends over file(READ) data are opaque to
                # capture) and must not overwrite it. a PARENT_SCOPE export
                # is exempt exactly inverts the relationship: it is the
                # execution's own output write, the one assignment whose
                # whole purpose is replacing the inherited value —
                # jpeg-turbo's simd_fail writes set(WITH_SIMD 0 PARENT_SCOPE)
                # over the option default, and skipping it freezes the
                # pre-execution seed as the answer. the exemption is
                # value-conditional though: an export spelling an
                # emulation-internal reference (libwebp's
                # set(WEBP_DEC_SRCS ${SRCS__clap1} PARENT_SCOPE)) expands to
                # nothing the capture can see, and overwriting the preset
                # with emptiness destroys the truth instead of sequencing
                # it — so the overwrite below only lands when the expanded
                # items are non-empty.
                continue
            items = []
            # cmake quoting is element semantics: "a b" is ONE element even
            # though it contains a space — PACKAGE_STRING expands through
            # exactly this shape. tokenize quoted spans first.
            raw_tokens = []
            for piece in _re.finditer(r'"((?:[^"\\]|\\.)*)"|(\S+)', match.group(2).strip()):
                raw_tokens.append(_cmake_unescape(piece.group(1)) if piece.group(1) is not None else piece.group(2))
            # a body that is exactly one quoted string is one cmake element
            # verbatim — preprocessor fragments like libzip's
            # "#if !defined(X)\n#include <inttypes.h>" carry characters the
            # scalar filter below rejects, and dropping them retypes the
            # variable as empty, poisoning downstream substitution. the test
            # must run BEFORE the cache cut: a cache declaration's truncated
            # remnant is one token by construction, never evidence the body
            # was a single quoted string.
            whole = match.group(2).strip()
            verbatim_scalar = None
            # the cache form — set(VAR value CACHE TYPE "docstring") — puts
            # the type and documentation after the keyword; neither is the
            # value. pugixml's PUGIXML_BUILD_DEFINES is the canonical shape:
            # the docstring words were expanding into compile definitions.
            pre_cache_len = len(raw_tokens)
            cache_form = "CACHE" in raw_tokens
            force_form = cache_form and "FORCE" in raw_tokens
            if cache_form:
                raw_tokens = raw_tokens[:raw_tokens.index("CACHE")]
            if len(whole) >= 2 and whole.startswith('"') and whole.endswith('"'):
                inner = _cmake_unescape(whole[1:-1])
                if pre_cache_len == 1 and "$" not in inner and not _re.match(r"^[A-Za-z0-9_./+=*?: -]+$", inner):
                    # only a substitution-free literal earns verbatim capture —
                    # a quoted ${VAR} token is indirection that must expand.
                    verbatim_scalar = inner
            if verbatim_scalar is not None:
                variables[var_name] = [verbatim_scalar]
                continue
            for token in raw_tokens:
                token = token.strip()
                # escaped literal quotes are value content, never grouping —
                # set(OS "\"${SYS}\"") assigns the five characters "Linux"
                # quotes included, because curl's #cmakedefine OS ${OS}
                # template expects the C string quotes to arrive with the
                # value. the unescape above already consumed cmake's grouping
                # quotes, so a quote surviving at either end is literal.
                literal_quoted = len(token) >= 2 and token.startswith('"') and token.endswith('"')
                if not literal_quoted:
                    token = token.strip('"').strip("'")
                if token == "${" + var_name + "}":
                    items.extend(variables.get(var_name, []))
                    continue
                if _re.match(r"^\$\{[A-Za-z0-9_]+\}$", token):
                    # whole-token references are indirection, but cmake's
                    # execution copies the value AT THE POSITION of the
                    # assignment — set(A ${B}) reads the B of that moment,
                    # never a later re-assignment. the scan is ordered, so
                    # a target already defined freezes positionally here,
                    # exactly like the self-reference case above. the
                    # flattened-inline world depends on it: helper-function
                    # inlining reuses local temporaries across invocations
                    # (wiredtiger's config_string assigns default_value once
                    # per call), and late resolution would bind every
                    # consumer to the LAST invocation's value — positional
                    # contamination the function scope prevents in cmake.
                    # only a target the scan has not reached yet keeps the
                    # indirection for the late pass — CMAKE_MATCH_1 feeding
                    # libxml2's version chain is set by a regex side effect
                    # the ordered scan cannot see at the use position.
                    ref_name = token[2:-1]
                    ref_items = variables.get(ref_name)
                    # the freeze is for scalar indirection — the function-local
                    # temporaries helper inlining reuses are single values.
                    # copying a large accumulation list per reference is both
                    # wasteful and explosive downstream: chains of copies
                    # inflate the evaluated text the regex scan walks, and
                    # c-ares' adopt quadrupled in time exactly that way. a
                    # list-valued target keeps the lazy indirection — source
                    # accumulations are append-only in practice, so late
                    # resolution is already their positional truth.
                    if (
                        ref_items is not None
                        and len(ref_items) <= 8
                        and sum(len(str(x)) for x in ref_items) <= 512
                        # characters hostile to the downstream scanner stay
                        # lazy: a frozen value carrying quotes or parens
                        # re-enters the text the assignment regex walks, and
                        # the contamination this freeze exists for is scalar
                        # vocabulary — versions, paths, names — which never
                        # carries them.
                        and all(_re.match(r"^[A-Za-z0-9_./+=*?: -]+$", str(x)) for x in ref_items)
                    ):
                        items.extend(ref_items)
                    else:
                        items.append(token)
                    continue
                token = expand_embedded(token)
                if not token:
                    continue
                if token.startswith("$") and not token.startswith("$<"):
                    continue
                if token in ("PARENT_SCOPE", "CACHE", "STRING", "BOOL", "PATH", "FILEPATH", "FORCE", "INTERNAL"):
                    continue  # set() keywords, never values
                if token.startswith("$<") and token.endswith(">"):
                    genex_evaluated = _eval_genex(token, lambda piece: expand_embedded(piece) if "$" in piece else piece)
                    if genex_evaluated is not None and not str(genex_evaluated).startswith("$<"):
                        # statically evaluable genex resolves against host
                        # truth at capture time exactly like cmake at generate
                        # time — mimalloc's config-conditional unity-or-full
                        # sources choice: no build type means the else branch,
                        # and quoting the whole token changes nothing about it.
                        for piece in str(genex_evaluated).replace(";", " ").split():
                            if piece.strip():
                                items.append(piece.strip())
                        continue
                if literal_quoted:
                    items.append(token)
                elif token.startswith("$<") and token.endswith(">"):
                    # generator-expression wrappers are literal cmake text,
                    # not indirection junk: $<BUILD_INTERFACE:path> carries
                    # the in-tree include surface of every modern
                    # target_include_directories spelling (rabbitmq-c's
                    # PUBLIC_INCLUDE_DIRS captures empty without them), and
                    # the downstream normalization unwraps the build side
                    # exactly. variables embedded inside the wrapper
                    # already expanded through expand_embedded above.
                    # conditional-content genex evaluates against host
                    # truth exactly like cmake at generate time: flac's
                    # $<$<BOOL:${WIN32}>:win_utf8_io.c> is empty on this
                    # host, never a literal source, and the un-rewritten
                    # wrapper otherwise leaks its inner path as a phantom
                    # unit or library name.
                    cond_genex = _re.match(r"^\$<\$<BOOL:([^>]*)>:(.*)>$", token, _re.S)
                    if cond_genex:
                        operand = cond_genex.group(1).strip()
                        inner_ref = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", operand)
                        resolved_operand = None
                        if inner_ref:
                            ref_values = variables.get(inner_ref.group(1))
                            if ref_values and len(ref_values) == 1:
                                resolved_operand = ref_values[0]
                            elif inner_ref.group(1) in _HOST_FALSE_BUILTINS:
                                resolved_operand = ""
                            elif inner_ref.group(1) in _HOST_TRUE_BUILTINS:
                                resolved_operand = "1"
                        elif operand:
                            resolved_operand = operand
                        if resolved_operand is not None:
                            falsey = ("", "0", "OFF", "NO", "FALSE", "N", "IGNORE", "NOTFOUND")
                            if str(resolved_operand).upper() in falsey or str(resolved_operand).endswith("-NOTFOUND"):
                                continue
                            items.append(cond_genex.group(2))
                            continue
                    items.append(token)
                elif _re.match(r"^[A-Za-z0-9_./+=*?: -]+$", token) and token.strip():
                    items.append(token)
            if preset_protected:
                # the export referenced computation the capture cannot see —
                # the preset IS that computation's truth; emptiness is
                # capture blindness, never the execution's answer. the test
                # looks through indirection: a bare ${X} token is only
                # evidence when X itself captured something concrete.
                concrete = False
                for item in items:
                    ref = _re.match(r"^\$\{([A-Za-z0-9_]+)\}$", item) if isinstance(item, str) else None
                    if ref:
                        target = variables.get(ref.group(1))
                        if target and any(not str(x).startswith("$") for x in target):
                            concrete = True
                            break
                    elif isinstance(item, str) and item:
                        concrete = True
                        break
                if not concrete:
                    continue
            if cache_form and not force_form and var_name in variables:
                # cache semantics: the first write persists, later non-FORCE
                # writes are no-ops — cmake initializes the cache entry once.
                # capture's positional union otherwise inverts exactly the
                # idiom config-style helpers depend on.
                continue
            variables[var_name] = items
        elif match.group(3) is not None:
            lname = match.group(3)
            # list(APPEND) is a mutation, never a re-derivation: the preset
            # seeds the inherited starting value and the file's appends land
            # on top exactly as cmake's own scoping performs them — the
            # emulation-preset protection that correctly guards set() would
            # amputate accumulation here, because add_subdirectory children
            # receive the parent's list through precisely this preset and
            # their appends are the build's source truth (libwebsockets'
            # entire SOURCES list accumulates this way).
            for token in _re.split(r"\s+", match.group(4).strip()):
                token = token.strip().strip('"').strip("'")
                if token == "${" + lname + "}":
                    continue
                token = expand_embedded(token)
                if not token:
                    continue
                if token.startswith("$"):
                    if _re.match(r"^\$\{[A-Za-z0-9_]+\}$", token) or _re.match(r"^\$<TARGET_OBJECTS:[^>]+>$", token):
                        # object-library references are composition data, not
                        # noise — curl and libgit2 build their final libraries
                        # out of exactly these lists.
                        variables.setdefault(lname, [])
                        if token not in variables[lname]:
                            variables[lname].append(token)
                    continue
                if _re.match(r"^[A-Za-z0-9_./+=*?:-]+$", token):
                    variables.setdefault(lname, [])
                    if token not in variables[lname]:
                        variables[lname].append(token)
        elif match.group(27) is not None:
            # list(REMOVE_ITEM var item...) deletes by exact string in cmake
            # — zlog drops its windows-only unit inside if(NOT WIN32), and a
            # capture that never performs the removal compiles windows.h on
            # linux. the ./ spelling nuisance is not a string difference
            # anyone means: glob captures normalize it away while upstream
            # keeps the literal spelling, so compare both forms exactly the
            # way the filesystem reads them.
            rname = match.group(27)
            if rname in variables:
                drop = set()
                for token in _re.split(r"\s+", match.group(28).strip()):
                    token = token.strip().strip('"').strip("'")
                    token = expand_embedded(token)
                    if not token or token.startswith("$"):
                        continue
                    drop.add(token)
                    if token.startswith("./"):
                        drop.add(token[2:])
                    else:
                        drop.add("./" + token)
                if drop:
                    import posixpath as _pp
                    def _cap_drop(item):
                        for piece in drop:
                            bare = piece[2:] if piece.startswith("./") else piece
                            if item in (piece, bare, "./" + bare) or item.endswith("/" + bare) or _pp.normpath(item) == _pp.normpath(piece):
                                return True
                        return False
                    variables[rname] = [item for item in variables[rname] if not _cap_drop(item)]
        elif match.group(5) is not None:
            hits = glob_expand(match.group(7), recursive="RECURSE" in match.group(5))
            if hits:
                variables[match.group(6)] = hits
        elif match.group(8) is not None:
            # string(APPEND VAR suffix) — concatenation onto the single
            # string value; mbedtls builds target names through it.
            sname = match.group(8)
            suffix = "".join(
                expand_embedded(tok.strip().strip('"').strip("'"))
                for tok in _re.split(r"\s+", match.group(9).strip())
            )
            current = variables.get(sname, [""])
            base = current[0] if current else ""
            variables[sname] = [base + suffix]
    # post-pass: whole-token variable references resolve lazily —
    # chains like PACKAGE_VERSION = ${PROJECT_VERSION} only resolve once
    # every assignment in the file has been captured.
    whole_token = _re.compile(r"^\$\{([A-Za-z0-9_+-]+)\}$")
    for match in _re.finditer(r'(?ims)^\s*if\s*\(\s*(?:\$\{([A-Za-z0-9_+-]+)\}|([A-Za-z0-9_+-]+))\s+MATCHES\s+(?:\[\[(.*?)\]\]|"([^"]+)")', text):
        input_var = match.group(1) or match.group(2)
        pattern = match.group(3) if match.group(3) is not None else match.group(4)
        vals = variables.get(input_var)
        if not vals or len(vals) != 1:
            continue
        try:
            m = _re.search(pattern, str(vals[0]))
        except _re.error:
            continue
        if m:
            variables.setdefault("CMAKE_MATCH_0", [m.group(0)])
            for idx, group in enumerate(m.groups(), start=1):
                if group is not None:
                    variables.setdefault("CMAKE_MATCH_" + str(idx), [group])
    for _round in range(4):
        changed = False
        for var_name, items in list(variables.items()):
            resolved = []
            dirty = False
            for item in items:
                ref = whole_token.match(item) if isinstance(item, str) else None
                if ref and ref.group(1) in variables:
                    target_items = variables[ref.group(1)]
                    if not any(whole_token.match(str(x)) for x in target_items):
                        resolved.extend(target_items)
                        dirty = True
                        continue
                elif ref:
                    # cmake reads a reference to a name that was never set as
                    # the empty string — keeping the literal "${X}" spelling
                    # would feed fossil noise into substitutions.
                    dirty = True
                    continue
                resolved.append(item)
            if dirty:
                variables[var_name] = resolved
                changed = True
        if not changed:
            break
    # second math pass: expressions feeding on indirections (libxml2 derives
    # LIBXML_VERSION_NUMBER from the MATCHES-chain variables) are invisible
    # at scan time because the reference has not resolved yet — after the
    # fixpoint above every operand is a literal, which is exactly when cmake
    # would evaluate the expression.
    import ast as _ast2
    for math_match in _re.finditer(r'(?im)^\s*math\s*\(\s*EXPR\s+"?([A-Za-z0-9_+-]+)"?\s+"([^"]+)"(?:\s+OUTPUT_FORMAT\s+(?:HEXADECIMAL|DECIMAL))?\s*\)', stripped):
        out_var, expr2 = math_match.group(1), math_match.group(2)
        if variables.get(out_var):
            continue
        def _repl2(m, _vars=variables):
            vals = _vars.get(m.group(1))
            return vals[0] if vals and len(vals) == 1 and _re.match(r"^-?[0-9]+$", str(vals[0])) else "NANX"
        resolved2 = _re.sub(r"\$\{([A-Za-z0-9_+-]+)\}", _repl2, expr2)
        # hex literals are cmake math vocabulary exactly like decimal —
        # cpr's version chain multiplies by 0x10000/0x100, and the python
        # evaluator reads the same literals natively. letters outside a
        # valid hex literal fail the parse or the arithmetic-only AST
        # check, so the wider charset admits no new shape of garbage.
        if "NANX" in resolved2 or not _re.match(r"^[0-9a-fA-FxX+\-*/%()\s]+$", resolved2):
            continue
        try:
            tree2 = _cmake_intmath_tree(resolved2)
            if all(isinstance(node, (_ast2.Expression, _ast2.BinOp, _ast2.UnaryOp, _ast2.Constant, _ast2.Add, _ast2.Sub, _ast2.Mult, _ast2.Div, _ast2.Mod, _ast2.USub, _ast2.UAdd, _ast2.FloorDiv)) for node in _ast2.walk(tree2)):
                _mv2 = int(eval(compile(tree2, "<math>", "eval"), {"__builtins__": {}}, {}))
                variables[out_var] = [hex(_mv2) if "HEXADECIMAL" in math_match.group(0).upper() else str(_mv2)]
        except (SyntaxError, ZeroDivisionError, ValueError, TypeError):
            pass
    # string(REGEX MATCH pattern out input) — the match-or-empty derivation.
    # libevent derives its whole platform link vocabulary this way
    # (string(REGEX MATCH "SunOS" SOLARIS "${CMAKE_SYSTEM_NAME}")): a no-match
    # reads empty, and empty is cmake-false — the conviction that keeps
    # solaris socket/nsl link libraries out of linux builds. scanned in a
    # post-pass: nothing in real trees re-assigns these derivations.
    for rm in _re.finditer(r'(?im)^\s*string\s*\(\s*REGEX\s+MATCH\s+"?([^"\s)]+)"?\s+([A-Za-z0-9_+-]+)\s+"?([^")]*?)"?\s*\)', text):
        pattern, out_var, input_text = rm.group(1), rm.group(2), rm.group(3)
        if input_text.startswith("$"):
            ref = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", input_text.strip())
            if ref and ref.group(1) in variables:
                vals = variables[ref.group(1)]
                input_text = vals[0] if vals else ""
            else:
                continue
        try:
            m = _re.search(pattern, input_text)
            variables[out_var] = [m.group(0) if m else ""]
        except _re.error:
            continue

    # the filelist-manifest idiom is evaluation-independent static truth —
    # the manifest file and the host tags fixed — so the recognition runs
    # on whatever text the capture receives, and the inheritance path
    # supplements it separately from the pre-evaluation stream.
    for _fl_key, _fl_entries in capture_cmake_filelist_manifests(text, base_dir, variables).items():
        existing = variables.get(_fl_key)
        if not existing or not any(str(v).strip() for v in existing):
            variables[_fl_key] = _fl_entries

    # string(TIMESTAMP var fmt) is configure-time truth exactly: cmake stamps
    # the date the configure runs, and adoption IS the configure step —
    # hyperscan's BUILD_DATE wants exactly today. the format specifiers are
    # strftime's own vocabulary, which is what cmake documents. the idiom
    # lives inside if/else fallbacks whose region truth is irrelevant —
    # whichever branch executes, the variable ends up a date stamp, and the
    # execute_process alternative is configure-runtime knowledge regardless.
    for ts_match in _re.finditer(r'(?im)^\s*string\s*\(\s*TIMESTAMP\s+([A-Za-z0-9_+-]+)\s+"?([^")\s]+)"?', text):
        if ts_match.group(1) not in variables:
            try:
                import datetime as _dt
                variables[ts_match.group(1)] = [_dt.datetime.now().strftime(ts_match.group(2))]
            except (ValueError, TypeError):
                continue

    return variables


def unroll_cmake_foreach(text: str, variables=None, depth: int = 0, target_relevant_only: bool = False) -> str:
    """literal-list foreach loops unroll statically: nghttp2 configures a
    dozen outputs through one `foreach(name a b c) configure_file(${name}...)`
    and the loop is control flow, not data — each iteration's body is plain
    cmake with the loop variable substituted. cmake semantics copy the list
    at loop start, so a static unroll is the exact execution. variable-held
    lists resolve through the capture vocabulary when they are scalar-
    joinable; anything else (ranges, IN LISTS indirection beyond one hop)
    stays rolled honestly. bounded recursion because loops nest."""
    import re as _re
    if depth > 4:
        return text
    # loops inside macro/function DEFINITIONS are templates, not live control
    # flow — cmake executes them at call time with call-time bindings, so a
    # definition-time unroll with the wrong (or empty) list mangles the body
    # before inlining ever sees it (c-ares's CARES_TYPE_EXISTS accumulating
    # CMAKE_EXTRA_INCLUDE_FILES). mask the definition regions, unroll the
    # live text, restore afterwards.
    def_regions = []
    def _mask(match):
        def_regions.append(match.group(0))
        return "\x00CLAPDEF" + str(len(def_regions) - 1) + "\x00"
    text = _re.sub(r"(?ims)^\s*(?:macro|function)\s*\(.*?^\s*end(?:macro|function)\s*\([^)]*\)[ \t]*$", _mask, text)
    _re.compile(
        r"(?ims)^\s*foreach\s*\(\s*([A-Za-z0-9_]+)\s+([^)]+?)\s*\)\s*\n(.*?)^\s*endforeach\s*\([^)]*\)\s*$",
        _re.M,
    )

    def _depth_aware_matches(text):
        # nested loops pair wrong under a flat regex: the outer foreach's
        # non-greedy body match stops at the INNER endforeach, slicing the
        # loop mid-body (qlibc's cartesian source-glob construction). scan
        # line-wise counting foreach depth so each opening pairs with its
        # own closing — exactly the nesting cmake parses.
        lines = text.splitlines(True)
        found = []
        i = 0
        open_re = _re.compile(r"^\s*foreach\s*\(", _re.I)
        head_re = _re.compile(r"^\s*foreach\s*\(\s*([A-Za-z0-9_]+)\s+(.+?)\s*\)\s*$", _re.I | _re.S)
        while i < len(lines):
            if not open_re.match(lines[i].rstrip("\n")):
                i += 1
                continue
            # the command itself may span lines — item lists inside the
            # parens break over lines in real trees (the multiline spelling
            # is exactly how cmake authors write long literal lists). join
            # to paren balance before reading variable and items.
            cmd_text = lines[i].rstrip("\n")
            cmd_end = i
            while cmd_text.count("(") > cmd_text.count(")") and cmd_end + 1 < len(lines):
                cmd_end += 1
                cmd_text += "\n" + lines[cmd_end].rstrip("\n")
            m = head_re.match(cmd_text)
            if not m:
                i += 1
                continue
            start = i
            depth = 1
            j = cmd_end + 1
            while j < len(lines) and depth:
                stripped = lines[j].strip().lower()
                head_word = stripped.split("(", 1)[0].strip() if "(" in stripped else (stripped.split()[0] if stripped.split() else "")
                if head_word == "foreach":
                    depth += 1
                elif head_word == "endforeach":
                    depth -= 1
                j += 1
            if depth == 0:
                body = "".join(lines[cmd_end + 1:j - 1])
                end_line = lines[j - 1].rstrip("\n")
                end_stripped = end_line.strip().lower()
                if end_stripped.startswith("endforeach"):
                    start_pos = sum(len(line) for line in lines[:start])
                    end_pos = sum(len(line) for line in lines[:j])
                    found.append((start_pos, end_pos, m.group(1), m.group(2), body))
                i = j
            else:
                i += 1
        return found

    def _subst_depth_aware(text, expander):
        matches = _depth_aware_matches(text)
        if not matches:
            return text, False
        out = []
        cursor = 0
        any_change = False
        for start_pos, end_pos, var, items_text, body in matches:
            out.append(text[cursor:start_pos])
            class _M:
                def __init__(self):
                    self.start_pos = start_pos
                def group(self, n):
                    return {0: text[start_pos:end_pos], 1: var, 2: items_text, 3: body}[n]
                def start(self):
                    return start_pos
            replacement = expander(_M())
            out.append(replacement)
            if replacement != text[start_pos:end_pos]:
                any_change = True
            cursor = end_pos
        out.append(text[cursor:])
        return "".join(out), any_change

    var_events_cache = [None]

    def _expand(match):
        var, items_text, body = match.group(1), match.group(2), match.group(3)
        tokens = [piece for piece in _re.split(r"\s+", items_text.strip().replace("\n", " ")) if piece]
        # the IN LISTS / IN ITEMS spellings: foreach(exe IN LISTS fuzzers)
        # iterates the variable's value, foreach(x IN ITEMS a b) the
        # literals — mbedtls's fuzz targets loop the first form, and
        # treating the keywords as iterable items forges targets named
        # "IN" and "LISTS" out of the substituted body.
        if tokens and tokens[0] == "IN":
            if len(tokens) >= 2 and tokens[1] == "LISTS":
                tokens = ["${" + piece + "}" for piece in tokens[2:]]
            elif len(tokens) >= 2 and tokens[1] == "ITEMS":
                tokens = tokens[2:]
            else:
                return match.group(0)
        # numeric ranges unroll exactly when the bounds are literals —
        # cmake's semantics: one argument means 0..n, two mean start..stop,
        # three add the step, all inclusive. nghttp2's HexVersion walks
        # foreach(i RANGE 5 0 -1) in exactly this shape.
        range_items = None
        if tokens and tokens[0] == "RANGE":
            range_tokens = tokens[1:]
            if range_tokens and all(t.lstrip("-").isdigit() for t in range_tokens):
                bounds = [int(t) for t in range_tokens]
                if len(bounds) == 1:
                    range_items = [str(v) for v in range(0, bounds[0] + 1)]
                elif len(bounds) == 2:
                    step = 1 if bounds[1] >= bounds[0] else -1
                    range_items = [str(v) for v in range(bounds[0], bounds[1] + step, step)]
                elif len(bounds) == 3 and bounds[2] != 0:
                    end = bounds[1] + (1 if bounds[2] > 0 else -1)
                    range_items = [str(v) for v in range(bounds[0], end, bounds[2])]
            if range_items is None:
                return match.group(0)  # non-literal bounds stay rolled honestly
        items = []
        if range_items is not None:
            items = list(range_items)
            tokens = []
        for token in tokens:
            token = token.strip().strip('"')
            whole = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", token)
            if whole:
                values = variables.get(whole.group(1), []) if variables else []
                if not values:
                    # point-in-time fallback: cmake is imperative and the
                    # value at the loop's position is what the mutations
                    # ABOVE produced — libevent builds FILES_TO_CHECK through
                    # list(APPEND) and unsets it AFTER the foreach, so any
                    # flat capture reads the post-unset emptiness while the
                    # loop itself iterates the full list. the positional
                    # replay reconstructs exactly the loop-time truth.
                    if var_events_cache[0] is None:
                        var_events_cache[0] = _positional_assignment_events(text)
                    events = var_events_cache[0]
                    if whole.group(1) in events:
                        replayed = _replay_items_at(events, whole.group(1), match.start(), None)
                        if replayed:
                            values = replayed
                if not values and not variables:
                    return match.group(0)  # unresolvable indirection stays rolled
                # a cmake variable IS a semicolon-joined list — the join is
                # representation, not content: wiredtiger's filelist chain
                # reads 260 sources into one string and string(REPLACE)s the
                # newlines into semicolons, so iterating it must yield every
                # element, not the whole blob once.
                if isinstance(values, str):
                    # a scalar string is ONE value, never an iterable of
                    # characters — the len-1 capture flattening hands the
                    # semicolon-joined spelling exactly this shape.
                    values = [values]
                items.extend(piece for v in values if v for piece in str(v).split(";") if piece)
            elif "$" in token:
                return match.group(0)
            else:
                items.append(token)
        if not items:
            return ""
        if target_relevant_only and not _re.search(
            r"(?im)^\s*(?:add_library|add_executable|target_link_libraries|target_sources|target_compile_definitions|target_compile_options|target_include_directories|add_compile_definitions|add_definitions)\s*\(",
            body,
        ):
            # test-generation noise: pngsuite's 104-instance custom-test
            # multiplication carries zero target vocabulary but explodes
            # the text combinatorially under the nested rescans. the capture
            # already read the rolled form for variable truth — target
            # extraction gains nothing from the expansion.
            return ""
        out = []
        for item in items:
            instance = body.replace("${" + var + "}", item)
            # the bare-token form inside if/elseif conditions: cmake
            # dereferences a bare loop-variable token in a condition exactly
            # like the ${} spelling — xz tests if(ENCODER IN_LIST
            # SUPPORTED_FILTERS) per iteration, and after unrolling each
            # iteration's condition must read the iteration's value. the
            # substitution quotes the item, which is cmake-faithful: the
            # dereferenced string is exactly what the condition compares.
            # conditions are the only lines where a bare word is a variable
            # reference — everywhere else it is a literal.
            def _subst_condition(match):
                line_text = match.group(0)
                # the replacement goes through a lambda, never a template
                # string: pcre2 loops carry regex fragments as item values,
                # and a template replacement would read \R \d and friends
                # as python regex escapes — crashing outright or mangling
                # the literal cmake meant.
                return _re.sub(
                    r"(?<![A-Za-z0-9_])" + _re.escape(var) + r"(?![A-Za-z0-9_])",
                    lambda _m: '"' + item + '"',
                    line_text,
                )
            instance = _re.sub(r"(?im)^\s*(?:if|elseif)\s*\([^\n]*", _subst_condition, instance)
            out.append(instance)
        return "\n".join(out)

    unrolled, _any = _subst_depth_aware(text, _expand)
    # nested loops multiply: libjpeg-turbo's benchmark generation nests
    # subsamp/tile/sample_bits three deep with bodies in the tens of
    # kilobytes — a faithful unroll is combinatorially correct but the
    # text explodes past anything extraction can use. cmake itself would
    # generate those instances iteratively; a static expansion cannot.
    # past the growth budget the loops stay rolled honestly.
    if len(unrolled) > max(len(text) * 6, 2_000_000):
        unrolled = text
    elif unrolled != text and _depth_aware_matches(unrolled):
        unrolled = unroll_cmake_foreach(unrolled, variables, depth + 1, target_relevant_only)
    for idx, region in enumerate(def_regions):
        unrolled = unrolled.replace(f"\x00CLAPDEF{idx}\x00", region)
    return unrolled


def _positional_assignment_events(text: str) -> dict:
    """ordered set/list(APPEND)/unset mutations with their positions in the
    text — cmake is imperative and the value of a variable at the place a
    target consumes it is whatever the assignments ABOVE produced. libuv
    spells the contract in a comment of its own: 'use ${uv_test_sources}
    now to get the runner skeleton, before the actual tests are added' —
    the benchmark target composes the pre-append value exactly. returns
    {var: [(pos, op, raw_body)]} with op in set/append/unset."""
    import re as _re
    events = {}
    head = _re.compile(r"(?im)^\s*(set|list|unset)\s*\(")
    for match in head.finditer(text):
        open_paren = text.index("(", match.start())
        scanned = _scan_paren_body(text, open_paren, content_start=open_paren + 1)
        if scanned is None:
            continue
        body = scanned[0].strip()
        pos = match.start()
        cmd = match.group(1).lower()
        if cmd == "set":
            parts = body.split(None, 1)
            if len(parts) == 2:
                if _re.search(r"(?:^|\s)PARENT_SCOPE(?:\s|$)", parts[1]):
                    # cmake scope truth: set(X value PARENT_SCOPE) writes
                    # the PARENT scope only — the file-local binding is
                    # exactly what it was before the statement, unchanged.
                    # recording it as a local write turns the export into a
                    # reset of the local stream: lws's inlined
                    # export_to_parent_intermediate() expands to
                    # set(SOURCES ${SOURCES} PARENT_SCOPE), and treating
                    # that as a local set re-keyed the whole mutation
                    # stream away from append-only inheritance, hollowing
                    # the library target to the one unit the file appends
                    # itself.
                    continue
                events.setdefault(parts[0].strip('"'), []).append((pos, "set", parts[1]))
        elif cmd == "list":
            parts = body.split(None, 2)
            if len(parts) >= 3 and parts[0].upper() == "APPEND":
                events.setdefault(parts[1].strip('"'), []).append((pos, "append", parts[2]))
            elif len(parts) >= 3 and parts[0].upper() == "REMOVE_ITEM":
                # list(REMOVE_ITEM x item...) deletes by exact string in
                # cmake — zlog drops its windows-only unit this way, and an
                # event stream that never records it compiles windows.h on
                # linux.
                events.setdefault(parts[1].strip('"'), []).append((pos, "remove_item", parts[2]))
        elif cmd == "unset":
            name = body.split()[0].strip('"') if body.split() else ""
            if name:
                events.setdefault(name, []).append((pos, "unset", ""))
    return events


def _split_genex_args(body):
    """comma-split a genex argument body respecting nested $<...> depth —
    the IF branches themselves carry nested generator expressions."""
    parts, depth, current = [], 0, []
    i = 0
    while i < len(body):
        if body.startswith("$<", i):
            depth += 1
            current.append("$<")
            i += 2
            continue
        ch = body[i]
        if ch == ">" and depth:
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    parts.append("".join(current))
    return parts


def _eval_genex(expr, expand_ref):
    """evaluate a nested generator expression against host truth, exactly
    like cmake at generate time for a single-config build with no build
    type: $<CONFIG:Release> is FALSE because the configuration is empty —
    mimalloc's $<IF:$<OR:$<CONFIG:Release>,...>,src/static.c,${mi_sources}>
    resolves to the full unit list, never the unity TU. expand_ref is the
    caller's variable-reference expansion for embedded ${VAR}. returns
    None when the expression is not a statically evaluable genex."""
    expr = expr.strip()
    if not (expr.startswith("$<") and expr.endswith(">")):
        return None
    inner = expr[2:-1]
    # nested depth-aware extraction of head:arguments at the top level
    depth = 0
    split_at = None
    for i, ch in enumerate(inner):
        if inner.startswith("$<", i):
            depth += 1
        elif ch == ">" and depth:
            depth -= 1
        elif ch == ":" and depth == 0:
            split_at = i
            break
    if split_at is None:
        return None
    head = inner[:split_at].upper()
    args_body = inner[split_at + 1:]
    args = _split_genex_args(args_body)

    def truthy(value):
        if value is None:
            return False
        falsey = ("", "0", "OFF", "NO", "FALSE", "N", "IGNORE", "NOTFOUND")
        return not (str(value).upper() in falsey or str(value).endswith("-NOTFOUND"))

    def eval_operand(piece):
        piece = piece.strip()
        if piece.startswith("$<"):
            return _eval_genex(piece, expand_ref)
        return expand_ref(piece)

    if head == "CONFIG" and args:
        # single-config truth: no build type means the empty configuration,
        # which matches nothing — exactly cmake's generate-time answer.
        return "0"
    if head == "BOOL" and args:
        return "1" if truthy(eval_operand(args[0])) else "0"
    if head == "NOT" and args:
        return "0" if truthy(eval_operand(args[0])) else "1"
    if head in ("AND", "OR"):
        values = [truthy(eval_operand(piece)) for piece in args]
        return ("1" if all(values) else "0") if head == "AND" else ("1" if any(values) else "0")
    if head in ("EQUAL", "STREQUAL") and len(args) == 2:
        left, right = eval_operand(args[0]), eval_operand(args[1])
        return "1" if str(left) == str(right) else "0"
    if head == "IF" and len(args) == 3:
        branch = args[1] if truthy(eval_operand(args[0])) else args[2]
        return eval_operand(branch) if branch.strip().startswith("$<") else expand_ref(branch)
    if head in ("BUILD_INTERFACE", "INSTALL_INTERFACE"):
        return expand_ref(args[0]) if head == "BUILD_INTERFACE" and args else ""
    if head in ("0", "1") or head in ("FALSE", "TRUE"):
        return "1" if head in ("1", "TRUE") else "0"
    return None


def _replay_items_at(events, var, pos, strip_item, _inherited_seed=None):
    """the variable's value just before pos, replayed from the mutation
    stream: set replaces, append accumulates, unset clears. item extraction
    follows the capture's own discipline — quoted spans are single elements,
    self-references expand the running value."""
    import re as _re
    # single-mutation variables replay too when no capture vocabulary was
    # handed in — the extraction pipeline's unroll runs without one, and a
    # plain single set() is exactly the imperative truth at every position
    # below it (qlibc's glob pattern lists). the fidelity concern the gate
    # protected only exists when a richer capture is actually present.
    single_lenient = len(events.get(var, [])) == 1
    if len(events.get(var, [])) < 2 and not single_lenient:
        return None
    mutations = [event for event in events.get(var, []) if event[0] <= pos]
    if not mutations:
        return None
    if any(event[1] == "remove_item" for event in mutations) and not any(event[1] == "set" for event in events.get(var, [])):
        # a removal rides on the value the mutation stream started from. when
        # that base never came through a set() the replay can see — zlog's
        # SRCS is born in file(GLOB), which this vocabulary does not model —
        # the replayed answer is empty-minus-nothing, a complete-looking lie
        # that shadows the capture walk which DID perform the removal.
        # declining is the honest verdict: the caller falls back to capture.
        return None
    items = []
    if not any(event[1] == "set" for event in events.get(var, [])):
        # a pure mutation stream — appends and unsets with no resetting
        # set() anywhere — mutates the INHERITED scope value in cmake
        # truth: the parent's assignments and the children's exports land
        # before the file's first append executes. replaying from empty
        # erases the inheritance wholesale: lws's lib/CMakeLists.txt
        # appends exactly one display unit onto the 173 its children
        # exported, and the replay answered that one unit as the library's
        # whole truth. seed the replay with the inherited value; when the
        # inheritance is empty this degenerates to exactly the old
        # empty-start behavior.
        for piece in (_inherited_seed or []):
            if piece not in items:
                items.append(piece)
    for _pos, op, raw_body in sorted(mutations):
        tokens = []
        for piece in _re.finditer(r'"([^"]*)"|(\S+)', raw_body.strip()):
            tokens.append(piece.group(1) if piece.group(1) is not None else piece.group(2))
        if "CACHE" in tokens:
            tokens = tokens[:tokens.index("CACHE")]
        extracted = []
        for token in tokens:
            token = token.strip().strip('"').strip("'")
            if token == "${" + var + "}":
                extracted.extend(items)
                continue
            if token.startswith("$"):
                # references stay literal for the resolver to expand —
                # freezing them here would lose indirection exactly like
                # the flat capture knows.
                extracted.append(token)
                continue
            if "${" in token:
                # an embedded reference riding inside a literal is the same
                # indirection truth as the whole-token form — cmake expands
                # it at assignment time against the then-live value, which
                # is exactly the resolver's positional recursion. the
                # character whitelist below cannot carry it ($ and braces
                # are not filename characters), and dropping the token
                # silently emptied every value spelled like
                # minizip${MZ_LIB_SUFFIX}.
                extracted.append(token)
                continue
            if token in ("PARENT_SCOPE", "CACHE", "STRING", "BOOL", "PATH", "FILEPATH", "FORCE", "INTERNAL"):
                continue
            if _re.match(r"^[A-Za-z0-9_./+=*?: -]+$", token) and token.strip():
                extracted.append(token)
        if op == "set":
            items = extracted
        elif op == "append":
            for item in extracted:
                if item not in items:
                    items.append(item)
        elif op == "remove_item":
            # cmake compares item strings exactly, but spelling nuisance is
            # not a string difference anyone means: glob expansions carry
            # the absolute /tree/./file form while the tree's REMOVE_ITEM
            # keeps the literal ./file spelling (zlog drops its windows-only
            # unit exactly this way). the honest comparison is same-file:
            # normalized exact, or the absolute item ending at the relative
            # spelling's own path.
            def _drop_matches(item, drop):
                import posixpath as _pp
                for piece in drop:
                    bare = piece[2:] if piece.startswith("./") else piece
                    if item in (piece, bare, "./" + bare):
                        return True
                    if item.endswith("/" + bare):
                        return True
                    if _pp.normpath(item) == _pp.normpath(piece):
                        return True
                return False
            drop = [item for item in extracted]
            items = [item for item in items if not _drop_matches(item, drop)]
        elif op == "unset":
            items = []
    # replay truth must be complete truth. a bare variable reference riding
    # the stream means the value passed through computation the static walk
    # cannot evaluate — libwebp's parse_makefile_am writes EXAMPLEUTIL_SRCS
    # through the macro-internal SRCS__inN intermediaries exactly this way,
    # and the reference resolves to nothing real anywhere. partial replay is
    # worse than no replay: it shadows the capture vocabulary that DOES know
    # the answer (the emulation seeds it), so the honest verdict for an
    # unresolvable reference is no replay truth at all — the callers fall
    # back to capture, which is the best static answer the tree carries.
    resolved_items = []
    for item in items:
        ref = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", item)
        if ref and ref.group(1) != var:
            # circular references are real — the mutation idioms chain X
            # through Y and back — so the recursion carries a budget, and
            # exhausting it reads exactly like an unresolvable reference.
            depth_key = "_replay_depth"
            depth = getattr(_replay_items_at, depth_key, 0)
            if depth < 8:
                setattr(_replay_items_at, depth_key, depth + 1)
                try:
                    nested = _replay_items_at(events, ref.group(1), pos, strip_item)
                finally:
                    setattr(_replay_items_at, depth_key, depth)
            else:
                nested = None
            if nested:
                resolved_items.extend(nested)
                continue
            return None
        if item.startswith("$") and not ref:
            # genex or complex indirection — same uncomputable class.
            return None
        resolved_items.append(item)
    return resolved_items


def parse_cmake_targets(text: str, external_names=None, external_options=None, base_dir=None, preset_vars=None, probe_facts=None, external_assigned=None, external_aliases=None, external_declared=None, include_interface=False, root_dir=None) -> list:
    """per-target extraction: [{name, kind, sources, link}] — the multi-target
    structure a cmake tree declares. kind is 'exe' or 'static'/'shared'
    (defaulting static when the keyword is absent or variable-dependent —
    the reviewable artifact says what it is). target_link_libraries entries
    naming another extracted target become inter-target links; system
    libraries stay invisible (they are not clap's vocabulary).

    same honesty contract as parse_cmake_sources: conditionals, generator
    expressions and the scripting language stay invisible."""
    import re as _re

    if external_declared:
        # if(TARGET x) is configure-time truth: x either exists as a target
        # of the build or it does not, and the tree-wide declared vocabulary
        # is the static answer — flac's grabbag links win_utf8_io inside
        # exactly this guard, upstream never declares the target anywhere
        # (dead conditional code even on windows), and an unevaluated guard
        # leaks the phantom edge to the linker as a system-library probe.
        # protobuf's if(TARGET absl::strings) is the positive half: the
        # vendored dependency IS declared tree-wide, so the guard convicts
        # true exactly like cmake. the substitution restricts to if/elseif
        # condition lines because TARGET is also a keyword of
        # add_custom_command/set_property, where it means something else.
        def _target_cond_subst(match):
            head, cond = match.group(1), match.group(2)
            def _one(tm):
                name = tm.group(1).strip('"')
                verdict = "1" if name in external_declared else "0"
                return verdict + " "
            cond = _re.sub(r'(?i)\bTARGET\s+"?([A-Za-z0-9_+:.-]+)"?', _one, cond)
            return head + cond
        text = _re.sub(r"(?im)(^\s*(?:el)?if\s*\()(.*)$", _target_cond_subst, text)

    # conviction in extraction: a variable neither probed nor assigned
    # anywhere in the tree is cmake-false exactly — probe outcomes carry
    # their answers through probe_facts and genuinely-declared knobs
    # (option, cmake_dependent_option, any set anywhere) are protected by
    # the assigned-names scan, so what convicts here is only the truly
    # undefined. the over-inclusive default corrupts in BOTH directions
    # for compile definitions: xz's threading selection baked MYTHREAD_WIN95
    # and MYTHREAD_POSIX together because CMAKE_USE_WIN32_THREADS_INIT (a
    # FindThreads output, never assigned on linux) survived unknown.
    # host-probe seeds participate in region evaluation exactly like the
    # options do: find_file's answer decides IF(HAVE_FETCH_H) on this host,
    # and an evaluation blind to the seed keeps the dead region alive.
    eval_preset = dict(external_options or {})
    if root_dir is not None:
        # PROJECT_BINARY_DIR/CMAKE_BINARY_DIR anchor at the tree root in cmake
        # exactly — never at the declaring file's directory. generated sources
        # spell through them: pcre2's ${PROJECT_BINARY_DIR}/src/pcre2_chartables.c
        # resolves to the configure output the tree root materializes, and an
        # empty substitution relativizes into a ../../ escape that exists nowhere.
        eval_preset.setdefault("PROJECT_BINARY_DIR", [str(root_dir)])
        eval_preset.setdefault("CMAKE_BINARY_DIR", [str(root_dir)])
    for seed_key, seed_value in (preset_vars or {}).items():
        if seed_key not in eval_preset:
            eval_preset[seed_key] = seed_value
    # paren-balance joining is cmake lexer truth — a command IS its balanced
    # parens — and walking unjoined fragments corrupts the chain tracking of
    # every region after the first multiline command (pcre2's library targets
    # vanished through exactly this). unparseable multiline conditions still
    # evaluate unknown and over-include, which is the honest direction.
    original_text = text
    evaluated_first = evaluate_cmake_fixpoint(text, preset=eval_preset, probe_facts=probe_facts, preserve_unknown=True, external_assigned=external_assigned, convict_undefined=True, join_multiline=True, base_dir=base_dir, probe_vocabulary=frozenset(probe_facts) if probe_facts is not None else None)
    # IN LISTS indirection unrolls only through the capture vocabulary —
    # xz's foreach(DECODER IN LISTS DECODERS) is the canonical shape, and
    # without the captured list the loop stays rolled, the iteration writes
    # never materialize, and every decoder target_sources region dies.
    unroll_variables = capture_cmake_variables(evaluated_first, base_dir=base_dir, preset_vars={key: (value if isinstance(value, list) else [str(value)]) for key, value in eval_preset.items()}, probe_facts=probe_facts)
    text = unroll_cmake_foreach(evaluated_first, variables={key: value for key, value in (unroll_variables or {}).items() if value})
    # second program-order pass over the unrolled text: foreach bodies that
    # build file(GLOB pattern lists execute only after unrolling, so the glob
    # expansion the first pass carried cannot see them. the re-evaluation of
    # already-resolved regions is idempotent by construction — conditions
    # evaluate against the same facts in the same order.
    if base_dir is not None:
        pre_dead_text = text
        text = evaluate_cmake_fixpoint(text, preset=eval_preset, probe_facts=probe_facts, drop_dead=True, external_assigned=external_assigned, convict_undefined=True, join_multiline=True, base_dir=base_dir, probe_vocabulary=frozenset(probe_facts) if probe_facts is not None else None)
        # dead-region elimination is only trustworthy when its verdict is
        # proportionate. wiredtiger's evaluated text is 400k of mostly
        # unconditional top-level statements, and the drop-dead pass
        # truncates it at the first unresolvable foreach — depth-zero text
        # can never be dead, so a pass that destroys it is broken for the
        # file, not thorough. the honest direction the project documents is
        # over-include: when elimination massacres the file, the scan reads
        # the preserved truth instead and keeps the host-dead poison risk
        # over losing the tree's entire target vocabulary.
        if len(text) < len(pre_dead_text) // 3:
            text = pre_dead_text
    stripped = _strip_cmake_comments(text)
    variables = {}
    if base_dir is not None:
        # the tree's own anchor constants — zstd derives every path from
        # CMAKE_CURRENT_SOURCE_DIR. the parent-scope vocabulary arrives
        # through preset_vars; file-local declarations win over it, which
        # is cmake's own scoping rule.
        variables["CMAKE_CURRENT_SOURCE_DIR"] = [str(base_dir)]
        variables.setdefault("CMAKE_CURRENT_LIST_DIR", [str(base_dir)])
        variables["CMAKE_SOURCE_DIR"] = [str(base_dir)]
        variables["PROJECT_SOURCE_DIR"] = [str(base_dir)]
    if preset_vars:
        for key, value in preset_vars.items():
            variables.setdefault(key, list(value))

    def expand_embedded(token, depth=0):
        """embedded ${VAR} inside a larger token — paths are canonically
        spelled ${ZSTD_SOURCE_DIR}/lib and a partly-variable token is
        invisible to whole-token resolution. bounded because variables nest."""
        if depth > 5:
            return token
        match = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", token)
        if not match:
            return token
        values = variables.get(match.group(1))
        if not values or len(values) != 1:
            return token
        return expand_embedded(token[:match.start()] + values[0] + token[match.end():], depth + 1)

    # the ordered capture lives in capture_cmake_variables — one truth for
    # target extraction and for the directory-scope inheritance the cli
    # threads through add_subdirectory trees.
    # eval_preset carries the root-anchor seeds — PROJECT_BINARY_DIR is a
    # root constant, and the capture vocabulary is what expand_embedded
    # resolves generated-source spellings against.
    variables = capture_cmake_variables(text, base_dir=base_dir, preset_vars={key: (value if isinstance(value, list) else [str(value)]) for key, value in eval_preset.items()})
    # variable-held foreach lists — foreach(PROGRAM ${PROGRAMS}) iterating a
    # list accumulated across the file — only become literal once the capture
    # knows the variable. libxml2 links every tool to its library inside
    # exactly such a loop: without the second unroll the link edges of the
    # whole PROGRAMS family stay invisible. expat's lesson, now for links.
    text = unroll_cmake_foreach(text, variables={k: v for k, v in variables.items() if v}, target_relevant_only=True)
    stripped = _strip_cmake_comments(text)

    assignment_events = _positional_assignment_events(stripped)
    seed_keys = set(probe_facts or ()) | set(external_options or ())
    for preset_key in (preset_vars or {}):
        # probe and option seeds are the resolved truth of executing the
        # very computation these mutations belong to — replaying the text's
        # weaker re-derivation over them reintroduces exactly the
        # contamination the preset authority exists to exclude (libwebp's
        # shared scratch). ordinary inheritance is the opposite shape: a
        # sibling file's positional write flattened into the preset is
        # stale-by-construction for this file's consumption, and cmake's
        # imperative truth is that the text's own mutations govern —
        # protobuf reuses bootstrap_sources across include()d files with a
        # fresh positional meaning in each, and protecting the flat preset
        # there welds every consumer onto the last write.
        # the key's own writes decide whether positional replay or the
        # inheritance preset is the truth. straight-line writes are exactly
        # replayable — protobuf's bootstrap_sources means something
        # different at each consumption position, and the flat preset is
        # stale-by-construction there. loop-carried writes are not
        # replayable at all: the flat mutation stream cannot execute the
        # foreach, the replay answers a single-iteration partial truth, and
        # a partial answer shadows the capture's correct one — wiredtiger's
        # wt_sources builds through parse_filelist_source's foreach over
        # dist/filelist, and only the preset's capture-computed value is
        # the truth cmake executes.
        if preset_key in seed_keys:
            assignment_events.pop(preset_key, None)

    def _inherit_seed(varname):
        if not preset_vars or varname not in preset_vars:
            return []
        pv = preset_vars[varname]
        if isinstance(pv, (list, tuple)):
            return [str(p) for p in pv]
        if isinstance(pv, bool):
            return ["1" if pv else ""]
        return [str(pv)]

    def expand_embedded_positional(token, pos, depth=0):
        """embedded ${VAR} inside a larger token, resolved against the
        mutation stream at the consumption position wherever the stream
        writes the variable — the flat final-state variables answer only
        what the stream never touches."""
        if depth > 5:
            return token
        match = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", token)
        if not match:
            return token
        values = None
        if pos is not None and match.group(1) in assignment_events:
            replayed = _replay_items_at(assignment_events, match.group(1), pos, None, _inherit_seed(match.group(1)))
            if replayed is not None:
                values = replayed
        replay_was_positional = values is not None
        if values is None:
            values = variables.get(match.group(1), [])
        # a positional replay that answers EMPTY is cmake truth — the empty
        # list expands to nothing inside a larger token exactly like cmake's
        # empty string (minizip${MZ_LIB_SUFFIX} with the default-empty suffix
        # is literally "minizip"). only the final-state fallback keeps the
        # arity guard: a multi-valued capture cannot embed, but emptiness
        # can.
        if values is None or (not replay_was_positional and (not values or len(values) != 1)):
            return token
        if not values:
            return expand_embedded_positional(token[:match.start()] + token[match.end():], pos, depth + 1)
        if len(values) != 1:
            return token
        return expand_embedded_positional(token[:match.start()] + values[0] + token[match.end():], pos, depth + 1)

    def resolve(token, depth=0, pos=None):
        if depth > 5:
            return []
        token = token.strip().strip('"').strip("'")
        # the whole-token reference resolves before any embedded expansion:
        # expand_embedded reads the final-state variables, and for a bare
        # ${X} that usurps the position-aware replay below — libevent's
        # ADD_EVENT_LIBRARY_INTERFACE is the canonical disproof, reassigned
        # by every inlined add_event_library invocation, where the embedded
        # path answered every interface forwarder with the LAST invocation's
        # value (event_shared) and collapsed every consumer edge onto it.
        ref = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", token)
        if not ref:
            # embedded expansion first — add_library(core ${LIBRARY_DIR}/core.c)
            # is the canonical spelling, and a partly-variable token is neither
            # a literal nor a whole-token reference until expanded. expansion
            # is position-aware exactly like the whole-token path: a replayed
            # list item carries its references literally (protobuf's
            # ${bootstrap_cmake_dir}/google/protobuf/descriptor.upb_minitable.c
            # inside bootstrap_sources), and expanding them against the final
            # state welds the first mutation's item list onto the last
            # mutation's directory — a frankenstein path that exists nowhere.
            expanded = expand_embedded_positional(token, pos) if "$" in token else token
            if expanded != token:
                return resolve(expanded, depth + 1, pos)
        if ref:
            out = []
            items = variables.get(ref.group(1), [])
            if pos is not None and ref.group(1) in assignment_events:
                replayed = _replay_items_at(assignment_events, ref.group(1), pos, None, _inherit_seed(ref.group(1)))
                if replayed is not None:
                    items = replayed
            # semicolons ARE cmake's list separator: a captured scalar that
            # carries them is a list verbatim — file(GLOB) expansions and
            # accumulated source lists spell exactly this form, and reading
            # the joined blob as one filename dissolves the whole target.
            items = [piece for item in items for piece in item.split(";") if piece]
            for item in items:
                out.extend(resolve(item, depth + 1, pos))
            return out
        if token in variables:
            out = []
            items = variables[token]
            if pos is not None and token in assignment_events:
                replayed = _replay_items_at(assignment_events, token, pos, None, _inherit_seed(token))
                if replayed is not None:
                    items = replayed
            for item in items:
                out.extend(resolve(item, depth + 1, pos))
            return out
        if token.startswith("$"):
            return []
        return [token]

    skip_keywords = {"static", "shared", "module", "object", "interface", "imported",
                     "alias", "unknown", "win32", "macosx_bundle", "private",
                     "public", "exclude_from_all"}

    def sources_of(tokens, pos=None):
        import posixpath as _posix
        out = []
        for token in tokens:
            for item in resolve(token, pos=pos):
                # absolute spellings arrive through embedded expansion of
                # parent-scope anchors (${LIBRARY_DIR}/x.c) — normalize the
                # dots and re-relativize against this file's directory so
                # downstream resolution sees one uniform shape.
                if _posix.isabs(item) and base_dir is not None:
                    item = _posix.relpath(_posix.normpath(item), str(base_dir))
                if _re.search(r"\.(c|cc|cpp|cxx|c\+\+|s)$", item.lower()):
                    if item not in out:
                        out.append(item)
        return out

    targets = []
    by_name = {}
    # cross-file alias truth: the declaration and the consumer rarely share
    # a file — wiredtiger declares wt::sqlite3 in cmake/third_party while
    # palite consumes it in ext/page_log — the tree-wide harvest seeds the
    # file-local scan exactly the way external_names carries target truth.
    alias_map = dict(external_aliases or {})
    for macro in ("add_executable", "add_library"):
        for match in _re.finditer(macro + r"\s*\((.*?)\)", stripped, _re.S | _re.I):
            tokens = [tok for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
            if not tokens:
                continue
            name = tokens[0].strip().strip('"')
            if name.startswith("$"):
                # variable-named targets resolve when the indirection is a
                # plain set() constant — cjson's "${CJSON_LIB}" is the
                # canonical spelling. generator expressions and computed
                # names stay invisible.
                # position-aware exactly like the sources below: cmake is
                # sequential, and a reused scratch variable (tidy re-sets
                # `name` for every target it declares) resolves to the
                # assignment live AT THIS CALL, not the file-final state —
                # the final-state answer collapses every target onto the
                # last assignment and merges the whole tree into one blob.
                resolved = resolve(name, pos=match.start())
                if len(resolved) == 1 and _re.match(r"^[A-Za-z0-9_.+-]+$", resolved[0]):
                    name = resolved[0]
                else:
                    continue
            rest = [tok for tok in tokens[1:] if tok.strip().strip('"').lower() not in skip_keywords]
            kind = "exe" if macro == "add_executable" else "static"
            lowered = [tok.lower().strip('"') for tok in tokens[1:]]
            if macro == "add_library" and "shared" in lowered:
                kind = "shared"
            if "alias" in lowered:
                # an ALIAS declaration names its base target — registering it
                # as a real target would shadow the alias resolution below.
                # the mapping itself is link truth: wiredtiger spells
                # add_library(wt::sqlite3 ALIAS sqlite3_lib) where the
                # namespace base names a DIFFERENT real target (the sqlite3
                # shell executable), and only the declared alias resolves
                # the consumer's edge to the library cmake actually links.
                if len(tokens) >= 3:
                    _alias_base = tokens[2].strip().strip('"')
                    alias_map[name] = _alias_base
                continue
            srcs = sources_of(rest, pos=match.start())
            # zero-source declarations register too — modern cmake appends
            # the real units through target_sources afterwards (yaml-cpp's
            # shape), and the attachment needs the target to exist.
            targets.append({"name": name, "kind": kind, "sources": srcs, "link": []})
            by_name[name] = targets[-1]
    def resolve_name(token):
        """a target reference is a literal name or a one-token set()
        indirection — the same spelling targets themselves use. declared
        aliases resolve before everything: the namespace-base heuristic is
        a guess, the ALIAS declaration is the tree's own spelling."""
        token = token.strip().strip('"')
        if token in alias_map:
            # the alias base may live in another file exactly like the alias
            # itself — by_name covers the file-local case, external_names
            # the tree-wide one.
            if alias_map[token] in by_name or (external_names and alias_map[token] in external_names):
                return alias_map[token]
        if token in by_name:
            return token
        if "::" in token:
            # the underscore-joined namespaced spelling is a tree-wide
            # naming convention, not a guess: abseil declares absl_strings
            # and aliases it absl::strings, so the mechanical transformation
            # resolves even where the ALIAS harvest cannot reach. membership
            # is still proven against the real target vocabulary — the
            # fallback can never invent a target the tree does not define.
            underscored = token.replace("::", "_")
            if underscored in by_name:
                return underscored
            if external_names and underscored in external_names:
                return underscored
        resolved = resolve(token)
        if len(resolved) == 1 and resolved[0] in by_name:
            return resolved[0]
        return None

    # tree-declared target names are never system libraries: an
    # add_library(x INTERFACE) flags shell — simdjson-internal-flags —
    # legitimately extracts as no artifact, but a consumer's link edge to it
    # is an in-tree reference, and emitting it as a system -l makes the link
    # hunt a library that exists nowhere. imported targets are the exception:
    # add_library(z STATIC IMPORTED) is precisely a system library wearing a
    # target name, and those still translate.
    tree_target_names = set()
    for decl in _re.finditer(r"add_(?:library|executable)\s*\(\s*([^\s)]+)([^)]*)", stripped, _re.S | _re.I):
        decl_name = decl.group(1).strip().strip('"')
        if "IMPORTED" not in decl.group(2).upper():
            tree_target_names.add(decl_name)
    if external_declared:
        # tree-wide declaration vocabulary: a name the tree declares as a
        # target anywhere — even inside a host region dead on this machine —
        # is never a system library. wiredtiger's windows_shim is exactly
        # this shape: declared in test/windows under if(WT_WIN), referenced
        # under the same guard in consumers, and on linux the -l emission
        # could only ever hunt a library that exists nowhere.
        tree_target_names |= {str(n) for n in external_declared}
    for match in _re.finditer(r"target_link_libraries\s*\((.*?)\)", stripped, _re.S | _re.I):
        tokens = [tok for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
        if not tokens:
            continue
        target_name = resolve_name(tokens[0])
        if target_name is None:
            # cross-file edges: add_subdirectory trees define the library in
            # one CMakeLists and link it from another — the consumer's file
            # never sees the definition. a literal token naming a target the
            # tree defines elsewhere is still the truth about the edge.
            literal = tokens[0].strip().strip('"')
            if external_names and literal in external_names and literal in by_name:
                target_name = literal
        if target_name is None:
            continue
        target = by_name[target_name]
        # variable-indirect edges expand as LISTS first — cmake semantics
        # are exactly that: target_link_libraries(brotli ${BROTLI_LIBRARIES})
        # names every item of the list as a separate edge.
        expanded_tokens = []
        for tok in tokens[1:]:
            # LINK_PUBLIC/LINK_PRIVATE are the pre-2.8.12 keyword spelling —
            # libsoundio's generation of trees still carries them — and
            # debug/optimized/general are the configuration keywords; every
            # one is a linkage specifier, never a library name.
            if tok.lower().strip('"') in ("private", "public", "interface", "link_private", "link_public", "debug", "optimized", "general"):
                continue
            if tok.strip().strip('"').startswith("$"):
                resolved = resolve(tok, pos=match.start())
                if resolved:
                    expanded_tokens.extend(resolved)
                    continue
            expanded_tokens.append(tok)
        for tok in expanded_tokens:
            if tok.lower().strip('"') in ("private", "public", "interface", "link_private", "link_public", "debug", "optimized", "general"):
                continue
            link_name = resolve_name(tok)
            if link_name is None:
                # namespaced alias spelling — target_link_libraries(x
                # tinyxml2::tinyxml2) is the convention cmake itself
                # recommends, and the alias names its base target.
                literal = tok.strip().strip('"')
                if "::" in literal:
                    base = literal.rsplit("::", 1)[1]
                    if base in by_name:
                        link_name = base
            if link_name is None:
                literal = tok.strip().strip('"')
                if literal in tree_target_names:
                    # a name the tree declares as a target anywhere — dead
                    # regions included — is an internal edge by construction,
                    # never a system library: cmake resolves the name against
                    # the target namespace, not the linker path. nng_testing
                    # is declared zero-source in the root and materializes
                    # only past the cross-file merge, so the extraction-time
                    # vocabulary (external_names) cannot see it in time.
                    link_name = literal
            if link_name is None and external_names:
                literal = tok.strip().strip('"')
                if literal in external_names:
                    link_name = literal
                elif "::" in literal and literal.rsplit("::", 1)[1] in external_names:
                    link_name = literal.rsplit("::", 1)[1]
                else:
                    # variable-indirect edges — zstd's canonical spelling is
                    # target_link_libraries(zstd ${PROGRAMS_ZSTD_LINK_TARGET}).
                    # the resolution names a target the tree defines elsewhere.
                    resolved = resolve(tok, pos=match.start())
                    if len(resolved) == 1 and resolved[0] in external_names:
                        link_name = resolved[0]
            if link_name is None:
                # the bare-name forwarder class: cmake trees alias a
                # static/shared pair under the plain library name through a
                # zero-artifact interface target (libevent's add_library
                # event_openssl INTERFACE forwarding onto the variant), and
                # consumers link the bare name exactly. the interface shell
                # legitimately extracts as nothing, but the edge is real —
                # the honest rewrite is the static variant, which is what a
                # consumer links in adoption's static build either way.
                literal_tok = tok.strip().strip('"')
                # the suffix spelling is the project's own: libevent writes
                # event_openssl_static with an underscore, pcre2 writes
                # pcre2-8-static with a hyphen — both are the same forwarder
                # shape and cmake does not care which separator a name uses.
                for static_suffix in ("_static", "-static"):
                    candidate = literal_tok + static_suffix
                    if candidate in by_name or (external_names and candidate in external_names):
                        link_name = candidate
                        break
            if link_name and link_name != target_name and link_name not in target["link"]:
                target["link"].append(link_name)
            elif link_name is None:
                # not an internal target — either a system library or a
                # variable naming several of them. cmake spells system
                # libraries bare (pthread) or -l-prefixed; everything else
                # (generator expressions, imported targets, versioned
                # paths) stays invisible.
                candidates = resolve(tok, pos=match.start()) if tok.startswith("$") else [tok.strip().strip('"')]
                for candidate in candidates:
                    if candidate in tree_target_names:
                        continue
                    # well-known namespaced imported targets are cmake's own
                    # spelling for system libraries — ZLIB::ZLIB is by
                    # definition the system zlib find_package located, so the
                    # link translation is the system library exactly, not a
                    # guess. unknown namespaces stay invisible as before.
                    namespaced_system = _namespaced_system_libs()
                    candidates_expanded = [candidate]
                    if candidate in namespaced_system:
                        mapped = namespaced_system[candidate]
                        candidates_expanded = mapped if isinstance(mapped, list) else [mapped]
                    elif "::" in candidate and candidate.rsplit("::", 1)[1].startswith("lib"):
                        # the find-module idiom: Find*.cmake creates a
                        # namespaced imported target for the SYSTEM library it
                        # located, spelled X::libY by convention — CURL::libpsl
                        # is libpsl exactly. not a guess about the tree: the
                        # namespace marks it as an import, and the lib prefix
                        # is the system library's own name.
                        candidates_expanded = [candidate.rsplit("::", 1)[1][3:]]
                    elif "::" in candidate and candidate.rsplit("::", 1)[1] == candidate.split("::", 1)[0].lower():
                        # the mirror spelling of the same idiom: readline::readline
                        # is the system readline exactly — the namespace echoes the
                        # library because the import exists to name it. tree targets
                        # never reach here: they convicted out above already.
                        candidates_expanded = [candidate.rsplit("::", 1)[1]]
                    elif "::" in candidate:
                        continue
                    for candidate in candidates_expanded:
                     cand = candidate[2:] if candidate.startswith("-l") else candidate
                     if _re.match(r"^[A-Za-z][A-Za-z0-9_.+-]*$", cand) and not cand.endswith((".c", ".h", ".o")):
                        libs = target.setdefault("libraries", [])
                        if cand not in libs and cand.upper() not in ("PRIVATE", "PUBLIC", "INTERFACE", "DEBUG", "OPTIMIZED", "GENERAL"):
                            # windows-only system libraries survive extraction
                            # whenever their if(WIN32) region stays unknown —
                            # the over-inclusive doctrine by design. tagging
                            # them with the platform prefix the schema already
                            # honours keeps them off linux link lines while
                            # preserving them for windows targets.
                            if cand.lower() in _WINDOWS_ONLY_SYSTEM_LIBS or cand.lower().endswith(".lib"):
                                cand = "windows:" + cand
                            libs.append(cand)
    # link_libraries(x) — the legacy directory-scoped form — applies its
    # edges to every target the directory creates, by cmake semantics
    # exactly. nghttp3's examples link the library this way and carry no
    # target_link_libraries anywhere: the extraction produced consumers
    # whose link lines named no library at all.
    directory_link_tokens = []
    for match in _re.finditer(r"(?im)^\s*(?<!target_)link_libraries\s*\((.*?)\)", stripped, _re.S):
        for tok in _re.split(r"\s+", match.group(1).strip()):
            tok = _strip_grouping_quotes(tok.strip())
            if tok and not tok.startswith("$<"):
                directory_link_tokens.append((tok, match.start()))
    if directory_link_tokens:
        for target in by_name.values():
            for tok, pos in directory_link_tokens:
                link_name = resolve_name(tok)
                if link_name is None and external_names:
                    literal = tok
                    if literal in external_names:
                        link_name = literal
                    elif "::" in literal and literal.rsplit("::", 1)[1] in external_names:
                        link_name = literal.rsplit("::", 1)[1]
                if link_name and link_name != target.get("name") and link_name not in target["link"]:
                    target["link"].append(link_name)
                elif link_name is None:
                    resolved = resolve(tok, pos=pos) if tok.startswith("$") else [tok]
                    for candidate in resolved:
                        candidate = candidate.strip().strip('"')
                        if not candidate or candidate in tree_target_names or candidate.startswith("-"):
                            continue
                        if candidate.lower() in ("optimized", "debug", "general"):
                            continue
                        # the namespaced imported-target spellings translate
                        # exactly like the target_link_libraries scan —
                        # gperftools writes directory-scoped
                        # link_libraries(Threads::Threads) and the raw
                        # namespace otherwise reaches the linker as a
                        # library that exists nowhere.
                        _nss = _namespaced_system_libs()
                        if candidate in _nss:
                            candidate = _nss[candidate]
                        elif "::" in candidate and candidate.rsplit("::", 1)[1].startswith("lib"):
                            candidate = candidate.rsplit("::", 1)[1][3:]
                            if isinstance(candidate, list):
                                continue
                        elif "::" in candidate and candidate.rsplit("::", 1)[1] == candidate.split("::", 1)[0].lower():
                            candidate = candidate.rsplit("::", 1)[1]
                        elif "::" in candidate:
                            continue
                        libs = target.setdefault("libraries", [])
                        if candidate.lower() in _WINDOWS_ONLY_SYSTEM_LIBS or candidate.lower().endswith(".lib"):
                            candidate = "windows:" + candidate
                        if candidate not in libs:
                            libs.append(candidate)
    # target_sources(t PRIVATE x.cc) — modern cmake appends sources after
    # creation rather than listing them in add_library; yaml-cpp's shape.
    # generator-expression entries stay invisible by the usual honesty.
    for match in _re.finditer(r"target_sources\s*\((.*?)\)", stripped, _re.S | _re.I):
        tokens = [tok for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
        if len(tokens) < 2:
            continue
        literal_ts = tokens[0].strip().strip('"')
        # the same one-token indirection targets themselves wear: abseil
        # creates add_library(${_NAME}) empty and appends every source
        # through target_sources(${_NAME} ...) — without resolution the
        # appends die against a literal that never exists in by_name and
        # the whole tree extracts hollow.
        resolved_ts = resolve_name(tokens[0]) or (literal_ts if literal_ts in by_name else None)
        if resolved_ts is None:
            # cross-file truth: cmake's add_library creates the target in the
            # root file and subdirectories append through target_sources —
            # nng's exact shape. the declaration lives in a sibling file the
            # per-file scan cannot see, but the tree-wide declared vocabulary
            # proves the target exists; a stub carries the contribution to
            # the aggregation merge exactly like the in-file declaration
            # would. without it every modern cross-file tree extracts hollow.
            declared = external_declared or set()
            if literal_ts in declared or (external_names and literal_ts in external_names):
                by_name[literal_ts] = {"name": literal_ts, "kind": "static", "sources": [], "link": [], "defines": []}
                targets.append(by_name[literal_ts])
                resolved_ts = literal_ts
            else:
                continue
        target = by_name[resolved_ts]
        body = [tok for tok in tokens[1:] if tok.strip().strip('"').upper() not in ("PRIVATE", "PUBLIC", "INTERFACE")]
        for item in sources_of(body, pos=match.start()):
            if item not in target["sources"]:
                target["sources"].append(item)

    # set_property(TARGET t APPEND PROPERTY SOURCES x.c) is target_sources
    # spelled through the property surface — cmake appends to the target's
    # source list exactly. mbedtls 2.x programs carry their test-support
    # units this way: ssl_client2 is hollow without ssl_test_lib.c.
    for match in _re.finditer(r"set_property\s*\(\s*TARGET\s+((?:\$\{[A-Za-z0-9_+-]+\}|[A-Za-z0-9_+.: -]+?))\s+APPEND\s+PROPERTY\s+SOURCES\s+(.*?)\)", stripped, _re.S | _re.I):
        tokens = match.group(2).split()
        literal_ts = match.group(1).strip()
        resolved_ts = resolve_name(literal_ts) or (literal_ts if literal_ts in by_name else None)
        if resolved_ts is None:
            continue
        target = by_name[resolved_ts]
        body = [tok for tok in tokens if tok.strip().strip('"')]
        for item in sources_of(body, pos=match.start()):
            if item not in target["sources"]:
                target["sources"].append(item)

    # TARGET_PROPERTY genex ferries usage requirements backward into object
    # libraries: glog compiles glog_internal units with
    # $<TARGET_PROPERTY:glog,COMPILE_DEFINITIONS> — cmake resolves this at
    # generate time, when every target_compile_definitions anywhere in the
    # file already landed on the named target. the static answer is the same
    # two-step: collect the plain spellings first, then substitute the genex
    # with the accumulated vocabulary. chains resolve by a second pass.
    for _tp_round in range(2):
        _tp_defs = {}
        _tp_incs = {}
        for _tp_match in _re.finditer(r"target_compile_definitions\s*\((.*?)\)", stripped, _re.S | _re.I):
            _tp_tokens = _tp_match.group(1).split()
            if not _tp_tokens:
                continue
            _tp_name = _tp_tokens[0].strip().strip('"')
            for _tp_tok in _tp_tokens[1:]:
                _tp_clean = _tp_tok.strip().strip('"')
                if not _tp_clean or _tp_clean.upper() in ("PRIVATE", "PUBLIC", "INTERFACE") or _tp_clean.startswith("$"):
                    continue
                if _tp_clean not in _tp_defs.setdefault(_tp_name, []):
                    _tp_defs[_tp_name].append(_tp_clean)
        for _tp_match in _re.finditer(r"target_include_directories\s*\((.*?)\)", stripped, _re.S | _re.I):
            _tp_tokens = _tp_match.group(1).split()
            if not _tp_tokens:
                continue
            _tp_name = _tp_tokens[0].strip().strip('"')
            for _tp_tok in _tp_tokens[1:]:
                _tp_clean = _tp_tok.strip().strip('"')
                if not _tp_clean or _tp_clean.upper() in ("PRIVATE", "PUBLIC", "INTERFACE") or _tp_clean.startswith("$"):
                    continue
                if _tp_clean not in _tp_incs.setdefault(_tp_name, []):
                    _tp_incs[_tp_name].append(_tp_clean)
        def _tp_subst(match):
            _tp_tname = match.group(1).strip().strip('"')
            _tp_prop = match.group(2).upper()
            if _tp_prop == "COMPILE_DEFINITIONS":
                return " ".join(_tp_defs.get(_tp_tname, [])) or '""'
            if _tp_prop in ("INCLUDE_DIRECTORIES", "INTERFACE_INCLUDE_DIRECTORIES"):
                return " ".join(_tp_incs.get(_tp_tname, [])) or '""'
            return match.group(0)
        _tp_new = _re.sub(r"\$<TARGET_PROPERTY:([^,>]+),\s*([A-Za-z0-9_]+)\s*>", _tp_subst, stripped)
        if _tp_new == stripped:
            break
        stripped = _tp_new

    # expat applies test defines inside foreach(${_target} ${_EXPAT_TEST_TARGETS})
    # — a variable-held list. by now the variable vocabulary is complete, so
    # unroll with it; loops the vocabulary cannot resolve stay rolled.
    stripped = unroll_cmake_foreach(stripped, variables=variables)

    # compile definitions — target_compile_definitions(t PRIVATE FOO=1) is
    # the per-target spelling, add_definitions(-DFOO) the directory-wide one.
    # generator expressions and configuration-qualified entries stay
    # invisible: a define that might be wrong is worse than a define that
    # is missing, because the review step can see what is absent but not
    # what is silently false.
    # set_property(TARGET t APPEND PROPERTY COMPILE_DEFINITIONS "A;B") —
    # zstd's frugal variant carries its defines exactly this way.
    prop_defs = {}
    # COMPILE_FLAGS is the older spelling of the same surface —
    # libjpeg-turbo's 12/16-bit object variants carry BITS_IN_JSAMPLE
    # exactly this way, and without it their objects compile as duplicate
    # 8-bit symbols instead of the precision-prefixed family.
    prop_pattern = _re.compile(
        r"set_property\s*\(\s*TARGET\s+([^\s)]+)\s+(?:APPEND\s+)?PROPERTY\s+(?:COMPILE_DEFINITIONS|COMPILE_FLAGS)\s+([^\)]+)\)",
        _re.S | _re.I,
    )
    for match in prop_pattern.finditer(stripped):
        literal = match.group(1).strip().strip('"')
        target_name = resolve_name(literal)
        if target_name is None and external_names and literal in external_names and literal in by_name:
            target_name = literal
        if target_name is None:
            continue
        entries = []
        for piece in _re.split(r"[;\s]+", match.group(2).strip()):
            piece = piece.strip()
            # quotes that follow the = are value payload and never strip —
            # INSTALL_DATADIR="${PREFIX}/share" must keep them or the C
            # macro stops being a string literal. every other quote is
            # grouping: the semicolon-list spelling "A;B" splits into
            # pieces carrying stray half-quotes at the boundaries, and
            # those strip exactly as cmake's own tokenization consumes
            # them.
            if '="' not in piece:
                piece = piece.strip('"')
            if piece.startswith("-D"):
                piece = piece[2:]
            # embedded ${VAR} inside the define value resolves through the
            # same sequential vocabulary the compile-definitions scan uses —
            # libwebsockets spells its test-app data path as
            # INSTALL_DATADIR="${CMAKE_INSTALL_PREFIX}/share", and the
            # install prefix is capture-seeded builtin truth, so rejecting
            # the piece for carrying a reference drops a define the
            # execution resolves exactly.
            if "$" in piece and "<" not in piece:
                expanded_piece = piece
                for _hop in range(5):
                    ref = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", expanded_piece)
                    if not ref:
                        break
                    ref_values = variables.get(ref.group(1))
                    if not ref_values or len(ref_values) != 1:
                        break
                    expanded_piece = expanded_piece[:ref.start()] + ref_values[0] + expanded_piece[ref.end():]
                piece = expanded_piece
            # COMPILE_FLAGS is a flag surface, not a define surface:
            # set_target_properties(... COMPILE_FLAGS "-fPIC") is a compile
            # flag riding the same channel as -DBITS_IN_JSAMPLE=12, and only
            # the macro-shaped tokens may become defines — a bare -fPIC fed
            # through as a define renders -D-fPIC and clang rejects the
            # command line outright.
            if (piece and "$" not in piece and "<" not in piece
                    and _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", piece)):
                entries.append(piece)
        if entries:
            prop_defs.setdefault(target_name, []).extend(entries)
    # target_compile_options(t PRIVATE ${VAR} -DHAVE_CONFIG_H -Wall) —
    # cmocka carries its HAVE_CONFIG_H exactly this way: the -D flag
    # hides inside a compile-options list. literal -D tokens become
    # defines, other literal warning/flag spellings stay invisible —
    # flags the extraction cannot classify are worse than absence.
    opt_pattern = _re.compile(
        r"target_compile_options\s*\((.*?)\)", _re.S | _re.I
    )
    for match in opt_pattern.finditer(stripped):
        tokens = [tok.strip().strip('"') for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
        if not tokens:
            continue
        literal_name = tokens[0]
        target_name = resolve_name(literal_name)
        if target_name is None and external_names and literal_name in external_names and literal_name in by_name:
            target_name = literal_name
        if target_name is None:
            continue
        target = by_name[target_name]
        defines = target.setdefault("defines", [])
        for tok in tokens[1:]:
            if tok.upper() in ("PRIVATE", "PUBLIC", "INTERFACE"):
                continue
            if tok.startswith("-D") and "$" not in tok and "<" not in tok:
                candidate = tok[2:]
                if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", candidate) and candidate not in defines:
                    defines.append(candidate)
    # set_target_properties(t PROPERTIES COMPILE_DEFINITIONS X ...) — the
    # older spelling of the same surface: pcre2 carries its width contract
    # exactly this way, PCRE2_CODE_UNIT_WIDTH=8 per width-variant target.
    # PROPERTIES arrive as key/value pairs, so the scan walks pairs and only
    # the definition keys yield.
    stp_pattern = _re.compile(
        r"set_target_properties\s*\((.*?)\)", _re.S | _re.I
    )
    for match in stp_pattern.finditer(stripped):
        tokens = [tok.strip().strip('"') for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
        if not tokens:
            continue
        literal_name = tokens[0]
        target_name = resolve_name(literal_name)
        if target_name is None and external_names and literal_name in external_names and literal_name in by_name:
            target_name = literal_name
        if target_name is None:
            continue
        pair_text = tokens[1:]
        for index, piece in enumerate(pair_text):
            if piece.upper() in ("COMPILE_DEFINITIONS", "COMPILE_FLAGS") and index + 1 < len(pair_text):
                entries = []
                for value_piece in _re.split(r"[;\s]+", pair_text[index + 1]):
                    value_piece = value_piece.strip().strip('"')
                    if value_piece.startswith("-D"):
                        value_piece = value_piece[2:]
                    # same flag-vs-define discrimination as the set_property
                    # path: COMPILE_FLAGS "-fPIC" is a compile flag, never a
                    # macro, and only macro-shaped tokens may become defines.
                    if (value_piece and "$" not in value_piece and "<" not in value_piece
                            and _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", value_piece)):
                        entries.append(value_piece)
                if entries:
                    prop_defs.setdefault(target_name, []).extend(entries)
    for target_name, entries in prop_defs.items():
        target = by_name[target_name]
        defines = target.setdefault("defines", [])
        for entry in entries:
            if entry not in defines:
                defines.append(entry)
    for match in _re.finditer(r"target_compile_definitions\s*\((.*?)\)", stripped, _re.S | _re.I):
        tokens = []
        for raw_tok in _split_cmake_args_preserving_quotes(match.group(1).strip()):
            # a fully-quoted token sheds its grouping quotes; embedded value
            # quotes (PACKAGE_NAME="XZ Utils") are payload and survive.
            if len(raw_tok) >= 2 and raw_tok.startswith('"') and raw_tok.endswith('"') and '=' not in raw_tok.split('"', 1)[0]:
                raw_tok = raw_tok[1:-1]
                # inside a quoted cmake argument the backslash is the escape
                # character: \" is a literal quote in the value, not part of
                # the spelling. capnp defines VERSION=\"2.0-dev\" — keeping
                # the backslashes hands the preprocessor a stray-escape
                # syntax error where cmake passes a clean quoted string.
                raw_tok = raw_tok.replace('\\\\', '\x00').replace('\\"', '"').replace('\x00', '\\')
            tokens.append(raw_tok)
        if not tokens:
            continue
        target_name = resolve_name(tokens[0])
        if target_name is None:
            literal = tokens[0]
            if external_names and literal in external_names and literal in by_name:
                target_name = literal
        if target_name is None:
            continue
        target = by_name[target_name]
        defines = target.setdefault("defines", [])
        public = target.setdefault("public_defines", [])
        scope = "PRIVATE"
        for tok in tokens[1:]:
            if tok.upper() in ("PRIVATE", "PUBLIC", "INTERFACE"):
                scope = tok.upper()
                continue
            # variable-referenced definition lists — libuv builds uv_defines
            # by list(APPEND) and applies ${uv_defines} here. resolve what
            # the variable vocabulary knows; computed expressions stay out.
            candidates = []
            if tok.startswith("$"):
                candidates = resolve(tok)
            else:
                candidates = [tok]
            for candidate in candidates:
                # embedded ${VAR} inside a define value — xz spells
                # PACKAGE="${TRANSLATION_DOMAIN}" and LOCALEDIR through a
                # two-hop chain. the sequential capture owns the straight-line
                # vocabulary, and expanding embedded references here is the
                # same honesty expand_embedded gives source paths: resolvable
                # variables materialize, unresolvable ones poison the token
                # and absence stays strictly better than literal $ text.
                if "$" in candidate:
                    expanded_candidate = candidate
                    for _hop in range(5):
                        ref = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", expanded_candidate)
                        if not ref:
                            break
                        ref_values = variables.get(ref.group(1))
                        if not ref_values or len(ref_values) != 1:
                            break
                        expanded_candidate = expanded_candidate[:ref.start()] + ref_values[0] + expanded_candidate[ref.end():]
                    candidate = expanded_candidate
                # unresolved variable references anywhere in the define —
                # VER_FILEVERSION=${_EXPAT_DLL_VERSION} is a value the
                # extraction cannot see, and passing the literal text
                # through is strictly worse than absence.
                if "$" in candidate:
                    continue
                # cmake strips a leading -D; expat writes -DXML_TESTING
                if candidate.startswith("-D"):
                    candidate = candidate[2:]
                if _re.match(r'^[A-Za-z_][A-Za-z0-9_]*(=("[^"]*"|[^\s]+))?$', candidate):
                    # cmake scoping: PRIVATE compiles the owning target only,
                    # PUBLIC both the owner and its consumers, INTERFACE the
                    # consumers alone. snappy's HAVE_CONFIG_H rides PUBLIC on
                    # the test-support library exactly so test binaries
                    # inherit it through the link edge.
                    if scope in ("PRIVATE", "PUBLIC") and candidate not in defines:
                        defines.append(candidate)
                    if scope in ("PUBLIC", "INTERFACE") and candidate not in public:
                        public.append(candidate)
    def resolve_bool_genex(tok):
        """$<BOOL:${VAR}>/$<BOOL:literal> inside a define value — flatbuffers'
        FLATBUFFERS_LOCALE_INDEPENDENT idiom. cmake truth: 1 unless the operand
        is empty, 0, OFF, NO, FALSE, N, IGNORE, NOTFOUND or *-NOTFOUND. resolves
        statically through the capture; an unresolvable operand poisons the
        preprocessor with literal genex text, so the honest answer is absence."""
        match = _re.search(r"\$<BOOL:([^>]*)>", tok)
        if not match:
            return tok
        operand = match.group(1).strip()
        inner = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", operand)
        if inner:
            values = variables.get(inner.group(1))
            if not values:
                return None
            operand = values[0] if len(values) == 1 else ""
        falsey = ("", "0", "OFF", "NO", "FALSE", "N", "IGNORE", "NOTFOUND")
        truth = "0" if operand.upper() in falsey or operand.endswith("-NOTFOUND") else "1"
        return tok[:match.start()] + truth + tok[match.end():]

    dir_defines = []
    dir_define_names = set()
    # directory defines carry conditional provenance the flat extraction text
    # destroys: the drop_dead evaluation strips every if/endif structural line
    # and floats the content for extraction, so a define inside a provably dead
    # arm scans exactly like a live one — expat's XML_UNICODE family leaked
    # onto linux targets through precisely this, because the ushort/wchar_t
    # arms of the EXPAT_CHAR_TYPE chain are dead when the shy-set default is
    # char but their add_definitions float in the flat form. cmake's own truth
    # is the sequential probe-aware evaluation: the same text evaluated without
    # the extraction-driven flattening, where dead arms drop their content.
    # the dir scan evaluates with the same conviction the main text pass
    # received: a directory define gated on derived state the host never
    # produces (curl's USE_MANUAL chain through HAVE_MANUAL_TOOLS with perl
    # absent) is dead in cmake truth exactly like a target-level one, and
    # the blind scan leaked it into every compile line of the tree.
    dir_scan_text = _strip_cmake_comments(
        unroll_cmake_foreach(
            evaluate_cmake_fixpoint(original_text, preset=eval_preset, probe_facts=probe_facts, preserve_unknown=True, join_multiline=True, external_assigned=external_assigned, convict_undefined=True, base_dir=base_dir, probe_vocabulary=frozenset(probe_facts) if probe_facts is not None else None)
        )
    )
    # set_property(DIRECTORY APPEND PROPERTY COMPILE_DEFINITIONS "X") — the
    # directory-scoped spelling of add_definitions; curl opts its whole tree
    # into HAVE_CONFIG_H exactly this way, and without it every unit compiles
    # against the fallback path with no probe outcomes at all.
    for dir_prop in _re.finditer(
        r"set_property\s*\(\s*DIRECTORY\s+(?:APPEND\s+)?PROPERTY\s+COMPILE_DEFINITIONS\s+([^\)]+)\)",
        dir_scan_text, _re.S | _re.I,
    ):
        for tok in _re.split(r"[;\s]+", dir_prop.group(1).strip()):
            tok = _strip_grouping_quotes(tok.strip())
            if tok.startswith("-D"):
                tok = tok[2:]
            define_name = tok.split("=", 1)[0]
            if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", tok) and define_name not in dir_define_names:
                dir_define_names.add(define_name)
                dir_defines.append(tok)
    for match in _re.finditer(r"(?im)^\s*add_definitions\s*\((.*?)\)", dir_scan_text, _re.S):
        for tok in _re.split(r"\s+", match.group(1).strip()):
            tok = _strip_grouping_quotes(tok.strip())
            if tok.startswith("-D"):
                tok = tok[2:]
            tok = resolve_bool_genex(tok)
            if tok is None or "$" in tok:
                continue
            # cmake unescapes \" inside arguments — the compiler argv must
            # carry embedded quotes, never backslash fragments (mosquitto's
            # -DVERSION=\\"2.1.4\\" is a string literal, not a syntax error).
            tok = _cmake_unescape(tok)
            # cmake executes top-down and probe-guarded branches often carry
            # the same define with contradictory values (=1 in the found arm,
            # =0 in the fallback) — the first write in file order is the
            # success arm, which is the answer the probe gives on any host
            # where the feature exists.
            define_name = tok.split("=", 1)[0]
            if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", tok) and define_name not in dir_define_names:
                dir_define_names.add(define_name)
                dir_defines.append(tok)
    # add_compile_definitions is the modern spelling (cmake 3.12+): bare
    # names without the -D prefix, several per call, genex-capable — xz
    # carries its whole baseline vocabulary (HAVE_STDINT_H and friends) in
    # exactly one root-file invocation, and a scan blind to the modern form
    # compiles every unit against the missing-feature fallback path.
    # the define scans read the sequentialized text: cmake is imperative,
    # and the define NAME itself is computed vocabulary in the encoder
    # selection class — xz iterates string(TOUPPER) per filter and spells
    # add_compile_definitions("HAVE_ENCODER_${ENCODER_UPPER}"), which only
    # a positional/sequential read materializes. substitution is exact for
    # the straight-line vocabulary the evaluator owns; whatever it cannot
    # compute keeps its $ and is rejected by the same honesty filter.
    defines_scan_text = substitute_cmake_sequential(stripped, base_dir=base_dir)
    # the same sequential read feeds the -D spelling: cgreen spells
    # add_definitions(-DVERSION="${APPLICATION_VERSION}") and the flat scan
    # skips every token still carrying a $ — exactly the define its whole
    # utils/reporting surface compiles against.
    for match in _re.finditer(r"(?im)^\s*add_definitions\s*\((.*?)\)", defines_scan_text, _re.S):
        for tok in _split_cmake_args_preserving_quotes(match.group(1).strip()):
            tok = _strip_grouping_quotes(tok.strip())
            if tok.startswith("-D"):
                tok = tok[2:]
            tok = _cmake_unescape(tok)
            if not tok or "$" in tok:
                continue
            define_name = tok.split("=", 1)[0]
            if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", tok) and define_name not in dir_define_names:
                dir_define_names.add(define_name)
                dir_defines.append(tok)
    for match in _re.finditer(r"(?im)^\s*add_compile_definitions\s*\((.*?)\)", defines_scan_text, _re.S):
        for tok in _split_cmake_args_preserving_quotes(match.group(1).strip()):
            tok = tok.strip()
            # grouping quotes shed only when the whole token is one quoted
            # string without a value assignment; embedded value quotes are
            # the payload — PACKAGE_NAME="XZ Utils" is one define whose
            # value is a string literal, and splitting or stripping it
            # concatenates garbage into every printf in the tree.
            if len(tok) >= 2 and tok.startswith('"') and tok.endswith('"') and "=" not in tok:
                tok = tok[1:-1]
            if tok.startswith("-D"):
                tok = tok[2:]
            tok = resolve_bool_genex(tok)
            if tok is not None:
                tok = _cmake_unescape(tok)
            if tok is None or "$" in tok:
                continue
            define_name = tok.split("=", 1)[0]
            if _re.match(r'^[A-Za-z_][A-Za-z0-9_]*(=("[^"]*"|[^\s]+))?$', tok) and define_name not in dir_define_names:
                dir_define_names.add(define_name)
                dir_defines.append(tok)
    if dir_defines:
        for target in targets:
            defines = target.setdefault("defines", [])
            for define in dir_defines:
                if define not in defines:
                    defines.append(define)

    # the inverted spelling: target_link_libraries names the LIBRARY first
    # never the consumer — but cmake trees more often spell the dependency
    # on the consumer target. propagate backwards-link edges to the exe
    # targets that need them: an executable with no link entries whose
    # sources reference library symbols is invisible statically, so the
    # honest extraction is what target_link_libraries says — nothing more.
    # interface forwarders — pugixml's canonical shape: add_library(pugixml
    # INTERFACE) exists only to forward consumers onto the shared/static
    # variant. the general cmake truth is wider: a zero-source library IS an
    # interface target, and interface targets forward ALL their link edges to
    # consumers — abseil's absl_check chain is the canonical multi-edge shape
    # (absl_check → log_internal_check_impl → check_op/conditions/strip, every
    # hop header-only except the leaf). the rewrite expands through chains to
    # fixpoint so only artifact-carrying targets remain on consumer edges.
    # object-composite targets root no literal source — the genex spelling
    # is never a literal unit — but they are real artifacts cmake archives
    # the composed objects INTO, not interface shells. libwebp's webp is the
    # canonical shape: rewriting consumer edges through it would dissolve
    # the artifact the tree exists to produce. scan the composition
    # declarations ahead of the forwarding rewrite and exempt them.
    composite_names = set()
    for macro in ("add_executable", "add_library"):
        for match in _re.finditer(macro + r"\s*\((.*?)\)", stripped, _re.S | _re.I):
            comp_tokens = [tok for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
            if len(comp_tokens) < 2:
                continue
            if any(_re.match(r"^\$<TARGET_OBJECTS:[^>]+>$", tok.strip().strip('"')) for tok in comp_tokens[1:]):
                comp_name = comp_tokens[0].strip().strip('"')
                if comp_name.startswith("$"):
                    comp_name = resolve_name(comp_name) or comp_name
                composite_names.add(comp_name)
    forwarders = {}
    for target in targets:
        if not target["sources"] and target["link"] and target["kind"] != "exe" and target["name"] not in composite_names:
            forwarders[target["name"]] = list(target["link"])
    if forwarders:
        def expand_forwarded(edge, depth=0):
            if depth > 16 or edge not in forwarders:
                return [edge]
            expanded = []
            for inner in forwarders[edge]:
                expanded.extend(expand_forwarded(inner, depth + 1))
            return expanded

        for target in targets:
            rewritten = []
            for edge in target["link"]:
                rewritten.extend(expand_forwarded(edge))
            seen_edges = set()
            target["link"] = [edge for edge in rewritten if not (edge in seen_edges or seen_edges.add(edge))]

    # declarations that never gained a unit — generator-expression-only
    # target_sources bodies and interface forwarders — stay invisible
    # rather than writing empty noise.
    # $<TARGET_OBJECTS:name> composition: cmake object libraries are not
    # archives — their objects compile with the object target's own flags
    # and link straight into the consumer. the honest static approximation:
    # the object target extracts as an ordinary static library (its defines
    # stay on its own compile lines, which is the part that matters — the
    # 12/16-bit libjpeg variants compile with their own BITS_IN_JSAMPLE),
    # and the consumer gains a link edge. symbol composition matches what
    # the object files would have contributed.
    for target in targets:
        pass  # links already carry direct edges; object refs arrive below
    objref = _re.compile(r"^\$<TARGET_OBJECTS:([^>]+)>$")
    # rescan the raw target declarations for object references — the source
    # filter dropped them as non-source tokens.
    for macro in ("add_executable", "add_library"):
        for match in _re.finditer(macro + r"\s*\((.*?)\)", stripped, _re.S | _re.I):
            tokens = [tok for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
            if not tokens:
                continue
            name = tokens[0].strip().strip('"')
            resolved_name = name
            if name.startswith("$"):
                resolved = resolve_name(name)
                if resolved is None:
                    continue
                resolved_name = resolved
            if resolved_name not in by_name:
                continue
            target = by_name[resolved_name]
            expanded_tokens = []
            for token in tokens[1:]:
                stripped_token = token.strip().strip('"')
                whole = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", stripped_token)
                if whole:
                    # composition through list variables — curl's final
                    # library is add_library(x \${LIB_OBJECTS}) where the list
                    # carries the object references. expand what the capture
                    # knows, keep the token otherwise.
                    values = variables.get(whole.group(1), [])
                    if values:
                        expanded_tokens.extend(str(v) for v in values)
                    else:
                        expanded_tokens.append(stripped_token)
                else:
                    expanded_tokens.append(stripped_token)
            for token in expanded_tokens:
                object_match = objref.match(token.strip().strip('"'))
                if object_match:
                    ref = object_match.group(1)
                    # cross-file truth: the object library declares in a
                    # sibling file the per-file scan cannot see — mbedtls 2.x
                    # composes tests/CMakeLists.txt's mbedtls_test into every
                    # programs/ executable exactly this way. the tree-wide
                    # declared vocabulary is proof the target exists exactly
                    # like the target_sources cross-file case.
                    ref_known = ref in by_name or (external_declared and ref in external_declared)
                    if ref_known and ref != resolved_name and ref not in target.setdefault("link", []):
                        target["link"].append(ref)
                        target.setdefault("object_refs", []).append(ref)

    # duplicate edges carry no information — libevent's sample binaries
    # spell target_link_libraries once per dependency variable and the
    # expansions overlap wholesale. first-occurrence order is the link
    # order, which is the only thing the list ordering ever meant.
    for target in targets:
        if target.get("link"):
            seen_edges = set()
            deduped_edges = []
            for edge in target["link"]:
                if edge not in seen_edges:
                    seen_edges.add(edge)
                    deduped_edges.append(edge)
            target["link"] = deduped_edges

    # PUBLIC/INTERFACE define propagation: cmake consumers compile with the
    # interface definitions of every library they link, transitively. the
    # graph is static at adoption time, so the propagation is exact — two
    # passes cover every real chain depth. snappy's test binaries inherit
    # HAVE_CONFIG_H from the test-support library exactly this way.
    by_name_final = {target["name"]: target for target in targets}
    for _pass in range(2):
        changed = False
        for target in targets:
            defines = target.setdefault("defines", [])
            for edge in target.get("link", []):
                source = by_name_final.get(edge)
                if source is None:
                    continue
                for candidate in source.get("public_defines", []):
                    if candidate not in defines:
                        defines.append(candidate)
                        changed = True
                    if candidate not in target.setdefault("public_defines", []):
                        target["public_defines"].append(candidate)
        if not changed:
            break

    # cmake errors on a duplicate target definition — two same-name targets
    # in extraction are always an inlining artifact (wt's define_c_test
    # expands create_test_executable through both branches of its
    # if/else exec-script split when conviction cannot pick one), never
    # tree truth. merge into one: union the truth each expansion carried
    # instead of letting the linkless shadow win the manifest slot.
    merged_targets = []
    seen_targets = {}
    for target in targets:
        existing = seen_targets.get(target["name"])
        if existing is None:
            seen_targets[target["name"]] = target
            merged_targets.append(target)
            continue
        for unit in target.get("sources", []):
            if unit not in existing["sources"]:
                existing["sources"].append(unit)
        for edge in target.get("link", []):
            if edge not in existing["link"]:
                existing["link"].append(edge)
        for lib in target.get("libraries", []):
            if lib not in existing.setdefault("libraries", []):
                existing["libraries"].append(lib)
        for define in target.get("defines", []):
            if define not in existing.setdefault("defines", []):
                existing["defines"].append(define)
        for key in ("cpp_std", "c_std", "public_defines", "object_refs", "include_dirs"):
            if key in target and key not in existing:
                existing[key] = target[key]
    targets = merged_targets

    # directory-scoped language-level truth: cmake applies the variable as
    # the default for every target created in the directory at creation
    # time — a file-scope scan is exactly that shape. CXX_STANDARD_REQUIRED
    # has no behavioral meaning for the flag emission itself; the standard
    # number is the whole truth the compile line needs (palite sets 20
    # locally against the tree-wide 17 and std::span errors were the cost
    # of the missing edge).
    cxx_std = None
    for std_match in _re.finditer(r'(?im)^\s*set\s*\(\s*CMAKE_CXX_STANDARD\s+"?([0-9]+)', stripped):
        cxx_std = std_match.group(1)
    c_std = None
    for std_match in _re.finditer(r'(?im)^\s*set\s*\(\s*CMAKE_C_STANDARD\s+"?([0-9]+)', stripped):
        c_std = std_match.group(1)
    # C_EXTENSIONS/CXX_EXTENSIONS default ON in cmake — the compile line is
    # the gnu dialect unless the tree explicitly opts out. the difference is
    # load-bearing exactly where the strict spelling hides posix feature
    # macros and the inline keyword: kuba--/zip declares C_STANDARD 90 yet
    # compiles inline and S_IFMT through gnu90, never strict c90.
    c_gnu = not _re.search(r'(?im)^\s*set\s*\(\s*CMAKE_C_EXTENSIONS\s+(?:OFF|NO|FALSE|0)\b', stripped)
    cxx_gnu = not _re.search(r'(?im)^\s*set\s*\(\s*CMAKE_CXX_EXTENSIONS\s+(?:OFF|NO|FALSE|0)\b', stripped)
    for target in targets:
        if cxx_std:
            target.setdefault("cpp_std", f"{'gnu++' if cxx_gnu else 'c++'}{cxx_std}")
        if c_std:
            target.setdefault("c_std", f"{'gnu' if c_gnu else 'c'}{c_std}")

    # target_compile_features is the modern spelling of the same truth:
    # cxx_std_N is a floor, not an exact pin — cmake picks the highest
    # requirement anywhere in the link closure, so a same-file scan takes
    # the maximum spelled for the target itself. capnp's kj declares
    # cxx_std_23 this way and never touches CMAKE_CXX_STANDARD at all.
    for feat_match in _re.finditer(r'(?im)^\s*target_compile_features\s*\(\s*((?:\$\{[A-Za-z0-9_+-]+\}|[A-Za-z0-9_+-])+)([^)]*)\)', stripped):
        feat_target = feat_match.group(1)
        feat_body = feat_match.group(2)
        if feat_target.startswith("$"):
            # variable-spelled target names are the tree's own vocabulary —
            # coro writes target_compile_features(${PROJECT_NAME} ...) where
            # PROJECT_NAME is the project() truth exactly like cmake. the
            # project-scan seeds it in the capture below; unresolvable
            # indirections stay out exactly like everywhere else.
            proj_vars = capture_cmake_variables(text, base_dir=base_dir) if "capture_cmake_variables" in globals() else {}
            ref = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", feat_target)
            resolved = None
            if ref:
                vals = proj_vars.get(ref.group(1)) or []
                if len(vals) == 1 and _re.match(r"^[A-Za-z0-9_+-]+$", vals[0]):
                    resolved = vals[0]
            if resolved is None:
                continue
            feat_target = resolved
        best = 0
        for std_feat in _re.finditer(r'cxx_std_(\d+)', feat_body):
            best = max(best, int(std_feat.group(1)))
        if not best:
            continue
        for target in targets:
            if target.get("name") != feat_target:
                continue
            existing = target.get("cpp_std")
            existing_num = 0
            if existing:
                num_match = _re.search(r'(\d+)', str(existing))
                if num_match:
                    existing_num = int(num_match.group(1))
            if best > existing_num:
                target["cpp_std"] = f"c++{best}"

    if include_interface:
        # zero-source libraries are interface targets in cmake truth — the
        # caller expanding cross-file forwarding chains needs their edges,
        # which per-file expansion cannot see when the consumer lives in a
        # different CMakeLists (abseil's absl_check chain vs libprotobuf).
        return [target for target in targets if target["sources"] or target.get("object_refs") or (target["kind"] != "exe" and target.get("link"))]
    return [target for target in targets if target["sources"] or target.get("object_refs")]

def parse_cmake_configure_files(text: str, preset_vars=None) -> dict:
    """configure_file() extraction — the template-substitution half of
    cmake's configure step. returns {"files": [(input, output)], "vars":
    {name: value}} where vars are the statically-knowable substitutions:
    project(x VERSION a.b.c) decomposes into the PROJECT_VERSION_* family,
    and plain single-token set() constants participate. multi-token and
    computed values stay invisible — a substitution that guessed would
    write a wrong header silently, and configure_file extraction exists
    to make the written file right.

    paths are as spelled in the cmake file, relative to that file's
    directory — rooting is the caller's job, same as target sources."""
    import re as _re

    text = unroll_cmake_foreach(text)
    stripped = _strip_cmake_comments(text)
    variables = {}
    # file(READ path var) is fixed vocabulary: the tree's own version file is
    # static truth at adoption time — libxml2's entire version chain starts
    # exactly here. paths resolve relative to the cmake file's directory,
    # which the caller roots; here relative spellings read relative to cwd,
    # and unreadable files simply yield nothing, staying invisible.
    for match in _re.finditer(r'(?im)^\s*file\s*\(\s*READ\s+"?([^"\s)]+)"?\s+([A-Za-z0-9_+-]+)\s*\)', stripped):
        path, var = match.group(1), match.group(2)
        if path.startswith("$"):
            continue
        try:
            variables[var] = open(path, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
    # string(STRIP x y) — the companion fixed vocabulary of version files.
    for match in _re.finditer(r"(?im)^\s*string\s*\(\s*STRIP\s+\S+\s+([A-Za-z0-9_+-]+)\s*\)", stripped):
        var = match.group(1)
        if var in variables:
            variables[var] = variables[var].strip()
    # if(X MATCHES pattern) carries CMAKE_MATCH_n side effects exactly like
    # string(REGEX MATCH) — libxml2 derives its entire version triple this
    # way, and the set(LIBXML_MAJOR_VERSION ${CMAKE_MATCH_1}) chain inside
    # the region reads the capture verbatim when the side effects never
    # land. scanned before the set() fixpoint so the references resolve.
    for match in _re.finditer(r'(?ims)^\s*if\s*\(\s*(?:\$\{([A-Za-z0-9_+-]+)\}|([A-Za-z0-9_+-]+))\s+MATCHES\s+(?:\[\[(.*?)\]\]|"([^"]+)")', stripped):
        input_var = match.group(1) or match.group(2)
        pattern = match.group(3) if match.group(3) is not None else match.group(4)
        val = variables.get(input_var)
        if val is None or "$" in str(val):
            continue
        try:
            m = _re.search(pattern, str(val))
        except _re.error:
            continue
        if m:
            variables["CMAKE_MATCH_0"] = m.group(0)
            for idx, group in enumerate(m.groups(), start=1):
                if group is not None:
                    variables["CMAKE_MATCH_" + str(idx)] = group
    # the derive-a-name capture runs as a small fixpoint: set() scalars,
    # string(TOUPPER/TOLOWER) derivations and interpolated assignment names
    # feed each other — libzmq's poller selection is the canonical chain:
    #   set(POLLER "epoll")  (inside probe-convicted gates)
    #   string(TOUPPER ${POLLER} UPPER_POLLER)
    #   set(ZMQ_IOTHREAD_POLLER_USE_${UPPER_POLLER} 1)
    # the name being assigned is itself computed, and only the capture
    # knowing every layer lets the cmakedefine lookup find
    # ZMQ_IOTHREAD_POLLER_USE_EPOLL. three passes cover the chain depth of
    # every tree seen; the scans are idempotent so extra passes cost nothing.
    def _expand_interpolated_name(nm):
        ref = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", nm)
        if not ref:
            return nm
        inner = variables.get(ref.group(1))
        if inner is None or "$" in str(inner):
            return nm
        return _expand_interpolated_name(nm[:ref.start()] + str(inner) + nm[ref.end():])

    for _capture_pass in range(3):
        before = len(variables)
        for match in _re.finditer(r'(?im)^\s*string\s*\(\s*(TOUPPER|TOLOWER)\s+"?([^")\s]+)"?\s+([A-Za-z0-9_+-]+)\s*\)', stripped):
            src_tok = match.group(2)
            ref = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", src_tok)
            val = str(variables.get(ref.group(1), "")) if ref else src_tok
            if val and "$" not in val:
                folded = val.upper() if match.group(1).upper() == "TOUPPER" else val.lower()
                variables[match.group(3)] = folded
        for match in _re.finditer(r'(?im)^\s*string\s*\(\s*TIMESTAMP\s+([A-Za-z0-9_+-]+)\s+"?([^")\s]+)"?', stripped):
            # string(TIMESTAMP var fmt) is configure-time truth exactly:
            # cmake stamps the date the configure runs, and adoption IS the
            # configure step — hyperscan's BUILD_DATE wants exactly today.
            # the format specifiers are strftime's own vocabulary, which is
            # what cmake documents, so the evaluation is the same call.
            try:
                import datetime as _dt
                variables[match.group(1)] = _dt.datetime.now().strftime(match.group(2))
            except (ValueError, TypeError):
                pass
        for match in _re.finditer(r"(?im)^\s*set\s*\(\s*([A-Za-z0-9_+${}-]+)\s+([^)]*?)\)", stripped, _re.S):
            body = match.group(2).strip()
            # the cache form — set(VAR value CACHE TYPE "docstring") — puts the
            # metadata after the keyword; the value is what precedes it. pcre2
            # spells every tunable exactly this way (PCRE2_LINK_SIZE "2" CACHE
            # STRING ...), and a scan blind to the form never substitutes the
            # config header the tree generates.
            cache_cut = _re.search(r"\s+CACHE\s+", body)
            if cache_cut:
                body = body[:cache_cut.start()].strip()
            # exactly one layer of quotes strips — cmake's own argument semantics.
            if len(body) >= 2 and body.startswith('"') and body.endswith('"'):
                body = body[1:-1]
            body = body.strip().strip('"')
            # only single-token scalar constants are static truth — slashes are
            # legitimate here exactly because paths are what configure_file
            # output locations are made of (leveldb's include/port). variable
            # REFERENCES participate too when they compose anchors and literals —
            # libyaml's set(config_h ${CMAKE_CURRENT_BINARY_DIR}/include/config.h)
            # is static truth exactly, and the dollar rejection downstream drops
            # whatever substitution could not resolve, so an unresolvable ref
            # costs nothing here.
            if _re.match(r"^[A-Za-z0-9_./+${}-]+$", body):
                name = match.group(1)
                if "${" in name:
                    expanded_name = _expand_interpolated_name(name)
                    if "${" not in expanded_name:
                        name = expanded_name
                if "${" not in name:
                    variables[name] = body
        if len(variables) == before:
            break
    # indirection: a variable whose value is exactly another variable's name
    # resolves once the capture knows the target — set(VERSION ${VERSION})
    # chains are how file(READ) results travel.
    for var, value in list(variables.items()):
        inner = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", value)
        if inner and inner.group(1) in variables:
            variables[var] = variables[inner.group(1)]

    # embedded references inside a scalar value expand recursively — cmake
    # re-scans every expansion result, so set(HS_VERSION ${HS_MAJOR}.x)
    # carries the digits, never the reference spelling (hyperscan's version
    # chain). the recursion cap mirrors the capture fixed point: a cyclic
    # reference settles unresolved instead of looping.
    def _expand_value(val, depth=0):
        if depth > 6 or "${" not in val:
            return val
        def _one(m):
            inner_val = variables.get(m.group(1))
            if inner_val is None or "${" in str(inner_val) and depth > 5:
                return m.group(0)
            if inner_val is None:
                return m.group(0)
            return str(inner_val)
        return _expand_value(_re.sub(r"\$\{([A-Za-z0-9_+-]+)\}", _one, val), depth + 1)
    for var in list(variables):
        value = variables[var]
        if isinstance(value, str) and "${" in value:
            expanded = _expand_value(value)
            if "${" not in expanded:
                variables[var] = expanded

    # project(x VERSION ${VAR}) — the version arrives by indirection in
    # exactly the trees that read it from a file; resolve against the capture.
    proj_text = stripped
    def _subst_known(match):
        return variables.get(match.group(1), match.group(0))
    proj_text = _re.sub(r"\$\{([A-Za-z0-9_+-]+)\}", _subst_known, proj_text)
    proj = _re.search(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_]+)[^)]*?VERSION\s+([0-9]+)\.([0-9]+)(?:\.([0-9]+))?", proj_text, _re.S)
    if proj:
        variables["PROJECT_VERSION_MAJOR"] = proj.group(2)
        variables["PROJECT_VERSION_MINOR"] = proj.group(3)
        variables["PROJECT_VERSION_PATCH"] = proj.group(4) or "0"
        variables["PROJECT_NAME"] = proj.group(1)
        # cmake stamps the project-named family too — project(libssh
        # VERSION 0.12.00) sets libssh_VERSION_MAJOR exactly alongside
        # PROJECT_VERSION_MAJOR, and libssh_version.h.cmake substitutes
        # @libssh_VERSION_MAJOR@ verbatim.
        pname = proj.group(1)
        variables[pname + "_VERSION_MAJOR"] = proj.group(2)
        variables[pname + "_VERSION_MINOR"] = proj.group(3)
        variables[pname + "_VERSION_PATCH"] = proj.group(4) or "0"
        # the project-named directory family rides exactly alongside:
        # project(cpr) defines cpr_SOURCE_DIR/cpr_BINARY_DIR at the project()
        # directory, and cpr's very next line configures its version header
        # through ${cpr_BINARY_DIR}/cpr_generated_includes — without the
        # rewrite the output path stays variable and the configure_file
        # never registers at all. for the top-level project the named and
        # generic anchors are the same directory by cmake's own definition,
        # so the spelled rewrite is exact, not approximate.
        stripped = _re.sub(r"\$\{" + _re.escape(pname) + r"_BINARY_DIR\}", "${PROJECT_BINARY_DIR}", stripped)
        stripped = _re.sub(r"\$\{" + _re.escape(pname) + r"_SOURCE_DIR\}", "${PROJECT_SOURCE_DIR}", stripped)

    files = []
    for match in _re.finditer(r"(?im)^\s*configure_file\s*\((.*?)\)", stripped, _re.S):
        tokens = [tok.strip().strip('"') for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
        if len(tokens) < 2:
            continue
        src, out = tokens[0], tokens[1]
        # the input is in-tree by definition — source-dir prefixes strip,
        # anything still variable stays invisible. the anchors differ in
        # WHERE they root exactly like the output side: CURRENT anchors at
        # the declaring file's directory and stripping is correct, but
        # CMAKE_SOURCE_DIR/PROJECT_SOURCE_DIR anchor at the tree root —
        # libwebsockets declares its private config from lib/CMakeLists.txt
        # against ${PROJECT_SOURCE_DIR}/cmake/lws_config_private.h.in, and a
        # strip that forgets the root anchor re-resolves one level deep and
        # the template never existed. the sentinel round-trips through the
        # same contract the outputs already use.
        for prefix in ("${CMAKE_CURRENT_SOURCE_DIR}/", "${CMAKE_CURRENT_LIST_DIR}/"):
            if src.startswith(prefix):
                src = src[len(prefix):]
                break
        else:
            for prefix in ("${CMAKE_SOURCE_DIR}/", "${PROJECT_SOURCE_DIR}/"):
                if src.startswith(prefix):
                    src = "__clap_root__/" + src[len(prefix):]
                    break
        # cmake writes configure_file outputs into the build tree —
        # ${CMAKE_CURRENT_BINARY_DIR}/x.h is the canonical spelling. clap
        # configures in-tree, so the honest translation drops the
        # build-dir prefix and lands the output next to its input.
        # the binary-dir prefixes differ in WHERE they anchor:
        # CMAKE_CURRENT_BINARY_DIR is the binary dir of the declaring file,
        # PROJECT_BINARY_DIR/CMAKE_BINARY_DIR the tree root — clap configures
        # in-tree, so root-anchored outputs carry the sentinel for the caller
        # to root at the project root instead of the file's directory.
        # catch2's generated-includes/catch2/catch_user_config.hpp must land
        # at the root exactly because its include surface spells
        # $<BUILD_INTERFACE:${PROJECT_BINARY_DIR}/generated-includes>.
        if out.startswith("${CMAKE_CURRENT_BINARY_DIR}/"):
            out = out[len("${CMAKE_CURRENT_BINARY_DIR}/"):]
        else:
            for root_prefix in ("${CMAKE_BINARY_DIR}/", "${PROJECT_BINARY_DIR}/"):
                if out.startswith(root_prefix):
                    out = "__clap_root__/" + out[len(root_prefix):]
                    break
            else:
                # project-named binary dirs — libssh writes
                # ${libssh_BINARY_DIR}/include/libssh/libssh_version.h —
                # anchor at the tree root exactly like PROJECT_BINARY_DIR:
                # cmake creates one binary dir per project() and the
                # top-level one IS the tree root in a single-project build.
                project_binvar = _re.match(r"^\$\{[A-Za-z0-9_+-]+_BINARY_DIR\}/", out)
                if project_binvar:
                    out = "__clap_root__/" + out[project_binvar.end():]
        # variable-held path components resolve statically when the capture
        # knows them — leveldb routes its port header through exactly such a
        # variable (${PROJECT_BINARY_DIR}/${LEVELDB_PORT_CONFIG_DIR}/...).
        # parent-scope scalars participate through the preset: add_subdirectory
        # trees declare path vocabulary at the root and consume it in children —
        # catch2's ${SOURCES_DIR}/catch_user_config.hpp.in is exactly that shape,
        # and a shallow scan blind to inheritance drops the pair silently.
        substitution_vocab = dict(variables)
        for preset_key, preset_values in (preset_vars or {}).items():
            if preset_key not in substitution_vocab and isinstance(preset_values, list) and len(preset_values) == 1:
                substitution_vocab[preset_key] = preset_values[0]
            elif preset_key not in substitution_vocab and isinstance(preset_values, str):
                substitution_vocab[preset_key] = preset_values
        for _pass in range(3):
            substituted = False
            for var, value in substitution_vocab.items():
                for spelling in ("${" + var + "}", "@" + var + "@"):
                    if spelling in out:
                        out = out.replace(spelling, value)
                        substituted = True
                    if spelling in src:
                        src = src.replace(spelling, value)
                        substituted = True
            if not substituted:
                break
        # substitution can surface a build-dir prefix that was hidden inside
        # the variable — libyaml routes the output through
        # set(config_h ${CMAKE_CURRENT_BINARY_DIR}/include/config.h) exactly,
        # so the prefix stripping must re-run after substitution resolves.
        if out.startswith("${CMAKE_CURRENT_BINARY_DIR}/"):
            out = out[len("${CMAKE_CURRENT_BINARY_DIR}/"):]
        else:
            for root_prefix in ("${CMAKE_BINARY_DIR}/", "${PROJECT_BINARY_DIR}/"):
                if out.startswith(root_prefix):
                    out = "__clap_root__/" + out[len(root_prefix):]
                    break
            else:
                # project-named binary dirs — libssh writes
                # ${libssh_BINARY_DIR}/include/libssh/libssh_version.h —
                # anchor at the tree root exactly like PROJECT_BINARY_DIR:
                # cmake creates one binary dir per project() and the
                # top-level one IS the tree root in a single-project build.
                project_binvar = _re.match(r"^\$\{[A-Za-z0-9_+-]+_BINARY_DIR\}/", out)
                if project_binvar:
                    out = "__clap_root__/" + out[project_binvar.end():]
        # the dollar rejection lives AFTER substitution: a variable-held
        # input path (${SOURCES_DIR}/x.h.in — catch2's exact shape) is only
        # invisible when substitution could not resolve it.
        # an empty endpoint is never a real configure pair — foreach-routed
        # copies (libgit2's ${HEADER_RELATIVE}.tmp pipeline) substitute their
        # loop variable away to nothing when the capture cannot enumerate the
        # loop, and emitting input ".tmp" / output "" writes a malformed
        # manifest the builder rightfully refuses. cmake itself errors on
        # exactly these shapes at runtime; the honest static answer is to
        # drop the pair.
        if not src.strip() or not out.strip() or out.startswith("$") or src.startswith("$"):
            continue
        files.append((src, out))
    return {"files": files, "vars": variables}

def scan_find_packages(text: str) -> list:
    """package names a find_package() call requests — the configure-time
    dependency surface of the tree. find_package(X [version] [REQUIRED]
    [MODULE|CONFIG] ...) — the first token is the package, the rest is
    modifiers."""
    import re as _re
    names = []
    # the quoted spelling is cmake-standard too — zmq writes
    # find_package("GnuTLS" 3.6.7), and missing the quote meant the host
    # answer never seeded: the gnutls-absence truth that drives the whole
    # builtin-sha1 cascade depends on exactly this scan seeing the call.
    for match in _re.finditer(r'(?im)^\s*find_package\s*\(\s*"?([A-Za-z0-9_+-]+)', _strip_cmake_comments(text)):
        name = match.group(1)
        if name not in names:
            names.append(name)
    return names


def resolve_find_package_host(name: str) -> bool:
    """the host answer a find module computes procedurally: the library
    and its header both present in the system search space. cmake's
    FindX.cmake modules encode exactly this search — find_library plus
    find_path — and the static host answer is the same filesystem truth:
    a runtime library without its headers (no dev package) is NOT found,
    matching what the real module concludes. the conventional stem is the
    lowercase package name; the curated table carries the mismatches.
    pkg-config knowledge is a second independent witness."""
    import os as _os
    import subprocess as _sp
    key = name.lower()
    entry = find_package_stem_overrides().get(key, (key, key + ".h"))
    lib_stem, header = entry[0], entry[1]
    lib_dirs = ("/usr/lib/x86_64-linux-gnu", "/usr/lib", "/usr/local/lib", "/lib/x86_64-linux-gnu")
    inc_dirs = ("/usr/include", "/usr/local/include")
    lib_hit = any(
        _os.path.exists(_os.path.join(d, f"lib{lib_stem}.so")) or _os.path.exists(_os.path.join(d, f"lib{lib_stem}.a"))
        for d in lib_dirs
    )
    header_hit = any(_os.path.exists(_os.path.join(d, header)) for d in inc_dirs)
    if lib_hit and header_hit:
        return True
    try:
        if _sp.run(["pkg-config", "--exists", lib_stem], capture_output=True, timeout=5).returncode == 0 and header_hit:
            return True
    except (OSError, _sp.TimeoutExpired):
        pass
    return False


def find_package_stem_overrides() -> dict:
    """the package-name → (library stem, probe header) table shared by the
    host resolver and the variable seeding: a found package seeds its
    conventional library variables with the stem so `${ZLIB_LIBRARY}` in a
    target_link_libraries list reads as the system library exactly the way
    the real FindZLIB module would have assigned it."""
    return {
        "zlib": ("z", "zlib.h"),
        # FindOpenSSL is the canonical multi-library module: the link set
        # is the pair, and consumers spelling ${OPENSSL_LIBRARIES} mean
        # both — libevent's openssl archive never resolves RAND_poll
        # without crypto riding along.
        "openssl": ("ssl", "openssl/ssl.h", ["crypto"]),
        "ldap": ("ldap", "ldap.h"),
        "brotli": ("brotlidec", "brotli/decode.h"),
        "libssh2": ("ssh2", "libssh2.h"),
        "libpsl": ("psl", "libpsl.h"),
        "nghttp2": ("nghttp2", "nghttp2/nghttp2.h"),
        "libidn2": ("idn2", "idn2.h"),
        "cares": ("cares", "ares.h"),
        "libpng": ("png", "png.h"),
        "expat": ("expat", "expat.h"),
        "libxml2": ("xml2", "libxml/parser.h"),
        "libcurl": ("curl", "curl/curl.h"),
        "curl": ("curl", "curl/curl.h"),
        # FindBZip2 is standard cmake vocabulary: the library stem is bz2,
        # never the package spelling, and the header carries the zlib-style
        # compression-level API pcre2grep compresses through.
        "bzip2": ("bz2", "bzlib.h"),
        # FindLibLZMA is standard cmake vocabulary: the library stem is
        # lzma, the header xz's liblzma API — libarchive wires its xz
        # filter composition through LIBLZMA_LIBRARIES exactly.
        "liblzma": ("lzma", "lzma.h"),
        "readline": ("readline", "readline/readline.h"),
        "ncurses": ("ncurses", "ncurses.h"),
        # FindIntl is standard cmake vocabulary: the internationalization
        # library is intl where it exists separately, and the header
        # spells libintl.h — glibc folds the functions into libc but the
        # header presence is the truth the module keys on either way.
        "intl": ("intl", "libintl.h"),
    }


def find_package_library_stem(name: str):
    """the library stem a found package seeds into its conventional
    variables, or None when the host resolver would not find it — the stem
    is only meaningful together with presence."""
    if resolve_find_package_host(name):
        return find_package_stem_overrides().get(name.lower(), (name.lower(), ""))[0]
    return None


def find_package_library_stems(name: str):
    """the full library list a found package seeds into <PKG>_LIBRARIES —
    one stem for the single-library modules, the pair for the multi-library
    ones (OpenSSL is ssl+crypto always). None when absent on the host."""
    if not resolve_find_package_host(name):
        return None
    entry = find_package_stem_overrides().get(name.lower())
    if entry is None:
        return [name.lower()]
    stems = [entry[0]]
    if len(entry) > 2:
        stems.extend(entry[2])
    return stems


def rewrite_aux_source_directory(text: str) -> str:
    """aux_source_directory(dir var) is exactly file(GLOB) over the
    directory's own source files in cmake — non-recursive, the fixed
    compile-extension vocabulary. rewriting to the glob spelling lets every
    downstream scan read one vocabulary instead of two; zlog composes its
    whole library through the builtin."""
    import re as _re_aux

    def _expand(match):
        aux_dir = match.group(1).strip().strip('"')
        aux_var = match.group(2).strip().strip('"')
        exts = ("c", "cc", "cpp", "cxx", "c++", "C", "s", "S", "asm")
        patterns = " ".join(f'"{aux_dir}/*.{ext}"' for ext in exts)
        return f"file(GLOB {aux_var} {patterns})"

    return _re_aux.sub(
        r"(?im)^\s*aux_source_directory\s*\(\s*\"?([^\s\")]+)\"?\s+\"?([A-Za-z0-9_+-]+)\"?\s*\)",
        lambda m: _expand(m),
        text,
    )


def rewrite_codegen_accumulator_calls(text: str) -> str:
    """the codegen-accumulator idiom: a function does not execute its
    command argument — it appends `${command}("${target}" args)` as TEXT
    into a variable, writes the variable to a generated script with
    file(WRITE), and include()s that script later (simdjson's
    simdjson_add_props / simdjson_apply_props pair is the canonical shape).
    the include surface then exists only as runtime-generated content,
    invisible to any static scan. the accumulation is upstream-faithful
    text assembly though: rewriting the call sites as direct command
    invocations reproduces exactly what the generated script performs.
    detected generically: a function body that references ${command} (or
    its own first parameter) inside a string being accumulated and never
    invokes it."""
    import re as _re
    # find functions whose body accumulates "${command}(..." into a var
    wrappers = {}
    for fmatch in _re.finditer(r'(?ims)^\s*function\s*\(\s*([A-Za-z0-9_]+)\s+([A-Za-z0-9_]+)\s*\)(.*?)^\s*endfunction', text):
        fname, first_param, body = fmatch.group(1), fmatch.group(2), fmatch.group(3)
        # the reference must be inside an accumulated STRING, not in
        # statement position: a body that invokes ${command}( directly at
        # line start is a genuine dispatch wrapper, and rewriting its call
        # sites would duplicate the invocation. accumulation spells the
        # reference mid-line inside quotes — simdjson's
        # "${content}${command}(\"${target}\" args)" exactly.
        for needle in ("${" + first_param + "}(", "${" + first_param.upper() + "}("):
            idx = body.find(needle)
            while idx != -1:
                line_start = body.rfind("\n", 0, idx) + 1
                prefix = body[line_start:idx].strip()
                if prefix and not prefix.startswith("#"):
                    wrappers[fname.lower()] = first_param
                    break
                idx = body.find(needle, idx + 1)
            if fname.lower() in wrappers:
                break
    if not wrappers:
        return text

    def rewrite(match):
        fname = match.group(1)
        if fname.lower() not in wrappers:
            return match.group(0)
        inner = match.group(2).strip()
        # first token is the command name; the rest are its arguments
        parts = inner.split(None, 1)
        if not parts:
            return match.group(0)
        command = parts[0]
        args = parts[1] if len(parts) > 1 else ""
        if not command.startswith(("target_", "add_", "set_", "include")):
            return match.group(0)
        return "\n" + command + "(" + args + ")\n"

    # the call sites carry the original case — rebuild pattern per-wrapper
    out = text
    for wrapper in wrappers:
        out = _re.sub(r'(?im)^\s*(' + _re.escape(wrapper) + r')\s*\(([^)]*)\)', rewrite, out)
    return out


def splice_cmake_includes(text: str, base_dir, depth: int = 0, seen=None, tree_root=None) -> str:
    """include() is textual inclusion in cmake: the module's statements
    execute inline at the include position. tree-local modules carry the
    variable and option vocabulary the including file dispatches on —
    zstd's AddZstdCompilationFlags decides the ASM feature family, and an
    evaluation that never splices the module reads the whole chain as
    unknown. builtin cmake modules (Check*/Find*/GNUInstallDirs family)
    are intentionally skipped: they are cmake's own machinery, and the
    probe extraction reads their invocation forms directly."""
    import re as _re
    from pathlib import Path as _Path
    if depth >= 6:
        return text
    if seen is None:
        seen = set()
    try:
        base = _Path(base_dir)
    except (TypeError, ValueError):
        return text
    if tree_root is None:
        # the root anchor must be absolute: nested modules re-anchor
        # resolution at their own directory, and a relative root like '.'
        # would silently re-root at every recursion level — protobuf's
        # cmake/libprotobuf.cmake includes
        # ${protobuf_SOURCE_DIR}/src/file_lists.cmake, which only resolves
        # when the anchor survives the nesting.
        tree_root = base.resolve()

    # shallow scalar vocabulary for variable-held include paths: cmake
    # computes include(${X}) targets through ordinary assignments, and the
    # platform-file idiom (wiredtiger's WT_OS_FILE chain selecting
    # cmake/platform/os/linux.cmake) resolves exactly through a lowercase
    # of the host system name. full capture is too expensive for the
    # splice hot path; simple scalars and case derivations cover the
    # idiom family. built lazily — only a variable-held include pays.
    shallow_vars = None

    def shallow_variable_map():
        nonlocal shallow_vars
        if shallow_vars is not None:
            return shallow_vars
        import sys as _sys2
        host = "Windows" if _sys2.platform.startswith("win") else ("Darwin" if _sys2.platform == "darwin" else "Linux")
        vmap = {"CMAKE_SYSTEM_NAME": host}
        for sm in _re.finditer(r'(?im)^\s*set\s*\(\s*"?([A-Za-z0-9_+-]+)"?\s+"?([A-Za-z0-9_./+${}-]{1,200})"?\s*\)', text):
            vmap[sm.group(1)] = sm.group(2)
        for tm in _re.finditer(r'(?im)^\s*string\s*\(\s*(TOUPPER|TOLOWER)\s+"?\$\{([A-Za-z0-9_+-]+)\}"?\s+([A-Za-z0-9_+-]+)\s*\)', text):
            src = vmap.get(tm.group(2))
            if src:
                vmap[tm.group(3)] = src.upper() if tm.group(1) == "TOUPPER" else src.lower()
        # embedded references resolve inside the values themselves —
        # WT_OS_FILE spells "cmake/platform/os/${WT_OS}.cmake".
        for _round in range(4):
            changed = False
            for key, val in list(vmap.items()):
                new = _re.sub(r'\$\{([A-Za-z0-9_+-]+)\}', lambda m: vmap.get(m.group(1), m.group(0)), val)
                if new != val:
                    vmap[key] = new
                    changed = True
            if not changed:
                break
        shallow_vars = vmap
        return vmap

    def resolve(name):
        name = name.strip().strip('"').strip("'")
        # source-dir variables in include paths are the conventional spelling
        # for tree-local modules — protobuf includes
        # ${protobuf_SOURCE_DIR}/cmake/libprotobuf.cmake, and the module it
        # names carries the entire target vocabulary. the generic truth is
        # that *_SOURCE_DIR anchors at the configuring tree's root for every
        # project() the root file drives, and CMAKE_CURRENT_LIST_DIR anchors
        # at the including file's own directory.
        if "${" in name:
            root_str = str(tree_root)
            name = _re.sub(r'\$\{(?:[A-Za-z0-9_]+_)?SOURCE_DIR\}', root_str, name)
            name = name.replace("${CMAKE_CURRENT_LIST_DIR}", str(base))
            name = name.replace("${CMAKE_CURRENT_SOURCE_DIR}", root_str)
        if "${" in name:
            vmap = shallow_variable_map()
            name = _re.sub(r'\$\{([A-Za-z0-9_+-]+)\}', lambda m: vmap.get(m.group(1), m.group(0)), name)
        if not name or name.startswith("$") or "${" in name:
            return None
        candidates = []
        if not name.endswith(".cmake"):
            candidates.append(name + ".cmake")
        candidates.append(name)
        for cand in candidates:
            direct = base / cand
            if direct.is_file():
                return direct
        # tree-local lookup by filename — modules conventionally live in a
        # cmake/ or CMakeModules/ sibling directory. probe the file's own
        # directory first, then walk upward: the including file often sits
        # in a nested subdirectory while the module lives at the root.
        fname = candidates[0].split("/")[-1]
        subs = ("", "cmake", "CMake", "cmake/modules", "build/cmake", "CMakeModules", "cmake/Modules", "modules")
        level = base
        for _ in range(5):
            for sub in subs:
                probe = (level / sub / fname) if sub else (level / fname)
                if probe.is_file():
                    return probe
            if level.parent == level:
                break
            level = level.parent
        return None

    def subst(match):
        name = match.group(2)
        stripped_name = name.strip().strip('"').strip("'")
        upper = stripped_name.upper()
        # the builtin filter applies to bare module names only: a spelled
        # path (cmake/simdjson-props.cmake) is tree-local by construction,
        # and cmake/... prefixes must not collide with the CMAKE* builtin
        # family — simdjson's cmake/simdjson-props.cmake is exactly this shape.
        # an explicitly-spelled extension is a path by construction: builtin
        # modules are always referenced bare, and libwebsockets includes its
        # option vocabulary as CMakeLists-implied-options.txt — the CMAKE
        # prefix filter below would otherwise eat a tree-local file whose
        # name merely starts with the letters CMAKE.
        is_path = "/" in stripped_name or stripped_name.endswith(".cmake") or "." in stripped_name.split("/")[-1]
        if not is_path and upper.startswith(("CHECK", "FIND", "GNU", "CMAKE", "FETCHCONTENT", "EXTERNALPROJECT", "TESTBIGENDIAN", "CPACK")):
            return match.group(0)
        target = resolve(name)
        if target is None:
            return match.group(0)
        key = str(target)
        if key in seen:
            return ""
        seen.add(key)
        try:
            module_text = target.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return match.group(0)
        # CMAKE_CURRENT_LIST_DIR is parse-time truth per FILE: inside the
        # module it means the module's own directory, never the includer's.
        # rewrite it before the merge exactly as cmake evaluates it —
        # open62541's posix.cmake configures its umbrella header from
        # ${CMAKE_CURRENT_LIST_DIR}/posix.h.in, and the includer-anchored
        # reading points at a template that does not exist.
        module_text = module_text.replace("${CMAKE_CURRENT_LIST_DIR}", str(target.parent))
        # return() ends the processing of the file it executes IN — and in
        # an included module that file is the module, never the includer.
        # the guard transform must therefore run before the text merges:
        # applied after splicing, a module's top-level guard reads as the
        # includer's own control flow and everything below the include —
        # wiredtiger's entire configuration past setup_vcpkg.cmake — dies
        # with it.
        module_text = apply_return_guard_semantics(module_text)
        spliced = splice_cmake_includes(module_text, target.parent, depth=depth + 1, seen=seen, tree_root=tree_root)
        return "\n" + spliced + "\n"

    return _re.sub(r'(?im)^(\s*)include\s*\(\s*([^)\s]+)[^)]*\)', subst, text)


def scan_cmake_assigned_names(text: str) -> set:
    """names any set()/option()/dependent-option in the text assigns.

    include() is textual inclusion in cmake: a tree module's assignments
    execute in the same stream as the including file, so conviction
    decisions that need tree-wide visibility scan every file and union.
    """
    stripped = _strip_cmake_comments(text)
    import re as _re
    import sys as _sys
    # assignments inside host-dead regions do not exist on this host —
    # curl's option(USE_WIN32_LDAP ON) inside if(WIN32 AND NOT
    # WINDOWS_STORE) must not protect the name from conviction on linux,
    # or if(NOT USE_WIN32_LDAP) stays forever unknown and the unconditional
    # filter drops the entire ldap chain with it.
    if _sys.platform.startswith("linux"):
        scan_host = {"WIN32": False, "UNIX": True, "APPLE": False, "MSVC": False, "LINUX": True, "CMAKE_C_BYTE_ORDER": "LITTLE_ENDIAN","MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "WINDOWS_STORE": False, "SOLARIS": False}
    elif _sys.platform == "darwin":
        scan_host = {"WIN32": False, "UNIX": True, "APPLE": True, "MSVC": False, "LINUX": False, "MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "WINDOWS_STORE": False, "SOLARIS": False}
    elif _sys.platform.startswith("win"):
        scan_host = {"WIN32": True, "UNIX": False, "APPLE": False, "MSVC": True, "LINUX": False, "MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "WINDOWS_STORE": False, "SOLARIS": False}
    else:
        scan_host = {}
    scan_text = strip_dead_host_regions(stripped, scan_host) if scan_host else stripped
    names = set()
    for match in _re.finditer(r'(?im)^\s*set\s*\(\s*"?([A-Za-z0-9_+-]+)"?', scan_text):
        names.add(match.group(1))
    names.update(parse_cmake_options(scan_text))
    return names


def join_multiline_if_conditions(text: str) -> str:
    """cmake conditions span lines freely — the condition ends at the
    parenthesis balancing the opening one, not at the newline. curl gates
    its TLS backend selection on if(WIN32 OR CURL_USE_SCHANNEL OR ...)
    spelled across five lines, and a line-oriented reader sees a malformed
    region that never evaluates either way. join the continuation lines so
    region logic reads the whole condition; inner content is untouched."""
    import re as _re
    out = []
    lines = text.splitlines(keepends=True)
    i = 0
    while i < len(lines):
        line = lines[i]
        match = _re.match(r'^(\s*)(if|elseif)\s*\((.*)$', line, _re.I)
        if match:
            depth = line.count("(", line.index("(")) - line.count(")", line.index("("))
            if depth > 0:
                joined = line.rstrip("\n")
                j = i + 1
                while j < len(lines) and depth > 0:
                    nxt = lines[j].rstrip("\n")
                    joined += " " + nxt.strip()
                    depth += nxt.count("(") - nxt.count(")")
                    j += 1
                out.append(joined + "\n")
                i = j
                continue
        out.append(line)
        i += 1
    return "".join(out)


def strip_dead_host_regions(text: str, host_constants: dict) -> str:
    """drop if-regions whose condition is decidable from host constants
    alone — bare if(WIN32) / if(NOT WIN32) and compound AND/OR of pure
    host names. cmake executes option() conditionally: an option declared
    inside if(WIN32) does not exist on linux, and a static scan that reads
    the raw text invents it — curl's USE_WIN32_LDAP poisons the entire
    ldap feature chain exactly this way. regions mixing host names with
    anything else stay untouched: conservative is correct here."""
    import re as _re
    lines = text.splitlines(keepends=True)
    out = []
    # stack entries: True region live, False region dead, None undecidable
    stack = []

    def pure_host_value(condition):
        tokens = condition.replace("(", " ").replace(")", " ").split()
        if not tokens:
            return None
        value = None
        op = None
        for token in tokens:
            upper = token.upper()
            if upper in ("AND", "OR"):
                op = upper
                continue
            negated = upper == "NOT"
            if negated:
                continue
            if token not in host_constants:
                return None
            term = host_constants[token]
            # walk back for a preceding NOT by inspecting the raw condition
            if _re.search(r'(?i)\bNOT\s+' + _re.escape(token) + r'\b', condition):
                term = not term
            if value is None:
                value = term
            elif op == "AND":
                value = value and term
            elif op == "OR":
                value = value or term
            else:
                return None
        return value

    for line in lines:
        stripped_line = line.strip()
        if_match = _re.match(r'(?i)if\s*\((.*)\)\s*$', stripped_line)
        elseif_match = _re.match(r'(?i)elseif\s*\((.*)\)', stripped_line)
        if if_match:
            out.append(line)
            stack.append({"decided": pure_host_value(if_match.group(1)), "taken": False, "else": False})
            continue
        if elseif_match and stack:
            top = stack[-1]
            if top["decided"] is not None and not top["else"]:
                if top["taken"]:
                    top["decided"] = False
                else:
                    newv = pure_host_value(elseif_match.group(1))
                    top["decided"] = newv if newv is not None else top["decided"]
                    if newv:
                        top["taken"] = True
            else:
                top["decided"] = None
            out.append(line)
            continue
        if _re.match(r'(?i)else\s*(\(\s*\)\s*)?$', stripped_line) and stack:
            top = stack[-1]
            if top["decided"] is not None:
                top["decided"] = (not top["taken"]) if not top["else"] else top["decided"]
                top["else"] = True
            out.append(line)
            continue
        if _re.match(r'(?i)endif\s*(\(.*\))?\s*$', stripped_line) and stack:
            stack.pop()
            out.append(line)
            continue
        dead = any(frame["decided"] is False for frame in stack)
        if not dead:
            out.append(line)
    return "".join(out)


def evaluate_cmake_options(text: str, preset=None, extra_vars=None, preserve_unknown=False, external_assigned=None, convict_undefined=False, join_multiline=True, known_big_endian=None, probe_var_names=None) -> str:
    """preprocessing pass: option() declarations are cmake's static boolean
    vocabulary, and if(<option>)/if(NOT <option>) blocks gated on them are
    statically evaluable — a false-gated block's targets do not exist in the
    default build, so extracting them writes structure the tree never builds.
    platform conditions (WIN32/UNIX/APPLE/MSVC) and computed expressions stay
    unevaluated: both branches keep voting, which is the honest over-include
    the dedupe and confidence layers already compensate. nesting is handled
    by a simple block counter since cmake's if/endif structure is balanced
    in any file that configures at all."""
    import re as _re
    import sys as _sys

    # the multi-line join is a configure-capture correctness tool: reading
    # curl's five-line TLS-backend condition as one unit lets the capture
    # convict dead chains. in the over-include extraction path it is strictly
    # harmful — a condition that now evaluates drops regions whose source
    # accumulation the honest static read must keep (libevent's regression).
    stripped = join_multiline_if_conditions(_strip_cmake_comments(text)) if join_multiline else _strip_cmake_comments(text)
    # cmake executes option()/set() conditionally: declarations inside a
    # host-dead region do not exist on this host at all — curl's
    # option(USE_WIN32_LDAP ON) inside if(WIN32) is undefined on linux,
    # and a scan of the raw text invents it. strip regions decidable from
    # host constants alone before scanning; undecidable regions stay.
    if _sys.platform.startswith("linux"):
        scan_host = {"WIN32": False, "UNIX": True, "APPLE": False, "MSVC": False, "LINUX": True, "CMAKE_C_BYTE_ORDER": "LITTLE_ENDIAN","MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "WINDOWS_STORE": False, "FREEBSD": False, "NETBSD": False, "OPENBSD": False, "DRAGONFLY": False, "SUNOS": False, "SOLARIS": False, "AIX": False, "HPUX": False, "QNX": False, "HAIKU": False, "AMIGA": False, "BSD": False, "BEOS": False, "OS2": False, "VMS": False}
    elif _sys.platform == "darwin":
        scan_host = {"WIN32": False, "UNIX": True, "APPLE": True, "MSVC": False, "LINUX": False, "MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "WINDOWS_STORE": False, "FREEBSD": False, "NETBSD": False, "OPENBSD": False, "DRAGONFLY": False, "SUNOS": False, "SOLARIS": False, "AIX": False, "HPUX": False, "QNX": False, "HAIKU": False, "AMIGA": False, "BSD": False, "BEOS": False, "OS2": False, "VMS": False}
    elif _sys.platform.startswith("win"):
        scan_host = {"WIN32": True, "UNIX": False, "APPLE": False, "MSVC": True, "LINUX": False, "MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "WINDOWS_STORE": False, "FREEBSD": False, "NETBSD": False, "OPENBSD": False, "DRAGONFLY": False, "SUNOS": False, "SOLARIS": False, "AIX": False, "HPUX": False, "QNX": False, "HAIKU": False, "AMIGA": False, "BSD": False, "BEOS": False, "OS2": False, "VMS": False}
    else:
        scan_host = {}
    scan_text = strip_dead_host_regions(stripped, scan_host) if scan_host else stripped
    options = {}
    # boolean scalars in assignment order: option defaults are canonically
    # variable-held — libuv derives LIBUV_BUILD_FOR_FREERTOS from
    # ${uv__freertos_default}, itself the product of an if/else override
    # idiom. last-wins is the honest approximation for exactly that idiom:
    # the else-arm assigns the default, and the default is what the option
    # wants. only single-token boolean literals close the form — cache
    # declarations and computed values stay out.
    bool_scalars = {}
    for bs_match in _re.finditer(r'(?im)^\s*set\s*\(\s*"?([A-Za-z0-9_+-]+)"?\s+(ON|OFF|TRUE|FALSE|YES|NO|1|0)\s*\)\s*$', scan_text):
        bool_scalars[bs_match.group(1)] = bs_match.group(2).upper() in ("ON", "TRUE", "YES", "1")
    for match in _re.finditer(r"(?im)^\s*option\s*\(\s*([A-Za-z0-9_]+)\s+(?:\"[^\"]*\"(?:\s+|\s*\)))?(ON|OFF|TRUE|FALSE|YES|NO|1|0|\$\{[A-Za-z0-9_]+\})?", scan_text):
        raw_default = match.group(2)
        if raw_default is None:
            # option(X "doc") with no value at all — cmake's own semantics
            # default the knob to OFF exactly (xz's ENABLE_SMALL spells the
            # form with a line-continuation docstring and nothing after).
            options.setdefault(match.group(1), False)
            continue
        var_ref = _re.match(r"^\$\{([A-Za-z0-9_]+)\}$", raw_default)
        if var_ref:
            ref_name = var_ref.group(1)
            if ref_name not in bool_scalars:
                continue
            options[match.group(1)] = bool_scalars[ref_name]
        else:
            value = raw_default.upper()
            options[match.group(1)] = value in ("ON", "TRUE", "YES", "1")
    # the cache-bool spelling is the same knob in another dialect —
    # set(X OFF CACHE BOOL ...) declares a boolean configuration default
    # exactly like option(X ... OFF). expat's shy-set idiom resolves to
    # this shape once user macros inline.
    # only depth-0 assignments: a cache-bool set inside a conditional region
    # executes conditionally in cmake, and scanning it as a fact poisons the
    # very gate that decides whether the region lives — curl's
    # set(CURL_DISABLE_LDAP ON CACHE BOOL "" FORCE) inside if(NOT
    # CURL_DISABLE_LDAP) dead-drops its own enclosing chain when read
    # unconditionally. conditional cache assignments still capture properly
    # through the evaluated text; the scan's job is the unconditional
    # declaration vocabulary only.
    scan_depth = 0
    for scan_line in scan_text.splitlines():
        if _re.match(r'(?im)^\s*if\s*\(', scan_line):
            scan_depth += 1
        elif _re.match(r'(?im)^\s*endif\s*\(', scan_line) or _re.match(r'(?im)^\s*endif\s*$', scan_line):
            scan_depth = max(0, scan_depth - 1)
        if scan_depth == 0:
            cb_match = _re.match(r'(?i)^\s*set\s*\(\s*"?([A-Za-z0-9_]+)"?\s+"?(ON|OFF|TRUE|FALSE|YES|NO|1|0)"?\s+"?CACHE"?\s+"?BOOL"?', scan_line)
            if cb_match:
                value = cb_match.group(2).upper()
                options.setdefault(cb_match.group(1), value in ("ON", "TRUE", "YES", "1"))

    # cmake_dependent_option(NAME "doc" default "condition" force) is fixed
    # cmake module vocabulary: when the condition holds the option takes its
    # normal default, otherwise the forced value. every input lives in the
    # option space itself, so the answer is static — libxml2 declares half
    # its feature surface this way, and the macro spans lines canonically.
    # the condition's semicolons are cmake's AND inside this idiom exactly.
    # host platform constants are the vocabulary dependent conditions
    # evaluate against — glfw's GLFW_BUILD_WIN32 gates on "WIN32" exactly,
    # and the host truth is the same constants the dead-region strip used.
    for host_name, host_value in scan_host.items():
        options.setdefault(host_name, host_value)
    dep_options = []
    for match in _re.finditer(r'(?ims)cmake_dependent_option\s*\(\s*([A-Za-z0-9_]+)\s+"[^"]*"\s+(ON|OFF|TRUE|FALSE|YES|NO|1|0)\s+"([^"]+)"\s+(ON|OFF|TRUE|FALSE|YES|NO|1|0)\s*\)', scan_text):
        dep_options.append((match.group(1), match.group(2).upper() in ("ON", "TRUE", "YES", "1"), match.group(3), match.group(4).upper() in ("ON", "TRUE", "YES", "1")))
    for _dep_round in range(4):
        dep_changed = False
        for dep_name, dep_default, dep_cond, dep_force in dep_options:
            if dep_name in options:
                continue
            terms = [t.strip() for t in dep_cond.split(";") if t.strip()]
            term_values = []
            for term in terms:
                term_neg = term.upper().startswith("NOT ")
                term_name = term[4:].strip() if term_neg else term
                if term_name in options:
                    term_values.append((not options[term_name]) if term_neg else options[term_name])
                else:
                    term_values.append(None)
            if any(v is False for v in term_values):
                options[dep_name] = dep_force
                dep_changed = True
            elif all(v is True for v in term_values):
                options[dep_name] = dep_default
                dep_changed = True
        if not dep_changed:
            break

    if preset:
        # directory-scope inheritance: options declared in the root
        # CMakeLists are visible in add_subdirectory children — cmake's own
        # scoping rule. cmake truth on precedence: option() is a no-op when
        # the variable already exists — the first executed declaration
        # creates the cache entry and later declarations cannot move it.
        # the preset carries exactly those already-executed values, so it
        # wins over anything the region-blind scan re-reads — libzmq's
        # else-arm option(ENABLE_WS OFF) never executes on a git checkout,
        # yet the scan read it last-wins and poisoned the inherited ON.
        merged = dict(options)
        for preset_key, preset_value in preset.items():
            merged[preset_key] = preset_value
        options = merged
    # cache-string scalars are the other half of cmake's option vocabulary:
    # set(EXPAT_CHAR_TYPE "char" CACHE STRING ...) is a string-valued
    # configuration knob with a default the if(STREQUAL) chain evaluates
    # against. scanning the literal form recovers exactly the defaults a
    # configure run would start from.
    string_vars = {}
    for match in _re.finditer(r'(?im)^\s*set\s*\(\s*"?([A-Za-z0-9_+-]+)"?\s+"?([A-Za-z0-9_.+-]+)"?\s+"?CACHE"?\s', stripped):
        string_vars.setdefault(match.group(1), match.group(2))
    # execute_process(COMMAND getconf X ... OUTPUT_VARIABLE var) — getconf is
    # fixed POSIX vocabulary, a read-only query of host configuration
    # constants, and evaluation IS the configure step: the answer is host
    # truth exactly like if(EXISTS). libzmq's cacheline autodetect
    # (LEVEL1_DCACHE_LINESIZE feeding the STREQUAL/EQUAL fallback chain) is
    # the canonical consumer — without the value the chain convicts backwards
    # and platform.hpp emits without ZMQ_CACHELINE_SIZE. a failed or empty
    # query yields the empty string, exactly what cmake assigns.
    import subprocess as _sp
    for match in _re.finditer(r'(?ims)\bexecute_process\s*\(\s*COMMAND\s+getconf\s+([A-Za-z0-9_]+)[^)]*?OUTPUT_VARIABLE\s+"?([A-Za-z0-9_+-]+)"?', stripped):
        if match.group(2) in string_vars:
            continue
        try:
            got = _sp.run(["getconf", match.group(1)], capture_output=True, timeout=10)
            string_vars[match.group(2)] = got.stdout.decode(errors="ignore").strip() if got.returncode == 0 else ""
        except (OSError, _sp.TimeoutExpired):
            string_vars[match.group(2)] = ""

    # set(X CACHE PATH "doc") — the valueless cache declaration: cmocka's
    # platform-include knob is exactly this shape. cmake semantics: the
    # variable exists but is empty unless the user sets it, and emptiness
    # is false in if(). without this fact the branch survives evaluation
    # and the flat over-include sweeps its contents into extraction.
    empty_cache_vars = set()
    for match in _re.finditer(r'(?im)^\s*set\s*\(\s*"?([A-Za-z0-9_+-]+)"?\s+CACHE\s+(?:STRING|BOOL|PATH|FILEPATH|INTERNAL)\s', stripped):
        empty_cache_vars.add(match.group(1))

    # test_big_endian(VAR) is fixed cmake vocabulary with target truth:
    # every target clap cross-compiles to today is little-endian, so the
    # variable it names evaluates false — expat's BYTEORDER selection is
    # the canonical consumer. when a big-endian target ever lands this
    # becomes target-derived instead of hardcoded.
    big_endian_vars = set(known_big_endian or ())
    for match in _re.finditer(r"(?im)^\s*test_big_endian\s*\(\s*([A-Za-z0-9_]+)", stripped):
        big_endian_vars.add(match.group(1))

    # no early return when options are empty: host platform constants
    # evaluate regardless, and files like libuv's carry if(WIN32) without
    # a single option() in sight.

    import sys as _sys

    # host platform constants — adoption is a host-local operation (the same
    # honesty the pkg-config resolution documents): the written manifest is
    # the host build exactly, and cross-compilation adaptation belongs to
    # the review step, which is what review is for. an unevaluated platform
    # conditional would sweep both branches into every target — win32 and
    # unix sources compiled together build nothing anywhere.
    if _sys.platform.startswith("linux"):
        host_constants = {"WIN32": False, "UNIX": True, "APPLE": False, "MSVC": False, "LINUX": True, "CMAKE_C_BYTE_ORDER": "LITTLE_ENDIAN","CMAKE_USE_WIN32_THREADS_INIT": False, "CMAKE_USE_PTHREADS_INIT": True, "MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "FREEBSD": False, "NETBSD": False, "OPENBSD": False, "DRAGONFLY": False, "SUNOS": False, "SOLARIS": False, "AIX": False, "HPUX": False, "QNX": False, "HAIKU": False, "AMIGA": False, "BSD": False, "BEOS": False, "OS2": False, "VMS": False, "CMAKE_C_COMPILER_TARGET": False}
    elif _sys.platform == "darwin":
        host_constants = {"WIN32": False, "UNIX": True, "APPLE": True, "MSVC": False, "LINUX": False, "CMAKE_USE_WIN32_THREADS_INIT": False, "CMAKE_USE_PTHREADS_INIT": True, "MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "FREEBSD": False, "NETBSD": False, "OPENBSD": False, "DRAGONFLY": False, "SUNOS": False, "SOLARIS": False, "AIX": False, "HPUX": False, "QNX": False, "HAIKU": False, "AMIGA": False, "BSD": False, "BEOS": False, "OS2": False, "VMS": False, "CMAKE_C_COMPILER_TARGET": False}
    elif _sys.platform.startswith("win"):
        host_constants = {"WIN32": True, "UNIX": False, "APPLE": False, "MSVC": True, "LINUX": False, "CMAKE_USE_WIN32_THREADS_INIT": True, "CMAKE_USE_PTHREADS_INIT": False, "MINGW": False, "CYGWIN": False, "MSYS": False, "ANDROID": False, "FREEBSD": False, "NETBSD": False, "OPENBSD": False, "DRAGONFLY": False, "SUNOS": False, "SOLARIS": False, "AIX": False, "HPUX": False, "QNX": False, "HAIKU": False, "AMIGA": False, "BSD": False, "BEOS": False, "OS2": False, "VMS": False, "CMAKE_C_COMPILER_TARGET": False}
    else:
        host_constants = {}
    for be_var in big_endian_vars:
        host_constants[be_var] = False

    # every name the text assigns anywhere: cmake reads an undefined
    # variable in if() as false — definitional, not a guess — and a name no
    # set()/option()/dependent-option in the entire text ever assigns is
    # undefined at every point of it. probe-backed HAVE_ names stay out of
    # this conviction: they answer at build time and the over-include is
    # what keeps their units visible when extraction has a gap.
    assigned_names = set()
    for match in _re.finditer(r'(?im)^\s*set\s*\(\s*"?([A-Za-z0-9_+-]+)"?', scan_text):
        assigned_names.add(match.group(1))
    # foreach loop variables are bindings, not variables: inside a rolled
    # loop they have no static value at all, and every test against the
    # literal name must stay unknown. unrolled iterations substitute the
    # value textually, so protection here costs nothing exact.
    loop_variables = set()
    for match in _re.finditer(r'(?im)^\s*foreach\s*\(\s*([A-Za-z0-9_]+)', scan_text):
        loop_variables.add(match.group(1))
    # cmake_dependent_option IS an assignment of its name even when the
    # condition cannot statically resolve — convicting the name as
    # never-assigned would misread a declared configuration knob as
    # undefined: libuv's LIBUV_BUILD_TESTS depends on a STREQUAL chain the
    # static vocabulary honestly cannot answer, and the knob exists in the
    # configure exactly as cmake declares it.
    for match in _re.finditer(r'(?ims)cmake_dependent_option\s*\(\s*([A-Za-z0-9_]+)', scan_text):
        assigned_names.add(match.group(1))
    assigned_names.update(options)
    if extra_vars:
        assigned_names.update(extra_vars)
    if external_assigned:
        # include() is textual inclusion in cmake — a tree module's
        # assignments execute in the same stream, and a per-file scan that
        # cannot see them must not convict the names they own.
        assigned_names.update(external_assigned)

    def eval_condition(expr):
        """statically evaluate the simple conditional forms, or None when
        the expression is beyond the static vocabulary."""
        expr = strip_outer_parens(expr.strip())
        # nested variable indirection IS cmake truth: if(NOT ${${AML_IF}})
        # expands the inner reference first, and the expansion is the name
        # of the variable the outer reference reads — fmt's module-library
        # wrapper dispatches its entire source selection through exactly
        # this shape. iterative innermost-first expansion reproduces it:
        # the name pattern cannot match across a nested $, so the first
        # match is always the innermost reference. only simple literal
        # values substitute — a multi-token expansion is beyond the static
        # vocabulary and stays unknown honestly.
        # only true nesting triggers the expansion: a flat ${VERSION} is a
        # reference the downstream comparison machinery deliberately reads
        # by NAME (the MATCHES lookup needs the variable, not its value),
        # and expanding it would destroy the form.
        for _nest_round in range(4):
            if not _re.search(r"\$\{\$\{", expr):
                break
            nest_match = _re.search(r"\$\{([A-Za-z0-9_]+)\}", expr)
            if not nest_match:
                break
            nest_name = nest_match.group(1)
            nest_value = None
            if extra_vars and nest_name in extra_vars:
                nest_value = extra_vars[nest_name]
            elif nest_name in options:
                nest_value = options[nest_name]
            if nest_value is None:
                break
            if isinstance(nest_value, bool):
                nest_text = "ON" if nest_value else "OFF"
            else:
                nest_text = str(nest_value).split(";")[0]
            if not _re.match(r"^[A-Za-z0-9_.+-]+$", nest_text):
                break
            expr = expr[:nest_match.start()] + nest_text + expr[nest_match.end():]
            expr = strip_outer_parens(expr.strip())
        # compound dispatch is top-level only: an OR nested inside
        # parentheses is one operand of the outer expression, and splitting
        # on it strands the NOT/grouping structure — NOT (A OR B) evaluates
        # the group first, exactly like cmake.
        if len(split_top_level(expr, "OR")) > 1 or len(split_top_level(expr, "AND")) > 1:
            return eval_compound(expr)
        negated = False
        not_match = _re.match(r"(?i)^NOT\s+(.+)$", expr)
        if not_match:
            negated = True
            expr = strip_outer_parens(not_match.group(1).strip())
            if len(split_top_level(expr, "OR")) > 1 or len(split_top_level(expr, "AND")) > 1:
                value = eval_compound(expr)
                return (not value) if (negated and value is not None) else value
        # the DEFINED test: in a fresh default configure nothing is
        # pre-defined, so DEFINED is false unless the fixpoint facts or the
        # option vocabulary already know the name — expat's shy-set macro
        # dispatches on exactly this test.
        # if(EXISTS path) — cmake evaluates this against the HOST filesystem
        # at configure time, and adoption IS the configure step: the answer
        # is static truth, not approximation. curl's CA-path autodetect chain
        # (/etc/ssl/certs and family) resolves exactly this way. paths with
        # variables stay unknown — those depend on configure-time computation.
        exists_match = _re.match(r'(?i)^EXISTS\s+"?([^"\s]+)"?$', expr)
        if exists_match and "$" not in exists_match.group(1):
            import os as _os
            value = _os.path.exists(exists_match.group(1))
            return (not value) if negated else value
        defined_env_match = _re.match(r'(?i)^DEFINED\s+"?ENV\{([A-Za-z0-9_]+)\}"?$', expr)
        if defined_env_match:
            import os as _os_env
            value = defined_env_match.group(1) in _os_env.environ
            return (not value) if negated else value
        defined_match = _re.match(r'(?i)^DEFINED\s+"?(?:CACHE\{)?([A-Za-z0-9_]+)\}?"?$', expr)
        if defined_match:
            name = defined_match.group(1)
            # cmake's DEFINED is order-dependent and a static extraction
            # cannot know it in general — but the dominant real-world shape
            # is the shy-set/override idiom asking "did the user or a prior
            # configure define this", whose fresh-default-configure answer
            # is no. only pre-existing vocabulary counts: options declared
            # in this very file and host constants. same-file set() facts
            # deliberately do not — they are exactly what the test guards.
            known = name in options or name in host_constants
            value = bool(known)
            return (not value) if negated else value
        # X IN_LIST Y — cmake's list membership test. after foreach
        # unrolling the left side is canonically a literal (xz tests every
        # encoder name against SUPPORTED_FILTERS exactly this way); the
        # right side is a variable whose list value the fixpoint facts
        # carry semicolon-joined. unknown membership stays unknown —
        # over-inclusion is safer than a guessed drop. the loop variable of
        # a ROLLED foreach is a binding, not a variable: the literal name
        # is never the iterated value, so membership tests against it convict
        # every iteration falsely — xz's encoder loop died exactly here.
        # EXISTS path — a filesystem truth at configure time. adoption
        # configures in-tree, so ${CMAKE_CURRENT_SOURCE_DIR} anchors at the
        # tree root exactly the way the configure output layout already
        # resolves, and a pre-generated artifact either ships with the
        # checkout or it does not — xz's po/uk.gmo test is the canonical
        # shape, and the answer decides the NLS cascade honestly.
        exists_match = _re.match(r'^EXISTS\s+"?([^"\s]+)"?$', expr)
        if exists_match:
            import os as _os_exists
            probe_path = exists_match.group(1)
            for prefix_var, anchor in (("${CMAKE_CURRENT_SOURCE_DIR}/", ""), ("${CMAKE_SOURCE_DIR}/", ""), ("${PROJECT_SOURCE_DIR}/", "")):
                if probe_path.startswith(prefix_var):
                    probe_path = anchor + probe_path[len(prefix_var):]
                    break
            if "$" not in probe_path:
                value = _os_exists.path.exists(probe_path)
                return (not value) if negated else value
            return None
        inlist_match = _re.match(r'^"?(\$\{)?([A-Za-z0-9_+.-]+)\}?"?\s+IN_LIST\s+([A-Za-z0-9_+-]+)$', expr)
        if inlist_match and inlist_match.group(2) in loop_variables:
            return None
        if inlist_match:
            needle = inlist_match.group(2)
            list_var = inlist_match.group(3)
            haystack = None
            if extra_vars and list_var in extra_vars:
                haystack = extra_vars[list_var]
            if haystack is None and list_var in options:
                # the list variable is a variable however it was declared —
                # a cache-declared list (xz's DECODERS/ENCODERS vocabulary
                # arrives exactly this way, seeded through the preset before
                # any line executes) answers membership identically to a
                # same-file set(). restricting the lookup to sequential
                # facts convicted every IN_LIST test against cache vocabulary
                # unknown, and xz's decoder regions died in the pass that was
                # supposed to convict them true.
                haystack = options[list_var]
            if haystack is not None:
                if isinstance(haystack, (list, tuple)):
                    # adoption's vocabulary travels list-wrapped — the preset
                    # seed and the probe facts both — and str() on the
                    # container decorates every member with brackets and
                    # quotes no needle ever matches.
                    members = [str(piece) for piece in haystack if str(piece)]
                else:
                    members = [piece for piece in _re.split(r"[;\s]+", str(haystack)) if piece]
                value = needle in members
                return (not value) if negated else value
            return None
        # plain variable reference, optionally ${}-wrapped
        var_match = _re.match(r"^(?:\$\{)?([A-Za-z0-9_]+)\}?$", expr)
        if var_match:
            name = var_match.group(1)
            value = None
            # assignments shadow options exactly the way cmake scoping works:
            # a set() after option() creates the normal variable every later
            # if() reads — xz's ENABLE_NLS cascade (option ON, then set OFF
            # inside the gettext-missing branch) only resolves when the
            # assignment wins the lookup over the cache entry.
            if extra_vars and name in extra_vars:
                value = extra_vars[name]
            elif name in options:
                value = options[name]
            elif name in host_constants:
                value = host_constants[name]
            if value is None:
                # cmake's boolean constants are not variable lookups — the
                # constant interpretation governs whenever no variable of
                # the spelling is defined, and convicting the spelling as
                # undefined inverted every literal region macro inlining
                # produces: libevent's add_sample_prog(ON ...) expands to
                # if (ON) target_link_libraries(... event_openssl), and the
                # true body dropped wholesale instead of revealing the edge.
                upper_constant = name.upper()
                if upper_constant in ("ON", "TRUE", "YES", "Y") or (upper_constant.isdigit() and upper_constant != "0"):
                    value = True
                elif upper_constant in ("OFF", "FALSE", "NO", "N", "IGNORE") or upper_constant == "0":
                    value = False
            if value is not None and not isinstance(value, bool):
                # the false spellings are cmake's own: OFF/FALSE/NO/0/empty
                # and anything ending -NOTFOUND. preset values arrive as
                # adoption's list-wrapped scalars (["0"] is how probe facts
                # travel), and a bare non-empty list is truthy in python
                # regardless of what the scalar inside it says — the false
                # scalar must decide, never the container.
                raw_value = value
                if isinstance(raw_value, (list, tuple)):
                    raw_value = ";".join(str(piece) for piece in raw_value)
                raw_upper = str(raw_value).strip().strip('"').upper()
                value = raw_upper not in ("OFF", "FALSE", "NO", "0", "", "N", "IGNORE") and not raw_upper.endswith("-NOTFOUND")
            if value is None and name in empty_cache_vars:
                value = False
            # probe-shaped HAVE_ names stay exempt exactly to the extent
            # they are genuine probe vocabulary: the probe answers at build
            # time, and a name the extraction actually captured carries its
            # answer in the facts. a HAVE_ name outside the vocabulary is
            # ordinary derived state whose absence is cmake's own
            # undefined-is-false — libzip's HAVE_COMMONCRYPTO family is
            # set() conditionally, never any probe's result variable, and
            # wiredtiger's HAVE_BUILTIN_EXTENSION_IAA phantom guard is a
            # config_bool option no probe ever answers.
            # the vocabulary being EMPTY-but-present is positive knowledge:
            # the probe scan ran and found nothing, so no probe can answer
            # anything and every HAVE_ guard reads exactly as the real
            # configure reads it — expat's if(NOT HAVE_OFF_T) compat shim
            # executes in a probe-less tree precisely because cmake's own
            # execution takes it. only a None vocabulary — the scan itself
            # never ran — keeps the conservative unknown.
            probe_shaped = name.startswith("HAVE_") or "_HAVE_" in name
            if probe_var_names is not None:
                have_exempt = probe_shaped and name in probe_var_names
            else:
                have_exempt = probe_shaped
            # the _FOUND shape discriminates identically: scan_find_packages
            # seeds an answer for every find_package() the tree calls, so in
            # an answering world the vocabulary is exact — a _FOUND name
            # outside it was never even requested. libzip's
            # WINDOWS_CRYPTO_FOUND is the canonical case: not a find_package
            # result at all, just a literal set() inside if(WIN32) — on
            # linux it is undefined in the real configure, and the unknown
            # arm before the true one is what jammed the whole backend
            # chain open.
            found_shaped = name.endswith("_FOUND")
            if probe_var_names is not None:
                found_exempt = found_shaped and name in probe_var_names
            else:
                found_exempt = found_shaped
            # the assigned_names shield exists for scan-order evaluation,
            # where a set() below the condition has not executed yet. in a
            # probe-answering world the sequential walk IS position-correct
            # — a later assignment threads forward before the region
            # evaluates — so the shield only protects the stale static
            # evidence: libzip's HAVE_WINDOWS_CRYPTO is set() inside the
            # parent's if(WIN32), dead on this host, and the static presence
            # of that assignment is exactly what kept every backend arm
            # undecided.
            facts_complete = probe_var_names is not None
            if value is None and (convict_undefined and not have_exempt
                    and not found_exempt and (facts_complete or name not in assigned_names)):
                # cmake truth: an undefined variable in if() is false by
                # definition, and a name the entire text never assigns is
                # undefined everywhere in it — libxml2's if(LIBXML2_WITH_X)
                # family inside the one-zero loop convicts exactly here.
                value = False
            if value is not None:
                return (not value) if negated else value
        # string comparisons against host-system variables —
        # if(CMAKE_SYSTEM_NAME STREQUAL "AIX") is how unix variants gate
        # their per-OS units, and the host answer is static truth for a
        # host-local adoption.
        if _sys.platform.startswith("linux"):
            host_system_name = "Linux"
        elif _sys.platform == "darwin":
            host_system_name = "Darwin"
        elif _sys.platform.startswith("win"):
            host_system_name = "Windows"
        else:
            host_system_name = None
        # operands quote optionally on both sides and the right side may be
        # EMPTY — curl's if(NOT CURL_CA_EMBED STREQUAL "") is the canonical
        # shape, an empty-string comparison is ordinary cmake vocabulary,
        # and a match requiring a non-empty pattern left the whole expression
        # unevaluated: every empty-default cache string convicted truthy.
        lit_cmp = _re.match(r'^(?:"([^"]*)"|(\S+))\s+(STREQUAL|MATCHES)\s+(?:"([^"]*)"|(\S+))$', expr)
        if lit_cmp and lit_cmp.group(1) is not None:
            # literal-against-literal comparison — the guard-clause idiom
            # if(("${depends}" STREQUAL "") ...) reaches evaluation with the
            # parameter already substituted, so both sides are literals and
            # the answer is pure text truth. empty-string literals are the
            # canonical shape: the empty dependency list IS the point.
            left = lit_cmp.group(1) if lit_cmp.group(1) is not None else lit_cmp.group(2)
            right = lit_cmp.group(4) if lit_cmp.group(4) is not None else lit_cmp.group(5)
            if right is None:
                right = ""
            if not left.startswith("$"):
                if lit_cmp.group(3) == "STREQUAL":
                    value = left == right
                else:
                    try:
                        value = bool(_re.search(right, left))
                    except _re.error:
                        return None
                return (not value) if negated else value
        cmp_match = _re.match(r'^"?(\$\{)?([A-Za-z0-9_]+)\}?"?\s+(STREQUAL|MATCHES|EQUAL|LESS|GREATER|LESS_EQUAL|GREATER_EQUAL)\s+"?([^"\s]*)"?$', expr)
        if cmp_match and host_system_name is not None:
            is_ref = cmp_match.group(1) is not None
            var, op, pattern = cmp_match.group(2), cmp_match.group(3), cmp_match.group(4)
            # bracket-argument quoting is cmake's own spelling for regex-heavy
            # patterns — [[([0-9]+)\.([0-9]+)]] carries the brackets as
            # QUOTES, not as regex character classes, and feeding them to the
            # engine unmodified both warns (nested set) and matches nothing.
            if pattern.startswith("[[") and pattern.endswith("]]" ):
                pattern = pattern[2:-2]
            # CMAKE_SYSTEM_PROCESSOR is host truth exactly like the system
            # name — zstd gates its amd64 asm unit on MATCHES against it.
            import platform as _platform
            host_processor = _platform.machine() or ""
            if var == "CMAKE_SYSTEM_PROCESSOR":
                if op == "STREQUAL":
                    value = host_processor == pattern
                else:
                    try:
                        value = bool(_re.search(pattern, host_processor))
                    except _re.error:
                        return None
                return (not value) if negated else value
            if var == "CMAKE_SYSTEM_NAME":
                if op == "STREQUAL":
                    value = host_system_name == pattern
                else:
                    try:
                        value = bool(_re.search(pattern, host_system_name))
                    except _re.error:
                        return None
                return (not value) if negated else value
            if var in ("CMAKE_C_COMPILER_ID", "CMAKE_CXX_COMPILER_ID"):
                # the pinned toolchain is zig cc — clang in driver truth —
                # and the manifest's compile lines are exactly that driver.
                # libssh2's visibility chain (clang → visibility attribute,
                # SunPro → __global) is the canonical consumer: an
                # unevaluated chain corrupts the flat capture last-wins.
                host_compiler_id = "Clang"
                if op == "STREQUAL":
                    value = host_compiler_id == pattern
                else:
                    try:
                        value = bool(_re.search(pattern, host_compiler_id))
                    except _re.error:
                        return None
                return (not value) if negated else value
            elif extra_vars and var in extra_vars:
                if op == "STREQUAL":
                    value = extra_vars[var] == pattern
                else:
                    try:
                        value = bool(_re.search(pattern, extra_vars[var]))
                    except _re.error:
                        return None
                return (not value) if negated else value
            elif var in string_vars:
                # cache-string scalars evaluate the same way —
                # if(EXPAT_CHAR_TYPE STREQUAL "char") is the option chain
                # deciding expat's unicode defines.
                if op in ("EQUAL", "LESS", "GREATER", "LESS_EQUAL", "GREATER_EQUAL"):
                    # numeric comparison family — cmake's EQUAL is arithmetic,
                    # not string equality. both sides must be integers for a
                    # static answer; anything else stays unknown.
                    try:
                        lhs_num = int(string_vars[var])
                        rhs_num = int(pattern)
                        value = {
                            "EQUAL": lhs_num == rhs_num,
                            "LESS": lhs_num < rhs_num,
                            "GREATER": lhs_num > rhs_num,
                            "LESS_EQUAL": lhs_num <= rhs_num,
                            "GREATER_EQUAL": lhs_num >= rhs_num,
                        }[op]
                    except (ValueError, TypeError):
                        return None
                elif op == "STREQUAL":
                    value = string_vars[var] == pattern
                else:
                    try:
                        value = bool(_re.search(pattern, string_vars[var]))
                    except _re.error:
                        return None
                return (not value) if negated else value
            else:
                # cmake truth: an undefined variable in a string comparison
                # expands to the empty string — if(CACHE STREQUAL "CACHE")
                # is the shy-set macro's misuse guard, and the empty answer
                # is what a fresh configure evaluates. probe-backed names
                # stay out of this: they answer at build time, never in a
                # configure-time string comparison.
                if is_ref:
                    return None
                if var not in ("HAVE_",) and not var.startswith("HAVE_"):
                    # cmake if() truth: an unquoted word that names no
                    # defined variable evaluates as the LITERAL string of
                    # its own spelling — if(CACHE STREQUAL "CACHE") in the
                    # shy-set misuse guard is true precisely because the
                    # parameter expanded to the word CACHE.
                    if op == "STREQUAL":
                        value = var == pattern
                    else:
                        try:
                            value = bool(_re.search(pattern, var))
                        except _re.error:
                            return None
                    return (not value) if negated else value
        return None

    def strip_outer_parens(expr):
        """balanced outer parentheses are grouping, not content —
        if((A) OR (B)) evaluates the inner disjunction exactly."""
        expr = expr.strip()
        while expr.startswith("(") :
            depth = 0
            balanced_outer = True
            for pos, ch in enumerate(expr):
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0 and pos != len(expr) - 1:
                        balanced_outer = False
                        break
            if balanced_outer and depth == 0:
                expr = expr[1:-1].strip()
            else:
                break
        return expr

    def split_top_level(expr, keyword):
        """OR/AND split at paren depth zero only — cmake's own grouping
        semantics: a compound inside parentheses is one operand, and a
        naive regex split on the keyword mangles parenthesized terms into
        unbalanced fragments nothing can evaluate."""
        parts = []
        depth = 0
        current = []
        tokens = expr.split(" ")
        for token in tokens:
            if token.upper() == keyword and depth == 0:
                parts.append(" ".join(current))
                current = []
                continue
            depth += token.count("(") - token.count(")")
            current.append(token)
        parts.append(" ".join(current))
        return [part for part in (p.strip() for p in parts) if part]

    def eval_compound(expr):
        """OR/AND composition over the simple forms — if(APPLE OR
        CMAKE_SYSTEM_NAME MATCHES "FreeBSD") is how per-OS unix variants
        gate, and every part is statically knowable on the host. a part
        beyond the static vocabulary makes the whole condition unknown:
        guessing one arm of an OR is how wrong-platform units sneak in."""
        # three-valued logic with proper short-circuiting: AND is false the
        # moment any part is false (FALSE AND x is false regardless of x),
        # OR is true the moment any part is true — cmake evaluates exactly
        # this way, and if(WIN32 AND NOT WINDOWS_STORE) on linux is false
        # even though WINDOWS_STORE is statically unknowable. unknown only
        # survives when no part decides the outcome.
        expr = strip_outer_parens(expr.strip())
        or_parts = split_top_level(expr, "OR")
        values = []
        for or_part in or_parts:
            and_parts = split_top_level(strip_outer_parens(or_part), "AND")
            and_values = [eval_condition(part) for part in and_parts]
            if any(v is False for v in and_values):
                values.append(False)
            elif all(v is True for v in and_values):
                values.append(True)
            elif all(v is not None for v in and_values):
                values.append(all(and_values))
            else:
                values.append(None)
        if any(v is True for v in values):
            return True
        if any(v is None for v in values):
            return None
        return False

    lines = stripped.splitlines()
    out = []
    # each frame: the decision of the enclosing if — True/False when static,
    # None when the condition is beyond the static vocabulary. visibility is
    # the product of the whole stack.
    stack = []
    for line in lines:
        if_match = _re.match(r"(?i)^\s*if\s*\((.*?)\)\s*$", line)
        endif_match = _re.match(r"(?i)^\s*endif\s*\(", line) or _re.match(r"(?i)^\s*endif\s*$", line)
        else_match = _re.match(r"(?i)^\s*else\s*\(", line) or _re.match(r"(?i)^\s*else\s*$", line)
        if if_match:
            decision = eval_condition(if_match.group(1))
            stack.append({"decision": decision, "in_else": False, "expr": if_match.group(1)})
            # unknown-condition frames keep their structural lines when the
            # caller asked for preservation: a probe-dependent conditional is
            # exactly where compat-shim assignments live, and fact extraction
            # must be able to tell them apart from default-build truth.
            out.append(line if (preserve_unknown and decision is None) else "")
            continue
        if endif_match:
            frame = stack[-1] if stack else None
            if stack:
                stack.pop()
            out.append(line if (preserve_unknown and frame and frame["decision"] is None) else "")
            continue
        elseif_match = _re.match(r"(?i)^\s*elseif\s*\((.*?)\)\s*$", line)
        if elseif_match and stack:
            frame = stack[-1]
            # chain semantics: once any arm of the chain matched, later
            # arms are dead; an arm that already failed re-evaluates on
            # the new condition.
            if frame.get("matched"):
                frame["decision"] = False
            elif frame["decision"] is False or frame.get("in_else"):
                frame["decision"] = eval_condition(elseif_match.group(1))
                frame["in_else"] = False
            out.append(line if (preserve_unknown and frame["decision"] is None) else "")
            continue
        if else_match and stack:
            frame = stack[-1]
            frame["in_else"] = True
            out.append(line if (preserve_unknown and frame["decision"] is None) else "")
            continue
        visible = True
        for frame in stack:
            decision = frame["decision"]
            if frame["in_else"]:
                # chain semantics: the else arm runs only when NO arm of the
                # chain matched. inverting the current per-arm decision is
                # wrong — an elseif re-evaluation sets decision False for
                # exactly the chains whose earlier arm already won, and the
                # inversion resurrected the else content into every taken
                # chain (jansson's strtoll/strtol selection corrupted both
                # ways). an undecided chain over-includes honestly.
                effective = not frame.get("matched")
            else:
                if decision is None:
                    continue  # beyond static vocabulary — over-include honest
                effective = decision
                if effective:
                    frame["matched"] = True
            if not effective:
                visible = False
                break
        out.append(line if visible else "")
    return "\n".join(out)

def parse_cmake_options(text: str) -> dict:
    """the option() declarations of one file — callers merge these root-first
    to build the directory-scope inheritance the evaluation expects."""
    import re as _re
    stripped = _strip_cmake_comments(text)
    options = {}
    for match in _re.finditer(r"(?im)^\s*option\s*\(\s*([A-Za-z0-9_]+)\s+(?:\"[^\"]*\"\s+)?(ON|OFF|TRUE|FALSE|YES|NO|1|0)", stripped):
        value = match.group(2).upper()
        options[match.group(1)] = value in ("ON", "TRUE", "YES", "1")
    # macro-expanded option declarations lose the doc string's quotes:
    # quickjs's xoption() wrapper inlines to option(NAME Build the qjs
    # executable with mimalloc OFF) — cmake re-tokenizes the unquoted
    # expansion into separate arguments and the polarity is the trailing
    # token. the quoted scan above cannot match the shape, so the whole
    # wrapper-declared configuration convicted unknown and the OFF-gated
    # mimalloc link edge leaked into the manifest as a system library that
    # does not exist.
    for match in _re.finditer(r"(?im)^\s*option\s*\(\s*([A-Za-z0-9_]+)\s+(.*)\)\s*$", stripped):
        name = match.group(1)
        if name in options:
            continue
        inner = match.group(2).strip()
        if '"' in inner:
            continue
        tokens = inner.split()
        if len(tokens) >= 2 and tokens[-1].upper() in ("ON", "OFF", "TRUE", "FALSE", "YES", "NO", "1", "0"):
            options[name] = tokens[-1].upper() in ("ON", "TRUE", "YES", "1")
    # cmake_dependent_option(NAME "doc" default "condition" force) — glfw's
    # entire backend selection is this idiom: GLFW_BUILD_WIN32 defaults ON
    # only where WIN32 holds. the host constants are the same platform truth
    # the evaluator uses; semicolons are AND inside this idiom exactly.
    import sys as _sys
    if _sys.platform.startswith("linux"):
        dep_host = {"WIN32": False, "UNIX": True, "APPLE": False, "LINUX": True}
    elif _sys.platform == "darwin":
        dep_host = {"WIN32": False, "UNIX": True, "APPLE": True, "LINUX": False}
    elif _sys.platform.startswith("win"):
        dep_host = {"WIN32": True, "UNIX": False, "APPLE": False, "LINUX": False}
    else:
        dep_host = {}
    dep_scan = []
    for match in _re.finditer(r'(?ims)cmake_dependent_option\s*\(\s*([A-Za-z0-9_]+)\s+"[^"]*"\s+(ON|OFF|TRUE|FALSE|YES|NO|1|0)\s+"([^"]+)"\s+(ON|OFF|TRUE|FALSE|YES|NO|1|0)\s*\)', stripped):
        dep_scan.append((match.group(1), match.group(2).upper() in ("ON", "TRUE", "YES", "1"), match.group(3), match.group(4).upper() in ("ON", "TRUE", "YES", "1")))
    for _dep_round in range(4):
        dep_changed = False
        for dep_name, dep_default, dep_cond, dep_force in dep_scan:
            if dep_name in options:
                continue
            terms = [t.strip() for t in dep_cond.split(";") if t.strip()]
            term_values = []
            for term in terms:
                term_neg = term.upper().startswith("NOT ")
                term_name = term[4:].strip() if term_neg else term
                if term_name in options:
                    term_values.append((not options[term_name]) if term_neg else options[term_name])
                elif term_name in dep_host:
                    term_values.append((not dep_host[term_name]) if term_neg else dep_host[term_name])
                else:
                    term_values.append(None)
            if any(v is False for v in term_values):
                options[dep_name] = dep_force
                dep_changed = True
            elif all(v is True for v in term_values):
                options[dep_name] = dep_default
                dep_changed = True
        if not dep_changed:
            break
    return options

def parse_cmake_include_dirs(text: str, base_dir=None, preset_vars=None, include_target_scoped=True) -> list:
    """target_include_directories/include_directories extraction — the
    authoritative include vocabulary. cmake spells in-tree paths through
    generator-expression wrappers and source-dir variables:
    $<BUILD_INTERFACE:${PROJECT_SOURCE_DIR}/include> is the canonical
    modern spelling, bare relative paths the classic one. paths outside
    the project tree and install-interface entries stay invisible — the
    install interface names where headers GO, not where they ARE."""
    import re as _re

    stripped = _strip_cmake_comments(text)
    out = []
    # variable-indirect spellings — include_directories(${gtest_build_include_dirs})
    # is how real trees apply the declaration. the ordered capture resolves
    # the fixed vocabulary; anything it cannot see stays invisible.
    inc_variables = capture_cmake_variables(text, base_dir=base_dir, preset_vars=preset_vars)

    def expand_inc(token, depth=0):
        if depth > 5:
            return []
        match = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", token)
        if match:
            items = inc_variables.get(match.group(1), [])
            out_items = []
            for item in items:
                out_items.extend(expand_inc(item, depth + 1))
            return out_items
        return [token]

    def normalize(token):
        token = token.strip().strip('"')
        # unwrap $<BUILD_INTERFACE:...> FIRST — the build-side of the modern
        # spelling is exactly the in-tree answer, and the variable inside
        # the wrapper must expand like any other: catch2 spells its public
        # include surface as $<BUILD_INTERFACE:${SOURCES_DIR}/..> and an
        # expansion order that skips genex-wrapped tokens strands it.
        wrap = _re.match(r"^\$<BUILD_INTERFACE:(.*)>$", token)
        if wrap:
            token = wrap.group(1)
        elif token.startswith("$<"):
            return None
        # embedded ${VAR}/rest spellings resolve through the capture —
        # whole-token resolution cannot see a partly-variable path.
        for _pass in range(3):
            embedded = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", token)
            if not embedded:
                break
            values = inc_variables.get(embedded.group(1))
            if values and len(values) == 1:
                token = token[:embedded.start()] + values[0] + token[embedded.end():]
            else:
                break
        # dot segments normalize exactly like the filesystem reads them —
        # the /.. in ${SOURCES_DIR}/.. is how cmake spells "the parent
        # directory" and a literal comparison downstream never matches it.
        import posixpath as _posix
        if ".." in token.split("/") or ("/./" in token):
            token = _posix.normpath(token)
        # source-dir variables name the tree root — or the current dir,
        # which rooting handles upstream.
        for prefix in ("${PROJECT_SOURCE_DIR}/", "${CMAKE_SOURCE_DIR}/", "${PROJECT_SOURCE_DIR}", "${CMAKE_SOURCE_DIR}"):
            if token.startswith(prefix):
                token = token[len(prefix):].lstrip("/")
                break
        for prefix in ("${CMAKE_CURRENT_SOURCE_DIR}/", "${CMAKE_CURRENT_SOURCE_DIR}"):
            if token.startswith(prefix):
                token = token[len(prefix):].lstrip("/")
                break
        if token.startswith("$"):
            return None
        if token in ("", ".", "..") or token.startswith("/"):
            return token or None
        if _re.match(r"^[A-Za-z0-9_./+-]+$", token):
            return token
        return None

    def collect(body):
        for token in _re.split(r"\s+", body):
            token = token.strip()
            if not token or token.upper() in ("PUBLIC", "PRIVATE", "INTERFACE", "SYSTEM", "BEFORE", "AFTER"):
                continue
            # libevent writes set(LIB_OUTER_INCLUDES NONE) as a sentinel for
            # "no outer includes" inside its add-event-library macro, and
            # cmake's own <VAR>-NOTFOUND spelling means the same void — an
            # include directory literally named either is extraction noise
            # that lands as -I<tree>/NONE on every consumer compile line.
            if token.upper() == "NONE" or token.upper().endswith("-NOTFOUND"):
                continue
            for expanded in expand_inc(token):
                normalized = normalize(expanded)
                if normalized and normalized not in out:
                    out.append(normalized)

    if include_target_scoped:
        for match in _re.finditer(r"target_include_directories\s*\((.*?)\)", stripped, _re.S | _re.I):
            # the first token is the target name — never a directory.
            body = match.group(1).strip()
            first_ws = _re.search(r"\s", body)
            collect(body[first_ws.end():] if first_ws else "")
    for match in _re.finditer(r"(?im)^\s*include_directories\s*\((.*?)\)", stripped, _re.S):
        collect(match.group(1))
    # set_property(DIRECTORY APPEND PROPERTY INCLUDE_DIRECTORIES ...) — the
    # property spelling of the same directory-scope declaration; curl's tool
    # target includes its own src/ root exactly this way.
    for match in _re.finditer(r"(?ims)^\s*set_property\s*\(\s*DIRECTORY\s+(?:APPEND\s+)?PROPERTY\s+INCLUDE_DIRECTORIES\s+(.*?)\)", stripped):
        collect(match.group(1))
    return out


def parse_cmake_target_include_dirs(text: str, base_dir=None, preset_vars=None) -> dict:
    """per-target include truth: target_include_directories(<name> ...)
    belongs to the named target alone in cmake — never to its siblings.
    returns {target_name: [dirs]} with the same normalization the flat
    scan applies, so project-wide serialization can stop leaking one
    target's private surface into every compile line (ninja's bundled
    getopt.h shadowing the system header for the whole tree is the
    canonical casualty)."""
    import re as _re

    stripped = _strip_cmake_comments(text)
    inc_variables = capture_cmake_variables(text, base_dir=base_dir, preset_vars=preset_vars)
    assignment_events = _positional_assignment_events(stripped)

    def positional_values(varname, pos):
        # cmake is imperative: the value at the consumption position is what
        # the assignments ABOVE produced — never the final state. protobuf
        # reuses bootstrap_cmake_dir across include()d files, setting it
        # freshly before each use, and the flat capture hands every consumer
        # the LAST write. the replay answers the position exactly; the flat
        # capture stays the fallback for what the mutation stream never
        # writes (inherited scope, probe seeds).
        replayed = _replay_items_at(assignment_events, varname, pos, None)
        if replayed:
            return replayed
        return inc_variables.get(varname, [])

    def expand_inc(token, depth=0, pos=0):
        if depth > 5:
            return []
        match = _re.match(r"^\$\{([A-Za-z0-9_+-]+)\}$", token)
        if match:
            items = positional_values(match.group(1), pos)
            out_items = []
            for item in items:
                out_items.extend(expand_inc(item, depth + 1, pos))
            return out_items
        return [token]

    out = {}
    for match in _re.finditer(r"target_include_directories\s*\((.*?)\)", stripped, _re.S | _re.I):
        body = match.group(1).strip()
        first_ws = _re.search(r"\s", body)
        if not first_ws:
            continue
        target_name = body[:first_ws.start()].strip().strip('"')
        # the target name itself is routinely a variable — c-ares writes
        # target_include_directories(${PROJECT_NAME} ...) and skipping every
        # $-prefixed name loses the library's entire include surface.
        if target_name.startswith("${") and target_name.endswith("}"):
            resolved_name = inc_variables.get(target_name[2:-1])
            if resolved_name and len(resolved_name) == 1:
                target_name = resolved_name[0]
        if target_name == "${PROJECT_NAME}" or target_name.startswith("$"):
            project_name = inc_variables.get("PROJECT_NAME")
            if target_name == "${PROJECT_NAME}" and project_name:
                target_name = project_name[0]
            elif not target_name or target_name.startswith("$"):
                continue
        if not target_name:
            continue
        # scope is cmake's propagation contract: PRIVATE compiles into the
        # target alone, PUBLIC and INTERFACE flow to consumers. ninja's
        # libninja-re2c PRIVATE src must never reach the ninja executable's
        # compile line — its bundled getopt.h shadowing the system header
        # there is exactly what scope exists to prevent.
        private_dirs = []
        interface_dirs = []
        scope = "private"
        seen_scope_keyword = False
        for token in _re.split(r"\s+", body[first_ws.end():]):
            token = token.strip().strip('"')
            upper = token.upper()
            if upper in ("PUBLIC", "PRIVATE", "INTERFACE"):
                seen_scope_keyword = True
                scope = "private" if upper == "PRIVATE" else "interface"
                continue
            if upper in ("SYSTEM", "BEFORE", "AFTER"):
                continue
            if not token or upper == "NONE" or upper.endswith("-NOTFOUND"):
                continue
            for expanded in expand_inc(token, pos=match.start()):
                # scope/attribute keywords riding variable expansion —
                # fmt spells target_include_directories(fmt
                # ${FMT_SYSTEM_HEADERS_ATTRIBUTE} BEFORE PUBLIC ...) with
                # SYSTEM inside the variable — are keywords still: the raw
                # token filter never sees them, and a path bucket carrying
                # SYSTEM sends the compiler hunting a directory that exists
                # nowhere.
                if expanded.upper() in ("PUBLIC", "PRIVATE", "INTERFACE", "SYSTEM", "BEFORE", "AFTER"):
                    continue
                wrap = _re.match(r"^\$<BUILD_INTERFACE:(.*)>$", expanded)
                if wrap:
                    expanded = wrap.group(1)
                elif expanded.startswith("$<"):
                    continue
                for _pass in range(3):
                    embedded = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", expanded)
                    if not embedded:
                        break
                    values = positional_values(embedded.group(1), match.start())
                    if values and len(values) == 1:
                        expanded = expanded[:embedded.start()] + values[0] + expanded[embedded.end():]
                    else:
                        break
                if not expanded or expanded.startswith("$"):
                    continue
                if not _re.match(r"^[A-Za-z0-9_./+-]+$", expanded) and not expanded.startswith("/"):
                    continue
                bucket = interface_dirs if scope == "interface" else private_dirs
                if expanded not in bucket:
                    bucket.append(expanded)
                # no scope keyword at all is cmake's legacy spelling — the
                # dirs apply both ways exactly like PUBLIC.
                if not seen_scope_keyword and scope == "private":
                    if expanded not in interface_dirs:
                        interface_dirs.append(expanded)
        if private_dirs or interface_dirs:
            entry = out.setdefault(target_name, {"private": [], "interface": []})
            for d in private_dirs:
                if d not in entry["private"]:
                    entry["private"].append(d)
            for d in interface_dirs:
                if d not in entry["interface"]:
                    entry["interface"].append(d)
    # set_property(TARGET ... PROPERTY INCLUDE_DIRECTORIES ...) is the same
    # per-target truth in the property spelling — libwebp applies its
    # example-utility libraries' entire include surface exactly this way,
    # multi-target in one command, and a scan blind to it leaves the
    # libraries with no include truth at all. the property writes the
    # target's own compile surface: private scope exactly.
    for prop_match in _re.finditer(r"set_property\s*\(\s*TARGET\s+([^)]*?)\s+PROPERTY\s+INCLUDE_DIRECTORIES\s+([^)]*)\)", stripped, _re.S | _re.I):
        names_blob = prop_match.group(1)
        dirs_blob = prop_match.group(2)
        # the target list ends where a keyword-value property section would
        # begin — but INCLUDE_DIRECTORIES with a single property carries no
        # further properties, so the whole blob is targets. whitespace-split
        # both sides exactly like the command tokenizes.
        for raw_name in names_blob.split():
            prop_target = raw_name.strip().strip('"')
            if not prop_target or prop_target.startswith("$"):
                continue
            prop_dirs = []
            for raw_dir in dirs_blob.split():
                token = raw_dir.strip().strip('"')
                if not token or token.startswith("$<"):
                    continue
                for expanded in expand_inc(token, pos=prop_match.start()):
                    for _pass in range(3):
                        embedded = _re.search(r"\$\{([A-Za-z0-9_+-]+)\}", expanded)
                        if not embedded:
                            break
                        values = positional_values(embedded.group(1), prop_match.start())
                        if values and len(values) == 1:
                            expanded = expanded[:embedded.start()] + values[0] + expanded[embedded.end():]
                        else:
                            break
                    if not expanded or expanded.startswith("$"):
                        continue
                    if not _re.match(r"^[A-Za-z0-9_./+-]+$", expanded) and not expanded.startswith("/"):
                        continue
                    if expanded not in prop_dirs:
                        prop_dirs.append(expanded)
            if prop_dirs:
                entry = out.setdefault(prop_target, {"private": [], "interface": []})
                for d in prop_dirs:
                    if d not in entry["private"]:
                        entry["private"].append(d)
    return out


def scan_compile_probe_vars(text: str) -> set:
    """result variables of cmake's compile-probe family that the executable
    extraction cannot answer: check_c_source_compiles and its kin carry the
    probe source inline (or worse, variable-held through macro indirection),
    so no static extraction can compile them — but the result variable is
    probe vocabulary all the same. the distinction decides region truth:
    expat's HAVE_OFF_T is never any probe's result, so its undefined-is-false
    reading is exact cmake truth, while curl's HAVE_IN_ADDR_T is answered by
    a real configure probe the extraction merely cannot see — and executing
    if(NOT HAVE_IN_ADDR_T) literally would bake a typedef the system headers
    already provide. probe vocabulary convicts the region as undecidable,
    which is the honest static reading."""
    import re as _re
    stripped = _strip_cmake_comments(text)
    out = set()
    # the compile-and-run probes spell the source first — inline C carrying
    # parentheses of its own — and the result variable LAST. after the
    # evaluator's multiline join each command is one logical line ending in
    # its own close paren, so a greedy capture to the line-final paren spans
    # the nested source exactly, and the result variable is its last token.
    for family in (
        r"check_(?:c|cxx)_source_(?:compiles|runs)",
        r"check_(?:struct_has_member|type_exists|c_compiler_flag|cxx_compiler_flag|compiler_flag)",
    ):
        for match in _re.finditer(
            r"(?im)^\s*" + family + r"\s*\((.*)\)\s*$",
            stripped,
        ):
            tokens = match.group(1).split()
            if tokens:
                candidate = tokens[-1].strip().strip('"')
                if _re.match(r"^[A-Za-z0-9_]+$", candidate):
                    out.add(candidate)
    # try_compile(VAR ...) spells the result variable FIRST — the legacy
    # whole-file probe shape curl's curl_internal_test macro wraps: the
    # source lives in a sibling file the static extraction cannot
    # recompile, but the variable is probe vocabulary all the same.
    for match in _re.finditer(
        r'(?im)^\s*try_compile\s*\(\s*"?([A-Za-z0-9_]+)"?',
        stripped,
    ):
        out.add(match.group(1))
    return out


def parse_cmake_checks(text: str, base_dir=None) -> list:
    """the probe vocabulary of cmake's ConfigureChecks idiom:
    check_include_file, check_include_files, check_function_exists,
    check_symbol_exists and check_library_exists are fixed-vocabulary
    module commands — their semantics are defined by cmake itself, not by
    the project, so extracting them recovers exactly what a cmake configure
    run would probe. anything more exotic (check_c_source_compiles with
    inline source, check_type_size) stays invisible: partial truth written
    is worse than a documented gap.

    returns a list of clap-shaped probes: {"kind", "subject", "var",
    "headers"?, "link"?}."""
    import re as _re

    stripped = _strip_cmake_comments(text)
    probes = []
    seen = set()

    def emit(kind, subject, var, headers=None, link=None, lang=None):
        # an empty subject is not a probe — variable-held sources that never
        # resolved would otherwise emit validation-breaking noise.
        if not var or not subject.strip().strip('"') or (kind, var) in seen:
            return
        seen.add((kind, var))
        probe = {"kind": kind, "subject": subject.strip().strip('"'), "var": var.strip()}
        if headers:
            probe["headers"] = headers
        if link:
            probe["link"] = link
        if lang:
            probe["lang"] = lang
        probes.append(probe)

    # CMAKE_EXTRA_INCLUDE_FILES is cmake's own documented escape hatch for
    # exactly the types system headers declare — libevent's struct in6_addr
    # probe compiles through netdb.h or not at all. the variable is
    # positional truth: curl sets curl/system.h for the curl_off_t probe and
    # REPLACES it with curl/curl.h for the socket probe, so the scan tracks
    # set/list(APPEND) events in text order and each probe carries the
    # includes in effect at its own position.
    extra_events = []
    for event_match in _re.finditer(
        r'(?im)^\s*(?:set\s*\(\s*CMAKE_EXTRA_INCLUDE_FILES\s+([^)\n]+?)\s*\)|list\s*\(\s*APPEND\s+CMAKE_EXTRA_INCLUDE_FILES\s+([^)]+?)\)|set\s*\(\s*CMAKE_REQUIRED_INCLUDES\s+([^)\n]+?)\s*\)|check_type_size\s*\(\s*"?([^")]+)"?\s+([A-Za-z0-9_]+))',
        stripped,
    ):
        if event_match.group(4) is not None:
            extra_events.append(("probe", event_match.group(4), event_match.group(5)))
        elif event_match.group(1) is not None:
            pieces = [p.strip().strip('"') for p in event_match.group(1).split() if p.strip()]
            extra_events.append(("set", [p for p in pieces if p and "$" not in p and p.endswith(".h")], None))
        elif event_match.group(3) is not None:
            # CMAKE_REQUIRED_INCLUDES is the probe compile's -I vocabulary —
            # curl's curl_off_t typedef lives in the project's own include
            # tree, and the probe answers false for the wrong reason without
            # the path. positional exactly like the header list: the set
            # replaces, and the probe carries what is in effect at its line.
            pieces = [p.strip().strip('"') for p in event_match.group(3).split() if p.strip()]
            extra_events.append(("incdir", [p for p in pieces if p and "$" not in p], None))
        else:
            pieces = [p.strip().strip('"') for p in event_match.group(2).split() if p.strip()]
            extra_events.append(("append", [p for p in pieces if p and "$" not in p and p.endswith(".h")], None))
    current_includes = []
    current_include_dirs = []
    seen_type_probes = set()
    for kind, payload, var in extra_events:
        if kind == "set":
            current_includes = list(payload)
        elif kind == "incdir":
            current_include_dirs = list(payload)
        elif kind == "append":
            for piece in payload:
                if piece not in current_includes:
                    current_includes.append(piece)
        else:
            # duplicates collapse on the first spelling — same probe, same
            # position semantics.
            if var in seen_type_probes:
                continue
            seen_type_probes.add(var)
            emit("type_size", payload, var, headers=current_includes or None)
            if current_include_dirs and probes and probes[-1].get("var") == var:
                probes[-1]["include_dirs"] = list(current_include_dirs)
    # CMAKE_REQUIRED_DEFINITIONS is cmake's own probe-configuration
    # vocabulary: the tree declares exactly which defines the probe compile
    # must carry, and json-c appending -D_GNU_SOURCE before its vasprintf
    # probe is the canonical shape — without it the probe answers false for
    # the strict world while the units compile in the GNU one. the dominant
    # real-world shape declares them once ahead of the probe family, so the
    # collection attaches to every probe of the file; -D spellings only,
    # since anything else is not a define.
    required_defines = []
    for def_match in _re.finditer(
        r'(?im)^\s*(?:set\s*\(\s*CMAKE_REQUIRED_DEFINITIONS\s+([^)\n]+?)\s*\)|list\s*\(\s*APPEND\s+CMAKE_REQUIRED_DEFINITIONS\s+([^)]+?)\))',
        stripped,
    ):
        for piece in ((def_match.group(1) or def_match.group(2)) or "").split():
            piece = piece.strip().strip('"')
            if piece.startswith("-D") and "$" not in piece and piece not in required_defines:
                required_defines.append(piece)
    # check_linker_flag is the link-time twin of the compile probes: cmake
    # documents the exact fixed-vocabulary form check_linker_flag(<lang>
    # <flag> <var>) and the question is whether the linker accepts the flag
    # at all — zstd's noexecstack gate is the canonical usage. the probe
    # carries the flag as its subject and the executor links a trivial
    # translation unit with it.
    for match in _re.finditer(r'(?im)^\s*check_linker_flag\s*\(\s*(?:C|CXX|CUDA|OBJC|OBJCXX|Fortran)?\s*("[^"]*"|[^\s)]+)\s+([A-Za-z0-9_]+)', stripped):
        flag = match.group(1).strip('"')
        if flag and "$" not in flag:
            emit("linker_flag", flag, match.group(2))

    # probe translation units scan the RAW text: the comment-stripped copy
    # destroys preprocessor lines inside the snippets — snappy's intrinsics
    # probes lose #include <tmmintrin.h> to the # stripping, and a probe
    # without its includes answers false for the wrong reason.
    for match in _re.finditer(r'(?ims)^\s*check_(c|cxx)_source_compiles\s*\(\s*"((?:[^"\\]|\\.)*)"\s+([A-Za-z0-9_]+)', text):
        source = match.group(2).replace('\\n', '\n').replace('\\"', '"').replace("${CMAKE_REQUIRED_FLAGS}", "")
        # a variable-held source is not a probe: the extraction fixed-point
        # re-scans with probe facts in hand, and the accumulate-then-probe
        # idiom (c-ares's CARES_TYPE_EXISTS building its translation unit
        # through a foreach over the header accumulation) only literalizes
        # on those later passes. emitting the variable-held spelling first
        # is worse than emitting nothing — the cross-pass dedup keys on the
        # variable name, so the garbage version would win forever and the
        # probe would compile the literal text "${_CARES_C_SOURCE}" into a
        # guaranteed-false answer for the wrong reason.
        if "$" in source:
            continue
        # emit() would strip() the translation unit — whitespace is load-
        # bearing inside a source snippet, so the probe appends directly.
        if match.group(3) and source.strip() and ("source", match.group(3)) not in seen:
            seen.add(("source", match.group(3)))
            probe = {"kind": "source", "subject": source, "var": match.group(3)}
            if match.group(1) == "cxx":
                # snappy's intrinsic probes are C++ translation units —
                # compiling them as C answers false for the wrong reason.
                probe["lang"] = "cxx"
            probes.append(probe)
    for match in _re.finditer(r'(?im)^\s*check_include_file\s*\(\s*"?([^"\s)]+)"?\s+([A-Za-z0-9_]+)', stripped):
        emit("include", match.group(1), match.group(2))
    for match in _re.finditer(r'(?im)^\s*check_include_file_cxx\s*\(\s*"?([^"\s)]+)"?\s+([A-Za-z0-9_]+)', stripped):
        # cmake's CheckIncludeFileCXX is the C++-compiler sibling — same
        # header-presence contract, same answer vocabulary; the system
        # headers glog probes (unistd.h, pwd.h, sys/syscall.h) expose the
        # same surface to both languages. glog spells its ENTIRE posix
        # feature surface this way — without it HAVE_UNISTD_H never seeds,
        # unistd.h stays unincluded, and close/dup compile undeclared.
        emit("include", match.group(1), match.group(2), lang="cxx")
    for match in _re.finditer(r'(?im)^\s*check_include_files\s*\(\s*(?:"([^"]+)"|([^\s;)]+))\s*;?\s*([A-Za-z0-9_]+)([^)\n]*)', stripped):
        # the plural form is an AND-probe over a header list — clap's
        # include kind answers one header at a time, so the honest
        # translation probes all of them in one translation unit.
        # accumulation prefixes stay invisible: libevent builds the probe
        # input as "${EVENT_INCLUDES};fcntl.h" where the variable accumulates
        # probe outcomes at configure time — genuinely dynamic — but the
        # literal header is the actual subject and system headers probe
        # independently in practice.
        headers = [h.strip() for h in (match.group(1) or match.group(2) or "").split(";") if h.strip() and "$" not in h]
        if headers:
            # LANGUAGE CXX is positional probe truth exactly like the header
            # list: zmq's check_include_files(condition_variable ... LANGUAGE
            # CXX) asks the C++ compiler — condition_variable does not exist
            # in C, and probing it as one answers false for the wrong reason.
            plural_lang = "cxx" if match.group(4) and "CXX" in match.group(4).upper() else None
            emit("include", headers[0], match.group(3), headers=headers, lang=plural_lang)
    # CMAKE_REQUIRED_LIBRARIES is positional probe state exactly like
    # CMAKE_REQUIRED_INCLUDES: cmake's check macros link every probe after
    # the set against what it holds, and the answers invert without it —
    # openssl's HMAC_CTX_new is not in libc, so a probe that links nothing
    # reports every openssl feature absent on a host with the full dev
    # stack. the scan walks set/list(APPEND/INSERT) events in text order
    # and each probe carries the libraries in effect at its own position.
    # variable pieces that survived substitution (${CMAKE_DL_LIBS}) are
    # genuinely dynamic and drop; bare library names pass as -l vocabulary.
    req_libs = []
    positional_events = []
    for event in _re.finditer(
        r'(?im)^\s*(?:set\s*\(\s*CMAKE_REQUIRED_LIBRARIES\s+([^)\n]+?)\s*\)|list\s*\(\s*APPEND\s+CMAKE_REQUIRED_LIBRARIES\s+([^)\n]+?)\s*\)|list\s*\(\s*INSERT\s+CMAKE_REQUIRED_LIBRARIES\s+\S+\s+([^)\n]+?)\s*\)|check_function_exists\s*\(\s*"?(\$\{[A-Za-z0-9_]+\})?([A-Za-z0-9_]+)"?\s+([A-Za-z0-9_]+))',
        stripped,
    ):
        positional_events.append(event)
    for event in positional_events:
        if event.group(1) is not None or event.group(2) is not None or event.group(3) is not None:
            pieces = [
                p.strip().strip('"')
                for p in (event.group(1) or event.group(2) or event.group(3)).replace(";", " ").split()
                if p.strip()
            ]
            libs = [p for p in pieces if p and "$" not in p and "/" not in p and not p.endswith((".so", ".a"))]
            if event.group(1) is not None:
                req_libs = libs
            else:
                for lib in libs:
                    if lib not in req_libs:
                        req_libs.append(lib)
            continue
        # libwebsockets spells its whole openssl feature-detection battery as
        # CHECK_FUNCTION_EXISTS(${VARIA}HMAC_CTX_new ...) — VARIA is the
        # wolfssl-branch prefix, empty in every other configuration, so the
        # probed name is the plain suffix in the configuration the host
        # actually executes. the interpolation prefix drops: probing the
        # suffixed name is cmake-truth for every non-wolfssl tree, and the
        # wolfssl branch is conditional-dead there anyway.
        emit("function", event.group(5), event.group(6), link=list(req_libs) or None)
    for match in _re.finditer(r'(?im)^\s*check_symbol_exists\s*\(\s*"?([A-Za-z0-9_]+)"?\s+(?:"([^"]+)"|([A-Za-z0-9_./-]+))\s*\)?\s*([A-Za-z0-9_]+)\s*\)', stripped):
        # the header argument is quoted when it carries a ;-list and bare
        # when it is one file — libzip spells strcasecmp the unquoted way
        # and every one of those probes was silently invisible before.
        headers = [h.strip() for h in (match.group(2) or match.group(3) or "").split(";") if h.strip()]
        emit("symbol", match.group(1), match.group(4), headers=headers)
    for match in _re.finditer(r'(?im)^\s*check_cxx_symbol_exists\s*\(\s*"?([A-Za-z0-9_]+)"?\s+(?:"([^"]+)"|([A-Za-z0-9_./-]+))\s*\)?\s*([A-Za-z0-9_]+)\s*\)', stripped):
        # cmake's CheckCXXSymbolExists is the C++-compiler sibling of
        # check_symbol_exists — same contract, same answer vocabulary. the
        # extraction treats it identically: the system headers it probes
        # (sys/epoll.h, poll.h) expose the same surface to both languages.
        # libzmq spells its ENTIRE poller autodetection chain this way —
        # without it the probes never enter the pipeline, POLLER stays
        # empty, and platform.hpp generates with zero poller macros.
        cxx_headers = [h.strip() for h in (match.group(2) or match.group(3) or "").split(";") if h.strip()]
        emit("symbol", match.group(1), match.group(4), headers=cxx_headers)
    for match in _re.finditer(r'(?im)^\s*check_struct_has_member\s*\(\s*"([^"]+)"\s+(?:"([A-Za-z0-9_.]+)"|([A-Za-z0-9_.]+))\s+(?:"([^"]+)"|([A-Za-z0-9_./-]+))\s*\)?\s*([A-Za-z0-9_]+)\s*\)', stripped):
        # xz's stat spelling is the canonical shape: the type is always
        # quoted ("struct stat"), the member may nest dot-walks
        # (st_atim.tv_nsec), headers may be a ;-list. the probe compiles a
        # member reference exactly like cmake's own — the nested truth is
        # per-segment, and only the full chain answering means presence.
        member_headers = [h.strip() for h in (match.group(4) or match.group(5) or "").split(";") if h.strip()]
        probe_entry = {"kind": "struct_member", "subject": match.group(2) or match.group(3), "var": match.group(6), "struct_type": match.group(1)}
        if member_headers:
            probe_entry["headers"] = member_headers
        if (probe_entry["kind"], probe_entry["var"]) not in seen:
            seen.add((probe_entry["kind"], probe_entry["var"]))
            probes.append(probe_entry)
    for match in _re.finditer(r'(?im)^\s*check_library_exists\s*\(\s*"?([A-Za-z0-9_+-]+)"?\s+"?([A-Za-z0-9_]+)"?[^)]*?\s([A-Za-z0-9_]+)\s*\)', stripped):
        # clap's shape for a library probe is a function probe carrying the
        # link contract — the probe answering means the library belongs on
        # the final link line, which is exactly what check_library_exists
        # means in cmake.
        emit("function", match.group(2), match.group(3), link=[match.group(1)])
    # try_compile of a literal source FILE with -DTESTNAME selectors — curl's
    # curl_internal_test shape: CurlTests.c is a guard-collection where the
    # define selects the test program. the honest translation is a source
    # probe of the file content with the selector pre-defined.
    import os as _os
    try_compile_patterns = [
        r'(?ims)^\s*try_compile\s*\(\s*([A-Za-z0-9_]+)[^)]*?"([^"]+\.c)"[^)]*?COMPILE_DEFINITIONS\s+"?-D([A-Za-z0-9_]+)"?',
        # curl's curl_internal_test shape: the selector rides inside a
        # CMAKE_FLAGS wrapper as -DCOMPILE_DEFINITIONS:STRING=-DTESTNAME —
        # the direct-keyword spelling above never matches it, and every
        # CurlTests.c probe (the whole nonblocking/socket vocabulary) went
        # unextracted, leaving the macro's own if/else set-cascade to write
        # static inverted literals the build-time probes could not correct.
        r'(?ims)^\s*try_compile\s*\(\s*([A-Za-z0-9_]+)[^)]*?"([^"]+\.c)"[^)]*?COMPILE_DEFINITIONS:STRING=(?:[^\s";]*;)*-D([A-Za-z0-9_]+)',
    ]
    try_compile_matches = []
    for pattern in try_compile_patterns:
        try_compile_matches.extend(_re.finditer(pattern, stripped))
    for match in try_compile_matches:
        var, src_path, selector = match.group(1), match.group(2), match.group(3)
        if "$" in src_path:
            continue
        if ("source", var) in seen:
            continue
        candidate = src_path
        if base_dir is not None and not _os.path.isabs(src_path):
            candidate = _os.path.join(str(base_dir), src_path)
        try:
            body = open(candidate, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        seen.add(("source", var))
        probes.append({"kind": "source", "subject": "#define " + selector + " 1\n" + body, "var": var})
    if required_defines:
        for probe in probes:
            probe.setdefault("defines", list(required_defines))
    return probes



def _split_cmake_args_preserving_quotes(text: str) -> list:
    """whitespace tokenization with cmake's quote grouping: quoted regions
    never split, and the quote characters stay in the token — for compile
    definitions they are the payload itself (`PACKAGE_NAME="XZ Utils"` is
    one define whose value is a string literal, not two tokens). xz's
    PACKAGE family splits in half without this."""
    tokens = []
    current = []
    in_quotes = False
    for char in text:
        if char == '"':
            in_quotes = not in_quotes
            current.append(char)
        elif char.isspace() and not in_quotes:
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(char)
    if current:
        tokens.append("".join(current))
    return tokens


def parse_cmake_dir_defines(text: str) -> list:
    """directory-scoped compile definitions — add_definitions(-DX) and
    set_property(DIRECTORY ... COMPILE_DEFINITIONS). cmake applies these to
    every target created in the directory AFTER the call, and crucially to
    all subdirectories processed later: the root file's directory defines
    reach lib/ and src/ targets. extraction is per-file, so the cross-file
    flow is the caller's job — this helper only reads one file's surface."""
    import re as _re
    # the encoder-selection class lives inside foreach loops — xz iterates
    # its filter list spelling per-iteration defines — so the scan text is
    # the unrolled form: the capture feeds list-valued iteration variables,
    # and the positional fallback covers the unset-after-use idiom.
    cap_vars = capture_cmake_variables(text)
    stripped = _strip_cmake_comments(unroll_cmake_foreach(text, variables={k: v for k, v in cap_vars.items() if v}))
    defines = []
    names = set()
    def add(tok):
        tok = tok.strip()
        # a fully-quoted token sheds its grouping quotes; embedded value
        # quotes are payload — PACKAGE_NAME="XZ Utils" must survive whole
        # or the compile line concatenates string fragments into garbage.
        if len(tok) >= 2 and tok.startswith('"') and tok.endswith('"') and "=" not in tok:
            tok = tok[1:-1]
        if tok.startswith("-D"):
            tok = tok[2:]
        # cmake unescapes \" inside arguments — the compiler argv carries
        # embedded quotes, never backslash fragments (mosquitto's
        # -DVERSION=\\"2.1.4\\" is a string literal, not a syntax error).
        tok = _cmake_unescape(tok)
        name = tok.split("=", 1)[0]
        if "$" in tok:
            return  # unsubstituted variable in the value is never a define
        # an empty value is a real define — cmake passes -DNAME= through
        # verbatim and the preprocessor expands NAME to nothing (libgit2's
        # add_definitions(-DPCRE2_EXPORT=) is exactly the visibility-suppression
        # idiom for a vendored static build).
        if _re.match(r'^[A-Za-z_][A-Za-z0-9_]*(=("[^"]*"|[^\s]*))?$', tok) and name not in names:
            names.add(name)
            defines.append(tok)
    for match in _re.finditer(r"(?im)^\s*add_definitions\s*\((.*?)\)", stripped, _re.S):
        for tok in _split_cmake_args_preserving_quotes(match.group(1).strip()):
            if tok.strip():
                add(tok)
    # the modern spelling — bare names, no -D prefix (xz's baseline family).
    # read the sequentialized text: the define NAME itself is computed
    # vocabulary in the encoder-selection class — xz's per-filter
    # string(TOUPPER) feeding add_compile_definitions only materializes
    # under ordered evaluation.
    seq_stripped = substitute_cmake_sequential(stripped)
    # the -D spelling carries computed values exactly like the modern one:
    # cgreen spells add_definitions(-DVERSION="${APPLICATION_VERSION}") and
    # the flat scan drops every token still carrying a $ — the define its
    # whole utils/reporting surface compiles against.
    for match in _re.finditer(r"(?im)^\s*add_definitions\s*\((.*?)\)", seq_stripped, _re.S):
        for tok in _split_cmake_args_preserving_quotes(match.group(1).strip()):
            if tok.strip():
                add(tok)
    for match in _re.finditer(r"(?im)^\s*add_compile_definitions\s*\((.*?)\)", seq_stripped, _re.S):
        for tok in _split_cmake_args_preserving_quotes(match.group(1).strip()):
            if tok.strip():
                add(tok)
    # add_compile_options carrying -D tokens is the same directory-scoped
    # define vocabulary in a flags spelling — zstd gates ZSTD_DISABLE_ASM
    # into the portable build exactly this way, and the flag form is the
    # only channel that tree uses.
    for match in _re.finditer(r"(?im)^\s*add_compile_options\s*\((.*?)\)", seq_stripped, _re.S):
        for tok in _split_cmake_args_preserving_quotes(match.group(1).strip()):
            if tok.strip().startswith("-D"):
                add(tok)
    for match in _re.finditer(
        r"set_property\s*\(\s*DIRECTORY\s+(?:APPEND\s+)?PROPERTY\s+COMPILE_DEFINITIONS\s+([^\)]+)\)",
        stripped, _re.S | _re.I,
    ):
        for tok in _re.split(r"[;\s]+", match.group(1).strip()):
            if tok.strip():
                add(tok)
    return defines

def emulate_parse_makefile_am(text: str, base_dir) -> dict:
    """the parse_makefile_am contract: libwebp's cmake reads its source lists
    out of the automake files at configure time — single source of truth in
    Makefile.am, cmake regex-extracting the *_SOURCES assignments. the
    function is a fixed cmake-level contract (file(READ) + string(REGEX
    MATCHALL) over static text), so the honest extraction emulates exactly
    the regexes the function body declares — including their limitations,
    because upstream fidelity is the point. returns {VAR: [paths]}.
    """
    import re as _re
    from pathlib import Path as _Path
    if base_dir is None:
        return {}
    # simple scalar assignments feed the folder argument's ${VAR} expansion —
    # the idiom spells folders as ${WEBP_SRC_DIR}/dec where the prefix is a
    # set() one line up. first-wins and shallow recursion match the flat
    # usage; anything conditional stays invisible honestly.
    simple_sets = {}
    for sm in _re.finditer(r'(?im)^\s*set\s*\(\s*([A-Za-z0-9_]+)\s+([^)\n]+)\)', text):
        simple_sets.setdefault(sm.group(1), sm.group(2).strip().strip('"'))

    def _expand_full(value):
        for _ in range(4):
            new_value = _re.sub(r"\$\{([A-Za-z0-9_]+)\}", lambda m: str(base_dir) if m.group(1) in ("CMAKE_CURRENT_SOURCE_DIR", "CMAKE_CURRENT_LIST_DIR", "PROJECT_SOURCE_DIR", "CMAKE_SOURCE_DIR") else simple_sets.get(m.group(1), m.group(0)), value)
            if new_value == value:
                break
            value = new_value
        return value

    results = {}
    for call in _re.finditer(r'(?im)^\s*parse_makefile_am\s*\(\s*([^\s)]+)\s+"?([A-Za-z0-9_]+)"?\s+"?([^")\n]*)"?\s*\)', text):
        folder_raw, var, src_regex = call.group(1), call.group(2), call.group(3)
        folder = _expand_full(folder_raw)
        makefile = _Path(folder) / "Makefile.am"
        if not makefile.is_file():
            continue
        try:
            am_text = makefile.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        pattern = src_regex + r"_SOURCES[ ]*\+?=[ ]+[0-9a-z\._ ]*"
        sources = []
        for line_match in _re.finditer(pattern, am_text):
            segment = line_match.group(0)
            offset = segment.index("=") + 1
            for token in _re.findall(r"[0-9a-z\._]+", segment[offset:]):
                sources.append(str(_Path(folder) / token))
        if sources:
            rebased = []
            for source in sources:
                try:
                    rebased.append(str(_Path(source).relative_to(_Path(str(base_dir)).resolve())))
                except ValueError:
                    rebased.append(source)
            # repeated calls accumulate — the function body seeds SRCS from
            # the variable's current value before appending, and libwebp
            # composes WEBP_DSP_ENC_SRCS out of two passes ("ENC" selecting
            # the encode family, "dsp_[^ ]*" the common dsp units).
            results.setdefault(var, []).extend(
                source for source in rebased if source not in results.get(var, [])
            )
    return results


def parse_makefile_inc(text: str) -> dict:
    """the Makefile.inc variable vocabulary — the curl/libssh2 shape where
    the canonical source list lives in make syntax and cmake reads it
    through a conversion step. simple `VAR = values` assignments with
    backslash continuations are fixed make semantics; anything more
    procedural (conditionals, functions, shell) stays invisible."""
    import re as _re

    variables = {}
    # unfold backslash continuations — a logical line is the unit.
    logical = []
    pending = ""
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if line.endswith("\\"):
            pending += line[:-1] + " "
            continue
        logical.append(pending + line)
        pending = ""
    if pending:
        logical.append(pending)
    for line in logical:
        line = line.split("#", 1)[0].strip()
        match = _re.match(r"^([A-Za-z0-9_]+)\s*(\+)?=\s*(.*)$", line)
        if not match:
            continue
        name, plus, body = match.group(1), match.group(2), match.group(3)
        # $(VAR) references expand against what is already captured — curl
        # composes CSOURCES out of exactly such references, and make reads
        # assignments in order. unresolved references drop out honestly.
        def expand_ref(ref_match):
            return " ".join(variables.get(ref_match.group(1) or ref_match.group(2), []))
        body = _re.sub(r"\$\(([A-Za-z0-9_]+)\)|\$\{([A-Za-z0-9_]+)\}", expand_ref, body)
        items = [tok for tok in _re.split(r"\s+", body.strip()) if tok and _re.match(r"^[A-Za-z0-9_./+=*?-]+$", tok)]
        if plus and name in variables:
            variables[name].extend(item for item in items if item not in variables[name])
        else:
            variables.setdefault(name, items)
    return variables


def execute_cmake_codegen(text: str, base_dir, seed_vars=None) -> dict:
    """Interpret the static-codegen subset of cmake exactly as ordered writes.

    zlib-ng's generate_cmakein shape — file(STRINGS) a template into a list,
    foreach-line a string(REGEX REPLACE), file(APPEND) the result — is static
    text all the way down, and cmake executes it as ordered writes at configure
    time. this walks the evaluated text the same way: foreach iterates the
    list variable's items, string(REGEX REPLACE) applies the regex to the
    loop variable's current value, if() reads the simple truth of a variable
    name, and file(APPEND/WRITE/REMOVE) accumulate content per output path.
    returns {posix rel path: text}. anything outside the subset is skipped —
    the executor writes only what it can prove, never guesses.
    """
    import os as _cg_os
    import re as _cg_re
    base = _cg_os.fspath(base_dir) if base_dir is not None else "."

    def expand(value, variables):
        def repl(match):
            name = match.group(1)
            val = variables.get(name)
            if val is None:
                return ""
            if isinstance(val, list):
                return ";".join(str(x) for x in val)
            return str(val)
        return _cg_re.sub(r"\$\{([A-Za-z0-9_]+)\}", repl, value)

    def split_args(body):
        args = []
        for match in _cg_re.finditer(r'"((?:[^"\\]|\\.)*)"|(\S+)', body):
            if match.group(1) is not None:
                piece = match.group(1)
                piece = piece.replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")
                args.append((piece, True))
            else:
                args.append((match.group(2), False))
        return args

    def resolve_path(raw, variables):
        expanded = expand(raw, variables).strip().strip('"')
        if not expanded or expanded.startswith("$"):
            return None
        if not _cg_os.path.isabs(expanded):
            expanded = _cg_os.path.join(base, expanded)
        norm = _cg_os.path.normpath(expanded)
        try:
            rel = _cg_os.path.relpath(norm, base)
        except ValueError:
            return None
        if rel.startswith(".."):
            return None
        return rel.replace(_cg_os.sep, "/"), norm

    accumulators = {}

    def truthy_value(val):
        if isinstance(val, list):
            val = val[0] if val else ""
        text = str(val)
        if not text:
            return False
        return text.upper() not in ("0", "OFF", "FALSE", "NO", "NOTFOUND", "N", "IGNORE") and not text.endswith("-NOTFOUND")

    def eval_condition(expr, variables):
        """the static subset of cmake's condition language, exactly the
        forms configure-time codegen chains spell: bare variables, quoted
        literals, AND/OR/NOT, STREQUAL/MATCHES/EQUAL comparisons, EXISTS
        and DEFINED probes. host truth seeds the rest: UNIX/WIN32/APPLE are
        configure-time host facts cmake itself evaluates identically."""
        import sys as _cgsys
        expr = expr.strip()
        raw_tokens = _cg_re.findall(r'"((?:[^"\\]|\\.)*)"|([()])|([A-Za-z0-9_+./${}-]+)|(\S+)', expr)
        flat = []
        for quoted, paren, word, other in raw_tokens:
            if quoted:
                flat.append(("lit", quoted))
            elif paren == "(":
                flat.append(("lp", "("))
            elif paren == ")":
                flat.append(("rp", ")"))
            elif word:
                flat.append(("tok", word))
            elif other:
                flat.append(("tok", other))
        pos = [0]

        def host_fact(name):
            upper = name.upper()
            if upper == "UNIX":
                return not _cgsys.platform.startswith("win")
            if upper == "WIN32":
                return _cgsys.platform.startswith("win")
            if upper == "APPLE":
                return _cgsys.platform == "darwin"
            if upper in ("LINUX",):
                return _cgsys.platform.startswith("linux")
            return None

        def resolve_word(word):
            if "${" in word:
                word = expand(word, variables)
            hf = host_fact(word)
            if hf is not None:
                return hf
            if word.upper() in ("ON", "TRUE", "YES", "Y"):
                return True
            if word.upper() in ("OFF", "FALSE", "NO", "NOTFOUND", "N", "IGNORE", "0"):
                return False
            if word in variables:
                return truthy_value(variables[word])
            # an unknown bare word is a literal string in cmake truth —
            # truthy unless it spells a false constant (handled above).
            return True

        def peek():
            return flat[pos[0]] if pos[0] < len(flat) else (None, None)

        def take():
            tok = peek()
            pos[0] += 1
            return tok

        def parse_expr():
            value = parse_term()
            while peek()[1] is not None and str(peek()[1]).upper() == "OR":
                take()
                rhs = parse_term()
                value = bool(value) or bool(rhs)
            return value

        def parse_term():
            value = parse_factor()
            while peek()[1] is not None and str(peek()[1]).upper() == "AND":
                take()
                rhs = parse_factor()
                value = bool(value) and bool(rhs)
            return value

        def parse_factor():
            kind, val = peek()
            if val is not None and str(val).upper() == "NOT":
                take()
                return not parse_factor()
            if kind == "lp":
                take()
                inner = parse_expr()
                if peek()[0] == "rp":
                    take()
                elif str(peek()[1]) == ")":
                    take()
                return inner
            # comparison or bare word: collect words until AND/OR/NOT/paren
            words = []
            while pos[0] < len(flat):
                k2, v2 = peek()
                if k2 in ("lp", "rp") or v2 is None or str(v2).upper() in ("AND", "OR"):
                    break
                take()
                words.append(v2)
            if not words:
                return False
            if len(words) == 1:
                return resolve_word(str(words[0]))
            if len(words) >= 3 and str(words[0]).upper() == "EXISTS":
                path = expand(str(words[1]), variables)
                if not _cg_os.path.isabs(path):
                    path = _cg_os.path.join(base, path)
                return _cg_os.path.exists(path)
            if len(words) >= 3 and str(words[0]).upper() == "DEFINED":
                return str(words[1]) in variables
            if len(words) == 3:
                left, op, right = str(words[0]), str(words[1]).upper(), str(words[2])
                left_v = expand(left, variables) if "${" in left else (variables.get(left) if left in variables else left)
                right_v = expand(right, variables) if "${" in right else (variables.get(right) if right in variables and not right.startswith(('"', "'")) else right)
                if isinstance(left_v, list):
                    left_v = ";".join(str(x) for x in left_v)
                if isinstance(right_v, list):
                    right_v = ";".join(str(x) for x in right_v)
                left_s, right_s = str(left_v), str(right_v)
                if op == "STREQUAL":
                    return left_s == right_s
                if op == "EQUAL":
                    try:
                        return float(left_s) == float(right_s)
                    except ValueError:
                        return False
                if op == "MATCHES":
                    try:
                        return _cg_re.search(right_s, left_s) is not None
                    except _cg_re.error:
                        return False
            return resolve_word(str(words[0]))

        try:
            return bool(parse_expr())
        except Exception:
            return False

    def run_block(lines, start, end, variables):
        i = start
        while i < end:
            line = lines[i].strip()
            i += 1
            if not line:
                continue
            m = _cg_re.match(r"^file\s*\((.*)\)\s*$", line, _cg_re.I | _cg_re.S)
            if m:
                inner = m.group(1)
                parts = split_args(inner)
                if not parts:
                    continue
                mode = parts[0][0].upper()
                if mode in ("APPEND", "WRITE", "REMOVE") and len(parts) >= 2:
                    resolved = resolve_path(parts[1][0], variables)
                    if resolved is None:
                        continue
                    rel, _norm = resolved
                    if mode == "REMOVE":
                        accumulators.pop(rel, None)
                        continue
                    content = "".join(expand(piece, variables) if not quoted else expand(piece, variables) for piece, quoted in [(p, q) for p, q in parts[2:]])
                    if mode == "WRITE":
                        accumulators[rel] = [content]
                    else:
                        accumulators.setdefault(rel, []).append(content)
                    continue
                if mode == "READ" and len(parts) >= 3:
                    # file(READ path var) seeds the whole file as one string —
                    # freetype's ftconfig chain reads the template, rewrites
                    # the probe-driven undef lines in place, and writes the
                    # result back out. without the read the accumulator
                    # produces an empty header.
                    resolved = resolve_path(parts[1][0], variables)
                    if resolved is None:
                        continue
                    _rel, norm = resolved
                    var_name = parts[2][0]
                    try:
                        with open(norm, encoding="utf-8", errors="ignore") as handle:
                            variables[var_name] = handle.read()
                    except OSError:
                        variables[var_name] = ""
                    continue
                if mode == "STRINGS" and len(parts) >= 3:
                    resolved = resolve_path(parts[1][0], variables)
                    if resolved is None:
                        continue
                    _rel, norm = resolved
                    var_name = parts[2][0]
                    try:
                        with open(norm, encoding="utf-8", errors="ignore") as handle:
                            variables[var_name] = [ln.rstrip("\n") for ln in handle]
                    except OSError:
                        variables[var_name] = []
                    continue
                continue
            m = _cg_re.match(r'^string\s*\(\s*REGEX\s+REPLACE\s+"(.*?)"\s+"((?:[^"\\]|\\.)*)"\s+(\S+)\s+"(.*?)"\s*\)\s*$', line, _cg_re.S)
            if m:
                pattern, replacement, out_var, input_text = m.groups()
                input_expanded = expand(input_text, variables)
                # cmake unescapes the quoted replacement before its regex
                # engine reads it: "#define \\1 1" spells the template
                # `#define \1 1` whose \1 is the backreference — feeding
                # the raw spelling to python re reads the backslash as an
                # escape and the substitution writes a literal backslash-one
                # instead of the captured group.
                replacement = replacement.replace("\\\\", "\\")
                try:
                    variables[out_var] = _cg_re.sub(pattern, replacement, input_expanded)
                except _cg_re.error:
                    pass
                continue
            m = _cg_re.match(r"^foreach\s*\(\s*(\S+)\s+IN\s+LISTS\s+(\S+)\s*\)\s*$", line, _cg_re.I)
            if m:
                loop_var, list_var = m.groups()
                depth = 1
                j = i
                while j < end and depth:
                    probe = lines[j].strip().lower()
                    if probe.startswith("foreach"):
                        depth += 1
                    elif probe.startswith("endforeach"):
                        depth -= 1
                    j += 1
                body_end = j - 1
                items = variables.get(list_var) or []
                if isinstance(items, str):
                    items = [items]
                for item in items:
                    child = dict(variables)
                    child[loop_var] = item
                    run_block(lines, i, body_end, child)
                    for key, val in child.items():
                        if key != loop_var and key in variables and not isinstance(val, list):
                            variables[key] = val
                i = j
                continue
            m = _cg_re.match(r"^if\s*\((.*)\)\s*$", line, _cg_re.S)
            if m:
                cond_expr = m.group(1)
                depth = 1
                j = i
                else_at = None
                while j < end and depth:
                    probe = lines[j].strip().lower()
                    if probe.startswith("if"):
                        depth += 1
                    elif probe.startswith("endif"):
                        depth -= 1
                    elif probe.startswith("else") and depth == 1 and else_at is None:
                        else_at = j
                    j += 1
                truthy = eval_condition(cond_expr, variables)
                if truthy:
                    run_block(lines, i, (else_at if else_at is not None else j - 1), variables)
                elif else_at is not None:
                    run_block(lines, else_at + 1, j - 1, variables)
                i = j
                continue
            m = _cg_re.match(r'^set\s*\(\s*([A-Za-z0-9_]+)\s+"?([^")]*)"\s*\)\s*$', line)
            if m:
                variables[m.group(1)] = expand(m.group(2), variables)
                continue

    # logical lines: cmake commands span physical lines freely — freetype's
    # string(REGEX REPLACE ...) chains break across four lines each, and a
    # per-physical-line executor never even sees the command. join lines
    # until the parentheses balance, keeping comment-only lines out of the
    # count exactly like cmake's own parser does.
    raw_lines = text.splitlines()
    lines = []
    pending = ""
    depth = 0
    for raw in raw_lines:
        stripped = raw.strip()
        if not pending and (not stripped or stripped.startswith("#")):
            lines.append(raw)
            continue
        pending = (pending + " " + stripped) if pending else stripped
        depth += stripped.count("(") - stripped.count(")")
        if depth <= 0:
            lines.append(pending)
            pending = ""
            depth = 0
    if pending:
        lines.append(pending)
    seed = dict(seed_vars or {})
    run_block(lines, 0, len(lines), seed)
    return {rel: "".join(pieces) for rel, pieces in accumulators.items()}
