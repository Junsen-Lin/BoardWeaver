"""Read the default assembled topology of SparkFun's SEN-16304 EAGLE 9 design.

This checks logical net assignments and the local solder-bridge footprint copper.
External harnesses, assembled jumper rework, capacitance and PCB DRC need separate evidence.
"""
from collections import defaultdict
from decimal import Decimal
import re
from xml.etree import ElementTree as ET


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_ohms(text):
    m = re.fullmatch(r'([0-9]{1,10}(?:\.[0-9]{1,8})?)\s*([kKM]?)(?:Ω|[Oo][Hh][Mm][Ss]?)?',
                     str(text).strip())
    _require(m, '电阻值须为正整数欧姆或带 k/M 倍率的阻值')
    value = Decimal(m[1]) * {'': 1, 'k': 1000, 'K': 1000, 'M': 1000000}[m[2]]
    _require(0 < value <= 10**9 and value == int(value), '阻值超出支持的整数欧姆范围')
    return int(value)


def _index(nodes, label, key='name'):
    result = {}
    for node in nodes:
        name = node.get(key)
        _require(name is not None and name not in result, label+' 名称缺失或重复')
        result[name] = node
    return result


def _one(items, why):
    values = list(items)
    _require(len(values) == 1, why)
    return values[0]


def parse_drawing(data, kind):
    _require(isinstance(data, bytes) and len(data) <= 20_000_000 and b'<!ENTITY' not in data.upper()
             and b'\x00' not in data, '需要 EAGLE 9 UTF-8 XML 文档')
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as exc:
        raise ValueError('EAGLE XML 无法解析') from exc
    _require(root.tag == 'eagle' and re.fullmatch(r'9\.\d+(?:\.\d+)?', root.get('version','')),
             '只支持 EAGLE 9 XML')
    doc = _one(root.findall('drawing/'+kind), '缺少唯一的 EAGLE '+kind)
    _require(not doc.findall('.//variant') and not doc.findall('variantdefs/*') and
             not doc.findall('modules/*'), '不支持装配变体或层次模块')
    return doc


def _packages(lib):
    return _index(lib.findall('packages/package'), '封装')


def _copper(pkg):
    return [n for n in pkg if n.tag in ('smd','pad','via') or n.get('layer') in ('1','16')]


def _geometry(pkg):
    return sorted((n.tag, tuple(sorted(n.attrib.items())),
                   tuple((c.tag, tuple(sorted(c.attrib.items()))) for c in n)) for n in _copper(pkg))


def _bridges(pkg):
    """These footprints use collinear isolated SMD pads and straight centre-to-centre tracks."""
    points, intervals, edges = {}, [], []
    for pad in pkg.findall('smd'):
        _require(pad.get('layer') == '1' and pad.get('rot','R0') == 'R0' and Decimal(pad.get('y')) == 0,
                 '焊桥焊盘几何不支持')
        x, width, height = (Decimal(pad.attrib[k]) for k in ('x','dx','dy'))
        _require(x.is_finite() and width.is_finite() and height.is_finite() and width>0 and height>0
                 and x not in points, '焊桥焊盘尺寸或坐标无效')
        points[x] = pad.attrib['name']
        intervals.append((x-width/2, x+width/2))
    spans = sorted(intervals)
    _require(all(a[1]<b[0] for a,b in zip(spans,spans[1:])), '焊桥焊盘重叠')
    for wire in _copper(pkg):
        if wire.tag == 'smd':
            continue
        _require(wire.tag == 'wire' and wire.get('layer') == '1' and wire.get('curve','0') == '0'
                 and Decimal(wire.attrib['y1']) == Decimal(wire.attrib['y2']) == 0
                 and Decimal(wire.attrib['width']) == Decimal('0.254'), '不支持的焊桥铜连片')
        x1,x2 = sorted(Decimal(wire.attrib[a]) for a in ('x1','x2'))
        _require(x1 < x2 and x1 in points and x2 in points and not any(x1<x<x2 for x in points),
                 '焊桥铜连片未连接相邻焊盘中心')
        edges.append(tuple(sorted((points[x1],points[x2]))))
    _require(len(edges)==len(set(edges)), '重复焊桥铜连片')
    return sorted(edges)


