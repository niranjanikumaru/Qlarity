import { LiveDot, Sparkline, YieldRing } from "./Hud";

/** Floating glass HUD cards over the hero wafer (desktop only). */
export function Hud() {
  return (
    <div className="pointer-events-none absolute inset-0 hidden lg:block">
      <div className="absolute right-[6%] top-[22%] animate-rise rounded-2xl p-4 glass-convex [animation-delay:600ms]">
        <div className="font-mono text-[0.6rem] tracking-[0.18em] text-muted-foreground">DIES PER WAFER TWIN</div>
        <div className="mt-1 flex items-end gap-3">
          <span className="font-mono text-2xl">35,000</span>
          <Sparkline />
        </div>
      </div>
      <div className="absolute bottom-[14%] right-[30%] animate-rise rounded-2xl p-4 glass-convex [animation-delay:750ms]">
        <YieldRing value={81.8} label="Nominal wafer yield" />
      </div>
      <div className="absolute bottom-[22%] right-[5%] animate-rise rounded-full px-4 py-2 glass-convex [animation-delay:900ms]">
        <LiveDot label="Live probe analysis" />
      </div>
    </div>
  );
}
