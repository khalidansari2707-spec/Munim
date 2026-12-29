import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

export interface ReceiptTxn {
  id?: string;
  payment_id?: string;
  invoice_id?: string;
  invoice_number?: string | null;
  supplier_name?: string | null;
  sandbox_txn_id: string;
  status?: string;
  amount: number;
  simulated_at?: string | null;
  auto_paid?: boolean;
  destination?: {
    source?: string;
    label?: string;
    account_number_masked?: string | null;
    ifsc?: string | null;
    upi_id?: string | null;
  } | null;
}

const STEP_KEYS = [
  "ap_step_supplier",
  "ap_step_order",
  "ap_step_duplicate",
  "ap_step_bank_upi",
  "ap_step_budget",
  "ap_step_limit",
  "ap_step_paying",
  "ap_step_paid",
] as const;

const formatInr = (n: number) =>
  "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });

export function formatIstTime(iso?: string | null): string {
  if (!iso) return "—";
  const normalized = /[zZ]|[+-]\d{2}:\d{2}$/.test(iso) ? iso : `${iso}Z`;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return iso;
  try {
    return (
      d.toLocaleString("en-IN", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: true,
      }) + " IST"
    );
  } catch {
    return iso.slice(0, 19).replace("T", " ");
  }
}

interface Props {
  txn: ReceiptTxn;
  onClose: () => void;
  /** Interval in ms between step ticks (default 280ms). */
  stepDelayMs?: number;
}

/**
 * Strictly read-only display of a sandbox payment already executed by the backend.
 * Never calls /simulate or creates any transaction.
 */
export default function AutoPayReceiptModal({ txn, onClose, stepDelayMs = 280 }: Props) {
  const { t } = useTranslation();
  const [completed, setCompleted] = useState(0);
  const [runId, setRunId] = useState(0);

  const isAuto = Boolean(txn.auto_paid ?? txn.sandbox_txn_id?.startsWith("SBX-AUTO-"));
  const steps = isAuto
    ? STEP_KEYS
    : (STEP_KEYS.filter((k) => k !== "ap_step_limit") as readonly string[]);
  const done = completed >= steps.length;

  useEffect(() => {
    setCompleted(0);
    let idx = 0;
    const timer = window.setInterval(() => {
      idx += 1;
      setCompleted(idx);
      if (idx >= steps.length) window.clearInterval(timer);
    }, stepDelayMs);
    return () => window.clearInterval(timer);
  }, [runId, steps.length, stepDelayMs, txn.sandbox_txn_id]);

  const acct = txn.destination?.account_number_masked;
  const ifsc = txn.destination?.ifsc;
  const upi = txn.destination?.upi_id;
  const maskedTarget = [acct, ifsc, upi].filter(Boolean).join(" · ") || "—";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("autopay_banner")}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-3 sm:p-4"
    >
      <div className="max-h-[92vh] w-full max-w-md overflow-y-auto rounded-2xl bg-white p-4 sm:p-6 shadow-2xl">
        <div
          className="rounded-xl border-2 border-amber-500 bg-amber-100 px-3 py-2 text-center text-xs sm:text-sm font-extrabold tracking-wide text-amber-950"
          data-testid="autopay-banner"
        >
          ⚠ {t("autopay_banner")}
        </div>

        <p className="mt-2 text-center text-xs text-slate-500">
          {t("autopay_readonly_note")}
        </p>

        {/* Step-by-step animated checklist */}
        <ol className="mt-4 space-y-2" aria-label="Payment checks progress">
          {steps.map((key, i) => {
            const isTicked = i < completed;
            const isActive = i === completed && !done;
            return (
              <li
                key={key}
                data-testid={`ap-step-${i}`}
                className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-all ${
                  isTicked
                    ? "bg-emerald-50 text-emerald-900 font-semibold"
                    : isActive
                    ? "bg-blue-50 text-blue-900 font-medium"
                    : "bg-slate-50 text-slate-400"
                }`}
              >
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs">
                  {isTicked ? "✅" : isActive ? "⏳" : "○"}
                </span>
                <span>{t(key)}</span>
              </li>
            );
          })}
        </ol>

        {/* Receipt card (shown once all steps tick) */}
        {done && (
          <div
            data-testid="autopay-receipt"
            className="mt-4 rounded-xl border border-emerald-300 bg-emerald-50/70 p-4 text-sm"
          >
            <div className="mb-2 flex items-center justify-between gap-2">
              <h3 className="font-extrabold text-emerald-950">🧾 {t("receipt_title")}</h3>
              <span className="rounded-full bg-emerald-700 px-2 py-0.5 text-[10px] font-bold text-white">
                {isAuto ? t("auto_paid_badge") : t("manual_paid_badge")}
              </span>
            </div>
            <dl className="space-y-1.5 text-xs sm:text-sm">
              <div className="flex justify-between gap-2">
                <dt className="text-slate-600">{t("supplier")}</dt>
                <dd className="text-right font-semibold text-slate-900">{txn.supplier_name || "—"}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-600">{t("invoice_number")}</dt>
                <dd className="text-right font-semibold text-slate-900">{txn.invoice_number || "—"}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-slate-600">{t("amount")}</dt>
                <dd className="text-right text-base font-extrabold text-emerald-800">{formatInr(txn.amount)}</dd>
              </div>
              <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-2">
                <dt className="text-slate-600">{t("receipt_account_upi")}</dt>
                <dd className="sm:text-right font-mono text-xs text-slate-900 break-all">{maskedTarget}</dd>
              </div>
              <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-2">
                <dt className="text-slate-600">{t("receipt_txn_id")}</dt>
                <dd className="sm:text-right font-mono text-xs font-semibold text-slate-900 break-all">{txn.sandbox_txn_id}</dd>
              </div>
              <div className="flex flex-col sm:flex-row sm:justify-between gap-0.5 sm:gap-2">
                <dt className="text-slate-600">{t("receipt_time")}</dt>
                <dd className="sm:text-right text-xs text-slate-800">{formatIstTime(txn.simulated_at)}</dd>
              </div>
            </dl>
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          {done && (
            <button
              type="button"
              className="flex-1 rounded-xl border px-4 py-2.5 text-sm font-semibold text-slate-700 hover:bg-slate-50"
              onClick={() => setRunId((n) => n + 1)}
            >
              🔄 {t("replay_steps")}
            </button>
          )}
          <button
            type="button"
            className="flex-1 rounded-xl bg-slate-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800"
            onClick={onClose}
          >
            {t("close")}
          </button>
        </div>
      </div>
    </div>
  );
}
