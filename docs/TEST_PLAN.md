# Test plan

- **Phase 1 (now):** backend pytest — health; register+login+refresh+me;
  wrong password rejected; unauthenticated `/auth/me` rejected; duplicate
  email rejected; staff cannot self-promote via register payload (role forced);
  frontend `npm run build` passes.
- **Phase 2:** CRUD for business/suppliers/bank-versioning/POs/budgets/expenses/sales; business-scope isolation tests.
- **Phase 3:** scenarios 1–8 (clean, overcharge, duplicate file, duplicate number, changed bank, unknown supplier, budget exceeded, tax warning) on generated invoices.
- **Phase 4:** prompt-injection scenario 9; chat intents with real data; risk breakdown.
- **Phase 5:** scenarios 10–13 (receipt screenshot != paid, bank-change-after-approval denied by VERISWARM, idempotent simulate, staff approval denied).
- **Phase 6:** scenario 14 — Hindi/Marathi chat + voice in a real browser (Playwright).
- **Phase 7:** Playwright e2e core flow; `make check` = lint + types + tests.

Run: `cd backend && python -m pytest -q` and `cd frontend && npm run build`.
