import { Link } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Brand } from "./Logo";

const LINKS = [
  { href: "#process", label: "Process" },
  { href: "#devices", label: "Devices" },
  { href: "#quantum", label: "Quantum" },
];

export function Navbar() {
  return (
    <header className="fixed inset-x-0 top-0 z-30">
      <div className="mx-auto mt-4 flex max-w-7xl items-center justify-between rounded-full px-4 py-2.5 glass-panel sm:px-6">
        <Brand />
        <nav className="hidden items-center gap-8 text-sm text-muted-foreground md:flex">
          {LINKS.map((l) => (
            <a key={l.href} href={l.href} className="transition-colors hover:text-foreground">
              {l.label}
            </a>
          ))}
        </nav>
        <Button asChild variant="convex" size="sm" className="h-9 px-4">
          <Link to="/workspace">
            Open Workspace <ArrowRight />
          </Link>
        </Button>
      </div>
    </header>
  );
}
