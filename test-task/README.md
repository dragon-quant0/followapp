# 测试任务 2：Playwright 自动测试（后台 + 网页版）

在 Honor 电脑上（公司网络以外）对测试服务器跑端到端测试，不用再逐题输入。
这个分支就是 main 的代码加上本目录，测的就是已经部署的这一版。

需要 git 和 uv（没有的话：`curl -LsSf https://astral.sh/uv/install.sh | sh`，再开一个新终端）。

```bash
git fetch origin test/key/2
git checkout -B test/key/2 FETCH_HEAD
python3 test-task/run.py --push
```

- 只问一次后台密码（用户 admin，开发机 `deploy/cloud/local/server-test.env` 里的
  `FOLLOWAPP_CONSOLE_PASSWORD`），也可以先 `export E2E_CONSOLE_PASSWORD=...`。
- 自动测试：后台登录和单一会话、中文界面、股票提示和点选、发监控票/跟仓票/清仓票、
  会员等级随语言显示、套餐名额和收款码图片、报表和中文 CSV；网页版里登录、左右滑动
  切换标签、跟仓明细（价格在前、仓位在后）、自选填仓位和最多 4 只、刷新会员状态、
  K 线拖动、套餐名额。
- 会发布演示票（真实股票、实时价格），你的手机会收到推送；结束后自动删掉测试自己
  建的会员和票。不想收推送：`python3 test-task/run.py --no-publish --push`（网页版的
  测试会跳过）。
- 第一次运行会下载 Chromium。如果提示缺系统库：
  `uv run --group e2e playwright install --with-deps chromium`（要 sudo），再重跑。
- `--push` 把 `test-task/result.md`、`result.json` 和失败测试的截图推到
  `test/result/2`。结果里没有密码、cookie 和 IP 地址。
- 做完回到主分支：`git checkout main`。

如果 Honor 上有 agent，也可以让它直接运行上面三行命令。
