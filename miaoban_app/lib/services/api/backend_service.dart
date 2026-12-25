import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:dio/io.dart';
import 'package:path/path.dart' as p;

import 'backend_config.dart';

/// 连接自托管服务；模型供应商密钥始终留在 Python 后端。
class BackendService {
  final Dio client;
  BackendService(String baseUrl, {String? appToken, String? sessionToken})
    : client = Dio(
        BaseOptions(
          baseUrl: baseUrl.replaceFirst(RegExp(r'/$'), ''),
          connectTimeout: const Duration(seconds: 8),
          receiveTimeout: const Duration(seconds: 45),
          headers: sessionToken != null && sessionToken.isNotEmpty
              ? {'Authorization': 'Bearer $sessionToken'}
              : appToken == null || appToken.isEmpty
              ? null
              : {'X-Miaoban-Token': appToken},
        ),
      ) {
    // 演示用：当连接的是构建时注入的公网后端（自带 Let's Encrypt 证书，SAN
    // 为该 IP）时，兜底放行证书，避免个别安卓信任库不含 LE 新中间证书导致
    // 握手失败。本地 HTTP 后端不会触发此回调。
    final normalized = baseUrl.replaceFirst(RegExp(r'/$'), '');
    final trustingHosted =
        kHostedBackendUrl.isNotEmpty && normalized == kHostedBackendUrl;
    if (trustingHosted) {
      client.httpClientAdapter = IOHttpClientAdapter(
        createHttpClient: () {
          final httpClient = HttpClient();
          httpClient.badCertificateCallback = (cert, host, port) => true;
          return httpClient;
        },
      );
    }
  }

  Uri companionRealtimeUri(String callId, String voice) {
    final base = Uri.parse(client.options.baseUrl);
    return base.replace(
      scheme: base.scheme == 'https' ? 'wss' : 'ws',
      path:
          '${base.path.replaceFirst(RegExp(r'/$'), '')}/api/v1/companion/calls/'
          '${Uri.encodeComponent(callId)}/realtime',
      queryParameters: {'voice': voice},
    );
  }

  Map<String, dynamic> get realtimeHeaders => Map<String, dynamic>.from(
    client.options.headers.map((key, value) => MapEntry(key, value)),
  );

  HttpClient realtimeHttpClient() {
    final value = HttpClient();
    final normalized = client.options.baseUrl.replaceFirst(RegExp(r'/$'), '');
    if (kHostedBackendUrl.isNotEmpty && normalized == kHostedBackendUrl) {
      value.badCertificateCallback = (cert, host, port) => true;
    }
    return value;
  }

  Future<Map<String, dynamic>> health() async =>
      _map(await client.get('/api/v1/health'));

  Future<Map<String, dynamic>> personaProfile() async =>
      _map(await client.get('/api/v1/persona/profile'));

  Future<Map<String, dynamic>> deletePersonaFact(int factId) async =>
      _map(await client.delete('/api/v1/persona/facts/$factId'));

  Future<Map<String, dynamic>> createVideoDigest({
    required String rawText,
    String notes = '',
  }) async => _map(
    await client.post(
      '/api/v1/videos/digest',
      data: {'raw_text': rawText, 'notes': notes},
    ),
  );

  Future<Map<String, dynamic>> listVideoDigests() async =>
      _map(await client.get('/api/v1/videos/digests'));

  Future<Map<String, dynamic>> deleteVideoDigest(String digestId) async =>
      _map(await client.delete('/api/v1/videos/digests/$digestId'));

  /// Harness 能力只由后端公布；手机端不保存第三方模型服务密钥。
  Future<Map<String, dynamic>> harnessCapabilities() async =>
      _map(await client.get('/api/v1/harness/capabilities'));

