import { useEffect, useRef, useState } from "react";

/** Shown once per full page load; client-side navigation back to "/" skips it. */
let shownThisLoad = false;
export const needsLoader = () => !shownThisLoad;

const MIN_MS = 2800; // long enough to enjoy the little fab
const MAX_MS = 8000; // never hold the page hostage if the 3D is slow or unavailable
const R = 138;
const C = 2 * Math.PI * R;

/** Die grid clipped to the wafer, each die "passing" (lighting up) in a sweep. */
const DIES = (() => {
  const out: { x: number; y: number; d: number; fail: boolean }[] = [];
  const cx = 78, cy = 110, step = 10.5;
  for (let r = -4; r <= 4; r++)
    for (let c = -4; c <= 4; c++) {
      const x = cx + c * step, y = cy + r * step;
      if (Math.hypot(x - cx, y - cy) > 40) continue;
      out.push({ x: x - 4, y: y - 4, d: (r + 4) * 0.18 + (c + 4) * 0.06, fail: (r * 7 + c * 3) % 11 === 0 });
    }
  return out;
})();

const TRACES = [
  "M136 70 H150 V90",
  "M136 150 H146 V130",
  "M206 72 H192 V90",
  "M206 150 H196 V130",
  "M170 62 V90",
  "M170 162 V130",
];

