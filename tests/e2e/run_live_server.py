"""Ephemeral live full-stack server launcher for Playwright browser E2E tests."""

import os
from pathlib import Path
import sys
import tempfile

import uvicorn

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="axiomarc-live-e2e-"))
    db_path = tmp_dir / "live_e2e.db"
    os.environ["APP_ENV"] = "development"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["CORS_ORIGINS"] = "http://127.0.0.1:8010,http://localhost:8010"

    uvicorn.run(
        "backend.main:app",
        host="127.0.0.1",
        port=8010,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
