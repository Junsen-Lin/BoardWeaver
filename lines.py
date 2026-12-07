"""Plan independent SDA/SCL pull-ups and one shared pair of sensor addresses."""
from itertools import product
from math import prod

import solver
from relaxation import constraints
from topology import LINES, STRAPS


def _fixed(line, addr):
    boards = dict(line['boards'])
    for j in 'AB':
        boards[j] = dict(boards[j], addr=addr[j], addresses=[addr[j]])
    return dict(line, boards=boards)


def _pack(plans, addr, addr_cost):
    if any(p is None for p in plans.values()):
        return None
    return dict(ohms={j:{k:plans[k]['ohms'][j] for k in LINES} for j in 'HAB'},
                addr=addr, cost=addr_cost + sum(p['cost']//2 for p in plans.values()))


def solve(spec):
    """Costs add across factors. Maximizing each cheapest line's slack maximizes their minimum."""
    solver._fields(spec, 'lines', 'spec')
    lines = spec['lines']
    solver._fields(lines, 'SDA SCL', 'lines')
    for line in lines.values():
        solver._validate(line)
    a, b = (lines[k] for k in LINES)
    if (any(a.get(k, 0) != b.get(k, 0) for k in ('vmax','tolerance','budget_ma','rise_ns','min_margin'))
            or set(a['states']) != set(b['states'])):
        raise ValueError('两线须共用电气限额、裕量目标和装配种类')
    states = [s for s in ('A','B','AB') if s in a['states']]
    for board in 'AB':
        u, v = a['boards'][board], b['boards'][board]
        if u['addr'] != v['addr'] or set(u['addresses']) != set(v['addresses']):
            raise ValueError('两线的跳帽位置和权限须一致')
    counts = [prod(len(line['boards'][j]['choices']) for j in 'HAB') for line in lines.values()]
    counts.append(prod(len(a['boards'][j]['addresses']) for j in 'AB'))
    if max(counts) > 20000:
        raise ValueError('单线或地址候选数超过 20000，未执行搜索')

    orig_addr = {j:a['boards'][j]['addr'] for j in 'AB'}
    initial = {k:dict(ohms={j:lines[k]['boards'][j]['ohms'] for j in 'HAB'}, addr=orig_addr)
               for k in LINES}
    baseline = {s:{k:solver._check(lines[k], initial[k], s, lines[k]['states'][s][1])
                   for k in LINES} for s in states}
    result = dict(candidate_count=prod(counts), feasible_count=0, baseline=baseline,
                  plan=None, verified=None, question=None, conflict_states=[])
    addresses = [(int(x != orig_addr['A']) + int(y != orig_addr['B']), x, y)
                 for x, y in product(*(a['boards'][j]['addresses'] for j in 'AB'))
                 if 'AB' not in states or x != y]
    if not addresses:
        return dict(result, status='UNSAT', conflict_states=['AB'], conflict_line='address', cap_change=None)
    addr_cost, x, y = min(addresses)
    addr = dict(A=x, B=y)

    # Fix shared addresses before either search. Only doubled resistor costs remain.
    fixed = {k:_fixed(lines[k],addr) for k in LINES}
    answers = {k:solver.solve(fixed[k]) for k in LINES}
    result['feasible_count'] = len(addresses) * prod(r['feasible_count'] for r in answers.values())

    def pack(plans):
        return _pack(plans, addr, addr_cost)

    def endpoint(k, i):
        line = fixed[k]
        caps = {s:line['states'][s][i] for s in states}
        exact = dict(line, states={s:[c,c] for s,c in caps.items()})
        return caps, solver.solve(exact)['plan']

    blocked = [k for k in LINES if answers[k]['status']=='UNSAT']
    if blocked:
        # Independent factors imply every infeasible subset blocks at least one factor.
        k = min(blocked, key=lambda key:len(answers[key]['conflict_states']))
        other = next(j for j in LINES if j != k)
        bound = answers[k]['cap_change']
        change = None
        if bound and answers[other]['feasible_count']:
            plan = answers[other]['plan'] or endpoint(other, 1)[1]
            change = dict(bound, line=k, threshold_plan=pack({k:bound['threshold_plan'],other:plan}))
        return dict(result, status='UNSAT', conflict_states=answers[k]['conflict_states'],
                    conflict_line=k, cap_change=change)

    for k in LINES:
        q = answers[k]['question']
        if not q:
            continue
        other = next(j for j in LINES if j != k)
        caps, other_plan = endpoint(other, 0)
        question = dict(line=k, state=q['state'], threshold_pf=q['threshold_pf'],
                        threshold_plan=pack({k:q['threshold_plan'],other:other_plan}))
        for side in ('lower','upper'):
            plan = pack({k:q[side]['plan'],other:other_plan})
            bounds = {s:{k:q[side]['caps_pf'][s], other:caps[s]} for s in states}
            question[side] = dict(caps_pf=bounds, plan=plan, cost=plan['cost'] if plan else None)
        context = '，'.join(f'{s}.{j}={bounds[s][j]} pF' for s in states for j in LINES
                           if (s,j) != (q['state'],k))
        question['text'] = (f"{q['state']} 装配 {k} 总电容的上界是多少？请提供数值和依据。"
                            f"当 {context} 时，改动 {question['lower']['cost']} 个位号的方案"
                            f"最多可承受约 {q['threshold_pf']:g} pF，判定用的数值见 threshold_pf。")
        return dict(result, status='ASK', question=question)

    plan = pack({k:answers[k]['plan'] for k in LINES})
    verified = {s:{k:answers[k]['verified'][s] for k in LINES} for s in states}
    return dict(result, status='REPAIR' if plan['cost'] else 'PASS', plan=plan, verified=verified)


def _unlock(line, refs, stock):
    boards = dict(line['boards'])
    for j in refs:
        boards[j] = dict(boards[j], choices=sorted({boards[j]['ohms'],*stock}))
    count = prod(len(b['choices']) for b in boards.values())
    if count > 20000:
        return dict(status='LIMIT',candidate_count=count,plan=None,unlock=[])
    best, rank = None, None
    for plan in solver._plans(boards):
        rows = [solver._check(line,plan,s,c[1]) for s,c in line['states'].items()]
        if any(r['errors'] for r in rows):
            continue
        unlock = [ref for j,ref in refs.items() if plan['ohms'][j] not in line['boards'][j]['choices']]
        key = len(unlock), plan['cost'], -min(r['margin'] for r in rows)
        if rank is None or key < rank:
            best, rank = dict(unlock=unlock,plan=plan), key
    return best


def explain(spec, task, mapped, stock):
    """After UNSAT, test all upper endpoints with H frozen. Never authorize changes."""
    if not isinstance(stock,list) or any(type(r) is not int or not 0<=r<=10**9 for r in stock):
        raise ValueError('库存须为整数欧姆，0 表示不装')
    a = spec['lines']['SDA']
    active = sorted(set(''.join(a['states'])))
    boards = a['boards']
    if any(v not in STRAPS.values() for j in 'AB' for v in boards[j]['addresses']):
        raise ValueError('地址跳帽只支持 0x48 和 0x49')
    options = [STRAPS.values() if j in active else [boards[j]['addr']] for j in 'AB']
    def rank(pair):
        return (sum(v not in boards[j]['addresses'] for j,v in zip('AB',pair)),
                sum(v != boards[j]['addr'] for j,v in zip('AB',pair)),pair)
    missing, addr_cost, pair = min(rank(p) for p in product(*options)
                                   if 'AB' not in a['states'] or p[0]!=p[1])
    addr = dict(zip('AB',pair))
    unlock = [j+'.'+mapped[j].get('jumper','JP1') for j in 'AB' if addr[j] not in boards[j]['addresses']]
    plans, proofs, limit = {}, {}, None
    for k in LINES:
        line = _fixed(spec['lines'][k],addr)
        line['states'] = {s:[c[1],c[1]] for s,c in line['states'].items()}
        h = line['boards']['H']
        line['boards']['H'] = dict(h,choices=[h['ohms']])
        plans[k] = solver.solve(line)['plan']
        if plans[k]:
            continue
        refs = {j:j+'.'+mapped[j]['pullups'][k] for j in active}
        editable = [j for j in refs if refs[j] in task['refs']]
        alt = _unlock(line,refs,stock)
        proofs[k] = constraints(line,dict(resistors=editable),alt)
        witness = proofs[k]['continuous_ohms']
        if witness:
            for j in set('AB')-set(active):
                witness[j] = str(line['boards'][j]['ohms'] or 'DNP')
        if alt:
            if alt.get('status')=='LIMIT':
                limit = dict(alt,line=k)
            else:
                plans[k] = alt['plan']
                unlock.extend(alt['unlock'])
    # Individual permissions are disjoint across lines and jumpers.
    joint = _pack(plans,addr,addr_cost)
    hypothetical = dict(unlock=sorted(unlock),plan=joint) if joint and unlock else limit
    blocked = list(proofs) + (['双板地址'] if missing else [])
    msg = ('按各电容上界的上端核算，当前限制下未通过的项目为'+'、'.join(blocked)+'。'
           '各线单独分析电气约束。连续阻值仅作数学见证。'
           '改板须同时满足两线和地址要求，并另行确认权限和方案。')
    return dict(hypothetical=hypothetical,
                constraints=dict(text=msg,lines=proofs,address_blocked=bool(missing)))
