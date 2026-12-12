export function YieldRing({ value, label }: { value: number; label: string }) {
  const r = 26;
  const c = 2 * Math.PI * r;
  return (
    <div className="flex items-center gap-3">
      <svg viewBox="0 0 64 64" className="size-16 -rotate-90">
        <circle cx="32" cy="32" r={r} fill="none" stroke="var(--glass-border)" strokeWidth="5" />
        <circle
          cx="32"
          cy="32"
          r={r}
          fill="none"
          stroke="var(--pass)"
          strokeWidth="5"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - value / 100)}
        />
      </svg>
      <div>
        <div className="font-mono text-xl">{value}%</div>
        <div className="text-xs text-muted-foreground">{label}</div>
      </div>
    </div>
  );
}

export function Sparkline() {
  const pts = [8, 12, 10, 16, 14, 20, 18, 26, 24, 30, 29, 36];
  const d = pts.map((y, i) => `${i ? "L" : "M"}${i * 9},${40 - y}`).join("");
  return (
    <svg viewBox="0 0 100 40" className="h-9 w-24">
      <path d={d} fill="none" stroke="var(--quantum)" strokeWidth="2" />
    </svg>
  );
}

export function LiveDot({ label }: { label: string }) {
  return (
    <span className="flex items-center gap-2 text-xs text-muted-foreground">
      <span className="size-2 animate-pulse-dot rounded-full bg-pass" />
      {label}
    </span>
  );
}
