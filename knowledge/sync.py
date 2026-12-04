"""Live catalogue synchronization through the official Run API Gateway.

Search uses ``eda.lib_Device.search`` and exact lookups use the batch form of ``eda.lib_Device.getByLcscIds``.
Both return library items, not vendor stock guarantees; missing fields stay empty instead of being invented.
"""

from __future__ import annotations

import json
from typing import Any

from ..bridge.gateway import BridgeClient, BridgeEndpoint
from ..catalog import search as catalog_search
from .db import upsert_component

BY_LCSC = """
const ids = %(ids)s;
const items = await eda.lib_Device.getByLcscIds(ids, undefined, false);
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
    uuid: d.uuid ?? null, libraryUuid: d.libraryUuid ?? null, name: d.name ?? null,
    description: d.description ?? null,
    package: (d.footprint && d.footprint.name) ?? d.footprintName ?? null,
    symbol: d.symbol ? { uuid: d.symbol.uuid ?? null, libraryUuid: d.symbol.libraryUuid ?? null } : null,
    lcsc: d.supplierId ?? pick(op, ['supplierpart', 'lcsc', 'lcscpart', 'lcscpartnumber']),
    mpn: d.manufacturerId ?? pick(op, ['manufacturerpart', 'manufacturerpartnumber', 'mpn', 'partnumber']),
    manufacturer: d.manufacturer ?? pick(op, ['manufacturer', 'mfr', 'brand']),
    stock: pick(op, ['stock', 'inventory', 'quantityavailable']),
    classification: d.classification ?? null,
    otherProperty: op,
  };
}) };
"""


def _classification_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("name") or value.get("title") or "")
    if isinstance(value, list):
        parts = [_classification_text(item) for item in value]
        return " / ".join(part for part in parts if part)
    return ""


def _normalize(item: dict[str, Any]) -> dict[str, Any] | None:
    lcsc = str(item.get("lcsc") or "").strip().upper()
    mpn = str(item.get("mpn") or item.get("name") or "").strip()
    if not (lcsc or mpn):
        return None
    attributes: dict[str, Any] = {}
    other = item.get("otherProperty")
    if isinstance(other, dict):
        attributes["otherProperty"] = other
    symbol = item.get("symbol")
    if isinstance(symbol, dict):
        attributes["symbol"] = symbol
    if item.get("uuid"):
        attributes["deviceUuid"] = item.get("uuid")
    if item.get("libraryUuid"):
        attributes["libraryUuid"] = item.get("libraryUuid")
    return {
        "lcsc": lcsc,
        "mpn": mpn,
        "manufacturer": item.get("manufacturer") or "",
        "package": item.get("package") or "",
        "category": _classification_text(item.get("classification")),
        "description": item.get("description") or item.get("name") or "",
        "stock": item.get("stock"),
        "attributes": attributes,
    }


def sync_from_bridge(conn: Any, client: BridgeClient, *, queries: list[str] | None = None,
                     lcsc_ids: list[str] | None = None, per_page: int = 30,
                     endpoint: BridgeEndpoint | None = None) -> dict[str, Any]:
    """Fetch matching library items and cache them. Returns explicit per-query/per-id errors."""
    result: dict[str, Any] = {"imported": 0, "updated": 0, "searches": [], "lcsc": [], "errors": []}
    for query in [value.strip() for value in (queries or []) if value.strip()]:
        value = catalog_search(client, endpoint, keyword=query, per_page=per_page)
        if value.get("status") != "ok":
            result["errors"].append({"query": query, "reason": (value.get("message") or {}).get("en")
                                     if isinstance(value.get("message"), dict) else value.get("message")})
            result["searches"].append({"query": query, "items": 0})
            continue
        count = 0
        for item in value.get("items") or []:
            normalized = _normalize(item)
            if normalized is None:
                continue
            _, created = upsert_component(conn, normalized, source="live", source_ref=f"search:{query}")
            result["imported"] += 1 if created else 0
            result["updated"] += 0 if created else 1
            count += 1
        result["searches"].append({"query": query, "items": count})
    ids = [value.strip().upper() for value in (lcsc_ids or []) if value.strip()]
    if ids:
        try:
            reply = client.execute(BY_LCSC % {"ids": json.dumps(ids)}, endpoint, timeout=60)
            for item in reply.get("items") or []:
                if not isinstance(item, dict):
                    continue
                normalized = _normalize(item)
                if normalized is None:
                    continue
                _, created = upsert_component(conn, normalized, source="live",
                                              source_ref=f"lcsc:{normalized['lcsc']}")
                result["imported"] += 1 if created else 0
                result["updated"] += 0 if created else 1
                result["lcsc"].append(normalized["lcsc"])
        except Exception as exc:  # noqa: BLE001 - reported explicitly, not hidden
            result["errors"].append({"lcsc": ids, "reason": str(exc)[:200]})
    result["ok"] = not result["errors"]
    return result
