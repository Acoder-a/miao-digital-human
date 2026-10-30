import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:http/http.dart' as http;
import 'package:multicast_dns/multicast_dns.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import 'backend_discovery.dart';

/// 个人 APK 构建时写入的本机服务默认值。令牌只用于局域网推理服务。
const kDefaultLocalAvatarUrl = String.fromEnvironment(
  'MIAOBAN_LOCAL_AVATAR_URL',
);
const kDefaultLocalAvatarToken = String.fromEnvironment(
  'MIAOBAN_LOCAL_AVATAR_TOKEN',
);
const kDefaultLocalAvatarEngine = String.fromEnvironment(
  'MIAOBAN_DEFAULT_AVATAR_ENGINE',
  defaultValue: 'musetalk',
);
/// 公网发布包由主后端经受控隧道调用 GPU，不再让手机直连电脑端口。
const kPreferHostedAvatar = bool.fromEnvironment(
  'MIAOBAN_PREFER_HOSTED_AVATAR',
  defaultValue: false,
);
const kMiaobanAvatarServiceType = '_miaoban-avatar._tcp.local.';

/// 将授权视频和喵伴本轮语音发送到用户自己的电脑，返回逐帧口型画面。
class LocalAvatarRuntime {
  final String endpoint;
  final String token;
  final String engine;
  final http.Client _client = http.Client();

  LocalAvatarRuntime({required this.endpoint, required this.token,
                      this.engine = 'musetalk'});

  /// 同一局域网内自动找到电脑服务；发现失败时调用方使用构建时的地址。
  static Future<String?> discoverEndpoint({
    Duration timeout = const Duration(seconds: 3),
  }) async {
    final client = MDnsClient();
    try {
      await client.start();
      await for (final ptr in client.lookup<PtrResourceRecord>(
        ResourceRecordQuery.serverPointer(kMiaobanAvatarServiceType),
        timeout: timeout,
      )) {
        await for (final srv in client.lookup<SrvResourceRecord>(
          ResourceRecordQuery.service(ptr.domainName),
          timeout: const Duration(seconds: 2),
        )) {
          await for (final ip in client.lookup<IPAddressResourceRecord>(
            ResourceRecordQuery.addressIPv4(srv.target),
            timeout: const Duration(seconds: 2),
          )) {
            final url = 'http://${ip.address.address}:${srv.port}';
            if (isPrivateBackendUrl(url)) return url;
          }
        }
      }
    } catch (_) {
      // 手机或路由器禁用组播时，继续使用个人 APK 内的局域网地址。
    } finally {
      client.stop();
    }
    return null;
  }

  static Future<File?> savedVideo(String profileId) async {
    final root = await getApplicationDocumentsDirectory();
    final directory = Directory(p.join(root.path, 'digital_human_videos'));
    if (!await directory.exists()) return null;
    for (final extension in const ['.mp4', '.mov']) {
      final file = File(p.join(directory.path, '$profileId$extension'));
      if (await file.exists() && await file.length() > 1024) return file;
    }
    return null;
  }

  Uri _uri(String suffix) =>
      Uri.parse('${endpoint.replaceAll(RegExp(r'/+$'), '')}$suffix');

  Map<String, String> get _headers => {
    'Authorization': 'Bearer $token',
    if (engine == 'flashhead') 'X-Miaoban-Avatar-Engine': 'flashhead',
  };

  /// 人物已经在这台电脑预处理过时直接使用，避免每次拨号重传几十 MB 视频。
  Future<bool> isPrepared(String profileId) async {
    final response = await _client
        .get(
          _uri('/v1/avatars/${Uri.encodeComponent(profileId)}/status'),
          headers: _headers,
        )
        .timeout(const Duration(seconds: 10));
    if (response.statusCode == 404) return false;
    if (response.statusCode != 200) {
      throw StateError(_errorText(response.statusCode, response.body));
    }
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    return data['state'] == 'ready';
  }

