import { useEffect, useMemo, useRef } from "react";
import { deviationFor, I_LIMIT_A, ioff, ion, PARAMS, sweepValue, type ParamKind } from "@/lib/sim/device";

const W = 380;
const H = 190;
const PAD = { l: 44, r: 14, t: 14, b: 28 };
const TRACE_N = 90;
const TRACE_H = 46;

function fmtAmp(a: number) {
  return `${(a * 1e12).toFixed(1)} pA`;
}

/** Ioff vs parameter curve with a live operating point synced to the 3D chip, plus a time trace. */
export function ParamGraph({ kind }: { kind: ParamKind }) {
  const p = PARAMS[kind];
  const { path, yOf, xOf, yLimit, ticks } = useMemo(() => {
    const N = 80;
    const pts: [number, number][] = [];
    for (let i = 0; i <= N; i++) {
      const v = p.min + ((p.max - p.min) * i) / N;
      pts.push([v, Math.log10(ioff(deviationFor(kind, v)))]);
    }
    const ys = pts.map((q) => q[1]).concat(Math.log10(I_LIMIT_A));
    const lo = Math.min(...ys) - 0.15;
    const hi = Math.max(...ys) + 0.15;
    const xOf = (v: number) => PAD.l + ((v - p.min) / (p.max - p.min)) * (W - PAD.l - PAD.r);
    const yOf = (ly: number) => PAD.t + (1 - (ly - lo) / (hi - lo)) * (H - PAD.t - PAD.b);
    const path = pts.map(([x, y], i) => `${i ? "L" : "M"}${xOf(x).toFixed(1)},${yOf(y).toFixed(1)}`).join("");
    const ticks = [Math.ceil(lo * 2) / 2, Math.floor(hi * 2) / 2].filter((v, i, a) => a.indexOf(v) === i);
    return { path, yOf, xOf, yLimit: yOf(Math.log10(I_LIMIT_A)), ticks };
  }, [kind, p]);

  const dot = useRef<SVGCircleElement>(null);
  const ring = useRef<SVGCircleElement>(null);
  const vline = useRef<SVGLineElement>(null);
  const trace = useRef<SVGPolylineElement>(null);
  const traceOk = useRef<SVGPolylineElement>(null);
  const valEl = useRef<HTMLSpanElement>(null);
  const ioffEl = useRef<HTMLSpanElement>(null);
  const ratioEl = useRef<HTMLSpanElement>(null);
  const statusEl = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const hist: number[] = [];
    let raf = 0;
    let last = 0;
    const lo = Math.log10(I_LIMIT_A) - 0.9;
    const hi = Math.log10(I_LIMIT_A) + 0.9;
    const loop = (now: number) => {
      raf = requestAnimationFrame(loop);
      if (now - last < 33) return;
      last = now;
      const v = sweepValue(kind, now / 1000);
      const dev = deviationFor(kind, v);
      const I = ioff(dev);
      const ok = I < I_LIMIT_A;
      const x = xOf(v);
      const y = yOf(Math.log10(I));
      const color = ok ? "var(--pass)" : "var(--fail)";
      dot.current?.setAttribute("cx", x.toFixed(1));
      dot.current?.setAttribute("cy", y.toFixed(1));
      dot.current?.setAttribute("fill", color);
      ring.current?.setAttribute("cx", x.toFixed(1));
      ring.current?.setAttribute("cy", y.toFixed(1));
      ring.current?.setAttribute("stroke", color);
      vline.current?.setAttribute("x1", x.toFixed(1));
      vline.current?.setAttribute("x2", x.toFixed(1));
      hist.push(Math.log10(I));
      if (hist.length > TRACE_N) hist.shift();
      const pts = hist
        .map((ly, i) => {
          const tx = (i / (TRACE_N - 1)) * W;
          const ty = TRACE_H - ((Math.min(hi, Math.max(lo, ly)) - lo) / (hi - lo)) * TRACE_H;
          return `${tx.toFixed(1)},${ty.toFixed(1)}`;
        })
        .join(" ");
      trace.current?.setAttribute("points", pts);
      traceOk.current?.setAttribute("points", pts);
      if (valEl.current) valEl.current.textContent = `${v >= 0 ? "+" : ""}${v.toFixed(kind === "Tox" ? 3 : 1)} ${p.unit}`;
      if (ioffEl.current) ioffEl.current.textContent = fmtAmp(I);
      if (ratioEl.current) ratioEl.current.textContent = `10^${Math.log10(ion(dev) / I).toFixed(2)}`;
      if (statusEl.current) {
        statusEl.current.textContent = ok ? "PASS" : "LEAK FAIL";
        statusEl.current.dataset["ok"] = String(ok);
      }
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [kind, p, xOf, yOf]);

  return (
    <div className="glass-convex w-full max-w-md rounded-2xl p-5">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <div className="whitespace-nowrap font-mono text-[0.7rem] tracking-[0.14em] text-muted-foreground">
            {p.symbol} SWEEP · NOMINAL {p.nominal} {p.unit === "mV" ? "mV" : p.unit}
          </div>
          <div className="text-balance text-sm font-medium">Standby leakage vs {p.label.toLowerCase()}</div>
        </div>
        <span
          ref={statusEl}
          className="shrink-0 whitespace-nowrap rounded-full px-2.5 py-1 font-mono text-[0.68rem] tracking-wider data-[ok=false]:bg-fail data-[ok=false]:text-background data-[ok=true]:bg-pass data-[ok=true]:text-background"
        >
          PASS
        </span>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="w-full overflow-visible">
        <defs>
          {/* leakage curve is red above the spec limit and green below it */}
          <clipPath id={`over-${kind}`}>
            <rect x={0} y={-20} width={W} height={yLimit + 20} />
          </clipPath>
          <clipPath id={`under-${kind}`}>
            <rect x={0} y={yLimit} width={W} height={H} />
          </clipPath>
        </defs>
        <rect x={PAD.l} y={PAD.t} width={W - PAD.l - PAD.r} height={Math.max(0, yLimit - PAD.t)} fill="var(--fail)" opacity={0.08} />
        {[0.25, 0.5, 0.75].map((f) => (
          <line key={f} x1={PAD.l + f * (W - PAD.l - PAD.r)} x2={PAD.l + f * (W - PAD.l - PAD.r)} y1={PAD.t} y2={H - PAD.b} stroke="var(--glass-border)" />
        ))}
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={yOf(t)} y2={yOf(t)} stroke="var(--glass-border)" />
            <text x={PAD.l - 6} y={yOf(t) + 3} textAnchor="end" className="fill-foreground/85 font-mono text-[12px]">
              1e{t.toFixed(1)}
            </text>
          </g>
        ))}
        <line x1={PAD.l} x2={W - PAD.r} y1={yLimit} y2={yLimit} stroke="var(--fail)" strokeDasharray="5 4" strokeWidth={1.4} />
        <text x={W - PAD.r} y={yLimit - 5} textAnchor="end" className="fill-fail-bright font-mono text-[11px]">
          I_spec 125 pA
        </text>
        <path d={path} fill="none" stroke="var(--fail)" strokeWidth={2.4} clipPath={`url(#over-${kind})`} />
        <path d={path} fill="none" stroke="var(--pass)" strokeWidth={2.4} clipPath={`url(#under-${kind})`} />
        <line ref={vline} y1={PAD.t} y2={H - PAD.b} stroke="var(--pearl)" strokeOpacity={0.25} />
        <circle ref={ring} r={10} fill="none" strokeWidth={1.5} opacity={0.5} />
        <circle ref={dot} r={4.5} />
        <text x={PAD.l} y={H - 8} className="fill-foreground/85 font-mono text-[12px]">
          {p.min} {p.unit}
        </text>
        <text x={W - PAD.r} y={H - 8} textAnchor="end" className="fill-foreground/85 font-mono text-[12px]">
          +{p.max} {p.unit}
        </text>
        <text x={(W + PAD.l) / 2} y={H - 8} textAnchor="middle" className="fill-foreground/85 font-mono text-[12px]">
          {p.symbol}
        </text>
      </svg>

      <div className="mt-2 rounded-lg border border-glass-border bg-background/40 px-2 pt-1.5">
        <div className="font-mono text-[0.68rem] tracking-[0.18em] text-muted-foreground">LIVE I_OFF TRACE</div>
        <svg viewBox={`0 0 ${W} ${TRACE_H}`} className="h-12 w-full" preserveAspectRatio="none">
          <defs>
            <clipPath id={`trace-over-${kind}`}>
              <rect x={0} y={-4} width={W} height={TRACE_H / 2 + 4} />
            </clipPath>
            <clipPath id={`trace-under-${kind}`}>
              <rect x={0} y={TRACE_H / 2} width={W} height={TRACE_H / 2 + 4} />
            </clipPath>
          </defs>
          <line x1={0} x2={W} y1={TRACE_H / 2} y2={TRACE_H / 2} stroke="var(--fail)" strokeDasharray="4 4" strokeOpacity={0.6} />
          <polyline ref={trace} fill="none" stroke="var(--fail)" strokeWidth={1.6} clipPath={`url(#trace-over-${kind})`} />
          <polyline ref={traceOk} fill="none" stroke="var(--pass)" strokeWidth={1.6} clipPath={`url(#trace-under-${kind})`} />
        </svg>
      </div>

      <dl className="mt-4 grid grid-cols-3 gap-3 font-mono">
        <div>
          <dt className="whitespace-nowrap text-[0.68rem] tracking-[0.15em] text-foreground/80">{p.symbol}</dt>
          <dd className="text-sm"><span ref={valEl}>—</span></dd>
        </div>
        <div>
          <dt className="whitespace-nowrap text-[0.68rem] tracking-[0.15em] text-foreground/80">I_OFF</dt>
          <dd className="text-sm"><span ref={ioffEl}>—</span></dd>
        </div>
        <div>
          <dt className="whitespace-nowrap text-[0.68rem] tracking-[0.15em] text-foreground/80">I_ON / I_OFF</dt>
          <dd className="text-sm"><span ref={ratioEl}>—</span></dd>
        </div>
      </dl>
    </div>
  );
}
