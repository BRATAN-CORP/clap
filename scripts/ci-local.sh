#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

python -m ruff check src tests
python -m pytest -q
python -m build --wheel --outdir /tmp/clap-local-dist . >/dev/null
bash packaging/debian/build-deb.sh /tmp/clap-local-dist/deb >/dev/null
test -f /tmp/clap-local-dist/deb/clap-compiler_*_all.deb
bash -n packaging/aur/PKGBUILD
python scripts/benchmark.py --repetitions 1 --format json >/dev/null

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cat > "$work/main.c" <<'C'
#include <stdio.h>
int main(void){puts("local-ci");return 0;}
C
python -m clap_compiler.cli run "$work/main.c" --system --offline --output "$work/main" --json >/dev/null
python -m clap_compiler.cli build "$work/main.c" --system --offline --check --output "$work/main" --json >/dev/null
echo "local CI checks passed"
