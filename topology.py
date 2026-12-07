"""Verify a direct header bus against the TMP102 pinout, without relying on net names."""
import re
from decimal import Decimal
from math import factorial, prod

from eda import require


ROLES = ('V+', 'GND', 'SDA', 'SCL')
LINES = ('SDA', 'SCL')
STRAPS = {'12': 72, '23': 73}
_SENSOR_REFS = dict(sensor='U1', jumper='JP1', decoupling='C1', connector='J1', alert_pullup='R3')
_DEFAULT_REFS = dict(H=dict(controller='J3', port_a='J1', port_b='J2'), A=_SENSOR_REFS, B=_SENSOR_REFS)
REF_PATTERN = r'[A-Za-z][A-Za-z0-9_-]*'


def board_roles(facts):
    if 'roles' not in facts:
        return _DEFAULT_REFS
    roles = facts['roles']
    require(isinstance(roles, dict) and roles.keys()==_DEFAULT_REFS.keys(),
            '角色映射须包含 H、A、B 三块板')
    for board, expected in _DEFAULT_REFS.items():
        refs = roles[board]
        require(isinstance(refs, dict) and refs.keys()==expected.keys(),
                board+' 的角色映射须包含 '+', '.join(expected))
        require(all(isinstance(ref,str) and re.fullmatch(REF_PATTERN,ref) for ref in refs.values()),
                board+' 的角色位号格式无效')
        require(len(set(refs.values()))==len(refs), board+' 的不同角色不可使用相同位号')
    return roles


def wire_connectors(facts, board):
    roles = board_roles(facts)
    return roles['H']['port_'+board.lower()], roles[board]['connector']


def ohms(value):
    match = re.fullmatch(r'(\d+(?:\.\d+)?)([kK]?)', value)
    require(match, '无法解读电阻数值 / '+value)
    r = Decimal(match[1]) * (1000 if match[2] else 1)
    require(r == int(r) and r > 0, '只支持正整数欧姆，不用零欧表示未装')
    return int(r)


def per_line(facts):
    caps = facts['cap_pf']
    require(isinstance(caps,dict) and caps and set(caps)<={'A','B','AB'}, '无效的装配电容表')
    if all(isinstance(c,list) for c in caps.values()):
        return False
    require(all(isinstance(c,dict) and set(c)==set(LINES) and
                all(isinstance(v,list) for v in c.values()) for c in caps.values()),
            '逐线电容须分别给出 SDA 和 SCL，不能与共用电容格式混用')
    return True


def _active(states):
    if states is None:
        return ['A','B']
    require(isinstance(states,(list,tuple)) and states and
            all(s in ('A','B','AB') for s in states), '无效的装配要求')
    return sorted(set(''.join(states)))


