import copy
import json
import unittest

from solver import solve


def sample():
    choices = [0, 2200, 3300, 4700, 5600, 6800, 10000]
    return dict(vmax=3.465, tolerance=0.01, budget_ma=3, rise_ns=300,
                boards=dict(H=dict(ohms=2200, choices=[2200]),
                            A=dict(ohms=3300, choices=choices[:], addr=72, addresses=[72]),
                            B=dict(ohms=3300, choices=choices[:], addr=73, addresses=[73])),
                states=dict(A=[200, 200], B=[200, 200], AB=[260, 260]))


class SolverTests(unittest.TestCase):
    def test_joint_repair(self):
        spec = sample()
        original = copy.deepcopy(spec)
        r = solve(spec)
        self.assertEqual(spec, original)
        self.assertEqual((r['status'], r['candidate_count'], r['feasible_count']), ('REPAIR', 49, 8))
        self.assertEqual(r['plan'], dict(ohms=dict(H=2200, A=5600, B=5600),
                                        addr=dict(A=72, B=73), cost=4))
        self.assertEqual(r['baseline']['AB']['errors'], ['current'])
        self.assertEqual(r['baseline']['A']['errors'], [])
        self.assertAlmostEqual(r['verified']['AB']['max_cap_pf'], 284.55, places=2)
        self.assertAlmostEqual(r['verified']['AB']['rise_ns'], 274.12, places=2)
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)

    def test_ask_at_last_feasible_candidate(self):
        spec = sample()
        spec['states']['AB'] = [250, 310]
        r = solve(spec)
        self.assertEqual(r['status'], 'ASK')
        self.assertIsNone(r['plan'])
        q = r['question']
        self.assertEqual(q['state'], 'AB')
        self.assertIsNone(q['upper']['plan'])
        self.assertEqual(q['lower']['plan']['cost'], 4)
        t = q['threshold_pf']
        self.assertGreater(t, 284.55)
        spec['states']['AB'] = [t, t]
        self.assertEqual(solve(spec)['status'], 'REPAIR')
        spec['states']['AB'] = [t+0.001, t+0.001]
        blocked = solve(spec)
        self.assertEqual(blocked['status'], 'UNSAT')
        self.assertEqual(blocked['cap_change']['threshold_pf'], t)

    def test_same_minimum_cost_requires_no_question(self):
        spec = sample()
        spec['states']['AB'] = [240, 285]
        r = solve(spec)
        self.assertEqual(r['status'], 'REPAIR')
        self.assertEqual(r['plan']['cost'], 4)
        self.assertEqual(r['verified']['AB']['cap_pf'], 285)
        self.assertIsNone(r['question'])

    def test_cost_increase_and_single_variable_witness(self):
        spec = sample()
        spec['boards']['B']['choices'].append(2700)
        spec['states'] = {'A':[100, 200], 'B':[200, 280]}
        q = solve(spec)['question']
        self.assertEqual(q['lower']['caps_pf'], dict(A=200, B=200))
        self.assertEqual(q['upper']['caps_pf'], dict(A=200, B=280))
        self.assertEqual([q[k]['plan']['cost'] for k in ['lower', 'upper']], [0, 2])

    def test_address_only_matters_when_both_present(self):
        spec = sample()
        spec['boards']['B'].update(addr=72, addresses=[72, 73])
        self.assertEqual(solve(spec)['plan']['cost'], 5)
        spec['boards']['B']['addresses'] = [72]
        self.assertEqual(solve(spec)['conflict_states'], ['AB'])
        self.assertIsNone(solve(spec)['cap_change'])
        spec['states'].pop('AB')
        self.assertEqual(solve(spec)['status'], 'PASS')

    def test_smallest_conflicting_set(self):
        spec = sample()
        spec['boards']['A']['choices'] = [3300, 0]
        spec['boards']['B']['choices'] = [3300]
        r = solve(spec)
        self.assertEqual((r['status'], r['conflict_states']), ('UNSAT', ['A', 'AB']))
        del spec['states']['A']
        self.assertEqual(solve(spec)['plan']['ohms']['A'], 0)

    def test_no_pullup(self):
        spec = sample()
        for b in spec['boards'].values():
            b.update(ohms=0, choices=[0])
        r = solve(spec)
        self.assertEqual(r['status'], 'UNSAT')
        self.assertEqual(r['baseline']['AB']['errors'], ['no_pullup'])
        json.dumps(r, allow_nan=False)

    def test_exact_decimal_boundary(self):
        spec = sample()
        spec.update(vmax=3.3, tolerance=0, budget_ma=2.58, states={'AB':[100,100]})
        for b,r in zip('AB', (4400,10000)):
            spec['boards'][b].update(ohms=r, choices=[r])
        self.assertEqual(solve(spec)['status'], 'PASS')
        spec['budget_ma'] = 2.5799999999999996
        self.assertEqual(solve(spec)['status'], 'UNSAT')

    def test_invalid_inputs(self):
        for key, val in [('budget_ma', 0), ('vmax', True), ('rise_ns', float('inf')),
                         ('tolerance', 1), ('states', {}), ('states', {'AB':[300, 0]}),
                         ('states', {'A':[10, float('nan')]}), ('states', {'BA':[10, 10]})]:
            with self.subTest(key=key, val=val), self.assertRaises(ValueError):
                solve(dict(sample(), **{key:val}))
        for key, val in [('choices', [3300, 3300]), ('choices', [True, 3300]),
                         ('addresses', [0, 72]), ('choices', []), ('addresses', [73])]:
            spec = sample()
            spec['boards']['A'][key] = val
            with self.subTest(key=key, val=val), self.assertRaises(ValueError):
                solve(spec)
        spec = sample()
        del spec['boards']['B']['addr']
        with self.assertRaises(ValueError):
            solve(spec)


if __name__ == '__main__':
    unittest.main()
