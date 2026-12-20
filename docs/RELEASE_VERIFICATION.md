---
layout: doc
title: Release verification
---

# Release verification

CLAP release artifacts are ordinary PyPI source/wheel files mirrored as GitHub release assets. Users and downstream packagers should verify the exact artifact they install rather than trusting a filename or release page alone.

## Verify a downloaded artifact

Download the desired wheel or source archive from either PyPI or the matching GitHub release, then compare SHA-256 hashes. For `0.225.0`, the published hashes are:

```text
7d7875391973a887fb989e64e8eb916d2a7bc26dc9ae97f6c41a1caad44c4a47  clap_compiler-0.225.0-py3-none-any.whl
9d39b46a37f8b962e0cb28797688d56d109734183f9797f1f024d0554b16a4da  clap_compiler-0.225.0.tar.gz
```

On Linux/macOS:

```bash
sha256sum clap_compiler-0.225.0-py3-none-any.whl
```

On Windows PowerShell:

```powershell
Get-FileHash .\clap_compiler-0.225.0-py3-none-any.whl -Algorithm SHA256
```

The GitHub release workflow downloads the exact PyPI artifacts and uploads those same files as release assets, so a valid GitHub asset hash must match the PyPI hash. For releases with GitHub artifact attestations, `gh attestation verify <file> --repo BRATAN-CORP/clap` can additionally verify provenance when the user trusts GitHub's attestation infrastructure.

## Verify after installation

```bash
python -m pip show clap-compiler
clap --version
python -c "import importlib.metadata; print(importlib.metadata.version('clap-compiler'))"
```

All three version reports should agree. A mismatch usually means multiple Python environments or stale console scripts are involved; use `python -m clap_compiler --version` in the intended environment to disambiguate.

## Maintainer release checks

The tagged release workflow performs these checks automatically: exact artifact presence, GitHub/PyPI SHA-256 equality, PyPI installation smoke, CLI/module metadata consistency, and a hello-world compile/run. `docs/PLATFORM_VALIDATION.md` records additional native platform evidence when maintainers validate a milestone manually.