def _trace(reports, facts, partial, active):
    require(set(facts)-{'bijective','min_margin','roles'}==
            set('vmax tolerance budget_ma rise_ns stock cap_pf wires straps dnp source'.split()),
            '电气约束或来源字段不完整')
    require(facts.get('bijective', True) is True, '无法确认线束一一对应且无开路、短路')
    require(isinstance(facts['source'],str) and facts['source'].strip(), '请提供外部参数依据')
    for key in ('vmax','budget_ma','rise_ns'):
        require(type(facts[key]) in (int,float), 'facts.'+key+' 须填写有依据的数值')
    require(1.4 <= facts['vmax'] <= 3.6 and 0 < facts['budget_ma'] <= 3
            and 0 < facts['rise_ns'] <= 300, '超出首版 TMP102 Fast-mode 模型边界')
    require(isinstance(facts['wires'],dict) and set(active)<=set(facts['wires'])<=set('AB')
            and set(facts['straps'])==set('AB'), '缺少线束或跳帽位置')
    separate = per_line(facts)
    dnp = facts['dnp']
    require(isinstance(dnp,list) and all(isinstance(x,str) for x in dnp)
            and len(set(dnp))==len(dnp), '不支持的未装配置')
    stock=facts['stock']
    require(isinstance(stock,list) and all(type(r) is int and 0<=r<=10**9 for r in stock),
            '备料单位为整数欧姆，0 表示不装')
    result = {}
    roles = board_roles(facts)
    for b in 'HAB':
        parts = reports[b]['parts']
        devices = roles[b]
        for role,ref in devices.items():
            require(ref in parts, f'{b}.{ref} 不存在，无法核对 {role} 角色')
        used = set()

        def pins(ref, footprint, n):
            used.add(ref)
            p = parts[ref]
            require(p['footprint']==footprint and set(p['pins'])=={str(i+1) for i in range(n)},
                    b+'.'+ref+' 封装或引脚数不支持')
            return [p['pins'][str(i+1)] for i in range(n)]

        if b=='H':
            controller = devices['controller']
            nets = dict(zip(ROLES,pins(controller,'HDR4',4)))
            ports = {s:pins(devices['port_'+s.lower()],'HDR4',4) for s in 'AB'}
            require(all(set(port)==set(nets.values()) for port in ports.values()), 'H 插座未直连 '+controller)
            result[b] = dict(nets=nets)
        else:
            sensor, jumper = devices['sensor'], devices['jumper']
            connector, cap, alert_r = devices['connector'], devices['decoupling'], devices['alert_pullup']
            scl,gnd,alert,add,vcc,sda = pins(sensor,'SOT563',6)
            require(parts[sensor]['value']=='TMP102AIDRLR' and len(set((scl,gnd,alert,add,vcc,sda)))==6,
                    b+'.'+sensor+' 不是支持的传感器或存在引脚短接')
            nets = dict(zip(ROLES,(vcc,gnd,sda,scl)))
            require(pins(jumper,'HDR3',3)==[gnd,add,vcc], b+'.'+jumper+' 跳帽与 ADD0 网络不符')
            require(set(pins(cap,'C0805',2))=={vcc,gnd}, b+'.'+cap+' 并非电源去耦')
            jack = pins(connector,'HDR4',4)
            require(set(jack)==set(nets.values()), b+'.'+connector+' 插座须分别直连四个总线网络')
            route = {}
            if b in active:
                wire = facts['wires'][b]
                require(isinstance(wire,list) and len(wire)==4, b+' 线束须有四个针位')
                known = [i for i in wire if i is not None]
                require((partial or len(known)==4) and all(type(i) is int and 1<=i<=4 for i in known)
                        and len(set(known))==len(known), b+' 线束须为一对一映射')
                header = roles['H']['port_'+b.lower()]
                for k,hnet in result['H']['nets'].items():
                    start = ports[b].index(hnet)
                    dest = wire[start]
                    if dest is None:
                        continue
                    path = f'H.{header}.{start+1} ({hnet}) → {b}.{connector}.{dest} ({jack[dest-1]})'
                    require(jack[dest-1]==nets[k], f'线序冲突 / {k} / {path} / 预期 {nets[k]}')
                    target = parts[sensor]['pins']
                    route[k] = path + f' → {b}.{sensor}.'+next(i for i in target if target[i]==nets[k])
            result[b] = dict(nets=nets,paths=route,strap=facts['straps'][b],
                             addr=STRAPS[facts['straps'][b]])
            if 'roles' in facts:
                result[b]['jumper'] = jumper
            require(set(pins(alert_r,'R0805',2))=={vcc,alert} and ohms(parts[alert_r]['value'])==10000,
                    b+'.'+alert_r+' ALERT 支路不支持')

        require(len(set(nets.values()))==4 and all(nets.values()), b+' 总线网络不完整')
        refs, values = {}, {}
        for role in LINES:
            matches = [ref for ref,p in parts.items() if re.fullmatch(r'R\d+',ref)
                       and set(p['pins'].values())=={nets['V+'],nets[role]}]
            require(len(matches)==1, b+' '+role+' 必须恰有一个上拉')
            ref = matches[0]
            pins(ref,'R0805',2)
            refs[role] = ref
            value = ohms(parts[ref]['value'])
            values[role] = 0 if b+'.'+ref in dnp else value
        require(used==set(parts) and (separate or values['SDA']==values['SCL']),
                b+' 有未建模元件或两线上拉不相同')
        result[b].update(pullups=refs,ohms=values if separate else (0 if b in dnp else values['SDA']))
    valid_dnp = {b+'.'+ref for b in 'AB' for ref in result[b]['pullups'].values()} if separate else set('AB')
    require(set(dnp)<=valid_dnp, '不支持的未装配置')
    return result


