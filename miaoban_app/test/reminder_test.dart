import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';
import 'package:miaoban_app/app/app_controller.dart';
import 'package:miaoban_app/core/models.dart';
import 'package:miaoban_app/services/local/database_service.dart';
import 'package:miaoban_app/services/media/expression_service.dart';
import 'package:miaoban_app/services/media/media_service.dart';
import 'package:miaoban_app/services/local/notification_service.dart';

class TestNotifications extends NotificationService {
  bool allowed = false;
  bool failSchedule = false;
  final scheduled = <int, Todo>{};
  @override
  Future<bool> requestPermission() async => allowed;
  @override
  Future<void> schedule(Todo t) async {
    if (failSchedule) throw StateError('test scheduling failure');
    scheduled[t.id!] = t;
  }

  @override
  Future<void> cancel(int id) async {
    scheduled.remove(id);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  sqfliteFfiInit();
  databaseFactory = databaseFactoryFfi;
  late AppController app;
  late TestNotifications notifications;
  late Directory dir;
  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final db = DatabaseService();
    await db.open(path: inMemoryDatabasePath);
    dir = await Directory.systemTemp.createTemp('miaoban_reminder_');
    notifications = TestNotifications();
    app = AppController(
      db,
      MediaService(db)..root = dir,
      ExpressionService(prefs),
      prefs,
      notifications,
    );
  });
  tearDown(() async {
    await app.db.db.close();
    await dir.delete();
    app.expressions.dispose();
    app.dispose();
  });
  Todo task() => Todo(
    title: '真实提醒状态',
    createdAt: DateTime.now(),
    dueAt: DateTime.now().add(const Duration(hours: 1)),
    reminder: true,
  );
  test(
    'Permission denial saves todo without pretending a reminder exists',
    () async {
      expect(await app.saveTodo(task()), contains('未设置提醒'));
      expect(app.todos.single.reminder, isFalse);
      expect(notifications.scheduled, isEmpty);
    },
  );
  test('Edits, completion, reopening and deletion reconcile the scheduled reminder', () async {
    notifications.allowed = true;
    expect(await app.saveTodo(task()), isNull);
    final stored = app.todos.single;
    expect(notifications.scheduled.containsKey(stored.id), isTrue);
    await app.saveTodo(stored.copyWith(done: true));
    expect(notifications.scheduled, isEmpty);
    await app.saveTodo(stored.copyWith(done: false));
    expect(notifications.scheduled.length, 1);
    await app.deleteTodo(stored);
    expect(notifications.scheduled, isEmpty);
    expect(app.todos, isEmpty);
  });
  test(
    'Scheduling failure never leaves a misleading enabled reminder flag',
    () async {
      notifications
        ..allowed = true
        ..failSchedule = true;
      expect(await app.saveTodo(task()), contains('提醒设置失败'));
      expect(app.todos.single.reminder, isFalse);
    },
  );
}
