# FlashHead 本机接入实测（2026-10-26）

喵伴现有语音对话保持不变；手机端增加了「FlashHead · 试验」画面引擎选择。手机沿用已经允许访问的 `18080` 服务，由它在电脑内部转发到 `18081`，把用户授权视频中挑出的正脸作为条件图，再用本轮 TTS 的 WAV 驱动 SoulX-FlashHead Lite。FlashHead 准备失败时，手机端会尝试回退到原服务。

## 已完成并实际验证

- 官方 SoulX-FlashHead 代码位于 `third_party/SoulX-FlashHead`，Lite、LTX VAE 与 Wav2Vec2 权重位于 `models/flashhead`。仅在本机加载，不塞进 APK。
- 本机 RTX 3060 Laptop（6 GiB）成功加载 FlashHead Lite。官方代码的单卡路径移除了仅分布式使用的 xFuser 强制导入，并关闭 `torch.compile` 以允许 Windows 首次启动。
- 以 Mynah 的 Nova 演示视频准备人物成功，服务返回 `ready`。2 秒授权示例语音实际输出 50 张 512×512 JPEG 生成帧；首次测试首帧约 25 秒、整段约 47 秒。已加载模型后的高清原图测试首帧约 17 秒、整段约 37 秒。MuseTalk 服务也运行时约 44 秒。
- [有声试看片](../storage/flashhead/trial/flashhead-hq/flashhead-with-audio.mp4)由真实 FlashHead 输出帧与测试语音合成；高清条件图来自 Mynah 仓库已有的 `nova.halfbody.png`。低清视频首帧条件图的结果更糊，说明输入素材质量仍重要。
- Android 1.0.5+105 已编译。设备页可选「FlashHead · 试验」；选择后通话等待人物加载，再连接语音通道，让问候语也能进入试验路径。经 `18080` 转发生成 50 帧已实测通过。

## 当前限制

这台 6 GiB 显卡已经能生成画面，但 **37–47 秒生成 2 秒画面，不能称为实时对话**。手机端目前会等整句视频帧到齐后才开始声音播放，因此打开试验模式会有明显的等待时间。原数字人仍是日常通话方案。FlashHead Lite 输出为 512×512 头肩画面，背景随条件图保留；它没有自动抠出透明全身人物。

## 本机使用

1. 在项目根目录运行 `tools/start-local-avatar.ps1` 与 `tools/start-local-flashhead.ps1`。两个进程使用同一个本机令牌；手机只需连接已开放的 `18080`，电脑内部的 FlashHead 监听 `18081`。
2. 手机安装新版 APK，进入「设备 → 电脑端数字人」，选「FlashHead · 试验」并保存；电脑与手机在同一局域网。
3. 上传或选择已授权的视频人物再拨通。首次人物准备会从 5–30 秒视频里选清晰正脸并加载到模型。
4. 若需要恢复低延迟通话，在设备页改回「原数字人」。

权重可用 `python tools/download_flashhead_models.py` 重新下载。只取 Lite 与 Wav2Vec2 需要的文件。服务接口、示例短语和输出检查见 `backend/flashhead_runtime/main.py` 与 `tools/probe_flashhead_runtime.py`。

参考：[Mynah](https://github.com/honwee/mynah)、[SoulX-FlashHead](https://github.com/Soul-AILab/SoulX-FlashHead)、[官方模型](https://modelscope.cn/models/Soul-AILab/SoulX-FlashHead-1_3B)。Lite 使用的 LTX VAE 有独立许可；分发权重前需核对其 Open-RAIL-M 条款。
