"""嘉立创 (JLC / LCEDA) CLI bridge + local project package builder.

The studio can hand a finished board to 嘉立创EDA in two complementary ways:

1. **Local project package** (always available): a folder containing the
   schematic netlist, BOM with 立创商城 C 号料号, pick-and-place, Gerber/drill
   zip, 3D model and a project manifest + ready-to-run ``.bat`` / ``.sh``
   command scripts.  Import the files into 嘉立创EDA专业版 ("导入 → 嘉立创EDA")
   or feed them to the official tooling.
2. **CLI execution** (when configured): point the studio at a JLC / LCEDA CLI
   binary via the ``JLC_CLI_BIN`` / ``STUDIO_JLC_CLI_BIN`` environment variable
   or ``cli_config.json`` (``executable`` + optional ``templates``) together
   with API credentials (``JLC_APP_ID`` / ``JLC_APP_KEY``).  The studio then
   runs the generated login / project-create / upload / BOM commands and
   returns the real stdout / stderr / exit code.

No CLI binary or credentials are bundled; when they are missing the status is
reported honestly as ``command_only`` and every command is still generated so
it can be copied or executed in the user's own shell.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

from . import jlc_library

CLI_CANDIDATES = ("jlc-cli", "lceda-cli", "lceda-pro", "easyeda-cli", "jlc", "kicad-cli")

DEFAULT_TEMPLATES: dict[str, list[str]] = {
    "login": ["login", "--app-id", "{app_id}", "--app-key", "{app_key}"],
    "create_project": [
        "project", "create", "--name", "{name}", "--layers", "{layers}",
        "--board", "{board}", "--file", "{manifest}",
    ],
    "upload": ["project", "upload", "--project", "{name}", "--file", "{gerber_zip}"],
    "bom": ["bom", "sync", "--project", "{name}", "--file", "{bom_csv}"],
    "quote": ["order", "quote", "--project", "{name}", "--layers", "{layers}", "--qty", "5"],
}

ACTION_LABELS = {
    "login": "登录 / 鉴权嘉立创 CLI",
    "create_project": "在嘉立创创建工程",
    "upload": "上传制造文件（Gerber/钻孔）",
    "bom": "同步 BOM 与立创料号",
    "quote": "获取打样/贴片报价（参考）",
}


# ---------------------------------------------------------------------------
# Config / status
# ---------------------------------------------------------------------------


def config_path() -> Path:
    return jlc_library.data_dir() / "cli_config.json"


def load_config() -> dict[str, Any]:
    cfg = {
        "executable": "",
        "mode": "auto",
        "app_id": "",
        "app_key": "",
        "timeout_s": 120,
        "templates": {},
    }
    p = config_path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update({k: v for k, v in data.items() if v is not None})
        except Exception:  # noqa: BLE001
            pass
    return cfg


def save_config(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = load_config()
    for k in ("executable", "mode", "app_id", "app_key", "timeout_s", "upload_url"):
        if k in patch and patch[k] is not None:
            cfg[k] = patch[k]
    if isinstance(patch.get("templates"), dict):
        tpl = dict(cfg.get("templates") or {})
        tpl.update(patch["templates"])
        cfg["templates"] = tpl
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    return cfg


def _env_first(*names: str) -> str:
    for n in names:
        v = os.environ.get(n)
        if v:
            return v.strip()
    return ""


def _resolve_binary(cfg: dict[str, Any]) -> tuple[str, str]:
    """Return (binary, origin)."""
    env_bin = _env_first("JLC_CLI_BIN", "STUDIO_JLC_CLI_BIN")
    if env_bin:
        return env_bin, "env"
    exe = str(cfg.get("executable") or "").strip()
    if exe:
        if os.path.sep in exe or "/" in exe or "\\" in exe:
            return exe, "config" if Path(exe).exists() else "config_missing"
        found = shutil.which(exe)
        return (found or exe), ("config" if found else "config_missing")
    for name in CLI_CANDIDATES:
        found = shutil.which(name)
        if found:
            return found, "auto_detected"
    return "", "none"


def cli_status() -> dict[str, Any]:
    cfg = load_config()
    binary, origin = _resolve_binary(cfg)
    app_id = _env_first("JLC_APP_ID", "JLC_APPID") or str(cfg.get("app_id") or "")
    app_key = _env_first("JLC_APP_KEY", "JLC_APPKEY") or str(cfg.get("app_key") or "")
    candidates = [{"name": c, "path": shutil.which(c) or "", "found": bool(shutil.which(c))} for c in CLI_CANDIDATES]
    detected = bool(binary) and origin != "config_missing" and (Path(binary).exists() if os.path.sep in binary or "/" in binary or "\\" in binary else bool(shutil.which(binary)))
    has_creds = bool(app_id and app_key)
    if detected and has_creds:
        mode = "cli_ready"
        note = "已检测到嘉立创 CLI 与凭据，可直接在界面中执行建工程 / 上传 / 同步 BOM 命令。"
    elif detected:
        mode = "cli_no_credentials"
        note = "已检测到 CLI 可执行文件，但缺少凭据：请设置环境变量 JLC_APP_ID / JLC_APP_KEY（或写入 cli_config.json）。"
    else:
        mode = "command_only"
        note = (
            "未检测到嘉立创 CLI 可执行文件：界面会生成完整命令与本地工程包，可在安装官方 CLI 后把路径写入 "
            "cli_config.json 的 executable（或设置环境变量 JLC_CLI_BIN）再一键执行。"
        )
    return {
        "binary": binary,
        "binary_origin": origin,
        "detected": detected,
        "candidates": candidates,
        "credentials": {"app_id_set": bool(app_id), "app_key_set": bool(app_key), "source": "env/config" if has_creds else "none"},
        "authenticated": bool(detected and has_creds),
        "mode": mode,
        "note": note,
        "config_path": str(config_path()),
        "templates": {**DEFAULT_TEMPLATES, **{k: v for k, v in (cfg.get("templates") or {}).items() if isinstance(v, list)}},
        "actions": [{"id": k, "label": v} for k, v in ACTION_LABELS.items()],
        "attribution": jlc_library.JLC_ATTRIBUTION,
    }


# ---------------------------------------------------------------------------
# Command generation
# ---------------------------------------------------------------------------


def _ctx(project_id: str, spec: dict[str, Any], pkg_dir: Path | None) -> dict[str, str]:
    name = str(spec.get("project_name") or spec.get("title") or f"HW-{project_id[:6]}").strip()
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name)[:32] or "PCB_Project"
    W = spec.get("actual_width_mm") or spec.get("width_mm") or 60
    H = spec.get("actual_height_mm") or spec.get("height_mm") or 40
    base = str(pkg_dir) if pkg_dir else "."
    return {
        "name": safe,
        "project_id": project_id,
        "layers": str(int(spec.get("layers") or 2)),
        "board": f"{float(W):g}x{float(H):g}mm",
        "manifest": f"{base}/jlc_project.json",
        "gerber_zip": f"{base}/gerber.zip",
        "bom_csv": f"{base}/BOM.csv",
        "cpl_csv": f"{base}/CPL.csv",
        "netlist_csv": f"{base}/Netlist.csv",
        "model_stl": f"{base}/board_3d.stl",
        "dir": base,
        "app_id": "${JLC_APP_ID}",
        "app_key": "${JLC_APP_KEY}",
    }


def _fill(template: list[str], ctx: dict[str, str]) -> list[str]:
    out: list[str] = []
    for tok in template:
        t = str(tok)
        for k, v in ctx.items():
            t = t.replace("{" + k + "}", str(v))
        out.append(t)
    return out


def build_commands(project_id: str, spec: dict[str, Any], *, pkg_dir: Path | None = None, binary: str = "jlc-cli") -> list[dict[str, Any]]:
    cfg = load_config()
    templates = {**DEFAULT_TEMPLATES, **{k: v for k, v in (cfg.get("templates") or {}).items() if isinstance(v, list)}}
    ctx = _ctx(project_id, spec, pkg_dir)
    exe = binary or "jlc-cli"
    cmds: list[dict[str, Any]] = []
    for action in ("login", "create_project", "upload", "bom", "quote"):
        args = _fill(templates[action], ctx)
        argv = [exe, *args]
        cmds.append({
            "id": action,
            "label": ACTION_LABELS[action],
            "argv": argv,
            "command": " ".join(shlex.quote(a) for a in argv),
            "requires_credentials": action in ("login", "create_project", "upload", "bom", "quote"),
            "optional": action == "quote",
        })
    return cmds


def _bat_escape(s: str) -> str:
    return s.replace("%", "%%")


def _shell_script(binary: str, cmds: list[dict[str, Any]], ctx: dict[str, str]) -> str:
    lines = [
        "@echo off",
        "setlocal",
        "REM 嘉立创 CLI 工程创建脚本 - 由 Hardware Agent Studio 生成",
        "cd /d \"%~dp0\"",
        "if \"%JLC_APP_ID%\"==\"\" (",
        "  echo [JLC] JLC_APP_ID is not set. Set JLC_APP_ID and JLC_APP_KEY first.",
        "  exit /b 1",
        ")",
    ]
    for c in cmds:
        argv = [binary] + [a.replace("${JLC_APP_ID}", "%JLC_APP_ID%").replace("${JLC_APP_KEY}", "%JLC_APP_KEY%") for a in c["argv"][1:]]
        cmdline = " ".join(f"\"{a}\"" if (" " in a or "\\" in a) else a for a in argv)
        lines.append(f"echo [JLC] {c['label']}")
        lines.append(_bat_escape(cmdline))
        lines.append("if errorlevel 1 echo [JLC] step failed: " + c["id"])
    lines.append("echo [JLC] done.")
    return "\r\n".join(lines) + "\r\n"


def _sh_script(binary: str, cmds: list[dict[str, Any]]) -> str:
    lines = [
        "#!/usr/bin/env bash",
        "# 嘉立创 CLI 工程创建脚本 - 由 Hardware Agent Studio 生成",
        "set -euo pipefail",
        "cd \"$(dirname \"$0\")\"",
        "if [ -z \"${JLC_APP_ID:-}\" ] || [ -z \"${JLC_APP_KEY:-}\" ]; then echo \"[JLC] JLC_APP_ID / JLC_APP_KEY not set\"; exit 1; fi",
    ]
    for c in cmds:
        argv = [binary] + [a.replace("${JLC_APP_ID}", "$JLC_APP_ID").replace("${JLC_APP_KEY}", "$JLC_APP_KEY") for a in c["argv"][1:]]
        lines.append(f"echo \"[JLC] {c['label']}\"")
        lines.append(" ".join(shlex.quote(a) for a in argv) + " || echo \"[JLC] step failed: " + c["id"] + "\"")
    lines.append("echo \"[JLC] done.\"")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Local project package (always available)
# ---------------------------------------------------------------------------


def package_dir(project_id: str) -> Path:
    safe = "".join(ch for ch in project_id if ch.isalnum() or ch in "-_")[:40] or "project"
    return jlc_library.data_dir() / "projects" / safe


def write_project_package(
    project_id: str,
    prompt: str,
    spec: dict[str, Any],
    design: dict[str, Any],
    routing: dict[str, Any] | None,
    gerber_zip: bytes | None,
    stl_bytes: bytes | None,
    drc: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write a self-contained 嘉立创EDA-importable project folder."""
    from . import exporters

    d = package_dir(project_id)
    d.mkdir(parents=True, exist_ok=True)
    ctx = _ctx(project_id, spec, d)

    parts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for comp in design.get("components") or []:
        code = comp.get("part_code")
        if not code or code in seen:
            continue
        seen.add(code)
        parts.append({
            "lcsc": code,
            "mpn": comp.get("mpn") or "",
            "value": comp.get("value") or "",
            "footprint": comp.get("footprint_name") or "",
            "brand": comp.get("brand") or "",
            "source": comp.get("footprint_source") or "",
            "url": comp.get("lcsc_url") or f"https://item.szlcsc.com/{code}.html",
            "datasheet": comp.get("datasheet") or "",
        })

    manifest = {
        "generator": "Hardware Agent Studio",
        "created_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "project_id": project_id,
        "project_name": ctx["name"],
        "prompt": prompt,
        "board": {
            "width_mm": float(spec.get("actual_width_mm") or spec.get("width_mm") or 60),
            "height_mm": float(spec.get("actual_height_mm") or spec.get("height_mm") or 40),
            "layers": int(spec.get("layers") or 2),
            "thickness_mm": float(spec.get("thickness_mm") or 1.6),
            "copper_oz": float(spec.get("copper_oz") or 1.0),
            "solder_mask": spec.get("solder_mask_color") or "绿色",
            "surface_finish": spec.get("surface_finish") or "有铅喷锡",
        },
        "routing": (routing or {}).get("summary"),
        "drc": (drc or {}).get("counts_by_rule") if drc else None,
        "parts": parts,
        "files": {
            "manifest": "jlc_project.json",
            "bom": "BOM.csv",
            "cpl": "CPL.csv",
            "netlist": "Netlist.csv",
            "gerber": "gerber.zip",
            "model_3d": "board_3d.stl",
            "design": "design.json",
            "schematic": "schematic.json",
            "readme": "README.txt",
        },
        "import_steps": [
            "打开嘉立创EDA专业版（https://lceda.cn/ 或客户端）",
            "新建工程或使用「文件 → 导入 → 嘉立创EDA(专业版)」导入 schematic.json / Netlist.csv",
            "在 PCB 中导入 Netlist.csv（或直接放置元件），元件料号已带立创商城 C 号，可直接搜索调用官方封装",
            "「文件 → 导入 → Gerber」导入 gerber.zip 可对照布线；BOM.csv 可直接用于嘉立创 SMT 贴片下单",
            "如需 CLI 自动化：安装/配置嘉立创 CLI 后运行 jlc_create_project.bat / .sh",
        ],
        "attribution": jlc_library.JLC_ATTRIBUTION,
        "license": jlc_library.EASYEDA_LICENSE_FALLBACK,
    }

    def w(name: str, data: str | bytes) -> None:
        p = d / name
        if isinstance(data, bytes):
            p.write_bytes(data)
        else:
            p.write_text(data, encoding="utf-8")

    w("jlc_project.json", json.dumps(manifest, ensure_ascii=False, indent=1))
    w("BOM.csv", "\ufeff" + exporters.bom_csv(design))
    w("CPL.csv", "\ufeff" + exporters.cpl_csv(design))
    w("Netlist.csv", "\ufeff" + exporters.netlist_csv(design, routing or {}))
    w("design.json", json.dumps(design, ensure_ascii=False, indent=1))
    w("schematic.json", json.dumps({
        "project": ctx["name"],
        "components": [
            {"ref": c["ref"], "value": c.get("value"), "mpn": c.get("mpn"), "lcsc": c.get("part_code"), "footprint": c.get("footprint_name")}
            for c in design.get("components") or [] if c.get("role") != "hole"
        ],
        "nets": [
            {"name": n["name"], "class": n.get("class"), "pins": [f"{p['ref']}.{p['pad']}" for p in n["pins"]]}
            for n in design.get("nets") or []
        ],
        "attribution": jlc_library.JLC_ATTRIBUTION,
    }, ensure_ascii=False, indent=1))
    if gerber_zip is not None:
        w("gerber.zip", gerber_zip)
    if stl_bytes is not None:
        w("board_3d.stl", stl_bytes)

    status = cli_status()
    binary = status["binary"] if status["detected"] else "jlc-cli"
    cmds = build_commands(project_id, spec, pkg_dir=d, binary=binary)
    w("jlc_create_project.bat", _shell_script(binary, cmds, ctx))
    w("jlc_create_project.sh", _sh_script(binary, cmds))
    w("commands.txt", "\n".join(f"[{c['id']}] {c['label']}\n  {c['command']}" for c in cmds) + "\n")
    w("README.txt", "\n".join([
        f"硬件工程包 / Hardware Project Package - {ctx['name']}",
        f"项目 ID: {project_id}",
        f"板子: {ctx['board']} · {ctx['layers']} 层 · {spec.get('thickness_mm')}mm",
        "",
        "导入嘉立创EDA专业版步骤:",
        *[f"  {i + 1}. {s}" for i, s in enumerate(manifest["import_steps"])],
        "",
        "CLI 状态: " + status["mode"],
        status["note"],
        "",
        "嘉立创 CLI 命令（在安装并配置 CLI 后可直接运行）:",
        *[f"  {c['command']}" for c in cmds],
        "",
        "元件库来源声明:",
        "  " + jlc_library.JLC_ATTRIBUTION,
        "  " + jlc_library.EASYEDA_LICENSE_FALLBACK,
        "",
    ]))

    files = []
    for p in sorted(d.iterdir()):
        if p.is_file():
            files.append({"name": p.name, "size": p.stat().st_size, "path": str(p)})
    return {
        "project_id": project_id,
        "dir": str(d),
        "files": files,
        "commands": cmds,
        "scripts": {"windows": str(d / "jlc_create_project.bat"), "unix": str(d / "jlc_create_project.sh")},
        "import_steps": manifest["import_steps"],
        "cli_status": status,
        "attribution": jlc_library.JLC_ATTRIBUTION,
        "parts": parts,
    }


