"""Verify a direct header bus against the TMP102 pinout, without relying on net names."""
import re
from decimal import Decimal
from math import factorial, prod

from eda import require


ROLES = ('V+', 'GND', 'SDA', 'SCL')
STRAPS = {'12': 72, '23': 73}


def ohms(value):
    match = re.fullmatch(r'(\d+(?:\.\d+)?)([kK]?)', value)
    require(match, '无法解读电阻数值 / '+value)
    r = Decimal(match[1]) * (1000 if match[2] else 1)
    require(r == int(r) and r > 0, '只支持正整数欧姆，不用零欧表示未装')
    return int(r)


def _trace(reports, facts, partial):
    require(set(facts)-{'bijective','min_margin'}==
            set('vmax tolerance budget_ma rise_ns stock cap_pf wires straps dnp source'.split()),
            '电气约束或来源字段不完整')
    require(facts.get('bijective', True) is True, '无法确认线束一一对应且无开路、短路')
    require(isinstance(facts['source'],str) and facts['source'].strip(), '请提供外部参数依据')
    require(1.4 <= facts['vmax'] <= 3.6 and 0 < facts['budget_ma'] <= 3
            and 0 < facts['rise_ns'] <= 300, '超出首版 TMP102 Fast-mode 模型边界')
    require(set(facts['wires'])==set('AB') and set(facts['straps'])==set('AB'), '缺少线束或跳帽位置')
    require(isinstance(facts['dnp'], list) and set(facts['dnp'])<=set('AB'), '不支持的未装配置')
    stock=facts['stock']
    require(isinstance(stock,list) and all(type(r) is int and 0<=r<=10**9 for r in stock),
            '备料单位为整数欧姆，0 表示不装')
    result = {}
    for b in 'HAB':
        parts = reports[b]['parts']
        used = set()

        def pins(ref, footprint, n):
            used.add(ref)
            p = parts[ref]
            require(p['footprint']==footprint and set(p['pins'])=={str(i+1) for i in range(n)},
                    b+'.'+ref+' 封装或引脚数不支持')
            return [p['pins'][str(i+1)] for i in range(n)]

        if b=='H':
            nets = dict(zip(ROLES,pins('J3','HDR4',4)))
            ports = {s:pins(j,'HDR4',4) for s,j in zip('AB',('J1','J2'))}
            require(all(set(port)==set(nets.values()) for port in ports.values()), 'H 插座未直连 J3')
            result[b] = dict(nets=nets)
        else:
            scl,gnd,alert,add,vcc,sda = pins('U1','SOT563',6)
            require(parts['U1']['value']=='TMP102AIDRLR' and len(set((scl,gnd,alert,add,vcc,sda)))==6,
                    b+' U1 不是支持的传感器或存在引脚短接')
            nets = dict(zip(ROLES,(vcc,gnd,sda,scl)))
            require(pins('JP1','HDR3',3)==[gnd,add,vcc], b+' 跳帽与 ADD0 网络不符')
            require(set(pins('C1','C0805',2))=={vcc,gnd}, b+' C1 并非电源去耦')
            jack = pins('J1','HDR4',4)
            require(set(jack)==set(nets.values()), b+' 插座须分别直连四个总线网络')
            wire = facts['wires'][b]
            require(isinstance(wire,list) and len(wire)==4, b+' 线束须有四个针位')
            known = [i for i in wire if i is not None]
            require((partial or len(known)==4) and all(type(i) is int and 1<=i<=4 for i in known)
                    and len(set(known))==len(known), b+' 线束须为一对一映射')
            route = {}
            header = 'J1' if b=='A' else 'J2'
            for k,hnet in result['H']['nets'].items():
                start = ports[b].index(hnet)
                dest = wire[start]
                if dest is None:
                    continue
                path = f'H.{header}.{start+1} ({hnet}) → {b}.J1.{dest} ({jack[dest-1]})'
                require(jack[dest-1]==nets[k], f'线序冲突 / {k} / {path} / 预期 {nets[k]}')
                target = parts['U1']['pins']
                route[k] = path + ' → '+b+'.U1.'+next(i for i in target if target[i]==nets[k])
            result[b] = dict(nets=nets,paths=route,strap=facts['straps'][b],
                             addr=STRAPS[facts['straps'][b]])
            require(set(pins('R3','R0805',2))=={vcc,alert} and ohms(parts['R3']['value'])==10000,
                    b+' ALERT 支路不支持')

        require(len(set(nets.values()))==4 and all(nets.values()), b+' 总线网络不完整')
        refs, values = {}, []
        for role in ('SDA','SCL'):
            matches = [ref for ref,p in parts.items() if re.fullmatch(r'R\d+',ref)
                       and set(p['pins'].values())=={nets['V+'],nets[role]}]
            require(len(matches)==1, b+' '+role+' 必须恰有一个上拉')
            ref = matches[0]
            pins(ref,'R0805',2)
            refs[role] = ref
            values.append(ohms(parts[ref]['value']))
        require(used==set(parts) and values[0]==values[1], b+' 有未建模元件或两线上拉不相同')
        result[b].update(pullups=refs,ohms=0 if b in facts['dnp'] else values[0])
    return result


def trace(reports, facts):
    return _trace(reports, facts, partial=False)


def inspect_wires(reports, facts):
    """Use a confirmed bijection only. Never fill a gap from the desired net."""
    wires = facts['wires']
    require(isinstance(wires,dict) and set(wires)==set('AB'), '缺少线束')
    if facts.get('bijective', True) is True and all(
            isinstance(w,list) and None not in w for w in wires.values()):
        return None  # The caller must still trace the full mapping.
    if facts.get('bijective') is not True:
        return dict(status='BLOCKED', text='请先核实两条线束均一一对应、无开路或短路，并记录依据。')
    try:
        _trace(reports, facts, partial=True)
    except ValueError as exc:
        return dict(status='BLOCKED', text=str(exc))

    missing = {b: sorted(set(range(1,5))-set(wires[b])) for b in 'AB'}
    count = prod(factorial(len(pins)) for pins in missing.values())
    if count==1:
        resolved = {b: [missing[b][0] if i is None else i for i in wires[b]] for b in 'AB'}
        return dict(status='CONFIRMED', wires=resolved, candidate_count=count,
                    text='根据已确认的一一对应关系，用各线束唯一剩余的针号补齐映射。')

    # With k unused pins each answer leaves count/k possible permutations.
    # Query the largest k to minimize the largest remaining group.
    b = max('AB', key=lambda b: len(missing[b]))
    pin = wires[b].index(None)+1
    header = 'J1' if b=='A' else 'J2'
    return dict(status='ASK_WIRE', board=b, pin=pin, options=missing[b], candidate_count=count,
                text=f'仍有 {count} 种接法。请断电并拆下线束，核实 H.{header}.{pin} '
                     f'对应 {b}.J1 的哪一针，并记录依据。若开路或连通多针，请停止。')


def specification(mapped, task, facts):
    spec = {k:facts[k] for k in ('vmax','tolerance','budget_ma','rise_ns')}
    if 'min_margin' in facts:
        spec['min_margin'] = facts['min_margin']
    spec['states'] = {s:facts['cap_pf'][s] for s in task['states']}
    spec['boards'] = {}
    for b, m in mapped.items():
        options = facts['stock'] if b in task['resistors'] else []
        entry = dict(ohms=m['ohms'],choices=sorted({m['ohms'],*options}))
        if b!='H':
            entry.update(addr=m['addr'], addresses=list(STRAPS.values()) if b in task['jumpers'] else [m['addr']])
        spec['boards'][b] = entry
    return spec
