import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:miaoban_app/core/models.dart';
import 'package:miaoban_app/services/local/database_service.dart';
import 'package:miaoban_app/services/media/media_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  sqfliteFfiInit();
  databaseFactory = databaseFactoryFfi;
  test(
    'SQLite survives reopen, isolates literal searches, edits and deletes',
    () async {
      final temp = await Directory.systemTemp.createTemp('miaoban_db_');
      final path = '${temp.path}/test.db';
      var db = DatabaseService();
      await db.open(path: path);
      final todo = Todo(
        title: '完成 100%_任务',
        note: "引号 ' 与 SQL",
        createdAt: DateTime(2026, 10, 11),
        dueAt: DateTime(2026, 10, 12),
        reminder: true,
      );
      final id = await db.saveTodo(todo);
      await db.addMedia(
        MediaEntry(
          title: '会议 A',
          path: '/private/a.m4a',
          kind: MediaKind.audio,
          createdAt: DateTime(2026, 10, 11),
          bytes: 1234,
          category: '会议 / 组会',
        ),
      );
      await db.db.close();
      db = DatabaseService();
      await db.open(path: path);
      expect((await db.todos(query: '%_')).single.id, id);
      expect(await db.todos(query: "' OR 1=1 --"), isEmpty);
      expect((await db.media(query: '组会')).single.bytes, 1234);
      await db.saveTodo(todo.copyWith(id: id, done: true));
      expect((await db.todos()).single.done, isTrue);
      await db.deleteTodo(id);
      expect(await db.todos(), isEmpty);
      await db.db.close();
      await temp.delete(recursive: true);
    },
  );
  test(
    'Nine-grid uses all nine images in order and creates real JPEG',
    () async {
      final dir = await Directory.systemTemp.createTemp('miaoban_grid_');
      final paths = <String>[];
      for (var i = 0; i < 9; i++) {
        final source = img.Image(width: 80 + i * 5, height: 100);
        img.fill(source, color: img.ColorRgb8(i * 25, 30, 200));
        final path = '${dir.path}/$i.png';
        await File(path).writeAsBytes(img.encodePng(source));
        paths.add(path);
      }
      final output = img.decodeJpg(buildCollage(paths))!;
      expect(output.width, 1200);
      expect(output.height, 1200);
      for (var i = 0; i < 9; i++) {
        final pixel = output.getPixel(
          200 + (i % 3) * 396,
          200 + (i ~/ 3) * 396,
        );
        expect(pixel.r, closeTo(i * 25, 4));
      }
      expect(
        () => buildCollage(['${dir.path}/missing.png']),
        throwsA(isA<FileSystemException>()),
      );
      await dir.delete(recursive: true);
    },
  );
  test('Every expression and state refers to a real bundled asset', () async {
    final j = jsonDecode(
      await File('assets/emotes/catalog.json').readAsString(),
    ) as Map<String, dynamic>;
    final list = j['expressions'] as List;
    expect(list.length, 23);
    final ids = list.map((e) => e['id']).toSet();
    for (final e in list) {
      expect(await File(e['asset'] as String).exists(), isTrue);
      expect(await File(e['thumbnail'] as String).exists(), isTrue);
      expect(e['width'], 240);
      expect(e['frames'], greaterThan(1));
    }
    for (final id in (j['states'] as Map).values) {
      expect(ids.contains(id), isTrue);
    }
  });
}
