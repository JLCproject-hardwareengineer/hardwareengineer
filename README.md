# HardwareEngineer 使用说明
#嘉立创EDA AI生态热身赛
> 说一句大白话需求（例如「做一个 ATmega328P 最小系统板，双层绿色板，60×45mm，带 EEPROM」），自动选真实立创料号、生成电路、布局布线、DRC 检查，最后导出 Gerber / BOM / 贴片坐标 / 3D 模型。
>
> 演示视频：<https://www.bilibili.com/video/BV15WSszqERh/>

## 一、能做什么

- **一句话建板**：需求解析 → 选真实立创料号 → 网表 → 布局 → 自动布线 → DRC → 2D/3D → 导出，一条流水线跑完。
- **多层板**：2 / 4 / 6 / 8 层，内层参与真实走线，Gerber 输出 GTL + G1..Gn + GBL。
- **19 种布线策略**：`fast` / `balanced` / `quality` / `dense` / `lowvia` / `length` / `extreme` / `power` / `manhattan` / `lowbend` / `negotiated` / `evolution` / `tabu` / `aco` / `rl` / `ils` / `swarm` / `beam` / `hybrid`；另有 8 种排序优化器（退火、进化、禁忌、蚁群、强化学习、ILS、粒子群、束搜索）。
- **122 个工具**：元件目录、47 个电路/工程计算器、31 个仿真工具、自定义封装 10 个、PCB/BOM 工具（含拼板 `pcb_panelize`）、检索、AI 推理等。
- **自定义封装与引脚修改**：12 类参数化模板（QFP/QFN/SOP/TSSOP/SOT/DIP/排针/BGA/TO-220 等），可逐个增删改焊盘、引脚名 label、焊盘形状/钻孔/层，导入导出 KiCad `.kicad_mod`；应用到元件时按脚号或 label 自动保留网络。支持批量 CSV 引脚映射导入、引脚重命名、网络重命名与恢复原始封装。
- **超全仿真能力**：SPICE 电路仿真（含 K 互感、S 压控开关、B 行为源、`.model` 参数覆盖、TC 温漂）+ 10 类高级分析（噪声、传递函数、温度扫描、灵敏度、功耗、相位/增益裕度、眼图、群时延、阻抗、极限角）+ 蒙特卡洛/傅里叶 + 数字门逻辑（真值表/触发器时序）+ Verilog RTL + 系统仿真（Buck/Boost、热瞬态、电池放电、PID、直流电机）。
- **引脚 / 封装可视化编辑**：在网页上查看每个焊盘，拖动、增删、重命名、改网络、移动元件、恢复原始封装。
- **真实元件库**：7,295,367 条料号（按需下载）、硬件百科、嘉立创实时报价与下单链接、3D 预览与装配视频。
- **76 家模型厂商**可配置；不编造料号、库存、价格或 DRC 结果。

## 二、先配 API Key（强制门禁）

**没有配置任何模型 API Key 时，所有生成 / 仿真 / 工具 / 布线 / 导出 / 推理 / 流程 / AI Lab 接口一律返回 `403 api_key_required`**（直接调用工具也会被拦）。只保留健康检查、Key 配置、只读目录 / 百科 / 列表等接口，方便页面展示锁定状态。

配置任意一个 Key 即可解锁全部功能：

- 网页：AI Lab 的「Key 配置」页（`/lab?tab=keys`），或工作台「厂商」标签；
- 环境变量：如 `DEEPSEEK_API_KEY`、`OPENAI_API_KEY` 等。

## 三、快速开始

**一键启动（Windows）**：双击 `hardware-agent-console/start-studio.bat`，脚本会检查 `.venv`、必要时打包前端并启动服务。

**手动启动**（在项目根目录执行）：

```bash
cd hardware-agent-console/backend
../../.venv/Scripts/python.exe -m uvicorn studio_server:app --host 127.0.0.1 --port 8010
```

**打开网页**：

