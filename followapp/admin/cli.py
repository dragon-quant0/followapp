"""followapp-admin: command line for the admin console.

Configuration comes from the environment (or a .env file you load):
  FOLLOWAPP_SERVER_URL    e.g. https://api.dragon-quant0.site
  FOLLOWAPP_ADMIN_TOKEN   the server's admin token
  FOLLOWAPP_BACKUP_DIR    local backup mirror (default ~/.followapp/backup)

Device limit 0 means any number of devices (the reseller default).
"""

import argparse
import base64
import json
import logging
import os
import sys
import threading
import webbrowser
from datetime import date

from followapp.admin import demo
from followapp.admin.client import AdminClient, AdminError
from followapp.admin.mirror import Mirror
from followapp.admin.web import create_admin_ui
from followapp.codes import looks_like_code, normalize_code
from followapp.memberships import TIERS

TIER_HELP = ", ".join("%s %s" % (tier, rule.label) for tier, rule in TIERS.items())
BAND_HELP = ("a capital band the ticket goes to (b1 50万以下, b2 50–200万, ...), a ticket each; "
             "repeat it for more bands")
LOG_LEVELS = ("debug", "info", "warning", "error")


def _client(args):
    server = args.server or os.environ.get("FOLLOWAPP_SERVER_URL")
    token = os.environ.get("FOLLOWAPP_ADMIN_TOKEN")
    if not server or not token:
        sys.exit("set FOLLOWAPP_SERVER_URL (or --server) and FOLLOWAPP_ADMIN_TOKEN")
    backup_dir = args.backup_dir or os.environ.get(
        "FOLLOWAPP_BACKUP_DIR", os.path.join(os.path.expanduser("~"), ".followapp", "backup"))
    return AdminClient(server, token, mirror=Mirror(backup_dir))


def _print(data):
    print(json.dumps(data, ensure_ascii=False, indent=1, default=str))


def cmd_web(client, args):
    import uvicorn
    app = create_admin_ui(client)
    url = "http://127.0.0.1:%d/" % args.port
    if args.open:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    print("admin UI on %s (open it in a browser; Ctrl+C to stop)" % url, flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level=args.log_level)


def cmd_status(client, args):
    overview = client.overview()
    overview["backup_revision"] = client.mirror.latest_revision()
    _print(overview)


def cmd_users(client, args):
    if args.users_cmd == "list":
        for user in client.list_users():
            print("%4d  %-24s %-8s %-8s %-8s %-10s devices=%-3s entitled=%-5s %s" % (
                user["id"], user["phone"] or user["email"], user["name"], user["tier"],
                user["status"], "lifetime" if user["lifetime"] else user["paid_until"],
                user["device_limit"] or "any", user["entitled"], user["note"]))
    elif args.users_cmd == "add":
        if not args.phone and not args.email:
            raise AdminError("give --phone or --email")
        _print(client.create_user(args.phone or args.email, args.password, args.tier,
                                  months=args.months, paid_until=args.paid_until,
                                  paid=args.paid, start_on=args.start_on, name=args.name,
                                  address=args.address, note=args.note,
                                  referred_by=args.referred_by, device_limit=args.devices,
                                  email=args.email if args.phone else None))
    elif args.users_cmd == "set":
        fields = {key: getattr(args, key) for key in ("status", "tier", "paid_until", "name",
                                                      "password", "note", "address",
                                                      "onboarded_on", "referred_by", "phone",
                                                      "email")
                  if getattr(args, key) is not None}
        if args.devices is not None:
            fields["device_limit"] = args.devices
        _print(client.update_user(args.user_id, fields))
    elif args.users_cmd == "renew":
        _print(client.renew(args.user_id, periods=args.periods or 0, months=args.months, note=args.note))
    elif args.users_cmd == "devices":
        _print(client.devices(args.user_id))
    elif args.users_cmd == "unbind":
        _print(client.unbind(args.user_id, args.device_id))
    elif args.users_cmd == "payments":
        _print(client.payments(args.user_id))
    elif args.users_cmd == "audit":
        for row in client.audit(args.user_id, args.limit):
            print(row["at"], row["actor"], row["action"], json.dumps(row["detail"],
                                                                     ensure_ascii=False), row["ip"])


def cmd_keys(client, args):
    if args.keys_cmd == "list":
        for key in client.api_keys():
            print("%3d  %-16s %-8s member=%-4s bands=%-8s %s  by %-8s last used %s%s" % (
                key["id"], key["name"], key["scope"], key["user_id"] or "", ",".join(key["bands"]) or "-",
                key["prefix"], key["created_by"] or "?", key["last_used_at"] or "never",
                "  [revoked]" if key["revoked_at"] else ""))
    elif args.keys_cmd == "add":
        created = client.create_key(args.name, args.scope, args.user_id, args.band or ())
        print("key %d (%s): %s" % (created["api_key"]["id"], args.scope, created["key"]))
        print("shown only now: the server keeps its hash")
    elif args.keys_cmd == "revoke":
        _print(client.revoke_key(args.key_id))


