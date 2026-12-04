"""Check quoted engineering evidence even when the model claims there is no ambiguity."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import clarify
from boardweaver import load


ROOT = Path(__file__).resolve().parents[1]


def cap_reply(answer, **fields):
    value = dict(state='AB', quantity='290 pF', quote=answer, basis='设计预算', unresolved='')
    return dict(request=answer, raw=json.dumps(dict(value, **fields)))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.case = load(ROOT/'examples/cases/unknown.json')
        self.q = dict(state='AB', text='AB 每线总电容上界？')

    def test_old_replies_keep_exact_common_bound_and_source(self):
        for path in ('reply', 'dialogue'):
            reply = load(ROOT/'evidence'/path/'reply.json')
            c = clarify.update(deepcopy(self.case), self.q, reply, '290')
            self.assertEqual(c['facts']['cap_pf']['AB'], [290, 290])
            self.assertEqual(c['facts']['source'], self.case['facts']['source']+' / '+reply['request'])

    def test_common_bound_rejects_partial_or_contradictory_evidence(self):
        before = deepcopy(self.case)
        for fact in ('AB SDA 总电容上界为 290 pF，SCL 待测',
                     'AB SDA 单次实测为 290 pF',
                     'AB 两根线的总电容上界为 290 pF',
                     'AB 每线总电容为 290 pF',
                     'AB 每线总电容上界不是 290 pF',
                     'AB 每线总电容上界为 290 pF，尚待测量',
                     'A 单接时每线总电容上界为 290 pF',
                     'AB 待定，B 单接时每线总电容不超过 290 pF',
                     'AB 每线总电容上界为 290 pF，另有记录为 310 pF'):
            with self.subTest(fact=fact), self.assertRaises(ValueError):
                clarify.update(self.case, self.q, cap_reply('据设计预算，'+fact), '290')
        for source in ('单次实测', '待核设计预算', '猜测', '仅一次测量推算的预算',
                       'A 单接时的预算', 'SDA 预算表'):
            answer = '据'+source+'，AB 每线总电容上界为 290 pF。'
            with self.assertRaises(ValueError):
                clarify.update(self.case, self.q, cap_reply(answer, basis=source), '290')
        self.assertEqual(self.case, before)

    def test_per_line_reply_changes_only_one_bound(self):
        self.case['facts']['cap_pf']['AB'] = dict(SDA=[250, 310], SCL=[260, 300])
        q = dict(self.q, line='SDA')
        shape = clarify.protocol(dict(status='ASK', question=q))[1]
        self.assertIn('line', shape['required'])
        answer = '根据设计预算，AB 装配时 SDA 的总电容上界为 0.290 nF。'
        fields = dict(line='SDA', quantity='0.290 nF')
        for bad in (dict(line='SCL'), dict(line=None), dict(quote='总电容上界为 0.290 nF')):
            with self.assertRaises(ValueError):
                clarify.update(self.case, q, cap_reply(answer, **dict(fields, **bad)), '290')
        with self.assertRaises(ValueError):
            clarify.update(self.case, q, cap_reply(answer.replace('SDA','SCL'), **fields), '290')
        clarify.update(self.case, q, cap_reply(answer, **fields), '290')
        self.assertEqual(self.case['facts']['cap_pf']['AB'], dict(SDA=[290, 290], SCL=[260, 300]))
        self.assertIn('人工确认 AB/SDA 290 pF', self.case['facts']['source'])

    def test_verified_absence_of_short_circuit(self):
        self.case['facts'].update(bijective=True)
        self.case['facts']['wires']['A'][2:] = [None, None]
        q = dict(board='A', pin=3, options=[3, 4])
        value = dict(board='A', pin='3', dest='3', quote='H.J1.3 接到 A.J1.3',
                     basis='核对表 W-1', unresolved='')
        def update(note):
            answer = '按核对表 W-1，H.J1.3 接到 A.J1.3，'+note
            record = dict(request=answer, raw=json.dumps(value))
            return clarify.update_wire(deepcopy(self.case), q, record, 'A 3 3')
        for note in ('确认无短路', '已确认无开路和短路'):
            self.assertEqual(update(note)['facts']['wires']['A'][2], 3)
        for note in ('待测', '尚未确认无短路', '有短路', '确认无短路，但存在断路', '只是图纸要求'):
            with self.subTest(note=note), self.assertRaises(ValueError):
                update(note)
