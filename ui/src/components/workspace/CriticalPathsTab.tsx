import { Loader2, Play } from "lucide-react";
import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import fallbackData from "@/data/critical_paths.json";

type PresetMeta = {
  id: string;
  name: string;
  description: string;
  t_clk_ps: number;
  i_leak_limit_nW: number;
};

type RootCauseSlice = {
  factor: string;
  pct: number;
  avg_ps_impact: number;
};

type AmplifiedCorner = {
  bitstring: string;
  summary: string;
  slack_ps: number;
  grover_samples: number;
  grover_share_pct: number;
  worst_path: string;
};

type StageNode = {
  stage_id: string;
  label: string;
  col: number;
  row: number;
  edited: boolean;
  eco_action: string;
  eco_badge: string;
  eco_label: string;
  before_gate_delay_ps: number;
  before_wire_delay_ps: number;
  before_delay_ps: number;
  after_gate_delay_ps: number;
  after_wire_delay_ps: number;
  after_buffer_delay_ps: number;
  after_delay_ps: number;
  delta_delay_ps: number;
  before_leakage_nW: number;
  after_leakage_nW: number;
};

type CriticalPathRow = {
  path_id: string;
  label: string;
  check_kind: string;
  stage_ids: string[];
  before_violation_type: string;
  after_violation_type: string;
  dominant_cause: string;
  before_setup_slack_ps: number;
  after_setup_slack_ps: number;
  before_hold_slack_ps: number;
  after_hold_slack_ps: number;
  before_slack_ps: number;
  after_slack_ps: number;
  applied_fixes: string[];
  before_gate_delay_ps: number;
  before_wire_delay_ps: number;
  after_gate_delay_ps: number;
  after_wire_delay_ps: number;
  closed: boolean;
};

type CriticalPathsReport = {
  preset_id: string;
  preset_name: string;
  t_clk_ps: number;
  i_leak_limit_nW: number;
  before_summary: {
    setup_violations: number;
    hold_violations: number;
    setup_wns_ps: number;
    hold_wns_ps: number;
    min_setup_slack_ps: number;
    min_hold_slack_ps: number;
    total_leakage_nW: number;
  };
  after_summary: {
    setup_violations: number;
    hold_violations: number;
    setup_wns_ps: number;
    hold_wns_ps: number;
    min_setup_slack_ps: number;
    min_hold_slack_ps: number;
    total_leakage_nW: number;
    within_leakage_budget: boolean;
    new_cross_violations: number;
  };
  setup_root_cause: RootCauseSlice[];
  hold_root_cause: RootCauseSlice[];
  grover_boost: {
    setup_p0: number;
    setup_p_amplified: number;
    setup_boost_x: number;
    hold_p0: number;
    hold_p_amplified: number;
    hold_boost_x: number;
    setup_marked_states: number;
    hold_marked_states: number;
  };
  top_amplified_corners: {
    setup: AmplifiedCorner[];
    hold: AmplifiedCorner[];
  };
  circuit_metrics: {
    num_qubits: number;
    grover_iterations: number;
    two_qubit_gate_count: number;
    transpiled_depth: number;
  };
  eco_summary: {
    qaoa_qubits: number;
    chosen_actions: Record<string, string>;
    new_cross_violations: number;
  };
  stages: StageNode[];
  paths: CriticalPathRow[];
};

const PRESETS: PresetMeta[] = fallbackData.presets;
const RUNS = fallbackData.runs as unknown as Record<string, Record<string, CriticalPathsReport>>;

const FACTOR_COLORS: Record<string, { hex: string; dot: string; text: string }> = {
  "Gate Length (ΔL_eff)": { hex: "#34d399", dot: "bg-[#34d399]", text: "text-[#34d399]" },
  "Threshold Voltage (ΔV_th)": { hex: "#a78bfa", dot: "bg-[#a78bfa]", text: "text-[#a78bfa]" },
  "Routing Congestion (Wire RC)": { hex: "#f87171", dot: "bg-[#f87171]", text: "text-[#f87171]" },
  "Clock Skew (t_skew)": { hex: "#fbbf24", dot: "bg-[#fbbf24]", text: "text-[#fbbf24]" },
};

