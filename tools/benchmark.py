"""Synthetic rule-layer audit, Python 3.8+. No model, hardware or EDA runs.

Reference: rational conductances and normalized loads, enumerating every discrete
plan and every corner of the capacitance box. Ask only if no robust minimum-cost
choice exists and at least one corner has a solution. Check cost, count and
worst margin, allowing ties. Compare question policies and omitted assemblies
only on cases requiring all three states. Each answer reveals one bound from
the same seeded hidden corner. Fixed questionnaire requests all unknown bounds.
Six fixed orders instead ask one unresolved bound only on ASK and stop at the
same criterion as the adaptive policy. Best/worst are by whole-suite totals.
Invalid releases / false rejections use all states at that corner as ground truth.
"""
import json
import random
import sys
from collections import Counter
from fractions import Fraction as F
from itertools import permutations, product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solver import solve

SEED = 20261203
STATES = ('A', 'B', 'AB')


def cases(rng):
    for i in range(240):
        boards = {}
        for b in 'HAB':
            vals = rng.sample([0, 1500, 1800, 2400, 3000, 3900, 5100, 7500, 9100], 4)
            board = dict(ohms=vals[0], choices=vals[:1] if rng.random() < 0.35 else vals)
            if b != 'H':
                addr = rng.choice([72, 73])
                board.update(addr=addr, addresses=[addr] if rng.random() < 0.5 else [72, 73])
            boards[b] = board
        states = {}
        for s in STATES if i % 4 else rng.sample(STATES, 1 + (i//4) % 2):
            cap = rng.randint(80, 230) + (50 if s == 'AB' else 0)
            states[s] = [cap, cap + rng.choice([0, 0, 10, 35, 65, 100])]
        yield dict(vmax=rng.choice([3.3, 3.465, 3.63]), tolerance=rng.choice([0, 0.01, 0.05]),
                   budget_ma=rng.choice([2.5, 3, 3.5]), rise_ns=rng.choice([250, 300, 1000]),
                   boards=boards, states=states)
    # AB effective resistance equals H/2. Probe either side of each budget.
    for r in range(1800, 4001, 200):
        boards = dict(H=dict(ohms=r, choices=[r]))
        for b, addr in zip('AB', [72, 73]):
            boards[b] = dict(ohms=2*r, choices=[2*r], addr=addr, addresses=[addr])
        for sign in [-1, 1]:
            for ma, cap in [(7000/r + sign*1e-6, 100),
                            (4, 600000/(0.8473*1.01*r) + sign*1e-4)]:
                yield dict(vmax=3.465, tolerance=0.01, budget_ma=ma, rise_ns=300,
                           boards=boards, states=dict(A=[50, 50], B=[50, 50], AB=[cap, cap]))


def key(plan):
    return tuple(plan['ohms'][b] for b in 'HAB') + tuple(plan['addr'][b] for b in 'AB')


def reference(spec):
    boards, states = spec['boards'], spec['states']
    t = F(str(spec['tolerance']))
    current = 1000 * F(str(spec['vmax'])) / ((1-t) * F(str(spec['budget_ma'])))
    rise = F(8473, 10000000) * (1+t) / F(str(spec['rise_ns']))
    options = [boards[b]['choices'] for b in 'HAB'] + [boards[b]['addresses'] for b in 'AB']
    start = [boards[b]['ohms'] for b in 'HAB'] + [boards[b]['addr'] for b in 'AB']
    corners = {c: {} for c in product(*states.values())}
    for values in product(*options):
        if 'AB' in states and values[3] == values[4]:
            continue
        cost = sum(w for a,b,w in zip(values, start, [2,2,2,1,1]) if a != b)
        gs = {b: F(1, r) if r else 0 for b,r in zip('HAB', values)}
        loads = []
        for s, bounds in states.items():
            g = sum(gs[b] for b in 'H'+s)
            if not g or current*g > 1:
                break
            loads.append({c:max(current*g, rise*F(str(c))/g) for c in bounds})
        else:
            for corner, table in corners.items():
                worst = max(row[c] for row, c in zip(loads, corner))
                if worst <= 1:
                    table[values] = (cost, worst)
    return corners


def audit(result, corners):
    high = corners[max(corners)]
    costs = {min(v[0] for v in table.values()) if table else None for table in corners.values()}
    status = ('ASK' if len(costs) > 1 else 'UNSAT' if costs == {None}
              else 'PASS' if costs == {0} else 'REPAIR')
    assert result['status'] == status
    assert result['feasible_count'] == len(high)
    if status in ('PASS','REPAIR'):
        best = min(high.values())
        assert high[key(result['plan'])] == best
        assert result['plan']['cost'] == best[0]
        slack = min(r['margin'] for r in result['verified'].values())
        assert abs(slack - float(1 - best[1])) < 1e-12
    else:
        assert result['plan'] is None


def simulate(spec, mode, truth, gold, stats, order=None):
    keep = {'singles_only': ['A','B'], 'dual_only':['AB']}.get(mode, STATES)
    states = {s:spec['states'][s] for s in keep}
    requests = 0
    if mode == 'fixed_questionnaire':
        requests = sum(lo != hi for lo,hi in states.values())
        states = {s:[truth[s]]*2 for s in keep}
    while True:
        result = solve(dict(spec, states=states))
        if result['status'] != 'ASK':
            break
        s = (next(k for k in order if states[k][0] != states[k][1]) if order
             else result['question']['state'])
        assert states[s][0] != states[s][1]
        requests += 1
        states[s] = [truth[s]]*2
    stats['asked_cases'] += int(requests > 0)
    stats['bounds_requested'] += requests
    if result['plan'] is None:
        stats['false_reject'] += int(bool(gold))
    else:
        stats['released'] += 1
        k = key(result['plan'])
        stats['invalid_release'] += int(k not in gold)
        stats['nonminimal_valid_release'] += int(k in gold and gold[k][0] > min(gold.values())[0])


def main():
    modes = ('adaptive', 'singles_only', 'dual_only', 'fixed_questionnaire')
    stats = {m:dict(asked_cases=0, bounds_requested=0, released=0, invalid_release=0,
                    false_reject=0, nonminimal_valid_release=0) for m in modes}
    fixed = {order:stats['adaptive'].copy() for order in permutations(STATES)}
    tally, compared = Counter(), 0
    answers = random.Random(SEED+1)
    for i, spec in enumerate(cases(random.Random(SEED))):
        corners = reference(spec)
        result = solve(spec)
        try:
            audit(result, corners)
        except (KeyError, AssertionError):
            print(json.dumps(dict(case=i, spec=spec, result=result)), file=sys.stderr)
            raise
        tally[result['status']] += 1
        if len(spec['states']) == 3:
            compared += 1
            corner = answers.choice(list(corners))
            truth = dict(zip(spec['states'], corner))
            for mode in modes:
                simulate(spec, mode, truth, corners[corner], stats[mode])
            for order, counts in fixed.items():
                simulate(spec, 'fixed_order', truth, corners[corner], counts, order)
    assert not any(stats['adaptive'][k] for k in ('invalid_release','false_reject','nonminimal_valid_release'))
    totals = {'>'.join(order):counts['bounds_requested'] for order,counts in fixed.items()}
    shared = {k:v for k,v in stats['adaptive'].items() if k != 'bounds_requested'}
    assert all(all(counts[k] == v for k,v in shared.items()) for counts in fixed.values())
    fixed_orders = dict(bounds_requested=totals, best=min(totals.values()),
                        worst=max(totals.values()), per_order=shared)
    print(json.dumps(dict(scope='synthetic_rules_only', seed=SEED, audited=sum(tally.values()),
                          boundary_cases=48, mismatches=0, statuses=tally, compared=compared,
                          policies=stats, fixed_orders=fixed_orders), separators=(',', ':')))


if __name__ == '__main__':
    main()
