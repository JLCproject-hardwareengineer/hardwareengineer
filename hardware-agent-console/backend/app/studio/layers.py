"""Copper layer naming, stackup and Gerber conventions for 2/4/6/8-layer boards.

All studio modules share these helpers so the router, DRC, exporters and
3D scene agree on layer names:

* layer index 0 is the top copper layer -> ``"top"`` / ``F.Cu`` / ``GTL``
* layer index L-1 is the bottom copper layer -> ``"bottom"`` / ``B.Cu`` / ``GBL``
* inner layers are ``"inner1" .. "inner{L-2}"`` -> ``In1.Cu ..`` / ``G1 ..``

The board is always a symmetric through-via stackup: every via drills through
all copper layers.  Inner layers are routed as signal layers (they can carry
ground/power copper as well, which is recorded in the stackup description).
"""

from __future__ import annotations

from typing import Any

VALID_LAYERS = (2, 4, 6, 8)


def normalize_layers(value: Any) -> int:
    """Clamp/normalize a requested layer count to the supported 2/4/6/8 set."""
    try:
        n = int(value or 2)
    except (TypeError, ValueError):
        n = 2
    if n <= 2:
        return 2
    if n <= 4:
        return 4
    if n <= 6:
        return 6
    return 8


def layer_count(spec: dict[str, Any] | None) -> int:
    return normalize_layers((spec or {}).get("layers"))


def layer_name(index: int, layers: int) -> str:
    layers = normalize_layers(layers)
    idx = max(0, min(layers - 1, int(index)))
    if idx == 0:
        return "top"
    if idx == layers - 1:
        return "bottom"
    return f"inner{idx}"


def layer_index(name: str, layers: int) -> int | None:
    layers = normalize_layers(layers)
    n = str(name or "top").lower()
    if n in ("top", "f.cu", "gtl"):
        return 0
    if n in ("bottom", "b.cu", "gbl"):
        return layers - 1
    if n.startswith("inner"):
        try:
            idx = int(n[5:])
        except ValueError:
            return None
        if 1 <= idx <= layers - 2:
            return idx
    return None


def layer_label(index: int, layers: int) -> str:
    layers = normalize_layers(layers)
    idx = max(0, min(layers - 1, int(index)))
    if idx == 0:
        return "F.Cu"
    if idx == layers - 1:
        return "B.Cu"
    return f"In{idx}.Cu"


def all_layer_names(layers: int) -> list[str]:
    layers = normalize_layers(layers)
    return [layer_name(i, layers) for i in range(layers)]


def pad_layers(layer_attr: str | None, layers: int) -> list[str]:
    """Copper layers a pad exists on (through-hole pads exist on all layers)."""
    layers = normalize_layers(layers)
    attr = str(layer_attr or "top").lower()
    if attr in ("multi", "through", "all"):
        return all_layer_names(layers)
    idx = layer_index(attr, layers)
    if idx is None:
        return ["top"]
    return [layer_name(idx, layers)]


def gerber_extension(index: int, layers: int) -> str:
    layers = normalize_layers(layers)
    idx = max(0, min(layers - 1, int(index)))
    if idx == 0:
        return "GTL"
    if idx == layers - 1:
        return "GBL"
    return f"G{idx}"


def gerber_layer_attrs(index: int, layers: int) -> tuple[str, str]:
    """Return (extension, RS-274X FileFunction attribute) for a copper layer."""
    layers = normalize_layers(layers)
    idx = max(0, min(layers - 1, int(index)))
    ext = gerber_extension(idx, layers)
    if idx == 0:
        func = "Copper,L1,Top"
    elif idx == layers - 1:
        func = f"Copper,L{layers},Bot"
    else:
        func = f"Copper,L{idx + 1},In{idx}"
    return ext, func


def build_stackup(layers: int, thickness_mm: float = 1.6, copper_oz: float = 1.0) -> dict[str, Any]:
    """Deterministic symmetric stackup whose copper + dielectric sums to board thickness."""
    L = normalize_layers(layers)
    thickness = max(0.6, float(thickness_mm or 1.6))
    oz = max(0.25, float(copper_oz or 1.0))
    cu = round(0.035 * oz, 4)
    die_total = max(0.2, thickness - L * cu)
    intervals = L - 1
    if L == 2:
        dielectrics = [round(die_total, 3)]
    else:
        outer = 0.2 if die_total > 0.6 else round(die_total * 0.2, 3)
        mid_count = intervals - 2
        mid_each = round((die_total - 2 * outer) / mid_count, 3) if mid_count > 0 else 0.0
        dielectrics = [outer] + [mid_each] * mid_count + [outer]
        # Absorb rounding error in the middle dielectric so the sum is exact.
        if mid_count > 0:
            diff = round(die_total - sum(dielectrics), 3)
            dielectrics[1] = round(dielectrics[1] + diff, 3)
    rows: list[dict[str, Any]] = []
    for idx in range(L):
        kind = "signal" if idx in (0, L - 1) else "inner"
        rows.append({
            "index": idx + 1,
            "name": layer_name(idx, L),
            "label": layer_label(idx, L),
            "gerber": gerber_extension(idx, L),
            "kind": kind,
            "copper_oz": oz,
            "copper_mm": cu,
            "dielectric_below_mm": dielectrics[idx] if idx < intervals else 0.0,
            "dielectric_below_type": (
                "core" if idx == (L // 2 - 1) and L >= 4 else ("core" if L == 2 else "prepreg")
            ) if idx < intervals else None,
        })
    return {
        "layers": L,
        "thickness_mm": round(thickness, 3),
        "copper_oz": oz,
        "copper_thickness_mm": cu,
        "via_type": "through-hole (all copper layers)",
        "symmetric": True,
        "stack": rows,
        "dielectric_total_mm": round(sum(dielectrics), 3),
    }
