"""Role mapping checks on in-memory copies of the recorded editor output."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import boardweaver as bw
import clarify
import report


ROOT = Path(__file__).resolve().parents[1]
DEFAULT = {
    'H': dict(controller='J3', port_a='J1', port_b='J2'),
    'A': dict(sensor='U1', jumper='JP1', decoupling='C1', connector='J1', alert_pullup='R3'),
    'B': dict(sensor='U1', jumper='JP1', decoupling='C1', connector='J1', alert_pullup='R3'),
}
RENAMED = {
    'H': dict(controller='CN5', port_a='CN3', port_b='CN9'),
    'A': dict(sensor='U7', jumper='JP8', decoupling='C12', connector='CN6', alert_pullup='R74'),
    'B': dict(sensor='U4', jumper='JP5', decoupling='C19', connector='CN8', alert_pullup='R35'),
}


class PortabilityTests(unittest.TestCase):
    def setUp(self):
        self.case = bw.load(ROOT/'examples/lines/cross.json')
        self.record = bw.load(ROOT/'evidence/lines/cross/model.json')
        original = bw.read_boards(ROOT/'examples/boards', None, ROOT/'evidence/lines/cross/before')
        self.baseline = bw.diagnose(self.case, self.record, original, replay=True)
        self.reports = deepcopy(original)
        for board, roles in DEFAULT.items():
            parts = self.reports[board]['parts']
            for role, ref in roles.items():
                parts[RENAMED[board][role]] = parts.pop(ref)
        self.case['facts']['roles'] = deepcopy(RENAMED)

    def diagnose(self):
        return bw.diagnose(self.case, self.record, self.reports, replay=True)

    def test_same_solution_and_margins_with_different_designators(self):
        data = self.diagnose()
        actual = data['result']
        self.assertEqual(actual['plan'], self.baseline['result']['plan'])
        self.assertEqual(actual['verified'], self.baseline['result']['verified'])
        self.assertEqual((actual['status'], actual['plan']['cost'], actual['feasible_count']),
                         ('REPAIR', 2, 1))
        self.assertNotEqual(data['approval'], self.baseline['approval'])
        html = report.render(data)
        for pin in ('H.CN3.3', 'A.CN6.3', 'A.U7.6', 'H.CN9.3', 'B.CN8.3', 'B.U4.6'):
            self.assertIn(pin, html)

    def test_wrong_cable_identifies_both_actual_pins(self):
        self.case['facts']['wires']['B'] = [1, 2, 4, 3]
        with self.assertRaises(ValueError) as problem:
            self.diagnose()
        for text in ('SDA', 'H.CN9.3', 'B.CN8.4'):
            self.assertIn(text, str(problem.exception))

    def test_reject_incomplete_duplicate_missing_and_misassigned_roles(self):
        for label in ('missing_key', 'duplicate', 'missing_part', 'wrong_footprint'):
            with self.subTest(label=label):
                roles = deepcopy(RENAMED)
                if label == 'missing_key':
                    del roles['A']['sensor']
                elif label == 'duplicate':
                    roles['H']['port_a'] = roles['H']['port_b']
                elif label == 'missing_part':
                    roles['A']['sensor'] = 'U91'
                else:
                    roles['A']['sensor'], roles['A']['decoupling'] = roles['A']['decoupling'], roles['A']['sensor']
                self.case['facts']['roles'] = roles
                with self.assertRaises(ValueError):
                    self.diagnose()

    def test_matching_designator_does_not_override_device_model(self):
        self.reports['A']['parts']['U7']['value'] = 'unsupported'
        with self.assertRaises(ValueError) as problem:
            self.diagnose()
        self.assertIn('U7', str(problem.exception))

    def test_locked_addresses_identify_the_jumper_without_granting_approval(self):
        self.case['facts']['straps']['B'] = '12'
        cases = [
            (self.case, self.record),
            (bw.load(ROOT/'examples/cases/locked.json'), bw.load(ROOT/'evidence/model/locked.json')),
        ]
        for case, record in cases:
            with self.subTest(request=case['request']):
                case['facts']['roles'] = deepcopy(RENAMED)
                data = bw.diagnose(case, record, self.reports, replay=True)
                self.assertEqual(data['result']['status'], 'UNSAT')
                self.assertIsNone(data['approval'])
                unlock = data['result']['hypothetical']['unlock']
                self.assertEqual(len(unlock), 1)
                self.assertIn(unlock[0], ('A.JP8', 'B.JP5'))
                self.assertIn(unlock[0], report.render(data))

    def test_wire_question_and_confirmation_use_actual_connectors(self):
        self.case = bw.load(ROOT/'examples/targets/wires.json')
        self.case['facts']['roles'] = deepcopy(RENAMED)
        self.record = bw.load(ROOT/'evidence/model/combined.json')
        pending = self.diagnose()
        self.assertEqual(pending['result']['status'], 'ASK_WIRE')
        self.assertIsNone(pending['approval'])
        for text in ('H.CN3.3', 'A.CN6'):
            self.assertIn(text, report.render(pending))

        q = pending['result']['question']
        reply = bw.load(ROOT/'evidence/targets/wire.json')
        with self.assertRaises(ValueError):
            clarify.update_wire(self.case, q, reply, 'A 3 3')
        self.assertEqual(self.case['facts']['wires']['A'], [1, 2, None, None])
        # Static test response matching the new endpoints. No model call.
        def new_ref(text):
            return text.replace('H.J1', 'H.CN3').replace('A.J1', 'A.CN6')

        fields = json.loads(reply['raw'])
        fields['quote'] = new_ref(fields['quote'])
        reply = dict(raw=json.dumps(fields), request=new_ref(reply['request']))
        clarify.update_wire(self.case, q, reply, 'A 3 3')
        updated = self.diagnose()
        self.assertEqual(updated['result']['status'], 'REPAIR')
        self.assertIn('B.JP5', report.render(updated))


if __name__ == '__main__':
    unittest.main()
