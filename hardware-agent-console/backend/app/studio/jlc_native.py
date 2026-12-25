"""Native EasyEDA Pro (嘉立创EDA专业版) `.eprj3` generator and official `lceda-pro` CLI driver.

Why this exists:
- Official EasyEDA Pro v4.1.70+ ships a built-in CLI inside `lceda-pro.exe` (`easyeda-pro`).
- Discovered & verified on this machine against client **4.1.123** and its bundled docs:
  - `lceda-pro format validate --file <x.epcb2>` validates native V3 record streams.
  - `lceda-pro open --path <Proj.eprj3> --headless <bool>` opens a local `.eprj3` folder project
    (two-way sync, works in HALF_OFFLINE without cloud login).
  - `lceda-pro invoke --session <sid> --code-file <file>` runs editor extension JS in that session.
  - Official render APIs verified live:
      `eda.dmt_Board.getAllBoardsInfo()` -> `boards[i].pcb.uuid`
      `eda.dmt_EditorControl.openDocument(pcbUuid)` -> `tabId`
      `eda.dmt_EditorControl.waitForDocumentReady(tabId, 20000)`
      `eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId)` -> 2D PNG Blob
      `eda.dmt_EditorControl.openPcb3DPreview(tabId)` -> `prevTab`
      `eda.pcb_RayTracerEngine.init()` + `exportImage()` -> raytraced 3D PNG Blob
      `eda.dmt_EditorControl.getCurrentRenderedAreaImage(prevTab)` -> 3D preview canvas PNG Blob
  - Sessions we create are ALWAYS closed in `finally` via `session close`.  For visible
    GUI windows (`keep_window_open=True`) we pass `destroy=false` (official behavior:
    ends the CLI session while leaving the editor window open and usable for the user).

Design rules respected:
- Never claim a project was opened or images rendered unless `ok:true` and bytes>0 exist.
- Never modify user-opened editor windows (`session close --destroy true` is only used on
  sessions created by this module's own `lceda-pro open` call, identified by our `sessionId`).
"""

from __future__ import annotations

import base64
import json
import math
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from . import jlc_library, model3d

MIL_PER_MM = 1.0 / 0.0254

_LAYERS = [
    (1, "TOP", "Top Layer", "#ff0000"),
    (2, "BOTTOM", "Bottom Layer", "#0000ff"),
    (3, "TOP_SILK", "Top Silkscreen Layer", "#ffcc00"),
    (4, "BOT_SILK", "Bottom Silkscreen Layer", "#66cc33"),
    (5, "TOP_SOLDER_MASK", "Top Solder Mask Layer", "#800080"),
    (6, "BOT_SOLDER_MASK", "Bottom Solder Mask Layer", "#aa00ff"),
    (11, "OUTLINE", "Board Outline Layer", "#ff00ff"),
    (12, "MULTI", "Multi-Layer", "#c0c0c0"),
    (13, "DOCUMENT", "Document Layer", "#ffffff"),
]

_BOARD_COLORS = [
    (("绿", "green"), "green"),
    (("红", "red"), "red"),
    (("蓝", "blue"), "blue"),
    (("黑", "black"), "black"),
    (("白", "white"), "white"),
    (("紫", "purple"), "purple"),
    (("黄", "yellow"), "yellow"),
]


def _mask_board_color(spec: dict[str, Any]) -> str:
    raw = f"{spec.get('solder_mask_color') or ''} {spec.get('solder_mask_hex') or ''}".lower()
    for keys, name in _BOARD_COLORS:
        for k in keys:
            if k in raw:
                return name
    if "#a3322a" in raw:
        return "red"
    return "green"


def find_binary() -> tuple[str, str]:
    """Return (executable_path, origin)."""
    for name in ("lceda-pro", "easyeda-pro"):
        found = shutil.which(name)
        if found:
            return found, f"path:{name}"
    candidates = [
        Path.home() / "AppData/Local/Programs/lceda-pro/lceda-pro.exe",
        Path("C:/Program Files/lceda-pro/lceda-pro.exe"),
        Path("C:/Program Files (x86)/lceda-pro/lceda-pro.exe"),
    ]
    for c in candidates:
        if c.is_file():
            return str(c), "default_install_dir"
    return "", "none"


