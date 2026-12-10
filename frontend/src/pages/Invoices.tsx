import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { inr } from "./Dashboard";

const chip = (s: string) => s === "paid_mock" ? "bg-emerald-100 text-emerald-900" : s === "blocked" ? "bg-red-100 text-red-900" : s === "on_hold" ? "bg-amber-100 text-amber-900" : "bg-slate-100";
const icon = (s: string) => s === "passed" ? "✅" : s === "failed" ? "⛔" : "⚠️";

export function InvoiceList() {
  const { t } = useTranslation();
  const nav = useNavigate();
  const qc = useQueryClient();
  const invoices = useQuery({ queryKey: ["invoices"], queryFn: api.invoices });
  const [busy, setBusy] = useState("");
  async function onFile(file: File) {
    setBusy(t("uploading"));
    try { const inv = await api.uploadInvoice(file); qc.invalidateQueries({ queryKey: ["invoices"] }); nav(`/invoices/${inv.id}`); }
    catch (e: any) { alert(e.message); } finally { setBusy(""); }
  }
  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">{t("invoices")}</h1>
      <label className="mt-4 flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed bg-white p-8 text-center"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) onFile(f); }}>
        <span className="text-lg">{t("drop_invoice")}</span>
        <span className="text-sm text-slate-500">PDF · JPG · PNG · TXT — {t("max_mb")}</span>
        <input type="file" accept=".pdf,.jpg,.jpeg,.png,.txt,.json" className="mt-3" aria-label={t("upload_invoice")}
          onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); }} />
        {busy && <span>{busy}</span>}
      </label>
      <div className="mt-4 space-y-2">
        {invoices.data?.map((i: any) => (
          <Link key={i.id} to={`/invoices/${i.id}`} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white p-4 shadow">
            <strong>{i.invoice_number || "(no number)"}</strong><span>{i.supplier_name || "—"}</span>
            <span>{inr(i.total_amount)}</span><span className={`rounded px-2 py-0.5 text-sm ${chip(i.status)}`}>{i.status}</span>
          </Link>
        ))}
        {invoices.data?.length === 0 && <p className="text-slate-500">{t("no_invoices")}</p>}
      </div>
    </main>
  );
}

