# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2027-01-01

### Added

- First public release of Afkandan (افکندن), a Linux desktop app (Python + PySide6, Persian RTL UI)
  to inspect installed software and remove it only through official package-manager tools.
- Detection of Linux distribution and package managers from tools available in the system.
- Inventory of installed software with name, version, install source and removal method for:
  APT/DPKG, RPM (DNF, YUM or `rpm -e`), Pacman, Flatpak (apps only), Snap and AppImage (list-only).
- Removal flow with explicit informed confirmation, live output, result summary and automatic
  inventory refresh; plan is rebuilt and validated from the trusted adapter before execution.
- Protected items that can never be removed: APT `Essential`/`Protected` packages, `snapd`,
  and all AppImages; APT without `apt-get` is list-only. openSUSE/zypper-only systems are reported
  as unsupported instead of bypassing `zypper`.
- Privilege escalation via `root`, `pkexec`, non-interactive `sudo -n` or Flatpak's own Polkit
  integration; no password is ever requested, stored or logged.
- Search (normalised, multi-term), source filter, natural version sorting and details panel
  showing the exact command that will be executed.
- "Sources & report" dialog and read-only CLI flags: `--version` and `--diagnose` (JSON report).
- Hardened subprocess runner: argv lists with `shell=False`, clean child environment, process-group
  timeouts, sanitised output.
- Automated test suite (unittest, fake command runner, no real package removals) covering all
  adapters, privilege escalation paths, security checks, distro fixtures and an offscreen UI smoke test.
- Packaging metadata (`pyproject.toml`), desktop entry, icon, Makefile, CI workflow and documentation.

### Security

- Package-manager tools and `pkexec`/`sudo` are resolved only from root-owned, non-writable system
  directories; the user's `PATH` is ignored for tool discovery and child `PATH` is restricted.
  Symlink targets and their directory chain are validated, preventing execution of a planted tool
  from a user-writable directory with elevated privileges.
- Package names are validated per manager and `--` is used before positional package names.
- AI-assisted development is disclosed in `AI_DISCLOSURE.md`; security policy is in `SECURITY.md`.

### Known limitations

- Real-world verification was performed on Ubuntu 26.04.1 LTS only; other distributions are covered
  by fixtures and fake runners. No real package was removed during development.
- Pre-removal dependency simulation and reverse-dependency analysis are not implemented.
- zypper is not supported; DNF5-specific behavior has not been tested on Fedora.
- AppImages are listed for visibility but intentionally cannot be removed by the app.
