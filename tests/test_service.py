import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from afkandan.core.errors import (
    CommandExecutionError,
    ManagerError,
    ValidationError,
)
from afkandan.core.managers import AptManager, PackageManager
from afkandan.core.models import (
    CollectionResult,
    ManagerStatus,
    RemovalPlan,
)
from afkandan.core.runner import CommandResult
from afkandan.core.service import InventoryService
from tests.support import (
    FakeRunner,
    apt_row,
    by_program,
    fail,
    make_environment,
    make_package,
    ok,
)

_ALL_TOOLS = ["dpkg-query", "apt-get", "rpm", "dnf", "pacman", "flatpak", "snap", "pkexec"]


class ServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-service-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def make_service(self, tools, handler=None, *, euid=1000, distro="ubuntu", extra_env=None):
        env = make_environment(self.tmp, tools, euid=euid, distro=distro, extra_env=extra_env)
        runner = FakeRunner(handler)
        return InventoryService(env, runner), env, runner


class PrepareRemovalTests(ServiceTestBase):
    def test_apt_plan_is_wrapped_with_pkexec_and_never_executes(self):
        service, env, runner = self.make_service(["dpkg-query", "apt-get", "pkexec"])
        package = make_package("apt", "nano")
        plan = service.prepare_removal(package)
        self.assertIs(plan.package, package)
        self.assertTrue(plan.executable)
        self.assertEqual(plan.blocked_reason, "")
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
        self.assertTrue(plan.requires_admin)
        self.assertEqual(plan.privilege_method, "pkexec")
        self.assertTrue(plan.privilege_note)
        self.assertEqual(plan.tool, "apt-get")
        self.assertTrue(plan.consequences)
        self.assertEqual(runner.calls, [])

    def test_root_plan_runs_tool_directly(self):
        service, env, _ = self.make_service(["dpkg-query", "apt-get", "pkexec"], euid=0)
        plan = service.prepare_removal(make_package("apt", "nano"))
        self.assertEqual(plan.argv, (env.which("apt-get"), "remove", "--assume-yes", "--", "nano"))
        self.assertEqual(plan.privilege_method, "root")
        self.assertEqual(plan.display_command, "apt-get remove --assume-yes -- nano")
        self.assertTrue(plan.executable)

    def test_sudo_noninteractive_fallback_plan(self):
        service, env, _ = self.make_service(["dpkg-query", "apt-get", "sudo"])
        plan = service.prepare_removal(make_package("apt", "nano"))
        self.assertEqual(
            plan.argv,
            (
                env.which("sudo"),
                "-n",
                env.which("apt-get"),
                "remove",
                "--assume-yes",
                "--",
                "nano",
            ),
        )
        self.assertEqual(plan.privilege_method, "sudo-nopasswd")
        self.assertEqual(plan.display_command, "sudo -n apt-get remove --assume-yes -- nano")
        self.assertTrue(plan.executable)

    def test_missing_escalation_tool_blocks_admin_plan(self):
        service, _, runner = self.make_service(["dpkg-query", "apt-get"])
        plan = service.prepare_removal(make_package("apt", "nano"))
        self.assertFalse(plan.executable)
        self.assertTrue(plan.blocked_reason)
        self.assertEqual(plan.argv, ())
        self.assertEqual(plan.display_command, "")
        self.assertEqual(plan.tool, "apt-get")
        self.assertEqual(runner.calls, [])

    def test_snap_and_apt_use_admin_escalation(self):
        service, env, _ = self.make_service(_ALL_TOOLS)
        snap_plan = service.prepare_removal(make_package("snap", "firefox"))
        self.assertEqual(
            snap_plan.argv, (env.which("pkexec"), env.which("snap"), "remove", "firefox")
        )
        self.assertEqual(snap_plan.privilege_method, "pkexec")
        htop_plan = service.prepare_removal(make_package("apt", "htop"))
        self.assertEqual(
            htop_plan.argv[-5:],
            (env.which("apt-get"), "remove", "--assume-yes", "--", "htop"),
        )

    def test_flatpak_user_plan_needs_no_escalation(self):
        service, env, _ = self.make_service(_ALL_TOOLS)
        plan = service.prepare_removal(
            make_package("flatpak", "com.usebottles.bottles", installation="user")
        )
        self.assertTrue(plan.executable)
        self.assertEqual(
            plan.argv,
            (
                env.which("flatpak"),
                "uninstall",
                "--noninteractive",
                "--assumeyes",
                "--user",
                "com.usebottles.bottles",
            ),
        )
        self.assertFalse(plan.requires_admin)
        self.assertEqual(plan.privilege_method, "none")
        self.assertEqual(plan.tool, "flatpak")
        self.assertTrue(plan.consequences)

    def test_flatpak_system_plan_uses_flatpak_polkit_not_pkexec(self):
        service, env, _ = self.make_service(_ALL_TOOLS)
        plan = service.prepare_removal(
            make_package("flatpak", "org.gnome.Calculator", installation="system")
        )
        self.assertTrue(plan.executable)
        self.assertEqual(plan.argv[0], env.which("flatpak"))
        self.assertNotIn(env.which("pkexec"), plan.argv)
        self.assertEqual(plan.privilege_method, "polkit-self")
        self.assertTrue(plan.requires_admin)
        self.assertEqual(plan.display_command.split()[0], "flatpak")

    def test_non_removable_package_is_blocked_with_reason(self):
        service, _, runner = self.make_service(_ALL_TOOLS)
        package = make_package("apt", "bash", removable=False, unavailable_reason="دلیل آزمایشی")
        plan = service.prepare_removal(package)
        self.assertFalse(plan.executable)
        self.assertEqual(plan.blocked_reason, "دلیل آزمایشی")
        self.assertEqual(plan.argv, ())
        self.assertEqual(plan.display_command, "")
        self.assertEqual(runner.calls, [])

    def test_unknown_manager_is_blocked(self):
        service, _, _ = self.make_service(_ALL_TOOLS)
        plan = service.prepare_removal(make_package("zypper", "bash"))
        self.assertFalse(plan.executable)
        self.assertTrue(plan.blocked_reason)
        self.assertEqual(plan.argv, ())

    def test_appimage_package_is_blocked_even_if_marked_removable(self):
        service, _, _ = self.make_service(_ALL_TOOLS)
        package = make_package("appimage", "simba.AppImage", removable=True)
        plan = service.prepare_removal(package)
        self.assertFalse(plan.executable)
        self.assertTrue(plan.blocked_reason)
        self.assertEqual(plan.argv, ())
        self.assertEqual(plan.display_command, "")

    def test_forged_names_for_every_manager_are_blocked(self):
        service, _, runner = self.make_service(_ALL_TOOLS)
        forged = (
            make_package("apt", "bash; rm -rf /"),
            make_package("rpm", "-e"),
            make_package("rpm", "bash --nodeps"),
            make_package("pacman", "--noconfirm"),
            make_package("flatpak", "org.gnome.Calc;rm", installation="system"),
            make_package("snap", "firefox;rm"),
            make_package("snap", "snapd"),
        )
        for package in forged:
            with self.subTest(package=(package.manager, package.name)):
                plan = service.prepare_removal(package)
                self.assertFalse(plan.executable)
                self.assertTrue(plan.blocked_reason)
                self.assertEqual(plan.argv, ())
                self.assertEqual(plan.display_command, "")
        self.assertEqual(runner.calls, [])

    def test_zypper_only_system_blocks_rpm_removal(self):
        service, _, _ = self.make_service(["rpm", "zypper", "pkexec"])
        plan = service.prepare_removal(make_package("rpm", "bash"))
        self.assertFalse(plan.executable)
        self.assertTrue(plan.blocked_reason)
        self.assertEqual(plan.argv, ())

    def test_invalid_flatpak_installation_is_blocked(self):
        service, _, _ = self.make_service(_ALL_TOOLS)
        plan = service.prepare_removal(
            make_package("flatpak", "org.gnome.Calculator", installation="../evil")
        )
        self.assertFalse(plan.executable)
        self.assertTrue(plan.blocked_reason)
        self.assertEqual(plan.argv, ())

    def test_prepare_removal_rejects_non_package(self):
        service, _, _ = self.make_service(_ALL_TOOLS)
        for bad in (None, "nano", {"manager": "apt", "name": "nano"}, 42):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    service.prepare_removal(bad)  # type: ignore[arg-type]


