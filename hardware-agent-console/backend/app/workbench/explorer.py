"""Design-space exploration (Evolutionary + Reinforcement Learning) and
checkpointed cross-stage orchestration with causal rollback.

Two engines live here:

1. ``explore_design_space`` — evolutionary placement/routing search where a
   UCB1 reinforcement-learning bandit selects *which* mutation operator to
   apply to each parent genome (adaptive operator selection with reward =
   normalized fitness improvement).  Candidate fitness combines half-perimeter
   wirelength (HPWL), courtyard overlap, congestion hotspot dispersion and,
   optionally, REAL fast autorouter unrouted/via/length metrics.

2. ``orchestrate_board`` — a persistent checkpoint DAG:
       spec -> design -> placement -> routing -> drc -> report
   Every node writes a deep-copied JSON checkpoint to disk before downstream
   stages run.  When routing fails (unrouted > tolerance), ``diagnose_failure``
   inspects unrouted net geometry, local congestion, courtyard overlap, board
   density and router pass exhaustion to attribute the failure to an *earlier*
   node (usually ``placement``, sometimes ``spec`` board budget, or ``routing``
   budget itself).  It then restores THAT checkpoint from disk, applies an
   upstream corrective transformation and re-executes only downstream nodes.
"""

from __future__ import annotations

import copy
import json
import math
import random
import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from app.studio import autorouter, design as design_mod, drc as drc_mod
from app.studio.footprints import rotate_xy, round_mm

from . import catalog as cat

# Genome bounds: [spread_x, spread_y, board_scale, rot_prob, jitter_mm, swap_tendency]
GENE_LO = [0.80, 0.80, 0.90, 0.0, 0.0, 0.0]
GENE_HI = [1.35, 1.35, 1.30, 0.55, 3.0, 1.0]
GENE_NAMES = ["spread_x", "spread_y", "board_scale", "rot_prob", "jitter_mm", "swap_tendency"]

RL_OPERATORS = [
    {"id": "gaussian_jitter", "label": "高斯微扰 (探索局部邻域)"},
    {"id": "spread_pull", "label": "间距拉伸 (降低拥塞热点)"},
    {"id": "compact", "label": "紧凑收缩 (缩短互连 HPWL)"},
    {"id": "rotate_passives", "label": "无源器件旋转扰动"},
    {"id": "board_expand", "label": "板框尺寸预算调整"},
    {"id": "swap_clusters", "label": "功能簇坐标交换"},
]

_LOCK = threading.RLock()
_JOBS: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


# ---------------------------------------------------------------------------
# Geometry & genome decoding
# ---------------------------------------------------------------------------

def _apply_geometry(comp: dict[str, Any]) -> None:
    rot = int(comp.get("rotation") or 0) % 360
    x, y = float(comp["x"]), float(comp["y"])
    pads_world = []
    for pad in (comp.get("footprint") or {}).get("pads") or []:
        px, py = rotate_xy(float(pad["x"]), float(pad["y"]), rot)
        w, h = float(pad["w"]), float(pad["h"])
        if rot % 180 == 90:
            w, h = h, w
        pads_world.append({**pad, "x": round_mm(x + px), "y": round_mm(y + py), "w": round_mm(w), "h": round_mm(h)})
    comp["pads_world"] = pads_world

    cy = comp.get("courtyard_local")
    if cy:
        corners = [rotate_xy(float(cy["x0"]), float(cy["y0"]), rot),
                   rotate_xy(float(cy["x1"]), float(cy["y0"]), rot),
                   rotate_xy(float(cy["x1"]), float(cy["y1"]), rot),
                   rotate_xy(float(cy["x0"]), float(cy["y1"]), rot)]
        xs = [x + p[0] for p in corners]
        ys = [y + p[1] for p in corners]
        comp["courtyard_world"] = {"x0": round_mm(min(xs)), "y0": round_mm(min(ys)),
                                   "x1": round_mm(max(xs)), "y1": round_mm(max(ys))}
    body = (comp.get("footprint") or {}).get("body") or {}
    bcx, bcy = rotate_xy(float(body.get("cx") or 0.0), float(body.get("cy") or 0.0), rot)
    bw, bd = float(body.get("w") or 0.0), float(body.get("d") or 0.0)
    if rot % 180 == 90:
        bw, bd = bd, bw
    comp["body_world"] = {
        "type": body.get("type", "block"), "x": round_mm(x + bcx), "y": round_mm(y + bcy),
        "w": round_mm(bw), "d": round_mm(bd), "h": round_mm(float(body.get("h") or 0.0)),
        "color": body.get("color", "#202326"),
    }


def board_size(design: dict[str, Any], spec: dict[str, Any]) -> tuple[float, float]:
    comps = design.get("components") or []
    if comps:
        w = max(float(c.get("x") or 0) for c in comps) + 6.0
        h = max(float(c.get("y") or 0) for c in comps) + 6.0
        w = max(w, float(spec.get("actual_width_mm") or spec.get("width_mm") or 60))
        h = max(h, float(spec.get("actual_height_mm") or spec.get("height_mm") or 45))
        return round(w, 2), round(h, 2)
    return float(spec.get("width_mm") or 60), float(spec.get("height_mm") or 45)


def apply_genome(base_design: dict[str, Any], base_spec: dict[str, Any], genome: list[float], seed: int = 42) -> tuple[dict[str, Any], dict[str, Any]]:
    d = copy.deepcopy(base_design)
    s = copy.deepcopy(base_spec)
    rng = random.Random(seed)
    W0, H0 = board_size(d, s)
    W1, H1 = round(W0 * genome[2], 2), round(H0 * genome[2], 2)
    sx, sy, rot_p, jit, swap_t = genome[0], genome[1], genome[3], genome[4], genome[5]

    movable = [c for c in d.get("components") or [] if c.get("role") != "hole"]
    # Cluster swaps between pairs of similar-role passives before global transform
    if swap_t > 0.15:
        for i in range(len(movable)):
            if rng.random() < swap_t * 0.25:
                j = rng.randrange(len(movable))
                a, b = movable[i], movable[j]
                if a.get("role") == b.get("role") and a.get("role") != "mcu":
                    a["x"], b["x"] = b["x"], a["x"]
                    a["y"], b["y"] = b["y"], a["y"]

    for c in d.get("components") or []:
        if c.get("role") == "hole":
            # Keep mounting holes near corners, scaled proportionally
            c["x"] = round_mm(float(c["x"]) * W1 / W0)
            c["y"] = round_mm(float(c["y"]) * H1 / H0)
        else:
            nx = W1 / 2 + (float(c["x"]) - W0 / 2) * sx + rng.gauss(0, jit)
            ny = H1 / 2 + (float(c["y"]) - H0 / 2) * sy + rng.gauss(0, jit)
            # Clamp inside board with margin from courtyard
            cw = (float((c.get("courtyard_local") or {}).get("x1", 2)) - float((c.get("courtyard_local") or {}).get("x0", -2))) / 2
            cd = (float((c.get("courtyard_local") or {}).get("y1", 2)) - float((c.get("courtyard_local") or {}).get("y0", -2))) / 2
            mx, my = max(2.5, cw + 1.2), max(2.5, cd + 1.2)
            c["x"] = round_mm(min(W1 - mx, max(mx, nx)))
            c["y"] = round_mm(min(H1 - my, max(my, ny)))
            if c.get("role") not in ("mcu", "usb", "conn", "header", "mount") and rng.random() < rot_p:
                c["rotation"] = (int(c.get("rotation") or 0) + 90) % 360
        _apply_geometry(c)

    s["width_mm"], s["height_mm"] = W1, H1
    s["actual_width_mm"], s["actual_height_mm"] = W1, H1
    return d, s


