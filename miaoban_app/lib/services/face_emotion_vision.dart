import 'dart:async';

import 'package:camera/camera.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:image/image.dart' as img;

class FaceEmotionSignal {
  final String emotion;
  final double confidence;
  const FaceEmotionSignal(this.emotion, this.confidence);
}

/// 在手机端运行内置 MediaPipe 人脸模型；只向通话层提供稳定的粗粒度情绪标签。
/// 图像帧不会由此模块持久化或上传。
class FaceEmotionVision {
  static const _channel = MethodChannel('cn.miaoban/face_emotion');
  final void Function(FaceEmotionSignal signal) onEmotion;
  final void Function(Uint8List jpeg)? onSnapshot;
  final void Function(bool found)? onPresence;
  CameraController? controller;
  bool _processing = false;
  bool _closed = false;
  DateTime _lastFrame = DateTime.fromMillisecondsSinceEpoch(0);
  String? _candidate;
  int _candidateFrames = 0;
  int _lostFrames = 0;
  String? _published;
  int _sleepyFrames = 0;
  DateTime _lastPublished = DateTime.fromMillisecondsSinceEpoch(0);
  DateTime _lastSnapshot = DateTime.fromMillisecondsSinceEpoch(0);
  bool? _facePresent;

  FaceEmotionVision({required this.onEmotion, this.onSnapshot, this.onPresence});

  Future<void> start() async {
    _closed = false;
    _candidate = _published = null;
    _candidateFrames = _lostFrames = _sleepyFrames = 0;
    try {
      await _channel.invokeMethod<void>('initialize');
      if (_closed) return;
      final devices = await availableCameras();
      if (_closed) return;
      final cameras = devices.where(
        (camera) => camera.lensDirection == CameraLensDirection.front,
      );
      if (cameras.isEmpty) throw StateError('此设备没有可用于通话表情识别的前置摄像头');
      final next = CameraController(
        cameras.first,
        ResolutionPreset.low,
        enableAudio: false,
        imageFormatGroup: ImageFormatGroup.yuv420,
      );
      controller = next;
      await next.initialize();
      if (_closed) {
        controller = null;
        await next.dispose();
        return;
      }
      await next.startImageStream(_onFrame);
    } catch (_) {
      await stop();
      rethrow;
    }
  }

