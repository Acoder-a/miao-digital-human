import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:image/image.dart' as img;
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../../core/models.dart';
import '../local/database_service.dart';

class MediaService {
  final DatabaseService db;
  MediaService(this.db);
  late Directory root;
  Future<void> init() async {
    root = Directory(
      p.join((await getApplicationDocumentsDirectory()).path, 'media'),
    );
    await root.create(recursive: true);
  }

  String newPath(String extension) =>
      p.join(root.path, '${DateTime.now().microsecondsSinceEpoch}.$extension');
  Future<MediaEntry> importFile(
    String source,
    MediaKind kind, {
    String? title,
    String? category,
    int durationMs = 0,
  }) async {
    final input = File(source);
    if (!await input.exists() || await input.length() == 0) {
      throw StateError('文件不存在或为空');
    }
    final ext = p.extension(source).replaceFirst('.', '');
    final destination = newPath(ext.isEmpty ? 'bin' : ext);
    final saved = await input.copy(destination);
    try {
      Map<String, dynamic> metadata = {};
      if (kind == MediaKind.video || kind == MediaKind.audio) {
        metadata = Map<String, dynamic>.from(
          await const MethodChannel('cn.miaoban/device')
                  .invokeMethod<Map>('metadata', {'path': destination}) ??
              {},
        );
      } else {
        metadata = await compute(_imageMetadata, destination);
      }
      final entry = MediaEntry(
        title:
            title ??
            '${kind == MediaKind.video ? '视频' : '照片'} ${timeLabel(DateTime.now())}',
        path: destination,
        kind: kind,
        createdAt: DateTime.now(),
        bytes: await saved.length(),
        durationMs: (metadata['duration_ms'] as num?)?.toInt() ?? durationMs,
        width: (metadata['width'] as num?)?.toInt(),
        height: (metadata['height'] as num?)?.toInt(),
        fps: (metadata['fps'] as num?)?.toDouble(),
        category: category,
      );
      final id = await db.addMedia(entry);
      return MediaEntry.fromMap({...entry.toMap(), 'id': id});
    } catch (_) {
      await saved.delete();
      rethrow;
    }
  }

  Future<void> delete(MediaEntry entry) async {
    if (!p.isWithin(root.path, entry.path)) {
      throw StateError('拒绝删除应用目录以外的文件');
    }
    final file = File(entry.path);
    final tomb = File('${entry.path}.deleting');
    if (await file.exists()) {
      await file.rename(tomb.path);
    }
    try {
      await db.deleteMedia(entry.id!);
    } catch (_) {
      if (await tomb.exists()) {
        await tomb.rename(file.path);
      }
      rethrow;
    }
    if (await tomb.exists()) {
      await tomb.delete();
    }
  }

  Future<int> usedBytes() async {
    var total = 0;
    await for (final f in root.list(recursive: true)) {
      if (f is File) {
        total += await f.length();
      }
    }
    return total;
  }

  Future<MediaEntry> collage(List<String> paths) async {
    if (paths.isEmpty || paths.length > 9) {
      throw ArgumentError('请选择 1～9 张照片');
    }
    final bytes = await compute(buildCollage, paths);
    final temp = File(
      p.join(
        (await getTemporaryDirectory()).path,
        'collage_${DateTime.now().microsecondsSinceEpoch}.jpg',
      ),
    );
    await temp.writeAsBytes(bytes, flush: true);
    try {
      return await importFile(
        temp.path,
        MediaKind.collage,
        title: '生活拼贴 ${timeLabel(DateTime.now())}',
      );
    } finally {
      if (await temp.exists()) {
        await temp.delete();
      }
    }
  }
}

Map<String, dynamic> _imageMetadata(String path) {
  final decoded = img.decodeImage(File(path).readAsBytesSync());
  if (decoded == null) {
    throw const FormatException('不支持的图片格式，请选择 PNG、JPEG、GIF 或 WebP');
  }
  final oriented = img.bakeOrientation(decoded);
  return {'width': oriented.width, 'height': oriented.height};
}

Uint8List buildCollage(List<String> paths) {
  if (paths.isEmpty || paths.length > 9) throw ArgumentError('请选择 1～9 张照片');
  const side = 1200, gap = 12;
  final canvas = img.Image(width: side, height: side);
  img.fill(canvas, color: img.ColorRgb8(240, 246, 250));
  final rows = (paths.length / 3).ceil();
  final base = paths.length ~/ rows;
  final extra = paths.length % rows;
  final rowHeight = (side - gap * (rows + 1)) ~/ rows;
  var index = 0;
  for (var row = 0; row < rows; row++) {
    final columns = base + (row < extra ? 1 : 0);
    final cellWidth = (side - gap * (columns + 1)) ~/ columns;
    for (var column = 0; column < columns; column++) {
      final source = img.decodeImage(File(paths[index]).readAsBytesSync());
      if (source == null) throw FormatException('第 ${index + 1} 张图片无法解码');
      final oriented = img.bakeOrientation(source);
      final scale = math.min(
        cellWidth / oriented.width,
        rowHeight / oriented.height,
      );
      final resized = img.copyResize(
        oriented,
        width: math.max(1, (oriented.width * scale).floor()),
        height: math.max(1, (oriented.height * scale).floor()),
      );
      img.compositeImage(
        canvas,
        resized,
        dstX:
            gap + column * (cellWidth + gap) + (cellWidth - resized.width) ~/ 2,
        dstY: gap + row * (rowHeight + gap) + (rowHeight - resized.height) ~/ 2,
      );
      index++;
    }
  }
  return Uint8List.fromList(img.encodeJpg(canvas, quality: 92));
}
