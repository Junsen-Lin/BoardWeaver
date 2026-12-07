# 从 SparkFun 的 EAGLE 原图生成改版副本

支持 SparkFun Qwiic TMP102（SEN-16304）的 EAGLE 9 单页设计及符合该电路结构的变体。这个入口核对原理图与 PCB 中的传感器引脚、连接器、默认焊桥铜连线、两条上拉支路及其料号。改版输出仍是可以继续使用的 EAGLE 原理图和 PCB。原生嘉立创三板工程继续使用主 README 中的命令。

1. 从原作者固定提交的 `Hardware` 目录下载 `SparkFun_TMP102_Qwiic.sch` 和 `SparkFun_TMP102_Qwiic.brd`，放入本地 `input` 目录。运行目录为 BoardWeaver 仓库根目录。[原作者硬件文件](https://github.com/sparkfun/Temperature_Sensor_TMP102_Qwiic/tree/24c9eabdab49e98ae49cbbc4b0808b097c4f4112/Hardware)
2. 按工程依据填写工单。示例 `examples/eagle/current-budget.json` 将两根线的电容上界都设为 20 pF，电流预算设为 0.5 mA。只允许改 R1、R2，库存为 10 kΩ。这些参数是用于复验的教学条件。根据实际连接确认外部没有额外上拉后，才能填写 `"external_pullups": "none"`。如果上界仍有范围，分别填写每根线的 `[下端,上端]`。工单使用已核实的位号，未知权限填写空数组。
3. 先运行下列命令。终端列出原值、新值、原料号、新料号及两线的最坏电流、上升时间和裕量。输出目录内的 `decision.json` 保存计算依据、候选数量和方案摘要。

```sh
python -X utf8 boardweaver.py eagle examples/eagle/current-budget.json runs/eagle-plan --schematic input/SparkFun_TMP102_Qwiic.sch --pcb input/SparkFun_TMP102_Qwiic.brd
```

4. 人工核对位号、库存及料号后，将下一条命令中的 `SHA256` 换成刚读到的完整方案摘要。输入文件或工单变化后需重新审阅。每次运行选择新的输出目录。

```sh
python -X utf8 boardweaver.py eagle examples/eagle/current-budget.json runs/eagle-approved --schematic input/SparkFun_TMP102_Qwiic.sch --pcb input/SparkFun_TMP102_Qwiic.brd --approve SHA256
```

批准后，新的一对 CAD 位于 `runs/eagle-approved/revised/`。工具重新读取落盘文件核对两图、料号及电气约束。库存中若有上游工程库没有的兼容器件定义，该阻值会列入 `excluded_stock`，相关位号不能选用它。源文件、板上其余器件及铜走线应保持原样。

本入口对单块已核对的板求解。实际焊桥状态需与原图默认装配相符，线缆、主控和器件的总电容由工程师提供。使用其他传感器、额外有源器件、未建模支路或不一致的两份图时，需另行适配。EAGLE 文件读回验证的是设计数据，生产前仍需在使用的 EDA 工具中做 DRC，并在实板测量波形。

下载第 1 步的两份固定原图后，可用 `python -X utf8 tools/verify_eagle.py --hardware input` 独立核对原图哈希、四种电气判定、库件选择、错误摘要和错网拒绝，以及副本两个文件中逐字节仅有的八处属性修改。加 `--out` 和新的文件夹名可保留运行记录。
