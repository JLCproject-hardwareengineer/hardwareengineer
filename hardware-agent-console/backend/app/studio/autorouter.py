"""Grid-based two-layer PCB autorouter (multi-source A* + Prim trees).

The board is rasterised onto a regular grid (0.25 mm by default) with two
signal layers, F.Cu (top, layer 0) and B.Cu (bottom, layer 1).  Every grid cell
carries three fields per layer:

``hard``       0 = empty, net id = copper of that net, -1 = permanently blocked
               (board edge keep-out, mounting holes, mechanical pads).
``halo``       0 = free, net id = clearance corridor that only that net may
               use, -2 = contested corridor (blocked for every net),
               -3 = corridor around mechanical (no-net) pads.
``via_block``  0 = a via centre may be placed here, -1 = banned for everyone,
               net id = only a via of that net may be placed here.

A cell is passable for net ``n`` when ``hard == n`` or
(``hard == 0`` and ``halo in (0, n)``).  A via at cell ``k`` is allowed for net
``n`` when both layers' ``via_block[k]`` values are 0 or n.  Copper is committed
incrementally: each new copper cell updates the corridor halo and the via
keep-out maps, so later nets see every earlier route in O(1) array lookups.

Each net is routed Prim-style: copper islands (starting with single pins) are
merged two at a time with a multi-source A* search between their cell sets.
"""

from __future__ import annotations

import heapq
import math
import random
import time
from typing import Any

from .layers import all_layer_names, build_stackup, layer_count, layer_label, layer_name, normalize_layers

INF = float("inf")

# Differential pair net-name candidates: partners are routed adjacently so their
# corridors and layer transitions stay physically close (length/skew reporting).
DIFF_PAIR_CANDIDATES: tuple[tuple[str, str], ...] = (
    ("USB_DP", "USB_DM"),
    ("USB_DP_MCU", "USB_DM_MCU"),
    ("CAN_H", "CAN_L"),
    ("RS485_A", "RS485_B"),
    ("ETH_TXP", "ETH_TXN"),
    ("ETH_RXP", "ETH_RXN"),
)


def _group_diff_pairs(order: list[dict[str, Any]]) -> list[dict[str, Any]]:
    arr = list(order)
    pos = {str(n.get("name") or ""): i for i, n in enumerate(arr)}
    for a_name, b_name in DIFF_PAIR_CANDIDATES:
        if a_name not in pos or b_name not in pos:
            continue
        ia, ib = pos[a_name], pos[b_name]
        if abs(ia - ib) <= 1:
            continue
        later_idx = max(ia, ib)
        earlier_idx = min(ia, ib)
        item = arr.pop(later_idx)
        arr.insert(earlier_idx + 1, item)
        pos = {str(n.get("name") or ""): i for i, n in enumerate(arr)}
    return arr


def _fanout_order(design: dict[str, Any]) -> list[dict[str, Any]]:
    """MCU fanout-escape order: nets terminating on the main MCU route before peripheral-only nets.

    Routing long peripheral-to-peripheral nets first creates copper fences around
    fine-pitch MCU packages; giving MCU incident nets first claim on radial escape
    lanes raises fine-pitch fanout completion substantially.
    """
    nets = design["nets"]
    mcu_refs = {c["ref"] for c in design.get("components") or [] if str(c.get("role") or "").startswith("mcu_")}
    comp_pos = {c["ref"]: (float(c["x"]), float(c["y"])) for c in design["components"]}

    def on_mcu(n: dict[str, Any]) -> bool:
        return any(p["ref"] in mcu_refs for p in n.get("pins") or [])

    power = [n for n in nets if n.get("class") == "power"]
    power.sort(key=lambda n: ({"GND": 0, "+5V": 1, "+3V3": 2}.get(n["name"], 9), -len(n["pins"]), n["name"]))
    mcu_sig = [n for n in nets if n.get("class") != "power" and on_mcu(n)]
    other_sig = [n for n in nets if n.get("class") != "power" and not on_mcu(n)]
    mcu_sig.sort(key=lambda n: (_net_span(n, comp_pos), len(n["pins"]), n["name"]))
    other_sig.sort(key=lambda n: (_net_span(n, comp_pos), len(n["pins"]), n["name"]))
    return _group_diff_pairs(power + mcu_sig + other_sig)

# Routing strategy profiles.  ``heuristic`` > 1 is weighted A* (faster, slightly
# sub-optimal); ``turn_cost`` enables the orientation-aware 3-state A*;
# ``dir_bias`` prefers horizontal copper on even layers and vertical copper on
# odd layers (a Manhattan layer assignment); ``restarts`` adds shuffled net
# orders; ``rip_up`` is the failed-net rip-up budget; ``order_search`` is the
# net-order optimisation budget; ``optimizer`` selects the metaheuristic
# (anneal / evolution / tabu / aco / rl / ils / swarm / beam); ``negotiate`` runs
# history-penalty congestion negotiation rounds (PathFinder-style).
STRATEGY_PROFILES: dict[str, dict[str, Any]] = {
    "fast": {
        "via_cost": 12.0, "turn_cost": 0, "dir_bias": 0, "heuristic": 1.25,
        "restarts": 0, "rip_up": 2, "order_search": 0, "optimizer": "none",
        "negotiate": 0, "prefer": "short", "budget_ms": 0, "key_mode": "default",
        "label": "A* 加权快速",
    },
    "balanced": {
        "via_cost": 8.0, "turn_cost": 0, "dir_bias": 0, "heuristic": 1.12,
        "restarts": 4, "rip_up": 3, "order_search": 0, "optimizer": "none",
        "negotiate": 0, "prefer": "short", "budget_ms": 0, "key_mode": "default",
        "label": "A* + 多起点重启",
    },
    "quality": {
        "via_cost": 7.0, "turn_cost": 0, "dir_bias": 0, "heuristic": 1.0,
        "restarts": 6, "rip_up": 4, "order_search": 2, "optimizer": "anneal",
        "negotiate": 0, "prefer": "short", "budget_ms": 45000, "key_mode": "default",
        "label": "A* + 阻挡感知拆线重布 + 退火排序",
    },
    "dense": {
        "via_cost": 5.0, "turn_cost": 1, "dir_bias": 0, "heuristic": 1.05,
        "restarts": 4, "rip_up": 4, "order_search": 2, "optimizer": "anneal",
        "negotiate": 0, "prefer": "short", "budget_ms": 45000, "key_mode": "default",
        "label": "3 态转向 A* + 低过孔代价",
    },
    "lowvia": {
        "via_cost": 30.0, "turn_cost": 0, "dir_bias": 2, "heuristic": 1.1,
        "restarts": 5, "rip_up": 4, "order_search": 2, "optimizer": "anneal",
        "negotiate": 0, "prefer": "short", "budget_ms": 45000, "key_mode": "via",
        "label": "转向/层偏好 A* + 过孔最少化",
    },
    "length": {
        "via_cost": 7.0, "turn_cost": 0, "dir_bias": 0, "heuristic": 1.05,
        "restarts": 6, "rip_up": 3, "order_search": 3, "optimizer": "anneal",
        "negotiate": 0, "prefer": "long", "budget_ms": 45000, "key_mode": "length",
        "label": "A* + 线长优先退火排序",
    },
    "extreme": {
        "via_cost": 6.0, "turn_cost": 2, "dir_bias": 1, "heuristic": 1.0,
        "restarts": 8, "rip_up": 6, "order_search": 4, "optimizer": "anneal",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 60000, "key_mode": "default",
        "label": "3 态转向 A* + 阻挡感知重布 + 模拟退火排序",
    },
    "power": {
        "via_cost": 7.0, "turn_cost": 1, "dir_bias": 0, "heuristic": 1.08,
        "restarts": 4, "rip_up": 4, "order_search": 2, "optimizer": "anneal",
        "negotiate": 0, "prefer": "power", "budget_ms": 45000, "key_mode": "default",
        "label": "电源优先 + 3 态转向 A* + 退火排序",
    },
    "manhattan": {
        "via_cost": 9.0, "turn_cost": 1, "dir_bias": 3, "heuristic": 1.05,
        "restarts": 5, "rip_up": 3, "order_search": 2, "optimizer": "anneal",
        "negotiate": 0, "prefer": "short", "budget_ms": 45000, "key_mode": "default",
        "label": "曼哈顿层偏好（横/纵交替）+ 3 态转向 A*",
    },
    "lowbend": {
        "via_cost": 8.0, "turn_cost": 5, "dir_bias": 1, "heuristic": 1.02,
        "restarts": 5, "rip_up": 3, "order_search": 2, "optimizer": "anneal",
        "negotiate": 0, "prefer": "short", "budget_ms": 45000, "key_mode": "bend",
        "label": "最少拐角（高转向罚分 3 态 A*）+ 退火排序",
    },
    "negotiated": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.05,
        "restarts": 4, "rip_up": 4, "order_search": 2, "optimizer": "anneal",
        "negotiate": 5, "prefer": "short", "budget_ms": 50000, "key_mode": "default",
        "label": "协商拥塞（历史惩罚）+ 3 态转向 A* + 退火排序",
    },
    "evolution": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.02,
        "restarts": 6, "rip_up": 4, "order_search": 6, "optimizer": "evolution",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 55000, "key_mode": "default",
        "label": "遗传进化排序（交叉/变异/精英）+ 3 态转向 A*",
    },
    "tabu": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.03,
        "restarts": 5, "rip_up": 4, "order_search": 5, "optimizer": "tabu",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 50000, "key_mode": "default",
        "label": "禁忌搜索排序（禁忌表/特赦）+ 3 态转向 A*",
    },
    "aco": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.03,
        "restarts": 4, "rip_up": 4, "order_search": 6, "optimizer": "aco",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 50000, "key_mode": "default",
        "label": "蚁群信息素排序（ACO）+ 3 态转向 A*",
    },
    "rl": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.03,
        "restarts": 4, "rip_up": 4, "order_search": 8, "optimizer": "rl",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 55000, "key_mode": "default",
        "label": "Q-Learning 强化学习排序 + 3 态转向 A*",
    },
    "ils": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.02,
        "restarts": 4, "rip_up": 4, "order_search": 5, "optimizer": "ils",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 55000, "key_mode": "default",
        "label": "迭代局部搜索排序（ILS）+ 3 态转向 A*",
    },
    "swarm": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.03,
        "restarts": 4, "rip_up": 4, "order_search": 6, "optimizer": "swarm",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 50000, "key_mode": "default",
        "label": "粒子群排序（PSO）+ 3 态转向 A*",
    },
    "beam": {
        "via_cost": 6.5, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.02,
        "restarts": 4, "rip_up": 4, "order_search": 4, "optimizer": "beam",
        "negotiate": 0, "prefer": "hybrid", "budget_ms": 50000, "key_mode": "default",
        "label": "束搜索排序（Beam Search）+ 3 态转向 A*",
    },
    "hybrid": {
        "via_cost": 6.0, "turn_cost": 1, "dir_bias": 1, "heuristic": 1.02,
        "restarts": 5, "rip_up": 5, "order_search": 6, "optimizer": "evolution",
        "negotiate": 4, "prefer": "hybrid", "budget_ms": 65000, "key_mode": "default",
        "label": "协商拥塞 + 遗传进化排序 + 3 态转向 A*",
    },
}


