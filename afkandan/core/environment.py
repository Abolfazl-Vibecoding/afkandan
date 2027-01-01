"""Process environment, paths and tool discovery."""

from __future__ import annotations

import os
import re
import stat
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

# Package-management tools are resolved only from these root-owned, non-writable
# system directories. The user's PATH is never trusted for tool discovery:
# ~/.local/bin and similar user-writable directories commonly precede /usr/bin
# in PATH, so a planted "apt-get" would otherwise be executed as root via pkexec.
DEFAULT_TRUSTED_TOOL_DIRS: tuple[str, ...] = (
    "/usr/local/sbin",
    "/usr/local/bin",
    "/usr/sbin",
    "/usr/bin",
    "/sbin",
    "/bin",
)

# Only these variables are passed to child processes. In particular, loader
# variables such as LD_PRELOAD / LD_LIBRARY_PATH and PYTHONPATH are dropped.
_SAFE_ENV_KEYS = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "TMPDIR",
    "XDG_RUNTIME_DIR",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "XDG_DATA_DIRS",
    "XDG_SESSION_TYPE",
    "XDG_CURRENT_DESKTOP",
    "DESKTOP_SESSION",
    "DBUS_SESSION_BUS_ADDRESS",
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "XAUTHORITY",
)

_USER_DIR_RE = re.compile(r"^\s*XDG_(DESKTOP|DOWNLOAD)_DIR\s*=\s*(.*?)\s*$")


def _trusted_directory(path: Path, expected_uid: int) -> bool:
    try:
        info = os.stat(path)
    except OSError:
        return False
    return (
        stat.S_ISDIR(info.st_mode) and info.st_uid == expected_uid and (info.st_mode & 0o022) == 0
    )


def _trusted_ancestors(path: Path, expected_uid: int, trusted_root: Path) -> bool:
    """Check every directory from ``path.parent`` up to ``trusted_root``."""

    current = path.parent
    root = Path(os.path.normpath(str(trusted_root)))
    while True:
        if not _trusted_directory(current, expected_uid):
            return False
        if current == root:
            return True
        parent = current.parent
        if parent == current:
            # trusted_root is not an ancestor of path.
            return False
        current = parent


def is_trusted_executable(
    candidate: Path,
    allowed_dirs: Sequence[Path],
    *,
    expected_uid: int = 0,
    trusted_root: Path = Path("/"),
) -> bool:
    """Return True when ``candidate`` is safe to execute with elevated rights.

    The candidate must live directly in one of ``allowed_dirs``. Its real target
    (after following symlinks) must be a regular executable file owned by
    ``expected_uid`` (root by default) with no group/other write permission.
    Every directory from the target's parent up to ``trusted_root`` must have the
    same ownership and no group/other write permission, so a symlink cannot
    point into a user-writable location such as a home directory or ``/tmp``.
    """

    allowed = {Path(os.path.normpath(str(directory))) for directory in allowed_dirs}
    if Path(os.path.normpath(str(candidate.parent))) not in allowed:
        return False
    try:
        resolved = candidate.resolve(strict=True)
        info = os.stat(resolved)
    except (OSError, RuntimeError):
        return False
    if not stat.S_ISREG(info.st_mode):
        return False
    if info.st_uid != expected_uid:
        return False
    if info.st_mode & 0o022:
        return False
    if not info.st_mode & 0o111:
        return False
    return _trusted_ancestors(resolved, expected_uid, trusted_root)


def _plain_program_name(program: str) -> bool:
    return (
        bool(program)
        and program not in {".", ".."}
        and not any(character in program for character in ("/", "\\", "\x00"))
    )


def _find_executable(program: str, directories: Sequence[Path]) -> str | None:
    """Find an executable in explicitly trusted directories (used by tests)."""

    if not _plain_program_name(program):
        return None
    for directory in directories:
        candidate = directory / program
        try:
            info = os.stat(candidate)
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and info.st_mode & 0o111:
            return str(candidate)
    return None


def _find_trusted_executable(
    program: str, allowed_dirs: Sequence[Path], *, expected_uid: int = 0
) -> str | None:
    if not _plain_program_name(program):
        return None
    for directory in allowed_dirs:
        candidate = directory / program
        if is_trusted_executable(candidate, allowed_dirs, expected_uid=expected_uid):
            return str(candidate)
    return None


