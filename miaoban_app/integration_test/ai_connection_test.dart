import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:miaoban_app/main.dart';

// 实机运行时使用 `flutter test ... --no-uninstall`；默认清理会卸载应用并删除私有数据。

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('Real Android AI connection and comic request contract', (
    tester,
  ) async {
    await tester.runAsync(() async {
      final app = await initializeApp();
      await app.autoConnectBackend();
      final service = app.ai;
      expect(service, isNotNull, reason: 'Phone could not reach the AI backend');

      final health = await service!.health();
      expect(health['status'], 'ok');
      expect(health['models']['image'], 'qwen-image-3.0');
      final account = await service.authMe();
      expect(account['username'], isNotEmpty);
      expect(await service.jobs(), isA<List<Map<String, dynamic>>>());

      // 仅验证 Android Dio 客户端的 JSON 对象序列化，不调用模型或创建任务、媒体。
      try {
        await service.createComic(<String>[], '治愈水彩');
        fail('An empty comic request must be rejected');
      } on DioException catch (error) {
        expect(error.response?.statusCode, 400);
        expect(error.response?.data['error']['message'], contains('1至9'));
      }
      debugPrint('AI_DEVICE: health=ok, auth=ok, jobs=ok, comic_contract=400');
      app.expressions.dispose();
    });
  });
}
