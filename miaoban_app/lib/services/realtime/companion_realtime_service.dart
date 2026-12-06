import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;
import 'dart:typed_data';

import 'package:record/record.dart';

import '../api/backend_service.dart';

class CompanionRealtimeEvent {
  final String type;
  final Map<String, dynamic> data;
  final Uint8List? audio;
  final Uint8List? videoFrame;

  const CompanionRealtimeEvent(
    this.type, {
    this.data = const {},
    this.audio,
    this.videoFrame,
  });
}

/// 持续收音并在手机端检测语音起止的通话传输层。
///
/// 只有检测到的语音经认证 WebSocket 发送；约 500 毫秒静音后自动提交本轮。
class CompanionRealtimeService {
  static const _sampleRate = 16000;
  static const _maxUtteranceMs = 45000.0;
  static const _endSilenceMs = 500.0;
  static const _minimumSpeechMs = 350.0;
  static const _preRollBytes = _sampleRate * 2 * 300 ~/ 1000;

  final BackendService backend;
  final String callId;
  final String voice;
  final AudioRecorder _recorder = AudioRecorder();
  final StreamController<CompanionRealtimeEvent> _events =
      StreamController<CompanionRealtimeEvent>.broadcast();

  WebSocket? _socket;
  StreamSubscription<dynamic>? _socketSubscription;
  StreamSubscription<Uint8List>? _recordingSubscription;
  final List<Uint8List> _preRoll = [];
  int _preRollLength = 0;
  bool _inSpeech = false;
  bool _closed = false;
  bool _muted = false;
  int _hotFrames = 0;
  double _speechMs = 0;
  double _silenceMs = 0;
  double _noiseFloor = 90;
  bool _greetingPending = true;
  bool _playbackActive = false;
  bool _awaitingResponse = false;
  bool _responseAudioSeen = false;
  Timer? _greetingGuard;
  Uint8List? _visualFrame;
  DateTime? _visualFrameAt;

  CompanionRealtimeService({
    required this.backend,
    required this.callId,
    required this.voice,
  });

  Stream<CompanionRealtimeEvent> get events => _events.stream;
  bool get muted => _muted;

  Future<void> connect() async {
    // 先建立已认证连接，再启动 PCM 收音，避免开口片段在连接前丢失。
    if (_closed) throw StateError('通话已经结束');
    if (!await _recorder.hasPermission()) {
      throw StateError('需要麦克风权限才能进行实时通话');
    }
    final client = backend.realtimeHttpClient();
    final socket = await WebSocket.connect(
      backend.companionRealtimeUri(callId, voice).toString(),
      headers: backend.realtimeHeaders,
      customClient: client,
    ).timeout(const Duration(seconds: 12));
    socket.pingInterval = const Duration(seconds: 18);
    _socket = socket;
    _greetingGuard = Timer(const Duration(seconds: 45), finishGreeting);
    _socketSubscription = socket.listen(
      _handleSocketMessage,
      onError: (Object error, StackTrace stack) {
        _emit('error', {'message': '实时通话连接中断，请重新进入通话'});
      },
      onDone: () {
        if (!_closed) {
          _emit('disconnected', {'message': '实时通话连接已断开'});
        }
      },
      cancelOnError: false,
    );

    final audioStream = await _recorder.startStream(
      const RecordConfig(
        encoder: AudioEncoder.pcm16bits,
        sampleRate: _sampleRate,
        numChannels: 1,
        autoGain: true,
        echoCancel: true,
        noiseSuppress: true,
        streamBufferSize: 2048,
        // 整个通话共用音频焦点，播放喵伴语音时不能意外暂停麦克风。
        audioInterruption: AudioInterruptionMode.none,
        androidConfig: AndroidRecordConfig(
          audioSource: AndroidAudioSource.voiceCommunication,
          speakerphone: true,
          audioManagerMode: AudioManagerMode.modeInCommunication,
        ),
      ),
    );
    _recordingSubscription = audioStream.listen(
      _handlePcm,
      onError: (Object error, StackTrace stack) {
        _emit('error', {'message': '麦克风音频流中断，请检查录音权限'});
      },
    );
  }

