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
  const [f, setF] = useState({ name: "", gstin: "", phone: "" });
  const [bank, setBank] = useState<Record<string, any>>({});
  const inv = () => qc.invalidateQueries({ queryKey: ["suppliers"] });
  const createM = useMutation({ mutationFn: () => api.createSupplier(f), onSuccess: () => { inv(); setF({ name: "", gstin: "", phone: "" }); } });

  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">{t("suppliers")}</h1>
      <form className="mt-4 grid gap-2 rounded-xl bg-white p-5 shadow sm:grid-cols-4" onSubmit={(e: FormEvent) => { e.preventDefault(); createM.mutate(); }}>
        <label>{t("name")}<input className={inp} required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label>GSTIN<input className={inp} value={f.gstin} onChange={(e) => setF({ ...f, gstin: e.target.value })} /></label>
        <label>{t("phone")}<input className={inp} value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></label>
        <button className={btn + " self-end"} disabled={createM.isPending}>{t("add_supplier")}</button>
      </form>
      <div className="mt-4 space-y-3">
        {list.data?.map((s: any) => (
          <div key={s.id} className="rounded-xl bg-white p-5 shadow">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong>{s.name}</strong><span className="rounded bg-slate-100 px-2 py-0.5 text-sm">{s.status} · trust {Math.round(s.trust_score)}</span>
              <span className="text-sm text-slate-500">{s.gstin || ""} {s.phone || ""}</span>
            </div>
            {user?.role === "owner" && (
              <div className="mt-3 grid gap-2 sm:grid-cols-6">
                <input className={inp} placeholder={t("bank_name")} aria-label={t("bank_name")} value={bank[s.id]?.bank_name ?? ""} onChange={(e) => setBank({ ...bank, [s.id]: { ...bank[s.id], bank_name: e.target.value } })} />
                <input className={inp} placeholder={t("account_number")} aria-label={t("account_number")} value={bank[s.id]?.account_number ?? ""} onChange={(e) => setBank({ ...bank, [s.id]: { ...bank[s.id], account_number: e.target.value } })} />
                <input className={inp} placeholder="IFSC" aria-label="IFSC" value={bank[s.id]?.ifsc ?? ""} onChange={(e) => setBank({ ...bank, [s.id]: { ...bank[s.id], ifsc: e.target.value } })} />
                <input className={inp} placeholder="UPI ID (e.g. shop@okaxis)" aria-label="UPI ID" value={bank[s.id]?.upi_id ?? ""} onChange={(e) => setBank({ ...bank, [s.id]: { ...bank[s.id], upi_id: e.target.value } })} />
                <button className="rounded bg-slate-800 px-3 py-1 text-white" onClick={async () => { await api.addBank(s.id, bank[s.id] ?? {}); inv(); }}>{t("add_bank")}</button>
                <button className="rounded border px-3 py-1" onClick={async () => { await api.verifySupplier(s.id); inv(); }}>{t("verify_supplier")}</button>
              </div>
            )}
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
  const [f, setF] = useState({ supplier_id: "", po_number: "", description: "", quantity: 1, unit_price: 0 });
  const createM = useMutation({ mutationFn: () => api.createPO({
    supplier_id: f.supplier_id, po_number: f.po_number,
    items: [{ description: f.description, quantity: Number(f.quantity), unit_price: Number(f.unit_price), tax_rate: 0 }],
  }), onSuccess: () => qc.invalidateQueries({ queryKey: ["pos"] }) });

  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">{t("purchase_orders")}</h1>
      <form className="mt-4 grid gap-2 rounded-xl bg-white p-5 shadow sm:grid-cols-6" onSubmit={(e: FormEvent) => { e.preventDefault(); createM.mutate(); }}>
        <label>{t("supplier")}<select className={inp} required value={f.supplier_id} onChange={(e) => setF({ ...f, supplier_id: e.target.value })}>
          <option value="">—</option>{suppliers.data?.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <label>PO No.<input className={inp} required value={f.po_number} onChange={(e) => setF({ ...f, po_number: e.target.value })} /></label>
        <label className="sm:col-span-2">{t("item")}<input className={inp} required value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
        <label>{t("qty")}<input className={inp} type="number" value={f.quantity} onChange={(e) => setF({ ...f, quantity: Number(e.target.value) })} /></label>
        <label>{t("unit_price")}<input className={inp} type="number" value={f.unit_price} onChange={(e) => setF({ ...f, unit_price: Number(e.target.value) })} /></label>
        <button className={btn + " self-end sm:col-span-6"}>{t("create_po")}</button>
      </form>
      <div className="mt-4 space-y-2">
        {pos.data?.map((p: any) => (
          <div key={p.id} className="rounded-lg bg-white p-4 shadow">
            <strong>{p.po_number}</strong> · {inr(p.expected_total)} · {p.status}
            <ul className="text-sm text-slate-600">{p.items?.map((i: any, ix: number) => <li key={ix}>{i.description} × {i.quantity} @ {inr(i.unit_price)}</li>)}</ul>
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
