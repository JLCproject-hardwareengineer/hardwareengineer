"""Write backends for repair actions. Each backend can read, write and verify a target, and nothing else.

FileRepairBackend edits a folder project (PAD_NET padNet values in .epcb2, and BOM CSV cells). It creates a backup
of each touched file first and writes atomically. Zip containers are read-only.
LiveRepairBackend uses the verified pcb_PrimitivePad getters and setters through the bridge.
MemoryRepairBackend keeps state in a dict; the test-suite and the sandbox demo use it.
"""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import time
from pathlib import Path
from typing import Any, Protocol

from ..bridge.gateway import BridgeClient, BridgeEndpoint
from ..eprj.project import ProjectInfo, open_project
from ..eprj.records import parse_id_tuple
from ..errors import RepairError
from .plans import RepairAction

PAD_KINDS = {"set_pad_net", "clear_pad_net"}


class RepairBackend(Protocol):
    channel: str

    def read(self, action: RepairAction) -> Any: ...

    def write(self, action: RepairAction, value: Any) -> None: ...

    def verify(self, action: RepairAction, expected: Any) -> bool: ...


def _same(a: Any, b: Any) -> bool:
    norm = lambda v: None if v in (None, "") else str(v)  # noqa: E731 - tiny normaliser
    return norm(a) == norm(b)


class MemoryRepairBackend:
    channel = "memory"

    def __init__(self, state: dict[str, Any] | None = None) -> None:
        self.state: dict[str, Any] = dict(state or {})

    @staticmethod
    def key(action: RepairAction) -> str:
        return f"{action.kind}|{action.target.get('designator')}|{action.target.get('pin') or action.target.get('field')}"

    def read(self, action: RepairAction) -> Any:
        return self.state.get(self.key(action))

    def write(self, action: RepairAction, value: Any) -> None:
        self.state[self.key(action)] = value

    def verify(self, action: RepairAction, expected: Any) -> bool:
        return _same(self.read(action), expected)


class FileRepairBackend:
    channel = "file"

    def __init__(self, project_path: str | Path, bom_path: str | Path | None = None,
                 backup_dir: str | Path | None = None) -> None:
        self.project: ProjectInfo = open_project(project_path)
        if self.project.format != "folder":
            raise RepairError("project_read_only", format=self.project.format)
        self.bom_path = Path(bom_path) if bom_path else None
        self.root = Path(self.project.source.root)  # type: ignore[attr-defined]
        self.backup_dir = Path(backup_dir) if backup_dir else self.root / ".hw-audit" / "backups"
        self._backed_up: set[str] = set()

    def _backup(self, path: Path) -> None:
        key = str(path)
        if key in self._backed_up:
            return
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(path, self.backup_dir / f"{path.name}.{stamp}.bak")
        self._backed_up.add(key)

    def _locate_pad_net(self, comp_id: str, number: str) -> tuple[Path, int, dict[str, Any]]:
        for rel in self.project.pcb_files:
            path = self.root / rel
            for index, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
                if "PAD_NET" not in line:
                    continue
                meta_text, _, data_text = line.partition("||")
                try:
                    meta = json.loads(meta_text.strip())
                    data = json.loads(data_text.strip().rstrip("|").strip())
                except json.JSONDecodeError:
                    continue
                if not isinstance(meta, dict) or meta.get("type") != "PAD_NET":
                    continue
                ids = parse_id_tuple(str(meta.get("id", "")))
                if len(ids) > 2 and ids[1] == comp_id and ids[2] == number:
                    return path, index, data
        raise RepairError("repair_target_missing", component=comp_id, pad=number)

    def read(self, action: RepairAction) -> Any:
        if action.kind in PAD_KINDS:
            _, _, data = self._locate_pad_net(str(action.target["component_id_pcb"]), str(action.target["pin"]))
            return data.get("padNet") or None
        if action.kind == "set_bom_field":
            return self._bom_cell(action)[2]
        raise RepairError("repair_not_executable", kind=action.kind)

    def _bom_cell(self, action: RepairAction) -> tuple[list[list[str]], int, str]:
        if self.bom_path is None:
            raise RepairError("repair_bom_missing")
        text = self.bom_path.read_text(encoding="utf-8-sig")
        rows = list(csv.reader(io.StringIO(text), delimiter=self._delimiter(text)))
        header = rows[0]
        column = None
        field = str(action.target["field"])
        aliases = {"value": ["value", "comment", "comments", "数值", "值"], "footprint": ["footprint", "package", "封装"],
                   "mpn": ["mpn", "manufacturer part", "manufacturer part number", "型号"],
                   "comment": ["comment", "comments", "comment/value", "备注"],
                   "lcsc": ["lcsc", "lcsc part", "supplier part", "立创编号"]}
        for idx, name in enumerate(header):
            if name.strip().lower() in aliases.get(field, []):
                column = idx
                break
        if column is None:
            raise RepairError("repair_column_missing", field=field)
        row_index = int(action.target["bom_row"]) - 1
        if not 0 < row_index < len(rows):
            raise RepairError("repair_target_missing", bom_row=row_index + 1)
        value = rows[row_index][column] if column < len(rows[row_index]) else ""
        return rows, column, value

    @staticmethod
    def _delimiter(text: str) -> str:
        first = text.splitlines()[0] if text.strip() else ""
        counts = {d: first.count(d) for d in ("\t", ";", ",")}
        return max(counts, key=lambda d: counts[d]) if max(counts.values()) else ","

    def write(self, action: RepairAction, value: Any) -> None:
        if action.kind in PAD_KINDS:
            comp_id = str(action.target["component_id_pcb"])
            number = str(action.target["pin"])
            path, index, data = self._locate_pad_net(comp_id, number)
            self._backup(path)
            lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
            raw = lines[index]
            meta_text, _, _ = raw.partition("||")
            data["padNet"] = "" if value in (None, "") else str(value)
            lines[index] = f"{meta_text}||{json.dumps(data, ensure_ascii=False, separators=(',', ':'))}|" + (
                "\n" if raw.endswith("\n") else "")
            self._atomic_write(path, "".join(lines))
            return
        if action.kind == "set_bom_field":
            rows, column, _ = self._bom_cell(action)
            self._backup(self.bom_path)  # type: ignore[arg-type]
            rows[int(action.target["bom_row"]) - 1][column] = "" if value is None else str(value)
            buffer = io.StringIO()
            writer = csv.writer(buffer, delimiter=self._delimiter(self.bom_path.read_text(encoding="utf-8-sig")))  # type: ignore[union-attr]
            writer.writerows(rows)
            self._atomic_write(self.bom_path, buffer.getvalue())  # type: ignore[arg-type]
            return
        raise RepairError("repair_not_executable", kind=action.kind)

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp-hwaudit")
        tmp.write_text(text, encoding="utf-8", newline="")
        os.replace(tmp, path)

    def verify(self, action: RepairAction, expected: Any) -> bool:
        return _same(self.read(action), expected)


