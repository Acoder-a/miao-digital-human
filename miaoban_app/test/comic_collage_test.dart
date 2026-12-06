import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:image/image.dart' as img;
import 'package:miaoban_app/services/media/media_service.dart';

void main() {
  test('local collage fills one page for 2 and 5 selected photos', () async {
    final folder = await Directory.systemTemp.createTemp('miaoban-comic-');
    try {
      final paths = <String>[];
      for (var index = 0; index < 5; index++) {
        final file = File('${folder.path}/$index.png');
        final source = img.Image(width: 64, height: 64);
        img.fill(source, color: img.ColorRgb8(20 + index * 30, 70, 170));
        await file.writeAsBytes(img.encodePng(source));
        paths.add(file.path);
      }
      for (final count in [2, 5]) {
        final composed = img.decodeJpg(
          buildCollage(paths.take(count).toList()),
        );
        expect(composed, isNotNull);
        expect(composed!.width, 1200);
        expect(composed.height, 1200);
        // 图片以 contain 显示，不拉伸或裁剪；采样末格中心，避开可能留白的边缘。
        final lastCell = count == 2
            ? composed.getPixel(900, 600)
            : composed.getPixel(900, 900);
        expect(lastCell.b, greaterThan(130));
        expect(lastCell.r, lessThan(200));
      }
    } finally {
      await folder.delete(recursive: true);
    }
  });
}
