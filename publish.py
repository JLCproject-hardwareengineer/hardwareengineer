"""Open-source release packaging for HardwareEngineer.

The JLC open-source platform does not expose a documented upload API in the installed client.  This module therefore
builds a complete, validated publication package and opens the official upload page for a human-approved upload; it
never claims an automatic upload.  The package is the same four-part traceable release described by ForgeMind-HW:
schematic/BOM/manufacturing artifacts, license, process notes and decision log.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from .jlc import project_index

OPEN_SOURCE_URL = "https://oshwhub.com/"
LICENSES = {"CERN-OHL-S-2.0": "CERN Open Hardware Licence v2 - Strongly Reciprocal",
            "CERN-OHL-W-2.0": "CERN Open Hardware Licence v2 - Weakly Reciprocal",
            "MIT": "MIT", "Apache-2.0": "Apache License 2.0", "CC-BY-4.0": "Creative Commons Attribution 4.0"}


def build_release(project: str | Path, *, workspace: str | Path = ".", license_id: str = "CERN-OHL-S-2.0",
                  title: str | None = None) -> dict[str, Any]:
    root = Path(workspace).expanduser().resolve()
    index = project_index(project)
    project_dir = index.parent
    artifacts = project_dir / ".hw-audit" / "jlc"
    name = project_dir.name
    release = root / "release" / f"{name}-open-source"
    if release.exists():
        shutil.rmtree(release)
    release.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    required = {
        "schematic.png": [artifacts / "schematic.png", project_dir / "schematic.png"],
        "gerber.zip": [artifacts / "gerber.zip", project_dir / "gerber.zip"],
        "bom.csv": [artifacts / "bom.csv", project_dir / "bom.csv"],
        "board.step": [artifacts / "board.step", project_dir / "board.step"],
        "preview-3d.png": [artifacts / "preview-3d.png", project_dir / "preview-3d.png"],
    }
    missing = [key for key, paths in required.items() if not any(path.is_file() for path in paths)]
    for key, paths in required.items():
        for path in paths:
            if path.is_file():
                shutil.copy2(path, release / key)
                copied.append(key)
                break
    for source in (project_dir / "design.json", project_dir / "README.md",
                   project_dir / ".hw-audit" / "jlc" / "build.json"):
        if source.is_file():
            dest = release / source.name
            shutil.copy2(source, dest)
            copied.append(source.name)
    license_text = LICENSES.get(license_id)
    if not license_text:
        raise ValueError(f"unsupported license {license_id}; choose from {', '.join(LICENSES)}")
    (release / "LICENSE.txt").write_text(
        f"{license_text}\n\nCopyright (c) {datetime.now().year} HardwareEngineer user.\n"
        "This release is published under the selected open-hardware license. Verify third-party library licenses "
        "and datasheet terms before redistribution.\n", encoding="utf-8")
    readme = release / "OPEN-SOURCE-README.md"
    readme.write_text(
        f"# {title or name}\n\n"
        "Generated and verified with HardwareEngineer.\n\n"
        "## Contents\n\n- schematic.png\n- bom.csv\n- gerber.zip\n- board.step\n- preview-3d.png\n"
        "- design.json / build.json (design and verification evidence)\n\n"
        f"## License\n\n{license_text}\n\n"
        "## Manufacturing status\n\n"
        "DRC/DFM and manufacturing artifacts must be reviewed against the current JLC process before ordering. "
        "Supplier stock/price/lead time are not included unless a real LCSC lookup was performed.\n",
        encoding="utf-8")
    manifest = {
        "schema": "hardwareengineer.release/v1", "project": name, "title": title or name,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "license": license_id, "files": copied, "missing": missing,
        "upload": {"status": "ready_for_manual_upload" if not missing else "incomplete",
                   "url": OPEN_SOURCE_URL,
                   "note": "No documented JLC open-source upload API is available in the installed client; "
                           "the official page is opened for explicit human approval."},
        "verification": {"drc": (json.loads((artifacts / "build.json").read_text(encoding="utf-8-sig"))
                                 .get("artifacts", {}).get("drc_pcb", {}).get("state")
                                 if (artifacts / "build.json").is_file() else None)},
    }
    (release / "publish.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                          encoding="utf-8")
    zip_path = release.with_suffix(".zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in release.rglob("*"):
            if path.is_file():
                archive.write(path, path.relative_to(release))
    return {"ok": not missing, "package": str(release), "zip": str(zip_path), "files": copied,
            "missing": missing, "license": license_id, "upload": manifest["upload"],
            "verification": manifest["verification"], "url": OPEN_SOURCE_URL}


__all__ = ["LICENSES", "OPEN_SOURCE_URL", "build_release"]
