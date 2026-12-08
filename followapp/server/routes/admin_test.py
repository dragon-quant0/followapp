"""Only on a test server whose verification codes go to the log
(FOLLOWAPP_LOG_CODES=1): the network test (deploy/cloud/cloud_test.py), run on
GitHub Actions, reads the codes here instead of from the log."""

from fastapi import APIRouter, Depends, HTTPException

from followapp import schemas
from followapp.server.routes.accounts import CHANNELS


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.admin)])

    @api.get("/admin/test/code")
    def last_code(account: str, purpose: schemas.CodePurpose):
        kind, address = ctx.account_of(account)
        code = getattr(ctx.senders.get(CHANNELS[kind]), "sent", {}).get((address, purpose))
        if code is None:
            raise HTTPException(404, "no code sent")
        return {"code": code}

    return api
