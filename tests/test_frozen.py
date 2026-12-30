import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools import ROOT
from ratoon_tools.frozen import check_frozen


class FrozenTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "PRIVATE_PROJECT"
        self.nav = self.project / "00_根/导航.md"
        self.nav.parent.mkdir(parents=True)
        self.nav.write_text("修改 history.py，执行 python3 build.py。冻结 build.py 与 helpers.py。\n", encoding="utf-8")
        self.build = self.project / "build.py"
        self.build.write_bytes(b"PRIVATE_CONTENT")
        (self.project / "helpers.py").write_bytes(b"\xff\x00")

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "ratoon.py"), "frozen", ".", *args],
                                cwd=self.project, capture_output=True, text=True)
        self.assertNotIn("PRIVATE", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stdout.strip()

    def test_cli_checks_the_existing_software_fixture(self):
        digest = self.cli()
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        (self.project / "history.py").touch()
        self.assertIn("2 个文件", self.cli("--expect", digest))
        self.build.write_bytes(b"PRIVATE_CONTENt")
        self.cli("--expect", digest, expected=1)
        self.build.unlink()
        self.cli("--expect", digest, expected=1)
        self.nav.unlink()
        self.cli("--expect", digest, expected=1)

    def test_only_path_set_and_file_bytes_matter(self):
        digest = check_frozen(self.project)
        self.nav.write_text("\ufeff## 红线\r\n- 冻结：`helpers.py`、`build.py`。\r\n冻结 build.py\n", encoding="utf-8")
        self.assertEqual(check_frozen(self.project), digest)
        replacement = self.project / "src/PRIVATE 文件"
        replacement.parent.mkdir()
        self.build.rename(replacement)
        self.nav.write_text("冻结：`src/PRIVATE 文件`\n冻结 helpers.py。", encoding="utf-8")
        self.assertNotEqual(check_frozen(self.project), digest)
        self.cli("--expect", digest, expected=1)
        self.nav.write_text("冻结 helpers.py。", encoding="utf-8")
        self.cli("--expect", digest, expected=1)

    def test_no_declarations_is_never_a_successful_comparison(self):
        digest = check_frozen(self.project)
        self.nav.write_text("冻结其行为。冻结 API 与 UI。暂不冻结 build.py。\n> 冻结 build.py\n"
                            "冻结 `API` 的返回值。冻结 build.py 与 helpers.py 的行为。\n"
                            "<!--\n冻结 build.py\n-->\n```md\n- 冻结：`build.py`\n```\n", encoding="utf-8")
        self.assertIn("没有可查", self.cli())
        self.cli("--expect", digest, expected=1)
        self.cli("--expect", "PRIVATE", expected=1)
        self.nav.write_bytes(b"PRIVATE\xff")
        self.cli(expected=1)

    def test_trailing_comment_never_hides_a_frozen_file(self):
        digest = check_frozen(self.project)
        self.nav.write_text("冻结 helpers.py\n- 冻结：`build.py` <!-- 兼容接口 -->\n", encoding="utf-8")
        self.assertEqual(check_frozen(self.project), digest)
        self.nav.write_text("冻结 helpers.py\n- 冻结：`build.py`、也不许改\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "声明有误"):
            check_frozen(self.project)
        self.nav.write_text("冻结 helpers.py\n- 冻结：`build.py` <!-- 兼容接口 -->\n", encoding="utf-8")
        self.build.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "已变"):
            check_frozen(self.project, digest)

    def test_no_scan_or_snapshot(self):
        (self.project / ".ratoon.local").write_bytes(b"PRIVATE")
        before = {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()}
        with patch("os.scandir", side_effect=AssertionError), patch("os.listdir", side_effect=AssertionError), \
                patch("os.fdopen", wraps=os.fdopen) as opened:
            check_frozen(self.project)
            self.assertEqual(opened.call_count, 3)
        self.assertEqual(before, {p: p.read_bytes() for p in self.project.rglob("*") if p.is_file()})

    def test_disallowed_paths_stop_before_opening_any_declared_file(self):
        for unsafe in ("../PRIVATE", str(self.project / "PRIVATE"), "sub/../PRIVATE", "C:\\PRIVATE", "a//b",
                       ".git/config", "sub/.GIT/config", ".ratoon-log.jsonl", "_backup/old", "库/索引.md", ".ratoon.local", "sub/.RATOON.LOCAL",
                       "dist/output", ".venv/readme", "_archive/old", "*.py"):
            self.nav.write_text(f"冻结 build.py。冻结：`{unsafe}`", encoding="utf-8")
            with self.subTest(unsafe=unsafe), patch("os.fdopen", wraps=os.fdopen) as opened:
                with self.assertRaisesRegex(ValueError, "相对文件路径"):
                    check_frozen(self.project)
                self.assertEqual(opened.call_count, 1)

    def test_links_and_directories_cannot_replace_files(self):
        self.nav.write_text("冻结：`src/build.py`", encoding="utf-8")
        src = self.project / "src"
        src.mkdir()
        self.build = self.build.rename(src / "build.py")
        digest = check_frozen(self.project)
        for path in (self.build, src, self.nav, self.nav.parent, self.project):
            with self.subTest(path=path):
                original = path.rename(self.project.parent / "PRIVATE")
                path.symlink_to(original, target_is_directory=original.is_dir())
                with self.assertRaises(ValueError):
                    check_frozen(self.project, digest)
                path.unlink()
                original.rename(path)
        os.link(self.build, self.project.parent / "PRIVATE")
        self.cli("--expect", digest, expected=1)
        self.build.unlink()
        self.build.mkdir()
        self.cli("--expect", digest, expected=1)
