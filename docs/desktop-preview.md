# 电脑端 Android 手机预览

预览使用项目共用的 Flutter、Android SDK 与模拟器，不需要 Android Studio。

首次只需执行一次：

```powershell
Set-Location 'E:\毕设设计\miaoban_app'
.\tool\dev.ps1 -Action setup-preview
```

此步骤安装 Android Emulator 和 Android 35 Google APIs x86_64 系统镜像，并创建 `Miaoban_Phone_API_35` 手机设备。系统镜像约 1.6 GB。

之后每次开始调试：

```powershell
Set-Location 'E:\毕设设计\miaoban_app'
.\tool\dev.ps1 -Action preview
```

脚本会打开桌面模拟器、等待 Android 启动，然后用 Flutter 部署调试版并保持热重载会话。编辑 Dart 文件后在 Flutter 终端按 `r` 即可刷新；按 `R` 会完整重启 Dart 应用。结束时按 `q` 退出 Flutter，会话结束不会删除模拟器中的用户数据。

模拟器适合重复调界面、导航、联网、数据库和多数 Android 插件流程。摄像头实拍、厂商音频策略、来电中断、锁屏后台、桌面悬浮窗等行为仍需连接真实手机验证。
