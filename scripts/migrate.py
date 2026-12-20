"""Serialized database migration runner safe for multi-replica Cloud Run deployments.

Uses a PostgreSQL session advisory lock (pg_advisory_lock) so concurrent container startups
never race during Alembic DDL. Falls back directly on SQLite (single-writer local/dev).
"""

from __future__ import annotations

import os
import subprocess
import sys

from sqlalchemy import create_engine, text

_MIGRATION_LOCK_KEY = 428_901_337  # Stable AxiomArc advisory lock ID


def main() -> int:
    db_url = os.environ.get("DATABASE_URL", "sqlite:///./axiomarc.db").strip()
    is_pg = db_url.startswith("postgresql") or db_url.startswith("postgres://")
    if is_pg:
        engine = create_engine(db_url)
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _MIGRATION_LOCK_KEY})
            try:
                res = subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", "head"],
                    check=False,
                )
                return res.returncode
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _MIGRATION_LOCK_KEY})
                conn.commit()
    res = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=False)
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
