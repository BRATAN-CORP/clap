#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
outdir="${1:-$root/dist/deb}"
version="$(sed -n 's/^version = "\(.*\)"/\1/p' "$root/pyproject.toml" | head -1)"
if [[ -z "$version" ]]; then
  echo "could not read package version" >&2
  exit 1
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
python3 -m build --wheel --outdir "$work/dist" "$root" >/dev/null
wheel="$(find "$work/dist" -name 'clap_compiler-*.whl' -print -quit)"
if [[ -z "$wheel" ]]; then
  echo "wheel was not built" >&2
  exit 1
fi

pkg="$work/package"
mkdir -p "$pkg/DEBIAN" "$pkg/usr/bin" "$pkg/usr/lib/python3/dist-packages" "$pkg/usr/share/doc/clap-compiler"
python3 - "$wheel" "$pkg/usr/lib/python3/dist-packages" <<'PY'
import sys
import zipfile

with zipfile.ZipFile(sys.argv[1]) as archive:
    archive.extractall(sys.argv[2])
PY
cat > "$pkg/usr/bin/clap" <<'SCRIPT'
#!/bin/sh
exec python3 -m clap_compiler "$@"
SCRIPT
chmod 755 "$pkg/usr/bin/clap"
cp "$root/LICENSE" "$pkg/usr/share/doc/clap-compiler/copyright"
cat > "$pkg/DEBIAN/control" <<CONTROL
Package: clap-compiler
Version: $version
Section: devel
Priority: optional
Architecture: all
Maintainer: Miroslav Lavrov <149431165+miroslavrov@users.noreply.github.com>
Depends: python3 (>= 3.11), cmake, ninja-build
Description: zero-setup C/C++ compiler frontend
 CLAP bootstraps a pinned, checksum-verified compiler toolchain and
 provides a small command-line interface for direct and CMake builds.
CONTROL

mkdir -p "$outdir"
artifact="$outdir/clap-compiler_${version}_all.deb"
dpkg-deb --build "$pkg" "$artifact" >/dev/null
echo "$artifact"
