# hw-audit 3.1

**HardwareEngineer 许愿式 AI 硬件 Agent · 石头图标 · 基于 OpenCode 开源框架/输入框 · 嘉立创 EDA 全链路**

输入一句话或上传规格文件 → 自动研究文档 → 选择电路引擎 → 生成 `.eprj3` 原理图/PCB → 在真实嘉立创 EDA 中
导入、自动布线、DRC → 导出 BOM / Gerber / STEP / OBJ / 3D 预览 → 打开元件购买页。审计、修复、知识库、文档检索和
离线文件检查仍然可用。

<img src="packaging/icon-preview.png" width="96" alt="HardwareEngineer stone icon">

## 3.1 新增

| 能力 | 入口 |
| --- | --- |
| **石头图标**：应用/EXE/窗口图标改为一块带电路纹路的石头 | 资源管理器查看 `hw-audit.exe` |
| **许愿式一条龙**：一句话/文件 → 研究 → 引擎 → 工程 → 分析 → 真实 JLC 导入/布线/DRC → 3D/BOM/购买 URL | `hw-audit wish "..."` |
| **文件上传生成电路**：PDF / DOCX / MD / TXT / JSON / CSV / TSV 规格或 BOM | `hw-audit wish --file spec.pdf` |
| **14 个 API-key 模型供应商**：OpenRouter/Groq/Mistral/SiliconFlow/Together/xAI/OpenAI + 原有 7 个 | `hw-audit model catalog --free` |
| **免费模型预设**：OpenRouter/Groq/Mistral 免费层，仍使用你自己的 API key | `model catalog --free` |
| **7 种模式 + 20 项设置**：wish/fast/balanced/deep/manufacture/offline/debug | `hw-audit settings modes` |
| **自动上网/文档研究**：本地 JLC 文档 + Stack Exchange + GitHub；失败降级，不编造 | `hw-audit research "..."` |
| **更全 JLC MCP 工具**：构建、3D、购买、任意 CLI/API、文档搜索、wish | `hw-audit mcp` |
| **HardwareEngineer 单一输入框**：EXE 直接打开定制 OpenCode TUI | 双击 `hw-audit.exe` |
| **OpenCode 源码融合/无 npm**：源码编译的 runtime 嵌入 EXE | `opencode-dev/opencode-dev` |
| **8 个电路引擎**：5 个真实 JLC DRC 通过 + 3 个复杂实验引擎 | `hw-audit engine list` |
| **嘉立创 EDA CLI 全量集成**：真实安装的 `lceda-pro` / `easyeda-pro`，会话、`invoke`、`doc`、`format validate`、MCP | `hw-audit jlc ...` |
| **真实工程流水线**：打开工程 → `importChanges` → 自动布线 → 原理图/PCB DRC → BOM/网表/Gerber/PnP/STEP/OBJ/3D 预览 | `hw-audit jlc build <project>` |
| **元件购买**：从嘉立创 BOM 下单服务取得 URL 并打开 | `hw-audit jlc purchase <project>` |
| **电路/芯片分类体系**：信号、功能、集成度、工艺、应用场景、芯片门类 | `hw-audit taxonomy` |
| **全部嘉立创 API 文档**：从已安装客户端同步 728 个 API 类型 + 199 个格式类型；可按类按方法查询 | `hw-audit jlc docs sync\|search\|show` |
| **任意嘉立创 API / CLI**：`jlc api`、`jlc cli`、`jlc mcp` | 任意透传 |
| **全网开源项目检索**：GitHub 实时搜索，按时间/星标排序 | `hw-audit jlc github <query>` |
| **多语言**：中文、英文、日文、韩文及其他语言由模型理解；硬件 Agent 强制用用户语言回答 | OpenCode + `hardware-engineer` agent |
| **MCP 工具服务器**：审计、修复、引擎、JLC 构建全部暴露给 Agent | `hw-audit mcp` |

旧的 Web IDE 入口已移除；Web 代码只保留用于旧 API 测试。

