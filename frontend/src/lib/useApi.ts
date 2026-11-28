"use client";
import { useCallback, useEffect, useState } from "react";
import { apiGet } from "./api";

type State<T> = { data: T | null; error: string | null; loading: boolean };

/** Fetch JSON from the backend; refetches when the path or params change. */
export function useApi<T>(path: string | null, params?: Record<string, string | number | boolean | undefined>) {
  const key = path ? path + JSON.stringify(params ?? {}) : null;
  const [state, setState] = useState<State<T>>({ data: null, error: null, loading: true });
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!path) return;
    const ctrl = new AbortController();
    setState((s) => ({ data: s.data, error: null, loading: true }));
    apiGet<T>(path, params, ctrl.signal)
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((err: Error) => {
        if (err.name !== "AbortError") setState({ data: null, error: err.message, loading: false });
      });
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, nonce]);

  const retry = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, retry };
}
