import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { Activity, BarChart3, Cpu, Layers, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { Brand } from "@/components/home/Logo";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Benchmarks } from "@/components/workspace/Benchmarks";
import { LayoutCongestionTab } from "@/components/workspace/LayoutCongestionTab";
import { OracleDialog } from "@/components/workspace/OracleDialog";
import { ParameterStudio } from "@/components/workspace/ParameterStudio";
import { WaferMap } from "@/components/workspace/WaferMap";
import { useBackendStatus } from "@/hooks/useBackendStatus";
import { LEAK_SPEC_NA, LEGENDS, WAFER_TYPES, waferQuery, type DisplayMode, type WaferType } from "@/lib/wafer";

export const Route = createFileRoute("/workspace")({
  ssr: false,
  head: () => ({
    meta: [
      { title: "Workspace — Qlarity Yield Intelligence Studio" },
      { name: "description", content: "Inspect a 35,000-die wafer twin, tune process variation and compare quantum vs classical yield estimates." },
      { property: "og:title", content: "Qlarity Yield Intelligence Studio" },
      { property: "og:description", content: "Wafer digital twin, parameter studio and quantum benchmarks in one workspace." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  loader: ({ context }) => context.queryClient.ensureQueryData(waferQuery("nominal")),
  pendingComponent: () => <div className="grid min-h-screen place-items-center text-sm text-muted-foreground">Loading wafer twin…</div>,
  component: Workspace,
});

const MODES: { id: DisplayMode; label: string }[] = [
  { id: "yield", label: "Yield" },
  { id: "vth", label: "Vth" },
  { id: "lg", label: "Lg" },
  { id: "ileak", label: "Ileak" },
];

function Metric({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "pass" | "fail" | "spec" }) {
  const c = tone === "pass" ? "text-pass" : tone === "fail" ? "text-fail" : tone === "spec" ? "text-spec" : "";
  return (
    <div className="rounded-xl border border-glass-border bg-background/40 p-3.5">
      <div className="font-mono text-[0.6rem] tracking-[0.18em] text-muted-foreground">{label}</div>
      <div className={`mt-1 font-mono text-xl ${c}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[0.7rem] text-muted-foreground">{sub}</div>}
    </div>
  );
}

function WaferTwin() {
  const [type, setType] = useState<WaferType>("nominal");
  const [mode, setMode] = useState<DisplayMode>("yield");
  const nominal = useSuspenseQuery(waferQuery("nominal")).data;
  const q = useQuery({ ...waferQuery(type), placeholderData: (prev) => prev });
  const data = type === "nominal" ? nominal : q.data ?? nominal;
  const loading = type !== "nominal" && q.isFetching;
  const tone = (v: number) => (v >= 80 ? "pass" : v >= 60 ? "spec" : "fail") as "pass" | "spec" | "fail";
  const legend = LEGENDS[mode];

  return (
    <div className="grid gap-5 lg:grid-cols-[220px_1fr_280px]">
      <div className="flex flex-col gap-2">
        <div className="eyebrow mb-1">Fab regime</div>
        {WAFER_TYPES.map((w, i) => {
          const active = type === w.id;
          return (
            <button
              key={w.id}
              onClick={() => setType(w.id)}
              className={`rounded-xl p-3 text-left transition-[transform,filter,border-color,background-color] ${
                active
                  ? "btn-convex-primary text-primary-foreground"
                  : "border border-glass-border bg-card/40 hover:border-primary/30"
              }`}
            >
              <div className="text-sm font-medium">{i + 1}. {w.label}</div>
              <div className={`text-[0.7rem] ${active ? "text-primary-foreground/80" : "text-muted-foreground"}`}>{w.note}</div>
            </button>
          );
        })}
      </div>

      <div className="rounded-2xl p-4 glass-panel sm:p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="rounded-full bg-pass/15 px-3 py-1 font-mono text-xs text-pass">{data.overall_yield_pct}% WAFER YIELD</span>
            {loading && <span className="text-xs text-muted-foreground">loading…</span>}
          </div>
          <div className="flex gap-1 rounded-full p-1 text-xs btn-convex-glass">
            {MODES.map((m) => (
              <button
                key={m.id}
                onClick={() => setMode(m.id)}
                className={`rounded-full px-3 py-1.5 transition-[transform,filter,color] ${
                  mode === m.id
                    ? "btn-convex-primary font-medium text-primary-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>
        </div>
        <WaferMap data={data} mode={mode} />
        <div className="mx-auto mt-4 flex max-w-sm items-center gap-3 font-mono text-[0.65rem] text-muted-foreground">
          <span>{legend.lo}</span>
          <div className="h-2 flex-1 rounded-full" style={{ background: `linear-gradient(90deg, ${legend.stops.join(",")})` }} />
          <span>{legend.hi}</span>
        </div>
        <div className="mt-1 text-center text-[0.7rem] text-muted-foreground">
          {legend.label} · {(data.dies.length / 7).toLocaleString()} sampled of {data.total_dies.toLocaleString()} dies · hover to inspect
        </div>
      </div>

      <div className="flex flex-col gap-3">
        <div className="eyebrow mb-1">Regional metrics</div>
        <Metric label="OVERALL YIELD" value={`${data.overall_yield_pct}%`} sub={`${data.passed_dies.toLocaleString()} pass · ${data.failed_dies.toLocaleString()} fail`} tone={tone(data.overall_yield_pct)} />
        <div className="grid grid-cols-3 gap-2 lg:grid-cols-1">
          <Metric label="CORE ρ<0.60" value={`${data.regional.core_yield_pct}%`} tone={tone(data.regional.core_yield_pct)} />
          <Metric label="MID 0.60–0.85" value={`${data.regional.mid_yield_pct}%`} tone={tone(data.regional.mid_yield_pct)} />
          <Metric label="EDGE ρ≥0.85" value={`${data.regional.edge_yield_pct}%`} tone={tone(data.regional.edge_yield_pct)} />
        </div>
        <Metric label="MEDIAN I_LEAK" value={`${data.stats.Ileak_median_nA} nA`} sub={`spec limit ${LEAK_SPEC_NA.toFixed(1)} nA`} tone={data.stats.Ileak_median_nA > LEAK_SPEC_NA ? "fail" : "pass"} />
        {data.wafer_type === "localized_defect" && (
          <Metric label="QUADRANT X>50, Y<50" value={`${data.quadrant.quadrant_yield_pct}%`} sub={`${data.quadrant.quadrant_count.toLocaleString()} dies · failure zone`} tone="fail" />
        )}
      </div>
    </div>
  );
}

function Workspace() {
  const backend = useBackendStatus();
  return (
    <div className="min-h-screen">
      <div className="pointer-events-none fixed inset-0 grid-fade opacity-60" />
      <header className="sticky top-0 z-20 border-b border-glass-border bg-background/70 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1500px] items-center justify-between px-5 py-3">
          <Brand />
          <div className="flex items-center gap-3">
            <div className="hidden items-center gap-2 rounded-full px-3.5 py-1.5 text-xs btn-convex-glass sm:flex">
              <span className={`size-2 rounded-full ${backend.online ? "bg-pass animate-pulse-dot" : backend.online === false ? "bg-muted-foreground" : "bg-spec"}`} />
              <span className="font-mono text-[0.7rem] text-foreground/85">
                {backend.online ? "API Engine: Online" : backend.online === false ? "API: Standalone" : "Connecting…"}
              </span>
            </div>
            <OracleDialog />
          </div>
        </div>
      </header>
      <main className="relative mx-auto max-w-[1500px] px-5 py-8">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="eyebrow flex items-center gap-2"><Activity className="size-3.5" /> Yield Intelligence Studio</div>
            <h1 className="mt-2 text-3xl font-semibold tracking-tight">Wafer research workspace</h1>
          </div>
        </div>
        <Tabs defaultValue="wafer">
          <TabsList className="mb-6 h-auto gap-1 rounded-full p-1 btn-convex-glass">
            <TabsTrigger value="wafer" className="gap-2 rounded-full px-4 py-1.5 text-muted-foreground transition-[transform,filter,color] hover:text-foreground data-[state=active]:btn-convex-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-none">
              <Cpu className="size-4" /> Wafer twin
            </TabsTrigger>
            <TabsTrigger value="studio" className="gap-2 rounded-full px-4 py-1.5 text-muted-foreground transition-[transform,filter,color] hover:text-foreground data-[state=active]:btn-convex-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-none">
              <SlidersHorizontal className="size-4" /> Parameter studio
            </TabsTrigger>
            <TabsTrigger value="bench" className="gap-2 rounded-full px-4 py-1.5 text-muted-foreground transition-[transform,filter,color] hover:text-foreground data-[state=active]:btn-convex-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-none">
              <BarChart3 className="size-4" /> Benchmarks
            </TabsTrigger>
            <TabsTrigger value="layout" className="gap-2 rounded-full px-4 py-1.5 text-muted-foreground transition-[transform,filter,color] hover:text-foreground data-[state=active]:btn-convex-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-none">
              <Layers className="size-4" /> Layout &amp; Routing
            </TabsTrigger>
          </TabsList>
          <TabsContent value="wafer"><WaferTwin /></TabsContent>
          <TabsContent value="studio"><ParameterStudio /></TabsContent>
          <TabsContent value="bench"><Benchmarks /></TabsContent>
          <TabsContent value="layout"><LayoutCongestionTab /></TabsContent>
        </Tabs>
      </main>
    </div>
  );
}
