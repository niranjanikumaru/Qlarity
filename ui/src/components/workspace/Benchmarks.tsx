import { useState } from "react";
import { SpeedupChart } from "@/components/home/SpeedupChart";
import run from "@/data/run.json";

const TARGET = run.target_yield;
const H = 260;

type Bar = { label: string; yield: number; ci: number[]; tone: "classical" | "quantum" | "neutral"; decision: string };

function decisionPill(d: string) {
  if (d.startsWith("meets")) return { text: "MEETS", cls: "bg-pass/15 text-pass" };
  if (d.startsWith("misses")) return { text: "MISSES", cls: "bg-fail/15 text-fail" };
  return { text: "UNRESOLVED", cls: "bg-spec/15 text-spec" };
}

function Bars({ groups }: { groups: { name: string; bars: Bar[] }[] }) {
  const lo = 0.5;
  const hi = 0.85;
  const y = (v: number) => H - ((v - lo) / (hi - lo)) * H;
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
        <div className="absolute inset-x-0 border-t border-dashed border-spec" style={{ top: y(TARGET) }}>
          <span className="absolute -top-4 left-0 font-mono text-[0.6rem] text-spec">target {TARGET * 100}%</span>
        </div>
        {groups.map((g) => (
          <div key={g.name} className="flex h-full flex-1 items-end justify-center gap-2">
            {g.bars.map((b) => {
              const top = y(b.yield);
              return (
                <div key={b.label} className="group relative flex h-full w-full max-w-12 flex-col justify-end">
                  <div
                    className={`w-full rounded-t-md transition-all duration-700 ${b.tone === "quantum" ? "bg-pass/85" : b.tone === "classical" ? "bg-fail/85" : "bg-fail-bright/60"}`}
                    style={{ height: H - top }}
                  />
                  {/* CI whisker */}
                  <div
                    className="absolute left-1/2 w-px -translate-x-1/2 bg-foreground/70"
                    style={{ top: y(b.ci[1] ?? b.yield), height: Math.max(1, y(b.ci[0] ?? b.yield) - y(b.ci[1] ?? b.yield)) }}
                  />
                  <div className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 hidden w-44 -translate-x-1/2 rounded-lg p-2.5 font-mono text-[0.65rem] glass-panel group-hover:block">
                    <div className="text-foreground">{b.label}</div>
                    <div className="text-muted-foreground">yield {(b.yield * 100).toFixed(2)}%</div>
                    <div className="text-muted-foreground">margin {((b.yield - TARGET) * 100).toFixed(2)} pts</div>
                    <div className={decisionPill(b.decision).cls.split(" ")[1]}>{b.decision}</div>
                  </div>
                </div>
              );
            })}
          </div>
        ))}
      </div>
      <div className="flex gap-6 pt-3">
        {groups.map((g) => (
          <div key={g.name} className="flex flex-1 flex-col items-center gap-1.5 text-center">
            <span className="text-xs text-muted-foreground">{g.name}</span>
            <div className="flex flex-wrap justify-center gap-1">
              {g.bars
                .filter((b) => b.tone !== "neutral")
                .map((b) => {
                  const p = decisionPill(b.decision);
                  return (
                    <span key={b.label} className={`rounded-full px-2 py-0.5 font-mono text-[0.55rem] ${p.cls}`}>
                      {b.tone === "quantum" ? "Q" : "MC"} · {p.text}
                    </span>
                  );
                })}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function Benchmarks() {
  const [view, setView] = useState<"scenarios" | "estimators">("scenarios");
  const [scenario, setScenario] = useState(0);

  const scenarioGroups = run.scenarios.map((s) => {
    const mc = s.results.find((r) => r.method === "Monte Carlo")!;
    const q = s.results.find((r) => r.method === "IQAE")!;
    return {
      name: s.label,
      bars: [
        { label: "Classical Monte Carlo", yield: mc.yield, ci: mc.ci, tone: "classical" as const, decision: mc.decision },
        { label: "Quantum IQAE", yield: q.yield, ci: q.ci, tone: "quantum" as const, decision: q.decision },
      ],
    };
  });
  const sel = run.scenarios[scenario]!;
  const estimatorGroups = sel.results.map((r) => ({
    name: r.method,
    bars: [
      {
        label: r.method,
        yield: r.yield,
        ci: r.ci,
        tone: r.method === "IQAE" ? ("quantum" as const) : r.method === "Monte Carlo" || r.method === "Importance sampling" ? ("classical" as const) : ("neutral" as const),
        decision: r.decision,
      },
    ],
  }));

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_minmax(0,460px)]">
      <div className="rounded-2xl p-5 glass-panel">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="eyebrow">Yield certification</div>
            <div className="mt-1 text-sm text-muted-foreground">Bars show estimated yield with 95% confidence intervals</div>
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
      </div>
      <SpeedupChart active />
    </div>
  );
}