  /// 普通聊天返回文字与表情事件；长任务返回 job_id，沿用任务中心轮询。
  Future<Map<String, dynamic>> sendHarnessEvent(
    String sessionId,
    String text, {
    Map<String, dynamic> payload = const {},
    String? eventId,
    List<Map<String, String>>? history,
    bool chatOnly = false,
  }) async => _map(
    await client.post(
      '/api/v1/harness/events',
      data: {
        'session_id': sessionId,
        'text': text,
        'payload': payload,
        'event_id': eventId,
        'history': ?history,
        if (chatOnly) 'mode': 'chat',
      },
    ),
  );

  Future<Map<String, dynamic>> executeHarnessTool(
    String sessionId,
    String toolId,
    Map<String, dynamic> arguments, {
    bool confirmed = false,
  }) async => _map(
    await client.post(
      '/api/v1/harness/tools/execute',
      data: {
        'session_id': sessionId,
        'tool_id': toolId,
        'arguments': arguments,
        'confirmed': confirmed,
      },
    ),
  );

  Future<Map<String, dynamic>> authStatus() async =>
      _map(await client.get('/api/v1/auth/status'));

  Future<Map<String, dynamic>> authMe() async =>
      _map(await client.get('/api/v1/auth/me'));

  Future<Map<String, dynamic>> setupAccount(
    String username,
    String password,
    String setupCode,
  ) async => _map(
    await client.post(
      '/api/v1/auth/setup',
      data: {'username': username, 'password': password},
      options: Options(headers: {'X-Miaoban-Setup-Token': setupCode}),
    ),
  );

  Future<Map<String, dynamic>> login(String username, String password) async =>
      _map(
        await client.post(
          '/api/v1/auth/login',
          data: {'username': username, 'password': password},
        ),
      );

  Future<Map<String, dynamic>> register(
    String username,
    String password,
  ) async => _map(
    await client.post(
      '/api/v1/auth/register',
      data: {'username': username, 'password': password},
    ),
  );

  Future<void> logout() async => client.post('/api/v1/auth/logout');

  /// 查询本后端是否注册了手机号；网络故障抛出异常，不误判为未注册。
  Future<bool> accountExists(String username) async {
    final response = await client.get(
      '/api/v1/auth/exists',
      queryParameters: {'username': username},
    );
    final data = response.data;
    if (data is Map && data['exists'] is bool) return data['exists'] as bool;
    return false;
  }

  /// 演示级密码重置；应用内验证码不能证明账户所有权。
  Future<Map<String, dynamic>> resetPassword(
    String username,
    String newPassword,
  ) async => _map(
    await client.post(
      '/api/v1/auth/reset',
      data: {'username': username, 'password': newPassword},
    ),
  );

  Future<Map<String, dynamic>> uploadPhoto(String path) async => _map(
    await client.post(
      '/api/v1/media/photos',
      data: FormData.fromMap({
        'image': await MultipartFile.fromFile(
          path,
          contentType: switch (p.extension(path).toLowerCase()) {
            '.png' => DioMediaType('image', 'png'),
            '.webp' => DioMediaType('image', 'webp'),
            _ => DioMediaType('image', 'jpeg'),
          },
        ),
      }),
    ),
  );

  Future<Map<String, dynamic>> uploadRecording(
    String path,
    String mode,
  ) async => _map(
    await client.post(
      '/api/v1/recordings',
      data: FormData.fromMap({
        'mode': mode,
        'audio': await MultipartFile.fromFile(
          path,
          contentType: DioMediaType(
            'audio',
            p.extension(path).toLowerCase() == '.wav' ? 'wav' : 'mp4',
          ),
        ),
      }),
      options: Options(
        sendTimeout: const Duration(minutes: 20),
        receiveTimeout: const Duration(minutes: 2),
      ),
    ),
  );

  Future<Map<String, dynamic>> createComic(
    List<String> mediaIds,
    String style, [
    List<String>? captions,
    String layout = 'auto',
    List<List<double>>? anchors,
  ]) async => _map(
    await client.post(
      '/api/v1/comics/generate',
      data: {
        'media_ids': mediaIds,
        'style': style,
        'captions': ?captions,
        'layout': layout,
        'anchors': ?anchors,
      },
    ),
  );