def cmd_partners(client, args):
    if args.partners_cmd == "list":
        for partner in client.partners():
            print("%3d  %-12s %-8s member=%-4s %5.1f%%  %s" % (
                partner["id"], partner["name"], partner["kind"], partner["user_id"] or "",
                partner["commission_pct"], partner["contact"]))
    elif args.partners_cmd == "add":
        _print(client.create_partner(args.name, args.kind, args.commission, user_id=args.user_id,
                                     contact=args.contact, note=args.note))
    elif args.partners_cmd == "report":
        _print(client.partner_report(args.partner_id, args.start, args.end))


def resolve_stock(client, text):
    """A code is taken as is; pinyin initials or a name must match exactly one stock."""
    if looks_like_code(text):
        return normalize_code(text)
    hits = client.search_stocks(text, 10)
    exact = [hit for hit in hits if hit["pinyin"] == text.lower() or hit["name"] == text]
    if len(exact) == 1 or len(hits) == 1:
        return (exact or hits)[0]["code"]
    if not hits:
        raise AdminError("no stock matches %r" % text)
    raise AdminError("%r is ambiguous: %s" % (text, ", ".join(
        "%s %s" % (hit["code"], hit["name"]) for hit in hits)))


def _watch_item(client, text):
    stock, _, note = text.partition(":")
    return {"code": resolve_stock(client, stock), "note": note}


def cmd_stock(client, args):
    if args.stock_cmd == "search":
        for hit in client.search_stocks(args.query, args.limit):
            print("%-12s %-10s %-12s %-5s %s %s" % (
                hit["code"], hit["name"], hit["pinyin"], hit["kind"], hit["price"] or "",
                "" if hit["change_pct"] is None else "%+.2f%%" % hit["change_pct"]))
    else:
        codes = [resolve_stock(client, text) for text in args.stocks]
        for quote in client.quotes(codes):
            print("%-12s %-10s %10.3f %+6.2f%%  %s" % (quote["code"], quote["name"],
                                                       quote["price"], quote["change_pct"],
                                                       quote["time"]))


def cmd_signal(client, args):
    if args.signal_cmd == "list":
        for signal in client.list_signals(args.limit):
            result = ("%+.2f%% vs %.2f %dd" % (signal["change_pct"], signal["entry_price"],
                                               signal["held_days"])
                      if signal["change_pct"] is not None else "")
            print("%5d  %s  %-6s %-12s %-8s %5.1f%%  %-8s %s%s" % (
                signal["id"], signal["created_at"], signal["action"], signal["code"],
                signal["name"], signal["position_pct"], signal["price_ref"] or "", result,
                "  [retracted]" if signal["retracted"] else ""))
    elif args.signal_cmd == "watch":
        items = [_watch_item(client, item) for item in args.items]
        _print(client.publish_watch(items, args.band, days=args.days, strategy=args.strategy,
                                    note=args.note, client_id=args.client_id))
    elif args.signal_cmd in ("follow", "add", "reduce", "clear"):
        position = 0.0 if args.signal_cmd == "clear" else args.position_pct
        _print(client.publish_signal(args.signal_cmd, resolve_stock(client, args.stock), position,
                                     args.band, args.price, name=args.name, note=args.note,
                                     strategy=args.strategy, client_id=args.client_id))
    elif args.signal_cmd == "retract":
        _print(client.retract_signal(args.signal_id, args.reason))


def cmd_positions(client, args):
    for position in client.positions():
        print("%-4s %-12s %-8s %5.1f%%  avg %.3f  since %s" % (
            position.get("band", ""), position["code"], position["name"], position["position_pct"],
            position["entry_price"], position["opened_at"]))


def cmd_backup(client, args):
    print("backed up revision %s to %s" % (client.backup(adopt=args.adopt), client.mirror.directory))


def cmd_restore(client, args):
    snapshot = None
    if args.snapshot:
        with open(args.snapshot, encoding="utf-8") as handle:
            snapshot = json.load(handle)
    revision = client.restore(snapshot, force=args.force)
    print("restored revision %s; now backing up from the server again" % revision)
    # the server now holds the snapshot's database: the backup follows it
    client.backup(adopt=True)


