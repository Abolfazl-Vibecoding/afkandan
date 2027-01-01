import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from afkandan.core.errors import RemovalBlockedError, ValidationError
from afkandan.core.managers.appimage import AppImageManager
from tests.support import FakeRunner, make_environment, make_package, valid_appimage_bytes


class AppImageTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-appimage-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def write_file(
        self, path: Path, data: bytes | None = None, *, executable: bool = False
    ) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(valid_appimage_bytes() if data is None else data)
        if executable:
            path.chmod(0o755)
        return path

    def scan(self, roots, home=None):
        env = make_environment(self.tmp, [], home=home or self.tmp / "home", appimage_dirs=roots)
        runner = FakeRunner()
        manager = AppImageManager(env, runner)
        return manager, env, runner, manager.list_packages()


class AppImageStatusTests(AppImageTestBase):
    def test_always_available_and_explains_no_uninstall_tool(self):
        manager, env, runner, _ = self.scan([])
        status = manager.status()
        self.assertEqual(status.state, "available")
        self.assertTrue(status.available)
        self.assertEqual(status.id, "appimage")
        self.assertEqual(status.removal_tool, "")
        self.assertTrue(status.note)


class AppImageScanTests(AppImageTestBase):
    def test_lists_valid_appimages_with_metadata(self):
        apps = self.tmp / "home" / "Applications"
        myapp = self.write_file(apps / "MyApp-1.2.3.AppImage", executable=True)
        self.write_file(apps / "Tool_v1.4.AppImage", data=valid_appimage_bytes(1))
        simba = self.write_file(apps / "simba.AppImage")
        self.write_file(apps / "My App-2.0.1.AppImage")
        self.write_file(apps / "readme.txt", data=valid_appimage_bytes())

        manager, env, runner, result = self.scan([apps, apps])
        self.assertEqual(runner.calls, [])
        self.assertEqual(result.issues, ())
        names = [pkg.name for pkg in result.packages]
        self.assertEqual(
            names,
            [
                "My App-2.0.1.AppImage",
                "MyApp-1.2.3.AppImage",
                "Tool_v1.4.AppImage",
                "simba.AppImage",
            ],
        )

        pkg = result.packages[1]
        self.assertEqual(pkg.title, "MyApp")
        self.assertEqual(pkg.version, "1.2.3")
        self.assertEqual(pkg.manager, "appimage")
        self.assertEqual(pkg.source_label, "AppImage")
        self.assertTrue(pkg.uid.startswith("appimage:"))
        self.assertEqual(len(pkg.uid), len("appimage:") + 16)
        self.assertFalse(pkg.removable)
        self.assertTrue(pkg.unavailable_reason)
        self.assertTrue(pkg.remove_method)
        self.assertEqual(pkg.details[0][1], str(myapp.resolve()))
        self.assertEqual(pkg.details[1][1], "اجراپذیر")
        self.assertEqual(len(pkg.details), 3)

        tool_pkg = result.packages[2]
        self.assertEqual(tool_pkg.title, "Tool")
        self.assertEqual(tool_pkg.version, "1.4")
        self.assertEqual(tool_pkg.details[1][1], "غیراجراپذیر")

        simba_pkg = result.packages[3]
        self.assertEqual(simba_pkg.title, "simba")
        self.assertEqual(simba_pkg.version, "نامشخص")
        self.assertEqual(simba_pkg.details[0][1], str(simba.resolve()))

        spaced_pkg = result.packages[0]
        self.assertEqual(spaced_pkg.title, "My App")
        self.assertEqual(spaced_pkg.version, "2.0.1")
        self.assertEqual(spaced_pkg.name, "My App-2.0.1.AppImage")

        self.assertEqual(len({p.uid for p in result.packages}), 4)
        self.assertEqual(
            pkg.source_label,
            "AppImage",
        )

    def test_magic_and_suffix_are_both_required(self):
        apps = self.tmp / "apps"
        apps.mkdir()
        self.write_file(apps / "notelf.AppImage", data=b"hello world, definitely not an ELF file")
        self.write_file(
            apps / "no-magic.AppImage",
            data=b"\x7fELF\x02\x01\x01\x00" + b"XX\x00" + b"\x00" * 8,
        )
        self.write_file(apps / "short.AppImage", data=b"\x7fELF")
        self.write_file(apps / "elf-only.AppImage", data=b"\x7fELF\x02\x01\x01\x00" + b"AI")
        self.write_file(apps / "readme.txt", data=valid_appimage_bytes())
        (apps / "dir.AppImage").mkdir()
        os.symlink(apps / "does-not-exist", apps / "broken-link.AppImage")

        manager, env, runner, result = self.scan([apps])
        self.assertEqual(result.packages, ())
        self.assertEqual(runner.calls, [])
        self.assertEqual(len(result.issues), 4)
        for issue in result.issues:
            self.assertEqual(issue.source_id, "appimage")
            self.assertEqual(issue.severity, "warning")
            self.assertTrue(issue.message)
            self.assertTrue(issue.detail)
        details = " ".join(issue.detail for issue in result.issues)
        for filename in (
            "notelf.AppImage",
            "no-magic.AppImage",
            "short.AppImage",
            "elf-only.AppImage",
        ):
            self.assertIn(filename, details)
        self.assertNotIn("readme.txt", details)
        self.assertNotIn("broken-link.AppImage", details)

    def test_hidden_dirs_hidden_files_symlink_dirs_and_squashfs_roots_are_pruned(self):
        apps = self.tmp / "apps"
        self.write_file(apps / "visible.AppImage")
        self.write_file(apps / ".hidden" / "hidden.AppImage")
        self.write_file(apps / ".hidden-file.AppImage")
        outside = self.tmp / "outside"
        self.write_file(outside / "outside.AppImage")
        os.symlink(outside, apps / "linkdir")
        self.write_file(apps / "normal" / "nested" / "real-1.0.AppImage")
        self.write_file(apps / "simba" / "squashfs-root" / "usr" / "bin" / "mpv.AppImage")
        self.write_file(apps / "simba" / "squashfs-root-2" / "x.AppImage")
        self.write_file(apps / "simba" / "squashfs-root2" / "y.AppImage")

        manager, env, runner, result = self.scan([apps])
        self.assertEqual(
            [pkg.name for pkg in result.packages], ["visible.AppImage", "real-1.0.AppImage"]
        )
        self.assertEqual(result.issues, ())
        self.assertEqual(runner.calls, [])

    def test_depth_limit_allows_files_at_depth_four_only(self):
        root = self.tmp / "apps"
        self.write_file(root / "a" / "b" / "c" / "d" / "deep.AppImage")
        self.write_file(root / "a" / "b" / "c" / "d" / "e" / "too-deep.AppImage")
        self.write_file(root / "top.AppImage")

        manager, env, runner, result = self.scan([root])
        self.assertEqual(
            sorted(pkg.name for pkg in result.packages),
            ["deep.AppImage", "top.AppImage"],
        )
        self.assertEqual(result.issues, ())

    def test_visited_file_cap_stops_scan_with_warning(self):
        apps = self.tmp / "apps"
        for name in ("a-1.0.AppImage", "b-1.0.AppImage", "c-1.0.AppImage"):
            self.write_file(apps / name)
        with mock.patch("afkandan.core.managers.appimage._MAX_VISITED_FILES", 2):
            manager, env, runner, result = self.scan([apps])
        self.assertEqual(
            [pkg.name for pkg in result.packages], ["a-1.0.AppImage", "b-1.0.AppImage"]
        )
        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].severity, "warning")
        self.assertIn("2", result.issues[0].message)

    def test_duplicate_real_paths_across_roots_and_symlinks_are_listed_once(self):
        root_real = self.tmp / "real-root"
        target = self.write_file(root_real / "Dup-1.0.AppImage")
        root_alias = self.tmp / "alias-root"
        root_alias.mkdir()
        os.symlink(target, root_alias / "Alias-1.0.AppImage")
        root_dir_link = self.tmp / "dir-link"
        os.symlink(root_real, root_dir_link)

        manager, env, runner, result = self.scan([root_real, root_alias, root_real, root_dir_link])
        self.assertEqual(len(result.packages), 1)
        self.assertEqual(result.packages[0].name, "Dup-1.0.AppImage")
        self.assertEqual(result.issues, ())

    def test_missing_roots_and_plain_files_are_ignored(self):
        plain = self.tmp / "plain.txt"
        plain.write_text("not a directory", encoding="utf-8")
        manager, env, runner, result = self.scan([self.tmp / "missing", plain])
        self.assertEqual(result.packages, ())
        self.assertEqual(result.issues, ())

    def test_uppercase_extension_and_executable_bits(self):
        apps = self.tmp / "apps"
        self.write_file(apps / "Upper-3.2.APPIMAGE")
        manager, env, runner, result = self.scan([apps])
        self.assertEqual(len(result.packages), 1)
        pkg = result.packages[0]
        self.assertEqual(pkg.name, "Upper-3.2.APPIMAGE")
        self.assertEqual(pkg.title, "Upper")
        self.assertEqual(pkg.version, "3.2")

    def test_scanned_package_is_not_removable(self):
        apps = self.tmp / "apps"
        self.write_file(apps / "simba.AppImage")
        manager, env, runner, result = self.scan([apps])
        pkg = result.packages[0]
        self.assertFalse(pkg.removable)
        with self.assertRaises(RemovalBlockedError):
            manager.removal_action(pkg)
        forged = make_package("appimage", "simba.AppImage", removable=True)
        with self.assertRaises(RemovalBlockedError):
            manager.removal_action(forged)
        with self.assertRaises(ValidationError):
            manager.removal_action(make_package("apt", "nano"))
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
