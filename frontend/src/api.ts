import { useEffect, useState } from "react";

export type Product = {
  id: string;
  sku: string;
  name: string;
  category: string;
  description: string;
  price: number;
  image: string;
  active: boolean;
  available: number;
  reserved?: number;
};
export type Session = {
  token: string;
  user: { id: string; email: string; role: string };
};
export type Order = {
  id: string;
  state: string;
  total: number;
  created_at: string;
  parked?: boolean;
  last_error?: string;
  email?: string;
};
export type Detail = Order & {
  items: {
    product_id: string;
    name: string;
    price: number;
    quantity: number;
  }[];
  history: { state: string; reason: string; created_at: string }[];
};
export type CartLine = { product: Product; quantity: number };
export const money = (minor: number) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(
    minor / 100,
  );
export const date = (value: string) =>
  new Date(value).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
export const label = (s: string) => s.toLowerCase().replaceAll("_", " ");
export function read<T>(storage: Storage, key: string, fallback: T): T {
  try {
    return JSON.parse(storage.getItem(key) || "null") ?? fallback;
  } catch {
    return fallback;
  }
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
): Promise<T> {
  const session = read<Session | null>(sessionStorage, "session", null);
  const headers: Record<string, string> = {};
  if (session) headers.Authorization = "Bearer " + session.token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch("/api/v1/" + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && session) {
      sessionStorage.removeItem("session");
      window.dispatchEvent(new Event("identity"));
    }
    throw Error(
      data?.error?.message || "Service unavailable. Please try again.",
    );
  }
  return data as T;
}
export function useData<T>(path: string, refresh = 0, interval = 0) {
  const [data, setData] = useState<T | null>(null),
    [error, setError] = useState("");
  useEffect(() => {
    let active = true,
      busy = false;
    setData(null);
    setError("");
    const load = async () => {
      if (busy) return;
      busy = true;
      try {
        const value = await api<T>(path);
        if (active) {
          setData(value);
          setError("");
        }
      } catch (e) {
        if (active) setError((e as Error).message);
      } finally {
        busy = false;
      }
    };
    void load();
    const timer = interval ? window.setInterval(load, interval) : 0;
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [path, refresh, interval]);
  return { data, error };
}
export const go = (path: string) => {
  window.location.hash = path;
};
export function useRoute() {
  const [route, setRoute] = useState(
    window.location.hash.slice(1) || "catalogue",
  );
  useEffect(() => {
    const update = () => {
      setRoute(window.location.hash.slice(1) || "catalogue");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}
