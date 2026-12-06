import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:miaoban_app/features/companion/companion_page.dart';
import 'package:miaoban_app/services/api/backend_service.dart';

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

      expect(find.text('创建数字人').first, findsOneWidget);
      expect(find.text('当前服务暂未提供音色克隆，仍可使用预设声音。'), findsOneWidget);
      expect(
        find.text(
          '声音样本会用于创建专属音色；照片和人物视频会安全上传并关联到该档案。'
          '仅上传本人或已获明确授权的素材。删除人物会同时删除这些素材与专属音色。',
        ),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    },
  );
}
