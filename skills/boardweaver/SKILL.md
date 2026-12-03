---
name: boardweaver
description: Diagnose shared I²C pull-ups, TMP102 address straps and cable mapping across three JLCEDA Pro boards. Use for multi-assembly fault isolation, targeted questions and minimum-change revisions of .eprj3 copies.
---

# 多板接口诊断与改版

使用 BoardWeaver 仓库根目录作为工作目录。

1. 阅读 README 的适用范围、examples/cases/unknown.json 与 model.INSTRUCTION。只处理直连同域总线、冻结主板 H、两块 TMP102 子板。先定位三份原生工程目录。将用户需求逐字记到 request，核实线束观察面与针号映射、跳帽、未装件、备料、电压、上升时间、电流预算和各组合每线电容上界，记入 facts，给出来源。无法确定单值时用有依据的区间，不得套用样例参数。器件参数与装配数据未经用户确认时只做假设分析。
2. 作为宿主，根据 request 按 model.schema 提取 task、proof、unresolved。保留原文和回复，后者放在记录的 raw 字段中，采用 JSON 字符串。标注实际模型、版本、时间和宿主。不能获取版本则注明未知。也可经用户允许用 model.py 独立提取。不能从 approved 推导回复。展示提取结果让用户确认，在案例的 approved 写入明确同意的任务。预置测试数据的 approved 是人工对照答案。
3. 执行 `python -X utf8 boardweaver.py case.json model.json runs/check --boards 原生工程父目录`。使用新的输出路径。无编辑器可按 README 回放公开样例，注明回放。失败时返回异常及相关针号，不得跳过规则检查。
4. 读 decision.json 并展示 report.html。解释 baseline 的最小故障组合和 trace 里的跨板路径。遇到 ASK 只问 question.text 并给出 lower 和 upper 的差异。按 clarify.py 处理回答。人核实上界后更新对应状态，再重新求解。对典型值、缺少依据或超范围的回答保持未决。UNSAT 时解释 conflict_states，cap_change 仅作条件假设。PASS 时禁止改动。
5. REPAIR 时展示所有改动位号、跳帽、未装清单及最坏余量。取得用户同意后，使用新的输出目录、原命令和 `--approve 摘要`，不带 --replay。不得手改原工程。只有 revision.verification.status 为 PASS 且原生输出存在时，才报告副本复验完成。交付 boards、assembly.json、decision.json、report.html 和检查证据。

物料变化按每个电阻位号计一次，跳帽变更计一次。未装件与跳帽由装配表记录。当前模型没有实物波形、可靠性或功耗测试，不得承诺上电安全或通信成功。
