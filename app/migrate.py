"""Apply Alembic migrations before the API starts serving requests."""

from alembic import command
from alembic.config import Config

from .config import BASE_DIR, DATABASE_URL


def run_migrations() -> None:
    config = Config(str(BASE_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BASE_DIR / "alembic"))
    # ConfigParser treats % as special, so a Windows path is stored escaped.
    config.set_main_option("sqlalchemy.url", DATABASE_URL.replace("%", "%%"))
    command.upgrade(config, "head")
