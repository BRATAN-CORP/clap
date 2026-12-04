# Real-world builds

CLAP is a thin frontend over a real compiler toolchain, so it compiles real
C/C++ codebases without project-specific porting. Every example below was run
end to end on a clean checkout — no build system files, no configuration, no
system compiler.

## SQLite — the most deployed database in the world

The [SQLite amalgamation](https://www.sqlite.org/download.html) is a single
translation unit of about 260,000 lines plus a shell. Two files, one command:

```console
$ unzip sqlite-amalgamation-3500400.zip
$ clap build sqlite-amalgamation-3500400/sqlite3.c sqlite-amalgamation-3500400/shell.c -o sqlite3 --profile release
Checking and building 2 source file(s) with zig...
Built ./sqlite3 with zig (private)
```

Roughly 18 seconds on an 8-core Linux VM, cold cache. The result is a working
database shell:

```console
$ echo 'CREATE TABLE t(x); INSERT INTO t VALUES (42); SELECT * FROM t;' | ./sqlite3 test.db
42
$ ./sqlite3 --version
3.50.4 2025-07-30 ...
```

No `configure`, no `Makefile`, no Tcl — the pinned toolchain already provides
everything the amalgamation needs.

## Lua — a complete language interpreter

Lua ships as plain C89 sources with a hand-written Makefile. CLAP does not
need the Makefile:

```console
$ tar xzf lua-5.4.8.tar.gz && cd lua-5.4.8/src
$ clap build lapi.c lauxlib.c lbaselib.c lcode.c lcorolib.c lctype.c ldblib.c \
    ldebug.c ldo.c ldump.c lfunc.c lgc.c linit.c liolib.c llex.c lmathlib.c \
    lmem.c loadlib.c lobject.c lopcodes.c loslib.c lparser.c lstate.c \
    lstring.c lstrlib.c ltable.c ltablib.c ltm.c lua.c lundump.c lutf8lib.c \
    lvm.c lzio.c -o lua --profile release
Checking and building 34 source file(s) with zig...
Built ./lua with zig (private)
```

About 4 seconds, incremental rebuilds are near-instant thanks to the object
cache. The interpreter runs immediately:

```console
$ ./lua -e 'print("lua says: "..(2+3))'
lua says: 5
```

The adoption path works too — point `clap init --adopt` at an unpacked release
tree and it writes only clap.toml around the discovered sources. One edit is
needed for Lua specifically because the tree ships two entry points (lua.c for
the interpreter, luac.c for the compiler); adopt warns about exactly that since
0.72. Verified against lua-5.4.7 end to end: 33 sources, zero flags, and the
result runs real Lua:

```console
$ clap init --adopt .   # then remove src/luac.c from sources
$ clap build
Checking and building 33 source file(s) with zig...
Built ./lua-5.4.7 with zig (private)
$ ./lua-5.4.7 -e "print('hello from lua', 2^10, string.format('%.3f', math.pi))"
hello from lua	1024.0	3.142
$ ./lua-5.4.7 -v
Lua 5.4.7  Copyright (C) 1994-2024 Lua.org, PUC-Rio
```

## What this demonstrates

- **No per-project setup** — if it is C or C++, `clap build` compiles it.
- **Real optimization** — `--profile release` passes `-O2` class flags to the
  pinned Clang-based toolchain; these are production binaries, not toys.
- **Reproducibility** — the same pinned Zig/Clang version builds these
  projects bit-for-bit the same way on Windows, Linux, and macOS hosts.
- **Cross-compilation** — add `--profile windows-x86_64` and the same command
  produces a Windows `.exe` of SQLite or Lua from a Linux or macOS host.

Projects with their own generated build systems (autotools, CMake) can still
be driven through `clap build --backend cmake` where a project ships a
`CMakeLists.txt` — see [the CMake examples](../examples/cmake/).
