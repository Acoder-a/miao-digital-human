import 'dart:io';

import 'package:record/record.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

class AudioService {
  AudioRecorder? _recorder;
  AudioRecorder get recorder => _recorder ??= AudioRecorder();
  bool recording = false;
  bool _starting = false;
  Future<String>? _stopping;
  String? _path;
  Future<void> start({bool longForm = false}) async {
    if (recording || _starting || _stopping != null) {
      throw StateError('录音正在启动或保存，请稍候');
    }
    _starting = true;
    try {
      if (!await recorder.hasPermission()) {
        throw StateError('需要麦克风权限才能录音');
      }
      _path = p.join(
        (await getTemporaryDirectory()).path,
        'recording_${DateTime.now().microsecondsSinceEpoch}.m4a',
      );
      await recorder.start(
        RecordConfig(
          encoder: AudioEncoder.aacLc,
          // 48 kbps 单声道 AAC 一小时约 22 MB；短通话仍沿用原有音质配置。
          bitRate: longForm ? 48000 : 128000,
          sampleRate: longForm ? 16000 : 44100,
          numChannels: longForm ? 1 : 2,
        ),
        path: _path!,
      );
      recording = true;
    } finally {
      _starting = false;
    }
  }

  Future<String> stop() => _stopping ??= _stop();

  Future<String> _stop() async {
    try {
      final path = await recorder.stop();
      recording = false;
      if (path == null || !await File(path).exists()) {
        throw StateError('录音未生成文件');
      }
      return path;
    } finally {
      _stopping = null;
    }
  }

  Future<void> dispose() async {
    await _recorder?.dispose();
  }
}
