from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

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


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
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
