"""Scoped API keys: publish (the quant system), member (a reseller's own
systems), admin. The key is shown once; the server keeps its SHA-256."""

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.memberships import TIERS
from followapp.server.auth import API_KEY_PREFIX
from followapp.server.context import client_ip, hash_key
from followapp.server.store import Conflict, NotFound

KEY_LETTERS = {"admin": "a", "publish": "p", "member": "m", "share": "s"}


def key_out(key):
    return schemas.ApiKeyOut(**{field: key[field] for field in schemas.ApiKeyOut.model_fields})


def router(ctx, auth):
    # not the console's session: a key outlives it (a stolen session must not mint one)
    api = APIRouter(dependencies=[Depends(auth.root)])
    store = ctx.store

    @api.get("/admin/keys", response_model=list[schemas.ApiKeyOut])
    def api_keys():
        return [key_out(key) for key in store.list_api_keys()]

    @api.post("/admin/keys", response_model=schemas.ApiKeyCreated)
    def create_api_key(body: schemas.ApiKeyCreate, request: Request):
        if body.scope == "member" and not TIERS[ctx.require_user(body.user_id)["tier"]].reseller:
            raise HTTPException(422, "member keys are for resellers")
        raw = "%s%s_%s" % (API_KEY_PREFIX, KEY_LETTERS[body.scope], secrets.token_urlsafe(32))
        key, revision = store.create_api_key({"name": body.name, "scope": body.scope,
                                              "user_id": body.user_id, "key_hash": hash_key(raw),
                                              "prefix": raw[:10]}, client_ip(request))
        ctx.save_snapshot()
        return schemas.ApiKeyCreated(revision=revision, key=raw, api_key=key_out(key))

    @api.delete("/admin/keys/{key_id}", response_model=schemas.ApiKeyMutation)
    def revoke_api_key(key_id: int, request: Request):
        try:
            key, revision = store.revoke_api_key(key_id, client_ip(request))
        except NotFound:
            raise HTTPException(404, "api key not found")
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return schemas.ApiKeyMutation(revision=revision, api_key=key_out(key))

    return api
