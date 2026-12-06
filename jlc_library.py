"""Create a real 嘉立创 EDA project from 嘉立创 library parts (not hand-authored symbols).

This is the bridge behind ``jlc library-project`` / ``wish --library``.  It opens a bare editor, creates a project in
the personal workspace, places library devices (LCSC ids), draws the LED series circuit and net labels, imports the
schematic into the PCB, auto-routes and runs DRC.  The visible session is left open so the user can continue in the
real editor.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .jlc import JlcClient, JlcError

LED_LCSC = "C2286"        # KT-0603R red LED
RESISTOR_LCSC = "C23138"  # 0603WAF3300T5E 330Ω


def _invoke(client: JlcClient, session: str, code: str, *, timeout: float = 180.0) -> Any:
    return client.invoke(session, code, timeout=timeout)


def library_search(client: JlcClient, session: str, query: str | None = None, *,
                   lcsc: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
    if lcsc:
        code = f"return await eda.lib_Device.getByLcscIds({json.dumps(lcsc)}, undefined, true)"
    else:
        code = (f"return await eda.lib_Device.search({json.dumps(query or '')}, undefined, undefined, "
                f"undefined, {int(limit)}, 1)")
    try:
        value = _invoke(client, session, code)
    except JlcError as exc:
        if "DOCUMENT_NOT_READY" not in str(exc) and "尚未初始化" not in str(exc):
            raise
        time.sleep(3)
        value = _invoke(client, session, code)
    return list(value or [])


def _device(client: JlcClient, session: str, lcsc: str) -> dict[str, Any]:
    values = library_search(client, session, lcsc=lcsc)
    if not values:
        raise JlcError("library_device_missing", f"library device {lcsc} was not returned")
    return values[0]


def _geometry(client: JlcClient, session: str, device: dict[str, Any]) -> dict[str, Any]:
    code = ("return await eda.lib_Symbol.getGeometry(" + json.dumps(device["symbolUuid"]) + ", " +
            json.dumps(device["libraryUuid"]) + ")")
    value = _invoke(client, session, code)
    if not value:
        raise JlcError("library_geometry_missing", f"no symbol geometry for {device.get('name')}")
    return value


def _pin_abs(geometry: dict[str, Any], pin_number: str, x: float, y: float, rotation: int = 0) -> tuple[float, float]:
    for pin in geometry.get("pins") or []:
        if str(pin.get("pinNumber")) == str(pin_number):
            px, py = float(pin.get("x") or 0), float(pin.get("y") or 0)
            if rotation % 360 == 180:
                px, py = -px, -py
            return x + px, y + py
    raise JlcError("library_pin_missing", f"pin {pin_number} not in symbol geometry")


def create_library_led_project(*, friendly_name: str | None = None, project_name: str | None = None,
                               headless: bool = False, route: bool = True, timeout: float = 240.0) -> dict[str, Any]:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    friendly = friendly_name or f"HardwareEngineer JLC library LED {stamp}"
    name = project_name or f"HW_JLC_LIB_{stamp.replace('-', '')}"
    client = JlcClient(timeout=timeout)
    session = client.open_bare(headless=headless)
    time.sleep(2)
    try:
        created = _invoke(client, session, (
            "const u = await eda.dmt_Project.createProject(" + json.dumps(friendly) + ", " +
            json.dumps(name) + ", undefined, undefined, " + json.dumps("HardwareEngineer library LED") + ");"
            "return {u};"
        ), timeout=timeout)
        project_uuid = created.get("u") if isinstance(created, dict) else None
        if not project_uuid:
            raise JlcError("project_create_failed", "createProject returned no uuid", detail=created)
        opened = _invoke(client, session, f"return await eda.dmt_Project.openProject({json.dumps(project_uuid)})")
        _invoke(client, session, f"return await eda.dmt_Project.waitForReady({json.dumps(project_uuid)}, 60000)")
        info = _invoke(client, session, "return await eda.dmt_Project.getCurrentProjectInfo()")
        if not info:
            raise JlcError("project_not_ready", "created project did not become current")
        board = None
        for item in info.get("data") or []:
            if item.get("schematic") and item.get("pcb"):
                board = item
                break
        if not board:
            raise JlcError("project_no_board", "created project has no schematic/PCB pair")
        schematic = board["schematic"]
        page = (schematic.get("page") or [{}])[0]
        pcb = board["pcb"]
        page_uuid = page.get("uuid")
        page_name = page.get("name") or "P1"
        schematic_name = schematic.get("name") or "Schematic1"
        if not page_uuid:
            raise JlcError("project_no_page", "created project has no schematic page")

        led = _device(client, session, LED_LCSC)
        resistor = _device(client, session, RESISTOR_LCSC)
        led_geo = _geometry(client, session, led)
        res_geo = _geometry(client, session, resistor)

        def place(device: dict[str, Any], designator: str, x: float, y: float, rotation: int = 0) -> dict[str, Any]:
            options = {
                "projectId": project_uuid, "schematicName": schematic_name, "pageName": page_name,
                "libraryUuid": device["libraryUuid"], "name": device["name"], "x": x, "y": y,
                "designator": designator, "rotation": rotation, "mirror": False, "properties": {},
            }
            value = _invoke(client, session, "const o = " + json.dumps(options) +
                            "; return await eda.sch_SourcePrimitiveComponent.add(o);")
            if not (isinstance(value, dict) and value.get("ok")):
                raise JlcError("place_failed", f"could not place {designator}", detail=value)
            return value

        r_anchor, led_anchor = (400.0, 400.0), (700.0, 400.0)
        r_place = place(resistor, "R1", *r_anchor)
        d_place = place(led, "D1", *led_anchor, 180)

        tab = _invoke(client, session, f"return await eda.dmt_EditorControl.openDocument({json.dumps(page_uuid)})")
        if tab:
            _invoke(client, session, f"return await eda.dmt_EditorControl.waitForDocumentReady({json.dumps(tab)})")
        time.sleep(1)

        r1 = _pin_abs(res_geo, "1", *r_anchor)
        r2 = _pin_abs(res_geo, "2", *r_anchor)
        da = _pin_abs(led_geo, "1", *led_anchor, 180)
        dk = _pin_abs(led_geo, "2", *led_anchor, 180)
        left = (r1[0] - 120, r1[1])
        right = (dk[0] + 120, dk[1])

        def orthogonal(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
            out = [points[0]]
            for point in points[1:]:
                last = out[-1]
                if abs(point[0] - last[0]) > 0.01 and abs(point[1] - last[1]) > 0.01:
                    out.append((point[0], last[1]))
                out.append(point)
            return out

        wires = [
            ("VCC", orthogonal([left, r1])),
            ("LED_A", orthogonal([r2, da])),
            ("GND", orthogonal([dk, right])),
        ]
        wire_results = []
        for net, points in wires:
            flat = [coord for point in points for coord in point]
            options = {"projectId": project_uuid, "schematicName": schematic_name, "pageName": page_name,
                       "line": [flat], "net": net}
            value = _invoke(client, session, "const o = " + json.dumps(options) +
                            "; return await eda.sch_SourcePrimitiveWire.add(o);")
            wire_results.append({"net": net, "result": value})
        for net, point in (("VCC", left), ("GND", right)):
            options = {"projectId": project_uuid, "schematicName": schematic_name, "pageName": page_name,
                       "net": net, "x": point[0], "y": point[1], "rotation": 0, "mirror": False}
            _invoke(client, session, "const o = " + json.dumps(options) +
                    "; return await eda.sch_SourcePrimitiveAttribute.addNetLabel(o);")

        project_dir = Path(str(info.get("teamUuid") or "")) / str(info.get("name") or "").lstrip("/")
        output = project_dir / ".hw-audit" / "jlc"
        output.mkdir(parents=True, exist_ok=True)
        sch_extra: dict[str, Any] = {}
        try:
            save_js = []
            for key, filename in (("bom", "bom.csv"), ("netlist", "netlist.net"), ("png", "schematic.png")):
                save_js.append(
                    f"let {key}=null; try {{ {key}=await eda.sch_ManufactureData." +
                    ("getBomFile('BOM','csv');" if key == "bom" else
                     "getNetlistFile('NETLIST','JLCEDA');" if key == "netlist" else
                     "getPngFile('SCHEMATIC',{width:2400});") +
                    f" }} catch(e) {{ out.{key}Error=String(e&&e.message?e.message:e); }}"
                    f" if({key}) {{ await eda.sys_FileSystem.saveFileToFileSystem("
                    f"{json.dumps(str(output / filename))}, {key}); out.{key}=true; }}"
                )
            code = ("const out={}; try { out.orderUrl=await eda.sch_ManufactureData.getComponentsOrderUrl(); } "
                    "catch(e) { out.orderError=String(e&&e.message?e.message:e); } " + " ".join(save_js) +
                    " return out;")
            sch_extra = _invoke(client, session, code)
        except Exception as exc:  # noqa: BLE001
            sch_extra = {"error": str(exc)[:300]}

        pcb_result: dict[str, Any] | None = None
        try:
            pcb_tab = _invoke(client, session, f"return await eda.dmt_EditorControl.openDocument({json.dumps(pcb.get('uuid'))})")
            if pcb_tab:
                _invoke(client, session, f"return await eda.dmt_EditorControl.waitForDocumentReady({json.dumps(pcb_tab)})")
            imported = _invoke(client, session,
                               f"return await eda.pcb_Document.importChanges({json.dumps(schematic.get('uuid'))}, true);")
            outline_code = (
                "const poly = eda.pcb_MathPolygon.createPolygon([0,0,'L',1000,0,1000,800,0,800,0,0]);"
                "return await eda.pcb_PrimitivePolyline.create('', 11, poly, 10, false);"
            )
            try:
                outline = _invoke(client, session, outline_code)
            except Exception as exc:  # noqa: BLE001
                outline = {"error": str(exc)[:200]}
            layout = None
            if route:
                try:
                    layout = _invoke(client, session, "return await eda.pcb_Document.autoLayout();")
                except Exception as exc:  # noqa: BLE001
                    layout = {"error": str(exc)[:200]}
            routed = _invoke(client, session, "return await eda.pcb_Document.autoRouting({layers:[1,2]});") if route else None
            drc = _invoke(client, session, "return await eda.pcb_Drc.checkDetailed({includeGroups:true});")
            export: dict[str, Any] = {}
            try:
                export_code = f"""