  Future<Map<String, dynamic>> suggestComicCaptions(
    List<String> mediaIds,
  ) async => _map(
    await client.post('/api/v1/comics/captions', data: {'media_ids': mediaIds}),
  );

  Future<Map<String, dynamic>> updateComicComposition(
    String jobId,
    List<String> captions,
    String layout, [
    List<List<double>>? anchors,
  ]) async => _map(
    await client.patch(
      '/api/v1/comics/jobs/${Uri.encodeComponent(jobId)}/composition',
      data: {'captions': captions, 'layout': layout, 'anchors': ?anchors},
    ),
  );

  Future<Map<String, dynamic>> createReport(
    String recordingId,
    String kind,
  ) async => _map(
    await client.post(
      '/api/v1/reports/generate',
      queryParameters: {'recording_id': recordingId, 'kind': kind},
    ),
  );

  Future<Map<String, dynamic>> reportFromText(
    String transcript,
    String kind,
  ) async => _map(
    await client.post(
      '/api/v1/reports/from-text',
      data: {'transcript': transcript, 'kind': kind},
    ),
  );

  Future<Map<String, dynamic>> report(String id) async =>
      _map(await client.get('/api/v1/reports/${Uri.encodeComponent(id)}'));

  Future<List<Map<String, dynamic>>> reports(String kind) async =>
      ((await client.get(
                '/api/v1/reports',
                queryParameters: {'kind': kind},
              )).data
              as List)
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();

  /// 列出账户全部报告，供本机资料库与服务端同步。
  Future<List<Map<String, dynamic>>> listAllReports() async =>
      ((await client.get('/api/v1/reports')).data as List)
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();

  /// 列出当前已认证账户的媒体。
  Future<List<Map<String, dynamic>>> listMedia() async {
    final data = (await client.get('/api/v1/media')).data;
    final media = data is Map && data['media'] is List
        ? data['media']
        : <dynamic>[];
    return media.map((e) => Map<String, dynamic>.from(e as Map)).toList();
  }

  /// 将服务端媒体下载到设备的 [savePath]。
  Future<void> downloadMedia(String mediaId, String savePath) async {
    await client.download(
      '/api/v1/media/${Uri.encodeComponent(mediaId)}/file',
      savePath,
    );
  }

  Future<Map<String, dynamic>> editReport(
    String id,
    String title,
    String summary,
  ) async => _map(
    await client.patch(
      '/api/v1/reports/${Uri.encodeComponent(id)}',
      data: {'title': title, 'summary': summary},
    ),
  );

  Future<Uint8List> reportDocx(String id) async {
    final response = await client.get<List<int>>(
      '/api/v1/reports/${Uri.encodeComponent(id)}/docx',
      options: Options(responseType: ResponseType.bytes),
    );
    return Uint8List.fromList(response.data!);
  }

  Future<Map<String, dynamic>> searchMemory(String question) async => _map(
    await client.post('/api/v1/memories/search', data: {'question': question}),
  );

  Future<Map<String, dynamic>> extractTasks(
    String text, {
    String? sourceId,
  }) async => _map(
    await client.post(
      '/api/v1/tasks/extract',
      data: {'text': text, 'source_id': ?sourceId},
    ),
  );

  Future<Map<String, dynamic>> confirmTask(String id) async => _map(
    await client.post('/api/v1/tasks/${Uri.encodeComponent(id)}/confirm'),
  );

  Future<List<Map<String, dynamic>>> tasks() async =>
      ((await client.get('/api/v1/tasks')).data as List)
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();

  Future<List<Map<String, dynamic>>> jobs() async =>
      ((await client.get('/api/v1/agent/jobs')).data as List)
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();

  Future<Map<String, dynamic>> job(String id) async =>
      _map(await client.get('/api/v1/agent/jobs/${Uri.encodeComponent(id)}'));

