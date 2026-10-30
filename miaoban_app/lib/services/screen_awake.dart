import 'dart:io';

import 'package:flutter/services.dart';

class ScreenAwake {
  static const _device = MethodChannel('cn.miaoban/device');

  static Future<void> setEnabled(bool enabled) async {
    if (!Platform.isAndroid) return;
    try {
      await _device.invokeMethod<void>('keepScreenOn', {'enabled': enabled});
    } on MissingPluginException {
      // Widget 测试和非 Android 平台没有原生活动对象。
    } on PlatformException {
      // 屏幕常亮仅尽力执行，失败不能影响有效录音。
    }
  }
}
