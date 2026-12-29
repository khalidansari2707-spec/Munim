import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api, apiBase, tokenStore } from "../api/client";
import AutoPayReceiptModal, { type ReceiptTxn, formatIstTime } from "../components/AutoPayReceiptModal";
import { inr, statusChip } from "./Dashboard";

export function PaymentsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const pending = useQuery({ queryKey: ["pending"], queryFn: api.pendingPayments });
  const approved = useQuery({ queryKey: ["approvedPayments"], queryFn: () => api.payments({ status: "approved" }) });
  const txns = useQuery({ queryKey: ["txns"], queryFn: api.transactions });
  const [msg, setMsg] = useState("");
  const [checkout, setCheckout] = useState<any>(null);
  const [paying, setPaying] = useState(false);
  const [receipt, setReceipt] = useState<any>(null);
  const [receiptModalTxn, setReceiptModalTxn] = useState<ReceiptTxn | null>(null);
  const paidIds = new Set((txns.data ?? []).map((x: any) => x.payment_id));
  const highlightId = searchParams.get("highlight") || "";
  const autopayTxnId = searchParams.get("autopay") || "";
  const autopayPaymentId = searchParams.get("payment") || "";
  const highlightRef = useRef<HTMLDivElement | null>(null);
  const openedAutopayRef = useRef<string>("");

  // Auto-open strictly read-only Auto-Pay Receipt modal when redirected from Invoice verify
  useEffect(() => {
    const key = autopayTxnId || autopayPaymentId;
    if (!key || openedAutopayRef.current === key) return;
    const stateTxn = (location.state as any)?.autopayTxn as ReceiptTxn | undefined;
    if (stateTxn && (!autopayTxnId || stateTxn.sandbox_txn_id === autopayTxnId)) {
      openedAutopayRef.current = key;
      setReceiptModalTxn(stateTxn);
      return;
    }
    const found = (txns.data ?? []).find(
      (x: any) =>
        (autopayTxnId && x.sandbox_txn_id === autopayTxnId) ||
        (autopayPaymentId && x.payment_id === autopayPaymentId)
    );
    if (found) {
      openedAutopayRef.current = key;
      setReceiptModalTxn(found);
    }
  }, [autopayTxnId, autopayPaymentId, location.state, txns.data]);

  // Scroll highlighted payment row into view
  useEffect(() => {
    if (highlightId && highlightRef.current) {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [highlightId, pending.data, approved.data]);

  const closeReceiptModal = () => {
    setReceiptModalTxn(null);
    if (autopayTxnId || autopayPaymentId) {
      const next = new URLSearchParams(searchParams);
      next.delete("autopay");
      next.delete("payment");
      setSearchParams(next, { replace: true });
    }
  };

  const act = async (pid: string, action: string) => {
    setMsg("");
    try {
      const r = await api.decide(pid, { action });
      setMsg(`${t("payment_status")}: ${r.status}`);
    } catch (e: any) { setMsg("⛔ " + e.message); }
    qc.invalidateQueries();
  };

  const confirmMockUpi = async () => {
    if (!checkout || paying) return;
    setPaying(true);
    setMsg("");
    try {
      const r = await api.simulate(checkout.id);
      setReceipt({
        invoice_number: checkout.invoice_number,
        sandbox_txn_id: r.transaction.sandbox_txn_id,
        amount: r.transaction.amount,
        idempotent_replay: Boolean(r.idempotent_replay),
      });
      setMsg(
        r.idempotent_replay
          ? `ℹ Already paid in sandbox (idempotent replay): ${r.transaction.sandbox_txn_id}`
          : `✅ ${t("sandbox_paid")}: ${r.transaction.sandbox_txn_id} · ${inr(r.transaction.amount)}`
      );
      qc.invalidateQueries();
    } catch (e: any) {
      setMsg("⛔ " + e.message);
      setCheckout(null);
    } finally {
      setPaying(false);
    }
  };

  const Row = ({ p, buttons }: any) => {
    const isHighlighted = Boolean(highlightId && p.id === highlightId);
    return (
      <div
        ref={isHighlighted ? highlightRef : undefined}
        data-testid={isHighlighted ? "highlighted-payment" : undefined}
        className={`card flex flex-wrap items-center justify-between gap-2 !p-4 transition ${
          isHighlighted ? "ring-4 ring-emerald-400 bg-emerald-50/70" : ""
        }`}
      >
        <span className="flex flex-wrap items-center gap-1.5">
          {isHighlighted && (
            <span className="rounded-full bg-emerald-700 px-2 py-0.5 text-[11px] font-bold text-white">
              ✅ {t("ready_for_approval")}
            </span>
          )}
          <Link className="font-semibold underline" to={`/invoices/${p.invoice_id}`}>{p.invoice_number || p.invoice_id.slice(0, 8)}</Link>
          <span>· <strong>{inr(p.amount)}</strong></span>
          <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${statusChip(p.status)}`}>{p.status}</span>
          {p.invoice_status && (p.invoice_status === "blocked" || p.invoice_status === "on_hold") && (
            <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">{p.invoice_status}</span>
          )}
        </span>
        <span className="flex flex-wrap gap-2">{buttons(p)}</span>
      </div>
    );
  };
  return (
    <main className="mx-auto max-w-7xl p-3 sm:p-4">
      <div className="rounded-2xl bg-gradient-to-r from-amber-400 to-amber-500 p-3 font-bold text-slate-900 shadow" role="note">⚠ {t("sandbox_banner")} — {t("sandbox_note")}</div>
      <h1 className="mt-3 text-xl sm:text-2xl font-extrabold">💳 {t("payment_center")}</h1>
      {msg && <p role="status" className="mt-2 rounded-xl bg-emerald-50 p-3 font-medium">{msg}</p>}
      <h2 className="mt-4 font-bold">⏳ {t("waiting_approval")} ({pending.data?.length ?? 0})</h2>
      <div className="mt-2 space-y-2">
        {pending.data?.map((p: any) => (
          <Row key={p.id} p={p} buttons={(p: any) => {
            const blocked = p.invoice_status === "blocked";
            return (<>
              <button
                className="btn-primary !py-1.5 disabled:opacity-40"
                disabled={blocked}
                title={blocked ? "Cannot approve a BLOCKED invoice (duplicate / blocked supplier / receipt-only)" : "Approve payment"}
                onClick={() => act(p.id, "approve")}
              >✅ {t("approve")}</button>
              <button className="rounded-xl bg-amber-500 px-3 py-1.5 font-medium" onClick={() => act(p.id, "hold")}>⏸️ {t("hold")}</button>
              <button className="rounded-xl bg-red-600 px-3 py-1.5 font-medium text-white" onClick={() => act(p.id, "reject")}>⛔ {t("reject")}</button>
            </>);
          }} />
        ))}
        {pending.data?.length === 0 && <p className="card text-slate-500">{t("no_pending")}</p>}
      </div>
      <h2 className="mt-6 font-bold">✅ {t("approved_run_sandbox")} ({approved.data?.length ?? 0})</h2>
      <div className="mt-2 space-y-2">
        {approved.data?.map((p: any) => (
          <Row key={p.id} p={p} buttons={(p: any) => {
            const alreadyPaid = paidIds.has(p.id) || p.status === "simulated_success";
            return (
              <button
                className="rounded-xl bg-slate-900 px-4 py-1.5 font-medium text-white disabled:opacity-40"
                disabled={alreadyPaid}
                onClick={() => { setReceipt(null); setCheckout(p); }}
              >{alreadyPaid ? "✓ Paid (TEST MODE)" : `🧪 ${t("simulate_pay")}`}</button>
            );
          }} />
        ))}
        {approved.data?.length === 0 && <p className="card text-slate-500">{t("no_approved")}</p>}
      </div>
      <h2 className="mt-6 text-xl font-bold">🧾 {t("sandbox_history")}</h2>
      <ul className="mt-2 space-y-2">
        {txns.data?.map((x: any) => (
          <li key={x.id} className="card flex flex-wrap items-center justify-between gap-2 !p-3 text-sm">
            <span className="flex flex-wrap items-center gap-1.5">
              <span>✅</span>
              <strong className="font-mono text-xs sm:text-sm break-all">{x.sandbox_txn_id}</strong>
              <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${x.auto_paid ? "bg-emerald-700 text-white" : "bg-slate-200 text-slate-800"}`}>
                {x.auto_paid ? t("auto_paid_badge") : t("manual_paid_badge")}
              </span>
              {x.invoice_number && <span className="text-slate-600">· {x.invoice_number}</span>}
              {x.supplier_name && <span className="text-slate-500">({x.supplier_name})</span>}
              <span>· <strong>{inr(x.amount)}</strong></span>
              <span className="text-xs text-slate-500">· {formatIstTime(x.simulated_at)}</span>
            </span>
            <button
              type="button"
              className="rounded-lg border border-emerald-700 px-3 py-1 text-xs font-semibold text-emerald-800 hover:bg-emerald-50"
              onClick={() => setReceiptModalTxn(x)}
            >
              🧾 {t("view_receipt")}
            </button>
          </li>
        ))}
        {txns.data?.length === 0 && <li className="text-slate-500">{t("no_txns")}</li>}
      </ul>

      {/* Strictly read-only Auto-Pay / Sandbox Receipt Modal (replayable, NEVER calls simulate) */}
      {receiptModalTxn && (
        <AutoPayReceiptModal txn={receiptModalTxn} onClose={closeReceiptModal} />
      )}

      {/* Mock UPI Checkout Popup — strictly TEST MODE, NO PIN / card / bank login fields */}
      {checkout && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Mock UPI Test Mode Checkout"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <div className="rounded-xl border-2 border-amber-500 bg-amber-100 px-3 py-2 text-center text-sm font-extrabold tracking-wide text-amber-950">
              ⚠ TEST MODE — NO REAL MONEY
            </div>
            <h3 className="mt-4 text-xl font-extrabold text-slate-900">Mock UPI Sandbox Checkout</h3>
            <p className="mt-1 text-xs text-slate-500">
              Simulated payment ledger only. No UPI PIN, card number, CVV, or bank login is ever collected.
            </p>
            {!receipt ? (
              <>
                <div className="mt-4 space-y-2 rounded-xl bg-slate-50 p-4 text-sm">
                  <div className="flex justify-between"><span className="text-slate-500">Invoice</span><strong>{checkout.invoice_number || checkout.invoice_id.slice(0, 8)}</strong></div>
                  <div className="flex justify-between"><span className="text-slate-500">Amount</span><strong className="text-lg text-emerald-700">{inr(checkout.amount)}</strong></div>
                  <div className="flex justify-between"><span className="text-slate-500">Mode</span><strong className="text-amber-700">UPI Sandbox (Simulated)</strong></div>
                  {checkout.destination && (
                    <div className={`mt-2 rounded-lg border p-2.5 text-xs ${checkout.destination.source === "invoice_new" ? "border-red-300 bg-red-50 text-red-900" : "border-emerald-300 bg-emerald-50 text-emerald-900"}`}>
                      <div className="font-bold">Paying to: {checkout.destination.label}</div>
                      <div className="mt-0.5 font-mono">
                        Acct: {checkout.destination.account_number_masked || "—"} · IFSC: {checkout.destination.ifsc || "—"} · UPI: {checkout.destination.upi_id || "—"}
                      </div>
                    </div>
                  )}
                  <div className="flex justify-between"><span className="text-slate-500">Gateway Ref</span><span className="font-mono text-xs">TEST-UPI-SANDBOX</span></div>
                </div>
                <div className="mt-5 flex gap-2">
                  <button
                    className="flex-1 rounded-xl border px-4 py-2.5 font-semibold text-slate-700 hover:bg-slate-50"
                    disabled={paying}
                    onClick={() => setCheckout(null)}
                  >Cancel</button>
                  <button
                    className="flex-1 rounded-xl bg-emerald-700 px-4 py-2.5 font-bold text-white hover:bg-emerald-800 disabled:opacity-50"
                    disabled={paying}
                    onClick={confirmMockUpi}
                  >{paying ? "Processing..." : "Confirm Test Payment"}</button>
                </div>
              </>
            ) : (
              <>
                <div className="mt-4 rounded-xl border border-emerald-300 bg-emerald-50 p-4 text-center">
                  <div className="text-2xl">✅</div>
                  <div className="mt-1 font-bold text-emerald-900">
                    {receipt.idempotent_replay ? "Already Paid (Idempotent Replay)" : "TEST Payment Simulated"}
                  </div>
                  <div className="mt-1 font-mono text-sm font-semibold">{receipt.sandbox_txn_id}</div>
                  <div className="mt-1 text-lg font-extrabold text-emerald-800">{inr(receipt.amount)}</div>
                  <div className="mt-1 text-xs text-emerald-700">HMAC-signed sandbox ledger entry · Zero real money moved</div>
                </div>
                <button
                  className="mt-4 w-full rounded-xl bg-slate-900 px-4 py-2.5 font-semibold text-white"
                  onClick={() => { setReceipt(null); setCheckout(null); }}
                >Close</button>
              </>
            )}
          </div>
        </div>
      )}
    </main>
  );
}

