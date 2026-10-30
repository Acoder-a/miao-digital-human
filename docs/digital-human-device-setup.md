# 喵伴手机端数字人部署与使用

## 当前实现

喵伴采用“服务器 CPU 处理人物视频 + Android 手机本地 QNN 驱动口型”的方案，不要求用户提供 Linux/NVIDIA GPU 主机。用户上传的人物视频保存在自己的喵伴档案中；后端在 CPU 上做人脸检测、逐帧对齐并制作人物素材包。手机首次使用时下载官方 NanoAvatar Lite 推理模型，之后把 AI 回复的喵伴语音交给 Android 原生引擎生成连续口型画面。

视频会保留原有头部和身体动作，模型对齐口部区域。单张照片只有静止身体，可驱动嘴部，不会凭空生成头部转动或手势。视频与克隆声音仅用于本人或已获得明确授权的人物；人物素材按账号隔离，可删除档案及生成包。

## 手机与模型要求

- 当前目标是 ARM64 Android 手机，优先使用 Qualcomm Snapdragon 的 HTP/NPU。模型包声明支持 HTP 架构 69 和 75；红米 K60（Snapdragon 8+ Gen 1，`SM8475`）需要在真机实际确认 QNN 兼容和温升表现。
- 没有受支持 NPU 时不再直接失败：检测不到 QNN 设备、或 QNN 会话创建/执行库注册失败，都会自动回落到 CPU 推理（4 线程）并写入 `MiaobanAvatar` 标签日志，画面仍会出现但帧率下降。CPU 回落后仍不能声称有本地 NPU 加速。
- 其他 Android 手机不保证可运行。没有受支持的 Qualcomm HTP 时，应用仍可使用原有通话和声音，但不能声称有本地神经口型驱动。
- 官方 NanoAvatar Lite 模型约 375 MiB，手机首次启用数字人时从喵伴后端下载。APK 不内嵌这份模型，也不要求电脑安装 FFmpeg。
- 上游仓库为 [NanoAvatar](https://github.com/wpydcr/NanoAvatar)。其口型权重采用 CC BY-NC 4.0，含署名和非商业使用限制；商业发行前须另行取得授权。模型提取脚本会保留许可证和来源信息。

## 用户操作

1. 更新到喵伴最新 APK，登录账号并打开“形象”页。
2. 添加本人或已获授权人物的清晰正面短视频，授予人物处理同意。短视频最多处理 10 秒；后端将视频规范化至 24 fps，最长边 960 像素。
3. 等待状态显示“数字人素材已就绪”。服务器使用 CPU 逐帧对齐，初次生成可能需要数分钟；可离开页面，稍后重新打开查看状态。
4. 发起语音陪伴通话。手机首次下载约 375 MiB 推理模型，之后由本机 QNN 推理并与喵伴 TTS 音频同步播放。

如果上传视频处理中失败，形象仍可用原有静态头像和语音通话；在形象页重试处理或删除并重新上传。手机模型下载需要稳定网络和足够存储空间。

## 表情与动作的实现边界

- 口型：由喵伴 TTS 音频驱动，模型逐帧生成口部区域，与音频同步播放，这是数字人“说话”的部分。
- 头部/身体动作：来自用户上传的源视频。视频素材按乒乓方式循环，通话中持续复用源视频的头部与身体动态；静止照片不会出现凭空生成的动作。
- 表情：模型只生成口部区域，眼睛、眉毛、头部姿态都取自源视频。因此情绪不通过“合成整张脸”实现，而是把情绪映射为源视频循环窗口的一个小幅度、平滑过渡的偏移（`NpuBackend.setEmotion` + `AvatarTimeline.videoIndex(phase, frameCount, offset)`）。效果是同一段素材在不同情绪下呈现不同的面部状态，而不是模型凭空生成新的表情。接入整脸情绪驱动模型前，不得宣传为“完整表情合成”。

情绪通过 Flutter → MethodChannel `cn.miaoban/digital_human` 的 `emotion` 方法 → `AvatarSession.setEmotion` 下发；推理未启动时该调用被安全忽略，不影响播放。

## 开发者构建

模型提取/校验：

```powershell
python tools/extract_nanoavatar_models.py --help
```

人物视频本地预处理（用于开发检查，不替代后端上传流程）：

```powershell
python -m pip install -r tools/requirements-avatar.txt
python tools/prepare_mobile_avatar.py --source C:\素材\人物.mp4 --output C:\输出\avatar --face-models models\nanoavatar-face
```

ARM64 发布包构建：

```powershell
cd miaoban_app
flutter build apk --release --target-platform android-arm64 -PenableNanoAvatar=true
```

## 验收状态

服务端健康检查、模型包 SHA-256、授权/未授权下载行为，以及本人视频经 CPU 对齐、素材包生成与校验均已通过；离线跑 `tools/prepare_mobile_avatar.py` 产出的 `avatar.json`（`frame_count=240`、`loop_frames=478`）、`aligned_faces_rgb.bin`（240×256×256×3 精确字节）、`repair_rgb.raw`（256×256×3）、240 张 mask 与 `loop.mp4` 全部符合规格，证明“上传视频 → 生成人物素材”链路可用。

红米 K60（设备标识 `23013RK75C`，SoC 属性 `SM8475`）已完成：人物素材安装成功、推理模型下载成功、语音通话可发起。此前版本人物仍未出画面的处理：

1. 关闭 nanoAvatar 发布变体的 R8 代码压缩与资源压缩（`isMinifyEnabled=false` / `isShrinkResources=false`），同时加固 `proguard-rules.pro`（保留 ONNX Runtime、QNN、`com.avatar.nputest.**` 的构造方法与 native 方法）。此前 09:41 修改的保留规则晚于 09:32 的出包，从未进入任何已交付 APK。
2. NPU 不可用不再硬抛异常，改为 CPU 回落（见“手机与模型要求”）。
3. `QnnRuntime` 执行库注册失败由崩溃改为告警降级。
4. 通话页在引擎不可用时显示一行失败原因，避免只看到静态照片而无提示。

仍待真机确认（未验证前不得标记通过）：QNN 是否真正在 K60 上初始化成功、口型与音频是否同步、情绪偏移是否产生可感知的面部变化。验收方式：安装 `dist/MiaoBan-DigitalHuman-NPU-cpu-fallback-arm64.apk`，进入“形象”选择已上传的视频人物并发起语音通话，随后抓取 `adb logcat -s MiaobanAvatar` 查看初始化路径（NPU 或 CPU）与帧率。x86 模拟器不能代表手机 NPU。
