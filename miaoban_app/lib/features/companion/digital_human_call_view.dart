import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:flutter_webrtc/flutter_webrtc.dart';

import '../../services/api/backend_service.dart';

/// LiveTalking video is the only animated digital-human renderer.
/// When inference is unavailable, show the saved portrait and a clear status.
class DigitalHumanCallView extends StatefulWidget {
  final BackendService service;
  final Map<String, dynamic> profile;
  final RTCVideoRenderer? liveTalkingRenderer;
  final String? error;
  final bool connecting;

  const DigitalHumanCallView({
    super.key,
    required this.service,
    required this.profile,
    this.liveTalkingRenderer,
    this.error,
    this.connecting = false,
  });

  @override
  State<DigitalHumanCallView> createState() => _DigitalHumanCallViewState();
}

class _DigitalHumanCallViewState extends State<DigitalHumanCallView> {
  late Future<Uint8List?> portrait;

  @override
  void initState() {
    super.initState();
    portrait = _loadPortrait();
  }

  Future<Uint8List?> _loadPortrait() async {
    try {
      return await widget.service.companionAvatar('${widget.profile['id']}');
    } catch (_) {
      return null;
    }
  }

  @override
  void didUpdateWidget(covariant DigitalHumanCallView oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.profile['id'] != widget.profile['id'] ||
        oldWidget.service != widget.service) {
      portrait = _loadPortrait();
    }
  }

  @override
  Widget build(BuildContext context) {
    final renderer = widget.liveTalkingRenderer;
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
                  if (renderer != null)
                    RTCVideoView(
                      renderer,
                      objectFit:
                          RTCVideoViewObjectFit.RTCVideoViewObjectFitContain,
                      mirror: false,
                    )
                  else
                    FutureBuilder<Uint8List?>(
                      future: portrait,
                      builder: (_, state) => state.data != null
                          ? Image.memory(
                              state.data!,
                              fit: BoxFit.contain,
                              gaplessPlayback: true,
                              filterQuality: FilterQuality.high,
                            )
                          : const ColoredBox(
                              color: Color(0xff172536),
                              child: Center(
                                child: Icon(
                                  Icons.person_outline_rounded,
                                  color: Colors.white54,
                                  size: 92,
                                ),
                              ),
                            ),
                    ),
                  if (renderer == null && !widget.connecting)
                    Positioned(
                      left: 16,
                      right: 16,
                      bottom: 16,
                      child: DecoratedBox(
                        decoration: BoxDecoration(
                          color: const Color(0xdd07111f),
                          borderRadius: BorderRadius.circular(14),
                        ),
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Text(
                            widget.error ?? '实时数字人暂不可用 · 当前显示静态封面',
                            textAlign: TextAlign.center,
                            maxLines: 3,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(color: Colors.white),
                          ),
                        ),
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
