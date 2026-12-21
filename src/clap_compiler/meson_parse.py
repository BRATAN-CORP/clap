"""Meson build file interpreter for adoption.

Meson is a real language: variables, arrays, dicts, method calls, foreach,
if/elif/else, function objects. This module implements the truthful core the
adoption translation needs: project()/subdir()/library()/executable(),
configure_file with configuration_data (both @VAR@ substitution and
#mesondefine form), compiler feature probes executed against the real zig
driver, option defaults from meson_options.txt/meson.options, and the string
and array method vocabulary meson scripts actually use.

The interpreter evaluates, it does not translate textually: meson shares
scope downward through subdir() exactly like a scripting language, so the
evaluation IS the semantics.
"""

from __future__ import annotations

import os
import re as _re
import subprocess
import sys
import hashlib
from pathlib import Path


class MesonError(Exception):
    pass


class _MesonBreak(Exception):
    """control-flow sentinel: break unwinds nested blocks to the foreach."""


class _MesonContinue(Exception):
    """control-flow sentinel: continue unwinds nested blocks to the foreach."""


class _MesonSubdirDone(Exception):
    """control-flow sentinel: subdir_done() unwinds everything up to the
    boundary of the meson.build file spelling it — the remaining statements
    of THAT file never execute, and evaluation resumes in the caller right
    after the subdir() call. gst-plugins-bad gates whole directories on the
    host exactly so: sys/applemedia spells
    'if host_system != darwin: subdir_done()' and on linux every line after
    it — including the MoltenVK fallback whose error() registers a poisoned
    global glslc override — is dead code in real meson."""


# ---------------------------------------------------------------------------
# Lexer / parser for meson expressions
# ---------------------------------------------------------------------------

_TOKEN_RE = _re.compile(
    r"""
    (?P<ws>\s+|\\[ \t]*\n|\#[^\n]*)
  | (?P<fstring>f'''[\s\S]*?'''|f'(?:\\.|[^'\\])*')
  | (?P<string>'''[\s\S]*?'''|'(?:\\.|[^'\\])*')
  | (?P<number>\d+)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>==|!=|<=|>=|\+=|[-+*/%<>=?()[\]{},.:])
""",
    _re.VERBOSE,
)


def _lex(text):
    tokens = []
    pos = 0
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m:
            raise MesonError("meson lex error at %r" % text[pos:pos + 40])
        pos = m.end()
        kind = m.lastgroup
        if kind == "ws":
            continue
        tokens.append((kind, m.group()))
    tokens.append(("eof", ""))
    return tokens