def _read_parts(sch,brd):
    slibs = _index(sch.findall('libraries/library'),'原理图库')
    blibs = _index(brd.findall('libraries/library'),'PCB 库')
    parts = _index(sch.findall('parts/part'),'原理图位号')
    elements = _index(brd.findall('elements/element'),'PCB 位号')
    sheets = _one(sch.findall('sheets/sheet'),'仅支持单张原理图')
    placed = defaultdict(list)
    for instance in sheets.findall('instances/instance'):
        placed[instance.attrib['part']].append(instance.attrib['gate'])
    _require(set(placed)<=set(parts),'原理图图页含未知元件实例')
    for ref in parts.keys()-elements.keys():
        p=parts[ref]
        _require(p.get('library')=='SparkFun-PowerSymbols' and p.get('deviceset') in ('3.3V','GND'),
                 '原理图器件在 PCB 中不存在 / '+ref)
    nets = _index(sheets.findall('nets/net'),'原理图网络')
    signals = _index(brd.findall('signals/signal'),'PCB 网络')
    _require(nets.keys()==signals.keys(), '原理图和 PCB 的网络名称不一致')
    tracks = defaultdict(dict)
    for name, sig in signals.items():
        for pin in sig.findall('contactref'):
            ref,pad = pin.attrib['element'],pin.attrib['pad']
            _require(ref in elements and pad not in tracks[ref], 'PCB 出现未知元件或重复焊盘')
            tracks[ref][pad] = name

    physical, maps = {}, {}
    for ref, elem in elements.items():
        lib,pkg_name = elem.attrib['library'],elem.attrib['package']
        pkg = _packages(blibs[lib])[pkg_name]
        pads = _index((n for n in pkg if n.tag in ('smd','pad')),'封装焊盘')
        if ref not in tracks:
            artwork = (lib=='SparkFun-Aesthetics' or lib.startswith('buzzard_labels (') or
                       (lib=='SparkFun-Hardware' and pkg_name=='STAND-OFF'))
            fiducial = lib=='SparkFun-Aesthetics' and pkg_name=='FIDUCIAL-MICRO' and set(pads)=={'1'}
            _require((artwork and not _copper(pkg)) or (fiducial and len(_copper(pkg))==1),
                     '有未建模的离散器件或铜图元 / '+ref)
            continue
        part = parts[ref]
        for instance in (part,elem):
            _require(instance.get('populate','yes')=='yes' and not any(
                (a.get('name') or '').upper() in ('DNP','DNF','POPULATE','DO_NOT_POPULATE','FITTED')
                for a in instance.findall('attribute')), '器件装配状态不明或未装 / '+ref)
        _require(part.attrib['library']==lib, '器件库不一致 / '+ref)
        slib = slibs[lib]
        ds = _index(slib.findall('devicesets/deviceset'),'器件组')[part.attrib['deviceset']]
        dev = _index(ds.findall('devices/device'),'器件')[part.attrib['device']]
        _require(dev.get('package')==pkg_name and _geometry(pkg)==_geometry(_packages(slib)[pkg_name]),
                 '两图封装或焊盘铜定义不符 / '+ref)
        if lib!='SparkFun-Jumpers':
            _require(all(n.tag in ('smd','pad') for n in _copper(pkg)), '普通器件封装中有未支持的铜图元 / '+ref)
        gates = _index(ds.findall('gates/gate'),'符号门')
        symbols = _index(slib.findall('symbols/symbol'),'符号')
        mapping = {}
        for c in dev.findall('connects/connect'):
            gate,pin,pad = (c.attrib[k] for k in ('gate','pin','pad'))
            symbol = symbols[gates[gate].attrib['symbol']]
            _require(pin in _index(symbol.findall('pin'),'符号引脚') and pad in pads and
                     (gate,pin) not in mapping and pad not in mapping.values(), '库引脚焊盘映射不支持 / '+ref)
            mapping[gate,pin] = pad
        _require(set(mapping.values())==set(tracks[ref]), '未接引脚或 PCB 焊盘与库映射不符 / '+ref)
        _require(sorted(placed[ref])==sorted({gate for gate,_ in mapping}),
                 '原理图符号门未放置或重复 / '+ref)
        extras=set(pads)-set(tracks[ref])
        _require(not extras or (pkg_name=='JST04_1MM_RA' and extras=={'NC1','NC2'}),'有未解释焊盘 / '+ref)
        maps[ref] = mapping
        physical[ref] = (part,elem,dev,pkg)

    translated = defaultdict(dict)
    for net,node in nets.items():
        for c in node.findall('segment/pinref'):
            ref,pin = c.attrib['part'],c.attrib['pin']
            if ref not in maps:
                p = parts[ref]
                _require(ref not in elements and p.get('library')=='SparkFun-PowerSymbols' and
                         p.get('deviceset')==net==pin and net in ('3.3V','GND'), '未知符号端点 / '+ref)
                continue
            pad = maps[ref][c.attrib['gate'],pin]
            _require(pad not in translated[ref], '原理图重复引脚 / '+ref)
            translated[ref][pad] = net
    _require(translated==tracks, '原理图与 PCB 逐脚网络不一致')
    return physical,maps,tracks


