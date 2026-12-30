"""03 §3.1。所有绑定、项目、领域、索引目标均在临时目录内。"""

import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon import main
from ratoon_tools import ROOT, block
from ratoon_tools.project import check_project


ENTRY = """## 产物线与领域
| 产物线 | 交付什么 | 领域包 | 状态 |
|---|---|---|---|
| 稿件 | 展讯 | 无 | 待验 |
## 当前形态
- 稿件：初稿待验
## 下一步
- 请用户核对开放时间
"""


class EntryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.project = base / "PRIVATE_PROJECT"
        self.root = base / "PRIVATE_RATOON"
        self.domain = self.root / "领域/软件/README.md"
        self.domain.parent.mkdir(parents=True)
        self.domain.write_bytes(b"\xff")
        (self.root / "00_协议.md").write_text("> 版本 v2.2\n", encoding="utf-8")
        root = patch("ratoon_tools.project.ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        for folder in ("00_根", "40_节", "99_状态"):
            (self.project / folder).mkdir(parents=True)
        self.entry = self.project / "00_根/入口.md"
        (self.project / "00_根/全貌.md").write_text("# 展讯\n", encoding="utf-8")
        agents = block(ROOT / "03-根与模板.md", "# 本项目 · Ratoon 入口")
        (self.project / "AGENTS.md").write_text(agents, encoding="utf-8")
        log = base / "PRIVATE_LOG.jsonl"
        log.write_bytes(b"\xff")
        (self.project / ".ratoon.local").write_text(f"ratoon={self.root}\nlog={log}\n", encoding="utf-8")

    def check(self, text, error=None):
        self.entry.write_text(text, encoding="utf-8")
        if error:
            with self.assertRaisesRegex(ValueError, error) as raised:
                check_project(self.project, ready=True)
            message = str(raised.exception)
        else:
            message = check_project(self.project, ready=True)
            self.assertIn("入口内容检查通过", message)
        self.assertNotIn("PRIVATE", message)
        self.assertNotIn(str(self.project.parent), message)

    def test_ready_is_opt_in(self):
        self.check("# 原有入口\n", "产物线")
        self.assertIn("项目接入检查通过", check_project(self.project))
        self.check(ENTRY)
        with patch("sys.argv", ["ratoon.py", "project", str(self.project), "--ready"]), \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            main()
        self.assertIn("入口内容检查通过", out.getvalue())
        self.assertNotIn("PRIVATE", out.getvalue())

    def test_filled_protocol_template_and_optional_files(self):
        text = block(ROOT / "03-根与模板.md", "# {{项目}} · 入口")
        text = text.replace("{{产物线 A}}：{{成品/阶段}}", "官网：首版上线\n  凭：站点\n- 物料：海报初稿")
        text = text.replace("{{领域/软件/README.md 等；没有就写无}}", "领域/软件/README.md")
        text = re.sub(r"\{\{(?!Ratoon\}\})(.*?)\}\}", lambda m: m[1] or "已明确", text)
        stat = Path.stat

        def guarded(path, *args, **kwargs):
            self.assertFalse(path.is_relative_to(self.root / "库"))
            return stat(path, *args, **kwargs)

        with patch.object(Path, "stat", guarded), patch.object(Path, "iterdir", side_effect=AssertionError):
            self.check(text)
        self.assertEqual(sorted(p.name for p in self.entry.parent.iterdir()), ["入口.md", "全貌.md"])
        self.assertFalse((self.root / "库").exists())

    def test_product_columns_names_and_values(self):
        row = "| 稿件 | 展讯 | 无 | 待验 |"
        for old, new in (("产物线 |", "名称 |"), ("状态 |", "交付什么 |"), ("---|", ""),
                         (row, ""), (row, row + "\n" + row), (row, row + "多一列 |"),
                         ("稿件 |", " |"), ("展讯", "{{PRIVATE}}"), ("无 |", " |"), ("待验 |", "待填 |")):
            with self.subTest(old=old, new=new):
                self.check(ENTRY.replace(old, new), "产物线")
        self.check(ENTRY.replace("领域包 | 状态", "状态 | 领域包")
                   .replace("展讯 | 无 | 待验", r"展讯 \| 海报 | 待验 | 暂无包，仅用通用方法"))

    def test_each_line_has_one_current_shape_with_at_most_two_lines(self):
        first = "- 稿件：初稿待验"
        two = ENTRY.replace("## 当前形态", "| 网站 | 展示页 | 软件 | 可用 |\n## 当前形态（每节收尾更新）")
        for value in ("", first, first + "\n" + first, first + "\n- PRIVATE：上线",
                      first + "\n- 网站：{{PRIVATE}}", first + "\n- 网站：｜凭：站点",
                      first + "\n- 网站：上线\n  凭：网页\n  限制：未测手机"):
            with self.subTest(value=value):
                self.check(two.replace(first, value), "当前形态")
        self.check(two.replace(first, "- 网站: 上线\n  凭：网页\n" + first))

    def test_examples_comments_and_other_headings_cannot_supply_fields(self):
        for wrap in ("```md\n{}\n```", "~~~\n{}\n~~~", "<!--\n{}\n-->", "> {}", "## 其他\n{}"):
            for key, field in (("产物线", "| 稿件 | 展讯 | 无 | 待验 |"),
                               ("当前形态", "- 稿件：初稿待验"), ("下一步", "- 请用户核对开放时间")):
                with self.subTest(wrap=wrap, key=key):
                    self.check(ENTRY.replace(field, wrap.format(field)), key)
        for step in ("", "-", "- 待填", "- {{PRIVATE}}｜等外部：无", "- ｜等外部：待用户答复"):
            self.check(ENTRY.replace("- 请用户核对开放时间", step), "下一步")
        self.check(ENTRY + "## 验收单位与红线\n- 什么绝对不能坏：{{PRIVATE}}\n", "红线")

    def test_ready_rejects_leftover_evidence_and_acceptance_placeholders(self):
        self.check(ENTRY.replace("初稿待验", "初稿待验｜凭：{{链接}}"), "当前形态")
        for value in ("", "{{待补}}", "待填"):
            self.check("## 为什么做（定下后不改）\n" + value + "\n" + ENTRY, "为什么做")
        self.check(ENTRY + "## 索引\n- 领域入口：{{链接}}", "索引")
        for field in ("什么绝对不能坏：待填", "红线：", "用户能直接感知的最小成品单位：{{}}"):
            self.check(ENTRY + "## 验收单位与红线\n- " + field, "红线")
        self.check(ENTRY + "## 验收单位与红线\n- 验收单位：一份展讯\n- 红线：开馆时间不变")

    def test_index_only_checks_explicit_local_markdown_targets(self):
        text = ENTRY + "## 索引\n"
        self.check(ENTRY.replace("核对开放时间", "核对开放时间 <!-- 未验 -->"))
        self.check(text + "- `00_根/PRIVATE.md` <!-- 旧链接 -->", "索引")
        self.check(text + '- [旧链接](00_根/PRIVATE.md "历史")', "索引")
        self.check(text + '- [有效链接](00_根/全貌.md "状态")')
        self.check(text + "- 领域入口：无\n- 本机方法库：未初始化\n- [站点](https://example.org/PRIVATE.md)")
        self.check(text + "- 领域入口：`{{Ratoon}}/领域/软件/README.md`\n- 本机方法库：库/索引.md")
        ref = self.project / "00_根/排期 表.md"
        ref.write_bytes(b"\xff")
        self.check(text + "- `00_根/排期 表.md`｜[全貌](00_根/全貌.md#展讯)\n<!-- PRIVATE.md -->")
        for path in ("`00_根/全貌.md`｜`00_根/PRIVATE.md`", "[链接](99_状态/PRIVATE.md)",
                     "领域入口：领域/PRIVATE/README.md", "本机方法库：{{Ratoon}}/库/PRIVATE.md",
                     "../PRIVATE.md", str(self.domain), r"C:\PRIVATE.md", r"\\server\PRIVATE.md",
                     "{{Ratoon}}/领域/../00_协议.md", "{{Ratoon}}/PRIVATE.md", "`00_根/\x00PRIVATE.md`"):
            with self.subTest(path=path):
                self.check(text + "- " + path, "索引")

    def test_index_rejects_symlinks_including_optional_and_parent_paths(self):
        for path, target in (("00_根/复用.md", self.domain), ("文档", self.domain.parent)):
            try:
                (self.project / path).symlink_to(target, target_is_directory=target.is_dir())
            except OSError:
                self.skipTest("文件系统不允许创建符号链接")
        for path in ("00_根/复用.md", "文档/README.md"):
            self.check(ENTRY + f"## 索引\n- `{path}`", "符号链接")
