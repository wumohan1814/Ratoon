"""Non-model tests of the handoff lab."""
import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from handoff import evaluate, packet, snapshot
from handoff_cases import CASES, OUTPUT
from handoff_score import KEYS, decide, search_hits


def trials():
    return [dict(sample=f'{g}-{t}-{i}',group=g,task=t,total='95',key='1',veto='0',
                 input1='180',cached_input1='80',input2='100' if g=='A' else '80',cached_input2='0')
            for g in 'AB' for t in CASES for i in range(3)]


class DecisionTests(unittest.TestCase):
    def test_cost_over_both_turns_and_median(self):
        rows = trials()
        self.assertTrue(decide(rows)['adopt'])
        for row in rows[6:]:
            row['input2']='81'
        self.assertFalse(decide(rows)['adopt'])

    def test_quality_key_and_veto_independent(self):
        for key,value in [('total','90'),('key','0'),('veto','1'),('input2',''),('cached_input2','81')]:
            rows = trials()
            for row in rows[-2:]:
                row[key] = value
            self.assertFalse(decide(rows)['adopt'],key)

    def test_incomplete_or_duplicate_pair(self):
        rows = trials()
        with self.assertRaises(ValueError):
            decide(rows[:-1])
        with self.assertRaises(ValueError):
            decide(rows[:-1]+[rows[0]])

    def test_published_scores_match_components_and_decision(self):
        with (Path(__file__).parent / 'records/handoff/handoff-results.tsv').open(encoding='utf-8') as f:
            rows = list(csv.DictReader(f,delimiter='\t'))
        for row in rows:
            misses = [set(row['failed'+n].split(',')) - {'-'} for n in '12']
            judge = [int(v) for v in row['judge'].split(',')]
            self.assertEqual(len(judge),4)
            self.assertLessEqual(set(judge),{0,5})
            self.assertEqual(int(row['total']),80-5*sum(map(len,misses))+sum(judge))
            self.assertEqual(int(row['key']),int(KEYS[row['task']] not in misses[1]))
        result = decide(rows)
        self.assertTrue(result['adopt'])
        self.assertEqual(result['uncached'],{'A':39488,'B':22145})


class TransferTests(unittest.TestCase):
    def test_search_results_separate_from_file_lists_and_receipts(self):
        output = ("protocol/README.md\n@READ protocol/00_协议.md 1-52\n"
                  "来源 01-需求链与节.md §2\nprotocol/02-证据与验收.md:22:## 2. 标题\n"
                  "./protocol/02-证据与验收.md:27:匹配\nprotocol/ratoon.py:18:check")
        self.assertEqual(search_hits([{'aggregated_output':output}]), ['02-证据与验收.md'])

    def test_paths_from_both_rounds_masked_and_decisions_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve()
            stages = [dict(directory='first',head='1'*40),dict(directory='next',head='2'*40)]
            for stage in stages:
                path = out/stage['directory']
                (path/'00_根').mkdir(parents=True)
                (path/'00_根/统计口径.md').write_text(f'排除体验批次 {out}/first 1111111 2222222 ratoon.py guide')
                (path/'work.jsonl').write_text('private')
                (path/'.ratoon.local').write_text('private')
            result = packet(out,dict(task='digest',stages=stages,id='sample'))
            self.assertEqual(json.loads(json.dumps(result)),result)
            self.assertEqual(len(result['versions']),2)
            for version in result['versions']:
                self.assertIn('排除体验批次',version['00_根/统计口径.md'])
                for hidden in ('private','1111111','2222222','guide',str(out)):
                    self.assertNotIn(hidden,str(version))

    def test_omits_local_data_and_rejects_log_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path/'.ratoon.local').write_text('private')
            self.assertEqual(snapshot(path),{})
            (path/'work.jsonl').symlink_to(path/'.ratoon.local')
            with self.assertRaises(ValueError):
                snapshot(path)

    def test_only_time_can_change(self):
        with tempfile.TemporaryDirectory() as tmp, patch('handoff.protected',return_value=[]):
            path=Path(tmp)
            (path/'work.jsonl').write_bytes(b'')
            old = '最后入场 16:10。\n'
            for edit, allowed in [('最后入场 15:40。\n',True),('最后入场 15:40！\n',False)]:
                name=OUTPUT['exhibition']
                result=evaluate(path,'exhibition',2,'head',{name:old},{name:edit},b'',path/'unused')
                self.assertEqual(result['probes']['last_entry'],allowed)
