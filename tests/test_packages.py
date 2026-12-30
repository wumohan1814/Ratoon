import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ratoon_tools.packages import copy_package, fingerprint


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "源"
        self.dest = self.root / "副本"
        self.src.mkdir()
        self.file = self.src / ".隐藏"
        self.file.write_bytes(b"\x00\xff")

    def test_copy_all_bytes_directories_and_permissions(self):
        folder = self.src / "资源"
        (folder / "空目录").mkdir(parents=True)
        data = bytes(range(256)) * 10000
        (folder / "原始.bin").write_bytes(data)
        script = self.src / "run.py"
        marker = self.root / "已运行"
        script.write_text(f"#!/usr/bin/env python3\nopen({str(marker)!r}, 'w').close()\n", encoding="utf-8")
        script.chmod(0o751)
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)
        before = fingerprint(self.src)
        self.assertRegex(before, r"^[a-f0-9]{64}$")
        self.assertEqual(copy_package(self.src, self.dest), before)
        self.addCleanup((self.dest / "资源").chmod, 0o755)
        self.assertEqual(fingerprint(self.dest), before)
        self.assertFalse(marker.exists())
        self.assertEqual((self.dest / ".隐藏").read_bytes(), b"\x00\xff")
        self.assertEqual((self.dest / "资源/原始.bin").read_bytes(), data)
        self.assertTrue((self.dest / "资源/空目录").is_dir())
        self.assertEqual(stat.S_IMODE((self.dest / "资源").stat().st_mode), 0o555)
        self.assertEqual(stat.S_IMODE((self.dest / "run.py").stat().st_mode), 0o751)

    def test_identity_ignores_order_root_name_and_time(self):
        (self.src / "空").mkdir()
        self.dest.mkdir()
        (self.dest / "空").mkdir()
        other = self.dest / self.file.name
        other.write_bytes(self.file.read_bytes())
        os.utime(other, (1, 1))
        expected = fingerprint(self.src)
        self.assertEqual(fingerprint(self.dest), expected)
        for directory in (self.dest, self.dest / "空"):
            permissions = stat.S_IMODE(directory.stat().st_mode)
            directory.chmod(permissions ^ stat.S_IXGRP)
            self.assertNotEqual(fingerprint(self.dest), expected)
            directory.chmod(permissions)
        other.write_bytes(b"\x00\xfe")
        self.assertNotEqual(fingerprint(self.dest), expected)
        other.write_bytes(self.file.read_bytes())
        other.chmod(other.stat().st_mode ^ stat.S_IXUSR)
        self.assertNotEqual(fingerprint(self.dest), expected)
        other.chmod(self.file.stat().st_mode)
        (self.dest / "空").rmdir()
        self.assertNotEqual(fingerprint(self.dest), expected)
        (self.dest / "空").mkdir()
        other.rename(self.dest / "空" / other.name)
        self.assertNotEqual(fingerprint(self.dest), expected)

    def assert_invalid(self, src):
        with self.assertRaises(ValueError):
            fingerprint(src)
        with self.assertRaises(ValueError):
            copy_package(src, self.dest)
        self.assertFalse(self.dest.exists())

    def test_rejects_file_or_symlink_as_root_and_nested_links(self):
        self.assert_invalid(self.file)
        alias = self.root / "别名"
        alias.symlink_to(self.src, target_is_directory=True)
        self.assert_invalid(alias)
        nested = self.src / "子目录"
        nested.mkdir()
        for target in (self.file, self.src, self.root / "不存在"):
            with self.subTest(target=target):
                link = nested / "链接"
                link.symlink_to(target, target_is_directory=target.is_dir())
                self.assert_invalid(self.src)
                link.unlink()

    @unittest.skipUnless(hasattr(os, "mkfifo"), "需要命名管道")
    def test_rejects_fifo_before_open_or_copy(self):
        os.mkfifo(self.src / "管道")
        self.assert_invalid(self.src)

    def test_rejects_conflicts_and_nested_destinations_before_write(self):
        nested = self.src / "子目录"
        nested.mkdir()
        alias = self.root / "别名"
        alias.symlink_to(self.src, target_is_directory=True)
        self.dest.mkdir()
        dangling = self.root / "链接"
        dangling.symlink_to(self.root / "不存在")
        before = fingerprint(self.src)
        for dest in (self.src, self.file, self.dest, dangling, self.src / "副本",
                     nested / "副本", alias / "子目录/副本", self.root / "不存在/副本"):
            with self.subTest(dest=dest), self.assertRaises(ValueError):
                copy_package(self.src, dest)
        self.assertEqual(fingerprint(self.src), before)
        self.assertFalse(any(self.dest.iterdir()))
        self.assertTrue(dangling.is_symlink())
        self.assertFalse((self.root / "不存在").exists())

    def test_rechecks_both_source_and_copy(self):
        copy = shutil.copyfileobj
        for change_source in (True, False):
            def mutate(source, output, size):
                copy(source, output, size)
                if change_source:
                    self.file.write_bytes(b"changed")
                else:
                    output.write(b"changed")

            with self.subTest(change_source=change_source), patch("shutil.copyfileobj", mutate):
                with self.assertRaisesRegex(ValueError, "发生变化"):
                    copy_package(self.src, self.root / str(change_source))
