# 公网服务器与本地电脑自动切换

从 APP 0.6.0 开始，普通用户不填写服务器地址。0.6.1补充了旧会话拒绝识别与重新登录迁移提示。APP 的自动连接顺序是：

1. 发布时内置的公网 HTTPS 服务；
2. 上次已经成功使用的服务；
3. 构建时可选的开发机固定地址；
4. 同一局域网内通过 `_miaoban._tcp.local` 自动发现的电脑后端。

公网正常时优先使用公网，因此注册后的手机号和密码能在其他设备登录。公网不可达时，APP 会寻找运行了 `backend/run.ps1` 的本地电脑。电脑与手机需处于同一局域网，Windows 防火墙需允许 Python 的专用网络访问；APP 没有地址输入框。

公网和本机不是两套自动实时同步的数据中心。服务器到期前必须迁移完整数据，尤其是 `auth.db`。账号数据库一同迁移后，其他设备才能继续用原手机号和密码登录本机服务；只复制 Python 源码不能保留账号。

## 服务器到期前创建完整备份

在服务器执行：

```bash
cd /opt/miaoban/backend
sudo -u miaoban /opt/miaoban/venv/bin/python scripts/ops/backup.py \
  --data-dir /var/lib/miaoban \
  --output-dir /var/lib/miaoban/backups
ls -lh /var/lib/miaoban/backups
```

新版 `scripts/ops/backup.py` 会一致性备份账号数据库、每个账号的 SQLite、上传素材、生成作品和任务资料，不包含 API Key。它不会停止或修改现有项目。

在 Windows PowerShell 下载最后生成的 ZIP：

```powershell
scp root@47.93.229.148:/var/lib/miaoban/backups/miaoban-full-日期时间.zip E:\毕设设计\backups\
```

## 在本地电脑安全恢复

先停止本地后端，再恢复到一个全新的空目录，避免覆盖已有数据：

```powershell
Set-Location 'E:\毕设设计\backend'
python .\scripts/ops/restore_backup.py 'E:\毕设设计\backups\miaoban-full-日期时间.zip' `
  --target 'E:\毕设设计\backend\storage-restored'
```

将本机 `backend/.env` 中的数据目录改为：

```text
MIAOBAN_DATA_DIR=E:\毕设设计\backend\storage-restored
```

模型 API Key 仍只保存在本机 `.env`，备份不会携带密钥。然后启动：

```powershell
Set-Location 'E:\毕设设计\backend'
.\run.ps1
```

手机和电脑位于同一 Wi-Fi 时，APP 会自动发现电脑，无需重新打包或输入 IP。若路由器关闭组播/mDNS，可由开发者构建时注入 `MIAOBAN_LOCAL_FALLBACK_URL`；该选项不会出现在普通用户界面。

## 使用边界

- 公网与本机同时在线时使用公网，防止同一账号在两边产生相互独立的新资料。
- 服务器到期前应执行最后一次完整备份并恢复到电脑，再停止公网服务。
- 迁移完成后，已有账号、媒体和会话随数据库保留；会话失效时使用原手机号和密码登录。
- 如果没有迁移 `auth.db`，本地电脑会被视为一套新的账号系统，其他设备无法凭服务器上的旧账号登录。
- 若旧版APP仍能打开本机内容但AI入口提示重新登录，说明本地登录状态没有对应的服务端账号。按提示使用原手机号和密码重新登录一次即可完成迁移；录音不会因退出登录而被删除。