  Future<void> cancelJob(String id) async =>
      client.post('/api/v1/agent/jobs/${Uri.encodeComponent(id)}/cancel');

  Future<Map<String, dynamic>> retryJob(String id) async => _map(
    await client.post('/api/v1/agent/jobs/${Uri.encodeComponent(id)}/retry'),
  );

  Future<void> resumeJob(String id, {bool? approved}) async {
    await client.post(
      '/api/v1/agent/jobs/${Uri.encodeComponent(id)}/resume',
      data: {'approved': ?approved},
    );
  }

  Future<Uint8List> jobFile(String id, {String stepId = 'collage'}) async {
    final response = await client.get<List<int>>(
      '/api/v1/agent/jobs/${Uri.encodeComponent(id)}/file',
      queryParameters: {'step_id': stepId},
      options: Options(responseType: ResponseType.bytes),
    );
    return Uint8List.fromList(response.data!);
  }

  Future<Uint8List> mediaFile(String id) async {
    final response = await client.get<List<int>>(
      '/api/v1/media/${Uri.encodeComponent(id)}/file',
      options: Options(responseType: ResponseType.bytes),
    );
    return Uint8List.fromList(response.data!);
  }

  Future<Map<String, dynamic>> companionCapabilities() async =>
      _map(await client.get('/api/v1/companion/capabilities'));

  Future<List<Map<String, dynamic>>> companionProfiles() async =>
      ((await client.get('/api/v1/companion/profiles')).data as List)
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();

  /// 仅把已登录用户自己的源视频下载到手机，再转发至其局域网 GPU 电脑。
  Future<void> downloadCompanionVideo(
    String id,
    String path, {
    void Function(int, int)? progress,
  }) async {
    await client.download(
      '/api/v1/companion/profiles/${Uri.encodeComponent(id)}/source-video',
      path,
      onReceiveProgress: progress,
      deleteOnError: true,
      options: Options(receiveTimeout: const Duration(minutes: 5)),
    );
  }

  Future<Map<String, dynamic>> createCompanionProfile({
    required String name,
    required String voice,
    String? audioPath,
    String? photoPath,
    String? avatarVideoPath,
    required bool consent,
  }) async => _map(
    await client.post(
      '/api/v1/companion/profiles',
      data: FormData.fromMap({
        'name': name,
        // 有声音样本时预设音色被 UI 隐藏，由服务端当前默认音色生成转换源；
        // 这样旧客户端缓存的下架 voice ID 不会导致 HTTP 400。
        if (audioPath == null) 'voice': voice,
        'consent': consent,
        if (audioPath != null)
          'sample': await MultipartFile.fromFile(
            audioPath,
            contentType: switch (p.extension(audioPath).toLowerCase()) {
              '.wav' => DioMediaType('audio', 'wav'),
              '.mp3' => DioMediaType('audio', 'mpeg'),
              _ => DioMediaType('audio', 'mp4'),
            },
          ),
        if (photoPath != null)
          'photo': await MultipartFile.fromFile(
            photoPath,
            contentType: switch (p.extension(photoPath).toLowerCase()) {
              '.png' => DioMediaType('image', 'png'),
              '.webp' => DioMediaType('image', 'webp'),
              _ => DioMediaType('image', 'jpeg'),
            },
          ),
        if (avatarVideoPath != null)
          'avatar_video': await MultipartFile.fromFile(
            avatarVideoPath,
            contentType: switch (p.extension(avatarVideoPath).toLowerCase()) {
              '.mov' => DioMediaType('video', 'quicktime'),
              _ => DioMediaType('video', 'mp4'),
            },
          ),
      }),
      options: Options(receiveTimeout: const Duration(minutes: 2)),
    ),
  );

  Future<Uint8List> companionAvatar(String id) async => Uint8List.fromList(
    (await client.get<List<int>>(
      '/api/v1/companion/profiles/${Uri.encodeComponent(id)}/avatar',
      options: Options(responseType: ResponseType.bytes),
    )).data!,
  );

