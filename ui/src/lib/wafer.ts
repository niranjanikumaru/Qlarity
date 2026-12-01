import { queryOptions } from "@tanstack/react-query";

export const WAFER_TYPES = [
  { id: "nominal", label: "Nominal wafer", note: "Baseline fab conditions" },
  { id: "equipment_drift", label: "Equipment drift", note: "Etch microloading & implant shift" },
  { id: "localized_defect", label: "Localized defect", note: "Quadrant scratch failure zone" },
  { id: "high_variance", label: "High variance", note: "2× nominal process sigma" },
] as const;
export type WaferType = (typeof WAFER_TYPES)[number]["id"];

export const LEAK_SPEC_NA = 30;
/** Each die: x_mm, y_mm, Lg_nm, Tox_nm, Vth_V, Ileak_nA, pass */
export const STRIDE = 7;

export interface WaferSummary {
  wafer_type: WaferType;
  total_dies: number;
  passed_dies: number;
  failed_dies: number;
  overall_yield_pct: number;
  regional: { core_yield_pct: number; mid_yield_pct: number; edge_yield_pct: number; core_count: number; mid_count: number; edge_count: number };
  clusters: { c1_yield_pct: number; c2_yield_pct: number; c3_yield_pct: number; c1_count: number; c2_count: number; c3_count: number };
  quadrant: { quadrant_count: number; quadrant_yield_pct: number; outside_count: number; outside_yield_pct: number };
  stats: { Lg_mean: number; Lg_std: number; Tox_mean: number; Tox_std: number; Vth_mean: number; Vth_std: number; Ileak_median_nA: number; Ileak_mean_nA: number };
  dies: number[];
}

export const waferQuery = (type: WaferType) =>
  queryOptions({
    queryKey: ["wafer", type],
    queryFn: async (): Promise<WaferSummary> => {
      // 1. Attempt to query live FastAPI backend
      try {
        const apiRes = await fetch(`/api/wafer/summary?wafer_type=${type}`);
        if (apiRes.ok) {
          const raw = await apiRes.json();
          if (Array.isArray(raw.sampled_dies) && (!raw.dies || raw.dies.length === 0)) {
            const dies: number[] = [];
            for (const p of raw.sampled_dies) {
              // Flatten [Die_ID, x_mm, y_mm, Lg_nm, Tox_nm, Vth_V, Ileak_nA, pass] into 7-tuples
              dies.push(p[1], p[2], p[3], p[4], p[5], p[6], p[7]);
            }
            return { ...raw, dies };
          }
          if (Array.isArray(raw.dies) && raw.dies.length > 0) {
            return raw;
          }
        }
      } catch {
        // Backend not reachable, fall through to static cached twin
      }

      // 2. Fall back to static precomputed wafer digital twin
      const res = await fetch(`/data/wafer-${type}.json`);
      if (!res.ok) throw new Error(`Wafer data failed to load (${res.status})`);
      return res.json();
    },
    staleTime: Infinity,
  });

export type DisplayMode = "yield" | "vth" | "lg" | "ileak";

const PLASMA = ["#0d0887", "#6a00a8", "#b12a90", "#e16462", "#fca636", "#f0f921"];
const COOL = ["#22d3ee", "#60a5fa", "#a78bfa", "#f472b6"];

function hexToRgb(h: string) {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255] as const;
}
function ramp(stops: string[], t: number) {
  const x = Math.min(1, Math.max(0, t)) * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(x));
  const f = x - i;
  const a = hexToRgb(stops[i]!);
  const b = hexToRgb(stops[i + 1]!);
  return `rgb(${Math.round(a[0] + (b[0] - a[0]) * f)},${Math.round(a[1] + (b[1] - a[1]) * f)},${Math.round(a[2] + (b[2] - a[2]) * f)})`;
}

export const PASS_HEX = "#34d399";
export const FAIL_HEX = "#f05252";

export function dieColor(mode: DisplayMode, d: number[], i: number): string {
  const o = i * STRIDE;
  switch (mode) {
    case "yield":
      return d[o + 6] ? PASS_HEX : FAIL_HEX;
    case "vth":
      return ramp(PLASMA, (d[o + 4]! - 0.28) / 0.1);
    case "lg":
      return ramp(COOL, (d[o + 2]! - 24) / 6);
    case "ileak":
      return ramp(PLASMA, (Math.log10(Math.max(d[o + 5]!, 1e-3)) - 0.2) / 2.2);
  }
}

export const LEGENDS: Record<DisplayMode, { label: string; stops: string[]; lo: string; hi: string }> = {
  yield: { label: "Pass / fail", stops: [PASS_HEX, FAIL_HEX], lo: "≤ 30 nA", hi: "> 30 nA" },
  vth: { label: "Threshold voltage", stops: PLASMA, lo: "0.28 V", hi: "0.38 V" },
  lg: { label: "Gate length", stops: COOL, lo: "24 nm", hi: "30 nm" },
  ileak: { label: "Standby leakage (log)", stops: PLASMA, lo: "1.6 nA", hi: "250 nA" },
};
