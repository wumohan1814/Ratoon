"""从公开协议提取继续当前节所需的段落，保留段内示例。"""

import re

from . import ROOT, local, require

PARTS = {"01-需求链与节.md": ("2", "3.1", "3.5"),
         "02-证据与验收.md": ("1.1", "1.2"),
         "03-根与模板.md": ("6",)}
GUIDES = {
    "quick": {"00_协议.md": ("0.1",)},
    "quick-software": {"00_协议.md": ("0.1", "0.2")},
    "writing": PARTS,
    "review": {"04-领域与技能库.md": ("4.3", "5.1")},
    "software": {"领域/软件/README.md": ("4", "5"), **PARTS,
                 "01-需求链与节.md": ("2", "3.1", "3.4", "3.5")},
}


def _headings(lines):
    """识别协议的 ATX 标题，同时清除整行注释，避免输出停用的规则。"""
    fence = ""
    comment = False
    for i, line in enumerate(lines):
        if fence:
            if re.fullmatch(r" {0,3}" + fence + fence[0] + r"*\s*", line):
                fence = ""
            continue
        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if marker and not comment:
            fence = marker[1]
            continue
        if comment or line.lstrip().startswith("<!--"):
            comment = "-->" not in line
            lines[i] = ""
            continue
        heading = re.match(r" {0,3}(#{1,6})(?:\s+|$)", line)
        if heading:
            number = re.match(r"(\d+(?:\.\d+)*)\.?(?:\s|$)", line[heading.end():])
            yield i, len(heading[1]), number[1] if number else None
    require(not fence and not comment, "协议代码围栏或注释未闭合")


def _extract(text, label, number):
    lines = text.splitlines()
    headings = list(_headings(lines))
    hits = [(i, depth) for i, depth, key in headings if key == number]
    require(len(hits) == 1, f"{label} 应有唯一标题")
    start, level = hits[0]
    require(level == 2 + number.count("."), f"{label} 标题层级不符")
    if level > 2:
        parent = next((key for i, depth, key in reversed(headings) if i < start and depth < level), None)
        require(parent == number.rsplit(".", 1)[0], f"{label} 上级章节不符")
    stop = next((i for i, depth, _ in headings if i > start and depth <= level), len(lines))
    body = "\n".join(lines[start+1:stop]).strip()
    body = re.sub(r"(?m)^---\Z", "", body).rstrip()
    require(bool(body), f"{label} 正文为空")
    return f"来源 {label}\n{body}"


def guide(topic: str = "writing") -> str:
    require(topic in GUIDES, "未知选读范围")
    parts = []
    for name, numbers in GUIDES[topic].items():
        text = local(ROOT / name).read_text(encoding="utf-8-sig")
        if name == "00_协议.md":
            version = re.search(r"^> 版本 (v\d+\.\d+)｜", text, re.M)
            require(version is not None, "协议缺版本")
            parts.append("Ratoon " + version[1] + " · 先读项目 00_根/入口.md")
        label = "04" if topic == "review" else name
        parts.extend(_extract(text, f"{label} §{n}", n) for n in numbers)
    return "\n\n".join(parts)
