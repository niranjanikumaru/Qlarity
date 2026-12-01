import { rng } from "@/lib/sim/device";

export const WAFER_R = 2.2; // scene units ≈ 150 mm
export const DIE_PITCH = 0.19;

export interface Die {
  x: number;
  z: number;
  pass: boolean;
  patternT: number; // 0..1 when the litho sweep reaches it
  arm: 0 | 1; // which probe arm tests it
  probeT: number; // 0..1 position in that arm's serpentine route
}

/** Deterministic die layout with edge roll-off and two defect clusters (like the Qlarity wafer map). */
export function buildDies(): Die[] {
  const r = rng(7);
  const dies: Die[] = [];
  const n = Math.ceil(WAFER_R / DIE_PITCH);
  const clusters = [
    { x: 0.34 * WAFER_R, z: -0.3 * WAFER_R, rad: 0.2 * WAFER_R, p: 0.92 },
    { x: -0.38 * WAFER_R, z: 0.3 * WAFER_R, rad: 0.16 * WAFER_R, p: 0.95 },
  ];
  for (let iz = -n; iz <= n; iz++) {
    for (let ix = -n; ix <= n; ix++) {
      const x = (ix + 0.5) * DIE_PITCH;
      const z = (iz + 0.5) * DIE_PITCH;
      const d = Math.hypot(x, z) + DIE_PITCH * 0.72;
      if (d > WAFER_R * 0.96) continue;
      const rho = Math.hypot(x, z) / WAFER_R;
      let pf = 0.05 + (rho > 0.82 ? (rho - 0.82) * 3.2 : 0);
      for (const c of clusters) if (Math.hypot(x - c.x, z - c.z) < c.rad) pf = c.p;
      dies.push({ x, z, pass: r() > pf, patternT: (x + WAFER_R) / (2 * WAFER_R), arm: x < 0 ? 0 : 1, probeT: 0 });
    }
  }
  for (const arm of [0, 1] as const) {
    const mine = dies.filter((d) => d.arm === arm);
    mine.sort((a, b) => {
      if (Math.abs(a.z - b.z) > 1e-6) return a.z - b.z;
      const row = Math.round(a.z / DIE_PITCH);
      return row % 2 === 0 ? a.x - b.x : b.x - a.x;
    });
    mine.forEach((d, i) => (d.probeT = i / Math.max(1, mine.length - 1)));
  }
  return dies;
}
