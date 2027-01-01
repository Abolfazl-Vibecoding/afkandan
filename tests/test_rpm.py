import shutil
import tempfile
import unittest
from pathlib import Path

from afkandan.core.errors import CommandExecutionError, ManagerError, ValidationError
from afkandan.core.managers.rpm import RpmManager
from tests.support import FakeRunner, by_program, fail, make_environment, make_package, ok, rpm_row


class RpmTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-rpm-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_manager(self, tools, responses=None):
        env = make_environment(self.tmp, tools)
        runner = FakeRunner(by_program(responses or {}))
        return RpmManager(env, runner), env, runner


class RpmStatusTests(RpmTestBase):
    def test_dnf_is_preferred_over_yum_rpm_and_zypper(self):
        manager, _, _ = self.make_manager(["rpm", "dnf", "yum", "zypper"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.removal_tool, "dnf remove")
        self.assertEqual(status.detected_tools, ("rpm", "dnf", "yum", "zypper"))

    def test_yum_used_when_dnf_absent(self):
        manager, _, _ = self.make_manager(["rpm", "yum"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.removal_tool, "yum remove")

    def test_rpm_only_fallback(self):
        manager, _, _ = self.make_manager(["rpm"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.removal_tool, "rpm -e")
        self.assertTrue(status.note)

    def test_zypper_only_is_reported_unsupported(self):
        manager, _, _ = self.make_manager(["rpm", "zypper"])
        status = manager.status()
        self.assertEqual(status.state, "unsupported")
        self.assertFalse(status.available)
        self.assertEqual(status.removal_tool, "")
        self.assertEqual(status.detected_tools, ("rpm", "zypper"))
        self.assertIn("zypper", status.note.lower())

    def test_dnf_wins_even_when_zypper_present(self):
        manager, _, _ = self.make_manager(["rpm", "zypper", "dnf"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.removal_tool, "dnf remove")

    def test_zypper_without_rpm_is_unavailable(self):
        manager, _, _ = self.make_manager(["zypper"])
        status = manager.status()
        self.assertEqual(status.state, "unavailable")
        self.assertEqual(status.detected_tools, ("zypper",))

    def test_missing_rpm_is_unavailable_even_with_dnf(self):
        manager, _, _ = self.make_manager(["dnf"])
        status = manager.status()
        self.assertEqual(status.state, "unavailable")
        self.assertEqual(status.detected_tools, ("dnf",))

    def test_no_tools_is_unavailable(self):
        manager, _, _ = self.make_manager([])
        status = manager.status()
        self.assertEqual(status.state, "unavailable")
        self.assertEqual(status.detected_tools, ())


class RpmListTests(RpmTestBase):
    def _stdout(self):
        return "\n".join(
            [
                rpm_row("bash", "5.2.26-3.fc42", "x86_64", "GNU Bourne Again shell"),
                rpm_row("glibc", "2.41-1.fc42", "x86_64", "C library"),
                rpm_row("glibc", "2.41-1.fc42", "i686", "C library"),
                rpm_row("gpg-pubkey", "1234", "noarch", "public key"),
                "bad row only",
                rpm_row("Bad Name;rm", "1.0", "noarch"),
                rpm_row("valid.pkg+name_1-2", "1.0", "noarch"),
                "",
            ]
        )

    def test_dnf_backend_listing(self):
        manager, env, runner = self.make_manager(["rpm", "dnf"], {"rpm": ok(self._stdout())})
        result = manager.list_packages()
        names = [pkg.name for pkg in result.packages]
        self.assertEqual(names, ["bash", "glibc", "glibc", "valid.pkg+name_1-2"])
        self.assertEqual(len({pkg.uid for pkg in result.packages}), 4)

        bash = result.packages[0]
        self.assertEqual(bash.source_label, "RPM / DNF")
        self.assertEqual(bash.remove_method, "dnf remove")
        self.assertTrue(bash.removable)
        self.assertEqual(bash.cautions, ())
        self.assertEqual(bash.details[0][1], "x86_64")
        self.assertTrue(bash.summary.startswith("GNU"))

        glibc_1, glibc_2 = result.packages[1], result.packages[2]
        self.assertNotEqual(glibc_1.uid, glibc_2.uid)
        self.assertTrue(glibc_1.cautions)
        self.assertIn("glibc", glibc_1.cautions[0])
        self.assertIn("dnf", glibc_1.cautions[0])
        self.assertEqual(glibc_1.cautions, glibc_2.cautions)

        self.assertEqual(len(result.issues), 2)
        for issue in result.issues:
            self.assertEqual(issue.source_id, "rpm")
            self.assertEqual(issue.severity, "warning")
            self.assertTrue(issue.detail)

        self.assertEqual(len(runner.calls), 1)
        argv = runner.calls[0].argv
        self.assertEqual(argv[0], env.which("rpm"))
        self.assertEqual(argv[1], "-qa")
        self.assertEqual(argv[2], "--qf")
        self.assertTrue(argv[3].startswith("%{NAME}"))
        self.assertEqual(runner.calls[0].env["LC_ALL"], "C")

    def test_yum_labels_and_cautions(self):
        manager, _, _ = self.make_manager(
            ["rpm", "yum"],
            {"rpm": ok("\n".join([rpm_row("glibc"), rpm_row("glibc", arch="i686")]))},
        )
        result = manager.list_packages()
        self.assertEqual(result.packages[0].source_label, "RPM / YUM")
        self.assertEqual(result.packages[0].remove_method, "yum remove")
        self.assertIn("yum", result.packages[0].cautions[0])

    def test_rpm_only_labels_and_cautions(self):
        manager, _, _ = self.make_manager(["rpm"], {"rpm": ok(rpm_row("bash"))})
        result = manager.list_packages()
        pkg = result.packages[0]
        self.assertEqual(pkg.source_label, "RPM")
        self.assertEqual(pkg.remove_method, "rpm -e")
        self.assertTrue(any("rpm -e" in line for line in pkg.cautions))

    def test_zypper_only_refuses_to_list(self):
        manager, _, runner = self.make_manager(["rpm", "zypper"], {"rpm": ok(rpm_row("bash"))})
        with self.assertRaises(ManagerError):
            manager.list_packages()
        self.assertEqual(runner.calls, [])

    def test_missing_rpm_raises_manager_error(self):
        manager, _, _ = self.make_manager(["dnf"])
        with self.assertRaises(ManagerError):
            manager.list_packages()

    def test_nonzero_exit_and_runner_failure_raise_manager_error(self):
        manager, _, _ = self.make_manager(["rpm", "dnf"], {"rpm": fail(1, stderr="rpmdb broken")})
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("rpmdb broken", ctx.exception.detail)

        manager2, _, _ = self.make_manager(
            ["rpm", "dnf"], {"rpm": CommandExecutionError("timeout", output="partial")}
        )
        with self.assertRaises(ManagerError) as ctx2:
            manager2.list_packages()
        self.assertIn("partial", ctx2.exception.detail)

    def test_summary_and_arch_are_sanitised(self):
        stdout = rpm_row("nano", "7.2-1", "\x1b[31mx86_64\x1b[0m", "\x1b[32meditor\x1b[0m")
        manager, _, _ = self.make_manager(["rpm", "dnf"], {"rpm": ok(stdout)})
        pkg = manager.list_packages().packages[0]
        self.assertEqual(pkg.summary, "editor")
        self.assertEqual(pkg.details[0][1], "x86_64")


class RpmRemovalActionTests(RpmTestBase):
    def test_dnf_removal_argv(self):
        manager, env, runner = self.make_manager(["rpm", "dnf", "yum", "zypper"])
        action = manager.removal_action(make_package("rpm", "bash"))
        self.assertEqual(action.argv, (env.which("dnf"), "remove", "-y", "--", "bash"))
        self.assertEqual(action.escalation, "admin")
        self.assertEqual(action.tool, "dnf")
        self.assertTrue(action.requires_admin)
        self.assertTrue(action.consequences)
        self.assertEqual(runner.calls, [])

    def test_yum_removal_argv(self):
        manager, env, _ = self.make_manager(["rpm", "yum"])
        action = manager.removal_action(make_package("rpm", "bash"))
        self.assertEqual(action.argv, (env.which("yum"), "remove", "-y", "--", "bash"))
        self.assertEqual(action.tool, "yum")

    def test_rpm_removal_argv(self):
        manager, env, _ = self.make_manager(["rpm"])
        action = manager.removal_action(make_package("rpm", "bash"))
        self.assertEqual(action.argv, (env.which("rpm"), "-e", "--", "bash"))
        self.assertEqual(action.tool, "rpm")
        self.assertTrue(any("rpm -e" in line for line in action.consequences))

    def test_zypper_only_refuses_removal(self):
        manager, _, runner = self.make_manager(["rpm", "zypper"])
        with self.assertRaises(ManagerError):
            manager.removal_action(make_package("rpm", "bash"))
        self.assertEqual(runner.calls, [])

    def test_no_removal_backend_raises_manager_error(self):
        manager, env, _ = self.make_manager(["rpm"])
        (Path(env.which("rpm"))).unlink()
        with self.assertRaises(ManagerError):
            manager.removal_action(make_package("rpm", "bash"))

    def test_wrong_manager_and_invalid_names_are_rejected(self):
        manager, _, _ = self.make_manager(["rpm", "dnf"])
        with self.assertRaises(ValidationError):
            manager.removal_action(make_package("apt", "bash"))
        for bad in ("bash -y", "--nodeps", "bash;id", "", "-bash", "bash\nrm"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    manager.removal_action(make_package("rpm", bad))

    def test_long_valid_name_is_passed_verbatim(self):
        manager, env, _ = self.make_manager(["rpm", "dnf"])
        name = "A" * 255
        action = manager.removal_action(make_package("rpm", name))
        self.assertEqual(action.argv, (env.which("dnf"), "remove", "-y", "--", name))


if __name__ == "__main__":
    unittest.main()
