from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from src.api import account, admin, core, discovery, drafts, extension
from src.api.config import settings
from src.api.models import init_db, mark_interrupted_tasks

problems = settings.hosted_config_problems()
if problems:
    # Fail at startup with the reason, rather than serving a half-configured app.
    raise RuntimeError("Hosted mode is not configured: " + " ".join(problems))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    # Background tasks die with the server. Without this, a run that was in
    # progress at shutdown would show as running in the Ledger forever.
    if settings.automation_enabled:
        mark_interrupted_tasks()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="ModGent API",
    description="Job discovery and application assistant. The user always clicks Submit.",
    version="1.0.0",
)
# No CORS middleware: the frontend is served from the same origin (Vite's
# proxy in development, this app or the host in production), so no other
# website can read this API from a visitor's browser.

app.include_router(core.router)
app.include_router(discovery.router)
app.include_router(extension.router)
app.include_router(drafts.router)
app.include_router(account.router)
app.include_router(admin.router)
if settings.automation_enabled:
    from src.api import automation

    app.include_router(automation.router)


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

if FRONTEND_DIST.is_dir():
    # Must stay last: a mount at "/" catches every path, so it comes after the
    # API routes. Build it with `npm run build` in frontend/.
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
else:
    @app.get("/")
    async def root():
        return {"message": "ModGent API is running", "docs": "/docs"}