class ExecuteRemovalTests(ServiceTestBase):
    def _plan(self, service, manager="apt", name="nano", **kwargs):
        return service.prepare_removal(make_package(manager, name, **kwargs))

    def test_successful_removal_streams_sanitised_output(self):
        def handler(call):
            if call.program == "pkexec":
                call.emit("\x1b[32mRemoving nano\x1b[0m\r\n")
                call.emit("progress\x07\n")
                return CommandResult(call.argv, 0, "done\x1b[0m\n", "")
            return fail(127, stderr="unexpected")

        service, env, runner = self.make_service(
            ["dpkg-query", "apt-get", "pkexec"],
            handler,
            extra_env={"SECRET_TOKEN": "hidden", "LD_PRELOAD": "/tmp/evil.so"},
        )
        plan = self._plan(service)
        delivered: list[str] = []
        outcome = service.execute_removal(plan, on_output=delivered.append)

        self.assertTrue(outcome.success)
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual(outcome.output, "done")
        self.assertTrue(outcome.message)
        self.assertEqual(outcome.command_display, plan.display_command)
        self.assertEqual(outcome.package, plan.package)
        self.assertEqual(delivered, ["Removing nano\n", "progress\n"])

        self.assertEqual(len(runner.calls), 1)
        call = runner.calls[0]
        self.assertEqual(call.argv, plan.argv)
        self.assertEqual(call.timeout, env.removal_timeout)
        self.assertEqual(call.env["LC_ALL"], "C")
        self.assertNotIn("SECRET_TOKEN", call.env)
        self.assertNotIn("LD_PRELOAD", call.env)
        self.assertIsNotNone(call.on_output)

    def test_execution_without_output_callback_still_succeeds(self):
        def handler(call):
            return CommandResult(call.argv, 0, "ok\n", "")

        service, _, _ = self.make_service(["dpkg-query", "apt-get", "pkexec"], handler)
        plan = self._plan(service)
        outcome = service.execute_removal(plan)
        self.assertTrue(outcome.success)
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual(outcome.output, "ok")

    def test_forged_plan_argv_is_ignored_and_rebuilt(self):
        calls = []

        def handler(call):
            calls.append(call.argv)
            return CommandResult(call.argv, 0, "removed\n", "")

        service, env, runner = self.make_service(["dpkg-query", "apt-get", "pkexec"], handler)
        real_plan = self._plan(service)
        forged_plan = replace(
            real_plan,
            argv=("/bin/rm", "-rf", "/"),
            display_command="rm -rf /",
            privilege_method="none",
            requires_admin=False,
            tool="rm",
            blocked_reason="",
        )
        outcome = service.execute_removal(forged_plan)
        self.assertTrue(outcome.success)
        self.assertEqual(outcome.command_display, real_plan.display_command)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0], real_plan.argv)
        self.assertNotIn("/bin/rm", calls[0])
        self.assertEqual(runner.calls[0].argv, real_plan.argv)

    def test_forged_package_name_inside_plan_is_blocked_before_running(self):
        service, _, runner = self.make_service(_ALL_TOOLS, by_program({}))
        real_plan = self._plan(service)
        forged = replace(real_plan, package=make_package("apt", "nano; rm -rf /"))
        outcome = service.execute_removal(forged)
        self.assertFalse(outcome.success)
        self.assertIsNone(outcome.returncode)
        self.assertEqual(outcome.output, "")
        self.assertTrue(outcome.message)
        self.assertEqual(outcome.command_display, "")
        self.assertEqual(runner.calls, [])

    def test_forged_non_removable_and_appimage_packages_never_run(self):
        service, _, runner = self.make_service(_ALL_TOOLS, by_program({}))
        for package in (
            make_package("apt", "bash", removable=False, unavailable_reason="protected"),
            make_package("appimage", "simba.AppImage", removable=True),
            make_package("snap", "snapd"),
            make_package("unknown", "x"),
        ):
            with self.subTest(package=(package.manager, package.name)):
                plan = RemovalPlan(
                    package=package,
                    argv=("/bin/rm", "-rf", "/"),
                    display_command="rm -rf /",
                    requires_admin=False,
                    privilege_method="none",
                    privilege_note="",
                    consequences=(),
                )
                outcome = service.execute_removal(plan)
                self.assertFalse(outcome.success)
                self.assertIsNone(outcome.returncode)
                self.assertTrue(outcome.message)
                self.assertEqual(outcome.command_display, "")
        self.assertEqual(runner.calls, [])

    def test_execute_removal_validates_plan_object(self):
        service, _, _ = self.make_service(_ALL_TOOLS)
        bad_objects = (
            None,
            "apt-get remove nano",
            ("apt-get", "remove", "nano"),
            RemovalPlan(
                package="nano",  # type: ignore[arg-type]
                argv=("apt-get", "remove", "nano"),
                display_command="apt-get remove nano",
                requires_admin=False,
                privilege_method="none",
                privilege_note="",
                consequences=(),
            ),
        )
        for bad in bad_objects:
            with self.subTest(bad=type(bad).__name__):
                with self.assertRaises(ValidationError):
                    service.execute_removal(bad)  # type: ignore[arg-type]

    def test_pkexec_failure_126_reports_cancelled_authentication(self):
        service, _, _ = self.make_service(
            ["pkexec", "apt-get"],
            {"pkexec": fail(126, stderr="\x1b[31mRequest dismissed\x1b[0m")},
        )
        outcome = service.execute_removal(self._plan(service))
        self.assertFalse(outcome.success)
        self.assertEqual(outcome.returncode, 126)
        self.assertEqual(outcome.output, "Request dismissed")
        self.assertIn("Polkit", outcome.message)
        self.assertTrue(outcome.command_display)

    def test_pkexec_failure_127_reports_authentication_or_tool_failure(self):
        service, _, _ = self.make_service(
            ["pkexec", "apt-get"], {"pkexec": fail(127, stderr="not authorized")}
        )
        outcome = service.execute_removal(self._plan(service))
        self.assertFalse(outcome.success)
        self.assertEqual(outcome.returncode, 127)
        self.assertIn("اجرا نشد", outcome.message)
        self.assertNotIn("126", outcome.message)

    def test_generic_failure_reports_exit_code_and_clean_output(self):
        service, _, _ = self.make_service(
            ["pkexec", "apt-get"],
            {
                "pkexec": fail(
                    1, stdout="E: Unable to locate package\n", stderr="\x1b[31mboom\x1b[0m"
                )
            },
        )
        outcome = service.execute_removal(self._plan(service))
        self.assertFalse(outcome.success)
        self.assertEqual(outcome.returncode, 1)
        self.assertIn("1", outcome.message)
        self.assertIn("E: Unable to locate package", outcome.output)
        self.assertIn("boom", outcome.output)
        self.assertNotIn("\x1b", outcome.output)

    def test_sudo_nopasswd_password_required_message(self):
        service, _, _ = self.make_service(
            ["apt-get", "sudo"],
            {"sudo": fail(1, stderr="sudo: a password is required\n")},
        )
        plan = self._plan(service)
        self.assertEqual(plan.privilege_method, "sudo-nopasswd")
        outcome = service.execute_removal(plan)
        self.assertFalse(outcome.success)
        self.assertEqual(outcome.returncode, 1)
        self.assertIn("sudo", outcome.message)
        self.assertIn("رمز", outcome.message)

    def test_sudo_nopasswd_other_failure_uses_generic_message(self):
        service, _, _ = self.make_service(
            ["apt-get", "sudo"],
            {"sudo": fail(2, stderr="E: something else\n")},
        )
        outcome = service.execute_removal(self._plan(service))
        self.assertFalse(outcome.success)
        self.assertEqual(outcome.returncode, 2)
        self.assertIn("2", outcome.message)
        self.assertNotIn("رمز", outcome.message)

    def test_runner_command_error_is_reported_as_failed_outcome(self):
        def handler(call):
            raise CommandExecutionError(
                "مهلت اجرای فرمان به پایان رسید.", output="\x1b[31mpartial\x1b[0m"
            )

        service, _, _ = self.make_service(["dpkg-query", "apt-get", "pkexec"], handler)
        plan = self._plan(service)
        outcome = service.execute_removal(plan)
        self.assertFalse(outcome.success)
        self.assertIsNone(outcome.returncode)
        self.assertEqual(outcome.output, "partial")
        self.assertIn("مهلت", outcome.message)
        self.assertEqual(outcome.command_display, plan.display_command)

    def test_unexpected_runner_exception_does_not_escape(self):
        def handler(call):
            raise RuntimeError("boom\x1b[31m")

        service, _, _ = self.make_service(["dpkg-query", "apt-get", "pkexec"], handler)
        outcome = service.execute_removal(self._plan(service))
        self.assertFalse(outcome.success)
        self.assertIsNone(outcome.returncode)
        self.assertEqual(outcome.output, "")
        self.assertIn("boom", outcome.message)
        self.assertNotIn("\x1b", outcome.message)

    def test_root_removal_calls_tool_directly(self):
        service, env, runner = self.make_service(
            ["dpkg-query", "apt-get"],
            {"apt-get": ok("removed\n")},
            euid=0,
        )
        plan = self._plan(service)
        outcome = service.execute_removal(plan)
        self.assertTrue(outcome.success)
        self.assertEqual(
            runner.calls[0].argv,
            (env.which("apt-get"), "remove", "--assume-yes", "--", "nano"),
        )
        self.assertEqual(plan.privilege_method, "root")


