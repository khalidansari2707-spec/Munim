const BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

export interface User { id: string; email: string; full_name: string; role: string; preferred_language: string; business_id: string; }
export interface TokenOut { access_token: string; refresh_token: string; token_type: string; user: User; }
export interface Business { id: string; name: string; gstin: string | null; address: string | null; currency: string; default_language: string; auto_pay_enabled?: boolean; auto_pay_limit?: number; }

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
    let msg = "Request failed";
    if (typeof body?.detail === "string") {
      msg = body.detail;
    } else if (Array.isArray(body?.detail)) {
      msg = body.detail
        .map((e: any) => String(e?.msg ?? e).replace(/^Value error,\s*/i, ""))
        .join("; ");
    } else if (res.statusText) {
      msg = res.statusText;
    }
    throw new Error(msg);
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
  // suppliers / POs / budgets
  suppliers: () => call<any[]>("/suppliers"),
  supplier: (id: string) => call<any>(`/suppliers/${id}`),
  createSupplier: (b: object) => call<any>("/suppliers", { method: "POST", body: JSON.stringify(b) }),
  updateSupplier: (id: string, b: object) => call<any>(`/suppliers/${id}`, { method: "PUT", body: JSON.stringify(b) }),
  addBank: (id: string, b: object) => call<any>(`/suppliers/${id}/bank-accounts`, { method: "POST", body: JSON.stringify(b) }),
  verifySupplier: (id: string) => call<any>(`/suppliers/${id}/verify`, { method: "POST" }),
  purchaseOrders: () => call<any[]>("/purchase-orders"),
  createPO: (b: object) => call<any>("/purchase-orders", { method: "POST", body: JSON.stringify(b) }),
  budgetStatus: () => call<any>("/budgets/status"),
  weeklyBudget: () => call<any>("/budgets/weekly"),
  putBudget: (b: object) => call<any>("/budgets/weekly", { method: "PUT", body: JSON.stringify(b) }),
  expenseCategories: () => call<string[]>("/expenses/categories"),
  expenses: () => call<any[]>("/expenses"),
  createExpense: (b: object) => call<any>("/expenses", { method: "POST", body: JSON.stringify(b) }),
  updateExpense: (id: string, b: object) => call<any>(`/expenses/${id}`, { method: "PUT", body: JSON.stringify(b) }),
  deleteExpense: (id: string) => call<any>(`/expenses/${id}`, { method: "DELETE" }),
  sales: () => call<any[]>("/sales"),
  createSale: (b: object) => call<any>("/sales", { method: "POST", body: JSON.stringify(b) }),
  updateSale: (id: string, b: object) => call<any>(`/sales/${id}`, { method: "PUT", body: JSON.stringify(b) }),
  deleteSale: (id: string) => call<any>(`/sales/${id}`, { method: "DELETE" }),
  cashPurchases: () => call<any[]>("/cash-purchases"),
  createCashPurchase: (b: object) => call<any>("/cash-purchases", { method: "POST", body: JSON.stringify(b) }),
  updateCashPurchase: (id: string, b: object) => call<any>(`/cash-purchases/${id}`, { method: "PUT", body: JSON.stringify(b) }),
  deleteCashPurchase: (id: string) => call<any>(`/cash-purchases/${id}`, { method: "DELETE" }),
  customers: () => call<any[]>("/customers"),
  createCustomer: (b: object) => call<any>("/customers", { method: "POST", body: JSON.stringify(b) }),
  createStaff: (b: object) => call<any>("/business/staff", { method: "POST", body: JSON.stringify(b) }),
  // invoices
  invoices: (params?: { q?: string; status?: string }) => {
    const qs = new URLSearchParams();
    if (params?.q) qs.set("q", params.q);
    if (params?.status) qs.set("status", params.status);
    const s = qs.toString();
    return call<any[]>(`/invoices${s ? "?" + s : ""}`);
  },
  invoiceFileBlob: async (id: string): Promise<Blob> => {
    const res = await fetch(`${BASE}/invoices/${id}/file`, { headers: tokenStore.access ? { Authorization: `Bearer ${tokenStore.access}` } : {} });
    if (!res.ok) throw new Error("file_unavailable");
    return res.blob();
  },
  alerts: () => call<any>("/dashboard/alerts"),
  invoice: (id: string) => call<any>(`/invoices/${id}`),
  verifyInvoice: (id: string) => call<any>(`/invoices/${id}/verify`, { method: "POST" }),
  updateInvoiceFields: (id: string, b: object) => call<any>(`/invoices/${id}/fields`, { method: "PUT", body: JSON.stringify(b) }),
  uploadInvoice: async (file: File) => {
    const fd = new FormData(); fd.append("file", file);
    const headers: Record<string, string> = {};
    if (tokenStore.access) headers.Authorization = `Bearer ${tokenStore.access}`;
    const res = await fetch(`${BASE}/invoices/upload`, { method: "POST", headers, body: fd });
    if (!res.ok) throw new Error((await res.json().catch(() => ({ detail: "Upload failed" }))).detail);
    return res.json();
  },
  // payments
  pendingPayments: () => call<any[]>("/payments/pending"),
  payments: (params?: { status?: string; invoice_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set("status", params.status);
    if (params?.invoice_id) qs.set("invoice_id", params.invoice_id);
    const s = qs.toString();
    return call<any[]>(`/payments${s ? "?" + s : ""}`);
  },
  paymentsForInvoice: (invoiceId: string) => call<any[]>(`/payments?invoice_id=${invoiceId}`),
  payment: (id: string) => call<any>(`/payments/${id}`),
  decide: (id: string, b: object) => call<any>(`/payments/${id}/decision`, { method: "POST", body: JSON.stringify(b) }),
  simulate: (id: string) => call<any>(`/payments/${id}/simulate`, { method: "POST" }),
  transactions: () => call<any[]>("/transactions"),
  // analytics / assistant / audit
  summary: (period = "all") => call<any>(`/analytics/summary?period=${encodeURIComponent(period)}`),
  weeklySpend: () => call<any[]>("/analytics/weekly-spend"),
  pnl: (period = "all") => call<any>(`/analytics/pnl?period=${encodeURIComponent(period)}`),
  cashflow: () => call<any>("/analytics/cashflow"),
  assistant: (message: string, language: string) => call<any>("/assistant/message", { method: "POST", body: JSON.stringify({ message, language }) }),
  assistantHistory: () => call<any[]>("/assistant/history"),
  audit: () => call<any[]>("/audit?limit=200"),
  auditVerify: () => call<any>("/audit/verify"),
};
export const apiBase = BASE;
