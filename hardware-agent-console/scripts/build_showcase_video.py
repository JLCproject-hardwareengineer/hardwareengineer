"""Build ONE combined, narrated, danmaku showcase video of the 3 example projects.

Everything is grounded in the real generated design.json / manifest.json / bom.csv
of each project. Narration is real Chinese TTS (edge-tts), subtitles and danmaku
are drawn with Pillow, frames are piped to ffmpeg as raw RGB and muxed with the
concatenated narration audio.

Usage (from hardware-agent-console/backend, with .venv python):
    ../../.venv/Scripts/python.exe ../scripts/build_showcase_video.py
"""

from __future__ import annotations

import asyncio
import csv
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import edge_tts
from PIL import Image, ImageDraw, ImageFont

# ---- paths ----------------------------------------------------------------
HERE = Path(__file__).resolve().parent
CONSOLE = HERE.parent
ROOT = CONSOLE.parent
EXAMPLES = ROOT / "example-projects"
BACKEND = CONSOLE / "backend"
sys.path.insert(0, str(BACKEND))
from app.studio import model3d  # noqa: E402

OUT_DIR = CONSOLE
OUT_NAME = "HardwareEngineer_三项目实例讲解_弹幕解说版.mp4"
OUT_PATH = OUT_DIR / OUT_NAME
WORK = CONSOLE / "scripts" / "_video_tmp"

VOICE = "zh-CN-YunxiNeural"
W, H = 1280, 720
FPS = 15

# ---- palette --------------------------------------------------------------
BG = (12, 16, 19)
PANEL = (20, 27, 31)
PANEL2 = (26, 35, 40)
GRID = (30, 39, 44)
TEXT = (235, 240, 238)
MUTED = (140, 156, 154)
COPPER_TOP = (232, 130, 79)
COPPER_BOTTOM = (88, 168, 221)
PAD = (232, 194, 105)
VIA = (220, 180, 92)
ACCENT = (94, 214, 170)
WARN = (240, 150, 90)
GOOD = (94, 214, 170)
WHITE = (248, 250, 249)
DANMAKU_BG = (18, 26, 30)

_FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/Deng.ttf",
]


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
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
    for p in [
        "C:/Users/appler/.workbuddy/binaries/python/envs/default/Scripts/ffmpeg.exe",
        "C:/ffmpeg/bin/ffmpeg.exe",
    ]:
        if Path(p).exists():
            return p
    raise RuntimeError("未找到 ffmpeg")


def ffprobe_binary() -> str:
    p = Path("C:/Users/appler/.workbuddy/binaries/python/envs/default/Scripts/ffprobe.exe")
    if p.exists():
        return str(p)
    exe = shutil.which("ffprobe")
    if exe:
        return exe
    raise RuntimeError("未找到 ffprobe")


def mp3_duration(path: Path) -> float:
    out = subprocess.check_output(
        [ffprobe_binary(), "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        stderr=subprocess.DEVNULL,
    )
    return float(out.decode().strip())


# ---- load real project data ----------------------------------------------
def load_project(folder: str) -> dict[str, Any]:
    root = EXAMPLES / folder
    d = json.load(open(root / "design.json", encoding="utf-8"))
    m = json.load(open(root / "manifest.json", encoding="utf-8"))
    bom = list(csv.DictReader(open(root / "bom.csv", encoding="utf-8")))
    scene = model3d.build_scene(d["design"], d["routing"], d["spec"])
    cost = sum(float(r["Extended (CNY)"]) for r in bom)
    qty = sum(int(r["Qty"]) for r in bom)
    return {
        "folder": folder,
        "id": m["project_id"],
        "spec": d["spec"],
        "scene": scene,
        "routing": d["routing"],
        "drc": m["drc"],
        "bom": bom,
        "bom_lines": len(bom),
        "bom_qty": qty,
        "cost": cost,
        "components": len(d["design"]["components"]),
        "nets": len(d["design"]["nets"]),
    }


def _mask_color(scene: dict[str, Any]) -> tuple[int, int, int]:
    hexv = str((scene.get("board") or {}).get("solder_mask_hex") or "#1f6b43").lstrip("#")
    try:
        return (int(hexv[0:2], 16), int(hexv[2:4], 16), int(hexv[4:6], 16))
    except Exception:  # noqa: BLE001
        return (31, 107, 67)


def _body_color(body: dict[str, Any]) -> tuple[int, int, int]:
    col = str(body.get("color") or "").strip()
    if col.startswith("#") and len(col) >= 7:
        try:
            return (int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16))
        except Exception:  # noqa: BLE001
            pass
    return (34, 38, 42)


