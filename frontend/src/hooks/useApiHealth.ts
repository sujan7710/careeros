import { useEffect, useState } from "react";
import { careerosApi } from "../services/api";
import type { HealthResponse } from "../types/api";

export function useApiHealth() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    careerosApi
      .getHealth()
      .then((res) => {
        if (!active) return;
        setHealth(res);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Backend unreachable");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  return { health, error, loading };
}

