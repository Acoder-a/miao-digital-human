/// Mynah 数字人服务端连接配置。
///
/// Mynah 是一套自托管的实时数字人系统（WebRTC 推流：麦克风进、口型同步视频出，
/// 自带 ASR→LLM→TTS 语音闭环、Instinct 表情/手势层）。本配置告诉 App 往哪里连。
///
/// 地址由「设备与设置」保存，手机和服务电脑必须能互相访问；这样 DHCP 地址变化时
/// 不需要重新打 APK。Mynah 的管理令牌只留在服务电脑，不放入客户端。
class MynahConfig {
  /// 初始为空，要求用户填写电脑的局域网地址，避免误连过期 IP 或本机回环地址。
  static const String defaultEndpoint = '';

  /// 已发布的访客频道 slug；留空则走无频道的 /offer（使用默认数字人形象）。
  static const String defaultSlug = '';

  /// 频道访问令牌（access_mode=token 时必须）。
  static const String defaultToken = '';

  /// 是否向数字人发送本机麦克风音频（关闭则只能文字输入）。
  static const bool defaultMic = true;

  static String endpointOf(String? override) =>
      (override == null || override.isEmpty)
          ? defaultEndpoint
          : override.replaceAll(RegExp(r'/$'), '');
}
