import * as THREE from "three";

/**
 * Scroll story state, shared between the HTML page and the 3D scene.
 * `target` is written by the page's scroll listener (in viewport-heights);
 * `screens` is the smoothed value the scene animates from. Never React state.
 */
export const story = { target: 0, screens: 0, aspect: 16 / 9 };

/** Section index → what the camera shows. One section = one viewport height. */
export const SECTION = {
  intro: 0,
  hero: 1,
  litho: 2,
  probe: 3,
  map: 4,
  lift: 5,
  chipLg: 6,
  chipTox: 7,
  chipVth: 8,
  quantum: 9,
  speedup: 10,
  cta: 11,
} as const;
export const SECTION_COUNT = 12;

export const CHIP_ORIGIN = new THREE.Vector3(0, 12, 0);
export const CHIP_SPACING = 10;
export const QUANTUM_ORIGIN = new THREE.Vector3(10, 24, 0);

export const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
/** 0→1 as s moves from a to b */
export const range = (s: number, a: number, b: number) => clamp01((s - a) / (b - a));
export const smooth = (t: number) => t * t * t * (t * (t * 6 - 15) + 10);
/** 1 inside [a,b], fading over `f` at both ends */
export const window01 = (s: number, a: number, b: number, f = 0.35) =>
  Math.min(range(s, a - f, a), 1 - range(s, b, b + f));

type Key = { pos: THREE.Vector3; look: THREE.Vector3 };

const v = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);

/**
 * Portrait screens put the text card over the lower half of the viewport, so the
 * camera looks *below* the subject by `lift` units — that raises the subject in
 * frame. Moving pos and look together would change nothing.
 */
function chipKey(i: number, lateral: number, lift: number, z: number): Key {
  const c = CHIP_ORIGIN.clone().add(v(i * CHIP_SPACING, 0, 0));
  return {
    pos: c.clone().add(v(lateral * 2.3, 3.2, z)),
    look: c.clone().add(v(lateral * 2.3, 0.7 - lift, 0)),
  };
}

/** Camera keyframes, one per section. `lateral` shifts the subject off-centre on wide screens. */
export function cameraKeys(lateral: number, dist: number): Key[] {
  const Q = QUANTUM_ORIGIN;
  const wide = lateral > 0;
  const lift = wide ? 0 : 2.6; // fab sections: short card, subject needs a small lift
  const mapLift = wide ? 0 : 6.5;
  const liftLift = wide ? 0 : 6.0;
  const chipLift = wide ? 0 : 4.0; // chip sections carry a title panel + graph card
  const qLift = wide ? 0 : 4.2;
  const qeLift = wide ? 0 : 5.0; // speedup card is tall
  const ctaLift = wide ? 3.4 : 3.2;
  const chipZ = wide ? 8.4 * dist : 10.5 * dist;
  return [
    // intro: wide establishing shot, looking above the station so it sits under the title
    wide
      ? { pos: v(0.4, 6.4, 12.5), look: v(0, 2.3, 0) }
      : { pos: v(0.2, 5.2 * dist, 10 * dist), look: v(0, 1.2 * dist, 0) },
    { pos: v(-2.4 * lateral + 0.6, 4.9 * dist, 9.2 * dist), look: v(-2.4 * lateral, 0.3 - lift, 0) }, // hero
    { pos: v(3.2, 5.6 * dist, 5.4 * dist), look: v(0, 0.2 - lift, 0) }, // litho
    { pos: v(-3.6 * dist, 3.4 * dist, 4.8 * dist), look: v(0, 0.1 - lift, 0) }, // probe
    { pos: v(-2 * lateral + 0.01, (wide ? 10.5 : 13.5) * dist, 1.4), look: v(-2 * lateral, -mapLift, 0) }, // map
    { pos: v(0, wide ? 10 : 11, (wide ? 5.5 : 8.5) * dist), look: v(0, 3.5 - liftLift, 0) }, // lift
    chipKey(0, lateral, chipLift, chipZ),
    chipKey(1, lateral, chipLift, chipZ),
    chipKey(2, lateral, chipLift, chipZ),
    { pos: Q.clone().add(v(-2.2 * lateral, 0.8, 7.5 * dist)), look: Q.clone().add(v(-2.2 * lateral, -qLift, 0)) },
    { pos: Q.clone().add(v(1.7 * lateral, 2.4, (wide ? 9.6 : 11) * dist)), look: Q.clone().add(v(1.7 * lateral, -qeLift, 0)) },
    { pos: Q.clone().add(v(0, 2, wide ? 17 : 15)), look: Q.clone().add(v(0, -ctaLift, 0)) },
  ];
}

const tmpA = new THREE.Vector3();
export function sampleCamera(s: number, keys: Key[], outPos: THREE.Vector3, outLook: THREE.Vector3) {
  const max = keys.length - 1;
  const x = Math.min(Math.max(s, 0), max);
  const i = Math.min(Math.floor(x), max - 1);
  const t = smooth(x - i);
  const a = keys[i]!;
  const b = keys[i + 1]!;
  outPos.copy(a.pos).lerp(b.pos, t);
  // lift the path between keys so long hops arc instead of clipping through geometry
  const hop = a.pos.distanceTo(b.pos);
  if (hop > 6) outPos.y += Math.sin(t * Math.PI) * hop * 0.12;
  outLook.copy(a.look).lerp(tmpA.copy(b.look), t);
}