def _profile(strategy: str) -> dict[str, Any]:
    return STRATEGY_PROFILES.get(strategy, STRATEGY_PROFILES["balanced"])


# ---------------------------------------------------------------------------
# Small grid helpers
# ---------------------------------------------------------------------------


def _mark_halo_cells(halo: list[int], nx: int, ny: int, i: int, j: int, off: Any, owner: int) -> None:
    """Stamp an ownership corridor around (i, j); conflicting owners turn -2."""
    for dj, dis in off:
        jj = j + dj
        if jj < 0 or jj >= ny:
            continue
        row = jj * nx
        for di in dis:
            ii = i + di
            if 0 <= ii < nx:
                kk = row + ii
                hv = halo[kk]
                if hv == 0:
                    halo[kk] = owner
                elif hv != owner and hv != -2:
                    halo[kk] = -2


def _mark_vban_cells(vb: list[int], nx: int, ny: int, i: int, j: int, off: Any, owner: int) -> None:
    """Record which net's copper blocks a via centre inside this footprint.

    A cell touched by copper of two different nets becomes ``-2`` (no net may
    place a via there); copper of a single net returns its id (only that net
    may place a via); ``-1`` is a hard ban for everyone.
    """
    for dj, dis in off:
        jj = j + dj
        if jj < 0 or jj >= ny:
            continue
        row = jj * nx
        for di in dis:
            ii = i + di
            if 0 <= ii < nx:
                kk = row + ii
                cur = vb[kk]
                if cur == 0:
                    vb[kk] = owner
                elif cur != owner and cur != -1 and cur != -2:
                    vb[kk] = -2


def _mark_vban_all(vb: list[int], nx: int, ny: int, i: int, j: int, off: Any) -> None:
    """Ban all via centres inside this footprint (via-to-via spacing)."""
    for dj, dis in off:
        jj = j + dj
        if jj < 0 or jj >= ny:
            continue
        row = jj * nx
        for di in dis:
            ii = i + di
            if 0 <= ii < nx:
                vb[row + ii] = -1


class _Board:
    def __init__(self, design: dict[str, Any], spec: dict[str, Any], strategy: str) -> None:
        self.design = design
        self.spec = spec
        self.strategy = strategy
        self.g = max(0.1, min(1.0, float(spec.get("grid_mm") or 0.25)))
        W = spec.get("actual_width_mm") or spec.get("width_mm") or 60.0
        H = spec.get("actual_height_mm") or spec.get("height_mm") or 40.0
        self.W, self.H = float(W), float(H)
        self.clear = max(0.08, float(spec.get("min_clearance_mm") or 0.2))
        self.sig_w = float(spec.get("signal_width_mm") or 0.2)
        self.pwr_w = float(spec.get("power_width_mm") or 0.3)
        self.max_w = max(self.sig_w, self.pwr_w)
        self.via_d = float(spec.get("via_diameter_mm") or 0.6)
        self.via_drill = float(spec.get("via_drill_mm") or 0.3)
        self.edge_clr = float(spec.get("edge_clearance_mm") or 0.5)
        self.nx = int(round(self.W / self.g)) + 1
        self.ny = int(round(self.H / self.g)) + 1
        self.N = self.nx * self.ny
        # Corridor halo is kept per routed-width class: a fine 0.2 mm signal can
        # squeeze where a 0.3 mm power trace may not, so fine-pitch pads keep
        # their escape lanes.
        widths = [self.sig_w]
        if abs(self.pwr_w - self.sig_w) > 1e-6:
            widths.append(self.pwr_w)
        self.class_widths = tuple(widths)
        self.n_cls = len(self.class_widths)
        self.layers = layer_count(spec)
        self.hard = [[0] * self.N for _ in range(self.layers)]
        self.halo = [[[0] * self.N for _ in range(self.layers)] for _ in range(self.n_cls)]
        # Through-hole vias span every copper layer, so a single combined
        # via keep-out map per cell is sufficient.
        self.via_block = [0] * self.N
        # Per-state congestion history penalty (layer * N + cell), used by the
        # negotiated-congestion strategy.
        self.penalty = [0] * (self.layers * self.N)
        self.eps = 1e-4
        prof = _profile(strategy)
        self.via_cost_cells = float(prof["via_cost"])
        self.turn_cost = int(prof["turn_cost"])
        self.dir_bias = int(prof["dir_bias"])
        self.heuristic_w = float(prof["heuristic"])
        self.collect_blockers = False
        self._off_cache: dict[float, tuple[tuple[int, tuple[int, ...]], ...]] = {}

    # -- geometry parameters ---------------------------------------------------
    def cls_for_width(self, width: float) -> int:
        for c, w in enumerate(self.class_widths):
            if width <= w + 1e-6:
                return c
        return self.n_cls - 1

    def halo_radius_mm(self, copper_w: float, cls: int) -> float:
        return copper_w / 2.0 + self.clear + self.class_widths[cls] / 2.0 + self.eps

    def via_halo_mm(self, cls: int) -> float:
        return self.via_d / 2.0 + self.clear + self.class_widths[cls] / 2.0 + self.eps

    def vban_radius_mm(self, width: float) -> float:
        return self.via_d / 2.0 + width / 2.0 + self.clear + self.eps

    def via_ban_all_mm(self) -> float:
        return self.via_d + self.clear + self.eps

    def offsets(self, mm: float) -> tuple[tuple[int, tuple[int, ...]], ...]:
        """Cached grid offsets (grouped by dj) covering a disc of radius ``mm``."""
        key = round(mm, 4)
        off = self._off_cache.get(key)
        if off is None:
            r2 = (mm / self.g) ** 2 + 1e-9
            r = int(math.ceil(mm / self.g))
            groups: list[tuple[int, tuple[int, ...]]] = []
            for dj in range(-r, r + 1):
                dis = tuple(di for di in range(-r, r + 1) if di * di + dj * dj <= r2)
                if dis:
                    groups.append((dj, dis))
            off = tuple(groups)
            self._off_cache[key] = off
        return off


# ---------------------------------------------------------------------------
# Grid rasterisation (board outline, holes, pads)
# ---------------------------------------------------------------------------