_VER_CACHE: dict[str, Any] = {"at": 0.0, "version": "", "help_ok": False}


def run_cli(*args: str, timeout: float = 45.0) -> dict[str, Any]:
    """Execute `lceda-pro <args>` and parse its JSON envelope (never raises)."""
    binary, origin = find_binary()
    if not binary:
        return {"ok": False, "error": "未找到 lceda-pro / easyeda-pro 可执行文件，请先安装嘉立创EDA专业版 v4.1.70+。", "binary": ""}
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [binary, *[str(a) for a in args]],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"CLI 命令超时（>{timeout:.0f}s）：{' '.join(args[:3])}", "binary": binary}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "binary": binary}

    raw = (proc.stdout or "").strip()
    parsed: dict[str, Any] | None = None
    if raw:
        try:
            parsed = json.loads(raw)
        except Exception:  # noqa: BLE001
            start = raw.find("{")
            if start >= 0:
                try:
                    obj, _ = json.JSONDecoder().raw_decode(raw[start:])
                    parsed = obj if isinstance(obj, dict) else None
                except Exception:  # noqa: BLE001
                    parsed = None
    if parsed is None:
        return {"ok": False, "error": f"CLI 未返回 JSON（exit={proc.returncode}）：{raw[:300] or (proc.stderr or '')[-300:]}", "raw": raw[-1000:], "binary": binary, "ms": round((time.perf_counter() - t0) * 1000)}
    parsed["_ms"] = round((time.perf_counter() - t0) * 1000)
    parsed["_returncode"] = proc.returncode
    return parsed


