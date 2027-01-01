import unittest

from afkandan.core.errors import ValidationError
from afkandan.core.service import format_command
from afkandan.core.validation import (
    clean_output,
    clean_stream_chunk,
    clean_text,
    validate_flatpak_installation,
    validate_manager_id,
    validate_package_name,
)


class ManagerIdTests(unittest.TestCase):
    def test_known_managers_are_accepted(self):
        for manager in ("apt", "rpm", "pacman", "flatpak", "snap", "appimage"):
            self.assertEqual(validate_manager_id(manager), manager)

    def test_unknown_managers_are_rejected(self):
        for manager in ("zypper", "dpkg", "pip", "", "APT", "../apt", None, 3):
            with self.assertRaises(ValidationError):
                validate_manager_id(manager)  # type: ignore[arg-type]


class AptNameValidationTests(unittest.TestCase):
    def test_valid_names(self):
        for name in (
            "bash",
            "libc6:amd64",
            "g++",
            "0ad",
            "gir1.2-gtk-3.0",
            "libstdc++6",
            "x" * 255,
        ):
            self.assertEqual(validate_package_name("apt", name), name)

    def test_injection_and_malformed_names_are_rejected(self):
        for name in (
            "",
            "a",
            "Bash",
            "-y",
            "--help",
            "bash; rm -rf /",
            "bash -y",
            "bash\nrm",
            "bash\r",
            "bash\x00",
            "bash\x7f",
            "bash\t",
            "bash\x1b[31m",
            "bash:amd64:extra",
            "bash:",
            ":amd64",
            "..",
            "bash/../passwd",
            "bash rm",
            "bash$(id)",
            "bash`id`",
            "بسته",
            "x" * 256,
            None,
            123,
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    validate_package_name("apt", name)  # type: ignore[arg-type]


class RpmNameValidationTests(unittest.TestCase):
    def test_valid_names(self):
        for name in (
            "bash",
            "libstdc++",
            "openssl-libs",
            "gpg-pubkey",
            "_private",
            "2ping",
            "A" * 255,
        ):
            self.assertEqual(validate_package_name("rpm", name), name)

    def test_injection_and_malformed_names_are_rejected(self):
        for name in (
            "",
            "-bash",
            "--nodeps",
            "bash -e",
            "bash;id",
            "bash&&id",
            "foo/bar",
            "foo:bar",
            "foo\nbar",
            "foo\x00",
            "foo bar",
            "بسته",
            "A" * 256,
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    validate_package_name("rpm", name)


class PacmanNameValidationTests(unittest.TestCase):
    def test_valid_names(self):
        for name in ("bash", "lib32-gcc-libs", "gtk3", "python-pip", "@scope", "_x", "a" * 255):
            self.assertEqual(validate_package_name("pacman", name), name)

    def test_injection_and_malformed_names_are_rejected(self):
        for name in (
            "",
            "-Syu",
            "--noconfirm",
            "Bash",
            "bash -R",
            "foo;bar",
            "foo/bar",
            "foo bar",
            "foo\nbar",
            "foo\x00",
            "x" * 256,
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    validate_package_name("pacman", name)


class FlatpakValidationTests(unittest.TestCase):
    def test_valid_application_ids(self):
        for name in (
            "org.gnome.Calculator",
            "com.usebottles.bottles",
            "org.localsend.localsend_app",
            "a",
            "_foo.bar",
        ):
            self.assertEqual(validate_package_name("flatpak", name), name)

    def test_invalid_application_ids(self):
        for name in (
            "",
            "org..gnome",
            ".org.gnome",
            "org.gnome.",
            "org.gnome.Calc;rm",
            "org.gnome.calc/foo",
            "1org.gnome",
            "org.1gnome",
            "org.gnome.Calc --user",
            "org.gnome.Calc\n",
            "org.gnome.Calc\x00",
            "a" * 256,
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    validate_package_name("flatpak", name)

    def test_installation_scopes(self):
        for installation in ("system", "user", "custom-install", "team_1", "a", "x" * 64):
            self.assertEqual(validate_flatpak_installation(installation), installation)

    def test_invalid_installation_scopes(self):
        for installation in (
            "",
            "-x",
            ".x",
            "--system",
            "sys tem",
            "../x",
            "system; rm",
            "نصب",
            "x" * 65,
            None,
            5,
        ):
            with self.subTest(installation=installation):
                with self.assertRaises(ValidationError):
                    validate_flatpak_installation(installation)  # type: ignore[arg-type]


class SnapNameValidationTests(unittest.TestCase):
    def test_valid_names(self):
        for name in (
            "firefox",
            "core22",
            "hello-world",
            "gnome-42-2204",
            "firefox_esnap",
            "a",
            "a" * 40,
            "a" * 40 + "_" + "b" * 40,
        ):
            self.assertEqual(validate_package_name("snap", name), name)

    def test_invalid_names(self):
        for name in (
            "",
            "Firefox",
            "-foo",
            "foo-",
            "foo bar",
            "foo;bar",
            "a" * 41,
            "a" * 41 + "_b",
            "a_b_" + "c" * 41,
            "foo_bar_baz",
            "_foo",
            "foo_",
            "foo__bar",
            "foo\nbar",
            "foo\x00",
            "فایرفاکس",
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    validate_package_name("snap", name)


class AppImageValidationTests(unittest.TestCase):
    def test_appimage_has_no_package_identifier(self):
        with self.assertRaises(ValidationError):
            validate_package_name("appimage", "simba.AppImage")

    def test_unknown_manager_is_rejected(self):
        with self.assertRaises(ValidationError):
            validate_package_name("zypper", "bash")


class TextSanitisingTests(unittest.TestCase):
    def test_clean_text_strips_ansi_controls_and_collapses_whitespace(self):
        raw = "\x1b[31mred\x1b[0m\t a\nb\x00c"
        self.assertEqual(clean_text(raw), "red a b c")

    def test_clean_text_truncates_and_handles_empty(self):
        self.assertEqual(clean_text("abcdef", 3), "abc")
        self.assertEqual(clean_text(None), "")
        self.assertEqual(clean_text(""), "")

    def test_clean_output_normalises_lines_and_strips_ansi(self):
        raw = "\x1b[32mline1\x1b[0m  \r\nline2\r\nline3  \n"
        self.assertEqual(clean_output(raw), "line1\nline2\nline3")

    def test_clean_output_removes_control_characters(self):
        self.assertEqual(clean_output("a\x07b\x08c"), "abc")
        self.assertEqual(clean_output(None), "")

    def test_clean_output_truncation_modes(self):
        long_text = "abcdefghij" * 5
        tail = clean_output(long_text, max_length=10)
        self.assertTrue(tail.startswith("… "))
        self.assertTrue(tail.endswith("abcdefghij"))
        self.assertEqual(len(tail), 12)

        head = clean_output(long_text, max_length=10, keep_tail=False)
        self.assertTrue(head.startswith("abcdefghij"))
        self.assertTrue(head.endswith(" …"))
        self.assertEqual(len(head), 12)

    def test_clean_stream_chunk_preserves_whitespace_but_not_controls(self):
        raw = "\x1b[31m  hi\x1b[0m\r\nnext\x00\n"
        self.assertEqual(clean_stream_chunk(raw), "  hi\nnext\n")


class CommandDisplayTests(unittest.TestCase):
    def test_format_command_shows_basenames_and_quotes_arguments(self):
        self.assertEqual(
            format_command(
                ["/usr/bin/pkexec", "/usr/bin/apt-get", "remove", "--assume-yes", "--", "3cpio"]
            ),
            "pkexec apt-get remove --assume-yes -- 3cpio",
        )
        self.assertEqual(
            format_command(
                ["/usr/bin/flatpak", "uninstall", "--installation=my install", "org.gnome.Calc"]
            ),
            "flatpak uninstall '--installation=my install' org.gnome.Calc",
        )
        self.assertEqual(
            format_command(["/usr/bin/rpm", "-e", "--", "a b;rm"]),
            "rpm -e -- 'a b;rm'",
        )


if __name__ == "__main__":
    unittest.main()
