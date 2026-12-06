"""Full-screen chip artwork for the HardwareEngineer CLI.

The terminal is the UI here: a wafer/die grid with bond pads and a central SoC, tinted with 24-bit ANSI colour.  It is
deliberately code-only (no image dependency) so the one-file EXE can render it anywhere.
"""

from __future__ import annotations

import shutil

RESET = "\033[0m"
BG = "\033[48;2;3;12;6m"
DIM = "\033[38;2;12;64;32m"
TRACE = "\033[38;2;40;220;110m"
PAD = "\033[38;2;240;210;90m"
TITLE = "\033[1;38;2;150;255;175m"
SUB = "\033[38;2;150;220;170m"


def _fit(text: str, width: int) -> str:
    return text[:width].ljust(width)


def render(width: int | None = None, height: int | None = None) -> str:
    size = shutil.get_terminal_size((100, 34))
    w = max(60, min(width or size.columns, 140))
    h = max(20, min(height or size.lines, 44))
    rows = [[f"{BG}{DIM} " for _ in range(w)] for _ in range(h)]
    # die / package outline
    left, right = w // 5, w - w // 5
    top, bottom = h // 5, h - h // 5
    for x in range(left, right):
        rows[top][x] = f"{BG}{TRACE}═"
        rows[bottom][x] = f"{BG}{TRACE}═"
    for y in range(top, bottom):
        rows[y][left] = f"{BG}{TRACE}║"
        rows[y][right] = f"{BG}{TRACE}║"
    for y in range(top + 2, bottom - 1, 3):
        for x in range(2, left - 1):
            if (x + y) % 4:
                rows[y][x] = f"{BG}{TRACE}─"
        for x in range(right + 2, w - 2):
            if (x + y) % 4:
                rows[y][x] = f"{BG}{TRACE}─"
    for x in range(left + 3, right - 2, 4):
        rows[top - 1][x] = f"{BG}{PAD}▣"
        rows[bottom + 1][x] = f"{BG}{PAD}▣"
    # central SoC / die
    cx, cy = w // 2, h // 2
    for y in range(cy - 4, cy + 5):
        for x in range(cx - 13, cx + 14):
            rows[y][x] = f"{BG}{TRACE if (x + y) % 2 else DIM}{'▒' if abs(x - cx) > 10 or abs(y - cy) > 3 else '▓'}"
    for text, row, color in (("H A R D W A R E E N G I N E E R", cy - 1, TITLE),
                             ("MULTI-AGENT  HARDWARE  ENGINEER", cy + 1, SUB),
                             ("chip background · API-key models · JLC MCP", cy + 2, SUB)):
        start = max(0, (w - len(text)) // 2)
        for index, char in enumerate(text):
            if 0 <= start + index < w:
                rows[row][start + index] = f"{BG}{color}{char}"
    return "\n".join("".join(row) + RESET for row in rows)


def splash() -> None:
    print("\033[?25l\033[2J\033[H", end="")
    print(render())
    print(RESET + "\033[?25h", end="")


__all__ = ["render", "splash"]
