"""Ratoon Index tests use a temporary workspace, protocol copy and library."""
import http.client
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urljoin

from ratoon_index.__main__ import Workspace, build_server
from ratoon_index.catalog import BINDING, LOG, log_tail
from ratoon_tools import ROOT
from ratoon_tools.logs import archive_path, log_entry
from ratoon_tools.project import check_project
from ratoon_tools.sections import draft


class IndexTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.install = self.base/"protocol"
        self.work = self.base/"work"
        self.project = self.work/"示例 项目"
        self.config = self.base/"settings.json"
        self.install.mkdir()
        self.work.mkdir()
        for file in ("00_协议.md", "03-根与模板.md"):
            shutil.copy(ROOT/file, self.install/file)
        self.app = Workspace(self.config)
        self.save([self.work])

    def save(self, paths, allowed=()):
        return self.app.handle("save", dict(root=str(self.install), roots=list(map(str, paths)),
                                             external=list(map(str, allowed))))

    def preview(self, project=None, mode="new", log=None):
        return self.app.handle("preview", dict(mode=mode, path=str(project or self.project),
                                                description="小型测试项目", log=str(log) if log else ""))

    def apply(self, preview):
        return self.app.handle("apply", {"token": preview["token"]})

    def test_preview_no_disk_then_create_and_reload(self):
        self.save([])
        draft_plan = self.preview()
        self.assertFalse(self.project.exists())
        self.assertEqual(self.app.refresh()["projects"], [])
        self.apply(draft_plan)
        state = Workspace(self.config).refresh()
        self.assertEqual([p["name"] for p in state["projects"]], [self.project.name])
        self.assertEqual(state["projects"][0]["status"], "待完善")
        self.assertEqual(state["projects"][0]["description"], "小型测试项目")
        self.assertEqual((self.project/LOG).read_bytes(), b"")
        self.assertIn("小型测试项目", (self.project/"00_根/入口.md").read_text())
        self.assertNotIn(str(self.base), (self.project/"AGENTS.md").read_text())
        self.assertEqual((self.project/BINDING).read_text().splitlines(),
                         ["ratoon="+str(self.install), "log="+str(self.project/LOG)])
        check_project(self.project, root=self.install)
        with self.assertRaises(ValueError):
            self.apply(draft_plan)
        with self.assertRaises(ValueError):
            self.preview()

    def test_existing_git_project_preserves_files_and_ignores_private_paths(self):
        self.project.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        (self.project/".gitignore").write_bytes(b"*.tmp\r\n")
        (self.project/"AGENTS.md").write_bytes(b"Existing instructions")
        custom = self.project/"Log [2026].jsonl"
        self.apply(self.preview(log=custom))
        self.assertTrue((self.project/".gitignore").read_bytes().startswith(b"*.tmp\r\n"))
        self.assertTrue((self.project/"AGENTS.md").read_bytes().startswith(b"Existing instructions\n"))
        self.assertIn("Git 忽略", check_project(self.project, root=self.install))
        for file in (BINDING,custom.name,archive_path(custom).name):
            subprocess.run(["git","check-ignore","-q",file], cwd=self.project, check=True)

    def test_tracked_log_and_existing_skeleton_block_setup(self):
        self.project.mkdir()
        subprocess.run(["git","init","-q"],cwd=self.project,check=True)
        file=self.project/"known.jsonl"
        file.write_text("preserve")
        subprocess.run(["git","add","-f",file.name],cwd=self.project,check=True)
        with self.assertRaisesRegex(ValueError,"Git"):
            self.preview(log=file)
        (self.project/"00_根").mkdir()
        with self.assertRaisesRegex(ValueError,"00_根"):
            self.preview()
        self.assertEqual(file.read_text(),"preserve")
        self.assertFalse((self.project/".gitignore").exists())

    def test_rollback_on_failure_keeps_existing_documents(self):
        self.project.mkdir()
        (self.project/"AGENTS.md").write_bytes(b"original")
        (self.project/".gitignore").write_bytes(b"original-ignore")
        preview=self.preview()
        with patch("ratoon_index.changes.store",side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError,"disk full"):
                self.apply(preview)
        self.assertEqual({f.name:f.read_bytes() for f in self.project.iterdir()},
                         {"AGENTS.md":b"original",".gitignore":b"original-ignore"})

    def test_stale_preview_cannot_overwrite_an_edit(self):
        self.project.mkdir()
        instructions = self.project/"AGENTS.md"
        instructions.write_text("one")
        preview = self.preview()
        instructions.write_text("two")
        with self.assertRaisesRegex(ValueError,"文件已变化"):
            self.apply(preview)
        self.assertEqual(instructions.read_text(),"two")
        self.assertFalse((self.project/BINDING).exists())

    def test_renamed_project_review_and_repair(self):
        self.apply(self.preview())
        log_entry(self.project/LOG, "local/editor", "一条示例", project=self.project.name, write=True)
        original = (self.project/LOG).read_bytes()
        moved = self.project.rename(self.work/"renamed")
        state = self.app.refresh()
        self.assertEqual(state["projects"][0]["status"],"绑定异常")
        self.assertTrue(state["projects"][0]["suggestLocal"])
        preview = self.preview(moved,"repair")
        self.assertIn(str(self.project), preview["previous"]["log"])
        self.assertTrue(preview["existingLog"])
        self.apply(preview)
        self.assertEqual((moved/LOG).read_bytes(),original)
        check_project(moved,root=self.install)
        self.assertEqual(self.app.refresh()["logs"][0]["rows"][0]["summary"],"一条示例")

    def test_discovery_scope_dedup_and_foreign_binding(self):
        self.apply(self.preview())
        outside = self.base/"other"
        shutil.copytree(self.project, outside)
        (self.work/"alias").symlink_to(outside, target_is_directory=True)
        for name in (".hidden","_backup","node_modules"):
            shutil.copytree(self.project,self.work/name)
        other = self.work/"other"
        other.mkdir()
        (other/BINDING).write_text(f"ratoon={self.base}\nlog={outside/LOG}\n")
        (other/"AGENTS.md").write_text("other")
        before={f:f.read_bytes() for f in self.work.rglob("*") if f.is_file()}
        state=self.save([self.work,self.project,self.work])
        self.assertEqual(len(state["projects"]),2)
        self.assertEqual(state["projects"][1]["status"],"其他绑定")
        self.assertEqual(len(state["logs"]),1)
        self.assertEqual(before,{f:f.read_bytes() for f in self.work.rglob("*") if f.is_file()})
        self.assertEqual(self.save([])["projects"],[])

    def test_external_shared_log_explicit_consent_and_bad_record(self):
        log = self.base/"common.jsonl"
        log.write_text("invalid\n")
        log_entry(log, "local/editor", "已归档", project="two", section="001", skills=["制表"], write=True)
        for project in (self.project,self.work/"two"):
            self.apply(self.preview(project,log=log))
        with patch("ratoon_index.catalog.log_tail",side_effect=AssertionError):
            state=self.app.refresh()
        self.assertEqual(state["logs"][0]["rows"],[])
        logs=self.save([self.work],[log])["logs"]
        self.assertEqual(len(logs),1)
        self.assertEqual(len(logs[0]["projects"]),2)
        self.assertEqual(len(logs[0]["rows"]),1)
        row, = logs[0]["rows"]
        self.assertEqual((row["owner"],row["section"],row["skills"]),(str(self.work/"two"),"001",["制表"]))
        self.assertIn("1 行格式异常",logs[0]["notice"])
        self.assertEqual(log.read_text().count("\n"),2)

    def test_log_ownership_is_not_guessed_and_archive_requires_its_own_permission(self):
        shared = self.base/"Log.jsonl"
        old = b'{"time":"2026-12-30T13:00:00Z","agent":"a/b","summary":"two"}\n'
        shared.write_bytes(old)
        archive = archive_path(shared)
        archive.write_bytes(old)
        for parent in (self.work/"left",self.work/"right"):
            parent.mkdir()
            self.apply(self.preview(parent/"two",log=shared))
        log_entry(shared,"a/b","同名",project="two",write=True)
        log_entry(shared,"a/b","其他项目",project="outside",write=True)
        logs = self.save([self.work],[shared])["logs"]
        self.assertEqual(len(logs),1)
        self.assertEqual([r["owner"] for r in logs[0]["rows"]],[None,None,None])
        logs = self.save([self.work],[shared,archive])["logs"]
        self.assertTrue(logs[1]["archive"])
        self.assertEqual(len(logs[1]["rows"]),1)
        with self.assertRaises(ValueError):
            self.preview(log=archive)

    def test_tail_limited(self):
        file=self.base/"long.jsonl"
        file.touch()
        record=log_entry(file,"test/editor","示例"*35,project="示例",skills=["测"*150])
        file.write_bytes(((record+"\n")*600).encode())
        rows,bad=log_tail(file)
        self.assertEqual((len(rows),bad),(200,0))

    def test_two_paths_to_shared_log_are_not_counted_twice(self):
        shared = self.base/"shared.jsonl"
        shared.touch()
        log_entry(shared, "test/lead", "共用记录", project="beta", write=True)
        for name in ("alpha", "beta"):
            self.apply(self.preview(self.work/name, log=shared))
        binding = self.work/"beta"/BINDING
        binding.write_text(f"ratoon={self.install}\nlog={self.work}/../shared.jsonl\n")
        state = self.save([self.work], [shared])
        self.assertEqual(len(state["logs"]), 1)
        self.assertEqual(len(state["logs"][0]["projects"]), 2)
        self.assertEqual(len(state["logs"][0]["rows"]), 1)

    def test_sections_and_partial_errors(self):
        self.apply(self.preview())
        todo=self.project/"40_节/待办"
        (todo/"001-打样.md").write_text(draft(1,"打样","样张").replace("状态：待办","状态：等拍板")
                                       .replace("交付状态：未形成","交付状态：成品待验"))
        (todo/"002-损坏.md").write_text("broken")
        (self.project/"40_节/完成/003-旧节.md").write_text("# 节 003 · 旧节\n状态：完成\n")
        state=self.app.refresh()["projects"][0]
        self.assertEqual([t["status"] for t in state["tasks"]],["等拍板","完成"])
        self.assertEqual(state["tasks"][0]["delivery"],"成品待验")
        self.assertTrue(any("002" in error for error in state["issues"]))

    def test_skill_sources_no_script_execution(self):
        index = self.install/"库/索引.md"
        index.parent.mkdir()
        head=(ROOT/"模板/技能库/索引.md").read_text().partition("## 非 Skill 资产")[0]
        index.write_text(head+"| demo | 候选 | 活动 | 0.1 | 示例 | 软件 | 无 | 甲、乙 | 无 | 首次登记 |\n")
        builtin=self.install/"领域/软件/技能/example"
        builtin.mkdir(parents=True)
        (builtin/"SKILL.md").write_text("---\nname: example\ndescription: 示例\n---\n")
        (self.install/"ratoon.py").write_text("raise RuntimeError()")
        skills=self.app.refresh()["skills"]
        self.assertEqual([s["状态"] for s in skills],["候选","内置"])
        self.assertEqual(skills[0]["用过的项目"],"甲、乙")

    def test_symlink_targets_and_unseen_repair_rejected(self):
        self.project.mkdir()
        target=self.base/"stored"
        target.write_text("do not touch")
        (self.project/".gitignore").symlink_to(target)
        with self.assertRaises(ValueError):
            self.preview()
        self.assertEqual(target.read_text(),"do not touch")
        with self.assertRaises(ValueError):
            self.preview(self.base,"repair")

    def test_direct_html_has_launch_instructions_and_local_assets(self):
        page = ROOT / "ratoon_index/index.html"
        html = page.read_text(encoding="utf-8")
        self.assertIn("Ratoon Index.command", html)
        self.assertNotIn("正在读取本机设置", html)
        for asset in ("app.js", "style.css"):
            ref, = re.findall(r'(?:src|href)="([^"]*' + re.escape(asset) + ')"', html)
            self.assertEqual(urljoin(page.as_uri(), ref), page.with_name(asset).as_uri())
            for route in ("/", "/index.html"):
                self.assertEqual(urljoin(route, ref), "/" + asset)

    def test_http_only_loopback_origin_and_token_can_read_api(self):
        with build_server(self.config) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            def request(path,method="POST",**changes):
                headers={"Origin":"http://"+server.host,"Content-Type":"application/json",
                         "X-Ratoon-Token":server.token,**changes}
                conn=http.client.HTTPConnection(server.host,timeout=3)
                try:
                    conn.request(method,path,body=b"{}",headers=headers)
                    resp=conn.getresponse()
                    return resp.status,resp.read()
                finally:
                    conn.close()
            try:
                self.assertEqual(server.server_address[0],"127.0.0.1")
                self.assertEqual(request("/api/state",Origin="https://example.org")[0],403)
                self.assertEqual(request("/api/state",Host="example.org")[0],403)
                self.assertEqual(request("/api/state",**{"X-Ratoon-Token":""})[0],403)
                self.assertEqual(request("/../00_test.md","GET")[0],404)
                self.assertNotIn(server.token.encode(),request("/","GET")[1])
                for asset in ("/index.html", "/app.js", "/style.css"):
                    self.assertEqual(request(asset, "GET"), (200, (ROOT/"ratoon_index"/asset[1:]).read_bytes()))
                self.assertEqual(request("/api/state")[0],200)
                self.assertEqual(request("/api/apply")[0],400)
            finally:
                server.shutdown()
                worker.join(timeout=3)
