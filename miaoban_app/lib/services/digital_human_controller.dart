import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import 'backend_service.dart';

/// 人物推理与声音由同一原生播放器调度；Flutter 不再重复播放这段音频。
class DigitalHumanController extends ChangeNotifier {
  MethodChannel? _channel;
  bool ready = false;
  bool available = false;
  bool _disposed = false;
  String message = '正在检查数字人素材';
  Uint8List? serverFrame;
  double downloadProgress = 0;

  /// 接收服务端 MuseTalk 生成的压缩视频帧，复用现有通话播放页显示。
  void pushServerFrame(Uint8List frame) {
    if (_disposed || frame.isEmpty || frame.length > 1024 * 1024) return;
    serverFrame = frame;
    notifyListeners();
  }

  void clearServerFrame() {
    serverFrame = null;
    if (!_disposed) notifyListeners();
  }

  Future<void> inspect(String profileId) async {
    if (!Platform.isAndroid) {
      message = '当前平台使用人物照片与语音';
    } else {
      try {
        final result = await const MethodChannel(
          'cn.miaoban/digital_human',
        ).invokeMapMethod<String, dynamic>('status', {'profileId': profileId});
        available = result?['available'] == true;
        message = '${result?['message'] ?? '数字人尚未准备好'}';
      } on PlatformException catch (e) {
        message = e.message ?? '数字人暂不可用';
      } on MissingPluginException {
        message = '此安装包尚未包含数字人引擎';
      }
    }
    if (!_disposed) notifyListeners();
  }

  /// 首次安装公共模型，随后按人物下载 CPU 对齐后生成的素材包。
  Future<void> prepareOnDevice(BackendService service, String profileId) async {
    if (!Platform.isAndroid || _disposed) return;
    try {
      final channel = const MethodChannel('cn.miaoban/digital_human');
      final local = await channel.invokeMapMethod<String, dynamic>('status', {'profileId': profileId});
      final directory = await getTemporaryDirectory();
      if (local?['modelSha256'] == null) {
        final manifest = await service.mobileAvatarModels();
        if (manifest['available'] != true) throw StateError('${manifest['message'] ?? '口型模型尚未发布'}');
        final archive = p.join(directory.path, 'miaoban-models.zip');
        message = '正在下载口型模型';
        notifyListeners();
        await service.downloadMobileAvatarModels(archive, progress: (received, total) {
          if (!_disposed && total > 0) { downloadProgress = received / total; notifyListeners(); }
        });
        await channel.invokeMethod<void>('install', {
          'path': archive, 'sha256': manifest['sha256'], 'models': true,
        });
      }
      var status = await service.mobileAvatarStatus(profileId);
      if (status['state'] != 'ready') {
        status = await service.prepareMobileAvatar(profileId);
        for (var attempt = 0; attempt < 450 && status['state'] != 'ready' && status['state'] != 'failed'; attempt++) {
          await Future<void>.delayed(const Duration(seconds: 2));
          status = await service.mobileAvatarStatus(profileId);
          if (!_disposed) { message = '${status['message'] ?? '正在制作人物素材'}'; notifyListeners(); }
        }
      }
      if (status['state'] != 'ready') throw StateError('${status['message'] ?? '人物素材制作失败'}');
      final localAvatar = await channel.invokeMapMethod<String, dynamic>('status', {'profileId': profileId});
      if (localAvatar?['avatarSha256'] == status['sha256']) {
        await inspect(profileId);
        return;
      }
      final archive = p.join(directory.path, 'miaoban-avatar-$profileId.zip');
      message = '正在下载人物动作素材';
      notifyListeners();
      await service.downloadMobileAvatar(profileId, archive, progress: (received, total) {
        if (!_disposed && total > 0) { downloadProgress = received / total; notifyListeners(); }
      });
      await channel.invokeMethod<void>('install', {
        'path': archive, 'sha256': status['sha256'], 'profileId': profileId,
      });
      await inspect(profileId);
    } catch (error) {
      available = false;
      message = '本地数字人暂不可用：$error';
      debugPrint('[数字人] 本地模型/人物包准备失败：$error');
      if (!_disposed) notifyListeners();
    }
  }

  Future<void> attach(int viewId) async {
    if (_disposed) return;
    final channel = MethodChannel('cn.miaoban/digital_human/$viewId');
    _channel = channel;
    channel.setMethodCallHandler((call) async {
      if (_disposed) return;
      if (call.method == 'state') {
        final state = Map<String, dynamic>.from(call.arguments as Map);
        ready = state['ready'] == true;
        if (state['failed'] == true) available = false;
        message = '${state['message'] ?? ''}';
        notifyListeners();
      }
    });
    try {
      await channel.invokeMethod<void>('prepare');
    } on PlatformException catch (e) {
      ready = false;
      message = e.message ?? '人物准备失败';
      if (!_disposed) notifyListeners();
    }
  }

