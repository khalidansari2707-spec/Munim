import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import auth as auth_router
from app.api import assistant as assistant_router
from app.api import core as core_router
from app.api import invoices as invoices_router
from app.api import payments as payments_router
from app.config import get_settings

logging.basicConfig(level=logging.INFO)
settings = get_settings()

@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.create_tables:
        from app.database.session import Base, engine
        import app.models.user  # noqa: F401
        import app.models.business  # noqa: F401
        Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="MUNIM AI", version="0.1.0-phase1", lifespan=lifespan)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    rid = getattr(request.state, "request_id", "-")
    logging.getLogger("munim").exception("unhandled error rid=%s", rid)
    return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": rid})


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok", "service": "munim-ai", "environment": settings.environment}


app.include_router(auth_router.router)
app.include_router(core_router.router)
app.include_router(invoices_router.router)
app.include_router(payments_router.router)
app.include_router(assistant_router.router)