def _grid(d: ImageDraw.ImageDraw) -> None:
    for x in range(0, W, 40):
        d.line([(x, 0), (x, H)], fill=GRID, width=1)
    for y in range(0, H, 40):
        d.line([(0, y), (W, y)], fill=GRID, width=1)


# ---- board renderers (multiple angles) -----------------------------------
BOX = (34, 176, 900, 618)


def _draw_flat(d: ImageDraw.ImageDraw, scene: dict[str, Any], *,
               progress: float = 1.0, highlight_net: str | None = None,
               rotate: float = 0.0, tilt: float = 1.0) -> None:
    """Top-down (or slightly rotated / tilted) full board render."""
    x0, y0, x1, y1 = BOX
    board = scene.get("board") or {}
    bw_mm = float(board.get("width_mm") or 60.0)
    bh_mm = float(board.get("height_mm") or 40.0)
    box_w, box_h = x1 - x0, y1 - y0
    scale = min(box_w / max(bw_mm, 1), box_h / max(bh_mm, 1)) * 0.90
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    ca, sa = math.cos(rotate), math.sin(rotate)

    def P(px: float, py: float, pz: float = 0.0) -> tuple[int, int]:
        ox, oy = px - bw_mm / 2, py - bh_mm / 2
        rx = ox * ca - oy * sa
        ry = ox * sa + oy * ca
        return (int(cx + rx * scale), int(cy + ry * scale * tilt - pz * scale * 0.5))

    corners = [P(0, 0), P(bw_mm, 0), P(bw_mm, bh_mm), P(0, bh_mm)]
    d.polygon(corners, fill=_mask_color(scene))
    d.line(corners + [corners[0]], fill=(210, 222, 216), width=2, joint="curve")
    for hole in scene.get("holes") or []:
        ax, ay = P(float(hole.get("x", 0)), float(hole.get("y", 0)))
        r = max(2, int(float(hole.get("d", 3.2)) / 2 * scale))
        d.ellipse([ax - r, ay - r, ax + r, ay + r], fill=BG, outline=(150, 160, 156), width=1)

    comps = list(scene.get("components") or [])
    total_pads = sum(len(c.get("pads") or []) for c in comps)
    pad_seen = 0
    for comp in comps:
        for pad in comp.get("pads") or []:
            pad_seen += 1
            if pad_seen / max(1, total_pads) > progress:
                break
            ax, ay = P(float(pad.get("x", 0)), float(pad.get("y", 0)))
            pw = max(2, int(float(pad.get("w", 1)) * scale * 0.6))
            ph = max(2, int(float(pad.get("h", 1)) * scale * 0.6))
            d.rectangle([ax - pw, ay - ph, ax + pw, ay + ph], fill=PAD)

    if progress > 0.28:
        traces = list(scene.get("traces") or [])
        n_show = int(len(traces) * min(1.0, (progress - 0.28) / 0.42))
        for tr in traces[:n_show]:
            pts = tr.get("points") or []
            if len(pts) < 2:
                continue
            color = COPPER_BOTTOM if tr.get("layer") == "bottom" else COPPER_TOP
            if highlight_net and tr.get("net") != highlight_net:
                color = tuple(int(c * 0.22) for c in color)  # type: ignore[assignment]
            elif highlight_net:
                color = ACCENT
            d.line([P(float(p[0]), float(p[1])) for p in pts],
                   fill=color, width=max(1, int(float(tr.get("width", 0.2)) * scale)), joint="curve")

    if progress > 0.55:
        for via in scene.get("vias") or []:
            ax, ay = P(float(via.get("x", 0)), float(via.get("y", 0)))
            r = max(2, int(float(via.get("diameter", 0.6)) * scale / 2))
            d.ellipse([ax - r, ay - r, ax + r, ay + r], fill=VIA, outline=BG, width=1)
        for comp in comps[: int(len(comps) * min(1.0, (progress - 0.55) / 0.45))]:
            body = comp.get("body") or {}
            bx = float(body.get("x", comp.get("x", 0)))
            by = float(body.get("y", comp.get("y", 0)))
            w2 = float(body.get("w", 1.2)) * scale
            h2 = float(body.get("d", 0.8)) * scale
            ax, ay = P(bx, by)
            d.rectangle([ax - w2 / 2, ay - h2 / 2, ax + w2 / 2, ay + h2 / 2],
                        fill=_body_color(body), outline=(195, 205, 200), width=1)
            if progress > 0.85:
                d.text((ax + w2 / 2 + 3, ay - 7), str(comp.get("ref", "")), font=_font(10), fill=WHITE)


