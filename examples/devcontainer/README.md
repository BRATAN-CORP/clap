# CLAP in a dev container / GitHub Codespaces

The `.devcontainer` flow for a C++ project usually means maintaining a Docker
image with a compiler inside it. With CLAP the container needs nothing but
Python — the compiler toolchain downloads itself into the user cache on the
first build, pinned and SHA-256-verified.

## Use it

1. Copy `devcontainer.json` into `.devcontainer/devcontainer.json` in your repo.
2. Reopen in container (VS Code) or create a codespace.
3. `clap init hello` / `clap run` — it just works. First build downloads the
   pinned toolchain (about a minute); everything after that is instant.

The whole point: your project's build environment is now reproducible from a
3-line JSON file, and nobody maintains a compiler image.

## Validation

Verified in docker against the exact image referenced above
(`mcr.microsoft.com/devcontainers/python:3.12` + `pip install clap-compiler`):
`clap init` + `clap run` prints "Hello from CLAP". The VS Code extension
listed in `customizations` installs automatically in Codespaces/devcontainer
sessions from the Marketplace.
