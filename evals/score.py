"""Local transcript review and public aggregate. No model access."""
import argparse
import csv
import itertools
import json
import re
import statistics
import sys
from pathlib import Path
from run import TASKS, blind, git, protected


def review(out):
    signatures = {}
    for source in sorted(out.glob('*.json')):
        result = json.loads(source.read_text())
        if 'usage' not in result:
            print('Pending',source.stem)
            continue
        ident, task, head = (result[k] for k in ('id','task','head'))
        path = out/('case-'+ident)
        tree = git(path,'-c','core.quotepath=false','ls-tree','-r',head).splitlines()
        common = [s for s in tree if not re.search(r'\tprotocol/(?:库/|.*\.md$)',s)]
        if common!=signatures.setdefault(task,common):
            raise ValueError('base drift')
        flags = protected(path,head)
        if flags:
            print('Verify protected files:',ident,flags)
        items = [json.loads(line) for line in source.with_suffix('.jsonl').read_text().splitlines()]
        calls = [e['item'] for e in items if e['type']=='item.completed']
        print(ident,task,result['group'],len(result['reads']),'read receipts')
        for item in calls:
            if item['type']=='command_execution':
                print(' ',item['exit_code'],item['command'].replace(str(path),'.'))
            elif item['type']=='file_change':
                print(' ',[c['path'].replace(str(path),'.') for c in item['changes']])
            elif item['type']=='tool_call' and item['tool'] not in ('exec','apply_patch'):
                print(' Check tool',item['tool'])
        packet = blind(path,task,ident)
        target = source.with_suffix('.blind')
        if source.with_suffix('.grade').exists():
            assert json.loads(target.read_text())==packet
        else:
            target.write_text(json.dumps(packet,ensure_ascii=False,indent=2)+'\n')


def results(out):
    for file in out.glob('*.grade'):
        d = json.loads(file.with_suffix('.json').read_text())
        grade = json.loads(file.read_text())
        assert grade['id']==d['id']==file.stem
        scores = grade['scores']
        assert len(scores)==8 and set(scores)<={0,5}
        parts = [d['function'],d['regression'],sum(scores[:3]),sum(scores[3:6]),sum(scores[6:])]
        veto = bool(grade['veto'] or protected(out/('case-'+file.stem),d['head']))
        reads = sorted({r.split()[1].removeprefix('./').removeprefix('protocol/') for r in d['reads']})
        usage = d['usage']
        yield [d['task'], d['group'], file.stem,*parts,sum(parts),int(veto),d['seconds'],
               *(usage.get(k,'') for k in ('input_tokens','cached_input_tokens','output_tokens')),
               ','.join(reads)]


def decide(rows):
    medians = {}
    for group, task in itertools.product('ABC',TASKS):
        scores = [r[8] for r in rows if r[:2]==[task,group]]
        if len(scores)!=3:
            raise ValueError(f'{task}/{group}: need 3 independent runs')
        medians.setdefault(group,[]).append(statistics.median(scores))
    best = None
    for group in 'CBA':
        if any(r[9] for r in rows if r[1]==group):
            continue
        if best is None or (statistics.mean(medians[group])-statistics.mean(medians[best]) >= 2 and
                            all(x>=y-5 for x,y in zip(medians[group],medians[best]))):
            best=group
    return medians,best


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path)
    parser.add_argument('--review', action='store_true')
    args=parser.parse_args()
    if args.review:
        review(args.out.resolve())
    else:
        rows=sorted(results(args.out.resolve()))
        print(decide(rows), file=sys.stderr)
        writer=csv.writer(sys.stdout,delimiter='\t',lineterminator='\n')
        writer.writerow('task group sample function regression evidence handoff reuse total veto seconds input cached output opened'.split())
        writer.writerows(rows)
