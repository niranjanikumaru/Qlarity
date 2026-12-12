import { Activity, Cpu, Loader2, Play, Sparkles, Zap } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import fallbackData from "@/data/timing_closure.json";

type EstimatorStats = {
  method: string;
  p_fail: number;
  ci: number[];
  oracle_queries: number;
  error_vs_exact: number;
  elapsed_s: number;
};

type CircuitResources = {
  num_qubits: number;
  transpiled_depth: number;
  two_qubit_gate_count: number;
  raw_depth: number;
};

type TimingClosureReport = {
  preset_id: string;
  preset_name: string;
  t_clk_ps: number;
  i_leak_limit_nW: number;
  nominal_traversal_note: string;
  before: {
    setup_wns_ps: number;
    setup_tns_ps: number;
    min_setup_slack_ps: number;
    hold_wns_ps: number;
    hold_tns_ps: number;
    min_hold_slack_ps: number;
    setup_violations: number;
    hold_violations: number;
    total_leakage_nW: number;
    exact_p_fail: number;
    mlae: EstimatorStats;
    iqae: EstimatorStats;
    monte_carlo: EstimatorStats;
    oracle_resources: CircuitResources;
  };
  after: {
    setup_wns_ps: number;
    setup_tns_ps: number;
    min_setup_slack_ps: number;
    hold_wns_ps: number;
    hold_tns_ps: number;
    min_hold_slack_ps: number;
    setup_violations: number;
    hold_violations: number;
    total_leakage_nW: number;
    leakage_delta_nW: number;
    leakage_delta_pct: number;
    within_leakage_budget: boolean;
    exact_p_fail: number;
    mlae: EstimatorStats;
    iqae: EstimatorStats;
    monte_carlo: EstimatorStats;
    oracle_resources: CircuitResources;
  };
  grover_search: {
    grover_iterations: number;
    shots: number;
    baseline_failure_hit_rate: number;
    amplified_failure_hit_rate: number;
    amplification_gain: number;
    top_amplified_corners: {
      delta_vth_mV: number;
      delta_leff_nm: number;
      prior_prob: number;
      grover_samples: number;
      grover_share: number;
      worst_path: string;
      worst_path_kind: string;
    }[];
    circuit_resources: CircuitResources;
  };
  qaoa_optimization: {
    n_qubits: number;
    reps: number;
    bottleneck_stages: string[];
    selected_classes: Record<string, string>;
    applied_actions: { stage_id: string; new_class: string; action: string }[];
    qaoa_approx_ratio: number;
    greedy_approx_ratio: number;
    circuit_resources: CircuitResources;
  };
  paths: {
    path_id: string;
    label: string;
    type: string;
    stages: string[];
    before_slack_ps: number;
    after_slack_ps: number;
    delta_slack_ps: number;
    applied_fix: string;
    before_status: string;
    after_status: string;
  }[];
};

type PresetMeta = {
  id: string;
  name: string;
  description: string;
  t_clk_ps: number;
  i_leak_limit_nW: number;
};

const PRESETS: PresetMeta[] = fallbackData.presets;
const RUNS_BY_PRESET = fallbackData.runs as unknown as Record<string, TimingClosureReport>;

function pct(p: number): string {
  return `${(p * 100).toFixed(2)}%`;
}

function slackTone(slack: number): string {
  if (slack < 0) return "text-fail";
  if (slack < 12) return "text-spec";
  return "text-pass";
}

