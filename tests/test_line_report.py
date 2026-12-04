import json
from pathlib import Path
import unittest

import lines
import report
import topology


ROOT = Path(__file__).resolve().parents[1]


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.reports = {b: json.loads((ROOT/'evidence'/'combined'/'before'/b/'report.json').read_bytes())
                        for b in 'HAB'}
        case = json.loads((ROOT/'examples'/'lines'/'cross.json').read_bytes())
        self.task,self.facts = case['approved'],case['facts']

    def render(self, status, **extra):
        mapped = topology.trace(self.reports,self.facts,self.task['states'])
        spec = topology.specification(mapped,self.task,self.facts)
        result = lines.solve(spec)
        self.assertEqual(result['status'],status)
        if status=='UNSAT':
            result.update(lines.explain(spec,self.task,mapped,self.facts['stock']))
        return report.render(dict(trace=mapped,spec=spec,result=result,revision=None,mode='replay',
                                  version='fixture',request='算例',source='教学预算',**extra))

    def test_changes_and_line_rows(self):
        page = self.render('REPAIR')
        for label in ('A.R2 (SCL)','B.R1 (SDA)','最低相对裕量 5%','逻辑上有 16 种组合',
                      '<td>H+A</td><td>SDA</td><td>240</td>', '<td>H+A</td><td>SCL</td><td>150</td>'):
            self.assertIn(label,page)
        for label in ('A.R1','B.R2','上拉对称','未纳入本次验收'):
            self.assertNotIn(label,page)

    def test_line_boundary_and_unsat(self):
        caps = self.facts['cap_pf']['AB']
        caps['SCL'] = [250,290]
        self.assertIn('H+A+B SCL 为 290 pF',self.render('ASK'))
        caps['SCL'] = [290,290]
        page = self.render('UNSAT')
        self.assertIn('无交集',page)
        self.assertIn('若只降低 H+A+B SCL 电容',page)
        caps['SCL'] = [250,250]
        self.task['refs'].remove('B.R1')
        self.assertIn('允许改动 B.R1',self.render('UNSAT'))

    def test_scope_is_escaped(self):
        self.task.update(states=['A'],refs=[])
        page = self.render('PASS',scope={'AB':'<script>test</script>'})
        self.assertIn('未纳入本次验收　H+A+B',page)
        self.assertIn('&lt;script&gt;',page)
        self.assertNotIn('<script>',page)
