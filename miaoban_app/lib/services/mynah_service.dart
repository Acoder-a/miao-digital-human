import 'dart:async';
import 'dart:convert';

import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:http/http.dart' as http;

/// Mynah 信令/媒体连接状态。
enum MynahConnectionState { idle, connecting, connected, failed, disconnected }

/// Mynah 服务端状态机（对端通过 DataChannel 下发）。
enum MynahAvatarState {
  idle,
  listening,
  thinking,
  speaking,
  unknown;

  static MynahAvatarState parse(String? value) => switch (value) {
    'idle' => MynahAvatarState.idle,
    'listening' => MynahAvatarState.listening,
    'thinking' => MynahAvatarState.thinking,
    'speaking' => MynahAvatarState.speaking,
    _ => MynahAvatarState.unknown,
  };
}

/// Mynah WebRTC 客户端。
///
/// 协议来自 Mynah 浏览器 SDK（web/sdk/src/mynah.js）：
///   - RTCPeerConnection（含 STUN，便于跨子网）；
///   - DataChannel "chat"（ordered）承载字幕/状态/工具调用；
///   - video 接收轨道（recvonly）接收数字人画面；
///   - 麦克风音频作为发送轨道（用户语音经 Mynah ASR 转写）；
///   - POST /offer 交换 SDP，得到 {sdp, type:"answer", sessionid}；
///   - POST /human（chat=走 LLM，echo=逐字念）、/interrupt_talk 控制对话。
///
/// 远端音频由 flutter_webrtc 底层 WebRTC 自动播放，无需额外渲染器。
class MynahClient {
  final String endpoint;
  final String? slug;
  final String? token;
  final bool wantMic;

  RTCPeerConnection? _pc;
  RTCDataChannel? _dc;
  MediaStream? _localStream;
  MediaStream? remoteStream;
  RTCVideoRenderer? renderer;
  String? sessionId;
  bool micOn = false;
  String errorMessage = '';

  final _stateController = StreamController<MynahConnectionState>.broadcast();
  final _subtitleController = StreamController<String>.broadcast();
  final _userController = StreamController<String>.broadcast();
  final _avatarStateController = StreamController<MynahAvatarState>.broadcast();
  final _rendererController = StreamController<RTCVideoRenderer?>.broadcast();

  Stream<MynahConnectionState> get onState => _stateController.stream;
  Stream<String> get onSubtitle => _subtitleController.stream;
  Stream<String> get onUser => _userController.stream;
  Stream<MynahAvatarState> get onAvatarState => _avatarStateController.stream;

  /// 远端视频渲染器就绪时触发（RTCVideoView 需要渲染器而非 MediaStream）。
  Stream<RTCVideoRenderer?> get onRenderer => _rendererController.stream;

  MynahClient({
    required this.endpoint,
    this.slug,
    this.token,
    this.wantMic = true,
  });

  String get _base => endpoint.replaceAll(RegExp(r'/$'), '');

  Future<void> connect() async {
    _stateController.add(MynahConnectionState.connecting);
    errorMessage = '';
    try {
      final pc = await createPeerConnection({
        'iceServers': [
          {'urls': 'stun:stun.l.google.com:19302'},
        ],
        'sdpSemantics': 'unified-plan',
      });
      _pc = pc;

      _dc = await pc.createDataChannel(
        'chat',
        RTCDataChannelInit()..ordered = true,
      );
      _dc!.onMessage = (message) => _handleDataChannel(message.text);

      pc.onTrack = (event) {
        final stream = event.streams.isNotEmpty ? event.streams.first : null;
        if (stream == null) return;
        remoteStream = stream;
        _attachRenderer(stream);
      };

      pc.onConnectionState = (state) {
        switch (state) {
          case RTCPeerConnectionState.RTCPeerConnectionStateConnected:
            _stateController.add(MynahConnectionState.connected);
          case RTCPeerConnectionState.RTCPeerConnectionStateFailed:
          case RTCPeerConnectionState.RTCPeerConnectionStateDisconnected:
            _stateController.add(MynahConnectionState.disconnected);
          default:
            break;
        }
      };

      await pc.addTransceiver(
        kind: RTCRtpMediaType.RTCRtpMediaTypeVideo,
        init: RTCRtpTransceiverInit(direction: TransceiverDirection.RecvOnly),
      );

      var mic = false;
      if (wantMic) {
        try {
          final ms = await navigator.mediaDevices.getUserMedia({
            'audio': {'echoCancellation': true, 'noiseSuppression': true},
          });
          _localStream = ms;
          for (final track in ms.getAudioTracks()) {
            await pc.addTrack(track, ms);
          }
          mic = true;
        } catch (_) {
          // 麦克风不可用则降级为纯文字输入。
        }
      }
      micOn = mic;
      if (!mic) {
        await pc.addTransceiver(
          kind: RTCRtpMediaType.RTCRtpMediaTypeAudio,
          init: RTCRtpTransceiverInit(direction: TransceiverDirection.RecvOnly),
        );
      }

      final offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      await _waitIce(pc);

      final url = slug != null && slug!.isNotEmpty
          ? '$_base/channel/offer'
          : '$_base/offer';
      final body = {'sdp': offer.sdp!, 'type': 'offer'};
      if (slug != null && slug!.isNotEmpty) {
        body['slug'] = slug!;
        body['token'] = token ?? '';
      }

      final res = await http
          .post(
            Uri.parse(url),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode(body),
          )
          .timeout(const Duration(seconds: 15));

      if (res.statusCode < 200 || res.statusCode >= 300) {
        errorMessage = switch (res.statusCode) {
          401 => 'Mynah 频道令牌无效，请检查设备设置中的访问令牌',
          404 =>
            slug != null
                ? 'Mynah 未发布频道「$slug」，请先在电脑端创建并发布该人物频道'
                : 'Mynah 服务地址不正确，未找到通话接口',
          429 || 503 => '数字人当前繁忙，请稍后再试',
          _ => 'Mynah 连接失败（HTTP ${res.statusCode}）',
        };
        _stateController.add(MynahConnectionState.failed);
        return;
      }

      final answer = jsonDecode(res.body) as Map<String, dynamic>;
      sessionId = answer['sessionid']?.toString();
      await pc.setRemoteDescription(
        RTCSessionDescription(answer['sdp'] as String, 'answer'),
      );
      _stateController.add(MynahConnectionState.connected);
    } catch (error) {
      errorMessage = '连接出错：$error';
      _stateController.add(MynahConnectionState.failed);
    }
  }

