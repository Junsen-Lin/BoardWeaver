from copy import deepcopy
from fractions import Fraction as F
from itertools import combinations, product
import json
from math import prod
from pathlib import Path
import random
import unittest

import lines
import solver
from test_solver import sample


WIRES = ('SDA','SCL')
SLOTS = list(product('HAB', WIRES))


def crossed():
    line = dict(sample(), min_margin=.05)
    for j in 'AB':
        line['boards'][j]['choices'] = [3300,22000]
    return {k:dict(deepcopy(line), states=dict(A=[x,x], B=[y,y], AB=[250,250]))
            for k,x,y in [('SDA',240,150),('SCL',150,240)]}


def key(plan):
    return tuple(plan['ohms'][j][k] for j,k in SLOTS) + tuple(plan['addr'][j] for j in 'AB')


def reference(ls):
    """Enumerate entire assemblies, with rational loads and shared jumper costs."""
    a = ls['SDA']
    domains = [ls[k]['boards'][j]['choices'] for j,k in SLOTS]
    domains += [a['boards'][j]['addresses'] for j in 'AB']
    initial = [ls[k]['boards'][j]['ohms'] for j,k in SLOTS] + [a['boards'][j]['addr'] for j in 'AB']
    v,t,i,tr,p = (F(str(a[k])) for k in ('vmax','tolerance','budget_ma','rise_ns','min_margin'))
    currents = 1000*v/(i*(1-t))
    rises = F(8473,10000000)*(1+t)/tr
    candidates = []
    for values in product(*domains):
        cost = sum(u!=w for u,w in zip(initial,values))
        g = {jk:F(1,r) if r else 0 for jk,r in zip(SLOTS,values)}
        checks = {}
        for s,k in product(a['states'],WIRES):
            z = sum(g[j,k] for j in 'H'+s)
            if z and (s!='AB' or values[-1]!=values[-2]):
                checks[s,k] = (currents*z, rises/z)
        candidates.append((values,cost,checks))

    def feasible(caps):
        table = {}
        bounds = {jk:F(str(c)) for jk,c in caps.items()}
        for values,cost,checks in candidates:
            if not bounds.keys() <= checks.keys():
                continue
            worst = max(max(checks[jk][0], c*checks[jk][1]) for jk,c in bounds.items())
            if worst <= 1-p:
                table[values] = (cost,worst)
        return table
    return prod(map(len,domains)), feasible


def cases(seed=20261204):
    rng = random.Random(seed)
    for _ in range(120):
        states = rng.sample(['A','B','AB'],rng.randint(1,3))
        a = dict(sample(), min_margin=rng.choice([0,.01,.05,.1]))
        for j in 'AB':
            addr = rng.choice([72,73])
            a['boards'][j].update(addr=addr, addresses=rng.choice([[addr],[73,72]]))
        ls = {k:deepcopy(a) for k in WIRES}
        for line in ls.values():
            line['states'] = {}
            for s in states:
                c = rng.randint(70,225)
                line['states'][s] = [c,c+rng.choice([0,0,40,90])]
            for j in 'HAB':
                opts = rng.sample([0,2200,3300,5600,8200,22000],rng.choice([1,2,2]))
                line['boards'][j].update(ohms=opts[0], choices=opts)
        yield ls


