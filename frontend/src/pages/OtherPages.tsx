import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api, apiBase, tokenStore } from "../api/client";
import { inr } from "./Dashboard";

export function PaymentsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const pending = useQuery({ queryKey: ["pending"], queryFn: api.pendingPayments });
  const txns = useQuery({ queryKey: ["txns"], queryFn: api.transactions });
  const [msg, setMsg] = useState("");
  const act = async (pid: string, action: string) => {
    setMsg("");
    try {
      if (action === "simulate") { const r = await api.simulate(pid); setMsg(`${t("sandbox_paid")}: ${r.transaction.sandbox_txn_id}`); }
      else { const r = await api.decide(pid, { action }); setMsg(`${t("payment_status")}: ${r.status}`); }
    } catch (e: any) { setMsg(e.message); }
    qc.invalidateQueries();
  };
  return (
    <main className="mx-auto max-w-6xl p-4">
      <div className="rounded bg-amber-100 p-3 font-semibold" role="note">⚠ {t("sandbox_banner")}</div>
      <h1 className="mt-3 text-2xl font-bold">{t("payment_center")}</h1>
      {msg && <p role="status" className="mt-2 rounded bg-emerald-50 p-3">{msg}</p>}
      <div className="mt-4 space-y-2">
        {pending.data?.map((p: any) => (
          <div key={p.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-white p-4 shadow">
            <span><Link className="underline" to={`/invoices/${p.invoice_id}`}>{p.invoice_number || p.invoice_id.slice(0, 8)}</Link> · {inr(p.amount)}</span>
            <span className="flex gap-2">
              <button className="rounded bg-emerald-700 px-3 py-1 text-white" onClick={() => act(p.id, "approve")}>{t("approve")}</button>
              <button className="rounded bg-amber-500 px-3 py-1" onClick={() => act(p.id, "hold")}>{t("hold")}</button>
              <button className="rounded bg-slate-800 px-3 py-1 text-white" onClick={() => act(p.id, "simulate")}>{t("simulate_pay")}</button>
            </span>
          </div>
        ))}
        {pending.data?.length === 0 && <p className="text-slate-500">{t("no_pending")}</p>}
      </div>
      <h2 className="mt-6 text-xl font-semibold">{t("sandbox_history")}</h2>
      <ul className="mt-2 space-y-1">
        {txns.data?.map((x: any) => <li key={x.id} className="rounded bg-white p-3 shadow">{x.sandbox_txn_id} · {inr(x.amount)} · {x.status} · {x.simulated_at?.slice(0, 19)}</li>)}
      </ul>
    </main>
  );
}

