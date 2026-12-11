# Test 1 result

2026-12-11T16:21:25+00:00 · Linux 7.0.0-44-generic · Python 3.14.4 · 29 passed, 3 failed, 0 skipped

| | Check | Detail |
|---|---|---|
| **FAIL** | TLS certificate | TimeoutError: _ssl.c:1063: The handshake operation timed out |
| ok | health | revision 44, p50 2824 ms |
| ok | web app page | HTTP 200 |
| ok | app config | HTTP 200 |
| ok | console page | HTTP 200 |
| ok | console security headers | default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src |
| ok | console files | 14 files |
| ok | console refuses other files |  |
| ok | signed out before | HTTP 401 {'code': 'console_signed_out', 'since': None} |
| ok | wrong password refused | HTTP 401 console_login_failed |
| ok | sign in | HTTP 200 |
| ok | cookie flags | HttpOnly, Secure, SameSite=strict, Path=/admin |
| ok | session | HTTP 200 |
| ok | overview | revision 44 |
| ok | stock search gzmt | 600519.XSHG 贵州茅台 1542.0, 3416 ms |
| ok | stock search 600519 | 600519.XSHG 贵州茅台 1542.0, 2662 ms |
| ok | stock search ndsd | 300750.XSHE 宁德时代 206.34, 2734 ms |
| ok | stock search without match | HTTP 200 |
| ok | cookie alone does nothing | HTTP 401 |
| ok | no snapshot from the console | HTTP 401 |
| ok | second sign-in | ended the first: True |
| ok | first browser signed out | HTTP 401 console_replaced |
| ok | sign out | logout HTTP 200, then 401 |
| ok | manual: console in a browser |  |
| ok | manual: console device limit |  |
| ok | manual: console stock picker | y |
| ok | manual: apk installed |  |
| **FAIL** | manual: refresh button | app端显示“刷新会员状态”，但是网页端不现实，而且点了都不刷新。 |
| ok | manual: fingerprint login |  |
| ok | manual: kline |  |
| ok | manual: notifications | 已登录，App关闭时也能受到通知。 |
| **FAIL** | manual: push end to end | 打开app时才能受到通知，关闭app时无法受到通知。 |
