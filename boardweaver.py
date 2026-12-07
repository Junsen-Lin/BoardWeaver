"""Agent tools for evidence capture, replay, constrained repair and read-back."""
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import eda
import lines
from eda import require
import model
import report
from relaxation import explain, constraints
import solver
from topology import STRAPS, trace, specification, inspect_wires


def load(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.write_bytes(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode())


def hashes(folder):
    files, _ = eda._project(folder.resolve())
    return {k: hashlib.sha256(p.read_bytes()).hexdigest() for k,p in files.items()}


def read_boards(boards, output, replay=None):
    reports = {}
    for b in 'HAB':
        folder = boards/b
        r = load(replay/b/'report.json') if replay else eda.export(folder,output/b)
        require(r['sha256']==hashes(folder), '源文件与检查记录不符 / '+b)
        reports[b] = r
    require(len({r['version'] for r in reports.values()})==1, '编辑器版本不一致')
    return reports


def solve(spec):
    return lines.solve(spec) if 'lines' in spec else solver.solve(spec)


def scope_review(task, facts, reports):
    """Try each omitted assembly, without inferring wires or granting new permissions."""
    scope = {}
    for s in ('A','B','AB'):
        if s in task['states']:
            continue
        expanded = dict(task,states=task['states']+[s])
        try:
            m = trace(reports,facts,expanded['states'])
            r = solve(specification(m,expanded,facts))
        except (KeyError,ValueError) as exc:
            scope[s] = '无法评估新增装配，未对其出具结论 / '+str(exc)
            continue
        row = r['baseline'][s]
        faults = {e for x in ([row] if 'errors' in row else row.values()) for e in x['errors']}
        issues = '、'.join(dict(address='地址冲突',current='电流不达标',rise='上升时间不达标',
                               no_pullup='缺少上拉')[e] for e in sorted(faults))
        consequence = (f"最少改动 {r['plan']['cost']} 个位号" if r['plan'] else
                       '无可行方案' if r['status']=='UNSAT' else '还需核实电容')
        scope[s] = f"若还要支持 {s}，原装配按上界检查{issues or '通过'}。合并要求后{consequence}。"
    return scope


def diagnose(case, record, reports, replay):
    require(set(case)=={'request','approved','facts'}, '案例须有 request、approved、facts')
    require(case['request']==record['request'], '模型回复和用户原文不匹配')
    task = model.validate(case['request'],json.loads(record['raw']))
    require(task==model.canonical(case['approved']), '模型提取与用户确认的权限或装配要求不符')
    facts = case['facts']
    data = dict(request=case['request'],source=facts['source'],mode='replay' if replay else 'live',
                revision=None,version=reports['H']['version'],approval=None)
    wiring = inspect_wires(reports,facts,task['states'])
    if wiring:
        data['wiring'] = wiring
        if wiring['status']!='CONFIRMED':
            result = dict(status=wiring['status'], plan=None,
                          question=wiring if wiring['status']=='ASK_WIRE' else None)
            return dict(data,trace=None,spec=None,result=result)
        facts = dict(facts,wires=wiring['wires'])
    mapped = trace(reports,facts,task['states'])
    spec = specification(mapped,task,facts)
    result = solve(spec)
    if len(task['states'])<3:
        data['scope'] = scope_review(task,facts,reports)
    if result['status']=='UNSAT' and 'lines' in spec:
        result.update(lines.explain(spec,task,mapped,facts['stock']))
    elif result['status']=='UNSAT':
        result['hypothetical'] = explain(spec, facts['stock'], mapped)
        result['constraints'] = constraints(spec, task, result['hypothetical'])
    # A reviewed plan cannot be applied to different files, assembly facts or user constraints.
    signature = [case,task,{b:r['sha256'] for b,r in reports.items()},result['plan']]
    digest = hashlib.sha256(json.dumps(signature,sort_keys=True,allow_nan=False).encode()).hexdigest()
    return dict(data,trace=mapped,spec=spec,result=result,
                approval=digest if result['status']=='REPAIR' else None)


def revise(boards, staged, data, case, before):
    require(data['result']['status']=='REPAIR' and data['approval'], '无可执行的改版')
    facts = deepcopy(case['facts'])
    if data.get('wiring'):
        require(data['wiring']['status']=='CONFIRMED', '线序未确认')
        facts['wires'] = deepcopy(data['wiring']['wires'])
    plan = data['result']['plan']
    changes = []
    expected = {b:deepcopy(r['parts']) for b,r in before.items()}
    for b in 'HAB':
        target = staged/'boards'/b
        shutil.copytree(boards/b,target)
        require(hashes(target)==before[b]['sha256'], b+' 原工程已发生变化')
        if b=='H':
            continue
        old = data['trace'][b]
        new = plan['ohms'][b]
        split = 'refs' in case['approved']
        patches = {}
        for role,ref in old['pullups'].items():
            key = b+'.'+ref if split else b
            initial = old['ohms'][role] if split else old['ohms']
            value = new[role] if split else new
            if value==initial:
                continue
            require(key in case['approved']['refs' if split else 'resistors'], '不可修改 '+key)
            if value:
                patches[ref] = value
                expected[b][ref]['value'] = str(value)
                if key in facts['dnp']:
                    facts['dnp'].remove(key)
            elif key not in facts['dnp']:
                facts['dnp'].append(key)
            changes.append(f"{b}.{ref}  {initial or 'DNP'} → {value or 'DNP'}")
        if patches:
            eda.patch(target,patches)
        if plan['addr'][b]!=old['addr']:
            require(b in case['approved']['jumpers'], '跳帽已锁定 / '+b)
            strap = next(k for k,v in STRAPS.items() if v==plan['addr'][b])
            facts['straps'][b]=strap
            changes.append(f"{b}.{old.get('jumper','JP1')}  {old['strap']} → {strap}  (0x{plan['addr'][b]:02X})")
    require(len(changes)==plan['cost'], '实际改动数不符')
    save(staged/'assembly.json',facts)
    after = read_boards(staged/'boards',staged/'after')
    for b in 'HAB':
        require(after[b]['version']==before[b]['version'], b+' 复验版本不符')
        require(expected[b]==after[b]['parts'], b+' 读回属性或网络超出批准范围')
        if expected[b]==before[b]['parts']:
            require(after[b]['sha256']==before[b]['sha256'], b+' 冻结文件被修改')
        require(hashes(boards/b)==before[b]['sha256'], b+' 源工程发生变化')
    restored = load(staged/'assembly.json')
    require(restored==facts, '装配条件或目标与批准的方案不符')
    frozen = dict(states=case['approved']['states'],resistors=[],jumpers=[])
    if 'refs' in case['approved']:
        frozen['refs'] = []
    mapped = trace(after,restored,frozen['states'])
    verification = solve(specification(mapped,frozen,restored))
    require(verification['status']=='PASS' and
            all(verification['plan'][k]==plan[k] for k in ('ohms','addr')), '改版回读不吻合')
    return dict(changes=changes,verification=verification)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('case',type=Path)
    p.add_argument('record',type=Path,help='model.py 的输出')
    p.add_argument('output',type=Path,help='新建目录')
    p.add_argument('--boards',type=Path,default=Path('examples/boards'))
    p.add_argument('--replay',type=Path,help='离线回放已导出的证据，不能写改版')
    p.add_argument('--approve',help='复核过的方案 SHA-256，新鲜导出后才可改副本')
    a=p.parse_args()
    require(not (a.approve and a.replay),'回放不能写改版')
    out,boards=a.output.absolute().resolve(),a.boards.resolve()
    require(not out.exists() and boards not in out.parents,'输出须为源工程外的新目录')
    case,record=load(a.case),load(a.record)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/'output'
        stage.mkdir()
        before=read_boards(boards,stage/'before',a.replay)
        data=diagnose(case,record,before,a.replay is not None)
        if a.approve:
            require(a.approve==data['approval'],'未授权此方案，或无可执行的改版')
            data['revision']=revise(boards,stage,data,case,before)
        save(stage/'case.json',case)
        save(stage/'model.json',record)
        save(stage/'decision.json',data)
        (stage/'report.html').write_bytes(report.render(data).encode())
        stage.rename(out)
    status=data['result']['status']
    if status in ('ASK_WIRE','BLOCKED'):
        print(status,data['wiring']['text'])
    elif status=='UNSAT':
        print(status,data['result']['constraints']['text'])
    else:
        print(status,data['result']['question']['text'] if status=='ASK' else data['result']['plan'])
    if a.approve:
        print('复验 PASS')
    elif data['approval']:
        print('方案摘要',data['approval'])


if __name__=='__main__':
    try:
        main()
    except (ValueError,KeyError,RuntimeError,OSError) as exc:
        raise SystemExit('拒绝出具结论 / '+str(exc))
