"""Read compact, single-sheet .eprj3 projects using the desktop editor (Python 3.8+)."""
import base64
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _project(folder):
    files = {}
    for path in folder.rglob('*'):
        require(path.resolve() == path, '工程内不支持符号链接')
        if path.is_file():
            key = path.suffix[1:]
            require(key not in files, '不支持多个同类型文档')
            files[key] = path
    require(files.keys() == {'eprj3', 'ecfg', 'esch2', 'epcb2'},
            '嘉立创工程须为四文件、单板单图页工程。EAGLE 9 单板请查看 boardweaver.py eagle --help')
    index = json.loads(files['eprj3'].read_bytes())
    profile = index['profile']
    entries = []
    for key in ('boards', 'schematics', 'sheets', 'pcbs'):
        docs = profile[key]
        require(len(docs) == 1, '只支持单板单图页工程')
        uuid, item = next(iter(docs.items()))
        require(uuid and item['uuid'] == uuid, '工程索引 ID 不一致')
        entries.append(item)
    board, sch, page, pcb = entries
    require(sch['board'] == pcb['board'] == board['uuid'] and
            page['schematic_uuid'] == sch['uuid'], '原理图和 PCB 不属于同一板')
    require(files['eprj3'].parent == folder and
            files['esch2'].stem == page['title'] and files['epcb2'].stem == pcb['title'] and
            files['ecfg'].stem == files['esch2'].parent.name == sch['name'], '索引与文件名不一致')
    return files, dict(sch=page['uuid'], pcb=pcb['uuid'])


def _records(lines):
    """Only compact streams are supported; never guess which historical edit won."""
    seen = set()
    doc = None
    for pos, line in enumerate(lines):
        header, payload = line.rstrip('\r\n').split('||', 1)
        tag = json.loads(header)
        data = json.loads(payload.rstrip('|'))
        kind = tag['type']
        require(isinstance(data, dict), '不支持含删除记录的工程')
        if kind == 'DOCHEAD':
            doc = (data['docType'], data['uuid'])
        key = (doc, kind, tag.get('id'))
        require(doc and key not in seen, '缺少文档头或含重复记录')
        seen.add(key)
        yield doc, kind, tag.get('id'), pos, data


def _values(lines, doc_type, doc_id):
    parts, devices, components, attrs = {}, {}, {}, {}
    for (typ, uuid), kind, rid, pos, item in _records(lines):
        if typ == 'DEVICE' and kind == 'META':
            devices[uuid] = (pos, item)
        if typ != doc_type:
            continue
        require(uuid == doc_id, '设计文档 ID 与索引不符')
        if kind == 'COMPONENT':
            components[rid] = (pos, item)
        elif kind == 'ATTR':
            props = attrs.setdefault(item['parentId'], {})
            require(item['key'] not in props, '同一图元有重名属性')
            props[item['key']] = (pos, item)
    for rid, component in components.items():
        fields = attrs.get(rid, {})
        keys = ('Designator', 'Device', 'Footprint', 'Name', 'Value')
        require(all(key in fields for key in keys), '缺少必要的器件属性')
        ref, dev, fp, name, val = [fields[k][1]['value'] for k in keys]
        require(all(isinstance(x, str) and x.strip() for x in (ref, dev, fp, name, val))
                and ref not in parts, '空属性或重复位号')
        edits = [(fields['Value'], fields['Value'][1], 'value')]
        inline = component[1]['attrs']
        if 'Value' in inline:
            require(inline['Value'] == val, ref+' 内嵌值与属性不符')
            edits.append((component, inline, 'Value'))
        if doc_type == 'SCH_PAGE':
            require(dev in devices, ref+' 缺少器件文档')
            device = devices[dev]
            template = device[1]['attributes']
            require(template.get('Value') == val and template.get('Footprint') == fp,
                    ref+' 器件模板与实例不符')
            edits.append((device, template, 'Value'))
        parts[ref] = (dict(device=dev, footprint_id=fp, name=name, value=val), edits)
    require(parts, '缺少器件')
    return parts