## 快速开始

示例工程：[`examples/`](examples/README.md)（8 个：LED、RC、LDO、与门、比较器、运放、555、595；LDO 含真实 3D/STEP/Gerber 产物）。

```powershell
python -m pip install -e .
python -m pip install -e ".[dev]"

# 1) 配置模型（14 个供应商，免费层也用你自己的 API key）
hw-audit model catalog --free
hw-audit model setup --provider openrouter --model "meta-llama/llama-3.3-70b-instruct:free" --api-key sk-...

# 2) 许愿式一条龙（研究 → 电路 → 真实 JLCEDA 布线与 DRC → 3D/BOM/购买 URL）
hw-audit wish "做一个 5V 转 3.3V、300mA 的传感器板电源，带 LDO 和 3D 模型" --build

# 上传规格文件
hw-audit wish --file spec.pdf --build

# 3) 双击 EXE 或运行此命令，直接进入 HardwareEngineer 输入框（无需 npm）
hw-audit opencode
```

打包版 EXE 内嵌了 MIT 许可的 OpenCode Windows runtime，直接双击 `hw-audit.exe` 或运行 `hw-audit opencode` 就会进入 OpenCode 输入框，**不需要安装 npm 包**。源码运行时若没有本地 runtime，默认不会自动下载；只有显式加 `--allow-npx` 才允许使用 npx。没有模型密钥时仍可使用 `hw-audit studio` / `hw-audit shell` / 文件审计。运行时许可证见 `packaging/vendor/OPENCODE-LICENSE.txt`。

## OpenCode 主界面

```powershell
hw-audit opencode                 # 打开真实 OpenCode TUI（输入框）
hw-audit opencode --config        # 只写配置并显示路径
hw-audit opencode --mcp-list      # 让 OpenCode 报告两个 MCP 服务器的连接状态
hw-audit opencode --run "用 5V 生成一个 LED 电路并检查" --model opencode/deepseek-v4.1-flash-free
```

`hw-audit opencode` 会写入：

- `.opencode/opencode.json`：MCP 服务器 `hw-audit` + `jlc`；从 `hw-audit model` 生成 provider；
- `AGENTS.md`：硬件工程师系统提示，要求调用 `circuit_*` / `jlc_*` / `hw_audit_*` 工具、用用户语言回答、
  写操作必须 `confirm=true`、不得伪造 DRC/3D/库存结果。

MCP 服务器：

| 名称 | 命令 | 提供 |
| --- | --- | --- |
| `hw-audit` | `hw-audit mcp --workspace <dir>` | 电路引擎、审计、修复、LED、图、知识库、JLC 构建 |
| `jlc` | `lceda-pro --mcp stdio` | 嘉立创官方 CLI 的全部命令/API/MCP 工具 |

实测（OpenCode 1.19.6）：`mcp list` 显示两个服务器均 `connected`；OpenCode agent 成功调用
`circuit_engines` MCP 工具并返回引擎列表。

模型配置使用 `{env:HW_AUDIT_<PROVIDER>_API_KEY}` 占位符，密钥不写进 `opencode.json`；启动器会把
`.hw-audit/secrets.json` 中的密钥注入子进程环境。Provider 使用 OpenAI-compatible 接口，已实测 OpenCode 能列出
`deepseek/deepseek-chat`。

## 电路引擎

```powershell
hw-audit taxonomy                          # 模拟/数字/混合、功能、集成度、工艺、应用、芯片门类
hw-audit engine list
hw-audit engine generate "5V RC low-pass filter" --out projects --build
hw-audit engine generate "3.3V LDO" --engine analog.ldo --build --purchase
hw-audit engine generate "LM393 comparator" --engine mixed.comparator --build
```

当前 **5 个已量产验证 + 3 个复杂实验** 的引擎：

