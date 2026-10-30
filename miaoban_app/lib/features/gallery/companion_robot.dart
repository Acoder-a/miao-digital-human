import 'dart:math' as math;
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../services/backend_service.dart';

/// 实时陪伴通话使用的通用形象舞台。
///
/// 内置喵伴只在载体原有屏幕上显示透明动态五官；自定义形象则展示完整生成图，
/// 并对整张图施加动作和周边特效。
class CompanionCarrier extends StatefulWidget {
  final BackendService service;
  final Map<String, dynamic> profile;
  final String callState;
  final String emotion;
  final double speechEnergy;

  const CompanionCarrier({
    super.key,
    required this.service,
    required this.profile,
    required this.callState,
    required this.emotion,
    required this.speechEnergy,
  });

  @override
  State<CompanionCarrier> createState() => _CompanionCarrierState();
}

class _CompanionCarrierState extends State<CompanionCarrier>
    with SingleTickerProviderStateMixin {
  late final AnimationController motion = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 2200),
  )..repeat();
  Future<Uint8List>? portrait;
  Future<Uint8List>? talkingPortrait;

  bool get isMiaoban => widget.profile['id'] == 'miaoban';

  bool get hasPortrait =>
      !isMiaoban &&
      (widget.profile['has_photo'] == true ||
          widget.profile['avatar_state'] == 'ready');

  @override
  void initState() {
    super.initState();
    _loadPortrait();
  }

  @override
  void didUpdateWidget(covariant CompanionCarrier oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.profile['id'] != widget.profile['id'] ||
        oldWidget.profile['avatar_state'] != widget.profile['avatar_state'] ||
        oldWidget.profile['mouth_ready'] != widget.profile['mouth_ready'] ||
        oldWidget.service != widget.service) {
      _loadPortrait();
    }
  }

  void _loadPortrait() {
    portrait = hasPortrait
        ? widget.service.companionAvatar('${widget.profile['id']}')
        : null;
    talkingPortrait = hasPortrait && widget.profile['mouth_ready'] == true
        ? widget.service.companionAvatar(
            '${widget.profile['id']}',
            talking: true,
          )
        : null;
  }

  String get emoteAsset {
    final value = widget.emotion;
    return switch (value) {
      'happy' => 'assets/emotes/laugh.gif',
      'comfort' => 'assets/emotes/smile.gif',
      'sad' => 'assets/emotes/sad.gif',
      'surprised' => 'assets/emotes/shocked.gif',
      'sleepy' => 'assets/emotes/yawn.gif',
      'serious' => 'assets/emotes/investigate.gif',
      'embarrassed' => 'assets/emotes/shy.gif',
      'angry' => 'assets/emotes/angry.gif',
      'thinking' => 'assets/emotes/ponder.gif',
      'speaking' => 'assets/emotes/confident.gif',
      'smile' || 'listening' => 'assets/emotes/smile.gif',
      _
          when widget.callState == 'thinking' ||
              widget.callState == 'synthesizing' =>
        'assets/emotes/ponder.gif',
      _ when widget.callState == 'speaking' => 'assets/emotes/confident.gif',
      _ => 'assets/emotes/smile.gif',
    };
  }

  @override
  void dispose() {
    motion.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: motion,
    builder: (context, child) {
      final phase = motion.value * math.pi * 2;
      final speaking = widget.callState == 'speaking';
      final thinking =
          widget.callState == 'thinking' || widget.callState == 'synthesizing';
      final energy = widget.speechEnergy.clamp(0.0, 1.0);
      final emotion = widget.emotion;
      final happy = emotion == 'happy';
      final sleepy = emotion == 'sleepy';
      final sad = emotion == 'sad';
      final angry = emotion == 'angry';
      final comfort = emotion == 'comfort';
      final listening = widget.callState == 'listening';
      final waving =
          happy &&
          (widget.callState == 'synthesizing' ||
              widget.callState == 'speaking');
      final waveFrame = waving && math.sin(phase * 2.4) > -.05;
      final bob =
          math.sin(phase) *
          (happy
              ? 7.0
              : speaking
              ? 3.5 + energy * 5.0
              : sleepy
              ? 1.4
              : listening
              ? 5.2
              : 4.2);
      final postureY = sad
          ? 7.0
          : sleepy
          ? 5.0
          : 0.0;
      final horizontal = angry
          ? math.sin(phase * 7) * 3.5
          : comfort
          ? math.sin(phase * .55) * 1.5
          : 0.0;
      final breathe =
          1 +
          math.sin(phase) * (sleepy ? .009 : .019) +
          energy * .034 +
          (emotion == 'surprised' ? math.sin(phase * 2).abs() * .014 : 0);
      final tilt = thinking
          ? math.sin(phase * .72) * .032
          : listening
          ? math.sin(phase * .45) * .022
          : sleepy
          ? math.sin(phase * .35) * .020
          : waving
          ? math.sin(phase * 1.3) * .018
          : 0.0;
      final squash = speaking
          ? math.sin(phase * 2.2) * (.008 + energy * .018)
          : 0.0;
      return Stack(
        fit: StackFit.expand,
        alignment: Alignment.center,
        children: [
          _EmotionAura(phase: phase, emotion: widget.emotion, energy: energy),
          Transform.translate(
            offset: Offset(horizontal, bob + postureY),
            child: Transform.rotate(
              angle: tilt,
              child: Transform.scale(
                scaleX: breathe * .83 + squash,
                scaleY: breathe * .83 - squash,
                child: _UniversalCarrier(
                  waving: waveFrame,
                  child: isMiaoban
                      ? _MiaobanEmote(asset: emoteAsset)
                      : _CustomIpPortrait(
                          portrait: portrait,
                          talkingPortrait: talkingPortrait,
                          speechEnergy: energy,
                          hasPortrait: hasPortrait,
                          name: '${widget.profile['name'] ?? '陪伴形象'}',
                        ),
                ),
              ),
            ),
          ),
        ],
      );
    },
  );
}

