from copy import deepcopy
from fractions import Fraction
import unittest

from relaxation import explain, constraints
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

    def test_causes_and_fractional_witnesses(self):
        def check(cause, editable, stock, caps, same_address=False):
            spec = dict(locked(),min_margin=.05,states={s:[c,c] for s,c in caps.items()})
            if not same_address:
                spec['boards']['B'].update(addr=73,addresses=[73])
            for b in editable:
                spec['boards'][b]['choices'] = sorted({3300,*stock})
            self.assertEqual(solve(spec)['status'],'UNSAT')
            proof = constraints(spec,{'resistors':editable},explain(spec,stock))
            self.assertEqual(proof['cause'],cause)
            witness = proof['continuous_ohms']
            if witness:
                if proof['continuous_within_permissions']:
                    for b in set('AB')-set(editable):
                        self.assertEqual(Fraction(witness[b]),3300)
                for s,c in caps.items():
                    g = Fraction(1,2200) + sum(1/Fraction(witness[b]) for b in s if witness[b]!='DNP')
                    self.assertLessEqual(3500*g,Fraction('2.85'))
                    self.assertLessEqual(Fraction('.8473')*Fraction('1.01')*c/(1000*g),285)
            return proof

        caps = dict(A=200,B=200,AB=260)
        check('PERMISSION','AB',[5600],caps,True)
        check('STOCK','AB',[],caps)
        check('BOTH','AB',[],caps,True)
        check('EITHER','B',[5600],dict(AB=260))
        check('LIMIT','',list(range(80)),caps)
        # Feasible windows individually, incompatible shared daughter resistors.
        p = check('ASSEMBLY','AB',[5600],dict(A=250,B=250,AB=260))
        self.assertFalse(any(w['empty'] for w in p['windows'].values()))
        p = check('ELECTRICAL','AB',[4700,5600],dict(caps,AB=290))
        w = p['windows']['AB']
        self.assertGreater(w['min_ohms'],w['max_ohms'])
        self.assertAlmostEqual(w['margin_upper'],.0175938863)
        self.assertAlmostEqual(p['best_stock_margin'],.013136686)
