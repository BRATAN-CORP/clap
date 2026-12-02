## Generate editor configuration once

**CLAP: Write Workspace Configuration** creates or conservatively merges:

- `.vscode/tasks.json`
- `.vscode/c_cpp_properties.json`
- `.vscode/extensions.json`
- `.vscode/settings.json`

The build command also writes `compile_commands.json`, which the Microsoft C/C++ extension can use for IntelliSense.
