"""Database connection (one engine for the whole process)."""
from sqlalchemy import create_engine

from app.config import DATABASE_URL, sqlite_file

# SQLite creates the database file but not its folder (for example data/ for the demo database).
if (database_file := sqlite_file(DATABASE_URL)) is not None:
    database_file.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
