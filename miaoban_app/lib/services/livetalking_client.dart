import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

const kDefaultLiveTalkingEndpoint = String.fromEnvironment(
  'MIAOBAN_LIVETALKING_URL',
  defaultValue: '',
);
const _localTurnPassword = String.fromEnvironment('MIAOBAN_LOCAL_TURN_PASSWORD');

/// WebRTC media bridge to the local LiveTalking/Wav2Lip process.
class LiveTalkingClient {
  LiveTalkingClient(this.endpoint);

  final String endpoint;
  final _rendererChanges = StreamController<RTCVideoRenderer?>.broadcast();
  RTCPeerConnection? _peer;
  RTCVideoRenderer? renderer;
  String? sessionId;
  String avatarId = 'miaoban_primary';
  static final Set<String> _readyAvatars = <String>{};

  Stream<RTCVideoRenderer?> get onRenderer => _rendererChanges.stream;
  String get _base => endpoint.replaceAll(RegExp(r'/+$'), '');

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

  Future<void> checkReachable() async {
    try {
      final response = await http
          .get(Uri.parse('$_base/'))
          .timeout(const Duration(seconds: 4));
      if (response.statusCode < 200 || response.statusCode >= 400) {
        throw StateError('LiveTalking 服务不可用（HTTP ${response.statusCode}）');
      }
    } on SocketException catch (_) {
      throw StateError(
        '无法连接 LiveTalking（$_base）。请在电脑启动服务，并确认手机已建立 adb reverse tcp:8010 tcp:8010，或改用电脑的局域网地址。',
      );
    } on http.ClientException catch (_) {
      throw StateError(
        '无法连接 LiveTalking（$_base）。请在电脑启动服务，并确认手机已建立 adb reverse tcp:8010 tcp:8010，或改用电脑的局域网地址。',
      );
    } on TimeoutException catch (_) {
      throw StateError('连接 LiveTalking 超时（$_base）。请检查电脑服务和手机网络。');
    }
  }

