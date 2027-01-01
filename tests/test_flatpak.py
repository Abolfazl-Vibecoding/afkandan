import shutil
import tempfile
import unittest
from pathlib import Path

from afkandan.core.errors import (
    CommandExecutionError,
    ManagerError,
    RemovalBlockedError,
    ValidationError,
)
from afkandan.core.managers.flatpak import FlatpakManager
from tests.support import FakeRunner, by_program, fail, make_environment, make_package, ok


class FlatpakTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-flatpak-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_manager(self, tools, responses=None):
        env = make_environment(self.tmp, tools)
        runner = FakeRunner(by_program(responses or {}))
        return FlatpakManager(env, runner), env, runner


class FlatpakStatusTests(FlatpakTestBase):
    def test_unavailable_without_flatpak(self):
        manager, _, _ = self.make_manager([])
        status = manager.status()
        self.assertEqual(status.state, "unavailable")
        self.assertFalse(status.available)

    def test_available_with_flatpak(self):
        manager, _, _ = self.make_manager(["flatpak"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.removal_tool, "flatpak uninstall")
        self.assertEqual(status.detected_tools, ("flatpak",))
        self.assertTrue(status.note)


class FlatpakListTests(FlatpakTestBase):
    def _stdout(self):
        return "\n".join(
            [
                "com.usebottles.bottles\tBottles\t51.13\tdistro\tuser",
                "org.localsend.localsend_app\tLocalSend\t2.1.0\tflathub\tsystem",
                "org.gnome.Calculator\tCalculator\t48.0\tflathub",
                "app.legacy\tLegacy\t1.0\tflathub\tcustom-install",
                "org..bad\tBad\t1.0\tflathub\tsystem",
                "org.good.BadInstall\tGood\t1.0\tflathub\tbad;install",
                "too\tfew\tcols",
                "",
            ]
        )

    def test_list_parses_apps_scopes_and_reports_bad_rows(self):
        manager, env, runner = self.make_manager(["flatpak"], {"flatpak": ok(self._stdout())})
        result = manager.list_packages()
        self.assertEqual(
            [pkg.name for pkg in result.packages],
            [
                "com.usebottles.bottles",
                "org.localsend.localsend_app",
                "org.gnome.Calculator",
                "app.legacy",
            ],
        )
        bottles, localsend, calculator, legacy = result.packages

        self.assertEqual(bottles.uid, "flatpak:user:com.usebottles.bottles")
        self.assertEqual(bottles.manager, "flatpak")
        self.assertEqual(bottles.title, "Bottles")
        self.assertEqual(bottles.version, "51.13")
        self.assertIn("Flatpak", bottles.source_label)
        self.assertIn("distro", bottles.source_label)
        self.assertTrue(bottles.remove_method.startswith("flatpak uninstall"))
        self.assertTrue(bottles.removable)
        self.assertEqual(bottles.installation, "user")
        self.assertEqual(bottles.details[0][1], "com.usebottles.bottles")
        self.assertEqual(bottles.details[1][1], "distro")
        self.assertEqual(len(bottles.details), 3)

        self.assertEqual(localsend.installation, "system")
        self.assertEqual(calculator.installation, "system")  # default when column absent
        self.assertEqual(calculator.title, "Calculator")
        self.assertEqual(legacy.installation, "custom-install")
        self.assertIn("custom-install", legacy.source_label)
        self.assertEqual(bottles.uid, "flatpak:user:com.usebottles.bottles")
        self.assertEqual(calculator.uid, "flatpak:system:org.gnome.Calculator")

        self.assertEqual(len(result.issues), 3)
        for issue in result.issues:
            self.assertEqual(issue.source_id, "flatpak")
            self.assertEqual(issue.severity, "warning")
            self.assertTrue(issue.detail)

        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(
            runner.calls[0].argv,
            (
                env.which("flatpak"),
                "list",
                "--app",
                "--columns=application,name,version,origin,installation",
            ),
        )
        self.assertEqual(runner.calls[0].env["LC_ALL"], "C")

    def test_same_app_in_two_installations_has_distinct_uids(self):
        stdout = "\n".join(
            [
                "org.example.App\tExample\t1.0\tflathub\tsystem",
                "org.example.App\tExample\t1.0\tflathub\tuser",
            ]
        )
        manager, _, _ = self.make_manager(["flatpak"], {"flatpak": ok(stdout)})
        result = manager.list_packages()
        self.assertEqual(len(result.packages), 2)
        self.assertNotEqual(result.packages[0].uid, result.packages[1].uid)
        self.assertEqual({pkg.installation for pkg in result.packages}, {"system", "user"})

    def test_title_falls_back_to_app_id_and_values_are_sanitised(self):
        stdout = "org.example.App\t\t\x1b[31m2.0\x1b[0m\t\x1b[32mflathub\x1b[0m\n"
        manager, _, _ = self.make_manager(["flatpak"], {"flatpak": ok(stdout)})
        pkg = manager.list_packages().packages[0]
        self.assertEqual(pkg.title, "org.example.App")
        self.assertEqual(pkg.version, "2.0")
        self.assertEqual(pkg.installation, "system")
        self.assertEqual(pkg.details[1][1], "flathub")

    def test_empty_output_is_not_an_error(self):
        manager, _, _ = self.make_manager(["flatpak"], {"flatpak": ok("\n\n")})
        result = manager.list_packages()
        self.assertEqual(result.packages, ())
        self.assertEqual(result.issues, ())

    def test_missing_flatpak_raises_manager_error(self):
        manager, _, _ = self.make_manager([])
        with self.assertRaises(ManagerError):
            manager.list_packages()

    def test_nonzero_exit_and_runner_error_raise_manager_error(self):
        manager, _, _ = self.make_manager(
            ["flatpak"], {"flatpak": fail(1, stderr="no installations")}
        )
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("no installations", ctx.exception.detail)

        manager2, _, _ = self.make_manager(
            ["flatpak"], {"flatpak": CommandExecutionError("timeout", output="partial")}
        )
        with self.assertRaises(ManagerError) as ctx2:
            manager2.list_packages()
        self.assertIn("partial", ctx2.exception.detail)


class FlatpakRemovalActionTests(FlatpakTestBase):
    def test_system_installation_uses_flatpaks_own_polkit(self):
        manager, env, runner = self.make_manager(["flatpak", "pkexec"])
        package = make_package("flatpak", "org.gnome.Calculator", installation="system")
        action = manager.removal_action(package)
        self.assertEqual(
            action.argv,
            (
                env.which("flatpak"),
                "uninstall",
                "--noninteractive",
                "--assumeyes",
                "--system",
                "org.gnome.Calculator",
            ),
        )
        self.assertEqual(action.escalation, "self-polkit")
        self.assertEqual(action.tool, "flatpak")
        self.assertTrue(action.requires_admin)
        self.assertTrue(action.consequences)
        for forbidden in ("--delete-data", "--unused", "--user", "--installation"):
            self.assertFalse(any(forbidden in part for part in action.argv))
        self.assertEqual(runner.calls, [])

    def test_user_installation_needs_no_privilege(self):
        manager, env, _ = self.make_manager(["flatpak", "pkexec"])
        package = make_package("flatpak", "com.usebottles.bottles", installation="user")
        action = manager.removal_action(package)
        self.assertEqual(
            action.argv,
            (
                env.which("flatpak"),
                "uninstall",
                "--noninteractive",
                "--assumeyes",
                "--user",
                "com.usebottles.bottles",
            ),
        )
        self.assertEqual(action.escalation, "none")
        self.assertFalse(action.requires_admin)

    def test_custom_installation_uses_named_flag_and_polkit(self):
        manager, env, _ = self.make_manager(["flatpak"])
        package = make_package("flatpak", "org.localsend.localsend_app", installation="team_1.prod")
        action = manager.removal_action(package)
        self.assertEqual(
            action.argv,
            (
                env.which("flatpak"),
                "uninstall",
                "--noninteractive",
                "--assumeyes",
                "--installation=team_1.prod",
                "org.localsend.localsend_app",
            ),
        )
        self.assertEqual(action.escalation, "self-polkit")
        self.assertTrue(any("team_1.prod" in line for line in action.consequences))

    def test_invalid_installation_is_rejected(self):
        manager, _, _ = self.make_manager(["flatpak"])
        for installation in ("", "../evil", "system; rm", "-x", "a b", "x" * 65):
            with self.subTest(installation=installation):
                package = make_package("flatpak", "org.gnome.Calculator", installation=installation)
                with self.assertRaises(ValidationError):
                    manager.removal_action(package)

    def test_invalid_app_id_and_wrong_manager_are_rejected(self):
        manager, _, _ = self.make_manager(["flatpak"])
        with self.assertRaises(ValidationError):
            manager.removal_action(
                make_package("apt", "org.gnome.Calculator", installation="system")
            )
        for bad in ("org..bad", "org.gnome.Calc;rm", "--user", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    manager.removal_action(make_package("flatpak", bad, installation="system"))

    def test_missing_flatpak_blocks_removal(self):
        manager, _, _ = self.make_manager([])
        with self.assertRaises(RemovalBlockedError):
            manager.removal_action(
                make_package("flatpak", "org.gnome.Calculator", installation="system")
            )


if __name__ == "__main__":
    unittest.main()
