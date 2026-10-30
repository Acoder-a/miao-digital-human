import '../../services/digital_human_controller.dart';

import 'dart:async';
import 'dart:io';

import 'package:audio_session/audio_session.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:just_audio/just_audio.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../../app/app_controller.dart';
import '../../services/backend_service.dart';
import '../../services/companion_realtime_service.dart';
import '../../services/face_emotion_vision.dart';
import '../../services/local_avatar_runtime.dart';
import '../../services/livetalking_client.dart';
import '../../services/screen_awake.dart';
import 'digital_human_call_view.dart';
import 'verdure_call_carrier.dart';
import 'speech_envelope.dart';

class RealtimeCompanionCallPage extends StatefulWidget {
  final String profileId;
  final String voice;
  const RealtimeCompanionCallPage({
    super.key,
    required this.profileId,
    required this.voice,
  });

  @override
  State<RealtimeCompanionCallPage> createState() =>
      _RealtimeCompanionCallPageState();
}

class _RealtimeCompanionCallPageState extends State<RealtimeCompanionCallPage>
    with WidgetsBindingObserver {
  final AudioPlayer player = AudioPlayer(
    handleAudioSessionActivation: false,
    handleInterruptions: false,
  );
  final TextEditingController input = TextEditingController();
  final List<Map<String, dynamic>> turns = [];
  BackendService? service;
  CompanionRealtimeService? realtime;
  StreamSubscription<CompanionRealtimeEvent>? realtimeSubscription;
  StreamSubscription<AudioInterruptionEvent>? audioInterruptions;
  Map<String, dynamic>? profile;
  List<Map<String, dynamic>> voices = const [];
  String? callId;
  late String selectedVoice;
  String? assistantCaption;
  String? userCaption;
  String callState = 'connecting';
  String emotion = 'smile';
  String? error;
  bool ended = false;
  bool muted = false;
  DateTime? startedAt;
  Duration duration = Duration.zero;
  Timer? ticker;
  Timer? portraitRefresh;
  Timer? expressionTimer;
  Map<String, dynamic>? pendingExpression;
  Timer? speechTicker;
  Timer? turnTimeout;
  List<double> speechLevels = const [];
  double speechEnergy = 0;
  double inputEnergy = 0;
  int playbackGeneration = 0;
  final digitalHuman = DigitalHumanController();
  AudioSession? audioSession;
  late final FaceEmotionVision faceVision = FaceEmotionVision(
    onEmotion: _onFaceEmotion,
    onSnapshot: _onVisualSnapshot,
    onPresence: _onFacePresence,
  );
  String faceStatus = '正在开启本地表情辅助…';
  bool faceVisionEnabled = true;
  bool? agentVisionAvailable;
  LocalAvatarRuntime? localAvatarRuntime;
  LiveTalkingClient? liveTalking;
  RTCVideoRenderer? liveTalkingRenderer;
  StreamSubscription<RTCVideoRenderer?>? liveTalkingRendererSubscription;
  File? localAvatarVideo;
  StreamSubscription<Uint8List>? localAnimationSubscription;
  bool localAvatarReady = false;
  List<Uint8List> localIdleFrames = const [];
  Offset miniCameraPosition = const Offset(18, 270);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    selectedVoice = widget.voice;
    WidgetsBinding.instance.addPostFrameCallback((_) => _connect());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final paused = state != AppLifecycleState.resumed;
    if (paused && digitalHuman.ready) {
      playbackGeneration++;
      realtime?.setPlaybackActive(false);
      realtime?.finishGreeting();
      realtime?.resumeListening();
      if (mounted) setState(() => callState = 'listening');
    }
    unawaited(digitalHuman.pause(paused));
  }

  String get stateLabel => switch (callState) {
    'connecting' => '正在接通…',
    'listening' => muted ? '麦克风已静音' : '正在聆听，可直接说话',
    'thinking' => '正在理解你的话…',
    'recognizing' => '正在识别你的语音，请稍等…',
    'synthesizing' => '已理解，正在准备语音回复…',
    'avatarGenerating' => '正在生成数字人口型，请稍等…',
    'speaking' => '正在回应，可随时打断',
    'disconnected' => '连接已断开',
    _ => '通话中',
  };

  Future<void> _connect() async {
    // 创建后端通话并打开实时收音；问候语从同一连接先行播报。
    try {
      if (Platform.isAndroid) {
        await const MethodChannel('cn.miaoban/desktop_pet')
            .invokeMethod('suspendWakeForCall');
      }
      if (!mounted) return;
      final connection = await AppScope.of(context).ensureAi(force: true);
      if (connection == null) throw StateError('陪伴服务暂不可用');
      await _configureCallAudio();
      await player.setVolume(1);
      final result = await Future.wait([
        connection.companionProfiles(),
        connection.companionCapabilities(),
      ]);
      final profiles = result[0] as List<Map<String, dynamic>>;
      final capabilities = result[1] as Map<String, dynamic>;
      final availableVoices =
          (capabilities['voices'] as List?)
              ?.map((item) => Map<String, dynamic>.from(item as Map))
              .toList() ??
          const <Map<String, dynamic>>[];
      final selected = widget.profileId == 'miaoban'
          ? <String, dynamic>{
              'id': 'miaoban',
              'name': '喵伴',
              'avatar_state': 'none',
              'has_photo': false,
            }
          : profiles.firstWhere((item) => item['id'] == widget.profileId);
      // 拨号接口只接收公开的预设音色。后端会从人物档案读取已就绪的克隆音色，
      // 并在实时连接时自动切换；不要把内部克隆 ID 当成预设音色提交。
      selectedVoice = '${selected['voice'] ?? widget.voice}';
      final call = await connection.startCompanionCall(
        widget.profileId,
        selectedVoice,
      );
      if (!mounted) return;
      final callValue = '${call['id']}';
      final channel = CompanionRealtimeService(
        backend: connection,
        callId: callValue,
        voice: selectedVoice,
      );
      realtimeSubscription = channel.events.listen(_onRealtimeEvent);
      setState(() {
        service = connection;
        profile = selected;
        callId = callValue;
        realtime = channel;
        voices = availableVoices;
        startedAt = DateTime.now();
      });
      final savedLiveTalkingEndpoint =
          AppScope.of(context).prefs
              .getString('livetalking_endpoint')
              ?.trim() ??
          '';
      final liveTalkingEndpoints = <String>{
        if (savedLiveTalkingEndpoint.isNotEmpty) savedLiveTalkingEndpoint,
        if (kDefaultLiveTalkingEndpoint.isNotEmpty) kDefaultLiveTalkingEndpoint,
        // 通过 `adb reverse tcp:8010 tcp:8010` 使用，不依赖手机与电脑同一 Wi-Fi。
        'http://127.0.0.1:8010',
      };
      final localSource = widget.profileId == 'miaoban'
          ? null
          : await LocalAvatarRuntime.savedVideo(widget.profileId);
      if (!mounted) return;
      if (!kPreferHostedAvatar &&
          liveTalkingEndpoints.isEmpty &&
          widget.profileId != 'miaoban' &&
          (selected['has_source_video'] == true || localSource != null)) {
        final experimental =
            kDefaultLocalAvatarEngine == 'flashhead' ||
            AppScope.of(context).prefs.getString('avatar_runtime_engine') ==
                'flashhead';
        if (experimental) {
          setState(() => callState = 'avatarGenerating');
          // 先完成人物装载，再让问候语进入通话，避免首次问候只有静态照片。
          await _prepareLocalAvatar(connection);
          if (!mounted) return;
        } else {
          unawaited(_prepareLocalAvatar(connection));
        }
      }
      if (widget.profileId != 'miaoban' &&
          selected['has_source_video'] == true) {
        Object? liveTalkingError;
        for (final endpoint in liveTalkingEndpoints) {
          final client = LiveTalkingClient(endpoint);
          try {
            await client.checkReachable();
            // A prepared avatar can survive LiveTalking restarts, whereas
            // /api/avatar/tasks is an in-memory job list. Try the avatar
            // directly first; only upload/reprocess if loading fails.
            try {
              await client.connect(profileId: widget.profileId);
            } catch (_) {
              await client.disconnect();
              var sourceVideo = await LocalAvatarRuntime.savedVideo(
                widget.profileId,
              );
              if (sourceVideo == null ||
                  !await sourceVideo.exists() ||
                  await sourceVideo.length() < 1024) {
                final temp = await getTemporaryDirectory();
                sourceVideo = File(
                  p.join(
                    temp.path,
                    'miaoban-livetalking-${widget.profileId}.mp4',
                  ),
                );
                await connection.downloadCompanionVideo(
                  widget.profileId,
                  sourceVideo.path,
                );
              }
              if (mounted) setState(() => callState = 'avatarGenerating');
              await client.prepareAvatar(widget.profileId, sourceVideo);
              if (!mounted) {
                await client.dispose();
                return;
              }
              await client.connect(profileId: widget.profileId);
            }
            if (!mounted) {
              await client.dispose();
              return;
            }
            liveTalkingRendererSubscription = client.onRenderer.listen((view) {
              if (mounted) setState(() => liveTalkingRenderer = view);
            });
            liveTalking = client;
            setState(() {
              liveTalkingRenderer = client.renderer;
              error = null;
            });
            liveTalkingError = null;
            break;
          } catch (exception) {
            await client.dispose();
            liveTalkingError = exception;
          }
        }
        if (liveTalking == null && mounted) {
          setState(() {
            callState = 'listening';
            error =
                '实时数字人没连上：${BackendService.explain(liveTalkingError ?? '没有可用地址')}；请运行电脑端“一键启动数字人”后重拨';
          });
        }
      }
      await ScreenAwake.setEnabled(true);
      await channel.connect();
      await _configureCallAudio();
      unawaited(_startFaceVision());
      ticker = Timer.periodic(const Duration(seconds: 1), (_) {
        if (mounted && startedAt != null) {
          setState(() => duration = DateTime.now().difference(startedAt!));
        }
      });
      portraitRefresh = Timer.periodic(const Duration(seconds: 6), (_) {
        if (mounted &&
            (profile?['avatar_state'] == 'pending' ||
                (profile?['avatar_state'] == 'ready' &&
                    profile?['mouth_ready'] != true))) {
          unawaited(_refreshPortrait());
        }
      });
    } catch (exception) {
      if (!mounted) return;
      setState(() {
        callState = 'disconnected';
        error = BackendService.explain(exception);
      });
    }
  }

  /// 本机推理只负责视频驱动；对话、识别和语音仍由现有喵伴服务处理。
  Future<void> _prepareLocalAvatar(BackendService connection) async {
    final prefs = AppScope.of(context).prefs;
    final savedEndpoint =
        prefs.getString('avatar_runtime_endpoint')?.trim() ?? '';
    final requestedEngine =
        kDefaultLocalAvatarEngine == 'flashhead' ||
            prefs.getString('avatar_runtime_engine') == 'flashhead'
        ? 'flashhead'
        : 'musetalk';
    final savedToken = prefs.getString('avatar_runtime_token')?.trim() ?? '';
    final token = kDefaultLocalAvatarToken.isNotEmpty
        ? kDefaultLocalAvatarToken
        : savedToken;
    final discoveredEndpoint = await LocalAvatarRuntime.discoverEndpoint();
    if (!mounted) return;
    final candidates = <String>{
      if (savedEndpoint.isNotEmpty) savedEndpoint,
      if (kDefaultLocalAvatarUrl.isNotEmpty) kDefaultLocalAvatarUrl,
    };
    if (discoveredEndpoint != null) candidates.add(discoveredEndpoint);
    if (candidates.isEmpty || token.isEmpty) {
      if (mounted) {
        setState(() => error = '未找到电脑端数字人服务，请确认电脑服务已经启动且手机连接同一 Wi-Fi');
      }
      return;
    }
    String? endpoint;
    Object? connectionError;
    // 保存地址和 APK 内的地址都可能因换 Wi-Fi 而过期，逐一探测再选服务。
    for (final candidate in candidates) {
      final uri = Uri.tryParse(candidate);
      if (uri == null || !uri.hasAuthority) continue;
      final probe = LocalAvatarRuntime(endpoint: candidate, token: token);
      try {
        await probe.check(timeout: const Duration(seconds: 4));
        endpoint = candidate;
        break;
      } catch (exception) {
        connectionError = exception;
      } finally {
        probe.close();
      }
    }
    if (!mounted) return;
    if (endpoint == null) {
      setState(
        () => error =
            '电脑端数字人服务不可达。请确认手机与电脑在同一 Wi-Fi，'
            '然后在“设备与设置”更新电脑地址。${connectionError == null ? '' : ' ${BackendService.explain(connectionError)}'}',
      );
      return;
    }
    final runtime = LocalAvatarRuntime(
      endpoint: endpoint,
      token: token,
      engine: requestedEngine,
    );
    localAvatarRuntime?.close();
    localAvatarRuntime = runtime;
    try {
      final temp = await getTemporaryDirectory();
      final video =
          await LocalAvatarRuntime.savedVideo(widget.profileId) ??
          File(p.join(temp.path, 'miaoban-avatar-${widget.profileId}.mp4'));
      if (!await video.exists() || await video.length() < 1024) {
        try {
          await connection.downloadCompanionVideo(widget.profileId, video.path);
        } on DioException catch (exception) {
          if (exception.response?.statusCode == 404) {
            throw StateError('服务器没有这段人物源视频。请重新上传该人物视频，再发起数字人通话。');
          }
          rethrow;
        }
      }
      if (!mounted || localAvatarRuntime != runtime) return;
      localAvatarVideo = video;
      await runtime.check();
      if (!await runtime.isPrepared(widget.profileId)) {
        await runtime.prepare(widget.profileId, video);
      }
      if (mounted && localAvatarRuntime == runtime) {
        setState(() {
          localAvatarReady = true;
          error = null;
        });
        unawaited(_startLocalIdle(runtime));
      }
    } catch (exception) {
      if (requestedEngine == 'flashhead' && localAvatarVideo != null) {
        // 试验引擎模型未就绪或显存不足时，本轮仍用原数字人画面继续通话。
        final fallback = LocalAvatarRuntime(endpoint: endpoint, token: token);
        try {
          await fallback.check();
          if (!await fallback.isPrepared(widget.profileId)) {
            await fallback.prepare(widget.profileId, localAvatarVideo!);
          }
          if (!mounted) return;
          localAvatarRuntime?.close();
          localAvatarRuntime = fallback;
          setState(() {
            localAvatarReady = true;
            error =
                'FlashHead 暂未运行，已切回原数字人画面：'
                '${BackendService.explain(exception)}';
          });
          unawaited(_startLocalIdle(fallback));
          return;
        } catch (_) {
          fallback.close();
        }
      }
      if (mounted && localAvatarRuntime == runtime) {
        setState(() {
          localAvatarReady = false;
          final detail = BackendService.explain(exception);
          final friendly = exception is TimeoutException
              ? '连接电脑端数字人服务超时。请确认电脑端服务已启动、'
                    '手机与电脑在同一 Wi-Fi，且“设备与设置”里的数字人服务地址是电脑当前 IP。'
              : detail;
          error = '人物视频已上传，但本机数字人尚未就绪：$friendly';
        });
      }
    }
  }

  Future<void> _startLocalIdle(LocalAvatarRuntime runtime) async {
    try {
      final frames = await runtime.idleFrames(widget.profileId).toList();
      if (!mounted || localAvatarRuntime != runtime || frames.isEmpty) return;
      localIdleFrames = frames;
      _restoreIdleFrame();
    } catch (_) {
      // 待机动作失败不阻止实时对话与本轮口型播放。
    }
  }

  void _restoreIdleFrame() {
    if (localAvatarReady && localIdleFrames.isNotEmpty) {
      digitalHuman.pushServerFrame(localIdleFrames.first);
    } else {
      digitalHuman.clearServerFrame();
    }
  }

  Future<List<Uint8List>> _loadLocalSpeechFrames(
    Uint8List wav,
    int generation,
  ) async {
    final runtime = localAvatarRuntime;
    final video = localAvatarVideo;
    if (!localAvatarReady || runtime == null || video == null) return const [];
    final frames = <Uint8List>[];
    await for (final frame in runtime.animate(widget.profileId, wav)) {
      if (!mounted || generation != playbackGeneration) break;
      frames.add(frame);
    }
    return frames;
  }

  Future<void> _startFaceVision() async {
    // 视觉辅助失败只关闭摄像头分析，语音通话继续工作。
    try {
      await faceVision.start();
      if (mounted) {
        setState(() {
          faceStatus = agentVisionAvailable == false
              ? '本机表情辅助已开启 · AI 画面通道未就绪'
              : '视觉已开启 · 正在等待看到你';
        });
      }
    } catch (exception) {
      if (mounted) {
        setState(() {
          faceVisionEnabled = false;
          faceStatus = '摄像头暂不可用 · 语音通话继续';
        });
      }
    }
  }

  void _onFaceEmotion(FaceEmotionSignal signal) {
    if (!mounted) return;
    realtime?.setVisualEmotion(signal.emotion, signal.confidence);
    // 摄像头描述的是用户；载体表情由服务端融合结果驱动，聆听时保持微笑。
  }

  void _onVisualSnapshot(Uint8List jpeg) {
    realtime?.setVisualFrame(jpeg);
  }

  void _onFacePresence(bool found) {
    if (!mounted || !faceVisionEnabled) return;
    setState(() {
      faceStatus = found
          ? agentVisionAvailable == false
                ? '已看到你 · 仅在本机分析表情'
                : '已看到你 · 说完后临时发给 AI'
          : '未检测到人脸 · 请看向前置摄像头';
    });
  }

  Future<void> _toggleFaceVision() async {
    if (faceVisionEnabled) {
      await faceVision.stop();
      realtime?.clearVisual();
      if (mounted) {
        setState(() {
          faceVisionEnabled = false;
          faceStatus = '视觉已暂停 · 仅语音通话';
          emotion = 'smile';
        });
      }
    } else {
      if (mounted) {
        setState(() {
          faceVisionEnabled = true;
          faceStatus = '正在开启本地表情辅助…';
        });
      }
      await _startFaceVision();
    }
  }

  void _moveMiniCamera(Offset delta, Size screenSize) {
    const width = 96.0;
    const height = 132.0;
    final safeTop = MediaQuery.paddingOf(context).top + 12;
    final safeBottom = MediaQuery.paddingOf(context).bottom + 120;
    setState(() {
      miniCameraPosition = Offset(
        (miniCameraPosition.dx + delta.dx).clamp(
          8,
          screenSize.width - width - 8,
        ),
        (miniCameraPosition.dy + delta.dy).clamp(
          safeTop,
          screenSize.height - height - safeBottom,
        ),
      );
    });
  }

  Future<void> _configureCallAudio() async {
    final session = await AudioSession.instance;
    await session.configure(
      AudioSessionConfiguration(
        avAudioSessionCategory: AVAudioSessionCategory.playAndRecord,
        avAudioSessionCategoryOptions:
            AVAudioSessionCategoryOptions.allowBluetooth |
            AVAudioSessionCategoryOptions.defaultToSpeaker,
        avAudioSessionMode: AVAudioSessionMode.voiceChat,
        androidAudioAttributes: const AndroidAudioAttributes(
          contentType: AndroidAudioContentType.speech,
          usage: AndroidAudioUsage.voiceCommunication,
        ),
        androidAudioFocusGainType: AndroidAudioFocusGainType.gain,
        androidWillPauseWhenDucked: true,
      ),
    );
    if (!await session.setActive(true)) {
      throw StateError('手机没有允许通话音频播放，请检查系统音量');
    }
    audioSession = session;
    audioInterruptions ??= session.interruptionEventStream.listen((event) {
      if (!mounted || ended) return;
      if (event.begin) {
        // 系统来电或其他应用抢占音频焦点，与本应用播放 TTS 区分处理。
        playbackGeneration++;
        unawaited(digitalHuman.cancel());
        unawaited(player.stop());
        realtime?.setMuted(true);
        realtime?.interrupt();
        setState(() {
          muted = true;
          error = '通话音频被系统中断，结束后点击麦克风恢复';
        });
      }
    });
  }

  void _onRealtimeEvent(CompanionRealtimeEvent event) {
    // 统一处理识别文本、回答、表情和语音数据，避免各组件状态不同步。
    if (!mounted) return;
    switch (event.type) {
      case 'ready':
        setState(() {
          selectedVoice = '${event.data['voice'] ?? selectedVoice}';
          agentVisionAvailable = event.data['vision'] == true;
          callState = 'synthesizing';
          emotion = 'happy';
          error = null;
        });
      case 'visual_ready':
        setState(() => faceStatus = 'AI 已收到当前画面 · 仅用于本轮回应');
      case 'greeting':
        _restoreIdleFrame();
        final animation = event.data['emotion'];
        setState(() {
          assistantCaption = '${event.data['text'] ?? '你好呀，我是喵伴。'}';
          callState = 'synthesizing';
          error = null;
        });
        if (animation is Map) {
          pendingExpression = Map<String, dynamic>.from(animation);
        }
      case 'state':
        final value = '${event.data['state'] ?? ''}';
        if (value.isNotEmpty && !(value == 'listening' && player.playing)) {
          setState(() {
            callState = value;
            if (expressionTimer == null) emotion = value;
          });
        }
      case 'level':
        final level = event.data['value'];
        if (level is num && callState != 'speaking') {
          setState(() => inputEnergy = level.toDouble());
        }
      case 'speech_started':
        unawaited(localAnimationSubscription?.cancel());
        realtime?.setPlaybackActive(false);
        _restoreIdleFrame();
        pendingExpression = null;
        turnTimeout?.cancel();
        expressionTimer?.cancel();
        expressionTimer = null;
        playbackGeneration++;
        unawaited(player.stop());
        unawaited(digitalHuman.cancel());
        _stopSpeechAnimation();
        setState(() {
          callState = 'listening';
          emotion = 'listening';
          error = null;
          userCaption = null;
        });
      case 'speech_committed':
        _armTurnTimeout();
        setState(() {
          callState = 'recognizing';
          emotion = 'thinking';
          inputEnergy = 0;
        });
      case 'transcript':
        setState(() => userCaption = '${event.data['text'] ?? ''}');
      case 'interrupt':
        unawaited(liveTalking?.interrupt());
        unawaited(localAnimationSubscription?.cancel());
        realtime?.setPlaybackActive(false);
        _restoreIdleFrame();
        pendingExpression = null;
        playbackGeneration++;
        unawaited(player.stop());
        unawaited(digitalHuman.cancel());
        _stopSpeechAnimation();
      case 'turn':
        turnTimeout?.cancel();
        _restoreIdleFrame();
        final turn = Map<String, dynamic>.from(event.data)..remove('type');
        final animation = turn['emotion'];
        setState(() {
          turns.add(turn);
          assistantCaption = '${event.data['reply_text'] ?? ''}';
          callState = event.data['audio_pending'] == true
              ? 'synthesizing'
              : 'speaking';
          error = null;
        });
        if (animation is Map) {
          pendingExpression = Map<String, dynamic>.from(animation);
        }
      case 'audio':
        if (event.audio != null) unawaited(_playAudio(event.audio!));
      case 'avatar_frame':
        if (liveTalking == null && event.videoFrame != null) {
          digitalHuman.pushServerFrame(event.videoFrame!);
        }
      case 'voice_changed':
        setState(() {
          selectedVoice = '${event.data['voice'] ?? selectedVoice}';
          error = null;
        });
      case 'error':
        pendingExpression = null;
        turnTimeout?.cancel();
        setState(() {
          error = '${event.data['message'] ?? '实时通话暂不可用'}';
          if (callState == 'recognizing' ||
              callState == 'thinking' ||
              callState == 'synthesizing') {
            callState = 'listening';
            emotion = 'question';
          }
        });
      case 'disconnected':
        setState(() {
          callState = 'disconnected';
          error = '${event.data['message'] ?? '实时通话连接已断开'}';
        });
    }
  }

  void _armTurnTimeout() {
    turnTimeout?.cancel();
    turnTimeout = Timer(const Duration(seconds: 90), () {
      if (!mounted ||
          (callState != 'recognizing' &&
              callState != 'thinking' &&
              callState != 'synthesizing')) {
        return;
      }
      setState(() {
        callState = 'listening';
        emotion = 'question';
        error = '本次 AI 回复超时，请直接再说一次';
      });
      realtime?.resumeListening();
    });
  }

  void _playExpression(Map<String, dynamic> value) {
    expressionTimer?.cancel();
    final next = '${value['emotion'] ?? 'speaking'}';
    final repeat = (value['repeat_count'] as num?)?.toInt().clamp(1, 3) ?? 1;
    setState(() => emotion = next);
    if (next != 'speaking') {
      expressionTimer = Timer(Duration(milliseconds: 900 * repeat), () {
        expressionTimer = null;
        if (mounted) {
          setState(
            () => emotion = callState == 'thinking' ? 'thinking' : 'smile',
          );
        }
      });
    }
  }

  Future<void> _playAudio(Uint8List bytes) async {
    // 使用服务端返回的语音数据驱动播放及形象动作。
    final generation = ++playbackGeneration;
    final path = p.join(
      (await getTemporaryDirectory()).path,
      'companion_realtime_${DateTime.now().microsecondsSinceEpoch}.wav',
    );
    try {
      bytes = SpeechEnvelope.playableWav(bytes);
      await File(path).writeAsBytes(bytes, flush: true);
      if (!mounted || generation != playbackGeneration) return;
      final liveClient = liveTalking;
      if (liveClient != null) {
        realtime?.setPlaybackActive(true);
        setState(() => callState = 'speaking');
        final animation = pendingExpression;
        pendingExpression = null;
        if (animation != null) _playExpression(animation);
        try {
          await liveClient.queueAudioAndWait(bytes);
          if (!mounted || generation != playbackGeneration) return;
          realtime?.setPlaybackActive(false);
          realtime?.finishGreeting();
          setState(() {
            callState = 'listening';
            emotion = 'listening';
          });
        } catch (exception) {
          if (mounted && generation == playbackGeneration) {
            setState(() {
              callState = 'listening';
              error = 'LiveTalking 播报失败：${BackendService.explain(exception)}';
            });
            realtime?.setPlaybackActive(false);
            realtime?.resumeListening();
          }
        }
        return;
      }
      List<Uint8List> localFrames = const [];
      if (localAvatarReady && localAvatarRuntime != null) {
        realtime?.setPlaybackActive(true);
        setState(() => callState = 'avatarGenerating');
        try {
          localFrames = await _loadLocalSpeechFrames(
            bytes,
            generation,
          ).timeout(const Duration(minutes: 3));
          if (localFrames.isEmpty &&
              mounted &&
              generation == playbackGeneration) {
            setState(() => error = '电脑端没有生成口型帧，本轮先播放语音');
          }
        } catch (exception) {
          if (mounted && generation == playbackGeneration) {
            setState(
              () => error = '本机口型驱动失败：${BackendService.explain(exception)}',
            );
          }
        }
        if (!mounted || generation != playbackGeneration) return;
      }
      final session = audioSession ?? await AudioSession.instance;
      if (!await session.setActive(true)) {
        throw StateError('手机拒绝了通话音频播放');
      }
      if (digitalHuman.ready && localAvatarRuntime == null) {
        realtime?.setPlaybackActive(true);
        setState(() => callState = 'speaking');
        // 原生播放同样要消费服务端动画情绪，否则口型在、表情全丢。
        final animation = pendingExpression;
        pendingExpression = null;
        if (animation != null) _playExpression(animation);
        final played = await digitalHuman.playWav(bytes);
        if (!mounted || generation != playbackGeneration) return;
        if (played) {
          _stopSpeechAnimation();
          realtime?.setPlaybackActive(false);
          realtime?.finishGreeting();
          expressionTimer?.cancel();
          expressionTimer = null;
          setState(() {
            callState = 'listening';
            emotion = 'listening';
          });
          return;
        }
      } else if (digitalHuman.available && localAvatarRuntime == null) {
        // 素材已就绪但推理引擎仍在加载（首次需解算 240 帧参考特征，通常要几分钟），
        // 明确告知本轮先用纯语音，避免被误认为数字人坏了。
        setState(() {
          error = '数字人引擎准备中，本轮先用纯语音；引擎就绪后说话即有口型';
        });
      }
      await player.setFilePath(path);
      if (!mounted || generation != playbackGeneration) return;
      realtime?.setPlaybackActive(true);
      speechLevels = SpeechEnvelope.fromWav(bytes);
      speechTicker?.cancel();
      var lastFrameIndex = -1;
      setState(() {
        callState = 'speaking';
        if (expressionTimer == null) emotion = 'smile';
      });
      final animation = pendingExpression;
      pendingExpression = null;
      if (animation != null) _playExpression(animation);
      // 等播放器真正进入播放状态后才推动画；留出少量音频输出缓冲。
      final playback = player.play();
      speechTicker = Timer.periodic(const Duration(milliseconds: 40), (_) {
        if (mounted && generation == playbackGeneration && player.playing) {
          if (localFrames.isNotEmpty) {
            final elapsed = player.position.inMilliseconds - 120;
            if (elapsed < 0) return;
            final index = (elapsed * 25 ~/ 1000).clamp(
              0,
              localFrames.length - 1,
            );
            if (index != lastFrameIndex) {
              lastFrameIndex = index;
              digitalHuman.pushServerFrame(localFrames[index]);
            }
          }
          setState(() {
            speechEnergy = SpeechEnvelope.at(speechLevels, player.position);
          });
        }
      });
      await playback;
      if (!mounted || generation != playbackGeneration) return;
      await localAnimationSubscription?.cancel();
      localAnimationSubscription = null;
      _restoreIdleFrame();
      _stopSpeechAnimation();
      realtime?.setPlaybackActive(false);
      realtime?.finishGreeting();
      expressionTimer?.cancel();
      expressionTimer = null;
      setState(() {
        callState = 'listening';
        emotion = 'listening';
      });
    } catch (exception) {
      if (mounted && generation == playbackGeneration) {
        realtime?.setPlaybackActive(false);
        realtime?.resumeListening();
        realtime?.finishGreeting();
        _stopSpeechAnimation();
        setState(() {
          callState = 'listening';
          emotion = 'question';
          error = '语音已经返回，但手机播放失败：${BackendService.explain(exception)}';
        });
      }
    } finally {
      try {
        await File(path).delete();
      } on FileSystemException {
        // 临时播放缓存若未及时清除，系统后续仍会回收。
      }
    }
  }

  void _stopSpeechAnimation() {
    speechTicker?.cancel();
    speechTicker = null;
    speechLevels = const [];
    if (mounted) setState(() => speechEnergy = 0);
  }

  Future<void> _refreshPortrait() async {
    if (service == null || widget.profileId == 'miaoban') return;
    try {
      final updated = await service!.companionProfiles();
      final selected = updated.where((item) => item['id'] == widget.profileId);
      if (mounted &&
          selected.isNotEmpty &&
          (selected.first['avatar_state'] != profile?['avatar_state'] ||
              selected.first['mouth_ready'] != profile?['mouth_ready'])) {
        setState(() => profile = selected.first);
      }
    } catch (_) {
      // 形象刷新失败不能结束正在进行的语音通话。
    }
  }

  void _toggleMute() {
    final next = !muted;
    realtime?.setMuted(next);
    setState(() {
      muted = next;
      inputEnergy = 0;
    });
  }

  String get currentVoiceName {
    if (selectedVoice.startsWith('qwen-audio-3.1-tts-flash-')) {
      return '复刻声音';
    }
    for (final item in voices) {
      if (item['id'] == selectedVoice) return '${item['name']}';
    }
    return selectedVoice;
  }

  Future<void> _chooseVoice() async {
    if (voices.isEmpty || realtime == null) return;
    final value = await showModalBottomSheet<String>(
      context: context,
      useSafeArea: true,
      builder: (sheetContext) => ListView(
        shrinkWrap: true,
        padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
        children: [
          const ListTile(
            leading: Icon(Icons.graphic_eq_rounded),
            title: Text('切换云端语音音色'),
            subtitle: Text('切换后从下一句回复开始生效'),
          ),
          if (profile?['clone_voice_id'] != null)
            ListTile(
              leading: Icon(
                profile!['clone_voice_id'] == selectedVoice
                    ? Icons.radio_button_checked_rounded
                    : Icons.radio_button_off_rounded,
              ),
              title: const Text('专属复刻声音'),
              subtitle: const Text('由已授权的声音样本创建'),
              onTap: () =>
                  Navigator.pop(sheetContext, '${profile!['clone_voice_id']}'),
            ),
          for (final item in voices)
            ListTile(
              leading: Icon(
                item['id'] == selectedVoice
                    ? Icons.radio_button_checked_rounded
                    : Icons.radio_button_off_rounded,
              ),
              title: Text('${item['name']}'),
              subtitle: const Text('千问 Audio 3.1 音色'),
              onTap: () => Navigator.pop(sheetContext, '${item['id']}'),
            ),
        ],
      ),
    );
    if (!mounted || value == null || value == selectedVoice) return;
    realtime!.setVoice(value);
    setState(() => selectedVoice = value);
  }

  Future<void> _openKeyboard() async {
    if (callId == null || realtime == null) return;
    input.clear();
    final value = await showModalBottomSheet<String>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (sheetContext) => Padding(
        padding: EdgeInsets.fromLTRB(
          20,
          20,
          20,
          MediaQuery.viewInsetsOf(sheetContext).bottom + 20,
        ),
        child: Row(
          children: [
            Expanded(
              child: TextField(
                controller: input,
                autofocus: true,
                maxLength: 500,
                maxLines: 3,
                minLines: 1,
                decoration: const InputDecoration(
                  labelText: '想对 TA 说什么',
                  border: OutlineInputBorder(),
                ),
              ),
            ),
            const SizedBox(width: 8),
            IconButton.filled(
              tooltip: '发送',
              onPressed: () => Navigator.pop(sheetContext, input.text.trim()),
              icon: const Icon(Icons.send_rounded),
            ),
          ],
        ),
      ),
    );
    if (mounted && value != null && value.isNotEmpty) {
      playbackGeneration++;
      await player.stop();
      await digitalHuman.cancel();
      await liveTalking?.interrupt();
      _stopSpeechAnimation();
      realtime!.sendText(value);
      _armTurnTimeout();
    }
  }

  void _showTranscript() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (sheetContext) => SizedBox(
        height: MediaQuery.sizeOf(sheetContext).height * 0.68,
        child: Column(
          children: [
            const ListTile(title: Text('本次实时通话文字')),
            Expanded(
              child: turns.isEmpty
                  ? const Center(child: Text('通话内容会自动显示在这里'))
                  : ListView.builder(
                      padding: const EdgeInsets.all(16),
                      itemCount: turns.length,
                      itemBuilder: (_, index) => Card(
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('我：${turns[index]['user_text']}'),
                              const SizedBox(height: 8),
                              Text(
                                '${profile?['name'] ?? '喵伴'}：'
                                '${turns[index]['reply_text']}',
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _end() async {
    if (ended) return;
    ended = true;
    ticker?.cancel();
    portraitRefresh?.cancel();
    expressionTimer?.cancel();
    speechTicker?.cancel();
    turnTimeout?.cancel();
    unawaited(faceVision.dispose());
    playbackGeneration++;
    try {
      await player.stop();
      await digitalHuman.cancel();
      await liveTalking?.dispose();
      await realtime?.close();
      if (callId != null) await service?.endCompanionCall(callId!);
      await ScreenAwake.setEnabled(false);
      await audioSession?.setActive(false);
    } finally {
      if (mounted) context.pop();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    ended = true;
    ticker?.cancel();
    portraitRefresh?.cancel();
    expressionTimer?.cancel();
    speechTicker?.cancel();
    turnTimeout?.cancel();
    unawaited(faceVision.dispose());
    realtimeSubscription?.cancel();
    liveTalkingRendererSubscription?.cancel();
    unawaited(liveTalking?.dispose());
    audioInterruptions?.cancel();
    unawaited(realtime?.close());
    digitalHuman.dispose();
    unawaited(player.dispose());
    unawaited(ScreenAwake.setEnabled(false));
    unawaited(audioSession?.setActive(false));
    unawaited(localAnimationSubscription?.cancel());
    localAvatarRuntime?.close();
    if (callId != null) unawaited(service?.endCompanionCall(callId!));
    input.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    const background = Color(0xFF07111F);
    final name = '${profile?['name'] ?? '喵伴'}';
    final clock =
        '${duration.inMinutes.toString().padLeft(2, '0')}:'
        '${duration.inSeconds.remainder(60).toString().padLeft(2, '0')}';
    final energy = callState == 'speaking' ? speechEnergy : inputEnergy;
    final latestReply = callState == 'thinking' && userCaption != null
        ? '你：$userCaption'
        : assistantCaption;
    return Scaffold(
      backgroundColor: background,
      body: Stack(
        fit: StackFit.expand,
        children: [
          SafeArea(
            child: LayoutBuilder(
              builder: (context, limits) {
                final compact = limits.maxHeight < 720;
                return Padding(
                  padding: EdgeInsets.fromLTRB(18, compact ? 2 : 10, 18, 16),
                  child: Column(
                    children: [
                      Row(
                        children: [
                          IconButton(
                            tooltip: '返回并挂断',
                            onPressed: _end,
                            icon: const Icon(
                              Icons.keyboard_arrow_down_rounded,
                              color: Colors.white,
                              size: 32,
                            ),
                          ),
                          const Expanded(
                            child: Text(
                              '实时 AI 陪伴通话',
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                color: Colors.white70,
                                fontSize: 15,
                              ),
                            ),
                          ),
                          IconButton(
                            tooltip: '本次通话文字',
                            onPressed: _showTranscript,
                            icon: const Icon(
                              Icons.chat_bubble_outline_rounded,
                              color: Colors.white,
                            ),
                          ),
                        ],
                      ),
                      Text(
                        name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: Colors.white,
                          fontSize: compact ? 25 : 30,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '$stateLabel  ·  $clock',
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          color: Color(0xFFC2D4E2),
                          fontSize: 14,
                        ),
                      ),
                      const SizedBox(height: 7),
                      ActionChip(
                        avatar: const Icon(Icons.graphic_eq_rounded, size: 18),
                        label: Text('当前声音 · $currentVoiceName'),
                        onPressed: realtime == null ? null : _chooseVoice,
                        backgroundColor: const Color(0xFF142638),
                        side: const BorderSide(color: Color(0x4459DCD2)),
                        labelStyle: const TextStyle(color: Color(0xFFD8F6F2)),
                      ),
                      if (error != null)
                        Padding(
                          padding: const EdgeInsets.only(top: 7),
                          child: Text(
                            error!,
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            textAlign: TextAlign.center,
                            style: const TextStyle(color: Color(0xFFFFB5A9)),
                          ),
                        ),
                      Padding(
                        padding: const EdgeInsets.only(top: 2),
                        child: ActionChip(
                          avatar: Icon(
                            faceVisionEnabled
                                ? Icons.face_retouching_natural_rounded
                                : Icons.videocam_off_outlined,
                            size: 17,
                          ),
                          label: Text(faceStatus),
                          onPressed: _toggleFaceVision,
                          backgroundColor: const Color(0xFF142638),
                          side: const BorderSide(color: Color(0x4459DCD2)),
                          labelStyle: const TextStyle(
                            color: Color(0xFFD8F6F2),
                            fontSize: 11,
                          ),
                        ),
                      ),
                      Expanded(
                        child: Column(
                          children: [
                            Expanded(
                              child: Padding(
                                padding: const EdgeInsets.symmetric(
                                  vertical: 4,
                                ),
                                child: ClipRRect(
                                  borderRadius: BorderRadius.circular(28),
                                  child: profile != null && service != null
                                      ? (widget.profileId != 'miaoban' &&
                                                (profile!['has_photo'] == true ||
                                                    profile!['has_source_video'] ==
                                                        true))
                                            ? DigitalHumanCallView(
                                                controller: digitalHuman,
                                                service: service!,
                                                profile: profile!,
                                                callState: callState,
                                                emotion: emotion,
                                                speechEnergy: energy,
                                                liveTalkingRenderer:
                                                    liveTalkingRenderer,
                                              )
                                            : VerdureCallCarrier(
                                                service: service!,
                                                profile: profile!,
                                                callState: callState,
                                                emotion: emotion,
                                                speechEnergy: energy,
                                              )
                                      : const Center(
                                          child: CircularProgressIndicator(
                                            color: Color(0xFF79E7DD),
                                          ),
                                        ),
                                ),
                              ),
                            ),
                            if (latestReply != null)
                              Padding(
                                padding: const EdgeInsets.fromLTRB(
                                  18,
                                  8,
                                  18,
                                  2,
                                ),
                                child: DecoratedBox(
                                  decoration: BoxDecoration(
                                    color: const Color(0xD9142434),
                                    borderRadius: BorderRadius.circular(16),
                                    border: Border.all(
                                      color: const Color(0x5557D9D0),
                                    ),
                                  ),
                                  child: Padding(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: 14,
                                      vertical: 9,
                                    ),
                                    child: Text(
                                      latestReply,
                                      maxLines: 2,
                                      overflow: TextOverflow.ellipsis,
                                      textAlign: TextAlign.center,
                                      style: const TextStyle(
                                        color: Colors.white,
                                        fontSize: 13,
                                        height: 1.3,
                                      ),
                                    ),
                                  ),
                                ),
                              ),
                          ],
                        ),
                      ),
                      Text(
                        muted
                            ? '麦克风已关闭'
                            : callState == 'speaking'
                            ? '直接开口即可打断当前回复'
                            : '无需按住按钮，系统会自动识别你说完了',
                        style: const TextStyle(
                          color: Color(0xFF9FB5C4),
                          fontSize: 12,
                        ),
                      ),
                      SizedBox(height: compact ? 10 : 18),
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                        children: [
                          _RealtimeCallControl(
                            label: muted ? '取消静音' : '静音',
                            icon: muted
                                ? Icons.mic_off_rounded
                                : Icons.mic_rounded,
                            onPressed: realtime == null ? null : _toggleMute,
                            color: muted
                                ? const Color(0xFFE8EDF1)
                                : const Color(0xFF24374B),
                            foreground: muted ? background : Colors.white,
                          ),
                          _RealtimeCallControl(
                            label: '文字',
                            icon: Icons.keyboard_rounded,
                            onPressed: realtime == null ? null : _openKeyboard,
                            color: const Color(0xFF24374B),
                          ),
                          _RealtimeCallControl(
                            label: '挂断',
                            icon: Icons.call_end_rounded,
                            onPressed: _end,
                            color: const Color(0xFFE64B59),
                            emphasized: true,
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      const Text(
                        'AI 生成的声音与形象 · 非真人接听',
                        style: TextStyle(
                          color: Color(0xFF758B9A),
                          fontSize: 11,
                        ),
                      ),
                    ],
                  ),
                );
              },
            ),
          ),
          if (faceVisionEnabled && faceVision.controller != null)
            Positioned(
              left: miniCameraPosition.dx,
              top: miniCameraPosition.dy,
              child: GestureDetector(
                onPanUpdate: (details) =>
                    _moveMiniCamera(details.delta, MediaQuery.sizeOf(context)),
                child: SizedBox(
                  width: 96,
                  height: 132,
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(18),
                    child: DecoratedBox(
                      decoration: const BoxDecoration(color: Color(0xFF142638)),
                      child: Builder(
                        builder: (context) {
                          final camera = faceVision.controller;
                          if (camera == null || !camera.value.isInitialized) {
                            return const Center(
                              child: Icon(
                                Icons.videocam_off_rounded,
                                color: Colors.white70,
                              ),
                            );
                          }
                          try {
                            return camera.buildPreview();
                          } catch (_) {
                            return const Center(
                              child: Icon(
                                Icons.videocam_off_rounded,
                                color: Colors.white70,
                              ),
                            );
                          }
                        },
                      ),
                    ),
                  ),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

class _RealtimeCallControl extends StatelessWidget {
  final String label;
  final IconData icon;
  final VoidCallback? onPressed;
  final Color color;
  final Color foreground;
  final bool emphasized;
  const _RealtimeCallControl({
    required this.label,
    required this.icon,
    required this.onPressed,
    required this.color,
    this.foreground = Colors.white,
    this.emphasized = false,
  });

  @override
  Widget build(BuildContext context) => Column(
    children: [
      InkWell(
        onTap: onPressed,
        customBorder: const CircleBorder(),
        child: Opacity(
          opacity: onPressed == null ? .4 : 1,
          child: CircleAvatar(
            radius: emphasized ? 33 : 29,
            backgroundColor: color,
            child: Icon(icon, color: foreground, size: emphasized ? 31 : 27),
          ),
        ),
      ),
      const SizedBox(height: 7),
      Text(label, style: const TextStyle(color: Colors.white, fontSize: 13)),
    ],
  );
}