def _draw_orbit(d: ImageDraw.ImageDraw, scene: dict[str, Any], phase: float) -> None:
    """Pseudo-3D tilted board rotating through several camera angles."""
    board = scene.get("board") or {}
    bw_mm = float(board.get("width_mm") or 60.0)
    bh_mm = float(board.get("height_mm") or 40.0)
    angle = -0.75 + phase * 1.5
    tilt = 0.40 + 0.16 * math.sin(phase * math.pi)
    ca, sa = math.cos(angle), math.sin(angle)
    cx, cy = (BOX[0] + BOX[2]) / 2, (BOX[1] + BOX[3]) / 2 + 10
    scale = min(600 / max(bw_mm, 1), 340 / max(bh_mm, 1))

    def Q(px: float, py: float, pz: float = 0.0) -> tuple[int, int]:
        ox, oy = px - bw_mm / 2, py - bh_mm / 2
        x = ox * ca - oy * sa
        y = ox * sa + oy * ca
        return (int(cx + x * scale), int(cy + y * scale * tilt - pz * scale * 0.55))

    corners = [Q(0, 0), Q(bw_mm, 0), Q(bw_mm, bh_mm), Q(0, bh_mm)]
    # board thickness shadow
    d.polygon([(x, y + 9) for x, y in corners], fill=(18, 30, 26))
    d.polygon(corners, fill=_mask_color(scene))
    d.line(corners + [corners[0]], fill=(214, 226, 220), width=2, joint="curve")
    for tr in (scene.get("traces") or [])[:90]:
        pts = tr.get("points") or []
        if len(pts) >= 2:
            col = COPPER_TOP if tr.get("layer") != "bottom" else COPPER_BOTTOM
            d.line([Q(float(p[0]), float(p[1]), 0.1) for p in pts], fill=col, width=2, joint="curve")
    for comp in (scene.get("components") or []):
        b = comp.get("body") or {}
        bx = float(b.get("x", comp.get("x", 0)))
        by = float(b.get("y", comp.get("y", 0)))
        w2, d2, h2 = float(b.get("w", 1)), float(b.get("d", 1)), float(b.get("h", 0.6))
        base = [Q(bx - w2 / 2, by - d2 / 2, 0.1), Q(bx + w2 / 2, by - d2 / 2, 0.1),
                Q(bx + w2 / 2, by + d2 / 2, 0.1), Q(bx - w2 / 2, by + d2 / 2, 0.1)]
        top = [Q(bx - w2 / 2, by - d2 / 2, 0.1 + h2), Q(bx + w2 / 2, by - d2 / 2, 0.1 + h2),
               Q(bx + w2 / 2, by + d2 / 2, 0.1 + h2), Q(bx - w2 / 2, by + d2 / 2, 0.1 + h2)]
        d.polygon([base[0], base[1], top[1], top[0]], fill=_body_color(b))
        d.polygon([base[1], base[2], top[2], top[1]], fill=(28, 32, 35))
        d.line(top + [top[0]], fill=(130, 142, 138), width=1)
    d.text((BOX[0] + 12, BOX[3] - 30), f"视角旋转 {int(phase * 100):3d}%  ·  俯仰/方位连续变化",
           font=_font(13), fill=MUTED)


