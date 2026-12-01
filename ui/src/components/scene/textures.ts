import * as THREE from "three";
import { DIE_PITCH, WAFER_R } from "./waferPattern";

function canvas(size: number) {
  const c = document.createElement("canvas");
  c.width = c.height = size;
  return [c, c.getContext("2d")!] as const;
}

function finish(c: HTMLCanvasElement, srgb = true) {
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  t.needsUpdate = true;
  return t;
}

/** Silicon wafer surface: scribe-line grid, edge exclusion ring, notch. */
export function waferTexture() {
  const S = 1024;
  const [c, g] = canvas(S);
  const k = S / (2 * WAFER_R);
  const grad = g.createRadialGradient(S / 2, S / 2, 0, S / 2, S / 2, S / 2);
  grad.addColorStop(0, "#c9ccd6");
  grad.addColorStop(0.7, "#9aa1b4");
  grad.addColorStop(1, "#6f7790");
  g.fillStyle = grad;
  g.fillRect(0, 0, S, S);
  g.save();
  g.beginPath();
  g.arc(S / 2, S / 2, S / 2 - 26, 0, Math.PI * 2);
  g.clip();
  const p = DIE_PITCH * k;
  for (let y = S / 2 % p; y < S; y += p) {
    for (let x = S / 2 % p; x < S; x += p) {
      const hue = 200 + 80 * Math.sin(x * 0.006 + y * 0.004);
      g.fillStyle = `hsla(${hue}, 25%, 62%, 0.55)`;
      g.fillRect(x + 2, y + 2, p - 4, p - 4);
      g.fillStyle = "rgba(255,255,255,0.18)";
      g.fillRect(x + p * 0.18, y + p * 0.18, p * 0.25, p * 0.12);
      g.fillRect(x + p * 0.55, y + p * 0.6, p * 0.3, p * 0.2);
    }
  }
  g.restore();
  g.strokeStyle = "rgba(20,24,32,0.5)";
  g.lineWidth = 3;
  g.beginPath();
  g.arc(S / 2, S / 2, S / 2 - 26, 0, Math.PI * 2);
  g.stroke();
  return finish(c);
}

/** Cleanroom floor: raised-floor tiles with perforation speckle. */
export function floorTexture() {
  const S = 512;
  const [c, g] = canvas(S);
  g.fillStyle = "#141a23";
  g.fillRect(0, 0, S, S);
  g.fillStyle = "#1a212c";
  g.fillRect(6, 6, S - 12, S - 12);
  g.fillStyle = "rgba(255,255,255,0.05)";
  for (let y = 40; y < S - 30; y += 22) for (let x = 40; x < S - 30; x += 22) g.fillRect(x, y, 4, 4);
  g.strokeStyle = "rgba(124,200,232,0.10)";
  g.lineWidth = 2;
  g.strokeRect(6, 6, S - 12, S - 12);
  const t = finish(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.repeat.set(24, 24);
  return t;
}

/** Chip die top: dense circuit blocks with gold routing. */
export function chipDieTexture(seed = 1) {
  const S = 512;
  const [c, g] = canvas(S);
  g.fillStyle = "#151b26";
  g.fillRect(0, 0, S, S);
  let s = seed * 9301;
  const r = () => ((s = (s * 9301 + 49297) % 233280) / 233280);
  for (let i = 0; i < 70; i++) {
    const w = 20 + r() * 110;
    const h = 14 + r() * 90;
    const x = r() * (S - w);
    const y = r() * (S - h);
    g.fillStyle = `hsla(${190 + r() * 60}, 30%, ${18 + r() * 18}%, 0.9)`;
    g.fillRect(x, y, w, h);
  }
  g.strokeStyle = "rgba(216,166,74,0.55)";
  g.lineWidth = 1.5;
  for (let i = 0; i < 90; i++) {
    g.beginPath();
    const x = r() * S;
    const y = r() * S;
    g.moveTo(x, y);
    g.lineTo(x + (r() - 0.5) * 160, y);
    g.lineTo(x + (r() - 0.5) * 160, y + (r() - 0.5) * 160);
    g.stroke();
  }
  g.strokeStyle = "rgba(216,166,74,0.9)";
  g.lineWidth = 6;
  g.strokeRect(10, 10, S - 20, S - 20);
  return finish(c);
}