function FabCartoon() {
  return (
    <svg viewBox="0 0 240 240" className="size-full" aria-hidden>
      <defs>
        <radialGradient id="ld-bg" cx="50%" cy="38%" r="65%">
          <stop offset="0" stopColor="var(--title-purple)" stopOpacity="0.28" />
          <stop offset="1" stopColor="var(--background)" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="ld-wafer" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="var(--pearl)" />
          <stop offset="0.5" stopColor="var(--title-purple)" stopOpacity="0.55" />
          <stop offset="1" stopColor="var(--quantum)" stopOpacity="0.6" />
        </linearGradient>
        <linearGradient id="ld-board" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="var(--title-purple)" stopOpacity="0.55" />
          <stop offset="1" stopColor="var(--title-purple)" stopOpacity="0.2" />
        </linearGradient>
        <clipPath id="ld-clip">
          <circle cx="120" cy="120" r="108" />
        </clipPath>
      </defs>

      <g clipPath="url(#ld-clip)">
        <rect width="240" height="240" fill="url(#ld-bg)" />
        {/* faint cleanroom grid */}
        <g stroke="var(--glass-border)" strokeWidth="0.6">
          {Array.from({ length: 11 }, (_, i) => (
            <path key={i} d={`M${20 + i * 20} 0 V240 M0 ${20 + i * 20} H240`} />
          ))}
        </g>

        {/* circuit board + chip */}
        <rect x="132" y="56" width="78" height="112" rx="7" fill="url(#ld-board)" stroke="var(--title-purple)" strokeOpacity="0.7" />
        <g fill="none" stroke="var(--quantum)" strokeWidth="1.6" strokeLinecap="round" strokeDasharray="5 7">
          {TRACES.map((d, i) => (
            <path key={d} d={d}>
              <animate attributeName="stroke-dashoffset" values="24;0" dur={`${0.9 + i * 0.12}s`} repeatCount="indefinite" />
            </path>
          ))}
        </g>
        <g fill="var(--quantum)">
          {[[136, 70], [136, 150], [206, 72], [206, 150], [170, 62], [170, 162]].map(([x, y]) => (
            <circle key={`${x}-${y}`} cx={x} cy={y} r="2.4" />
          ))}
        </g>
        <g stroke="var(--pearl)" strokeWidth="1.4" strokeLinecap="round" opacity="0.85">
          {[0, 1, 2, 3, 4].map((i) => (
            <path key={i} d={`M${156 + i * 7} 86 v-4 M${156 + i * 7} 134 v4 M146 ${96 + i * 7} h-4 M194 ${96 + i * 7} h4`} />
          ))}
        </g>
        <rect x="148" y="88" width="44" height="44" rx="5" fill="var(--background)" stroke="var(--pearl)" strokeOpacity="0.6" />
        <rect x="160" y="100" width="20" height="20" rx="3" fill="var(--pass)">
          <animate attributeName="opacity" values="0.35;1;0.35" dur="1.6s" repeatCount="indefinite" />
        </rect>

        {/* floor */}
        <rect x="12" y="172" width="216" height="5" rx="2.5" fill="var(--title-purple)" opacity="0.8" />

        {/* wafer on its stand */}
        <rect x="70" y="156" width="16" height="16" rx="2" fill="var(--pearl)" opacity="0.5" />
        <circle cx="78" cy="110" r="48" fill="url(#ld-wafer)" stroke="var(--pearl)" strokeWidth="2" />
        <circle cx="78" cy="110" r="43" fill="var(--background)" opacity="0.35" />
        {DIES.map((die, i) => (
          <rect key={i} x={die.x} y={die.y} width="8" height="8" rx="1.2" fill={die.fail ? "var(--fail)" : "var(--pass)"} opacity="0.15">
            <animate attributeName="opacity" values="0.15;0.15;0.95;0.95;0.15" keyTimes="0;0.1;0.25;0.85;1" dur="3.2s" begin={`${die.d}s`} repeatCount="indefinite" />
          </rect>
        ))}

        {/* left robot arm: shoulder sweeps, gripper taps the dies */}
        <rect x="18" y="158" width="28" height="14" rx="4" fill="var(--pearl)" />
        <g>
          <animateTransform attributeName="transform" type="rotate" values="-6 32 156;18 32 156;-6 32 156" dur="2.4s" repeatCount="indefinite" />
          <path d="M32 156 L32 104" stroke="var(--pearl)" strokeWidth="9" strokeLinecap="round" />
          <g>
            <animateTransform attributeName="transform" type="rotate" values="20 32 104;-4 32 104;20 32 104" dur="2.4s" repeatCount="indefinite" />
            <path d="M32 104 L70 98" stroke="var(--pearl)" strokeWidth="7" strokeLinecap="round" />
            <path d="M70 98 l-4 9 M70 98 l5 8" stroke="var(--quantum)" strokeWidth="2.6" strokeLinecap="round" />
            <circle cx="70" cy="98" r="3.5" fill="var(--title-purple)" />
          </g>
          <circle cx="32" cy="104" r="5" fill="var(--quantum)" />
        </g>
        <circle cx="32" cy="156" r="6" fill="var(--title-purple)" />

        {/* right robot arm: nods over the chip with a little spark */}
        <rect x="196" y="158" width="28" height="14" rx="4" fill="var(--pearl)" />
        <g>
          <animateTransform attributeName="transform" type="rotate" values="4 210 156;-12 210 156;4 210 156" dur="1.9s" repeatCount="indefinite" />
          <path d="M210 156 L210 112" stroke="var(--pearl)" strokeWidth="9" strokeLinecap="round" />
          <g>
            <animateTransform attributeName="transform" type="rotate" values="-8 210 112;10 210 112;-8 210 112" dur="1.9s" repeatCount="indefinite" />
            <path d="M210 112 L180 104" stroke="var(--pearl)" strokeWidth="7" strokeLinecap="round" />
            <path d="M180 104 l-3 7" stroke="var(--quantum)" strokeWidth="3" strokeLinecap="round" />
            <circle cx="176" cy="113" r="3" fill="var(--quantum)">
              <animate attributeName="r" values="1;4.5;1" dur="0.5s" repeatCount="indefinite" />
              <animate attributeName="opacity" values="1;0.2;1" dur="0.5s" repeatCount="indefinite" />
            </circle>
          </g>
          <circle cx="210" cy="112" r="5" fill="var(--quantum)" />
        </g>
        <circle cx="210" cy="156" r="6" fill="var(--title-purple)" />

        {/* cute cleanroom technician with a tablet */}
        <g>
          <animateTransform attributeName="transform" type="translate" values="0 0;0 -2.5;0 0" dur="1.4s" repeatCount="indefinite" />
          <rect x="112" y="160" width="6" height="12" rx="3" fill="var(--pearl)" />
          <rect x="121" y="160" width="6" height="12" rx="3" fill="var(--pearl)" />
          <rect x="108" y="136" width="23" height="28" rx="9" fill="var(--pearl)" />
          <circle cx="119.5" cy="124" r="12" fill="var(--pearl)" />
          <rect x="111" y="119" width="17" height="9" rx="4.5" fill="var(--background)" />
          <ellipse cx="116" cy="123.5" rx="1.5" ry="1.6" fill="var(--quantum)">
            <animate attributeName="ry" values="1.6;1.6;0.2;1.6" keyTimes="0;0.9;0.95;1" dur="3s" repeatCount="indefinite" />
          </ellipse>
          <ellipse cx="123" cy="123.5" rx="1.5" ry="1.6" fill="var(--quantum)">
            <animate attributeName="ry" values="1.6;1.6;0.2;1.6" keyTimes="0;0.9;0.95;1" dur="3s" repeatCount="indefinite" />
          </ellipse>
          <circle cx="112.5" cy="131" r="1.8" fill="var(--title-purple)" opacity="0.6" />
          <circle cx="126.5" cy="131" r="1.8" fill="var(--title-purple)" opacity="0.6" />
          <rect x="124" y="143" width="11" height="14" rx="2" fill="var(--title-purple)" stroke="var(--pearl)" strokeWidth="1" />
          <path d="M126.5 152 l2 -3 l2 2 l2 -4" stroke="var(--pass)" strokeWidth="1.2" fill="none" strokeLinecap="round" />
        </g>
      </g>
    </svg>
  );
}

