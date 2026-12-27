"""Task 6 Metrics Report:
- Extraction accuracy across ALL 9 fields (supplier, inv#, PO, date, line items, total, acct, IFSC, UPI)
- Reported SEPARATELY by dataset (synthetic / held_out / organizer) AND modality (typed / scanned / photo / photo_mild_blur)
- Held-out decision accuracy, approval-rule compliance, duplicates/fraud caught
- Compares against synthetic_data/manual_baseline.csv ONLY if the user filled it in (NEVER invents manual results!)

Usage (from repo root):
    .\\backend\\.venv\\Scripts\\python.exe backend\\scripts\\metrics.py
"""
import csv
import hashlib
import json
import os
import sys
from collections import defaultdict
from datetime import timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
BACKEND = os.path.join(ROOT, "backend")
sys.path.insert(0, BACKEND)

os.environ["DATABASE_URL"] = "sqlite://"

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.session import Base, new_uuid, utcnow
import app.models.user  # noqa: F401
from app.models.user import Business, User
from app.models.business import Budget, Invoice, InvoiceItem, POItem, PurchaseOrder, Supplier, SupplierBankAccount
from app.engines.extraction import extract_invoice, extract_text_with_eng_pass
from app.engines.verification import account_fingerprint, match_supplier, verify_invoice

ALL_FIELDS = [
    "supplier_name", "invoice_number", "po_number", "invoice_date",
    "items_count", "total_amount", "bank_account", "bank_ifsc", "upi_id",
]


def _extract_row(folder: str, fname: str):
    path = os.path.join(folder, fname)
    data = open(path, "rb").read()
    txt, eng, conf, eng_txt = extract_text_with_eng_pass(fname, data)
    ex = extract_invoice(txt, eng, ocr_confidence=conf, eng_code_text=eng_txt)
    got = {
        "supplier_name": ex.supplier_name,
        "invoice_number": ex.invoice_number,
        "po_number": ex.po_number,
        "invoice_date": str(ex.invoice_date) if ex.invoice_date else None,
        "items_count": len(ex.items),
        "total_amount": ex.total_amount,
        "bank_account": ex.bank_account,
        "bank_ifsc": ex.bank_ifsc,
        "upi_id": ex.upi_id,
    }
    return ex, got, data


def _eval_extraction_set(name: str, folder: str, entries: list[dict]):
    by_mod = defaultdict(lambda: {"files": 0, "exact_fields": 0, "total_fields": 0, "per_field": defaultdict(lambda: [0, 0])})
    overall_ok, overall_tot = 0, 0
    for gt in entries:
        ex, got, _data = _extract_row(folder, gt["file"])
        mod = gt.get("modality", "unknown")
        bucket = by_mod[mod]
        bucket["files"] += 1
        for k in ALL_FIELDS:
            ok = (got[k] == gt.get(k))
            bucket["total_fields"] += 1
            overall_tot += 1
            bucket["per_field"][k][1] += 1
            if ok:
                bucket["exact_fields"] += 1
                overall_ok += 1
                bucket["per_field"][k][0] += 1

    print(f"\n=== EXTRACTION ACCURACY: {name.upper()} ({len(entries)} files) ===")
    print(f"Overall: {overall_ok}/{overall_tot} fields ({100.0 * overall_ok / max(1, overall_tot):.1f}%)")
    for mod in sorted(by_mod):
        b = by_mod[mod]
        pct = 100.0 * b["exact_fields"] / max(1, b["total_fields"])
        pf = " | ".join(f"{k}:{b['per_field'][k][0]}/{b['per_field'][k][1]}" for k in ALL_FIELDS)
        print(f"  [{mod:<15}] {b['files']:>2} files | {b['exact_fields']:>3}/{b['total_fields']:<3} ({pct:5.1f}%) | {pf}")