@dataclass
class Environment:
    """Injectable description of the system the service operates on."""

    os_release_path: Path = field(default_factory=lambda: Path("/etc/os-release"))
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    home: Path | None = None
    appimage_dirs: tuple[Path, ...] | None = None
    euid: int | None = None
    command_timeout: float = 45.0
    removal_timeout: float = 900.0
    # ``None`` means production policy: search only root-owned system
    # directories. Tests may inject their temporary fake bin directory instead.
    trusted_tool_dirs: tuple[Path, ...] | None = None

    def __post_init__(self) -> None:
        self.os_release_path = Path(self.os_release_path)
        self.env = dict(self.env)
        if self.home is None:
            raw_home = self.env.get("HOME")
            self.home = Path(raw_home) if raw_home else Path.home()
        else:
            self.home = Path(self.home)
        if self.appimage_dirs is not None:
            self.appimage_dirs = tuple(Path(p) for p in self.appimage_dirs)
        if self.trusted_tool_dirs is not None:
            self.trusted_tool_dirs = tuple(Path(p) for p in self.trusted_tool_dirs)

    def effective_uid(self) -> int:
        return os.geteuid() if self.euid is None else int(self.euid)

    def tool_search_path(self) -> str:
        """The only PATH value used for tool discovery and child processes."""

        if self.trusted_tool_dirs is not None:
            return os.pathsep.join(str(directory) for directory in self.trusted_tool_dirs)
        return os.pathsep.join(DEFAULT_TRUSTED_TOOL_DIRS)

    def which(self, program: str) -> str | None:
        """Resolve a package-management tool from trusted locations only.

        The inherited ``PATH`` is deliberately ignored: user-writable entries
        such as ``~/.local/bin`` must never be able to shadow system tools that
        may later be run as root through pkexec. When ``trusted_tool_dirs`` is
        injected explicitly (tests), those exact directories are searched
        without ownership checks; production always validates that the target
        and its directories are owned by root and are not group/other writable.
        """

        if self.trusted_tool_dirs is not None:
            return _find_executable(program, self.trusted_tool_dirs)
        allowed = [Path(directory) for directory in DEFAULT_TRUSTED_TOOL_DIRS]
        return _find_trusted_executable(program, allowed, expected_uid=0)

    def command_env(self, extra: Mapping[str, str] | None = None) -> dict[str, str]:
        """A predictable, cleaned environment with a stable C locale.

        ``PATH`` is replaced with the trusted tool directories so child tools
        cannot pick up helpers from user-writable locations either.
        """

        result = {key: self.env[key] for key in _SAFE_ENV_KEYS if key in self.env}
        result["PATH"] = self.tool_search_path()
        result["LC_ALL"] = "C"
        result["LANG"] = "C"
        if extra:
            result.update(extra)
        return result

    def default_appimage_dirs(self) -> tuple[Path, ...]:
        """Common AppImage locations; users may still have files elsewhere."""

        home = self.home
        assert home is not None
        desktop, downloads = self._xdg_user_dirs()
        candidates: list[Path] = [
            home / "Applications",
            home / "AppImages",
            home / ".local" / "bin",
            home / "bin",
            desktop,
            downloads,
            Path("/opt"),
            Path("/usr/local/bin"),
        ]
        seen: set[str] = set()
        result: list[Path] = []
        for candidate in candidates:
            try:
                normalized = os.path.normpath(os.path.expanduser(str(candidate)))
            except (OSError, ValueError):
                continue
            # Never recursively scan an entire home directory by accident.
            if normalized == os.path.normpath(str(home)) or normalized == "/":
                continue
            if normalized not in seen:
                seen.add(normalized)
                result.append(Path(normalized))
        return tuple(result)

    def _xdg_user_dirs(self) -> tuple[Path, Path]:
        home = self.home
        assert home is not None
        config_home = Path(self.env.get("XDG_CONFIG_HOME") or (home / ".config"))
        desktop = home / "Desktop"
        downloads = home / "Downloads"
        config_file = config_home / "user-dirs.dirs"
        try:
            content = config_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return desktop, downloads
        values: dict[str, Path] = {}
        for line in content.splitlines():
            match = _USER_DIR_RE.match(line)
            if not match:
                continue
            key, raw = match.groups()
            if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
                raw = raw[1:-1]
            if raw == "$HOME" or raw.startswith("$HOME/"):
                relative = raw[5:].lstrip("/")
                values[key] = home / relative if relative else home
            elif raw.startswith("/"):
                values[key] = Path(raw)
        return values.get("DESKTOP", desktop), values.get("DOWNLOAD", downloads)
