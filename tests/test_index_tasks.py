"""Real temporary project, independent of the configured Index or user projects."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_index.__main__ import Workspace
from ratoon_index.changes import publish
from ratoon_tools import ROOT
from ratoon_tools.inbox import inbox, queue
from ratoon_tools.sections import draft, index, check_section


class TaskActions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base/"Example"
        self.folder = self.project/"40_节"
        self.todo = self.folder/"待办"
        self.todo.mkdir(parents=True)
        (self.folder/"完成").mkdir()
        self.log = self.project/".ratoon-log.jsonl"
        self.log.touch()
        self.binding = self.project/".ratoon.local"
        self.binding.write_text(f"ratoon={ROOT}\nlog={self.log}\n")
        (self.project/"AGENTS.md").write_text("test")
        self.app = Workspace(self.base/"settings.json")
        self.app.handle("save",dict(root=str(ROOT),roots=[str(self.project)],external=[]))
        self.one = self.add(1)
        self.two = self.add(2)
        self.index = self.folder/"索引.md"
        index(self.project,write=True)

    def add(self,number):
        path = self.todo/f"{number:03d}-打样.md"
        body = draft(number,"打样","demo").replace("状态：待办","状态：等拍板").replace("交付状态：未形成","交付状态：成品待验")
        path.write_bytes(body.replace("\n","\r\n").encode("utf-8-sig"))
        return path

    def rows(self):
        return self.app.refresh()["projects"][0]["tasks"]

    def data(self, action, note="", count=1):
        return dict(project=str(self.project),items=[dict(number=t["number"],rev=t["rev"])
                    for t in self.rows()[:count]],action=action,note=note)

    def preview(self,*args):
        return self.app.handle("task-preview",self.data(*args))

    def apply(self,preview):
        return self.app.handle("task-apply",{"token":preview["token"]})

    def test_preview_accept_and_no_duplicate_reminders(self):
        original = self.one.read_bytes()
        self.assertIn("等拍板 0 项\n待验收 2 项",inbox(self.project))
        plan = self.preview("accept","我看过了",2)
        self.assertEqual(self.one.read_bytes(),original)
        self.assertEqual(self.apply(plan)["count"],2)
        self.assertEqual([r["queue"] for r in self.rows()],["待收尾","待收尾"])
        self.assertIn("待验收 0 项\n待收尾 2 项",inbox(self.project))
        self.assertIn("我看过了",inbox(self.project))
        self.assertIn("## 用户结论\n通过（",self.one.read_text())
        self.assertIn("### 此前记录",self.one.read_text())
        self.assertTrue(self.one.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\n",self.one.read_bytes().replace(b"\r\n",b""))
        self.assertEqual(self.log.read_bytes(),b"")
        index(self.project,check=True)
        with self.assertRaises(ValueError):
            self.apply(plan)
        with self.assertRaises(ValueError):
            self.preview("accept")
        self.apply(self.preview("changes","改按钮"))
        self.assertEqual(self.rows()[0]["queue"],"进行中")
        self.assertIn("改按钮",inbox(self.project))
        self.apply(self.preview("review","请检查按钮"))
        self.assertIn("请检查按钮",inbox(self.project))
        check_section(self.one,awaiting_review=True)

    def test_decision_needs_one_dated_choice(self):
        with self.assertRaises(ValueError):
            self.preview("decide","")
        with self.assertRaises(ValueError):
            self.preview("decide","B",2)
        with self.assertRaises(ValueError):
            self.preview("decide","B\n状态：完成")
        self.apply(self.preview("ask","选 A 或 B"))
        self.assertIn("等拍板 1 项",inbox(self.project))
        self.apply(self.preview("decide","选 A，保留原入口"))
        row = self.rows()[0]
        self.assertEqual((row["status"],row["queue"],row["prompt"]),("进行中","进行中",""))
        self.assertIn("选 A，保留原入口",row["feedback"])
        self.assertIn("选 A 或 B",self.one.read_text())
        self.assertNotIn("用户已验收",self.one.read_text())
        self.apply(self.preview("external","供方"))
        self.assertEqual(self.rows()[0]["queue"],"等外部")
        self.apply(self.preview("todo"))
        self.assertEqual(self.rows()[0]["queue"],"待办")

    def test_stale_review_and_cross_project_refused(self):
        stale = self.data("accept")
        self.one.write_bytes(self.one.read_bytes()+b"\n")
        with self.assertRaises(ValueError):
            self.app.handle("task-preview",stale)
        plan = self.preview("accept")
        self.one.write_bytes(self.one.read_bytes()+b"\n")
        with self.assertRaises(ValueError):
            self.apply(plan)
        self.assertNotIn("用户已验收",self.one.read_text())
        data = self.data("accept")
        data["project"] = str(self.base)
        with self.assertRaises(ValueError):
            self.app.handle("task-preview",data)
        data["project"] = str(self.project)
        self.binding.write_text(f"ratoon={self.base}\nlog={self.log}\n")
        with self.assertRaises(ValueError):
            self.app.handle("task-preview",data)

    def test_symlink_replacement_and_no_traversal(self):
        plan = self.preview("accept")
        old = self.one.rename(self.base/"other")
        self.one.symlink_to(old)
        with self.assertRaises(ValueError):
            self.apply(plan)
        self.assertNotIn("用户已验收",old.read_text())
        item = self.data("accept")
        item["items"][0]["number"] = "../../other"
        with self.assertRaises(ValueError):
            self.app.handle("task-preview",item)

    def test_failed_batch_restores_sections_and_preserves_handwritten_index(self):
        self.index.write_text("手写的索引")
        plan = self.preview("accept","",2)
        self.assertIn("保留原索引",plan["index"])
        old = [p.read_bytes() for p in (self.one,self.two)]
        def fail(path,before,after):
            if path == self.two:
                raise OSError("full")
            publish(path,before,after)
        with patch("ratoon_index.tasks.publish",side_effect=fail):
            with self.assertRaises(OSError):
                self.apply(plan)
        self.assertEqual(old,[p.read_bytes() for p in (self.one,self.two)])
        self.apply(self.preview("accept"))
        self.assertEqual(self.index.read_text(),"手写的索引")

    def test_legacy_review_and_conflict(self):
        self.assertEqual(queue("待用户验收",""),"待验收")
        self.assertEqual(queue("待办","部分实施，待验收"),"待验收")
        self.assertEqual(queue("完成","成品待验"),"记录冲突")
        self.assertEqual(queue("完成","用户已验收"),"完成")
        old = self.one.rename(self.folder/"完成"/self.one.name)
        old.write_text("# 节 001 · 打样\n状态：完成\n交付状态：成品待验\n\n## 用户结论\n未验收\n")
        row = self.rows()[-1]
        req = dict(project=str(self.project),number=row["number"],rev=row["rev"])
        self.assertEqual(self.app.handle("task-detail",req)["用户结论"],"未验收")
        plan = self.app.handle("task-preview",dict(project=str(self.project),items=[req],action="accept"))
        self.apply(plan)
        self.assertTrue(old.exists())
        self.assertIn("未验收",old.read_text())
        self.assertEqual(self.rows()[-1]["queue"],"待收尾")

    def test_completed_folder_checks_current_verdict_only(self):
        old = self.one.rename(self.folder/"完成"/self.one.name)
        header = "# 节 001 · 打样\n状态：完成\n交付状态：已交付（样品·12-01）\n"
        old.write_text(header+"\n## 用户结论\n已发出，尚未验收。\n")
        self.assertEqual(self.rows()[-1]["queue"],"记录冲突")
        old.write_text(header+"\n## 用户结论\n通过。\n### 此前记录\n未验收\n")
        self.assertEqual(self.rows()[-1]["queue"],"完成")

    def test_133_items_in_one_project(self):
        for number in range(3,134):
            self.add(number)
        plan = self.preview("accept","已逐项核对",133)
        self.assertEqual(self.apply(plan)["count"],133)
        self.assertIn("待收尾 133 项",inbox(self.project))
        index(self.project,check=True)
