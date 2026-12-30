"""离线采集和比较。只读明确指定的文件，不加载项目代码。"""
import hashlib
import json
import math
import os
import re
from statistics import median

from . import filled, require
from .frozen import _read


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "JSON 字段重复")
        result[key] = value
    return result


def _number(token):
    number = float(token)
    if number == 0:
        require(not re.search("[1-9]", token.lower().partition("e")[0]), "样本过小，不能舍入为零")
    return number


def _load(path):
    with _read(path.parent, path.name) as stream:
        raw = stream.read(1024*1024 + 1)
    require(len(raw) <= 1024*1024, "报告超过 1 MiB")
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_float=_number)
    except RecursionError:
        raise ValueError("JSON 嵌套过深") from None
    require(isinstance(value, dict), "需要 JSON 对象")
    return value


def _label(value):
    return isinstance(value, str) and filled(value) and value == value.strip() and value.isprintable()


def _evidence(data):
    require(set(data) == {"conditions", "samples", "checks"}, "需提供 conditions、samples、checks")
    require(_label(data["conditions"]), "请注明样本、环境和测试口径")
    for key in ("samples", "checks"):
        require(isinstance(data[key], dict) and all(_label(k) for k in data[key]), "指标或检查名无效")
    for values in data["samples"].values():
        require(isinstance(values, list) and values and all(type(n) in (int, float)
                and (n == 0 or 1e-100 <= n < 1e100) and math.isfinite(n) for n in values), "样本须为有限非负数列表")
    require(all(v in ("pass", "fail", "unknown") for v in data["checks"].values()), "检查状态无效")


def _identity(stream):
    info = os.fstat(stream.fileno())
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def benchmark(root, files, evidence):
    require(root.is_dir() and not root.is_symlink(), "请指定本地项目目录")
    data = _load(evidence)
    _evidence(data)
    entries = {}
    for name in files:
        parts = name.split("/")
        require(_label(name) and not re.search(r'[\\:*?"<>|\x00-\x1f]', name)
                and all(p and not p.startswith(".") and not p.endswith((".", " "))
                        and p.casefold() not in ("_backup", "_archive") for p in parts),
                "请用项目内普通相对路径，使用 / 分隔，勿含隐藏目录或重复路径")
        with _read(root, name) as stream:
            info = _identity(stream)
            require(info[:2] not in entries, "重复计量同一文件")
            digest = hashlib.sha256()
            size = lines = 0
            last = b""
            for chunk in iter(lambda: stream.read(65536), b""):
                size += len(chunk)
                lines += chunk.count(b"\n")
                digest.update(chunk)
                last = chunk[-1:]
            require(_identity(stream) == info and info[2] == size, "计量时文件变化")
        entries[info[:2]] = dict(path=name, bytes=size, lines=lines + int(last not in (b"", b"\n")),
                                 sha256=digest.hexdigest())
    require(entries or data["checks"] or data["samples"], "没有可计量的数据")
    return json.dumps(dict(schema=1, files=list(entries.values()), **data),
                      ensure_ascii=False, indent=2, allow_nan=False)


def _report(path):
    data = _load(path)
    schema = data.pop("schema", None)
    require(type(schema) is int and schema == 1, "报告版本不支持")
    files = data.pop("files", None)
    require(isinstance(files, list), "缺文件清单")
    _evidence(data)
    names = set()
    for entry in files:
        require(isinstance(entry, dict) and set(entry) == {"bytes","lines","sha256","path"}
                and _label(entry["path"]) and entry["path"] not in names
                and isinstance(entry["sha256"], str) and re.fullmatch("[0-9a-f]{64}", entry["sha256"])
                and all(type(entry[k]) is int and 0 <= entry[k] < 10**30 for k in ("bytes","lines")),
                "文件计量记录无效")
        names.add(entry["path"])
    require(files or data["checks"] or data["samples"], "空报告")
    metrics = {f"{k} 中位数": median(v) for k,v in data["samples"].items()}
    if files:
        metrics.update({key: sum(f[key] for f in files) for key in ("bytes", "lines")})
    return data["conditions"], names, metrics, data["checks"]


def compare(paths):
    condition, names, metrics, checks = _report(paths[0])
    out = [f"基准 {paths[0].name} · {condition} · 数值按原单位，变化相对基准"]
    for path in paths[1:]:
        other, scope, values, results = _report(path)
        out.append(f"\n方案 {path.name}")
        if other != condition:
            out.append(f"不可比 · 声明条件不同 · {other}")
            continue
        if names != scope:
            out.append("文件范围不同，字节及行数不可比 · " + "、".join(sorted(names ^ scope)))
        for k in sorted(metrics.keys() | values.keys()):
            if k in ("bytes","lines") and scope != names:
                continue
            if k not in metrics or k not in values:
                out.append(f"{k} · {'基准' if k not in metrics else '方案'}缺测")
                continue
            a, b = metrics[k], values[k]
            change = f"{(b-a)/a:+.2%}" if a else "基准为零，无百分比"
            out.append(f"{k} · {a} → {b} · {change}")
        if checks.keys() != results.keys():
            out.append("检查集合不同，整体不可比")
        if not checks and not results:
            out.append("没有检查证据")
        for k in sorted(checks.keys() | results.keys()):
            before, after = checks.get(k, "缺测"), results.get(k, "缺测")
            if before == after == "pass":
                continue
            warning = "回归 · " if (before, after) == ("pass", "fail") else ""
            out.append(f"{warning}{k} · {before} → {after}")
        out.append(f"两侧均通过 {sum(checks[k] == results[k] == 'pass' for k in checks.keys() & results.keys())} 项")
    return "\n".join(out + ["仅据提供的样本和检查记录比较，未判定功能等价或用户验收。"])
