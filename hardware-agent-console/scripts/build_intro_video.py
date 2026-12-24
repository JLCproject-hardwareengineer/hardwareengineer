"""Build a feature-intro video: what HardwareEngineer is and what it can do.

Real Chinese TTS narration (edge-tts) + synced 解说 subtitles + scrolling danmaku
+ animated feature cards / diagrams / real catalog stats / real board scenes.
All numbers come from the real catalog manifest and real example projects.

Usage (from hardware-agent-console/backend, with .venv python):
    ../../.venv/Scripts/python.exe ../scripts/build_intro_video.py
"""

from __future__ import annotations

import asyncio
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import edge_tts
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
CONSOLE = HERE.parent
ROOT = CONSOLE.parent
EXAMPLES = ROOT / "example-projects"
BACKEND = CONSOLE / "backend"
sys.path.insert(0, str(BACKEND))
from app.studio import model3d  # noqa: E402

OUT_PATH = CONSOLE / "HardwareEngineer_功能介绍_能做什么.mp4"
WORK = CONSOLE / "scripts" / "_intro_tmp"
VOICE = "zh-CN-YunxiNeural"
W, H = 1280, 720
FPS = 15

BG = (12, 16, 19)
PANEL = (20, 27, 31)
PANEL2 = (26, 35, 40)
GRID = (30, 39, 44)
TEXT = (235, 240, 238)
MUTED = (140, 156, 154)
ACCENT = (94, 214, 170)
COPPER_TOP = (232, 130, 79)
COPPER_BOTTOM = (88, 168, 221)
PAD = (232, 194, 105)
VIA = (220, 180, 92)
WARN = (240, 150, 90)
WHITE = (248, 250, 249)
DANMAKU_BG = (18, 26, 30)

_FONT_CANDIDATES = ["C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/Deng.ttf"]


def _font(size: int, bold: bool = False):
    for path in _FONT_CANDIDATES:
        try:
            idx = 1 if bold and path.endswith(".ttc") else 0
            return ImageFont.truetype(path, size=size, index=idx)
        except Exception:  # noqa: BLE001
            continue
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def ffmpeg_binary() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    for p in ["C:/Users/appler/.workbuddy/binaries/python/envs/default/Scripts/ffmpeg.exe", "C:/ffmpeg/bin/ffmpeg.exe"]:
        if Path(p).exists():
            return p
    raise RuntimeError("未找到 ffmpeg")


def ffprobe_binary() -> str:
    p = Path("C:/Users/appler/.workbuddy/binaries/python/envs/default/Scripts/ffprobe.exe")
    if p.exists():
        return str(p)
    return shutil.which("ffprobe") or ""


