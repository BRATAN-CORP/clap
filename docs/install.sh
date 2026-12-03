#!/bin/sh
# CLAP installer — rustup-style one-liner:
#   curl -fsSL https://bratan-corp.github.io/clap/install.sh | sh
# Prefers pipx, falls back to pip --user, then to a dedicated venv.
set -eu

echo "Installing CLAP (clap-compiler)..."

if command -v pipx >/dev/null 2>&1; then
    pipx install clap-compiler --force 2>/dev/null || pipx install clap-compiler
elif command -v python3 >/dev/null 2>&1 && python3 -m pip --version >/dev/null 2>&1; then
    python3 -m pip install --user --upgrade clap-compiler 2>/dev/null \
        || python3 -m pip install --user --upgrade --break-system-packages clap-compiler
else
    echo "No python3+pip found; please install Python 3.10+ first." >&2
    exit 1
fi

if command -v clap >/dev/null 2>&1; then
    clap --version
else
    # pip --user scripts may be off-PATH; point at the usual spots
    for d in "$HOME/.local/bin" "$HOME/Library/Python"/3*/bin; do
        if [ -x "$d/clap" ]; then
            echo "NOTE: add $d to your PATH."
            "$d/clap" --version
            break
        fi
    done
fi

echo ""
echo "Done. Try:  clap init hello && cd hello && clap run"
echo "The first build downloads the pinned compiler — everything after is instant."
