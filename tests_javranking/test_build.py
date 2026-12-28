"""Offline tests for the repository ZIP builder (standard library only)."""
import hashlib
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build.py"


class BuildTests(unittest.TestCase):
    def test_build_creates_installer_zip_and_checksum(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "sakuramedia_javranking-2.1.1.zip"
            result = subprocess.run([sys.executable, str(BUILD), str(archive)],
                cwd=ROOT, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            checksum = archive.with_name(archive.name + ".sha256")
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            self.assertEqual(checksum.read_text("utf-8"),
                             f"{digest}  {archive.name}\n")
            with zipfile.ZipFile(archive) as bundle:
                names = bundle.namelist()
                for required in ("manifest.json", "__init__.py", "plugin.py",
                    "settings.py", "i18n/zh-CN.json", "i18n/en.json",
                    "README.md", "LICENSE"):
                    self.assertIn(required, names)
                self.assertFalse(any(n.startswith("data/") for n in names))
                self.assertFalse(any(n.startswith("tests") for n in names))

    def test_builder_refuses_to_overwrite_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "release.zip"
            cmd = [sys.executable, str(BUILD), str(archive)]
            first = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            second = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
            self.assertNotEqual(second.returncode, 0)
            self.assertIn("refusing to overwrite", second.stderr)


if __name__ == "__main__":
    unittest.main()
