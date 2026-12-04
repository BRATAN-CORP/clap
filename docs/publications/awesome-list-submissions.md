# Awesome-list submissions — prepared drafts (NOT submitted yet)

Status: draft prepared 2026-12-04. Do not submit without the owner's explicit go — publication is credential/identity-sensitive outreach. Each list wants one PR per suggestion, authored by the human owner, from his own account.

## awesome-c (inputsh/awesome-c)

Section: `## Build Systems` — appended at the bottom of the category per the contribution guidelines.

Entry (exact format per CONTRIBUTING.md — simple description, ends with a period, license linked):

```
* [CLAP](https://github.com/BRATAN-CORP/clap) - Zero-setup C/C++ compiler frontend: one pip install brings a hash-pinned clang toolchain, cargo-style build/run/test, and one-word hash-verified dependencies. [`MIT`](https://github.com/BRATAN-CORP/clap/blob/main/LICENSE)
```

PR title suggestion: `Add CLAP to Build Systems`

PR body suggestion:

```
CLAP is a zero-setup compiler frontend for C and C++: a single `pip install clap-compiler` brings a SHA-256-pinned clang/zig toolchain into the user cache — no Visual Studio, MinGW, or Xcode install — and adds cargo-style workflows (build/run/test/watch), cross-compilation profiles, and one-word dependencies pinned by hash (`clap add sqlite`, or `clap add owner/repo@tag` for any GitHub repository).

It is MIT-licensed, tested on Linux/Windows/macOS in CI, and documented at https://bratan-corp.github.io/clap/ with recorded terminal demos.

Added at the bottom of Build Systems per the contribution guidelines.
```

## awesome-cpp (fffaraz/awesome-cpp)

Section: `## Build Systems` (line ~1526). Same entry text; check the list's own CONTRIBUTING for ordering — awesome-cpp sorts alphabetically inside sections in most categories, in which case CLAP goes between existing C entries rather than at the bottom.

PR title: `Add CLAP to Build Systems`

## Other candidate lists (evaluate before submitting)

- **awesome-zig** — CLAP is not a zig project (it merely uses zig's clang as the pinned toolchain); listing there is arguably off-topic. Skip unless a "tools using zig" category exists.
- **awesome-c-cpp (cpp-taskflow style aggregators)** — lower signal; prioritize the two canonical lists above.
- **python awesome** — wrong audience despite the pip distribution.

## Timing note

Submit after the outreach wave starts (habr/dev.to/reddit), not before: list maintainers occasionally check project vitality, and incoming traffic concentration helps. The repo is already in the state maintainers look for: CI badges, license, real docs, recorded demos, active releases.
