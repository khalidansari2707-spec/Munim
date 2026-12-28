import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useAuth } from "../store/auth";
import { inr } from "./Dashboard";
import LanguageSelector from "../components/LanguageSelector";

const inp = "mt-1 w-full rounded border px-2 py-1";
const btn = "rounded bg-emerald-700 px-4 py-2 text-white";

export function SuppliersPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { user } = useAuth();
  const list = useQuery({ queryKey: ["suppliers"], queryFn: api.suppliers });
  const emptyForm = { name: "", contact_name: "", email: "", phone: "", gstin: "", account_number: "", ifsc: "", upi_id: "" };
  const [f, setF] = useState(emptyForm);
  const [msg, setMsg] = useState("");
  const inv = () => qc.invalidateQueries({ queryKey: ["suppliers"] });
  const createM = useMutation({
    mutationFn: () => api.createSupplier(f),
    onSuccess: () => { inv(); setF(emptyForm); setMsg("Supplier saved. Verify bank/UPI details once below."); },
    onError: (e: any) => setMsg("⛔ " + e.message),
  });

  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">{t("suppliers")}</h1>
      <p className="mt-1 text-sm text-slate-500">Save supplier contact, bank account, and UPI details once. Owner verifies bank/UPI once.</p>
      {msg && <p role="status" className="mt-2 rounded-xl bg-emerald-50 p-3 text-sm font-medium">{msg}</p>}
      <form className="mt-4 grid gap-2 rounded-xl bg-white p-5 shadow sm:grid-cols-4" onSubmit={(e: FormEvent) => { e.preventDefault(); setMsg(""); createM.mutate(); }}>
        <label>{t("name")} *<input className={inp} required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label>Contact person<input className={inp} value={f.contact_name} onChange={(e) => setF({ ...f, contact_name: e.target.value })} /></label>
        <label>Email<input className={inp} type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></label>
        <label>Mobile<input className={inp} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
        <label>GSTIN<input className={inp} value={f.gstin} onChange={(e) => setF({ ...f, gstin: e.target.value })} /></label>
        <label>{t("account_number")}<input className={inp} value={f.account_number} onChange={(e) => setF({ ...f, account_number: e.target.value })} /></label>
        <label>IFSC<input className={inp} value={f.ifsc} onChange={(e) => setF({ ...f, ifsc: e.target.value })} /></label>
        <label>UPI ID<input className={inp} placeholder="shop@okaxis" value={f.upi_id} onChange={(e) => setF({ ...f, upi_id: e.target.value })} /></label>
        <button className={btn + " sm:col-span-4"} disabled={createM.isPending}>{t("add_supplier")}</button>
      </form>
      <div className="mt-4 space-y-3">
        {list.data?.map((s: any) => (
          <div key={s.id} className="rounded-xl bg-white p-5 shadow">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <strong>{s.name}</strong>
                {s.contact_name && <span className="ml-2 text-sm text-slate-600">({s.contact_name})</span>}
                <span className={`ml-2 rounded px-2 py-0.5 text-xs font-semibold ${s.bank_verified ? "bg-emerald-100 text-emerald-900" : "bg-amber-100 text-amber-900"}`}>
                  {s.bank_verified ? "✓ Bank/UPI verified" : "⏳ Unverified bank/UPI"}
                </span>
              </div>
              <span className="text-sm text-slate-500">{s.phone || ""} {s.email || ""} {s.gstin || ""}</span>
            </div>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm text-slate-600">
              <span>
                Acct: <strong>{s.account_number_masked || "—"}</strong> · IFSC: <strong>{s.ifsc || "—"}</strong> · UPI: <strong>{s.upi_id || "—"}</strong>
              </span>
              {user?.role === "owner" && !s.bank_verified && (
                <button
                  className="rounded-lg bg-emerald-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
                  onClick={async () => { await api.verifySupplier(s.id); inv(); setMsg(`Verified bank/UPI for ${s.name}.`); }}
                >✓ Verify bank/UPI details</button>
              )}
            </div>
          </div>
        ))}
      </div>
    </main>
  );
}

