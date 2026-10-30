import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:miaoban_app/features/gallery/companion_page.dart';
import 'package:miaoban_app/services/backend_service.dart';

void main() {
  testWidgets(
    'companion creation explains unavailable optional models on a narrow phone',
    (tester) async {
      tester.view.physicalSize = const Size(320, 740);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: CreateCompanionProfileSheet(
              service: BackendService('http://127.0.0.1:8000'),
              capabilities: const {
                'voices': [
                  {'id': 'zf_001', 'name': '女声 1'},
                  {'id': 'zm_009', 'name': '男声 1'},
                ],
                'clone_ready': false,
                'avatar_ready': false,
              },
            ),
          ),
        ),
      );

      expect(find.text('创建陪伴人物'), findsOneWidget);
      expect(find.text('当前服务暂未提供音色克隆，仍可使用预设声音。'), findsOneWidget);
      expect(find.text('照片可先作为通话形象；动漫化服务恢复后可在人物卡片重试生成。'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
}
