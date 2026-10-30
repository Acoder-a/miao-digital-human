import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:http/http.dart' as http;

const kDefaultLiveTalkingEndpoint = String.fromEnvironment(
  'MIAOBAN_LIVETALKING_URL',
  defaultValue: '',
);

/// WebRTC media bridge to the local LiveTalking/Wav2Lip process.
class LiveTalkingClient {
  LiveTalkingClient(this.endpoint);

  final String endpoint;
  final _rendererChanges = StreamController<RTCVideoRenderer?>.broadcast();
  RTCPeerConnection? _peer;
  RTCVideoRenderer? renderer;
  String? sessionId;
  String avatarId = 'miaoban_primary';

  Stream<RTCVideoRenderer?> get onRenderer => _rendererChanges.stream;
  String get _base => endpoint.replaceAll(RegExp(r'/+$'), '');

  Future<void> checkReachable() async {
    final response = await http
        .get(Uri.parse('$_base/'))
        .timeout(const Duration(seconds: 4));
    if (response.statusCode < 200 || response.statusCode >= 400) {
      throw StateError('LiveTalking 服务不可用（HTTP ${response.statusCode}）');
    }
  }

  Future<bool> isAvatarReady(String profileId) async {
    final response = await http
        .get(
          Uri.parse(
            '$_base/v1/avatars/${Uri.encodeComponent(profileId)}/status',
          ),
        )
        .timeout(const Duration(seconds: 6));
    if (response.statusCode == 404) return false;
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('LiveTalking 人物状态查询失败（HTTP ${response.statusCode}）');
    }
    return (jsonDecode(response.body) as Map<String, dynamic>)['state'] ==
        'ready';
  }

  Future<void> prepareAvatar(String profileId, File sourceVideo) async {
    final request = http.MultipartRequest(
      'POST',
      Uri.parse('$_base/v1/avatars/${Uri.encodeComponent(profileId)}/prepare'),
    )..files.add(await http.MultipartFile.fromPath('video', sourceVideo.path));
    final response = await request.send().timeout(const Duration(minutes: 16));
    final body = await response.stream.bytesToString();
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('人物视频预处理失败（HTTP ${response.statusCode}）：$body');
    }
    final data = jsonDecode(body) as Map<String, dynamic>;
    if (data['state'] != 'ready') {
      throw StateError('LiveTalking 未能完成这个人物视频的预处理');
    }
    avatarId = profileId;
  }

  Future<void> connect({String? profileId}) async {
    final peer = await createPeerConnection({
      'iceServers': [
        {'urls': 'stun:stun.l.google.com:19302'},
      ],
      'sdpSemantics': 'unified-plan',
    });
    _peer = peer;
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
            'avatar': profileId ?? avatarId,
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

  Future<void> queueAudioAndWait(Uint8List wav) async {
    await queueAudio(wav);
    final id = sessionId!;
    var started = false;
    final deadline = DateTime.now().add(const Duration(minutes: 2));
    while (DateTime.now().isBefore(deadline)) {
      await Future<void>.delayed(const Duration(milliseconds: 250));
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
      if (started && !speaking) return;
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
