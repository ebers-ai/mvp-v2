from __future__ import annotations

import os

import uvicorn

from pipe.server.webapp import app


def _get_port() -> int:
    raw_port = (os.getenv("PORT") or "8000").strip()
    try:
        return int(raw_port)
    except ValueError:
        return 8000


if __name__ == "__main__":
    uvicorn.run(
        "serverles:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=_get_port(),
        reload=(os.getenv("RELOAD", "false").strip().lower() in {"1", "true", "yes", "on"}),
    )
