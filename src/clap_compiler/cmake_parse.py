"""read the fixed vocabulary of CMakeLists.txt — the source lists a cmake
tree declares literally. this is not cmake evaluation: conditionals,
generator expressions, configure-time detection and the entire scripting
language stay invisible on purpose. what is fixed vocabulary is the shape
of `set(VAR a.c b.c)`, `add_executable(name ...)`, `add_library(name ...)`
and `target_sources(name ...)`, and that is exactly the part adoption
needs: which translation units the project itself says it is made of."""
import re


def _unquote(token: str) -> str:
    return token.strip().strip('"').strip("'")


def parse_cmake_sources(text: str) -> list:
    """extract the union of source files named by add_executable,
    add_library and target_sources, resolving simple set()-variable
    indirection. headers are dropped (they ride along in cmake target
    declarations for IDE visibility but are never translation units),
    generator expressions and platform conditional blocks are invisible —
    partial truth written into the manifest beats a clever guess."""
    text = evaluate_cmake_options(text)
    # cmake comments are line comments; strip them before any matching.
    text = re.sub(r"#[^\n]*", "", text)

    variables = {}
    for match in re.finditer(r"(?im)^\s*set\s*\(\s*([A-Za-z0-9_]+)\s+([^)]*?)\)", text, re.S):
        name = match.group(1)
        body = match.group(2)
        items = []
        for token in re.split(r"\s+", body.strip()):
            token = _unquote(token)
            if token == "${" + name + "}":
                # accumulation idiom: set(VAR ${VAR} x.c) appends — the
                # prior value participates instead of vanishing.
                items.extend(variables.get(name, []))
            elif token and not token.startswith("$") and re.match(r"^[A-Za-z0-9_./+-]+$", token):
                items.append(token)
        variables[name] = items

    def resolve(token: str, depth: int = 0):
        """a token is a literal path, a ${VAR} reference, or a bare variable
        name — cmake accepts all three. bounded recursion because variables
        can reference variables."""
        if depth > 5:
            return []
        token = _unquote(token)
        ref = re.match(r"^\$\{([A-Za-z0-9_]+)\}$", token)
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

