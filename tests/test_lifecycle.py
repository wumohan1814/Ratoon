"""两个模拟项目共用一个临时库，所有修改均经过 CLI 参数解析。"""

import argparse
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools import ROOT, block, lifecycle
from ratoon_tools.packages import fingerprint
from ratoon_tools.skills import check_library, check_promotion, registry


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "库"
        self.index = self.base / "索引.md"
        self.parser = argparse.ArgumentParser()
        lifecycle.arguments(self.parser)
        shutil.copytree(ROOT / "模板/技能库", self.root / "模板/技能库")
        shutil.copyfile(ROOT / "00_协议.md", self.root / "00_协议.md")
        self.source = self.package("demo", "表格列校验", b"old")
        self.candidate = self.base / "候选/demo"
        self.active = self.base / "生效/demo"
        self.add = ["add", "demo", self.source, "--source", "甲/002", "--domain", "软件",
                    "--version", "1.0", "--project", "甲"]
        self.record = ["record", "demo", "--version", "1.0", "--project", "乙", "--note", "乙/009 通过，空行未验"]
        self.proof = self.root / "依据.json"
        self.promote = ["promote", "demo", self.proof]
        self.update = ["update", "demo", self.source, "--version", "1.1", "--note", "拒绝空列，待复测"]
        self.approval = dict(name="demo", version="1.0", purpose="认可方法作默认", decision_ref="决定-7")
        self.decision = ["--decision", "决定-9"]

    def package(self, name, description, data):
        path = self.root / "提案" / name
        path.mkdir(parents=True, exist_ok=True)
        (path / "数据.bin").write_bytes(data)
        feedback = block(ROOT / "04-领域与技能库.md", "## 使用后反馈")
        (path / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n"
                                      f"## 何时使用\n表格\n## 不适用\n图像\n## 步骤\n读取\n"
                                      f"## 验证\n对比\n## 边界与依赖\n本地\n{feedback}", encoding="utf-8")
        return path

    def call(self, args):
        return lifecycle.change(self.root, self.parser.parse_args(list(map(str, args))))

    def preview(self, args):
        return self.call(args).splitlines()[-1].split()

    def write(self, args):
        decision = self.decision if args[0] in ("update", "disable", "restore") else []
        result = self.call(args + self.preview(args) + decision)
        check_library(self.base)
        return result.partition("\n备份 ")[2]

    def row(self, name="demo"):
        return registry(self.index.read_text(encoding="utf-8"))[name]

    def test_first_use_and_preview_never_create_a_library(self):
        self.assertEqual(self.preview(self.add)[0], "--write")
        with self.assertRaisesRegex(ValueError, "失效"):
            self.call(self.add + ["--write", "wrong"])
        self.assertFalse(self.base.exists())
        self.write(self.add)
        self.assertEqual(self.row()["状态"], "候选")
        self.assertEqual(self.row()["用途与触发"], "表格列校验")
        self.assertEqual(fingerprint(self.source), fingerprint(self.candidate))
        with self.assertRaisesRegex(ValueError, "同名"):
            self.call(self.add)

    def test_reuse_cannot_be_its_own_source_even_when_declared_independent(self):
        self.write(self.add)
        before = fingerprint(self.base)
        reuse = dict(name="demo", version="1.0", independence="独立", accepted=True, used_for_key_steps=True)
        for ref in ("甲/002", " 甲 / 002 #验收", "甲/002/验收", "甲/002/凭.md", "甲/００２", "甲\\002",
                    "./甲//002", "甲/旧/../002", "#无任务", "无#凭", "甲/", "甲/待填", "/甲/002",
                    "甲/002/留痕与凭", "甲/002/某次重跑", "甲", "C:/甲/002", "甲/002.md",
                    "甲/002-新标题.md", "甲/40_节/完成/002-修复.md#证据"):
            with self.subTest(ref=ref):
                self.proof.write_text(json.dumps(dict(reuse, evidence_ref=ref)))
                with self.assertRaisesRegex(ValueError, "转正依据"):
                    check_promotion(self.base, "demo", self.proof)
                with self.assertRaisesRegex(ValueError, "转正依据"):
                    self.call(self.promote)
                self.assertEqual(fingerprint(self.base), before)
        self.proof.write_text(json.dumps(dict(reuse, evidence_ref="甲/003#凭")))
        self.assertIn("符合转正条件", check_promotion(self.base, "demo", self.proof))
        self.write(self.promote)
        self.assertEqual(self.row()["状态"], "生效")

    def test_promotion_rechecks_proof_and_preserves_ref_after_use(self):
        self.write(self.add)
        self.proof.write_text(json.dumps(self.approval))
        old = self.preview(self.promote)
        self.proof.write_text(json.dumps(dict(self.approval, decision_ref="决定-8")))
        with self.assertRaisesRegex(ValueError, "失效"):
            self.call(self.promote + old)
        for change in [dict(version="1.1"), dict(purpose="接受成品"), dict(purpose="同意修订")]:
            self.proof.write_text(json.dumps(dict(self.approval, **change)))
            with self.assertRaisesRegex(ValueError, "转正依据"):
                self.call(self.promote)
        self.assertTrue(self.candidate.exists())
        self.proof.write_text(json.dumps(self.approval))
        self.write(self.promote)
        self.assertFalse(self.candidate.exists())
        self.write(self.record)
        self.write(self.record)
        self.assertEqual(self.row()["用过的项目"], "甲、乙")
        self.assertIn("用户认可 决定-7", self.row()["来源"])
        self.assertIn("甲/002", self.row()["来源"])

    def test_update_with_approval_backup_and_restore_retains_projects(self):
        self.write(self.add)
        before = fingerprint(self.candidate)
        self.package("demo", "校验表头与空列", b"\x00new")
        for invalid in ("1.0.0", "v0.99", "other"):
            with self.assertRaises(ValueError):
                self.call(self.update[:4] + [invalid] + self.update[5:])
        token = self.preview(self.update)
        for ref in [[], ["--decision", "待补"]]:
            with self.assertRaisesRegex(ValueError, "决定"):
                self.call(self.update + token + ref)
        self.assertEqual(fingerprint(self.candidate), before)
        archive = self.write(self.update + ["--dependencies", "表工具"])
        self.assertEqual(self.row()["状态"], "候选")
        self.assertEqual(self.row()["版本"], "1.1")
        self.assertEqual(self.row()["依赖"], "表工具")
        self.assertEqual(self.row()["用途与触发"], "校验表头与空列")
        self.assertEqual(fingerprint(self.candidate), fingerprint(self.source))
        self.proof.write_text(json.dumps(self.approval))
        with self.assertRaisesRegex(ValueError, "转正依据"):
            self.call(self.promote)
        with self.assertRaisesRegex(ValueError, "实际版本"):
            self.call(self.record)
        self.write(self.record[:3] + ["1.1"] + self.record[4:])
        new = self.write(["restore", "demo", archive, "--note", "恢复表格旧规则"])
        self.assertEqual(fingerprint(self.candidate), before)
        self.assertEqual(self.row()["用过的项目"], "甲、乙")
        self.assertEqual(self.row()["版本"], "1.0")
        self.assertEqual(self.row()["依赖"], "无")
        self.assertIn("恢复表格旧规则", self.row()["最近变更"])
        self.assertEqual(fingerprint(self.base / "历史/demo" / new / "demo"), fingerprint(self.source))

    def test_after_rollback_a_different_revision_cannot_reuse_old_proof(self):
        self.write(self.add)
        archive = self.write(self.update)
        self.write(["restore", "demo", archive, "--note", "原样本失败"])
        self.package("demo", "另一种改法", b"new")
        for version in ["1.1", "v1.1.0"]:
            with self.assertRaisesRegex(ValueError, "历史版本"):
                self.call(self.update[:4] + [version] + self.update[5:])
        self.write(self.update[:4] + ["1.2"] + self.update[5:])
        self.assertEqual(self.row()["版本"], "1.2")

    def test_incomplete_package_never_enters_library(self):
        doc = self.source / "SKILL.md"
        doc.write_text(doc.read_text(encoding="utf-8").replace("## 验证", "## 其他"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "章节"):
            self.call(self.add)
        self.assertFalse(self.base.exists())

    def test_disable_does_not_delete_and_restore_needs_user(self):
        self.write(self.add)
        self.proof.write_text(json.dumps(self.approval))
        self.write(self.promote)
        self.package("demo", "v2", b"new")
        self.write(self.update)
        self.assertTrue(self.active.exists())
        disable = ["disable", "demo", "--note", "已替代"]
        with self.assertRaisesRegex(ValueError, "决定"):
            self.call(disable + self.preview(disable))
        archive = self.write(disable)
        self.assertTrue((self.base / "停用/demo").exists())
        self.assertFalse(self.active.exists())
        restore = ["restore", "demo", archive, "--note", "重新使用"]
        with self.assertRaisesRegex(ValueError, "决定"):
            self.call(restore + self.preview(restore))
        self.write(restore)
        self.assertTrue(self.active.exists())
        self.assertEqual(self.row()["版本"], "1.1")

    def test_two_projects_merge_other_rows_but_reject_stale_entry(self):
        self.write(self.add)
        token = self.preview(self.record)
        other = self.package("other", "另一条", b"data")
        self.write(["add", "other", other] + self.add[3:])
        self.call(self.record + token)
        self.assertEqual(self.row("other")["用途与触发"], "另一条")
        self.assertEqual(self.row()["最近变更"], self.record[-1])
        with self.assertRaisesRegex(ValueError, "失效"):
            self.call(self.record + token)
        self.assertEqual(self.row()["用过的项目"], "甲、乙")

    def test_lock_and_changed_package_fail_closed(self):
        self.write(self.add)
        token = self.preview(self.update)
        (self.base / ".ratoon.lock").mkdir()
        with self.assertRaisesRegex(ValueError, "已锁定"):
            self.call(self.update + token + self.decision)
        (self.base / ".ratoon.lock").rmdir()
        for path in (self.source, self.candidate):
            token = self.preview(self.update)
            (path / "数据.bin").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "失效"):
                self.call(self.update + token + self.decision)
        self.assertFalse((self.base / "历史").exists())

    def test_rollback_if_publish_fails_and_preserve_concurrent_edits(self):
        self.write(self.add)
        before = fingerprint(self.candidate)
        self.package("demo", "修改", b"new")
        changed = self.index.read_bytes() + b"\n<!-- edit -->\n"
        publish = lifecycle.publish

        def drift(*args):
            self.index.write_bytes(changed)
            publish(*args)

        with patch.object(lifecycle, "publish", drift), self.assertRaisesRegex(ValueError, "其他写入"):
            self.write(self.update)
        self.assertEqual(fingerprint(self.candidate), before)
        self.assertEqual(self.index.read_bytes(), changed)
        self.assertFalse((self.base / ".ratoon.lock").exists())
        self.assertEqual(len(list((self.base / "历史/demo").iterdir())), 1)

    def test_invalid_history_ref_links_and_corruption_cannot_restore(self):
        self.write(self.add)
        archive = self.write(["backup", "demo"])
        source = self.base / "历史/demo" / archive
        before = fingerprint(self.candidate)
        for bad in ("../demo/" + archive, "/", "..", "bad"):
            with self.assertRaisesRegex(ValueError, "备份编号"):
                self.call(["restore", "demo", bad, "--note", "测试"])
        restore = ["restore", "demo", archive, "--note", "测试"]
        (source / "demo/数据.bin").write_bytes(b"tamper")
        with self.assertRaisesRegex(ValueError, "备份包"):
            self.call(restore)
        (source / "entry.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "备份登记"):
            self.call(restore)
        self.assertEqual(fingerprint(self.candidate), before)
        (self.base / "停用").symlink_to(self.root)
        with self.assertRaisesRegex(ValueError, "符号链接"):
            self.call(["disable", "demo", "--note", "停用"])

    def test_builtin_override_and_undo_never_modify_distribution(self):
        builtin = self.root / "领域/测试/技能/demo"
        shutil.copytree(self.source, builtin)
        before = fingerprint(builtin)
        with self.assertRaisesRegex(ValueError, "同名"):
            self.call(self.add)
        version = lifecycle._builtin(self.root, "demo").row["版本"]
        self.package("demo", "本机版", b"local")
        archive = self.write(self.update[:4] + ["99.0"] + self.update[5:])
        self.assertTrue(self.active.exists())
        self.assertEqual(self.row()["覆盖/替代"], "覆盖：领域/测试/技能/demo@" + version)
        table = self.index.read_text(encoding="utf-8")
        table = table.replace("| 名称 |", "| 备注 | 名称 |", 1).replace("|---|", "|---|---|", 1)
        self.index.write_text(table.replace("| demo |", "| 自选备注 | demo |"), encoding="utf-8")
        undo = ["restore", "demo", archive, "--note", "撤销个人覆盖"]
        current = self.write(undo)
        self.assertFalse(self.active.exists())
        self.assertEqual(registry(self.index.read_text(encoding="utf-8")), {})
        self.write(["restore", "demo", current, "--note", "恢复个人覆盖"])
        self.assertEqual(self.row()["备注"], "自选备注")
        saved = json.loads((self.base / "历史/demo" / current / "entry.json").read_bytes())
        self.assertIn("撤销个人覆盖", saved["reason"])
        self.assertIn("决定-9", saved["reason"])
        self.assertEqual(fingerprint(self.active), fingerprint(self.source))
        self.assertEqual(fingerprint(builtin), before)
        (builtin / "数据.bin").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "来源"):
            self.call(undo)

    def test_interrupted_swap_retains_other_editors_work(self):
        self.write(self.add)
        original = fingerprint(self.candidate)
        self.package("demo", "修改", b"new")

        def interrupt(*args):
            (self.candidate / "新文件").write_bytes(b"concurrent")
            raise OSError("写入中断")

        with patch.object(lifecycle, "publish", interrupt), self.assertRaisesRegex(ValueError, "写入中断.*change-"):
            self.write(self.update)
        self.assertEqual(fingerprint(self.candidate), original)
        retained, = self.base.glob(".change-*/incoming/新文件")
        self.assertEqual(retained.read_bytes(), b"concurrent")
        self.assertEqual(self.row()["版本"], "1.0")

    def test_publish_is_verified_and_backup_failure_does_not_move_original(self):
        self.write(self.add)
        original = fingerprint(self.candidate)
        before = self.index.read_bytes()
        with patch.object(lifecycle, "_save", side_effect=OSError("磁盘不可用")), self.assertRaisesRegex(
                ValueError, "磁盘不可用"):
            self.write(self.update)
        self.assertEqual(fingerprint(self.candidate), original)
        self.assertEqual(self.index.read_bytes(), before)
        with patch.object(lifecycle, "publish"), self.assertRaisesRegex(ValueError, "发布后索引"):
            self.write(self.update)
        self.assertEqual(fingerprint(self.candidate), original)
        self.assertEqual(self.index.read_bytes(), before)

    def test_shared_lock_rechecks_after_waiting(self):
        self.write(self.add)
        old = self.preview(self.update)
        lock = lifecycle.lock

        def concurrent_lock(base):
            with patch.object(lifecycle, "lock", lock):
                self.write(self.record)
            return lock(base)

        with patch.object(lifecycle, "lock", concurrent_lock), self.assertRaisesRegex(ValueError, "失效"):
            self.call(self.update + old + self.decision)
        self.assertEqual(self.row()["用过的项目"], "甲、乙")
        self.assertEqual(self.row()["版本"], "1.0")