def _sources(files, ids):
    sources = []
    for key, typ, uid in [('esch2','SCH_PAGE',ids['sch']), ('epcb2','PCB',ids['pcb'])]:
        lines = files[key].read_bytes().decode('utf-8').splitlines(keepends=True)
        parts = _values(lines, typ, uid)
        sources.append((files[key], lines, parts))
    sch, pcb = [{ref: data for ref,(data,_) in items.items()} for _,_,items in sources]
    require(sch == pcb, '原生 SCH 与 PCB 的位号、器件、封装或值不一致')
    return sources, sch


def patch(folder: Path, changes: dict):
    """Patch only a caller-created copy. Preserve every non-Value field."""
    files, ids = _project(Path(folder).resolve())
    sources, parts = _sources(files, ids)
    for ref, ohms in changes.items():
        require(re.fullmatch(r'R[0-9]+', ref) and ref in parts and
                type(ohms) is int and ohms > 0, '只允许给已有电阻设置正整数欧姆值')
        data = parts[ref]
        require(data['name'] != data['value'], ref+' 名称包含阻值，不能单独改 Value')
        require(sum(p['device'] == data['device'] for p in parts.values()) == 1,
                ref+' 使用共享器件模板，拒绝改写')
    for path, lines, items in sources:
        for ref, ohms in changes.items():
            for (pos, record), target, key in items[ref][1]:
                target[key] = str(ohms)
                header, old = lines[pos].split('||',1)
                result = json.dumps(record, ensure_ascii=False, separators=(',',':'))
                lines[pos] = header+'||'+result+old[len(old.rstrip('|\r\n')):]
        path.write_bytes(''.join(lines).encode())


def _netlist(text):
    rows = [line.split() for line in text.splitlines() if line.strip()]
    require(rows and rows[0][0].startswith('!PADS-') and rows[-1][0] == '*END*',
            '网表缺少 PADS 标识或结束标记')
    parts, nets = {}, set()
    section = None
    for row in rows[1:-1]:
        key = row[0]
        if key == '*REMARK*':
            continue
        if key == '*PART*' and section is None:
            section = 'parts'
        elif key == '*NET*' and section == 'parts':
            section = 'nets'
        elif key == '*SIGNAL*' and section == 'nets':
            require(len(row) == 2 and row[1] not in nets, '重名或无效的网络')
            net = row[1]
            nets.add(net)
        elif key.startswith('*'):
            raise ValueError('不支持该网表段')
        elif section == 'parts':
            require(len(row) > 1 and key not in parts, '封装缺失或重复位号')
            parts[key] = dict(footprint=' '.join(row[1:]), pins={})
        else:
            require(nets, '缺少网络段')
            for pin in row:
                ref, number = pin.split('.')
                require(ref in parts and number and number not in parts[ref]['pins'],
                        '未知或重复引脚 '+pin)
                parts[ref]['pins'][number] = net
    require(parts and nets and nets == {n for p in parts.values() for n in p['pins'].values()},
            '空网表或网络')
    return parts


def _check(kind, obj, source):
    drc = obj['drc']
    if kind == 'sch':
        require(drc == [], '原理图 DRC 未通过')
    else:
        require(drc['state'] == 'passed' and drc['totalCount'] == drc['failedItems'] == 0
                and drc['violations'] == [], 'PCB DRC 未通过')
    parts = _netlist(obj['net'])
    require(set(parts) == set(source) == {p['ref'] for p in obj['parts']} and
            len(parts) == len(obj['parts']), kind+' 网表与器件清单不符')
    for item in obj['parts']:
        ref = item['ref']
        part = parts[ref]
        for key in ('value','name'):
            require(item.get(key) == source[ref][key], ref+' 编辑器属性不一致 '+key)
            part[key] = item[key]
        pins = dict(item['pins'])
        require(item.get('footprint') == part['footprint'] and pins and
                len(pins) == len(item['pins']) and pins.keys() == part['pins'].keys(),
                ref+' 引脚缺失、重复或封装不一致')
        if kind == 'pcb':
            require(pins == part['pins'], ref+' 焊盘网络与网表不符')
    return parts