  Future<void> _attachRenderer(MediaStream stream) async {
    try {
      renderer = RTCVideoRenderer();
      await renderer!.initialize();
      renderer!.srcObject = stream;
      _rendererController.add(renderer);
    } catch (_) {
      // 渲染器初始化失败不致命，画面可能缺失但音频仍可播放。
    }
  }

  void _handleDataChannel(String raw) {
    if (raw == 'pong') return;
    try {
      final message = jsonDecode(raw);
      if (message is! Map<String, dynamic>) return;
      final type = message['type']?.toString();
      final status = message['status']?.toString();
      if (type == 'event') {
        final state = message['state']?.toString();
        if (state != null) {
          _avatarStateController.add(MynahAvatarState.parse(state));
        }
        return;
      }
      if (status == 'start') {
        _subtitleController.add('');
        _avatarStateController.add(MynahAvatarState.speaking);
        return;
      }
      if (status == 'ing') {
        _subtitleController.add(message['text']?.toString() ?? '');
        return;
      }
      if (status == 'user') {
        _userController.add(message['text']?.toString() ?? '');
        _avatarStateController.add(MynahAvatarState.listening);
        return;
      }
    } catch (_) {
      // 忽略无法解析的信令。
    }
  }

  /// 让数字人“说一句话”（不过 LLM，逐字念出）。
  Future<void> say(String text) => _human(text, 'echo');

  /// 向数字人提问（走 LLM + 知识库）。
  Future<void> ask(String text) => _human(text, 'chat');

  Future<void> _human(String text, String type) async {
    if (sessionId == null || text.trim().isEmpty) return;
    try {
      await http
          .post(
            Uri.parse('$_base/human'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({
              'text': text,
              'type': type,
              'interrupt': true,
              'sessionid': sessionId,
            }),
          )
          .timeout(const Duration(seconds: 15));
    } catch (_) {
      // 发送失败不阻塞 UI，下一句会重试。
    }
  }

  /// 打断当前播报。
  Future<void> interrupt() async {
    if (sessionId == null) return;
    try {
      await http
          .post(
            Uri.parse('$_base/interrupt_talk'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'sessionid': sessionId}),
          )
          .timeout(const Duration(seconds: 10));
    } catch (_) {}
  }

  /// 开关麦克风采集（轨道级静音，不重新协商）。
  void toggleMic() {
    if (_localStream == null) return;
    micOn = !micOn;
    for (final track in _localStream!.getAudioTracks()) {
      track.enabled = micOn;
    }
  }

  Future<void> disconnect() async {
    try {
      _dc?.close();
    } catch (_) {}
    try {
      await renderer?.dispose();
    } catch (_) {}
    try {
      await _localStream?.dispose();
    } catch (_) {}
    try {
      await _pc?.close();
    } catch (_) {}
    _pc = null;
    _dc = null;
    remoteStream = null;
    renderer = null;
    sessionId = null;
    _stateController.add(MynahConnectionState.disconnected);
  }

  void dispose() {
    disconnect();
    _stateController.close();
    _subtitleController.close();
    _userController.close();
    _avatarStateController.close();
  }

  Future<void> _waitIce(RTCPeerConnection pc) async {
    if (pc.iceGatheringState ==
        RTCIceGatheringState.RTCIceGatheringStateComplete) {
      return;
    }
    final completer = Completer<void>();
    Timer? timer;
    void Function(RTCIceGatheringState)? onState;
    onState = (state) {
      if (state == RTCIceGatheringState.RTCIceGatheringStateComplete) {
        pc.onIceGatheringState = null;
        if (!completer.isCompleted) completer.complete();
      }
    };
    timer = Timer(const Duration(seconds: 2), () {
      if (!completer.isCompleted) completer.complete();
    });
    pc.onIceGatheringState = onState;
    await completer.future;
    timer.cancel();
  }
}