class LineTests(unittest.TestCase):
    def test_native_portable_readback_matches_joint_enumeration(self):
        path = Path(__file__).resolve().parents[1] / 'evidence/portable/decision.json'
        data = json.loads(path.read_bytes())
        linespec = data['spec']['lines']
        count, feasible = reference(linespec)
        upper = {(state, line): bounds[1] for line, spec in linespec.items()
                 for state, bounds in spec['states'].items()}
        valid = feasible(upper)
        self.assertEqual((count, len(valid)), (16, 1))
        plan = data['revision']['verification']['plan']
        cost, worst_load = valid[key(plan)]
        self.assertEqual(cost, 2)
        self.assertAlmostEqual(float(1-worst_load), min(row['margin']
            for pair in data['revision']['verification']['verified'].values() for row in pair.values()))

    def test_paired_domain_misses_crossed_solution(self):
        ls = crossed()
        paired = deepcopy(ls['SDA'])
        for s in paired['states']:
            c = max(line['states'][s][1] for line in ls.values())
            paired['states'][s] = [c,c]
        old = solver.solve(paired)
        new = lines.solve(dict(lines=ls))
        self.assertEqual((old['candidate_count'],old['status']),(4,'UNSAT'))
        self.assertEqual((new['candidate_count'],new['feasible_count'],new['plan']['cost']),(16,1,2))

    def test_crossed_loads_and_shared_jumper(self):
        ls = crossed()
        for line in ls.values():
            line['boards']['B'].update(addr=72,addresses=[72,73])
        saved = deepcopy(ls)
        result = lines.solve(dict(lines=ls))
        self.assertEqual(ls, saved)
        self.assertEqual((result['candidate_count'],result['feasible_count']), (32,1))
        self.assertEqual(key(result['plan']), (2200,2200,3300,22000,22000,3300,72,73))
        self.assertEqual(result['plan']['cost'],3)
        self.assertIn('address',result['baseline']['AB']['SCL']['errors'])
        self.assertAlmostEqual(result['verified']['AB']['SDA']['margin'],.0631313131)
        for line in ls.values():
            for board in line['boards'].values():
                board['choices'].reverse()
                board.get('addresses',[]).reverse()
        self.assertEqual(lines.solve(dict(lines=ls)),result)

    def test_one_frozen_line(self):
        ls = crossed()
        for k,c in zip(WIRES, (150,240)):
            ls[k]['states'] = {'A':[c,c]}
            ls[k]['boards']['A'].update(ohms=5600, choices=[5600] if k=='SDA' else [3300,5600])
        plan = lines.solve(dict(lines=ls))['plan']
        self.assertEqual(plan['cost'],1)
        self.assertEqual(plan['ohms']['A'],dict(SDA=5600,SCL=3300))

    def test_resource_guard_and_consistency(self):
        for field in ('vmax','states','addresses','choices'):
            ls = crossed()
            if field=='vmax':
                ls['SCL']['vmax']=3.3
            if field=='states':
                del ls['SCL']['states']['AB']
            if field=='addresses':
                ls['SCL']['boards']['A']['addresses'].append(73)
            if field=='choices':
                ls['SCL']['boards']['A']['choices']=list(range(10001))
            with self.assertRaises(ValueError):
                lines.solve(dict(lines=ls))
        ls = crossed()
        for l in ls.values():
            l['boards']['A']['choices'] = [3300,22000] + list(range(1,99))
        self.assertEqual(lines.solve(dict(lines=ls))['candidate_count'],40000)

    def test_all_corners_against_joint_enumeration(self):
        for seed in range(20261204,20261209):
            for i,ls in enumerate(cases(seed)):
                with self.subTest(seed=seed,i=i):
                    self.audit(ls)

    def audit(self, ls):
        r = lines.solve(dict(lines=ls))
        n, feasible = reference(ls)
        intervals = {(s,k):bounds for k,l in ls.items() for s,bounds in l['states'].items()}
        hi = {jk:c[1] for jk,c in intervals.items()}
        costs = set()
        for v in product(*(set(c) for c in intervals.values())):
            f = feasible(dict(zip(intervals,v)))
            costs.add(min(f.values())[0] if f else None)
        status = ('ASK' if len(costs)>1 else 'UNSAT' if costs=={None}
                  else 'PASS' if costs=={0} else 'REPAIR')
        self.assertEqual(r['status'],status)
        table = feasible(hi)
        self.assertEqual((r['candidate_count'],r['feasible_count']),(n,len(table)))
        if status in ('PASS','REPAIR'):
            optimum = min(table.values())
            self.assertEqual(table[key(r['plan'])],optimum)
            self.assertEqual(r['plan']['cost'],optimum[0])
            self.assertAlmostEqual(min(row['margin'] for state in r['verified'].values()
                                       for row in state.values()),float(1-optimum[1]))
        elif status=='ASK':
            q = r['question']
            pair = q['state'],q['line']
            caps = [{(s,k):v for s,data in q[t]['caps_pf'].items() for k,v in data.items()}
                    for t in ('lower','upper')]
            self.assertEqual([jk for jk in hi if caps[0][jk]!=caps[1][jk]],[pair])
            for side,c in zip(('lower','upper'),caps):
                f, witness = feasible(c),q[side]
                self.assertEqual(witness['cost'],min(f.values())[0] if f else None)
                if f:
                    self.assertEqual(f[key(witness['plan'])],min(f.values()))
            c = caps[0]
            c[pair] = q['threshold_pf']
            self.assertEqual(feasible(c)[key(q['threshold_plan'])][0],q['lower']['cost'])
            c[pair] += 1e-8
            self.assertTrue(all(a>q['lower']['cost'] for a,b in feasible(c).values()))
        else:
            core = r['conflict_states']
            def subset(names):
                return feasible({jk:c[0] for jk,c in intervals.items() if jk[0] in names})
            self.assertFalse(subset(core))
            for size in range(1,len(core)):
                for smaller in combinations(ls['SDA']['states'],size):
                    self.assertTrue(subset(smaller))
            q = r['cap_change']
            if q:
                pair = q['state'],q['line']
                hi[pair] = q['threshold_pf']
                self.assertIn(key(q['threshold_plan']),feasible(hi))
                hi[pair] += 1e-8
                self.assertFalse(feasible(hi))
            else:
                for pair in hi:
                    self.assertFalse(feasible({**hi,pair:0}))