| 地址 | 用途 |
| --- | --- |
| <http://127.0.0.1:8010/> | 主界面 Hub：生成流程、芯片库、硬件百科、下单 |
| <http://127.0.0.1:8010/studio> | Studio：画板子、看 2D/3D、改引脚、DRC、导出 |
| <http://127.0.0.1:8010/wb> | 工作台：仿真、工具、推理、流程、Agent |
| <http://127.0.0.1:8010/lab> | AI Lab：Key 配置、探索/编排、RTL、HIL、多智能体 |
| <http://127.0.0.1:8010/opencode> | 逐个方框生成 |

**新电脑从零部署**：

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r hardware-agent-console/backend/requirements.txt
```

前端已打包在 `hardware-agent-console/frontend/dist`，可直接使用；只有改了 `frontend/src/` 才需要：

```bash
cd hardware-agent-console/frontend
npm install
npm run build   # 类型检查 + 打包
npm test        # 前端单元测试
```

芯片库未随代码打包，首次启动后到首页「芯片库」标签点击「硬件库按需下载」即可（下载完自动加载，无需重启）。

## 四、三个项目实例

以下三个需求可以直接粘贴到 Studio 的需求框里生成（也可以在 `/wb` 的流程或 API 里用同一句话）。生成后都能看 2D/3D、跑 DRC、进引脚编辑、下载 Gerber / BOM / CPL、打包工程。

### 实例 1：ATmega328P 最小系统（2 层，入门）

> ATmega328P 最小系统板，双层绿色板，60x45mm，带 3 颗 LED、晶振、按键、排针，USB-C 供电，EEPROM 存储

- 建议层数：2 层；布线策略：`balanced` 或 `quality`。
- 看点：完整走通「需求 → 选料 → 布线 → DRC → 导出」全流程，板子小、生成快。
- 可改：进「引脚编辑」把 LED / 按键换到别的 GPIO，或改焊盘尺寸后再重新布线。

### 实例 2：RP2040 全接口开发板（4 层，外设丰富）

> RP2040 开发板 100x70mm 四层黑色沉金，原生 USB，CAN 总线、RS485、OLED、TF卡、INA219 电流检测、8个测试点，质量优先布线

- 建议层数：4 层；布线策略：`quality`。
- 看点：RP2040 参考设计（QSPI Flash、BOOTSEL、SWD、USB 27Ω 电阻、CORE 去耦）、CAN（TJA1050）、RS485（SP3485）、OLED、TF 卡、INA219、8 个测试点（测试点不进 BOM / CPL）。
- 可改：用 `pin_map` 或引脚编辑指定引脚（如 `I2C_SDA=PB5`），系统会保护冲突。

### 实例 3：工业以太网 CAN 六层控制板（6 层，综合难度）

> 全功能复杂 STM32F103 工业控制板 130x90mm，六层板，CAN总线、RS485、以太网 W5500、TP4056 锂电充电、DRV8833 电机驱动、INA219、GPS、DC输入、12个测试点

- 建议层数：6 层；布线策略：`manhattan` 或 `quality`。
- 看点：工业接口一次配齐（CAN、RS485、W5500 以太网、锂电充电、电机驱动、电流检测、GPS、DC 输入），六层板叠层自动生成，12 个测试点。
- 提示：板子大、网络多，生成时间更长；高密度大板可能仍有少量未布通连接（DRC 和汇总会如实列出，不会隐瞒）。

## 五、工具分类（共 122 个）

| 分组 | 数量 | 内容 |
| --- | --- | --- |
| catalog | 6 | 元件搜索、详情、替代料、价格、库存等 |
| calc | 47 | 欧姆定律、分压、RC/LC、LDO、Buck/Boost、MOSFET、dB、UART/CAN、阻抗匹配 L 网络、巴特沃斯滤波、安规爬电距离、TVS 选型、超级电容备电、散热风扇等 |
| pcb | 9 | 层叠、阻抗、线宽、DRC 规则、拼板 `pcb_panelize`、封装应用到板等 |
| bom | 6 | BOM 统计、分组 `bom_group`、对比 `bom_compare` 等 |
| sim | 31 | 直流/瞬态/AC、噪声、稳定性、眼图、灵敏度、极限角、逻辑、Verilog、Buck/热/电池/PID/电机等 |
| footprint | 10 | 参数模板、自定义封装增删改存、焊盘批量修改、DFM 检查、KiCad 导入导出 |
| research | 3 | 联网检索等 |
| ai | 4 | 推理、方案生成等 |
| legacy | 2 | 旧版兼容工具 |
| system | 4 | 总览、健康检查等 |

查看完整清单：`GET /api/wb/tools`（无需 Key），或运行 `POST /api/wb/tools/{name}/run`（需要 Key）。

## 六、常用接口速查

| 操作 | 接口 |
| --- | --- |
| 健康检查 | `GET /api/wb/health`、`GET /api/studio/health`、`GET /api/lab/overview` |
| 查看 / 保存 Key | `GET/PUT /api/lab/agents/config`、`GET/POST /api/wb/providers` |
| 新建板子 | `POST /api/studio/projects` |
| 重新布线 / 改引脚 / DRC | `POST /api/studio/projects/{id}/reroute`、`/pins`、`/drc` |
| 自定义封装 / KiCad 导入导出 | `GET/POST /api/studio/footprints`、`/api/studio/footprints/template`、`/import`、`/export` |
| 应用自定义封装 / 批量引脚映射 | `POST /api/studio/projects/{id}/footprint`、`/pin-map` |
| 下载制造文件 | `GET /api/studio/projects/{id}/download/{kind}` |
| 跑工具 | `POST /api/wb/tools/{name}/run` |
| 仿真 | `POST /api/wb/sim/run`、`/monte-carlo`、`/fourier`、`/svg`、`/noise`、`/stability`、`/eye`、`/corner`、`/logic`、`/verilog`、`/system` |
| 流程 | `POST /api/wb/flows`、`POST /api/wb/flows/{id}/next` |
| 多智能体 / 编排 | `POST /api/lab/multi-agent/run`、`POST /api/lab/orchestrate` |

> 上表中除健康检查、Key 配置和只读清单外，未配置 Key 时全部返回 `403 api_key_required`。

## 七、测试与已知限制

- 后端：`pytest` 共 **116 个测试全部通过**（含门禁、自定义封装/KiCad 导入导出、扩展仿真与数值断言）。
- 前端：`tsc --noEmit` 0 错误，Vitest **11 个文件 79 个测试通过**，`npm run build` 通过。
- 已知限制：① 高密度大板可能仍有少量未布通连接，结果如实报告；② 引脚编辑选「不重新布线」时旧走线不会自动更新，需要再点一次重新布线；③ 拖动焊盘不会自动推挤其它焊盘，靠 DRC 检查；④ 引脚名叠加仅对 ≤24 焊盘的元件显示；⑤ 不编造料号 / 库存 / 价格 / DRC 结果。

## 八、更新记录（简要）

- **2026-12-26（自定义封装与扩展仿真）**：新增自定义封装库、12 类参数化模板、KiCad 导入导出、封装替换网络映射、批量引脚映射 CSV 导入与引脚/网络重命名；新增噪声/稳定性/眼图等 10 类高级分析、K/S/B 器件与 `.model` 覆盖、数字门逻辑与 Verilog RTL 仿真、电源/热/电池/PID/电机系统仿真；新增 41 个工具（共 122 个），全部纳入 API Key 门禁。
- **2026-12-26**：严格全局 API Key 门禁（未配置 Key 全部 403）；新增 17 个工具（14 个计算器 + 拼板 + BOM 分组/对比），共 81 个；前端工作台与 AI Lab 全面锁定提示。
- **2026-12-25**：RP2040 全接口参考设计 + 12 类外设；布局焊盘级 HPWL 退火、差分对与后处理布线；引脚/封装可视化编辑；前端 TypeScript 改版与深/浅主题。
- **2026-12-24**：支持 2/4/6/8 层多层板；布线策略扩充到 19 种；76 家模型厂商。
- 更早：删除全部示例项目实例，改为纯需求生成；建板 API Key 门禁；硬件库改为按需下载。

## 九、目录结构

```text
hardwareengineer/
├─ hardware-agent-console/
│  ├─ backend/        # FastAPI 后端（studio_server.py、app/workbench、app/studio、tests）
│  ├─ frontend/       # TypeScript + React 前端（dist 已打包）
│  └─ scripts/        # 辅助脚本
├─ .venv/             # Python 虚拟环境（依赖装在这里）
└─ README.md
```
 #嘉立创EDA AI生态热身赛
