# 喵伴 · 随行

Flutter Android APP 当前版本为 0.6.1。保留手机拍摄、录音、文件存储、本地拼贴和待办，提供情绪坐标动态启动页、浅色登录页、自研 Agent 服务接入及一张成图的 AI 动漫故事。

冷启动会先展示由9个现有喵伴GIF组成的动态情绪缓冲页，再进入登录、注册或已登录主页；原表情文件没有修改。登录页为浅色风格，已接通手机号注册、登录及密码管理。图生图使用阿里云 Qwen-Image-3.0，Flash/Plus配置不变。ARM64为当前目标ABI。

## V2 新增能力与连接步骤

- AI 动漫故事：在工作室选择1–9张不同的原始照片，每张对应一个独立画面；Qwen-Image-3.0逐张动漫化。多张可选自动异形拼片、自由拼片、斜切拼片、主次分镜、整齐画格、圆形分镜，或拖动数字控制点自定义相邻拼片形状；一张直接输出单幅画。动漫画面等比例铺满拼片，圆形分镜使用最后一张图；不会再按拼片形状拉伸，异形边缘可能裁去少量内容。短配文直接叠在对应画面中，可手动改；识别不确定时使用中性短句。最后只保存一张作品。生活影像库选图不再包含旧拼贴或 AI 成图。本地整齐原图拼图仍可离线使用。
- 录音与报告：每条本机录音有显式上传按钮。当前 Plus 音频接口未通过实测，上传后的转写任务会显示失败原因；可以在会议/就诊报告页粘贴真实原文，使用 Plus 生成可核对、可手动修订的报告。
- 待办：Flash 从用户提供的文字或报告中抽取建议，任务中心需由用户点“确认”后才写入手机待办并申请本地提醒。
- 记忆：本机时间轴与关键词搜索继续可离线使用；AI问答只在后端已上传资料里检索，返回真实来源ID和可打开的照片。
- 登录页：提供手机号、密码、注册账号、忘记密码和登录入口；同一手机号账号可在其他设备登录。APP先连接公网HTTPS，公网不可用时自动发现同一局域网的电脑后端。新设备首次登录会在本机建立离线凭据缓存，普通用户不填写后端网址、模型密钥或单独的后端账号。
- 当前后端源码与启动方式见 `..\backend\README.md`，Agent提示词见 `..\docs\archive\agent-development-prompt.md` 和 `..\backend\miaoban\prompts\`。

## 工程位置

- 源代码：`E:\毕设设计\miaoban_app`
- 原始素材：`E:\毕设设计\emotes`（保留原样）
- 项目文档：`E:\毕设设计\docs`
- 本机工具链：`E:\miaoban-toolchain`
- 英文目录映射：`E:\miaoban-toolchain\app`，指向同一个工程，供本机 Flutter/Gradle 使用。

## 运行环境

- Flutter 3.47.7 stable / Dart 3.13.5。
- Android 10（API 29）及以上；compile/target SDK 36。
- JDK 17、Gradle 9.3.1、Android NDK 28.2.13676358。
- 当前构建命令输出 **ARM64 Android Debug APK**，适用于此前识别的 ARM64 真机。不是正式签名发布包。
- 核心版本锁定在 `pubspec.yaml` 和 `pubspec.lock`，不随意升级不兼容的大版本。

## 启动与调试

在 PowerShell 执行：

```powershell
Set-Location 'E:\毕设设计\miaoban_app'
.\tool\dev.ps1 -Action doctor
.\tool\dev.ps1 -Action analyze
.\tool\dev.ps1 -Action test
.\tool\dev.ps1 -Action build
& 'E:\miaoban-toolchain\android\platform-tools\adb.exe' devices -l
.\tool\dev.ps1 -Action run -Device '<adb 中显示的序列号>'
```

### 电脑端手机模拟器

用 Android Emulator 在电脑上预览真实 Android 页面和插件。首次准备模拟器与 Android 35 系统镜像（约 1.6 GB，只需一次）：

```powershell
Set-Location 'E:\毕设设计\miaoban_app'
.\tool\dev.ps1 -Action setup-preview
```

准备好后，可以双击项目根目录的 `启动喵伴模拟器.bat`；也可以在 PowerShell 启动：

```powershell
.\tool\dev.ps1 -Action preview
```

Flutter 首次运行会把调试版部署到模拟器；之后改 Dart 代码，在运行终端按 `r` 热重载即可，不需要每次手动生成、下载和安装 APK。页面布局、登录、网络请求和 Android 插件可在模拟器中迭代；摄像头、厂商语音权限、后台保活、悬浮窗和最终包体验仍需真机验收。

默认 APK 输出：`build\app\outputs\flutter-apk\app-debug.apk`。0.6.1交付包位于 `..\dist\miaoban-0.6.1-hybrid-debug-arm64.apk`，大小与校验值见同目录 `.apk.sha256` 文件。该包预置 `https://47.93.229.148`，同时保留局域网 mDNS 自动发现：公网正常时手机可使用任意网络，公网失效后会自动寻找同一 Wi-Fi 的电脑后端。启动时先显示约4秒的情绪强度/情绪效价坐标图，11个原始GIF保持动态播放。动漫故事支持按 1～9 张**不同场景的原始照片**自动建议短配文、选择或自定拼片形状，形成一张最终图；成图后可在记录详情修改配文和拼片控制点。生活影像库选图已排除旧拼贴和 AI 作品，避免把旧九宫格当作一个新画面。系统相册仍可选任意图片，需在缩略图中确认选的是原始照片。普通用户界面不提供服务地址输入。

