from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlalchemy import inspect, text

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.routers import (
    auth_router,
    compliance_router,
    investigations_router,
    modules_router,
    products_router,
    scan_jobs_router,
    scanning_router,
    verification_router,
)
from app.services.scan_job_service import mark_interrupted_scan_jobs_on_startup
from app.services.seed_service import seed_database

settings = get_settings()
limiter = Limiter(key_func=get_remote_address, default_limits=["120/minute"])


def _ensure_sqlite_column_migrations():
    """Safely add newly introduced columns on existing SQLite DBs without losing records."""
    table_additions = {
        "quantity_measurements": [
            ("product_identifier", "VARCHAR(64)"),
            ("declaration_source", "VARCHAR(200)"),
            ("volume_density_g_per_ml", "FLOAT"),
            ("quantity_shortage", "FLOAT"),
            ("evaluation_status", "VARCHAR(64)"),
            ("applicable_rule", "VARCHAR(255)"),
            ("measurement_evidence", "TEXT"),
            ("evaluation_payload", "JSON"),
        ],
        "legal_rules": [
            ("government_authority", "VARCHAR(200) DEFAULT 'Department of Consumer Affairs'"),
            ("official_document_ref", "VARCHAR(255)"),
            ("source_document_hash", "VARCHAR(64)"),
            ("required_evidence", "JSON"),
            ("amendment_history", "JSON"),
            ("publication_date", "VARCHAR(30)"),
            ("effective_date", "VARCHAR(30)"),
            ("superseded_date", "VARCHAR(30)"),
            ("last_verification_date", "VARCHAR(30)"),
            ("human_review_status", "VARCHAR(40) DEFAULT 'approved'"),
        ],
        "legal_rule_versions": [
            ("official_document_ref", "VARCHAR(255)"),
            ("publication_date", "VARCHAR(30)"),
            ("superseded_date", "VARCHAR(30)"),
            ("source_document_hash", "VARCHAR(64)"),
            ("human_review_status", "VARCHAR(40) DEFAULT 'approved'"),
        ],
        "compliance_findings": [
            ("government_authority", "VARCHAR(200)"),
            ("regulation_name", "VARCHAR(255)"),
            ("official_source_url", "VARCHAR(500)"),
            ("official_document_ref", "VARCHAR(255)"),
            ("supporting_evidence", "TEXT"),
        ],
    }
    try:
        insp = inspect(engine)
        with engine.begin() as conn:
            for tbl, cols in table_additions.items():
                if not insp.has_table(tbl):
                    continue
                existing = {c["name"] for c in insp.get_columns(tbl)}
                for col_name, col_type in cols:
                    if col_name not in existing:
                        conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN {col_name} {col_type}"))
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_column_migrations()
    db = SessionLocal()
    try:
        seed_database(db)
        mark_interrupted_scan_jobs_on_startup(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="NIYAM 360 API",
    description="Autonomous AI-Powered Packaged Commodity Compliance Investigator (Legal Metrology Rules, 2011)",
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred while processing the request.", "type": type(exc).__name__},
    )


@app.get("/api/health", tags=["System"])
def health_check():
    return {
        "status": "healthy",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
    }


app.include_router(auth_router.router)
app.include_router(investigations_router.router)
app.include_router(products_router.router)
app.include_router(scan_jobs_router.router)
app.include_router(scanning_router.router)
app.include_router(verification_router.router)
app.include_router(compliance_router.router)
app.include_router(modules_router.router)
