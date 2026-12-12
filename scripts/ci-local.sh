#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

distdir="$(mktemp -d)"
work="$(mktemp -d)"
trap 'rm -rf "$distdir" "$work"' EXIT

python -m ruff check src tests scripts
python scripts/check_doc_parity.py
python -m py_compile scripts/validate_platform.py
python -m pytest -q -n auto
python -m build --wheel --outdir "$distdir/wheel" . >/dev/null
bash packaging/debian/build-deb.sh "$distdir/deb" >/dev/null
compgen -G "$distdir/deb/clap-compiler_*_all.deb" >/dev/null
bash -n packaging/aur/PKGBUILD
python scripts/benchmark.py --repetitions 1 --format json >/dev/null

if ! command -v npm >/dev/null 2>&1; then
    for node_bin in "$HOME/.local/node24/bin" "$HOME/.local/node/bin"; do
        if [ -x "$node_bin/npm" ]; then
            export PATH="$node_bin:$PATH"
            break
        fi
    done
fi

if command -v npm >/dev/null 2>&1; then
    (cd editors/vscode && npm ci --ignore-scripts >/dev/null && npm test >/dev/null)
    if [ -z "${CLAP_SKIP_VSCODE_HOST:-}" ] && command -v xvfb-run >/dev/null 2>&1; then
        (cd editors/vscode && xvfb-run -a npm run test:extension-host >/dev/null && xvfb-run -a npm run test:extension-host-multiroot >/dev/null)
    else
        echo "xvfb-run not found or CLAP_SKIP_VSCODE_HOST set; skipping VS Code extension-host validation"
    fi
else
    echo "npm not found; skipping VS Code extension compile/tests"
fi

cat > "$work/main.c" <<'C'
#include <stdio.h>
int main(void){puts("local-ci");return 0;}
C
python -m clap_compiler.cli run "$work/main.c" --system --offline --output "$work/main" --json >/dev/null
python -m clap_compiler.cli build "$work/main.c" --system --offline --check --output "$work/main" --json >/dev/null
echo "local CI checks passed"
