"""以反例验证检索头、日志和 Skill 的独立转正条件。"""
import json
import unittest
from dataclasses import replace

from ratoon_tools.checks import parse_log
from ratoon_tools.sections import parse_header
from ratoon_tools.skills import Approval, Reuse, SkillRef, eligible


def parse(text):
    return parse_header(iter(text.splitlines()), "完成")


def section(trigger="重试", outcome="已增加重试上限。"):
    return (f"# 节 001 · 重试\n\n触发：{trigger}\n结论：{outcome}\n适用：请求失败\n"
            "不适用：无\n\n状态：完成\n\n## 用户原话\n触发：这行属于正文\n")


def record(agent="工具/执行", summary="完成校验。", stamp="2026-12-30T14:00:00+08:00"):
    fields = dict(time=stamp, agent=agent, summary=summary)
    return (json.dumps(fields, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


class HeaderTests(unittest.TestCase):
    def test_exact_limits(self):
        self.assertEqual(parse(section("字"*40, "果"*80)).outcome, "果"*80)

    def test_exceeds_by_one(self):
        for bad in [section("字"*41), section(outcome="果"*81)]:
            with self.assertRaises(ValueError):
                parse(bad)

    def test_no_body_substitution(self):
        with self.assertRaises(ValueError):
            parse(section().replace("触发：重试\n", ""))

    def test_empty_placeholder_tag_or_wrong_marker(self):
        for bad in ["", "{{待填}}", "重试 #tag"]:
            with self.assertRaises(ValueError):
                parse(section(bad))
        with self.assertRaises(ValueError):
            parse(section().replace("适用：", "适用:"))

    def test_extra_field_or_changed_order(self):
        for bad in [section().replace("状态：", "附加：无\n状态："),
                    section().replace("触发：", "结论：", 1)]:
            with self.assertRaises(ValueError):
                parse(bad)


class LogTests(unittest.TestCase):
    def test_characters(self):
        self.assertEqual(parse_log(record(summary="汉"*80)).summary, "汉"*80)
        with self.assertRaises(ValueError):
            parse_log(record(summary="汉"*81))

    def test_serialized_bytes_include_newline(self):
        room = 512 - len(record("t/r", "字"*80))
        for extra in (0, 1):
            raw = record("t/" + "r"*(1+room+extra), "字"*80)
            self.assertEqual(len(raw), 512+extra)
            if extra:
                with self.assertRaises(ValueError):
                    parse_log(raw)
            else:
                self.assertEqual(parse_log(raw).summary, "字"*80)

    def test_timezone_seconds_and_invalid_date(self):
        for bad in ("2026-12-30T14:00:00", "2026-12-30T14:00:00.5Z", "2026-02-31T14:00:00Z"):
            with self.assertRaises(ValueError):
                parse_log(record(stamp=bad))

    def test_structure_and_duplicates(self):
        for bad in (record()[:-1], record()*2, record(summary="两行\n"),
                    record().replace(b'{', b'{"agent":"x/y",'),
                    record().replace(b'"agent"', b'"author"'), record(agent="bot"),
                    b'{"summary":"x","agent":"a/b","time":"2026-12-30T14:00:00Z"}\n'):
            with self.assertRaises(ValueError):
                parse_log(bad)


class PromotionTests(unittest.TestCase):
    current = SkillRef("demo", "0.2.0")
    reuse = Reuse(current, "独立", True, True, "任务B/验收")
    approval = Approval(current, "认可方法作默认", "决定-7")

    def test_both_positive_paths(self):
        for basis in (self.reuse, self.approval):
            self.assertTrue(eligible(self.current, basis, conflict=False))

    def test_stale_version_or_name_conflict(self):
        for basis in (self.reuse, self.approval):
            self.assertFalse(eligible(SkillRef("demo", "0.3.0"), basis, conflict=False))
            self.assertFalse(eligible(self.current, basis, conflict=True))

    def test_another_skill_with_same_version(self):
        for basis in (self.reuse, self.approval):
            self.assertFalse(eligible(SkillRef("other", "0.2.0"), basis, conflict=False))

    def test_no_substitution_for_explicit_approval(self):
        for purpose in ("同意试用", "同意修订", "接受成品"):
            self.assertFalse(eligible(self.current, replace(self.approval, purpose=purpose), conflict=False))
        self.assertFalse(eligible(self.current, replace(self.approval, decision_ref=""), conflict=False))

    def test_replay_unproven_or_alternative_result(self):
        for basis in (replace(self.reuse, independence="同一任务"), replace(self.reuse, independence="未确定"),
                      replace(self.reuse, accepted=False), replace(self.reuse, evidence_ref=""),
                      replace(self.reuse, used_for_key_steps=False)):
            self.assertFalse(eligible(self.current, basis, conflict=False))


if __name__ == "__main__":
    unittest.main()
