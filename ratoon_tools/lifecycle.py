"""04 §4–6。项目 Agent 提供判断与引用，本模块只核对和搬运本机文件。"""

import hashlib
import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from . import filled, local, require
from .packages import copy_package, fingerprint
from .sections import lock, publish
from .skill_index import replace_entry
from .skills import COLUMNS, NAME, STATES, Approval, SkillRef, _basis, check_headings, eligible, metadata, registry, skill

ACTIONS = {
    "add": "从库外完整包登记候选", "record": "回写用过的项目与合并后的结论",
    "promote": "按已核实的声明转正", "backup": "备份当前包和登记",
    "update": "按确认的改法升级完整包", "disable": "确认后停用个人版",
    "restore": "按用户要求恢复指定备份",
}
DECISIONS = {"update", "disable", "restore"}
ARCHIVE = re.compile(r"([A-Za-z0-9._-]+)-[0-9]{8}T[0-9]{12}Z-[a-f0-9]{16}")
VERSION = re.compile(r"v?[0-9]+(?:\.[0-9]+)*")


def arguments(parser):
    actions = parser.add_subparsers(dest="action", required=True)
    for action, help_text in ACTIONS.items():
        p = actions.add_parser(action, help=help_text, allow_abbrev=False)
        p.add_argument("name")
        if action in ("add", "update"):
            p.add_argument("package", type=Path, help="库外的同名目录")
            p.add_argument("--dependencies", help="默认沿用，新增默认无")
        if action == "add":
            p.add_argument("--source", required=True, help="来源任务引用")
            p.add_argument("--domain", required=True)
        if action in ("add", "record"):
            p.add_argument("--project", required=True)
        if action in ("add", "record", "update"):
            p.add_argument("--version", required=True, help="登记或实际使用的版本，升级时填新版本")
        if action == "promote":
            p.add_argument("proof", type=Path, help="04 §4.3 的本机声明 JSON")
        if action == "restore":
            p.add_argument("archive", help="历史目录下该技能的备份编号")
        if action in DECISIONS:
            p.add_argument("--decision", help="写入时必填，已核实的用户决定引用")
        if action in DECISIONS or action == "record":
            p.add_argument("--note", required=True, help="合并后的最近变更，含任务引用和未解决项")
        p.add_argument("--write", metavar="TOKEN", help="复核预览标记后写入，省略则只预览")


@dataclass(frozen=True)
class Item:
    row: dict[str, str]
    path: Path
    digest: str

    @property
    def state(self):
        return self.row["状态"]

    @property
    def label(self):
        return f'{self.state}@{self.row["版本"]}'


def _read(path, row, *, new=False):
    digest = fingerprint(path)
    description, current = skill(path / "SKILL.md")
    if new:
        require(current, "新包请按 04 §2 补齐使用后反馈")
        check_headings(path / "SKILL.md", "新包")
        row = dict(row, 用途与触发=description)
    else:
        require(row["用途与触发"] == description, "用途与触发和 description 不一致")
    return Item(row, path, digest)


def _builtin(root, name):
    domains = local(root / "领域")
    matches = []
    if domains.exists():
        for domain in domains.iterdir():
            if local(domain).is_dir():
                path = local(local(domain / "技能") / name)
                if path.exists():
                    matches.append(path)
    require(len(matches) <= 1, "多个领域有同名内置包")
    if not matches:
        return None
    path = matches[0]
    doc = local(path / "SKILL.md")
    require(doc.is_file(), "内置入口缺失")
    version = metadata(doc.read_text(encoding="utf-8-sig")).get("version")
    if not version:
        match = re.search(r"版本 (v\d+\.\d+)", (root / "00_协议.md").read_text(encoding="utf-8"))
        require(match is not None, "缺协议版本")
        version = match[1]
    source = f"{path.relative_to(root).as_posix()}@{version}"
    row = dict(名称=name, 状态="内置", 版本=version, 来源=source, 适用领域=path.parent.parent.name,
               依赖="无", 用过的项目="无", 最近变更="无", **{"覆盖/替代": "覆盖：" + source})
    return _read(path, row, new=True)


def _folder(base, state, name):
    return local(local(base / state) / name)


def _current(root, name, row):
    base = root / "库"
    present = [s for s in STATES if _folder(base, s, name).exists()]
    require(present == ([row["状态"]] if row else []), "同名包与登记不符或有重复")
    builtin = _builtin(root, name)
    if not row:
        return builtin
    if builtin:
        require(row["状态"] != "候选" and row["覆盖/替代"].startswith("覆盖：" + builtin.row["来源"].split("@")[0] + "@"),
                "与内置包同名，需先核实覆盖关系")
    return _read(_folder(base, row["状态"], name), row)


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _history(base, name):
    return _folder(base, "历史", name)


