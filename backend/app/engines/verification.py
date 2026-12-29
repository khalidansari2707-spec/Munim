"""Deterministic verification pipeline. No LLM ever touches this module.

Decision aggregation:
  BLOCKED  -> duplicate, blocked supplier, receipt-only proof
  HOLD     -> unknown supplier, new/changed bank details
  REVIEW   -> PO/amount mismatch, budget exceeded (override allowed), tax issues
  PENDING_OWNER_APPROVAL -> all checks passed (still needs explicit owner action)
"""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.session import utcnow
from app.models.business import (
    Budget, Invoice, InvoiceItem, POItem, PurchaseOrder, Supplier,
    SupplierBankAccount, VerificationResult,
)

s = get_settings()


@dataclass
class CheckResult:
    name: str
    status: str  # passed|failed|warning
    severity: str  # low|medium|high|critical
    message: str
    details: dict = field(default_factory=dict)


def fingerprint(invoice: Invoice, items: list[InvoiceItem]) -> str:
    raw = "|".join([
        (invoice.supplier_name_raw or "").lower().strip(),
        str(invoice.invoice_number or ""),
        str(invoice.total_amount),
        str(invoice.invoice_date),
        ",".join(sorted(i.description.lower().strip() for i in items)),
    ])
    return hashlib.sha256(raw.encode()).hexdigest()


def account_fingerprint(account_number: str) -> str:
    return hashlib.sha256(re.sub(r"\D", "", account_number or "").encode()).hexdigest()


def _week_used(db: Session, business_id: str, week_start, exclude_payment_id: str | None = None) -> float:
    from app.models.business import Payment
    rows = db.scalars(
        select(Payment).where(Payment.business_id == business_id,
                               Payment.status.in_(["approved", "simulated_success"]))
    ).all()
    total = 0.0
    for p in rows:
        if exclude_payment_id and p.id == exclude_payment_id:
            continue
        when = p.decided_at
        if when and when.date() >= week_start:
            total += p.amount
    return round(total, 2)


def current_budget(db: Session, business_id: str) -> Budget | None:
    today = utcnow().date()
    week_start = today - timedelta(days=today.weekday())
    return db.scalar(select(Budget).where(Budget.business_id == business_id,
                                          Budget.week_start == week_start))


def budget_status(db: Session, business_id: str, exclude_payment_id: str | None = None) -> dict:
    b = current_budget(db, business_id)
    if not b:
        return {"configured": False, "limit": 0, "used": 0, "remaining": 0, "allow_override": False, "week_start": None}
    used = _week_used(db, business_id, b.week_start, exclude_payment_id=exclude_payment_id)
    return {"configured": True, "limit": b.limit_amount, "used": used,
            "remaining": round(b.limit_amount - used, 2),
            "allow_override": b.allow_override, "is_hard_limit": b.is_hard_limit,
            "week_start": str(b.week_start)}


def match_supplier(db: Session, business_id: str, invoice: Invoice) -> Supplier | None:
    if invoice.supplier_id:
        sup = db.get(Supplier, invoice.supplier_id)
        if sup and sup.business_id == business_id:
            return sup
    if invoice.supplier_gstin_raw:
        sup = db.scalar(select(Supplier).where(Supplier.business_id == business_id,
                                               Supplier.gstin == invoice.supplier_gstin_raw))
        if sup:
            return sup
    if invoice.supplier_name_raw:
        name = invoice.supplier_name_raw.lower().strip()
        for sup in db.scalars(select(Supplier).where(Supplier.business_id == business_id)).all():
            if sup.name.lower().strip() == name:
                return sup
        # fuzzy: token overlap
        toks = set(re.findall(r"[a-z]+", name))
        best, score = None, 0.0
        for sup in db.scalars(select(Supplier).where(Supplier.business_id == business_id)).all():
            stoks = set(re.findall(r"[a-z]+", sup.name.lower()))
            if not toks or not stoks:
                continue
            overlap = len(toks & stoks) / max(len(toks), len(stoks))
            if overlap > score:
                best, score = sup, overlap
        if score >= 0.6:
            return best
    return None


