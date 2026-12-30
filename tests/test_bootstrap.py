import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools import ROOT, block
from ratoon_tools.project import check_project


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "PRIVATE_PROJECT"
        for folder in ("00_根", "40_节", "99_状态"):
            (self.project / folder).mkdir(parents=True)
        for name in ("00_根/入口.md", "00_根/全貌.md"):
            (self.project / name).write_text("# 示例工程\n", encoding="utf-8")
        self.agents = self.project / "AGENTS.md"
        self.template = block(ROOT / "03-根与模板.md", "# 本项目 · Ratoon 入口")
        self.agents.write_text(self.template, encoding="utf-8")
        self.binding = self.project / ".ratoon.local"
        self.log = self.base / "PRIVATE_LOG 共享=1.jsonl"
        self.log.write_bytes(b"PRIVATE_CONTENT\xff")
        self.bind(self.log)

    def bind(self, log, ratoon=ROOT):
        self.binding.write_text(f"ratoon={ratoon}\nlog={log}\n", encoding="utf-8")

    def test_project_cli_returns_status_without_echoing_bindings(self):
        for expected in (0, 1):
            if expected:
                self.bind(self.base/"PRIVATE_LOG_missing.jsonl")
            result = subprocess.run([sys.executable, "-B", str(ROOT / "ratoon.py"), "project", "."],
                                    cwd=self.project, capture_output=True, text=True)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertIn("log=" if expected else "检查通过", result.stderr if expected else result.stdout)
            self.redacted(result.stdout + result.stderr)

    def redacted(self, message):
        for private in (str(ROOT), str(self.base), "PRIVATE_PROJECT", "PRIVATE_LOG", "PRIVATE_CONTENT"):
            self.assertNotIn(private, message)

    def reject(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern) as error:
            check_project(self.project)
        self.redacted(str(error.exception))

    def test_minimal_non_git_project_with_merged_instructions_is_read_only(self):
        self.agents.write_text("原项目规则\n" * 25 + "https://example.org/home/test 与 /api/v1/test\n" +
                               self.template, encoding="utf-8")
        self.binding.write_bytes(f"\ufeffratoon={ROOT}\r\nlog={self.log}".encode())
        before = {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        original = Path.open

        def guarded(path, *args, **kwargs):
            self.assertIn(path, {self.agents, self.binding, ROOT / "00_协议.md",
                                 self.project / "00_根/入口.md", self.project / "00_根/全貌.md"})
            return original(path, *args, **kwargs)

        with patch.object(Path, "open", guarded), patch.object(Path, "iterdir", side_effect=AssertionError), \
                patch("ratoon_tools.project.subprocess.run", side_effect=AssertionError):
            report = check_project(self.project)
        self.redacted(report)
        self.assertIn("非 Git", report)
        self.assertEqual(before, {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()})

    def test_bindings_are_ordered_absolute_and_complete(self):
        self.binding.unlink()
        self.reject(".ratoon.local")
        for data in (b"\xff", b"", f"log={self.log}\nratoon={ROOT}".encode(),
                     f"ratoon={ROOT}\nlog={self.log}\n\n".encode(), f"ratoon={ROOT}\nratoon={ROOT}".encode(),
                     f"ratoon={ROOT}\nlog=relative.jsonl".encode(), f"ratoon=~\nlog={self.log}".encode(),
                     f"ratoon={ROOT}\nlog={self.log}\x00".encode()):
            with self.subTest(data=data):
                self.binding.write_bytes(data)
                self.reject(".ratoon.local")

    def test_bound_copy_must_match_tool_and_have_a_version_in_its_header(self):
        self.bind(self.log, self.base)
        kernel = self.base / "00_协议.md"
        kernel.write_text("# Ratoon\n\n> 版本 v1.0｜测试\n", encoding="utf-8")
        self.reject("工具目录")
        with patch("ratoon_tools.project.ROOT", self.base):
            self.assertIn("v1.0", check_project(self.project))
            for text in ("# Ratoon\n> 版本 v0.9", "# Ratoon\n正文\n> 版本 v2.0", "> 版本 v1.2x"):
                kernel.write_text(text, encoding="utf-8")
                self.reject("版本")
            kernel.unlink()
            self.reject("00_协议")

    def test_missing_or_inactive_pointers_and_machine_paths(self):
        for key in (".ratoon.local", "ratoon=", "log=", "00_协议.md"):
            self.agents.write_text(self.template.replace(key, "") + f"<!-- {key} -->\n", encoding="utf-8")
            self.reject("AGENTS")
        self.agents.write_text("~~~\n" + self.template + "~~~\n", encoding="utf-8")
        self.reject("AGENTS")
        for path in ("/home/PRIVATE_PROJECT", "/Users/PRIVATE_LOG", r"C:\Users\PRIVATE_LOG",
                     r"\\server\PRIVATE_LOG", str(self.log), str(ROOT)):
            with self.subTest(path=path):
                self.agents.write_text(self.template + "位置：" + path, encoding="utf-8")
                self.reject("本机路径")

    def test_entry_files_and_required_directories(self):
        for name in ("00_根/入口.md", "00_根/全貌.md", "40_节", "99_状态"):
            original = self.project / name
            moved = original.rename(self.base / original.name)
            self.reject(original.name)
            moved.rename(original)
        for content in (" \n", "一行\n" * 60):
            (self.project / "00_根/入口.md").write_text(content, encoding="utf-8")
            self.reject("入口.md")

    def test_log_must_already_exist_as_read_write_jsonl(self):
        missing = self.base / "PRIVATE_LOG.jsonl"
        wrong = self.base / "PRIVATE_LOG.txt"
        wrong.touch()
        directory = self.base / "logs.jsonl"
        directory.mkdir()
        for path in (missing, wrong, directory):
            self.bind(path)
            self.reject("log=")
        self.assertFalse(missing.exists())
        self.bind(self.log)
        self.log.chmod(0o444)
        self.reject("读写")

    def test_symlinks_cannot_redirect_project_files(self):
        for path in (self.binding, self.agents, self.project / "00_根", self.log):
            with self.subTest(path=path):
                saved = path.rename(self.base / "original")
                try:
                    path.symlink_to(saved, target_is_directory=saved.is_dir())
                except OSError:
                    self.skipTest("文件系统不允许创建符号链接")
                self.reject("符号链接")
                path.unlink()
                saved.rename(path)

    def test_git_errors_are_redacted(self):
        (self.project / ".git").mkdir()
        with patch("ratoon_tools.project.subprocess.run", side_effect=OSError(str(self.log))):
            self.reject("Git")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.base), *args], check=True, capture_output=True)

    @unittest.skipUnless(shutil.which("git"), "需要 Git")
    def test_external_ignore_cannot_pose_as_project_gitignore(self):
        (self.base / ".gitignore").write_text(".ratoon.local\n", encoding="utf-8")
        self.git("-C", self.project.name, "init", "-q")
        self.git("-C", self.project.name, "config", "--local", "core.excludesFile", "../.gitignore")
        self.reject("gitignore")
        (self.project / ".gitignore").write_text(".ratoon.local\n", encoding="utf-8")
        self.redacted(check_project(self.project))

    @unittest.skipUnless(shutil.which("git"), "需要 Git")
    def test_binding_requires_project_ignore_and_must_be_untracked(self):
        self.git("init", "-q")
        global_ignore = self.base / "global"
        global_ignore.write_text(".ratoon.local\n", encoding="utf-8")
        self.git("config", "--local", "core.excludesFile", str(global_ignore))
        self.reject("gitignore")
        (self.base / ".gitignore").write_text(".ratoon.local\n", encoding="utf-8")
        self.reject("gitignore")
        ignore = self.project / ".gitignore"
        ignore.write_text(".ratoon.local\n!.ratoon.local\n", encoding="utf-8")
        self.reject("gitignore")
        ignore.write_text("/.ratoon.local\n", encoding="utf-8")
        report = check_project(self.project)
        self.assertIn("Git 忽略", report)
        self.redacted(report)
        self.git("add", "-f", str(self.binding))
        self.reject("跟踪")

    @unittest.skipUnless(shutil.which("git"), "需要 Git")
    def test_in_project_log_needs_its_own_protection(self):
        self.git("init", "-q")
        (self.project / ".gitignore").write_text(".ratoon.local\n", encoding="utf-8")
        folder = self.project / "日志"
        folder.mkdir()
        log = self.log.rename(folder / self.log.name)
        self.bind(log)
        self.reject("项目内 Log")
        (folder / ".gitignore").write_text("*.jsonl\n", encoding="utf-8")
        self.redacted(check_project(self.project))
        self.git("add", "-f", str(log))
        self.reject("项目内 Log")
