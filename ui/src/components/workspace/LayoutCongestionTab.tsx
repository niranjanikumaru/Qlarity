import { Activity, ArrowRight, Atom, CheckCircle2, Cpu, GitBranch, Layers, Loader2, Play, Route } from "lucide-react";
import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import staticBundle from "@/data/layout_congestion.json";

type PresetId = "center_hotspot" | "bus_chokepoint" | "nominal_block";
type MapViewMode = "density" | "congestion";

interface TileData {
  tile_id: string;
  row: number;
  col: number;
  x_um: number;
  y_um: number;
  width_um: number;
  height_um: number;
  a_max_um2: number;
  fixed_area_um2: number;
  movable_area_um2: number;
  total_cell_area_um2: number;
  utilization: number;
  density_overflow: number;
  movable_cell_count: number;
  local_edge_overflow: number;
  congestion_delay_multiplier: number;
}

interface EdgeData {
  edge_id: string;
  orientation: "horizontal" | "vertical";
  u: [number, number];
  v: [number, number];
  capacity_tracks: number;
  fixed_demand_tracks: number;
  signal_demand_tracks: number;
  total_demand_tracks: number;
  congestion_ratio: number;
  overflow_tracks: number;
}

interface NetData {
  net_id: string;
  source: [number, number];
  sink: [number, number];
  fanout: number;
  track_weight: number;
  selected_route: number;
  route0_wl_um: number;
  route1_wl_um: number;
  active_wl_um: number;
  active_overflow_tracks: number;
  congestion_delay_multiplier: number;
}

interface LayoutSnapshot {
  preset_id: string;
  rows: number;
  cols: number;
  target_util: number;
  beta_delay: number;
  metrics: {
    peak_utilization: number;
    mean_utilization: number;
    overloaded_tile_count: number;
    total_density_overflow: number;
    total_routing_overflow_tracks: number;
    max_edge_overflow_tracks: number;
    peak_edge_congestion_ratio: number;
    congested_edge_count: number;
    total_wirelength_um: number;
    mean_congestion_delay_multiplier: number;
    max_congestion_delay_multiplier: number;
  };
  tiles: TileData[];
  edges: EdgeData[];
  nets: NetData[];
}

interface SolverReport {
  challenge: string;
  approximation_ratio: number;
  greedy_approximation_ratio: number;
  qaoa_energy: number;
  greedy_energy: number;
  optimal_energy: number;
  elapsed_s: number;
  ising_terms: number;
  convergence_history: { iteration: number; cvar_energy: number; best_energy: number }[];
  circuit_resources: {
    num_qubits: number;
    qaoa_reps: number;
    two_qubit_gate_count: number;
    transpiled_depth: number;
    shots: number;
    backend_mode: string;
    basis_gates?: string[];
    coupling_topology?: string;
  };
  moved_cell_count?: number;
  moved_cells?: {
    cell_id: string;
    area_um2: number;
    from_tile: [number, number];
    to_tile: [number, number];
    move_wl_penalty_um: number;
  }[];
  rerouted_net_count?: number;
  rerouted_nets?: {
    net_id: string;
    source: [number, number];
    sink: [number, number];
    track_weight: number;
    route0_wl_um: number;
    route1_wl_um: number;
    detour_wl_um: number;
  }[];
  protocol_trace?: { step: number; title: string; detail: string }[];
  baselines: {
    greedy: Record<string, number>;
    exact_brute_force: Record<string, number>;
  };
}

export interface OptimizeResult {
  preset: { preset_id: string; name: string; description: string; default_target_util: number };
  parameters: {
    preset_id: string;
    target_util: number;
    qaoa_reps: number;
    shots: number;
    seed: number;
    beta_delay: number;
    backend_mode: string;
  };
  before: LayoutSnapshot;
  after_density: LayoutSnapshot;
  after: LayoutSnapshot;
  density_solver: SolverReport;
  routing_solver: SolverReport;
  summary: {
    peak_utilization_before: number;
    peak_utilization_after: number;
    peak_density_reduction_pct: number;
    density_overflow_before: number;
    density_overflow_after: number;
    density_overflow_cleared_pct: number;
    total_overflow_before: number;
    total_overflow_after: number;
    overflow_cleared_pct: number;
    peak_edge_congestion_before: number;
    peak_edge_congestion_after: number;
    congested_edges_before: number;
    congested_edges_after: number;
    wirelength_before_um: number;
    wirelength_after_um: number;
    wirelength_delta_pct: number;
    mean_delay_multiplier_before: number;
    mean_delay_multiplier_after: number;
    density_approx_ratio: number;
    routing_approx_ratio: number;
  };
}

