"""列出分发给 Agent 的文本，或用 --check 核对已评审的清单。"""
import argparse
import csv
import hashlib
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASELINE = Path("evals/text-inventory.tsv")
HEADER = ["path", "bytes", "lines", "sha256"]


def regular(path):
    """索引仍可能列出工作区已删除或被软链替换的路径。"""
    current = ROOT
    for part in path.parts:
        current /= part
        if current.is_symlink():
            return False
    return current.is_file()


def distributed(path):
    if path.parts[0] in {"evals", "维护"} or {"库", "_backup", "_archive", ".ratoon.local"}.intersection(path.parts):
        return False
    if path.stem.endswith(".local") or path.name.startswith(("99_版本记录.md", "99_改动清单_", "99_提案_")):
        return False
    return (path.suffix.lower() in {".md", ".markdown", ".mdc"}
            or path.name in {".cursorrules", ".windsurfrules", ".clinerules", ".roorules"})


def inventory():
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    rows = {}
    for name in sorted(set(tracked.decode("utf-8").split("\0")) - {""}):
        path = Path(name)
        if distributed(path) and regular(path):
            # 文本模式将 CRLF 和 CR 统一为 LF，末行无换行也计一行。
            try:
                data = (ROOT / path).read_text(encoding="utf-8").encode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError(f"{name} 不是 UTF-8 文本") from exc
            rows[name] = len(data), len(data.splitlines()), hashlib.sha256(data).hexdigest()
    return rows


def baseline():
    if not regular(BASELINE):
        raise ValueError(f"缺少普通文件 {BASELINE}")
    rows = {}
    with (ROOT / BASELINE).open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, delimiter="\t", strict=True)
        if next(reader, None) != HEADER:
            raise ValueError(f"{BASELINE} 表头缺失或有误")
        for name, size, lines, digest in reader:
            if name in rows:
                raise ValueError(f"{BASELINE} 重复路径 {name}")
            rows[name] = int(size), int(lines), digest
    return rows


def change(old, new):
    return f"{old} → {new} 字节（{new - old:+d}）"


def check(old, new):
    for name in sorted(old.keys() | new.keys()):
        if old.get(name) != new.get(name):
            kind = "新增" if name not in old else "删除" if name not in new else "修改"
            print(kind, name, change(old.get(name, (0,))[0], new.get(name, (0,))[0]))
    before, after = (sum(row[0] for row in rows.values()) for rows in (old, new))
    print(f"合计 {len(old)} → {len(new)} 个文件，{change(before, after)}")
    if old != new:
        print(f"请复核变化后运行 python3 evals/text_inventory.py > {BASELINE}")
        return 1
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help=f"与 {BASELINE} 比较，有变化即失败")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        rows = inventory()
        if args.check:
            return check(baseline(), rows)
        writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        writer.writerow(HEADER)
        for name, record in rows.items():
            writer.writerow((name, *record))
    except (OSError, ValueError, csv.Error, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
