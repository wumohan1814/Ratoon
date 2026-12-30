import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools import ROOT
from ratoon_tools.sections import NOTICE, check_section, index, new, publish, read_section


def sample(n, status="完成"):
    return (f"# 节 {n:03d} · 标题\n\n触发：测试 | 复验\n结论：版本 1.2 有效。第二句。\n"
            f"适用：检查\n不适用：无\n\n状态：{status}\n\n## 用户原话\n触发：正文\n")


def complete(delivery="用户已验收", verdict="通过"):
    return (sample(1).replace("状态：完成", f"状态：完成\n交付状态：{delivery}") +
            "\n## 留痕与凭\n- 实际交出了什么：表格导出\n- 凭：交付/订单.csv\n"
            "- 条件与产生方式：用两笔测试订单导出\n- 未证明什么：十万笔以上\n"
            f"\n## 用户结论\n{verdict}\n")


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.base = self.project / "40_节"
        self.view = self.base / "索引.md"
        for group in ("待办", "完成", "归档"):
            (self.base / group).mkdir(parents=True)

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "ratoon.py"), *args],
                                cwd=self.project, capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def put(self, name, data):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")
        return path

    def test_cli_preview_create_complete_rebuild(self):
        args = ["new", ".", "示例", "--trigger", "原话"]
        preview = self.cli(*args).stdout
        self.assertIn("# 节 001 · 示例", preview)
        self.assertIn("## 留痕与凭", preview)
        self.assertEqual(list((self.base / "待办").iterdir()), [])
        self.cli(*args, "--write")
        todo = self.base / "待办/001-示例.md"
        self.assertEqual(todo.read_text(encoding="utf-8"), preview)
        self.cli("section", todo)
        pending = self.cli("index", ".").stdout
        self.assertIn("| 001 | 示例 | 待办 | 原话 | — |", pending)
        self.assertFalse(self.view.exists())
        self.cli("index", ".", "--check", expected=1)
        self.cli("index", ".", "--write")
        self.cli("index", ".", "--check")
        done = todo.rename(self.base / "完成/001-示例.md")
        self.cli("section", done, expected=1)
        done.write_text(sample(1), encoding="utf-8")
        self.cli("section", done, expected=1)
        done.write_text(complete(), encoding="utf-8")
        self.cli("section", done)
        self.cli("index", ".", "--check", expected=1)
        self.cli("index", ".", "--write")
        self.cli("index", ".", "--check")

    def test_before_decision_uses_only_the_method_record(self):
        template = new(self.project, "修复", "样例")
        path = self.put("待办/001-修复.md", template)
        self.cli("section", path, "--before-decision", expected=1)
        label = "- 外部检索凭据（中改及以上）："
        original = next(line for line in template.splitlines() if line.startswith(label))

        def write(level, line):
            text = template.replace("微改 / 中改 / 大改", level).replace(original, line)
            path.write_text(text, encoding="utf-8")

        write("微改", "")
        check_section(path, before_decision=True)
        good = label + "标准库｜表格转义｜2026-02-28 → 拼接既有实现，保留列序"
        for line in ("", original, label+"未检索", label+"未检索：原因与影响", label+"不适用：",
                     good.replace("02-28","02-30"), good.replace("表格转义",""), good.split("→")[0],
                     good+"\n"+good, "```\n"+good+"\n```", "## 用户原话\n"+good):
            write("中改", line)
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "检索凭据"):
                check_section(path, before_decision=True)
        for line in (label+"不适用：只重排现有文案",label+"未检索：离线，外部候选待核",good):
            write("大改", line)
            check_section(path, before_decision=True)
        self.cli("section", path, "--before-decision")
        self.cli("section", path, "--before-decision", "--awaiting-review", expected=2)

    def test_reviewable_draft_requires_current_delivery_field(self):
        draft = sample(2,"进行中")
        path = self.put("待办/002-修复.md", draft)
        for field in ("", "交付状态：未形成", "交付状态：用户已验收",
                      "交付状态：未形成\n交付状态：成品待验", "```\n交付状态：成品待验\n```",
                      "<!--\n交付状态：成品待验\n-->"):
            path.write_text(draft.replace("状态：进行中", "状态：进行中\n"+field) +
                            "交付状态：成品待验\n", encoding="utf-8")
            check_section(path)
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "成品待验"):
                check_section(path, awaiting_review=True)
        self.cli("section", path, "--awaiting-review", expected=1)
        ready = draft.replace("状态：进行中", "状态：进行中\n交付状态：成品待验")
        path.write_text(ready, encoding="utf-8")
        self.assertIn("尚无节索引", self.cli("section", path, "--awaiting-review").stdout)
        self.assertFalse(self.view.exists())
        self.cli("index", self.project, "--write")
        self.assertNotIn("尚无节索引", self.cli("section", path, "--awaiting-review").stdout)
        for group in ("完成", "归档"):
            with self.assertRaises(ValueError):
                check_section(self.put(group+"/002-修复.md", ready), awaiting_review=True)

    def test_awaiting_review_rejects_an_explicit_approval(self):
        draft = sample(2, "进行中").replace("状态：进行中", "状态：进行中\n交付状态：成品待验")
        path = self.put("待办/002-修复.md", draft)
        for verdict in ("通过", "通过。", "通过（用户确认）"):
            path.write_text(draft + "\n## 用户结论\n" + verdict, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "冲突"):
                check_section(path, awaiting_review=True)
        path.write_text(draft + "\n## 用户结论\n未验收\n```\n通过\n```\n## 自测\n通过", encoding="utf-8")
        check_section(path, awaiting_review=True)

    def test_checked_completion_uses_current_template(self):
        text = new(self.project, "修正文案", "标题错字")
        replacements = {"结论：": "错字已改。", "适用：": "标题修正", "不适用：": "无",
                        "状态：": "完成", "交付状态：": "成品待验"}

        def fill():
            lines = []
            for line in text.splitlines():
                key = line.partition("：")[0] + "："
                lines.append(key + replacements[key] if key in replacements else line)
            return "\n".join(lines) + "\n"

        path = self.put("完成/001-修正文案.md", fill())
        self.cli("section", path, expected=1)
        # 历史索引仅复现节头，不把旧节批量当作新验收。
        self.assertIn("| 001 | 修正文案 | 完成 |", index(self.project))
        replacements.update({"交付状态：": "用户已验收", "- 实际交出了什么：": "标题",
                             "- 凭：": "交付/标题.txt", "- 条件与产生方式：": "用户读导出稿",
                             "- 未证明什么：": "无"})
        before, after = fill().split("## 用户结论\n")
        self.assertTrue(after.startswith("{{"))
        path.write_text(before + "## 用户结论\n通过（导出稿）\n", encoding="utf-8")
        self.cli("section", path)

    def test_delivery_matches_verdict(self):
        internal = "不适用（内部核验·仅内部计算）"
        for delivery, verdict in [("用户已验收", "通过。"), ("已交付（下载·12-30）", "通过：已读"),
                                  ("已交付（官网·2024-02-29）", "通过"), ("已交付（官网·12月30日）", "通过"),
                                  ("内部已核验", internal)]:
            with self.subTest(delivery=delivery, verdict=verdict):
                self.assertEqual(check_section(self.put("完成/001-表.md", complete(delivery, verdict))).status, "完成")
        for delivery, verdict in [("未形成", "通过"), ("成品待验", "通过"), ("用户已验收", "未验收"),
                                  ("用户已验收", "通过 / 待改"), ("用户已验收", "通过\n待改"),
                                  ("用户已验收", internal), ("已交付（渠道·日期）", "通过"),
                                  ("已交付（官网·2026-02-31）", "通过"), ("已交付（官网·13-03）", "通过"),
                                  ("已交付（下载·12-30）", "待改"), ("内部已核验", "通过"),
                                  ("内部已核验", "不适用（内部核验·原因）")]:
            with self.subTest(delivery=delivery, verdict=verdict), self.assertRaises(ValueError):
                check_section(self.put("完成/001-表.md", complete(delivery, verdict)))

    def test_no_placeholders_duplicates_or_misplaced_fields(self):
        text = complete()
        for line in ("交付状态：用户已验收", "## 留痕与凭", "- 实际交出了什么：表格导出", "- 凭：交付/订单.csv",
                     "- 条件与产生方式：用两笔测试订单导出", "- 未证明什么：十万笔以上", "## 用户结论", "通过"):
            for replacement in ("", line + "\n" + line, line.partition("：")[0] + "：{{待填}}"):
                with self.subTest(line=line, replacement=replacement), self.assertRaises(ValueError):
                    check_section(self.put("完成/001-表.md", text.replace(line, replacement)))
        for fake in ("无", "待填", "未验收", "待验", "N/A", "\n## 其他\n- 凭：冒充", "\n> - 凭：引文", "\n```md\n- 凭：示例\n```",
                     "\n<!--\n- 凭：注释\n-->", "\n~~~\n- 凭：示例\n~~~"):
            with self.subTest(fake=fake), self.assertRaisesRegex(ValueError, "凭"):
                replacement = fake if "\n" in fake else "- 凭：" + fake
                check_section(self.put("完成/001-表.md", text.replace("- 凭：交付/订单.csv", replacement)))

    def test_deterministic_projection(self):
        self.put("完成/010-测试.md", sample(10))
        self.put("完成/002-测试.md", sample(2))
        self.put("归档/003-测试.md", sample(3))
        text = index(self.project)
        self.assertTrue(text.startswith("> " + NOTICE + "\n"))
        self.assertLess(text.index("| 002"), text.index("| 010"))
        self.assertIn(r"测试 \| 复验 | 版本 1.2 有效。", text)
        self.assertNotIn("第二句", text)
        self.assertNotIn("正文", text)
        index(self.project, write=True)
        with patch("ratoon_tools.sections.publish") as publish:
            index(self.project, write=True)
            publish.assert_not_called()
        self.assertEqual(self.view.read_bytes(), text.encode())

    def test_old_archive_only_lists_names(self):
        archive = self.project / "_archive"
        archive.mkdir()
        (archive / "080-保留.md").write_bytes(b"\xff")
        (archive / "其他.md").write_bytes(b"\xff")
        self.put("归档/005-测试.md", sample(5))
        self.assertIn("| 080 | 保留 | 归档 | — | — |", index(self.project))
        self.assertIn("# 节 081", new(self.project, "下节", "触发"))

    def test_conflict_exhaustion_and_invalid_titles(self):
        self.put("完成/999-满.md", sample(999))
        with self.assertRaisesRegex(ValueError, "节号已超出"):
            new(self.project, "越界", "触发", write=True)
        self.put("待办/999-重号.md", sample(999, "待办"))
        for action in (lambda: index(self.project, write=True), lambda: new(self.project, "新", "测试")):
            with self.assertRaisesRegex(ValueError, "重复"):
                action()
        self.assertFalse(self.view.exists())

    def test_guard_writes(self):
        for title in ("../越界", " ", "文本\n标题"):
            with self.assertRaises(ValueError):
                new(self.project, title, "触发", write=True)
        with self.assertRaises(ValueError):
            new(self.project, "正常", "触发\n状态：完成", write=True)
        self.put("索引.md", "# 人工笔记")
        with self.assertRaisesRegex(ValueError, "生成标记"):
            index(self.project, write=True)
        self.assertEqual(self.view.read_bytes(), "# 人工笔记".encode())
        (self.base / ".ratoon.lock").mkdir()
        with self.assertRaisesRegex(ValueError, "锁定"):
            new(self.project, "示例", "触发", write=True)

    def test_no_clobber_on_external_changes(self):
        self.view.write_bytes(b"another writer")
        with self.assertRaises(FileExistsError):
            publish(self.view, "ours", None)
        with self.assertRaisesRegex(ValueError, "其他写入"):
            publish(self.view, "ours", b"older version")
        self.assertEqual(self.view.read_bytes(), b"another writer")

    def test_invalid_folder_cannot_redirect_writes(self):
        pending = self.base / "待办"
        outside = self.project / "other"
        pending.rename(outside)
        pending.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "符号链接"):
            new(self.project, "示例", "测试", write=True)
        self.assertEqual(list(outside.iterdir()), [])

    def test_rollback_on_failed_write_and_invalid_source(self):
        index(self.project, write=True)
        before = self.view.read_bytes()
        path = self.put("完成/005-例.md", sample(5))
        with patch("ratoon_tools.sections.os.replace", side_effect=OSError("故障")):
            with self.assertRaises(OSError):
                index(self.project, write=True)
        self.assertEqual(before, self.view.read_bytes())
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), sorted(["完成", "待办", "归档", "索引.md"]))
        path.write_text(sample(6), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "编号"):
            index(self.project, write=True)
        self.assertEqual(before, self.view.read_bytes())

    def test_legacy_opt_in_only_for_absent_header(self):
        path = self.put("完成/001-老节.md", "# 节 001 · 老节\n状态：完成\n")
        with self.assertRaises(ValueError):
            index(self.project)
        self.assertIn("| 老节 | 完成 | — | — |", index(self.project, legacy=True))
        path.write_text("# 节 001 · 老节\n触发：有\n状态：完成\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            index(self.project, legacy=True)

    def test_reject_symlinks(self):
        dest = self.project / "外部"
        dest.write_text("不可覆盖", encoding="utf-8")
        self.view.symlink_to(dest)
        with self.assertRaises(ValueError):
            index(self.project, write=True)
        link = self.base / "待办/001-例.md"
        link.symlink_to(dest)
        with self.assertRaises(ValueError):
            read_section(link)
        self.assertEqual(dest.read_bytes(), "不可覆盖".encode())

    def test_log_preview_and_append_are_separate(self):
        path = self.put("work.jsonl", "")
        args = ("log", path, "--project", "示例", "--agent", "工具/执行", "--summary", "重建索引，待用户验收。")
        sample = json.loads(self.cli(*args).stdout)
        self.assertEqual(list(sample), ["v", "time", "project", "agent", "section", "skills", "summary"])
        self.assertEqual((sample["v"], sample["project"], sample["section"], sample["skills"]), (2, "示例", None, []))
        self.assertEqual(path.read_bytes(), b"")
        self.cli(*args, "--write")
        previous = path.read_bytes()
        self.assertTrue(previous.endswith(b"\n"))
        self.assertIn("重建索引".encode(), previous)
        self.cli(*args, "--write")
        self.assertTrue(path.read_bytes().startswith(previous))
        self.assertIn("2 行", self.cli("log", path).stdout)

    def test_invalid_log_requests_do_not_touch_existing_data(self):
        path = self.put("work.jsonl", "PRIVATE")
        for args in ((), ("--agent", "工具/角色"), ("--agent", "bad", "--summary", "PRIVATE"),
                     ("--agent", "工具/角色", "--summary", "PRIVATE")):
            err = self.cli("log", path, "--project", "示例", *args, "--write", expected=2 if len(args)<4 else 1)
            self.assertNotIn("PRIVATE", err.stderr)
            self.assertEqual(path.read_bytes(), b"PRIVATE")
        for name in ("missing", "link"):
            dest = self.base/name
            if name == "link":
                dest.symlink_to(path)
            self.cli("log", dest, "--project", "示例", "--agent", "工具/角色", "--summary", "ok", "--write", expected=1)
            self.assertFalse(dest.is_file() and not dest.is_symlink())
        self.assertEqual(path.read_bytes(), b"PRIVATE")

    def test_log_schema_regressions_from_minimal_context(self):
        for fields in (("protocol","section","files","verification","status"),
                       ("time","section","protocol","result","verification","next")):
            data = json.dumps(dict.fromkeys(fields,"value")) + "\n"
            self.cli("log", self.put("work.jsonl", data), expected=1)

    def test_log_errors_do_not_print_input(self):
        path = self.put("log.jsonl", '{"summary":"PRIVATE_VALUE"}\n')
        failure = self.cli("log", path, expected=1)
        self.assertIn("L1", failure.stderr)
        self.assertNotIn("PRIVATE_VALUE", failure.stderr)
