import { Link } from "@tanstack/react-router";
import logo from "@/assets/qlarity-logo.png";

export function QlarityMark({ className = "size-8" }: { className?: string }) {
  return <img src={logo} alt="" width={32} height={32} className={`${className} shrink-0 object-contain`} />;
}

export function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5" aria-label="Qlarity home">
      <QlarityMark />
      <span className="font-title text-xl font-bold uppercase leading-none tracking-[0.06em] title-gradient">Qlarity</span>
      <span className="hidden rounded-full border border-primary/30 px-2 py-0.5 font-mono text-[0.6rem] tracking-[0.18em] text-primary sm:inline">
        YIELD INTELLIGENCE
      </span>
    </Link>
  );
}
