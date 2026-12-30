"""03 §4。索引只读节头，单节检查另核对完成记录。"""

import os
import re
import tempfile
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterator, Optional

from . import ROOT, block, filled, local, require

GROUPS = ("待办", "完成", "归档")
LIMITS = {"触发": 40, "结论": 80, "适用": 40, "不适用": 40}
NOTICE = "由 40_节/ 各节检索头汇总生成，勿手改；与节文件冲突以节文件为准；可随时删除重建。"


@dataclass(frozen=True)
class Section:
    number: int
    title: str
    status: str
    trigger: str
    outcome: str
    applies: str
    excludes: str


def filename(path: Path) -> tuple[int, str]:
    match = re.fullmatch(r"([0-9]{3})-(.+)\.md", path.name)
    if not match or match[1] == "000" or not match[2].strip():
        raise ValueError(f"{path.name} 应为 001 起的三位编号-标题.md")
    return int(match[1]), match[2]


def field(label: str, value: str, required: bool) -> str:
    value = value.strip()
    if not required and (not value or re.fullmatch(r"\{\{.*\}\}", value)):
        return ""
    cap = LIMITS[label]
    require(bool(value) and "{{" not in value and len(value) <= cap,
            f"{label} 未填或超过 {cap} 字")
    require(re.search(r"(?:^|\s)#\w", value) is None, f"{label} 含标签")
    return value


def parse_header(lines: Iterator[str], group: str, *, legacy: bool = False) -> Section:
    title = re.fullmatch(r"# 节 ([0-9]{3}) · (.+)", next(lines, "").rstrip())
    if not title or title[1] == "000" or not title[2].strip():
        raise ValueError("首行应为 # 节 001 · 标题")
    # 只允许标题下和状态前的空行，禁止用正文中的同名行补齐缺字段。
    header = []
    ended = False
    for line in lines:
        if line.startswith("状态："):
            status = line[len("状态："):].strip()
            break
        if not line.strip():
            ended = bool(header)
            continue
        require(not ended and len(header) < len(LIMITS), "检索头必须连续，之后应为状态行")
        header.append(line.rstrip())
    else:
        raise ValueError("缺少状态行")
    require(re.fullmatch(r"待办|进行中|等拍板|待验收|待用户验收|待收尾|等外部（[^（）]+）|完成", status) is not None,
            "状态应是单个有效值")
    if group in ("完成", "待办"):
        require((group == "完成") == (status == "完成"), "目录与完成状态不符")
    if legacy and not header:
        return Section(int(title[1]), title[2], status, "", "", "", "")
    require(len(header) == len(LIMITS), "应有连续四行检索头")
    values = []
    for label, line in zip(LIMITS, header):
        require(line.startswith(label + "："), f"检索头应为 {label}：")
        values.append(field(label, line[len(label)+1:], label == "触发" or status == "完成"))
    return Section(int(title[1]), title[2], status, *values)


def _body_lines(source: Iterator[str]) -> Iterator[str]:
    """代码示例和注释不能充当完成记录。仅识别模板的顶格字段。"""
    fence = ""
    commenting = False
    for raw in source:
        line = raw.rstrip()
        if fence:
            end = line.strip()
            if end.startswith(fence) and not end.strip(fence[0]):
                fence = ""
            continue
        if commenting:
            _, end, line = line.partition("-->")
            if not end:
                continue
            commenting = False
        # 注释放在声明后时，前面的冻结文件、索引或字段仍然有效。
        while "<!--" in line:
            before, _, tail = line.partition("<!--")
            _, end, after = tail.partition("-->")
            line = (before + after).rstrip()
            if not end:
                commenting = True
                break
        marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if marker:
            fence = marker[1]
        elif line:
            yield line


def _delivery_date(value: str) -> bool:
    # 兼容旧节的月日。缺年份时只核对月日范围，允许闰日。
    parts = re.fullmatch(r"(?:(\d{4})[-/年])?(\d{1,2})[-/月](\d{1,2})日?", value.strip())
    if not parts:
        return False
    try:
        date(int(parts[1] or 2000), int(parts[2]), int(parts[3]))
    except ValueError:
        return False
    return True


def _approved(verdict: str) -> bool:
    return (re.fullmatch(r"通过(?:[\s。！!，,：:（(].*)?", verdict) is not None
            and not re.search(r"待改|未验收|未通过|待验", verdict))


