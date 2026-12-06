"""Dependency-free terminal UI helpers: colour, boxes, tables, badges and dashboards.

The renderer is deliberately small and defensive.  It works on the legacy Windows console (ANSI enabled through
``SetConsoleMode`` when possible), degrades to ASCII when the active code page cannot encode the box characters, and
turns all escapes off when output is redirected or ``NO_COLOR`` is set.  Machine-readable commands never go through
this module, so ``--json`` stays clean.
"""

from __future__ import annotations

import os
import shutil
import sys
import unicodedata
from typing import Any, Iterable, Sequence

# ---------------------------------------------------------------------------------------------------------------
# capability detection
# ---------------------------------------------------------------------------------------------------------------
_FORCE: bool | None = None
_UNICODE: bool | None = None
_WIDTH: int | None = None

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
ITALIC = "\x1b[3m"
UNDERLINE = "\x1b[4m"

FG = {
    "black": 30, "red": 31, "green": 32, "yellow": 33, "blue": 34, "magenta": 35, "cyan": 36,
    "white": 37, "gray": 90, "grey": 90, "bright_red": 91, "bright_green": 92, "bright_yellow": 93,
    "bright_blue": 94, "bright_magenta": 95, "bright_cyan": 96, "bright_white": 97,
}
HEX = {
    "accent": "#5EE7FF", "accent2": "#B388FF", "ok": "#57E389", "warn": "#FFD166", "err": "#FF6B6B",
    "info": "#79C0FF", "muted": "#8B949E", "ink": "#E6EDF3", "paper": "#0D1117", "line": "#30363D",
    "gold": "#FFB86C", "pink": "#FF79C6",
}


def _enable_windows_ansi() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        handle = ctypes.windll.kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:  # noqa: BLE001 - cosmetic only
        pass


def set_color(enabled: bool | None) -> None:
    """Force colour on/off (``None`` restores autodetection)."""
    global _FORCE
    _FORCE = enabled


def color_enabled(stream: Any | None = None) -> bool:
    if _FORCE is not None:
        return _FORCE
    env = os.environ.get("HW_AUDIT_COLOR", "").strip().lower()
    if env in ("0", "never", "off", "false", "no"):
        return False
    if env in ("1", "always", "on", "true", "yes"):
        return True
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    target = stream if stream is not None else sys.stdout
    try:
        if target.isatty():
            if os.name == "nt":
                _enable_windows_ansi()
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def unicode_ok(stream: Any | None = None) -> bool:
    global _UNICODE
    if _UNICODE is not None:
        return _UNICODE
    target = stream if stream is not None else sys.stdout
    encoding = (getattr(target, "encoding", None) or "utf-8").lower()
    if "utf" not in encoding:
        _UNICODE = False
        return False
    try:
        "▀▄█╭╮╰╯·→✓✗⚠".encode(encoding)
        _UNICODE = True
    except (LookupError, UnicodeEncodeError):
        _UNICODE = False
    return _UNICODE


def term_width(default: int = 100) -> int:
    global _WIDTH
    if _WIDTH:
        return _WIDTH
    return max(48, min(shutil.get_terminal_size((default, 30)).columns, 160))


def set_width(width: int | None) -> None:
    global _WIDTH
    _WIDTH = width


def _rgb(code: str) -> tuple[int, int, int]:
    code = code.lstrip("#")
    return int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16)


def fg256(hex_color: str) -> int:
    r, g, b = _rgb(hex_color)
    return 16 + 36 * round(r / 255 * 5) + 6 * round(g / 255 * 5) + round(b / 255 * 5)


def style(text: Any, color: str | None = None, *, bg: str | None = None, bold: bool = False,
          dim: bool = False, italic: bool = False, underline: bool = False, stream: Any | None = None) -> str:
    """Wrap text in ANSI styling; returns plain text when colour is unavailable."""
    raw = "" if text is None else str(text)
    if not color_enabled(stream):
        return raw
    codes: list[str] = []
    if bold:
        codes.append(BOLD)
    if dim:
        codes.append(DIM)
    if italic:
        codes.append(ITALIC)
    if underline:
        codes.append(UNDERLINE)
    if color:
        if color.startswith("#"):
            r, g, b = _rgb(color)
            codes.append(f"\x1b[38;2;{r};{g};{b}m")
        elif color in HEX:
            r, g, b = _rgb(HEX[color])
            codes.append(f"\x1b[38;2;{r};{g};{b}m")
        else:
            codes.append(f"\x1b[{FG.get(color, 37)}m")
    if bg:
        if bg.startswith("#"):
            r, g, b = _rgb(bg)
            codes.append(f"\x1b[48;2;{r};{g};{b}m")
        elif bg in HEX:
            r, g, b = _rgb(HEX[bg])
            codes.append(f"\x1b[48;2;{r};{g};{b}m")
        else:
            codes.append(f"\x1b[{FG.get(bg, 40) + 10}m")
    return "".join(codes) + raw + RESET


