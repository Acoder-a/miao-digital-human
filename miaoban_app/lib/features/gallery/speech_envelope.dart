import 'dart:math' as math;
import 'dart:typed_data';

/// 从 TTS 返回的 PCM WAV 提取局部动画强度，用来驱动形象发光。
/// 该信号不包含音素级口型同步信息。
class SpeechEnvelope {
  static const frameMilliseconds = 50;

  /// 兼容旧版后端缓存中的流式 WAV 占位头；保留 PCM 数据，仅修正文件长度后交给 Android。
  static Uint8List playableWav(Uint8List wav) {
    if (wav.length < 44 || _tag(wav, 0) != 'RIFF' || _tag(wav, 8) != 'WAVE') {
      throw const FormatException('语音文件不是有效的 WAV');
    }
    final result = Uint8List.fromList(wav);
    final header = ByteData.sublistView(result);
    header.setUint32(4, result.length - 8, Endian.little);
    var offset = 12;
    while (offset + 8 <= result.length) {
      final size = header.getUint32(offset + 4, Endian.little);
      final available = result.length - offset - 8;
      if (_tag(result, offset) == 'data') {
        header.setUint32(offset + 4, math.min(size, available), Endian.little);
        return result;
      }
      if (size > available) break;
      offset += 8 + size + (size.isOdd ? 1 : 0);
    }
    throw const FormatException('语音文件缺少音频数据');
  }

  static List<double> fromWav(Uint8List wav) {
    if (wav.length < 44 || _tag(wav, 0) != 'RIFF' || _tag(wav, 8) != 'WAVE') {
      return const [];
    }
    final bytes = ByteData.sublistView(wav);
    var offset = 12;
    var sampleRate = 0;
    var channels = 0;
    var bitDepth = 0;
    var format = 0;
    var dataStart = 0;
    var dataLength = 0;
    while (offset + 8 <= wav.length) {
      final size = bytes.getUint32(offset + 4, Endian.little);
      final start = offset + 8;
      if (size > wav.length - start) break;
      switch (_tag(wav, offset)) {
        case 'fmt ':
          if (size >= 16) {
            format = bytes.getUint16(start, Endian.little);
            channels = bytes.getUint16(start + 2, Endian.little);
            sampleRate = bytes.getUint32(start + 4, Endian.little);
            bitDepth = bytes.getUint16(start + 14, Endian.little);
          }
          break;
        case 'data':
          dataStart = start;
          dataLength = size;
          break;
      }
      offset = start + size + (size.isOdd ? 1 : 0);
    }
    if (format != 1 ||
        bitDepth != 16 ||
        channels < 1 ||
        channels > 2 ||
        sampleRate < 8000 ||
        dataLength == 0) {
      return const [];
    }
    final bytesPerSample = channels * 2;
    final totalSamples = dataLength ~/ bytesPerSample;
    final frameSamples = math.max(1, sampleRate * frameMilliseconds ~/ 1000);
    final levels = <double>[];
    for (var start = 0; start < totalSamples; start += frameSamples) {
      final end = math.min(start + frameSamples, totalSamples);
      final stride = math.max(1, (end - start) ~/ 256);
      var squares = 0.0;
      var count = 0;
      for (var i = start; i < end; i += stride) {
        final sample =
            bytes.getInt16(dataStart + i * bytesPerSample, Endian.little) /
            32768.0;
        squares += sample * sample;
        count++;
      }
      levels.add(
        (math.sqrt(squares / math.max(count, 1)) * 8.0).clamp(0.0, 1.0),
      );
    }
    return levels;
  }

  static double at(List<double> levels, Duration position) {
    final index = position.inMilliseconds ~/ frameMilliseconds;
    return index >= 0 && index < levels.length ? levels[index] : 0;
  }

  static String _tag(Uint8List data, int offset) =>
      String.fromCharCodes(data.sublist(offset, offset + 4));
}
