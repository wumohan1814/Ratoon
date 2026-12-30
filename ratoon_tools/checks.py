"""公开协议一致性与 03 §6 日志格式。默认检查不读个人库。"""

import re
import subprocess
from pathlib import Path

from . import ROOT, block, require
from .guide import GUIDES, guide
from .logs import parse_log
from .sections import NOTICE, draft
from .skills import cells, check_headings, registry, skill


def check_tracked(files: set[str]) -> None:
    def git(*args: str, data: bytes = b"") -> set[str]:
        raw = subprocess.check_output(["git", "-C", str(ROOT), *args], input=data)
        return set(raw.decode("utf-8").split("\0")) - {""}

    tracked = git("ls-files", "-z")
    missing = sorted(files - tracked)
    require(not missing, "尚未跟踪的分发文件\n" + "\n".join(missing))
    private = {".ratoon.local", ".ratoon-log.jsonl", ".ratoon-log-archive.jsonl", "log-archive.jsonl"}
    require(not any(p.startswith(("库/", "维护/", "_backup/", "99_版本记录.md", "99_改动清单_", "99_提案_"))
                    or Path(p).name in private for p in tracked), "Git 跟踪了本机文件")
    probes = {"库/索引.md", "维护/版本记录.md", "维护/改动清单/v1.4.md", "_backup/test.md",
              "99_改动清单_v1.4.md", "99_提案_v1.4.md", "99_版本记录.md", *private}
    payload = ("\0".join(sorted(probes)) + "\0").encode("utf-8")
    require(git("check-ignore", "-z", "--no-index", "--stdin", data=payload) == probes,
            "本机文件未被完整忽略")


def _public_skill(path: Path, *, template: bool = False) -> None:
    _, current = skill(path, template=template)
    label = "Skill 模板" if template else f"{path.parent.name} 内置"
    require(current, f"{label}反馈与 04 不一致")
    check_headings(path, label)


def _public_templates() -> None:
    index = (ROOT / "模板/技能库/索引.md").read_text(encoding="utf-8")
    require(not registry(index), "模板中混入个人登记")
    assets = index.split("\n## 非 Skill 资产\n")
    require(len(assets) == 2, "缺少独立的非 Skill 资产表")
    table = assets[1].split("\n## ")[0].strip().splitlines()
    require(len(table) == 2 and cells(table[0]) == "资产 一句话 版本 依赖 用过的项目 位置".split()
            and len(cells(table[1])) == 6 and all(re.fullmatch(r":?-{3,}:?", c) for c in cells(table[1])),
            "非 Skill 资产模板应为空表且列齐全")
    _public_skill(ROOT / "模板/技能库/技能模板/SKILL.md", template=True)
    for path in (ROOT / "领域").glob("*/技能/*/SKILL.md"):
        _public_skill(path)
    review = block(ROOT / "阶段③_收尾/项目复盘.md", "# {{项目}} · 复盘")
    for outcome in ("做到并有证据", "做到但未验证", "未做到", "已不再重要"):
        require(outcome in review, f"复盘模板缺少结果分类 · {outcome}")


def check_protocol(tracked: bool = False) -> str:
    kernel = (ROOT / "00_协议.md").read_text(encoding="utf-8")
    head = re.search(r"版本 (v\d+\.\d+)", kernel)
    if not head:
        raise ValueError("协议入口缺版本")
    require(len(kernel.splitlines()) <= 200, "00 超过 200 行")
    for source in (kernel, (ROOT / "bootstrap.md").read_text(encoding="utf-8")):
        require(re.findall(r"当前 (v\d+\.\d+)", source) == [head[1]], "入口与引导的当前版本不一致")
    required = {
        "00_协议.md", "01-需求链与节.md", "02-证据与验收.md", "03-根与模板.md", "04-领域与技能库.md",
        "README.md", "README.en.md", "bootstrap.md", "LICENSE", ".gitignore",
        "阶段①_构思/README.md", "阶段①_构思/段一-定方向.md", "阶段③_收尾/README.md",
        "阶段③_收尾/交付前检查.md", "阶段③_收尾/交付与说明.md", "阶段③_收尾/项目复盘.md",
        "模板/技能库/索引.md", "模板/技能库/技能模板/SKILL.md", "领域/软件/README.md",
        "领域/软件/发布检查.md", "领域/软件/技能/github-release/SKILL.md",
        "ratoon.py", "ratoon_tools/__init__.py", "ratoon_tools/sections.py",
        "ratoon_tools/skills.py", "ratoon_tools/checks.py", "ratoon_tools/logs.py", "ratoon_tools/inbox.py", "ratoon_tools/guide.py", "ratoon_tools/project.py",
        "ratoon_tools/skill_index.py", "ratoon_tools/packages.py", "ratoon_tools/lifecycle.py", "ratoon_tools/frozen.py",
        "ratoon_tools/brief.py", "ratoon_tools/measure.py",
    }
    if tracked:
        required.update({
            "tests/test_bootstrap.py", "tests/test_guide.py", "tests/test_project.py", "tests/test_protocol.py",
            "tests/test_rules.py", "tests/test_qualification.py", "tests/test_skill_index.py",
            "tests/test_frozen.py", "tests/test_entry.py",
            "tests/test_packages.py", "tests/test_offline.py", "tests/test_lifecycle.py",
        })
    for readme in ("README.md", "README.en.md"):
        text = (ROOT / readme).read_text(encoding="utf-8")
        required.update(re.findall(r"^\| `([^`]+\.(?:md|py))`", text, re.M))
    for name in sorted(required):
        require((ROOT / name).is_file(), f"缺少分发文件 {name}")
    if tracked:
        check_tracked(required | {p.relative_to(ROOT).as_posix() for p in ROOT.glob("tests/test_*.py")})
    fmt = ROOT / "03-根与模板.md"
    for title, limit in (("# 本项目 · Ratoon 入口", 20), ("# {{项目}} · 入口", 60)):
        require(len(block(fmt, title).splitlines()) < limit, f"{title} 行数超限")
    entry = block(fmt, "# 本项目 · Ratoon 入口")
    for key in (".ratoon.local", "ratoon=", "log=", "00_协议.md"):
        require(key in entry, f"AGENTS 模板缺少 {key}")
    require(not re.search(r"(?:/(?:Users|home)/|[a-zA-Z]:[\\/])", entry), "AGENTS 模板含本机路径")
    require(NOTICE in fmt.read_text(encoding="utf-8"), "节索引生成标记与协议不一致")
    for topic in GUIDES:
        guide(topic)
    draft(1, "模板自检", "测试")
    require(parse_log(block(fmt, "{", "json").encode("utf-8")).project, "日志示例必须用 v2")
    _public_templates()
    return f"{head[1]} 协议、分发路径和模板检查通过" + ("，Git 跟踪与忽略检查通过" if tracked else "")