const BUNDLE = staticBundle as unknown as {
  presets: { preset_id: PresetId; name: string; description: string; default_target_util: number }[];
  default_key: string;
  runs: Record<string, OptimizeResult>;
};

const DENSITY_STOP_CHIPS = [0.4, 0.55, 0.65, 0.75, 0.85, 0.9];

function tileFill(util: number, target: number): string {
  if (util > target + 0.12) return "rgba(240, 82, 82, 0.44)";
  if (util > target) return "rgba(245, 180, 61, 0.36)";
  if (util > target - 0.1) return "rgba(94, 234, 212, 0.24)";
  return "rgba(52, 211, 153, 0.18)";
}

function edgeStroke(ratio: number): string {
  if (ratio > 1.15) return "#f05252";
  if (ratio > 1.0) return "#f5b43d";
  if (ratio > 0.82) return "#7cc8e8";
  return "#34d399";
}

function FloorplanHeatmap({
  title,
  snapshot,
  mode,
  movedCells,
  onHoverTile,
  onHoverEdge,
}: {
  title: string;
  snapshot: LayoutSnapshot;
  mode: MapViewMode;
  movedCells?: { from_tile: [number, number]; to_tile: [number, number] }[] | undefined;
  onHoverTile: (t: TileData | null) => void;
  onHoverEdge: (e: EdgeData | null) => void;
}) {
  const rows = snapshot.rows;
  const cols = snapshot.cols;
  const cellSize = 72;
  const gap = 14;
  const pad = 14;
  const width = pad * 2 + cols * cellSize + (cols - 1) * gap;
  const height = pad * 2 + rows * cellSize + (rows - 1) * gap;

  const tilePos = (r: number, c: number) => ({
    x: pad + c * (cellSize + gap),
    y: pad + r * (cellSize + gap),
  });

  return (
    <div className="rounded-xl border border-glass-border bg-background/40 p-3.5">
      <div className="mb-2.5 flex items-center justify-between">
        <span className="font-mono text-[0.65rem] tracking-[0.16em] text-muted-foreground">{title}</span>
        <span className="font-mono text-[0.65rem] text-foreground/85">
          {mode === "density"
            ? `Peak ${(snapshot.metrics.peak_utilization * 100).toFixed(1)}% · ${snapshot.metrics.overloaded_tile_count} hot`
            : `Overflow ${snapshot.metrics.total_routing_overflow_tracks.toFixed(1)} trk · ${snapshot.metrics.congested_edge_count} hot`}
        </span>
      </div>

      <svg viewBox={`0 0 ${width} ${height}`} className="w-full select-none">
        {snapshot.tiles.map((t) => {
          const { x, y } = tilePos(t.row, t.col);
          const hot = t.utilization > snapshot.target_util;
          return (
            <g
              key={t.tile_id}
              className="cursor-pointer"
              onMouseEnter={() => {
                onHoverEdge(null);
                onHoverTile(t);
              }}
              onMouseLeave={() => onHoverTile(null)}
            >
              <rect
                x={x}
                y={y}
                width={cellSize}
                height={cellSize}
                rx={10}
                fill={mode === "density" ? tileFill(t.utilization, snapshot.target_util) : "rgba(27, 33, 43, 0.72)"}
                stroke={mode === "density" && hot ? "#f05252" : "rgba(233, 237, 243, 0.16)"}
                strokeWidth={mode === "density" && hot ? 1.6 : 1}
                strokeDasharray={mode === "density" && hot ? "4 2" : undefined}
              />
              <text x={x + 8} y={y + 16} className="fill-muted-foreground font-mono text-[9px]">
                {t.row},{t.col}
              </text>
              <text x={x + cellSize - 8} y={y + 16} textAnchor="end" className="fill-muted-foreground font-mono text-[9px]">
                {t.movable_cell_count}c
              </text>
              <text
                x={x + cellSize / 2}
                y={y + cellSize / 2 + 4}
                textAnchor="middle"
                className={`font-mono text-[13px] font-medium ${hot && mode === "density" ? "fill-fail-bright" : "fill-foreground"}`}
              >
                {(t.utilization * 100).toFixed(0)}%
              </text>
              <text x={x + cellSize / 2} y={y + cellSize - 10} textAnchor="middle" className="fill-muted-foreground font-mono text-[8.5px]">
                {t.congestion_delay_multiplier.toFixed(2)}x dly
              </text>
            </g>
          );
        })}

        {/* Cell movement vectors in Density mode */}
        {mode === "density" &&
          movedCells?.map((m, idx) => {
            const a = tilePos(m.from_tile[0], m.from_tile[1]);
            const b = tilePos(m.to_tile[0], m.to_tile[1]);
            const x1 = a.x + cellSize / 2;
            const y1 = a.y + cellSize / 2;
            const x2 = b.x + cellSize / 2;
            const y2 = b.y + cellSize / 2;
            return (
              <g key={`${idx}-${x1}-${y1}`} className="pointer-events-none">
                <line
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  stroke="#5eead4"
                  strokeWidth={2}
                  strokeOpacity={0.75}
                  strokeDasharray="3 2"
                />
                <circle cx={x2} cy={y2} r={3} fill="#34d399" />
              </g>
            );
          })}

        {/* Inter-tile routing edges */}
        {snapshot.edges.map((e) => {
          const a = tilePos(e.u[0], e.u[1]);
          const b = tilePos(e.v[0], e.v[1]);
          const isHoriz = e.orientation === "horizontal";
          const cx = (a.x + b.x + cellSize) / 2;
          const cy = (a.y + b.y + cellSize) / 2;
          const barLen = 38;
          const thick = mode === "congestion" ? Math.min(8, Math.max(3, e.congestion_ratio * 4.2)) : 2.2;
          const col = edgeStroke(e.congestion_ratio);
          const opacity = mode === "congestion" ? 0.95 : e.overflow_tracks > 0 ? 0.65 : 0.25;
          return (
            <g
              key={e.edge_id}
              className="cursor-pointer"
              onMouseEnter={() => {
                onHoverTile(null);
                onHoverEdge(e);
              }}
              onMouseLeave={() => onHoverEdge(null)}
            >
              <rect
                x={isHoriz ? cx - thick / 2 : cx - barLen / 2}
                y={isHoriz ? cy - barLen / 2 : cy - thick / 2}
                width={isHoriz ? thick : barLen}
                height={isHoriz ? barLen : thick}
                rx={2}
                fill={col}
                opacity={opacity}
              />
              {mode === "congestion" && e.overflow_tracks > 0 && (
                <text
                  x={cx}
                  y={cy + 3}
                  textAnchor="middle"
                  className="pointer-events-none fill-foreground font-mono text-[8.5px] font-medium"
                  style={{ textShadow: "0 1px 4px #000" }}
                >
                  +{e.overflow_tracks.toFixed(1)}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

const CONV_W = 420;
const CONV_H = 190;
const CONV_PAD = { l: 42, r: 16, t: 16, b: 28 };

function normalizeCurve(hist: SolverReport["convergence_history"]) {
  if (!hist.length) return "";
  const vals = hist.map((p) => p.best_energy);
  const hi = Math.max(...vals, vals[0]!);
  const lo = Math.min(...vals);
  const span = Math.max(hi - lo, 1e-6);
  return hist
    .map((pt, i) => {
      const x = CONV_PAD.l + (i / Math.max(hist.length - 1, 1)) * (CONV_W - CONV_PAD.l - CONV_PAD.r);
      const norm = (pt.best_energy - lo) / span; // 1 = initial/worst, 0 = best converged
      const y = CONV_PAD.t + (1 - norm) * (CONV_H - CONV_PAD.t - CONV_PAD.b);
      return `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join("");
}

function ConvergenceChart({
  densityHist,
  routingHist,
}: {
  densityHist: SolverReport["convergence_history"];
  routingHist: SolverReport["convergence_history"];
}) {
  const W = CONV_W;
  const H = CONV_H;
  const PAD = CONV_PAD;

  const dPath = useMemo(() => normalizeCurve(densityHist), [densityHist]);
  const rPath = useMemo(() => normalizeCurve(routingHist), [routingHist]);

  return (
    <div className="rounded-2xl p-5 glass-panel">
      <div className="eyebrow">CVaR-COBYLA convergence</div>
      <div className="mt-1 mb-3 text-sm font-medium">Normalized QUBO energy descent (top 25% CVaR tail)</div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full overflow-visible">
        {[0, 0.5, 1].map((f) => {
          const y = PAD.t + f * (H - PAD.t - PAD.b);
          return (
            <g key={f}>
              <line x1={PAD.l} x2={W - PAD.r} y1={y} y2={y} stroke="var(--glass-border)" />
              <text x={PAD.l - 6} y={y + 3} textAnchor="end" className="fill-muted-foreground font-mono text-[10px]">
                {(1 - f).toFixed(1)}
              </text>
            </g>
          );
        })}
        <text x={(W + PAD.l) / 2} y={H - 4} textAnchor="middle" className="fill-muted-foreground font-mono text-[10px]">
          COBYLA iteration
        </text>
        {dPath && <path d={dPath} fill="none" stroke="var(--quantum)" strokeWidth={2.4} />}
        {rPath && <path d={rPath} fill="none" stroke="var(--classical)" strokeWidth={2.4} strokeDasharray="5 3" />}
      </svg>
      <div className="mt-2 flex flex-wrap gap-5 text-xs text-muted-foreground">
        <span className="flex items-center gap-2">
          <i className="h-0.5 w-5 bg-quantum" /> Density QAOA ({densityHist.length} evals)
        </span>
        <span className="flex items-center gap-2">
          <i className="h-0.5 w-5 bg-classical" /> Routing QAOA ({routingHist.length} evals)
        </span>
      </div>
    </div>
  );
}

export function LayoutCongestionTab() {
  const defaultKey = BUNDLE.default_key in BUNDLE.runs ? BUNDLE.default_key : Object.keys(BUNDLE.runs)[0]!;
  const [presetId, setPresetId] = useState<PresetId>("center_hotspot");
  const [targetUtil, setTargetUtil] = useState<number>(0.72);
  const [reps, setReps] = useState<1 | 2>(1);
  const [result, setResult] = useState<OptimizeResult>(BUNDLE.runs[defaultKey]!);
  const [running, setRunning] = useState(false);
  const [isLive, setIsLive] = useState(false);
  const [viewMode, setViewMode] = useState<MapViewMode>("density");
  const [hoverTile, setHoverTile] = useState<TileData | null>(null);
  const [hoverEdge, setHoverEdge] = useState<EdgeData | null>(null);

  const selectPresetOrReps = (nextPreset: PresetId, nextReps: 1 | 2) => {
    setPresetId(nextPreset);
    setReps(nextReps);
    const key = `${nextPreset}:reps${nextReps}`;
    if (BUNDLE.runs[key]) {
      setResult(BUNDLE.runs[key]!);
      setIsLive(false);
    }
  };

  const runProtocol = async () => {
    setRunning(true);
    try {
      const res = await fetch("/api/layout/optimize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preset_id: presetId,
          target_util: Number(targetUtil.toFixed(2)),
          qaoa_reps: reps,
          shots: 1024,
          seed: 42,
          beta_delay: 0.18,
          backend_mode: "simulator",
        }),
      });
      if (res.ok) {
        const data = (await res.json()) as OptimizeResult;
        setResult(data);
        setIsLive(true);
        setRunning(false);
        return;
      }
    } catch {
      // Backend offline — fall back to static precomputed snapshot
    }

    const key = `${presetId}:reps${reps}`;
    setResult(BUNDLE.runs[key] ?? BUNDLE.runs[defaultKey]!);
    setIsLive(false);
    setRunning(false);
  };

  const s = result.summary;
  const dCircuit = result.density_solver.circuit_resources;
  const rCircuit = result.routing_solver.circuit_resources;

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,360px)_1fr]">
      {/* Left controls */}
      <div className="flex flex-col gap-5">
        <div className="rounded-2xl p-5 glass-panel">
          <div className="flex items-center justify-between">
            <div className="eyebrow">Physical design controls</div>
            <span
              className={`rounded-full px-2.5 py-0.5 font-mono text-[0.6rem] ${
                isLive ? "border border-pass/30 bg-pass/15 text-pass" : "bg-secondary text-muted-foreground"
              }`}
            >
              {isLive ? "Live Engine" : "Offline Snapshot"}
            </span>
          </div>

          <div className="mt-4 flex flex-col gap-2">
            <div className="text-xs text-muted-foreground">Macro block preset (synthetic 4×4)</div>
            {BUNDLE.presets.map((p) => {
              const active = presetId === p.preset_id;
              return (
                <button
                  key={p.preset_id}
                  onClick={() => selectPresetOrReps(p.preset_id, reps)}
                  className={`rounded-xl p-3 text-left transition-[transform,filter,border-color,background-color] ${
                    active
                      ? "btn-convex-primary text-primary-foreground"
                      : "border border-glass-border bg-card/40 hover:border-primary/30"
                  }`}
                >
                  <div className="text-sm font-medium">{p.name}</div>
                  <div className={`mt-0.5 text-[0.7rem] leading-snug ${active ? "text-primary-foreground/80" : "text-muted-foreground"}`}>
                    {p.description}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="mt-5">
            <div className="mb-2 flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Target placement density</span>
              <span className="font-mono">{(targetUtil * 100).toFixed(0)}%</span>
            </div>
            <Slider
              min={0.4}
              max={0.9}
              step={0.01}
              value={[targetUtil]}
              onValueChange={([v]) => v !== undefined && setTargetUtil(v)}
            />
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {DENSITY_STOP_CHIPS.map((d) => (
                <button
                  key={d}
                  onClick={() => setTargetUtil(d)}
                  className={`rounded-full px-2.5 py-0.5 font-mono text-[0.65rem] transition-[transform,filter,color] ${
                    Math.abs(targetUtil - d) < 0.015
                      ? "btn-convex-primary text-primary-foreground"
                      : "btn-convex-glass text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {Math.round(d * 100)}%
                </button>
              ))}
            </div>
          </div>

          <div className="mt-5 flex items-center justify-between">
            <span className="text-sm text-muted-foreground">QAOA circuit depth (reps)</span>
            <div className="flex gap-1 rounded-full p-1 text-xs btn-convex-glass">
              {([1, 2] as const).map((r) => (
                <button
                  key={r}
                  onClick={() => selectPresetOrReps(presetId, r)}
                  className={`rounded-full px-3 py-1 font-mono transition-[transform,filter,color] ${
                    reps === r
                      ? "btn-convex-primary font-medium text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  reps={r}
                </button>
              ))}
            </div>
          </div>

          <Button variant="convex" className="mt-6 h-10 w-full" onClick={runProtocol} disabled={running}>
            {running ? <Loader2 className="animate-spin" /> : <Play />} Run Quantum Layout Protocol
          </Button>
          <p className="mt-3 text-[0.7rem] leading-relaxed text-muted-foreground">
            Sequentially executes Challenge 1 (Density cell-spreading QAOA) and Challenge 2 (Routing Congestion QAOA) with 0 slack qubits via unbalanced penalization.
          </p>
        </div>

        {/* Protocol trace */}
        <div className="rounded-2xl p-5 glass-panel">
          <div className="eyebrow flex items-center gap-2">
            <Route className="size-3.5" /> Routing congestion protocol
          </div>
          <div className="mt-3 space-y-2.5">
            {(result.routing_solver.protocol_trace ?? []).map((st) => (
              <div key={st.step} className="rounded-xl border border-glass-border bg-background/40 p-3">
                <div className="flex items-center gap-2 text-xs font-medium">
                  <span className="grid size-5 place-items-center rounded-full bg-primary/15 font-mono text-[0.65rem] text-primary">
                    {st.step}
                  </span>
                  {st.title}
                </div>
                <p className="mt-1 text-[0.72rem] leading-relaxed text-muted-foreground">{st.detail}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Right analytics & visualizations */}
      <div className="flex flex-col gap-5">
        {/* Summary KPI Strip */}
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <div className="rounded-2xl p-4 glass-panel">
            <div className="flex items-center gap-1.5 font-mono text-[0.6rem] tracking-[0.18em] text-muted-foreground">
              <Layers className="size-3 text-quantum" /> PEAK UTILIZATION
            </div>
            <div className="mt-1 font-mono text-2xl text-quantum">
              {(s.peak_utilization_before * 100).toFixed(1)}% <ArrowRight className="inline size-4 text-muted-foreground" />{" "}
              {(s.peak_utilization_after * 100).toFixed(1)}%
            </div>
            <div className="mt-0.5 font-mono text-xs text-pass">
              -{s.peak_density_reduction_pct.toFixed(1)}% peak · -{s.density_overflow_cleared_pct.toFixed(0)}% overflow
            </div>
          </div>

          <div className="rounded-2xl p-4 glass-panel">
            <div className="flex items-center gap-1.5 font-mono text-[0.6rem] tracking-[0.18em] text-muted-foreground">
              <GitBranch className="size-3 text-pass" /> ROUTING OVERFLOW
            </div>
            <div className="mt-1 font-mono text-2xl text-pass">
              {s.total_overflow_before.toFixed(1)} <ArrowRight className="inline size-4 text-muted-foreground" />{" "}
              {s.total_overflow_after.toFixed(1)} <span className="text-xs text-muted-foreground">trk</span>
            </div>
            <div className="mt-0.5 font-mono text-xs text-muted-foreground">
              {s.overflow_cleared_pct.toFixed(1)}% cleared · WL {s.wirelength_delta_pct >= 0 ? "+" : ""}
              {s.wirelength_delta_pct.toFixed(1)}%
            </div>
          </div>

          <div className="rounded-2xl p-4 glass-panel">
            <div className="flex items-center gap-1.5 font-mono text-[0.6rem] tracking-[0.18em] text-muted-foreground">
              <CheckCircle2 className="size-3 text-iris" /> QAOA APPROX RATIO
            </div>
            <div className="mt-1 font-mono text-2xl text-iris">
              {(s.density_approx_ratio * 100).toFixed(1)}% / {(s.routing_approx_ratio * 100).toFixed(1)}%
            </div>
            <div className="mt-0.5 font-mono text-xs text-muted-foreground">
              Greedy {(result.routing_solver.greedy_approximation_ratio * 100).toFixed(1)}% · Exact 100%
            </div>
          </div>

          <div className="rounded-2xl p-4 glass-panel">
            <div className="flex items-center gap-1.5 font-mono text-[0.6rem] tracking-[0.18em] text-muted-foreground">
              <Atom className="size-3 text-quantum" /> QUANTUM CIRCUIT
            </div>
            <div className="mt-1 font-mono text-2xl">
              {dCircuit.num_qubits}q / {rCircuit.num_qubits}q
            </div>
            <div className="mt-0.5 font-mono text-xs text-muted-foreground">
              CX {dCircuit.two_qubit_gate_count}/{rCircuit.two_qubit_gate_count} · depth {dCircuit.transpiled_depth}/{rCircuit.transpiled_depth}
            </div>
          </div>
        </div>

        {/* Before vs After 2D Heatmaps */}
        <div className="rounded-2xl p-5 glass-panel">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="eyebrow">Spatial 4×4 macro floorplan</div>
              <div className="mt-1 text-sm text-muted-foreground">
                Before vs. After QAOA optimization · hover tiles or boundary edges to inspect density, overflow & delay export
              </div>
            </div>
            <div className="flex gap-1 rounded-full p-1 text-xs btn-convex-glass">
              <button
                onClick={() => setViewMode("density")}
                className={`rounded-full px-3 py-1.5 transition-[transform,filter,color] ${
                  viewMode === "density"
                    ? "btn-convex-primary font-medium text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Tile Density (%)
              </button>
              <button
                onClick={() => setViewMode("congestion")}
                className={`rounded-full px-3 py-1.5 transition-[transform,filter,color] ${
                  viewMode === "congestion"
                    ? "btn-convex-primary font-medium text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Routing Congestion (D/C)
              </button>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <FloorplanHeatmap
              title="BEFORE OPTIMIZATION"
              snapshot={result.before}
              mode={viewMode}
              onHoverTile={setHoverTile}
              onHoverEdge={setHoverEdge}
            />
            <FloorplanHeatmap
              title="AFTER QAOA PROTOCOL"
              snapshot={result.after}
              mode={viewMode}
              movedCells={result.density_solver.moved_cells}
              onHoverTile={setHoverTile}
              onHoverEdge={setHoverEdge}
            />
          </div>

          {/* Live inspector bar */}
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-glass-border bg-background/40 px-4 py-2.5 font-mono text-xs">
            {hoverTile ? (
              <div className="flex flex-wrap gap-x-5 gap-y-1">
                <span className="text-primary">{hoverTile.tile_id}</span>
                <span>Util: {(hoverTile.utilization * 100).toFixed(1)}%</span>
                <span>Cells: {hoverTile.movable_cell_count}</span>
                <span>
                  Area: {hoverTile.total_cell_area_um2.toFixed(0)}/{hoverTile.a_max_um2.toFixed(0)} µm²
                </span>
                <span className={hoverTile.density_overflow > 0 ? "text-fail" : "text-pass"}>
                  Overflow: {(hoverTile.density_overflow * 100).toFixed(1)}%
                </span>
                <span>Delay mult: {hoverTile.congestion_delay_multiplier.toFixed(3)}×</span>
              </div>
            ) : hoverEdge ? (
              <div className="flex flex-wrap gap-x-5 gap-y-1">
                <span className="text-primary">
                  {hoverEdge.edge_id} ({hoverEdge.orientation})
                </span>
                <span>
                  Demand/Cap: {hoverEdge.total_demand_tracks.toFixed(1)}/{hoverEdge.capacity_tracks.toFixed(1)} trk
                </span>
                <span>Ratio: {(hoverEdge.congestion_ratio * 100).toFixed(0)}%</span>
                <span className={hoverEdge.overflow_tracks > 0 ? "text-fail" : "text-pass"}>
                  Overflow: {hoverEdge.overflow_tracks.toFixed(1)} trk
                </span>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-muted-foreground">
                <span>Hover any tile or boundary edge to inspect coordinates, demand/capacity & delay export.</span>
                <span className="text-foreground/90">
                  Mean net delay multiplier: {s.mean_delay_multiplier_before.toFixed(3)}× →{" "}
                  <span className="text-pass">{s.mean_delay_multiplier_after.toFixed(3)}×</span>
                </span>
              </div>
            )}
          </div>
        </div>

        {/* Convergence & Rerouted Nets / Timing Delay Export */}
        <div className="grid gap-5 xl:grid-cols-2">
          <ConvergenceChart
            densityHist={result.density_solver.convergence_history}
            routingHist={result.routing_solver.convergence_history}
          />

          <div className="rounded-2xl p-5 glass-panel">
            <div className="eyebrow flex items-center gap-2">
              <Cpu className="size-3.5" /> Rerouted nets & timing delay export
            </div>
            <div className="mt-1 mb-3 text-sm font-medium">
              {result.routing_solver.rerouted_net_count ?? 0} nets shifted to Z-detours · {result.density_solver.moved_cell_count ?? 0} cells spread
            </div>
            <div className="max-h-52 overflow-y-auto rounded-xl border border-glass-border bg-background/40">
              <table className="w-full text-left font-mono text-xs">
                <thead className="border-b border-glass-border text-[0.65rem] text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2">NET</th>
                    <th className="px-3 py-2">ROUTE</th>
                    <th className="px-3 py-2">WL (µm)</th>
                    <th className="px-3 py-2">1+β·OV</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-glass-border">
                  {result.after.nets.map((net) => {
                    const beforeNet = result.before.nets.find((b) => b.net_id === net.net_id);
                    const rerouted = net.selected_route === 1;
                    return (
                      <tr key={net.net_id}>
                        <td className="px-3 py-1.5 text-foreground">{net.net_id}</td>
                        <td className="px-3 py-1.5">
                          <span
                            className={`rounded-full px-2 py-0.5 text-[0.6rem] ${
                              rerouted ? "bg-pass/15 text-pass" : "bg-secondary text-muted-foreground"
                            }`}
                          >
                            {rerouted ? "Z-DETOUR" : "L-ROUTE"}
                          </span>
                        </td>
                        <td className="px-3 py-1.5 text-muted-foreground">
                          {beforeNet ? `${beforeNet.active_wl_um}→${net.active_wl_um}` : net.active_wl_um}
                        </td>
                        <td className="px-3 py-1.5">
                          <span className={net.congestion_delay_multiplier > 1.05 ? "text-spec" : "text-pass"}>
                            {beforeNet ? `${beforeNet.congestion_delay_multiplier.toFixed(2)}→` : ""}
                            {net.congestion_delay_multiplier.toFixed(2)}×
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 font-mono text-[0.68rem] text-muted-foreground">
              <span>
                <Activity className="mr-1 inline size-3 text-primary" />
                QAOA runtime: {(result.density_solver.elapsed_s + result.routing_solver.elapsed_s).toFixed(2)}s ({dCircuit.shots} shots)
              </span>
              <span>Basis: {dCircuit.basis_gates ? "rz/sx/x/cx" : "heavy-hex"}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
