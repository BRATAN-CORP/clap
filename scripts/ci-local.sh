#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

distdir="$(mktemp -d)"
work="$(mktemp -d)"
trap 'rm -rf "$distdir" "$work"' EXIT

python -m ruff check src tests scripts
python -m py_compile scripts/validate_platform.py
python -m pytest -q
python -m build --wheel --outdir "$distdir/wheel" . >/dev/null
bash packaging/debian/build-deb.sh "$distdir/deb" >/dev/null
compgen -G "$distdir/deb/clap-compiler_*_all.deb" >/dev/null
bash -n packaging/aur/PKGBUILD
python scripts/benchmark.py --repetitions 1 --format json >/dev/null

cat > "$work/main.c" <<'C'
#include <stdio.h>
int main(void){puts("local-ci");return 0;}
C
python -m clap_compiler.cli run "$work/main.c" --system --offline --output "$work/main" --json >/dev/null
python -m clap_compiler.cli build "$work/main.c" --system --offline --check --output "$work/main" --json >/dev/null
echo "local CI checks passed"
