# vcpkg manifest-mode fmt example

This example demonstrates the normal vcpkg manifest workflow through CLAP's CMake backend. CLAP does not bootstrap vcpkg or vendor dependencies; it passes an existing vcpkg toolchain file and triplet to CMake. Because `vcpkg.json` is present, vcpkg manifest mode installs `fmt` into the project-local `vcpkg_installed` tree during configure.

Prepare vcpkg once:

```bash
git clone https://github.com/microsoft/vcpkg.git ~/vcpkg
~/vcpkg/bootstrap-vcpkg.sh   # use bootstrap-vcpkg.bat on Windows
```

Then configure, build, and test:

```bash
cd examples/vcpkg-manifest-fmt
clap test . --vcpkg-root ~/vcpkg --vcpkg-triplet x64-linux
```

Use the triplet appropriate for the machine, such as `x64-windows` or `arm64-osx`. `VCPKG_ROOT` and `VCPKG_DEFAULT_TRIPLET` also work; committed project files intentionally do not hard-code a user-specific vcpkg location. Native validation showed two real vcpkg prerequisites: macOS/Linux machines generally need `pkg-config` installed for vcpkg package fixup, and the `x64-windows` triplet requires Visual Studio Build Tools/MSVC even when CLAP itself uses Zig. Manifest dependencies are installed below the CMake build directory (for example `build/vcpkg_installed`), not committed to the source tree.

CLAP's role here is intentionally small: compiler/toolchain selection, vcpkg toolchain injection, CMake/Ninja orchestration, structured output, and CTest execution. Dependency acquisition remains vcpkg's responsibility.
