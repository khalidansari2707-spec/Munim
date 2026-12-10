# MUNIM AI — Your Intelligent Digital Accountant

AI-powered digital accountant and payment-protection system for Indian small
businesses (kirana shops, retailers, wholesalers, MSMEs). Understands invoices,
verifies them deterministically, and executes only owner-authorized **sandbox**
payments. No real money moves, ever.

> **Status: Phases 1–5 complete + Phase 6 basics.** Auth, suppliers/bank
> versioning, POs, invoice upload+extraction, deterministic verification
> (PO/duplicate/bank/budget-hard/tax/contradiction), ONE assistant (text +
> browser voice, en/hi/mr, rule-based offline), KAI analytics + cash-flow twin,
> VERISWARM gate, sandbox payments (idempotent, HMAC-signed), hash-chained
> audit log with CSV/TXT export. 22 backend tests pass (incl. all §11 scenarios).

## Run (no Docker, Windows)

Backend (SQLite):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

Frontend (second terminal):

```powershell
cd frontend
npm.cmd install
npm.cmd run dev        # http://localhost:5173
```

Open http://localhost:5173, register the first owner account, then log in.
API docs: http://localhost:8000/docs · Health: http://localhost:8000/health

## Run (Docker)

```powershell
docker compose up --build
```

Postgres + backend + frontend. Copy `.env.example` to `.env` first.

## Demo credentials

Run the seed first (`python -m app.seed` in `backend/`), then log in with:

- **Owner:** `demo@munim.local` / `password123`
- **Staff:** `staff@munim.local` / `password123` (cannot approve payments)

Seed includes Sharma Kirana Store, 5 suppliers (versioned bank accounts),
PO-1001 (₹15,000), a clean invoice INV-1001 (LOW risk, pending approval),
8 weeks of sales/expenses and a ₹30,000 weekly hard budget.
Demo sample files: `synthetic_data/samples/` (clean, overcharged,
changed-bank, prompt-injection, receipt) in TXT + PDF.

## Tests

```powershell
cd backend; .\.venv\Scripts\python -m pytest -q
cd frontend; npm.cmd run build
python synthetic_data\generate.py   # regenerate sample invoices (TXT+PDF)
```

## Env vars

See [`.env.example`](.env.example). Key ones: `DATABASE_URL`, `JWT_SECRET`,
`LLM_PROVIDER`/`LLM_API_KEY` (unset = offline rule-based mode, Phase 4+),
`OCR_ENGINE` (Phase 3+).

## Deploy (production)

Docker (one command, Postgres + backend + frontend behind nginx `/api` proxy):

```powershell
copy .env.example .env   # set a long random JWT_SECRET first!
docker compose up --build
```

- Frontend: http://localhost:5173 · Backend: http://localhost:8000/docs
- Render: create a Web Service from `backend/Dockerfile` (env `DATABASE_URL`
  → Render Postgres, `JWT_SECRET` required), plus a Static Site for
  `frontend/` with `VITE_API_BASE=https://<your-backend-url>` at build time.
- Vercel: works for the frontend only with an absolute `VITE_API_BASE`
  pointing at the deployed backend.
- Migrations: `alembic upgrade head` (schema also auto-creates on first boot
  in dev via `CREATE_TABLES=true`; set it `false` in prod).
- Voice (Hindi/Marathi) uses the browser Web Speech API — best in Chrome/Edge
  on HTTPS or localhost; no server key needed.

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/API.md](docs/API.md)
- [docs/DECISIONS.md](docs/DECISIONS.md) · [docs/TEST_PLAN.md](docs/TEST_PLAN.md)
- [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)

## Safety rules (non-negotiable)

- Sandbox/mock payments only. **No real payment execution, no banking credentials.**
- A payment screenshot never marks a payment successful — only the backend
  sandbox transaction engine can.
- Money/safety decisions are deterministic code, never an LLM. No auto-pay.
