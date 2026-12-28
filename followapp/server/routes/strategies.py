"""The quant system's strategies (the strategy label of its tickets) with the capital band
the strategy code publishes to (its latest ticket's), and the admin's switch that pauses one:
its new tickets are refused (423) until it is resumed, the ones already published stay."""

from fastapi import APIRouter, Depends, HTTPException, Path, Request

from followapp import schemas
from followapp.server.context import PAUSED_STRATEGIES, client_ip


def router(ctx, auth):
    api = APIRouter()
    store = ctx.store

    def listing():
        stats, paused = store.strategy_stats(), ctx.paused_strategies()
        return [schemas.StrategyOut(name=name, paused=name in paused,
                                    tickets=stats.get(name, {}).get("tickets", 0),
                                    last_at=stats.get(name, {}).get("last_at"),
                                    band=stats.get(name, {}).get("band") or "")
                for name in sorted(set(stats) | paused)]

    @api.get("/admin/strategies", response_model=list[schemas.StrategyOut],
             dependencies=[Depends(auth.admin)])
    def strategies():
        return listing()

    @api.patch("/admin/strategies/{name}", response_model=list[schemas.StrategyOut])
    def pause(body: schemas.StrategyUpdate, request: Request,
              name: str = Path(min_length=1, max_length=schemas.STRATEGY_MAX),
              actor: str = Depends(auth.admin)):
        paused = ctx.paused_strategies()
        if body.paused and name not in paused and name not in store.strategy_stats():
            raise HTTPException(404, "no ticket has the strategy %s" % name)
        wanted = paused | {name} if body.paused else paused - {name}
        if wanted != paused:
            store.put_settings({PAUSED_STRATEGIES: sorted(wanted)}, client_ip(request), actor=actor)
            ctx.save_snapshot()
        return listing()

    return api
