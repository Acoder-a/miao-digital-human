import 'audio_service.dart';
import 'camera_service.dart';
import 'expression_service.dart';

enum DeviceMode { phone, necklace }

class DeviceStatus {
  final DeviceMode mode;
  final bool connected, cameraReady, recordingAudio, recordingVideo;
  final int? batteryPercent;
  final String? firmware;
  const DeviceStatus({
    required this.mode,
    required this.connected,
    this.cameraReady = false,
    this.recordingAudio = false,
    this.recordingVideo = false,
    this.batteryPercent,
    this.firmware,
  });
}

abstract class DeviceAdapter {
  Future<void> connect();
  Future<void> disconnect();
  Future<String> capturePhoto();
  Future<void> startVideo();
  Future<String> stopVideo();
  Future<void> startAudio();
  Future<String> stopAudio();
  Future<void> playExpression(String expressionId);
  Future<DeviceStatus> getStatus();
}

class PhoneDeviceAdapter implements DeviceAdapter {
  final CameraService camera;
  final AudioService audio;
  final ExpressionService expressions;
  bool connected = true;
  PhoneDeviceAdapter(this.camera, this.audio, this.expressions);
  void _check() {
    if (!connected) {
      throw StateError('手机模拟设备已断开');
    }
  }

  @override
  Future<void> connect() async {
    connected = true;
  }

  @override
  Future<void> disconnect() async {
    if (audio.recording ||
        (camera.controller?.value.isRecordingVideo ?? false)) {
      throw StateError('请先停止录制');
    }
    await camera.dispose();
    connected = false;
  }

  @override
  Future<String> capturePhoto() async {
    _check();
    return camera.capturePhoto();
  }

  @override
  Future<void> startVideo() async {
    _check();
    if (audio.recording) {
      throw StateError('请先结束录音');
    }
    await camera.startVideo();
  }

  @override
  Future<String> stopVideo() => camera.stopVideo();
  @override
  Future<void> startAudio() async {
    _check();
    if (camera.controller?.value.isRecordingVideo ?? false) {
      throw StateError('请先结束录像');
    }
    await audio.start(longForm: true);
  }

  @override
  Future<String> stopAudio() => audio.stop();
  @override
  Future<void> playExpression(String expressionId) async {
    _check();
    expressions.preview(expressionId);
  }

  @override
  Future<DeviceStatus> getStatus() async => DeviceStatus(
    mode: DeviceMode.phone,
    connected: connected,
    cameraReady: camera.controller?.value.isInitialized ?? false,
    recordingAudio: audio.recording,
    recordingVideo: camera.controller?.value.isRecordingVideo ?? false,
  );
}

/// 后续真实 BLE/Wi‑Fi 设备需实现此协议；当前不伪造硬件连接状态。
class NecklaceDeviceAdapter implements DeviceAdapter {
  Never _unavailable() => throw UnsupportedError('真实项链通信尚未接入');
  @override
  Future<void> connect() async => _unavailable();
  @override
  Future<void> disconnect() async {}
  @override
  Future<String> capturePhoto() async => _unavailable();
  @override
  Future<void> startVideo() async => _unavailable();
  @override
  Future<String> stopVideo() async => _unavailable();
  @override
  Future<void> startAudio() async => _unavailable();
  @override
  Future<String> stopAudio() async => _unavailable();
  @override
  Future<void> playExpression(String expressionId) async => _unavailable();
  @override
  Future<DeviceStatus> getStatus() async =>
      const DeviceStatus(mode: DeviceMode.necklace, connected: false);
}
