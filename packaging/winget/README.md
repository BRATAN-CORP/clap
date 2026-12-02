# winget status

There is intentionally no winget manifest yet. A truthful winget package needs an installer or portable zip artifact that winget can install and validate. CLAP currently publishes Python source/wheel artifacts, not a standalone Windows installer, and synthesizing one without validation would create a misleading manifest.

A viable future path is to publish a release zip containing the pinned wheel, a launcher, and install/uninstall scripts, then validate that artifact locally and on Windows before writing `winget` manifests. This remains a packaging design note, not a published or installable winget package.