export function LoadingScreen({ onDone }: { onDone: () => void }) {
  const [progress, setProgress] = useState(0);
  const [leaving, setLeaving] = useState(false);
  const done = useRef(onDone);
  done.current = onDone;

  useEffect(() => {
    const html = document.documentElement;
    const prevOverflow = html.style.overflow;
    html.style.overflow = "hidden";
    window.scrollTo(0, 0);
    const start = performance.now();
    let raf = 0;
    let exitTimer: ReturnType<typeof setTimeout> | undefined;
    const tick = () => {
      const t = performance.now() - start;
      const ready = !!document.querySelector("[data-scene-ready]");
      const cap = ready || t > MAX_MS ? 1 : 0.92;
      const p = Math.min(cap, t / MIN_MS);
      setProgress(p);
      if (p >= 1) {
        setLeaving(true);
        exitTimer = setTimeout(() => {
          shownThisLoad = true;
          html.style.overflow = prevOverflow;
          done.current();
        }, 700);
        return;
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      if (exitTimer) clearTimeout(exitTimer);
      html.style.overflow = prevOverflow;
    };
  }, []);

  return (
    <div
      role="status"
      aria-label={`Loading Qlarity, ${Math.round(progress * 100)} percent`}
      className={`fixed inset-0 z-50 grid place-items-center bg-background transition-opacity duration-700 ${leaving ? "pointer-events-none opacity-0" : "opacity-100"}`}
    >
      <div className="pointer-events-none absolute inset-0 grid-fade opacity-60" />
      <div className="relative flex flex-col items-center gap-7">
        <div className="relative aspect-square w-[min(80vw,340px)]">
          {/* loading ring */}
          <svg viewBox="0 0 300 300" className="absolute inset-0 size-full" aria-hidden>
            <defs>
              <linearGradient id="ld-ring" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stopColor="var(--title-green)" />
                <stop offset="1" stopColor="var(--title-purple)" />
              </linearGradient>
            </defs>
            <circle cx="150" cy="150" r={R} fill="none" stroke="var(--glass-border)" strokeWidth="6" />
            <circle
              cx="150"
              cy="150"
              r={R}
              fill="none"
              stroke="url(#ld-ring)"
              strokeWidth="6"
              strokeLinecap="round"
              strokeDasharray={C}
              strokeDashoffset={C * (1 - progress)}
              transform="rotate(-90 150 150)"
              style={{ filter: "drop-shadow(0 0 8px color-mix(in oklab, var(--title-purple) 70%, transparent))" }}
            />
            <g className="loader-spin">
              <circle cx="150" cy="150" r="147" fill="none" stroke="var(--title-green)" strokeOpacity="0.55" strokeWidth="1.5" strokeDasharray="2 10" />
            </g>
            <g className="loader-spin-rev">
              <circle cx="150" cy="150" r="129" fill="none" stroke="var(--title-purple)" strokeOpacity="0.5" strokeWidth="1" strokeDasharray="40 18 4 18" />
            </g>
          </svg>
          <div className="absolute inset-[9%] overflow-hidden rounded-full">
            <FabCartoon />
          </div>
        </div>
        <div className="flex flex-col items-center gap-2">
          <span className="font-title text-3xl font-bold uppercase tracking-[0.06em] title-gradient">Qlarity</span>
          <span className="font-mono text-[0.7rem] tracking-[0.28em] text-muted-foreground">
            CALIBRATING FAB · <span className="tabular-nums text-foreground">{String(Math.round(progress * 100)).padStart(2, "0")}%</span>
          </span>
        </div>
      </div>
    </div>
  );
}
