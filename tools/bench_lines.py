"""Synthetic, fixed-address comparison. The joint scan caches each line's checks.

Both methods include table construction and use solver._check. Timings exclude
input construction, EDA and model calls. Only feasible pairs enter the joint scan.
"""
import json
from itertools import product
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lines
import solver


def case(n):
    stock = [r + i*5 for r in (3300,22000) for i in range(n//2)]
    boards = dict(H=dict(ohms=2200,choices=[2200]))
    for j,addr in zip('AB',(72,73)):
        boards[j] = dict(ohms=3300,choices=stock,addr=addr,addresses=[addr])
    return dict(lines={k:dict(vmax=3.465,tolerance=.01,budget_ma=3,rise_ns=300,
                              min_margin=.05,boards=boards,
                              states=dict(A=[x,x],B=[y,y],AB=[250,250]))
                       for k,x,y in [('SDA',240,150),('SCL',150,240)]})


def separated(spec):
    r = lines.solve(spec)
    margin = min(v['margin'] for s in r['verified'].values() for v in s.values())
    return r['candidate_count'], r['feasible_count'], r['plan']['cost'], margin


def cached_joint(spec):
    tables = []
    count_all = 1
    for line in spec['lines'].values():
        solver._validate(line)
        table, singles, total = [], {}, 0
        for p in solver._plans(line['boards']):
            total += 1
            margins = []
            for s,c in line['states'].items():
                if s=='AB':
                    row = solver._check(line,p,s,c[1])
                else:
                    key = s,p['ohms'][s]  # H, addresses and bounds are fixed.
                    if key not in singles:
                        singles[key] = solver._check(line,p,s,c[1])
                    row = singles[key]
                if row['errors']:
                    break
                margins.append(row['margin'])
            else:
                table.append((p['cost']//2,min(margins)))
        count_all *= total
        tables.append(table)
    best, count = None, 0
    for x,y in product(*tables):
        count += 1
        key = x[0]+y[0], -min(x[1],y[1])
        if best is None or key < best:
            best = key
    return count_all, count, best[0], -best[1]


def bench(n):
    spec = case(n)
    methods = [separated, cached_joint]
    times = {m.__name__:[] for m in methods}
    result = None
    for run in range(4):
        for method in methods:
            start = perf_counter()
            values = method(spec)
            elapsed = perf_counter()-start
            if result is not None and result != values:
                raise ValueError((n,result,values))
            result = values
            if run:
                times[method.__name__].append(elapsed)
        methods.reverse()
    candidates, feasible, cost, margin = result
    return dict(stock_size=n, candidate_count=candidates, line_candidates_total=2*n*n,
                feasible_count=feasible, cost=cost, worst_margin=margin, joint_checked=True,
                seconds=times, median_seconds={k:median(v) for k,v in times.items()})


if __name__ == '__main__':
    print(json.dumps(dict(scope='synthetic_fixed_addresses',python=sys.version.split()[0],
                          warmups=1,repeats=3,cases=[bench(n) for n in (2,64,100)])))
