import re
from typing import List

from .models import Diagnostic

_GCC = re.compile(r"^(.*?):(\d+):(\d+):\s*(error|warning|note):\s*(.*)$")
_MSVC = re.compile(r"^(.*?)\((\d+)(?:,(\d+))?\):\s*(error|warning)\s*([^:]*):\s*(.*)$")


def parse(text: str) -> List[Diagnostic]:
    result = []
    for raw in text.splitlines():
        line = raw.strip()
        match = _GCC.match(line)
        if match:
            file, row, column, severity, message = match.groups()
            result.append(Diagnostic(severity, message, file, int(row), int(column)))
            continue
        match = _MSVC.match(line)
        if match:
            file, row, column, severity, code, message = match.groups()
            result.append(
                Diagnostic(
                    severity,
                    message,
                    file,
                    int(row),
                    int(column) if column else None,
                    code.strip(),
                )
            )
            continue
        # the fallback exists for linker-shaped failures (ld.lld's
        # 'error: undefined symbol' carries no file:line:col) — but a bare
        # substring match promotes compiler source-echo lines into phantom
        # errors: 'static void filter_io_changed_error(void *data...)'
        # contains the substring inside an identifier, and every such line
        # surfaced as its own error entry in machine-readable output.
        # honest spellings carry the severity as a token, not a substring.
        if re.match(r"^(error|fatal error)\b", line.lower()) or re.search(r"\berror:\s", line.lower()):
            result.append(Diagnostic("error", line))
    return result


def colorize(text: str) -> str:
    """Render compiler diagnostics with ANSI colors for terminal output.

    clang/gcc emit color only when they detect a tty, but ninja always pipes
    compiler output — and zig cc strips color even when forced — so build
    errors arrive monochrome no matter what. Since the diagnostics format is
    stable (path:line:col: severity: message, caret lines underneath), clap
    colorizes at presentation time instead. Applied only when the output is
    a terminal; piped output and JSON mode stay byte-exact.
    """
    if not text:
        return text
    bold_red = "\x1b[1;31m"
    bold_yellow = "\x1b[1;33m"
    bold_cyan = "\x1b[1;36m"
    bold = "\x1b[1m"
    green = "\x1b[32m"
    reset = "\x1b[0m"

    def _severity(match):
        severity = match.group(4)
        color = bold_red if severity == "error" else bold_yellow if severity == "warning" else bold_cyan
        return f"{bold}{match.group(1)}:{match.group(2)}:{match.group(3)}:{reset} {color}{severity}:{reset} {match.group(5)}"

    out = []
    for line in text.splitlines():
        match = _GCC.match(line)
        if match:
            out.append(_severity(match))
            continue
        stripped = line.strip()
        if stripped.startswith("^") or (set(stripped) <= {"^", "~", " ", "|"} and ("^" in stripped or "~" in stripped)):
            out.append(f"{green}{line}{reset}")
            continue
        out.append(line)
    return "\n".join(out)