class _UniversalCarrier extends StatelessWidget {
  final Widget child;
  final bool waving;
  const _UniversalCarrier({required this.child, required this.waving});

  @override
  Widget build(BuildContext context) => Center(
    child: AspectRatio(
      aspectRatio: 1067 / 1474,
      child: LayoutBuilder(
        builder: (context, limits) {
          final width = limits.maxWidth;
          final height = limits.maxHeight;
          return Stack(
            children: [
              Positioned.fill(
                child: AnimatedSwitcher(
                  duration: const Duration(milliseconds: 180),
                  child: Image.asset(
                    waving
                        ? 'assets/carrier/miaoban_universal_carrier_wave_v2.png'
                        : 'assets/carrier/miaoban_universal_carrier_v2.png',
                    key: ValueKey(waving),
                    fit: BoxFit.fill,
                    filterQuality: FilterQuality.high,
                  ),
                ),
              ),
              Positioned(
                left: width * .205,
                top: height * .216,
                width: width * .598,
                height: height * .286,
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(width * .105),
                  child: Padding(
                    padding: EdgeInsets.symmetric(
                      horizontal: width * .018,
                      vertical: height * .008,
                    ),
                    child: child,
                  ),
                ),
              ),
            ],
          );
        },
      ),
    ),
  );
}

class _MiaobanEmote extends StatelessWidget {
  final String asset;
  const _MiaobanEmote({required this.asset});

  @override
  Widget build(BuildContext context) {
    final faceAsset = asset
        .replaceFirst('assets/emotes/', 'assets/emotes_transparent/')
        .replaceFirst('.gif', '.webp');
    return Center(
      child: FractionallySizedBox(
        widthFactor: .72,
        heightFactor: .68,
        child: Image.asset(
          faceAsset,
          fit: BoxFit.contain,
          gaplessPlayback: true,
          filterQuality: FilterQuality.high,
        ),
      ),
    );
  }
}

class _CustomIpPortrait extends StatelessWidget {
  final Future<Uint8List>? portrait;
  final Future<Uint8List>? talkingPortrait;
  final double speechEnergy;
  final bool hasPortrait;
  final String name;

  const _CustomIpPortrait({
    required this.portrait,
    required this.talkingPortrait,
    required this.speechEnergy,
    required this.hasPortrait,
    required this.name,
  });

