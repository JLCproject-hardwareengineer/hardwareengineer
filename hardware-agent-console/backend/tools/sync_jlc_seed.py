"""Copy a curated set of real 嘉立创 (JLC / LCSC / EasyEDA) parts into the local library.

Usage:
    python tools/sync_jlc_seed.py            # full seed (~40 parts)
    python tools/sync_jlc_seed.py --only mcu_stm32 cap_100n

Writes backend/app/studio/seed_parts.json and role_parts.json.  Official
component data comes from the 嘉立创EDA/EasyEDA official library; catalog
metadata (stock, price, JLCPCB class) comes from the JLCPCB SMT component API.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.studio import jlc_library  # noqa: E402

SEED_QUERIES: list[dict[str, object]] = [
    {"role": "mcu_stm32", "keyword": "STM32F103C8T6", "code": "C8734"},
    {"role": "mcu_atmega", "keyword": "ATMEGA328P-AU", "code": "C14877"},
    {"role": "mcu_esp32c3", "keyword": "ESP32-C3-MINI-1", "match": r"^ESP32-C3-MINI-1"},
    {"role": "mcu_rp2040", "keyword": "RP2040", "code": "C2040"},
    {"role": "ldo_ams1117", "keyword": "AMS1117-3.3", "code": "C6186"},
    {"role": "usb_c_16p", "keyword": "C165948", "code": "C165948"},
    {"role": "usb_uart_ch340c", "keyword": "CH340C", "code": "C84681"},
    {"role": "usb_uart_cp2102", "keyword": "CP2102N-A02-GQFN28R", "code": "C964632"},
    {"role": "res_10k", "keyword": "0603WAF1002T5E", "code": "C25804"},
    {"role": "res_1k", "keyword": "0603WAF1001T5E", "code": "C21190"},
    {"role": "res_330r", "keyword": "0603WAF3300T5E", "code": "C23138"},
    {"role": "res_4k7", "keyword": "0603WAF4701T5E", "code": "C23162"},
    {"role": "res_5k1", "keyword": "0603WAF5101T5E", "code": "C23186"},
    {"role": "res_100k", "keyword": "0603WAF1003T5E", "code": "C25803"},
    {"role": "res_1m", "keyword": "0603WAF1004T5E", "code": "C22935"},
    {"role": "res_2k2", "keyword": "0603WAF2201T5E", "code": "C4190"},
    {"role": "res_0r", "keyword": "0603WAF0000T5E", "code": "C21189"},
    {"role": "cap_100n", "keyword": "CL10B104KB8NNNC", "code": "C1591"},
    {"role": "cap_1u", "keyword": "CL10B105KA8NNNC", "code": "C29936"},
    {"role": "cap_10u_0603", "keyword": "CL10A106KP8NNNC", "code": "C19702"},
    {"role": "cap_22p", "keyword": "CL10C220JB8NNNC", "code": "C1653"},
    {"role": "cap_10u_0805", "keyword": "CL21A106KAYNNNE", "code": "C15850"},
    {"role": "cap_4u7", "keyword": "CL10A475KP8NNNC", "code": "C1705"},
    {"role": "led_red", "keyword": "KT-0603R", "code": "C2286"},
    {"role": "led_green", "keyword": "KT-0603G", "code": "C12624"},
    {"role": "led_blue", "keyword": "KT-0603B", "code": "C2288"},
    {"role": "led_rgb_ws2812", "keyword": "XL-5050RGBC-2812B", "code": "C2843785"},
    {"role": "button_tact", "keyword": "TS-1187A-B-A-B", "code": "C318884"},
    {"role": "crystal_8m", "keyword": "8MHz crystal 3225 SMD3225-4P", "match": r"(8\.?0*M|8MHZ)"},
    {"role": "crystal_16m", "keyword": "X322516MLB4SI", "code": "C13738"},
    {"role": "header_1x6", "keyword": "2.54mm 1x6P header Plugin", "match": r"1x6|1X6|1\*6"},
    {"role": "header_1x8", "keyword": "2.54mm 1x8P header Plugin", "match": r"1x8|1X8|1\*8"},
    {"role": "header_2x5", "keyword": "2.54mm 2x5P header Plugin", "match": r"2x5|2X5|2\*5"},
    {"role": "diode_ss34", "keyword": "SS34", "code": "C8678"},
    {"role": "diode_1n4148w", "keyword": "1N4148W", "code": "C81598"},
    {"role": "fet_2n7002", "keyword": "2N7002", "code": "C8545"},
    {"role": "sensor_aht20", "keyword": "AHT20", "code": "C2757850"},
    {"role": "sensor_bh1750", "keyword": "BH1750FVI-TR", "code": "C78960"},
    {"role": "flash_w25q64", "keyword": "W25Q64JVSSIQ", "code": "C179171"},
    {"role": "eeprom_at24c02", "keyword": "AT24C02C-SSHM-T", "code": "C6203"},
    {"role": "buzzer_smd", "keyword": "MLT-8530", "code": "C94599"},
]


def pick_item(items: list[dict], spec: dict[str, object]) -> dict | None:
    code = spec.get("code")
    match = spec.get("match")
    good = []
    for it in items:
        c = str(it.get("componentCode") or "").upper()
        brand = str(it.get("componentBrandEn") or "").strip().upper()
        if not c.startswith("C") or brand == "JLCPCB ASSEMBLY":
            continue
        good.append(it)
    if code:
        for it in good:
            if str(it.get("componentCode") or "").upper() == str(code).upper():
                return it
    if match:
        rx = re.compile(str(match), re.I)
        in_stock = [it for it in good if int(it.get("stockCount") or 0) > 0]
        for it in in_stock + good:
            hay = " ".join(str(it.get(k) or "") for k in ("componentModelEn", "componentSpecificationEn", "componentBrandEn", "urlSuffix"))
            if rx.search(hay):
                return it
    in_stock = [it for it in good if int(it.get("stockCount") or 0) > 0]
    pool = in_stock or good
    pool.sort(key=lambda it: -int(it.get("stockCount") or 0))
    return pool[0] if pool else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", default=None)
    parser.add_argument("--refetch", action="store_true", help="refetch selected roles from remote")
    args = parser.parse_args()

    from app.studio import footprints as fpmod

    seed_path = Path(__file__).resolve().parents[1] / "app" / "studio" / "seed_parts.json"
    roles_path = Path(__file__).resolve().parents[1] / "app" / "studio" / "role_parts.json"
    existing: dict[str, dict] = {}
    roles: dict[str, str] = {}
    if seed_path.is_file():
        for rec in json.loads(seed_path.read_text(encoding="utf-8")):
            existing[rec["code"]] = rec
    if roles_path.is_file():
        roles = json.loads(roles_path.read_text(encoding="utf-8"))

    selected = [q for q in SEED_QUERIES if not args.only or q["role"] in args.only]
    failures: list[str] = []
    for spec in selected:
        role = str(spec["role"])
        keyword = str(spec["keyword"])
        prior_code = roles.get(role)
        prior = existing.get(prior_code) if prior_code else None
        if prior and prior.get("footprint_source") == "jlc_library" and not args.refetch:
            print(f"[CACHED] {role:18s} {prior_code:9s} official footprint cached (pads={len((prior.get('footprint') or {}).get('pads') or [])})")
            continue
        try:
            search = jlc_library.search_jlc_remote(keyword, page=1, page_size=12)
            item = pick_item(search["items"], spec)
            if item is None:
                print(f"[MISS] {role:18s} keyword={keyword!r}: no usable search result")
                failures.append(role)
                continue
            code = str(item["componentCode"]).strip().upper()
            easyeda = None
            err = None
            # Reuse cached official record for this code when available.
            cached = existing.get(code)
            if cached and cached.get("footprint_source") == "jlc_library" and not args.refetch:
                rec = cached
                status = "cached-official"
            else:
                for attempt in range(2):
                    try:
                        easyeda = jlc_library.fetch_easyeda_component(code)
                        break
                    except Exception as exc:  # noqa: BLE001
                        err = exc
                        time.sleep(1.0 + attempt * 2.0)
                rec = jlc_library.build_part_record(item, easyeda, source="jlc_library_seed")
                if rec.get("footprint_source") == "synthesized":
                    fallback = fpmod.role_fallback_footprint(role, rec.get("package") or "", rec.get("category") or "")
                    if fallback:
                        rec["footprint"] = fallback
                        rec["footprint_name"] = fallback["name"]
                        rec["footprint_source"] = "synthesized"
                        rec["model_3d"] = fallback.get("model_3d") or rec.get("model_3d") or {"uuid": None, "name": fallback["name"]}
                status = "official" if easyeda else f"synth({str(err)[:50]})"
            existing[code] = rec
            roles[role] = code
            fp = rec.get("footprint") or {}
            print(
                f"[OK] {role:18s} {code:9s} {rec['mpn'][:26]:26s} {rec['package'][:22]:22s} "
                f"pads={len(fp.get('pads') or []):3d} fp={rec['footprint_source']:10s} stock={rec['stock']:>9d} "
                f"type={(fp.get('body') or {}).get('type')} {status}"
            )
            time.sleep(0.35)
        except Exception as exc:  # noqa: BLE001
            failures.append(role)
            print(f"[FAIL] {role}: {exc}")
            time.sleep(0.6)

    role_order = [str(q["role"]) for q in SEED_QUERIES]
    ordered_codes: list[str] = []
    for r in role_order:
        c = roles.get(r)
        if c and c in existing and c not in ordered_codes:
            ordered_codes.append(c)
    for c in sorted(existing):
        if c not in ordered_codes:
            ordered_codes.append(c)
    records = [existing[c] for c in ordered_codes]
    seed_path.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    roles_path.write_text(json.dumps(roles, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nSaved {len(records)} parts -> {seed_path} ({seed_path.stat().st_size // 1024} KB)")
    if failures:
        print("Failures:", failures)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