def parse_cmake_targets(text: str, external_names=None, external_options=None) -> list:
    """per-target extraction: [{name, kind, sources, link}] — the multi-target
    structure a cmake tree declares. kind is 'exe' or 'static'/'shared'
    (defaulting static when the keyword is absent or variable-dependent —
    the reviewable artifact says what it is). target_link_libraries entries
    naming another extracted target become inter-target links; system
    libraries stay invisible (they are not clap's vocabulary).

    same honesty contract as parse_cmake_sources: conditionals, generator
    expressions and the scripting language stay invisible."""
    import re as _re

    text = evaluate_cmake_options(text, preset=external_options)
    stripped = _re.sub(r"#[^\n]*", "", text)
    variables = {}
    for match in _re.finditer(r"(?im)^\s*set\s*\(\s*([A-Za-z0-9_]+)\s+([^)]*?)\)", stripped, _re.S):
        items = []
        var_name = match.group(1)
        for token in _re.split(r"\s+", match.group(2).strip()):
            token = token.strip().strip('"').strip("'")
            if token == "${" + var_name + "}":
                items.extend(variables.get(var_name, []))
            elif token and not token.startswith("$") and _re.match(r"^[A-Za-z0-9_./+-]+$", token):
                items.append(token)
        variables[var_name] = items

    def resolve(token, depth=0):
        if depth > 5:
            return []
        token = token.strip().strip('"').strip("'")
        ref = _re.match(r"^\$\{([A-Za-z0-9_]+)\}$", token)
        if ref:
            out = []
            for item in variables.get(ref.group(1), []):
                out.extend(resolve(item, depth + 1))
            return out
        if token in variables:
            out = []
            for item in variables[token]:
                out.extend(resolve(item, depth + 1))
            return out
        if token.startswith("$"):
            return []
        return [token]

    skip_keywords = {"static", "shared", "module", "object", "interface", "imported",
                     "alias", "unknown", "win32", "macosx_bundle", "private",
                     "public", "exclude_from_all"}

    def sources_of(tokens):
        out = []
        for token in tokens:
            for item in resolve(token):
                if _re.search(r"\.(c|cc|cpp|cxx)$", item.lower()):
                    if item not in out:
                        out.append(item)
        return out

    targets = []
    by_name = {}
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
                resolved = resolve(name)
                if len(resolved) == 1 and _re.match(r"^[A-Za-z0-9_.+-]+$", resolved[0]):
                    name = resolved[0]
                else:
                    continue
            rest = [tok for tok in tokens[1:] if tok.strip().strip('"').lower() not in skip_keywords]
            kind = "exe" if macro == "add_executable" else "static"
            lowered = [tok.lower().strip('"') for tok in tokens[1:]]
            if macro == "add_library" and "shared" in lowered:
                kind = "shared"
            srcs = sources_of(rest)
            if srcs:
                targets.append({"name": name, "kind": kind, "sources": srcs, "link": []})
                by_name[name] = targets[-1]
    def resolve_name(token):
        """a target reference is a literal name or a one-token set()
        indirection — the same spelling targets themselves use."""
        token = token.strip().strip('"')
        if token in by_name:
            return token
        resolved = resolve(token)
        if len(resolved) == 1 and resolved[0] in by_name:
            return resolved[0]
        return None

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
        for tok in tokens[1:]:
            if tok.lower().strip('"') in ("private", "public", "interface"):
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
            if link_name is None and external_names:
                literal = tok.strip().strip('"')
                if literal in external_names:
                    link_name = literal
                elif "::" in literal and literal.rsplit("::", 1)[1] in external_names:
                    link_name = literal.rsplit("::", 1)[1]
            if link_name and link_name != target_name and link_name not in target["link"]:
                target["link"].append(link_name)
    # compile definitions — target_compile_definitions(t PRIVATE FOO=1) is
    # the per-target spelling, add_definitions(-DFOO) the directory-wide one.
    # generator expressions and configuration-qualified entries stay
    # invisible: a define that might be wrong is worse than a define that
    # is missing, because the review step can see what is absent but not
    # what is silently false.
    for match in _re.finditer(r"target_compile_definitions\s*\((.*?)\)", stripped, _re.S | _re.I):
        tokens = [tok.strip().strip('"') for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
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
        for tok in tokens[1:]:
            if tok.upper() in ("PRIVATE", "PUBLIC", "INTERFACE"):
                continue
            if tok.startswith("$"):
                continue
            if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", tok) and tok not in defines:
                defines.append(tok)
    dir_defines = []
    for match in _re.finditer(r"(?im)^\s*add_definitions\s*\((.*?)\)", stripped, _re.S):
        for tok in _re.split(r"\s+", match.group(1).strip()):
            tok = tok.strip().strip('"')
            if tok.startswith("-D"):
                tok = tok[2:]
            if _re.match(r"^[A-Za-z_][A-Za-z0-9_]*(=[^\s]+)?$", tok) and tok not in dir_defines:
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
    return targets

def parse_cmake_configure_files(text: str) -> dict:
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

    stripped = _re.sub(r"#[^\n]*", "", text)
    variables = {}
    for match in _re.finditer(r"(?im)^\s*set\s*\(\s*([A-Za-z0-9_]+)\s+([^)]*?)\)", stripped, _re.S):
        body = match.group(2).strip().strip('"')
        # only single-token scalar constants are static truth
        if _re.match(r"^[A-Za-z0-9_.+-]+$", body):
            variables[match.group(1)] = body

    proj = _re.search(r"(?im)^\s*project\s*\(\s*([A-Za-z0-9_]+)[^)]*?VERSION\s+([0-9]+)\.([0-9]+)(?:\.([0-9]+))?", stripped, _re.S)
    if proj:
        variables["PROJECT_VERSION_MAJOR"] = proj.group(2)
        variables["PROJECT_VERSION_MINOR"] = proj.group(3)
        variables["PROJECT_VERSION_PATCH"] = proj.group(4) or "0"
        variables["PROJECT_NAME"] = proj.group(1)

    files = []
    for match in _re.finditer(r"(?im)^\s*configure_file\s*\((.*?)\)", stripped, _re.S):
        tokens = [tok.strip().strip('"') for tok in _re.split(r"\s+", match.group(1).strip()) if tok.strip()]
        if len(tokens) < 2:
            continue
        src, out = tokens[0], tokens[1]
        if src.startswith("$"):
            continue
        # cmake writes configure_file outputs into the build tree —
        # ${CMAKE_CURRENT_BINARY_DIR}/x.h is the canonical spelling. clap
        # configures in-tree, so the honest translation drops the
        # build-dir prefix and lands the output next to its input.
        for prefix in ("${CMAKE_CURRENT_BINARY_DIR}/", "${CMAKE_BINARY_DIR}/", "${PROJECT_BINARY_DIR}/"):
            if out.startswith(prefix):
                out = out[len(prefix):]
                break
        if out.startswith("$"):
            continue
        files.append((src, out))
    return {"files": files, "vars": variables}

def evaluate_cmake_options(text: str, preset=None) -> str:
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

    stripped = _re.sub(r"#[^\n]*", "", text)
    options = {}
    for match in _re.finditer(r"(?im)^\s*option\s*\(\s*([A-Za-z0-9_]+)\s+(?:\"[^\"]*\"\s+)?(ON|OFF|TRUE|FALSE|YES|NO|1|0)", stripped):
        value = match.group(2).upper()
        options[match.group(1)] = value in ("ON", "TRUE", "YES", "1")

    if preset:
        # directory-scope inheritance: options declared in the root
        # CMakeLists are visible in add_subdirectory children — cmake's own
        # scoping rule. child declarations override, which is cmake's too.
        merged = dict(preset)
        merged.update(options)
        options = merged
    if not options:
        return text

    def eval_condition(expr):
        """statically evaluate the simple conditional forms, or None when
        the expression is beyond the static vocabulary."""
        expr = expr.strip()
        negated = False
        not_match = _re.match(r"(?i)^NOT\s+(.+)$", expr)
        if not_match:
            negated = True
            expr = not_match.group(1).strip()
        # plain variable reference, optionally ${}-wrapped
        var_match = _re.match(r"^(?:\$\{)?([A-Za-z0-9_]+)\}?$", expr)
        if var_match and var_match.group(1) in options:
            value = options[var_match.group(1)]
            return (not value) if negated else value
        return None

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
            stack.append({"decision": eval_condition(if_match.group(1)), "in_else": False})
            out.append("")
            continue
        if endif_match:
            if stack:
                stack.pop()
            out.append("")
            continue
        if else_match and stack:
            frame = stack[-1]
            frame["in_else"] = True
            out.append("")
            continue
        visible = True
        for frame in stack:
            decision = frame["decision"]
            if decision is None:
                continue  # beyond static vocabulary — over-include honest
            effective = (not decision) if frame["in_else"] else decision
            if not effective:
                visible = False
                break
        out.append(line if visible else "")
    return "\n".join(out)

def parse_cmake_options(text: str) -> dict:
    """the option() declarations of one file — callers merge these root-first
    to build the directory-scope inheritance the evaluation expects."""
    import re as _re
    stripped = _re.sub(r"#[^\n]*", "", text)
    options = {}
    for match in _re.finditer(r"(?im)^\s*option\s*\(\s*([A-Za-z0-9_]+)\s+(?:\"[^\"]*\"\s+)?(ON|OFF|TRUE|FALSE|YES|NO|1|0)", stripped):
        value = match.group(2).upper()
        options[match.group(1)] = value in ("ON", "TRUE", "YES", "1")
    return options