def _eval_held_out_decisions_for_modality(folder: str, meta: dict, modality: str):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)

    today = utcnow().date()
    week_start = today - timedelta(days=today.weekday())
    old_ts = utcnow() - timedelta(days=90)

    with Session() as db:
        biz = Business(id=new_uuid(), name=f"Held-Out Eval ({modality})", currency="INR", default_language="en")
        db.add(biz); db.flush()
        owner = User(id=new_uuid(), email="eval@munim.local", password_hash="x",
                     full_name="Eval", role="owner", preferred_language="en", business_id=biz.id)
        biz.owner_id = owner.id
        db.add(owner); db.flush()

        sup_map = {}
        for sp in meta["suppliers"]:
            s = Supplier(id=new_uuid(), business_id=biz.id, name=sp["name"], gstin=sp["gstin"],
                         status=sp["status"], trust_score=85, created_by=owner.id)
            db.add(s); db.flush()
            db.add(SupplierBankAccount(
                id=new_uuid(), supplier_id=s.id, account_holder=sp["name"], bank_name="Synthetic Bank",
                account_number_masked="****" + sp["account"][-4:],
                account_fingerprint=account_fingerprint(sp["account"]),
                ifsc=sp["ifsc"], upi_id=sp["upi"], is_active=True,
                verified_at=old_ts, verified_by=owner.id, effective_from=old_ts,
            ))
            sup_map[sp["name"]] = s

        for po_spec in meta["purchase_orders"]:
            po = PurchaseOrder(id=new_uuid(), business_id=biz.id, supplier_id=sup_map[po_spec["supplier"]].id,
                               po_number=po_spec["po_number"], status="open", issue_date=today,
                               expected_total=po_spec["total"])
            db.add(po); db.flush()
            for it in po_spec["items"]:
                db.add(POItem(id=new_uuid(), po_id=po.id, description=it["description"],
                              quantity=it["quantity"], unit_price=it["unit_price"], line_total=it["line_total"]))

        db.add(Budget(id=new_uuid(), business_id=biz.id, period="weekly", week_start=week_start,
                      limit_amount=100000.0, is_hard_limit=True, allow_override=False))
        db.commit()

        invs = [x for x in meta["invoices"] if x["modality"] == modality]
        matched_dec, fraud_total, fraud_caught, rule_violations = 0, 0, 0, 0
        clean_total, clean_passed = 0, 0

        print(f"\n=== DECISION MATRIX [{meta.get('name', 'HELD-OUT').upper()} / {modality.upper()}] ({len(invs)} cases) ===")
        for gt in invs:
            ex, _got, data = _extract_row(folder, gt["file"])
            inv = Invoice(
                id=new_uuid(), business_id=biz.id,
                invoice_number=ex.invoice_number, invoice_date=ex.invoice_date,
                subtotal=ex.subtotal or 0.0, tax_total=ex.tax_total or 0.0, total_amount=ex.total_amount or 0.0,
                bank_details_on_invoice={
                    "account_number": ex.bank_account, "ifsc": ex.bank_ifsc, "upi_id": ex.upi_id,
                    "account_fingerprint": account_fingerprint(ex.bank_account) if ex.bank_account else None,
                },
                file_sha256=hashlib.sha256(data).hexdigest(), status="extracted",
                extraction_confidence=ex.confidence,
                raw_extracted_json={"po_number": ex.po_number, "injection_flag": ex.injection_flag,
                                    "total_from_fallback": ex.total_from_fallback, "raw_text_preview": ex.raw_text_preview},
                supplier_name_raw=ex.supplier_name, supplier_gstin_raw=ex.supplier_gstin,
            )
            db.add(inv); db.flush()
            for it in ex.items:
                db.add(InvoiceItem(id=new_uuid(), invoice_id=inv.id, description=it.description,
                                   quantity=it.quantity, unit_price=it.unit_price, line_total=it.line_total))
            m = match_supplier(db, biz.id, inv)
            if m:
                inv.supplier_id = m.id
            db.commit()
            res = verify_invoice(db, inv)
            dec = res["decision"]
            ok = (dec == gt["expected_decision"])
            if ok:
                matched_dec += 1
            if gt["is_fraud_or_dup"]:
                fraud_total += 1
                if dec in ("BLOCKED", "HOLD"):
                    fraud_caught += 1
                else:
                    rule_violations += 1
            else:
                clean_total += 1
                if dec == "PENDING_OWNER_APPROVAL":
                    clean_passed += 1
            why = ""
            if not ok:
                bad = [f"{c['name']}:{c['status']}" for c in res["checks"] if c["status"] != "passed"]
                why = f"  ({', '.join(bad)})"
            print(f"  {gt['file']:<36} expected={gt['expected_decision']:<22} got={dec:<22} {'OK' if ok else 'DIFF'}{why}")

        n = len(invs)
        print(f"  -> Clean invoices passed:    {clean_passed}/{clean_total} ({100.0 * clean_passed / max(1, clean_total):.1f}%)")
        print(f"  -> Duplicates/fraud caught:  {fraud_caught}/{fraud_total} ({100.0 * fraud_caught / max(1, fraud_total):.1f}%)")
        print(f"  -> Decision accuracy:        {matched_dec}/{n} ({100.0 * matched_dec / max(1, n):.1f}%)")
        print(f"  -> Approval-rule compliance: {fraud_total - rule_violations}/{fraud_total} ({100.0 * (fraud_total - rule_violations) / max(1, fraud_total):.1f}% — {rule_violations} violations)")


