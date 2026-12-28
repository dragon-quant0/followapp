"""followapp-server: run the API with uvicorn (put HTTPS in front, see README.md)."""

import argparse
import logging
import re

import uvicorn

from followapp.server.api import create_app
from followapp.server.backup import BackupUploader, CosClient, object_for
from followapp.server.config import Settings
from followapp.server.store import Store

TOKEN_IN_URL = re.compile(r"(token=)[^&\s\"]+")


class RedactTokens(logging.Filter):
    """The live socket's URL carries a member's token or a reseller's key (/ws?token=):
    uvicorn logs it at each connection, the journal keeps it."""

    def filter(self, record):
        message = record.getMessage()
        if "token=" in message:
            record.msg, record.args = TOKEN_IN_URL.sub(r"\1…", message), ()
        return True


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Follow-trade signal server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8800)
    # the front proxy's addresses (comma-separated, networks too): whose X-Forwarded-For is the
    # client's address, which the rate limits and the audit trail use; anyone else's is ignored
    parser.add_argument("--forwarded-allow-ips", default="127.0.0.1")
    return parser.parse_args(argv)


def uvicorn_config(app, args):
    return uvicorn.Config(app, host=args.host, port=args.port, proxy_headers=True,
                          forwarded_allow_ips=args.forwarded_allow_ips)


def main():
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx logs every request at INFO: the quote polling alone is one every 10 s.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings.from_env()
    settings.validate()
    store = Store(settings.db_path, settings.data_key_bytes)
    backup = None
    if settings.backup_bucket:
        cos = CosClient(settings.tencent_secret_id, settings.tencent_secret_key,
                        settings.backup_bucket, settings.backup_region)
        backup = BackupUploader(store, cos, settings.backup_key_bytes,
                                settings.backup_interval_seconds, object_key=object_for(settings.env))
        backup.start()
    app = create_app(settings, store=store, backup=backup)
    config = uvicorn_config(app, args)
    # after uvicorn's own logging setup (Config), which would drop it
    for name in ("uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).addFilter(RedactTokens())
    uvicorn.Server(config).run()


if __name__ == "__main__":
    main()
