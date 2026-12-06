import argparse


def _subparsers(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _command_spec(parser):
    subparsers = _subparsers(parser)
    commands = {}
    if subparsers is None:
        return commands
    helps = {action.dest: action.help or "" for action in subparsers._choices_actions}
    for name, subparser in subparsers.choices.items():
        options = []
        positional_choices = []
        for action in subparser._actions:
            if action.option_strings:
                options.append(
                    {
                        "flags": list(action.option_strings),
                        "takes_value": action.nargs != 0,
                        "requires_value": action.nargs not in (0, "?"),
                        "help": action.help or "",
                    }
                )
            elif action.choices:
                positional_choices.extend(str(choice) for choice in action.choices)
        commands[name] = {
            "help": helps.get(name, ""),
            "options": options,
            "positional_choices": positional_choices,
            "commands": _command_spec(subparser),
        }
    return commands


def completion_spec(parser):
    return _command_spec(parser)


def _shell_single(value):
    return "'" + value.replace("'", "'\\''") + "'"


def _zsh_description(value):
    return (value or "value").replace("'", "'\\''").replace(":", "\\:")


def _fish_description(value):
    return (value or "").replace("\\", "\\\\").replace("'", "\\'")


def _option_words(command):
    return " ".join(flag for option in command["options"] for flag in option["flags"])


def _value_option_words(command):
    return " ".join(
        flag
        for option in command["options"]
        if option["requires_value"]
        for flag in option["flags"]
    )


def generate_bash(commands):
    names = " ".join(commands)
    lines = [
        "# bash completion for clap; generate with: clap completion bash",
        "_clap_complete() {",
        "  local cur prev words cword",
        "  if declare -F _init_completion >/dev/null 2>&1; then",
        "    _init_completion -n = || return",
        "  else",
        "    COMPREPLY=()",
        "    words=(\"${COMP_WORDS[@]}\")",
        "    cword=$COMP_CWORD",
        "    cur=${COMP_WORDS[COMP_CWORD]}",
        "    prev=${COMP_WORDS[COMP_CWORD-1]}",
        "  fi",
        f"  local commands={_shell_single(names)}",
        "  if (( cword == 1 )); then",
        "    COMPREPLY=( $(compgen -W \"$commands --version --help\" -- \"$cur\") )",
        "    return 0",
        "  fi",
        "  case ${words[1]} in",
    ]
    for name, command in commands.items():
        if command["commands"]:
            nested = " ".join(command["commands"])
            lines.extend(
                [
                    f"    {name})",
                    "      if (( cword == 2 )); then",
                    f"        COMPREPLY=( $(compgen -W {_shell_single(nested)} -- \"$cur\") )",
                    "        return 0",
                    "      fi",
                    "      case ${words[2]} in",
                ]
            )
            for nested_name, nested_command in command["commands"].items():
                opts = _option_words(nested_command)
                values = _value_option_words(nested_command)
                lines.extend(
                    [
                        f"        {nested_name})",
                        f"          case \" {_value_option_words(nested_command)} \" in *\" $prev \"*) return 0 ;; esac"
                        if values
                        else "          :",
                        "          if [[ $cur == -* ]]; then",
                        f"            COMPREPLY=( $(compgen -W {_shell_single(opts)} -- \"$cur\") )",
                        "          fi",
                        "          return 0",
                        "          ;;",
                    ]
                )
            lines.extend(["      esac", "      return 0", "      ;;"])
            continue
        opts = _option_words(command)
        values = _value_option_words(command)
        positional = " ".join(command["positional_choices"])
        lines.extend(
            [
                f"    {name})",
                f"      case \" {values} \" in *\" $prev \"*) return 0 ;; esac"
                if values
                else "      :",
                "      if [[ $cur == -* ]]; then",
                f"        COMPREPLY=( $(compgen -W {_shell_single(opts)} -- \"$cur\") )",
            ]
        )
        if positional:
            lines.append(
                f"      else COMPREPLY=( $(compgen -W {_shell_single(positional)} -- \"$cur\") )"
            )
        else:
            lines.append("      else COMPREPLY=( $(compgen -f -- \"$cur\") )")
        lines.extend(["      fi", "      return 0", "      ;;"])
    lines.extend(
        [
            "  esac",
            "  COMPREPLY=()",
            "  return 0",
            "}",
            "complete -F _clap_complete clap",
            "",
        ]
    )
    return "\n".join(lines)


def _zsh_option_specs(command):
    specs = []
    for option in command["options"]:
        help_text = _zsh_description(option["help"] or "option")
        for flag in option["flags"]:
            if option["takes_value"]:
                specs.append(f"'{flag}[{help_text}]:value:_files'")
            else:
                specs.append(f"'{flag}[{help_text}]'")
    return specs


def generate_zsh(commands):
    lines = [
        "#compdef clap",
        "# zsh completion for clap; generate with: clap completion zsh",
        "_clap() {",
        "  local -a commands",
        "  commands=(",
    ]
    for name, command in commands.items():
        lines.append(f"    '{name}:{_zsh_description(command['help'])}'")
    lines.extend(
        [
            "  )",
            "  if (( CURRENT == 2 )); then",
            "    _describe -t commands 'clap command' commands",
            "    return",
            "  fi",
            "  case $words[2] in",
        ]
    )
    for name, command in commands.items():
        lines.append(f"    {name})")
        if command["commands"]:
            nested_var = f"nested_{name}"
            lines.extend(
                [
                    f"      local -a {nested_var}",
                    f"      {nested_var}=(",
                ]
            )
            for nested_name, nested_command in command["commands"].items():
                lines.append(
                    f"        '{nested_name}:{_zsh_description(nested_command['help'])}'"
                )
            lines.extend(
                [
                    "      )",
                    "      if (( CURRENT == 3 )); then",
                    f"        _describe -t commands 'clap {name} command' {nested_var}",
                    "        return",
                    "      fi",
                    "      case $words[3] in",
                ]
            )
            for nested_name, nested_command in command["commands"].items():
                specs = _zsh_option_specs(nested_command)
                lines.append(f"        {nested_name})")
                lines.append("          _arguments " + " ".join(specs))
                lines.append("          ;;")
            lines.extend(["      esac", "      ;;"])
            continue
        specs = _zsh_option_specs(command)
        positional = command["positional_choices"]
        if positional:
            specs.append(f"'1:shell:({' '.join(positional)})'")
        else:
            specs.append("'*:file:_files'")
        lines.append("      _arguments " + " ".join(specs))
        lines.append("      ;;")
    lines.extend(["  esac", "}", "_clap \"$@\"", ""])
    return "\n".join(lines)


def generate_fish(commands):
    lines = ["# fish completion for clap; generate with: clap completion fish"]
    for name, command in commands.items():
        lines.append(
            "complete -c clap -f -n '__fish_use_subcommand' "
            f"-a {name} -d '{_fish_description(command['help'])}'"
        )
    lines.append(
        "complete -c clap -f -n '__fish_use_subcommand' -l version -d 'show version'"
    )
    for name, command in commands.items():
        if command["commands"]:
            nested = " ".join(command["commands"])
            lines.append(
                "complete -c clap -f -n '__fish_seen_subcommand_from "
                f"{name}; and not __fish_seen_subcommand_from {nested}' -a '{nested}'"
            )
            for nested_name, nested_command in command["commands"].items():
                condition = (
                    f"__fish_seen_subcommand_from {name}; and __fish_seen_subcommand_from {nested_name}"
                )
                for option in nested_command["options"]:
                    parts = [f"complete -c clap -n '{condition}'"]
                    for flag in option["flags"]:
                        if flag.startswith("--"):
                            parts.append(f"-l {flag[2:]}")
                        elif flag.startswith("-"):
                            parts.append(f"-s {flag[1:]}")
                    if option["requires_value"]:
                        parts.append("-r")
                    if option["help"]:
                        parts.append(f"-d '{_fish_description(option['help'])}'")
                    lines.append(" ".join(parts))
            continue
        for option in command["options"]:
            parts = [f"complete -c clap -n '__fish_seen_subcommand_from {name}'"]
            for flag in option["flags"]:
                if flag.startswith("--"):
                    parts.append(f"-l {flag[2:]}")
                elif flag.startswith("-"):
                    parts.append(f"-s {flag[1:]}")
            if option["requires_value"]:
                parts.append("-r")
            if option["help"]:
                parts.append(f"-d '{_fish_description(option['help'])}'")
            lines.append(" ".join(parts))
        if command["positional_choices"]:
            lines.append(
                "complete -c clap -f -n '__fish_seen_subcommand_from "
                f"{name}' -a '{' '.join(command['positional_choices'])}'"
            )
    lines.append("")
    return "\n".join(lines)


def _ps_escape(value):
    return value.replace("'", "''")


def generate_powershell(commands):
    """Native PowerShell completer driven by the same argparse metadata as
    the POSIX shells, so the Windows-first audience gets completion that
    cannot drift out of sync with the CLI surface."""
    entries = []
    for name in sorted(commands):
        command = commands[name]
        flags = sorted({flag for option in command["options"] for flag in option["flags"]})
        nested = sorted(command["commands"])
        positionals = sorted({str(p) for p in command["positional_choices"]})
        entries.append(
            "    '"
            + _ps_escape(name)
            + "' = @{ flags = @("
            + ", ".join("'" + _ps_escape(f) + "'" for f in flags)
            + "); nested = @("
            + ", ".join("'" + _ps_escape(n) + "'" for n in nested)
            + "); positionals = @("
            + ", ".join("'" + _ps_escape(p) + "'" for p in positionals)
            + ") }"
        )
    table = "\n".join(entries)
    names = ", ".join("'" + _ps_escape(n) + "'" for n in sorted(commands))
    return (
        "# powershell completion for clap; generate with: clap completion powershell\n"
        "# install once: clap completion powershell >> $PROFILE\n"
        "$script:ClapCommands = @{\n"
        + table
        + "\n}\n"
        + "$script:ClapNames = @(" + names + ")\n"
        + "Register-ArgumentCompleter -Native -CommandName clap -ScriptBlock {\n"
        + "    param($wordToComplete, $commandAst, $cursorPosition)\n"
        + "    $tokens = $commandAst.ToString() -split '\\s+' | Where-Object { $_ -ne '' }\n"
        + "    $rest = @($tokens | Select-Object -Skip 1)\n"
        + "    if ($rest.Count -gt 0 -and $rest[-1] -eq $wordToComplete) {\n"
        + "        if ($rest.Count -gt 1) { $rest = @($rest[0..($rest.Count - 2)]) } else { $rest = @() }\n"
        + "    }\n"
        + "    $candidates = @()\n"
        + "    if ($rest.Count -eq 0) {\n"
        + "        $candidates = $script:ClapNames\n"
        + "    } else {\n"
        + "        $command = $script:ClapCommands[$rest[0]]\n"
        + "        if ($null -ne $command) {\n"
        + "            if ($rest.Count -eq 1 -and $command.nested.Count -gt 0) {\n"
        + "                $candidates = @($command.nested) + @($command.flags)\n"
        + "            } else {\n"
        + "                $candidates = @($command.flags) + @($command.positionals)\n"
        + "            }\n"
        + "        }\n"
        + "    }\n"
        + "    $candidates | Where-Object { $_ -like \"$wordToComplete*\" } | ForEach-Object {\n"
        + "        [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterName', $_)\n"
        + "    }\n"
        + "}\n"
    )


def generate_completion(shell, parser, positional_extra=None):
    commands = completion_spec(parser)
    for cmd, extra in (positional_extra or {}).items():
        if cmd in commands:
            commands[cmd]["positional_choices"].extend(extra)
    if shell == "bash":
        return generate_bash(commands)
    if shell == "zsh":
        return generate_zsh(commands)
    if shell == "fish":
        return generate_fish(commands)
    if shell == "powershell":
        return generate_powershell(commands)
    raise ValueError(f"unsupported shell: {shell}")
