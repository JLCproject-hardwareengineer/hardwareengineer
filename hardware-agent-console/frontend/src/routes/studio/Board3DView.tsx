import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

import { cn } from "@/lib/utils";

import type { Dict } from "./studioApi";

type ViewId = "iso" | "top" | "front" | "bottom";

interface Toggles {
  components: boolean;
  traces: boolean;
  pads: boolean;
  vias: boolean;
  labels: boolean;
  autoRotate: boolean;
}

const DEFAULT_TOGGLES: Toggles = {
  components: true,
  traces: true,
  pads: true,
  vias: true,
  labels: true,
  autoRotate: false,
};

const VIEW_LABELS: { id: ViewId; label: string }[] = [
  { id: "iso", label: "轴测" },
  { id: "top", label: "俯视" },
  { id: "front", label: "侧视" },
  { id: "bottom", label: "底视" },
];

const COPPER_TOP = 0xe8824f;
const COPPER_BOTTOM = 0x58a8dd;
const PAD_TOP = 0xe6c067;
const PAD_BOTTOM = 0xa8843f;
const VIA_COLOR = 0xdcb45c;

interface PadInfo {
  x: number;
  y: number;
  w: number;
  h: number;
  layer?: string;
}

interface TraceInfo {
  layer?: string;
  width?: number;
  points?: number[][];
}

interface BuiltBoard {
  root: THREE.Group;
  groups: Record<string, THREE.Group>;
  dispose: () => void;
}

function pushQuad(pos: number[], ax: number, ay: number, bx: number, by: number, cx: number, cy: number, dx: number, dy: number, z: number, W: number, H: number): void {
  const x0 = ax - W / 2;
  const z0 = ay - H / 2;
  const x1 = bx - W / 2;
  const z1 = by - H / 2;
  const x2 = cx - W / 2;
  const z2 = cy - H / 2;
  const x3 = dx - W / 2;
  const z3 = dy - H / 2;
  pos.push(
    x0, z, z0, x2, z, z2, x1, z, z1,
    x0, z, z0, x3, z, z3, x2, z, z2,
  );
}

function geometryFromPositions(pos: number[]): THREE.BufferGeometry | null {
  if (!pos.length) return null;
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.computeVertexNormals();
  return g;
}

function buildPadsGeometry(pads: PadInfo[], z: number, W: number, H: number): THREE.BufferGeometry | null {
  const pos: number[] = [];
  for (const p of pads) {
    const x0 = p.x - p.w / 2;
    const x1 = p.x + p.w / 2;
    const y0 = p.y - p.h / 2;
    const y1 = p.y + p.h / 2;
    pushQuad(pos, x0, y0, x1, y0, x1, y1, x0, y1, z, W, H);
  }
  return geometryFromPositions(pos);
}

function buildTracesGeometry(traces: TraceInfo[], layer: "top" | "bottom", z: number, W: number, H: number): THREE.BufferGeometry | null {
  const pos: number[] = [];
  for (const tr of traces) {
    if ((tr.layer || "top") !== layer) continue;
    const pts = (tr.points || []).map((p) => [Number(p[0]), Number(p[1])] as [number, number]);
    const hw = Math.max(0.09, (Number(tr.width) || 0.2) / 2);
    for (let i = 0; i + 1 < pts.length; i++) {
      const [x1, y1] = pts[i];
      const [x2, y2] = pts[i + 1];
      const dx = x2 - x1;
      const dy = y2 - y1;
      const len = Math.hypot(dx, dy);
      if (len < 1e-6) continue;
      const nx = (-dy / len) * hw;
      const ny = (dx / len) * hw;
      pushQuad(pos, x1 + nx, y1 + ny, x2 + nx, y2 + ny, x2 - nx, y2 - ny, x1 - nx, y1 - ny, z, W, H);
    }
  }
  return geometryFromPositions(pos);
}