旧版只存在手机上的登录状态不能直接作为公网会话。0.6.1在AI入口检测到服务器拒绝旧会话时，会显示“去重新登录”；录音仍保留在本机。用原手机号和密码登录一次后，旧本机账号会自动迁移到当前权威服务，其他设备随后可使用相同手机号和密码登录。录音故障排查与服务端语音模型准备情况见 `..\docs\audio-ai-diagnosis.md`。

安装已有包：

```powershell
& 'E:\miaoban-toolchain\android\platform-tools\adb.exe' -s '<序列号>' install -r '.\build\app\outputs\flutter-apk\app-debug.apk'
```

`-r` 为覆盖安装并保留应用数据。不要为了测试卸载或清空现有数据。手机需要允许 USB 调试；部分厂商还要求在手机上允许 USB 安装。

## 可操作功能

| 页面 | 基础功能与V2扩展 |
|---|---|
| 喵伴首页 | 当前日期问候、原 IP 动画、拍照/录像/录音入口、今日任务、最近记录、设备入口 |
| 记录生活 | 相机拍照、带音轨录像、视频计时、应用私有目录保存、照片导入、日期/类型/收藏筛选 |
| 媒体详情 | 图片查看、视频播放与拖动、音频播放与拖动、标题修改、收藏、删除确认、文件元数据 |
| 动漫故事 | 系统相册/应用影像库选择1～9张原始照片；每张照片单独动漫化为一个画面；自动或手动短配文并叠在图内；多图可选形状模板或拖动控制点定制无空隙拼片，单图无拼接；仅保存一张1440×1440成图，成图后可修改配文和形状。另有本地整齐拼图入口。 |
| 个人助理 | 会议/组会、就诊记录、语音备忘三种模式；AAC录音计时、停止、保存和列表 |
| 我的待办 | 新建、修改、截止时间、提醒开关、完成、删除及未完成筛选；SQLite持久化 |
| 个人记忆 | 照片/视频/录音时间轴、按日期筛选、关键词查名称/类别/任务备注、打开原记录 |
| IP形象馆 | 23个现有GIF、缩略图网格、点击播放、默认IP、7种状态映射、自定义图片/GIF导入与持久化 |
| 实时陪伴通话 | 进入通话后自动连续聆听，静音/文字/挂断三类控制；本地VAD自动判断说完并允许开口打断。中央机器人载体根据倾听、思考、说话及开心、安慰、困倦等状态切换动画，短情绪播放3轮后回到通话状态；默认喵伴不画嘴，自定义人物在脸部屏幕内按TTS音量驱动嘴部开合。 |
| 模拟圆屏 | 240×240逻辑像素圆形窗口、expression_id、状态按钮切换 |
| 设备设置 | 手机/未接入项链模式、实际采集状态、私有媒体占用、主题切换和数据权限管理；开发调试状态不再占用普通用户界面 |
| AI报告 | 会议/就诊独立页面；真实文字经Plus整理、后端保存原文与报告并允许人工修订；音频转写待通道验证 |

## 重要行为边界

- 录像优先请求 `ResolutionPreset.veryHigh` 与30fps。首选配置初始化失败时（权限拒绝除外），降为720p/系统默认帧率并显示说明。预览分辨率和请求值不能证明成片达到1080p/30fps；详情使用 Android MediaMetadataRetriever 读取文件宽高、时长和可选帧率，读不到帧率就显示未知。
- 录音/录像以**前台使用**为设计边界；切到后台会尝试结束并保存。强制杀进程、来电、存储耗尽等异常恢复仍需真机专项验证，不能当成连续后台录制器。
- 本地通知使用 `inexactAllowWhileIdle`，不是精确闹钟。应用在用户开启提醒时请求通知权限，未授予时仍保存待办并说明未设提醒。厂商省电/自启动规则可能延迟投递。
- “本地整齐拼图”直接把多张原图等比缩放到矩形画格，不裁切原图，留白区域使用背景色。“AI 动漫故事”主动上传每张原图到私有后端，Qwen-Image-3.0逐张生成独立单场景插画，再以统一比例铺满异形拼片；不拉伸人物和物体，边缘可能裁去少量内容。画面数跟随原图数，不补空格，不把同一张照片切成九块；单图没有拼接边线。圆形分镜以最后一张照片作为圆形叠层。配文写在各画面内，识别不确定时给中性短句。若从系统相册主动选择了旧拼图或聊天截图，它仍会作为一张来源图；请在选图预览中确认素材。自动配文只是建议，应在生成前核对；成图后可再改文字和形状。
- 本机检索是关键词；后端对当前账号已上传的资料做来源约束的 Flash 问答。尚未部署 Embedding。
- 后端提供 `/api/v1/health`、统一账号、媒体上传、Agent任务、报告、记忆和统计接口；照片与录音只在用户点击上传/生成时发送。APP优先连接固定 HTTPS 入口，失败后自动发现局域网电脑，各账号使用独立数据库和媒体目录。服务器租期结束前须迁移完整账号和用户数据，具体见 `..\docs\hybrid-connectivity.md`。
- 真实项链状态为未连接，电量与固件未知。切换模式不代表蓝牙/Wi-Fi通信已实现。
- 原GIF均为240×240且都有多帧，包括名为`smile_static.gif`的文件。不存在的表情不会被凭空引用。
- 自定义IP导入在本机复制保存；大小上限20MB，像素边长上限4096。GIF在手机上的播放能力不代表硬件支持同样的解码。
- 本地媒体/数据库保存在应用私有目录，卸载会丢失。照片和拼图可以主动导出到系统相册。

