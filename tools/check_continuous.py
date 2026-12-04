"""Local audit. Enumerate pairwise half-plane boundary intersections independently."""
from collections import Counter
from fractions import Fraction as Q
from itertools import combinations
import json
from pathlib import Path
import random
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from relaxation import _continuous

if not __debug__:
    raise SystemExit('Run without -O to enable validation.')

STATES = ('A','B','AB')
COUNT = Counter()

def test(rs, v, t, i, tr, margin, caps, label):
    spec = {'boards':{b:dict(ohms=r) for b,r in zip('HAB',rs)}}
    h, x0, y0 = [Q(1,r) if r else Q(0) for r in rs]
    for n in (1,2,3):
        for st in combinations(STATES,n):
            windows = {s:(1000*v/((1-t)*i*(1-margin)),
                           1000*tr*(1-margin)/(Q('0.8473')*(1+t)*caps[s])) for s in st}
            for edit in ('','A','B','AB'):
                COUNT[label] += 1
                # General half-planes a*x+b*y <= c in child-board conductances.
                planes = [(-1,0,0),(0,-1,0)]
                if 'A' not in edit:
                    planes += [(1,0,x0),(-1,0,-x0)]
                if 'B' not in edit:
                    planes += [(0,1,y0),(0,-1,-y0)]
                for s in st:
                    a,b = int('A' in s), int('B' in s)
                    k = 1000*v
                    planes.append((a*k,b*k,(1-t)*i*(1-margin)-k*h))
                    k = tr*(1-margin)
                    planes.append((-a*k,-b*k,k*h-Q(8473,10000000)*(1+t)*caps[s]))
                def valid(x,y):
                    return all(a*x+b*y<=c for a,b,c in planes)
                # Nonnegativity precludes lines, so feasible implies an extreme point.
                found = False
                for (a,b,c),(d,e,f) in combinations(planes,2):
                    det = Q(a*e-b*d)
                    if det and valid((e*c-b*f)/det,(a*f-d*c)/det):
                        found = True
                        break
                result = _continuous(spec, windows, edit)
                assert (result is not None) == found, (spec,windows,edit,result,found)
                COUNT['feasible' if found else 'infeasible'] += 1
                if found:
                    x,y = [Q(0) if result[b]=='DNP' else 1/Q(result[b]) for b in 'AB']
                    assert valid(x,y), (spec,windows,edit,result)
                    COUNT['nonintegral_witness'] += any('/' in z for z in result.values())
                    COUNT['DNP_witness'] += 'DNP' in result.values()

seed=20261204
rng = random.Random(seed)
for j in range(200):
    rs = [rng.choice((0,1000,2200,3300,5600,10000,100000)) for _ in 'HAB']
    test(rs,Q(rng.randrange(1400,3601),1000),Q(rng.choice((0,1,5)),100),
         Q(rng.randrange(10,31),10), Q(rng.randrange(100,301)), Q(rng.choice((0,1,5,10,20)),100),
         {s:Q(rng.randrange(20,401)) for s in STATES}, 'random_tests')

# Exactly saturate current for AB and rise for every arm. Vary one cap by 10^-20 pF.
for rs in ((0,2200,2200), (2200,5600,5600),(2200,0,0),(2200,10000,0)):
    h,x,y = [Q(1,r) if r else Q(0) for r in rs]
    v,t,tr,p = Q('2.5'),Q('.01'),Q(300),Q('.05')
    i = 1000*v*(h+x+y)/((1-t)*(1-p))
    caps = {s:1000*tr*(1-p)*g/(Q('.8473')*(1+t)) for s,g in zip(STATES,(h+x,h+y,h+x+y))}
    test(rs,v,t,i,tr,p,caps,'boundary_tests')
    for s in STATES:
        for sign in (-1,1):
            test(rs,v,t,i,tr,p,dict(caps, **{s:caps[s]+Q(sign,10**20)}),'boundary_tests')
output=json.dumps(dict(seed=seed, **COUNT, mismatch=0,invalid_witness=0),indent=2)
print(output)