export function InvoiceDetail() {
  const { t } = useTranslation();
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const inv = useQuery({ queryKey: ["invoice", id], queryFn: () => api.invoice(id) });
  const [reason, setReason] = useState("");
  const [override, setOverride] = useState(false);
  const [msg, setMsg] = useState("");
  const [fields, setFields] = useState<any>(null);

  const invalidate = () => { qc.invalidateQueries({ queryKey: ["invoice", id] }); qc.invalidateQueries({ queryKey: ["invoices"] }); qc.invalidateQueries({ queryKey: ["pending"] }); qc.invalidateQueries({ queryKey: ["budget"] }); };
  const verifyM = useMutation({ mutationFn: () => api.verifyInvoice(id), onSuccess: (r) => { setMsg(`${t("decision")}: ${r.decision} · ${t("risk")}: ${r.risk_level}`); invalidate(); } });
  // decision/simulate go through the payment id (resolved from the pending queue)
  const pending = useQuery({ queryKey: ["pending"], queryFn: api.pendingPayments });

  async function decide(action: string) {
    setMsg("");
    const p = (pending.data ?? []).find((x: any) => x.invoice_id === id) ?? (inv.data ? undefined : undefined);
    let pid = p?.id;
    if (!pid) {
      // payment may already be approved; look it up by trying pending then verify flow payment id from invoice checks is unavailable
      const all = await api.pendingPayments().catch(() => []);
      pid = all.find((x: any) => x.invoice_id === id)?.id;
    }
    if (!pid) { setMsg(t("no_payment_found")); return; }
    try {
      if (action === "simulate") {
        const r = await api.simulate(pid);
        setMsg(`${t("sandbox_paid")}: ${r.transaction.sandbox_txn_id} · ₹${r.transaction.amount}`);
      } else {
        const r = await api.decide(pid, { action, reason, override_budget: override });
        setMsg(`${t("payment_status")}: ${r.status}`);
      }
      invalidate();
    } catch (e: any) { setMsg(e.message); }
  }

  if (inv.isLoading) return <p className="p-8">{t("loading")}</p>;
  if (!inv.data) return <p className="p-8 text-red-700">{t("error_generic")}</p>;
  const d = inv.data;
  const f = fields ?? { invoice_number: d.invoice_number ?? "", total_amount: d.total_amount ?? "", supplier_name: d.supplier_name ?? "" };
  const budgetCheck = d.checks?.find((c: any) => c.name === "budget");

  return (
    <main className="mx-auto max-w-6xl p-4">
      <Link className="underline" to="/invoices">← {t("invoices")}</Link>
      <h1 className="mt-2 text-2xl font-bold">{d.invoice_number || t("invoice")} <span className={`ml-2 rounded px-2 py-0.5 text-base ${chip(d.status)}`}>{d.status}</span></h1>
      {msg && <p role="status" className="mt-3 rounded bg-emerald-50 p-3">{msg}</p>}

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section className="rounded-xl bg-white p-5 shadow">
          <h2 className="font-semibold">{t("extracted_fields")}</h2>
          <p className="text-sm text-slate-500">{t("confidence")}: {Math.round((d.extraction_confidence ?? 0) * 100)}%</p>
          {["invoice_number", "supplier_name", "total_amount"].map((k) => (
            <label key={k} className="mt-2 block">{k.replace("_", " ")}
              <input className="mt-1 w-full rounded border px-2 py-1" value={f[k] ?? ""}
                onChange={(e) => setFields({ ...f, [k]: e.target.value })} />
            </label>
          ))}
          <button className="mt-3 rounded bg-slate-800 px-4 py-2 text-white"
            onClick={async () => { await api.updateInvoiceFields(id, { invoice_number: f.invoice_number, supplier_name: f.supplier_name, total_amount: Number(f.total_amount) }); setMsg(t("saved")); invalidate(); }}>
            {t("save_corrections")}
          </button>
          <div className="mt-4">
            <p>{t("supplier")}: {d.supplier_name || "—"}</p>
            <p>{t("po")}: {d.po_number || "—"}</p>
            <p>{t("date")}: {d.invoice_date || "—"}</p>
            <p>{t("total")}: {inr(d.total_amount)}</p>
            <p className="text-sm text-slate-500">SHA256: {d.file_sha256?.slice(0, 16)}…</p>
          </div>
          <h3 className="mt-4 font-semibold">{t("items")}</h3>
          <ul className="text-sm">{d.items?.map((i: any, ix: number) => <li key={ix}>{i.description} × {i.quantity} — {inr(i.line_total)}</li>)}</ul>
        </section>

        <section className="rounded-xl bg-white p-5 shadow">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">{t("verification")}</h2>
            <button className="rounded bg-emerald-700 px-4 py-2 text-white" onClick={() => verifyM.mutate()} disabled={verifyM.isPending}>{t("run_verification")}</button>
          </div>
          {d.checks?.length === 0 && <p className="mt-2 text-slate-500">{t("not_verified_yet")}</p>}
          <ul className="mt-3 space-y-2">
            {d.checks?.map((c: any, i: number) => (
              <li key={i} className="rounded border p-3">
                <strong>{icon(c.status)} {c.name}</strong> <span className="text-sm text-slate-500">({c.severity})</span>
                <p className="text-sm">{c.message}</p>
                {c.details?.diffs && <pre className="mt-1 overflow-auto rounded bg-slate-50 p-2 text-xs">{JSON.stringify(c.details.diffs, null, 1)}</pre>}
              </li>
            ))}
          </ul>
          {budgetCheck && <p className="mt-3 rounded bg-amber-50 p-3 text-sm">{t("after_payment")}: {inr((budgetCheck.details?.remaining ?? 0) - d.total_amount)} {t("remaining")}</p>}
        </section>
      </div>

      <section className="mt-4 rounded-xl bg-white p-5 shadow" aria-label="owner decision">
        <h2 className="font-semibold">{t("owner_decision")}</h2>
        <p className="text-sm text-slate-500">{t("owner_decision_hint")}</p>
        <textarea className="mt-2 w-full rounded border p-2" rows={2} placeholder={t("reason")} value={reason} onChange={(e) => setReason(e.target.value)} aria-label={t("reason")} />
        <label className="mt-1 flex items-center gap-2 text-sm"><input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} /> {t("override_budget")}</label>
        <div className="mt-3 flex flex-wrap gap-2">
          <button className="rounded bg-emerald-700 px-5 py-2 text-white" onClick={() => decide("approve")}>{t("approve")}</button>
          <button className="rounded bg-red-700 px-5 py-2 text-white" onClick={() => decide("reject")}>{t("reject")}</button>
          <button className="rounded bg-amber-500 px-5 py-2" onClick={() => decide("hold")}>{t("hold")}</button>
          <button className="rounded bg-slate-800 px-5 py-2 text-white" onClick={() => decide("simulate")}>{t("simulate_pay")}</button>
        </div>
        <p className="mt-2 text-xs text-amber-700">{t("sandbox_banner")}</p>
      </section>
    </main>
  );
}
