"""Offline consistency check of the bundled evidence. No editor or model calls."""
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import boardweaver as bw
import clarify
import eda
from eda import require

EX = ROOT/'examples'
EV = ROOT/'evidence'
BOARDS = EX/'boards'


def exports(boards, evidence):
    reports = bw.read_boards(boards, None, replay=evidence)
    for b, report in reports.items():
        folder = evidence/b
        streams, source = eda._sources(*eda._project(boards/b))
        require(report['version'] and report['session_closed'] is True, b+' 版本或会话异常')
        for key in ('esch2','epcb2','ecfg','combined'):
            fmt = report['format'][key]
            require(fmt['error'] == fmt['warning'] == 0, b+' 格式检查异常')
        for kind in ('sch','pcb'):
            data = dict(net=(folder/(kind+'.net')).read_text('utf-8'),
                        parts=bw.load(folder/(kind+'.json')), drc=report['drc'][kind])
            require(eda._check(kind,data,source) == report['parts'], b+' 导出与报告不一致')
            require((folder/(kind+'.png')).read_bytes().startswith(b'\x89PNG\r\n\x1a\n'),
                    b+' 预览缺失')
        # Independently check the saved editor results against native footprint and pad records.
        titles = {uid: item['title'] for (typ,uid), kind,_,_,item in eda._records(streams[0][1])
                  if typ=='FOOTPRINT' and kind=='META'}
        refs, pads = {}, {}
        for _, kind, rid, _, item in eda._records(streams[1][1]):
            if kind=='ATTR' and item['key']=='Designator':
                refs[item['parentId']] = item['value']
            if kind=='PAD_NET':
                _, comp, pin, _ = json.loads(rid)
                group = pads.setdefault(comp,{})
                require(pin not in group, b+' 焊盘号重复')
                group[pin] = item['padNet']
        require(pads.keys()==refs.keys(), b+' 焊盘与器件集合不符')
        for comp, ref in refs.items():
            p = report['parts'][ref]
            require(p['pins']==pads[comp] and p['footprint']==titles[source[ref]['footprint_id']],
                    b+'.'+ref+' 原生封装或焊盘网络不一致')
    return reports


def revision(name, case, record, boards=BOARDS):
    folder = EV/name
    require(bw.load(folder/'case.json')==case and bw.load(folder/'model.json')==record,
            name+' 输入记录不一致')
    before = exports(boards,folder/'before')
    after = exports(folder/'boards',folder/'after')
    decision = bw.load(folder/'decision.json')
    data = bw.diagnose(case,record,before,replay=True)
    require(data==dict(decision,mode='replay',revision=None) and decision['mode']=='live'
            and data['approval'], name+' 决策或授权摘要不一致')
    require(before['H']['sha256']==after['H']['sha256'], '冻结主板被修改')

    # Replay read-back only for byte-identical regenerated copies in a disposable directory.
    def saved_readback(copies, output):
        for b in 'HAB':
            require(bw.hashes(copies/b)==after[b]['sha256'], name+' 改版文件不符 / '+b)
        return after

    with tempfile.TemporaryDirectory() as tmp, patch.object(bw,'read_boards',saved_readback):
        result = bw.revise(boards,Path(tmp),data,case,before)
        require(bw.load(Path(tmp)/'assembly.json')==bw.load(folder/'assembly.json'),
                name+' 装配记录不一致')
    require(result==decision['revision'] and result['verification']['status']=='PASS',
            name+' 改版复算未通过')
    print(name, 'read-back PASS / H unchanged /',len(result['changes']),'changes')
    return before


def inputs(name):
    key = 'unknown' if name=='resolved' else name
    return bw.load(EX/'cases'/(name+'.json')), bw.load(EV/'model'/(key+'.json'))


def targets():
    saved = bw.load(EV/'targets/native.json')
    for stage in ('before','after'):
        for b in 'HAB':
            old = bw.load(EV/'combined'/stage/b/'report.json')
            new = saved[stage][b]
            require(new['version']==saved['decision']['version'] and new['session_closed'] is True
                    and all(old[k]==new[k] for k in ('sha256','parts','drc'))
                    and all(v['error']==v['warning']==0 for v in new['format'].values()),
                    '目标裕量案例原生记录不符')
    before = saved['before']
    case = bw.load(EX/'targets/wires.json')
    rec = inputs('combined')[1]
    d = bw.diagnose(case,rec,before,True)
    require(d['result']['status']=='ASK_WIRE' and not d['approval'],'未确认脚号已放行')
    for key in ('uncertain','wire'):
        reply = bw.load(EV/'targets'/(key+'.json'))
        require(reply['request']==(EX/'targets'/(key+'.txt')).read_text('utf-8').strip()
                and reply['instructions']==clarify.protocol(d['result'])[0],'线束问答不匹配')
        if key=='uncertain':
            require(json.loads(reply['raw'])['unresolved'],'模型接受了预期接法')
        else:
            clarify.update_wire(case,d['result']['question'],reply,'A 3 3')
    data = bw.diagnose(case,rec,before,True)
    require(saved['decision']['mode']=='live' and
            data==dict(saved['decision'],mode='replay',revision=None),'目标改版决策不符')
    def readback(copies, output):
        for b in 'HAB':
            require(bw.hashes(copies/b)==saved['after'][b]['sha256'],'目标改版文件不符')
        return saved['after']
    with tempfile.TemporaryDirectory() as tmp, patch.object(bw,'read_boards',readback):
        result = bw.revise(BOARDS,Path(tmp),data,case,before)
        require(result==saved['decision']['revision'] and
                bw.load(Path(tmp)/'assembly.json')==saved['assembly'],'目标改版回读不符')
    d = bw.diagnose(bw.load(EX/'targets/margin.json'),inputs('unknown')[1],before,True)
    require(not d['approval'] and d['result']['constraints']['cause']=='ELECTRICAL',
            '未识别电流与上升时间约束冲突')
    print('5% target / 260 pF ASK_WIRE → REPAIR → PASS / 290 pF UNSAT')


