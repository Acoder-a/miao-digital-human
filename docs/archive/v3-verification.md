# 喵伴 V3 验证记录

日期：2026-10-12（北京时间）。本文件记录本轮实际执行的检查。V2的历史结果保存在 `v2-verification.md`；Flutter组件渲染不能替代Android真机验收。

## 变更与实际模型调用

- 生图模型由Seedream切换为阿里云百炼 `qwen-image-3.0`，使用截图所示北京地域业务空间的DashScope同步图像接口。参考图以Base64 Data URL传入，模型生成图下载后在后端校验并保存，再交由原有九宫格调度器使用。模型接口形状参考[阿里云官方图像生成与编辑API](https://help.aliyun.com/zh/model-studio/qwen-image-generation-and-editing-api-reference)。
- 用本地合成的512×512圆形猫脸参考图实际调用新模型，返回并校验了一张1024×1024图片，文件1,206,396字节。该探针使用独立临时SQLite和临时图片，结束后不保留测试图片。单图费用以[阿里云模型说明](https://help.aliyun.com/zh/model-studio/qwen-image-3-0)中的公开标准单价估算为¥0.18，实际账单可能不同。
- 文本模型仍是七牛云 `qwen/qwen3.7-flash` 与 `qwen/qwen3.7-plus`，端点、密钥与模型ID未改。本轮重启后健康接口显示这两个原值。此前文本实调均通过；本轮没有重复收费调用。
- Plus音频输入此前两次返回HTTP 502，因此录音自动转写仍未验证，后端会如实失败，不会生成虚构文字。此功能不因更换生图模型而改变。

## 登录实现

- APP新增深色渐变登录页及登录路由保护。首次连接私有后端时，用 `.env` 中的 `MIAOBAN_APP_TOKEN` 作为初始化口令创建**唯一主账号**；之后使用账号密码登录。用户自行设定账号和密码，项目没有预设或硬编码密码。
- 后端密码保存为随机盐加PBKDF2-HMAC-SHA256摘要；连续5次密码失败锁定5分钟。登录签发随机12小时会话，服务端只保存令牌SHA256摘要，退出时撤销。APP仅在当前进程内存中持有会话，不保存密码或令牌；后端私人接口校验Bearer会话。旧版 `X-Miaoban-Token` 管理接口暂为兼容保留。
- 当前是单主账号私人资料库，登录不代表多用户数据隔离。Debug环境通过可信局域网HTTP连接，跨公网部署必须使用HTTPS。
- 手机登录页只输入后端地址、账号、密码；首次创建账号才输入初始化口令。七牛和阿里云模型Key都只放在电脑 `backend/.env`，不进入APP或APK。

## 自动化与视觉检查

| 项目 | 结果 |
|---|---|
| Python后端 | `python -m pytest -q`：8项通过，新增主账号创建/会话撤销/密码锁定及阿里云请求与结果结构测试；日志 `v3-backend-tests.log` |
| Flutter静态分析 | `flutter analyze`：No issues found；日志 `v3-analysis.log` |
| Flutter测试 | `flutter test`：9项通过，新增未登录窄屏页面与路由保护；日志 `v3-tests.log` |
| 页面渲染 | `tool/render_previews_test.dart`：1项通过；`ui-previews/login.png` 已人工查看，无窄屏溢出。它是桌面Widget渲染，不是真机截图；日志 `v3-visual-qa.log` |
| 运行中后端 | 重启后 `/api/v1/health` 为ok，显示原Flash/Plus与新图像模型、两类Key已配置。`/auth/status` 显示尚需创建主账号；无凭证请求私人接口为401，旧管理令牌为200 |
| 资源 | 原件与APP内副本各23个GIF重新按首次清单逐一校验SHA256一致；APK内含23个GIF |

## V3 APK

- 文件：`E:\毕设设计\dist\miaoban-0.3.0-debug-arm64.apk`
- 字节数：167253557
- SHA256：`d85a736145bf376a3c2a2bd3b732948e7153196e9eb2a1654185271fb389b1bd`
- 包名 `cn.miaoban.miaoban_app`，versionCode 3 / versionName 0.3.0，最低API29，ABI仅`arm64-v8a`。
- `apksigner verify`：v2签名通过，Android Debug证书。权限清单没有旧式外部存储、定位或通讯录权限；复制到dist后哈希与构建原件一致。检查日志：`v3-build-debug.log`、`v3-apk-signature.log`、`v3-apk-badging.log`、`v3-apk-permissions.log`。
- 对后端/APP源码及日志扫描，两份模型Key仅存在本机被忽略的 `backend/.env`；APK二进制中未找到这些Key。

## 真机与密钥

本轮最后一次 `adb devices -l` 列表为空。APP没有在真实Android手机上安装或运行；登录、相机、录音、通知和手机到后端的局域网访问仍需真机验收。不能把Widget测试或后端实调当成手机结果。

用户通过聊天提供了阿里云新Key，先前七牛Key也曾通过聊天提供。两者均已暴露在聊天记录中，建议分别在服务商控制台轮换，然后只更新本机被忽略的 `backend/.env` 并重启后端。不要把 `.env`、初始化口令或模型Key写入源码、日志、APK或发给他人。
