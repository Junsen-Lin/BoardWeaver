"""Diagnose a supported EAGLE TMP102 drawing pair and revise approved copies."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import lines
from eda import require
from topology import LINES


def specifications(case, board, catalog):
    fields = {'source','vmax','budget_ma','rise_ns','cap_pf','stock_ohms','approved_refs','external_pullups'}
    require(isinstance(case,dict) and set(case)-{'min_margin'} == fields,
            '工单字段须为 '+', '.join(sorted(fields))+'，可选 min_margin')
    require(isinstance(case['source'],str) and case['source'].strip(), '请在 source 填写预算和外部装配条件依据')
    require(case['external_pullups']=='none', '此单板工况要求确认主控、线束及其他外接器件均无额外上拉')
    for key in ('vmax','budget_ma','rise_ns'):
        require(type(case[key]) in (int,float), key+' 须填写有依据的数值')
    require(1.4<=case['vmax']<=3.6 and 0<case['budget_ma']<=3 and 0<case['rise_ns']<=300,
            '工况超出 TMP102 Fast-mode 支持范围')
    require(isinstance(case['cap_pf'],dict) and set(case['cap_pf'])==set(LINES),
            'cap_pf 须包含 SDA、SCL 两条线的总电容上界区间')
    stock = case['stock_ohms']
    require(isinstance(stock,list) and all(type(r) is int and 0<r<=10**9 for r in stock),
            'stock_ohms 须为库存中的正整数欧姆')
    refs = case['approved_refs']
    actual = {p['ref'] for p in board['pullups'].values()}
    require(isinstance(refs,list) and all(isinstance(ref,str) and ref in actual for ref in refs)
            and len(set(refs))==len(refs), 'approved_refs 只接受实际总线上拉位号，不能重复')
    specs, excluded = {}, {}
    for line in LINES:
        part = board['pullups'][line]
        ref, old = part['ref'], part['ohms']
        choices = {old}
        if ref in refs:
            available = catalog[ref]
            choices.update(r for r in stock if r in available)
            missing = sorted(set(stock)-available.keys())
            if missing:
                excluded[ref] = missing
        # A denotes this board. The solver ignores B in the single-A assembly.
        addr = board['address']
        boards = dict(H=dict(ohms=0,choices=[0]),
                      A=dict(ohms=old,choices=sorted(choices),addr=addr,addresses=[addr]),
                      B=dict(ohms=0,choices=[0],addr=addr,addresses=[addr]))
        specs[line] = dict(boards=boards,states={'A':case['cap_pf'][line]},tolerance=board['tolerance'],
                           vmax=case['vmax'],budget_ma=case['budget_ma'],rise_ns=case['rise_ns'],
                           min_margin=case.get('min_margin',0))
    return dict(lines=specs), excluded


def diagnose(case, board, catalog, hashes):
    spec, excluded = specifications(case,board,catalog)
    result = lines.solve(spec)
    changes = {}
    if result['status']=='REPAIR':
        for line in LINES:
            part = board['pullups'][line]
            ref, old = part['ref'], part['ohms']
            new = result['plan']['ohms']['A'][line]
            if new != old:
                target = catalog[ref][new]
                changes[ref] = dict(line=line,before_ohms=old,after_ohms=new,
                                    old_prod_id=part['prod_id'],prod_id=target['prod_id'],
                                    deviceset=target['deviceset'])
        require(len(changes)==result['plan']['cost'], '改动位号与方案成本不一致')
    approval = None
    if changes:
        payload = ['eagle-bom-v1',case,hashes,changes]
        approval = hashlib.sha256(json.dumps(payload,sort_keys=True,allow_nan=False).encode()).hexdigest()
    return dict(case=case,input_sha256=hashes,board=board,result=result,changes=changes,
                excluded_stock=excluded,approval=approval,revision=None)


def revise(stage, files, source, decision):
    from eagle_board import inspect_pair
    from eagle_revision import update_values
    changes = decision['changes']
    new_files = update_values(*source, {ref:(c['before_ohms'],c['after_ohms']) for ref,c in changes.items()})
    folder = stage/'revised'
    folder.mkdir()
    for path, data in zip(files,new_files):
        (folder/path.name).write_bytes(data)
    readback = [(folder/path.name).read_bytes() for path in files]
    board = inspect_pair(*readback)
    expected = deepcopy(decision['board'])
    for ref, change in changes.items():
        expected['pullups'][change['line']].update(ohms=change['after_ohms'],prod_id=change['prod_id'],
                                                    deviceset=change['deviceset'])
    require(board==expected, '副本读回的位号、料号、网络或焊桥与批准的改版不一致')
    fixed = dict(decision['case'],approved_refs=[])
    spec, _ = specifications(fixed,board,{})
    verify = lines.solve(spec)
    require(verify['status']=='PASS' and verify['verified']==decision['result']['verified'],
            '改版后的电流、上升时间或裕量未通过冻结读回')
    return dict(status='PASS',readback=board,verified=verify['verified'],
                files={p.name:hashlib.sha256(b).hexdigest() for p,b in zip(files,readback)})


def main(argv):
    p = argparse.ArgumentParser(prog='boardweaver.py eagle',
                                description='从配套的 EAGLE XML 原理图和 PCB 读取单块 TMP102 板、核对预算、按摘要改副本。')
    p.add_argument('case',type=Path,help='电气预算、库存和位号授权 JSON')
    p.add_argument('output',type=Path,help='新的输出目录')
    p.add_argument('--schematic',type=Path,required=True,help='EAGLE XML .sch')
    p.add_argument('--pcb',type=Path,required=True,help='同名 EAGLE XML .brd')
    p.add_argument('--approve',help='复核 decision.json 中的方案摘要后，写入并读回改版副本')
    a = p.parse_args(argv)
    from eagle_board import inspect_pair
    from eagle_revision import available_replacements
    files = (a.schematic.resolve(), a.pcb.resolve())
    require(files[0].suffix.lower()=='.sch' and files[1].suffix.lower()=='.brd' and files[0].stem==files[1].stem,
            '请提供同名的 EAGLE .sch 和 .brd 文件')
    out = a.output.resolve()
    require(not out.exists(),'输出目录已存在，请选用新目录')
    case_bytes = a.case.read_bytes()
    case = json.loads(case_bytes)
    source = [path.read_bytes() for path in files]
    board = inspect_pair(*source)
    catalog = available_replacements(*source,[part['ref'] for part in board['pullups'].values()])
    hashes = {p.name:hashlib.sha256(b).hexdigest() for p,b in zip(files,source)}
    data = diagnose(case,board,catalog,hashes)
    if a.approve is not None:
        require(data['approval'] is not None and data['approval']==a.approve,
                '此摘要未批准当前源图、工单与方案，不能写改版')
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)/'result'
        stage.mkdir()
        if a.approve is not None:
            data['revision'] = revise(stage,files,source,data)
        require(all(p.read_bytes()==b for p,b in zip(files,source)) and a.case.read_bytes()==case_bytes,
                '运行期间工单或源工程发生变化，请重新核实')
        (stage/'decision.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
        stage.rename(out)
    status = data['result']['status']
    print(status)
    if status=='ASK':
        print(data['result']['question']['text'])
    elif status=='UNSAT':
        print('在本工单预算、授权和已核实库件内无解。受限项：',data['result']['conflict_line'])
    else:
        print('最少改动',len(data['changes']),'个位号')
        for ref, change in data['changes'].items():
            print(f"{ref} ({change['line']}) {change['before_ohms']} Ω → {change['after_ohms']} Ω，"
                  f"{change['old_prod_id']} → {change['prod_id']}")
        for line,row in data['result']['verified']['A'].items():
            print(f"{line}  {row['current_ma']:.4f} mA  {row['rise_ns']:.2f} ns  裕量 {row['margin']:.2%}")
    for ref, values in data['excluded_stock'].items():
        print(f'{ref} 无已核实的兼容库件，未采用这些库存阻值：{values}')
    if data['revision']:
        print('EAGLE 副本读回复验 PASS')
    elif data['approval']:
        print('方案摘要',data['approval'])
