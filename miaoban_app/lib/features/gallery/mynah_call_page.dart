import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../services/mynah_config.dart';
import '../../services/mynah_service.dart';

/// 基于 Mynah 的实时数字人通话页。
///
/// 替代原先端侧 NanoAvatar 方案：App 作为 WebRTC 客户端连接 Mynah 服务端，
/// 上传麦克风音频、接收口型同步的视频与音频，并呈现字幕与表情/手势状态。
/// 这是“上传自己的视频 → 拥有自己的口型/动作/表情”的服务端实现路径。
class MynahCallPage extends StatefulWidget {
  final String profileId;
  final String name;
  final String? endpointOverride;

  const MynahCallPage({
    super.key,
    required this.profileId,
    this.name = '数字人',
    this.endpointOverride,
  });

  @override
  State<MynahCallPage> createState() => _MynahCallPageState();
}

class _MynahCallPageState extends State<MynahCallPage> {
  MynahClient? _client;
  MynahConnectionState _state = MynahConnectionState.idle;
  MynahAvatarState _avatarState = MynahAvatarState.idle;
  String _assistant = '';
  String _user = '';
  String? _error;
  bool _profileChannelConfigured = false;
  bool _ended = false;
  DateTime? _startedAt;
  Duration _duration = Duration.zero;
  Timer? _ticker;
  RTCVideoRenderer? _renderer;

