import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STORAGE_DIR = BASE_DIR / "storage"
SUBMISSIONS_DIR = STORAGE_DIR / "submissions"
UPLOADS_DIR = STORAGE_DIR / "uploads"
MEDIA_DIR = DATA_DIR / "media"
DB_PATH = DATA_DIR / "app.db"
# SQLite file created by the migration. It is git-ignored. The catalog rows
# live here; they are not copied from a JSON file on startup.
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"


def load_env_file() -> None:
    """Read the local .env file. Values already set in the environment stay as they are."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_env_file()

# Local starter admin. Change ADMIN_PASSWORD before this is used anywhere public.
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@modernokonsepto.ph")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ModernoAdmin2026")
ADMIN_NAME = os.getenv("ADMIN_NAME", "Moderno Admin")

# Password reset emails. Leave SMTP_HOST empty until a mail account is ready.
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "")

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".dwg", ".dxf"}
