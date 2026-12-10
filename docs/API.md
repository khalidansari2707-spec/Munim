# API (Phase 1 implemented; rest arrive in their phases)

Base: `http://localhost:8000` · OpenAPI at `/docs`

| Method & path | Phase | Notes |
|---|---|---|
| `GET /health` | 1 | `{status, service, environment}` |
| `POST /auth/register` | 1 | creates user+business; first user of a business = owner |
| `POST /auth/login` | 1 | returns access+refresh JWT |
| `POST /auth/refresh` | 1 | rotate refresh token |
| `GET /auth/me` | 1 | protected |
| `GET/PUT /business` | 1 (read/update) | protected, business-scoped |
| Suppliers / POs / invoices / budgets / payments / analytics / assistant / audit | 2–6 | per BUILD_PROMPT §9 |

Errors: consistent JSON `{detail, request_id}`; validation via Pydantic v2.
Auth: `Authorization: Bearer <access_token>`.