const LANGS = [
  { code: "en", label: "English", voice: "en-IN", hello: "Hello! Ask me about budget, pending approvals or supplier dues." },
  { code: "hi", label: "हिन्दी", voice: "hi-IN", hello: "नमस्ते! मुझसे बजेट, लंबित मंजूरियाँ या आपूर्तिकर्ता देणी के बारे में पूछें।" },
  { code: "mr", label: "मराठी", voice: "mr-IN", hello: "नमस्कार! मला बजेट, प्रलंबित मंजुऱ्या किंवा पुरवठादार देणींबद्दल विचारा." },
];

export function AssistantPage() {
  const { t } = useTranslation();
  const [lang, setLang] = useState(LANGS[1]);
  const [msgs, setMsgs] = useState<{ role: string; text: string; actions?: any[] }[]>([{ role: "one", text: LANGS[1].hello }]);
  const [text, setText] = useState("");
  const [interim, setInterim] = useState("");
  const [listening, setListening] = useState(false);
  const [speak, setSpeak] = useState(true);
  const [voiceSupported] = useState(() => typeof window !== "undefined" && !!((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition));
  const recRef = useRef<any>(null);

  function speakText(textToSpeak: string, forLang = lang) {
    if (!speak || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(textToSpeak);
    u.lang = forLang.voice;
    const v = window.speechSynthesis.getVoices().find((x) => x.lang.toLowerCase().startsWith(forLang.code));
    if (v) u.voice = v;
    u.rate = 0.98;
    window.speechSynthesis.speak(u);
  }

  async function send(message: string, useLang = lang) {
    if (!message.trim()) return;
    setMsgs((m) => [...m, { role: "user", text: message }]);
    setText(""); setInterim("");
    try {
      const r = await api.assistant(message, useLang.code);
      setMsgs((m) => [...m, { role: "one", text: r.reply, actions: r.actions }]);
      speakText(r.reply, useLang);
    } catch (e: any) { setMsgs((m) => [...m, { role: "one", text: e.message }]); }
  }

  function toggleMic() {
    if (listening) { recRef.current?.stop(); setListening(false); return; }
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) { setMsgs((m) => [...m, { role: "one", text: t("voice_unsupported") }]); return; }
    const rec = new SR();
    rec.lang = lang.voice;
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = (e: any) => {
      let interimText = "", finalText = "";
      for (const r of e.results) { if (r.isFinal) finalText += r[0].transcript; else interimText += r[0].transcript; }
      setInterim(interimText);
      if (finalText) { setListening(false); send(finalText); }
    };
    rec.onend = () => { setListening(false); setInterim(""); };
    rec.onerror = (e: any) => {
      setListening(false);
      const hints: Record<string, string> = { "not-allowed": t("voice_denied"), "no-speech": t("voice_no_speech"), network: t("voice_network") };
      setMsgs((m) => [...m, { role: "one", text: hints[e.error] || `${t("voice_error")} (${e.error})` }]);
    };
    recRef.current = rec;
    try { rec.start(); setListening(true); } catch { setListening(false); }
  }

  function pickLang(l: any) {
    setLang(l);
    setMsgs((m) => [...m, { role: "one", text: l.hello }]);
    speakText(l.hello, l);
  }

  const suggestions = lang.code === "hi"
    ? ["is week kitna kharch hua?", "pending approvals dikhao", "supplier dues batao", "INV-1001 kyun hold hai? explain karo"]
    : lang.code === "mr"
    ? ["या आठवड्यात किती खर्च झाला?", "प्रलंबित मंजुऱ्या दाखवा", "पुरवठादार देणी सांग", "INV-1001 बद्दल सांगा"]
    : ["How much did I spend this week?", "Show pending approvals", "Supplier dues", "Explain invoice INV-1001"];

  return (
    <main className="mx-auto max-w-4xl p-4">
      <h1 className="text-2xl font-extrabold">🤖 ONE — {t("assistant")}</h1>
      <p className="text-sm text-slate-500">{t("assistant_hint")}</p>

      <div className="mt-3 flex flex-wrap items-center gap-2" role="tablist" aria-label={t("language")}>
        {LANGS.map((l) => (
          <button key={l.code} role="tab" aria-selected={lang.code === l.code} onClick={() => pickLang(l)}
            className={`rounded-full px-4 py-2 font-semibold ${lang.code === l.code ? "bg-emerald-700 text-white shadow" : "bg-white border"}`}>
            {l.label} {lang.code === l.code && "●"}
          </button>
        ))}
        <label className="ml-auto flex items-center gap-2 rounded-full bg-white border px-3 py-2 text-sm">
          <input type="checkbox" checked={speak} onChange={(e) => setSpeak(e.target.checked)} /> 🔊 {t("voice_reply")}
        </label>
      </div>
      {!voiceSupported && <p className="mt-2 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">⚠ {t("voice_unsupported")}</p>}
      {voiceSupported && <p className="mt-1 text-xs text-slate-400">🎤 {voiceSupported ? `${t("voice_ready")} (${lang.voice}) — Chrome/Edge mein sabse achha chalega` : ""}</p>}

      <div className="mt-3 flex flex-wrap gap-2">
        {suggestions.map((s) => <button key={s} className="rounded-full border bg-white px-3 py-1.5 text-sm hover:bg-emerald-50" onClick={() => send(s)}>{s}</button>)}
      </div>

      <div className="card mt-4 max-h-[52vh] space-y-3 overflow-y-auto" aria-live="polite">
        {msgs.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <div className={`inline-block max-w-[88%] whitespace-pre-line rounded-2xl px-4 py-2.5 ${m.role === "user" ? "bg-emerald-600 text-white" : "bg-slate-100"}`}>{m.text}</div>
            {m.actions?.map((a: any, j: number) => <div key={j}><Link className="font-medium text-emerald-800 underline" to={a.path}>{a.label} →</Link></div>)}
          </div>
        ))}
        {interim && <p className="text-sm italic text-slate-400">…{interim}</p>}
      </div>

      <form className="mt-3 flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <button type="button" onClick={toggleMic} aria-pressed={listening}
          className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-full text-2xl shadow ${listening ? "animate-pulseMic bg-red-600 text-white" : "bg-gradient-to-br from-emerald-500 to-teal-600 text-white"}`}>
          {listening ? "⏹" : "🎤"}
        </button>
        <input className="flex-1 rounded-xl border bg-white px-4 py-3 text-lg" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("ask_something")} aria-label={t("ask_something")} />
        <button className="btn-primary !px-6 !py-3">{t("send")}</button>
      </form>
      <p className="mt-1 text-center text-sm" role="status">{listening ? (lang.code === "hi" ? "🔴 सुन रहे हैं… अब बोलिए" : lang.code === "mr" ? "🔴 ऐकत आहे… आता बोला" : "🔴 Listening… speak now") : t("tap_mic_hint")}</p>
    </main>
  );
}

export function AnalyticsPage() {
  const { t } = useTranslation();
  const [period, setPeriod] = useState<"today" | "week" | "month" | "all">("all");
  const pnl = useQuery({ queryKey: ["pnl", period], queryFn: () => api.pnl(period) });
  const spend = useQuery({ queryKey: ["spend"], queryFn: api.weeklySpend });
  const cf = useQuery({ queryKey: ["cf"], queryFn: api.cashflow });
  const d = pnl.data;
  const maxSpend = Math.max(1, ...(spend.data ?? []).map((w: any) => w.amount));
  const netVal = Number(d?.net_earning ?? 0);
  const catEntries = Object.entries(d?.expenses_by_category ?? {});
  const periods: { id: "today" | "week" | "month" | "all"; label: string }[] = [
    { id: "today", label: t("period_today") },
    { id: "week", label: t("period_week") },
    { id: "month", label: t("period_month") },
    { id: "all", label: t("period_all") },
  ];
  return (
    <main className="mx-auto max-w-7xl p-3 sm:p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl sm:text-2xl font-extrabold">📈 {t("analytics")}</h1>
        <div className="inline-flex flex-wrap rounded-xl bg-white p-1 shadow-sm border" role="tablist" aria-label="Analytics period (IST)">
          {periods.map((p) => (
            <button key={p.id} type="button" role="tab" aria-selected={period === p.id} onClick={() => setPeriod(p.id)}
              className={`rounded-lg px-3 py-1 text-sm font-semibold ${period === p.id ? "bg-emerald-700 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
              {p.label}
            </button>
          ))}
        </div>
      </div>
      <div className="mt-4 grid gap-3 sm:gap-4 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-600 p-5 text-white shadow"><p className="text-sm text-white/85">{t("total_sale")}</p><p className="text-2xl sm:text-3xl font-extrabold">{inr(d?.total_sales)}</p></div>
        <div className="rounded-2xl bg-gradient-to-br from-sky-500 to-blue-600 p-5 text-white shadow"><p className="text-sm text-white/85">{t("profit_from_sales")}</p><p className="text-2xl sm:text-3xl font-extrabold">{inr(d?.total_sale_profit)}</p></div>
        <div className="rounded-2xl bg-gradient-to-br from-amber-500 to-orange-600 p-5 text-white shadow"><p className="text-sm text-white/85">{t("shop_expenses")}</p><p className="text-2xl sm:text-3xl font-extrabold">{inr(d?.total_expenses)}</p></div>
        <div className={`rounded-2xl p-5 text-white shadow bg-gradient-to-br ${netVal < 0 ? "from-rose-600 to-red-700" : "from-violet-600 to-indigo-700"}`}><p className="text-sm text-white/85">{t("net_earning")}</p><p className="text-2xl sm:text-3xl font-extrabold">{inr(netVal)}</p></div>
      </div>
      {(d?.sales_without_profit_count ?? 0) > 0 && (
        <p className="mt-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          ⚠️ {t("missing_profit_note", { count: d.sales_without_profit_count })}. <Link to="/books" className="font-semibold underline">{t("add_profit_link")} →</Link>
        </p>
      )}
      <section className="card mt-4">
        <h2 className="font-bold">{t("expenses_by_category")} <span className="text-xs font-normal text-slate-500">({t("shop_expenses_only")})</span></h2>
        {pnl.isLoading ? <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>
          : catEntries.length ? catEntries.map(([k, v]: any) => (
            <div key={k} className="mt-1.5 flex items-center gap-2 text-sm"><span className="w-28 capitalize">{t(`cat_${k}`, { defaultValue: k })}</span>
              <div className="h-3 rounded bg-amber-500" style={{ width: `${Math.max(3, (v / Math.max(1, d?.total_expenses)) * 100)}%` }} /><span>{inr(v)}</span></div>
          )) : <p className="mt-2 text-sm text-slate-500">{t("no_entries_yet")}</p>}
        <h2 className="mt-5 font-bold">{t("weekly_spend")} <span className="text-xs font-normal text-slate-500">({t("shop_expenses_only")})</span></h2>
        {spend.isLoading ? <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>
          : (spend.data ?? []).length ? spend.data!.map((w: any) => (
            <div key={w.week_start} className="mt-1.5 flex items-center gap-2 text-sm"><span className="w-28">{w.week_start}</span>
              <div className="h-3 rounded bg-emerald-600" style={{ width: `${Math.max(3, (w.amount / maxSpend) * 100)}%` }} /><span>{inr(w.amount)}</span></div>
          )) : <p className="mt-2 text-sm text-slate-500">{t("no_entries_yet")}</p>}
      </section>
      <section className="card mt-4">
        <h2 className="font-bold">🔮 {t("cashflow_twin")}</h2>
        <p className="text-sm text-slate-500">
          {t("cashflow_hint")} · {t("weekly_avg")}: {t("sales")} {inr(cf.data?.weekly_avg_sales)} · {t("shop_expenses")} {inr(cf.data?.weekly_avg_shop_expenses)} + {t("supplier_payments_out")} {inr(cf.data?.weekly_avg_supplier_payments)} = {t("total_outflow")} {inr(cf.data?.weekly_avg_expenses)}
        </p>
        <div className="mt-2 space-y-1 text-sm">
          {cf.data?.projection?.map((p: any) => (
            <p key={p.week_offset}>
              +{p.week_offset} {t("weeks")}: {t("sales")} {inr(p.projected_sales)} · {t("shop_expenses")} {inr(p.projected_shop_expenses)} · {t("supplier_payments_out")} {inr(p.projected_supplier_payments)} → <strong>{inr(p.projected_balance)}</strong> {p.low_liquidity_warning && <span className="font-semibold text-red-700">⚠ {t("low_liquidity")}</span>}
            </p>
          ))}
        </div>
      </section>
    </main>
  );
}

