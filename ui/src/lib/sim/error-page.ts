import { describe, expect, it } from "vitest";
import { I_LIMIT_A, ioff, monteCarloYield, passes } from "./device";

describe("leakage model", () => {
  it("nominal device sits just under the 125 pA limit", () => {
    const I = ioff({ dL: 0, dTox: 0, dVth: 0 });
    expect(I).toBeLessThan(I_LIMIT_A);
    expect(I).toBeGreaterThan(5e-11);
  });

  it("shorter gates and lower Vth leak more", () => {
    const nominal = ioff({ dL: 0, dTox: 0, dVth: 0 });
    expect(ioff({ dL: -6, dTox: 0, dVth: 0 })).toBeGreaterThan(nominal);
    expect(ioff({ dL: 0, dTox: 0, dVth: -30 })).toBeGreaterThan(nominal);
    expect(passes({ dL: 0, dTox: 0, dVth: -30 })).toBe(false);
  });

  it("baseline variation gives a yield close to the recorded 68.75%", () => {
    const r = monteCarloYield({ sigmaL: 3, sigmaTox: 0.1, sigmaVth: 15, temperatureK: 300, limitA: I_LIMIT_A });
    expect(r.yield).toBeGreaterThan(0.6);
    expect(r.yield).toBeLessThan(0.78);
  });
});
