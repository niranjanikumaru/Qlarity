import { createFileRoute, Link } from "@tanstack/react-router";
import { ArrowRight, Atom, ChevronDown, Cpu, Microscope, ScanLine, Sparkles } from "lucide-react";
import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from "react";
import { Hud } from "@/components/home/HudGroup";
import { LoadingScreen, needsLoader } from "@/components/home/LoadingScreen";
import { Navbar } from "@/components/home/Navbar";
import { ParamGraph } from "@/components/home/ParamGraph";
import { SpeedupChart } from "@/components/home/SpeedupChart";
import { useStepObserver } from "@/components/home/useStepObserver";
import { Button } from "@/components/ui/button";
import bench from "@/data/benchmarks.json";
import oracle from "@/data/oracle.json";
import type { ParamKind } from "@/lib/sim/device";

/** Retry the 3D chunk once (a rebuild or deploy can briefly invalidate it) before giving up. */
const HomeScene = lazy(() =>
  import("@/components/scene/HomeScene").catch(
    () => new Promise<typeof import("@/components/scene/HomeScene")>((resolve, reject) => {
      setTimeout(() => import("@/components/scene/HomeScene").then(resolve, reject), 800);
    }),
  ),
);

/** If the 3D scene can't load or WebGL crashes, keep the page readable without it. */
class SceneBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  override componentDidCatch(error: unknown) {
    console.warn("3D scene unavailable:", error);
  }
  override render() {
    return this.state.failed ? null : this.props.children;
  }
}

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Qlarity — Quantum Yield Intelligence for Semiconductor Fabs" },
      {
        name: "description",
        content:
          "Qlarity predicts transistor leakage defects across 35,000-die wafers with quantum amplitude estimation — from wafer probe to process insight.",
      },
      { property: "og:title", content: "Qlarity — Quantum Yield Intelligence" },
      {
        property: "og:description",
        content: "From wafer probe to quantum-accelerated yield prediction for semiconductor fabs.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Index,
});

function Section({ id, children, className = "" }: { id?: string | undefined; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={`relative h-screen px-5 sm:px-10 ${className}`}>
      <div className="mx-auto flex h-full w-full max-w-7xl items-end pb-6 pt-24 sm:items-center sm:pb-0 sm:pt-0">{children}</div>
    </section>
  );
}

function StepCard({ n, icon, title, children, side = "left" }: { n: string; icon: ReactNode; title: string; children: ReactNode; side?: "left" | "right" }) {
  return (
    <div className={`story-step glass-convex max-w-md rounded-2xl p-6 sm:p-7 ${side === "right" ? "ml-auto" : ""} `}>
      <div className="mb-4 flex items-center gap-3">
        <span className="grid size-9 place-items-center rounded-xl bg-primary/10 text-primary">{icon}</span>
        <span className="eyebrow">{n}</span>
      </div>
      <h2 className="text-balance text-2xl font-semibold tracking-tight sm:text-3xl">{title}</h2>
      <div className="mt-3 space-y-3 text-[0.95rem] leading-relaxed text-muted-foreground">{children}</div>
    </div>
  );
}

const CHIPS: { kind: ParamKind; title: string; body: string }[] = [
  {
    kind: "Lg",
    title: "Gate length sets the leak",
    body: "A few nanometres shorter and the channel weakens — threshold voltage rolls off and standby current climbs exponentially. Watch the gate shrink and the electrons start to slip through.",
  },
  {
    kind: "Tox",
    title: "Oxide thickness shifts control",
    body: "The gate dielectric is only ~1.8 nm. Thinner oxide moves the effective threshold and the leakage curve with it — the amber shell around the gate breathes with the sweep.",
  },
  {
    kind: "Vth",
    title: "Threshold voltage decides pass or fail",
    body: "Implant variation of a few tens of millivolts pushes a die across the 125 pA limit. Gate glow and electron flow turn red the moment the device leaks out of spec.",
  },
];