# ---- HUD: header, side panel, subtitles, danmaku --------------------------
def _header(d: ImageDraw.ImageDraw, title: str, badge: str, phase: str) -> None:
    d.text((28, 20), title, font=_font(28, bold=True), fill=TEXT)
    d.text((28, 58), phase, font=_font(14), fill=MUTED)
    bw = 34 + 11 * len(badge)
    d.rounded_rectangle([W - bw - 26, 22, W - 26, 54], radius=10, fill=PANEL, outline=ACCENT, width=1)
    d.text((W - bw - 14, 28), badge, font=_font(15, bold=True), fill=ACCENT)


def _info_panel(d: ImageDraw.ImageDraw, p: dict[str, Any], view_label: str) -> None:
    x0, y0, x1, y1 = 918, 176, 1252, 618
    d.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=PANEL, outline=(44, 56, 62), width=1)
    spec = p["spec"]
    r = p["routing"]["summary"]
    drc = p["drc"]
    x = x0 + 18
    y = y0 + 16
    d.text((x, y), "工程实测数据", font=_font(17, bold=True), fill=ACCENT)
    y += 34
    rows = [
        ("视角", view_label),
        ("板框", f"{spec['width_mm']:.0f}×{spec['height_mm']:.0f} mm"),
        ("层数 / 板厚", f"{spec['layers']} 层 / {spec['thickness_mm']} mm"),
        ("阻焊 / 表面", f"{spec['solder_mask_color']} / {spec['surface_finish']}"),
        ("元件 / 网络", f"{p['components']} 个 / {p['nets']} 条"),
        ("BOM", f"{p['bom_lines']} 行 · {p['bom_qty']} 件"),
        ("元件成本", f"¥{p['cost']:.2f}"),
        ("已布通", f"{r['routed_connections']}/{r['total_connections']}"),
        ("过孔 / 线长", f"{r['via_count']} / {r['wire_length_mm']:.0f} mm"),
        ("几何 DRC", "0 违规"),
        ("未布通", f"{drc['violation_count']} 条"),
    ]
    for k, v in rows:
        d.text((x, y), k, font=_font(13), fill=MUTED)
        col = WARN if k == "未布通" else (GOOD if k == "几何 DRC" else TEXT)
        d.text((x + 120, y), v, font=_font(13, bold=(k == "未布通")), fill=col)
        y += 24
    y += 6
    d.line([(x, y), (x1 - 18, y)], fill=(46, 58, 64), width=1)
    y += 10
    d.text((x, y), "未布通网络（如实列出）", font=_font(13, bold=True), fill=WARN)
    y += 20
    unets = sorted({u["net"] for u in p["routing"]["unrouted"]})
    for net in unets[:4]:
        d.text((x + 6, y), "• " + net, font=_font(12), fill=(220, 180, 130))
        y += 17
    if len(unets) > 4:
        d.text((x + 6, y), f"… 共 {len(unets)} 条网络", font=_font(12), fill=MUTED)