class _BrokenStatusManager(PackageManager):
    id = "broken-status"
    display_name = "Broken Status"

    def status(self):
        raise RuntimeError("status exploded")

    def list_packages(self):
        raise AssertionError("list_packages must not be called")

    def removal_action(self, package):
        raise AssertionError("removal_action must not be called")


class _BrokenListManager(PackageManager):
    id = "broken-list"
    display_name = "Broken List"

    def status(self):
        return ManagerStatus(id=self.id, display_name=self.display_name, state="available")

    def list_packages(self):
        raise RuntimeError("list exploded\x1b[31m")

    def removal_action(self, package):
        raise AssertionError("removal_action must not be called")


class _ManagerErrorManager(PackageManager):
    id = "manager-error"
    display_name = "Manager Error"

    def status(self):
        return ManagerStatus(id=self.id, display_name=self.display_name, state="available")

    def list_packages(self):
        raise ManagerError("listing failed", detail="\x1b[31mdetail from tool\x1b[0m")

    def removal_action(self, package):
        raise AssertionError("removal_action must not be called")


class _CommandErrorManager(PackageManager):
    id = "cmd-error"
    display_name = "Command Error"

    def status(self):
        return ManagerStatus(id=self.id, display_name=self.display_name, state="available")

    def list_packages(self):
        raise CommandExecutionError("runner exploded", output="\x1b[31mraw output\x1b[0m")

    def removal_action(self, package):
        raise AssertionError("removal_action must not be called")