  Future<bool> isAvatarReady(String profileId) async {
    if (_readyAvatars.contains(profileId)) return true;
    final id = _avatarId(profileId);
    // The local runtime retains prepared avatars across service restarts,
    // while the upstream task list is kept only in memory.
    final cached = await http
        .get(Uri.parse('$_base/v1/avatars/${Uri.encodeComponent(id)}/status'))
        .timeout(const Duration(seconds: 8));
    if (cached.statusCode == 200) {
      final status = jsonDecode(cached.body) as Map<String, dynamic>;
      if (status['state'] == 'ready') {
        _readyAvatars.add(profileId);
        avatarId = id;
        return true;
      }
    }
    // The official API exposes task history, but no dedicated avatar status
    // endpoint. Reuse a completed Wav2Lip task for this avatar when available.
    final response = await http
        .get(Uri.parse('$_base/api/avatar/tasks'))
        .timeout(const Duration(seconds: 8));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('LiveTalking 人物任务列表查询失败（HTTP ${response.statusCode}）');
    }
    final envelope = jsonDecode(response.body) as Map<String, dynamic>;
    if (envelope['code'] != 0) {
      throw StateError(
        'LiveTalking 人物任务列表查询失败：${envelope['msg'] ?? response.body}',
      );
    }
    final data = envelope['data'] as Map<String, dynamic>? ?? const {};
    final tasks = data['tasks'] as List? ?? const [];
    final ready = tasks.any((value) {
      final task = Map<String, dynamic>.from(value as Map);
      return task['avatar_id'] == id &&
          task['model_type'] == 'wav2lip' &&
          task['status'] == 'completed';
    });
    if (ready) {
      _readyAvatars.add(profileId);
      avatarId = id;
    }
    return ready;
  }

  Future<void> prepareAvatar(
    String profileId,
    File sourceVideo, {
    void Function(String state, int progress)? onProgress,
    bool force = false,
  }) async {
    final id = _avatarId(profileId);
    if (!force && await isAvatarReady(profileId)) return;
    final request =
        http.MultipartRequest('POST', Uri.parse('$_base/api/avatar/task'))
          ..fields.addAll({
            'model': 'wav2lip',
            'avatar_id': id,
            'img_size': '256',
            'face_det_batch_size': '4',
          })
          ..files.add(
            await http.MultipartFile.fromPath('video_file', sourceVideo.path),
          );
    final submitted = await request.send().timeout(const Duration(minutes: 2));
    final submitBody = await submitted.stream.bytesToString();
    if (submitted.statusCode < 200 || submitted.statusCode >= 300) {
      throw StateError(
        'LiveTalking 人物任务提交失败（HTTP ${submitted.statusCode}）：$submitBody',
      );
    }
    final envelope = jsonDecode(submitBody) as Map<String, dynamic>;
    if (envelope['code'] != 0) {
      throw StateError('LiveTalking 拒绝人物视频：${envelope['msg'] ?? submitBody}');
    }
    final taskId = (envelope['data'] as Map<String, dynamic>?)?['task_id']
        ?.toString();
    if (taskId == null || taskId.isEmpty) {
      throw const FormatException('LiveTalking 没有返回人物生成任务编号');
    }

    final deadline = DateTime.now().add(const Duration(minutes: 15));
    while (DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(const Duration(seconds: 2));
      final response = await http
          .get(
            Uri.parse('$_base/api/avatar/task/${Uri.encodeComponent(taskId)}'),
          )
          .timeout(const Duration(seconds: 8));
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw StateError('LiveTalking 人物任务查询失败（HTTP ${response.statusCode}）');
      }
      final statusEnvelope = jsonDecode(response.body) as Map<String, dynamic>;
      if (statusEnvelope['code'] != 0) {
        throw StateError(
          'LiveTalking 人物任务查询失败：${statusEnvelope['msg'] ?? response.body}',
        );
      }
      final task = statusEnvelope['data'] as Map<String, dynamic>? ?? const {};
      onProgress?.call(
        '${task['status'] ?? 'running'}',
        (task['progress'] as num?)?.toInt().clamp(0, 100) ?? 0,
      );
      switch (task['status']) {
        case 'completed':
          _readyAvatars.add(profileId);
          avatarId = id;
          return;
        case 'failed':
          throw StateError('LiveTalking 人物生成失败：${task['error_msg'] ?? '未知错误'}');
      }
    }
    throw TimeoutException('LiveTalking 人物生成超过 15 分钟');
  }

  String _avatarId(String profileId) =>
      'miaoban_${profileId.replaceAll(RegExp(r'[^A-Za-z0-9_-]'), '_')}';

  Future<void> connect({String? profileId}) async {
    final peer = await createPeerConnection({
      'iceServers': [
        {'urls': 'stun:stun.l.google.com:19302'},
        if (_localTurnPassword.isNotEmpty)
          {
            'urls': 'turn:127.0.0.1:3478?transport=tcp',
            'username': 'miaoban',
            'credential': _localTurnPassword,
          },
      ],
      'sdpSemantics': 'unified-plan',
    });
    _peer = peer;
    final connected = Completer<void>();
    peer.onConnectionState = (state) {
      if (connected.isCompleted) return;
      if (state == RTCPeerConnectionState.RTCPeerConnectionStateConnected) {
        connected.complete();
      } else if (state == RTCPeerConnectionState.RTCPeerConnectionStateFailed ||
          state == RTCPeerConnectionState.RTCPeerConnectionStateClosed) {
        connected.completeError(StateError('数字人媒体连接失败'));
      }
    };
    peer.onTrack = (event) {
      if (event.track.kind != 'video' || event.streams.isEmpty) return;
      unawaited(_attach(event.streams.first));
    };
    await peer.addTransceiver(
      kind: RTCRtpMediaType.RTCRtpMediaTypeVideo,
      init: RTCRtpTransceiverInit(direction: TransceiverDirection.RecvOnly),
    );
    await peer.addTransceiver(
      kind: RTCRtpMediaType.RTCRtpMediaTypeAudio,
      init: RTCRtpTransceiverInit(direction: TransceiverDirection.RecvOnly),
    );
    final offer = await peer.createOffer();
    await peer.setLocalDescription(offer);
    await _waitIce(peer);
    final response = await http
        .post(
          Uri.parse('$_base/offer'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'sdp': (await peer.getLocalDescription())?.sdp ?? offer.sdp,
            'type': 'offer',
            'avatar': profileId == null ? avatarId : _avatarId(profileId),
          }),
        )
        .timeout(const Duration(seconds: 25));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('LiveTalking 信令失败（HTTP ${response.statusCode}）');
    }
    final answer = jsonDecode(response.body) as Map<String, dynamic>;
    sessionId = answer['sessionid']?.toString();
    final sdp = answer['sdp']?.toString();
    if (sessionId == null || sdp == null) {
      throw const FormatException('LiveTalking 返回了不完整的 WebRTC 会话');
    }
    await peer.setRemoteDescription(RTCSessionDescription(sdp, 'answer'));
    await connected.future.timeout(
      const Duration(seconds: 15),
      onTimeout: () => throw TimeoutException('数字人媒体连接超时'),
    );
  }

  Future<void> _attach(MediaStream stream) async {
    final view = RTCVideoRenderer();
    await view.initialize();
    view.srcObject = stream;
    renderer = view;
    if (!_rendererChanges.isClosed) _rendererChanges.add(view);
  }

  Future<void> queueAudio(Uint8List wav) async {
    final id = sessionId;
    if (id == null) throw StateError('LiveTalking 会话还没有建立');
    final request =
        http.MultipartRequest('POST', Uri.parse('$_base/humanaudio'))
          ..fields['sessionid'] = id
          ..files.add(
            http.MultipartFile.fromBytes('file', wav, filename: 'speech.wav'),
          );
    final response = await request.send().timeout(const Duration(seconds: 25));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('LiveTalking 音频提交失败（HTTP ${response.statusCode}）');
    }
  }

  Future<bool> queueAudioAndWait(
    Uint8List wav, {
    bool Function()? isCancelled,
  }) async {
    if (isCancelled?.call() ?? false) return false;
    await queueAudio(wav);
    final id = sessionId!;
    var started = false;
    final deadline = DateTime.now().add(const Duration(minutes: 2));
    while (DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(const Duration(milliseconds: 250));
      if (isCancelled?.call() ?? false) return false;
      final response = await http
          .post(
            Uri.parse('$_base/is_speaking'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'sessionid': id}),
          )
          .timeout(const Duration(seconds: 5));
      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw StateError('LiveTalking 状态查询失败（HTTP ${response.statusCode}）');
      }
      final body = jsonDecode(response.body) as Map<String, dynamic>;
      final speaking = body['data'] == true;
      if (speaking) started = true;
      if (started && !speaking) return true;
    }
    throw TimeoutException('LiveTalking 播报超时');
  }

  Future<void> interrupt() async {
    final id = sessionId;
    if (id == null) return;
    await http
        .post(
          Uri.parse('$_base/interrupt_talk'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'sessionid': id}),
        )
        .timeout(const Duration(seconds: 8));
  }

  Future<void> disconnect() async {
    try {
      await renderer?.dispose();
    } catch (_) {}
    try {
      await _peer?.close();
    } catch (_) {}
    renderer = null;
    _peer = null;
    sessionId = null;
  }

  Future<void> dispose() async {
    await disconnect();
    await _rendererChanges.close();
  }

  Future<void> _waitIce(RTCPeerConnection peer) async {
    if (peer.iceGatheringState ==
        RTCIceGatheringState.RTCIceGatheringStateComplete) {
      return;
    }
    final complete = Completer<void>();
    peer.onIceGatheringState = (state) {
      if (state == RTCIceGatheringState.RTCIceGatheringStateComplete &&
          !complete.isCompleted) {
        complete.complete();
      }
    };
    await complete.future.timeout(const Duration(seconds: 4), onTimeout: () {});
    peer.onIceGatheringState = null;
  }
}
