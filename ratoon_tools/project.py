"""按 bootstrap、03 §3、§5 和构思第 7 步只读检查已有项目，不输出本机绑定。"""

import os
import re
import subprocess
from pathlib import Path
from typing import Optional

from . import ROOT, filled, require
from .sections import _body_lines
from .skills import cells


def _read(path: Path, label: str) -> str:
    require(not path.is_symlink() and path.is_file(), f"{label} 应为已有普通文件，不能是符号链接")
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        raise ValueError(f"{label} 需为可读的 UTF-8 文本") from None


def _bindings(project: Path) -> tuple[Path, Path]:
    text = _read(project / ".ratoon.local", ".ratoon.local")
    lines = text.removesuffix("\n").split("\n")
    require(len(lines) == 2 and lines[0].startswith("ratoon=") and lines[1].startswith("log=")
            and "\x00" not in text, ".ratoon.local 应仅有两行，依次为 ratoon= 和 log=")
    ratoon, log = (Path(line.partition("=")[2]) for line in lines)
    require(ratoon.is_absolute() and log.is_absolute(), ".ratoon.local 两项均须使用本机绝对路径")
    return ratoon, log


def _version(ratoon: Path, root: Path) -> str:
    require(ratoon.is_dir() and ratoon.samefile(root), "ratoon= 与当前工具目录不符，请使用绑定目录里的工具")
    protocol = _read(root / "00_协议.md", "00_协议.md")
    head = re.match(r"(?:# [^\n]+\n\s*)?> 版本 (v[1-9][0-9]*\.[0-9]+)(?=[｜\s]|$)", protocol)
    if not head:
        raise ValueError("00_协议.md 头部缺少 v1.0 或更高的协议版本")
    return head[1]


def _agents(project: Path, ratoon: Path, log: Path) -> None:
    text = _read(project / "AGENTS.md", "AGENTS.md")
    # 已有项目可合并原指令。忽略示例块与注释中的指针，但其中的路径也可能泄漏。
    body = "\n".join(_body_lines(iter(text.splitlines())))
    for key in (".ratoon.local", "ratoon=", "log=", "00_协议.md"):
        require(re.search(r"(?<![A-Za-z0-9_.-])" + re.escape(key) + r"(?![A-Za-z0-9_-]|\.[A-Za-z])", body) is not None,
                f"AGENTS.md 缺少 {key} 指引")
    # 常见本机路径；避免把网址、相对路径和 API 路由一概当成本机路径。
    machine = re.search(
        r"(?<![A-Za-z0-9_./-])(?:[a-z]:[\\/]|\\\\[^\\\s]+\\|file://|"
        r"/(?:Users|home|root|private|tmp|var|opt|Volumes|mnt|media|usr|etc)/)", text, re.I)
    require(not machine and str(ratoon) not in text and str(log) not in text,
            "AGENTS.md 含本机路径，请改用 .ratoon.local 指向")


def _log(log: Path) -> Path:
    require(log.suffix.lower() == ".jsonl" and not log.is_symlink() and log.is_file(),
            "log= 须指向已有 .jsonl 普通文件，不能是符号链接")
    require(not log.stem.lower().endswith("-archive"), "log= 不可指向归档文件")
    # 不打开日志、不试写，也不检查末行。实际追加时仍由 log --write 把关。
    mode = log.stat().st_mode
    require(bool(mode & 0o444 and mode & 0o222 and os.access(log, os.R_OK | os.W_OK)),
            "log= 指向的 Log 需可读写")
    return log.resolve(strict=True)


def bound_log(directory: Path) -> tuple[Path, str]:
    require(not directory.is_symlink() and directory.is_dir(), "请指定真实的项目目录")
    directory = directory.resolve(strict=True)
    protocol, log = _bindings(directory)
    _version(protocol, ROOT)
    return _log(log), directory.name


def _git(project: Path, log: Path) -> str:
    targets = {".ratoon.local": Path(".ratoon.local")}
    if log.is_relative_to(project):
        targets["项目内 Log"] = log.relative_to(project)
    return _ignored(project, targets)


