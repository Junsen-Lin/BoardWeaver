"""Synthetic wiring observations on the bundled editor exports."""
from collections import Counter
from itertools import combinations, permutations, product
import json
from pathlib import Path
import unittest

from topology import inspect_wires, trace


ROOT = Path(__file__).resolve().parents[1]


class WiringTests(unittest.TestCase):
    def setUp(self):
        self.reports = {b: json.loads((ROOT/'evidence'/'combined'/'before'/b/'report.json').read_bytes())
                        for b in 'HAB'}
        self.facts = json.loads((ROOT/'examples'/'cases'/'combined.json').read_bytes())['facts']
        self.facts['bijective'] = True

    def check(self):
        return inspect_wires(self.reports, self.facts)

    def test_signal_swap(self):
        w = self.facts['wires']
        w['B'] = [1,2,None,None]
        q = self.check()
        self.assertEqual((q['status'],q['board'],q['pin'],q['options'],q['candidate_count']),
                         ('ASK_WIRE','B',3,[3,4],2))
        w['B'][2] = 4
        self.assertEqual(self.check()['status'], 'BLOCKED')
        w['B'][2] = 3
        self.assertEqual(self.check()['wires']['B'], [1,2,3,4])
        self.assertIsNone(w['B'][3])
        with self.assertRaises(ValueError):
            trace(self.reports, self.facts)

    def test_more_uncertain_cable_first(self):
        self.facts['wires'] = dict(A=[1,2,None,None], B=[1,None,None,None])
        q = self.check()
        self.assertEqual((q['board'],q['pin'],q['candidate_count']), ('B',2,12))
        self.facts['wires']['B'][1] = 2
        self.assertEqual(self.check()['candidate_count'],4)

    def test_reject_unconfirmed_and_invalid(self):
        self.facts['bijective'] = False
        self.assertEqual(self.check()['status'], 'BLOCKED')
        self.facts['wires']['A'] = [1,2,3,None]
        del self.facts['bijective']
        self.assertEqual(self.check()['status'], 'BLOCKED')
        for value in (None, False, 1, 'true'):
            self.facts['bijective'] = value
            self.assertEqual(self.check()['status'], 'BLOCKED')
        self.facts['bijective'] = True
        for value in (0, 5, 1, True, '3', 3.0, [3,4], []):
            self.facts['wires']['A'][2] = value
            self.assertEqual(self.check()['status'], 'BLOCKED')
        self.facts['wires']['A'][2] = 3
        jack = self.reports['A']['parts']['J1']['pins']
        jack['4'] = jack['3']
        self.assertEqual(self.check()['status'], 'BLOCKED')

    def compare(self, good, known, orders):
        options = {b: [p for p in permutations(range(1,5))
                       if all(p[i]==good[b][i] for i in known[b])] for b in 'AB'}
        totals = Counter()
        for pair in product(options['A'], options['B']):
            totals['cases'] += 1
            actual = dict(zip('AB',pair))
            self.facts['wires'] = {b: [p if i in known[b] else None
                                       for i,p in enumerate(actual[b])] for b in 'AB'}
            q = self.check()
            self.assertEqual(q['candidate_count'],len(options['A'])*len(options['B']))
            while q['status']=='ASK_WIRE':
                b,i = q['board'],q['pin']-1
                self.assertIsNone(self.facts['wires'][b][i])
                self.assertIn(actual[b][i],q['options'])
                self.facts['wires'][b][i] = actual[b][i]
                totals['adaptive'] += 1
                q = self.check()
            self.assertEqual(q['status'], 'CONFIRMED' if actual==good else 'BLOCKED')
            if actual==good:
                totals['accepted'] += 1
                self.assertEqual(q['wires'], {b:list(v) for b,v in actual.items()})
                trace(self.reports, dict(self.facts,wires=q['wires']))

            # Fixed pin order. Skip known/inferable pins and stop at the first mismatch.
            for order in orders:
                done = {b:len(known[b]) for b in 'AB'}
                for n,b in enumerate(order):
                    i = order[:n].count(b)
                    if i in known[b] or done[b]==3:
                        continue
                    totals[order] += 1
                    done[b] += 1
                    if actual[b][i]!=good[b][i]:
                        break
                else:
                    self.assertEqual(actual,good)
        return totals

    def test_all_576_pairs_and_partial_observations(self):
        # Change both ends so straight-through is wrong. Truth is set independently.
        for board, port, i, j in [('H','J1','1','2'), ('B','J1','3','4')]:
            pins = self.reports[board]['parts'][port]['pins']
            pins[i],pins[j] = pins[j],pins[i]
        good = dict(A=(2,1,3,4), B=(1,2,4,3))
        orders = sorted({''.join(p) for p in permutations('AAABBB')})
        subsets = [c for n in range(3) for c in combinations(range(4),n)]
        prefix, all_cases = Counter(), Counter()
        for a,b in product(subsets,repeat=2):
            counts = self.compare(good,dict(A=a,B=b),orders)
            if not a and not b:
                empty = counts
            if a==tuple(range(len(a))) and b==tuple(range(len(b))):
                prefix.update(counts)
            all_cases.update(counts)

        def summary(totals):
            keys = ('cases','accepted','adaptive','AAABBB','ABABAB','BABABA')
            return tuple(totals[k] for k in keys)+(min(totals[k] for k in orders),)

        self.assertEqual(summary(empty), (576,1,774,800,774,774,774))
        self.assertEqual(summary(prefix), (1024,9,1398,1470,1398,1398,1398))
        self.assertEqual(summary(all_cases), (3600,121,5094,5396,5224,5224,5224))
