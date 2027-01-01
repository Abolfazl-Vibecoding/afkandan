"""Subprocess execution without a shell.

Every command is an argument vector. stdin is always /dev/null so a tool can
never sit waiting for a password; graphical authentication is delegated to
pkexec/Polkit, which owns its own system dialog.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import IO, Any, Protocol

from .errors import CommandExecutionError
from .validation import clean_output


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str

    @property
    def combined(self) -> str:
        parts: list[str] = []
        if self.stdout.strip():
            parts.append(self.stdout.rstrip())
        if self.stderr.strip():
            parts.append(self.stderr.rstrip())
        return "\n".join(parts)


class CommandRunner(Protocol):
    def run(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
        on_output: Callable[[str], None] | None = None,
    ) -> CommandResult: ...


def _terminate_process_group(proc: subprocess.Popen[str]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=2)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        proc.kill()


class SubprocessRunner:
    """Real runner: ``shell=False``, no inherited stdin, captured output."""

    def run(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
        on_output: Callable[[str], None] | None = None,
    ) -> CommandResult:
        args = [str(part) for part in argv]
        if not args:
            raise ValueError("argv must not be empty")
        if on_output is None:
            return self._run_captured(args, env=env, timeout=timeout)
        return self._run_streamed(args, env=env, timeout=timeout, on_output=on_output)

    def _spawn(
        self,
        args: list[str],
        *,
        stdout: int | IO[Any] | None = None,
        stderr: int | IO[Any] | None = None,
        env: Mapping[str, str] | None = None,
        bufsize: int = -1,
    ) -> subprocess.Popen[str]:
        try:
            return subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                env=env,
                bufsize=bufsize,
                start_new_session=True,
                close_fds=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError as exc:
            reason = exc.strerror or str(exc)
            raise CommandExecutionError(f"اجرای فرمان ناموفق بود: {reason}") from exc

    def _run_captured(
        self,
        args: list[str],
        *,
        env: Mapping[str, str] | None,
        timeout: float | None,
    ) -> CommandResult:
        proc = self._spawn(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(env) if env is not None else None,
        )
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            _terminate_process_group(proc)
            try:
                stdout, stderr = proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                stdout, stderr = "", ""
            partial = "\n".join(part for part in (stdout or "", stderr or "") if part)
            raise CommandExecutionError(
                "مهلت اجرای فرمان به پایان رسید.",
                output=clean_output(partial),
            ) from exc
        return CommandResult(tuple(args), proc.returncode, stdout or "", stderr or "")

    def _run_streamed(
        self,
        args: list[str],
        *,
        env: Mapping[str, str] | None,
        timeout: float | None,
        on_output: Callable[[str], None],
    ) -> CommandResult:
        proc = self._spawn(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=dict(env) if env is not None else None,
            bufsize=1,
        )
        timed_out = threading.Event()
        timer: threading.Timer | None = None
        if timeout:

            def _kill() -> None:
                timed_out.set()
                _terminate_process_group(proc)

            timer = threading.Timer(timeout, _kill)
            timer.daemon = True
            timer.start()
        chunks: list[str] = []
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                chunks.append(line)
                try:
                    on_output(line)
                except Exception:
                    # A rendering callback must never abort a package operation.
                    pass
            returncode = proc.wait()
        finally:
            if timer is not None:
                timer.cancel()
            if proc.stdout is not None:
                try:
                    proc.stdout.close()
                except OSError:
                    pass
        output = "".join(chunks)
        if timed_out.is_set():
            raise CommandExecutionError(
                "مهلت اجرای فرمان به پایان رسید.",
                output=clean_output(output),
            )
        return CommandResult(tuple(args), returncode, output, "")
