"""Select purchased resistor variants in an EAGLE 9 library and patch paired XML copies."""
import re
from xml.parsers import expat
from xml.sax.saxutils import escape
from fractions import Fraction

from eagle_board import parse_drawing, parse_ohms
from eda import require


def _one(nodes, **attrs):
    matches = [n for n in nodes if all(n.get(k)==v for k,v in attrs.items())]
    require(len(matches)==1, '缺失或重名的 EAGLE 定义 / '+str(attrs))
    return matches[0]


def _instance_metadata(node, allowed, with_id=False):
    require(node.attrib.keys() <= allowed and node.get('populate','yes')=='yes', '不支持未装或未知的元件字段')
    attrs = {}
    for child in node:
        key = child.get('name')
        require(child.tag=='attribute' and key in ('NAME','VALUE','PROD_ID') and key not in attrs,
                '不支持变体、重名或未知的采购属性 / '+str(key))
        require(not len(child) and child.attrib.keys()<={'name','value','x','y','size','layer','font',
                'ratio','rot','display','align'}, '元件采购或显示属性含未知字段 / '+str(key))
        if key=='PROD_ID':
            require(with_id and child.get('value'), '不支持替代采购信息或空料号')
        else:
            require('value' not in child.attrib, '不支持锁定的显示属性 / '+key)
        attrs[key] = child.get('value')
    return attrs.get('PROD_ID')


def _pads(lib, name):
    package = _one(lib.findall('./packages/package'), name=name)
    pads = {}
    for p in package:
        if p.tag in ('smd','pad'):
            key = p.get('name')
            require(key and key not in pads, '封装焊盘名称缺失或重复')
            geometry = ('x','y','dx','dy','layer') if p.tag=='smd' else ('x','y','drill')
            require(all(p.get(k) is not None for k in geometry), '缺少封装焊盘尺寸、位置或层')
            pads[key] = p.tag, p.attrib
    require(len(pads)==2, '仅支持有两个焊盘的电阻')
    return pads


def _variant(ds, part):
    """Return the BOM identity and logical pin-to-pad mapping from the selected technology."""
    require(ds.get('prefix')=='R' and ds.attrib.keys()<={'name','prefix','uservalue'}
            and all(n.tag in ('description','gates','devices') for n in ds), '未验证的电阻器件集')
    gate = _one(ds.findall('./gates/gate'))
    device = _one(ds.findall('./devices/device'),name=part.get('device'))
    pkg = device.get('package')
    require(pkg and device.attrib.keys()=={'name','package'} and
            all(n.tag in ('connects','technologies') for n in device), '器件缺少明确的封装或有额外字段')
    ratings = re.fullmatch('-'+re.escape(pkg)+r'-(\d+(?:\.\d+|/[1-9]\d*)?)W-(\d+(?:\.\d+)?)%',
                           device.get('name',''))
    require(ratings and all(Fraction(n)>0 for n in ratings.groups()), '器件缺少明确的额定功率或公差')
    links = device.findall('./connects/connect')
    require(len(links)==2 and all(x.attrib.keys()=={'gate','pin','pad'} and
            x.get('gate')==gate.get('name') for x in links), '缺少两端的引脚与焊盘映射')
    pins = {x.get('pin'):x.get('pad') for x in links}
    require(len(pins)==len(set(pins.values()))==2, '电阻引脚与焊盘不是一一对应')
    technology = _one(device.findall('./technologies/technology'),name=part.get('technology',''))
    require(technology.attrib.keys()=={'name'} and len(technology)==2 and
            all(a.tag=='attribute' and not len(a) and a.attrib.keys()=={'name','value'} for a in technology),
            '未知或不完整的嵌入采购属性')
    metadata = {a.get('name'):a.get('value') for a in technology}
    require(metadata.keys()=={'VALUE','PROD_ID'} and metadata['PROD_ID'].strip(), '缺少单一阻值或采购料号')
    value = parse_ohms(metadata['VALUE'])
    require(parse_ohms(ds.get('name',''))==value, '器件集阻值与嵌入库不一致')
    identity = dict(deviceset=ds.get('name'),device=device.get('name'),package=pkg,prod_id=metadata['PROD_ID'])
    return value, identity, gate.attrib, pins


def available_replacements(sch_bytes, brd_bytes, refs):
    """Map each requested designator to verified ohm values, including its existing part."""
    return _catalog(parse_drawing(sch_bytes,'schematic'),parse_drawing(brd_bytes,'board'),refs)


