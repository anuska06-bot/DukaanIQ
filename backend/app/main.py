from contextlib import asynccontextmanager
import logging
from pathlib import Path
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.controllers import (
    auth_controller,
    catalog_controller,
    demand_controller,
    ledger_controller,
    purchase_controller,
    voice_controller,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.seed import seed_demo_data
from app.db.session import Base, SessionLocal, engine
from app.schemas.common import error_response, ok_response

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("dukaaniq")


def _ensure_sqlite_columns() -> None:
    """Create missing tables and safely add new columns on SQLite or PostgreSQL."""
    Base.metadata.create_all(bind=engine)
    migrations = [
        ("products", "barcode", "VARCHAR(64)"),
        ("product_batches", "barcode", "VARCHAR(64)"),
    ]
    is_sqlite = str(engine.url).startswith("sqlite")
    with engine.begin() as conn:
        for table, col, col_type in migrations:
            try:
                if is_sqlite:
                    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
                    existing_cols = {r[1] for r in rows}
                    if rows and col not in existing_cols:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"))
                else:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {col_type}"))
            except Exception as exc:
                logger.warning("Column check skipped for %s.%s: %s", table, col, type(exc).__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
    _ensure_sqlite_columns()
    if settings.SEED_DEMO:
        try:
            with SessionLocal() as db:
                seed_demo_data(db)
        except Exception as exc:
            logger.warning("Demo seed skipped (tables may not be migrated yet): %s", type(exc).__name__)
    yield


app = FastAPI(
    title="DukaanIQ API",
    description="Your Shop. Your Language. Your Voice. — Voice-first accounting backend for Indian kirana shops.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = req_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    return response


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    req_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=exc.status_code,
        content=error_response(
            code=exc.code,
            message_en=exc.message_en,
            message_hi=exc.message_hi,
            message_bn=exc.message_bn,
            request_id=req_id,
            warnings=exc.warnings,
            details=exc.details,
        ),
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    req_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=400,
        content=error_response(
            code="VALIDATION_ERROR",
            message_en="Invalid request input.",
            message_hi="Galat input bheja gaya hai.",
            message_bn="অবৈধ ইনপুট পাঠানো হয়েছে।",
            request_id=req_id,
            details={"errors": exc.errors()},
        ),
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    req_id = getattr(request.state, "request_id", "unknown")
    logger.exception("Unhandled error [%s]: %s", req_id, type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content=error_response(
            code="INTERNAL_ERROR",
            message_en="An unexpected error occurred.",
            message_hi="Kuch takneeki samasya aa gayi hai.",
            message_bn="একটি অপ্রত্যাশিত ত্রুটি ঘটেছে।",
            request_id=req_id,
        ),
    )


API_PREFIX = "/api/v1"
app.include_router(auth_controller.router, prefix=API_PREFIX)
app.include_router(catalog_controller.router, prefix=API_PREFIX)
app.include_router(demand_controller.router, prefix=API_PREFIX)
app.include_router(ledger_controller.router, prefix=API_PREFIX)
app.include_router(purchase_controller.router, prefix=API_PREFIX)
app.include_router(voice_controller.router, prefix=API_PREFIX)


def _health_payload():
    db_ok = False
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "db_ok": db_ok,
        "gemini_configured": settings.gemini_configured,
        "qwen_configured": settings.qwen_configured,
    }


@app.get("/api/v1/health", tags=["Health"], summary="Health check")
@app.get("/health", tags=["Health"], summary="Health check (root)")
def health(request: Request):
    req_id = getattr(request.state, "request_id", "unknown")
    return ok_response(_health_payload(), req_id)


@app.get("/dev/ui", response_class=HTMLResponse, include_in_schema=False)
def dev_ui():
    html_path = Path(__file__).parent / "static" / "dev_ui.html"
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


FRONTEND_ROOT = Path(__file__).resolve().parents[2] / "frontend"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/index.html", response_class=HTMLResponse, include_in_schema=False)
def landing_page():
    return HTMLResponse(content=(FRONTEND_ROOT / "index.html").read_text(encoding="utf-8"))


@app.get("/auth", response_class=HTMLResponse, include_in_schema=False)
@app.get("/auth.html", response_class=HTMLResponse, include_in_schema=False)
@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
@app.get("/signup", response_class=HTMLResponse, include_in_schema=False)
@app.get("/login.html", response_class=HTMLResponse, include_in_schema=False)
@app.get("/signup.html", response_class=HTMLResponse, include_in_schema=False)
def auth_page():
    return HTMLResponse(content=(FRONTEND_ROOT / "auth.html").read_text(encoding="utf-8"))


@app.get("/shopkeeper", response_class=HTMLResponse, include_in_schema=False)
@app.get("/shopkeeper.html", response_class=HTMLResponse, include_in_schema=False)
@app.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
@app.get("/dashboard.html", response_class=HTMLResponse, include_in_schema=False)
def shopkeeper_page():
    return HTMLResponse(content=(FRONTEND_ROOT / "shopkeeper.html").read_text(encoding="utf-8"))


@app.get("/dealer", response_class=HTMLResponse, include_in_schema=False)
@app.get("/dealer.html", response_class=HTMLResponse, include_in_schema=False)
def dealer_page():
    return HTMLResponse(content=(FRONTEND_ROOT / "dealer.html").read_text(encoding="utf-8"))


if (FRONTEND_ROOT / "css").exists():
    app.mount("/css", StaticFiles(directory=str(FRONTEND_ROOT / "css")), name="frontend-css")
if (FRONTEND_ROOT / "js").exists():
    app.mount("/js", StaticFiles(directory=str(FRONTEND_ROOT / "js")), name="frontend-js")
