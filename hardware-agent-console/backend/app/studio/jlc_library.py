"""嘉立创 / 立创EDA 元件库镜像（JLC library mirror for PCB Studio）.

The library is copied into the user's own software:

* Remote catalog search  -> https://jlcpcb.com (JLCPCB SMT component API)
* Official component data -> https://easyeda.com (嘉立创EDA/EasyEDA official library)
  gives symbol SVG, footprint geometry (pads), 3D model reference and metadata.
* Everything is normalised and stored in a local SQLite database so the studio
  works fully offline afterwards.

Source attribution (required by the 立创EDA/EasyEDA official library licence):
嘉立创EDA/EasyEDA官方库 — https://lceda.cn/ · https://easyeda.com
The original licence text shipped with each component is preserved in the
``license`` field and must not be removed from stored/exported parts.
"""

from __future__ import annotations

import copy
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from .footprints import (
    infer_body,
    parse_easyeda_package,
    parse_symbol_pins,
    synth_chip,
    synth_crystal_3225,
    synth_header,
    synth_qfp,
    synth_sop,
    synth_sot223,
    synth_sot23,
    synth_usb_c,
)

JLC_SOURCE = "嘉立创EDA/EasyEDA官方库"
JLC_ATTRIBUTION = (
    "元件库数据来源：嘉立创EDA/EasyEDA官方库（https://lceda.cn/ · https://easyeda.com）"
    "及嘉立创 SMT 元件库；版权归嘉立创EDA所有。"
)
EASYEDA_LICENSE_FALLBACK = (
    "【版权归属/Copyright】嘉立创EDA/EasyEDA官方库（包括但不限于器件参数、原理图符号、PCB封装、3D模型、模块及相关数据）"
    "的版权及相关权利归嘉立创EDA所有。来源声明：嘉立创EDA/EasyEDA官方库 · https://lceda.cn/ · https://easyeda.com"
)

JLC_SEARCH_URL = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
EASYEDA_COMPONENT_URL = "https://easyeda.com/api/products/{code}/components?version=6.4.19.5"
EASYEDA_SVGS_URL = "https://easyeda.com/api/products/{code}/svgs"

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": "https://easyeda.com/",
    "Origin": "https://easyeda.com",
}

SEED_PATH = Path(__file__).resolve().parent / "seed_parts.json"

# Curated keyword presets for bulk incremental sync. They only drive the official
# JLCPCB SMT search API + EasyEDA library API with rate limiting (no scraping).
SYNC_PRESETS: list[dict[str, Any]] = [
    {
        "id": "mcu",
        "label": "MCU / 主控",
        "keywords": ["STM32F103", "STM32F407", "STM32G0", "STM32F030", "GD32F103", "ATmega328P", "ATmega2560", "RP2040", "ESP32-C3", "ESP32-S3", "ESP8266", "CH32V103", "CH340", "CP2102", "FT232RL", "STC8H"],
    },
    {
        "id": "power",
        "label": "电源 / LDO / DC-DC / 充电",
        "keywords": ["AMS1117", "LM1117", "XC6206", "ME6211", "TPS5430", "TPS62160", "MP1584", "MP2307", "LM2596", "MT3608", "TPS63020", "LM7805", "TLV62568", "SY8120", "TP4056", "IP5306", "DW01", "FS8205", "BQ24075", "LTC4054", "ME2108", "XL1509"],
    },
    {
        "id": "interface",
        "label": "接口 / 逻辑 / 存储",
        "keywords": ["MAX3232", "MAX485", "SP3485", "74HC595", "74HC165", "74HC04", "74HC245", "SN74LVC1G", "ULN2003", "ULN2803", "TCA9548A", "PCA9685", "W25Q64", "W25Q128", "AT24C02", "AT24C32", "24LC256", "DS1307", "DS3231", "PCF8563", "TXS0108E", "SN74HC14"],
    },
    {
        "id": "analog",
        "label": "运放 / 比较器 / 模拟",
        "keywords": ["LM358", "LM324", "TL072", "TL074", "OPA2134", "NE5532", "LM393", "LM339", "NE555", "LM386", "PAM8403", "MAX98357", "MCP4725", "ADS1115", "ADS1256", "DAC8552", "INA219", "INA226", "ACS712", "REF3030", "LM317"],
    },
    {
        "id": "discrete",
        "label": "分立器件 / 二极管 / 三极管 / MOS",
        "keywords": ["1N4148", "SS34", "SS14", "BAT54", "SMBJ5.0A", "SM4007", "1N4007", "2N2222", "S8050", "S8550", "S9013", "BC847", "MMBT3904", "AO3400", "AO3401", "IRF540N", "IRLZ44N", "IRF3205", "2N7002", "BSS138", "BSS84", "TIP122", "TIP127", "SI2302"],
    },
    {
        "id": "passive",
        "label": "阻容感 / 晶振",
        "keywords": ["resistor 0603", "resistor 0805", "resistor 0402", "resistor 1206", "capacitor 0603", "capacitor 0805", "capacitor 1206", "electrolytic capacitor", "power inductor", "ferrite bead", "common mode choke", "crystal 8MHz", "crystal 16MHz", "crystal 32.768kHz", "resonator"],
    },
    {
        "id": "sensor",
        "label": "传感器",
        "keywords": ["AHT20", "AHT10", "SHT30", "SHT40", "BMP280", "BME280", "DS18B20", "BH1750", "AP3216C", "MPU6050", "MPU9250", "QMC5883L", "VL53L0X", "MAX30102", "HX711", "MLX90614", "SCD40", "SGP30", "ENS160", "DHT11"],
    },
    {
        "id": "connector",
        "label": "连接器 / 开关 / 机电",
        "keywords": ["Type-C 16P", "Type-C 6P", "USB Type-A", "XH2.54", "PH2.0", "2.54mm pin header", "JST connector", "terminal block", "Micro SD slot", "FPC connector", "HDMI connector", "RJ45", "tactile switch", "DIP switch", "relay 5V", "buzzer", "electromagnetic buzzer", "DC power jack"],
    },
    {
        "id": "opto",
        "label": "光电器件 / LED",
        "keywords": ["LED 0603", "LED 0805", "RGB LED 5050", "WS2812B", "WS2812", "PC817", "TLP521", "6N137", "IR receiver", "IR LED", "phototransistor", "7 segment display"],
    },
    {
        "id": "wireless",
        "label": "无线 / 通信",
        "keywords": ["ESP32-WROOM", "ESP-12F", "NRF24L01", "HC-05", "SIM800C", "SIM7600", "LoRa SX1278", "E22", "CH9141", "Bluetooth module"],
    },
]
DEFAULT_SYNC_PRESET_IDS: list[str] = [p["id"] for p in SYNC_PRESETS]


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def data_dir() -> Path:
    override = os.environ.get("STUDIO_DATA_DIR")
    if override:
        path = Path(override)
    else:
        path = Path(__file__).resolve().parents[2] / "data" / "studio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    name = os.environ.get("STUDIO_LIBRARY_DB", "jlc_library.sqlite3")
    return data_dir() / name