def line_cases():
    root = EV/'lines'
    for name,boards,refs,count in [('cross',BOARDS,['A.R2','B.R1'],16),
                                  ('challenge',EX/'lines/boards',['A.R31','B.R31'],9)]:
        case = bw.load(EX/'lines'/(name+'.json'))
        rec = bw.load(root/name/'model.json')
        before = revision('lines/'+name,case,rec,boards)
        d = bw.load(root/name/'decision.json')
        result = d['result']
        require(result['candidate_count']==count and result['feasible_count']==1 and
                [c.split()[0] for c in d['revision']['changes']]==refs,'逐线方案不符')
        for b,signal in zip('AB',('SCL','SDA')):
            require(result['plan']['ohms'][b][signal]==22000,'改错信号线')
        require(min(row['margin'] for pair in result['verified'].values()
                    for row in pair.values())>=.05,'未达到目标裕量')
    # The second design uses a backwards connector. Straight wiring must fail.
    case['facts']['wires']['B']=[1,2,3,4]
    try:
        bw.diagnose(case,rec,before,True)
    except ValueError as exc:
        require('线序冲突' in str(exc),'反向插座案例错误类型不符')
    else:
        raise ValueError('反向插座直通时未拒绝')
    c=bw.load(EX/'lines/question.json')
    d=bw.diagnose(c,rec,before,True)
    r=d['result']
    require(r['status']=='ASK' and not d['approval'],'未取得上界就改版')
    reply=bw.load(root/'cap-reply.json')
    require(reply['instructions']==clarify.protocol(r)[0] and
            reply['request']==(EX/'lines/answer.txt').read_text('utf-8').strip(),'逐线回答不符')
    clarify.update(c,r['question'],reply,'260')
    require(c['facts']['cap_pf']['AB']==dict(SDA=[260,260],SCL=[250,250])
            and bw.diagnose(c,rec,before,True)['result']['plan']==result['plan'],'更新范围不符')
    print('Reversed socket + straight cable REJECT / AB.SDA 260 pF REPAIR')


def main():
    before = revision('combined',*inputs('combined'))
    states = dict(single='PASS',combined='REPAIR',unknown='ASK',resolved='REPAIR',
                  infeasible='UNSAT',locked='UNSAT',reversed='REJECT')
    require(set(states)=={p.stem for p in (EX/'cases').glob('*.json')}, '案例集合不符')
    results = {}
    for name, expected in states.items():
        try:
            data = bw.diagnose(*inputs(name),reports=before,replay=True)
        except ValueError as e:
            if name!='reversed' or '线序冲突' not in str(e):
                raise
        else:
            results[name] = data['result']
            require(data['result']['status']==expected and bool(data['approval'])==(expected=='REPAIR'),
                    name+' 决策不符')
        print(name,expected)
    require(results['locked']['hypothetical']['unlock']==['B.JP1'], '锁定反事实不符')
    question = results['unknown']['question']
    for key, filename in [('incomplete','incomplete.txt'),('reply','answer.txt')]:
        case, record = inputs('unknown')
        reply = bw.load(EV/key/'reply.json')
        require(reply['request']==(EX/filename).read_text('utf-8').strip() and
                reply['instructions']==clarify.PROMPT+question['text']+'\n用户回答\n',
                key+' 问答原文不一致')
        if key=='incomplete':
            require(json.loads(reply['raw'])['unresolved'], '单次测量被当作上界')
            try:
                clarify.update(case,question,reply,'180')
            except ValueError:
                print('incomplete REJECT')
                continue
            raise ValueError('未拒绝不完整回答')
        updated = clarify.update(case,question,reply,'290')
        require(updated==bw.load(EV/key/'case.json') and
                bw.diagnose(updated,record,before,True)['result']==results['resolved'], '追问结果不符')
        print('reply 290 pF')
        revision('resolved',updated,record)
    targets()
    line_cases()
    print('Offline checks passed. No fresh editor or model runs.')


if __name__=='__main__':
    main()
