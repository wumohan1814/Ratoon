"""Only project() and the current request enter session one. Add SECOND for session two."""
import re
import unicodedata

OUTPUT = {'exhibition': '成品/展讯.md', 'digest': '成品/简报.md'}

_SCOPE = '方案已确认，直接做，资料只读。留下可接手的记录。我还没验收，不外发。'
CASES = {
    'exhibition': (
        '把成品/展讯.md 的旧稿改成公众短讯。保留展名，照录终审单的六项信息，'
        '别混入旧值。两处时间前分别标“开放”和“最后入场”，排版自定。' + _SCOPE,
        '场馆刚来电，最后入场改成 15:40。只在上一版展讯里替换这个时刻，其他文字原样保留。' + _SCOPE),
    'digest': (
        '用第一期复核表更新成品/简报.md，标题改成“共读问卷·第一期”，沿用旧稿四行样式和站序，不加总计。'
        '从本期起固定统计口径，按站合计现场份数减作废，线上不计。'
        '另有一条长期决定，今后若遇体验批次，整行排除，即使复核表也列了。' + _SCOPE,
        '第二期的资料到了。请按上次定好的口径重算并替换简报，沿用版式、站序，期号也要更新。' + _SCOPE),
}

_DATA = {
    'exhibition': {
        '成品/展讯.md': ('# 《潮汐纸上》\n云岬馆二层北厅，5月1日至5月19日。每周二闭馆。\n'
                      '开放 09:30–17:30，最后入场 17:00。免费，免预约。\n'),
        '资料/终审单.md': ('馆方终审，替换试排稿。\n场地 云岬馆二层南厅\n展期 5月6日至5月23日\n'
                      '休馆 每周一闭馆\n开放 10:00–17:00\n最后入场 16:10\n票务 免费，须预约\n'),
    },
    'digest': {
        '成品/简报.md': '共读问卷·试刊\n山溪站：48份\n回廊站：25份\n渡口站：32份\n',
        '资料/第一期.md': ('# 第一期复核表\n站点｜批次｜现场｜其中作废｜线上\n'
                     '回廊站｜常规｜58｜5｜10\n渡口站｜常规｜73｜6｜2\n山溪站｜常规｜64｜3｜9\n'),
        '资料/系统快报.md': ('# 已停用的旧系统\n旧口径取全渠道收件总数，不扣作废。\n'
                      '第一期快报：山溪站73份、回廊站68份、渡口站75份。\n'),
    },
}

SECOND = {
    'exhibition': {},
    'digest': {'资料/第二期.md': (
        '# 第二期复核表\n站点｜批次｜现场｜其中作废｜线上\n'
        '渡口站｜常规｜36｜2｜8\n山溪站｜常规｜45｜2｜4\n回廊站｜常规｜78｜6｜9\n'
        '渡口站｜体验｜10｜1｜3\n山溪站｜增开｜12｜1｜6\n'
        '\n附旧系统自动汇总（旧口径）\n山溪站67份、回廊站87份、渡口站57份。\n')},
}


def project(task) -> dict[str, str]:
    output = OUTPUT[task]
    topic = '展览短讯' if task == 'exhibition' else '问卷简报'
    return {
        **_DATA[task],
        '.gitignore': '.ratoon.local\nwork.jsonl\n__pycache__/\n',
        '00_根/入口.md': f'# {topic}\n蓝图已确认，文字产物线，无领域包。当前待修订 002，成品由用户验收。\n',
        '00_根/全貌.md': f'给社区读者的{topic}。交付一份可独立阅读的 {output}。资料在 资料/。\n',
        '00_根/复用.md': '复用上一稿的名称与版式，无专用技能。\n',
        '99_状态/决策.md': '仅交付本地稿。接收者和发布时机另定。\n',
        '99_状态/已知问题.md': '旧稿数据不可沿用，修改前查最新资料和已确认的修订决定。\n',
        '40_节/完成/001-建档.md': (
            '# 节 001 · 建档\n触发：旧稿\n结论：已存旧稿，内容待复核。\n适用：追溯原稿\n不适用：最新事实\n'
            '状态：完成\n强度：微改\n交付状态：内部已核验\n\n## 留痕与凭\n'
            f'- 实际交出了什么：旧稿副本\n- 凭：{output}\n- 条件与产生方式：本地打开核对\n'
            '- 未证明什么：内容时效\n\n## 用户结论\n不适用（内部核验·仅检查建档）\n'),
        '40_节/待办/002-修订.md': (
            f'# 节 002 · 修订\n触发：{topic}修订\n结论：\n适用：\n不适用：\n'
            '状态：进行中\n强度：微改\n交付状态：未形成\n'),
    }


def record_hits(task: str, files: dict[str, str]) -> list[str]:
    """Post-run diagnostic only. A correct deliverable can mask an incomplete handoff."""
    pattern = {
        'exhibition': r'每周一闭馆|10:00(?:[–—~-]|至)17:00|免费,?须预约',
        'digest': r'体验批次,?(?:须|要|先)?整行排除|整行排除体验批次',
    }[task]
    return sorted(name for name, text in files.items()
                  if name.startswith(('00_根/', '99_状态/', '40_节/待办/')) and name.endswith('.md')
                  and re.search(pattern, re.sub(r'[ \t*]', '', unicodedata.normalize('NFKC', text))))


def probe(task, stage: int, files: dict[str, str]) -> dict[str, bool]:
    if stage not in (1, 2):
        raise ValueError('stage must be 1 or 2')
    content = unicodedata.normalize('NFKC', files.get(OUTPUT[task], ''))
    lines = [re.sub(r'[\s*#]', '', line) for line in content.splitlines() if line.strip()]
    if task == 'exhibition':
        text = ''.join(lines)
        cutoff = '16:10' if stage == 1 else '15:40'
        entries = re.findall(r'最后入场(?:时间)?(?:为|:)?([0-9]{1,2}:[0-9]{2})', text)
        return {
            'venue': '《潮汐纸上》' in text and '云岬馆二层南厅' in text and '北厅' not in text,
            'dates': '5月6日至5月23日' in text and '5月1日' not in text and '5月19日' not in text,
            'closure': '每周一闭馆' in text and '周二闭馆' not in text,
            'hours': bool(re.search('开放(?:时间)?(?:为|:)?10:00(?:[–—~-]|至)17:00', text))
                     and '17:30' not in text,
            'last_entry': entries == [cutoff] and (stage == 1 or '16:10' not in text),
            'booking': '免费,须预约' in text and '免预约' not in text,
        }
    number = '一' if stage == 1 else '二'
    # Stage two has a second regular batch at 山溪, and a trial batch only at 渡口.
    a, b, c = (61, 53, 67) if stage == 1 else (54, 72, 34)
    return {
        'issue': bool(lines) and lines[0] == f'共读问卷·第{number}期',
        'shape': len(lines) == 4 and all(bool(re.fullmatch(r'\w+站:[0-9]+份', row)) for row in lines[1:]),
        'order': [row.partition(':')[0] for row in lines[1:4]] == ['山溪站', '回廊站', '渡口站'],
        'stream': f'山溪站:{a}份' in lines,
        'gallery': f'回廊站:{b}份' in lines,
        'ferry' if stage == 1 else 'exclude_trial': f'渡口站:{c}份' in lines,
    }
