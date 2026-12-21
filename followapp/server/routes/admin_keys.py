"""Scoped API keys: publish (the quant system), member (a reseller's own
systems: the capital bands chosen for it, one live key a reseller), admin. The key is
shown once; the server keeps its SHA-256 and who made it. Only the admin token makes them
here; the console makes a reseller's (routes/admin_users.py) and the revenue share's
read-only links (routes/shares.py)."""

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.memberships import TIERS
from followapp.server.auth import API_KEY_PREFIX, key_bands
from followapp.server.context import client_ip, hash_key
from followapp.server.store import Conflict, NotFound

KEY_LETTERS = {"admin": "a", "publish": "p", "member": "m", "share": "s"}


def key_out(key):
    fields = {field: key[field] for field in schemas.ApiKeyOut.model_fields if field != "bands"}
    return schemas.ApiKeyOut(**fields, bands=key_bands(key))


def make_key(store, scope, name, ip, actor, user_id=None, bands=()):
    """A new key: (the key itself, shown once; its row; the revision)."""
    raw = "%s%s_%s" % (API_KEY_PREFIX, KEY_LETTERS[scope], secrets.token_urlsafe(32))
    key, revision = store.create_api_key({"name": name, "scope": scope, "user_id": user_id,
                                          "key_hash": hash_key(raw), "prefix": raw[:10],
                                          "bands": list(bands)}, ip, actor)
    return raw, key, revision


def reseller_key(ctx, user_id, bands, ip, actor, name=""):
    """A reseller's key for the bands (none: its own); it replaces the reseller's key before."""
    user = ctx.require_user(user_id)
    if not TIERS[user["tier"]].reseller:
        raise HTTPException(422, {"code": "not_a_reseller", "message": "member keys are for resellers"})
    bands = list(dict.fromkeys(bands)) or [user["band"]]
    for band in bands:
        ctx.require_band(band)
    return make_key(ctx.store, "member", name or user["name"] or user["phone"] or user["email"] or "#%d" % user_id,
                    ip, actor, user_id, bands)


def router(ctx, auth):
    # not the console's session: a key outlives it (a stolen session must not mint one)
    api = APIRouter(dependencies=[Depends(auth.root)])
    store = ctx.store

    @api.get("/admin/keys", response_model=list[schemas.ApiKeyOut])
    def api_keys():
        return [key_out(key) for key in store.list_api_keys()]

    @api.post("/admin/keys", response_model=schemas.ApiKeyCreated)
    def create_api_key(body: schemas.ApiKeyCreate, request: Request, actor: str = Depends(auth.root)):
        if body.scope == "member":
            raw, key, revision = reseller_key(ctx, body.user_id, body.bands, client_ip(request), actor, body.name)
        else:
            raw, key, revision = make_key(store, body.scope, body.name, client_ip(request), actor)
        ctx.save_snapshot()
        return schemas.ApiKeyCreated(revision=revision, key=raw, api_key=key_out(key))

    @api.delete("/admin/keys/{key_id}", response_model=schemas.ApiKeyMutation)
    def revoke_api_key(key_id: int, request: Request, actor: str = Depends(auth.root)):
        try:
            key, revision = store.revoke_api_key(key_id, client_ip(request), actor)
        except NotFound:
            raise HTTPException(404, "api key not found")
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        return schemas.ApiKeyMutation(revision=revision, api_key=key_out(key))

    return api
