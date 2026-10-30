# 录音 AI 整理故障诊断（0.6.1）

## 结论

手机截图中的“AI 服务暂不可用，录音仍保存在本机”发生在录音上传之前。2026-10-13核对公网服务器得到以下证据：

- 公网健康接口持续返回HTTP 200，后端服务在线；
- 手机请求反复访问`GET /api/v1/auth/me`并收到HTTP 401；
- 同一时间没有`POST /api/v1/recordings`，也没有`POST /api/v1/reports/generate`；
- 公网`auth.db`中的账号数和会话数均为0，`/api/v1/auth/status`返回`setup_required:true`。

因此第一处故障是旧版本在手机上保留了本机登录状态和已经失效的后端令牌。APP看起来已登录，但服务器并不认识该会话，录音从未上传。

## APP修复

0.6.1在录音整理和文字待办入口执行一次强制自动重连，并记录每个候选服务返回的401/403。若服务明确拒绝旧会话，APP显示“需要重新登录一次”，说明录音仍安全保存在本机，并提供“去重新登录”按钮。网络单纯中断时仍显示网络错误，不会误导用户删除账号或录音。

用户安装0.6.1后按以下步骤恢复：

1. 打开任意本机录音，点击“上传并整理”；
2. 在提示中选择“去重新登录”；
3. 输入原手机号和原密码；
4. 旧本机账号会在公网服务没有该账号时自动注册并迁移，以后其他设备可用相同账号登录；
5. 再次点击“上传并整理”，在Agent任务中心查看转写、报告和待办步骤。

退出登录只清除会话，不删除APP私有目录中的录音、照片和待办。

## 服务端语音模型修复

服务器已经安装`faster-whisper`和音频解码依赖，但原systemd服务启用了`ProtectHome=true`，且没有为首次下载指定可写模型缓存。进一步检查发现服务器不能访问Hugging Face，自动下载返回`Network is unreachable`。

现已完成：

- systemd固定`HF_HOME=/var/lib/miaoban/model-cache`和`XDG_CACHE_HOME=/var/lib/miaoban/.cache`；
- 模型加载器检测4个完整文件后直接打开本地CTranslate2模型，不再请求Hugging Face元数据；
- 从开发电脑已有的已验证缓存复制`config.json`、`model.bin`、`tokenizer.json`和`vocabulary.txt`；
- 四个文件在电脑和服务器上的SHA-256逐项一致；
- 以`miaoban`受限用户离线实例化`WhisperModel`成功；
- 健康接口返回`audio_verified:true`和`audio_model_ready:true`；
- 喵伴服务及服务器原有项目服务均保持运行。

本次没有上传或处理用户录音，也没有调用收费模型。真实录音内容、麦克风环境和识别准确率仍由用户自行验收。

## 交付与检查

- Android包：`dist/miaoban-0.6.1-hybrid-debug-arm64.apk`
- 版本：`0.6.1+25`，仅含`arm64-v8a`，APK Signature Scheme v2验证通过
- 大小：`129005015`字节
- SHA-256：`f02a456b340be69de4692b1550f4357955e0d7f7ebd7014fdec7a12ad17deb49`
- Flutter静态分析：无问题
- Flutter自动化检查：12项通过，其中启动页按320×740窄屏检查无溢出
- Python后端检查：11项通过
- 公网健康：HTTP 200，`audio_model_ready:true`
- 服务端部署文件与本地源码逐项SHA-256一致；`miaoban.service`和原有项目服务均为active
- 23个原始表情与APP资源副本逐项SHA-256一致，原文件未修改

按照用户要求，本轮没有安装或操作手机，也没有以Widget渲染代替真机验收。

## 仍可能出现的后续错误

录音工作流分为三段：本地录音上传、服务器`faster-whisper-small`转写、七牛云Plus/Flash生成报告与待确认任务。前两段的连接与语音模型准备问题已经处理。七牛云Flash/Plus在2026-10-12的真实调用曾返回`HTTP 403 account_billing_suspended`；如果供应商账号计费仍未恢复，任务会在转写完成后明确失败于文本模型步骤。恢复供应商计费无需修改APP或把API Key输入手机。