export function PurchaseOrdersPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const suppliers = useQuery({ queryKey: ["suppliers"], queryFn: api.suppliers });
  const pos = useQuery({ queryKey: ["pos"], queryFn: api.purchaseOrders });
  const [supplierId, setSupplierId] = useState("");
  const [items, setItems] = useState([{ description: "", quantity: 1, unit_price: 0 }]);
  const autoTotal = items.reduce((sum, it) => sum + Number(it.quantity || 0) * Number(it.unit_price || 0), 0);
  const updateItem = (idx: number, patch: Partial<{ description: string; quantity: number; unit_price: number }>) =>
    setItems((prev) => prev.map((it, i) => (i === idx ? { ...it, ...patch } : it)));
  const createM = useMutation({
    mutationFn: () => api.createPO({
      supplier_id: supplierId,
      items: items.map((it) => ({ description: it.description, quantity: Number(it.quantity), unit_price: Number(it.unit_price), tax_rate: 0 })),
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["pos"] }); setItems([{ description: "", quantity: 1, unit_price: 0 }]); },
  });
  const supName = (sid: string) => suppliers.data?.find((s: any) => s.id === sid)?.name || "Supplier";

  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">Orders (Optional)</h1>
      <p className="mt-1 text-sm text-slate-500">Add one or more items — no PO number needed. Invoices are matched automatically against open orders; paid orders close automatically.</p>
      <form className="mt-4 space-y-3 rounded-xl bg-white p-5 shadow" onSubmit={(e: FormEvent) => { e.preventDefault(); createM.mutate(); }}>
        <label className="block max-w-sm">{t("supplier")}
          <select className={inp} required value={supplierId} onChange={(e) => setSupplierId(e.target.value)}>
            <option value="">—</option>{suppliers.data?.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <div className="space-y-2">
          {items.map((it, idx) => (
            <div key={idx} className="grid gap-2 sm:grid-cols-12">
              <label className="sm:col-span-5">{t("item")}
                <input className={inp} required value={it.description} onChange={(e) => updateItem(idx, { description: e.target.value })} />
              </label>
              <label className="sm:col-span-2">{t("qty")}
                <input className={inp} type="number" min={1} value={it.quantity} onChange={(e) => updateItem(idx, { quantity: Number(e.target.value) })} />
              </label>
              <label className="sm:col-span-3">{t("unit_price")} (₹)
                <input className={inp} type="number" min={0} step="0.01" value={it.unit_price} onChange={(e) => updateItem(idx, { unit_price: Number(e.target.value) })} />
              </label>
              <div className="flex items-end justify-between gap-2 sm:col-span-2">
                <span className="pb-1.5 text-sm font-semibold text-slate-700">{inr(Number(it.quantity || 0) * Number(it.unit_price || 0))}</span>
                {items.length > 1 && (
                  <button type="button" className="rounded border px-2 py-1 text-xs text-red-700" onClick={() => setItems((prev) => prev.filter((_, i) => i !== idx))}>✕</button>
                )}
              </div>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <button type="button" className="rounded-lg border px-3 py-1.5 text-sm font-medium hover:bg-slate-50"
            onClick={() => setItems((prev) => [...prev, { description: "", quantity: 1, unit_price: 0 }])}>
            + Add item
          </button>
          <div className="flex items-center gap-4">
            <span className="text-sm text-slate-600">Auto total: <strong className="text-lg text-emerald-700">{inr(autoTotal)}</strong></span>
            <button className={btn} disabled={createM.isPending}>Save Order</button>
          </div>
        </div>
      </form>
      <div className="mt-4 space-y-2">
        {pos.data?.map((p: any) => (
          <div key={p.id} className="rounded-lg bg-white p-4 shadow">
            <div className="flex items-center justify-between">
              <strong>{supName(p.supplier_id)}</strong>
              <span>
                <strong className="mr-2">{inr(p.expected_total)}</strong>
                <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${p.status === "closed" ? "bg-slate-200 text-slate-700" : "bg-emerald-100 text-emerald-900"}`}>
                  {p.status}
                </span>
              </span>
            </div>
            <ul className="mt-1 text-sm text-slate-600">{p.items?.map((i: any, ix: number) => <li key={ix}>{i.description} × {i.quantity} @ {inr(i.unit_price)}</li>)}</ul>
          </div>
        ))}
      </div>
    </main>
  );
}

export function BudgetsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ["budget"], queryFn: api.budgetStatus });
  const weekly = useQuery({ queryKey: ["weekly"], queryFn: api.weeklyBudget });
  const [limit, setLimit] = useState(30000);
  const [allowOverride, setAllowOverride] = useState(false);
  const saveM = useMutation({ mutationFn: () => api.putBudget({ limit_amount: Number(limit), is_hard_limit: true, allow_override: allowOverride }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["budget"] }); qc.invalidateQueries({ queryKey: ["weekly"] }); } });
  return (
    <main className="mx-auto max-w-4xl p-4">
      <h1 className="text-2xl font-bold">{t("budgets")}</h1>
      <section className="mt-4 rounded-xl bg-white p-5 shadow">
        <p>{t("weekly_budget")}: {status.data?.configured ? `${inr(status.data.used)} / ${inr(status.data.limit)} · ${t("remaining")} ${inr(status.data.remaining)}` : t("budget_not_set")}</p>
        <label className="mt-3 block">{t("weekly_limit")} ₹<input className={inp} type="number" value={limit} onChange={(e) => setLimit(Number(e.target.value))} /></label>
        <label className="mt-2 flex items-center gap-2"><input type="checkbox" checked={allowOverride} onChange={(e) => setAllowOverride(e.target.checked)} /> {t("allow_override")}</label>
        <p className="text-sm text-slate-500">{t("hard_limit_hint")}</p>
        <button className={btn + " mt-3"} onClick={() => saveM.mutate()} disabled={saveM.isPending}>{t("save")}</button>
        {saveM.isSuccess && <span className="ml-2 text-emerald-700">{t("saved")}</span>}
      </section>
      <section className="mt-4 rounded-xl bg-white p-5 shadow">
        <h2 className="font-semibold">{t("history")}</h2>
        {weekly.data?.history?.map((h: any) => <p key={h.week_start}>{h.week_start} — {inr(h.limit_amount)}</p>)}
      </section>
    </main>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const { user } = useAuth();
  const biz = useQuery({ queryKey: ["business"], queryFn: api.getBusiness });
  const [f, setF] = useState<any>(null);
  const [savedMsg, setSavedMsg] = useState("");
  const [staff, setStaff] = useState({ email: "", password: "", full_name: "" });
  const v = f ?? biz.data ?? { name: "", gstin: "", address: "", auto_pay_enabled: false, auto_pay_limit: 0 };
  return (
    <main className="mx-auto max-w-4xl p-4">
      <h1 className="text-2xl font-bold">{t("settings")}</h1>
      <section className="mt-4 rounded-xl bg-white p-5 shadow">
        <h2 className="font-semibold">{t("business_name")}</h2>
        <label className="block">{t("name")}<input className={inp} value={v.name} onChange={(e) => setF({ ...v, name: e.target.value })} /></label>
        <label className="mt-2 block">GSTIN<input className={inp} value={v.gstin ?? ""} onChange={(e) => setF({ ...v, gstin: e.target.value })} /></label>
        <label className="mt-2 block">{t("address")}<input className={inp} value={v.address ?? ""} onChange={(e) => setF({ ...v, address: e.target.value })} /></label>
        <div className="mt-2"><LanguageSelector /></div>
        {user?.role === "owner" && (
          <div className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-4">
            <h3 className="font-semibold text-amber-900">Auto-Pay (TEST MODE only)</h3>
            <p className="mt-1 text-xs text-amber-800">
              Pays ONLY 100% clean, low-risk, high-confidence invoices matching PO, supplier, bank/UPI and weekly budget in the sandbox. Owner-corrected or unusual invoices ALWAYS require explicit owner approval.
            </p>
            <label className="mt-2 flex items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={Boolean(v.auto_pay_enabled)}
                onChange={(e) => setF({ ...v, auto_pay_enabled: e.target.checked })}
              />
              Enable TEST MODE auto-pay
            </label>
            <label className="mt-2 block text-sm">
              Per-payment auto-pay limit (₹)
              <input
                className={inp}
                type="number"
                min={0}
                value={v.auto_pay_limit ?? 0}
                onChange={(e) => setF({ ...v, auto_pay_limit: Number(e.target.value) })}
              />
            </label>
          </div>
        )}
        <button className={btn + " mt-3"} onClick={async () => {
          setSavedMsg("");
          await api.updateBusiness({
            name: v.name,
            gstin: v.gstin,
            address: v.address,
            auto_pay_enabled: Boolean(v.auto_pay_enabled),
            auto_pay_limit: Number(v.auto_pay_limit ?? 0),
          });
          qc.invalidateQueries({ queryKey: ["business"] });
          setSavedMsg(t("saved"));
        }}>{t("save")}</button>
        {savedMsg && <span className="ml-2 text-emerald-700">{savedMsg}</span>}
        <p className="mt-2 text-sm">{user?.email} · {user?.role}</p>
      </section>
      {user?.role === "owner" && (
        <section className="mt-4 rounded-xl bg-white p-5 shadow">
          <h2 className="font-semibold">{t("add_staff")}</h2>
          {(["full_name", "email", "password"] as const).map((k) => (
            <label key={k} className="mt-2 block">{k}<input className={inp} type={k === "password" ? "password" : "text"} value={(staff as any)[k]} onChange={(e) => setStaff({ ...staff, [k]: e.target.value })} /></label>
          ))}
          <button className={btn + " mt-3"} onClick={async () => { await api.createStaff(staff); setStaff({ email: "", password: "", full_name: "" }); }}>{t("add_staff")}</button>
        </section>
      )}
    </main>
  );
}