def strip_ansi(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "\x1b":
            j = text.find("m", i)
            if j >= 0:
                i = j + 1
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def width(text: str) -> int:
    """Display width, counting East-Asian wide/full-width characters as two cells."""
    total = 0
    for char in strip_ansi(str(text)):
        if unicodedata.combining(char):
            continue
        total += 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
    return total


def pad(text: Any, size: int, align: str = "left", fill: str = " ") -> str:
    raw = "" if text is None else str(text)
    space = max(0, size - width(raw))
    if align == "right":
        return fill * space + raw
    if align == "center":
        left = space // 2
        return fill * left + raw + fill * (space - left)
    return raw + fill * space


def truncate(text: Any, size: int, ellipsis: str = "…") -> str:
    raw = "" if text is None else str(text)
    if width(raw) <= size:
        return raw
    if size <= 1:
        return raw[:size]
    out = ""
    for char in raw:
        if width(out + char) > size - 1:
            break
        out += char
    return out + ellipsis


def join_width(parts: Sequence[str], sep: str = "  ") -> str:
    return sep.join(str(part) for part in parts)


# ---------------------------------------------------------------------------------------------------------------
# primitives
# ---------------------------------------------------------------------------------------------------------------
def _chars() -> dict[str, str]:
    if unicode_ok():
        return {"tl": "╭", "tr": "╮", "bl": "╰", "br": "╯", "h": "─", "v": "│", "dot": "·",
                "arrow": "→", "ok": "✓", "bad": "✗", "warn": "⚠", "bullet": "•", "bar": "█",
                "half": "░", "ell": "…"}
    return {"tl": "+", "tr": "+", "bl": "+", "br": "+", "h": "-", "v": "|", "dot": ".",
            "arrow": "->", "ok": "OK", "bad": "X", "warn": "!", "bullet": "*", "bar": "#",
            "half": ".", "ell": "..."}


CLASSIC = _chars()


def hr(char: str | None = None, *, size: int | None = None, color: str = "line") -> str:
    ch = char or CLASSIC["h"]
    return style(ch * (size or term_width()), color)


def banner(*, compact: bool = False, subtitle: str | None = None) -> str:
    """The product banner.  Uses a two-colour gradient computed per line."""
    logo = [
        " ██╗  ██╗██╗    ██╗    ▄▄▄  ██╗   ██╗██████╗ ██╗████████╗",
        " ██║  ██║██║    ██║   ██▀▀█ ██║   ██║██╔══██╗██║╚══██╔══╝",
        " ███████║██║ █╗ ██║  ██▀▀▀█ ██║   ██║██║  ██║██║   ██║   ",
        " ██╔══██║██║███╗██║  ██▄▄▄█ ██║   ██║██║  ██║██║   ██║   ",
        " ██║  ██║╚███╔███╔╝  ╚════╝ ╚██████╔╝██████╔╝██║   ██║   ",
    ]
    if not unicode_ok() or compact:
        logo = [
            "  H   H  W   W       A   U   U D D  I T T",
            "  H   H  W   W      A A  U   U D   D I  T ",
            "  HHHHH  W W W     AAAAA U   U D   D I  T ",
            "  H   H  WW WW     A   A U   U D   D I  T ",
            "  H   H  W   W     A   A  UUU  DDDD  I  T",
        ]
    lines: list[str] = []
    palette = ("#5EE7FF", "#71D7FF", "#8AC7FF", "#A3B8FF", "#B388FF")
    for index, line in enumerate(logo):
        lines.append(style(line, palette[min(index, len(palette) - 1)], bold=True))
    tagline = subtitle or "AI hardware engineer · EasyEDA Pro · terminal-native"
    lines.append("")
    lines.append("  " + style("HW-AUDIT", "#5EE7FF", bold=True) + style("  " + tagline, "muted"))
    lines.append("  " + style("audit · design · build · verify · repair · package", "grey", dim=True))
    return "\n".join(lines)


def badge(label: str, kind: str = "info") -> str:
    colors = {"ok": "ok", "warn": "warn", "err": "err", "error": "err", "info": "info",
              "muted": "muted", "accent": "accent", "gold": "gold"}
    color = colors.get(kind, "info")
    return style(f" {label} ", color, bold=True)


def dot(kind: str = "info") -> str:
    colors = {"ok": "ok", "warn": "warn", "err": "err", "info": "info", "muted": "muted"}
    return style("●", colors.get(kind, "info"))


def kv(key: str, value: Any, *, key_width: int = 18, color: str = "ink") -> str:
    return style(pad(key, key_width), "muted") + " " + style(value, color)


def box(title: str, lines: Iterable[str], *, max_width: int | None = None, color: str = "accent",
        padding: int = 1, subtitle: str | None = None) -> str:
    body = [str(line) for line in lines]
    content = max([0] + [width(line) for line in body] + [width(title) + 4, width(subtitle or "") + 2])
    total = min(max_width or term_width(), max(content + 2 + padding * 2, 40))
    inner = total - 2 - padding * 2
    chars = CLASSIC
    top_title = f" {style(title, color, bold=True)} "
    if subtitle:
        top_title += style(f"· {subtitle} ", "muted")
    top_fill = max(0, inner + padding * 2 - width(top_title))
    out = [style(chars["tl"] + chars["h"] * (padding) + top_title + chars["h"] * top_fill + chars["tr"], color)]
    for line in body:
        clipped = truncate(line, inner)
        out.append(style(chars["v"], color) + " " * padding + pad(clipped, inner) + " " * padding +
                   style(chars["v"], color))
    out.append(style(chars["bl"] + chars["h"] * (inner + padding * 2) + chars["br"], color))
    return "\n".join(out)


def panel(title: str, lines: Iterable[str], **kwargs: Any) -> None:
    print(box(title, lines, **kwargs))


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]], *, aligns: Sequence[str] | None = None,
          styles: Sequence[str | None] | None = None, max_width: int | None = None,
          show_header: bool = True, title: str | None = None) -> str:
    rows = [["" if cell is None else str(cell) for cell in row] for row in rows]
    if not rows and not show_header:
        return ""
    cols = len(headers)
    aligns = list(aligns or ["left"] * cols)
    styles = list(styles or [None] * cols)
    widths = [width(header) for header in headers]
    for row in rows:
        for index in range(min(cols, len(row))):
            widths[index] = max(widths[index], min(width(row[index]), 60))
    available = (max_width or term_width()) - 2
    while sum(widths) + (cols - 1) * 3 > available:
        widest = max(range(cols), key=lambda i: widths[i])
        if widths[widest] <= 6:
            break
        widths[widest] -= 2
    out: list[str] = []
    if title:
        out.append(style(title, "accent", bold=True))
    if show_header:
        header = "   ".join(style(pad(truncate(headers[i], widths[i]), widths[i], aligns[i]), "muted", bold=True)
                            for i in range(cols))
        out.append(header)
        out.append(style("─" * min(available, sum(widths) + (cols - 1) * 3), "line"))
    for row in rows:
        cells: list[str] = []
        for index in range(cols):
            value = row[index] if index < len(row) else ""
            text = pad(truncate(value, widths[index]), widths[index], aligns[index])
            cells.append(style(text, styles[index]))
        out.append("   ".join(cells).rstrip())
    return "\n".join(out)


