import 'dart:math' as math;

import 'package:flutter/material.dart';

/// 冷启动时展示的欢迎页；本地存储、通知和会话在此期间加载。
/// 内置 GIF 保持喵伴原始表情素材，不在此处修改。
class StartupSplashPage extends StatefulWidget {
  final Object? error;
  final VoidCallback? onRetry;

  const StartupSplashPage({super.key, this.error, this.onRetry});

  @override
  State<StartupSplashPage> createState() => _StartupSplashPageState();
}

class _StartupSplashPageState extends State<StartupSplashPage>
    with SingleTickerProviderStateMixin {
  late final AnimationController motion = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 3200),
  )..repeat();

  static const faces = <_FacePoint>[
    _FacePoint('angry.gif', .12, .12, 48),
    _FacePoint('shocked.gif', .42, .10, 45),
    _FacePoint('laugh.gif', .86, .12, 49),
    _FacePoint('sigh.gif', .28, .31, 43),
    _FacePoint('confident.gif', .58, .31, 45),
    _FacePoint('ponder.gif', .13, .54, 44),
    _FacePoint('smile.gif', .48, .53, 57),
    _FacePoint('question.gif', .79, .52, 44),
    _FacePoint('leisure.gif', .26, .77, 44),
    _FacePoint('shy.gif', .61, .76, 43),
    _FacePoint('yummy.gif', .88, .83, 45),
  ];

  @override
  void dispose() {
    motion.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final failed = widget.error != null;
    return Scaffold(
      backgroundColor: const Color(0xfffffbf6),
      body: Stack(
        children: [
          const Positioned(
            top: -120,
            right: -90,
            child: _SoftOrb(size: 280, color: Color(0xffffdccf)),
          ),
          const Positioned(
            bottom: -105,
            left: -100,
            child: _SoftOrb(size: 260, color: Color(0xffdbeef2)),
          ),
          SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 480),
                child: SingleChildScrollView(
                  padding: const EdgeInsets.fromLTRB(20, 18, 20, 22),
                  child: Column(
                    children: [
                      _StatusPill(animation: motion, failed: failed),
                      const SizedBox(height: 16),
                      const Text(
                        '喵伴 · 随行',
                        style: TextStyle(
                          color: Color(0xff202124),
                          fontSize: 29,
                          fontWeight: FontWeight.w900,
                          letterSpacing: 1.1,
                        ),
                      ),
                      const SizedBox(height: 5),
                      const Text(
                        '在情绪坐标里，找到此刻的自己',
                        style: TextStyle(
                          color: Color(0xff6d6e75),
                          fontSize: 13,
                        ),
                      ),
                      const SizedBox(height: 18),
                      _EmotionChart(animation: motion),
                      const SizedBox(height: 16),
                      const Row(
                        children: [
                          Expanded(
                            child: _FeatureChip(
                              icon: Icons.auto_awesome_rounded,
                              title: '情绪陪伴',
                            ),
                          ),
                          SizedBox(width: 8),
                          Expanded(
                            child: _FeatureChip(
                              icon: Icons.photo_library_outlined,
                              title: '生活记录',
                            ),
                          ),
                          SizedBox(width: 8),
                          Expanded(
                            child: _FeatureChip(
                              icon: Icons.mic_none_rounded,
                              title: '随行助理',
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 18),
                      _LoadingPanel(animation: motion, failed: failed),
                      if (failed) ...[
                        const SizedBox(height: 12),
                        // 把真实错误透传出来，方便在真机上定位启动失败的具体步骤。
                        Text(
                          widget.error?.toString() ?? '',
                          textAlign: TextAlign.center,
                          maxLines: 4,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            color: Color(0xffa25b52),
                            fontSize: 11.5,
                          ),
                        ),
                        const SizedBox(height: 14),
                        FilledButton.icon(
                          onPressed: widget.onRetry,
                          icon: const Icon(Icons.refresh_rounded),
                          label: const Text('重新启动'),
                        ),
                      ],
                    ],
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

class _StatusPill extends StatelessWidget {
  final Animation<double> animation;
  final bool failed;

  const _StatusPill({required this.animation, required this.failed});

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: animation,
    builder: (context, _) => DecoratedBox(
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: .82),
        borderRadius: BorderRadius.circular(999),
        border: Border.all(color: const Color(0x1f507784)),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 7),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 8,
              height: 8,
              decoration: BoxDecoration(
                color: failed
                    ? const Color(0xffd15f52)
                    : const Color(0xff49a9a4),
                shape: BoxShape.circle,
                boxShadow: [
                  BoxShadow(
                    color:
                        (failed
                                ? const Color(0xffd15f52)
                                : const Color(0xff49a9a4))
                            .withValues(alpha: .18 + animation.value * .25),
                    blurRadius: 4 + animation.value * 8,
                    spreadRadius: animation.value * 2,
                  ),
                ],
              ),
            ),
            const SizedBox(width: 8),
            Text(
              failed ? '启动遇到问题' : '情绪坐标正在载入',
              style: const TextStyle(
                color: Color(0xff415057),
                fontSize: 12,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

class _EmotionChart extends StatelessWidget {
  final Animation<double> animation;

  const _EmotionChart({required this.animation});

  @override
  Widget build(BuildContext context) => AspectRatio(
    aspectRatio: 1.16,
    child: DecoratedBox(
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xffffe8e4), Color(0xfffff5dd)],
        ),
        borderRadius: BorderRadius.circular(30),
        border: Border.all(color: Colors.white, width: 1.5),
        boxShadow: const [
          BoxShadow(
            color: Color(0x19194d63),
            blurRadius: 28,
            offset: Offset(0, 13),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(30),
        child: LayoutBuilder(
          builder: (context, constraints) {
            const left = 61.0, top = 40.0, right = 27.0, bottom = 58.0;
            final plotWidth = constraints.maxWidth - left - right;
            final plotHeight = constraints.maxHeight - top - bottom;
            final scale = math.min(1.0, constraints.maxWidth / 370);
            return Stack(
              children: [
                const Positioned.fill(child: _EmotionAxes()),
                for (
                  var index = 0;
                  index < _StartupSplashPageState.faces.length;
                  index++
                )
                  Positioned(
                    left:
                        left +
                        _StartupSplashPageState.faces[index].x * plotWidth -
                        _StartupSplashPageState.faces[index].size * scale / 2,
                    top:
                        top +
                        _StartupSplashPageState.faces[index].y * plotHeight -
                        _StartupSplashPageState.faces[index].size * scale / 2,
                    child: _FloatingFace(
                      asset: _StartupSplashPageState.faces[index].asset,
                      size: _StartupSplashPageState.faces[index].size * scale,
                      phase: index * .67,
                      animation: animation,
                    ),
                  ),
              ],
            );
          },
        ),
      ),
    ),
  );
}

class _EmotionAxes extends StatelessWidget {
  const _EmotionAxes();

  @override
  Widget build(BuildContext context) => CustomPaint(painter: _AxesPainter());
}

class _AxesPainter extends CustomPainter {
  static const axisColor = Color(0xff50565a);
  static const guideColor = Color(0x4850565a);

  void _text(
    Canvas canvas,
    String value,
    Offset offset, {
    double size = 10,
    FontWeight weight = FontWeight.w500,
  }) {
    final painter = TextPainter(
      text: TextSpan(
        text: value,
        style: TextStyle(color: axisColor, fontSize: size, fontWeight: weight),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    painter.paint(canvas, offset);
  }

  void _dashed(Canvas canvas, Offset start, Offset end, Paint paint) {
    final delta = end - start;
    final length = delta.distance;
    final direction = delta / length;
    for (double offset = 0; offset < length; offset += 8) {
      canvas.drawLine(
        start + direction * offset,
        start + direction * math.min(offset + 4, length),
        paint,
      );
    }
  }

  void _arrow(Canvas canvas, Offset tip, double angle, Paint paint) {
    const length = 9.0;
    canvas.drawLine(
      tip,
      tip + Offset(math.cos(angle + 2.55), math.sin(angle + 2.55)) * length,
      paint,
    );
    canvas.drawLine(
      tip,
      tip + Offset(math.cos(angle - 2.55), math.sin(angle - 2.55)) * length,
      paint,
    );
  }

  @override
  void paint(Canvas canvas, Size size) {
    const left = 61.0, top = 40.0, right = 27.0, bottom = 58.0;
    final origin = Offset(left, size.height - bottom);
    final xEnd = Offset(size.width - right, origin.dy);
    final yEnd = Offset(origin.dx, top);
    final axis = Paint()
      ..color = axisColor
      ..strokeWidth = 1.35
      ..strokeCap = StrokeCap.round;
    final guide = Paint()
      ..color = guideColor
      ..strokeWidth = .9;

    canvas.drawLine(origin, xEnd, axis);
    canvas.drawLine(origin, yEnd, axis);
    _arrow(canvas, xEnd, 0, axis);
    _arrow(canvas, yEnd, -math.pi / 2, axis);

    final centerX = (origin.dx + xEnd.dx) / 2;
    final centerY = (origin.dy + yEnd.dy) / 2;
    _dashed(
      canvas,
      Offset(origin.dx, centerY),
      Offset(xEnd.dx, centerY),
      guide,
    );
    _dashed(
      canvas,
      Offset(centerX, origin.dy),
      Offset(centerX, yEnd.dy),
      guide,
    );
    _dashed(
      canvas,
      Offset(origin.dx + 5, origin.dy - 5),
      Offset(xEnd.dx - 6, yEnd.dy + 6),
      guide,
    );

    _text(
      canvas,
      '情绪强度',
      const Offset(10, 9),
      size: 10.5,
      weight: FontWeight.w700,
    );
    _text(canvas, 'Arousal', const Offset(10, 23), size: 9);
    _text(canvas, '高唤醒', Offset(12, top + 24), size: 9);
    _text(canvas, '中唤醒', Offset(12, centerY - 5), size: 9);
    _text(canvas, '低唤醒', Offset(12, origin.dy - 13), size: 9);
    _text(canvas, '消极', Offset(origin.dx + 17, origin.dy + 17), size: 9);
    _text(canvas, '中性', Offset(centerX - 9, origin.dy + 17), size: 9);
    _text(canvas, '积极', Offset(xEnd.dx - 29, origin.dy + 17), size: 9);
    _text(
      canvas,
      '情绪效价 / Valence',
      Offset(size.width - 117, size.height - 18),
      size: 9.5,
      weight: FontWeight.w700,
    );
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class _FloatingFace extends StatelessWidget {
  final String asset;
  final double size;
  final double phase;
  final Animation<double> animation;

  const _FloatingFace({
    required this.asset,
    required this.size,
    required this.phase,
    required this.animation,
  });

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: animation,
    builder: (context, child) {
      final wave = math.sin(animation.value * math.pi * 2 + phase);
      return Transform.translate(offset: Offset(0, wave * 3.5), child: child);
    },
    child: SizedBox(
      width: size,
      height: size,
      child: PhysicalModel(
        shape: BoxShape.circle,
        color: Colors.black,
        shadowColor: const Color(0x52000000),
        elevation: 5,
        clipBehavior: Clip.antiAliasWithSaveLayer,
        child: ClipOval(
          clipBehavior: Clip.antiAliasWithSaveLayer,
          child: Image.asset(
            'assets/emotes/$asset',
            fit: BoxFit.cover,
            gaplessPlayback: true,
            semanticLabel: '喵伴圆形动态表情',
          ),
        ),
      ),
    ),
  );
}

class _FeatureChip extends StatelessWidget {
  final IconData icon;
  final String title;

  const _FeatureChip({required this.icon, required this.title});

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: Colors.white.withValues(alpha: .84),
      borderRadius: BorderRadius.circular(16),
      border: Border.all(color: const Color(0x175b7880)),
    ),
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 11),
      child: Column(
        children: [
          Icon(icon, size: 20, color: const Color(0xff397b8d)),
          const SizedBox(height: 5),
          Text(
            title,
            style: const TextStyle(
              color: Color(0xff465158),
              fontSize: 11,
              fontWeight: FontWeight.w700,
            ),
          ),
        ],
      ),
    ),
  );
}

class _LoadingPanel extends StatelessWidget {
  final Animation<double> animation;
  final bool failed;

  const _LoadingPanel({required this.animation, required this.failed});

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
    animation: animation,
    builder: (context, _) {
      const messages = ['正在整理生活片段', '正在连接随行助理', '正在准备专属表情'];
      final index =
          (animation.value * messages.length).floor() % messages.length;
      return Column(
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Icon(
                failed ? Icons.error_outline_rounded : Icons.pets_rounded,
                size: 17,
                color: failed
                    ? const Color(0xffc55d52)
                    : const Color(0xff397b8d),
              ),
              const SizedBox(width: 8),
              Text(
                failed ? '喵伴暂时没有醒来' : messages[index],
                style: const TextStyle(
                  color: Color(0xff263238),
                  fontWeight: FontWeight.w700,
                  fontSize: 14,
                ),
              ),
            ],
          ),
          const SizedBox(height: 11),
          ClipRRect(
            borderRadius: BorderRadius.circular(999),
            child: SizedBox(
              width: 210,
              child: LinearProgressIndicator(
                minHeight: 5,
                value: failed ? 1 : .18 + animation.value * .78,
                color: failed
                    ? const Color(0xffd66d60)
                    : const Color(0xff4da0ad),
                backgroundColor: const Color(0x174b7e8b),
              ),
            ),
          ),
          const SizedBox(height: 8),
          Text(
            failed ? '请检查应用存储空间后重试' : '第一次见面也请稍等几秒',
            textAlign: TextAlign.center,
            style: const TextStyle(color: Color(0xff85858e), fontSize: 11.5),
          ),
        ],
      );
    },
  );
}

class _SoftOrb extends StatelessWidget {
  final double size;
  final Color color;

  const _SoftOrb({required this.size, required this.color});

  @override
  Widget build(BuildContext context) => Container(
    width: size,
    height: size,
    decoration: BoxDecoration(
      color: color.withValues(alpha: .42),
      shape: BoxShape.circle,
    ),
  );
}

class _FacePoint {
  final String asset;
  final double x;
  final double y;
  final double size;

  const _FacePoint(this.asset, this.x, this.y, this.size);
}
