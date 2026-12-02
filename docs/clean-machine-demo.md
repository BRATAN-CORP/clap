# Try a first C/C++ build on Windows

Can a fresh Windows x64 installation with Python build C, C++, and a small
CMake project without installing a compiler, CMake, or Ninja by hand?

Download this repository's source ZIP or clone it. From the extracted or cloned
folder, open PowerShell and run:

```powershell
.\scripts\clean-machine-demo.ps1
```

The demo requires Python 3.9 or newer and internet access. It installs CLAP
0.42.0 from PyPI into a temporary virtual environment and downloads the pinned
Zig toolchain into an empty CLAP cache. It builds and runs three small programs,
then removes the temporary environment and build files.

```text
C compile probe: ok
CPP compile probe: ok
hello from C
hello from C++
hello from CMake
Windows first-run demo passed.
```

An earlier run with CLAP 0.36.0 on an existing Windows machine passed the
compiler probes and direct C/C++ runs and built the CMake example. A fresh
Windows VM is needed to test the OS-level setup claim. This demo covers small
projects and does not test MSVC-specific dependencies or Windows SDK workflows.

If you try it, report your Windows build, Python version, whether you started
from a fresh VM, and the first failing command or final success line. Redact
usernames and private paths from logs.
