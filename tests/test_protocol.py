import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools import ROOT, block
from ratoon_tools.checks import check_protocol
from ratoon_tools.skills import check_library, metadata


class ProtocolTests(unittest.TestCase):
    def test_public_protocol(self):
        check_protocol()

    def test_templates_separate_unverified_results_and_assets(self):
        before = Path.read_text
        for name, old, new, reason in (
                ("项目复盘.md", "做到但未验证", "待办", "复盘模板"),
                ("索引.md", "| 资产 |", "| 技能 |", "非 Skill 资产"),
                ("SKILL.md", "## 验证", "```\n## 验证\n```", "章节")):
            def altered(path, **kwargs):
                text = before(path, **kwargs)
                return text.replace(old,new) if path.name == name else text
            with self.subTest(name=name), patch.object(Path, "read_text", altered), \
                    self.assertRaisesRegex(ValueError, reason):
                check_protocol()

    def test_builtin_feedback_cannot_drift(self):
        from ratoon_tools.skills import skill

        def stale(path, **kwargs):
            description, current = skill(path, **kwargs)
            return description, current and bool(kwargs.get("template"))

        with patch("ratoon_tools.checks.skill", side_effect=stale), self.assertRaisesRegex(ValueError, "内置反馈"):
            check_protocol()

    def test_binding_stays_machine_independent(self):
        for marker in ("log=", "ratoon=", ".ratoon.local", "00_协议.md", "/Users/demo", r"C:\Users\demo"):
            def changed(path, prefix, language="markdown"):
                original = block(path, prefix, language)
                if prefix != "# 本项目 · Ratoon 入口":
                    return original
                return original.replace(marker, "") if marker in original else original + marker

            with self.subTest(marker=marker), patch("ratoon_tools.checks.block", side_effect=changed), \
                    self.assertRaisesRegex(ValueError, "AGENTS 模板"):
                check_protocol()

    def test_both_readmes_list_same_modules(self):
        def table(file):
            text = (ROOT / file).read_text(encoding="utf-8")
            return [path for row in text.splitlines() if row.startswith("| `")
                    for path in re.findall(r"`([^`]+)`", row.split("|")[1])]

        self.assertIn("ratoon.py", table("README.md"))
        self.assertEqual(table("README.md"), table("README.en.md"))


class SkillsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name) / "库"
        self.index = self.base / "索引.md"
        self.package = self.base / "候选/demo"
        self.skill = self.package / "SKILL.md"
        self.template = (ROOT / "模板/技能库/索引.md").read_text(encoding="utf-8")
        self.row = r"| demo | 候选 | 试验 \| 示例 | 1.0.0 | 示例 | 软件 | 无 | 无 | 无 | 初建 |"
        self.text = ('---\ndescription: "试验 | 示例"\nname: demo\n---\n'
                     '# 示例\n\n## 使用后反馈\n历史条款\n')

    def seed(self, row=None, data=None):
        self.package.mkdir(parents=True, exist_ok=True)
        self.skill.write_text(self.text if data is None else data, encoding="utf-8")
        before, after = self.template.split("## 非 Skill 资产")
        table = before + (self.row if row is None else row) + "\n\n## 非 Skill 资产" + after
        self.index.write_text(table, encoding="utf-8")
        return table

    def test_empty_install_is_read_only(self):
        self.assertIn("未初始化", check_library(self.base))
        self.assertFalse(self.base.exists())
        self.base.mkdir()
        self.index.write_text(self.template, encoding="utf-8")
        self.assertIn("0 项登记", check_library(self.base))

    def test_checker_uses_only_index_and_registered_areas(self):
        before = self.seed()
        history = self.base / "历史/demo/0.2.0"
        history.mkdir(parents=True)
        (history / "SKILL.md").write_bytes(b"\xff")
        self.assertIn("1 项反馈措辞", check_library(self.base))
        self.assertEqual(self.index.read_bytes(), before.encode())
        self.assertEqual(self.skill.read_bytes(), self.text.encode())

    def test_partial_install_and_orphaned_row_fail(self):
        self.package.mkdir(parents=True)
        with self.assertRaises(ValueError):
            check_library(self.base)
        self.seed()
        self.package.rename(self.base / "其他")
        with self.assertRaisesRegex(ValueError, "找不到"):
            check_library(self.base)

    def test_bad_registry_and_package_drift(self):
        for row in (self.row.replace("候选", "生效"), self.row.replace("1.0.0", ""),
                    self.row.replace("示例", "漂移"), self.row + "\n" + self.row, ""):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.seed(row=row)
                check_library(self.base)
        for bad in (self.text.replace("demo", "other"), self.text.replace("使用后反馈", "其他"),
                    self.text.replace("demo", "中文"), self.text.replace("demo", "demo\nname: demo")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.seed(data=bad)
                check_library(self.base)

    def test_unsupported_yaml_fails_visibly(self):
        with self.assertRaisesRegex(ValueError, "复核"):
            metadata("---\nname: demo\ndescription: >\n  示例\n---\n")
