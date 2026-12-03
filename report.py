"""Offline, self-contained diagnostic report."""
from html import escape


ERRORS = dict(rise='上升过慢', current='电流超限', address='地址冲突', no_pullup='缺少上拉')
CSS = """
:root{color:#152d42;background:#e9eef1;font-family:"Microsoft YaHei","PingFang SC",sans-serif}
*{box-sizing:border-box}body{margin:auto;max-width:1100px;padding:32px 16px;font-size:15px;line-height:1.65}
main{background:white;padding:28px 46px 34px;border-top:5px solid #15656b}
header,.hero,.split{display:flex;justify-content:space-between;gap:24px;align-items:center}
header{border-bottom:1px solid #ced9df;padding-bottom:14px;flex-wrap:wrap;gap:6px}
small,p,footer,.sub{color:#486278;font-size:14px}p{margin:5px 0 10px}
.hero{padding:28px 0 10px}.hero>div:first-child{max-width:535px}
h1{line-height:1.3;font-size:clamp(24px,3.5vw,36px);margin:12px 0}
h2{font-size:19px;margin:24px 0 6px}b,.num{font-variant-numeric:tabular-nums}
.flag{padding:4px 10px;border-radius:4px;background:#e5f3ee;color:#006254;font-weight:bold}
.wait{color:#865100;background:#fff2d3}.bad{color:#ae302a}.flag.bad{background:#ffede8}
.good{color:#00695e}.bus{flex:0 0 325px;text-align:center}.branch{display:flex;align-items:center;justify-content:center}
.chip{background:#165865;color:white;min-width:122px;border:1px solid #165865;border-radius:7px;padding:6px}
.chip span{display:block;color:#c5e9e4;font-size:13px}
.branches{display:grid;gap:12px}.link{position:relative;width:52px;height:2px;background:#bf8023}
.two{background:linear-gradient(to right,#bf8023 51%,transparent 51%)}
.two:after{content:'';position:absolute;inset:-35px 0 -35px 50%;border:2px solid #bf8023;border-right:0}
.bus small{display:block;margin-top:8px}
.box{background:#f2f6f8;padding:14px 18px;margin-top:12px;border-left:3px solid #30777e}
.box p:last-child{margin-bottom:0}.split{align-items:start;margin-top:12px}.split>div{flex:1}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:14px;white-space:nowrap}
td,th{padding:10px 12px;border-bottom:1px solid #dce4e9;text-align:left}
th{background:#edf3f5;color:#334e64}td b{font-weight:600}
details{margin-top:16px}summary{cursor:pointer;color:#245977;font-weight:bold;padding:5px 0}
summary:focus-visible{outline:2px solid #1f7181}footer{border-top:1px solid #ced9df;margin-top:20px;padding-top:14px}
main{overflow-wrap:anywhere}
@media(max-width:780px){body{padding:0}main{padding:20px 15px}.hero,.split{display:block}
.bus{margin-top:20px}.chip{min-width:110px}.link{width:38px}.split div+div{margin-top:10px}}
@media print{body,main{padding:0;background:white}.chip,.chip span{color:#152d42}
.hero,.split,.bus,table{break-inside:avoid}.scroll{overflow:visible}th,td{padding:6px}}
"""


def esc(x):
    return escape(str(x))


def group(state):
    return '+'.join('H'+esc(state))


def resistor(r):
    return f'{r/1000:g} kΩ' if r else '不装'


def strap(addr):
    return {72:'1–2', 73:'2–3'}[addr] + f' (0x{addr:02X})'


def changes(trace, plan):
    lines = []
    for b, r in plan['ohms'].items():
        old = trace[b]
        if old['ohms'] != r:
            refs = '、'.join(b+'.'+ref for ref in old['pullups'].values())
            lines.append(f"{refs}　{resistor(old['ohms'])} → {resistor(r)}")
        if b != 'H' and old['addr'] != plan['addr'][b]:
            lines.append(f"{b}.JP1　{strap(old['addr'])} → {strap(plan['addr'][b])}")
    return '<br>'.join(map(esc, lines)) or '维持原装配'


def table(head, rows):
    header = ''.join(f'<th>{h}</th>' for h in head)
    body = ''.join('<tr>'+''.join(f'<td>{c}</td>' for c in row)+'</tr>' for row in rows)
    return f'<div class="scroll"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def verdict(row):
    faults = '、'.join(ERRORS[e] for e in row['errors'])
    return f'<b class="bad">{faults}</b>' if faults else '<b class="good">满足约束</b>'


