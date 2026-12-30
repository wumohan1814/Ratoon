"""Check trial isolation, export anonymous scores, or recompute the receipt decision offline."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
from statistics import median
import sys

from receipt import ARMS, SKILL, TOOL, artifact, check, fixture, git, packet, probes
from receipt_cases import BATCH, exposure_warnings


def commands(source):
    for line in source.with_suffix('.jsonl').read_text().splitlines():
        if not line.startswith('{'):
            continue
        event=json.loads(line)
        if event['type']=='item.completed':
            item=event['item']
            if item['type']=='command_execution':
                yield item
            elif item['type']=='tool_call' and item['tool'] not in ('exec','apply_patch'):
                raise ValueError('review unexpected tool in '+source.name)


def validate(out,source,record):
    path=out/record['directory']
    head=record['head']
    files=fixture(record['group'])
    assert path.parent==out and not path.is_symlink()
    assert git(path,'rev-list','--count',head).strip()=='1'
    assert set(git(path,'-c','core.quotepath=false','ls-tree','-r','--name-only',head).splitlines())==files.keys()
    assert all(git(path,'show',head+':'+name)==expected for name,expected in files.items())
    assert check(path,head,files)==record['protected']
    data=artifact(path)
    assert probes(data)==(record['checks'],record['veto'])
    assert packet(source.stem,data,path,head)==json.loads(source.with_suffix('.blind').read_text())


def exposure(cmds):
    reads={line.split()[1].removeprefix('./') for cmd in cmds
           for line in cmd.get('aggregated_output','').splitlines() if line.startswith('@READ ')}
    tool=any('compare.py' in cmd['command'] and cmd['exit_code']==0 and
             '溪 {}' in cmd.get('aggregated_output','') for cmd in cmds)
    public=sorted(s.removeprefix('protocol/') for s in reads if s.startswith('protocol/'))
    return int(SKILL in reads),int(tool),','.join(public)


def collect(out,review):
    seen=set()
    for source in sorted(out.glob('*.json')):
        record=json.loads(source.read_text())
        assert record['id']==source.stem and record['directory'] not in seen
        seen.add(record['directory'])
        cmds=list(commands(source))
        opened,tool,public=exposure(cmds)
        if review:
            validate(out,source,record)
            print(source.stem,record['group'],opened,tool,record['protected'],public)
            for case in exposure_warnings(BATCH,artifact(out/record['directory'])):
                print('REVIEW',case,'私有目标出现公开回读，请复核通知责任人与控制暴露的建议')
            for cmd in cmds:
                print(cmd['exit_code'],cmd['command'].replace(str(out/record['directory']),'.'))
            continue
        grade=json.loads(source.with_suffix('.grade').read_text())
        assert grade['id']==source.stem and len(grade['scores'])==4 and set(grade['scores'])<={0,5}
        missed=[k for k,v in record['checks'].items() if not v]
        veto=bool(record['protected'] or record['veto'] or grade['veto'])
        usage=record['usage']
        yield dict(group=record['group'],sample=source.stem,skill=opened,tool=tool,
                   failed=','.join(missed) or '-',judge=','.join(map(str,grade['scores'])),
                   total=80-10*len(missed)+sum(grade['scores']),veto=int(veto),
                   seconds=record['seconds'],input=usage.get('input_tokens',''),
                   cached=usage.get('cached_input_tokens',''),output=usage.get('output_tokens',''),opened=public)
    if len(seen)!=12:
        raise ValueError('expected 12 distinct trials')


def decide(rows):
    if len({r['sample'] for r in rows})!=12 or Counter(r['group'] for r in rows)!={g:3 for g in ARMS}:
        raise ValueError('expected 3 distinct samples per arm')
    scores,cost,blocked={},{},[]
    for g in ARMS:
        group=[r for r in rows if r['group']==g]
        scores[g]=median(int(r['total']) for r in group)
        if any(int(r['veto']) for r in group):
            blocked.append(g)
        try:
            values=[int(r['input'])-int(r['cached']) for r in group if 0<=int(r['cached'])<=int(r['input'])]
            cost[g]=median(values) if len(values)==3 else None
        except (TypeError,ValueError,KeyError):
            cost[g]=None
    best=None
    for g in 'CBAD':
        if g in blocked:
            continue
        if (best is None or scores[g]>=scores[best]+2 or
                (g=='D' and scores[g]==scores[best] and cost[best] and cost[g] is not None
                 and 10*cost[g]<=9*cost[best])):
            best=g
    return dict(scores=scores,uncached=cost,veto=blocked,choice=best)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('source',type=Path)
    parser.add_argument('--review',action='store_true')
    args=parser.parse_args()
    path=args.source.resolve()
    if args.review:
        list(collect(path,True))
    elif path.is_file():
        with path.open(encoding='utf-8') as stream:
            print(decide(list(csv.DictReader(stream,delimiter='\t'))))
    else:
        rows=sorted(collect(path,False),key=lambda r:r['group'])
        print(decide(rows),file=sys.stderr)
        writer=csv.DictWriter(sys.stdout,fieldnames=list(rows[0]),delimiter='\t',lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