  void setMuted(bool value) {
    _muted = value;
    if (value) _resetVad();
    _emit('muted', {'muted': value});
  }

  void finishGreeting() {
    // 问候播报结束后才开始收集用户语音，避免把喵伴的话送回识别器。
    if (!_greetingPending) return;
    _greetingPending = false;
    _greetingGuard?.cancel();
    _resetVad();
  }

  void setPlaybackActive(bool active) {
    // 播放状态不重置已开始的断句，否则用户开口会被反复丢弃。
    _playbackActive = active;
    if (active) _awaitingResponse = false;
  }

  void resumeListening() {
    _awaitingResponse = false;
    _resetVad();
  }

  void setVoice(String value) {
    final next = value.trim();
    if (next.isEmpty) return;
    _sendJson({'type': 'set_voice', 'voice': next});
  }

  /// 发送本轮临时视觉情绪标签；服务端使用后不写入通话历史。
  void setVisualEmotion(String emotion, double confidence) {
    if (!const {
      'neutral',
      'happy',
      'sad',
      'sleepy',
      'serious',
      'surprised',
    }.contains(emotion)) {
      return;
    }
    _sendJson({
      'type': 'visual_emotion',
      'emotion': emotion,
      'confidence': confidence.clamp(0.0, 1.0),
    });
  }

  void setVisualFrame(Uint8List jpeg) {
    // 只暂存有限大小的当前帧，发送时再检查有效期。
    if (jpeg.length < 100 || jpeg.length > 160000) return;
    _visualFrame = jpeg;
    _visualFrameAt = DateTime.now();
  }

  void clearVisual() {
    _visualFrame = null;
    _visualFrameAt = null;
    _sendJson({'type': 'visual_clear'});
  }

  void _sendCurrentVisual() {
    if (_visualFrame == null ||
        _visualFrameAt == null ||
        DateTime.now().difference(_visualFrameAt!) >
            const Duration(seconds: 5)) {
      return;
    }
    _sendJson({'type': 'visual_frame', 'jpeg': base64Encode(_visualFrame!)});
  }

  void sendText(String value) {
    final text = value.trim();
    if (text.isEmpty) return;
    finishGreeting();
    _awaitingResponse = true;
    _responseAudioSeen = false;
    _resetVad();
    interrupt();
    _sendCurrentVisual();
    _sendJson({'type': 'text', 'text': text});
    _emit('state', {'state': 'thinking'});
  }

  void interrupt() {
    _sendJson({'type': 'interrupt'});
    _emit('interrupt');
  }

  void _handleSocketMessage(dynamic message) {
    // 文本事件与二进制语音共用连接，按消息类型分别交给界面。
    if (message is List<int>) {
      final bytes = Uint8List.fromList(message);
      // MAV1 帧格式：4 字节标记、8 字节大端序帧序号、JPEG 图像。
      // 旧服务发送的 WAV 不带标记，继续走原有音频播放流程。
      if (bytes.length > 12 &&
          bytes[0] == 0x4d &&
          bytes[1] == 0x41 &&
          bytes[2] == 0x56 &&
          bytes[3] == 0x31) {
        final index = ByteData.sublistView(bytes).getUint64(4, Endian.big);
        _emitFrame(index, Uint8List.sublistView(bytes, 12));
        return;
      }
      _responseAudioSeen = true;
      _emit('audio', const {}, bytes);
      return;
    }
    if (message is! String) return;
    try {
      final value = jsonDecode(message);
      if (value is Map) {
        final data = Map<String, dynamic>.from(value);
        if (data['type'] == 'error') {
          resumeListening();
          finishGreeting();
        }
        if (data['type'] == 'audio_done' && !_responseAudioSeen) {
          resumeListening();
        }
        _emit('${data['type'] ?? 'message'}', data);
      }
    } on FormatException {
      _emit('error', {'message': '实时通话收到无法识别的数据'});
    }
  }

