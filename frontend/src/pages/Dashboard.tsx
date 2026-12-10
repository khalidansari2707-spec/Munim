import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useAuth } from "../store/auth";

export const inr = (n: any) => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });

export default function Dashboard() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const summary = useQuery({ queryKey: ["summary"], queryFn: api.summary });
  const budget = useQuery({ queryKey: ["budget"], queryFn: api.budgetStatus });
  const invoices = useQuery({ queryKey: ["invoices"], queryFn: api.invoices });
  const b = budget.data;
  const pct = b?.configured ? Math.min(100, (b.used / b.limit) * 100) : 0;

  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">{t("welcome")}, {user?.full_name}</h1>
      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl bg-white p-5 shadow"><p className="text-slate-500">{t("sales")}</p><p className="text-2xl font-bold">{inr(summary.data?.total_sales)}</p></div>
        <div className="rounded-xl bg-white p-5 shadow"><p className="text-slate-500">{t("expenses")}</p><p className="text-2xl font-bold">{inr(summary.data?.total_expenses)}</p></div>
        <div className="rounded-xl bg-white p-5 shadow"><p className="text-slate-500">{t("profit")}</p><p className="text-2xl font-bold text-emerald-700">{inr(summary.data?.profit)}</p></div>
        <div className="rounded-xl bg-white p-5 shadow"><p className="text-slate-500">{t("pending_approvals")}</p><p className="text-2xl font-bold">{summary.data?.pending_approvals ?? 0}</p></div>
      </div>

      <section className="mt-4 rounded-xl bg-white p-5 shadow" aria-label="weekly budget">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">{t("weekly_budget")}</h2>
          {b?.configured ? <span>{t("used")} {inr(b.used)} / {inr(b.limit)} · {t("remaining")} {inr(b.remaining)}</span> : <span>{t("budget_not_set")}</span>}
        </div>
        <div className="mt-2 h-4 rounded bg-slate-200" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
          <div className={`h-4 rounded ${pct >= 100 ? "bg-red-600" : pct >= 80 ? "bg-amber-500" : "bg-emerald-600"}`} style={{ width: `${pct}%` }} />
        </div>
        <Link className="mt-3 inline-block rounded bg-emerald-700 px-4 py-2 text-white" to="/invoices">{t("upload_invoice")}</Link>
      </section>

      <section className="mt-4 rounded-xl bg-white p-5 shadow">
        <h2 className="text-lg font-semibold">{t("recent_invoices")}</h2>
        {invoices.isLoading && <p>{t("loading")}</p>}
        <ul className="mt-2 divide-y">
          {(invoices.data ?? []).slice(0, 6).map((i: any) => (
            <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <Link className="underline" to={`/invoices/${i.id}`}>{i.invoice_number || i.id.slice(0, 8)}</Link>
              <span>{i.supplier_name || "—"}</span><span>{inr(i.total_amount)}</span>
              <span className="rounded bg-slate-100 px-2 py-0.5 text-sm">{i.status}</span>
            </li>
          ))}
          {invoices.data?.length === 0 && <li className="py-2 text-slate-500">{t("no_invoices")}</li>}
        </ul>
      </section>
    </main>
  );
}
