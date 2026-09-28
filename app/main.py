import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .config import WEB_DIR, settings
from .routers import admin, channels, public

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("aajeevika")


@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    if settings.production and settings.admin_token in ("change-me", "", "secret"):
        raise RuntimeError("Set a strong ADMIN_TOKEN before running with APP_ENV=production")
    if settings.admin_token == "change-me":
        log.warning("ADMIN_TOKEN is the default 'change-me' - set it before deploying.")
    log.info("Gemini understanding: %s", f"on ({len(settings.gemini_keys)} key(s), models {settings.gemini_models})"
             if settings.llm_enabled else "off (rule-based NLU)")
    yield


app = FastAPI(
    lifespan=lifespan,
    title="AAJEEVIKA SAATHI API",
    description="AI voice assistant for livelihood mapping & NSQF-aligned skilling recommendations "
                "for SC communities under the GIA component of PM-AJAY.",
    version="1.0.0",
)


@app.middleware("http")
async def no_stale_frontend(request, call_next):
    """Make browsers re-check the app's HTML/JS/CSS so updates show up without a hard refresh."""
    response = await call_next(request)
    if not request.url.path.startswith("/api") and request.url.path.endswith((".js", ".css", ".html", "/", "/admin")):
        response.headers["Cache-Control"] = "no-cache"
    return response


app.include_router(public.router)
app.include_router(channels.router)
app.include_router(admin.router)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/admin", include_in_schema=False)
def admin_page():
    return FileResponse(WEB_DIR / "admin.html")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    # Served from root so it can control the whole app scope.
    return FileResponse(WEB_DIR / "sw.js", media_type="application/javascript")


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
