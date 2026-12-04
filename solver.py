"""Exhaustive, single-domain I²C pull-up and address planning (Python 3.8+)."""
from fractions import Fraction
from functools import lru_cache
from itertools import combinations, product
from math import frexp, ldexp, prod


def _fields(obj, fields, where):
    if not isinstance(obj, dict) or set(obj) != set(fields.split()):
        raise ValueError(f"{where} 所需字段为 {fields}")


def _positive(x):
    return type(x) in (int, float) and 1e-12 <= x <= 1e12


def _domain(board, value, options, low, high):
    items = board[options]
    if (not isinstance(items, list) or not items or
            any(type(i) is not int or not low <= i <= high for i in items) or
            len(set(items)) != len(items) or type(board[value]) is not int or
            board[value] not in items):
        raise ValueError(f"{options} 须为不重复的整数列表，范围 {low} 至 {high}，包含原值")


def _validate(spec):
    optional = ' min_margin' if isinstance(spec, dict) and 'min_margin' in spec else ''
    _fields(spec, 'boards states vmax tolerance budget_ma rise_ns'+optional, 'spec')
    target = spec.get('min_margin', 0)
    if type(target) not in (int, float) or not 0 <= target < 1:
        raise ValueError("最低裕量 min_margin 须在 [0,1) 内，例如 0.05 表示 5%")
    for key in ('vmax', 'budget_ma', 'rise_ns'):
        if not _positive(spec[key]):
            raise ValueError(f"{key} 须为有效正数")
    if type(spec['tolerance']) not in (int, float) or not 0 <= spec['tolerance'] < 1:
        raise ValueError("电阻相对误差 tolerance 须在 [0,1) 内")
    _fields(spec['boards'], 'H A B', 'boards')
    for name, board in spec['boards'].items():
        _fields(board, 'ohms choices' + (' addr addresses' if name != 'H' else ''), name)
        _domain(board, 'ohms', 'choices', 0, 10**9)
        if name != 'H':
            _domain(board, 'addr', 'addresses', 8, 119)
    states = spec['states']
    if not isinstance(states, dict) or not states or set(states) - {'A', 'B', 'AB'}:
        raise ValueError("须指定至少一种装配 A、B 或 AB")
    for state, caps in states.items():
        if (not isinstance(caps, list) or len(caps) != 2 or
                not all(map(_positive, caps)) or caps[0] > caps[1]):
            raise ValueError(f"{state} 的电容上界区间须为正数 [下端, 上端]，单位 pF")


def _plans(boards):
    domains = [boards[b]['choices'] for b in 'HAB'] + [boards[b]['addresses'] for b in 'AB']
    if prod(map(len, domains)) > 20000:
        raise ValueError('候选数超过 20000，未执行搜索')
    for h, a, b, addr_a, addr_b in product(*map(sorted, domains)):
        ohms = dict(H=h, A=a, B=b)
        addr = dict(A=addr_a, B=addr_b)
        cost = 2 * sum(v != boards[k]['ohms'] for k, v in ohms.items())
        cost += sum(v != boards[k]['addr'] for k, v in addr.items())
        yield dict(ohms=ohms, addr=addr, cost=cost)


