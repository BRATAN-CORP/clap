# How to keep C++ builds and IntelliSense aligned in VS Code on Windows

Editorial draft for CODE Magazine. Prepared with AI assistance. A Windows check in a fresh Python environment confirmed that CLAP 0.43.0 generated the workspace settings, compiled `main.cpp` with private Zig and produced a `compile_commands.json` entry for that source file. The editor walkthrough still needs fresh screenshots.

There are two places a Windows C++ project can learn how to compile a source file. The build system has the compiler invocation it actually runs. IntelliSense has its own configuration for parsing the same file. If one sees a project macro that the other is missing, the editor can flag working code or silently accept code that the build rejects. A compilation database gives the editor a way to reuse the flags that came from the build.

## Create a small workspace

In PowerShell, with a Python environment available, install the CLAP command line tool and initialize a C++ project. CLAP is an open-source build frontend. The VS Code extension is installed separately and calls the configured CLI executable.

```powershell
python -m pip install 'clap-compiler==0.43.0'
clap init hello --template cpp
Set-Location hello
clap bootstrap
clap vscode
```

`clap bootstrap` prepares a pinned, hash-verified Zig toolchain in the user cache. `clap vscode` writes a build task and configures Microsoft’s C/C++ extension to read `${workspaceFolder}/compile_commands.json`. Open the `hello` folder in VS Code. Install Microsoft’s C/C++ extension for IntelliSense and the CLAP Compiler extension for its commands and diagnostics. If CLAP Compiler cannot find the CLI, set `clap.executablePath` to its full path. Find that path in PowerShell with `(Get-Command clap).Source`.

## Follow a flag from the build to the editor

From the Command Palette, run **Tasks: Run Task** and select the generated **CLAP: Build** task. Verify that `compile_commands.json` exists in the workspace. Locate the entry for the source file you are editing and inspect its compiler flags. The `directory` field provides the working directory. Each compilation entry describes one translation unit.

As an exercise, look for a project-specific include path or macro in that record. If you change the project’s build settings, rebuild and inspect the updated record before diagnosing an IntelliSense problem. This is especially useful for an existing CMake project. CMake puts the compilation database in its build directory, so point the C/C++ configuration at the database for the build directory you intend to use. When changing presets, check that the editor configuration follows the selected build directory.

## Check that errors arrive at the right line

Introduce a syntax error in the sample source, then run **CLAP: Build** from the Command Palette using the CLAP extension. Open Problems and click the compiler entry to jump to its location. Restore the original source and run a clean build. If an error has no source position, inspect the full build output. Compiler messages in the terminal and diagnostics in Problems help at different stages of debugging.

For a workspace with several roots, check the file path and root before changing any global setting. The extension’s Palette commands use the folder of the active editor when it belongs to a root. Each workspace root can point IntelliSense to its own database. This prevents the flags for one CMake configuration from silently becoming the editor settings for another project.

## References

- [CLAP compilation database documentation](https://github.com/BRATAN-CORP/clap/blob/main/docs/COMPILE_COMMANDS.md)
- [CLAP Compiler in the VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=bratan-corp.clap-compiler)
- [Microsoft C/C++ configuration reference](https://code.visualstudio.com/docs/cpp/customize-cpp-settings)
