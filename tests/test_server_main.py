import asyncio

import pytest

from followapp.server.main import parse_args, uvicorn_config


def client_seen(args, peer, forwarded):
    """The client address an app behind uvicorn_config(args) sees for a request from peer that says
    X-Forwarded-For: forwarded."""
    seen = {}

    async def app(scope, receive, send):
        seen["client"] = scope["client"][0]

    config = uvicorn_config(app, args)
    config.load()
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
             "scheme": "http", "path": "/health", "raw_path": b"/health", "query_string": b"",
             "root_path": "", "server": ("127.0.0.1", 8800), "client": (peer, 40000),
             "headers": [(b"host", b"app.example.org"), (b"x-forwarded-for", forwarded.encode())]}
    asyncio.run(config.loaded_app(scope, None, None))
    return seen["client"]


@pytest.mark.parametrize("argv, peer, client", [
    # followapp's own VM, and a tenant behind the host's Caddy: the proxy on 127.0.0.1
    ([], "127.0.0.1", "203.0.113.9"),
    ([], "10.42.0.17", "10.42.0.17"),
    # a tenant behind k3s's Traefik: the proxy is a pod on the cluster's network
    (["--forwarded-allow-ips", "10.42.0.0/24"], "10.42.0.17", "203.0.113.9"),
    (["--forwarded-allow-ips", "10.42.0.0/24"], "198.51.100.7", "198.51.100.7"),
])
def test_the_client_is_the_front_proxys_word_only_from_the_front_proxy(argv, peer, client):
    assert client_seen(parse_args(argv), peer, "203.0.113.9") == client