export function AuditPage() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const audit = useQuery({ queryKey: ["audit"], queryFn: api.audit });
  const verify = useQuery({ queryKey: ["audit-verify"], queryFn: api.auditVerify });
  async function download(fmt: string) {
    const res = await fetch(`${apiBase}/audit/export?format=${fmt}`, { headers: { Authorization: `Bearer ${tokenStore.access}` } });
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `audit.${fmt}`; a.click();
  }
  const rows = (audit.data ?? []).filter((r: any) => !q || r.message.toLowerCase().includes(q.toLowerCase()) || r.action.includes(q.toLowerCase()));
  return (
    <main className="mx-auto max-w-7xl p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-extrabold">🔗 {t("audit_logs")}</h1>
        <span className={`rounded-full px-3 py-1 text-sm font-semibold ${verify.data?.valid ? "bg-emerald-100 text-emerald-900" : "bg-red-100 text-red-900"}`}>{t("chain")}: {verify.data?.valid ? "✓ valid" : "…"} ({verify.data?.entries ?? 0})</span>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <input className="flex-1 rounded-xl border bg-white px-3 py-2" placeholder={t("search_audit")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("search_audit")} />
        <button className="rounded-xl bg-slate-900 px-4 py-2 text-white" onClick={() => download("csv")}>⬇ CSV</button>
        <button className="btn-ghost" onClick={() => download("txt")}>⬇ TXT</button>
      </div>
      <div className="mt-4 space-y-2">
        {rows.map((r: any) => (
          <div key={r.id} className="card !p-3">
            <span className="text-xs text-slate-400">{r.created_at?.slice(0, 19).replace("T", " ")} · {r.actor} · {r.action}</span>
            <p className="mt-0.5">{r.message}</p>
          </div>
        ))}
        {rows.length === 0 && <p className="card text-slate-500">{t("no_audit")}</p>}
      </div>
    </main>
  );
}

