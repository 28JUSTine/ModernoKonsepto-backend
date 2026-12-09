from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import ALLOWED_ORIGINS, MEDIA_DIR
from .database import SessionLocal
from .migrate import run_migrations
from .routers import admin, admin_accounts, admin_content, admin_orders, admin_partnerships, admin_purchasing, admin_reports, admin_roles, admin_setup, auth, catalog, shop_orders, submissions
from .seed import seed


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create any missing tables, then add the lookup lists if they are empty.
    run_migrations()
    with SessionLocal() as db:
        seed(db)
    yield


app = FastAPI(title="Moderno Konsepto API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)

app.include_router(catalog.router)
app.include_router(submissions.router)
app.include_router(auth.router)
app.include_router(shop_orders.router)
app.include_router(admin.router)
app.include_router(admin_orders.router)
app.include_router(admin_purchasing.router)
app.include_router(admin_reports.router)
app.include_router(admin_partnerships.router)
app.include_router(admin_accounts.router)
app.include_router(admin_roles.router)
app.include_router(admin_setup.router)
app.include_router(admin_content.router)

MEDIA_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")


@app.get("/api/health", tags=["meta"])
def health():
    return {"status": "ok"}
