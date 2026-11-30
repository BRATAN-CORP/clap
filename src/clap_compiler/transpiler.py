"""Small, intentionally strict educational CLAP-to-C translator."""

import re
from pathlib import Path


class ClapSyntaxError(ValueError):
    pass


def _expression(value: str) -> str:
    value = value.strip()
    value = re.sub(r"\bTrue\b", "1", value)
    value = re.sub(r"\bFalse\b", "0", value)
    value = value.replace(" and ", " && ").replace(" or ", " || ")
    return value


def translate(source: str, filename: str = "<string>") -> str:
    lines = source.splitlines()
    output = ["#include <stdio.h>", "#include <stdbool.h>", ""]
    indent_stack = [0]
    previous_indent = 0
    saw_function = False

    for number, raw in enumerate(lines, 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if "\t" in raw[:len(raw) - len(raw.lstrip())]:
            raise ClapSyntaxError(f"{filename}:{number}: use spaces for indentation")
        indent = len(raw) - len(raw.lstrip(" "))
        text = raw.strip()
        if indent % 4:
            raise ClapSyntaxError(f"{filename}:{number}: indentation must use multiples of four spaces")
        while indent < indent_stack[-1]:
            output.append("    " * (len(indent_stack) - 2) + "}")
            indent_stack.pop()
        if indent > indent_stack[-1]:
            if indent != previous_indent + 4:
                raise ClapSyntaxError(f"{filename}:{number}: unexpected indentation")
            indent_stack.append(indent)
        c_indent = "    " * (len(indent_stack) - 1)

        function = re.fullmatch(r"fn\s+(\w+)\s*\((.*?)\)\s*(?:->\s*(\w+))?\s*:", text)
        if function:
            name, arguments, return_type = function.groups()
            if indent != 0:
                raise ClapSyntaxError(f"{filename}:{number}: functions must be top-level")
            if arguments.strip():
                raise ClapSyntaxError(f"{filename}:{number}: function arguments are not supported yet")
            output.append(f"{return_type or 'int'} {name}(void) {{")
            saw_function = True
        elif text == "else:":
            if previous_indent != indent:
                raise ClapSyntaxError(f"{filename}:{number}: else must follow an if block")
            output.append(c_indent + "} else {")
        elif text.startswith("if ") and text.endswith(":"):
            output.append(c_indent + f"if ({_expression(text[3:-1])}) {{")
        elif text.startswith("while ") and text.endswith(":"):
            output.append(c_indent + f"while ({_expression(text[6:-1])}) {{")
        elif text.startswith("print(") and text.endswith(")"):
            output.append(c_indent + f"puts({_expression(text[6:-1])});")
        elif text.startswith("let "):
            declaration = re.fullmatch(r"let\s+(\w+)(?:\s*:\s*(\w+))?\s*=\s*(.+)", text)
            if not declaration:
                raise ClapSyntaxError(f"{filename}:{number}: expected let name = expression")
            name, type_name, value = declaration.groups()
            output.append(c_indent + f"{type_name or 'int'} {name} = {_expression(value)};")
        elif text.startswith("return"):
            value = text[6:].strip()
            output.append(c_indent + (f"return {_expression(value)};" if value else "return;"))
        elif re.fullmatch(r"[A-Za-z_]\w*\s*=.*", text):
            output.append(c_indent + _expression(text) + ";")
        else:
            raise ClapSyntaxError(f"{filename}:{number}: unsupported statement: {text}")
        previous_indent = indent

    while len(indent_stack) > 1:
        output.append("    " * (len(indent_stack) - 2) + "}")
        indent_stack.pop()
    if not saw_function:
        raise ClapSyntaxError(f"{filename}: a CLAP program needs a top-level fn main():")
    return "\n".join(output) + "\n"


def translate_file(source: Path, destination: Path) -> Path:
    destination.write_text(translate(source.read_text(encoding="utf-8"), str(source)), encoding="utf-8")
    return destination