export function AssistantPage() {
  const { t, i18n } = useTranslation();
  const [msgs, setMsgs] = useState<{ role: string; text: string; actions?: any[] }[]>([]);
  const [text, setText] = useState("");
  const [speak, setSpeak] = useState(true);
  const recRef = useRef<any>(null);

  function say(textToSpeak: string) {
    if (!speak || !("speechSynthesis" in window)) return;
    const u = new SpeechSynthesisUtterance(textToSpeak);
    u.lang = i18n.language === "hi" ? "hi-IN" : i18n.language === "mr" ? "mr-IN" : "en-IN";
    window.speechSynthesis.speak(u);
  }
  async function send(message: string) {
    if (!message.trim()) return;
    setMsgs((m) => [...m, { role: "user", text: message }]);
    setText("");
    try {
      const r = await api.assistant(message, i18n.language);
      setMsgs((m) => [...m, { role: "one", text: r.reply, actions: r.actions }]);
      say(r.reply);
    } catch (e: any) { setMsgs((m) => [...m, { role: "one", text: e.message }]); }
  }
  function mic() {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) { alert(t("voice_unsupported")); return; }
    const rec = new SR();
    rec.lang = i18n.language === "hi" ? "hi-IN" : i18n.language === "mr" ? "mr-IN" : "en-IN";
    rec.onresult = (e: any) => send(e.results[0][0].transcript);
    rec.onerror = () => setMsgs((m) => [...m, { role: "one", text: t("voice_error") }]);
    recRef.current = rec; rec.start();
  }
  const suggestions = ["is week kitna kharch hua?", "pending approvals dikhao", "supplier dues batao", "recent invoices batao"];
  return (
    <main className="mx-auto max-w-4xl p-4">
      <h1 className="text-2xl font-bold">ONE — {t("assistant")}</h1>
      <p className="text-sm text-slate-500">{t("assistant_hint")}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {suggestions.map((s) => <button key={s} className="rounded-full border bg-white px-3 py-1" onClick={() => send(s)}>{s}</button>)}
      </div>
      <div className="mt-4 space-y-3 rounded-xl bg-white p-4 shadow" aria-live="polite">
        {msgs.length === 0 && <p className="text-slate-500">{t("assistant_empty")}</p>}
        {msgs.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <div className={`inline-block max-w-[85%] whitespace-pre-line rounded-2xl p-3 ${m.role === "user" ? "bg-emerald-100" : "bg-slate-100"}`}>{m.text}</div>
            {m.actions?.map((a: any, j: number) => <div key={j}><Link className="text-emerald-800 underline" to={a.path}>{a.label} →</Link></div>)}
          </div>
        ))}
      </div>
      <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
        <input className="flex-1 rounded border bg-white px-3 py-2" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("ask_something")} aria-label={t("ask_something")} />
        <button type="button" className="rounded bg-slate-200 px-3" onClick={mic} aria-label={t("speak")}>🎤 {t("speak")}</button>
        <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={speak} onChange={(e) => setSpeak(e.target.checked)} /> {t("voice_reply")}</label>
        <button className="rounded bg-emerald-700 px-5 py-2 text-white">{t("send")}</button>
      </form>
    </main>
  );
}

export function AnalyticsPage() {
  const { t } = useTranslation();
  const pnl = useQuery({ queryKey: ["pnl"], queryFn: api.pnl });
  const spend = useQuery({ queryKey: ["spend"], queryFn: api.weeklySpend });
  const cf = useQuery({ queryKey: ["cf"], queryFn: api.cashflow });
  const d = pnl.data;
  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">{t("analytics")}</h1>
      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl bg-white p-5 shadow"><p>{t("sales")}</p><p className="text-2xl font-bold">{inr(d?.total_sales)}</p></div>
        <div className="rounded-xl bg-white p-5 shadow"><p>{t("expenses")}</p><p className="text-2xl font-bold">{inr(d?.total_expenses)}</p></div>
        <div className="rounded-xl bg-white p-5 shadow"><p>{t("profit")}</p><p className="text-2xl font-bold text-emerald-700">{inr(d?.profit)}</p></div>
      </div>
      <section className="mt-4 rounded-xl bg-white p-5 shadow">
        <h2 className="font-semibold">{t("expenses_by_category")}</h2>
        {Object.entries(d?.expenses_by_category ?? {}).map(([k, v]: any) => <p key={k}>{k}: {inr(v)}</p>)}
        <h2 className="mt-4 font-semibold">{t("weekly_spend")}</h2>
        {spend.data?.map((w: any) => (
          <div key={w.week_start} className="flex items-center gap-2">
            <span className="w-28 text-sm">{w.week_start}</span>
            <div className="h-3 rounded bg-emerald-600" style={{ width: `${Math.min(100, w.amount / 100)}%` }} />
            <span className="text-sm">{inr(w.amount)}</span>
          </div>
        ))}
      </section>
      <section className="mt-4 rounded-xl bg-white p-5 shadow">
        <h2 className="font-semibold">{t("cashflow_twin")}</h2>
        <p className="text-sm text-slate-500">{t("cashflow_hint")}</p>
        {cf.data?.projection?.map((p: any) => (
          <p key={p.week_offset}>+{p.week_offset} {t("weeks")}: {t("sales")} {inr(p.projected_sales)} · {t("expenses")} {inr(p.projected_expenses)} → <strong>{inr(p.projected_balance)}</strong> {p.low_liquidity_warning && <span className="text-red-700">⚠ {t("low_liquidity")}</span>}</p>
        ))}
      </section>
    </main>
  );
}

