import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:sqflite_common_ffi/sqflite_ffi.dart';

import 'package:miaoban_app/app/app_controller.dart';
import 'package:miaoban_app/features/assistant/companion_chat_page.dart';
import 'package:miaoban_app/features/companion/companion_robot_panel.dart';
import 'package:miaoban_app/services/api/backend_service.dart';
import 'package:miaoban_app/services/local/database_service.dart';
import 'package:miaoban_app/services/media/expression_service.dart';
import 'package:miaoban_app/services/media/media_service.dart';
import 'package:miaoban_app/services/local/notification_service.dart';

class _ChatBackend extends BackendService {
  _ChatBackend() : super('http://127.0.0.1');

  int sends = 0;
  String? lastSession;
  List<Map<String, String>>? lastHistory;

  @override
  Future<Map<String, dynamic>> sendHarnessEvent(
    String sessionId,
    String text, {
    Map<String, dynamic> payload = const {},
    String? eventId,
    List<Map<String, String>>? history,
    bool chatOnly = false,
  }) async {
    expect(chatOnly, isTrue);
    sends++;
    lastSession = sessionId;
    lastHistory = history;
    return {'message': '回复：$text', 'state': 'completed'};
  }
}

class _ChatApp extends AppController {
  _ChatApp(DatabaseService db, SharedPreferences prefs)
    : super(
        db,
        MediaService(db)..root = Directory.systemTemp,
        ExpressionService(prefs),
        prefs,
        NotificationService(),
      );

  final backend = _ChatBackend();

  @override
  Future<BackendService?> ensureAi({bool force = false}) async => backend;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late _ChatApp app;

  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    sqfliteFfiInit();
    final db = DatabaseService()
      ..db = await databaseFactoryFfi.openDatabase(inMemoryDatabasePath);
    app = _ChatApp(db, await SharedPreferences.getInstance())
      ..username = 'chat-test-account'
      ..sessionToken = 'chat-test-session';
  });

  tearDown(() async {
    await app.db.db.close();
    app.expressions.dispose();
    app.dispose();
  });

  testWidgets(
    'chat keeps its conversation after reopening and summons inline',
    (tester) async {
      tester.view.physicalSize = const Size(320, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      Widget page() => MaterialApp(
        home: AppScope(controller: app, child: const CompanionChatPage()),
      );

      Future<void> waitFor(Finder finder) async {
        for (var i = 0; i < 100; i++) {
          await tester.pump(const Duration(milliseconds: 20));
          if (finder.evaluate().isNotEmpty) return;
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 20)),
          );
        }
        expect(finder, findsOneWidget);
      }

      Future<void> send(String text) async {
        await tester.enterText(find.byType(TextField), text);
        await tester.pump();
        await tester.runAsync(() => tester.tap(find.byTooltip('发送消息')));
        await waitFor(find.text('回复：$text'));
        await tester.pumpAndSettle();
      }

      await tester.runAsync(() => tester.pumpWidget(page()));
      await waitFor(find.textContaining('在想些什么？'));
      await send('你好，喵伴');
      final firstSession = app.backend.lastSession;
      expect(firstSession, isNotEmpty);
      expect(app.backend.lastHistory, isEmpty);

      await tester.tap(find.byTooltip('对话历史'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('召唤大肥鱼'));
      await tester.pumpAndSettle();
      expect(find.byType(CompanionRobotPanel), findsOneWidget);
      expect(find.text('回复：你好，喵伴'), findsOneWidget);
      await tester.tap(find.byTooltip('收起喵伴'));
      await tester.pumpAndSettle();
      expect(find.byType(CompanionRobotPanel), findsNothing);

      await tester.pumpWidget(const SizedBox());
      await tester.runAsync(() => tester.pumpWidget(page()));
      await waitFor(find.text('回复：你好，喵伴'));
      await send('你还记得上一句吗？');
      expect(app.backend.sends, 2);
      expect(app.backend.lastSession, firstSession);
      expect(app.backend.lastHistory, [
        {'role': 'user', 'text': '你好，喵伴'},
        {'role': 'assistant', 'text': '回复：你好，喵伴'},
      ]);
      expect(tester.takeException(), isNull);
    },
    variant: const TargetPlatformVariant({TargetPlatform.windows}),
  );
}
