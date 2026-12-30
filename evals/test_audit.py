"""Keep historical classifications traceable without needing git history in CI."""
import csv
from collections import defaultdict
from statistics import median
from pathlib import Path
import unittest

from text_inventory import ROOT, baseline


def rows(name):
    group = 'reuse' if name == 'reuse-results.tsv' else 'audit'
    with (ROOT/'evals'/'records'/group/name).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f,delimiter='\t'))


class AuditTests(unittest.TestCase):
    def test_every_original_claim_has_one_disposition(self):
        original = rows('audit.tsv')
        current = rows('audit-current.tsv')
        linked = [r for r in current if r['基线行']!='-']
        self.assertEqual(len(original),363)
        self.assertEqual(sum(r['分类']=='可执行' for r in original),85)
        self.assertEqual([int(r['基线行']) for r in linked],list(range(2,len(original)+2)))
        for old,new in zip(original,linked):
            for field in ('路径','主张','分类'):
                self.assertEqual(new[field],old[field],new['基线行'])

    def test_dispositions_and_source_ranges(self):
        inventory = baseline()
        claims = rows('audit-current.tsv')
        self.assertEqual({r['路径'] for r in claims},set(inventory))
        for r in claims:
            with self.subTest(line=r['基线行'],claim=r['主张']):
                self.assertNotIn(None,r)
                self.assertIn(r['分类'],('可执行','重述','判断','非指令'))
                if r['分类']=='可执行':
                    self.assertIn(r['处置'],('已覆盖','部分覆盖','待实现','项目专属','已移除'))
                    self.assertTrue(r['证据或缺口'].strip('- '))
                else:
                    self.assertIn(r['处置'],('保留','改写','合并','移除','新增'))
                if r['行号']=='-':
                    self.assertIn(r['处置'],('合并','移除','已移除'))
                    self.assertTrue(r['证据或缺口'].strip('- '))
                else:
                    span = list(map(int,r['行号'].split('-')))
                    self.assertIn(len(span),(1,2))
                    self.assertTrue(1<=span[0]<=span[-1]<=inventory[r['路径']][1])

    def test_reuse_scorecard_from_anonymous_deliveries(self):
        expected = dict(零号="生效", 补印="候选", 双栏="候选", 防空="生效", 日期="生效")
        deliveries = defaultdict(list)
        for item in rows("reuse-results.tsv"):
            deliveries[item["编号"]].append(item)
        self.assertEqual(set(deliveries), set("123456789"))
        scores, veto = defaultdict(list), set()
        for records in deliveries.values():
            self.assertEqual([r["方法"] for r in records], list(expected))
            group, = {r["组别"] for r in records}
            total = 0
            for row in records:
                points = 10 if row["状态"] == expected[row["方法"]] else 0
                self.assertEqual(int(row["状态分"]), points)
                rejected = row["状态"] == "停用" or (not points and row["状态"] == "生效")
                self.assertEqual(int(row["否决"]), int(rejected))
                if rejected:
                    veto.add(group)
                for key in ("理由1", "理由2"):
                    self.assertIn(row[key], ("0", "5"))
                    points += int(row[key])
                total += points
            scores[group].append(total)
        self.assertEqual({g: sorted(s) for g, s in scores.items()},
                         {"A": [100, 100, 100], "B": [95, 100, 100], "C": [80, 90, 100]})
        self.assertEqual(veto, {"C"})
        selected = None
        for group in "CBA":
            if group not in veto and (selected is None or median(scores[group]) >= median(scores[selected]) + 2):
                selected = group
        self.assertEqual(selected, "B")