  Future<void> prepare(String profileId, File video) async {
    final request = http.MultipartRequest(
      'POST',
      _uri('/v1/avatars/${Uri.encodeComponent(profileId)}/prepare'),
    )..headers.addAll(_headers);
    request.files.add(await http.MultipartFile.fromPath('video', video.path));
    final response = await _client
        .send(request)
        .timeout(const Duration(minutes: 16));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final body = await response.stream.bytesToString();
      throw StateError(_errorText(response.statusCode, body));
    }
  }

  /// 待机循环沿用人物原视频的头部、眼神与身体动作。
  Stream<Uint8List> idleFrames(String profileId) async* {
    final request = http.Request(
      'GET',
      _uri('/v1/avatars/${Uri.encodeComponent(profileId)}/idle'),
    )..headers.addAll(_headers);
    final response = await _client
        .send(request)
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) {
      final body = await response.stream.bytesToString();
      throw StateError(_errorText(response.statusCode, body));
    }
    await for (final line
        in response.stream
            .transform(utf8.decoder)
            .transform(const LineSplitter())) {
      if (line.isEmpty) continue;
      final item = jsonDecode(line) as Map<String, dynamic>;
      final bytes = base64Decode(item['jpeg'] as String);
      if (bytes.length < 4 || bytes[0] != 0xff || bytes[1] != 0xd8) {
        throw const FormatException('电脑端返回了无效的待机帧');
      }
      yield bytes;
    }
  }

  /// 逐行读取 GPU 服务输出的 JPEG 帧，调用方可以边播音频边显示。
  Stream<Uint8List> animate(String profileId, Uint8List wav) async* {
    final request = http.MultipartRequest(
      'POST',
      _uri('/v1/avatars/${Uri.encodeComponent(profileId)}/animate'),
    )..headers.addAll(_headers);
    request.files.add(
      http.MultipartFile.fromBytes('audio', wav, filename: 'reply.wav'),
    );

    final response = await _client
        .send(request)
        .timeout(const Duration(minutes: 3));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final body = await response.stream.bytesToString();
      throw StateError(_errorText(response.statusCode, body));
    }
    await for (final line
        in response.stream
            .transform(utf8.decoder)
            .transform(const LineSplitter())) {
      if (line.isEmpty) continue;
      final item = jsonDecode(line) as Map<String, dynamic>;
      if (item['error'] != null) throw StateError('${item['error']}');
      final bytes = base64Decode(item['jpeg'] as String);
      if (bytes.length < 4 || bytes[0] != 0xff || bytes[1] != 0xd8) {
        throw const FormatException('电脑端返回了无效的视频帧');
      }
      yield bytes;
    }
  }

  Future<void> check({Duration timeout = const Duration(seconds: 10)}) async {
    final response = await _client
        .get(_uri('/healthz'), headers: _headers)
        .timeout(timeout);
    if (response.statusCode == 401) {
      throw StateError('电脑端数字人访问令牌不正确');
    }
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('电脑端数字人服务连接失败（HTTP ${response.statusCode}）');
    }
    final value = jsonDecode(response.body) as Map<String, dynamic>;
    if (value['ready'] != true) {
      final engine = value['engine'] == 'flashhead-lite'
          ? 'FlashHead Lite'
          : '原数字人';
      throw StateError('电脑服务已连接，但 $engine 的 CUDA 或模型权重尚未就绪');
    }
  }

  String _errorText(int status, String body) => switch (status) {
    401 => '电脑端数字人访问令牌不正确',
    400 => '人物视频或声音格式不符合要求：${body.trim()}',
    404 => '电脑端没有找到数字人处理接口或人物素材。请重启电脑端数字人服务；若视频未保存在本机，请重新上传。',
    413 => '人物视频超过 80 MB',
    503 => '电脑端数字人未就绪：请检查 CUDA 和所选引擎的模型权重',
    _ => '电脑端数字人处理失败（HTTP $status）',
  };

  void close() => _client.close();
}
