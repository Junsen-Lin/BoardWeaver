"""准备 BoardWeaver 逐线工单，用已有 EDA 读回记录做只读检查。"""
import argparse
import json
from math import isfinite
from pathlib import Path
import sys

import boardweaver as bw
from topology import LINES, STRAPS, board_roles


GUIDE = """填写说明（JSON）
  request           保留用户原话，明确装配和可改位号。模型记录的 request 必须逐字相同。
  approved.states   装配列表，可选 A、B、AB（两板同时接入）。至少选择一种。
  approved.refs     人工确认可换的子板上拉，如 ["A.R31"]。主板冻结。逐线模式将 resistors 填 []。
  approved.jumpers  可动跳帽的子板名列表。确认无授权时填 []。
  facts.roles       按图填写实际位号。H 的 controller、port_a、port_b 分别是主控接口和通往 A、B 的插座。
                    A/B 的 sensor、jumper、decoupling、connector、alert_pullup 分别是传感器、地址跳帽、
                    去耦电容、总线插座、ALERT 上拉。SDA/SCL 上拉由 EDA 网络识别。
  facts.wires       每块子板一组四项，依次为主板插座 1、2、3、4 针所接的子板针号（1 至 4）。
                    未知针号填 null。bijective 仅在确认逐针一一对应、无短路断路后填 true。
  facts.straps      两块子板当前跳帽位置，字符串 "12" 或 "23"。dnp 是当前未装的上拉位号列表。
  facts.vmax        最高总线电压 V（1.4 至 3.6）。budget_ma 是单线灌电流上限 mA（大于 0、至多 3）。
  facts.rise_ns     上升时间上限 ns（大于 0、至多 300）。tolerance 为电阻相对误差，小数。
  facts.min_margin  所需最低裕量，小数（如 0.05 表示 5%，无额外要求填 0）。两项比例均须在 [0,1)。
  facts.stock       可备料阻值列表，单位为整数 Ω。0 表示可不装。没有备料时填 []。
  facts.cap_pf      各目标装配的 SDA、SCL 总电容上界区间 [下端,上端]（pF），定值两端相同。
                    可删除未要求装配的电容行。所有参数、线序和跳帽的测量或规格依据记入 facts.source。
  已确认没有权限或未装件时用空列表 []。请将空值补为有依据的值，保留未知针号以触发线束核实。
"""


def template(request=None):
    sensor = dict.fromkeys(('sensor', 'jumper', 'decoupling', 'connector', 'alert_pullup'))
    return dict(request=request, approved=dict.fromkeys(('states', 'refs', 'resistors', 'jumpers')),
                facts=dict(vmax=None, tolerance=None, budget_ma=None, rise_ns=None, min_margin=None,
                           stock=None, cap_pf={s:{line:[None, None] for line in ('SDA', 'SCL')}
                                               for s in ('A', 'B', 'AB')},
                           wires={b:[None]*4 for b in 'AB'}, bijective=None, straps=dict.fromkeys('AB'),
                           dnp=None, source=None, roles=dict(H=dict.fromkeys(('controller', 'port_a', 'port_b')),
                                                              A=sensor.copy(), B=sensor.copy())))


