# Round 2 Demo Video Script (4 Minutes)

**Live App:** https://munim-ai-brown.vercel.app  
**API Docs:** https://munim-backend-production.up.railway.app/docs  
**Note:** Emphasize throughout that **all payments are SANDBOX / TEST MODE only — no real money moves**.

---

## 0:00 – 0:30 · Intro & Problem (RP-1)
- Introduce **Munim AI** — digital accountant & supplier payment-protection assistant for Indian kirana shops and MSMEs (Incursion 2027, RP-1).
- Key principle: *OCR/AI only reads data; deterministic Python code enforces duplicate, payee, bank/UPI, PO, and budget checks.*
- Show **language switch (`English` / `हिन्दी` / `मराठी`)** in the navbar.

## 0:30 – 1:15 · Dashboard & Books (Real Earnings)
- **Dashboard:** Toggle **Today / This week / This month (IST)**.
  - Point out the 6 cards: **Total sale**, **Total purchase** (paid supplier bills + cash purchases), **Shop expense**, **Profit from sale**, **Net earning** (`sale profit − shop expense`, formula + missing-profit count), and **Supplier dues** (all time).
  - Show the **Weekly budget** meter and **Pending approvals**.
- **Books:**
  - Add a **Sale** with required **Profit on this sale** (mention negative = loss, cannot exceed sale).
  - Switch to **Expense**: show 7 shop-running categories dropdown and warning *"Do not add supplier stock payments here."*
  - Switch to **Cash purchase**: show warning *"Do not add bills already paid in the app."*

## 1:15 – 2:00 · Saved-Once Supplier & Optional Multi-Item Order
- **Suppliers:** Show saved contact, mobile, GSTIN, bank account, IFSC, and UPI ID, verified once by the owner (`✓ Bank/UPI verified`).
- **Orders (Optional):** Create an order with multiple items (`+ Add item` — live auto total, **no PO number required**).

## 2:00 – 3:05 · Live Invoice Protection & Visible Auto-Pay
1. **Clean invoice (within auto-pay limit):** Upload → click **Run verification** → `"All checks passed"` → auto-redirects to Payment Center → **`AUTO-PAY - TEST MODE - no real money`** popup ticks all 8 steps → full IST receipt shown (zero second transaction!).
2. **Duplicate invoice:** Upload same invoice again (or photo/scan copy) → **`BLOCKED`** with link to original.
3. **Wrong amount / PO mismatch:** Upload PDF (e.g., `Invoice_11_Ganesh.pdf`) → header supplier, table items (`Besan 1kg × 30 @ 90`), and subtotal extracted cleanly → **`HOLD`** showing compared PO number(s) and exact expected-vs-invoice differences.
4. **Changed bank / UPI:** Upload altered bank/UPI invoice → **`HOLD`** (requires confirming phone call on saved number + explicit `saved_verified` vs `invoice_new` destination before approving).
5. **Over weekly budget:** Show that even a valid or `HOLD` invoice exceeding remaining weekly budget is stopped without authorized override.

## 3:05 – 3:40 · Payment Center, ONE Assistant & Audit Log
- **Payment Center:** Click **View receipt** on a paid transaction to replay the sandbox receipt anytime.
- **ONE Assistant:** Ask in Hindi/Marathi (text or mic): `"is week kitna kharch hua?"` / `"aaj ki kamai batao"` — same formula as Dashboard.
- **Audit Logs:** Show hash-chain status (`✓ valid`) and click **⬇ CSV** export.

## 3:40 – 4:00 · Wrap-up & Proof
- Mention **Analytics Cash-flow Twin** (counts both shop expenses and supplier payments as outflow).
- Mention verified tests (`75` backend pytest + `2` frontend Vitest passing) and fraud benchmark (`30/30` caught, `0` rule violations).
- Close with live URL + GitHub repo link: https://github.com/khalidansari2707-spec/Munim
