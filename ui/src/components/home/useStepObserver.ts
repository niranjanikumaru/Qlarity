import { useEffect, useState } from "react";

/** Marks `.story-step` elements active while they sit in the middle of the viewport. Returns active ids. */
export function useStepObserver() {
  const [active, setActive] = useState<Set<string>>(new Set());
  useEffect(() => {
    const els = Array.from(document.querySelectorAll<HTMLElement>(".story-step"));
    const io = new IntersectionObserver(
      (entries) => {
        setActive((prev) => {
          const next = new Set(prev);
          for (const e of entries) {
            const el = e.target as HTMLElement;
            el.dataset["active"] = String(e.isIntersecting);
            if (el.id) {
              if (e.isIntersecting) next.add(el.id);
              else next.delete(el.id);
            }
          }
          return next;
        });
      },
      { rootMargin: "-30% 0px -30% 0px" },
    );
    els.forEach((el) => io.observe(el));
    return () => io.disconnect();
  }, []);
  return active;
}