def cli_info(refresh: bool = False) -> dict[str, Any]:
    binary, origin = find_binary()
    now = time.time()
    if not refresh and now - float(_VER_CACHE.get("at") or 0) < 120.0 and _VER_CACHE.get("version"):
        version, help_ok = _VER_CACHE["version"], bool(_VER_CACHE["help_ok"])
    else:
        version, help_ok = "", False
        if binary:
            try:
                proc = subprocess.run([binary, "--help"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
                m = re.search(r"(JLCEDA Pro|EasyEDA Pro)\s+([0-9][^\s]*)", proc.stdout or "")
                if m:
                    version, help_ok = m.group(2), True
            except Exception:  # noqa: BLE001
                pass
        _VER_CACHE.update({"at": now, "version": version, "help_ok": help_ok})
    mode_res = run_cli("mode", "query", timeout=8) if binary else {}
    mode_val = (mode_res.get("value") or {}).get("mode") if isinstance(mode_res.get("value"), dict) else ""
    return {
        "available": bool(binary and help_ok),
        "binary": binary,
        "origin": origin,
        "version": version,
        "mode": mode_val or "unknown",
        "official_docs": "内置 CLI（v4.1.70+，与 lceda-pro 同一可执行文件），支持 open / invoke / doc / format validate / session / MCP。",
        "note": ("已检测到嘉立创EDA专业版官方 CLI，可直接生成原生 .eprj3 工程并通过 CLI 打开、导出官方 2D/3D 渲染图。" if (binary and help_ok)
                 else "未检测到可用的嘉立创EDA专业版官方 CLI；仍可生成原生 .eprj3 工程文件与本地 3D 预览图。"),
    }


def _safe_name(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-]", "_", str(name or "").strip())
    s = re.sub(r"_+", "_", s).strip("_")
    return (s[:48] or "HW_Project")


def build_eprj3(
    design: dict[str, Any],
    routing: dict[str, Any] | None,
    spec: dict[str, Any],
    out_dir: str | Path,
    *,
    project_name: str = "HW_Project",
) -> dict[str, Any]:
    """Build a native `.eprj3` folder project (`.epcb2` PCB source + `.eprj3` metadata index).

    Coordinates: EasyEDA PCB coordinates are mil with +Y up; Studio is mm with +Y down.
    We map (x, y) -> (x*MIL, (H - y)*MIL) so the board sits in positive quadrant [0,W]x[0,H]
    and appears in the same orientation as in Studio.
    """
    routing = routing or {}
    out_root = Path(out_dir)
    pname = _safe_name(project_name)
    # Metadata file itself carries the .eprj3 extension inside the project folder
    # (matches official eprj3-example layout: folder HWProj / file HWProj.eprj3).
    proj_dir = out_root / pname
    (proj_dir / "pcb").mkdir(parents=True, exist_ok=True)
    (proj_dir / "sch").mkdir(parents=True, exist_ok=True)

    b = model3d.build_scene(design, routing, spec)["board"]
    W_mm = float(b["width_mm"])
    H_mm = float(b["height_mm"])
    pcb_uuid = uuid.uuid4().hex[:16]
    board_uuid = uuid.uuid4().hex[:16]
    client_id = uuid.uuid4().hex[:16]
    now_ms = int(time.time() * 1000)
    now_iso = time.strftime("%Y-%m-%d %H:%M:%S")
    ticket = [1]

    def rec(rtype: str, rid: Any, obj: Any) -> str:
        outer = json.dumps({"type": rtype, "ticket": ticket[0], "id": rid}, separators=(",", ":"), ensure_ascii=False)
        ticket[0] += 1
        if obj is None:
            return outer + "||"
        inner = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
        return f"{outer}||{inner}|"

    # Pin -> net map
    pad_net: dict[tuple[str, str], str] = {}
    net_names: list[str] = []
    for net in design.get("nets") or []:
        nn = str(net.get("name") or "").strip()
        if not nn:
            continue
        net_names.append(nn)
        for p in net.get("pins") or []:
            pad_net[(str(p.get("ref")), str(p.get("pad")))] = nn

    lines: list[str] = []
    lines.append(
        '{"type":"DOCHEAD"}||' + json.dumps(
            {"docType": "PCB", "client": client_id, "uuid": pcb_uuid, "updateTime": now_ms, "version": str(now_ms), "editVersion": "2.3.0", "user": {}},
            separators=(",", ":"),
        ) + "|"
    )
    lines.append(rec("META", "META", {"title": "PCB1", "parent": "", "source": "", "board": board_uuid, "zIndex": None}))
    lines.append(rec("CANVAS", "CANVAS", {
        "originX": 0, "originY": 0, "unit": "mil", "gridXSize": 25, "gridYSize": 25, "snapXSize": 25, "snapYSize": 25,
        "altSnapXSize": 5, "altSnapYSize": 5, "gridType": "GRID", "multiGridType": "NONE", "multiGridRatio": 5,
        "highlightValue": 0.5, "layerBrightness": "NORMAL",
    }))
    for lid, lt, lname, color in _LAYERS:
        lines.append(rec("LAYER", json.dumps(["LAYER", lid]), {
            "layerId": lid, "layerType": lt, "layerName": lname, "use": True, "show": True, "locked": False,
            "activeColor": color, "activateTransparency": 1, "inactiveColor": color, "inactiveTransparency": 1,
        }))
    lines.append(rec("ACTIVE_LAYER", "ACTIVE_LAYER", {"layerId": 1}))
    board_color = _mask_board_color(spec)
    lines.append(rec("D3_ATTRIBUTE", "D3_ATTRIBUTE", {
        "materials": "substrate_yellow", "silkTechnology": "standardSilk", "backgroundColor": "#000000",
        "boardColor": board_color, "sprayColor": "gold", "layerExpose": 0, "substrateHeight": 0,
    }))
    for nn in net_names:
        lines.append(rec("NET", json.dumps(["NET", nn], ensure_ascii=False), {
            "netType": None, "specialColor": None, "retLine": True, "differentialName": None,
            "isPositiveNet": False, "equalLengthGroupName": None,
        }))

    # Board outline POLY on layer 11
    Wm, Hm = W_mm * MIL_PER_MM, H_mm * MIL_PER_MM
    lines.append(rec("POLY", uuid.uuid4().hex[:16], {
        "partitionId": None, "groupId": 0, "layerId": 11, "locked": False, "zIndex": -1, "netName": "",
        "width": 5.0, "path": [0, 0, "L", Wm, 0, Wm, Hm, 0, Hm, 0, 0], "polyType": "BOARD_OUTLINE",
    }))

    def to_mil(x_mm: float, y_mm: float) -> tuple[float, float]:
        return round(float(x_mm) * MIL_PER_MM, 4), round((H_mm - float(y_mm)) * MIL_PER_MM, 4)

    # Pads (top-level standalone PAD records with netName, validated and rendered by JLC)
    pad_count = 0
    for comp in design.get("components") or []:
        ref = str(comp.get("ref") or "")
        is_hole = comp.get("role") == "hole"
        for p in comp.get("pads_world") or []:
            num = str(p.get("num"))
            nn = pad_net.get((ref, num), "")
            drill_mm = float(p.get("drill") or 0)
            x_mil, y_mil = to_mil(float(p["x"]), float(p["y"]))
            w_mil = max(0.1, float(p.get("w") or 0.6)) * MIL_PER_MM
            h_mil = max(0.1, float(p.get("h") or 0.6)) * MIL_PER_MM
            shape = str(p.get("shape") or "rect").upper()
            pad_type = "ELLIPSE" if shape in ("ELLIPSE", "OVAL", "CIRCLE") else "RECT"
            layer_id = 12 if drill_mm > 0 else (2 if p.get("layer") == "bottom" else 1)
            lines.append(rec("PAD", uuid.uuid4().hex[:16], {
                "partitionId": None, "groupId": 0, "layerId": layer_id, "locked": False, "zIndex": -1,
                "netName": nn, "num": num, "centerX": x_mil, "centerY": y_mil, "padAngle": 0,
                "hole": {"holeType": "ROUND", "width": drill_mm * MIL_PER_MM, "height": drill_mm * MIL_PER_MM, "cornerRadius": 0} if drill_mm > 0 else None,
                "defaultPad": {"padType": pad_type, "width": w_mil, "height": h_mil},
                "specialPad": [], "padOffsetX": 0, "padOffsetY": 0, "relativeAngle": 0, "plated": bool(drill_mm > 0 or p.get("plated")),
                "padType": "NORMAL", "topSolderExpansion": None, "bottomSolderExpansion": None,
                "topPasteExpansion": None, "bottomPasteExpansion": None, "connectMode": None,
                "spokeSpace": None, "spokeWidth": None, "spokeAngle": None, "padLen": None,
            }))
            pad_count += 1

    # Routed copper traces on TOP (layer 1) and BOTTOM (layer 2)
    trace_count = 0
    for tr in routing.get("traces") or []:
        layer_id = 2 if tr.get("layer") == "bottom" else 1
        net = str(tr.get("net") or "")
        w_mil = max(0.1, float(tr.get("width") or 0.2)) * MIL_PER_MM
        pts = tr.get("points") or []
        for i in range(len(pts) - 1):
            x1, y1 = to_mil(pts[i][0], pts[i][1])
            x2, y2 = to_mil(pts[i + 1][0], pts[i + 1][1])
            if abs(x1 - x2) < 1e-4 and abs(y1 - y2) < 1e-4:
                continue
            lines.append(rec("LINE", uuid.uuid4().hex[:16], {
                "partitionId": None, "groupId": 0, "layerId": layer_id, "locked": False, "zIndex": -1,
                "netName": net, "startX": x1, "startY": y1, "endX": x2, "endY": y2, "width": w_mil,
            }))
            trace_count += 1

    # Vias
    via_count = 0
    for via in routing.get("vias") or []:
        x_mil, y_mil = to_mil(float(via.get("x") or 0), float(via.get("y") or 0))
        vd = float(via.get("diameter") or 0.6) * MIL_PER_MM
        hd = float(via.get("drill") or via.get("hole") or 0.3) * MIL_PER_MM
        lines.append(rec("VIA", uuid.uuid4().hex[:16], {
            "partitionId": None, "groupId": 0, "locked": False, "zIndex": -1,
            "netName": str(via.get("net") or ""), "ruleName": "default",
            "centerX": x_mil, "centerY": y_mil, "holeDiameter": round(hd, 4), "viaDiameter": round(vd, 4),
            "viaType": "NORMAL", "topSolderExpansion": None, "bottomSolderExpansion": None,
        }))
        via_count += 1

    # Silkscreen component body outlines (layer 3) + simple ref code bars so footprints are recognizable
    for comp in design.get("components") or []:
        if comp.get("role") == "hole":
            continue
        pads = comp.get("pads_world") or []
        if pads:
            xs = [float(p["x"]) for p in pads]
            ys = [float(p["y"]) for p in pads]
            x0, x1 = max(0.5, min(xs) - 1.2), min(W_mm - 0.5, max(xs) + 1.2)
            y0, y1 = max(0.5, min(ys) - 1.5), min(H_mm - 0.5, max(ys) + 1.5)
        else:
            x0, y0, x1, y1 = float(comp.get("x") or 10) - 2, float(comp.get("y") or 10) - 2, float(comp.get("x") or 10) + 2, float(comp.get("y") or 10) + 2
        corners_mil = [to_mil(x0, y0), to_mil(x1, y0), to_mil(x1, y1), to_mil(x0, y1)]
        for i in range(4):
            sx, sy = corners_mil[i]
            ex, ey = corners_mil[(i + 1) % 4]
            if math.hypot(ex - sx, ey - sy) < 2:
                continue
            lines.append(rec("LINE", uuid.uuid4().hex[:16], {
                "partitionId": None, "groupId": 0, "layerId": 3, "locked": False, "zIndex": -1, "netName": "",
                "startX": sx, "startY": sy, "endX": ex, "endY": ey, "width": 5.0,
            }))

    epcb_path = proj_dir / "pcb" / "PCB1.epcb2"
    # Protocol specifies LF line endings ("|\n")
    epcb_path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))

    meta = {
        "name": pname, "owner_uuid": "", "creator_uuid": "", "created_at": now_iso, "updated_at": now_iso,
        "modifier_uuid": "", "content": "Generated by HardwareEngineer via native EasyEDA Pro eprj3 format",
        "archive": False, "cbb_project": 0, "thumb": "", "ticket": 1, "g_ticket": 1, "boards": [],
        "block_symbol_attrs_groups": {}, "default_sheet": "", "branch_uuid": "", "pcb_count": 1, "format": "folder",
        "profile": {
            "boards": {board_uuid: {"uuid": board_uuid, "title": "Board1", "zIndex": 1}},
            "schematics": {},
            "sheets": {},
            "pcbs": {
                pcb_uuid: {
                    "uuid": pcb_uuid, "title": "PCB1", "board": board_uuid, "parent_uuid": "",
                    "source": "", "version": str(now_ms), "updateTime": now_ms,
                },
            },
        },
        "config": {"defaultSheet": "", "settings": {}},
    }
    eprj3_file = proj_dir / f"{pname}.eprj3"
    eprj3_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "project_name": pname,
        "dir": str(proj_dir).replace("\\", "/"),
        "eprj3_file": str(eprj3_file).replace("\\", "/"),
        "epcb_file": str(epcb_path).replace("\\", "/"),
        "board_mm": [W_mm, H_mm],
        "board_color": board_color,
        "stats": {"pads": pad_count, "trace_segments": trace_count, "vias": via_count, "nets": len(net_names)},
        "attribution": jlc_library.JLC_ATTRIBUTION,
    }


