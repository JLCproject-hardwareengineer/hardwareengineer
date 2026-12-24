import type { SimAnalysis } from "./wbTypes";

export interface SimPreset {
  id: string;
  name: string;
  group: "基础" | "电源与二极管" | "放大电路" | "滤波与谐振" | "晶体管";
  analysis: SimAnalysis;
  hint: string;
  netlist: string;
}

/** Demo circuits shown in the simulation screen's preset picker (UI only). */
export const SIM_PRESETS: SimPreset[] = [
  {
    id: "rc_tran",
    name: "RC 充电瞬态",
    group: "基础",
    analysis: "auto",
    hint: "5V 脉冲经 1kΩ 给 100nF 充电，τ=100µs",
    netlist: `* RC 充电瞬态
V1 in 0 PULSE(0 5 0 1n 1n 1m 2m)
R1 in out 1k
C1 out 0 100n
.tran 10u 1.5m`,
  },
  {
    id: "divider",
    name: "电阻分压",
    group: "基础",
    analysis: "auto",
    hint: "12V 经 10k / 4.7k 分压",
    netlist: `* 电阻分压
V1 in 0 12
R1 in out 10k
R2 out 0 4.7k
.op`,
  },
  {
    id: "led",
    name: "LED 限流",
    group: "基础",
    analysis: "auto",
    hint: "5V 供电，150Ω 限流，LED 约 20mA",
    netlist: `* LED 限流电路
V1 in 0 5
R1 in a 150
D1 a 0 LED
.op`,
  },
  {
    id: "rc_ac",
    name: "RC 低通滤波",
    group: "滤波与谐振",
    analysis: "auto",
    hint: "1kΩ + 100nF，截止频率约 1.59kHz",
    netlist: `* RC 低通滤波器
V1 in 0 AC 1
R1 in out 1k
C1 out 0 100n
.ac dec 20 1 1meg`,
  },
  {
    id: "rlc_ac",
    name: "RLC 串联谐振",
    group: "滤波与谐振",
    analysis: "auto",
    hint: "1mH + 100nF，谐振约 15.9kHz",
    netlist: `* RLC 串联谐振
V1 in 0 AC 1
L1 in a 1m
C1 a out 100n
R1 out 0 10
.ac dec 50 100 1meg`,
  },
  {
    id: "halfwave",
    name: "半波整流",
    group: "电源与二极管",
    analysis: "auto",
    hint: "10V/50Hz 正弦经二极管与 1kΩ 负载",
    netlist: `* 半波整流电路
V1 in 0 SIN(0 10 50)
D1 in out D
R1 out 0 1k
.tran 50u 20m`,
  },
  {
    id: "bridge",
    name: "桥式整流",
    group: "电源与二极管",
    analysis: "auto",
    hint: "4 只二极管桥式整流，负载 1kΩ",
    netlist: `* 桥式整流电路
V1 a b SIN(0 12 50)
D1 a p D
D2 b p D
D3 n a D
D4 n b D
RL p n 1k
.tran 100u 20m`,
  },
  {
    id: "zener",
    name: "齐纳稳压",
    group: "电源与二极管",
    analysis: "auto",
    hint: "15V 正弦输入经 470Ω 与 5.1V 齐纳管稳压",
    netlist: `* 齐纳稳压电路
V1 in 0 SIN(0 15 100)
R1 in out 470
D1 0 out ZENER5V1
RL out 0 1k
.tran 20u 20m`,
  },
  {
    id: "bjt_amp",
    name: "共射极放大电路",
    group: "放大电路",
    analysis: "auto",
    hint: "NPN 分压偏置，10mV/1kHz 输入，集电极输出放大",
    netlist: `* 共射极放大电路
VCC vcc 0 12
V1 in 0 SIN(0 10m 1k)
C1 in b 10u
R1 vcc b 47k
R2 b 0 10k
RC vcc c 4.7k
RE e 0 1k
CE e 0 100u
Q1 c b e NPN
.tran 20u 4m`,
  },
  {
    id: "opamp_ac",
    name: "运放反相放大器",
    group: "放大电路",
    analysis: "auto",
    hint: "1k / 10k，增益 -10（20dB）",
    netlist: `* 运放反相放大器
V1 in 0 AC 1
R1 in inv 1k
R2 inv out 10k
X1 out 0 inv OPAMP
.ac dec 10 1 100k`,
  },
  {
    id: "mos_dc",
    name: "MOS 反相器传输特性",
    group: "晶体管",
    analysis: "auto",
    hint: "NMOS + 1kΩ 上拉，直流扫描输入 0→5V",
    netlist: `* MOS 反相器传输特性
VDD vdd 0 5
V1 in 0 0
RD vdd out 1k
M1 out in 0 NMOS
.dc V1 0 5 0.1`,
  },
  {
    id: "pnp_active",
    name: "PNP 偏置工作点",
    group: "晶体管",
    analysis: "auto",
    hint: "分压偏置 PNP，查看工作点与区域",
    netlist: `* PNP 分压偏置
VCC vcc 0 5
R1 vcc b 20k
R2 b 0 47k
RE vcc e 1k
RC c 0 1k
Q1 c b e PNP
.op`,
  },
];

export const SIM_HELP: { syntax: string; desc: string }[] = [
  { syntax: "R1 in out 1k", desc: "电阻（Ω，支持 4k7 / 1M / 100m）" },
  { syntax: "C1 out 0 100n", desc: "电容（F）" },
  { syntax: "L1 a b 10u", desc: "电感（H）" },
  { syntax: "V1 in 0 DC 5", desc: "直流电压源" },
  { syntax: "V1 in 0 SIN(0 5 1k)", desc: "正弦源：偏置 幅度 频率" },
  { syntax: "V1 in 0 PULSE(0 5 0 1n 1n 0.5m 1m)", desc: "脉冲源：v1 v2 延迟 上升 下降 脉宽 周期" },
  { syntax: "V1 in 0 PWL(0 0 1m 5 2m 0)", desc: "折线源" },
  { syntax: "V1 in 0 AC 1", desc: "交流小信号激励（幅度 相位）" },
  { syntax: "I1 in 0 DC 1m", desc: "电流源（从节点 1 经源流向节点 2）" },
  { syntax: "D1 a k LED", desc: "二极管：D / LED / SCHOTTKY / ZENER5V1" },
  { syntax: "Q1 c b e NPN", desc: "三极管：NPN 或 PNP" },
  { syntax: "M1 d g s NMOS", desc: "MOS 管：NMOS 或 PMOS" },
  { syntax: "X1 out inp inn OPAMP", desc: "运放（也可写 5 个节点含电源）" },
  { syntax: "E1 out 0 inp inn 100", desc: "压控电压源（增益）" },
  { syntax: "G1 out 0 inp inn 1m", desc: "压控电流源（跨导）" },
  { syntax: ".tran 10u 5m", desc: "瞬态分析：步长 终止时间" },
  { syntax: ".dc V1 0 5 0.1", desc: "直流扫描：源 起始 终止 步长" },
  { syntax: ".ac dec 20 1 1meg", desc: "交流分析：dec/oct/lin 每十倍频点数 起始 终止" },
  { syntax: ".op", desc: "直流工作点" },
];
