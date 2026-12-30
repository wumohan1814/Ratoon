"""Read only explicitly selected search roots. Never execute code from a selected copy."""
import os
import re
from collections import defaultdict
from pathlib import Path

from ratoon_tools import ROOT, local, require
from ratoon_tools.logs import MAX_LINE, parse_log
from ratoon_tools.project import _bindings, _version, check_project
from ratoon_tools.inbox import section_rows
from ratoon_tools.sections import _body_lines
from ratoon_tools.skills import cells, metadata, registry

from . import VERSION

SKIP = {".git", ".hg", ".svn", ".venv", "venv", "__pycache__", "node_modules", "vendor",
        "build", "dist", "target", "_backup", "_archive", "DerivedData", "Pods", "库", "40_节",
        "00_根", "99_状态", "50_痕", "Library", "Trash"}
LOG = ".ratoon-log.jsonl"
BINDING = ".ratoon.local"
ERRORS = (OSError, ValueError, RuntimeError)
HOME = Path.home().resolve()


def path_of(value):
    require(isinstance(value, str) and value.strip() and not re.search(r"[\x00-\x1f]", value),
            "请填写有效的本机路径")
    p = Path(value.strip()).expanduser()
    require(p.is_absolute() and ".." not in p.parts, "请使用绝对路径或以 ~/ 开头的路径")
    return p


def canonical(p):
    # /tmp and /var may themselves be links on macOS. Never follow a link at the selected leaf.
    return local(p).resolve()


def folder(value):
    p = canonical(path_of(value))
    require(p.is_dir(), f"目录不存在 · {p}")
    return p


def scope(p):
    require(p != p.parent and p != HOME and p not in HOME.parents, "请选具体的项目目录或工作区")
    require(not any(i in SKIP for i in p.parts), "此目录位于排除范围内")
    return p


def settings(data):
    root = folder(data.get("root"))
    _version(root, root)
    result = {"root": str(root)}
    for key in ("roots", "external"):
        values = data.get(key, [])
        require(isinstance(values, list) and len(values) <= 200, "请检查路径列表")
        items = {}
        for value in values:
            p = canonical(path_of(value))
            if key == "roots":
                scope(p)
                require(not p.is_relative_to(root) and not p.is_relative_to(ROOT), "请选项目目录，不要选协议目录")
            else:
                require(p.suffix.lower() == ".jsonl", "外部日志必须是 .jsonl 文件")
            items[str(p)] = None
        result[key] = list(items)
    return result


def text(path, limit=1024 * 1024):
    require(local(path).is_file(), f"{path.name} 不是普通文件")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    require(len(raw) <= limit, f"{path.name} 过大，请单独检查")
    return raw.decode("utf-8-sig")


def discover(roots, root, warnings):
    seen = set()
    stack = list(roots)
    while stack:
        p = stack.pop()
        try:
            if any(p.is_relative_to(install) for install in (ROOT, root)):
                continue
            require(scope(p) == p and not p.is_symlink() and p.resolve(strict=True) == p,
                    "搜索目录已变动，请重新选择")
            meta = p.stat()
            key = meta.st_dev, meta.st_ino
            if key in seen:
                continue
            seen.add(key)
            if len(seen) > 50000:
                warnings.append("已达到 50000 个目录的搜索上限，请缩小范围。")
                return
            with os.scandir(p) as entries:
                for f in entries:
                    if f.name == BINDING:
                        yield p
                    elif not f.name.startswith(".") and f.name not in SKIP and f.is_dir(follow_symlinks=False):
                        stack.append(Path(f.path))
        except ERRORS as e:
            warnings.append(f"无法搜索 {p} · {e}")


def read_entry(p, project):
    entry = text(local(p / "00_根") / "入口.md", 128 * 1024)
    heading = ""
    columns = []
    for line in _body_lines(iter(entry.splitlines())):
        if line.startswith("#"):
            heading = re.split(r"[（(]", line[2:], maxsplit=1)[0].strip() if line.startswith("## ") else ""
            continue
        if "{{" in line or line.startswith(">"):
            continue
        if heading in ("下一步", "这是什么"):
            key = "next" if heading == "下一步" else "description"
            if not project[key]:
                project[key] = re.sub(r"^[-*+]\s+", "", line).strip()[:320]
        elif heading == "产物线与领域" and "|" in line:
            row = cells(line)
            if not columns:
                columns = row
            elif len(columns) == len(row) and not re.fullmatch(r":?-+:?", row[0]):
                values = dict(zip(columns, row))
                if values.get("产物线"):
                    project["products"].append(" · ".join(values.get(k,"") for k in ("产物线","交付什么","状态")))


def inspect(p, root):
    project = dict(path=str(p), name=p.name, status="绑定异常", bound=False,
                   root="", log="", next="", description="", products=[], issues=[], tasks=[],
                   suggestLocal=False)
    issues = project["issues"]
    try:
        require(local(p / BINDING).is_file() and (p / BINDING).stat().st_size < 32768,
                "绑定须为普通的小型文本文件")
        r, log = _bindings(p)
        project.update(root=str(r), log=str(log))
        project["suggestLocal"] = (not log.exists() and log.name == LOG and
                                   not (p / LOG).is_symlink() and (p / LOG).is_file())
        if not r.is_dir():
            issues.append("原 Ratoon 路径不可用")
            return project
        if not r.samefile(root):
            project["status"] = "其他绑定"
            return project
        project["bound"] = True
        try:
            check_project(p, root=root)
        except ERRORS as e:
            issues.append(str(e))
            if not str(e).startswith(("log=", "ratoon=", ".ratoon.local")):
                project["status"] = "待完善"
        else:
            project["status"] = "已接入"
            try:
                check_project(p, root=root, ready=True)
            except ERRORS as e:
                project["status"] = "待完善"
                issues.append(str(e))
        if (p/"00_根").is_dir() and not (p/"00_根").is_symlink() and (p/"00_根/入口.md").exists():
            try:
                read_entry(p, project)
            except ERRORS as e:
                issues.append(str(e))
        project["tasks"] = section_rows(p, issues)
    except ERRORS as e:
        issues.append(str(e))
    if issues and project["status"] == "已接入":
        project["status"] = "待完善"
    return project


