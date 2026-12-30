"""Ratoon 可选工具。默认只读，指定 --write 才写入。"""

import argparse
import subprocess
from pathlib import Path

from ratoon_tools import ROOT, lifecycle
from ratoon_tools.brief import brief, review
from ratoon_tools.measure import benchmark, compare
from ratoon_tools.checks import check_protocol
from ratoon_tools.inbox import inbox
from ratoon_tools.logs import archive_log, check_log, log_entry
from ratoon_tools.frozen import check_frozen
from ratoon_tools.guide import GUIDES, guide
from ratoon_tools.project import bound_log, check_project
from ratoon_tools.sections import check_section, index, new
from ratoon_tools.skills import check_library, check_promotion


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="检查公开协议与模板，不读个人库")
    check.add_argument("--tracked", action="store_true", help="额外检查 Git 跟踪范围和本机文件忽略规则")
    project = commands.add_parser("project", help="只读检查已绑定的项目入口、日志权限和 Git 忽略规则")
    project.add_argument("directory", type=Path)
    project.add_argument("--ready", action="store_true", help="蓝图确认后另查产物线、当前形态、下一步与索引")
    reminders = commands.add_parser("inbox", help="只读列出项目的拍板、验收、收尾和反馈")
    reminders.add_argument("directory", type=Path)
    for name, help_text in (("context", "摘录指定节、入口与相关线索"),
                            ("verify", "生成需核对的独立验证草稿")):
        task = commands.add_parser(name, help=help_text)
        task.add_argument("directory", type=Path)
        task.add_argument("--section", type=int, required=True)
        if name == "verify":
            task.add_argument("--blind", action="store_true", required=True, help="仅提取用户原话，派发前须人工核对")
    history = commands.add_parser("review", help="按节号汇总节状态和 Index 退回次数")
    history.add_argument("directory", type=Path)
    history.add_argument("--limit", type=int, default=10)
    bench = commands.add_parser("benchmark", help="计量指定文件，合并已有指标与检查 JSON，输出报告")
    bench.add_argument("directory", type=Path)
    bench.add_argument("--file", action="append", default=[], help="项目内相对路径，可重复")
    bench.add_argument("--evidence", type=Path, required=True, help="conditions、samples、checks 输入 JSON")
    diff = commands.add_parser("compare", help="比对基准报告及一个或多个方案报告")
    diff.add_argument("baseline", type=Path)
    diff.add_argument("reports", type=Path, nargs="+")
    frozen = commands.add_parser("frozen", help="只读比对软件导航中明确冻结的文件")
    frozen.add_argument("directory", type=Path)
    frozen.add_argument("--expect", help="改动前的摘要，省略则输出当前摘要")
    read = commands.add_parser("guide", help="从当前协议节选指引，只读公开文件")
    read.add_argument("topic", choices=GUIDES, nargs="?", default="writing", help="默认同节续写，软件续作用 software，Skill 用后复核用 review")
    commands.add_parser("skills", help="只读核对协议目录下的个人 Skill 库")
    lifecycle.arguments(commands.add_parser("skill", help="按 04 预览个人库变更，--write 标记才写入"))
    eligible = commands.add_parser("eligible", help="只读检查候选转正条件，不修改个人库")
    eligible.add_argument("name", help="候选技能名")
    eligible.add_argument("proof", type=Path, help="经核实的复用或认可声明 JSON，格式见 04 §4.3")
    log = commands.add_parser("log", help="检查现有 JSONL 或生成一条新记录")
    log.add_argument("file", type=Path, help="项目目录（自动读取绑定）或日志文件")
    log.add_argument("--project", help="仅直接指定日志文件写入时提供项目名，不填路径")
    log.add_argument("--section", help="关联节号，如 001，无关联时省略")
    log.add_argument("--skill", action="append", default=[], help="实际使用的 Skill 名，可重复指定")
    log.add_argument("--agent", help="执行者，格式为工具/角色")
    log.add_argument("--summary", help="本次任务结果，不含敏感内容")
    log.add_argument("--write", action="store_true", help="向已有 Log 追加生成的一行")
    archive = commands.add_parser("log-archive", help="预览三字段日志归档，保留原绑定路径")
    archive.add_argument("file", type=Path)
    archive.add_argument("--keep-v2", action="store_true", help="切换期间混有 v2 时，仅归档旧行并保留全部有效 v2 行")
    archive.add_argument("--write", action="store_true", help="独占创建归档并在原路径启用新日志")
    section = commands.add_parser("section", help="检查节头和状态，完成时核对交付与凭的格式")
    section.add_argument("file", type=Path)
    stage = section.add_mutually_exclusive_group()
    stage.add_argument("--before-decision", action="store_true", help="核对改动强度和拍板前的外部检索凭据格式")
    stage.add_argument("--awaiting-review", action="store_true", help="核对待办节已明确标为成品待验")
    create = commands.add_parser("new", help="按 03 模板预览新待办")
    create.add_argument("project", type=Path, help="含 40_节 的项目目录")
    create.add_argument("title", help="一句话标题")
    create.add_argument("--trigger", required=True, help="用户原话中的检索词")
    create.add_argument("--write", action="store_true", help="新建待办文件")
    view = commands.add_parser("index", help="按节文件预览索引")
    view.add_argument("project", type=Path, help="含 40_节 的项目目录")
    view.add_argument("--legacy", action="store_true", help="兼容标题后直接写状态的旧节，缺失字段显示为 —")
    mode = view.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="索引过期或不存在时返回失败")
    mode.add_argument("--write", action="store_true", help="新建索引或更新已有生成视图")
    args = parser.parse_args()
    try:
        if args.command == "check":
            print(check_protocol(args.tracked))
        elif args.command == "project":
            print(check_project(args.directory, ready=args.ready))
        elif args.command == "inbox":
            print(inbox(args.directory))
        elif args.command in ("context", "verify"):
            print(brief(args.directory, args.section, blind=args.command == "verify"))
        elif args.command == "review":
            print(review(args.directory, args.limit))
        elif args.command == "benchmark":
            print(benchmark(args.directory, args.file, args.evidence))
        elif args.command == "compare":
            print(compare([args.baseline, *args.reports]))
        elif args.command == "frozen":
            print(check_frozen(args.directory, args.expect))
        elif args.command == "guide":
            print(guide(args.topic))
        elif args.command == "skills":
            print(check_library(ROOT / "库"))
        elif args.command == "skill":
            print(lifecycle.change(ROOT, args))
        elif args.command == "eligible":
            print(check_promotion(ROOT / "库", args.name, args.proof))
        elif args.command == "log-archive":
            print(archive_log(args.file, write=args.write, keep_v2=args.keep_v2))
        elif args.command == "log":
            path, name = args.file, args.project
            if path.is_dir():
                if name is not None:
                    parser.error("指定项目目录时，项目名自动从目录读取")
                path, name = bound_log(path)
            if all(v is None for v in (args.agent, args.summary, args.project, args.section)) and not (args.write or args.skill):
                print(check_log(path))
            elif args.agent is None or args.summary is None:
                parser.error("生成 Log 需要同时指定 --agent 和 --summary")
            elif not name:
                parser.error("请将日志路径换成项目目录，或用 --project 指定项目名")
            else:
                print(log_entry(path, args.agent, args.summary, project=name, section=args.section,
                                skills=args.skill, write=args.write))
        elif args.command == "section":
            result = check_section(args.file, awaiting_review=args.awaiting_review, before_decision=args.before_decision)
            print(f"节 {result.number:03d} 格式通过 · {result.status}（不代替验收）")
            # 待验不等于收尾。提示补交接索引，不阻断验收，也不扫描其他节。
            folder = args.file.absolute().parent.parent
            if args.awaiting_review and folder.name == "40_节" and not (folder / "索引.md").is_file():
                print("尚无节索引，可用 index 项目目录 预览，再用 --write 建立并用 --check 核对")
        elif args.command == "new":
            print(new(args.project, args.title, args.trigger, args.write), end="")
        elif args.command == "index":
            print(index(args.project, write=args.write, check=args.check, legacy=args.legacy), end="")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        if args.command == "verify":
            parser.exit(1, "无法可靠提取原话，请在本地核对节号、标题、权限和占位内容。\n")
        parser.exit(1, f"未通过 · {exc}\n")


if __name__ == "__main__":
    main()