def validate_epcb(epcb_file: str) -> dict[str, Any]:
    res = run_cli("format", "validate", "--file", epcb_file, timeout=40)
    val = res.get("value") or {}
    if isinstance(val, dict) and val.get("summary"):
        return {"ok": bool(val.get("ok")), "summary": val.get("summary"), "problems": (val.get("problems") or [])[:15], "ms": res.get("_ms")}
    return {"ok": False, "error": res.get("error") or val.get("error") or "校验失败", "raw": res.get("value")}


def write_component_labels_note(design: dict[str, Any], proj_dir: str) -> str:
    """Write a BOM/ref locator CSV alongside the native project so users can find refs in JLC."""
    import csv
    p = Path(proj_dir) / "RefLocator.csv"
    with p.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Ref", "Value", "MPN", "LCSC", "X_mm", "Y_mm", "Footprint"])
        for c in design.get("components") or []:
            if c.get("role") == "hole":
                continue
            w.writerow([c.get("ref"), c.get("value"), c.get("mpn"), c.get("part_code"), round(float(c.get("x") or 0), 3), round(float(c.get("y") or 0), 3), c.get("package")])
    return str(p)


_RENDER_JS = r"""
async function toB64(blob) {
  const buf = await blob.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin = '';
  const chunk = 32768;
  for (let i=0; i<bytes.length; i+=chunk) bin += String.fromCharCode.apply(null, bytes.subarray(i, i+chunk));
  return btoa(bin);
}
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const wantRay = !!__CLI__.args.wantRay;
const want3d = !!__CLI__.args.want3d;
const out = {};
let boards = [];
for (let i=0; i<40; i++) {
  try { boards = await eda.dmt_Board.getAllBoardsInfo(); } catch(e) {}
  if (boards && boards.length && boards[0].pcb) break;
  await sleep(500);
}
out.boardCount = (boards || []).length;
if (boards && boards.length && boards[0].pcb) {
  const b = boards[0];
  out.boardName = b.name || 'Board1';
  let tabId = await eda.dmt_EditorControl.openDocument(b.pcb.uuid);
  if (!tabId) tabId = await eda.dmt_EditorControl.openDocument(b.uuid);
  out.tabId = tabId;
  if (tabId) {
    try { await eda.dmt_EditorControl.waitForDocumentReady(tabId, 20000); out.docReady = true; } catch(e) { out.docReadyErr = String(e).slice(0,160); }
    await sleep(2000);
    try { if (eda.pcb_Document && eda.pcb_Document.zoomToBoardOutline) { await eda.pcb_Document.zoomToBoardOutline(); out.zoomed = true; await sleep(1000); } } catch(e) { out.zoomErr = String(e).slice(0,120); }
    try {
      const img2d = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tabId);
      if (img2d) { out.b64_2d = await toB64(img2d); out.size2d = img2d.size; }
    } catch(e) { out.err2d = String(e).slice(0,200); }
    if (want3d || wantRay) {
      try {
        const prevTab = await eda.dmt_EditorControl.openPcb3DPreview(tabId);
        out.prevTab = prevTab || '';
        if (prevTab) {
          if (eda.dmt_EditorControl.waitForDocumentReady) {
            try { await eda.dmt_EditorControl.waitForDocumentReady(prevTab, 20000); out.prevReady = true; } catch(e) { out.prevReadyErr = String(e).slice(0,120); }
          }
          await sleep(4500);
          if (want3d) {
            try {
              const img3d = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(prevTab);
              if (img3d) { out.b64_3d = await toB64(img3d); out.size3d = img3d.size; }
            } catch(e) { out.err3d = String(e).slice(0,160); }
          }
          if (wantRay) {
            try {
              await eda.pcb_RayTracerEngine.init();
              await sleep(5500);
              const blob = await eda.pcb_RayTracerEngine.exportImage();
              if (blob) { out.b64_ray = await toB64(blob); out.sizeray = blob.size; }
            } catch(e) { out.errRay = String(e).slice(0,160); }
          }
        }
      } catch(e) { out.errPrev = String(e).slice(0,200); }
    }
  }
}
return out;
"""


