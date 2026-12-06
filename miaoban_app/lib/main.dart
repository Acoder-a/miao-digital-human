import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app/app.dart';
import 'app/app_controller.dart';
import 'services/local/database_service.dart';
import 'services/media/expression_service.dart';
import 'services/media/media_service.dart';
import 'services/local/notification_service.dart';
import 'features/auth/startup_splash_page.dart';

/// 单步初始化包装：失败时把具体步骤与原始错误一起抛出，
/// 启动页会把这段文字显示出来，避免只看到笼统的“检查存储空间”。
Future<T> _step<T>(String label, Future<T> Function() action) async {
  try {
    return await action();
  } catch (error) {
    throw Exception('$label失败：$error');
  }
}

Future<AppController> initializeApp() async {
  WidgetsFlutterBinding.ensureInitialized();
  final prefs = await _step('读取偏好设置', SharedPreferences.getInstance);
  final db = DatabaseService();
  await _step('打开本地数据库', db.open);
  final media = MediaService(db);
  await _step('准备媒体目录', media.init);
  final expressions = ExpressionService(prefs);
  await _step('加载表情目录', expressions.load);
  final notifications = NotificationService();
  try {
    await notifications.init();
  } catch (e) {
    notifications.startupWarning = '通知初始化失败：$e';
  }
  final controller = AppController(
    db,
    media,
    expressions,
    prefs,
    notifications,
  );
  await _step('恢复登录会话', controller.restoreSession);
  await _step('读取本地资料', controller.refresh);
  // 有效 AI 会话在后台自动恢复，连接失败不会阻塞应用启动。
  unawaited(controller.autoConnectBackend());
  return controller;
}

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const MiaobanLauncher());
}

class MiaobanLauncher extends StatefulWidget {
  const MiaobanLauncher({super.key});

  @override
  State<MiaobanLauncher> createState() => _MiaobanLauncherState();
}

class _MiaobanLauncherState extends State<MiaobanLauncher> {
  late Future<AppController> startup = _start();

  Future<AppController> _start() async {
    final initializing = initializeApp();
    // 初始化与欢迎页展示并行进行，让用户能完整看到 3～5 秒的开场画面。
    await Future<void>.delayed(const Duration(milliseconds: 4000));
    return initializing;
  }

  void retry() => setState(() => startup = _start());

  @override
  Widget build(BuildContext context) => FutureBuilder<AppController>(
    future: startup,
    builder: (context, snapshot) {
      if (snapshot.hasData) return MiaobanApp(controller: snapshot.data!);
      return MaterialApp(
        debugShowCheckedModeBanner: false,
        theme: ThemeData(
          useMaterial3: true,
          colorSchemeSeed: const Color(0xff4387aa),
        ),
        home: StartupSplashPage(
          error: snapshot.error,
          onRetry: snapshot.hasError ? retry : null,
        ),
      );
    },
  );
}