  Future<void> _onFrame(CameraImage image) async {
    final now = DateTime.now();
    if (_closed ||
        _processing ||
        now.difference(_lastFrame).inMilliseconds < 450) {
      return;
    }
    _processing = true;
    _lastFrame = now;
    try {
      final value = await _channel.invokeMapMethod<String, dynamic>('analyze', {
        'width': image.width,
        'height': image.height,
        'rotation': controller?.description.sensorOrientation ?? 0,
        'planes': image.planes
            .map(
              (plane) => <String, Object>{
                'bytes': plane.bytes,
                'rowStride': plane.bytesPerRow,
                'pixelStride': plane.bytesPerPixel ?? 1,
              },
            )
            .toList(growable: false),
      });
      if (_closed) return;
      if (value == null || value['found'] != true) {
        if (_facePresent != false) { _facePresent = false; onPresence?.call(false); }
        _candidate = null;
        _candidateFrames = 0;
        _sleepyFrames = 0;
        _lostFrames++;
        if (_lostFrames >= 5 && _published != null && _published != 'neutral') {
          _published = 'neutral';
          onEmotion(const FaceEmotionSignal('neutral', .8));
        }
        return;
      }
      _lostFrames = 0;
      if (_facePresent != true) { _facePresent = true; onPresence?.call(true); }
      final scores = Map<String, dynamic>.from(
        value['scores'] as Map? ?? const {},
      );
      double score(String name) => (scores[name] as num?)?.toDouble() ?? 0;
      final smile = (score('mouthSmileLeft') + score('mouthSmileRight')) / 2;
      final frown = (score('mouthFrownLeft') + score('mouthFrownRight')) / 2;
      final browUp = score('browInnerUp');
      final browDown = (score('browDownLeft') + score('browDownRight')) / 2;
      final eyesClosed = (score('eyeBlinkLeft') + score('eyeBlinkRight')) / 2;
      final eyesWide = (score('eyeWideLeft') + score('eyeWideRight')) / 2;
      final jawOpen = score('jawOpen');

      String next = 'neutral';
      double confidence = .55;
      if (eyesClosed > .68) {
        _sleepyFrames++;
      } else {
        _sleepyFrames = 0;
      }
      if (_sleepyFrames >= 5) {
        next = 'sleepy';
        confidence = eyesClosed;
      } else if (smile > .48) {
        next = 'happy';
        confidence = smile;
      } else if (jawOpen > .62 && eyesWide > .35) {
        next = 'surprised';
        confidence = (jawOpen + eyesWide) / 2;
      } else if (frown > .36 && browUp > .18) {
        next = 'sad';
        confidence = (frown + browUp) / 2;
      } else if (browDown > .48 &&
          score('mouthPressLeft') + score('mouthPressRight') > .5) {
        next = 'serious';
        confidence = browDown;
      }

      if (next == _candidate) {
        _candidateFrames++;
      } else {
        _candidate = next;
        _candidateFrames = 1;
      }
      final requiredFrames = next == 'sleepy' ? 5 : 3;
      // 在服务端四秒有效期内刷新持续表情；该值是特征强度而非情绪概率。
      if (_candidateFrames >= requiredFrames &&
          (next != _published ||
              now.difference(_lastPublished).inSeconds >= 1)) {
        _published = next;
        _lastPublished = now;
        onEmotion(FaceEmotionSignal(next, confidence.clamp(0, 1).toDouble()));
      }
      if (onSnapshot != null && now.difference(_lastSnapshot).inMilliseconds >= 1800) {
        _lastSnapshot = now;
        final jpeg = await compute(_encodeCameraFrame, <String, Object>{
          'width': image.width, 'height': image.height,
          'rotation': controller?.description.sensorOrientation ?? 0,
          'planes': image.planes.map((p) => <String, Object>{
            'bytes': p.bytes, 'rowStride': p.bytesPerRow,
            'pixelStride': p.bytesPerPixel ?? 1,
          }).toList(growable: false),
        });
        if (!_closed && jpeg.isNotEmpty) onSnapshot?.call(jpeg);
      }
    } on PlatformException {
      // 摄像头或模型故障不能中断语音通话。
    } finally {
      _processing = false;
    }
  }

  Future<void> stop() async {
    _closed = true;
    _facePresent = null;
    final active = controller;
    controller = null;
    if (active != null) {
      try {
        if (active.value.isStreamingImages) await active.stopImageStream();
      } catch (_) {}
      await active.dispose();
    }
    try {
      await _channel.invokeMethod<void>('close');
    } catch (_) {}
  }

  Future<void> dispose() => stop();
}

Uint8List _encodeCameraFrame(Map<String, Object> frame) {
  final width = frame['width'] as int, height = frame['height'] as int;
  final planes = (frame['planes'] as List).cast<Map<String, Object>>();
  if (planes.length < 3 || width <= 0 || height <= 0) return Uint8List(0);
  final yPlane = planes[0], uPlane = planes[1], vPlane = planes[2];
  final yBytes = yPlane['bytes'] as Uint8List;
  final uBytes = uPlane['bytes'] as Uint8List;
  final vBytes = vPlane['bytes'] as Uint8List;
  final output = img.Image(width: width, height: height);
  for (var y = 0; y < height; y++) {
    for (var x = 0; x < width; x++) {
      final yy = yBytes[y * (yPlane['rowStride'] as int) + x * (yPlane['pixelStride'] as int)];
      final uvx = x ~/ 2, uvy = y ~/ 2;
      final u = uBytes[uvy * (uPlane['rowStride'] as int) + uvx * (uPlane['pixelStride'] as int)] - 128;
      final v = vBytes[uvy * (vPlane['rowStride'] as int) + uvx * (vPlane['pixelStride'] as int)] - 128;
      output.setPixelRgb(x, y,
        (yy + 1.402 * v).round().clamp(0, 255),
        (yy - .344136 * u - .714136 * v).round().clamp(0, 255),
        (yy + 1.772 * u).round().clamp(0, 255));
    }
  }
  final angle = (frame['rotation'] as int) % 360;
  final upright = angle == 0 ? output : img.copyRotate(output, angle: angle);
  final small = upright.width > 360 ? img.copyResize(upright, width: 360) : upright;
  return Uint8List.fromList(img.encodeJpg(small, quality: 64));
}
