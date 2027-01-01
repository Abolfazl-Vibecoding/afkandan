import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from afkandan.core.environment import (
    DEFAULT_TRUSTED_TOOL_DIRS,
    Environment,
    is_trusted_executable,
)
from tests.support import make_environment


class ToolDiscoveryTests(unittest.TestCase):
    def test_which_finds_executables_in_injected_path(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        env = make_environment(tmp, ["apt-get", "pkexec"])
        self.assertEqual(env.which("apt-get"), str(tmp / "bin" / "apt-get"))
        self.assertEqual(env.which("pkexec"), str(tmp / "bin" / "pkexec"))
        self.assertIsNone(env.which("dnf"))

    def test_which_ignores_non_executable_files(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        env = make_environment(tmp)
        fake = tmp / "bin" / "flatpak"
        fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake.chmod(0o644)
        self.assertIsNone(env.which("flatpak"))
        fake.chmod(0o755)
        self.assertEqual(env.which("flatpak"), str(fake))


class CommandEnvTests(unittest.TestCase):
    def test_only_safe_variables_are_passed_and_locale_is_stable(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        env = make_environment(
            tmp,
            extra_env={
                "LD_PRELOAD": "/tmp/evil.so",
                "LD_LIBRARY_PATH": "/tmp/evil",
                "PYTHONPATH": "/tmp/evil",
                "SECRET_TOKEN": "do-not-leak",
            },
        )
        child = env.command_env()
        self.assertEqual(child["LC_ALL"], "C")
        self.assertEqual(child["LANG"], "C")
        self.assertEqual(child["PATH"], env.env["PATH"])
        self.assertEqual(child["HOME"], env.env["HOME"])
        self.assertEqual(child["DISPLAY"], ":0")
        for key in ("LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONPATH", "SECRET_TOKEN"):
            self.assertNotIn(key, child)

    def test_extra_overrides_are_applied_without_mutating_base(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        env = make_environment(tmp)
        first = env.command_env({"LC_ALL": "C.UTF-8", "AFKANDAN_EXTRA": "1"})
        second = env.command_env()
        self.assertEqual(first["LC_ALL"], "C.UTF-8")
        self.assertEqual(first["AFKANDAN_EXTRA"], "1")
        self.assertEqual(second["LC_ALL"], "C")
        self.assertNotIn("AFKANDAN_EXTRA", second)


class EnvironmentDataclassTests(unittest.TestCase):
    def test_effective_uid_uses_explicit_value_or_os(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        self.assertEqual(make_environment(tmp, euid=1000).effective_uid(), 1000)
        self.assertEqual(make_environment(tmp, euid=0).effective_uid(), 0)
        env = Environment(
            os_release_path=tmp / "os-release", env={"PATH": "/nonexistent"}, home=tmp
        )
        self.assertIsNone(env.euid)
        with mock.patch("os.geteuid", return_value=4321):
            self.assertEqual(env.effective_uid(), 4321)

    def test_constructor_copies_environment_and_coerces_paths(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        source = {"PATH": "/usr/bin", "HOME": str(tmp)}
        env = Environment(
            os_release_path=str(tmp / "os-release"),  # type: ignore[arg-type]
            env=source,
            home=str(tmp),  # type: ignore[arg-type]
            appimage_dirs=[str(tmp / "apps")],  # type: ignore[arg-type]
        )
        source["PATH"] = "/changed"
        self.assertEqual(env.env["PATH"], "/usr/bin")
        self.assertIsInstance(env.os_release_path, Path)
        self.assertIsInstance(env.home, Path)
        self.assertEqual(env.appimage_dirs, (tmp / "apps",))

    def test_home_falls_back_to_env_then_path_home(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        env = Environment(env={"PATH": "/usr/bin", "HOME": str(tmp / "custom-home")})
        self.assertEqual(env.home, tmp / "custom-home")
        with mock.patch("pathlib.Path.home", return_value=tmp / "passwd-home"):
            env2 = Environment(env={"PATH": "/usr/bin"})
        self.assertEqual(env2.home, tmp / "passwd-home")


class DefaultAppImageDirTests(unittest.TestCase):
    def test_defaults_without_user_dirs_file(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        home = tmp / "home"
        env = make_environment(tmp, home=home, appimage_dirs=None)
        dirs = env.default_appimage_dirs()
        expected = (
            home / "Applications",
            home / "AppImages",
            home / ".local" / "bin",
            home / "bin",
            home / "Desktop",
            home / "Downloads",
            Path("/opt"),
            Path("/usr/local/bin"),
        )
        self.assertEqual(dirs, expected)

    def test_xdg_user_dirs_are_read_without_execution(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        home = tmp / "home"
        env = make_environment(tmp, home=home, appimage_dirs=None)
        config = home / ".config"
        config.mkdir(parents=True)
        (config / "user-dirs.dirs").write_text(
            '# comment\nXDG_DESKTOP_DIR="$HOME/میزکار"\nXDG_DOWNLOAD_DIR="$HOME/دانلودها"\nBAD LINE\n',
            encoding="utf-8",
        )
        dirs = env.default_appimage_dirs()
        self.assertIn(home / "میزکار", dirs)
        self.assertIn(home / "دانلودها", dirs)
        self.assertNotIn(home / "Desktop", dirs)
        self.assertNotIn(home / "Downloads", dirs)

    def test_duplicate_home_or_root_entries_are_skipped(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        home = tmp / "home"
        env = make_environment(tmp, home=home, appimage_dirs=None)
        config = home / ".config"
        config.mkdir(parents=True)
        absolute_downloads = tmp / "abs-downloads"
        (config / "user-dirs.dirs").write_text(
            "\n".join(
                (
                    'XDG_DESKTOP_DIR="$HOME"',
                    f'XDG_DOWNLOAD_DIR="{absolute_downloads}"',
                )
            ),
            encoding="utf-8",
        )
        dirs = env.default_appimage_dirs()
        self.assertNotIn(home, dirs)
        self.assertIn(absolute_downloads, dirs)
        self.assertEqual(dirs.count(absolute_downloads), 1)

    def test_entries_equal_to_home_applications_are_deduplicated(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        home = tmp / "home"
        env = make_environment(tmp, home=home, appimage_dirs=None)
        config = home / ".config"
        config.mkdir(parents=True)
        (config / "user-dirs.dirs").write_text(
            'XDG_DESKTOP_DIR="$HOME/Applications"\nXDG_DOWNLOAD_DIR="$HOME/Downloads"\n',
            encoding="utf-8",
        )
        dirs = env.default_appimage_dirs()
        self.assertEqual(dirs.count(home / "Applications"), 1)
        # Desktop collapsed into the Applications entry: 8 defaults minus 1 duplicate.
        self.assertEqual(len(dirs), 7)

    def test_xdg_download_dir_root_is_skipped(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        home = tmp / "home"
        env = make_environment(tmp, home=home, appimage_dirs=None)
        config = home / ".config"
        config.mkdir(parents=True)
        (config / "user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="/"\n', encoding="utf-8")
        dirs = env.default_appimage_dirs()
        self.assertNotIn(Path("/"), dirs)
        self.assertNotIn(home / "Downloads", dirs)

    def test_relative_and_invalid_lines_are_ignored(self):
        tmp = Path(tempfile.mkdtemp(prefix="afkandan-env-"))
        home = tmp / "home"
        env = make_environment(tmp, home=home, appimage_dirs=None)
        config = home / ".config"
        config.mkdir(parents=True)
        (config / "user-dirs.dirs").write_text(
            'XDG_DESKTOP_DIR="relative/path"\nXDG_DOWNLOAD_DIR=$HOME/NoQuotes\n',
            encoding="utf-8",
        )
        dirs = env.default_appimage_dirs()
        self.assertIn(home / "Desktop", dirs)
        self.assertNotIn(home / "relative/path", dirs)


class TrustedToolResolutionTests(unittest.TestCase):
    """Production tool discovery must ignore user-writable PATH entries."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="afkandan-trust-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    @staticmethod
    def _tool(directory: Path, name: str = "apt-get", mode: int = 0o755) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        path.chmod(mode)
        return path

    def test_user_writable_path_entries_are_never_searched(self):
        user_bin = self.tmp / "user-bin"
        user_bin.mkdir()
        fake_apt = self._tool(user_bin, "apt-get")
        fake_pkexec = self._tool(user_bin, "pkexec")
        home = self.tmp / "home"
        home.mkdir()
        env = Environment(
            env={"PATH": f"{user_bin}:/usr/bin:/bin", "HOME": str(home)},
            home=home,
        )
        self.assertNotEqual(env.which("apt-get"), str(fake_apt))
        self.assertNotEqual(env.which("pkexec"), str(fake_pkexec))
        for program in ("apt-get", "pkexec"):
            found = env.which(program)
            if found is not None:
                self.assertTrue(
                    any(
                        found.startswith(f"{directory}/") for directory in DEFAULT_TRUSTED_TOOL_DIRS
                    ),
                    f"unexpected tool location: {found}",
                )
        trusted_path = os.pathsep.join(DEFAULT_TRUSTED_TOOL_DIRS)
        self.assertEqual(env.tool_search_path(), trusted_path)
        child = env.command_env()
        self.assertEqual(child["PATH"], trusted_path)
        self.assertNotIn(str(user_bin), child["PATH"])

    def test_program_names_with_path_components_are_rejected(self):
        env = Environment(env={"PATH": "/usr/bin"}, home=self.tmp / "home")
        for program in ("", ".", "..", "../bin/sh", "/bin/sh", "sub/apt-get", "apt-get\x00"):
            self.assertIsNone(env.which(program), program)
        fake_env = make_environment(self.tmp / "fake", ["apt-get"])
        self.assertIsNone(fake_env.which("../bin/apt-get"))
        self.assertIsNone(fake_env.which("nested/apt-get"))

    def test_trusted_executable_must_be_direct_child_of_allowed_directory(self):
        allowed = self.tmp / "usr-bin"
        allowed.mkdir()
        allowed.chmod(0o755)
        nested = allowed / "sub"
        tool = self._tool(nested)
        uid = os.getuid()
        self.assertFalse(
            is_trusted_executable(tool, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )
        direct = self._tool(allowed, "direct")
        self.assertTrue(
            is_trusted_executable(direct, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )

    def test_rejects_wrong_owner_and_non_executable_targets(self):
        allowed = self.tmp / "bin"
        allowed.mkdir()
        allowed.chmod(0o755)
        tool = self._tool(allowed, "tool")
        uid = os.getuid()
        self.assertTrue(
            is_trusted_executable(tool, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )
        self.assertFalse(
            is_trusted_executable(tool, [allowed], expected_uid=uid + 1, trusted_root=self.tmp)
        )
        tool.chmod(0o644)
        self.assertFalse(
            is_trusted_executable(tool, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )

    def test_rejects_group_or_world_writable_files_and_directories(self):
        allowed = self.tmp / "bin"
        allowed.mkdir()
        allowed.chmod(0o755)
        tool = self._tool(allowed, "tool")
        uid = os.getuid()
        for mode in (0o775, 0o757, 0o777):
            tool.chmod(mode)
            self.assertFalse(
                is_trusted_executable(tool, [allowed], expected_uid=uid, trusted_root=self.tmp),
                oct(mode),
            )
        tool.chmod(0o755)
        for mode in (0o775, 0o757, 0o777):
            allowed.chmod(mode)
            self.assertFalse(
                is_trusted_executable(tool, [allowed], expected_uid=uid, trusted_root=self.tmp),
                oct(mode),
            )
        allowed.chmod(0o755)
        self.assertTrue(
            is_trusted_executable(tool, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )

    def test_symlink_target_must_also_be_trusted(self):
        allowed = self.tmp / "bin"
        allowed.mkdir()
        allowed.chmod(0o755)
        evil = self.tmp / "evil"
        evil.mkdir()
        evil.chmod(0o777)
        real = self._tool(evil, "real-apt-get")
        link = allowed / "apt-get"
        link.symlink_to(real)
        uid = os.getuid()
        self.assertFalse(
            is_trusted_executable(link, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )
        evil.chmod(0o755)
        self.assertTrue(
            is_trusted_executable(link, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )

    def test_broken_and_looping_symlinks_are_rejected(self):
        allowed = self.tmp / "bin"
        allowed.mkdir()
        allowed.chmod(0o755)
        uid = os.getuid()
        broken = allowed / "broken"
        broken.symlink_to(allowed / "missing")
        self.assertFalse(
            is_trusted_executable(broken, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )
        first = allowed / "loop-a"
        second = allowed / "loop-b"
        first.symlink_to(second)
        second.symlink_to(first)
        self.assertFalse(
            is_trusted_executable(first, [allowed], expected_uid=uid, trusted_root=self.tmp)
        )


if __name__ == "__main__":
    unittest.main()
