# HardwareEngineer 使用说明与三个项目实例讲解

> 这份文档就干两件事：**第一，手把手告诉你这个程序怎么用**（怎么启动、网页每个标签干什么、仿真网表怎么写、命令行怎么敲、接口怎么调）；**第二，把三个项目实例完整讲一遍**（需求、电路、元件、布线、DRC、怎么照着做新的）。全中文、大白话，所有命令和数字都来自真实代码与真实运行结果，没编。
>
> B 站视频链接：<https://www.bilibili.com/video/BV15WSszqERh/>

---

## 目录

- [一、这个程序是什么（一段话）](#一这个程序是什么（一段话）)
- [二、怎么启动这个程序](#二怎么启动这个程序)
  - [2.1 最快的方式：一键脚本](#21-最快的方式一键脚本)
  - [2.2 手动启动后端（推荐，能看清日志）](#22-手动启动后端（推荐能看清日志）)
  - [2.3 启动后怎么验证确实跑起来了](#23-启动后怎么验证确实跑起来了)
  - [2.4 改了前端代码怎么重新构建](#24-改了前端代码怎么重新构建)
  - [2.5 怎么关掉程序](#25-怎么关掉程序)
  - [2.6 全新电脑从零搭环境（第一次部署）](#26-全新电脑从零搭环境（第一次部署）)
  - [2.7 环境变量与本地数据文件全表](#27-环境变量与本地数据文件全表)
- [三、网页界面怎么用（详细到每个按钮）](#三网页界面怎么用（详细到每个按钮）)
  - [3.1 主界面 `/`（Hub）：三种模式、四个标签](#31-主界面-（hub）三种模式四个标签)
  - [3.2 OpenCode 界面 `/opencode`：逐个方框生成](#32-opencode-界面-opencode逐个方框生成)
  - [3.3 Studio 界面 `/studio`：画板子、看 3D、改线、导出](#33-studio-界面-studio画板子看-3d改线导出)
  - [3.4 老工作台 `/wb` 和工作流 `/workflows`](#34-老工作台-wb-和工作流-workflows)
  - [3.5 两个「方框流」界面每一步到底调了什么](#35-两个「方框流」界面每一步到底调了什么)
  - [3.6 `/wb` 工作台里的 12 个一键仿真预设](#36-wb-工作台里的-12-个一键仿真预设)
  - [3.7 硬件百科 15 条词条速查表](#37-硬件百科-15-条词条速查表)
  - [3.8 Studio 界面能下载哪些文件（12 种 `kind`）](#38-studio-界面能下载哪些文件（12-种-kind）)
- [四、命令行怎么用（CLI）](#四命令行怎么用（cli）)
  - [4.1 两种方式：交互式控制台、直接敲命令](#41-两种方式交互式控制台直接敲命令)
  - [4.2 常用命令速查表](#42-常用命令速查表)
  - [4.3 电路仿真怎么写网表（含实测例子）](#43-电路仿真怎么写网表（含实测例子）)
  - [4.4 CLI 进阶：直参子命令与交互命令的区别（重要，少踩坑）](#44-cli-进阶直参子命令与交互命令的区别（重要少踩坑）)
- [五、接口（API）怎么用：可以直接用 Python 调](#五接口（api）怎么用可以直接用-python-调)
  - [5.1 元件库与实时报价接口](#51-元件库与实时报价接口)
  - [5.2 仿真接口（已实测能跑通）](#52-仿真接口（已实测能跑通）)
  - [5.3 需求解析与生成接口](#53-需求解析与生成接口)
  - [5.4 POST 接口请求体字段全解（Pydantic 模型）](#54-post-接口请求体字段全解（pydantic-模型）)
  - [5.5 `/api/wb` 全部接口清单（Workbench 路由，共 48 个）](#55-apiwb-全部接口清单（workbench-路由共-48-个）)
  - [5.6 `/api/studio` 全部接口清单（Studio 路由，共 36 个）](#56-apistudio-全部接口清单（studio-路由共-36-个）)
  - [5.7 直接能跑的 Python 端到端脚本](#57-直接能跑的-python-端到端脚本)
- [六、三个项目实例完整讲解](#六三个项目实例完整讲解)
  - [6.1 三个实例是怎么被开发出来的（8 步流水线）](#61-三个实例是怎么被开发出来的（8-步流水线）)
  - [6.2 实例一：ATmega328P 最小系统板](#62-实例一atmega328p-最小系统板)
  - [6.3 实例二：I2C 温湿度采集板](#63-实例二i2c-温湿度采集板)
  - [6.4 实例三：WS2812 声光提示控制板](#64-实例三ws2812-声光提示控制板)
  - [6.5 三个实例的文件都在哪、各是什么用](#65-三个实例的文件都在哪各是什么用)
  - [6.6 自己照着做第四个项目的步骤](#66-自己照着做第四个项目的步骤)
  - [6.7 8 步流水线每一步的真实输入、输出与耗时陷阱（`flow.py` 源码级）](#67-8-步流水线每一步的真实输入输出与耗时陷阱（flowpy-源码级）)
  - [6.8 三个实例「需求 vs 实际」偏差的真正代码原因（查源码查到底了）](#68-三个实例「需求-vs-实际」偏差的真正代码原因（查源码查到底了）)
  - [6.9 三个实例的布线轮次与网络统计明细](#69-三个实例的布线轮次与网络统计明细)
- [七、数据与文件都在哪些目录](#七数据与文件都在哪些目录)
  - [7.1 运行时数据目录补充（不在仓库根目录但经常要找的）](#71-运行时数据目录补充（不在仓库根目录但经常要找的）)
- [八、常见问题（出问题先看这里）](#八常见问题（出问题先看这里）)
- [九、能做什么、不能做什么（老实说）](#九能做什么不能做什么（老实说）)
- [十、电路仿真引擎完全手册](#十电路仿真引擎完全手册)
  - [10.1 底层算法、模型与硬限制](#101-底层算法模型与硬限制)
  - [10.2 全部元件与电源波形写法](#102-全部元件与电源波形写法)
  - [10.3 四种分析指令与 `options` 覆盖](#103-四种分析指令与-options-覆盖)
  - [10.4 工程后缀与解析细节（`parse_value` 实测逻辑）](#104-工程后缀与解析细节（parsevalue-实测逻辑）)
  - [10.5 蒙特卡洛、傅里叶与 SVG 原理图](#105-蒙特卡洛傅里叶与-svg-原理图)
  - [10.6 12 个内置仿真预设网表全集（前端预设原样复制）](#106-12-个内置仿真预设网表全集（前端预设原样复制）)
- [十一、自动布线、DRC 规则与制造文件完全手册](#十一自动布线drc-规则与制造文件完全手册)
  - [11.1 自动布线器怎么工作的（`autorouter.py`）](#111-自动布线器怎么工作的（autorouterpy）)
  - [11.2 DRC 全部 16 种规则代码与阈值](#112-drc-全部-16-种规则代码与阈值)
  - [11.3 制造文件逐个格式细节](#113-制造文件逐个格式细节)
- [十二、元件库架构、内存控制与 146 个小文件](#十二元件库架构内存控制与-146-个小文件)
  - [12.1 分片库 `lcscat/1` 的真实结构](#121-分片库-lcscat1-的真实结构)
  - [12.2 为什么精确查询毫秒级、关键词搜索要 45 秒？](#122-为什么精确查询毫秒级关键词搜索要-45-秒)
  - [12.3 `lcsc-parts-7m/`：146 个小文件怎么用（每个 <1MB，总共 92.81MB）](#123-lcsc-parts-7m146-个小文件怎么用（每个-1mb总共-9281mb）)
  - [12.4 嘉立创实时接口与版权归属](#124-嘉立创实时接口与版权归属)
- [十三、66 个内置工具箱、32 家模型厂商与 MCP 接入](#十三66-个内置工具箱32-家模型厂商与-mcp-接入)
  - [13.1 66 个内置工具完整清单（按 9 大功能分组）](#131-66-个内置工具完整清单（按-9-大功能分组）)
  - [13.2 工具调用的三种方式](#132-工具调用的三种方式)
  - [13.3 32 家 AI 模型厂商完整列表（接大模型时用）](#133-32-家-ai-模型厂商完整列表（接大模型时用）)
  - [13.4 MCP（Model Context Protocol）接入方式](#134-mcp（model-context-protocol）接入方式)
- [十四、交付物、视频与文档索引](#十四交付物视频与文档索引)
  - [14.1 两个独立讲解视频 + B 站链接](#141-两个独立讲解视频--b-站链接)
  - [14.2 重新生成这些视频 / 小文件的脚本（都在 `hardware-agent-console/scripts/`）](#142-重新生成这些视频--小文件的脚本（都在-hardware-agent-consolescripts）)
- [附录：三个项目的完整 BOM 逐行数据](#附录三个项目的完整-bom-逐行数据)
  - [项目一：ATmega328P 最小系统板](#项目一atmega328p-最小系统板)
  - [项目二：I2C 温湿度采集板](#项目二i2c-温湿度采集板)
  - [项目三：WS2812 声光提示控制板](#项目三ws2812-声光提示控制板)

---

## 一、这个程序是什么（一段话）

HardwareEngineer 是一套自己从头写的硬件工程自动化系统：你给它一句大白话需求（比如「做一个 ATmega328P 最小系统板，双层绿色板，60×45mm，带 EEPROM」），它就按「需求解析 → 查资料 → 选真实立创料号 → 自动布线 → DRC 检查 → 立创匹配 → 导出制造文件」这条流水线，把一块电路板做到能导出 Gerber、BOM、贴片坐标、3D 模型的地步，还能在网页上查 729 万多个真实元件、跑自己手写的电路仿真、看 3D 和讲解视频、接嘉立创实时价格拿下单链接。它不编造料号、不藏 DRC 违规、不替你自动下单付款。

---

## 二、怎么启动这个程序

> **当前状态**：我已经把本地后端起好了，`http://127.0.0.1:8010` 现在正在运行（`/`、`/opencode`、`/studio`、`/wb`、`/workflows` 五个页面我都测过返回 200）。如果哪天关掉了、打不开，按下面任意一种方式重开就行。另外我顺手修了一个 bug：以前直接输入 `/opencode` 网址会 404（只能先从 `/` 点进去），现在后端已经把 `/opencode` 加进了 SPA 路由，直接打开也没问题了。

程序分两部分：**后端**（Python FastAPI，负责库、仿真、PCB 引擎、接口）和**前端**（TypeScript/React，已经打包好放在 `frontend/dist`，后端会直接把它吐给浏览器，所以日常用不用单独起前端开发服务器）。

### 2.1 最快的方式：一键脚本

在 Windows 上直接双击这个文件：

```text
hardware-agent-console\start-studio.bat
```

这个脚本会自动做三件事：
1. 检查 `hardwareengineer\.venv\Scripts\python.exe` 在不在，不在就报错提示；
2. 看 `frontend\dist\index.html` 在不在，不在就用 npm 打包前端；
3. 启动后端 `studio_server:app` 监听 `127.0.0.1:8010`，等健康检查通过后自动帮你打开浏览器。

相关环境变量（可选）：
- `PORT`：默认 `8010`，想换端口就设 `set PORT=8011` 再运行脚本；
- `STUDIO_REBUILD=1`：强制重新打包前端；
- `STUDIO_NO_BROWSER=1`：启动后不自动开浏览器（适合后台挂着）。

> 注意：`start-studio.bat` 打开的是 `http://127.0.0.1:8010/studio`。想看最新的 Hub 主界面，手动把地址改成 `http://127.0.0.1:8010/` 就行，两个地址都由同一个后端服务提供。

### 2.2 手动启动后端（推荐，能看清日志）

打开一个终端（PowerShell 或 bash 都行），执行：

```bash
cd C:/Users/appler/Desktop/lowmicrogravity/hardwareengineer/hardware-agent-console/backend

# 用仓库自带的虚拟环境（推荐，依赖都装好了）
../../.venv/Scripts/python.exe -m uvicorn studio_server:app --host 127.0.0.1 --port 8010
```

启动后你会看到类似这样的日志：

```text
INFO:     Started server process [...]
INFO:     Uvicorn running on http://127.0.0.1:8010 (Press CTRL+C to quit)
```

然后在浏览器里打开：

- **主界面（Hub，三模式 + 芯片库 + 百科 + 下单）**：<http://127.0.0.1:8010/>
- **Studio（PCB 开发工作台）**：<http://127.0.0.1:8010/studio>
- **OpenCode（逐个方框生成）**：<http://127.0.0.1:8010/opencode>

如果 `.venv` 里没有依赖，先装一次（只需要 fastapi / uvicorn / pydantic / httpx / pytest 这几个）：

```bash
../../.venv/Scripts/python.exe -m pip install -r requirements.txt
```

### 2.3 启动后怎么验证确实跑起来了

用浏览器或命令行访问这几个地址，能返回 JSON 就说明后端正常：

```bash
# 元件库总览（应返回 7,295,367 料号、94.23% 覆盖）
curl http://127.0.0.1:8010/api/wb/overview

# Studio 健康检查
curl http://127.0.0.1:8010/api/studio/health

# 按料号查元件
curl http://127.0.0.1:8010/api/wb/catalog/part/C8734
```

### 2.4 改了前端代码怎么重新构建

如果你改了 `frontend/src/` 里的 TypeScript 代码，要重新打包，后端才能给你新页面：

```bash
cd C:/Users/appler/Desktop/lowmicrogravity/hardwareengineer/hardware-agent-console/frontend
npm install        # 第一次装依赖时跑一次
npm run build      # 会先做 tsc 类型检查，再 vite build 打包到 dist/
```

打包完刷新浏览器即可（后端不用重启，它每次读磁盘上的 `dist`）。

### 2.5 怎么关掉程序

- 如果是你自己在终端手动起的：在那个终端按 **Ctrl + C**；
- 如果是 `start-studio.bat` 起的：关掉那个最小化的「Hardware Agent Studio Server」窗口；
- 强制按端口找进程（Windows）：`netstat -ano | findstr :8010` 找到 PID 后结束它。

---


### 2.6 全新电脑从零搭环境（第一次部署）

如果你换一台电脑、从零 clone 这个项目，按下面的顺序来：

1. **装 Python 3.10+ 并建虚拟环境**（在仓库根目录 `hardwareengineer/` 下）：
   ```bash
   python -m venv .venv
   .venv/Scripts/python.exe -m pip install --upgrade pip
   .venv/Scripts/python.exe -m pip install -r hardware-agent-console/backend/requirements.txt
   # 如果要仿真/视频，确保 numpy、Pillow 也在；视频配音另需 edge-tts，渲染 MP4 需要系统里有 ffmpeg
   .venv/Scripts/python.exe -m pip install numpy pillow edge-tts
   ```
2. **装 Node.js 18+ 并打包前端**：
   ```bash
   cd hardware-agent-console/frontend
   npm install
   npm run build
   ```
   `npm run build` 在 `package.json` 里对应的是 `tsc --noEmit && vite build`：先做 TypeScript 类型检查，有红字报错就不会打包；通过后才把产物输出到 `frontend/dist/`。
3. **起后端**：回到仓库根目录用 `start-studio.bat`，或按 2.2 手动 uvicorn。
4. **跑前端开发模式（只有改前端时才需要）**：
   ```bash
   cd hardware-agent-console/frontend
   npm run dev        # 起 Vite 开发服务器，改代码热更新
   npm run lint       # 只跑 tsc --noEmit 类型检查，不出包
   npm test           # 跑 vitest 单元测试（源码里带 Hub/OpenCode/Studio/Workbench/Store 的 .test 文件）
   ```

### 2.7 环境变量与本地数据文件全表

| 变量名 / 文件 | 作用 | 默认值 |
| --- | --- | --- |
| `HOST` | `start-studio.bat` 监听地址 | `127.0.0.1` |
| `PORT` | 后端端口 | `8010` |
| `STUDIO_REBUILD=1` | 启动 bat 时强制 `npm run build` 重新打包前端 | 不强制 |
| `STUDIO_NO_BROWSER=1` | 启动后不自动弹浏览器 | 自动打开 `/studio` |
| `WB_DATA_DIR` | 自定义 Workbench 数据根目录（工程、流程、缓存） | `backend/data/workbench` |
| `WB_CATALOG_DIR` | 自定义 `.lcs` 分片元件库目录 | `data/workbench/catalog` |
| `WB_STAGING_DB` | 自定义 staging SQLite 数据库路径 | `data/workbench/catalog_staging.sqlite3` |
| `WB_LEGACY_CLI_DIR` | 自定义旧版 `hw_audit-cli` 目录 | 自动向上找 `hw_audit-cli` |
| `WB_PROVIDERS_FILE` | 自定义模型厂商密钥保存文件路径 | 默认 providers 配置文件 |
| `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` 等 | 模型厂商 API Key（完整 32 家环境变量名见 13.3） | 空（不配 AI 也能用本地规则功能） |
| `JLC_APP_ID` / `JLC_APP_KEY` | 嘉立创 EDA CLI 凭据（`/api/studio/cli/config` 也可配） | 未配置时 `cli_mode` 显示 `cli_no_credentials` |

当前这台机器上两个最重要的目录绝对路径（代码里直接取出来的）：
- Workbench 数据目录：`C:\Users\appler\Desktop\lowmicrogravity\hardwareengineer\hardware-agent-console\backend\data\workbench`
- Studio 工程 JSON 存放目录：`C:\Users\appler\Desktop\lowmicrogravity\hardwareengineer\hardware-agent-console\backend\data\studio\runs`

> 关于 `/flow` 和「生成流程」：Studio 的 `POST /api/studio/projects` 是同步一口气把解析→设计→布线→DRC→3D 全跑完再返回；而 Workbench 的 `POST /api/wb/flows` + `/next` 是把 8 步拆开，一步一步推进，方便前端做一框一框的进度展示。它们的底层调用的是同一套 `prompt_parser`、`design`、`autorouter`、`drc`、`exporters` 函数。

---

## 三、网页界面怎么用（详细到每个按钮）

### 3.1 主界面 `/`（Hub）：三种模式、四个标签

地址：<http://127.0.0.1:8010/>。这是目前功能最全的主界面。

**右上角：模式切换（GUI / CUI / CLI）**
- **GUI 模式**：图形界面点选，点标签、点按钮操作；
- **CUI 模式**：就是「生成流程」那种一框一框填的大输入框走法；
- **CLI 模式**：切到命令行窗口，输入 `/search STM32`、`/quote C8734` 这类命令操作。

**四个标签，一个一个叫怎么用：**

#### 标签 1：生成流程（核心功能）
7 个大输入框，按顺序走：

| 第几框 | 干什么 | 你要做什么 | 结果 |
| --- | --- | --- | --- |
| 1 | 需求解析 | 用大白话写你要什么板子（尺寸、主控、颜色、外设） | 拆出结构化规格 |
| 2 | 元件检索 | 输入型号/关键词（框里已带默认值，可改） | 列出匹配的立创料号 |
| 3 | 电路计算 | 用默认公式参数（LDO 功耗、LED 限流等） | 算出功率/阻值/压差 |
| 4 | 电路仿真 | 框里有一段网表（可改） | 跑出节点电压/电流结果 |
| 5 | PCB 流程生成 | 确认需求，点生成 | 真跑自动布线，给出工程 |
| 6 | DRC 检查 | 点生成 | 列出 DRC 违规和未布通 |
| 7 | 下单报价 | 确认要加进购物车的料号 | 拉嘉立创实时价、给下单链接 |

**操作要点**：
- 点框里的「**生成**」按钮，或在框里按 **Ctrl + Enter**，就开始跑；
- 当前能填的框是亮的，后面的框还没轮到（锁定），跑完自动跳下一个；
- 不知道填什么就点「**示例**」自动填；
- 跑错了或想重来点「**重置**」；
- 所有框跑完会出现「**去下单**」，跳到最后一个标签。

#### 标签 2：芯片库（查全部 729 万个元件）
- 上面有个搜索框，输入型号（如 `STM32F103C8T6`）、料号（如 `C8734`）、品牌、封装或描述关键词，按回车；
- 下面是分页列表，有上一页/下一页，直接翻遍 7,295,367 个料号；
- 点某个料号可以调嘉立创实时接口看**此刻的单价和库存**（带 120 秒缓存）；
- 点「加入购物车」，下单标签里就能看到。

> **实测性能（很重要，别误以为卡死）**：
> - **按精确料号查**（比如直接输 `C8734` 或调 `/catalog/part/C8734`）：走二分查找，**瞬间出结果（毫秒级）**。
> - **按关键词搜**（比如搜 `STM32` 这类型号词）：因为接口没有全库倒排索引，是**逐块流式扫描压缩块**，在 729 万个料号的规模下**实测要 40 多秒**（我实测搜 `STM32` 用了 45.2 秒，扫了 28,498 个块，返回 4,033 条）。所以搜关键词时请耐心等，别连着点。急着找某个确定料号时，直接搜 C 开头的料号最快。

#### 标签 3：硬件百科（15 条知识）
- 有分类筛选和搜索框；
- 每条讲一个知识点：电阻、电容、电感、二极管、MOS、LDO、Buck、MCU、晶振、连接器、PCB 叠层、走线宽度、DRC/DFM、ESD、I2C；
- 每条下面有**真实立创料号举例**（从真库现查并缓存在本地 `data/workbench/encyclopedia_examples.json` 的，不是写死的假料号），点一下就能加购物车，直接去买。
- **速度说明**：以前每条知识单独全库扫一遍，15 条要跑好几分钟；我已经改成**一次流式扫描同时查完所有词条 + 结果落盘缓存**。第一次冷启动大约 36 秒，之后（包括重启后端后）再打开就是**毫秒级秒开**。这个缓存文件我已经生成好了，直接打开就是秒开。

#### 标签 4：下单界面（接真实嘉立创）
- 显示你加进购物车的所有料号，可以改数量、删行；
- 点「**获取实时报价**」，后端去嘉立创拉真实单价和库存；
- 显示每行小计、总价；
- 下面有个「去嘉立创下单」链接，打开的是真的 `https://www.jlc.com/bom/order`；
- **重要提醒**：页面会写明「最终下单与付款须由人工在 jlc.com 完成，系统不会自动下单或付款」——这是刻意设计的安全边界，不是坏了。

### 3.2 OpenCode 界面 `/opencode`：逐个方框生成

地址：<http://127.0.0.1:8010/opencode>。深色终端风格，和主界面的「生成流程」是同一思路，但更像终端：
- 7 个功能框（需求解析、元件检索、电路计算、电路仿真、PCB 流程生成、DRC、制造文件导出）一个接一个；
- 支持回车/Ctrl+Enter 生成、填示例、重新生成、修改、重置，上下文自动往下一个框传。

### 3.3 Studio 界面 `/studio`：画板子、看 3D、改线、导出

地址：<http://127.0.0.1:8010/studio>。这是专门画 PCB 的工作台，`start-studio.bat` 默认开的就是它。

主要能干的活（都在 `studio_server.py` 的接口后面）：
- **需求解析**：输入一句话，解析成板框、层数、颜色、工艺；
- **看 2D / 3D 板子**：2D 视图看布局布线，3D 视图看立体模型；
- **改引脚**：在引脚编辑面板改元件网络，改完保存；
- **重新布线**：点重布线（`POST /api/studio/projects/{pid}/reroute`）按当前设计重新布线；
- **跑 DRC**：点检查（`POST .../drc`）看违规；
- **看 BOM / 下载文件**：下载 Gerber、BOM、CPL、网表、STL、OBJ；
- **看视频**：在 Video 面板生成/播放这个工程的 MP4 演示视频；
- **元件库同步**：在 Library 面板按分类同步立创元件。

### 3.4 老工作台 `/wb` 和工作流 `/workflows`

- `/wb`：老版 CUI 工作台，里面有 Agent、元件库、仿真（带波形图）、流程、示例、供应商、工具、CLI 等很多屏幕，适合看仿真波形；
- `/workflows`：图形化节点编辑器，能拖节点、连流程、看审批门、BOM 匹配表、Gerber 检查表。

---


### 3.5 两个「方框流」界面每一步到底调了什么

你可能注意到了：主界面 `/` 的「生成流程」和 `/opencode` 长得都像 7 个方框，但它们第 7 框不一样，底层接口也略有区别。下面这张表来自前端源码 `routes/hub/steps.ts` 和 `routes/opencode/steps.ts`，不是猜的：

| 第几框 | Hub「生成流程」(`/` CUI 模式) | OpenCode (`/opencode`) | 实际调用的后端接口与说明 |
| --- | --- | --- | --- |
| 1 | 需求解析 `01 / REASON` | 需求解析 `01 / REASON` | `POST /api/wb/reason`（`use_web=false, use_llm=false`），本地规则识别意图、置信度、板框约束、推荐计算工具 |
| 2 | 元件检索 `02 / CATALOG` | 元件检索 `02 / CATALOG` | `POST /api/wb/reason` / 元件搜索（默认示例 `STM32F103C8T6`）——关键词检索走流式扫描，耗时长时耐心等 |
| 3 | 电路计算 `03 / CALC` | 电路计算 `03 / CALC` | 调用内置电子计算器（默认示例 LED 限流电阻，JSON 参数 `{"vsupply":5,"vf":2,"current_mA":10}`） |
| 4 | 电路仿真 `04 / SPICE` | 电路仿真 `04 / SPICE` | `POST /api/wb/sim/run`（默认 RC 低通网表，见下方） |
| 5 | PCB 流程生成 `05 / PCB FLOW` | PCB 流程生成 `05 / PCB FLOW` | 创建并推进 `/api/wb/flows` 流水线，跑规格/设计/布线 |
| 6 | 设计规则检查 `06 / DRC` | 设计规则检查 `06 / DRC` | 跑 DRC 并展示违规与未布通项 |
| 7 | 实时下单报价 `07 / ORDER` | 制造文件导出 `07 / EXPORT` | Hub 第 7 框走嘉立创实时报价（连到「下单界面」标签）；OpenCode 第 7 框导制造文件 |

**第 4 框预填的默认网表**（同时写了 `.tran` 和 `.ac`，后端会按当前选的分析类型跑）：

```spice
* RC low-pass filter
V1 in 0 DC 0 AC 1 SIN(0 1 1000)
R1 in out 1k
C1 out 0 1u
.tran 0.00005 0.005
.ac dec 20 10 100k
.end
```

**操作小技巧**：每个方框里都可以按 **Ctrl + Enter** 提交（也可以点运行按钮）；前一个方框的输出会自动把 `prompt`、`flowId`、`netlist` 传给后面的方框用。每框右侧有「填入示例」之类的快捷填充，新手直接一路「填示例 → Ctrl+Enter → 下一步」就能把 7 个框全点亮。

### 3.6 `/wb` 工作台里的 12 个一键仿真预设

打开 `http://127.0.0.1:8010/wb` 切到仿真界面，预设下拉框里内置了 12 个常用电路，点一下就把网表填进去了（定义在 `frontend/src/routes/workbench/simPresets.ts`）：

| 分组 | 预设名字 | 一句话说明 |
| --- | --- | --- |
| 基础 | RC 充电瞬态 | 5V 脉冲经 1kΩ 给 100nF 充电，τ=100µs |
| 基础 | 电阻分压 | 12V 经 10k / 4.7k 分压 |
| 基础 | LED 限流 | 5V 供电，150Ω 限流，LED 约 20mA |
| 滤波与谐振 | RC 低通滤波 | 1kΩ + 100nF，截止频率约 1.59kHz |
| 滤波与谐振 | RLC 串联谐振 | 1mH + 100nF，谐振约 15.9kHz |
| 电源与二极管 | 半波整流 | 10V/50Hz 正弦经二极管与 1kΩ 负载 |
| 电源与二极管 | 桥式整流 | 4 只二极管桥式整流，负载 1kΩ |
| 电源与二极管 | 齐纳稳压 | 15V 正弦输入经 470Ω 与 5.1V 齐纳管稳压 |
| 放大电路 | 共射极放大电路 | NPN 分压偏置，10mV/1kHz 输入，集电极输出放大 |
| 放大电路 | 运放反相放大器 | 1k / 10k，增益 -10（20dB） |
| 晶体管 | MOS 反相器传输特性 | NMOS + 1kΩ 上拉，直流扫描输入 0→5V |
| 晶体管 | PNP 偏置工作点 | 分压偏置 PNP，查看工作点与区域 |

这 12 个预设的完整网表代码在第 **10.5 节** 全部原样贴出，不用开网页也能直接复制去跑。

### 3.7 硬件百科 15 条词条速查表

百科的「知识正文、关键参数、避坑建议」是内置的硬知识，而每条下面展示的「真实立创料号举例」是从 729 万分片库里查出来并缓存在 `data/workbench/encyclopedia_examples.json` 的真实料号（`price`、`package`、`mpn` 都来自库记录）。15 条如下：

| 词条 ID | 名称 | 分类 | 关键参数 | 实用建议（节选） | 关联计算器工具 |
| --- | --- | --- | --- | --- | --- |
| `resistor` | 电阻 Resistor | 基础元件 | 阻值 (Ω)、精度 (%)、额定功率 (W) | 分压电阻建议同精度同温漂以减小误差 | `calc_voltage_divider` |
| `capacitor` | 电容 Capacitor | 基础元件 | 容值 (F)、耐压 (V)、介质 (X7R/C0G) | 芯片电源脚就近放 0.1µF 去耦电容 | `calc_decoupling` |
| `inductor` | 电感 Inductor | 基础元件 | 感值 (µH)、饱和电流 Isat (A)、直流电阻 DCR (mΩ) | Isat 需大于峰值电感电流并留余量 | `calc_buck_duty` |
| `diode` | 二极管 Diode / LED | 半导体 | 反向耐压 Vr、正向电流 If、正向压降 Vf | LED 必须串限流电阻，按 (Vsupply−Vf)/If 计算 | `calc_led_resistor` |
| `mosfet` | MOSFET | 半导体 | 漏源耐压 Vds、连续电流 Id、导通电阻 Rds(on) | 逻辑电平驱动需选 Vgs(th) 低、Rds(on) 在 3.3V 下达标的型号 | `calc_thermal` |
| `ldo` | LDO 线性稳压器 | 电源管理 | 输出电压、最大输出电流、压差 Dropout | 输入输出电容按数据手册推荐值并靠近引脚 | `calc_ldo_power` |
| `buck` | Buck 降压转换器 | 电源管理 | 输入/输出电压、开关频率、电感值 | 续流回路面积尽量小以降低 EMI | `calc_buck_duty` |
| `mcu` | MCU 微控制器 | 数字器件 | 内核/主频、Flash / RAM、GPIO 数量 | 预留 20%~30% Flash 与 IO 余量 | `calc_decoupling` |
| `crystal` | 晶振与负载电容 | 数字器件 | 频率、负载电容 CL、等效串联电阻 ESR | CL 按 (C1×C2)/(C1+C2)+Cstray 估算 | `calc_crystal_load_caps` |
| `connector` | 连接器 Connector | 接口连接 | 间距 (mm)、针数、额定电流 | 电源连接器按峰值电流留余量 | `calc_trace_width` |
| `pcb_stackup` | PCB 叠层与阻抗 | PCB 工艺 | 层数、板厚、介质厚度 | 叠层对称以避免翘曲 | `calc_microstrip_impedance` |
| `trace_width` | 走线载流与线宽 (IPC-2221) | PCB 工艺 | 电流 (A)、铜厚 (oz)、允许温升 (℃) | 按 IPC-2221 公式核算并留余量 | `calc_trace_width` |
| `drc_dfm` | DRC 与可制造性 DFM | PCB 工艺 | 最小线宽/线距、最小过孔/孔径、阻焊桥 | 嘉立创常规工艺最小线宽/线距 3.5mil/3.5mil | `pcb_drc` |
| `esd` | ESD 与浪涌保护 | 可靠性 | 工作电压 Vrwm、钳位电压 Vc、峰值脉冲功率 | TVS 尽量靠近接口放置，接地路径短 | `calc_pullup` |
| `i2c` | I2C 上拉电阻 | 接口连接 | 上拉电压、总线电容、通信速率 (100k/400k) | 阻值太小增加灌电流，太大边沿变慢 | `calc_i2c_pullup` |

> 没有填 `query` 的 4 条百科（`pcb_stackup`、`trace_width`、`drc_dfm`、`i2c`）讲的是 PCB 工艺和计算规则，本身不对应单一元器件，所以下面不挂料号，而是配了阻抗/线宽/I2C 上拉/DRC 计算工具入口。

### 3.8 Studio 界面能下载哪些文件（12 种 `kind`）

在 `/studio` 的下载面板或调接口 `GET /api/studio/projects/{pid}/download/{kind}` 时，`{kind}` 支持以下 12 种（来自 `studio_server.py` 的 `_download_payload`）：

| `kind` 值 | 下载下来的内容 | 格式 | 什么时候用 |
| --- | --- | --- | --- |
| `gerber.zip` | 光绘压缩包（7 个光绘/钻孔文件 + BOM/CPL/Netlist/Manifest/README） | ZIP | 上传嘉立创 PCB 打样（补线后） |
| `bom.csv` | 物料清单（带 UTF-8 BOM，Excel 直接双击不乱码） | CSV | 采购、SMT 报价 |
| `cpl.csv` | 贴片坐标（Designator/Val/Package/Mid X/Mid Y/Rotation/Layer） | CSV | 贴片机导入 |
| `netlist.csv` | 网络表与每个网络的布通状态、线长、过孔数 | CSV | 核对未布通网络 |
| `schematic.json` | 元件（ref/value/mpn/lcsc/footprint）+ 网络引脚关系 + 版权归属 | JSON | 导入嘉立创 EDA 专业版原理图参考 |
| `design.json` | 完整设计数据（元件坐标、封装、网络） | JSON | 二次开发、改布局 |
| `traces.json` | 走线段与过孔列表 | JSON | 自定义渲染、布线分析 |
| `scene.json` | 3D 场景数据（基板、焊盘、走线、元件体模型） | JSON | 前端 3D 查看器渲染 |
| `model.stl` | 3D 网格模型（STL 二进制） | STL | 3D 打印外壳/结构核对 |
| `model.obj` | 3D 网格模型（Wavefront OBJ 文本） | OBJ | 导入 Blender 等建模软件 |
| `manifest.json` | 工程总清单（需求、spec、design、routing、DRC、场景） | JSON | 留档追溯、证据核验 |
| `video-{style}` | 已生成的 3D 演示视频，`{style}` 为 `assembly` / `orbit` / `inspect` | MP4 | 还没点生成视频时会返回 404，属正常 |

**「生成嘉立创工程包」按钮（`POST /api/studio/projects/{pid}/package`）**：
会额外在本地生成一个文件夹，里面包含 Gerber 压缩包、STL、原理图/网表数据、`jlc_create_project.bat` 和 `.sh` 脚本、`README.txt` 操作指引等。前端或接口 `GET /api/studio/projects/{pid}/package/file/{name}` 可以按文件名下载工程包里的单个文件（有白名单校验，不在包里的文件名会返回 404）。
工程包 README 里写的人工导入流程是：
1. 嘉立创 EDA 专业版「文件 → 导入 → 嘉立创EDA(专业版)」导入 `schematic.json` 或 `Netlist.csv`；
2. PCB 里导入 `Netlist.csv` 或按料号放置元件（C 号可直接搜官方封装）；
3. 「文件 → 导入 → Gerber」导入 `gerber.zip` 对照布线，`BOM.csv` 用于 SMT 下单；
4. 如果配好了嘉立创 CLI 凭据，可运行工程包里的 `jlc_create_project.bat` / `.sh`。

---

## 四、命令行怎么用（CLI）

### 4.1 两种方式：交互式控制台、直接敲命令

所有命令行都在 `app/workbench/cli.py`，统一在 `hardware-agent-console/backend` 目录下运行：

```bash
# 方式 A：交互式控制台（进去以后以 / 开头敲命令）
../../.venv/Scripts/python.exe -m app.workbench.cli

# 方式 B：不进控制台，直接执行一条命令（去掉开头的 /）
../../.venv/Scripts/python.exe -m app.workbench.cli catalog STM32F103C8T6
../../.venv/Scripts/python.exe -m app.workbench.cli part C8734
../../.venv/Scripts/python.exe -m app.workbench.cli examples build
../../.venv/Scripts/python.exe -m app.workbench.cli flow "做一个 5V 转 3.3V 最小系统板，双层绿色 40x30mm"
```

### 4.2 常用命令速查表

下面是从 `cli.py` 帮助文本里直接抄的真实命令：

| 命令 | 干什么 | 例子 |
| --- | --- | --- |
| `/flow <需求>` | 分步 PCB 流程，每个步骤独立界面 | `/flow 5V 转 3.3V 电源板` |
| `/ask <问题>` | Agent 规划 + 工具 + 证据推理 | `/ask 帮我选一个 3.3V 稳压芯片` |
| `/reason <问题>` | 只跑快速推理管线 | `/reason 10k 电阻在 5V 下功耗` |
| `/catalog <关键词> [-c 分类] [-s 仅现货]` | 搜立创元件库 | `/catalog 电阻 -s` |
| `/part <C号>` | 看元件详情 | `/part C8734` |
| `/catalog-stats` | 看元件库分片和内存统计 | `/catalog-stats` |
| `/providers` | 模型厂商列表 | `/providers` |
| `/provider set <id> <key> [model]` | 配置模型密钥 | `/provider set deepseek sk-...` |
| `/provider default <id> [model]` | 设为默认模型 | `/provider default deepseek` |
| `/tools [分组]` | 看有哪些工具 | `/tools` |
| `/tool <名称> {json}` | 运行一个工具 | `/tool ...` |
| `/examples` | 看三个示例项目列表 | `/examples` |
| `/example <id>` | 看某个示例详情 | `/example ex_ws2812_controller` |
| `/sim [op\|tran\|dc\|ac] <网表>` | 电路仿真 | 见 4.3 |
| `/mc [runs=N tol=0.05 seed=42 watch=out] <网表>` | 蒙特卡洛容差分析 | 见 4.3 |
| `/fourier [node=out n=10 f0=1000] <网表>` | 傅里叶/THD 失真分析 | 见 4.3 |
| `/svg <网表>` | 生成 SVG 原理图（直接输出 SVG 代码） | `/svg V1 in 0 DC 5; R1 in out 1k; C1 out 0 100n` |
| `/legacy <命令>` | 跑旧版 hw_audit 审计命令 | `/legacy ...` |
| `/help` `/clear` `/quit` | 帮助 / 清屏 / 退出 | |

### 4.3 电路仿真怎么写网表（含实测例子）

仿真引擎是自己手写的（MNA + 牛顿迭代），语法是简化的 SPICE。**下面这段网表我真实跑过，结果正常（`ok=True`，501 个时间点）**：

```spice
RC lowpass
V1 in 0 DC 5
R1 in out 1k
C1 out 0 100n
.tran 10u 5m
.end
```

**元件语法表**（来自后端 `netlist_help()`）：

| 写法 | 含义 |
| --- | --- |
| `R1 in out 1k` | 电阻（Ω，支持 `4k7`/`1M`/`100m`） |
| `C1 out 0 100n` | 电容（F） |
| `L1 a b 10u` | 电感（H） |
| `V1 in 0 DC 5` | 直流电压源 5V |
| `V1 in 0 SIN(0 5 1k)` | 正弦源：偏置 幅度 频率 |
| `V1 in 0 PULSE(0 5 0 1n 1n 0.5m 1m)` | 脉冲源 |
| `V1 in 0 PWL(0 0 1m 5 2m 0)` | 折线源 |
| `V1 in 0 AC 1` | 交流小信号激励（用于 `.ac`） |
| `I1 in 0 DC 1m` | 电流源 |
| `D1 a k LED` | 二极管（`D` 硅 / `LED` / `SCHOTTKY` / `ZENER5V1`） |
| `Q1 c b e NPN` | 三极管（`NPN` / `PNP`） |
| `M1 d g s NMOS` | MOS 管（`NMOS` / `PMOS`） |
| `X1 out inp inn OPAMP` | 运放 |
| `E1 out 0 inp inn 100` | 压控电压源 |
| `G1 out 0 inp inn 1m` | 压控电流源 |

**分析指令**：
- `.op`：直流工作点
- `.tran 10u 5m`：瞬态分析，步长 10µs，跑 5ms
- `.dc V1 0 5 0.1`：直流扫描，V1 从 0 到 5，步长 0.1
- `.ac dec 20 1 1meg`：交流分析，每十倍频 20 点，1Hz 到 1MHz

**几个必须记住的坑**：
- **节点 `0` 或 `gnd` 是地**，电路里必须有地，不然没法算；
- **后缀区分大小写**：`M` 是 1e6（兆），`m` 是 1e-3（毫）！别把 `1M` 和 `1m` 写反；
- 注释用 `*` 开头或行内 `//`、`;`；
- 用 `;` 把多行网表拼成一行传给命令行也可以。

在命令行跑仿真：

```bash
../../.venv/Scripts/python.exe -m app.workbench.cli sim tran "V1 in 0 DC 5; R1 in out 1k; C1 out 0 100n; .tran 10u 5m"
```

---


### 4.4 CLI 进阶：直参子命令与交互命令的区别（重要，少踩坑）

`python -m app.workbench.cli` 有两层命令分发，**有些命令在直参模式和 `/` 交互模式下写法不一样**：

- **直参模式（非交互，在 shell 里直接敲完整一行）**：直接支持这些子命令：
  `overview`、`catalog stats` / `catalog get <C号>` / `catalog search <词>`、`providers`、`provider <...>`、`tools [分组]`、`tool <名称> <JSON>`、`reason <问题>`、`ask <问题>`、`flow "<需求>" [--strategy 策略] [--all]`、`examples list|build [--force]|show <id>`、`sim`、`mc`、`fourier`、`svg`、`legacy`、`mcp`、`help`。
  > ⚠️ **已知代码细节**：不在上面列表里的命令（比如 `part C8734`），`main()` 会 fall through 到 `handle_command(rest)`，只传了 `rest` 而把第一个词 `part` 漏掉了！所以**查单个元件请用直参 `catalog get C8734`，或者进交互界面输 `/part C8734`**，别直参敲 `part C8734`。
- **交互模式（先敲 `python -m app.workbench.cli` 回车，出现提示符后再输）**：以 `/` 开头，支持完整的 `HELP` 命令表（`/part`、`/catalog -c 分类 -s`、`/example`、`/clear`、`/quit` 等）。

**直参模式实测通过的例子与真实输出**（我在这台机器上逐条敲过）：

1. 查料号 `catalog get C8734`（走二分查找，瞬间出）：
   ```text
   立创料号     C8734
   型号       STM32F103C8T6
   品牌       STMicroelectronics
   分类       Microcontrollers (MCU/MPU/SOC)
   封装       LQFP-48
   描述       主流增强型ARM Cortex-M3 MCU，具有64 KB Flash、72 MHz CPU、电机控制、USB和CAN
   库存       202240
   参考价      1.4404
   JLC 类型   expand
   官方封装     False
   数据来源     jlc_library_seed
   ```
2. 跑一个工具 `tool calc_led_resistor '{"vsupply":5,"vf":2,"current_mA":10}'`：
   ```json
   {
     "resistor_ohm": 300.0,
     "nearest_e24_ohm": 300.0,
     "actual_current_mA": 10.0,
     "resistor_power_mW": 30.0,
     "recommended_rating": "1/4W",
     "formula": "R=(Vs−Vf)/I"
   }
   ```
3. 蒙特卡洛容差 `mc "runs=20 tol=0.05 seed=42 watch=out V1 in 0 DC 5; R1 in out 1k; R2 out 0 2k; .op"`：
   - 输出：`20/20 次成功`，均值 `3.31574 V`、标准差 `0.039253`、最小 `3.24206`、最大 `3.38034`，`p5=3.24252`、`p50=3.3217`、`p95=3.37475`，离散系数 `cv_pct=1.184%`，还画了一条 ASCII 直方图。
   - `mc` 支持的关键字参数有 5 个：`runs=`（次数）、`tol=`（容差比例，0.05 = ±5%）、`seed=`（随机种子，固定种子结果可复现）、`watch=`（观测节点名）、`dist=`（分布，`uniform` 均匀或 `gauss`/`gaussian` 正态）。
4. 傅里叶失真 `fourier "node=out n=5 f0=1000 V1 in 0 SIN(0 5 1k); R1 in out 1k; C1 out 0 100n; .tran 50u 5m"`：
   - 关键字参数 3 个：`node=`（观测节点）、`n=`（谐波次数）、`f0=`（基波频率 Hz，填 0 自动估计）。
   - 实测输出：基波 `1000 Hz / 4.225 V`，`THD 0.010%`，信噪比 `79.8 dB`，并列出 1~5 次谐波的频率、幅度和相对 dB。

**生成 PCB 的命令行一条龙**：

```bash
# 1) 非交互跑完 8 步流程（不带 --all 在非 tty 下也会自动全跑；指定策略 quality 多跑几轮）
../../.venv/Scripts/python.exe -m app.workbench.cli flow "60x45mm 双层绿色 STM32F103 开发板，USB-C，SWD，2颗LED" --strategy quality --all

# 2) 重新生成/覆盖三个官方示例项目到 example-projects/（不加 --force 且已存在则跳过）
../../.venv/Scripts/python.exe -m app.workbench.cli examples build --force

# 3) 查看三个示例列表和详情
../../.venv/Scripts/python.exe -m app.workbench.cli examples
../../.venv/Scripts/python.exe -m app.workbench.cli examples show ex_atmega328_minimal
```

`flow` 命令退出码：流程 8 步全部完成返回 `0`，中途出错返回 `1`；没写需求返回 `2` 并打印 `usage: flow <prompt> [--strategy fast|balanced|quality|dense] [--all]`。

---

## 五、接口（API）怎么用：可以直接用 Python 调

后端挂在 `/api/wb` 前缀下。下面是常用接口，**仿真接口我实际调过验证能通**。

### 5.1 元件库与实时报价接口

| 接口 | 方法 | 参数 | 说明 |
| --- | --- | --- | --- |
| `/api/wb/catalog/stats` | GET | — | 库统计（总数、覆盖率、分片数、内存） |
| `/api/wb/catalog/search?q=...` | GET | `q` 关键词 | 搜元件（**关键词搜要扫全库块，实测约 40+ 秒**；精确料号请用 `/part/{code}`） |
| `/api/wb/catalog/part/{code}` | GET | 料号，如 `C8734` | 查本地库详情 |
| `/api/wb/jlc/part/{code}` | GET | 料号，如 `C8734` | 查嘉立创**实时**库存和单价 |
| `/api/wb/jlc/quote` | POST | `{"codes":["C8734"],"quantities":{"C8734":10}}` | 按 BOM 实时报价 |
| `/api/wb/encyclopedia` | GET | `q`、`category` | 查硬件百科（示例料号已缓存到磁盘，秒回） |
| `/api/wb/examples` | GET | — | 三个示例项目列表 |

Python 调用实时报价的例子（要先起后端服务）：

```python
import urllib.request, json

req = urllib.request.Request(
    "http://127.0.0.1:8010/api/wb/jlc/quote",
    data=json.dumps({"codes": ["C8734", "C6186"], "quantities": {"C8734": 1, "C6186": 1}}).encode(),
    headers={"Content-Type": "application/json"},
)
print(json.loads(urllib.request.urlopen(req).read()))
```

### 5.2 仿真接口（已实测能跑通）

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/api/wb/sim/help` | GET | 返回网表语法说明 |
| `/api/wb/sim/run` | POST | 跑仿真：`{"netlist": "...", "analysis": "tran"}` |
| `/api/wb/sim/monte-carlo` | POST | 蒙特卡洛：`runs`、`tolerance`、`seed`、`watch` |
| `/api/wb/sim/fourier` | POST | 傅里叶/THD：`node`、`harmonics` |
| `/api/wb/sim/svg` | POST | 生成 SVG 原理图 |

实测通过的最小 Python 调用：

```python
import urllib.request, json

body = {
    "netlist": "V1 in 0 DC 5\nR1 in out 1k\nC1 out 0 100n\n.tran 10u 5m\n.end",
    "analysis": "tran",
}
req = urllib.request.Request(
    "http://127.0.0.1:8010/api/wb/sim/run",
    data=json.dumps(body).encode(),
    headers={"Content-Type": "application/json"},
)
r = json.loads(urllib.request.urlopen(req).read())
print("ok =", r["ok"], "点数 =", len(r["tran"]["t"]))
# 输出：ok = True 点数 = 501
```

### 5.3 需求解析与生成接口

- `POST /api/studio/parse`：把需求文字解析成规格；
- `POST /api/studio/projects`：按需求建一个 PCB 工程；
- `POST /api/studio/projects/{pid}/reroute`：重新布线；
- `POST /api/studio/projects/{pid}/drc`：跑 DRC；
- `POST /api/studio/projects/{pid}/video`：生成这个工程的演示视频；
- `GET /api/studio/projects/{pid}/download/{kind}`：下载制造文件。

---


### 5.4 POST 接口请求体字段全解（Pydantic 模型）

下面所有字段都是从 `api.py` 和 `studio_server.py` 的 `BaseModel` 类里直接解析出来的，**「必填」列写「是」的字段不传就会返回 HTTP 422 校验错误**，其余字段有默认值。类型后带「（可空）」表示允许传 `null`。

**`CliBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `args` | 字符串 | **是** | `—` |

**`CompareBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `codes` | 数组[字符串] | 否 | `Field(default_factory=数组)` |

**`FlowBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `prompt` | 字符串 | **是** | `—` |
| `strategy` | 字符串 | 否 | `'balanced'` |
| `chamfer` | 布尔 | 否 | `True` |

**`MessageBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `session_id` | 字符串（可空） | 否 | `None` |
| `text` | 字符串 | **是** | `—` |
| `provider` | 字符串（可空） | 否 | `None` |
| `model` | 字符串（可空） | 否 | `None` |
| `use_web` | 布尔 | 否 | `True` |
| `use_llm` | 布尔 | 否 | `True` |

**`ProviderBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `api_key` | 字符串（可空） | 否 | `None` |
| `model` | 字符串（可空） | 否 | `None` |
| `base_url` | 字符串（可空） | 否 | `None` |
| `make_default` | 布尔 | 否 | `False` |

**`QuoteBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `codes` | 数组[字符串] | 否 | `Field(default_factory=数组)` |
| `quantities` | 对象[字符串, 整数] | 否 | `Field(default_factory=对象)` |

**`ReasonBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `query` | 字符串 | **是** | `—` |
| `use_web` | 布尔 | 否 | `True` |
| `use_llm` | 布尔 | 否 | `True` |
| `depth` | 字符串 | 否 | `'auto'` |
| `provider` | 字符串（可空） | 否 | `None` |
| `model` | 字符串（可空） | 否 | `None` |

**`SimBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `netlist` | 字符串 | **是** | `—` |
| `analysis` | 字符串 | 否 | `'auto'` |
| `options` | 对象[字符串, Any] | 否 | `Field(default_factory=对象)` |
| `timeout_s` | 浮点 | 否 | `30.0` |

**`SimFourierBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `netlist` | 字符串 | **是** | `—` |
| `node` | 字符串 | 否 | `''` |
| `harmonics` | 整数 | 否 | `10` |
| `fundamental_hz` | 浮点 | 否 | `0.0` |
| `options` | 对象[字符串, Any] | 否 | `Field(default_factory=对象)` |

**`SimMonteCarloBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `netlist` | 字符串 | **是** | `—` |
| `analysis` | 字符串 | 否 | `'auto'` |
| `runs` | 整数 | 否 | `100` |
| `tolerance` | 浮点 | 否 | `0.05` |
| `seed` | 整数 | 否 | `20261218` |
| `watch` | 字符串 | 否 | `''` |
| `distribution` | 字符串 | 否 | `'uniform'` |
| `options` | 对象[字符串, Any] | 否 | `Field(default_factory=对象)` |

**`SimSvgBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `netlist` | 字符串 | **是** | `—` |
| `width` | 整数 | 否 | `960` |

**`ToolRunBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `args` | 对象[字符串, Any] | 否 | `Field(default_factory=对象)` |

**`WebBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `query` | 字符串 | **是** | `—` |
| `limit` | 整数 | 否 | `8` |

**Studio 接口请求体模型**（`studio_server.py`）：

**`CliConfigBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `executable` | 字符串（可空） | 否 | `None` |
| `app_id` | 字符串（可空） | 否 | `None` |
| `app_key` | 字符串（可空） | 否 | `None` |
| `timeout_s` | 浮点（可空） | 否 | `None` |
| `templates` | 对象[字符串, 数组[字符串]]（可空） | 否 | `None` |

**`LibraryBatchSyncBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `preset_ids` | 数组[字符串]（可空） | 否 | `None` |
| `keywords` | 数组[字符串]（可空） | 否 | `None` |
| `all_presets` | 布尔 | 否 | `False` |
| `pages` | 整数 | 否 | `Field(default=1, ge=1, le=10)` |
| `page_size` | 整数 | 否 | `Field(default=20, ge=1, le=50)` |
| `max_parts` | 整数 | 否 | `Field(default=12, ge=1, le=30)` |
| `library_type` | Literal['base', 'expand']（可空） | 否 | `None` |
| `fetch_detail` | 布尔 | 否 | `True` |
| `force_refresh` | 布尔 | 否 | `False` |
| `delay_s` | 浮点 | 否 | `Field(default=0.2, ge=0.0, le=5.0)` |
| `detail_delay_s` | 浮点 | 否 | `Field(default=0.25, ge=0.0, le=5.0)` |

**`LibraryEnumerateBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `scope` | Literal['catalog', 'presets', 'custom'] | 否 | `'catalog'` |
| `preset_ids` | 数组[字符串]（可空） | 否 | `None` |
| `keywords` | 数组[字符串]（可空） | 否 | `None` |
| `pages` | 整数 | 否 | `Field(default=20, ge=1, le=1000)` |
| `page_size` | 整数 | 否 | `Field(default=100, ge=1, le=100)` |
| `fetch_detail` | 布尔 | 否 | `False` |
| `detail_budget` | 整数 | 否 | `Field(default=0, ge=0, le=500)` |
| `delay_s` | 浮点 | 否 | `Field(default=0.45, ge=0.0, le=5.0)` |
| `detail_delay_s` | 浮点 | 否 | `Field(default=0.3, ge=0.0, le=5.0)` |
| `force_refresh` | 布尔 | 否 | `False` |
| `reset_cursor` | 布尔 | 否 | `False` |

**`LibraryPinsBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `pins` | 数组[对象[字符串, 字符串]]（可空） | 否 | `None` |
| `reset` | 布尔 | 否 | `False` |

**`LibrarySyncBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `keyword` | 字符串 | 否 | `Field(min_length=1, max_length=80)` |
| `page` | 整数 | 否 | `Field(default=1, ge=1, le=50)` |
| `page_size` | 整数 | 否 | `Field(default=12, ge=1, le=50)` |
| `max_parts` | 整数 | 否 | `Field(default=12, ge=1, le=50)` |
| `library_type` | Literal['base', 'expand']（可空） | 否 | `None` |
| `fetch_detail` | 布尔 | 否 | `True` |

**`ParseBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `prompt` | 字符串 | 否 | `Field(min_length=2, max_length=2000)` |
| `use_ai` | 布尔 | 否 | `False` |

**`PinEditBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `edits` | 数组[PinEditItem] | 否 | `Field(default_factory=数组, max_length=400)` |
| `reroute` | 布尔 | 否 | `True` |
| `strategy` | Literal['fast', 'balanced', 'quality', 'dense']（可空） | 否 | `None` |
| `chamfer` | 布尔（可空） | 否 | `None` |

**`PinEditItem`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `op` | Literal['set', 'swap', 'disconnect', 'connect'] | 否 | `'set'` |
| `ref` | 字符串 | 否 | `Field(min_length=1, max_length=24)` |
| `pad` | 字符串（可空） | 否 | `None` |
| `net` | 字符串（可空） | 否 | `None` |
| `a` | 字符串（可空） | 否 | `None` |
| `b` | 字符串（可空） | 否 | `None` |

**`ProjectCreate`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `prompt` | 字符串 | 否 | `Field(min_length=2, max_length=2000)` |
| `use_ai` | 布尔 | 否 | `False` |
| `strategy` | Literal['fast', 'balanced', 'quality', 'dense']（可空） | 否 | `None` |
| `chamfer` | 布尔（可空） | 否 | `None` |
| `layers` | 整数（可空） | 否 | `None` |
| `signal_width_mm` | 浮点（可空） | 否 | `None` |
| `power_width_mm` | 浮点（可空） | 否 | `None` |
| `min_clearance_mm` | 浮点（可空） | 否 | `None` |

**`RerouteBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `strategy` | Literal['fast', 'balanced', 'quality', 'dense']（可空） | 否 | `None` |
| `chamfer` | 布尔（可空） | 否 | `None` |
| `layers` | 整数（可空） | 否 | `None` |
| `signal_width_mm` | 浮点（可空） | 否 | `None` |
| `power_width_mm` | 浮点（可空） | 否 | `None` |
| `min_clearance_mm` | 浮点（可空） | 否 | `None` |
| `only_orders` | 数组[整数]（可空） | 否 | `None` |

**`VideoBody`**

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `style` | Literal['assembly', 'orbit', 'inspect'] | 否 | `'assembly'` |
| `seconds` | 浮点 | 否 | `Field(default=6.0, ge=1.0, le=30.0)` |
| `fps` | 整数 | 否 | `Field(default=15, ge=5, le=30)` |


### 5.5 `/api/wb` 全部接口清单（Workbench 路由，共 48 个）

「参数」栏里的路径参数（如 `pid`、`code`、`fid`）直接替换 URL 里的 `{...}` 即可，查询参数（如 `q`、`limit`）拼在 URL 后面用 `?q=xxx` 传。

| 方法 | 路径 | 参数与请求体 | 功能 |
| --- | --- | --- | --- |
| `GET` | `/api/wb/health` | 无（直接调用即可） | Workbench 健康检查 |
| `GET` | `/api/wb/overview` | 无（直接调用即可） | 总览：元件库规模、工具数、百科数、工程统计 |
| `GET` | `/api/wb/catalog/stats` | 无（直接调用即可） | 元件库统计（总数、覆盖率、分片数、大小） |
| `GET` | `/api/wb/catalog/search` | URL参数: `q`、`category`、`package`、`in_stock`、`official`、`sort`、`limit`、`offset` | 关键词/条件搜索元件（流式扫描，耗时数十秒） |
| `GET` | `/api/wb/catalog/part/{code}` | URL参数: `code` | 按精确 C 号查元件详情（二分查找，毫秒级） |
| `GET` | `/api/wb/catalog/categories` | URL参数: `limit` | 元件分类列表与每类料号数量 |
| `GET` | `/api/wb/catalog/memory` | 无（直接调用即可） | 分片库缓存内存占用统计 |
| `POST` | `/api/wb/catalog/compare` | 请求体(*必填): `codes`(list[str]) | 对比多个 C 号参数（body 传 codes 数组） |
| `GET` | `/api/wb/jlc/part/{code}` | URL参数: `code` | 查嘉立创官方实时单价与库存（120s 缓存） |
| `POST` | `/api/wb/jlc/quote` | 请求体(*必填): `codes`(list[str])、`quantities` | BOM 实时报价（传 codes 与 quantities） |
| `GET` | `/api/wb/encyclopedia` | URL参数: `q`、`category`、`limit` | 硬件百科列表与关键词/分类筛选（含真实料号示例） |
| `GET` | `/api/wb/encyclopedia/{entry_id}` | URL参数: `entry_id` | 查单条百科词条详情 |
| `GET` | `/api/wb/providers` | 无（直接调用即可） | 列出 32 家模型厂商与已配置状态 |
| `POST` | `/api/wb/providers/{pid}` | URL参数: `pid`；请求体(*必填): `api_key`(str?)、`model`(str?)、`base_url`(str?)、`make_default`(bool) | 保存某厂商 API Key / 模型（ProviderBody） |
| `DELETE` | `/api/wb/providers/{pid}/key` | URL参数: `pid` | 清除某厂商已保存的密钥 |
| `POST` | `/api/wb/providers/{pid}/default` | URL参数: `pid`；请求体(*必填): `model`(str?) | 把某厂商设为默认模型 |
| `POST` | `/api/wb/providers/{pid}/test` | URL参数: `pid`；请求体(*必填): `model`(str?) | 测试某厂商 API 连通性与延迟 |
| `POST` | `/api/wb/reason` | 请求体(*必填): `query`(str)*、`use_web`(bool)、`use_llm`(bool)、`depth`(str)、`provider`(str?)、`model`(str?) | 需求/问题推理管线（本地规则或 LLM） |
| `POST` | `/api/wb/reason/clear-cache` | 无（直接调用即可） | 清空推理缓存 |
| `POST` | `/api/wb/web/search` | 请求体(*必填): `query`(str)*、`limit`(int) | 联网网页搜索（供研究/查资料） |
| `GET` | `/api/wb/tools` | URL参数: `group` | 列出全部 66 个工具及 JSON Schema |
| `POST` | `/api/wb/tools/{name}/run` | URL参数: `name`；请求体(*必填): `args` | 运行指定工具（body: {"args": {...}}） |
| `GET` | `/api/wb/agent/sessions` | 无（直接调用即可） | 查询 Agent 会话列表 / 新建会话 |
| `POST` | `/api/wb/agent/sessions` | 请求体(*必填): `title`(str) | 查询 Agent 会话列表 / 新建会话 |
| `GET` | `/api/wb/agent/sessions/{sid}` | URL参数: `sid` | 获取或删除指定 Agent 会话 |
| `DELETE` | `/api/wb/agent/sessions/{sid}` | URL参数: `sid` | 获取或删除指定 Agent 会话 |
| `POST` | `/api/wb/agent/message` | 请求体(*必填): `session_id`(str?)、`text`(str)*、`provider`(str?)、`model`(str?)、`use_web`(bool)、`use_llm`(bool) | 发送一轮 Agent 消息（非流式） |
| `POST` | `/api/wb/agent/stream` | 请求体(*必填): `session_id`(str?)、`text`(str)*、`provider`(str?)、`model`(str?)、`use_web`(bool)、`use_llm`(bool) | 发送一轮 Agent 消息（SSE 流式输出） |
| `GET` | `/api/wb/flows` | 无（直接调用即可） | 查询流程列表 / 新建 8 步 PCB 生成流程 |
| `POST` | `/api/wb/flows` | 请求体(*必填): `prompt`(str)*、`strategy`(str)、`chamfer`(bool) | 查询流程列表 / 新建 8 步 PCB 生成流程 |
| `GET` | `/api/wb/flows/{fid}` | URL参数: `fid` | 查询某个流程的当前状态与每步结果 |
| `POST` | `/api/wb/flows/{fid}/next` | URL参数: `fid` | 只推进流程的下一步 |
| `POST` | `/api/wb/flows/{fid}/run` | URL参数: `fid` | 一口气把流程剩余步骤全跑完 |
| `GET` | `/api/wb/projects` | 无（直接调用即可） | 查询 Workbench 保存的 PCB 工程列表 |
| `GET` | `/api/wb/projects/{pid}` | URL参数: `pid` | 获取或删除某个 Workbench PCB 工程 |
| `DELETE` | `/api/wb/projects/{pid}` | URL参数: `pid` | 获取或删除某个 Workbench PCB 工程 |
| `GET` | `/api/wb/examples` | 无（直接调用即可） | 三个官方示例项目列表 |
| `GET` | `/api/wb/examples/{eid}` | URL参数: `eid` | 某个官方示例的完整详情 |
| `GET` | `/api/wb/cli/commands` | 无（直接调用即可） | 旧版 hw_audit 命令列表 |
| `GET` | `/api/wb/cli/status` | 无（直接调用即可） | 命令行/旧版 CLI 桥接状态 |
| `POST` | `/api/wb/cli/run` | 请求体(*必填): `args`(str)* | 通过 HTTP 运行 CLI 命令（body: {"args": "..."}） |
| `GET` | `/api/wb/mcp/info` | 无（直接调用即可） | MCP 服务元信息（协议版本、工具数） |
| `POST` | `/api/wb/mcp/rpc` | 无（直接调用即可） | MCP JSON-RPC 2.0 调用入口（HTTP 模式） |
| `GET` | `/api/wb/sim/help` | 无（直接调用即可） | 仿真器 SPICE 网表语法帮助 |
| `POST` | `/api/wb/sim/run` | 请求体(*必填): `netlist`(str)*、`analysis`(str)、`options`、`timeout_s`(float) | 运行电路仿真（op/tran/dc/ac/auto） |
| `POST` | `/api/wb/sim/monte-carlo` | 请求体(*必填): `netlist`(str)*、`analysis`(str)、`runs`(int)、`tolerance`(float)、`seed`(int)、`watch`(str)、`distribution`(str)、`options` | 运行蒙特卡洛容差分析 |
| `POST` | `/api/wb/sim/fourier` | 请求体(*必填): `netlist`(str)*、`node`(str)、`harmonics`(int)、`fundamental_hz`(float)、`options` | 运行瞬态+傅里叶 THD 谐波分析 |
| `POST` | `/api/wb/sim/svg` | 请求体(*必填): `netlist`(str)*、`width`(int) | 根据网表生成 SVG 原理图 |

### 5.6 `/api/studio` 全部接口清单（Studio 路由，共 36 个）

| 方法 | 路径 | 参数与请求体 | 功能 |
| --- | --- | --- | --- |
| `GET` | `/api/studio/health` | 无（直接调用即可） | Studio 健康检查（含策略、预设、库状态） |
| `POST` | `/api/studio/parse` | 请求体(*必填): `prompt`(str)、`use_ai`(bool) | 解析自然语言需求为结构化 PCB 规格 |
| `GET` | `/api/studio/projects` | 无（直接调用即可） | 列出最近 60 个 Studio 工程 / 新建并跑完整个 PCB 流水线 |
| `POST` | `/api/studio/projects` | 请求体(*必填): `prompt`(str)、`use_ai`(bool)、`strategy`、`chamfer`(bool?)、`layers`(int?)、`signal_width_mm`(float?)、`power_width_mm`(float?)、`min_clearance_mm`(float?) | 列出最近 60 个 Studio 工程 / 新建并跑完整个 PCB 流水线 |
| `GET` | `/api/studio/projects/{pid}` | URL参数: `pid` | 获取或删除指定 Studio 工程 |
| `DELETE` | `/api/studio/projects/{pid}` | URL参数: `pid` | 获取或删除指定 Studio 工程 |
| `POST` | `/api/studio/projects/{pid}/reroute` | URL参数: `pid`；请求体(*必填): `strategy`、`chamfer`(bool?)、`layers`(int?)、`signal_width_mm`(float?)、`power_width_mm`(float?)、`min_clearance_mm`(float?)、`only_orders`(list[int]?) | 按新策略/线宽/层数参数重新布线 |
| `GET` | `/api/studio/projects/{pid}/pins` | URL参数: `pid` | 查看元件引脚连接或批量修改引脚并重布 |
| `POST` | `/api/studio/projects/{pid}/pins` | URL参数: `pid`；请求体(*必填): `edits`、`reroute`(bool)、`strategy`、`chamfer`(bool?) | 查看元件引脚连接或批量修改引脚并重布 |
| `POST` | `/api/studio/projects/{pid}/drc` | URL参数: `pid` | 重新跑 DRC 并更新摘要 |
| `POST` | `/api/studio/projects/{pid}/video` | URL参数: `pid`；请求体(*必填): `style`、`seconds`(float)、`fps`(int) | 用本地渲染器渲染该板子的 MP4 视频 |
| `GET` | `/api/studio/projects/{pid}/videos` | URL参数: `pid` | 列出该工程已生成的视频 |
| `GET` | `/api/studio/examples` | 无（直接调用即可） | Studio 内置示例列表 |
| `POST` | `/api/studio/examples/{example_id}/materialize` | URL参数: `example_id` | 把内置示例实例化为一个真实 Studio 工程 |
| `GET` | `/api/studio/projects/{pid}/download/{kind}` | URL参数: `pid`、`kind` | 下载制造文件（12 种 kind，见 3.8） |
| `GET` | `/api/studio/cli/status` | 无（直接调用即可） | 嘉立创 EDA CLI 可执行文件检测状态 |
| `GET` | `/api/studio/cli/config` | 无（直接调用即可） | 读取或保存嘉立创 CLI 路径与凭据配置 |
| `POST` | `/api/studio/cli/config` | 请求体(*必填): `executable`(str?)、`app_id`(str?)、`app_key`(str?)、`timeout_s`(float?)、`templates` | 读取或保存嘉立创 CLI 路径与凭据配置 |
| `GET` | `/api/studio/projects/{pid}/commands` | URL参数: `pid` | 获取该项目可执行的嘉立创 CLI 命令 |
| `POST` | `/api/studio/projects/{pid}/package` | URL参数: `pid` | 生成嘉立创本地工程包（含导入脚本与说明） |
| `GET` | `/api/studio/projects/{pid}/package/file/{name}` | URL参数: `pid`、`name` | 下载工程包中指定文件（白名单校验） |
| `POST` | `/api/studio/projects/{pid}/cli/{action}` | URL参数: `pid`、`action` | 对工程执行嘉立创 CLI 动作 |
| `GET` | `/api/studio/library/stats` | 无（直接调用即可） | 本地官方封装库（EasyEDA 库）统计 |
| `GET` | `/api/studio/library/parts` | URL参数: `q`、`category`、`jlc_class`、`footprint_source`、`in_stock`、`page`、`page_size`、`sort` | 查询本地官方封装库列表 |
| `GET` | `/api/studio/library/parts/{code}` | URL参数: `code` | 查询本地官方封装库单个元件详情 |
| `POST` | `/api/studio/library/sync` | 请求体(*必填): `keyword`(str)、`page`(int)、`page_size`(int)、`max_parts`(int)、`library_type`、`fetch_detail`(bool) | 从嘉立创同步单个关键词元件入库 |
| `GET` | `/api/studio/library/presets` | 无（直接调用即可） | 库同步预设关键词列表 |
| `POST` | `/api/studio/library/sync-batch` | 请求体(*必填): `preset_ids`(list[str]?)、`keywords`(list[str]?)、`all_presets`(bool)、`pages`(int)、`page_size`(int)、`max_parts`(int)、`library_type`、`fetch_detail`(bool)、`force_refresh`(bool)、`delay_s`(float)、`detail_delay_s`(float) | 按预设批量同步元件入库 |
| `GET` | `/api/studio/library/catalog-status` | 无（直接调用即可） | 库枚举任务当前进度状态 |
| `POST` | `/api/studio/library/enumerate` | 请求体(*必填): `scope`、`preset_ids`(list[str]?)、`keywords`(list[str]?)、`pages`(int)、`page_size`(int)、`fetch_detail`(bool)、`detail_budget`(int)、`delay_s`(float)、`detail_delay_s`(float)、`force_refresh`(bool)、`reset_cursor`(bool) | 启动后台库枚举/抓取任务 |
| `GET` | `/api/studio/library/jobs` | URL参数: `limit` | 后台同步任务列表 |
| `GET` | `/api/studio/library/jobs/{job_id}` | URL参数: `job_id` | 查询或取消指定后台同步任务 |
| `POST` | `/api/studio/library/jobs/{job_id}/cancel` | URL参数: `job_id` | 取消指定后台同步任务 |
| `PUT` | `/api/studio/library/parts/{code}/pins` | URL参数: `code`；请求体(*必填): `pins`、`reset`(bool) | 修改库中元件引脚定义 |
| `GET` | `/api/studio/library/export` | URL参数: `fmt` | 导出本地官方封装库（JSON/CSV） |
| `GET` | `/api/studio/library/sync-log` | URL参数: `limit` | 库同步历史日志 |

---

### 5.7 直接能跑的 Python 端到端脚本

#### 例 1：调用任意内置工具（万能入口 `POST /api/wb/tools/{name}/run`）

注意请求体外面包了一层 `args`，参数名对应第十三节工具表里的字段：

```python
import urllib.request, json

def call_tool(name, args):
    req = urllib.request.Request(
        f"http://127.0.0.1:8010/api/wb/tools/{name}/run",
        data=json.dumps({"args": args}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    r = json.loads(urllib.request.urlopen(req, timeout=120).read())
    return r.get("result") if r.get("ok") else r

print(call_tool("calc_buck_duty", {"vin": 12, "vout": 5, "fsw_khz": 100, "iout": 1.5}))
print(call_tool("calc_trace_width", {"current_a": 1.0}))  # 具体字段名可先调 GET /api/wb/tools 查看 schema
```

> 小贴士：不清楚某个工具的参数名时，先 `GET http://127.0.0.1:8010/api/wb/tools` 返回的 JSON 里每个工具都带 `schema.properties`（字段名和类型）和 `schema.required`（必填列表），照填就行，绝不会错。

#### 例 2：用 Workbench Flow API 分步生成一块新板子并下载全部 8 个文件

```python
import urllib.request, json, pathlib, time

BASE = "http://127.0.0.1:8010"

def req_json(method, path, body=None, timeout=300):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))

# 1. 创建流程（策略可选 fast / balanced / quality / dense）
fl = req_json("POST", "/api/wb/flows", {
    "prompt": "60x45mm 两层绿色板，STM32F103，USB-C，SWD 调试口，2颗LED，8MHz晶振",
    "strategy": "balanced",
    "chamfer": True,
})
fid = fl["id"]
print("流程 ID:", fid)

# 2. 一步一步执行，能实时看到每一步的状态和耗时（第2步 research 含关键词查库，可能要等几十秒）
while fl["status"] == "running":
    fl = req_json("POST", f"/api/wb/flows/{fid}/next")
    cur = fl["steps"][fl["current_step"] - 1]
    print(f"完成第 {cur['index'] + 1} 步 {cur['id']}：{cur['status']}，耗时 {cur['ms']} ms")
    if cur["status"] == "error":
        raise RuntimeError(cur["error"])

pid = fl["project_id"]
print("工程 ID:", pid)

# 3. 从 Studio 下载接口把所有制造文件拉下来存到本地 out/ 目录
out = pathlib.Path("out_" + pid)
out.mkdir(exist_ok=True)
for kind, fname in [
    ("gerber.zip", "gerber.zip"), ("bom.csv", "bom.csv"), ("cpl.csv", "cpl.csv"),
    ("netlist.csv", "netlist.csv"), ("schematic.json", "schematic.json"),
    ("model.stl", "model.stl"), ("model.obj", "model.obj"), ("manifest.json", "manifest.json"),
]:
    data = urllib.request.urlopen(f"{BASE}/api/studio/projects/{pid}/download/{kind}", timeout=120).read()
    (out / fname).write_bytes(data)
    print("已保存", fname, len(data), "bytes")

# 4. 拿 BOM 里的 C 号去嘉立创实时报价
bom = req_json("GET", f"/api/wb/projects/{pid}")
codes, qty = [], {}
for row in ((bom.get("design") or {}).get("bom") or {}).get("rows") or []:
    c = row.get("part_code") or row.get("lcsc") or ""
    if c.startswith("C"):
        codes.append(c)
        qty[c] = int(row.get("qty") or 1)
if codes:
    q = req_json("POST", "/api/wb/jlc/quote", {"codes": codes, "quantities": qty})
    print("嘉立创实时报价结果：", json.dumps(q, ensure_ascii=False)[:600])
```

#### 例 3：通过 MCP JSON-RPC 调工具（`POST /api/wb/mcp/rpc`）

系统内置了标准 MCP（Model Context Protocol）支持，既能起 stdio 子进程给 Claude / Cursor 这类客户端用，也能直接 HTTP 调：

```bash
# stdio 模式启动（按行读取 JSON-RPC 请求，输出 JSON-RPC 响应）
../../.venv/Scripts/python.exe -m app.workbench.cli mcp
```

HTTP 方式调用示例：
```python
import urllib.request, json
payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
           "params": {"name": "calc_led_resistor", "arguments": {"vsupply": 5, "vf": 2, "current_mA": 10}}}
req = urllib.request.Request("http://127.0.0.1:8010/api/wb/mcp/rpc",
                             data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req).read().decode()[:600])
```
先调 `GET /api/wb/mcp/info` 可以看 MCP 服务版本、协议版本和工具数量信息。

---

## 六、三个项目实例完整讲解

这一部分回答「这些实例到底是怎么做出来的、里面有什么、我能不能照着做一个」。

### 6.1 三个实例是怎么被开发出来的（8 步流水线）

三个实例都不是手写模板拼出来的，而是用同一条 8 步流水线真跑出来的（命令 `examples build` 或 `examples.build_examples()`）：

```text
你的需求文字 (prompt)
        │
        ▼
[1] spec    需求解析   prompt_parser.parse_prompt_local()
        │            把「尺寸/层数/颜色/工艺/主控/外设」拆成结构化 spec
        ▼
[2] research 资料研究  web_search.search() + catalog 搜索关键芯片
        │            查数据手册参考链接，找出主控真料号
        ▼
[3] design  原理图/BOM design.build_design()
        │            生成元件、封装、引脚网络、网表、布局、BOM 行
        ▼
[4] route   自动布线   autorouter.route_board()
        │            两层 A* 迷宫布线 + 6 轮拆线重布取最优
        ▼
[5] drc     DRC 检查   drc.run_drc() + model3d.build_scene()
        │            报出未布通/几何违规，并生成 3D 场景
        ▼
[6] bom     立创匹配   catalog.get_store().get() / .search()
        │            每行配立创料号、库存、单价，算总成本
        ▼
[7] export  导出文件   exporters.*
        │            bom.csv / cpl.csv / netlist.csv / manifest.json /
        │            design.json / gerber.zip / model.stl / model.obj
        ▼
[8] done    完成       store.save_project() 保存到 projects/<id>/
```

**关键规矩**：上一步没产出，下一步直接报错停住；DRC 有几条报几条，绝不把 `drc_clean` 改成 true。

---

### 6.2 实例一：ATmega328P 最小系统板

- **文件夹**：`example-projects/01-atmega328-minimal/`
- **工程 ID**：`prj_ec039b8ea9` ｜ **实例 ID**：`ex_atmega328_minimal`

**① 原始需求**
> ATmega328P 最小系统板，双层绿色板，60x45mm，带 3 颗 LED、晶振、2 个按键、1 组排针，USB-C 供电，EEPROM 存储

**② 电路是怎么构成的**

```text
USB-C 5V ──► J1 TYPE-C-31-M-12（R1/R2 5.1kΩ CC 下拉）
                │
                ▼
          U2 AMS1117-3.3（输入 C1 10µF + C2 100nF，输出 C5 10µF + C7 100nF）
                │ +3V3
                ▼
   ┌───────────────────────────────────────┐
   │ U1 ATMEGA328P-AU（C14877，TQFP-32）   │
   │  ├ Y1 16MHz 晶振 + C12/C13 22pF       │
   │  ├ U3 AT24C02C EEPROM（I2C）          │
   │  ├ 3 颗 LED（R5/R6 限流）             │
   │  ├ 2 个按键 SW1 RESET / SW2 KEY1      │
   │  └ 1×8 排针 J2                        │
   └───────────────────────────────────────┘
```

**③ 规格与真实结果**

| 项目 | 值 |
| --- | --- |
| 板框 / 层数 / 颜色 / 工艺 | 60×45 mm · 2 层 · 绿油 · HASL · 1 oz 铜 |
| 元件 / 网络 / BOM | 37 个元件 · 22 条网络 · BOM 19 行 |
| 布线 | 82/86 布通（95.3%）· 58 过孔 · 线长 924.92 mm · 6 轮 · 11286 ms |
| DRC | 几何违规 0，**4 条未布通**，`drc_clean = false` |
| 未布通明细 | `USB_CC1` 的 `J1.A5`；`USB_CC2` 的 `J1.B5`；`IO_PB1` 的 `U1.13`；`XTAL_IN` 的 `U1.7` |
| 成本 | ¥3.2488 |
| 附带的 3D 视频 | `ex_atmega328_minimal_orbit.mp4`（231 KB） |

**④ 怎么解读它的 DRC**：`USB_CC1`/`USB_CC2` 没接，充电端可能不认 5V；`XTAL_IN` 没接，晶振可能不起振。所以这板子**还不能直接打样**，要在嘉立创 EDA 里把这 4 条补上、重跑 DRC 再说。

---

### 6.3 实例二：I2C 温湿度采集板

- **文件夹**：`example-projects/02-env-sensor-node/`
- **工程 ID**：`prj_4c44800861` ｜ **实例 ID**：`ex_env_sensor_node`

**① 原始需求**
> 50x35mm 两层蓝色板，STM32F103 + AHT20 温湿度传感器 + 2 颗 LED，USB-C 供电，SWD 调试口，1 组排针，快速布线

**② 电路构成**

- 主控 `STM32F103C8T6`（C8734，¥1.4404）；
- 温湿度传感器 `AHT20`（C2757850，¥0.7845，I2C 接口，配 4.7 kΩ 上拉）；
- 供电 `TYPE-C-31-M-12` + `AMS1117-3.3`，8 MHz 晶振（C367183）+ 22 pF×2；
- SWD 2×5 调试口（C225520）、1×8 排针（C55629815）、2 颗用户 LED、RESET/BOOT 按键。

**③ 规格与真实结果**

| 项目 | 值 |
| --- | --- |
| 板框 / 层数 / 颜色 / 工艺 | 58×41 mm（需求写 50×35，实际调整）· 2 层 · 蓝油 · HASL |
| 元件 / 网络 / BOM | 39 个元件 · 26 条网络 · BOM 20 行 |
| 布线 | 87/98 布通 · 65 过孔 · 线长 1081.89 mm |
| DRC | 几何违规 0，**11 条未布通**，`drc_clean = false` |
| 未布通涉及网络 | `+3V3`、`GND`、`IO_PB0`、`IO_PB11`、`LED1`、`USB_DM`、`XTAL_IN` |
| 成本 | ¥3.4367 |
| 附带的 3D 视频 | `ex_env_sensor_node_orbit.mp4`（324 KB） |

**④ 怎么解读它的 DRC**：`USB_DM` 和 `+3V3`/`GND` 有未布通，USB 和部分供电回路不通，同样必须人工补线后重跑 DRC。

---

### 6.4 实例三：WS2812 声光提示控制板

- **文件夹**：`example-projects/03-ws2812-controller/`
- **工程 ID**：`prj_1cacc4d620` ｜ **实例 ID**：`ex_ws2812_controller`

**① 原始需求**
> WS2812 灯效控制板，4 层紫色板，70x50mm，STM32F103，6 颗 WS2812 灯珠，蜂鸣器，2 个按键，2 组排针，沉金

**② 电路构成**

- 主控 `STM32F103C8T6`（C8734）；
- WS2812 灯链：`XL-5050RGBC-2812B`（C2843785，¥0.0549）×2，5V 供电、单线串接（`PB15 → LED6 → LED7`），每颗 100 nF 去耦；
- 蜂鸣器驱动：PA8 → 330 Ω 栅极电阻 → `2N7002`（C8545）低边 MOS → 蜂鸣器 `MLT-8530`（C94599）→ 5V，两端反并联 `SS34`（C8678）续流二极管；
- 4 路用户 LED（330 Ω 限流）+ 1 路电源指示、RESET/BOOT 按键、SWD 2×5 + GPIO 1×8 两组排针、Type-C + AMS1117-3.3、8 MHz 晶振。

**③ 规格与真实结果**

| 项目 | 值 |
| --- | --- |
| 板框 / 颜色 / 工艺 | 70×50 mm · 紫油（`#5b3a8c`）· 沉金 ENIG |
| 层数 | `spec` 写 **4 层**，但布线实际只走顶层 `top` 和底层 `bottom`（Gerber 也只导出 GTL/GBL 两层铜皮，根因见 6.8）⚠️ |
| WS2812 数量 | 需求 **6 颗**，实际放了 **2 颗**（LED6/LED7）⚠️ |
| 元件 / 网络 / BOM | 47 个元件 · 33 条网络 · BOM 26 行（43 件） |
| 布线 | 101/111 布通（91.0%）· 96 过孔 · 线长 1500.22 mm · 第 3 轮最优 |
| DRC | 几何违规 0，**10 条未布通**，`drc_clean = false` |
| 未布通明细 | `XTAL_OUT`:`U1.6`；`USB_DM`:`J1.B7`/`J1.A7`；`GND`:`U1.47`/`U1.35`/`U1.8`/`J2.2`；`+3V3`:`U1.9`/`U1.24`/`J2.1` |
| 成本 | ¥3.0317 |
| 附带的 3D 视频 | `ex_ws2812_controller_orbit.mp4`（318 KB） |

**④ 为什么这个实例特别值得看**：它演示了「需求没完全被满足时系统怎么办」。系统没有悄悄改需求，也没有撒谎说「做好了 6 颗、4 层」，而是把 `spec`（4 层）和 `routing`（2 层）的真实值都留下，并把偏差明确写进文档和视频，提醒你投板前先拍板。

---

### 6.5 三个实例的文件都在哪、各是什么用

三个文件夹每个里面都有这些文件：

| 文件 | 干什么用 | 什么时候打开它 |
| --- | --- | --- |
| `bom.csv` | 物料清单：位号、型号、封装、立创料号、数量、单价、库存、数据手册链接 | 买元件、贴片报价 |
| `cpl.csv` | 贴片坐标文件（X/Y/旋转/层） | 交给 SMT 贴片机 |
| `netlist.csv` | 网表：网络名 → 位号引脚、布通情况、线长、过孔 | 核对连线 |
| `gerber.zip` | Gerber 光绘 + 钻孔文件 | 上传嘉立创打样 |
| `design.json` | 完整设计数据（spec / design / routing） | 复现 3D、改设计 |
| `manifest.json` | 总清单 + DRC 违规明细 + 版权归属 | 追溯设计证据 |
| `model.stl` | 3D 打印/结构模型 | 做外壳、打印 |
| `model.obj` | 3D 预览模型 | 软件里看 3D |
| `ex_xxx_orbit.mp4` | 该板子的 3D 环绕视频 | 快速看板子长什么样 |

**怎么用这些文件下单**（人工步骤）：
1. 先补齐未布通线并重新导出 Gerber（**当前不要直接拿原 gerber.zip 投板**）；
2. 去 `https://www.jlc.com/pcb/order` 上传 `gerber.zip`，按规格选层数、颜色、工艺；
3. 去 `https://www.jlc.com/bom/order` 上传 `bom.csv` 和 `cpl.csv` 做贴片。

---

### 6.6 自己照着做第四个项目的步骤

想自己做一个新板子，按下面顺序来：

1. **写清需求**：尺寸、层数、颜色、主控型号、要哪些外设（LED、按键、传感器、排针、USB……）。越具体，解析越准。
2. **在网页生成**：打开 `http://127.0.0.1:8010/` → 「生成流程」第 1 框填入需求 → Ctrl+Enter，一路往下走；或者直接打开 `/studio` 输入需求生成工程。
3. **在芯片库核对关键料号**：去「芯片库」标签搜你的主控和关键器件，看立创料号和库存，顺手加购物车。
4. **看布线结果**：在 `/studio` 看 2D/3D 板子，不满意可以改引脚、点「重布线」。
5. **跑 DRC**：点 DRC，把未布通的线列出来。系统不会替你偷偷连，得你自己在嘉立创 EDA 里补，或者改规格重新生成。
6. **下单报价**：回 Hub「下单界面」点「获取实时报价」，看真实总价，拿到 `jlc.com` 链接后人工下单。
7. **想看视频**：在 Studio 的 Video 面板生成。

---


### 6.7 8 步流水线每一步的真实输入、输出与耗时陷阱（`flow.py` 源码级）

`app/workbench/flow.py` 里的 8 步不是摆设，每一步都在磁盘上读写真实的工程 JSON（`store.save_project(proj)`），断网或中途关掉再打开，前面已完成的步还在。逐步说明：

| 步 | ID | 具体做了什么（对应源码函数） | 产出什么字段 | 容易踩的坑 / 耗时 |
| --- | --- | --- | --- | --- |
| 1 | `spec` | `prompt_parser.parse_prompt_local(prompt)` 本地正则解析，套用 `--strategy` 与 `chamfer` | `title/mcu/layers/width_mm/height_mm/color/surface_finish/features/notes/warnings` | 纯本地正则，毫秒级；解析规则局限见 6.8 |
| 2 | `research` | `web_search.search()` 搜 2 个资料关键词（各取前 4 条引用）+ `catalog.store.search(mcu型号, limit=3, sort='stock')` 查主控现货 | `queries/citations/search_urls/errors/key_parts` | **这一步最慢**：`web_search` 要联网（失败会把错误收进 `errors` 不会崩），且 `store.search('STM32F103C8T6')` 是关键词流式扫全库块，实测约 40~60 秒 |
| 3 | `design` | `design.build_design(spec)`：选角色元件、分配立创料号、生成焊盘封装、建立网络、自动布局（放不下自动扩板框） | `components`（精简列表）、`nets`（名字+引脚数）、`bom`、`warnings` | 若扩板框后仍放不下，`design.warnings` 会写「自动布局未完全收敛」 |
| 4 | `route` | `autorouter.route_board(design, spec)`：多层尝试 + A* 迷宫寻路 + 倒角优化 | `routed_connections/total_connections/unrouted_connections/via_count/wire_length_mm/strategy/passes/chamfer/elapsed_ms` | 没有上一步的 design 会直接 `RuntimeError` 中止；单轮/多轮耗时见各实例实测 `elapsed_ms` |
| 5 | `drc` | `drc.run_drc(design, routing, spec)` + `model3d.build_scene(...)` | `clean/violation_count/counts_by_rule/checked/violations(最多前12条展示)/rules` | `clean=True` 只有在违规总数为 0（含未布通为 0）时才成立 |
| 6 | `bom` | 遍历 BOM 前 **60 行**，优先按已有 C 号 `store.get(code)`（快），缺 C 号时**最多做 6 次** `store.search(key, in_stock=True, limit=2)` 兜底匹配 | `rows(refs/comment/footprint/quantity/unit_price/lcsc/stock/match_mpn/verified)`、`line_count`、`matched`、`estimated_cost` | 兜底搜索每次是关键词扫库，若前 6 次兜底全触发，这一步可能多花好几分钟——这是为了控速做的硬上限 |
| 7 | `export` | 调 `exporters.*` 生成 8 个文件写到 `data/workbench/projects/<pid>/files/` | `files`（每个文件名和字节数）、`total_bytes` | 8 个文件固定是：`bom.csv, cpl.csv, netlist.csv, manifest.json, design.json, gerber.zip, model.stl, model.obj` |
| 8 | `done` | 汇总 `summary`（尺寸、布通率、线长、过孔数、DRC 干净与否、估算成本、总耗时）和 `next_actions` | `project_id/title/summary/artifacts/next_actions` | 流程状态变为 `done`，持久化保存 |

**状态机细节**：每个 `flow` 对象有 `status`（`running` / `done` / `error`）、`current_step`、`steps[i].status`（`pending`/`running`/`done`/`error`）和 `steps[i].error`。某步抛异常时会捕获成 `TypeError/RuntimeError: ...` 字符串写进 `step["error"]` 并把整个流程置为 `error`，前端能直接把红字错误显示出来，而不是无声卡住。

### 6.8 三个实例「需求 vs 实际」偏差的真正代码原因（查源码查到底了）

README 不藏丑，也不只说「有偏差」，而是把偏差怎么产生的源码逻辑给你翻出来。三个实例最典型的三处偏差，原因各不相同：

#### 原因 1：项目二写 `50x35mm`，结果变成 `58 × 41 mm` —— 布局放不下，板框自动外扩

- 在 `prompt_parser.py` 里，`50x35` 确实被正确识别了，`notes` 里白纸黑字写着「板框尺寸：50 × 35 mm」，且因为宽 <40 或高 <30 的边界检查（50 不小于 40，35 不小于 30）本来没报警；
- 但到了 `design.py` 的 `_place_all()` 自动布局：器件+间距摆不下这个 50×35 的框，代码里有一个**最多重试 6 次的外扩循环**——每次摆不下就把宽 `W += 8.0`、高 `H += 6.0`（毫米）：
  ```python
  for attempt in range(6):
      ok, _ = self._try_place(W, H)
      if ok:
          break
      W = round(W + 8.0, 1)
      H = round(H + 6.0, 1)
  ```
- 第一次重试后 `W = 50 + 8 = 58`，`H = 35 + 6 = 41`，这一回全部 39 个元件放下了！于是 `spec["width_mm"]`、`spec["height_mm"]`、`actual_width_mm`、`actual_height_mm` 全更新成了 `58.0` 和 `41.0`。
- 所以你在 `manifest.json` 里看到：`notes` 还是最初的 `50 × 35`（解析时写的历史记录），而 `width_mm` / `actual_width_mm` 是最终实际板框 `58 × 41`。**板子变大不是随机出错，是自动布局为了不叠放器件主动扩的。**

#### 原因 2：项目三写 `6 颗 WS2812`，结果只放了 `2 颗` —— 一条正则抢跑匹配错了数字

`prompt_parser.py` 第 211 行原文是：

```python
m = _search(r"(?:ws2812|rgb|彩灯|幻彩|灯珠)[^0-9]{0,6}(\d+)", low) or _search(r"(\d+)\s*(?:颗|个)\s*(?:ws2812|rgb|彩灯|灯珠)", low)
```

我把项目三的原文 `ws2812 灯效控制板，4 层紫色板，70x50mm，stm32f103，6 颗 ws2812 灯珠，蜂鸣器，2 个按键...` 放进这两段正则实测：

- 第一条正则里的关键词列表包含 `灯珠`：它先匹配到了后半句里的「**灯珠**」二字，然后 `[^0-9]{0,6}` 跳过了中间的非数字字符「`，蜂鸣器，`」，抓到了后面「**2 个按键**」里的 **`2`**！
- 因为 Python 的 `or` 短路，第一条正则一旦返回非空（`"2"`），就轮不到第二条正确的 `(\d+)\s*颗\s*ws2812` 去匹配 `"6 颗 ws2812"` 了！
- 另外 `prompt_parser.py` 里 `features.leds` 的默认值是 `2`，而 `design.py` 在 RGB 灯之外又按普通用户灯配置了多路指示 LED，最终板上是 4 路普通 LED（+1 电源指示）+ **2 颗可寻址 WS2812**（位号 LED6/LED7），并不是你要的 6 颗独立可寻址灯链。

**怎么避免**：如果非常在意灯珠颗数，需求文字里别写「灯珠，……，N 个按键」挨在一起，直接把 RGB 数量放在最前面写「6颗WS2812灯带控制板」（没有中间的逗号和别的数字隔开），或者生成后在 Studio 里手动加/改器件。

#### 原因 3：项目三写 `4 层紫色板`，结果只走了 2 层线、Gerber 也只有 2 层铜皮

- `layers = 4 if int(m.group(1)) >= 4 else 2` 这行解析是对的，`spec.layers = 4` 存下来了，3D 模型的板厚/标签和规格清单也写了 4 层；
- **但当前自动布线器 `autorouter.py` 只在顶层（`top` / F.Cu）和底层（`bottom` / B.Cu）建布线网格**，内层（In1.Cu / In2.Cu）没有接入 A* 搜索。我们对三个实例的 `routing.traces` 做了统计，所有走线段的 `layer` 字段取值**只有 `top` 和 `bottom`**，过孔的 `layers` 全是 `F.Cu-B.Cu`；
- 而且 `exporters.py` 的 `gerber_zip()` 里铜皮文件写死了只有两行：
  ```python
  f"{prefix}.GTL": gerber_copper(design, routing, "top", title),
  f"{prefix}.GBL": gerber_copper(design, routing, "bottom", title),
  ```
  没有 `.G1L`/`.G2L` 或 `.GP1`/`.GP2` 内层 Gerber 输出！

**结论**：现阶段这个项目要投板，**请一律按两层板理解它的自动布线产出**。`spec.layers=4` 目前只体现在规格描述和阻焊/叠层标注上，不会生成内层铜皮走线和内层光绘文件。这一点也是我在视频和 README 里反复强调的诚实边界。

### 6.9 三个实例的布线轮次与网络统计明细

下面是从 `manifest.json` 的 `routing.summary.pass_details` 和 `drc.checked` 里原样提取的真实数据（策略均为 `balanced`，过孔代价基准 8.0 格，网格间距 0.25 mm）：

#### 项目一（ATmega328P 最小系统）（工程 `prj_ec039b8ea9`）

- 布通：`82/86`（95.35%），布通网络 `18/22`，总线长 `924.92 mm`，过孔 `58`，总耗时 `11286 ms`，共跑 `6` 轮。
- DRC 检查对象：焊盘 `134`、走线段（拆段后）`856`、过孔 `58`、网络 `22`；计数 `counts_by_rule = {"unrouted_connection": 4}`。

| 轮次 | 是否拆线重布 | 过孔代价(格) | 布通连接 | 未布通连接 | 过孔数 | 线长(mm) | 本轮耗时(ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 否 | 默认 | 80 | 6 | 54 | 961.17 | 1652 |
| 2 | 否 | 默认 | 82 | 4 | 58 | 950.61 | 1115 |
| 3 | 否 | 默认 | 77 | 9 | 58 | 908.6 | 2000 |
| 4 | 否 | 默认 | 76 | 10 | 49 | 902.87 | 1547 |
| 5 | 否 | 默认 | 76 | 10 | 60 | 920.72 | 2158 |
| 6 | 否 | 默认 | 81 | 5 | 71 | 986.94 | 1578 |

未布通引脚逐条清单（`reason` 全部为 `no path`，即 A* 在剩余空间没找到通路）：

| 网络名 | 未布通引脚 | 原因 |
| --- | --- | --- |
| `USB_CC1` | `J1.A5` | `no path` |
| `USB_CC2` | `J1.B5` | `no path` |
| `IO_PB1` | `U1.13` | `no path` |
| `XTAL_IN` | `U1.7` | `no path` |

#### 项目二（I2C 温湿度采集板）（工程 `prj_4c44800861`）

- 布通：`87/98`（88.78%），布通网络 `19/26`，总线长 `1081.89 mm`，过孔 `65`，总耗时 `10537 ms`，共跑 `6` 轮。
- DRC 检查对象：焊盘 `158`、走线段（拆段后）`999`、过孔 `65`、网络 `26`；计数 `counts_by_rule = {"unrouted_connection": 11}`。

| 轮次 | 是否拆线重布 | 过孔代价(格) | 布通连接 | 未布通连接 | 过孔数 | 线长(mm) | 本轮耗时(ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 否 | 默认 | 87 | 11 | 68 | 1174.45 | 1853 |
| 2 | 否 | 默认 | 83 | 15 | 51 | 877.26 | 872 |
| 3 | 否 | 默认 | 85 | 13 | 74 | 1282.03 | 2201 |
| 4 | 否 | 默认 | 80 | 18 | 53 | 926.53 | 887 |
| 5 | 否 | 默认 | 87 | 11 | 65 | 1115.35 | 1367 |
| 6 | 否 | 默认 | 81 | 17 | 70 | 994.21 | 1558 |

未布通引脚逐条清单（`reason` 全部为 `no path`，即 A* 在剩余空间没找到通路）：

| 网络名 | 未布通引脚 | 原因 |
| --- | --- | --- |
| `USB_DM` | `J1.B7` | `no path` |
| `USB_DM` | `J1.A7` | `no path` |
| `IO_PB11` | `U1.22` | `no path` |
| `GND` | `U1.47` | `no path` |
| `GND` | `U1.23` | `no path` |
| `GND` | `U1.8` | `no path` |
| `IO_PB0` | `U1.18` | `no path` |
| `XTAL_IN` | `U1.5` | `no path` |
| `LED1` | `U1.10` | `no path` |
| `+3V3` | `R5.1` | `no path` |
| `+3V3` | `U1.9` | `no path` |

#### 项目三（WS2812 声光提示控制板）（工程 `prj_1cacc4d620`）

- 布通：`101/111`（90.99%），布通网络 `29/33`，总线长 `1500.22 mm`，过孔 `96`，总耗时 `15899 ms`，共跑 `6` 轮。
- DRC 检查对象：焊盘 `177`、走线段（拆段后）`1195`、过孔 `96`、网络 `33`；计数 `counts_by_rule = {"unrouted_connection": 10}`。

| 轮次 | 是否拆线重布 | 过孔代价(格) | 布通连接 | 未布通连接 | 过孔数 | 线长(mm) | 本轮耗时(ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 否 | 默认 | 100 | 11 | 80 | 1459.22 | 2396 |
| 2 | 否 | 默认 | 97 | 14 | 81 | 1196.78 | 1589 |
| 3 | 否 | 默认 | 101 | 10 | 96 | 1539.06 | 1951 |
| 4 | 否 | 默认 | 100 | 11 | 83 | 1330.01 | 2016 |
| 5 | 否 | 默认 | 98 | 13 | 91 | 1475.65 | 2221 |
| 6 | 否 | 默认 | 98 | 13 | 81 | 1437.77 | 3783 |

未布通引脚逐条清单（`reason` 全部为 `no path`，即 A* 在剩余空间没找到通路）：

| 网络名 | 未布通引脚 | 原因 |
| --- | --- | --- |
| `XTAL_OUT` | `U1.6` | `no path` |
| `USB_DM` | `J1.B7` | `no path` |
| `USB_DM` | `J1.A7` | `no path` |
| `GND` | `U1.47` | `no path` |
| `GND` | `U1.35` | `no path` |
| `GND` | `U1.8` | `no path` |
| `GND` | `J2.2` | `no path` |
| `+3V3` | `U1.9` | `no path` |
| `+3V3` | `U1.24` | `no path` |
| `+3V3` | `J2.1` | `no path` |

## 七、数据与文件都在哪些目录

```text
C:\Users\appler\Desktop\lowmicrogravity\hardwareengineer\
├── README.md                                  ← 就是这份（唯一一份说明文档）
├── AGENTS.md                                  ← 设计证据契约/系统提示
├── example-projects\                          ← 三个样板项目（真实制造文件 + 视频）
│   ├── 01-atmega328-minimal\
│   ├── 02-env-sensor-node\
│   └── 03-ws2812-controller\
├── movie\                                     ← 两个讲解大视频现在放在这里（B站同款本地原片）
│   ├── HardwareEngineer_三项目实例讲解_弹幕解说版.mp4（19.69 MB，5分43秒）
│   └── HardwareEngineer_功能介绍_能做什么.mp4（11.01 MB，4分02秒）
├── lcsc-parts-7m\                             ← 729万料号的小文件导出（146个文件，共92.81MB）
│   ├── part-000.tsv.xz ... part-145.tsv.xz
│   └── manifest.json                          ← 每个文件多少条、起止料号
└── hardware-agent-console\
    ├── start-studio.bat                       ← 一键启动（端口 8010）
    ├── start-studio.sh / open-console.bat      ← Linux/Mac 启动脚本 / OpenCode 启动脚本
    ├── scripts\
    │   ├── build_showcase_video.py             ← 生成三项目视频的脚本
    │   ├── build_intro_video.py               ← 生成功能介绍视频的脚本
    │   └── export_small_files.py              ← 导出 146 个小文件的脚本
    ├── backend\
    │   ├── studio_server.py                   ← 主后端服务（SPA + /api/studio + /api/wb）
    │   └── app\
    │       ├── studio\                        ← 解析/原理图/布线/DRC/导出/3D/视频
    │       └── workbench\                     ← 分片库/仿真/实时接口/百科/流程/API/CLI
    └── frontend\src\                          ← 前端源码（hub / opencode / studio / wb / workflows）
```

### 7.1 运行时数据目录补充（不在仓库根目录但经常要找的）

| 位置 | 存什么 |
| --- | --- |
| `hardware-agent-console/backend/data/workbench/catalog/` | 14 个 `.lcs` 分片 + `manifest.json`（主库，~159 MB） |
| `hardware-agent-console/backend/data/workbench/catalog_staging.sqlite3` | 未压缩的 staging SQLite（~1.25 GB，`parts` 表），也是导出 146 个小文件的来源 |
| `hardware-agent-console/backend/data/workbench/encyclopedia_examples.json` | 硬件百科 15 条示例料号缓存（删掉它只会下次重新扫库生成，不影响知识正文） |
| `hardware-agent-console/backend/data/workbench/projects/<pid>/files/` | 走 `/api/wb/flows` 生成的工程导出的 8 个文件 |
| `C:\Users\appler\Desktop\lowmicrogravity\hardwareengineer\hardware-agent-console\backend\data\studio\runs` | 走 `/studio` 或 `POST /api/studio/projects` 创建的 Studio 工程 JSON（按 `prj_xxx.json` 存） |
| `hardware-agent-console/backend/data/studio/videos/` | Studio 里点「生成视频」渲染出的 MP4（命名 `<pid>_<style>.mp4`） |
| `hardware-agent-console/frontend/dist/` | `npm run build` 打包出的静态网页（后端 `studio_server.py` 直接托管它） |

---

## 八、常见问题（出问题先看这里）

1. **浏览器打不开 `http://127.0.0.1:8010/`？**
   后端没在跑。按 2.2 手动启动 uvicorn（或双击 `start-studio.bat`），起好后用 `curl http://127.0.0.1:8010/api/studio/health` 测一下。
2. **页面打开了，但点「芯片库」是空的 / 转圈？**
   两种情况：① 后端没起来或前端没 `npm run build` 打包——重启后端并打包；② 你输入的是关键词（比如 `STM32`）——关键词搜索要全库扫压缩块，实测约 40~45 秒，转圈是在真查，等它跑完就行。直接输精确料号（如 `C8734`）是毫秒级返回。硬件百科示例料号已做磁盘缓存，秒开。
3. **8010 端口被占用？**
   换端口：命令行加 `--port 8011`，或设环境变量 `PORT=8011` 再跑 bat；也可以按 2.5 找到占用 PID 关掉旧进程。若 `start-studio.bat` 提示 40 秒内未健康，去任务栏找那个最小化的「Hardware Agent Studio Server」窗口看具体报错。
4. **直接敲 `http://127.0.0.1:8010/opencode` 报 404？**
   这个 bug 我已经修好了（`studio_server.py` 里补了 `/opencode` 和 `/opencode/{rest:path}` 路由）。如果你是在旧进程上跑的，重启后端即可。
5. **查嘉立创实时库存/报价报错？**
   嘉立创官方接口偶尔限流或网络波动，系统对单个料号实时结果有 **120 秒内存缓存**（`CACHE_TTL = 120.0`），缓存内重复查同一料号走缓存并标 `cached: true`；稍等再试，不影响本地 729 万库查询。
6. **仿真报错、算不出来？**
   检查：① 有没有接地节点 `0` 或 `gnd`；② `M`（兆）和 `m`（毫）有没有写反；③ 非线性电路（二极管/MOS）参数太极端时牛顿迭代可能不收敛，可减小信号幅度或换 `.tran` 步长；④ 节点数超过 `120`、元件超过 `400`、输出点超过 `1500` 会触发引擎保护上限。
7. **生成出来的板子 DRC 有未布通？**
   这是正常的真实结果。系统不会把没连上的线说成连上了（`clean` 只在 0 违规时为 true）。请在嘉立创 EDA 里补线或改规格重新生成。
8. **为什么 `start-studio.bat` 打开的是 `/studio` 不是 `/`？**
   因为 bat 里写死了 `URL=http://%HOST%:%PORT%/studio`。想看主界面，浏览器手动访问 `http://127.0.0.1:8010/`。
9. **CLI 直参敲 `part C8734` 提示看不懂或查不到？**
   见 4.4：非交互直参查元件请写 `catalog get C8734`；或者不带参数运行 `python -m app.workbench.cli` 进交互界面后输 `/part C8734`。
10. **跑 `flow` 时第 2 步（research）和第 6 步（bom）卡很久？**
    第 2 步要做联网资料搜索 + 主控关键词扫库（约 40~60 秒）；第 6 步对没有 C 号的行最多做 6 次现货关键词兜底搜索（每次几十秒）。这些都是真实外部请求/全库扫描，不是死循环。不想要联网研究时可用 Studio 一键生成接口 `/api/studio/projects`（跳过 research 步）或直接用 `flow.run_pipeline`。
11. **没配 AI 模型 API Key，网页的「问 Agent / 推理」能用吗？**
    基础 PCB 生成、需求解析、元件搜索、计算工具、电路仿真、DRC、导出、报价全部不依赖大模型（本地规则驱动）。只有需要大模型对话的功能（如 `/ask` 开启 LLM 或 Agent 会话配 `use_llm=true`）需要先去「模型厂商」配置任一厂商的 Key；不配时会回退本地快速推理或提示未配置密钥。32 家支持的厂商见 13.3。
12. **点「生成视频」失败或提示 ffmpeg 找不到？**
    Studio 视频渲染依赖本机 `ffmpeg` 可执行文件（且老版本 ffmpeg 需要 `-strict -2` 才允许 aac 音频编码——仓库里两个视频生成脚本已经处理了这个参数）。另外配音用的 `edge-tts` 需要联网访问微软服务，断网时 TTS 会失败。只想看板子样子的话，网页里的 3D 视图不需要 ffmpeg。
13. **嘉立创 EDA CLI 自动化显示 `cli_no_credentials`？**
    后端检测到了本机的 `lceda-pro.EXE`，但没有 `JLC_APP_ID` / `JLC_APP_KEY` 凭据。可以在环境变量里设置，或用 `GET/POST /api/studio/cli/config` 配置。即便没有 CLI，网页上的生成、布线、DRC、导出照样全部可用（CLI 只是额外的嘉立创客户端联动）。
14. **项目三选了 4 层，为什么导出的 Gerber 里没有内层？**
    如 6.8 原因 3 所述，当前布线器和 Gerber 导出器只实现顶层（GTL）和底层（GBL）两层铜皮，所以投板请按双层板对待，别直接拿 4 层标签去下单内层板。
15. **导入嘉立创 EDA 后封装/丝印对不上或打不开 CSV？**
    导出的 CSV 都带了 UTF-8 BOM（`\ufeff`），Excel 双击能正常显示中文。导入嘉立创 EDA 时建议走 `/studio` 的「生成嘉立创工程包」，里面附了针对嘉立创专业版导入步骤的 `README.txt` 和脚本。
16. **元件库总数 7,295,367 是 774 万的 100% 吗？**
    不是，是 **94.23%**（目标 7,742,265，约 774 万）。剩余差额部分主要来自需要官方签名权限的接口枚举段，README 和视频里都按 94.23% 如实标注，没有四舍五入成「全量 100%」。

---

## 九、能做什么、不能做什么（老实说）

**能做的（真跑过）**：729 万+ 料号本地查、手写电路仿真（直流/交流/瞬态/蒙特卡洛/傅里叶/SVG）、需求自动生成 PCB 并两层布线、DRC 检查、导出全部制造文件、3D 场景与视频、嘉立创实时价/库存/报价、真实下单链接、硬件百科、多模式网页界面、命令行工具。

**不能做的（直说）**：
- 不自动下单、不自动付款；
- 不保证生成的板子一次布通（三个实例都没布通完，都要人工补线）；
- 元件库不是 100%（94.23%，差的要嘉立创签名密钥）；
- 仿真不是完整 SPICE 签核（不做高速/射频/EMC/热/寿命签核）；
- 项目三有需求与实现偏差（6 颗灯实际 2 颗、4 层实际 2 层布线），已如实标注。

---

## 十、电路仿真引擎完全手册

### 10.1 底层算法、模型与硬限制

仿真器在 `app/workbench/sim.py`，**纯 Python + NumPy 手写**，不是调的外部 SPICE 软件：

- **核心算法**：改进节点分析法（MNA）列方程 + 牛顿-拉夫逊（Newton-Raphson）迭代解非线性器件（二极管、三极管、MOS）+ `gmin` 小电导防矩阵奇异（`GMIN = 1e-10` S），热电压常数 `VT = 0.025852` V。
- **积分方法**：瞬态默认梯形法（`trap`），`options` 里可传 `{"integration": "be"}` 用向后欧拉法（更稳但数值阻尼大一点）。
- **硬保护上限**（防止误写超大网表把内存/CPU 吃满）：
  - `MAX_NODES = 120`：最多 120 个非地节点；
  - `MAX_ELEMENTS = 400`：最多 400 个元件；
  - `MAX_POINTS = 1500`：最多返回 1500 个输出采样点（记录上限参数 `options.max_record` 默认也是 1200~1500 控制）；
  - 瞬态内部最大步数默认 `max_steps = 2000`（可在 `options` 里调 `max_steps`）；
  - API `/sim/run` 还有外层超时参数 `timeout_s`（默认 30 秒）。

### 10.2 全部元件与电源波形写法

**基本元件表**（前缀字母决定器件类型，名称随便起，如 `Rload`、`Cin`）：

| 类型 | 标准写法 | 引脚顺序 / 参数说明 |
| --- | --- | --- |
| 电阻 R | `R1 in out 1k` | 两端任意顺序，单位 Ω |
| 电容 C | `C1 out 0 100n` | 单位 F |
| 电感 L | `L1 a b 10u` | 单位 H |
| 独立电压源 V | `V1 in 0 DC 5` | 正极在前负极在后；也可省略 `DC` 写 `V1 in 0 5` |
| 独立电流源 I | `I1 in 0 DC 1m` | 正方向为**从第一个节点经源流向第二个节点** |
| 二极管 D | `D1 a k LED` | 阳极为 `a` 阴极为 `k`；型号支持 `D`（普通硅管）/`LED`/`SCHOTTKY`（肖特基）/`ZENER5V1`（5.1V 稳压） |
| 三极管 Q | `Q1 c b e NPN` | 引脚顺序：**集电极 c、基极 b、发射极 e**；型号 `NPN` 或 `PNP` |
| MOS 管 M | `M1 d g s NMOS` | 引脚顺序：**漏 d、栅 g、源 s**（可选第 4 个衬底节点）；型号 `NMOS` 或 `PMOS`，Level-1 模型 |
| 运放 X | `X1 out inp inn OPAMP` 或 `X1 out inp inn vcc vee OPAMP` | 3 端简化接法或带正负电源 5 节点接法，线性模型 |
| 压控电压源 E | `E1 out 0 inp inn 100` | 增益 100，输出电压 = 100 × V(inp, inn) |
| 压控电流源 G | `G1 out 0 inp inn 1m` | 跨导 1m S |

**电源波形（跟在 V 或 I 元件节点后）**：

| 波形 | 写法 | 括号里参数顺序 |
| --- | --- | --- |
| 直流 | `DC 5`（或直接 `5`） | 数值 |
| 交流小信号 | `AC 1 90` | 幅度、相位（度，可省） |
| 正弦波 | `SIN(0 5 1k)` | 偏置 Voffset、幅度 Vamp、频率 Freq；可选追加 延迟 Td、阻尼 Theta、相位 Phase |
| 脉冲波 | `PULSE(0 5 0 1n 1n 0.5m 1m)` | 初值 v1、终值 v2、延迟 td、上升 tr、下降 tf、脉宽 pw、周期 per |
| 折线波 | `PWL(0 0 1m 5 2m 0)` | `(时间1 值1 时间2 值2 ...)` 成对写 |
| 指数波 | `EXP(...)` | 按 SPICE EXP 起止电平/时间常数解析（`sim.py` `_parse_wave` 支持） |

也可以混写，例如 `V1 in 0 DC 0 AC 1 SIN(0 1 1000)`：直流工作点用 `DC 0`，跑 `.ac` 用 `AC 1`，跑 `.tran` 用 `SIN(...)`。

### 10.3 四种分析指令与 `options` 覆盖

| 分析 | 网表指令 | `simulate(..., analysis=...)` 取值 | `options` 可覆盖的参数 |
| --- | --- | --- | --- |
| 直流工作点 | `.op` | `"op"` | — |
| 瞬态 | `.tran 10u 5m`（步长 10µs，总时长 5ms） | `"tran"` | `tstep`、`tstop`、`integration`（`trap`/`be`）、`max_steps` |
| 直流扫描 | `.dc V1 0 5 0.1`（扫描源 V1 从 0 到 5，步长 0.1） | `"dc"` | `source`、`start`、`stop`、`step` |
| 交流频响 | `.ac dec 20 1 1meg`（每十倍频 20 点，1Hz~1MHz） | `"ac"` | `sweep`（`dec`/`oct`/`lin`）、`points`、`fstart`、`fstop` |
| 自动 | 网表里写了哪个指令就跑哪个 | `"auto"`（默认） | — |

**返回值结构**：`simulate()` 返回的 JSON 里 `ok` 表示是否成功；`tran` 分析结果在 `result["tran"]` 下，包含时间数组 `t` 和各节点电压/电源电流序列；`ac` 下有幅度/相位/频率数组，可直接拿来画伯德图。如果失败，`ok=False` 并带 `error` 说明（如节点不存在、扫描源不存在等），不会直接让后端进程崩掉。

### 10.4 工程后缀与解析细节（`parse_value` 实测逻辑）

- 支持 `4k7`、`4k7Ω`、`100nF`、`10uF` 这种单位混写（会自动剥掉单位首字母查倍率，`Ω`/`µ`/`μ` 都会被自动转成标准写法）；
- 倍率表：`t`=1e12，`g`=1e9，`meg` 或 `M`=1e6，`k`=1e3，`m`=1e-3，`u`=1e-6，`n`=1e-9，`p`=1e-12，`f`=1e-15，`mil`=25.4e-6；
- **特殊照顾**：`meg` 不区分大小写都是 1e6（所以 `1meg` 很安全）；唯独单字母 `M` 是兆、`m` 是毫，这是为了兼容工程师手写习惯特意保留的大小写敏感；
- 首行如果不是合法元件开头，会被当成**电路标题**忽略（所以第一行写 `RC lowpass` 没问题）；
- 注释：行首 `*` 或行内 `//`、`;`（CLI 里 `;` 同时被用作单行分隔符，CLI 传参时用 `;` 分隔多行最方便）。

### 10.5 蒙特卡洛、傅里叶与 SVG 原理图

- **蒙特卡洛 `monte_carlo`**：参数 `runs`（次数，建议 20~500）、`tolerance`（比例，如 0.05）、`seed`（默认 `20261218`）、`watch`（盯哪个节点的电压；不填会自动挑节点）、`distribution`（`uniform` 均匀分布或 `gaussian`/`normal` 正态分布，高斯时 `tol` 作为标准差 sigma）。返回均值、标准差、min/max、p5/p50/p95、变异系数 `cv_pct`、成功次数和样本数组，方便评估电阻电容误差对电路的影响。
- **傅里叶 `fourier_from_tran`**：先跑一次 `.tran` 拿到瞬态结果，再调它算基波幅度、各次谐波幅度/频率/相对 dB 和总谐波失真 `THD`。建议 `.tran` 的时间步长足够密（一个周期至少 50~100 点），否则高频谐波会混叠导致 THD 虚高（像 4.4 节那个例子里基波 4.225V 比 5V 略小就是因为 RC 滤波衰减 + 步长离散）。
- **原理图 SVG `schematic_svg(netlist_text, width=960)`**：把网表自动排布成一张 SVG 矢量电路图（R 画锯齿、C 画双竖线、L 画线圈、二极管画三角符号等），返回 `{"svg": "<svg ...>", ...}`。直接复制 `<svg...>` 到 `.svg` 文件里用浏览器就能打开看，或者调 `POST /api/wb/sim/svg`（请求体 `{"netlist": "...", "width": 960}`）。

### 10.6 12 个内置仿真预设网表全集（前端预设原样复制）

下面 12 段全部提取自 `frontend/src/routes/workbench/simPresets.ts`，复制到 CLI `sim`、`/wb` 仿真框或 `/api/wb/sim/run` 里就能跑：

#### 预设 1：RC 充电瞬态（基础 · analysis=`auto`）

5V 脉冲经 1kΩ 给 100nF 充电，τ=100µs

```spice
* RC 充电瞬态
V1 in 0 PULSE(0 5 0 1n 1n 1m 2m)
R1 in out 1k
C1 out 0 100n
.tran 10u 1.5m
```

#### 预设 2：电阻分压（基础 · analysis=`auto`）

12V 经 10k / 4.7k 分压

```spice
* 电阻分压
V1 in 0 12
R1 in out 10k
R2 out 0 4.7k
.op
```

#### 预设 3：LED 限流（基础 · analysis=`auto`）

5V 供电，150Ω 限流，LED 约 20mA

```spice
* LED 限流电路
V1 in 0 5
R1 in a 150
D1 a 0 LED
.op
```

#### 预设 4：RC 低通滤波（滤波与谐振 · analysis=`auto`）

1kΩ + 100nF，截止频率约 1.59kHz

```spice
* RC 低通滤波器
V1 in 0 AC 1
R1 in out 1k
C1 out 0 100n
.ac dec 20 1 1meg
```

#### 预设 5：RLC 串联谐振（滤波与谐振 · analysis=`auto`）

1mH + 100nF，谐振约 15.9kHz

```spice
* RLC 串联谐振
V1 in 0 AC 1
L1 in a 1m
C1 a out 100n
R1 out 0 10
.ac dec 50 100 1meg
```

#### 预设 6：半波整流（电源与二极管 · analysis=`auto`）

10V/50Hz 正弦经二极管与 1kΩ 负载

```spice
* 半波整流电路
V1 in 0 SIN(0 10 50)
D1 in out D
R1 out 0 1k
.tran 50u 20m
```

#### 预设 7：桥式整流（电源与二极管 · analysis=`auto`）

4 只二极管桥式整流，负载 1kΩ

```spice
* 桥式整流电路
V1 a b SIN(0 12 50)
D1 a p D
D2 b p D
D3 n a D
D4 n b D
RL p n 1k
.tran 100u 20m
```

#### 预设 8：齐纳稳压（电源与二极管 · analysis=`auto`）

15V 正弦输入经 470Ω 与 5.1V 齐纳管稳压

```spice
* 齐纳稳压电路
V1 in 0 SIN(0 15 100)
R1 in out 470
D1 0 out ZENER5V1
RL out 0 1k
.tran 20u 20m
```

#### 预设 9：共射极放大电路（放大电路 · analysis=`auto`）

NPN 分压偏置，10mV/1kHz 输入，集电极输出放大

```spice
* 共射极放大电路
VCC vcc 0 12
V1 in 0 SIN(0 10m 1k)
C1 in b 10u
R1 vcc b 47k
R2 b 0 10k
RC vcc c 4.7k
RE e 0 1k
CE e 0 100u
Q1 c b e NPN
.tran 20u 4m
```

#### 预设 10：运放反相放大器（放大电路 · analysis=`auto`）

1k / 10k，增益 -10（20dB）

```spice
* 运放反相放大器
V1 in 0 AC 1
R1 in inv 1k
R2 inv out 10k
X1 out 0 inv OPAMP
.ac dec 10 1 100k
```

#### 预设 11：MOS 反相器传输特性（晶体管 · analysis=`auto`）

NMOS + 1kΩ 上拉，直流扫描输入 0→5V

```spice
* MOS 反相器传输特性
VDD vdd 0 5
V1 in 0 0
RD vdd out 1k
M1 out in 0 NMOS
.dc V1 0 5 0.1
```

#### 预设 12：PNP 偏置工作点（晶体管 · analysis=`auto`）

分压偏置 PNP，查看工作点与区域

```spice
* PNP 分压偏置
VCC vcc 0 5
R1 vcc b 20k
R2 b 0 47k
RE vcc e 1k
RC c 0 1k
Q1 c b e PNP
.op
```

---

## 十一、自动布线、DRC 规则与制造文件完全手册

### 11.1 自动布线器怎么工作的（`autorouter.py`）

- **网格**：默认 `grid_mm = 0.25 mm`（每格 0.25mm 的栅格寻路），默认信号线宽 `signal_width_mm = 0.2 mm`，电源线宽 `power_width_mm = 0.3 mm`，过孔外径 `via_diameter_mm = 0.6 mm`、钻孔 `via_drill_mm = 0.3 mm`。
- **网络布线顺序**：把网络分成电源类（`class == "power"`，按 `GND → +5V → +3V3 → 其它` 排）和信号类（按网络跨度、引脚数排序），组成几种不同先后顺序作为初始布线顺序。
- **四种策略的区别**（不是换个名字，参数真的不同）：

| 策略 ID | 过孔代价（格数折算） | 固定初始顺序数 | 额外固定种子随机重排数 | 基础最多轮数 | 特点 |
| --- | --- | --- | --- | --- | --- |
| `fast` | 9.0 | 1（短线优先+电源） | 0 | 1 | 只跑 1 轮，最快，适合粗看布局 |
| `balanced` | 8.0 | 2（信号优先 / 电源优先） | 4 | 6 | 默认策略，2 固定 + 4 种子打乱，性价比最高 |
| `quality` | 7.0 | 3（多一个长线优先顺序） | 6 | 9 | 更多重排轮次择优，过孔稍微便宜鼓励换层绕障 |
| `dense` | 5.0（交替 6.0/8.0） | 3（部分指定过孔代价） | 4（交替 6.0/8.0） | 7 | 鼓励打更多过孔换层绕开细间距拥堵区 |

> 额外重排的随机种子是写死的 6 个固定数 `(42, 7, 2024, 31415, 2718, 8887)`，所以**同一个输入跑两次结果完全一样（可复现），不会因为随机数每次不一样**。

- **优选标准（`best_key`）**：多轮跑完后按字典序比较 `(未布通连接数, 过孔总数, 总线长mm)`——第一优先级永远是**少未布通**，其次过孔少，最后线短。一旦某一轮未布通降到 `0`，立刻提前收工（`break`），不再浪费后续轮次。
- **拆线重布（rip-up & reroute）**：如果上面几轮跑完还有未布通，且 `spec.rip_up` 为真（默认开），会把「上一轮没布通的网络」揪出来优先排最前面，再额外跑最多 `rip_up_passes`（默认 3，上限 8）轮，过孔代价按 `(None, 3.0, 9.0, 18.0)` 循环尝试。
- **45° 斜角倒角（chamfer）**：默认开启，把直角拐角削成斜角缩短走线。但很负责任地做了保护——它会用真实几何 DRC 检查倒角后违规数有没有增加，在 `0.55 / 0.35 / 0.2 mm` 里挑**最大的不引入新违规**的倒角尺寸；全都不行就退回直角。这也是三个实例里 `chamfer` 有的开、部分线 `chamfered=false` 的原因。

### 11.2 DRC 全部 16 种规则代码与阈值

`drc.py` 不是只算网格格子，而是把走线、焊盘、过孔还原成精确几何图形（线段胶囊、圆、矩形）算净间距。返回的 `rules` 字典默认阈值如下（`drc_options` 可追加高级规则）：

- `min_clearance_mm`：默认 `0.2` mm（来自 spec `min_clearance_mm`）
- `edge_clearance_mm`：默认 `0.5` mm
- `min_track_mm`：最小线宽（默认检查下限 0.15 mm）
- `min_via_diameter_mm`：0.4 mm
- `min_via_annular_ring_mm`：0.1 mm
- `min_via_drill_mm`：0.2 mm

| 规则代码（`counts_by_rule` 的 key） | 是否默认启用 | 触发条件 |
| --- | --- | --- |
| `min_track_width` | 默认开启 | 走线宽度 < 最小线宽（`min_track_mm` 或 spec `min_trace_mm`，实测规则值 0.15 mm） |
| `via_annular_ring` | 默认开启 | 过孔环宽（(外径-孔径)/2）< `min_via_annular_ring_mm`（默认 0.1 mm） |
| `via_diameter` | 默认开启 | 过孔外径 < `min_via_diameter_mm`（默认 0.4 mm） |
| `via_drill` | 默认开启 | 过孔钻孔直径 < `min_via_drill_mm`（默认 0.2 mm） |
| `edge_clearance` | 默认开启 | 焊盘、走线或铜皮距板框边沿距离 < `edge_clearance_mm`（默认 0.5 mm） |
| `clearance_trace_trace` | 默认开启 | 不同网络走线间净间距 < `min_clearance_mm`（默认 0.2 mm，按线段最近距离精确算） |
| `clearance_via_trace` | 默认开启 | 过孔边缘到其他网络走线边缘净间距 < `min_clearance_mm` |
| `clearance_via_pad` | 默认开启 | 过孔与其他网络焊盘净间距 < `min_clearance_mm` |
| `clearance_trace_pad` | 默认开启 | 走线与其他网络焊盘净间距 < `min_clearance_mm` |
| `pad_overlap` | 默认开启 | 不同网络焊盘发生重叠（净间距为负且低于重叠判定） |
| `clearance_pad_pad` | 默认开启 | 不同网络焊盘净间距 < `min_clearance_mm`（同封装正常密集焊盘在规则范围内不算） |
| `clearance_via_via` | 默认开启 | 过孔与过孔净间距 < `min_clearance_mm` |
| `unrouted_connection` | 默认开启 | 布线器报告的未布通引脚（每个未布通连接报 1 条） |
| `dangling_trace` | 需 `drc_options.check_dangling_traces=true` | 走线端点没有接到同网络焊盘、过孔或其他同层走线（容差 `dangling_tolerance_mm` 默认 0.08 mm） |
| `via_count_exceeded` | 需 `drc_options.max_vias_per_net` 设数值 | 某网络的过孔数量超过设定的上限 |
| `trace_too_short` | 需 `drc_options.min_trace_length_mm` > 0 | 单段走线长度小于设定最短长度 |

**怎么读 `drc` 返回结果**：
- `violation_count` = `counts_by_rule` 所有值之和；`clean = (violation_count == 0)`。
- `shown` 是本次返回列表里放出来的违规条数（可传 `limit` 控制，`limit=0` 时不逐条塞进列表只计数，倒角检查就是这么调的）。
- **区分「几何违规」和「未布通」**：`flow.py` 和 Studio 日志里专门算了 `drc_geometry_violations`（`counts_by_rule` 里排除 `unrouted_connection` 后剩下的和）。三个实例的几何违规都是 0（说明已经画出来的线互不打架、不碰板边、宽度达标），没布通的线单独以 `unrouted_connection` 列出来，绝不混为一谈。

### 11.3 制造文件逐个格式细节

#### 1. `gerber.zip` 里有什么（固定 12 个文件）

每个 `gerber.zip` 里有以下成员（前缀 `<prefix>` 是工程 ID 清洗后的名字，例如 `prj_ec03_...`）：

| 扩展名 / 文件名 | 标准含义 | 本项目对应内容 |
| --- | --- | --- |
| `.GTL` | Top Copper 顶层铜皮 | 顶层走线 + 焊盘 |
| `.GBL` | Bottom Copper 底层铜皮 | 底层走线 + 焊盘 |
| `.GTS` / `.GBS` | Top / Bottom Solder Mask 阻焊层 | 顶/底阻焊开窗 |
| `.GTO` | Top Overlay 顶层丝印 | 顶层丝印文字/标识（无 `.GBO` 底层丝印文件） |
| `.GKO` | Board Outline 板框外形层 | 板框矩形外形 |
| `.DRL` | Excellon 钻孔文件 | 过孔/安装孔坐标与孔径 |
| `BOM.csv` | 物料清单副本 | 与单独的 `bom.csv` 相同 |
| `CPL.csv` | 贴片坐标副本 | 与单独的 `cpl.csv` 相同 |
| `Netlist.csv` | 网表副本 | 与单独的 `netlist.csv` 相同 |
| `Manifest.json` | 清单 | 工程参数、板框尺寸、层数与版权归属 |
| `README.txt` | 英文/中文说明 | 各层含义说明（`Layers: GTL top copper, ...`）与板子参数 |

#### 2. 三个 CSV 的列名（表头原样提取）

- **`bom.csv`**：`Item,Qty,Designators,Value,MPN,Package,Brand,JLCPCB Part #,Footprint Source,Unit Price (CNY),Extended (CNY),Stock,Datasheet,LCSC URL`
- **`cpl.csv`**：`Designator,Val,Package,Mid X,Mid Y,Rotation,Layer`
- **`netlist.csv`**：`Net,Class,Width (mm),Pin Count,Routed Pins,Connections,Routed,Length (mm),Vias,Pins`

`bom.csv` 和 `cpl.csv` 的列名与嘉立创 SMT 下单页面常用模板兼容（Designator / Mid X / Mid Y / Rotation / Layer 是贴片机标准叫法）。坐标单位是毫米，旋转单位是度。

---
## 十二、元件库架构、内存控制与 146 个小文件

### 12.1 分片库 `lcscat/1` 的真实结构

主库位于 `hardware-agent-console/backend/data/workbench/catalog/`，格式标识 `lcscat/1`。`manifest.json` 里的真实元数据：

| 指标 | 真实值 |
| --- | --- |
| 总料号数 | **7,295,367**（目标 7,742,265 的 **94.23%**） |
| 分片文件数 | **14** 个 `.lcs` 文件 |
| 单分片最大尺寸上限 | `12,582,912` 字节（12 MB），实际最大一片 11.64 MB |
| 每块记录数 | `block_records = 256` 条/块（按 C 号字典序排好序压缩成块） |
| 内存预算标记 | `104,857,600` 字节（100 MB），实际运行 RSS 约 28 MB |
| 建库耗时 | `93.86` 秒（从 staging SQLite 重打包） |
| 生成时间 | `2026-12-23T18:40:34Z` |

**14 个分片逐片数据**（起始/结束料号、块数）：

| 文件 | 大小 (MB) | 料号数 | 起始 C 号 | 结束 C 号 | 块数 |
| --- | --- | --- | --- | --- | --- |
| `part-000.lcs` | 11.10 | 678,912 | `C10000` | `C1650800` | 2,652 |
| `part-001.lcs` | 11.06 | 395,776 | `C1650801` | `C1753377` | 1,546 |
| `part-002.lcs` | 11.08 | 483,584 | `C17533770` | `C19288704` | 1,889 |
| `part-003.lcs` | 11.08 | 565,760 | `C19288707` | `C20562620` | 2,210 |
| `part-004.lcs` | 11.09 | 590,848 | `C20562622` | `C2418134` | 2,308 |
| `part-005.lcs` | 11.09 | 586,240 | `C2418135` | `C3194598` | 2,290 |
| `part-006.lcs` | 11.07 | 486,144 | `C3194599` | `C3749938` | 1,899 |
| `part-007.lcs` | 11.07 | 462,080 | `C3749939` | `C4181983` | 1,805 |
| `part-008.lcs` | 11.07 | 484,096 | `C4181984` | `C46593880` | 1,891 |
| `part-009.lcs` | 11.07 | 511,744 | `C46593881` | `C5095508` | 1,999 |
| `part-010.lcs` | 11.08 | 493,312 | `C5095509` | `C5689054` | 1,927 |
| `part-011.lcs` | 11.09 | 562,944 | `C5689055` | `C6477453` | 2,199 |
| `part-012.lcs` | 11.09 | 568,320 | `C6477459` | `C7436309` | 2,220 |
| `part-013.lcs` | 7.58 | 425,607 | `C7436310` | `C999999` | 1,663 |

**5 个数据来源（`sources`）及各自条数**：

| 来源标识 | 条数 | 说明 |
| --- | --- | --- |
| `jlc_api_enum` | 6,296,658 | 嘉立创官网分类枚举接口拉取的数据 |
| `jlc_enumeration` | 666,848 | 前期枚举通道数据 |
| `jlcparts_cache` | 331,811 | jlcparts 公开缓存数据集 |
| `jlc_library_seed` | 41 | 本地种子料号库 |
| `jlc_remote_sync` | 9 | 远端增量同步 |

**Top 15 元件分类（按料号数量排）**：

| 分类名（英文原库分类） | 料号数 |
| --- | --- |
| Chip Resistor - Surface Mount | 942,795 |
| Programmable Oscillators | 631,093 |
| New Arrivals | 558,959 |
| Multilayer Ceramic Capacitors MLCC - SMD/SMT | 536,693 |
| Through Hole Resistors | 480,701 |
| Pin Headers | 209,998 |
| Connector Housings | 174,835 |
| Edgeboard Connectors | 142,575 |
| Crystals | 118,616 |
| Power Inductors | 109,396 |
| ESD and Surge Protection (TVS/ESD) | 104,521 |
| Female Headers | 102,635 |
| Crystal Oscillators | 101,971 |
| Film Capacitors | 101,065 |
| Tantalum Capacitors | 100,160 |

### 12.2 为什么精确查询毫秒级、关键词搜索要 45 秒？

这不是数据库写得慢，是两种数据结构访问方式的物理差别：

- **按 C 号精确查 `store.get("C8734")`**：
  1. 看每个分片的 `first_code` / `last_code`，二分定位到哪一个 `.lcs` 分片；
  2. 读分片头部索引（`blocks` 里每块的起始/结束料号），二分定位到哪一个 256 条的压缩块；
  3. 只解压这 **1 个块**，扫 256 行找到目标返回。
  所以只读几 KB 数据，毫秒级返回，28,498 个块里只需要碰 1 个。
- **按关键词搜 `store.search("STM32")`**：
  因为 C 号有序但型号/描述没有建倒排索引，要找出所有包含 `STM32` 的记录，只能把 14 个分片里 **28,498 个压缩块逐个解压**并在内存里逐行 `tok in line.lower()` 匹配。块文本做了有上限的 LRU 缓存以守住内存预算，不会无限涨内存，但首次全扫一遍 IO+解压+字符串匹配就是要 40~45 秒。

### 12.3 `lcsc-parts-7m/`：146 个小文件怎么用（每个 <1MB，总共 92.81MB）

用户之前要求「700 万元件拆成很多个小文件，文件大小不超过 100MB」。为了同时满足**单个文件很小**和**所有文件加起来也不超 100MB**这两种理解，导出格式选了 **xz（lzma preset=6）压缩的 UTF-8 TSV**（一开始用 gzip-9 全字段压下来要 137 MB 超了总预算，换 xz 后 9 个字段一个不少还只要 92.81 MB）。

`lcsc-parts-7m/manifest.json` 关键信息：
- 文件总数：**146 个**（`part-000.tsv.xz` ~ `part-145.tsv.xz`），外加一个 `manifest.json`；
- 每文件行数：前 145 个文件每个 **50,000** 条，最后一个文件 **45,367** 条；
- 总字节：**92,814,052 字节（92.81 MB）**，最大单文件 **828,580 字节（约 0.83 MB）**；
- 每个文件第一行都是表头，9 列顺序固定：
  `code	mpn	brand	category	package	description	stock	price	source`
- 数据行示例（`part-000.tsv.xz` 前两行真实内容）：
  ```text
  C10000	LM2596S-ADJ	Texas Instruments	DC-DC Converters	TO-263-5-DDPAK	LM2596S-ADJ	0	0.3418	jlc_api_enum
  ```

**Python 直接读取这些 `.tsv.xz`（不用解压到硬盘）**：

```python
import lzma, csv, glob

for path in sorted(glob.glob("lcsc-parts-7m/part-*.tsv.xz")):
    with lzma.open(path, "rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        for row in reader:
            # row 就是 dict，键为 code/mpn/brand/category/package/description/stock/price/source
            if row["mpn"] == "STM32F103C8T6":
                print(path, row["code"], row["price"], row["stock"])
```

**用命令行解压单个文件看内容**（Linux/macOS 有 xz，Windows Git Bash 一般也自带 xz）：
```bash
xz -dc lcsc-parts-7m/part-000.tsv.xz | head -n 5
```

### 12.4 嘉立创实时接口与版权归属

- 实时单价与库存走 `app/workbench/jlc_live.py`（`live_part(code)`、`live_quote(codes, quantities)`），内存缓存 TTL 是 **120 秒**，返回里带 `cached: true/false` 标明这次是不是缓存命中。
- 下单页固定链接 `https://www.jlc.com/bom/order`，元件搜索页 `https://www.jlc.com/parts/search`。
- **红线承诺**：系统只给你报价和链接，**绝不自动提交订单、绝不自动付款**；返回 JSON 里自带提示 `最终下单与付款须由人工在 jlc.com 完成，系统不会自动下单或付款`。
- 版权归属：元件参数、封装、3D 等原始数据版权归**嘉立创EDA / EasyEDA（https://lceda.cn/ · https://easyeda.com）**所有，所有导出清单和接口都带了 `library_attribution` / `license_notice` 字段标明来源。

---

## 十三、66 个内置工具箱、32 家模型厂商与 MCP 接入

### 13.1 66 个内置工具完整清单（按 9 大功能分组）

Workbench 内置了 **66 个可直接调用的工具**（定义在 `app/workbench/tools.py`）。网页工具箱、`/tools` CLI、`POST /api/wb/tools/{name}/run`、MCP 全都共用这同一个工具注册表。

**分组统计**：

| 分组 ID | 中文分组名 | 工具数量 |
| --- | --- | --- |
| `catalog` | 立创元件库 | 6 |
| `calc` | 电子计算 | 24 |
| `pcb` | PCB 设计引擎 | 7 |
| `bom` | BOM 与选型 | 4 |
| `sim` | 电路仿真 | 10 |
| `research` | 联网研究 | 3 |
| `ai` | AI 推理与模型 | 4 |
| `legacy` | 旧版命令行 | 2 |
| `system` | 系统与项目 | 6 |

下面逐组列出所有工具的名称、中文名、功能说明和参数（加粗为必填，括号内为类型）：

#### 立创元件库（catalog，6 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `catalog_stats` | 元件库统计 | Return sharded LCSC catalog statistics (parts, shards, sizes, memory). | 无参数 |
| `catalog_search` | 搜索立创元件 | Keyword search across the sharded LCSC catalog with filters and sorting. | **`query`（string）**、`category`（string）、`package`（string）、`in_stock`（boolean）、`sort`（string）、`limit`（integer）、`offset`（integer） |
| `catalog_get` | 元件详情 | Fetch one catalog part by LCSC code (e.g. C8734). | **`code`（string）** |
| `catalog_categories` | 元件分类 | List catalog categories with part counts. | `limit`（integer） |
| `catalog_compare` | 元件对比 | Compare up to 8 parts side by side (stock, price, package, category). | **`codes`（array）** |
| `catalog_memory` | 内存占用 | Report the query engine memory budget, cache usage and RSS. | 无参数 |

#### 电子计算（calc，24 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `calc_ohm` | 欧姆定律 | Solve V=IR and P=VI from any two of voltage, current, resistance, power. | `voltage`（number）、`current`（number）、`resistance`（number）、`power`（number） |
| `calc_voltage_divider` | 电阻分压 | Compute output voltage and Thevenin impedance of a resistor divider. | **`vin`（number）**、**`r1`（number）**、**`r2`（number）** |
| `calc_rc_filter` | RC 滤波 | First-order RC low-pass cutoff frequency and time constant. | **`r`（number）**、`c`（number）、`c_value`（string） |
| `calc_lc_resonance` | LC 谐振 | LC tank resonance frequency and reactance. | `l`（number）、`c`（number）、`l_value`（string）、`c_value`（string） |
| `calc_led_resistor` | LED 限流电阻 | Compute the LED series resistor, nearest E24 value, and power dissipation. | **`vsupply`（number）**、**`vf`（number）**、**`current_mA`（number）** |
| `calc_ldo_power` | LDO 功耗与温升 | LDO dissipation, efficiency and junction temperature estimate. | **`vin`（number）**、**`vout`（number）**、**`iout`（number）**、`theta_ja`（number）、`ta`（number）、`tj_max`（number） |
| `calc_buck_duty` | Buck 占空比与电感 | Buck converter duty cycle, inductor ripple current and minimum inductance. | **`vin`（number）**、**`vout`（number）**、**`fsw_khz`（number）**、**`iout`（number）**、`ripple_ratio`（number） |
| `calc_555_astable` | 555 多谐振荡 | NE555 astable frequency, high/low times and duty cycle. | **`r1`（number）**、**`r2`（number）**、**`c_value`（string）** |
| `calc_555_monostable` | 555 单稳态 | NE555 monostable pulse width. | **`r`（number）**、**`c_value`（string）** |
| `calc_opamp_gain` | 运放增益 | Inverting / non-inverting op-amp gain and bandwidth hint. | **`topology`（string）**、`r_in`（number）、`r_f`（number）、`r1`（number）、`r2`（number）、`gbw_mhz`（number） |
| `calc_trace_width` | 走线宽度 (IPC-2221) | IPC-2221 conductor width for a current and temperature rise. | **`current_a`（number）**、`delta_t_c`（number）、`copper_oz`（number）、`layer`（string） |
| `calc_via_current` | 过孔载流 | Plated through-hole via current capacity estimate (IPC-2152 style). | **`drill_mm`（number）**、`plating_um`（number）、`delta_t_c`（number） |
| `calc_thermal` | 热设计估算 | Junction temperature from power, thermal resistance and ambient. | **`power_w`（number）**、**`theta_ja`（number）**、`ta`（number）、`tj_max`（number） |
| `calc_battery_life` | 电池续航 | Battery runtime from capacity, average current and derating. | **`capacity_mah`（number）**、**`avg_current_ma`（number）**、`derating`（number） |
| `calc_crystal_load_caps` | 晶振负载电容 | Crystal load capacitor values from CL and stray capacitance. | **`cl_pf`（number）**、`cstray_pf`（number） |
| `calc_i2c_pullup` | I2C 上拉电阻 | I2C pull-up range from bus capacitance, speed and sink current. | **`vdd`（number）**、**`bus_cap_pf`（number）**、`speed_khz`（number）、`sink_ma`（number） |
| `calc_rs485_termination` | RS-485 终端匹配 | RS-485 termination and failsafe bias resistor sizing. | `vdd`（number）、`nodes`（integer）、`z0`（number） |
| `calc_pullup` | 上拉电阻 | Pull-up resistor for a desired low-level voltage / sink current. | **`vdd`（number）**、`vol_max`（number）、`sink_ma`（number） |
| `calc_decoupling` | 去耦电容 | Bulk decoupling capacitance for a load transient and allowed ripple. | **`i_step_a`（number）**、**`dt_us`（number）**、**`dv_mv`（number）** |
| `calc_adc_resolution` | ADC 分辨率 | ADC LSB size and quantization error. | **`bits`（integer）**、**`vref`（number）** |
| `calc_pwm_duty` | PWM 占空比 | Duty cycle needed to average a target voltage from a digital output. | **`vin`（number）**、**`vout`（number）** |
| `calc_microstrip_impedance` | 微带线阻抗 | Microstrip characteristic impedance estimate (Hammerstad-Jensen simplified). | **`h_mm`（number）**、**`w_mm`（number）**、`t_mm`（number）、**`er`（number）** |
| `calc_unit_convert` | 单位换算 | Parse engineering notation (4k7, 100nF, 10uH, 2.2M) into base units. | **`value`（string）** |
| `calc_resistor_network` | 电阻串并联 | Equivalent resistance for series or parallel resistor networks. | **`resistors`（array）**、**`mode`（string）** |

#### PCB 设计引擎（pcb，7 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `pcb_parse_prompt` | 解析硬件需求 | Turn a natural-language board request into a structured hardware spec. | **`prompt`（string）** |
| `pcb_build_design` | 生成原理图与布局 | Build netlist, BOM and placement from a board request. | **`prompt`（string）** |
| `pcb_full_flow` | 完整 PCB 流程 | Run design → auto-route → DRC → 3D scene for a board request and return a compact report. | **`prompt`（string）**、`strategy`（string）、`chamfer`（boolean） |
| `pcb_route` | 自动布线 | Run the two-layer A* maze router on a board request, with rip-up and reroute on failed nets. | **`prompt`（string）**、`strategy`（string）、`rip_up_passes`（number） |
| `pcb_drc` | 设计规则检查 | Run DRC on a board request. Optional checks: dangling traces, per-net via limit and minimum trace length. | **`prompt`（string）**、`drc_options`（object） |
| `pcb_manufacturability` | 可制造性评分 | Score routing completeness, layer balance, via density and DRC risk with concrete improvement advice. | **`prompt`（string）** |
| `pcb_export` | 导出制造文件 | Export Gerber/BOM/CPL/netlist/manifest/STL for a board request (text or size summary). | **`prompt`（string）**、**`kind`（string）**、`max_chars`（integer） |

#### BOM 与选型（bom，4 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `bom_parse` | 解析 BOM CSV | Parse a BOM CSV (columns: designator/comment/footprint/quantity or Chinese aliases). | **`csv_text`（string）** |
| `bom_cost` | BOM 成本 | Sum BOM line costs with quantities and optional assembly overhead. | **`items`（array）**、`overhead_pct`（number） |
| `bom_match_lcsc` | BOM 匹配立创料号 | Match BOM lines to LCSC catalog parts with stock/price and estimate cost. | **`items`（array）**、`in_stock`（boolean） |
| `bom_risk_check` | BOM 风险检查 | Flag BOM lines that are out of stock, missing price, or have no catalog match. | **`items`（array）** |

#### 电路仿真（sim，10 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `sim_run` | 电路仿真（自动分析） | Simulate a SPICE-like netlist. Analysis auto-detects .tran/.dc/.ac/.op or infer from sources; returns node waveforms, metrics and operating point. | **`netlist`（string）**、`analysis`（string）、`tstop`（number）、`tstep`（number）、`source`（string）、`start`（number）、`stop`（number）、`step`（number）、`fstart`（number）、`fstop`（number）、`points`（number）、`sweep`（string）、`max_steps`（number）、`integration`（string）、`max_points`（number） |
| `sim_parse_netlist` | 解析网表 | Parse and validate a netlist: nodes, elements, analyses and warnings (no simulation). | **`netlist`（string）** |
| `sim_op` | 直流工作点 | Solve the DC operating point: node voltages, branch currents, device operating points (diode/BJT/MOS/op-amp regions). | **`netlist`（string）** |
| `sim_tran` | 瞬态仿真 | Transient (time-domain) simulation: waveforms for all nodes, min/max/rms/frequency/rise-time metrics. | **`netlist`（string）**、`tstop`（number）、`tstep`（number）、`max_steps`（number）、`integration`（string）、`max_points`（number） |
| `sim_dc` | 直流扫描 | DC sweep of a voltage/current source: sweep values and node voltage curves. | **`netlist`（string）**、`source`（string）、`start`（number）、`stop`（number）、`step`（number）、`max_points`（number） |
| `sim_ac` | 交流小信号分析 | AC small-signal frequency response: gain in dB and phase for every node, -3 dB cutoff frequencies, bandwidth. | **`netlist`（string）**、`fstart`（number）、`fstop`（number）、`points`（number）、`sweep`（string）、`max_points`（number） |
| `sim_help` | 仿真语法帮助 | Netlist syntax reference for the simulation engine (elements, sources, directives, suffixes). | 无参数 |
| `sim_monte_carlo` | 蒙特卡洛容差分析 | Deterministic seeded Monte Carlo: perturb R/C/L tolerances and report mean, sigma, percentiles and histogram for one observed node. | **`netlist`（string）**、`analysis`（string）、`runs`（number）、`tolerance`（number）、`seed`（number）、`watch`（string）、`distribution`（string）、`max_points`（number） |
| `sim_fourier` | 傅里叶与失真分析 | Fourier/THD analysis of a transient waveform: harmonic amplitudes, THD percent, SNR and DC offset (hand-written DFT). | **`netlist`（string）**、`node`（string）、`harmonics`（number）、`fundamental_hz`（number）、`tstop`（number）、`tstep`（number）、`max_points`（number） |
| `sim_svg` | 导出 SVG 原理图 | Render a netlist into a hand-written SVG schematic with wires, rails, symbols and labels (no drawing library). | **`netlist`（string）**、`width`（number） |

#### 联网研究（research，3 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `web_search` | 联网搜索 | Search the web (Bing, Stack Exchange, GitHub) with caching. | **`query`（string）**、`limit`（integer） |
| `datasheet_lookup` | 数据手册检索 | Find datasheet links for a part number via web search. | **`part`（string）** |
| `research_hardware` | 硬件综合调研 | Combine web search, catalog lookups and local reasoning for a hardware topic. | **`query`（string）** |

#### AI 推理与模型（ai，4 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `reason` | 快速推理 | Run the fast reasoning pipeline: local analysis → parallel evidence → LLM synthesis → self-check. | **`query`（string）**、`use_web`（boolean）、`use_llm`（boolean）、`depth`（string） |
| `providers_list` | 模型厂商列表 | List all supported LLM providers with key status (masked). | 无参数 |
| `providers_status` | 当前模型状态 | Show the active provider/model and whether a key is configured. | 无参数 |
| `llm_chat` | 调用大模型 | Send a prompt to the active (or specified) LLM provider. | **`prompt`（string）**、`provider`（string）、`model`（string）、`temperature`（number）、`max_tokens`（integer） |

#### 旧版命令行（legacy，2 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `legacy_commands` | 旧版 CLI 命令 | List commands of the legacy hw_audit / hardwareengineer CLI. | 无参数 |
| `legacy_run` | 运行旧版 CLI | Run a legacy CLI command (e.g. 'engine list', 'modes', 'taxonomy', 'calc 4k7') and capture output. | **`args`（string）**、`timeout_s`（number） |

#### 系统与项目（system，6 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `system_overview` | 系统总览 | Catalog, providers, tools, legacy CLI and examples at a glance. | 无参数 |
| `project_list` | 项目列表 | List generated workbench projects (no absolute paths). | 无参数 |
| `project_get` | 项目详情 | Get a generated project by id. | **`id`（string）** |
| `example_list` | 示例项目列表 | List the three example projects generated outside the agent. | 无参数 |
| `example_get` | 示例项目详情 | Get one example project by id. | **`id`（string）** |
| `tool_list` | 工具列表 | List registered tools, optionally filtered by group. | `group`（string） |

### 13.2 工具调用的三种方式

1. **CLI 交互模式**：`/tools calc` 只看计算器分组；`/toolinfo calc_led_resistor` 打印完整 JSON Schema；`/tool calc_led_resistor {"vsupply":5,"vf":2,"current_mA":10}` 直接运行。
2. **CLI 直参模式**：`python -m app.workbench.cli tool calc_led_resistor '{"vsupply":5,"vf":2,"current_mA":10}'`（见 4.4 实测输出）。
3. **HTTP API**：`POST /api/wb/tools/{name}/run`，请求体 `{"args": {...}}`（见 5.7 例 1）。

### 13.3 32 家 AI 模型厂商完整列表（接大模型时用）

系统内置了 32 家模型厂商配置（OpenAI 兼容接口为主），既可以设环境变量，也可以在网页「模型厂商」或用 CLI `/provider set <id> <key> [model]` 配置（配好后写入本地配置文件，`/provider test <id>` 会真发一次请求测试延迟和连通性并返回毫秒数）。

当前未设置默认模型时的默认项信息：`default = deepseek`，`configured` 数量 = `[]`（未配置 API Key 时为空列表）。

| 厂商 ID | 厂商名称 | 推荐模型（第一个为常用默认） | 可用环境变量名 |
| --- | --- | --- | --- |
| `deepseek` | DeepSeek | `deepseek-chat`、`deepseek-reasoner` | `WB_DEEPSEEK_API_KEY`、`DEEPSEEK_API_KEY` |
| `mimo` | Xiaomi MiMo | `mimo-v2-flash` | `WB_MIMO_API_KEY`、`MIMO_API_KEY` |
| `doubao` | Doubao (Volcano Ark) | `doubao-seed-1-6-250615`、`doubao-1-5-pro-32k-250115`、`doubao-1-5-lite-32k-250115` | `WB_DOUBAO_API_KEY`、`ARK_API_KEY`、`DOUBAO_API_KEY` |
| `glm` | Zhipu GLM | `glm-4.6`、`glm-4.5-air`、`glm-4.5-flash` | `WB_GLM_API_KEY`、`ZHIPUAI_API_KEY`、`ZHIPU_API_KEY` |
| `kimi` | Kimi (Moonshot) | `kimi-k2-0905-preview`、`kimi-k2-turbo-preview`、`moonshot-v1-32k` | `WB_KIMI_API_KEY`、`MOONSHOT_API_KEY`、`KIMI_API_KEY` |
| `opencode` | OpenCode Zen | `grok-code`、`qwen3-coder`、`kimi-k2` | `WB_OPENCODE_API_KEY`、`OPENCODE_API_KEY` |
| `gemini` | Google Gemini | `gemini-2.5-pro`、`gemini-2.5-flash`、`gemini-2.5-flash-lite` | `WB_GEMINI_API_KEY`、`GEMINI_API_KEY`、`GOOGLE_API_KEY` |
| `openai` | ChatGPT (OpenAI) | `gpt-5`、`gpt-4.1`、`gpt-4o` | `WB_OPENAI_API_KEY`、`OPENAI_API_KEY`、`CHATGPT_API_KEY` |
| `claude` | Claude (Anthropic) | `claude-sonnet-4-5`、`claude-opus-4-1`、`claude-haiku-4-5` | `WB_CLAUDE_API_KEY`、`ANTHROPIC_API_KEY`、`CLAUDE_API_KEY` |
| `grok` | Grok (xAI) | `grok-4`、`grok-4-fast-reasoning`、`grok-code-fast-1` | `WB_GROK_API_KEY`、`XAI_API_KEY`、`GROK_API_KEY` |
| `qwen` | Qwen (DashScope) | `qwen3-coder-plus`、`qwen-max`、`qwen-plus` | `WB_QWEN_API_KEY`、`DASHSCOPE_API_KEY`、`QWEN_API_KEY` |
| `mistral` | Mistral | `mistral-large-latest`、`magistral-medium-latest`、`codestral-latest` | `WB_MISTRAL_API_KEY`、`MISTRAL_API_KEY` |
| `huggingface` | Hugging Face | `Qwen/Qwen3-Coder-480B-A35B-Instruct`、`deepseek-ai/DeepSeek-V3.1`、`meta-llama/Llama-3.3-70B-Instruct` | `WB_HUGGINGFACE_API_KEY`、`HF_TOKEN`、`HUGGINGFACE_API_KEY` |
| `minimax` | MiniMax | `MiniMax-M2`、`MiniMax-Text-01`、`abab6.5s-chat` | `WB_MINIMAX_API_KEY`、`MINIMAX_API_KEY` |
| `cohere` | Cohere | `command-a-03-2025`、`command-r-plus` | `WB_COHERE_API_KEY`、`COHERE_API_KEY` |
| `stepfun` | StepFun | `step-2-16k`、`step-1v-8k` | `WB_STEPFUN_API_KEY`、`STEPFUN_API_KEY` |
| `baichuan` | Baichuan | `Baichuan4`、`Baichuan3-Turbo` | `WB_BAICHUAN_API_KEY`、`BAICHUAN_API_KEY` |
| `hunyuan` | Tencent Hunyuan | `hunyuan-turbos-latest`、`hunyuan-t1-latest` | `WB_HUNYUAN_API_KEY`、`HUNYUAN_API_KEY` |
| `ernie` | Baidu ERNIE | `ernie-4.5-turbo-128k`、`ernie-x1-turbo-32k` | `WB_ERNIE_API_KEY`、`QIANFAN_API_KEY` |
| `spark` | iFlytek Spark | `4.0Ultra`、`generalv3.5` | `WB_SPARK_API_KEY`、`SPARK_API_KEY` |
| `yi` | 01.AI Yi | `yi-lightning`、`yi-large` | `WB_YI_API_KEY`、`YI_API_KEY` |
| `siliconflow` | SiliconFlow | `deepseek-ai/DeepSeek-V3.1`、`Qwen/Qwen3-Coder-480B-A35B-Instruct` | `WB_SILICONFLOW_API_KEY`、`SILICONFLOW_API_KEY` |
| `groq` | Groq | `llama-3.3-70b-versatile`、`kimi-k2-instruct` | `WB_GROQ_API_KEY`、`GROQ_API_KEY` |
| `together` | Together AI | `deepseek-ai/DeepSeek-V3.1`、`Qwen/Qwen3-Coder` | `WB_TOGETHER_API_KEY`、`TOGETHER_API_KEY` |
| `fireworks` | Fireworks AI | `accounts/fireworks/models/deepseek-v3`、`accounts/fireworks/models/qwen3-coder` | `WB_FIREWORKS_API_KEY`、`FIREWORKS_API_KEY` |
| `cerebras` | Cerebras | `llama-3.3-70b`、`qwen-3-coder-480b` | `WB_CEREBRAS_API_KEY`、`CEREBRAS_API_KEY` |
| `sambanova` | SambaNova | `DeepSeek-V3.1`、`Meta-Llama-3.3-70B-Instruct` | `WB_SAMBANOVA_API_KEY`、`SAMBANOVA_API_KEY` |
| `nebius` | Nebius | `deepseek-ai/DeepSeek-V3.1`、`Qwen/Qwen3-Coder-480B` | `WB_NEBIUS_API_KEY`、`NEBIUS_API_KEY` |
| `novita` | Novita AI | `deepseek/deepseek-v3.1`、`qwen/qwen3-coder` | `WB_NOVITA_API_KEY`、`NOVITA_API_KEY` |
| `ollama` | Ollama (local) | `qwen3:8b`、`llama3.2:3b`、`deepseek-r1:8b` | `WB_OLLAMA_API_KEY`、`OLLAMA_API_KEY` |
| `github-models` | GitHub Models | `gpt-4o`、`DeepSeek-V3` | `WB_GITHUB_MODELS_API_KEY`、`GITHUB_MODELS_API_KEY` |
| `custom` | Custom OpenAI-compatible | `custom-model` | `WB_CUSTOM_API_KEY`、`CUSTOM_LLM_API_KEY` |

**配密钥示例**：

```bash
# 方式 1：环境变量（只对当前终端窗口有效）
export DEEPSEEK_API_KEY="sk-xxxxxxxx"
# Windows cmd: set DEEPSEEK_API_KEY=sk-xxxxxxxx

# 方式 2：CLI 持久化保存（写入 providers 配置文件）
../../.venv/Scripts/python.exe -m app.workbench.cli provider set deepseek sk-xxxxxxxx deepseek-chat

# 方式 3：HTTP 接口保存并设为默认
curl -X POST http://127.0.0.1:8010/api/wb/providers/deepseek -H "Content-Type: application/json" -d "{\"api_key\":\"sk-xxxxxxxx\",\"model\":\"deepseek-chat\",\"make_default\":true}"
```

配好后可以测连通性：`python -m app.workbench.cli provider test deepseek`；设默认：`provider default deepseek deepseek-chat`。

### 13.4 MCP（Model Context Protocol）接入方式

支持两种标准 MCP 传输方式：
1. **stdio 模式**：在 MCP 客户端配置里加一条命令，运行 `python -m app.workbench.cli mcp`（工作目录设为 `hardware-agent-console/backend`），它会从标准输入逐行读 JSON-RPC 2.0 请求，往标准输出写响应，支持 `initialize`、`tools/list`、`tools/call`、`prompts/list` 等方法。
2. **HTTP 模式**：直接调已启动后端里的 `GET /api/wb/mcp/info` 和 `POST /api/wb/mcp/rpc`（示例见 5.7 例 3）。

---

## 十四、交付物、视频与文档索引

### 14.1 两个独立讲解视频 + B 站链接

- **B 站视频链接**：<https://www.bilibili.com/video/BV15WSszqERh/>
- **本地视频 1**：`movie/HardwareEngineer_三项目实例讲解_弹幕解说版.mp4`（19.69 MB，5 分 43 秒，1280×720，15fps，H.264+AAC，带中文 AI 配音解说、底部字幕、顶部滚动弹幕；注：视频已移到根目录 `movie/` 文件夹）
  - 内容大纲：开场介绍 → 项目一（平面俯视图、装配演示、3D 环绕、走线巡检、DRC 逐项核对）→ 项目二同视角展开 → 项目三同视角展开（重点指出 6 颗灯实际 2 颗、4 层实际走 2 层线两处偏差）→ 总结三个项目为什么不能直接投板、要怎么补线。
- **本地视频 2**：`movie/HardwareEngineer_功能介绍_能做什么.mp4`（11.01 MB，4 分 02 秒，同样 1280×720 带解说字幕弹幕，同样在根目录 `movie/` 下）
  - 内容大纲：项目一句话定位 → 8 大核心能力逐一卡片讲解（729 万分片元件库、Hub 三种交互模式、手写电路仿真动态波形、3D 板子与制造文件、诚实 DRC、嘉立创实时价格与不下单红线、15 条硬件百科、多工具底盘）→ 「能做与不能做」边界收尾。
- **示例文件夹内短视频**：`example-projects/*/` 下各有一个 `ex_*_orbit.mp4`（200~330 KB 的 3D 环绕展示小短片），是构建示例时同步渲染的。

### 14.2 重新生成这些视频 / 小文件的脚本（都在 `hardware-agent-console/scripts/`）

| 脚本 | 干什么 | 运行方式（在 `hardware-agent-console` 目录下） |
| --- | --- | --- |
| `scripts/build_showcase_video.py` | 重新生成三项目弹幕解说视频（调真实场景渲染 + edge-tts 配音） | `../.venv/Scripts/python.exe scripts/build_showcase_video.py` |
| `scripts/build_intro_video.py` | 重新生成功能介绍视频 | `../.venv/Scripts/python.exe scripts/build_intro_video.py` |
| `scripts/export_small_files.py` | 从 `catalog_staging.sqlite3` 重新导出 146 个 xz-TSV 小文件（带总大小 <100MB 断言校验） | `../.venv/Scripts/python.exe scripts/export_small_files.py` |

> 跑视频脚本前确认 `.venv` 里装了 `edge-tts`，并且系统里有 `ffmpeg`（如果 PATH 里没找到脚本会自动找内置路径）；TTS 配音需要联网。

---

## 附录：三个项目的完整 BOM 逐行数据

下面三张表是从各自 `bom.csv` 原样整理的，料号、单价、库存、封装都是真实的。单价和库存是生成那天的快照，实际以下单时嘉立创接口为准。

### 项目一：ATmega328P 最小系统板

| # | 数量 | 位号 | 值/用途 | 型号 | 封装 | 立创料号 | 单价 ¥ | 小计 ¥ | 库存 |
| ---: | ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| 1 | 1 | U2 | AMS1117-3.3 | AMS1117-3.3 | SOT-223 | C6186 | 0.2002 | 0.2002 | 626404 |
| 2 | 1 | J2 | GPIO 扩展排针 1×8 | SH-PZ254V-1x8P | Plugin,P=2.54mm | C55629815 | 0.0612 | 0.0612 | 939 |
| 3 | 1 | U3 | AT24C02C-SSHM-T | AT24C02C-SSHM-T | SOIC-8 | C6203 | 0.1859 | 0.1859 | 157346 |
| 4 | 1 | LED1 | 电源指示 LED | KT-0603G | 0603 | C12624 | 0.0118 | 0.0118 | 389243 |
| 5 | 1 | LED3 | 用户 LED2 | KT-0603G | 0603 | C12624 | 0.0118 | 0.0118 | 389243 |
| 6 | 1 | LED2 | 用户 LED1 | KT-0603R | 0603 | C2286 | 0.0076 | 0.0076 | 9704988 |
| 7 | 1 | U1 | ATMEGA328P-AU | ATMEGA328P-AU | TQFP-32 | C14877 | 2.2932 | 2.2932 | 37939 |
| 8 | 1 | J1 | TYPE-C-31-M-12 | TYPE-C-31-M-12 | SMD | C165948 | 0.1859 | 0.1859 | 166489 |
| 9 | 1 | Y1 | 16 MHz 3225 | X322516MLB4SI | SMD3225-4P | C13738 | 0.0914 | 0.0914 | 228599 |
| 10 | 8 | C2 C4 C6 C7 C8 C9 C11 C14 | 100nF | CL10B104KB8NNNC | 0603 | C1591 | 0.0056 | 0.0448 | 2164066 |
| 11 | 2 | C12 C13 | 22pF | CL10C220JB8NNNC | 0603 | C1653 | 0.0078 | 0.0156 | 2205123 |
| 12 | 4 | C1 C3 C5 C10 | 10uF | CL21A106KAYNNNE | CAPACITOR-0603 | C15850 | 0.0220 | 0.0880 | 7090792 |
| 13 | 1 | R4 | 1K | 0603WAF1001T5E | 0603 | C21190 | 0.0015 | 0.0015 | 30996490 |
| 14 | 1 | R3 | 10K | 0603WAF1002T5E | 0603 | C25804 | 0.0017 | 0.0017 | 41168688 |
| 15 | 2 | R5 R6 | 330Ω | 0603WAF3300T5E | 0603 | C23138 | 0.0014 | 0.0028 | 2506315 |
| 16 | 2 | R7 R8 | 4.7K | 0603WAF4701T5E | 0603 | C23162 | 0.0016 | 0.0032 | 16492799 |
| 17 | 2 | R1 R2 | 5.1K | 0603WAF5101T5E | 0603 | C23186 | 0.0015 | 0.0030 | 13148659 |
| 18 | 1 | SW1 | 复位按键 RESET | TS-1187A-B-A-B | SMD-4P,5.1x5.1mm | C318884 | 0.0196 | 0.0196 | 429207 |
| 19 | 1 | SW2 | 用户按键 KEY1 | TS-1187A-B-A-B | SMD-4P,5.1x5.1mm | C318884 | 0.0196 | 0.0196 | 429207 |
| | | | | | | **合计** | | **¥3.2488** | |

### 项目二：I2C 温湿度采集板

| # | 数量 | 位号 | 值/用途 | 型号 | 封装 | 立创料号 | 单价 ¥ | 小计 ¥ | 库存 |
| ---: | ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| 1 | 1 | U2 | AMS1117-3.3 | AMS1117-3.3 | SOT-223 | C6186 | 0.2002 | 0.2002 | 626404 |
| 2 | 1 | J2 | GPIO 扩展排针 1×8 | SH-PZ254V-1x8P | Plugin,P=2.54mm | C55629815 | 0.0612 | 0.0612 | 939 |
| 3 | 1 | U3 | AHT20 | AHT20 | SENSOR-SMD | C2757850 | 0.7845 | 0.7845 | 26236 |
| 4 | 1 | LED1 | 电源指示 LED | KT-0603G | 0603 | C12624 | 0.0118 | 0.0118 | 389243 |
| 5 | 1 | LED3 | 用户 LED2 | KT-0603G | 0603 | C12624 | 0.0118 | 0.0118 | 389243 |
| 6 | 1 | LED2 | 用户 LED1 | KT-0603R | 0603 | C2286 | 0.0076 | 0.0076 | 9704988 |
| 7 | 1 | U1 | STM32F103C8T6 | STM32F103C8T6 | LQFP-48 | C8734 | 1.4404 | 1.4404 | 202240 |
| 8 | 1 | J3 | SWD 调试口 2×5 | A2541WV-2x5P | Plugin,P=2.54mm | C225520 | 0.1817 | 0.1817 | 7337 |
| 9 | 1 | J1 | TYPE-C-31-M-12 | TYPE-C-31-M-12 | SMD | C165948 | 0.1859 | 0.1859 | 166489 |
| 10 | 1 | Y1 | 8 MHz 3225 | XXDCELNANF-8MHZ | SMD3225-4P | C367183 | 0.3501 | 0.3501 | 4919 |
| 11 | 8 | C2 C4 C6 C7 C8 C9 C11 C14 | 100nF | CL10B104KB8NNNC | 0603 | C1591 | 0.0056 | 0.0448 | 2164066 |
| 12 | 2 | C12 C13 | 22pF | CL10C220JB8NNNC | 0603 | C1653 | 0.0078 | 0.0156 | 2205123 |
| 13 | 4 | C1 C3 C5 C10 | 10uF | CL21A106KAYNNNE | CAPACITOR-0603 | C15850 | 0.0220 | 0.0880 | 7090792 |
| 14 | 1 | R5 | 1K | 0603WAF1001T5E | 0603 | C21190 | 0.0015 | 0.0015 | 30996490 |
| 15 | 2 | R3 R4 | 10K | 0603WAF1002T5E | 0603 | C25804 | 0.0017 | 0.0034 | 41168688 |
| 16 | 2 | R6 R7 | 330Ω | 0603WAF3300T5E | 0603 | C23138 | 0.0014 | 0.0028 | 2506315 |
| 17 | 2 | R8 R9 | 4.7K | 0603WAF4701T5E | 0603 | C23162 | 0.0016 | 0.0032 | 16492799 |
| 18 | 2 | R1 R2 | 5.1K | 0603WAF5101T5E | 0603 | C23186 | 0.0015 | 0.0030 | 13148659 |
| 19 | 1 | SW1 | 复位按键 RESET | TS-1187A-B-A-B | SMD-4P,5.1x5.1mm | C318884 | 0.0196 | 0.0196 | 429207 |
| 20 | 1 | SW2 | BOOT 按键 | TS-1187A-B-A-B | SMD-4P,5.1x5.1mm | C318884 | 0.0196 | 0.0196 | 429207 |
| | | | | | | **合计** | | **¥3.4367** | |

### 项目三：WS2812 声光提示控制板

| # | 数量 | 位号 | 值/用途 | 型号 | 封装 | 立创料号 | 单价 ¥ | 小计 ¥ | 库存 |
| ---: | ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| 1 | 1 | U2 | AMS1117-3.3 | AMS1117-3.3 | SOT-223 | C6186 | 0.2002 | 0.2002 | 626404 |
| 2 | 1 | J2 | GPIO 扩展排针 1×8 | SH-PZ254V-1x8P | Plugin,P=2.54mm | C55629815 | 0.0612 | 0.0612 | 939 |
| 3 | 1 | LED4 | 用户 LED3 | KT-0603B | 0603 | C2288 | 0.0105 | 0.0105 | 301084 |
| 4 | 1 | LED1 | 电源指示 LED | KT-0603G | 0603 | C12624 | 0.0118 | 0.0118 | 389243 |
| 5 | 1 | LED3 | 用户 LED2 | KT-0603G | 0603 | C12624 | 0.0118 | 0.0118 | 389243 |
| 6 | 1 | LED2 | 用户 LED1 | KT-0603R | 0603 | C2286 | 0.0076 | 0.0076 | 9704988 |
| 7 | 1 | LED5 | 用户 LED4 | KT-0603R | 0603 | C2286 | 0.0076 | 0.0076 | 9704988 |
| 8 | 1 | U1 | STM32F103C8T6 | STM32F103C8T6 | LQFP-48 | C8734 | 1.4404 | 1.4404 | 202240 |
| 9 | 1 | Q1 | 2N7002 蜂鸣器驱动 | 2N7002 | SOT-23 | C8545 | 0.0150 | 0.0150 | 4737679 |
| 10 | 1 | J3 | SWD 调试口 2×5 | A2541WV-2x5P | Plugin,P=2.54mm | C225520 | 0.1817 | 0.1817 | 7337 |
| 11 | 1 | J1 | TYPE-C-31-M-12 | TYPE-C-31-M-12 | SMD | C165948 | 0.1859 | 0.1859 | 166489 |
| 12 | 1 | LED6 | WS2812 RGB 灯珠 1 | XL-5050RGBC-2812B | SMD5050-4P | C2843785 | 0.0549 | 0.0549 | 272874 |
| 13 | 1 | LED7 | WS2812 RGB 灯珠 2 | XL-5050RGBC-2812B | SMD5050-4P | C2843785 | 0.0549 | 0.0549 | 272874 |
| 14 | 1 | Y1 | 8 MHz 3225 | XXDCELNANF-8MHZ | SMD3225-4P | C367183 | 0.3501 | 0.3501 | 4919 |
| 15 | 9 | C2 C4 C6 C7 C8 C9 C11 C14 C15 | 100nF | CL10B104KB8NNNC | 0603 | C1591 | 0.0056 | 0.0504 | 2164066 |
| 16 | 2 | C12 C13 | 22pF | CL10C220JB8NNNC | 0603 | C1653 | 0.0078 | 0.0156 | 2205123 |
| 17 | 4 | C1 C3 C5 C10 | 10uF | CL21A106KAYNNNE | CAPACITOR-0603 | C15850 | 0.0220 | 0.0880 | 7090792 |
| 18 | 1 | R5 | 1K | 0603WAF1001T5E | 0603 | C21190 | 0.0015 | 0.0015 | 30996490 |
| 19 | 2 | R3 R4 | 10K | 0603WAF1002T5E | 0603 | C25804 | 0.0017 | 0.0034 | 41168688 |
| 20 | 4 | R6 R7 R8 R9 | 330Ω | 0603WAF3300T5E | 0603 | C23138 | 0.0014 | 0.0056 | 2506315 |
| 21 | 1 | R10 | 330Ω 栅极电阻 | 0603WAF3300T5E | 0603 | C23138 | 0.0014 | 0.0014 | 2506315 |
| 22 | 2 | R1 R2 | 5.1K | 0603WAF5101T5E | 0603 | C23186 | 0.0015 | 0.0030 | 13148659 |
| 23 | 1 | D1 | SS34 续流二极管 | SS34 | SMA | C8678 | 0.0342 | 0.0342 | 2876934 |
| 24 | 1 | LS1 | MLT-8530 蜂鸣器 | MLT-8530 | SMD,8.5x8.5mm | C94599 | 0.1958 | 0.1958 | 58106 |
| 25 | 1 | SW1 | 复位按键 RESET | TS-1187A-B-A-B | SMD-4P,5.1x5.1mm | C318884 | 0.0196 | 0.0196 | 429207 |
| 26 | 1 | SW2 | BOOT 按键 | TS-1187A-B-A-B | SMD-4P,5.1x5.1mm | C318884 | 0.0196 | 0.0196 | 429207 |
| | | | | | | **合计** | | **¥3.0317** | |

---

*本文档基于真实代码、真实 CLI 帮助文本、真实 `netlist_help()` 和实测跑通的仿真结果整理。*
#嘉立创EDA #AI生态热身赛