def verify_invoice(db: Session, invoice: Invoice) -> dict:
    """Run all checks, persist VerificationResults, set invoice status + return aggregates."""
    items = db.scalars(select(InvoiceItem).where(InvoiceItem.invoice_id == invoice.id)).all()
    results: list[CheckResult] = []
    decisions: list[str] = []  # BLOCKED / HOLD / REVIEW in severity order

    fp = fingerprint(invoice, items)
    invoice.content_fingerprint = fp

    # 1. Extraction sanity
    missing = [n for n, v in [("invoice number", invoice.invoice_number), ("supplier", invoice.supplier_name_raw or invoice.supplier_id),
                              ("date", invoice.invoice_date), ("total", invoice.total_amount or None)] if not v]
    if missing:
        results.append(CheckResult("extraction", "failed", "high", f"Missing required fields: {', '.join(missing)}. Please correct the invoice before approval.", {"missing": missing}))
        decisions.append("HOLD")
    else:
        results.append(CheckResult("extraction", "passed", "low", "Invoice fields look complete."))
    owner_corrected = bool((invoice.raw_extracted_json or {}).get("owner_corrected"))
    if invoice.extraction_confidence < 0.5 and not owner_corrected:
        results.append(CheckResult("extraction_confidence", "warning", "high",
                                   "Extraction confidence is low — please verify and correct the extracted fields against the document before approval.",
                                   {"confidence": invoice.extraction_confidence}))
        decisions.append("HOLD")
    if (invoice.raw_extracted_json or {}).get("total_from_fallback") and not owner_corrected:
        results.append(CheckResult("extraction_fallback", "warning", "high",
                                   "Total amount was guessed by fallback scan (no explicit Total label found). Held for owner verification.",
                                   {"total_from_fallback": True}))
        decisions.append("HOLD")
    if items:
        line_sum = round(sum(i.line_total for i in items), 2)
        tax_calc = round(sum(i.line_total * i.tax_rate / 100 for i in items), 2)
        if abs(line_sum - round(invoice.subtotal or line_sum, 2)) > 1.0 and invoice.subtotal:
            results.append(CheckResult("extraction", "warning", "high",
                                       f"Line items add up to ₹{line_sum:,.2f} but subtotal says ₹{invoice.subtotal:,.2f}.",
                                       {"line_sum": line_sum, "subtotal": invoice.subtotal}))
            decisions.append("REVIEW")
        if invoice.total_amount and not invoice.tax_total and invoice.subtotal and abs(invoice.subtotal - invoice.total_amount) > 1.0:
            results.append(CheckResult("extraction", "failed", "high",
                                       f"Subtotal (₹{invoice.subtotal:,.2f}) and total (₹{invoice.total_amount:,.2f}) disagree with no tax. Possible OCR digit error — held for owner review.",
                                       {"subtotal": invoice.subtotal, "total_amount": invoice.total_amount}))
            decisions.append("HOLD")
        if invoice.tax_total and abs(tax_calc - invoice.tax_total) > 1.0 and tax_calc > 0:
            results.append(CheckResult("tax", "warning", "medium",
                                       f"Tax on invoice (₹{invoice.tax_total:,.2f}) does not match item tax rates (computed ₹{tax_calc:,.2f}).",
                                       {"invoice_tax": invoice.tax_total, "computed_tax": tax_calc}))

    # Receipt-only proof: payment screenshot/text must NEVER count as paid
    raw_text = str((invoice.raw_extracted_json or {}).get("raw_text_preview", "")).lower()
    if "payment successful" in raw_text and "invoice" not in raw_text:
        results.append(CheckResult("contradiction", "failed", "critical",
                                   "This looks like a payment screenshot/receipt, not an invoice. A screenshot alone never marks anything as paid.",
                                   {"receipt_only": True}))
        decisions.append("BLOCKED")

    # Prompt injection in documents is untrusted data: flag and ignore
    if (invoice.raw_extracted_json or {}).get("injection_flag"):
        results.append(CheckResult("contradiction", "warning", "high",
                                   "The document contains text that tries to instruct the system (possible prompt injection). It was ignored and did not affect any decision.",
                                   {"injection_flag": True}))

    # 2. Supplier check
    supplier = match_supplier(db, invoice.business_id, invoice)
    if supplier and not invoice.supplier_id:
        invoice.supplier_id = supplier.id
    if not supplier:
        results.append(CheckResult("supplier", "failed", "high",
                                   f"Supplier '{invoice.supplier_name_raw or 'unknown'}' is not in your known suppliers. Held for owner review."))
        decisions.append("HOLD")
    elif supplier.status == "blocked":
        results.append(CheckResult("supplier", "failed", "critical", f"Supplier '{supplier.name}' is blocked. Do not pay."))
        decisions.append("BLOCKED")
    elif supplier.status != "known":
        results.append(CheckResult("supplier", "warning", "medium", f"Supplier '{supplier.name}' is new (not yet verified)."))
        decisions.append("HOLD")
    else:
        results.append(CheckResult("supplier", "passed", "low", f"Supplier '{supplier.name}' is a known, verified supplier."))

    # 3. Bank-detail & UPI check
    bank_on_inv = invoice.bank_details_on_invoice or {}
    inv_fp = bank_on_inv.get("account_fingerprint") or (account_fingerprint(bank_on_inv.get("account_number", "")) if bank_on_inv.get("account_number") else None)
    inv_upi = (bank_on_inv.get("upi_id") or "").strip().lower() or None
    if supplier:
        active = db.scalar(select(SupplierBankAccount).where(
            SupplierBankAccount.supplier_id == supplier.id, SupplierBankAccount.is_active.is_(True)))
        if not bank_on_inv.get("account_number") and not inv_fp and not inv_upi:
            results.append(CheckResult("bank", "warning", "high",
                                       "No bank account, IFSC, or UPI details found on this invoice. Held for owner confirmation before paying."))
            decisions.append("HOLD")
        elif not active:
            results.append(CheckResult("bank", "failed", "high",
                                       "This supplier has no verified bank account on record. Held until banking details are verified."))
            decisions.append("HOLD")
        elif active.verified_at is None:
            results.append(CheckResult("bank", "failed", "high",
                                       f"Saved bank/UPI details for '{supplier.name}' have NOT been verified by the owner yet. Verify them on the Suppliers page before paying."))
            decisions.append("HOLD")
        elif inv_fp and inv_fp != active.account_fingerprint:
            results.append(CheckResult("bank", "failed", "critical",
                                       "Bank details on this invoice do NOT match the supplier's registered account. Possible bank-change fraud — held for owner verification. Never auto-trust bank details printed on an invoice.",
                                       {"invoice_ifsc": bank_on_inv.get("ifsc"), "registered_ifsc": active.ifsc, "recently_changed": _recently_changed(db, active)}))
            decisions.append("HOLD")
        elif inv_fp and not bank_on_inv.get("ifsc"):
            results.append(CheckResult("bank", "warning", "high",
                                       "Bank account number is present but IFSC code is missing. Held for owner confirmation before paying.",
                                       {"missing": "ifsc"}))
            decisions.append("HOLD")
        else:
            if inv_fp:
                if _recently_changed(db, active):
                    results.append(CheckResult("bank", "warning", "high",
                                               "This supplier's bank account was changed recently. Please re-confirm with the supplier by phone before paying.",
                                               {"recently_changed": True}))
                    decisions.append("HOLD")
                else:
                    results.append(CheckResult("bank", "passed", "low", "Bank details on the invoice match the supplier's registered account."))

        # UPI verification: changed or unknown UPI ID must HOLD payment
        if inv_upi:
            reg_upi = (active.upi_id or "").strip().lower() if active else ""
            if not active or not reg_upi:
                results.append(CheckResult("upi", "failed", "high",
                                           f"UPI ID '{inv_upi}' on this invoice is NOT registered for supplier '{supplier.name}'. Held for owner verification.",
                                           {"invoice_upi_id": inv_upi, "registered_upi_id": None}))
                decisions.append("HOLD")
            elif inv_upi != reg_upi:
                results.append(CheckResult("upi", "failed", "critical",
                                           f"UPI ID '{inv_upi}' on this invoice does NOT match the supplier's registered UPI ID ('{reg_upi}'). Possible UPI diversion fraud — held for owner verification.",
                                           {"invoice_upi_id": inv_upi, "registered_upi_id": reg_upi}))
                decisions.append("HOLD")
            else:
                results.append(CheckResult("upi", "passed", "low",
                                           f"UPI ID '{inv_upi}' matches the supplier's registered UPI ID.",
                                           {"upi_id": inv_upi}))

    # 4. Duplicate check (never auto-BLOCK a genuine repeat order with new invoice # AND new PO)
    dup_target = None
    ambiguous_target = None
    def _po_key(inv_obj: Invoice) -> str:
        raw_po = ((inv_obj.raw_extracted_json or {}).get("po_number") or "").strip().upper()
        if raw_po:
            return raw_po
        if inv_obj.po_id:
            po_obj = db.get(PurchaseOrder, inv_obj.po_id)
            if po_obj and po_obj.po_number:
                return po_obj.po_number.strip().upper()
            return str(inv_obj.po_id)
        return ""

    inv_po_ref = _po_key(invoice)
    others = db.scalars(select(Invoice).where(Invoice.business_id == invoice.business_id, Invoice.id != invoice.id)).all()
    for o in others:
        if invoice.file_sha256 and o.file_sha256 == invoice.file_sha256:
            dup_target = o; break
        if invoice.supplier_id and o.supplier_id == invoice.supplier_id and invoice.invoice_number and o.invoice_number == invoice.invoice_number:
            dup_target = o; break
        if (fp and o.content_fingerprint == fp and invoice.invoice_date and o.invoice_date
                and abs((invoice.invoice_date - o.invoice_date).days) <= 30
                and abs((invoice.total_amount or 0) - (o.total_amount or 0)) <= 1):
            dup_target = o; break
        # Similar amount + same supplier + date within 7 days
        if (invoice.supplier_id and o.supplier_id == invoice.supplier_id
                and invoice.invoice_date and o.invoice_date
                and abs((invoice.invoice_date - o.invoice_date).days) <= 7
                and abs((invoice.total_amount or 0) - (o.total_amount or 0)) <= 1):
            o_po_ref = _po_key(o)
            distinct_inv = bool(invoice.invoice_number and o.invoice_number and invoice.invoice_number != o.invoice_number)
            distinct_po = bool(inv_po_ref and o_po_ref and inv_po_ref != o_po_ref)
            if distinct_inv and distinct_po:
                # Genuine repeat order: new invoice number AND new PO -> do NOT block or hold
                continue
            ambiguous_target = o
    if dup_target:
        results.append(CheckResult("duplicate", "failed", "critical",
                                   f"Duplicate! This matches invoice '{dup_target.invoice_number or dup_target.id}' already in your system. Payment blocked.",
                                   {"original_invoice_id": dup_target.id, "original_invoice_number": dup_target.invoice_number}))
        decisions.append("BLOCKED")
    elif ambiguous_target:
        results.append(CheckResult("duplicate", "warning", "high",
                                   f"Possible duplicate of invoice '{ambiguous_target.invoice_number or ambiguous_target.id}' (same supplier, amount, and date within 7 days without distinct invoice # and PO). Held for owner review.",
                                   {"possible_original_id": ambiguous_target.id, "possible_original_number": ambiguous_target.invoice_number}))
        decisions.append("HOLD")
    else:
        results.append(CheckResult("duplicate", "passed", "low", "No duplicate invoice found (file, number, amount/date and content checks)."))

    # 5. Order match (invoices need NO PO number — compare with supplier's open orders!)
    def _diff_against_order(po_obj: PurchaseOrder) -> list[dict]:
        po_items = db.scalars(select(POItem).where(POItem.po_id == po_obj.id)).all()
        po_by_desc = {i.description.lower().strip(): i for i in po_items}
        d_list: list[dict] = []
        for it in items:
            p = po_by_desc.get(it.description.lower().strip())
            if not p:
                d_list.append({"item": it.description, "issue": "not_on_order", "invoice": it.line_total})
                continue
            if abs(it.quantity - p.quantity) > s.qty_tolerance:
                d_list.append({"item": it.description, "issue": "quantity_mismatch", "po_qty": p.quantity, "invoice_qty": it.quantity})
            tol = max(1.0, abs(p.unit_price) * s.price_tolerance_pct / 100)
            if abs(it.unit_price - p.unit_price) > tol:
                d_list.append({"item": it.description, "issue": "price_mismatch", "po_unit_price": p.unit_price, "invoice_unit_price": it.unit_price})
        for p in po_items:
            if p.description.lower().strip() not in {i.description.lower().strip() for i in items}:
                d_list.append({"item": p.description, "issue": "missing_on_invoice", "po": p.line_total})
        if po_obj.expected_total and abs(invoice.total_amount - po_obj.expected_total) > max(1.0, abs(po_obj.expected_total) * s.price_tolerance_pct / 100):
            if not d_list:
                d_list.append({"item": "Order total", "issue": "total_mismatch", "po": po_obj.expected_total, "invoice": invoice.total_amount})
        return d_list

    po = None
    raw_po_num = ((invoice.raw_extracted_json or {}).get("po_number") or "").strip()
    if invoice.po_id:
        po = db.get(PurchaseOrder, invoice.po_id)
        if po and po.business_id != invoice.business_id:
            po = None
    if not po and raw_po_num:
        po = db.scalar(select(PurchaseOrder).where(
            PurchaseOrder.business_id == invoice.business_id,
            PurchaseOrder.po_number == raw_po_num,
        ))
    diffs: list[dict] = []
    if po:
        invoice.po_id = po.id
        diffs = _diff_against_order(po)
        if diffs:
            results.append(CheckResult("po_match", "failed", "high",
                                       f"Invoice does not match the open order: {len(diffs)} difference(s). Review expected vs invoice values below.",
                                       {"po_number": po.po_number, "diffs": diffs, "po_total": po.expected_total, "invoice_total": invoice.total_amount}))
            decisions.append("HOLD")
        else:
            results.append(CheckResult("po_match", "passed", "low", "Invoice matches the open order line by line.", {"po_number": po.po_number}))
    elif raw_po_num:
        results.append(CheckResult("po_match", "failed", "high",
                                   f"Order reference '{raw_po_num}' was NOT found in your open orders. Held for owner review.",
                                   {"po_number": raw_po_num}))
        decisions.append("HOLD")
    elif supplier:
        open_orders = db.scalars(select(PurchaseOrder).where(
            PurchaseOrder.business_id == invoice.business_id,
            PurchaseOrder.supplier_id == supplier.id,
            PurchaseOrder.status == "open",
        )).all()
        if not open_orders:
            results.append(CheckResult("po_match", "warning", "high",
                                       f"No open order found for '{supplier.name}'. Review and Approve or Reject."))
            decisions.append("HOLD")
        else:
            scored = [(o, _diff_against_order(o)) for o in open_orders]
            full_matches = [o for o, d_list in scored if not d_list]
            if len(full_matches) == 1:
                matched_po = full_matches[0]
                invoice.po_id = matched_po.id
                results.append(CheckResult("po_match", "passed", "low",
                                           f"Invoice fully matches 1 open order for '{supplier.name}' (₹{matched_po.expected_total:,.2f}).",
                                           {"po_number": matched_po.po_number}))
            elif len(full_matches) > 1:
                match_list = []
                for o in full_matches:
                    o_items = db.scalars(select(POItem).where(POItem.po_id == o.id)).all()
                    match_list.append({
                        "id": o.id,
                        "po_number": o.po_number,
                        "expected_total": o.expected_total,
                        "issue_date": str(o.issue_date) if o.issue_date else None,
                        "items": [{"description": i.description, "quantity": i.quantity, "unit_price": i.unit_price, "line_total": i.line_total} for i in o_items],
                    })
                po_nums_str = ", ".join(o.po_number for o in full_matches)
                results.append(CheckResult("po_match", "warning", "high",
                                           f"{len(full_matches)} open orders match this invoice for '{supplier.name}' ({po_nums_str}). Choose which order to close and Approve, or Reject.",
                                           {"matching_order_count": len(full_matches), "matching_orders": match_list}))
                decisions.append("HOLD")
            else:
                # 0 exact matches: show expected vs invoice values from ALL open orders compared (never auto-match!)
                compared_orders = [
                    {
                        "po_id": o.id,
                        "po_number": o.po_number,
                        "expected_total": o.expected_total,
                        "diffs": d_list,
                    }
                    for o, d_list in scored
                ]
                best_po, best_diffs = min(scored, key=lambda pair: len(pair[1]))
                diffs = best_diffs
                all_po_nums = ", ".join(o.po_number for o, _ in scored)
                diff_summary = "; ".join(
                    f"{d.get('item')}: {d.get('issue')}"
                    + (f" (expected ₹{d['po_unit_price']}, invoice ₹{d['invoice_unit_price']})" if "po_unit_price" in d else "")
                    + (f" (expected qty {d['po_qty']}, invoice qty {d['invoice_qty']})" if "po_qty" in d else "")
                    + (f" (expected ₹{d['po']}, invoice ₹{d['invoice']})" if "po" in d and "invoice" in d else "")
                    for d in best_diffs
                )
                results.append(CheckResult("po_match", "failed", "high",
                                           f"Invoice does not match any open order for '{supplier.name}'. Compared PO(s): {all_po_nums}. Closest PO '{best_po.po_number}' (₹{best_po.expected_total:,.2f}) has {len(best_diffs)} difference(s): {diff_summary}.",
                                           {
                                               "po_number": best_po.po_number,
                                               "diffs": best_diffs,
                                               "po_total": best_po.expected_total,
                                               "invoice_total": invoice.total_amount,
                                               "compared_orders": compared_orders,
                                           }))
                decisions.append("HOLD")
    else:
        results.append(CheckResult("po_match", "warning", "high",
                                   "No supplier or open order matched. Review and Approve or Reject."))
        decisions.append("HOLD")

    # 6. Budget check (recorded for visibility, ONLY overrides decision for otherwise payable invoices!)
    budget_decision = None
    bs = budget_status(db, invoice.business_id)
    if bs["configured"]:
        remaining = bs["remaining"]
        if invoice.total_amount > remaining:
            msg = (f"Weekly budget exceeded: used ₹{bs['used']:,.2f} of ₹{bs['limit']:,.2f}, remaining ₹{remaining:,.2f}. "
                   f"This invoice is ₹{invoice.total_amount:,.2f} — exceeds by ₹{invoice.total_amount - remaining:,.2f}.")
            hard_block = not bs["allow_override"]
            results.append(CheckResult("budget", "failed", "critical" if hard_block else "high", msg,
                                       {"used": bs["used"], "limit": bs["limit"], "remaining": remaining,
                                        "invoice_total": invoice.total_amount, "allow_override": bs["allow_override"]}))
            budget_decision = "BLOCKED" if hard_block else "REVIEW"
        else:
            results.append(CheckResult("budget", "passed", "low",
                                       f"Within weekly budget: ₹{remaining:,.2f} remaining of ₹{bs['limit']:,.2f}.",
                                       {"used": bs["used"], "remaining": remaining}))
    else:
        results.append(CheckResult("budget", "warning", "medium", "No weekly budget configured. Set one in Budgets to enable hard enforcement."))

    # 8. Contradiction (CONTRALIT basics)
    if invoice.invoice_date and invoice.due_date and invoice.due_date < invoice.invoice_date:
        results.append(CheckResult("contradiction", "warning", "medium", "Due date is before the invoice date — dates are inconsistent."))
    if supplier and invoice.supplier_gstin_raw and supplier.gstin and invoice.supplier_gstin_raw != supplier.gstin:
        results.append(CheckResult("contradiction", "warning", "high",
                                   "GSTIN on the invoice does not match the supplier's registered GSTIN.",
                                   {"invoice_gstin": invoice.supplier_gstin_raw, "registered_gstin": supplier.gstin}))

    # Aggregation (SYNAPSETRIAGE: deterministic priority!)
    # Fraud, mismatch, and duplicate results ALWAYS take priority over weekly budget.
    # Weekly budget stops only otherwise-payable invoices.
    if "BLOCKED" in decisions:
        decision, risk = "BLOCKED", "CRITICAL"
    elif "HOLD" in decisions:
        decision, risk = "HOLD", "HIGH"
    elif "REVIEW" in decisions or any(r.status == "failed" and r.name != "budget" for r in results):
        decision, risk = "REVIEW", "HIGH" if any(r.severity == "high" and r.name != "budget" for r in results) else "MEDIUM"
    elif budget_decision == "BLOCKED":
        decision, risk = "BLOCKED", "CRITICAL"
    elif budget_decision == "REVIEW":
        decision, risk = "REVIEW", "HIGH"
    elif any(r.status == "warning" for r in results):
        decision, risk = "PENDING_OWNER_APPROVAL", "MEDIUM"
    else:
        decision, risk = "PENDING_OWNER_APPROVAL", "LOW"

    # Extraction failures or low OCR confidence must never silently pass: hold for owner review
    if any((r.name == "extraction" and r.status == "failed") or r.name == "extraction_confidence" for r in results):
        if decision == "PENDING_OWNER_APPROVAL":
            decision, risk = "HOLD", "HIGH"

    status_map = {"BLOCKED": "blocked", "HOLD": "on_hold", "REVIEW": "pending_approval", "PENDING_OWNER_APPROVAL": "pending_approval"}
    invoice.status = status_map[decision]

    # persist (replace previous verification run)
    db.query(VerificationResult).filter(VerificationResult.invoice_id == invoice.id).delete()
    for r in results:
        db.add(VerificationResult(invoice_id=invoice.id, check_name=r.name, status=r.status,
                                  severity=r.severity, details=r.details, plain_language_message=r.message))
    db.flush()
    return {
        "decision": decision, "risk_level": risk, "invoice_status": invoice.status,
        "checks": [{"name": r.name, "status": r.status, "severity": r.severity, "message": r.message, "details": r.details} for r in results],
        "budget_status": bs,
        "po_number": po.po_number if po else None,
        "po_diffs": diffs,
    }


def _recently_changed(db: Session, bank: SupplierBankAccount) -> bool:
    """True only when this account REPLACED a previous one recently.
    A first owner-verified account is not a suspicious 'change'."""
    ref = bank.effective_from or bank.created_at
    if not ref:
        return False
    if ref.tzinfo is None:
        from datetime import timezone as _tz
        ref = ref.replace(tzinfo=_tz.utc)
    if (utcnow() - ref).days > s.bank_recent_change_days:
        return False
    has_previous = db.scalar(select(SupplierBankAccount).where(
        SupplierBankAccount.supplier_id == bank.supplier_id,
        SupplierBankAccount.id != bank.id)) is not None
    return has_previous
