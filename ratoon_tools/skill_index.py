"""只改 Skill 索引首张登记表中的一行。文件读写由调用方负责。"""

from codecs import BOM_UTF8
from typing import Optional

from . import require
from .skills import COLUMNS, NAME, cells, registry


def _ending(line: str) -> str:
    return line[len(line.splitlines()[0]):]


def replace_entry(raw: bytes, name: str, row: Optional[dict[str, str]]) -> bytes:
    """原行保留扩展列，恢复已删除的行时允许补回归档列。传入 None 删除已有行。"""
    require(isinstance(raw, bytes), "索引应为 UTF-8 字节")
    require(isinstance(name, str) and bool(NAME.fullmatch(name)), "Skill 名称不合规")
    encoding = "utf-8-sig" if raw.startswith(BOM_UTF8) else "utf-8"
    source = raw.decode(encoding)
    entries = registry(source)
    lines = source.splitlines(keepends=True)
    header = next(i for i, line in enumerate(lines) if line.startswith("|"))
    keys = cells(lines[header])
    name_col = keys.index("名称")

    # 与 registry 一样跳过空行，新增行紧跟分隔行或最后一条登记。
    pos = header + 2
    for i, line in enumerate(lines[pos:], pos):
        if line.startswith("## "):
            break
        if not line.strip():
            continue
        if cells(line)[name_col] == name:
            pos = i
            break
        pos = i + 1

    if row is None:
        require(name in entries, "要删除的 Skill 未登记")
        del entries[name]
        del lines[pos]
    else:
        require(isinstance(row, dict) and set(COLUMNS) <= set(row) <= set(keys), "需完整登记字段，扩展列须与表头一致")
        require(all(isinstance(v, str) and (v.splitlines() == [v] or (not v and k not in COLUMNS))
                    for k, v in row.items()),
                "Skill 登记字段须为非空单行文本")
        require(row["名称"] == name, "登记名称与 Skill 名称不符")
        current = entries.get(name)
        item = dict.fromkeys(keys, "无") | row
        if current:
            item.update({k: v for k, v in current.items() if k not in COLUMNS})
        rendered = "| " + " | ".join(item[k].replace("|", r"\|") for k in keys) + " |"
        if current is None:
            ending = _ending(lines[pos - 1])
            # 文件原来没有末尾换行时，只在两行之间补分隔。
            lines.insert(pos, rendered + ending if ending else _ending(lines[header]) + rendered)
        elif current != item:
            lines[pos] = rendered + _ending(lines[pos])
        entries[name] = item

    result = "".join(lines)
    require(registry(result) == entries, "Skill 登记写入后无法按原值读回")
    return result.encode(encoding)
