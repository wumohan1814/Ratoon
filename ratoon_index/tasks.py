"""Explicit user actions on project sections. Never move files or invent missing evidence."""
import re
from dataclasses import dataclass
from pathlib import Path

from ratoon_tools import local, require
from ratoon_tools.inbox import revision, section_rows
from ratoon_tools.project import _bindings, _version
from ratoon_tools.sections import NOTICE, _body_lines, inventory, lock, parse_header, render_index
from .catalog import scope, text
from .changes import existing, publish

ACTIONS = {
    "accept": ("验收通过", "待收尾", "用户已验收"),
    "changes": ("退回修改", "进行中", "未形成"),
    "decide": ("记录拍板", "进行中", "未形成"),
    "review": ("标为待验收", "待验收", "成品待验"),
    "ask": ("标为等拍板", "等拍板", "未形成"),
    "todo": ("移回待办", "待办", "未形成"),
    "start": ("设为进行中", "进行中", "未形成"),
    "external": ("等待外部", "等外部", "未形成"),
}


def bound_project(data, config, known):
    p = Path(data["project"])
    require(str(p) in known and p.is_absolute() and scope(p).resolve(strict=True) == p,
            "项目不在本次扫描范围内，请刷新")
    root, _ = _bindings(p)
    _version(root, Path(config["root"]))
    return p


def pick(project, selection):
    require(isinstance(selection, list) and 1 <= len(selection) <= 999, "请选择同一项目的节")
    rows = section_rows(project, [])
    picked = []
    seen = set()
    for item in selection:
        number = item["number"]
        matches = [r for r in rows if r["number"] == number]
        require(len(matches) == 1 and number not in seen, "节号不存在或重复，请先核对")
        seen.add(number)
        row = matches[0]
        require(row["rev"] == item["rev"], f"节 {number} 已变化，请刷新后重试")
        picked.append(row)
    return picked


def details(data, config, known):
    project = bound_project(data, config, known)
    row, = pick(project, [data])
    result, heading = {}, ""
    for line in _body_lines(iter(text(Path(row["file"])).splitlines())):
        if line.startswith("#"):
            heading = re.split("[（(]",line.lstrip("# ").strip())[0]
        elif heading in ("期望形态", "方案取舍", "留痕与凭", "用户结论") and "{{" not in line:
            if heading not in result:
                result[heading] = ""
            if len(result[heading]) < 600:
                result[heading] = (result[heading] + "\n" + line).strip()[:600]
    return result


def rewrite(raw, row, action, note, time):
    label, status, delivery = ACTIONS[action]
    if row["status"] == "完成":
        require(row["queue"] == "记录冲突" and action == "accept", "已完成的节只可核对既有验收冲突")
        status = "完成"
    if row["queue"] == "待收尾":
        require(action == "changes", "已验收的节只能退回修改")
    if action == "external":
        require(len(note) <= 60 and not re.search("[（）]", note), "外部事项请用不含全角括号的 60 字以内短语")
        status = f"等外部（{note}·自 {time[5:10]}）"
    if action in ("start", "todo", "external", "decide", "ask") and row["queue"] != "待验收":
        delivery = row["delivery"] or "未形成"
    src = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in src else "\n"
    lines = src.splitlines(keepends=True)
    stop = next((i for i,s in enumerate(lines) if s.startswith("## ")), len(lines))
    def position(key):
        hits = [i for i,s in enumerate(lines[:stop]) if s.startswith(key+"：")]
        require(len(hits) <= 1, f"{key} 重复")
        return hits[0] if hits else None
    pos = position("状态")
    require(pos is not None and pos < 24, "找不到可更新的节头")
    updates = {"状态": status, "交付状态": delivery, "请用户确认": note if action in ("ask","review") else "",
               "用户反馈": f"{time} · {label}" + (f" · {note}" if note else "")}
    missing = []
    for key, value in updates.items():
        idx = position(key)
        if idx is not None:
            lines[idx] = f"{key}：{value}{nl}" if value else ""
        elif value:
            missing.append(f"{key}：{value}{nl}")
    if missing:
        if not lines[pos].endswith("\n"):
            lines[pos] += nl
        lines[pos+1:pos+1] = missing
    if action in ("accept", "changes"):
        verdict = "通过" if action == "accept" else "待改"
        record = f"{verdict}（{time} · 用户在 Index 确认）"
        heads = [i for i,s in enumerate(lines) if s.rstrip() == "## 用户结论"]
        require(len(heads) <= 1 and len(heads) == list(_body_lines(iter(lines))).count("## 用户结论"),
                "用户结论标题有歧义，请先核对")
        if heads:
            lines[heads[0]] = f"## 用户结论{nl}{record}{nl}{nl}### 此前记录{nl}"
        else:
            lines.append(f"{nl}## 用户结论{nl}{record}{nl}")
    history = f"{nl}## 用户操作 · {time}{nl}- {label}" + (f" · {note}" if note else "")
    history += f"{nl}- 原状态 · {row['status']} / {row['delivery'] or '未填写'}{nl}"
    if row["prompt"]:
        history += f"- 原问题 · {row['prompt']}{nl}"
    lines.append(history)
    new = "".join(lines)
    header = parse_header(iter(new.splitlines()), Path(row["file"]).parent.name, legacy=True)
    require(header.status == status, "未能写入节头")
    return new.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"), header, delivery


