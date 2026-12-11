# 测试任务 1：服务器上的管理后台 + APK v0.3.0-test.7

在**公司网络以外**的电脑上运行（公司的 Zscaler 拦截 `dragon-quant0.site`）。
需要 git 和 Python 3.8 以上，不用装别的包。

## 做什么

- 自动检查（约 1 分钟）：证书、服务器健康、网页版、后台页面和它的安全头、后台文件、
  错误密码被拒、登录和 cookie、股票搜索（gzmt / 600519 / ndsd）、只用 cookie 不能调用、
  后台不能下载快照、第二处登录会让第一处退出、退出登录。
- 人工检查（脚本逐题问你，回答 y / n / s 加备注）：浏览器里的中文后台、把你自己的账号
  （会员 10）的设备数改成 2、点选股票、手机上的新 APK、刷新按钮、指纹登录、K 线拖动和
  标签、通知状态，可选：发一张监控票看手机是否收到推送。

后台密码：在开发机上 `deploy/cloud/local/server-test.env` 里的
`FOLLOWAPP_CONSOLE_PASSWORD`（用户名 `admin`）。脚本运行时会问，输入时不显示，
也不会写进结果。测试会登录后台，别处已登录的后台会被退出。错误密码每次只试 1 次
（同一 IP 错 5 次会被锁 15 分钟）。

## 怎么运行

在已有的 followapp 仓库里（Windows 用 `py` 代替 `python`）：

```bash
git fetch origin test/key/1
git checkout -B test/key/1 FETCH_HEAD
python run.py --push
```

`--push` 会把 `result.md` 和 `result.json` 提交到 `test/result/1` 分支并推送（提交者
com0do）。只想先看结果、不推送：`python run.py`；只跑自动检查：`python run.py --no-manual`。
做完回到主分支：`git checkout main`。

结果里没有密码、cookie 和 IP 地址：仓库是公开的。