function shortFactor(factor: string): string {
  if (factor.includes("Gate Length")) return "Gate Length";
  if (factor.includes("Threshold")) return "Threshold Vth";
  if (factor.includes("Wire RC")) return "Wire RC";
  if (factor.includes("Skew")) return "Clock Skew";
  return factor;
}

function violationColor(vType: string): string {
  if (vType === "SETUP_VIOLATION") return "#f87171";
  if (vType === "HOLD_VIOLATION") return "#fbbf24";
  if (vType === "DUAL_CONSTRAINED") return "#a78bfa";
  return "#34d399";
}

function violationBadge(vType: string): { label: string; cls: string } {
  if (vType === "SETUP_VIOLATION") return { label: "SETUP FAIL", cls: "bg-fail/15 text-fail" };
  if (vType === "HOLD_VIOLATION") return { label: "HOLD FAIL", cls: "bg-spec/15 text-spec" };
  if (vType === "DUAL_CONSTRAINED") return { label: "DUAL COUPLED", cls: "bg-classical/15 text-classical" };
  return { label: "PASS", cls: "bg-pass/15 text-pass" };
}

function polarToCartesian(cx: number, cy: number, r: number, angleDeg: number) {
  const rad = ((angleDeg - 90) * Math.PI) / 180.0;
  return {
    x: cx + r * Math.cos(rad),
    y: cy + r * Math.sin(rad),
  };
}

function donutArcPath(cx: number, cy: number, rOuter: number, rInner: number, startAngle: number, endAngle: number): string {
  const sweep = Math.min(359.6, Math.max(0.5, endAngle - startAngle));
  const adjEnd = startAngle + sweep;
  const oStart = polarToCartesian(cx, cy, rOuter, adjEnd);
  const oEnd = polarToCartesian(cx, cy, rOuter, startAngle);
  const iStart = polarToCartesian(cx, cy, rInner, adjEnd);
  const iEnd = polarToCartesian(cx, cy, rInner, startAngle);
  const largeArc = sweep <= 180 ? "0" : "1";
  return [
    "M",
    oStart.x.toFixed(2),
    oStart.y.toFixed(2),
    "A",
    rOuter,
    rOuter,
    0,
    largeArc,
    0,
    oEnd.x.toFixed(2),
    oEnd.y.toFixed(2),
    "L",
    iEnd.x.toFixed(2),
    iEnd.y.toFixed(2),
    "A",
    rInner,
    rInner,
    0,
    largeArc,
    1,
    iStart.x.toFixed(2),
    iStart.y.toFixed(2),
    "Z",
  ].join(" ");
}

