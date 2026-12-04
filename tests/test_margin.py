import random
import unittest
from fractions import Fraction

from relaxation import explain
from solver import solve
from test_solver import sample
from tools.benchmark import audit, cases, reference, SEED


class MarginTests(unittest.TestCase):
    def test_explicit_zero_and_invalid_targets(self):
        spec = sample()
        self.assertEqual(solve(spec), solve(dict(spec, min_margin=0)))
        for value in (None, True, '0.05', -0.1, 1, 5, float('inf'), float('nan')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                solve(dict(spec, min_margin=value))

    def test_both_constraints_at_exactly_five_percent(self):
        spec = dict(sample(), tolerance=0, vmax=2.85, rise_ns=84.73,
                    states={'A': [95, 95]}, min_margin=.05)
        spec['boards']['H'].update(ohms=1000, choices=[1000])
        spec['boards']['A'].update(ohms=0, choices=[0])
        result = solve(spec)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['verified']['A']['margin'], .05)
        self.assertEqual(result['verified']['A']['max_cap_pf'], 95)
        result = solve(dict(spec, min_margin=.05000000000000001))
        self.assertEqual(result['status'], 'UNSAT')
        self.assertEqual(result['baseline']['A']['errors'], ['current', 'rise'])

    def test_stock_boundary_and_permissions(self):
        spec = dict(sample(), min_margin=.05)
        spec['states']['AB'] = [260, 290]
        result = solve(spec)
        self.assertEqual(result['status'], 'ASK')
        q = result['question']
        self.assertEqual(q['threshold_plan']['ohms'], dict(H=2200, A=5600, B=5600))
        limit = q['threshold_pf']
        self.assertAlmostEqual(limit, 270.3183774566)
        spec['states']['AB'] = [limit]*2
        result = solve(spec)
        self.assertEqual(result['status'], 'REPAIR')
        self.assertGreaterEqual(min(r['margin'] for r in result['verified'].values()), .05)
        spec['states']['AB'] = [limit+1e-10]*2
        result = solve(spec)
        self.assertEqual(result['status'], 'UNSAT')
        self.assertEqual(result['cap_change']['threshold_pf'], limit)
        stock = spec['boards']['A']['choices']
        spec['boards']['A']['choices'] = [3300]
        self.assertIsNone(explain(spec, stock))
        spec['states']['AB'] = [260]*2
        self.assertEqual(explain(spec, stock)['unlock'], ['A.pullups'])
        self.assertEqual(solve(spec)['status'], 'UNSAT')

    def test_reference_all_corners(self):
        # Filter the independent conductance oracle by exact normalized load.
        for i, spec in enumerate(cases(random.Random(SEED))):
            with self.subTest(i=i):
                t = (.01, .05, .1)[i % 3]
                allowed = 1 - Fraction(str(t))
                expected = {c: {k: v for k, v in table.items() if v[1] <= allowed}
                            for c, table in reference(spec).items()}
                audit(solve(dict(spec, min_margin=t)), expected)


if __name__ == '__main__':
    unittest.main()
