"""Render a real PCB project into an MP4 video.

Frames are drawn with Pillow from the project's own scene data (board outline,
pads, traces, vias, component bodies) and piped to ffmpeg as raw RGB. No
external 3D renderer or network service is involved; the output is produced
entirely from the local design.

Styles
------
  assembly : board + pads + traces + components are revealed progressively,
             with a spec title card -- a "how this PCB is built" clip.
  orbit    : pseudo-3D tilted board rotating slowly, showing silkscreen,
             components and copper from a changing angle.
  inspect  : top-down layout with a per-net highlight that walks the nets,
             good for reviewing routing.
"""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFont

# ---- palette -------------------------------------------------------------
W, H = 960, 540
BG = (14, 18, 20)
PANEL = (22, 28, 31)
GRID = (34, 42, 46)
TEXT = (232, 236, 234)
MUTED = (138, 152, 150)
COPPER_TOP = (232, 130, 79)
COPPER_BOTTOM = (88, 168, 221)
PAD = (230, 192, 103)
VIA = (220, 180, 92)
ACCENT = (94, 214, 170)
WHITE = (245, 247, 246)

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
        "ffmpeg.exe",
    ]:
        if Path(p).exists():
            return p
    raise RuntimeError("未找到 ffmpeg，无法生成 PCB 视频")


def _board_metrics(scene: dict[str, Any]) -> dict[str, float]:
    board = scene.get("board") or {}
    return {
        "w": float(board.get("width_mm") or 60.0),
        "h": float(board.get("height_mm") or 40.0),
        "t": float(board.get("thickness_mm") or 1.6),
    }


def _mask_color(scene: dict[str, Any]) -> tuple[int, int, int]:
    board = scene.get("board") or {}
    hexv = str(board.get("solder_mask_hex") or "#1f6b43").lstrip("#")
    try:
        return (int(hexv[0:2], 16), int(hexv[2:4], 16), int(hexv[4:6], 16))
    except Exception:  # noqa: BLE001
        return (31, 107, 67)


def _draw_grid(draw: ImageDraw.ImageDraw, step: int = 40) -> None:
    for x in range(0, W, step):
        draw.line([(x, 0), (x, H)], fill=GRID, width=1)
    for y in range(0, H, step):
        draw.line([(0, y), (W, y)], fill=GRID, width=1)


def _header(draw: ImageDraw.ImageDraw, title: str, subtitle: str, badge: str) -> None:
    draw.text((28, 18), title, font=_font(26, bold=True), fill=TEXT)
    draw.text((28, 54), subtitle, font=_font(13), fill=MUTED)
    bw = 26 + 9 * len(badge)
    draw.rounded_rectangle([W - bw - 26, 22, W - 26, 52], radius=10, fill=PANEL, outline=ACCENT, width=1)
    draw.text((W - bw - 16, 28), badge, font=_font(14, bold=True), fill=ACCENT)


def _footer(draw: ImageDraw.ImageDraw, text: str) -> None:
    draw.line([(28, H - 42), (W - 28, H - 42)], fill=(46, 56, 60), width=1)
    draw.text((28, H - 34), text, font=_font(12), fill=MUTED)


def _body_color(body: dict[str, Any]) -> tuple[int, int, int]:
    col = str(body.get("color") or "").strip()
    if col.startswith("#") and len(col) >= 7:
        try:
            return (int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16))
        except Exception:  # noqa: BLE001
            pass
    return (32, 35, 38)


