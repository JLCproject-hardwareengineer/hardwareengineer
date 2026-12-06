"""Minimal, deterministic EasyEDA Pro (嘉立创 EDA 专业版) folder-project writer.

The writer emits the public ``.eprj3`` folder format: an index file, one schematic container with embedded symbol /
device documents and one PCB container with embedded footprint / device documents.  It intentionally supports only the
small, well-understood subset needed by generated reference circuits (two-pin symbols, a header, power flags, wires,
tracks), so every field stays reviewable.  The detailed format rules come from the repository's EasyEDA format skill
and the official ``easyeda/easyeda-eprj3-format`` example; the writer is validated by the Node ``validate.js`` gate in
the test suite when Node is available.

Coordinates: schematic units are 10 mil, PCB units are mil, rotations are degrees CCW, Y grows upward.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

PART_ID = "pid8a0e77bacb214e"
PCB_TEMPLATE = Path(__file__).resolve().parent.parent / "data" / "easyeda" / "pcb_preamble.json"

# (pin number, pin name, x, y, rotation) in schematic units
PIN_SPECS: dict[str, list[tuple[str, str, float, float, int]]] = {
    "reg3": [("1", "GND", 0, -32, 270), ("2", "VOUT", 32, 0, 180),
             ("3", "VIN", -32, 0, 0), ("4", "TAB", 0, 32, 90)],
    "ic5": [("1", "A", -30, 10, 0), ("2", "B", -30, -10, 0),
            ("3", "GND", 0, -30, 270), ("4", "Y", 30, -10, 180), ("5", "VCC", 0, 30, 90)],
    "ic8": [("1", "1", -30, 30, 0), ("2", "2", -30, 10, 0), ("3", "3", -30, -10, 0),
            ("4", "4", -30, -30, 0), ("5", "5", 30, -30, 180), ("6", "6", 30, -10, 180),
            ("7", "7", 30, 10, 180), ("8", "8", 30, 30, 180)],
    "ic14": [("1", "1", -30, 60, 0), ("2", "2", -30, 40, 0), ("3", "3", -30, 20, 0),
             ("4", "4", -30, 0, 0), ("5", "5", -30, -20, 0), ("6", "6", -30, -40, 0),
             ("7", "7", -30, -60, 0), ("8", "8", 30, -60, 180), ("9", "9", 30, -40, 180),
             ("10", "10", 30, -20, 180), ("11", "11", 30, 0, 180), ("12", "12", 30, 20, 180),
             ("13", "13", 30, 40, 180), ("14", "14", 30, 60, 180)],
    "ic16": [("1", "1", -30, 70, 0), ("2", "2", -30, 50, 0), ("3", "3", -30, 30, 0),
             ("4", "4", -30, 10, 0), ("5", "5", -30, -10, 0), ("6", "6", -30, -30, 0),
             ("7", "7", -30, -50, 0), ("8", "8", -30, -70, 0), ("9", "9", 30, -70, 180),
             ("10", "10", 30, -50, 180), ("11", "11", 30, -30, 180), ("12", "12", 30, -10, 180),
             ("13", "13", 30, 10, 180), ("14", "14", 30, 30, 180), ("15", "15", 30, 50, 180),
             ("16", "16", 30, 70, 180)],
}
LAYER_RECORDS = [
    (1, "TOP", "Top Layer", "#FF0000", "#7F0000"),
    (2, "BOTTOM", "Bottom Layer", "#0000FF", "#00007F"),
    (3, "TOP_SILK", "Top Silkscreen Layer", "#FFCC00", "#7F6600"),
    (4, "BOT_SILK", "Bottom Silkscreen Layer", "#66CC33", "#336619"),
    (7, "TOP_PASTE_MASK", "Top Paste Mask Layer", "#808080", "#404040"),
    (8, "BOT_PASTE_MASK", "Bottom Paste Mask Layer", "#800000", "#400000"),
    (5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", "#800080", "#400040"),
    (6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", "#AA00FF", "#55007F"),
    (13, "DOCUMENT", "Document Layer", "#FFFFFF", "#7F7F7F"),
    (11, "OUTLINE", "Board Outline Layer", "#FF00FF", "#7F007F"),
    (12, "MULTI", "Multi-Layer", "#C0C0C0", "#606060"),
    (9, "TOP_ASSEMBLY", "Top Assembly Layer", "#33CC99", "#19664C"),
    (10, "BOT_ASSEMBLY", "Bottom Assembly Layer", "#5555FF", "#2A2A7F"),
    (14, "MECHANICAL", "Mechanical Layer", "#F022F0", "#781178"),
    (52, "COMPONENT_MODEL", "Component Model Layer", "#FFFFFF", "#7F7F7F"),
    (48, "COMPONENT_SHAPE", "Component Shape Layer", "#00CCCC", "#006666"),
    (51, "PIN_FLOATING", "Pin Floating Layer", "#FF99FF", "#7F4C7F"),
    (49, "COMPONENT_MARKING", "Component Marking Layer", "#66FFCC", "#337F66"),
    (50, "PIN_SOLDERING", "Pin Soldering Layer", "#CC9999", "#664C4C"),
]


@dataclass
class Pad:
    num: str
    x: float
    y: float
    width: float
    height: float
    hole: float | None = None
    elem_id: str = ""


@dataclass
class Part:
    designator: str
    value: str
    footprint: str
    kind: str
    pins: dict[str, str]
    x: float
    y: float
    pcb_x: float
    pcb_y: float
    pcb_angle: float = 0.0
    lcsc: str = ""
    mpn: str = ""
    name: str = ""
    rotation: float = 0.0


@dataclass(frozen=True)
class PowerFlag:
    net: str
    x: float
    y: float
    style: str = "up"  # up = VCC-like, down = GND-like


@dataclass(frozen=True)
class Wire:
    net: str
    points: tuple[tuple[float, float], ...]


@dataclass
class Track:
    net: str
    points: tuple[tuple[float, float], ...]
    width: float = 12.0
    layer: int = 1


@dataclass
class CircuitSpec:
    name: str
    title: str
    parts: list[Part] = field(default_factory=list)
    powers: list[PowerFlag] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    board_width: float = 2200.0
    board_height: float = 1500.0
    sheet: str = "P1"
    schematic: str = "Schematic1"
    pcb: str = "PCB1"
    bom: list[dict[str, str]] = field(default_factory=list)


# ---------------------------------------------------------------------------------------------------------------
# record helpers
# ---------------------------------------------------------------------------------------------------------------
def _compact(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str)


def _record(kind: str, ticket: int, ident: str, body: Any) -> str:
    head = {"type": kind, "ticket": ticket, "id": ident}
    if body is None:
        return _compact(head) + "|||"
    return _compact(head) + "||" + _compact(body) + "|"


def _doc_head_body(doc_type: str, client: str, uuid: str, ms: int) -> str:
    return _compact({"docType": doc_type, "client": client, "uuid": uuid, "updateTime": ms,
                     "version": str(ms), "editVersion": "4.1.93", "user": {}})


class _Ids:
    def __init__(self, seed: str) -> None:
        self.seed = seed

    def h(self, tag: str, size: int = 16) -> str:
        return hashlib.md5(f"{self.seed}|{tag}".encode("utf-8")).hexdigest()[:size]

    def compat(self, tag: str) -> str:
        """16-hex, avoiding a leading digit for clients that expect an identifier-like id."""
        value = self.h(tag, 16)
        return ("a" + value[1:]) if value[0].isdigit() else value


class _Doc:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.ticket = 1

    def head(self, doc_type: str, client: str, uuid: str, ms: int) -> None:
        self.lines.append(_compact({"type": "DOCHEAD", "ticket": 1}) + "||" +
                         _doc_head_body(doc_type, client, uuid, ms) + "|")

    def add(self, kind: str, ident: str, body: Any) -> str:
        self.ticket += 1
        self.lines.append(_record(kind, self.ticket, ident, body))
        return ident

    def elem(self, kind: str, body: Any) -> str:
        self.ticket += 1
        ident = f"e{self.ticket}"
        self.lines.append(_record(kind, self.ticket, ident, body))
        return ident

    def raw(self, line: str) -> None:
        self.lines.append(line)


# ---------------------------------------------------------------------------------------------------------------
# library documents
# ---------------------------------------------------------------------------------------------------------------
def _graphic_rect(doc: _Doc, x1: float, y1: float, x2: float, y2: float, z: int) -> None:
    doc.elem("RECT", {
        "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": z,
        "dotX1": x1, "dotY1": y1, "dotX2": x2, "dotY2": y2, "radiusX": 0, "radiusY": 0, "rotation": 0,
        "strokeColor": None, "strokeStyle": "SOLID", "fillColor": None, "strokeWidth": 1, "fillStyle": "NONE",
    })


def _graphic_poly(doc: _Doc, points: Sequence[tuple[float, float]], z: int, *, closed: bool = False) -> None:
    doc.elem("POLY", {
        "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": z,
        "points": [{"x": x, "y": y} for x, y in points], "closed": closed,
        "strokeColor": None, "strokeStyle": "SOLID", "fillColor": None, "strokeWidth": None, "fillStyle": None,
    })


def _pin(doc: _Doc, number: str, name: str, x: float, y: float, rotation: int, *, z: int,
         length: int = 10, pin_type: str = "Undefined") -> None:
    pin_id = doc.elem("PIN", {
        "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": z,
        "display": True, "x": x, "y": y, "length": length, "rotation": rotation,
        "color": None, "pinShape": "NONE",
    })
    align = "RIGHT_BOTTOM" if rotation == 180 else "LEFT_BOTTOM"
    number_align = "LEFT_BOTTOM" if rotation == 180 else "RIGHT_BOTTOM"
    for key, value, position, font_size in (
        ("Pin Name", name, align, 9.72222),
        ("Pin Number", number, number_align, 9.72222),
        ("Pin Type", pin_type, "LEFT_BOTTOM", 6.75),
    ):
        doc.add("ATTR", f"p{doc.ticket + 1:015x}"[-16:], {
            "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": z + 1,
            "parentId": pin_id, "key": key, "value": value,
            "keyVisible": False, "valueVisible": False, "x": None, "y": None, "rotation": 0,
            "color": None, "fillColor": None, "fontFamily": None, "fontSize": font_size,
            "strikeout": False, "underline": False, "italic": False, "fontWeight": False,
            "align": position, "version": "2.0",
        })


def _renumber(lines: list[str], start: int = 2) -> list[str]:
    """Rewrite record tickets sequentially; ids and bodies stay untouched."""
    out: list[str] = []
    ticket = start
    for line in lines:
        head_text = line.split("||", 1)[0]
        try:
            head = json.loads(head_text)
        except ValueError:
            out.append(line)
            continue
        if isinstance(head, dict) and head.get("type") != "DOCHEAD":
            head["ticket"] = ticket
            ticket += 1
            body = line.split("||", 1)[1] if "||" in line else ""
            out.append(_compact(head) + "||" + body)
        else:
            out.append(line)
    return out


def _symbol_doc(uid: str, client: str, ms: int, kind: str, title: str, designator: str,
                source: str) -> list[str]:
    doc = _Doc()
    doc.head("SYMBOL", client, uid, ms)
    doc.add("META", "META", {"title": title, "description": "", "tags": [], "docType": 2, "source": source})
    doc.add("CANVAS", "CANVAS", {"originX": 0, "originY": 0, "yAxisDirection": "up"})
    if kind == "res":
        doc.add("PART", PART_ID, {"BBOX": [-10, -4, 10, 4], "title": ""})
        _graphic_rect(doc, -10, -4, 10, 4, 1)
        _pin(doc, "1", "1", -20, 0, 0, z=2)
        _pin(doc, "2", "2", 20, 0, 180, z=5)
    elif kind == "led":
        doc.add("PART", PART_ID, {"BBOX": [-10, -8, 10, 8], "title": "LED.1"})
        _graphic_poly(doc, [(-5, -7), (5, 0), (-5, 7), (-5, -7)], 1)
        _graphic_poly(doc, [(5, -7), (5, 7)], 2)
        _graphic_poly(doc, [(-10, 0), (-5, 0)], 3)
        _graphic_poly(doc, [(5, 0), (10, 0)], 4)
        _pin(doc, "1", "A", -20, 0, 0, z=5)
        _pin(doc, "2", "K", 20, 0, 180, z=8)
    elif kind == "hdr2":
        doc.add("PART", PART_ID, {"BBOX": [-10, -8, 10, 8], "title": ""})
        _graphic_rect(doc, -10, -8, 10, 8, 1)
        _graphic_rect(doc, -15, -10, 15, 10, 2)
        _pin(doc, "1", "1", -30, 0, 0, z=3)
        _pin(doc, "2", "2", 30, 0, 180, z=6)
    elif kind == "cap":
        doc.add("PART", PART_ID, {"BBOX": [-8, -10, 8, 10], "title": ""})
        _graphic_poly(doc, [(-5, -8), (5, -8)], 1)
        _graphic_poly(doc, [(-5, 8), (5, 8)], 2)
        _graphic_poly(doc, [(-20, 0), (-5, 0)], 3)
        _graphic_poly(doc, [(5, 0), (20, 0)], 4)
        _pin(doc, "1", "1", -20, 0, 0, z=5)
        _pin(doc, "2", "2", 20, 0, 180, z=8)
    elif kind in ("reg3", "ic5", "ic8", "ic14", "ic16"):
        pins = PIN_SPECS[kind]
        body_x = {"reg3": 18, "ic5": 20, "ic8": 20, "ic14": 20, "ic16": 20}[kind]
        body_y = {"reg3": 20, "ic5": 20, "ic8": 35, "ic14": 65, "ic16": 75}[kind]
        doc.add("PART", PART_ID, {"BBOX": [-body_x, -body_y, body_x, body_y], "title": ""})
        _graphic_rect(doc, -body_x, -body_y, body_x, body_y, 1)
        for index, (number, name, x, y, rotation) in enumerate(pins, start=2):
            _pin(doc, number, name, x, y, rotation, z=index)
    else:  # pragma: no cover - guarded by the circuit builder
        raise ValueError(f"unsupported symbol kind {kind}")
    doc.add("ATTR", f"n{doc.ticket:015x}"[-16:], {
        "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": doc.ticket + 1,
        "parentId": "", "key": "Name", "value": title, "keyVisible": False, "valueVisible": False,
        "x": None, "y": None, "rotation": 0, "color": None, "fillColor": None, "fontFamily": None,
        "fontSize": 6.75, "strikeout": False, "underline": False, "italic": False, "fontWeight": False,
        "align": "LEFT_BOTTOM", "version": "2.0",
    })
    doc.add("ATTR", f"d{doc.ticket:015x}"[-16:], {
        "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": doc.ticket + 1,
        "parentId": "", "key": "Designator", "value": f"{designator}?", "keyVisible": False,
        "valueVisible": False, "x": None, "y": None, "rotation": 0, "color": None, "fillColor": None,
        "fontFamily": None, "fontSize": 6.75, "strikeout": False, "underline": False, "italic": False,
        "fontWeight": False, "align": "LEFT_BOTTOM", "version": "2.0",
    })
    return doc.lines


def _power_symbol_doc(uid: str, client: str, ms: int, net: str, style: str, source: str) -> list[str]:
    doc = _Doc()
    doc.head("SYMBOL", client, uid, ms)
    doc.add("META", "META", {"title": f"Power-{net}", "description": "", "tags": ["特殊器件", "网络标识"],
                             "docType": 18, "source": source})
    doc.add("CANVAS", "CANVAS", {"originX": 0, "originY": 0, "yAxisDirection": "up"})
    down = style == "down"
    doc.add("PART", PART_ID, {"BBOX": [-10, 0, 10, -19] if down else [-5, 10, 5, 0], "title": ""})
    pin_id = doc.elem("PIN", {
        "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": 3,
        "display": True, "x": 0, "y": 0, "length": 10 if down else 5, "rotation": 270 if down else 90,
        "color": None, "pinShape": "NONE",
    })
    for index, (key, value) in enumerate((("Pin Name", f"Power-{net}"), ("Pin Number", "1"), ("Pin Type", "IN"))):
        doc.add("ATTR", f"p{index}{doc.ticket:013x}"[-16:], {
            "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": 4 + index,
            "parentId": pin_id, "key": key, "value": value, "keyVisible": False, "valueVisible": False,
            "x": None, "y": None, "rotation": 90 if down else 0, "color": None, "fillColor": None,
            "fontFamily": None, "fontSize": None, "strikeout": None, "underline": None, "italic": None,
            "fontWeight": None, "align": None,
        })
    bars = ([[(-10, -10), (10, -10)], [(-1, -19), (1, -19)], [(-4, -16), (4, -16)], [(-7, -13), (7, -13)]]
            if down else [[(-5, 10), (5, 10)], [(0, 10), (0, 5)]])
    for index, points in enumerate(bars):
        _graphic_poly(doc, points, 8 + index)
    for key, value in (("Name", net), ("Global Net Name", net)):
        doc.add("ATTR", f"{'g' if key.startswith('Global') else 'n'}{doc.ticket:015x}"[-16:], {
            "partId": PART_ID, "groupId": "", "locked": False, "yAxisDirection": "up", "zIndex": 9 if key == "Name" else 11,
            "parentId": "", "key": key, "value": value, "keyVisible": False, "valueVisible": True,
            "x": 0, "y": (-19 if down else 10), "rotation": 0, "color": None, "fillColor": None,
            "fontFamily": None, "fontSize": None, "strikeout": None, "underline": None, "italic": None,
            "fontWeight": None, "align": "CENTER_TOP" if down else "CENTER_BOTTOM",
        })
    return doc.lines


def _footprint_shape(kind: str) -> tuple[float, float, list[Pad], list[list[tuple[float, float]]], list[tuple[float, float]]]:
    """Return (width, height, pads, silk polylines, courtyard rectangle) in mil."""
    if kind == "res":
        pads = [Pad("1", -29.66, 0, 31.75, 34.02), Pad("2", 29.66, 0, 31.75, 34.02)]
        silk = [[(-16.78, -26.0), (16.78, -26.0)], [(16.78, -26.0), (16.78, 26.0)],
                [(16.78, 26.0), (-16.78, 26.0)], [(-16.78, 26.0), (-16.78, -26.0)]]
        return 63.0, 52.0, pads, silk, [(-31.5, -15.75), (31.5, -15.75), (31.5, 15.75), (-31.5, 15.75)]
    if kind == "led":
        pads = [Pad("1", -31.1, 0, 33.46, 37.4), Pad("2", 31.1, 0, 33.46, 37.4)]
        silk = [[(-19.69, -19.69), (-19.69, 19.69)], [(-19.69, 19.69), (19.69, 19.69)],
                [(-19.69, -19.69), (19.69, -19.69)]]
        return 65.0, 40.0, pads, silk, [(-34.65, -19.69), (34.65, -19.69), (34.65, 19.69), (-34.65, 19.69)]
    if kind == "hdr2":
        pads = [Pad("1", -50.0, 0, 70.0, 70.0, 40.0), Pad("2", 50.0, 0, 70.0, 70.0, 40.0)]
        silk = [[(-25.0, -35.0), (25.0, -35.0), (25.0, 35.0), (-25.0, 35.0), (-25.0, -35.0)]]
        return 140.0, 90.0, pads, silk, [(-85.0, -45.0), (85.0, -45.0), (85.0, 45.0), (-85.0, 45.0)]
    if kind == "cap":
        pads = [Pad("1", -29.66, 0, 31.75, 34.02), Pad("2", 29.66, 0, 31.75, 34.02)]
        silk = [[(-16.78, -26.0), (16.78, -26.0)], [(16.78, 26.0), (-16.78, 26.0)]]
        return 63.0, 52.0, pads, silk, [(-31.5, -15.75), (31.5, -15.75), (31.5, 15.75), (-31.5, 15.75)]
    if kind == "reg3":
        pads = [Pad("1", -90.0, -55.0, 60.0, 35.0), Pad("2", 0.0, -55.0, 60.0, 35.0),
                Pad("3", 90.0, -55.0, 60.0, 35.0), Pad("4", 0.0, 55.0, 120.0, 80.0)]
        silk = [[(-105.0, -35.0), (105.0, -35.0), (105.0, 35.0), (-105.0, 35.0), (-105.0, -35.0)]]
        return 220.0, 110.0, pads, silk, [(-115.0, -70.0), (115.0, -70.0), (115.0, 70.0), (-115.0, 70.0)]
    if kind == "ic5":
        pads = [Pad("1", -37.4, -45.0, 12.0, 24.0), Pad("2", 0.0, -45.0, 12.0, 24.0),
                Pad("3", 37.4, -45.0, 12.0, 24.0), Pad("4", 37.4, 45.0, 12.0, 24.0),
                Pad("5", -37.4, 45.0, 12.0, 24.0)]
        silk = [[(-55.0, -25.0), (55.0, -25.0), (55.0, 25.0), (-55.0, 25.0), (-55.0, -25.0)]]
        return 110.0, 90.0, pads, silk, [(-60.0, -50.0), (60.0, -50.0), (60.0, 50.0), (-60.0, 50.0)]
    if kind == "ic8":
        pads = []
        for index, y in enumerate((75.0, 25.0, -25.0, -75.0), start=1):
            pads.append(Pad(str(index), -90.0, y, 24.0, 24.0))
        for index, y in enumerate((-75.0, -25.0, 25.0, 75.0), start=5):
            pads.append(Pad(str(index), 90.0, y, 24.0, 24.0))
        silk = [[(-70.0, -100.0), (70.0, -100.0), (70.0, 100.0), (-70.0, 100.0), (-70.0, -100.0)]]
        return 180.0, 200.0, pads, silk, [(-105.0, -110.0), (105.0, -110.0), (105.0, 110.0), (-105.0, 110.0)]
    if kind in ("ic14", "ic16"):
        count = 14 if kind == "ic14" else 16
        half = count // 2
        pitch = 100.0
        top = (half - 1) * pitch / 2
        pads = []
        for index in range(half):
            pads.append(Pad(str(index + 1), -300.0, top - index * pitch, 60.0, 60.0, 32.0))
        for index in range(half):
            pads.append(Pad(str(count - index), 300.0, -top + index * pitch, 60.0, 60.0, 32.0))
        width = 420.0
        height = top + 80.0
        silk = [[(-width / 2, -height), (width / 2, -height), (width / 2, height), (-width / 2, height),
                 (-width / 2, -height)]]
        return width, height * 2, pads, silk, [(-width / 2 - 35, -height - 10), (width / 2 + 35, -height - 10),
                                               (width / 2 + 35, height + 10), (-width / 2 - 35, height + 10)]
    if kind == "tp":
        pads = [Pad("1", 0, 0, 60.0, 60.0, 30.0)]
        silk = []
        return 60.0, 60.0, pads, silk, [(-35.0, -35.0), (35.0, -35.0), (35.0, 35.0), (-35.0, 35.0)]
    raise ValueError(f"unsupported footprint kind {kind}")


def _footprint_doc(uid: str, client: str, ms: int, kind: str, title: str, designator: str,
                   source: str) -> tuple[list[str], list[Pad]]:
    doc = _Doc()
    doc.head("FOOTPRINT", client, uid, ms)
    doc.add("META", "META", {"title": title, "description": "", "tags": [], "source": source})
    for layer_id, layer_type, name, active, inactive in LAYER_RECORDS:
        doc.add("LAYER", f'["LAYER",{layer_id}]', {
            "layerType": layer_type, "layerName": name, "use": True, "show": True, "locked": False,
            "activeColor": active, "activateTransparency": 1, "inactiveColor": inactive,
            "inactiveTransparency": 1,
        })
    doc.add("ACTIVE_LAYER", "ACTIVE_LAYER", {"layerId": 1})
    doc.add("CANVAS", "CANVAS", {
        "originX": 0, "originY": 0, "unit": "mm", "gridXSize": 10, "gridYSize": 10,
        "snapXSize": 0.5, "snapYSize": 0.5, "gridType": "NONE", "multiGridType": "NONE",
        "highlightValue": 0.5, "layerBrightness": "NORMAL",
    })
    _, _, pads, silk, outline = _footprint_shape(kind)
    path = [outline[0][0], outline[0][1]]
    for x, y in outline[1:]:
        path += ["L", x, y]
    path += ["L", outline[0][0], outline[0][1]]
    doc.elem("POLY", {"groupId": 0, "netName": "", "layerId": 48, "width": 2, "path": path,
                      "locked": False, "zIndex": 1, "polyType": "NORMAL"})
    for index, line in enumerate(silk, start=2):
        doc.elem("POLY", {"groupId": 0, "netName": "", "layerId": 3, "width": 6,
                          "path": [line[0][0], line[0][1], "L", *[value for point in line[1:] for value in point]],
                          "locked": False, "zIndex": index, "polyType": "NORMAL"})
    for index, pad in enumerate(pads, start=2 + len(silk)):
        hole = None if pad.hole is None else {"holeType": "ROUND", "width": pad.hole, "height": pad.hole}
        elem_id = doc.elem("PAD", {
            "groupId": 0, "netName": "", "layerId": 12 if hole else 1, "num": pad.num,
            "centerX": pad.x, "centerY": pad.y, "padAngle": 0, "hole": hole,
            "defaultPad": ({"padType": "ELLIPSE", "width": pad.width, "height": pad.height}
                           if hole else
                           {"padType": "RECT", "width": pad.width, "height": pad.height, "radius": 0}),
            "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 90, "plated": True,
            "padType": "NORMAL", "topSolderExpansion": None, "bottomSolderExpansion": None,
            "topPasteExpansion": None, "bottomPasteExpansion": None, "locked": False,
            "zIndex": index, "connectMode": None, "spokeSpace": None, "spokeWidth": None,
            "spokeAngle": None, "padLen": 0,
        })
        pad.elem_id = elem_id
    for key, value in (("Footprint", title), ("Designator", f"{designator}?")):
        doc.add("ATTR", f"f{doc.ticket:015x}"[-16:], {
            "groupId": 0, "parentId": "", "layerId": 3, "x": None, "y": None, "key": key, "value": value,
            "keyVisible": False, "valueVisible": False, "fontFamily": "default", "fontSize": 67.5,
            "strokeWidth": 6, "bold": False, "italic": False, "origin": "LEFT_BOTTOM", "angle": 0,
            "reverse": False, "expansion": 0, "mirror": False, "locked": False, "zIndex": doc.ticket + 1,
        })
    doc.add("NET", '["NET",""]', {"netType": None, "specialColor": None, "retLine": True,
                                  "differentialName": None, "isPositiveNet": False,
                                  "equalLengthGroupName": None})
    return doc.lines, pads


def _device_doc(uid: str, client: str, ms: int, title: str, symbol_uuid: str, symbol_name: str,
                footprint_uuid: str | None, footprint_name: str | None, designator: str,
                source: str, *, power_net: str | None = None) -> list[str]:
    doc = _Doc()
    doc.head("DEVICE", client, uid, ms)
    attributes: dict[str, Any] = {"Symbol": symbol_uuid, "Name": title, "Description": "",
                                  "SymbolName": _compact({"name": symbol_name, "uuid": symbol_uuid, "source": ""})}
    if power_net:
        attributes["Global Net Name"] = power_net
        tags = ["特殊器件", "网络标识"]
    else:
        attributes["Designator"] = f"{designator}?"
        tags = []
        if footprint_uuid:
            attributes["Footprint"] = footprint_uuid
            attributes["FootprintName"] = _compact({"name": footprint_name or "", "uuid": footprint_uuid,
                                                    "source": ""})
    doc.add("META", "META", {"title": title, "tags": tags, "source": source, "images": [],
                             "attributes": attributes})
    return doc.lines


# ---------------------------------------------------------------------------------------------------------------
# schematic
# ---------------------------------------------------------------------------------------------------------------
def _attr_null(key: str, value: Any, parent: str, z: int, **over: Any) -> dict[str, Any]:
    body = {
        "x": None, "y": None, "rotation": None, "color": None, "fontFamily": None, "fontSize": None,
        "fontWeight": None, "italic": None, "underline": None, "align": None, "value": value,
        "keyVisible": None, "valueVisible": None, "key": key, "fillColor": None, "parentId": parent,
        "zIndex": z, "yAxisDirection": "up",
    }
    body.update(over)
    return body


def _attr_styled(over: dict[str, Any]) -> dict[str, Any]:
    body = {
        "x": None, "y": None, "rotation": 0, "color": None, "fontFamily": None, "fontSize": None,
        "fontWeight": None, "italic": None, "underline": None, "align": None, "value": None,
        "keyVisible": None, "valueVisible": None, "key": None, "fillColor": None, "parentId": None,
        "zIndex": None, "locked": False, "yAxisDirection": "up",
    }
    body.update(over)
    return body


def _component_block(part: Part, ids: _Ids, symbol_uuid: str, device_uuid: str, footprint_uuid: str | None,
                     z: int, unique: int) -> list[str]:
    doc = _Doc()
    comp_id = ids.compat(f"sch-comp-{part.designator}")
    doc.ticket = z
    doc.add("COMPONENT", comp_id, {
        "partId": PART_ID, "x": part.x, "y": part.y, "rotation": part.rotation, "isMirror": False,
        "attrs": {
            "Footprints": "[]", "Devices": "[]",
            "DeviceName": _compact({"uuid": device_uuid, "name": part.name or part.value or part.kind,
                                    "source": ""}),
            "FootprintName": None, "pinClass": {}, "differentialPairClass": {}, "Symbols": "[]",
        },
        "zIndex": z, "yAxisDirection": "up",
    })
    doc.add("ATTR", ids.compat(f"attr-symbol-{part.designator}"),
            _attr_null("Symbol", symbol_uuid, comp_id, 12))
    doc.add("ATTR", ids.compat(f"attr-device-{part.designator}"), _attr_null("Device", device_uuid, comp_id, -2))
    doc.add("ATTR", ids.compat(f"attr-uid-{part.designator}"), _attr_null("Unique ID", f"gge{unique}", comp_id, -5))
    doc.add("ATTR", ids.compat(f"attr-fp-{part.designator}"), _attr_null("Footprint", part.footprint, comp_id, -1))
    doc.add("ATTR", ids.compat(f"attr-rel-{part.designator}"), _attr_null("Relevance", "[]", comp_id, 2))
    doc.add("ATTR", ids.compat(f"attr-name-{part.designator}"), _attr_styled({
        "x": part.x - 10, "y": part.y - 14, "fontSize": 6.75, "fontWeight": False, "italic": False,
        "underline": False, "value": part.value, "valueVisible": True, "align": "LEFT_BOTTOM",
        "key": "Name", "parentId": comp_id, "zIndex": 10,
    }))
    doc.add("ATTR", ids.compat(f"attr-value-{part.designator}"), _attr_null(
        "Value", part.value, comp_id, 9, valueVisible=False))
    if part.mpn:
        doc.add("ATTR", ids.compat(f"attr-mpn-{part.designator}"), _attr_null(
            "Manufacturer Part", part.mpn, comp_id, 8))
    if part.lcsc:
        doc.add("ATTR", ids.compat(f"attr-lcsc-{part.designator}"), _attr_null(
            "Supplier Part", part.lcsc, comp_id, 7))
    doc.add("ATTR", ids.compat(f"attr-ref-{part.designator}"), _attr_styled({
        "x": part.x - 10, "y": part.y + 12, "fontSize": 6.75, "fontWeight": False, "italic": False,
        "underline": False, "value": part.designator, "valueVisible": True, "align": "LEFT_BOTTOM",
        "key": "Designator", "parentId": comp_id, "zIndex": 11,
    }))
    doc.add("ATTR", ids.compat(f"attr-reuse-{part.designator}"), _attr_null("Reuse Block", None, comp_id, 32))
    doc.add("ATTR", ids.compat(f"attr-group-{part.designator}"), _attr_null("Group ID", None, comp_id, 33))
    doc.add("ATTR", ids.compat(f"attr-channel-{part.designator}"), _attr_null("Channel ID", None, comp_id, 34))
    return doc.lines


def _power_block(flag: PowerFlag, ids: _Ids, symbol_uuid: str, device_uuid: str, z: int) -> list[str]:
    doc = _Doc()
    comp_id = ids.compat(f"sch-power-{flag.net}-{flag.x}-{flag.y}")
    doc.ticket = z
    doc.add("COMPONENT", comp_id, {
        "partId": PART_ID, "x": flag.x, "y": flag.y, "rotation": 0, "isMirror": False,
        "attrs": {"Footprints": "[]", "Devices": "[]", "DeviceName": None, "FootprintName": None},
        "zIndex": z, "yAxisDirection": "up",
    })
    down = flag.style == "down"
    doc.add("ATTR", ids.compat(f"pw-sym-{comp_id}"), _attr_styled({
        "x": flag.x, "y": flag.y + (-30 if down else 30), "fontSize": 10 if down else None,
        "value": symbol_uuid, "key": "Symbol", "parentId": comp_id, "zIndex": 1,
    }))
    doc.add("ATTR", ids.compat(f"pw-dev-{comp_id}"), _attr_null("Device", device_uuid, comp_id, 18 if down else 12))
    doc.add("ATTR", ids.compat(f"pw-rel-{comp_id}"), _attr_null("Relevance", "[]", comp_id, 0))
    doc.add("ATTR", ids.compat(f"pw-name-{comp_id}"), _attr_null(
        "Name", flag.net, comp_id, 3 if down else 9,
        x=flag.x, y=flag.y + (-19 if down else 10), align="CENTER_TOP" if down else "CENTER_BOTTOM"))
    doc.add("ATTR", ids.compat(f"pw-gnn-{comp_id}"), _attr_null(
        "Global Net Name", flag.net, comp_id, 17 if down else 11,
        x=flag.x, y=flag.y + (-19 if down else 10), align="CENTER_TOP" if down else "CENTER_BOTTOM"))
    return doc.lines


def _wire_block(wire: Wire, ids: _Ids, z: int) -> list[str]:
    doc = _Doc()
    doc.ticket = z
    wire_id = ids.compat(f"wire-{wire.net}-{wire.points[0]}-{len(wire.points)}")
    doc.add("WIRE", wire_id, {"zIndex": z, "yAxisDirection": "up"})
    for index, (start, end) in enumerate(zip(wire.points, wire.points[1:]), start=1):
        if start == end:
            continue
        doc.add("LINE", ids.compat(f"line-{wire_id}-{index}"), {
            "fillColor": None, "fillStyle": None, "strokeColor": None, "strokeStyle": None,
            "strokeWidth": None, "startX": start[0], "startY": start[1], "endX": end[0], "endY": end[1],
            "lineGroup": wire_id, "yAxisDirection": "up",
        })
    doc.add("ATTR", ids.compat(f"wire-stub-{wire_id}"), None)
    doc.add("ATTR", ids.compat(f"wire-rel-{wire_id}"), _attr_null("Relevance", "[]", wire_id, 6))
    last = wire.points[-1]
    prev = wire.points[-2] if len(wire.points) > 1 else last
    mid_x = (last[0] + prev[0]) / 2
    mid_y = (last[1] + prev[1]) / 2
    doc.add("ATTR", ids.compat(f"wire-net-{wire_id}"), _attr_null(
        "NET", wire.net, wire_id, 7, x=mid_x, y=mid_y, rotation=0, align="LEFT_MIDDLE",
        keyVisible=False, valueVisible=True))
    return doc.lines


def _sheet_document(spec: CircuitSpec, ids: _Ids, client: str, ms: int, schematic_uuid: str,
                    sheet_uuid: str, symbols: dict[str, str], devices: dict[str, str],
                    footprints: dict[str, str], power_docs: dict[str, tuple[str, str]],
                    frame_title: str) -> list[str]:
    doc = _Doc()
    doc.head("SCH_PAGE", client, sheet_uuid, ms)
    doc.add("META", "META", {"title": spec.sheet, "schematic": schematic_uuid, "source": "", "zIndex": 1})
    # A light page border + title: the official A4 frame is optional, and omitting it keeps this writer auditable.
    doc.add("RECT", ids.compat("page-border"), {
        "groupId": "", "locked": False, "zIndex": 0, "dotX1": 40, "dotY1": 30, "dotX2": 1120, "dotY2": 790,
        "radiusX": 0, "radiusY": 0, "rotation": 0, "yAxisDirection": "up", "strokeColor": None,
        "strokeStyle": "SOLID", "fillColor": None, "strokeWidth": 1, "fillStyle": "NONE",
    })
    doc.add("TEXT", ids.compat("page-title"), {
        "x": 60, "y": 760, "rotation": 0, "color": None, "fontFamily": None, "fontSize": 18,
        "fontWeight": None, "italic": None, "underline": None, "align": "LEFT_BOTTOM",
        "value": frame_title, "fillColor": None, "zIndex": 1, "groupId": "", "locked": False,
        "yAxisDirection": "up",
    })
    for index, note in enumerate(spec.notes[:6]):
        doc.add("TEXT", ids.compat(f"page-note-{index}"), {
            "x": 60, "y": 730 - index * 16, "rotation": 0, "color": None, "fontFamily": None, "fontSize": 8,
            "fontWeight": None, "italic": None, "underline": None, "align": "LEFT_BOTTOM",
            "value": note, "fillColor": None, "zIndex": 1, "groupId": "", "locked": False,
            "yAxisDirection": "up",
        })
    z = 2
    unique = 1
    for part in spec.parts:
        block = _component_block(part, ids, symbols[part.kind], devices[part.kind],
                                 footprints.get(part.kind), z, unique)
        doc.lines.extend(block)
        z += 1
        unique += 1
    for flag in spec.powers:
        symbol_uuid, device_uuid = power_docs[flag.net]
        doc.lines.extend(_power_block(flag, ids, symbol_uuid, device_uuid, z))
        z += 1
    for wire in spec.wires:
        doc.lines.extend(_wire_block(wire, ids, z))
        z += 1
    return _renumber(doc.lines, 2)


# ---------------------------------------------------------------------------------------------------------------
# PCB
# ---------------------------------------------------------------------------------------------------------------
def _load_pcb_template(board_width: float, board_height: float) -> list[str]:
    try:
        lines = json.loads(PCB_TEMPLATE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:  # pragma: no cover - packaging failure
        raise RuntimeError(f"PCB template missing: {PCB_TEMPLATE}: {exc}") from exc
    if not isinstance(lines, list) or not all(isinstance(item, str) for item in lines):
        raise RuntimeError("PCB template is not a list of record strings")
    return [line.replace(json.dumps(["R", 0, 1500, 2200, 1500, 0, 0]),
                         _compact(["R", 0, board_height, board_width, board_height, 0, 0]))
            for line in lines]


def _pcb_component_block(part: Part, ids: _Ids, pads: list[Pad], device_uuid: str,
                         footprint_uuid: str, unique: int) -> list[str]:
    doc = _Doc()
    comp_id = ids.compat(f"pcb-comp-{part.designator}")
    doc.add("COMPONENT", comp_id, {
        "partitionId": "", "groupId": 0, "layerId": 1, "x": part.pcb_x, "y": part.pcb_y,
        "angle": part.pcb_angle,
        "attrs": {"Reuse Block": "", "Group ID": "", "Channel ID": "", "Unique ID": f"gge{unique}",
                  "DeviceName": _compact({"name": part.name or part.value or part.kind, "source": "",
                                          "uuid": device_uuid})},
        "locked": False, "zIndex": -1, "pinSwap": False,
        "pinSwapInfo": {f"{comp_id}{pad.num}": {"pinClass": "", "differentialPairClass": ""} for pad in pads},
        "footprintPrimitives": True,
    })
    for pad in pads:
        net = part.pins.get(pad.num, "")
        doc.add("PAD_NET", _compact(["PAD_NET", comp_id, pad.num, pad.elem_id or f"{comp_id}e{pad.num}"]), {
            "partitionId": "", "padNet": net, "padLen": None, "propagationDelay": None, "attrsMap": {},
        })
    for key, value, visible in (("Footprint", footprint_uuid, False),
                                ("Designator", part.designator, True),
                                ("Device", device_uuid, False)):
        doc.add("ATTR", f"{comp_id}{key.lower()}", {
            "partitionId": "", "groupID": 0, "parentId": comp_id, "layerId": 3,
            "x": part.pcb_x if key == "Designator" else None,
            "y": part.pcb_y if key == "Designator" else None,
            "key": key, "value": value, "keyVisible": False, "valueVisible": visible,
            "fontFamily": "default", "fontSize": 45, "strokeWidth": 6, "bold": 0, "italic": 0,
            "origin": "LEFT_BOTTOM", "angle": 90, "reverse": False, "expansion": 0, "mirror": False,
            "locked": False, "zIndex": -1, "specialColor": None,
        })
    return doc.lines


def _track_lines(tracks: Iterable[Track], ids: _Ids) -> list[str]:
    lines: list[str] = []
    index = 0
    for track in tracks:
        for start, end in zip(track.points, track.points[1:]):
            if start == end:
                continue
            index += 1
            lines.append(_record("LINE", 5000 + index, ids.compat(f"track-{index}-{track.net}"), {
                "partitionId": "", "groupId": 0, "netName": track.net, "layerId": track.layer,
                "startX": start[0], "startY": start[1], "endX": end[0], "endY": end[1],
                "width": track.width, "locked": False, "zIndex": -1,
            }))
    return lines


# ---------------------------------------------------------------------------------------------------------------
# public writer
# ---------------------------------------------------------------------------------------------------------------
def write_project(spec: CircuitSpec, target: str | Path, *, overwrite: bool = False) -> dict[str, Any]:
    """Write a complete folder project and return paths + summary.

    ``target`` is the parent directory; the project is written to ``target/<spec.name>``.  Existing directories are
    only replaced with ``overwrite=True``; silent clobbering is never allowed.
    """
    if not spec.parts:
        raise ValueError("a circuit needs at least one part")
    root = Path(target).expanduser().resolve() / spec.name
    if root.exists() and any(root.iterdir()):
        if not overwrite:
            raise FileExistsError(f"project directory already exists: {root}")
        import shutil

        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    ids = _Ids(spec.name)
    now = int(time.time() * 1000)
    client = ids.h("client", 16)
    owner = ids.h("owner", 32)
    board_uuid = ids.compat("board")
    schematic_uuid = ids.compat("schematic")
    sheet_uuid = ids.compat("sheet")
    pcb_uuid = ids.compat("pcb")
    date_text = time.strftime("%Y-%m-%d %H:%M:%S")
    source = f"{ids.h('source', 32)}|{owner}"

    kinds = sorted({part.kind for part in spec.parts})
    symbols: dict[str, str] = {}
    devices: dict[str, str] = {}
    footprints: dict[str, str] = {}
    footprint_pads: dict[str, list[Pad]] = {}
    symbol_names = {"res": "RES", "led": "LED", "hdr2": "HDR-2P", "tp": "TEST_POINT",
                    "cap": "CAP", "reg3": "AMS1117", "ic5": "74LVC1G08", "ic8": "LM393",
                    "ic14": "74HC00", "ic16": "74HC595"}
    designators = {"res": "R", "led": "D", "hdr2": "J", "tp": "TP", "cap": "C", "reg3": "U",
                   "ic5": "U", "ic8": "U", "ic14": "U", "ic16": "U"}
    title_name = {"res": "R0603", "led": "LED0603", "hdr2": "HDR-2P_2.54mm", "tp": "TP0.5",
                  "cap": "C0603", "reg3": "SOT-223", "ic5": "SOT-23-5", "ic8": "SOIC-8",
                  "ic14": "DIP-14", "ic16": "DIP-16"}

    sym_lines: list[str] = []
    dev_lines: list[str] = []
    fp_lines: list[str] = []
    for kind in kinds:
        symbol_uuid = ids.compat(f"symbol-{kind}")
        footprint_uuid = ids.compat(f"footprint-{kind}")
        device_uuid = ids.compat(f"device-{kind}")
        symbols[kind] = symbol_uuid
        footprints[kind] = footprint_uuid
        devices[kind] = device_uuid
        sym_lines.extend(_symbol_doc(symbol_uuid, client, now, kind, symbol_names[kind],
                                     designators[kind], source))
        fp_doc, pads = _footprint_doc(footprint_uuid, client, now, kind, title_name[kind],
                                      designators[kind], source)
        fp_lines.extend(fp_doc)
        footprint_pads[kind] = pads
        dev_lines.extend(_device_doc(device_uuid, client, now, symbol_names[kind], symbol_uuid,
                                     symbol_names[kind], footprint_uuid, title_name[kind],
                                     designators[kind], source))

    power_docs: dict[str, tuple[str, str]] = {}
    power_lines: list[str] = []
    for net in sorted({flag.net for flag in spec.powers}):
        style = next(flag.style for flag in spec.powers if flag.net == net)
        symbol_uuid = ids.compat(f"power-symbol-{net}")
        device_uuid = ids.compat(f"power-device-{net}")
        power_docs[net] = (symbol_uuid, device_uuid)
        power_lines.extend(_power_symbol_doc(symbol_uuid, client, now, net, style, source))
        power_lines.extend(_device_doc(device_uuid, client, now, f"Power-{net}", symbol_uuid,
                                       f"Power-{net}", None, None, "P", source, power_net=net))

    sheet_lines = _sheet_document(spec, ids, client, now, schematic_uuid, sheet_uuid, symbols, devices,
                                  footprints, power_docs, spec.title)
    sch_dir = root / "sch" / spec.schematic
    sch_dir.mkdir(parents=True, exist_ok=True)
    sheet_path = sch_dir / f"{spec.sheet}.esch2"
    sheet_path.write_text("\n".join([*sym_lines, *dev_lines, *power_lines, *sheet_lines]) + "\n",
                          encoding="utf-8")
    ecfg_path = sch_dir / f"{spec.schematic}.ecfg"
    ecfg_lines = [
        _compact({"type": "DOCHEAD", "ticket": 1}) + "||" +
        _doc_head_body("SCH", client, schematic_uuid, now) + "|",
        _record("META", 1, "META", {"title": spec.schematic, "source": "", "board": board_uuid, "zIndex": None}),
    ]
    ecfg_path.write_text("\n".join(ecfg_lines) + "\n", encoding="utf-8")
    variant_uuid = ids.compat("variant-basic")
    evar_lines = [
        _compact({"type": "DOCHEAD", "ticket": 1}) + "||" +
        _doc_head_body("VARIANT", client, variant_uuid, now) + "|",
        _record("META", 1, "META", {"title": "Basic"}),
    ]
    (sch_dir / f"{spec.schematic}.evar").write_text("\n".join(evar_lines) + "\n", encoding="utf-8")

    # PCB: library docs first, then the PCB main document from the reviewed template.
    pcb_dir = root / "pcb"
    pcb_dir.mkdir(parents=True, exist_ok=True)
    pcb_path = pcb_dir / f"{spec.pcb}.epcb2"
    template = _load_pcb_template(spec.board_width, spec.board_height)
    filled: list[str] = []
    board_path = _compact(["R", 0, spec.board_height, spec.board_width, spec.board_height, 0, 0])
    for line in template:
        line = line.replace("__UUID__", pcb_uuid).replace("__CLIENT__", client)
        line = line.replace("__MS__", str(now)).replace("__VERSION__", str(now))
        line = line.replace("__TITLE__", spec.pcb).replace("__BOARD__", board_uuid)
        line = line.replace(json.dumps(["R", 0, 1500, 2200, 1500, 0, 0]), board_path)
        filled.append(line)
    # Main doc must stay last. The preamble currently ends after the board outline; append named nets first.
    nets = sorted({part.pins[pad.num] for part in spec.parts for pad in footprint_pads.get(part.kind, [])
                   if part.pins.get(pad.num)} | {track.net for track in spec.tracks})
    main_extra: list[str] = []
    ticket = 2000
    for net in nets:
        main_extra.append(_record("NET", ticket, f'["NET","{net}"]', {
            "netType": None, "specialColor": None, "retLine": True, "differentialName": None,
            "isPositiveNet": False, "equalLengthGroupName": None,
        }))
        ticket += 1
    unique = 1
    for part in spec.parts:
        pads = footprint_pads[part.kind]
        main_extra.extend(_pcb_component_block(part, ids, pads, devices[part.kind],
                                               footprints[part.kind], unique))
        unique += 1
    main_extra.extend(_track_lines(spec.tracks, ids))
    main_extra = _renumber(main_extra, 2000)
    pcb_path.write_text("\n".join([*sym_lines, *fp_lines, *dev_lines, *filled, *main_extra]) + "\n",
                        encoding="utf-8")

    # Index
    index = {
        "name": spec.name,
        "owner_uuid": owner, "creator_uuid": owner, "modifier_uuid": owner,
        "created_at": date_text, "updated_at": date_text,
        "content": "", "archive": False, "cbb_project": 0, "thumb": "", "ticket": 1, "g_ticket": 1,
        "boards": [],
        "block_symbol_attrs_groups": {},
        "default_sheet": "",
        "branch_uuid": "",
        "pcb_count": 1,
        "format": "folder",
        "profile": {
            "boards": {board_uuid: {"uuid": board_uuid, "title": "Board1", "zIndex": 1}},
            "schematics": {schematic_uuid: {
                "uuid": schematic_uuid, "name": spec.schematic, "board": board_uuid, "source": "",
                "version": str(now), "updateTime": now,
            }},
            "sheets": {sheet_uuid: {
                "uuid": sheet_uuid, "title": spec.sheet, "schematic_uuid": schematic_uuid, "zIndex": 1,
                "source": "", "version": str(now), "updateTime": now,
            }},
            "pcbs": {pcb_uuid: {
                "uuid": pcb_uuid, "title": spec.pcb, "board": board_uuid, "parent_uuid": "",
                "source": "", "version": str(now), "updateTime": now,
            }},
            "panels": {},
            "blockSymbols": {},
            "simSchematics": {},
            "simulations": {},
            "owner": {"uuid": owner},
        },
        "config": {"defaultSheet": "", "settings": {}},
    }
    index_path = root / f"{spec.name}.eprj3"
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    bom_path = root / "bom.csv"
    if spec.bom:
        columns = ["Designator", "Value", "Footprint", "MPN", "LCSC", "Quantity"]
        rows = [",".join(columns)]
        for row in spec.bom:
            rows.append(",".join(_csv_cell(row.get(column.lower(), "")) for column in columns))
        bom_path.write_text("\n".join(rows) + "\n", encoding="utf-8", newline="")
    design_path = root / "design.json"
    design_path.write_text(json.dumps(_spec_payload(spec), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "README.md").write_text(
        f"# {spec.title}\n\nGenerated by hw-audit. Open `{spec.name}.eprj3` with 嘉立创 EDA 专业版 "
        f"(EasyEDA Pro).\n\n"
        "This project is a deterministic reference design. Verify the LED forward voltage, resistor "
        "dissipation, connector pinout and footprint against the chosen manufacturer datasheet before ordering.\n",
        encoding="utf-8")
    return {
        "ok": True,
        "project": str(root),
        "index": str(index_path),
        "schematic": str(sheet_path),
        "pcb": str(pcb_path),
        "bom": str(bom_path) if spec.bom else None,
        "design": str(design_path),
        "parts": len(spec.parts),
        "nets": len(nets),
        "tracks": sum(max(0, len(track.points) - 1) for track in spec.tracks),
    }


def _csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return '"' + text.replace('"', '""') + '"' if any(ch in text for ch in ',"\n') else text


def _spec_payload(spec: CircuitSpec) -> dict[str, Any]:
    return {
        "schema": "hw-audit.circuit/v1",
        "name": spec.name, "title": spec.title, "sheet": spec.sheet,
        "parts": [{"designator": part.designator, "value": part.value, "footprint": part.footprint,
                   "kind": part.kind, "pins": part.pins, "lcsc": part.lcsc, "mpn": part.mpn,
                   "sch": [part.x, part.y], "pcb": [part.pcb_x, part.pcb_y, part.pcb_angle]}
                  for part in spec.parts],
        "powers": [flag.__dict__ for flag in spec.powers],
        "wires": [{"net": wire.net, "points": [list(point) for point in wire.points]} for wire in spec.wires],
        "tracks": [{"net": track.net, "width": track.width, "layer": track.layer,
                    "points": [list(point) for point in track.points]} for track in spec.tracks],
        "notes": spec.notes,
        "board": {"width": spec.board_width, "height": spec.board_height},
    }


__all__ = ["CircuitSpec", "Pad", "Part", "PowerFlag", "Track", "Wire", "write_project"]
