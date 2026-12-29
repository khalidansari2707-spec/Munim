import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { inr, statusChip } from "./Dashboard";

const icon = (s: string) => s === "passed" ? "✅" : s === "failed" ? "⛔" : "⚠️";
const STATUSES = ["", "uploaded", "extracted", "pending_approval", "approved", "on_hold", "blocked", "rejected", "paid_mock"];

export function InvoiceList() {
  const { t } = useTranslation();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState("");
  const invoices = useQuery({ queryKey: ["invoices", q, status], queryFn: () => api.invoices({ q: q || undefined, status: status || undefined }) });
  async function onFile(file: File) {
    setBusy(t("uploading"));
    try { const inv = await api.uploadInvoice(file); qc.invalidateQueries({ queryKey: ["invoices"] }); nav(`/invoices/${inv.id}`); }
    catch (e: any) { alert(e.message); } finally { setBusy(""); }
  }
  return (
    <main className="mx-auto max-w-7xl p-4">
      <h1 className="text-2xl font-extrabold">🧾 {t("invoices")}</h1>
      <label className="mt-4 flex cursor-pointer flex-col items-center rounded-2xl border-2 border-dashed border-emerald-300 bg-emerald-50/60 p-8 text-center hover:bg-emerald-50"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) onFile(f); }}>
        <span className="text-4xl" aria-hidden>📤</span>
        <span className="mt-1 text-lg font-medium">{t("drop_invoice")}</span>
        <span className="text-sm text-slate-500">PDF · JPG · PNG · TXT — {t("max_mb")}</span>
        <input type="file" accept=".pdf,.jpg,.jpeg,.png,.txt,.json" className="mt-3" aria-label={t("upload_invoice")}
          onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); }} />
        {busy && <span className="mt-2 font-medium text-emerald-800">{busy}</span>}
      </label>
      <div className="mt-4 flex flex-wrap gap-2">
        <input className="min-w-52 flex-1 rounded-xl border bg-white px-3 py-2" placeholder={t("search_invoices")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("search_invoices")} />
        <div className="flex flex-wrap gap-1">
          {STATUSES.map((s) => (
            <button key={s || "all"} onClick={() => setStatus(s)}
              className={`rounded-full px-3 py-1.5 text-sm ${status === s ? "bg-emerald-700 text-white" : "bg-white border"}`}>
              {s || t("all")}
            </button>
          ))}
        </div>
      </div>
      <div className="mt-4 space-y-2">
        {invoices.data?.map((i: any) => (
          <Link key={i.id} to={`/invoices/${i.id}`} className="card flex flex-wrap items-center justify-between gap-2 !p-4 hover:ring-2 hover:ring-emerald-200">
            <strong>{i.invoice_number || "(no number)"}</strong><span className="text-slate-600">{i.supplier_name || "—"}</span>
            <span className="font-semibold">{inr(i.total_amount)}</span>
            <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${statusChip(i.status)}`}>{i.status}</span>
          </Link>
        ))}
        {invoices.data?.length === 0 && <p className="card text-slate-500">{t("no_invoices")}</p>}
      </div>
    </main>
  );
}

export function InvoiceDetail() {
  const { t } = useTranslation();
  const nav = useNavigate();
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const redirectTimer = useRef<number | null>(null);
  const inv = useQuery({ queryKey: ["invoice", id], queryFn: () => api.invoice(id) });
  const payments = useQuery({ queryKey: ["payments", id], queryFn: () => api.paymentsForInvoice(id) });
  const budget = useQuery({ queryKey: ["budget"], queryFn: api.budgetStatus });
  const [reason, setReason] = useState("");
  const [override, setOverride] = useState(false);
  const [confirmedCall, setConfirmedCall] = useState(false);
  const [payDest, setPayDest] = useState<"saved_verified" | "invoice_new">("saved_verified");
  const [chosenOrderId, setChosenOrderId] = useState("");
  const [msg, setMsg] = useState("");
  const [allPassedBanner, setAllPassedBanner] = useState<"autopay" | "approval" | null>(null);
  const [fields, setFields] = useState<any>(null);
  const [previewUrl, setPreviewUrl] = useState<string>("");
  const [previewKind, setPreviewKind] = useState<string>("");
  const [verifyResult, setVerifyResult] = useState<any>(null);

  useEffect(() => {
    return () => {
      if (redirectTimer.current !== null) window.clearTimeout(redirectTimer.current);
    };
  }, []);

  useEffect(() => {
    let url = "";
    api.invoiceFileBlob(id).then((blob) => {
      url = URL.createObjectURL(blob);
      setPreviewUrl(url);
      setPreviewKind(blob.type.includes("pdf") ? "pdf" : blob.type.startsWith("image") ? "image" : "text");
      if (previewKind === "text" || blob.type.startsWith("text")) blob.text().then((tx) => setPreviewKind("text:" + tx.slice(0, 4000)));
    }).catch(() => setPreviewKind("none"));
    return () => { if (url) URL.revokeObjectURL(url); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const invalidate = () => ["invoice", "invoices", "payments", "pending", "budget", "summary", "alerts", "txns"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const verifyM = useMutation({
    mutationFn: () => api.verifyInvoice(id),
    onSuccess: (r) => {
      setVerifyResult(r);
      setAllPassedBanner(null);
      setMsg(`${t("decision")}: ${r.decision} · ${t("risk")}: ${r.risk_level}`);
      invalidate();

      if (redirectTimer.current !== null) {
        window.clearTimeout(redirectTimer.current);
        redirectTimer.current = null;
      }

      const allChecksPassed =
        Array.isArray(r.checks) &&
        r.checks.length > 0 &&
        r.checks.every((c: any) => c.status === "passed");

      if (r.decision === "AUTO_APPROVED" && r.transaction?.sandbox_txn_id) {
        setAllPassedBanner("autopay");
        const qs = new URLSearchParams({ autopay: r.transaction.sandbox_txn_id });
        if (r.payment_id) qs.set("payment", r.payment_id);
        redirectTimer.current = window.setTimeout(() => {
          nav(`/payments?${qs.toString()}`, { state: { autopayTxn: r.transaction } });
        }, 1500);
      } else if (r.decision === "PENDING_OWNER_APPROVAL" && allChecksPassed && r.payment_id) {
        setAllPassedBanner("approval");
        redirectTimer.current = window.setTimeout(() => {
          nav(`/payments?highlight=${encodeURIComponent(r.payment_id)}`);
        }, 1200);
      }
      // If any check fails or warns (HOLD/BLOCKED/REVIEW), stay on this page — no redirect!
    },
  });

  const pay = payments.data?.find((p: any) => !["rejected"].includes(p.status)) ?? payments.data?.[0];

  async function decide(action: string) {
    setMsg("");
    if (!pay) { setMsg(t("no_payment_found")); return; }
    try {
      if (action === "simulate") {
        const r = await api.simulate(pay.id);
        setMsg(`${t("sandbox_paid")}: ${r.transaction.sandbox_txn_id} · ${inr(r.transaction.amount)}`);
      } else {
        const r = await api.decide(pay.id, {
          action, reason, override_budget: override,
          confirmed_supplier_call: confirmedCall,
          pay_destination: payDest,
          order_id: chosenOrderId || undefined,
        });
        setOverride(false);
        setConfirmedCall(false);
        setPayDest("saved_verified");
        setMsg(`${t("payment_status")}: ${r.status}${r.destination ? ` → ${r.destination.label}` : ""}`);
      }
      invalidate();
    } catch (e: any) { setMsg("⛔ " + e.message); }
  }

  if (inv.isLoading) return <p className="p-8">{t("loading")}</p>;
  if (!inv.data) return <p className="p-8 text-red-700">{t("error_generic")}</p>;
  const d = inv.data;
  const f = fields ?? { invoice_number: d.invoice_number ?? "", total_amount: d.total_amount ?? "", supplier_name: d.supplier_name ?? "", invoice_date: d.invoice_date ?? "", subtotal: d.subtotal ?? "", tax_total: d.tax_total ?? "" };
  const budgetCheck = d.checks?.find((c: any) => c.name === "budget");
  const poCheck = d.checks?.find((c: any) => c.details?.diffs);
  const worstSev = (d.checks ?? []).reduce((w: string, c: any) => (["critical", "high", "medium", "low"].indexOf(c.severity) < ["critical", "high", "medium", "low"].indexOf(w) ? c.severity : w), "low");
  const risk = verifyResult?.risk_level ?? (d.checks?.length ? (worstSev === "critical" ? "CRITICAL" : worstSev === "high" ? "HIGH" : worstSev === "medium" ? "MEDIUM" : "LOW") : "—");
  const decisionNow = verifyResult?.decision ?? d.status;
  const remaining = budget.data?.configured ? budget.data.remaining : budgetCheck?.details?.remaining;
  const afterPay = remaining != null ? remaining - d.total_amount : null;
  const setF = (k: string, v: any) => setFields({ ...f, [k]: v });

  return (
    <main className="mx-auto max-w-7xl p-4">
      <Link className="underline" to="/invoices">← {t("invoices")}</Link>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-extrabold">{d.invoice_number || t("invoice")}</h1>
        <span className={`rounded-full px-3 py-1 text-sm font-semibold ${statusChip(d.status)}`}>{d.status}</span>
        <span className={`rounded-full px-3 py-1 text-sm font-bold ${risk === "CRITICAL" ? "bg-red-600 text-white" : risk === "HIGH" ? "bg-amber-500" : risk === "MEDIUM" ? "bg-yellow-200" : "bg-emerald-100 text-emerald-900"}`}>{t("risk")}: {risk}</span>
        {pay && <span className="rounded-full bg-slate-800 px-3 py-1 text-sm text-white">{t("payment_status")}: {pay.status}</span>}
      </div>
      {allPassedBanner && (
        <div role="status" className="mt-3 rounded-xl border-2 border-emerald-500 bg-emerald-100 p-4 text-center shadow">
          <div className="text-lg font-extrabold text-emerald-950">✅ {t("all_checks_passed")}</div>
          <div className="mt-0.5 text-sm font-medium text-emerald-800">
            {allPassedBanner === "autopay" ? t("redirecting_autopay") : t("redirecting_approval")}
          </div>
        </div>
      )}
      {msg && <p role="status" className="mt-3 rounded-xl bg-emerald-50 p-3 font-medium">{msg}</p>}
      {verifyResult && <p className="mt-2 rounded-xl bg-blue-50 p-3">🎯 {t("decision")}: <strong>{verifyResult.decision}</strong> · {t("risk")}: <strong>{verifyResult.risk_level}</strong></p>}

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <section className="card">
          <h2 className="font-bold">📄 {t("document_preview")}</h2>
          {previewKind === "pdf" && previewUrl ? <iframe title="invoice document" src={previewUrl} className="mt-2 h-80 w-full rounded-lg border" /> :
           previewKind === "image" && previewUrl ? <img src={previewUrl} alt={t("document_preview")} className="mt-2 max-h-80 w-full rounded-lg border object-contain" /> :
           previewKind.startsWith("text:") ? <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-xs">{previewKind.slice(5)}</pre> :
           <p className="mt-2 text-sm text-slate-500">{t("file_unavailable")}</p>}
          <p className="mt-2 text-xs text-slate-400">SHA256 {d.file_sha256?.slice(0, 16)}… · {t("confidence")} {Math.round((d.extraction_confidence ?? 0) * 100)}%</p>
          <h3 className="mt-4 font-semibold">{t("items")}</h3>
          <ul className="text-sm">{d.items?.map((i: any, ix: number) => <li key={ix}>{i.description} × {i.quantity} @ {inr(i.unit_price)} = <strong>{inr(i.line_total)}</strong></li>)}</ul>
        </section>

        <section className="card">
          <h2 className="font-bold">✏️ {t("extracted_fields")}</h2>
          {([["invoice_number", t("invoice_number")], ["supplier_name", t("supplier")], ["invoice_date", t("date")]] as const).map(([k, label]) => (
            <label key={k} className="mt-2 block text-sm">{label}
              <input className="inp" value={f[k] ?? ""} onChange={(e) => setF(k, e.target.value)} />
            </label>
          ))}
          {([["subtotal", t("subtotal")], ["tax_total", t("tax")], ["total_amount", t("total")]] as const).map(([k, label]) => (
            <label key={k} className="mt-2 block text-sm">{label}
              <input className="inp" type="number" value={f[k] ?? ""} onChange={(e) => setF(k, e.target.value)} />
            </label>
          ))}
          <button className="btn-primary mt-3" onClick={async () => { await api.updateInvoiceFields(id, { invoice_number: f.invoice_number, supplier_name: f.supplier_name, invoice_date: f.invoice_date || null, subtotal: Number(f.subtotal), tax_total: Number(f.tax_total), total_amount: Number(f.total_amount) }); setMsg(t("saved")); invalidate(); }}>
            {t("save_corrections")}
          </button>
          <dl className="mt-4 space-y-1 text-sm">
            <div className="flex justify-between"><dt className="text-slate-500">Order match</dt><dd className="font-medium">{d.checks?.find((c: any) => c.name === "po_match")?.status === "passed" ? "✓ Matched" : "Pending / Review"}</dd></div>
            <div className="flex justify-between"><dt className="text-slate-500">{t("total")}</dt><dd className="font-bold">{inr(d.total_amount)}</dd></div>
            <div className="flex justify-between"><dt className="text-slate-500">{t("bank_on_invoice")}</dt><dd>{d.has_bank_on_invoice ? "✓ " + (d.bank_details_on_invoice?.ifsc ?? d.bank_details_on_invoice?.upi_id ?? "") : "—"}</dd></div>
          </dl>
        </section>

        <section className="card">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-bold">🛡️ {t("verification")}</h2>
            <button className="btn-primary" onClick={() => verifyM.mutate()} disabled={verifyM.isPending}>{t("run_verification")}</button>
          </div>
          {d.checks?.length === 0 && <p className="mt-2 text-slate-500">{t("not_verified_yet")}</p>}
          <ul className="mt-3 space-y-2">
            {d.checks?.map((c: any, i: number) => (
              <li key={i} className={`rounded-xl border-l-4 p-3 ${c.status === "passed" ? "border-emerald-500 bg-emerald-50/50" : c.status === "failed" ? "border-red-500 bg-red-50/60" : "border-amber-400 bg-amber-50/60"}`}>
                <strong>{icon(c.status)} {c.name}</strong> <span className="text-xs text-slate-500">({c.severity})</span>
                <p className="text-sm">{c.message}</p>
              </li>
            ))}
          </ul>
        </section>
      </div>

      {poCheck?.details?.diffs?.length > 0 && (
        <section className="card mt-4 overflow-x-auto">
          <h2 className="font-bold">
            🔍 Expected vs Invoice Values
            {poCheck.details.po_number && <span className="ml-2 rounded bg-slate-100 px-2 py-0.5 text-xs font-mono text-slate-800">PO: {poCheck.details.po_number}</span>}
          </h2>
          {poCheck.details.compared_orders?.length > 1 && (
            <p className="mt-1 text-xs text-slate-600">
              Compared open POs: <strong>{poCheck.details.compared_orders.map((o: any) => `${o.po_number} (${o.diffs.length} diff)`).join(" · ")}</strong>
            </p>
          )}
          <table className="mt-2 w-full text-left text-sm">
            <thead><tr className="border-b text-slate-500"><th className="py-1">{t("item")}</th><th>{t("issue")}</th><th>Expected (Order)</th><th>Invoice</th></tr></thead>
            <tbody>
              {poCheck.details.diffs.map((x: any, i: number) => (
                <tr key={i} className="border-b">
                  <td className="py-1.5 font-medium">{x.item}</td><td className="text-red-700">{x.issue}</td>
                  <td>{x.po_unit_price != null ? inr(x.po_unit_price) : x.po_qty != null ? x.po_qty : x.po != null ? inr(x.po) : "—"}</td>
                  <td>{x.invoice_unit_price != null ? inr(x.invoice_unit_price) : x.invoice_qty != null ? x.invoice_qty : x.invoice != null ? inr(x.invoice) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-1 text-sm text-slate-500">Expected order total {inr(poCheck.details.po_total)} · Invoice {inr(poCheck.details.invoice_total)}</p>
        </section>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section className="card" aria-label="trial twin">
          <h2 className="font-bold">🧪 {t("trial_twin")}</h2>
          {budget.data?.configured ? (
            <ul className="mt-2 space-y-1.5 text-sm">
              <li>💸 <strong>{t("pay_now")}:</strong> {inr(d.total_amount)} → {t("remaining")} <strong>{afterPay != null && afterPay >= 0 ? inr(afterPay) : <span className="text-red-700">{inr(afterPay)} ⚠ exceeds</span>}</strong></li>
              <li>🗓️ <strong>{t("pay_next_week")}:</strong> {t("next_week_note")}</li>
              <li>⏸️ <strong>{t("hold")}:</strong> {t("hold_note")}</li>
            </ul>
          ) : <p className="mt-2 text-sm text-slate-500">{t("budget_not_set")}</p>}
          <p className="mt-2 text-xs text-slate-400">{t("current_decision")}: {decisionNow}</p>
        </section>

        <section className="card" aria-label="owner decision">
          <h2 className="font-bold">👑 {t("owner_decision")}</h2>
          <p className="text-sm text-slate-500">{t("owner_decision_hint")}</p>
          <textarea className="inp" rows={2} placeholder={t("reason")} value={reason} onChange={(e) => setReason(e.target.value)} aria-label={t("reason")} />
          <label className="mt-2 flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={override}
              disabled={!budget.data?.allow_override}
              onChange={(e) => setOverride(e.target.checked)}
            />
            {t("override_budget")}
          </label>
          {d.checks?.find((c: any) => c.details?.matching_orders?.length > 1) && (
            <div className="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-sm">
              <div className="font-semibold text-amber-900">Multiple open orders match — choose which order to close:</div>
              <div className="mt-1 space-y-1">
                {d.checks.find((c: any) => c.details?.matching_orders?.length > 1).details.matching_orders.map((mo: any) => (
                  <label key={mo.id} className="flex items-center gap-2 text-xs">
                    <input type="radio" name="orderPick" checked={chosenOrderId === mo.id} onChange={() => setChosenOrderId(mo.id)} />
                    <span>{mo.issue_date || "Open order"} · <strong>{inr(mo.expected_total)}</strong> ({mo.items?.map((i: any) => `${i.description} ×${i.quantity}`).join(", ")})</span>
                  </label>
                ))}
              </div>
            </div>
          )}
          {d.checks?.some((c: any) => (c.name === "bank" || c.name === "upi") && c.status === "failed") && (
            <div className="mt-2 space-y-2 rounded-lg border border-red-300 bg-red-50 p-2.5 text-sm text-red-900">
              <label className="flex items-start gap-2">
                <input type="checkbox" className="mt-1" checked={confirmedCall} onChange={(e) => setConfirmedCall(e.target.checked)} />
                <span>I called the supplier on their saved phone number and confirmed these new/unverified bank or UPI details.</span>
              </label>
              <div className="flex flex-wrap gap-4 pl-6 text-xs font-medium">
                <label className="flex items-center gap-1">
                  <input type="radio" name="destPick" checked={payDest === "saved_verified"} onChange={() => setPayDest("saved_verified")} />
                  Pay SAVED verified account/UPI (default)
                </label>
                <label className="flex items-center gap-1">
                  <input type="radio" name="destPick" checked={payDest === "invoice_new"} onChange={() => setPayDest("invoice_new")} />
                  Pay NEW invoice account/UPI
                </label>
              </div>
            </div>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <button className="btn-primary" onClick={() => decide("approve")}>✅ {t("approve")}</button>
            <button className="rounded-xl bg-red-600 px-4 py-2 font-medium text-white" onClick={() => decide("reject")}>⛔ {t("reject")}</button>
            <button className="rounded-xl bg-amber-500 px-4 py-2 font-medium" onClick={() => decide("hold")}>⏸️ {t("hold")}</button>
            <button className="rounded-xl bg-slate-900 px-4 py-2 font-medium text-white" onClick={() => decide("simulate")}>🧪 {t("simulate_pay")}</button>
          </div>
          <p className="mt-2 text-xs font-semibold text-amber-700">⚠ {t("sandbox_banner")}</p>
        </section>
      </div>
    </main>
  );
}