def _draw_board_flat(draw: ImageDraw.ImageDraw, scene: dict[str, Any], box: tuple[int, int, int, int],
                     *, progress: float = 1.0, highlight_net: str | None = None) -> None:
    """Top-down board render inside box (x0,y0,x1,y1)."""
    x0, y0, x1, y1 = box
    m = _board_metrics(scene)
    bw, bh = x1 - x0, y1 - y0
    scale = min(bw / max(m["w"], 1), bh / max(m["h"], 1)) * 0.92
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2

    def P(px: float, py: float) -> tuple[int, int]:
        return (int(cx + (px - m["w"] / 2) * scale), int(cy + (py - m["h"] / 2) * scale))

    draw.rectangle([P(0, 0), P(m["w"], m["h"])], fill=_mask_color(scene), outline=(210, 220, 214), width=2)
    for hole in scene.get("holes") or []:
        hx, hy = float(hole.get("x", 0)), float(hole.get("y", 0))
        r = max(2, int(float(hole.get("d", 3.2)) / 2 * scale))
        ax, ay = P(hx, hy)
        draw.ellipse([ax - r, ay - r, ax + r, ay + r], fill=BG, outline=(150, 160, 156), width=1)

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
            draw.rectangle([ax - pw, ay - ph, ax + pw, ay + ph], fill=PAD)

    if progress > 0.3:
        traces = list(scene.get("traces") or [])
        n_show = int(len(traces) * min(1.0, (progress - 0.3) / 0.4))
        for tr in traces[:n_show]:
            pts = tr.get("points") or []
            if len(pts) < 2:
                continue
            color = COPPER_BOTTOM if tr.get("layer") == "bottom" else COPPER_TOP
            if highlight_net and tr.get("net") != highlight_net:
                color = tuple(int(c * 0.3) for c in color)  # type: ignore[assignment]
            draw.line([P(float(p[0]), float(p[1])) for p in pts], fill=color,
                      width=max(1, int(float(tr.get("width", 0.2)) * scale)), joint="curve")

    if progress > 0.55:
        for via in scene.get("vias") or []:
            ax, ay = P(float(via.get("x", 0)), float(via.get("y", 0)))
            r = max(2, int(float(via.get("diameter", 0.6)) * scale / 2))
            draw.ellipse([ax - r, ay - r, ax + r, ay + r], fill=VIA, outline=BG, width=1)
        for comp in comps[: int(len(comps) * min(1.0, (progress - 0.55) / 0.45))]:
            body = comp.get("body") or {}
            bx = float(body.get("x", comp.get("x", 0)))
            by = float(body.get("y", comp.get("y", 0)))
            w2 = float(body.get("w", 1.2)) * scale
            h2 = float(body.get("d", 0.8)) * scale
            ax, ay = P(bx, by)
            draw.rectangle([ax - w2 / 2, ay - h2 / 2, ax + w2 / 2, ay + h2 / 2],
                           fill=_body_color(body), outline=(190, 200, 196), width=1)
            if progress > 0.85:
                draw.text((ax + w2 / 2 + 4, ay - 6), str(comp.get("ref", "")), font=_font(10), fill=WHITE)


# ---- style renderers -----------------------------------------------------


def _render_assembly(scene: dict[str, Any], title: str, subtitle: str, frames: int) -> Iterable[Image.Image]:
    st = scene.get("stats") or {}
    for i in range(frames):
        progress = i / max(1, frames - 1)
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        _draw_grid(d)
        _header(d, title, subtitle, "装配演示 · ASSEMBLY")
        _draw_board_flat(d, scene, (150, 96, 810, 466), progress=progress)
        phase = "基板与焊盘" if progress < 0.35 else ("信号走线" if progress < 0.7 else "元件贴装")
        d.text((28, 474), f"阶段：{phase}", font=_font(14, bold=True), fill=ACCENT)
        _footer(d, f"{int(progress*100):3d}%  ·  {st.get('components',0)} 元件  ·  {st.get('pads',0)} 焊盘  ·  "
                   f"{st.get('traces',0)} 走线  ·  {st.get('vias',0)} 过孔")
        yield im


def _render_inspect(scene: dict[str, Any], title: str, subtitle: str, frames: int) -> Iterable[Image.Image]:
    nets = sorted({str(t.get("net")) for t in (scene.get("traces") or []) if t.get("net")})
    n = max(1, len(nets))
    for i in range(frames):
        progress = i / max(1, frames - 1)
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        _draw_grid(d)
        net = nets[min(n - 1, int(progress * n))] if nets else None
        _header(d, title, subtitle, "布线巡检 · INSPECT")
        _draw_board_flat(d, scene, (150, 96, 810, 466), progress=1.0, highlight_net=net)
        d.text((28, 474), f"高亮网络：{net or '—'}", font=_font(14, bold=True), fill=ACCENT)
        _footer(d, f"网络 {min(n, int(progress*n)+1)}/{n}  ·  逐网布线检查  ·  嘉立创硬件开发 Agent Console")
        yield im


