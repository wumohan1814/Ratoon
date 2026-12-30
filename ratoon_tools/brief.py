"""只读项目材料。只选显式节号，不沿 Markdown 链接扩大读取范围。"""
import re
import stat
from pathlib import Path

from . import filled, require
from .frozen import _read
from .inbox import queue
from .sections import _body_lines, filename, parse_header


def _directory(path):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT, "项目目录不能是链接")


def _catalog(root):
    base = root / "40_节"
    _directory(root)
    _directory(base)
    files = {}
    for group in ("待办", "完成"):
        directory = base / group
        try:
            _directory(directory)
        except FileNotFoundError:
            continue
        for path in directory.iterdir():
            if path.suffix != ".md" or path.name.startswith("."):
                continue
            number, _ = filename(path)
            require(number not in files, f"节号重复 · {number:03}")
            files[number] = path.relative_to(root).as_posix()
    return files


def _text(root, name, limit=8 * 1024 * 1024):
    with _read(root, name) as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "文件过大，请定点人工核对")
    return data.decode("utf-8-sig")


def _record(root, name):
    lines = _text(root, name).splitlines()
    section = parse_header(iter(lines), Path(name).parent.name, legacy=True)
    require(section.number == filename(Path(name))[0], "节头与文件名编号不一致")
    visible = list(_body_lines(iter(lines)))
    head = {}
    for line in visible:
        if line.startswith("## "):
            break
        key, sep, value = line.partition("：")
        if sep and key in ("交付状态", "请用户确认", "用户反馈"):
            require(key not in head, f"{key} 重复")
            head[key] = value.strip()
    return section, head, visible


def _quote(lines):
    # 不将复述、验收答案、标题、历史反馈混入独立任务。未知的子标题也截止。
    hits = [i for i, line in enumerate(lines) if line == "## 用户原话"]
    require(len(hits) == 1, "用户原话缺失或重复，不能自动提取")
    body = []
    for line in lines[hits[0]+1:]:
        require(not re.search(r"`{3}|~{3}|^\s*(?:>\s*)+#|^(?: {4}|\t)|> (?: {4}|\t)", line),
                "原话含嵌套结构，请人工检查盲验材料")
        if re.match(r"^\s*#", line):
            break
        body.append(line)
    quote = "\n".join(body)
    require(filled(quote) and len(quote) <= 4000, "用户原话空缺、未填或太长，需人工准备")
    return quote


def _excerpt(name, text, count):
    lines = text.splitlines()
    chosen = [(i, s) for i, s in enumerate(lines, 1) if s.strip()]
    out = [name + ("（节选，须回看原件）" if len(chosen) > count or any(
        len(s) > 180 for _, s in chosen[:count]) else "")]
    out.extend(f"{i} {s[:180]}" + ("…" if len(s) > 180 else "") for i, s in chosen[:count])
    return "\n".join(out)


def _context(root, name, section, head, lines, files):
    out = [f"{name} · {section.status}", *(f"{k}：{v}" for k, v in head.items())]
    for doc in ("00_根/入口.md", "99_状态/决策.md", "99_状态/已知问题.md", "00_根/导航.md"):
        try:
            text = _text(root, doc)
        except FileNotFoundError:
            out.append(doc + " · 缺失")
            continue
        if doc.endswith("入口.md"):
            out.append(_excerpt(doc, text, 60))
            continue
        # 只按显式节号找引用，不能从标题位置推断决定的新旧。
        refs = [f"{i} {s[:180]}" for i, s in enumerate(text.splitlines(), 1)
                if re.search(rf"(?<!\d){section.number:03}(?!\d)", s)
                or (doc.endswith("导航.md") and "冻结：" in s)]
        out.append(doc + " · 节号或冻结行（最多 5 行）\n" + ("\n".join(refs[:5]) or "未命中，按需查原件"))
    out.append(_excerpt(name + "（去代码与注释后行序）", "\n".join(lines), 45))
    for i, line in enumerate(lines):
        if line == "## 用户结论" and i >= 45:
            out.append("用户结论 · " + (lines[i+1][:180] if i+1 < len(lines) else "未填"))
            break
    mentions = {int(n) for n in re.findall(r"(?<!\d)(\d{3})-", "\n".join(lines))}
    refs = sorted((mentions & files.keys()) - {section.number})
    out.extend("相关节候选 · " + files[n] for n in refs[:8])
    out.append("摘录仅供定位，核对原节最新反馈与结论。方案变化查 01 §3，独验查 02 §3.1。")
    return "\n".join(out)


def brief(root, number, blind=False):
    files = _catalog(root)
    require(number in files, "未找到待办或完成节")
    name = files[number]
    section, head, lines = _record(root, name)
    if blind:
        require("## 我的复述" in lines and "## 用户原话" in lines
                and lines.index("## 我的复述") > lines.index("## 用户原话"),
                "原话区段缺少明确边界，请人工准备")
        return ("独立验证草稿 · 仅摘录用户原话，可能遗漏代码、注释和子标题。\n"
                "派发前核对原文、隐私和答案泄露，另附已确认约束与获准的成品版本。"
                "使用独立上下文，交回步骤、实见和未覆盖项。\n\n" + _quote(lines))
    return _context(root, name, section, head, lines, files)


def review(root, limit):
    require(1 <= limit <= 999, "范围须在 1 到 999 之间")
    files = _catalog(root)
    numbers = sorted(files, reverse=True)[:limit]
    out = [f"按节号倒序 {len(numbers)}/{len(files)} 节（非修改时间，不含归档）"]
    pending = returns = 0
    for number in numbers:
        section, head, lines = _record(root, files[number])
        kind = queue(section.status, head.get("交付状态", ""))
        pending += kind == "待验收"
        count = sum(line.startswith("## 用户操作 · ") and
                    re.fullmatch(r"- 退回修改(?: · .*)?", after) is not None
                    for line, after in zip(lines, lines[1:]))
        returns += count
        marker = f" · 退回 {count}" if count else ""
        out.append(f"#{number:03} {section.title} · {kind}{marker} · {section.outcome or '未填结论'}")
    out.append(f"成品待验 {pending} · Index 退回记录 {returns}（只计操作记录，不推断根因或方向）")
    return "\n".join(out)
