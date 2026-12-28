"""The admin's capital bands (followapp/bands.py): their names, order and capacity, whether
new members may choose them, and how many members each holds."""

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request

from followapp import schemas
from followapp.server.context import client_ip
from followapp.server.store import Conflict, NotFound


def router(ctx, auth):
    api = APIRouter(dependencies=[Depends(auth.admin)])
    store = ctx.store

    def counts():
        """(seats, members, entitled members) by band."""
        users, provisional = store.list_users(), ctx.provisional()
        return (ctx.band_seats(), Counter(user["band"] for user in users),
                Counter(user["band"] for user in users if ctx.is_entitled(user, provisional)))

    def band_out(band, seats, members, entitled):
        return schemas.BandOut(**band, taken=seats[band["key"]]["taken"], left=seats[band["key"]]["left"],
                               members=members[band["key"]], entitled=entitled[band["key"]])

    @api.get("/admin/bands", response_model=list[schemas.BandOut])
    def bands():
        numbers = counts()
        return [band_out(band, *numbers) for band in store.list_bands()]

    @api.post("/admin/bands", response_model=schemas.BandOut)
    def add(body: schemas.BandCreate, request: Request):
        band, _ = store.add_band(body.model_dump(exclude_none=True), client_ip(request))
        ctx.save_snapshot()
        return band_out(band, *counts())

    @api.patch("/admin/bands/{key}", response_model=schemas.BandOut)
    def update(key: str, body: schemas.BandUpdate, request: Request):
        try:
            band, _ = store.update_band(key, body.model_dump(exclude_unset=True), client_ip(request))
        except NotFound:
            raise HTTPException(404, "no such band")
        ctx.save_snapshot()
        return band_out(band, *counts())

    @api.delete("/admin/bands/{key}", response_model=schemas.Mutation)
    def delete(key: str, request: Request):
        """Only a band nothing uses (409 with what uses it: close it to new members instead), and
        not the default band."""
        try:
            revision = store.delete_band(key, client_ip(request))
        except NotFound:
            raise HTTPException(404, "no such band")
        except Conflict as exc:
            uses = exc.args[0]
            raise HTTPException(409, {"code": "band_in_use", "uses": uses} if isinstance(uses, dict)
                                else {"code": "band_default", "message": str(uses)})
        ctx.save_snapshot()
        return schemas.Mutation(revision=revision)

    return api
