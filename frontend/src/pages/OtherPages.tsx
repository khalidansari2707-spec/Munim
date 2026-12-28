import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api, apiBase, tokenStore } from "../api/client";
import { inr, statusChip } from "./Dashboard";

export function PaymentsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const pending = useQuery({ queryKey: ["pending"], queryFn: api.pendingPayments });
  const approved = useQuery({ queryKey: ["approvedPayments"], queryFn: () => api.payments({ status: "approved" }) });
  const txns = useQuery({ queryKey: ["txns"], queryFn: api.transactions });
  const [msg, setMsg] = useState("");
  const [checkout, setCheckout] = useState<any>(null);
  const [paying, setPaying] = useState(false);
  const [receipt, setReceipt] = useState<any>(null);
  const paidIds = new Set((txns.data ?? []).map((x: any) => x.payment_id));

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

  const Row = ({ p, buttons }: any) => (
    <div className="card flex flex-wrap items-center justify-between gap-2 !p-4">
      <span><Link className="font-semibold underline" to={`/invoices/${p.invoice_id}`}>{p.invoice_number || p.invoice_id.slice(0, 8)}</Link> · <strong>{inr(p.amount)}</strong>
        <span className={`ml-2 rounded-full px-2 py-0.5 text-xs font-semibold ${statusChip(p.status)}`}>{p.status}</span>
        {p.invoice_status && (p.invoice_status === "blocked" || p.invoice_status === "on_hold") && (
          <span className="ml-2 rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">{p.invoice_status}</span>
        )}
      </span>
      <span className="flex flex-wrap gap-2">{buttons(p)}</span>
    </div>
  );
  return (
    <main className="mx-auto max-w-7xl p-4">
      <div className="rounded-2xl bg-gradient-to-r from-amber-400 to-amber-500 p-3 font-bold text-slate-900 shadow" role="note">⚠ {t("sandbox_banner")} — {t("sandbox_note")}</div>
      <h1 className="mt-3 text-2xl font-extrabold">💳 {t("payment_center")}</h1>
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
        {txns.data?.map((x: any) => <li key={x.id} className="card !p-3 text-sm">✅ <strong>{x.sandbox_txn_id}</strong> · {inr(x.amount)} · {x.status} · {x.simulated_at?.slice(0, 19).replace("T", " ")}</li>)}
        {txns.data?.length === 0 && <li className="text-slate-500">{t("no_txns")}</li>}
      </ul>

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
  const pnl = useQuery({ queryKey: ["pnl"], queryFn: api.pnl });
  const spend = useQuery({ queryKey: ["spend"], queryFn: api.weeklySpend });
  const cf = useQuery({ queryKey: ["cf"], queryFn: api.cashflow });
  const d = pnl.data;
  const maxSpend = Math.max(1, ...(spend.data ?? []).map((w: any) => w.amount));
  return (
    <main className="mx-auto max-w-7xl p-4">
      <h1 className="text-2xl font-extrabold">📈 {t("analytics")}</h1>
      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        <div className="rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-600 p-5 text-white shadow"><p>{t("sales")}</p><p className="text-3xl font-extrabold">{inr(d?.total_sales)}</p></div>
        <div className="rounded-2xl bg-gradient-to-br from-amber-500 to-orange-600 p-5 text-white shadow"><p>{t("expenses")}</p><p className="text-3xl font-extrabold">{inr(d?.total_expenses)}</p></div>
        <div className="rounded-2xl bg-gradient-to-br from-blue-500 to-indigo-600 p-5 text-white shadow"><p>{t("profit")}</p><p className="text-3xl font-extrabold">{inr(d?.profit)}</p></div>
      </div>
      <section className="card mt-4">
        <h2 className="font-bold">{t("expenses_by_category")}</h2>
        {Object.entries(d?.expenses_by_category ?? {}).map(([k, v]: any) => (
          <div key={k} className="mt-1.5 flex items-center gap-2 text-sm"><span className="w-28 capitalize">{k}</span>
            <div className="h-3 rounded bg-amber-500" style={{ width: `${Math.max(3, (v / Math.max(1, d?.total_expenses)) * 100)}%` }} /><span>{inr(v)}</span></div>
        ))}
        <h2 className="mt-5 font-bold">{t("weekly_spend")}</h2>
        {spend.data?.map((w: any) => (
          <div key={w.week_start} className="mt-1.5 flex items-center gap-2 text-sm"><span className="w-28">{w.week_start}</span>
            <div className="h-3 rounded bg-emerald-600" style={{ width: `${Math.max(3, (w.amount / maxSpend) * 100)}%` }} /><span>{inr(w.amount)}</span></div>
        ))}
      </section>
      <section className="card mt-4">
        <h2 className="font-bold">🔮 {t("cashflow_twin")}</h2>
        <p className="text-sm text-slate-500">{t("cashflow_hint")} · {t("weekly_avg")}: {t("sales")} {inr(cf.data?.weekly_avg_sales)} · {t("expenses")} {inr(cf.data?.weekly_avg_expenses)}</p>
        {cf.data?.projection?.map((p: any) => (
          <p key={p.week_offset} className="mt-1">+{p.week_offset} {t("weeks")}: {t("sales")} {inr(p.projected_sales)} · {t("expenses")} {inr(p.projected_expenses)} → <strong>{inr(p.projected_balance)}</strong> {p.low_liquidity_warning && <span className="font-semibold text-red-700">⚠ {t("low_liquidity")}</span>}</p>
        ))}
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

export function BooksPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const expenses = useQuery({ queryKey: ["expenses"], queryFn: api.expenses });
  const sales = useQuery({ queryKey: ["sales"], queryFn: api.sales });
  const customers = useQuery({ queryKey: ["customers"], queryFn: api.customers });
  const [kind, setKind] = useState<"expense" | "sale">("expense");
  const [f, setF] = useState({ txn_date: new Date().toISOString().slice(0, 10), category: "", amount: "", party: "" });
  const createM = useMutation({ mutationFn: () => (kind === "expense" ? api.createExpense : api.createSale)({ ...f, amount: Number(f.amount) }), onSuccess: () => qc.invalidateQueries() });
  const [cust, setCust] = useState({ name: "", phone: "" });
  return (
    <main className="mx-auto max-w-7xl p-4">
      <h1 className="text-2xl font-extrabold">📚 {t("books")}</h1>
      <form className="card mt-4 grid gap-2 sm:grid-cols-6" onSubmit={(e) => { e.preventDefault(); createM.mutate(); }}>
        <select className="rounded-lg border px-2 py-2" value={kind} onChange={(e) => setKind(e.target.value as any)}>
          <option value="expense">{t("expense")}</option><option value="sale">{t("sale")}</option></select>
        <input type="date" className="rounded-lg border px-2 py-2" value={f.txn_date} onChange={(e) => setF({ ...f, txn_date: e.target.value })} />
        <input className="rounded-lg border px-2 py-2" placeholder={t("category")} value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} />
        <input className="rounded-lg border px-2 py-2" type="number" placeholder={t("amount")} value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} />
        <input className="rounded-lg border px-2 py-2" placeholder={t("party")} value={f.party} onChange={(e) => setF({ ...f, party: e.target.value })} />
        <button className="btn-primary">{t("add")}</button>
      </form>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        {([["sales", sales.data], ["expenses", expenses.data]] as const).map(([title, rows]) => (
          <section key={title} className="card"><h2 className="font-bold">{t(title)}</h2>
            {rows?.slice(0, 12).map((r: any) => <p key={r.id} className="border-b py-1.5 text-sm">{r.txn_date} · <span className="capitalize">{r.category}</span> · <strong>{inr(r.amount)}</strong> {r.party || ""}</p>)}
            {!rows?.length && <p className="text-slate-500">{t("loading")}</p>}</section>
        ))}
        <section className="card"><h2 className="font-bold">👥 {t("customers")}</h2>
          {customers.data?.map((c: any) => <p key={c.id} className="border-b py-1.5 text-sm">{c.name} — <strong>{inr(c.balance)}</strong> <span className="text-slate-400">udhaar</span></p>)}
          <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); api.createCustomer(cust).then(() => qc.invalidateQueries({ queryKey: ["customers"] })); }}>
            <input className="flex-1 rounded-lg border px-2 py-1.5" placeholder={t("name")} value={cust.name} onChange={(e) => setCust({ ...cust, name: e.target.value })} />
            <button className="btn-primary !py-1.5">{t("add")}</button>
          </form>
        </section>
      </div>
    </main>
  );
}