def check_fields(case):
    """Give actionable field paths before diagnosis, including for unanswered templates."""
    problems = []

    def required(obj, path, names):
        if not isinstance(obj, dict):
            problems.append(path+' 需要 JSON 对象')
            return {}
        problems.extend(path+'.'+key+' 缺失' for key in names if key not in obj)
        return obj

    def blanks(value, path):
        if isinstance(value, dict):
            for key, item in value.items():
                blanks(item, path+'.'+key)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                blanks(item, f'{path}[{i}]')
        elif value is None or (isinstance(value, str) and not value.strip()):
            problems.append(path+' 待填写')
        elif isinstance(value, float) and not isfinite(value):
            problems.append(path+' 须为有限数值')

    required(case, 'case', ('request', 'approved', 'facts'))
    if not isinstance(case, dict):
        raise ValueError(problems[0])
    if not isinstance(case.get('request'), str) or not (case.get('request') or '').strip():
        problems.append('request 须填写用户原文')
    approved = required(case.get('approved'), 'approved', ('states', 'resistors', 'jumpers'))
    for key, value in approved.items():
        if not isinstance(value, list):
            problems.append('approved.'+key+' 须填写人工确认的列表')
        else:
            blanks(value, 'approved.'+key)
    facts = required(case.get('facts'), 'facts',
                     ('vmax', 'tolerance', 'budget_ma', 'rise_ns', 'stock', 'cap_pf', 'wires', 'straps', 'dnp', 'source'))
    if facts.get('bijective') is not None and type(facts['bijective']) is not bool:
        problems.append('facts.bijective 须为整单的 JSON 布尔值 true 或 false；请核对两条线束的记录')
    for key, value in facts.items():
        if key != 'wires':
            blanks(value, 'facts.'+key)
    for key, valid in [('vmax', lambda n: 1.4 <= n <= 3.6), ('budget_ma', lambda n: 0 < n <= 3),
                       ('rise_ns', lambda n: 0 < n <= 300), ('tolerance', lambda n: 0 <= n < 1),
                       ('min_margin', lambda n: 0 <= n < 1)]:
        value = facts.get(key)
        if value is not None and (type(value) not in (int, float) or not valid(value)):
            problems.append('facts.'+key+' 取值超出填写说明中的数值范围')
    caps = facts.get('cap_pf')
    if not isinstance(caps, dict):
        problems.append('facts.cap_pf 须按目标装配填写 JSON 对象')
    else:
        split = 'refs' in approved or any(isinstance(row, dict) for row in caps.values())
        states = approved.get('states')
        if isinstance(states, list):
            for state in ('A', 'B', 'AB'):
                if state not in states:
                    continue
                row = caps.get(state)
                if split:
                    for line in LINES:
                        if not isinstance(row, dict) or line not in row:
                            problems.append(f'facts.cap_pf.{state}.{line} 缺失')
                elif row is None:
                    problems.append(f'facts.cap_pf.{state} 缺失')
        for state, row in caps.items():
            intervals = row.items() if isinstance(row, dict) else [('', row)]
            for line, interval in intervals:
                if (not isinstance(interval, list) or len(interval) != 2
                        or not all(type(n) in (int, float) and n > 0 for n in interval)
                        or interval[0] > interval[1]):
                    path = '.'.join(filter(None, ('facts.cap_pf', state, line)))
                    problems.append(path+' 须为正数区间 [下端,上端]，单位 pF')
    if isinstance(facts.get('straps'), dict):
        for b in 'AB':
            if facts['straps'].get(b) not in tuple(STRAPS):
                problems.append('facts.straps.'+b+' 应为 "12" 或 "23"')
    wires = facts.get('wires')
    if not isinstance(wires, dict):
        problems.append('facts.wires 须按子板填写四个针位')
    else:
        for b, wire in wires.items():
            if not isinstance(wire, list) or len(wire) != 4:
                problems.append('facts.wires.'+b+' 须有四个针位')
            elif any(i is not None and (type(i) is not int or not 1 <= i <= 4) for i in wire):
                problems.append('facts.wires.'+b+' 的每项须为 1 至 4 的整数或 null')
    if problems:
        raise ValueError('\n'.join(dict.fromkeys(problems)))
    try:
        board_roles(facts)
    except ValueError as exc:
        raise ValueError('facts.roles / '+str(exc)) from None


def check(args):
    case = bw.load(args.case)
    check_fields(case)
    record = bw.load(args.record)
    if not isinstance(record, dict) or record.get('request') != case['request']:
        raise ValueError('request 与 --record 的用户原文须逐字一致')
    if not isinstance(record.get('raw'), str):
        raise ValueError('--record 缺少模型原始回复 raw')
    reports = bw.read_boards(args.boards, None, replay=args.replay)
    data = bw.diagnose(case, record, reports, replay=True)
    result = data['result']
    status = result['status']
    print('只读检查结果', status)
    if result.get('question'):
        print(result['question']['text'])
    elif status == 'BLOCKED':
        print('facts.wires / facts.bijective /', data['wiring']['text'])
    elif status == 'REPAIR':
        print(f"需改动 {result['plan']['cost']} 个位号。请用 boardweaver.py 生成报告并复核方案。")
    elif status == 'PASS':
        print('要求的装配均通过约束检查，可用 boardweaver.py 生成报告。')
    else:
        print('当前约束和权限下无可行方案。请用 boardweaver.py 生成报告，核查冲突与约束。')
    return 2 if status == 'BLOCKED' else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init', help='新建待填工单', epilog=GUIDE,
                               formatter_class=argparse.RawDescriptionHelpFormatter)
    init.add_argument('case', type=Path)
    init.add_argument('--request-record', type=Path, help='只复制已有模型记录中的用户原文')
    verify = commands.add_parser('check', help='核验工单、原文授权、工程和导出记录')
    verify.add_argument('case', type=Path)
    verify.add_argument('--record', type=Path, required=True, help='同一段用户原文的模型记录')
    verify.add_argument('--boards', type=Path, required=True, help='包含 H、A、B 的工程目录')
    verify.add_argument('--replay', type=Path, required=True, help='包含 H、A、B 读回报告的 before 目录')
    args = parser.parse_args(argv)
    try:
        if args.command == 'check':
            return check(args)
        request = None
        if args.request_record:
            record = bw.load(args.request_record)
            if not isinstance(record, dict) or not isinstance(record.get('request'), str) or not record['request'].strip():
                raise ValueError('--request-record 缺少非空的 request')
            request = record['request']
        with args.case.open('x', encoding='utf-8', newline='\n') as f:
            json.dump(template(request), f, indent=2, ensure_ascii=False)
            f.write('\n')
        print('已创建', args.case, '。填写方法见 python intake.py init --help')
        return 0
    except FileExistsError:
        print(f'目标已存在，请另选新文件名 / {args.case}', file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f'检查未通过 / {exc}\n请核对输入文件和字段。填写方法见 python intake.py init --help', file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main())
