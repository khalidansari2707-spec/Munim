# MUNIM AI — Architecture

Modular monolith (dev machine is modest: i5 / 8 GB RAM). Heavy engines
(PaddleOCR, optional LLMs) sit behind config flags.

```
UI (React: pages, ONE chat/voice, Dashboard)
  -> FastAPI routers (auth, business, suppliers, POs, invoices, payments,
     budgets, analytics, assistant, audit)
  -> services + agents (ONE, NEXUS, KAI, VERISWARM, CONTRALIT,
     SYNAPSETRIAGE, TRIALTWIN, CASHFLOW TWIN)
  -> engines (ocr, extraction, matching/PO, duplicate, supplier, bank,
     budget, approval, sandbox payment, audit hash-chain)
  -> LLMClient (provider-agnostic; rule_based fallback when no key)
  -> SQLAlchemy -> PostgreSQL (compose) | SQLite (dev fallback)
```

## Load-bearing rules

- **Deterministic core:** money logic, verification, risk aggregation and the
  payment gate are plain code (`backend/app/engines/`), never an LLM.
- **No auto-pay:** even a fully-passed invoice needs an explicit owner action.
- **Sandbox is the only "paid" source of truth:** `transactions` rows created
  (and HMAC-signed) by the sandbox engine. Receipt screenshots never count.
- **VERISWARM can only deny** a payment; it cannot create an approval.
- **Business scoping:** every business table carries `business_id`; every
  query is scoped. Roles: `owner` (approve/pay), `staff` (no approval).
- **Audit:** append-only, hash-chained (`prev_hash`/`hash`), plain-language.

## Core workflow

login -> supplier -> PO -> invoice upload -> OCR/extraction ->
verification pipeline (extraction sanity, supplier, bank, duplicate, PO,
budget-hard, tax, CONTRALIT) -> SYNAPSETRIAGE risk -> owner approve/reject/hold
-> VERISWARM gate -> sandbox payment -> audit log (exportable).

See BUILD_PROMPT.md for the full spec; DECISIONS.md for choices made.
