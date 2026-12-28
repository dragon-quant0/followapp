"""Live WebSocket connections of the apps, keyed by user id, with the device
each belongs to and when it last spoke (the app pings every 25 s while it is
on screen and closes the socket when it leaves the foreground); a reseller key's
connection has no device but the capital bands it reads."""

import asyncio
import logging
import time
from collections import defaultdict

logger = logging.getLogger("followapp.hub")

# a socket heard from this recently belongs to an app on screen
LIVE_SECONDS = 60


class SignalHub:
    def __init__(self, clock=time.monotonic):
        self._clients = defaultdict(dict)
        self._clock = clock

    def connect(self, user_id, websocket, device_id=None, bands=None):
        self._clients[user_id][websocket] = [device_id, self._clock(), bands]

    def seen(self, user_id, websocket):
        entry = self._clients.get(user_id, {}).get(websocket)
        if entry is not None:
            entry[1] = self._clock()

    def disconnect(self, user_id, websocket):
        self._clients[user_id].pop(websocket, None)
        if not self._clients[user_id]:
            del self._clients[user_id]

    def connected_users(self):
        return set(self._clients)

    def live_devices(self):
        """(user id, device id) of the apps on screen now: they get a ticket live, so
        they need no push."""
        now = self._clock()
        return {(user_id, device_id) for user_id, sockets in self._clients.items()
                for device_id, last, _ in sockets.values()
                if device_id and now - last <= LIVE_SECONDS}

    async def broadcast(self, user_ids, message, band=None, entitled=()):
        """Send to every open connection of the given users (the entitled members of the
        ticket's band), and to the reseller keys' that read band, of entitled users; returns
        how many got it."""
        members = set(user_ids)
        targets = [(user_id, websocket) for user_id, sockets in list(self._clients.items())
                   for websocket, (_, _, bands) in list(sockets.items())
                   if (user_id in members if bands is None else band in bands and user_id in entitled)]
        results = await asyncio.gather(*(websocket.send_json(message) for _, websocket in targets),
                                       return_exceptions=True)
        delivered = 0
        for (user_id, websocket), result in zip(targets, results):
            if isinstance(result, Exception):
                logger.info("drop websocket of user %s: %s", user_id, result)
                self.disconnect(user_id, websocket)
            else:
                delivered += 1
        return delivered
