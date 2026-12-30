"""候选预检。所有案例共用公开模板，在临时库运行。"""

import json
import re
import shlex
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import ratoon
from ratoon_tools import ROOT, block
from ratoon_tools.skills import check_promotion


class QualificationTests(unittest.TestCase):
    reuse = dict(name="demo", version="1.0", independence="独立", accepted=True,
                 used_for_key_steps=True, evidence_ref="任务B/验收")
    approval = dict(name="demo", version="1.0", purpose="认可方法作默认", decision_ref="决定-7")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / "库"
        self.package = self.base / "候选/demo"
        self.package.mkdir(parents=True)
        self.proof = self.root / "依据.json"
        self.index = self.base / "索引.md"
        self.skill = self.package / "SKILL.md"
        template = (ROOT / "模板/技能库/索引.md").read_text(encoding="utf-8")
        row = "| demo | 候选 | 验证 | 1.0 | 示例 | 软件 | 无 | 无 | 无 | 初建 |\n"
        self.table = template.replace("## 非 Skill 资产", row + "\n## 非 Skill 资产")
        self.index.write_text(self.table, encoding="utf-8")
        self.skill.write_text("---\nname: demo\ndescription: 验证\n---\n## 使用后反馈\n旧条款\n",
                              encoding="utf-8")
        self.proof.write_text(json.dumps(self.reuse), encoding="utf-8")

    def check(self):
        return check_promotion(self.base, "demo", self.proof)

    def test_documented_statements(self):
        docs = (ROOT / "04-领域与技能库.md").read_text(encoding="utf-8")
        part = docs.split("### 4.3 ")[1].split("\n## ")[0]
        examples = re.findall(r"^```json\n(.*?)^```$", part, re.M | re.S)
        self.assertEqual(len(examples), 2)
        for statement in examples:
            self.proof.write_text(statement, encoding="utf-8")
            self.assertIn("符合转正条件", self.check())

    def test_bilingual_cli_examples_run_without_writes(self):
        from ratoon_tools.sections import draft

        project = self.root / "示例项目"
        for folder in ("00_根", "40_节/待办", "99_状态"):
            (project / folder).mkdir(parents=True)
        entry = block(ROOT / "03-根与模板.md", "# 本项目 · Ratoon 入口")
        (project / "AGENTS.md").write_text(entry, encoding="utf-8")
        for name in ("入口", "全貌"):
            (project / f"00_根/{name}.md").write_text("示例", encoding="utf-8")
        section = project / "40_节/待办/001-示例.md"
        section.write_text(draft(1, "示例", "测试"), encoding="utf-8")
        log = project / "记录.jsonl"
        log.touch()
        (project / ".ratoon.local").write_text(f"ratoon={ROOT}\nlog={log}\n", encoding="utf-8")
        values = {k:str(v) for keys,v in [
            (("项目目录","PROJECT"),project), (("节文件路径","SECTION_FILE"),section),
            (("日志路径","LOG_FILE"),log), (("技能名","NAME"),"demo"),
            (("本机依据.json","PROOF.json"),self.proof)] for k in keys}

        def snapshot():
            return {p:p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")}

        expected = snapshot()
        for name in ("README.md", "README.en.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            examples = re.findall(r"^python3 ratoon.py (.+)$", text, re.M)
            commands = []
            for example in examples:
                args = [values.get(arg,arg) for arg in shlex.split(example)]
                commands.append(args[0])
                self.assertNotIn("--write",args)
                with self.subTest(doc=name,command=example), patch.object(ratoon, "ROOT", self.root), \
                        patch("sys.argv", ["ratoon.py", *args]), redirect_stdout(StringIO()):
                    ratoon.main()
            self.assertCountEqual(commands, "check project guide new section index log log skills eligible".split())
        self.assertEqual(snapshot(),expected)

    def test_cli_preflight(self):
        args = ["ratoon.py", "eligible", "demo", str(self.proof)]
        output = StringIO()
        with patch.object(ratoon, "ROOT", self.root), patch("sys.argv", args):
            with redirect_stdout(output):
                ratoon.main()
            self.assertIn("未更改", output.getvalue())
            self.proof.write_text('{"PRIVATE_VALUE":', encoding="utf-8")
            with redirect_stderr(output), self.assertRaises(SystemExit) as exc:
                ratoon.main()
            self.assertEqual(exc.exception.code, 1)
            self.assertNotIn("PRIVATE_VALUE", output.getvalue())

    def test_acceptance_is_read_only_and_targeted(self):
        other = self.base / "候选/else/SKILL.md"
        other.parent.mkdir()
        other.write_bytes(b"\xff")

        def snapshot():
            return {p: p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")}

        for proof in (self.reuse, self.approval):
            self.proof.write_text(json.dumps(proof), encoding="utf-8")
            before = snapshot()
            self.assertIn("符合转正条件", self.check())
            self.assertEqual(snapshot(), before)

    def test_reject_weak_ambiguous_or_stale_claims(self):
        for bad in (dict(self.reuse, name="other"), dict(self.reuse, version="0.9"),
                    dict(self.reuse, accepted=1), dict(self.reuse, used_for_key_steps="true"),
                    dict(self.reuse, independence="同一任务"), dict(self.reuse, evidence_ref=[]),
                    dict(self.reuse, evidence_ref="无"), dict(self.approval, purpose="接受成品"),
                    dict(self.approval, decision_ref="N/A"), dict(self.approval, decision_ref="{{决定}}"), dict(self.approval, accepted=True),
                    dict(self.approval, version=1.0), self.reuse | self.approval, {}, [], None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.proof.write_text(json.dumps(bad), encoding="utf-8")
                self.check()

    def test_reject_duplicate_or_malformed_proof_without_disclosing_input(self):
        for bad in (b'{"PRIVATE_VALUE":', b'{"accepted":false,' + self.proof.read_bytes()[1:],
                    b'{"PRIVATE_VALUE":1,"PRIVATE_VALUE":2}', b"\xff"):
            self.proof.write_bytes(bad)
            with self.assertRaises(ValueError) as exc:
                self.check()
            self.assertNotIn("PRIVATE_VALUE", str(exc.exception))

    def test_unknown_yaml_key_is_private(self):
        text = self.skill.read_text(encoding="utf-8")
        for field in ("PRIVATE_NAME: #x", "PRIVATE_NAME: "):
            self.skill.write_text(text.replace("name: demo", "name: demo\n" + field), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "YAML L3") as exc:
                self.check()
            self.assertNotIn("PRIVATE_NAME", str(exc.exception))

    def test_only_registered_matching_candidate(self):
        for bad in ("", self.table.replace("| 候选 |", "| 生效 |"),
                    self.table.replace("| 验证 |", "| 漂移 |"), self.table.replace("1.0", "2.0")):
            self.index.write_text(bad, encoding="utf-8")
            with self.assertRaises(ValueError):
                self.check()
        self.index.write_text(self.table, encoding="utf-8")
        self.skill.rename(self.package / "旧.md")
        with self.assertRaises(ValueError):
            self.check()

    def test_same_name_collision_including_built_in(self):
        for path in ("领域/软件/技能/demo", "库/生效/demo", "库/停用/demo"):
            package = self.root / path
            package.mkdir(parents=True)
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "同名"):
                self.check()
            package.rmdir()

    def test_reject_traversal_and_linked_inputs(self):
        with self.assertRaises(ValueError):
            check_promotion(self.base, "../demo", self.proof)
        for target in (self.proof, self.index, self.skill, self.package):
            saved = target.rename(target.with_suffix(".saved"))
            target.symlink_to(saved, target_is_directory=saved.is_dir())
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.check()
            target.unlink()
            saved.rename(target)
