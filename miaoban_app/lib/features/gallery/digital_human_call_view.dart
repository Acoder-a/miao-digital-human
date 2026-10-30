import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';

import '../../services/backend_service.dart';
import '../../services/digital_human_controller.dart';

/// 通话数字人舞台。显示服务端生成的连续帧；推理不可用时回退到人物照片。
class DigitalHumanCallView extends StatefulWidget {
  final DigitalHumanController controller;
  final BackendService service;
  final Map<String, dynamic> profile;
  final String callState;
  final String emotion;
  final double speechEnergy;
  final RTCVideoRenderer? liveTalkingRenderer;

  const DigitalHumanCallView({
    super.key,
    required this.controller,
    required this.service,
    required this.profile,
    required this.callState,
    required this.emotion,
    required this.speechEnergy,
    this.liveTalkingRenderer,
  });

  @override
  State<DigitalHumanCallView> createState() => _DigitalHumanCallViewState();
}

class _DigitalHumanCallViewState extends State<DigitalHumanCallView> {
  late Future<Uint8List> portrait;
  String appliedEmotion = '';

  bool get speaking => widget.callState == 'speaking';

  /// 情绪变化交给原生引擎；引擎未就绪时稍后重试，避免丢失最后一次切换。
  void syncEmotion() {
    if (!widget.controller.ready) return;
    if (appliedEmotion == widget.emotion) return;
    appliedEmotion = widget.emotion;
    unawaited(widget.controller.setEmotion(widget.emotion));
  }

  @override
  void initState() {
    super.initState();
    portrait = _loadPortrait();
    widget.controller.addListener(refresh);
  }

  Future<Uint8List> _loadPortrait() async {
    final bytes = await widget.service.companionAvatar(
      '${widget.profile['id']}',
    );
    return bytes;
  }

  void refresh() {
    syncEmotion();
    if (mounted) setState(() {});
  }

  @override
  void didUpdateWidget(covariant DigitalHumanCallView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.emotion != widget.emotion) {
      appliedEmotion = '';
      // 情绪变化时立即下发，不能等 controller 通知，否则多数切换会丢失。
      syncEmotion();
    }
    if (oldWidget.profile['id'] != widget.profile['id'] ||
        oldWidget.service != widget.service) {
      portrait = _loadPortrait();
    }
    if (oldWidget.controller != widget.controller) {
      oldWidget.controller.removeListener(refresh);
      widget.controller.addListener(refresh);
    }
  }

  @override
  void dispose() {
    widget.controller.removeListener(refresh);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final serverFrame = widget.controller.serverFrame;
    return DecoratedBox(
      decoration: const BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topCenter,
          end: Alignment.bottomCenter,
          colors: [Color(0xff101a2b), Color(0xff243950), Color(0xff111827)],
        ),
      ),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 430, maxHeight: 590),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 20),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(30),
              child: Stack(
                fit: StackFit.expand,
                children: [
                  if (widget.liveTalkingRenderer != null)
                    RTCVideoView(
                      widget.liveTalkingRenderer!,
                      objectFit:
                          RTCVideoViewObjectFit.RTCVideoViewObjectFitContain,
                      mirror: false,
                    )
                  else if (serverFrame != null)
                    Image.memory(
                      serverFrame,
                      fit: BoxFit.contain,
                      gaplessPlayback: true,
                      filterQuality: FilterQuality.high,
                    )
                  else if (Platform.isAndroid && widget.controller.available)
                    AndroidView(
                      viewType: 'cn.miaoban/digital_human',
                      creationParams: {'profileId': '${widget.profile['id']}'},
                      creationParamsCodec: const StandardMessageCodec(),
                      onPlatformViewCreated: widget.controller.attach,
                    )
                  else
                    FutureBuilder<Uint8List>(
                      future: portrait,
                      builder: (_, state) => state.hasData
                          ? Image.memory(
                              state.data!,
                              fit: BoxFit.contain,
                              filterQuality: FilterQuality.high,
                            )
                          : ColoredBox(
                              color: const Color(0xff31465c),
                              child: Center(
                                child: state.hasError
                                    ? const Text(
                                        '人物画面暂不可用',
                                        style: TextStyle(color: Colors.white70),
                                      )
                                    : const CircularProgressIndicator(
                                        color: Colors.white70,
                                      ),
                              ),
                            ),
                    ),
                  const IgnorePointer(
                    child: DecoratedBox(
                      decoration: BoxDecoration(
                        gradient: LinearGradient(
                          begin: Alignment.topCenter,
                          end: Alignment.bottomCenter,
                          colors: [
                            Color(0x3907111f),
                            Color(0x0007111f),
                            Color(0x8c07111f),
                          ],
                          stops: [0, .58, 1],
                        ),
                      ),
                    ),
                  ),
                  if (!widget.controller.available &&
                      widget.controller.downloadProgress > 0)
                    Positioned(
                      left: 20,
                      right: 20,
                      bottom: 58,
                      child: LinearProgressIndicator(
                        value: widget.controller.downloadProgress,
                        color: const Color(0xff83e6da),
                        backgroundColor: Colors.white24,
                      ),
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