function Index() {
  const [mounted, setMounted] = useState(false);
  const [loading, setLoading] = useState(needsLoader);
  const active = useStepObserver();
  useEffect(() => setMounted(true), []);
  const iqae = bench.workbench.rows.find((r) => r.method === "IQAE");
  const mlae = bench.workbench.rows.find((r) => r.method === "MLAE");
  const mc = bench.workbench.rows.find((r) => r.method === "Monte Carlo");

  return (
    <div className="relative" data-loading={loading || undefined}>
      {loading && <LoadingScreen onDone={() => setLoading(false)} />}
      {mounted && (
        <SceneBoundary>
          <Suspense fallback={null}>
            <HomeScene />
          </Suspense>
        </SceneBoundary>
      )}
      <div className="pointer-events-none fixed inset-0 z-[1] bg-[radial-gradient(ellipse_at_center,transparent_55%,var(--background)_100%)]" />
      <Navbar />

      <main className="relative z-10">
        {/* 0 · LANDING */}
        <section className="relative h-screen px-5 sm:px-10">
          <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_62%_32%_at_50%_19%,color-mix(in_oklab,var(--background)_80%,transparent),transparent_80%)]" />
          <div className="relative mx-auto flex h-full max-w-7xl flex-col items-center pt-[max(5.5rem,11vh)] text-center">
            <h1 className="animate-rise font-title text-[clamp(4rem,13.5vw,11rem)] font-extrabold uppercase leading-[1.02] tracking-[0.055em]">
              <span className="title-gradient">Qlarity</span>
            </h1>
            <p className="mt-5 max-w-xl animate-rise text-balance text-base font-medium tracking-wide text-[oklch(0.8_0.21_300)] [animation-delay:200ms] [text-shadow:0_2px_10px_oklch(0.06_0.02_290/98%),0_0_24px_oklch(0.06_0.02_290/95%),0_0_32px_oklch(0.62_0.25_300/45%)] sm:text-xl">
              Quantum Solution for Semiconductor Fabrication
            </p>
          </div>
          <a
            href="#overview"
            className="absolute bottom-8 left-1/2 flex -translate-x-1/2 animate-rise flex-col items-center gap-1 font-mono text-[0.68rem] tracking-[0.25em] text-foreground/75 [animation-delay:450ms] hover:text-foreground"
          >
            SCROLL
            <ChevronDown className="size-4 animate-bounce" />
          </a>
        </section>

        {/* 1 · HERO */}
        <Section id="overview" className="max-sm:bg-background/80 bg-[linear-gradient(90deg,var(--background)_0%,color-mix(in_oklab,var(--background)_78%,transparent)_42%,transparent_74%)]">
          <div className="w-full max-w-xl pt-16">
            <div className="eyebrow animate-rise">Qlarity / Next-gen semiconductor analytics</div>
            <h2 className="mt-5 animate-rise text-4xl font-semibold leading-[1.05] tracking-tight [animation-delay:120ms] sm:text-6xl">
              See every transistor <span className="ink-violet">before it fails.</span>
            </h2>
            <p className="mt-6 max-w-lg animate-rise text-base leading-relaxed text-muted-foreground [animation-delay:240ms] sm:text-lg">
              Qlarity predicts subthreshold leakage defects across 35,000-die wafers using Iterative Quantum
              Amplitude Estimation (IQAE) and Maximum Likelihood Amplitude Estimation (MLAE) — replacing
              brute-force Classical Monte Carlo with a provable quadratic speedup.
            </p>
            <div className="mt-8 flex animate-rise flex-wrap gap-3 [animation-delay:360ms]">
              <Button asChild variant="convex" size="xl">
                <Link to="/workspace">
                  Open Workspace <ArrowRight />
                </Link>
              </Button>
              <Button asChild variant="convexGlass" size="xl">
                <a href="#process">Scroll the fab</a>
              </Button>
            </div>
            <a href="#quantum" className="mt-10 inline-flex animate-rise items-center gap-2 rounded-full px-4 py-2 text-sm text-foreground/90 btn-convex-glass [animation-delay:480ms] hover:text-foreground">
              <Sparkles className="size-3.5 text-spec" /> Oracle verified · {oracle.states_verified}/{oracle.states_verified} reversible states
            </a>
          </div>
          <Hud />
        </Section>

        {/* 2 · LITHO */}
        <Section id="process">
          <StepCard n="01 · Lithography" icon={<ScanLine className="size-4" />} title="Patterning a 300 mm wafer">
            <p>
              An exposure head sweeps the wafer, printing thousands of identical dies. Each one carries billions of
              transistors — and each transistor drifts slightly from its design.
            </p>
          </StepCard>
        </Section>

        {/* 3 · PROBE */}
        <Section>
          <StepCard n="02 · Wafer probe" icon={<Microscope className="size-4" />} title="Robotic probes test every die" side="right">
            <p>
              Probe arms walk the wafer die by die, measuring standby leakage current. Under the{" "}
              <span className="text-spec">30 nA spec</span> a die lights <span className="text-pass">green</span>; over it, it
              burns <span className="text-fail">red</span>.
            </p>
          </StepCard>
        </Section>

        {/* 4 · MAP */}
        <Section>
          <div className="story-step glass-convex w-full max-w-md rounded-2xl p-6 sm:my-0 sm:p-7">
            <span className="eyebrow">03 · Digital twin</span>
            <h2 className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">A wafer map you can reason with</h2>
            <p className="mt-3 text-[0.95rem] leading-relaxed text-muted-foreground">
              Qlarity turns probe results into a spatial twin — yield by region, defect clusters and their likely root cause.
            </p>
            <div className="mt-5 grid grid-cols-3 gap-3 font-mono">
              {[
                ["Core", "95.6%", "text-pass"],
                ["Mid", "90.2%", "text-pass"],
                ["Edge", "53.0%", "text-fail"],
              ].map(([k, v, c]) => (
                <div key={k} className="rounded-xl border border-glass-border bg-background/40 p-3">
                  <div className="text-[0.68rem] tracking-[0.15em] text-foreground/80">{k?.toUpperCase()}</div>
                  <div className={`mt-1 text-lg ${c}`}>{v}</div>
                </div>
              ))}
            </div>
            <div className="mt-3 text-xs text-foreground/75">Nominal wafer · 81.8% overall yield · 35,000 dies</div>
          </div>
        </Section>

        {/* 5 · LIFT */}
        <Section>
          <div className="story-step mx-auto max-w-2xl rounded-3xl px-6 py-8 text-center glass-convex sm:px-10 sm:py-10">
            <span className="eyebrow">04 · Zoom in</span>
            <h2 className="mt-4 text-balance text-3xl font-semibold tracking-tight sm:text-5xl">
              One die. <span className="ink-violet">Three parameters.</span>
            </h2>
            <p className="mx-auto mt-4 max-w-lg text-muted-foreground">
              Lift a die off the wafer and every failure traces back to tiny shifts in gate length, oxide thickness and
              threshold voltage.
            </p>
          </div>
        </Section>

        {/* 6–8 · CHIPS */}
        {CHIPS.map((c, i) => (
          <Section key={c.kind} id={i === 0 ? "devices" : undefined}>
            <div className="story-step ml-auto flex w-full max-w-md flex-col gap-4 sm:my-0">
              <div className="glass-convex rounded-2xl p-6 sm:p-7">
                <span className="eyebrow flex items-center gap-2">
                  <Cpu className="size-3.5" /> 0{5 + i} · {c.kind === "Lg" ? "Lg" : c.kind === "Tox" ? "Tox" : "Vth"} variation
                </span>
                <h2 className="mt-2 text-balance text-2xl font-semibold tracking-tight sm:text-3xl">{c.title}</h2>
                <p className="mt-2 hidden text-sm leading-relaxed text-muted-foreground sm:block">{c.body}</p>
              </div>
              <ParamGraph kind={c.kind} />
            </div>
          </Section>
        ))}

        {/* 9 · QUANTUM */}
        <Section id="quantum">
          <div className="story-step max-w-lg max-sm:rounded-2xl max-sm:p-5 max-sm:glass-convex">
            <span className="eyebrow flex items-center gap-2">
              <Atom className="size-3.5" /> 08 · Quantum engine
            </span>
            <h2 className="mt-3 text-balance text-3xl font-semibold tracking-tight sm:text-5xl">
              Amplitude, <span className="ink-violet">amplified.</span>
            </h2>
            <p className="mt-4 leading-relaxed text-muted-foreground">
              Qlarity encodes the process-variation space into qubits and a reversible arithmetic oracle marks every
              leaking corner. Amplitude amplification grows the failure signal — the glowing bar — so its probability can be
              read with far fewer queries.
            </p>
            <div className="mt-6 grid grid-cols-3 gap-3 font-mono">
              <div className="glass-convex rounded-xl p-3">
                <div className="text-[0.6rem] tracking-[0.15em] text-muted-foreground">STATES</div>
                <div className="mt-1 whitespace-nowrap text-sm tabular-nums sm:text-lg">{oracle.states_verified}</div>
              </div>
              <div className="glass-convex rounded-xl p-3">
                <div className="text-[0.6rem] tracking-[0.15em] text-muted-foreground">MAX DEV</div>
                <div className="mt-1 whitespace-nowrap text-sm tabular-nums sm:text-lg">{oracle.max_unitary_deviation.toExponential(1)}</div>
              </div>
              <div className="glass-convex rounded-xl p-3">
                <div className="text-[0.6rem] tracking-[0.15em] text-muted-foreground">REVERSIBLE</div>
                <div className="mt-1 whitespace-nowrap text-sm tabular-nums text-pass sm:text-lg">100%</div>
              </div>
            </div>
          </div>
        </Section>

        {/* 10 · SPEEDUP */}
        <Section>
          <div id="speedup" className="story-step ml-auto flex w-full max-w-lg flex-col gap-4 sm:my-0">
            <SpeedupChart active={active.has("speedup")} panelClassName="glass-convex" />
            {iqae && mlae && mc && (
              <div className="grid grid-cols-3 gap-3 font-mono">
                <div className="glass-convex rounded-xl p-4">
                  <div className="text-[0.65rem] tracking-[0.15em] text-muted-foreground">IQAE · MAE</div>
                  <div className="mt-1 text-lg text-pass">{(iqae.mean_absolute_error * 100).toFixed(2)}%</div>
                  <div className="text-[0.7rem] text-muted-foreground">{iqae.total_oracle_calls.toLocaleString()} calls</div>
                </div>
                <div className="glass-convex rounded-xl p-4">
                  <div className="text-[0.65rem] tracking-[0.15em] text-muted-foreground">MLAE · MAE</div>
                  <div className="mt-1 text-lg text-iris">{(mlae.mean_absolute_error * 100).toFixed(2)}%</div>
                  <div className="text-[0.7rem] text-muted-foreground">{mlae.total_oracle_calls.toLocaleString()} calls</div>
                </div>
                <div className="glass-convex rounded-xl p-4">
                  <div className="text-[0.65rem] tracking-[0.15em] text-muted-foreground">MONTE CARLO · MAE</div>
                  <div className="mt-1 text-lg text-fail">{(mc.mean_absolute_error * 100).toFixed(2)}%</div>
                  <div className="text-[0.7rem] text-muted-foreground">{mc.total_classical_evaluations.toLocaleString()} evals</div>
                </div>
              </div>
            )}
          </div>
        </Section>

        {/* 11 · CTA */}
        <Section>
          <div className="story-step mx-auto max-w-2xl rounded-3xl px-6 py-8 text-center glass-convex sm:px-10 sm:py-10">
            <span className="eyebrow">Yield Intelligence Studio</span>
            <h2 className="mt-4 text-balance text-4xl font-semibold tracking-tight sm:text-6xl">
              Take the wafer <span className="ink-violet">into your own hands.</span>
            </h2>
            <p className="mx-auto mt-5 max-w-lg text-muted-foreground">
              Switch fab regimes, inspect any of 35,000 dies, tune process sigma and run the quantum experiment.
            </p>
            <div className="mt-8 flex justify-center gap-3">
              <Button asChild variant="convex" size="xl">
                <Link to="/workspace">
                  Open Workspace <ArrowRight />
                </Link>
              </Button>
            </div>
            <p className="mt-12 font-mono text-[0.72rem] tracking-[0.2em] text-foreground/70">
              QLARITY · {oracle.calibrated_node.toUpperCase()} · ILLUSTRATIVE DEVICE MODEL
            </p>
          </div>
        </Section>
      </main>
    </div>
  );
}
