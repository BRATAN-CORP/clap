# Package publication setup

CLAP's packaging drafts are validated locally where possible, but external publication requires accounts, legal acceptance, and credentials that must not be committed. This guide separates what maintainers can do with GitHub alone from what requires a new account.

## Requires a new external account

| Channel | Account/setup | Secret or maintainer input | Current status |
| --- | --- | --- | --- |
| npm | Create an npm account and reserve/publish `clap-compiler` | Granular publish token, or npm trusted publishing after first publication | Wrapper validated locally; unpublished |
| VS Code Marketplace | Create publisher `bratan-corp` in the publisher management portal and accept the publisher agreement | Marketplace Trusted Publishing for GitHub Actions; global PATs are retired | Extension builds local `.vsix`; unpublished |
| Chocolatey | Create a Chocolatey community account and confirm email | `CHOCOLATEY_API_KEY` | Draft validated locally; unpublished |
| Snapcraft | Create Ubuntu One/Snap Store developer account; register `clap-compiler` | Exported Snap Store credentials after validation | Draft unvalidated in current Snapcraft tooling |
| AUR | Create an AUR account and add a maintainer SSH public key | Separate AUR SSH private key | Draft Docker-validated; not submitted |

Do not paste credentials into issues, pull requests, documentation, or chat. Store them in the repository or organization secret store only after the corresponding account exists.

## GitHub-only distribution work

| Channel | Required action |
| --- | --- |
| Homebrew tap | Create public `BRATAN-CORP/homebrew-tap`; official `homebrew-core` is a later reviewed PR |
| Scoop bucket | Create public `BRATAN-CORP/scoop-bucket` from the Scoop bucket template; official buckets are later reviewed PRs |
| Nixpkgs | Fork `NixOS/nixpkgs` and open a reviewed PR |
| winget | Sign the Microsoft CLA once, but first produce a truthful Windows installer or portable executable artifact; the Python wheel is not sufficient |
| PyPI | Already operational through the tagged release trusted-publishing workflow |

## Publication order

1. Keep PyPI as the canonical artifact source and verify exact hashes for every release.
2. Publish low-friction channels first after accounts exist: npm, Homebrew tap, Scoop bucket.
3. Submit moderated/reviewed channels after their drafts are revalidated against the current release: Chocolatey, AUR, Nixpkgs.
4. Publish Snap only after the draft builds and installs in current Snapcraft tooling.
5. Attempt winget only after a real Windows artifact exists; do not publish a wrapper that misrepresents the Python package as a native installer.

Every publication PR or release note must distinguish validated draft behavior from actual availability in the public package repository.