| Engine | 类别 | 状态 | 内容 |
| --- | --- | --- | --- |
| `analog.led` | analog | ready | 限流电阻 + LED，支持串联/并联/多颗 |
| `analog.rc_lowpass` | analog | ready | 一阶 RC 低通，1 kΩ / 100 nF |
| `analog.ldo` | analog | ready | AMS1117 5 V → 3.3 V，输入/输出电容 |
| `digital.and` | digital | ready | 74LVC1G08 与门 + LED |
| `mixed.comparator` | mixed | ready | LM393 比较器 + 10k/10k 基准 + 回差/上拉 + LED |
| `analog.opamp_noninv` | analog | experimental | LM358 同相放大，G=11，反馈/去耦/指示 |
| `analog.ne555_astable` | analog | experimental | NE555 无稳态振荡 + LED |
| `digital.shift_register` | digital | experimental | 74HC595 串入并出，4 路 LED，SER/SRCLK/RCLK |

`ready` 引擎已通过真实 `lceda-pro` 的 `importChanges` → 自动布线 → 原理图/PCB DRC → BOM/网表/Gerber/PnP/STEP/
OBJ/3D 预览；`experimental` 引擎已通过本项目 `crosscheck` 和 EasyEDA 格式校验，但复杂原理图的真实 JLC
netlist/DRC 仍需工程师复核，Agent 不会把它们描述成已量产验证。

每个引擎输出确定性 `hw-audit.circuit/v1` 设计（元件、引脚网络、导线、PCB 封装/焊盘、BOM），并经过：

- 本项目 `crosscheck`：0 findings；
- EasyEDA 格式校验 `validate.js`：0 errors；
- `ready` 引擎额外经过真实 `lceda-pro` 的 `importChanges` → 自动布线 → 原理图/PCB DRC → BOM/网表/Gerber/
  PnP/STEP/OBJ/3D 预览。

分类体系覆盖：信号域 analog/digital/mixed；功能放大、振荡、滤波、电源转换、接口驱动、存储与逻辑；
SSI→ULSI/SoC/SiP/Chiplet；双极/CMOS/BiCMOS/厚膜/薄膜；消费/工业/汽车/医疗/军工；CPU/GPU/MCU/DSP/NPU/FPGA/
ASIC、SRAM/DRAM/Flash、运放/ADC/DAC/LDO/DC-DC/PMIC、RFIC/PA/LNA/SAW/BAW、CIS/CCD/MEMS、LED/显示/硅光、
USB/PCIe/HDMI/时钟、SoC/SiP/Chiplet。**分类是完整词表，引擎目前为 5 个 ready + 3 个 experimental；不会把未实现的说成已实现。**

LLM 路由：`--ai` 时模型只能从引擎 ID 枚举中选择；失败/离线自动回退关键词路由。模型不生成电路记录、不执行代码。

## 嘉立创 EDA 全链路

已安装 **JLCEDA Pro 4.1.123**，以下命令均已在本机真实执行。

```powershell
hw-audit jlc doctor
hw-audit jlc sessions
hw-audit jlc open .\MyProject --visible
hw-audit jlc build .\MyProject --purchase
hw-audit jlc build .\MyProject --no-route --keep
hw-audit jlc 3d .\MyProject --open
hw-audit jlc purchase .\MyProject
```

`jlc build` 实际执行：

1. `open --path <index>.eprj3 --headless true` 打开真实编辑器会话；
2. 打开原理图页，导出 BOM CSV、JLCEDA 网表、原理图 PNG，取得元件下单 URL；
3. 打开 PCB，`pcb_Document.importChanges(schUuid, true)` 同步原理图；
4. `pcb_Document.autoRouting({layers:[1,2]})` 自动布线（可 `--no-route` 关闭）；
5. `pcb_Drc.checkDetailed` 及原理图 DRC；
6. 导出 Gerber ZIP、Pick-and-Place CSV、STEP、OBJ、PCB PNG；
7. `openPcb3DPreview` + `getCurrentRenderedAreaImage` 保存真实 3D 预览；
8. 关闭/保留会话，写 `.hw-audit/jlc/build.json`。

产物目录：

