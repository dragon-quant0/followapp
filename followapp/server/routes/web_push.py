"""The web app's Web Push subscription of the device it runs on."""

from fastapi import APIRouter, Depends, HTTPException

from followapp import schemas
from followapp.server.webpush import push_service_endpoint


def router(ctx, auth):
    api = APIRouter()
    store = ctx.store

    @api.put("/api/web-push")
    def subscribe(body: schemas.WebPushSubscription, session=Depends(auth.current_session)):
        user, device_id = session
        if device_id.startswith("key:"):
            raise HTTPException(403, "an API key has no device")
        if not push_service_endpoint(body.endpoint):
            raise HTTPException(422, {"code": "not_a_push_service"})
        store.set_web_push(user["id"], device_id, {"endpoint": body.endpoint,
                                                   "p256dh": body.keys.p256dh,
                                                   "auth": body.keys.auth, "origin": body.origin})
        return {"ok": True}

    @api.delete("/api/web-push")
    def unsubscribe(session=Depends(auth.current_session)):
        user, device_id = session
        if not device_id.startswith("key:"):
            store.set_web_push(user["id"], device_id, None)
        return {"ok": True}

    return api
