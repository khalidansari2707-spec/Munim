# MUNIM AI — Your Intelligent Digital Accountant

AI-powered digital accountant and payment-protection system for Indian small
businesses (kirana shops, retailers, wholesalers, MSMEs). Understands invoices,
verifies them deterministically, and executes only owner-authorized **sandbox**
payments. No real money moves, ever.

> **Status: Phase 1 — Foundation.** Auth, database, API shell, frontend shell,
> i18n (en/hi/mr), health check. Later phases: business CRUD → invoice OCR →
> verification pipeline → AI agents → VERISWARM + sandbox payments.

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

There is no seeded account in Phase 1 yet — register via the UI
(or `POST /auth/register`). Seeding arrives in Phase 2.

## Tests

```powershell
cd backend; .\.venv\Scripts\python -m pytest -q
cd frontend; npm.cmd run build
```

## Env vars

See [`.env.example`](.env.example). Key ones: `DATABASE_URL`, `JWT_SECRET`,
`LLM_PROVIDER`/`LLM_API_KEY` (unset = offline rule-based mode, Phase 4+),
`OCR_ENGINE` (Phase 3+).

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [docs/API.md](docs/API.md)
- [docs/DECISIONS.md](docs/DECISIONS.md) · [docs/TEST_PLAN.md](docs/TEST_PLAN.md)
- [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)

## Safety rules (non-negotiable)

- Sandbox/mock payments only. **No real payment execution, no banking credentials.**
- A payment screenshot never marks a payment successful — only the backend
  sandbox transaction engine can.
- Money/safety decisions are deterministic code, never an LLM. No auto-pay.
