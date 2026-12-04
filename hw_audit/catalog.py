"""Component catalogue: an offline reference set plus the official EasyEDA library search.

The built-in entries are a tiny, hand-written reference set used for offline demos and tests. They are labelled
``source: "builtin"`` and must not be mistaken for live vendor stock. Live search calls the verified
``eda.lib_Device.search(key, libraryUuid?, classification?, symbolType?, itemsOfPage?, page?)`` API through the
bridge and is labelled ``source: "live"``. Fields the API does not return (stock, LCSC id) stay ``None``; they are
never filled with invented values.

Copying a device uses ``eda.lib_Device.copy(deviceUuid, libraryUuid, targetLibraryUuid, targetClassification?,
newDeviceName?)``. A same-name copy fails inside EDA, so the caller gets a conflict report before the write and can
choose a new name.
"""

from __future__ import annotations

import json
from typing import Any

from .bridge.gateway import BridgeClient, BridgeEndpoint
from .i18n import tr

BUILTIN: list[dict[str, Any]] = [
    {"lcsc": "C25804", "mpn": "0402WGF1002TCE", "package": "0402", "stock": 0,
     "description": "10 kOhm 1% 1/16W thick film resistor", "category": "resistor"},
    {"lcsc": "C25905", "mpn": "0402WGF1001TCE", "package": "0402", "stock": 0,
     "description": "1 kOhm 1% 1/16W thick film resistor", "category": "resistor"},
    {"lcsc": "C1525", "mpn": "CL05B104KO5NNNC", "package": "0402", "stock": 0,
     "description": "100 nF 16 V X7R ceramic capacitor", "category": "capacitor"},
    {"lcsc": "C15849", "mpn": "CL05A106MQ5NUNC", "package": "0402", "stock": 0,
     "description": "10 uF 6.3 V X5R ceramic capacitor", "category": "capacitor"},
    {"lcsc": "C116386", "mpn": "STM32F103C8T6", "package": "LQFP-48", "stock": 0,
     "description": "ARM Cortex-M3 72 MHz 64 KB flash MCU", "category": "mcu"},
    {"lcsc": "C2934562", "mpn": "ESP32-C3-MINI-1-N4", "package": "SMD-53", "stock": 0,
     "description": "Wi-Fi/BLE 5.0 module, 4 MB flash", "category": "mcu"},
    {"lcsc": "C2040", "mpn": "RP2040", "package": "QFN-56", "stock": 0,
     "description": "Dual Cortex-M0+ 133 MHz microcontroller", "category": "mcu"},
    {"lcsc": "C74752", "mpn": "MP1584EN-LF-Z", "package": "SOIC-8", "stock": 0,
     "description": "3 A 1.5 MHz step-down converter", "category": "regulator"},
]

LIVE_SEARCH_CODE = """
const kw = %(keyword)s;
const page = %(page)d;
const perPage = %(per_page)d;
const items = await eda.lib_Device.search(kw, undefined, undefined, undefined, perPage, page);
const pick = (obj, names) => {
  const keys = Object.keys(obj || {});
  for (const wanted of names) {
    const hit = keys.find(k => k.toLowerCase().replace(/[\\s_\\-]/g, '') === wanted);
    if (hit !== undefined) {
      const value = obj[hit];
      if (value !== undefined && value !== null && String(value).trim() !== '') return value;
    }
  }
  return null;
};
return { items: (items || []).map(d => {
  const op = d.otherProperty || {};
  return {
    uuid: d.uuid ?? null,
    libraryUuid: d.libraryUuid ?? null,
    name: d.name ?? null,
    description: d.description ?? null,
    package: (d.footprint && d.footprint.name) ?? d.footprintName ?? null,
    symbol: d.symbol ? { uuid: d.symbol.uuid ?? null, libraryUuid: d.symbol.libraryUuid ?? null,
                         name: d.symbol.name ?? null } : null,
    lcsc: pick(op, ['supplierpart', 'lcsc', 'lcscpart', 'lcscpartnumber', 'jlcpcbpart']),
    mpn: pick(op, ['manufacturerpart', 'manufacturerpartnumber', 'mpn', 'partnumber', 'model']),
    manufacturer: pick(op, ['manufacturer', 'mfr', 'brand']),
    stock: pick(op, ['stock', 'inventory', 'quantityavailable', 'stockquantity']),
    classification: d.classification ?? null,
    otherProperty: op,
  };
}) };
"""

