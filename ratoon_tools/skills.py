"""04 §2–4。校验登记和触发列，不读历史包，不写个人库。"""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Union

from . import ROOT, block, filled, local, require
from .sections import GROUPS, _body_lines

COLUMNS = ("名称", "状态", "用途与触发", "版本", "来源", "适用领域", "依赖", "用过的项目", "覆盖/替代", "最近变更")
STATES = ("候选", "生效", "停用")
NAME = re.compile(r"[a-z0-9-]+")


@dataclass(frozen=True)
class SkillRef:
    name: str
    version: str


@dataclass(frozen=True)
class Reuse:
    skill: SkillRef
    independence: Literal["独立", "同一任务", "未确定"]
    accepted: bool
    used_for_key_steps: bool
    evidence_ref: str


@dataclass(frozen=True)
class Approval:
    skill: SkillRef
    purpose: Literal["认可方法作默认", "同意试用", "同意修订", "接受成品"]
    decision_ref: str


def _task_key(ref: str) -> str:
    """归一标识，不打开文件。兼容旧记录中的任务/验收写法。"""
    ref = unicodedata.normalize("NFKC", ref).partition("#")[0].replace("\\", "/").strip()
    parts = [part.strip() for part in ref.split("/")]
    if not all(filled(part) and part not in {".", ".."} for part in parts) or re.match(r"^[a-zA-Z]:", ref):
        return ""
    if len(parts) > 1 and parts[-1].removesuffix(".md") in ("验收", "凭", "证据", "留痕与凭"):
        parts.pop()
    # 03 §4 同一节可从待办移到完成、归档，标题也可修改。
    section = re.fullmatch(r"([0-9]{3})(?:-.+)?\.md", parts[-1], re.I)
    if section:
        if len(parts) >= 3 and parts[-3] == "40_节" and parts[-2] in GROUPS:
            del parts[-3:-1]
        parts[-1] = section[1]
    return "/".join(parts)


def eligible(current: SkillRef, basis: Union[Reuse, Approval], *, conflict: bool, source: str = "") -> bool:
    """调用方提供经核实的候选、依据和冲突信息。只判断资格，不推断授权。"""
    if conflict or not NAME.fullmatch(current.name) or not filled(current.version) or current != basis.skill:
        return False
    if isinstance(basis, Approval):
        return basis.purpose == "认可方法作默认" and filled(basis.decision_ref)
    origin, evidence = _task_key(source), _task_key(basis.evidence_ref)
    if source and (not origin or "/" in origin and "/" not in evidence):
        return False
    return (basis.independence == "独立" and basis.accepted is True
            and basis.used_for_key_steps is True and bool(evidence)
            and evidence != origin and not ("/" in origin and evidence.startswith(origin + "/")))


