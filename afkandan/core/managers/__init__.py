"""Package-manager registry."""

from __future__ import annotations

from ..environment import Environment
from ..runner import CommandRunner
from .appimage import AppImageManager
from .apt import AptManager
from .base import PackageManager
from .flatpak import FlatpakManager
from .pacman import PacmanManager
from .rpm import RpmManager
from .snap import SnapManager


def build_managers(env: Environment, runner: CommandRunner) -> tuple[PackageManager, ...]:
    return (
        AptManager(env, runner),
        RpmManager(env, runner),
        PacmanManager(env, runner),
        FlatpakManager(env, runner),
        SnapManager(env, runner),
        AppImageManager(env, runner),
    )


__all__ = [
    "AptManager",
    "AppImageManager",
    "FlatpakManager",
    "PackageManager",
    "PacmanManager",
    "RpmManager",
    "SnapManager",
    "build_managers",
]