COPY_CODE = """
const copied = await eda.lib_Device.copy(%(device)s, %(library)s, %(target)s, %(classification)s, %(name)s);
return { uuid: copied ?? null };
"""

CONFLICT_CODE = """
const found = await eda.lib_Device.search(%(name)s, %(target)s, undefined, undefined, 100, 1);
return { names: (found || []).map(d => d.name || null).filter(Boolean) };
"""


def _norm(text: str | None) -> str:
    return (text or "").strip().lower()


def _as_text(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("name") or value.get("uuid") or "")
    return "" if value is None else str(value)


def search_builtin(keyword: str = "", package: str = "", in_stock: bool = False) -> list[dict[str, Any]]:
    words = [w for w in _norm(keyword).replace(",", " ").split() if w]
    results = []
    for item in BUILTIN:
        haystack = " ".join(str(item.get(k, "")) for k in ("lcsc", "mpn", "description", "category")).lower()
        if words and not all(word in haystack for word in words):
            continue
        if package and _norm(package) != _norm(item.get("package")):
            continue
        if in_stock and not (item.get("stock") or 0) > 0:
            continue
        results.append({**item, "source": "builtin"})
    return results


def _normalize_live_item(item: dict[str, Any]) -> dict[str, Any]:
    stock = item.get("stock")
    try:
        stock = int(float(stock)) if stock not in (None, "") else None
    except (TypeError, ValueError):
        stock = None
    return {
        "lcsc": _as_text(item.get("lcsc")) or None,
        "mpn": _as_text(item.get("mpn")) or _as_text(item.get("name")) or None,
        "package": _as_text(item.get("package")) or None,
        "stock": stock,
        "description": item.get("description") or item.get("name") or "",
        "manufacturer": _as_text(item.get("manufacturer")) or None,
        "uuid": item.get("uuid"),
        "libraryUuid": item.get("libraryUuid"),
        "symbol": item.get("symbol") if isinstance(item.get("symbol"), dict) else None,
        "source": "live",
    }


def _apply_filters(items: list[dict[str, Any]], package: str, in_stock: bool) -> tuple[list[dict[str, Any]],
                                                                                        dict[str, Any]]:
    package_text = _norm(package)
    filtered = items
    if package_text:
        filtered = [item for item in filtered if package_text in _norm(_as_text(item.get("package")))]
    stock_known = any(item.get("stock") is not None for item in filtered)
    if in_stock:
        if stock_known:
            filtered = [item for item in filtered if (item.get("stock") or 0) > 0]
        # If no item carries stock data the filter cannot be applied honestly; keep the rows and say so.
    return filtered, {"package": bool(package_text), "inStock": in_stock, "stockKnown": stock_known}