def render(data):
    trace, spec, r, rev = (data[k] for k in ('trace','spec','result','revision'))
    status, plan = r['status'], r['plan']
    live = data['mode'] == 'live'
    mode = '本次调用 EDA' if live else '离线回放'
    checked = rev and rev['verification']['status'] == 'PASS'
    flag, tone, title = {
        'PASS': ('原装配通过', '', '无需改动'),
        'REPAIR': ('待复验的建议', 'wait', f"最少改动 {esc(plan['cost']) if plan else ''} 个位号"),
        'ASK': ('暂缓改版', 'wait', '需要核实电容上界'),
        'UNSAT': ('无可行方案', 'bad', '当前限制下无解')
    }[status]
    if rev:
        flag, tone = ('副本复验通过' if live else '回放复验通过', '') if checked else ('复验未通过', 'bad')
    active = [b for b in 'AB' if any(b in s for s in spec['states'])]
    chips = ''.join(f'<div class="chip"><b>子板 {b}</b><span>{resistor(trace[b]["ohms"])}　'
                    f'0x{trace[b]["addr"]:02X}</span></div>' for b in active)
    html = [f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | BoardWeaver</title><style>{CSS}</style></head><body><main>
<header><b>BoardWeaver　多板 I²C 诊断</b><small>{mode}　{esc(data['version'])}</small></header>
<div class="hero"><div><span class="flag {tone}">{flag}</span><h1>{title}</h1>
<p>{esc(data['request'])}</p>枚举 {esc(r['candidate_count'])} 种方案，{esc(r['feasible_count'])} 种覆盖全部电容上界。</div>
<div class="bus"><div class="branch"><div class="chip"><b>主板 H</b>
<span>{resistor(trace['H']['ohms'])}</span></div><div class="link {'two' if len(active)==2 else ''}"></div>
<div class="branches">{chips}</div></div><small>原设计每线上拉与地址　/　接口示意</small></div></div>"""]

    if status == 'ASK':
        q = r['question']
        html.append(f'<div class="box"><b>待核实条件</b><p>{esc(q["text"])}</p><div class="split">')
        for end in ('lower','upper'):
            witness = q[end]
            cap, p = witness['caps_pf'][q['state']], witness['plan']
            label = f"最少改 {esc(p['cost'])} 个位号" if p else '无解'
            html.append(f"<div><b>{group(q['state'])} 为 {esc(cap)} pF　{label}</b>"
                        f"<p>{changes(trace,p) if p else '可选阻值和地址均无法满足要求。'}</p></div>")
        html.append(f'</div><details><summary>查看临界值与对应装配</summary>'
                    f'{group(q["state"])} 每线电容上界为 {esc(q["threshold_pf"])} pF 时，'
                    f'可采用以下装配。<p>{changes(trace,q["threshold_plan"])}</p></details></div>')
    elif status == 'UNSAT':
        core = '、'.join(group(s) for s in r['conflict_states'])
        html.append(f'<div class="box"><b>最小冲突组合　{core}</b><p>仅保留这些装配，即使取电容区间下端也无解。</p>')
        change = r.get('cap_change')
        if change:
            html.append(f"若只降低 {group(change['state'])} 每线电容，以下方案的可行上限约为 "
                        f"{change['threshold_pf']:.3f} pF。请核实新条件后重新求解。"
                        f"<p>{changes(trace,change['threshold_plan'])}</p>")
        alt = r.get('hypothetical')
        if alt and alt.get('status') == 'LIMIT':
            html.append(f"<p>放宽修改权限后有 {esc(alt['candidate_count'])} 种候选，超过搜索上限。"
                        "尚不能判断放宽后是否有解。</p>")
        elif alt:
            labels = '、'.join(k.replace('.pullups',' 板成对上拉') for k in alt['unlock'])
            html.append(f'<b class="bad">权限变更假设　未获授权，不执行</b>'
                        f'<p>保留原电容上界及库存，至少要放开 {len(alt["unlock"])} 项限制。'
                        f'例如允许改动 {esc(labels)}，可得到以下方案。</p>{changes(trace,alt["plan"])}')
        html.append('</div>')
    elif status == 'REPAIR':
        findings = '<br>'.join(group(s)+'　'+verdict(row) for s,row in r['baseline'].items())
        html.append(f'<div class="box split"><div><b>原设计在电容上界下的表现</b><br>{findings}</div>'
                    f'<div><b>{"复验方案" if checked else "建议方案"}</b><br>{changes(trace,plan)}</div></div>')
        if rev:
            html.append('<details><summary>副本变更记录</summary>'+'<br>'.join(map(esc,rev['changes']))+'</details>')

    after = rev['verification']['baseline'] if rev else r['verified'] if status=='REPAIR' else None
    comparison = ('原设计 → '+('副本读回' if rev else '建议方案')) if after else '原设计'
    html.append(f'<h2>逐项装配检查</h2><p>{comparison}。SDA、SCL 上拉对称，按每线电容上界计算。'
                f'预算 {esc(spec["budget_ma"])} mA，上升时间限值 {esc(spec["rise_ns"])} ns。</p>')
    rows = []
    for s, row in r['baseline'].items():
        records = [row,after[s]] if after else [row]
        cells = [group(s),esc(row['cap_pf'])]
        for field in ('req_ohms','current_ma','rise_ns'):
            cells.append(' → '.join('—' if x[field] is None else f'{x[field]:.2f}' for x in records))
        rows.append(cells+[' → '.join(map(verdict,records))])
    html.append(table(['装配','电容 pF','并联阻值 Ω','电流 mA','上升时间 ns','结果'], rows))
    if plan and (not rev or checked):
        slack = min(v['margin'] for v in (after or r['baseline']).values())
        html.append(f'<p>最差相对余量 {slack:.2%}。改动位号数相同时，优先选择最差余量最大的方案。</p>')
    html.append('<details><summary>查看主板插座到传感器的逐脚线序</summary>')
    rows = [[b,esc(role),esc(path)] for b in active for role,path in trace[b]['paths'].items()]
    html.append(table(['子板','信号','引脚与网络'], rows)+'</details>')
    html.append(f'<footer><b>参数依据</b>　{esc(data["source"])}<br>电源上限 {esc(spec["vmax"])} V，'
                f'电阻公差 ±{spec["tolerance"]:.2%}。仅分析同域、无缓冲总线。表中为计算值，未验证实物通信。</footer>'
                '</main></body></html>')
    return ''.join(html)