  @override
  Widget build(BuildContext context) {
    if (!hasPortrait || portrait == null) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(
              Icons.auto_awesome_rounded,
              color: Color(0xFF7CE8DD),
              size: 54,
            ),
            const SizedBox(height: 12),
            Text(
              '正在准备$name',
              style: const TextStyle(color: Color(0xFFD9E8EF), fontSize: 15),
            ),
          ],
        ),
      );
    }
    return FutureBuilder<Uint8List>(
      future: portrait,
      builder: (context, snapshot) {
        if (snapshot.hasError) {
          return const Center(
            child: Text(
              '形象加载失败，稍后会自动重试',
              style: TextStyle(color: Color(0xFFD9E8EF)),
            ),
          );
        }
        if (!snapshot.hasData) {
          return const Center(
            child: CircularProgressIndicator(color: Color(0xFF79E7DD)),
          );
        }
        final base = Image.memory(
          snapshot.data!,
          fit: BoxFit.contain,
          gaplessPlayback: true,
          filterQuality: FilterQuality.high,
          semanticLabel: '$name的完整IP形象',
        );
        if (talkingPortrait == null) return Center(child: base);
        return FutureBuilder<Uint8List>(
          future: talkingPortrait,
          builder: (context, talking) {
            if (!talking.hasData) return Center(child: base);
            return Stack(
              fit: StackFit.expand,
              children: [
                base,
                IgnorePointer(
                  child: AnimatedOpacity(
                    duration: const Duration(milliseconds: 75),
                    opacity: (speechEnergy * 2.5).clamp(0.0, 1.0),
                    child: ClipPath(
                      clipper: _MouthRegionClipper(),
                      child: Image.memory(
                        talking.data!,
                        fit: BoxFit.contain,
                        gaplessPlayback: true,
                        filterQuality: FilterQuality.high,
                      ),
                    ),
                  ),
                ),
              ],
            );
          },
        );
      },
    );
  }
}

class _MouthRegionClipper extends CustomClipper<Path> {
  @override
  Path getClip(Size size) => Path()
    ..addOval(
      Rect.fromCenter(
        center: Offset(size.width * .50, size.height * .67),
        width: size.width * .42,
        height: size.height * .25,
      ),
    );

  @override
  bool shouldReclip(covariant CustomClipper<Path> oldClipper) => false;
}

class _EmotionAura extends StatelessWidget {
  final double phase;
  final String emotion;
  final double energy;

  const _EmotionAura({
    required this.phase,
    required this.emotion,
    required this.energy,
  });

  @override
  Widget build(BuildContext context) {
    final (icon, color) = switch (emotion) {
      'happy' => (Icons.auto_awesome_rounded, const Color(0xFFFFD66E)),
      'comfort' => (Icons.favorite_rounded, const Color(0xFFFF8FA8)),
      'sad' => (Icons.water_drop_rounded, const Color(0xFF79BAFF)),
      'surprised' => (Icons.priority_high_rounded, const Color(0xFFFFE080)),
      'sleepy' => (Icons.bedtime_rounded, const Color(0xFFB8B4FF)),
      'serious' => (Icons.bolt_rounded, const Color(0xFF7CE8DD)),
      'embarrassed' => (Icons.favorite_border_rounded, const Color(0xFFFFA3B4)),
      _ => (Icons.circle, const Color(0xFF66E8CF)),
    };
    final visible = !{
      'idle',
      'listening',
      'thinking',
      'speaking',
    }.contains(emotion);
    return IgnorePointer(
      child: Stack(
        children: [
          Align(
            alignment: Alignment.center,
            child: Container(
              width: 270 + energy * 28,
              height: 270 + energy * 28,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                gradient: RadialGradient(
                  colors: [
                    color.withValues(alpha: .13 + energy * .10),
                    color.withValues(alpha: 0),
                  ],
                ),
              ),
            ),
          ),
          if (visible) ...[
            Positioned(
              left: 24 + math.sin(phase) * 7,
              top: 70 + math.cos(phase) * 10,
              child: Icon(icon, color: color.withValues(alpha: .82), size: 25),
            ),
            Positioned(
              right: 30 + math.cos(phase) * 8,
              top: 128 + math.sin(phase) * 12,
              child: Icon(icon, color: color.withValues(alpha: .65), size: 19),
            ),
            Positioned(
              right: 52 + math.sin(phase) * 5,
              bottom: 74 + math.cos(phase) * 9,
              child: Icon(icon, color: color.withValues(alpha: .48), size: 15),
            ),
          ],
        ],
      ),
    );
  }
}
