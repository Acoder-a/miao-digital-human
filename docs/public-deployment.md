# 喵伴公网部署记录（2026-10-13）

公网入口为 `https://47.93.229.148`，API路径为 `/api/v1/`。服务器上的原有 `digital-circuit-mentor` 项目保持在 `/opt/digital-circuit-mentor` 和3000端口；其根页面及原Nginx转发未被替换。

喵伴采用独立资源：

- 程序：`/opt/miaoban/backend`
- Python虚拟环境：`/opt/miaoban/venv`
- 私有数据：`/var/lib/miaoban`
- 密钥环境文件：`/etc/miaoban.env`（root读取，未进入源码或APK）
- systemd：`miaoban.service`，监听 `127.0.0.1:18000`
- Nginx片段：`/etc/nginx/snippets/miaoban-location.conf`
- Nginx原配置备份：`/etc/nginx/sites-available/default.before-miaoban-20261013`

常用只读检查：

```bash
systemctl status miaoban.service --no-pager
systemctl status digital-circuit-mentor.service --no-pager
curl -fsS https://47.93.229.148/api/v1/health
journalctl -u miaoban.service -n 100 --no-pager
nginx -t
```

0.5.0 后端支持公网手机号注册、登录、可撤销30天滑动会话。每个账号使用 `/var/lib/miaoban/users/<手机号SHA256前32位>/`，其中包含独立SQLite、上传和生成文件。服务进程使用无登录权限的 `miaoban` 系统账号，并限制可写目录和最大内存。Nginx只开放HTTPS API路径，Uvicorn端口不直接暴露公网。

部署后执行了不调用付费模型的公网冒烟检查：HTTPS健康、注册、登录、`auth/me`、受保护任务列表均成功；临时测试账号、会话和目录随后清理。Python测试覆盖不同账号无法读取彼此媒体。未按用户要求执行Android真机操作或付费模型生成。

公网可达不代表模型供应商账单一定可用。2026-10-12 Flash/Plus曾返回`account_billing_suspended`；服务部署没有绕过供应商计费。Qwen-Image-3.0和两个文本模型仍使用用户指定配置。提供商密钥曾出现在聊天中，正式长期运行前应在对应控制台轮换，再只更新`/etc/miaoban.env`并重启`miaoban.service`。

0.5.0公网交付APK为 `dist/miaoban-0.5.0-public-debug-arm64.apk`。它是ARM64 Debug签名验收包，预置上述HTTPS地址；普通用户只输入手机号和密码。正式分发仍应创建并妥善保管Release签名密钥。

0.6.0在公网入口之外恢复了受限于私有IPv4地址的mDNS自动发现。APP始终优先使用公网；公网不可达时才连接同一局域网的电脑后端。服务器到期前应把`/var/lib/miaoban`完整备份并恢复到电脑，否则本机不会自动拥有服务器账号。详细步骤见`hybrid-connectivity.md`。
