import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:miaoban_app/services/digital_human_controller.dart';

Uint8List wav(int rate, List<int> samples, {int channels = 1}) {
  final bytes = Uint8List(44 + samples.length * 2);
  final data = ByteData.sublistView(bytes);
  void tag(int offset, String value) =>
      bytes.setRange(offset, offset + 4, value.codeUnits);
  tag(0, 'RIFF');
  tag(8, 'WAVE');
  tag(12, 'fmt ');
  tag(36, 'data');
  data.setUint32(4, bytes.length - 8, Endian.little);
  data.setUint32(16, 16, Endian.little);
  data.setUint16(20, 1, Endian.little);
  data.setUint16(22, channels, Endian.little);
  data.setUint32(24, rate, Endian.little);
  data.setUint16(34, 16, Endian.little);
  data.setUint32(40, samples.length * 2, Endian.little);
  for (var i = 0; i < samples.length; i++) {
    data.setInt16(44 + i * 2, samples[i], Endian.little);
  }
  return bytes;
}

void main() {
  test('16 kHz 保留音量与正负极性', () {
    expect(wavToAvatarPcm(wav(16000, [0, 16384, -32768])), [0, .5, -1]);
  });
  test('双声道先混合，48 kHz 平均重采样且保留时长', () {
    final result = wavToAvatarPcm(
      wav(48000, [16384, 16384, 0, 0, -16384, -16384], channels: 2),
    );
    expect(result, [0]);
  });
  test('24 kHz 非整倍数区间与尾部处理', () {
    final result = wavToAvatarPcm(wav(24000, [16384, 0, -16384]));
    expect(result.length, 2);
    expect(result[0], closeTo(1 / 3, 1e-6));
    expect(result[1], closeTo(-1 / 3, 1e-6));
    expect(wavToAvatarPcm(wav(24000, [16384])).single, .5);
  });
  test('拒绝压缩格式和截断文件，不把文件头当音频', () {
    final compressed = wav(16000, [1, 2]);
    ByteData.sublistView(compressed).setUint16(20, 3, Endian.little);
    expect(() => wavToAvatarPcm(compressed), throwsFormatException);
    expect(
      () => wavToAvatarPcm(wav(16000, [1, 2]).sublist(0, 46)),
      throwsFormatException,
    );
  });
}