@dataclass
class TaskPlan:
    project: Path
    changes: dict
    summary: dict

    def apply(self):
        applied = []
        try:
            for path, (before, after) in self.changes.items():
                publish(path, before, after)
                applied.append(path)
        except Exception as exc:
            failed = []
            for path in reversed(applied):
                before, after = self.changes[path]
                try:
                    publish(path, after, before)
                except (ValueError, OSError, RuntimeError):
                    failed.append(path.name)
            if failed:
                raise ValueError("并发更改，需核对 " + "、".join(failed)) from exc
            raise


def task_plan(data, config, known, time):
    project = bound_project(data, config, known)
    action, note = data["action"], data.get("note","")
    require(action in ACTIONS, "未知的节操作")
    require(isinstance(note,str) and len(note) <= 320 and not re.search(r"[\x00-\x1f\x7f\u2028\u2029]|<!--|-->",note),
            "请使用不含换行或注释的 320 字以内说明")
    note = note.strip()
    require(note or action not in ("decide","changes","ask","external"), "请写明决定、修改意见或需要确认的事项")
    selected = pick(project, data["items"])
    require(len(selected) == 1 or action not in ("decide","ask"), "请逐项拍板，避免混用决定")
    base = project/"40_节"
    changes, headers, rows = {}, {}, []
    for row in selected:
        path = Path(row["file"])
        raw = existing(path)
        require(raw and path.stat().st_nlink == 1 and revision(path) == row["rev"], "节文件有变化或存在硬链接")
        new, header, delivery = rewrite(raw,row,action,note,time)
        changes[path] = (raw,new)
        headers[path] = header
        rows.append(dict(number=row["number"],title=row["title"],before=row["queue"],
                         status=header.status,delivery=delivery))
    target = base/"索引.md"
    message = "项目尚无节索引，交由 Agent 收尾时生成。"
    if target.exists() or target.is_symlink():
        try:
            previous = existing(target)
            require(previous and target.stat().st_nlink == 1 and
                    previous.decode("utf-8-sig").partition("\n")[0].strip() in (NOTICE,"> "+NOTICE),
                    "手写索引或非常规索引")
            files = inventory(project)
            updated = render_index(files, legacy=True, replacements=headers).encode()
            if updated != previous:
                changes[target] = (previous,updated)
            message = "同步更新生成的节索引。" if target in changes else "节索引无需改动。"
        except (ValueError,OSError,RuntimeError) as e:
            message = f"保留原索引，请 Agent 核对后重建。{e}"
    return TaskPlan(project, changes, dict(label=ACTIONS[action][0],rows=rows,note=note,index=message))


def apply_tasks(previous, data, config, known, time):
    require(bound_project(data,config,known) == previous.project, "项目绑定已变化")
    with lock(local(previous.project / "40_节")):
        require(task_plan(data, config, known, time) == previous, "节或索引已变化，请重新预览")
        previous.apply()
