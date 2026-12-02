# Turning Compiler Output into Editor Diagnostics

Editorial draft for ACCU Overload. Prepared with AI assistance. Review the draft and its examples before submitting it under your name.

A build ending with a nonzero exit code tells the editor that something went wrong. To take the developer to the failing line, the editor needs a file, a line number, and enough context to resolve the path. A test of a C/C++ editor integration should verify those details alongside the build result. A green test for a regular expression leaves plenty of room for an error marker to land in the wrong file.

## Begin with real formats

Here are three literal input examples from the CLAP VS Code extension’s parser test fixtures. They represent GCC/Clang-style output and the corresponding MSVC conventions.

```text
/workspace/main.c:3:7: error: expected ';' after expression
src/util.h:4: note: expanded from macro
C:\src\main.c(3,7): error C2065: 'missing': undeclared identifier
```

The first record has a location, a severity and a message. The second has no column, so the parser defaults to column one. The third adds a diagnostic code, which the CLAP extension preserves in the message. The Windows drive letter is part of the path and contains a colon of its own. Even in the colon-delimited format, splitting the line at every colon would damage paths or messages.

The parser strips ANSI escape sequences before matching input lines. Otherwise, the bytes that colour `fatal error` can interrupt the text that the parser expects to see. It normalizes `fatal error` to an error and preserves the distinctions between an error, a warning and a note. It rejects non-positive source positions. A linker line like `/usr/bin/ld: undefined reference` still matters to the build, but the fixture verifies that the parser produces no file diagnostic for that line. The terminal output remains the place to look for failures that lack a source location.

## Resolve paths in the context of the command

Source coordinates in compiler messages are normally one-based. VS Code positions are zero-based. Keep the compiler coordinate intact in the parsed record, then translate at the point where the record becomes an editor diagnostic. A unit test can assert the parsed value, and an integration test can inspect the diagnostic range. Those checks catch different off-by-one errors.

Relative paths depend on which directory the compiler used. In a workspace with `client/src/main.cpp` and `server/src/main.cpp`, a record for `src/main.cpp` is ambiguous on its own. Keep the command’s working directory with the run that produced the diagnostics. Capture that directory when the command starts, before the developer has a chance to switch to a different editor tab. Store diagnostic state per root so a second build does not discard the first root’s results.

## Exercise the hand-offs

The CLAP tests approach the integration at three levels. The parser fixtures cover plain text, coloured output, missing columns, ignored lines and MSVC codes. A VS Code extension-host test can supply controlled output from a fake executable and verify that the extension publishes diagnostics with the expected location. The multi-root test exercises concurrent builds and verifies that both roots retain their diagnostics. A separate host test uses the real CLI to check build, test, run and workspace configuration in a temporary project.

The distinction matters when narrowing down a failure. If a parser test passes and the extension-host test fails, inspect path resolution and range conversion first. If the fake executable tests pass and a real build fails, capture the first complete line that the compiler emitted and record its command and working directory. The real output might add a format that the existing fixtures never represented.

## Know what the interface can express

A line-oriented parser exposes the fields it recognizes. It has no structured relationship between a primary error and a later macro expansion note, and a text column may have a different unit from an editor column when Unicode or tabs are involved. Further work could associate notes with primary diagnostics or add compiler-specific structured output where practical. In the meantime, keeping the complete build output available gives developers a way to inspect anything the Problems panel omits.

A compact review checklist for the next editor integration is to compile a file with an intentional error, click through from the resulting diagnostic, repeat with a file whose path contains spaces, and build two roots with identically named files. Then trigger a linker failure and make sure the full failure is visible even when there is no source marker. These scenarios keep the test focused on what the developer sees.

## Sources

- [CLAP parser and test fixtures](https://github.com/BRATAN-CORP/clap/tree/main/editors/vscode)
- [VS Code API reference for diagnostic and position types](https://code.visualstudio.com/api/references/vscode-api)
