#!/usr/bin/env bash
# validate-sterile.sh [version] — prove the zero-setup claim in a sterile docker
# container: bare ubuntu, nothing but python+pip, install from PyPI, cold run.
# The output IS the launch evidence; run it per release and quote the timing.
set -euo pipefail
VERSION="${1:-$(python3 -c 'import json,urllib.request; print(json.load(urllib.request.urlopen("https://pypi.org/pypi/clap-compiler/json"))["info"]["version"])')}"
echo "sterile validation of clap-compiler==$VERSION in ubuntu:24.04"
SCRIPT=$(mktemp /tmp/sterile-XXXX.sh)
cat > "$SCRIPT" <<INNER
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null 2>&1
apt-get install -y -qq python3 python3-pip python3-venv ca-certificates >/dev/null 2>&1
python3 -m venv /tmp/v
/tmp/v/bin/pip install -q clap-compiler==$VERSION --no-cache-dir
echo "install ok: \$(/tmp/v/bin/clap --version)"
mkdir /tmp/proj && cd /tmp/proj
/tmp/v/bin/clap init hello >/dev/null && cd hello
echo "--- cold run, toolchain downloads itself:"
time /tmp/v/bin/clap run
INNER
docker run --rm -v "$SCRIPT:/test.sh" ubuntu:24.04 bash /test.sh
rm -f "$SCRIPT"
