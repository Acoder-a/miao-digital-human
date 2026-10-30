import 'dart:typed_data';

import 'package:dio/dio.dart';

import 'backend_service.dart';

/// 复用已登录后端连接；地图 AK 永远不进入手机，下载图片也携带账户鉴权。
class TravelService {
  TravelService(this.backend);
  final BackendService backend;
  final cancelToken = CancelToken();
  static const root = '/api/v1/travel';

  Future<Map<String, dynamic>> get(String path) async =>
      Map<String, dynamic>.from(
        (await backend.client.get('$root$path', cancelToken: cancelToken)).data
            as Map,
      );

  Future<Map<String, dynamic>> post(
    String path, [
    Map<String, dynamic>? body,
  ]) async => Map<String, dynamic>.from(
    (await backend.client.post(
          '$root$path',
          data: body,
          cancelToken: cancelToken,
          options: Options(receiveTimeout: const Duration(seconds: 120)),
        )).data
        as Map,
  );

  Future<void> delete(String id) async {
    await backend.client.delete('$root/plans/$id', cancelToken: cancelToken);
  }

  Future<Uint8List> image(String id, int day) async {
    final response = await backend.client.get<List<int>>(
      '$root/plans/$id/maps/$day.png',
      cancelToken: cancelToken,
      options: Options(
        responseType: ResponseType.bytes,
        receiveTimeout: const Duration(minutes: 4),
      ),
    );
    return Uint8List.fromList(response.data!);
  }

  void close() => cancelToken.cancel('页面已关闭');
}

String travelError(Object error) {
  if (error is DioException) {
    if (error.response?.statusCode == 404) {
      return '旅行服务正在更新，暂时无法读取行程。请稍后刷新。';
    }
    final data = error.response?.data;
    if (data is Map) {
      final item = data['error'];
      if (item is Map && item['message'] is String) {
        return item['message'] as String;
      }
      if (data['detail'] is String) return data['detail'] as String;
    }
    if (error.response?.statusCode == 401) return '登录已失效，请重新登录';
    return '旅行服务暂时无法连接，请检查网络与后端后重试';
  }
  return error.toString().replaceFirst('Exception: ', '');
}
