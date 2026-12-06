"""Full-screen green chip artwork for HardwareEngineer.

The whole terminal is tiled with chip packages: green solder-mask background, die, bond pads, package pins and traces.
Code-only (no image dependency) so the one-file EXE renders it anywhere.
"""

from __future__ import annotations

import shutil

RESET = "\033[0m"
BG = "\033[48;2;2;16;8m"
DIM = "\033[38;2;10;70;34m"
TRACE = "\033[38;2;35;210;105m"
PAD = "\033[38;2;235;205;80m"
TITLE = "\033[1;38;2;150;255;175m"
SUB = "\033[38;2;145;225;165m"


def render(width: int | None = None, height: int | None = None) -> str:
    size = shutil.get_terminal_size((100, 34))
    w = max(60, min(width or size.columns, 160))
    h = max(20, min(height or size.lines, 50))
    rows = [[f"{BG}{DIM} " for _ in range(w)] for _ in range(h)]

    cols, lines = 4, 3
    cell_w, cell_h = max(16, w // cols), max(6, h // lines)
    for cy in range(lines):
        for cx in range(cols):
            x0, y0 = cx * cell_w, cy * cell_h
            x1, y1 = min(w - 1, x0 + cell_w - 2), min(h - 1, y0 + cell_h - 2)
            for x in range(x0 + 1, x1):
                rows[y0][x] = f"{BG}{TRACE}─"
                rows[y1][x] = f"{BG}{TRACE}─"
            for y in range(y0 + 1, y1):
                rows[y][x0] = f"{BG}{TRACE}│"
                rows[y][x1] = f"{BG}{TRACE}│"
            for x in range(x0 + 2, x1 - 1, 3):
                rows[max(0, y0 - 1)][x] = f"{BG}{PAD}▣"
                rows[min(h - 1, y1 + 1)][x] = f"{BG}{PAD}▣"
            dx0, dx1 = x0 + cell_w // 3, x1 - cell_w // 3
            dy0, dy1 = y0 + cell_h // 3, y1 - cell_h // 3
            for y in range(dy0, dy1):
                for x in range(dx0, dx1):
                    rows[y][x] = f"{BG}{TRACE if (x + y) % 2 else DIM}░"
            for x in range(x0 + 1, x1):
                if (x + cy) % 2:
                    rows[min(h - 1, y1 - 1)][x] = f"{BG}{TRACE}═"

    for text, row, color in (("H A R D W A R E E N G I N E E R", h // 2 - 1, TITLE),
                             ("FULL-CHIP GREEN BACKGROUND · MULTI-AGENT · LOCAL RUNTIME", h // 2 + 1, SUB)):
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
