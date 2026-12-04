"""Replay model decisions on a verified native export without sending the labels."""
from pathlib import Path
import unittest

import boardweaver as bw
import model


ROOT = Path(__file__).resolve().parents[1]
EX = ROOT/'examples/lines'
EV = ROOT/'evidence/lines'


class IntentTests(unittest.TestCase):
    def test_request_to_engineering_decision(self):
        reports = bw.read_boards(EX/'boards',None,EV/'challenge/before')
        source = bw.load(EX/'challenge.json')
        for name, records in [('holdout','language'),('blind','blind'),('final_set','final')]:
            for i,item in enumerate(bw.load(EX/(name+'.json')),1):
                with self.subTest(group=name,number=i):
                    rec = bw.load(EV/records/(str(i)+'.json'))
                    self.assertEqual(rec['instructions'],model.LINE_INSTRUCTION)
                    self.assertEqual(rec['request'],item['request'])
                    task = item['expected']
                    c = dict(source,request=item['request'],approved=task or source['approved'])
                    if not task:
                        with self.assertRaisesRegex(ValueError,'需要核实用户意图'):
                            bw.diagnose(c,rec,reports,True)
                        continue
                    data = bw.diagnose(c,rec,reports,True)
                    self.assertEqual(set(data.get('scope',{})),{'A','B','AB'}-set(task['states']))
                    result = data['result']
                    self.assertEqual(bool(data['approval']),result['status']=='REPAIR')
                    if result['plan']:
                        for b,initial in data['trace'].items():
                            for k,ref in initial['pullups'].items():
                                if b+'.'+ref not in task['refs']:
                                    self.assertEqual(result['plan']['ohms'][b][k],initial['ohms'][k])
                        self.assertTrue(all(not row['errors'] for pair in result['verified'].values()
                                            for row in pair.values()))
