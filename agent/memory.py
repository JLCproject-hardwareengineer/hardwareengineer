"""Tiny JSONL session memory for the agent kernel. No database or background service is required."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


class AgentMemory:
    def __init__(self, workspace: str | Path, session_id: str | None = None) -> None:
        self.workspace = Path(workspace)
        raw = session_id or time.strftime("session-%Y%m%d-%H%M%S")
        self.session_id = _SAFE.sub("-", raw).strip("-") or "session"
        self.path = self.workspace / ".hw-audit" / "agent-sessions" / f"{self.session_id}.jsonl"

    def append(self, role: str, content: str, *, tool: str | None = None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "role": role, "content": content}
        if tool:
            entry["tool"] = tool
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def history(self, limit: int = 20) -> list[dict[str, str]]:
        if not self.path.is_file():
            return []
        rows: list[dict[str, str]] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict) and value.get("role") and value.get("content") is not None:
                rows.append({"role": str(value["role"]), "content": str(value["content"])})
        return rows[-max(1, limit):]

    def to_dict(self) -> dict[str, Any]:
        return {"session": self.session_id, "path": str(self.path), "messages": len(self.history(10000))}
