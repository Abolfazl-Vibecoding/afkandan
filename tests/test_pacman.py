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
from afkandan.core.managers.pacman import PacmanManager
from tests.support import FakeRunner, by_program, fail, make_environment, make_package, ok


class PacmanTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-pacman-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_manager(self, tools, responses=None):
        env = make_environment(self.tmp, tools)
        runner = FakeRunner(by_program(responses or {}))
        return PacmanManager(env, runner), env, runner


class PacmanStatusTests(PacmanTestBase):
    def test_unavailable_without_pacman(self):
        manager, _, _ = self.make_manager([])
        status = manager.status()
        self.assertEqual(status.state, "unavailable")
        self.assertFalse(status.available)

    def test_available_with_pacman(self):
        manager, _, _ = self.make_manager(["pacman"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.removal_tool, "pacman -R")
        self.assertEqual(status.detected_tools, ("pacman",))
        self.assertTrue(status.note)


class PacmanListTests(PacmanTestBase):
    def test_list_parses_rows_and_reports_bad_lines(self):
        stdout = "\n".join(
            [
                "bash 5.2.37-1",
                "linux 6.15.1.arch1-1",
                "   python-pip   25.0-1  ",
                "onlyonecolumn",
                "Bad;rm 1.0-1",
                "",
            ]
        )
        manager, env, runner = self.make_manager(["pacman"], {"pacman": ok(stdout)})
        result = manager.list_packages()
        self.assertEqual([pkg.name for pkg in result.packages], ["bash", "linux", "python-pip"])
        bash = result.packages[0]
        self.assertEqual(bash.uid, "pacman:bash")
        self.assertEqual(bash.manager, "pacman")
        self.assertEqual(bash.version, "5.2.37-1")
        self.assertEqual(bash.source_label, "Pacman")
        self.assertEqual(bash.remove_method, "pacman -R")
        self.assertTrue(bash.removable)
        self.assertTrue(bash.summary)

        self.assertEqual(len(result.issues), 2)
        for issue in result.issues:
            self.assertEqual(issue.source_id, "pacman")
            self.assertEqual(issue.severity, "warning")
            self.assertTrue(issue.detail)

        self.assertEqual(len(runner.calls), 1)
        self.assertEqual(runner.calls[0].argv, (env.which("pacman"), "-Q"))
        self.assertEqual(runner.calls[0].env["LC_ALL"], "C")

    def test_missing_pacman_raises_manager_error(self):
        manager, _, _ = self.make_manager([])
        with self.assertRaises(ManagerError):
            manager.list_packages()

    def test_nonzero_exit_raises_manager_error(self):
        manager, _, _ = self.make_manager(["pacman"], {"pacman": fail(1, stderr="database locked")})
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("database locked", ctx.exception.detail)

    def test_runner_error_is_wrapped(self):
        manager, _, _ = self.make_manager(
            ["pacman"], {"pacman": CommandExecutionError("timeout", output="partial")}
        )
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("partial", ctx.exception.detail)

    def test_version_is_sanitised(self):
        manager, _, _ = self.make_manager(
            ["pacman"], {"pacman": ok("nano \x1b[31m7.2-1\x1b[0m extra\n")}
        )
        # Three columns -> malformed; ANSI must not leak into issue detail.
        result = manager.list_packages()
        self.assertEqual(result.packages, ())
        self.assertEqual(len(result.issues), 1)
        self.assertNotIn("\x1b", result.issues[0].detail)

        manager2, _, _ = self.make_manager(
            ["pacman"], {"pacman": ok("nano \x1b[31m7.2-1\x1b[0m\n")}
        )
        pkg = manager2.list_packages().packages[0]
        self.assertEqual(pkg.version, "7.2-1")


class PacmanRemovalActionTests(PacmanTestBase):
    def test_removal_argv_uses_plain_R(self):
        manager, env, runner = self.make_manager(["pacman"])
        action = manager.removal_action(make_package("pacman", "nano"))
        self.assertEqual(action.argv, (env.which("pacman"), "-R", "--noconfirm", "--", "nano"))
        self.assertEqual(action.escalation, "admin")
        self.assertEqual(action.tool, "pacman")
        self.assertTrue(action.requires_admin)
        self.assertTrue(action.consequences)
        for forbidden in ("-Rns", "-Rs", "--recursive", "--dbonly", "-s", "-c"):
            self.assertNotIn(forbidden, action.argv)
        self.assertEqual(runner.calls, [])

    def test_missing_pacman_blocks_removal(self):
        manager, _, _ = self.make_manager([])
        with self.assertRaises(RemovalBlockedError):
            manager.removal_action(make_package("pacman", "nano"))

    def test_wrong_manager_and_invalid_names_are_rejected(self):
        manager, _, _ = self.make_manager(["pacman"])
        with self.assertRaises(ValidationError):
            manager.removal_action(make_package("rpm", "nano"))
        for bad in ("-Syu", "--noconfirm", "Bash", "nano;rm", "nano -R", ""):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    manager.removal_action(make_package("pacman", bad))


if __name__ == "__main__":
    unittest.main()