```text
<project>/.hw-audit/jlc/
  bom.csv  netlist.net  schematic.png  pcb.png
  gerber.zip  pick-and-place.csv
  board.step  board.obj  preview-3d.png
  order-url.txt  build.json
```

实测 LED、RC、LDO、数字与门、比较器：原理图/PCB DRC `passed`；自动布线按网络报告（RC/LDO/比较器 3/3、7/7，LED 已有手工走线），STEP/OBJ/3D PNG 与元件下单 URL 全部生成。

## 嘉立创 API / 文档 / CLI / MCP

```powershell
# 所有 API / 格式类型（728 + 199）
hw-audit jlc docs sync
hw-audit jlc docs search "createBoard"
hw-audit jlc docs show DMT_Board --kind api
hw-audit jlc docs show TPcbPad --kind format

# 任意 API 方法（需要 live session 和 --confirm）
hw-audit jlc api --session <sid> --class-name DMT_Project --method getCurrentProjectInfo --confirm

# 任意 CLI 命令原样透传
hw-audit jlc cli -- --help
hw-audit jlc cli -- doc api --class-name SCH_Drc

# 官方 MCP（stdio）
hw-audit jlc mcp
```

`jlc docs sync` 缓存 API/格式 surface（类型名+说明）；`--full` 会逐个类型抓取完整方法/字段，可能耗时数分钟。
`jlc docs show` 对单个类型实时读取，始终以已安装客户端为准。已确认 surface：**728 API types / 199 format types**。

## 3D 与购买

- 3D 预览 PNG 由真实嘉立创 EDA WebGPU/CPU 3D 引擎渲染（`openPcb3DPreview` + 画布截图）。
- STEP/OBJ 由 `pcb_ManufactureData.get3DFile` 导出，可用于机械/外壳。
- `jlc purchase` 读取 `getComponentsOrderUrl()` 返回的嘉立创 BOM 下单 URL 并打开；BOM 的 MPN/LCSC 仍为 `TBD`
  时无法完成真实下单，需要先在工程库中选型。

## 审计 / 检查 / 修复（保留）

```powershell
hw-audit check .\MyProject --bom .\MyProject\bom.csv
hw-audit fix .\MyProject --bom .\MyProject\bom.csv --confirm
hw-audit scan .\MyProject --source file
hw-audit crosscheck .\MyProject --source file --bom .\MyProject\bom.csv
```

`check` 覆盖环境、模型、桥接、工程、结构扫描、原理图↔PCB↔BOM↔变体核对、生成电路意图、可选 DRC。
`fix` 以原理图为意图，只自动修 PCB 焊盘网络、错误 NC 连接和 BOM 字段；带回读、复验、回滚和事务日志。
所有写操作默认 dry-run，必须 `--confirm`。

## 多语言

模型侧支持任意语言；`AGENTS.md` 明确要求“用用户的语言回答”。输入示例：

```text
用 5V 做一个红色 LED，限流 10mA，并在嘉立创里检查
Make a 3.3 V LDO from 5 V and export the 3D model.
5Vで赤色LEDの回路を作って、基板を確認して
5V 빨간 LED 회로를 만들고 3D로 확인해 줘
```

CLI 内置界面仍提供中文/英文文案；OpenCode TUI 的菜单语言由 OpenCode 自身决定。

## 验证结果（本机）

- **281 个 pytest 测试全部通过**；
- 8 个引擎工程：`crosscheck` 0 findings，Node 格式校验 0 errors；其中 5 个 ready 引擎通过真实 JLC DRC；
- 许愿式一条龙：`wish "5V RC low-pass" --build` 生成工程、分析、真实 JLC 布线 3/3、DRC `passed`、3D/STEP/OBJ/
  Gerber/下单 URL 全部返回；文件上传（MD/JSON/CSV）已验证；
- 真实 JLCEDA 4.1.123：
  - LED：BOM/网表/原理图 PNG/Gerber/PnP/STEP/OBJ/3D PNG/下单 URL 全部生成，DRC `passed`；
  - LDO：`importChanges` + 自动布线 3/3 + DRC `passed`，3D/STEP/OBJ/下单 URL 全部生成；
