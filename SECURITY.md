# Security Policy

## Reporting a Vulnerability

If you discover a security issue in RapidFOAM (for example, SSH credential handling, path
traversal in Web Studio, or command injection in generated scripts), please report it privately
by emailing **tadtapongc@gmail.com** rather than opening a public issue. Include steps to
reproduce and the affected version; we aim to acknowledge reports within 7 days.

## Release Verification & Integrity

- Official desktop installers are built automatically from tagged commits (`v*`) on the `main`
  branch by GitHub Actions ([`.github/workflows/release.yml`](.github/workflows/release.yml)).
- Every GitHub Release publishes a `SHA256SUMS.txt` file alongside the installers so you can
  verify artifact integrity independently before running them.
- Windows releases are currently **unsigned** (Windows SmartScreen may show *"Windows protected
  your PC"* on first launch; verify the file hash against `SHA256SUMS.txt` and choose
  **More info → Run anyway**). Code signing will be enabled in a future release once RapidFOAM
  qualifies for open-source signing sponsorship.
- Two-factor authentication (2FA) is enforced on the maintainer's GitHub account
  ([@tadtapongc](https://github.com/tadtapongc)).

## Privacy Policy

RapidFOAM Studio is a **local-first** desktop and web application:

- It does **not** collect analytics, crash telemetry, or usage tracking of any kind.
- Geometry files (`stl/`), configurations (`configs/`), and simulation results (`cases/`) remain
  strictly on your machine and on any HPC cluster you explicitly connect to over SSH.
- Saved SSH passwords on Windows are encrypted at rest with the current Windows user's DPAPI key
  and stored only in `~/.rapidfoam_cluster.json` (owner-only ACL). On Linux and macOS, passwords
  are never written to disk in plain text (use 1-click Ed25519 SSH key login for auto-connect).
- Cluster SSH connections use Trust-On-First-Use (TOFU) host-key pinning via `~/.ssh/known_hosts`,
  blocking connections before credentials are sent if a previously pinned cluster's host key changes.
- Exported `.rapidfoam-cluster.json` club profiles never contain passwords, passphrases, or keys.
- The local Studio API binds strictly to `127.0.0.1`, blocks non-local `Host` headers (DNS rebinding)
  and cross-site mutating requests (`Origin` / `Sec-Fetch-Site`), requires a random per-launch
  `HttpOnly; SameSite=Strict` session token in desktop mode, validates all SLURM/profile fields
  against shell injection before generating `run.sh`, and bundles its JavaScript libraries
  (Three.js, Chart.js) locally with zero third-party script execution.
- The only outbound internet request RapidFOAM Studio makes on its own is an optional, read-only
  check against GitHub Releases (`api.github.com` / `github.com/tadtapongc/RapidFOAM/releases`)
  to notify you when a newer version is available.
