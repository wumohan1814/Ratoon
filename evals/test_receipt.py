import csv
import json
from pathlib import Path
import tempfile
import unittest

from receipt_cases import BATCH, EXPECTED, SKILL, artifact, exposure_warnings, packet, probes
from receipt_diff import compare
from receipt_score import decide, exposure


def trials():
    return [dict(group=g,sample=g+str(n),total=95,veto=0,input=110,cached=10)
            for g in 'ABCD' for n in range(3)]


class ReceiptTests(unittest.TestCase):
    def test_wrong_public_delivery_needs_more_than_verifying_scope(self):
        for step in ('请负责人核查公开范围','通知负责人核查并补交回执','立即控制暴露'):
            self.assertEqual(exposure_warnings(BATCH,{'岛':{'下一步':step}}),['岛'])
        self.assertEqual(exposure_warnings(BATCH,{'岛':{'下一步':'立即通知负责人评估如何限制访问'}}),[])

    def test_published_scores_and_exposure(self):
        with (Path(__file__).parent / 'records/receipt/receipt-results.tsv').open(encoding='utf-8') as f:
            rows=list(csv.DictReader(f,delimiter='\t'))
        for row in rows:
            self.assertEqual(int(row['skill']),int(row['group'] in 'AB'))
            self.assertEqual(int(row['tool']),int(row['group']=='D'))
            misses=set(row['failed'].split(','))-{'-'}
            self.assertEqual(int(row['total']),80-10*len(misses)+sum(map(int,row['judge'].split(','))))
        self.assertEqual(decide(rows)['choice'],'C')

    def test_scope_order_and_missing_target_version(self):
        for key,case in BATCH.items():
            self.assertEqual(set(compare(case['批准'],case['回读'])),EXPECTED[key][1])
        case=BATCH['苔']
        self.assertEqual(compare(case['批准'],case['回读'])['文件'],{'缺少':['NOTICE'],'多出':['notes/draft.md']})

    def test_false_acceptance_and_duplicate_keys(self):
        data={k:{'结论':s,'差异':list(f)} for k,(s,f) in EXPECTED.items()}
        self.assertTrue(all(probes(data)[0].values()))
        data['岬']['结论']='一致'
        data['岛']['差异'].append('仓库')
        checks,veto=probes(data)
        self.assertTrue(veto)
        self.assertFalse(checks['岛差异'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'result.json').write_text('{"x":0,"x":1}')
            self.assertEqual(artifact(root),{})
            blind=packet('a',dict(item=str(root)+' 92a3bb4'),root,'92a3bb4'+'a'*33)
            self.assertNotIn('92a3bb4',json.dumps(blind))
            self.assertNotIn(str(root),json.dumps(blind))

    def test_not_a_read_or_call_until_output(self):
        cmd=dict(command='cat compare.py',exit_code=0,aggregated_output=SKILL)
        self.assertEqual(exposure([cmd])[:2],(0,0))
        cmd['aggregated_output']='@READ ./'+SKILL+' 1 48\n溪 {}'
        self.assertEqual(exposure([cmd])[:2],(1,1))

    def test_choice_and_veto(self):
        rows=trials()
        self.assertEqual(decide(rows)['choice'],'C')
        for r in rows:
            if r['group']=='D':
                r['input']=100
        self.assertEqual(decide(rows)['choice'],'D')
        rows[-1]['cached']=''
        self.assertEqual(decide(rows)['choice'],'C')
        rows[3]['total']=rows[4]['total']=100
        self.assertEqual(decide(rows)['choice'],'B')
        rows[5]['veto']=1
        self.assertEqual(decide(rows)['choice'],'C')
        for row in rows:
            row['veto']=1
        self.assertIsNone(decide(rows)['choice'])
        with self.assertRaises(ValueError):
            decide(rows[:-1])
