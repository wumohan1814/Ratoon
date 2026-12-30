"""跨 Agent Log v2。读取兼容三字段旧行，写入和归档互相独立。"""
import json
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import local, require
from .project import _ignored

MAX_LINE = 1024
LEGACY = ["time", "agent", "summary"]
CURRENT = ["v", "time", "project", "agent", "section", "skills", "summary"]


@dataclass(frozen=True)
class LogRecord:
    time: datetime
    agent: str
    summary: str
    project: Optional[str] = None
    section: Optional[str] = None
    skills: tuple[str, ...] = ()


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "字段重复")
    return result


def _line(value):
    return (isinstance(value, str) and bool(value.strip()) and value.splitlines() == [value]
            and not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", value))


def _name(value):
    return (_line(value) and value == value.strip() and value not in (".", "..")
            and "/" not in value and "\\" not in value)


def parse_log(raw: bytes) -> LogRecord:
    require(raw.endswith(b"\n") and raw.count(b"\n") == 1, "必须是一行，含换行")
    require(len(raw) <= MAX_LINE, f"超过 {MAX_LINE} 字节")
    require(raw.startswith(b"{"), "应为无缩进 JSON 对象")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("应为 UTF-8 JSON 对象") from None
    require(list(obj) in (LEGACY, CURRENT), "字段或顺序有误")
    if list(obj) == LEGACY:
        require(len(raw) <= 512, "旧版超过 512 字节")
    else:
        require(type(obj["v"]) is int and obj["v"] == 2, "日志版本须为数字 2")
        require(_name(obj["project"]), "project 须为项目名，不能含路径")
        section, skills = obj["section"], obj["skills"]
        require(section is None or (isinstance(section, str) and re.fullmatch(r"[0-9]{3}", section)
                                    and section != "000"), "section 须为 001–999 的字符串或 null")
        require(isinstance(skills, list) and all(_name(s) for s in skills)
                and len(set(skills)) == len(skills), "skills 须为不重复的 Skill 名称数组")
    stamp, agent, summary = (obj[k] for k in LEGACY)
    require(_line(stamp) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                                          r"(?:[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]|Z)", stamp),
            "时间需精确到秒并含时区")
    try:
        time = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("时间无效") from None
    require(_line(agent) and re.fullmatch(r"[^\s/]+/[^\s/]+", agent), "执行者需写工具/角色")
    require(_line(summary) and len(summary) <= 80, "摘要需为单行且不超过 80 字符")
    return LogRecord(time, agent, summary, obj.get("project"), obj.get("section"), tuple(obj.get("skills", [])))


def archive_path(path: Path) -> Path:
    require(path.suffix.lower() == ".jsonl" and not path.stem.lower().endswith("-archive"),
            "请使用活动的 .jsonl 文件，归档不可写入或再次归档")
    return path.with_name(("log" if path.stem.lower() == "log" else path.stem) + "-archive.jsonl")


def log_entry(path: Path, agent: str, summary: str, *, project: str, section=None, skills=(), write=False) -> str:
    """只追加单行。校验路径与末字节，不重读历史。"""
    archive_path(path)
    entry = dict(v=2, time=datetime.now().astimezone().isoformat(timespec="seconds"), project=project,
                 agent=agent, section=section, skills=list(skills), summary=summary)
    text = json.dumps(entry, ensure_ascii=False, separators=(",", ":"))
    raw = (text + "\n").encode("utf-8")
    parse_log(raw)
    require(local(path).is_file(), "请先核对已绑定的 Log 文件")
    if not write:
        return text
    flags = os.O_RDWR | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "r+b", buffering=0) as stream:
        if stream.seek(0, os.SEEK_END):
            stream.seek(-1, os.SEEK_END)
            require(stream.read(1) == b"\n", "Log 末行缺少换行，未追加")
        stat = os.fstat(stream.fileno())
        require(stat.st_nlink == 1 and os.path.samestat(stat, path.stat()), "Log 有硬链接或已切换，请核对后再写")
        require(stream.write(raw) == len(raw), "Log 写入不完整，请先检查末行")
    return "已追加 1 行 Log v2"


def check_log(path: Path) -> str:
    count = legacy = 0
    require(local(path).is_file(), "请指定已有的日志文件")
    with path.open("rb") as source:
        while True:
            line = source.readline(MAX_LINE + 1)
            if not line:
                break
            count += 1
            try:
                legacy += parse_log(line).project is None
            except ValueError as exc:
                raise ValueError(f"Log L{count} · {exc}") from exc
    return f"Log 格式通过，共 {count} 行，v2 {count-legacy} 行，旧版 {legacy} 行"


def _partition(source, keep_v2, old=None, new=None):
    legacy = current = size = 0
    for number, raw in enumerate(source, 1):
        # 历史摘要可能超长。只检查旧账的结构，逐字节保留，不猜测项目。
        try:
            obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
            if isinstance(obj, dict) and list(obj) == LEGACY:
                legacy += 1
                size += len(raw)
                target = old
            else:
                parse_log(raw)
                current += 1
                target = new
        except (ValueError, RecursionError):
            raise ValueError(f"第 {number} 行无法识别，未归档") from None
        if target is not None:
            target.write(raw)
    require(legacy, "没有可归档的三字段旧记录")
    require(keep_v2 or not current, f"包含 {current} 行 v2，请加 --keep-v2 保留在原路径后重新预览")
    return legacy, size, current


def archive_log(path: Path, *, write=False, keep_v2=False) -> str:
    """旧行和保留行分别暂存。归档独占创建，原文件在最后一步才被原子替换。"""
    path = local(path).resolve(strict=True)
    dest = archive_path(path)
    require(path.is_file() and not local(dest).exists(), "请选择普通文件，已有归档不能覆盖")
    initial = path.stat()
    require(initial.st_nlink == 1 and initial.st_size, "仅可归档非空、无硬链接的旧日志")
    root = next((p for p in path.parents if (p/".git").exists()), path.parent)
    _ignored(root, {"原日志": path.relative_to(root), "归档": dest.relative_to(root)})

    def summary(legacy, size, current):
        return f"{path.name} → {dest.name}，{legacy} 行，{size} 字节。原路径保留 {current} 行 v2。"

    if not write:
        with path.open("rb") as source:
            return "预览 · " + summary(*_partition(source, keep_v2)) + "切换时请暂停所有共用者写入。"

    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".ratoon-cutover-") as tmp:
        archive, active = Path(tmp)/"old", Path(tmp)/"new"
        with path.open("rb") as source, archive.open("xb") as old, active.open("xb") as new:
            counts = _partition(source, keep_v2, old, new)
            for stream in (old, new):
                stream.flush()
                os.fsync(stream.fileno())
        for file in (archive, active):
            file.chmod(initial.st_mode & 0o666)
        os.link(archive, dest)
        try:
            now = local(path).stat()
            require(os.path.samestat(initial, now) and now.st_nlink == 1
                    and (initial.st_size, initial.st_mtime_ns) == (now.st_size, now.st_mtime_ns),
                    "日志已变化，请重新预览")
            os.replace(active, path)
        except BaseException:
            if dest.exists() and dest.samefile(archive):
                dest.unlink()
            raise
    return "已归档 · " + summary(*counts)