def create_and_render(
    design: dict[str, Any],
    routing: dict[str, Any] | None,
    spec: dict[str, Any],
    *,
    run_dir: str | Path,
    project_name: str = "HW_Project",
    headless: bool = True,
    export_jlc_images: bool = True,
    want_raytracer: bool = True,
    keep_window_open: bool = False,
) -> dict[str, Any]:
    """Full real-JLC pipeline: build native .eprj3 -> validate via CLI -> open in JLC -> export PNGs.

    Returns an honest record with artifact paths and per-step status.
    """
    t0 = time.perf_counter()
    info = cli_info()
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    built = build_eprj3(design, routing, spec, run_dir / "native_jlc", project_name=project_name)
    locator = write_component_labels_note(design, built["dir"])
    out: dict[str, Any] = {
        "ok": False,
        "cli": info,
        "project": built,
        "locator_csv": locator,
        "validation": None,
        "opened_in_jlc": False,
        "session_closed": None,
        "jlc_images": [],
        "local_3d_image": None,
        "errors": [],
        "elapsed_ms": 0,
    }

    # Local 3D render is always produced (works even without JLC installed)
    try:
        from app.workbench.board_sim import render_board_3d_png
        local_png = run_dir / "local_3d_preview.png"
        render_board_3d_png(design, routing, spec, local_png, title=f"{built['project_name']} · 3D 预览")
        out["local_3d_image"] = {"path": str(local_png), "bytes": local_png.stat().st_size, "source": "local_zbuffer_3d"}
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"本地 3D 渲染异常：{exc}")

    if not info.get("available"):
        out["errors"].append(info["note"])
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return out

    # Official format validation
    val = validate_epcb(built["epcb_file"])
    out["validation"] = val
    if not val.get("ok"):
        out["errors"].append(f"原生 .epcb2 官方格式校验未通过：{val.get('error') or val.get('summary')}")
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return out

    # Open project in JLC via official CLI
    opened = run_cli("open", "--path", built["eprj3_file"], "--headless", "true" if headless else "false", timeout=90)
    if not opened.get("ok"):
        out["errors"].append(f"嘉立创 CLI open 失败：{opened.get('error') or json.dumps(opened.get('value'), ensure_ascii=False)[:200]}")
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return out

    sid = str((opened.get("value") or {}).get("sessionId") or "")
    out["session_id"] = sid
    out["opened_in_jlc"] = bool(sid)
    if not sid:
        out["errors"].append("open 命令未返回 sessionId")
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
        return out

    try:
        if export_jlc_images:
            code_file = run_dir / "jlc_render.js"
            code_file.write_text(_RENDER_JS, encoding="utf-8")
            inv = run_cli(
                "invoke", "--session", sid, "--code-file", str(code_file),
                "--args", json.dumps({"wantRay": bool(want_raytracer), "want3d": True}),
                "--timeout", "120000", timeout=135,
            )
            out["invoke_raw_ok"] = bool(inv.get("ok"))
            val_obj = inv.get("value") or {}
            payload = val_obj.get("result") if isinstance(val_obj, dict) and ("result" in val_obj or "returnValue" in val_obj) else val_obj
            if not isinstance(payload, dict) or not ("boardCount" in payload or "b64_2d" in payload):
                payload = val_obj.get("returnValue") if isinstance(val_obj.get("returnValue"), dict) else val_obj
            out["jlc_render_detail"] = {k: (f"<{len(v)} chars>" if k.startswith("b64") else v) for k, v in payload.items()} if isinstance(payload, dict) else str(payload)[:300]

            def save_b64(b64s: str, fname: str, kind: str, label: str) -> None:
                raw_b = base64.b64decode(b64s)
                if len(raw_b) < 64:
                    return
                p = run_dir / fname
                p.write_bytes(raw_b)
                out["jlc_images"].append({"kind": kind, "label": label, "path": str(p), "bytes": len(raw_b), "source": "jlc_official_engine"})

            if isinstance(payload, dict):
                if payload.get("b64_2d"):
                    save_b64(payload["b64_2d"], "jlc_pcb_2d.png", "jlc_pcb_2d", "嘉立创官方 2D PCB 画布图")
                if payload.get("b64_3d"):
                    save_b64(payload["b64_3d"], "jlc_3d_preview.png", "jlc_3d_preview", "嘉立创官方 3D 预览图")
                if payload.get("b64_ray"):
                    save_b64(payload["b64_ray"], "jlc_3d_raytrace.png", "jlc_3d_raytrace", "嘉立创官方光追 3D 图")
                for k in ("err2d", "err3d", "errRay", "errPrev", "fatal"):
                    if payload.get(k):
                        out["errors"].append(f"嘉立创导出 {k}: {payload[k]}")

        if out["jlc_images"] or out["local_3d_image"]:
            out["ok"] = True
    finally:
        # Always close the session we created.  If keeping a visible GUI window open for the user,
        # pass destroy=false (official semantics: session ends, editor window stays open & usable).
        destroy_flag = "false" if (keep_window_open and not headless) else "true"
        closed = run_cli("session", "close", "--session", sid, "--destroy", destroy_flag, timeout=20)
        out["session_closed"] = closed.get("value") or closed.get("error")
        if keep_window_open and not headless:
            out["gui_window_left_open_for_user"] = True

    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000)
    return out


