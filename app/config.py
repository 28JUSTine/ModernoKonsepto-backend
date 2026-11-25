import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STORAGE_DIR = BASE_DIR / "storage"
SUBMISSIONS_DIR = STORAGE_DIR / "submissions"
UPLOADS_DIR = STORAGE_DIR / "uploads"
MEDIA_DIR = DATA_DIR / "media"
DB_PATH = DATA_DIR / "app.db"
# SQLite file created by the migration. It is git-ignored; deleting it and
# restarting the API rebuilds the tables and seeds them again.
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

# Local starter admin. Change ADMIN_PASSWORD before this is used anywhere public.
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@modernokonsepto.ph")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ModernoAdmin2026")
ADMIN_NAME = os.getenv("ADMIN_NAME", "Moderno Admin")

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".dwg", ".dxf"}
