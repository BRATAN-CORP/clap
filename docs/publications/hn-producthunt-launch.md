# Launch materials — Hacker News & Product Hunt

Drafts prepared with AI assistance. Every word needs your voice pass before posting — HN especially punishes anything that smells like marketing copy. Timing suggestion: Tuesday-Thursday, ~14:00-16:00 UTC for HN; PH launches are midnight PST.

---

## Hacker News — Show HN

**Title options (pick one, keep it flat):**

1. `Show HN: CLAP – compile C/C++ with nothing but pip, no compiler install`
2. `Show HN: CLAP – zero-setup C/C++ toolchain that cross-compiles out of the box`
3. `Show HN: I got tired of "install MinGW first" – CLAP builds C/C++ with just pip`

(Option 3 is the most HN-native: personal itch, no adjectives. Option 1 is the safest.)

**First comment (post immediately yourself — this is the HN convention):**

```
Hi HN — author here. The itch: every time I set up a clean machine or a
student's laptop, compiling a hello-world in C++ cost the whole evening —
Visual Studio gigabytes on Windows, or MinGW PATH surgery.

CLAP is not a compiler. It downloads a pinned, hash-verified zig toolchain
(zig cc — real clang) into the user cache and drives it. First run fetches
the toolchain, everything after that is offline-capable.

What I think is actually interesting beyond the zero-setup part:

- Cross-compilation is one flag: windows-x86_64, linux-arm64-musl (fully
  static, zero-dependency binaries), macos-*. On Linux with qemu-user the
  foreign binaries actually execute in place.
- Dependencies pin by URL+sha256 in clap.toml; compiled libraries
  (sqlite3.c, cJSON.c) build into your project with zero flags. There's a
  curated hash-verified registry for the common ones (clap add doctest).
- It's honest about what it isn't: not a package manager, and libraries
  with real build systems go through pkg-config or their own cmake.

Happy to answer anything. The docs site has live terminal recordings of
every claim, because I don't believe build-tool marketing either.
```

**Anticipated HN objections — pre-written honest answers:**

- *"zig cc already does this"* → Yes, and CLAP is deliberately thin over it. The value is pin/cache/verify, dependency workflow, test/coverage/CI integration, and the same command set on every OS — not hiding zig, distributing it sanely.
- *"Yet another build system"* → It's a frontend, not a build system. Ninja/CMake do the building; CLAP owns toolchain provisioning and the zero-config path. cmake projects are driven as cmake projects.
- *"Downloading a compiler binary is a security nightmare"* → Every artifact is sha256-pinned and verified before use; the curated registry re-verifies downloads against the pin at add time. Same trust model as rustup, minus the custom installer.
- *"Why Python?"* → Because pip is the only thing already present on all three OSes. The compiler itself never touches Python at runtime.

---

## Product Hunt

**Tagline (60 chars max):**
`Compile C/C++ with nothing but pip — zero setup, any OS`

**Description (260 chars):**
```
CLAP builds and runs C/C++ on a completely clean machine. No Visual Studio,
no MinGW, no Xcode — it bootstraps a pinned, hash-verified toolchain and
just works. Cross-compile to Windows/Linux/macOS/wasm with one flag.
```

**First comment draft** — same spirit as HN but shorter; lead with the Windows pain since PH skews less unixy.

**Gallery assets needed:**
- [ ] Hero montage mp4 (already at docs/assets/clap-demo.mp4 — 103s, may want a 30s cut for PH)
- [ ] 3-4 stills: coldstart frame, cjson add frame, crossrun frame, windows powershell frame
- [ ] The habr-cover.png works as a gallery card too

---

## Awesome-list submission audit

Checked against typical awesome-cpp / awesome-cmake requirements:

- [x] MIT license in repo root
- [x] CI badge green on main
- [x] README with clear description, install, usage
- [x] Actively maintained (releases through 0.56.0)
- [x] Tests in CI on 3 OSes
- [ ] Most lists want the project to be ~3-6 months old or broadly adopted before accepting — READ each list's CONTRIBUTING before submitting; a premature PR gets the project remembered negatively
- [ ] awesome-cpp uses PR format `Name - description. [link]` — draft ready below

**awesome-cpp PR line draft:**
```
- [CLAP](https://github.com/BRATAN-CORP/clap) - Zero-setup C/C++ compiler frontend: builds on a clean machine with nothing but pip, cross-compiles out of the box. [MIT]
```

**Do not submit yet** — let the project accumulate some organic age/stars first. Target window: after the habr + dev.to articles land, not before.
