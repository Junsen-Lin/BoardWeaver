# 把自己的工程交给 BoardWeaver

适用对象是一块主板 H 和两块 TMP102 子板 A、B，通过四针线束连接的单电压域 I²C 总线。准备三份原生工程、线束逐针记录、跳帽装配表、上拉库存、电容预算及改版授权。电气结论以这些输入为条件。以下命令在解压后的仓库根目录运行，需要 Python 3.8 或更高版本。

## 先试一次已填写的工单

```sh
python -X utf8 intake.py check examples/portable/mapped.json --record evidence/portable/model.json --boards examples/portable/boards --replay evidence/portable/before
python -X utf8 boardweaver.py examples/portable/mapped.json evidence/portable/model.json runs/first-plan --boards examples/portable/boards --replay evidence/portable/before
```

第一条命令检查工单、授权和工程文件是否对应。第二条命令在终端列出结果，并将原始依据、方案和 HTML 报告写入新目录。每次求解换一个空闲的输出路径。上面两条命令均可离线运行。

## 新建并填写工单

```sh
python -X utf8 intake.py init my-case.json
python -X utf8 intake.py init --help
```

如收到的需求与某份模型记录逐字相同，可在初始化命令末尾加 `--request-record evidence/portable/model.json` 复制原话。仍需对照委托单亲自确认授权，并按本次工程填写全部事实。需求变更时，填写新原文与授权，再用 `python -X utf8 model.py my-case.json my-intent.json --model gpt-6.2-sol` 调用已登录的 Codex CLI 提取意图。后续命令将模型记录路径换成 `my-intent.json`。

| 工单字段 | 取值与依据 |
|---|---|
| `request`、`approved` | 原文写清要支持的装配和允许更换的位号。`states` 可选 `A`、`B`、`AB`。逐线模式下 `refs` 列出获准的“板号.位号”，如 `A.R31`，`resistors` 填 `[]`。`jumpers` 列出允许移动跳帽的子板，冻结时填 `[]`。 |
| `facts.roles` | 全部使用图中的实际位号。H 的 `controller`、`port_a`、`port_b` 对应主控接口、通往 A 和 B 的插座。两块子板各填 `sensor` 传感器、`jumper` 地址跳帽、`decoupling` 去耦电容、`connector` 总线插座、`alert_pullup` 告警线上拉。SDA/SCL 上拉由工具沿工程网络识别。 |
| `facts.wires`、`facts.bijective` | A、B 各填四项，按**主板插座**脚 1、2、3、4 排列，每项是所接**子板插座**的脚号。例如 `[3,2,4,1]` 表示主板脚 1 接子板脚 3。未核实去向填 `null`。只有线束已核实一一对应、无开短路时，才填 `true`。 |
| `facts.straps`、`facts.dnp`、`facts.stock` | 两块子板分别填写当前跳帽位置，字符串 `"12"` 或 `"23"`。`dnp` 列出当前未装的上拉位号，均已装填 `[]`。`stock` 是允许选用的整数欧姆值，如 `[3300,22000]`。库存含 `0` 表示允许选择不装。 |
| `facts.vmax`、`tolerance`、`budget_ma`、`rise_ns`、`min_margin` | 填最高电压 V、电阻相对误差、每条线的电流上限 mA、上升时间上限 ns、最低裕量。例如 3.3 V ±5% 的最高值是 3.465，1% 阻值误差填 0.01，5% 裕量填 0.05。电流和时间上限取自本工程预算。 |
| `facts.cap_pf`、`facts.source` | 对每种目标装配，分别写 `SDA` 和 `SCL` 的**总电容上界**，单位 pF。已知上界 200 pF 填 `[200,200]`。上界本身尚在 180 至 220 pF 之间填 `[180,220]`。在 `source` 写明预算、装配表和线束记录来源。 |

## 检查、追问和改版

将命令中的 `input/boards` 换成含 `H`、`A`、`B` 三个原生工程目录的路径，`input/exports` 换成含 `H/report.json`、`A/report.json`、`B/report.json` 的 EDA 导出目录。这两组文件须配套。第一次使用，可对照[完整工单](examples/portable/mapped.json)。

```sh
python -X utf8 intake.py check my-case.json --record my-intent.json --boards input/boards --replay input/exports
python -X utf8 boardweaver.py my-case.json my-intent.json runs/my-plan --boards input/boards --replay input/exports
```

`intake.py check` 遇到字段错误、接线冲突或闭锁时返回 2。返回 0 表示已得到诊断，其中也包括需要追问及约束无解。字段报错时，按提示回到对应字段，补齐依据再运行。线序有冲突时，按终端指出的两个实际引脚核对接线。

| 状态 | 工程师接下来做什么 |
|---|---|
| `ASK_WIRE` 或 `ASK` | 查看终端的具体问题。核实对应脚号或装配及信号线的电容上界，将记录原文存为 UTF-8 文本。 |
| `BLOCKED` 或“拒绝出具结论” | 按提示核查接线、输入或支持范围。保留原始资料及失败输出。 |
| `UNSAT` | 查看在当前预算、库存和权限下的冲突。条件变更需有新依据。 |
| `PASS` | 当前装配已满足工单目标，改动数为零。 |
| `REPAIR` | 核对终端给出的每个位号、原值和新值、最差计算裕量，以及保存的方案摘要。需要改原生工程副本时按[复验流程](ACCEPTANCE.md)操作。 |

例如线束追问后，原始凭据可以是“根据线束核查记录 W-1，H.CN3.1 接到 A.X2.3”，也可以是“线束核查记录 W-1 显示：H.CN3.1 与 A.X2.3 相连”。保存核查原文，分别摘录完整的来源名称及连接结论，结论要包含两端脚号和“相连”等表明已连接的词。工程师确认后可执行以下命令，用本次问题的板号、主板脚号、子板脚号替换示例的三个值。电容追问相应使用 `--confirm-pf` 和人工确认的上界。

```sh
python -X utf8 clarify.py runs/my-plan wire-answer.txt runs/my-answer --model gpt-6.2-sol --confirm-wire "A 1 3"
python -X utf8 boardweaver.py runs/my-answer/case.json my-intent.json runs/confirmed --boards input/boards --replay input/exports
```

离线时，有对应问答的真实提取记录可将 `--model ...` 换成 `--record reply.json`。若由当前 Agent 宿主独立提取，可调用公开接口 `clarify.protocol(decision["result"])` 取得这一次的提取指令和 JSON Schema，其中 `decision` 来自该次的 `decision.json`。记录对象的 `instructions` 填返回的指令原文，`request` 填核查文本去掉首尾空白后的原文，`raw` 填宿主按 Schema 提取的 JSON **字符串**，并标注宿主来源。逐项核对 `quote`、`basis` 和两端脚号后再确认。如暂时拿不到核查记录，保留问题即为本次交接结果。
