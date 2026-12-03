"""Find a hypothetical permission change. Never grants approval or writes an edit."""
from math import prod

from solver import _check, _plans, solve
from topology import STRAPS


def explain(spec, stock):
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
            raise ValueError('JP1 只支持 0x48 和 0x49')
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
                unlock.append(b+'.JP1')
        key = len(unlock), plan['cost'], -min(row['margin'] for row in rows)
        if rank is None or key < rank:
            best, rank = dict(unlock=unlock, plan=plan), key
    return best
