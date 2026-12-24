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

INF = float("inf")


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
        self.hard = [[0] * self.N, [0] * self.N]
        self.halo = [[[0] * self.N, [0] * self.N] for _ in range(self.n_cls)]
        self.via_block = [[0] * self.N, [0] * self.N]
        self.eps = 1e-4
        self.via_cost_cells = {"fast": 9.0, "balanced": 8.0, "quality": 7.0, "dense": 5.0}.get(strategy, 8.0)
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
    hard0, hard1 = board.hard
    halos = board.halo
    vb0, vb1 = board.via_block

    # 1) Board edge keep-out: copper edge must keep ``edge_clr`` from the
    #    outline, so trace centre lines stay edge_clr + w/2 away and via
    #    centres edge_clr + via_r away.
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
                vb0[k] = -1
                vb1[k] = -1
                if d_edge < edge_cu:
                    hard0[k] = -1
                    hard1[k] = -1

    # 2) Mounting hole keep-outs.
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
                vb0[k] = -1
                vb1[k] = -1
                if d <= r_keep:
                    hard0[k] = -1
                    hard1[k] = -1

    # 3) Pads.
    pin_cells: dict[tuple[str, str], list[int]] = {}
    pin_centers: dict[tuple[str, str], tuple[float, float]] = {}
    conflicts: list[str] = []
    class_margins = [board.clear + w / 2.0 + board.eps for w in board.class_widths]
    class_margins2 = [m * m for m in class_margins]
    pad_margin = max(class_margins)
    pad_vban_mm = board.via_d / 2.0 + board.clear + board.eps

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
            layers = (0, 1) if layer_attr == "multi" else ((0,) if layer_attr == "top" else (1,))
            shape = str(pad.get("shape") or "rect").lower()
            core = pad_core_cells(x, y, w, h, shape)
            halo_owner = -3 if mechanical else net_id
            states: list[int] = []
            for i, j in core:
                k = j * nx + i
                for layer in layers:
                    hd = hard0 if layer == 0 else hard1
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
                        for layer in layers:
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
                    for layer in layers:
                        vb = vb0 if layer == 0 else vb1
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
        self.pin_cells = pin_info["pin_cells"]
        self.pin_centers = pin_info["pin_centers"]
        self.traces: list[dict[str, Any]] = []
        self.vias: list[dict[str, Any]] = []
        self.via_sites: set[int] = set()
        self.net_stats: dict[int, dict[str, Any]] = {}
        self.unrouted: list[dict[str, Any]] = []
        S = 2 * self.N
        self.stamp = [0] * S
        self.closed = [0] * S
        self.gsc = [0] * S
        self.came = [-1] * S
        self.search_id = 0
        self.via_halo_offs = [board.offsets(board.via_halo_mm(c)) for c in range(board.n_cls)]
        self.via_ban_off = board.offsets(board.via_ban_all_mm())

    # ---- A* ------------------------------------------------------------------
    def _astar(
        self,
        net_id: int,
        halo_cls: int,
        start_cells: set[int],
        goals: set[int],
        max_expand: int = 240000,
    ) -> list[int] | None:
        if not start_cells or not goals:
            return None
        b = self.b
        nx, ny, N = self.nx, self.ny, self.N
        gi0 = gj0 = 1 << 30
        gi1 = gj1 = -1
        for st in goals:
            k = st - N if st >= N else st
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
        # Precompute 10x heuristic lookups (Manhattan distance to goal bbox).
        hx = [0] * nx
        for i in range(nx):
            hx[i] = (gi0 - i if i < gi0 else (i - gi1 if i > gi1 else 0)) * 10
        hy = [0] * ny
        for j in range(ny):
            hy[j] = (gj0 - j if j < gj0 else (j - gj1 if j > gj1 else 0)) * 10

        self.search_id += 1
        sid = self.search_id
        stamp = self.stamp
        closed = self.closed
        gsc = self.gsc
        came = self.came
        heap: list[tuple[int, int]] = []
        push = heapq.heappush
        pop = heapq.heappop
        for st in start_cells:
            stamp[st] = sid
            gsc[st] = 0
            came[st] = -1
            k = st - N if st >= N else st
            push(heap, (hx[k % nx] + hy[k // nx], st))

        hard0, hard1 = b.hard
        halo0, halo1 = b.halo[halo_cls]
        vb0, vb1 = b.via_block
        via_cost = int(round(b.via_cost_cells)) * 10
        expanded = 0

        while heap:
            _, st = pop(heap)
            if closed[st] == sid:
                continue
            closed[st] = sid
            if st in goals:
                # Reconstruct.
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
            if st >= N:
                layer = 1
                k = st - N
                hb = hard1
                hab = halo1
                ob = hard0
                oab = halo0
                base = N
            else:
                layer = 0
                k = st
                hb = hard0
                hab = halo0
                ob = hard1
                oab = halo1
                base = 0
            i = k % nx
            j = k // nx
            ng = gsc[st] + 10
            hxi = hx[i]
            hyj = hy[j]

            if i > 0:
                nk = k - 1
                h = hb[nk]
                if h == net_id or (h == 0 and (hab[nk] == 0 or hab[nk] == net_id)):
                    ns = base + nk
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hx[i - 1] + hyj, ns))
            if i < nx - 1:
                nk = k + 1
                h = hb[nk]
                if h == net_id or (h == 0 and (hab[nk] == 0 or hab[nk] == net_id)):
                    ns = base + nk
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hx[i + 1] + hyj, ns))
            if j > 0:
                nk = k - nx
                h = hb[nk]
                if h == net_id or (h == 0 and (hab[nk] == 0 or hab[nk] == net_id)):
                    ns = base + nk
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hxi + hy[j - 1], ns))
            if j < ny - 1:
                nk = k + nx
                h = hb[nk]
                if h == net_id or (h == 0 and (hab[nk] == 0 or hab[nk] == net_id)):
                    ns = base + nk
                    if stamp[ns] != sid or ng < gsc[ns]:
                        stamp[ns] = sid
                        gsc[ns] = ng
                        came[ns] = st
                        push(heap, (ng + hxi + hy[j + 1], ns))
            # Layer switch through a via at cell k.
            oh = ob[k]
            if oh == net_id or (oh == 0 and (oab[k] == 0 or oab[k] == net_id)):
                v0 = vb0[k]
                if v0 == 0 or v0 == net_id:
                    v1 = vb1[k]
                    if v1 == 0 or v1 == net_id:
                        ns = st + N if layer == 0 else st - N
                        ngv = gsc[st] + via_cost
                        if stamp[ns] != sid or ngv < gsc[ns]:
                            stamp[ns] = sid
                            gsc[ns] = ngv
                            came[ns] = st
                            push(heap, (ngv + hxi + hyj, ns))
        return None

    # ---- committing a path ----------------------------------------------------
    def _commit_path(self, net: dict[str, Any], path: list[int], pins: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        b = self.b
        N = self.N
        nx, ny, g = self.nx, self.ny, self.g
        net_id = int(net["id"])
        width = float(net["width"])
        hard0, hard1 = b.hard
        halos = b.halo
        n_cls = b.n_cls
        vb0, vb1 = b.via_block
        halo_offs = [b.offsets(b.halo_radius_mm(width, c)) for c in range(n_cls)]
        vban_off = b.offsets(b.vban_radius_mm(width))

        # 1) Copper cells.
        for st in path:
            if st >= N:
                hard1[st - N] = net_id
            else:
                hard0[st] = net_id

        # 2) Corridor + via keep-out for every newly laid copper cell.
        for st in path:
            if st >= N:
                layer = 1
                k = st - N
            else:
                layer = 0
                k = st
            i = k % nx
            j = k // nx
            for cls in range(n_cls):
                _mark_halo_cells(halos[cls][layer], nx, ny, i, j, halo_offs[cls], net_id)
            _mark_vban_cells(vb1 if layer else vb0, nx, ny, i, j, vban_off, net_id)

        # 3) Vias where the path switches layers.
        new_vias: list[dict[str, Any]] = []
        for idx in range(1, len(path)):
            a = path[idx - 1]
            c = path[idx]
            la = 1 if a >= N else 0
            lc = 1 if c >= N else 0
            if la == lc:
                continue
            k = (a - N) if la else a
            i = k % nx
            j = k // nx
            hard0[k] = net_id
            hard1[k] = net_id
            for cls in range(n_cls):
                _mark_halo_cells(halos[cls][0], nx, ny, i, j, self.via_halo_offs[cls], net_id)
                _mark_halo_cells(halos[cls][1], nx, ny, i, j, self.via_halo_offs[cls], net_id)
            _mark_vban_all(vb0, nx, ny, i, j, self.via_ban_off)
            _mark_vban_all(vb1, nx, ny, i, j, self.via_ban_off)
            if k not in self.via_sites:
                self.via_sites.add(k)
                new_vias.append({
                    "x": round(i * g, 3),
                    "y": round(j * g, 3),
                    "net": net["name"],
                    "net_id": net_id,
                    "diameter": b.via_d,
                    "drill": b.via_drill,
                    "layers": "F.Cu-B.Cu",
                })

        # 4) Trace geometry: split into per-layer runs, simplify, snap ends.
        runs: list[tuple[int, list[tuple[int, int]]]] = []
        cur_run: list[tuple[int, int]] = []
        cur_layer: int | None = None
        for st in path:
            layer = 1 if st >= N else 0
            if cur_layer is None:
                cur_layer = layer
            elif layer != cur_layer:
                runs.append((cur_layer, cur_run))
                cur_run = []
                cur_layer = layer
            k = st - N if layer else st
            cur_run.append((k % nx, k // nx))
        if cur_run and cur_layer is not None:
            runs.append((cur_layer, cur_run))

        pin_lookup: dict[int, tuple[float, float]] = {}
        for p in pins:
            for st in p["cells"]:
                pin_lookup[st] = (p["cx"], p["cy"])

        chunks: list[dict[str, Any]] = []
        last_idx = len(runs) - 1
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
            if r_idx == 0:
                snap = pin_lookup.get(path[0])
                if snap is not None:
                    sc = [round(snap[0], 3), round(snap[1], 3)]
                    if abs(sc[0] - coords[0][0]) > 1e-6 or abs(sc[1] - coords[0][1]) > 1e-6:
                        coords.insert(0, sc)
            if r_idx == last_idx:
                snap = pin_lookup.get(path[-1])
                if snap is not None:
                    sc = [round(snap[0], 3), round(snap[1], 3)]
                    if abs(sc[0] - coords[-1][0]) > 1e-6 or abs(sc[1] - coords[-1][1]) > 1e-6:
                        coords.append(sc)
            length = 0.0
            for a_, b_ in zip(coords, coords[1:]):
                length += math.hypot(b_[0] - a_[0], b_[1] - a_[1])
            if length < 0.01:
                continue
            chunks.append({
                "net": net["name"],
                "net_id": net_id,
                "net_class": net.get("class", "signal"),
                "layer": "top" if layer == 0 else "bottom",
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
            "layer_length_mm": {"top": 0.0, "bottom": 0.0},
        }
        self.net_stats[net_id] = stats
        for m in missing:
            self.unrouted.append({"net": name, "net_id": net_id, "pins": [m], "reason": "missing pad"})
        if len(pins) < 2:
            stats["routed_pins"] = len(pins)
            stats["unrouted_connections"] = stats["connections"]
            return

        comps: list[dict[str, Any]] = [{"pins": [idx], "cells": set(p["cells"])} for idx, p in enumerate(pins)]
        while len(comps) > 1:
            # Pick the closest pair of copper islands (Prim style).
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
            # Grow from the smaller island (cheap start heap) toward the other.
            if len(ca["cells"]) <= len(cb["cells"]):
                start_c, goal_c = ca, cb
            else:
                start_c, goal_c = cb, ca
            path = self._astar(net_id, halo_cls, start_c["cells"], goal_c["cells"])
            if path is None:
                # Unreachable pair. Drop the weaker island and keep growing.
                ka = (len(ca["pins"]), len(ca["cells"]))
                kb = (len(cb["pins"]), len(cb["cells"]))
                dropped = cb if ka >= kb else ca
                comps = [c for c in comps if c is not dropped]
                stats["unrouted_connections"] += 1
                self.unrouted.append({
                    "net": name,
                    "net_id": net_id,
                    "pins": [f"{pins[i]['key'][0]}.{pins[i]['key'][1]}" for i in dropped["pins"]],
                    "reason": "no path",
                })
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
    order_a = signals_short + power
    order_b = power + signals_short
    order_c = signals_long + power
    if strategy == "fast":
        return [(order_a, None)]
    if strategy == "balanced":
        return [(order_a, None), (order_b, None)]
    if strategy == "quality":
        return [(order_a, None), (order_b, None), (order_c, None)]
    # dense
    return [(order_a, 8.0), (order_b, 8.0), (order_c, 6.0)]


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


def _critical_first_order(design: dict[str, Any], failed: set[str], variant: int = 0) -> list[dict[str, Any]]:
    """Rip-up heuristic: route the nets that failed the previous pass first."""
    comp_pos = {c["ref"]: (float(c["x"]), float(c["y"])) for c in design["components"]}
    critical = [n for n in design["nets"] if str(n.get("name") or "") in failed]
    rest = [n for n in design["nets"] if str(n.get("name") or "") not in failed]
    rest.sort(key=lambda n: (_net_span(n, comp_pos), len(n.get("pins") or []), str(n.get("name") or "")))
    if variant % 2:
        rest.reverse()
    return critical + rest


def _run_pass(
    design: dict[str, Any],
    spec: dict[str, Any],
    strategy: str,
    order: list[dict[str, Any]],
    via_cost: float | None = None,
) -> dict[str, Any]:
    board = _Board(design, spec, strategy)
    if via_cost is not None:
        board.via_cost_cells = float(via_cost)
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
            key = str(nid)
            _ = key
            stats_by_net[nid] = {
                "net": net["name"], "net_id": nid, "width": float(net["width"]),
                "pins": len({(p["ref"], str(p["pad"])) for p in net["pins"]}),
                "pins_expected": len({(p["ref"], str(p["pad"])) for p in net["pins"]}),
                "connections": max(0, len({(p["ref"], str(p["pad"])) for p in net["pins"]}) - 1),
                "routed_connections": 0,
                "unrouted_connections": max(0, len({(p["ref"], str(p["pad"])) for p in net["pins"]}) - 1),
                "routed_pins": 0, "length_mm": 0.0, "vias": 0,
                "layer_length_mm": {"top": 0.0, "bottom": 0.0},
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
    """Auto-route the whole board (multi-pass, keeps the best result)."""
    started = time.time()
    strategy = str(spec.get("route_strategy") or "balanced")
    jobs = list(_net_orders(design, strategy))
    if only_orders is not None:
        jobs = [jobs[i] for i in only_orders if 0 <= i < len(jobs)]
    else:
        extra = {"fast": 0, "balanced": 4, "quality": 6, "dense": 4}.get(strategy, 4)
        if extra > 0:
            # Seeded restarts: net order strongly influences completion in the
            # congested fine-pitch area, so try a few shuffled orders and keep
            # the best result.
            seeds = (42, 7, 2024, 31415, 2718, 8887)
            for k in range(extra):
                rng = random.Random(seeds[k % len(seeds)])
                vc = None
                if strategy == "dense":
                    vc = 6.0 if k % 2 == 0 else 8.0
                jobs.append((_shuffled_order(design, rng, k), vc))
    best: dict[str, Any] | None = None
    best_key: tuple[int, int, float] | None = None
    pass_details: list[dict[str, Any]] = []
    passes = 0
    raw_traces = []
    for order, vc in jobs:
        passes += 1
        t0 = time.time()
        res = _run_pass(design, spec, strategy, order, via_cost=vc)
        s = res["summary"]
        pass_ms = int((time.time() - t0) * 1000)
        pass_details.append({
            "pass": passes,
            "via_cost": vc,
            "routed_connections": s["routed_connections"],
            "unrouted_connections": s["unrouted_connections"],
            "via_count": s["via_count"],
            "wire_length_mm": s["wire_length_mm"],
            "pass_ms": pass_ms,
        })
        key = (s["unrouted_connections"], s["via_count"], s["wire_length_mm"])
        if best is None or best_key is None or key < best_key:
            best = res
            best_key = key
        if s["unrouted_connections"] == 0:
            break
    # ---- rip-up and reroute: prioritise the nets that failed the last pass ----
    rip_up_runs = 0
    if best is not None and best_key is not None and best_key[0] > 0 and spec.get("rip_up", True):
        for k in range(max(0, min(int(spec.get("rip_up_passes", 3)), 8))):
            failed = {str(u.get("net") or "") for u in (best.get("unrouted") or []) if u.get("net")}
            if not failed:
                break
            order = _critical_first_order(design, failed, k)
            vc = (None, 3.0, 9.0, 18.0)[k % 4]
            passes += 1
            t0 = time.time()
            res = _run_pass(design, spec, strategy, order, via_cost=vc)
            s = res["summary"]
            pass_details.append({
                "pass": passes, "via_cost": vc, "rip_up": True,
                "routed_connections": s["routed_connections"],
                "unrouted_connections": s["unrouted_connections"],
                "via_count": s["via_count"], "wire_length_mm": s["wire_length_mm"],
                "pass_ms": int((time.time() - t0) * 1000),
            })
            key = (s["unrouted_connections"], s["via_count"], s["wire_length_mm"])
            if key < best_key:
                best, best_key = res, key
            rip_up_runs += 1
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
    summary["pass_details"] = pass_details
    summary["layers"] = 2
    summary["chamfer"] = bool(chamfer_used)
    summary["board_w"] = float(spec.get("actual_width_mm") or spec["width_mm"])
    summary["board_h"] = float(spec.get("actual_height_mm") or spec["height_mm"])
    summary["top_length_mm"] = round(sum(t.get("length_mm", 0.0) for t in traces if t["layer"] == "top"), 2)
    summary["bottom_length_mm"] = round(sum(t.get("length_mm", 0.0) for t in traces if t["layer"] == "bottom"), 2)
    return {
        "traces": traces,
        "vias": best["vias"],
        "net_stats": best["net_stats"],
        "unrouted": best["unrouted"],
        "summary": summary,
    }
