#!/usr/bin/env bash
# Validate Linux-compatible packaging drafts in clean Docker containers.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

usage() {
    cat <<'USAGE'
Usage: scripts/validate-packaging-docker.sh [aur|nix|all]

Runs packaging validation in clean Docker containers. Docker must already be
installed and usable. Set CLAP_DOCKER_CACHE_VOLUME to a Docker volume name to
reuse the private Zig cache across Nix compile validations.
USAGE
}

require_docker() {
    if ! command -v docker >/dev/null 2>&1; then
        echo "docker is required for packaging container validation" >&2
        exit 2
    fi
    docker info >/dev/null
}

validate_aur() {
    local work script
    work=$(mktemp -d)
    script="$work/validate-aur.sh"
    cat >"$script" <<'AUR'
#!/usr/bin/env bash
set -eux
pacman -Syu --noconfirm --needed base-devel python python-build python-installer python-setuptools python-wheel cmake ninja git gcc
useradd -m builder
cp /repo/packaging/aur/PKGBUILD /home/builder/PKGBUILD
chown builder:builder /home/builder/PKGBUILD
su builder -c 'cd /home/builder && makepkg -f --nodeps'
pacman -U --noconfirm /home/builder/clap-compiler-*.pkg.tar.zst
version=$(sed -n 's/^pkgver=//p' /repo/packaging/aur/PKGBUILD | head -n 1)
test "$(clap --version)" = "clap $version"
tmp=$(mktemp -d)
printf '#include <stdio.h>\nint main(void){puts("aur-ok");return 0;}\n' > "$tmp/main.c"
clap run "$tmp/main.c" --system --compiler gcc --output "$tmp/main" --json > "$tmp/result.json"
grep -q aur-ok "$tmp/result.json"
echo aur-validation-pass
AUR
    docker run --rm \
        -v "$ROOT:/repo:ro" \
        -v "$script:/validate-aur.sh:ro" \
        archlinux:latest bash /validate-aur.sh
    rm -rf "$work"
}

validate_nix() {
    local work script cache_args
    work=$(mktemp -d)
    script="$work/validate-nix.sh"
    cat >"$script" <<'NIX'
#!/usr/bin/env sh
set -eux
nix-build -E 'with import <nixpkgs> {}; callPackage /repo/packaging/nix/package.nix {}' -o /tmp/clap-result
test "$(/tmp/clap-result/bin/clap --version)" = "clap $CLAP_EXPECTED_VERSION"
/tmp/clap-result/bin/clap doctor --json >/tmp/doctor.json 2>/dev/null || true
grep -q '"cmake": "/nix/store' /tmp/doctor.json
grep -q '"ninja": "/nix/store' /tmp/doctor.json
tmp=$(mktemp -d)
printf '#include <stdio.h>\nint main(void){puts("nix-ok");return 0;}\n' > "$tmp/main.c"
/tmp/clap-result/bin/clap run "$tmp/main.c" --output "$tmp/main" --json > "$tmp/result.json"
grep -q nix-ok "$tmp/result.json"
echo nix-validation-pass
NIX
    cache_args=()
    if [ -n "${CLAP_DOCKER_CACHE_VOLUME:-}" ]; then
        cache_args=(-v "$CLAP_DOCKER_CACHE_VOLUME:/root/.cache/clap")
    fi
    local version
    version=$(sed -n 's/^  version = "\([^"]*\)";/\1/p' "$ROOT/packaging/nix/package.nix" | head -n 1)
    docker run --rm \
        -e CLAP_EXPECTED_VERSION="$version" \
        -v "$ROOT:/repo:ro" \
        -v "$script:/validate-nix.sh:ro" \
        "${cache_args[@]}" \
        nixos/nix:latest sh /validate-nix.sh
    rm -rf "$work"
}

mode=${1:-all}
case "$mode" in
    -h|--help)
        usage
        exit 0
        ;;
    aur|nix|all)
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac

require_docker
if [ "$mode" = aur ] || [ "$mode" = all ]; then
    validate_aur
fi
if [ "$mode" = nix ] || [ "$mode" = all ]; then
    validate_nix
fi
