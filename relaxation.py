"""Find a hypothetical permission change. Never grants approval or writes an edit."""
from fractions import Fraction
from math import prod, sqrt

from solver import _check, _plans, solve
from topology import STRAPS


def explain(spec, stock, mapped=None):
    """Minimize newly required permissions, then designator count and worst load."""
    if solve(spec)['status'] != 'UNSAT':
        return None
    if not isinstance(stock, list) or any(type(r) is not int or not 0 <= r <= 10**9 for r in stock):
        raise ValueError('库存须为整数欧姆，0 表示不装')
    old = spec['boards']
    boards = {'H': dict(old['H'], choices=[old['H']['ohms']])}
    for b in 'AB':
        board = old[b]
        if any(addr not in STRAPS.values() for addr in board['addresses']):
            raise ValueError('地址跳帽只支持 0x48 和 0x49')
        boards[b] = dict(board, choices=sorted(set(stock) | {board['ohms']}),
                         addresses=list(STRAPS.values()))
    count = prod(len(boards[b]['choices']) * len(boards[b]['addresses']) for b in 'AB')
    if count > 20000:
        return dict(status='LIMIT', candidate_count=count, plan=None, unlock=[])

    # Every plan implies the exact permissions it would need outside the original domains.
    best, rank = None, None
    for plan in _plans(boards):
        rows = [_check(spec, plan, s, bounds[1]) for s, bounds in spec['states'].items()]
        if any(row['errors'] for row in rows):
            continue
        unlock = []
        for b in 'AB':
            if plan['ohms'][b] not in old[b]['choices']:
                unlock.append(b+'.pullups')
            if plan['addr'][b] not in old[b]['addresses']:
                jumper = mapped[b].get('jumper','JP1') if mapped else 'JP1'
                unlock.append(b+'.'+jumper)
        key = len(unlock), plan['cost'], -min(row['margin'] for row in rows)
        if rank is None or key < rank:
            best, rank = dict(unlock=unlock, plan=plan), key
    return best


def _continuous(spec, windows, editable):
    """Intersect single-board conductances with a strip on their sum. H stays fixed."""
    def conductance(b):
        r = spec['boards'][b]['ohms']
        return Fraction(1, r) if r else Fraction(0)

    h = conductance('H')
    # No participating branch can exceed the total current limit.
    limit = 1 / next(iter(windows.values()))[0]
    lo, hi = {}, {}
    for b in 'AB':
        lo[b], hi[b] = (0, limit) if b in editable else (conductance(b),)*2
        if b in windows:
            rmin, rmax = windows[b]
            lo[b], hi[b] = max(lo[b], 1/rmax-h), min(hi[b], 1/rmin-h)
        if lo[b] > hi[b]:
            return None
    if 'AB' in windows:
        rmin, rmax = windows['AB']
        start = max(sum(lo.values()), 1/rmax-h)
        end = min(sum(hi.values()), 1/rmin-h)
        if start > end:
            return None
        total = (start+end)*Fraction(1, 2)
        lo['A'] = (max(lo['A'],total-hi['B']) + min(hi['A'],total-lo['B']))*Fraction(1, 2)
        lo['B'] = total-lo['A']
    # Exact rational witness, never an executable plan.
    return {b: str(1/g) if g else 'DNP' for b,g in lo.items()}


def constraints(spec, task, alternative):
    """Explain UNSAT at the upper endpoints, relaxing inventory and permissions separately."""
    v,t,i,tr = (Fraction(str(spec[k])) for k in ('vmax','tolerance','budget_ma','rise_ns'))
    keep = 1 - Fraction(str(spec.get('min_margin',0)))
    a = 1000*v/((1-t)*i)
    b = Fraction('0.8473')*(1+t)/(1000*tr)
    windows, rows = {}, {}
    for s, (_,cap) in spec['states'].items():
        k = b*Fraction(str(cap))
        rmin,rmax = windows[s] = (a/keep, keep/k)
        rows[s] = dict(min_ohms=float(rmin), max_ohms=float(rmax), empty=rmin>rmax,
                       margin_upper=1-sqrt(float(a*k)))

    boards = spec['boards']
    address_ok = ('AB' not in windows or
                  any(x!=y for x in boards['A']['addresses'] for y in boards['B']['addresses']))
    limited = alternative and alternative.get('status')=='LIMIT'
    stock_only = _continuous(spec,windows,task['resistors']) if address_ok else None
    both = stock_only or _continuous(spec,windows,'AB')
    if any(row['empty'] for row in rows.values()):
        cause, msg = 'ELECTRICAL', '电流要求的最小等效阻值超过上升时间允许的最大值。仅换电阻无法达到目标。'
    elif not both:
        cause, msg = 'ASSEMBLY', '主板冻结时，即使子板阻值任意可选，也没有一组固定上拉覆盖全部装配。'
    elif limited:
        cause, msg = 'LIMIT', '权限搜索超过上限，无法完整区分库存与权限限制。'
    elif alternative and stock_only:
        cause, msg = 'EITHER', '放宽权限可使用现有库存。保留权限时，连续阻值模型也有解。'
    elif alternative:
        cause, msg = 'PERMISSION', '只扩充阻值无效。放宽部分修改权限后，现有库存有解。'
    elif stock_only:
        cause, msg = 'STOCK', '当前权限下，连续阻值模型有解，现有库存没有合适组合。'
    else:
        cause, msg = 'BOTH', '单独放宽权限或阻值范围均无解。两者同时放宽后，连续阻值模型有解。'

    best = None
    for plan in _plans(boards):
        checks = [_check(spec,plan,s,cap[1]) for s,cap in spec['states'].items()]
        if any(r['margin'] is None or 'address' in r['errors'] for r in checks):
            continue
        margin = min(r['margin'] for r in checks)
        best = margin if best is None else max(best,margin)
    return dict(cause=cause,text=msg,windows=rows,address_blocked=not address_ok,
                best_stock_margin=best,continuous_ohms=both,continuous_within_permissions=bool(stock_only))
