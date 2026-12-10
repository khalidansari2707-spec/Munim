# Decisions

- **D1 (Phase 1): Argon2 hashing** via `argon2-cffi` directly (passlib+bCrypt
  is brittle on Python 3.13/Windows). JWT via PyJWT, access+refresh pair.
- **D2: `create_all` in dev, Alembic for real migrations.** `CREATE_TABLES=true`
  default only for SQLite dev; Docker/Postgres uses Alembic (added Phase 1
  skeleton in `backend/alembic.ini` + `alembic/`; first migration lands with
  Phase 2 models). This keeps `docker compose up` one-command on a fresh DB.
- **D3: SQLite dev mode is first-class** (`DATABASE_URL=sqlite:///...`) because
  the target machine has no Docker. Postgres is the compose default.
- **D4: Bank account numbers** stored only as masked + SHA-256 fingerprint
  from day one (Phase 2 models follow this).
- **D5: LLM/OCR heavy deps are not installed by default.** `LLM_PROVIDER` unset
  => rule-based mode; `OCR_ENGINE=tesseract` default, `paddle` optional.
- **D6: Frontend Tailwind v3 + PostCSS** (stable config, no Vite-plugin churn).