def _build_grid(board: _Board, design: dict[str, Any], nets_by_name: dict[str, dict[str, Any]]) -> dict[str, Any]:
    g = board.g
    nx, ny, N = board.nx, board.ny, board.N
    W, H = board.W, board.H
    L = board.layers
    hard = board.hard
    halos = board.halo
    vb = board.via_block

    # 1) Board edge keep-out: copper edge must keep ``edge_clr`` from the
    #    outline, so trace centre lines stay edge_clr + w/2 away and via
    #    centres edge_clr + via_r away.  Applies to every copper layer.
    edge = board.edge_clr
    edge_cu = edge + board.max_w / 2.0 + 1e-4
    edge_via = edge + board.via_d / 2.0 + 1e-4
    for j in range(ny):
        y = j * g
        row = j * nx
        for i in range(nx):
            x = i * g
            d_edge = min(x, y, W - x, H - y)
            if d_edge < edge_via:
                k = row + i
                vb[k] = -1
                if d_edge < edge_cu:
                    for layer in range(L):
                        hard[layer][k] = -1

    # 2) Mounting hole keep-outs (through all layers).
    for comp in design["components"]:
        if comp.get("role") != "hole":
            continue
        cx, cy = float(comp["x"]), float(comp["y"])
        pad_w = 0.0
        for pad in comp.get("pads_world") or []:
            pad_w = max(pad_w, float(pad.get("w") or 0.0))
        if pad_w <= 0:
            pad_w = 5.6
        r_keep = pad_w / 2.0 + board.clear + 0.25 * g
        r_via = r_keep + board.via_d / 2.0 + board.clear + 0.25 * g
        i0 = max(0, int(math.floor((cx - r_via) / g)))
        i1 = min(nx - 1, int(math.ceil((cx + r_via) / g)))
        j0 = max(0, int(math.floor((cy - r_via) / g)))
        j1 = min(ny - 1, int(math.ceil((cy + r_via) / g)))
        for j in range(j0, j1 + 1):
            dy = j * g - cy
            row = j * nx
            for i in range(i0, i1 + 1):
                dx = i * g - cx
                d = math.hypot(dx, dy)
                if d > r_via:
                    continue
                k = row + i
                vb[k] = -1
                if d <= r_keep:
                    for layer in range(L):
                        hard[layer][k] = -1

    # 3) Pads.
    pin_cells: dict[tuple[str, str], list[int]] = {}
    pin_centers: dict[tuple[str, str], tuple[float, float]] = {}
    conflicts: list[str] = []
    class_margins = [board.clear + w / 2.0 + board.eps for w in board.class_widths]
    class_margins2 = [m * m for m in class_margins]
    pad_margin = max(class_margins)
    # A via must clear not only the pad copper itself but also any trace that
    # can leave the pad edge (trace half-width + clearance), otherwise a trace
    # starting at the pad boundary can violate via-to-trace clearance.
    pad_vban_mm = board.via_d / 2.0 + board.clear + board.max_w / 2.0 + board.eps

    def pad_core_cells(x: float, y: float, w: float, h: float, shape: str) -> list[tuple[int, int]]:
        cells: list[tuple[int, int]] = []
        x0, x1, y0, y1 = x - w / 2.0, x + w / 2.0, y - h / 2.0, y + h / 2.0
        i0 = max(0, int(math.floor(x0 / g)) - 1)
        i1 = min(nx - 1, int(math.ceil(x1 / g)) + 1)
        j0 = max(0, int(math.floor(y0 / g)) - 1)
        j1 = min(ny - 1, int(math.ceil(y1 / g)) + 1)
        if shape == "ellipse":
            rx, ry = w / 2.0, h / 2.0
            if rx > 0 and ry > 0:
                for j in range(j0, j1 + 1):
                    dy = j * g - y
                    for i in range(i0, i1 + 1):
                        dx = i * g - x
                        if (dx / rx) ** 2 + (dy / ry) ** 2 <= 1.0 + 1e-9:
                            cells.append((i, j))
        elif shape == "oval":
            r = min(w, h) / 2.0
            cx0, cx1 = x0 + r, x1 - r
            cy0, cy1 = y0 + r, y1 - r
            if r > 0:
                for j in range(j0, j1 + 1):
                    py = j * g
                    ddy = cy0 - py if py < cy0 else (py - cy1 if py > cy1 else 0.0)
                    for i in range(i0, i1 + 1):
                        px = i * g
                        ddx = cx0 - px if px < cx0 else (px - cx1 if px > cx1 else 0.0)
                        if ddx * ddx + ddy * ddy <= r * r + 1e-9:
                            cells.append((i, j))
        else:
            for j in range(j0, j1 + 1):
                py = j * g
                if py < y0 - 1e-9 or py > y1 + 1e-9:
                    continue
                for i in range(i0, i1 + 1):
                    px = i * g
                    if px < x0 - 1e-9 or px > x1 + 1e-9:
                        continue
                    cells.append((i, j))
        if not cells:
            ci = min(nx - 1, max(0, int(round(x / g))))
            cj = min(ny - 1, max(0, int(round(y / g))))
            cells.append((ci, cj))
        return cells

    for comp in design["components"]:
        ref = comp["ref"]
        is_hole = comp.get("role") == "hole"
        pin_net = {str(p.get("num")): p.get("net") for p in comp.get("pins") or []}
        for pad in comp.get("pads_world") or []:
            num = str(pad.get("num"))
            net_name = pin_net.get(num)
            net = nets_by_name.get(net_name) if net_name else None
            net_id = int(net["id"]) if net else 0
            mechanical = is_hole or bool(pad.get("mechanical")) or net_id == 0
            x, y, w, h = float(pad["x"]), float(pad["y"]), float(pad["w"]), float(pad["h"])
            x0, x1, y0, y1 = x - w / 2.0, x + w / 2.0, y - h / 2.0, y + h / 2.0
            layer_attr = pad.get("layer") or "top"
            # Through-hole pads ("multi") exist on every copper layer; SMD pads
            # only on top (index 0) or bottom (index L-1).
            attr = str(layer_attr).lower()
            if attr in ("multi", "through", "all"):
                pad_layer_ids = list(range(L))
            elif attr == "bottom":
                pad_layer_ids = [L - 1]
            elif attr.startswith("inner"):
                try:
                    idx = int(attr[5:])
                    pad_layer_ids = [idx] if 1 <= idx <= L - 2 else [0]
                except ValueError:
                    pad_layer_ids = [0]
            else:
                pad_layer_ids = [0]
            shape = str(pad.get("shape") or "rect").lower()
            core = pad_core_cells(x, y, w, h, shape)
            halo_owner = -3 if mechanical else net_id
            states: list[int] = []
            for i, j in core:
                k = j * nx + i
                for layer in pad_layer_ids:
                    hd = hard[layer]
                    cur = hd[k]
                    if net_id:
                        if cur == 0 or cur == net_id:
                            hd[k] = net_id
                            states.append(layer * N + k)
                        elif cur > 0 and cur != net_id:
                            conflicts.append(f"{ref}.{num} 与另一个网络的焊盘重叠")
                    elif cur == 0:
                        hd[k] = -1
            # Corridor halo around the pad rectangle.
            i0 = max(0, int(math.floor((x0 - pad_margin) / g)))
            i1 = min(nx - 1, int(math.ceil((x1 + pad_margin) / g)))
            j0 = max(0, int(math.floor((y0 - pad_margin) / g)))
            j1 = min(ny - 1, int(math.ceil((y1 + pad_margin) / g)))
            for j in range(j0, j1 + 1):
                py = j * g
                ddy = y0 - py if py < y0 else (py - y1 if py > y1 else 0.0)
                if ddy * ddy >= class_margins2[0] and (board.n_cls == 1 or ddy * ddy >= class_margins2[-1]):
                    continue
                row = j * nx
                for i in range(i0, i1 + 1):
                    px = i * g
                    ddx = x0 - px if px < x0 else (px - x1 if px > x1 else 0.0)
                    d2 = ddx * ddx + ddy * ddy
                    k = row + i
                    for cls in range(board.n_cls):
                        if d2 >= class_margins2[cls]:
                            continue
                        for layer in pad_layer_ids:
                            hl = halos[cls][layer]
                            hv = hl[k]
                            if hv == 0:
                                hl[k] = halo_owner
                            elif hv != halo_owner and hv != -2:
                                hl[k] = -2
            # Via keep-out around the pad copper.
            i0 = max(0, int(math.floor((x0 - pad_vban_mm) / g)))
            i1 = min(nx - 1, int(math.ceil((x1 + pad_vban_mm) / g)))
            j0 = max(0, int(math.floor((y0 - pad_vban_mm) / g)))
            j1 = min(ny - 1, int(math.ceil((y1 + pad_vban_mm) / g)))
            v2 = pad_vban_mm * pad_vban_mm
            for j in range(j0, j1 + 1):
                py = j * g
                ddy = y0 - py if py < y0 else (py - y1 if py > y1 else 0.0)
                if ddy * ddy >= v2:
                    continue
                row = j * nx
                for i in range(i0, i1 + 1):
                    px = i * g
                    ddx = x0 - px if px < x0 else (px - x1 if px > x1 else 0.0)
                    if ddx * ddx + ddy * ddy >= v2:
                        continue
                    k = row + i
                    cur = vb[k]
                    if cur == 0:
                        vb[k] = halo_owner
                    elif cur != halo_owner and cur != -1 and cur != -2:
                        vb[k] = -2
            key = (ref, num)
            if net_id and states:
                pin_cells.setdefault(key, []).extend(states)
                pin_centers[key] = (x, y)

    return {"pin_cells": pin_cells, "pin_centers": pin_centers, "conflicts": conflicts}


# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------


