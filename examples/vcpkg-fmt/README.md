# vcpkg fmt example

This example uses the `fmt` library from a vcpkg installation. CLAP does not install vcpkg packages for you; it wires an existing vcpkg tree into direct and CMake builds.

```bash
git clone https://github.com/microsoft/vcpkg.git ~/vcpkg
~/vcpkg/bootstrap-vcpkg.sh   # use bootstrap-vcpkg.bat on Windows
~/vcpkg/vcpkg install fmt:x64-linux   # use your platform triplet

cd examples/vcpkg-fmt
clap run --vcpkg-root ~/vcpkg --vcpkg-triplet x64-linux
clap deps --vcpkg-root ~/vcpkg --vcpkg-triplet x64-linux
```

For manifest-mode projects, keep `vcpkg.json` beside your project and use the CMake workflow; this example intentionally demonstrates the smaller direct-build include/library wiring.