# ---------------------------------------------------------------------------
# Remote fetchers (replaceable in tests)
# ---------------------------------------------------------------------------


def _http_get_json(url: str, *, timeout: float = 20.0, retries: int = 3) -> dict[str, Any]:
    import httpx

    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            with httpx.Client(timeout=timeout, headers=BROWSER_HEADERS, follow_redirects=True) as client:
                resp = client.get(url)
            if resp.status_code == 200:
                return resp.json()
            last_exc = RuntimeError(f"HTTP {resp.status_code} from {url}")
        except Exception as exc:  # noqa: BLE001 - network layer normalises errors
            last_exc = exc
        if attempt + 1 < retries:
            time.sleep(0.4 * (attempt + 1))
    raise RuntimeError(f"请求失败：{url}（{last_exc}）")


def search_jlc_remote(keyword: str, *, page: int = 1, page_size: int = 20, library_type: str | None = None) -> dict[str, Any]:
    """Search the JLCPCB SMT component catalog (real remote API)."""
    import httpx

    payload: dict[str, Any] = {"keyword": keyword, "currentPage": page, "pageSize": page_size}
    if library_type in ("base", "expand"):
        payload["componentLibraryType"] = library_type
    with httpx.Client(timeout=25.0, headers=BROWSER_HEADERS, follow_redirects=True) as client:
        resp = client.post(JLC_SEARCH_URL, json=payload)
    resp.raise_for_status()
    data = resp.json()
    info = ((data or {}).get("data") or {}).get("componentPageInfo") or {}
    items = [it for it in (info.get("list") or []) if isinstance(it, dict)]
    return {"total": int(info.get("total") or 0), "items": items, "raw": data}


def fetch_easyeda_component(code: str) -> dict[str, Any]:
    """Fetch official EasyEDA/立创EDA component data (symbol, footprint, 3D reference)."""
    comp = _http_get_json(EASYEDA_COMPONENT_URL.format(code=code))
    result = comp.get("result") or {}
    if not result:
        raise RuntimeError(f"立创EDA 未返回元件 {code} 的数据")
    svgs_raw = _http_get_json(EASYEDA_SVGS_URL.format(code=code))
    svg_items = svgs_raw.get("result") or []
    symbol_svg = ""
    footprint_svg = ""
    for item in svg_items if isinstance(svg_items, list) else []:
        doc_type = item.get("docType")
        if doc_type == 2 and not symbol_svg:
            symbol_svg = item.get("svg") or ""
        elif doc_type == 4 and not footprint_svg:
            footprint_svg = item.get("svg") or ""
    return {"component": result, "symbol_svg": symbol_svg, "footprint_svg": footprint_svg}


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------


def _guess_package_name(spec: str, package_raw: str = "") -> str:
    text = (spec or "").strip()
    if text:
        return re.sub(r"\(.*?\)", "", text).strip()
    m = re.search(r"([A-Za-z0-9\-]+(?:0603|0805|0402|1206|1210|SOT-?23\d?|SOP-\d+|LQFP-\d+|QFN-?\d+|SMA|SOD-\d+))", package_raw or "", re.I)
    return m.group(1) if m else (package_raw or "")


def synth_footprint_from_package(spec: str, category: str = "") -> dict[str, Any] | None:
    """Best-effort synthetic footprint when official footprint data is unavailable."""
    t = f"{spec} {category}".lower()
    cat = (category or "").lower()
    size_match = re.search(r"(0402|0603|0805|1206|1210)", t)
    if size_match and any(k in cat for k in ("resistor", "capacitor", "led", "inductor", "电阻", "电容")):
        size = size_match.group(1)
        if "led" in cat:
            return synth_chip("led", size)
        if "capacitor" in cat:
            return synth_chip("capacitor", size)
        if "inductor" in cat:
            return synth_chip("inductor", size)
        return synth_chip("resistor", size)
    m = re.search(r"(lqfp|tqfp|qfp)[-_ ]?(\d+)", t)
    if m:
        pins = int(m.group(2))
        body = 7.0 if pins in (32, 48) else 10.0
        pitch = 0.5 if "lqfp" in m.group(1) else 0.8
        return synth_qfp(pins, body, pitch)
    m = re.search(r"(sop|soic|tssop|ssop)[-_ ]?(\d+)", t)
    if m:
        return synth_sop(int(m.group(2)))
    if "sot-223" in t or "sot223" in t:
        return synth_sot223()
    if "sot-23" in t or "sot23" in t:
        pins = 5 if "5" in (spec or "") else 3
        return synth_sot23(pins)
    if "type-c" in t or "usb-c" in t or "usb c" in t:
        return synth_usb_c()
    if "3225" in t or "crystal" in t or "xtal" in t:
        return synth_crystal_3225()
    m = re.search(r"(\d+)\s*[xX×]\s*(\d+).*?(?:pin|header|排针)", t)
    if "header" in t or "排针" in (category or ""):
        return synth_header(4, 1)
    return None


def normalize_jlc_item(item: dict[str, Any]) -> dict[str, Any]:
    code = str(item.get("componentCode") or "").strip().upper()
    return {
        "code": code,
        "mpn": str(item.get("componentModelEn") or item.get("componentModelHigh") or "").strip(),
        "brand": str(item.get("componentBrandEn") or "").strip(),
        "category": str(item.get("componentTypeEn") or item.get("firstSortName") or "").strip(),
        "category_cn": str(item.get("firstSortName") or "").strip(),
        "package": _guess_package_name(str(item.get("componentSpecificationEn") or ""), str(item.get("urlSuffix") or "")),
        "package_long": str(item.get("componentSpecificationEn") or "").strip(),
        "description": str(item.get("erpComponentName") or item.get("describe") or "").strip(),
        "stock": int(item.get("stockCount") or 0),
        "jlc_class": str(item.get("componentLibraryType") or "expand"),
        "price": item.get("initialPrice"),
        "price_breaks": item.get("componentPrices") or [],
        "datasheet": str(item.get("dataManualUrl") or item.get("dataManualOfficialLink") or ""),
        "lcsc_url": str(item.get("lcscGoodsUrl") or ""),
        "attributes": [
            {"name": str(a.get("attribute_name_en") or ""), "value": str(a.get("attribute_value_name") or "")}
            for a in (item.get("attributes") or [])
            if a.get("attribute_name_en")
        ][:24],
        "jlc_component_id": item.get("componentId"),
    }