class LiveRepairBackend:
    channel = "live"

    def __init__(self, client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> None:
        self.client = client
        self.endpoint = endpoint

    def _pad_code(self, action: RepairAction, value: Any) -> str:
        primitive = action.target.get("primitive_id")
        if not primitive:
            raise RepairError("repair_target_missing", pad=action.target.get("pin"))
        net = "undefined" if value in (None, "") else json.dumps(str(value))
        return (
            f"const pad = await eda.pcb_PrimitivePad.get({json.dumps(str(primitive))});"
            "if (!pad) { return { ok: false, reason: 'pad_not_found' }; }"
            f"pad.setState_Net({net});"
            "await pad.done();"
            "const after = await eda.pcb_PrimitivePad.get(" + json.dumps(str(primitive)) + ");"
            "return { ok: true, net: after && after.getState_Net ? (after.getState_Net() || null) : null };"
        )

    def read(self, action: RepairAction) -> Any:
        primitive = action.target.get("primitive_id")
        if not primitive:
            raise RepairError("repair_target_missing", pad=action.target.get("pin"))
        reply = self.client.execute(
            f"const pad = await eda.pcb_PrimitivePad.get({json.dumps(str(primitive))});"
            "return { net: pad && pad.getState_Net ? (pad.getState_Net() || null) : null };",
            self.endpoint, timeout=30)
        return reply.get("net")

    def write(self, action: RepairAction, value: Any) -> None:
        if action.kind not in PAD_KINDS:
            raise RepairError("repair_not_executable", kind=action.kind)
        reply = self.client.execute(self._pad_code(action, value), self.endpoint, write=True)
        if not reply.get("ok"):
            raise RepairError("repair_write_failed", reason=str(reply.get("reason")))

    def verify(self, action: RepairAction, expected: Any) -> bool:
        return _same(self.read(action), expected)


class LiveDrcBackend:
    """Live backend for DRC track-width repairs (``pcb_PrimitiveLine`` only, documented getters)."""

    channel = "live"

    def __init__(self, client: BridgeClient, endpoint: BridgeEndpoint | None = None) -> None:
        self.client = client
        self.endpoint = endpoint

    @staticmethod
    def _line_id(action: RepairAction) -> str:
        value = action.target.get("line_id")
        if not value:
            raise RepairError("repair_target_missing", line=action.target.get("global_index"))
        return str(value)

    def read(self, action: RepairAction) -> Any:
        if action.kind != "set_line_width":
            raise RepairError("repair_not_executable", kind=action.kind)
        line_id = self._line_id(action)
        reply = self.client.execute(
            f"const line = await eda.pcb_PrimitiveLine.get({json.dumps(line_id)});"
            "return { found: !!line, width: line && typeof line.getState_LineWidth === 'function'"
            " ? line.getState_LineWidth() : null };",
            self.endpoint, timeout=30)
        if not reply.get("found"):
            raise RepairError("repair_target_missing", line=line_id)
        return reply.get("width")

    def write(self, action: RepairAction, value: Any) -> None:
        if action.kind != "set_line_width":
            raise RepairError("repair_not_executable", kind=action.kind)
        line_id = self._line_id(action)
        try:
            width = float(value)
        except (TypeError, ValueError) as exc:
            raise RepairError("repair_value_invalid", value=value) from exc
        reply = self.client.execute(
            f"const line = await eda.pcb_PrimitiveLine.modify({json.dumps(line_id)}, "
            f"{{ lineWidth: {json.dumps(width)} }});"
            "return { ok: !!line, width: line && typeof line.getState_LineWidth === 'function'"
            " ? line.getState_LineWidth() : null };",
            self.endpoint, write=True)
        if not reply.get("ok"):
            raise RepairError("repair_write_failed", reason="pcb_PrimitiveLine.modify returned no primitive")

    def verify(self, action: RepairAction, expected: Any) -> bool:
        return _same(self.read(action), expected)