def _completion(source: Iterator[str]) -> None:
    evidence = ("实际交出了什么", "凭", "条件与产生方式", "未证明什么")
    values = {}
    headings = set()
    heading = ""
    for line in _body_lines(source):
        if re.match(r"^#{1,6}\s", line):
            heading = line
            if heading in ("## 留痕与凭", "## 用户结论"):
                require(heading not in headings, f"{heading} 重复")
                headings.add(heading)
            continue
        key, _, value = line.partition("：")
        if not heading:
            require(key != "状态", "状态重复")
            if key != "交付状态":
                continue
        elif heading == "## 留痕与凭" and key.startswith("- ") and key[2:] in evidence:
            key = key[2:]
        elif heading == "## 用户结论":
            key, value = "用户结论", line
        else:
            continue
        require(key not in values, f"{key} 重复，须单行填写")
        value = value.strip()
        require(filled(value) or (key == "未证明什么" and value == "无"), f"{key} 未填写")
        values[key] = value
    for key in ("交付状态", *evidence, "用户结论"):
        require(key in values, f"完成节缺少{key}")
    delivery, verdict = values["交付状态"], values["用户结论"]
    if delivery == "内部已核验":
        reason = re.fullmatch(r"不适用（内部核验·([^（）]+)）", verdict)
        require(reason is not None and filled(reason[1]) and reason[1].strip() != "原因",
                "内部已核验须写明用户结论不适用的原因")
    else:
        sent = re.fullmatch(r"已交付（([^（）·]+)·([^（）·]+)）", delivery)
        require(delivery == "用户已验收" or
                (sent is not None and filled(sent[1]) and _delivery_date(sent[2])),
                "完成节须已验收、已交付（渠道·日期）或内部已核验")
        require(_approved(verdict), "完成节需用户结论通过")


def _awaiting_review(source: Iterator[str]) -> None:
    deliveries = []
    heading = ""
    for line in _body_lines(source):
        if re.match(r"^#{1,6}\s", line):
            heading = line
        elif not heading:
            require(not line.startswith("状态："), "状态重复")
            if line.startswith("交付状态："):
                deliveries.append(line.partition("：")[2].strip())
        elif heading == "## 用户结论":
            require(not _approved(line.strip()), "成品待验与用户结论通过冲突")
    require(deliveries == ["成品待验"], "节头须有且仅有一行交付状态：成品待验")


def _before_decision(source: Iterator[str]) -> None:
    """只核对 03 模板里的检索记录，不能判定检索质量或方案是否获准。"""
    heading = ""
    levels, records = [], []
    for line in _body_lines(source):
        if re.match(r"^#{1,6}\s", line):
            heading = line
        elif not heading and line.startswith("强度："):
            levels.append(re.split(r"[|｜]", line.partition("：")[2], maxsplit=1)[0].strip())
        elif heading == "## 方法与复用" and line.startswith("- 外部检索凭据（中改及以上）："):
            records.append(line.partition("：")[2].strip())
    require(len(levels) == 1 and levels[0] in ("微改", "中改", "大改"), "节头须填写单一改动强度")
    if levels == ["微改"]:
        return
    require(len(records) == 1 and filled(records[0]), "方法与复用中须填写一行外部检索凭据")
    value = records[0]
    reason = re.fullmatch(r"(不适用|未检索)[：:]\s*(.*)", value)
    if reason:
        require(filled(reason[2]) and reason[2] not in ("原因", "原因与影响", "没有现成"),
                "外部检索凭据须说明原因，未检索还需说明影响")
        return
    inputs, _, finding = value.partition("→")
    parts = [p.strip() for p in re.split(r"[|｜]", inputs)]
    require(len(parts) == 3 and all(map(filled, parts)) and _delivery_date(parts[2]) and filled(finding),
            "按模板填写外部检索凭据，来源｜关键词｜日期 → 结果与取舍")


def check_section(path: Path, *, awaiting_review: bool = False, before_decision: bool = False) -> Section:
    """检查本节填写和状态一致性，不推断用户授权或证据真实性。"""
    require(not (awaiting_review and before_decision), "请分别检查方案和待验成品")
    return read_section(path, check_completion=True, awaiting_review=awaiting_review,
                        before_decision=before_decision)


def read_section(path: Path, *, legacy: bool = False, check_completion: bool = False,
                 awaiting_review: bool = False, before_decision: bool = False) -> Section:
    number, _ = filename(path)
    try:
        with local(path).open(encoding="utf-8-sig") as source:
            section = parse_header(source, path.parent.name, legacy=legacy)
            require(section.number == number, "标题与文件名编号不符")
            if before_decision:
                require(path.parent.name == "待办", "待拍板的节应在待办目录")
                _before_decision(source)
            elif awaiting_review:
                require(path.parent.name == "待办" and section.status != "待办", "应为待办目录内已推进的节")
                _awaiting_review(source)
            elif check_completion and section.status == "完成":
                _completion(source)
        return section
    except ValueError as exc:
        raise ValueError(f"{path.name} · {exc}") from exc


