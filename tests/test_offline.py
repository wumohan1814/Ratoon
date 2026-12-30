"""核心应能从无 Git、无评测、无第三方包的公开副本独立运行。"""

import ast
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = (
    "00_协议.md", "01-需求链与节.md", "02-证据与验收.md", "03-根与模板.md", "04-领域与技能库.md",
    "README.md", "README.en.md", "bootstrap.md", "LICENSE", ".gitignore",
    "阶段①_构思/README.md", "阶段①_构思/段一-定方向.md", "阶段③_收尾/README.md",
    "阶段③_收尾/交付前检查.md", "阶段③_收尾/交付与说明.md", "阶段③_收尾/项目复盘.md",
    "模板/技能库/索引.md", "模板/技能库/技能模板/SKILL.md", "领域/软件/README.md",
    "领域/软件/发布检查.md", "领域/软件/技能/github-release/SKILL.md",
)
PYTHON = (sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c")
OFFLINE = """
import runpy, sys
def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "os.system", "os.exec", "os.spawn",
                         "os.posix_spawn", "os.fork", "os.startfile")):
        raise AssertionError(event)
sys.addaudithook(guard)
sys.path.insert(0, ".")
runpy.run_path("ratoon.py", run_name="__main__")
"""


class OfflineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        tools = ROOT / "ratoon_tools"
        self.assertFalse(tools.is_symlink())
        modules = (p for p in tools.glob("*.py") if not p.name.startswith("99_"))
        for source in [ROOT / "ratoon.py", *modules, *(ROOT / name for name in PUBLIC)]:
            self.assertEqual(source.resolve(strict=True), source)
            target = self.base / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)

    def isolated(self, code, *args):
        result = subprocess.run([*PYTHON, code, *args], cwd=self.base, capture_output=True,
                                encoding="utf-8", timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def snapshot(self):
        return {p: p.read_bytes() if p.is_file() else None for p in self.base.rglob("*")}

    def test_public_copy_runs_without_evals(self):
        (self.base / "40_节").mkdir()
        before = self.snapshot()
        for args, expected in ((("check",), r"v\d+\.\d+"), (("guide",), r"01-需求链与节\.md"),
                               (("guide", "review"), "04 §4.3"), (("guide", "software"), "导航.md"),
                               (("new", ".", "离线预览", "--trigger", "示例"), "离线预览")):
            with self.subTest(command=args[0]):
                self.assertRegex(self.isolated(OFFLINE, *args), expected)
                self.assertEqual(self.snapshot(), before)

    def test_offline_skill_reused_for_inventory(self):
        name = "csv-id"
        package = self.base / name
        package.mkdir()
        template = (self.base / "模板/技能库/技能模板/SKILL.md").read_text(encoding="utf-8")
        text = (f"---\nname: {name}\ndescription: CSV 导入时保留编号前导零\n---\n"
                "## 何时使用\n导入编号\n## 不适用\n数量\n## 步骤\n将编号列按文本导入。\n"
                "## 验证\n核对 0007 未变成 7。\n## 边界与依赖\n须支持按列指定类型。\n"
                + template[template.index("## 使用后反馈"):])
        (package / "SKILL.md").write_text(text, encoding="utf-8")

        def apply(action, *args):
            cmd = ("skill", action, name, *args)
            before = self.snapshot()
            flag, token = self.isolated(OFFLINE, *cmd).splitlines()[-1].split()
            self.assertEqual(flag, "--write")
            self.assertEqual(self.snapshot(), before)
            self.isolated(OFFLINE, *cmd, flag, token)

        library = self.base / "库"
        apply("add", name, "--source", "会员/001", "--domain", "数据", "--project", "会员", "--version", "1.0")
        self.assertTrue((library / "候选" / name / "SKILL.md").is_file())
        note = "库存/002 导入后货号 0007 完整，未测批量导入"
        apply("record", "--project", "库存", "--version", "1.0", "--note", note)
        proof = dict(name=name, version="1.0", independence="独立", accepted=True,
                     used_for_key_steps=True, evidence_ref="库存/002")
        (self.base / "reuse.json").write_text(json.dumps(proof), encoding="utf-8")
        apply("promote", "reuse.json")
        self.assertIn("1 项登记", self.isolated(OFFLINE, "skills"))
        self.assertFalse((library / "候选" / name).exists())
        self.assertEqual((library / "生效" / name / "SKILL.md").read_text(encoding="utf-8"), text)
        index = (library / "索引.md").read_text(encoding="utf-8")
        self.assertIn("会员、库存", index)
        self.assertIn(note, index)

    def test_imports_and_processes_including_lazy_branches(self):
        modules = set()
        for path in self.base.rglob("*.py"):
            tree = ast.parse(path.read_bytes(), filename=path.name)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        modules.add(alias.name.partition(".")[0])
                        if alias.name in ("subprocess", "os"):
                            self.assertIsNone(alias.asname)
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    self.assertNotIn(node.module, ("subprocess", "os"))
                    modules.add(node.module.partition(".")[0])
                elif isinstance(node, ast.Call):
                    with self.subTest(file=path.name, line=node.lineno):
                        self.check_command(path.name, node)
        self.assertFalse(modules & {"evals", "socket", "http", "urllib", "webbrowser", "asyncio", "_thread",
                                    "threading", "concurrent", "multiprocessing", "importlib", "ctypes", "runpy"})
        # 3.9 尚无 sys.stdlib_module_names。隔离解释器只查顶层模块，不导入待检依赖。
        missing = self.isolated("import importlib.util, sys\n"
                                "for name in sys.argv[1:]:\n"
                                "    if importlib.util.find_spec(name) is None: print(name)",
                                *sorted(modules - {"ratoon_tools"}))
        self.assertEqual(missing, "")

    def check_command(self, file, node):
        call = ast.unparse(node.func)
        self.assertNotIn(call, ("__import__", "eval", "exec"))
        self.assertFalse(call.startswith(("os.system", "os.popen", "os.exec", "os.spawn",
                                          "os.posix_spawn", "os.fork", "os.startfile")))
        if call == "git":
            self.assertIn(tuple(map(ast.literal_eval, node.args)),
                          (("ls-files", "-z"), ("check-ignore", "-z", "--no-index", "--stdin")))
        if call.startswith("subprocess."):
            self.assertEqual(len(node.args), 1)
            self.assertTrue(all(kw.arg in {"input", "cwd", "env", "capture_output"} for kw in node.keywords))
            if (file, call) == ("checks.py", "subprocess.check_output"):
                argv = node.args[0].elts
                self.assertEqual([ast.literal_eval(arg) for arg in argv[:2]], ["git", "-C"])
                self.assertEqual(len(argv), 4)
                self.assertIsInstance(argv[3], ast.Starred)
                self.assertEqual(argv[3].value.id, "args")
            else:
                self.assertEqual((file, call), ("project.py", "subprocess.run"))
                self.assertEqual(ast.literal_eval(node.args[0]),
                                 ["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
                                  "check-ignore", "-v", "-z", "--stdin"])