def task_row(name: str, status: str, detail: str = "", *, name_width: int = 34) -> str:
    mark = {"ok": ("✓", "ok"), "pass": ("✓", "ok"), "warn": ("!", "warn"), "warning": ("!", "warn"),
            "fail": ("✗", "err"), "error": ("✗", "err"), "skip": ("·", "muted"),
            "pending": ("·", "muted")}.get(status, ("·", "muted"))
    icon = mark[0] if unicode_ok() else {"✓": "OK", "!": "!!", "✗": "XX"}.get(mark[0], "..")
    label = {"ok": "PASS", "pass": "PASS", "warn": "WARN", "warning": "WARN", "fail": "FAIL",
             "error": "FAIL", "skip": "SKIP", "pending": "WAIT"}.get(status, status.upper())
    return (style(pad(icon, 3), mark[1], bold=True) + style(pad(name, name_width), "ink") +
            style(pad(label, 6), mark[1], bold=True) + style(detail, "muted"))


def progress(value: float, total: float, *, size: int = 26, label: str = "") -> str:
    ratio = 0.0 if total <= 0 else max(0.0, min(1.0, value / total))
    filled = int(round(size * ratio))
    chars = CLASSIC
    bar = chars["bar"] * filled + chars["half"] * (size - filled)
    text = style(bar, "accent") + f" {ratio * 100:5.1f}%"
    return (style(label, "muted") + " " + text) if label else text


def section(title: str, *, color: str = "accent") -> str:
    return style("◆ ", color) + style(title, "ink", bold=True)


def info(message: Any) -> str:
    print(style("  " + str(message), "info"))
    return ""


def ok(message: Any) -> str:
    print(style("  " + ("✓ " if unicode_ok() else "OK ") + str(message), "ok"))
    return ""


def warn(message: Any) -> str:
    print(style("  " + ("⚠ " if unicode_ok() else "!! ") + str(message), "warn"))
    return ""


def error(message: Any) -> str:
    print(style("  " + ("✗ " if unicode_ok() else "XX ") + str(message), "err"), file=sys.stderr)
    return ""


def hint(message: Any) -> str:
    print(style("  " + ("→ " if unicode_ok() else "-> ") + str(message), "muted"))
    return ""


def rule(title: str = "", *, color: str = "line") -> None:
    if not title:
        print(style("─" * term_width(), color))
        return
    text = f" {title} "
    fill = max(0, term_width() - width(text) - 2)
    print(style("──", color) + style(text, "accent", bold=True) + style("─" * fill, color))


def severity_badge(severity: str) -> str:
    return badge(severity.upper(), {"error": "err", "warning": "warn", "info": "info"}.get(severity, "muted"))


__all__ = [
    "badge", "banner", "box", "color_enabled", "dot", "error", "fg256", "hint", "hr", "info", "join_width", "kv",
    "ok", "pad", "panel", "progress", "rule", "section", "set_color", "set_width", "severity_badge", "style",
    "table", "task_row", "term_width", "truncate", "unicode_ok", "warn", "width",
]
