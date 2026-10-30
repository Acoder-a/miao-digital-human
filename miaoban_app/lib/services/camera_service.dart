import 'package:camera/camera.dart';

class CameraService {
  CameraController? controller;
  bool audioEnabled = false;
  String configurationNote = '请求 1920×1080 · 30 fps';
  Future<void> initialize({bool video = false, bool front = false}) async {
    await dispose();
    final cameras = await availableCameras();
    if (cameras.isEmpty) {
      throw StateError('未发现可用摄像头');
    }
    final lens = front ? CameraLensDirection.front : CameraLensDirection.back;
    final selected = cameras.firstWhere(
      (c) => c.lensDirection == lens,
      orElse: () => cameras.first,
    );
    var next = CameraController(
      selected,
      ResolutionPreset.veryHigh,
      enableAudio: video,
      fps: 30,
    );
    try {
      await next.initialize();
      configurationNote = '请求 1920×1080 · 30 fps';
    } on CameraException catch (error) {
      await next.dispose();
      if (error.code.contains('AccessDenied') ||
          error.code.contains('Restricted')) {
        rethrow;
      }
      // 手机摄像头不一定支持首选参数；最终以实际生成文件的元数据为准。
      next = CameraController(
        selected,
        ResolutionPreset.high,
        enableAudio: video,
      );
      try {
        await next.initialize();
        configurationNote = '首选配置不可用，已请求 720p / 系统默认帧率';
      } catch (_) {
        await next.dispose();
        rethrow;
      }
    } catch (_) {
      await next.dispose();
      rethrow;
    }
    controller = next;
    audioEnabled = video;
  }

  Future<String> capturePhoto() async => (await controller!.takePicture()).path;
  Future<void> startVideo() async {
    await controller!.startVideoRecording();
  }

  Future<String> stopVideo() async =>
      (await controller!.stopVideoRecording()).path;
  Future<void> dispose() async {
    final old = controller;
    controller = null;
    await old?.dispose();
  }
}
