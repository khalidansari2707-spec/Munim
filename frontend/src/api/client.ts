const BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

export interface User { id: string; email: string; full_name: string; role: string; preferred_language: string; business_id: string; }
export interface TokenOut { access_token: string; refresh_token: string; token_type: string; user: User; }
export interface Business { id: string; name: string; gstin: string | null; address: string | null; currency: string; default_language: string; }

const ACCESS_KEY = "munim_access";
const REFRESH_KEY = "munim_refresh";

export const tokenStore = {
  get access() { return localStorage.getItem(ACCESS_KEY); },
  get refresh() { return localStorage.getItem(REFRESH_KEY); },
  set(t: TokenOut) { localStorage.setItem(ACCESS_KEY, t.access_token); localStorage.setItem(REFRESH_KEY, t.refresh_token); },
  clear() { localStorage.removeItem(ACCESS_KEY); localStorage.removeItem(REFRESH_KEY); },
};

async function call<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(init.headers as Record<string, string>) };
  if (tokenStore.access) headers.Authorization = `Bearer ${tokenStore.access}`;
  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (res.status === 401 && retry && tokenStore.refresh && !path.startsWith("/auth/")) {
    try {
      const r = await fetch(`${BASE}/auth/refresh`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: tokenStore.refresh }) });
      if (r.ok) { tokenStore.set(await r.json()); return call<T>(path, init, false); }
    } catch { /* fall through */ }
    tokenStore.clear();
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(body.detail ?? "Request failed");
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => call<{ status: string }>("/health"),
  register: (b: object) => call<TokenOut>("/auth/register", { method: "POST", body: JSON.stringify(b) }),
  login: (b: object) => call<TokenOut>("/auth/login", { method: "POST", body: JSON.stringify(b) }),
  me: () => call<User>("/auth/me"),
  getBusiness: () => call<Business>("/business"),
  updateBusiness: (b: object) => call<Business>("/business", { method: "PUT", body: JSON.stringify(b) }),
};
