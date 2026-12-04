"""Net-graph projection for visualisation (components on one side, nets on the other)."""

from __future__ import annotations

from typing import Any

from .models import Snapshot


def build_graph(snapshot: Snapshot) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    if snapshot.schematic is not None:
        for designator, comp in snapshot.schematic.components.items():
            nodes[f"c:{designator}"] = {"id": f"c:{designator}", "kind": "component", "label": designator,
                                        "value": comp.value or comp.mpn or ""}
        for net, members in snapshot.schematic.nets.items():
            if not members:
                continue
            nodes[f"n:{net}"] = {"id": f"n:{net}", "kind": "net", "label": net, "value": None}
            for designator, number in members:
                edges.append({"from": f"c:{designator}", "to": f"n:{net}", "pin": number})
    if snapshot.pcb is not None:
        for net, pads in _pcb_net_map(snapshot).items():
            nodes.setdefault(f"n:{net}", {"id": f"n:{net}", "kind": "net", "label": net, "value": None})
            for designator, number in pads:
                nodes.setdefault(f"c:{designator}", {"id": f"c:{designator}", "kind": "component",
                                                     "label": designator, "value": None})
                if not any(e["from"] == f"c:{designator}" and e["to"] == f"n:{net}" and e["pin"] == number
                           for e in edges):
                    edges.append({"from": f"c:{designator}", "to": f"n:{net}", "pin": number})
    edges.sort(key=lambda e: (e["from"], e["to"], e.get("pin") or ""))
    return {"nodes": [nodes[key] for key in sorted(nodes)], "edges": edges}


def _pcb_net_map(snapshot: Snapshot) -> dict[str, list[tuple[str, str]]]:
    out: dict[str, list[tuple[str, str]]] = {}
    if snapshot.pcb is None:
        return out
    for comp in snapshot.pcb.components.values():
        for pad in comp.pads:
            if pad.net:
                out.setdefault(pad.net, []).append((comp.designator, pad.number))
    return out
