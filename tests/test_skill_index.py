"""用公开模板和内存中的样例测试登记行编辑。"""

import unittest
from codecs import BOM_UTF8

from ratoon_tools import ROOT
from ratoon_tools.skill_index import COLUMNS, replace_entry
from ratoon_tools.skills import cells, registry


class SkillIndexTests(unittest.TestCase):
    row = {"名称": "demo", "状态": "生效", "用途与触发": "验证|复测", "版本": "2.0", "来源": "示例",
           "适用领域": "软件", "依赖": "无", "用过的项目": "项目甲", "覆盖/替代": "无", "最近变更": "升版"}

    def setUp(self):
        self.template = (ROOT / "模板/技能库/索引.md").read_text(encoding="utf-8")

    def test_insert_into_template_and_undo(self):
        header = next(line for line in self.template.splitlines() if line.startswith("|"))
        self.assertEqual(tuple(cells(header)), COLUMNS)
        raw = BOM_UTF8 + self.template.replace("\n", "\r\n").encode()
        line = "| demo | 生效 | 验证\\|复测 | 2.0 | 示例 | 软件 | 无 | 项目甲 | 无 | 升版 |\r\n"
        marker = "\r\n## 非 Skill 资产".encode()
        changed = replace_entry(raw, "demo", self.row)
        self.assertEqual(changed, raw.replace(marker, line.encode() + marker))
        self.assertEqual(registry(changed.decode("utf-8-sig")), {"demo": self.row})
        self.assertEqual(replace_entry(changed, "demo", None), raw)
        with self.assertRaises(ValueError):
            replace_entry(raw, "demo", None)

    def test_reordered_and_extra_columns_mixed_endings(self):
        header = "| 备注 | 版本 | 名称 | 状态 | 用途与触发 | 来源 | 适用领域 | 依赖 | 用过的项目 | 覆盖/替代 | 最近变更 |\r\n"
        rule = "|" + ":---|" * 11 + "\n"
        other = "|备注|1|before|候选|旧|示例|无|无|无|无|建|\n"
        prefix = BOM_UTF8 + (header + rule + other + " \r\n").encode()
        old = "| 原\\|值 | 1 | demo | 生效 | 旧 | 示例 | 软件 | 无 | 无 | 无 | 建 |\r\n"
        new = "| 原\\|值 | 2.0 | demo | 生效 | 验证\\|复测 | 示例 | 软件 | 无 | 项目甲 | 无 | 升版 |\r\n"
        after = ("\n" + other.replace("before", "after")).encode()
        assets = "\r\n\n## 非 Skill 资产\r\n| demo | 同名资产 | 1 |\n  ".encode()
        raw = prefix + old.encode() + after + assets
        changed = replace_entry(raw, "demo", self.row)
        self.assertEqual(changed, prefix + new.encode() + after + assets)
        removed = replace_entry(changed, "demo", None)
        self.assertEqual(removed, prefix + after + assets)
        added = new.replace("原\\|值", "无").replace("\r\n", "\n")
        self.assertEqual(replace_entry(removed, "demo", self.row), prefix + after + added.encode() + assets)

    def test_end_of_file_without_line_break(self):
        table = self.template.split("## 非 Skill 资产")[0].rstrip().replace("\n", "\r\n").encode()
        raw = replace_entry(table, "demo", self.row)
        self.assertTrue(raw.startswith(table + b"\r\n|"))
        self.assertTrue(raw.endswith(b"|"))
        revised = dict(self.row, 用途与触发=r"含\|或||")
        updated = replace_entry(raw, "demo", revised)
        self.assertTrue(updated.endswith(b"|"))
        self.assertEqual(registry(updated.decode()), {"demo": revised})

    def test_reject_incomplete_invalid_or_lossy_entries(self):
        raw = self.template.encode()
        for bad in ({}, dict(self.row, 备注="多余"), dict(self.row, 名称="other"),
                    dict(self.row, 状态="未知"), dict(self.row, 版本=2),
                    dict(self.row, 来源=""), dict(self.row, 来源=" 前导空格"),
                    dict(self.row, 用途与触发="跨\n行"), dict(self.row, 最近变更="末尾\r"),
                    dict(self.row, 依赖="跨\u2028行")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace_entry(raw, "demo", bad)
        with self.assertRaises(ValueError):
            replace_entry(raw, "../demo", dict(self.row, 名称="../demo"))

    def test_reject_invalid_index_before_editing(self):
        table = self.template.split("## 非 Skill 资产")[0].encode()
        line = "| demo | 候选 | 旧 | 1 | 示例 | 无 | 无 | 无 | 无 | 建 |\n".encode()
        for bad in (b"", b"\xff", table + b"| short |", table + line * 2):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                replace_entry(bad, "demo", self.row)
