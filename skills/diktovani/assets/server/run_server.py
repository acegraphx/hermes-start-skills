"""Start the live-dictation server (uvicorn, 127.0.0.1 only) with settings from server.env next to this file.

Run by supervisor.py under pythonw.exe: there is no console, so all output goes to logs\\server.log (rotating,
3 x 1 MB). The server never logs audio or transcript text.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))


def load_env(path: str) -> None:
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ[key.strip()] = value.strip()


def main() -> None:
    load_env(os.path.join(BASE, "server.env"))
    logs = os.path.join(BASE, "logs")
    os.makedirs(logs, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(os.path.join(logs, "server.log"), maxBytes=1_000_000,
                                                   backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.WARNING)
    # pythonw has no stdout/stderr: stray prints and native tracebacks go to a small separate file (the rotating
    # handler reopens its own stream on rollover, so it cannot double as stdout).
    stdio = os.path.join(logs, "stdio.log")
    if os.path.exists(stdio) and os.path.getsize(stdio) > 1_000_000:
        os.replace(stdio, stdio + ".1")
    sys.stdout = sys.stderr = open(stdio, "a", encoding="utf-8", buffering=1)
    sys.path.insert(0, os.path.join(BASE, "server"))
    os.chdir(os.path.join(BASE, "server"))
    import uvicorn
    host = os.environ.get("HOST", "127.0.0.1")
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise SystemExit("refusing a non-loopback HOST")
    uvicorn.run("server:app", host=host, port=int(os.environ.get("PORT", "8017")), ws="websockets",
                workers=1, log_level="warning", access_log=False, log_config=None)


if __name__ == "__main__":
    main()
