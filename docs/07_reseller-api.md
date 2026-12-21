# The reseller's signal API

For partners with a reseller (中间商) account: the signals in their own systems (a trading
tool, a group bot, their own app or website) without the 跟仓助手 app, as fast as the
members' phones get them.

**What the reseller gets.** The console makes it: in the reseller's panel (Members ›
manage › API keys) the admin ticks the capital bands and creates the key; the dialog shows
the key once and saves the guide, one HTML file in Chinese with the members' server address
(`FOLLOWAPP_APP_URL`), the key and its bands filled in. The panel saves the guide without
the key too, to send again. The guide names nothing but the members' address: no link to
this repository, no console address. Its only copy is
`followapp/admin/static/js/resellerguide.js`; keep it in step with the routes below.

**The rules.**

- A reseller has one live key; a new one (other bands, or a leak) revokes the one before
  at once (`store.create_api_key`). Its bands are fixed when it is made.
- The key reads the tickets of its bands (`ctx.bands_of`): each ticket carries its `band`;
  positions are per band; statements take `?band=` (one of the key's, the first by default).
- It stops while the reseller is not entitled (403, WebSocket 4403) or no longer a reseller
  (401), and when revoked (401, or 4401 on an open connection). A key wrong when connecting
  is refused in the WebSocket handshake (HTTP 403).
- Live over `wss://<server>/ws?token=<key>` (a `ping` every 25 seconds, closed after 90
  silent ones: 4408); over HTTP `Authorization: Bearer <key>`: `/api/me` (with `bands`),
  `/api/signals`, `/api/watch`, `/api/positions`, `/api/quotes`, `/api/kline`,
  `/api/statements`, `/api/signals/{id}/ack` (docs/02_follow_app.md has the API table).

**Checked** on 2026-12-20 against a local server with the guide's own Python receiver and a
key for two bands: the other band's ticket left out, a ticket and a watch list of its bands
live, a restart with a ticket published meanwhile (fetched after the reconnect), a
withdrawal, a key revoked while connected (4401), a wrong key. `tests/test_accounts.py`
(`test_resellers_read_the_signals_with_a_member_key`), `tests/test_console.py` and
`e2e/test_console.py` (`test_a_resellers_key_is_made_and_revoked_in_its_panel`) keep them.
