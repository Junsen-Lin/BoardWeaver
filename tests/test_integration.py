"""Offline logic checks. The synthetic inventories are not editor acceptance evidence."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import boardweaver as bw
import clarify
from tools.generate_boards import parts


ROOT = Path(__file__).resolve().parents[1]
BOARDS = ROOT/'examples'/'boards'


def inventory(board):
    items = {}
    for ref, (fp, value, nets) in parts(board).items():
        items[ref] = dict(footprint=fp, name=fp, value=value,
                          pins={str(i): n for i, n in enumerate(nets, 1)})
    return dict(parts=items, sha256=bw.hashes(BOARDS/board), version='fixture')


def case(name):
    return (bw.load(ROOT/'examples'/'cases'/(name+'.json')),
            bw.load(ROOT/'evidence'/'model'/(name+'.json')))


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.boards = {b: inventory(b) for b in 'HAB'}

    def diagnose(self, c, record):
        return bw.diagnose(c, record, self.boards, replay=True)

    def test_recorded_cases(self):
        for name, status in [('single','PASS'), ('combined','REPAIR'),
                             ('unknown','ASK'), ('infeasible','UNSAT')]:
            with self.subTest(name=name):
                d = self.diagnose(*case(name))
                self.assertEqual(d['result']['status'], status)
                self.assertEqual(bool(d['approval']), status == 'REPAIR')
        with self.assertRaisesRegex(ValueError, '线序冲突'):
            self.diagnose(*case('reversed'))

    def test_trace_follows_pins(self):
        child = self.boards['A']['parts']
        child['R17'] = child.pop('R1')
        for item in child.values():
            item['pins'] = {k: 'alias' if v == 'SDA_A' else v for k,v in item['pins'].items()}
        trace = self.diagnose(*case('combined'))['trace']['A']
        self.assertEqual(trace['pullups']['SDA'], 'R17')
        self.assertEqual(trace['nets']['SDA'], 'alias')
        child['U1']['pins']['6'] = child['U1']['pins']['1']
        with self.assertRaises(ValueError):
            self.diagnose(*case('combined'))

    def test_reject_invalid_constraints(self):
        for field, value in [('stock',[True]), ('vmax',5), ('source',''), ('tolerance',1),
                             ('dnp',['H']), ('cap_pf',dict(A=[1,1],B=[2,2],AB=[300,260]))]:
            c, record = case('combined')
            c['facts'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.diagnose(c, record)

    def test_model_cannot_grant_permission(self):
        c, record = case('combined')
        for changes in (dict(jumpers=['A','B']), dict(resistors=['H']), dict(states=['A','A'])):
            reply = json.loads(record['raw'])
            reply['task'].update(changes)
            with self.assertRaises(ValueError):
                self.diagnose(c, dict(record, raw=json.dumps(reply)))
        for changes in (dict(unresolved='权限冲突'), dict(proof={'states':'捏造的引文'})):
            reply = dict(json.loads(record['raw']), **changes)
            with self.assertRaises(ValueError):
                self.diagnose(c, dict(record, raw=json.dumps(reply)))

    def test_approval_binds_inputs_and_frozen_roles(self):
        c, record = case('combined')
        d = self.diagnose(c, record)
        self.assertEqual(d['spec']['boards']['H']['choices'], [2200])
        self.assertEqual(d['spec']['boards']['A']['addresses'], [72])
        self.assertEqual(d['result']['plan']['addr'], dict(A=72,B=73))
        c['facts']['source'] += ' / revised'
        self.assertNotEqual(self.diagnose(c,record)['approval'], d['approval'])
        c, record = case('combined')
        self.boards['B']['sha256']['esch2'] = 'changed'
        self.assertNotEqual(self.diagnose(c,record)['approval'], d['approval'])
        with patch('sys.argv',['bw','case','model','out','--replay','before','--approve',d['approval']]):
            with self.assertRaisesRegex(ValueError, '回放'):
                bw.main()

    def test_revise_checks_locked_jumper(self):
        c, record = case('combined')
        d = self.diagnose(c, record)
        d['result']['plan']['addr']['A'] = 73
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, '锁定'):
            bw.revise(BOARDS, Path(tmp), d, c, self.boards)
        self.assertEqual(bw.hashes(BOARDS/'A'), self.boards['A']['sha256'])

    def test_reject_unapproved_readback(self):
        c, record = case('combined')
        d = self.diagnose(c, record)
        changed = deepcopy(self.boards)
        changed['H']['parts']['R1']['value'] = '5600'
        with tempfile.TemporaryDirectory() as tmp, patch.object(bw,'read_boards',return_value=changed):
            with self.assertRaisesRegex(ValueError, 'H .*超出批准范围'):
                bw.revise(BOARDS, Path(tmp), d, c, self.boards)

    def test_clarify_and_resolve(self):
        c, record = case('unknown')
        q = self.diagnose(c,record)['result']['question']
        answer = '据设计预算，AB 每线总电容不超过 0.290 nF。'
        value = dict(state='AB',quantity='0.290 nF',quote=answer,basis='设计预算',unresolved='')
        def update(v, confirmed='290'):
            reply = dict(request=answer, raw=json.dumps(v))
            return clarify.update(deepcopy(c),q,reply,confirmed)
        resolved = update(value)
        self.assertEqual(resolved['approved'], c['approved'])
        self.assertEqual(resolved['facts']['cap_pf']['AB'], [290,290])
        self.assertEqual(self.diagnose(resolved,record)['result']['status'], 'REPAIR')
        for change in (dict(state='B'),dict(basis='实测'),dict(unresolved='没有上界'),
                       dict(quantity='0.270 nF')):
            with self.assertRaises(ValueError):
                update(dict(value, **change))
        with self.assertRaises(ValueError):
            update(value, '280')
        answer = '设计预算给出的上界为 1290 pF。'
        with self.assertRaises(ValueError):
            update(dict(value, quantity='290 pF',quote='290 pF'))
