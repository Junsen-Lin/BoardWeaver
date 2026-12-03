# 目标验收与证据

本表对应拟立项目标。实际验收以主办方审核后的要求为准。样例数据由项目自行设计，开发者核对结果不等于独立评审。

## 验收表

| 目标 | 输入和预期 | 实测及复核入口 |
|---|---|---|
| 原生工程读取 | H、A、B 的原理图与 PCB 逐脚一致。R3 只参与 ALERT | [三板导出](evidence/combined/before)，16、21、21 个引脚，双方设计规则检查均通过 |
| 识别装配意图 | 单插时允许两个子板地址相同。双插时检出冲突 | single 为 PASS，combined 为 REPAIR。可对照 [模型逐字输出](evidence/model) |
| 联合最少改动 | 初始两个跳帽均为 1–2，只有 B 可移动，上拉可改 | 98 个候选中 8 个符合要求，最少改 5 个位号。[改版和验证](evidence/combined/decision.json) |
| 只问影响结论的量 | unknown 的 AB 为 250–310 pF。回答中同时有典型值和上界 | ASK 给出一对仅一个参数不同的反例，临界值约 296.53 pF。[有依据的回答](evidence/reply)换算为 290 pF，[单次测量](evidence/incomplete)保持未决 |
| 方案随条件改变 | 290 pF 时 5.6 kΩ 对称方案失效 | 改 4 颗电阻，取 4.7 kΩ 与 5.6 kΩ。[非对称方案读回](evidence/resolved/decision.json) |
| 不越过权限 | locked 中的两个跳帽均冻结，infeasible 中双接上限为 300 pF | 均为 UNSAT。前者给出放开一个跳帽的假设，后者给出针对电容的放宽条件。都没有可执行摘要 |
| 对错误线序停止 | reversed 中 B 线束将 3 和 4 互换 | 指出 H.J2.3 到 B.J1.4（SCL_B）的冲突，返回非零，不生成改版 |
| 冻结原件和复验 | 每个案例导出修改前后原生工程的 12 个文件哈希，读回网络、属性和跳帽 | 两例 H 四文件逐字节相同。子板更新 Value，JP1 写入装配清单。离线复核可按批准方案重建同一副本 |
| 模型接入 | 六条自然语言需求及两次针对电容的回答 | OpenAI 一家，见下文。未验证其他厂商。工程参数及器件引脚表由人整理核实，当前不自动阅读任意 PDF |
| 实物验证 | 主控、线束、传感器工作与模拟波形 | 尚未打样。当前结论仅适用于给定参数模型 |

## 决策原理

1. 沿 H.J3、H.J1/J2、线束、A/B.J1 和 TMP102 引脚串接局部网络。位号和封装检查限定了设备角色。地址取自 JP1 的装配位置。约定外部主控与线缆没有其他上拉。
2. 对每根线和每种接法，令 R 为装配的上拉并联阻值。电阻公差为 t，电压上限为 V。按低电平 0 V 给出电流上界 V / [R × (1−t)]。上升时间上界为 0.8473 × R × (1+t) × C，使用一致的 SI 单位。两线共用电容界和每板同值上拉。电流预算是保守设计条件，不能据此推断器件损坏。
3. 对一个确定装配，增大电容只会缩小可行集。如果所有电容区间的上端点仍存在与下端点同成本的解，该解对整个区间可行且改动数最少。这里优选上端点的最差相对余量。若所有下端点都无解，则整个区间无解。否则逐项将下端点升到上端点，直到最少改动数或可行性首次改变。合并该步所有最低成本方案的可行范围，输出临界值和两个相反证据。
4. 区间表示“尚待核实的电容上限”。若必须无条件承受某个最大电容，应把两个端点都设为该最大值。ASK 表示补充信息可能降低成本或改变可行性。它不保证在所有可能的问答顺序中提问数最少。
5. 修改一板成对上拉计 2 个位号，移动一个地址跳帽计 1 个位号。未装件也按位号计。只在列明的库存与授权范围内证明最少改动。无解时另算最少放开哪些子板权限。假设结果不生成授权摘要。搜索超过 20,000 个候选时停止。
6. 模型无法单独批准工程变更。程序核对请求原文和引用，改版前重新导出所有板，校验绑定源文件、需求、参数和方案的摘要。摘要用于发现输入变化，不是用户身份签名。

