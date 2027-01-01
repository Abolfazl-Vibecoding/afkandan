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
from afkandan.core.managers.snap import SnapManager
from tests.support import FakeRunner, by_program, fail, make_environment, make_package, ok

_HEADER = "Name               Version           Rev    Tracking         Publisher   Notes"
_ROWS = "\n".join(
    [
        _HEADER,
        "firefox            128.0.3-1         4793   latest/stable    mozilla✓    -",
        "core22             20240918          1722   latest/stable    canonical✓  base",
        "code               1.92.2            170000  latest/stable    vscode✓     classic",
        "bare               1.0               5      latest/stable    canonical✓  -",
        "snapd              2.63              24067  latest/stable    canonical✓  snapd",
        "bad line",
        "Bad_Name           1.0               1      latest/stable    someone     -",
        "",
    ]
)


class SnapTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-snap-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_manager(self, tools, responses=None):
        env = make_environment(self.tmp, tools)
        runner = FakeRunner(by_program(responses or {}))
        return SnapManager(env, runner), env, runner


class SnapStatusTests(SnapTestBase):
    def test_unavailable_without_snap(self):
        manager, _, _ = self.make_manager([])
        status = manager.status()
        self.assertEqual(status.state, "unavailable")
        self.assertFalse(status.available)

    def test_available_with_snap(self):
        manager, _, _ = self.make_manager(["snap"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.removal_tool, "snap remove")
        self.assertEqual(status.detected_tools, ("snap",))
        self.assertTrue(status.note)


class SnapListTests(SnapTestBase):
    def test_list_parses_columns_notes_and_protects_snapd(self):
        manager, env, runner = self.make_manager(["snap"], {"snap": ok(_ROWS)})
        result = manager.list_packages()
        self.assertEqual(
            [pkg.name for pkg in result.packages],
            ["firefox", "core22", "code", "bare", "snapd"],
        )
        firefox, core22, code, bare, snapd = result.packages

        self.assertEqual(firefox.uid, "snap:firefox")
        self.assertEqual(firefox.manager, "snap")
        self.assertEqual(firefox.title, "firefox")
        self.assertEqual(firefox.version, "128.0.3-1")
        self.assertEqual(firefox.source_label, "Snap")
        self.assertEqual(firefox.remove_method, "snap remove")
        self.assertTrue(firefox.removable)
        self.assertEqual(firefox.unavailable_reason, "")
        self.assertEqual(
            [value for _, value in firefox.details],
            ["4793", "latest/stable", "mozilla✓", "-"],
        )

        self.assertTrue(core22.removable)
        self.assertIn("base", core22.summary)
        self.assertTrue(code.removable)
        self.assertIn("classic", code.summary)
        self.assertTrue(bare.removable)
        self.assertTrue(bare.summary)

        self.assertFalse(snapd.removable)
        self.assertTrue(snapd.unavailable_reason)
        self.assertNotIn("snap remove", snapd.remove_method)

        self.assertEqual(len(result.issues), 2)
        for issue in result.issues:
            self.assertEqual(issue.source_id, "snap")
            self.assertEqual(issue.severity, "warning")
            self.assertTrue(issue.detail)

        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(runner.calls[0].argv, (env.which("snap"), "list"))
        self.assertEqual(runner.calls[0].env["LC_ALL"], "C")

    def test_row_with_minimum_five_columns_defaults_notes(self):
        stdout = "\n".join([_HEADER, "hello-world  6.0  42  latest/stable  canonical*"])
        manager, _, _ = self.make_manager(["snap"], {"snap": ok(stdout)})
        result = manager.list_packages()
        self.assertEqual(len(result.packages), 1)
        pkg = result.packages[0]
        self.assertEqual(pkg.name, "hello-world")
        self.assertEqual(pkg.details[-1][1], "-")

    def test_additional_note_columns_are_joined(self):
        stdout = "\n".join([_HEADER, "foo  1.0  1  latest/stable  pub  classic  devmode"])
        manager, _, _ = self.make_manager(["snap"], {"snap": ok(stdout)})
        pkg = manager.list_packages().packages[0]
        self.assertIn("classic", pkg.details[-1][1])
        self.assertIn("devmode", pkg.details[-1][1])
        self.assertIn("classic", pkg.summary)

    def test_header_only_or_empty_output_yields_nothing(self):
        manager, _, _ = self.make_manager(["snap"], {"snap": ok(_HEADER + "\n")})
        result = manager.list_packages()
        self.assertEqual(result.packages, ())
        self.assertEqual(result.issues, ())

        manager2, _, _ = self.make_manager(["snap"], {"snap": ok("\n \n")})
        result2 = manager2.list_packages()
        self.assertEqual(result2.packages, ())
        self.assertEqual(result2.issues, ())

    def test_unrecognised_header_raises_manager_error(self):
        manager, _, runner = self.make_manager(
            ["snap"], {"snap": ok("Something Else\nfoo  1.0  1  latest/stable  pub  -")}
        )
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("Something Else", ctx.exception.detail)
        self.assertEqual(len(runner.calls), 1)

    def test_version_and_publisher_are_sanitised(self):
        stdout = "\n".join(
            [_HEADER, "foo  \x1b[31m1.0\x1b[0m  1  \x1b[32mlatest/stable\x1b[0m  pub\x07  -"]
        )
        manager, _, _ = self.make_manager(["snap"], {"snap": ok(stdout)})
        pkg = manager.list_packages().packages[0]
        self.assertEqual(pkg.version, "1.0")
        self.assertEqual(pkg.details[1][1], "latest/stable")

    def test_missing_snap_raises_manager_error(self):
        manager, _, _ = self.make_manager([])
        with self.assertRaises(ManagerError):
            manager.list_packages()

    def test_nonzero_exit_and_runner_error_raise_manager_error(self):
        manager, _, _ = self.make_manager(["snap"], {"snap": fail(1, stderr="snapd not running")})
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("snapd not running", ctx.exception.detail)

        manager2, _, _ = self.make_manager(
            ["snap"], {"snap": CommandExecutionError("timeout", output="partial")}
        )
        with self.assertRaises(ManagerError) as ctx2:
            manager2.list_packages()
        self.assertIn("partial", ctx2.exception.detail)


class SnapRemovalActionTests(SnapTestBase):
    def test_removal_argv(self):
        manager, env, runner = self.make_manager(["snap"])
        action = manager.removal_action(make_package("snap", "firefox"))
        self.assertEqual(action.argv, (env.which("snap"), "remove", "firefox"))
        self.assertEqual(action.escalation, "admin")
        self.assertEqual(action.tool, "snap")
        self.assertTrue(action.requires_admin)
        self.assertGreaterEqual(len(action.consequences), 3)
        self.assertFalse(any("--purge" in part for part in action.argv))
        self.assertEqual(runner.calls, [])

    def test_instance_snap_name_is_passed_verbatim(self):
        manager, env, _ = self.make_manager(["snap"])
        action = manager.removal_action(make_package("snap", "firefox_esnap"))
        self.assertEqual(action.argv, (env.which("snap"), "remove", "firefox_esnap"))

    def test_core_base_snap_is_removable(self):
        manager, env, _ = self.make_manager(["snap"])
        action = manager.removal_action(make_package("snap", "core22"))
        self.assertEqual(action.argv, (env.which("snap"), "remove", "core22"))

    def test_snapd_is_protected_even_for_forged_package(self):
        manager, _, runner = self.make_manager(["snap"])
        with self.assertRaises(ManagerError):
            manager.removal_action(make_package("snap", "snapd"))
        self.assertEqual(runner.calls, [])

    def test_missing_snap_blocks_removal(self):
        manager, _, _ = self.make_manager([])
        with self.assertRaises(RemovalBlockedError):
            manager.removal_action(make_package("snap", "firefox"))

    def test_wrong_manager_and_invalid_names_are_rejected(self):
        manager, _, _ = self.make_manager(["snap"])
        with self.assertRaises(ValidationError):
            manager.removal_action(make_package("apt", "firefox"))
        for bad in ("Firefox", "foo;bar", "foo bar", "foo_bar_baz", "a" * 41, "_foo", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    manager.removal_action(make_package("snap", bad))


if __name__ == "__main__":
    unittest.main()
