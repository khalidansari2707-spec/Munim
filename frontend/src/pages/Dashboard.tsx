import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import { useAuth } from "../store/auth";

export const inr = (n: any) => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });
const COLORS = ["#059669", "#0d9488", "#f59e0b", "#2563eb", "#dc2626", "#7c3aed", "#db2777", "#0891b2"];

export const statusChip = (s: string) =>
  s === "paid_mock" || s === "approved" ? "bg-emerald-100 text-emerald-900" :
  s === "blocked" || s === "simulated_failed" ? "bg-red-100 text-red-900" :
  s === "on_hold" || s === "held" ? "bg-amber-100 text-amber-900" :
  s === "pending_approval" ? "bg-blue-100 text-blue-900" : "bg-slate-100 text-slate-800";

type Period = "today" | "week" | "month";

export default function Dashboard() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [period, setPeriod] = useState<Period>("week");
  const summary = useQuery({ queryKey: ["summary", period], queryFn: () => api.summary(period) });
  const budget = useQuery({ queryKey: ["budget"], queryFn: api.budgetStatus });
  const invoices = useQuery({ queryKey: ["invoices"], queryFn: () => api.invoices() });
  const spend = useQuery({ queryKey: ["spend"], queryFn: api.weeklySpend });
  const pnl = useQuery({ queryKey: ["pnl", period], queryFn: () => api.pnl(period) });
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: api.alerts });
  const b = budget.data;
  const pct = b?.configured ? Math.min(100, (b.used / b.limit) * 100) : 0;
  const catData = Object.entries(pnl.data?.expenses_by_category ?? {}).map(([name, value]) => ({ name, value }));
  const netVal = Number(summary.data?.net_earning ?? 0);
  const netCashVal = Number(summary.data?.net_cash ?? 0);
  const missingProfit = Number(summary.data?.sales_without_profit_count ?? 0);
  const pendingCount = Number(summary.data?.pending_approvals ?? 0);

  const Stat = ({ label, value, sub, extra, grad, testId }: any) => (
    <div data-testid={testId} className={`rounded-2xl p-4 sm:p-5 text-white shadow-soft bg-gradient-to-br ${grad}`}>
      <p className="text-sm text-white/85">{label}</p>
      <p className="mt-1 text-2xl sm:text-3xl font-extrabold break-words">{value}</p>
      {sub && <p className="mt-1 text-xs text-white/85">{sub}</p>}
      {extra}
    </div>
  );

  const periods: { id: Period; label: string }[] = [
    { id: "today", label: t("period_today") },
    { id: "week", label: t("period_week") },
    { id: "month", label: t("period_month") },
  ];

  return (
    <main className="mx-auto max-w-7xl p-3 sm:p-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h1 className="text-xl sm:text-2xl font-extrabold">{t("welcome")}, {user?.full_name} 👋</h1>
          <p className="text-sm text-slate-500">{t("dashboard_sub")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link className="btn-primary" to="/invoices">🧾 {t("upload_invoice")}</Link>
          <Link className="btn-ghost" to="/assistant">🤖 {t("ask_one")}</Link>
        </div>
      </div>

      {/* Period toggle (IST) */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        <div className="inline-flex rounded-xl bg-white p-1 shadow-sm border" role="tablist" aria-label="Earnings period (IST)">
          {periods.map((p) => (
            <button
              key={p.id}
              type="button"
              role="tab"
              aria-selected={period === p.id}
              onClick={() => setPeriod(p.id)}
              className={`rounded-lg px-3 py-1.5 text-sm font-semibold transition ${
                period === p.id ? "bg-emerald-700 text-white shadow" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
        <span className="text-xs font-medium text-slate-500">
          {summary.data?.date_from && summary.data?.date_to
            ? `${summary.data.date_from}${summary.data.date_from !== summary.data.date_to ? ` → ${summary.data.date_to}` : ""} (${t("ist_label")})`
            : t("ist_label")}
        </span>
      </div>

      {/* 7 Real Accounting Cards */}
      <div className="mt-3 grid gap-3 sm:gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-4">
        <Stat testId="card-total-sale" label={t("total_sale")} value={inr(summary.data?.total_sales)} grad="from-emerald-500 to-teal-600" />
        <Stat
          testId="card-total-purchase"
          label={t("total_purchase")}
          value={inr(summary.data?.total_purchase)}
          sub={t("purchase_breakdown", {
            paid: inr(summary.data?.paid_supplier_payments),
            cash: inr(summary.data?.cash_purchases),
          })}
          grad="from-cyan-600 to-teal-700"
        />
        <Stat
          testId="card-shop-expense"
          label={t("shop_expense_single")}
          value={inr(summary.data?.total_expenses)}
          sub={t("shop_expenses_only")}
          grad="from-amber-500 to-orange-600"
        />
        <Stat
          testId="card-profit-from-sale"
          label={t("profit_from_sale")}
          value={inr(summary.data?.total_sale_profit)}
          grad="from-sky-500 to-blue-600"
        />
      </div>
      <div className="mt-3 grid gap-3 sm:gap-4 grid-cols-1 sm:grid-cols-3">
        <Stat
          testId="card-net-earning"
          label={t("net_earning")}
          value={inr(netVal)}
          sub={t("net_earning_formula")}
          extra={
            <p className="mt-1 text-[11px] font-medium text-white/95" data-testid="net-earning-missing-profit">
              {missingProfit > 0 ? (
                <>
                  ⚠️ {t("missing_profit_note", { count: missingProfit })} ·{" "}
                  <Link to="/books" className="underline">{t("add_profit_link")}</Link>
                </>
              ) : (
                <>✓ {t("missing_profit_note", { count: 0 })}</>
              )}
            </p>
          }
          grad={netVal < 0 ? "from-rose-600 to-red-700" : "from-violet-600 to-indigo-700"}
        />
        <Stat
          testId="card-net-cash"
          label={t("net_cash")}
          value={inr(netCashVal)}
          sub={t("net_cash_formula")}
          grad={netCashVal < 0 ? "from-red-600 to-rose-700" : "from-emerald-600 to-green-700"}
        />
        <Stat
          testId="card-supplier-dues"
          label={t("supplier_dues")}
          value={inr(summary.data?.supplier_dues)}
          sub={t("supplier_dues_sub")}
          grad="from-slate-700 to-slate-900"
        />
      </div>

      {/* Pending Approvals strip */}
      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        <Link to="/payments" className="flex items-center gap-2 rounded-xl border bg-white px-3 py-2 text-sm shadow-sm hover:bg-slate-50">
          <span>⏳ {t("pending_approvals")}: <strong>{pendingCount}</strong></span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-600">{t("mock_paid")}: <strong>{inr(summary.data?.mock_paid_total)}</strong></span>
        </Link>
      </div>

      {alerts.data?.alerts?.length > 0 && (
        <section className="card mt-4" aria-label="alerts">
          <h2 className="font-bold">🚨 {t("attention")} ({alerts.data.count})</h2>
          <ul className="mt-2 space-y-2">
            {alerts.data.alerts.slice(0, 5).map((a: any, i: number) => (
              <li key={i}>
                <Link to={a.path} className={`flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${a.level === "critical" ? "bg-red-50 text-red-900" : a.level === "high" ? "bg-amber-50 text-amber-900" : "bg-blue-50 text-blue-900"}`}>
                  <span>{a.level === "critical" ? "⛔" : a.level === "high" ? "⚠️" : "ℹ️"}</span><span><strong>{a.title}:</strong> {a.message}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <section className="card xl:col-span-2" aria-label="weekly budget">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-bold">🎯 {t("weekly_budget")}</h2>
            {b?.configured ? <span className="text-sm">{t("used")} {inr(b.used)} / {inr(b.limit)} · <strong>{t("remaining")} {inr(b.remaining)}</strong></span> : <span>{t("budget_not_set")}</span>}
          </div>
          <div className="mt-3 h-5 overflow-hidden rounded-full bg-slate-200" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
            <div className={`h-5 rounded-full transition-all ${pct >= 100 ? "bg-red-600" : pct >= 80 ? "bg-amber-500" : "bg-gradient-to-r from-emerald-500 to-teal-500"}`} style={{ width: `${pct}%` }} />
          </div>
          <p className="mt-1 text-xs text-slate-500">{Math.round(pct)}% {t("used")} · {b?.allow_override ? t("override_on") : t("override_off")}</p>
          <div className="mt-4 h-56">
            <h3 className="mb-1 text-sm font-semibold text-slate-600">{t("shop_expenses")} — {t("weekly_spend_chart")}</h3>
            {spend.isLoading ? (
              <p className="pt-8 text-center text-sm text-slate-500">{t("loading")}</p>
            ) : (spend.data ?? []).length ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={spend.data ?? []}>
                  <CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="week_start" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} /><Tooltip formatter={(v: any) => inr(v)} />
                  <Bar dataKey="amount" fill="#059669" radius={[6, 6, 0, 0]} name={t("shop_expenses")} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <p className="pt-8 text-center text-sm text-slate-500">{t("no_entries_yet")}</p>
            )}
          </div>
        </section>

        <section className="card" aria-label="expenses by category">
          <h2 className="font-bold">🍩 {t("expenses_by_category")}</h2>
          <p className="text-xs text-slate-500">{t("shop_expenses_only")}</p>
          {pnl.isLoading ? (
            <p className="mt-4 text-sm text-slate-500">{t("loading")}</p>
          ) : catData.length ? (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={catData} dataKey="value" nameKey="name" innerRadius={45} outerRadius={80} label={({ name }: any) => name}>
                    {catData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                  </Pie>
                  <Tooltip formatter={(v: any) => inr(v)} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : <p className="mt-4 text-sm text-slate-500">{t("no_entries_yet")}</p>}
        </section>
      </div>

      <section className="card mt-4">
        <div className="flex items-center justify-between">
          <h2 className="font-bold">🧾 {t("recent_invoices")}</h2>
          <Link className="text-emerald-700 underline" to="/invoices">{t("view_all")}</Link>
        </div>
        {invoices.isLoading && <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>}
        <ul className="mt-2 divide-y">
          {(invoices.data ?? []).slice(0, 6).map((i: any) => (
            <li key={i.id}>
              <Link to={`/invoices/${i.id}`} className="flex flex-wrap items-center justify-between gap-2 py-2 hover:text-emerald-800">
                <strong>{i.invoice_number || i.id.slice(0, 8)}</strong><span className="text-slate-600">{i.supplier_name || "—"}</span>
                <span className="font-medium">{inr(i.total_amount)}</span>
                <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${statusChip(i.status)}`}>{i.status}</span>
              </Link>
            </li>
          ))}
          {!invoices.isLoading && invoices.data?.length === 0 && <li className="py-2 text-slate-500">{t("no_invoices")}</li>}
        </ul>
      </section>
    </main>
  );
}