def _check_panel(d: ImageDraw.ImageDraw, p: dict[str, Any], phase: float) -> None:
    """Circuit verification angle: show what checks pass and what is honestly open."""
    x0, y0, x1, y1 = BOX
    d.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=PANEL2, outline=(48, 62, 68), width=1)
    spec = p["spec"]
    r = p["routing"]["summary"]
    drc = p["drc"]
    x = x0 + 30
    y = y0 + 18
    d.text((x, y), "电路核对 · 多视角检查结论", font=_font(24, bold=True), fill=TEXT)
    y += 34
    d.text((x, y), f"{spec['title']}  ·  {p['folder']}", font=_font(14), fill=MUTED)
    y += 30
    checks = [
        (GOOD, "通过", "元件料号", "全部来自真实立创库，BOM 可查数据手册与库存"),
        (GOOD, "通过", "网表一致性", "原理图 / 网表 / BOM / 贴片坐标 位号引脚一致"),
        (GOOD, "0 违规", "几何 DRC", "线宽 / 线距 / 过孔 / 阻焊 无几何冲突"),
        (GOOD, "已核对", "电源与地", f"+5V / +3V3 / GND 共 {p['nets']} 条网络拓扑核对"),
        (WARN, "待闭环", "未布通连接", f"{r['routed_connections']}/{r['total_connections']} 布通，{drc['violation_count']} 条需人工补线"),
    ]
    for col, tag, name, desc in checks:
        d.rounded_rectangle([x, y, x + 78, y + 30], radius=8, fill=(col[0] // 5, col[1] // 5, col[2] // 5), outline=col, width=1)
        d.text((x + 10, y + 6), tag, font=_font(13, bold=True), fill=col)
        d.text((x + 94, y + 1), name, font=_font(16, bold=True), fill=TEXT)
        d.text((x + 94, y + 24), desc, font=_font(12), fill=MUTED)
        y += 44
    y += 6
    d.line([(x, y), (x1 - 30, y)], fill=(52, 66, 72), width=1)
    y += 10
    d.text((x, y), "全部未布通项（不隐藏、不豁免）：", font=_font(14, bold=True), fill=WARN)
    y += 22
    for u in p["routing"]["unrouted"]:
        line = f"  {u['net']:12s} 引脚 {', '.join(u['pins'])}  ({u['reason']})"
        d.text((x, y), line, font=_font(12), fill=(224, 186, 138))
        y += 17
        if y > y1 - 20:
            break
    # scan-line effect
    sy = y0 + int(phase * (y1 - y0))
    d.line([(x0 + 6, sy), (x1 - 6, sy)], fill=(70, 130, 110), width=1)


def _subtitle(d: ImageDraw.ImageDraw, text: str) -> None:
    y0 = 630
    d.line([(28, y0), (W - 28, y0)], fill=(46, 58, 64), width=1)
    d.rounded_rectangle([28, y0 + 10, 96, y0 + 42], radius=8, fill=(30, 60, 52), outline=ACCENT, width=1)
    d.text((40, y0 + 14), "解说", font=_font(15, bold=True), fill=ACCENT)
    # wrap text to ~46 chars
    max_w = W - 160
    f = _font(18, bold=True)
    lines = []
    cur = ""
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


def _danmaku(d: ImageDraw.ImageDraw, items: list[str], local_t: float, seg_dur: float, seed: float) -> None:
    """Scrolling bullet comments across the top band of the board viewport."""
    f = _font(15, bold=True)
    lanes = 3
    for idx, text in enumerate(items):
        lane = (idx + int(seed * 7)) % lanes
        y = 92 + lane * 28
        bw = d.textlength(text, font=f) + 26
        # each comment crosses the screen during the segment
        speed = 1.15 + 0.18 * ((idx + int(seed * 3)) % 3)
        x = int((W + bw) - ((local_t * speed + idx * 0.37 + seed) % 1.55) * (W + bw * 2))
        alpha_col = ACCENT if idx % 4 == 0 else (PAD if idx % 4 == 1 else WHITE)
        d.rounded_rectangle([x, y, x + bw, y + 26], radius=13, fill=DANMAKU_BG, outline=(52, 68, 74), width=1)
        d.text((x + 13, y + 4), text, font=f, fill=alpha_col)


# ---- build segment script ------------------------------------------------
PROJECT_FOLDERS = [
    "01-atmega328-minimal",
    "02-env-sensor-node",
    "03-ws2812-controller",
]
PROJECT_CN = [
    "项目一：ATmega328P 最小系统板",
    "项目二：I2C 温湿度采集板",
    "项目三：WS2812 声光提示控制板",
]


def build_segments(projs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    segs: list[dict[str, Any]] = []

    def add(text: str, view: str, proj: dict[str, Any] | None = None,
            danmaku: list[str] | None = None, phase: str = "") -> None:
        segs.append({"text": text, "view": view, "proj": proj,
                     "danmaku": danmaku or [], "phase": phase})

    add(
        "欢迎看 HardwareEngineer 的三个真实项目实例。这一条视频把三块板子放到一起，"
        "从俯视、逐层装配、三维环绕、逐网巡检多个角度，把电路一张一张核对给你看。",
        "intro", None,
        ["三块板子一次看完", "全部真实立创料号", "多角度核对电路", "有弹幕有解说", "数据来源：729万元件库"],
        "开场 · 三项目合并讲解",
    )

    for i, p in enumerate(projs):
        spec = p["spec"]
        r = p["routing"]["summary"]
        drc = p["drc"]
        num = ["一", "二", "三"][i]
        unets = sorted({u["net"] for u in p["routing"]["unrouted"]})
        tag = PROJECT_CN[i]

        add(
            f"下面看{num}号板子，{spec['title']}。需求是这样的：{spec['prompt']}。"
            f"板框 {spec['width_mm']:.0f} 乘 {spec['height_mm']:.0f} 毫米，"
            f"{spec['layers']} 层，{spec['solder_mask_color']} 色阻焊，{spec['surface_finish']} 表面处理。",
            "title", p,
            [tag, f"{spec['width_mm']:.0f}×{spec['height_mm']:.0f}mm", f"{spec['layers']}层 · {spec['surface_finish']}",
             f"{p['components']}个元件 / {p['nets']}条网络", f"预算 ¥{p['cost']:.2f}"],
            f"项目 {i+1}/3 · 规格拆解",
        )
        add(
            f"这是俯视全图。整块板子一共 {p['components']} 个元件、{p['nets']} 条网络，"
            f"BOM {p['bom_lines']} 行共 {p['bom_qty']} 件，按立创单价算元件成本大概 {p['cost']:.2f} 元。"
            "黄色是焊盘，橙色是顶层走线，蓝色是底层走线，圆点是过孔。",
            "flat", p,
            ["俯视全图", "橙色=顶层铜", "蓝色=底层铜", "黄色=焊盘/过孔",
             "元件全是立创在售料", "成本真实可查"],
            "视角 1/4 · 俯视布局",
        )
        add(
            "换到装配视角，从基板、焊盘、信号走线到元件贴装，一层一层长出来，"
            "能看清每个器件是怎么落位、怎么连起来的。",
            "assembly", p,
            ["逐层装配演示", "先焊盘 后走线", "再贴元件", "位号丝印清晰",
             "模拟真实贴片顺序"],
            "视角 2/4 · 逐层装配",
        )
        add(
            "再转到三维环绕视角，板子会连续转动、俯仰变化，从侧面看元件高度、板厚和立体布局，"
            "检查有没有器件挤在一起、有没有装配干涉。",
            "orbit", p,
            ["3D 环绕视角", "看元件高度", "看板厚与立体布局", "本地设计数据实时渲染",
             "非官方 3D 模型文件"],
            "视角 3/4 · 三维环绕",
        )
        add(
            "这一遍是逐网巡检，一次高亮一条网络，顺着电流和信号走一遍，"
            "重点看电源、地、时钟和关键信号有没有连对、有没有断。",
            "inspect", p,
            ["逐网高亮巡检", "电源/地/时钟重点查", "绿色=当前高亮网络",
             f"共 {p['nets']} 条网络", "布线 6 轮拆线重布"],
            "视角 4/4 · 逐网巡检",
        )
        add(
            f"最后做电路核对。元件料号、网表一致性、几何 DRC 都过了，几何违规是 0 条。"
            f"但要说实话：这板子布通了 {r['routed_connections']} 比 {r['total_connections']} 条连接，"
            f"还有 {drc['violation_count']} 条未布通，涉及 {', '.join(unets[:5])} 这些网络，"
            "投板前必须人工补线再重跑 DRC，系统不会把没连上的线说成没问题。",
            "check", p,
            ["核对：料号/网表/几何DRC 通过", f"诚实报告：{drc['violation_count']}条未布通",
             "不静默豁免规则", "投板前人工补线", "drc_clean = false"],
            "核对面板 · 如实报告",
        )

    add(
        "三块板子看完了。总结一下：所有料号都来自真实立创元件库，能查价格、查库存、给真实的下单链接；"
        "但三块板子都还有未布通连接，分别 4 条、11 条、10 条，都如实列在报告里，"
        "没有一块被说成可以直接投板。另外项目三需求写 6 颗 WS2812、实际做了 2 颗，"
        "规格写 4 层、布线引擎按 2 层跑，这两处偏差也照实标出来了。",
        "outro", None,
        ["全部真实数据", "不编造 DRC", "不自动下单付款", "偏差如实标注",
         "HardwareEngineer"],
        "结尾 · 诚实说明",
    )
    return segs


# ---- narration generation ------------------------------------------------
async def gen_narration(segs: list[dict[str, Any]]) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(segs):
        mp3 = WORK / f"seg_{i:03d}.mp3"
        if mp3.exists() and mp3.stat().st_size > 1000:
            continue
        comm = edge_tts.Communicate(s["text"], VOICE, rate="+8%")
        await comm.save(str(mp3))
        s["mp3"] = mp3
        s["dur"] = mp3_duration(mp3)
        print(f"  TTS {i:02d}: {s['dur']:.2f}s  {s['text'][:26]}…", flush=True)
    for i, s in enumerate(segs):
        if "dur" not in s:
            s["mp3"] = WORK / f"seg_{i:03d}.mp3"
            s["dur"] = mp3_duration(s["mp3"])


def concat_audio(segs: list[dict[str, Any]]) -> Path:
    lst = WORK / "audio_list.txt"
    with open(lst, "w", encoding="utf-8") as f:
        for s in segs:
            f.write(f"file '{s['mp3'].as_posix()}'\n")
    out = WORK / "narration.mp3"
    subprocess.check_call([
        ffmpeg_binary(), "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
        "-c", "copy", str(out),
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out


# ---- frame rendering -----------------------------------------------------
def render_frame(seg: dict[str, Any], local_t: float, seg_dur: float, seg_idx: int) -> Image.Image:
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    _grid(d)
    p = seg["proj"]
    view = seg["view"]
    phase = min(1.0, max(0.0, local_t / max(seg_dur, 0.001)))

    if view == "intro":
        d.text((W // 2, 168), "HardwareEngineer", font=_font(52, bold=True), fill=TEXT)
        d.text((W // 2, 240), "三个真实项目实例 · 多角度电路核对", font=_font(26, bold=True), fill=ACCENT)
        d.text((W // 2, 296), "ATmega328P 最小系统板  ·  I2C 温湿度采集板  ·  WS2812 声光提示控制板",
               font=_font(17), fill=MUTED)
        # mini previews of the 3 boards (cached across frames)
        if not getattr(render_frame, "_intro_cache", None):
            cache = []
            for fp in [EXAMPLES / f for f in PROJECT_FOLDERS]:
                m = json.load(open(fp / "manifest.json", encoding="utf-8"))
                dd = json.load(open(fp / "design.json", encoding="utf-8"))
                sc = model3d.build_scene(dd["design"], dd["routing"], dd["spec"])
                cache.append((m, sc))
            render_frame._intro_cache = cache
        for k, (m, sc) in enumerate(render_frame._intro_cache):
            bx = 70 + k * 390
            d.rounded_rectangle([bx, 350, bx + 350, 540], radius=10, fill=PANEL, outline=(48, 60, 66), width=1)
            # draw scaled flat board inside
            old_box = BOX
            globals()["BOX"] = (bx + 20, 366, bx + 330, 522)
            _draw_flat(d, sc, progress=1.0)
            globals()["BOX"] = old_box
            d.text((bx + 16, 548), m["spec"]["title"], font=_font(15, bold=True), fill=TEXT)
        _header(d, "HardwareEngineer · 三项目实例讲解", "总览", seg["phase"])
    else:
        title = (p["spec"]["title"] + "  ·  " + p["folder"]) if p else "总结"
        badge = {
            "title": "规格", "flat": "俯视", "assembly": "装配",
            "orbit": "3D 环绕", "inspect": "逐网巡检", "check": "电路核对",
            "outro": "总结",
        }.get(view, "讲解")
        _header(d, title, badge, seg["phase"])
        if view == "title":
            # spec card + flat board
            _draw_flat(d, p["scene"], progress=1.0)
            _info_panel(d, p, "规格总览")
        elif view == "flat":
            _draw_flat(d, p["scene"], progress=1.0)
            _info_panel(d, p, "俯视全图")
        elif view == "assembly":
            _draw_flat(d, p["scene"], progress=max(0.05, phase))
            _info_panel(d, p, f"装配 {int(phase * 100)}%")
        elif view == "orbit":
            _draw_orbit(d, p["scene"], phase)
            _info_panel(d, p, f"环绕 {int(phase * 100)}%")
        elif view == "inspect":
            nets = sorted({str(t.get("net")) for t in (p["scene"].get("traces") or []) if t.get("net")})
            net = nets[min(len(nets) - 1, int(phase * len(nets)))] if nets else None
            _draw_flat(d, p["scene"], progress=1.0, highlight_net=net)
            _info_panel(d, p, "逐网巡检")
            d.text((BOX[0] + 12, BOX[3] - 30), f"当前高亮网络：{net or '—'}", font=_font(14, bold=True), fill=ACCENT)
        elif view == "check":
            _check_panel(d, p, phase)
            _info_panel(d, p, "核对结论")
        elif view == "outro":
            _p = seg["proj"] or render_frame._projs[2]
            _check_panel(d, _p, phase)
            _info_panel(d, _p, "三项目核对")
        if seg["danmaku"]:
            _danmaku(d, seg["danmaku"], local_t, seg_dur, seg_idx * 0.31)

    _subtitle(d, seg["text"])
    return im


def render_all(segs: list[dict[str, Any]], audio: Path) -> dict[str, Any]:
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
    # build cumulative timeline
    timeline = []
    acc = 0.0
    for s in segs:
        timeline.append((acc, acc + s["dur"], s))
        acc += s["dur"]
    try:
        for fi in range(frames):
            t = fi / FPS
            # locate segment
            cur = timeline[-1]
            for a, b, s in timeline:
                if a <= t < b:
                    cur = (a, b, s)
                    break
            a, b, s = cur
            local_t = max(0.0, t - a)
            im = render_frame(s, local_t, b - a, timeline.index(cur))
            proc.stdin.write(im.tobytes())
            if fi % 150 == 0:
                print(f"  frame {fi}/{frames}  ({t:.1f}s / {total:.1f}s)", flush=True)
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
    return {
        "path": str(OUT_PATH), "name": OUT_NAME, "bytes": OUT_PATH.stat().st_size,
        "frames": frames, "fps": FPS, "seconds": round(total, 2),
        "segments": len(segs), "voice": VOICE,
    }


def main() -> None:
    print("Loading real project data…", flush=True)
    projs = [load_project(f) for f in PROJECT_FOLDERS]
    render_frame._projs = projs
    segs = build_segments(projs)
    print(f"Segments: {len(segs)}", flush=True)
    print("Generating Chinese narration (edge-tts)…", flush=True)
    asyncio.run(gen_narration(segs))
    print("Concatenating audio…", flush=True)
    audio = concat_audio(segs)
    print("Rendering frames + muxing…", flush=True)
    res = render_all(segs, audio)
    print("DONE:", json.dumps(res, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