function makeLabelSprite(text: string): THREE.Sprite {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 64;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.clearRect(0, 0, 128, 64);
    ctx.font = "600 40px 'JetBrains Mono', Consolas, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineWidth = 9;
    ctx.strokeStyle = "rgba(250,248,242,0.94)";
    ctx.strokeText(text, 64, 34);
    ctx.fillStyle = "#18211e";
    ctx.fillText(text, 64, 34);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false });
  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(3.6, 1.8, 1);
  sprite.renderOrder = 5;
  return sprite;
}

function disposeMaterial(mat: THREE.Material): void {
  const anyMat = mat as unknown as { map?: { dispose?: () => void } };
  if (anyMat.map?.dispose) anyMat.map.dispose();
  mat.dispose();
}

function buildBoard(scene: Dict, W: number, H: number, T: number): BuiltBoard {
  const root = new THREE.Group();
  const mk = (name: string) => {
    const g = new THREE.Group();
    g.name = name;
    root.add(g);
    return g;
  };
  const groups: Record<string, THREE.Group> = {
    board: mk("board"),
    pads: mk("pads"),
    traces: mk("traces"),
    vias: mk("vias"),
    components: mk("components"),
    holes: mk("holes"),
    labels: mk("labels"),
  };

  const board = scene.board || {};
  const maskColor = new THREE.Color(String(board.solder_mask_hex || "#1f6b43"));
  const finishColor = new THREE.Color(String(board.finish_hex || "#c7ccd1"));

  // --- substrate -----------------------------------------------------------
  const substrateGeo = new THREE.BoxGeometry(W, T, H);
  const substrateMat = new THREE.MeshStandardMaterial({ color: maskColor, roughness: 0.52, metalness: 0.12 });
  const substrate = new THREE.Mesh(substrateGeo, substrateMat);
  substrate.position.set(0, T / 2, 0);
  substrate.castShadow = true;
  substrate.receiveShadow = true;
  substrate.name = "substrate";
  groups.board.add(substrate);

  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(substrateGeo),
    new THREE.LineBasicMaterial({ color: 0x0d1310, transparent: true, opacity: 0.4 }),
  );
  edges.position.copy(substrate.position);
  groups.board.add(edges);

  // thin finish rim to suggest surface finish (ENIG gold vs HASL silver)
  const rimMat = new THREE.MeshStandardMaterial({ color: finishColor, metalness: 0.75, roughness: 0.35 });
  const rimH = 0.06;
  const rimSpecs: [number, number, number, number][] = [
    [W + 0.06, rimH, 0.16, 0],
    [W + 0.06, rimH, 0.16, H],
  ];
  for (const [w, h, d, yPos] of rimSpecs) {
    const rim = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), rimMat);
    rim.position.set(0, T + 0.01, yPos - H / 2);
    groups.board.add(rim);
  }

  // --- pads ---------------------------------------------------------------
  const topPads: PadInfo[] = [];
  const bottomPads: PadInfo[] = [];
  for (const comp of scene.components || []) {
    for (const pad of comp.pads || []) {
      const info: PadInfo = { x: Number(pad.x), y: Number(pad.y), w: Number(pad.w) || 0.3, h: Number(pad.h) || 0.3, layer: pad.layer };
      if (pad.layer === "bottom") bottomPads.push(info);
      else topPads.push(info);
    }
  }
  const topPadGeo = buildPadsGeometry(topPads, T + 0.02, W, H);
  if (topPadGeo) {
    const m = new THREE.Mesh(topPadGeo, new THREE.MeshStandardMaterial({ color: PAD_TOP, metalness: 0.85, roughness: 0.3, side: THREE.DoubleSide }));
    m.receiveShadow = true;
    groups.pads.add(m);
  }
  const bottomPadGeo = buildPadsGeometry(bottomPads, -0.02, W, H);
  if (bottomPadGeo) {
    const m = new THREE.Mesh(bottomPadGeo, new THREE.MeshStandardMaterial({ color: PAD_BOTTOM, metalness: 0.8, roughness: 0.38, side: THREE.DoubleSide }));
    groups.pads.add(m);
  }

  // --- traces ---------------------------------------------------------------
  const traces: TraceInfo[] = scene.traces || [];
  const topTraceGeo = buildTracesGeometry(traces, "top", T + 0.055, W, H);
  if (topTraceGeo) {
    const m = new THREE.Mesh(
      topTraceGeo,
      new THREE.MeshStandardMaterial({ color: COPPER_TOP, metalness: 0.45, roughness: 0.4, emissive: new THREE.Color(COPPER_TOP), emissiveIntensity: 0.12, side: THREE.DoubleSide }),
    );
    groups.traces.add(m);
  }
  const bottomTraceGeo = buildTracesGeometry(traces, "bottom", -0.055, W, H);
  if (bottomTraceGeo) {
    const m = new THREE.Mesh(
      bottomTraceGeo,
      new THREE.MeshStandardMaterial({ color: COPPER_BOTTOM, metalness: 0.4, roughness: 0.42, emissive: new THREE.Color(COPPER_BOTTOM), emissiveIntensity: 0.14, side: THREE.DoubleSide }),
    );
    groups.traces.add(m);
  }

  // --- vias -----------------------------------------------------------------
  const viaMatOuter = new THREE.MeshStandardMaterial({ color: VIA_COLOR, metalness: 0.85, roughness: 0.3 });
  const viaMatHole = new THREE.MeshStandardMaterial({ color: 0x0c100f, metalness: 0.2, roughness: 0.8 });
  for (const v of scene.vias || []) {
    const d = Number(v.diameter) || 0.6;
    const dr = Number(v.drill) || 0.3;
    const outer = new THREE.Mesh(new THREE.CylinderGeometry(d / 2, d / 2, T + 0.11, 12), viaMatOuter);
    outer.position.set(Number(v.x) - W / 2, T / 2, Number(v.y) - H / 2);
    groups.vias.add(outer);
    const hole = new THREE.Mesh(new THREE.CylinderGeometry(dr / 2, dr / 2, T + 0.14, 10), viaMatHole);
    hole.position.copy(outer.position);
    groups.vias.add(hole);
  }

  // --- mounting holes -------------------------------------------------------
  for (const hole of scene.holes || []) {
    const hx = Number(hole.x) - W / 2;
    const hz = Number(hole.y) - H / 2;
    const pd = Number(hole.pad_d) || 5.6;
    const d = Number(hole.d) || 3.2;
    const ring = new THREE.Mesh(new THREE.CylinderGeometry(pd / 2, pd / 2, T + 0.06, 28), new THREE.MeshStandardMaterial({ color: 0xd8b25a, metalness: 0.85, roughness: 0.32 }));
    ring.position.set(hx, T / 2, hz);
    groups.holes.add(ring);
    const drill = new THREE.Mesh(new THREE.CylinderGeometry(d / 2, d / 2, T + 0.3, 24), new THREE.MeshStandardMaterial({ color: 0x0a0e0d, roughness: 0.9 }));
    drill.position.set(hx, T / 2, hz);
    groups.holes.add(drill);
  }

  // --- component bodies --------------------------------------------------------
  const bodyCache = new Map<string, THREE.MeshStandardMaterial>();
  const matFor = (hex: string) => {
    const key = hex || "#202326";
    let m = bodyCache.get(key);
    if (!m) {
      m = new THREE.MeshStandardMaterial({ color: new THREE.Color(key), roughness: 0.5, metalness: 0.15 });
      bodyCache.set(key, m);
    }
    return m;
  };
  const pinMat = new THREE.MeshStandardMaterial({ color: 0xd9b45c, metalness: 0.85, roughness: 0.3 });

  for (const comp of scene.components || []) {
    const body = comp.body || {};
    const bx = Number(body.x) - W / 2;
    const bz = Number(body.y) - H / 2;
    const bw = Math.max(0.2, Number(body.w) || 0.5);
    const bd = Math.max(0.2, Number(body.d) || 0.5);
    const bh = Math.max(0.12, Number(body.h) || 0.6);
    const btype = String(body.type || "block");
    const role = String(comp.role || "");
    let mesh: THREE.Mesh;
    if (btype === "can") {
      mesh = new THREE.Mesh(new THREE.CylinderGeometry(Math.min(bw, bd) / 2, Math.min(bw, bd) / 2, bh, 22), matFor(body.color));
      mesh.position.set(bx, T + bh / 2, bz);
    } else if (btype === "header" || role.startsWith("header")) {
      const plateH = Math.min(bh, 2.5);
      mesh = new THREE.Mesh(new THREE.BoxGeometry(bw, plateH, bd), matFor(body.color || "#1b1e20"));
      mesh.position.set(bx, T + plateH / 2, bz);
      for (const pad of comp.pads || []) {
        if (Number(pad.drill) > 0) {
          const pin = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.3, Math.max(bh, 2.6), 8), pinMat);
          pin.position.set(Number(pad.x) - W / 2, T + Math.max(bh, 2.6) / 2, Number(pad.y) - H / 2);
          pin.castShadow = true;
          groups.components.add(pin);
        }
      }
    } else {
      mesh = new THREE.Mesh(new THREE.BoxGeometry(bw, bh, bd), matFor(body.color));
      mesh.position.set(bx, T + bh / 2, bz);
    }
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    groups.components.add(mesh);

    if (!role.startsWith("header") && comp.ref) {
      const label = makeLabelSprite(String(comp.ref));
      label.position.set(bx, T + bh + 1.35, bz);
      groups.labels.add(label);
    }
  }

  const built: BuiltBoard = {
    root,
    groups,
    dispose: () => {
      root.traverse((obj) => {
        const mesh = obj as THREE.Mesh;
        if (mesh.geometry) mesh.geometry.dispose();
        const mat = (obj as unknown as { material?: THREE.Material | THREE.Material[] }).material;
        if (Array.isArray(mat)) mat.forEach(disposeMaterial);
        else if (mat) disposeMaterial(mat);
      });
      root.removeFromParent();
    },
  };
  return built;
}