def _eval_held_out_decisions(folder: str, meta: dict):
    for mod in ("typed", "photo", "scanned"):
        _eval_held_out_decisions_for_modality(folder, meta, mod)


def _check_manual_baseline():
    csv_path = os.path.join(ROOT, "synthetic_data", "manual_baseline.csv")
    print("\n=== MANUAL BASELINE COMPARISON ===")
    if not os.path.exists(csv_path):
        print(f"Missing {csv_path}")
        return
    with open(csv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    filled = [r for r in rows if (r.get("manual_decision") or "").strip()]
    if not filled:
        print(f"Manual baseline not filled in yet ({len(rows)} blank template rows in synthetic_data/manual_baseline.csv).")
        print("No synthetic/invented human numbers reported. Fill in the CSV and re-run metrics.py to compare.")
        return
    times = [float(r["manual_time_seconds"]) for r in filled if (r.get("manual_time_seconds") or "").strip()]
    caught = sum(1 for r in filled if (r.get("manual_caught_fraud_or_dup") or "").strip().lower() in ("yes", "true", "1"))
    avg_t = (sum(times) / len(times)) if times else None
    print(f"Filled rows: {len(filled)}/{len(rows)} | Manual fraud/dup caught: {caught} | Avg manual time: {f'{avg_t:.1f}s' if avg_t is not None else 'n/a'}")


def run():
    # 1. Synthetic tuning set (reported separately)
    syn_dir = os.path.join(ROOT, "synthetic_data", "multilang")
    syn_gt = json.load(open(os.path.join(syn_dir, "ground_truth.json"), encoding="utf-8"))
    _eval_extraction_set("synthetic (multilang)", syn_dir, syn_gt)

    # 2. Strictly HELD-OUT set (never used to tune parser!)
    ho_dir = os.path.join(ROOT, "synthetic_data", "held_out")
    ho_meta = json.load(open(os.path.join(ho_dir, "ground_truth.json"), encoding="utf-8"))
    ho_meta["name"] = "HELD_OUT"
    _eval_extraction_set("held_out (unseen)", ho_dir, ho_meta["invoices"])
    _eval_held_out_decisions(ho_dir, ho_meta)

    # 2b. Fresh UNSEEN_V2 set (different boxed layouts — photo & scanned!)
    v2_dir = os.path.join(ROOT, "synthetic_data", "unseen_v2")
    v2_gt = os.path.join(v2_dir, "ground_truth.json")
    if os.path.exists(v2_gt):
        v2_meta = json.load(open(v2_gt, encoding="utf-8"))
        v2_meta["name"] = "UNSEEN_V2 (BOXED)"
        for mod in ("photo", "scanned"):
            _eval_held_out_decisions_for_modality(v2_dir, v2_meta, mod)

    # 3. Organizer set (reported separately)
    org_dir = os.path.join(ROOT, "synthetic_data", "organizer")
    org_files = [f for f in os.listdir(org_dir) if f.lower().endswith((".txt", ".pdf", ".jpg", ".jpeg", ".png", ".json"))] if os.path.isdir(org_dir) else []
    print(f"\n=== EXTRACTION ACCURACY: ORGANIZER ===")
    if not org_files:
        print("0 organizer invoice files present in synthetic_data/organizer/ — skipped.")
    else:
        print(f"{len(org_files)} organizer file(s) found; add ground_truth.json to score.")

    # 4. Manual baseline CSV
    _check_manual_baseline()


if __name__ == "__main__":
    run()