@lru_cache(maxsize=4096)
def _limits(resistors, vmax, tolerance, budget, rise, target):
    # Exact limits for decimal input. This avoids false violations at equality.
    p = prod(resistors)
    r = Fraction(p, sum(p // n for n in resistors))
    tol = Fraction(str(tolerance))
    current = 1000 * Fraction(str(vmax)) / (r * (1 - tol))
    ns_per_pf = Fraction('0.8473') * r * (1 + tol) / 1000
    allowed = 1 - Fraction(str(target))
    current_load = current / Fraction(str(budget))
    base_cap = Fraction(str(rise)) / ns_per_pf
    maximum = allowed * base_cap
    ceiling = float(maximum)
    if Fraction(str(ceiling)) > maximum:
        # Previous positive float (math.nextafter is unavailable in Python 3.8).
        m, e = frexp(ceiling)
        ceiling -= ldexp(1, e - 53 - int(m == .5))
    return float(r), float(current), current_load > allowed, float(ns_per_pf), ceiling, current_load, base_cap


def _check(spec, plan, state, cap):
    # Symmetric SDA/SCL resistors and common per-line capacitance bound.
    errors = []
    if state == 'AB' and plan['addr']['A'] == plan['addr']['B']:
        errors.append('address')
    resistors = [plan['ohms'][b] for b in 'H'+state if plan['ohms'][b]]
    if not resistors:
        return dict(cap_pf=cap, req_ohms=None, current_ma=None, rise_ns=None,
                    max_cap_pf=None, margin=None, errors=errors+['no_pullup'])
    target = spec.get('min_margin', 0)
    r, current, over, ns_per_pf, ceiling, current_load, base_cap = _limits(
        tuple(sorted(resistors)), spec['vmax'], spec['tolerance'], spec['budget_ma'], spec['rise_ns'], target)
    if over:
        errors.append('current')
    if cap > ceiling:
        errors.append('rise')
    # Report slack against the original limits. Keep legacy rounding for saved evidence.
    margin = (float(1-max(current_load, Fraction(str(cap))/base_cap)) if target
              else 1-max(current/spec['budget_ma'], cap/ceiling))
    return dict(cap_pf=cap, req_ohms=r, current_ma=current, rise_ns=ns_per_pf*cap,
                max_cap_pf=ceiling, margin=margin, errors=errors)


def solve(spec):
    """Minimize changed designators, then maximize worst normalized electrical slack."""
    _validate(spec)
    plans = list(_plans(spec['boards']))
    states = [s for s in ('A', 'B', 'AB') if s in spec['states']]
    lo, hi = ({s: spec['states'][s][i] for s in states} for i in (0, 1))

    def check(plan, caps):
        return {s: _check(spec, plan, s, c) for s, c in caps.items()}

    # Single-child checks do not depend on the absent board or either address.
    single = {}
    def feasible(caps):
        for plan in plans:
            rows = {}
            for s,c in caps.items():
                if s=='AB':
                    row = _check(spec,plan,s,c)
                else:
                    key = s,c,plan['ohms']['H'],plan['ohms'][s]
                    if key not in single:
                        single[key] = _check(spec,plan,s,c)
                    row = single[key]
                if row['errors']:
                    break
                rows[s] = row
            else:
                yield plan, rows

    def best(caps):
        winner, rank, count = None, None, 0
        for plan, rows in feasible(caps):
            count += 1
            key = plan['cost'], -min(row['margin'] for row in rows.values())
            if rank is None or key < rank:
                winner, rank = plan, key
        return winner, count

    def boundary(s, caps, cost=None):
        return max(((rows[s]['max_cap_pf'], p) for p, rows in feasible(caps)
                    if cost is None or p['cost'] == cost),
                   key=lambda pair: (pair[0], -pair[1]['cost']), default=None)

    # Only rise time increases with capacitance. Feasible sets shrink from lo to hi.
    original = next(p for p in plans if p['cost'] == 0)
    upper, count = best(hi)
    lower = upper if lo == hi else best(lo)[0]
    result = dict(candidate_count=len(plans), feasible_count=count, baseline=check(original, hi),
                  plan=None, verified=None, question=None, conflict_states=[])
    if lower is None:
        core = next(subset for size in range(1, len(states)+1)
                    for subset in combinations(states, size)
                    if next(feasible({s: lo[s] for s in subset}), None) is None)
        # Hypothetical redesign only. Keep every other cap at its upper endpoint.
        change = None
        for s in core:
            bound = boundary(s, {**hi, s: 0})
            if bound:
                change = dict(state=s, threshold_pf=bound[0], threshold_plan=bound[1])
                break
        return dict(result, status='UNSAT', conflict_states=list(core), cap_change=change)
    if upper and upper['cost'] == lower['cost']:
        return dict(result, status='REPAIR' if upper['cost'] else 'PASS',
                    plan=upper, verified=check(upper, hi))

    # Vary one cap at a time to exhibit two witnesses differing in exactly one fact.
    caps = lo.copy()
    for s in states:
        if lo[s] == hi[s]:
            continue
        after = {**caps, s: hi[s]}
        higher = best(after)[0]
        if higher is None or higher['cost'] > lower['cost']:
            # Union over ALL cheapest choices, not just the lo-endpoint winner.
            limit, witness = boundary(s, caps, lower['cost'])
            others = '，'.join(f"{k}={v} pF" for k, v in caps.items() if k != s)
            context = f"当其余装配上界为 {others} 时，" if others else ""
            text = (f"{s} 装配每线总电容的上界是多少？请提供数值和依据。"
                    f"{context}改动 {lower['cost']} 个位号的方案可承受的最大电容约为"
                    f" {limit:g} pF，判定用的数值见 threshold_pf。")
            question = dict(state=s, threshold_pf=limit, threshold_plan=witness, text=text,
                            lower=dict(caps_pf=caps, plan=lower),
                            upper=dict(caps_pf=after, plan=higher))
            return dict(result, status='ASK', question=question)
        caps, lower = after, higher
    raise AssertionError("missing decision boundary")
