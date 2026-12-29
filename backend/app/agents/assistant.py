"""ONE assistant + NEXUS intents + KAI numbers (deterministic, rule-based).

LLMClient: provider-agnostic interface. With no LLM_API_KEY the app runs in
rule_based mode (regex intents over real DB numbers) and works fully offline.
Financial/payment actions are never executed from chat text alone — the
assistant only explains and links to the confirmation UI.
"""
import re
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines import audit as audit_engine
from app.engines.earnings import earnings_summary
from app.engines.verification import budget_status
from app.models.business import Invoice, Payment, Supplier, VerificationResult


def llm_mode() -> str:
    from app.config import get_settings
    s = get_settings()
    return f"{s.llm_provider} (configured)" if s.llm_api_key else "rule_based (offline, no LLM key)"


def _detect_period(t: str) -> str:
    if any(k in t for k in ["today", "aaj", "आज"]):
        return "today"
    if any(k in t for k in ["this week", "is week", "is hafte", "is hafty", "आठवड", "हफ्त", "हफ़्त"]):
        return "week"
    if any(k in t for k in ["this month", "is mahine", "mahina", "महीन", "महिन्", "महिन"]):
        return "month"
    return "all"


def answer(db: Session, business_id: str, text: str, lang: str = "en") -> dict:
    t = text.lower()
    intent, reply, actions = "help", "", []
    bs = budget_status(db, business_id)

    inv_match = re.search(r"\b([A-Za-z]{2,}-?[A-Za-z]?\d+)\b", text)
    explain_words = ["kyun", "kyon", "why", "hold", "block", "रुका", "रोक", "थांब", "explain", "samjhao", "बताओ", "सांग"]
    if inv_match and any(w in t for w in explain_words + ["invoice", "bill", "पावती"]):
        num = inv_match.group(1).upper()
        inv = db.scalar(select(Invoice).where(Invoice.business_id == business_id,
                                              Invoice.invoice_number == num))
        if inv:
            intent = "explain_invoice"
            checks = db.scalars(select(VerificationResult).where(VerificationResult.invoice_id == inv.id)).all()
            bad = [c for c in checks if c.status in ("failed", "warning")]
            lines = [f"Invoice {inv.invoice_number}: ₹{inv.total_amount:,.0f}, status {inv.status}."]
            for c in bad:
                lines.append(f"• [{c.check_name}] {c.plain_language_message}")
            if not bad:
                lines.append("Saare checks pass hain — sirf aapki manzoori bachi hai (Payment Center mein).")
            lines.append("Koi payment is chat se approve nahi hoti — invoice kholkar wahan confirm karein.")
            reply = "\n".join(lines)
            actions = [{"label": f"Open {inv.invoice_number}", "path": f"/invoices/{inv.id}"}]
            return {"intent": intent, "reply": reply, "actions": actions, "mode": llm_mode(), "language": lang}
        reply = f"Invoice '{num}' system mein nahi mila. Invoices page par number check karein." if lang == "hi" else f"Invoice '{num}' not found. Check the number on the Invoices page."
        return {"intent": "explain_invoice", "reply": reply, "actions": [{"label": "Open Invoices", "path": "/invoices"}], "mode": llm_mode(), "language": lang}

    if any(k in t for k in ["budget", "kharch", "खर्च", "बजेट", "बजेट", "खर्चा"]):
        intent = "weekly_budget"
        if bs["configured"]:
            reply = (f"Is hafte ka budget: ₹{bs['limit']:,.0f}. Kharch hua: ₹{bs['used']:,.0f}. "
                     f"Bacha hua: ₹{bs['remaining']:,.0f}." if lang == "hi" else
                     f"या आठवड्याचे बजेट: ₹{bs['limit']:,.0f}. खर्च: ₹{bs['used']:,.0f}. शिल्लक: ₹{bs['remaining']:,.0f}." if lang == "mr" else
                     f"This week's budget: ₹{bs['limit']:,.0f} limit, ₹{bs['used']:,.0f} used, ₹{bs['remaining']:,.0f} remaining.")
        else:
            reply = "Abhi weekly budget set nahi hai. Budgets page se ₹30,000 jaisa limit set karein." if lang == "hi" else "No weekly budget is configured yet. Set one on the Budgets page."
        actions = [{"label": "Open Budgets", "path": "/budgets"}]
    elif any(k in t for k in ["pending", "approval", "approve", "pratiksha", "मंजूरी", "मंजुरी", "pending approvals"]):
        n = db.scalar(select(func.count()).select_from(Payment).where(Payment.business_id == business_id, Payment.status == "pending_approval")) or 0
        intent = "pending_approvals"
        reply = (f"{n} payment(s) aapki manzoori ka intezaar kar rahe hain." if lang == "hi" else
                 f"{n} देयके तुमच्या मंजुरीसाठी प्रलंबित आहेत." if lang == "mr" else
                 f"{n} payment(s) are waiting for your approval.")
        actions = [{"label": "Open Payment Center", "path": "/payments"}]
    elif any(k in t for k in ["supplier", "dues", "dena", "देणे", "येणे", "उधारी"]):
        sups = db.scalars(select(Supplier).where(Supplier.business_id == business_id)).all()
        intent = "supplier_dues"
        dues = db.execute(select(Invoice.supplier_id, func.sum(Invoice.total_amount)).where(
            Invoice.business_id == business_id, Invoice.status.in_(["pending_approval", "approved", "on_hold"]))
            .group_by(Invoice.supplier_id)).all()
        by_id = {s.id: s.name for s in sups}
        lines = [f"{by_id.get(sid, 'Unknown supplier')}: ₹{amt:,.0f}" for sid, amt in dues if amt]
        reply = ("Supplier dues:\n" + "\n".join(lines)) if lines else "Koi supplier dues pending nahi hain." if lang == "hi" else ("कोणतीही supplier देणी प्रलंबित नाहीत." if lang == "mr" else "No pending supplier dues.")
        actions = [{"label": "Open Suppliers", "path": "/suppliers"}]
    elif any(k in t for k in ["invoice", "check", "bill", "पावती", "बिल"]):
        invs = db.scalars(select(Invoice).where(Invoice.business_id == business_id).order_by(Invoice.created_at.desc()).limit(3)).all()
        intent = "invoice_status"
        reply = "Recent invoices:\n" + "\n".join(
            f"{i.invoice_number or i.id[:8]} — ₹{i.total_amount:,.0f} — {i.status}" for i in invs) if invs else "Abhi koi invoice upload nahi hua." if lang == "hi" else "No invoices uploaded yet — upload one from the Invoices page."
        actions = [{"label": "Open Invoices", "path": "/invoices"}]
    elif any(k in t for k in ["sales", "sale", "revenue", "profit", "earning", "earnings", "kamai", "कमाई", "उत्पन्न", "नफा", "विक्री", "बिक्री"]):
        period = _detect_period(t)
        es = earnings_summary(db, business_id, period=period)
        intent = "sales_profit"
        miss_note_en = f" ({es['sales_without_profit_count']} sale(s) have no profit entered.)" if es["sales_without_profit_count"] else ""
        miss_note_hi = f" ({es['sales_without_profit_count']} bikri mein profit darj nahi hai.)" if es["sales_without_profit_count"] else ""
        miss_note_mr = f" ({es['sales_without_profit_count']} विक्रीत नफा नोंदवलेला नाही.)" if es["sales_without_profit_count"] else ""
        period_lbl = {"today": "Today (IST)", "week": "This week (IST)", "month": "This month (IST)", "all": "All time"}[period]
        if lang == "hi":
            reply = (f"{period_lbl} — Kul bikri: ₹{es['total_sales']:,.2f}. "
                     f"Bikri se profit: ₹{es['total_sale_profit']:,.2f}. "
                     f"Dukaan kharch: ₹{es['total_expenses']:,.2f}. "
                     f"Net earning: ₹{es['net_earning']:,.2f}.{miss_note_hi}")
        elif lang == "mr":
            reply = (f"{period_lbl} — एकूण विक्री: ₹{es['total_sales']:,.2f}. "
                     f"विक्रीतून नफा: ₹{es['total_sale_profit']:,.2f}. "
                     f"दुकान खर्च: ₹{es['total_expenses']:,.2f}. "
                     f"निव्वळ कमाई: ₹{es['net_earning']:,.2f}.{miss_note_mr}")
        else:
            reply = (f"{period_lbl} — Total sale: ₹{es['total_sales']:,.2f}. "
                     f"Profit from sales: ₹{es['total_sale_profit']:,.2f}. "
                     f"Shop expenses: ₹{es['total_expenses']:,.2f}. "
                     f"Net earning: ₹{es['net_earning']:,.2f}.{miss_note_en}")
        actions = [{"label": "Open Analytics", "path": "/analytics"}]
    elif any(k in t for k in ["hello", "hi", "namaste", "नमस्कार", "नमस्ते"]):
        intent = "greeting"
        reply = "Namaste! Main ONE hoon, aapka digital munim. Poochhein: 'is week kitna kharch hua?', 'pending approvals dikhao', 'supplier dues batao'." if lang == "hi" else "Namaskar! I am ONE, your digital munim. Ask me about weekly budget, pending approvals, supplier dues or invoices."
    else:
        reply = ("Main ye kar sakta hoon: is week ka kharch/budget batao, pending approvals dikhao, "
                 "supplier dues batao, recent invoices batao. Koi payment sirf is chat se approve nahi hoti — confirmation Payment Center mein hota hai.")
    return {"intent": intent, "reply": reply, "actions": actions, "mode": llm_mode(), "language": lang}


def handle(db: Session, business_id: str, actor: str, text: str, lang: str = "en") -> dict:
    out = answer(db, business_id, text, lang)
    audit_engine.log(db, business_id, actor, "assistant.message",
                     f"ONE answered intent={out['intent']} ({lang}).", "assistant", None,
                     {"message_preview": re.sub(r"\d{6,}", "XXXXXX", text)[:120]})
    db.commit()
    return out
