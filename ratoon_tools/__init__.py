"""Ratoon 的本地文件工具。只在调用时访问文件。"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def filled(value: str) -> bool:
    """只排除占位和明确的缺省值，不判断说明是否属实。"""
    missing = {"", "-", "—", "待填", "待补", "todo", "tbd", "无", "不适用", "未触发",
               "待验", "待验收", "未验收", "待验证", "未验证", "暂无", "n/a", "none"}
    return value.strip().casefold() not in missing and "{{" not in value and "}}" not in value


def block(path: Path, prefix: str, language: str = "markdown") -> str:
    """从协议取唯一的代码块，防止复制一份会过期的模板。"""
    source = path.read_text(encoding="utf-8")
    fence = "```"
    blocks = re.findall(rf"^{fence}{language}\n(.*?)^{fence}$", source, re.M | re.S)
    matches = [value for value in blocks if value.startswith(prefix)]
    require(len(matches) == 1, f"{path.name} 中应有唯一的 {prefix} 模板")
    return matches[0]


def local(path: Path) -> Path:
    require(not path.is_symlink(), f"不跟随符号链接 {path.name}")
    return path
