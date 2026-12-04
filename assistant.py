"""Interactive Codex session. Engineering checks are delegated to the same CLI as batch runs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import clarify
import model
from boardweaver import load, save


def talk(case, boards, out, provider_model, replay):
    out.mkdir(parents=True,exist_ok=False)
    print('工程假设（请核实每线负载、线束、装配与库存）')
    print(json.dumps(case['facts'],ensure_ascii=False))
    print('电流和上升时间的最低相对裕量（0.05 表示 5%）',case['facts'].get('min_margin',0))
    if case['facts'].get('bijective') is True:
        print('请确认两条线束均已核实无开路、无短路，四芯一一对应。')
    print('初始需求 / '+case['request'])
    print('需求和后续追问回答将发送到 Codex。请勿输入私人信息。')
    if input('确认工程假设、目标裕量并使用模型？输入 yes 继续。\n')!='yes':
        return
    request=input('输入新需求，或按回车使用上面的需求。\n') or case['request']
    instructions = model.INSTRUCTION + (
        "不同使用场景只要求分别支持其静态接法，取并集。明确排除的接法不用列入 states。"
        "若用户提出带电插拔、切换时序、按场景改变元件或跳帽等动态要求，必须标为 unresolved。\n")
    rec=model.extract(request,provider_model,instructions)
    save(out/'model.json',rec)
    print(rec['raw'])
    task=model.validate(request,json.loads(rec['raw']))
    print('核对 states（要支持的接法）、resistors（允许换上拉）、jumpers（允许移动跳帽）。')
    if input('提取准确且完整？输入 yes 继续，其他输入停止。\n')!='yes':
        return
    case=dict(facts=case['facts'],request=request,approved=task)
    for i in range(10):  # Up to six wire checks and three capacitance bounds, then a decision.
        c=out/('input'+str(i)+'.json')
        save(c,case)
        cmd=[sys.executable,'-X','utf8',str(Path(__file__).with_name('boardweaver.py')),
             str(c),str(out/'model.json'),'--boards',str(boards)]
        run=out/('step'+str(i))
        opts=['--replay',str(replay)] if replay else []
        subprocess.run(cmd+[str(run)]+opts,check=True)
        d=load(run/'decision.json')
        result=d['result']
        print('报告 / '+str(run/'report.html'))
        if result['status'] in ('ASK','ASK_WIRE'):
            q=result['question']
            wire=result['status']=='ASK_WIRE'
            if wire:
                jack='J1' if q['board']=='A' else 'J2'
                hint=f"给出依据和已核实的连接，格式为 H.{jack}.{q['pin']} 接到 {q['board']}.J1.脚号"
            else:
                hint='补充有依据的每线总电容上界'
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
                   if wire else '核对依据和单位，输入该上界的 pF 数值确认')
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
