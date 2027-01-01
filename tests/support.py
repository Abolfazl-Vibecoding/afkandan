"""Shared test helpers: fake environments, command runners and output rows.

Nothing in this module launches a real package manager.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from afkandan.core.environment import Environment
from afkandan.core.models import Package
from afkandan.core.runner import CommandResult

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "os-release"

_FAKE_TOOL_SCRIPT = "#!/bin/sh\nexit 0\n"


@dataclass
class FakeCall:
    argv: tuple[str, ...]
    env: dict[str, str]
    timeout: float | None
    on_output: Callable[[str], None] | None

    def emit(self, text: str) -> None:
        if self.on_output is not None:
            self.on_output(text)

    @property
    def program(self) -> str:
        return os.path.basename(self.argv[0]) if self.argv else ""


def _resolve(value: object, call: FakeCall) -> object:
    if isinstance(value, (CommandResult, BaseException)):
        return value
    if callable(value):
        return _resolve(value(call), call)
    if isinstance(value, str):
        return CommandResult(call.argv, 0, value, "")
    if value is None:
        return CommandResult(call.argv, 0, "", "")
    raise TypeError(f"unsupported fake response: {type(value)!r}")


class FakeRunner:
    """In-memory CommandRunner. Records every call and never spawns a process.

    ``handler`` may be a callable receiving the FakeCall or a mapping of program
    basenames to responses understood by :func:`by_program`.
    """

    def __init__(
        self, handler: Callable[[FakeCall], object] | Mapping[str, object] | None = None
    ) -> None:
        self.calls: list[FakeCall] = []
        if isinstance(handler, Mapping):
            self._handler: Callable[[FakeCall], object] | None = by_program(handler)
        else:
            self._handler = handler

    def run(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
        on_output: Callable[[str], None] | None = None,
    ) -> CommandResult:
        call = FakeCall(
            argv=tuple(str(part) for part in argv),
            env=dict(env or {}),
            timeout=timeout,
            on_output=on_output,
        )
        self.calls.append(call)
        if self._handler is None:
            result: object = CommandResult(call.argv, 0, "", "")
        else:
            result = _resolve(self._handler(call), call)
        if isinstance(result, BaseException):
            raise result
        assert isinstance(result, CommandResult)
        return result


def by_program(
    responses: Mapping[str, object],
    *,
    default: object = None,
) -> Callable[[FakeCall], object]:
    """Route fake responses by the basename of argv[0].

    A response may be a CommandResult, an exception instance, a string (stdout),
    None (empty success) or a callable receiving the FakeCall.
    """

    def handle(call: FakeCall) -> object:
        if call.program in responses:
            return responses[call.program]
        if default is not None:
            return default
        return CommandResult(
            call.argv,
            1,
            "",
            f"unexpected command in test: {call.argv!r}",
        )

    return handle


def effective_argv(argv: Sequence[str]) -> tuple[str, ...]:
    """Strip pkexec / sudo -n wrappers to inspect the underlying command."""

    parts = tuple(argv)
    if parts and os.path.basename(parts[0]) == "pkexec":
        return parts[1:]
    if parts and os.path.basename(parts[0]) == "sudo" and parts[1:2] == ("-n",):
        return parts[2:]
    return parts


def ok(stdout: str = "", stderr: str = "") -> CommandResult:
    return CommandResult((), 0, stdout, stderr)


def fail(returncode: int = 1, stdout: str = "", stderr: str = "") -> CommandResult:
    return CommandResult((), returncode, stdout, stderr)


def make_environment(
    tmp_path: Path,
    tools: Sequence[str] = (),
    *,
    distro: str | Path = "ubuntu",
    euid: int = 1000,
    os_release: Path | None = None,
    home: Path | None = None,
    extra_env: Mapping[str, str] | None = None,
    appimage_dirs: Sequence[Path] | None = (),
) -> Environment:
    """Create an Environment backed by a temporary fake bin directory.

    ``appimage_dirs`` defaults to an empty tuple so tests never scan the real
    user's or system's directories. Pass ``None`` to use the real defaults.
    """

    tmp_path = Path(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for tool in tools:
        path = bin_dir / tool
        if not path.exists():
            path.write_text(_FAKE_TOOL_SCRIPT, encoding="utf-8")
            path.chmod(0o755)
    home_dir = Path(home) if home is not None else tmp_path / "home"
    home_dir.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": str(bin_dir),
        "HOME": str(home_dir),
        "LANG": "fa_IR.UTF-8",
        "LC_ALL": "fa_IR.UTF-8",
        "DISPLAY": ":0",
    }
    if extra_env:
        env.update(extra_env)
    release = Path(os_release) if os_release is not None else FIXTURES / distro
    return Environment(
        os_release_path=release,
        env=env,
        home=home_dir,
        appimage_dirs=tuple(appimage_dirs) if appimage_dirs is not None else None,
        euid=euid,
        command_timeout=5.0,
        removal_timeout=10.0,
        trusted_tool_dirs=(bin_dir,),
    )


def make_package(manager: str = "apt", name: str = "nano", **overrides: object) -> Package:
    """Build a Package for adapter/service tests, with optional field overrides."""

    fields: dict[str, object] = {
        "uid": f"{manager}:{name}",
        "manager": manager,
        "name": name,
        "title": name,
        "version": "1.0",
        "source_label": "test",
        "summary": "",
        "remove_method": "test",
        "removable": True,
    }
    fields.update(overrides)
    return Package(**fields)  # type: ignore[arg-type]


def apt_row(
    name: str,
    version: str = "1.0-1",
    status: str = "install ok installed",
    summary: str = "sample package",
    arch: str = "amd64",
    essential: str = "no",
    protected: str = "no",
) -> str:
    return "\t".join((name, version, status, summary, arch, essential, protected))


def rpm_row(
    name: str,
    version: str = "1.0-1.fc42",
    arch: str = "x86_64",
    summary: str = "sample package",
) -> str:
    return "\t".join((name, version, arch, summary))


def valid_appimage_bytes(kind: int = 2) -> bytes:
    """Minimal ELF header carrying the AppImage magic at offset 8."""

    return b"\x7fELF\x02\x01\x01\x00" + b"AI" + bytes((kind,)) + b"\x00" * 32