const out = {{}};
try {{
  const save = async (key, value, name) => {{
    if (!value) return;
    await eda.sys_FileSystem.saveFileToFileSystem({json.dumps(str(output))} + "/" + name, value);
    out[key] = true;
  }};
  try {{ out.gerber = true; await save('gerber', await eda.pcb_ManufactureData.getGerberFile('GERBER'), 'gerber.zip'); }} catch (e) {{ out.gerberError = String(e && e.message ? e.message : e); }}
  try {{ out.pnp = true; await save('pnp', await eda.pcb_ManufactureData.getPickAndPlaceFile('PnP','csv','mm'), 'pick-and-place.csv'); }} catch (e) {{ out.pnpError = String(e && e.message ? e.message : e); }}
  try {{ out.step = true; await save('step', await eda.pcb_ManufactureData.get3DFile('BOARD_3D','step',['Component Model','Via','Silkscreen','Wire In Signal Layer'],'Outfit',true), 'board.step'); }} catch (e) {{ out.stepError = String(e && e.message ? e.message : e); }}
  try {{ out.obj = true; await save('obj', await eda.pcb_ManufactureData.get3DFile('BOARD_OBJ','obj',['Component Model'],'Outfit',true), 'board.obj'); }} catch (e) {{ out.objError = String(e && e.message ? e.message : e); }}
  try {{
    const previewTab = await eda.dmt_EditorControl.openPcb3DPreview(await eda.dmt_EditorControl.openDocument({json.dumps(str(pcb.get("uuid")))}));
    out.previewTab = previewTab;
    if (previewTab) {{
      await eda.dmt_EditorControl.waitForDocumentReady(previewTab);
      const image = await eda.dmt_EditorControl.getCurrentRenderedAreaImage(previewTab);
      if (image) await eda.sys_FileSystem.saveFileToFileSystem({json.dumps(str(output / "preview-3d.png"))}, image);
      out.preview3d = true;
    }}
  }} catch (e) {{ out.preview3dError = String(e && e.message ? e.message : e); }}
}} catch (e) {{ out.error = String(e && e.message ? e.message : e); }}
return out;
"""
                export = _invoke(client, session, export_code, timeout=240)
            except Exception as exc:  # noqa: BLE001
                export = {"error": str(exc)[:300]}
            pcb_result = {"imported": imported, "outline": outline, "layout": layout,
                          "routing": routed, "drc": drc, "export": export, "artifacts": str(output)}
        except Exception as exc:  # noqa: BLE001 - schematic is still usable
            pcb_result = {"error": str(exc)[:300]}

        project_dir = Path(str(info.get("teamUuid") or "")) / str(info.get("name") or "").lstrip("/")
        return {
            "ok": True, "schema": "hardwareengineer.jlc-library/v1", "session": session,
            "visible": not headless, "project_uuid": project_uuid, "project_name": name,
            "friendly_name": friendly, "project_path": str(project_dir),
            "schematic": {"name": schematic_name, "uuid": schematic.get("uuid"), "page": page_name,
                          "page_uuid": page_uuid},
            "pcb": {"name": pcb.get("name"), "uuid": pcb.get("uuid")},
            "components": [
                {"designator": "R1", "lcsc": RESISTOR_LCSC, "mpn": resistor.get("name"),
                 "footprint": (resistor.get("footprint") or {}).get("name") or resistor.get("footprintName"),
                 "primitive": r_place},
                {"designator": "D1", "lcsc": LED_LCSC, "mpn": led.get("name"),
                 "footprint": (led.get("footprint") or {}).get("name") or led.get("footprintName"),
                 "primitive": d_place},
            ],
            "pins": {"R1.1": r1, "R1.2": r2, "D1.A": da, "D1.K": dk},
            "wires": wire_results, "sch_export": sch_extra,
            "order_url": sch_extra.get("orderUrl") if isinstance(sch_extra, dict) else None,
            "artifacts": str(output), "pcb_result": pcb_result,
        }
    except JlcError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise JlcError("library_project_failed", str(exc)[:500]) from exc


__all__ = ["LED_LCSC", "RESISTOR_LCSC", "create_library_led_project", "library_search"]
