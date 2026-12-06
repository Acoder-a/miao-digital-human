import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:record/record.dart';
import 'package:miaoban_app/services/api/backend_service.dart';
import 'package:miaoban_app/services/realtime/companion_realtime_service.dart';

class _Microphone extends RecordPlatform {
  final frames = StreamController<Uint8List>();
  @override
  Future<void> create(String id) async {}
  @override
  Future<bool> hasPermission(String id, {bool request = true}) async => true;
  @override
  Stream<RecordState> onStateChanged(String id) => const Stream.empty();
  @override
  Future<Stream<Uint8List>> startStream(String id, RecordConfig config) async =>
      frames.stream;
  @override
  Future<String?> stop(String id) async {
    await frames.close();
    return null;
  }

  @override
  Future<void> dispose(String id) async {}
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Uint8List _pcm(int amplitude) {
  final buffer = ByteData(640); // 20 ms at 16 kHz, mono PCM16.
  for (var i = 0; i < 320; i++) {
    buffer.setInt16(i * 2, i.isEven ? amplitude : -amplitude, Endian.little);
  }
  return buffer.buffer.asUint8List();
}

void main() {
  test(
    'stopping playback on speech onset preserves and commits two utterances',
    () async {
      final original = RecordPlatform.instance;
      final microphone = _Microphone();
      RecordPlatform.instance = microphone;
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      final commands = <String>[];
      final jsonMessages = <Map<String, dynamic>>[];
      var audioBytes = 0;
      final commits = [Completer<void>(), Completer<void>()];
      var commitCount = 0;
      server.listen((request) async {
        final socket = await WebSocketTransformer.upgrade(request);
        socket.listen((message) {
          if (message is List<int>) {
            audioBytes += message.length;
            return;
          }
          final decoded = Map<String, dynamic>.from(
            jsonDecode(message as String) as Map,
          );
          jsonMessages.add(decoded);
          final kind = decoded['type'] as String;
          commands.add(kind);
          if (kind == 'commit' && commitCount < commits.length) {
            commits[commitCount++].complete();
          }
        });
      });
      final service = CompanionRealtimeService(
        backend: BackendService('http://127.0.0.1:${server.port}'),
        callId: 'regression',
        voice: 'test',
      );
      final events = service.events.listen((event) {
        // 复现页面的 speech_started 处理；旧逻辑会在此重置 VAD，导致语句无法提交。
        if (event.type == 'speech_started') {
          service.setPlaybackActive(false);
          service
              .finishGreeting(); // Late duplicate completion must be harmless.
        }
      });
      try {
        await service.connect();
        service.finishGreeting();
        service.setVisualFrame(Uint8List(120)..setAll(0, [0xff, 0xd8]));
        for (var turn = 0; turn < 2; turn++) {
          service.setPlaybackActive(turn == 1);
          for (var frame = 0; frame < 60; frame++) {
            microphone.frames.add(_pcm(frame < 30 ? 1400 : 0));
            await Future<void>.delayed(Duration.zero);
          }
          await commits[turn].future.timeout(const Duration(seconds: 3));
          // ASR 等待期间的新声音不能重启或取消当前轮。
          for (var frame = 0; frame < 20; frame++) {
            microphone.frames.add(_pcm(1400));
            await Future<void>.delayed(Duration.zero);
          }
          expect(commands.where((x) => x == 'speech_start').length, turn + 1);
        }
        expect(commands.where((x) => x == 'speech_start').length, 2);
        expect(commitCount, 2);
        expect(audioBytes, greaterThan(60000));
        expect(commands.where((x) => x == 'visual_frame').length, 2);
        expect(
          commands.indexOf('visual_frame'),
          lessThan(commands.indexOf('commit')),
        );
        expect(
          jsonMessages
              .where((message) => message['type'] == 'visual_frame')
              .every((message) => (message['jpeg'] as String).isNotEmpty),
          isTrue,
        );
      } finally {
        await service.close();
        await events.cancel();
        await server.close(force: true);
        RecordPlatform.instance = original;
      }
    },
  );
}
