"""Offline dialogue tests. Model responses are fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import assistant
import clarify
from boardweaver import load, save


ROOT = Path(__file__).resolve().parents[1]


class WireDialogueTests(unittest.TestCase):
    def setUp(self):
        self.case = load(ROOT/'examples/cases/unknown.json')
        facts = self.case['facts']
        facts.update(bijective=True, min_margin=0.05)
        facts['wires']['A'] = [1, 2, None, None]
        self.q = dict(board='A', pin=3, options=[3, 4])
        self.answer = '根据教学线束核对表 W-1，H.J1.3 接到 A.J1.3。'
        self.fields = dict(board='A', pin='3', dest='3', quote=self.answer,
                           basis='教学线束核对表 W-1', unresolved='')

    def record(self, answer=None, **fields):
        return dict(request=self.answer if answer is None else answer,
                    raw=json.dumps(dict(self.fields, **fields)))

    def test_only_missing_pin_changes(self):
        expected = deepcopy(self.case)
        expected['facts']['wires']['A'][2] = 3
        expected['facts']['source'] += f' / {self.answer}（人工确认 A 3 3）'
        self.assertEqual(clarify.update_wire(self.case, self.q, self.record(), 'A 3 3'), expected)
        with self.assertRaises(ValueError):
            clarify.update_wire(self.case, self.q, self.record(), 'A 3 3')

    def test_invalid_observations_leave_case_untouched(self):
        before = deepcopy(self.case)
        for fields in (dict(unresolved='只是猜测'), dict(board='B'), dict(pin='4'), dict(dest='1'),
                       dict(dest='4'), dict(basis=''), dict(basis='编造'), dict(basis='接到'),
                       dict(quote='A.J1.3'), dict(answer=self.answer+'又接到 A.J1.4。')):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                clarify.update_wire(self.case, self.q, self.record(**fields), 'A 3 3')
        for bad in ('A.J1.30', 'BA.J1.3', 'A.J2.3','A.J1.3 尚未核实','A.J1.3 但有短路'):
            answer = self.answer.replace('A.J1.3', bad)
            with self.assertRaises(ValueError):
                clarify.update_wire(self.case, self.q, self.record(answer, quote=answer), 'A 3 3')
        with self.assertRaises(ValueError):
            clarify.update_wire(self.case, self.q, self.record(), 'A 3 4')
        self.assertEqual(self.case, before)

    def test_miswire_is_preserved_for_diagnosis(self):
        answer = self.answer.replace('A.J1.3', 'A.J1.4')
        reply = self.record(answer, dest='4', quote=answer)
        result = clarify.update_wire(self.case, self.q, reply, 'A 3 4')
        self.assertEqual(result['facts']['wires']['A'], [1, 2, 4, None])

    def test_written_observation_attribution(self):
        basis = '通断复核表 W-8'
        link = 'H.J1.3 接到 A.J1.3'
        for verb in ('标明', '显示', '记载', '载明'):
            answer = f'{basis}{verb}：{link}。'
            with self.subTest(verb=verb):
                case = deepcopy(self.case)
                reply = self.record(answer, basis=basis, quote=link)
                clarify.update_wire(case, self.q, reply, 'A 3 3')
                self.assertEqual(case['facts']['wires']['A'][2], 3)
        for label, statement in [(basis, '未标明'), (basis, '推测'), (basis, '显示可能'),
                                 (basis+'推测', '记载'), (basis, '显示附加条件下')]:
            answer = f'{label}{statement}：{link}。'
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                clarify.update_wire(self.case, self.q, self.record(answer,basis=label,quote=link), 'A 3 3')

    def test_rejected_confirmation_can_retry_same_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = dict(status='ASK_WIRE', question=dict(self.q, text='请核实线束。'))
            record = dict(self.record(), instructions=clarify.protocol(result)[0])
            save(root/'case.json', self.case)
            save(root/'decision.json', dict(result=result))
            save(root/'reply.json', record)
            (root/'answer.txt').write_text(self.answer, encoding='utf-8')
            out = root/'confirmed'
            cmd = [sys.executable, '-X', 'utf8', str(ROOT/'clarify.py'), str(root),
                   str(root/'answer.txt'), str(out), '--record', str(root/'reply.json'), '--confirm-wire']
            bad = subprocess.run(cmd+['A 3 4'], capture_output=True, encoding='utf-8')
            self.assertEqual(bad.returncode, 1)
            self.assertIn('核查未完成', bad.stderr)
            self.assertNotIn('Traceback', bad.stderr)
            self.assertFalse(out.exists())
            good = subprocess.run(cmd+['A 3 3'], capture_output=True, encoding='utf-8')
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertEqual(load(out/'case.json')['facts']['wires']['A'], [1,2,3,None])

    def test_connection_predicate_belongs_to_the_quoted_evidence(self):
        basis = '装配通断复核表 T9'
        for subject in ('H.J1.3 与 A.J1.3', 'A.J1.3 和 H.J1.3'):
            for predicate in ('相连', '已导通'):
                quote = f'{subject} {predicate}'
                answer = f'据{basis}，{quote}。'
                case = deepcopy(self.case)
                clarify.update_wire(case, self.q, self.record(answer,basis=basis,quote=quote), 'A 3 3')
                self.assertEqual(case['facts']['wires']['A'][2], 3)
                with self.assertRaises(ValueError):
                    clarify.update_wire(self.case, self.q, self.record(answer,basis=basis,quote=subject), 'A 3 3')
        for tail in ('可能相连', '尚未导通', '相连是设计目标', '相连，但检测发现断路'):
            quote = 'H.J1.3 与 A.J1.3 '+tail
            answer = f'据{basis}，{quote}。'
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                clarify.update_wire(self.case, self.q, self.record(answer,basis=basis,quote=quote), 'A 3 3')

    def test_wire_then_capacitance_in_replay(self):
        rec = load(ROOT/'evidence/model/unknown.json')
        cap = load(ROOT/'evidence/reply/reply.json')
        replies = [rec, self.record(), cap]
        answers = ['yes', '', 'yes', self.answer, 'A 3 3', cap['request'], '290']
        with tempfile.TemporaryDirectory() as tmp, patch('builtins.input', side_effect=answers), \
                patch('assistant.model.extract', side_effect=replies) as extract, patch('builtins.print'):
            out = Path(tmp)/'chat'
            assistant.talk(self.case, ROOT/'examples/boards', out, 'offline', ROOT/'evidence/combined/before')
            steps = [load(out/f'step{i}'/'decision.json') for i in range(3)]
            self.assertEqual([d['result']['status'] for d in steps], ['ASK_WIRE', 'ASK', 'UNSAT'])
            self.assertTrue(all(d['approval'] is None for d in steps))
            self.assertEqual(steps[-1]['spec']['min_margin'], .05)
            self.assertEqual(extract.call_args_list[1].args,
                             (self.answer, 'offline', *clarify.protocol(steps[0]['result'])))
