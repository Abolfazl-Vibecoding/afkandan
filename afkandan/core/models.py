"""Plain data models shared by the backend and the UI."""

from __future__ import annotations

from dataclasses import dataclass, field

MANAGER_ORDER: tuple[str, ...] = ("apt", "rpm", "pacman", "flatpak", "snap", "appimage")

MANAGER_DISPLAY_NAMES: dict[str, str] = {
    "apt": "APT / DPKG",
    "rpm": "RPM / DNF / YUM",
    "pacman": "Pacman",
    "flatpak": "Flatpak",
    "snap": "Snap",
    "appimage": "AppImage",
}

FAMILY_LABELS: dict[str, str] = {
    "debian": "دبیان / اوبونتو",
    "rpm": "فدورا / RHEL",
    "arch": "آرچ",
    "suse": "SUSE / openSUSE",
    "other": "سایر",
}


@dataclass(frozen=True)
class Package:
    """One installed item discovered by a manager.

    ``name`` is the exact identifier handed to the official package tool (after
    validation). ``title`` is only a human-friendly label. Nothing in this
    object is ever interpreted by a shell.
    """

    uid: str
    manager: str
    name: str
    title: str
    version: str
    source_label: str
    summary: str
    remove_method: str
    removable: bool
    unavailable_reason: str = ""
    details: tuple[tuple[str, str], ...] = ()
    cautions: tuple[str, ...] = ()
    installation: str = ""

    @property
    def display_name(self) -> str:
        if self.title and self.title != self.name:
            return f"{self.title} — {self.name}"
        return self.name


@dataclass(frozen=True)
class ManagerStatus:
    id: str
    display_name: str
    state: str  # available | unavailable | unsupported
    detected_tools: tuple[str, ...] = ()
    note: str = ""
    removal_tool: str = ""

    @property
    def available(self) -> bool:
        return self.state == "available"


@dataclass(frozen=True)
class ScanIssue:
    source_id: str
    source_label: str
    message: str
    detail: str = ""
    severity: str = "error"  # error | warning


@dataclass(frozen=True)
class DistroInfo:
    id: str
    name: str
    pretty_name: str
    version: str
    version_id: str
    id_like: tuple[str, ...]
    family: str

    @property
    def family_label(self) -> str:
        return FAMILY_LABELS.get(self.family, FAMILY_LABELS["other"])


@dataclass(frozen=True)
class CollectionResult:
    packages: tuple[Package, ...] = ()
    issues: tuple[ScanIssue, ...] = ()


@dataclass(frozen=True)
class ScanResult:
    distro: DistroInfo
    managers: tuple[ManagerStatus, ...]
    packages: tuple[Package, ...]
    issues: tuple[ScanIssue, ...]
    scanned_at: object = field(default=None)

    def manager(self, manager_id: str) -> ManagerStatus | None:
        for status in self.managers:
            if status.id == manager_id:
                return status
        return None

    def counts_by_manager(self) -> dict[str, int]:
        counts = {status.id: 0 for status in self.managers}
        for pkg in self.packages:
            counts[pkg.manager] = counts.get(pkg.manager, 0) + 1
        return counts


@dataclass(frozen=True)
class RemovalAction:
    """Official-tool invocation proposed by a manager, before privilege wrapping."""

    argv: tuple[str, ...]
    escalation: str  # none | admin | self-polkit
    tool: str
    consequences: tuple[str, ...] = ()

    @property
    def requires_admin(self) -> bool:
        return self.escalation != "none"


@dataclass(frozen=True)
class PrivilegeDecision:
    argv: tuple[str, ...]
    method: str  # none | root | pkexec | sudo-nopasswd | polkit-self | unavailable
    requires_admin: bool
    note: str
    blocked_reason: str = ""


@dataclass(frozen=True)
class RemovalPlan:
    package: Package
    argv: tuple[str, ...]
    display_command: str
    requires_admin: bool
    privilege_method: str
    privilege_note: str
    consequences: tuple[str, ...]
    tool: str = ""
    blocked_reason: str = ""

    @property
    def executable(self) -> bool:
        return not self.blocked_reason


@dataclass(frozen=True)
class RemovalOutcome:
    package: Package
    success: bool
    returncode: int | None
    output: str
    message: str
    command_display: str = ""
