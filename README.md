# MUNIM AI — Your Intelligent Digital Accountant

**Incursion 2027 · Problem Statement RP-1**

AI-powered digital accountant and supplier payment-protection assistant for Indian small businesses (kirana shops, retailers, wholesalers, MSMEs). Reads English, Hindi, and Marathi invoices (text, scanned PDF, photo), verifies them with deterministic rules, tracks real earnings, and executes only **owner-authorized sandbox** payments. **No real money moves, ever.**

---

## Live Demo & Links

| Resource | Link |
|---|---|
| **Live Web App (Frontend — Vercel)** | https://munim-ai-brown.vercel.app *(alias: https://munim-ai-quantum-minds.vercel.app)* |
| **Live Backend API (Railway)** | https://munim-backend-production.up.railway.app |
| **Interactive API Docs (Swagger)** | https://munim-backend-production.up.railway.app/docs |
| **API Health Check** | https://munim-backend-production.up.railway.app/health |
| **Demo Video (3–5 min)** | https://drive.google.com/file/d/1YPY9-iyoFQZSI4m1EWhzxtKU0aXx06Gk/view?usp=drivesdk |
| **Demo Script (Video Walkthrough)** | [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |

> **Trying the Live App:** The deployed PostgreSQL database starts clean — click **Register** on the live app to create your own shop owner account in 10 seconds (isolated per business). For pre-seeded local demo data, see [Demo Credentials](#demo-credentials-local) below.

---

## Key Features

- **Multilingual Invoice Reading (`en` / `hi` / `mr`):** Typed TXT/PDF, scanned multi-page PDF, and JPG/PNG photos via PyMuPDF + Tesseract OCR (`eng+hin+mar`), Devanagari digit normalization (`०-९` → `0-9`), and an isolated `eng`-only pass for ASCII code fields (`INV`, `PO`, account, IFSC, UPI).
- **Header & Table PDF Parsing:** Reads supplier names directly from invoice headers (no `Supplier:` label needed), parses vertical cell-per-line PDF tables (`Item / Qty / Unit Price / Amount`, never treating `Total` as an item), and derives `subtotal` from item sums when no tax/subtotal is printed.
- **UPI & Bank Fraud Protection:** Saved-once suppliers with versioned bank accounts and strict UPI syntax validation (emails with `.` after `@` are rejected). Changed or unknown bank/UPI details force **`HOLD`** and require a second confirmation that the owner called the supplier on their saved number, with explicit payment destination (`saved_verified` default vs `invoice_new`) shown before paying and logged.
- **Deterministic Verification Priority:**
  1. `BLOCKED` — duplicate (file hash, invoice number, cross-modality photo/scan), blocked supplier, or receipt-only screenshot.
  2. `HOLD` — unknown/unverified supplier, bank/UPI mismatch, PO mismatch/missing/multiple, low OCR confidence, missing required fields, or fallback total.
  3. Weekly `budget` — hard limit enforced consistently across `verify`, `approve`, `simulate` (VERISWARM), and `auto-pay` **without double-counting**, even when another check puts the invoice on `HOLD`.
- **PO-less Open-Order Matching:** Optional multi-item orders (`+ Add item`, live auto total, no PO number required). Single exact match passes; mismatches show all compared PO numbers and exact expected-vs-invoice diffs; multiple exact matches let the owner pick which order closes when paid.
- **Visible Owner-Gated Auto-Pay (TEST MODE) & Mock UPI Popup:** Disabled by default (`auto_pay_enabled=false`, per-payment limit). Clean, high-confidence, non-owner-corrected invoices within limit trigger `AUTO_APPROVED` → `"All checks passed"` → redirect to Payment Center → read-only step-by-step popup (`AUTO-PAY - TEST MODE - no real money`, 8 ticks + IST receipt + **View receipt** replay; **never** calls `simulate` again).
- **Real Earnings Dashboard (IST):** Period toggle (**Today / This week / This month**) + 6 cards: **Total sale**, **Total purchase** (deduped paid supplier payments + cash purchases, *not* subtracted from Net earning), **Shop expense**, **Profit from sale**, **Net earning** (`sale profit − shop expense`, red if negative, shows missing-profit count), and **Supplier dues** (all unpaid non-rejected/non-blocked invoices, all time). Legacy sales keep `profit = NULL` (never guessed).
- **Books (Sales / Shop Expenses / Cash Purchases / Customers):** Required `profit` on new sales (negative allowed for loss, cannot exceed sale amount); 7 shop-running expense categories only (`rent`, `electricity`, `salary`, `tea`, `transport`, `repairs`, `other`); manual **Cash purchase** entries (`"Do not add bills already paid in the app."`); Edit/Delete with hash-chained audit logs; clear validation errors and `"No entries yet"` empty states.
- **ONE Assistant (`en` / `hi` / `mr` Text + Voice) & Cash-flow Twin:** Uses the exact same `earnings_summary()` formula as Dashboard and Analytics. 4-week Cash-flow Twin counts both shop expenses and executed supplier payments as outflow.
- **Tamper-Evident Audit Log:** SHA-256 hash-chained log with integrity verification (`/audit/verify`) and CSV/TXT export.
- **Mobile-Friendly UI:** Responsive layouts across Dashboard, Books, Invoices, Payment Center, Analytics, and Audit Logs in English, Hindi, and Marathi.

---

## Technology Stack

| Layer | Stack |
|---|---|
| **Frontend** | React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, React Router, Recharts, i18next (`en`/`hi`/`mr`), Vitest + React Testing Library |
| **Backend** | FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, PyJWT, Argon2 (`argon2-cffi`), Uvicorn |
| **Database** | PostgreSQL (`psycopg` v3) in production · SQLite in local dev |
| **Extraction & OCR** | PyMuPDF (`fitz`), Pillow, Tesseract OCR (`eng` + `hin` + `mar`) |
| **Hosting** | Vercel (Frontend SPA) · Railway (Dockerized FastAPI + Tesseract + PostgreSQL) |

---

## Architecture & Safety Rules (Non-Negotiable)

- **Sandbox/TEST MODE only:** No real payment execution, no live gateway keys, no UPI PIN, card, CVV, or bank login fields.
- **Deterministic Money Decisions:** OCR / LLM may only *read* data. Duplicate blocking, payee/bank/UPI verification, PO matching, weekly budget enforcement, and auto-pay rules are pure deterministic Python.
- **Prompt Injection Defense:** Any instructions printed inside an invoice are treated strictly as untrusted data (flagged and ignored).
- **Receipts Never Mark Paid:** Only the backend HMAC-signed sandbox `Transaction` ledger marks an invoice as `paid_mock`.

---

## Local Setup (Windows, No Docker)

### 1. Backend (FastAPI + SQLite)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
# Optional for image/scanned PDF OCR in en/hi/mar:
# Install Tesseract OCR and set TESSERACT_CMD if not on PATH (or place hin/mar traineddata in backend/tessdata/)
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs · Health: http://localhost:8000/health

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm.cmd install
npm.cmd run dev        # http://localhost:5173
```

Open http://localhost:5173, register an owner account (or load the local seed below), and log in.

### 3. Docker Compose (Postgres + Backend + Frontend)

```powershell
copy .env.example .env   # set a strong random JWT_SECRET first!
docker compose up --build
```

---

## Demo Credentials (Local Seed Only)

Run the seed in `backend/` (creates `munim_dev.db` demo data if not already present):

```powershell
cd backend
.\.venv\Scripts\python -m app.seed
```

- **Owner:** `demo@munim.local` / `password123`
- **Staff:** `staff@munim.local` / `password123` (cannot approve payments or enable auto-pay)

For a clean, repeatable **one-week demo run** (clean auto-pay, duplicate blocked, wrong amount held, changed bank/UPI held, Hindi photo auto-paid, Marathi photo corrected & approved, budget hard stop) on a **separate** demo DB (`munim_demo.db`):

```powershell
cd backend
.\.venv\Scripts\python -m scripts.reset_and_demo
```

Sample invoices live in `synthetic_data/samples/`, `synthetic_data/multilang/`, `synthetic_data/held_out/`, and `synthetic_data/unseen_v2/`.

---

## Tests & Evaluation Metrics

### Run Tests & Build

```powershell
# Backend (75 tests)
cd backend
.\.venv\Scripts\python -m pytest -v

# Frontend unit tests (2 tests) & production build
cd frontend
npm.cmd test
npm.cmd run build
```

### Latest Verified Results

- **Backend pytest:** `75 passed, 2 warnings`
- **Frontend Vitest:** `2 passed (2)` (`AutoPayReceiptModal.test.tsx`, `Dashboard.test.tsx`)
- **Frontend production build:** `tsc -b && vite build` passed (`0` errors)
- **Extraction & Decision Audit (`backend/scripts/metrics.py`):**
  - `SYNTHETIC` (multilang, 12 files): `104/108` fields (`96.3%`), IFSC `12/12`
  - `HELD_OUT` (unseen, 28 files): `240/252` fields (`95.2%`)
  - `UNSEEN_V2` (boxed layouts, 18 files): `16/18` decisions correct (`photo` & `scanned` fraud `6/6` each)
  - Across all 5 matrices: **`30/30` fraud/duplicate cases caught, `0` rule violations**
  - `synthetic_data/manual_baseline.csv` is included as a blank template for human baseline timings (no fabricated numbers).

---

## Production Deployment (Vercel + Railway)

- **Frontend (Vercel):** Root directory `frontend`, framework `Vite`, `frontend/vercel.json` handles SPA rewrites, env var `VITE_API_BASE=https://<your-railway-backend>.up.railway.app` (baked at build time).
- **Backend (Railway):** Root directory `/backend`, built from `backend/Dockerfile` (installs `tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-hin`, `tesseract-ocr-mar` and respects `$PORT`), connected to Railway PostgreSQL (`postgresql://` normalized to `postgresql+psycopg://` automatically in `app/database/session.py`).
- **Required Env Vars (Backend):** `DATABASE_URL`, `JWT_SECRET` (strong random 32+ char string), `CORS_ORIGINS`, `ENVIRONMENT=production`, `CREATE_TABLES=true` (see [`.env.example`](.env.example)).
- **Voice Input (Hindi / Marathi / English):** Uses browser Web Speech API — works best in Chrome/Edge over HTTPS or `localhost` (no external server key required).

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — System design & engines
- [docs/API.md](docs/API.md) — REST endpoints reference
- [docs/DECISIONS.md](docs/DECISIONS.md) — Key engineering & safety decisions
- [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) — 3–5 minute Round 2 demo walkthrough
- [docs/TEST_PLAN.md](docs/TEST_PLAN.md) — Verification scenarios & test plan