export function AuditPage() {
  const { t } = useTranslation();
  const audit = useQuery({ queryKey: ["audit"], queryFn: api.audit });
  const verify = useQuery({ queryKey: ["audit-verify"], queryFn: api.auditVerify });
  async function download(fmt: string) {
    const res = await fetch(`${apiBase}/audit/export?format=${fmt}`, { headers: { Authorization: `Bearer ${tokenStore.access}` } });
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = `audit.${fmt}`; a.click();
  }
  return (
    <main className="mx-auto max-w-6xl p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">{t("audit_logs")}</h1>
        <span className={`rounded px-2 py-1 text-sm ${verify.data?.valid ? "bg-emerald-100" : "bg-red-100"}`}>{t("chain")}: {verify.data?.valid ? "✓ valid" : "…"} ({verify.data?.entries ?? 0})</span>
      </div>
      <div className="mt-2 flex gap-2">
        <button className="rounded bg-slate-800 px-4 py-2 text-white" onClick={() => download("csv")}>CSV</button>
        <button className="rounded border bg-white px-4 py-2" onClick={() => download("txt")}>TXT</button>
      </div>
      <div className="mt-4 space-y-2">
        {audit.data?.map((r: any) => (
          <div key={r.id} className="rounded-lg bg-white p-3 shadow">
            <span className="text-xs text-slate-500">{r.created_at?.slice(0, 19)} · {r.actor} · {r.action}</span>
            <p>{r.message}</p>
          </div>
        ))}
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
  const createM = useMutation({ mutationFn: () => (kind === "expense" ? api.createExpense : api.createSale)({ ...f, amount: Number(f.amount) }),
    onSuccess: () => qc.invalidateQueries() });
  const [cust, setCust] = useState({ name: "", phone: "" });
  return (
    <main className="mx-auto max-w-6xl p-4">
      <h1 className="text-2xl font-bold">{t("books")}</h1>
      <form className="mt-4 grid gap-2 rounded-xl bg-white p-5 shadow sm:grid-cols-6" onSubmit={(e) => { e.preventDefault(); createM.mutate(); }}>
        <select className="rounded border px-2 py-1" value={kind} onChange={(e) => setKind(e.target.value as any)}>
          <option value="expense">{t("expense")}</option><option value="sale">{t("sale")}</option></select>
        <input type="date" className="rounded border px-2 py-1" value={f.txn_date} onChange={(e) => setF({ ...f, txn_date: e.target.value })} />
        <input className="rounded border px-2 py-1" placeholder={t("category")} value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} />
        <input className="rounded border px-2 py-1" type="number" placeholder={t("amount")} value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} />
        <input className="rounded border px-2 py-1" placeholder={t("party")} value={f.party} onChange={(e) => setF({ ...f, party: e.target.value })} />
        <button className="rounded bg-emerald-700 px-4 py-1 text-white">{t("add")}</button>
      </form>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        {([["sales", sales.data], ["expenses", expenses.data]] as const).map(([title, rows]) => (
          <section key={title} className="rounded-xl bg-white p-4 shadow"><h2 className="font-semibold">{t(title)}</h2>
            {rows?.slice(0, 10).map((r: any) => <p key={r.id} className="text-sm">{r.txn_date} · {r.category} · {inr(r.amount)} {r.party || ""}</p>)}</section>
        ))}
        <section className="rounded-xl bg-white p-4 shadow"><h2 className="font-semibold">{t("customers")}</h2>
          {customers.data?.map((c: any) => <p key={c.id} className="text-sm">{c.name} — {inr(c.balance)}</p>)}
          <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); api.createCustomer(cust).then(() => qc.invalidateQueries({ queryKey: ["customers"] })); }}>
            <input className="rounded border px-2 py-1" placeholder={t("name")} value={cust.name} onChange={(e) => setCust({ ...cust, name: e.target.value })} />
            <button className="rounded bg-slate-800 px-3 py-1 text-white">{t("add")}</button>
          </form>
        </section>
      </div>
    </main>
  );
}