  /// 返回 false 表示尚未开始原生播放，可使用原有语音播放器；
  /// 已开始后的故障直接抛出，避免从头重播造成重复回应。
  Future<bool> playWav(Uint8List wav) async {
    if (!ready || _channel == null || _disposed) return false;
    final channel = _channel!;
    final Float32List pcm;
    try {
      pcm = wavToAvatarPcm(wav);
    } on FormatException catch (error) {
      // 音频模型无法接受（压缩 WAV、超长、声道异常等）：回退普通播放，
      // 至少保证用户能听到回复，而不是整句静音。
      debugPrint('[数字人] 音频无法驱动口型，改用普通播放：$error');
      return false;
    }
    final result = await channel
        .invokeMethod<bool>('speak', pcm)
        .timeout(
          const Duration(seconds: 120),
          onTimeout: () async {
            await cancel();
            throw TimeoutException('数字人口型播放超时');
          },
        );
    return result == true;
  }

  /// 把通话情绪交给原生引擎，驱动源视频循环窗口以表现不同面部状态。
  Future<void> setEmotion(String emotion) async {
    if (!ready || _channel == null || _disposed) return;
    try {
      await _channel!.invokeMethod<void>('emotion', emotion);
    } on PlatformException {
      /* 引擎未就绪时忽略。 */
    } on MissingPluginException {
      /* 视图已释放。 */
    }
  }

  Future<void> cancel() async {
    try {
      await _channel?.invokeMethod<void>('cancel');
    } on PlatformException {
      /* 原生视图可能已先被移除。 */
    } on MissingPluginException {
      /* 挂断时通道可能先于页面释放。 */
    }
  }

  Future<void> pause(bool paused) async {
    try {
      await _channel?.invokeMethod<void>('pause', paused);
    } on PlatformException {
      /* 页面释放期间不再操作播放器。 */
    } on MissingPluginException {
      /* 视图已经释放。 */
    }
  }

  @override
  void dispose() {
    _disposed = true;
    ready = false;
    serverFrame = null;
    unawaited(cancel());
    _channel?.setMethodCallHandler(null);
    super.dispose();
  }
}

/// PCM16 WAV 混合为单声道并按采样区间平均到 16 kHz，避免直接丢样混叠。
/// 严格拒绝压缩 WAV、残缺数据和超长回复，避免向模型输入错误字节。
Float32List wavToAvatarPcm(Uint8List wav) {
  String tag(int i) => String.fromCharCodes(wav.sublist(i, i + 4));
  if (wav.length < 44 || tag(0) != 'RIFF' || tag(8) != 'WAVE') {
    throw const FormatException('数字人需要 PCM WAV 音频');
  }
  final data = ByteData.sublistView(wav);
  var rate = 0, channels = 0, bits = 0, format = 0, start = 0, length = 0;
  for (var offset = 12; offset + 8 <= wav.length;) {
    final size = data.getUint32(offset + 4, Endian.little);
    final body = offset + 8;
    if (size > wav.length - body) throw const FormatException('WAV 数据不完整');
    if (tag(offset) == 'fmt ' && size >= 16) {
      format = data.getUint16(body, Endian.little);
      channels = data.getUint16(body + 2, Endian.little);
      rate = data.getUint32(body + 4, Endian.little);
      bits = data.getUint16(body + 14, Endian.little);
    } else if (tag(offset) == 'data') {
      start = body;
      length = size;
    }
    offset = body + size + (size & 1);
  }
  if (format != 1 ||
      bits != 16 ||
      channels < 1 ||
      channels > 2 ||
      rate < 16000 ||
      rate > 96000 ||
      length == 0 ||
      length % (channels * 2) != 0) {
    throw const FormatException('仅支持 16–96 kHz 单声道或双声道 PCM16');
  }
  final frames = length ~/ (channels * 2);
  if (frames > rate * 90) throw const FormatException('单次数字人回应不能超过 90 秒');
  final output = Float32List((frames * 16000 / rate).ceil());
  for (var i = 0; i < output.length; i++) {
    final left = i * rate / 16000;
    final right = ((i + 1) * rate / 16000).clamp(0, frames).toDouble();
    var sum = 0.0;
    for (var j = left.floor(); j < right.ceil(); j++) {
      final weight = (right < j + 1 ? right : j + 1) - (left > j ? left : j);
      for (var c = 0; c < channels; c++) {
        sum +=
            data.getInt16(start + (j * channels + c) * 2, Endian.little) *
            weight;
      }
    }
    output[i] = sum / ((right - left) * channels * 32768);
  }
  return output;
}
