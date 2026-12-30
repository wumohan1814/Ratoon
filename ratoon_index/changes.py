"""A reviewed file plan is re-created before applying it. No overwrite of unreviewed content."""
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ratoon_tools import ROOT, block, local, require
from ratoon_tools.logs import archive_path
from ratoon_tools.project import _git, _log, _version, check_project

from .catalog import BINDING, LOG, canonical, path_of, scope, text


def existing(file):
    if not local(file).exists():
        return None
    require(file.is_file() and file.stat().st_size <= 1024 * 1024, f"请检查文件类型和大小 · {file.name}")
    return file.read_bytes()


def untracked(file):
    """Check literal paths, including tracked-but-deleted files, before writing any local data."""
    parent = next(p for p in file.parents if p.exists())
    if not any((d / ".git").exists() for d in (parent, *parent.parents)):
        return
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    check = subprocess.run(["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false",
                            "ls-files", "-z", "--", str(file.relative_to(parent))],
                           cwd=parent, env=env, capture_output=True, timeout=10)
    require(check.returncode == 0 and not check.stdout, f"无法确认 {file.name} 未被 Git 跟踪，已停止")


def publish(file, old, new):
    """Exclusive create or atomic replace with a last-minute content check."""
    require(file.parent.resolve(strict=True) == file.parent, "目录发生变化，请刷新")
    fd, name = tempfile.mkstemp(dir=file.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(new)
        if old is None:
            os.link(tmp, file)
        else:
            if file.name not in (BINDING, "settings.json"):
                tmp.chmod(file.stat().st_mode & 0o777)
            require(existing(file) == old, f"{file.name} 已变化，请重新预览")
            os.replace(tmp, file)
    finally:
        tmp.unlink(missing_ok=True)


def store(file, data):
    file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    publish(file, existing(file), (json.dumps(data, ensure_ascii=False, indent=2)+"\n").encode())


def append(raw, lines):
    raw = raw or b""
    ending = b"\r\n" if b"\r\n" in raw else b"\n"
    if raw and not raw.endswith(b"\n"):
        raw += ending
    return raw + ending.join(s.encode() for s in lines) + ending


@dataclass
class Plan:
    project: Path
    root: Path
    log: Path
    repair: bool
    config: dict
    config_before: object
    files: dict = field(default_factory=dict)
    directories: list = field(default_factory=list)
    reused: object = None
    previous: dict = field(default_factory=dict)

    def add(self, path, new, *, edit=False):
        old = existing(path)
        require(edit or old is None, f"{path.name} 已存在，保留原文件")
        require(path not in self.files, f"{path.name} 路径冲突")
        if old != new:
            self.files[path] = (old, new)

    def summary(self):
        def label(p):
            if p == self.project:
                return "项目根目录"
            return str(p.relative_to(self.project)) if p.is_relative_to(self.project) else str(p)

        rows = []
        for p, (old, new) in self.files.items():
            action = "新建" if old is None else ("更新绑定" if p.name == BINDING else "追加")
            rows.append({"action": action, "path": label(p)})
        if self.reused:
            rows.append({"action": "沿用原文件", "path": label(self.log)})
        return dict(path=str(self.project), log=str(self.log), root=str(self.root),
                    files=rows, dirs=[label(d) for d in self.directories],
                    previous=self.previous, existingLog=bool(self.reused), repair=self.repair)

    def apply(self, config_path):
        made, written = [], []
        try:
            for d in self.directories:
                require(d.parent.resolve(strict=True) == d.parent, "项目路径已变动")
                d.mkdir(mode=0o700)
                made.append(d)
            for file, (old, new) in self.files.items():
                if file == self.log or file.name == BINDING:
                    # Ignore rules must already be effective before publishing private data.
                    _git(self.project, self.log)
                publish(file, old, new)
                written.append(file)
            if self.repair:
                _git(self.project, _log(self.log))
            else:
                check_project(self.project, root=self.root)
            require(existing(config_path) == self.config_before, "其他窗口已修改配置，请重新预览")
            store(config_path, self.config)
        except Exception as error:
            left = []
            for file in reversed(written):
                old, new = self.files[file]
                try:
                    require(file.parent.resolve() == file.parent and existing(file) == new, "文件已变化")
                    if old is None:
                        file.unlink()
                    else:
                        publish(file, new, old)
                except (ValueError, OSError, RuntimeError):
                    left.append(str(file))
            for d in reversed(made):
                try:
                    if d.resolve() == d:
                        d.rmdir()
                except OSError:
                    left.append(str(d))
            if left:
                raise ValueError(f"{error}。有并发变动，请手动核对 " + "、".join(left)) from error
            raise


def plan(data, config, config_path, known):
    repair = data.get("mode") == "repair"
    require(repair or data.get("mode") == "new", "未知操作")
    root = Path(config["root"])
    _version(root, root)
    p = scope(canonical(path_of(data.get("path"))))
    require(p.parent.is_dir() and (not p.exists() or p.is_dir()), "请选择已有的上级文件夹")
    require(not p.name.startswith(".") and not any(c in p.name for c in "<>|:*?\\"),
            "请使用普通的项目文件夹名")
    require(not any(p.is_relative_to(r) or r.is_relative_to(p) for r in (root, ROOT)),
            "项目和协议目录应分开存放")
    binding = p / BINDING
    if repair:
        require(str(p) in known and local(binding).is_file(), "请刷新后选择已发现的项目")
    else:
        require(not local(binding).exists(), "项目已有绑定，请从项目页检查")
    explicit = data.get("log")
    log = canonical(path_of(explicit)) if explicit else p / LOG
    archive = archive_path(log)
    require(log.suffix.lower() == ".jsonl" and (log.parent == p or log.parent.is_dir()),
            "请填写 .jsonl 文件路径，所在目录须存在")
    require(not any(log.is_relative_to(r) for r in (root, ROOT)), "请把项目日志放在 Ratoon 目录之外")
    require(".git" not in log.parts, "日志不可放在 .git 中")
    result = Plan(p, root, log, repair, {k: list(v) if isinstance(v, list) else v for k,v in config.items()},
                  existing(config_path))
    if not p.exists():
        result.directories.append(p)
    if str(p) not in config["roots"] and not any(
            p.is_relative_to(r) and not any(part.startswith(".") for part in p.relative_to(r).parts)
            for r in map(Path, config["roots"])):
        result.config["roots"].append(str(p))
    untracked(binding)
    untracked(log)
    if log.exists():
        require(repair or explicit, "默认日志已存在。如需沿用，请在自定义日志中明确选择该文件")
        _log(log)
        stat = log.stat()
        result.reused = (stat.st_dev, stat.st_ino)
    ignore = p / ".gitignore"
    before = existing(ignore)
    rules = ["/" + BINDING]
    if log.is_relative_to(p):
        for filename in (log, archive):
            relative = filename.relative_to(p).as_posix()
            rules.append("/" + re.sub(r"([\\*?\[\] ])", r"\\\1", relative))
    if (before or b"").decode("utf-8-sig").splitlines()[-len(rules):] != rules:
        result.add(ignore, append(before, rules), edit=True)

    if not repair:
        name = p.name
        description = data.get("description", "").strip()
        require(len(description) <= 240 and "\n" not in description and "\r" not in description,
                "简介须为单行，最多 240 字")
        template = local(root / "03-根与模板.md")
        text(template)
        agents = p / "AGENTS.md"
        raw = existing(agents)
        current = (raw or b"").decode("utf-8-sig")
        require(".ratoon.local" not in current and "00_协议.md" not in current,
                "AGENTS.md 已有 Ratoon 指引，请先核对现有项目")
        instructions = block(template, "# 本项目 · Ratoon 入口")
        result.add(agents, append(raw, ([""] if raw else []) + instructions.splitlines()), edit=True)
        for directory in ("00_根", "40_节", "99_状态"):
            require(not local(p / directory).exists(), f"已有 {directory}，请检查原有项目后再接入")
            result.directories.append(p / directory)
        result.directories.extend(p/"40_节"/g for g in ("待办", "完成"))
        entry = block(template, "# {{项目}} · 入口")
        if description:
            entry = re.sub(r"(## 这是什么\n)[^\n]+", lambda m: m[1]+description, entry, count=1)
        entry = re.sub(r"(## 下一步\n)[^\n]+", r"\1- 明确目标、产物线与验收标准，确认项目蓝图", entry, count=1)
        entry = entry.replace("{{项目}}", name, 1)
        overview = block(template, "# {{项目}} · 全貌").replace("{{项目}}", name, 1)
        result.add(p/"00_根/入口.md", (entry+"\n").encode())
        result.add(p/"00_根/全貌.md", (overview+"\n").encode())
    else:
        prev = text(binding)
        keys = [line.partition("=")[0] for line in prev.splitlines() if line.strip()]
        require(len(set(keys)) == len(keys) and set(keys) <= {"ratoon", "log"},
                "绑定含未知或重复字段，请手动核对，保留原文件")
        result.previous = {k: v for k, sep, v in (s.partition("=") for s in prev.splitlines())
                           if sep and k in ("ratoon", "log")}
    if not result.reused:
        result.add(log, b"")
    result.add(binding, f"ratoon={root}\nlog={log}\n".encode(), edit=repair)
    require(result.files, "绑定没有变化")
    return result