## 模型记录与复现

[model.py](model.py) 使用只读、临时的 Codex CLI 会话。保存提示词、实际响应、请求的模型标识、CLI 版本、UTC 时间和用量。提供商未返回模型权重快照。样例请求没有模型可见的人工答案。运行有随机性，下次返回可能不同。

```sh
python -X utf8 model.py examples/cases/unknown.json runs/new-model.json --model gpt-6.2-sol
python -X utf8 boardweaver.py examples/cases/unknown.json runs/new-model.json runs/new-ask --replay evidence/combined/before
python -X utf8 clarify.py runs/new-ask examples/answer.txt runs/new-reply --model gpt-6.2-sol --confirm-pf 290
python -X utf8 boardweaver.py runs/new-reply/case.json runs/new-model.json runs/new-plan --replay evidence/combined/before
```

更换首条与第二条中的案例文件名可测 single、combined、unknown、infeasible、locked、reversed。resolved 沿用 unknown 的请求和回复。把 answer.txt 换成 incomplete.txt 且不传确认值，应看到 unresolved 非空，不生成可用的新约束。新的实际工程复验要去掉 --replay。

### 一次误拒绝与复测

在 [对话样例](evidence/dialogue) 中，维护只允许拔 B，生产要同时接两块子板。第一次模型正确读出 A、AB，却因无法表达动态切换而拒绝继续。交互版提示补充静态场景与带电插拔的区别后，同一请求完成两轮对话。脚本用预置回复模拟人工确认，模型为实时调用，网表为回放。两位号方案的边界约 265.58 pF，确认 290 pF 后要改四个。这与要求三种装配时不同。该例参与了提示调试，不能计为独立测试。批处理和交互版本的实际提示均保留于各自记录。

## 独立算法对照

[测试程序](tools/benchmark.py) 使用固定种子 20261203，在所有电容区间角点独立穷举并核算。288 个合成规格含 48 个边界案例，决策和最优性检查未发现差异。采用模拟参数回复，对其中要求三种装配的 228 例作比较。

| 策略 | 核实参数数 | 放行方案数 | 放行后不满足完整任务数 |
|---|---:|---:|---:|
| 自适应选择参数 | 35 | 87 | 0 |
| 同样提前停止，6 种固定顺序 | 37–50 | 87 | 0 |
| 一开始核实全部未知量 | 354 | 87 | 0 |
| 只检查两个单接状态 | 46 | 157 | 109 |
| 只检查双接 | 20 | 128 | 59 |

[完整计数](evidence/benchmark.json)。相较最佳固定顺序只少核实 2 个参数。与全量问卷的差距主要来自提前停止。这些数据衡量确定性程序在合成分布上的行为，不能说明模型优于人工、其他产品或真实硬件的故障率。

## 技术依据

- [TI TMP102 SBOS397，表 4-1、6-4](https://www.ti.com/lit/ds/symlink/tmp102.pdf) 给出引脚和地址映射。
- [TI SLVA689，式 5、表 1](https://www.ti.com/lit/an/slva689/slva689.pdf) 给出 RC 上升时间与速率模式限值。
- [Altium 多板连接管理](https://www.altium.com/documentation/altium-designer/multi-board-design/logical-system/schematic-connections) 和 [PolymorphicBlocks](https://github.com/BerkeleyHCI/PolymorphicBlocks) 已有跨板检查能力。本项目检验的是未知负载下的条件追问、有限改版和原生回读，未与商业产品做性能对测。