def build_part_record(
    jlc_item: dict[str, Any],
    easyeda: dict[str, Any] | None = None,
    *,
    source: str = "jlc_remote_sync",
) -> dict[str, Any]:
    """Combine JLCPCB catalog metadata with EasyEDA official library data."""
    base = normalize_jlc_item(jlc_item)
    code = base["code"]
    footprint: dict[str, Any] | None = None
    symbol_svg = ""
    footprint_svg = ""
    symbol_pins: list[dict[str, str]] = []
    model_3d: dict[str, Any] = {"uuid": None, "name": ""}
    license_text = EASYEDA_LICENSE_FALLBACK
    official_title = ""
    doc_uuid = ""

    if easyeda:
        comp = easyeda.get("component") or {}
        symbol_svg = easyeda.get("symbol_svg") or ""
        footprint_svg = easyeda.get("footprint_svg") or ""
        official_title = str(comp.get("title") or "")
        doc_uuid = str(comp.get("uuid") or "")
        data_str = comp.get("dataStr")
        if isinstance(data_str, str):
            try:
                data_str = json.loads(data_str)
            except Exception:  # noqa: BLE001
                data_str = None
        if isinstance(data_str, dict):
            symbol_pins = parse_symbol_pins(data_str)
            c_para = (data_str.get("head") or {}).get("c_para") or {}
            if c_para.get("Manufacturer") and not base["brand"]:
                base["brand"] = str(c_para.get("Manufacturer"))
            if c_para.get("name") and not base["mpn"]:
                base["mpn"] = str(c_para.get("name"))
            if c_para.get("package"):
                base["package"] = base["package"] or _guess_package_name("", str(c_para.get("package")))
        pkg_detail = comp.get("packageDetail") or {}
        pkg_ds = pkg_detail.get("dataStr")
        if isinstance(pkg_ds, str):
            try:
                pkg_ds = json.loads(pkg_ds)
            except Exception:  # noqa: BLE001
                pkg_ds = None
        footprint = parse_easyeda_package(pkg_ds if isinstance(pkg_ds, dict) else None)
        if footprint:
            model_3d = footprint.get("model_3d") or model_3d
            head = (pkg_ds or {}).get("head") or {}
            if head.get("license"):
                license_text = str(head["license"])
            pkg_title = str(pkg_detail.get("title") or footprint.get("name") or "")
            if pkg_title:
                footprint["name"] = pkg_title
                base["package"] = base["package"] or _guess_package_name(pkg_title)
        szlcsc = comp.get("szlcsc") or {}
        if isinstance(szlcsc, dict) and szlcsc.get("image"):
            base["image"] = ("https:" + szlcsc["image"]) if str(szlcsc["image"]).startswith("//") else str(szlcsc["image"])
        if comp.get("description") and not base["description"]:
            base["description"] = str(comp["description"])
        if comp.get("lcsc") and isinstance(comp["lcsc"], dict):
            if comp["lcsc"].get("stock") is not None and not base["stock"]:
                base["stock"] = int(comp["lcsc"].get("stock") or 0)

    footprint_source = "jlc_library" if footprint else "synthesized"
    if footprint is None:
        footprint = synth_footprint_from_package(base.get("package_long") or base.get("package") or "", base.get("category") or "")
    elif not any(p.get("lcil") for p in footprint["pads"]):
        footprint["source"] = "jlc_library"
    # Ensure 3D body is sensible and preserve official footprint name.
    if footprint:
        footprint["body"] = footprint.get("body") or infer_body(
            footprint.get("name", ""), model_name=model_3d.get("name", ""), pads=footprint.get("pads"), category=base.get("category", "")
        )
        footprint["pads"] = [
            {k: v for k, v in pad.items() if k != "lcil"} for pad in footprint.get("pads", [])
        ]

    record = {
        **base,
        "code": code,
        "title": official_title or base["mpn"],
        "uuid": doc_uuid,
        "footprint": footprint,
        "footprint_source": footprint_source,
        "footprint_name": (footprint or {}).get("name") or base.get("package") or "",
        "symbol": {"svg": symbol_svg, "pins": symbol_pins},
        "footprint_svg": footprint_svg,
        "model_3d": model_3d or {"uuid": None, "name": ""},
        "license": license_text,
        "attribution": JLC_ATTRIBUTION,
        "source": source,
        "source_label": (
            "嘉立创EDA/EasyEDA官方库 + JLCPCB SMT 库" if easyeda else "JLCPCB SMT 库（封装为本地合成）"
        ),
        "synced_at": now_iso(),
    }
    return record


# ---------------------------------------------------------------------------
# SQLite mirror
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS parts (
    code TEXT PRIMARY KEY,
    mpn TEXT,
    brand TEXT,
    category TEXT,
    package TEXT,
    description TEXT,
    stock INTEGER,
    jlc_class TEXT,
    price REAL,
    footprint_source TEXT,
    payload TEXT NOT NULL,
    source TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_parts_mpn ON parts(mpn);
CREATE INDEX IF NOT EXISTS idx_parts_category ON parts(category);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT,
    kind TEXT,
    query TEXT,
    fetched INTEGER,
    added INTEGER,
    updated INTEGER,
    status TEXT,
    message TEXT
);
CREATE TABLE IF NOT EXISTS sync_jobs (
    id TEXT PRIMARY KEY,
    kind TEXT,
    status TEXT,
    params TEXT,
    keywords TEXT,
    total_steps INTEGER DEFAULT 0,
    done_steps INTEGER DEFAULT 0,
    added INTEGER DEFAULT 0,
    updated INTEGER DEFAULT 0,
    failed INTEGER DEFAULT 0,
    skipped INTEGER DEFAULT 0,
    total_in_db INTEGER DEFAULT 0,
    current TEXT,
    items TEXT,
    message TEXT,
    cancel_requested INTEGER DEFAULT 0,
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT
);
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path()), timeout=15.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(*, load_seed: bool = True) -> None:
    conn = _connect()
    try:
        conn.executescript(_SCHEMA)
        conn.commit()
        count = conn.execute("SELECT COUNT(*) AS n FROM parts").fetchone()["n"]
        seeded = conn.execute("SELECT value FROM meta WHERE key='seeded'").fetchone()
        if load_seed and count == 0 and not seeded and SEED_PATH.is_file():
            seed_records = json.loads(SEED_PATH.read_text(encoding="utf-8"))
            upsert_parts(seed_records, conn=conn, kind="seed", query="seed_parts")
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seeded', ?)", (now_iso(),))
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('seed_count', ?)", (str(len(seed_records)),))
            conn.commit()
    finally:
        conn.close()


def upsert_parts(records: Iterable[dict[str, Any]], *, conn: sqlite3.Connection | None = None, kind: str = "import", query: str = "") -> dict[str, int]:
    own = conn is None
    if conn is None:
        init_db(load_seed=False)
        conn = _connect()
    added = updated = 0
    for rec in records:
        code = str(rec.get("code") or "").upper()
        if not code:
            continue
        existed = conn.execute("SELECT 1 FROM parts WHERE code=?", (code,)).fetchone() is not None
        payload = json.dumps(rec, ensure_ascii=False)
        conn.execute(
            """
            INSERT INTO parts(code, mpn, brand, category, package, description, stock, jlc_class, price, footprint_source, payload, source, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(code) DO UPDATE SET
              mpn=excluded.mpn, brand=excluded.brand, category=excluded.category, package=excluded.package,
              description=excluded.description, stock=excluded.stock, jlc_class=excluded.jlc_class, price=excluded.price,
              footprint_source=excluded.footprint_source, payload=excluded.payload, source=excluded.source, updated_at=excluded.updated_at
            """,
            (
                code, rec.get("mpn", ""), rec.get("brand", ""), rec.get("category", ""), rec.get("package", ""),
                rec.get("description", ""), int(rec.get("stock") or 0), rec.get("jlc_class", "expand"), rec.get("price"),
                rec.get("footprint_source", "synthesized"), payload, rec.get("source", kind), rec.get("synced_at") or now_iso(),
            ),
        )
        if existed:
            updated += 1
        else:
            added += 1
    conn.execute(
        "INSERT INTO sync_log(ts, kind, query, fetched, added, updated, status, message) VALUES (?,?,?,?,?,?,?,?)",
        (now_iso(), kind, query, added + updated, added, updated, "ok", ""),
    )
    if own:
        conn.commit()
        conn.close()
    return {"added": added, "updated": updated}


