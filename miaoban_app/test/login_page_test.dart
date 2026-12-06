import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:miaoban_app/app/app.dart';
import 'package:miaoban_app/app/app_controller.dart';
import 'package:miaoban_app/core/models.dart';
import 'package:miaoban_app/services/local/database_service.dart';
import 'package:miaoban_app/services/media/expression_service.dart';
import 'package:miaoban_app/services/media/media_service.dart';
import 'package:miaoban_app/services/local/notification_service.dart';

class EmptyDatabase extends DatabaseService {
  @override
  Future<List<MediaEntry>> media({String query = ''}) async => [];
  @override
  Future<List<Todo>> todos({String query = ''}) async => [];
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  testWidgets('Light phone login concept renders on a narrow phone', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(320, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final expressions = ExpressionService(prefs);
    await expressions.load();
    final controller = AppController(
      EmptyDatabase(),
      MediaService(EmptyDatabase())..root = Directory.systemTemp,
      expressions,
      prefs,
      NotificationService(),
    );
    addTearDown(() {
      expressions.dispose();
      controller.dispose();
    });
    await tester.pumpWidget(MiaobanApp(controller: controller));
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.text('欢迎回来'), findsOneWidget);
    expect(find.text('登录喵伴'), findsOneWidget);
    expect(find.text('注册账号'), findsOneWidget);
    expect(find.text('忘记密码？'), findsOneWidget);
    expect(find.text('请输入手机号'), findsOneWidget);
    expect(find.textContaining('后端地址'), findsNothing);
    for (var index = 0; index < 9; index++) {
      expect(find.byKey(ValueKey('login-expression-$index')), findsOneWidget);
    }
    expect(find.byType(ClipOval), findsNWidgets(9));
    expect(find.text('喵伴 · 随行'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
