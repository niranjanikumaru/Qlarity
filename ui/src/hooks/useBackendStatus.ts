import { useEffect, useState } from "react";

export interface BackendStatus {
  online: boolean | null;
  service?: string;
  version?: string;
  modelId?: string;
}

export function useBackendStatus(): BackendStatus {
  const [status, setStatus] = useState<BackendStatus>({ online: null });

  useEffect(() => {
    let active = true;

    async function check() {
      try {
        const res = await fetch("/api/model");
        if (!active) return;
        if (res.ok) {
          const data = await res.json();
          setStatus({
            online: true,
            service: "qlarity-api",
            version: "2.0.0",
            modelId: data.id ?? "illustrative-bulk-nmos-v2",
          });
        } else {
          setStatus({ online: false });
        }
      } catch {
        if (active) setStatus({ online: false });
      }
    }

    check();
    const timer = setInterval(check, 15000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  return status;
}
