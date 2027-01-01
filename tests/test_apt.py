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
from afkandan.core.managers.apt import AptManager
from tests.support import FakeRunner, apt_row, by_program, fail, make_environment, make_package, ok


class AptTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-apt-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_manager(self, tools, responses=None):
        env = make_environment(self.tmp, tools)
        runner = FakeRunner(by_program(responses or {}))
        return AptManager(env, runner), env, runner


class AptStatusTests(AptTestBase):
    def test_unavailable_without_dpkg_query(self):
        manager, _, _ = self.make_manager(["apt-get", "pkexec"])
        status = manager.status()
        self.assertEqual(status.state, "unavailable")
        self.assertFalse(status.available)
        self.assertEqual(status.detected_tools, ("apt-get",))
        self.assertTrue(status.note)

    def test_available_with_dpkg_query_and_apt_get(self):
        manager, _, _ = self.make_manager(["dpkg-query", "apt-get"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.detected_tools, ("dpkg-query", "apt-get"))
        self.assertEqual(status.removal_tool, "apt-get remove")
        self.assertTrue(status.note)

    def test_available_list_only_without_apt_get(self):
        manager, _, _ = self.make_manager(["dpkg-query"])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertEqual(status.detected_tools, ("dpkg-query",))
        self.assertEqual(status.removal_tool, "")
        self.assertTrue(status.note)


class AptListTests(AptTestBase):
    def test_list_parses_rows_and_skips_config_files(self):
        stdout = "\n".join(
            [
                apt_row("nano", "7.2-1", summary="small text editor"),
                apt_row("libc6:amd64", "2.39-0ubuntu1", arch="amd64"),
                apt_row("oldpkg", "1.0", status="deinstall ok config-files"),
                "",
                apt_row("bash", "5.2-2", essential="yes"),
                apt_row("libssl3", "3.0-1", protected="yes"),
                apt_row("both", "1.1", essential="yes", protected="yes"),
            ]
        )
        manager, env, runner = self.make_manager(
            ["dpkg-query", "apt-get"], {"dpkg-query": ok(stdout)}
        )
        result = manager.list_packages()
        self.assertEqual(result.issues, ())
        names = [pkg.name for pkg in result.packages]
        self.assertEqual(names, ["nano", "libc6:amd64", "bash", "libssl3", "both"])

        nano = result.packages[0]
        self.assertEqual(nano.uid, "apt:nano")
        self.assertEqual(nano.manager, "apt")
        self.assertEqual(nano.title, "nano")
        self.assertEqual(nano.version, "7.2-1")
        self.assertEqual(nano.source_label, "APT / DPKG")
        self.assertEqual(nano.summary, "small text editor")
        self.assertEqual(nano.remove_method, "apt-get remove")
        self.assertTrue(nano.removable)
        self.assertEqual(nano.unavailable_reason, "")
        self.assertEqual(nano.details[0][1], "amd64")

        self.assertEqual(result.packages[1].name, "libc6:amd64")

        essential = result.packages[2]
        self.assertFalse(essential.removable)
        self.assertIn("Essential", essential.unavailable_reason)
        self.assertNotIn("Protected", essential.unavailable_reason)
        self.assertTrue(essential.details)

        protected = result.packages[3]
        self.assertFalse(protected.removable)
        self.assertIn("Protected", protected.unavailable_reason)

        both = result.packages[4]
        self.assertFalse(both.removable)
        self.assertIn("Essential", both.unavailable_reason)
        self.assertIn("Protected", both.unavailable_reason)

        self.assertEqual(len(runner.calls), 1)
        argv = runner.calls[0].argv
        self.assertEqual(argv[0], env.which("dpkg-query"))
        self.assertEqual(argv[1], "-W")
        self.assertTrue(argv[2].startswith("-f="))
        self.assertEqual(runner.calls[0].env["LC_ALL"], "C")

    def test_without_apt_get_packages_are_list_only(self):
        manager, _, _ = self.make_manager(["dpkg-query"], {"dpkg-query": ok(apt_row("nano"))})
        result = manager.list_packages()
        self.assertEqual(len(result.packages), 1)
        self.assertFalse(result.packages[0].removable)
        self.assertTrue(result.packages[0].unavailable_reason)

    def test_malformed_rows_and_invalid_names_become_warnings(self):
        stdout = "\n".join(
            [
                "a\tb\tc",
                apt_row("Bad Name;rm", "1.0"),
                apt_row("nano"),
            ]
        )
        manager, _, _ = self.make_manager(["dpkg-query", "apt-get"], {"dpkg-query": ok(stdout)})
        result = manager.list_packages()
        self.assertEqual([pkg.name for pkg in result.packages], ["nano"])
        self.assertEqual(len(result.issues), 2)
        for issue in result.issues:
            self.assertEqual(issue.source_id, "apt")
            self.assertEqual(issue.severity, "warning")
            self.assertTrue(issue.message)
            self.assertTrue(issue.detail)

    def test_summary_and_version_are_sanitised(self):
        stdout = apt_row(
            "nano",
            "\x1b[31m7.2\x1b[0m",
            summary="\x1b[32meditor\x1b[0m  tool\x07",
        )
        manager, _, _ = self.make_manager(["dpkg-query", "apt-get"], {"dpkg-query": ok(stdout)})
        result = manager.list_packages()
        self.assertEqual(result.issues, ())
        self.assertEqual(result.packages[0].version, "7.2")
        self.assertEqual(result.packages[0].summary, "editor tool")

    def test_nonzero_exit_raises_manager_error_with_detail(self):
        manager, _, _ = self.make_manager(
            ["dpkg-query", "apt-get"],
            {"dpkg-query": fail(1, stderr="\x1b[31mdb error\x1b[0m")},
        )
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("db error", ctx.exception.detail)
        self.assertNotIn("\x1b", ctx.exception.detail)

    def test_runner_command_error_is_wrapped_and_sanitised(self):
        manager, _, _ = self.make_manager(
            ["dpkg-query", "apt-get"],
            {"dpkg-query": CommandExecutionError("timed out", output="partial\x1b[31m")},
        )
        with self.assertRaises(ManagerError) as ctx:
            manager.list_packages()
        self.assertIn("partial", ctx.exception.detail)
        self.assertNotIn("\x1b", ctx.exception.detail)

    def test_missing_dpkg_query_raises_manager_error(self):
        manager, _, _ = self.make_manager(["apt-get"])
        with self.assertRaises(ManagerError):
            manager.list_packages()


class AptRemovalActionTests(AptTestBase):
    def test_removal_uses_apt_get_remove_with_separator(self):
        manager, env, runner = self.make_manager(["dpkg-query", "apt-get"])
        action = manager.removal_action(make_package("apt", "nano"))
        self.assertEqual(
            action.argv, (env.which("apt-get"), "remove", "--assume-yes", "--", "nano")
        )
        self.assertEqual(action.escalation, "admin")
        self.assertEqual(action.tool, "apt-get")
        self.assertTrue(action.requires_admin)
        self.assertGreaterEqual(len(action.consequences), 3)
        flattened = " ".join(action.argv)
        for forbidden in ("purge", "autoremove", "auto-remove"):
            self.assertNotIn(forbidden, flattened)
        self.assertEqual(runner.calls, [])

    def test_multiarch_identifier_is_passed_exactly(self):
        manager, env, _ = self.make_manager(["dpkg-query", "apt-get"])
        action = manager.removal_action(make_package("apt", "libc6:amd64"))
        self.assertEqual(action.argv[-1], "libc6:amd64")
        self.assertEqual(action.argv[1:4], ("remove", "--assume-yes", "--"))

    def test_missing_apt_get_blocks_removal(self):
        manager, _, _ = self.make_manager(["dpkg-query"])
        with self.assertRaises(RemovalBlockedError):
            manager.removal_action(make_package("apt", "nano"))

    def test_wrong_manager_and_invalid_names_are_rejected(self):
        manager, _, _ = self.make_manager(["dpkg-query", "apt-get"])
        with self.assertRaises(ValidationError):
            manager.removal_action(make_package("snap", "nano"))
        for bad in ("nano; rm -rf /", "-y", "--help", "nano purge", "", "Nano"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    manager.removal_action(make_package("apt", bad))


if __name__ == "__main__":
    unittest.main()