def _summary(row: sqlite3.Row) -> dict[str, Any]:
    payload = json.loads(row["payload"])
    fp = payload.get("footprint") or {}
    return {
        "code": row["code"],
        "mpn": row["mpn"],
        "brand": row["brand"],
        "category": row["category"],
        "package": row["package"],
        "description": row["description"],
        "stock": row["stock"],
        "jlc_class": row["jlc_class"],
        "price": row["price"],
        "footprint_source": row["footprint_source"],
        "footprint_name": payload.get("footprint_name", ""),
        "pad_count": len(fp.get("pads") or []),
        "body_type": (fp.get("body") or {}).get("type", "block"),
        "has_symbol": bool((payload.get("symbol") or {}).get("svg")),
        "has_footprint_svg": bool(payload.get("footprint_svg")),
        "has_3d": bool((payload.get("model_3d") or {}).get("uuid") or (payload.get("model_3d") or {}).get("name")),
        "source": payload.get("source", row["source"]),
        "source_label": payload.get("source_label", ""),
        "synced_at": payload.get("synced_at", row["updated_at"]),
        "pins": len((payload.get("symbol") or {}).get("pins") or []),
        "pins_edited": bool((payload.get("symbol") or {}).get("edited")),
    }


def list_parts(
    *,
    q: str = "",
    category: str = "",
    jlc_class: str = "",
    footprint_source: str = "",
    in_stock: bool = False,
    page: int = 1,
    page_size: int = 24,
    sort: str = "relevance",
) -> dict[str, Any]:
    init_db()
    conn = _connect()
    try:
        where: list[str] = []
        params: list[Any] = []
        if q:
            like = f"%{q.strip()}%"
            where.append("(code LIKE ? OR mpn LIKE ? OR brand LIKE ? OR description LIKE ? OR category LIKE ? OR package LIKE ?)")
            params.extend([like] * 6)
        if category:
            where.append("category LIKE ?")
            params.append(f"%{category}%")
        if jlc_class in ("base", "expand"):
            where.append("jlc_class = ?")
            params.append(jlc_class)
        if footprint_source:
            where.append("footprint_source = ?")
            params.append(footprint_source)
        if in_stock:
            where.append("stock > 0")
        clause = ("WHERE " + " AND ".join(where)) if where else ""
        total = conn.execute(f"SELECT COUNT(*) AS n FROM parts {clause}", params).fetchone()["n"]
        order = {
            "stock": "stock DESC, code ASC",
            "price": "price ASC, stock DESC",
            "code": "code ASC",
            "recent": "updated_at DESC, code ASC",
        }.get(sort, "stock DESC, code ASC")
        page = max(1, page)
        page_size = max(1, min(100, page_size))
        rows = conn.execute(
            f"SELECT * FROM parts {clause} ORDER BY {order} LIMIT ? OFFSET ?",
            [*params, page_size, (page - 1) * page_size],
        ).fetchall()
        items = [_summary(r) for r in rows]
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": max(1, (total + page_size - 1) // page_size),
            "attribution": JLC_ATTRIBUTION,
        }
    finally:
        conn.close()


def _with_meta_fields(p: dict[str, Any]) -> dict[str, Any]:
    """Slim local DBs omit repeated boilerplate strings per row; restore them on read."""
    p.setdefault("attribution", JLC_ATTRIBUTION)
    p.setdefault("license", EASYEDA_LICENSE_FALLBACK)
    return p


def get_part(code: str) -> dict[str, Any] | None:
    init_db()
    conn = _connect()
    try:
        row = conn.execute("SELECT payload FROM parts WHERE code = ?", (code.strip().upper(),)).fetchone()
        if not row:
            return None
        return _with_meta_fields(json.loads(row["payload"]))
    finally:
        conn.close()


def library_stats() -> dict[str, Any]:
    init_db()
    conn = _connect()
    try:
        total = conn.execute("SELECT COUNT(*) AS n FROM parts").fetchone()["n"]
        in_stock = conn.execute("SELECT COUNT(*) AS n FROM parts WHERE stock > 0").fetchone()["n"]
        base = conn.execute("SELECT COUNT(*) AS n FROM parts WHERE jlc_class='base'").fetchone()["n"]
        with_fp = conn.execute("SELECT COUNT(*) AS n FROM parts WHERE footprint_source='jlc_library'").fetchone()["n"]
        cats = [
            {"category": r["category"], "count": r["n"]}
            for r in conn.execute("SELECT category, COUNT(*) AS n FROM parts GROUP BY category ORDER BY n DESC, category ASC LIMIT 24").fetchall()
        ]
        last_sync = conn.execute("SELECT ts, kind, query, added, updated FROM sync_log ORDER BY id DESC LIMIT 1").fetchone()
        seed_count = conn.execute("SELECT value FROM meta WHERE key='seed_count'").fetchone()
        return {
            "total": total,
            "in_stock": in_stock,
            "base_library": base,
            "extended_library": total - base,
            "official_footprints": with_fp,
            "synthesized_footprints": total - with_fp,
            "categories": cats,
            "seed_count": int(seed_count["value"]) if seed_count else 0,
            "last_sync": dict(last_sync) if last_sync else None,
            "db_path": str(db_path()),
            "db_bytes": db_path().stat().st_size if db_path().exists() else 0,
            "attribution": JLC_ATTRIBUTION,
            "license_notice": EASYEDA_LICENSE_FALLBACK,
        }
    finally:
        conn.close()


def export_library(fmt: str = "json") -> tuple[str, str]:
    """Export the local mirror. Returns (content, media_type)."""
    init_db()
    conn = _connect()
    try:
        rows = conn.execute("SELECT payload FROM parts ORDER BY code ASC").fetchall()
        parts = [_with_meta_fields(json.loads(r["payload"])) for r in rows]
    finally:
        conn.close()
    if fmt == "csv":
        import csv
        import io

        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["lcsc_code", "mpn", "brand", "category", "package", "stock", "jlc_class", "price_cny", "footprint_source", "pad_count", "source_label", "attribution"])
        for p in parts:
            writer.writerow([
                p.get("code"), p.get("mpn"), p.get("brand"), p.get("category"), p.get("package"), p.get("stock"),
                p.get("jlc_class"), p.get("price"), p.get("footprint_source"), len((p.get("footprint") or {}).get("pads") or []),
                p.get("source_label"), p.get("attribution"),
            ])
        return buf.getvalue(), "text/csv; charset=utf-8"
    return json.dumps({"attribution": JLC_ATTRIBUTION, "count": len(parts), "parts": parts}, ensure_ascii=False, indent=1), "application/json"


