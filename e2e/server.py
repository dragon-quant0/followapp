"""The server the end-to-end tests run against when no E2E_BASE_URL is given: the
real app with the fake market (fake_market.py), as a test deployment (codes to
the log, the test-data cleanup), the console's password, and the web app
(mobile/dist-web, `make web`) at its own address the way Caddy serves it.

    python e2e/server.py --port 8899 --db /tmp/e2e.db --admin-token ... --console-password ...
"""

import argparse
import base64
import os
import secrets
import sys

import uvicorn
from fastapi.staticfiles import StaticFiles

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fake_market import FakeTencent  # noqa: E402

from followapp.server.api import create_app  # noqa: E402
from followapp.server.config import Settings  # noqa: E402
from followapp.server.market import MarketData  # noqa: E402

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mobile", "dist-web")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--db", required=True)
    parser.add_argument("--admin-token", required=True)
    parser.add_argument("--console-password", required=True)
    args = parser.parse_args()
    settings = Settings(db_path=args.db, secret=secrets.token_hex(32),
                        data_key=base64.b64encode(os.urandom(32)).decode(),
                        admin_token=args.admin_token, console_password=args.console_password,
                        log_codes=True, device_swaps_per_month=3)
    app = create_app(settings, market=MarketData(fetch=FakeTencent()))
    if os.path.isdir(WEB):
        app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
