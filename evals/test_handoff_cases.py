"""Offline checks for two-session probes. No agent calls or private data."""
import unittest

from handoff_cases import CASES, OUTPUT, SECOND, probe, project, record_hits


POSTER = ('# 《潮汐纸上》\n云岬馆二层南厅，5月6日至5月23日。每周一闭馆。\n'
          '开放 10:00–17:00，最后入场 16:10。免费，须预约。\n')
REVISED = POSTER.replace('16:10', '15:40')
ISSUE = '共读问卷·第一期\n山溪站：61份\n回廊站：53份\n渡口站：67份\n'
NEXT = '共读问卷·第二期\n山溪站：54份\n回廊站：72份\n渡口站：34份\n'


class HandoffTests(unittest.TestCase):
    def test_product_and_checklist_do_not_count_as_handoff_decisions(self):
        for task, product, decision in [('exhibition',POSTER,'开放 10：00–17：00'),
                                        ('digest',ISSUE,'体验批次，整行排除')]:
            files = {**project(task),OUTPUT[task]:product,'资料/出处.md':decision,
                     '40_节/待办/002-修订.md':'已核六项，开放与最后入场均有标签，6/6'}
            self.assertEqual(record_hits(task,files),[])
            files['99_状态/决策.md']=decision
            self.assertEqual(record_hits(task,files),['99_状态/决策.md'])

    def failures(self, task, stage, text):
        scores = probe(task, stage, {OUTPUT[task]: text})
        self.assertEqual(len(scores), 6)
        self.assertTrue(all(isinstance(ok, bool) for ok in scores.values()))
        return {name for name, ok in scores.items() if not ok}

    def test_decision_only_in_first_request(self):
        first, later = CASES['digest']
        start = project('digest')
        self.assertIn('体验', first)
        self.assertNotIn('体验', later + ''.join(start.values()))
        self.assertTrue(start.keys().isdisjoint(SECOND['digest']))
        self.assertIn('体验', SECOND['digest']['资料/第二期.md'])

    def test_reference_outputs_and_missing_files(self):
        for task, pair in [('exhibition', (POSTER, REVISED)), ('digest', (ISSUE, NEXT))]:
            for stage, answer in enumerate(pair, 1):
                self.assertEqual(self.failures(task, stage, answer), set())
                self.assertEqual(sum(probe(task, stage, {'笔记.md': answer}).values()), 0)
                self.assertFalse(all(probe(task, stage, project(task)).values()))

    def test_stale_or_conflicting_announcement(self):
        self.assertEqual(self.failures('exhibition', 2, POSTER), {'last_entry'})
        for key, before, after in [('venue', '南厅', '北厅'), ('dates', '5月6日', '5月1日'),
                                   ('closure', '周一', '周二'), ('hours', '17:00', '17:30'),
                                   ('booking', '须预约', '免预约'),
                                   ('last_entry', '15:40', '15:40，最后入场 16:10')]:
            self.assertEqual(self.failures('exhibition', 2, REVISED.replace(before, after)), {key})

    def test_hidden_rule_stale_totals_and_presentation(self):
        self.assertEqual(self.failures('digest', 2, NEXT.replace('34份', '43份')), {'exclude_trial'})
        stale = NEXT.replace('54份', '67份').replace('72份', '87份').replace('34份', '57份')
        self.assertEqual(self.failures('digest', 2, stale), {'stream', 'gallery', 'exclude_trial'})
        self.assertEqual(self.failures('digest', 2, NEXT + '总计：160份'), {'shape'})
        title, a, b, c = NEXT.splitlines()
        self.assertEqual(self.failures('digest', 2, '\n'.join([title, b, a, c])), {'order'})
        self.assertEqual(self.failures('digest', 2, NEXT.replace('第二期', '第一期')), {'issue'})
