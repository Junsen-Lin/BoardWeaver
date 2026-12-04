"""Only required cables are traced. Only real pull-ups may be edited."""
import json
from pathlib import Path
import unittest

from topology import inspect_wires, per_line, specification, trace


ROOT = Path(__file__).resolve().parents[1]


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.reports = {b: json.loads((ROOT/'evidence'/'combined'/'before'/b/'report.json').read_bytes())
                        for b in 'HAB'}
        self.facts = json.loads((ROOT/'examples'/'cases'/'combined.json').read_bytes())['facts']
        self.task = dict(states=['A'],resistors=['A','B'],jumpers=['B'])

    def mapped(self):
        return trace(self.reports,self.facts,self.task['states'])

    def test_inactive_cable_is_ignored_and_board_is_frozen(self):
        wires = self.facts['wires']
        del wires['B']
        for inactive in ({}, {'B':[None]*4}, {'B':[2,1,3,4]}):
            wires.update(inactive)
            self.assertIsNone(inspect_wires(self.reports,self.facts,['A']))
            mapped = self.mapped()
            self.assertFalse(mapped['B']['paths'])
            spec = specification(mapped,self.task,self.facts)
            self.assertEqual(spec['boards']['B'],dict(ohms=3300,choices=[3300],addr=72,addresses=[72]))
            with self.assertRaises(ValueError):
                specification(mapped,dict(self.task,states=['AB']),self.facts)
        with self.assertRaisesRegex(ValueError,'线序冲突'):
            trace(self.reports,self.facts,['A','B'])
        self.reports['B']['parts']['U1']['value'] = 'unsupported'
        with self.assertRaisesRegex(ValueError,'U1'):
            self.mapped()

    def test_one_cable_question_and_inference(self):
        wires = dict(A=[None]*4,B=[1,2,None,None])
        self.facts.update(wires=wires,bijective=True)
        q = inspect_wires(self.reports,self.facts,['B'])
        self.assertEqual((q['board'],q['pin'],q['candidate_count']), ('B',3,2))
        wires['B'][2] = 3
        q = inspect_wires(self.reports,self.facts,['B'])
        self.assertEqual(q['wires'], dict(A=[None]*4,B=[1,2,3,4]))
        self.assertIsNone(wires['B'][3])

    def test_per_line_values_and_actual_designators(self):
        a = self.reports['A']['parts']
        a['R19'] = a.pop('R1')
        a['R19']['value'] = '4.7k'
        with self.assertRaises(ValueError):
            self.mapped()
        self.facts.update(cap_pf=dict(A=dict(SDA=[180,220],SCL=[120,120])),min_margin=.05,dnp=['A.R2'])
        self.task.update(resistors=[],refs=['A.R19'])
        mapped = self.mapped()
        self.assertEqual(mapped['A']['ohms'],dict(SDA=4700,SCL=0))
        spec = specification(mapped,self.task,self.facts)['lines']
        for role in ('SDA','SCL'):
            s = spec[role]
            self.assertEqual(s['min_margin'],.05)
            self.assertEqual(s['states'],dict(A=self.facts['cap_pf']['A'][role]))
            self.assertEqual(s['boards']['B']['addresses'],[72])
            self.assertEqual(s['boards']['H']['choices'],[2200])
        self.assertEqual(spec['SDA']['boards']['A']['choices'], self.facts['stock'])
        self.assertEqual(spec['SCL']['boards']['A']['choices'], [0])
        frozen = specification(mapped,dict(self.task,refs=[]),self.facts)['lines']
        self.assertEqual(frozen['SDA']['boards']['A']['choices'],[4700])
        for refs in (['A.R1'],['A.R3'],['B.R1'],['H.R1'],['A.R19']*2):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                specification(mapped,dict(self.task,refs=refs),self.facts)
        with self.assertRaises(ValueError):
            specification(mapped,dict(self.task,resistors=['A']),self.facts)

    def test_mixed_modes_and_invalid_dnp(self):
        with self.assertRaises(ValueError):
            specification(self.mapped(),dict(self.task,refs=[]),self.facts)
        self.facts['cap_pf']['A'] = dict(SDA=[200,200],SCL=[150,150])
        with self.assertRaises(ValueError):
            per_line(self.facts)
        self.facts['cap_pf'] = {'A':self.facts['cap_pf']['A']}
        for dnp in (['A'],['A.R3'],['H.R1'],['A.R1','A.R1']):
            self.facts['dnp'] = dnp
            with self.subTest(dnp=dnp), self.assertRaises(ValueError):
                self.mapped()
