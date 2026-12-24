"""Three generated example projects.

Examples are *generated output*: the build function runs the public PCB flow
end-to-end through the CLI and stores the resulting project + artifacts under
``data/workbench/examples``.  The agent runtime never imports this module, so
there are no project templates inside the agent.
"""

from __future__ import annotations

import time
from typing import Any

from . import store

# Prompts used to generate the three examples.  They live here (example
# generator), not in the agent, reasoner, or tool schemas.
EXAMPLE_PROMPTS: list[dict[str, str]] = [
    {
        "id": "ex_env_sensor_node",
        "title": "温湿度采集节点（STM32F103 + AHT20）",
        "prompt": "50x35mm 两层蓝色板，STM32F103 + AHT20 温湿度传感器 + 2 颗 LED，USB-C 供电，SWD 调试口，1 组排针，快速布线",
        "tags": ["sensor", "2-layer", "stm32"],
    },
    {
        "id": "ex_atmega328_minimal",
        "title": "ATmega328P 最小系统板",
        "prompt": "ATmega328P 最小系统板，双层绿色板，60x45mm，带 3 颗 LED、晶振、2 个按键、1 组排针，USB-C 供电，EEPROM 存储",
        "tags": ["mcu", "minimal-system", "2-layer"],
    },
    {
        "id": "ex_ws2812_controller",
        "title": "WS2812 灯效控制板（4 层沉金）",
        "prompt": "WS2812 灯效控制板，4 层紫色板，70x50mm，STM32F103，6 颗 WS2812 灯珠，蜂鸣器，2 个按键，2 组排针，沉金",
        "tags": ["led", "4-layer", "stm32"],
    },
]


def list_examples() -> list[dict[str, Any]]:
    return store.list_examples()


def get_example(eid: str) -> dict[str, Any] | None:
    return store.get_example(eid)


def _build_one(item: dict[str, str], strategy: str = "balanced") -> dict[str, Any]:
    from . import flow as flow_mod

    flow = flow_mod.create_flow(item["prompt"], strategy=strategy, chamfer=True)
    flow = flow_mod.run_flow_all(flow["id"])
    if flow.get("status") != "done":
        bad = [s for s in flow["steps"] if s["status"] != "done"]
        raise RuntimeError(f"example {item['id']} failed at step {bad[0]['id'] if bad else '?'}: {bad[0].get('error') if bad else ''}")
    by_id = {s["id"]: s for s in flow["steps"]}
    proj = store.get_project(flow.get("project_id") or "") or {}
    summary = proj.get("summary") or {}
    design = proj.get("design") or {}
    files_dir = store._sub("projects") / (proj.get("id") or "") / "files"
    artifacts: list[dict[str, Any]] = []
    for f in proj.get("artifacts") or []:
        name = f.get("name", "")
        path = files_dir / name
        entry: dict[str, Any] = {"name": name, "bytes": f.get("bytes", 0)}
        if name.endswith(".csv") or name == "manifest.json":
            try:
                entry["preview"] = path.read_text(encoding="utf-8", errors="replace")[:6000]
            except Exception:  # noqa: BLE001
                entry["preview"] = ""
        artifacts.append(entry)
    example: dict[str, Any] = {
        "id": item["id"],
        "title": item["title"],
        "prompt": item["prompt"],
        "tags": item.get("tags") or [],
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime()),
        "created_via": "cli: wb examples build",
        "project_id": proj.get("id"),
        "summary": summary,
        "spec": {k: (proj.get("spec") or {}).get(k) for k in ("title", "mcu", "layers", "width_mm", "height_mm", "solder_mask_color", "surface_finish", "route_strategy")},
        "steps": [{"id": s["id"], "title": s["title"], "status": s["status"], "ms": s["ms"]} for s in flow["steps"]],
        "components": [
            {"ref": c.get("ref"), "name": c.get("name") or c.get("value") or "", "value": c.get("value") or "", "package": c.get("package") or ""}
            for c in design.get("components") or []
        ],
        "bom_rows": ((by_id.get("bom") or {}).get("result") or {}).get("rows") or [],
        "bom": design.get("bom") or {},
        "route": by_id.get("route", {}).get("result") or {},
        "drc": by_id.get("drc", {}).get("result") or {},
        "research": by_id.get("research", {}).get("result") or {},
        "artifacts": artifacts,
    }
    return store.save_example(example)


def build_examples(force: bool = False, strategy: str = "balanced", progress: Any = None) -> dict[str, Any]:
    built: list[str] = []
    skipped: list[str] = []
    errors: list[dict[str, str]] = []
    for item in EXAMPLE_PROMPTS:
        if not force and store.get_example(item["id"]) is not None:
            skipped.append(item["id"])
            continue
        if progress:
            progress(f"building example {item['id']} ...")
        try:
            _build_one(item, strategy=strategy)
            built.append(item["id"])
        except Exception as exc:  # noqa: BLE001
            errors.append({"id": item["id"], "error": f"{type(exc).__name__}: {exc}"})
    return {"built": built, "skipped": skipped, "errors": errors, "total": len(list_examples())}
