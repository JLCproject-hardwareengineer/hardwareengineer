"""嘉立创 ecosystem capability registry.

It reports what is actually wired, what needs the user's account/API permission, and what is deliberately not claimed.
The registry is used by the CLI, the MCP gateway and the agent prompts; it must never turn an unavailable API into a
fake success.
"""

from __future__ import annotations

import os
from typing import Any

from .jlc import find_binary

CAPABILITIES: list[dict[str, Any]] = [
    {"id": "jlc_eda", "name": "嘉立创 EDA / EasyEDA Pro", "kind": "eda",
     "status": "available" if find_binary() else "not_installed",
     "env": [], "note": "native DOM via lceda-pro CLI/API/MCP"},
    {"id": "lcsc_library", "name": "立创商城元件库 / LCSC library", "kind": "library",
     "status": "available" if find_binary() else "not_installed",
     "env": [], "note": "LIB_Device search/place; real LCSC ids"},
    {"id": "lcsc_supply", "name": "立创商城实时库存/价格/交期/替代料", "kind": "supply",
     "status": "requires_credentials", "env": ["LCSC_API_KEY", "LCSC_API_SECRET"],
     "note": "no public key configured; never invent stock/price"},
    {"id": "jlc_open_upload", "name": "嘉立创开源平台上传", "kind": "release",
     "status": "manual_approval", "env": ["JLC_OPEN_SOURCE_TOKEN"],
     "note": "builds package and opens OSHWHub; no documented upload API"},
    {"id": "jlc_order", "name": "PCB/SMT 下单", "kind": "order",
     "status": "manual_approval", "env": ["JLC_ORDER_TOKEN"],
     "note": "component order URL can be generated; payment/order needs human approval"},
    {"id": "pcb_dfm", "name": "PCB DRC/DFM", "kind": "manufacture",
     "status": "available" if find_binary() else "not_installed",
     "env": [], "note": "native PCB DRC and Gerber/PnP/STEP/OBJ export"},
    {"id": "smt", "name": "SMT / 钢网 / 拼板", "kind": "manufacture",
     "status": "requires_credentials", "env": ["JLC_SMT_TOKEN"], "note": "not wired to a public API"},
    {"id": "mechanical_cad", "name": "参数化 CAD / 装配 / 公差 / 干涉", "kind": "mechanical",
     "status": "requires_external_mcp", "env": ["HW_CAD_MCP_COMMAND"],
     "note": "connect a CAD MCP through mcp-bridge; no built-in CAD kernel"},
    {"id": "cam_slicer", "name": "CAM / 切片 / 打印方向", "kind": "manufacture",
     "status": "requires_external_mcp", "env": ["HW_CAM_MCP_COMMAND"],
     "note": "connect a CAM/slicer MCP through mcp-bridge"},
    {"id": "mechanical_verify", "name": "机械可制造性双轨验证", "kind": "verify",
     "status": "requires_external_mcp", "env": ["HW_MECH_MCP_COMMAND"],
     "note": "only available when a mechanical verifier MCP is connected"},
    {"id": "open_platform_auth", "name": "开放平台 OAuth/权限清单", "kind": "auth",
     "status": "requires_credentials", "env": ["JLC_CLIENT_ID", "JLC_CLIENT_SECRET"],
     "note": "scope list: project read/write, library read, order, upload"},
]


def status(env: dict[str, str] | None = None) -> dict[str, Any]:
    source = os.environ if env is None else env
    rows = []
    for item in CAPABILITIES:
        row = dict(item)
        configured = all(bool(source.get(key)) for key in item.get("env") or []) if item.get("env") else True
        if item["status"] in ("requires_credentials", "manual_approval") and configured:
            row["status"] = "credentials_present"
        if item["status"] == "requires_external_mcp" and configured:
            row["status"] = "external_mcp_configured"
        rows.append(row)
    return {"ok": True, "schema": "hardwareengineer.ecosystem/v1", "capabilities": rows,
            "counts": {state: sum(1 for row in rows if row["status"] == state)
                       for state in {row["status"] for row in rows}}}


def permission_checklist() -> dict[str, Any]:
    return {
        "schema": "hardwareengineer.permissions/v1",
        "human_approval_required": [
            "public open-source upload", "PCB/SMT order and payment", "irreversible tooling/mold/stencil cost",
            "safety-critical/regulatory decisions", "supplier substitution with form-fit-function change",
        ],
        "jlc_platform_scopes": ["project:read", "project:write", "library:read", "manufacture:read",
                                "manufacture:write", "order:quote", "order:submit", "open-source:publish"],
        "required_env": sorted({key for item in CAPABILITIES for key in item.get("env") or []}),
        "evidence_required": ["account/team id", "project uuid", "DRC/DFM result", "Gerber hash",
                              "BOM freeze version", "operator approval token"],
    }


__all__ = ["CAPABILITIES", "permission_checklist", "status"]