class _UnsupportedManager(PackageManager):
    id = "unsupported"
    display_name = "Unsupported Source"

    def status(self):
        return ManagerStatus(
            id=self.id,
            display_name=self.display_name,
            state="unsupported",
            note="not supported on this distribution",
        )

    def list_packages(self):
        raise AssertionError("unsupported source must not be listed")

    def removal_action(self, package):
        raise AssertionError("removal_action must not be called")


class _EmptyOtherManager(PackageManager):
    id = "other"
    display_name = "Other Source"

    def status(self):
        return ManagerStatus(id=self.id, display_name=self.display_name, state="available")

    def list_packages(self):
        return CollectionResult()

    def removal_action(self, package):
        raise AssertionError("removal_action must not be called")


class ScanIsolationTests(ServiceTestBase):
    def test_broken_sources_are_isolated_and_reported(self):
        env = make_environment(self.tmp, ["dpkg-query", "apt-get"], distro="ubuntu")
        runner = FakeRunner(
            by_program(
                {"dpkg-query": ok("\n".join([apt_row("nano"), apt_row("bash", essential="yes")]))}
            )
        )
        managers = [
            _BrokenStatusManager(env, runner),
            AptManager(env, runner),
            _BrokenListManager(env, runner),
            _ManagerErrorManager(env, runner),
            _CommandErrorManager(env, runner),
            _UnsupportedManager(env, runner),
            _EmptyOtherManager(env, runner),
        ]
        service = InventoryService(env, runner, managers=managers)
        scan = service.scan()

        self.assertEqual(scan.distro.id, "ubuntu")
        self.assertEqual([pkg.name for pkg in scan.packages], ["nano", "bash"])
        self.assertEqual(
            [status.id for status in scan.managers],
            [
                "broken-status",
                "apt",
                "broken-list",
                "manager-error",
                "cmd-error",
                "unsupported",
                "other",
            ],
        )
        broken_status = scan.managers[0]
        self.assertEqual(broken_status.state, "unavailable")
        self.assertTrue(broken_status.note)

        issues = {issue.source_id: issue for issue in scan.issues}
        self.assertEqual(
            set(issues),
            {"broken-status", "broken-list", "manager-error", "cmd-error", "unsupported"},
        )
        for issue in issues.values():
            expected = "warning" if issue.source_id == "unsupported" else "error"
            self.assertEqual(issue.severity, expected)
            self.assertTrue(issue.message)

        self.assertNotIn("\x1b", issues["broken-list"].detail)
        self.assertIn("RuntimeError", issues["broken-list"].detail)
        self.assertIn("detail from tool", issues["manager-error"].detail)
        self.assertNotIn("\x1b", issues["manager-error"].detail)
        self.assertIn("raw output", issues["cmd-error"].detail)
        self.assertNotIn("\x1b", issues["cmd-error"].detail)
        self.assertEqual(issues["unsupported"].message, "not supported on this distribution")
        self.assertEqual(issues["unsupported"].severity, "warning")

        counts = scan.counts_by_manager()
        self.assertEqual(counts["apt"], 2)
        self.assertEqual(counts["broken-list"], 0)
        self.assertEqual(counts["unsupported"], 0)

    def test_failed_real_manager_does_not_stop_other_managers(self):
        header = "Name   Version   Rev   Tracking   Publisher   Notes"
        snap_rows = "\n".join([header, "firefox  128.0  1  latest/stable  mozilla  -"])
        runner = FakeRunner(
            by_program(
                {
                    "dpkg-query": fail(1, stderr="\x1b[31mdpkg database broken\x1b[0m"),
                    "snap": ok(snap_rows),
                }
            )
        )
        env = make_environment(self.tmp, ["dpkg-query", "apt-get", "snap"], distro="ubuntu")
        scan = InventoryService(env, runner).scan()
        self.assertEqual([pkg.name for pkg in scan.packages], ["firefox"])
        apt_issues = [issue for issue in scan.issues if issue.source_id == "apt"]
        self.assertEqual(len(apt_issues), 1)
        self.assertEqual(apt_issues[0].severity, "error")
        self.assertIn("dpkg database broken", apt_issues[0].detail)
        self.assertNotIn("\x1b", apt_issues[0].detail)
        self.assertEqual(scan.manager("apt").state, "available")
        self.assertEqual(scan.manager("snap").state, "available")

    def test_missing_os_release_becomes_issue_and_scan_continues(self):
        env = make_environment(
            self.tmp,
            ["dpkg-query", "apt-get"],
            os_release=self.tmp / "does-not-exist",
        )
        runner = FakeRunner(by_program({"dpkg-query": ok(apt_row("nano"))}))
        scan = InventoryService(env, runner).scan()
        self.assertEqual(scan.distro.id, "unknown")
        self.assertEqual(len(scan.packages), 1)
        system_issues = [issue for issue in scan.issues if issue.source_id == "system"]
        self.assertEqual(len(system_issues), 1)
        self.assertEqual(system_issues[0].severity, "error")
        self.assertTrue(system_issues[0].message)


if __name__ == "__main__":
    unittest.main()