class _Router:
    def __init__(self, board: _Board, design: dict[str, Any], nets: list[dict[str, Any]], pin_info: dict[str, Any]) -> None:
        self.b = board
        self.design = design
        self.nets = nets
        self.nx, self.ny, self.N, self.g = board.nx, board.ny, board.N, board.g
        self.L = board.layers
        self.pin_cells = pin_info["pin_cells"]
        self.pin_centers = pin_info["pin_centers"]
        self.traces: list[dict[str, Any]] = []
        self.vias: list[dict[str, Any]] = []
        self.via_sites: set[int] = set()
        self.net_stats: dict[int, dict[str, Any]] = {}
        self.unrouted: list[dict[str, Any]] = []
        S = self.L * self.N
        self.S = S
        self.stamp = [0] * S
        self.closed = [0] * S
        self.gsc = [0] * S
        self.came = [-1] * S
        self.goal_stamp = [0] * S
        self.search_id = 0
        # Orientation-aware A* state arrays are only allocated when needed.
        self.dstamp: list[int] = []
        self.dclosed: list[int] = []
        self.dg: list[int] = []
        self.dcame: list[int] = []
        if board.turn_cost > 0:
            D = S * 3
            self.dstamp = [0] * D
            self.dclosed = [0] * D
            self.dg = [0] * D
            self.dcame = [-1] * D
        self.net_names: dict[int, str] = {int(n["id"]): str(n["name"]) for n in nets}
        self.via_halo_offs = [board.offsets(board.via_halo_mm(c)) for c in range(board.n_cls)]
        self.via_ban_off = board.offsets(board.via_ban_all_mm())
        self.penalty = board.penalty

    # ---- A* ------------------------------------------------------------------
    def _astar(
        self,
        net_id: int,
        halo_cls: int,
        start_cells: set[int],
        goals: set[int],
        max_expand: int = 60000,
        soft: bool = False,
    ) -> list[int] | None:
        """Grid A* between two copper islands on any of the board's layers.

        State = layer * N + cell.  A through via may switch from the current
        layer to any other copper layer in one step (cost ``via_cost``).
        ``soft=True`` allows stepping over copper owned by *other* nets at a
        high penalty; the returned path is only used to discover which nets
        block a failed connection (for blocker-aware rip-up), never committed.
        """
        if not start_cells or not goals:
            return None
        if len(start_cells) > 600:
            # Interior cells of a large copper tree never offer a shorter escape than its
            # boundary cells; pruning them cuts multi-source heap size by 10-20x.
            nx_b, N_b = self.nx, self.N
            boundary = set()
            for st in start_cells:
                x = (st % N_b) % nx_b
                if ((x > 0 and st - 1 not in start_cells) or (x < nx_b - 1 and st + 1 not in start_cells)
                        or st - nx_b not in start_cells or st + nx_b not in start_cells):
                    boundary.add(st)
            if boundary:
                start_cells = boundary
        if self.b.turn_cost > 0 and not soft:
            return self._astar_turn(net_id, halo_cls, start_cells, goals, max_expand=max_expand)
        if soft and max_expand > 20000:
            max_expand = 20000
        b = self.b
        nx, ny, N = self.nx, self.ny, self.N
        L = self.L
        if not soft:
            hard_layers = b.hard
            halo_layers = b.halo[halo_cls]

            def _valid(st: int) -> bool:
                layer = st // N
                k = st - layer * N
                h = hard_layers[layer][k]
                hv = halo_layers[layer][k]
                return (h == net_id or h == 0) and (hv == 0 or hv == net_id)

            start_cells = {st for st in start_cells if _valid(st)}
            goals = {st for st in goals if _valid(st)}
            if not start_cells or not goals:
                return None
        gi0 = gj0 = 1 << 30
        gi1 = gj1 = -1
        for st in goals:
            k = st % N
            i = k % nx
            j = k // nx
            if i < gi0:
                gi0 = i
            if i > gi1:
                gi1 = i
            if j < gj0:
                gj0 = j
            if j > gj1:
                gj1 = j
        hx = [0] * nx
        for i in range(nx):
            hx[i] = (gi0 - i if i < gi0 else (i - gi1 if i > gi1 else 0)) * 10
        hy = [0] * ny
        for j in range(ny):
            hy[j] = (gj0 - j if j < gj0 else (j - gj1 if j > gj1 else 0)) * 10
        w = max(1.0, float(b.heuristic_w))
        hwx = [int(round(v * w)) for v in hx]
        hwy = [int(round(v * w)) for v in hy]

        self.search_id += 1
        sid = self.search_id
        stamp = self.stamp
        closed = self.closed
        gsc = self.gsc
        came = self.came
        goal_stamp = self.goal_stamp
        for g in goals:
            goal_stamp[g] = sid
        heap: list[tuple[int, int]] = []
        push = heapq.heappush
        pop = heapq.heappop
        for st in start_cells:
            stamp[st] = sid
            gsc[st] = 0
            came[st] = -1
            k = st % N
            push(heap, (hwx[k % nx] + hwy[k // nx], st))

        hard_layers = b.hard
        halo_layers = b.halo[halo_cls]
        vb = b.via_block
        pen_arr = self.penalty
        via_cost = int(round(b.via_cost_cells)) * 10
        dir_bias = int(b.dir_bias)
        soft_pen = 240
        expanded = 0

        while heap:
            _, st = pop(heap)
            if closed[st] == sid:
                continue
            closed[st] = sid
            if goal_stamp[st] == sid:
                path: list[int] = [st]
                cur = came[st]
                while cur != -1:
                    path.append(cur)
                    cur = came[cur]
                path.reverse()
                return path
            expanded += 1
            if expanded > max_expand:
                return None
            layer = st // N
            k = st - layer * N
            hb = hard_layers[layer]
            hab = halo_layers[layer]
            base = layer * N
            i = k % nx
            j = k // nx
            step_x = 10 + (dir_bias if layer % 2 == 1 else 0)
            step_y = 10 + (dir_bias if layer % 2 == 0 else 0)
            g0 = gsc[st]
            hxi = hwx[i]
            hyj = hwy[j]

            if i > 0:
                nk = k - 1
                h = hb[nk]
                if (h == net_id or h == 0) and (hab[nk] == 0 or hab[nk] == net_id):
                    ns = base + nk
                    ng = g0 + step_x + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hwx[i - 1] + hyj, ns))
                elif soft and h > 0 and h != net_id:
                    ns = base + nk
                    ng = g0 + step_x + soft_pen + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hwx[i - 1] + hyj, ns))
            if i < nx - 1:
                nk = k + 1
                h = hb[nk]
                if (h == net_id or h == 0) and (hab[nk] == 0 or hab[nk] == net_id):
                    ns = base + nk
                    ng = g0 + step_x + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hwx[i + 1] + hyj, ns))
                elif soft and h > 0 and h != net_id:
                    ns = base + nk
                    ng = g0 + step_x + soft_pen + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hwx[i + 1] + hyj, ns))
            if j > 0:
                nk = k - nx
                h = hb[nk]
                if (h == net_id or h == 0) and (hab[nk] == 0 or hab[nk] == net_id):
                    ns = base + nk
                    ng = g0 + step_y + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hxi + hwy[j - 1], ns))
                elif soft and h > 0 and h != net_id:
                    ns = base + nk
                    ng = g0 + step_y + soft_pen + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hxi + hwy[j - 1], ns))
            if j < ny - 1:
                nk = k + nx
                h = hb[nk]
                if (h == net_id or h == 0) and (hab[nk] == 0 or hab[nk] == net_id):
                    ns = base + nk
                    ng = g0 + step_y + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hxi + hwy[j + 1], ns))
                elif soft and h > 0 and h != net_id:
                    ns = base + nk
                    ng = g0 + step_y + soft_pen + pen_arr[ns] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hxi + hwy[j + 1], ns))
            # Layer switch through a through-hole via at cell k.
            vv = vb[k]
            if vv == 0 or vv == net_id:
                for l2 in range(L):
                    if l2 == layer:
                        continue
                    oh = hard_layers[l2][k]
                    oah = halo_layers[l2][k]
                    cross = oh > 0 and oh != net_id
                    if ((oh == net_id or oh == 0) and (oah == 0 or oah == net_id)) or (soft and cross):
                        ns = l2 * N + k
                        ngv = g0 + via_cost + (soft_pen if cross else 0) + pen_arr[ns] * 40
                        if stamp[ns] != sid or ngv < gsc[ns]:
                            stamp[ns] = sid
                            gsc[ns] = ngv
                            came[ns] = st
                            push(heap, (ngv + hxi + hyj, ns))
        return None

    def _astar_turn(
        self,
        net_id: int,
        halo_cls: int,
        start_cells: set[int],
        goals: set[int],
        max_expand: int = 60000,
    ) -> list[int] | None:
        """Orientation-aware A* with a 90-degree bend penalty on all layers.

        State = (layer, cell, orientation) where orientation is 0 = horizontal,
        1 = vertical, 2 = none (start or after a via).  A bend adds
        ``board.turn_cost``; the layer preference adds ``board.dir_bias`` for
        vertical moves on even layers and horizontal moves on odd layers.
        """
        if not start_cells or not goals:
            return None
        if not self.dstamp:
            return self._astar(net_id, halo_cls, start_cells, goals, max_expand=max_expand, soft=False)
        b = self.b
        nx, ny, N = self.nx, self.ny, self.N
        L = self.L
        hard_layers = b.hard
        halo_layers = b.halo[halo_cls]

        def _valid(st: int) -> bool:
            layer = st // N
            k = st - layer * N
            h = hard_layers[layer][k]
            hv = halo_layers[layer][k]
            return (h == net_id or h == 0) and (hv == 0 or hv == net_id)

        start_cells = {st for st in start_cells if _valid(st)}
        goals = {st for st in goals if _valid(st)}
        if not start_cells or not goals:
            return None
        gi0 = gj0 = 1 << 30
        gi1 = gj1 = -1
        for st in goals:
            k = st % N
            i = k % nx
            j = k // nx
            if i < gi0:
                gi0 = i
            if i > gi1:
                gi1 = i
            if j < gj0:
                gj0 = j
            if j > gj1:
                gj1 = j
        hx = [0] * nx
        for i in range(nx):
            hx[i] = (gi0 - i if i < gi0 else (i - gi1 if i > gi1 else 0)) * 10
        hy = [0] * ny
        for j in range(ny):
            hy[j] = (gj0 - j if j < gj0 else (j - gj1 if j > gj1 else 0)) * 10
        w = max(1.0, float(b.heuristic_w))
        hwx = [int(round(v * w)) for v in hx]
        hwy = [int(round(v * w)) for v in hy]

        self.search_id += 1
        sid = self.search_id
        stamp = self.dstamp
        closed = self.dclosed
        gsc = self.dg
        came = self.dcame
        goal_stamp = self.goal_stamp
        for g in goals:
            goal_stamp[g] = sid
        heap: list[tuple[int, int]] = []
        push = heapq.heappush
        pop = heapq.heappop
        for st in start_cells:
            state = st * 3 + 2
            stamp[state] = sid
            gsc[state] = 0
            came[state] = -1
            k = st % N
            push(heap, (hwx[k % nx] + hwy[k // nx], state))

        vb = b.via_block
        pen_arr = self.penalty
        via_cost = int(round(b.via_cost_cells)) * 10
        turn_cost = int(b.turn_cost)
        dir_bias = int(b.dir_bias)
        expanded = 0

        def passable(h: int, hv: int) -> bool:
            return (h == net_id or h == 0) and (hv == 0 or hv == net_id)

        while heap:
            _, state = pop(heap)
            if closed[state] == sid:
                continue
            closed[state] = sid
            base = state // 3
            orient = state % 3
            if goal_stamp[base] == sid:
                cells: list[int] = []
                cur = state
                while cur != -1:
                    bc = cur // 3
                    if not cells or cells[-1] != bc:
                        cells.append(bc)
                    cur = came[cur]
                cells.reverse()
                return cells
            expanded += 1
            if expanded > max_expand:
                return None
            layer = base // N
            k = base - layer * N
            hb = hard_layers[layer]
            hab = halo_layers[layer]
            base_off = layer * N
            i = k % nx
            j = k // nx
            g0 = gsc[state]
            hxi = hwx[i]
            hyj = hwy[j]
            # Horizontal move costs (orientation 0), vertical (orientation 1).
            cx = 10 + (turn_cost if orient == 1 else 0) + (dir_bias if layer % 2 == 1 else 0)
            cy = 10 + (turn_cost if orient == 0 else 0) + (dir_bias if layer % 2 == 0 else 0)
            if i > 0:
                nk = k - 1
                if passable(hb[nk], hab[nk]):
                    tb = base_off + nk
                    ns = tb * 3 + 0
                    ng = g0 + cx + pen_arr[tb] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = state
                        push(heap, (ng + hwx[i - 1] + hyj, ns))
            if i < nx - 1:
                nk = k + 1
                if passable(hb[nk], hab[nk]):
                    tb = base_off + nk
                    ns = tb * 3 + 0
                    ng = g0 + cx + pen_arr[tb] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = state
                        push(heap, (ng + hwx[i + 1] + hyj, ns))
            if j > 0:
                nk = k - nx
                if passable(hb[nk], hab[nk]):
                    tb = base_off + nk
                    ns = tb * 3 + 1
                    ng = g0 + cy + pen_arr[tb] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = state
                        push(heap, (ng + hxi + hwy[j - 1], ns))
            if j < ny - 1:
                nk = k + nx
                if passable(hb[nk], hab[nk]):
                    tb = base_off + nk
                    ns = tb * 3 + 1
                    ng = g0 + cy + pen_arr[tb] * 40
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = state
                        push(heap, (ng + hxi + hwy[j + 1], ns))
            # Through via resets orientation to 2 (no bend charged for leaving the via).
            vv = vb[k]
            if vv == 0 or vv == net_id:
                for l2 in range(L):
                    if l2 == layer:
                        continue
                    oh = hard_layers[l2][k]
                    if not passable(oh, halo_layers[l2][k]):
                        continue
                    tb = l2 * N + k
                    ns = tb * 3 + 2
                    ngv = g0 + via_cost + pen_arr[tb] * 40
                    if stamp[ns] != sid or ngv < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ngv
                        came[ns] = state
                        push(heap, (ngv + hxi + hyj, ns))
        return None

    def _blockers_on_path(self, net_id: int, path: list[int]) -> list[int]:
        """Net ids of foreign copper cells crossed by a soft (exploratory) path."""
        b = self.b
        N = self.N
        L = self.L
        seen: set[int] = set()
        out: list[int] = []
        for st in path:
            k = st % N
            for layer in range(L):
                v = b.hard[layer][k]
                if v > 0 and v != net_id and v not in seen:
                    seen.add(v)
                    out.append(v)
        return out

    def _blocker_states_on_path(self, net_id: int, path: list[int]) -> list[int]:
        """State indices (layer*N+cell) of foreign copper crossed by a soft path."""
        b = self.b
        N = self.N
        L = self.L
        out: list[int] = []
        seen: set[int] = set()
        for st in path:
            k = st % N
            for layer in range(L):
                v = b.hard[layer][k]
                if v > 0 and v != net_id:
                    ns = layer * N + k
                    if ns not in seen:
                        seen.add(ns)
                        out.append(ns)
        return out

    # ---- committing a path ----------------------------------------------------
    def _commit_path(self, net: dict[str, Any], path: list[int], pins: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        b = self.b
        N = self.N
        L = self.L
        nx, ny, g = self.nx, self.ny, self.g
        net_id = int(net["id"])
        width = float(net["width"])
        hard = b.hard
        halos = b.halo
        n_cls = b.n_cls
        vb = b.via_block
        halo_offs = [b.offsets(b.halo_radius_mm(width, c)) for c in range(n_cls)]
        vban_off = b.offsets(b.vban_radius_mm(width))

        # 1) Copper cells.
        for st in path:
            layer = st // N
            k = st - layer * N
            hard[layer][k] = net_id

        # 2) Corridor + via keep-out for every newly laid copper cell.
        for st in path:
            layer = st // N
            k = st - layer * N
            i = k % nx
            j = k // nx
            for cls in range(n_cls):
                _mark_halo_cells(halos[cls][layer], nx, ny, i, j, halo_offs[cls], net_id)
            _mark_vban_cells(vb, nx, ny, i, j, vban_off, net_id)

        # 3) Through-hole vias where the path switches layers.
        new_vias: list[dict[str, Any]] = []
        via_span = f"{layer_label(0, L)}-{layer_label(L - 1, L)}"
        for idx in range(1, len(path)):
            a = path[idx - 1]
            c = path[idx]
            la = a // N
            lc = c // N
            if la == lc:
                continue
            k = a % N
            i = k % nx
            j = k // nx
            # A through via has copper land and clearance on every copper layer.
            for layer in range(L):
                hard[layer][k] = net_id
            for cls in range(n_cls):
                for layer in range(L):
                    _mark_halo_cells(halos[cls][layer], nx, ny, i, j, self.via_halo_offs[cls], net_id)
            _mark_vban_all(vb, nx, ny, i, j, self.via_ban_off)
            if k not in self.via_sites:
                self.via_sites.add(k)
                new_vias.append({
                    "x": round(i * g, 3),
                    "y": round(j * g, 3),
                    "net": net["name"],
                    "net_id": net_id,
                    "diameter": b.via_d,
                    "drill": b.via_drill,
                    "layers": via_span,
                    "through": True,
                    "layer_count": L,
                })

        # 4) Trace geometry: split into per-layer runs, simplify, snap ends.
        runs: list[tuple[int, list[tuple[int, int]]]] = []
        cur_run: list[tuple[int, int]] = []
        cur_layer: int | None = None
        for st in path:
            layer = st // N
            if cur_layer is None:
                cur_layer = layer
            elif layer != cur_layer:
                runs.append((cur_layer, cur_run))
                cur_run = []
                cur_layer = layer
            k = st - layer * N
            cur_run.append((k % nx, k // nx))
        if cur_run and cur_layer is not None:
            runs.append((cur_layer, cur_run))

        # NOTE: trace endpoints stay on grid cells inside the pad copper.  Snapping
        # the last segment to the exact pad centre can cut across an adjacent
        # fine-pitch pad and create a clearance violation, so it is intentionally
        # not done here.
        chunks: list[dict[str, Any]] = []
        for r_idx, (layer, run) in enumerate(runs):
            if len(run) < 2:
                continue
            pts: list[tuple[int, int]] = [run[0]]
            for q in range(1, len(run) - 1):
                x0, y0 = pts[-1]
                x1, y1 = run[q]
                x2, y2 = run[q + 1]
                if (x1 - x0) * (y2 - y1) == (y1 - y0) * (x2 - x1):
                    continue
                pts.append(run[q])
            pts.append(run[-1])
            coords = [[round(px * g, 3), round(py * g, 3)] for px, py in pts]
            length = 0.0
            for a_, b_ in zip(coords, coords[1:]):
                length += math.hypot(b_[0] - a_[0], b_[1] - a_[1])
            if length < 0.01:
                continue
            chunks.append({
                "net": net["name"],
                "net_id": net_id,
                "net_class": net.get("class", "signal"),
                "layer": layer_name(layer, L),
                "width": width,
                "points": coords,
                "length_mm": round(length, 2),
            })
        return chunks, new_vias

    # ---- routing one net --------------------------------------------------------
    @staticmethod
    def _comp_dist(ca: dict[str, Any], cb: dict[str, Any], pins: list[dict[str, Any]]) -> float:
        best = 1e18
        for ia in ca["pins"]:
            ax, ay = pins[ia]["cx"], pins[ia]["cy"]
            for ib in cb["pins"]:
                d = abs(ax - pins[ib]["cx"]) + abs(ay - pins[ib]["cy"])
                if d < best:
                    best = d
        return best

    def route_net(self, net: dict[str, Any]) -> None:
        net_id = int(net["id"])
        name = net["name"]
        width = float(net["width"])
        halo_cls = self.b.cls_for_width(width)
        pins: list[dict[str, Any]] = []
        missing: list[str] = []
        seen: set[tuple[str, str]] = set()
        for p in net["pins"]:
            key = (p["ref"], str(p["pad"]))
            if key in seen:
                continue
            seen.add(key)
            cells = self.pin_cells.get(key)
            if not cells:
                missing.append(f"{key[0]}.{key[1]}")
                continue
            cx, cy = self.pin_centers[key]
            pins.append({"key": key, "cells": set(cells), "cx": cx, "cy": cy})
        n_expected = max(1, len(seen))
        stats: dict[str, Any] = {
            "net": name,
            "net_id": net_id,
            "width": width,
            "pins": len(pins),
            "pins_expected": n_expected,
            "connections": max(0, n_expected - 1),
            "routed_connections": 0,
            "unrouted_connections": 0,
            "routed_pins": 0,
            "length_mm": 0.0,
            "vias": 0,
            "layer_length_mm": {name: 0.0 for name in all_layer_names(self.L)},
        }
        self.net_stats[net_id] = stats
        for m in missing:
            self.unrouted.append({"net": name, "net_id": net_id, "pins": [m], "reason": "missing pad"})
        if len(pins) < 2:
            stats["routed_pins"] = len(pins)
            stats["unrouted_connections"] = stats["connections"]
            return

        # Prim spanning-tree growth: strictly bounded to at most n_pins - 1 A* merges.
        # Failed island pair is dropped (weaker island retired) so congested pins cannot
        # trigger unbounded retry cascades; rip-up / order passes retry failed nets first.
        comps: list[dict[str, Any]] = [{"pins": [idx], "cells": set(p["cells"])} for idx, p in enumerate(pins)]
        while len(comps) > 1:
            best: tuple[float, int, int] | None = None
            n_c = len(comps)
            for a in range(n_c):
                ca = comps[a]
                for b in range(a + 1, n_c):
                    d = self._comp_dist(ca, comps[b], pins)
                    if best is None or d < best[0]:
                        best = (d, a, b)
            assert best is not None
            _, ai, bi = best
            ca, cb = comps[ai], comps[bi]
            if len(ca["cells"]) <= len(cb["cells"]):
                start_c, goal_c = ca, cb
            else:
                start_c, goal_c = cb, ca
            path = self._astar(net_id, halo_cls, start_c["cells"], goal_c["cells"], max_expand=35000)
            if path is None:
                ka = (len(ca["pins"]), len(ca["cells"]))
                kb = (len(cb["pins"]), len(cb["cells"]))
                dropped = cb if ka >= kb else ca
                comps = [c for c in comps if c is not dropped]
                stats["unrouted_connections"] += 1
                entry: dict[str, Any] = {
                    "net": name,
                    "net_id": net_id,
                    "pins": [f"{pins[i]['key'][0]}.{pins[i]['key'][1]}" for i in dropped["pins"]],
                    "reason": "no path",
                }
                if self.b.collect_blockers:
                    spath = self._astar(net_id, halo_cls, start_c["cells"], goal_c["cells"], max_expand=14000, soft=True)
                    if spath:
                        blocker_ids = self._blockers_on_path(net_id, spath)
                        entry["blockers"] = [self.net_names.get(bid, str(bid)) for bid in blocker_ids if bid in self.net_names]
                        entry["blocker_ids"] = blocker_ids
                        entry["blocker_states"] = self._blocker_states_on_path(net_id, spath)
                self.unrouted.append(entry)
                continue
            chunks, new_vias = self._commit_path(net, path, pins)
            start_c["cells"].update(path)
            start_c["cells"].update(goal_c["cells"])
            start_c["pins"].extend(goal_c["pins"])
            comps = [c for c in comps if c is not goal_c]
            for ch in chunks:
                self.traces.append(ch)
                stats["length_mm"] += ch["length_mm"]
                stats["layer_length_mm"][ch["layer"]] += ch["length_mm"]
            stats["vias"] += len(new_vias)
            stats["routed_connections"] += 1
            self.vias.extend(new_vias)
        stats["routed_pins"] = len(comps[0]["pins"]) if comps else 0
        stats["length_mm"] = round(stats["length_mm"], 2)
        stats["layer_length_mm"] = {k: round(v, 2) for k, v in stats["layer_length_mm"].items()}

    def route_all(self, order: list[dict[str, Any]]) -> None:
        for net in order:
            self.route_net(net)


# ---------------------------------------------------------------------------
# Multi-pass driver
# ---------------------------------------------------------------------------


def _net_span(net: dict[str, Any], comp_pos: dict[str, tuple[float, float]]) -> float:
    pts = [comp_pos.get(p["ref"], (0.0, 0.0)) for p in net["pins"]]
    if len(pts) < 2:
        return 0.0
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (max(xs) - min(xs)) + (max(ys) - min(ys))


def _net_orders(design: dict[str, Any], strategy: str) -> list[tuple[list[dict[str, Any]], float | None]]:
    nets = design["nets"]
    comp_pos = {c["ref"]: (float(c["x"]), float(c["y"])) for c in design["components"]}
    power = [n for n in nets if n.get("class") == "power"]
    power.sort(key=lambda n: ({"GND": 0, "+5V": 1, "+3V3": 2}.get(n["name"], 9), -len(n["pins"]), n["name"]))
    signals = [n for n in nets if n.get("class") != "power"]
    signals_short = sorted(signals, key=lambda n: (_net_span(n, comp_pos), len(n["pins"]), n["name"]))
    signals_long = list(reversed(signals_short))
    order_a = _group_diff_pairs(signals_short + power)
    order_b = _group_diff_pairs(power + signals_short)
    order_c = _group_diff_pairs(signals_long + power)
    prof = _profile(strategy)
    vc = float(prof["via_cost"])
    if strategy == "fast":
        return [(order_a, vc)]
    if strategy == "balanced":
        return [(order_a, vc), (order_b, vc)]
    if strategy == "quality":
        return [(order_a, vc), (order_b, vc), (order_c, vc)]
    if strategy == "dense":
        return [(order_a, vc), (order_b, vc), (order_c, max(2.0, vc * 0.8))]
    if strategy == "lowvia":
        return [(order_a, vc), (order_b, vc), (order_c, vc * 1.25), (order_a, vc * 0.75)]
    if strategy == "length":
        return [(order_c, vc), (order_a, vc), (order_b, vc)]
    if strategy == "extreme":
        return [(order_a, vc), (order_b, vc), (order_c, vc), (order_b, vc * 0.75), (order_c, vc * 1.35)]
    if strategy == "power":
        return [(order_b, vc), (order_b, vc * 1.4), (order_a, vc), (order_c, vc)]
    if strategy in ("aco", "rl", "ils", "swarm", "beam"):
        # Metaheuristic strategies start from one deterministic order and let
        # the optimizer explore the neighbourhood (restarts add shuffled seeds).
        return [(order_a, vc)]
    if strategy == "hybrid":
        return [(order_a, vc), (order_b, vc), (order_c, vc)]
    return [(order_a, vc), (order_b, vc), (order_c, vc)]


def _shuffled_order(design: dict[str, Any], rng: random.Random, variant: int) -> list[dict[str, Any]]:
    """Seeded shuffle of signal nets with the power rails inserted at a varied point."""
    nets = design["nets"]
    power = [n for n in nets if n.get("class") == "power"]
    power.sort(key=lambda n: ({"GND": 0, "+5V": 1, "+3V3": 2}.get(n["name"], 9), -len(n["pins"]), n["name"]))
    signals = [n for n in nets if n.get("class") != "power"]
    rng.shuffle(signals)
    mode = variant % 3
    if mode == 0:
        return signals + power
    if mode == 1:
        cut = max(1, int(len(signals) * (0.45 + 0.1 * (variant % 2))))
        return signals[:cut] + power + signals[cut:]
    cut = max(1, int(len(signals) * 0.7))
    return signals[:cut] + power[:1] + signals[cut:] + power[1:]


def _critical_first_order(
    design: dict[str, Any],
    failed: set[str],
    variant: int = 0,
    blockers: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Rip-up heuristic: failed nets first, then their known blocker nets."""
    comp_pos = {c["ref"]: (float(c["x"]), float(c["y"])) for c in design["components"]}
    failed = {str(x) for x in failed}
    blockers = {str(x) for x in (blockers or set())} - failed
    critical = [n for n in design["nets"] if str(n.get("name") or "") in failed]
    blocker_nets = [n for n in design["nets"] if str(n.get("name") or "") in blockers]
    rest = [n for n in design["nets"] if str(n.get("name") or "") not in failed and str(n.get("name") or "") not in blockers]
    rest.sort(key=lambda n: (_net_span(n, comp_pos), len(n.get("pins") or []), str(n.get("name") or "")))
    if variant % 2:
        rest.reverse()
    mode = variant % 3
    if mode == 0:
        return critical + blocker_nets + rest
    if mode == 1:
        return critical + rest + blocker_nets
    return blocker_nets + critical + rest


def _mutate_order(order: list[dict[str, Any]], rng: random.Random, step: int, failed_names: set[str]) -> list[dict[str, Any]]:
    """Simulated-annealing neighbourhood move over the net ordering."""
    arr = list(order)
    n = len(arr)
    if n < 3:
        return arr
    mode = step % 4
    if mode == 0 and failed_names:
        name = rng.choice(sorted(failed_names))
        idx = next((i for i, x in enumerate(arr) if str(x.get("name") or "") == name), None)
        if idx is not None:
            arr.insert(0, arr.pop(idx))
    elif mode == 1:
        i = rng.randrange(n)
        j = rng.randrange(0, max(1, n // 2))
        arr[i], arr[j] = arr[j], arr[i]
    elif mode == 2:
        i = rng.randrange(n)
        j = min(n, i + rng.randint(3, max(3, n // 3)))
        arr[i:j] = list(reversed(arr[i:j]))
    else:
        i = rng.randrange(n)
        arr.insert(0, arr.pop(i))
    return arr


def _score_key(s: dict[str, Any], mode: str) -> tuple[Any, ...]:
    unrouted = int(s.get("unrouted_connections") or 0)
    length = round(float(s.get("wire_length_mm") or 0.0), 2)
    via = float(s.get("via_count") or 0)
    bends = int(s.get("bends") or 0)
    if mode == "length":
        return (unrouted, length, via)
    if mode == "via":
        return (unrouted, via, length)
    if mode == "bend":
        return (unrouted, bends, via, length)
    return (unrouted, via, length)


def _score_value(s: dict[str, Any], mode: str) -> float:
    base = int(s.get("unrouted_connections") or 0) * 100000.0
    via = float(s.get("via_count") or 0)
    length = float(s.get("wire_length_mm") or 0.0)
    bends = float(s.get("bends") or 0)
    if mode == "length":
        return base + length * 2.0 + via * 5.0
    if mode == "via":
        return base + via * 40.0 + length * 0.2
    if mode == "bend":
        return base + bends * 6.0 + via * 18.0 + length * 0.25
    return base + via * 25.0 + length * 0.3


def _count_bends(traces: list[dict[str, Any]]) -> int:
    bends = 0
    for tr in traces:
        pts = tr.get("points") or []
        for i in range(1, len(pts) - 1):
            ax, ay = pts[i - 1]
            bx, by = pts[i]
            cx, cy = pts[i + 1]
            if abs((bx - ax) * (cy - by) - (by - ay) * (cx - bx)) > 1e-6:
                bends += 1
    return bends


def _over_budget(started: float, budget_ms: float) -> bool:
    return budget_ms > 0 and (time.time() - started) * 1000.0 > budget_ms


def _run_pass(
    design: dict[str, Any],
    spec: dict[str, Any],
    strategy: str,
    order: list[dict[str, Any]],
    via_cost: float | None = None,
    turn_cost: int | None = None,
    dir_bias: int | None = None,
    collect_blockers: bool = False,
    penalty: list[int] | None = None,
) -> dict[str, Any]:
    prof = _profile(strategy)
    board = _Board(design, spec, strategy)
    board.via_cost_cells = float(via_cost if via_cost is not None else prof["via_cost"])
    board.turn_cost = int(turn_cost if turn_cost is not None else prof["turn_cost"])
    board.dir_bias = int(dir_bias if dir_bias is not None else prof["dir_bias"])
    board.heuristic_w = float(prof["heuristic"])
    board.collect_blockers = bool(collect_blockers)
    if penalty is not None:
        board.penalty = list(penalty)
    nets_by_name = {n["name"]: n for n in design["nets"]}
    pin_info = _build_grid(board, design, nets_by_name)
    router = _Router(board, design, order, pin_info)
    router.route_all(order)

    stats_by_net: dict[int, dict[str, Any]] = {}
    for net in order:
        st = router.net_stats.get(int(net["id"]))
        if st:
            stats_by_net[int(net["id"])] = st
    # Nets not in the order still get an entry so totals stay honest.
    for net in design["nets"]:
        nid = int(net["id"])
        if nid not in stats_by_net:
            stats_by_net[nid] = {
                "net": net["name"], "net_id": nid, "width": float(net["width"]),
                "pins": len({(p["ref"], str(p["pad"])) for p in net["pins"]}),
                "pins_expected": len({(p["ref"], str(p["pad"])) for p in net["pins"]}),
                "connections": max(0, len({(p["ref"], str(p["pad"])) for p in net["pins"]}) - 1),
                "routed_connections": 0,
                "unrouted_connections": max(0, len({(p["ref"], str(p["pad"])) for p in net["pins"]}) - 1),
                "routed_pins": 0, "length_mm": 0.0, "vias": 0,
                "layer_length_mm": {name: 0.0 for name in all_layer_names(layer_count(spec))},
            }

    traces = list(router.traces)
    vias = list(router.vias)
    total_len = sum(st["length_mm"] for st in stats_by_net.values())
    routed_conns = sum(st["routed_connections"] for st in stats_by_net.values())
    total_conns = sum(st["connections"] for st in stats_by_net.values())
    active = [st for st in stats_by_net.values() if st["pins_expected"] >= 2]
    routed_nets = sum(1 for st in active if st["routed_connections"] >= st["connections"])
    summary = {
        "routed_connections": routed_conns,
        "total_connections": total_conns,
        "unrouted_connections": max(0, total_conns - routed_conns),
        "routed_nets": routed_nets,
        "total_nets": len(active),
        "wire_length_mm": round(total_len, 2),
        "via_count": len(vias),
        "bends": _count_bends(traces),
        "layers": board.layers,
        "conflicts": pin_info.get("conflicts") or [],
    }
    return {
        "traces": traces,
        "vias": vias,
        "net_stats": stats_by_net,
        "unrouted": list(router.unrouted),
        "summary": summary,
    }


def _chamfer_traces(traces: list[dict[str, Any]], chamfer: float = 0.55) -> list[dict[str, Any]]:
    """Cut 90-degree corners into 45-degree segments for nicer copper geometry."""
    out: list[dict[str, Any]] = []
    for tr in traces:
        pts = [list(p) for p in tr["points"]]
        if len(pts) <= 2 or chamfer <= 0:
            nt = dict(tr)
            nt["chamfered"] = False
            out.append(nt)
            continue
        new_pts: list[list[float]] = [pts[0]]
        changed = False
        for i in range(1, len(pts) - 1):
            p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
            v1 = (p1[0] - p0[0], p1[1] - p0[1])
            v2 = (p2[0] - p1[0], p2[1] - p1[1])
            l1, l2 = math.hypot(v1[0], v1[1]), math.hypot(v2[0], v2[1])
            dot = v1[0] * v2[0] + v1[1] * v2[1]
            if l1 < 0.05 or l2 < 0.05 or abs(dot) > 1e-6 * l1 * l2:
                new_pts.append(p1)
                continue
            c = min(chamfer, l1 * 0.45, l2 * 0.45)
            if c < 0.05:
                new_pts.append(p1)
                continue
            a = [round(p1[0] - v1[0] / l1 * c, 3), round(p1[1] - v1[1] / l1 * c, 3)]
            b_ = [round(p1[0] + v2[0] / l2 * c, 3), round(p1[1] + v2[1] / l2 * c, 3)]
            new_pts.extend([a, b_])
            changed = True
        new_pts.append(pts[-1])
        nt = dict(tr)
        nt["points"] = new_pts
        nt["length_mm"] = round(
            sum(math.hypot(b_[0] - a_[0], b_[1] - a_[1]) for a_, b_ in zip(new_pts, new_pts[1:])), 2
        )
        nt["chamfered"] = changed
        out.append(nt)
    return out


def route_board(
    design: dict[str, Any],
    spec: dict[str, Any],
    chamfer: bool | None = None,
    only_orders: list[int] | None = None,
) -> dict[str, Any]:
    """Auto-route the whole board on 2/4/6/8 copper layers.

    Pipeline: multi-start weighted A* / orientation-aware A* passes →
    blocker-aware rip-up & reroute → optional negotiated-congestion rounds
    (history penalty) → metaheuristic net-order search (simulated annealing /
    evolutionary / tabu / ant-colony / Q-learning / iterated local search /
    particle swarm / beam search) → DRC-validated 45° chamfer.  Every candidate
    is evaluated with the same hard-obstacle router; the best result is kept.
    """
    started = time.time()
    strategy = str(spec.get("route_strategy") or "balanced")
    if strategy not in STRATEGY_PROFILES:
        strategy = "balanced"
    prof = dict(_profile(strategy))
    if spec.get("via_cost") is not None:
        try:
            vc_override = float(spec["via_cost"])
            if 1.0 <= vc_override <= 100.0:
                prof["via_cost"] = vc_override
        except (TypeError, ValueError):
            pass
    L = layer_count(spec)
    budget_ms = float(spec.get("route_budget_ms") or prof.get("budget_ms") or 0)
    key_mode = str(prof.get("key_mode") or "default")
    optimizer = str(prof.get("optimizer") or "anneal")
    jobs = list(_net_orders(design, strategy))
    grid_val = float(spec.get("grid_mm") or 0.25)
    if only_orders is not None:
        jobs = [jobs[i] for i in only_orders if 0 <= i < len(jobs)]
    else:
        if strategy != "fast":
            # Insert MCU fanout-first order alongside base span orders.
            jobs.insert(1, (_fanout_order(design), float(prof["via_cost"])))
        extra = int(spec.get("restarts", prof["restarts"]))
        total_pins_all = sum(len(n.get("pins") or []) for n in design.get("nets") or [])
        if "restarts" not in spec and (grid_val <= 0.2 or total_pins_all > 220):
            extra = min(extra, 2)  # fine-pitch grid / very large pin-count boards: bound deterministic pass count
        if extra > 0:
            seeds = (42, 7, 2024, 31415, 2718, 8887, 161803, 57721, 1234567, 7654321)
            for k in range(extra):
                rng = random.Random(seeds[k % len(seeds)])
                vc = float(prof["via_cost"])
                if strategy == "dense":
                    vc = vc if k % 2 == 0 else vc * 1.5
                elif strategy == "lowvia":
                    vc = vc * (1.0 + 0.15 * (k % 3))
                elif strategy == "power":
                    vc = vc * (0.8 if k % 2 == 0 else 1.0)
                elif strategy == "manhattan":
                    vc = vc * (1.0 + 0.1 * (k % 2))
                jobs.append((_shuffled_order(design, rng, k), vc))
    best: dict[str, Any] | None = None
    best_key: tuple[Any, ...] | None = None
    best_order: list[dict[str, Any]] | None = None
    pass_details: list[dict[str, Any]] = []
    passes = 0
    sa_runs = 0

    def evaluate(
        order: list[dict[str, Any]],
        vc: float | None,
        phase: str,
        *,
        collect: bool = False,
        penalty: list[int] | None = None,
    ) -> dict[str, Any]:
        nonlocal passes, best, best_key, best_order
        passes += 1
        t0 = time.time()
        res = _run_pass(design, spec, strategy, order, via_cost=vc, collect_blockers=collect, penalty=penalty)
        s = res["summary"]
        pass_details.append({
            "pass": passes,
            "phase": phase,
            "via_cost": vc,
            "routed_connections": s["routed_connections"],
            "unrouted_connections": s["unrouted_connections"],
            "via_count": s["via_count"],
            "wire_length_mm": s["wire_length_mm"],
            "bends": s.get("bends", 0),
            "pass_ms": int((time.time() - t0) * 1000),
        })
        key = _score_key(s, key_mode)
        if best is None or best_key is None or key < best_key:
            best = res
            best_key = key
            best_order = list(order)
        return res

    collect_initial = strategy not in ("fast", "balanced") or bool(spec.get("collect_blockers"))
    for order, vc in jobs:
        if best is not None and _over_budget(started, budget_ms):
            break
        evaluate(order, vc, "initial", collect=collect_initial)

    # ---- blocker-aware rip-up and reroute -----------------------------------
    rip_up_runs = 0
    rip_budget = int(spec.get("rip_up_passes", prof["rip_up"]))
    if spec.get("rip_up", True) is False:
        rip_budget = 0
    if best is not None and best_key is not None and best_key[0] > 0 and rip_budget > 0:
        for k in range(max(0, min(rip_budget, 10))):
            if _over_budget(started, budget_ms):
                break
            failed = {str(u.get("net") or "") for u in (best.get("unrouted") or []) if u.get("net")}
            if not failed:
                break
            blockers: set[str] = set()
            for u in best.get("unrouted") or []:
                blockers.update(str(x) for x in (u.get("blockers") or []))
            order = _critical_first_order(design, failed, k, blockers)
            vc = (None, float(prof["via_cost"]) * 0.6, float(prof["via_cost"]) * 1.5, 3.0, 18.0, float(prof["via_cost"]) * 0.8, float(prof["via_cost"]) * 0.4)[k % 7]
            evaluate(order, vc, "ripup", collect=True)
            rip_up_runs += 1

    # ---- negotiated congestion (history penalty) -----------------------------
    neg_rounds = 0
    neg_budget = int(spec.get("negotiate_rounds", prof.get("negotiate") or 0))
    if best is not None and neg_budget > 0 and only_orders is None:
        g = max(0.1, min(1.0, float(spec.get("grid_mm") or 0.25)))
        W = float(spec.get("actual_width_mm") or spec.get("width_mm") or 60.0)
        H = float(spec.get("actual_height_mm") or spec.get("height_mm") or 40.0)
        N = (int(round(W / g)) + 1) * (int(round(H / g)) + 1)
        pen = [0] * (L * N)
        for k in range(max(0, min(neg_budget, 10))):
            if _over_budget(started, budget_ms):
                break
            if best_key is not None and best_key[0] == 0:
                break
            failed = {str(u.get("net") or "") for u in (best.get("unrouted") or []) if u.get("net")}
            if not failed:
                break
            blockers: set[str] = set()
            for u in best.get("unrouted") or []:
                blockers.update(str(x) for x in (u.get("blockers") or []))
            order = _critical_first_order(design, failed, k, blockers)
            vc = float(prof["via_cost"]) * (0.9 if k % 2 == 0 else 1.15)
            res = evaluate(order, vc, "negotiate", collect=True, penalty=pen)
            neg_rounds += 1
            for u in res.get("unrouted") or []:
                for st in u.get("blocker_states") or []:
                    if 0 <= int(st) < len(pen):
                        pen[int(st)] += 1

    # ---- metaheuristic net-order search --------------------------------------
    sa_steps = 0
    if only_orders is None and spec.get("order_search", True):
        sa_steps = int(spec.get("order_search_steps", prof["order_search"]))
    rng = random.Random(int(spec.get("order_search_seed", 20261224)))

    def _names(order: list[dict[str, Any]]) -> tuple[str, ...]:
        return tuple(str(n.get("name") or "") for n in order)

    def _crossover(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> list[dict[str, Any]]:
        n = len(a)
        if n < 4:
            return list(a)
        i = rng.randrange(n)
        j = rng.randrange(i + 1, n + 1)
        seg = a[i:j]
        names = {str(x.get("name") or "") for x in seg}
        rest = [x for x in b if str(x.get("name") or "") not in names]
        return rest[:i] + seg + rest[i:]

    def _act(order: list[dict[str, Any]], action: int, step: int) -> list[dict[str, Any]]:
        """Apply one of four neighbourhood moves (move-failed-first / swap /
        reverse-segment / move-to-front) for the RL, ILS and beam optimizers."""
        arr = list(order)
        n = len(arr)
        if n < 3:
            return arr
        action %= 4
        if action == 0:
            if failed_names:
                name = sorted(failed_names)[step % len(failed_names)]
                idx = next((i for i, x in enumerate(arr) if str(x.get("name") or "") == name), None)
                if idx is not None:
                    arr.insert(0, arr.pop(idx))
            else:
                i = rng.randrange(n)
                arr.insert(0, arr.pop(i))
        elif action == 1:
            i = rng.randrange(n)
            j = rng.randrange(0, max(1, n // 2))
            arr[i], arr[j] = arr[j], arr[i]
        elif action == 2:
            i = rng.randrange(n)
            j = min(n, i + rng.randint(3, max(3, n // 3)))
            arr[i:j] = list(reversed(arr[i:j]))
        else:
            i = rng.randrange(n)
            arr.insert(0, arr.pop(i))
        return arr

    if best is not None and best_order is not None and sa_steps > 0:
        vc = float(prof["via_cost"])
        failed_names = {str(u.get("net") or "") for u in (best.get("unrouted") or []) if u.get("net")}
        if optimizer == "evolution":
            pop: list[tuple[list[dict[str, Any]], float, tuple[str, ...]]] = [
                (list(best_order), _score_value(best["summary"], key_mode), _names(best_order))
            ]
            seed_n = min(max(2, sa_steps // 2), 4)
            for si in range(seed_n):
                if _over_budget(started, budget_ms):
                    break
                cand = _mutate_order(best_order, rng, si, failed_names)
                res = evaluate(cand, vc, "evolution", collect=True)
                sa_runs += 1
                pop.append((cand, _score_value(res["summary"], key_mode), _names(cand)))
            for step in range(max(0, min(sa_steps, 16) - seed_n)):
                if _over_budget(started, budget_ms):
                    break
                picks = rng.sample(pop, min(2, len(pop)))
                p1 = min(picks, key=lambda x: x[1])
                p2 = rng.choice(pop)
                child = _crossover(p1[0], p2[0])
                if rng.random() < 0.7:
                    child = _mutate_order(child, rng, step, failed_names)
                res = evaluate(child, vc, "evolution", collect=True)
                sa_runs += 1
                val = _score_value(res["summary"], key_mode)
                pop.append((child, val, _names(child)))
                seen: set[tuple[str, ...]] = set()
                kept: list[tuple[list[dict[str, Any]], float, tuple[str, ...]]] = []
                for item in sorted(pop, key=lambda x: x[1]):
                    if item[2] in seen:
                        continue
                    seen.add(item[2])
                    kept.append(item)
                    if len(kept) >= 4:
                        break
                pop = kept
        elif optimizer == "tabu":
            cur_order = list(best_order)
            cur_val = _score_value(best["summary"], key_mode)
            tabu: dict[tuple[str, ...], int] = {}
            tenure = max(2, sa_steps // 2)
            for step in range(max(0, min(sa_steps, 14))):
                if _over_budget(started, budget_ms):
                    break
                cand: list[dict[str, Any]] | None = None
                sig: tuple[str, ...] = ()
                for attempt in range(4):
                    trial = _mutate_order(cur_order, rng, step + attempt, failed_names)
                    tsig = _names(trial)
                    if tabu.get(tsig, -1) > step:
                        continue
                    cand, sig = trial, tsig
                    break
                if cand is None:
                    cand = _mutate_order(cur_order, rng, step, failed_names)
                    sig = _names(cand)
                res = evaluate(cand, vc, "tabu", collect=True)
                sa_runs += 1
                val = _score_value(res["summary"], key_mode)
                best_val = _score_value(best["summary"], key_mode) if best is not None else val
                if val < cur_val or val <= best_val:
                    tabu[_names(cur_order)] = step + tenure
                    cur_order = cand
                    cur_val = val
        elif optimizer == "aco":
            # Ant Colony Optimisation: pheromone on consecutive net pairs.
            names_all = [str(n.get("name") or "") for n in best_order]
            net_by_name = {str(n.get("name") or ""): n for n in best_order}
            comp_pos = {c["ref"]: (float(c["x"]), float(c["y"])) for c in design["components"]}
            eta = {nm: 1.0 / (1.0 + _net_span(net_by_name[nm], comp_pos)) for nm in names_all}
            pher: dict[tuple[str, str], float] = {}
            for a, b in zip(names_all, names_all[1:]):
                pher[(a, b)] = 2.0
            elite_val = _score_value(best["summary"], key_mode)
            for ant in range(max(0, min(sa_steps, 10))):
                if _over_budget(started, budget_ms):
                    break
                remaining = list(names_all)
                seq: list[str] = []
                cur = ""
                while remaining:
                    weights = [max(1e-6, pher.get((cur, nm), 1.0) * (eta[nm] ** 2.0)) for nm in remaining]
                    total = sum(weights)
                    pick = rng.random() * total
                    acc = 0.0
                    chosen = remaining[-1]
                    for nm, w in zip(remaining, weights):
                        acc += w
                        if acc >= pick:
                            chosen = nm
                            break
                    seq.append(chosen)
                    remaining.remove(chosen)
                    cur = chosen
                order = [net_by_name[nm] for nm in seq]
                res = evaluate(order, vc, "aco", collect=True)
                sa_runs += 1
                val = _score_value(res["summary"], key_mode)
                if val < elite_val:
                    elite_val = val
                deposit = 12.0 * (elite_val + 1.0) / (val + 1.0)
                for a, b in zip(seq, seq[1:]):
                    pher[(a, b)] = min(60.0, pher.get((a, b), 1.0) * 0.85 + deposit)
                for key in [k for k, v in pher.items() if v < 0.05]:
                    del pher[key]
        elif optimizer == "rl":
            # Tabular Q-learning: state = progress bucket, action = neighbourhood move.
            cur_order = list(best_order)
            cur_val = _score_value(best["summary"], key_mode)
            qtab: dict[tuple[int, int], float] = {}
            eps = 0.35
            for step in range(max(0, min(sa_steps, 14))):
                if _over_budget(started, budget_ms):
                    break
                state = step % 3
                if rng.random() < eps:
                    action = rng.randrange(4)
                else:
                    action = max(range(4), key=lambda a: (qtab.get((state, a), 0.0), -a))
                cand = _act(cur_order, action, step)
                res = evaluate(cand, vc, "rl", collect=True)
                sa_runs += 1
                val = _score_value(res["summary"], key_mode)
                reward = (cur_val - val) / max(abs(cur_val), 1.0) * 100.0
                if val < cur_val:
                    reward += 5.0
                    cur_order, cur_val = cand, val
                old = qtab.get((state, action), 0.0)
                qtab[(state, action)] = old + 0.5 * (reward - old)
                eps = max(0.08, eps * 0.9)
        elif optimizer == "ils":
            # Iterated local search: two-move local improvement + random kicks.
            cur_order = list(best_order)
            cur_val = _score_value(best["summary"], key_mode)
            for step in range(max(0, min(sa_steps, 6))):
                if _over_budget(started, budget_ms):
                    break
                improved = False
                for action in (step % 4, (step + 1) % 4):
                    if _over_budget(started, budget_ms):
                        break
                    trial = _act(cur_order, action, step)
                    res = evaluate(trial, vc, "ils", collect=True)
                    sa_runs += 1
                    val = _score_value(res["summary"], key_mode)
                    if val < cur_val:
                        cur_order, cur_val = trial, val
                        improved = True
                if not improved:
                    kick = cur_order
                    for k in range(2):
                        kick = _mutate_order(kick, rng, step * 3 + k + 1, failed_names)
                    res = evaluate(kick, vc, "ils", collect=True)
                    sa_runs += 1
                    cur_order = kick
                    cur_val = _score_value(res["summary"], key_mode)
        elif optimizer == "swarm":
            # Particle swarm over per-net priority weights (higher = earlier).
            names_all = [str(n.get("name") or "") for n in best_order]
            net_by_name = {str(n.get("name") or ""): n for n in best_order}
            ncnt = len(names_all)
            base = {nm: float(ncnt - i) for i, nm in enumerate(names_all)}
            particles = [dict(base)]
            for _ in range(2):
                particles.append({nm: base[nm] + rng.uniform(-1.5, 1.5) for nm in names_all})
            vel = [{nm: 0.0 for nm in names_all} for _ in particles]
            pbest = [dict(p) for p in particles]
            pbest_val = [float("inf")] * len(particles)
            gbest = dict(base)
            gbest_val = float("inf")
            for _it in range(max(1, min(sa_steps, 5))):
                if _over_budget(started, budget_ms):
                    break
                for pi, p in enumerate(particles):
                    if _over_budget(started, budget_ms):
                        break
                    order = [net_by_name[nm] for nm in sorted(names_all, key=lambda nm: (-p[nm], nm))]
                    res = evaluate(order, vc, "swarm", collect=True)
                    sa_runs += 1
                    val = _score_value(res["summary"], key_mode)
                    if val < pbest_val[pi]:
                        pbest_val[pi] = val
                        pbest[pi] = dict(p)
                    if val < gbest_val:
                        gbest_val = val
                        gbest = dict(p)
                    for nm in names_all:
                        vel[pi][nm] = (
                            0.55 * vel[pi][nm]
                            + 1.4 * rng.random() * (pbest[pi][nm] - p[nm])
                            + 1.4 * rng.random() * (gbest[nm] - p[nm])
                        )
                        p[nm] += vel[pi][nm]
        elif optimizer == "beam":
            # Beam search: keep the two best distinct orders per depth.
            beam: list[tuple[float, list[dict[str, Any]], tuple[str, ...]]] = [
                (_score_value(best["summary"], key_mode), list(best_order), _names(best_order))
            ]
            for depth in range(max(0, min(sa_steps, 5))):
                if _over_budget(started, budget_ms):
                    break
                frontier: list[tuple[float, list[dict[str, Any]], tuple[str, ...]]] = []
                for bi, (_val, order, _sig) in enumerate(beam):
                    if _over_budget(started, budget_ms):
                        break
                    cand = _act(order, depth + bi, depth + bi)
                    csig = _names(cand)
                    if any(csig == s for _, _, s in frontier):
                        continue
                    res = evaluate(cand, vc, "beam", collect=True)
                    sa_runs += 1
                    frontier.append((_score_value(res["summary"], key_mode), cand, csig))
                if not frontier:
                    break
                frontier.sort(key=lambda x: x[0])
                beam = frontier[:2]
        else:
            cur_order = list(best_order)
            cur_val = _score_value(best["summary"], key_mode)
            temp = 500.0
            for step in range(max(0, min(sa_steps, 12))):
                if _over_budget(started, budget_ms):
                    break
                cand = _mutate_order(cur_order, rng, step, failed_names)
                res = evaluate(cand, vc, "anneal", collect=True)
                sa_runs += 1
                val = _score_value(res["summary"], key_mode)
                delta = val - cur_val
                if delta <= 0 or rng.random() < math.exp(-min(50.0, delta / max(temp, 1e-6))):
                    cur_order = cand
                    cur_val = val
                temp *= 0.65

    # ---- post-route critical-net refinement -------------------------------------
    post_opt_runs = 0
    post_opt_accepted = 0
    if spec.get("post_optimize", True) and strategy != "fast" and only_orders is None and best is not None and best_order is not None:
        total_pins_all = sum(len(n.get("pins") or []) for n in design.get("nets") or [])
        default_post = 1 if total_pins_all > 220 else 2
        max_post = max(0, min(4, int(spec.get("post_optimize_passes", default_post))))
        base_vc = float(prof["via_cost"])
        for p_idx in range(max_post):
            if _over_budget(started, budget_ms):
                break
            stats_list = [st for st in (best.get("net_stats") or {}).values() if int(st.get("pins_expected") or 0) >= 2]
            stats_list.sort(key=lambda st: (-int(st.get("unrouted_connections") or 0), -int(st.get("vias") or 0), -float(st.get("length_mm") or 0.0)))
            promote = {str(st["net"]) for st in stats_list[:max(4, min(12, len(stats_list) // 6))]}
            for a_name, b_name in DIFF_PAIR_CANDIDATES:
                if a_name in promote or b_name in promote:
                    promote.update((a_name, b_name))
            candidate = _group_diff_pairs(_critical_first_order(design, promote, p_idx))
            vc_try = (base_vc, base_vc * 0.7, base_vc, base_vc * 1.35)[p_idx % 4]
            before_key = best_key
            evaluate(candidate, vc_try, "post_opt", collect=True)
            post_opt_runs += 1
            if best_key != before_key:
                post_opt_accepted += 1

    assert best is not None
    if chamfer is None:
        chamfer = bool(spec.get("chamfer", True))
    raw_traces = best["traces"]
    traces = _chamfer_traces(raw_traces, 0.0)
    chamfer_used = False
    if chamfer:
        # Diagonal chamfers shorten corners; validate with the exact-geometry
        # DRC and only keep the largest chamfer that introduces no new
        # violations (falling back to square corners when in doubt).
        from .drc import run_drc

        base_viol = run_drc(design, {**best, "traces": raw_traces}, spec, limit=0)["violation_count"]
        for c_mm in (0.55, 0.35, 0.2):
            cand = _chamfer_traces(raw_traces, c_mm)
            viol = run_drc(design, {**best, "traces": cand}, spec, limit=0)["violation_count"]
            if viol <= base_viol:
                traces = cand
                chamfer_used = True
                break
    elapsed = int((time.time() - started) * 1000)
    summary = dict(best["summary"])
    summary["wire_length_mm"] = round(sum(t.get("length_mm", 0.0) for t in traces), 2)
    summary["via_count"] = len(best["vias"])
    summary["elapsed_ms"] = elapsed
    summary["strategy"] = strategy
    summary["grid_mm"] = float(spec.get("grid_mm") or 0.25)
    summary["passes"] = passes
    summary["rip_up_passes"] = rip_up_runs
    summary["order_search_steps"] = sa_runs
    summary["blocker_ripups"] = sum(1 for d in pass_details if d.get("phase") == "ripup")
    summary["negotiation_rounds"] = neg_rounds
    summary["optimizer"] = optimizer if sa_runs > 0 else "none"
    summary["via_cost"] = float(prof["via_cost"])
    summary["post_opt_runs"] = post_opt_runs
    summary["post_opt_accepted"] = post_opt_accepted
    len_by_net: dict[str, float] = {}
    for tr in traces:
        nm = str(tr.get("net") or "")
        len_by_net[nm] = len_by_net.get(nm, 0.0) + float(tr.get("length_mm") or 0.0)
    present_net_names = {str(n.get("name") or "") for n in design.get("nets") or []}
    diff_pairs_info: list[dict[str, Any]] = []
    for a_name, b_name in DIFF_PAIR_CANDIDATES:
        if a_name not in present_net_names or b_name not in present_net_names:
            continue
        la = round(len_by_net.get(a_name, 0.0), 2)
        lb = round(len_by_net.get(b_name, 0.0), 2)
        diff_pairs_info.append({
            "pair": f"{a_name}/{b_name}", "plus": a_name, "minus": b_name,
            "length_a_mm": la, "length_b_mm": lb, "skew_mm": round(abs(la - lb), 2),
        })
    summary["diff_pairs"] = diff_pairs_info
    summary["diff_pair_skew_max_mm"] = max((d["skew_mm"] for d in diff_pairs_info), default=0.0)
    summary["bends"] = _count_bends(raw_traces)
    summary["algorithm"] = prof["label"]
    summary["heuristic_weight"] = prof["heuristic"]
    summary["turn_cost"] = prof["turn_cost"]
    summary["dir_bias"] = prof["dir_bias"]
    summary["pass_details"] = pass_details
    summary["layers"] = L
    summary["chamfer"] = bool(chamfer_used)
    summary["board_w"] = float(spec.get("actual_width_mm") or spec["width_mm"])
    summary["board_h"] = float(spec.get("actual_height_mm") or spec["height_mm"])
    layer_lengths = {
        name: round(sum(t.get("length_mm", 0.0) for t in traces if t.get("layer") == name), 2)
        for name in all_layer_names(L)
    }
    summary["layer_lengths"] = layer_lengths
    summary["top_length_mm"] = layer_lengths.get("top", 0.0)
    summary["bottom_length_mm"] = layer_lengths.get("bottom", 0.0)
    summary["inner_length_mm"] = round(sum(v for k, v in layer_lengths.items() if k.startswith("inner")), 2)
    summary["stackup"] = build_stackup(L, float(spec.get("thickness_mm") or 1.6), float(spec.get("copper_oz") or 1.0))
    return {
        "traces": traces,
        "vias": best["vias"],
        "net_stats": best["net_stats"],
        "unrouted": best["unrouted"],
        "summary": summary,
    }
