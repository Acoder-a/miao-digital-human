// 桌面端 Widget 渲染仅用于视觉检查，不代表 Android 实机截图。
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:miaoban_app/app/app.dart';
import 'package:miaoban_app/app/app_controller.dart';
import 'package:miaoban_app/services/media/expression_service.dart';
import 'package:miaoban_app/services/media/media_service.dart';
import 'package:miaoban_app/services/local/notification_service.dart';

import '../test/navigation_test.dart' show EmptyDatabase;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AppController app;
  setUpAll(() async {
    final font = File(
      const String.fromEnvironment(
        'QA_FONT',
        defaultValue: r'C:\Windows\Fonts\msyh.ttc',
      ),
    );
    if (await font.exists()) {
      final loader = FontLoader('Roboto')
        ..addFont(font.readAsBytes().then((b) => ByteData.sublistView(b)));
      await loader.load();
    }
    final icons = FontLoader('MaterialIcons')
      ..addFont(rootBundle.load('fonts/MaterialIcons-Regular.otf'));
    await icons.load();
    // 这是 tool/ 下手动运行的 flutter_test 入口，不属于生产代码。
    // ignore: invalid_use_of_visible_for_testing_member
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final expressions = ExpressionService(prefs);
    await expressions.load();
    final db = EmptyDatabase();
    final media = MediaService(db)..root = Directory.systemTemp;
    app = AppController(db, media, expressions, prefs, NotificationService());
  });
  testWidgets('Render local UI previews', (tester) async {
    tester.view.physicalSize = const Size(390, 844);
    tester.view.devicePixelRatio = 1;
    const key = Key('preview-root');
    await tester.pumpWidget(
      RepaintBoundary(
        key: key,
        child: MiaobanApp(controller: app),
      ),
    );
    await tester.pump(const Duration(milliseconds: 600));
    final loginContext = tester.element(find.byKey(key));
    await tester.runAsync(() async {
      for (final name in const [
        'smile', 'laugh', 'shy', 'snigger', 'yummy',
        'ponder', 'shocked', 'question', 'music',
      ]) {
        await precacheImage(AssetImage('assets/emote_thumbs/$name.png'), loginContext);
      }
    });
    await tester.pump(const Duration(milliseconds: 100));
    final output = Directory(
      const String.fromEnvironment(
        'QA_OUTPUT',
        defaultValue: r'E:\毕设设计\docs\ui-previews',
      ),
    );
    await tester.runAsync(() async {
      final boundary = tester.renderObject<RenderRepaintBoundary>(find.byKey(key));
      final image = await boundary.toImage(pixelRatio: 2);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      image.dispose();
      await output.create(recursive: true);
      await File('${output.path}/login.png').writeAsBytes(png!.buffer.asUint8List());
    });
    await app.acceptLogin('', {
      'access_token': 'preview-session', 'username': 'preview',
    });
    await tester.pump(const Duration(milliseconds: 400));
    final router = GoRouter.of(tester.element(find.text('喵伴 · 随行')));
    for (final route in [
      '/',
      '/characters',
      '/life',
      '/assistant',
      '/comic',
      '/tasks',
      '/device',
      '/memories',
    ]) {
      router.go(route);
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      await tester.runAsync(() async {
        await Future<void>.delayed(const Duration(milliseconds: 200));
      });
      await tester.pump();
      expect(tester.takeException(), isNull, reason: route);
      final boundary = tester.renderObject<RenderRepaintBoundary>(
        find.byKey(key),
      );
      await tester.runAsync(() async {
        final image = await boundary.toImage(pixelRatio: 2);
        final png = await image.toByteData(format: ui.ImageByteFormat.png);
        image.dispose();
        await output.create(recursive: true);
        await File(
          '${output.path}/${route == '/' ? 'home' : route.substring(1)}.png',
        ).writeAsBytes(png!.buffer.asUint8List());
      });
      if (route == '/characters') {
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -1500));
        await tester.pump(const Duration(milliseconds: 350));
        expect(tester.takeException(), isNull);
        await tester.runAsync(() async {
          final image = await boundary.toImage(pixelRatio: 2);
          final png = await image.toByteData(format: ui.ImageByteFormat.png);
          image.dispose();
          await File('${output.path}/characters-mapping.png')
              .writeAsBytes(png!.buffer.asUint8List());
        });
      }
    }
    await app.theme(ThemeMode.dark);
    router.go('/');
    await tester.pump();
    // 逐帧推进动画；一次性跳时可能让嵌套的 Material 文字或图标动画在末帧才启动，
    // 导致截图捕获到旧颜色。
    for (var i = 0; i < 12; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    await tester.runAsync(() async {
      final image = await tester
          .renderObject<RenderRepaintBoundary>(find.byKey(key))
          .toImage(pixelRatio: 2);
      final png = await image.toByteData(format: ui.ImageByteFormat.png);
      image.dispose();
      await File('${output.path}/home-dark.png')
          .writeAsBytes(png!.buffer.asUint8List());
    });
    await tester.pumpWidget(const SizedBox());
    app.expressions.dispose();
    app.dispose();
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
  });
}