  void _handlePcm(Uint8List chunk) {
    // 本地 VAD 利用预录缓冲保留句首，并以静音判断一句话结束。
    if (_closed || chunk.length < 2) return;
    final sampleCount = chunk.length ~/ 2;
    var sum = 0.0;
    for (var i = 0; i + 1 < chunk.length; i += 2) {
      var sample = chunk[i] | (chunk[i + 1] << 8);
      if (sample >= 0x8000) sample -= 0x10000;
      sum += sample * sample;
    }
    final rms = math.sqrt(sum / sampleCount);
    final frameMs = sampleCount / _sampleRate * 1000;
    final level = ((rms - _noiseFloor) / 4200).clamp(0.0, 1.0);
    _emit('level', {'value': level});

    if (_muted || _greetingPending || _awaitingResponse) return;
    if (!_inSpeech) {
      // 只在未触发语音时学习底噪，避免轻声说话抬高阈值后被漏检。
      if (!_playbackActive && rms < math.max(180.0, _noiseFloor * 1.8)) {
        _noiseFloor = (_noiseFloor * 0.97 + rms * 0.03)
            .clamp(35, 350)
            .toDouble();
      }
      _rememberPreRoll(chunk);
      final threshold = _playbackActive
          ? math.max(900.0, _noiseFloor * 4.0)
          : math.max(180.0, _noiseFloor * 2.2);
      _hotFrames = rms >= threshold ? _hotFrames + 1 : 0;
      if (_hotFrames >= (_playbackActive ? 4 : 2)) {
        _inSpeech = true;
        _speechMs = 0;
        _silenceMs = 0;
        _sendJson({'type': 'speech_start'});
        for (final part in _preRoll) {
          _socket?.add(part);
        }
        _preRoll.clear();
        _preRollLength = 0;
        _emit('speech_started');
      }
      return;
    }

    _socket?.add(chunk);
    _speechMs += frameMs;
    final quietThreshold = math.max(210.0, _noiseFloor * 1.75);
    _silenceMs = rms < quietThreshold ? _silenceMs + frameMs : 0;
    if ((_speechMs >= _minimumSpeechMs && _silenceMs >= _endSilenceMs) ||
        _speechMs >= _maxUtteranceMs) {
      _sendCurrentVisual();
      _sendJson({'type': 'commit'});
      _awaitingResponse = true;
      _responseAudioSeen = false;
      _emit('speech_committed');
      _resetVad();
    }
  }

  void _rememberPreRoll(Uint8List chunk) {
    _preRoll.add(Uint8List.fromList(chunk));
    _preRollLength += chunk.length;
    while (_preRollLength > _preRollBytes && _preRoll.isNotEmpty) {
      _preRollLength -= _preRoll.removeAt(0).length;
    }
  }

  void _resetVad() {
    _inSpeech = false;
    _speechMs = 0;
    _silenceMs = 0;
    _hotFrames = 0;
    _preRoll.clear();
    _preRollLength = 0;
    _emit('level', {'value': 0.0});
  }

  void _sendJson(Map<String, dynamic> value) {
    if (_closed || _socket == null) return;
    try {
      _socket!.add(jsonEncode(value));
    } on StateError {
      _emit('disconnected', {'message': '实时通话连接已断开'});
    }
  }

  void _emit(
    String type, [
    Map<String, dynamic> data = const {},
    Uint8List? audio,
  ]) {
    if (!_events.isClosed) {
      _events.add(CompanionRealtimeEvent(type, data: data, audio: audio));
    }
  }

  void _emitFrame(int index, Uint8List frame) {
    if (!_events.isClosed) {
      _events.add(
        CompanionRealtimeEvent(
          'avatar_frame',
          data: {'frame_index': index},
          videoFrame: frame,
        ),
      );
    }
  }

  Future<void> close() async {
    if (_closed) return;
    _closed = true;
    _greetingGuard?.cancel();
    try {
      _socket?.add(jsonEncode({'type': 'end'}));
    } catch (_) {
      // 服务端可能已主动关闭连接，挂断时忽略重复关闭错误。
    }
    try {
      await _recorder.stop();
    } catch (_) {
      // Android 录音器可能已被系统中断，重复停止不影响挂断。
    }
    await _recordingSubscription?.cancel();
    await _socketSubscription?.cancel();
    await _socket?.close(WebSocketStatus.normalClosure, 'call ended');
    await _recorder.dispose();
    await _events.close();
  }
}
