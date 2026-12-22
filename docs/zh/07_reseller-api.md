# 中间商信号接口

给开通了中间商账户的合作方：不用跟仓助手 App，也能把信号接进他们自己的系统（交易软件、群机器人、自己的 App 或网站后台），和会员手机收到的一样快。

**中间商拿到什么。** 由管理后台生成：在中间商的面板里（会员 › 管理 › API 密钥），管理员勾选资金档位并生成密钥；弹窗只显示一次密钥，并保存接入说明——一个中文 HTML 文件，里面已经填好会员用的服务器地址（`FOLLOWAPP_APP_URL`）、密钥和它的资金档位。面板里也能保存不含密钥的说明，用来重新发送。说明里只出现会员用的服务器地址：没有指向本仓库的链接，也没有后台的地址。它唯一的一份在 `followapp/admin/static/js/resellerguide.js`；修改下列接口时要同步修改它。

**规则。**

- 一个中间商只有一个有效密钥；重新生成（换档位，或密钥泄露了）会立即吊销之前那个（`store.create_api_key`）。密钥的档位在生成时确定。
- 密钥读取它的档位的票（`ctx.bands_of`）：每张票都带 `band`；持仓按档位分开；账单接受 `?band=`（必须是密钥的档位之一，默认第一个）。
- 中间商不在有效期时停用（403，WebSocket 4403），不再是中间商时停用（401），被吊销时停用（401，已打开的连接收到 4401）。连接时密钥就不对的，WebSocket 握手直接被拒（HTTP 403）。
- 实时推送走 `wss://<服务器>/ws?token=<密钥>`（每 25 秒一次 `ping`，90 秒没有消息就关闭：4408）；HTTP 用 `Authorization: Bearer <密钥>`：`/api/me`（含 `bands`）、`/api/signals`、`/api/watch`、`/api/positions`、`/api/quotes`、`/api/kline`、`/api/statements`、`/api/signals/{id}/ack`（接口表见 docs/zh/02_follow_app.md）。

**验证**：2026-12-20 用说明里的 Python 接收程序和一个两档位的密钥，在本地服务器上跑过：其他档位的票不会收到；它的档位的票和监控池实时收到；服务器重启期间发布的票在重连后补上；撤回；连接期间密钥被吊销（4401）；错误的密钥。`tests/test_accounts.py`（`test_resellers_read_the_signals_with_a_member_key`）、`tests/test_console.py` 和 `e2e/test_console.py`（`test_a_resellers_key_is_made_and_revoked_in_its_panel`）持续检查这些。