def _run(*args):
    cli = shutil.which('lceda-pro')
    if not cli:
        raise RuntimeError('找不到 lceda-pro，请检查专业版安装目录和 PATH')
    p = subprocess.run([cli, *args], capture_output=True, timeout=160)
    obj = json.loads(p.stdout)
    if p.returncode or obj.get('ok') is not True:
        raise RuntimeError('嘉立创 CLI '+args[0]+' 失败 '+obj.get('error',{}).get('code',''))
    return obj['value']


def export(folder: Path, output: Path):
    """Validate a disposable copy, then publish only verified evidence."""
    folder, output = Path(folder).resolve(), Path(output).absolute().resolve()
    _project(folder)
    require(folder != output and folder not in output.parents, '输出目录不能在源工程内')
    require(not output.exists() or not any(output.iterdir()), '证据目录须为空')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        tmp = Path(tmp)
        files, ids = _project(Path(shutil.copytree(folder, tmp/'project'/folder.name)))
        _, source = _sources(files, ids)
        hashes = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k,p in files.items()}
        report = dict(sha256=hashes, format={}, drc={})
        stream = tmp/'all.txt'
        stream.write_bytes(b''.join(files[k].read_bytes().rstrip()+b'\n'
                                    for k in ('ecfg','esch2','epcb2')))
        for k, path in {**files, 'combined': stream}.items():
            if k == 'eprj3':
                continue
            result = _run('format','validate','--file',path.as_posix())
            summary = result['summary']
            require(result['ok'] and summary['error'] == summary['warning'] == 0, k+' 格式检查未通过')
            report['format'][k] = summary
        session = _run('open','--headless','true','--path',files['eprj3'].as_posix())['sessionId']
        evidence = {}
        try:
            doctor = _run('doctor')
            require(doctor['connected'] and doctor['versionMatch'] and doctor['bridgeVersion'],
                    'CLI 与编辑器版本不匹配或编辑器未连接')
            report['version'] = doctor['bridgeVersion']
            time.sleep(8)
            script = Path(__file__).resolve().with_name('inspect.js')
            for kind in ('sch','pcb'):
                obj = _run('invoke','--session',session,'--ext-uuid','eda','--timeout','120000',
                           '--code-file',script.as_posix(),'--args',json.dumps(dict(kind=kind)))
                require(obj['id'] == ids[kind], '编辑器打开的文档与索引不一致')
                parts = _check(kind, obj, source)
                if kind == 'sch':
                    report['parts'] = parts
                else:
                    for ref in parts:
                        require(parts[ref] == report['parts'][ref], ref+' 原理图与 PCB 逐脚检查不一致')
                report['drc'][kind] = obj['drc'] if kind == 'sch' else {
                    k: obj['drc'][k] for k in ('state','totalCount','failedItems','violations')}
                image = base64.b64decode(obj['image'].split(',',1)[1],validate=True)
                require(image.startswith(b'\x89PNG\r\n\x1a\n'), '编辑器未生成 PNG')
                evidence[kind+'.png'] = image
                evidence[kind+'.net'] = ''.join(l for l in obj['net'].splitlines(keepends=True)
                                                if not l.lstrip().startswith('*REMARK*')).encode()
                evidence[kind+'.json'] = json.dumps(obj['parts'],ensure_ascii=False,indent=2).encode()
        finally:
            status = _run('session','close','--session',session,'--destroy','true')['status']
            require(status == 'closed', '未能关闭临时编辑器会话')
            report['session_closed'] = True
        evidence['report.json'] = json.dumps(report,ensure_ascii=False,indent=2).encode()
        output.mkdir(exist_ok=True)
        for name, data in evidence.items():
            (output/name).write_bytes(data)
        return report
