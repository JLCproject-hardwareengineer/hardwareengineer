"""Geometric connectivity for schematics. Shared by the file parser and the live snapshot.

Wires are polylines of segments; a pin or a global net flag joins a net when its anchor point lies on a wire
endpoint or in the interior of a segment (T-junction). Named segments and flags give net names; unnamed groups with
two or more pin terminals get a deterministic automatic name. Results are approximate for offline files and are
authoritative only when produced by the EDA netlist (live mode).
"""

from __future__ import annotations

from dataclasses import dataclass, field

TOL = 0.05
POINT_DECIMALS = 2


@dataclass(frozen=True)
class PinGeom:
    component_id: str
    designator: str | None
    number: str
    x: float
    y: float
    nc: bool = False


@dataclass(frozen=True)
class SegmentGeom:
    x1: float
    y1: float
    x2: float
    y2: float
    net: str | None = None
    wire_id: str = ""


@dataclass(frozen=True)
class FlagGeom:
    name: str
    x: float
    y: float
    component_id: str = ""


@dataclass
class Connectivity:
    pin_nets: dict[tuple[str, str], str | None] = field(default_factory=dict)
    nets: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    flag_nets: set[str] = field(default_factory=set)
    conflicts: list[dict[str, object]] = field(default_factory=list)


class _Dsu:
    def __init__(self) -> None:
        self.parent: dict[tuple[float, float], tuple[float, float]] = {}

    def add(self, key: tuple[float, float]) -> None:
        self.parent.setdefault(key, key)

    def find(self, key: tuple[float, float]) -> tuple[float, float]:
        root = key
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[key] != root:
            nxt = self.parent[key]
            self.parent[key] = root
            key = nxt
        return root

    def union(self, a: tuple[float, float], b: tuple[float, float]) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _key(x: float, y: float) -> tuple[float, float]:
    return (round(x, POINT_DECIMALS), round(y, POINT_DECIMALS))


def _on_segment(px: float, py: float, seg: SegmentGeom) -> bool:
    minx, maxx = sorted((seg.x1, seg.x2))
    miny, maxy = sorted((seg.y1, seg.y2))
    if px < minx - TOL or px > maxx + TOL or py < miny - TOL or py > maxy + TOL:
        return False
    dx, dy = seg.x2 - seg.x1, seg.y2 - seg.y1
    length_sq = dx * dx + dy * dy
    if length_sq == 0:
        return abs(px - seg.x1) <= TOL and abs(py - seg.y1) <= TOL
    cross = (px - seg.x1) * dy - (py - seg.y1) * dx
    return abs(cross) / length_sq ** 0.5 <= TOL


def resolve(pins: list[PinGeom], segments: list[SegmentGeom], flags: list[FlagGeom]) -> Connectivity:
    dsu = _Dsu()
    for seg in segments:
        a, b = _key(seg.x1, seg.y1), _key(seg.x2, seg.y2)
        dsu.add(a)
        dsu.add(b)
        dsu.union(a, b)
    anchors = [_key(p.x, p.y) for p in pins] + [_key(f.x, f.y) for f in flags]
    for key in anchors:
        dsu.add(key)
    endpoints = [_key(s.x1, s.y1) for s in segments] + [_key(s.x2, s.y2) for s in segments]
    for point in anchors + endpoints:
        for seg in segments:
            if _key(seg.x1, seg.y1) == point or _key(seg.x2, seg.y2) == point:
                continue
            if _on_segment(point[0], point[1], seg):
                dsu.union(point, _key(seg.x1, seg.y1))

    names: dict[tuple[float, float], set[str]] = {}
    for seg in segments:
        if seg.net:
            names.setdefault(dsu.find(_key(seg.x1, seg.y1)), set()).add(seg.net)
    for flag in flags:
        names.setdefault(dsu.find(_key(flag.x, flag.y)), set()).add(flag.name)

    terminals: dict[tuple[float, float], list[PinGeom]] = {}
    for pin in pins:
        if pin.nc:
            continue
        terminals.setdefault(dsu.find(_key(pin.x, pin.y)), []).append(pin)

    result = Connectivity()
    group_net: dict[tuple[float, float], str | None] = {}
    roots = set(names) | set(terminals)
    for root in roots:
        candidates = sorted(names.get(root, set()))
        group_pins = terminals.get(root, [])
        named = [p for p in group_pins if p.designator]
        if candidates:
            net = candidates[0]
            if len(candidates) > 1:
                result.conflicts.append({"net": net, "names": candidates})
        elif len(group_pins) >= 2:
            seed = min(group_pins, key=lambda p: ((p.designator or p.component_id), p.number))
            net = f"N${seed.designator or seed.component_id}.{seed.number}"
        else:
            net = None
        group_net[root] = net
        if net:
            members = result.nets.setdefault(net, [])
            for pin in group_pins:
                if pin.designator:
                    members.append((pin.designator, pin.number))
            if not group_pins:
                result.flag_nets.add(net)

    for pin in pins:
        key = (pin.component_id, pin.number)
        if pin.nc:
            result.pin_nets[key] = None
            continue
        result.pin_nets[key] = group_net.get(dsu.find(_key(pin.x, pin.y)))
    for members in result.nets.values():
        members.sort()
    return result
