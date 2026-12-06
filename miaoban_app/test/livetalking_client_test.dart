import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:miaoban_app/services/realtime/livetalking_client.dart';

void main() {
  test(
    'interrupt cancellation skips an obsolete LiveTalking audio turn',
    () async {
      final client = LiveTalkingClient('http://127.0.0.1:1')
        ..sessionId = 'obsolete-session';
      final completed = await client.queueAudioAndWait(
        Uint8List.fromList([1, 2, 3]),
        isCancelled: () => true,
      );
      expect(completed, isFalse);
      await client.dispose();
    },
  );

  test(
    'uploads video through the official Wav2Lip task API and polls progress',
    () async {
      final requests = <String>[];
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      final subscription = server.listen((request) async {
        requests.add('${request.method} ${request.uri.path}');
        request.response.headers.contentType = ContentType.json;
        if (request.method == 'GET' &&
            request.uri.path == '/api/avatar/tasks') {
          request.response.write(
            jsonEncode({
              'code': 0,
              'data': {'tasks': []},
            }),
          );
        } else if (request.method == 'POST' &&
            request.uri.path == '/api/avatar/task') {
          final bytes = await request.fold<List<int>>(<int>[], (all, chunk) {
            all.addAll(chunk);
            return all;
          });
          final payload = String.fromCharCodes(bytes);
          expect(payload, contains('name="model"\r\n\r\nwav2lip'));
          expect(payload, contains('name="img_size"\r\n\r\n256'));
          expect(payload, contains('name="face_det_batch_size"\r\n\r\n4'));
          expect(payload, contains('name="video_file";'));
          request.response.write(
            jsonEncode({
              'code': 0,
              'data': {'task_id': 'task-1'},
            }),
          );
        } else if (request.method == 'GET' &&
            request.uri.path == '/api/avatar/task/task-1') {
          request.response.write(
            jsonEncode({
              'code': 0,
              'data': {
                'task_id': 'task-1',
                'avatar_id': 'miaoban_profile_test',
                'model_type': 'wav2lip',
                'status': 'completed',
                'progress': 100,
              },
            }),
          );
        } else {
          request.response.statusCode = HttpStatus.notFound;
        }
        await request.response.close();
      });
      final client = LiveTalkingClient(
        'http://${server.address.address}:${server.port}',
      );
      final video = File('${Directory.systemTemp.path}/livetalking-test.mp4');
      await video.writeAsBytes([0, 0, 0, 0]);
      final progress = <(String, int)>[];
      try {
        await client.prepareAvatar(
          'profile-test',
          video,
          force: true,
          onProgress: (state, value) => progress.add((state, value)),
        );
        expect(requests, contains('POST /api/avatar/task'));
        expect(requests, contains('GET /api/avatar/task/task-1'));
        expect(progress, contains(('completed', 100)));
      } finally {
        await client.dispose();
        await subscription.cancel();
        await server.close(force: true);
        await video.delete();
      }
    },
  );
}