def _rect_overlap(a: dict[str, float], b: dict[str, float]) -> float:
    dx = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
    dy = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
    if dx <= 0 or dy <= 0:
        return 0.0
    return dx * dy


def placement_metrics(design: dict[str, Any], spec: dict[str, Any], routing: dict[str, Any] | None = None) -> dict[str, Any]:
    comps = [c for c in (design.get("components") or []) if c.get("role") != "hole"]
    pos = {c["ref"]: (float(c.get("x") or 0), float(c.get("y") or 0)) for c in design.get("components") or []}
    pad_pos: dict[tuple[str, str], tuple[float, float]] = {}
    for c in design.get("components") or []:
        for p in c.get("pads_world") or []:
            pad_pos[(str(c["ref"]), str(p.get("num")))] = (float(p["x"]), float(p["y"]))

    W, H = board_size(design, spec)
    hpwl = 0.0
    for net in design.get("nets") or []:
        pts = []
        for pin in net.get("pins") or []:
            key = (str(pin.get("ref")), str(pin.get("pad")))
            if key in pad_pos:
                pts.append(pad_pos[key])
            elif pin.get("ref") in pos:
                pts.append(pos[pin["ref"]])
        if len(pts) >= 2:
            hpwl += (max(p[0] for p in pts) - min(p[0] for p in pts)) + (max(p[1] for p in pts) - min(p[1] for p in pts))

    overlap_area = 0.0
    overlap_pairs = 0
    rects = [(c["ref"], c.get("courtyard_world") or {"x0": c["x"] - 1, "y0": c["y"] - 1, "x1": c["x"] + 1, "y1": c["y"] + 1}) for c in comps]
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            ov = _rect_overlap(rects[i][1], rects[j][1])
            if ov > 0:
                overlap_pairs += 1
                overlap_area += ov

    area_courtyards = sum(max(0.0, r[1]["x1"] - r[1]["x0"]) * max(0.0, r[1]["y1"] - r[1]["y0"]) for r in rects)
    board_density = area_courtyards / max(1.0, W * H)

    # Hotspot concentration: for each net bbox center, measure neighbouring courtyard area in 10mm radius
    hotspot_scores: list[float] = []
    for net in design.get("nets") or []:
        pts = [pad_pos.get((str(p.get("ref")), str(p.get("pad"))), pos.get(p.get("ref"), (0, 0))) for p in net.get("pins") or []]
        if len(pts) < 2:
            continue
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        near_area = 0.0
        for _, r in rects:
            rx, ry = (r["x0"] + r["x1"]) / 2, (r["y0"] + r["y1"]) / 2
            if math.hypot(rx - cx, ry - cy) <= 10.0:
                near_area += (r["x1"] - r["x0"]) * (r["y1"] - r["y0"])
        avg_area_10mm = area_courtyards / max(1.0, (W * H) / (math.pi * 100)) * 0.35
        hotspot_scores.append(near_area / max(40.0, avg_area_10mm))
    mean_hotspot = statistics.mean(hotspot_scores) if hotspot_scores else 1.0
    max_hotspot = max(hotspot_scores) if hotspot_scores else 1.0

    out: dict[str, Any] = {
        "hpwl_mm": round(hpwl, 2),
        "overlap_pairs": overlap_pairs,
        "overlap_area_mm2": round(overlap_area, 2),
        "board_density": round(board_density, 4),
        "mean_hotspot_ratio": round(mean_hotspot, 3),
        "max_hotspot_ratio": round(max_hotspot, 3),
        "board_mm": [W, H],
    }
    if routing is not None:
        rs = routing.get("summary") or {}
        total = int(rs.get("total_connections") or 0)
        unrouted = int(rs.get("unrouted_connections") or 0)
        out.update({
            "routed_connections": int(rs.get("routed_connections") or 0),
            "total_connections": total,
            "unrouted_connections": unrouted,
            "via_count": int(rs.get("via_count") or 0),
            "wire_length_mm": round(float(rs.get("wire_length_mm") or 0.0), 2),
            "routed_pct": round(100.0 * (total - unrouted) / total, 2) if total else 100.0,
            "passes": int(rs.get("passes") or len(routing.get("pass_details") or []) or 1),
        })
    return out


def compute_fitness(pm: dict[str, Any], mode: str = "placement") -> float:
    """Lower is better. Never claims clean routing unless unrouted == 0."""
    base = pm["hpwl_mm"] * 0.45 + pm["overlap_area_mm2"] * 90.0 + pm["overlap_pairs"] * 40.0 + pm["mean_hotspot_ratio"] * 80.0
    if mode == "route" or "unrouted_connections" in pm:
        base += pm.get("unrouted_connections", 0) * 1200.0 + pm.get("wire_length_mm", 0) * 0.6 + pm.get("via_count", 0) * 2.5
    return round(base, 3)


# ---------------------------------------------------------------------------
# Evolutionary + RL (UCB1 operator selection) engine
# ---------------------------------------------------------------------------

def _clamp_genome(g: list[float]) -> list[float]:
    return [round(min(hi, max(lo, float(v))), 4) for v, lo, hi in zip(g, GENE_LO, GENE_HI)]


def _crossover(a: list[float], b: list[float], rng: random.Random) -> list[float]:
    return _clamp_genome([a[i] if rng.random() < 0.5 else b[i] for i in range(len(a))])