def _ignored(project: Path, targets: dict[str, Path]) -> str:
    repo = next((base for base in (project, *project.parents) if (base / ".git").exists()), None)
    if repo is None:
        return "非 Git 项目，未核对忽略规则"
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE"):
        env.pop(key, None)
    for label, path in targets.items():
        # 默认不返回已跟踪文件。-v 还会返回反向规则，需排除它和全局忽略。
        try:
            result = subprocess.run(
                ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "check-ignore", "-v", "-z", "--stdin"],
                cwd=project, env=env, input=os.fsencode("./" + path.as_posix()) + b"\0", capture_output=True)
        except OSError:
            raise ValueError("无法运行 Git，未能核对忽略与跟踪状态") from None
        require(result.returncode in (0, 1), "Git 无法核对项目的忽略与跟踪状态")
        fields = result.stdout.split(b"\0")
        message = f"{label} 须由项目内 .gitignore 忽略，且未被 Git 跟踪"
        require(len(fields) == 5 and not fields[2].startswith(b"!"), message)
        source = Path(os.fsdecode(fields[0]))
        prefix = project.relative_to(repo)
        require(source.name == ".gitignore" and source.parent.is_relative_to(prefix)
                and source.parent in (prefix / path).parents, message)
    return "Git 忽略与未跟踪检查通过"


def _entered(value: str) -> bool:
    # “无”可以是领域包，“待验”也可以是当前阶段，不能一律当成缺省值。
    return (value.strip().casefold() not in {"", "-", "—", "待填", "待补", "todo", "tbd"}
            and "{{" not in value and "}}" not in value)


def _products(lines: list[str]) -> set[str]:
    columns = ("产物线", "交付什么", "领域包", "状态")
    rows = [cells(line) for line in lines if "|" in line]
    require(len(rows) >= 3, "入口.md 产物线与领域须有表头、分隔行和至少一条产物线")
    keys, rule = rows[:2]
    require(set(columns) <= set(keys) and len(set(keys)) == len(keys),
            "入口.md 产物线表须有产物线、交付什么、领域包、状态四列，列名不可重复")
    require(len(rule) == len(keys) and all(re.fullmatch(r":?-+:?", cell) for cell in rule),
            "入口.md 产物线表分隔行无效")
    names = set()
    for number, row in enumerate(rows[2:], 1):
        label = f"入口.md 产物线表第 {number} 条"
        require(len(row) == len(keys), f"{label} 列数不符")
        item = dict(zip(keys, row))
        for key in columns:
            value = item[key]
            require(filled(value) if key in columns[:2] else _entered(value), f"{label} 未填{key}")
        require(item["产物线"] not in names, f"{label} 产物线重复")
        names.add(item["产物线"])
    return names


def _shapes(lines: list[str], names: set[str]) -> None:
    seen = set()
    size = 0
    for line in lines:
        if re.match(r"^[-*+]\s", line):
            parts = re.split(r"[：:]", line[2:], maxsplit=1)
            name = parts[0].strip()
            require(len(parts) == 2 and name in names, "入口.md 当前形态请按“产物线：成品或阶段”填写，与表中名称一致")
            require(name not in seen, "入口.md 当前形态中产物线重复")
            seen.add(name)
            require(_entered(re.split(r"[｜|]", parts[1], maxsplit=1)[0]), "入口.md 当前形态未填成品或阶段")
            size = 1
        else:
            require(size == 1, "入口.md 当前形态须逐条列出，每条不超过两行")
            size += 1
    require(seen == names, "入口.md 当前形态未覆盖全部产物线")


_OPTIONAL = {"00_根/复用.md", "00_根/来源.md", "00_根/复盘.md", "99_状态/决策.md", "99_状态/已知问题.md"}


def _index_file(project: Path, path: str, number: int, root: Path) -> None:
    label = f"入口.md 索引第 {number} 项"
    relative = Path(path.removeprefix("{{Ratoon}}/"))
    require(not relative.anchor and not any(c in path for c in (":", "\\", "\x00"))
            and not path.startswith("~") and ".." not in relative.parts,
            f"{label} 请用范围内的相对路径")
    if relative.parts[0] == "库":
        # 按需建库。只检查指针写法，不访问个人库。
        require(relative.as_posix() == "库/索引.md", f"{label} 个人库请指向库/索引.md")
        return
    domain = relative.parts[0] == "领域"
    require(domain or not path.startswith("{{Ratoon}}/"), f"{label} 仅支持项目、领域和库索引")
    target = root if domain else project
    for part in relative.parts:
        target = target / part
        require(not target.is_symlink(), f"{label} 不可经过符号链接")
    if not domain and relative.as_posix() in _OPTIONAL and not target.exists():
        return
    require(target.is_file(), f"{label} 找不到文件，请核对路径或移除失效引用")


