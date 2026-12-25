import 'dart:async';
import 'dart:io';

import 'package:flutter/services.dart';

/// 只向内嵌 WebView 提供打包的机器人资源；固定回环地址支持离线模型和皮肤存储。
class VerdureAssetServer {
  static Future<HttpServer>? _starting;

  static Future<Uri> page(String file) async {
    if (file != 'index.html' &&
        file != 'call.html' &&
        file != 'whale_pet/whale.html') {
      throw ArgumentError.value(file, 'file');
    }
    final server = await (_starting ??= _start());
    return Uri.parse('http://127.0.0.1:${server.port}/$file');
  }

  static Future<HttpServer> _start() async {
    try {
      // 固定来源让形象实验室和通话页读取同一套已保存皮肤。
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 18764);
      server.listen((request) => unawaited(_serve(request)));
      return server;
    } catch (_) {
      _starting = null;
      rethrow;
    }
  }

  static Future<void> _serve(HttpRequest request) async {
    try {
      final path = request.uri.path;
      if (request.method != 'GET' ||
          path.contains('..') ||
          path.contains('\\') ||
          path == '/') {
        request.response.statusCode = HttpStatus.notFound;
        return;
      }
      final assetKey = path.startsWith('/whale_pet/')
          ? 'assets$path'
          : 'assets/verdure_studio$path';
      final bytes = await rootBundle.load(assetKey);
      request.response.headers.contentType = switch (path.split('.').last) {
        'html' => ContentType.html,
        'js' => ContentType('application', 'javascript', charset: 'utf-8'),
        'css' => ContentType('text', 'css', charset: 'utf-8'),
        'webp' => ContentType('image', 'webp'),
        'png' => ContentType('image', 'png'),
        'webm' => ContentType('video', 'webm'),
        'json' => ContentType.json,
        _ => ContentType.binary,
      };
      request.response.headers.set('X-Content-Type-Options', 'nosniff');
      request.response.add(
        bytes.buffer.asUint8List(bytes.offsetInBytes, bytes.lengthInBytes),
      );
    } catch (_) {
      request.response.statusCode = HttpStatus.notFound;
    } finally {
      await request.response.close();
    }
  }
}
