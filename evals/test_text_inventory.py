"""在临时 Git 仓库中验证清单的范围和命令行行为。"""
import csv
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TextInventoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.script = self.root / "evals/text_inventory.py"
        self.script.parent.mkdir()
        shutil.copyfile(Path(__file__).with_name(self.script.name), self.script)
        self.baseline = self.script.with_name("text-inventory.tsv")
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
        self.git("init", "-q")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def cli(self, *args, status=0):
        result = subprocess.run([sys.executable, self.script, *args], cwd=self.script.parent,
                                env=self.env, capture_output=True)
        self.assertEqual(result.returncode, status, (result.stdout, result.stderr))
        return result.stdout.decode("utf-8")

    def test_scope_and_normalization(self):
        names = ["README.en.md", "指南/一 二.md", "领域/工具/技能/SKILL.md", "包/AGENTS.md",
                 ".cursor/rules/a.mdc", ".cursorrules", ".github/copilot-instructions.md"]
        for name in names:
            self.write(name, "文\r\n本".encode())
        # 误读任一排除项都会触发 UTF-8 解码错误。
        for name in ["库/索引.md", "维护/版本记录.md", "_backup/old.md", "99_提案_1.md", "99_改动清单_1.md",
                     "99_版本记录.md", "CLAUDE.local.md", "evals/README.md", "private.bin", "sub/foo.md"]:
            self.write(name, b"\xff")
        (self.root / "linked.md").symlink_to("private.bin")
        self.git("add", "-f", ".")
        (self.root / "sub").rename(self.root / "hidden")
        (self.root / "sub").symlink_to("hidden", target_is_directory=True)
        self.write("untracked.md", b"\xff")
        output = self.cli()
        rows = list(csv.reader(io.StringIO(output), delimiter="\t"))
        self.assertEqual(rows[0], ["path", "bytes", "lines", "sha256"])
        self.assertEqual([row[0] for row in rows[1:]], sorted(names))
        self.assertEqual(rows[1][1:], ["7", "2", hashlib.sha256("文\n本".encode()).hexdigest()])
        self.assertNotIn("\r", output)
        self.write(names[0], "文\n本".encode())
        self.assertEqual(self.cli(), output)

    def test_check_including_equal_size_edit_and_unstaged_deletion(self):
        self.write("README.md", b"abc")
        self.write("old.md", b"x")
        self.git("add", ".")
        self.baseline.write_bytes(self.cli().encode())
        self.cli("--check")
        self.write("README.md", b"abd")
        self.assertIn("修改 README.md", self.cli("--check", status=1))
        (self.root / "old.md").unlink()
        self.write("new.md", b"xyz")
        self.git("add", "new.md")
        report = self.cli("--check", status=1)
        self.assertIn("新增 new.md 0 → 3", report)
        self.assertIn("删除 old.md 1 → 0", report)
        self.assertIn("合计 2 → 2 个文件，4 → 6 字节（+2）", report)
        self.baseline.write_bytes(self.cli().encode())
        self.cli("--check")

    def test_empty_inventory_missing_and_invalid_baseline(self):
        self.cli("--check", status=2)
        self.baseline.write_bytes(b"")
        self.cli("--check", status=2)
        self.baseline.write_bytes(self.cli().encode())
        self.cli("--check")
        self.write("AGENTS.md", b"")
        self.git("add", "AGENTS.md")
        self.assertIn("新增 AGENTS.md 0 → 0", self.cli("--check", status=1))