def inventory(project: Path) -> dict[int, Path]:
    base = local(project / "40_节")
    require(base.is_dir(), "找不到项目的 40_节/")
    result = {}
    for directory in [base / group for group in GROUPS] + [project / "_archive"]:
        if not local(directory).exists():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix != ".md" or path.name.startswith("."):
                continue
            if directory.name == "_archive" and not re.match(r"[0-9]{3}-", path.name):
                continue
            require(local(path).is_file(), f"{path.name} 不是普通文件")
            number, _ = filename(path)
            require(number not in result, f"节号 {number:03d} 重复，请先核对冲突")
            result[number] = path
    return result


def draft(number: int, title: str, trigger: str) -> str:
    require(1 <= number <= 999, "节号已超出 001–999，不能自动复用或扩位")
    require(bool(title.strip()) and not re.search(r'[/\\:*?"<>|\x00-\x1f]', title),
            "请使用可作文件名的单行标题")
    require(title.splitlines() == [title] and trigger.splitlines() == [trigger], "标题与触发应为单行")
    template = block(ROOT / "03-根与模板.md", "# 节 {{编号}}")
    values = {"触发": field("触发", trigger, True), "状态": "待办", "交付状态": "未形成"}
    lines = template.splitlines()
    lines[0] = f"# 节 {number:03d} · {title.strip()}"
    for i, line in enumerate(lines):
        key, sep, _ = line.partition("：")
        if sep and key in values:
            lines[i] = f"{key}：{values[key]}"
    parse_header(iter(lines), "待办")
    return "\n".join(lines) + "\n"


def render_index(files: dict[int, Path], legacy: bool = False, *, replacements=None) -> str:
    rows: dict[str, list[str]] = {group: [] for group in GROUPS}
    for number, path in sorted(files.items()):
        group = path.parent.name
        if group == "_archive":
            # 旧归档仅取文件名，绝不从原索引回填未知结论。
            _, title = filename(path)
            group, status, trigger, outcome = "归档", "归档", "", ""
        else:
            section = (replacements or {}).get(path) or read_section(path, legacy=legacy)
            title, status, trigger = section.title, section.status, section.trigger
            outcome = re.split(r"(?<=[。！？!?])|(?<=\.)(?=\s)", section.outcome, maxsplit=1)[0]
        cells = (f"{number:03d}", title, status, trigger or "—", outcome or "—")
        rows[group].append("| " + " | ".join(c.replace("\\", "\\\\").replace("|", "\\|") for c in cells) + " |")
    lines = ["> " + NOTICE]
    for group, data in rows.items():
        lines.extend(["", f"## {group}", "", "| 编号 | 标题 | 状态 | 触发 | 结论（首句） |",
                      "|---|---|---|---|---|", *data])
    return "\n".join(lines) + "\n"


@contextmanager
def lock(base: Path) -> Iterator[None]:
    guard = base / ".ratoon.lock"
    try:
        guard.mkdir()
    except FileExistsError as exc:
        raise ValueError(f"{base.name} 已锁定，确认无运行中的写入后再处理残留锁") from exc
    try:
        yield
    finally:
        guard.rmdir()


def publish(path: Path, text: str, previous: Optional[bytes]) -> None:
    """完整写好再发布。新文件禁止覆盖，已有索引变更时停止。"""
    fd, name = tempfile.mkstemp(dir=path.parent)
    pending = Path(name)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(text.encode("utf-8"))
        if previous is None:
            os.link(pending, path)
        else:
            require(local(path).read_bytes() == previous, "索引已被其他写入修改，请重试")
            pending.chmod(path.stat().st_mode & 0o777)
            os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def new(project: Path, title: str, trigger: str, write: bool = False) -> str:
    base = local(project / "40_节")
    with lock(base) if write else nullcontext():
        number = max(inventory(project), default=0) + 1
        text = draft(number, title, trigger)
        if not write:
            return text
        directory = local(base / "待办")
        directory.mkdir(exist_ok=True)
        target = directory / f"{number:03d}-{title.strip()}.md"
        publish(target, text, None)
        return f"已建待办 {target.name}\n"


def index(project: Path, *, write: bool = False, check: bool = False, legacy: bool = False) -> str:
    base = local(project / "40_节")
    with lock(base) if write else nullcontext():
        target = local(base / "索引.md")
        previous = target.read_bytes() if target.exists() else None
        text = render_index(inventory(project), legacy)
        if not check and not write:
            return text
        if previous == text.encode("utf-8"):
            return "索引一致\n"
        require(not check, "索引缺失或已过期，请预览后用 index --write 重建")
        if previous is not None:
            first = previous.decode("utf-8-sig").partition("\n")[0].strip()
            require(first in (NOTICE, "> " + NOTICE), "索引没有生成标记，保留原文件")
        publish(target, text, previous)
        return "已更新 40_节/索引.md\n"
