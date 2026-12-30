"""项目 Agent 和可选 Index 共用的节头分类，只读项目自己的节。"""
from itertools import islice
from pathlib import Path
import re

from . import local, require
from .sections import _approved, _body_lines, check_section, read_section

REVIEW = re.compile(r"成品待验|待(?:用户|本人)?验收|本人待验|待用户复验")


def queue(status, delivery):
    """旧节常同时写等拍板和成品待验。一次只分给一个待处理队列。"""
    review = status in ("待验收", "待用户验收") or bool(REVIEW.search(delivery))
    accepted = delivery == "用户已验收"
    if status == "完成":
        return "记录冲突" if review or delivery == "未形成" else "完成"
    if status == "待收尾" or accepted:
        return "待收尾" if accepted and not review else "记录冲突"
    if review:
        return "待验收"
    return status.partition("（")[0]


def revision(path):
    stat = local(path).stat()
    return f"{stat.st_ino}-{stat.st_size}-{stat.st_mtime_ns}"


def completed_queue(path, head):
    """只查当前用户结论，跳过代码、注释、操作历史及旧的验收意见。"""
    with path.open(encoding="utf-8-sig") as source:
        lines = _body_lines(source)
        for line in lines:
            if line != "## 用户结论":
                continue
            verdict = next(lines, "").strip()
            if (verdict and not verdict.startswith(("#", "{{")) and not _approved(verdict)
                    and re.search(r"待验|待.{0,12}验收|未验收|待改|未通过", verdict)):
                return "记录冲突"
            break
    if "验收通过" in head.get("用户反馈","") and head.get("交付状态") == "用户已验收":
        try:
            check_section(path)
        except ValueError:
            return "待收尾"
    return "完成"


def section_rows(project, issues):
    rows = []
    seen = set()
    base = local(project / "40_节")
    for group in ("待办", "完成"):
        directory = local(base / group)
        if not directory.exists():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix != ".md" or path.name.startswith("."):
                continue
            try:
                rev = revision(path)
                require(path.is_file() and path.stat().st_size <= 8*1024*1024, "请检查文件类型或大小")
                item = read_section(path, legacy=True)
                if item.number in seen:
                    issues.append(f"节号重复 · {item.number:03d}")
                seen.add(item.number)
                head = {}
                with path.open(encoding="utf-8-sig") as source:
                    for line in _body_lines(islice(source, 32)):
                        if line.startswith("## "):
                            break
                        label, sep, value = line.partition("：")
                        if sep and label in ("交付状态", "用户反馈", "请用户确认"):
                            require(label not in head, f"{label} 重复")
                            head[label] = value.strip()
                delivery = head.get("交付状态", "")
                kind = queue(item.status, delivery)
                if kind == "完成":
                    kind = completed_queue(path, head)
                require(revision(path) == rev, "节文件已变化，请刷新")
                rows.append(dict(number=f"{item.number:03d}", title=item.title, status=item.status,
                                 delivery=delivery, trigger=item.trigger, outcome=item.outcome,
                                 feedback=head.get("用户反馈",""), prompt=head.get("请用户确认",""),
                                 queue=kind, rev=rev, file=str(path), project=str(project)))
            except (OSError, ValueError, RuntimeError) as e:
                issues.append(f"{path.name} · {e}")
    return rows


def inbox(project: Path) -> str:
    require(not project.is_symlink() and local(project / "40_节").is_dir(), "请指定含 40_节 的项目目录")
    issues = []
    rows = section_rows(project.resolve(), issues)
    output = []
    for label in ("等拍板", "待验收", "待收尾", "记录冲突", "用户反馈"):
        if label == "用户反馈":
            items = [t for t in rows if t["feedback"] and t["queue"] in ("进行中", "待办")]
        else:
            items = [t for t in rows if t["queue"] == label]
        items.sort(key=lambda t: (bool(t["prompt"]), t["number"]), reverse=True)
        output.append(f"{label} {len(items)} 项")
        for item in items[:3]:
            detail = item["feedback"] if label in ("用户反馈", "待收尾") else item["prompt"] or item["outcome"]
            output.append(f'  #{item["number"]} {item["title"]}' + (f" · {detail}" if detail else ""))
        if len(items) > 3:
            output.append(f"  另有 {len(items)-3} 项")
    if issues:
        output.append(f"另有 {len(issues)} 处读取异常，请先核对 · {issues[0]}")
    return "\n".join(output)
