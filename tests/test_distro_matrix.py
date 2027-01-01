import shutil
import tempfile
import unittest
from pathlib import Path

from afkandan.core.service import InventoryService
from tests.support import FakeRunner, apt_row, by_program, make_environment, ok, rpm_row

_SNAP_HEADER = "Name     Version    Rev      Tracking         Publisher      Notes"


class DistroMatrixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-matrix-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def scan(self, distro, tools, responses):
        env = make_environment(self.tmp, tools, distro=distro)
        runner = FakeRunner(by_program(responses))
        service = InventoryService(env, runner)
        return service, env, runner, service.scan()

    def test_ubuntu_apt_flatpak_snap_appimage(self):
        dpkg = "\n".join(
            [
                apt_row("nano", "7.2-1", summary="editor"),
                apt_row("bash", "5.2-2", essential="yes"),
                apt_row("apparmor", "4.0-1"),
            ]
        )
        flatpak = "\n".join(
            [
                "org.gnome.Calculator\tCalculator\t48.0\tflathub\tsystem",
                "com.usebottles.bottles\tBottles\t51.13\tdistro\tuser",
            ]
        )
        snap = "\n".join(
            [
                _SNAP_HEADER,
                "firefox  128.0  4793   latest/stable  mozilla✓    -",
                "snapd    2.63   24067  latest/stable  canonical✓  snapd",
            ]
        )
        service, env, runner, scan = self.scan(
            "ubuntu",
            ["dpkg-query", "apt-get", "flatpak", "snap", "pkexec", "sudo"],
            {"dpkg-query": ok(dpkg), "flatpak": ok(flatpak), "snap": ok(snap)},
        )
        self.assertEqual(scan.distro.id, "ubuntu")
        self.assertEqual(scan.distro.family, "debian")
        self.assertEqual(
            [(status.id, status.state) for status in scan.managers],
            [
                ("apt", "available"),
                ("rpm", "unavailable"),
                ("pacman", "unavailable"),
                ("flatpak", "available"),
                ("snap", "available"),
                ("appimage", "available"),
            ],
        )
        self.assertEqual(
            scan.counts_by_manager(),
            {"apt": 3, "rpm": 0, "pacman": 0, "flatpak": 2, "snap": 2, "appimage": 0},
        )
        removable = [pkg for pkg in scan.packages if pkg.removable]
        blocked = [pkg for pkg in scan.packages if not pkg.removable]
        self.assertEqual(len(scan.packages), 7)
        self.assertEqual(len(removable), 5)
        self.assertEqual({pkg.name for pkg in blocked}, {"bash", "snapd"})
        self.assertEqual(scan.issues, ())
        self.assertEqual([call.program for call in runner.calls], ["dpkg-query", "flatpak", "snap"])

        by_name = {pkg.name: pkg for pkg in scan.packages}
        self.assertEqual(by_name["nano"].remove_method, "apt-get remove")
        self.assertEqual(by_name["nano"].source_label, "APT / DPKG")
        self.assertTrue(by_name["org.gnome.Calculator"].removable)
        self.assertEqual(by_name["org.gnome.Calculator"].installation, "system")
        self.assertEqual(by_name["com.usebottles.bottles"].installation, "user")
        self.assertFalse(by_name["snapd"].removable)
        self.assertTrue(by_name["firefox"].removable)
        self.assertEqual(
            [value for _, value in by_name["firefox"].details],
            ["4793", "latest/stable", "mozilla✓", "-"],
        )
        self.assertEqual(by_name["snapd"].details[1][1], "latest/stable")
        self.assertEqual(by_name["snapd"].details[2][1], "canonical✓")

        plan = service.prepare_removal(by_name["nano"])
        self.assertTrue(plan.executable)
        self.assertEqual(
            plan.argv,
            (
                env.which("pkexec"),
                env.which("apt-get"),
                "remove",
                "--assume-yes",
                "--",
                "nano",
            ),
        )
        self.assertEqual(plan.display_command, "pkexec apt-get remove --assume-yes -- nano")

        apparmor_plan = service.prepare_removal(by_name["apparmor"])
        self.assertEqual(apparmor_plan.argv[-1], "apparmor")

    def test_fedora_with_dnf(self):
        responses = {
            "rpm": ok(
                "\n".join(
                    [
                        rpm_row("bash", "5.2.26-3.fc42", "x86_64", "shell"),
                        rpm_row("glibc", "2.41-1.fc42", "x86_64", "C library"),
                    ]
                )
            )
        }
        service, env, runner, scan = self.scan("fedora", ["rpm", "dnf", "pkexec"], responses)
        self.assertEqual(scan.distro.family, "rpm")
        self.assertEqual(scan.distro.pretty_name, "Fedora Linux 42 (Workstation Edition)")
        self.assertEqual(scan.manager("apt").state, "unavailable")
        self.assertEqual(scan.manager("rpm").state, "available")
        self.assertEqual(scan.manager("rpm").removal_tool, "dnf remove")
        self.assertEqual(scan.manager("pacman").state, "unavailable")
        self.assertEqual(scan.manager("flatpak").state, "unavailable")
        self.assertEqual(scan.manager("snap").state, "unavailable")
        self.assertEqual(scan.manager("appimage").state, "available")
        self.assertEqual(scan.counts_by_manager()["rpm"], 2)
        self.assertEqual(scan.issues, ())
        self.assertEqual([call.program for call in runner.calls], ["rpm"])
        self.assertEqual(scan.packages[0].source_label, "RPM / DNF")
        self.assertEqual(scan.packages[0].remove_method, "dnf remove")

        plan = service.prepare_removal(scan.packages[1])
        self.assertTrue(plan.executable)
        self.assertEqual(
            plan.argv,
            (
                env.which("pkexec"),
                env.which("dnf"),
                "remove",
                "-y",
                "--",
                "glibc",
            ),
        )
        self.assertEqual(plan.display_command, "pkexec dnf remove -y -- glibc")

    def test_legacy_yum_distro(self):
        responses = {"rpm": ok(rpm_row("bash"))}
        service, env, runner, scan = self.scan("fedora", ["rpm", "yum", "pkexec"], responses)
        self.assertEqual(scan.manager("rpm").removal_tool, "yum remove")
        self.assertEqual(scan.packages[0].source_label, "RPM / YUM")
        plan = service.prepare_removal(scan.packages[0])
        self.assertEqual(
            plan.argv,
            (env.which("pkexec"), env.which("yum"), "remove", "-y", "--", "bash"),
        )
        self.assertEqual(plan.display_command, "pkexec yum remove -y -- bash")

    def test_rpm_only_fallback_distro(self):
        responses = {"rpm": ok(rpm_row("bash"))}
        service, env, runner, scan = self.scan("fedora", ["rpm", "pkexec"], responses)
        self.assertEqual(scan.manager("rpm").removal_tool, "rpm -e")
        pkg = scan.packages[0]
        self.assertEqual(pkg.source_label, "RPM")
        self.assertEqual(pkg.remove_method, "rpm -e")
        self.assertTrue(pkg.cautions)
        plan = service.prepare_removal(pkg)
        self.assertEqual(
            plan.argv,
            (env.which("pkexec"), env.which("rpm"), "-e", "--", "bash"),
        )
        self.assertEqual(plan.display_command, "pkexec rpm -e -- bash")

    def test_opensuse_zypper_only_is_unsupported_and_never_lists(self):
        responses = {"rpm": ok(rpm_row("bash")), "zypper": ok("")}
        service, env, runner, scan = self.scan("opensuse", ["rpm", "zypper", "pkexec"], responses)
        self.assertEqual(scan.distro.family, "suse")
        rpm_status = scan.manager("rpm")
        self.assertEqual(rpm_status.state, "unsupported")
        self.assertFalse(rpm_status.available)
        self.assertEqual(scan.packages, ())
        self.assertEqual(runner.calls, [])
        rpm_issues = [issue for issue in scan.issues if issue.source_id == "rpm"]
        self.assertEqual(len(rpm_issues), 1)
        self.assertEqual(rpm_issues[0].severity, "warning")
        self.assertTrue(rpm_issues[0].message)

    def test_debian_dpkg_query_without_apt_get_is_list_only(self):
        responses = {"dpkg-query": ok("\n".join([apt_row("nano"), apt_row("apt", "3.0")]))}
        service, env, runner, scan = self.scan("debian", ["dpkg-query", "pkexec"], responses)
        self.assertEqual(scan.distro.family, "debian")
        self.assertEqual(scan.distro.pretty_name, "Debian GNU/Linux 13 (trixie)")
        apt_status = scan.manager("apt")
        self.assertEqual(apt_status.state, "available")
        self.assertEqual(apt_status.detected_tools, ("dpkg-query",))
        self.assertEqual(apt_status.removal_tool, "")
        self.assertEqual(len(scan.packages), 2)
        for pkg in scan.packages:
            self.assertFalse(pkg.removable)
            self.assertTrue(pkg.unavailable_reason)
            self.assertNotEqual(pkg.remove_method, "apt-get remove")
            plan = service.prepare_removal(pkg)
            self.assertFalse(plan.executable)
            self.assertEqual(plan.argv, ())
        self.assertEqual(scan.issues, ())
        self.assertEqual([call.program for call in runner.calls], ["dpkg-query"])

    def test_arch_pacman(self):
        responses = {"pacman": ok("linux 6.15.1-1\nbash 5.2.37-1\n")}
        service, env, runner, scan = self.scan("arch", ["pacman", "pkexec"], responses)
        self.assertEqual(scan.distro.family, "arch")
        self.assertEqual(scan.manager("pacman").state, "available")
        self.assertEqual(scan.manager("pacman").removal_tool, "pacman -R")
        self.assertEqual([pkg.name for pkg in scan.packages], ["linux", "bash"])
        self.assertTrue(all(pkg.source_label == "Pacman" for pkg in scan.packages))
        self.assertTrue(all(pkg.removable for pkg in scan.packages))
        self.assertEqual(scan.issues, ())
        self.assertEqual([call.program for call in runner.calls], ["pacman"])

        plan = service.prepare_removal(scan.packages[1])
        self.assertTrue(plan.executable)
        self.assertEqual(
            plan.argv,
            (
                env.which("pkexec"),
                env.which("pacman"),
                "-R",
                "--noconfirm",
                "--",
                "bash",
            ),
        )
        self.assertEqual(plan.display_command, "pkexec pacman -R --noconfirm -- bash")

    def test_no_package_tools_reports_everything_unavailable(self):
        service, env, runner, scan = self.scan("unknown", [], {})
        self.assertEqual(scan.distro.id, "customlinux")
        self.assertEqual(scan.distro.family, "other")
        self.assertEqual(
            [status.id for status in scan.managers],
            ["apt", "rpm", "pacman", "flatpak", "snap", "appimage"],
        )
        states = {status.id: status.state for status in scan.managers}
        self.assertEqual(
            states,
            {
                "apt": "unavailable",
                "rpm": "unavailable",
                "pacman": "unavailable",
                "flatpak": "unavailable",
                "snap": "unavailable",
                "appimage": "available",
            },
        )
        self.assertEqual(scan.packages, ())
        self.assertEqual(scan.issues, ())
        self.assertEqual(runner.calls, [])
        self.assertEqual(
            [manager.id for manager in service.managers],
            ["apt", "rpm", "pacman", "flatpak", "snap", "appimage"],
        )

    def test_unknown_distro_with_apt_tools_still_lists(self):
        responses = {"dpkg-query": ok(apt_row("nano"))}
        service, env, runner, scan = self.scan(
            "unknown", ["dpkg-query", "apt-get", "pkexec"], responses
        )
        self.assertEqual(scan.distro.family, "other")
        self.assertEqual(scan.manager("apt").state, "available")
        self.assertEqual([pkg.name for pkg in scan.packages], ["nano"])
        self.assertEqual(scan.issues, ())
        plan = service.prepare_removal(scan.packages[0])
        self.assertTrue(plan.executable)
        self.assertEqual(plan.argv[0], env.which("pkexec"))


if __name__ == "__main__":
    unittest.main()
