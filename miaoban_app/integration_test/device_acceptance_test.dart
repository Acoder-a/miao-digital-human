import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:just_audio/just_audio.dart';
import 'package:video_player/video_player.dart';
import 'package:miaoban_app/main.dart';
import 'package:miaoban_app/app/app.dart';
import 'package:miaoban_app/core/models.dart';
import 'package:miaoban_app/services/local/database_service.dart';
import 'package:go_router/go_router.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();
  testWidgets(
    'Real Android: navigation, camera, video, audio, collage, persistence and reminder',
    (tester) async {
      final app = await initializeApp();
      await tester.pumpWidget(MiaobanApp(controller: app));
      await tester.pump(const Duration(seconds: 2));
      expect(find.text('喵伴 · 随行'), findsOneWidget);
      for (final label in ['生活', '助理', '记忆', '形象', '喵伴']) {
        await tester.tap(find.text(label).last);
        await tester.pump(const Duration(milliseconds: 700));
        expect(tester.takeException(), isNull, reason: 'navigation $label');
      }
      final ids = app.expressions.expressions.map((e) => e.id).toList();
      for (final id in ids) {
        await app.device.playExpression(id);
        await tester.pump(const Duration(milliseconds: 80));
      }
      await app.expressions.assign('idle', 'smile');
      await app.camera.initialize();
      final photo = await app.saveCapture(
        await app.device.capturePhoto(),
        MediaKind.photo,
      );
      expect(await File(photo.path).exists(), isTrue);
      expect(photo.width, greaterThan(0));
      await app.camera.dispose();
      await app.camera.initialize(video: true);
      await app.device.startVideo();
      await tester.pump(const Duration(seconds: 3));
      final movie = await app.saveCapture(
        await app.device.stopVideo(),
        MediaKind.video,
      );
      await app.camera.dispose();
      expect(movie.durationMs, greaterThan(1000));
      expect(movie.bytes, greaterThan(0));
      final player = VideoPlayerController.file(File(movie.path));
      await player.initialize();
      await player.play();
      await tester.pump(const Duration(seconds: 1));
      expect(player.value.position.inMilliseconds, greaterThan(0));
      await player.dispose();
      await app.device.startAudio();
      await tester.pump(const Duration(seconds: 3));
      final voice = await app.saveCapture(
        await app.device.stopAudio(),
        MediaKind.audio,
        category: '验收录音',
      );
      expect(voice.durationMs, greaterThan(1000));
      final audio = AudioPlayer();
      await audio.setFilePath(voice.path);
      audio.play();
      await tester.pump(const Duration(seconds: 1));
      expect(audio.position.inMilliseconds, greaterThan(0));
      await audio.dispose();
      await app.db.updateMedia(voice.id!, {'title': '验收录音已重命名'});
      expect((await app.db.media(query: '已重命名')).single.id, voice.id);
      await app.favorite(photo);
      expect(
        (await app.db.media()).firstWhere((e) => e.id == photo.id).favorite,
        isTrue,
      );
      final collage = await app.media.collage(List.filled(9, photo.path));
      expect(collage.width, 1200);
      expect(collage.height, 1200);
      final exported = await const MethodChannel('cn.miaoban/device')
          .invokeMethod<String>('exportImage', {'path': collage.path});
      expect(exported, startsWith('content://'));
      final extra = await app.media.importFile(
        photo.path,
        MediaKind.photo,
        title: '待删除验收副本',
      );
      await app.media.delete(extra);
      expect(await File(extra.path).exists(), isFalse);
      expect(await app.db.media(query: '待删除验收副本'), isEmpty);
      await app.refresh();
      // 操作真实待办编辑页面，而不只测试底层仓库。
      final routeContext = tester.element(find.text('喵伴 · 随行'));
      GoRouter.of(routeContext).push('/tasks');
      await tester.pump(const Duration(seconds: 1));
      await tester.tap(find.text('新建任务'));
      await tester.pump(const Duration(milliseconds: 500));
      await tester.enterText(
        find.byKey(const Key('todo-title')),
        '真机验收：确认资料保存',
      );
      await tester.tap(find.text('保存任务'));
      await tester.pump(const Duration(seconds: 1));
      final task = (await app.db.todos(query: '真机验收：确认资料保存')).first;
      await app.saveTodo(task.copyWith(done: true));
      expect((await app.db.todos(query: task.title)).first.done, isTrue);
      final alert = Todo(
        title: '喵伴真机提醒验证',
        createdAt: DateTime.now(),
        dueAt: DateTime.now().add(const Duration(seconds: 30)),
        reminder: true,
      );
      final warning = await app.saveTodo(alert);
      expect(warning, isNull);
      final reminder = (await app.db.todos(query: alert.title)).first;
      final pending = await app.notifications.plugin
          .pendingNotificationRequests();
      expect(pending.any((p) => p.id == reminder.id), isTrue);
      final second = DatabaseService();
      await second.open();
      expect((await second.media()).any((m) => m.id == movie.id), isTrue);
      expect((await second.todos()).any((t) => t.id == task.id), isTrue);
      // sqflite 按路径共享连接，此处不能关闭该句柄。
      debugPrint(
        'ACCEPTANCE: photo=${photo.width}x${photo.height}; video=${movie.width}x${movie.height}, duration=${movie.durationMs}, fps=${movie.fps}; audio=${voice.durationMs}; collage=${collage.width}x${collage.height}; notification_id=${reminder.id}',
      );
      expect(tester.takeException(), isNull);
      await app.audio.dispose();
      await tester.pumpWidget(const SizedBox());
      app.expressions.dispose();
    },
  );
}