# ---------------------------------------------------------------------------
# CLI execution
# ---------------------------------------------------------------------------


def run_action(
    project_id: str,
    spec: dict[str, Any],
    action: str,
    *,
    pkg_dir: Path | None = None,
    binary: str | None = None,
) -> dict[str, Any]:
    """Run one CLI action (or ``all``) against the local project package.

    Returns a structured, honest result: when no binary / credentials are
    configured ``executed`` is False and the generated command is returned.
    """
    cfg = load_config()
    status = cli_status()
    ctx = _ctx(project_id, spec, pkg_dir)
    templates = {**DEFAULT_TEMPLATES, **{k: v for k, v in (cfg.get("templates") or {}).items() if isinstance(v, list)}}
    actions = ["login", "create_project", "upload", "bom", "quote"] if action == "all" else [action]
    for a in actions:
        if a not in templates:
            return {"executed": False, "ok": False, "reason": f"未知动作：{a}", "action": action}
    app_id = _env_first("JLC_APP_ID", "JLC_APPID") or str(cfg.get("app_id") or "")
    app_key = _env_first("JLC_APP_KEY", "JLC_APPKEY") or str(cfg.get("app_key") or "")
    if not status["detected"]:
        cmds = build_commands(project_id, spec, pkg_dir=pkg_dir, binary="jlc-cli")
        chosen = [c for c in cmds if c["id"] in actions]
        return {
            "executed": False,
            "ok": False,
            "action": action,
            "reason": "未检测到嘉立创 CLI 可执行文件：已生成命令与本地工程包，请安装/配置 CLI 后再执行。",
            "commands": chosen,
            "cli_status": status,
        }
    if not (app_id and app_key):
        # Never launch the binary without credentials: the auto-detected
        # 嘉立创EDA desktop client would just open/fail. Return copyable commands.
        cmds = build_commands(project_id, spec, pkg_dir=pkg_dir, binary=status["binary"] or "jlc-cli")
        chosen = [c for c in cmds if c["id"] in actions]
        return {
            "executed": False,
            "ok": False,
            "action": action,
            "reason": "缺少嘉立创 API 凭据（JLC_APP_ID / JLC_APP_KEY）：未实际执行，已生成可复制的命令。",
            "commands": chosen,
            "cli_status": status,
        }
    exe = binary or status["binary"]
    results: list[dict[str, Any]] = []
    ok_all = True
    timeout = float(cfg.get("timeout_s") or 120)
    cwd = str(pkg_dir) if pkg_dir else None
    for a in actions:
        args = _fill(templates[a], ctx)
        argv = [exe, *args]
        try:
            proc = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout)  # noqa: S603
            rec = {
                "action": a,
                "argv": argv,
                "command": " ".join(shlex.quote(x) for x in argv),
                "exit_code": proc.returncode,
                "ok": proc.returncode == 0,
                "stdout": (proc.stdout or "")[-8000:],
                "stderr": (proc.stderr or "")[-4000:],
            }
        except Exception as exc:  # noqa: BLE001
            rec = {"action": a, "argv": argv, "command": " ".join(shlex.quote(x) for x in argv), "exit_code": -1, "ok": False, "stdout": "", "stderr": f"{type(exc).__name__}: {exc}"}
        results.append(rec)
        if not rec["ok"]:
            ok_all = False
            break
    return {
        "executed": True,
        "ok": ok_all,
        "action": action,
        "binary": exe,
        "results": results,
        "cwd": cwd or "",
    }
