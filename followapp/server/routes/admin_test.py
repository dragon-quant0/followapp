"""Only on a test server whose verification codes go to the log
(FOLLOWAPP_LOG_CODES=1): the network test (deploy/cloud/cloud_test.py), run on
GitHub Actions, reads the codes here instead of from the log, and removes what
it made; demo data for trying the app and the console (followapp/admin/demo.py)
is removed the same way."""

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.server.context import client_ip
from followapp.server.routes.accounts import CHANNELS

# what each kind of test data is marked with: member emails (on reserved test domains,
# no mail reaches them), the tickets' client_id, the API keys' name
TEST_DATA = {
    "network": {"email_prefix": "cloud-", "email_domain": "@example.com", "prefix": "cloud-test-"},
    "demo": {"email_prefix": "demo-", "email_domain": "@example.org", "prefix": "demo-"},
    # the end-to-end tests' own members and demo data (e2e/conftest.py), not the other demo data
    "e2e": {"email_prefix": "demo-e2e", "email_domain": "@example.org", "prefix": "demo-e2e"},
}


def router(ctx, auth):
    api = APIRouter()

    @api.get("/admin/test/code", dependencies=[Depends(auth.root)])
    def last_code(account: str, purpose: schemas.CodePurpose):
        kind, address = ctx.account_of(account)
        code = getattr(ctx.senders.get(CHANNELS[kind]), "sent", {}).get((address, purpose))
        if code is None:
            raise HTTPException(404, "no code sent")
        return {"code": code}

    # also the console's session: the end-to-end tests run with the console's password only
    @api.post("/admin/test/cleanup", dependencies=[Depends(auth.admin)])
    def cleanup(body: schemas.TestCleanup, request: Request):
        mark = TEST_DATA[body.what]
        counts, revision = ctx.store.purge_test_data(
            lambda email: email.startswith(mark["email_prefix"]) and email.endswith(mark["email_domain"]),
            mark["prefix"], mark["prefix"], client_ip(request), signal_ids=body.signal_ids)
        ctx.save_snapshot()
        return dict(counts, revision=revision)

    return api
