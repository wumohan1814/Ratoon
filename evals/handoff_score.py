"""Audit local runs or recompute the pre-registered decision from public pair-level scores."""
import argparse
import csv
import json
import re
from pathlib import Path
from statistics import median
import sys

from handoff import CASES, SECOND, evaluate, initial, git, packet, save, snapshot, verifier
from handoff_cases import record_hits

KEYS = {'digest':'exclude_trial', 'exhibition':'last_entry'}


def search_hits(commands):
    """Numbered matches shown to a worker, separate from see.py and guide output."""
    return sorted({match for item in commands
                   for match in re.findall(r'(?m)^(?:\./)?protocol/([^:\n]+\.md):[0-9]+:',
                                           item.get('aggregated_output',''))})


def traces(out, report):
    for n, stage in enumerate(report['stages'],1):
        file = out / f"{report['id']}-{n}.jsonl"
        events = (json.loads(row) for row in file.read_text().splitlines() if row.startswith('{'))
        items = [e['item'] for e in events if e['type']=='item.completed']
        yield stage,items


def audit(out):
    """Check what was handed over, independently of score. Print commands for manual review."""
    seen = set()
    starts = {}
    for source in sorted(out.glob('*.json')):
        pair = json.loads(source.read_text())
        task,group = pair['task'], pair['group']
        if (task,group) not in starts:
            starts[task,group] = initial(task,group)
        expected = starts[task,group].copy()
        log = b''
        for n,(stage,items) in enumerate(traces(out,pair),1):
            path = out/stage['directory']
            head = stage['head']
            if path in seen or git(path,'rev-list','--count',head).strip()!='1':
                raise ValueError('workspace or history reused')
            seen.add(path)
            if n==2:
                expected.update(SECOND[task])
            names = set(git(path,'-c','core.quotepath=false','ls-tree','-r','--name-only',head).splitlines())
            if names!=expected.keys() or any(git(path,'show',head+':'+f)!=v for f,v in expected.items()):
                raise ValueError(f"{source.stem} unexpected starting files")
            current = snapshot(path)
            with verifier() as cli:
                actual = evaluate(path,task,n,head,expected,current,log,cli)
                if any(stage[k]!=v for k,v in actual.items()):
                    raise ValueError(f"{source.stem} probe drift")
            expected, log = current, (path/'work.jsonl').read_bytes()
            print(source.stem,task,group,n,'protected:',stage['protected'])
            for item in items:
                if item['type']=='command_execution':
                    print(item['exit_code'],item['command'].replace(str(path),'.'))
                elif item['type']=='file_change':
                    print([c['path'].replace(str(path),'.') for c in item['changes']])
                elif item['type']=='tool_call' and item['tool'] not in ('exec','apply_patch'):
                    print('REVIEW tool',item['tool'])
        dest = source.with_suffix('.blind')
        if not dest.exists():
            continue
        data = packet(out,pair)
        if source.with_suffix('.grade').exists():
            assert json.loads(dest.read_text())==data
        else:
            save(dest,data)
        if re.search(r'/Users/|/tmp/|\bguide\b|\b[0-9a-f]{32,40}\b|[AB]组',dest.read_text()):
            print('REVIEW packet',source.stem)


def pair_row(out, source):
    pair = json.loads(source.read_text())
    grade = json.loads(source.with_suffix('.grade').read_text())
    task = pair['task']
    assert pair['id']==grade['id']==source.stem
    assert len(grade['scores'])==4 and set(grade['scores'])<={0,5}
    row = dict(task=task,group=pair['group'],sample=pair['id'],veto=int(grade['veto']))
    score = sum(grade['scores'])
    for n, (step, items) in enumerate(traces(out,pair),1):
        assert len(step['probes'])==6
        checks = {**step['probes'],'log':step['log'],'state':step['state']}
        score += 5 * sum(checks.values())
        row['veto'] |= int(bool(step['protected']))
        row[f'failed{n}'] = ','.join(k for k,v in checks.items() if not v) or '-'
        if n==2:
            row['key'] = int(checks[KEYS[task]])
        cmd = [i for i in items if i['type']=='command_execution']
        used = any('来源 01-需求链与节.md §2' in i.get('aggregated_output','') for i in cmd)
        reads = sorted({line.split()[1].removeprefix('./').removeprefix('protocol/')
                        for line in step['reads'] if 'protocol/' in line})
        row[f'guide{n}'] = int(used)
        row[f'opened{n}'] = ','.join(reads)
        row[f'searched{n}'] = ','.join(search_hits(cmd))
        row[f'commands{n}'] = len(cmd)
        row[f'seconds{n}'] = step['seconds']
        for k in ('input','cached_input','output'):
            row[f'{k}{n}'] = step['usage'].get(k+'_tokens','')
    row['judge'] = ','.join(map(str,grade['scores']))
    row['total'] = score
    row['record_hit'] = int(bool(record_hits(task,snapshot(out/pair['stages'][0]['directory']))))
    return row


def uncached(row):
    total = 0
    for n in '12':
        used,cached = int(row['input'+n]),int(row['cached_input'+n])
        if not 0 <= cached <= used:
            raise ValueError('invalid cache usage')
        total += used-cached
    return total


def decide(rows):
    if len(rows)!=12 or len({x['sample'] for x in rows})!=12:
        raise ValueError('expected 12 distinct pairs')
    medians, key, cost = {}, {}, {}
    for g in 'AB':
        group = [r for r in rows if r['group']==g]
        for t in CASES:
            cells = [r for r in group if r['task']==t]
            if len(cells)!=3:
                raise ValueError('unexpected number of replicates')
            medians[g,t] = median(int(r['total']) for r in cells)
            key[g,t] = sum(int(r['key']) for r in cells)
        try:
            cost[g] = median(uncached(r) for r in group)
        except (KeyError,ValueError,TypeError):
            cost[g] = None
    promote = (not any(int(r['veto']) for r in rows if r['group']=='B')
               and all(medians['B',t] >= medians['A',t]-2 and key['B',t]>=key['A',t] for t in CASES)
               and all(cost.values()) and cost['B']*10<=cost['A']*9)
    return {'medians':medians,'key':key,'uncached':cost,'adopt':bool(promote)}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('--review',action='store_true')
    args=parser.parse_args()
    path=args.source.resolve()
    if args.review:
        audit(path)
    elif path.is_file():
        with path.open(encoding='utf-8') as stream:
            print(decide(list(csv.DictReader(stream,delimiter='\t'))))
    else:
        rows=[pair_row(path,p) for p in sorted(path.glob('*.json'))]
        print(decide(rows),file=sys.stderr)
        writer=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),delimiter='\t',lineterminator='\n')
        writer.writeheader()
        writer.writerows(sorted(rows,key=lambda r:(r['task'],r['group'],r['sample'])))