def _inspect(sch,brd):
    parts,maps,wires = _read_parts(sch,brd)
    def select(lib, package):
        return [r for r,(p,e,_,_) in parts.items() if p.get('library')=='SparkFun-'+lib and
                e.get('package')==package]
    def single(lib,package):
        return _one(select(lib,package),'缺少唯一的 '+lib+'/'+package)
    chip = single('Sensors','SOT563')
    p,e,_,_ = parts[chip]
    chip_pads = dict(SCL='1',GND='2',ALERT='3',ADD0='4',VCC='5',SDA='6')
    _require(p.get('deviceset')==e.get('value')=='TMP102' and
             {k[1]:v for k,v in maps[chip].items()}==chip_pads, 'TMP102 型号或引脚定义不符')
    nets = {k:wires[chip][pad] for k,pad in chip_pads.items()}
    v,g = nets['VCC'],nets['GND']
    _require((v,g)==('3.3V','GND') and len(set(nets.values()))==6, '供电或传感器网络有误')
    used = {chip}
    def check(ref,pins):
        _require(wires[ref]==pins, '未支持的支路或引脚接线 / '+ref)
        used.add(ref)
    ports = select('Connectors','JST04_1MM_RA') + select('Connectors','1X04_NO_SILK')
    _require(len(select('Connectors','JST04_1MM_RA'))==2 and len(ports)==3,'需要双 Qwiic 和四针接口')
    for ref in ports:
        _require(parts[ref][0].get('deviceset') in ('QWIIC_CONNECTOR','I2C_STANDARD'),'未知接口型号 / '+ref)
        check(ref,dict(zip('1234',(g,v,nets['SDA'],nets['SCL']))))
    irq,cap=single('Connectors','1X01_NO_SILK'), single('Capacitors','0603')
    _require(parts[irq][0].get('deviceset')=='CONN_01' and parts[cap][0].get('deviceset')=='0.1UF' and
             parts[cap][0].get('value')==parts[cap][1].get('value')=='0.1uF','接口或去耦器件资料有误')
    check(irq,{'1':nets['ALERT']})
    check(cap,{'1':v,'2':g})
    jumpers = {}
    def jumper(foot,edges):
        ref = single('Jumpers',foot)
        actual = _bridges(parts[ref][3])
        _require(actual==edges,'默认焊桥铜连片与支持的装配不符 / '+ref)
        jumpers[ref] = dict(package=foot,bridges=[list(edge) for edge in actual],pins=wires[ref])
        return ref
    supply = jumper('SMT-JUMPER_3_2-NC_TRACE_SILK',[('1','2'),('2','3')])
    feed = wires[supply]
    _require(set(feed)==set('123') and feed['2']==v,'上拉供电桥中脚未接电源')
    used.add(supply)
    addr = jumper('SMT-JUMPER_3_1-NC_TRACE_NO-SILK',[('2','3')])
    check(addr,{'1':v,'2':nets['ADD0'],'3':g})
    check(jumper('SMT-JUMPER_3_NO_NO-SILK',[]),{'1':nets['SCL'],'2':nets['ADD0'],'3':nets['SDA']})

    resistors = select('Resistors','0603')
    pullups = {}
    for line, pad in (('SDA','3'),('SCL','1')):
        ref = _one((r for r in resistors if nets[line] in wires[r].values()),line+' 须有唯一上拉电阻')
        check(ref,{'1':feed[pad],'2':nets[line]})
        p,e,dev,_ = parts[ref]
        _require(p.attrib['device']=='-0603-1/10W-1%' and not p.get('technology') and
                 not p.findall('attribute'), '上拉电阻规格或属性覆盖不支持 / '+ref)
        tech = _one(dev.findall('technologies/technology'),'电阻库技术参数不唯一')
        attrs = _index(tech.findall('attribute'),'技术参数')
        prod = attrs['PROD_ID'].attrib['value']
        ohms = parse_ohms(p.attrib['value'])
        _require(ohms==parse_ohms(e.attrib['value'])==parse_ohms(p.attrib['deviceset'])==
                 parse_ohms(attrs['VALUE'].attrib['value']) and prod and tech.get('name')=='' and
                 _index(e.findall('attribute'),'PCB 属性')['PROD_ID'].get('value')==prod,
                 '电阻阻值、库型号或采购属性不一致 / '+ref)
        pullups[line] = dict(ref=ref,ohms=ohms,prod_id=prod,deviceset=p.attrib['deviceset'])
    alert = _one((r for r in resistors if nets['ALERT'] in wires[r].values()),'ALERT 上拉不唯一')
    _require(parts[alert][0].get('deviceset')=='10KOHM' and parts[alert][0].get('value')==
             parts[alert][1].get('value')=='10k','ALERT 上拉型号不支持')
    check(alert,{'1':v,'2':nets['ALERT']})
    led = single('LED','LED-0603')
    _require(parts[led][0].get('deviceset')=='LED-RED' and parts[led][0].get('value')==
             parts[led][1].get('value')=='RED','电源 LED 型号不支持')
    power = jumper('SMT-JUMPER_2_NC_TRACE_SILK',[('1','2')])
    led_a, led_feed = wires[led]['A'],wires[power]['1']
    check(led,{'A':led_a,'C':g})
    check(power,{'1':led_feed,'2':v})
    series = _one((r for r in resistors if led_a in wires[r].values()),'电源指示灯限流支路不唯一')
    _require(parts[series][0].get('deviceset')=='1KOHM' and parts[series][0].get('value')==
             parts[series][1].get('value')=='1k','指示灯限流电阻型号不支持')
    check(series,{'1':led_a,'2':led_feed})
    _require(len(set(nets.values()) | {feed['1'],feed['3'],led_a,led_feed})==10 and
             set(parts)==used, '存在额外器件、网络合并或未建模支路')
    return dict(pullups=pullups,tolerance=0.01,address=0x48,
                chip=dict(ref=chip,package='SOT563',pads=chip_pads),nets=nets,
                connectors={r:wires[r] for r in ports},jumpers=jumpers,
                evidence=dict(connected_parts=len(parts),matched_pads=sum(map(len,wires.values())),
                              scope='SEN-16304 默认装配；仅板内符号、焊盘、网络与封装焊桥'))


def inspect_pair(sch_bytes,brd_bytes):
    """Reject incomplete pairs and topologies outside the default SEN-16304 circuit."""
    try:
        return _inspect(parse_drawing(sch_bytes,'schematic'),parse_drawing(brd_bytes,'board'))
    except (KeyError, TypeError, ArithmeticError) as exc:
        raise ValueError('EAGLE 工程字段、元件或库定义不完整 / '+str(exc)) from None