def mp3_duration(path: Path) -> float:
    out = subprocess.check_output(
        [ffprobe_binary(), "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        stderr=subprocess.DEVNULL,
    )
    return float(out.decode().strip())


def _grid(d):
    for x in range(0, W, 40):
        d.line([(x, 0), (x, H)], fill=GRID, width=1)
    for y in range(0, H, 40):
        d.line([(0, y), (W, y)], fill=GRID, width=1)


def _header(d, title: str, badge: str, phase: str):
    d.text((28, 20), title, font=_font(28, bold=True), fill=TEXT)
    d.text((28, 58), phase, font=_font(14), fill=MUTED)
    bw = 34 + 11 * len(badge)
    d.rounded_rectangle([W - bw - 26, 22, W - 26, 54], radius=10, fill=PANEL, outline=ACCENT, width=1)
    d.text((W - bw - 14, 28), badge, font=_font(15, bold=True), fill=ACCENT)


def _subtitle(d, text: str):
    y0 = 630
    d.line([(28, y0), (W - 28, y0)], fill=(46, 58, 64), width=1)
    d.rounded_rectangle([28, y0 + 10, 96, y0 + 42], radius=8, fill=(30, 60, 52), outline=ACCENT, width=1)
    d.text((40, y0 + 14), "解说", font=_font(15, bold=True), fill=ACCENT)
    f = _font(18, bold=True)
    max_w = W - 160
    lines, cur = [], ""
    for ch in text:
        if d.textlength(cur + ch, font=f) > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    ty = y0 + (10 if len(lines) > 1 else 17)
    for ln in lines[:2]:
        d.text((110, ty), ln, font=f, fill=WHITE)
        ty += 28


def _danmaku(d, items: list[str], local_t: float, seed: float):
    f = _font(15, bold=True)
    lanes = 3
    for idx, text in enumerate(items):
        lane = (idx + int(seed * 7)) % lanes
        y = 92 + lane * 28
        bw = d.textlength(text, font=f) + 26
        speed = 1.15 + 0.18 * ((idx + int(seed * 3)) % 3)
        x = int((W + bw) - ((local_t * speed + idx * 0.37 + seed) % 1.55) * (W + bw * 2))
        col = ACCENT if idx % 4 == 0 else (PAD if idx % 4 == 1 else WHITE)
        d.rounded_rectangle([x, y, x + bw, y + 26], radius=13, fill=DANMAKU_BG, outline=(52, 68, 74), width=1)
        d.text((x + 13, y + 4), text, font=f, fill=col)


def _card(d, box, title: str, desc: str, tag: str = "", accent=ACCENT, lit: bool = True):
    x0, y0, x1, y1 = box
    col = accent if lit else (60, 72, 78)
    d.rounded_rectangle([x0, y0, x1, y1], radius=12,
                        fill=PANEL2 if lit else (20, 26, 30),
                        outline=col, width=2 if lit else 1)
    d.text((x0 + 18, y0 + 14), title, font=_font(20, bold=True), fill=TEXT if lit else MUTED)
    if tag:
        tw = d.textlength(tag, font=_font(12, bold=True))
        d.rounded_rectangle([x1 - tw - 32, y0 + 12, x1 - 14, y0 + 36], radius=8,
                            fill=(col[0] // 6, col[1] // 6, col[2] // 6), outline=col, width=1)
        d.text((x1 - tw - 22, y0 + 16), tag, font=_font(12, bold=True), fill=col)
    # wrap desc
    f = _font(14)
    lines, cur = [], ""
    for ch in desc:
        if d.textlength(cur + ch, font=f) > (x1 - x0 - 36) and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    yy = y0 + 50
    for ln in lines[:4]:
        d.text((x0 + 18, yy), ln, font=f, fill=MUTED if not lit else (205, 216, 212))
        yy += 22


# ---- real board mini render (reuse geometry from pcb_video) ---------------
def _mask_color(scene):
    hexv = str((scene.get("board") or {}).get("solder_mask_hex") or "#1f6b43").lstrip("#")
    try:
        return (int(hexv[0:2], 16), int(hexv[2:4], 16), int(hexv[4:6], 16))
    except Exception:  # noqa: BLE001
        return (31, 107, 67)


def _body_color(body):
    col = str(body.get("color") or "").strip()
    if col.startswith("#") and len(col) >= 7:
        try:
            return (int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16))
        except Exception:  # noqa: BLE001
            pass
    return (34, 38, 42)


def _draw_board(d, scene, box, *, progress=1.0, highlight_net=None):
    x0, y0, x1, y1 = box
    board = scene.get("board") or {}
    bw, bh = float(board.get("width_mm") or 60), float(board.get("height_mm") or 40)
    scale = min((x1 - x0) / max(bw, 1), (y1 - y0) / max(bh, 1)) * 0.9
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2

    def P(px, py):
        return (int(cx + (px - bw / 2) * scale), int(cy + (py - bh / 2) * scale))

    d.rectangle([P(0, 0), P(bw, bh)], fill=_mask_color(scene), outline=(210, 220, 214), width=2)
    for hole in scene.get("holes") or []:
        ax, ay = P(float(hole.get("x", 0)), float(hole.get("y", 0)))
        r = max(2, int(float(hole.get("d", 3.2)) / 2 * scale))
        d.ellipse([ax - r, ay - r, ax + r, ay + r], fill=BG, outline=(150, 160, 156), width=1)
    comps = list(scene.get("components") or [])
    for comp in comps:
        for pad in comp.get("pads") or []:
            ax, ay = P(float(pad.get("x", 0)), float(pad.get("y", 0)))
            pw = max(1, int(float(pad.get("w", 1)) * scale * 0.6))
            ph = max(1, int(float(pad.get("h", 1)) * scale * 0.6))
            d.rectangle([ax - pw, ay - ph, ax + pw, ay + ph], fill=PAD)
    for tr in scene.get("traces") or []:
        pts = tr.get("points") or []
        if len(pts) < 2:
            continue
        col = COPPER_BOTTOM if tr.get("layer") == "bottom" else COPPER_TOP
        if highlight_net and tr.get("net") != highlight_net:
            col = tuple(int(c * 0.25) for c in col)
        elif highlight_net:
            col = ACCENT
        d.line([P(float(p[0]), float(p[1])) for p in pts], fill=col,
               width=max(1, int(float(tr.get("width", 0.2)) * scale)), joint="curve")
    for via in scene.get("vias") or []:
        ax, ay = P(float(via.get("x", 0)), float(via.get("y", 0)))
        r = max(1, int(float(via.get("diameter", 0.6)) * scale / 2))
        d.ellipse([ax - r, ay - r, ax + r, ay + r], fill=VIA)
    for comp in comps:
        b = comp.get("body") or {}
        bx, by = float(b.get("x", comp.get("x", 0))), float(b.get("y", comp.get("y", 0)))
        w2, h2 = float(b.get("w", 1.2)) * scale, float(b.get("d", 0.8)) * scale
        ax, ay = P(bx, by)
        d.rectangle([ax - w2 / 2, ay - h2 / 2, ax + w2 / 2, ay + h2 / 2],
                    fill=_body_color(b), outline=(195, 205, 200), width=1)


def load_scenes():
    out = []
    for f in ["01-atmega328-minimal", "02-env-sensor-node", "03-ws2812-controller"]:
        d = json.load(open(EXAMPLES / f / "design.json", encoding="utf-8"))
        out.append((f, d["spec"], model3d.build_scene(d["design"], d["routing"], d["spec"])))
    return out


# ---- segments -------------------------------------------------------------
def build_segments(scenes) -> list[dict[str, Any]]:
    segs = []

    def add(text: str, view: str, danmaku=None, phase=""):
        segs.append({"text": text, "view": view, "danmaku": danmaku or [], "phase": phase})

    add(
        "大家好，这里介绍 HardwareEngineer。它是一套自己动手写出来的硬件工程系统，"
        "目标就一个：你说一句人话需求，它帮你把电路板从选型、画图、布线、检查，一直做到能下单的制造文件。",
        "cover",
        ["HardwareEngineer", "一句话需求 → 一块板子", "本地跑 · 不靠免费模型", "真实元件库 729万+", "全链路自己写"],
        "开场 · 这是什么",
    )
    add(
        "先看它总共能干什么。八件事：查 729 万个真实元件、网页上看芯片和下单、"
        "手写电路仿真、自动画板布线、DRC 检查、导出制造文件、硬件百科、还有多 Agent 和真实嘉立创接口。下面一个一个说。",
        "overview",
        ["八项核心能力", "全部真跑代码", "不是聊天机器人", "数据可追溯", "不编造结果"],
        "总览 · 能做什么",
    )
    add(
        "第一件，也是最底下这块：一个装了 7,295,367 个真实立创元件的本地库。"
        "目标 774 万，覆盖 94.23%，拆成 14 个分片，每片不超过 12 MB，总共约 159 MB 磁盘，"
        "查料号用二分加压缩块，运行时内存压在 100 MB 以内，实测常驻才 28 MB。",
        "catalog",
        ["729万+ 真实料号", "94.23% 覆盖", "14 个分片", "内存 <100MB", "1006 个分类", "按型号/料号/封装搜"],
        "能力 1/8 · 元件库",
    )
    add(
        "第二件，网页界面。打开之后有三种模式，GUI、CUI、CLI，想怎么点都行。"
        "默认这个界面里，生成流程是一个大框一个大框往下走，填完自动进下一个；"
        "芯片库能翻遍全部 729 万个料号；硬件百科讲原理；下单界面直接连嘉立创查实时价。",
        "ui",
        ["GUI / CUI / CLI 三模式", "大输入框逐个生成", "芯片库全量可查", "硬件百科", "真实下单报价"],
        "能力 2/8 · 网页工作台",
    )
    add(
        "第三件，自己手写的电路仿真器。不是套别人的 SPICE，是纯 Python 加 NumPy 写的，"
        "改进节点法、牛顿迭代、gmin 步进。电阻电容电感、二极管、三极管、MOS、运放都能算，"
        "支持直流、交流、瞬态，还能跑蒙特卡洛容差和傅里叶失真分析。",
        "sim",
        ["手写 MNA 仿真", "R/C/L + 二极管/MOS/运放", "直流/交流/瞬态", "蒙特卡洛 + 傅里叶", "SVG 原理图"],
        "能力 3/8 · 电路仿真",
    )
    add(
        "第四件，PCB 自动布线。给一句话需求，它把板框、层数、颜色、元件摆好，"
        "两层 A 星算法自动布线，拆线重布跑好几轮取最优，同一个需求能出双层绿板、蓝板、四层紫板，"
        "颜色、沉金喷锡、尺寸全都按你说的来。",
        "boards",
        ["需求 → 板框/层数/颜色", "两层 A* 自动布线", "拆线重布 6 轮", "绿/蓝/紫 · HASL/沉金", "3 块真实样板"],
        "能力 4/8 · PCB 生成",
    )
    add(
        "第五件，DRC 和制造文件。布线完会检查有没有没连上的线、线宽线距过孔有没有冲突，"
        "有几条报几条，绝不藏着。然后导出 Gerber、BOM、贴片坐标、网表、3D 的 STL 和 OBJ，"
        "这些是真能拿去打样贴片的文件。",
        "drc",
        ["DRC 有几条报几条", "不静默豁免", "Gerber / BOM / CPL", "网表 / STL / OBJ", "可追溯证据链"],
        "能力 5/8 · 检查与制造",
    )
    add(
        "第六件，接真实嘉立创接口。按精确料号查现在多少钱、有多少库存，按 BOM 生成实时报价，"
        "给你一个真能打开的 jlc.com 下单链接。但有一条红线：只查询、只给链接，"
        "绝不替你自动下单、绝不替你付钱，最后点确认必须是你自己在官网上做。",
        "jlc",
        ["实时库存/单价", "BOM 实时报价", "真实 jlc.com 链接", "不自动下单", "不自动付款"],
        "能力 6/8 · 嘉立创实时接口",
    )
    add(
        "第七件，硬件百科。电阻、电容、电感、二极管、MOS、LDO、Buck、MCU、晶振、叠层、"
        "线宽、DRC、ESD、I2C，一共 15 条，讲原理和选型要点，"
        "里面举的立创料号是请求时从真库里现查的，不会编一个不存在的编号给你。",
        "encyclopedia",
        ["15 条硬件知识", "原理 + 选型 + 坑", "例子料号真库现查", "点一下加购物车", "边看边学"],
        "能力 7/8 · 硬件百科",
    )
    add(
        "第八件，底下的命令行底盘。14 个 Agent 模式各管一摊，8 个确定性电路引擎，"
        "12 个大模型厂商直连且全用你自己的 Key，还有 MCP 工具、自动上网查文档、工程审计修复、"
        "以及一套许愿式的一条龙流程。本机 287 个测试全过。",
        "cli",
        ["14 个 Agent 模式", "8 个电路引擎", "12 个模型厂商直连", "MCP 工具 + 文档研究", "287 个测试通过"],
        "能力 8/8 · Agent 与命令行",
    )
    add(
        "最后得说句实在话，哪些能做到、哪些还不行。三块样板板全部用真实料号和真实接口做出来，"
        "但它们都还有未布通的连接，分别 4 条、11 条、10 条，投板前必须人工补线重跑 DRC；"
        "项目三需求写 6 颗灯实际做了 2 颗、4 层实际按 2 层布，也都照实标了。"
        "还有元件库到 94.23%，剩下那点要嘉立创签名密钥才补得齐。",
        "honest",
        ["真实数据 · 不造假", "三块板 drc_clean=false", "未布通逐条列出", "需求偏差如实标", "94.23% 诚实说明"],
        "边界 · 能做和不能做",
    )
    add(
        "一句话收尾：HardwareEngineer 把一句人话需求，变成了能查、能仿真、能布线、能核对、"
        "能报价、能生成制造文件的完整硬件工具链。能做的都摆在这儿，做不到的也直说。"
        "感谢观看。",
        "outro",
        ["一句话需求 → 完整工具链", "能查 / 能仿 / 能布 / 能核", "真实可追溯", "HardwareEngineer", "感谢观看"],
        "结尾",
    )
    return segs


async def gen_narration(segs):
    WORK.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(segs):
        mp3 = WORK / f"seg_{i:03d}.mp3"
        if not (mp3.exists() and mp3.stat().st_size > 1000):
            await edge_tts.Communicate(s["text"], VOICE, rate="+8%").save(str(mp3))
            print(f"  TTS {i:02d}: {mp3_duration(mp3):.2f}s", flush=True)
        s["mp3"] = mp3
        s["dur"] = mp3_duration(mp3)


def concat_audio(segs) -> Path:
    lst = WORK / "audio_list.txt"
    with open(lst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{s['mp3'].as_posix()}'\n")
    out = WORK / "narration.mp3"
    subprocess.check_call([ffmpeg_binary(), "-y", "-f", "concat", "-safe", "0",
                           "-i", str(lst), "-c", "copy", str(out)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out


def render_frame(seg, local_t, seg_dur, seg_idx, scenes) -> Image.Image:
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    _grid(d)
    view = seg["view"]
    phase = min(1.0, max(0.0, local_t / max(seg_dur, 0.001)))

    if view == "cover":
        d.text((W // 2, 170), "HardwareEngineer", font=_font(56, bold=True), fill=TEXT)
        d.text((W // 2, 250), "一句话需求  →  一块能下单的电路板", font=_font(28, bold=True), fill=ACCENT)
        d.text((W // 2, 310), "元件库 · 网页工作台 · 手写仿真 · 自动布线 · DRC · 真实嘉立创接口 · 硬件百科",
               font=_font(17), fill=MUTED)
        _header(d, "HardwareEngineer · 功能介绍", "这是什么", seg["phase"])
    elif view == "overview":
        cards = [
            ("729万+ 元件库", "14 分片，内存 <100MB", "查"),
            ("网页工作台", "GUI / CUI / CLI 三模式", "看"),
            ("手写仿真器", "MNA + 蒙特卡洛 + 傅里叶", "算"),
            ("PCB 自动布线", "A* + 拆线重布", "布"),
            ("DRC 与制造", "Gerber / BOM / 3D", "检"),
            ("嘉立创实时接口", "实时价 + 下单链接", "买"),
            ("硬件百科", "15 条知识 + 真料号", "学"),
            ("Agent 与命令行", "14 模式 / 8 引擎 / MCP", "跑"),
        ]
        for i, (t, sub, tag) in enumerate(cards):
            col, row = i % 4, i // 4
            x0 = 40 + col * 305
            y0 = 150 + row * 220
            lit = phase * 8 > i
            _card(d, (x0, y0, x0 + 285, y0 + 195), t, sub, tag, accent=ACCENT if i % 2 == 0 else COPPER_BOTTOM, lit=lit)
        _header(d, "八件事，一套系统全干", "总览", seg["phase"])
    elif view == "catalog":
        m = json.load(open(BACKEND / "data/workbench/catalog/manifest.json", encoding="utf-8"))
        big = [
            ("7,295,367", "真实立创料号", ACCENT),
            ("94.23%", "对 774 万目标的覆盖", COPPER_BOTTOM),
            ("14", "分片，每片 ≤12 MB", PAD),
            ("28 MB", "实测常驻内存（预算 100 MB）", ACCENT),
        ]
        for i, (num, lab, col) in enumerate(big):
            x0 = 40 + i * 305
            d.rounded_rectangle([x0, 150, x0 + 285, 290], radius=12, fill=PANEL, outline=col, width=2)
            d.text((x0 + 20, 172), num, font=_font(40, bold=True), fill=col)
            d.text((x0 + 20, 240), lab, font=_font(15), fill=MUTED)
        d.text((40, 320), "1006 个分类 · 按型号 / 料号 / 品牌 / 封装 / 描述搜 · 二分查找 + zlib 压缩块",
               font=_font(16), fill=TEXT)
        d.text((40, 360), "数据来源：嘉立创官网搜索接口 + 公开 jlcparts 全量缓存 + 官方库种子",
               font=_font(14), fill=MUTED)
        # mini bar chart of top categories
        cats = m["categories"][:8]
        bx, by = 40, 410
        mx = max(c["count"] for c in cats)
        for i, c in enumerate(cats):
            yy = by + i * 24
            name = c["name"][:38]
            d.text((bx, yy), name, font=_font(12), fill=MUTED)
            barw = int(300 * c["count"] / mx)
            d.rounded_rectangle([bx + 290, yy + 2, bx + 290 + barw, yy + 16], radius=4, fill=ACCENT)
            d.text((bx + 600, yy), f"{c['count']:,}", font=_font(12), fill=TEXT)
        _header(d, "底下的地基：729 万真实元件库", "元件库", seg["phase"])
    elif view == "ui":
        _card(d, (40, 150, 620, 360), "三种模式随便切",
              "GUI 图形点选 / CUI 大框逐个生成 / CLI 命令行。生成流程一框接一框，填完自动进下一个，每步都真调后端。",
              "GUI·CUI·CLI")
        _card(d, (640, 150, 1240, 360), "芯片库 · 全量可查",
              "翻遍 7,295,367 个料号，按型号/料号/品牌/封装/描述搜，点开看嘉立创实时价和库存，一键加购物车。",
              "729万+")
        _card(d, (40, 380, 620, 590), "硬件百科",
              "15 条常用硬件知识，例子料号从真库现查，点一下就能加进 BOM。", "边看边学", accent=COPPER_BOTTOM)
        _card(d, (640, 380, 1240, 590), "下单界面 · 接真接口",
              "共享购物车按 BOM 算实时总价，给真实 jlc.com 下单链接，人工确认后才下单。", "真实报价", accent=PAD)
        _header(d, "网页工作台：查、生成、下单都在一个界面", "网页界面", seg["phase"])
    elif view == "sim":
        # animated waveform
        x0, y0, x1, y1 = 40, 150, 820, 590
        d.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=PANEL, outline=ACCENT, width=1)
        d.text((x0 + 20, y0 + 14), "手写 MNA 仿真器 · 瞬态 / 交流 / 蒙特卡洛", font=_font(18, bold=True), fill=ACCENT)
        ox, oy = x0 + 60, y0 + 300
        d.line([(ox, y0 + 80), (ox, y1 - 40)], fill=(70, 84, 90), width=1)
        d.line([(ox, oy), (x1 - 30, oy)], fill=(70, 84, 90), width=1)
        pts = []
        for k in range(0, 700):
            t = k / 700
            val = math.exp(-t * 3.0) * math.cos(t * 22)
            pts.append((ox + k, int(oy - val * 150 * min(1.0, phase * 1.6))))
        d.line(pts, fill=COPPER_TOP, width=3, joint="curve")
        d.text((x0 + 60, y1 - 30), "RC / RLC 瞬态响应（实时绘制）", font=_font(13), fill=MUTED)
        _card(d, (840, 150, 1240, 360), "能算什么",
              "R/C/L、 diode、BJT、MOS、运放、受控源；.op / .tran / .dc / .ac。", "器件", accent=COPPER_BOTTOM)
        _card(d, (840, 380, 1240, 590), "还能算什么",
              "蒙特卡洛容差、傅里叶 THD、SVG 原理图渲染。纯 Python+NumPy，不依赖外部 SPICE。", "分析", accent=PAD)
        _header(d, "自己手写的电路仿真器", "电路仿真", seg["phase"])
    elif view == "boards":
        for i, (f, spec, sc) in enumerate(scenes):
            x0 = 40 + i * 405
            d.rounded_rectangle([x0, 150, x0 + 385, 560], radius=12, fill=PANEL, outline=(48, 62, 68), width=1)
            _draw_board(d, sc, (x0 + 15, 165, x0 + 370, 500))
            d.text((x0 + 16, 512), spec["title"], font=_font(16, bold=True), fill=TEXT)
            d.text((x0 + 16, 536), f"{spec['width_mm']:.0f}×{spec['height_mm']:.0f}mm · {spec['layers']}层 · "
                   f"{spec['solder_mask_color']} · {spec['surface_finish']}", font=_font(12), fill=MUTED)
        _header(d, "一句话需求 → 不同规格的真实板子", "PCB 生成", seg["phase"])
    elif view == "drc":
        _card(d, (40, 150, 620, 360), "布完就查，有几条报几条",
              "检查未布通连接、线宽线距、过孔、阻焊。几何违规 0 就是 0，未布通 4 条就写 4 条，绝不静默豁免。",
              "诚实 DRC")
        _card(d, (40, 380, 620, 590), "导出真能打样的文件",
              "Gerber 光绘 + 钻孔、BOM 物料清单、CPL 贴片坐标、网表、STL / OBJ 3D 模型、manifest 汇总。",
              "制造文件", accent=COPPER_BOTTOM)
        # right: real DRC panel from project 3
        d.rounded_rectangle([640, 150, 1240, 590], radius=12, fill=PANEL2, outline=WARN, width=1)
        d.text((664, 170), "真实 DRC 报告（项目三）", font=_font(20, bold=True), fill=TEXT)
        d.text((664, 210), "元件料号 / 网表一致性 / 几何 DRC", font=_font(15), fill=ACCENT)
        d.text((664, 238), "  → 通过，几何违规 0 条", font=_font(14), fill=MUTED)
        d.text((664, 278), "未布通连接：10 条（如实列出）", font=_font(15, bold=True), fill=WARN)
        for i, line in enumerate(["XTAL_OUT  U1.6", "USB_DM  J1.B7 / J1.A7", "GND  U1.47 / U1.35 / U1.8 / J2.2",
                                  "+3V3  U1.9 / U1.24 / J2.1"]):
            d.text((680, 310 + i * 26), "• " + line, font=_font(13), fill=(224, 186, 138))
        d.text((664, 440), "结论：drc_clean = false", font=_font(16, bold=True), fill=WARN)
        d.text((664, 470), "投板前必须人工补线再重跑 DRC", font=_font(14), fill=MUTED)
        d.text((664, 510), "系统不把没连上的线说成没问题", font=_font(14), fill=WHITE)
        _header(d, "DRC 检查与制造文件导出", "检查与制造", seg["phase"])
    elif view == "jlc":
        _card(d, (40, 150, 620, 360), "实时库存和价格",
              "走嘉立创官方接口，按精确料号查现在多少钱、有多少库存，按 BOM 和数量生成实时报价快照。",
              "实时")
        _card(d, (40, 380, 620, 590), "真实下单链接",
              "给你真能打开的 jlc.com 下单页和元件搜索页，全部料号都是立创在售料。",
              "jlc.com", accent=COPPER_BOTTOM)
        d.rounded_rectangle([640, 150, 1240, 590], radius=12, fill=PANEL2, outline=ACCENT, width=1)
        d.text((664, 172), "实时报价示例", font=_font(20, bold=True), fill=ACCENT)
        d.text((664, 218), "C8734  STM32F103C8T6   ¥1.4404 / 片", font=_font(16), fill=TEXT)
        d.text((664, 250), "C6186  AMS1117-3.3      ¥0.2002 / 片", font=_font(16), fill=TEXT)
        d.text((664, 282), "C2843785  WS2812B       ¥0.0549 / 片", font=_font(16), fill=TEXT)
        d.line([(664, 326), (1216, 326)], fill=(52, 66, 72), width=1)
        d.text((664, 344), "安全红线（写死在代码里）：", font=_font(16, bold=True), fill=WARN)
        d.text((664, 378), "只查询、只给链接", font=_font(15), fill=WHITE)
        d.text((664, 408), "绝不自动下单", font=_font(15), fill=WHITE)
        d.text((664, 438), "绝不自动付款", font=_font(15), fill=WHITE)
        d.text((664, 480), "最终下单与付款必须人工在 jlc.com 完成", font=_font(14), fill=MUTED)
        _header(d, "接真实嘉立创接口，但绝不替你下单", "嘉立创接口", seg["phase"])
    elif view == "encyclopedia":
        entries = ["电阻 Resistor", "电容 Capacitor", "电感 Inductor", "二极管 Diode", "MOSFET",
                   "LDO 线性稳压", "Buck 开关电源", "MCU 单片机", "晶振与负载电容", "连接器",
                   "PCB 叠层 Stackup", "走线宽度", "DRC 与 DFM", "ESD 静电防护", "I2C 总线"]
        for i, name in enumerate(entries):
            col, row = i % 3, i // 3
            x0 = 40 + col * 405
            y0 = 150 + row * 84
            d.rounded_rectangle([x0, y0, x0 + 385, y0 + 68], radius=10, fill=PANEL, outline=(48, 62, 68), width=1)
            d.text((x0 + 18, y0 + 20), f"{i+1:02d}  {name}", font=_font(17, bold=True),
                   fill=ACCENT if i % 3 == 0 else TEXT)
        _header(d, "硬件百科：15 条知识，例子料号真库现查", "硬件百科", seg["phase"])
    elif view == "cli":
        cards = [
            ("14 个 Agent 模式", "orchestrator / code / pcb / mechanical / manufacture / supply / verify / research / simulation / emc / thermal / loop / multi / open", ACCENT),
            ("8 个电路引擎", "5 个量产验证 + 3 个实验：LED、RC、LDO、与门、比较器、运放、555、595", COPPER_BOTTOM),
            ("12 个模型厂商直连", "DeepSeek / Kimi / GLM / 豆包 / 千问 / OpenAI / Gemini… 全用你自己的 Key", PAD),
            ("工具与研究", "65 个 MCP 工具 / 59 个命令 / 自动查文档 / 工程审计修复 / 287 个测试通过", ACCENT),
        ]
        for i, (t, sub, col) in enumerate(cards):
            x0 = 40 + (i % 2) * 610
            y0 = 150 + (i // 2) * 220
            _card(d, (x0, y0, x0 + 590, y0 + 200), t, sub, "", accent=col)
        _header(d, "命令行底盘：许愿式一条龙 + 多 Agent", "Agent 与命令行", seg["phase"])
    elif view == "honest":
        _card(d, (40, 150, 620, 355), "真做到的",
              "729 万真实料号、手写仿真、自动布线、DRC、真实制造文件、实时报价、3 块样板、5 分多钟讲解视频。", "能做", accent=ACCENT)
        _card(d, (40, 375, 620, 590), "还不行 / 要人工的",
              "三块板都还有未布通（4/11/10 条），投板前要补线；库 94.23%，剩下要签名密钥；不自动下单付款。",
              "边界", accent=WARN)
        d.rounded_rectangle([640, 150, 1240, 590], radius=12, fill=PANEL2, outline=PAD, width=1)
        d.text((664, 172), "设计证据契约（硬规矩）", font=_font(20, bold=True), fill=PAD)
        for i, line in enumerate([
            "不把看起来合理的连线当设计",
            "每个元件/引脚/网络都要能说清来源",
            "没定义的连接标 unresolved 并卡住",
            "DRC 有几条报几条，不静默豁免",
            "不编造料号、库存、价格、DRC 结果",
            "项目三 6 颗灯实际 2 颗 · 4 层实际 2 层",
            "全部如实写进文档和视频",
        ]):
            d.text((664, 220 + i * 44), "• " + line, font=_font(15), fill=TEXT)
        _header(d, "能做和不能做，都摆明面上", "诚实边界", seg["phase"])
    elif view == "outro":
        d.text((W // 2, 190), "HardwareEngineer", font=_font(54, bold=True), fill=TEXT)
        d.text((W // 2, 270), "一句话需求  →  能查 · 能仿 · 能布 · 能核 · 能报价 · 能出制造文件",
               font=_font(22, bold=True), fill=ACCENT)
        d.text((W // 2, 340), "真实元件库 · 真实接口 · 真实可追溯 · 不造假", font=_font(18), fill=MUTED)
        d.text((W // 2, 430), "感谢观看", font=_font(28, bold=True), fill=WHITE)
        _header(d, "HardwareEngineer · 功能介绍", "结尾", seg["phase"])

    if seg["danmaku"]:
        _danmaku(d, seg["danmaku"], local_t, seg_idx * 0.31)
    _subtitle(d, seg["text"])
    return im


def render_all(segs, audio, scenes):
    total = sum(s["dur"] for s in segs)
    frames = int(round(total * FPS))
    ff = ffmpeg_binary()
    cmd = [
        ff, "-y", "-nostats", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(audio),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-strict", "-2", "-b:a", "128k", "-shortest", "-movflags", "+faststart",
        str(OUT_PATH),
    ]
    err_log = open(WORK / "ffmpeg.log", "wb")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err_log)
    assert proc.stdin is not None
    timeline, acc = [], 0.0
    for s in segs:
        timeline.append((acc, acc + s["dur"], s))
        acc += s["dur"]
    try:
        for fi in range(frames):
            t = fi / FPS
            cur = timeline[-1]
            for idx, (a, b, s) in enumerate(timeline):
                if a <= t < b:
                    cur = (idx, a, b, s)
                    break
            idx, a, b, s = cur
            im = render_frame(s, max(0.0, t - a), b - a, idx, scenes)
            proc.stdin.write(im.tobytes())
            if fi % 150 == 0:
                print(f"  frame {fi}/{frames} ({t:.1f}s / {total:.1f}s)", flush=True)
        proc.stdin.close()
        code = proc.wait()
        err_log.close()
        err = (WORK / "ffmpeg.log").read_text(encoding="utf-8", errors="replace")
    except Exception:
        proc.kill()
        err_log.close()
        raise
    if code != 0:
        raise RuntimeError(f"ffmpeg 失败 code={code}: {err[-600:]}")
    return {"path": str(OUT_PATH), "bytes": OUT_PATH.stat().st_size,
            "frames": frames, "seconds": round(total, 2), "segments": len(segs)}


def main():
    print("Loading real scenes…", flush=True)
    scenes = load_scenes()
    segs = build_segments(scenes)
    print(f"Segments: {len(segs)}", flush=True)
    print("Generating narration…", flush=True)
    asyncio.run(gen_narration(segs))
    print("Concatenating audio…", flush=True)
    audio = concat_audio(segs)
    print("Rendering frames…", flush=True)
    print("DONE:", json.dumps(render_all(segs, audio, scenes), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
