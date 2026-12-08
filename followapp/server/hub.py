"""Live WebSocket connections of the mobile apps, keyed by user id."""

import asyncio
import logging
from collections import defaultdict

logger = logging.getLogger("followapp.hub")


class SignalHub:
    def __init__(self):
        self._clients = defaultdict(set)

    def connect(self, user_id, websocket):
        self._clients[user_id].add(websocket)

    def disconnect(self, user_id, websocket):
        self._clients[user_id].discard(websocket)
        if not self._clients[user_id]:
            del self._clients[user_id]

    def connected_users(self):
        return set(self._clients)

    async def broadcast(self, user_ids, message):
        """Send to every open connection of the given users; returns how many got it."""
        targets = [(user_id, websocket) for user_id in user_ids
                   for websocket in list(self._clients.get(user_id, ()))]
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