  @override
  void initState() {
    super.initState();
    unawaited(_startClient());
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted && _startedAt != null) {
        setState(() => _duration = DateTime.now().difference(_startedAt!));
      }
    });
  }

  Future<void> _startClient() async {
    final prefs = await SharedPreferences.getInstance();
    final endpoint = MynahConfig.endpointOf(
      widget.endpointOverride ?? prefs.getString('mynah_endpoint'),
    );
    final template = prefs.getString('mynah_channel_template')?.trim() ?? '';
    final slug = template.isEmpty
        ? null
        : template.replaceAll('{profileId}', widget.profileId);
    final token = prefs.getString('mynah_channel_token')?.trim();
    if (!mounted) return;
    if (endpoint.isEmpty) {
      setState(() {
        _state = MynahConnectionState.failed;
        _error = '请先到「形象 → 设备与设置」填写运行 Mynah 的电脑地址';
      });
      return;
    }
    setState(() => _profileChannelConfigured = slug != null && slug.isNotEmpty);
    final client = MynahClient(
      endpoint: endpoint,
      slug: slug,
      token: token?.isEmpty == true ? null : token,
      wantMic: MynahConfig.defaultMic,
    );
    _client = client;
    client.onState.listen(_onState);
    client.onAvatarState.listen(_onAvatarState);
    client.onSubtitle.listen((text) {
      if (mounted) setState(() => _assistant = text);
    });
    client.onUser.listen((text) {
      if (mounted) setState(() => _user = text);
    });
    client.onRenderer.listen((renderer) {
      if (mounted) setState(() => _renderer = renderer);
    });
    await client.connect();
  }

  void _onState(MynahConnectionState state) {
    if (!mounted) return;
    setState(() => _state = state);
    if (state == MynahConnectionState.connected && _startedAt == null) {
      _startedAt = DateTime.now();
    }
    if (state == MynahConnectionState.failed) {
      setState(
        () => _error = (_client?.errorMessage ?? '').isEmpty
            ? '无法连接数字人服务，请确认 Mynah 服务端已启动'
            : _client!.errorMessage,
      );
    }
  }

  void _onAvatarState(MynahAvatarState state) {
    if (!mounted) return;
    setState(() => _avatarState = state);
    if (state == MynahAvatarState.speaking && _startedAt == null) {
      _startedAt = DateTime.now();
    }
  }

  String get stateLabel => switch (_state) {
    MynahConnectionState.connecting => '正在接通数字人…',
    MynahConnectionState.connected => switch (_avatarState) {
      MynahAvatarState.listening => '正在聆听，可直接说话',
      MynahAvatarState.thinking => '正在理解你的话…',
      MynahAvatarState.speaking => '正在回应，可随时打断',
      _ => '已连接',
    },
    MynahConnectionState.failed => '连接失败',
    MynahConnectionState.disconnected => '连接已断开',
    _ => '准备中',
  };

  Future<void> _end() async {
    if (_ended) return;
    _ended = true;
    _ticker?.cancel();
    _client?.dispose();
    if (mounted) context.pop();
  }

  @override
  void dispose() {
    _ended = true;
    _ticker?.cancel();
    _client?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final clock =
        '${_duration.inMinutes.toString().padLeft(2, '0')}:'
        '${(_duration.inSeconds % 60).toString().padLeft(2, '0')}';
    final renderer = _renderer;
    return Scaffold(
      backgroundColor: const Color(0xFF07111F),
      body: Stack(
        fit: StackFit.expand,
        children: [
          if (renderer != null)
            Positioned.fill(
              child: RTCVideoView(
                renderer,
                objectFit: RTCVideoViewObjectFit.RTCVideoViewObjectFitCover,
              ),
            )
          else
            Container(
              decoration: const BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [Color(0xff101a2b), Color(0xff243950)],
                ),
              ),
              child: Center(
                child: _state == MynahConnectionState.failed
                    ? const Icon(
                        Icons.cloud_off_rounded,
                        color: Colors.white38,
                        size: 64,
                      )
                    : const CircularProgressIndicator(color: Color(0xFF79E7DD)),
              ),
            ),
          const IgnorePointer(
            child: DecoratedBox(
              decoration: BoxDecoration(
                gradient: LinearGradient(
                  begin: Alignment.topCenter,
                  end: Alignment.bottomCenter,
                  colors: [
                    Color(0xF207111F),
                    Color(0x0007111F),
                    Color(0xF207111F),
                  ],
                  stops: [0, .5, 1],
                ),
              ),
            ),
          ),
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(18, 10, 18, 16),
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
                      Expanded(
                        child: Text(
                          '实时数字人 · ${widget.name}',
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                            color: Colors.white70,
                            fontSize: 15,
                          ),
                        ),
                      ),
                      const SizedBox(width: 48),
                    ],
                  ),
                  Text(
                    widget.name,
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 30,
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
                  if (!_profileChannelConfigured)
                    const Padding(
                      padding: EdgeInsets.only(top: 8),
                      child: Text(
                        '尚未配置此人物的 Mynah 频道，将连接服务器当前默认形象。请在「设备与设置」填写频道名模板，并在电脑端发布对应频道。',
                        textAlign: TextAlign.center,
                        maxLines: 3,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: Color(0xFFFFD18A),
                          fontSize: 12,
                          height: 1.3,
                        ),
                      ),
                    ),
                  if (_error != null)
                    Padding(
                      padding: const EdgeInsets.only(top: 7),
                      child: Text(
                        _error!,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.center,
                        style: const TextStyle(color: Color(0xFFFFB5A9)),
                      ),
                    ),
                  const Spacer(),
                  if (_user.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: Text(
                        '我：$_user',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          color: Color(0xFF9FB5C4),
                          fontSize: 13,
                        ),
                      ),
                    ),
                  if (_assistant.isNotEmpty)
                    Container(
                      margin: const EdgeInsets.only(bottom: 8),
                      padding: const EdgeInsets.symmetric(
                        horizontal: 14,
                        vertical: 9,
                      ),
                      decoration: BoxDecoration(
                        color: const Color(0xD9142434),
                        borderRadius: BorderRadius.circular(16),
                        border: Border.all(color: const Color(0x5557D9D0)),
                      ),
                      child: Text(
                        _assistant,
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
                  Text(
                    _state != MynahConnectionState.connected
                        ? '正在建立连接…'
                        : '直接开口即可打断当前回复',
                    style: const TextStyle(
                      color: Color(0xFF9FB5C4),
                      fontSize: 12,
                    ),
                  ),
                  const SizedBox(height: 12),
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceEvenly,
                    children: [
                      _MynahControl(
                        label: _client?.micOn == true ? '静音' : '取消静音',
                        icon: _client?.micOn == true
                            ? Icons.mic_rounded
                            : Icons.mic_off_rounded,
                        onPressed: _state == MynahConnectionState.connected
                            ? () {
                                _client?.toggleMic();
                                if (mounted) setState(() {});
                              }
                            : null,
                        color: _client?.micOn == true
                            ? const Color(0xFF24374B)
                            : const Color(0xFFE8EDF1),
                        foreground: _client?.micOn == true
                            ? Colors.white
                            : const Color(0xFF07111F),
                      ),
                      _MynahControl(
                        label: '文字',
                        icon: Icons.keyboard_rounded,
                        onPressed: _state == MynahConnectionState.connected
                            ? _openKeyboard
                            : null,
                        color: const Color(0xFF24374B),
                      ),
                      _MynahControl(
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
                    style: TextStyle(color: Color(0xFF758B9A), fontSize: 11),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _openKeyboard() async {
    final controller = TextEditingController();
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
                controller: controller,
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
              onPressed: () =>
                  Navigator.pop(sheetContext, controller.text.trim()),
              icon: const Icon(Icons.send_rounded),
            ),
          ],
        ),
      ),
    );
    if (mounted && value != null && value.isNotEmpty) {
      unawaited(_client?.ask(value) ?? Future<void>.value());
    }
  }
}

class _MynahControl extends StatelessWidget {
  final String label;
  final IconData icon;
  final VoidCallback? onPressed;
  final Color color;
  final Color foreground;
  final bool emphasized;

  const _MynahControl({
    required this.label,
    required this.icon,
    required this.onPressed,
    this.color = const Color(0xFF24374B),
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