def _render_orbit(scene: dict[str, Any], title: str, subtitle: str, frames: int) -> Iterable[Image.Image]:
    m = _board_metrics(scene)
    for i in range(frames):
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)
        _draw_grid(d)
        phase = i / max(1, frames - 1)
        angle = -0.45 + phase * 0.9
        ca, sa = math.cos(angle), math.sin(angle)
        cx, cy = W / 2, H / 2 + 18
        scale = min(560 / max(m["w"], 1), 300 / max(m["h"], 1))

        def Q(px: float, py: float, pz: float = 0.0) -> tuple[int, int]:
            ox, oy = px - m["w"] / 2, py - m["h"] / 2
            x = ox * ca - oy * sa
            y = ox * sa + oy * ca
            return (int(cx + x * scale), int(cy + y * scale * 0.46 - pz * scale * 0.55))

        corners = [Q(0, 0), Q(m["w"], 0), Q(m["w"], m["h"]), Q(0, m["h"])]
        d.polygon(corners, fill=_mask_color(scene))
        d.line(corners + [corners[0]], fill=(212, 222, 216), width=2, joint="curve")
        for tr in (scene.get("traces") or [])[:70]:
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
            d.polygon([base[0], base[1], top[1], top[0]], fill=(42, 46, 49))
            d.polygon([base[1], base[2], top[2], top[1]], fill=(30, 34, 37))
            d.line(top + [top[0]], fill=(120, 130, 126), width=1)
        _header(d, title, subtitle, "3D 预览 · ORBIT")
        _footer(d, f"视角 {int(phase*100):3d}%  ·  本地设计数据实时渲染  ·  非官方 3D 模型文件")
        yield im


_RENDERERS = {"assembly": _render_assembly, "inspect": _render_inspect, "orbit": _render_orbit}


def render_video(proj: dict[str, Any], *, style: str = "assembly", seconds: float = 6.0,
                 fps: int = 15, out_path: str | Path | None = None) -> dict[str, Any]:
    """Render ``proj`` to an MP4 file; return metadata including path and bytes."""
    scene = proj.get("scene") or {}
    if not scene:
        raise RuntimeError("项目缺少 3D 场景数据，无法生成视频")
    if style not in _RENDERERS:
        raise ValueError(f"未知的视频风格：{style}")
    seconds = max(1.0, min(30.0, float(seconds)))
    fps = max(5, min(30, int(fps)))
    frames = max(2, int(seconds * fps))

    spec = proj.get("spec") or {}
    summary = proj.get("summary") or {}
    title = str(spec.get("title") or summary.get("title") or "PCB 工程")
    board = scene.get("board") or {}
    subtitle = (f"{board.get('width_mm','—')}×{board.get('height_mm','—')} mm · "
                f"{board.get('layers','—')} 层 · {board.get('solder_mask_color','—')}阻焊 · "
                f"{scene.get('stats',{}).get('components','—')} 元件")

    if out_path is None:
        data_dir = Path(__file__).resolve().parents[2] / "data" / "studio" / "videos"
        data_dir.mkdir(parents=True, exist_ok=True)
        out_path = data_dir / f"{proj.get('id','pcb')}_{style}.mp4"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    ff = ffmpeg_binary()
    cmd = [
        ff, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
        "-r", str(fps), "-i", "-", "-an", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for frame in _RENDERERS[style](scene, title, subtitle, frames):
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        code = proc.wait()
    except Exception:
        proc.kill()
        raise
    if code != 0:
        raise RuntimeError(f"ffmpeg 生成视频失败（code {code}）：{err[-400:]}")
    return {
        "style": style, "path": str(out_path), "name": out_path.name,
        "bytes": out_path.stat().st_size, "frames": frames, "fps": fps,
        "seconds": round(frames / fps, 2), "title": title,
        "attribution": "本地设计数据实时渲染 · 非官方 3D 模型文件",
    }