def cmd_backup_decrypt(args):
    from followapp.server.backup import BackupError, decrypt
    key = os.environ.get("FOLLOWAPP_BACKUP_KEY", "")
    if args.key_file:
        with open(args.key_file, encoding="utf-8") as handle:
            key = handle.read().strip()
    if not key:
        sys.exit("set FOLLOWAPP_BACKUP_KEY or --key-file")
    with open(args.file, "rb") as handle:
        try:
            snapshot = decrypt(base64.b64decode(key), handle.read())
        except BackupError as exc:
            sys.exit("error: %s" % exc)
    print(json.dumps(snapshot, ensure_ascii=False))


def build_parser():
    parser = argparse.ArgumentParser(prog="followapp-admin", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--server", help="server URL (default $FOLLOWAPP_SERVER_URL)")
    parser.add_argument("--backup-dir", help="backup mirror directory")
    parser.add_argument("--log-level", choices=LOG_LEVELS, default="error",
                        help="what is logged: error (default), warning, info (every request to the "
                             "server and, with web, from the browser), debug")
    sub = parser.add_subparsers(dest="command", required=True)

    web = sub.add_parser("web", help="the admin UI on localhost: prints its address")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--open", action="store_true", help="also open it in the default browser")
    sub.add_parser("status", help="server overview and backup revision")

    users = sub.add_parser("users", help="manage members")
    users_sub = users.add_subparsers(dest="users_cmd", required=True)
    users_sub.add_parser("list")
    add = users_sub.add_parser("add", help="open a membership: " + TIER_HELP)
    add.add_argument("--phone")
    add.add_argument("--email")
    add.add_argument("--password", help="default: none, the member sets one by registering in the app")
    add.add_argument("--tier", required=True, choices=list(TIERS))
    add.add_argument("--months", type=int, help="default: the tier's (1 / 3 / 12)")
    add.add_argument("--paid-until", type=date.fromisoformat)
    add.add_argument("--paid", action="store_true",
                     help="the member paid the tier's plan: its price and term are recorded")
    add.add_argument("--start-on", type=date.fromisoformat)
    add.add_argument("--name", default="")
    add.add_argument("--address", default="")
    add.add_argument("--note", default="")
    add.add_argument("--referred-by", type=int, help="partner id")
    add.add_argument("--devices", type=int,
                     help="device limit (default: the tier's, 1; reseller 0 = any number)")
    update = users_sub.add_parser("set")
    update.add_argument("user_id", type=int)
    update.add_argument("--status", choices=["active", "paused", "disabled"])
    update.add_argument("--tier", choices=list(TIERS))
    update.add_argument("--phone")
    update.add_argument("--email")
    update.add_argument("--paid-until", type=date.fromisoformat)
    update.add_argument("--onboarded-on", type=date.fromisoformat)
    update.add_argument("--name")
    update.add_argument("--password")
    update.add_argument("--address")
    update.add_argument("--note")
    update.add_argument("--referred-by", type=int)
    update.add_argument("--devices", type=int)
    renew = users_sub.add_parser("renew")
    renew.add_argument("user_id", type=int)
    paid_or_not = renew.add_mutually_exclusive_group(required=True)
    paid_or_not.add_argument("--periods", type=int, help="terms of the member's plan paid, each at its price")
    paid_or_not.add_argument("--months", type=int, help="months added with no money")
    renew.add_argument("--note", default="")
    for name in ("devices", "payments"):
        command = users_sub.add_parser(name)
        command.add_argument("user_id", type=int)
    unbind = users_sub.add_parser("unbind", help="unbind one device (or all) of a member")
    unbind.add_argument("user_id", type=int)
    unbind.add_argument("device_id", nargs="?")
    audit = users_sub.add_parser("audit")
    audit.add_argument("user_id", type=int, nargs="?")
    audit.add_argument("--limit", type=int, default=50)

    keys = sub.add_parser("keys", help="API keys: publish (the quant system), member (a "
                                       "reseller's own access), admin")
    keys_sub = keys.add_subparsers(dest="keys_cmd", required=True)
    keys_sub.add_parser("list")
    key_add = keys_sub.add_parser("add")
    key_add.add_argument("name")
    key_add.add_argument("--scope", required=True, choices=["publish", "member", "admin"])
    key_add.add_argument("--user-id", type=int, help="the reseller, for --scope member")
    key_add.add_argument("--band", action="append",
                         help="a band the reseller's key reads, repeated for more (default: the reseller's "
                              "own); a new key replaces the reseller's key before")
    key_revoke = keys_sub.add_parser("revoke")
    key_revoke.add_argument("key_id", type=int)

    partners = sub.add_parser("partners", help="referral partners and commissions")
    partners_sub = partners.add_subparsers(dest="partners_cmd", required=True)
    partners_sub.add_parser("list")
    partner_add = partners_sub.add_parser("add")
    partner_add.add_argument("--name", required=True)
    partner_add.add_argument("--kind", required=True, choices=["customer", "team", "platform"])
    partner_add.add_argument("--user-id", type=int, help="the member, for kind=customer")
    partner_add.add_argument("--commission", type=float, default=0, help="commission %%")
    partner_add.add_argument("--contact", default="")
    partner_add.add_argument("--note", default="")
    report = partners_sub.add_parser("report")
    report.add_argument("partner_id", type=int)
    report.add_argument("--start", type=date.fromisoformat)
    report.add_argument("--end", type=date.fromisoformat)

    stock = sub.add_parser("stock", help="find stocks by code or pinyin initials, live quotes")
    stock_sub = stock.add_subparsers(dest="stock_cmd", required=True)
    search = stock_sub.add_parser("search", help="e.g. gzmt, 600519, cybetf")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=10)
    quote = stock_sub.add_parser("quote")
    quote.add_argument("stocks", nargs="+", help="codes or pinyin initials")

    signal = sub.add_parser("signal", help="watch list, follow and exit tickets; a STOCK is a "
                                           "code (600519) or pinyin initials (gzmt)")
    signal_sub = signal.add_subparsers(dest="signal_cmd", required=True)
    listing = signal_sub.add_parser("list")
    listing.add_argument("--limit", type=int, default=30)
    watch = signal_sub.add_parser("watch", help="put stocks into the watch pool: STOCK[:NOTE] ...")
    watch.add_argument("items", nargs="+")
    watch.add_argument("--days", type=int, default=5)
    watch.add_argument("--band", action="append", required=True, help=BAND_HELP)
    watch.add_argument("--strategy", default="")
    watch.add_argument("--note", default="")
    watch.add_argument("--client-id")
    for action in ("follow", "add", "reduce", "clear"):
        trade = signal_sub.add_parser(action)
        trade.add_argument("stock")
        if action != "clear":
            trade.add_argument("position_pct", type=float, help="target position %%")
        trade.add_argument("--price", type=float,
                           help="entry / exit price (default: the real-time price)")
        trade.add_argument("--name", default="")
        trade.add_argument("--band", action="append", required=True, help=BAND_HELP)
        trade.add_argument("--strategy", default="")
        trade.add_argument("--note", default="")
        trade.add_argument("--client-id")
    retract = signal_sub.add_parser("retract")
    retract.add_argument("signal_id", type=int)
    retract.add_argument("--reason", default="")

    sub.add_parser("positions", help="open follow positions")
    backup = sub.add_parser("backup", help="pull a snapshot into the local backup now")
    backup.add_argument("--adopt", action="store_true",
                        help="also when the server holds another database (reset on purpose): the "
                             "backup moves aside into previous/ first")
    restore = sub.add_parser("restore", help="fill a new server from the local backup")
    restore.add_argument("--snapshot", help="snapshot file (default: latest local backup)")
    restore.add_argument("--force", action="store_true", help="overwrite a non-empty server")
    decrypt = sub.add_parser("backup-decrypt", help="a server backup from COS (.json.gz.enc) as "
                                                    "snapshot JSON on stdout, for restore --snapshot")
    decrypt.add_argument("file")
    decrypt.add_argument("--key-file", help="the backup key (default $FOLLOWAPP_BACKUP_KEY)")
    demo_cmd = sub.add_parser("demo", help="demo data on a test server: members over the last months, "
                                           "orders, tickets on real stocks (followapp/admin/demo.py)")
    demo_cmd.add_argument("--plans", action="store_true", help="also set the demo plans' prices and seats")
    demo_cmd.add_argument("--clear", action="store_true", help="remove all demo data instead")
    return parser


def cmd_demo(client, args):
    if args.clear:
        removed = demo.clear(client)
        print("removed %(members)d demo members, %(tickets)d tickets" % removed)
        return
    made = demo.seed(client, plans=args.plans)
    print("demo %(run)s: %(members)d members, %(payments)d payments, %(orders)d orders, %(tickets)d tickets"
          % made)
    for item in made["skipped"]:
        print("  skipped %s" % item)


COMMANDS = {"web": cmd_web, "status": cmd_status, "users": cmd_users, "keys": cmd_keys,
            "partners": cmd_partners,
            "stock": cmd_stock, "signal": cmd_signal, "positions": cmd_positions,
            "backup": cmd_backup, "restore": cmd_restore, "demo": cmd_demo}


def main(argv=None):
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=args.log_level.upper(), format="%(levelname)s %(message)s")
    if args.command == "backup-decrypt":
        return cmd_backup_decrypt(args)
    client = _client(args)
    try:
        COMMANDS[args.command](client, args)
    except AdminError as exc:
        sys.exit("error: %s" % exc)


if __name__ == "__main__":
    main()
