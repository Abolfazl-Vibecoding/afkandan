import os
import shutil
import tempfile
import unittest
from pathlib import Path

from afkandan.core.environment import DEFAULT_TRUSTED_TOOL_DIRS, Environment
from afkandan.core.models import RemovalAction
from afkandan.core.privileges import PrivilegeBroker
from tests.support import make_environment

_OFFICIAL = ("/usr/bin/apt-get", "remove", "--assume-yes", "--", "nano")


class PrivilegeBrokerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-priv-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def broker(self, tools=(), euid=1000):
        env = make_environment(self.tmp, tools, euid=euid)
        return PrivilegeBroker(env), env

    def test_none_escalation_runs_directly(self):
        broker, _ = self.broker([])
        action = RemovalAction(argv=_OFFICIAL, escalation="none", tool="apt-get")
        decision = broker.wrap(action)
        self.assertEqual(decision.argv, _OFFICIAL)
        self.assertEqual(decision.method, "none")
        self.assertFalse(decision.requires_admin)
        self.assertEqual(decision.blocked_reason, "")
        self.assertTrue(decision.note)

    def test_self_polkit_is_never_wrapped_with_pkexec_or_sudo(self):
        broker, _ = self.broker(["pkexec", "sudo"])
        flatpak_argv = ("/usr/bin/flatpak", "uninstall", "--system", "org.gnome.Calc")
        action = RemovalAction(argv=flatpak_argv, escalation="self-polkit", tool="flatpak")
        decision = broker.wrap(action)
        self.assertEqual(decision.argv, flatpak_argv)
        self.assertEqual(decision.method, "polkit-self")
        self.assertTrue(decision.requires_admin)
        self.assertEqual(decision.blocked_reason, "")
        self.assertTrue(decision.note)

    def test_user_writable_pkexec_in_path_is_ignored(self):
        fake_bin = self.tmp / "user-bin"
        fake_bin.mkdir()
        fake_pkexec = fake_bin / "pkexec"
        fake_pkexec.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_pkexec.chmod(0o755)
        home = self.tmp / "home"
        home.mkdir()
        env = Environment(
            env={"PATH": str(fake_bin), "HOME": str(home)},
            home=home,
            euid=1000,
        )
        decision = PrivilegeBroker(env).wrap(
            RemovalAction(argv=_OFFICIAL, escalation="admin", tool="apt-get")
        )
        self.assertNotIn(str(fake_pkexec), decision.argv)
        if decision.argv:
            self.assertIn(os.path.dirname(decision.argv[0]), DEFAULT_TRUSTED_TOOL_DIRS)
            self.assertIn(decision.method, {"pkexec", "sudo-nopasswd"})
        else:
            self.assertEqual(decision.method, "unavailable")

    def test_admin_as_root_runs_directly(self):
        broker, _ = self.broker(["pkexec", "sudo"], euid=0)
        action = RemovalAction(argv=_OFFICIAL, escalation="admin", tool="apt-get")
        decision = broker.wrap(action)
        self.assertEqual(decision.argv, _OFFICIAL)
        self.assertEqual(decision.method, "root")
        self.assertTrue(decision.requires_admin)
        self.assertEqual(decision.blocked_reason, "")
        self.assertTrue(decision.note)

    def test_admin_prefers_pkexec(self):
        broker, env = self.broker(["pkexec", "sudo"])
        action = RemovalAction(argv=_OFFICIAL, escalation="admin", tool="apt-get")
        decision = broker.wrap(action)
        self.assertEqual(decision.argv, (env.which("pkexec"), *_OFFICIAL))
        self.assertEqual(decision.method, "pkexec")
        self.assertTrue(decision.requires_admin)
        self.assertEqual(decision.blocked_reason, "")
        self.assertTrue(decision.note)
        # pkexec is invoked exactly as <tool> <official argv>; no password arguments.
        self.assertEqual(decision.argv[1:], _OFFICIAL)

    def test_admin_falls_back_to_sudo_noninteractive(self):
        broker, env = self.broker(["sudo"])
        action = RemovalAction(argv=_OFFICIAL, escalation="admin", tool="apt-get")
        decision = broker.wrap(action)
        self.assertEqual(decision.argv, (env.which("sudo"), "-n", *_OFFICIAL))
        self.assertEqual(decision.method, "sudo-nopasswd")
        self.assertTrue(decision.requires_admin)
        self.assertEqual(decision.blocked_reason, "")
        self.assertTrue(decision.note)

    def test_admin_without_escalation_tools_is_blocked(self):
        broker, _ = self.broker([])
        action = RemovalAction(argv=_OFFICIAL, escalation="admin", tool="apt-get")
        decision = broker.wrap(action)
        self.assertEqual(decision.argv, ())
        self.assertEqual(decision.method, "unavailable")
        self.assertTrue(decision.requires_admin)
        self.assertTrue(decision.blocked_reason)
        self.assertEqual(decision.note, "")

    def test_unknown_escalation_kind_is_blocked(self):
        broker, _ = self.broker(["pkexec", "sudo"])
        action = RemovalAction(argv=_OFFICIAL, escalation="magic", tool="apt-get")
        decision = broker.wrap(action)
        self.assertEqual(decision.argv, ())
        self.assertEqual(decision.method, "unavailable")
        self.assertTrue(decision.blocked_reason)

    def test_root_does_not_need_escalation_tools_for_self_polkit_or_admin(self):
        broker, _ = self.broker([], euid=0)
        for escalation in ("admin", "self-polkit"):
            with self.subTest(escalation=escalation):
                action = RemovalAction(argv=_OFFICIAL, escalation=escalation, tool="x")
                decision = broker.wrap(action)
                self.assertEqual(decision.argv, _OFFICIAL)
                self.assertEqual(decision.blocked_reason, "")
                self.assertTrue(decision.note)


if __name__ == "__main__":
    unittest.main()
