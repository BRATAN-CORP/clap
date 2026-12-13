#!/usr/bin/env python3
"""Re-pin PyPI drafts, user-facing examples and the portable winget ZIP.

Usage: python scripts/update_packaging_pins.py VERSION [--zip-sha256 HEX]

Use the same PyPI updater as release builds, then refresh winget from the
published portable ZIP and run the offline consistency tests. No publication.
"""

import argparse
import hashlib
import re
import subprocess
import sys
import urllib.request

if __package__:
    from . import update_packaging
else:
    import update_packaging


def portable_url(version):
    return f"https://github.com/BRATAN-CORP/clap/releases/download/v{version}/clap-portable.zip"


def portable_zip_sha256(version):
    digest = hashlib.sha256()
    with urllib.request.urlopen(portable_url(version), timeout=120) as response:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def update(version, artifacts, zip_sha):
    if not re.fullmatch(r"[a-fA-F0-9]{64}", zip_sha):
        raise ValueError("expected a 64-digit portable ZIP SHA-256 digest")

    # Stage every winget field before writing. A stale URL used to survive
    # every repin after v0.50.0 while PackageVersion and the checksum changed.
    edits = {}
    manifests = update_packaging.ROOT / "packaging" / "winget" / "manifest"
    installer = manifests / "BratanCorp.CLAPCompiler.installer.yaml"
    for manifest in sorted(manifests.glob("*.yaml")):
        text = manifest.read_text(encoding="utf-8")
        fields = {"PackageVersion": version}
        if manifest == installer:
            fields["InstallerUrl"] = portable_url(version)
            fields["InstallerSha256"] = zip_sha.upper()
        for key, value in fields.items():
            text, count = re.subn(
                rf"^([ \t]*{key}:[ \t]*)\S+[ \t]*$",
                lambda match: match[1] + value, text, flags=re.MULTILINE,
            )
            if count != 1:
                raise ValueError(f"{manifest}: expected one {key}, found {count}")
        edits[manifest] = text
    if installer not in edits:
        raise ValueError(f"missing winget installer manifest: {installer}")

    update_packaging.update(version, artifacts)
    for manifest, text in edits.items():
        manifest.write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("--zip-sha256", default=None)
    args = parser.parse_args()
    version = args.version
    artifacts = update_packaging.fetch_artifacts(version)
    zip_sha = args.zip_sha256 if args.zip_sha256 is not None else portable_zip_sha256(version)
    update(version, artifacts, zip_sha)
    for name in ("wheel", "sdist"):
        print(name, artifacts[name]["digests"]["sha256"])
    print("zip  ", zip_sha)

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_packaging_manifests.py", "-x", "-q"],
        cwd=update_packaging.ROOT, capture_output=True, text=True,
    )
    print(result.stdout.strip().splitlines()[-1] if result.stdout.strip() else result.stderr.strip()[-200:])
    if result.returncode != 0:
        print(result.stdout[-1500:], file=sys.stderr)
        raise SystemExit("packaging manifest tests failed after re-pinning")
    print(f"all packaging manifests pinned to {version}")


if __name__ == "__main__":
    main()
