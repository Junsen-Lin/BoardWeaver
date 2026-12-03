from copy import deepcopy
import unittest

from relaxation import explain
from solver import solve


def locked():
    return dict(vmax=3.465, tolerance=.01, budget_ma=3, rise_ns=300,
                states=dict(A=[200,200], B=[200,200], AB=[260,260]),
                boards=dict(H=dict(ohms=2200, choices=[2200]),
                            A=dict(ohms=3300, choices=[3300], addr=72, addresses=[72]),
                            B=dict(ohms=3300, choices=[3300], addr=72, addresses=[72])))


class RelaxationTests(unittest.TestCase):
    def test_unlock_three_permissions_not_five(self):
        spec, stock = locked(), [0,3300,4700,5600]
        before = deepcopy((spec,stock))
        result = explain(spec,stock)
        self.assertEqual((spec,stock),before)
        self.assertEqual(len(result['unlock']),3)
        self.assertTrue({'A.pullups','B.pullups'} <= set(result['unlock']))
        self.assertEqual(result['plan']['cost'],5)
        self.assertEqual(result['plan']['ohms'],dict(H=2200,A=5600,B=5600))
        self.assertEqual(solve(spec)['status'],'UNSAT')

    def test_only_one_jumper_needed(self):
        spec = locked()
        for b in 'AB':
            spec['boards'][b]['choices'].append(5600)
        self.assertIn(explain(spec,[5600])['unlock'], [['A.JP1'],['B.JP1']])

    def test_host_frozen_even_with_alternative_host_value(self):
        spec = locked()
        spec['states'] = {'AB':[100,100]}
        spec['boards']['H']['choices'].append(10000)
        # Only changing H and one jumper could solve this with no stock.
        self.assertIsNone(explain(spec,[]))

    def test_require_upper_endpoint(self):
        spec = locked()
        spec['states']['AB'] = [260,290]
        self.assertIsNone(explain(spec,[5600]))
        plan = explain(spec,[4700,5600])['plan']
        self.assertEqual(set(plan['ohms'].values()), {2200,4700,5600})

    def test_limit_is_not_unsat(self):
        result = explain(locked(),list(range(70)))
        self.assertEqual(result['status'],'LIMIT')
        self.assertGreater(result['candidate_count'],20000)
        self.assertIsNone(result['plan'])

    def test_skip_feasible_input(self):
        spec = locked()
        spec['states'].pop('AB')
        self.assertIsNone(explain(spec,[5600]))
