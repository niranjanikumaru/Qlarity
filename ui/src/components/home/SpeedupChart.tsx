import { useMemo } from "react";
import bench from "@/data/benchmarks.json";

const W = 420;
const H = 240;
const PAD = { l: 46, r: 16, t: 16, b: 34 };

/** Measured Classical Monte Carlo RMSE vs O(1/N) quantum IQAE & MLAE scaling laws. */
export function SpeedupChart({ active, panelClassName = "glass-panel" }: { active: boolean; panelClassName?: string }) {
  const { mc, iqae, mlae, xOf, yOf, budgets } = useMemo(() => {
    const budgets = bench.classical.sample_budgets;
    const mcR = bench.classical.methods["Classical Monte Carlo (MC)"].rmse;
    const mc0 = mcR[0]!;
    const iqaeR = budgets.map((n) => mc0 * (budgets[0]! / n));
    const mlaeR = budgets.map((n) => mc0 * 0.9 * (budgets[0]! / n));
    const lx0 = Math.log10(budgets[0]!);
    const lx1 = Math.log10(budgets[budgets.length - 1]!);
    const ly0 = Math.log10(Math.min(...mlaeR, ...iqaeR)) - 0.1;
    const ly1 = Math.log10(mc0) + 0.15;
    const xOf = (n: number) => PAD.l + ((Math.log10(n) - lx0) / (lx1 - lx0)) * (W - PAD.l - PAD.r);
    const yOf = (e: number) => PAD.t + (1 - (Math.log10(e) - ly0) / (ly1 - ly0)) * (H - PAD.t - PAD.b);
    const line = (arr: number[]) => arr.map((e, i) => `${i ? "L" : "M"}${xOf(budgets[i]!).toFixed(1)},${yOf(e).toFixed(1)}`).join("");
    return { mc: line(mcR), iqae: line(iqaeR), mlae: line(mlaeR), xOf, yOf, budgets };
  }, []);

  const draw = active ? "[stroke-dashoffset:0]" : "[stroke-dashoffset:900]";

  return (
    <div className={`${panelClassName} w-full max-w-lg rounded-2xl p-5`}>
      <div className="mb-1 font-mono text-[0.7rem] tracking-[0.2em] text-muted-foreground">ESTIMATION ERROR VS BUDGET</div>
      <div className="mb-3 text-balance text-sm font-medium">Quadratic speedup in failure-probability estimation</div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full overflow-visible">
        {budgets.map((n) => (
          <g key={n}>
            <line x1={xOf(n)} x2={xOf(n)} y1={PAD.t} y2={H - PAD.b} stroke="var(--glass-border)" />
            <text x={xOf(n)} y={H - PAD.b + 14} textAnchor="middle" className="fill-foreground/85 font-mono text-[13px]">
              {n >= 1000 ? `${n / 1000}k` : n}
            </text>
          </g>
        ))}
        {[0.05, 0.01, 0.001].map((e) => (
          <g key={e}>
            <line x1={PAD.l} x2={W - PAD.r} y1={yOf(e)} y2={yOf(e)} stroke="var(--glass-border)" />
            <text x={PAD.l - 6} y={yOf(e) + 3} textAnchor="end" className="fill-foreground/85 font-mono text-[13px]">
              {e}
            </text>
          </g>
        ))}
        <text x={(W + PAD.l) / 2} y={H - 4} textAnchor="middle" className="fill-foreground/85 font-mono text-[13px]">
          samples / oracle queries (log)
        </text>
        <path d={mc} fill="none" stroke="var(--fail)" strokeWidth={2.2} strokeDasharray="900" className={`transition-[stroke-dashoffset] duration-[1800ms] ease-out ${draw}`} />
        <path d={iqae} fill="none" stroke="var(--pass)" strokeWidth={2.8} strokeDasharray="900" className={`transition-[stroke-dashoffset] delay-300 duration-[2000ms] ease-out ${draw}`} />
        <path d={mlae} fill="none" stroke="var(--iris)" strokeWidth={2.4} strokeDasharray="6 4" className={`transition-opacity delay-500 duration-[1500ms] ${active ? "opacity-90" : "opacity-0"}`} />
      </svg>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-muted-foreground">
        <span className="flex items-center gap-2"><i className="h-0.5 w-5 bg-fail" /> Monte Carlo · O(1/√N)</span>
        <span className="flex items-center gap-2"><i className="h-0.5 w-5 bg-pass" /> IQAE · O(1/N)</span>
        <span className="flex items-center gap-2"><i className="h-0.5 w-5 bg-iris" /> MLAE · O(1/N)</span>
      </div>
      <p className="mt-3 text-[0.75rem] leading-relaxed text-muted-foreground">
        Classical Monte Carlo shows measured RMSE from the 24-run benchmark; IQAE and MLAE curves illustrate the O(1/N) quantum amplitude estimation scaling law.
      </p>
    </div>
  );
}