export function Board3DView({ scene }: { scene: Dict }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [toggles, setToggles] = useState<Toggles>(DEFAULT_TOGGLES);
  const [view, setView] = useState<ViewId>("iso");
  const [error, setError] = useState<string | null>(null);
  const togglesRef = useRef<Toggles>(toggles);
  const viewRef = useRef<ViewId>(view);
  const groupsRef = useRef<Record<string, THREE.Group> | null>(null);
  const controlsRef = useRef<OrbitControls | null>(null);
  const setViewRef = useRef<((v: ViewId) => void) | null>(null);

  togglesRef.current = toggles;
  viewRef.current = view;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return undefined;

    const W = Number(scene?.board?.width_mm) || 60;
    const H = Number(scene?.board?.height_mm) || 40;
    const T = Number(scene?.board?.thickness_mm) || 1.6;
    const R = Math.max(W, H, 20);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    } catch (err) {
      setError(`无法创建 WebGL 上下文：${err instanceof Error ? err.message : String(err)}`);
      return undefined;
    }
    setError(null);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(0x000000, 0);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.12;
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.setAttribute("data-testid", "board-3d-canvas");
    el.appendChild(renderer.domElement);

    const three = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, Math.max(1, el.clientWidth) / Math.max(1, el.clientHeight), 0.1, R * 60);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.09;
    controls.minDistance = R * 0.22;
    controls.maxDistance = R * 5.5;
    controls.maxPolarAngle = Math.PI * 0.94;
    controls.autoRotateSpeed = 1.5;
    controls.target.set(0, T / 2, 0);
    controlsRef.current = controls;

    const hemi = new THREE.HemisphereLight(0xffffff, 0x9a958a, 1.1);
    three.add(hemi);
    const key = new THREE.DirectionalLight(0xffffff, 2.5);
    key.position.set(W * 0.75, R * 1.55, H * 0.85);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.camera.left = -R * 0.95;
    key.shadow.camera.right = R * 0.95;
    key.shadow.camera.top = R * 0.95;
    key.shadow.camera.bottom = -R * 0.95;
    key.shadow.camera.near = 0.5;
    key.shadow.camera.far = R * 6;
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.03;
    three.add(key);
    const fill = new THREE.DirectionalLight(0xdfeaff, 0.65);
    fill.position.set(-W * 0.9, R * 0.7, -H * 0.9);
    three.add(fill);
    const under = new THREE.DirectionalLight(0xfff4e2, 0.55);
    under.position.set(W * 0.2, -R * 0.9, H * 0.3);
    three.add(under);

    const shadowPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(R * 8, R * 8),
      new THREE.ShadowMaterial({ opacity: 0.17, depthWrite: false }),
    );
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.position.y = -0.03;
    shadowPlane.receiveShadow = true;
    shadowPlane.renderOrder = -1;
    three.add(shadowPlane);

    const built = buildBoard(scene, W, H, T);
    three.add(built.root);
    groupsRef.current = built.groups;

    const applyToggles = (tg: Toggles) => {
      const g = groupsRef.current;
      if (g) {
        g.components.visible = tg.components;
        g.traces.visible = tg.traces;
        g.pads.visible = tg.pads;
        g.vias.visible = tg.vias;
        g.labels.visible = tg.labels && tg.components;
      }
      if (controlsRef.current) controlsRef.current.autoRotate = tg.autoRotate;
    };

    const applyView = (v: ViewId) => {
      const center = new THREE.Vector3(0, T / 2, 0);
      const d = R * 1.42;
      if (v === "top") camera.position.set(0.002, d * 1.02, d * 0.14);
      else if (v === "front") camera.position.set(0.002, T + d * 0.3, d * 1.02);
      else if (v === "bottom") camera.position.set(d * 0.16, -d * 0.86, d * 0.62);
      else camera.position.set(d * 0.62, d * 0.7, d * 0.62);
      camera.up.set(0, 1, 0);
      controls.target.copy(center);
      controls.update();
    };
    setViewRef.current = applyView;

    const resize = () => {
      const w = Math.max(1, el.clientWidth);
      const h = Math.max(1, el.clientHeight);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(el);

    applyToggles(togglesRef.current);
    applyView(viewRef.current);

    let raf = 0;
    let last = 0;
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      // limit to ~45fps to keep the rest of the workbench responsive
      if (now - last < 22) return;
      last = now;
      controls.update();
      shadowPlane.visible = camera.position.y > 0.05;
      renderer.render(three, camera);
    };
    raf = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      built.dispose();
      shadowPlane.geometry.dispose();
      (shadowPlane.material as THREE.Material).dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      if (renderer.domElement.parentElement === el) el.removeChild(renderer.domElement);
      groupsRef.current = null;
      controlsRef.current = null;
      setViewRef.current = null;
    };
  }, [scene]);

  useEffect(() => {
    const g = groupsRef.current;
    if (g) {
      g.components.visible = toggles.components;
      g.traces.visible = toggles.traces;
      g.pads.visible = toggles.pads;
      g.vias.visible = toggles.vias;
      g.labels.visible = toggles.labels && toggles.components;
    }
    if (controlsRef.current) controlsRef.current.autoRotate = toggles.autoRotate;
  }, [toggles]);

  useEffect(() => {
    setViewRef.current?.(view);
  }, [view]);

  const flip = (k: keyof Toggles) => setToggles((prev) => ({ ...prev, [k]: !prev[k] }));

  const board = scene?.board || {};
  const stats = scene?.stats || {};

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div className="relative min-h-0 flex-1 overflow-hidden rounded-b-2xl" style={{ background: "radial-gradient(120% 90% at 50% 0%, #f7f4ed 0%, #ebe7dd 55%, #e3ded2 100%)" }}>
        <div ref={containerRef} className="absolute inset-0" />

        {/* view buttons */}
        <div className="pointer-events-none absolute left-3 top-3 flex flex-wrap items-center gap-1.5">
          <div className="pointer-events-auto flex items-center gap-0.5 rounded-xl border border-line bg-panel/90 p-0.5 shadow-panel backdrop-blur">
            {VIEW_LABELS.map((v) => (
              <button
                key={v.id}
                type="button"
                onClick={() => setView(v.id)}
                className={cn(
                  "h-6 rounded-lg px-2 text-[10.5px] font-medium transition",
                  view === v.id ? "bg-ink text-panel" : "text-ink-soft hover:bg-ink/[0.06]",
                )}
              >
                {v.label}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => flip("autoRotate")}
            className={cn(
              "pointer-events-auto inline-flex h-7 items-center gap-1 rounded-xl border border-line bg-panel/90 px-2 text-[10.5px] font-medium text-ink-soft shadow-panel backdrop-blur transition hover:border-accent/50",
              toggles.autoRotate && "border-accent/50 bg-accent-soft text-accent-dark",
            )}
          >
            <svg viewBox="0 0 24 24" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 11a8 8 0 1 0-2.3 6.3M20 5v6h-6" />
            </svg>
            {toggles.autoRotate ? "自动旋转中" : "自动旋转"}
          </button>
        </div>

        {/* layer toggles */}
        <div className="pointer-events-auto absolute right-3 top-3 flex flex-col gap-1 rounded-xl border border-line bg-panel/90 p-1 shadow-panel backdrop-blur">
          {(
            [
              ["components", "元件体"],
              ["labels", "位号"],
              ["traces", "走线"],
              ["pads", "焊盘"],
              ["vias", "过孔"],
            ] as [keyof Toggles, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => flip(key)}
              className={cn(
                "flex h-6 items-center justify-between gap-2 rounded-lg px-2 text-[10px] font-medium transition",
                toggles[key] ? "bg-accent-soft text-accent-dark" : "text-muted hover:bg-ink/[0.05]",
              )}
            >
              <span>{label}</span>
              <span className={cn("h-1.5 w-1.5 rounded-full", toggles[key] ? "bg-accent" : "bg-line")} />
            </button>
          ))}
        </div>

        {/* bottom info strip */}
        <div className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-1.5">
          <span className="rounded-lg border border-line bg-panel/90 px-2 py-1 font-mono text-[9.5px] text-ink-soft shadow-panel backdrop-blur">
            {Number(board.width_mm)} × {Number(board.height_mm)} × {Number(board.thickness_mm)} mm
          </span>
          <span className="rounded-lg border border-line bg-panel/90 px-2 py-1 font-mono text-[9.5px] text-ink-soft shadow-panel backdrop-blur">
            {Number(board.layers) || 2} 层 · {String(board.solder_mask_color || "")}阻焊 · {String(board.surface_finish || "")}
          </span>
          <span className="rounded-lg border border-line bg-panel/90 px-2 py-1 font-mono text-[9.5px] text-ink-soft shadow-panel backdrop-blur">
            {Number(stats.components) || 0} 元件体 · {Number(stats.traces) || 0} 走线 · {Number(stats.vias) || 0} 过孔
          </span>
        </div>

        <div className="pointer-events-none absolute bottom-3 right-3 rounded-lg border border-line bg-panel/90 px-2 py-1 text-[9.5px] text-muted shadow-panel backdrop-blur">
          左键旋转 · 滚轮缩放 · 右键平移
        </div>

        {error && (
          <div className="absolute inset-0 flex items-center justify-center bg-paper/80 p-6">
            <div className="max-w-[380px] rounded-2xl border border-amber-300 bg-amber-50 p-4 text-center text-[11.5px] leading-relaxed text-amber-900">
              <div className="mb-1 text-[12.5px] font-semibold">3D 视图不可用</div>
              {error}。请切换到「2D 布线」查看板子，或使用下方 STL / OBJ 下载在其他软件中查看。
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
