# followapp — follow-trade signals for members

The trader publishes which stocks enter the watch pool, when to follow and
when to exit; paying members get the tickets on their phone. Server
(FastAPI + SQLite), admin console (a web UI, in English or Chinese, that the
server serves at /console/ with one built-in account, or locally; CLI;
Python API, also the quant system's entry point), and one Expo app for
Android, iOS and HarmonyOS.

```
├── Makefile               test / run / cloud / release (make help)
├── followapp/
│   ├── schemas.py         wire format (mirrored in mobile/src/core/types.ts)
│   ├── memberships.py     tiers: trial / mid / high / vip / vvip / reseller
│   ├── accounts.py        phone or email accounts
│   ├── positions.py       positions replayed from follow / exit tickets
│   ├── server/            followapp-server: API, registration codes, API keys, backups to COS
│   └── admin/             followapp-admin (web UI in admin/static/)
├── tests/                 server, admin, accounts, backups
├── deploy/                systemd unit, env template, Caddyfile
│   └── cloud/             Tencent Cloud: test VM, storage, network test (tccli, TAT)
├── mobile/                Expo app (Android / iOS / HarmonyOS)
├── docs/                  follow_app.md (the app), delivery, hosting, security, cloud, ci, distribution
└── .github/workflows/     ci.yml (tests), apps.yml (APK, iOS, HAP)
```

| Document | |
|---|---|
| [docs/follow_app.md](docs/follow_app.md) ([中文](docs/zh/follow_app.md)) | membership tiers, tickets, delivery, API, admin console, app |
| [docs/payments.md](docs/payments.md) ([中文](docs/zh/payments.md)) | selling memberships: plans, orders, payments recorded in the console, the revenue share |
| [docs/delivery.md](docs/delivery.md) ([中文](docs/zh/delivery.md)) | why the app with JPush, not the WeChat mini program or a browser extension; vendor channels and their limits |
| [docs/hosting.md](docs/hosting.md) ([中文](docs/zh/hosting.md)) | SMS codes without a company (Aliyun), Tencent Cloud and Aliyun server prices |
| [docs/security.md](docs/security.md) ([中文](docs/zh/security.md)) | TLS and pinning, accounts, codes, API keys, the server's secrets, storage and backups |
| [docs/account-security.md](docs/account-security.md) ([中文](docs/zh/account-security.md)) | the owner's steps: MFA, a sub-user's key for tccli, spending alerts, rotating the keys |
| [docs/testing.md](docs/testing.md) ([中文](docs/zh/testing.md)) | the tests: server, app core, end to end in a browser (Playwright), network, phone; demo data |
| [docs/cloud.md](docs/cloud.md) ([中文](docs/zh/cloud.md)) | the server on Tencent Cloud, the network test and its results, costs, production |
| [docs/ci.md](docs/ci.md) ([中文](docs/zh/ci.md)) | the workflows, their secrets, signing, Huawei's tools |
| [docs/distribution.md](docs/distribution.md) ([中文](docs/zh/distribution.md)) | getting the app onto Android, iPhone (no App Store) and HarmonyOS phones |

Local development:

```bash
cp deploy/followapp.env.example .env     # fill in FOLLOWAPP_SECRET, FOLLOWAPP_ADMIN_TOKEN, FOLLOWAPP_SERVER_URL=http://127.0.0.1:8800
echo FOLLOWAPP_LOG_CODES=1 >> .env       # registration codes go to the server log
make test
make server                              # terminal 1
make admin                               # terminal 2, opens the admin UI
FOLLOW_SERVERS=http://<your-lan-ip>:8800 make mobile-dev
```

The quant system publishes with a publish key:
`followapp-admin keys add quant --scope publish`, then
`FOLLOWAPP_SERVER_URL=... FOLLOWAPP_API_KEY=fk_p_... python -c "from followapp.admin.client import AdminClient; AdminClient.from_env().publish_signal('follow', '600519.XSHG', 20)"`.

Status: MVP. The server passes the network test on Tencent Cloud
(docs/cloud.md); CI builds a signed Android APK, an iOS simulator app and an
unsigned HarmonyOS HAP (docs/ci.md); not yet run on a phone.

**Compliance risk**: under the CSRC's provisions on stock-recommendation
software (荐股软件), software that gives buy/sell timing on specific
securities for a direct or indirect benefit is securities investment
advisory business and needs the CSRC licence; unlicensed operation is
investigated and punished, and prosecuted where it is a crime. They also
forbid exaggerated publicity and promised returns, and require the fees to
go into the company's account. This project, as built, has no licence and
takes payments to the trader in person (docs/follow_app.md §10.1).
