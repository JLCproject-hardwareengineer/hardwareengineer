# HardwareEngineer 使用说明

> 这份文档手把手告诉你这个程序怎么用（怎么启动、网页每个标签干什么、仿真网表怎么写、命令行怎么敲、接口怎么调）。全中文、大白话，所有命令和数字都来自真实代码与真实运行结果，没编。
>
> B 站视频链接：<https://www.bilibili.com/video/BV15WSszqERh/>
>
> **本次更新（2026-12-24：删除全部项目实例 + 建板 API Key 门禁 + 76 家模型厂商）**：全部项目实例与示例已彻底删除（前端实例界面、后端示例接口/工具/CLI 子命令、本地工程与示例文件一并移除）；**现在只有配置了任意 AI 服务商 API Key 才允许创建电路板**（Studio 新建/重布线/引脚编辑、Workbench 流程与 PCB 工具、AI Lab 提示词建板全部强制门禁，未配置返回 403 `api_key_required`）；模型厂商从 32 家扩充到 **76 家**，覆盖国际 / 国内 / 聚合平台 / 云平台 / 本地自建 / 自定义。详见第六章与 13.3。
>
> **本次更新（硬件库按需下载版）**：GitHub 代码仓库瘦身到 **约 95.2 MiB（1,741 个文件）**，不再打包 159MB 的分片库和 sqlite 大库（单文件 <100MB 限制彻底避开）；硬件库下载功能**直接嵌在控制台「芯片库」标签页里**，新电脑克隆代码后点一下按钮（或用 `catalog download` / 脚本）即可从 GitHub Release 断点续传下载 7,295,367 条元件分片，**下完自动热加载、无需重启后端**。完整流程看 **7.2、7.3、12.5**。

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
  - [5.5 `/api/wb` 全部接口清单（Workbench 路由，共 49 个）](#55-apiwb-全部接口清单（workbench-路由共-49-个）)
  - [5.6 `/api/studio` 全部接口清单（Studio 路由，共 34 个）](#56-apistudio-全部接口清单（studio-路由共-34-个）)
  - [5.7 直接能跑的 Python 端到端脚本](#57-直接能跑的-python-端到端脚本)
- [六、项目实例已全部删除与 API Key 建板门禁](#六项目实例已全部删除与-api-key-建板门禁)
  - [6.1 删除了什么](#61-删除了什么)
  - [6.2 现在怎么创建新电路板：必须先配置 API Key](#62-现在怎么创建新电路板必须先配置-api-key)
  - [6.3 8 步 PCB 流水线真实输入输出（`flow.py` 源码级）](#63-8-步-pcb-流水线真实输入输出（flowpy-源码级）)
- [七、数据与文件都在哪些目录](#七数据与文件都在哪些目录)
  - [7.1 运行时数据目录补充（不在仓库根目录但经常要找的）](#71-运行时数据目录补充（不在仓库根目录但经常要找的）)
  - [7.2 GitHub 推送与项目瘦身说明（解决 Files too large >100MB 报错）](#72-github-推送与项目瘦身说明（解决-files-too-large-100mb-报错）)
  - [7.3 新电脑怎么用：代码仓库轻、硬件库「嵌进控制台、用时再下载」](#73-新电脑怎么用代码仓库轻硬件库「嵌进控制台用时再下载」)
- [八、常见问题（出问题先看这里）](#八常见问题（出问题先看这里）)
- [九、能做什么、不能做什么（老实说）](#九能做什么不能做什么（老实说）)
- [十、电路仿真引擎完全手册](#十电路仿真引擎完全手册)
  - [10.1 底层算法、模型与硬限制](#101-底层算法模型与硬限制)
  - [10.2 全部元件与电源波形写法](#102-全部元件与电源波形写法)
  - [10.3 四种分析指令与 `options` 覆盖](#103-四种分析指令与-options-覆盖)
  - [10.4 工程后缀与解析细节（`parse_value` 实测逻辑）](#104-工程后缀与解析细节（parse_value-实测逻辑）)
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
  - [12.5 硬件库的分发与按需下载底层架构（`catalog_download.py` 源码级）](#125-硬件库的分发与按需下载底层架构（catalog_downloadpy-源码级）)
- [十三、64 个内置工具、76 家模型厂商与 MCP 接入](#十三64-个内置工具76-家模型厂商与-mcp-接入)
  - [13.1 64 个内置工具完整清单（按 9 大功能分组）](#131-64-个内置工具完整清单（按-9-大功能分组）)
  - [13.2 工具调用的三种方式](#132-工具调用的三种方式)
  - [13.3 76 家全球 AI 模型厂商完整列表（按分类）](#133-76-家全球-ai-模型厂商完整列表（按分类）)
  - [13.4 MCP（Model Context Protocol）接入方式](#134-mcp（model-context-protocol）接入方式)
- [十四、交付物、视频与文档索引](#十四交付物视频与文档索引)
  - [14.1 两个独立讲解视频 + B 站链接](#141-两个独立讲解视频--b-站链接)
  - [14.2 重新生成这些视频 / 小文件的脚本（都在 `hardware-agent-console/scripts/`）](#142-重新生成这些视频--小文件的脚本（都在-hardware-agent-consolescripts）)
- [十五、AI 实验室：整板实验仿真 3D、嘉立创原生 CLI、进化+RL 探索、跨阶段回滚与多智能体闭环](#十五ai-实验室整板实验仿真-3d嘉立创原生-cli进化rl-探索跨阶段回滚与多智能体闭环)
  - [15.1 功能全景与「门禁 vs 纯本地工具」边界](#151-功能全景与「门禁-vs-纯本地工具」边界)
  - [15.2 强制 API Key 门禁与独立 Key 配置（`agent_config.py`）](#152-强制-api-key-门禁与独立-key-配置（agent_configpy）)
  - [15.3 11 个专职 Agent 角色与多智能体分工](#153-11-个专职-agent-角色与多智能体分工)
  - [15.4 整板电路实验仿真套件与 3D 预览（`board_sim.py`）](#154-整板电路实验仿真套件与-3d-预览（board_simpy）)
  - [15.5 嘉立创原生 `.eprj3` 工程与官方 CLI 自动建项出图（`jlc_native.py`）](#155-嘉立创原生-eprj3-工程与官方-cli-自动建项出图（jlc_nativepy）)
  - [15.6 在 Agent 里面直接查看 3D](#156-在-agent-里面直接查看-3d)
  - [15.7 设计空间探索（进化算法 + 强化学习）与跨阶段因果回滚（`explorer.py`）](#157-设计空间探索（进化算法--强化学习）与跨阶段因果回滚（explorerpy）)
  - [15.8 分层规划与动态任务 DAG：多智能体端到端闭环（`multi_agent.py`）](#158-分层规划与动态任务-dag多智能体端到端闭环（multi_agentpy）)
  - [15.9 HDL 生成验证与 GitHub「Margo」（实为 MAGE）框架对接（`verilog_sim.py`、`hdl_mage.py`）](#159-hdl-生成验证与-github「margo」（实为-mage）框架对接（verilog_simpyhdl_magepy）)
  - [15.10 结构化专家技能：时序约束与外设初始化（`expert_skills.py`）](#1510-结构化专家技能时序约束与外设初始化（expert_skillspy）)
  - [15.11 软硬件解耦与硬件在环（HIL）验证（`hil.py`）](#1511-软硬件解耦与硬件在环（hil）验证（hilpy）)
  - [15.12 新增源码文件、`/api/lab` 接口清单与 Python 调用示例](#1512-新增源码文件apilab-接口清单与-python-调用示例)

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

分两种情况：你在这台**原开发电脑**上跑，还是**新电脑从 GitHub clone** 跑。

#### 情况 A：新电脑 `git clone` 你的 GitHub 仓库（代码包约 95.2 MiB，未附带大硬件库）

按下面 5 步走，每一步都能直接照抄（Windows 命令）：

1. **装 Python 3.10+ 并建虚拟环境**（在仓库根目录 `hardwareengineer/` 下）：
   ```bash
   python -m venv .venv
   .venv/Scripts/python.exe -m pip install --upgrade pip
   .venv/Scripts/python.exe -m pip install -r hardware-agent-console/backend/requirements.txt
   # 如果要仿真/视频，确保 numpy、Pillow 也在；视频配音另需 edge-tts，渲染 MP4 需要系统里有 ffmpeg
   .venv/Scripts/python.exe -m pip install numpy pillow edge-tts
   ```
2. **前端不用重新打包（仓库里已带 `frontend/dist`）**：
   `.gitignore` 专门放行了已经打包好的 `hardware-agent-console/frontend/dist/`（里面包含最新的「硬件库按需下载」卡片）。所以克隆下来**直接跳过上后端**就能打开网页。只有当你改了 `frontend/src/` 源码，才需要装 Node.js 18+ 执行 `npm install && npm run build`。
3. **起后端**：
   回到仓库根目录运行 `start-studio.bat`，或按 2.2 手动 uvicorn。刚起来时芯片库是空的（`total=0`），这是预期现象，**不会报错崩溃**。
4. **在网页里按需下载 729 万硬件库**：
   浏览器打开 `http://127.0.0.1:8010/` → 点「**芯片库**」标签 → 顶部会出现「**硬件库按需下载（代码包未附带大库文件）**」卡片：
   - 只要仓库 `git remote origin` 配了 GitHub 地址（且你已按 7.3 发布过 `catalog-v1` Release），地址会自动填好，直接点下载即可；
   - 建议顺手勾选「**同时下载 Studio 精简封装库（+82.6 MB）**」，这样画板子时能用到全部 25 个官方嘉立创封装和 34,862 个高现货封装件（不勾也有内置 41 个角色种子封装兜底，见 7.3 说明）；
   - 下载完成后页面自动刷新出 **7,295,367** 条料号，**无需重启后端**。
5. **不想开网页，用命令行下载**（在仓库根目录执行）：
   ```bash
   # 只下 729 万主分片（约 151.7 MiB）
   .venv/Scripts/python.exe hardware-agent-console/scripts/download_catalog.py --url https://github.com/<用户名>/<仓库名>/releases/download/catalog-v1

   # 主分片 + Studio 精简封装库一起下
   .venv/Scripts/python.exe hardware-agent-console/scripts/download_catalog.py --url https://github.com/<用户名>/<仓库名>/releases/download/catalog-v1 --include-studio
   ```
   > 如果提示 `Total 0` 或下载 404，先检查 7.3 的「第 2 步：上传 Release 数据包」做了没有——代码推到 GitHub 只是第一步，硬件库文件在 Release 附件里，需要单独上传一次。

另外，新电脑如果还想用原来那 146 个 `.tsv.xz` 小文件（`lcsc-parts-7m/`），它们也不在 Git 代码仓库里，可选两种途径获得：
- 发布 Release 时上传了 `lcsc-parts-7m.zip`（`upload_catalog_release.py` 加 `--include-small-files`），下载后解压到根目录 `lcsc-parts-7m/`；
- 或者在你自己原电脑里直接拷贝 `lcsc-parts-7m/` 文件夹过去（总共才 92.81 MB）。

#### 情况 B：本机开发 / 改前端代码

- 你当前这台开发机的 14 个 `.lcs` 分片、精简版 `jlc_library.sqlite3` 都还在本地原位，**功能完全不受瘦身影响，正常启动即用**。
- 只有改了前端源码才需要打包或跑开发服务器：
  ```bash
  cd hardware-agent-console/frontend
  npm install
  npm run build      # tsc --noEmit && vite build，产物输出到 frontend/dist/
  npm run dev        # 起 Vite 开发服务器（改代码热更新，注意另配代理或直接用后端 8010）
  npm run lint       # 只跑 tsc --noEmit 类型检查，不出包
  npm test           # 跑 vitest 单元测试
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
| `WB_STAGING_DB` | 自定义 staging SQLite 数据库路径（可选中间库，当前未放在项目内，见 7.2） | `data/workbench/catalog_staging.sqlite3` |
| `WB_LEGACY_CLI_DIR` | 自定义旧版 `hw_audit-cli` 目录 | 自动向上找 `hw_audit-cli` |
| `WB_PROVIDERS_FILE` | 自定义模型厂商密钥保存文件路径 | 默认 providers 配置文件 |
| `STUDIO_LIBRARY_DB` | 自定义 Studio 封装库 SQLite 文件名（位于 `backend/data/studio/` 下，或传绝对路径覆盖目录） | `jlc_library.sqlite3` |
| `CATALOG_RELEASE_BASE_URL` / `CATALOG_RELEASE_URL` | 硬件库按需下载的默认地址（优先级高于 git remote，低于卡片/CLI 手动传入的 `--url`） | 空（自动读 git remote） |
| `CATALOG_RELEASE_TAG` | GitHub Release 标签名（把仓库地址自动换算成下载链接时使用） | `catalog-v1` |
| `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` 等 | 模型厂商 API Key（完整 76 家环境变量名见 13.3） | 空（不配 AI 也能用本地规则功能） |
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
- **顶部内嵌「硬件库按需下载」卡片（`CatalogDownloadCard.tsx`）**：
  - 库未就绪时（比如新电脑刚 clone 下来）默认展开，显示下载地址输入框、「同时下载 Studio 精简封装库」勾选框、开始/取消按钮、实时进度条与下载速度（MB/s）、14 个分片的逐片对勾状态；
  - 库已就绪时（比如你现在这台电脑）默认收起成一条绿色就绪横幅，不占地方，点开可查看分片明细、检查缺失或补装 Studio 精简封装库；
  - 下载完成后自动调用刷新回调，芯片总数和列表立即更新，无需手动刷新网页或重启服务。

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
# 注意：examples / example 命令已停用（项目实例已全部删除），建板请先配置 API Key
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
  `overview`、`catalog stats` / `catalog get <C号>` / `catalog search <词>` / **`catalog download [--url 地址] [--studio] [--all]`（按需下载硬件库，同步跑完才退出）**、`providers`、`provider <...>`、`tools [分组]`、`tool <名称> <JSON>`、`reason <问题>`、`ask <问题>`、`flow "<需求>" [--strategy 策略] [--all]`（需先配置 API Key）、`sim`、`mc`、`fourier`、`svg`、`legacy`、`mcp`、`help`。
  > ⚠️ **已知代码细节**：不在上面列表里的命令（比如 `part C8734`），`main()` 会 fall through 到 `handle_command(rest)`，只传了 `rest` 而把第一个词 `part` 漏掉了！所以**查单个元件请用直参 `catalog get C8734`，或者进交互界面输 `/part C8734`**，别直参敲 `part C8734`。
- **交互模式（先敲 `python -m app.workbench.cli` 回车，出现提示符后再输）**：以 `/` 开头，支持完整的 `HELP` 命令表（`/part`、`/catalog -c 分类 -s`、`/clear`、`/quit` 等；`/examples`、`/example` 已改为提示项目实例已删除）。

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
4. 按需下载硬件库 `catalog download`（新电脑最常用）：
   ```bash
   # 先 cd 到 hardware-agent-console/backend
   # 只下 729 万主分片（默认 core 模式）：
   ../../.venv/Scripts/python.exe -m app.workbench.cli catalog download --url https://github.com/<owner>/<repo>/releases/download/catalog-v1
   # 主分片 + Studio 精简封装库一起下（注意用 --all）：
   ../../.venv/Scripts/python.exe -m app.workbench.cli catalog download --url https://github.com/<owner>/<repo>/releases/download/catalog-v1 --all
   # 只单独补装 Studio 精简封装库（不下主分片，用 --studio）：
   ../../.venv/Scripts/python.exe -m app.workbench.cli catalog download --studio
   ```
   注意 `--studio` 在 `cli.py` 里对应的是 `mode="studio"`（只下载 Studio 封装库），要「主分片 + 封装库都要」请写 `--all`。下载成功退出码为 `0`，失败为 `1`；不带 `--url` 时会按「已保存的自定义地址 → 环境变量 → git remote origin」顺序自动找地址。
4. 傅里叶失真 `fourier "node=out n=5 f0=1000 V1 in 0 SIN(0 5 1k); R1 in out 1k; C1 out 0 100n; .tran 50u 5m"`：
   - 关键字参数 3 个：`node=`（观测节点）、`n=`（谐波次数）、`f0=`（基波频率 Hz，填 0 自动估计）。
   - 实测输出：基波 `1000 Hz / 4.225 V`，`THD 0.010%`，信噪比 `79.8 dB`，并列出 1~5 次谐波的频率、幅度和相对 dB。

**生成 PCB 的命令行一条龙**：

```bash
# 1) 非交互跑完 8 步流程（不带 --all 在非 tty 下也会自动全跑；指定策略 quality 多跑几轮）
../../.venv/Scripts/python.exe -m app.workbench.cli flow "60x45mm 双层绿色 STM32F103 开发板，USB-C，SWD，2颗LED" --strategy quality --all

# 注意：全部项目实例与示例已删除，examples / example 命令不再生成或读取任何实例；
# 创建电路板前请先在 /wb「服务商」或 /lab?tab=keys 配置任意 API Key，否则 flow 会被 403 拒绝（退出码 3）。
```

`flow` 命令退出码：流程 8 步全部完成返回 `0`，中途出错返回 `1`；没写需求返回 `2` 并打印 `usage: flow <prompt> [--strategy fast|balanced|quality|dense] [--all]`。

---

## 五、接口（API）怎么用：可以直接用 Python 调

后端挂在 `/api/wb` 前缀下。下面是常用接口，**仿真接口我实际调过验证能通**。

### 5.1 元件库与实时报价接口

| 接口 | 方法 | 参数 | 说明 |
| --- | --- | --- | --- |
| `/api/wb/catalog/stats` | GET | — | 库统计（总数、覆盖率、分片数、内存） |
| `/api/wb/catalog/download/status` | GET | 可选 `url` 覆盖下载源 | 本地库是否可用、每个分片本地大小与 `.part` 续传字节数、下载源地址、当前下载任务进度 |
| `/api/wb/catalog/download/start` | POST | JSON：`mode`、`base_url`、`include_studio`、`only_missing` | 后台线程启动下载（已在下载返回 409；未配置下载地址返回 400） |
| `/api/wb/catalog/download/cancel` | POST | — | 取消正在进行的下载（已下的 `.part` 保留，下次自动续传） |
| `/api/wb/catalog/search?q=...` | GET | `q` 关键词 | 搜元件（**关键词搜要扫全库块，实测约 40+ 秒**；精确料号请用 `/part/{code}`） |
| `/api/wb/catalog/part/{code}` | GET | 料号，如 `C8734` | 查本地库详情 |
| `/api/wb/jlc/part/{code}` | GET | 料号，如 `C8734` | 查嘉立创**实时**库存和单价 |
| `/api/wb/jlc/quote` | POST | `{"codes":["C8734"],"quantities":{"C8734":10}}` | 按 BOM 实时报价 |
| `/api/wb/encyclopedia` | GET | `q`、`category` | 查硬件百科（示例料号已缓存到磁盘，秒回） |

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

Python 调用「按需下载」接口（开后端状态下启动下载并轮询到完成）：

```python
import time, json, urllib.request

BASE = "http://127.0.0.1:8010"
body = json.dumps({"mode": "all", "base_url": "", "include_studio": False}).encode()
req = urllib.request.Request(BASE + "/api/wb/catalog/download/start", data=body, headers={"Content-Type": "application/json"})
try:/n    print("启动下载:", json.loads(urllib.request.urlopen(req).read())["job"]["status"])
except urllib.error.HTTPError as e:/n    print("启动失败:", e.code, e.read().decode())
while True:/n    st = json.loads(urllib.request.urlopen(BASE + "/api/wb/catalog/download/status").read())
    job = st["job"]
    print(f"{job['status']} {job.get('percent', 0):.1f}% {job.get('message', '')}")
    if job["status"] in ("done", "idle", "error", "cancelled"):
        break
    time.sleep(2)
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

**`CatalogDownloadBody`**（用于 `POST /api/wb/catalog/download/start`）

| 字段 | 类型 | 必填 | 默认值 |
| --- | --- | --- | --- |
| `mode` | 字符串 | 否 | `'core'`（可选 `'core'` 主分片 / `'studio'` 仅封装库 / `'all'` 全部） |
| `base_url` | 字符串 | 否 | `''`（留空自动从保存配置/环境变量/git remote 解析） |
| `include_studio` | 布尔 | 否 | `False`（`mode='core'` 时是否顺带下 Studio 精简库；`'all'` 模式恒含） |
| `only_missing` | 布尔 | 否 | `True`（跳过本地已完整存在的文件） |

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


### 5.5 `/api/wb` 全部接口清单（Workbench 路由，共 49 个）

「参数」栏里的路径参数（如 `pid`、`code`、`fid`）直接替换 URL 里的 `{...}` 即可，查询参数（如 `q`、`limit`）拼在 URL 后面用 `?q=xxx` 传。

| 方法 | 路径 | 参数与请求体 | 功能 |
| --- | --- | --- | --- |
| `GET` | `/api/wb/health` | 无（直接调用即可） | Workbench 健康检查 |
| `GET` | `/api/wb/overview` | 无（直接调用即可） | 总览：元件库规模、工具数、百科数、工程统计 |
| `GET` | `/api/wb/catalog/stats` | 无（直接调用即可） | 元件库统计（总数、覆盖率、分片数、大小） |
| `GET` | `/api/wb/catalog/download/status` | URL参数: `url`（可选，覆盖下载源） | 硬件库按需下载状态、各分片本地/续传字节数、任务进度 |
| `POST` | `/api/wb/catalog/download/start` | 请求体(均可选): `mode`(str)、`base_url`(str)、`include_studio`(bool)、`only_missing`(bool) | 后台启动硬件库下载（CatalogDownloadBody；下载中返回 409，无地址返回 400） |
| `POST` | `/api/wb/catalog/download/cancel` | 无（直接调用即可） | 取消正在进行的下载并保留 `.part` 临时文件供续传 |
| `GET` | `/api/wb/catalog/search` | URL参数: `q`、`category`、`package`、`in_stock`、`official`、`sort`、`limit`、`offset` | 关键词/条件搜索元件（流式扫描，耗时数十秒） |
| `GET` | `/api/wb/catalog/part/{code}` | URL参数: `code` | 按精确 C 号查元件详情（二分查找，毫秒级） |
| `GET` | `/api/wb/catalog/categories` | URL参数: `limit` | 元件分类列表与每类料号数量 |
| `GET` | `/api/wb/catalog/memory` | 无（直接调用即可） | 分片库缓存内存占用统计 |
| `POST` | `/api/wb/catalog/compare` | 请求体(*必填): `codes`(list[str]) | 对比多个 C 号参数（body 传 codes 数组） |
| `GET` | `/api/wb/jlc/part/{code}` | URL参数: `code` | 查嘉立创官方实时单价与库存（120s 缓存） |
| `POST` | `/api/wb/jlc/quote` | 请求体(*必填): `codes`(list[str])、`quantities` | BOM 实时报价（传 codes 与 quantities） |
| `GET` | `/api/wb/encyclopedia` | URL参数: `q`、`category`、`limit` | 硬件百科列表与关键词/分类筛选（含真实料号示例） |
| `GET` | `/api/wb/encyclopedia/{entry_id}` | URL参数: `entry_id` | 查单条百科词条详情 |
| `GET` | `/api/wb/providers` | 无（直接调用即可） | 列出 76 家模型厂商、分类与已配置状态 |
| `POST` | `/api/wb/providers/{pid}` | URL参数: `pid`；请求体(*必填): `api_key`(str?)、`model`(str?)、`base_url`(str?)、`make_default`(bool) | 保存某厂商 API Key / 模型（ProviderBody） |
| `DELETE` | `/api/wb/providers/{pid}/key` | URL参数: `pid` | 清除某厂商已保存的密钥 |
| `POST` | `/api/wb/providers/{pid}/default` | URL参数: `pid`；请求体(*必填): `model`(str?) | 把某厂商设为默认模型 |
| `POST` | `/api/wb/providers/{pid}/test` | URL参数: `pid`；请求体(*必填): `model`(str?) | 测试某厂商 API 连通性与延迟 |
| `POST` | `/api/wb/reason` | 请求体(*必填): `query`(str)*、`use_web`(bool)、`use_llm`(bool)、`depth`(str)、`provider`(str?)、`model`(str?) | 需求/问题推理管线（本地规则或 LLM） |
| `POST` | `/api/wb/reason/clear-cache` | 无（直接调用即可） | 清空推理缓存 |
| `POST` | `/api/wb/web/search` | 请求体(*必填): `query`(str)*、`limit`(int) | 联网网页搜索（供研究/查资料） |
| `GET` | `/api/wb/tools` | URL参数: `group` | 列出全部 64 个工具及 JSON Schema |
| `POST` | `/api/wb/tools/{name}/run` | URL参数: `name`；请求体(*必填): `args` | 运行指定工具（body: {"args": {...}}） |
| `GET` | `/api/wb/agent/sessions` | 无（直接调用即可） | 查询 Agent 会话列表 / 新建会话 |
| `POST` | `/api/wb/agent/sessions` | 请求体(*必填): `title`(str) | 查询 Agent 会话列表 / 新建会话 |
| `GET` | `/api/wb/agent/sessions/{sid}` | URL参数: `sid` | 获取或删除指定 Agent 会话 |
| `DELETE` | `/api/wb/agent/sessions/{sid}` | URL参数: `sid` | 获取或删除指定 Agent 会话 |
| `POST` | `/api/wb/agent/message` | 请求体(*必填): `session_id`(str?)、`text`(str)*、`provider`(str?)、`model`(str?)、`use_web`(bool)、`use_llm`(bool) | 发送一轮 Agent 消息（非流式） |
| `POST` | `/api/wb/agent/stream` | 请求体(*必填): `session_id`(str?)、`text`(str)*、`provider`(str?)、`model`(str?)、`use_web`(bool)、`use_llm`(bool) | 发送一轮 Agent 消息（SSE 流式输出） |
| `GET` | `/api/wb/flows` | 无（直接调用即可） | 查询流程列表 / 新建 8 步 PCB 生成流程 |
| `POST` | `/api/wb/flows`（未配置 API Key 返回 403） | 请求体(*必填): `prompt`(str)*、`strategy`(str)、`chamfer`(bool) | 查询流程列表 / 新建 8 步 PCB 生成流程 |
| `GET` | `/api/wb/flows/{fid}` | URL参数: `fid` | 查询某个流程的当前状态与每步结果 |
| `POST` | `/api/wb/flows/{fid}/next` | URL参数: `fid` | 只推进流程的下一步 |
| `POST` | `/api/wb/flows/{fid}/run` | URL参数: `fid` | 一口气把流程剩余步骤全跑完 |
| `GET` | `/api/wb/projects` | 无（直接调用即可） | 查询 Workbench 保存的 PCB 工程列表（初始为空，实例已全部删除） |
| `GET` | `/api/wb/projects/{pid}` | URL参数: `pid` | 获取或删除某个 Workbench PCB 工程 |
| `DELETE` | `/api/wb/projects/{pid}` | URL参数: `pid` | 获取或删除某个 Workbench PCB 工程 |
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

### 5.6 `/api/studio` 全部接口清单（Studio 路由，共 34 个）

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

## 六、项目实例已全部删除与 API Key 建板门禁

> **重要变更（2026-12-24）**：本系统已把全部项目实例与示例彻底删除，不再内置任何样板板子、示例工程或模板；同时，**只有配置了任意 AI 服务商 API Key 的用户才允许创建电路板**。

### 6.1 删除了什么

- **数据**：`example-projects/` 三个样板项目目录；`backend/data/workbench/` 下的 `examples/`、`projects/`、`flows/`、`sessions/`、`lab_runs/`、`multi_agent_runs/`；`backend/data/studio/` 下的 `projects/`、`runs/`、`videos/` 与 `examples.json`；`backend/data/lab_runs/`。删除前已打包备份到系统临时目录（`hardwareengineer_instances_backup_*.zip`），仓库与运行目录里不再保留任何实例。
- **代码**：`app/workbench/examples.py`、`app/studio/examples.py`、前端 `ExamplesScreen.tsx`、`ExampleScreen.tsx`、`ExamplesPanel.tsx` 已删除；Workbench 导航栏「实例」页、Studio 示例面板、CLI 的 `examples` / `example` 命令（改为提示已删除）、AI Lab 的 `example:` 内置板子来源全部移除。
- **接口与工具**：`GET /api/wb/examples`、`GET /api/wb/examples/{eid}`、`GET /api/studio/examples`、`POST /api/studio/examples/{id}/materialize` 已删除（访问返回 404）；工具 `example_list`、`example_get` 已移除（当前共 64 个工具）；`/api/wb/health`、`/api/wb/overview`、`/api/studio/health` 不再返回 `examples` 字段。
- **文档与视频**：本 README 中三个实例的逐项数据与 BOM 附录已移除；`movie/` 里的讲解视频仅作为历史演示存档保留。

### 6.2 现在怎么创建新电路板：必须先配置 API Key

**门禁规则**：系统里必须至少存在一个可用 Key（任一厂商 `providers.json` 中保存的 Key / 对应环境变量 / AI Lab 的共享 Key / 任一 Agent 独立 Key）。未配置时，所有创建或修改电路板的入口都返回 HTTP 403，`detail.code = "api_key_required"`：

| 入口 | 未配置 Key 时 |
| --- | --- |
| `POST /api/studio/projects`（Studio 新建工程） | 403 |
| `POST /api/studio/projects/{id}/reroute`、`POST /api/studio/projects/{id}/pins`（重新布线 / 引脚编辑） | 403 |
| `POST /api/wb/flows`、`POST /api/wb/flows/{id}/next`、`POST /api/wb/flows/{id}/run`（Workbench 分步流程） | 403 |
| `POST /api/wb/tools/{name}/run` 中所有 `pcb` 分组工具（`pcb_parse_prompt`、`pcb_build_design`、`pcb_full_flow`、`pcb_route`、`pcb_drc`、`pcb_manufacturability`、`pcb_export`） | 403 |
| `POST /api/lab/simulate`、`/api/lab/explore`、`/api/lab/orchestrate`、`/api/lab/jlc/*`、`/api/lab/skills/run` 传入 `prompt`（按提示词新建板子） | 403 |
| CLI `flow "..."` / `/flow ...` | 打印错误并退出（直参模式退出码 3） |
| Workbench 网页「新建流程」、Studio「生成 PCB」、AI Lab 提示词建板 | 界面按钮锁定并提示去配置 API Key |

不依赖 Key、仍可离线使用的纯本地能力：元件库检索与实时报价、电子计算器（`calc` 分组）、手写电路仿真（`/api/wb/sim/*` 与 `/sim` 网表）、硬件百科、已有工程的只读查看 / DRC / 导出 / 整板实验仿真（不传 `prompt` 且使用已有 `project_id`）。

**配置 Key 的三种方式（任选其一）**：
1. 网页：`/wb` →「服务商」选择 76 家厂商之一，填 Key 保存；或 `/lab?tab=keys` →「API Key 配置（共用/独立）」填共享 Key。
2. 环境变量：如 `DEEPSEEK_API_KEY=sk-...`（完整环境变量名见 13.3）。
3. 接口 / CLI：`POST /api/wb/providers/{pid}` 或 `python -m app.workbench.cli provider set deepseek sk-...`。

配置后 `/api/studio/health` 的 `board_creation.api_key_configured` 与 `/api/wb/overview` 的 `board_creation.api_key_configured` 变为 `true`，建板入口解锁。

**创建新板的推荐顺序**：
1. 写好需求：尺寸、层数、阻焊颜色、主控、外设、接口、工艺要求越具体越好。
2. 打开 `/studio` 输入需求 →「生成 PCB + 自动布线」；或在 `/wb` 用 `/flow <需求>` 分步执行 8 步流水线。
3. 在「芯片库 / 元件库」核对关键料号与库存，在 DRC 面板逐条处理未布通连接（系统不会偷偷补线或谎报 `drc_clean`）。
4. 在导出面板下载 Gerber / BOM / CPL / 3D 模型；下单仍需本人到 jlc.com 人工确认，系统不自动下单付款。
5. 需要整板电路实验仿真、3D 渲染或嘉立创原生工程时，把已建工程 ID 传给 AI Lab（`studio:<id>` 或 `wb:<id>`）。

### 6.3 8 步 PCB 流水线真实输入输出（`flow.py` 源码级）

所有新板都由同一条 8 步流水线生成（Studio 新建工程走同一套设计/布线/DRC 引擎，跳过联网 research 步）：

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
        │            两层 A* 迷宫布线 + 多轮拆线重布取最优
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

`app/workbench/flow.py` 里的 8 步每一步都在磁盘上读写真实的工程 JSON（`store.save_project(proj)`），断网或中途关掉再打开，前面已完成的步还在：

| 步 | ID | 具体做了什么（对应源码函数） | 产出什么字段 | 容易踩的坑 / 耗时 |
| --- | --- | --- | --- | --- |
| 1 | `spec` | `prompt_parser.parse_prompt_local(prompt)` 本地正则解析，套用 `--strategy` 与 `chamfer` | `title/mcu/layers/width_mm/height_mm/color/surface_finish/features/notes/warnings` | 纯本地正则，毫秒级 |
| 2 | `research` | `web_search.search()` 搜 2 个资料关键词（各取前 4 条引用）+ `catalog.store.search(mcu型号, limit=3, sort='stock')` 查主控现货 | `queries/citations/search_urls/errors/key_parts` | **这一步最慢**：`web_search` 要联网（失败会把错误收进 `errors` 不会崩），且 `store.search('STM32F103C8T6')` 是关键词流式扫全库块，实测约 40~60 秒 |
| 3 | `design` | `design.build_design(spec)`：选角色元件、分配立创料号、生成焊盘封装、建立网络、自动布局（放不下自动扩板框） | `components`（精简列表）、`nets`（名字+引脚数）、`bom`、`warnings` | 若扩板框后仍放不下，`design.warnings` 会写「自动布局未完全收敛」 |
| 4 | `route` | `autorouter.route_board(design, spec)`：多层尝试 + A* 迷宫寻路 + 倒角优化 | `routed_connections/total_connections/unrouted_connections/via_count/wire_length_mm/strategy/passes/chamfer/elapsed_ms` | 没有上一步的 design 会直接 `RuntimeError` 中止；单轮/多轮耗时见 `elapsed_ms` |
| 5 | `drc` | `drc.run_drc(design, routing, spec)` + `model3d.build_scene(...)` | `clean/violation_count/counts_by_rule/checked/violations(最多前12条展示)/rules` | `clean=True` 只有在违规总数为 0（含未布通为 0）时才成立 |
| 6 | `bom` | 遍历 BOM 前 **60 行**，优先按已有 C 号 `store.get(code)`（快），缺 C 号时**最多做 6 次** `store.search(key, in_stock=True, limit=2)` 兜底匹配 | `rows(refs/comment/footprint/quantity/unit_price/lcsc/stock/match_mpn/verified)`、`line_count`、`matched`、`estimated_cost` | 兜底搜索每次是关键词扫库，若前 6 次兜底全触发，这一步可能多花好几分钟——这是为了控速做的硬上限 |
| 7 | `export` | 调 `exporters.*` 生成 8 个文件写到 `data/workbench/projects/<pid>/files/` | `files`（每个文件名和字节数）、`total_bytes` | 8 个文件固定是：`bom.csv, cpl.csv, netlist.csv, manifest.json, design.json, gerber.zip, model.stl, model.obj` |
| 8 | `done` | 汇总 `summary`（尺寸、布通率、线长、过孔数、DRC 干净与否、估算成本、总耗时）和 `next_actions` | `project_id/title/summary/artifacts/next_actions` | 流程状态变为 `done`，持久化保存 |

**状态机细节**：每个 `flow` 对象有 `status`（`running` / `done` / `error`）、`current_step`、`steps[i].status`（`pending`/`running`/`done`/`error`）和 `steps[i].error`。某步抛异常时会捕获成 `TypeError/RuntimeError: ...` 字符串写进 `step["error"]` 并把整个流程置为 `error`，前端能直接把红字错误显示出来，而不是无声卡住。

---

## 七、数据与文件都在哪些目录

```text
C:\Users\appler\Desktop\lowmicrogravity\hardwareengineer\
├── README.md                                  ← 就是这份（唯一一份说明文档）
├── AGENTS.md                                  ← 设计证据契约/系统提示
├── movie\                                     ← 两个讲解大视频（B站同款本地原片；历史演示存档）
│   ├── HardwareEngineer_三项目实例讲解_弹幕解说版.mp4（19.69 MB，5分43秒）
│   └── HardwareEngineer_功能介绍_能做什么.mp4（11.01 MB，4分02秒）
├── lcsc-parts-7m\                             ← 729万料号小文件导出（本地保留，Git 代码包不含，获取见 2.6）
│   ├── part-000.tsv.xz ... part-145.tsv.xz
│   └── manifest.json                          ← 每个文件多少条、起止料号
└── hardware-agent-console\
    ├── start-studio.bat                       ← 一键启动（端口 8010）
    ├── start-studio.sh / open-console.bat      ← Linux/Mac 启动脚本 / OpenCode 启动脚本
    ├── release-assets\                        ← 准备上传到 GitHub Release 的附件（已 gitignore，本地硬链接不占额外盘）
    │   ├── part-000.lcs ... part-013.lcs       ← 14 个主分片
    │   └── manifest.json / catalog-release-index.json / jlc-library-slim.sqlite3 / lcsc-parts-7m.zip
    ├── scripts\
    │   ├── build_showcase_video.py            ← 生成三项目视频的脚本
    │   ├── build_intro_video.py               ← 生成功能介绍视频的脚本
    │   ├── export_small_files.py              ← 导出 146 个小文件的脚本
    │   ├── rebuild_staging_from_small_files.py← 从 146 个 xz 小文件离线重建 staging 中间库
    │   ├── prepare_catalog_release.py         ← 生成 release-assets 待上传附件 + 内置索引
    │   ├── upload_catalog_release.py          ← 调 gh CLI 一键创建/覆盖 catalog-v1 Release
    │   └── download_catalog.py                ← 独立下载脚本（不开后端也能下硬件库）
    ├── backend\
    │   ├── studio_server.py                   ← 主后端服务（SPA + /api/studio + /api/wb）
    │   └── app\
    │       ├── studio\                        ← 解析/原理图/布线/DRC/导出/3D/视频（jlc_library.py 精简库兼容）
    │       └── workbench\                     ← 分片库/仿真/实时接口/百科/流程/API/CLI
    │           ├── catalog_download.py        ← 按需下载引擎（断点续传 + manifest 最后装 + 热加载）
    │           └── catalog_release_index.json ← 代码内置的文件清单与 SHA-256 索引（Release 索引拉不到时兜底）
    └── frontend\src\                          ← 前端源码（hub / opencode / studio / wb / workflows）
        └── routes\hub\CatalogDownloadCard.tsx ← 嵌入「芯片库」标签页的按需下载卡片组件
```

### 7.1 运行时数据目录补充（不在仓库根目录但经常要找的）

| 位置 | 存什么 |
| --- | --- |
| `hardware-agent-console/backend/data/workbench/catalog/` | 14 个 `.lcs` 分片 + `manifest.json`（主库，158,981,650 字节 ≈ 151.66 MiB / 159 MB）。下载中断时这里会出现 `.lcs.part` 临时文件，续传完成后自动改名并最后落 `manifest.json` |
| `hardware-agent-console/backend/data/workbench/download_source.json` | 在网页卡片或 API 里手动传过自定义下载地址后自动保存的配置（解析优先级见 12.5） |
| `C://Users//appler//hardwareengineer_large_backup//` | 仓库外的无损大文件备份目录（原始 2.89GB 全量库、1.25GB staging、3.93GB 导入缓存，约 8GB） |
| `C:\Users\appler\hardwareengineer_large_backup\catalog_staging.sqlite3` | 未压缩的 staging 中间库（~1.25 GB），为瘦身上 GitHub 已移到外部备份，运行不需要，可用脚本重建（见 7.2） |
| `hardware-agent-console/backend/data/workbench/encyclopedia_examples.json` | 硬件百科 15 条示例料号缓存（删掉它只会下次重新扫库生成，不影响知识正文） |
| `hardware-agent-console/backend/data/workbench/projects/<pid>/files/` | 走 `/api/wb/flows` 生成的工程导出的 8 个文件 |
| `C:\Users\appler\Desktop\lowmicrogravity\hardwareengineer\hardware-agent-console\backend\data\studio\runs` | 走 `/studio` 或 `POST /api/studio/projects` 创建的 Studio 工程 JSON（按 `prj_xxx.json` 存） |
| `hardware-agent-console/backend/data/studio/videos/` | Studio 里点「生成视频」渲染出的 MP4（命名 `<pid>_<style>.mp4`） |
| `hardware-agent-console/frontend/dist/` | `npm run build` 打包出的静态网页（后端 `studio_server.py` 直接托管它） |

### 7.2 GitHub 推送与项目瘦身说明（解决 Files too large >100MB 报错）

为了推上 GitHub（GitHub 硬性规定：Git 代码仓库里**单个文件不能超过 100 MiB / 104,857,600 字节**，GitHub Desktop 弹「Files too large」框拦的就是超 100MB 的文件），项目做了无损瘦身——**所有原始大文件一个都没删，全部原封不动搬到了项目外的备份目录**：

**① 原始大文件去哪了（无损备份位置）**

全部在 `C:/Users/appler/hardwareengineer_large_backup/`（在仓库目录之外，Git 永远不会扫到，里面附了 `README_备份说明.txt`）：

| 原文件（位于 `backend/` 下） | 原始大小 | 现在怎么处理 | 对功能的影响 |
| --- | --- | --- | --- |
| `data/workbench/imports/cache.sqlite3` | **3.93 GB** | 移到备份目录（重命名 `jlcparts_import_cache.sqlite3`） | **零影响**：这是当初下载 jlcparts 数据集导入分片库时的原始缓存，早已导入完成，运行时根本不用它 |
| `data/workbench/catalog_staging.sqlite3` | **1.25 GB** | 移到备份目录 | **零影响**：这是构建 `.lcs` 分片的中间产物，日常查 729 万料号走的是 14 个 `.lcs` 分片。以后要重建分片时用 `rebuild_staging_from_small_files.py` 离线重建 |
| `data/studio/jlc_library.sqlite3` | **2.89 GB**（666,898 行） | 原文件移到备份目录（`jlc_library_full.sqlite3`）；原位置生成了一个 **86,589,440 字节（82.58 MiB / 86.59 MB）的精简版** | 精简版保留了 **34,862 个元件**：全部 25 个官方 `jlc_library` 封装、332 个 `base` 基础库、全部 41 个核心角色料号 `role_parts`、以及按库存从高到低排的其余高现货件。41 个角色料号的封装焊盘已逐个验证齐全；接口层读取时会自动补回精简掉的 `license`/`attribution` 字段（`_with_meta_fields`）。完整 7,295,367 料号依然在 `.lcs` 主分片库里照常查询 |

**② `.gitignore` 到底排除了什么、保留了什么（以仓库里真实文件为准）**

根目录 `hardwareengineer/.gitignore` 和 `hardware-agent-console/.gitignore` 内容一致，核心规则：

- **忽略所有 SQLite**：`*.sqlite3`（含 `jlc_library.sqlite3`——**现在精简库也不进 Git 了**，通过 Release 按需下载）、`*.sqlite3-wal`、`*.sqlite3-shm`、`*.db`。
- **忽略硬件库大文件与小文件包**：
  `backend/data/workbench/catalog/*.lcs`、`backend/data/workbench/catalog/manifest.json`、`lcsc-parts-7m/`（整个 146 小文件目录）、`release-assets/`（待上传 Release 的附件目录，本地用硬链接生成）、`backend/data/workbench/imports/`、`backend/data/workbench/cache/`、`backend/data/studio/videos/`。
- **忽略 Python/Node 产物，但特别放行前端打包产物**：
  `.venv/`、`node_modules/`、`dist/` 默认忽略，后面紧跟两行反向规则 `!hardware-agent-console/frontend/dist/` 和 `!hardware-agent-console/frontend/dist/**`——所以 `frontend/dist`（含最新下载卡片，约 1.8MB）**会被提交到 GitHub**，别人 clone 下来不用装 Node 打包就能直接跑网页。
- **忽略安装包、压缩包与第三方外部目录**：`*.zip`、`*.exe`、`packaging/`（256MB 的 `opencode.exe` 在这里）、`openclaw-main/`、`github-release/`（166MB 压缩包在这里）、`opencode-dev/`、`okh-scraper-main/` 等外部项目目录（本地原样保留，不删）。
- **忽略私密密钥**：`providers.json`（大模型 API Key）、`cli_config.json`（嘉立创凭据）、`.env*`、`*.key`。这些只存在你自己电脑上，不会泄露到公开仓库。
- **保留上传**：全部前后端源码、`frontend/dist`、`movie/` 下两个讲解视频 MP4（最大 19.69MB，远低于 100MB 上限）。项目实例与示例工程已全部删除，不再上传 `example-projects/`。

**③ 瘦身后的真实大小（实测结果）**

- 你自己的本机 `hardware-agent-console` 文件夹：从约 **8 GB 降到约 553 MB**（其中还包括本地硬链接的 `release-assets/` 目录——硬链接在磁盘统计里会重复计入，实际独占磁盘更小；14 个 `.lcs` 主分片和精简库都在原处正常用）。
- 推送进 Git 代码仓库的文件：模拟 Git 忽略规则统计约 **1,741 个文件，总计 95.2 MiB（约 100 MB）**；里面 **0 个 `.lcs` 分片、0 个 `.sqlite3` 数据库、0 个 `.tsv.xz` 文件**；最大单文件是讲解视频 MP4（不到 20MB）。
- 以后在任意目录重跑「准备 Release 附件」脚本（`prepare_catalog_release.py`）会用 NTFS 硬链接（`os.link`）把本地 `.lcs`、精简库、manifest 链到 `release-assets/` 里，**不额外占硬盘空间**（`lcsc-parts-7m.zip` 是实打实新压的 88.56 MiB）。

**④ 你在 GitHub Desktop 里接着怎么操作**

当前这台机器的根目录 `hardwareengineer/` **还没有执行过 `git init`**（还是普通文件夹），GitHub Desktop 之前是在「Add / Create Repository」流程里扫描出了超限文件。接着这样做：

1. 在弹出的「Files too large」窗口点 **Cancel** 关掉它。
2. 关掉 GitHub Desktop 重开一次，然后在 `File → Add Local Repository` 重新选择 `C:/Users/appler/Desktop/lowmicrogravity/hardwareengineer`，让它按新的 `.gitignore` 重新扫描（如果提示目录还不是 git 仓库，按提示 `Create a repository here` 即可，不会改动你的源码）。
3. 看左侧待提交文件列表：确认**没有** `.lcs`、`jlc_library.sqlite3`、`catalog_staging.sqlite3`、`cache.sqlite3`、`release-assets/`、`providers.json`，最大的文件是两个不到 20MB 的 MP4。
4. 正常 `Commit` → 右上角 `Publish repository`（或已有远端时点 `Push origin`）即可推上 GitHub。
   - 如果之前本地已经生成过包含大文件的提交历史（旧 `.git` 里已 commit 过 3GB 文件），光改 `.gitignore` 不够——Git 推的是整个历史。此时最简单的干净做法是把 `.git` 文件夹删掉重新初始化一次仓库（源码和未跟踪数据文件都不会受影响），再 Commit → Push。

### 7.3 新电脑怎么用：代码仓库轻、硬件库「嵌进控制台、用时再下载」

你要的「**新电脑下载代码时不带硬件库，硬件库功能嵌在控制台里，要用时再下载**」已经完整实现并实测通过：后端下载引擎（`catalog_download.py`）+ 3 个 HTTP 接口 + CLI 子命令 + 独立下载脚本 + 前端「芯片库」顶部下载卡片 + 一键打包/上传 Release 脚本，全部齐了。

整体分工一句话：**代码走 Git（95.2 MiB，秒克隆），数据走 GitHub Release（单个附件上限 2GB，支持断点续传），两边互不拖累。**

#### 第一步（只有仓库主人做一次）：把硬件库数据包挂到 GitHub Release

新电脑点下载时去哪拉文件？放在 **GitHub 官方 Release 附件**里最稳（代码仓库单文件限 100 MiB，但 **Release 附件单个允许最大 2 GB**，而且下载不占 git 历史、支持 HTTP Range 断点续传）。

我已经把要上传的文件全部准备好了，放在 `hardware-agent-console/release-assets/`（本地已用硬链接生成好，总大小如下表）：

| 文件 | 大小（MiB） | 内容 | 上传建议 |
| --- | --- | --- | --- |
| `part-000.lcs` ~ `part-013.lcs` | 7.58 ~ 11.10 MiB/个，合计 151.66 MiB | 7,295,367 条立创元件主分片（14 个） | **必传** |
| `manifest.json` | 0.05 MB（49,350 字节） | 分片库清单（下载器强制最后安装它） | **必传** |
| `catalog-release-index.json` | 4,754 字节 | 17 个文件的字节数与 SHA-256 校验清单 | **必传** |
| `jlc-library-slim.sqlite3` | 82.58 MiB（86.59 MB） | 精简 Studio 官方封装库（34,862 料号） | 建议传（脚本默认就会传它） |
| `lcsc-parts-7m.zip` | 88.56 MiB（92.86 MB） | 146 个 `.tsv.xz` 小文件的打包 | 可选（需要额外加 `--include-small-files`） |

**上传方式 A：命令行一键上传（推荐，`gh` 已装好在 PATH 里）**

先确认代码已经 push 到 GitHub（本地已经 `git init` 且有 `remote.origin.url`），然后在仓库根目录 `hardwareengineer/` 执行：

```bash
# 1. 登录一次 GitHub CLI（只需登录一次，之后不用重登）
"C:/Program Files/GitHub CLI/gh.exe" auth login
# 如果 gh 已在 PATH 中（本机已确认在 PATH），直接敲：gh auth login

# 2. 自动创建 tag 为 catalog-v1 的 Release 并上传核心附件 + Studio 精简库（共 17 个文件）
.venv/Scripts/python.exe hardware-agent-console/scripts/upload_catalog_release.py

# 可选：连 lcsc-parts-7m.zip（88.56 MiB）也一起传
.venv/Scripts/python.exe hardware-agent-console/scripts/upload_catalog_release.py --include-small-files

# 可选：如果代码 remote 还没配，手动指定 GitHub 仓库 owner/repo
.venv/Scripts/python.exe hardware-agent-console/scripts/upload_catalog_release.py --repo 你的用户名/仓库名
```

这个脚本会自动：检查 `gh auth status` → 从 `git config --get remote.origin.url` 解析仓库（或用 `--repo` 指定）→ 若 `catalog-v1` Release 不存在就创建 → 用 `gh release upload --clobber` 上传（重跑会覆盖同名旧附件，幂等）。成功后 Release 下载目录地址就是 `https://github.com/<owner>/<repo>/releases/download/catalog-v1`。

**上传方式 B：纯网页手动上传（完全不想敲命令）**

1. 打开你的 GitHub 仓库网页 → 右侧 **Releases** → **Draft a new release**。
2. **Tag 必须填 `catalog-v1`**（标题随便写，比如「硬件库按需下载数据包」），目标分支选刚推的分支。
3. 把 `hardware-agent-console/release-assets/` 里这 **17 个文件**全部选中拖进附件框：`catalog-release-index.json`、`manifest.json`、`jlc-library-slim.sqlite3`、以及 `part-000.lcs` 到 `part-013.lcs`。
4. 点底部 **Publish release** 发布（注意别保存成 Draft 草稿，草稿状态外部下载不到）。

> 以后如果重新构建了分片库，先跑一次 `.venv/Scripts/python.exe hardware-agent-console/scripts/prepare_catalog_release.py` 刷新 `release-assets/` 里的附件和索引，再重跑 `upload_catalog_release.py` 覆盖上传即可（如果改了 tag 名，新电脑记得设环境变量 `CATALOG_RELEASE_TAG` 或在输入框填完整下载目录 URL）。

#### 第二步（每台新电脑）：三种下载方式任选

1. **网页控制台点按钮（最省事，推荐）**
   - 新电脑 `git clone` 你的仓库 → 建 Python 虚拟环境装依赖（见 2.6）→ 起后端打开 `http://127.0.0.1:8010/`（前端 `dist` 已随仓库带来，不用 npm build）→ 点「**芯片库**」标签。
   - 顶部出现「**硬件库按需下载（代码包未附带大库文件）**」卡片。它会自动从 `git remote get-url origin` 识别出 `https://github.com/<owner>/<repo>/releases/download/catalog-v1`，直接点「开始下载」即可。
   - 想要官方封装更全，勾选「同时下载 Studio 精简封装库」，会多下 82.58 MiB 的 `jlc-library-slim.sqlite3` 并自动放到 `backend/data/studio/jlc_library.sqlite3`。
   - 下载中有实时进度条、速度、已下/总量；点「取消」或中途断网，`.part` 文件保留在目录里，下次再点开始**从断点续传**（HTTP `Range: bytes=...`）。
   - 全部下完（`manifest.json` 最后写入）后，后端自动调用 `CatalogStore.refresh_if_changed()` **热加载分片**，卡片自动收起变绿，列表立刻能查 729 万料号。

2. **命令行一行下载（不开网页也能先下好）**

   在仓库根目录执行（二选一）：
   ```bash
   # 独立脚本（最灵活，参数名直白）
   # 默认只下核心 729 万主分片；加 --include-studio 顺带下 Studio 精简封装库
   .venv/Scripts/python.exe hardware-agent-console/scripts/download_catalog.py \
     --url https://github.com/<owner>/<repo>/releases/download/catalog-v1 --include-studio

   # 或用仓库内置 CLI（先 cd 到 hardware-agent-console/backend）
   cd hardware-agent-console/backend
   ../../.venv/Scripts/python.exe -m app.workbench.cli catalog download --url https://github.com/<owner>/<repo>/releases/download/catalog-v1 --all
   ```
   `--url` 填得很随意也能认：支持完整下载目录 URL、`https://github.com/owner/repo`、`git@github.com:owner/repo.git`、甚至 `https://github.com/owner/repo/releases/tag/catalog-v1` 网页地址，代码会自动归一化成下载目录地址。命令不带 `--url` 时则自动找已保存地址/环境变量/git remote。

3. **API 接口控制（适合写脚本或第三方前端集成）**
   - `GET /api/wb/catalog/download/status`：返回本地库是否可用、下载源、远端/本地索引状态、17 个文件各自的本地字节数和 `.part` 残留字节数、`job` 进度对象。
   - `POST /api/wb/catalog/download/start`：请求体见 5.4 `CatalogDownloadBody`。重复点击返回 **HTTP 409**（已有任务在跑）；没配置任何下载源返回 **HTTP 400**。
   - `POST /api/wb/catalog/download/cancel`：置位取消标志，当前分片流式写完安全块后停止，保留 `.part`。
   - **不碰浏览器跨域（CORS）问题**：拉取 `catalog-release-index.json` 和分片全部在后端用 Python `httpx` 完成，浏览器只跟自己本机的 `127.0.0.1:8010` 通信。

**没下载 Studio 精简封装库，能画板子吗？**

能。`jlc_library.sqlite3` 缺失时，后端第一次访问会自动建空库，并从代码自带的 `app/studio/seed_parts.json`（822 KB，随 Git 仓库走）灌入 **41 个核心角色元件**（这 41 个种子全部自带封装焊盘定义，已实测 pads 齐全），PCB 选型/布局/布线/导出照样能跑。区别只是官方 `jlc_library` 封装数量从 25 种全集（在 3.48 万精简库里）变成种子里的常用项，遇到冷门封装会走参数化合成封装（`footprint_source='synthesized'`）。如果你希望画板子更接近嘉立创现货库，建议下载时勾上 Studio 精简封装库。

#### 第三步：不想放 GitHub Release 也行（自建 HTTP 服务器 / 内网镜像 / 本机局域网）

下载器只要求一个「静态 HTTP 目录」：里面能直接通过 `<目录URL>/<文件名>` 访问到 `catalog-release-index.json`（或只靠代码内置的索引也能下，但建议放上索引文件）、`manifest.json` 和 14 个 `.lcs`。例如：

```bash
# 局域网内一台电脑共享 release-assets 目录：
cd hardware-agent-console/release-assets
python -m http.server 9000
# 其他电脑在下载卡片输入框填 http://<那台电脑的IP>:9000 即可下载
```

下载源 URL 的解析优先级（高 → 低）：
1. 调用时显式传入的地址（卡片输入框、`start` 接口的 `base_url`、脚本 `--url`）——手动传过一次非空自定义 URL 后，还会写入 `data/workbench/download_source.json` 记忆下来；
2. 已保存的 `download_source.json` 里的自定义地址（存在即生效，会覆盖环境变量和 git remote）；
3. 环境变量 `CATALOG_RELEASE_BASE_URL` 或 `CATALOG_RELEASE_URL`；
4. `git remote get-url origin` 自动推导出的 `https://github.com/<owner>/<repo>/releases/download/<tag>`。

#### 实测验证结果（全部真跑过）

用本地 `python -m http.server` 模拟数据托管，再新建一个**完全空白的目录假装新电脑**跑下载：
- 下之前 `available=False, total=0`，程序和网页照常启动不报错；
- 下载 151.7 MiB 实测耗时约 2.6 秒（本地回环网络），完成后**同一个运行中的进程不重启**就自动识别出 `total=7,295,367`、14 个分片；
- 抽查文件 SHA-256 与原文件逐字节一致；再跑一遍下载会跳过本地已存在且字节数完全匹配的文件；
- 测试途中还发现并修复了 `_target_path` 在自定义 `WB_CATALOG_DIR` 下落盘路径的边界问题，现在无论默认路径还是环境变量自定义路径，分片都会准确落进运行库读取的目录。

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
    **不能创建电路板**。现在只有配置了任意 AI 服务商 API Key（`/wb` 服务商页、`/lab?tab=keys` 或环境变量），Studio 新建工程、Workbench 流程/PCB 工具、AI Lab 提示词建板才会解锁，否则一律 403 `api_key_required`。不配 Key 仍可离线使用：元件库检索与报价、计算工具、手写电路仿真（`/sim` 网表）、硬件百科、已有工程的只读查看/DRC/导出。76 家支持的厂商见 13.3。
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
17. **新电脑点下载提示「尚未配置硬件库下载地址」怎么办？**
    说明代码里还没拿到 Release 地址。检查三件事：① 代码是不是 `git clone` 下来的（zip 下载解压没有 `.git` 目录，`git remote` 读不到）？② `git remote get-url origin` 有没有输出你的 GitHub 仓库地址？③ 你是否已经在 GitHub 网页上把 `catalog-v1` Release 发布出来了（草稿 Draft 状态别人拉不到）？最快的办法是直接在卡片输入框里粘贴完整地址 `https://github.com/<owner>/<repo>/releases/download/catalog-v1` 再点开始。
18. **硬件库下载到一半断网了 / 我点了取消，会不会前功尽弃？**
    不会。每个分片先写到 `<文件名>.part`，下载器发送 HTTP `Range` 请求从 `.part` 已有字节数处接着下；服务器支持 `206 Partial Content` 就续传，不支持就退回 `200` 整文件重下当前这一个分片，已下完的其他分片不会重下。全部校验字节数无误后才会 `os.replace` 原子改名成正式文件。
19. **下载接口报 409 Conflict 是什么意思？**
    意思是后台已经有一个下载任务正在跑了（`job.status == 'running'`），同一个进程同时只允许跑一个下载任务，防止两个线程同时写同一个 `.part` 文件。等它跑完或先调 `POST /api/wb/catalog/download/cancel` 再重新发起。
20. **GitHub Desktop 里仍然看到 3GB 的 `cache.sqlite3` 或 2.89GB 的 `jlc_library`？**
    两个原因：① 它是重启前打开的，还拿着旧的扫描结果——关掉重开或重新 `Add Local Repository`；② 你之前已经把这几个大文件 commit 进过本地 git 历史了——`.gitignore` 只能防「未跟踪文件」，挡不住已跟踪文件。先用 `git rm --cached <文件路径>` 把它们从跟踪里移除（加 `--cached` 不会删你硬盘上的文件！），或者按 7.2 ④ 重置本地 `.git` 历史后再推。

---

## 九、能做什么、不能做什么（老实说）

**能做的（真跑过）**：729 万+ 料号本地查、手写电路仿真（直流/交流/瞬态/蒙特卡洛/傅里叶/SVG）、需求自动生成 PCB 并两层布线、DRC 检查、导出全部制造文件、3D 场景与视频、嘉立创实时价/库存/报价、真实下单链接、硬件百科、多模式网页界面、命令行工具。

**不能做的（直说）**：
- 不自动下单、不自动付款；
- 不保证生成的板子一次布通（历史样板实测均存在未布通连接，需要人工补线或在嘉立创 EDA 中处理）；
- 元件库不是 100%（94.23%，差的要嘉立创签名密钥）；
- 仿真不是完整 SPICE 签核（不做高速/射频/EMC/热/寿命签核）；
- 自动布线器当前只在顶层 / 底层建立 A* 布线网格，内层不参与走线（4 层板的内层铜皮仅保留在叠层定义中）。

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
- **45° 斜角倒角（chamfer）**：默认开启，把直角拐角削成斜角缩短走线。但很负责任地做了保护——它会用真实几何 DRC 检查倒角后违规数有没有增加，在 `0.55 / 0.35 / 0.2 mm` 里挑**最大的不引入新违规**的倒角尺寸；全都不行就退回直角。因此倒角只在真实几何 DRC 通过时才保留，部分线段可能 `chamfered=false`。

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
- **区分「几何违规」和「未布通」**：`flow.py` 和 Studio 日志里专门算了 `drc_geometry_violations`（`counts_by_rule` 里排除 `unrouted_connection` 后剩下的和）。几何违规与未布通分别统计：已画出的线互不打架、不碰板边、宽度达标时几何违规为 0；没布通的线单独以 `unrouted_connection` 列出来，绝不混为一谈。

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

### 12.5 硬件库的分发与按需下载底层架构（`catalog_download.py` 源码级）

这一节把「代码瘦、用时再下」是怎么实现的讲透，方便你以后自己改下载源或排查问题。核心代码在 `backend/app/workbench/catalog_download.py`（约 430 行）。

**① 代码里不硬编码仓库地址，下载地址怎么自动找到**

`resolve_base_url(override="")` 按下面顺序依次尝试，拿到第一个非空结果（返回 `(base_url, source_kind)` 二元组，`source_kind` 标明来源，代码里原样的值分别是 `'custom'`、`'saved'`、`'env'`、`'git-remote'`、`'unset'`）：

1. 调用者显式传入的 `override`（网页输入框 / API `base_url` / CLI `--url`）；如果它是非空且合法的自定义 URL，会顺手写入 `download_source.json` 保存下来。
2. 本地保存的 `data/workbench/download_source.json` 里记录的 `base_url`。
3. 环境变量 `CATALOG_RELEASE_BASE_URL` 或 `CATALOG_RELEASE_URL`。
4. 本地 `git remote get-url origin`：把 `git@github.com:owner/repo.git` 或 `https://github.com/owner/repo(.git)` 转成 `https://github.com/owner/repo/releases/download/<tag>`，`<tag>` 取环境变量 `CATALOG_RELEASE_TAG` 或默认 `catalog-v1`。

另外，`normalize_base_url` 会把各种人类随手粘贴的输入统一洗成「末尾不带斜杠的下载目录 URL」：GitHub 仓库主页 URL、`.../releases/tag/<tag>` 网页 URL、SSH 地址、带或不带 `.git` 后缀都支持。

**② 文件清单（索引）从哪来、没有网也能知道吗**

- 代码里打包了一份静态索引 `app/workbench/catalog_release_index.json`（17 个文件的 `name`、`group`（`core`/`studio`/`manual`）、`target` 落盘相对路径、`bytes`、`sha256`、`release_tag`），外加 `prepare_catalog_release.py` 生成的远端版。
- 请求 `status` 接口时，如果有下载地址，后端会尝试 `GET <base_url>/catalog-release-index.json`（15 秒超时），成功则返回 `index_source: "remote"`（能看到远端最新的文件大小）；如果远端索引还没传或网络失败，自动回退到代码内置索引并返回 `index_source: "bundled"` 和 `index_error` 原因，**界面照常能列出 14 个分片让用户去下载**。

**③ 落盘路径映射（`_target_path`）**

- `target` 为 `catalog/xxx`（`part-*.lcs` 和 `manifest.json`）→ 写到 `catalog.catalog_dir()`（尊重 `WB_CATALOG_DIR` 环境变量）下；
- `target` 为 `studio/jlc_library.sqlite3`（Release 里叫 `jlc-library-slim.sqlite3`）→ 重命名映射写到 `backend/data/studio/jlc_library.sqlite3`（Studio 封装库运行时读取的位置）。

**④ 断点续传、原子落盘与「manifest 最后写」为什么重要**

- 每个文件先下载到 `<目标文件名>.part`。开始请求时如果 `.part` 已存在且大小 `>0`，请求头带 `Range: bytes=<已下载>-`。
- 服务端返回 `206` → 以追加模式接着写；返回 `200`（服务端不支持 Range 或忽略了 Range）→ 清空 `.part` 从头重写；返回 `416`（`Range` 超出范围，通常是 `.part` 已经完整）→ 直接核对目标大小并收尾。
- 流式读的过程中每收到数据块就累加字节数并更新全局 `_JOB`（当前文件名、已下字节、总字节、百分比、瞬时速率、已完成文件数），前端每秒轮询一次就能看到平滑进度。
- 单文件字节数与索引期望不一致会抛错，不会把半截文件改名成正式文件。字节数完全一致后才执行 `os.replace(part, dest)` 原子替换。
- 选文件列表 `_select_files` 会强制把 `manifest.json`（`install_last` 标记）**排到最最后一个下**。这一点非常关键：如果 `manifest.json` 先到，运行中的 `CatalogStore` 会读到一份引用着还没下完分片的清单，导致热加载出错或读到残缺库；最后放 `manifest.json` 保证「要么旧库完好可用，要么新库一次性完整上线」。
- 全部完成后自动调用 `catalog.get_store().refresh_if_changed()`。`CatalogStore` 内部维护分片清单签名（mtime + size），签名变了就立刻重新扫描 14 个 `.lcs` 建立二分索引并更新 `total=7,295,367`，**当前 Python 进程和其他正在浏览的页面完全无感**。

**⑤ 任务并发控制与取消**

模块级 `_JOB` 字典 + `_LOCK` 互斥锁保证单进程最多只有一个后台下载任务（`threading.Thread(daemon=True)`）；任务运行中再次调 `start_download` 抛 `ValueError`（API 层转成 HTTP 409）。取消靠一个 `threading.Event`，下载循环每块检查一次，取消后状态置为 `cancelled`，`.part` 原样保留供下次续传。`download_sync` 则是同进程同步版本，给 CLI 和脚本直接调用，不占 uvicorn 后台任务表。

---

---

## 十三、64 个内置工具、76 家模型厂商与 MCP 接入

### 13.1 64 个内置工具完整清单（按 9 大功能分组）

Workbench 内置了 **64 个可直接调用的工具**（定义在 `app/workbench/tools.py`）。网页工具箱、`/tools` CLI、`POST /api/wb/tools/{name}/run`、MCP 全都共用这同一个工具注册表。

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
| `system` | 系统与项目 | 4 |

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

#### 系统与项目（system，4 个）

| 工具名（调用时用这个） | 名称 | 功能说明 | 参数列表（加粗必填） |
| --- | --- | --- | --- |
| `system_overview` | 系统总览 | Catalog, providers, tools, legacy CLI and board-creation gate at a glance. | 无参数 |
| `project_list` | 项目列表 | List generated workbench projects (no absolute paths). | 无参数 |
| `project_get` | 项目详情 | Get a generated project by id. | **`id`（string）** |
| `tool_list` | 工具列表 | List registered tools, optionally filtered by group. | `group`（string） |

### 13.2 工具调用的三种方式

1. **CLI 交互模式**：`/tools calc` 只看计算器分组；`/toolinfo calc_led_resistor` 打印完整 JSON Schema；`/tool calc_led_resistor {"vsupply":5,"vf":2,"current_mA":10}` 直接运行。
2. **CLI 直参模式**：`python -m app.workbench.cli tool calc_led_resistor '{"vsupply":5,"vf":2,"current_mA":10}'`（见 4.4 实测输出）。
3. **HTTP API**：`POST /api/wb/tools/{name}/run`，请求体 `{"args": {...}}`（见 5.7 例 1）。

### 13.3 76 家全球 AI 模型厂商完整列表（按分类）

系统内置 **76 家**模型厂商（14 家常用置顶，其余按分类排列），全部走 OpenAI 兼容协议，定义在 `app/workbench/providers.py`。既可以设环境变量，也可以在网页 `/wb`「服务商」按分类筛选配置（或用 `/lab?tab=keys` 配置共享 Key），还可以用 CLI `/provider set <id> <key> [model]` 配置（配好后写入本地配置文件，`/provider test <id>` 会真发一次请求测试延迟和连通性并返回毫秒数）。

**分类统计**：常用置顶 14 · 国际 31 · 国内 22 · 聚合平台 7 · 云平台 4 · 本地/自建 11 · 自定义 1（合计 76 家）。

**特殊 Base URL / 鉴权说明**：
- `azure-openai`：把 `base_url` 里的 `YOUR-RESOURCE` 换成 Azure 资源名；模型字段填部署名（Deployment Name）；请求自动附加 `api-key` 请求头。
- `vertex-ai`：把 `YOUR_PROJECT` 换成 GCP 项目 ID；`api_key` 填短期 OAuth2 Access Token（`gcloud auth print-access-token`）。
- `databricks`：把 `YOUR-WORKSPACE` 换成工作区名；密钥填 Databricks PAT；模型字段填 serving endpoint 名称。
- `cloudflare`：把 `YOUR_ACCOUNT_ID` 换成 Cloudflare Account ID；密钥填 Workers AI API Token。
- 本地厂商（`ollama`、`lmstudio`、`vllm`、`llamacpp`、`localai`、`jan`、`xinference`、`textgen`、`docker-model`）调用本地模型不强制真实云端 Key；但为了通过「创建电路板」门禁，仍需在服务商或 AI Lab 中填入任意占位 Key 以表示已启用模型配置。
- 不在列表里的任意 OpenAI 兼容网关，请用 `custom` 填 `base_url` 与模型 ID。
- 兼容性兜底：`providers._create_chat_completion()` 对不支持 `response_format` / `max_tokens` / `temperature` 的厂商会自动降级重试（最多 4 次），Azure 自动改用 `api-key` 头。


#### 常用置顶（14 家）

| 厂商 ID | 厂商名称 | 分类 | 推荐模型（第一个为常用默认） | 可用环境变量名 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `deepseek` | DeepSeek | 国内 | `deepseek-chat`、`deepseek-reasoner` | `WB_DEEPSEEK_API_KEY`、`DEEPSEEK_API_KEY` | OpenAI 兼容；deepseek-chat 快，deepseek-reasoner 擅长推理。 |
| `mimo` | 小米 MiMo | 国内 | `mimo-v2-flash` | `WB_MIMO_API_KEY`、`MIMO_API_KEY` | OpenAI 兼容；模型 ID 可在设置中自行修改。 |
| `doubao` | 豆包（火山方舟） | 国内 | `doubao-seed-1-6-250615`、`doubao-1-5-pro-32k-250115`、`doubao-1-5-lite-32k-250115` | `WB_DOUBAO_API_KEY`、`ARK_API_KEY`、`DOUBAO_API_KEY` | 火山方舟推理接入点 / 模型 ID 均可填写。 |
| `glm` | 智谱 GLM | 国内 | `glm-4.6`、`glm-4.5-air`、`glm-4.5-flash` | `WB_GLM_API_KEY`、`ZHIPUAI_API_KEY`、`ZHIPU_API_KEY` | OpenAI 兼容。 |
| `kimi` | Kimi（月之暗面） | 国内 | `kimi-k2-0905-preview`、`kimi-k2-turbo-preview`、`moonshot-v1-32k` | `WB_KIMI_API_KEY`、`MOONSHOT_API_KEY`、`KIMI_API_KEY` | OpenAI 兼容。 |
| `opencode` | OpenCode（Zen） | 聚合平台 | `grok-code`、`qwen3-coder`、`kimi-k2` | `WB_OPENCODE_API_KEY`、`OPENCODE_API_KEY` | OpenCode 官方模型网关（OpenAI 兼容），模型 ID 可在设置中修改。 |
| `gemini` | Google Gemini | 国际 | `gemini-2.5-pro`、`gemini-2.5-flash`、`gemini-2.5-flash-lite` | `WB_GEMINI_API_KEY`、`GEMINI_API_KEY`、`GOOGLE_API_KEY` | 使用 Gemini 的 OpenAI 兼容端点。 |
| `openai` | ChatGPT（OpenAI） | 国际 | `gpt-5`、`gpt-4.1`、`gpt-4o` | `WB_OPENAI_API_KEY`、`OPENAI_API_KEY`、`CHATGPT_API_KEY` | 也支持自定义 base_url 指向兼容网关。 |
| `claude` | Claude（Anthropic） | 国际 | `claude-sonnet-4-5`、`claude-opus-4-1`、`claude-haiku-4-5` | `WB_CLAUDE_API_KEY`、`ANTHROPIC_API_KEY`、`CLAUDE_API_KEY` | Anthropic 提供 OpenAI SDK 兼容端点 /v1。 |
| `grok` | Grok（xAI） | 国际 | `grok-4`、`grok-4-fast-reasoning`、`grok-code-fast-1` | `WB_GROK_API_KEY`、`XAI_API_KEY`、`GROK_API_KEY` | OpenAI 兼容。 |
| `qwen` | 通义千问（百炼） | 国内 | `qwen3-coder-plus`、`qwen-max`、`qwen-plus` | `WB_QWEN_API_KEY`、`DASHSCOPE_API_KEY`、`QWEN_API_KEY` | 阿里云百炼 OpenAI 兼容模式。 |
| `mistral` | Mistral | 国际 | `mistral-large-latest`、`magistral-medium-latest`、`codestral-latest` | `WB_MISTRAL_API_KEY`、`MISTRAL_API_KEY` | OpenAI 兼容。 |
| `huggingface` | Hugging Face（Router） | 聚合平台 | `Qwen/Qwen3-Coder-480B-A35B-Instruct`、`deepseek-ai/DeepSeek-V3.1`、`meta-llama/Llama-3.3-70B-Instruct` | `WB_HUGGINGFACE_API_KEY`、`HF_TOKEN`、`HUGGINGFACE_API_KEY` | Hugging Face Inference Providers 的 OpenAI 兼容路由。 |
| `minimax` | MiniMax | 国内 | `MiniMax-M2`、`MiniMax-Text-01`、`abab6.5s-chat` | `WB_MINIMAX_API_KEY`、`MINIMAX_API_KEY` | OpenAI 兼容。 |


#### 国际（26 家）

| 厂商 ID | 厂商名称 | 分类 | 推荐模型（第一个为常用默认） | 可用环境变量名 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `cohere` | Cohere | 国际 | `command-a-03-2025`、`command-r-plus` | `WB_COHERE_API_KEY`、`COHERE_API_KEY` | Compatibility API。 |
| `groq` | Groq | 国际 | `llama-3.3-70b-versatile`、`kimi-k2-instruct` | `WB_GROQ_API_KEY`、`GROQ_API_KEY` | OpenAI 兼容。 |
| `together` | Together AI | 国际 | `deepseek-ai/DeepSeek-V3.1`、`Qwen/Qwen3-Coder` | `WB_TOGETHER_API_KEY`、`TOGETHER_API_KEY` | OpenAI 兼容。 |
| `fireworks` | Fireworks AI | 国际 | `accounts/fireworks/models/deepseek-v3`、`accounts/fireworks/models/qwen3-coder` | `WB_FIREWORKS_API_KEY`、`FIREWORKS_API_KEY` | OpenAI 兼容。 |
| `cerebras` | Cerebras | 国际 | `llama-3.3-70b`、`qwen-3-coder-480b` | `WB_CEREBRAS_API_KEY`、`CEREBRAS_API_KEY` | OpenAI 兼容。 |
| `sambanova` | SambaNova | 国际 | `DeepSeek-V3.1`、`Meta-Llama-3.3-70B-Instruct` | `WB_SAMBANOVA_API_KEY`、`SAMBANOVA_API_KEY` | OpenAI 兼容。 |
| `nebius` | Nebius | 国际 | `deepseek-ai/DeepSeek-V3.1`、`Qwen/Qwen3-Coder-480B` | `WB_NEBIUS_API_KEY`、`NEBIUS_API_KEY` | OpenAI 兼容。 |
| `novita` | Novita AI | 国际 | `deepseek/deepseek-v3.1`、`qwen/qwen3-coder` | `WB_NOVITA_API_KEY`、`NOVITA_API_KEY` | OpenAI 兼容。 |
| `github-models` | GitHub Models | 国际 | `openai/gpt-4o`、`deepseek/DeepSeek-V3-0324`、`meta/Llama-3.3-70B-Instruct` | `WB_GITHUB_MODELS_API_KEY`、`GITHUB_MODELS_API_KEY` | GitHub PAT 作为密钥；模型 ID 形如 publisher/model。 |
| `perplexity` | Perplexity | 国际 | `sonar-pro`、`sonar`、`sonar-reasoning-pro` | `WB_PERPLEXITY_API_KEY`、`PERPLEXITY_API_KEY` | OpenAI 兼容的联网搜索模型。 |
| `meta-llama` | Meta Llama API | 国际 | `Llama-4-Maverick-17B-128E-Instruct-FP8`、`Llama-4-Scout-17B-16E-Instruct`、`Llama-3.3-70B-Instruct` | `WB_META_LLAMA_API_KEY`、`LLAMA_API_KEY` | Meta 官方 Llama API 的 OpenAI 兼容端点。 |
| `ai21` | AI21 Labs | 国际 | `jamba-1.5-large`、`jamba-1.5-mini` | `WB_AI21_API_KEY`、`AI21_API_KEY` | AI21 Jamba OpenAI 兼容端点。 |
| `upstage` | Upstage（韩国） | 国际 | `solar-pro2`、`solar-mini` | `WB_UPSTAGE_API_KEY`、`UPSTAGE_API_KEY` | 韩国 Upstage Solar 模型，OpenAI 兼容。 |
| `sarvam` | Sarvam AI（印度） | 国际 | `sarvam-m` | `WB_SARVAM_API_KEY`、`SARVAM_API_KEY` | 印度 Sarvam AI OpenAI 兼容端点。 |
| `nvidia` | NVIDIA NIM | 国际 | `deepseek-ai/deepseek-r1`、`meta/llama-3.3-70b-instruct`、`qwen/qwen2.5-coder-32b-instruct` | `WB_NVIDIA_API_KEY`、`NVIDIA_API_KEY`、`NGC_API_KEY` | NVIDIA NIM 托管推理，OpenAI 兼容。 |
| `deepinfra` | DeepInfra | 国际 | `deepseek-ai/DeepSeek-V3.1`、`Qwen/Qwen3-Coder-480B-A35B-Instruct`、`meta-llama/Llama-3.3-70B-Instruct` | `WB_DEEPINFRA_API_KEY`、`DEEPINFRA_API_KEY` | OpenAI 兼容推理平台。 |
| `lambda` | Lambda | 国际 | `deepseek-v3-1`、`qwen3-coder-480b-a35b-instruct`、`llama-3.3-70b-instruct` | `WB_LAMBDA_API_KEY`、`LAMBDA_API_KEY` | Lambda Inference API，OpenAI 兼容。 |
| `hyperbolic` | Hyperbolic | 国际 | `deepseek-ai/DeepSeek-V3`、`Qwen/Qwen3-Coder-480B-A35B-Instruct` | `WB_HYPERBOLIC_API_KEY`、`HYPERBOLIC_API_KEY` | OpenAI 兼容。 |
| `baseten` | Baseten | 国际 | `deepseek-ai/DeepSeek-V3.1`、`openai/gpt-oss-120b` | `WB_BASETEN_API_KEY`、`BASETEN_API_KEY` | Baseten Model APIs，OpenAI 兼容。 |
| `featherless` | Featherless AI | 国际 | `meta-llama/Llama-3.3-70B-Instruct`、`Qwen/Qwen3-32B` | `WB_FEATHERLESS_API_KEY`、`FEATHERLESS_API_KEY` | 开源模型托管，OpenAI 兼容。 |
| `venice` | Venice AI | 国际 | `llama-3.3-70b`、`qwen3-235b` | `WB_VENICE_API_KEY`、`VENICE_API_KEY` | OpenAI 兼容。 |
| `chutes` | Chutes | 国际 | `deepseek-ai/DeepSeek-V3-0324`、`Qwen/Qwen3-Coder-480B-A35B-Instruct` | `WB_CHUTES_API_KEY`、`CHUTES_API_KEY` | OpenAI 兼容去中心化推理平台。 |
| `ovhcloud` | OVHcloud AI Endpoints | 国际 | `Meta-Llama-3_3-70B-Instruct`、`Qwen3-32B` | `WB_OVH_API_KEY`、`OVH_AI_ENDPOINTS_ACCESS_TOKEN` | 欧洲 OVHcloud AI Endpoints，OpenAI 兼容。 |
| `scaleway` | Scaleway（欧洲） | 国际 | `llama-3.3-70b-instruct`、`qwen3-coder-30b-a3b-instruct` | `WB_SCALEWAY_API_KEY`、`SCW_SECRET_KEY` | 欧洲 Scaleway Generative APIs，OpenAI 兼容。 |
| `ionos` | IONOS AI Model Hub | 国际 | `meta-llama/Llama-3.3-70B-Instruct`、`mistralai/Mistral-Small-24B-Instruct-2501` | `WB_IONOS_API_KEY`、`IONOS_API_KEY` | 德国 IONOS AI Model Hub，OpenAI 兼容。 |
| `friendli` | FriendliAI（韩国） | 国际 | `meta-llama-3.3-70b-instruct`、`Qwen/Qwen3-32B` | `WB_FRIENDLI_API_KEY`、`FRIENDLI_TOKEN` | 韩国 FriendliAI Serverless，OpenAI 兼容。 |


#### 国内（15 家）

| 厂商 ID | 厂商名称 | 分类 | 推荐模型（第一个为常用默认） | 可用环境变量名 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `stepfun` | 阶跃星辰 StepFun | 国内 | `step-2-16k`、`step-1v-8k` | `WB_STEPFUN_API_KEY`、`STEPFUN_API_KEY` | OpenAI 兼容。 |
| `baichuan` | 百川智能 | 国内 | `Baichuan4`、`Baichuan3-Turbo` | `WB_BAICHUAN_API_KEY`、`BAICHUAN_API_KEY` | OpenAI 兼容。 |
| `hunyuan` | 腾讯混元 | 国内 | `hunyuan-turbos-latest`、`hunyuan-t1-latest` | `WB_HUNYUAN_API_KEY`、`HUNYUAN_API_KEY` | OpenAI 兼容。 |
| `ernie` | 百度文心 | 国内 | `ernie-4.5-turbo-128k`、`ernie-x1-turbo-32k` | `WB_ERNIE_API_KEY`、`QIANFAN_API_KEY` | 千帆 v2 OpenAI 兼容。 |
| `spark` | 讯飞星火 | 国内 | `4.0Ultra`、`generalv3.5` | `WB_SPARK_API_KEY`、`SPARK_API_KEY` | OpenAI 兼容。 |
| `yi` | 零一万物 Yi | 国内 | `yi-lightning`、`yi-large` | `WB_YI_API_KEY`、`YI_API_KEY` | OpenAI 兼容。 |
| `qwen-intl` | 通义千问（国际站） | 国内 | `qwen-max`、`qwen-plus`、`qwen3-coder-plus` | `WB_QWEN_INTL_API_KEY`、`DASHSCOPE_INTL_API_KEY` | 阿里云 Model Studio 国际站 OpenAI 兼容模式。 |
| `kimi-intl` | Kimi（月之暗面国际站） | 国内 | `kimi-k2-0905-preview`、`moonshot-v1-32k` | `WB_KIMI_INTL_API_KEY`、`MOONSHOT_INTL_API_KEY` | Moonshot AI 国际站 OpenAI 兼容端点。 |
| `glm-intl` | 智谱 Z.ai（国际站） | 国内 | `glm-4.6`、`glm-4.5-air` | `WB_GLM_INTL_API_KEY`、`ZAI_API_KEY` | 智谱国际站 Z.ai OpenAI 兼容端点。 |
| `doubao-intl` | 豆包（BytePlus 国际站） | 国内 | `seed-1-6-250615`、`seed-1-6-flash-250715` | `WB_DOUBAO_INTL_API_KEY`、`BYTEPLUS_ARK_API_KEY` | BytePlus ModelArk 国际站，模型字段填接入点 ID 或模型名。 |
| `minimax-intl` | MiniMax（国际站） | 国内 | `MiniMax-M2`、`MiniMax-Text-01` | `WB_MINIMAX_INTL_API_KEY`、`MINIMAX_INTL_API_KEY` | MiniMax 国际站 OpenAI 兼容端点。 |
| `sensetime` | 商汤日日新 | 国内 | `SenseNova-V6-Pro`、`SenseNova-V6-Turbo` | `WB_SENSETIME_API_KEY`、`SENSENOVA_API_KEY` | 商汤日日新 OpenAI 兼容模式。 |
| `modelscope` | 魔搭 ModelScope | 国内 | `Qwen/Qwen3-Coder-480B-A35B-Instruct`、`deepseek-ai/DeepSeek-V3.1` | `WB_MODELSCOPE_API_KEY`、`MODELSCOPE_API_KEY`、`MODELSCOPE_SDK_TOKEN` | 魔搭 API-Inference OpenAI 兼容端点。 |
| `gitee-ai` | Gitee AI 模力方舟 | 国内 | `Qwen3-235B-A22B`、`DeepSeek-V3.1` | `WB_GITEE_AI_API_KEY`、`GITEE_AI_API_KEY` | Gitee AI 模力方舟 OpenAI 兼容端点。 |
| `longcat` | 美团 LongCat | 国内 | `LongCat-Flash-Chat`、`LongCat-Flash-Thinking` | `WB_LONGCAT_API_KEY`、`LONGCAT_API_KEY` | 美团 LongCat 开放平台 OpenAI 兼容端点。 |


#### 聚合平台（5 家）

| 厂商 ID | 厂商名称 | 分类 | 推荐模型（第一个为常用默认） | 可用环境变量名 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `siliconflow` | 硅基流动 | 聚合平台 | `deepseek-ai/DeepSeek-V3.1`、`Qwen/Qwen3-Coder-480B-A35B-Instruct` | `WB_SILICONFLOW_API_KEY`、`SILICONFLOW_API_KEY` | OpenAI 兼容聚合平台。 |
| `openrouter` | OpenRouter（全球聚合） | 聚合平台 | `openai/gpt-4o`、`anthropic/claude-sonnet-4.5`、`google/gemini-2.5-pro` | `WB_OPENROUTER_API_KEY`、`OPENROUTER_API_KEY` | 一个 Key 调用全球数百个模型，OpenAI 兼容。 |
| `requesty` | Requesty（路由） | 聚合平台 | `openai/gpt-4o`、`anthropic/claude-sonnet-4-5`、`deepseek/deepseek-chat` | `WB_REQUESTY_API_KEY`、`REQUESTY_API_KEY` | OpenAI 兼容多模型路由。 |
| `aimlapi` | AIML API | 聚合平台 | `gpt-4o`、`claude-sonnet-4-5`、`deepseek-chat` | `WB_AIMLAPI_API_KEY`、`AIMLAPI_API_KEY` | 多模型聚合平台，OpenAI 兼容。 |
| `cometapi` | CometAPI | 聚合平台 | `gpt-4o`、`claude-sonnet-4-5`、`deepseek-chat` | `WB_COMETAPI_API_KEY`、`COMETAPI_API_KEY` | 多模型聚合平台，OpenAI 兼容。 |


#### 云平台（4 家）

| 厂商 ID | 厂商名称 | 分类 | 推荐模型（第一个为常用默认） | 可用环境变量名 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `azure-openai` | 微软 Azure OpenAI | 云平台 | `gpt-5`、`gpt-4.1`、`gpt-4o` | `WB_AZURE_OPENAI_API_KEY`、`AZURE_OPENAI_API_KEY` | 把 YOUR-RESOURCE 换成 Azure 资源名；模型字段填部署名（Deployment Name）。自动附加 api-key 请求头。 |
| `vertex-ai` | Google Vertex AI | 云平台 | `google/gemini-2.5-pro`、`meta/llama-3.3-70b-instruct-maas` | `WB_VERTEX_API_KEY`、`GOOGLE_OAUTH_ACCESS_TOKEN` | 把 YOUR_PROJECT 换成 GCP 项目 ID；api_key 填短期 OAuth2 Access Token（gcloud auth print-access-token）。 |
| `databricks` | Databricks | 云平台 | `databricks-meta-llama-3-3-70b-instruct`、`databricks-claude-sonnet-4` | `WB_DATABRICKS_API_KEY`、`DATABRICKS_TOKEN` | 把 YOUR-WORKSPACE 换成工作区域名；密钥填 Databricks PAT；模型字段填 serving endpoint 名称。 |
| `cloudflare` | Cloudflare Workers AI | 云平台 | `@cf/meta/llama-3.3-70b-instruct-fp8-fast`、`@cf/qwen/qwen3-30b-a3b-fp8` | `WB_CLOUDFLARE_API_KEY`、`CLOUDFLARE_API_TOKEN` | 把 YOUR_ACCOUNT_ID 换成 Cloudflare Account ID；密钥填 Workers AI API Token。 |


#### 本地/自建（11 家）

| 厂商 ID | 厂商名称 | 分类 | 推荐模型（第一个为常用默认） | 可用环境变量名 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `ollama` | Ollama 本地模型 | 本地/自建 | `qwen3:8b`、`llama3.2:3b`、`deepseek-r1:8b` | `WB_OLLAMA_API_KEY`、`OLLAMA_API_KEY` | 本地推理，无需云端密钥；为通过建板门禁仍需填写占位 Key。 |
| `lmstudio` | LM Studio 本地模型 | 本地/自建 | `qwen2.5-7b-instruct`、`llama-3.2-3b-instruct` | `WB_LMSTUDIO_API_KEY`、`LMSTUDIO_API_KEY` | LM Studio 本地 OpenAI 兼容服务。 |
| `vllm` | vLLM 自建服务 | 本地/自建 | `Qwen/Qwen3-8B`、`deepseek-ai/DeepSeek-V3` | `WB_VLLM_API_KEY`、`VLLM_API_KEY` | vLLM OpenAI 兼容服务，模型 ID 填启动时的 --served-model-name。 |
| `llamacpp` | llama.cpp 本地服务 | 本地/自建 | `local-model` | `WB_LLAMACPP_API_KEY`、`LLAMACPP_API_KEY` | llama-server OpenAI 兼容端点。 |
| `localai` | LocalAI | 本地/自建 | `llama-3.2-3b-instruct`、`qwen2.5-7b-instruct` | `WB_LOCALAI_API_KEY`、`LOCALAI_API_KEY` | LocalAI OpenAI 兼容端点。 |
| `jan` | Jan 本地模型 | 本地/自建 | `local-model` | `WB_JAN_API_KEY`、`JAN_API_KEY` | Jan 本地 OpenAI 兼容服务。 |
| `xinference` | Xinference | 本地/自建 | `qwen3`、`llama-3.3-70b-instruct` | `WB_XINFERENCE_API_KEY`、`XINFERENCE_API_KEY` | Xinference OpenAI 兼容端点。 |
| `textgen` | Text Generation WebUI | 本地/自建 | `local-model` | `WB_TEXTGEN_API_KEY`、`TEXTGEN_API_KEY` | oobabooga Text Generation WebUI 的 OpenAI 兼容 API。 |
| `docker-model` | Docker Model Runner | 本地/自建 | `ai/qwen3`、`ai/smollm2` | `WB_DOCKER_MODEL_API_KEY`、`DOCKER_MODEL_API_KEY` | Docker Desktop 自带模型运行器的 OpenAI 兼容端点。 |
| `litellm` | LiteLLM 自建网关 | 本地/自建 | `gpt-4o`、`claude-sonnet-4-5`、`deepseek-chat` | `WB_LITELLM_API_KEY`、`LITELLM_MASTER_KEY` | 自建 LiteLLM 代理网关，统一转发全球 100+ 模型。 |
| `oneapi` | One API / New API 网关 | 本地/自建 | `gpt-4o`、`deepseek-chat`、`claude-sonnet-4-5` | `WB_ONEAPI_API_KEY`、`ONEAPI_API_KEY` | 自建 One API / New API 网关，OpenAI 兼容。 |


#### 自定义（1 家）

| 厂商 ID | 厂商名称 | 分类 | 推荐模型（第一个为常用默认） | 可用环境变量名 | 说明 |
| --- | --- | --- | --- | --- | --- |
| `custom` | 自定义（OpenAI 兼容） | 自定义 | `custom-model` | `WB_CUSTOM_API_KEY`、`CUSTOM_LLM_API_KEY` | 填写任意 OpenAI 兼容网关的 base_url 与模型 ID（不在列表里的厂商都可在这里接入）。 |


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

配好后可以测连通性：`python -m app.workbench.cli provider test deepseek`；设默认：`provider default deepseek deepseek-chat`。配置任意一家后，Studio / Workbench / AI Lab 的建板入口才会解锁。

### 13.4 MCP（Model Context Protocol）接入方式

支持两种标准 MCP 传输方式：
1. **stdio 模式**：在 MCP 客户端配置里加一条命令，运行 `python -m app.workbench.cli mcp`（工作目录设为 `hardware-agent-console/backend`），它会从标准输入逐行读 JSON-RPC 2.0 请求，往标准输出写响应，支持 `initialize`、`tools/list`、`tools/call`、`prompts/list` 等方法。
2. **HTTP 模式**：直接调已启动后端里的 `GET /api/wb/mcp/info` 和 `POST /api/wb/mcp/rpc`（示例见 5.7 例 3）。

---

## 十四、交付物、视频与文档索引

### 14.1 两个独立讲解视频 + B 站链接

- **B 站视频链接**：<https://www.bilibili.com/video/BV15WSszqERh/>
- **本地视频 1**：`movie/HardwareEngineer_三项目实例讲解_弹幕解说版.mp4`（19.69 MB，5 分 43 秒，1280×720，15fps，H.264+AAC，带中文 AI 配音解说、底部字幕、顶部滚动弹幕；注：视频已移到根目录 `movie/` 文件夹；**视频中演示的三个项目实例已按用户要求全部删除，仅作历史功能演示存档**）
  - 内容大纲：开场介绍 → 项目一（平面俯视图、装配演示、3D 环绕、走线巡检、DRC 逐项核对）→ 项目二同视角展开 → 项目三同视角展开（重点指出 6 颗灯实际 2 颗、4 层实际走 2 层线两处偏差）→ 总结三个项目为什么不能直接投板、要怎么补线。
- **本地视频 2**：`movie/HardwareEngineer_功能介绍_能做什么.mp4`（11.01 MB，4 分 02 秒，同样 1280×720 带解说字幕弹幕，同样在根目录 `movie/` 下）
  - 内容大纲：项目一句话定位 → 8 大核心能力逐一卡片讲解（729 万分片元件库、Hub 三种交互模式、手写电路仿真动态波形、3D 板子与制造文件、诚实 DRC、嘉立创实时价格与不下单红线、15 条硬件百科、多工具底盘）→ 「能做与不能做」边界收尾。
- **示例文件夹内短视频**：已随 `example-projects/` 全部删除。

### 14.2 重新生成这些视频 / 小文件的脚本（都在 `hardware-agent-console/scripts/`）

| 脚本 | 干什么 | 运行方式（在 `hardware-agent-console` 目录下） |
| --- | --- | --- |
| `scripts/build_showcase_video.py` | 重新生成三项目弹幕解说视频（调真实场景渲染 + edge-tts 配音） | `../.venv/Scripts/python.exe scripts/build_showcase_video.py` |
| `scripts/build_intro_video.py` | 重新生成功能介绍视频 | `../.venv/Scripts/python.exe scripts/build_intro_video.py` |
| `scripts/export_small_files.py` | 从 `catalog_staging.sqlite3` 重新导出 146 个 xz-TSV 小文件（带总大小 <100MB 断言校验；需先用下面脚本重建 staging） | `../.venv/Scripts/python.exe scripts/export_small_files.py` |
| `scripts/rebuild_staging_from_small_files.py` | 离线从 `lcsc-parts-7m/` 的 146 个小文件重建 `catalog_staging.sqlite3`（不用联网） | `.venv/Scripts/python.exe hardware-agent-console/scripts/rebuild_staging_from_small_files.py`（在仓库根目录运行） |
| `scripts/prepare_catalog_release.py` | 用硬链接生成 `release-assets/` 里的 14 个 `.lcs`、精简库、manifest、可选 zip，并计算 SHA-256 生成 `catalog-release-index.json`（同步更新代码内置索引） | `.venv/Scripts/python.exe hardware-agent-console/scripts/prepare_catalog_release.py`（仓库根目录运行） |
| `scripts/upload_catalog_release.py` | 调用 GitHub CLI（`gh`）创建 `catalog-v1` Release 并 `--clobber` 上传全部核心附件 + 精简封装库（加 `--include-small-files` 再传 zip） | `.venv/Scripts/python.exe hardware-agent-console/scripts/upload_catalog_release.py`（仓库根目录运行，需先 `gh auth login`） |
| `scripts/download_catalog.py` | 独立硬件库下载器（不需要启动 uvicorn），支持 `--url`、`--mode core/studio/all`、`--include-studio` | `.venv/Scripts/python.exe hardware-agent-console/scripts/download_catalog.py --url <地址> --include-studio`（仓库根目录运行） |

> 跑视频脚本前确认 `.venv` 里装了 `edge-tts`，并且系统里有 `ffmpeg`（如果 PATH 里没找到脚本会自动找内置路径）；TTS 配音需要联网。

---

## 十五、AI 实验室：整板实验仿真 3D、嘉立创原生 CLI、进化+RL 探索、跨阶段回滚与多智能体闭环

这一章介绍本轮新增加的整套 **AI 实验室（AI Lab）** 能力。它不是单一算法补丁，而是把「需求与规格 → 布局布线设计空间探索 → 整板电路实验仿真与 3D → RTL/HDL 生成与验证 → 时序与外设初始化专家技能 → 硬件在环 HIL → 嘉立创原生工程创建与官方出图」组织成一个 **可执行、可回滚、可持续运行** 的端到端工程工作流。

> 两个一句话入口：
> - 浏览器直接打开 <http://127.0.0.1:8010/lab>（或从 Hub 首页顶部点 **「AI 实验室」** 标签）。
> - 也可以在 <http://127.0.0.1:8010/wb> 的 Agent 对话框里直接让 Agent 生成板子或问 3D，**3D 预览图会直接出现在 Agent 回复气泡里**。

### 15.1 功能全景与「门禁 vs 纯本地工具」边界

新增的代码全部位于后端 `app/workbench/` 和 `app/studio/`、前端 `src/routes/lab/`，不破坏原有 `/studio`、`/wb`、`/workflows` 功能。

| 功能模块 | 入口标签页 / 接口前缀 | 是否需要 API Key 才能运行 | 原因 |
| --- | --- | --- | --- |
| Workbench 对话 Agent（`/api/wb/agent/message`、`/api/wb/agent/stream`） | `/wb` Agent 页 | **必须配置 API Key** | 属于 AI Agent；未配 Key 时后端直接返回 HTTP 403，前端弹出配置卡片 |
| 分层多智能体协作（`/api/lab/multi-agent/*`） | AI 实验室「多智能体协作 DAG」 | **必须配置 API Key** | 多 Agent 协作依赖模型推理，严格遵守「没有 API 不能使用 Agent」 |
| LLM 生成 HDL/RTL（`/api/lab/rtl/generate` 且 `use_llm=true`） | AI 实验室「HDL/MAGE」 | **必须配置 API Key** | 调用 LLM 生成 Verilog |
| 整板 14 项电路实验仿真、本地 3D 渲染、实验报告图 | 「整板实验仿真 + 3D / 嘉立创」`/api/lab/simulate` | 对已有 `project_id` 不需要 Key（纯本地数值求解）；传 `prompt` 新建板子**必须配置 Key** | 使用内置 NumPy MNA 电路引擎和 Z-Buffer 光栅化；提示词建板属于「创建电路板」统一门禁 |
| 嘉立创官方 CLI 建 `.eprj3` 工程、官方校验、官方 2D/3D 出图 | 「嘉立创官方出图」`/api/lab/jlc/*` | 对已有 `project_id` 不需要 Key（需本机已安装嘉立创EDA专业版）；传 `prompt` 新建板子**必须配置 Key** | 调用官方 `lceda-pro` 软件自身的命令行与编辑器引擎；提示词建板走统一门禁 |
| 进化算法 + 强化学习探索（`/api/lab/explore`）、因果回滚 DAG（`/api/lab/orchestrate`） | 「进化+RL 探索与因果回滚」 | 对已有 `project_id` 不需要 Key（纯算法求解器）；传 `prompt` 新建板子**必须配置 Key** | 独立运行的工程优化算法；多智能体模式里被对应 Agent 调用时走 Agent 门禁 |
| 纯本地 RTL 仿真验证（对给定 Verilog 跑测试向量）与本地模板生成 | `/api/lab/rtl/verify`、`use_llm=false` | 不需要 Key | 纯软件 RTL 仿真器，不调用 LLM |
| 时序约束与外设初始化专家技能、HIL 测试套件、GitHub 仓库拉取检查 | `/api/lab/skills/*`、`/api/lab/hil/*`、`/api/lab/frameworks/*` | 不需要 Key（外部仓库执行仍需 `allow_execute=true`） | 结构化规则计算与测试流程引擎 |

---

### 15.2 强制 API Key 门禁与独立 Key 配置（`agent_config.py`）

#### 1. 门禁行为（可实测验证）

只要系统里没有任何可用的模型 API Key（厂商配置 `providers.json`、环境变量、共享自定义 Key、任一 Agent 独立 Key 都没有），以下请求会被后端直接拒绝：

```json
HTTP/1.1 403 Forbidden
{
  "detail": {
    "code": "api_key_required",
    "message": "Agent 需要模型 API 才能工作：当前尚未配置任何 API Key，请先在「API 配置」或「模型厂商」里填入你的 API Key……",
    "hint": "打开「AI 实验室 → API 与多智能体」配置 Key……纯本地的电路仿真与工程导出工具不依赖 API Key。",
    "gate": {"configured": false, "sources": [], "key_masked": "", "message": "..."}
  }
}
```

- 后端判断位置在 `app/workbench/api.py` 的 `wb_agent_message` / `wb_agent_stream`（在进入 SSE `StreamingResponse` 之前就检查，确保前端能收到标准 JSON 403 而不是一段失败流）和 `app/workbench/lab_api.py` 的 `_require_gate()`。
- **建板门禁（2026-12-24 新增，覆盖全部创建电路板入口）**：`studio_server.py` 的 `_require_board_creation_key()` 保护 `POST /api/studio/projects`、`POST /api/studio/projects/{id}/reroute`、`POST /api/studio/projects/{id}/pins`；`flow.py` 的 `create_flow` / `advance_flow` / `run_pipeline` 与 `tools.py` 的 `pcb` 分组工具（`is_board_creation_tool`）在 API、Agent、MCP、CLI 内部调用时都统一检查；`lab_api.py` 在 `_resolve_input_board(prompt=...)` 处理提示词新建板时同样检查。未配置 Key 一律返回 403 `{"code":"api_key_required", ...}`，CLI `flow` 退出码 3。`/api/studio/health` 与 `/api/wb/overview` 新增 `board_creation: {requires_api_key, api_key_configured, message}` 供前端显示锁定横幅。
- 前端 `/wb` 的 Agent 页面收到 403 后会展示「未配置模型 API Key」卡片：可以直接选厂商、粘贴 Key、一键保存并解锁；AI 实验室顶部也有常驻的「门禁横幅」，未配 Key 时多智能体启动按钮呈锁定状态。
- **安全存储**：所有自定义 Agent Key 保存在 `backend/data/workbench/agent_api_config.json`（可用环境变量 `WB_DATA_DIR` 重定向数据目录）。该文件已经加入根目录与 `hardware-agent-console/.gitignore` 的忽略规则（`**/agent_api_config.json`），**绝不会被 Git 提交到 GitHub**。API 查询配置时只返回脱敏后的 `key_masked`（如 `sk-1…abcd`）和 `has_key` 布尔值，永不回传明文。

#### 2. 共用 Key 或每个 Agent 独立 Key（优先级规则）

用户可以选择两种模式自由混用（在「API Key 配置（共用/独立）」标签页里勾选「共用共享 Key」或取消勾选）：

- **共用模式**（默认，`use_shared=true`）：
  - `api_key` 优先级：`shared.api_key`（共享自定义 Key） > 厂商 `provider` 中已保存或环境变量里的 Key。
  - `provider` 取值：`shared.provider` > 系统默认厂商（`providers.json` 的 default）。
- **独立模式**（某 Agent 取消勾选 `use_shared`）：
  - `api_key` 优先级：该 Agent 自己的 `api_key` > `shared.api_key` 兜底 > 其 `provider` 已保存/环境变量 Key。
  - `provider` / `model` / `base_url`：该 Agent 单独填写的值 > 共享配置 > 厂商默认值。

配置数据结构示例（REST：`PUT /api/lab/agents/config`）：

```json
{
  "shared": {"provider": "deepseek", "api_key": "sk-shared-xxxxx", "model": "deepseek-chat"},
  "agents": {
    "rtl_generator": {"use_shared": false, "provider": "deepseek", "api_key": "sk-rtl-only-yyyyy", "model": "deepseek-reasoner"},
    "architect": {"use_shared": false, "provider": "openai", "api_key": "sk-arch-zzzzz", "model": "gpt-4o"}
  }
}
```

每次解析后 Agent 都会带一个 `key_source` 标签返回给前端，让你一眼看清每个 Agent 用的是哪个 Key 渠道，而看不到明文：

| `key_source` 取值 | 含义 |
| --- | --- |
| `shared_custom` | 该 Agent 勾选了共用，并且用的是「共享自定义 API Key」 |
| `agent_custom` | 该 Agent 在独立模式下使用了自己专属的 API Key |
| `shared_custom_fallback` | 独立模式但未填个人 Key，回退使用了共享自定义 Key |
| `provider:<pid>` | 使用厂商 `pid` 在「模型厂商」页面保存的 Key 或环境变量 Key |

此外还可以点击每个 Agent 后面的「测试此 Agent 的 Key 连通性」（`POST /api/lab/agents/test-key`）发一条极小测试消息验证模型、Key、Base URL 是否真实可用。

---

### 15.3 11 个专职 Agent 角色与多智能体分工

系统预定义了 11 个角色（`agent_config.AGENT_ROLES`），每个角色都能单独配置 Key，并在多智能体运行结果里独立显示自己的模型、Key 来源、tokens 消耗、耗时与产物文件。

| 角色 ID | 中文职责 | 实际调用的后端引擎（全部真实执行） |
| --- | --- | --- |
| `architect` | 高层架构与预算规划 Agent | 调用 LLM 输出任务 DAG 与 token/时间预算；失败时降级为确定性 DAG 并如实记录原因 |
| `placement_explorer` | 布局探索 Agent（进化+强化学习） | `explorer.explore_design_space`：EA 交叉/精英保留 + UCB1 变异算子选择 + 真实布线抽样验证 |
| `routing_optimizer` | 布线优化 Agent | 接收探索后的布局运行 Studio A* 自动布线（多轮/拆线重布）+ DRC，渲染优化后 3D PNG |
| `pcb_sim_engineer` | 整板电路实验仿真 Agent | `board_sim.run_board_experiments` 跑 14 项实验，生成整板 3D 预览图与实验报告图 |
| `rtl_generator` | HDL/RTL 代码生成 Agent | 按 MAGE 风格提示词生成 Verilog + Python 参考模型；LLM 失败时明确标注回退到确定性模板 |
| `rtl_verifier` | RTL 测试与验证 Agent | 在自研 Verilog 仿真器上跑 300 组随机/边界/中途复位向量对比参考模型；失败带证据调用 LLM 修复并重验 |
| `timing_expert` | 时序约束专家技能 Agent | `expert_skills.timing_constraints` 计算 Setup 预算、飞行时间、I2C 上升时间、UART 波特率误差并输出 SDC |
| `periph_expert` | 外设初始化专家技能 Agent | `expert_skills.peripheral_init` 从网表提取外设与 MCU 焊盘号，生成 STM32 HAL 或 AVR C 代码与引脚表 |
| `hil_engineer` | 硬件在环（HIL）验证 Agent | 运行正常工况 HIL 套件 + 指定故障注入 HIL 套件，检验故障能否被测试捕获，输出模拟/物理标识 |
| `jlc_bridge_agent` | 嘉立创 CLI 工程与 3D 出图 Agent | 生成原生 `.eprj3` 工程并跑官方 `format validate`；用户勾选 `run_jlc` 时再跑官方无头 GUI 出 2D/3D/光追图 |
| `debugger` | 修复与重构 Agent | 收集布线未布通、实验 FAIL、RTL 失配、时序超限、pinmux 未决项等真实证据，调用 LLM 给出优先级修复方案 |

---

### 15.4 整板电路实验仿真套件与 3D 预览（`board_sim.py`）

打开一块已经做好的板子（Studio 保存的工程或 Workbench 工程，下拉列表来自 `studio:` / `wb:` 两类工程；初始没有任何实例），点击「运行整板全部电路实验 + 生成 3D 预览」，约 0.5 秒完成全部求解，外加约 3 秒本地 3D 渲染。也可以在输入框直接写新板需求让系统现场建板再仿真，但**这条提示词建板路径必须先配置 API Key**，否则返回 403 `api_key_required`。

所有实验的电容、电阻、上拉电阻、负载网络、走线长度都尽量从**当前板的 BOM 和真实 `routing.traces`** 中提取（`extract_board_model` 先扫描网表建立引脚-网络映射、电源轨挂载电容、SDA/SCL 上拉电阻等），无法从 BOM 得知的等效寄生参数在每条结果的 `assumptions` 数组里逐条写明，绝不隐瞒假设。

| 实验 ID | 名称 | 求解方法 | PASS / WARN / FAIL 判据 |
| --- | --- | --- | --- |
| `power_rail_dc` | 3.3V 电源轨直流工作点 | 真实上拉/下拉电阻并联负载 + LDO 等效输出电阻的 OP 求解 | 电压落在允许窗口内 |
| `ldo_load_step` | 负载阶跃瞬态（60→320mA） | 瞬态 `tran` 分析（`tstep` 微秒级防混叠）驱动电流脉冲经过板上真实去耦电容组 | 电压跌落 `dip_mv` 在容差内 |
| `pdn_ac_impedance` | PDN 电源分配网络交流阻抗谱 | 10kHz–100MHz 对数 AC 扫频，每颗去耦电容带真实 ESR 建模 | 峰值阻抗 vs 目标阻抗 mΩ 对比 |
| `power_sequencing` | 5V / 3.3V 上电时序包络 | 1.5ms 热插拔斜率 + RC 软启动瞬态响应 | 单调上升、过冲与 90% 建立时间 |
| `power_ripple_fft` | 开关纹波与 π 滤波 / THD | 100kHz SIN 激励 + LC 网络瞬态 + `sim.fourier_from_tran` 傅里叶分解 | 纹波峰峰值 mV 与 THD % |
| `i2c_pullup_edge` | I2C 上拉边沿速率 | 从 SDA 网络找上拉电阻 R，总线电容估算，`tr = 1.203·R·C` | 对比 I2C FM 300ns / SM 1000ns |
| `mc_tolerance` | 阻容 5% 容差蒙特卡洛 | `sim.monte_carlo` 80 次随机抽样统计分布 | 关键指标良率与极值 |
| `trace_delay_skew` | 走线传播延迟与差分偏斜 | 从真实走线长度乘 FR4 传播常数 5.905 ps/mm | USB_DP/DM、SDA/SCL 等配对网络 skew |
| `led_drive` | LED 驱动电流与限流电阻 | 从 LED 网络查串联电阻，按正向压降模型算电流与 mW | 电流是否在设计安全区间 |
| `usb_cc_detect` | USB-C CC 上拉/下拉检测 | 板上 5.1kΩ Rd 与 Source Rp 分压窗口计算 | 电压是否落入 Sink 识别窗口 |
| `xtal_load_cap` | 晶振负载电容匹配 | 提取振荡电路 pF 级电容 + 4pF 杂散估算等效 CL | 与目标负载电容偏差 |
| `decoupling_coverage` | IC 去耦覆盖率 | 统计电源网络上去耦电容数量、100nF 高频电容与 bulk 电容配比 | 去耦比例是否达标 |
| `trace_thermal_drop` | 走线温升与压降（IPC-2221） | 外部走线经验公式 `I = 0.048·ΔT^0.44·A^0.725` 反推电流与压降 | 温升/压降是否越限 |
| `erc_and_drc` | 网表 DRC 与连通性严格审查 | 调用 `app.studio.drc.run_drc` 与可制造性报告 | **只有未布线连接数=0 且几何 DRC 违规=0 才判干净** |

每张实验卡片都会画出交互式 SVG 波形曲线（`waveform.series`），并可以展开查看建模假设和送入仿真器的 SPICE 网表；同时页面顶部显示：

- **本地 Z-Buffer 3D 预览图**（1280×960，2 倍超采样抗锯齿，真实的元件体、金色焊盘、顶层/底层走线、丝印框；约 2.8 秒生成）；
- **14 项实验报告汇总 PNG**（1400px 宽卡片式仪表盘）；
- 若勾选了嘉立创官方 CLI，还会自动追加**官方 2D 画布图、官方 3D 预览图、官方光追图**。

---

### 15.5 嘉立创原生 `.eprj3` 工程与官方 CLI 自动建项出图（`jlc_native.py`）

用户本机安装的是 **嘉立创EDA专业版（JLCEDA Pro）v4.1.123**，自带官方命令行工具 `lceda-pro`（官方 CLI 文档随软件附带在 `docs/cli-for-ai.md`、`easyeda-cli.md`）。本模块直接调用这个官方 CLI，**不是模拟点击，也不是伪造截图**。

完整流水线（`create_and_render`）：

1. **原生工程落盘** `build_eprj3`：在运行目录下创建原生文件夹工程 `<ProjectName>/<ProjectName>.eprj3`（元数据 JSON，format=folder，profile 声明 Board1/PCB1）和 `pcb/PCB1.epcb2`（官方 `.epcb2` 日志记录流：`{"type":T,"ticket":n,"id":id}||{...}|` 格式，LF 换行、UTF-8 无 BOM）：
   - 坐标单位：嘉立创为 **mil**，系统内为 **mm**，换算 `mil = mm / 0.0254`，纵轴翻转 `Y_mil = (H_mm - y_mm) * MIL`（+Y 向上），使 JLC 里的板子方向与 Studio 一致。
   - 写入完整字段的 `CANVAS`、`LAYER`（顶层 1、底层 2、丝印 3、阻焊 5/6、板框 11、多层 12、装配 13）、`ACTIVE_LAYER`、`D3_ATTRIBUTE`（板色 `boardColor`）、`NET`、`BOARD_OUTLINE` 多边形 `POLY`、顶层独立 `PAD`（带 `netName`）、`LINE` 铜走线（TOP/BOTTOM 层真实网络名和线宽）、`VIA`（`ruleName: "default"`）和丝印外框；另输出 `RefLocator.csv` 方便对照位号。
2. **官方格式校验硬门槛**：调用 `lceda-pro format validate --file <PCB1.epcb2>`。在 41 元件、172 焊盘、1000+ 走线段、80 过孔的真实测试板上，官方校验结果为 **0 error / 0 warning**。若 `error > 0`，流程立即中止并报告校验问题，绝不带着非法格式强行宣称成功。
3. **官方 CLI 打开工程**：`lceda-pro open --path <.eprj3 路径> --headless true` 返回 `sessionId`（HALF_OFFLINE 模式支持本地离线工程）。也支持 `--headless false` 打开用户可见窗口。
4. **编辑器内脚本出图**：通过 `lceda-pro invoke --session <sid> --code-file <render.js> --args '{"wantRay":true,"want3d":true}'` 执行官方 API 序列：
   - 轮询 `eda.dmt_Board.getAllBoardsInfo()` 直到工程树异步加载完成（最多 20 秒）；
   - `openDocument(b.pcb.uuid)` 并 `waitForDocumentReady`，调用 `eda.pcb_Document.zoomToBoardOutline()` 缩放视图以完整容纳板框（解决 2D 截图裁切不全问题）后截取 **官方 2D PCB 图 `jlc_pcb_2d.png`**；
   - `openPcb3DPreview(tabId)` 并等待 3D 预览就绪后截取 **官方 3D 预览图 `jlc_3d_preview.png`**；
   - `eda.pcb_RayTracerEngine.init()` + `exportImage()` 导出 **官方光追 3D 图 `jlc_3d_raytrace.png`**。
5. **会话必关闭**：`finally` 块里必定调用 `lceda-pro session close --session <sid> --destroy true` 清理无头后台进程；只有「在桌面为用户保留窗口」模式才传 `--destroy false` 让软件窗口继续留给用户操作。

三个相关接口：

- `POST /api/lab/jlc/build`（`wait=false` 后台任务，返回 `job_id` 轮询 `/api/lab/jobs/{job_id}`；`wait=true` 同步等待结果）
- `POST /api/lab/jlc/open-gui`（打开可见的嘉立创窗口并切到 3D 预览标签，窗口保持打开）
- `POST /api/lab/simulate` 传 `open_jlc=true`（先同步出 14 项实验和本地 3D，同时后台跑官方 JLC 渲染，完成后网页自动追加官方图）

---

### 15.6 在 Agent 里面直接查看 3D

满足用户「也可以在 Agent 里面查看 3D」的需求：

- 在 `/wb` 的 Agent 对话框里：
  1. 输入生成电路板的指令（如「帮我做一个 60×45mm STM32 最小系统板」），Agent 完成建板流程后自动生成 3D 预览图；
  2. 或者直接问包含 `3D` / `三维` / `预览图` 的问题，Agent 会找到最近的一块板子渲染 3D 预览图。
- 渲染后的图片保存在 `data/lab_runs/agent_<工程ID>/board_3d_preview.png`，以可服务 URL（`/api/lab/artifacts/agent_<id>/board_3d_preview.png`）挂载到 `assistant_msg.images` 和 `turn.images` 上。
- 前端 `AgentScreen.tsx` 在消息气泡里直接渲染这组图片（带边框标题栏，点击放大到新标签页）。因为图片列表随会话持久化保存在 `session.messages` 里，刷新页面或重新打开该会话后图片依然在。

---

### 15.7 设计空间探索（进化算法 + 强化学习）与跨阶段因果回滚（`explorer.py`）

#### 1. 进化算法 (EA) + UCB1 强化学习 (RL) 混合探索

不是单纯把组件乱摆一通，而是有明确基因编码、适应度函数、精英保留与强化学习算子选择的学习型搜索：

- **基因向量（6 维实数，带上下界约束）**：
  `spread_x`（X 间距拉伸系数 0.80~1.35）、`spread_y`（Y 间距拉伸系数）、`board_scale`（板框缩放 0.90~1.30）、`rot_prob`（非 MCU 无源器件旋转概率）、`jitter_mm`（局部高斯抖动幅度 mm）、`swap_tendency`（同角色功能簇坐标交换倾向）。每次解码后用确定性的几何变换重算所有 `pads_world` / `courtyard_world` / `body_world`。
- **适应度函数（越小越好）**：
  `HPWL（半周长线长）×0.45 + 庭院重叠面积×90 + 重叠对数×40 + 平均热点密度比×80`；若该候选做了真实布线评估，再加上 `未布通连接数×1200 + 真实走线总长×0.6 + 过孔数×2.5`。
  评估模式：
  - `hybrid`（默认，实用快速）：全部候选算解析布局适应度，每代前 `route_top_k` 名精英额外跑 **真实 1-pass A* 布线**拿真实未布通/过孔/线长，最后对总冠军再跑一次 balanced 多轮重启布线。前端页面上展示的 `unrouted` 永远来自真实布线器，不把估算值冒充布线结果。
  - `route`：每个候选都跑真实布线（耗时较长，适合后台任务）。
  - `placement`：只算解析布局指标（毫秒级收敛曲线演示）。
- **进化算子**：精英保留（每代前两名原样进入下一代，确保 best-so-far 单调不退化）+ 均匀交叉 + 算子变异。
- **强化学习部分（UCB1 多臂老虎机自适应算子选择）**：维护 6 个变异算子臂（`gaussian_jitter` 局部微扰、`spread_pull` 间距拉伸、`compact` 紧凑收缩、`rotate_passives` 旋转扰动、`board_expand` 板框调整、`swap_clusters` 功能簇交换）的调用次数 `N_i` 和累计奖励 `R_i`。UCB 公式为 `R_i/N_i + c·sqrt(ln(T)/N_i)`（先保证未尝试过的臂优先各试一次），奖励由该变异子代相对当前精英适应度的改进归一化后给出，且重叠清零有小额正奖励。后期变异强度退火减半（从 1.25 降到 0.75）实现前期广探索、后期细收敛。
- 返回 `history`（每代最优/均值适应度、最优布局指标、各算子使用次数与奖励）、`rl_operators_final` 统计，前端画出收敛折线图和 RL 算子奖励表，并渲染冠军方案 3D 图。

#### 2. 跨阶段编排与因果回滚（不盲目重试）

任务流被建模为有向无环图（DAG）：

```text
spec（需求与板框约束）→ design（原理图/网表/封装）→ placement（元件布局决策）
     → routing（自动布线执行）→ drc（DRC 与规则验证）→ report（归因报告）
```

- **磁盘检查点**：每个节点执行后都把深拷贝快照写入 `<run_dir>/checkpoints/<序号>_<节点名>.json`，清单写入 `dag_manifest.json`，最终板写入 `final_board.json`。回滚时是从磁盘真实读回指定检查点（`_read_checkpoint`），不是复用内存里的当前状态假装回滚。
- **失败归因器 `diagnose_failure`**：当布线未布通数超过容忍阈值时，检查以下真实证据：
  - 未布线网络端点在 8mm 邻域内平均聚集的元件数；
  - 布局庭院重叠对数与重叠面积 `mm²`；
  - 互连热点局部密度比 `mean_hotspot_ratio`；
  - 封装庭院面积占板面积比例 `board_density`（>52% 说明板框本身太小，归 `spec` 节点）；
  - 布线器已尝试的 pass/重启次数与失败 pass 数（若布线器多轮重启都失败而布局热点/重叠异常，说明盲目继续重试布线解决不了上游布局拥塞）。
  诊断结果明确给出 `root_cause_node` 和 `rollback_to_node`（通常是 `placement`，板框面积不足时是 `spec`，布局无异常只是布线预算不够时是 `routing`），并附 `blind_retry: false`。
- **上游修复后只重跑下游**：
  - 回滚到 `placement`：在该检查点上执行**力导向布局合法化**（2~6 脚局部信号网络施加弹簧吸引力，排除 GND/大电源网防止全板向中心坍缩；元件庭院矩形之间施加排斥力消除重叠；MCU/连接器软锚定保持功能位置，共 200 轮迭代），然后重新执行 `routing` 和 `drc`。
  - 回滚到 `spec`：扩大板框 W/H（如 +15% 线性）并同步重算下游 placement、routing、drc。
  - 回滚到 `routing`：布局检查点保持不变，升级布线策略为 `balanced` 并开启多轮拆线重布后重跑布线/DRC。
- **保留最优检查点**：控制器记录每次 attempt 的 `unrouted`、重叠对数等，**最终返回整个过程中指标最好的那次检查点对应的设计与布线结果**（`best_checkpoint_kept: true`），而不是盲目把最后一次可能变差的尝试交出去；连续 2 次无改进会自动停止（`stop_reason: "plateau_keep_best_checkpoint"`）。

实测（ATmega328P 示例板注入 0.55× 板心压缩布局故障）：

- 故障初始布局：庭院重叠 91 对，真实布线未布通 **14** 条；
- 控制器识别根因在 `placement`，回滚到 placement 检查点并力导向修复，多次迭代尝试后保留的最优结果未布通降到 **7** 条、重叠降到 3 对（`placement_rollback_count` = 3，`blind_retry=false`），全过程约 11 秒。

---

### 15.8 分层规划与动态任务 DAG：多智能体端到端闭环（`multi_agent.py`）

这是用户要求的「系统性工程范式」核心：高层 Agent 做架构决策与预算分配，低层专职 Agent 在给定约束和预算下并行搜索/执行各自实现。

1. **高层规划 `plan_dag`**：
   - `planner_mode="auto"`（默认）：调用 `architect` 角色的 LLM，把 `ROLE_CAPABILITIES`（11 个角色的职责说明）交给它，要求返回 JSON 格式的 `architecture_decision`、`budget_allocation` 和 `tasks` 数组（含 `id`、`role`、`deps`、`budget_tokens`）。
   - 程序对 LLM 输出的 DAG 做严格校验：角色必须在 11 个合法角色内、id 不重复、依赖不引用自身或未知 id、拓扑无环（`_topological_layers` Kahn 拓扑分层检测）；如果同时有 `rtl_generator` 和 `rtl_verifier` 但漏了依赖，自动补上 `rtl_verifier → rtl_generator` 依赖，保证跨阶段顺序。
   - 若 LLM 调用失败或返回非法 DAG，不崩溃也不伪造「LLM 规划成功」，而是使用内置的 10 节点端到端任务图，并记录 `planner_source: "deterministic_fallback"` 和具体 `planner_error` 文本（前端会显示黄色提示）。
2. **并行 DAG 执行器**：
   - 按 Kahn 分层拓扑一层层调度：同一层里的无相互依赖任务用 `ThreadPoolExecutor` 并行跑（默认 `max_workers=4`），当前层全部结束（或完成、或报错）再进入下一层。单个子任务报错不会让整个进程崩溃，而是记录 `status="error"` 与真实异常文本，下游如 `debugger` 依然能拿到失败证据进行归因。
   - 用户可通过 `options.enabled_roles` 只勾选部分角色参与，系统自动重写剩余任务的依赖闭包并保持 DAG 无环。
3. **预算与计费统计**：
   - 每个 Agent 卡片实时显示自己的 `tokens_used / budget_tokens`、是否超预算 `budget_exceeded`、模型名、`key_source`（紫色标签代表独立 Key `agent_custom`，绿色代表共享 Key `shared_custom`）以及耗时。
   - 总 token 数把所有子 Agent 的 LLM `usage.total_tokens` 和规划器 tokens 相加，不凭空编造 token 数（纯本地算法角色 tokens 为 0 是真实情况）。
4. **跨层协同与系统级报告（`cross_layer_report`）**：运行末尾汇总整条链的证据，明确输出：
   - `pcb_strict_clean`（只有未布通=0 且 DRC 无违规才为 true）、整板实验 PASS/WARN/FAIL 汇总；
   - `rtl_verified_in_simulation`（RTL 在 Python 仿真器里通过随机向量比对才算 true）；
   - 时序检查汇总、`periph_unresolved_pinmux_count`（未决引脚映射项数）；
   - `hil_mode`（`simulated` 或 `physical`）、模拟 HIL 是否全过、故障注入是否成功被检出，以及关键标志 **`physical_hil_verified`（只要 `physical_connected` 不是 true，永远是 false）**；
   - `jlc_native_project_built` 和 `jlc_format_validated`（嘉立创官方 `format validate` 是否通过）；
   - `key_source_distribution`（本次运行里有多少角色用了 `agent_custom`、多少用了 `shared_custom`，直观展示独立 Key 与共享 Key 混用协作）；
   - `unresolved_risks`（未解决风险清单）和 `boundary_statement`（边界声明）。
5. **持久化与实时控制**：
   - 后台异步运行接口返回 `run_id` 后，前端每 1.5 秒轮询 `GET /api/lab/multi-agent/runs/{run_id}`，实时刷新任务状态、事件流和已产出的产物（3D 缩略图、Verilog 源码、C 代码、报告 JSON）。
   - `POST /api/lab/multi-agent/runs/{run_id}/cancel` 设置线程安全的 `threading.Event` 取消标志：后续尚未启动的 DAG 层直接标记 `cancelled` 不再启动（正在执行中的单次工具调用跑完当前步后退出）。
   - 每次运行结束后完整公开记录落盘到 `backend/data/workbench/multi_agent_runs/<run_id>.json`，产物（Verilog、C 文件、SDC、3D 图、JSON 报告）统一保存在 `backend/data/lab_runs/ma_<run_id>/`，全部可以通过网页产物链接下载查看。

---

### 15.9 HDL 生成验证与 GitHub「Margo」（实为 MAGE）框架对接（`verilog_sim.py`、`hdl_mage.py`）

#### 1. 关于用户提到的「Margo 框架」的事实核查

在 GitHub 上检索不到任何叫 Margo 的自然语言转 HDL 框架；通过 GitHub 官方搜索 API 核实，对应的开源项目应该是 **`stable-lab/MAGE`**（全称 *MAGE: A Multi-Agent Engine for Automated RTL Code Generation*，多智能体自动 RTL 代码生成引擎，仓库地址 <https://github.com/stable-lab/MAGE>，默认主分支 `main`）。

所以本系统提供**双轨支持**：

- **内置的 MAGE 风格多智能体 HDL 工作流**（开箱即用，不依赖外部仓库环境）；
- **外部 GitHub 框架适配器**（内置 `MAGE` 预设 URL `https://github.com/stable-lab/MAGE.git`，也可以填任意公开 GitHub 仓库 URL）。

#### 2. 自研可执行 Verilog 仿真器（`verilog_sim.py`）

为了不依赖用户电脑是否装了 `iverilog` / `verilator`（本机当前未安装这两个外部工具），我们写了一个纯 Python 的词法 + 语法分析 + 事件驱动仿真器：

- 如果以后安装了 `iverilog` 和 `vvp`，`verilog_sim.external_tools()` 和 `run_iverilog_tb(dut, tb)` 会自动检测并用真实 Icarus Verilog 编译运行用户 Testbench；没安装时接口会如实返回 `available: False`。
- 内置仿真器支持的 Verilog-2001 可综合子集：
  - 模块声明（ANSI 或非 ANSI 端口、`#(parameter W=8)` 参数覆盖、`localparam`、`$clog2`）；
  - 总线位宽 `[MSB:LSB]`、`wire` / `reg` 声明与初始化、`initial` 初始化块；
  - 连续赋值 `assign`、组合逻辑 `always @(*)` / `always @*`（带 delta-cycle 收敛迭代）、时序逻辑 `always @(posedge clk or negedge rst_n)` 等多敏感沿；
  - **阻塞赋值 `=` 与非阻塞赋值 `<=`**：非阻塞赋值先统一计算 RHS 加入 NBA 队列、再在时间步末统一提交（提交时按位片段做读-改-写，支持多个非阻塞赋值写同一寄存器不同位）；
  - `if/else` 链、`case` / `casez`（支持 `?` 通配符掩码匹配）/ `casex`、`endcase`、`default`、`begin/end`、有界 `for` / `while` / `repeat` 循环（带 10000 步防死循环保护）；
  - 字面量 `8'd255`、`16'hFF`、`4'b1010`、`'0`，一元/算术/移位/关系/等值/位逻辑/逻辑/归约运算符与三目 `?:`，位选 `x[i]`、片选 `x[a:b]`、拼接 `{a,b}` 和复制拼接 `{N{expr}}`（支持多比特 LHS 拼接赋值如 `{carry, y} = a + b`）。
- **诚实红线**：遇到不支持的语法结构时解析器会抛出 `VerilogError` 并把本次仿真判为 `ok=False` / `verified=False`，**绝不静默跳过某个 always 块然后谎称验证通过**。2 态仿真中 X/Z 按 0 处理。

#### 3. 黄金参考模型与随机向量验证闭环

验证器 `verify_against_reference(code, ref_source, n_vectors=300, ...)` 做的事情：

1. 解析 DUT 的端口和位宽，生成激励：前 3 拍有效复位，中间插入一次中途复位脉冲，其余为随机值与边界值（0、全 1、不同步长边界）混合的测试向量；纯组合模块直接逐向量比对，时序模块每拍经历 `clk=0` 稳定 → `clk=1` 上升沿触发 → NBA 提交后采样输出。
2. Python 参考模型在沙箱受限 `__builtins__` 中执行（只开放 `abs/min/max/int/len/range/sum` 等纯计算函数，不提供 `open`/`__import__`/`exec` 等危险内建函数），必须提供 `reference_model(state, inputs) -> (new_state, outputs_dict)` 和可选 `initial_state()`。
3. 对每一个向量的每一个输出端口按位宽掩码逐一比对，记录精确到第几个向量、哪个端口、期望值、实际值和输入激励的失配明细（最多列 24 条示例，总数 `mismatch_count` 如实统计）。
4. **严格判定**：只有 `mismatch_count == 0` 且 `total_output_checks > 0` 且仿真器执行成功时，`verified` 和 `passed` 才为 `true`。
5. 同时自动生成标准 Verilog Testbench `tb_xxx.v`（可用下载按钮或 `rtl_verified` 产物拿到，之后拿到装有 Vivado/ModelSim/iverilog 的机器上做第三方仿真）。

内置 5 套经过实测（各 300 向量 0 失配）的黄金模板，也作为 LLM 生成规格的独立交叉参照和回退基线：

| 模板 ID | 默认模块名 | 说明 |
| --- | --- | --- |
| `counter` | `counter8` | 8 位带使能 `en` 和异步复位 `rst_n` 的可编程模数计数器 |
| `pwm` | `pwm8` | 8 位占空比可配置 PWM（输出 `pwm_out` 和实时计数 `cnt`） |
| `alu` | `alu8` | 8 位 ALU（加减含进位/借位、与或异或、移位，默认分支） |
| `shifter` | `shift8` | 8 位串入并出移位寄存器（异步复位、移位使能） |
| `fsm` | `traffic_fsm` | 交通灯有限状态机（红灯/绿灯/黄灯状态译码输出） |

LLM 多智能体路径（`generate_and_verify_rtl(..., use_llm=True)`）：

- `rtl_generator` 生成 JSON（`module_name` / `verilog` / `reference_python`）后，立刻用仿真器跑测试；若失败，把语法错误信息或具体失配端口/输入样例作为新 user message 拼回对话上下文，调用 LLM 修复（最多 `max_repairs` 轮）。
- 若指定了对应的内置模板，还会用独立内置黄金模型交叉核对 LLM 结果（防止 LLM 写出「错 RTL 配错参考模型」的双错自洽）。
- 如果多轮 LLM 修复仍失败而规格匹配内置模板，系统会回退到确定性模板输出 `verified=true`，但明确标注 `rtl_source="builtin_template_fallback_after_llm_failure"` 并把 LLM 最后一版的失配信息保留在 `llm_last_attempt` 供用户查看；若不匹配任何模板则如实返回验证失败，绝不把没验证的代码标记为 verified。

前端「注入一个 RTL 缺陷并测试验证器能否抓出」按钮可以一键演示：例如把计数器步进 `count + 8'd1` 改成 `count + 8'd3`，验证器立刻报出上百处输出不匹配（`verified=false`），证明验证是真跑而不是盖章。

#### 4. 外部 GitHub 框架拉取与执行安全策略

- `POST /api/lab/frameworks/fetch`（`fetch_framework`）：
  - 严格校验 URL 必须是公开 GitHub 仓库（`https://github.com/<owner>/<repo>` 或 `owner/repo`），拒绝任意本地路径或命令注入字符；分支名过滤特殊字符。
  - 优先 `git clone --depth 1 --branch <ref>` 到隔离目录 `backend/data/external_frameworks/<owner>__<repo>/`（该目录已加入 `.gitignore`）；如果 git 协议被网络拦截，自动回退通过 `https://api.github.com/repos/<owner>/<repo>/zipball/<ref>` 下载 zip 并做防 zip-slip 路径校验后解压。本机网络实测 `api.github.com` 可达。
  - 若本地已有同名拉取副本且 `force_refresh=false`，直接返回缓存结果不重复下载；需要刷新时旧目录被移动到带时间戳的 `_prev_` 备份目录而不是暴力删除。
  - 返回仓库结构检查（顶层文件、是否有 `pyproject.toml`/`requirements.txt`/`action.yml`、最多 40 个 `src/**/*.py` 脚本样本、README 里出现的 `python ...` 命令线索）。**拉取阶段绝不执行任何仓库代码，绝不自动运行 `pip install`。**（若外部框架依赖未安装的运行库，后续运行会返回真实的非零退出码和 stderr 供你查看，需要人工自行决定安装哪些依赖。）
- `POST /api/lab/frameworks/run`（`run_framework`）：
  - 只要 `allow_execute` 不是显式的 `true`，一律拒绝执行并返回 `refused: true`（前端默认不勾选复选框）。
  - 显式允许后使用参数列表方式 `subprocess.run`（不用 `shell=True` 防命令拼接注入）在仓库目录下以指定超时（5~300 秒）运行，捕获真实 `stdout`、`stderr`、`exit_code` 和是否超时。
  - 通过对比运行前后全仓库 `.v` / `.sv` 文件的修改时间快照，报告 `new_or_modified_hdl_files`；**只有真的有 Verilog 文件生成或被更新时 `hdl_generated` 才为 `true`**，不会因为命令退出码 0 就虚报生成了 HDL。

---

### 15.10 结构化专家技能：时序约束与外设初始化（`expert_skills.py`）

这两个模块体现了「把硬件特有行为（时序约束、外设初始化）做成结构化专家技能，与通用软件逻辑解耦」的思路。

#### 1. 时序约束专家 `timing_constraints`

输入板的 `design`、`routing` 和 `spec`（可指定 `clock_mhz`；未指定时根据 `spec.mcu` / 器件型号推断：ATmega328 16MHz、STM32F4 168MHz、其他默认 72MHz）：

- **时钟与 Setup 预算**：`T_clk = 1000 / clock_mhz (ns)`，可用组合延迟预算 `t_pd_budget = T_clk - (t_co=2.2ns + t_su=1.5ns + jitter=0.15ns)`（模型参数明示）；从 `routing.traces` 累加得到真实网络走线长度（mm），按 FR4 微带典型传播常数 `5.905 ps/mm` 算出时钟网络飞行时间与最长互连延迟，给出裕量余量 `ns`。
- **I2C 时序**：从 SDA/SCL 走线总长估算走线电容（1.4 pF/cm 模型），从 BOM 中挂在 SDA 网络上的电阻元件（如 `R7 = 4.7K`，标明来源是 BOM 还是 4.7kΩ 默认假设）代入 `t_r = 1.203·R·C`，分别与 I2C Fast-Mode 300ns 和 Standard-Mode 1000ns 限值比较（不达标时给出「Standard 达标但 FM 偏慢，建议减小上拉电阻」等具体提示）。
- **UART 波特率表**：按 MCU 外设时钟（AVR 16MHz 带 U2X 倍频选择、STM32 APB 36MHz 带 BRR）计算 9600~115200 五档波特率的寄存器分频值、实际波特率与误差百分比，判断是否都在 ±2% 容差内。
- **产物**：结构化 `checks` 数组（前端卡片展示 PASS/WARN）、可直接给综合/FPGA 工具使用的 `sdc_text`（`create_clock`、`set_clock_uncertainty`、`set_input_delay`、`set_output_delay` 文本）。页面明确注明这是工程模型估算而非晶圆厂 STA 签核报告。

#### 2. 外设初始化专家 `peripheral_init`

- 从网表 `design.nets` 找到 MCU 元件（`role=="mcu"` 或型号含 STM32/ATMEGA/ESP32）实际连接的引脚，记录 `net.pins[].pad`（焊盘编号）——引脚号来自黄金网表，绝不凭记忆编。
- 按网络名匹配外设类型：`USART/UART`（AVR 额外认 `PD0/PD1`、STM32 认 `PA9/PA10` 等）、`I2C/SDA/SCL`、`SPI/SCK/MOSI/MISO`、`SWD/SWCLK/SWDIO`、`PWM`、`LED`、`KEY/BTN`、`USB`、`CAN`、`ADC`。
- 生成 C 代码（`target="auto"` 自动按 MCU 型号选 AVR 或 STM32）：
  - **AVR（ATmega328P）**：寄存器级代码（`DDRB/DDRC/DDRD` 安全默认、`UBRR0H/UBRR0L` 与 `U2X0` 按真实波特率误差计算、`UCSR0B/UCSR0C` 8N1 配置、`TWSR/TWBR/TWCR` 100kHz I2C 主机配置）。
  - **STM32 HAL**：完整的 `GPIO_InitTypeDef` 配置、`__HAL_RCC_*_CLK_ENABLE()`、`HAL_GPIO_Init`，以及 `huart1.Init`（BaudRate/WordLength/StopBits/Parity）、`hi2c1.Init`（ClockSpeed 100kHz、DutyCycle 等）、`hspi1.Init`（Mode/BaudRatePrescaler/CPOL/CPHA）结构体与 `HAL_UART_Init` / `HAL_I2C_Init` / `HAL_SPI_Init` 错误处理调用，LED 推挽输出和按键上拉输入初始化。
- **绝不瞎猜引脚的安全机制（`unresolved`）**：如果网络名里包含 `PA9`、`PB6` 这类标准命名，GPIO 宏直接解析成 `GPIOA` / `GPIO_PIN_9`；如果网络名只叫 `LED1`、`NET_X3`（只有网表里的数字焊盘号），代码里会生成显式的占位宏 `GPIO_Port_Pad<号>` 并**把该网络写入 `unresolved` 数组**，界面显示黄色警告「烧录前必须对照 datasheet pinmux 人工替换」，绝不用听起来像真的引脚名糊弄用户。

---

### 15.11 软硬件解耦与硬件在环（HIL）验证（`hil.py`）

用户要求「通过引入结构化专家技能处理时序约束、外设初始化等硬件特有行为，并结合真实硬件在环验证弥补纯软件仿真在时序外设交互上的不足，确保代码在物理设备上真正可用」。我们实现了完整的 HAL 抽象与双后端测试架构，同时严格遵守诚实报告原则。

#### 1. HAL 解耦接口

所有测试用例只调用抽象基类 `HardwareBackend` 的 6 组方法：

- `gpio_write(pin, value)` / `gpio_read(pin)`
- `pwm_write(pin, duty)`（返回占空比和滤波后有效电平）
- `uart_roundtrip(payload: bytes) -> (received_bytes, roundtrip_ms)`
- `i2c_write_reg(addr, reg, value) -> bool` / `i2c_read_reg(addr, reg) -> (acked, value)`
- `read_supply_mv()` 与 `close()`

测试套件 `run_hil_suite` 本身完全不知道底下连的是模拟芯片还是真实单片机，保证了软硬件解耦。

#### 2. 后端 A：软件模拟硬件后端 `SimulatedHardwareBackend`（离线随时可用）

模拟 GPIO 输出回环、PWM RC 滤波平均电压（3.3V 基准）、UART 115200 8N1 字节时序开销与回环、I2C 器件寄存器（模拟地址 `0x38` 传感器 ID 寄存器 `0x0F = 0xA0` 以及地址 `0x50` 的通用读写寄存器）、3.3V 电源噪声（±3mV）。支持 6 种故障注入模式：

| 故障参数 `fault` | 注入的物理异常 | 预期 HIL 表现 |
| --- | --- | --- |
| `""`（无） | 正常仿真器件 | 5 项测试全部通过（PASS） |
| `i2c_nack` | I2C 总线无应答 / NACK | I2C 测试失败 → 整体 `verdict="FAULT_DETECTED"` |
| `wrong_device_id` | 传感器 WHO_AM_I 返回错误 ID `0x5A` | I2C 器件身份校验失败 |
| `uart_corrupt` | UART 返回数据中间某字节被翻转 1 bit | UART 完整性测试失败 |
| `stuck_gpio_low` / `stuck_gpio_high` | GPIO 输入卡死固定电平 | GPIO 回读一致性测试失败 |
| `pwm_dead` | PWM 输出级失效无电平输出 | PWM 有效电平检查失败 |
| `supply_droop` | 电源轨跌落 450mV（从 3300mV 掉到 ~2850mV 附近） | 电源窗口测试判定失败 |

**HIL Agent（`hil_engineer`）跑两轮**：第一轮不注入故障确认正常功能基线，第二轮注入选定故障并验证 `fault_detected = (fault_run 失败测试数 > 0)`，从而证明整套测试体系既能验通过、也抓得住硬件故障（不会橡皮图章式全绿）。

#### 3. 后端 B：物理串口后端 `SerialHardwareBackend`（连接真实开发板）

- 先检查当前 Python 虚拟环境是否安装了 `pyserial`（通过 `importlib.util.find_spec("serial")`，本机当前 `.venv` 未安装 pyserial，所以接口会明确提示 `pyserial 未安装`）。安装后在 Windows 下通过 `serial.tools.list_ports.comports()` 枚举真实 COM 口（`/api/lab/overview` 返回当前串口列表）。
- 真实协议是 **ASCII 行协议（115200 8N1，换行 `\n` 结束）**，要求开发板固件回复标准应答：

| 下发命令 | 开发板应回复 | 含义 |
| --- | --- | --- |
| `PING` | `PONG <millis>` | 心跳连通测试 |
| `GPIO <pin> <0或1>` | `OK` | 配置该引脚为输出并写入电平 |
| `READ <pin>` | `VAL <0或1>` | 读取引脚电平 |
| `PWM <pin> <0-255>` | `OK` | 设置 PWM 占空比 |
| `ECHO <hex>` | `ECHO <hex>` | 逐字节回显测试包（用于真实往返延迟测量） |
| `SUPPLY_MV` | `MV <millivolts>` | 电源电压采样（需固件支持） |

- **配套的桥接固件源码已内置**：`hil.HIL_BRIDGE_FIRMWARE`（Arduino / STM32duino 兼容 `.ino` 风格 C 代码），在 HIL 面板点「查看可烧录到真板的 HIL 固件」即可复制全文，也可 `GET /api/lab/hil/firmware` 下载为 `hil_bridge.ino` 烧录。烧录后把 USB 串口线连上电脑，在 HIL 面板选「指定物理串口」并填如 `COM3` 即可运行物理 HIL。（若固件只支持基础 GPIO/PWM/ECHO 而未实现 `I2CR/I2CW` 命令，I2C 项会如实标为失败或固件不支持，不会硬凑 PASS。）
- **诚实降级与标识**：当选择 `auto` 或请求 `serial` 但串口打不开 / 超时 / 未装 pyserial 时，测试会自动回退到 `SimulatedHardwareBackend` 把流程跑完，但返回里一定带：
  - `backend_mode: "simulated"`、`physical_connected: false`
  - `fallback_reason: "物理硬件连接未建立（具体原因），已切换为软件模拟硬件后端……本次结果不是物理硬件在环验证。"`
  - `honesty_note` 明确说明模拟 HIL 验证了测试逻辑与判据但不能替代实物台架验收。

多智能体最终报告里的 `physical_hil_verified` 也只在真正连接物理板并通过时才会是 `true`。

---

### 15.12 新增源码文件、`/api/lab` 接口清单与 Python 调用示例

#### 1. 新增/修改的关键文件

| 文件路径（相对仓库根目录） | 作用 |
| --- | --- |
| `hardware-agent-console/backend/app/workbench/agent_config.py` | 11 个角色定义、共享/独立 Key 存储与脱敏解析、全局 API Key 门禁、`chat_for_agent` LLM 调用 |
| `hardware-agent-console/backend/app/workbench/board_sim.py` | 整板 14 项电路实验引擎、本地 NumPy Z-Buffer 3D 渲染器、实验报告图渲染器 |
| `hardware-agent-console/backend/app/studio/jlc_native.py` | 原生 `.eprj3` / `.epcb2` 生成、官方 `format validate`、官方 CLI 无头/可见打开、官方 2D/3D/光追截图与窗口保留 |
| `hardware-agent-console/backend/app/workbench/explorer.py` | EA + UCB1 RL 设计空间探索、持久化检查点 DAG 编排、失败因果归因与力导向布局回滚 |
| `hardware-agent-console/backend/app/workbench/verilog_sim.py` | 纯 Python Verilog 子集词法/语法/事件驱动仿真器（含 NBA 语义、casez、参数、拼接）与外部 iverilog 检测调用 |
| `hardware-agent-console/backend/app/workbench/hdl_mage.py` | MAGE 风格生成→验证→修复闭环、5 个黄金 RTL 模板、GitHub 仓库拉取（含 API zip 回退）与 `allow_execute` 安全执行 |
| `hardware-agent-console/backend/app/workbench/expert_skills.py` | 时序约束计算与 SDC 导出、网表驱动外设初始化 STM32 HAL / AVR C 代码生成与 `unresolved` 检查 |
| `hardware-agent-console/backend/app/workbench/hil.py` | HAL 抽象接口、模拟硬件后端（故障注入）、物理串口后端、HIL 测试套件与桥接固件源码 |
| `hardware-agent-console/backend/app/workbench/multi_agent.py` | 高层 LLM 规划（带回退）、动态任务 DAG 并行调度、11 角色专家执行器、跨层报告与异步运行管理 |
| `hardware-agent-console/backend/app/workbench/lab_api.py` | `/api/lab/*` 全部 HTTP 路由、工程聚合查询、产物文件安全下载（防路径穿越）与后台任务池 |
| `hardware-agent-console/frontend/src/routes/lab/LabPage.tsx`、`labApi.ts` | AI 实验室完整前端（5 大标签页、门禁横幅、波形图、DAG 卡片流、图片放大灯箱） |
| 已修改接线文件 | `studio_server.py`（挂载 `lab_router` 和 `/lab` SPA 路由）、`workbench/api.py`（Agent 403 门禁）、`workbench/agent.py`（Agent 回复携带 3D `images`）、`wbApi.ts` / `wbTypes.ts` / `AgentScreen.tsx`（403 错误解析、配置卡片与 3D 图片展示）、`router.tsx`（`/lab` 路由）、`HubPage.tsx` / `types.ts`（Hub 新增「AI 实验室」标签） |

#### 2. `/api/lab` 全部 HTTP 端点（共 25 个装饰器绑定，按字母/功能整理）

| 方法与路径 | 是否需 API Key | 功能说明 |
| --- | --- | --- |
| `GET /api/lab/overview` | 否 | 门禁状态、官方 `lceda-pro` 版本与运行模式、角色列表、实验目录、串口枚举、外部仿真器检测 |
| `GET /api/lab/projects` | 否 | 聚合 Studio 工程（`studio:`）与 Workbench 工程（`wb:`）的板子下拉列表；项目实例已全部删除，初始为空 |
| `POST /api/lab/simulate` | 已有 `project_id` 时否；传 `prompt` 新建板时**是** | 跑整板电路实验 + 生成 3D/报告 PNG；`open_jlc=true` 时立即建原生 `.eprj3` 并后台启官方出图任务 |
| `POST /api/lab/jlc/build` | 已有 `project_id` 时否；传 `prompt` 新建板时**是** | 嘉立创原生工程创建与官方渲染（`wait=false` 返回 `job_id`，`wait=true` 同步等待） |
| `POST /api/lab/jlc/open-gui` | 否 | 打开用户可见的嘉立创桌面窗口并切到 3D 标签，关闭 CLI 会话时保留窗口 |
| `GET /api/lab/jobs/{job_id}` | 否 | 查询后台任务（JLC 渲染、探索、编排）状态与结果（结果里文件路径自动附带可下载 `url`） |
| `GET /api/lab/artifacts/{run_id}/{filename}` | 否 | 安全下载/查看产物图片或报告文件（校验 `run_id` 正则与路径包含关系，防 `../` 穿越） |
| `POST /api/lab/explore` | 已有 `project_id` 时否；传 `prompt` 新建板时**是** | 运行 EA + UCB1 RL 设计空间探索（同步 `wait=true` 或异步 `job_id`） |
| `POST /api/lab/orchestrate` | 已有 `project_id` 时否；传 `prompt` 新建板时**是** | 执行跨阶段检查点 DAG 编排与因果回滚（支持 `force_bad_placement` 注入布局压缩故障） |
| `GET /api/lab/agents/config` | 否 | 获取脱敏后的共享与各 Agent 配置、角色列表、可选模型厂商列表 |
| `PUT /api/lab/agents/config` / `POST /api/lab/agents/config` | 否 | 更新共享或指定角色的 Key/模型/Base URL/`use_shared`（Key 留空保持原值） |
| `POST /api/lab/agents/test-key` | 否 | 用某角色当前解析出的配置发一条极小消息测试 Key 连通性（返回延迟与错误，不返回 Key） |
| `POST /api/lab/multi-agent/run` | **是（403）** | 启动多智能体运行（默认后台异步返回 `run_id`；`sync_wait=true` 同步跑完） |
| `GET /api/lab/multi-agent/runs` | 否 | 列出最近的多智能体运行摘要（内存中最新状态 + 磁盘持久化记录） |
| `GET /api/lab/multi-agent/runs/{run_id}` | 否 | 获取某次多智能体运行的实时任务状态、事件流、跨层报告与产物链接 |
| `POST /api/lab/multi-agent/runs/{run_id}/cancel` | 否 | 发送取消信号（后续未启动的 DAG 节点将被标记为 `cancelled`） |
| `POST /api/lab/rtl/verify` | 否 | 对给定 Verilog（或内置模板）跑 N 组随机向量仿真比对；`inject_bug=true` 演示抓缺陷 |
| `POST /api/lab/rtl/generate` | `use_llm=true` 时是 | MAGE 风格 HDL 生成验证与自动修复；`use_llm=false` 纯本地模板生成验证不需 Key |
| `GET /api/lab/frameworks` | 否 | 列出内置 GitHub 预设（MAGE）与本地已拉取缓存副本、外部工具检测 |
| `POST /api/lab/frameworks/fetch` | 否 | 拉取指定 GitHub 仓库源码到隔离目录并返回结构检查（不执行、不装依赖） |
| `POST /api/lab/frameworks/run` | 否（但需 `allow_execute=true`） | 执行已拉取的外部脚本，未勾选 `allow_execute=true` 直接拒绝，返回真实 stdout/stderr/退出码 |
| `POST /api/lab/hil/run` | 否 | 执行 HIL 验证套件（支持 `backend` = simulated / auto / serial、`fault` 故障注入） |
| `GET /api/lab/hil/firmware` | 否 | 获取可烧录到真实 MCU 的 HIL 桥接固件完整 C/Arduino 源码 |
| `POST /api/lab/skills/run` | 已有 `project_id` 时否；传 `prompt` 新建板时**是** | 一次运行「时序约束专家 + 外设初始化专家」返回完整 JSON 报告、SDC 和 C 代码 |

#### 3. Python 直接调用示例（无需打开浏览器）

在仓库根目录运行（记得用项目虚拟环境 `.venv/Scripts/python.exe`）：

```python
import json, time, urllib.request

BASE = "http://127.0.0.1:8010"

def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

# 1. 用已有工程跑纯本地整板仿真 + 3D（不需要 API Key；把 studio:<工程ID> 换成你实际存在的工程）
st, sim = call("POST", "/api/lab/simulate", {"project_id": "studio:<你的工程ID>", "open_jlc": False})
print(st, sim["summary"], sim["images"][0]["url"])

# 1b. 直接传 prompt 新建板子必须已配置 API Key，否则 403
st, gate = call("POST", "/api/lab/simulate", {"prompt": "60x45mm 双层 STM32F103 开发板", "open_jlc": False})
assert st == 403 and gate["detail"]["code"] == "api_key_required"

# 2. 无 Key 时调用 Agent 会被 403 拦截
st, gate = call("POST", "/api/lab/multi-agent/run", {"goal": "帮我优化这块板子"})
assert st == 403 and gate["detail"]["code"] == "api_key_required"

# 3. 配置共享 Key（所有未单独设 Key 的 Agent 共用）
call("PUT", "/api/lab/agents/config", {
    "shared": {"provider": "deepseek", "api_key": "sk-你的真实Key", "model": "deepseek-chat"},
    "also_save_provider_key": True,
})
# 也可给某个 Agent 独立 Key
call("PUT", "/api/lab/agents/config", {
    "agents": {"rtl_generator": {"use_shared": False, "api_key": "sk-另一个Key", "model": "deepseek-reasoner"}}
})

# 4. 启动多智能体异步协作并轮询结果
_, job = call("POST", "/api/lab/multi-agent/run", {
    "goal": "优化布局布线并跑整板实验，生成 PWM RTL 验证并输出外设初始化与 HIL 报告",
    "project_id": "studio:<你的工程ID>",
    "options": {"rtl_spec": "8位PWM，占空比 duty，使能 en，异步复位 rst_n", "run_jlc": False},
})
rid = job["run_id"]
while True:
    _, run = call("GET", f"/api/lab/multi-agent/runs/{rid}")
    print(run["status"], sum(1 for t in run["tasks"] if t["status"] == "done"), "/", len(run["tasks"]))
    if run["status"] in ("done", "error", "cancelled"):
        break
    time.sleep(3)
print(json.dumps(run["cross_layer_report"], ensure_ascii=False, indent=2))

# 5. 纯本地 RTL 缺陷注入验证（不需要 Key）
_, rv = call("POST", "/api/lab/rtl/verify", {"template": "counter", "inject_bug": True})
print("bug caught:", rv["verification"]["passed"] is False, "mismatches:", rv["verification"]["mismatch_count"])
```

#### 4. 工程与诚实边界说明（必读）

- 本系统所有「通过 / 已验证 / DRC 干净」的判断都建立在对应检查器真实返回值之上：
  - `drc_clean` / `pcb_strict_clean` 必须为未布线连接 `unrouted == 0` 且几何 DRC 违规为 0 才为真；探索或回滚后如果仍有未布通，会在界面和 JSON 里明确写出未布通数，并放入 `unresolved_risks`，绝不会说成可直接投板的最终 Gerber。
  - RTL `verified=true` 只代表在指定测试激励（默认 300 个随机+边界+复位向量）下与参考模型零失配，属于高覆盖率动态仿真验证，不等价于形式化等价证明（Formal Equivalence）。
  - 时序预算中的 `t_co`、`t_su`、线电容、FR4 延迟常数和 LDO 等效阻抗属于明确列出的工程模型假设；要得到签核级结论仍需结合具体芯片数据手册和 PCB 层叠阻抗软件做 SI/PI 仿真。
  - 原生 `.eprj3` 工程目前写入的是顶层真实焊盘、铜走线、过孔与板框层记录（已通过官方 `format validate` 0 错 0 警并在嘉立创软件中成功打开渲染出图），尚未在 JLC 工程内为每个焊盘关联外部封装库文档，因此 JLC 侧 3D 预览主要呈现板体、焊盘、过孔和走线铜皮，不像 Studio 场景那样显示每个元件的立体封装模型——这是原生工程导入方式的正常表现，我们在文档里如实说明。
  - 外部 GitHub 框架（包括 MAGE）各自有自己的依赖环境与 API Key 要求；本系统不会替你静默安装第三方依赖，也不会在没有 `allow_execute=true` 时运行其代码。内置的多智能体 RTL 流水线不依赖外部 MAGE 仓库也能独立运行。
  - 平台始终遵守嘉立创不下单、不自动支付红线：任何下单动作都必须由用户本人到 `jlc.com` 人工确认。

---