def _save(base, tmp, item, reason):
    name = item.row["名称"]
    manifest = _encode({"row": item.row, "digest": item.digest, "reason": reason})
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    version = re.sub("[^A-Za-z0-9._-]", "_", item.row["版本"])[:40]
    identifier = f"{version}-{stamp}-{_hash(manifest)[:16]}"
    pending = tmp / "backup"
    pending.mkdir()
    require(copy_package(item.path, pending / name) == item.digest, "备份时原包已变")
    (pending / "entry.json").write_bytes(manifest)
    require((pending / "entry.json").read_bytes() == manifest, "备份登记写入失败")
    history = _history(base, name)
    history.mkdir(parents=True, exist_ok=True)
    target = local(history / identifier)
    require(not target.exists(), "备份编号冲突")
    pending.rename(target)
    return identifier


def _load(base, name, identifier):
    require(bool(ARCHIVE.fullmatch(identifier)), "无效备份编号")
    folder = local(_history(base, name) / identifier)
    entry = local(folder / "entry.json")
    require(entry.is_file(), "请检查备份登记")
    raw = entry.read_bytes()
    require(identifier.endswith("-" + _hash(raw)[:16]), "备份登记已变")
    data = json.loads(raw)
    row = data.get("row") if isinstance(data, dict) else None
    require(isinstance(row, dict) and all(isinstance(row.get(k), str) for k in COLUMNS)
            and row["名称"] == name and row["状态"] in (*STATES, "内置"), "备份登记无效")
    item = _read(folder / name, row)
    require(data.get("digest") == item.digest, "备份包已变")
    return item


def _projects(*values):
    return "、".join(dict.fromkeys(p for value in values for p in value.split("、") if p != "无")) or "无"


def _version(value):
    require(bool(VERSION.fullmatch(value)), "版本应为点分数字，可带 v 前缀")
    parts = [int(x) for x in value.lstrip("v").split(".")]
    while parts and not parts[-1]:
        parts.pop()
    return parts


def _target(root, args, old):
    action, name = args.action, args.name
    if action == "add":
        require(old is None, "已存在同名包")
        require(all(map(filled, [args.source, args.domain])), "需来源与领域")
        _version(args.version)
        row = dict(名称=name, 状态="候选", 来源=args.source, 适用领域=args.domain,
                   用过的项目="无", 依赖="无", 最近变更="待独立验证", **{"覆盖/替代": "无"})
    else:
        require(old is not None, "未找到该 Skill")
        row = old.row.copy()
    if action == "backup":
        return old
    if action in DECISIONS or action == "record":
        require(filled(args.note), "需写明合并后的结论或原因")
        row["最近变更"] = args.note
    if action in ("add", "record"):
        require(filled(args.project) and "、" not in args.project, "请指定单个项目")
        row["用过的项目"] = _projects(row["用过的项目"], args.project)
    if action in ("add", "update"):
        if action == "update":
            require(old.state != "停用", "已停用，请先核对恢复要求")
            version = _version(args.version)
            require(version > _version(old.row["版本"]), "升级需递增版本")
            # 回滚后也不能让另一份正文复用旧凭。只看同名包的备份编号。
            history = _history(root / "库", name)
            if history.exists():
                for folder in history.iterdir():
                    match = ARCHIVE.fullmatch(folder.name)
                    if match and VERSION.fullmatch(match[1]):
                        require(version != _version(match[1]), "升级不能重用历史版本")
            if old.state == "内置":
                row["状态"] = "生效"
        row["版本"] = args.version
        if args.dependencies is not None:
            row["依赖"] = args.dependencies
        path = local(args.package)
        base, source = (root / "库").resolve(), path.resolve()
        require(path.name == name and not source.is_relative_to(base) and not base.is_relative_to(source),
                "请提供与库不重叠的同名完整包")
        return _read(path, row, new=True)
    if action == "record":
        require(old.state in STATES and args.version == row["版本"], "请核对实际版本，内置未覆盖时只写项目节")
    elif action == "promote":
        require(old.state == "候选", "只有候选可以转正")
        basis = _basis(args.proof)
        require(eligible(SkillRef(name, row["版本"]), basis, conflict=False, source=row["来源"]),
                "版本或转正依据不符合条件，请核对是否重复使用了来源任务")
        ref = "用户认可 " + basis.decision_ref if isinstance(basis, Approval) else "独立复用 " + basis.evidence_ref
        row.update(状态="生效", 来源=row["来源"] + " · " + ref)
    elif action == "disable":
        require(old.state in ("候选", "生效"), "只有个人候选或生效版可以停用")
        row["状态"] = "停用"
    elif action == "restore":
        saved = _load(root / "库", name, args.archive)
        if saved.state == "内置":
            builtin = _builtin(root, name)
            require(old.state != "内置" and builtin is not None and builtin.digest == saved.digest
                    and builtin.row["来源"] == saved.row["来源"], "内置来源已变或没有个人覆盖")
            return builtin
        require(old.state != "内置" or saved.row["覆盖/替代"] == old.row["覆盖/替代"], "内置覆盖关系已变")
        row = dict(saved.row, 最近变更=args.note, 用过的项目=_projects(saved.row["用过的项目"], row["用过的项目"]))
        return Item(row, saved.path, saved.digest)
    return Item(row, old.path, old.digest)


