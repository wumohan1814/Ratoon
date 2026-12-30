"""只把包当作目录和字节处理，不解释或运行其中的文件。"""

import hashlib
import os
import shutil
import stat
from pathlib import Path

from . import local, require

_BLOCK = 1024 * 1024


def _entries(path: Path, parent=None):
    """先列目录，再按文件名字节序列出子项。支持目录描述符时逐层固定源目录。"""
    name = path if parent is None else path.name
    mode = os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    if stat.S_ISREG(mode):
        flags |= getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(name, flags, dir_fd=parent), "rb") as stream:
            require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "包内文件类型已变")
            yield path, mode, stream
        return
    require(stat.S_ISDIR(mode), f"包内不允许符号链接或特殊文件 {path.name}")
    yield path, mode, None
    folder = None
    if os.listdir in os.supports_fd:
        folder = os.open(name, flags | os.O_DIRECTORY, dir_fd=parent)
    try:
        for child in sorted(os.listdir(path if folder is None else folder), key=os.fsencode):
            yield from _entries(path / child, folder)
    finally:
        if folder is not None:
            os.close(folder)


def fingerprint(path: Path) -> str:
    """包含包根权限，忽略包根名称、时间戳和所有者。"""
    require(local(path).is_dir(), "包应为已有目录")
    digest = hashlib.sha256()
    for entry, mode, stream in _entries(path):
        # 路径不含 NUL，类型、权限及内容摘要定长，文件字节不会混入下一条路径。
        digest.update(b"D" if stream is None else b"F")
        digest.update(stat.S_IMODE(mode).to_bytes(2, "big"))
        digest.update(os.fsencode(entry.relative_to(path).as_posix()) + b"\0")
        if stream is not None:
            content = hashlib.sha256()
            while chunk := stream.read(_BLOCK):
                content.update(chunk)
            digest.update(content.digest())
    return digest.hexdigest()


def copy_package(src: Path, dest: Path) -> str:
    """只写全新目录。中途失败时由调用方清理临时副本。"""
    require(local(src).is_dir() and local(dest.parent).is_dir(), "源包和目标父目录应已存在")
    require(not local(dest).exists(), "包的目标路径已存在")
    parent = dest.parent.resolve(strict=True)
    require(not any(src.samefile(p) for p in (parent, *parent.parents)), "不能把包复制到自身内部")
    before = fingerprint(src)
    directories = []
    for entry, mode, stream in _entries(src):
        target = dest / entry.relative_to(src)
        if stream is None:
            target.mkdir(mode=0o700)
            directories.append((target, stat.S_IMODE(mode)))
        else:
            with target.open("xb") as output:
                shutil.copyfileobj(stream, output, _BLOCK)
                output.flush()
                if hasattr(os, "fchmod"):
                    os.fchmod(output.fileno(), stat.S_IMODE(mode))
                else:
                    local(target).chmod(stat.S_IMODE(mode))
    # 子项写完后再恢复目录权限，允许源目录只读。
    for target, permissions in reversed(directories):
        local(target).chmod(permissions)
    require(fingerprint(dest) == before == fingerprint(src), "复制期间源包或副本发生变化")
    return before