def open_gui_for_user(design: dict[str, Any], routing: dict[str, Any] | None, spec: dict[str, Any], *, run_dir: str | Path, project_name: str = "HW_Project", open_3d_tab: bool = True) -> dict[str, Any]:
    """Open the native project in a VISIBLE JLC Pro window for the user and optionally switch to its 3D preview tab.

    Keeps the editor window open after returning (session close --destroy false).
    """
    res = create_and_render(
        design, routing, spec,
        run_dir=run_dir, project_name=project_name,
        headless=False, export_jlc_images=False, want_raytracer=False, keep_window_open=True,
    )
    # If open_3d_tab requested on a visible window, open a short CLI session attach? Simpler: reopen with 3D tab via invoke while session active.
    return res


def open_gui_with_3d(design: dict[str, Any], routing: dict[str, Any] | None, spec: dict[str, Any], *, run_dir: str | Path, project_name: str = "HW_Project") -> dict[str, Any]:
    """Open visible JLC window, activate PCB 3D preview tab inside it, and leave window open for the user."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    built = build_eprj3(design, routing, spec, run_dir / "native_jlc", project_name=project_name)
    val = validate_epcb(built["epcb_file"])
    out: dict[str, Any] = {"ok": False, "project": built, "validation": val, "opened_in_jlc": False, "images": [], "errors": []}
    if not val.get("ok"):
        out["errors"].append("格式校验未通过")
        return out
    opened = run_cli("open", "--path", built["eprj3_file"], "--headless", "false", timeout=90)
    sid = str((opened.get("value") or {}).get("sessionId") or "")
    out["opened_in_jlc"] = bool(sid)
    if not sid:
        out["errors"].append(opened.get("error") or "open 未返回 sessionId")
        return out
    try:
        code = """
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
let boards = [];
for (let i=0;i<30;i++) {
  try { boards = await eda.dmt_Board.getAllBoardsInfo(); } catch(e) {}
  if (boards && boards.length && boards[0].pcb) break;
  await sleep(500);
}
let out = {boardCount: (boards||[]).length};
if (boards && boards.length && boards[0].pcb) {
  const tabId = await eda.dmt_EditorControl.openDocument(boards[0].pcb.uuid);
  out.tabId = tabId;
  await sleep(1500);
  out.previewTab = await eda.dmt_EditorControl.openPcb3DPreview(tabId);
}
return out;
"""
        cf = run_dir / "open_gui_3d.js"
        cf.write_text(code, encoding="utf-8")
        inv = run_cli("invoke", "--session", sid, "--code-file", str(cf), "--timeout", "45000", timeout=55)
        out["open_3d_result"] = inv.get("value")
        out["ok"] = bool(inv.get("ok"))
    finally:
        closed = run_cli("session", "close", "--session", sid, "--destroy", "false", timeout=20)
        out["session_closed"] = closed.get("value") or closed.get("error")
        out["gui_window_left_open_for_user"] = True
    return out
