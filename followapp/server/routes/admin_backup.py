"""The admin console's backup and restore of the whole server: the admin token
only, not the console's session on the server."""

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.server.context import client_ip, logger
from followapp.server.store import Conflict


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.root)])
    store = ctx.store

    @api.get("/admin/snapshot", response_model=schemas.Snapshot)
    def snapshot():
        return store.export_snapshot()

    @api.post("/admin/restore", response_model=schemas.Mutation)
    def restore(body: schemas.RestoreRequest, request: Request):
        try:
            revision = store.import_snapshot(body.snapshot.model_dump(mode="json"),
                                             force=body.force, ip=client_ip(request))
        except Conflict as exc:
            raise HTTPException(409, str(exc))
        ctx.save_snapshot()
        logger.warning("restored snapshot revision %s (%d users, %d signals)", revision,
                       len(body.snapshot.users), len(body.snapshot.signals))
        return schemas.Mutation(revision=revision)

    return api
