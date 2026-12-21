# 测试

英文原文：[../10_testing.md](../10_testing.md)，两份一起更新，以英文为准。

| 层 | 测什么 | 在哪里 | 怎么运行 |
|---|---|---|---|
| 服务器 | API、账户、自选、套餐和名额、备份、管理控制台的账号、演示数据、JoinQuant 客户端（`clients/`） | `tests/`（pytest，193 个测试） | `make test-server`，CI 的 `server` |
| App 核心 | 不需要手机就能测的 App 数据和规则：交易、自选、图表、滑动切换、月份、交易日的各个时段 | `mobile/src/core/core.test.ts`（19 个测试） | `make test-mobile`，CI 的 `mobile` |
| 端到端 | 在真实浏览器里、对着真实服务器测试管理控制台和会员的网页版 | `e2e/`（Playwright，18 个测试） | `make e2e`，CI 的 `e2e`；`make e2e-remote` 针对测试服务器 |
| 网络 | 从互联网访问已部署的服务器：TLS、注册、设备、实时送达、备份 | `deploy/cloud/cloud_test.py` | `make cloud-test`（docs/zh/04_cloud.md） |
| 手机 | 只有在手机上才能看到的：指纹、App 关闭时的通知、HarmonyOS | 负责人荣耀电脑上的测试任务（AGENTS.md） | 手动 |

## 端到端测试（`e2e/`）

Playwright 驱动 Chromium。`make e2e` 构建网页版（`make web`），用当前检出的代码启动一个服务器（`e2e/server.py`：真实的服务器程序，配上六只真实股票、价格固定的假行情，按测试部署运行，网页版放在它自己的地址上，和 Caddy 提供服务的方式一样），填入演示数据，然后运行：

- 管理控制台（`test_console.py`）：登录、密码错误、切换语言、同一时间只有一个会话（第二次登录会让第一个浏览器退出登录）、服务器上的管理控制台里没有 API 密钥也没有策略字段；按拼音和代码提示股票、提示可以点击、“无匹配”；发布监控池和跟仓 / 清仓信号（每个信号一个标签）；等级名称的英文和中文、到期日一列足够宽；每个套餐的名额，以及用任意图片（1200 px 的 BMP）作收款码；带演示付款的营收报表及其中文 CSV；按勾选的档位给中间商生成密钥，随之保存接入说明（含密钥和档位，没有仓库链接），重新生成后旧密钥失效，吊销，不含密钥的说明；操作日志不超出面板，较长的详情可以点开；在收益分成里添加并删除一项固定支出；打开「会员」页后角标消失；对某个会员的一台设备打开「开通 / 续费」；地址里的标签页在确认登录状态前不显示。
- 这台电脑上的管理控制台（`test_local_console.py`，`followapp-admin web` 加管理令牌）：每个标签页都能加载，有 API 密钥标签页，没有退出按钮；网页后台生成的密钥和添加的会员在这里显示为网页后台所为，会员能打开，密钥能吊销。
- 网页版（`test_webapp.py`，手机大小的页面，支持触摸）：登录；在 监控池 / 跟仓 / 自选 之间滑动；一笔交易的信号中价格显示在仓位前面；添加自选时询问仓位（留空为 30 %），最多四只；修改仓位；刷新会员状态 显示刷新时间；把 K 线拖到更早的日期，再用 最新 回来；监控池不显示天数；后台打开「开通 / 续费」后才有套餐及其名额（之前不显示）；菜单第一项是 我的账户，退出登录 前先确认。

失败的测试会在 `e2e/results/` 里留下截图（CI 会上传）。

**针对测试服务器**（要在能访问它的网络里运行；公司网络访问不了，见 docs/zh/04_cloud.md）：

```bash
E2E_BASE_URL=https://test-<instance id>.dragon-quant0.site E2E_CONSOLE_PASSWORD=... make e2e-remote   # the VM's own name: console and web app
# also the tests that publish tickets and seed demo data (every member's phone gets them):
E2E_BASE_URL=... E2E_CONSOLE_PASSWORD=... E2E_PUBLISH=1 make e2e-remote
```

它会登录管理控制台（把已经登录在那里的人挤下线），用随机密码创建会员 `demo-e2e-…@example.org`（需要管理令牌 `E2E_ADMIN_TOKEN`：管理控制台不能设置会员的密码；没有这个令牌时跳过这些测试），最后删除它创建的东西：它的会员和演示数据，以及按 id 删除它通过管理控制台发布的信号（`{"what": "e2e", "signal_ids": [...]}`；其他演示数据保留）。修改设置的测试（收款码、套餐的名额、套餐是否在售）会把设置改回去，测试失败时也一样。它像浏览器一样忽略代理变量，连接失败会重试，等待时间也更长（适应慢速或经过代理的线路）。测试失败时既不打印管理控制台的密码，也不打印会员的密码。第一次运行时，Playwright 的浏览器可能需要系统库：`uv run --group e2e playwright install --with-deps chromium`（会要求 sudo）。

## 演示数据

`followapp-admin demo`（`followapp/admin/demo.py`）给测试服务器填入数据：过去六个月里加入的各等级会员、续费、一个合作方、两笔待确认的订单、一个由六只真实股票组成的监控池，以及按实时价格生成的跟仓 / 加仓 / 减仓 / 清仓信号（跳过已经持有的股票）。`--plans` 还会设置演示套餐的价格和名额；`--clear` 删除每一次演示运行的数据。会员账号是 `demo-<run>-<n>@example.org`（保留域名：收不到任何邮件），密码随机生成，只用一次，不在任何地方保存；信号带有 client_id `demo-…`。这些信号和其他信号一样会送到每个会员的手机上。

网络测试结束时会删除它自己创建的会员、信号和密钥（`POST /admin/test/cleanup {"what": "network"}`，仅限测试服务器）。