def _entry(project: Path, text: str, root: Path) -> None:
    sections = {}
    heading = ""
    for line in _body_lines(iter(text.splitlines())):
        if re.match(r"^#{1,6}\s", line):
            heading = ""
            match = re.fullmatch(r"##\s+(这是什么|为什么做|产物线与领域|当前形态|下一步|验收单位与红线|索引)(?:\s*[（(].*)?", line)
            if match:
                heading = match[1]
                require(heading not in sections, f"入口.md {heading} 重复")
                sections[heading] = []
        elif heading and not line.startswith((">", "    ", "\t")):
            sections[heading].append(line)

    names = _products(sections.get("产物线与领域", []))
    _shapes(sections.get("当前形态", []), names)
    steps = [re.split(r"[｜|]", re.sub(r"^[-*+]\s+", "", line), maxsplit=1)[0]
             for line in sections.get("下一步", [])]
    require(any(map(filled, steps)), "入口.md 下一步未填写")
    for title, lines in sections.items():
        for line in lines:
            value = line.replace("{{Ratoon}}/", "")
            require("{{" not in value and "}}" not in value, f"入口.md {title} 仍有模板占位符")
    for title in ("这是什么", "为什么做", "验收单位与红线"):
        if title in sections:
            require(any(map(filled, sections[title])), f"入口.md {title} 未填写")
    for line in sections.get("验收单位与红线", []):
        field = re.match(r"^(?:[-*+]\s+)?(?:什么绝对不能坏|红线|验收单位|用户能直接感知的最小成品单位)[：:](.*)", line)
        if field:
            require(_entered(field[1]), "入口.md 请补充验收单位与红线")

    # 只查索引中明确写出的本地 Markdown 文件。支持模板代码跨度、链接及裸路径。
    targets = r"`([^`]+)`|\[[^]]*\]\(([^)]+)\)|((?:[a-zA-Z]+:(?=[/\\]))?[^\s`:：｜|、，,；;（）()]+)"
    number = 0
    for line in sections.get("索引", []):
        for code, link, plain in re.findall(targets, line):
            if link:
                link = re.sub(r"""\s+(?:"[^"]*"|'[^']*')$""", "", link.strip())
            path = (code or link or plain).strip().strip("<>").partition("#")[0].rstrip("。")
            if path.lower().endswith(".md") and not path.lower().startswith(("https://", "http://")):
                number += 1
                _index_file(project, path, number, root)


def check_project(project: Path, *, ready: bool = False, root: Optional[Path] = None) -> str:
    """只读检查接入点，按需检查 03 §3.1 入口；不判定蓝图确认或事实真伪。"""
    try:
        require(not project.is_symlink() and project.is_dir(), "项目应为已有目录，不能是符号链接")
        project = project.resolve(strict=True)
        ratoon, log = _bindings(project)
        version = _version(ratoon, root or ROOT)
        resolved_log = _log(log)
        _agents(project, ratoon, log)
        for name in ("00_根", "40_节", "99_状态"):
            folder = project / name
            require(not folder.is_symlink() and folder.is_dir(), f"{name}/ 应为已有目录，不能是符号链接")
        for name in ("00_根/入口.md", "00_根/全貌.md"):
            text = _read(project / name, name)
            require(bool(text.strip()), f"{name} 不能为空")
            if name == "00_根/入口.md":
                require(len(text.splitlines()) < 60, "00_根/入口.md 应少于 60 行")
                if ready:
                    _entry(project, text, root or ROOT)
        git = _git(project, resolved_log)
    except (OSError, RuntimeError, UnicodeError):
        # 文件系统和 Git 的原始异常可能带有本机路径。
        raise ValueError("无法访问项目或绑定文件，请核对路径与权限") from None
    scope = "项目接入与入口内容" if ready else "项目接入"
    return f"{version} {scope}检查通过，{git}"
