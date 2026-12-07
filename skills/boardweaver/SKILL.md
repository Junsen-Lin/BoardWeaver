---
name: boardweaver
description: Diagnose I²C pull-ups, TMP102 addresses and partial cable mappings across three JLCEDA Pro boards. Use for asymmetric SDA/SCL loads, per-designator permissions, margin targets and minimum-change revisions of .eprj3 copies.
---

# 多板接口诊断与改版

使用 BoardWeaver 仓库根目录作为工作目录。

接入位号不同的工程时，参照 `examples/portable/mapped.json` 的 `facts.roles`，让用户依据原理图标明主控接口、两路子板插座及子板上的传感器、跳帽、去耦电容、外部接口和 ALERT 上拉。主控接口的 1 至 4 脚依次为电源、地、SDA、SCL。用工程中的位号记录连通性证据。角色缺失、封装或网络不符时，返回报错中的板号和器件，交由用户核对。

1. 阅读 README 的适用范围、examples/cases/unknown.json 与 model.INSTRUCTION。只处理直连同域总线、冻结主板 H、两块 TMP102 子板。先定位三份原生工程目录。将用户需求逐字记到 request，核实线束观察面与针号映射、跳帽、未装件、备料、电压、上升时间、电流预算和各组合每线电容上界，记入 facts，给出来源。无法确定单值时用有依据的区间，不得套用样例参数。器件参数与装配数据未经用户确认时只做假设分析。
2. 两线成对授权用 model.schema。逐线电容或逐位号授权参考 examples/lines/challenge.json，采用 model.LINE_INSTRUCTION 和 model.line_schema，resistors 为空，refs 仅列明确获准的子板上拉位号。根据 request 提取 task、proof、unresolved，不得从 approved 推导回复。保留原文、模型和宿主信息、时间、JSON 字符串 raw。独立核对三种装配、上拉权限和跳帽权限，把确认结果写入 approved。尚未确认时仅作预览。
3. 执行 `python -X utf8 boardweaver.py case.json model.json runs/check --boards 原生工程父目录`。使用新的输出路径。无编辑器可按 README 回放公开样例，注明回放。失败时返回异常及相关针号，不得跳过规则检查。
4. 读 decision.json 并展示 report.html。BLOCKED 时停止。ASK_WIRE 时按 question.text 提问，以 clarify.protocol 提取有依据的记录，由用户核对实际连接并确认两端脚号，再调用 clarify.update_wire 重算。不可根据预期走线补值。确认线束后解释 baseline 和 trace。ASK 时给出 lower 和 upper 的差异，按 clarify.py 处理回答，由用户核实电容上界再重算。典型值、单次读数或超范围的回答不能用于改版。UNSAT 时解释 conflict_states 和 constraints。阻值范围、权限变更和 cap_change 都仅供分析。PASS 时禁止改动。
5. 出具结论前，展示 scope 中每个排除项及其后果，逐项核实。范围变更须重新求解。REPAIR 时展示所有改动位号、跳帽、未装清单及最坏余量。取得用户同意后，使用新的输出目录、原命令和 `--approve 摘要`，不带 --replay。不得手改原工程。只有 revision.verification.status 为 PASS 且原生输出存在时，才报告副本复验完成。交付 boards、assembly.json、decision.json、report.html 和检查证据。

将用户确认的最低相对裕量记入 facts.min_margin，5% 写作 0.05，缺省为零。线束未知脚记为 null。仅在参与装配的线束都一一对应且无开短路时设 facts.bijective 为 true，并在 source 记录依据。区分已核实和推断的针脚。逐线追问只更新 question.state 下的 question.line 值，禁止把单线证据推广到另一根线。

物料变化按每个电阻位号计一次，跳帽变更计一次。未装件与跳帽由装配表记录。当前模型没有实物波形、可靠性或功耗测试，不得承诺上电安全或通信成功。