# ---------------------------------------------------------------------------
# Remote sync into the local mirror
# ---------------------------------------------------------------------------


def sync_keyword(
    keyword: str,
    *,
    page: int = 1,
    page_size: int = 12,
    max_parts: int = 12,
    library_type: str | None = None,
    fetch_detail: bool = True,
    force_refresh: bool = False,
    detail_delay_s: float = 0.0,
    fetcher_search: Callable[..., dict[str, Any]] = search_jlc_remote,
    fetcher_detail: Callable[[str], dict[str, Any]] = fetch_easyeda_component,
    only_codes: list[str] | None = None,
) -> dict[str, Any]:
    """Search JLCPCB remotely and copy matching parts (with official footprint) locally.

    ``detail_delay_s`` throttles per-part EasyEDA detail calls so bulk sync stays
    polite to the official APIs; existing parts are skipped unless
    ``force_refresh`` is set (incremental sync).
    """
    init_db()
    started = time.time()
    search = fetcher_search(keyword, page=page, page_size=page_size, library_type=library_type)
    items = search.get("items") or []
    candidates = []
    for it in items:
        code = str(it.get("componentCode") or "").strip().upper()
        if not code.startswith("C"):
            continue
        brand = str(it.get("componentBrandEn") or "")
        if brand.strip().upper() == "JLCPCB ASSEMBLY":
            continue
        if only_codes is not None and code not in only_codes:
            continue
        candidates.append(it)
    if library_type == "base":
        candidates = [it for it in candidates if str(it.get("componentLibraryType") or "") == "base"]
    candidates.sort(key=lambda it: (-int(it.get("stockCount") or 0),))
    candidates = candidates[:max_parts]

    added = updated = failed = 0
    records: list[dict[str, Any]] = []
    details: list[dict[str, Any]] = []
    conn = _connect()
    try:
        for it in candidates:
            code = str(it.get("componentCode") or "").strip().upper()
            existing = conn.execute("SELECT source FROM parts WHERE code = ?", (code,)).fetchone()
            if existing and not force_refresh:
                details.append({"code": code, "mpn": str(it.get("componentModelEn") or ""), "status": "exists"})
                continue
            easyeda = None
            if fetch_detail:
                if detail_delay_s > 0:
                    time.sleep(detail_delay_s)
                try:
                    easyeda = fetcher_detail(code)
                except Exception as exc:  # noqa: BLE001 - keep JLC metadata even when EasyEDA fails
                    details.append({"code": code, "status": "detail_failed", "error": str(exc)[:160]})
                    failed_local = exc
                    easyeda = None
                else:
                    failed_local = None
            else:
                failed_local = None
            try:
                rec = build_part_record(it, easyeda, source="jlc_remote_sync")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                details.append({"code": code, "status": "normalize_failed", "error": str(exc)[:160]})
                continue
            records.append(rec)
            details.append({
                "code": code, "mpn": rec["mpn"], "package": rec["package"], "stock": rec["stock"],
                "price": rec["price"], "footprint_source": rec["footprint_source"], "pads": len((rec.get("footprint") or {}).get("pads") or []),
                "status": "detail_failed_fallback" if failed_local else ("updated" if existing else "added"),
            })
        if records:
            res = upsert_parts(records, conn=conn, kind="remote_sync", query=keyword)
            added, updated = res["added"], res["updated"]
        conn.commit()
    finally:
        conn.close()

    elapsed_ms = int((time.time() - started) * 1000)
    return {
        "keyword": keyword,
        "remote_total": search.get("total", 0),
        "scanned": len(items),
        "candidates": len(candidates),
        "added": added,
        "updated": updated,
        "failed": failed,
        "skipped": sum(1 for d in details if d["status"] == "exists"),
        "elapsed_ms": elapsed_ms,
        "items": details,
        "total_in_db": library_stats()["total"],
        "attribution": JLC_ATTRIBUTION,
    }


def recent_sync_log(limit: int = 10) -> list[dict[str, Any]]:
    init_db()
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM sync_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Bulk incremental sync (background jobs, rate limited)
# ---------------------------------------------------------------------------


def list_sync_presets() -> dict[str, Any]:
    return {
        "presets": [
            {
                "id": p["id"],
                "label": p["label"],
                "keywords": list(p["keywords"]),
                "keyword_count": len(p["keywords"]),
            }
            for p in SYNC_PRESETS
        ],
        "default_ids": list(DEFAULT_SYNC_PRESET_IDS),
        "total_keywords": sum(len(p["keywords"]) for p in SYNC_PRESETS),
        "attribution": JLC_ATTRIBUTION,
        "rate_limit_note": "仅调用 JLCPCB SMT 搜索 API 与 EasyEDA 官方库 API，按关键词分页增量拉取并限速，已存在的料号默认跳过。",
    }


def resolve_sync_keywords(
    preset_ids: list[str] | None = None,
    keywords: list[str] | None = None,
    *,
    all_presets: bool = False,
) -> tuple[list[str], list[str]]:
    """Resolve preset ids + custom keywords into a de-duplicated ordered list.

    Returns (keywords, unknown_preset_ids).
    """
    by_id = {p["id"]: p for p in SYNC_PRESETS}
    chosen: list[str] = []
    unknown: list[str] = []
    wanted = list(preset_ids or [])
    if all_presets and not wanted:
        wanted = list(DEFAULT_SYNC_PRESET_IDS)
    if not wanted and not keywords:
        wanted = list(DEFAULT_SYNC_PRESET_IDS)
    for pid in wanted:
        p = by_id.get(pid)
        if p is None:
            unknown.append(pid)
            continue
        chosen.extend(p["keywords"])
    seen: set[str] = set()
    out: list[str] = []
    for kw in [*chosen, *(keywords or [])]:
        s = str(kw or "").strip()
        if not s:
            continue
        key = s.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out, unknown


