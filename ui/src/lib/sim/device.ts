/**
 * Illustrative subthreshold leakage model (from the Qlarity run file).
 * Ioff = I0 * (W/L_um) * exp(-(Vth0 + aL*dL + aTox*dTox + dVth/1000 - Vgs) / (n*kT/q))
 * Pure TS: no React, no three.js.
 */
export const DEVICE = {
  L0_nm: 65,
  tox0_nm: 1.8,
  Vth0_V: 0.35,
  I0_A_per_um: 1e-7,
  n: 1.4,
  alphaL: 0.0015,
  alphaTox: 0.008,
  W_um: 1,
  Vgs: 0,
  Vdd: 1.0,
} as const;

export const I_LIMIT_A = 1.25e-10;
const K_B_OVER_Q = 8.617333e-5; // V/K

export interface Deviation {
  dL: number; // nm
  dTox: number; // nm
  dVth: number; // mV
  temperatureK?: number;
}

export function thermalVoltage(T = 300): number {
  return K_B_OVER_Q * T;
}

export function effectiveVth({ dL, dTox, dVth }: Deviation): number {
  return DEVICE.Vth0_V + DEVICE.alphaL * dL + DEVICE.alphaTox * dTox + dVth / 1000;
}

export function ioff(dev: Deviation): number {
  const T = dev.temperatureK ?? 300;
  const L_um = (DEVICE.L0_nm + dev.dL) / 1000;
  const vth = effectiveVth(dev);
  return (
    DEVICE.I0_A_per_um *
    (DEVICE.W_um / L_um) *
    Math.exp(-(vth - DEVICE.Vgs) / (DEVICE.n * thermalVoltage(T)))
  );
}

/** Illustrative alpha-power on-current, normalised so the nominal device gives ~600 µA/µm. */
export function ion(dev: Deviation): number {
  const L = DEVICE.L0_nm + dev.dL;
  const tox = DEVICE.tox0_nm + dev.dTox;
  const vth = effectiveVth(dev);
  const k = 600e-6 / ((1 / DEVICE.L0_nm) * (1 / DEVICE.tox0_nm) * Math.pow(DEVICE.Vdd - DEVICE.Vth0_V, 1.3));
  return k * (1 / L) * (1 / tox) * Math.pow(Math.max(DEVICE.Vdd - vth, 0.01), 1.3);
}

export function passes(dev: Deviation, limit = I_LIMIT_A): boolean {
  return ioff(dev) < limit;
}

export type ParamKind = "Lg" | "Tox" | "Vth";

export const PARAMS: Record<
  ParamKind,
  { label: string; symbol: string; unit: string; min: number; max: number; nominal: number; period: number }
> = {
  Lg: { label: "Gate length", symbol: "ΔLg", unit: "nm", min: -9, max: 9, nominal: 65, period: 7 },
  Tox: { label: "Oxide thickness", symbol: "ΔTox", unit: "nm", min: -0.3, max: 0.3, nominal: 1.8, period: 8.5 },
  Vth: { label: "Threshold voltage", symbol: "ΔVth", unit: "mV", min: -45, max: 45, nominal: 350, period: 6 },
};

export function deviationFor(kind: ParamKind, value: number): Deviation {
  return {
    dL: kind === "Lg" ? value : 0,
    dTox: kind === "Tox" ? value : 0,
    dVth: kind === "Vth" ? value : 0,
  };
}

/** Animated sweep value for a parameter at time t (seconds). Shared by 3D scene and HTML graphs. */
export function sweepValue(kind: ParamKind, tSeconds: number): number {
  const p = PARAMS[kind];
  const phase = (tSeconds / p.period) * Math.PI * 2;
  // a slightly asymmetric sweep looks more like real process drift than a pure sine
  const s = Math.sin(phase) * 0.85 + Math.sin(phase * 2.3 + 1) * 0.15;
  const mid = (p.min + p.max) / 2;
  return mid + s * ((p.max - p.min) / 2);
}

/** 0 (bad) .. 1 (good): how far below the leakage limit the device sits, log scale. */
export function healthScore(dev: Deviation): number {
  const r = Math.log10(ioff(dev) / I_LIMIT_A); // <0 is passing
  return Math.min(1, Math.max(0, 0.5 - r / 1.2));
}

/** Mulberry32 seeded PRNG */
export function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gauss(r: () => number): number {
  const u = Math.max(r(), 1e-12);
  const v = r();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

function truncGauss(r: () => number, sigma: number): number {
  for (let i = 0; i < 20; i++) {
    const g = gauss(r);
    if (Math.abs(g) <= 3) return g * sigma;
  }
  return 0;
}

export interface StudioInputs {
  sigmaL: number;
  sigmaTox: number;
  sigmaVth: number;
  temperatureK: number;
  limitA: number;
}

export interface MonteCarloResult {
  yield: number;
  ci: [number, number];
  samples: { dL: number; dTox: number; dVth: number; logI: number; pass: boolean }[];
}

/** Classical Monte Carlo yield with a Wilson 95% interval. */
export function monteCarloYield(inp: StudioInputs, n = 4096, seed = 42): MonteCarloResult {
  const r = rng(seed);
  let pass = 0;
  const samples: MonteCarloResult["samples"] = [];
  for (let i = 0; i < n; i++) {
    const d = {
      dL: truncGauss(r, inp.sigmaL),
      dTox: truncGauss(r, inp.sigmaTox),
      dVth: truncGauss(r, inp.sigmaVth),
      temperatureK: inp.temperatureK,
    };
    const I = ioff(d);
    const ok = I < inp.limitA;
    if (ok) pass++;
    samples.push({ dL: d.dL, dTox: d.dTox, dVth: d.dVth, logI: Math.log10(I), pass: ok });
  }
  const p = pass / n;
  const z = 1.96;
  const denom = 1 + (z * z) / n;
  const centre = (p + (z * z) / (2 * n)) / denom;
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / denom;
  return { yield: p, ci: [Math.max(0, centre - half), Math.min(1, centre + half)], samples };
}