## 权限

相机、麦克风、通知在相关功能触发时申请。声明网络权限用于后端、重启接收权限用于恢复提醒；不申请定位、通讯录、后台录音、全文件访问或精确闹钟权限。相册选择使用系统选择器，图片导出采用 Android 10+ MediaStore，因此最低支持API29，避免增加旧版存储权限。

合并清单显式移除插件附带的 `READ_EXTERNAL_STORAGE` / `WRITE_EXTERNAL_STORAGE`。媒体与通知插件带入的普通权限包括网络状态、唤醒锁及振动，用于播放和通知支持，不会触发额外的危险权限弹窗。

## 架构与依赖选择

- Material 3 + go_router。
- 轻量状态管理采用 Flutter 原生 `ChangeNotifier` + `InheritedNotifier`，无需为单用户本地应用增加独立状态框架；与用户允许的其他轻量级方案一致。
- camera / record / video_player / just_audio 分别封装相机、录音、视频和音频回放；share_plus 调用系统图片分享面板。
- sqflite 是 Android 业务数据库；shared_preferences 仅保存设置。
- image 在后台 isolate 做裁剪拼图，避免在UI线程处理大图。
- Windows 手机竖屏预览使用 SQLite FFI 和系统 SQLite（winsqlite3）；Android/iOS 业务仍通过 sqflite 使用平台数据库。
- 选择稳定版并锁定版本；为插件通知支持配置desugaring。没有现成Agent框架依赖。

```text
lib/
  app/           应用入口、路由、主题、状态容器
  core/          媒体/任务/报告/表情模型和公共UI
  features/      home camera gallery comic assistant tasks memories characters device
  services/      数据库、文件、相机、录音、通知、表情、设备适配、后端HTTP
assets/
  emotes/        原文件的副本 + catalog.json
  emote_thumbs/  原GIF提取的缩略图
android/         Android项目与本地媒体MethodChannel
integration_test/ 真机验收脚本
```

接口定义详见 `..\docs\integration-contracts.md`。验收清单详见 `..\docs\android-acceptance.md`。

## 本机环境修复说明

首次搭建时Flutter/Dart/Android SDK/ADB未在PATH，已独立安装到`E:\miaoban-toolchain`，不修改用户原Java8安装。

1. Flutter分析工具在中文工作路径下发生LSP长度解析错误，使用英文junction解决，不移动源文件。
2. 本机Java在系统短路径TEMP下建立Unix域套接字失败；`tool/dev.ps1`将**当前命令进程**的TEMP/TMP及Java临时目录指向工具链tmp，不更改系统全局设置。
3. Gradle首次官方重定向下载超时，使用镜像下载后与官方SHA256校验，填入标准Gradle缓存；仓库wrapper仍保留官方地址。
4. 初次构建需联网下载Maven及SDK组件。若网络超时，恢复网络后重跑build即可复用缓存。不要启用当前不可用的系统HTTP代理强行构建。
5. 脚本中的JDK路径是本机配置；迁移到其他电脑时需要修改，或直接在正确配置的Flutter环境运行标准命令。

手机端仅构建 Android APK；Python后端单独运行。Flutter桌面Widget渲染和后端联调都不证明 Android 真机采集与通知通过。

## 界面预览

`..\docs\ui-previews` 是真实Flutter页面在桌面Widget测试环境的渲染图，供布局审查，**不是安卓真机截图**。可手工重新生成：

```powershell
# 在英文工程映射目录运行；默认QA字体取本机微软雅黑，不打包进APP。
& 'E:\miaoban-toolchain\flutter\bin\flutter.bat' test tool/render_previews_test.dart
```

此外，本机插件Pub缓存位于C盘而工程位于E盘，Kotlin增量编译出现不同盘符相对路径异常；工程已设置 `kotlin.incremental=false` 与进程内编译。此项仅影响构建速度，不改变APP功能。