def sync_batch(
    keywords: list[str],
    *,
    pages: int = 1,
    page_size: int = 20,
    max_parts: int = 12,
    library_type: str | None = None,
    fetch_detail: bool = True,
    force_refresh: bool = False,
    delay_s: float = 0.0,
    detail_delay_s: float = 0.0,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    fetcher_search: Callable[..., dict[str, Any]] | None = None,
    fetcher_detail: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Incrementally sync many keywords/pages through ``sync_keyword``.

    Keeps running even when individual keywords fail and reports aggregate
    counters. Used synchronously by tests; the web server runs this inside a
    tracked background job via :func:`run_sync_job`.
    """
    started = time.time()
    pages = max(1, int(pages or 1))
    total_steps = max(1, len(keywords) * pages)
    agg = {"added": 0, "updated": 0, "failed": 0, "skipped": 0, "scanned": 0, "candidates": 0}
    items: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    done = 0
    cancelled = False
    for kw in keywords:
        for page in range(1, pages + 1):
            if cancel_check and cancel_check():
                cancelled = True
                break
            msg = ""
            try:
                extra: dict[str, Any] = {}
                if fetcher_search is not None:
                    extra["fetcher_search"] = fetcher_search
                if fetcher_detail is not None:
                    extra["fetcher_detail"] = fetcher_detail
                res = sync_keyword(
                    kw, page=page, page_size=page_size, max_parts=max_parts,
                    library_type=library_type, fetch_detail=fetch_detail, force_refresh=force_refresh,
                    detail_delay_s=detail_delay_s, **extra,
                )
                for k in ("added", "updated", "failed", "skipped", "scanned", "candidates"):
                    agg[k] += int(res.get(k) or 0)
                for it in res.get("items") or []:
                    items.append({
                        "code": it.get("code", ""), "mpn": it.get("mpn", ""), "package": it.get("package", ""),
                        "status": it.get("status", ""), "error": it.get("error", ""), "keyword": kw,
                    })
            except Exception as exc:  # noqa: BLE001 - one keyword failure must not abort the batch
                agg["failed"] += 1
                msg = f"{type(exc).__name__}: {exc}"[:200]
                errors.append({"keyword": kw, "page": str(page), "error": msg})
                items.append({"code": "", "mpn": "", "package": "", "status": "keyword_failed", "error": msg, "keyword": kw})
            done += 1
            if on_progress:
                on_progress({
                    "done_steps": done, "total_steps": total_steps, "current": kw, "page": page,
                    "added": agg["added"], "updated": agg["updated"], "failed": agg["failed"],
                    "skipped": agg["skipped"], "message": msg, "items": items[-800:],
                })
            if delay_s > 0:
                end = time.time() + delay_s
                while time.time() < end:
                    if cancel_check and cancel_check():
                        break
                    time.sleep(min(0.05, max(0.0, end - time.time())))
        if cancelled:
            break
    try:
        total_in_db = library_stats()["total"]
    except Exception:  # noqa: BLE001
        total_in_db = 0
    return {
        "keywords": len(keywords),
        "total_steps": total_steps,
        "done_steps": done,
        "cancelled": cancelled,
        **agg,
        "items": items[-800:],
        "errors": errors[:60],
        "total_in_db": total_in_db,
        "elapsed_ms": int((time.time() - started) * 1000),
        "attribution": JLC_ATTRIBUTION,
    }


# ---------------------------------------------------------------------------
# Full-catalog enumeration through the official search API
# ---------------------------------------------------------------------------

# The official SMT search endpoint exposes the whole catalog with an empty
# keyword, but only the first ~100k results of any single query. Enumeration
# therefore walks pages in order, persists a cursor and can be resumed later.
_ENUM_CURSOR_KEY = "enumeration_cursor"
_ENUM_STATS_KEY = "enumeration_stats"
_REMOTE_TOTAL_CACHE: tuple[float, int] = (0.0, 0)
CATALOG_API_WINDOW = 100_000


def _get_meta(key: str, default: str = "") -> str:
    init_db(load_seed=False)
    conn = _connect()
    try:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return str(row["value"]) if row else default
    finally:
        conn.close()


def _set_meta(key: str, value: str) -> None:
    conn = _connect()
    try:
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))
        conn.commit()
    finally:
        conn.close()


def catalog_status(*, fetcher_search: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    """Remote catalog size + local mirror coverage + resumable cursor."""
    global _REMOTE_TOTAL_CACHE
    remote_total = _REMOTE_TOTAL_CACHE[1]
    now = time.time()
    if now - _REMOTE_TOTAL_CACHE[0] > 600 or remote_total <= 0:
        fn = fetcher_search or search_jlc_remote
        try:
            remote_total = int(fn("", page=1, page_size=1).get("total") or 0)
            _REMOTE_TOTAL_CACHE = (now, remote_total)
        except Exception:  # noqa: BLE001 - offline UI must still work
            remote_total = _REMOTE_TOTAL_CACHE[1]
    try:
        cursor = json.loads(_get_meta(_ENUM_CURSOR_KEY, "{}"))
        stats = json.loads(_get_meta(_ENUM_STATS_KEY, "{}"))
    except Exception:  # noqa: BLE001
        cursor, stats = {}, {}
    stats = stats if isinstance(stats, dict) else {}
    try:
        local = library_stats()
    except Exception:  # noqa: BLE001
        local = {"total": 0}
    total_local = int(local.get("total") or 0)
    return {
        "remote_total": remote_total,
        "local_total": total_local,
        "official_footprints": int(local.get("official_footprints") or 0),
        "coverage": round(min(1.0, total_local / remote_total), 6) if remote_total else 0.0,
        "api_window": CATALOG_API_WINDOW,
        "cursor": cursor if isinstance(cursor, dict) else {},
        "last_enumeration": stats,
        "note": (
            "仅通过嘉立创官方公开接口按页拉取并限速，单组查询最多约前 10 万条；"
            "全目录约数百万料号需按断点多次运行。不做整站爬取。"
        ),
        "attribution": JLC_ATTRIBUTION,
    }


def enumerate_catalog(
    *,
    pages: int = 20,
    page_size: int = 100,
    keywords: list[str] | None = None,
    fetch_detail: bool = False,
    detail_budget: int = 0,
    delay_s: float = 0.45,
    detail_delay_s: float = 0.3,
    force_refresh: bool = False,
    reset_cursor: bool = False,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    fetcher_search: Callable[..., dict[str, Any]] | None = None,
    fetcher_detail: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Walk the official SMT catalog page-by-page into the local mirror.

    Rate limited, resumable (cursor stored in SQLite), cancellable at page
    boundaries. Existing codes are skipped so repeated runs only add new parts.
    EasyEDA detail fetching is opt-in and budgeted because it is rate limited.
    """
    init_db(load_seed=False)
    started = time.time()
    search_fn = fetcher_search or search_jlc_remote
    detail_fn = fetcher_detail or fetch_easyeda_component
    kws = list(keywords or [""])
    if not kws:
        kws = [""]
    pages = max(1, min(1000, int(pages or 1)))
    page_size = max(1, min(100, int(page_size or 100)))
    detail_budget = max(0, int(detail_budget or 0))
    if reset_cursor:
        _set_meta(_ENUM_CURSOR_KEY, json.dumps({
            "keyword_index": 0, "page": 1, "offset": 0, "page_size": page_size,
        }))
    try:
        cursor = json.loads(_get_meta(_ENUM_CURSOR_KEY, "{}"))
    except Exception:  # noqa: BLE001
        cursor = {}
    ki = max(0, min(len(kws) - 1, int(cursor.get("keyword_index") or 0)))
    # Store an absolute offset: a page number alone is ambiguous when the user
    # changes 每页条数 between runs (page 111 @100 items != page 111 @20 items).
    if cursor.get("offset") is not None:
        offset = max(0, int(cursor.get("offset") or 0))
    elif cursor.get("page_size"):
        offset = (max(1, int(cursor.get("page") or 1)) - 1) * max(1, int(cursor["page_size"]))
    else:
        offset = (max(1, int(cursor.get("page") or 1)) - 1) * 100
    next_page = offset // page_size + 1

    agg = {"added": 0, "updated": 0, "failed": 0, "skipped": 0, "scanned": 0, "candidates": 0}
    items: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    done = 0
    cancelled = False
    remote_total = 0
    details_used = 0
    conn = _connect()
    try:
        while done < pages:
            if cancel_check and cancel_check():
                cancelled = True
                break
            kw = kws[ki]
            page = next_page
            msg = ""
            try:
                res = search_fn(kw, page=page, page_size=page_size)
                remote_total = int(res.get("total") or remote_total or 0)
                entries = [it for it in (res.get("items") or []) if isinstance(it, dict)]
                if not entries:
                    # this keyword/page is exhausted -> advance to the next keyword
                    ki += 1
                    next_page = 1
                    if ki >= len(kws):
                        msg = "已到达当前查询范围的最后一页（官方接口单组查询上限约 10 万条）"
                        done += 1
                        if on_progress:
                            on_progress({
                                "done_steps": done, "total_steps": pages, "current": kw, "page": page,
                                **agg, "message": msg, "items": items[-800:],
                            })
                        break
                    continue  # do not count an empty page as a fetched page
                agg["scanned"] += len(entries)
                page_records: list[dict[str, Any]] = []
                page_details: list[dict[str, Any]] = []
                for it in entries:
                    code = str(it.get("componentCode") or "").strip().upper()
                    if not code.startswith("C"):
                        continue
                    if str(it.get("componentBrandEn") or "").strip().upper() == "JLCPCB ASSEMBLY":
                        continue
                    agg["candidates"] += 1
                    existing = conn.execute("SELECT 1 FROM parts WHERE code=?", (code,)).fetchone()
                    if existing and not force_refresh:
                        agg["skipped"] += 1
                        continue
                    easyeda = None
                    if fetch_detail and details_used < detail_budget:
                        if detail_delay_s > 0:
                            time.sleep(detail_delay_s)
                        details_used += 1
                        try:
                            easyeda = detail_fn(code)
                        except Exception as exc:  # noqa: BLE001 - keep JLC metadata
                            page_details.append({"code": code, "status": "detail_failed", "error": str(exc)[:120]})
                    try:
                        rec = build_part_record(it, easyeda, source="jlc_enumeration")
                    except Exception as exc:  # noqa: BLE001
                        agg["failed"] += 1
                        page_details.append({"code": code, "status": "normalize_failed", "error": str(exc)[:120]})
                        continue
                    page_records.append(rec)
                    page_details.append({
                        "code": code, "mpn": rec["mpn"], "package": rec["package"],
                        "status": "added" if not existing else "updated",
                        "footprint_source": rec["footprint_source"], "keyword": kw,
                    })
                if page_records:
                    upsert = upsert_parts(page_records, conn=conn, kind="catalog_enum", query=kw or "<all>")
                    agg["added"] += upsert["added"]
                    agg["updated"] += upsert["updated"]
                    conn.commit()
                items.extend(page_details)
            except Exception as exc:  # noqa: BLE001 - one page failure must not abort the whole run
                agg["failed"] += 1
                msg = f"{type(exc).__name__}: {exc}"[:200]
                errors.append({"keyword": kw, "page": str(page), "error": msg})
                items.append({"code": "", "status": "page_failed", "error": msg, "keyword": kw})
            done += 1
            next_page = page + 1
            offset = page * page_size
            _set_meta(_ENUM_CURSOR_KEY, json.dumps({
                "keyword_index": ki, "page": next_page, "offset": offset, "page_size": page_size,
            }))
            _set_meta(_ENUM_STATS_KEY, json.dumps({
                "done_steps": done, "pages": pages, "added": agg["added"], "updated": agg["updated"],
                "skipped": agg["skipped"], "failed": agg["failed"], "remote_total": remote_total,
                "finished_at": now_iso(),
            }, ensure_ascii=False))
            if on_progress:
                on_progress({
                    "done_steps": done, "total_steps": pages, "current": kw or "<全部目录>",
                    "page": page, **agg,
                    "message": msg or f"已拉取第 {page} 页 · 新增 +{agg['added']} · 跳过 {agg['skipped']}",
                    "items": items[-800:],
                })
            if delay_s > 0:
                end = time.time() + delay_s
                while time.time() < end:
                    if cancel_check and cancel_check():
                        break
                    time.sleep(min(0.05, max(0.0, end - time.time())))
    finally:
        conn.close()
    try:
        total_in_db = library_stats()["total"]
    except Exception:  # noqa: BLE001
        total_in_db = 0
    return {
        "pages": pages, "page_size": page_size, "done_steps": done, "cancelled": cancelled,
        **agg, "items": items[-800:], "errors": errors[:60], "total_in_db": total_in_db,
        "remote_total": remote_total,
        "next_cursor": {"keyword_index": ki, "page": next_page, "offset": offset, "page_size": page_size},
        "elapsed_ms": int((time.time() - started) * 1000),
        "attribution": JLC_ATTRIBUTION,
    }


_CANCEL_EVENTS: dict[str, threading.Event] = {}


def _job_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["params"] = json.loads(d.pop("params", "") or "{}")
    d["keywords"] = json.loads(d.pop("keywords", "") or "[]")
    d["items"] = json.loads(d.pop("items", "") or "[]")
    total = int(d.get("total_steps") or 0)
    done = int(d.get("done_steps") or 0)
    d["progress"] = round(min(1.0, done / total), 4) if total else 0.0
    d["cancel_requested"] = bool(d.get("cancel_requested"))
    return d


def create_job(kind: str, keywords: list[str], params: dict[str, Any]) -> dict[str, Any]:
    init_db(load_seed=False)
    job_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO sync_jobs(id, kind, status, params, keywords, total_steps, items, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                job_id, kind, "queued", json.dumps(params, ensure_ascii=False),
                json.dumps(keywords, ensure_ascii=False), len(keywords) * max(1, int(params.get("pages") or 1)),
                "[]", now_iso(),
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return get_job(job_id)  # type: ignore[return-value]


def get_job(job_id: str) -> dict[str, Any] | None:
    init_db(load_seed=False)
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM sync_jobs WHERE id = ?", (job_id,)).fetchone()
        return _job_to_dict(row) if row else None
    finally:
        conn.close()


def list_jobs(limit: int = 8) -> list[dict[str, Any]]:
    init_db(load_seed=False)
    conn = _connect()
    try:
        rows = conn.execute("SELECT * FROM sync_jobs ORDER BY created_at DESC, id DESC LIMIT ?", (max(1, min(50, limit)),)).fetchall()
        return [_job_to_dict(r) for r in rows]
    finally:
        conn.close()


def _update_job(job_id: str, **fields: Any) -> dict[str, Any]:
    if not fields:
        return get_job(job_id)  # type: ignore[return-value]
    cols: list[str] = []
    vals: list[Any] = []
    for k, v in fields.items():
        if k in ("items", "keywords", "params") and not isinstance(v, str):
            v = json.dumps(v, ensure_ascii=False)
        if k == "cancel_requested":
            v = 1 if v else 0
        cols.append(f"{k} = ?")
        vals.append(v)
    conn = _connect()
    try:
        conn.execute(f"UPDATE sync_jobs SET {', '.join(cols)} WHERE id = ?", [*vals, job_id])
        conn.commit()
    finally:
        conn.close()
    return get_job(job_id)  # type: ignore[return-value]


def request_cancel_job(job_id: str) -> dict[str, Any] | None:
    job = get_job(job_id)
    if not job:
        return None
    ev = _CANCEL_EVENTS.get(job_id)
    if ev is not None:
        ev.set()
    if job["status"] in ("queued", "running"):
        _update_job(job_id, cancel_requested=True, message="已请求取消，等待当前关键词完成…")
    return get_job(job_id)


def run_sync_job(job_id: str) -> dict[str, Any]:
    """Execute a stored bulk sync job (called from a background thread)."""
    job = get_job(job_id)
    if not job:
        raise KeyError(job_id)
    cancel = _CANCEL_EVENTS.setdefault(job_id, threading.Event())
    params = job.get("params") or {}
    keywords = job.get("keywords") or []
    pages = max(1, int(params.get("pages") or 1))
    total_steps = max(1, len(keywords) * pages)
    _update_job(job_id, status="running", total_steps=total_steps, done_steps=0, started_at=now_iso(), message="")
    agg = {"added": 0, "updated": 0, "failed": 0, "skipped": 0}
    items: list[dict[str, Any]] = []
    done = 0

    def on_progress(p: dict[str, Any]) -> None:
        if cancel.is_set():
            _update_job(
                job_id, done_steps=p["done_steps"], current=p["current"],
                added=p["added"], updated=p["updated"], failed=p["failed"], skipped=p["skipped"],
                items=p["items"], message="已取消（在关键词边界停止）",
            )
            return
        _update_job(
            job_id, done_steps=p["done_steps"], current=p["current"],
            added=p["added"], updated=p["updated"], failed=p["failed"], skipped=p["skipped"],
            items=p["items"], message=p.get("message") or "",
        )

    try:
        if job.get("kind") == "enumerate":
            res = enumerate_catalog(
                pages=pages,
                page_size=int(params.get("page_size") or 100),
                keywords=keywords or [""],
                fetch_detail=bool(params.get("fetch_detail", False)),
                detail_budget=int(params.get("detail_budget") or 0),
                delay_s=float(params.get("delay_s", 0.45)),
                detail_delay_s=float(params.get("detail_delay_s") or 0.3),
                force_refresh=bool(params.get("force_refresh", False)),
                reset_cursor=bool(params.get("reset_cursor", False)),
                on_progress=on_progress,
                cancel_check=cancel.is_set,
            )
            done = res["done_steps"]
            items = res["items"]
            status = "cancelled" if (res.get("cancelled") or cancel.is_set()) else "done"
            msg = (
                "已取消（在当前页停止，进度已保存）" if status == "cancelled"
                else f"已枚举 {done}/{pages} 页 · 新增 +{res['added']} · 跳过 {res['skipped']} · 本地库 {res['total_in_db']}"
            )
            return _update_job(
                job_id, status=status, done_steps=done, current="", added=res["added"],
                updated=res["updated"], failed=res["failed"], skipped=res["skipped"],
                total_in_db=res["total_in_db"], items=items, message=msg, finished_at=now_iso(),
            )
        res = sync_batch(
            keywords,
            pages=pages,
            page_size=int(params.get("page_size") or 20),
            max_parts=int(params.get("max_parts") or 12),
            library_type=params.get("library_type") or None,
            fetch_detail=bool(params.get("fetch_detail", True)),
            force_refresh=bool(params.get("force_refresh", False)),
            delay_s=float(params.get("delay_s") or 0.0),
            detail_delay_s=float(params.get("detail_delay_s") or 0.0),
            on_progress=on_progress,
            cancel_check=cancel.is_set,
        )
        done = res["done_steps"]
        items = res["items"]
        status = "cancelled" if (res.get("cancelled") or cancel.is_set()) else "done"
        msg = "已取消（在关键词边界停止）" if status == "cancelled" else (f"完成 {done}/{total_steps} 个关键词页" if not res["errors"] else f"完成 {done}/{total_steps} 步，{len(res['errors'])} 个关键词失败")
        return _update_job(
            job_id, status=status, done_steps=done, current="", added=res["added"], updated=res["updated"],
            failed=res["failed"], skipped=res["skipped"], total_in_db=res["total_in_db"], items=items,
            message=msg, finished_at=now_iso(),
        )
    except Exception as exc:  # noqa: BLE001
        return _update_job(
            job_id, status="error", done_steps=done, finished_at=now_iso(),
            message=f"{type(exc).__name__}: {exc}"[:300],
        )
    finally:
        _CANCEL_EVENTS.pop(job_id, None)


# ---------------------------------------------------------------------------
# Library-level pin map editing (pin name <-> pad number mapping of a part)
# ---------------------------------------------------------------------------


def update_part_pins(code: str, pins: list[dict[str, Any]] | None = None, *, reset: bool = False) -> dict[str, Any]:
    """Edit the symbol pin table (number + name) of a stored part.

    The original official pin table is preserved under ``symbol.original_pins``
    so ``reset=True`` restores it. Pad numbers must exist in the footprint.
    """
    init_db(load_seed=False)
    code = (code or "").strip().upper()
    conn = _connect()
    try:
        row = conn.execute("SELECT payload FROM parts WHERE code = ?", (code,)).fetchone()
        if not row:
            raise KeyError(code)
        payload = json.loads(row["payload"])
        symbol = payload.get("symbol") or {"svg": "", "pins": []}
        if reset:
            original = symbol.get("original_pins")
            if original is not None:
                symbol["pins"] = copy.deepcopy(original)
            symbol["edited"] = False
            symbol["original_pins"] = copy.deepcopy(symbol.get("pins") or [])
        else:
            if symbol.get("original_pins") is None:
                symbol["original_pins"] = copy.deepcopy(symbol.get("pins") or [])
            pad_nums = {str(p["num"]) for p in (payload.get("footprint") or {}).get("pads") or []}
            clean: list[dict[str, str]] = []
            seen: set[str] = set()
            for item in pins or []:
                number = str(item.get("number") or item.get("num") or "").strip()
                name = str(item.get("name") or "").strip()
                if not number or not name:
                    raise ValueError("每个引脚都必须同时提供编号（number）和名称（name）")
                if not re.match(r"^[A-Za-z0-9_.+\-]{1,16}$", number):
                    raise ValueError(f"引脚编号非法：{number}")
                if number in seen:
                    raise ValueError(f"引脚编号重复：{number}")
                if pad_nums and number not in pad_nums:
                    raise ValueError(f"封装中不存在编号为 {number} 的焊盘")
                seen.add(number)
                clean.append({"number": number, "name": name[:48]})
            if not clean:
                raise ValueError("引脚列表不能为空")
            symbol["pins"] = clean
            symbol["edited"] = True
        symbol.pop("pin_override_note", None)
        payload["symbol"] = symbol
        payload["pins_edited_at"] = None if reset else now_iso()
        conn.execute(
            "UPDATE parts SET payload = ?, updated_at = ? WHERE code = ?",
            (json.dumps(payload, ensure_ascii=False), now_iso(), code),
        )
        conn.commit()
        return payload
    finally:
        conn.close()
