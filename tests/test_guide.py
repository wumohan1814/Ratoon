import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools import ROOT
from ratoon_tools.guide import PARTS, _extract, guide


class GuideTests(unittest.TestCase):
    def test_markdown_fallback_matches_command(self):
        root = (ROOT / "00_协议.md").read_text(encoding="utf-8")
        step, = (line for line in root.splitlines() if line.startswith("- 推进。"))
        self.assertIn("ratoon.py\" guide", step)
        fallback = step.split("无 Python 时读 ")[1].split("。")[0].replace("–", "、§")
        self.assertEqual(fallback.split("，"),
                         [f"`{name[:2]}` §" + "、§".join(numbers) for name, numbers in PARTS.items()])

    def test_public_sections_only(self):
        text = guide()
        self.assertEqual([s for s in text.splitlines() if s.startswith("来源 ")],
                         [f"来源 {f} §{n}" for f, ns in PARTS.items() for n in ns])
        self.assertIn("把现状和下一步写进入口", text)
        self.assertIn("实际采用 Skill 前", text)
        self.assertIn("怎么做的", text)
        self.assertIn("ratoon.py log", text)
        self.assertNotIn("## 4. 节收尾", text)
        self.assertLess(len(text.encode()), 6000)

    def test_software_continuation_keeps_navigation_regression_and_handoff(self):
        output = guide("software")
        doc = (ROOT/"领域/软件/README.md").read_text(encoding="utf-8")
        self.assertIn("本文件 §4–5、`01` §2、§3.1、§3.4–3.5、`02` §1.1–1.2、`03` §6", doc)
        self.assertEqual([line for line in output.splitlines() if line.startswith("来源 ")],
                         [f"来源 {path} §{section}" for path, sections in [
                             ("领域/软件/README.md", ["4", "5"]), ("01-需求链与节.md", ["2", "3.1", "3.4", "3.5"]),
                             ("02-证据与验收.md", ["1.1", "1.2"]), ("03-根与模板.md", ["6"])] for section in sections])
        for term in ("00_根/导航.md", "frozen 项目目录", "--expect", "共用", "回归", "真实输出", "ratoon.py log"):
            self.assertIn(term, output)
        for term in ("## 6. 收尾与发布", "github-release", "技术方案的候选"):
            self.assertNotIn(term, output)

    def test_skill_review_only_returns_the_two_judgment_sections(self):
        text = guide("review")
        doc = (ROOT/"04-领域与技能库.md").read_text(encoding="utf-8")
        self.assertEqual(text, "\n\n".join(_extract(doc, "04 §" + n, n) for n in ("4.3", "5.1")))
        self.assertIn("§4.3、§5.1", (ROOT/"00_协议.md").read_text(encoding="utf-8"))
        self.assertNotIn("skill update", text)
        for term in ("独立复用", "接受成品", "影响未知", "不自行删改", "先验证覆盖和反例"):
            self.assertIn(term, text)
        with self.assertRaisesRegex(ValueError, "未知选读范围"):
            guide("../库")

    def test_cli_from_empty_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, "-B", str(ROOT/"ratoon.py"), "guide"],
                                    cwd=tmp, capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout, guide()+"\n")
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_boundary_and_fenced_examples(self):
        for fence in ("````", "~~~"):
            text = ("## 6. Log\n开头\n" + fence + "md\n## 6. 示例\n```\n## 7. 假标题\n" +
                    fence + "\n### 6.1 子节\n结尾\n\n---\n\n## 其他\n越界")
            result = _extract(text, "日志 §6", "6")
            self.assertTrue(result.startswith("来源 日志 §6\n开头"))
            self.assertTrue(result.endswith("结尾"))

    def test_missing_duplicate_empty_wrong_level_or_unclosed(self):
        for text in ("### 3.10 另节\n内容", "```\n### 3.1 示例\n```",
                     "### 3.1 节\n正文\n### 3.1 重复", "### 3.1 空\n---\n## 4. 下节",
                     "## 3.1 层级\n正文", "### 3.1 节\n```"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                _extract(text, "测试 §3.1", "3.1")

    def test_comments_and_parent_scope(self):
        data = "## 3. 做法\n### 3.1 续作\n甲\n<!--\n### 3.2 草稿\n-->\n乙"
        result = _extract(data, "续作", "3.1")
        self.assertTrue(result.endswith("乙"))
        self.assertNotIn("草稿", result)
        for bad in (data.replace("## 3.", "## 8."), data.replace("-->", "")):
            with self.assertRaises(ValueError):
                _extract(bad, "续作", "3.1")

    def test_missing_source_cannot_fall_back_to_project(self):
        with patch("ratoon_tools.guide.ROOT") as root:
            path = root.__truediv__.return_value
            path.is_symlink.return_value = False
            path.read_text.side_effect = FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                guide()
            root.__truediv__.assert_called_once_with("01-需求链与节.md")