const SHOP_CATS = ["rent", "electricity", "salary", "tea", "transport", "repairs", "other"] as const;

function istTodayStr(): string {
  const ist = new Date(Date.now() + 5.5 * 60 * 60 * 1000);
  return ist.toISOString().slice(0, 10);
}

export function BooksPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const expenses = useQuery({ queryKey: ["expenses"], queryFn: api.expenses });
  const sales = useQuery({ queryKey: ["sales"], queryFn: api.sales });
  const cashPurchases = useQuery({ queryKey: ["cashPurchases"], queryFn: api.cashPurchases });
  const customers = useQuery({ queryKey: ["customers"], queryFn: api.customers });

  const [kind, setKind] = useState<"sale" | "expense" | "cash_purchase">("sale");
  const [f, setF] = useState({ txn_date: istTodayStr(), category: "retail", amount: "", profit: "", party: "", notes: "" });
  const [formErr, setFormErr] = useState("");
  const [okMsg, setOkMsg] = useState("");
  const [listErr, setListErr] = useState("");

  const [editing, setEditing] = useState<{
    kind: "sale" | "expense" | "cash_purchase";
    id: string;
    txn_date: string;
    category: string;
    amount: string;
    profit: string;
    party: string;
    notes: string;
    hadNullProfit?: boolean;
  } | null>(null);
  const [cust, setCust] = useState({ name: "", phone: "" });
  const [custErr, setCustErr] = useState("");

  const switchKind = (next: "sale" | "expense" | "cash_purchase") => {
    setKind(next);
    setFormErr("");
    setOkMsg("");
    setF((prev) => ({
      ...prev,
      category: next === "expense" ? "rent" : next === "sale" ? "retail" : "",
      profit: next === "sale" ? prev.profit : "",
    }));
  };

  const createM = useMutation({
    mutationFn: async () => {
      const amt = Number(f.amount);
      if (!f.amount || Number.isNaN(amt) || amt <= 0) throw new Error(t("amount_required_err"));
      if (kind === "sale") {
        if (f.profit.trim() === "") throw new Error(t("profit_required_err"));
        const prof = Number(f.profit);
        if (Number.isNaN(prof)) throw new Error(t("profit_required_err"));
        if (prof > amt) throw new Error(t("profit_exceeds_sale_err"));
        return api.createSale({
          txn_date: f.txn_date,
          category: f.category.trim() || "general",
          amount: amt,
          profit: prof,
          party: f.party.trim() || null,
        });
      }
      if (kind === "cash_purchase") {
        return api.createCashPurchase({
          txn_date: f.txn_date,
          party: f.party.trim() || null,
          amount: amt,
          notes: f.notes.trim() || null,
        });
      }
      if (!f.category) throw new Error(t("category_required_err"));
      return api.createExpense({
        txn_date: f.txn_date,
        category: f.category,
        amount: amt,
        party: f.party.trim() || null,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries();
      setFormErr("");
      setOkMsg(t("saved"));
      setF((prev) => ({ ...prev, amount: "", profit: "", party: "", notes: "" }));
    },
    onError: (e: any) => {
      setOkMsg("");
      setFormErr(`${t("save_failed")}: ${e?.message || t("error_generic")}`);
    },
  });

  const saveEditM = useMutation({
    mutationFn: async () => {
      if (!editing) return;
      const amt = Number(editing.amount);
      if (!editing.amount || Number.isNaN(amt) || amt <= 0) throw new Error(t("amount_required_err"));
      if (editing.kind === "sale") {
        let profVal: number | null | undefined;
        if (editing.profit.trim() === "") {
          if (editing.hadNullProfit) {
            profVal = null;
          } else {
            throw new Error(t("profit_required_err"));
          }
        } else {
          const p = Number(editing.profit);
          if (Number.isNaN(p)) throw new Error(t("profit_required_err"));
          if (p > amt) throw new Error(t("profit_exceeds_sale_err"));
          profVal = p;
        }
        return api.updateSale(editing.id, {
          txn_date: editing.txn_date,
          category: editing.category.trim() || "general",
          amount: amt,
          profit: profVal,
          party: editing.party.trim() || null,
        });
      }
      if (editing.kind === "cash_purchase") {
        return api.updateCashPurchase(editing.id, {
          txn_date: editing.txn_date,
          party: editing.party.trim() || null,
          amount: amt,
          notes: editing.notes.trim() || null,
        });
      }
      if (!editing.category) throw new Error(t("category_required_err"));
      return api.updateExpense(editing.id, {
        txn_date: editing.txn_date,
        category: editing.category,
        amount: amt,
        party: editing.party.trim() || null,
      });
    },
    onSuccess: () => {
      qc.invalidateQueries();
      setEditing(null);
      setListErr("");
      setOkMsg(t("saved"));
    },
    onError: (e: any) => setListErr(`${t("save_failed")}: ${e?.message || t("error_generic")}`),
  });

  const deleteEntry = async (entryKind: "sale" | "expense" | "cash_purchase", id: string) => {
    if (!window.confirm(t("confirm_delete_entry"))) return;
    setListErr("");
    try {
      if (entryKind === "sale") await api.deleteSale(id);
      else if (entryKind === "cash_purchase") await api.deleteCashPurchase(id);
      else await api.deleteExpense(id);
      qc.invalidateQueries();
    } catch (e: any) {
      setListErr(`${t("delete_failed")}: ${e?.message || t("error_generic")}`);
    }
  };

  const catLabel = (c: string) => t(`cat_${c}`, { defaultValue: c });

  return (
    <main className="mx-auto max-w-7xl p-3 sm:p-4">
      <h1 className="text-xl sm:text-2xl font-extrabold">📚 {t("books")}</h1>

      <div className="mt-4 flex flex-wrap gap-1 rounded-xl bg-white p-1 shadow-sm border w-fit" role="tablist" aria-label="Entry type">
        <button type="button" role="tab" aria-selected={kind === "sale"} onClick={() => switchKind("sale")}
          className={`rounded-lg px-3.5 py-2 text-sm font-semibold ${kind === "sale" ? "bg-emerald-700 text-white shadow" : "text-slate-600 hover:bg-slate-100"}`}>
          💰 {t("sale")}
        </button>
        <button type="button" role="tab" aria-selected={kind === "expense"} onClick={() => switchKind("expense")}
          className={`rounded-lg px-3.5 py-2 text-sm font-semibold ${kind === "expense" ? "bg-amber-600 text-white shadow" : "text-slate-600 hover:bg-slate-100"}`}>
          🧾 {t("expense")}
        </button>
        <button type="button" role="tab" aria-selected={kind === "cash_purchase"} onClick={() => switchKind("cash_purchase")}
          className={`rounded-lg px-3.5 py-2 text-sm font-semibold ${kind === "cash_purchase" ? "bg-cyan-700 text-white shadow" : "text-slate-600 hover:bg-slate-100"}`}>
          📦 {t("cash_purchase")}
        </button>
      </div>

      {kind === "expense" && (
        <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950" role="note">
          <strong>⚠️ {t("expense_stock_warning")}</strong> {t("expense_stock_sub")}
        </div>
      )}
      {kind === "cash_purchase" && (
        <div className="mt-3 rounded-xl border border-cyan-300 bg-cyan-50 p-3 text-sm text-cyan-950" role="note">
          <strong>⚠️ {t("cash_purchase_warning")}</strong> {t("cash_purchase_sub")}
        </div>
      )}

      {formErr && <p role="alert" className="mt-3 rounded-xl border border-red-300 bg-red-50 p-3 text-sm font-medium text-red-900">⛔ {formErr}</p>}
      {okMsg && <p role="status" className="mt-3 rounded-xl bg-emerald-50 p-3 text-sm font-medium text-emerald-900">✅ {okMsg}</p>}
      {listErr && <p role="alert" className="mt-3 rounded-xl border border-red-300 bg-red-50 p-3 text-sm font-medium text-red-900">⛔ {listErr}</p>}

      <form className="card mt-3 grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-6" noValidate onSubmit={(e) => { e.preventDefault(); setFormErr(""); setOkMsg(""); createM.mutate(); }}>
        <label className="text-xs font-semibold text-slate-600">
          {t("date")}
          <input type="date" className="mt-1 w-full rounded-lg border px-2 py-2 text-sm font-normal text-slate-900" value={f.txn_date} onChange={(e) => setF({ ...f, txn_date: e.target.value })} required />
        </label>

        {kind !== "cash_purchase" && (
          <label className="text-xs font-semibold text-slate-600">
            {t("category")}
            {kind === "expense" ? (
              <select className="mt-1 w-full rounded-lg border px-2 py-2 text-sm font-normal text-slate-900" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} required>
                <option value="">{t("select_category")}</option>
                {SHOP_CATS.map((c) => <option key={c} value={c}>{catLabel(c)}</option>)}
              </select>
            ) : (
              <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm font-normal text-slate-900" placeholder="retail" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} />
            )}
          </label>
        )}

        <label className="text-xs font-semibold text-slate-600">
          {t("party")}
          <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm font-normal text-slate-900" placeholder={t("party")} value={f.party} onChange={(e) => setF({ ...f, party: e.target.value })} />
        </label>

        <label className="text-xs font-semibold text-slate-600">
          {t("amount")} (₹)
          <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm font-normal text-slate-900" type="number" step="0.01" placeholder="0" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} required />
        </label>

        {kind === "sale" && (
          <label className="text-xs font-semibold text-slate-600">
            {t("profit_on_sale")} (₹) *
            <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm font-normal text-slate-900" type="number" step="0.01" placeholder="e.g. 200 or -50" value={f.profit} onChange={(e) => setF({ ...f, profit: e.target.value })} required />
            <span className="mt-0.5 block text-[11px] font-normal text-slate-500">{t("profit_required_hint")}</span>
          </label>
        )}

        {kind === "cash_purchase" && (
          <label className="text-xs font-semibold text-slate-600 sm:col-span-2">
            {t("note_label")}
            <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm font-normal text-slate-900" placeholder={t("note_label")} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} />
          </label>
        )}

        <div className="flex items-end">
          <button className="btn-primary w-full" disabled={createM.isPending}>{createM.isPending ? t("loading") : t("add")}</button>
        </div>
      </form>

      {/* Edit modal */}
      {editing && (
        <div role="dialog" aria-modal="true" aria-label={t("edit")} className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <form className="w-full max-w-md space-y-3 rounded-2xl bg-white p-5 shadow-2xl" onSubmit={(e) => { e.preventDefault(); saveEditM.mutate(); }}>
            <h2 className="text-lg font-bold">{t("edit")} {t(editing.kind)}</h2>
            {listErr && <p role="alert" className="rounded-lg bg-red-50 p-2 text-xs text-red-900">⛔ {listErr}</p>}
            <label className="block text-xs font-semibold text-slate-600">{t("date")}
              <input type="date" className="mt-1 w-full rounded-lg border px-2 py-2 text-sm text-slate-900" value={editing.txn_date} onChange={(e) => setEditing({ ...editing, txn_date: e.target.value })} required />
            </label>
            {editing.kind !== "cash_purchase" && (
              <label className="block text-xs font-semibold text-slate-600">{t("category")}
                {editing.kind === "expense" ? (
                  <select className="mt-1 w-full rounded-lg border px-2 py-2 text-sm text-slate-900" value={editing.category} onChange={(e) => setEditing({ ...editing, category: e.target.value })} required>
                    {SHOP_CATS.map((c) => <option key={c} value={c}>{catLabel(c)}</option>)}
                  </select>
                ) : (
                  <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm text-slate-900" value={editing.category} onChange={(e) => setEditing({ ...editing, category: e.target.value })} />
                )}
              </label>
            )}
            <label className="block text-xs font-semibold text-slate-600">{t("party")}
              <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm text-slate-900" value={editing.party} onChange={(e) => setEditing({ ...editing, party: e.target.value })} />
            </label>
            <label className="block text-xs font-semibold text-slate-600">{t("amount")} (₹)
              <input type="number" step="0.01" className="mt-1 w-full rounded-lg border px-2 py-2 text-sm text-slate-900" value={editing.amount} onChange={(e) => setEditing({ ...editing, amount: e.target.value })} required />
            </label>
            {editing.kind === "sale" && (
              <label className="block text-xs font-semibold text-slate-600">{t("profit_on_sale")} (₹)
                <input type="number" step="0.01" className="mt-1 w-full rounded-lg border px-2 py-2 text-sm text-slate-900" value={editing.profit} onChange={(e) => setEditing({ ...editing, profit: e.target.value })} placeholder={editing.hadNullProfit ? t("leave_blank_keep_empty") : ""} />
                {editing.hadNullProfit && <span className="mt-0.5 block text-[11px] font-normal text-slate-500">{t("leave_blank_keep_empty")}</span>}
              </label>
            )}
            {editing.kind === "cash_purchase" && (
              <label className="block text-xs font-semibold text-slate-600">{t("note_label")}
                <input className="mt-1 w-full rounded-lg border px-2 py-2 text-sm text-slate-900" value={editing.notes} onChange={(e) => setEditing({ ...editing, notes: e.target.value })} />
              </label>
            )}
            <div className="flex gap-2 pt-2">
              <button type="button" className="flex-1 rounded-xl border px-3 py-2 text-sm font-semibold" onClick={() => { setEditing(null); setListErr(""); }}>{t("cancel")}</button>
              <button type="submit" className="btn-primary flex-1" disabled={saveEditM.isPending}>{t("save_changes")}</button>
            </div>
          </form>
        </div>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <section className="card">
          <h2 className="font-bold">💰 {t("sales")}</h2>
          {sales.isLoading ? <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>
            : (sales.data ?? []).length === 0 ? <p className="mt-2 text-sm text-slate-500">{t("no_entries_yet")}</p>
            : (sales.data ?? []).map((r: any) => (
              <div key={r.id} className="border-b py-2 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span>{r.txn_date} · <span className="capitalize text-slate-600">{r.category}</span></span>
                  <strong className="text-slate-900">{inr(r.amount)}</strong>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="flex flex-wrap items-center gap-1.5">
                    {r.profit === null || r.profit === undefined ? (
                      <span className="rounded bg-amber-100 px-1.5 py-0.5 font-semibold text-amber-900">{t("no_profit_entered")}</span>
                    ) : Number(r.profit) < 0 ? (
                      <span className="font-semibold text-red-700">{t("loss_label")}: {inr(r.profit)}</span>
                    ) : (
                      <span className="font-semibold text-emerald-700">{t("profit")}: {inr(r.profit)}</span>
                    )}
                    {r.party && <span className="text-slate-500">· {r.party}</span>}
                  </span>
                  <span className="flex gap-2">
                    <button type="button" className="text-blue-700 underline" onClick={() => setEditing({
                      kind: "sale", id: r.id, txn_date: r.txn_date, category: r.category,
                      amount: String(r.amount), profit: r.profit === null || r.profit === undefined ? "" : String(r.profit),
                      party: r.party || "", notes: r.notes || "", hadNullProfit: r.profit === null || r.profit === undefined,
                    })}>{t("edit")}</button>
                    <button type="button" className="text-red-700 underline" onClick={() => deleteEntry("sale", r.id)}>{t("delete")}</button>
                  </span>
                </div>
              </div>
            ))}
        </section>

        <section className="card">
          <h2 className="font-bold">🧾 {t("shop_expenses")}</h2>
          <p className="text-[11px] text-slate-500">{t("expense_stock_warning")}</p>
          {expenses.isLoading ? <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>
            : (expenses.data ?? []).length === 0 ? <p className="mt-2 text-sm text-slate-500">{t("no_entries_yet")}</p>
            : (expenses.data ?? []).map((r: any) => (
              <div key={r.id} className="border-b py-2 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span>{r.txn_date} · <span className="capitalize">{catLabel(r.category)}</span></span>
                  <strong className="text-amber-800">{inr(r.amount)}</strong>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="text-slate-500">{r.party || "—"}</span>
                  <span className="flex gap-2">
                    <button type="button" className="text-blue-700 underline" onClick={() => setEditing({
                      kind: "expense", id: r.id, txn_date: r.txn_date,
                      category: SHOP_CATS.includes(r.category) ? r.category : "other",
                      amount: String(r.amount), profit: "", party: r.party || "", notes: r.notes || "",
                    })}>{t("edit")}</button>
                    <button type="button" className="text-red-700 underline" onClick={() => deleteEntry("expense", r.id)}>{t("delete")}</button>
                  </span>
                </div>
              </div>
            ))}
        </section>

        <section className="card">
          <h2 className="font-bold">📦 {t("cash_purchases")}</h2>
          <p className="text-[11px] text-slate-500">{t("cash_purchase_warning")}</p>
          {cashPurchases.isLoading ? <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>
            : (cashPurchases.data ?? []).length === 0 ? <p className="mt-2 text-sm text-slate-500">{t("no_entries_yet")}</p>
            : (cashPurchases.data ?? []).map((r: any) => (
              <div key={r.id} className="border-b py-2 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span>{r.txn_date} · <span>{r.party || "—"}</span></span>
                  <strong className="text-cyan-800">{inr(r.amount)}</strong>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="text-slate-500">{r.notes || "—"}</span>
                  <span className="flex gap-2">
                    <button type="button" className="text-blue-700 underline" onClick={() => setEditing({
                      kind: "cash_purchase", id: r.id, txn_date: r.txn_date, category: "",
                      amount: String(r.amount), profit: "", party: r.party || "", notes: r.notes || "",
                    })}>{t("edit")}</button>
                    <button type="button" className="text-red-700 underline" onClick={() => deleteEntry("cash_purchase", r.id)}>{t("delete")}</button>
                  </span>
                </div>
              </div>
            ))}
        </section>

        <section className="card">
          <h2 className="font-bold">👥 {t("customers")}</h2>
          {customers.isLoading ? <p className="mt-2 text-sm text-slate-500">{t("loading")}</p>
            : (customers.data ?? []).length === 0 ? <p className="mt-2 text-sm text-slate-500">{t("no_entries_yet")}</p>
            : customers.data?.map((c: any) => (
              <p key={c.id} className="border-b py-1.5 text-sm">{c.name} — <strong>{inr(c.balance)}</strong> <span className="text-slate-400">udhaar</span></p>
            ))}
          {custErr && <p role="alert" className="mt-2 text-xs text-red-700">⛔ {custErr}</p>}
          <form className="mt-2 flex gap-2" onSubmit={(e) => {
            e.preventDefault(); setCustErr("");
            if (!cust.name.trim()) return;
            api.createCustomer(cust).then(() => { setCust({ name: "", phone: "" }); qc.invalidateQueries({ queryKey: ["customers"] }); }).catch((err: any) => setCustErr(err.message));
          }}>
            <input className="flex-1 rounded-lg border px-2 py-1.5 text-sm" placeholder={t("name")} value={cust.name} onChange={(e) => setCust({ ...cust, name: e.target.value })} />
            <button className="btn-primary !py-1.5">{t("add")}</button>
          </form>
        </section>
      </div>
    </main>
  );
}