def search(client: BridgeClient | None = None, endpoint: BridgeEndpoint | None = None, *,
           keyword: str = "", package: str = "", in_stock: bool = False,
           page: int = 1, per_page: int = 50) -> dict[str, Any]:
    warnings: list[dict[str, Any]] = []
    if client is not None:
        try:
            reply = client.execute(
                LIVE_SEARCH_CODE % {"keyword": json.dumps(keyword), "page": max(1, int(page)),
                                    "per_page": max(1, min(100, int(per_page)))},
                endpoint, timeout=30)
            raw_items = reply.get("items")
            if not isinstance(raw_items, list):
                raise ValueError("lib_Device.search returned no item list")
            items = [_normalize_live_item(item) for item in raw_items if isinstance(item, dict)]
            items, filters = _apply_filters(items, package, in_stock)
            if in_stock and not filters["stockKnown"]:
                warnings.append({"code": "STOCK_UNKNOWN",
                                 "message": tr("catalog.stock_unknown")})
            return {"status": "ok", "source": "live", "items": items, "filters": filters,
                    "message": tr("catalog.live_result", count=len(items)), "warnings": warnings}
        except Exception as exc:  # noqa: BLE001 - a failed live call falls back explicitly
            warnings.append({"code": "LIVE_SEARCH_FAILED",
                             "message": tr("catalog.live_failed", reason=str(exc)[:200])})

    items = search_builtin(keyword, package, in_stock)
    if items:
        return {"status": "ok", "source": "builtin", "items": items,
                "filters": {"package": bool(package), "inStock": in_stock, "stockKnown": True},
                "message": tr("catalog.builtin_result", count=len(items)), "warnings": warnings}
    return {"status": "unavailable", "source": "builtin" if client is None else "none", "items": [],
            "message": tr("catalog.no_result", keyword=keyword or "*", package=package or "*"),
            "warnings": warnings}


def copy_cbb(client: BridgeClient | None, endpoint: BridgeEndpoint | None, *, device_uuid: str, library_uuid: str,
             target_library_uuid: str, new_name: str = "",
             target_classification: list[str] | None = None,
             conflict_policy: str = "fail") -> dict[str, Any]:
    """Copy a library device. Never assumes a copy API exists and never overwrites a same-name device silently."""
    if client is None:
        return {"ok": False, "status": "unavailable", "uuid": None,
                "message": tr("catalog.copy_unavailable"), "conflictChecked": False}
    if not device_uuid or not library_uuid or not target_library_uuid:
        return {"ok": False, "status": "invalid", "uuid": None,
                "message": tr("catalog.copy_args"), "conflictChecked": False}
    if conflict_policy not in ("fail",):
        return {"ok": False, "status": "invalid", "uuid": None,
                "message": tr("catalog.copy_policy", policy=conflict_policy), "conflictChecked": False}

    conflict_checked = False
    if new_name:
        try:
            existing = client.execute(CONFLICT_CODE % {"name": json.dumps(new_name),
                                                        "target": json.dumps(target_library_uuid)},
                                      endpoint, timeout=30)
            names = [str(name).strip().lower() for name in existing.get("names") or [] if name]
            conflict_checked = True
            if new_name.strip().lower() in names:
                return {"ok": False, "status": "conflict", "uuid": None, "conflictChecked": True,
                        "message": tr("catalog.copy_conflict", name=new_name)}
        except Exception as exc:  # noqa: BLE001 - do not risk a silent overwrite
            return {"ok": False, "status": "blocked", "uuid": None, "conflictChecked": False,
                    "message": tr("catalog.copy_conflict_unverified", reason=str(exc)[:200])}

    classification = "undefined" if target_classification is None else json.dumps(target_classification,
                                                                                    ensure_ascii=False)
    name = "undefined" if not new_name else json.dumps(new_name, ensure_ascii=False)
    try:
        reply = client.execute(COPY_CODE % {"device": json.dumps(device_uuid), "library": json.dumps(library_uuid),
                                            "target": json.dumps(target_library_uuid),
                                            "classification": classification, "name": name},
                               endpoint, write=True)
    except Exception as exc:  # noqa: BLE001 - reported as a structured failure
        return {"ok": False, "status": "failed", "uuid": None, "conflictChecked": conflict_checked,
                "message": tr("catalog.copy_failed", reason=str(exc)[:200])}
    uuid = reply.get("uuid")
    return {"ok": bool(uuid), "status": "copied" if uuid else "failed", "uuid": uuid,
            "conflictChecked": conflict_checked,
            "message": tr("catalog.copy_done", name=new_name or device_uuid) if uuid
            else tr("catalog.copy_empty")}
