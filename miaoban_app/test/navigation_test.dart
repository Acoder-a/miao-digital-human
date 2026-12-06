import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:miaoban_app/app/app.dart';
import 'package:miaoban_app/app/app_controller.dart';
import 'package:miaoban_app/core/models.dart';
import 'package:miaoban_app/services/local/database_service.dart';
import 'package:miaoban_app/services/media/expression_service.dart';
import 'package:miaoban_app/services/media/media_service.dart';
import 'package:miaoban_app/services/local/notification_service.dart';

// 导航测试只覆盖 Widget；SQLite 持久化由独立测试验证。
class EmptyDatabase extends DatabaseService {
  @override
  Future<List<MediaEntry>> media({String query = ''}) async => [];
  @override
  Future<List<Todo>> todos({String query = ''}) async => [];
  @override
  Future<List<AiReport>> reports(String kind) async => [];
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AppController controller;
  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final expressions = ExpressionService(prefs);
    await expressions.load();
    final db = EmptyDatabase();
    final media = MediaService(db)..root = Directory.systemTemp;
    controller = AppController(
      db,
      media,
      expressions,
      prefs,
      NotificationService(),
    );
    controller.sessionToken = 'widget-test-session';
    controller.username = 'tester';
  });
  tearDown(() {
    controller.expressions.dispose();
    controller.dispose();
  });
  for (final dark in [false, true]) {
    testWidgets('All local pages render on a narrow phone, dark=$dark', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(320, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await controller.theme(dark ? ThemeMode.dark : ThemeMode.light);
      await tester.pumpWidget(MiaobanApp(controller: controller));
      await tester.pump(const Duration(milliseconds: 200));
      expect(tester.takeException(), isNull);
      final router = GoRouter.of(tester.element(find.text('喵伴 · 随行')));
      for (final route in [
        '/life',
        '/assistant',
        '/memories',
        '/characters',
        '/comic',
        '/tasks',
        '/reports/meeting',
        '/reports/medical',
        '/device',
        '/display',
        '/agent-jobs',
      ]) {
        router.go(route);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 400));
        expect(tester.takeException(), isNull, reason: route);
      }
      await tester.pumpWidget(const SizedBox());
    }, timeout: const Timeout(Duration(seconds: 30)));
  }
}
