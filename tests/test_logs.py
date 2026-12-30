"""Bound v2 writes, mixed reads and non-destructive legacy cutover."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools import ROOT
from ratoon_tools.logs import MAX_LINE, archive_log, archive_path, check_log, log_entry, parse_log


class LogTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / "报告 甲"
        self.project.mkdir()
        self.log = self.base / "Log.jsonl"
        self.legacy = b'{"time":"2026-12-23T13:12:11Z","agent":"a/b","summary":"first"}\n'
        self.log.write_bytes(self.legacy)
        self.archive = self.base / "log-archive.jsonl"
        self.binding = self.project / ".ratoon.local"
        self.binding.write_text(f"ratoon={ROOT}\nlog={self.log}\n", encoding="utf-8")

    def cli(self, *args, ok=True):
        r = subprocess.run([sys.executable, "-B", str(ROOT/"ratoon.py"), *args],
                           cwd=self.project, capture_output=True, text=True)
        self.assertEqual(r.returncode == 0, ok, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout

    def test_bound_writes_and_mixed_read(self):
        args = ("log", ".", "--agent", "cli/lead", "--summary", "已校对",
                "--section", "012", "--skill", "审校", "--skill", "导出")
        preview = json.loads(self.cli(*args))
        self.assertEqual(preview["project"], self.project.name)
        self.assertEqual(preview["skills"], ["审校","导出"])
        self.assertEqual(preview["section"], "012")
        self.assertEqual(self.log.read_bytes(), self.legacy)
        self.cli(*args,"--write")
        self.assertIn("v2 1 行，旧版 1 行", check_log(self.log))
        before = self.log.read_bytes()
        self.assertTrue(before.startswith(self.legacy))
        self.assertNotIn(str(self.base).encode(), before)
        self.cli(*args,"--project","伪造","--write",ok=False)
        self.cli("log",self.log,"--agent","a/b","--summary","missing project","--write",ok=False)
        self.binding.write_text(f"ratoon={self.base}\nlog={self.log}\n")
        self.cli(*args,"--write",ok=False)
        self.assertEqual(self.log.read_bytes(),before)

    def test_field_checks_and_size(self):
        entry = json.loads(log_entry(self.log,"a/b","ok",project="月报"))
        def raw(obj):
            return (json.dumps(obj,ensure_ascii=False)+"\n").encode()
        for field, value in (("v",2.0),("v",3),("project","/user/file"),("project"," "),
                             ("section",1),("section","000"),("section","1"),("section","01a"),
                             ("skills","x"),("skills",["a","a"]),("skills",[{}]),("skills",["x\ny"]),
                             ("summary","x"*81),("summary",False),("time","2026-02-30T12:13:14Z")):
            with self.subTest(field=field,value=value), self.assertRaises(ValueError):
                parse_log(raw({**entry,field:value}))
        with self.assertRaises(ValueError):
            parse_log(raw(entry).replace(b'{"v":',b'{"v":2,"v":'))
        entry["project"] += "x"*(MAX_LINE-len(raw(entry)))
        self.assertEqual(len(raw(entry)),MAX_LINE)
        parse_log(raw(entry))
        entry["project"] += "x"
        with self.assertRaises(ValueError):
            parse_log(raw(entry))

    def test_cutover_preserves_every_byte_and_binding(self):
        original = self.legacy + self.legacy.replace(b"first", b"x"*650)
        self.log.write_bytes(original)
        self.log.chmod(0o600)
        before = self.binding.read_bytes()
        self.assertIn("2 行",self.cli("log-archive",self.log))
        self.assertFalse(self.archive.exists())
        self.assertEqual(self.log.read_bytes(),original)
        self.cli("log-archive",self.log,"--write")
        self.assertEqual(self.archive.read_bytes(),original)
        self.assertEqual(self.log.read_bytes(),b"")
        self.assertEqual(self.log.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.binding.read_bytes(),before)
        self.cli("log",".","--agent","a/b","--summary","新记录","--write")
        self.assertEqual(parse_log(self.log.read_bytes()).project,self.project.name)
        with self.assertRaises(ValueError):
            log_entry(self.archive,"a/b","test",project="bad",write=True)
        with self.assertRaises(ValueError):
            archive_log(self.log,write=True)
        self.assertEqual(self.archive.read_bytes(),original)
        self.assertEqual(archive_path(self.base/".ratoon-log.jsonl").name,".ratoon-log-archive.jsonl")

    def test_mixed_corrupt_and_empty_logs_are_not_rotated(self):
        for value in (b"", b"\xff", b"{}\n", self.legacy+b'{"v":2}\n'):
            self.log.write_bytes(value)
            with self.assertRaises(ValueError):
                archive_log(self.log,write=True)
            self.assertEqual(self.log.read_bytes(),value)
            self.assertFalse(self.archive.exists())

    def test_mixed_cutover_is_explicit_and_preserves_exact_lines(self):
        a = (log_entry(self.log,"a/b","校对",project="A")+"\n").encode()
        b = a.replace(b'"A"',b'"B"')
        old = self.legacy.replace(b"first",b"second")
        original = self.legacy + a + old + b
        self.log.write_bytes(original)
        with self.assertRaisesRegex(ValueError,"--keep-v2"):
            archive_log(self.log, write=True)
        self.assertIn("保留 2 行 v2",self.cli("log-archive",self.log,"--keep-v2"))
        self.assertEqual(self.log.read_bytes(),original)
        self.assertFalse(self.archive.exists())
        self.cli("log-archive",self.log,"--keep-v2","--write")
        self.assertEqual(self.archive.read_bytes(),self.legacy+old)
        self.assertEqual(self.log.read_bytes(),a+b)

    def test_concurrent_change_aborts_cutover(self):
        import os
        link = os.link
        def concurrent_write(*args):
            link(*args)
            with self.log.open("ab") as f:
                f.write(self.legacy)
        with patch("ratoon_tools.logs.os.link", side_effect=concurrent_write):
            with self.assertRaisesRegex(ValueError, "日志已变化"):
                archive_log(self.log, write=True)
        self.assertEqual(self.log.read_bytes(),self.legacy*2)
        self.assertFalse(self.archive.exists())

    def test_no_clobber_links_and_rollback(self):
        alias = self.base/"link.jsonl"
        alias.symlink_to(self.log)
        with self.assertRaises(ValueError):
            archive_log(alias,write=True)
        with patch("ratoon_tools.logs.os.replace",side_effect=OSError("failed")):
            with self.assertRaises(OSError):
                archive_log(self.log,write=True)
        self.assertFalse(self.archive.exists())
        self.archive.write_bytes(b"previous")
        with self.assertRaises(ValueError):
            archive_log(self.log,write=True)
        self.assertEqual(self.log.read_bytes(),self.legacy)
        self.assertEqual(self.archive.read_bytes(),b"previous")

    def test_git_protection(self):
        subprocess.run(["git","init","-q"],cwd=self.base,check=True)
        ignore = self.base/".gitignore"
        ignore.write_text("Log.jsonl\n")
        with self.assertRaises(ValueError):
            archive_log(self.log,write=True)
        self.assertFalse(self.archive.exists())
        ignore.write_text("Log.jsonl\nlog-archive.jsonl\n")
        archive_log(self.log,write=True)
        self.assertEqual(self.archive.read_bytes(),self.legacy)