def _basis(path: Path) -> Union[Reuse, Approval]:
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "依据有重复字段")
        return data

    try:
        data = json.loads(local(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except (OSError, ValueError, RecursionError):
        raise ValueError("需可读的 UTF-8 JSON 依据，不可有重复字段或使用符号链接") from None
    require(isinstance(data, dict) and all(
        isinstance(v, bool) if k in ("accepted", "used_for_key_steps") else isinstance(v, str)
        for k, v in data.items()), "依据应为对象，验收与关键步骤用布尔值，其余字段用字符串")
    try:
        ref = SkillRef(data.pop("name"), data.pop("version"))
        return Approval(ref, **data) if "purpose" in data else Reuse(ref, **data)
    except (KeyError, TypeError):
        raise ValueError("依据应含名称、版本和一套完整的用户认可或独立复用字段") from None


def metadata(text: str) -> dict[str, str]:
    """支持模板使用的单行标量。其他 YAML 结构交给完整解析器复核。"""
    front, sep, _ = text.partition("\n---\n")
    require(bool(sep) and front.startswith("---\n"), "缺少 YAML 头")
    data = {}
    for number, line in enumerate(front.splitlines()[1:], 2):
        if not line.strip() or line.startswith("#"):
            continue
        pair = re.fullmatch(r"([\w-]+):[ \t]+(.+)", line)
        if not pair:
            raise ValueError(f"YAML L{number} 需单行字段，请用完整 YAML 解析器复核")
        key, value = pair[1], pair[2].strip()
        require(key not in data and bool(value), f"YAML L{number} 字段重复或为空")
        if value.startswith('"'):
            value = json.loads(value)
        elif value.startswith("'"):
            require(bool(re.fullmatch(r"'(?:[^']|'')*'", value)), "单引号字符串不完整")
            value = value[1:-1].replace("''", "'")
        else:
            require(value[0] not in "|>!&*{[#%" and ": " not in value and " #" not in value,
                    f"YAML L{number} 超出单行文本范围，请用完整 YAML 解析器复核")
        data[key] = value
    require(bool(NAME.fullmatch(data.get("name", ""))), "Skill 名称缺失或不合规")
    require(bool(data.get("description", "").strip()), "缺少 description")
    return data


def skill(path: Path, *, template: bool = False) -> tuple[str, bool]:
    text = local(path).read_text(encoding="utf-8-sig")
    try:
        meta = metadata(text)
        require(template or meta["name"] == path.parent.name, "name 与目录不符")
        require("\n## 使用后反馈\n" in text, "缺少使用后反馈")
        feedback = block(ROOT / "04-领域与技能库.md", "## 使用后反馈")
        return meta["description"], text.rstrip().endswith(feedback.rstrip())
    except ValueError as exc:
        raise ValueError(f"{path.parent.name}/SKILL.md · {exc}") from exc


def check_headings(path: Path, label: str) -> None:
    lines = list(_body_lines(iter(path.read_text(encoding="utf-8-sig").splitlines())))
    for key in ("何时使用", "不适用", "步骤", "验证", "边界与依赖", "使用后反馈"):
        require(lines.count("## " + key) == 1, f"{label} 章节缺失或重复 · {key}")


def cells(line: str) -> list[str]:
    parts = re.split(r"(?<!\\)\|", line.strip().removeprefix("|").removesuffix("|"))
    return [part.strip().replace(r"\|", "|") for part in parts]


def registry(source: str) -> dict[str, dict[str, str]]:
    lines = source.splitlines()
    start = next((i for i, s in enumerate(lines) if s.startswith("|")), -1)
    require(0 <= start < len(lines)-1, "找不到 Skill 索引表")
    keys = cells(lines[start])
    require(set(COLUMNS) <= set(keys) and len(set(keys)) == len(keys), "索引缺列或重复列")
    rule = cells(lines[start+1])
    require(len(rule) == len(keys) and all(re.fullmatch(r":?-{3,}:?", x) for x in rule),
            "索引表分隔行错误")
    entries = {}
    for i, line in enumerate(lines[start+2:], start+3):
        if line.startswith("## "):
            break
        if not line.strip():
            continue
        values = cells(line)
        require(len(values) == len(keys), f"索引 L{i} 列数不符")
        item = dict(zip(keys, values))
        name = item["名称"]
        require(bool(NAME.fullmatch(name)) and name not in entries, f"索引 L{i} 名称无效或重复")
        require(item["状态"] in STATES, f"索引 L{i} 状态无效")
        require(all(item[key] for key in COLUMNS), f"索引 L{i} 有空字段，确无内容请填无")
        entries[name] = item
    return entries


def check_promotion(base: Path, name: str, proof: Path) -> str:
    """只校验指定候选和已核实的声明。引用仅作标识，不读取其指向的文件。"""
    require(bool(NAME.fullmatch(name)), "Skill 名称不合规")
    basis = _basis(proof)
    try:
        entries = registry(local(local(base) / "索引.md").read_text(encoding="utf-8-sig"))
        item = entries.get(name, {})
        require(item.get("状态") == "候选", "该 Skill 未登记为候选")
        package = local(local(base / "候选") / name)
        desc, _ = skill(package / "SKILL.md")
        require(desc == item["用途与触发"], "用途与触发和 description 不一致")
        locations = [local(base / state) for state in ("生效", "停用")]
        domains = local(base.parent / "领域")
        if domains.exists():
            locations.extend(local(local(d) / "技能") for d in domains.iterdir() if d.is_dir())
        conflict = any(local(location / name).exists() for location in locations)
    except OSError:
        raise ValueError("无法核对索引、候选包或同名目录") from None
    current = SkillRef(name, item["版本"])
    require(eligible(current, basis, conflict=conflict, source=item["来源"]),
            "个人库或内置 Skill 同名冲突" if conflict else "名称、版本或转正依据不符合条件")
    return "按所提供的声明符合转正条件，未核实事实、未更改技能库"


def check_library(base: Path) -> str:
    index = local(local(base) / "索引.md")
    if not index.exists():
        require(not base.exists() or not any(p for p in base.iterdir() if not p.name.startswith(".")),
                "个人库已有内容但缺少索引.md")
        return "个人库尚未初始化，未创建文件"
    entries = registry(index.read_text(encoding="utf-8-sig"))
    seen = set()
    variants = 0
    for state in STATES:
        directory = local(base / state)
        if not directory.exists():
            continue
        for package in sorted(directory.iterdir()):
            if package.name.startswith(".") or not local(package).is_dir():
                continue
            name = package.name
            require(name in entries and name not in seen, f"{name} 未登记或目录重复")
            require(entries[name]["状态"] == state, f"{name} 目录与状态不符")
            desc, current = skill(package / "SKILL.md")
            require(desc == entries[name]["用途与触发"], f"{name} 用途与触发和 description 不一致")
            variants += int(not current)
            seen.add(name)
    missing = sorted(set(entries) - seen)
    if missing:
        raise ValueError(f"找不到 {missing[0]} 对应的包")
    return f"个人库 {len(seen)} 项登记与触发列一致，{variants} 项反馈措辞与新模板不同（仅提示）"
