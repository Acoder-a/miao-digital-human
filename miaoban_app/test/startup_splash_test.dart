import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:miaoban_app/features/auth/startup_splash_page.dart';

void main() {
  testWidgets('emotion coordinate splash fits a narrow phone', (tester) async {
    tester.view.physicalSize = const Size(320, 740);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(const MaterialApp(home: StartupSplashPage()));
    await tester.pump(const Duration(milliseconds: 120));

    expect(find.text('喵伴 · 随行'), findsOneWidget);
    expect(find.text('在情绪坐标里，找到此刻的自己'), findsOneWidget);
    expect(find.text('情绪陪伴'), findsOneWidget);
    expect(find.text('生活记录'), findsOneWidget);
    expect(find.text('随行助理'), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsOneWidget);
    expect(find.byType(ClipOval), findsNWidgets(11));
    expect(tester.takeException(), isNull);
  });
}
