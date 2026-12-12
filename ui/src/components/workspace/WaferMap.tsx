import { useEffect, useRef, useState } from "react";
import { dieColor, LEAK_SPEC_NA, STRIDE, type DisplayMode, type WaferSummary } from "@/lib/wafer";

interface Hover {
  i: number;
  px: number;
  py: number;
}

/** Canvas wafer digital twin with hover inspection. */
export function WaferMap({ data, mode }: { data: WaferSummary; mode: DisplayMode }) {
  const wrap = useRef<HTMLDivElement>(null);
  const cvs = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState(520);
  const [hover, setHover] = useState<Hover | null>(null);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => e && setSize(Math.max(260, Math.min(e.contentRect.width, 580))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    const c = cvs.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = size * dpr;
    c.height = size * dpr;
    const g = c.getContext("2d")!;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    const cx = size / 2;
    const R = size / 2 - 14;
    const k = R / 150;
    g.clearRect(0, 0, size, size);
    // substrate
    const grad = g.createRadialGradient(cx, cx, R * 0.2, cx, cx, R);
    grad.addColorStop(0, "#151c2a");
    grad.addColorStop(1, "#0c1119");
    g.fillStyle = grad;
    g.beginPath();
    g.arc(cx, cx, R, 0, Math.PI * 2);
    g.fill();
    g.strokeStyle = "rgba(124,200,232,0.35)";
    g.lineWidth = 1.5;
    g.stroke();
    // region rings
    g.setLineDash([3, 5]);
    g.strokeStyle = "rgba(233,237,243,0.18)";
    for (const r of [0.6, 0.85]) {
      g.beginPath();
      g.arc(cx, cx, R * r, 0, Math.PI * 2);
      g.stroke();
    }
    g.setLineDash([]);
    // notch
    g.fillStyle = "#0b0f15";
    g.beginPath();
    g.arc(cx, cx + R, 7, Math.PI, 0);
    g.fill();

    const d = data.dies;
    const n = d.length / STRIDE;
    const s = Math.max(2.2, size / 150);
    for (let i = 0; i < n; i++) {
      g.fillStyle = dieColor(mode, d, i);
      g.fillRect(cx + d[i * STRIDE]! * k - s / 2, cx + d[i * STRIDE + 1]! * k - s / 2, s, s);
    }
    if (data.wafer_type === "localized_defect") {
      g.setLineDash([6, 4]);
      g.strokeStyle = "rgba(240,82,82,0.95)";
      g.lineWidth = 2;
      g.strokeRect(cx + 50 * k, cx - 150 * k, 100 * k, 200 * k);
      g.setLineDash([]);
    }
    if (hover) {
      g.strokeStyle = "#ffffff";
      g.lineWidth = 2;
      g.strokeRect(cx + d[hover.i * STRIDE]! * k - 6, cx + d[hover.i * STRIDE + 1]! * k - 6, 12, 12);
    }
  }, [data, mode, size, hover]);

  const onMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - rect.left;
    const py = e.clientY - rect.top;
    const R = size / 2 - 14;
    const xmm = ((px - size / 2) / R) * 150;
    const ymm = ((py - size / 2) / R) * 150;
    const d = data.dies;
    let best = -1;
    let bd = 16;
    for (let i = 0; i < d.length / STRIDE; i++) {
      const dx = d[i * STRIDE]! - xmm;
      const dy = d[i * STRIDE + 1]! - ymm;
      const dd = dx * dx + dy * dy;
      if (dd < bd) {
        bd = dd;
        best = i;
      }
    }
    setHover(best >= 0 ? { i: best, px, py } : null);
  };

  const h = hover ? data.dies.slice(hover.i * STRIDE, hover.i * STRIDE + STRIDE) : null;

  return (
    <div ref={wrap} className="relative mx-auto w-full max-w-[640px]">
      <canvas
        ref={cvs}
        style={{ width: size, height: size }}
        className="mx-auto block cursor-crosshair"
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      />
      {hover && h && (
        <div
          className="pointer-events-none absolute z-10 w-52 rounded-xl p-3 font-mono text-xs glass-panel"
          style={{ left: Math.min(hover.px + 16, size - 210), top: Math.max(0, hover.py - 20) }}
        >
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-muted-foreground">DIE #{hover.i + 1}</span>
            <span className={h[6] ? "text-pass" : "text-fail"}>{h[6] ? "PASS" : "FAIL"}</span>
          </div>
          <div className="grid grid-cols-2 gap-y-0.5">
            <span className="text-muted-foreground">X, Y</span>
            <span>{h[0]!.toFixed(1)}, {h[1]!.toFixed(1)} mm</span>
            <span className="text-muted-foreground">Lg</span>
            <span>{h[2]!.toFixed(2)} nm</span>
            <span className="text-muted-foreground">Tox</span>
            <span>{h[3]!.toFixed(3)} nm</span>
            <span className="text-muted-foreground">Vth</span>
            <span>{h[4]!.toFixed(3)} V</span>
            <span className="text-muted-foreground">I_leak</span>
            <span className={h[5]! > LEAK_SPEC_NA ? "text-fail" : ""}>{h[5]!.toFixed(2)} nA</span>
          </div>
        </div>
      )}
    </div>
  );
}