def trace(reports, facts, states=None):
    return _trace(reports, facts, partial=False, active=_active(states))


def inspect_wires(reports, facts, states=None):
    """Use a confirmed bijection only. Never fill a gap from the desired net."""
    wires = facts['wires']
    active = _active(states)
    require(isinstance(wires,dict) and set(active)<=set(wires)<=set('AB'), '缺少线束')
    if facts.get('bijective', True) is True and all(
            isinstance(wires[b],list) and None not in wires[b] for b in active):
        return None  # The caller must still trace the full mapping.
    if facts.get('bijective') is not True:
        scope = '两条线束均' if len(active)==2 else active[0]+' 线束'
        return dict(status='BLOCKED', text='请先核实'+scope+'一一对应、无开路或短路，并记录依据。')
    try:
        _trace(reports, facts, partial=True, active=active)
    except ValueError as exc:
        return dict(status='BLOCKED', text=str(exc))

    missing = {b: sorted(set(range(1,5))-set(wires[b])) for b in active}
    count = prod(factorial(len(pins)) for pins in missing.values())
    if count==1:
        resolved = {b: [missing[b][0] if i is None else i for i in wires[b]] for b in active}
        return dict(status='CONFIRMED', wires={**wires, **resolved}, candidate_count=count,
                    text='根据已确认的一一对应关系，用各线束唯一剩余的针号补齐映射。')

    # With k unused pins each answer leaves count/k possible permutations.
    # Query the largest k to minimize the largest remaining group.
    b = max(active, key=lambda b: len(missing[b]))
    pin = wires[b].index(None)+1
    header, connector = wire_connectors(facts,b)
    return dict(status='ASK_WIRE', board=b, pin=pin, options=missing[b], candidate_count=count,
                text=f'仍有 {count} 种接法。请断电并拆下线束，核实 H.{header}.{pin} '
                     f'对应 {b}.{connector} 的哪一针，并记录依据。若开路或连通多针，请停止。')


def specification(mapped, task, facts):
    active = _active(task['states'])
    require(all(set(mapped[b]['paths'])==set(ROLES) for b in active), '装配要求超出已核实的线束范围')
    separate = per_line(facts)
    require(separate==('refs' in task), '逐线模式须按位号授权，共用电容模式不接受位号权限')
    require(set(task['states'])<=set(facts['cap_pf']), '缺少装配电容上界')
    for key in ('resistors','jumpers'):
        require(isinstance(task[key],list) and set(task[key])<=set('AB'), '只能授权子板 / '+key)
    refs = task.get('refs',[])
    if separate:
        allowed = {b+'.'+ref for b in active for ref in mapped[b]['pullups'].values()}
        require(not task['resistors'] and isinstance(refs,list) and
                all(isinstance(r,str) and r in allowed for r in refs) and len(set(refs))==len(refs),
                '逐线模式只接受参与装配的子板上拉位号，不可重复或按整板授权')

    def line_spec(role):
        spec = {k:facts[k] for k in ('vmax','tolerance','budget_ma','rise_ns')}
        if 'min_margin' in facts:
            spec['min_margin'] = facts['min_margin']
        caps = facts['cap_pf']
        spec['states'] = {s:caps[s][role] if role else caps[s] for s in task['states']}
        spec['boards'] = {}
        for b,m in mapped.items():
            value = m['ohms'][role] if role else m['ohms']
            editable = b+'.'+m['pullups'][role] in refs if role else b in task['resistors']
            choices = sorted({value,*facts['stock']}) if b in active and editable else [value]
            entry = dict(ohms=value,choices=choices)
            if b!='H':
                movable = b in active and b in task['jumpers']
                entry.update(addr=m['addr'],addresses=list(STRAPS.values()) if movable else [m['addr']])
            spec['boards'][b] = entry
        return spec

    return dict(lines={r:line_spec(r) for r in LINES}) if separate else line_spec(None)
