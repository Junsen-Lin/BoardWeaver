# BoardWeaver · 多板接口诊断与改版助手

同一块主板能分别接两块传感器板，为什么一起接就超限？改完后，拔掉任意一块子板还满足要求吗？

BoardWeaver 用嘉立创 EDA CLI 从主板 H 和子板 A、B 读取原理图与 PCB。Agent 根据中文要求确认装配组合、允许修改的元件和证据来源。求解器追踪接口两端的引脚、并联上拉与地址，在指定库存内寻找改动最少的方案。经确认后只改副本，重新打开三个工程，按读回的实际数值、网络和装配表复验。

#嘉立创EDA AI生态热身赛

[播放 2 分 55 秒中文演示](https://junsen-lin.github.io/BoardWeaver/) · [下载视频](https://github.com/Junsen-Lin/BoardWeaver/raw/refs/heads/main/docs/BoardWeaver.mp4) · [验收方法与证据](ACCEPTANCE.md)

第一次带自己的工程来，请从[新工单填写与检查](INTAKE.md)开始。生成空工单，按接线表和预算填写，用 EDA 导出核对输入。求解命令会直接列出建议改动的位号、信号线、原值、新值和最差计算裕量。

手头是 SparkFun SEN-16304 的 EAGLE 原理图和 PCB 时，可直接[读取外部原图、审核替代料号并生成改版副本](examples/eagle/README.md)。

[首次使用者的四张工单与复现命令](ACCEPTANCE.md#首次使用者能否从交接资料找到该改的位号) · [下载原生工程、独立穷举和核查证据](evidence/intake-q42.zip)

## 同一句改版需求，换一套板会改哪两颗电阻？

三种装配、预算、库存和可改位号完全相同。旧板的正确方案是 **A.R2、B.R1**。新设计的双探头板将 R1 接到 SCL、R2 接到 SDA，BoardWeaver 沿实际针脚得出 **A.R1、B.R2**。两套均只改两只电阻至 22 kΩ。在新板照搬旧板的位号，会使单接 A 的 SDA 和单接 B 的 SCL 计算上升时间均达 **410.77 ns**，超过给定的 300 ns 限值。

| 双探头板工况 | 命令应复现的结果 |
|---|---|
| 两条线束已核对 | 16 种组合仅 1 种满足要求。改副本后重新打开 EDA 读回，三种装配达标，最差计算裕量 6.31% |
| A 线束两根信号的去向待查 | 定位到 H.CN3.1，追问 A.X2 的第 3 或第 4 脚。用教学记录确认第 3 脚后，得到同一修复方案 |
| B 线束的两根信号互换 | 指出 H.P8.2 的 SDA 接到了 B.CN11.1 的 SCL，命令以状态码 1 退出 |

下载并解压仓库，在根目录执行 `python -X utf8 tools/verify_portable.py`。只需 Python 3.8+ 标准库。这条命令会核验保存的 EDA 导出，重跑三个 CLI 案例，并计算照搬旧位号的结果。

[设计来源和接头针序](examples/portable/DESIGN.md) · [三个实际命令及输出](evidence/portable/cli.json) · [原生改版读回报告](https://junsen-lin.github.io/BoardWeaver/portable-report.html) · [跨工程演示短片](https://junsen-lin.github.io/BoardWeaver/#portable-title)

## 三个可独立运行的案例

安装 Python 3.8 或更高版本，下载并解压仓库 ZIP，在含 `boardweaver.py` 的目录打开终端。以下命令只用标准库，读取已保存的 OpenAI 输出与 EDA 导出文件，不调用模型或修改工程。再次运行时请换一个输出目录。离线看视频可打开 `docs/index.html`。

```sh
python -X utf8 boardweaver.py examples/cases/single.json evidence/model/single.json runs/demo-single --replay evidence/combined/before
python -X utf8 boardweaver.py examples/lines/cross.json evidence/lines/cross/model.json runs/demo-cross --replay evidence/lines/cross/before
python -X utf8 boardweaver.py examples/cases/reversed.json evidence/model/reversed.json runs/demo-reversed --replay evidence/combined/before
```

| 案例 | 预期输出 |
|---|---|
| 只要求单接 | `PASS`，改动 0 个位号 |
| 交叉负载 | `REPAIR`，改动 2 个位号。A 的 SCL、B 的 SDA 均为 22 kΩ |
| 信号线接反 | 退出码 1，指出 H.J2.3 的 SDA 误接 B.J1.4 的 SCL，拒绝改版 |

要使用自己的中文需求并现场调用模型，见[和 Agent 对话](#和-agent-对话)。

## 两根线负载不同，能不能少改几颗电阻？

可以分别填写各装配的 SDA、SCL 电容上界，按位号授权改动。两根线和三种装配共用一对地址，同一跳帽只计一次。要求最少改动，并在同成本下优先保留更大的最差裕量。

| 自建案例 | 变化 | 现场导出并读回的结果 |
|---|---|---|
| [交叉负载](evidence/lines/cross) | A 的 SDA、B 的 SCL 负载较重。同板两只上拉同值时，4 种组合全部无解 | 逐线的 16 种组合中仅 1 种可行。A.R2、B.R1 改为 22 kΩ |
| [反向插座](evidence/lines/challenge) | 更换位号、网名、初始上拉和 B 插座方向。只允许改 A.R31 和 B.R31 | 两个同号位号分别控制 SCL 和 SDA。9 种组合中仅 1 种可行，其他器件及全部网络不变 |

两套工程均经嘉立创 EDA 4.1.123 重新导出并复验，每套前后各核对 58 个引脚。按教学预算计算，最差裕量均为 **6.31%**，目标为 5%。两套工程共用生成器，未经实板验证。

可先打开本地 [反向插座复验报告](evidence/lines/challenge/report.html)。以下命令只回放已公开的导出记录，演示“仅双接的 SDA 负载不确定”时如何追问。教学预算 D-7 及脚本确认内容均为示例。

```sh
python -X utf8 boardweaver.py examples/lines/question.json evidence/lines/challenge/model.json runs/q --boards examples/lines/boards --replay evidence/lines/challenge/before
python -X utf8 clarify.py runs/q examples/lines/answer.txt runs/q-answer --record evidence/lines/cap-reply.json --confirm-pf 260
python -X utf8 boardweaver.py runs/q-answer/case.json evidence/lines/challenge/model.json runs/q-plan --boards examples/lines/boards --replay evidence/lines/challenge/before
```

自建逐线案例参考 [输入文件](examples/lines/challenge.json)。每种装配的 `facts.cap_pf` 分别填写 `SDA`、`SCL` 的上界区间，`approved.resistors` 留空，`approved.refs` 列出可动的位号，`facts.dnp` 按位号列出未装件。对话入口可用 `python -X utf8 assistant.py examples/lines/question.json runs/lines-chat --boards examples/lines/boards --model gpt-6.2-sol`。

## 如果要求至少留出 5% 裕量

在 `facts.min_margin` 填入人工确认的目标，例如 `0.05`。每种装配的每线电流和上升时间都必须达标。缺省为零，仍按原限值判断。

- **290 pF，无解。** 电流要求等效阻值至少约 1,228 Ω，上升时间却要求至多约 1,148 Ω。现有库存最多留出 1.31% 裕量。要达到 5%，仅降低双接电容时，每线上界需降到约 270.318 pF。这个临界值不能代替工程预算或实测依据。
- **260 pF，线序未定。** A 线束只确认了电源和地。在两条线束均已确认无开短路且一一对应的前提下，核实一根信号线便可推断另一根。核对后改动 5 个位号，嘉立创 EDA 4.1.123 副本复验的最差裕量为 5.30%。

以下命令离线复现追问、确认和求解。W-1 是虚构的教学记录，确认值仅用于样例。

```sh
python -X utf8 boardweaver.py examples/targets/margin.json evidence/model/unknown.json runs/margin --replay evidence/combined/before
python -X utf8 boardweaver.py examples/targets/wires.json evidence/model/combined.json runs/pins --replay evidence/combined/before
python -X utf8 clarify.py runs/pins examples/targets/wire.txt runs/pin-reply --record evidence/targets/wire.json --confirm-wire "A 3 3"
python -X utf8 boardweaver.py runs/pin-reply/case.json evidence/model/combined.json runs/pin-plan --replay evidence/combined/before
```

线束未知脚用 `null`。只有经核查并在 `source` 记录依据后，才可将 `facts.bijective` 设为 `true`。遇到 `ASK_WIRE`，按 [核查记录格式](examples/targets/wire.txt) 提供一条实际连接，由人确认子板名、主板脚号、子板脚号。出现 `BLOCKED` 或线序冲突立即停止。连续阻值、解锁权限和降低负载的建议均无改版权限。

[模型正反例与新版编辑器读回记录](evidence/targets) · [验证方法和对照结果](ACCEPTANCE.md)

## 先看两次实际改版

主板接外部 3.3 V 主控，子板各有一颗 TMP102。三块板分开做设计规则检查均通过。要求单接 A、单接 B、双接均可用时，出现以下结果。

| 输入 | 需要解决的问题 | 最少改动与副本复验 |
|---|---|---|
| 双接时每线最多 260 pF，子板同地址 | 双接时每线电流预算超限，地址也重复 | 4 颗上拉改为 5.6 kΩ，B.JP1 改接 2–3。三种组合通过。双接上界 2.84 mA、274.12 ns |
| 地址不同，双接电容上限待核实，范围 250–310 pF | 部分条件下有解。Agent 追问并从回答中提取 0.290 nF | 确认 290 pF 后，A 改 4.7 kΩ、B 改 5.6 kΩ，共 4 颗。双接上界 2.96 mA、293.39 ns，最差相对余量仅 1.31% |

这里的“通过”指软件检查。工程为新建的可编辑教学设计，无实物测量。电容、线束、外部主控和装配是给定条件。“预算表 C-2”是问答样例中的虚构依据。

[原始三板](examples/boards) · [联合改版证据](evidence/combined) · [290 pF 改版证据](evidence/resolved) · [目标验收与方法](ACCEPTANCE.md)

每套证据的 `boards` 为修改后的完整工程，`assembly.json` 记录跳帽和未装件。打开各目录的 `.eprj3` 查看设计。用浏览器打开本地 `report.html` 查看逐脚路径、装配比较和变更。前后两次导出的网表、属性、预览和规则结果分别在 `before`、`after`。

![A 板原理图](evidence/combined/before/A/sch.png)

## 最快复现

在仓库根目录运行。离线只需要 Python 3.8+ 标准库，不登录账号、不启动编辑器。命令生成的新目录不能已存在。

```sh
python -X utf8 tools/verify_examples.py
python -X utf8 -m unittest discover -s tests
python -X utf8 tools/benchmark.py
python -X utf8 boardweaver.py examples/cases/unknown.json evidence/model/unknown.json runs/ask --replay evidence/combined/before
python -X utf8 clarify.py runs/ask examples/answer.txt runs/reply --record evidence/reply/reply.json --confirm-pf 290
python -X utf8 boardweaver.py runs/reply/case.json evidence/model/unknown.json runs/answer --replay evidence/combined/before
```

首条命令重算原有 7 个案例、目标裕量和逐线案例，核对改版副本。最后三条展示 ASK → REPAIR。回放只读已存网表，不能授权写入。输出目录中 `decision.json` 保存机器可读的证据。

## 和 Agent 对话

本机实测 Windows、嘉立创 EDA 国内专业版 4.1.117.3627a1cf 半离线模式、Codex CLI 0.171.0-alpha.13.2、OpenAI 模型标识 `gpt-6.2-sol`。需在 PATH 中找到 `lceda-pro`、`codex` 并登录 Codex。使用前核对当前官方版本。模型调用使用自己的服务额度。

```sh
python -X utf8 assistant.py examples/cases/unknown.json runs/chat --model gpt-6.2-sol
```

1. 核实外部参数。可以沿用样例需求或写新的中文指令。仅需求和追问内容交给模型，工程、网表和预置答案不放入提示词。不要输入敏感数据。
2. 原需求以独立核对过的 `approved` 为准。输入新需求时，分别填写接法和两类权限。查看排除单接 A、单接 B 或双接 AB 的后果，逐项确认。未接子板的线束缺项不阻塞本次求解，其内部结构仍需通过检查。
3. 遇到 ASK，按提示写出来源、装配、适用线别和总电容上界。单次读数和典型值不足以确认上界。后续追问复用本次导出，每步校验源文件哈希。
4. 遇到 REPAIR，先看报告。只在同意时输入完整方案摘要执行改版。跳帽和不装电阻落在装配表，不会凭空修改导线。执行前再做一次现场导出。源文件、任务或方案变更会使原摘要失效。

也可让宿主读取 [Agent Skill](skills/boardweaver/SKILL.md)。没有编辑器时给对话命令加 `--replay evidence/combined/before`，仍会调用模型，但不会写改版。

## 分步实测

```sh
python -X utf8 model.py examples/cases/combined.json runs/model.json --model gpt-6.2-sol
python -X utf8 boardweaver.py examples/cases/combined.json runs/model.json runs/plan
python -X utf8 boardweaver.py examples/cases/combined.json runs/model.json runs/revised --approve 已核对的完整摘要
```

第三条需替换最后一项。程序只在全部读回复验通过后保留改版目录。用 `--boards` 指向含 H、A、B 的其他工程目录。批量运行时 `approved` 是人工核对过的权限和装配清单，模型提取必须与之吻合。模型的原文引用检查只能证明引用存在，不能代替人工核实语义。

## 适用边界

- 支持示例所示的直连、同电压域 I²C 结构。H 是接口转接板。外部主控接口的 1 至 4 脚依次为电源、地、SDA、SCL，接入前须核实针序和驱动能力。每条线束数组按主板针号列出子板针号。上拉电阻从两端网络定位。
- 接入同类工程时，用 [角色配置样例](examples/portable/mapped.json) 的 `facts.roles` 指明 H 的外部主控接口、两个子板端口，以及 A、B 各自的传感器、地址跳帽、去耦电容、接头和 ALERT 上拉。完整映射须使用工程里的真实位号。缺省沿用原示例的 J3、J1/J2、U1 等位号。软件会核对封装、芯片型号和逐脚网络。
- 子板用 TMP102AIDRLR，地址跳帽连接 1–2 / 2–3 对应 0x48 / 0x49。[成对模式](examples/cases/combined.json)要求同板两线上拉同值。[逐线模式](examples/lines/cross.json)分别授权各位号。两种模式不可混用。逐线模式不支持跨位号联动限制或备料数量限制。
- 工程限完整的四文件、单板、单图页结构。要求明确的器件值、独立器件模板和全部联网的引脚。未知元件、连接冲突、格式或设计规则失败均停止。不能处理任意拓扑、缓冲器、多电压域或热插拔。
- 判定只涉及地址、上拉电流预算和一阶 RC 上升时间。未覆盖漏电、分布参数、时钟波形、固件或通信可靠性。没有授权不得修改原设计。用户自有图纸和模型记录可能含个人信息，发布前须自行检查。

源码和自建示例采用 [MIT](LICENSE) 许可证。参考 [活动规则](https://oshwhub.com/activities/ai-hardware-tool-ecosystem)、[官方 CLI Skill](https://github.com/easyeda/easyeda-cli-skill)。
