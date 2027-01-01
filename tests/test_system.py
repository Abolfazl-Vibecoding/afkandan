import tempfile
import unittest
from pathlib import Path

from afkandan.core.errors import DistroDetectionError
from afkandan.core.system import detect_distro, parse_os_release, unknown_distro
from tests.support import FIXTURES


class ParseOsReleaseTests(unittest.TestCase):
    def test_parses_quotes_exports_comments_and_escapes(self):
        text = "\n".join(
            [
                "# a comment",
                "",
                'NAME="My \\"Linux\\" \\\\ $HOME"',
                "ID='test-os'",
                "export VERSION_ID=42",
                "BAD-KEY=value",
                "bad=value",
                "NOEQUALS",
                'PRETTY_NAME="Line\\tTab"',
                "EMPTY=",
                "  ID_LIKE = debian ubuntu  ",
            ]
        )
        data = parse_os_release(text)
        self.assertEqual(data["NAME"], 'My "Linux" \\ $HOME')
        self.assertEqual(data["ID"], "test-os")
        self.assertEqual(data["VERSION_ID"], "42")
        self.assertEqual(data["PRETTY_NAME"], "Line\\tTab")
        self.assertEqual(data["EMPTY"], "")
        self.assertEqual(data["ID_LIKE"], "debian ubuntu")
        self.assertNotIn("BAD-KEY", data)
        self.assertNotIn("bad", data)
        self.assertNotIn("NOEQUALS", data)

    def test_does_not_execute_shell_content(self):
        marker = Path(tempfile.gettempdir()) / "afkandan-os-release-should-not-exist"
        if marker.exists():
            marker.unlink()
        data = parse_os_release(f'ID="$(touch {marker})"\nNAME=`touch {marker}`\n')
        self.assertEqual(data["ID"], f"$(touch {marker})")
        self.assertEqual(data["NAME"], f"`touch {marker}`")
        self.assertFalse(marker.exists())

    def test_empty_or_garbage_text_returns_empty_dict(self):
        self.assertEqual(parse_os_release(""), {})
        self.assertEqual(parse_os_release("# only comments\n\n"), {})


class DistroFixtureTests(unittest.TestCase):
    def test_ubuntu(self):
        info = detect_distro(FIXTURES / "ubuntu")
        self.assertEqual(info.id, "ubuntu")
        self.assertEqual(info.name, "Ubuntu")
        self.assertEqual(info.pretty_name, "Ubuntu 26.04.1 LTS")
        self.assertEqual(info.version, "26.04 LTS (Resolute Raccoon)")
        self.assertEqual(info.version_id, "26.04")
        self.assertEqual(info.id_like, ("debian",))
        self.assertEqual(info.family, "debian")
        self.assertEqual(info.family_label, "دبیان / اوبونتو")

    def test_debian(self):
        info = detect_distro(FIXTURES / "debian")
        self.assertEqual(info.id, "debian")
        self.assertEqual(info.family, "debian")
        self.assertEqual(info.version_id, "13")

    def test_fedora(self):
        info = detect_distro(FIXTURES / "fedora")
        self.assertEqual(info.id, "fedora")
        self.assertEqual(info.family, "rpm")
        self.assertEqual(info.version_id, "42")
        self.assertEqual(info.family_label, "فدورا / RHEL")

    def test_arch(self):
        info = detect_distro(FIXTURES / "arch")
        self.assertEqual(info.id, "arch")
        self.assertEqual(info.family, "arch")
        self.assertEqual(info.id_like, ("archlinux",))
        self.assertEqual(info.version, "نامشخص")
        self.assertEqual(info.family_label, "آرچ")

    def test_opensuse(self):
        info = detect_distro(FIXTURES / "opensuse")
        self.assertEqual(info.id, "opensuse-tumbleweed")
        self.assertEqual(info.family, "suse")
        self.assertEqual(info.version_id, "20260101")
        self.assertEqual(info.family_label, "SUSE / openSUSE")

    def test_unknown_custom_distro(self):
        info = detect_distro(FIXTURES / "unknown")
        self.assertEqual(info.id, "customlinux")
        self.assertEqual(info.family, "other")
        self.assertEqual(info.family_label, "سایر")


class DistroDetectionEdgeTests(unittest.TestCase):
    def _write(self, text: str) -> Path:
        directory = tempfile.mkdtemp(prefix="afkandan-os-release-")
        path = Path(directory) / "os-release"
        path.write_text(text, encoding="utf-8")
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        return path

    def test_id_like_family_inference(self):
        cases = {
            'ID=mydistro\nID_LIKE="rhel fedora"\nNAME=My\n': "rpm",
            'ID=mydistro\nID_LIKE="debian ubuntu"\nNAME=My\n': "debian",
            "ID=mydistro\nID_LIKE=arch\nNAME=My\n": "arch",
            'ID=opensuse-leap\nID_LIKE="suse"\nNAME=My\n': "suse",
            "ID=mydistro\nNAME=My\n": "other",
        }
        for text, family in cases.items():
            with self.subTest(text=text):
                self.assertEqual(detect_distro(self._write(text)).family, family)

    def test_missing_name_and_version_fall_back(self):
        info = detect_distro(self._write("ID=foo\n"))
        self.assertEqual(info.id, "foo")
        self.assertEqual(info.name, "foo")
        self.assertEqual(info.pretty_name, "foo")
        self.assertEqual(info.version, "نامشخص")
        self.assertEqual(info.version_id, "")

    def test_missing_id_defaults_to_unknown(self):
        info = detect_distro(self._write('PRETTY_NAME="Mystery Linux"\n'))
        self.assertEqual(info.id, "unknown")
        self.assertEqual(info.pretty_name, "Mystery Linux")
        self.assertEqual(info.family, "other")

    def test_missing_file_raises(self):
        with self.assertRaises(DistroDetectionError):
            detect_distro(Path(tempfile.gettempdir()) / "afkandan-no-such-os-release-file")

    def test_empty_file_raises(self):
        with self.assertRaises(DistroDetectionError):
            detect_distro(self._write("# comments only\n\n"))

    def test_unknown_distro_helper(self):
        info = unknown_distro()
        self.assertEqual(info.id, "unknown")
        self.assertEqual(info.family, "other")
        self.assertEqual(info.family_label, "سایر")
        self.assertEqual(info.pretty_name, "توزیع ناشناخته")


if __name__ == "__main__":
    unittest.main()
