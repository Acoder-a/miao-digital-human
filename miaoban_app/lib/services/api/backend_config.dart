/// 构建时指定当前账号的服务入口。个人本机版可注入电脑局域网地址。
const String kHostedBackendUrl = String.fromEnvironment(
  'MIAOBAN_API_URL',
  defaultValue: 'https://47.93.229.148',
);

/// 开发者本机后端的可选私网地址（Tailscale / 跨网兜底）。
const String kLocalFallbackBackendUrl = String.fromEnvironment(
  'MIAOBAN_LOCAL_FALLBACK_URL',
  defaultValue: 'http://100.81.112.78:8000',
);

/// 个人本机版使用构建时的地址作局域网备用地址（同 Wi-Fi 免接线直连）。
const String kDefaultBackendUrl = String.fromEnvironment(
  'MIAOBAN_API_URL',
  defaultValue: 'http://10.2.110.150:8000',
);
const String kUsbBackendUrl = 'http://127.0.0.1:8000';
const bool kAllowUsbBackend = bool.fromEnvironment(
  'MIAOBAN_ALLOW_USB_FALLBACK',
  defaultValue: true,
);

// 每台设备使用用户自己的账户登录；密码和管理员令牌只留在后端。
