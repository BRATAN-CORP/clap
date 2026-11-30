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
        if "error" in line.lower():
            result.append(Diagnostic("error", line))
    return result
