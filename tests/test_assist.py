import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ratoon_tools import ROOT
from ratoon_tools.brief import brief, review
from ratoon_tools.guide import guide
from ratoon_tools.measure import benchmark, compare


class AssistTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.section = self.root / "40_节/待办/001-秘密标题.md"
        self.section.parent.mkdir(parents=True)
        self.text = """# 节 001 · 秘密标题
状态：进行中
用户反馈：秘密反馈
## 用户原话
> 请分拣
<!-- 秘密注释 -->
~~~
## 用户原话
秘密代码
~~~
## 我的复述
秘密复述
## 用户结论
秘密结论
## 用户操作 · 2026-12-30
- 退回修改 · 秘密原因
"""
        self.section.write_text(self.text, encoding="utf-8")
        self.source = self.root / "文.md"
        self.source.write_bytes("中\r\nA".encode())
        self.data = dict(conditions="same env / A", samples={"ms":[3, 1, 2]}, checks={"a":"pass","b":"pass"})
        self.evidence = self.root / "samples.json"
        self.old = self.report("old")

    def report(self, name):
        self.evidence.write_text(json.dumps(self.data), encoding="utf-8")
        path = self.root / (name+".json")
        path.write_text(benchmark(self.root, ["文.md"], self.evidence), encoding="utf-8")
        return path

    def cli(self, *args):
        return subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT/"ratoon.py"), *args],
                              cwd=self.root, encoding="utf-8", capture_output=True, timeout=10)

    def test_blind(self):
        result = self.cli("verify", ".", "--section","001","--blind")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("请分拣", result.stdout)
        self.assertNotIn("秘密", result.stdout)

    def test_ambiguous_or_empty(self):
        for bad in ("{{待填}}", "## 用户原话\n第二次", "> ~~~\n> 秘密代码\n> ~~~", "    秘密缩进代码"):
            self.section.write_text(self.text.replace("> 请分拣", bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                brief(self.root, 1, True)
        self.section.with_name("001-重复.md").touch()
        p = self.cli("verify",".","--section","001","--blind")
        self.assertNotEqual(p.returncode, 0)
        self.assertNotIn("秘密", p.stdout + p.stderr)

    def test_legacy_review_and_read_only(self):
        (self.root/"99_状态").mkdir()
        (self.root/"99_状态/决策.md").write_text("第001节 保留旧稿",encoding="utf-8")
        def snapshot():
            return {p:p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        original = snapshot()
        self.assertIn("保留旧稿", brief(self.root,1))
        self.assertIn("退回记录 1", review(self.root,10))
        self.assertEqual(original,snapshot())

    def test_cli_missing_and_pending(self):
        second = self.section.with_name("002-周报.md")
        second.write_text("# 节 002 · 周报\n状态：等拍板\n交付状态：成品待验\n",encoding="utf-8")
        result = self.cli("review",".","--limit","1")
        self.assertIn("成品待验 1",result.stdout)
        self.assertNotIn("秘密",result.stdout)
        self.assertIn("入口.md · 缺失",self.cli("context",".","--section","002").stdout)
        self.assertNotEqual(self.cli("verify",".","--section","002","--blind").returncode,0)

    def test_no_archive_scan(self):
        folder = self.root / "40_节/归档"
        folder.mkdir()
        (folder/"001-重复.md").write_bytes(b"\xff")
        self.assertIn("请分拣", brief(self.root,1,True))
        self.assertIn("1/1", review(self.root,10))

    def test_snapshot(self):
        item = json.loads(self.old.read_text(encoding="utf-8"))["files"][0]
        self.assertEqual((item["bytes"], item["lines"]), (6,2))
        for files in [["文.md","文.md"], ["./文.md"], ["../文.md"], [".ratoon.local"], ["missing"]]:
            with self.assertRaises((ValueError,OSError)):
                benchmark(self.root, files, self.evidence)

    def test_no_false_win(self):
        self.source.write_bytes(b"ABC")
        self.data.update(samples={"ms":[1]},checks={"a":"fail"})
        new = self.report("new")
        self.data.update(conditions="other env")
        other = self.report("other")
        text = compare([self.old, new, other])
        for term in ("回归 · a", "b · pass → 缺测", "不可比", "ms 中位数 · 2 → 1", "bytes · 6 → 3"):
            self.assertIn(term, text)
        self.assertNotIn("→",text.split("方案 other.json")[1])

    def test_malformed_evidence(self):
        for bad in ['{"conditions":"a","conditions":"b","samples":{},"checks":{}}',
                    '{"conditions":"a","samples":{"ms":[NaN]},"checks":{}}',
                    '{"conditions":"a","samples":{"ms":[-1e-500]},"checks":{}}',
                    '{"conditions":"a","samples":{},"checks":{"a":"OK"}}']:
            self.evidence.write_text(bad, encoding="utf-8")
            with self.assertRaises(ValueError):
                benchmark(self.root, ["文.md"], self.evidence)

    def test_cli_measurement(self):
        p = self.cli("benchmark",".","--file","文.md","--evidence","samples.json")
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(json.loads(p.stdout),json.loads(self.old.read_text(encoding="utf-8")))
        self.assertIn("两侧均通过 2",self.cli("compare","old.json","old.json").stdout)

    def test_quick(self):
        for topic, budget in [("quick",1914), ("quick-software",2908)]:
            result = guide(topic)
            self.assertLessEqual(len(result.encode()),budget)
            for term in ("主动挑战","独验","不改待验件","03 §6","原节","入口.md","inbox"):
                self.assertIn(term,result)
        self.assertIn("--expect",guide("quick-software"))