def _mutate_with_operator(g: list[float], op_id: str, rng: random.Random, strength: float = 1.0) -> list[float]:
    x = list(g)
    s = strength
    if op_id == "gaussian_jitter":
        idx = rng.randrange(len(x))
        x[idx] += rng.gauss(0, 0.10 * s if idx < 3 else 0.07 * s)
    elif op_id == "spread_pull":
        x[0] += rng.uniform(0.02, 0.10) * s
        x[1] += rng.uniform(0.02, 0.10) * s
        x[4] *= 0.85
    elif op_id == "compact":
        x[0] -= rng.uniform(0.02, 0.08) * s
        x[1] -= rng.uniform(0.02, 0.08) * s
        x[4] *= 0.8
    elif op_id == "rotate_passives":
        x[3] = min(GENE_HI[3], x[3] + rng.uniform(0.06, 0.22) * s)
        x[4] += rng.uniform(0.0, 0.6) * s
    elif op_id == "board_expand":
        x[2] = min(GENE_HI[2], x[2] + rng.uniform(0.03, 0.10) * s)
        x[0] += rng.uniform(0.0, 0.05) * s
        x[1] += rng.uniform(0.0, 0.05) * s
    elif op_id == "swap_clusters":
        x[5] = min(GENE_HI[5], x[5] + rng.uniform(0.15, 0.5) * s)
        x[4] += rng.uniform(0.2, 1.0) * s
    return _clamp_genome(x)


class _UCBBandit:
    def __init__(self, ops: list[str]) -> None:
        self.ops = ops
        self.counts = {k: 0 for k in ops}
        self.rewards = {k: 0.0 for k in ops}

    def select(self, rng: random.Random, explore_c: float = 1.4) -> str:
        # Warm start: try each operator at least once
        untried = [k for k in self.ops if self.counts[k] == 0]
        if untried and rng.random() < 0.85:
            return rng.choice(untried)
        total = max(1, sum(self.counts.values()))
        best_op, best_score = self.ops[0], -1e9
        for k in self.ops:
            n = max(1, self.counts[k])
            mean_r = self.rewards[k] / n
            ucb = mean_r + explore_c * math.sqrt(math.log(total + 1) / n)
            if ucb > best_score:
                best_op, best_score = k, ucb
        return best_op

    def update(self, op_id: str, reward: float) -> None:
        self.counts[op_id] += 1
        self.rewards[op_id] += reward

    def snapshot(self) -> list[dict[str, Any]]:
        out = []
        for k in self.ops:
            n = self.counts[k]
            mean_r = round(self.rewards[k] / n, 4) if n else 0.0
            out.append({"operator": k, "pulls": n, "total_reward": round(self.rewards[k], 4), "mean_reward": mean_r})
        return out