class PermissionTests(unittest.TestCase):
    mapped = {j:dict(pullups=dict(SDA='R7',SCL='R9')) for j in 'AB'}

    def test_all_permission_masks(self):
        names = ['A.R7','A.R9','B.R7','B.R9','A.JP1','B.JP1']
        stock = [0,3300,5600]
        ls = crossed()
        for l in ls.values():
            l['states'] = dict(A=[130,130],B=[150,150],AB=[225,225])
            for j in 'AB':
                l['boards'][j].update(choices=stock,addr=72,addresses=[72,73])
        _, feasible = reference(ls)
        table = feasible({(s,k):c[1] for k,l in ls.items() for s,c in l['states'].items()})
        for mask in product([False,True],repeat=6):
            permitted = {n for n,ok in zip(names,mask) if ok}
            spec = dict(lines=deepcopy(ls))
            for k,l in spec['lines'].items():
                for j in 'AB':
                    if j+'.'+self.mapped[j]['pullups'][k] not in permitted:
                        l['boards'][j]['choices'] = [3300]
                    if j+'.JP1' not in permitted:
                        l['boards'][j]['addresses'] = [72]
            def missing(values):
                return {n for n,old,v in zip(names,[3300]*4+[72,72],values[2:])
                        if v!=old and n not in permitted}
            def rank(values):
                return (len(missing(values)),*table[values])
            best = min(map(rank,table))
            if not best[0]:
                self.assertNotEqual(lines.solve(spec)['status'],'UNSAT')
                continue
            self.assertEqual(lines.solve(spec)['status'],'UNSAT')
            saved = deepcopy(spec)
            task = dict(refs=[n for n in names[:4] if n in permitted])
            result = lines.explain(spec,task,self.mapped,stock)
            self.assertEqual(spec,saved)
            alt = result['hypothetical']
            chosen = key(alt['plan'])
            self.assertEqual(rank(chosen),best)
            self.assertEqual(alt['plan']['cost'],best[1])
            self.assertEqual(alt['unlock'],sorted(missing(chosen)))
            self.assertEqual(result['constraints']['address_blocked'],not any(mask[-2:]))

    def test_one_repaired_line_cannot_clear_other_uncertain_line(self):
        ls = crossed()
        ls['SDA']['boards']['B']['choices'] = [3300]
        ls['SCL']['states']['AB'] = [250,290]
        task = dict(refs=['A.R7','A.R9','B.R9'])
        result = lines.explain(dict(lines=ls),task,self.mapped,[3300,22000])
        self.assertIsNone(result['hypothetical'])
        proofs = result['constraints']['lines']
        self.assertEqual(proofs['SDA']['cause'],'PERMISSION')
        self.assertEqual(proofs['SCL']['cause'],'ELECTRICAL')
        self.assertIsNone(proofs['SCL']['continuous_ohms'])

    def test_expansion_limit(self):
        ls = crossed()
        for line in ls.values():
            for j in 'AB':
                line['boards'][j]['choices'] = [3300]
        result = lines.explain(dict(lines=ls),dict(refs=[]),self.mapped,list(range(150)))
        self.assertEqual(result['hypothetical']['status'],'LIMIT')
        self.assertIsNone(result['hypothetical']['plan'])

    def test_single_line_continuous_witness_preserves_inactive_board(self):
        ls = crossed()
        for k,c in zip(WIRES,(150,240)):
            ls[k]['states'] = {'A':[c,c]}
            ls[k]['boards']['A'].update(ohms=5600,choices=[5600])
            ls[k]['boards']['B']['choices'] = [3300]
        result = lines.explain(dict(lines=ls),dict(refs=[]),self.mapped,[5600])
        proof = result['constraints']['lines']
        self.assertEqual(list(proof),['SCL'])
        self.assertEqual(proof['SCL']['cause'],'BOTH')
        self.assertEqual(proof['SCL']['continuous_ohms']['B'],'3300')
        self.assertIsNone(result['hypothetical'])