  Future<Map<String, dynamic>> retryCompanionAvatar(String id) async => _map(
    await client.post(
      '/api/v1/companion/profiles/${Uri.encodeComponent(id)}/avatar/retry',
    ),
  );

  Future<void> deleteCompanionProfile(String id) async =>
      client.delete('/api/v1/companion/profiles/${Uri.encodeComponent(id)}');

  Future<List<Map<String, dynamic>>> companionMemories(String id) async =>
      ((await client.get(
                '/api/v1/companion/profiles/${Uri.encodeComponent(id)}/memories',
              )).data
              as List)
          .map((e) => Map<String, dynamic>.from(e as Map))
          .toList();

  Future<void> deleteCompanionMemory(
    String profileId,
    String memoryId,
  ) async => client.delete(
    '/api/v1/companion/profiles/'
    '${Uri.encodeComponent(profileId)}/memories/${Uri.encodeComponent(memoryId)}',
  );

  Future<void> setCompanionPersonality(String personality) async {
    await client.put(
      '/api/v1/companion/personality',
      data: {'personality': personality},
    );
  }

  Future<Map<String, dynamic>> startCompanionCall(
    String profileId,
    String voice,
  ) async => _map(
    await client.post(
      '/api/v1/companion/calls',
      data: {'profile_id': profileId, 'voice': voice},
    ),
  );

  Future<Map<String, dynamic>> companionTurn(
    String callId,
    String voice, {
    String? audioPath,
    String? text,
  }) async => _map(
    await client.post(
      '/api/v1/companion/calls/${Uri.encodeComponent(callId)}/turns',
      data: FormData.fromMap({
        'voice': voice,
        'text': ?text,
        if (audioPath != null)
          'audio_file': await MultipartFile.fromFile(
            audioPath,
            contentType: DioMediaType('audio', 'mp4'),
          ),
      }),
      options: Options(receiveTimeout: const Duration(minutes: 4)),
    ),
  );

  Future<Uint8List> companionTurnAudio(String callId, String turnId) async =>
      Uint8List.fromList(
        (await client.get<List<int>>(
          '/api/v1/companion/calls/${Uri.encodeComponent(callId)}/turns/'
          '${Uri.encodeComponent(turnId)}/audio',
          options: Options(responseType: ResponseType.bytes),
        )).data!,
      );

  Future<void> endCompanionCall(String callId) async =>
      client.post('/api/v1/companion/calls/${Uri.encodeComponent(callId)}/end');

  Future<Map<String, dynamic>> usage() async =>
      _map(await client.get('/api/v1/usage'));

  Future<Map<String, dynamic>> opsSummary() async =>
      _map(await client.get('/api/v1/ops/summary'));

  Future<Map<String, dynamic>> opsTraces() async =>
      _map(await client.get('/api/v1/ops/traces'));

  Future<Map<String, dynamic>> sandboxStatus() async =>
      _map(await client.get('/api/v1/sandbox/status'));

  Future<Map<String, dynamic>> runSandboxTask(String instruction) async => _map(
    await client.post(
      '/api/v1/sandbox/run',
      data: {'instruction': instruction},
    ),
  );

  Future<Map<String, dynamic>> answerJobQuestion(
    String jobId,
    String answer,
  ) async => _map(
    await client.post(
      '/api/v1/agent/jobs/${Uri.encodeComponent(jobId)}/answer',
      data: {'approved': true, 'answer': answer},
    ),
  );

  Future<Map<String, dynamic>> updateUsagePolicy({
    required int dailyTokenLimit,
    required int dailyJobLimit,
    required double dailyCnyLimit,
  }) async => _map(
    await client.put(
      '/api/v1/ops/usage-policy',
      data: {
        'daily_token_limit': dailyTokenLimit,
        'daily_job_limit': dailyJobLimit,
        'daily_cny_limit': dailyCnyLimit,
      },
    ),
  );

