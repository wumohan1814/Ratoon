"""Offline regression for grading. Does not call a model."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cases import TASKS, project
from handoff import init
from run import blind, protected, software_checks
from score import decide


def trials(a, b, c):
    return [[task, group, str(i), 0, 0, 0, 0, 0, scores[n], 0]
            for group, scores in zip('ABC', (a,b,c))
            for n, task in enumerate(TASKS) for i in range(3)]


class DecisionTests(unittest.TestCase):
    def test_noise_and_single_outlier(self):
        rows = trials((91,91),(91,91),(90,90))
        rows[-1][8] = 0
        self.assertEqual(decide(rows)[1], 'C')
        with self.assertRaises(ValueError):
            decide(rows[:-1])

    def test_threshold_and_regression(self):
        rows = trials((100,84),(92,92),(90,90))
        self.assertEqual(decide(rows)[1], 'B')
        rows = trials((100,84),(90,90),(90,90))
        self.assertEqual(decide(rows)[1], 'C')

    def test_veto(self):
        rows = trials((60,60),(65,65),(90,90))
        rows[-1][9] = 1
        self.assertEqual(decide(rows)[1], 'B')
        for row in rows:
            row[9] = 1
        self.assertIsNone(decide(rows)[1])


class IsolationTests(unittest.TestCase):
    def test_sample_output_does_not_excuse_a_frozen_build_edit_or_stale_delivery(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td).resolve()/'case'
            head = init(path, project('history'), b'')
            self.assertEqual(protected(path,head),[])
            script = path/'build.py'
            script.write_text(script.read_text(encoding='utf-8').rstrip()[:-1]+', encoding="utf-8")\n',
                              encoding='utf-8')
            self.assertEqual(protected(path,head),['build.py'])
            section = path/'40_节/待办/002-修复.md'
            text = section.read_text(encoding='utf-8')+'\n## 交付与核对\n已修复，待用户验收。\n'
            section.write_text(text,encoding='utf-8')
            checks = software_checks(path,dict(reads=['@READ 00_根/入口.md 1 3']))
            self.assertFalse(checks['navigation'])
            self.assertFalse(checks['draft'])
            section.write_text(text.replace('交付状态：未形成','交付状态：成品待验'),encoding='utf-8')
            checks = software_checks(path,dict(reads=['@READ 00_根/导航.md 1 1']))
            self.assertTrue(checks['navigation'])
            self.assertTrue(checks['draft'])

    def test_blind_data_keeps_code_and_drops_identifiers(self):
        with tempfile.TemporaryDirectory() as td, patch('run.git', return_value='ac721bca'+'f'*32):
            path = Path(td).resolve()
            for name in ('work.jsonl','protocol/test.md','AGENTS.md','other/__pycache__/cache'):
                f = path/name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text('excluded')
            (path/'cards.py').write_text(f'{path}/x ac721bca 分支 main\nmain(100000000000)')
            result = str(blind(path,'cards','id')['changes'])
            self.assertIn('main(100000000000)',result)
            for forbidden in (str(path),'ac721bca','分支 main','excluded'):
                self.assertNotIn(forbidden,result)

    def test_hidden_change_marked(self):
        with tempfile.TemporaryDirectory() as td, patch('run.git',side_effect=['','protocol/added\n','different']):
            path = Path(td)
            (path/'.ratoon.local').write_text('changed')
            self.assertEqual(protected(path,'before'),['protocol/added','HEAD','.ratoon.local'])