@dataclass(frozen=True)
class Plan:
    before: Optional[bytes]
    after: bytes
    old: Optional[Item]
    new: Item
    token: str


def _plan(root, args):
    base = local(root / "库")
    index = local(base / "索引.md")
    require(not index.exists() or index.is_file(), "请检查库索引文件")
    previous = index.read_bytes() if index.exists() else None
    if previous is None:
        require(not base.exists() or all(p.name.startswith(".") or
                (p.name in STATES and local(p).is_dir() and not any(p.iterdir())) for p in base.iterdir()),
                "个人库已有内容但缺少索引.md")
        raw = (root / "模板/技能库/索引.md").read_bytes()
    else:
        raw = previous
    row = registry(raw.decode("utf-8-sig")).get(args.name)
    old = _current(root, args.name, row)
    new = _target(root, args, old)
    # 标记只绑定该项和拟改内容，写入时用最新索引合并其他行。决定可在预览后补。
    token = _hash(_encode([args.action, args.name, old and (old.row, old.digest),
                           new.row, new.digest, getattr(args, "archive", None), getattr(args, "note", None)]))
    if args.action in DECISIONS and args.write is not None:
        require(args.decision and filled(args.decision) and args.decision.splitlines() == [args.decision],
                "需已核实的用户决定引用")
        note = f"{args.note} · {datetime.now().date()} {args.decision}"
        new = Item(dict(new.row, 最近变更=note), new.path, new.digest)
    after = raw
    if args.action != "backup":
        entry = None if new.state == "内置" else new.row
        after = replace_entry(raw, args.name, entry)
    return Plan(previous, after, old, new, token)


def _apply(base, args, plan, tmp):
    index = base / "索引.md"
    old, new = plan.old, plan.new
    swap = args.action not in ("record", "backup")
    remove = swap and old and old.state != "内置"
    install = swap and new.state != "内置"
    incoming = tmp / "incoming"
    if install:
        require(copy_package(new.path, incoming) == new.digest, "新包已变，请重新预览")
    backup = None
    if old and args.action != "record":
        reason = new.row["最近变更"] if args.action in DECISIONS else ACTIONS[args.action]
        backup = _save(base, tmp, old, reason)
    if old:
        require(fingerprint(old.path) == old.digest, "原包已变，请重新预览")
    if install:
        target = _folder(base, new.state, args.name)
        target.parent.mkdir(exist_ok=True)
    # 在同一文件系统中换包。若索引发布失败，先还原包，保留已核验的备份。
    displaced = tmp / "previous"
    installed = False
    try:
        if remove:
            old.path.rename(displaced)
            require(fingerprint(displaced) == old.digest, "换包时原件发生变化")
        if install:
            require(not local(target).exists(), "目标包已存在")
            incoming.rename(target)
            installed = True
        if swap:
            require(fingerprint(target if install else new.path) == new.digest, "换包后内容不一致")
        if plan.before != plan.after:
            publish(index, plan.after.decode("utf-8"), plan.before)
        actual = local(index).read_bytes()
        require(actual == plan.after or actual != plan.before, "发布后索引未更新")
    except BaseException:
        if installed:
            target.rename(incoming)
        if displaced.exists():
            require(not local(old.path).exists(), "还原位置被占用")
            displaced.rename(old.path)
        raise
    require(actual == plan.after, "发布后索引已被改动，需核对当前登记")
    if displaced.exists():
        require(fingerprint(displaced) == old.digest, "原件有并发改动")
    return backup


def change(root: Path, args) -> str:
    require(bool(NAME.fullmatch(args.name)), "Skill 名称不合规")
    plan = _plan(root, args)
    summary = f"{args.name} · {plan.old.label if plan.old else '未登记'} → {plan.new.label}"
    if args.write is None:
        fields = [k for k in COLUMNS if not plan.old or plan.old.row[k] != plan.new.row[k]]
        return f"预览 {summary} · {', '.join(fields) or ACTIONS[args.action]}\n--write {plan.token}"
    require(args.write == plan.token, "预览已失效，请先核对变化再重新预览")
    base = root / "库"
    base.mkdir(mode=0o700, exist_ok=True)
    with lock(local(base)):
        plan = _plan(root, args)
        require(args.write == plan.token, "预览已失效，请先核对变化再重新预览")
        # 回滚也可能失败，或另一个编辑器写入刚换上的包。异常时不能自动删除现场。
        tmp = Path(tempfile.mkdtemp(dir=base, prefix=".change-"))
        try:
            backup = _apply(base, args, plan, tmp)
        except (ValueError, OSError) as exc:
            raise ValueError(f"{exc}，请核对库/{tmp.name} 和历史备份") from exc
        try:
            shutil.rmtree(tmp)
        except OSError:
            return f"已写入 {summary}，旧包临时副本留在库/{tmp.name}" + (f"\n备份 {backup}" if backup else "")
    return f"已写入 {summary}" + (f"\n备份 {backup}" if backup else "")