def _catalog(sch, brd, refs):
    catalog = {}
    for ref in refs:
        require(isinstance(ref,str) and ref and ref not in catalog, '无效或重复的位号')
        part = _one(sch.findall('./parts/part'),name=ref)
        element = _one(brd.findall('./elements/element'),name=ref)
        _instance_metadata(part,{'name','library','deviceset','device','technology','value','populate'})
        prod = _instance_metadata(element,{'name','library','package','value','x','y','rot','smashed','locked','populate'},True)
        for instance in sch.findall('./sheets/sheet/instances/instance'):
            if instance.get('part')==ref:
                _instance_metadata(instance,{'part','gate','x','y','rot','smashed'})
        library = part.get('library')
        require(library and library==element.get('library'), '原理图和板的元件库不一致 / '+ref)
        slib = _one(sch.findall('./libraries/library'),name=library)
        blib = _one(brd.findall('./libraries/library'),name=library)
        sets = slib.findall('./devicesets/deviceset')
        require(len({d.get('name') for d in sets})==len(sets), '嵌入库有重名器件集 / '+library)
        original = _one(sets,name=part.get('deviceset'))
        old, identity, gate, pins = _variant(original,part)
        pkg = identity['package']
        require(identity['prod_id']==prod and element.get('package')==pkg and
                old==parse_ohms(part.get('value',''))==parse_ohms(element.get('value','')), '两份源文件与库的现有阻值、封装或料号不符 / '+ref)
        symbol = _one(slib.findall('./symbols/symbol'),name=gate.get('symbol'))
        contacts = symbol.findall('pin')
        require(len(contacts)==2 and all(c.get('direction')=='pas' for c in contacts)
                and {c.get('name') for c in contacts}==pins.keys(), '电阻符号端点不一致 / '+ref)
        pads = _pads(slib,pkg)
        require(pads==_pads(blib,pkg) and set(pins.values())==pads.keys(), '两份库的焊盘或引脚映射不符 / '+ref)
        options = {old:identity}
        ids = {prod}
        for ds in sets:
            if ds is original:
                continue
            try:
                ohm, item, other_gate, other_pins = _variant(ds,part)
            except ValueError:
                continue
            if item['package']==pkg and other_gate==gate and other_pins==pins:
                require(ohm not in options and item['prod_id'] not in ids, '同一阻值或料号映射不唯一 / '+ref)
                options[ohm] = item
                ids.add(item['prod_id'])
        catalog[ref] = options
    return catalog


_QUOTED = re.compile(b"'([^']*)'|" + b'"([^"]*)"')


def _patch(raw, path, updates):
    # Expat anchors the opening tag in the source bytes and supplies the explicit attribute order.
    # The lexical pass only finds the quote boundaries in that already recognized start tag.
    if not updates:
        return raw
    parser = expat.ParserCreate()
    parser.ordered_attributes = True
    parser.specified_attributes = True
    stack, edits, seen = [], [], set()
    def start(tag, ordered):
        attrs = dict(zip(ordered[::2],ordered[1::2]))
        stack.append((tag,attrs.get('name')))
        if tag not in (path[-1],'attribute'):
            return
        names = tuple(x[0] for x in stack)
        if names==path:
            key = attrs.get('name'),tag
        elif names==path+('attribute',) and attrs.get('name')=='PROD_ID':
            key = stack[-2][1],'PROD_ID'
        else:
            return
        if key not in updates:
            return
        index = parser.CurrentByteIndex
        require(raw.startswith(('<'+tag).encode('ascii'),index), '不支持间接 XML 节点或非 ASCII 兼容的标记编码')
        values = _QUOTED.finditer(raw,index)
        for attr in ordered[::2]:
            value = next(values)
            if attr in updates[key]:
                new = updates[key][attr]
                # ASCII references keep replacements valid even with a non-UTF-8 XML declaration.
                encoded = escape(new,{'"':'&quot;',"'":'&apos;'}).encode('ascii','xmlcharrefreplace')
                edits.append((*value.span(value.lastindex),encoded))
                seen.add((key,attr))
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda tag:stack.pop()
    parser.Parse(raw,True)
    require(seen=={(k,a) for k,attrs in updates.items() for a in attrs}, '缺少明确的原文属性')
    result = bytearray(raw)
    for lo,hi,value in sorted(edits,reverse=True):
        result[lo:hi] = value
    return bytes(result)


def update_values(sch_bytes, brd_bytes, changes):
    """Change only paired instance values and their purchasing identity in source XML copies."""
    require(isinstance(changes,dict), '改动清单须按位号填写')
    sch = parse_drawing(sch_bytes,'schematic')
    catalog = _catalog(sch,parse_drawing(brd_bytes,'board'),changes)
    schematic_edits, board_edits = {}, {}
    for ref, pair in changes.items():
        require(isinstance(pair,(tuple,list)) and len(pair)==2 and
                all(type(v) is int and v>0 for v in pair), '新旧阻值须为正整数欧姆 / '+ref)
        old, new = pair
        part = _one(sch.findall('./parts/part'),name=ref)
        require(parse_ohms(part.get('value',''))==old and new in catalog[ref], '旧阻值不符或无同规格替代料 / '+ref)
        if old!=new:
            item = catalog[ref][new]
            schematic_edits[ref,'part'] = dict(deviceset=item['deviceset'],value=str(new))
            board_edits[ref,'element'] = dict(value=str(new))
            board_edits[ref,'PROD_ID'] = dict(value=item['prod_id'])
    return (_patch(sch_bytes,('eagle','drawing','schematic','parts','part'),schematic_edits),
            _patch(brd_bytes,('eagle','drawing','board','elements','element'),board_edits))