class _Parser:
    def __init__(self, text):
        self.tokens = _lex(text)
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos]

    def next(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def expect_op(self, op):
        kind, val = self.next()
        if kind != "op" or val != op:
            raise MesonError("expected %r got %r" % (op, val))

    def parse_expr(self):
        node = self.parse_or()
        if self.peek() == ("op", "?"):
            self.next()
            yes = self.parse_expr()
            self.expect_op(":")
            no = self.parse_expr()
            return ("ternary", node, yes, no)
        return node

    def parse_or(self):
        left = self.parse_and()
        while self.peek() == ("name", "or"):
            self.next()
            left = ("or", left, self.parse_and())
        return left

    def parse_and(self):
        left = self.parse_not()
        while self.peek() == ("name", "and"):
            self.next()
            left = ("and", left, self.parse_not())
        return left

    def parse_not(self):
        if self.peek() == ("name", "not"):
            self.next()
            return ("not", self.parse_not())
        return self.parse_cmp()

    def parse_cmp(self):
        left = self.parse_add()
        kind, val = self.peek()
        if kind == "op" and val in ("==", "!=", "<", ">", "<=", ">="):
            self.next()
            return ("cmp", val, left, self.parse_add())
        if self.peek() == ("name", "in"):
            self.next()
            return ("in", left, self.parse_add())
        if kind == "name" and val == "not":
            # 'not in'
            save = self.pos
            self.next()
            if self.peek() == ("name", "in"):
                self.next()
                return ("notin", left, self.parse_add())
            self.pos = save
        return left

    def parse_add(self):
        left = self.parse_mul()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"):
            op = self.next()[1]
            left = ("bin", op, left, self.parse_mul())
        return left

    def parse_mul(self):
        left = self.parse_unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"):
            op = self.next()[1]
            left = ("bin", op, left, self.parse_unary())
        return left

    def parse_unary(self):
        if self.peek() == ("op", "-"):
            self.next()
            return ("neg", self.parse_unary())
        return self.parse_postfix()

    def parse_postfix(self):
        node = self.parse_primary()
        while True:
            kind, val = self.peek()
            if kind == "op" and val == ".":
                self.next()
                nkind, name = self.next()
                if nkind != "name":
                    raise MesonError("method name expected")
                if self.peek() == ("op", "("):
                    args, kwargs = self.parse_call_args()
                    node = ("method", node, name, args, kwargs)
                else:
                    node = ("attr", node, name)
            elif kind == "op" and val == "[":
                self.next()
                idx = self.parse_expr()
                self.expect_op("]")
                node = ("index", node, idx)
            else:
                break
        return node

    def parse_call_args(self):
        self.expect_op("(")
        args = []
        kwargs = {}
        while self.peek() != ("op", ")"):
            # kwarg: name : expr
            if self.peek()[0] == "name" and self.tokens[self.pos + 1] == ("op", ":"):
                key = self.next()[1]
                self.next()
                kwargs[key] = self.parse_expr()
            else:
                args.append(self.parse_expr())
            if self.peek() == ("op", ","):
                self.next()
            elif self.peek() != ("op", ")"):
                raise MesonError("call args parse error near %r" % (self.peek(),))
        self.expect_op(")")
        return args, kwargs

    def parse_primary(self):
        kind, val = self.next()
        if kind == "string":
            return ("str", _unquote(val))
        if kind == "fstring":
            return ("fstr", _unquote(val[1:]))
        if kind == "number":
            return ("num", int(val))
        if kind == "name":
            if val == "true":
                return ("bool", True)
            if val == "false":
                return ("bool", False)
            if self.peek() == ("op", "("):
                args, kwargs = self.parse_call_args()
                return ("call", val, args, kwargs)
            return ("var", val)
        if kind == "op" and val == "(":
            node = self.parse_expr()
            self.expect_op(")")
            return node
        if kind == "op" and val == "[":
            items = []
            while self.peek() != ("op", "]"):
                items.append(self.parse_expr())
                if self.peek() == ("op", ","):
                    self.next()
                elif self.peek() != ("op", "]"):
                    raise MesonError("array parse error")
            self.expect_op("]")
            return ("array", items)
        if kind == "op" and val == "{":
            # the pairs must stay a list: keying the parse-time dict by the
            # key node only works while the node is a pure tuple, and any
            # computed key ('x-@0@'.format(v)) is a tuple with an args list
            # inside — unhashable, and every glib/gobject/gio test-harness
            # dict literal died at parse time with exactly that error.
            items = []
            while self.peek() != ("op", "}"):
                k = self.parse_expr()
                self.expect_op(":")
                items.append((k, self.parse_expr()))
                if self.peek() == ("op", ","):
                    self.next()
            self.expect_op("}")
            return ("dict", items)
        raise MesonError("unexpected token %r %r" % (kind, val))


def _unquote(token):
    if token.startswith("'''"):
        body = token[3:-3]
    else:
        body = token[1:-1]
    return body.replace("\\'", "'").replace("\\\\", "\x00BSL\x00").replace("\\n", "\n").replace("\\t", "\t").replace("\x00BSL\x00", "\\")


def parse_expression(text):
    parser = _Parser(text)
    node = parser.parse_expr()
    return node


# ---------------------------------------------------------------------------
# Statement splitting: meson is newline-insensitive inside brackets
# ---------------------------------------------------------------------------

_KEYWORDS_BLOCK = ("if", "elif", "else", "endif", "foreach", "endforeach")


def split_statements(text):
    """Split a meson.build into logical statements, respecting brackets and strings."""
    statements = []
    current = []
    depth = 0
    pos = 0
    n = len(text)
    in_string = None
    while pos < n:
        ch = text[pos]
        if in_string:
            current.append(ch)
            if ch == "\\" and in_string == "'":
                if pos + 1 < n:
                    current.append(text[pos + 1])
                    pos += 2
                    continue
            elif text.startswith(in_string, pos):
                if in_string == "'''" and text.startswith("'''", pos):
                    # already appended first ', need two more
                    pass
                in_string = None
            pos += 1
            continue
        if ch == "#":
            end = text.find("\n", pos)
            if end == -1:
                end = n
            pos = end
            continue
        if text.startswith("'''", pos):
            in_string = "'''"
            current.append("'''")
            pos += 3
            continue
        if ch == "'":
            in_string = "'"
            current.append(ch)
            pos += 1
            continue
        if ch in "([{":
            depth += 1
            current.append(ch)
            pos += 1
            continue
        if ch in ")]}":
            depth -= 1
            current.append(ch)
            pos += 1
            continue
        if ch == "\n":
            pos += 1
            if depth == 0 and current and current[-1] == "\\":
                # meson truth: backslash-newline is a line continuation at any
                # depth, not just inside brackets — qemu chains feature
                # methods across five lines as `get_option('modules') \` +
                # `.require(...)` with the dot opening the next line, and
                # ending the statement at the backslash strands the chain as
                # a leading-dot fragment that never evaluates.
                current.pop()
            elif depth == 0:
                line = "".join(current).strip()
                current = []
                if line:
                    statements.append(line)
            elif current and current[-1] == "\\":
                # meson truth: backslash-newline is a line continuation and
                # vanishes whole — xkbcommon wraps a has_header_symbol call
                # across three lines exactly so. the bracketed-newline fold
                # below would otherwise strand the backslash as a lone token.
                current.pop()
            else:
                current.append(" ")
            continue
        current.append(ch)
        pos += 1
    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


# ---------------------------------------------------------------------------
# Runtime objects
# ---------------------------------------------------------------------------

class ConfData:
    def __init__(self):
        self.values = {}

    def set(self, key, value=True):
        self.values[key] = value

    def set10(self, key, value):
        self.values[key] = 1 if value else 0

    def set_quoted(self, key, value):
        self.values[key] = '"%s"' % value

    def has(self, key):
        return key in self.values

    def get(self, key, default=None):
        return self.values.get(key, default)


class IncludeDirs:
    def __init__(self, paths):
        self.paths = list(paths)


class GeneratedFile:
    """A configure_file or custom_target output — a build-side artifact."""
    def __init__(self, output_name, source_dir, build_dir):
        self.output_name = output_name
        self.source_dir = source_dir
        self.build_dir = build_dir

    def __getitem__(self, index):
        # meson truth: custom_target[i] yields the i-th output — even for a
        # single-output target, where clap collapses the return onto the
        # bare file object. accesskit-c spells rust_artifacts[0] for its
        # cargo-built staticlib exactly so, and without the indexing the
        # donor never reaches the link_whole channel.
        if index == 0:
            return self
        raise IndexError(index)

    def path(self):
        return str(Path(self.build_dir) / self.output_name)

    def full_path(self):
        # meson truth: full_path() on a generated output is the absolute
        # build-side location — wayland-protocols spells it straight into a
        # replace.py dictionary, and the missing method stringified None
        # into `#include "None"` across every generated protocol test unit.
        return self.path()

    def found(self):
        # generated files always exist as far as the dependency graph is
        # concerned — consumers spell custom_target outputs through
        # .found() gates exactly like dependency answers.
        return True


class MesonTarget:
    def __init__(self, name, kind, sources, kwargs, source_dir, build_dir=None):
        self.name = name
        self.kind = kind  # library/executable/shared_library/static_library/both
        self.sources = sources
        self.kwargs = kwargs
        self.source_dir = source_dir
        self.build_dir = build_dir

    def get_static_lib(self, *args, **kwargs):
        # meson truth: on a both_libraries object this selects the static
        # flavor. extraction emits the static archive for both_libraries, so
        # the flavor selection is the identity here — object code is the same
        # either way and static objects are position-independent by default.
        return self

    def get_shared_lib(self, *args, **kwargs):
        # see get_static_lib — the emitted artifact carries the same objects.
        return self

    def extract_all_objects(self, *args, **kwargs):
        # meson truth: extract_all_objects yields the target's compiled
        # objects for reuse through the objects: kwarg — wlroots builds its
        # internal-symbol test harness library out of lib_wlr's objects
        # exactly so. at clap's source granularity the honest equivalent is
        # the target itself, which the objects: splice reads.
        return self

    def private_dir_include(self):
        # meson truth: private_dir_include() is the target's own build-side
        # directory spelled as an include surface — sibling targets consuming
        # generated private headers reach them through exactly this. xkbcommon
        # spells wayland_extra_protocols_lib.private_dir_include() for the
        # scanner outputs of the tools tree.
        if self.build_dir is not None:
            return IncludeDirs([str(self.build_dir)])
        return IncludeDirs([])

    def full_path(self):
        # meson truth: full_path() on a build target is where the artifact
        # lands — used by test() spellings and install logic; the adoption
        # truth is the build-side name.
        return self.name

    def path(self):
        return self.name


class InternalDep:
    def __init__(self, kwargs):
        self.kwargs = kwargs
        self.declared_in = None

    def type_name(self):
        return "internal"

    def found(self):
        return True

    def partial_dependency(self, *args, **kwargs):
        # meson truth: a partial projection of an internal dependency is the
        # same dependency with a subset of its surface — the compile truth
        # consumers need is already whole, so the projection is identity.
        return self

    def as_link_whole(self, *args, **kwargs):
        # meson truth: as_link_whole() yields the dependency with its
        # link_with entries promoted to whole-archive embedding — wayfire
        # spells json.as_link_whole() so libwayfire carries wfjson's units
        # inside itself exactly as a link_whole kwarg would. model it as a
        # copy whose link_with surface additionally lives in link_whole; the
        # splice reads the dependency channel exactly so.
        projected = InternalDep(dict(self.kwargs))
        linked = self.kwargs.get("link_with")
        if linked is not None:
            existing = projected.kwargs.get("link_whole")
            merged = []
            if existing is not None:
                merged.extend(existing if isinstance(existing, list) else [existing])
            merged.extend(linked if isinstance(linked, list) else [linked])
            projected.kwargs["link_whole"] = merged
        projected.declared_in = self.declared_in
        return projected

    def get_variable(self, varname=None, default=None, *args, **kwargs):
        variables = self.kwargs.get("variables") or {}
        # meson truth: get_variable(pkgconfig: 'x', internal: 'y') answers
        # the internal variable for an internal dependency — wayland's
        # scanner override carries variables: {'wayland_scanner': ...} and
        # every wayland-protocols-style consumer reaches the composition's
        # own scanner through exactly this spelling.
        if isinstance(variables, dict):
            internal_name = kwargs.get("internal")
            if internal_name is not None and internal_name in variables:
                return variables[internal_name]
            if varname is not None and varname in variables:
                return variables[varname]
        # variables spelled as a list of 'key=value' strings — the pkgconfig
        # generate form — parse into the same lookup surface.
        if isinstance(variables, list):
            parsed = {}
            for entry in variables:
                text = str(entry)
                if "=" in text:
                    key, _, val = text.partition("=")
                    parsed[key.strip()] = val.strip()
            internal_name = kwargs.get("internal")
            if internal_name is not None and internal_name in parsed:
                return parsed[internal_name]
            if varname is not None and varname in parsed:
                return parsed[varname]
        if default is not None:
            return default
        return kwargs.get("default_value", "")

    def version(self):
        # meson truth: a dependency resolved through its fallback answers
        # the fallback subproject's project() version — wlroots gates
        # HAVE_LIBLIFTOFF_0_5 on libliftoff.version() >= 0.5.0 picking the
        # four-argument liftoff_output_apply, and an empty answer compiles
        # the wrong branch of every versioned call site.
        return getattr(self, "_fallback_version", "")

    def name(self):
        return ""



def _substitute_outputs(argv, outputs, build_dir):
    # meson truth: @OUTPUT@ in a multi-output custom_target expands as one
    # argv element PER output — a codegen tool spelling two outputs receives
    # both paths as separate arguments. substituting only the first shifts
    # every later argument left, and fontconfig's makealias wrote its tail
    # header over the generated fontconfig.h exactly so. embedded spellings
    # inside a larger string collapse to the first output.
    out_paths = [str(build_dir / str(out)) for out in outputs]
    result = []
    for a in argv:
        if a == "@OUTPUT@" and len(out_paths) > 1:
            result.extend(out_paths)
        else:
            for oidx, path in enumerate(out_paths):
                a = a.replace("@OUTPUT%d@" % oidx, path)
            if out_paths:
                a = a.replace("@OUTPUT@", out_paths[0])
            result.append(a)
    return result

def _input_paths(inputs, current_dir):
    # a custom_target input is either a source-tree file or a generated one —
    # configure_file outputs live in the build tree (gstreamer's grammar.y),
    # and str() of the object is only its bare output name.
    paths = []
    for item in _flatten(inputs):
        if isinstance(item, GeneratedFile):
            paths.append(item.path())
            continue
        text = str(item)
        paths.append(text if os.path.isabs(text) else str(current_dir / text))
    return paths


def _prefix_text(value):
    if isinstance(value, list):
        return "\n".join(stringify(v) for v in value)
    return stringify(value) if value else ""

class Compiler:
    def __init__(self, interp, lang):
        self.interp = interp
        self.lang = lang

    def get_define(self, *args, **kwargs):
        # meson truth: get_define answers the macro's expansion text —
        # wlroots gates its egl renderer on EGL_EGLEXT_VERSION >= 20210604
        # read exactly so, and a stub empty answer disabled egl.c inside
        # libwlroots leaving wlr_egl_create_sync undefined for every example.
        # the preprocessor's own -dM dump IS compile-time truth.
        name = str(args[0]) if args else ""
        if not name:
            return ""
        prefix = _prefix_text(kwargs.get("prefix"))
        cache_key = "define:%s:%s" % (name, prefix)
        cached = self.interp.probe_cache.get(cache_key)
        if cached is not None:
            return cached
        import tempfile
        value = ""
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / "probe.c"
                src.write_text(prefix + "\n", encoding="utf-8")
                proc = subprocess.run(
                    [self.interp.zig, "cc", "-E", "-dM", str(src)],
                    capture_output=True, timeout=60, text=True,
                )
                for line in (proc.stdout or "").splitlines():
                    parts = line.split(None, 2)
                    if len(parts) >= 3 and parts[0] == "#define" and parts[1] == name:
                        value = parts[2].strip()
                        break
                    if len(parts) == 2 and parts[0] == "#define" and parts[1] == name:
                        value = "1"
                        break
        except Exception:
            value = ""
        self.interp.probe_cache[cache_key] = value
        return value

    def cmd_array(self):
        return []

    def get_linker_id(self):
        # clap compiles and links through zig, whose linker driver is lld.
        return "ld.lld"

    def _probe_compile(self, source, args=None):
        return self.interp.probe_compile(source, self.lang, args or [])

    def has_header(self, header, args=None, kwargs=None):
        kwargs = kwargs or {}
        if kwargs.get("required") is False or True:
            pass
        # meson truth: has_header is a PREPROCESS-only existence check —
        # meson's own template is exactly the __has_include spell below and
        # its docstring promises true whenever the file exists, even when the
        # header cannot compile semantically. EGL/eglext.h is the canonical
        # case: it references EGLDisplay without including egl.h first, so a
        # full compile probe always fails while every real meson consumer
        # (gst-plugins-base's entire egl detection chain among them) answers
        # true. the prefix kwarg rides ahead exactly like meson.
        prefix = _prefix_text(kwargs.get("prefix"))
        source = (
            (prefix + "\n") if prefix else ""
        ) + (
            '#ifdef __has_include\n'
            ' #if !__has_include("%s")\n'
            '  #error "Header \'%s\' could not be found"\n'
            ' #endif\n'
            '#else\n'
            ' #include <%s>\n'
            '#endif\n'
        ) % (header, header, header)
        probe_args = [str(a) for a in _flatten(kwargs.get("args") or [])]
        return self.interp.probe_preprocess(
            source, self.lang, args=probe_args + self._dep_compile_flags(kwargs)
        )

    def has_function(self, func, args=None, kwargs=None):
        kwargs = kwargs or {}
        includes = _prefix_text(kwargs.get("prefix"))
        if includes:
            # meson truth: with a prefix the headers carry the declaration —
            # the probe takes the function's address, and a fake prototype
            # would collide with the real one (strndup's restrict signature).
            source = (
                includes + "\n"
                + "int main(void){void *p=(void*)(long)&%s;return p!=0?0:1;}\n" % func
            )
        else:
            source = "char %s(void);\nint main(void){%s();return 0;}\n" % (func, func)
        # link required for function presence — honoring the dependencies
        # kwarg exactly like meson: XRenderCreateLinearGradient only links
        # when -lXrender rides along. the args kwarg rides too — pipewire's
        # memfd_create probe only answers true with -D_GNU_SOURCE on the line,
        # exactly like the glibc header contract.
        probe_args = [str(a) for a in _flatten(kwargs.get("args") or [])]
        return self.interp.probe_link(source, self.lang, args=probe_args + self._dep_flags(kwargs))

    def _dep_compile_flags(self, kwargs):
        # the compile half of a dependency surface: include dirs only —
        # a compile-only probe dies on stray -l tokens the linker never
        # consumes, so the two channels stay separate.
        flags = []
        # meson truth: the include_directories kwarg itself rides the probe —
        # gst-plugins-base spells has_header('EGL/eglext.h',
        # include_directories: compat_includes) exactly so.
        incdir_kwarg = (kwargs or {}).get("include_directories")
        if incdir_kwarg is not None:
            for sub in _flatten(incdir_kwarg if isinstance(incdir_kwarg, list) else [incdir_kwarg]):
                if isinstance(sub, IncludeDirs):
                    for inc_path in sub.paths:
                        text = str(inc_path)
                        if text and ("-I" + text) not in flags:
                            flags.append("-I" + text)
        deps = (kwargs or {}).get("dependencies")
        if deps is None:
            return flags
        if not isinstance(deps, list):
            deps = [deps]
        for dep in _flatten(deps):
            if isinstance(dep, SystemDep):
                dep._resolve()
                for inc in dep.include_dirs:
                    text = str(inc)
                    if text and text not in flags:
                        flags.append("-I" + text if not text.startswith("-I") else text)
            elif isinstance(dep, InternalDep):
                inner_inc = dep.kwargs.get("include_directories")
                if inner_inc is not None:
                    for sub in _flatten(inner_inc if isinstance(inner_inc, list) else [inner_inc]):
                        if isinstance(sub, IncludeDirs):
                            for inc_path in sub.paths:
                                text = str(inc_path)
                                if text and ("-I" + text) not in flags:
                                    flags.append("-I" + text)
        return flags

    def _dep_flags(self, kwargs):
        flags = []
        deps = (kwargs or {}).get("dependencies")
        if deps is None:
            return flags
        if not isinstance(deps, list):
            deps = [deps]
        for dep in deps:
            if isinstance(dep, SystemDep):
                dep._resolve()
                for lib in dep.link_libs:
                    text = str(lib)
                    if text.startswith("-l") or text.startswith("-L"):
                        flags.append(text)
                    elif text:
                        flags.append("-l" + text)
        # link probes compile first — the include surface rides along or
        # the probe never even reaches the link stage.
        return self._dep_compile_flags(kwargs) + flags

    def has_header_symbol(self, header, symbol, args=None, kwargs=None):
        kwargs = kwargs or {}
        prefix = _prefix_text(kwargs.get("prefix"))
        # meson truth verbatim (compilers/mixins/clike.py): one probe shape
        # covers every symbol kind — macros are exempted by the #ifndef
        # guard, functions decay to pointers in the bare statement, variables
        # read as themselves, and TYPES compile as empty declarations (a
        # warning in both gcc and clang, never an error). nghttp2 probes
        # has_header_symbol('sys/types.h', 'ssize_t') — the address-of shape
        # answered false for the typedef, configuration.set('ssize_t','int')
        # fired, and the generated config.h macro-replaced the system type
        # in every translation unit.
        source = (
            prefix + "\n#include <%s>\nint main(void){\n#ifndef %s\n%s;\n#endif\nreturn 0;}\n" % (header, symbol, symbol)
        )
        return self._probe_compile(source)

    def compute_int(self, expr, args=None, kwargs=None):
        # meson truth: compute_int evaluates a compile-time constant integer
        # expression. probe candidates by the array-size trick; the guess
        # kwarg is tried first exactly because trees pass the expected host
        # value there.
        kwargs = kwargs or {}
        prefix = _prefix_text(kwargs.get("prefix"))
        low = kwargs.get("low")
        high = kwargs.get("high")
        candidates = []
        guess = kwargs.get("guess")
        if isinstance(guess, int):
            candidates.append(guess)
        if isinstance(low, int) and isinstance(high, int) and 0 < high - low < 4096:
            candidates.extend(range(low, high + 1))
        else:
            candidates.extend(range(0, 65))
            candidates.extend([128, 256, 512, 1024, 4096, -1])
        seen = set()
        for value in candidates:
            if value in seen:
                continue
            seen.add(value)
            source = (
                prefix + "\n"
                "int main(void){static char _x[((long long)(%s)) == (%d) ? 1 : -1];(void)_x;return 0;}\n"
                % (expr, value)
            )
            if self._probe_compile(source):
                return value
        return -1

    def has_type(self, typename, args=None, kwargs=None):
        kwargs = kwargs or {}
        prefix = _prefix_text(kwargs.get("prefix"))
        if not prefix:
            prefix = "#include <sys/types.h>\n#include <stdio.h>\n#include <stdlib.h>\n"
        source = prefix + "\nvoid exists(void){%s x;(void)x;}\nint main(void){return 0;}\n" % typename
        return self._probe_compile(source)

    def sizeof(self, typename, args=None, kwargs=None):
        # compile-and-run style answer via host truth table for common types
        kwargs = kwargs or {}
        import sys as _sys
        table = {
            "char": 1, "short": 2, "int": 4, "long": 4 if _sys.platform == "win32" else 8,
            "long long": 8, "void *": 8, "size_t": 8, "off_t": 8, "float": 4, "double": 8,
            "unsigned char": 1, "unsigned short": 2, "unsigned int": 4, "unsigned long": 4 if _sys.platform == "win32" else 8,
            "unsigned long long": 8, "ptrdiff_t": 8, "ssize_t": 8, "wchar_t": 4,
        }
        key = typename.strip()
        if key in table:
            return table[key]
        # meson trees spell pointer types both ways: 'void*' and 'void *'
        # are the same type — normalize whitespace around stars.
        import re as _re
        norm = _re.sub(r"\s*\*\s*", " *", key).strip()
        norm = _re.sub(r"\s+", " ", norm)
        if norm in table:
            return table[norm]
        # compile-time probe truth for everything else: the compiler knows
        # the answer even when the table does not.
        probe = "int main(void){static char x[sizeof(%s) == %d ? 1 : -1];(void)x;return 0;}"
        for guess in (2, 4, 8, 16, 1):
            if self._probe_compile(probe % (key, guess)):
                return guess
        return -1

    def _source_text(self, source):
        # cc.compiles/cc.links accept files() objects — meson compiles the
        # file contents, not the path string.
        if isinstance(source, list):
            if len(source) == 1:
                source = source[0]
            else:
                parts = [self._source_text(s) for s in source]
                return "\n".join(p for p in parts if p)
        text = str(source)
        candidate = self.interp.current_dir / text
        if "\n" not in text and len(text) < 300 and candidate.exists():
            try:
                return candidate.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                pass
        return text

    def compiles(self, source, args=None, kwargs=None):
        return self._probe_compile(self._source_text(source))

    def links(self, source, args=None, kwargs=None):
        # meson truth: cc.links compiles AND links the probe with the caller's
        # args — libva spells cc.links(probe, args: ['-shared', symfile_arg])
        # to test version-script support, and the answer is meaningless
        # without the flags reaching the link line.
        kwargs = kwargs or {}
        probe_args = list(args or [])
        if not probe_args:
            kw_args = kwargs.get("args")
            if kw_args:
                probe_args = list(_flatten(kw_args if isinstance(kw_args, list) else [kw_args]))
        return self.interp.probe_link(self._source_text(source), self.lang, args=[str(a) for a in probe_args])

    def get_id(self):
        return "clang"

    def get_argument_syntax(self):
        return "gcc"

    def has_argument(self, arg):
        # meson truth: a compiler answers support for a warning flag not by
        # failing but by diagnosing it — clang compiles cleanly with
        # -Wduplicated-branches while printing 'unknown warning option', and
        # a naive success probe answers true for every gcc-only spelling in
        # existence. meson's own probe treats the diagnostic as the answer:
        # supported means accepted without complaint.
        if not isinstance(arg, str) or not arg.startswith("-W"):
            return self._probe_compile("int main(void){return 0;}\n", args=[arg] if isinstance(arg, str) else [])
        key = hashlib.sha256(("hasarg" + arg + self.lang).encode()).hexdigest()
        cache = getattr(self.interp, "_hasarg_cache", None)
        if cache is None:
            cache = self.interp._hasarg_cache = {}
        if key in cache:
            return cache[key]
        import subprocess as _sp
        import tempfile as _tf
        supported = False
        try:
            with _tf.TemporaryDirectory() as tmp:
                probe_src = Path(tmp) / ("probe" + (".cpp" if self.lang in ("cpp", "c++") else ".c"))
                probe_src.write_text("int main(void){return 0;}\n", encoding="utf-8")
                driver = [self.interp.zig, "c++" if probe_src.suffix == ".cpp" else "cc"]
                proc = _sp.run(driver + [arg, "-c", str(probe_src), "-o", str(Path(tmp) / "probe.o")], capture_output=True, timeout=60)
                stderr = (proc.stderr or b"").decode(errors="replace").lower()
                complained = "unknown warning" in stderr or "argument unused" in stderr or "optimization flag" in stderr and "not supported" in stderr
                supported = proc.returncode == 0 and not complained
        except Exception:
            supported = False
        cache[key] = supported
        return supported

    def has_multi_arguments(self, args):
        return all(self.has_argument(a) for a in args)

    def first_supported_argument(self, args):
        for a in args:
            if self.has_argument(a):
                return a
        return ""

    def first_supported_link_argument(self, args):
        # meson truth: the link-argument sibling — first spelling the linker
        # accepts wins, empty when none do.
        for a in args:
            if self.has_link_argument(a):
                return a
        return ""

    def get_supported_arguments(self, args):
        return [a for a in args if self.has_argument(a)]

    def get_supported_link_arguments(self, args):
        # meson truth: supported means the LINKER accepts the flag — cairo
        # gates '-Wl,-Bsymbolic-functions' exactly so, and zig's lld rejects
        # the spelling where bfd accepts it. answering everything blindly
        # poisons the link line the moment link_args honestly emit.
        return [a for a in args if self.has_link_argument(a)]

    def preprocess(self, *args, **kwargs):
        # cc.preprocess compiles nothing: it runs the compiler's own -E over
        # the inputs and the output is the preprocessed text — fontconfig's
        # fcobjshash chain feeds a preprocessed gperf grammar to gperf itself.
        # same trust contract as every other adoption-time codegen.
        interp = self.interp
        kwargs = kwargs or {}
        output = kwargs.get("output") or ""
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        produced = []
        inputs = [str(a) for a in _flatten(args)]
        out_names = output if isinstance(output, list) else [output] * len(inputs)
        if isinstance(output, str) and output and len(inputs) > 1 and "@" not in output:
            out_names = [output] * len(inputs)
        for idx, inp in enumerate(inputs):
            src = interp.current_dir / inp
            if not src.exists():
                alt = Path(inp)
                if alt.exists():
                    src = alt
                else:
                    continue
            out_name = out_names[idx] if idx < len(out_names) else ""
            if not out_name or "@" in str(out_name):
                stem = Path(inp).stem
                out_name = stem + ".i"
            out_path = build_dir / str(out_name)
            try:
                proc = subprocess.run(
                    [interp.zig, "cc", "-E", str(src)],
                    capture_output=True, timeout=90,
                    cwd=str(interp.current_dir),
                )
                if proc.returncode == 0:
                    # linemarkers are noise for downstream grammar tools:
                    # gperf re-emits them inline inside the declarations it
                    # generates (const # 1 "file" * — a syntax error), while
                    # they carry no meaning for the consumer of preprocessed
                    # text. cutout-style extractors pass every nonempty line
                    # through, so the strip has to happen here.
                    text = proc.stdout.decode("utf-8", errors="replace")
                    lines = [
                        line for line in text.splitlines()
                        if not _re.match(r"^\s*#\s*\d", line)
                    ]
                    out_path.write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
            except Exception:
                pass
            gen = GeneratedFile(str(out_name), str(interp.current_dir), str(build_dir))
            produced.append(gen)
            interp.configure_outputs.append((str(out_path), str(build_dir)))
        return produced if len(produced) != 1 else (produced[0] if produced else None)

    def find_library(self, name, **kwargs):
        # cc.find_library('m') is a linker probe, not a pkg-config lookup —
        # libm has no .pc file yet every posix linker resolves -lm.
        probe = "int main(void){return 0;}\n"
        found = self.interp.probe_link(probe, self.lang, ["-l" + str(name)])
        dep = SystemDep(str(name), check=False, required=kwargs.get("required", True))
        dep._found_override = found
        if found and str(name) not in dep.link_libs:
            dep.link_libs.append(str(name))
        return dep

    def has_link_argument(self, arg):
        probe = "int main(void){return 0;}\n"
        return bool(self.interp.probe_link(probe, self.lang, [str(arg)]))

    def has_function_attribute(self, name):
        # zig is clang: the GNU attribute vocabulary is present, dllexport
        # is a windows spelling that is not.
        return name not in ("dllexport",)

    # meson truth: attribute probes are per-attribute TUs, spelled exactly as
    # meson's own c_function_attributes table (itself the autoconf-archive
    # ax_gcc_func_attribute shapes, carried verbatim for probe parity).
    _FUNCTION_ATTRIBUTE_PROBES = {
    'alias': '''
        int foo(void) { return 0; }
        int bar(void) __attribute__((alias("foo")));''',
    'aligned':
        'int foo(void) __attribute__((aligned(32)));',
    'alloc_size':
        'void *foo(int a) __attribute__((alloc_size(1)));',
    'always_inline':
        'inline __attribute__((always_inline)) int foo(void) { return 0; }',
    'artificial':
        'inline __attribute__((artificial)) int foo(void) { return 0; }',
    'cold':
        'int foo(void) __attribute__((cold));',
    'const':
        'int foo(void) __attribute__((const));',
    'constructor':
        'int foo(void) __attribute__((constructor));',
    'constructor_priority':
        'int foo( void ) __attribute__((__constructor__(65535/2)));',
    'counted_by':
        '''
        struct foo {
            unsigned int count;
            char bar[] __attribute__((counted_by(count)));
        };
        ''',
    'deprecated':
        'int foo(void) __attribute__((deprecated("")));',
    'destructor':
        'int foo(void) __attribute__((destructor));',
    'dllexport':
        '__declspec(dllexport) int foo(void) { return 0; }',
    'dllimport':
        '__declspec(dllimport) int foo(void);',
    'error':
        'int foo(void) __attribute__((error("")));',
    'externally_visible':
        'int foo(void) __attribute__((externally_visible));',
    'fallthrough': '''
        int foo( void ) {
          switch (0) {
            case 1: __attribute__((fallthrough));
            case 2: break;
          }
          return 0;
        };''',
    'flatten':
        'int foo(void) __attribute__((flatten));',
    'format':
        'int foo(const char * p, ...) __attribute__((format(printf, 1, 2)));',
    'format_arg':
        'char * foo(const char * p) __attribute__((format_arg(1)));',
    'force_align_arg_pointer':
        '__attribute__((force_align_arg_pointer)) int foo(void) { return 0; }',
    'gnu_inline':
        'inline __attribute__((gnu_inline)) int foo(void) { return 0; }',
    'hot':
        'int foo(void) __attribute__((hot));',
    'ifunc':
        ('int my_foo(void) { return 0; }'
         'static int (*resolve_foo(void))(void) { return my_foo; }'
         'int foo(void) __attribute__((ifunc("resolve_foo")));'),
    'leaf':
        '__attribute__((leaf)) int foo(void) { return 0; }',
    'malloc':
        'int *foo(void) __attribute__((malloc));',
    'noclone':
        'int foo(void) __attribute__((noclone));',
    'noinline':
        '__attribute__((noinline)) int foo(void) { return 0; }',
    'nonnull':
        'int foo(char * p) __attribute__((nonnull(1)));',
    'noreturn':
        'int foo(void) __attribute__((noreturn));',
    'nothrow':
        'int foo(void) __attribute__((nothrow));',
    'null_terminated_string_arg':
        'int foo(const char * p) __attribute__((null_terminated_string_arg(1)));',
    'optimize':
        '__attribute__((optimize(3))) int foo(void) { return 0; }',
    'packed':
        'struct __attribute__((packed)) foo { int bar; };',
    'pure':
        'int foo(void) __attribute__((pure));',
    'returns_nonnull':
        'int *foo(void) __attribute__((returns_nonnull));',
    'section': '''
        #if defined(__APPLE__) && defined(__MACH__)
            extern int foo __attribute__((section("__BAR,__bar")));
        #else
            extern int foo __attribute__((section(".bar")));
        #endif''',
    'sentinel':
        'int foo(const char *bar, ...) __attribute__((sentinel));',
    'unused':
        'int foo(void) __attribute__((unused));',
    'used':
        'int foo(void) __attribute__((used));',
    'vector_size':
        '__attribute__((vector_size(32))); int foo(void) { return 0; }',
    'visibility': '''
        int foo_def(void) __attribute__((visibility("default"))); int foo_def(void) { return 0; }
        int foo_hid(void) __attribute__((visibility("hidden"))); int foo_hid(void) { return 0; }
        int foo_int(void) __attribute__((visibility("internal"))); int foo_int(void) { return 0; }''',
    'visibility:default':
        'int foo(void) __attribute__((visibility("default"))); int foo(void) { return 0; }',
    'visibility:hidden':
        'int foo(void) __attribute__((visibility("hidden"))); int foo(void) { return 0; }',
    'visibility:internal':
        'int foo(void) __attribute__((visibility("internal"))); int foo(void) { return 0; }',
    'visibility:protected':
        'int foo(void) __attribute__((visibility("protected"))); int foo(void) { return 0; }',
    'warning':
        'int foo(void) __attribute__((warning("")));',
    'warn_unused_result':
        'int foo(void) __attribute__((warn_unused_result));',
    'weak':
        'int foo(void) __attribute__((weak));',
    'weakref': '''
        static int foo(void) { return 0; }
        static int var(void) __attribute__((weakref("foo")));''',
    'retain': '__attribute__((retain)) int x;',
}


    def get_supported_function_attributes(self, names):
        # meson truth: each attribute is probed by compiling the TU that uses
        # it — mesa derives its entire HAVE_FUNC_ATTRIBUTE_* define surface
        # (noreturn among them, without which every switch-defaulting vtn
        # unit dies on -Werror=return-type) from exactly this iteration.
        if isinstance(names, str):
            names = [names]
        supported = []
        for name in names:
            probe = self._FUNCTION_ATTRIBUTE_PROBES.get(str(name))
            if probe is None:
                continue
            if self._probe_compile(probe + "\n"):
                supported.append(str(name))
        return supported

    def has_member(self, typename, member, **kwargs):
        # meson truth: the probe is a compile of a TU touching the member —
        # libcheck gates its timespec redefinition on exactly this answer.
        includes = _prefix_text((kwargs or {}).get("prefix"))
        source = (
            includes + "\n"
            + "int main(void){%s probe;(void)probe.%s;return 0;}\n" % (typename, member)
        )
        return self._probe_compile(source)

    def has_members(self, typename, *members, **kwargs):
        includes = _prefix_text((kwargs or {}).get("prefix"))
        touches = "".join("(void)probe.%s;" % m for m in members)
        source = (
            includes + "\n"
            + "int main(void){%s probe;%sreturn 0;}\n" % (typename, touches)
        )
        return self._probe_compile(source)

    def run(self, *a, **k):
        return RunResult(1, "", "")

    def symbols_have_header_prefix(self, *a, **k):
        return False

    def check_header(self, header, **kwargs):
        # meson truth: check_header is the COMPILE-semantics sibling of
        # has_header — the header must not only exist but compile, which is
        # exactly the probe has_header deliberately is not.
        kwargs = kwargs or {}
        prefix = _prefix_text(kwargs.get("prefix"))
        source = (prefix + "\n" if prefix else "") + "#include <%s>\nint main(void){return 0;}\n" % header
        probe_args = [str(a) for a in _flatten(kwargs.get("args") or [])]
        return self._probe_compile(source, args=probe_args + self._dep_compile_flags(kwargs))

    def alignment(self, typename, **kwargs):
        return -1


class RunResult:
    def __init__(self, rc, stdout, stderr):
        self._rc = rc
        self._stdout = stdout
        self._stderr = stderr

    def returncode(self):
        return self._rc

    def stdout(self):
        return self._stdout

    def stderr(self):
        return self._stderr

    def compiled(self):
        return self._rc == 0


class HostMachine:
    def system(self):
        if sys.platform == "darwin":
            return "darwin"
        if sys.platform.startswith("linux"):
            return "linux"
        if sys.platform.startswith("win"):
            return "windows"
        return sys.platform

    def cpu_family(self):
        import platform
        machine = platform.machine().lower()
        if machine in ("x86_64", "amd64"):
            return "x86_64"
        if machine in ("aarch64", "arm64"):
            return "aarch64"
        return machine

    def cpu(self):
        return self.cpu_family()

    def endian(self):
        return "little"


class BuildMachine(HostMachine):
    pass


class MesonObject:
    def __init__(self, interp):
        self.interp = interp

    def _scoped_project_entry(self):
        interp = self.interp
        best = None
        for scope_dir, _name, _version in interp.project_scopes:
            try:
                if str(interp.current_dir).startswith(scope_dir):
                    if best is None or len(scope_dir) >= len(best[0]):
                        best = scope_dir
            except TypeError:
                continue
        return best

    def add_devenv(self, *args, **kwargs):
        # devenv only affects interactive `meson devenv` shells.
        return None

    def project_name(self):
        # meson truth: inside a subproject, meson.project_name() answers the
        # subproject's own name — graphene composing its library soname as
        # meson.project_name() / apiversion spells graphene-1.0, and a root
        # answer would name the library after the host tree instead.
        interp = self.interp
        best = None
        for scope_dir, name, _version in interp.project_scopes:
            try:
                if str(interp.current_dir).startswith(scope_dir):
                    if best is None or len(scope_dir) >= len(best[0]):
                        best = (scope_dir, name)
            except TypeError:
                continue
        if best is not None:
            return best[1]
        return interp.project_name

    def project_version(self):
        interp = self.interp
        best = None
        for scope_dir, _name, version in interp.project_scopes:
            try:
                if str(interp.current_dir).startswith(scope_dir):
                    if best is None or len(scope_dir) >= len(best[0]):
                        best = (scope_dir, version)
            except TypeError:
                continue
        if best is not None:
            return best[1]
        return interp.project_version

    def get_compiler(self, lang, **kwargs):
        return Compiler(self.interp, lang)

    def override_find_program(self, name, replacement=None):
        # meson truth: an override answers every later find_program of the
        # same name — glib pins its own gdbus-codegen this way so nested
        # subprojects use the tree-built tool.
        if not hasattr(self.interp, "_program_overrides"):
            self.interp._program_overrides = {}
        self.interp._program_overrides[str(name)] = replacement
        return None

    def current_source_dir(self):
        return str(self.interp.current_dir)

    def current_build_dir(self):
        return str(self.interp.build_dir_for(self.interp.current_dir))

    def source_root(self):
        return str(self.interp.root)

    def build_root(self):
        return str(self.interp.build_root)

    def global_source_root(self):
        return str(self.interp.root)

    def is_cross_build(self):
        return False

    def _current_project_dir(self):
        # meson truth (since 0.56): project_source_root answers the source
        # root of the project the CALLER belongs to — inside a subproject it
        # is the subproject's own root, not the superproject's. wayland-
        # protocols publishes pkgdatadir: meson.project_source_root() in its
        # declare_dependency and every consumer of the composition walks
        # protocol xmls beneath it; answering the superproject root resolves
        # all of them into directories that do not exist.
        interp = self.interp
        current = str(interp.current_dir)
        best = None
        for scope_dir, _name, _version in getattr(interp, "project_scopes", []):
            scope_text = str(scope_dir)
            inside = current == scope_text or current.startswith(scope_text.rstrip("/") + "/")
            if inside and (best is None or len(scope_text) > len(str(best))):
                best = scope_dir
        return Path(best) if best is not None else interp.root

    def project_source_root(self):
        return str(self._current_project_dir())

    def project_build_root(self):
        project_dir = self._current_project_dir()
        if project_dir == self.interp.root:
            return str(self.interp.build_root)
        return str(self.interp.build_dir_for(project_dir))

    def global_build_root(self):
        return str(self.interp.build_root)

    def is_subproject(self):
        return self._current_project_dir() != self.interp.root

    def override_dependency(self, name, dep=None, **k):
        # meson truth: an override is authoritative for every later lookup
        # no matter what a cached probe answered before the subproject ever
        # executed — keep it apart from the probe cache so evaluation order
        # can never resurrect a negative system answer over the tree's own.
        self.interp.dep_registry[str(name)] = dep
        if not hasattr(self.interp, "_dep_overrides"):
            self.interp._dep_overrides = {}
        self.interp._dep_overrides[str(name)] = dep
        # meson truth: an internal dependency answers the version of the
        # project declaring it no matter which spelling resolves it —
        # gst-plugins-good gates its g_memdup2 compat macro on
        # gio_dep.version() >= 2.67.4, and an empty answer writes the compat
        # macro over glib's real declaration in every consumer compile. the
        # fallback-path stamping never fires for override short-circuits, so
        # the stamp belongs at registration where the version is in scope.
        if dep is not None and not getattr(dep, "_fallback_version", ""):
            scopes = getattr(self.interp, "project_scopes", [])
            if scopes:
                try:
                    dep._fallback_version = scopes[-1][2]
                except Exception:
                    pass

    def add_install_script(self, *a, **k):
        return None

    def add_dist_script(self, *a, **k):
        return None

    def install_dependency_manifest(self, *a, **k):
        return None

    def backend(self):
        return "ninja"

    def version(self):
        return "1.0.0"

    def can_run_host_binaries(self):
        return True


def stringify(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, GeneratedFile):
        return value.path()
    return str(value)


def meson_format(template, args):
    out = template
    for idx, arg in enumerate(args):
        out = out.replace("@%d@" % idx, stringify(arg))
    # @PLAINNAME@/@BASENAME@ appear in custom_target outputs — left alone
    return out


class Interpreter:
    def __init__(self, root: Path, build_root: Path = None, zig: str = None):
        self.root = Path(root).resolve()
        self.build_root = (Path(build_root) if build_root else self.root / ".clap-meson").resolve()
        self.current_dir = self.root
        self.variables = {}
        self.targets = []
        self.configure_outputs = []  # list of (output_path_in_build, rel_build_dir)
        self.project_name = ""
        self.project_version = ""
        self.project_scopes = []
        self.options = {}
        # meson truth: options are scoped per project — get_option inside a
        # subproject answers the subproject's own option value, never the
        # parent's same-named one. keyed by directory string; resolution
        # walks the current dir's ancestry so a subproject without its own
        # spelling inherits the nearest ancestor's (core options like
        # prefix live on the root exactly so).
        self._dir_options = {}
        self.dep_registry = {}
        self.probe_cache = {}
        self.zig = zig or os.environ.get("CLAP_ZIG") or str(
            Path.home() / ".cache/clap/toolchains/0.17.1/x86_64-linux/zig"
        )
        self.warnings = []
        self._load_options()

    # -- options --------------------------------------------------------
    def _load_options(self):
        self._load_options_from(self.root, overwrite=True)

    def _load_options_from(self, directory, overwrite=False):
        # meson scopes options per project: each subproject carries its own
        # meson.options/meson_options.txt and they answer get_option inside
        # that tree — gstreamer's meta-repo is exactly that shape, every
        # subproject with its own memory-alignment and feature switches.
        # names already defined (by the parent or an earlier subproject) keep
        # their value, matching meson's first-definition-wins for the shared
        # global namespace.
        for candidate in (Path(directory) / "meson.options", Path(directory) / "meson_options.txt"):
            if candidate.exists():
                try:
                    text = candidate.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for stmt in split_statements(text):
                    m = _re.match(r"^option\s*\(\s*'([^']+)'(.*)\)\s*$", stmt, _re.S)
                    if m:
                        name, rest = m.group(1), m.group(2)
                        if name in self._dir_options.get(str(directory), {}):
                            # pinned by a parent's subproject(default_options:)
                            # before the file even loaded — the spelling wins
                            # over the subproject's own default exactly like
                            # meson's -D command line.
                            continue
                        # dir-scope records the subproject's own default
                        # unconditionally: meson namespaces options per
                        # project, so gvdb's tests default is gvdb's even when
                        # glib's same-named option loaded first. the shared
                        # global dict keeps its first-wins semantics for the
                        # unscoped fallback only.
                        scoped_fresh = str(directory) not in self._dir_options or name not in self._dir_options[str(directory)]
                        if not overwrite and name in self.options and not scoped_fresh:
                            continue
                        type_m = _re.search(r"type\s*:\s*'(\w+)'", rest)
                        val_m = _re.search(r"value\s*:\s*(true|false|'[^']*'|\d+)", rest)
                        arr_m = _re.search(r"value\s*:\s*\[([^\]]*)\]", rest, _re.S)
                        default = False
                        if type_m and type_m.group(1) == "string" and not _re.search(r"value\s*:", rest):
                            # meson truth: a string option without an explicit
                            # value defaults to the empty string — harfbuzz's
                            # fuzzer_ldflags gates == '' to splice main.cc.
                            default = ""
                        elif type_m and type_m.group(1) == "array" and not arr_m:
                            default = []
                        if type_m and type_m.group(1) == "array" and arr_m:
                            # meson truth: array-typed options carry their
                            # default element list — pipewire's
                            # resampler-precomp-tuples drives a foreach whose
                            # elements spell -t arguments into codegen.
                            default = _re.findall(r"'([^']*)'", arr_m.group(1))
                        elif type_m and type_m.group(1) == "boolean":
                            default = False
                        if val_m and not isinstance(default, list):
                            raw = val_m.group(1)
                            if raw == "true":
                                default = True
                            elif raw == "false":
                                default = False
                            elif raw.startswith("'"):
                                default = raw[1:-1]
                            else:
                                default = int(raw)
                        if overwrite or name not in self.options:
                            self.options[name] = default
                        self._dir_options.setdefault(str(directory), {})[name] = default
                break

    _BUILTIN_OPTIONS = {
        "prefix": "/usr/local", "includedir": "include", "libdir": "lib",
        "datadir": "share", "bindir": "bin", "libexecdir": "libexec",
        "mandir": "share/man", "localedir": "share/locale", "sysconfdir": "etc",
        "default_library": "shared", "buildtype": "debug", "optimization": "0",
        "debug": True, "werror": False, "b_ndebug": "false",
    }

    def get_option(self, name):
        probe = self.current_dir
        while True:
            scoped = self._dir_options.get(str(probe))
            if scoped and name in scoped:
                return scoped[name]
            if probe == self.root or probe.parent == probe:
                break
            probe = probe.parent
        if name in self.options:
            return self.options[name]
        return self._BUILTIN_OPTIONS.get(name, False)

    def apply_default_options(self, directory, defaults):
        # subproject('x', default_options:) truth: the parent's spellings
        # override the subproject's own option file defaults exactly as the
        # -D command line would.
        if not defaults:
            return
        scope = self._dir_options.setdefault(str(directory), {})
        if isinstance(defaults, dict):
            items = list(defaults.items())
        else:
            items = []
            for entry in _flatten(defaults if isinstance(defaults, list) else [defaults]):
                text = str(entry)
                if "=" in text:
                    key, _, val = text.partition("=")
                    items.append((key.strip(), val.strip()))
        for key, val in items:
            if isinstance(val, str) and val in ("true", "false"):
                val = val == "true"
            scope[str(key)] = val

    # -- probe machinery --------------------------------------------------
    def probe_compile(self, source, lang="c", args=None):
        key = hashlib.sha256((source + lang + "|".join(args or []) + "c").encode()).hexdigest()
        if key in self.probe_cache:
            return self.probe_cache[key]
        result = self._run_probe(source, lang, args or [], link=False)
        self.probe_cache[key] = result
        return result

    def probe_link(self, source, lang="c", args=None):
        key = hashlib.sha256((source + lang + "|".join(args or []) + "l").encode()).hexdigest()
        if key in self.probe_cache:
            return self.probe_cache[key]
        result = self._run_probe(source, lang, args or [], link=True)
        self.probe_cache[key] = result
        return result

    def probe_preprocess(self, source, lang="c", args=None):
        key = hashlib.sha256((source + lang + "|".join(args or []) + "p").encode()).hexdigest()
        if key in self.probe_cache:
            return self.probe_cache[key]
        result = self._run_probe(source, lang, args or [], link=False, preprocess=True)
        self.probe_cache[key] = result
        return result

    def _run_probe(self, source, lang, args, link, preprocess=False):
        import tempfile
        suffix = ".cpp" if lang in ("cpp", "c++") else ".c"
        driver_args = [self.zig, "c++" if suffix == ".cpp" else "cc"]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / ("probe" + suffix)
                src.write_text(source, encoding="utf-8")
                out = Path(tmp) / "probe.out"
                cmd = driver_args + list(args) + [str(src), "-o", str(out)]
                if preprocess:
                    cmd = driver_args + list(args) + ["-E", str(src), "-o", str(out)]
                elif not link:
                    cmd = driver_args + list(args) + ["-c", str(src), "-o", str(out)]
                proc = subprocess.run(cmd, capture_output=True, timeout=60)
                return proc.returncode == 0
        except Exception:
            return False

    def _build_codegen_tool(self, target):
        """Compile an executable meson target into a runnable host binary for
        build-time codegen. Cached by target name."""
        cache = self.variables.setdefault("__tool_cache", {})
        if target.name in cache:
            return cache[target.name]
        sources = []
        for item in _flatten(target.sources):
            text = str(item)
            if not text.endswith((".c", ".cc", ".cpp")):
                continue
            candidate = target.source_dir / text
            if candidate.exists():
                sources.append(str(candidate))
        # link_with static libraries compile INTO the tool — meson links the
        # objects; for a one-shot codegen binary compiling the leaf units in
        # is the same result. wayland_scanner's wl_list_* live in
        # wayland-util.c exactly this way.
        leaf_includes = []
        leaf_cflags = []

        def leaf_sources(entry, depth):
            if depth > 3 or not isinstance(entry, MesonTarget):
                return
            for item in _flatten(entry.sources):
                text = str(item)
                if text.endswith((".c", ".cc", ".cpp")):
                    leaf = entry.source_dir / text
                    if leaf.exists() and str(leaf) not in sources:
                        sources.append(str(leaf))
            # meson truth: the library's units compile with the LIBRARY's
            # include surface, not the tool's — orc's orcc links liborc and
            # every orc/*.c spells <orc/orcutils.h> which only the library's
            # own include_directories('.') at the tree root ever resolves.
            inc_entry = entry.kwargs.get("include_directories")
            if inc_entry is not None:
                for inc_item in _flatten(inc_entry if isinstance(inc_entry, list) else [inc_entry]):
                    if isinstance(inc_item, IncludeDirs):
                        for p in inc_item.paths:
                            if p not in leaf_includes:
                                leaf_includes.append(p)
            cflags_entry = entry.kwargs.get("c_args")
            if cflags_entry:
                for cf in _flatten(cflags_entry if isinstance(cflags_entry, list) else [cflags_entry]):
                    cf_text = stringify(cf)
                    if cf_text and cf_text not in leaf_cflags:
                        leaf_cflags.append(cf_text)
            inner = entry.kwargs.get("link_with")
            if inner:
                for sub in _flatten(inner if isinstance(inner, list) else [inner]):
                    leaf_sources(sub, depth + 1)
            inner_deps = entry.kwargs.get("dependencies")
            if inner_deps:
                for sub in _flatten(inner_deps if isinstance(inner_deps, list) else [inner_deps]):
                    if isinstance(sub, InternalDep):
                        innermost = sub.kwargs.get("link_with")
                        if innermost:
                            for leaf_entry in _flatten(innermost if isinstance(innermost, list) else [innermost]):
                                leaf_sources(leaf_entry, depth + 1)
        link_with = target.kwargs.get("link_with")
        if link_with:
            for entry in _flatten(link_with if isinstance(link_with, list) else [link_with]):
                leaf_sources(entry, 0)
        tool_deps = target.kwargs.get("dependencies")
        if tool_deps:
            for entry in _flatten(tool_deps if isinstance(tool_deps, list) else [tool_deps]):
                if isinstance(entry, InternalDep):
                    inner = entry.kwargs.get("link_with")
                    if inner:
                        for sub in _flatten(inner if isinstance(inner, list) else [inner]):
                            leaf_sources(sub, 0)
        if not sources:
            cache[target.name] = None
            return None
        tool_dir = (self.build_root / "bin").resolve()
        tool_dir.mkdir(parents=True, exist_ok=True)
        out = tool_dir / target.name
        cmd = [self.zig, "cc", "-O1"] + sources + ["-o", str(out)]
        c_args = target.kwargs.get("c_args") or []
        for a in _flatten(c_args if isinstance(c_args, list) else [c_args]):
            cmd.insert(-2, stringify(a))
        inc = target.kwargs.get("include_directories")
        if inc is not None:
            for entry in _flatten(inc if isinstance(inc, list) else [inc]):
                if isinstance(entry, IncludeDirs):
                    for p in entry.paths:
                        cmd.insert(-2, "-I" + p)
        # dependencies of the tool carry their pkg-config include dirs onto
        # the compile line exactly like a meson compile of the target would.
        deps_kw = target.kwargs.get("dependencies")
        link_flags = []
        if deps_kw:
            dep_worklist = list(_flatten(deps_kw if isinstance(deps_kw, list) else [deps_kw]))
            seen_deps = set()
            dep_closure = []
            while dep_worklist:
                item = dep_worklist.pop(0)
                if id(item) in seen_deps:
                    continue
                seen_deps.add(id(item))
                dep_closure.append(item)
                if isinstance(item, InternalDep):
                    nested = item.kwargs.get("dependencies")
                    if nested is not None:
                        dep_worklist.extend(_flatten(nested if isinstance(nested, list) else [nested]))
            for entry in dep_closure:
                if isinstance(entry, SystemDep) and entry.found():
                    for inc_path in entry.include_dirs:
                        cmd.insert(-2, "-I" + inc_path)
                    for lib in entry.link_libs:
                        link_flags.append("-l" + lib)
                elif isinstance(entry, InternalDep):
                    inner_inc = entry.kwargs.get("include_directories")
                    if inner_inc is not None:
                        for sub in _flatten(inner_inc if isinstance(inner_inc, list) else [inner_inc]):
                            if isinstance(sub, IncludeDirs):
                                for p in sub.paths:
                                    cmd.insert(-2, "-I" + p)
        # codegen tools read generated headers from the build dirs — meson
        # puts both the root and the current build dir on every compile line.
        for build_inc in (str(self.build_root), str(self.build_dir_for(target.source_dir))):
            cmd.insert(-2, "-I" + build_inc)
        # configure outputs other subdirs already generated are visible the
        # same way — meson tracks the dependency edge explicitly; clap takes
        # the conservative union since an extra -I never breaks a compile.
        for out_path, out_dir in self.configure_outputs:
            if out_dir != str(self.build_dir_for(target.source_dir)):
                cmd.insert(-2, "-I" + out_dir)
        for p in leaf_includes:
            cmd.insert(-2, "-I" + p)
        for cf in leaf_cflags:
            if cf not in cmd:
                cmd.insert(-2, cf)
        # meson truth: every unit compiles with the project arguments too —
        # orc gates its config.h include behind HAVE_CONFIG_H exactly so,
        # spelled through add_project_arguments at the tree root, and the
        # codegen compile of any leaf unit is that unit's own compile.
        for proj_arg in (getattr(target, "project_args", None) or []):
            pa_text = stringify(proj_arg)
            if pa_text and pa_text not in cmd:
                cmd.insert(-2, pa_text)
        for flag in link_flags:
            cmd.insert(-2, flag)
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=180)
            if proc.returncode == 0 and out.exists():
                cache[target.name] = str(out)
                return str(out)
            self.warnings.append("codegen tool %s compile failed: %s" % (target.name, (proc.stderr or b"")[:200]))
        except Exception as exc:
            self.warnings.append("codegen tool %s: %s" % (target.name, exc))
        cache[target.name] = None
        return None

    # -- dirs --------------------------------------------------------------
    def build_dir_for(self, source_dir):
        try:
            rel = Path(source_dir).resolve().relative_to(self.root.resolve())
        except ValueError:
            rel = Path(".")
        return self.build_root / rel

    # -- evaluation ---------------------------------------------------------
    def run(self):
        # meson builddir truth: meson-info/intro-buildoptions.json exists in
        # every meson build root, and fontconfig's fcobjshash chain reads it
        # from cutout.py to recover the host c_args — the file is part of the
        # contract codegen scripts written against meson build dirs rely on.
        try:
            import json as _json
            info_dir = Path(self.build_root) / "meson-info"
            info_dir.mkdir(parents=True, exist_ok=True)
            options_payload = [
                {
                    "name": "c_args",
                    "section": "compiler",
                    "machine": "host",
                    "value": [],
                }
            ]
            (info_dir / "intro-buildoptions.json").write_text(
                _json.dumps(options_payload), encoding="utf-8"
            )
        except OSError:
            pass
        self._deferred_codegen = []
        self.execute_file(self.root / "meson.build")
        # flush deferred codegen: failed tool compiles get a second chance
        # with the full configure surface materialized, in original order so
        # chained generation (one tool's output feeding the next) resolves.
        queue = self._deferred_codegen
        self._deferred_codegen = []
        if queue:
            cache = self.variables.get("__tool_cache")
            if cache:
                for name, val in list(cache.items()):
                    if val is None:
                        del cache[name]
            for tag, payload in queue:
                if tag == "generator":
                    exe, argv, gen = payload
                    self._run_generated_program(exe, argv, gen)
                elif tag == "custom":
                    command, inputs, outputs, build_dir, kwargs, cur_dir = payload
                    self._exec_custom_target_command(command, inputs, outputs, build_dir, kwargs, cur_dir)
        return self.targets

    def _exec_custom_target_command(self, command, inputs, outputs, build_dir, kwargs, cur_dir=None):
        first = _flatten(command)[0] if _flatten(command) else None
        if not isinstance(first, MesonTarget):
            return
        tool = self._build_codegen_tool(first)
        if tool is None:
            return
        flat = [tool] + [stringify(x) for x in _flatten(command)[1:]]
        input_files = _input_paths(inputs, cur_dir or self.current_dir)
        resolved = []
        for a in flat[1:]:
            if a.strip() == "@INPUT@":
                resolved.extend(input_files)
                continue
            if a.strip() == "@OUTPUT@" and outputs:
                resolved.extend(str(build_dir / str(out)) for out in outputs)
                continue
            for idx, inp in enumerate(input_files):
                a = a.replace("@INPUT%d@" % idx, inp)
            a = a.replace("@INPUT@", input_files[0] if input_files else "")
            a = a.replace("@OUTDIR@", str(build_dir))
            a = a.replace("@BUILD_ROOT@", str(self.build_root))
            if outputs:
                for oidx, out in enumerate(outputs):
                    a = a.replace("@OUTPUT%d@" % oidx, str(build_dir / str(out)))
                a = a.replace("@OUTPUT@", str(build_dir / str(outputs[0])))
            resolved.append(a)
        argv = [flat[0]] + resolved
        out_file = build_dir / str(outputs[0]) if outputs else None
        if out_file is not None and not out_file.exists():
            try:
                if kwargs.get("capture"):
                    proc = subprocess.run(argv, cwd=str(build_dir), timeout=120, capture_output=True)
                    if proc.returncode == 0:
                        out_file.write_bytes(proc.stdout)
                else:
                    subprocess.run(argv, cwd=str(build_dir), timeout=120, capture_output=True)
            except Exception as exc:
                self.warnings.append("codegen run failed: %s" % exc)

    def execute_file(self, path):
        path = Path(path)
        if not path.exists():
            raise MesonError("missing meson.build: %s" % path)
        saved_dir = self.current_dir
        self.current_dir = path.parent
        if path.parent != self.root:
            self._load_options_from(path.parent)
        text = path.read_text(encoding="utf-8", errors="ignore")
        statements = split_statements(text)
        try:
            self.execute_block(statements)
        except _MesonSubdirDone:
            pass
        self.current_dir = saved_dir

    def execute_block(self, statements):
        idx = 0
        n = len(statements)
        while idx < n:
            stmt = statements[idx]
            first = stmt.split(None, 1)[0] if stmt.split(None, 1) else ""
            stmt[len(first):].strip()
            if first == "if":
                idx = self._execute_if(statements, idx)
            elif first == "foreach":
                idx = self._execute_foreach(statements, idx)
            elif first in ("elif", "else", "endif", "endforeach"):
                idx += 1
            elif stmt.strip() == "break":
                raise _MesonBreak()
            elif stmt.strip() == "continue":
                raise _MesonContinue()
            else:
                try:
                    self.execute_statement(stmt)
                except (_MesonBreak, _MesonContinue, _MesonSubdirDone):
                    raise
                except MesonError as exc:
                    self.warnings.append(str(exc))
                except Exception as exc:
                    self.warnings.append("eval %r: %s" % (stmt[:60], exc))
                idx += 1
        return idx

    def _collect_block(self, statements, start):
        """Return (branches, end_index) for an if starting at start index.
        branches = list of (kind, condition_or_None, list-of-statements)"""
        depth = 0
        branches = []
        cur_cond = statements[start].split(None, 1)[1] if len(statements[start].split(None, 1)) > 1 else "false"
        cur_kind = "if"
        cur_body = []
        idx = start + 1
        while idx < len(statements):
            stmt = statements[idx]
            first = stmt.split(None, 1)[0] if stmt.split(None, 1) else ""
            if first in ("if", "foreach"):
                depth += 1
                cur_body.append(stmt)
            elif first in ("endif",):
                if depth == 0:
                    branches.append((cur_kind, cur_cond, cur_body))
                    return branches, idx + 1
                depth -= 1
                cur_body.append(stmt)
            elif first == "endforeach":
                depth -= 1
                cur_body.append(stmt)
            elif first in ("elif", "else") and depth == 0:
                branches.append((cur_kind, cur_cond, cur_body))
                cur_kind = first
                cur_cond = stmt.split(None, 1)[1] if first == "elif" and len(stmt.split(None, 1)) > 1 else None
                cur_body = []
            else:
                cur_body.append(stmt)
            idx += 1
        branches.append((cur_kind, cur_cond, cur_body))
        return branches, idx

    def _execute_if(self, statements, start):
        branches, end = self._collect_block(statements, start)
        for kind, cond, body in branches:
            if kind == "else":
                self.execute_block(body)
                break
            try:
                value = self.evaluate(parse_expression(cond))
            except Exception:
                value = False
            if value:
                self.execute_block(body)
                break
        return end

    def _execute_foreach(self, statements, start):
        # foreach x : expr  OR  foreach k, v : dict
        header = statements[start]
        m = _re.match(r"^foreach\s+([A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)?)\s*:\s*(.*)$", header, _re.S)
        end = start + 1
        depth = 0
        body = []
        idx = start + 1
        while idx < len(statements):
            stmt = statements[idx]
            first = stmt.split(None, 1)[0] if stmt.split(None, 1) else ""
            if first in ("foreach", "if"):
                depth += 1
                body.append(stmt)
            elif first == "endforeach":
                if depth == 0:
                    end = idx + 1
                    break
                depth -= 1
                body.append(stmt)
            elif first == "endif":
                depth -= 1
                body.append(stmt)
            else:
                body.append(stmt)
            idx += 1
        else:
            end = idx
        if not m:
            return end
        varpart = m.group(1)
        try:
            iterable = self.evaluate(parse_expression(m.group(2)))
        except Exception:
            iterable = []
        if isinstance(iterable, dict):
            items = list(iterable.items())
        elif isinstance(iterable, (list, tuple)):
            items = [(None, v) for v in iterable]
        else:
            items = []
        names = [v.strip() for v in varpart.split(",")]
        for key, value in items:
            if len(names) == 2:
                self.variables[names[0]] = key
                self.variables[names[1]] = value
            else:
                self.variables[names[0]] = value if key is None else value
            try:
                self.execute_block(body)
            except _MesonBreak:
                break
            except _MesonContinue:
                continue
        return end

    # -- statements ---------------------------------------------------------
    def execute_statement(self, stmt):
        m = _re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*(\+=|=)\s*(.*)$", stmt, _re.S)
        if m and not stmt.startswith(("if ", "foreach ")):
            # careful: keyword-looking identifiers are fine, but guard if/foreach already handled
            name, op, expr = m.group(1), m.group(2), m.group(3)
            if name not in ("and", "or", "not", "in"):
                value = self.evaluate(parse_expression(expr))
                if op == "+=":
                    existing = self.variables.get(name)
                    if isinstance(existing, dict) and isinstance(value, dict):
                        merged = dict(existing)
                        merged.update(value)
                        self.variables[name] = merged
                        return
                    if isinstance(existing, list) and isinstance(value, list):
                        self.variables[name] = existing + value
                    elif isinstance(existing, list):
                        self.variables[name] = existing + [value]
                    elif existing is not None:
                        self.variables[name] = existing + value
                    else:
                        self.variables[name] = value
                else:
                    self.variables[name] = value
                return
        node = parse_expression(stmt)
        self.evaluate(node)

    # -- expression evaluation ------------------------------------------------
    def evaluate(self, node):
        kind = node[0]
        if kind == "str":
            return node[1]
        if kind == "fstr":
            # meson f-string truth: @name@ substitutes the variable's value
            # spelled as a string — xkbcommon probes dependency(
            # f'xkeyboard-config-@v@') for versioned pkg-config names exactly
            # so, and without the substitution the spelling itself became a
            # parse failure cascading through the whole file.
            def _substitute(m):
                name = m.group(1)
                if name in self.variables:
                    value = self.variables[name]
                else:
                    value = self._builtin_variable(name)
                if isinstance(value, bool):
                    return "true" if value else "false"
                if isinstance(value, (int, float)):
                    return str(value)
                return str(value if value is not None else "")
            return _re.sub(r"@([A-Za-z_][A-Za-z0-9_]*)@", _substitute, node[1])
        if kind == "num":
            return node[1]
        if kind == "bool":
            return node[1]
        if kind == "array":
            return [self.evaluate(item) for item in node[1]]
        if kind == "dict":
            out = {}
            for k, v in node[1]:
                out[self.evaluate(k)] = self.evaluate(v)
            return out
        if kind == "var":
            name = node[1]
            if name in self.variables:
                return self.variables[name]
            builtin = self._builtin_variable(name)
            if builtin is not None:
                return builtin
            return ""
        if kind == "or":
            return _truthy(self.evaluate(node[1])) or _truthy(self.evaluate(node[2]))
        if kind == "in":
            left = self.evaluate(node[1])
            right = self.evaluate(node[2])
            try:
                return left in right
            except TypeError:
                return False
        if kind == "notin":
            left = self.evaluate(node[1])
            right = self.evaluate(node[2])
            try:
                return left not in right
            except TypeError:
                return True
        if kind == "not":
            return not _truthy(self.evaluate(node[1]))
        if kind == "and":
            return _truthy(self.evaluate(node[1])) and _truthy(self.evaluate(node[2]))
        if kind == "cmp":
            op = node[1]
            left = self.evaluate(node[2])
            right = self.evaluate(node[3])
            try:
                if op == "==":
                    return _normalize(left) == _normalize(right)
                if op == "!=":
                    return _normalize(left) != _normalize(right)
                if op == "<":
                    return left < right
                if op == ">":
                    return left > right
                if op == "<=":
                    return left <= right
                if op == ">=":
                    return left >= right
            except TypeError:
                return False
        if kind == "bin":
            op = node[1]
            left = self.evaluate(node[2])
            right = self.evaluate(node[3])
            if op == "+":
                if isinstance(left, dict) and isinstance(right, dict):
                    # meson truth: dictionaries merge with + — glib spells
                    # c_standards += { std: arg } building the probe table.
                    merged = dict(left)
                    merged.update(right)
                    return merged
                if isinstance(left, list) and isinstance(right, list):
                    return left + right
                if isinstance(left, list):
                    return left + [right]
                if isinstance(right, list):
                    return [left] + right
                if isinstance(left, str) or isinstance(right, str):
                    return stringify(left) + stringify(right)
                return left + right
            if op == "-":
                return left - right
            if op == "*":
                return left * right
            if op == "/":
                # meson overloads / as the path joiner for strings — the
                # division by zero noise on prefix / 'libdir' was this.
                if isinstance(left, str) or isinstance(right, str):
                    return os.path.join(stringify(left), stringify(right))
                if isinstance(left, int) and isinstance(right, int):
                    if right == 0:
                        raise MesonError("division by zero")
                    return int(left / right)
                return left / right
            if op == "%":
                return left % right
        if kind == "ternary":
            return self.evaluate(node[2]) if _truthy(self.evaluate(node[1])) else self.evaluate(node[3])
        if kind == "neg":
            return -self.evaluate(node[1])
        if kind == "index":
            base = self.evaluate(node[1])
            idx = self.evaluate(node[2])
            if isinstance(base, dict):
                return base.get(idx, "")
            try:
                return base[int(idx)]
            except Exception:
                return ""
        if kind == "call":
            return self._call_function(node[1], node[2], node[3])
        if kind == "method":
            obj = self.evaluate(node[1])
            return self._call_method(obj, node[2], node[3], node[4])
        if kind == "attr":
            obj = self.evaluate(node[1])
            return self._get_attr(obj, node[2])
        raise MesonError("unknown node %r" % (kind,))

    def _eval_or(self, node):
        return _truthy(self.evaluate(node[1])) or _truthy(self.evaluate(node[2]))

    def _builtin_variable(self, name):
        if name == "meson":
            return MesonObject(self)
        if name == "host_machine":
            return HostMachine()
        if name == "build_machine":
            return BuildMachine()
        if name == "target_machine":
            # meson truth: not cross-compiling means the target machine IS
            # the host machine — vpx reads target_machine.cpu_family() to
            # pick elf64 over elf32 for its entire nasm layer exactly so,
            # and an unresolved object silently answered 32-bit objects on
            # an x86_64 host.
            return HostMachine()
        if name == "cdata":
            return self.variables.get("cdata")
        return None

    # -- functions -------------------------------------------------------------
    def _eval_args(self, args, kwargs):
        return [self.evaluate(a) for a in args], {k: self.evaluate(v) for k, v in kwargs.items()}

    def _call_function(self, name, argnodes, kwargnodes):
        args, kwargs = self._eval_args(argnodes, kwargnodes)
        fn = getattr(self, "fn_" + name.replace("-", "_"), None)
        if fn is None:
            self.warnings.append("unknown function %s" % name)
            return None
        return fn(args, kwargs)

    def _call_method(self, obj, name, argnodes, kwargnodes):
        args, kwargs = self._eval_args(argnodes, kwargnodes)
        # strings
        if isinstance(obj, str):
            return _string_method(obj, name, args)
        if isinstance(obj, bool):
            # meson truth: booleans carry to_int()/to_string() — fontconfig
            # spells iconv_dep.found().to_int() and conf.set with the integer,
            # where '#if USE_ICONV' is a compile error unless the define
            # carries the numeric value.
            if name == "to_int":
                return 1 if obj else 0
            if name == "to_string":
                return "true" if obj else "false"
            return obj
        if isinstance(obj, int):
            if name == "to_string":
                return str(obj)
            return obj
        if isinstance(obj, list):
            if name == "length":
                return len(obj)
            if name == "get":
                idx = args[0] if args else 0
                try:
                    return obj[int(idx)]
                except Exception:
                    return args[1] if len(args) > 1 else ""
            if name == "contains":
                return args[0] in obj if args else False
            if name == "join":
                sep = args[0] if args else ""
                return sep.join(stringify(x) for x in obj)
            return obj
        if isinstance(obj, dict):
            if name == "get":
                return obj.get(args[0], args[1] if len(args) > 1 else "")
            if name == "keys":
                return list(obj.keys())
            if name == "has_key":
                return args[0] in obj
            return obj
        method = getattr(obj, name, None) if obj is not None else None
        if callable(method):
            try:
                import inspect
                sig = inspect.signature(method)
                accepts_var_keyword = any(
                    param.kind == inspect.Parameter.VAR_KEYWORD
                    for param in sig.parameters.values()
                )
            except (TypeError, ValueError):
                accepts_var_keyword = False
            if accepts_var_keyword:
                # methods absorbing **kwargs need the keywords expanded —
                # find_library(self, name, **kwargs) never saw required:
                # false while it arrived packed inside a single 'kwargs'
                # key, so every optional find_library silently tracked
                # required=true and the required-drop rule ate the target.
                try:
                    return method(*args, **kwargs)
                except TypeError:
                    try:
                        return method(*args)
                    except TypeError:
                        return None
            try:
                return method(*args, kwargs=kwargs)
            except TypeError:
                try:
                    return method(*args)
                except TypeError:
                    return None
        if obj is not None and hasattr(obj, name):
            return getattr(obj, name)
        self.warnings.append("unknown method %s on %r" % (name, type(obj)))
        return None

    def _get_attr(self, obj, name):
        if obj is not None and hasattr(obj, name):
            attr = getattr(obj, name)
            if not callable(attr):
                return attr
        return None

    # -- builtin function implementations ---------------------------------------
    def fn_project(self, args, kwargs):
        name = args[0] if args else ""
        raw_version = kwargs.get("version", "")
        if isinstance(raw_version, (list, tuple)):
            # meson truth: project(version: files('VERSION')) reads the
            # version OUT of the file — mesa spells exactly so, and the
            # stringified list repr otherwise leaks into every soname and
            # target name the version composes.
            flattened = [str(item) for item in _flatten(raw_version)]
            read_version = ""
            for candidate in flattened:
                probe = candidate if os.path.isabs(candidate) else str(self.current_dir / candidate)
                try:
                    with open(probe, encoding="utf-8", errors="replace") as handle:
                        read_version = handle.read().strip()
                    break
                except OSError:
                    continue
            version = read_version
        else:
            version = str(raw_version)
        # meson truth: each project() scope — the main tree and every
        # subproject — keeps its own name/version. meson.project_version()
        # answers for the project whose directory contains the file asking,
        # so a subproject's project() never clobbers the main tree's version
        # for files back in the parent.
        self.project_scopes.append((str(self.current_dir), name, version))
        if self.current_dir == self.root or not self.project_name:
            self.project_name = name
            self.project_version = version
        # rust truth: clap compiles C/C++ through zig and carries no rust
        # toolchain — a subproject declaring rust among its languages can
        # never materialize its artifacts here, and consumers probing its
        # dependency must answer not-found exactly as meson answers when the
        # rustc compiler is absent.
        languages = [str(lang) for lang in _flatten(args[1:])]
        if "rust" in languages:
            self.variables["__has_rust__"] = True
        # meson truth: project(default_options:) pins the project's own
        # option values exactly as -D command-line spellings would — seatd's
        # c_std=c11 lives here, not in any meson_options.txt.
        self.apply_default_options(self.current_dir, kwargs.get("default_options"))
        self.variables["meson"] = MesonObject(self)

    def fn_configuration_data(self, args, kwargs):
        return ConfData()

    def fn_files(self, args, kwargs):
        # files() pins the declaration directory: a files() list made in the
        # root keeps resolving there no matter which subdir later consumes
        # it — wayland_protocol_xml is declared in the root and consumed in
        # src/ exactly this way.
        out = []
        for a in _flatten(args):
            text = str(a)
            if os.path.isabs(text):
                out.append(text)
            else:
                out.append(str(self.current_dir / text))
        return out

    def fn_include_directories(self, args, kwargs):
        paths = []
        for a in _flatten(args):
            text = str(a)
            if os.path.isabs(text):
                paths.append(text)
            else:
                paths.append(str((self.current_dir / text).resolve()))
        return IncludeDirs(paths)

    def fn_subdir(self, args, kwargs):
        if args:
            subdir = self.current_dir / str(args[0])
            if subdir.exists():
                self.execute_file(subdir / "meson.build")

    def fn_subdir_done(self, args, kwargs):
        raise _MesonSubdirDone()

    def fn_get_option(self, args, kwargs):
        return self.get_option(str(args[0])) if args else False

    def fn_join_paths(self, args, kwargs):
        parts = [stringify(a) for a in _flatten(args)]
        if not parts:
            return ""
        out = parts[0]
        for part in parts[1:]:
            out = os.path.join(out, part)
        return out

    def fn_library(self, args, kwargs):
        return self._make_target(args, kwargs, "library")

    def fn_shared_library(self, args, kwargs):
        return self._make_target(args, kwargs, "shared_library")

    def fn_static_library(self, args, kwargs):
        return self._make_target(args, kwargs, "static_library")

    def fn_both_libraries(self, args, kwargs):
        return self._make_target(args, kwargs, "both_libraries")

    def fn_executable(self, args, kwargs):
        return self._make_target(args, kwargs, "executable")

    def _make_target(self, args, kwargs, kind):
        if not args:
            return None
        # meson truth: a dict passed as the kwargs: keyword expands as
        # keyword arguments — fontconfig assembles lib_fontconfig_kwargs
        # conditionally across the whole tree and spells it through the
        # expansion exactly so. explicit keywords win over expanded ones.
        nested = kwargs.get("kwargs")
        if isinstance(nested, dict):
            merged = dict(nested)
            merged.update({k: v for k, v in kwargs.items() if k != "kwargs"})
            kwargs = merged
        name = str(args[0])
        sources = _flatten(args[1:])
        # meson accepts sources both positionally and as the sources: kwarg —
        # graphene spells the whole library through the kwarg form.
        kw_sources = kwargs.get("sources")
        if kw_sources is not None:
            sources = sources + _flatten(kw_sources if isinstance(kw_sources, list) else [kw_sources])
        # meson truth: the objects: kwarg embeds another target's compiled
        # objects whole — the consumer compiles those units exactly as
        # link_whole's consumer does, so the sources splice across with the
        # donor's own directory pinning them. wlroots' internal test harness
        # library is nothing but lib_wlr's objects rearchived.
        obj_entries = kwargs.get("objects")
        if obj_entries is not None:
            import os as _os2
            for entry in _flatten(obj_entries if isinstance(obj_entries, list) else [obj_entries]):
                if isinstance(entry, MesonTarget) and entry.kind == "static_library":
                    # meson truth: objects: embeds the donor's compiled
                    # objects — compiled inside the donor with the donor's
                    # flags, never recompiled in the consumer. x264 spells
                    # libx264 out of x264-8/x264-10 objects exactly so: the
                    # same sources compile twice with different -DBIT_DEPTH
                    # in the donors, and a source splice both loses the
                    # compile truth and collides the duplicate units. the
                    # donor's archive links whole at the consumer's link.
                    whole_static = kwargs.setdefault("_whole_static_donors", [])
                    # the donor rides as the object itself, never its name:
                    # positional renaming rewrites target.name in place, and
                    # a name string captured here goes stale exactly when two
                    # tree copies collide (nested gtk inside gstreamer-full).
                    if entry not in whole_static:
                        whole_static.append(entry)
                    continue
                if isinstance(entry, MesonTarget):
                    for donor_src in entry.sources:
                        if isinstance(donor_src, str) and not _os2.path.isabs(donor_src):
                            candidate = entry.source_dir / donor_src
                            if candidate.exists():
                                donor_src = str(candidate)
                        if donor_src not in sources:
                            sources.append(donor_src)
                    # the donor's include surface travels with its units —
                    # same compile truth as the link_whole splice.
                    donor_inc = entry.kwargs.get("include_directories")
                    if donor_inc:
                        own_inc = kwargs.setdefault("include_directories", [])
                        if not isinstance(own_inc, list):
                            own_inc = [own_inc]
                            kwargs["include_directories"] = own_inc
                        for inc_entry in _flatten(donor_inc if isinstance(donor_inc, list) else [donor_inc]):
                            if inc_entry not in own_inc:
                                own_inc.append(inc_entry)
        target = MesonTarget(name, kind, sources, kwargs, self.current_dir, self.build_dir_for(self.current_dir))
        # meson truth: project arguments belong to the project spelling them
        # and apply to targets created after the call — capture the scope's
        # own at creation. gtk pins GLIB_VERSION_MAX_ALLOWED=2_90 as project
        # arguments for gtk's compilation; leaking them into cairo-gobject
        # (a different project) compiled against host glib 2.72 headers —
        # which have never heard of 2_90 — collapsed the availability macros
        # into a thousand-line cascade.
        target.project_args = list(self.variables.get("__project_args", []))
        project_deps = self.variables.get("__project_deps", [])
        if project_deps:
            merged = target.kwargs.get("dependencies")
            merged = list(_flatten(merged if isinstance(merged, list) else [merged])) if merged is not None else []
            for dep in project_deps:
                if all(dep is not existing for existing in merged):
                    merged.append(dep)
            target.kwargs["dependencies"] = merged
        self.targets.append(target)
        return target

    def fn_declare_dependency(self, args, kwargs):
        dep = InternalDep(kwargs)
        # meson truth: sources: on a declare_dependency pin the directory the
        # dependency is declared in — a copylib spelled in dbind/ splices
        # dbind/dbind.c into consumers anywhere in the tree, never a path
        # relative to the consumer.
        dep.declared_in = self.current_dir
        return dep

    def _execute_scoped_subproject(self, path):
        # meson truth: every subproject evaluates in its own variable scope —
        # the parent never sees the subproject's assignments and the
        # subproject never mutates the parent's. a shared scope let nested
        # execution overwrite the parent's variables mid-flight: glib inside
        # gtk spells configinc, nested gobject-introspection execution
        # overwrote it, and glib's own libglib_dep captured the wrong include
        # root. capture the scope for get_variable/[provide] and restore.
        saved = self.variables
        self.variables = dict(saved)
        # project arguments are per-project compile truth — a subproject
        # starts with none of the parent's, exactly meson's scoping.
        self.variables.pop("__project_args", None)
        self.variables.pop("__project_link_args", None)
        self.variables.pop("__project_deps", None)
        try:
            self.execute_file(str(path))
        finally:
            scope = self.variables
            self.variables = saved
        if not hasattr(self, "_subproject_scopes"):
            self._subproject_scopes = {}
        return scope

    def _provide_lookup(self, dep_name):
        import configparser
        probe = self.current_dir
        seen = set()
        while True:
            wraps_dir = probe / "subprojects"
            if wraps_dir.is_dir() and wraps_dir not in seen:
                seen.add(wraps_dir)
                for wrap in sorted(wraps_dir.glob("*.wrap")):
                    try:
                        parsed = configparser.ConfigParser()
                        parsed.read(str(wrap))
                    except Exception:
                        continue
                    if parsed.has_section("provide"):
                        stem = wrap.stem
                        directory = None
                        for section in ("wrap-git", "wrap-file", "wrap-hg", "wrap-svn"):
                            if parsed.has_section(section) and parsed.has_option(section, "directory"):
                                directory = parsed.get(section, "directory")
                                break
                        directory = directory or stem
                        for key, value in parsed.items("provide"):
                            if key.strip() == dep_name:
                                return (directory, value.strip())
                            # dependency_names form: the subproject overrides
                            # these names itself — no variable binding, the
                            # post-execution override registry is the answer.
                            if key.strip() in ("dependency_names", "program_names"):
                                names = [n.strip() for n in value.split(",")]
                                if dep_name in names:
                                    return (directory, None)
            if probe == self.root or probe.parent == probe:
                break
            probe = probe.parent
        return None

    def fn_dependency(self, args, kwargs):
        if not args:
            return NotFound()
        # meson truth: dependency(kwargs: dict) expands the dictionary as
        # keyword arguments exactly like target creation does — wlroots
        # assembles wayland_kwargs once (version, fallback, default_options)
        # and spells every wayland-family probe through the expansion.
        nested = kwargs.get("kwargs")
        if isinstance(nested, dict):
            merged = dict(nested)
            merged.update({k: v for k, v in kwargs.items() if k != "kwargs"})
            kwargs = merged
        if isinstance(args[0], list):
            # meson truth: dependency(['freetype2', 'freetype'], ...) tries
            # each alternative in order and answers the first that resolves —
            # pango spells freetype exactly so, and the array collapsing into
            # a repr'd string silently answered not-found, killing the whole
            # pangoft2 backend of the gtk composition.
            last = NotFound()
            for alternative in args[0]:
                dep = self.fn_dependency([alternative], kwargs)
                if hasattr(dep, "found") and dep.found():
                    return dep
                last = dep
            return last
        if len(args) > 1 and all(isinstance(a, str) for a in args):
            # meson truth: multiple positional names are alternative spellings
            # probed in order — gdk spells dependency('libtiff-4', 'tiff')
            # exactly so, answering the wrap-provided libtiff-4 wherever the
            # composition materializes it and falling to the bare system name
            # otherwise. probing only the first spelling meant a not-found
            # first candidate never tried the fallback name at all.
            last = NotFound()
            for alternative in args:
                dep = self.fn_dependency([alternative], kwargs)
                if hasattr(dep, "found") and dep.found():
                    return dep
                last = dep
            return last
        name = str(args[0])
        required = kwargs.get("required", True)
        # meson truth: a disabled feature object spelled as required: answers
        # not-found WITHOUT probing anything — libtheora spells
        # dependency('cairo', required: get_option('telemetry')) with the
        # option defaulting to disabled exactly so, and probing anyway
        # defined HAVE_CAIRO against a compile line that never carries the
        # cairo includes, killing every decoder unit. this gate precedes
        # even override consultation: the feature answer is not-found no
        # matter what the tree registered.
        if required == "disabled":
            return NotFound()
        overrides = getattr(self, "_dep_overrides", {})
        if name in overrides and overrides[name] is not None:
            return overrides[name]
        # meson truth: dependency() reevaluates at every spelling — a cached
        # probe must never answer a differently-versioned question. pango
        # asks glib-2.0 >= 2.82 where cairo asks >= 2.14: collapsing the two
        # into one cache entry poisoned cairo's gobject feature with pango's
        # negative answer. cache key carries the constraint; negative system
        # answers never cache at all since a fallback may execute in between.
        ver_key = str(kwargs.get("version") or "")
        cache_key = name if not ver_key else "%s|%s" % (name, ver_key)
        overrides = getattr(self, "_dep_overrides", {})
        if cache_key in self.dep_registry and name not in overrides:
            cached = self.dep_registry[cache_key]
            if cached is not None and (not hasattr(cached, "found") or cached.found()):
                return cached
        if name and name in self.dep_registry and ver_key == "":
            cached = self.dep_registry[name]
            if cached is not None and hasattr(cached, "found") and cached.found() and type(cached).__name__ != "SystemDep":
                return cached
        # system deps resolve to a not-found marker unless they are in-tree;
        # the consumer's link line is where system libs re-enter
        dep = SystemDep(name, required=required, version=kwargs.get("version"), method=kwargs.get("method"))
        # meson's wrap fallback: a dependency the system does not answer drops
        # into subprojects/ when the tree carries it there — pango spelling
        # dependency('glib-2.0') falls back to subprojects/glib exactly so, and
        # the subproject's own meson.override_dependency is what answers the
        # second lookup. this is the composition event: trees carrying their
        # dependency universe build against their own versions, not the host's.
        if not dep.found():
            stem = name.split("-")[0] if not (self.root / "subprojects" / name).exists() else name
            candidates = [name, stem]
            # meson truth: an explicit fallback: names the subproject to
            # enter — it wins over every derived candidate.
            explicit_fb = kwargs.get("fallback")
            if isinstance(explicit_fb, str) and explicit_fb:
                candidates.insert(0, explicit_fb)
            elif isinstance(explicit_fb, list) and explicit_fb:
                candidates = [str(explicit_fb[0])] + candidates
            # meson [provide] truth: a wrap may re-export a dependency name
            # bound to a variable inside the subproject — gtk's pango.wrap
            # answers dependency('pangocairo') with the subproject's
            # libpangocairo_dep, never with a subproject literally named
            # pangocairo. scan the ancestry wraps before giving up.
            provide = self._provide_lookup(name)
            if provide is not None and provide[0] not in candidates:
                candidates.insert(0, provide[0])
            for candidate in candidates:
                # meson truth: dependency fallback resolves the subproject
                # against the spelling project's own universe — glib nested
                # inside gtk carries gvdb in glib/subprojects/, never in the
                # host tree's root. same ancestry walk subproject() makes.
                probe = self.current_dir
                sp_dir = self.root / "subprojects" / candidate
                while True:
                    nested = probe / "subprojects" / candidate
                    if (nested / "meson.build").exists():
                        sp_dir = nested
                        break
                    if probe == self.root or probe.parent == probe:
                        break
                    probe = probe.parent
                if not (sp_dir / "meson.build").exists():
                    fetched = self._ensure_subproject(candidate)
                    if fetched is not None:
                        sp_dir = fetched
                sub_build = sp_dir / "meson.build"
                if sub_build.exists():
                    cache = getattr(self, "_subproject_cache", {})
                    if not hasattr(self, "_subproject_cache"):
                        self._subproject_cache = {}
                        cache = self._subproject_cache
                    # identity is the resolved directory, shared with
                    # fn_subproject — same-name trees at different nesting
                    # depths are different subprojects (gstreamer meta vs
                    # its own nested core).
                    sp_key = str(sp_dir)
                    if sp_key not in cache:
                        # meson truth: a subproject evaluates exactly once no
                        # matter which spelling reaches it first — the
                        # dependency fallback must populate the same cache
                        # subproject() consults, or a second consumer
                        # re-executes the tree and every target duplicates.
                        marker = SubprojectNotFound()
                        cache[sp_key] = marker
                        try:
                            # meson truth: dependency(..., default_options:)
                            # pins the fallback subproject's options exactly
                            # like subproject(default_options:) — wlroots
                            # spells tests=false on the wayland-protocols
                            # fallback, and without the pin the data-only
                            # protocol package builds its whole scan/test
                            # harness inside every consumer composition.
                            self.apply_default_options(sp_dir, kwargs.get("default_options"))
                            before_scopes = len(self.project_scopes)
                            scope = self._execute_scoped_subproject(sub_build)
                            added = self.project_scopes[before_scopes:]
                            if not hasattr(self, "_subproject_versions"):
                                self._subproject_versions = {}
                            self._subproject_versions[sp_key] = added[0][2] if added else ""
                            cache[sp_key] = None
                            self._subproject_scopes[sp_key] = scope
                        except MesonError:
                            pass
                    # post-execution, an override registration is the answer —
                    # it outranks whatever probe this spelling made.
                    def _stamp(bound_dep):
                        # meson truth: a fallback dependency answers the
                        # subproject's project() version from version() —
                        # wlroots gates HAVE_LIBLIFTOFF_0_5 on exactly this.
                        versions = getattr(self, "_subproject_versions", {})
                        if bound_dep is not None and sp_key in versions and not getattr(bound_dep, "_fallback_version", ""):
                            try:
                                bound_dep._fallback_version = versions[sp_key]
                            except Exception:
                                pass
                        return bound_dep
                    ovs = getattr(self, "_dep_overrides", {})
                    if name in ovs and ovs[name] is not None:
                        return _stamp(ovs[name])
                    if name in self.dep_registry and self.dep_registry[name] is not dep and type(self.dep_registry[name]).__name__ != "SystemDep":
                        return _stamp(self.dep_registry[name])
                    # meson truth: an explicit fallback: ['sub', 'varname']
                    # answers the dependency with the subproject's exported
                    # VARIABLE — weston spells dependency('aml1', fallback:
                    # ['aml', 'aml_dep']) exactly so, and only checking
                    # override registrations leaves the probe not-found even
                    # though the subproject executed and exported the dep.
                    if isinstance(explicit_fb, list) and len(explicit_fb) > 1 and explicit_fb[1]:
                        scopes = getattr(self, "_subproject_scopes", {})
                        sub_scope = scopes.get(sp_key, self.variables)
                        if sub_scope.get("__has_rust__"):
                            bound = None
                        else:
                            bound = sub_scope.get(str(explicit_fb[1]))
                        if bound is not None:
                            if name:
                                self.dep_registry[name] = bound
                            return _stamp(bound)
                    if provide is not None and provide[1]:
                        # meson truth: the [provide] binding answers the
                        # dependency with the subproject's exported variable
                        # no matter which candidate spelling physically
                        # reached the subproject — gtk's libtiff.wrap spells
                        # directory = tiff-4.7.0 while the tree on disk is
                        # subprojects/libtiff, so the executed candidate is
                        # the derived stem and never textually equals the
                        # provide's directory spelling. requiring that
                        # equality left the binding unfired and every
                        # libtiff-4 probe answered not-found inside the
                        # composition even though the library archived fine.
                        scopes = getattr(self, "_subproject_scopes", {})
                        sub_scope = scopes.get(sp_key, self.variables)
                        if sub_scope.get("__has_rust__"):
                            bound = None
                        else:
                            bound = sub_scope.get(provide[1])
                        if bound is not None:
                            # the [provide] variable binding is the answer —
                            # pangocairo resolves to whatever the subproject
                            # exported under that name.
                            if name:
                                self.dep_registry[name] = bound
                            return _stamp(bound)
                    # the subproject may register under a different spelling
                    # only; the original dep object keeps its system answer.
                    break
        # negative probes never cache — a fallback may execute later in the
        # evaluation and the override must reach the next spelling. positives
        # cache under the version-aware key; overrides are never overwritten.
        ovs = getattr(self, "_dep_overrides", {})
        found = dep.found() if hasattr(dep, "found") else False
        if name not in ovs:
            if found:
                self.dep_registry[cache_key] = dep
                if ver_key == "" and name:
                    self.dep_registry[name] = dep
        return dep

    def fn_import(self, args, kwargs):
        return ImportModule(str(args[0]) if args else "", interp=self)

    def fn_import_module(self, args, kwargs):
        # meson renamed import() to import_module() — the legacy spelling is
        # deprecated but keeps working; modern trees (wireplumber exactly so)
        # spell only the new form.
        return self.fn_import(args, kwargs)

    def fn_configure_file(self, args, kwargs):
        output = kwargs.get("output")
        input_arg = kwargs.get("input")
        if isinstance(input_arg, list):
            input_arg = input_arg[0] if input_arg else None
        if input_arg is None and args:
            input_arg = args[0]
        config = kwargs.get("configuration")
        if output is None:
            return None
        out_rel = str(output)
        build_dir = self.build_dir_for(self.current_dir)
        out_path = build_dir / out_rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        values = {}
        if isinstance(config, ConfData):
            values = dict(config.values)
        elif isinstance(config, dict):
            values = dict(config)
        content = ""
        if input_arg is not None:
            input_path = self.current_dir / str(input_arg)
            if input_path.exists():
                content = input_path.read_text(encoding="utf-8", errors="ignore")
            else:
                alt = self.build_dir_for(self.current_dir) / str(input_arg)
                if alt.exists():
                    content = alt.read_text(encoding="utf-8", errors="ignore")
        if input_arg is None and values and not kwargs.get("command"):
            # no-input form: meson writes the whole configuration header from
            # the data object — #define KEY for true, #define KEY value for
            # scalars, nothing for false. order follows insertion.
            # output_format: 'nasm' switches the directive prefix to '%' —
            # dav1d/checkasm configure their asm config exactly so, and a
            # '#define' spelling is a syntax error under nasm's preprocessor.
            out_format = kwargs.get("output_format", "c") or "c"
            prefix = "%" if out_format == "nasm" else "#"
            lines = []
            for key, value in values.items():
                if value is False or value is None:
                    continue
                if value is True:
                    lines.append("%sdefine %s" % (prefix, key))
                else:
                    lines.append("%sdefine %s %s" % (prefix, key, stringify(value)))
            content = "\n".join(lines) + "\n"
        # command form: configure_file(output: x, command: [...]) — not supported in first cut
        if content:
            fmt = kwargs.get("format", "meson")
            if fmt in ("cmake", "cmake@"):
                content = _apply_cmakedefine(content, values, self)
                if fmt == "cmake":
                    content = _substitute_dollar_vars(content, values, self)
                else:
                    content = _substitute_at_vars(content, values, self)
            else:
                content = _apply_mesondefine(content, values)
                content = _substitute_at_vars(content, values, self)
        if kwargs.get("command"):
            cmd = kwargs["command"]
            flat = _flatten(cmd if isinstance(cmd, list) else [cmd])
            argv = [stringify(x) for x in flat]
            # meson truth: input: accepts a LIST whose entries are generated
            # files exactly like source files — vpx's rtcd chain spells
            # input: [config_mk] + rtcd_py with indexed @INPUT0@/@INPUT1@
            # substitution, config_mk itself a configure_file output.
            # resolving only the first entry and leaving the indexes literal
            # starved rtcd.py of every argument and vpx_dsp/vp8/vp9 rtcd
            # headers never generated — the whole libvpx compile cascade.
            raw_inputs = kwargs.get("input") or []
            if not isinstance(raw_inputs, list):
                raw_inputs = [raw_inputs]
            input_files = _input_paths(raw_inputs, self.current_dir)
            resolved = []
            for a in argv:
                if a.strip() == "@INPUT@":
                    resolved.extend(input_files)
                    continue
                for idx, inp in enumerate(input_files):
                    a = a.replace("@INPUT%d@" % idx, inp)
                a = a.replace("@INPUT@", input_files[0] if input_files else "")
                a = a.replace("@OUTPUT@", str(out_path))
                # meson truth: @BASENAME@/@PLAINNAME@ inside command arguments
                # substitute the input file's stem/name — weston spells glslang's
                # --variable-name @BASENAME@ exactly so, and the literal text
                # otherwise lands inside the generated header as a C identifier.
                _base0 = os.path.basename(input_files[0]) if input_files else ''
                _stem0 = _base0.rsplit('.', 1)[0] if '.' in _base0 else _base0
                a = a.replace('@BASENAME@', _stem0).replace('@PLAINNAME@', _base0)
                a = a.replace("@OUTDIR@", str(build_dir))
                a = a.replace("@BUILD_ROOT@", str(self.build_root))
                resolved.append(a)
            argv = resolved
            # python scripts run through the host interpreter when the file
            # is not directly executable — meson does the same resolution.
            if argv and argv[0].endswith(".py") and not os.access(argv[0], os.X_OK):
                argv = [sys.executable] + argv
            try:
                proc = subprocess.run(argv, cwd=str(self.current_dir), timeout=120, capture_output=True)
                # capture: true — stdout IS the output file content.
                if kwargs.get("capture") and proc.returncode == 0 and proc.stdout:
                    out_path.write_bytes(proc.stdout)
                    self.configure_outputs.append((str(out_path), str(build_dir)))
                    return GeneratedFile(out_rel, str(self.current_dir), str(build_dir))
                if not kwargs.get("capture") and proc.returncode == 0 and out_path.exists():
                    self.configure_outputs.append((str(out_path), str(build_dir)))
                    return GeneratedFile(out_rel, str(self.current_dir), str(build_dir))
            except Exception:
                pass
        else:
            out_path.write_text(content, encoding="utf-8")
        # meson truth: configure_file output keeps the input's execute
        # permission — glib materializes gdbus-codegen from an executable
        # .in and overrides find_program with it, so every consumer in the
        # composition runs the configured script directly as a program. a
        # modeless copy is not executable and every such custom target
        # silently never generates (gtk's whole atspi backend exactly so).
        if input_arg:
            try:
                in_path = self.current_dir / str(input_arg)
                if in_path.exists() and os.access(str(in_path), os.X_OK):
                    os.chmod(str(out_path), 0o755)
            except Exception:
                pass
        self.configure_outputs.append((str(out_path), str(build_dir)))
        return GeneratedFile(out_rel, str(self.current_dir), str(build_dir))

    def fn_custom_target(self, args, kwargs):
        # execute simple literal command shapes (same trust contract as cmake -P)
        outputs = kwargs.get("output")
        if isinstance(outputs, str):
            outputs = [outputs]
        outputs = outputs or []
        inputs = kwargs.get("input") or []
        if not isinstance(inputs, list):
            inputs = [inputs]
        # meson truth: @BASENAME@/@PLAINNAME@ inside an output spelling
        # substitute the input file's basename without/with its extension —
        # wlroots spells every wayland protocol codegen output as
        # '@BASENAME@-protocol.c' per single-input custom_target, and
        # without the substitution every output collapses onto one literal
        # '@BASENAME@-protocol.c' file.
        if outputs and inputs:
            first_inp = stringify(_flatten(inputs)[0]) if _flatten(inputs) else ""
            base = os.path.basename(first_inp)
            plain = base
            stem = base.rsplit(".", 1)[0] if "." in base else base
            outputs = [
                str(out).replace("@BASENAME@", stem).replace("@PLAINNAME@", plain)
                for out in outputs
            ]
        command = kwargs.get("command") or []
        if not isinstance(command, list):
            command = [command]
        # meson truth: a compiler object inside a command array contributes
        # its executable list — fontconfig's cutout.py chain spells the bare
        # cpp object as its final argument exactly so, receiving the
        # preprocessor executable. stringifying the object yielded a python
        # repr and the gperf chain never ran.
        expanded_command = []
        for element in command:
            if isinstance(element, Compiler):
                expanded_command.extend([self.zig, "c++" if element.lang == "cpp" else "cc"])
            else:
                expanded_command.append(element)
        command = expanded_command
        build_dir = self.build_dir_for(self.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        produced = []
        for out in outputs:
            produced.append(GeneratedFile(str(out), str(self.current_dir), str(build_dir)))
        # custom_target outputs join the generated-include union exactly like
        # configure_file outputs — epoxy's gl_generated.h spelling is
        # epoxy/gl_generated.h, resolved through the output dir's parent.
        if outputs:
            self.configure_outputs.append((str(build_dir / str(outputs[0])), str(build_dir)))
        # compile-then-run codegen: command[0] is an executable target the
        # tree builds. meson builds it for the host and runs it — clap does
        # the same at adoption time, the same trust contract as cmake -P.
        first = _flatten(command)[0] if _flatten(command) else None
        if isinstance(first, MesonTarget):
            tool = self._build_codegen_tool(first)
            if tool is None:
                # meson truth: override-registered host-shape tools are
                # build-time artifacts, but their behavior is identical to
                # the host-installed binary of the same name — glib's
                # glib-compile-resources is a full link against the just-
                # built libglib, uncompilable mid-configure in any ordering,
                # while its output depends only on the xml input. gtk's
                # objcopy resource chain dead-ended here in every nested
                # composition: compile fails, deferral retries the same
                # compile, gtkresources.c never materializes. falling back
                # to the host tool is exactly what _resolve_gnome_tool does
                # for the gnome module spellings of the same chain.
                import shutil as _shutil
                tool = _shutil.which(first.name)
            if tool is None:
                # meson truth: compilation is build-time truth — a tree
                # spelling configure_file after its subdir() lines leaves
                # the tool uncompilable at the moment of use (orc writes
                # config.h on the root script's last line exactly so). the
                # generation retries once configure finishes.
                deferred = getattr(self, "_deferred_codegen", None)
                if deferred is not None:
                    deferred.append(("custom", (command, inputs, outputs, build_dir, kwargs, self.current_dir)))
            if tool is not None:
                flat = [tool] + [stringify(x) for x in _flatten(command)[1:]]
                input_files = _input_paths(inputs, self.current_dir)
                resolved = []
                for a in flat[1:]:
                    if a.strip() == "@INPUT@":
                        # a bare @INPUT@ expands into one argv element per
                        # input file — meson never space-joins them.
                        resolved.extend(input_files)
                        continue
                    if a.strip() == "@OUTPUT@" and outputs:
                        # same truth on the output side: a bare @OUTPUT@ in a
                        # multi-output target expands as one argv element per
                        # output — fontconfig's makealias receives both header
                        # paths exactly so.
                        resolved.extend(str(build_dir / str(out)) for out in outputs)
                        continue
                    for idx, inp in enumerate(input_files):
                        a = a.replace("@INPUT%d@" % idx, inp)
                    a = a.replace("@INPUT@", input_files[0] if input_files else "")
                    # meson truth: @BASENAME@/@PLAINNAME@ inside command arguments
                    # substitute the input file's stem/name — weston spells glslang's
                    # --variable-name @BASENAME@ exactly so, and the literal text
                    # otherwise lands inside the generated header as a C identifier.
                    _base0 = os.path.basename(input_files[0]) if input_files else ''
                    _stem0 = _base0.rsplit('.', 1)[0] if '.' in _base0 else _base0
                    a = a.replace('@BASENAME@', _stem0).replace('@PLAINNAME@', _base0)
                    a = a.replace("@OUTDIR@", str(build_dir))
                    a = a.replace("@BUILD_ROOT@", str(self.build_root))
                    if outputs:
                        for oidx, out in enumerate(outputs):
                            a = a.replace("@OUTPUT%d@" % oidx, str(build_dir / str(out)))
                        a = a.replace("@OUTPUT@", str(build_dir / str(outputs[0])))
                    resolved.append(a)
                argv = [flat[0]] + resolved
                out_file = build_dir / str(outputs[0]) if outputs else None
                if out_file is not None and out_file.exists():
                    pass
                elif out_file is not None:
                    try:
                        if kwargs.get("capture"):
                            proc = subprocess.run(argv, cwd=str(build_dir), timeout=120, capture_output=True)
                            if proc.returncode == 0:
                                out_file.write_bytes(proc.stdout)
                        else:
                            subprocess.run(argv, cwd=str(build_dir), timeout=120, capture_output=True)
                    except Exception as exc:
                        self.warnings.append("codegen run failed: %s" % exc)
        # interpreter-script command head: embed.py spelling command heads
        # execute through the interpreter matching their extension, exactly
        # like the cmake script-codegen contract.
        flat0 = [stringify(x) for x in _flatten(command)]
        if flat0 and not isinstance(first, MesonTarget):
            head = flat0[0]
            pythonish = head.endswith(("python", "python3")) or "python" in os.path.basename(head)
            if pythonish and len(flat0) > 1:
                script = flat0[1]
                if not os.path.isabs(script):
                    script = str(self.current_dir / script)
                if os.path.exists(script):
                    out_file = build_dir / str(outputs[0]) if outputs else None
                    input_files = _input_paths(inputs, self.current_dir)
                    resolved = []
                    for a in flat0[2:]:
                        if a.strip() == "@INPUT@":
                            resolved.extend(input_files)
                            continue
                        if a.strip() == "@OUTPUT@" and outputs:
                            resolved.extend(str(build_dir / str(out)) for out in outputs)
                            continue
                        for idx, inp in enumerate(input_files):
                            a = a.replace("@INPUT%d@" % idx, inp)
                        a = a.replace("@INPUT@", input_files[0] if input_files else "")
                        # meson truth: @BASENAME@/@PLAINNAME@ inside command arguments
                        # substitute the input file's stem/name — weston spells glslang's
                        # --variable-name @BASENAME@ exactly so, and the literal text
                        # otherwise lands inside the generated header as a C identifier.
                        _base0 = os.path.basename(input_files[0]) if input_files else ''
                        _stem0 = _base0.rsplit('.', 1)[0] if '.' in _base0 else _base0
                        a = a.replace('@BASENAME@', _stem0).replace('@PLAINNAME@', _base0)
                        a = a.replace("@OUTDIR@", str(build_dir))
                        a = a.replace("@BUILD_ROOT@", str(self.build_root))
                        if outputs:
                            for oidx, out in enumerate(outputs):
                                a = a.replace("@OUTPUT%d@" % oidx, str(build_dir / str(out)))
                            a = a.replace("@OUTPUT@", str(build_dir / str(outputs[0])))
                        resolved.append(a)
                    if out_file is not None and not out_file.exists():
                        try:
                            if kwargs.get("capture"):
                                proc = subprocess.run([head, script] + resolved, cwd=str(build_dir), timeout=180, capture_output=True)
                                if proc.returncode == 0:
                                    out_file.write_bytes(proc.stdout)
                            else:
                                subprocess.run([head, script] + resolved, cwd=str(build_dir), timeout=180, capture_output=True)
                        except Exception:
                            pass
            if head.endswith(".py") and (self.current_dir / head).exists() or (head.endswith(".py") and __import__("shutil").which(head)):
                script = head if os.path.isabs(head) else str(self.current_dir / head)
                out_file = build_dir / str(outputs[0]) if outputs else None
                input_files = _input_paths(inputs, self.current_dir)
                resolved = []
                for a in flat0[1:]:
                    if a.strip() == "@INPUT@":
                        resolved.extend(input_files)
                        continue
                    if a.strip() == "@OUTPUT@" and outputs:
                        resolved.extend(str(build_dir / str(out)) for out in outputs)
                        continue
                    for idx, inp in enumerate(input_files):
                        a = a.replace("@INPUT%d@" % idx, inp)
                    a = a.replace("@INPUT@", input_files[0] if input_files else "")
                    # meson truth: @BASENAME@/@PLAINNAME@ inside command arguments
                    # substitute the input file's stem/name — weston spells glslang's
                    # --variable-name @BASENAME@ exactly so, and the literal text
                    # otherwise lands inside the generated header as a C identifier.
                    _base0 = os.path.basename(input_files[0]) if input_files else ''
                    _stem0 = _base0.rsplit('.', 1)[0] if '.' in _base0 else _base0
                    a = a.replace('@BASENAME@', _stem0).replace('@PLAINNAME@', _base0)
                    a = a.replace("@OUTDIR@", str(build_dir))
                    a = a.replace("@BUILD_ROOT@", str(self.build_root))
                    if outputs:
                        for oidx, out in enumerate(outputs):
                            a = a.replace("@OUTPUT%d@" % oidx, str(build_dir / str(out)))
                        a = a.replace("@OUTPUT@", str(build_dir / str(outputs[0])))
                    resolved.append(a)
                if out_file is not None and not out_file.exists():
                    try:
                        if kwargs.get("capture"):
                            proc = subprocess.run(["python3", script] + resolved, cwd=str(build_dir), timeout=120, capture_output=True)
                            if proc.returncode == 0:
                                out_file.write_bytes(proc.stdout)
                            elif proc.returncode != 0:
                                self.warnings.append("codegen %s rc=%d: %s" % (os.path.basename(script), proc.returncode, (proc.stderr or b"")[:200]))
                        else:
                            proc = subprocess.run(["python3", script] + resolved, cwd=str(build_dir), timeout=120, capture_output=True)
                            if proc.returncode != 0:
                                self.warnings.append("codegen %s rc=%d: %s" % (os.path.basename(script), proc.returncode, (proc.stderr or b"")[:200]))
                    except Exception as exc:
                        self.warnings.append("codegen %s failed: %s" % (os.path.basename(script), exc))
        # generic external-program head: any resolvable executable drives the
        # codegen with the same substitution contract — orcc, glib-mkenums,
        # and every other system tool meson trees spell directly. this is the
        # same trust contract as meson itself: adoption executes the tree's
        # build machinery exactly as a native build would.
        flat_gen = [stringify(x) for x in _flatten(command)]
        if flat_gen and not isinstance(first, MesonTarget):
            head_prog = flat_gen[0]
            resolved_head = head_prog if os.path.isabs(head_prog) and os.path.exists(head_prog) else __import__("shutil").which(head_prog)
            if resolved_head is None and os.path.isabs(head_prog):
                # meson truth: an override-registered codegen tool is a
                # build-time artifact — the composition glib overrides
                # glib-compile-resources onto its own compiled binary, which
                # does not exist while the configure surface still executes.
                # the mirror path is unresolvable at adoption time by
                # construction; the honest fallback is the host tool of the
                # same name, exactly what _resolve_gnome_tool does. gtk's
                # objcopy resource chain inside the nested gstreamer copy
                # spelled the override path verbatim and every glib-compile-
                # resources custom target silently never ran — gtkresources
                # and the entire blob chain missing.
                resolved_head = __import__("shutil").which(os.path.basename(head_prog))
            already = head_prog in ("python3", "python", "perl", "sh") or head_prog.endswith(".py")
            if resolved_head and not already and outputs:
                input_files2 = _input_paths(inputs, self.current_dir)
                resolved_args = []
                for a in flat_gen[1:]:
                    if a.strip() == "@INPUT@":
                        resolved_args.extend(input_files2)
                        continue
                    if a.strip() == "@OUTPUT@" and outputs:
                        resolved_args.extend(str(build_dir / str(out)) for out in outputs)
                        continue
                    for idx, inp in enumerate(input_files2):
                        a = a.replace("@INPUT%d@" % idx, inp)
                    a = a.replace("@INPUT@", input_files2[0] if input_files2 else "")
                    # meson truth: @BASENAME@/@PLAINNAME@ inside command arguments
                    # substitute the input file's stem/name — weston spells glslang's
                    # --variable-name @BASENAME@ exactly so, and the literal text
                    # otherwise lands inside the generated header as a C identifier.
                    _base0 = os.path.basename(input_files2[0]) if input_files2 else ''
                    _stem0 = _base0.rsplit('.', 1)[0] if '.' in _base0 else _base0
                    a = a.replace('@BASENAME@', _stem0).replace('@PLAINNAME@', _base0)
                    a = a.replace("@OUTDIR@", str(build_dir))
                    a = a.replace("@BUILD_ROOT@", str(self.build_root))
                    for oidx, out in enumerate(outputs):
                        a = a.replace("@OUTPUT%d@" % oidx, str(build_dir / str(out)))
                    a = a.replace("@OUTPUT@", str(build_dir / str(outputs[0])))
                    resolved_args.append(a)
                missing_out = [build_dir / str(o) for o in outputs if not (build_dir / str(o)).exists()]
                if missing_out:
                    try:
                        if kwargs.get("capture"):
                            proc = subprocess.run([resolved_head] + resolved_args, cwd=str(build_dir), timeout=120, capture_output=True)
                            if proc.returncode == 0:
                                missing_out[0].write_bytes(proc.stdout)
                        else:
                            subprocess.run([resolved_head] + resolved_args, cwd=str(build_dir), timeout=120, capture_output=True)
                    except Exception:
                        pass
        # literal-script execution gate: single interpreter + in-tree script
        flat = [stringify(x) for x in _flatten(command)]
        if flat and flat[0] in ("python3", "python", "perl", "sh"):
            script = flat[1] if len(flat) > 1 else ""
            script_path = (self.current_dir / script)
            if script and script_path.exists() and not any("@" in a for a in flat[:2]):
                argv = []
                in_paths = _input_paths(inputs, self.current_dir)
                for a in flat:
                    if a.strip() == "@INPUT@" and in_paths:
                        argv.extend(in_paths)
                        continue
                    if a.strip() == "@OUTPUT@" and outputs:
                        # meson truth: bare @OUTPUT@ expands as one argv
                        # element per output — makealias receives both header
                        # paths; single-string substitution shifted every
                        # later argument and the tail header landed on top of
                        # the generated fontconfig.h.
                        argv.extend(str(build_dir / str(out)) for out in outputs)
                        continue
                    a = a.replace("@INPUT@", in_paths[0] if in_paths else "")
                    a = a.replace("@OUTPUT@", str(build_dir / str(outputs[0])) if outputs else "")
                    argv.append(a)
                if outputs and (build_dir / str(outputs[0])).exists():
                    pass
                else:
                    try:
                        subprocess.run(argv, cwd=str(self.current_dir), timeout=90, capture_output=True)
                    except Exception:
                        pass
        for gen in produced:
            expected = Path(gen.build_dir) / gen.output_name
            if expected.exists():
                continue
            # meson truth: generator scripts spelling their own output
            # directory (qemu's qapi-gen `-o qapi`) materialize outputs one
            # level deeper than the meson-declared location — downstream
            # consumers (qemu's tracetool chain) read the generated file
            # through the declared GeneratedFile identity, so the identity
            # must reconcile with where the file actually landed rather than
            # where the declaration guessed it would.
            matches = list(Path(gen.build_dir).rglob(Path(gen.output_name).name))
            if len(matches) == 1:
                gen.output_name = str(matches[0].relative_to(gen.build_dir))
        return produced if len(produced) != 1 else (produced[0] if produced else None)

    def _run_generated_program(self, exe, argv, gen):
        # execute a generator step: resolve the program head (a find_program
        # result, a file path, or a compile-then-run target) and run it so
        # the declared output materializes in the build mirror.
        import shutil as _sh
        out_path = Path(gen.path())
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(exe, MesonTarget):
            tool = self._build_codegen_tool(exe)
            head = tool
            if head is None:
                # meson truth: every compile happens at build time, after all
                # of configure finished — a tree spelling configure_file
                # after its subdir() lines (orc writes config.h on the last
                # line of the root script exactly so) leaves the codegen
                # tool uncompilable at the moment of use through no fault of
                # its own. defer the generation to end-of-configure, where
                # the whole configure surface exists.
                deferred = getattr(self, "_deferred_codegen", None)
                if deferred is not None:
                    deferred.append(("generator", (exe, list(argv), gen)))
                return
        else:
            text = str(exe) if exe is not None else ""
            if os.path.isabs(text) and os.path.exists(text):
                head = text
            else:
                head = _sh.which(text)
        if head is None:
            return
        full = [head] + [str(a) for a in argv]
        try:
            subprocess.run(full, cwd=str(out_path.parent), timeout=120, capture_output=True)
        except Exception as exc:
            self.warnings.append("generator run failed: %s" % exc)

    def fn_generator(self, args, kwargs):
        # meson truth: generator() captures a program plus output templates
        # and arguments; process() later runs it per input producing
        # generated sources — xkbcommon drives wayland-scanner for xdg-shell
        # exactly so.
        exe = args[0] if args else None
        output_templates = kwargs.get("output") or []
        if isinstance(output_templates, str):
            output_templates = [output_templates]
        # meson truth: generator arguments flatten nested lists — x264 spells
        # arguments: [asflags, '-DHIGH_BIT_DEPTH=...'] with asflags itself a
        # list exactly so, and an unflattened list stringifies into a python
        # repr that kills every include path the assembler needs.
        arguments = [a for a in _flatten(kwargs.get("arguments") or [])]
        interp = self

        class _Generator:
            def process(self_inner, *inputs, **kw):
                out = []
                for item in _flatten(inputs):
                    plain = str(item)
                    stem = Path(plain).stem
                    # meson truth: one generator invocation produces every
                    # output template of the generator — the templates only
                    # declare what the command writes.
                    gens = []
                    for template in output_templates:
                        name = template.replace("@BASENAME@", stem).replace("@PLAINNAME@", Path(plain).name)
                        gens.append(GeneratedFile(name, interp.current_dir, interp.build_dir_for(interp.current_dir)))
                    if not gens:
                        continue
                    argv = []
                    extra_args = kw.get("extra_args") or []
                    if isinstance(extra_args, str):
                        extra_args = [extra_args]
                    # meson truth: a relative input spelling resolves against
                    # the calling meson.build's source directory, never the
                    # invocation cwd — the generator runs inside the build
                    # mirror, so a bare 'gtk-shell.xml' (wayfire's in-tree
                    # protocols spell exactly so) opened nothing and the
                    # generation silently never happened.
                    input_arg = plain
                    if not os.path.isabs(plain):
                        candidate = Path(interp.current_dir) / plain
                        if candidate.exists():
                            input_arg = str(candidate)
                    for a in arguments:
                        text = str(a)
                        text = text.replace("@INPUT@", input_arg).replace("@BASENAME@", stem)
                        text = text.replace("@PLAINNAME@", Path(plain).name).replace("@CURRENT_SOURCE_DIR@", str(interp.current_dir))
                        if "@OUTPUT@" in text:
                            text = text.replace("@OUTPUT@", gens[0].path())
                        # meson truth: @DEPFILE@ names the dependency-file
                        # the generator writes beside its output and
                        # @EXTRA_ARGS@ splices process()-time extra flags —
                        # dav1d's nasm generator spells both exactly so, and
                        # a literal placeholder token kills the assembler
                        # invocation outright.
                        if "@DEPFILE@" in text:
                            text = text.replace("@DEPFILE@", gens[0].path() + ".ndep")
                        if "@EXTRA_ARGS@" in text:
                            if extra_args:
                                for ea in extra_args:
                                    argv.append(str(ea))
                            continue
                        argv.append(text)
                    interp._run_generated_program(exe, argv, gens[0])
                    out.extend(gens)
                return out

        return _Generator()

    def fn_run_command(self, args, kwargs):
        flat = [stringify(x) for x in _flatten(args)]
        kwargs.get("check", False)
        if not flat:
            return RunResult(1, "", "")
        try:
            proc = subprocess.run(flat, cwd=str(self.current_dir), capture_output=True, timeout=60, text=True)
            return RunResult(proc.returncode, proc.stdout or "", proc.stderr or "")
        except Exception:
            return RunResult(1, "", "")

    def fn_error(self, args, kwargs):
        raise MesonError("meson error(): %s" % " ".join(stringify(a) for a in args))

    def fn_warning(self, args, kwargs):
        self.warnings.append("meson warning: %s" % " ".join(stringify(a) for a in args))

    def fn_message(self, args, kwargs):
        return None

    def fn_summary(self, args, kwargs):
        return None

    def fn_install_data(self, args, kwargs):
        return None

    def fn_add_test_setup(self, args, kwargs):
        return None

    def fn_install_headers(self, args, kwargs):
        return None

    def fn_install_man(self, args, kwargs):
        return None

    def fn_install_subdir(self, args, kwargs):
        return None

    def fn_pkgconfig(self, args, kwargs):
        return None

    def fn_test(self, args, kwargs):
        return None

    def fn_benchmark(self, args, kwargs):
        return None

    def fn_vcs_tag(self, args, kwargs):
        # meson truth: vcs_tag copies input to output substituting @VCS_TAG@
        # with the version control describe string, or the fallback when the
        # tree is not a repository. chained generated inputs resolve through
        # their build output path.
        input_arg = kwargs.get("input")
        output = kwargs.get("output")
        if output is None:
            return None
        build_dir = self.build_dir_for(self.current_dir)
        out_path = build_dir / str(output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        text = ""
        if isinstance(input_arg, GeneratedFile):
            src = Path(input_arg.build_dir) / str(input_arg.output_name)
        elif input_arg is not None:
            src = self.current_dir / str(input_arg)
        else:
            src = None
        if src is not None and src.exists():
            text = src.read_text(encoding="utf-8", errors="ignore")
        tag = None
        try:
            proc = subprocess.run(
                ["git", "-C", str(self.root), "describe", "--tags", "--long", "--always"],
                capture_output=True, timeout=20,
            )
            if proc.returncode == 0:
                tag = proc.stdout.decode().strip() or None
        except Exception:
            pass
        if not tag:
            tag = str(kwargs.get("fallback", ""))
        text = text.replace("@VCS_TAG@", tag)
        out_path.write_text(text, encoding="utf-8")
        self.configure_outputs.append((str(out_path), str(build_dir)))
        return GeneratedFile(str(output), str(self.current_dir), str(build_dir))

    def _ensure_subproject(self, name):
        # meson truth: a missing subprojects/<name>/ with a sibling <name>.wrap
        # of type wrap-file is fetched from source_url and unpacked exactly
        # once. downloads are adoption-time codegen of the same trust class as
        # meson's own `meson setup` — hashes are verified when the wrap pins
        # one, and a failed fetch honestly answers not-found.
        import configparser
        import hashlib
        import shutil as _shutil
        import tarfile
        import urllib.request
        import zipfile

        base = self.root / "subprojects"
        for probe_root in self._project_ancestry():
            cand = probe_root / "subprojects" / name
            if (cand / "meson.build").exists():
                return cand
            wrap = probe_root / "subprojects" / ("%s.wrap" % name)
            if wrap.exists():
                base = probe_root / "subprojects"
                break
        wrap = base / ("%s.wrap" % name)
        if not wrap.exists():
            # meson truth: the wrap's own filename is the subproject name and
            # the directory key only renames what the extraction is called —
            # webrtc-audio-processing nests abseil-cpp.wrap whose directory
            # spells abseil-cpp-20240722.0, so a [provide]-driven candidate
            # named after the directory finds no <candidate>.wrap even though
            # the wrap providing it sits right there. scan the ancestry wrap
            # files for one whose directory spelling matches.
            for probe_root in self._project_ancestry():
                wraps_dir = probe_root / "subprojects"
                if not wraps_dir.is_dir():
                    continue
                for candidate_wrap in sorted(wraps_dir.glob("*.wrap")):
                    try:
                        probe_cfg = configparser.ConfigParser()
                        probe_cfg.read(str(candidate_wrap))
                    except Exception:
                        continue
                    for section_name in ("wrap-file", "wrap-git", "wrap-hg", "wrap-svn"):
                        if probe_cfg.has_section(section_name) and probe_cfg.has_option(section_name, "directory"):
                            if probe_cfg.get(section_name, "directory").strip() == name:
                                wrap = candidate_wrap
                                base = wraps_dir
                                break
                    if wrap.exists():
                        break
                if wrap.exists():
                    break
        if not wrap.exists():
            return None
        try:
            cfg = configparser.ConfigParser()
            cfg.read(str(wrap))
        except Exception:
            return None
        if "wrap-git" in cfg:
            import subprocess as _sp
            section = cfg["wrap-git"]
            url = section.get("url", "")
            revision = section.get("revision", "")
            target = base / section.get("directory", name)
            if not url:
                return None
            try:
                if target.exists() and not (target / "meson.build").exists() and not any(target.iterdir()):
                    # a git submodule placeholder is an empty directory — the
                    # clone below cannot write into an existing path, and meson
                    # truth is the wrap replaces the placeholder entirely.
                    import shutil as _sh2
                    _sh2.rmtree(target, ignore_errors=True)
                argv = ["git", "clone", "--depth", "1"]
                if revision:
                    argv += ["--branch", revision]
                argv += [url, str(target)]
                proc = _sp.run(argv, capture_output=True, timeout=420)
                if proc.returncode != 0 and revision and target.exists() is False:
                    # wrap-git pins bare commit shas — a sha is not a branch,
                    # so clone --branch refuses it. meson truth is clone then
                    # checkout: fetch the pinned object directly instead.
                    target.mkdir(parents=True, exist_ok=True)
                    steps = [
                        ["git", "-C", str(target), "init", "-q"],
                        ["git", "-C", str(target), "remote", "add", "origin", url],
                        ["git", "-C", str(target), "fetch", "--depth", "1", "-q", "origin", revision],
                        ["git", "-C", str(target), "checkout", "-q", "FETCH_HEAD"],
                    ]
                    ok = True
                    for step in steps:
                        if _sp.run(step, capture_output=True, timeout=420).returncode != 0:
                            ok = False
                            break
                    if not ok:
                        import shutil as _shutil
                        _shutil.rmtree(target, ignore_errors=True)
                return target if (target / "meson.build").exists() else None
            except Exception:
                return None
        if "wrap-file" not in cfg:
            return None
        section = cfg["wrap-file"]
        url = section.get("source_url", "")
        if not url:
            return None
        packagecache = base / "packagecache"
        packagecache.mkdir(parents=True, exist_ok=True)
        fname = section.get("source_filename", url.rsplit("/", 1)[-1])
        dest = packagecache / fname
        try:
            if not dest.exists():
                urllib.request.urlretrieve(url, str(dest))
            expect = section.get("source_hash", "")
            if expect:
                digest = hashlib.sha256(dest.read_bytes()).hexdigest()
                if digest != expect:
                    return None
            target = base / name
            if fname.endswith(".zip"):
                with zipfile.ZipFile(str(dest)) as zf:
                    zf.extractall(str(base / "_unpacked"))
            else:
                with tarfile.open(str(dest)) as tf:
                    tf.extractall(str(base / "_unpacked"))
            entries = list((base / "_unpacked").iterdir())
            if target.exists():
                _shutil.rmtree(str(target))
            if len(entries) == 1 and entries[0].is_dir():
                _shutil.move(str(entries[0]), str(target))
            else:
                _shutil.move(str(base / "_unpacked"), str(target))
            if (base / "_unpacked").exists():
                _shutil.rmtree(str(base / "_unpacked"), ignore_errors=True)
            # meson truth: wrapdb wraps carry a patch zip overlaying the
            # upstream source with the meson build system itself — lua
            # upstream ships only a Makefile; the wrapdb patch is what makes
            # it a meson subproject at all. the overlay extracts into the
            # same directory after the source unpack, hash-verified exactly
            # like the source.
            patch_url = section.get("patch_url", "")
            if patch_url and target.exists():
                patch_fname = section.get("patch_filename", patch_url.rsplit("/", 1)[-1])
                patch_dest = packagecache / patch_fname
                try:
                    if not patch_dest.exists():
                        urllib.request.urlretrieve(patch_url, str(patch_dest))
                    patch_expect = section.get("patch_hash", "")
                    patch_ok = True
                    if patch_expect:
                        patch_digest = hashlib.sha256(patch_dest.read_bytes()).hexdigest()
                        patch_ok = patch_digest == patch_expect
                    if patch_ok:
                        # wrapdb patch zips prefix every entry with the
                        # upstream tarball's top-level directory name — the
                        # overlay truth is the patch merging INTO the already
                        # moved tree, so the shared leading component strips.
                        with zipfile.ZipFile(str(patch_dest)) as pzf:
                            names = pzf.namelist()
                            tops = {n.split("/", 1)[0] for n in names if n.strip("/")}
                            strip = len(tops) == 1 and all("/" in n or n.endswith("/") for n in names)
                            prefix = (names[0].split("/", 1)[0] + "/") if strip else ""
                            for member in names:
                                rel = member[len(prefix):] if strip and member.startswith(prefix) else member
                                if not rel or rel.endswith("/"):
                                    continue
                                dest_path = target / rel
                                dest_path.parent.mkdir(parents=True, exist_ok=True)
                                with pzf.open(member) as srcf:
                                    dest_path.write_bytes(srcf.read())
                except Exception:
                    pass
            return target if (target / "meson.build").exists() else None
        except Exception:
            return None

    def _project_ancestry(self):
        chain = []
        probe = self.current_dir
        while True:
            chain.append(probe)
            if probe == self.root or probe.parent == probe:
                break
            probe = probe.parent
        return chain

    def fn_subproject(self, args, kwargs):
        # meson truth: subproject() executes subprojects/<name>/meson.build in
        # the same interpreter universe and hands back an object whose
        # get_variable reads what the subproject exported. empty wraps (an
        # uninitialized submodule) honestly answer not-found.
        name = str(args[0]) if args else ""
        # meson truth: subprojects resolve against the project spelling them —
        # a nested subproject lives in its parent subproject's own
        # subprojects/ directory (glib inside pango carries gvdb inside
        # glib/subprojects/). walk the current dir's ancestry to the root.
        sub_dir = self.root / "subprojects" / name
        probe = self.current_dir
        while True:
            candidate = probe / "subprojects" / name
            if (candidate / "meson.build").exists():
                sub_dir = candidate
                break
            if probe == self.root or probe.parent == probe:
                break
            probe = probe.parent
        interp = self
        # meson evaluates a subproject exactly once — every later subproject()
        # call for the same name hands back the first object. re-execution
        # duplicated every target of gst-plugins-base five times over in the
        # gstreamer mono-repo, once per consumer plugin subproject.
        class _Subproject:
            def found(self):
                return (sub_dir / "meson.build").exists()

            def get_variable(self, varname, default=None):
                scopes = getattr(interp, "_subproject_scopes", {})
                scope = scopes.get(str(sub_dir))
                if scope is not None and str(varname) in scope:
                    return scope[str(varname)]
                return interp.variables.get(str(varname), default if default is not None else "")

        if not hasattr(self, "_subproject_cache"):
            self._subproject_cache = {}
        if not (sub_dir / "meson.build").exists():
            fetched = self._ensure_subproject(name)
            if fetched is not None:
                sub_dir = fetched
        # meson truth: subproject identity is the resolved DIRECTORY, never
        # the bare name — gtk's gstreamer-full.wrap materializes the meta
        # repo at subprojects/gstreamer while the meta's own core lives at
        # subprojects/gstreamer/subprojects/gstreamer: both spell the name
        # 'gstreamer', and a name-keyed cache answered the meta repo for the
        # core, so the core never executed and every plugin compiled without
        # the core include surface (the gst/gst.h cascade).
        key = str(sub_dir)
        if key in self._subproject_cache:
            cached = self._subproject_cache[key]
            if cached is None:
                # executed through the dependency fallback before any explicit
                # subproject() spelling — the universe is already loaded, the
                # object is just a variable window onto it.
                ret = _Subproject()
                self._subproject_cache[key] = ret
                return ret
            return cached

        if not (sub_dir / "meson.build").exists():
            missing = SubprojectNotFound()
            self._subproject_cache[key] = missing
            return missing
        self.apply_default_options(sub_dir, kwargs.get("default_options"))
        scope = self._execute_scoped_subproject(sub_dir / "meson.build")
        self._subproject_scopes[key] = scope
        result = _Subproject()
        self._subproject_cache[key] = result
        return result

    def fn_gettext(self, args, kwargs):
        return None

    def fn_env(self, args, kwargs):
        return {}

    def fn_range(self, args, kwargs):
        return list(range(int(args[0]) if args else 0))

    def fn_disabler(self, args, kwargs):
        return Disabler()

    def fn_is_disabler(self, args, kwargs):
        return isinstance(args[0], Disabler) if args else False

    def fn_set_variable(self, args, kwargs):
        if len(args) >= 2:
            self.variables[str(args[0])] = args[1]

    def fn_get_variable(self, args, kwargs):
        return self.variables.get(str(args[0]), args[1] if len(args) > 1 else "")

    def fn_is_variable(self, args, kwargs):
        return str(args[0]) in self.variables if args else False

    def fn_unset_variable(self, args, kwargs):
        if args:
            self.variables.pop(str(args[0]), None)

    def fn_add_global_arguments(self, args, kwargs):
        existing = self.variables.get("__global_args", [])
        existing.extend(stringify(a) for a in _flatten(args))
        self.variables["__global_args"] = existing

    def fn_add_project_arguments(self, args, kwargs):
        existing = self.variables.get("__project_args", [])
        existing.extend(stringify(a) for a in _flatten(args))
        self.variables["__project_args"] = existing

    def fn_add_project_dependencies(self, args, kwargs):
        # meson truth: project dependencies apply their compile surface to
        # every target the project declares after the call — qemu pins glib
        # project-wide exactly so, and without it every target relying on
        # the project-wide application compiles without glib.h (the qemu
        # 55/57 class). the merge happens at target creation, which is
        # exactly meson's after-the-call scoping.
        existing = self.variables.get("__project_deps", [])
        for dep in _flatten(args):
            if dep not in existing:
                existing.append(dep)
        self.variables["__project_deps"] = existing

    def fn_add_project_link_arguments(self, args, kwargs):
        # scoped exactly like add_project_arguments; the manifest carries no
        # raw link-flag channel yet, so these are recorded for scoping truth
        # and applied when the emission channel exists.
        existing = self.variables.get("__project_link_args", [])
        existing.extend(stringify(a) for a in _flatten(args))
        self.variables["__project_link_args"] = existing

    def fn_install_emptydir(self, args, kwargs):
        return None

    def fn_alias_target(self, args, kwargs):
        # aliases only rename ninja invocation targets, which clap does not
        # model — compile truth is unaffected.
        return None

    def fn_run_target(self, args, kwargs):
        # run_target is a ninja-invoked arbitrary command (lint/format/CI
        # helpers) — never part of the compile graph.
        return None

    def fn_add_languages(self, args, kwargs):
        # clap compiles through zig: c-family languages are supported.
        # nasm assembles through the host nasm exactly like meson driving
        # the host assembler — wave 103 assembles .asm units with it, so
        # the language is supported whenever the host binary exists, and
        # absent exactly like meson answering false when it does not.
        import shutil as _shutil
        langs = [str(a) for a in args] if args else []
        supported = {"c", "cpp", "objc", "objcpp", "c++"}
        if _shutil.which("nasm"):
            supported.add("nasm")
        required = kwargs.get("required", True) if kwargs else True
        ok = all(lang in supported for lang in langs) if langs else True
        if not ok and required is True:
            return False
        return ok

    def fn_assert(self, args, kwargs):
        # meson truth: assert(condition, message?) aborts evaluation when the
        # condition is false — trees gate critical probe truths on it. the
        # error rides the same non-fatal channel as error(): recorded as a
        # warning, never silently passed.
        condition = args[0] if args else False
        if not condition:
            message = str(args[1]) if len(args) > 1 else "assertion failed"
            raise MesonError(message)
        return None

    def fn_find_program(self, args, kwargs):
        interp = self
        overrides = getattr(self, "_program_overrides", {})
        if args and str(args[0]) in overrides and overrides[str(args[0])] is not None:
            return overrides[str(args[0])]

        class _Prog:
            def __init__(self, name, fallbacks=None):
                self._name = str(name)
                # meson truth: multiple positional names are fallback
                # candidates probed in order — find_program('glslang',
                # 'glslangValidator') answers glslangValidator wherever the
                # first spelling is absent, which is every Debian-shaped
                # host. probing only the first name answered not-found and
                # subdir_done() skipped the entire vulkan shader codegen.
                self._fallbacks = [str(f) for f in (fallbacks or [])]
                # resolve eagerly: current_dir moves on as subdir() walks,
                # and a program found in tools/ must still resolve there
                # when a later glib/meson.build command stringifies it.
                import shutil
                self._resolved = None
                if os.sep in self._name or (os.altsep and os.altsep in self._name):
                    # a spelling with a path component is a file inside the
                    # tree, never a PATH lookup — and shutil.which would
                    # "find" it relative to the process cwd, pinning whatever
                    # directory the adoption happened to run from instead of
                    # the tree (gtk's build-aux/meson/gen-visibility-macros.py
                    # resolved when clap init ran anywhere but the tree root).
                    candidate = interp.current_dir / self._name
                    if candidate.exists():
                        self._resolved = str(candidate)
                else:
                    self._resolved = shutil.which(self._name)
                    if self._resolved is None:
                        candidate = interp.current_dir / self._name
                        if candidate.exists():
                            self._resolved = str(candidate)
                    if self._resolved is None:
                        for fallback in self._fallbacks:
                            if os.sep not in fallback:
                                hit = shutil.which(fallback)
                            else:
                                hit = None
                            if hit is None:
                                cand = interp.current_dir / fallback
                                if cand.exists():
                                    hit = str(cand)
                            if hit is not None:
                                self._resolved = hit
                                break

            def found(self):
                if self._resolved is not None:
                    return True
                return (interp.current_dir / self._name).exists()

            def path(self):
                if self._resolved is not None:
                    return self._resolved
                candidate = interp.current_dir / self._name
                return str(candidate) if candidate.exists() else self._name

            def full_path(self):
                return self.path()

            def version(self):
                # meson truth: program.version() runs the program for its
                # version banner and parses the first dotted number —
                # xkbcommon gates the yacc chain on bison.version() exactly
                # so, and an unknown method here stringified into the chain.
                resolved = self._resolved
                if resolved is None:
                    return ""
                try:
                    proc = subprocess.run(
                        [resolved, "--version"], capture_output=True, timeout=20, text=True
                    )
                    banner = (proc.stdout or "") + (proc.stderr or "")
                except Exception:
                    return ""
                hit = _re.search(r"\d+(?:\.\d+)+", banner)
                return hit.group(0) if hit else ""

            def __str__(self):
                return self.path()

        return _Prog(args[0] if args else "", fallbacks=list(args[1:]) if len(args) > 1 else [])

    def fn_environment(self, args, kwargs):
        # meson truth: environment() is a mutable string-map object spelling
        # set/append/prepend/get/unset for test() and run_command env kwarg
        # consumption — a bare dict answers no methods and every assertion
        # the tree makes on it silently misfires.
        class _Environment:
            # composition, not a dict subclass: the interpreter dispatches
            # dict methods before instance attributes, so subclassing would
            # shadow every one of these spellings behind the generic
            # dict-handler answers.
            def __init__(self):
                self._vars = {}

            def set(self, name, value, *a, **k):
                self._vars[str(name)] = str(value)

            def append(self, name, value, separator=":", **k):
                cur = self._vars.get(str(name), "")
                self._vars[str(name)] = (cur + str(separator) + str(value)) if cur else str(value)

            def prepend(self, name, value, separator=":", **k):
                cur = self._vars.get(str(name), "")
                self._vars[str(name)] = (str(value) + str(separator) + cur) if cur else str(value)

            def unset(self, name, *a, **k):
                self._vars.pop(str(name), None)

            def get(self, name, default="", *a, **k):
                return self._vars.get(str(name), default)

            def keys(self, *a, **k):
                return list(self._vars.keys())

            def has_key(self, name, *a, **k):
                return str(name) in self._vars
        return _Environment()

    def fn_build_target(self, args, kwargs):
        return self._make_target(args, kwargs, str(kwargs.get("target_type", "library")))

    def fn_shared_module(self, args, kwargs):
        return self._make_target(args, kwargs, "shared_library")


class NotFound:
    def found(self):
        return False


class Disabler:
    # meson truth: every method call on a disabler answers the disabler
    # itself — chained use inside disabled branches never errors.
    def found(self):
        return False

    def __getattr__(self, item):
        if item.startswith("__"):
            raise AttributeError(item)
        return lambda *a, **k: self


class SubprojectNotFound:
    def get_variable(self, *a):
        return NotFound()

    def found(self):
        return False


class SystemDep:
    """A dependency() that names something outside the tree. Meson truth:
    the name becomes a -l entry at link time when it resolves; clap treats it
    as a system library spelling, which is correct for pkg-config-visible
    libs on the host and honestly wrong (like cmake) when absent."""

    def __init__(self, name, check=True, required=True, version=None, method=None):
        self.name = name
        self.required = required
        self.method = method
        self.version_constraint = None
        if version:
            ver = version[0] if isinstance(version, list) and version else version
            if isinstance(ver, str) and ver:
                # pkg-config wants the operator and the version separated —
                # meson spells '>=10.32' as one token and an unspaced spec is
                # a parse failure, silently answering not-found against a
                # host that satisfies everything.
                self.version_constraint = _re.sub(r"^(>=|<=|=|<|>)(?=[0-9])", r"\1 ", ver.strip())
        self.include_dirs = []
        self.link_libs = []
        self._found_override = None
        # threads is a meson builtin spelling: posix threads exist wherever
        # zig targets linux — pkg-config has no 'threads' pc file.
        if name in ("threads", "thread"):
            self._found_override = True
        # iconv is a meson builtin dependency: on glibc hosts the conversion
        # functions live inside libc itself and no pkg-config file exists
        # anywhere — meson probes for iconv_open in libc first, exactly like
        # its threads handling.
        if name == "iconv":
            self._found_override = True
        # intl is the same glibc builtin class: gettext lives inside libc and
        # meson's own dependency database answers it without a pkg-config file.
        if name == "intl":
            self._found_override = True
        if check:
            self._resolve()

    def _resolve(self):
        import shutil
        if self.method == "config-tool":
            tool = self._config_tool_path()
            if tool is None or not self.found():
                return
            try:
                proc = subprocess.run([tool, "--cflags"], capture_output=True, timeout=15, text=True)
                if proc.returncode == 0:
                    for token in (proc.stdout or "").split():
                        if token.startswith("-I"):
                            self.include_dirs.append(token[2:])
                proc = subprocess.run([tool, "--libs"], capture_output=True, timeout=15, text=True)
                if proc.returncode == 0:
                    for token in (proc.stdout or "").split():
                        if token.startswith("-l"):
                            self.link_libs.append(token[2:])
            except Exception:
                pass
            return
        pkgconfig = shutil.which("pkg-config")
        if pkgconfig is None or not self.found():
            return
        try:
            proc = subprocess.run([pkgconfig, "--cflags", self.name], capture_output=True, timeout=15, text=True)
            if proc.returncode == 0:
                for token in (proc.stdout or "").split():
                    if token.startswith("-I"):
                        self.include_dirs.append(token[2:])
            proc = subprocess.run([pkgconfig, "--libs", self.name], capture_output=True, timeout=15, text=True)
            if proc.returncode == 0:
                for token in (proc.stdout or "").split():
                    if token.startswith("-l"):
                        self.link_libs.append(token[2:])
        except Exception:
            pass

    def type_name(self):
        # meson truth: a dependency answered by pkg-config reports exactly
        # that spelling — gdk-pixbuf branches subproject cascades on it, and
        # a missing method silently answered "not pkgconfig", force-executing
        # the glib wrap on a host whose glib satisfied every constraint.
        return "pkgconfig" if self.found() else "not-found"

    _found_cache = {}

    def _config_tool_path(self):
        import shutil
        return shutil.which("%s-config" % self.name)

    def _config_tool_found(self):
        tool = self._config_tool_path()
        if tool is None:
            return False
        cache_key = ("config-tool", self.name, self.version_constraint)
        if cache_key in SystemDep._found_cache:
            return SystemDep._found_cache[cache_key]
        try:
            proc = subprocess.run([tool, "--version"], capture_output=True, timeout=15, text=True)
            if proc.returncode != 0:
                SystemDep._found_cache[cache_key] = False
                return False
            actual = (proc.stdout or "").strip().split()[0] if proc.stdout.strip() else ""
            ok = True
            if self.version_constraint and actual:
                m = _re.match(r"^(>=|<=|=|<|>)\s*(.+)$", self.version_constraint)
                if m:
                    op, want = m.group(1), m.group(2).strip()
                    def _v(s):
                        return tuple(int(x) for x in _re.findall(r"\d+", s)[:3])
                    have_t, want_t = _v(actual), _v(want)
                    if op == ">=":
                        ok = have_t >= want_t
                    elif op == "<=":
                        ok = have_t <= want_t
                    elif op == ">":
                        ok = have_t > want_t
                    elif op == "<":
                        ok = have_t < want_t
                    elif op == "=":
                        ok = have_t == want_t
            SystemDep._found_cache[cache_key] = ok
            return ok
        except Exception:
            return False

    def found(self):
        if self._found_override is not None:
            return self._found_override
        # probe results are constant for the interpreter's lifetime, and a
        # composition the size of gtk asks the same dependency's existence
        # once per consuming target — thousands of identical pkg-config
        # subprocesses of pure waste. memoize on the probe identity.
        cache_key = (self.name, self.version_constraint)
        if cache_key in SystemDep._found_cache:
            return SystemDep._found_cache[cache_key]
        import shutil
        if self.method == "config-tool":
            return self._config_tool_found()
        pkgconfig = shutil.which("pkg-config")
        if pkgconfig is None:
            return False
        try:
            # meson truth: the version: kwarg is part of the existence answer
            # — pango asking glib-2.0 >= 2.80 against a 2.72 host is a
            # not-found, which is exactly what sends meson into the wrap
            # fallback. pkg-config carries the constraint in the spec itself.
            spec = self.name if not self.version_constraint else "%s %s" % (self.name, self.version_constraint)
            proc = subprocess.run([pkgconfig, "--exists", spec], capture_output=True, timeout=15)
            answer = proc.returncode == 0
            SystemDep._found_cache[cache_key] = answer
            return answer
        except Exception:
            return False

    def partial_dependency(self, *args, **kwargs):
        return self

    def get_variable(self, *args, **kwargs):
        # meson truth: dep.get_variable(pkgconfig: 'x') answers the pc file's
        # variable — trees read datadir/prefix out of their dependencies to
        # compose install paths. default_value is the not-found answer.
        name = kwargs.get("pkgconfig") or (args[0] if args else None)
        default = kwargs.get("default_value", "")
        if not name:
            return default
        # meson truth: a version-rejected dependency answers nothing —
        # pkg-config --variable ignores version constraints, so asking a
        # '>= 1.37'-rejected wayland-protocols still answered the host 1.25
        # pkgdatadir and wayfire generated exactly the protocols the OLD
        # version ships, silently missing everything newer. the not-found
        # answer is the default, never the host variable.
        if not self.found():
            return default
        import shutil
        pkgconfig = shutil.which("pkg-config")
        if pkgconfig is None:
            return default
        try:
            proc = subprocess.run(
                [pkgconfig, "--variable=%s" % name, self.name],
                capture_output=True, timeout=15, text=True)
            if proc.returncode == 0:
                return (proc.stdout or "").strip() or default
        except Exception:
            pass
        return default

    def version(self):
        import shutil
        pkgconfig = shutil.which("pkg-config")
        if pkgconfig is None:
            return ""
        try:
            proc = subprocess.run([pkgconfig, "--modversion", self.name], capture_output=True, timeout=15, text=True)
            return (proc.stdout or "").strip() if proc.returncode == 0 else ""
        except Exception:
            return ""


class _PythonInstallation:
    def __init__(self):
        import sys as _s
        self._path = _s.executable or "python3"

    def __str__(self):
        return self._path

    def path(self):
        return self._path

    def full_path(self):
        return self._path

    def found(self):
        return True

    def find_installation(self, *a, **k):
        return self

    def language_version(self):
        import sys as _s
        return "%d.%d" % (_s.version_info[0], _s.version_info[1])

    def dependency(self, *args, **kwargs):
        # python.dependency() for clap's compile truth carries no include or
        # link surface of its own — extension embedding is out of scope.
        return InternalDep({})


class MkenumsResult(list):
    def get(self, index):
        return self[index]


class CMakeSubprojectOptions:
    """cmake.subproject_options() — collects add_cmake_defines entries. clap
    compiles everything position-independent already, so the defines are
    recorded for honesty but the compile truth does not depend on them."""

    def __init__(self):
        self.defines = {}

    def add_cmake_defines(self, entries):
        if isinstance(entries, dict):
            self.defines.update(entries)


class CMakeSubproject:
    """the object cmake.subproject() hands back — dependency(name) resolves
    against the targets the bridge extracted from the cmake tree."""

    def __init__(self, targets_by_name, sub_dir):
        self._targets = targets_by_name
        self._dir = sub_dir

    def dependency(self, name=None, *args, **kwargs):
        key = str(name) if name is not None else ""
        target = self._targets.get(key)
        if target is None and len(self._targets) == 1:
            target = next(iter(self._targets.values()))
        if target is None:
            return NotFound()
        dep = InternalDep({
            "link_with": [target],
            "include_directories": IncludeDirs([str(self._dir), str(self._dir / "src")]),
        })
        dep.declared_in = str(self._dir)
        return dep

    def target(self, name=None, *args, **kwargs):
        return self._targets.get(str(name) if name is not None else "")

    def found(self):
        return bool(self._targets)

    def type_name(self):
        return "internal"


def _cmake_bridge_extract(interp, sub_dir):
    """run clap's cmake extraction over the subproject tree and convert the
    discovered targets into meson-shaped targets registered in the
    interpreter universe. composition truth: meson's own cmake module
    configures and builds the cmake subproject with real cmake; clap speaks
    both languages natively, so the honest equivalent is interpreting the
    cmake tree with clap's own cmake evaluator and splicing its targets into
    the same manifest the meson tree compiles — wf-json consumes yyjson
    exactly so."""
    from . import cmake_parse
    cmake_file = sub_dir / "CMakeLists.txt"
    if not cmake_file.exists():
        return {}
    try:
        text = cmake_file.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return {}
    try:
        extracted = cmake_parse.parse_cmake_targets(
            text,
            base_dir=str(sub_dir),
            root_dir=str(sub_dir),
        )
    except Exception:
        extracted = []
    targets_by_name = {}
    for entry in extracted or []:
        tname = entry.get("name")
        if not tname:
            continue
        kind_raw = str(entry.get("kind") or "static")
        if kind_raw == "exe":
            kind = "executable"
        elif kind_raw == "shared":
            kind = "shared_library"
        else:
            kind = "static_library"
        sources = []
        for src in entry.get("sources") or []:
            src_text = str(src)
            if not os.path.isabs(src_text):
                candidate = sub_dir / src_text
                if candidate.exists():
                    src_text = str(candidate)
                else:
                    # cmake targets spell sources relative to the file
                    # declaring them; subdirectory spellings resolve through
                    # the tree — keep the subproject-relative honest guess.
                    src_text = str(candidate)
            if src_text.endswith((".c", ".cc", ".cpp", ".cxx")):
                sources.append(src_text)
        if not sources:
            continue
        kwargs = {"include_directories": IncludeDirs([str(sub_dir), str(sub_dir / "src")])}
        target = MesonTarget(tname, kind, sources, kwargs, sub_dir, interp.build_dir_for(sub_dir))
        target.project_args = []
        interp.targets.append(target)
        targets_by_name[tname] = target
    return targets_by_name


class SourceSet:
    """meson sourceset module truth: an unordered container collecting
    sources and dependencies, conditionally through when/if_true pairs.
    qemu's entire build composes through these — util_ss.add(files(...))
    unconditional, add(when: 'CONFIG_X', if_true: ...) against the target
    configuration, and dependencies ride the same container. conditions
    spelled as booleans or dependency objects evaluate eagerly at add time;
    string config keys stay pending until apply(config) resolves them."""

    def __init__(self):
        self._entries = []
        self._pending = []

    def _truthy(self, when):
        if hasattr(when, "found"):
            try:
                return bool(when.found())
            except Exception:
                return False
        return bool(when)

    def _when_parts(self, when):
        # meson sourceset truth: a when condition mixes string config keys
        # with dependency objects, and the dependencies are BOTH conditions
        # and content — collect() answers them into the dependency set of
        # every consumer when the rule passes. qemu spells exactly
        # add(when: [gio, pixman], if_true: ...) in the dbus audio module.
        items = when if isinstance(when, list) else [when]
        keys = [item for item in items if isinstance(item, str)]
        deps = [item for item in items if not isinstance(item, str) and item is not None]
        return keys, deps

    def _when_passes(self, when):
        keys, deps = self._when_parts(when)
        if keys:
            # string keys stay pending for apply(); eager evaluation never
            # reaches this path with them.
            return False
        return all(self._truthy(dep) for dep in deps) if deps else bool(when)

    def add(self, *args, **kwargs):
        when = kwargs.get("when")
        if_true = kwargs.get("if_true")
        if when is not None or if_true is not None:
            if isinstance(when, str) or (isinstance(when, list) and any(isinstance(item, str) for item in when)):
                if if_true is not None:
                    self._pending.append((when, if_true))
                return
            if when is None or self._when_passes(when):
                _, when_deps = self._when_parts(when) if when is not None else ([], [])
                for dep in when_deps:
                    if self._is_dep(dep):
                        self._entries.append(dep)
                for item in _flatten(if_true if isinstance(if_true, list) else [if_true]):
                    self._entries.append(item)
            return
        if len(args) >= 2 and not isinstance(args[0], (list,)):
            first, rest = args[0], args[1:]
            if isinstance(first, str):
                for item in rest:
                    self._pending.append((first, item))
                return
            # meson sourceset truth: positional arguments are unconditional
            # content — add(nettle, files(...)) adds BOTH the dependency and
            # the sources, with any found() gating spelled by the tree itself
            # (qemu guards crypto_ss exactly so). treating the leading dep as
            # a condition dropped it from the entries entirely, and neither
            # nettle nor any crypto lib ever reached a link line.
            if hasattr(first, "found") or isinstance(first, bool):
                if self._truthy(first):
                    self._entries.append(first)
                    for item in _flatten(list(rest)):
                        self._entries.append(item)
                return
        for arg in args:
            for item in _flatten(arg if isinstance(arg, list) else [arg]):
                self._entries.append(item)

    def add_all(self, *others):
        for other in others:
            if isinstance(other, SourceSet):
                self._entries.extend(other._entries)
                self._pending.extend(other._pending)

    def _is_dep(self, item):
        return isinstance(item, (SystemDep, InternalDep)) or hasattr(item, "link_libs") and hasattr(item, "include_dirs")

    def sources(self):
        return [item for item in self._entries if item is not None and not self._is_dep(item)]

    def dependencies(self):
        return [item for item in self._entries if self._is_dep(item)]

    def apply(self, config, **kwargs):
        # resolve pending string-keyed entries against the configuration —
        # cdata carries CONFIG_X symbols as set()/set10 values; a key is on
        # when the value is truthy and not the meson false-ish zero/undef.
        values = getattr(config, "values", None) or (config if isinstance(config, dict) else {})
        applied = SourceSet()
        applied._entries = list(self._entries)
        applied._pending = []
        for key, items in self._pending:
            val = values.get(key)
            if val in (None, False, 0, "0", ""):
                continue
            for item in _flatten(items if isinstance(items, list) else [items]):
                applied._entries.append(item)
        return applied

    def all_sources(self):
        return self.sources()

    def all_dependencies(self):
        return self.dependencies()


class ImportModule:
    def __init__(self, name, interp=None):
        # NOT self.name: fs.name() is a module method — an instance attribute
        # here shadows it and __getattr__ never fires, so fs.name evaluated
        # to the string "fs" and wayland-protocols generated fs-client.h
        # includes for every protocol.
        self._module_name = name
        self._interp = interp

    def subproject_options(self, *args, **kwargs):
        # cmake module only — other modules never spell this.
        return CMakeSubprojectOptions()

    def subproject(self, args=None, kwargs=None, *extra):
        # meson's cmake module: configure the cmake tree inside subprojects/
        # and expose its targets as dependencies. clap speaks cmake natively,
        # so the bridge interprets the tree with clap's own cmake evaluator
        # and splices the discovered targets into this manifest — wf-json's
        # cmake.subproject('yyjson') + sub_proj.dependency('yyjson') chain is
        # the exact shape this serves. called with positional args in the
        # interpreter's method-call convention.
        interp = self._interp
        if interp is None:
            return CMakeSubproject({}, Path("."))
        pos = []
        if isinstance(args, (list, tuple)):
            pos = list(args)
        elif args is not None:
            pos = [args]
        if not pos:
            return CMakeSubproject({}, interp.current_dir)
        name = str(pos[0])
        sub_dir = None
        for probe_root in interp._project_ancestry():
            candidate = probe_root / "subprojects" / name
            if (candidate / "CMakeLists.txt").exists():
                sub_dir = candidate
                break
        if sub_dir is None:
            ensured = interp._ensure_subproject(name)
            if ensured is not None and (ensured / "CMakeLists.txt").exists():
                sub_dir = ensured
        if sub_dir is None:
            return CMakeSubproject({}, interp.current_dir)
        targets = _cmake_bridge_extract(interp, sub_dir)
        return CMakeSubproject(targets, sub_dir)

    def _resolve_gnome_tool(self, interp, name):
        # meson truth: gnome module codegen resolves through the composition
        # first — glib materializes glib-genmarshal/glib-mkenums as python
        # scripts configured from .in files and registers them with
        # meson.override_find_program, so a composition consumer runs the
        # tree's OWN toolchain version, never the host's. the host glib
        # 2.72 output predates prototype emission entirely — every
        # missing-prototypes failure in generated marshal units is exactly
        # the version skew this resolution order exists to avoid.
        overrides = getattr(interp, "_program_overrides", {}) if interp is not None else {}
        if name in overrides and overrides[name] is not None:
            replacement = overrides[name]
            if hasattr(replacement, "path"):
                candidate = replacement.path()
                if Path(candidate).exists():
                    return candidate
            text = str(replacement)
            if Path(text).exists():
                return text
        import shutil
        return shutil.which(name)

    def _genmarshal(self, name, kwargs=None):
        # gnome.genmarshal runs glib-genmarshal twice — once --body
        # for the .c, once --header for the .h — with the tree's prefix and
        # valist flags, exactly meson's gnome module wiring.
        interp = self._interp
        kwargs = kwargs or {}
        if interp is None:
            return MkenumsResult()
        tool = self._resolve_gnome_tool(interp, "glib-genmarshal")
        if tool is None:
            return MkenumsResult()
        sources = kwargs.get("sources", [])
        if not isinstance(sources, list):
            sources = [sources]
        lst = []
        for s in sources:
            path = Path(str(s))
            if not path.is_absolute():
                path = interp.current_dir / str(s)
            if path.exists():
                lst.append(str(path))
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        prefix = kwargs.get("prefix", "") or ""
        extra = []
        if prefix:
            extra += ["--prefix", str(prefix)]
        if kwargs.get("valist_marshallers"):
            extra += ["--valist-marshallers"]
        produced = []
        for mode, out_name in (("--body", f"{name}.c"), ("--header", f"{name}.h")):
            mode_args = list(extra)
            if mode == "--body":
                # meson's gnome.genmarshal passes --prototypes and
                # --include-header for the body: the generated translation
                # unit must declare every marshaller before defining it, or
                # -Wmissing-prototypes (which gtk spells project-wide as an
                # error) fires on every single one. older host genmarshals
                # predate prototype emission entirely — exactly the skew the
                # composition resolution order exists to avoid.
                mode_args += ["--prototypes", "--include-header", f"{name}.h"]
            try:
                proc = subprocess.run(
                    [tool] + mode_args + [mode] + lst,
                    capture_output=True, timeout=120,
                )
                if proc.returncode == 0:
                    (build_dir / out_name).write_bytes(proc.stdout)
                    produced.append(GeneratedFile(out_name, str(interp.current_dir), str(build_dir)))
            except (OSError, subprocess.SubprocessError):
                pass
        return MkenumsResult(produced)

    def _mkenums(self, name, kwargs=None):
        # full mkenums: the tree carries its own glib-mkenums template files
        # (c_template/h_template) — execute glib-mkenums once per output with
        # --template exactly like meson's gnome module does.
        interp = self._interp
        kwargs = kwargs or {}
        if interp is None:
            return MkenumsResult()
        if self._resolve_gnome_tool(interp, "glib-mkenums") is None:
            return MkenumsResult()
        sources = kwargs.get("sources", [])
        if not isinstance(sources, list):
            sources = [sources]
        hdrs = []
        for s in _flatten(sources):
            s_text = stringify(s)
            path = Path(s_text)
            if not path.is_absolute():
                path = interp.current_dir / s_text
            hdrs.append(str(path))
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        produced = []
        # meson truth (modules/gnome.py): the inline template kwargs pass
        # through onto the glib-mkenums command line verbatim as
        # --<name-with-dashes> — libnice composes agent-enum-types from its
        # own fhead/vhead/vprod/vtail exactly so, and a fixed wiring that
        # ignores them generates content nothing in the tree can use.
        passthrough = []
        for key in ("comments", "eprod", "fhead", "fprod", "ftail",
                    "identifier_prefix", "symbol_prefix", "vhead", "vprod", "vtail"):
            value = kwargs.get(key)
            if value:
                passthrough += ["--" + key.replace("_", "-"), stringify(value)]
        if kwargs.get("c_template") is None and kwargs.get("h_template") is None:
            # meson truth: template-less mkenums writes exactly one output
            # named after the positional basename — libnice spells
            # gnome.mkenums('agent-enum-types.c', ...) twice, once per file.
            try:
                mkenums_tool = self._resolve_gnome_tool(interp, "glib-mkenums")
                if mkenums_tool is not None:
                    proc = subprocess.run(
                        [mkenums_tool] + passthrough + hdrs,
                        capture_output=True, timeout=120,
                    )
                    if proc.returncode == 0:
                        (build_dir / str(name)).write_bytes(proc.stdout)
                        produced.append(GeneratedFile(str(name), str(interp.current_dir), str(build_dir)))
            except (OSError, subprocess.SubprocessError):
                pass
            return MkenumsResult(produced)
        for template_key, fallback_name in (("c_template", f"{name}.c"), ("h_template", f"{name}.h")):
            template = kwargs.get(template_key)
            if template is None:
                continue
            # the template is often a configure_file copy — a GeneratedFile
            # whose str() is a python repr, not a path. harfbuzz spells its
            # hb-gobject-enums templates exactly so.
            template_text = stringify(template)
            tpath = Path(template_text)
            if not tpath.is_absolute():
                tpath = interp.current_dir / template_text
            if not tpath.exists():
                continue
            # meson truth verbatim (modules/gnome.py): the output basename
            # derives from the TEMPLATE filename minus its extension, not
            # the target name — gst-devtools spells
            # h_template: 'gst-validate-enum-types.h.template' against target
            # 'gstvalidateenumtypes', the c template's content includes
            # 'gst-validate-enum-types.h', and naming the output after the
            # target leaves the include unresolvable.
            out_name = os.path.splitext(os.path.basename(str(tpath)))[0]
            if not out_name:
                out_name = fallback_name
            try:
                mkenums_tool = self._resolve_gnome_tool(interp, "glib-mkenums")
                if mkenums_tool is None:
                    continue
                # meson truth (modules/gnome.py): mkenums carries the
                # tree's identifier/symbol prefixes onto the glib-mkenums
                # command line — harfbuzz spells identifier_prefix: 'hb_'
                # with symbol_prefix: 'hb_gobject' exactly so, and without
                # them the tool cannot strip the enum prefix: every type
                # define comes out double-substituted garbage
                # (HB_X_T_TYPE_HB_X instead of HB_GOBJECT_TYPE_X).
                prefix_flags = []
                identifier_prefix = kwargs.get("identifier_prefix")
                if identifier_prefix:
                    prefix_flags += ["--identifier-prefix", stringify(identifier_prefix)]
                symbol_prefix = kwargs.get("symbol_prefix")
                if symbol_prefix:
                    prefix_flags += ["--symbol-prefix", stringify(symbol_prefix)]
                proc = subprocess.run(
                    [mkenums_tool, "--template", str(tpath)] + prefix_flags + hdrs,
                    capture_output=True, timeout=120,
                )
                if proc.returncode == 0:
                    (build_dir / out_name).write_bytes(proc.stdout)
                    produced.append(GeneratedFile(out_name, str(interp.current_dir), str(build_dir)))
            except (OSError, subprocess.SubprocessError):
                pass
        return MkenumsResult(produced)

    def _mkenums_simple(self, name, kwargs=None):
        interp = self._interp
        kwargs = kwargs or {}
        if interp is None:
            return MkenumsResult()
        sources = kwargs.get("sources", [])
        if not isinstance(sources, list):
            sources = [sources]
        hdrs = []
        for s in sources:
            path = Path(s)
            if not path.is_absolute():
                path = interp.current_dir / path
            hdrs.append(str(path))
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        decorator = kwargs.get("decorator", "") or ""
        header_prefix = kwargs.get("header_prefix", "") or ""
        body_prefix = kwargs.get("body_prefix", "") or ""
        func_prefix = kwargs.get("function_prefix", "") or ""
        hdr_filename = f"{name}.h"
        body_filename = f"{name}.c"

        # exact glib-mkenums template wiring from meson's gnome module
        fhead_c = ""
        if body_prefix:
            fhead_c += body_prefix + "\n"
        fhead_c += f'#include "{hdr_filename}"\n'
        for h in hdrs:
            try:
                rel = os.path.relpath(h, interp.current_dir)
            except ValueError:
                rel = h
            fhead_c += f'#include "{rel}"\n'
        fhead_c += "\n#define C_ENUM(v) ((gint) v)\n#define C_FLAGS(v) ((guint) v)\n"
        c_cmd = [
            "glib-mkenums",
            "--fhead", fhead_c,
            "--fprod", "\n/* enumerations from \"@basename@\" */\n",
            "--vhead",
            "\nGType\n" + func_prefix + "@enum_name@_get_type (void)\n{\n"
            "    static gsize gtype_id = 0;\n"
            "    static const G@Type@Value values[] = {",
            "--vprod", '        { C_@TYPE@ (@VALUENAME@), "@VALUENAME@", "@valuenick@" },',
            "--vtail",
            "        { 0, NULL, NULL }\n    };\n"
            "    if (g_once_init_enter (&gtype_id)) {\n"
            "        GType new_type = g_@type@_register_static (g_intern_static_string (\"@EnumName@\"), values);\n"
            "        g_once_init_leave (&gtype_id, new_type);\n    }\n"
            "    return (GType) gtype_id;\n}",
        ] + hdrs

        hp = header_prefix
        if hp and not hp.endswith("\n"):
            hp += "\n"
        h_cmd = [
            "glib-mkenums",
            "--fhead", f"#pragma once\n\n#include <glib-object.h>\n{hp}\nG_BEGIN_DECLS\n",
            "--fprod", "\n/* enumerations from \"@basename@\" */\n",
            "--vhead",
            ("\n" if decorator else "") + f"{decorator}\nGType "
            + func_prefix + "@enum_name@_get_type (void);\n"
            "#define @ENUMPREFIX@_TYPE_@ENUMSHORT@ (" + func_prefix + "@enum_name@_get_type())",
            "--ftail", "\nG_END_DECLS\n",
        ] + hdrs

        import shutil
        if not shutil.which("glib-mkenums"):
            return MkenumsResult()
        produced = []
        for cmd, out_name in ((c_cmd, body_filename), (h_cmd, hdr_filename)):
            try:
                proc = subprocess.run(cmd, capture_output=True, timeout=120)
                if proc.returncode == 0:
                    (build_dir / out_name).write_bytes(proc.stdout)
                    produced.append(GeneratedFile(out_name, str(interp.current_dir), str(build_dir)))
            except (OSError, subprocess.SubprocessError):
                pass
        return MkenumsResult(produced)

    def _gnome_compile_resources(self, name, xmls=None, kwargs=None, **kw):
        # meson truth: gnome.compile_resources drives glib-compile-resources
        # over the gresource xml producing <name>.c (and <name>.h) in the
        # build dir — gdk compiles gdkresources.c into libgdk exactly so,
        # and gdk.c includes the generated gdkresources.h.
        interp = self._interp
        if interp is None:
            return []
        merged = dict(kwargs or {})
        merged.update(kw)
        if xmls is None:
            xmls = []
        if not isinstance(xmls, list):
            xmls = [xmls]
        tool = self._resolve_gnome_tool(interp, "glib-compile-resources")
        if not tool:
            return []
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        c_name = "%s.c" % name
        h_name = "%s.h" % name
        c_out = build_dir / c_name
        h_out = build_dir / h_name
        extra = merged.get("extra_args") or []
        if isinstance(extra, str):
            extra = [extra]
        source_dir = merged.get("source_dir")
        xml_paths = []
        for x in xmls:
            text = stringify(x)
            path = Path(text)
            if not path.is_absolute():
                # generated inputs (configure_file outputs) are already
                # absolute through stringify's full_path truth; relative
                # spellings pin to the source dir.
                path = interp.current_dir / text
            xml_paths.append(path)
        for xml_path in xml_paths:
            # meson truth: source_dir accepts a LIST of dirs spelled both as
            # source and build references — gsk passes
            # [meson.current_build_dir(), meson.current_source_dir()] exactly
            # so because the xml references shader files generated into the
            # build mirror beside the static ones. each becomes its own
            # --sourcedir; str() over the list repr-ed it into one garbage
            # path and glib-compile-resources never located anything.
            src_entries = source_dir if isinstance(source_dir, list) else ([source_dir] if source_dir else [])
            if not src_entries:
                src_entries = [xml_path.parent]
            src_dirs = []
            for entry in src_entries:
                candidate = Path(str(entry))
                if not candidate.is_absolute():
                    candidate = interp.current_dir / candidate
                src_dirs.append(candidate)
            sourcedir_argv = []
            for d in src_dirs:
                sourcedir_argv += ["--sourcedir", str(d)]
            # meson truth: c_name rides onto glib-compile-resources as
            # --c-name verbatim — gdk spells c_name: '_gdk' so the generated
            # register function is _gdk_register_resource, the exact symbol
            # gdk.c calls; without the flag the tool derives the name from
            # the target spelling and every consumer link misses the symbol.
            cname_argv = []
            if merged.get("c_name"):
                cname_argv = ["--c-name", str(merged["c_name"])]
            for mode, out in (("--generate-source", c_out), ("--generate-header", h_out)):
                if out.exists():
                    continue
                argv = [str(tool), str(xml_path), "--target", str(out), mode] + cname_argv + sourcedir_argv + [str(a) for a in extra]
                try:
                    proc = subprocess.run(argv, capture_output=True, timeout=120)
                    if proc.returncode != 0:
                        interp.warnings.append(
                            "glib-compile-resources rc=%d: %s" % (proc.returncode, (proc.stderr or b"")[:200])
                        )
                except Exception as exc:
                    interp.warnings.append("glib-compile-resources failed: %s" % exc)
        gen_c = GeneratedFile(c_name, str(interp.current_dir), str(build_dir))
        gen_h = GeneratedFile(h_name, str(interp.current_dir), str(build_dir))
        interp.configure_outputs.append((str(c_out), str(build_dir)))
        return [gen_c, gen_h]

    def _gnome_gdbus_codegen(self, name, *xml_args, kwargs=None):
        # meson truth: gnome.gdbus_codegen drives gdbus-codegen over the xml
        # sources and produces <name>.c/<name>.h in the build dir —
        # wireplumber's reserve-device module spells exactly this form.
        # the xmls ride BOTH channels: gtk master spells them as the
        # sources: kwarg while gtk 4.14 passes them positionally —
        # gnome.gdbus_codegen('gtkdbusgenerated', 'gtkdbusinterfaces.xml').
        interp = self._interp
        kwargs = kwargs or {}
        if interp is None:
            return []
        codegen = self._resolve_gnome_tool(interp, "gdbus-codegen")
        if not codegen:
            return []
        sources = list(xml_args)
        kw_sources = kwargs.get("sources", [])
        if not isinstance(kw_sources, list):
            kw_sources = [kw_sources]
        sources.extend(kw_sources)
        xmls = []
        for s in sources:
            path = Path(str(s))
            if not path.is_absolute():
                path = interp.current_dir / path
            if path.exists():
                xmls.append(str(path))
        if not xmls:
            return []
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        prefix = kwargs.get("interface_prefix", "") or ""
        namespace = kwargs.get("namespace", "") or ""
        argv = [codegen]
        if prefix:
            argv.append("--interface-prefix=" + str(prefix))
        if namespace:
            argv.append("--c-namespace=" + str(namespace))
        argv += ["--generate-c-code", str(build_dir / str(name))]
        argv += xmls
        produced = []
        try:
            proc = subprocess.run(argv, capture_output=True, timeout=120, cwd=str(build_dir))
            if proc.returncode == 0:
                for suffix in (".c", ".h"):
                    out_name = str(name) + suffix
                    if (build_dir / out_name).exists():
                        interp.configure_outputs.append((str(build_dir / out_name), str(build_dir)))
                        produced.append(GeneratedFile(out_name, str(interp.current_dir), str(build_dir)))
        except (OSError, subprocess.SubprocessError):
            pass
        return produced

    def _fs_copyfile(self, source, dest=None, kwargs=None):
        # fs.copyfile copies a source file into the build directory at
        # adoption time — meson arranges the same copy so build-time tools
        # like gdbus-codegen find their modules beside the generated driver.
        interp = self._interp
        if interp is None:
            return None
        dest = dest if dest else str(source)
        src = interp.current_dir / str(source)
        if not src.exists():
            return None
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        out = build_dir / str(dest)
        try:
            out.write_bytes(src.read_bytes())
        except OSError:
            return None
        interp.configure_outputs.append((str(out), str(build_dir)))
        return GeneratedFile(str(dest), str(interp.current_dir), str(build_dir))

    def _wayland_protocols_dir(self):
        # the wayland-protocols XML universe lives in the composition's own
        # subproject when the tree carries it — walk the ancestry exactly
        # like dependency fallback does.
        interp = self._interp

        def _probe_dir(base_dir):
            exact = base_dir / "subprojects" / "wayland-protocols"
            if exact.is_dir():
                return exact
            # meson truth: a wrap materializes under its directory name, not
            # the bare project name — mesa's wrap carries wayland-protocols
            # as subprojects/wayland-protocols-1.50 exactly so, and probing
            # only the literal spelling found no xml universe at all.
            sub = base_dir / "subprojects"
            if sub.is_dir():
                matches = sorted(
                    (entry for entry in sub.iterdir()
                     if entry.is_dir() and entry.name.startswith("wayland-protocols-")),
                    key=lambda entry: entry.name,
                    reverse=True,
                )
                if matches:
                    return matches[0]
            return None

        probe = interp.current_dir
        while True:
            candidate = _probe_dir(probe)
            if candidate is not None:
                return candidate
            if probe == interp.root or probe.parent == probe:
                break
            probe = probe.parent
        return _probe_dir(interp.root)

    def _wayland_find_protocol(self, name, **kwargs):
        state = str(kwargs.get("state", "stable"))
        version = kwargs.get("version")
        base = self._wayland_protocols_dir()
        if base is None:
            return ""
        if state == "stable":
            spelling = "%s-v%s.xml" % (name, version) if version else "%s.xml" % name
            candidate = base / "stable" / str(name) / spelling
            if not candidate.exists() and version:
                # stable xmls spell tablet-v2.xml — the v-prefix form only
                candidate = base / "stable" / str(name) / ("%s-v%s.xml" % (name, version))
        elif state == "staging":
            # meson wayland module truth: staging protocols spell
            # staging/<name>/<name>-v<version>.xml — gtk's gdk backend
            # reaches ext-background-effect and xdg-system-bell exactly so,
            # and the unstable fallback below never matches their spellings.
            spelling = "%s-v%s.xml" % (name, version) if version else "%s.xml" % name
            candidate = base / "staging" / str(name) / spelling
        else:
            spelling = "%s-unstable-v%s.xml" % (name, version) if version else "%s-unstable.xml" % name
            candidate = base / "unstable" / str(name) / spelling
        return str(candidate) if candidate.exists() else ""

    def _wayland_scan_xml(self, proto_file, **kwargs):
        # meson's wayland module scan_xml: wayland-scanner turns the protocol
        # xml into the client-protocol header/code pair, returned [c, h] —
        # gdk's entire wayland backend compiles against these generated
        # spellings (tablet-v2-client-protocol.h and kin).
        interp = self._interp
        proto_text = stringify(proto_file)
        proto_path = Path(proto_text)
        if not proto_path.is_absolute():
            proto_path = interp.current_dir / proto_text
        base = proto_path.stem  # tablet-v2
        build_dir = interp.build_dir_for(interp.current_dir)
        build_dir.mkdir(parents=True, exist_ok=True)
        import shutil as _sh
        scanner = None
        # meson truth: the scanner is the composition's own when the tree
        # overrides it — wayland builds wayland-scanner and consumers scan
        # with exactly that binary, never a host one of the wrong version.
        override = getattr(interp, "_program_overrides", {}).get("wayland-scanner")
        if override:
            scanner = stringify(override)
        if not scanner or not Path(scanner).exists():
            scanner = _sh.which("wayland-scanner")
        h_name = "%s-client-protocol.h" % base
        c_name = "%s-client-protocol.c" % base
        h_out = build_dir / h_name
        c_out = build_dir / c_name
        if scanner and proto_path.exists():
            for mode, out in (("client-header", h_out),):
                if not out.exists():
                    try:
                        proc = subprocess.run([scanner, mode, str(proto_path), str(out)], capture_output=True, timeout=60)
                        if proc.returncode != 0:
                            interp.warnings.append("wayland-scanner %s rc=%d: %s" % (mode, proc.returncode, (proc.stderr or b"")[:200]))
                    except Exception as exc:
                        interp.warnings.append("wayland-scanner failed: %s" % exc)
            if not c_out.exists():
                for code_mode in ("private-code", "code"):
                    try:
                        proc = subprocess.run([scanner, code_mode, str(proto_path), str(c_out)], capture_output=True, timeout=60)
                        if proc.returncode == 0:
                            break
                    except Exception:
                        break
        gen_c = GeneratedFile(c_name, str(interp.current_dir), str(build_dir))
        gen_h = GeneratedFile(h_name, str(interp.current_dir), str(build_dir))
        interp.configure_outputs.append((str(h_out), str(build_dir)))
        return [gen_c, gen_h]

    def _keyval_load(self, *args, **kwargs):
        # meson keyval module: parse a KEY=value make-style file into a
        # dictionary. hybrid configure+meson trees (qemu exactly so) load
        # config-host.mak — the output of their ./configure — before any
        # target truth; a missing file honestly answers an empty dict, which
        # is also what keeps the tree interpretable when adoption has not
        # synthesized the configuration.
        pos = list(args[0]) if args and isinstance(args[0], (list, tuple)) else list(args)
        if not pos:
            return {}
        raw = str(pos[0])
        path = Path(raw)
        if not path.is_absolute() and self._interp is not None:
            path = Path(self._interp.current_dir) / raw
        result = {}
        try:
            for line in path.read_text(errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                result[key.strip()] = value.strip()
        except Exception:
            pass
        return result

    def __getattr__(self, item):
        if self._module_name == "sourceset" and item == "source_set":
            return lambda *a, **k: SourceSet()
        if self._module_name == "python" and item == "find_installation":
            return lambda *a, **k: _PythonInstallation()
            return lambda *a, **k: _PythonInstallation()
        if self._module_name == "gnome" and item == "gdbus_codegen":
            return self._gnome_gdbus_codegen
        if self._module_name == "gnome" and item == "mkenums_simple":
            return self._mkenums_simple
        if self._module_name == "gnome" and item == "mkenums":
            return self._mkenums
        if self._module_name == "gnome" and item == "genmarshal":
            return self._genmarshal
        if self._module_name == "gnome" and item == "compile_resources":
            return self._gnome_compile_resources
        # meson truth: the wayland scanner helpers ship as the unstable-
        # wayland module — mesa imports exactly that spelling, and the
        # wayland-only dispatch answered a noop for every find_protocol /
        # scan_xml call, so no client-protocol header ever materialized.
        if self._module_name in ("wayland", "unstable-wayland") and item == "find_protocol":
            return self._wayland_find_protocol
        if self._module_name in ("wayland", "unstable-wayland") and item == "scan_xml":
            return self._wayland_scan_xml
        if self._module_name == "keyval" and item == "load":
            return self._keyval_load
        if self._module_name == "fs" and item == "copyfile":
            return self._fs_copyfile
        if self._module_name == "fs":
            fs = self._fs_method(item)
            if fs is not None:
                return fs
        def noop(*a, **k):
            return None
        return noop

    def _fs_method(self, item):
        import os as _os

        def _pathof(arg):
            if isinstance(arg, GeneratedFile):
                return arg.path()
            # meson truth: files() returns an array even for one file, and
            # fs methods accept File-or-array uniformly — xkbcommon spells
            # fs.relative_to(files('parser.y'), root) and the scalar path is
            # what every downstream consumer means. a list input applies the
            # method elementwise at the call sites below.
            if isinstance(arg, (list, tuple)):
                if len(arg) == 1:
                    return _pathof(arg[0])
                return [_pathof(a) for a in arg]
            return str(arg)

        if item == "hash":
            def fs_hash(p, algo):
                import hashlib as _hl
                interp = self._interp
                candidate = Path(str(p))
                if not candidate.exists() and interp is not None:
                    candidate = interp.current_dir / str(p)
                try:
                    return _hl.new(str(algo), candidate.read_bytes()).hexdigest()
                except Exception:
                    return ""
            return fs_hash
        if item == "name":
            return lambda p: _os.path.basename(_pathof(p))
        if item == "parent":
            return lambda p: str(Path(_pathof(p)).parent)
        if item == "stem":
            return lambda p: _os.path.splitext(_os.path.basename(_pathof(p)))[0]
        if item == "suffix":
            return lambda p: _os.path.splitext(_pathof(p))[1].lstrip(".")
        if item == "replace_suffix":
            def replace_suffix(p, new):
                base = _pathof(p)
                root_ext, _dot, _ext = base.rpartition(".")
                stem = root_ext if root_ext else base
                # meson truth: an empty replacement strips the suffix whole —
                # gtk's shader codegen spells fs.replace_suffix(shader, '') +
                # 'op.c' expecting 'gskgpucompositeop.c', and a trailing dot
                # here corrupts every generated filename away from the
                # include spelling inside the generated source.
                replacement = str(new).lstrip(".")
                if not replacement:
                    return stem
                return stem + "." + replacement
            return replace_suffix
        if item == "relative_to":
            def relative_to(p, base):
                try:
                    return str(Path(_pathof(p)).resolve().relative_to(Path(str(base)).resolve()))
                except Exception:
                    return _pathof(p)
            return relative_to
        if item == "exists":
            interp = self._interp
            def exists(p):
                candidate = Path(str(p))
                if candidate.exists():
                    return True
                if interp is not None and (interp.current_dir / str(p)).exists():
                    return True
                return interp is not None and (interp.root / str(p)).exists()
            return exists
        if item == "is_file" or item == "is_dir" or item == "size":
            # meson truth: fs paths resolve against the source dir of the
            # meson.build spelling them — never the process cwd. the bare
            # Path().is_file() form answered false for every relative
            # protocol path in wayland-protocols, firing 64 phantom
            # error()s and silently skipping every README/EXISTENCE gate
            # in every meson tree evaluated from anywhere but its root.
            interp = self._interp
            def resolve_relative(p):
                candidate = Path(str(p))
                if candidate.is_absolute() or candidate.exists():
                    return candidate
                if interp is not None:
                    if (interp.current_dir / str(p)).exists():
                        return interp.current_dir / str(p)
                    return interp.root / str(p)
                return candidate
            if item == "is_file":
                return lambda p: resolve_relative(p).is_file()
            if item == "is_dir":
                return lambda p: resolve_relative(p).is_dir()
            def size(p):
                try:
                    return resolve_relative(p).stat().st_size
                except Exception:
                    return -1
            return size
        if item == "hash":
            def hash_file(p, algo):
                import hashlib
                try:
                    data = Path(str(p)).read_bytes()
                    return hashlib.new(str(algo), data).hexdigest()
                except Exception:
                    return ""
            return hash_file
        if item == "is_samepath":
            def is_samepath(a, b):
                try:
                    return _os.path.samefile(str(a), str(b))
                except Exception:
                    return str(a) == str(b)
            return is_samepath
        return None


def _truthy(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value not in ("", "false")
    if isinstance(value, list):
        return len(value) > 0
    return value is not None


def _normalize(value):
    return value


def _flatten(items):
    # meson truth: scalar-or-list kwargs are spelled interchangeably —
    # cc.has_header('x.h', args: '-I/foo') is a single argument, and a bare
    # string iterated as a sequence explodes into characters.
    if isinstance(items, str):
        return [items]
    out = []
    for item in items:
        if isinstance(item, str):
            out.append(item)
        elif isinstance(item, (list, tuple)):
            out.extend(_flatten(item))
        else:
            out.append(item)
    return out


def _string_method(text, name, args):
    # feature-option truth: a feature value is a string in the interpreter
    # but answers the tri-state protocol — auto is neither enabled nor
    # disabled yet allowed; enabled/disabled answer themselves and forbid
    # the other. fontations spelled `value: 'disabled'` and .enabled()
    # falling through truthy pulled a rust-only target into a C-only build.
    if text in ("enabled", "disabled", "auto"):
        if name == "enabled":
            return text == "enabled"
        if name == "disabled":
            return text == "disabled"
        if name == "allowed":
            return text != "disabled"
        if name == "require":
            return text
    if name == "format":
        return meson_format(text, args)
    if name == "to_upper":
        return text.upper()
    if name == "to_lower":
        return text.lower()
    if name == "underscorify":
        return _re.sub(r"[^A-Za-z0-9]", "_", text)
    if name == "split":
        sep = args[0] if args else None
        return text.split(sep) if sep else text.split()
    if name == "startswith":
        return text.startswith(args[0]) if args else False
    if name == "endswith":
        return text.endswith(args[0]) if args else False
    if name == "contains":
        return args[0] in text if args else False
    if name == "to_int":
        try:
            return int(text)
        except ValueError:
            return 0
    if name == "replace":
        if len(args) >= 2:
            return text.replace(str(args[0]), str(args[1]))
        return text
    if name == "strip":
        return text.strip()
    if name == "substring":
        start = int(args[0]) if args else 0
        end = int(args[1]) if len(args) > 1 else None
        return text[start:end]
    if name == "length":
        return len(text)
    if name == "join":
        return text.join(stringify(a) for a in args[0]) if args else text
    if name == "version_compare":
        cmp_with = str(args[0]) if args else ""
        def as_key(v):
            return [int(p) if p.isdigit() else 0 for p in _re.split(r"[.\-]", v)]
        mine, theirs = as_key(text), as_key(cmp_with.lstrip("<>=!").strip())
        length = max(len(mine), len(theirs))
        mine += [0] * (length - len(mine))
        theirs += [0] * (length - len(theirs))
        if cmp_with.startswith(">="):
            return mine >= theirs
        if cmp_with.startswith("<="):
            return mine <= theirs
        if cmp_with.startswith(">"):
            return mine > theirs
        if cmp_with.startswith("<"):
            return mine < theirs
        if cmp_with.startswith("!="):
            return mine != theirs
        return mine == theirs
    return text


def _substitute_at_vars(content, values, interp):
    def repl(match):
        key = match.group(1)
        if key in values:
            return stringify(values[key])
        if key in interp.variables:
            return stringify(interp.variables[key])
        return match.group(0)
    return _re.sub(r"@([A-Za-z0-9_]+)@", repl, content)


def _apply_cmakedefine(content, values, interp):
    # meson truth: format 'cmake@'/'cmake' processes cmake-style templates —
    # '#cmakedefine KEY rest' becomes '#define KEY rest' when the value is
    # truthy and '/* #undef KEY */' otherwise; '#cmakedefine01 KEY' becomes
    # '#define KEY 1' or '#define KEY 0'. libtiff materializes tiffconf.h
    # this way and a raw copy leaves literal directives the compiler rejects.
    lines = content.split("\n")
    out = []
    for line in lines:
        m = _re.match(r"^#cmakedefine01\s+([A-Za-z0-9_]+)\s*$", line)
        if m:
            key = m.group(1)
            value = values.get(key, interp.variables.get(key))
            truthy = value not in (False, None, 0, "", "0", "OFF", "off", "FALSE", "false", "NOTFOUND")
            out.append("#define %s %d" % (key, 1 if truthy else 0))
            continue
        m = _re.match(r"^#cmakedefine\s+([A-Za-z0-9_]+)\s*(.*)$", line)
        if m:
            key, rest = m.group(1), m.group(2)
            value = values.get(key, interp.variables.get(key))
            truthy = value not in (False, None, 0, "", "0", "OFF", "off", "FALSE", "false", "NOTFOUND")
            if truthy:
                rest = rest.strip()
                if rest:
                    out.append("#define %s %s" % (key, rest))
                elif value is not True and not isinstance(value, bool):
                    out.append("#define %s %s" % (key, stringify(value)))
                else:
                    out.append("#define %s" % key)
            else:
                out.append("/* #undef %s */" % key)
            continue
        out.append(line)
    return "\n".join(out)


def _substitute_dollar_vars(content, values, interp):
    def repl(match):
        key = match.group(1)
        if key in values:
            return stringify(values[key])
        if key in interp.variables:
            return stringify(interp.variables[key])
        return match.group(0)
    return _re.sub(r"\$\{([A-Za-z0-9_]+)\}", repl, content)


def _apply_mesondefine(content, values):
    lines = content.split("\n")
    out = []
    for line in lines:
        m = _re.match(r"^#mesondefine\s+([A-Za-z0-9_]+)\s*$", line)
        if m:
            key = m.group(1)
            if key in values and not (values[key] is None or (isinstance(values[key], bool) and values[key] is False)):
                # meson truth: a NUMBER conf value always defines — including
                # zero. wayfire conf_data.set('WF_HAS_XWAYLAND', 0) must write
                # '#define WF_HAS_XWAYLAND 0', and python's 0 == False made
                # the membership test convict the integer as boolean-false,
                # writing #undef and leaving the identifier undeclared in
                # every plugin compile.
                value = values[key]
                if value is True:
                    out.append("#define %s" % key)
                else:
                    out.append("#define %s %s" % (key, stringify(value)))
            else:
                out.append("#undef %s" % key)
            continue
        out.append(line)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# extraction mapping: meson targets -> clap target dicts
# ---------------------------------------------------------------------------

_SOURCE_SUFFIXES = (".c", ".cc", ".cpp", ".cxx", ".c++", ".s", ".S", ".asm", ".m", ".mm")


def extract_targets(interp: Interpreter):
    """Map interpreted meson targets into clap-shaped target dicts."""
    results = []
    root = interp.root.resolve()
    configure_rel_cache = {}
    # meson permits a library and an executable to share a name (libdav1d.so
    # and dav1d never collide on disk); the clap manifest keys targets by
    # name, so the executable yields with a -cli suffix like distros spell it.
    # meson truth: link_whole embeds the whole-linked static libraries'
    # objects inside the consumer — gtk spells shared_library('gtk-4') with
    # no sources of its own, composing libgtk-4.so entirely out of
    # link_whole: [libgtk_static, libgtk_css, libgtk_svg, libgdk, libgsk].
    # clap's manifest has no object-reuse channel, so the honest spelling is
    # source splicing: the consumer compiles the units itself, and the
    # object cache makes the second compile of the same units a hit. walk
    # chains recursively (a whole-linked target may itself link_whole) with
    # a cycle guard.
    def _splice_link_whole(target, depth=0):
        if depth > 4:
            return
        raw_whole = target.kwargs.get("link_whole")
        whole = list(_flatten(raw_whole if isinstance(raw_whole, (list, tuple)) else ([raw_whole] if raw_whole is not None else [])))
        # meson truth: declare_dependency(link_whole: x) propagates the
        # whole-archive embedding through the dependency itself — wayfire
        # spells libwayfire = declare_dependency(link_whole: libwayfire_sta)
        # and executable('wayfire') consumes only the dependency, so the
        # kwarg channel is empty while the whole-archive truth lives inside
        # the InternalDep. without walking it the wayfire binary compiles
        # main.cpp alone and every wf:: symbol is undefined at link.
        dep_val = target.kwargs.get("dependencies")
        if dep_val is not None:
            for dep_entry in _flatten(dep_val if isinstance(dep_val, list) else [dep_val]):
                if isinstance(dep_entry, InternalDep):
                    dep_whole = dep_entry.kwargs.get("link_whole")
                    if dep_whole:
                        whole.extend(_flatten(dep_whole if isinstance(dep_whole, list) else [dep_whole]))
        if not whole:
            return
        for entry in _flatten(whole if isinstance(whole, list) else [whole]):
            if not isinstance(entry, MesonTarget):
                continue
            if entry.kind == "static_library":
                # meson truth: a whole-linked static library contributes its
                # OBJECTS, compiled inside the donor with the donor's own
                # flags — never recompiled units inside the consumer. x264's
                # depth libraries compile the same sources twice with
                # different -DBIT_DEPTH exactly so; a source splice both
                # loses the donor's compile truth and collides the duplicate
                # units onto one object. the donor's archive links whole at
                # the consumer's final link — the emission resolves the
                # archive path. include/flag-carry machinery below exists for
                # the legacy splice of non-static entries only.
                whole_static = target.kwargs.setdefault("_whole_static_donors", [])
                if entry not in whole_static:
                    whole_static.append(entry)
                # meson truth: link edges propagate transitively through
                # static libraries — liba spelling link_with: libb means every
                # final link embedding liba also links libb. the archive
                # channel carries liba's objects whole; libb joins the
                # consumer's link_with closure exactly as meson carries it.
                donor_lw2 = entry.kwargs.get("link_with")
                if donor_lw2 is not None:
                    consumer_lw2 = target.kwargs.setdefault("link_with", [])
                    if not isinstance(consumer_lw2, list):
                        consumer_lw2 = [consumer_lw2]
                        target.kwargs["link_with"] = consumer_lw2
                    for lw_entry2 in _flatten(donor_lw2 if isinstance(donor_lw2, list) else [donor_lw2]):
                        if isinstance(lw_entry2, MesonTarget) and lw_entry2.kind == "static_library":
                            if lw_entry2 not in consumer_lw2 and lw_entry2 is not target:
                                consumer_lw2.append(lw_entry2)
                # nested whole-edges propagate transitively: archives never
                # embed archives, so the donor's own whole donors join the
                # consumer's final link exactly as meson carries them.
                _splice_link_whole(entry, depth + 1)
                nested_donors = entry.kwargs.get("_whole_static_donors") or []
                for nested_name in nested_donors:
                    if nested_name not in whole_static:
                        whole_static.append(nested_name)
                continue
            for src in entry.sources:
                # path-provenance truth: the whole-linked target spells its
                # sources relative to ITS OWN source dir, and the consumer
                # resolves against its own — 'gpu/gskgpuprint.c' is real
                # under gsk/ and nonexistent under the consumer's root. pin
                # every plain spelling to its root-relative truth at splice
                # time or the units silently never compile and the shared
                # object misses the symbols with no diagnostic anywhere.
                if isinstance(src, str) and not os.path.isabs(src):
                    candidate = entry.source_dir / src
                    if candidate.exists():
                        try:
                            src = candidate.resolve().relative_to(root).as_posix()
                        except ValueError:
                            src = str(candidate)
                if src not in target.sources:
                    target.sources.append(src)
                # meson compile truth: the whole-linked units compile inside
                # the DONOR static target with the donor's own flags — never
                # the consumer's. the splice moves the compile into the
                # consumer, and the per-file channel carries the donor's
                # compile surface onto exactly those units: the donor's
                # c_args verbatim, plus -Wno-error when the donor project
                # never opted into -Werror — pango spells project-wide
                # -Werror=vla and sysprof-capture's units (written against
                # sysprof's own flag surface) use variable-length arrays
                # deliberately, so the consumer's promoted warnings must
                # demote back for exactly the spliced units.
                per_file = getattr(interp, "_splice_per_file", None)
                if per_file is None:
                    per_file = interp._splice_per_file = {}
                payload = []
                donor_cargs = entry.kwargs.get("c_args")
                if donor_cargs is not None:
                    for ca in _flatten(donor_cargs if isinstance(donor_cargs, list) else [donor_cargs]):
                        if isinstance(ca, str) and ca.startswith("-"):
                            payload.append(ca)
                # clang diagnostic truth: a blanket -Wno-error does NOT
                # demote warnings a specific -Werror=vla promoted — only
                # -Wno-error=vla exactly does. the consumer's spellings
                # drive the neutralizer set: every -Werror=x the consumer
                # carries that the donor never opted into demotes back for
                # the spliced units, because real meson compiles them with
                # the donor's surface where the promotion never existed.
                donor_project_args = getattr(entry, "project_args", None) or []
                donor_cargs_list = [str(a) for a in donor_project_args]
                consumer_args = list(getattr(target, "project_args", None) or [])
                consumer_cargs = target.kwargs.get("c_args")
                if consumer_cargs is not None:
                    consumer_args.extend(str(a) for a in _flatten(consumer_cargs if isinstance(consumer_cargs, list) else [consumer_cargs]))
                donor_werror = {str(a) for a in donor_project_args if str(a).startswith("-Werror")}
                donor_werror |= {a for a in donor_cargs_list if a.startswith("-Werror")}
                for ca in consumer_args:
                    ca_text = str(ca)
                    if not ca_text.startswith("-Werror"):
                        continue
                    if ca_text in donor_werror:
                        continue
                    if ca_text == "-Werror":
                        neutralizer = "-Wno-error"
                    else:
                        neutralizer = "-Wno-error=" + ca_text.split("=", 1)[1] if "=" in ca_text else "-Wno-error"
                    if neutralizer not in payload:
                        payload.append(neutralizer)
                if payload and isinstance(src, str):
                    key = src
                    existing = per_file.get(key)
                    if existing is None:
                        per_file[key] = list(payload)
                    else:
                        for flag in payload:
                            if flag not in existing:
                                existing.append(flag)
            # compile-truth consequence of splicing: the consumer compiles
            # the whole-linked units, so it must offer the includes the
            # units were written against. meson proper compiles them inside
            # the static target with exactly that target's flags; the splice
            # has no per-unit flag channel, and the honest superset is the
            # union of include ancestry — gsk's shader-generated units
            # include gskgpu*private.h out of gsk/gpu, which only
            # include_directories('gpu') on libgsk ever provides.
            whole_inc = entry.kwargs.get("include_directories")
            consumer_inc = target.kwargs.setdefault("include_directories", [])
            if not isinstance(consumer_inc, list):
                consumer_inc = [consumer_inc]
                target.kwargs["include_directories"] = consumer_inc
            if whole_inc:
                for inc_entry in _flatten(whole_inc if isinstance(whole_inc, list) else [whole_inc]):
                    if inc_entry not in consumer_inc:
                        consumer_inc.append(inc_entry)
            # meson truth: the whole-linked units compile inside the static
            # target with that target's full compile surface — which includes
            # the include dirs its DEPENDENCIES carry, not only its own
            # include_directories kwarg. gdk spells gdktiff.c against
            # tiffio.h which only libtiff4_dep's declared include provides;
            # splicing the unit into gtk-4 without the donor's dependency
            # include surface loses exactly those headers. walk the donor's
            # dependency closure and carry every InternalDep include,
            # string entries pinned to their declaring dir as ever.
            seen_deps = set()
            dep_worklist = []
            for key in ("dependencies", "link_with"):
                val = entry.kwargs.get(key)
                if val is not None:
                    dep_worklist.extend(_flatten(val if isinstance(val, list) else [val]))
            while dep_worklist:
                dep_item = dep_worklist.pop(0)
                if id(dep_item) in seen_deps:
                    continue
                seen_deps.add(id(dep_item))
                if not isinstance(dep_item, InternalDep):
                    continue
                nested = dep_item.kwargs.get("dependencies")
                if nested is not None:
                    dep_worklist.extend(_flatten(nested if isinstance(nested, list) else [nested]))
                dep_inc_kw = dep_item.kwargs.get("include_directories")
                if dep_inc_kw is None:
                    continue
                carried = []
                for sub in _flatten(dep_inc_kw if isinstance(dep_inc_kw, list) else [dep_inc_kw]):
                    if isinstance(sub, IncludeDirs):
                        carried.extend(sub.paths)
                    elif isinstance(sub, str):
                        declared = getattr(dep_item, "declared_in", None)
                        if declared is not None and not os.path.isabs(sub):
                            carried.append(str((Path(declared) / sub).resolve()))
                        else:
                            carried.append(sub)
                if carried:
                    dep_incdirs = IncludeDirs(carried)
                    if dep_incdirs not in consumer_inc:
                        consumer_inc.append(dep_incdirs)
            # meson compile-line truth: every target implicitly compiles
            # with its own source dir on the include path — gtkcssenumtypes.c
            # spells <gtkcss.h> in angle brackets resolved exactly through
            # gtk/css being libgtk_css's own dir. the splice moves the unit
            # into the consumer, so the static target's implicit dir must
            # travel with it.
            try:
                own_paths = [str(entry.source_dir.resolve())]
                mirror = interp.build_dir_for(entry.source_dir)
                if mirror is not None:
                    own_paths.append(str(mirror))
                entry_own = IncludeDirs(own_paths)
                if entry_own not in consumer_inc:
                    consumer_inc.append(entry_own)
            except Exception:
                pass
            # meson truth: link edges propagate transitively through static
            # libraries — libgsk spells link_with: [libgdk, libgsk_f16c] and
            # every final link that involves libgsk's objects also links
            # libgsk_f16c.a. the splice replaces the donor's archive with
            # compiled-in units, so the donor's static link edges must move
            # onto the consumer verbatim or the objects that only exist in
            # the dependency archive (fp16i.o carrying float_to_half4_f16c)
            # never reach the link line.
            donor_lw = entry.kwargs.get("link_with")
            if donor_lw is not None:
                consumer_lw = target.kwargs.setdefault("link_with", [])
                if not isinstance(consumer_lw, list):
                    consumer_lw = [consumer_lw]
                    target.kwargs["link_with"] = consumer_lw
                for lw_entry in _flatten(donor_lw if isinstance(donor_lw, list) else [donor_lw]):
                    if isinstance(lw_entry, MesonTarget) and lw_entry.kind == "static_library":
                        if lw_entry not in consumer_lw and lw_entry is not target:
                            consumer_lw.append(lw_entry)
            _splice_link_whole(entry, depth + 1)

    for target in interp.targets:
        _splice_link_whole(target)

    name_kinds = {}
    for target in interp.targets:
        name_kinds.setdefault(target.name, set()).add(target.kind)
    for target in interp.targets:
        kinds = name_kinds.get(target.name) or set()
        if len(kinds) > 1 and target.kind == "executable":
            target.name = target.name + "-cli"
    # same-kind duplicates across subdirs (fuzz/keymap vs test/keymap) get a
    # positional suffix — the manifest keys targets by name and upstream
    # output paths never collide since the dirs differ.
    seen_names = {}
    for target in interp.targets:
        if target.name in seen_names:
            anchor = seen_names[target.name]
            anchor[0] += 1
            target.name = "%s-%d" % (target.name, anchor[0])
        else:
            seen_names[target.name] = [1]
        # artifact-level collisions: clap normalizes the lib prefix, so
        # library('parser') and library('libparser') both map onto libparser —
        # in meson the second is liblibparser and nothing collides. rename the
        # later one positionally, same truth as the same-name path above.
        kind_key = "lib" if target.kind in ("library", "both_libraries", "shared_library", "static_library") else "bin"
        if kind_key == "lib":
            art = target.name if target.name.startswith("lib") else "lib" + target.name
            key = (kind_key, art)
            if key in seen_names:
                anchor = seen_names[key]
                anchor[0] += 1
                target.name = "%s-art%d" % (target.name, anchor[0])
            else:
                seen_names[key] = [1]
    # renaming is a complete first pass: whole-archive donor references are
    # name strings captured at interpretation time, and emission reads them
    # against the final namespace — gtk's nested copy inside gstreamer-full
    # renames to gtk-4-2/gtk_css-2/..., and a donor renamed only when its own
    # emission turn arrived left the consumer's whole-archive paths pointing
    # at the ROOT tree's artifacts: the nested libgtk-4-2.so linked nearly
    # empty and every gst-gtk consumer cascaded behind it.
    for target in interp.targets:
        sources = []
        missing = []
        gen_inc = []
        generated_objects = []
        for item in _flatten(target.sources):
            if isinstance(item, GeneratedFile):
                try:
                    # meson truth: the generated include surface is where the
                    # file materially lives, not the declared build directory —
                    # qemu's qapi outputs land in qapi/qapi/ through the
                    # generator's own -o spelling and every consumer compiles
                    # against the nested directory exactly so.
                    gen_home = Path(item.path()).parent.resolve()
                    gen_rel = gen_home.relative_to(root).as_posix()
                    if gen_rel not in gen_inc and gen_rel != ".":
                        gen_inc.append(gen_rel)
                except ValueError:
                    pass
                # meson truth: generated .c/.cpp outputs compile as units,
                # and generator-produced .o objects are LINK inputs — dav1d
                # assembles its x86 asm through nasm_gen.process() exactly
                # so, and the objects carry every simd symbol the library
                # is missing without them.
                if str(item.output_name).endswith(_SOURCE_SUFFIXES):
                    out_path = Path(item.build_dir) / str(item.output_name)
                    if not out_path.exists():
                        # codegen tools writing into a self-made subdirectory
                        # (qapi-gen -o qapi inside the qapi build dir exactly
                        # so) materialize the output one level deeper than the
                        # declared name — meson wires the declared graph, the
                        # file is wherever the tool put it inside the target's
                        # build tree. bounded recursive probe, memoized per
                        # directory since a gtk-scale composition otherwise
                        # pays the walk per consumer.
                        probe_cache = getattr(interp, "_gen_probe_cache", None)
                        if probe_cache is None:
                            probe_cache = interp._gen_probe_cache = {}
                        cache_key = (str(item.build_dir), str(item.output_name))
                        if cache_key in probe_cache:
                            found = probe_cache[cache_key]
                        else:
                            found = None
                            base = os.path.basename(str(item.output_name))
                            try:
                                for dirpath, _dirs, files_here in os.walk(str(item.build_dir)):
                                    if base in files_here:
                                        found = Path(dirpath) / base
                                        break
                            except Exception:
                                found = None
                            probe_cache[cache_key] = found
                        if found is not None:
                            out_path = found
                    if out_path.exists():
                        try:
                            rel = out_path.resolve().relative_to(root).as_posix()
                        except ValueError:
                            rel = str(out_path)
                        sources.append(rel)
                elif str(item.output_name).endswith((".o", ".obj")):
                    obj_path = Path(item.build_dir) / str(item.output_name)
                    if obj_path.exists():
                        generated_objects.append(str(obj_path.resolve()))
                continue
            if isinstance(item, MesonTarget):
                continue
            text = str(item)
            if not text.endswith(_SOURCE_SUFFIXES):
                continue
            candidate = (target.source_dir / text)
            if not candidate.exists():
                alt = root / text
                if alt.exists():
                    candidate = alt
                else:
                    missing.append(text)
                    continue
            try:
                rel = candidate.resolve().relative_to(root).as_posix()
            except ValueError:
                continue
            sources.append(rel)
        # meson truth: nasm_args is the per-target assembler flag surface —
        # x264 compiles the same sad-a.asm translation unit twice with
        # -DBIT_DEPTH=8 / -DBIT_DEPTH=10 into two distinct static libs, and
        # the flags must land on exactly the .asm units: leaking the defines
        # into the target's C units would be compile-truth fallout, so the
        # per-file channel carries them scoped to assembler sources only.
        nasm_args = target.kwargs.get("nasm_args")
        if nasm_args is not None:
            nasm_flags = [
                str(a) for a in _flatten(nasm_args if isinstance(nasm_args, list) else [nasm_args])
                if isinstance(a, str) and a.startswith("-")
            ]
            if nasm_flags and sources and all(str(s).lower().endswith(".asm") for s in sources):
                # a pure-assembler target has no C units to leak defines
                # into — x264's depth-specialized libraries compile nothing
                # but sad-a.asm exactly so, and target-level flags are the
                # honest spelling: each target carries its own BIT_DEPTH
                # with no per-file channel involvement at all.
                existing_cargs = target.kwargs.get("c_args")
                merged = list(_flatten(existing_cargs if isinstance(existing_cargs, list) else [existing_cargs])) if existing_cargs is not None else []
                for flag in nasm_flags:
                    if flag not in merged:
                        merged.append(flag)
                target.kwargs["c_args"] = merged
                nasm_flags = []
            if nasm_flags:
                per_file = getattr(interp, "_splice_per_file", None)
                if per_file is None:
                    per_file = interp._splice_per_file = {}
                conflicts = getattr(interp, "_nasm_per_file_conflicts", None)
                if conflicts is None:
                    conflicts = interp._nasm_per_file_conflicts = set()
                for src in sources:
                    if not str(src).lower().endswith(".asm"):
                        continue
                    if src in conflicts:
                        continue
                    existing = per_file.get(src)
                    if existing is None:
                        per_file[src] = list(nasm_flags)
                    elif sorted(existing) == sorted(nasm_flags):
                        continue
                    else:
                        # x264 compiles the same translation unit into two
                        # depth-specialized static libraries with different
                        # -DBIT_DEPTH surfaces — a project-wide per-file
                        # channel cannot express per-(target, source) truth,
                        # and union-merging would define both depths at once.
                        # drop the entry honestly rather than emit a compile
                        # line meson never produces; target-scoped per-file
                        # is the deferred whole-archive rearchitecture.
                        del per_file[src]
                        conflicts.add(src)
        includes = list(gen_inc)
        inc_kw = target.kwargs.get("include_directories")
        raw_inc = []
        if inc_kw is not None:
            for entry in _flatten(inc_kw if isinstance(inc_kw, list) else [inc_kw]):
                if isinstance(entry, IncludeDirs):
                    raw_inc.extend(entry.paths)
                elif isinstance(entry, str):
                    raw_inc.append(entry)
        for path in raw_inc:
            if os.path.isabs(path):
                try:
                    includes.append(Path(path).resolve().relative_to(root).as_posix())
                except ValueError:
                    continue
            else:
                # meson truth: a bare string inside include_directories pins
                # to the directory of the meson.build spelling it — flac
                # mixes [main_inc, 'include'] in src/libFLAC exactly so, and
                # 'include' means src/libFLAC/include. leaving the spelling
                # relative let emission resolve it against the composition
                # ROOT, where nothing exists — every quoted "private/*.h"
                # include died across the FLAC library.
                candidate = target.source_dir / path
                if candidate.exists():
                    try:
                        includes.append(candidate.resolve().relative_to(root).as_posix())
                        continue
                    except ValueError:
                        pass
                includes.append(path)
        # generated outputs live under the build dir for this target's dir
        build_dir = interp.build_dir_for(target.source_dir)
        try:
            build_rel = build_dir.resolve().relative_to(root).as_posix()
        except ValueError:
            build_rel = str(build_dir)
        c_args = []
        for key in ("c_args", "objc_args"):
            value = target.kwargs.get(key)
            if value:
                # None atoms are evaluation gaps, never compile truth —
                # stringifying one yields a literal 'None' token sitting in
                # the middle of the compile line where zig reads it as an
                # input file (vpx's googletest harness spelled exactly one).
                c_args.extend(stringify(a) for a in _flatten(value if isinstance(value, list) else [value]) if a is not None)
        # meson truth: cpp_args is the C++ compile surface only — libweston
        # spells cpp_args: '-std=c++17' on a target of eighty C units and
        # zero C++ ones exactly so, and a compile line carrying it into the
        # C units dies on the first file: clang refuses -std=c++17 in C
        # mode outright. pure-C++ targets fold the flags into the shared
        # line; mixed targets scope them onto exactly the C++ units through
        # the per-file channel.
        cpp_value = target.kwargs.get("cpp_args")
        if cpp_value:
            cpp_args_list = [stringify(a) for a in _flatten(cpp_value if isinstance(cpp_value, list) else [cpp_value]) if a is not None]
            cpp_suffixes = (".cpp", ".cc", ".cxx", ".c++", ".mm")
            cpp_units = [s for s in sources if str(s).lower().endswith(cpp_suffixes)]
            if cpp_args_list and cpp_units and len(cpp_units) == len(sources):
                c_args.extend(cpp_args_list)
            elif cpp_args_list and cpp_units:
                per_file = getattr(interp, "_splice_per_file", None)
                if per_file is None:
                    per_file = interp._splice_per_file = {}
                for src in cpp_units:
                    existing = per_file.get(src)
                    if existing is None:
                        per_file[src] = list(cpp_args_list)
                    else:
                        for flag in cpp_args_list:
                            if flag not in existing:
                                existing.append(flag)
        defines = []
        flags = []
        for arg in c_args:
            if arg.startswith("-D"):
                defines.append(arg[2:])
            else:
                flags.append(arg)
        link_names = []
        dep_inc = []
        system_inc = []
        link_libs = []
        dep_link_files = []
        for key in ("link_with", "dependencies"):
            value = target.kwargs.get(key)
            if not value:
                continue
            # meson dependency truth: a declare_dependency carries its own
            # dependencies: closure — pipewire_dep chains spa_dep, and every
            # consumer of the outer dep compiles with the inner one's include
            # surface. walk the closure breadth-first instead of the flat list.
            overrides = getattr(interp, "_dep_overrides", {})

            # circularity guard: the substitution must never fire for the
            # very name whose override object contains the probe — qemu's
            # glib declare_dependency wraps the pkg-config probe for
            # glib-2.0 and then overrides glib-2.0 with itself; substituting
            # the inner probe back into the wrapping dep collapses the
            # closure into a self-loop and the real pkg-config include
            # surface never reaches any consumer. other names inside the
            # closure substitute normally: glib depending on a pcre2 the
            # tree overrides must still ride the pcre2 override.
            override_names_by_id = {}
            for _oname, _odep in overrides.items():
                if _odep is not None:
                    override_names_by_id.setdefault(id(_odep), set()).add(_oname)

            def _substitute_overridden(item, suppressed_names=frozenset()):
                # composition truth: a probe that answered from the host before
                # the tree's own override registered is circularity fallout —
                # gtk's glib → gobject-introspection → cairo → gobject chain
                # probes gobject mid-glib-execution, where real meson cannot
                # even order the evaluation. once the tree materializes the
                # dependency, the override is the only honest answer for every
                # consumer, regardless of when the probe fired.
                if isinstance(item, SystemDep) and item.name in overrides and overrides[item.name] is not None and item.name not in suppressed_names:
                    return overrides[item.name]
                return item

            worklist = [_substitute_overridden(entry) for entry in _flatten(value if isinstance(value, list) else [value])]
            seen_entries = set()
            closure = []
            while worklist:
                item = worklist.pop(0)
                if id(item) in seen_entries:
                    continue
                seen_entries.add(id(item))
                closure.append(item)
                if isinstance(item, InternalDep):
                    nested = item.kwargs.get("dependencies")
                    if nested is not None:
                        suppressed = override_names_by_id.get(id(item), frozenset())
                        worklist.extend(
                            _substitute_overridden(entry, suppressed_names=suppressed)
                            for entry in _flatten(nested if isinstance(nested, list) else [nested])
                        )
            # meson truth: a static library's link edges propagate
            # transitively through other static libraries — nothing links
            # inside an archive, so meson carries the edges forward to the
            # final link. expand the static closure breadth-first so a
            # consumer of libgsk links libgsk_f16c exactly as meson spells it.
            static_seen = set()
            static_queue = list(closure)
            expanded = []
            while static_queue:
                item = static_queue.pop(0)
                expanded.append(item)
                if isinstance(item, MesonTarget) and item.kind == "static_library" and id(item) not in static_seen:
                    static_seen.add(id(item))
                    nested_lw = item.kwargs.get("link_with")
                    if nested_lw is not None:
                        for sub in _flatten(nested_lw if isinstance(nested_lw, list) else [nested_lw]):
                            if isinstance(sub, MesonTarget) and sub.kind == "static_library" and id(sub) not in static_seen:
                                static_queue.append(sub)
                    # meson truth: a static library's `dependencies:` carry
                    # link truth transitively too — nothing resolves inside
                    # an archive, so -lcrypto spelled on libstun must reach
                    # the final executable link. libnice spells crypto_dep
                    # only on the static libstun while stund links the bare
                    # archive — without carrying the dependency edges every
                    # consumer dies on undefined RAND_bytes (the 43-target
                    # libnice crypto cascade in gstreamer-full).
                    nested_deps = item.kwargs.get("dependencies")
                    if nested_deps is not None:
                        for sub in _flatten(nested_deps if isinstance(nested_deps, list) else [nested_deps]):
                            if id(sub) in seen_entries:
                                continue
                            seen_entries.add(id(sub))
                            expanded.append(sub)
                            if isinstance(sub, MesonTarget) and sub.kind == "static_library" and id(sub) not in static_seen:
                                static_queue.append(sub)
            closure = expanded
            for entry in closure:
                if isinstance(entry, MesonTarget):
                    if entry.name not in link_names:
                        link_names.append(entry.name)
                elif isinstance(entry, SystemDep):
                    if entry.found():
                        for inc_path in entry.include_dirs:
                            if inc_path not in system_inc:
                                system_inc.append(inc_path)
                        for lib in entry.link_libs:
                            if lib not in link_libs:
                                link_libs.append(lib)
                elif isinstance(entry, InternalDep):
                    inner_obj = entry.kwargs.get("objects")
                    if inner_obj is not None:
                        # meson truth: declare_dependency(objects:) embeds the
                        # donor's compiled objects into every consumer exactly
                        # like the objects: kwarg on target creation — qemu's
                        # qom dep carries libqom.extract_all_objects() and every
                        # system binary links the qom objects through exactly
                        # this channel. the donor's archive links whole at the
                        # consumer's final link, same as objects: spelled
                        # directly on the target.
                        whole_static = target.kwargs.setdefault("_whole_static_donors", [])
                        for sub_obj in _flatten(inner_obj if isinstance(inner_obj, list) else [inner_obj]):
                            if isinstance(sub_obj, MesonTarget) and sub_obj.kind == "static_library":
                                if sub_obj not in whole_static:
                                    whole_static.append(sub_obj)
                    inner = entry.kwargs.get("link_with")
                    if inner is not None:
                        for sub in _flatten(inner if isinstance(inner, list) else [inner]):
                            if isinstance(sub, MesonTarget):
                                link_names.append(sub.name)
                            elif isinstance(sub, GeneratedFile):
                                # meson truth: link_with carries custom-target
                                # outputs verbatim — accesskit-c spells its
                                # static library as a custom_target copying the
                                # cargo-built rust archive into naming-
                                # convention shape exactly so, and a donor type
                                # filter that only knows MesonTarget drops the
                                # entire archive off every consumer's link line
                                # (the 292-target accesskit cascade in gtk).
                                # the output materializes at build time like
                                # every generated artifact — extraction cannot
                                # existence-check it, only carry the edge.
                                donor_path = Path(sub.build_dir) / str(sub.output_name)
                                resolved = str(donor_path.resolve())
                                if resolved not in dep_link_files:
                                    dep_link_files.append(resolved)
                    inner_inc = entry.kwargs.get("include_directories")
                    if inner_inc is not None:
                        for sub in _flatten(inner_inc if isinstance(inner_inc, list) else [inner_inc]):
                            if isinstance(sub, IncludeDirs):
                                dep_inc.extend(sub.paths)
                            elif isinstance(sub, str):
                                # meson truth: a bare-string include on a
                                # declare_dependency pins to the declaring
                                # meson.build's own dir — libtiff spells
                                # include_directories: 'libtiff' exactly so
                                # and every composition consumer's loaders
                                # compile against subprojects/libtiff/libtiff.
                                declared = getattr(entry, "declared_in", None)
                                if declared is not None and not os.path.isabs(sub):
                                    dep_inc.append(str((Path(declared) / sub).resolve()))
                                else:
                                    dep_inc.append(sub)
                    # declare_dependency(sources:) splices the dependency's own
                    # units into every consumer — gvdb is exactly that shape:
                    # a copylib carried as sources on the dependency object.
                    inner_src = entry.kwargs.get("sources")
                    if inner_src is not None:
                        for sub in _flatten(inner_src if isinstance(inner_src, list) else [inner_src]):
                            if isinstance(sub, GeneratedFile):
                                # meson truth: declare_dependency(sources:)
                                # accepts custom_target outputs verbatim —
                                # weston's dep_client_buffer carries the
                                # linux-dmabuf generated protocol.c exactly
                                # so, and every harness consumer compiles it
                                # through the dependency edge. without the
                                # splice the object never compiles and 46
                                # test executables miss the interface
                                # symbols.
                                gen_name = str(sub.output_name)
                                if gen_name.endswith(_SOURCE_SUFFIXES):
                                    gen_out = Path(sub.build_dir) / gen_name
                                    if gen_out.exists():
                                        try:
                                            gen_rel = gen_out.resolve().relative_to(root).as_posix()
                                        except ValueError:
                                            gen_rel = None
                                        if gen_rel and gen_rel not in sources:
                                            sources.append(gen_rel)
                                continue
                            text = str(sub)
                            if not text.endswith(_SOURCE_SUFFIXES):
                                continue
                            dep_unit = text
                            if os.path.isabs(dep_unit):
                                try:
                                    dep_unit = Path(dep_unit).resolve().relative_to(root).as_posix()
                                except ValueError:
                                    pass
                            else:
                                anchors = [target.source_dir, root]
                                declared = getattr(entry, "declared_in", None)
                                if declared is not None:
                                    anchors.insert(0, Path(declared))
                                for anchor in anchors:
                                    if (anchor / dep_unit).exists():
                                        dep_unit = (anchor / dep_unit).resolve().relative_to(root).as_posix()
                                        break
                            if dep_unit not in sources and not os.path.isabs(dep_unit):
                                sources.append(dep_unit)
        for path in dep_inc:
            if os.path.isabs(path):
                try:
                    includes.append(Path(path).resolve().relative_to(root).as_posix())
                except ValueError:
                    continue
            else:
                includes.append(path)
        # meson compile-line truth: every target's compile carries the source
        # dir it was defined in (plus its build dir, added by the consumer
        # side) — tools/input/input.c spelling "input/input.h" resolves
        # exactly because the target lives in tools/.
        try:
            own_rel = target.source_dir.resolve().relative_to(root).as_posix()
            if own_rel not in includes:
                includes.append(own_rel)
        except ValueError:
            pass
        # add_project_arguments is per-project compile truth in meson — the
        # target carries its own project's snapshot captured at creation.
        target_project_args = getattr(target, "project_args", None)
        if target_project_args is None:
            target_project_args = interp.variables.get("__project_args", [])
        # meson compile-line truth: project arguments precede the target's
        # own c_args on the compile line — the target's suppressions must
        # win over project-wide strictness. glib spells -Werror=format=2
        # project-wide while gnulib adds -Wno-format-nonliteral for exactly
        # the units handling user format strings; with the wrong order the
        # error flag re-enables what the suppression disabled.
        proj_flags = []
        # pair-aware dedupe: qemu spells add_project_arguments('-isystem', x,
        # '-isystem', y, '-iquote', a, '-iquote', b) — flag+value pairs where
        # the SAME flag legitimately repeats with different values. deduping
        # the flag alone drops every repeat and strands the following values
        # as bare tokens the compiler reads as input files. the pair is the
        # atom: a (flag, value) pair dedupes only as a whole, a lone flag
        # dedupes alone.
        proj_args_list = [str(a) for a in target_project_args]
        seen_pairs = set()
        idx = 0
        while idx < len(proj_args_list):
            arg = proj_args_list[idx]
            if arg.startswith("-D"):
                if arg[2:] and arg[2:] not in defines:
                    defines.append(arg[2:])
                idx += 1
                continue
            if arg.startswith("-"):
                # paired-argument truth: '-include' and its path arrive as
                # two array entries — the value token must ride along or the
                # flag consumes whatever the compile line offers next. the
                # value is any non-dash token directly following.
                if idx + 1 < len(proj_args_list) and not proj_args_list[idx + 1].startswith("-"):
                    pair = (arg, proj_args_list[idx + 1])
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        proj_flags.extend(pair)
                    idx += 2
                else:
                    if arg not in proj_flags:
                        proj_flags.append(arg)
                    idx += 1
                continue
            # a bare value whose flag was deduped away in an earlier pair or
            # never existed — dropping it is exactly the bug this rewrite
            # fixes, but keeping it verbatim would strand it equally; the
            # pair walk above already consumed every legitimately-paired
            # value, so reaching here means the token was never a value.
            idx += 1
        flags = proj_flags + [f for f in flags if f not in proj_flags]
        # meson truth: a dependency() that does not resolve hard-errors the
        # configure when required (the default). the adoption cannot fail
        # the whole tree for one absent optional library, so the target that
        # spells the missing dep drops out instead — exactly what a user
        # passing -Dfeature=disabled would get, and honest because such a
        # target cannot compile here regardless.
        deps_kw = target.kwargs.get("dependencies")
        dep_entries = _flatten(deps_kw if isinstance(deps_kw, list) else [deps_kw]) if deps_kw else []
        drop_overrides = getattr(interp, "_dep_overrides", {})

        def _drop_unresolvable(entry):
            if not isinstance(entry, SystemDep) or entry.found():
                return False
            if entry.required in (False, "disabled", "auto"):
                return False
            # composition truth: the override registration outranks the host
            # probe regardless of when the probe fired — a consumer spelling
            # a circular dependency must never drop for the host's negative
            # once the tree materializes the dependency itself.
            if entry.name in drop_overrides and drop_overrides[entry.name] is not None:
                return False
            return True

        dropped_for = [entry for entry in dep_entries if _drop_unresolvable(entry)]
        if dropped_for:
            # adoption honesty: a silently missing library cost weeks of
            # debugging across the composition trees — the user must see
            # exactly which target dropped and which dependency to install.
            interp.warnings.append(
                "target '%s' dropped: required dependency %s not found on host"
                % (target.name, ", ".join("'%s'" % entry.name for entry in dropped_for))
            )
            continue
        kind = target.kind
        artifact = "executable"
        if kind in ("library", "both_libraries", "shared_library"):
            artifact = "shared" if kind != "both_libraries" else "static"
        if kind == "static_library":
            artifact = "static"
        if kind == "executable":
            artifact = "executable"
        if kind == "library":
            # meson truth: default_library reads in the TARGET's scope, not
            # wherever the interpreter last stood — wireplumber spells
            # subproject('lua', default_options: ['default_library=static'])
            # exactly so luac links the static archive and its internal
            # hidden symbols resolve. resolving at emission time against the
            # interpreter's final current_dir answered the ROOT scope for
            # every target, liblua materialized shared, and luac's hidden
            # luaU_dump/luaG_getfuncline references were unresolvable.
            saved_dir = interp.current_dir
            interp.current_dir = Path(str(target.source_dir))
            try:
                default_library = interp.get_option("default_library")
            finally:
                interp.current_dir = saved_dir
            # both is the static flavor here as everywhere else: the same
            # objects serve every consumer, and the static archive is the
            # one artifact that satisfies link_with in either flavor.
            artifact = "static" if default_library in ("static", "both") else "shared"
        # meson truth: static libraries compile position-independent by
        # default (b_staticpic=true) exactly because their objects may end
        # up inside shared libraries — x264's depth archives link into
        # libx264.so, gtk's libgsk_static into libgtk-4.so. without PIC the
        # archive objects are useless to every shared consumer.
        if artifact == "static" and "-fPIC" not in flags:
            flags.append("-fPIC")
        # configure outputs land in a handful of canonical build dirs tree-
        # wide; meson's own dependency edges would spell exactly which, and
        # the conservative union never breaks a compile — graphene-config.h
        # generates under include/'s build dir while the library compiles in
        # src/'s. one bound is honest though: a subproject target never sees
        # build dirs ABOVE its own project root — real meson keeps project
        # build trees disjoint, and the parent's config.h shadowing the
        # subproject's own is exactly the wrong-project-config compile truth
        # the boundary exists to prevent.
        source_dir_obj = Path(str(target.source_dir))
        owners = [
            str(scope_dir)
            for scope_dir, _n, _v in getattr(interp, "project_scopes", [])
            if str(source_dir_obj).startswith(str(scope_dir))
        ]
        boundary_src = max(owners, key=len) if owners else str(root)
        try:
            boundary_rel = Path(boundary_src).resolve().relative_to(root).as_posix()
        except ValueError:
            boundary_rel = "."
        boundary_build = ".clap-meson" if boundary_rel == "." else ".clap-meson/" + boundary_rel
        for out_path, out_dir in interp.configure_outputs:
            try:
                # resolution is target-independent and configure outputs are
                # tree-wide: a gtk-scale composition otherwise pays a
                # realpath syscall storm of outputs x targets for identical
                # answers. memoize per extract_targets call.
                cache_key = str(out_dir)
                if cache_key in configure_rel_cache:
                    cfg_rel = configure_rel_cache[cache_key]
                else:
                    cfg_rel = Path(out_dir).resolve().relative_to(root).as_posix()
                    configure_rel_cache[cache_key] = cfg_rel
                if cfg_rel != "." and boundary_build != ".clap-meson":
                    # outside the project boundary: only keep entries inside
                    # the target's own project build tree — cross-project
                    # generated headers arrive through dependency include
                    # surfaces in real meson, never through the bare parent
                    # build root.
                    if not (cfg_rel == boundary_build or cfg_rel.startswith(boundary_build + "/")):
                        continue
                if cfg_rel not in includes and cfg_rel != ".":
                    includes.append(cfg_rel)
                # a generated header spelling epoxy/gl_generated.h — or
                # gst/video/video-enumtypes.h — resolves through an ANCESTOR
                # of the output dir, one per namespace component the consumer
                # spells. walk every ancestor inside the build tree: each is
                # generated-content-only, so the union never shadows source
                # truth, and meson's mirrored build layout carries the same
                # resolution shape.
                parent = Path(cfg_rel).parent.as_posix()
                while parent not in (".", ""):
                    if boundary_build != ".clap-meson" and not (parent == boundary_build or parent.startswith(boundary_build + "/")):
                        break
                    if parent not in includes:
                        includes.append(parent)
                    if not parent.startswith(".clap-meson"):
                        break
                    parent = Path(parent).parent.as_posix()
            except ValueError:
                pass
        if sources or target.kwargs.get("_whole_static_donors"):
            # meson truth: a zero-source composition target is real — gtk-4
            # spells shared_library with nothing but link_whole, and the
            # whole-archive channel carries its entire substance.
            # meson compile-line truth: the target's own build dir precedes
            # the tree-wide union, and the ancestor walk stops at the target's
            # own PROJECT boundary — real meson puts the subproject's build
            # root on its compile lines, never the parent project's. wayfire's
            # composition made wlroots compile with .clap-meson itself on the
            # path, where the parent's own config.h shadowed wlroots' — and
            # '#include "config.h"' inside libliftoff.c resolved the parent's
            # empty header, so HAVE_LIBLIFTOFF_0_5 never arrived.
            if build_rel.startswith(".clap-meson"):
                source_dir = Path(str(target.source_dir))
                owners = [
                    str(scope_dir)
                    for scope_dir, _n, _v in getattr(interp, "project_scopes", [])
                    if str(source_dir).startswith(str(scope_dir))
                ]
                boundary_src = max(owners, key=len) if owners else str(root)
                try:
                    boundary_rel = Path(boundary_src).resolve().relative_to(root).as_posix()
                except ValueError:
                    boundary_rel = "."
                boundary_build = ".clap-meson" if boundary_rel == "." else ".clap-meson/" + boundary_rel
                ancestors = []
                cursor = build_rel
                while cursor.startswith(".clap-meson") and cursor not in (".clap-meson", ".", ""):
                    if cursor not in ancestors:
                        ancestors.append(cursor)
                    if cursor == boundary_build:
                        break
                    cursor = str(Path(cursor).parent).replace("\\", "/")
                if not ancestors or ancestors[-1] != boundary_build:
                    if boundary_build not in ancestors:
                        ancestors.append(boundary_build)
                includes = list(ancestors) + [d for d in includes if d not in ancestors]
            # meson truth: c_std/cpp_std are per-project options — seatd's
            # default_options spell c_std=c11, and strict ISO mode undefines
            # the nonstandard builtin macros (unix, linux) the gnu dialect
            # predefines. seatd's union member literally named 'unix' compiles
            # only because real meson passes -std=c11; without the flag the
            # member access expands through the macro into a syntax error.
            def _scoped_std(name):
                # meson truth: default_options pin exactly the project whose
                # project() spells them — they never propagate into nested
                # subprojects. wlroots pins c_std=c11 for ITS OWN units, but
                # libdrm underneath keeps the compiler default dialect:
                # strict ISO mode undefines the gnu feature visibility glibc
                # gates O_CLOEXEC/CLOCK_MONOTONIC behind, and a subproject
                # inheriting the parent's strict spelling cannot compile at
                # all. the owning project is the longest project()-scope
                # ancestor of the target's directory; the walk stops there.
                source_dir = Path(str(target.source_dir))
                owners = [
                    Path(scope_dir)
                    for scope_dir, _n, _v in getattr(interp, "project_scopes", [])
                    if str(source_dir).startswith(str(scope_dir))
                ]
                boundary = max(owners, key=lambda p: len(str(p))) if owners else root
                probe = source_dir
                while True:
                    scoped = interp._dir_options.get(str(probe))
                    if scoped and name in scoped:
                        return scoped[name]
                    if probe == boundary or probe.parent == probe:
                        break
                    probe = probe.parent
                if name in interp.options:
                    return interp.options[name]
                return getattr(interp, "_BUILTIN_OPTIONS", {}).get(name, False)
            # meson truth: link_args reaches the final link line verbatim —
            # libva spells link_args: '-Wl,-version-script,<path>' exactly so
            # its .symver-versioned objects resolve their version nodes, and
            # dropping the kwarg mis-links every versioned library in the
            # composition with 'undefined version' diagnostics.
            target_link_args = []
            raw_link_args = target.kwargs.get("link_args")
            if raw_link_args is not None:
                for la in _flatten(raw_link_args if isinstance(raw_link_args, list) else [raw_link_args]):
                    if isinstance(la, str) and la:
                        target_link_args.append(la)
            # meson truth: link_args reaches the linker verbatim, where
            # `--version-script FILE` consumes its value as the NEXT argv
            # token regardless of spelling. the zig driver inspects every
            # bare path token as a compile input first and dies on the
            # extension — mesa's vulkan.sym chain exactly so — while the
            # comma-joined single-token form carries identical linker
            # semantics. fold the pair at extraction so the value never
            # surfaces as a lone path on the link line.
            _value_taking_linker_flags = (
                "-Wl,--version-script",
                "-Wl,-soname",
                "-Wl,--out-implib",
                "-Wl,-rpath",
                "-Wl,--dynamic-linker",
                "-Wl,--defsym",
                "-Wl,--wrap",
            )
            folded = []
            idx = 0
            while idx < len(target_link_args):
                tok = target_link_args[idx]
                if (
                    tok in _value_taking_linker_flags
                    and idx + 1 < len(target_link_args)
                    and not target_link_args[idx + 1].startswith("-")
                ):
                    folded.append(tok + "," + target_link_args[idx + 1])
                    idx += 2
                    continue
                folded.append(tok)
                idx += 1
            target_link_args = folded
            # meson truth: link_whole accepts generated archive files too —
            # accesskit-c builds its rust staticlib through cargo in a custom
            # target and spells link_whole: rust_artifacts[0] exactly so. the
            # splice only walks MesonTarget donors; a file donor embeds
            # through the linker's own whole-archive positioning, which is
            # exactly what meson emits for it.
            def _whole_archive_donors(entries):
                donor_paths = []
                for item in entries:
                    candidate = None
                    if isinstance(item, GeneratedFile):
                        candidate = item.path()
                    elif isinstance(item, str) and item.endswith(".a"):
                        candidate = item
                    if not candidate:
                        continue
                    if not os.path.isabs(candidate):
                        cand_abs = str((root / candidate).resolve())
                    else:
                        cand_abs = candidate
                    if os.path.exists(cand_abs):
                        donor_paths.append(cand_abs)
                return donor_paths
            whole_file_entries = []
            raw_whole_files = target.kwargs.get("link_whole")
            if raw_whole_files is not None:
                whole_file_entries.extend(_flatten(raw_whole_files if isinstance(raw_whole_files, list) else [raw_whole_files]))
            dep_val_wf = target.kwargs.get("dependencies")
            if dep_val_wf is not None:
                for dep_entry in _flatten(dep_val_wf if isinstance(dep_val_wf, list) else [dep_val_wf]):
                    if isinstance(dep_entry, InternalDep):
                        dep_wf = dep_entry.kwargs.get("link_whole")
                        if dep_wf is not None:
                            whole_file_entries.extend(_flatten(dep_wf if isinstance(dep_wf, list) else [dep_wf]))
            for donor_path in _whole_archive_donors(whole_file_entries):
                target_link_args.extend(["-Wl,--whole-archive", donor_path, "-Wl,--no-whole-archive"])
            # extract_all_objects(recursive: true) truth: a donor's own
            # objects:-embedded static donors join the whole-archive set —
            # x264-8 spells objects: asm_genx_objs from 8-static-special,
            # and libx264 consuming x264-8's objects recursively needs the
            # nasm objects exactly as meson embeds them.
            whole_static_expanded = []
            whole_static_queue = list(target.kwargs.get("_whole_static_donors") or [])
            while whole_static_queue:
                donor_item = whole_static_queue.pop(0)
                donor_name = donor_item if isinstance(donor_item, str) else getattr(donor_item, "name", None)
                if donor_name is None or donor_name in whole_static_expanded:
                    continue
                whole_static_expanded.append(donor_name)
                donor_target = next((t for t in interp.targets if t.name == donor_name), None)
                if donor_target is not None:
                    nested_obj = donor_target.kwargs.get("objects")
                    if nested_obj is not None:
                        for sub in _flatten(nested_obj if isinstance(nested_obj, list) else [nested_obj]):
                            if isinstance(sub, MesonTarget) and sub.kind == "static_library" and sub.name not in whole_static_expanded:
                                whole_static_queue.append(sub)
            for donor_name in whole_static_expanded:
                # the archive path is positional truth: bin/lib<name>.a exactly
                # as the static target emits it. the donor builds earlier in
                # manifest order — meson registers donors before consumers in
                # every tree observed — and a missing archive fails the link
                # loudly rather than silently dropping objects.
                # archive naming mirrors the builder exactly: the lib
                # prefix joins only when the donor name lacks it —
                # wayfire's libwayfire archives as libwayfire.a, never
                # liblibwayfire.a.
                donor_stem = donor_name if donor_name.startswith("lib") else "lib" + donor_name
                whole_static_path = str((root / "bin" / (donor_stem + ".a")).resolve())
                target_link_args.extend(["-Wl,--whole-archive", whole_static_path, "-Wl,--no-whole-archive"])
                # the donor is a real link edge: the build orders
                # topologically by link entries alone, and a consumer whose
                # only reference is the whole-archive path could otherwise
                # link before the donor archive exists. the plain archive
                # joining the link line beside the whole-archive reference
                # pulls nothing — every object already arrived whole.
                if donor_name not in link_names and donor_name != target.name:
                    link_names.append(donor_name)
            for gen_obj in generated_objects:
                target_link_args.append(gen_obj)
            for dep_file in dep_link_files:
                if dep_file not in target_link_args:
                    target_link_args.append(dep_file)
            extra = {}
            for std_key, std_opt in (("c_std", "c_std"), ("cpp_std", "cpp_std")):
                std_val = _scoped_std(std_opt)
                if isinstance(std_val, str) and std_val and std_val != "none":
                    extra[std_key] = std_val
            results.append({
                "name": target.name,
                "artifact": artifact,
                "sources": sorted(set(sources)),
                **extra,
                # include order is compile truth — the target's own build
                # ancestry must precede the tree-wide union or a sibling
                # subproject's config.h shadows its own. dedupe preserving
                # order instead of sorting it away.
                # empty spellings are not include truth: an
                # include_directories('') or a dep carrying an empty string
                # yields an entry the project validator rightly rejects —
                # gstmsdk in the gstreamer mono-repo spells exactly one and
                # the whole manifest failed validation for it.
                "includes": [entry for entry in dict.fromkeys(includes) if isinstance(entry, str) and entry],
                "system_includes": sorted(set(system_inc)),
                "defines": sorted(set(defines)),
                # a target never links itself: with subprojects executing once
                # (meson truth), the dependency a plugin family resolves is the
                # same object the family library itself carries, and keeping
                # the self-edge both cycles the build graph and spells the
                # target's own artifact as a missing input.
                "link": [n for n in link_names if n != target.name],
                "libraries": sorted(set(link_libs)),
                "link_flags": target_link_args,
                "flags": flags,
                "meson_build_include": build_rel,
                "missing_sources": missing,
            })
    # link entries naming codegen or otherwise unextracted targets would
    # fail the manifest's referential integrity — meson truth is that those
    # edges carry ordering, not objects.
    extracted_names = {entry["name"] for entry in results}
    for entry in results:
        entry["link"] = [name for name in entry["link"] if name in extracted_names]
    # whole-archive donor paths must survive the same referential integrity:
    # a donor that never extracted (the nested gtk inside gstreamer-full
    # drops its gdk targets on absent nested-scope deps) leaves its archive
    # path dangling, and the composition link hard-fails on the missing file
    # — worse than the honest degradation of linking without those objects.
    extracted_stems = set()
    for name in extracted_names:
        extracted_stems.add(name if name.startswith("lib") else "lib" + name)
        extracted_stems.add(name)
    for entry in results:
        flags = entry.get("link_flags") or []
        if "--whole-archive" not in str(flags):
            continue
        filtered = []
        idx = 0
        while idx < len(flags):
            flag = flags[idx]
            if (
                flag == "-Wl,--whole-archive"
                and idx + 2 < len(flags)
                and flags[idx + 2] == "-Wl,--no-whole-archive"
            ):
                archive_path = str(flags[idx + 1])
                stem = archive_path.rsplit("/", 1)[-1]
                if stem.endswith(".a"):
                    stem = stem[:-2]
                # only static-donor archives filter: they materialize as
                # bin/lib<name>.a through the target build itself. file
                # donors (accesskit's cargo-built rust archive) materialize
                # through custom targets outside bin/ and keep their edge
                # unconditionally exactly as wave-126 taught.
                in_bin = "/bin/" in archive_path
                if not in_bin or stem in extracted_stems:
                    filtered.extend(flags[idx:idx + 3])
                idx += 3
                continue
            filtered.append(flag)
            idx += 1
        entry["link_flags"] = filtered
    # meson truth: the build directory mirrors the whole source tree from
    # configure time — every -I into a build mirror resolves whether or not
    # anything was generated there yet. zig errors on a missing include
    # directory where gcc silently ignores it, so the mirror must exist or
    # every target spelling include_directories('.') into a mirror nothing
    # wrote to fails before parsing its first unit.
    build_root_text = str(interp.build_root)
    for entry in results:
        for inc in entry.get("includes", []):
            inc_text = str(inc)
            candidate = Path(inc_text)
            if not candidate.is_absolute():
                # extraction spells includes root-relative — the mirror check
                # must root them before comparing or no relative spelling
                # ever materializes.
                candidate = root / inc_text
            if str(candidate).startswith(build_root_text):
                try:
                    candidate.mkdir(parents=True, exist_ok=True)
                except OSError:
                    pass
    return results
