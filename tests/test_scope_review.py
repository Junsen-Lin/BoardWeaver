"""An omitted assembly is visible and cannot be dropped with a blanket yes."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import assistant
import boardweaver as bw
import model


ROOT = Path(__file__).resolve().parents[1]
BOARDS = ROOT/'examples/boards'
BEFORE = ROOT/'evidence/combined/before'


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.case = bw.load(ROOT/'examples/cases/combined.json')
        self.task = dict(self.case['approved'],states=['A','B'])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)

    def confirm(self,answers,new=False):
        req = '新任务' if new else self.case['request']
        with patch('builtins.print'), patch('builtins.input',side_effect=answers):
            return assistant.confirm_task(self.case,req,self.task,BOARDS,self.out,BEFORE)

    def test_omission_detected_before_yes(self):
        with self.assertRaisesRegex(ValueError,'独立核对'):
            self.confirm(['yes'])
        text = bw.load(self.out/'scope.json')['AB']
        for item in ('地址冲突','电流','5 个位号'):
            self.assertIn(item,text)

    def test_new_request_needs_independent_fields_and_exclusion(self):
        with self.assertRaisesRegex(ValueError,'states'):
            self.confirm(['A B AB'],True)
        fields = ['A B','B A','B']
        self.assertFalse(self.confirm(fields+['yes'],True))
        self.assertTrue(self.confirm(fields+['排除 AB','yes'],True))

    def test_unused_harness_not_required(self):
        c = self.case
        c['approved'] = dict(states=['A'],jumpers=[],resistors=[])
        c['request'] = '只接 A，冻结所有改动。'
        r = dict(task=c['approved'],proof=dict.fromkeys(c['approved'],c['request']),unresolved='')
        record = dict(request=c['request'],raw=json.dumps(r))
        reports = bw.read_boards(BOARDS,None,BEFORE)
        for wire in ([1,2,4,3],[1,2,None,None],None):
            c['facts']['wires']['B'] = wire
            d = bw.diagnose(c,record,reports,True)
            self.assertEqual(d['result']['status'],'PASS')
            self.assertIsNone(d['approval'])
            self.assertIn('无法评估',d['scope']['AB'])

    def test_explicit_reference_evidence(self):
        for ref in ('A.R1','A.R170','B.R17','H.R17'):
            self.assertFalse(model.cited_ref('允许改 A.R17。',ref))
        for text in ('A.R17', 'A 上的 R17', 'A 的 R31、R17', '两板各自的 R17'):
            self.assertTrue(model.cited_ref(text,'A.R17'))
        for b in 'AB':
            self.assertTrue(model.cited_ref('两边都允许换 R17',b+'.R17'))
            self.assertFalse(model.cited_ref('两边只允许一块换 R17',b+'.R17'))
        for refs in (['H.R17'],['A.R17']*2,['R31']):
            with self.assertRaises(ValueError):
                model.canonical(dict(states=['AB'],resistors=[],jumpers=[],refs=refs))
