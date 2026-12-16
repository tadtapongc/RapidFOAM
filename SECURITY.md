# Security & Code Signing Policy

## Reporting a Vulnerability

If you discover a security issue in RapidFOAM (for example, SSH credential handling, path
traversal in Web Studio, or command injection in generated scripts), please report it privately
by emailing **tadtapongc@gmail.com** rather than opening a public issue. Include steps to
reproduce and the affected version; we aim to acknowledge reports within 7 days.

## Code Signing Policy

Free code signing for Windows desktop releases is provided by [SignPath.io](https://signpath.io/),
using a certificate issued by the [SignPath Foundation](https://signpath.org/).

### Scope of Signed Releases

- Only official release artifacts built automatically from tagged commits (`v*`) on the `main`
  branch by GitHub Actions ([`.github/workflows/release.yml`](.github/workflows/release.yml)) are
  submitted for signing.
- Every release publishes a `SHA256SUMS.txt` file alongside the installers so users can verify
  artifact integrity independently.
- Pull requests, forks, and untagged workflow runs are never signed.

### Team Roles

- **Maintainer / Approver:** Tadtapong Chuenchumsaeng ([@tadtapongc](https://github.com/tadtapongc))
  — reviews changes, tags releases, and approves signing requests.
- Two-factor authentication (2FA) is enforced on the maintainer's GitHub and SignPath accounts.

## Privacy Policy

RapidFOAM Studio is a **local-first** desktop and web application:

- It does **not** collect analytics, crash telemetry, or usage tracking of any kind.
- Geometry files (`stl/`), configurations (`configs/`), and simulation results (`cases/`) remain
  strictly on your machine and on any HPC cluster you explicitly connect to over SSH.
- Saved SSH passwords on Windows are encrypted at rest with the current Windows user's DPAPI key
  and stored only in `~/.rapidfoam_cluster.json`.
- The only outbound internet request RapidFOAM Studio makes on its own is an optional, read-only
  check against GitHub Releases (`api.github.com` / `github.com/tadtapongc/RapidFOAM/releases`)
  to notify you when a newer version is available.