- 定制 OpenCode runtime `2.4.4-hardware.2`：
  - `mcp list` 显示 `hw-audit` 和 `jlc` 均 `connected`；
  - `debug agents` 加载 `hardware-engineer` primary agent；
  - 内嵌 runtime 启动、无 npm 依赖已验证；
- 14 个模型供应商/免费模型目录、7 种模式、20 项设置；
- JLC 文档 surface：728 API types / 199 format types；
- 自动研究：JLC 文档缓存、Stack Exchange、GitHub 均返回可引用结果；
- GitHub 实时检索：`easyeda` 返回 1500+ 仓库，可按更新时间/星标排序。

## 限制与诚实说明

- **不是所有类别都已有专用引擎**。分类词表覆盖完整；当前 8 个引擎（5 个 ready + 3 个 experimental），其余为后续工作，不会伪造。
- **仿真不是 SPICE**。wish 的 `simulation` 是解析计算（截止频率、LDO 余量、运放增益、555 频率、比较器阈值），
  不做 SPICE/EMC/热/寿命签核。
- **文件上传**：PDF/DOCX/MD/TXT/JSON/CSV/TSV；没有内置 OCR，图片规格会被拒绝。
- **自动研究**依赖网络；离线模式降级到本地 JLC 文档/知识库，不编造搜索结果。
- **自动化程度**：引擎生成原理图/PCB 封装与网络；DRC 通过依赖官方 `importChanges` + 自动布线 + DRC。复杂
  电路（高速、射频、电源环路、EMC、热设计）仍需工程师复核。
- **BOM 选型**：生成工程 MPN/LCSC 为 `TBD`；没有实时库存/价格时不会编造。`jlc purchase` 只有在工程 BOM
  完整且嘉立创返回 URL 时才可下单。
- **文档全量缓存**：`jlc docs sync --full` 逐类型调用，耗时且受客户端稳定性影响；默认 surface 已含全部类型名，
  详细方法可用 `jlc docs show` 实时读取。没有把嘉立创文档复制进仓库再分发。
- **开源项目**：`jlc github` 是实时搜索，不把“所有项目”静态打包；离线时不可用。
- **OpenCode**：通过 `npx` 或本机安装使用，不随 EXE 内置（约 100 MB 级二进制）；离线且未安装时请用内置
  `studio` / `shell`。
- **未验证**：其它 EasyEDA 版本、在线版、未安装客户端的机器、真实下单付款流程、生产级 DRC/DFM 签核。

## 中文快速开始

```powershell
# 安装
pip install -e .

# 配置模型
hw-audit model setup

# OpenCode 主界面（输入框）
hw-audit opencode

# 生成 + 真实嘉立创构建 + 3D + 购买页
hw-audit engine generate "5V 红色 LED 10mA" --build --purchase
hw-audit jlc build .\projects\ANALOG_LDO_3V3
hw-audit jlc 3d .\projects\ANALOG_LDO_3V3 --open
```

一句话：**模拟处理连续量、数字处理 0/1、混合信号做桥梁；芯片按计算、存储、供电与信号调理、无线收发、感知、
连接、光电转换分工。** hw-audit 3.1 把这句话变成了许愿式硬件 Agent、可执行引擎注册表、真实 EDA 流水线和可审计的
CLI/MCP 工具。

## 文档

- [许愿式工作流](docs/WISH.md)
- [设置与模式](docs/SETTINGS.md)
- [CLI 参考](docs/CLI.md)
- [模型框架](docs/MODELS.md)
- [JLCEDA 集成](docs/JLC.md)
- [电路引擎与分类](docs/ENGINES.md)
- [OpenCode 集成](docs/OPENCODE.md)
- [LED 生成器](docs/LED.md)

## License

Apache-2.0. 引用的 EasyEDA 格式工具链为 MIT；详见 `hw_audit/data/easyeda/README.md`。