def skill_rows(root, version, warnings):
    result = []
    try:
        index = local(root / "库") / "索引.md"
        if index.exists():
            result = list(registry(text(index, 4 * 1024 * 1024)).values())
            for item in result:
                item["path"] = str(root / "库" / item["状态"] / item["名称"] / "SKILL.md")
    except ERRORS as e:
        warnings.append(f"个人 Skill 索引 · {e}")
    active = {s["名称"] for s in result if s["状态"] == "生效"}
    try:
        domains = local(root / "领域")
        for domain in sorted(domains.iterdir()) if domains.is_dir() else ():
            if domain.is_symlink() or not domain.is_dir():
                continue
            skills = local(domain / "技能")
            for pack in sorted(skills.iterdir()) if skills.is_dir() else ():
                if pack.is_symlink() or not pack.is_dir() or pack.name.startswith("."):
                    continue
                try:
                    file = pack / "SKILL.md"
                    meta = metadata(text(file))
                    result.append({"名称": meta["name"], "用途与触发": meta["description"],
                                   "适用领域": domain.name, "版本": version, "状态": "内置",
                                   "覆盖/替代": "已有生效的个人覆盖" if meta["name"] in active else "无",
                                   "path": str(file)})
                except ERRORS as e:
                    warnings.append(f"{pack.name} · {e}")
    except ERRORS as e:
        warnings.append(f"内置 Skill · {e}")
    return result


def log_tail(file):
    with file.open("rb") as f:
        start = max(0, os.fstat(f.fileno()).st_size - MAX_LINE * 201)
        f.seek(start)
        lines = f.read(MAX_LINE * 201).splitlines(keepends=True)
    if start and lines:
        lines.pop(0)
    rows, invalid = [], 0
    for raw in lines[-200:]:
        try:
            record = parse_log(raw)
            rows.append(dict(time=record.time.isoformat(), ts=record.time.timestamp(),
                             project=record.project, section=record.section, skills=list(record.skills),
                             agent=record.agent, summary=record.summary))
        except (ValueError, RecursionError, OverflowError, OSError):
            invalid += 1
    return rows, invalid


def logs(projects, external):
    groups = defaultdict(list)
    names = {}
    for project in projects:
        if project["bound"] and project["log"]:
            file = Path(project["log"])
            try:
                info = local(file).stat()
                key = (info.st_dev, info.st_ino)
            except ERRORS:
                key = str(file)
            if key not in names or str(file) in external:
                names[key] = str(file)
            groups[key].append(project["path"])
    result = []
    for key, owners in groups.items():
        name = names[key]
        group = dict(file=name, projects=owners, rows=[], notice="", external=False)
        result.append(group)
        try:
            file = local(Path(name))
            require(file.suffix.lower() == ".jsonl" and file.is_file(), "日志不可用，请检查绑定")
            canonical_file = file.resolve(strict=True)
            own = (len(owners) == 1 and canonical_file.is_relative_to(Path(owners[0]))
                   and canonical_file.stat().st_nlink == 1)
            group["external"] = not own
            if not own and str(canonical_file) not in external:
                group["notice"] = "外部或共用日志，需在设置中允许读取"
                continue
            group["rows"], bad = log_tail(canonical_file)
            by_name = defaultdict(list)
            for owner in owners:
                by_name[Path(owner).name].append(owner)
            for row in group["rows"]:
                # A shared file may also contain projects outside the search scope.
                matches = by_name[row["project"]] if row["project"] else owners if own else []
                row["owner"] = matches[0] if len(matches) == 1 else None
            if bad:
                group["notice"] = f"最近记录中有 {bad} 行格式异常，已跳过"
        except ERRORS as e:
            group["notice"] = str(e)
    # Archives require their own explicit permission. Never infer permission from the live file.
    for name in external:
        file = Path(name)
        if not file.stem.lower().endswith("-archive") or name in names.values():
            continue
        group = dict(file=name, projects=[], rows=[], notice="", external=True, archive=True)
        result.append(group)
        try:
            require(file.suffix.lower()==".jsonl" and local(file).is_file() and file.resolve()==file,
                    "归档文件不可用，请检查设置")
            group["rows"], bad = log_tail(file)
            if bad:
                group["notice"] = f"最近记录中有 {bad} 行格式异常，已跳过"
        except ERRORS as e:
            group["notice"] = str(e)
    return result


def snapshot(config):
    root = Path(config["root"])
    warnings = []
    data = dict(version=VERSION, protocol="", settings=config, projects=[], logs=[], skills=[],
                warnings=warnings, home=str(Path.home()), defaultRoot=str(ROOT))
    try:
        require(canonical(root) == root, "协议目录已变化，请重新选择")
        data["protocol"] = _version(root, root)
    except ERRORS as e:
        warnings.append(f"请在设置中核对 Ratoon 目录 · {e}")
        return data
    data["skills"] = skill_rows(root, data["protocol"], warnings)
    projects = [inspect(p, root) for p in discover(map(Path, config["roots"]), root, warnings)]
    data["projects"] = sorted(projects, key=lambda p: (not p["bound"], p["name"], p["path"]))
    data["logs"] = logs(projects, config["external"])
    return data
