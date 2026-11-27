"""Avvio: python3 -m panel [--config config.json] [--port 8027]"""
from __future__ import annotations

import argparse
import logging
import os
import sys

from aiohttp import web

from .app import create_app
from .config import SERVER_DIR, Config


def main(argv=None):
    ap = argparse.ArgumentParser(prog="panel", description="SandLAN – pannello del server di Insurgency: Sandstorm")
    ap.add_argument("--config", default=os.path.join(SERVER_DIR, "config.json"))
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--debug", action="store_true")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    cfg = Config(a.config)
    app = create_app(cfg)
    host = a.host or cfg["http_host"]
    port = a.port or int(cfg["http_port"])
    web.run_app(app, host=host, port=port, access_log=None, shutdown_timeout=5,
                print=lambda *x: logging.getLogger("sandlan").info("pannello su http://%s:%d", host, port))


if __name__ == "__main__":
    sys.exit(main())
