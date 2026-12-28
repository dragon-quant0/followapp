# Protecting the Owner's Accounts

The server's secrets are as safe as the way to root on its VM, and that way is
the Tencent Cloud account: TAT runs commands as root for whoever can sign in to
the account or holds the build machine's tccli key (docs/05_security.md › The
server's secrets). These steps are done once in the consoles; none of them costs
money. Chinese version: [zh/06_account-security.md](zh/06_account-security.md).

## 1. Tencent Cloud: MFA

1. Console › 账号中心 › 安全设置: bind an MFA device (虚拟 MFA: the 腾讯云助手
   mini program, or an authenticator app such as Microsoft or Google
   Authenticator).
2. 登录保护: on, checked with MFA. 操作保护: on (sensitive operations ask for
   the MFA code too). 异地登录保护 can stay on as well.
3. Check: sign out, sign in: the console asks for the code.

Keep the MFA device's recovery codes, if offered, with the 7z of `deploy/cloud/local/`.

## 2. The build machine's tccli: a sub-user's key, not the account's

The tools here (`infra.py`, `cloud.sh`, and kario-tcloud under them) use tccli's default key,
today the account's own API key, which may do everything, billing included.

1. CAM › 用户 › 新建用户 › 自定义创建 › 可访问资源并接收消息: user
   `followapp-builder`, 编程访问 only (no console login).
2. Policies for the daily commands (`make cloud-up` / `cloud-down` /
   `cloud-deploy` / `cloud-status` / `cloud-key` / `cloud-rotate`):
   `QcloudCVMFullAccess`, `QcloudVPCFullAccess`, `QcloudTATFullAccess`,
   `QcloudDNSPodFullAccess`, `QcloudCOSReadOnlyAccess`. A command that fails
   with `UnauthorizedOperation` names the action it lacks: add that service's
   policy.
3. `make cloud-storage-up`, `cloud-mail-up` and the key rotations below change CAM users
   and SES; they ran once and run rarely. For those, attach
   `QcloudCamFullAccess` and `QcloudSESFullAccess` to the sub-user for the
   moment and detach them afterwards (whoever may change CAM may give himself
   everything).
4. `tccli configure`: the sub-user's SecretId and SecretKey, region
   `ap-hongkong`. Then `make cloud-status` and `make cloud-plan` must work.
5. 访问管理 › 访问密钥 › API 密钥管理: disable the account's own key, and delete
   it once nothing has needed it for a while.

## 3. Limits on what a stolen key can spend

The server's own keys may only send mail and SMS (and add backups); stolen,
they cost money, nothing else. The server limits codes per account and per
address, but a stolen key does not go through the server.

- Tencent Cloud › 费用中心: a balance alert (余额预警) by SMS or WeChat, at a
  low amount. SES: the console's sending statistics show a sudden rise.
- Aliyun › 费用中心: an available-credit alert (可用额度预警) and a high
  spending alert. Keep the balance small: SMS is paid from it.

## 4. The build machine

`deploy/cloud/local/` holds the same secrets as the server, and more (the
backup key, the signing keys). It is git-ignored and mode 700 / 600; also:

- the disk encrypted: on Windows BitLocker, which covers WSL's virtual disk;
- `make local-backup` after every change in `local/`, the 7z on two USB drives
  kept apart, its password in a password manager.

## 5. Rotating the keys

When: a lost or stolen laptop or USB drive, the 7z and its password together
somewhere they should not be, someone who had access leaving, or any doubt.
After each step `make local-backup`.

| Key | How |
|---|---|
| the admin token, the console's password | `make cloud-rotate` (new values in `local/server-<env>.env`, deployed; the console's open session ends at once) |
| FOLLOWAPP_SECRET | `make cloud-rotate ROTATE="admin console secret"`: every member logs in again and turns fingerprint login on again |
| the server's CAM key (`followapp-server`) | `mv deploy/cloud/local/followapp-server.key{,.old}`, `make cloud-storage-up` (a second key; CAM allows two), `make cloud-deploy`; then CAM › 用户 › followapp-server › API 密钥: disable and delete the old one (its SecretId is the `id` in the `.old` file), remove the `.old` file |
| the owner's CAM key (`followapp-ops`) | the same with `followapp-ops.key` (no deploy: the server does not use it) |
| the SMS key (Aliyun RAM `followapp-sms`) | `mv deploy/cloud/local/followapp-sms.key{,.old}`, `make cloud-sms-up`, `make cloud-deploy`; then RAM › 用户 › followapp-sms: delete the old AccessKey |
| the JPush Master Secret | JPush console › the app's 应用信息: reset the Master Secret, put it into `local/jpush.env`, `make cloud-deploy` (pushes fail in between) |
| a publish key (JoinQuant) | `followapp-admin keys revoke ID` (or the local console), remove `local/<name>-<env>.key`, `make cloud-key KEY=<name>`, the new key into the strategy |

Not rotated this way: FOLLOWAPP_DATA_KEY (the stored contact details are
encrypted with it), the VAPID key (the browsers' subscriptions are bound to
it), the backup key (the backups of the last 30 days need it), the Android
signing key (a new one makes a new app).
