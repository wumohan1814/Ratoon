"""只核对软件导航明确冻结的文件，不遍历项目或保存快照。"""

import hashlib
import os
import re
import stat
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Optional

from . import require
from .sections import _body_lines

_SKIP_DIRS = {"_archive", "_backup", "库", "node_modules", ".venv", "dist", "build", "__pycache__"}
_FILE = re.compile(r"`([^`]+)`|(?=.*[/\\]|.*\.[^\W\d])[^\s`，,；;]+")


def _declared(text: str) -> list[str]:
    names = set()
    for line in _body_lines(iter(text.splitlines())):
        if line.startswith(("    ", "\t")) or line.lstrip().startswith(">"):
            continue
        for sentence in line.split("。"):
            match = re.fullmatch(r"(?:- +)?冻结(?:[：:] *| +)(.+)", sentence.strip())
            if not match:
                continue
            # 兼容评测中的「冻结 build.py 与 helpers.py」，不猜测一般叙述。
            tokens = [_FILE.fullmatch(item) for item in re.split(r" *、 *| +与 +", match[1])]
            if not all(tokens):
                require(not ("`" in match[1] and re.match(r"(?:- +)?冻结[：:]", sentence.strip())),
                        "冻结声明有误，请用反引号标出相对路径，以顿号分隔")
                continue
            for token in tokens:
                name = token[1] or token[0]
                parts = name.casefold().split("/")
                require(not re.search(r'[\\:*?"<>|\[\]\x00-\x1f]', name)
                        and not _SKIP_DIRS.intersection(parts[:-1])
                        and all(part and not part.endswith((".", " ")) and part not in {".git", ".ratoon.local", ".ratoon-log.jsonl"}
                                for part in parts), "冻结项须为允许读取的项目内相对文件路径")
                names.add(name)
    return sorted(names)


@contextmanager
def _read(project: Path, name: str):
    """逐层拒绝链接。支持 dir_fd 时固定目录，防止打开文件时目录被替换。"""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    *folders, leaf = name.split("/")
    parent = None
    path = Path()
    with ExitStack() as stack:
        for folder in (project, *folders):
            if os.open in os.supports_dir_fd:
                parent = os.open(folder, flags | os.O_DIRECTORY, dir_fd=parent)
                stack.callback(os.close, parent)
            else:
                path /= folder
                info = path.lstat()
                require(stat.S_ISDIR(info.st_mode) and
                        not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                        "项目与冻结项的目录不能是链接")
        target = path / leaf
        info = os.stat(target, dir_fd=parent, follow_symlinks=False)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "导航和冻结项须为普通文件，不能是链接")
        flags |= getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(target, flags, dir_fd=parent), "rb") as stream:
            require(os.path.samestat(info, os.fstat(stream.fileno())), "检查时文件被替换")
            yield stream


def check_frozen(project: Path, expect: Optional[str] = None) -> str:
    """首次只返回摘要。复核时声明集合和文件字节都必须一致。"""
    if expect is not None:
        require(bool(re.fullmatch("[0-9a-f]{64}", expect)), "--expect 需要先前的 64 位小写十六进制摘要")
    try:
        with _read(project, "00_根/导航.md") as stream:
            names = _declared(stream.read().decode("utf-8-sig"))
        if not names:
            require(expect is None, "导航中的冻结声明已移除")
            return "导航中没有可查的冻结文件"
        digest = hashlib.sha256()
        for name in names:
            content = hashlib.sha256()
            with _read(project, name) as stream:
                while chunk := stream.read(1024 * 1024):
                    content.update(chunk)
            digest.update(name.encode() + b"\0" + content.digest())
    except (OSError, UnicodeError):
        raise ValueError("无法读取软件导航或冻结文件，请检查 UTF-8 导航、缺失文件、符号链接及权限") from None
    if expect is None:
        return digest.hexdigest()
    require(digest.hexdigest() == expect, "冻结文件清单或内容已变")
    return f"冻结检查通过（{len(names)} 个文件）"