function RootCausePieCard({
  title,
  accentTone,
  slices,
  p0,
  pAmp,
  boostX,
  topCorner,
  cornerKind,
}: {
  title: string;
  accentTone: "setup" | "hold";
  slices: RootCauseSlice[];
  p0: number;
  pAmp: number;
  boostX: number;
  topCorner?: AmplifiedCorner | undefined;
  cornerKind: string;
}) {
  const [hoveredFactor, setHoveredFactor] = useState<string | null>(null);

  const segments = useMemo(() => {
    let cursor = 0;
    return slices.map((s) => {
      const span = (Math.max(0.2, s.pct) / 100) * 360;
      const start = cursor;
      const end = cursor + span;
      cursor = end;
      return {
        ...s,
        start,
        end,
        color: FACTOR_COLORS[s.factor] ?? { hex: "#38bdf8", dot: "bg-iris", text: "text-iris" },
      };
    });
  }, [slices]);

  const activeSlice = segments.find((s) => s.factor === hoveredFactor) ?? segments[0];

  return (
    <div className="rounded-2xl p-5 glass-panel flex flex-col justify-between min-w-0">
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="eyebrow">{title}</div>
          <span
            className={`rounded-full px-2.5 py-0.5 font-mono text-[0.63rem] ${
              accentTone === "setup" ? "bg-fail/15 text-fail" : "bg-spec/15 text-spec"
            }`}
          >
            P(fail): {(p0 * 100).toFixed(1)}% → {(pAmp * 100).toFixed(1)}% ({boostX.toFixed(1)}× boost)
          </span>
        </div>

        <div className="mt-4 grid gap-4 sm:grid-cols-[190px_minmax(0,1fr)] items-center">
          {/* Interactive SVG Donut Chart */}
          <div className="mx-auto w-[184px] shrink-0">
            <svg viewBox="0 0 200 200" className="h-auto w-full block" role="img" aria-label={title}>
              {segments.map((seg) => {
                const isActive = activeSlice?.factor === seg.factor;
                const d = donutArcPath(100, 100, isActive ? 86 : 82, 52, seg.start + 1.2, seg.end - 1.2);
                return (
                  <path
                    key={seg.factor}
                    d={d}
                    fill={seg.color.hex}
                    opacity={hoveredFactor && !isActive ? 0.45 : 0.94}
                    className="cursor-pointer transition-all duration-150"
                    onMouseEnter={() => setHoveredFactor(seg.factor)}
                    onMouseLeave={() => setHoveredFactor(null)}
                  />
                );
              })}
              <circle cx="100" cy="100" r="46" fill="rgba(16,18,24,0.88)" stroke="rgba(255,255,255,0.08)" />
              {activeSlice && (
                <g textAnchor="middle">
                  <text x="100" y="92" fill={activeSlice.color.hex} fontSize="22" fontWeight="700" fontFamily="var(--font-mono)">
                    {activeSlice.pct.toFixed(1)}%
                  </text>
                  <text x="100" y="110" fill="var(--foreground)" fontSize="9.5" fontFamily="var(--font-mono)">
                    {shortFactor(activeSlice.factor)}
                  </text>
                  <text x="100" y="124" fill="var(--muted-foreground)" fontSize="8.5" fontFamily="var(--font-mono)">
                    +{activeSlice.avg_ps_impact.toFixed(1)} ps avg
                  </text>
                </g>
              )}
            </svg>
          </div>

          {/* 4-Factor Legend */}
          <div className="space-y-2 min-w-0">
            {segments.map((seg) => {
              const isActive = activeSlice?.factor === seg.factor;
              return (
                <div
                  key={seg.factor}
                  onMouseEnter={() => setHoveredFactor(seg.factor)}
                  onMouseLeave={() => setHoveredFactor(null)}
                  className={`flex items-center justify-between gap-2 rounded-xl border px-3 py-2 transition-colors cursor-pointer ${
                    isActive
                      ? "border-primary/45 bg-background/70"
                      : "border-glass-border bg-background/40"
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={`size-2.5 shrink-0 rounded-full ${seg.color.dot}`} />
                    <span className="truncate text-xs text-foreground">{seg.factor}</span>
                  </div>
                  <div className="shrink-0 text-right font-mono">
                    <span className={`text-xs font-semibold ${seg.color.text}`}>{seg.pct.toFixed(1)}%</span>
                    <span className="ml-2 text-[0.64rem] text-muted-foreground">+{seg.avg_ps_impact.toFixed(1)} ps</span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Top Grover-Sampled Failure Corner Strip */}
      {topCorner && (
        <div className="mt-4 rounded-xl border border-glass-border bg-background/40 px-3 py-2.5 font-mono text-[0.64rem]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-muted-foreground">TOP GROVER {cornerKind} CORNER</span>
            <span className={accentTone === "setup" ? "text-fail" : "text-spec"}>
              |{topCorner.bitstring}⟩ · {topCorner.slack_ps.toFixed(1)} ps ({topCorner.grover_share_pct.toFixed(1)}% shots)
            </span>
          </div>
          <div className="mt-1 truncate text-foreground">{topCorner.summary}</div>
        </div>
      )}
    </div>
  );
}

function CriticalPathTopologyCard({ report }: { report: CriticalPathsReport }) {
  const [viewMode, setViewMode] = useState<"before" | "after">("after");
  const [selectedPathId, setSelectedPathId] = useState<string>(report.paths[0]?.path_id ?? "Crossbar_Long");
  const [hoveredStageId, setHoveredStageId] = useState<string | null>(null);

  const stageMap = useMemo(() => {
    const m: Record<string, StageNode> = {};
    for (const s of report.stages) m[s.stage_id] = s;
    return m;
  }, [report.stages]);

  // SVG topology geometry (Launch FF -> 3 stage cols -> Capture FF)
  const W = 920;
  const H = 342;
  const colX = [230, 460, 680];
  const rowY = [62, 134, 206, 278];
  const nodeW = 148;
  const nodeH = 44;
  const launchBox = { x: 26, y: 56, w: 86, h: 230 };
  const captureBox = { x: 808, y: 56, w: 86, h: 230 };

  const nodePos = (st: StageNode) => ({
    cx: colX[st.col] ?? 460,
    cy: rowY[st.row] ?? 170,
  });

  const hoveredStage = hoveredStageId ? stageMap[hoveredStageId] : undefined;
  const selectedPath = report.paths.find((p) => p.path_id === selectedPathId) ?? report.paths[0];

  const isAfter = viewMode === "after";

  return (
    <div className="rounded-2xl p-5 glass-panel min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="eyebrow">Critical path topology &amp; before/after violation reduction</div>
          <div className="mt-1 text-sm text-muted-foreground">
            Click any route or row to trace shared logic stages; hover nodes for gate, wire, and ECO metrics
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`rounded-full px-3 py-1 font-mono text-[0.65rem] ${
              report.after_summary.new_cross_violations === 0
                ? "bg-pass/15 text-pass"
                : "bg-fail/15 text-fail"
            }`}
          >
            {report.after_summary.new_cross_violations} CROSS-VIOLATIONS
          </span>

          <div className="inline-flex rounded-xl border border-glass-border bg-background/60 p-1 font-mono text-[0.68rem]">
            <button
              type="button"
              onClick={() => setViewMode("before")}
              className={`rounded-lg px-3 py-1 transition-colors ${
                !isAfter
                  ? "bg-fail/20 text-fail border border-fail/40"
                  : "text-muted-foreground hover:text-foreground border border-transparent"
              }`}
            >
              Before Fix
            </button>
            <button
              type="button"
              onClick={() => setViewMode("after")}
              className={`rounded-lg px-3 py-1 transition-colors ${
                isAfter
                  ? "bg-pass/20 text-pass border border-pass/40"
                  : "text-muted-foreground hover:text-foreground border border-transparent"
              }`}
            >
              After ECO Fix
            </button>
          </div>
        </div>
      </div>

      {/* Interactive SVG Diagram */}
      <div className="mt-4 w-full rounded-xl border border-glass-border bg-background/40 p-2 sm:p-3">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1 font-mono text-[0.64rem] text-muted-foreground">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-fail" /> Setup Violation</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-spec" /> Hold Violation</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-classical" /> Dual Coupled</span>
            <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-pass" /> Closed / Pass</span>
          </div>
          <div>
            {hoveredStage
              ? `${hoveredStage.label}: ${
                  isAfter ? hoveredStage.after_delay_ps.toFixed(1) : hoveredStage.before_delay_ps.toFixed(1)
                } ps · ${
                  isAfter ? hoveredStage.after_leakage_nW.toFixed(3) : hoveredStage.before_leakage_nW.toFixed(3)
                } nW${hoveredStage.edited && isAfter ? ` · ECO: ${hoveredStage.eco_label}` : ""}`
              : selectedPath
                ? `Selected: ${selectedPath.label} (${
                    isAfter ? selectedPath.after_slack_ps.toFixed(1) : selectedPath.before_slack_ps.toFixed(1)
                  } ps slack)`
                : ""}
          </div>
        </div>

        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full block" role="img" aria-label="Critical path DAG diagram">
          {/* Launch FF & Capture FF */}
          <rect
            x={launchBox.x}
            y={launchBox.y}
            width={launchBox.w}
            height={launchBox.h}
            rx="12"
            fill="rgba(22,25,34,0.9)"
            stroke="rgba(255,255,255,0.16)"
          />
          <text x={launchBox.x + launchBox.w / 2} y={launchBox.y + 110} textAnchor="middle" fill="var(--foreground)" fontSize="11.5" fontWeight="600" fontFamily="var(--font-mono)">
            Launch
          </text>
          <text x={launchBox.x + launchBox.w / 2} y={launchBox.y + 126} textAnchor="middle" fill="var(--muted-foreground)" fontSize="10" fontFamily="var(--font-mono)">
            FF Bank
          </text>

          <rect
            x={captureBox.x}
            y={captureBox.y}
            width={captureBox.w}
            height={captureBox.h}
            rx="12"
            fill="rgba(22,25,34,0.9)"
            stroke="rgba(255,255,255,0.16)"
          />
          <text x={captureBox.x + captureBox.w / 2} y={captureBox.y + 110} textAnchor="middle" fill="var(--foreground)" fontSize="11.5" fontWeight="600" fontFamily="var(--font-mono)">
            Capture
          </text>
          <text x={captureBox.x + captureBox.w / 2} y={captureBox.y + 126} textAnchor="middle" fill="var(--muted-foreground)" fontSize="10" fontFamily="var(--font-mono)">
            FF Bank
          </text>

          {/* Path Wires */}
          {report.paths.map((p) => {
            const vType = isAfter ? p.after_violation_type : p.before_violation_type;
            const stroke = violationColor(vType);
            const isSelected = p.path_id === selectedPathId;
            const points: Array<{ x: number; y: number }> = [];
            const firstStage = stageMap[p.stage_ids[0]!];
            const lastStage = stageMap[p.stage_ids[p.stage_ids.length - 1]!];
            if (!firstStage || !lastStage) return null;

            const p0 = nodePos(firstStage);
            points.push({ x: launchBox.x + launchBox.w, y: p0.cy });
            for (const sid of p.stage_ids) {
              const st = stageMap[sid];
              if (!st) continue;
              const pos = nodePos(st);
              points.push({ x: pos.cx - nodeW / 2, y: pos.cy });
              points.push({ x: pos.cx + nodeW / 2, y: pos.cy });
            }
            const pLast = nodePos(lastStage);
            points.push({ x: captureBox.x, y: pLast.cy });

            const d = points
              .map((pt, idx) => `${idx === 0 ? "M" : "L"} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`)
              .join(" ");

            return (
              <path
                key={p.path_id}
                d={d}
                fill="none"
                stroke={stroke}
                strokeWidth={isSelected ? 3.2 : 1.7}
                opacity={isSelected ? 0.96 : 0.28}
                strokeDasharray={!isAfter && vType !== "PASS" ? "6 4" : undefined}
                className="cursor-pointer transition-all duration-150"
                onClick={() => setSelectedPathId(p.path_id)}
              />
            );
          })}

          {/* 10 Combinational Stages */}
          {report.stages.map((st) => {
            const { cx, cy } = nodePos(st);
            const x = cx - nodeW / 2;
            const y = cy - nodeH / 2;
            const inSelected = selectedPath?.stage_ids.includes(st.stage_id) ?? false;
            const vColor = isAfter
              ? st.edited
                ? "#34d399"
                : inSelected
                  ? violationColor(selectedPath?.after_violation_type ?? "PASS")
                  : "rgba(255,255,255,0.22)"
              : inSelected
                ? violationColor(selectedPath?.before_violation_type ?? "PASS")
                : "rgba(255,255,255,0.18)";

            const delayShown = isAfter ? st.after_delay_ps : st.before_delay_ps;

            return (
              <g
                key={st.stage_id}
                className="cursor-pointer"
                onMouseEnter={() => setHoveredStageId(st.stage_id)}
                onMouseLeave={() => setHoveredStageId(null)}
              >
                <rect
                  x={x}
                  y={y}
                  width={nodeW}
                  height={nodeH}
                  rx="10"
                  fill={inSelected ? "rgba(24,30,42,0.96)" : "rgba(18,20,28,0.92)"}
                  stroke={vColor}
                  strokeWidth={inSelected || (isAfter && st.edited) ? 2 : 1.2}
                />
                <text
                  x={cx}
                  y={cy - 4}
                  textAnchor="middle"
                  fill="var(--foreground)"
                  fontSize="10.5"
                  fontWeight="600"
                  fontFamily="var(--font-mono)"
                >
                  {st.label}
                </text>
                <text
                  x={cx}
                  y={cy + 12}
                  textAnchor="middle"
                  fill="var(--muted-foreground)"
                  fontSize="9"
                  fontFamily="var(--font-mono)"
                >
                  {delayShown.toFixed(1)} ps {isAfter && st.edited ? `(${st.delta_delay_ps >= 0 ? "+" : ""}${st.delta_delay_ps.toFixed(1)})` : ""}
                </text>

                {/* Inline ECO Badge in After mode */}
                {isAfter && st.edited && st.eco_badge && (
                  <g transform={`translate(${cx + nodeW / 2 - 4}, ${y - 7})`}>
                    <rect x="-54" y="-6" width="58" height="16" rx="5" fill="rgba(16,42,32,0.96)" stroke="#34d399" strokeWidth="1" />
                    <text x="-25" y="5" textAnchor="middle" fill="#34d399" fontSize="8.5" fontWeight="700" fontFamily="var(--font-mono)">
                      {st.eco_badge}
                    </text>
                  </g>
                )}
              </g>
            );
          })}
        </svg>
      </div>

      {/* Ranked Critical Path Table */}
      <div className="mt-4 overflow-x-auto rounded-xl border border-glass-border bg-background/40">
        <table className="w-full min-w-[780px] text-left font-mono text-xs">
          <thead>
            <tr className="border-b border-glass-border text-[0.62rem] uppercase tracking-[0.14em] text-muted-foreground">
              <th className="px-3.5 py-2.5">Path</th>
              <th className="px-3.5 py-2.5">Violation Type</th>
              <th className="px-3.5 py-2.5">Dominant Cause</th>
              <th className="px-3.5 py-2.5 text-right">Before Slack</th>
              <th className="px-3.5 py-2.5 text-right">After Slack</th>
              <th className="px-3.5 py-2.5">Applied ECO Fix</th>
              <th className="px-3.5 py-2.5 text-right">Status</th>
            </tr>
          </thead>
          <tbody>
            {report.paths.map((p) => {
              const bBadge = violationBadge(p.before_violation_type);
              const isSelected = p.path_id === selectedPathId;
              return (
                <tr
                  key={p.path_id}
                  onClick={() => setSelectedPathId(p.path_id)}
                  className={`border-b border-glass-border/60 last:border-b-0 cursor-pointer transition-colors ${
                    isSelected ? "bg-primary/10" : "hover:bg-background/60"
                  }`}
                >
                  <td className="px-3.5 py-2.5 font-medium text-foreground">{p.label}</td>
                  <td className="px-3.5 py-2.5">
                    <span className={`inline-block rounded-full px-2 py-0.5 text-[0.6rem] ${bBadge.cls}`}>
                      {p.check_kind} · {bBadge.label}
                    </span>
                  </td>
                  <td className="px-3.5 py-2.5 text-muted-foreground">{p.dominant_cause}</td>
                  <td className={`px-3.5 py-2.5 text-right ${p.before_slack_ps < 0 ? "text-fail" : "text-foreground"}`}>
                    {p.before_slack_ps >= 0 ? "+" : ""}
                    {p.before_slack_ps.toFixed(1)} ps
                  </td>
                  <td className={`px-3.5 py-2.5 text-right ${p.after_slack_ps >= 0 ? "text-pass" : "text-fail"}`}>
                    {p.after_slack_ps >= 0 ? "+" : ""}
                    {p.after_slack_ps.toFixed(1)} ps
                  </td>
                  <td className="px-3.5 py-2.5">
                    {p.applied_fixes.length > 0 ? (
                      <div className="flex flex-wrap gap-1">
                        {p.applied_fixes.map((fx, idx) => (
                          <span key={`${p.path_id}-fx-${idx}`} className="rounded-md bg-pass/15 px-2 py-0.5 text-[0.6rem] text-pass">
                            {fx}
                          </span>
                        ))}
                      </div>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </td>
                  <td className="px-3.5 py-2.5 text-right">
                    <span
                      className={`inline-block rounded-full px-2.5 py-0.5 text-[0.6rem] ${
                        p.closed ? "bg-pass/15 text-pass" : "bg-fail/15 text-fail"
                      }`}
                    >
                      {p.closed ? "PASS" : "VIOLATION"}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function CriticalPathsTab() {
  const [presetId, setPresetId] = useState<string>(fallbackData.default_preset);
  const [groverK, setGroverK] = useState<1 | 2>(2);
  const initialSnap = RUNS[fallbackData.default_preset]!["2"]!;
  const [tClkPs, setTClkPs] = useState<number>(initialSnap.t_clk_ps);
  const [report, setReport] = useState<CriticalPathsReport>(initialSnap);
  const [running, setRunning] = useState<boolean>(false);
  const [sourceNote, setSourceNote] = useState<string>(
    "Pre-computed 8-qubit Grover root-cause snapshot (offline ready)",
  );

  const selectPreset = (id: string) => {
    setPresetId(id);
    const snap = RUNS[id]?.[String(groverK)];
    if (snap) {
      setTClkPs(snap.t_clk_ps);
      setReport(snap);
      setSourceNote("Pre-computed 8-qubit Grover root-cause snapshot (offline ready)");
    }
  };

  const selectK = (k: 1 | 2) => {
    setGroverK(k);
    const snap = RUNS[presetId]?.[String(k)];
    if (snap && Math.abs(tClkPs - snap.t_clk_ps) < 0.5) {
      setReport(snap);
      setSourceNote("Pre-computed 8-qubit Grover root-cause snapshot (offline ready)");
    }
  };

  const runAudit = async () => {
    setRunning(true);
    try {
      const res = await fetch("/api/critical-paths/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preset: presetId,
          t_clk_ps: Number(tClkPs),
          grover_k: groverK,
          seed: 42,
        }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = (await res.json()) as CriticalPathsReport;
      setReport(data);
      setSourceNote("Live backend Qiskit StatevectorSampler Grover + ECO audit");
    } catch {
      const snap = RUNS[presetId]?.[String(groverK)] ?? initialSnap;
      setReport(snap);
      setTClkPs(snap.t_clk_ps);
      setSourceNote("Backend offline — displaying verified critical_paths.json");
    } finally {
      setRunning(false);
    }
  };

  const { before_summary: bSum, after_summary: aSum, grover_boost: boost, circuit_metrics: metrics } = report;
  const topSetup = report.setup_root_cause[0];
  const topHold = report.hold_root_cause[0];
  const peakBoost = Math.max(boost.setup_boost_x, boost.hold_boost_x);

  return (
    <div className="grid gap-5 lg:grid-cols-[310px_minmax(0,1fr)] items-start">
      {/* Left Control Panel */}
      <div className="rounded-2xl p-5 glass-panel lg:sticky lg:top-20 min-w-0">
        <div className="eyebrow">Critical path &amp; Grover controls</div>

        <div className="mt-4 flex flex-col gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => selectPreset(p.id)}
              className={`rounded-xl border p-3 text-left transition-colors ${
                presetId === p.id
                  ? "border-primary/60 bg-primary/10"
                  : "border-glass-border bg-card/40 hover:border-primary/30"
              }`}
            >
              <div className="flex items-center justify-between gap-2 text-sm font-medium">
                <span>{p.name}</span>
                <span className="font-mono text-[0.65rem] text-muted-foreground">{p.t_clk_ps} ps</span>
              </div>
              <div className="mt-1 text-[0.7rem] text-muted-foreground">{p.description}</div>
            </button>
          ))}
        </div>

        <div className="mt-5">
          <div className="mb-2 flex items-center justify-between text-sm">
            <span className="text-muted-foreground">Grover Iterations</span>
            <span className="font-mono text-xs text-primary">k = {groverK}</span>
          </div>
          <div className="grid grid-cols-2 gap-1.5 rounded-xl border border-glass-border bg-background/50 p-1 font-mono text-xs">
            {([1, 2] as const).map((k) => (
              <button
                key={k}
                type="button"
                onClick={() => selectK(k)}
                className={`rounded-lg py-1.5 transition-colors ${
                  groverK === k
                    ? "bg-primary/20 text-primary border border-primary/40"
                    : "text-muted-foreground hover:text-foreground border border-transparent"
                }`}
              >
                k = {k}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-5">
          <div className="mb-2.5 flex items-center justify-between text-sm">
            <span className="text-muted-foreground">Target Clock T_clk</span>
            <span className="font-mono text-xs text-foreground">
              {tClkPs.toFixed(0)} ps ({(1e6 / tClkPs).toFixed(0)} MHz)
            </span>
          </div>
          <Slider
            min={480}
            max={720}
            step={2}
            value={[tClkPs]}
            onValueChange={([v]) => v !== undefined && setTClkPs(v)}
          />
        </div>

        <div className="mt-6">
          <Button variant="hero" className="w-full gap-2" onClick={runAudit} disabled={running}>
            {running ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
            {running ? "Running Grover Audit…" : "Run Critical Path & Grover Audit"}
          </Button>
        </div>

        {/* Compact Qiskit Resource Pill */}
        <div className="mt-4 rounded-xl border border-primary/30 bg-primary/10 px-3 py-2.5 font-mono text-[0.65rem]">
          <div className="text-primary font-semibold">
            {metrics.num_qubits} Qubits · Grover k={metrics.grover_iterations} · Boost {peakBoost.toFixed(1)}×
          </div>
          <div className="mt-0.5 text-muted-foreground">
            {metrics.two_qubit_gate_count} 2Q gates · Transpiled depth {metrics.transpiled_depth}
          </div>
        </div>

        <div className="mt-3 font-mono text-[0.64rem] text-muted-foreground">{sourceNote}</div>
      </div>

      {/* Right Workspace Column */}
      <div className="space-y-5 min-w-0">
        {/* Top Row: 4 KPI Cards */}
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4 min-w-0">
          <div className="rounded-2xl border border-glass-border p-4 glass-panel min-w-0">
            <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">SETUP VIOLATIONS</div>
            <div className="mt-1.5 flex items-baseline gap-2 font-mono text-xl">
              <span className={bSum.setup_violations > 0 ? "text-fail" : "text-pass"}>{bSum.setup_violations}</span>
              <span className="text-xs text-muted-foreground">→</span>
              <span className={aSum.setup_violations === 0 ? "text-pass" : "text-fail"}>{aSum.setup_violations}</span>
            </div>
            <div className="mt-1 font-mono text-[0.66rem] text-muted-foreground">
              WNS {bSum.setup_wns_ps.toFixed(1)} → {aSum.setup_wns_ps.toFixed(1)} ps
            </div>
          </div>

          <div className="rounded-2xl border border-glass-border p-4 glass-panel min-w-0">
            <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">HOLD VIOLATIONS</div>
            <div className="mt-1.5 flex items-baseline gap-2 font-mono text-xl">
              <span className={bSum.hold_violations > 0 ? "text-spec" : "text-pass"}>{bSum.hold_violations}</span>
              <span className="text-xs text-muted-foreground">→</span>
              <span className={aSum.hold_violations === 0 ? "text-pass" : "text-fail"}>{aSum.hold_violations}</span>
            </div>
            <div className="mt-1 font-mono text-[0.66rem] text-muted-foreground">
              WNS {bSum.hold_wns_ps.toFixed(1)} → {aSum.hold_wns_ps.toFixed(1)} ps
            </div>
          </div>

          <div className="rounded-2xl border border-glass-border p-4 glass-panel min-w-0">
            <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">TOP SETUP DRIVER</div>
            <div className="mt-1.5 truncate font-mono text-lg text-fail">
              {topSetup ? `${shortFactor(topSetup.factor)} ${topSetup.pct.toFixed(1)}%` : "—"}
            </div>
            <div className="mt-1 font-mono text-[0.66rem] text-muted-foreground">
              {topSetup ? `+${topSetup.avg_ps_impact.toFixed(1)} ps avg setup loss` : ""}
            </div>
          </div>

          <div className="rounded-2xl border border-glass-border p-4 glass-panel min-w-0">
            <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">TOP HOLD DRIVER</div>
            <div className="mt-1.5 truncate font-mono text-lg text-spec">
              {topHold ? `${shortFactor(topHold.factor)} ${topHold.pct.toFixed(1)}%` : "—"}
            </div>
            <div className="mt-1 font-mono text-[0.66rem] text-muted-foreground">
              {topHold ? `+${topHold.avg_ps_impact.toFixed(1)} ps avg hold loss` : ""}
            </div>
          </div>
        </div>

        {/* Hero Row: 2-Column Split — Grover Root-Cause Pie Charts */}
        <div className="grid gap-5 xl:grid-cols-2 min-w-0">
          <RootCausePieCard
            title="SETUP VIOLATION ROOT CAUSES (GROVER-AMPLIFIED)"
            accentTone="setup"
            slices={report.setup_root_cause}
            p0={boost.setup_p0}
            pAmp={boost.setup_p_amplified}
            boostX={boost.setup_boost_x}
            topCorner={report.top_amplified_corners.setup[0]}
            cornerKind="SETUP"
          />
          <RootCausePieCard
            title="HOLD VIOLATION ROOT CAUSES (GROVER-AMPLIFIED)"
            accentTone="hold"
            slices={report.hold_root_cause}
            p0={boost.hold_p0}
            pAmp={boost.hold_p_amplified}
            boostX={boost.hold_boost_x}
            topCorner={report.top_amplified_corners.hold[0]}
            cornerKind="HOLD"
          />
        </div>

        {/* Bottom Full-Width Card: Critical Path Topology & Before/After Reduction */}
        <CriticalPathTopologyCard key={`${report.preset_id}-${report.t_clk_ps}`} report={report} />
      </div>
    </div>
  );
}
