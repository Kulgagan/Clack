"""Entry point: `clack-brain --port 0 --token <random>`.

Prints `READY port=<n>` as the first stdout line once the socket is bound.
Production: the shell launches this with --port 0. Development: run it yourself
with --port 8765 --token dev and point the shell at it with
CLACK_BRAIN_URL / CLACK_BRAIN_TOKEN.

Calls: server.Brain and server.create_app (builds the FastAPI app), uvicorn (serves it).
Needs: command-line flags or the CLACK_BRAIN_PORT / CLACK_BRAIN_TOKEN /
    CLACK_LOG_LEVEL environment variables; the shell's BrainProcess.swift writes the token as the first
    line of stdin, reads the READY line, and holds stdin open as a lifeline.
Used by: the `clack-brain` script in pyproject.toml, launched by shell/Clack/Bridge/BrainProcess.swift.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import logging.handlers
import os
import secrets
import socket
import sys
from pathlib import Path

from . import files


def _log_handler(path: str | None) -> logging.Handler:
    """The log file with a size it never passes (it only ever grew before), or stderr when there is none or it cannot be written.
    Calls: RotatingFileHandler."""
    if path:
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            return logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        except OSError:
            pass
    return logging.StreamHandler(sys.stderr)


def main() -> None:
    """Parse flags, bind 127.0.0.1, build the Brain and serve it until exit.

    Calls: server.Brain(token, load_models), server.create_app(brain), uvicorn.Server.serve.
    Needs: a free localhost port (0 = any); with --exit-on-stdin-eof, a stdin pipe
        held by the app so the brain exits when the app dies.
    """
    ap = argparse.ArgumentParser(prog="clack-brain")
    ap.add_argument("--port", type=int, default=int(os.environ.get("CLACK_BRAIN_PORT", "8765")))
    ap.add_argument("--token", default=os.environ.get("CLACK_BRAIN_TOKEN"), help="for development: every user of this Mac can read a command line (ps)")
    ap.add_argument("--token-stdin", action="store_true", help="read the token from the first line of stdin (how the app passes it)")
    ap.add_argument("--log-file", default=None, help="write the log there, at most 4 files of 2 MB (default: stderr)")
    ap.add_argument("--no-models", action="store_true", help="start without loading models (protocol testing)")
    ap.add_argument("--log-level", default=os.environ.get("CLACK_LOG_LEVEL", "info"))
    ap.add_argument("--exit-on-stdin-eof", action="store_true",
                    help="exit when stdin closes (the app holds a pipe open; it closes if the app dies)")
    a = ap.parse_args()
    if a.token_stdin:
        a.token = sys.stdin.buffer.readline().decode("ascii", "replace").strip() or a.token
    if a.exit_on_stdin_eof:
        import threading

        def _watch() -> None:
            """Block on stdin until EOF, then hard-exit the process.

            Calls: nothing from other files. Needs: the app's stdin pipe.
            """
            try:
                while sys.stdin.buffer.read(4096):
                    pass
            except Exception:  # noqa: BLE001
                pass
            os._exit(0)

        threading.Thread(target=_watch, name="stdin-watch", daemon=True).start()

    from .settings import app_support_dir

    files.private(app_support_dir())
    logging.basicConfig(level=getattr(logging, a.log_level.upper(), logging.INFO), handlers=[_log_handler(a.log_file)],
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    token = a.token or secrets.token_urlsafe(24)

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", a.port))
    port = sock.getsockname()[1]

    import uvicorn

    from .server import Brain, create_app

    brain = Brain(token=token, load_models=not a.no_models)
    brain.port = port
    app = create_app(brain)

    print(f"READY port={port}", flush=True)
    if not a.token:
        print(f"token={token}", file=sys.stderr, flush=True)
    # No access log: Home's address carries the token. log_config None: uvicorn's own messages go through the handler above.
    config = uvicorn.Config(app, log_level=a.log_level.lower(), log_config=None, access_log=False, ws_max_size=64 * 1024 * 1024, ws_ping_interval=20)
    server = uvicorn.Server(config)
    asyncio.run(server.serve(sockets=[sock]))


if __name__ == "__main__":
    main()
