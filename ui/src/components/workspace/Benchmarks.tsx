import { useState } from "react";
import { SpeedupChart } from "@/components/home/SpeedupChart";
import run from "@/data/run.json";

const TARGET = run.target_yield;
const H = 260;

type Bar = {
  label: string;
  yield: number;
  ci: number[];
  decisionCi: number[];
  disagreementMass: number;
  exactYield: number;
  errorVsExact: number;
  queries: number;
  queryKind: "samples" | "oracle_calls";
  tone: "classical" | "iqae" | "mlae";
  decision: string;
};

function decisionPill(d: string) {
  if (d.startsWith("meets")) return { text: "MEETS", cls: "bg-pass/15 text-pass" };
  if (d.startsWith("misses")) return { text: "MISSES", cls: "bg-fail/15 text-fail" };
  return { text: "UNRESOLVED", cls: "bg-spec/15 text-spec" };
}

function badgePrefix(tone: Bar["tone"]) {
  if (tone === "iqae") return "IQAE";
  if (tone === "mlae") return "MLAE";
  return "MC";
}

function formatQueries(queries: number, kind: Bar["queryKind"]) {
  const n = queries.toLocaleString();
  return kind === "oracle_calls" ? `${n} oracle queries` : `${n} MC samples`;
}

function Bars({ groups }: { groups: { name: string; exactYield: number; disagreementMass: number; bars: Bar[] }[] }) {
  const lo = 0.5;
  const hi = 0.85;
  const clamp = (v: number) => Math.min(hi, Math.max(lo, v));
  const y = (v: number) => H - ((clamp(v) - lo) / (hi - lo)) * H;
  const hasEncodingExpansion = groups.some((g) => g.disagreementMass > 0);

  return (
    <div className="relative pl-10">
      <div className="absolute inset-y-0 left-0 w-10">
        {[0.5, 0.6, 0.7, 0.8].map((t) => (
          <span key={t} className="absolute right-2 -translate-y-1/2 font-mono text-[0.6rem] text-muted-foreground" style={{ top: y(t) }}>
            {t * 100}%
          </span>
        ))}
      </div>
      <div className="relative flex items-end gap-6 border-b border-glass-border" style={{ height: H }}>
        <div className="absolute inset-x-0 z-[1] border-t border-dashed border-spec" style={{ top: y(TARGET) }}>
          <span className="absolute -top-4 left-0 font-mono text-[0.6rem] text-spec">target {TARGET * 100}%</span>
        </div>
        {groups.map((g, gIdx) => {
          const tooltipAlign =
            groups.length > 1 && gIdx === groups.length - 1
              ? "right-0"
              : groups.length > 1 && gIdx === 0
                ? "left-0"
                : "left-1/2 -translate-x-1/2";
          return (
          <div key={g.name} className="flex h-full flex-1 items-end justify-center gap-2">
            {g.bars.map((b) => {
              const top = y(b.yield);
              const statLo = b.ci[0] ?? b.yield;
              const statHi = b.ci[1] ?? b.yield;
              const certLo = b.decisionCi[0] ?? statLo;
              const certHi = b.decisionCi[1] ?? statHi;
              const statTop = y(statHi);
              const statHeight = Math.max(2, y(statLo) - statTop);
              const certTop = y(certHi);
              const certHeight = Math.max(2, y(certLo) - certTop);
              const barColor =
                b.tone === "iqae" ? "bg-pass/85" : b.tone === "mlae" ? "bg-iris/85" : "bg-fail/85";
              const pill = decisionPill(b.decision);

              return (
                <div key={b.label} className="group relative flex h-full w-full max-w-12 flex-col justify-end hover:z-30">
                  <div
                    className={`w-full rounded-t-md transition-all duration-700 ${barColor}`}
                    style={{ height: H - top }}
                  />
                  {/* Outer certification CI whisker (includes ±disagreementMass encoding bound) */}
                  {b.disagreementMass > 0 && (
                    <>
                      <div
                        className="absolute left-1/2 z-[2] w-[2px] -translate-x-1/2 bg-spec/85"
                        style={{ top: certTop, height: certHeight }}
                      />
                      <div className="absolute left-1/2 z-[2] h-px w-2.5 -translate-x-1/2 bg-spec" style={{ top: certTop }} />
                      <div className="absolute left-1/2 z-[2] h-px w-2.5 -translate-x-1/2 bg-spec" style={{ top: certTop + certHeight }} />
                    </>
                  )}
                  {/* Inner 95% statistical CI whisker */}
                  <div
                    className="absolute left-1/2 z-[3] w-[1.5px] -translate-x-1/2 bg-foreground/90"
                    style={{ top: statTop, height: statHeight }}
                  />
                  <div className="absolute left-1/2 z-[3] h-px w-2 -translate-x-1/2 bg-foreground/90" style={{ top: statTop }} />
                  <div className="absolute left-1/2 z-[3] h-px w-2 -translate-x-1/2 bg-foreground/90" style={{ top: statTop + statHeight }} />

                  <div className={`pointer-events-none absolute bottom-full ${tooltipAlign} z-30 mb-2 hidden w-60 rounded-lg border border-glass-border bg-popover/95 p-3 font-mono text-[0.64rem] leading-relaxed shadow-2xl backdrop-blur-xl group-hover:block`}>
                    <div className="font-semibold text-foreground">{b.label}</div>
                    <div className="mt-1 flex justify-between text-muted-foreground">
                      <span>est. yield</span>
                      <span className="text-foreground">{(b.yield * 100).toFixed(2)}%</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>exact encoded</span>
                      <span>{(b.exactYield * 100).toFixed(2)}%</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>|est − exact|</span>
                      <span>{(b.errorVsExact * 100).toFixed(2)} pts</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>95% stat CI</span>
                      <span>[{(statLo * 100).toFixed(2)}%, {(statHi * 100).toFixed(2)}%]</span>
                    </div>
                    {b.disagreementMass > 0 && (
                      <div className="flex justify-between text-spec">
                        <span>cert CI (±{(b.disagreementMass * 100).toFixed(2)})</span>
                        <span>[{(certLo * 100).toFixed(2)}%, {(certHi * 100).toFixed(2)}%]</span>
                      </div>
                    )}
                    <div className="flex justify-between text-muted-foreground">
                      <span>cost</span>
                      <span className="text-foreground">{formatQueries(b.queries, b.queryKind)}</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>margin to {TARGET * 100}%</span>
                      <span>{((b.yield - TARGET) * 100).toFixed(2)} pts</span>
                    </div>
                    <div className={`mt-1 ${pill.cls.split(" ")[1]}`}>{b.decision}</div>
                  </div>
                </div>
              );
            })}
          </div>
          );
        })}
      </div>
      <div className="flex gap-6 pt-3">
        {groups.map((g) => (
          <div key={g.name} className="flex flex-1 flex-col items-center gap-1.5 text-center">
            <span className="text-xs text-muted-foreground">{g.name}</span>
            <span className="font-mono text-[0.58rem] text-muted-foreground/80">
              exact {(g.exactYield * 100).toFixed(2)}%{g.disagreementMass > 0 ? ` · ±${(g.disagreementMass * 100).toFixed(2)} δ` : ""}
            </span>
            <div className="flex flex-wrap justify-center gap-1">
              {g.bars.map((b) => {
                const p = decisionPill(b.decision);
                return (
                  <span key={b.label} className={`rounded-full px-2 py-0.5 font-mono text-[0.55rem] ${p.cls}`}>
                    {badgePrefix(b.tone)} · {p.text}
                  </span>
                );
              })}
            </div>
          </div>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-1.5 font-mono text-[0.62rem] text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <i className="inline-block h-2.5 w-[2px] bg-foreground/90" /> 95% statistical CI
        </span>
        {hasEncodingExpansion && (
          <span className="flex items-center gap-1.5 text-spec">
            <i className="inline-block h-2.5 w-[2px] bg-spec" /> Certification CI (stat CI ± encoding disagreement δ)
          </span>
        )}
      </div>
    </div>
  );
}

export function Benchmarks() {
  const [view, setView] = useState<"scenarios" | "estimators">("scenarios");
  const [scenario, setScenario] = useState(0);

  const scenarioGroups = run.scenarios.map((s) => {
    const mc = s.results.find((r) => r.method === "Monte Carlo")!;
    const iqae = s.results.find((r) => r.method === "IQAE")!;
    const mlae = s.results.find((r) => r.method === "MLAE");
    const makeBar = (r: (typeof s.results)[number], label: string, tone: Bar["tone"]): Bar => ({
      label,
      yield: r.yield,
      ci: r.ci,
      decisionCi: r.decision_ci ?? r.ci,
      disagreementMass: s.disagreement_mass ?? 0,
      exactYield: s.exact_encoded_yield,
      errorVsExact: r.error_vs_exact ?? Math.abs(r.yield - s.exact_encoded_yield),
      queries: r.queries,
      queryKind: r.query_kind === "oracle_calls" ? "oracle_calls" : "samples",
      tone,
      decision: r.decision,
    });
    const bars: Bar[] = [makeBar(mc, "Classical Monte Carlo", "classical"), makeBar(iqae, "Quantum IQAE", "iqae")];
    if (mlae) {
      bars.push(makeBar(mlae, "Quantum MLAE", "mlae"));
    }
    return {
      name: s.label,
      exactYield: s.exact_encoded_yield,
      disagreementMass: s.disagreement_mass ?? 0,
      bars,
    };
  });

  const sel = run.scenarios[scenario]!;
  const estimatorGroups = sel.results.map((r) => ({
    name: r.method,
    exactYield: sel.exact_encoded_yield,
    disagreementMass: sel.disagreement_mass ?? 0,
    bars: [
      {
        label: r.method,
        yield: r.yield,
        ci: r.ci,
        decisionCi: r.decision_ci ?? r.ci,
        disagreementMass: sel.disagreement_mass ?? 0,
        exactYield: sel.exact_encoded_yield,
        errorVsExact: r.error_vs_exact ?? Math.abs(r.yield - sel.exact_encoded_yield),
        queries: r.queries,
        queryKind: (r.query_kind === "oracle_calls" ? "oracle_calls" : "samples") as Bar["queryKind"],
        tone: r.method === "IQAE" ? ("iqae" as const) : r.method === "MLAE" ? ("mlae" as const) : ("classical" as const),
        decision: r.decision,
      },
    ],
  }));

  const summaryRows = (["Monte Carlo", "IQAE", "MLAE"] as const).map((method) => {
    const items = run.scenarios
      .map((s) => ({ s, r: s.results.find((x) => x.method === method) }))
      .filter((x): x is { s: (typeof run.scenarios)[number]; r: (typeof run.scenarios)[number]["results"][number] } => !!x.r);
    const active = view === "estimators" ? items.filter((x) => x.s.label === sel.label) : items;
    const meanErr = active.reduce((acc, x) => acc + (x.r.error_vs_exact ?? 0), 0) / Math.max(1, active.length);
    const meanQueries = Math.round(active.reduce((acc, x) => acc + x.r.queries, 0) / Math.max(1, active.length));
    const kind = active[0]?.r.query_kind === "oracle_calls" ? "oracle_calls" : "samples";
    return { method, meanErr, meanQueries, kind };
  });

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_minmax(0,460px)]">
      <div className="relative z-10 rounded-2xl p-5 glass-panel">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="eyebrow">Yield certification</div>
            <div className="mt-1 text-sm text-muted-foreground">Classical Monte Carlo vs Quantum IQAE & MLAE with 95% confidence & certification intervals</div>
          </div>
          <div className="flex rounded-full bg-secondary p-1 text-xs">
            {(["scenarios", "estimators"] as const).map((v) => (
              <button
                key={v}
                onClick={() => setView(v)}
                className={`rounded-full px-3 py-1.5 transition-colors ${view === v ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"}`}
              >
                {v === "scenarios" ? "Scenario comparison" : "Estimator resolution"}
              </button>
            ))}
          </div>
        </div>
        {view === "estimators" && (
          <div className="mb-6 flex flex-wrap gap-2">
            {run.scenarios.map((s, i) => (
              <button
                key={s.label}
                onClick={() => setScenario(i)}
                className={`rounded-full border px-3 py-1 text-xs transition-colors ${i === scenario ? "border-primary text-primary" : "border-glass-border text-muted-foreground hover:text-foreground"}`}
              >
                {s.label}
              </button>
            ))}
          </div>
        )}
        <div className="mt-8">
          <Bars groups={view === "scenarios" ? scenarioGroups : estimatorGroups} />
        </div>
        <div className="mt-4 grid gap-2 border-t border-glass-border pt-3 sm:grid-cols-3">
          {summaryRows.map((row) => (
            <div key={row.method} className="rounded-xl border border-glass-border bg-background/40 px-3 py-2 font-mono text-[0.65rem]">
              <div className="text-muted-foreground">
                {row.method} · {view === "scenarios" ? "4-scenario avg" : sel.label}
              </div>
              <div className="mt-0.5 flex items-baseline justify-between gap-2 text-foreground">
                <span>err {(row.meanErr * 100).toFixed(2)} pts</span>
                <span className="text-muted-foreground">
                  {row.meanQueries.toLocaleString()} {row.kind === "oracle_calls" ? "queries" : "samples"}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
      <SpeedupChart active panelClassName="glass-panel relative z-0" />
    </div>
  );
}
