"""Interactive Codex session. Engineering checks are delegated to the same CLI as batch runs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import clarify
import model
from boardweaver import load, save, read_boards, scope_review
from topology import per_line, wire_connectors


def confirm_task(case, request, task, boards, out, replay):
    omitted = set(model.FIELDS['states'])-set(task['states'])
    for s in model.FIELDS['states']:
        print(('排除' if s in omitted else '纳入'), 'H+'+'+'.join(s))
    if omitted:
        reports = read_boards(boards,out/'review',replay)
        scope = scope_review(task,case['facts'],reports)
        save(out/'scope.json',scope)
        for s,text in scope.items():
            print(s,text)
    if request==case['request'] and 'approved' in case:
        if task!=model.canonical(case['approved']):
            raise ValueError('提取与独立核对的装配或权限不符，请先核实任务')
    else:
        # Independent entry prevents a blanket yes from approving a mistranscribed instruction.
        for field in ('states','refs' if 'refs' in task else 'resistors','jumpers'):
            answer=input(f'按原需求填写 {field}，用空格分隔，无权限填 -。\n')
            if sorted(answer.split())!=sorted(task[field] or ['-']):
                raise ValueError('独立核对与提取不一致 / '+field)
    for s in sorted(omitted):
        if input(f'确认不需支持 {s} 时输入 排除 {s}，其他输入停止。\n')!='排除 '+s:
            return False
    return input('提取准确且完整？输入 yes 继续，其他输入停止。\n')=='yes'


def talk(case, boards, out, provider_model, replay):
    out.mkdir(parents=True,exist_ok=False)
    print('工程假设（请核实每线负载、线束、装配与库存）')
    print(json.dumps(case['facts'],ensure_ascii=False))
    print('电流和上升时间的最低相对裕量（0.05 表示 5%）',case['facts'].get('min_margin',0))
    if case['facts'].get('bijective') is True:
        print('请确认参与装配的线束均已核实无开路、无短路，四芯一一对应。')
    print('初始需求 / '+case['request'])
    print('需求和后续追问回答将发送到 Codex。请勿输入私人信息。')
    if input('确认工程假设、目标裕量并使用模型？输入 yes 继续。\n')!='yes':
        return
    request=input('输入新需求，或按回车使用上面的需求。\n') or case['request']
    instructions = model.INSTRUCTION + (
        "不同使用场景只要求分别支持其静态接法，取并集。明确排除的接法不用列入 states。"
        "若用户提出带电插拔、切换时序、按场景改变元件或跳帽等动态要求，必须标为 unresolved。\n")
    rec=(model.extract(request,provider_model,model.LINE_INSTRUCTION,model.line_schema)
         if per_line(case['facts']) else model.extract(request,provider_model,instructions))
    save(out/'model.json',rec)
    print(rec['raw'])
    task=model.validate(request,json.loads(rec['raw']))
    print('核对 states（接法）、resistors（成对换）、refs（逐位号换）、jumpers（移动跳帽）。')
    if not confirm_task(case,request,task,boards,out,replay):
        return
    case=dict(facts=case['facts'],request=request,approved=task)
    snapshot = replay or (out/'review' if len(task['states'])<3 else None)
    for i in range(13):  # Six wire checks, six individual line bounds, then a decision.
        c=out/('input'+str(i)+'.json')
        save(c,case)
        cmd=[sys.executable,'-X','utf8',str(Path(__file__).with_name('boardweaver.py')),
             str(c),str(out/'model.json'),'--boards',str(boards)]
        run=out/('step'+str(i))
        # Each replay checks the source hashes. Approval always starts a fresh export.
        opts=['--replay',str(snapshot)] if snapshot else []
        subprocess.run(cmd+[str(run)]+opts,check=True)
        if snapshot is None:
            snapshot = run/'before'
        d=load(run/'decision.json')
        result=d['result']
        print('报告 / '+str(run/'report.html'))
        if result['status'] in ('ASK','ASK_WIRE'):
            q=result['question']
            wire=result['status']=='ASK_WIRE'
            if wire:
                host, child = wire_connectors(case['facts'],q['board'])
                hint=f"给出依据和已核实的连接，格式为 H.{host}.{q['pin']} 接到 {q['board']}.{child}.脚号"
            else:
                subject=q['state']+' 装配时 '+q.get('line','每线')
                hint=f'请按“根据预算表编号，{subject}总电容上界为 数值 pF”填写实际依据及上界'
            answer=input(hint+'，或按回车保留未决结论。\n')
            if not answer:
                return
            prompt,shape=clarify.protocol(result)
            reply=model.extract(answer,provider_model,prompt,shape)
            save(run/'reply.json',reply)
            print(reply['raw'])
            if json.loads(reply['raw'])['unresolved']:
                return
            check=('核对依据和实际连接，依次输入子板名、主板脚号、子板脚号（空格分隔）'
                   if wire else f'确认依据覆盖 {subject} 的总电容上界，输入 pF 数值确认')
            confirmed=input(check+'，或按回车停止。\n')
            if not confirmed:
                return
            update=clarify.update_wire if wire else clarify.update
            case=update(case,q,reply,confirmed)
            continue
        if result['status']=='REPAIR' and not replay:
            code=input('请查看报告。仅在同意按此方案改副本时输入完整方案摘要，回车退出。\n')
            if code:
                subprocess.run(cmd+[str(out/'revision'),'--approve',code],check=True)
        return


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('case',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--model',required=True)
    p.add_argument('--boards',type=Path,default=Path('examples/boards'))
    p.add_argument('--replay',type=Path,help='使用已存网表；仍调用模型，不能修改工程')
    args=p.parse_args()
    if args.boards.resolve() in args.output.absolute().resolve().parents:
        p.error('输出须在原工程外')
    try:
        talk(load(args.case),args.boards,args.output,args.model,args.replay)
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit('对话停止 / '+str(exc))