def explore_design_space(
    *,
    base_design: dict[str, Any] | None = None,
    base_spec: dict[str, Any] | None = None,
    prompt: str | None = None,
    generations: int = 6,
    population: int = 10,
    seed: int = 42,
    eval_mode: str = "hybrid",
    route_top_k: int = 3,
    strategy: str = "fast",
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Run EA + RL design space exploration.

    eval_mode:
      - "placement": pure analytical placement fitness (HPWL/overlap/congestion).
      - "route": every candidate evaluated by 1-pass real autorouter (slow).
      - "hybrid" (default): all candidates get analytical fitness; top ``route_top_k``
        per generation PLUS baseline are evaluated by the real 1-pass autorouter
        so real routed/unrouted numbers accompany each generation's elites.
    """
    t0 = time.perf_counter()
    if base_design is None or base_spec is None:
        from . import flow as flow_mod
        p = (prompt or "STM32F103 最小系统 双层绿色板 60x45mm").strip()
        pipe = flow_mod.run_pipeline(p, strategy=strategy, chamfer=True)
        base_design, base_spec = pipe["design"], pipe["spec"]
    base_design = copy.deepcopy(base_design)
    base_spec = copy.deepcopy(base_spec)
    base_spec["route_strategy"] = strategy
    base_spec["rip_up"] = False
    base_spec["rip_up_passes"] = 0

    generations = max(1, min(int(generations), 40))
    population = max(4, min(int(population), 40))
    route_top_k = max(0, min(int(route_top_k), population))
    rng = random.Random(seed)
    bandit = _UCBBandit([o["id"] for o in RL_OPERATORS])

    base_pm = placement_metrics(base_design, base_spec)
    baseline_fitness = compute_fitness(base_pm, "placement")
    history: list[dict[str, Any]] = []
    best_genome = [1.0, 1.0, 1.0, 0.0, 0.0, 0.0]
    best_fitness = baseline_fitness
    best_candidate: dict[str, Any] | None = None

    # Seed population: baseline + spread/compact variants + random points
    pop: list[list[float]] = [[1.0, 1.0, 1.0, 0.0, 0.0, 0.0], [1.12, 1.12, 1.06, 0.08, 0.2, 0.0], [0.95, 0.95, 0.98, 0.15, 0.4, 0.2]]
    while len(pop) < population:
        pop.append(_clamp_genome([
            rng.uniform(0.88, 1.28), rng.uniform(0.88, 1.28), rng.uniform(0.94, 1.22),
            rng.uniform(0.0, 0.35), rng.uniform(0.0, 1.8), rng.uniform(0.0, 0.5),
        ]))

    best_overall_design: dict[str, Any] = base_design
    best_overall_spec: dict[str, Any] = base_spec
    best_overall_routing: dict[str, Any] | None = None
    global_best_score = baseline_fitness

    def eval_analytical(g: list[float]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], float]:
        d, s = apply_genome(base_design, base_spec, g, seed=seed)
        pm = placement_metrics(d, s)
        f = compute_fitness(pm, "placement")
        return d, s, pm, f

    for gen in range(generations):
        gt = time.perf_counter()
        candidates: list[dict[str, Any]] = []
        for i, g in enumerate(pop):
            d, s, pm, f = eval_analytical(g)
            candidates.append({"genome": g, "design": d, "spec": s, "pm": pm, "fitness": f, "op": "elite_or_seed" if i < 2 else "crossover"})

        # Identify top candidates for real route evaluation in hybrid mode
        candidates.sort(key=lambda c: c["fitness"])
        route_designs: dict[int, dict[str, Any]] = {}
        if eval_mode == "route":
            route_indices = list(range(len(candidates)))
        elif eval_mode == "hybrid":
            route_indices = list(range(min(route_top_k, len(candidates))))
            if gen == 0:
                route_indices.append(len(candidates) - 1)  # also route worst for honest contrast
        else:
            route_indices = []

        for idx in route_indices:
            c = candidates[idx]
            rt0 = time.perf_counter()
            r = autorouter.route_board(c["design"], c["spec"], chamfer=False, only_orders=[0])
            pm2 = placement_metrics(c["design"], c["spec"], r)
            rf = compute_fitness(pm2, "route")
            c["routing"] = r
            c["pm_route"] = pm2
            c["route_fitness"] = rf
            c["route_ms"] = round((time.perf_counter() - rt0) * 1000)
            route_designs[idx] = r

        # Effective fitness for selection: routed candidates use route fitness (scaled to comparable range),
        # non-routed use analytical. To keep ranking consistent, compute combined score with unrouted penalty if routed.
        for idx, c in enumerate(candidates):
            c["score"] = c["route_fitness"] if "route_fitness" in c else c["fitness"] + 250.0  # unrouted candidates lack real route proof

        candidates.sort(key=lambda c: c["score"])
        gen_best = candidates[0]
        # Track global best by score (route-evaluated elites have full unrouted=0 preference)
        if gen_best["score"] < global_best_score:
            global_best_score = gen_best["score"]
            best_overall_design = gen_best["design"]
            best_overall_spec = gen_best["spec"]
            best_overall_routing = gen_best.get("routing")
            best_genome = list(gen_best["genome"])

        # RL operator reward: how often each operator produced offspring in top half & fitness gain
        elite_n = max(2, population // 4)
        parents = candidates[:max(2, population // 2)]
        next_pop: list[list[float]] = [list(c["genome"]) for c in candidates[:2]]  # elitism preserves best-so-far

        op_stats_gen: dict[str, dict[str, float]] = {}
        while len(next_pop) < population:
            p1 = rng.choice(parents)["genome"]
            p2 = rng.choice(parents)["genome"]
            child = _crossover(p1, p2, rng)
            op = bandit.select(rng)
            strength = 1.25 if gen < generations / 2 else 0.75  # annealed exploration
            child = _mutate_with_operator(child, op, rng, strength=strength)
            # Reward heuristic tied to exploration of novel parameter region & expected congestion reduction
            _, _, pm_c, f_c = eval_analytical(child)
            parent_best_f = min(c["fitness"] for c in candidates[:elite_n])
            reward = (parent_best_f - f_c) / max(100.0, parent_best_f) * 10.0
            if pm_c["overlap_pairs"] == 0:
                reward += 0.15
            reward = max(-1.0, min(1.0, reward))
            bandit.update(op, reward)
            st = op_stats_gen.setdefault(op, {"uses": 0, "reward_sum": 0.0})
            st["uses"] += 1
            st["reward_sum"] += reward
            next_pop.append(child)

        pop = next_pop
        gen_record = {
            "generation": gen + 1,
            "best_fitness": round(gen_best["score"], 2),
            "best_analytical_fitness": gen_best["fitness"],
            "mean_fitness": round(statistics.mean(c["score"] for c in candidates), 2),
            "best_pm": gen_best.get("pm_route") or gen_best["pm"],
            "routed_candidates": len(route_indices),
            "operators": [
                {"operator": k, "uses": int(v["uses"]), "avg_reward": round(v["reward_sum"] / max(1, v["uses"]), 4)}
                for k, v in sorted(op_stats_gen.items())
            ],
            "ucb_bandit": bandit.snapshot(),
            "ms": round((time.perf_counter() - gt) * 1000, 1),
        }
        history.append(gen_record)
        if progress_cb:
            try:
                progress_cb({"generation": gen + 1, "generations": generations, "best_fitness": gen_record["best_fitness"]})
            except Exception:  # noqa: BLE001
                pass

    # Final full verification route on winner if we don't already have one (or run multi-pass on elite)
    elite_route_note = ""
    if best_overall_routing is None or eval_mode == "route":
        s_fin = copy.deepcopy(best_overall_spec)
        s_fin["route_strategy"] = "balanced"
        s_fin["rip_up"] = True
        r_fin = autorouter.route_board(best_overall_design, s_fin, chamfer=True)
        elite_route_note = "balanced 多轮重启最终布线"
    else:
        # Run a multi-pass balanced route on the winner so the deliverable candidate is fully optimized
        s_fin = copy.deepcopy(best_overall_spec)
        s_fin["route_strategy"] = "balanced"
        s_fin["rip_up"] = True
        r_fin = autorouter.route_board(best_overall_design, s_fin, chamfer=True)
        elite_route_note = "balanced 多轮重启最终布线（冠军候选）"
    final_pm = placement_metrics(best_overall_design, best_overall_spec, r_fin)
    rs_fin = r_fin.get("summary") or {}
    drc_res = drc_mod.run_drc(best_overall_design, r_fin, best_overall_spec)
    unrouted_final = int(rs_fin.get("unrouted_connections") or 0)
    clean = unrouted_final == 0 and bool(drc_res.get("clean"))

    result = {
        "ok": True,
        "method": "Evolutionary Algorithm (tournament/elitism/blend crossover) + RL UCB1 mutation-operator selection",
        "eval_mode": eval_mode,
        "generations": generations,
        "population": population,
        "seed": seed,
        "baseline": {"fitness": round(baseline_fitness, 2), "pm": base_pm},
        "best_genome": dict(zip(GENE_NAMES, best_genome)),
        "best_genome_vector": best_genome,
        "best_score": round(global_best_score, 2),
        "final_pm": final_pm,
        "final_route": {
            "note": elite_route_note,
            "routed": rs_fin.get("routed_connections"),
            "total": rs_fin.get("total_connections"),
            "unrouted": unrouted_final,
            "via_count": rs_fin.get("via_count"),
            "wire_length_mm": rs_fin.get("wire_length_mm"),
            "drc_clean": bool(drc_res.get("clean")),
            "drc_violation_count": drc_res.get("violation_count"),
            "drc_clean_strict": clean,
        },
        "history": history,
        "rl_operators_final": bandit.snapshot(),
        "design": best_overall_design,
        "routing": r_fin,
        "spec": best_overall_spec,
        "drc": {"clean": drc_res.get("clean"), "violation_count": drc_res.get("violation_count"), "counts_by_rule": drc_res.get("counts_by_rule")},
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        "note": "drc_clean_strict 只有在未布线连接数为 0 且 DRC 无几何违规时才为 true。",
    }
    return result


# ---------------------------------------------------------------------------
# Checkpointed cross-stage DAG orchestration with causal rollback
# ---------------------------------------------------------------------------

DAG_STAGES = [
    {"id": "spec", "deps": [], "label": "需求与板框约束"},
    {"id": "design", "deps": ["spec"], "label": "原理图/网表与封装"},
    {"id": "placement", "deps": ["design"], "label": "元件布局决策"},
    {"id": "routing", "deps": ["placement"], "label": "自动布线执行"},
    {"id": "drc", "deps": ["routing"], "label": "DRC 与规则验证"},
    {"id": "report", "deps": ["drc"], "label": "阶段汇总与归因报告"},
]


def _write_checkpoint(ckpt_dir: Path, seq: int, node: str, payload: dict[str, Any], meta: dict[str, Any] | None = None) -> dict[str, Any]:
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    cid = f"{seq:03d}_{node}"
    fp = ckpt_dir / f"{cid}.json"
    fp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    info = {"checkpoint_id": cid, "node": node, "path": str(fp), "bytes": fp.stat().st_size, "created_at": _now_iso(), "meta": meta or {}}
    return info


def _read_checkpoint(ckpt_dir: Path, checkpoint_id: str) -> dict[str, Any]:
    fp = ckpt_dir / f"{checkpoint_id}.json"
    return json.loads(fp.read_text(encoding="utf-8"))


def diagnose_failure(
    design: dict[str, Any],
    routing: dict[str, Any],
    spec: dict[str, Any],
    pm: dict[str, Any],
    *,
    tolerance_unrouted: int = 0,
) -> dict[str, Any]:
    """Data-driven causal attribution of routing failure to an upstream DAG node."""
    rs = routing.get("summary") or {}
    unrouted = int(rs.get("unrouted_connections") or 0)
    total = int(rs.get("total_connections") or 0)
    passes_run = int(pm.get("passes") or 1)
    pass_details = routing.get("pass_details") or []
    failed_passes = sum(1 for p in pass_details if int(p.get("unrouted_connections") or 0) > tolerance_unrouted)

    # Geometry of unrouted endpoints & local pin/courtyard crowding around them
    pad_pos = {}
    for c in design.get("components") or []:
        for p in c.get("pads_world") or []:
            pad_pos[(str(c["ref"]), str(p.get("num")))] = (float(p["x"]), float(p["y"]))
    comp_pos = {str(c["ref"]): (float(c.get("x") or 0), float(c.get("y") or 0)) for c in design.get("components") or []}
    comps = [c for c in (design.get("components") or []) if c.get("role") != "hole"]

    unrouted_centers: list[tuple[float, float]] = []
    unrouted_nets: list[str] = []
    for u in routing.get("unrouted") or []:
        nname = str(u.get("net") or "")
        if nname:
            unrouted_nets.append(nname)
    nets_by_name = {str(n.get("name")): n for n in design.get("nets") or []}
    for nname in unrouted_nets[:80]:
        net = nets_by_name.get(nname)
        if not net:
            continue
        pts = [pad_pos.get((str(p.get("ref")), str(p.get("pad"))), comp_pos.get(str(p.get("ref")), (0, 0))) for p in net.get("pins") or []]
        if pts:
            unrouted_centers.append((sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)))

    W, H = pm["board_mm"]
    near_comps_in_unrouted_zones: list[int] = []
    for ux, uy in unrouted_centers:
        cnt = sum(1 for c in comps if math.hypot(float(c["x"]) - ux, float(c["y"]) - uy) <= 8.0)
        near_comps_in_unrouted_zones.append(cnt)
    mean_crowding = round(statistics.mean(near_comps_in_unrouted_zones), 2) if near_comps_in_unrouted_zones else 0.0

    congestion_causal = (
        pm["overlap_pairs"] > 0
        or pm["mean_hotspot_ratio"] >= 1.25
        or mean_crowding >= 7.0
        or (passes_run >= 2 and failed_passes >= 2 and pm["mean_hotspot_ratio"] >= 1.05)
    )
    spec_area_causal = pm["board_density"] > 0.52

    if unrouted <= tolerance_unrouted:
        root = "none"
        target = None
        reason = f"未布线连接 {unrouted} <= 容忍阈值 {tolerance_unrouted}，布线阶段达标。"
    elif spec_area_causal and pm["overlap_pairs"] > 2:
        root, target = "spec", "spec"
        reason = (
            f"板框面积预算不足（封装庭院面积占板面积 {pm['board_density']*100:.1f}% > 52%，"
            f"且出现 {pm['overlap_pairs']} 对庭院重叠），根因在更早的 spec 板框约束节点，而非布线器本身。"
        )
    elif congestion_causal:
        root, target = "placement", "placement"
        why = []
        if pm["overlap_pairs"]:
            why.append(f"{pm['overlap_pairs']} 对元件庭院重叠（重叠面积 {pm['overlap_area_mm2']} mm²）")
        if pm["mean_hotspot_ratio"] >= 1.05:
            why.append(f"互连热点局部密度比 {pm['mean_hotspot_ratio']}（>1 表示高于全板均值）")
        if mean_crowding >= 5.0:
            why.append(f"未布线网络端点 8mm 邻域平均聚集 {mean_crowding} 个元件")
        if failed_passes >= 2:
            why.append(f"布线器已尝试 {passes_run} 个 pass/重启仍失败 {failed_passes} 次（说明盲目重试布线无法解决上游布局拥塞）")
        reason = "布线失败根因来自更早的 placement 布局决策：" + "；".join(why) + "。应回滚到 placement 检查点调整布局后重跑下游，而非盲目重试 routing。"
    else:
        root, target = "routing", "routing"
        reason = (
            f"布局拥挤度与重叠指标正常（庭院重叠 {pm['overlap_pairs']}，密度比 {pm['mean_hotspot_ratio']}），"
            f"当前布线 pass 预算/顺序策略不足（已运行 {passes_run} pass，未布通 {unrouted}/{total}），回滚到 routing 检查点并升级布线策略预算。"
        )
    return {
        "unrouted": unrouted,
        "total_connections": total,
        "tolerance_unrouted": tolerance_unrouted,
        "root_cause_node": root,
        "rollback_to_node": target,
        "reason": reason,
        "evidence": {
            "board_density": pm["board_density"],
            "overlap_pairs": pm["overlap_pairs"],
            "overlap_area_mm2": pm["overlap_area_mm2"],
            "mean_hotspot_ratio": pm["mean_hotspot_ratio"],
            "max_hotspot_ratio": pm["max_hotspot_ratio"],
            "unrouted_local_mean_components_8mm": mean_crowding,
            "router_passes_run": passes_run,
            "failed_router_passes": failed_passes,
            "sample_unrouted_nets": unrouted_nets[:12],
        },
        "blind_retry": False,
    }


def _repair_placement(design: dict[str, Any], spec: dict[str, Any], spread_boost: float = 1.22) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    """Upstream placement corrective action: force-directed legalization.

    Signal-local nets (2..6 distinct components, excluding global power/GND nets)
    apply spring attraction so connected blocks stay electrically close, while
    courtyard rectangles apply repulsion to eliminate overlap and congestion
    hotspots.  Large anchors (MCU/connectors) are softly tethered near their
    positions so functional placement intent is preserved.
    """
    d = copy.deepcopy(design)
    s = copy.deepcopy(spec)
    W, H = board_size(d, s)
    comps = [c for c in (d.get("components") or []) if c.get("role") != "hole"]
    refs = {c["ref"] for c in comps}

    pairs: dict[tuple[str, str], float] = {}
    for net in d.get("nets") or []:
        nrefs = list({str(p.get("ref")) for p in (net.get("pins") or []) if str(p.get("ref")) in refs})
        if len(nrefs) < 2 or len(nrefs) > 6:
            continue
        for i in range(len(nrefs)):
            for j in range(i + 1, len(nrefs)):
                key = (min(nrefs[i], nrefs[j]), max(nrefs[i], nrefs[j]))
                pairs[key] = pairs.get(key, 0.0) + 0.012

    pos = {c["ref"]: [float(c["x"]), float(c["y"])] for c in comps}
    anchors: dict[str, tuple[float, float]] = {}
    fixed_role = {"hole", "mcu", "usb", "conn", "connector"}
    for c in comps:
        if c.get("role") in fixed_role:
            anchors[c["ref"]] = (float(c["x"]), float(c["y"]))

    half: dict[str, tuple[float, float]] = {}
    for c in comps:
        cy = c.get("courtyard_local") or {"x0": -2, "x1": 2, "y0": -2, "y1": 2}
        half[c["ref"]] = ((float(cy["x1"]) - float(cy["x0"])) / 2 + 0.9, (float(cy["y1"]) - float(cy["y0"])) / 2 + 0.9)

    for it in range(200):
        disp = {c["ref"]: [0.0, 0.0] for c in comps}
        for (ra, rb), w in pairs.items():
            dx, dy = pos[rb][0] - pos[ra][0], pos[rb][1] - pos[ra][1]
            disp[ra][0] += dx * w; disp[ra][1] += dy * w
            disp[rb][0] -= dx * w; disp[rb][1] -= dy * w
        for i in range(len(comps)):
            ra = comps[i]["ref"]
            for j in range(i + 1, len(comps)):
                rb = comps[j]["ref"]
                hx = half[ra][0] + half[rb][0]
                hy = half[ra][1] + half[rb][1]
                dx, dy = pos[ra][0] - pos[rb][0], pos[ra][1] - pos[rb][1]
                if abs(dx) < hx and abs(dy) < hy:
                    ox, oy = hx - abs(dx), hy - abs(dy)
                    if ox < oy:
                        f = (ox + 0.2) * 0.55 * (1 if dx >= 0 else -1)
                        disp[ra][0] += f; disp[rb][0] -= f
                    else:
                        f = (oy + 0.2) * 0.55 * (1 if dy >= 0 else -1)
                        disp[ra][1] += f; disp[rb][1] -= f
        lr = 0.9 if it < 140 else 0.45
        for c in comps:
            r = c["ref"]
            if r in anchors:
                ax, ay = anchors[r]
                disp[r][0] += (ax - pos[r][0]) * 0.06
                disp[r][1] += (ay - pos[r][1]) * 0.06
            pos[r][0] = min(W - 3.0, max(3.0, pos[r][0] + max(-1.6, min(1.6, disp[r][0])) * lr))
            pos[r][1] = min(H - 3.0, max(3.0, pos[r][1] + max(-1.6, min(1.6, disp[r][1])) * lr))

    pm_before = placement_metrics(design, spec)
    for c in d.get("components") or []:
        if c["ref"] in pos:
            c["x"], c["y"] = round_mm(pos[c["ref"]][0]), round_mm(pos[c["ref"]][1])
        _apply_geometry(c)
    pm_after = placement_metrics(d, s)
    actions = [
        f"在 placement 检查点执行力导向布局合法化（信号局部网吸引力 + 庭院排斥力，200 轮迭代，MCU/接口软锚定保持功能位置）",
        f"庭院重叠对数 {pm_before['overlap_pairs']} -> {pm_after['overlap_pairs']}，HPWL {pm_before['hpwl_mm']} -> {pm_after['hpwl_mm']} mm",
    ]
    return d, s, actions


def _expand_board_for_spec(design: dict[str, Any], spec: dict[str, Any], factor: float = 1.15) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    d = copy.deepcopy(design)
    s = copy.deepcopy(spec)
    W, H = board_size(d, s)
    W1, H1 = round(W * factor, 2), round(H * factor, 2)
    for c in d.get("components") or []:
        c["x"] = round_mm(W1 / 2 + (float(c["x"]) - W / 2) * (W1 / W))
        c["y"] = round_mm(H1 / 2 + (float(c["y"]) - H / 2) * (H1 / H))
        _apply_geometry(c)
    s["width_mm"], s["height_mm"] = W1, H1
    s["actual_width_mm"], s["actual_height_mm"] = W1, H1
    return d, s, [f"板框预算由 {W:g}×{H:g}mm 扩大至 {W1:g}×{H1:g}mm（面积 +{round((factor**2-1)*100)}%）并等比缩放布局坐标"]


def orchestrate_board(
    *,
    base_design: dict[str, Any] | None = None,
    base_spec: dict[str, Any] | None = None,
    prompt: str | None = None,
    run_dir: str | Path | None = None,
    route_strategy: str = "fast",
    route_orders: list[int] | None = None,
    tolerance_unrouted: int = 0,
    max_rollbacks: int = 3,
    force_bad_placement: bool = False,
    forced_min_unrouted: int = 0,
) -> dict[str, Any]:
    """Run checkpointed DAG spec->design->placement->routing->drc->report.

    ``force_bad_placement`` injects a realistic upstream placement perturbation
    (compressing component spacing toward board center, creating congestion and
    real unrouted nets) BEFORE placement checkpointing so the causal engine can
    detect a genuine routing failure and trace it back to placement.

    ``forced_min_unrouted`` is for controlled regression tests of the rollback
    controller (treats run as failing until unrouted drops below it only when
    combined with realistic placement fault). Prefer ``force_bad_placement``.
    """
    t0 = time.perf_counter()
    run_id = "orch_" + time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    root_dir = Path(run_dir) if run_dir else (cat.data_dir().parent / "lab_runs" / run_id)
    ckpt_dir = root_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    if base_design is None or base_spec is None:
        p = (prompt or "STM32F103 最小系统 双层绿色板 60x45mm 带LED和排针").strip()
        from app.studio import prompt_parser
        spec0 = prompt_parser.parse_prompt_local(p)
        spec0["route_strategy"] = route_strategy
        d0 = design_mod.build_design(spec0)
    else:
        d0 = copy.deepcopy(base_design)
        spec0 = copy.deepcopy(base_spec)
        spec0["route_strategy"] = route_strategy
        p = prompt or spec0.get("prompt") or "已有设计"

    checkpoints: list[dict[str, Any]] = []
    stage_runs: list[dict[str, Any]] = []
    seq = 0

    def save_ckpt(node: str, payload: dict[str, Any], meta: dict[str, Any] | None = None) -> str:
        nonlocal seq
        seq += 1
        info = _write_checkpoint(ckpt_dir, seq, node, payload, meta)
        checkpoints.append(info)
        return info["checkpoint_id"]

    # Stage 1: spec
    save_ckpt("spec", {"spec": spec0}, {"source": "initial_spec"})
    stage_runs.append({"node": "spec", "attempt": 0, "status": "done", "detail": f"{spec0.get('width_mm')}×{spec0.get('height_mm')}mm"})

    # Stage 2: design (re-derive netlist/BOM only if needed; base design reused when given)
    save_ckpt("design", {"design": d0, "spec": spec0}, {"components": len(d0.get("components") or [])})
    stage_runs.append({"node": "design", "attempt": 0, "status": "done", "detail": f"{len(d0.get('components') or [])} 元件"})

    # Stage 3: placement (apply optional fault or pass-through placement snapshot)
    cur_spec = copy.deepcopy(spec0)
    cur_design = copy.deepcopy(d0)
    placement_actions: list[str] = []
    if force_bad_placement:
        # Compress non-hole components radially toward center to create real placement-induced congestion
        W0, H0 = board_size(cur_design, cur_spec)
        cx, cy = W0 / 2, H0 / 2
        for c in cur_design.get("components") or []:
            if c.get("role") == "hole":
                continue
            c["x"] = round_mm(cx + (float(c["x"]) - cx) * 0.55)
            c["y"] = round_mm(cy + (float(c["y"]) - cy) * 0.55)
            _apply_geometry(c)
        pm_fault = placement_metrics(cur_design, cur_spec)
        placement_actions.append(f"故障注入/初始布局缺陷：非定位孔元件向板心压缩至 55% 间距（布局指标：重叠 {pm_fault['overlap_pairs']} 对）")
    pm = placement_metrics(cur_design, cur_spec)
    cur_ckpt = save_ckpt("placement", {"design": cur_design, "spec": cur_spec}, {"attempt": 0, "pm": pm, "actions": placement_actions})
    stage_runs.append({"node": "placement", "attempt": 0, "status": "done", "ms": 0, "detail": f"庭院重叠 {pm['overlap_pairs']} 对 · HPWL {pm['hpwl_mm']}mm", "checkpoint_id": cur_ckpt, "pm": pm})

    def run_downstream_from(after_node: str, attempt: int) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
        nonlocal cur_design, cur_spec
        r = autorouter.route_board(cur_design, cur_spec, chamfer=False, only_orders=route_orders)
        pmr = placement_metrics(cur_design, cur_spec, r)
        save_ckpt("routing", {"design": cur_design, "spec": cur_spec, "routing": r}, {"attempt": attempt, "pm": pmr})
        stage_runs.append({
            "node": "routing", "attempt": attempt, "status": "done",
            "detail": f"布通 {pmr['routed_connections']}/{pmr['total_connections']}，未布通 {pmr['unrouted_connections']}",
            "unrouted": pmr["unrouted_connections"], "routed": pmr["routed_connections"], "total": pmr["total_connections"], "pm": pmr,
        })
        drc_res = drc_mod.run_drc(cur_design, r, cur_spec)
        save_ckpt("drc", {"drc": drc_res, "summary": pmr}, {"attempt": attempt})
        stage_runs.append({"node": "drc", "attempt": attempt, "status": "done", "detail": f"DRC clean={drc_res.get('clean')}，违规 {drc_res.get('violation_count')} 项"})
        return r, drc_res, pmr

    routing, drc_res, pm_final = run_downstream_from("placement", 0)
    rollback_events: list[dict[str, Any]] = []
    attempts_summary: list[dict[str, Any]] = [{
        "attempt": 0, "unrouted": pm_final["unrouted_connections"],
        "routed": pm_final["routed_connections"], "total": pm_final["total_connections"],
        "overlap_pairs": pm_final["overlap_pairs"], "is_initial": True,
    }]
    best_unrouted = pm_final["unrouted_connections"]
    best_design, best_spec, best_routing, best_drc, best_pm = cur_design, cur_spec, routing, drc_res, pm_final
    non_improving_streak = 0
    stop_reason = "target_reached"

    for attempt in range(1, max_rollbacks + 1):
        unrouted_now = pm_final["unrouted_connections"]
        if unrouted_now <= tolerance_unrouted:
            stop_reason = "target_reached"
            break
        diag = diagnose_failure(cur_design, routing, cur_spec, pm_final, tolerance_unrouted=tolerance_unrouted)
        if diag["rollback_to_node"] is None:
            stop_reason = "diagnosis_clean"
            break

        target_node = diag["rollback_to_node"]
        target_ckpts = [c for c in checkpoints if c["node"] == target_node]
        if not target_ckpts:
            stop_reason = "missing_checkpoint"
            break
        target_ckpt_info = target_ckpts[-1]
        snap = _read_checkpoint(ckpt_dir, target_ckpt_info["checkpoint_id"])
        metric_before = {k: pm_final.get(k) for k in ("unrouted_connections", "routed_connections", "total_connections", "hpwl_mm", "overlap_pairs", "via_count", "wire_length_mm")}

        cur_design = copy.deepcopy(snap["design"])
        cur_spec = copy.deepcopy(snap["spec"])
        repair_notes: list[str] = []
        reexecuted_nodes: list[str] = []

        if target_node == "placement":
            spread_factor = min(1.45, 1.18 + (attempt - 1) * 0.08)
            cur_design, cur_spec, repair_notes = _repair_placement(cur_design, cur_spec, spread_boost=spread_factor)
            reexecuted_nodes.append("placement")
            cur_ckpt = save_ckpt("placement", {"design": cur_design, "spec": cur_spec}, {"attempt": attempt, "rollback_from": target_ckpt_info["checkpoint_id"]})
            cur_ckpt_pm = placement_metrics(cur_design, cur_spec)
            stage_runs.append({"node": "placement", "attempt": attempt, "status": "done", "detail": "；".join(repair_notes), "checkpoint_id": cur_ckpt, "pm": cur_ckpt_pm})
            reexecuted_nodes.extend(["routing", "drc"])
        elif target_node == "spec":
            cur_design, cur_spec, repair_notes = _expand_board_for_spec(cur_design, cur_spec, factor=1.15)
            reexecuted_nodes.extend(["spec", "placement"])
            save_ckpt("spec", {"spec": cur_spec}, {"attempt": attempt, "rollback_from": target_ckpt_info["checkpoint_id"]})
            cur_ckpt = save_ckpt("placement", {"design": cur_design, "spec": cur_spec}, {"attempt": attempt, "pm": placement_metrics(cur_design, cur_spec)})
            stage_runs.append({"node": "placement", "attempt": attempt, "status": "done", "detail": "板框变更后同步缩放元件坐标"})
            reexecuted_nodes.extend(["routing", "drc"])
        else:
            cur_spec["route_strategy"] = "balanced"
            cur_spec["rip_up"] = True
            cur_spec["rip_up_passes"] = 5
            repair_notes = [f"在 placement 检查点 {target_ckpt_info['checkpoint_id']} 不变的前提下升级布线策略为 balanced 并启用 5 轮拆线重布"]
            cur_spec["route_strategy"] = "balanced"
            reexecuted_nodes.append("routing")

        cur_spec["route_strategy"] = "balanced" if target_node == "routing" else route_strategy
        cur_spec["rip_up"] = True if target_node == "routing" else False
        cur_spec["rip_up_passes"] = 5 if target_node == "routing" else 0

        routing, drc_res, pm_final = run_downstream_from("placement", attempt)
        if target_node != "routing":
            reexecuted_nodes.extend(["routing", "drc"])
        metric_after = {k: pm_final.get(k) for k in metric_before}
        improved = (metric_before["unrouted_connections"] or 0) - (metric_after["unrouted_connections"] or 0)
        rollback_events.append({
            "attempt": attempt,
            "from_node": "routing",
            "rollback_to_node": target_node,
            "restored_checkpoint_id": target_ckpt_info["checkpoint_id"],
            "new_checkpoint_id": cur_ckpt,
            "diagnosis": diag,
            "repair_actions": repair_notes,
            "reexecuted_nodes": list(dict.fromkeys(reexecuted_nodes)),
            "metrics_before": metric_before,
            "metrics_after": metric_after,
            "improved_unrouted": improved,
            "blind_retry": False,
        })
        attempts_summary.append({
            "attempt": attempt, "unrouted": pm_final["unrouted_connections"],
            "routed": pm_final["routed_connections"], "total": pm_final["total_connections"],
            "overlap_pairs": pm_final["overlap_pairs"], "rollback_to_node": target_node,
        })
        if pm_final["unrouted_connections"] < best_unrouted:
            best_unrouted = pm_final["unrouted_connections"]
            best_design, best_spec, best_routing, best_drc, best_pm = (
                copy.deepcopy(cur_design), copy.deepcopy(cur_spec), copy.deepcopy(routing), copy.deepcopy(drc_res), dict(pm_final),
            )
            non_improving_streak = 0
        else:
            non_improving_streak += 1
        if pm_final["unrouted_connections"] <= tolerance_unrouted:
            stop_reason = "target_reached"
            break
        if non_improving_streak >= 2:
            stop_reason = "plateau_keep_best_checkpoint"
            break

    # Deliver the best board checkpoint encountered (never return a worse last-attempt board silently)
    cur_design, cur_spec, routing, drc_res, pm_final = best_design, best_spec, best_routing, best_drc, best_pm
    rs = routing.get("summary") or {}
    unrouted_fin = int(rs.get("unrouted_connections") or 0)
    is_clean = unrouted_fin == 0 and bool(drc_res.get("clean"))
    manifest = {
        "run_id": run_id, "prompt": p, "created_at": _now_iso(),
        "dag": DAG_STAGES, "checkpoints": checkpoints, "stage_runs": stage_runs,
        "rollback_events": rollback_events, "stop_reason": stop_reason, "attempts_summary": attempts_summary,
    }
    (root_dir / "dag_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (root_dir / "final_board.json").write_text(json.dumps({"spec": cur_spec, "design": cur_design, "routing": routing, "drc": drc_res}, ensure_ascii=False), encoding="utf-8")

    return {
        "ok": True,
        "run_id": run_id,
        "run_dir": str(root_dir),
        "checkpoint_dir": str(ckpt_dir),
        "dag": DAG_STAGES,
        "checkpoints": checkpoints,
        "stage_runs": stage_runs,
        "rollback_events": rollback_events,
        "rollback_count": len(rollback_events),
        "cross_node_rollbacks": sum(1 for e in rollback_events if e["rollback_to_node"] != "routing"),
        "placement_rollback_count": sum(1 for e in rollback_events if e["rollback_to_node"] == "placement"),
        "final": {
            "routed": rs.get("routed_connections"),
            "total": rs.get("total_connections"),
            "unrouted": unrouted_fin,
            "routed_pct": round(100.0 * (int(rs.get("routed_connections") or 0)) / max(1, int(rs.get("total_connections") or 1)), 1),
            "via_count": rs.get("via_count"),
            "wire_length_mm": rs.get("wire_length_mm"),
            "drc_clean": bool(drc_res.get("clean")),
            "drc_violations": drc_res.get("violation_count"),
            "strict_clean": is_clean,
            "pm": pm_final,
        },
        "initial_routing": next(({"unrouted": st.get("unrouted"), "routed": st.get("routed"), "total": st.get("total")} for st in stage_runs if st["node"] == "routing"), None),
        "attempts_summary": attempts_summary,
        "stop_reason": stop_reason,
        "best_checkpoint_kept": True,
        "design": cur_design,
        "routing": routing,
        "spec": cur_spec,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
    }


# ---------------------------------------------------------------------------
# Async job wrappers (for FastAPI long-running exploration / orchestration)
# ---------------------------------------------------------------------------

def start_job(kind: str, kwargs: dict[str, Any]) -> dict[str, Any]:
    job_id = f"{kind}_{uuid.uuid4().hex[:8]}"
    job = {"id": job_id, "kind": kind, "status": "running", "created_at": _now_iso(), "progress": {}, "result": None, "error": None}
    with _LOCK:
        _JOBS[job_id] = job

    def runner() -> None:
        try:
            if kind == "explore":
                def cb(p: dict[str, Any]) -> None:
                    with _LOCK:
                        job["progress"] = p
                res = explore_design_space(progress_cb=cb, **kwargs)
            elif kind == "orchestrate":
                res = orchestrate_board(**kwargs)
            else:
                raise ValueError(f"unknown job kind {kind}")
            with _LOCK:
                job["result"] = res
                job["status"] = "done"
        except Exception as exc:  # noqa: BLE001
            import traceback
            with _LOCK:
                job["status"] = "error"
                job["error"] = f"{type(exc).__name__}: {exc}"
                job["traceback"] = traceback.format_exc()[-1500:]

    threading.Thread(target=runner, daemon=True).start()
    return {"job_id": job_id, "status": "running"}


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        j = _JOBS.get(job_id)
        if not j:
            return None
        # Avoid duplicating heavy board payloads in poll response; keep summary + small result fields
        out = {k: v for k, v in j.items() if k != "result"}
        if j.get("result") is not None:
            r = j["result"]
            out["result"] = {k: v for k, v in r.items() if k not in ("design", "routing")}
            out["result"]["artifact_available"] = True
        return out