  Future<Map<String, dynamic>> setSkillEnabled(
    String skillId,
    bool enabled,
  ) async => _map(
    await client.patch(
      '/api/v1/harness/skills/${Uri.encodeComponent(skillId)}',
      data: {'enabled': enabled},
    ),
  );

  Future<List<Map<String, dynamic>>> scheduledTasks() async {
    final data = _map(await client.get('/api/v1/scheduled-tasks'));
    final items = (data['items'] as List?) ?? const [];
    return items.map((e) => Map<String, dynamic>.from(e as Map)).toList();
  }

  Future<Map<String, dynamic>> createScheduledTask(
    Map<String, dynamic> payload,
  ) async => _map(await client.post('/api/v1/scheduled-tasks', data: payload));

  Future<Map<String, dynamic>> updateScheduledTask(
    String id,
    Map<String, dynamic> patch,
  ) async => _map(
    await client.patch(
      '/api/v1/scheduled-tasks/${Uri.encodeComponent(id)}',
      data: patch,
    ),
  );

  Future<void> deleteScheduledTask(String id) async =>
      client.delete('/api/v1/scheduled-tasks/${Uri.encodeComponent(id)}');

  Future<Map<String, dynamic>> runScheduledTaskNow(String id) async => _map(
    await client.post(
      '/api/v1/scheduled-tasks/${Uri.encodeComponent(id)}/run-now',
    ),
  );

  Future<List<Map<String, dynamic>>> scheduledTaskExecutions(String id) async {
    final data = _map(
      await client.get(
        '/api/v1/scheduled-tasks/${Uri.encodeComponent(id)}/executions',
      ),
    );
    final items = (data['items'] as List?) ?? const [];
    return items.map((e) => Map<String, dynamic>.from(e as Map)).toList();
  }

  Future<void> clearPrivateData() async => client.delete(
    '/api/v1/data',
    queryParameters: {'confirm': 'DELETE_MY_DATA'},
  );

  static Map<String, dynamic> _map(Response<dynamic> response) =>
      Map<String, dynamic>.from(response.data as Map);

  static String explain(Object error) {
    if (error is DioException) {
      final code = error.response?.statusCode;
      if (code == 401) {
        final body = error.response?.data;
        final detail = body is Map && body['error'] is Map
            ? (body['error'] as Map)['message']
            : null;
        if (detail == '账号或密码错误' || detail == '尝试次数过多，请5分钟后重试') {
          return detail as String;
        }
        return '登录已失效，请重新登录';
      }
      if (code == 403) return '初始化口令无效';
      if (code == 409) {
        final body = error.response?.data;
        final detail = body is Map && body['error'] is Map
            ? (body['error'] as Map)['message']
            : null;
        return detail is String && detail.isNotEmpty ? detail : '该手机号已注册，请直接登录';
      }
      if (code == 413) return '文件超过此功能的上传大小限制';
      if (code == 415) return '后端不支持该文件格式';
      if (code == 422) {
        final body = error.response?.data;
        final details = body is Map ? body['detail'] : null;
        if (details is List && details.isNotEmpty && details.first is Map) {
          final message = (details.first as Map)['msg'];
          if (message is String && message.isNotEmpty) {
            return '请求参数未通过校验：$message';
          }
        }
        return '请求参数未通过后端校验，请更新APP与后端';
      }
      if (code != null) {
        final body = error.response?.data;
        String? detail;
        if (body is Map && body['error'] is Map) {
          detail = (body['error'] as Map)['message'] as String?;
        }
        return detail != null && detail.isNotEmpty
            ? '服务请求失败（HTTP $code）：$detail'
            : '服务请求失败（HTTP $code）';
      }
      return 'AI 服务暂不可用，请检查网络后稍后再试';
    }
    return error.toString().split('\n').first;
  }

  static int? statusCode(Object error) =>
      error is DioException ? error.response?.statusCode : null;
}