function StatusBadge({ status }: { status: string }) {
  const isPass = status === "PASS";
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 font-mono text-[0.6rem] ${
        isPass ? "bg-pass/15 text-pass" : "bg-fail/15 text-fail"
      }`}
    >
      {status}
    </span>
  );
}

export function TimingClosureTab() {
  const defaultPreset = fallbackData.default_preset;
  const [presetId, setPresetId] = useState<string>(defaultPreset);
  const [tClkPs, setTClkPs] = useState<number>(RUNS_BY_PRESET[defaultPreset]!.t_clk_ps);
  const [report, setReport] = useState<TimingClosureReport>(RUNS_BY_PRESET[defaultPreset]!);
  const [running, setRunning] = useState<boolean>(false);
  const [sourceNote, setSourceNote] = useState<string>("Pre-computed quantum timing closure snapshot (offline ready)");

  const selectPreset = (id: string) => {
    setPresetId(id);
    const snap = RUNS_BY_PRESET[id];
    if (snap) {
      setTClkPs(snap.t_clk_ps);
      setReport(snap);
      setSourceNote("Pre-computed quantum timing closure snapshot (offline ready)");
    }
  };

  const runClosure = async () => {
    setRunning(true);
    try {
      const res = await fetch("/api/timing/analyze-and-optimize", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          preset: presetId,
          t_clk_ps: Number(tClkPs),
          n_qaoa_stages: 4,
          qaoa_reps: 2,
          seed: 42,
        }),
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = (await res.json()) as TimingClosureReport;
      setReport(data);
      setSourceNote("Live backend Qiskit StatevectorSampler run (MLAE + IQAE + Grover + CVaR-QAOA)");
    } catch {
      const snap = RUNS_BY_PRESET[presetId] ?? RUNS_BY_PRESET[defaultPreset]!;
      setReport(snap);
      setTClkPs(snap.t_clk_ps);
      setSourceNote("Backend unreachable — displaying verified pre-computed timing_closure.json");
    } finally {
      setRunning(false);
    }
  };

  const { before, after, grover_search: grover, qaoa_optimization: qaoa, paths } = report;
  const beforeEst: EstimatorStats[] = [before.mlae, before.iqae, before.monte_carlo];
  const afterEst: EstimatorStats[] = [after.mlae, after.iqae, after.monte_carlo];
  const oracleRes: CircuitResources = before.oracle_resources;
  const qaoaRes: CircuitResources = qaoa.circuit_resources;

  return (
    <div className="space-y-5">
      {/* Control + KPI Top Row */}
      <div className="grid gap-5 lg:grid-cols-[minmax(0,360px)_1fr]">
        <div className="rounded-2xl p-5 glass-panel">
          <div className="eyebrow">Timing closure controls</div>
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
            <div className="mb-2.5 flex items-center justify-between text-sm">
              <span className="text-muted-foreground">Target clock period T_clk</span>
              <span className="font-mono">{tClkPs.toFixed(0)} ps ({(1e6 / tClkPs).toFixed(0)} MHz)</span>
            </div>
            <Slider
              min={470}
              max={575}
              step={2}
              value={[tClkPs]}
              onValueChange={([v]) => v !== undefined && setTClkPs(v)}
            />
          </div>

          <div className="mt-6">
            <Button variant="hero" className="w-full gap-2" onClick={runClosure} disabled={running}>
              {running ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
              {running ? "Running Quantum Timing Closure…" : "Run Quantum Timing Closure"}
            </Button>
          </div>
          <div className="mt-3 font-mono text-[0.64rem] text-muted-foreground">{sourceNote}</div>
        </div>

        {/* Before vs After KPI Cards */}
        <div className="rounded-2xl p-5 glass-panel">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="eyebrow">Before vs. after quantum timing closure</div>
              <div className="mt-1 text-sm text-muted-foreground">
                Coupled Sakurai–Newton timing, congestion delay &amp; sub-threshold leakage closure
              </div>
            </div>
            <span
              className={`rounded-full px-3 py-1 font-mono text-[0.65rem] ${
                after.within_leakage_budget && after.setup_violations === 0 && after.hold_violations === 0
                  ? "bg-pass/15 text-pass"
                  : "bg-spec/15 text-spec"
              }`}
            >
              {after.setup_violations === 0 && after.hold_violations === 0 ? "TIMING CLOSED" : "RESIDUAL RISK"}
            </span>
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            <div className="rounded-xl border border-glass-border bg-background/40 p-3.5">
              <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">SETUP WNS</div>
              <div className="mt-1.5 flex items-baseline gap-2 font-mono text-lg">
                <span className="text-fail">{before.setup_wns_ps.toFixed(2)}</span>
                <span className="text-xs text-muted-foreground">→</span>
                <span className={slackTone(after.setup_wns_ps)}>{after.setup_wns_ps.toFixed(2)} ps</span>
              </div>
              <div className="mt-1 font-mono text-[0.64rem] text-muted-foreground">
                min slack +{after.min_setup_slack_ps.toFixed(1)} ps
              </div>
            </div>

            <div className="rounded-xl border border-glass-border bg-background/40 p-3.5">
              <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">HOLD WNS</div>
              <div className="mt-1.5 flex items-baseline gap-2 font-mono text-lg">
                <span className="text-fail">{before.hold_wns_ps.toFixed(2)}</span>
                <span className="text-xs text-muted-foreground">→</span>
                <span className={slackTone(after.hold_wns_ps)}>{after.hold_wns_ps.toFixed(2)} ps</span>
              </div>
              <div className="mt-1 font-mono text-[0.64rem] text-muted-foreground">
                min slack +{after.min_hold_slack_ps.toFixed(1)} ps
              </div>
            </div>

            <div className="rounded-xl border border-glass-border bg-background/40 p-3.5">
              <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">STAT. FAILURE (MLAE)</div>
              <div className="mt-1.5 flex items-baseline gap-2 font-mono text-lg">
                <span className="text-fail">{pct(before.mlae.p_fail)}</span>
                <span className="text-xs text-muted-foreground">→</span>
                <span className="text-pass">{pct(after.mlae.p_fail)}</span>
              </div>
              <div className="mt-1 font-mono text-[0.64rem] text-muted-foreground">
                IQAE {pct(before.iqae.p_fail)} → {pct(after.iqae.p_fail)}
              </div>
            </div>

            <div className="rounded-xl border border-glass-border bg-background/40 p-3.5">
              <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">LEAKAGE POWER Δ</div>
              <div className="mt-1.5 font-mono text-lg text-foreground">
                {after.leakage_delta_nW >= 0 ? "+" : ""}
                {after.leakage_delta_nW.toFixed(2)} nW
              </div>
              <div className="mt-1 font-mono text-[0.64rem] text-muted-foreground">
                {after.total_leakage_nW.toFixed(2)} / {report.i_leak_limit_nW.toFixed(1)} nW budget
              </div>
            </div>

            <div className="rounded-xl border border-glass-border bg-background/40 p-3.5">
              <div className="font-mono text-[0.6rem] tracking-[0.16em] text-muted-foreground">QAOA APPROX. RATIO</div>
              <div className="mt-1.5 font-mono text-lg text-pass">{(qaoa.qaoa_approx_ratio * 100).toFixed(1)}%</div>
              <div className="mt-1 font-mono text-[0.64rem] text-muted-foreground">
                Greedy {(qaoa.greedy_approx_ratio * 100).toFixed(1)}% · {qaoa.n_qubits}q QUBO
              </div>
            </div>
          </div>

          <div className="mt-4 rounded-xl border border-glass-border bg-background/40 px-3.5 py-2.5 font-mono text-[0.65rem] text-muted-foreground">
            <span className="text-iris">Methodology note:</span> {report.nominal_traversal_note}
          </div>
        </div>
      </div>

      {/* Critical Path Table + Quantum Evidence Panel */}
      <div className="grid gap-5 xl:grid-cols-[1.25fr_1fr]">
        {/* Critical Path Table */}
        <div className="rounded-2xl p-5 glass-panel">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="eyebrow flex items-center gap-2">
                <Activity className="size-3.5" /> Critical paths &amp; QAOA corrective actions
              </div>
              <div className="mt-1 text-xs text-muted-foreground">
                Deterministic O(V + E) path ranking across setup, hold &amp; shared crossbar bottlenecks
              </div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-[0.68rem]">
              <thead>
                <tr className="border-b border-glass-border text-muted-foreground">
                  <th className="pb-2 pr-3 font-medium">Path</th>
                  <th className="pb-2 pr-3 font-medium">Type</th>
                  <th className="pb-2 pr-3 text-right font-medium">Before</th>
                  <th className="pb-2 pr-3 text-right font-medium">After</th>
                  <th className="pb-2 pr-3 font-medium">Applied Quantum Fix</th>
                  <th className="pb-2 text-right font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-glass-border/60">
                {paths.map((p) => (
                  <tr key={p.path_id} className="hover:bg-background/30">
                    <td className="py-2 pr-3">
                      <div className="font-semibold text-foreground">{p.label}</div>
                      <div className="text-[0.58rem] text-muted-foreground">{p.stages.join(" → ")}</div>
                    </td>
                    <td className="py-2 pr-3">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[0.58rem] ${
                          p.type === "Setup" ? "bg-iris/15 text-iris" : "bg-spec/15 text-spec"
                        }`}
                      >
                        {p.type}
                      </span>
                    </td>
                    <td className={`py-2 pr-3 text-right ${slackTone(p.before_slack_ps)}`}>
                      {p.before_slack_ps.toFixed(1)} ps
                    </td>
                    <td className={`py-2 pr-3 text-right ${slackTone(p.after_slack_ps)}`}>
                      {p.after_slack_ps.toFixed(1)} ps
                    </td>
                    <td className="py-2 pr-3 text-foreground/90">{p.applied_fix}</td>
                    <td className="py-2 text-right">
                      <StatusBadge status={p.after_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Quantum Evidence Panel */}
        <div className="space-y-5">
          {/* Estimator comparison */}
          <div className="rounded-2xl p-5 glass-panel">
            <div className="eyebrow flex items-center gap-2">
              <Sparkles className="size-3.5" /> Quantum evidence: MLAE / IQAE vs Monte Carlo
            </div>
            <div className="mt-3 grid gap-2.5 sm:grid-cols-2">
              <div className="rounded-xl border border-glass-border bg-background/40 p-3">
                <div className="font-mono text-[0.6rem] tracking-[0.15em] text-muted-foreground">PRE-OPT FAILURE (EXACT {pct(before.exact_p_fail)})</div>
                <div className="mt-2 space-y-1.5 font-mono text-[0.66rem]">
                  {beforeEst.map((e) => (
                    <div key={e.method} className="flex items-center justify-between gap-2">
                      <span className="text-muted-foreground">{e.method}</span>
                      <span className="text-foreground">
                        {pct(e.p_fail)} · {e.oracle_queries.toLocaleString()} q
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="rounded-xl border border-glass-border bg-background/40 p-3">
                <div className="font-mono text-[0.6rem] tracking-[0.15em] text-muted-foreground">POST-OPT VERIFICATION (EXACT {pct(after.exact_p_fail)})</div>
                <div className="mt-2 space-y-1.5 font-mono text-[0.66rem]">
                  {afterEst.map((e) => (
                    <div key={e.method} className="flex items-center justify-between gap-2">
                      <span className="text-muted-foreground">{e.method}</span>
                      <span className="text-pass">
                        {pct(e.p_fail)} · {e.oracle_queries.toLocaleString()} q
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            {/* Grover Amplified Corners */}
            <div className="mt-4 rounded-xl border border-glass-border bg-background/40 p-3">
              <div className="flex items-center justify-between font-mono text-[0.62rem]">
                <span className="flex items-center gap-1.5 text-iris">
                  <Zap className="size-3.5" /> GROVER CORNER SEARCH (k={grover.grover_iterations})
                </span>
                <span className="text-pass">
                  {pct(grover.baseline_failure_hit_rate)} → {pct(grover.amplified_failure_hit_rate)} ({grover.amplification_gain}x)
                </span>
              </div>
              <div className="mt-2 space-y-1 font-mono text-[0.62rem] text-muted-foreground">
                {grover.top_amplified_corners.slice(0, 3).map((c, idx) => (
                  <div key={idx} className="flex items-center justify-between gap-2">
                    <span>
                      δVth {c.delta_vth_mV >= 0 ? "+" : ""}
                      {c.delta_vth_mV} mV, δL {c.delta_leff_nm >= 0 ? "+" : ""}
                      {c.delta_leff_nm} nm
                    </span>
                    <span className="text-foreground">
                      {c.worst_path} ({pct(c.grover_share)} hits)
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* Qiskit Hardware Resource Counts */}
            <div className="mt-4 grid grid-cols-2 gap-2.5 font-mono text-[0.64rem]">
              <div className="rounded-xl border border-glass-border bg-background/40 p-3">
                <div className="flex items-center gap-1.5 text-muted-foreground">
                  <Cpu className="size-3.5" /> AE / GROVER CIRCUIT
                </div>
                <div className="mt-1.5 text-foreground">
                  {oracleRes.num_qubits} qubits · {oracleRes.two_qubit_gate_count} 2Q · depth {oracleRes.transpiled_depth}
                </div>
              </div>
              <div className="rounded-xl border border-glass-border bg-background/40 p-3">
                <div className="flex items-center gap-1.5 text-muted-foreground">
                  <Cpu className="size-3.5" /> QAOA REPAIR (reps={qaoa.reps})
                </div>
                <div className="mt-1.5 text-foreground">
                  {qaoaRes.num_qubits} qubits · {qaoaRes.two_qubit_gate_count} 2Q · depth {qaoaRes.transpiled_depth}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
