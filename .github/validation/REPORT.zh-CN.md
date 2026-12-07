# BoardWeaver 外部工程与托管平台验证

2026 年 12 月 7 日，对公开产品提交 `72a0f3c1dc9abeaa81630b38d350afcba45164b2` 进行了外部复现。GitHub 托管 Ubuntu 24.04 从公开仓库重新取码，校验提交和 Q42 证据包的 SHA-256，执行 85 项单元测试、两套旧案例验证器及 Q42 四单与确认后的复算。第二次运行还从 SparkFun 原作者仓库下载固定版本的原理图和 PCB。两个作业均以 `success` 完成。[基础复现](https://github.com/Junsen-Lin/BoardWeaver/actions/runs/47833215157) · [含外部板检验的作业及逐步记录](https://github.com/Junsen-Lin/BoardWeaver/actions/runs/47833700224/job/146678935525)

## 用厂商原图核对两条上拉支路

选用 SparkFun Qwiic TMP102 温度传感器板 SEN-16304。验证脚本先校验两份 EAGLE 文件的 SHA-256，再独立读取原理图网络和 PCB 焊盘。两份图都将 R1 接在 SDA、R2 接在 SCL，上拉值均为 4.7 kΩ。原理图指定 1% 电阻，PCB 焊桥 JP3 的原始铜连线把两只上拉都接到 3.3 V。JP1 的初始铜连线把地址脚接地。外部图纸按上游版本引用。[SparkFun 原始硬件](https://github.com/sparkfun/Temperature_Sensor_TMP102_Qwiic/tree/24c9eabdab49e98ae49cbbc4b0808b097c4f4112/Hardware) · [独立验证脚本](https://github.com/Junsen-Lin/BoardWeaver/blob/6f48ffa33f68146450d6735394434efd5872af6a/.github/validation/verify_sparkfun.py)

## 用原图数据检验冻结版求解器

本轮由验证脚本将核对过的阻值和公差传入产品原有的 `solver.solve`。测试约定最高供电为 3.3 V、主控无额外上拉、每条线灌电流上限为 3 mA、上升时间上限为 300 ns，元件和地址均冻结。下表的电容是为检验判定边界设定的整线总电容，计算独立使用一阶 RC 的 30% 至 70% 上升时间公式复核。

| 检验条件 | 产品输出 | 核对结果 |
|---|---|---|
| 单板，50 pF | `PASS` | 计算上升时间 201.11 ns |
| 单板，100 pF | `UNSAT` | 计算上升时间 402.21 ns，超过 300 ns |
| 单板，上界处于 50 至 100 pF 之间 | `ASK` | 工具请求核实电容上界，计算临界值为 74.59 pF |
| 同一设计的两块板，保留相同地址，总电容 50 pF | `UNSAT` | 两对上拉并联时上升时间为 100.55 ns，拒绝原因为地址冲突 |

## 原生接入范围

将原始 `.sch`、`.brd` 交给冻结版的原生工程读取入口，程序返回“须为四文件、单板单图页工程”，未产生导出或改版。读取 EAGLE XML、核对焊桥并组织求解输入的代码属于本轮验证脚本。此次已复现外部设计的电气判定；外部板的自动导入、完整三板改版及实板波形尚待验证。

另在本机嘉立创专业版 4.1.123 的 `HALF_OFFLINE` 模式下测试了无头导入。编辑器项目就绪后收到原始 CAD 压缩包，接口返回 `undefined`，输出目录没有生成原生工程。此结果限于这条无头导入路径。[本机导入回执](native-import-receipt.json)

Q42 的改版检查是在托管机器上重放已存 EDA 导出。上述结果由 GitHub 托管机器执行，厂商未参加评审。
