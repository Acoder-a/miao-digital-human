import 'dart:math' as math;

import 'package:flutter/material.dart';

/// 每个控制点对应一块多边形；拖动时会同步改变相邻拼块的接缝。
List<Offset> comicDefaultAnchors(int count) {
  if (count <= 0) return [];
  final columns = math.sqrt(count).ceil();
  final rows = (count / columns).ceil();
  final result = <Offset>[];
  for (var row = 0; row < rows; row++) {
    final inRow = math.min(columns, count - result.length);
    for (var column = 0; column < inRow; column++) {
      result.add(Offset((column + .5) / inRow, (row + .5) / rows));
    }
  }
  return result;
}

List<Offset> comicAnchorsFromJson(Object? value, int count) {
  if (value is! List || value.length != count) {
    return comicDefaultAnchors(count);
  }
  try {
    return value.map((point) {
      final pair = point as List;
      return Offset((pair[0] as num).toDouble(), (pair[1] as num).toDouble());
    }).toList();
  } catch (_) {
    return comicDefaultAnchors(count);
  }
}

List<List<double>> comicAnchorsToJson(List<Offset> anchors) =>
    anchors.map((point) => [point.dx, point.dy]).toList();

class ComicShapeEditor extends StatefulWidget {
  const ComicShapeEditor({
    super.key,
    required this.anchors,
    required this.onChanged,
  });
  final List<Offset> anchors;
  final ValueChanged<List<Offset>> onChanged;

  @override
  State<ComicShapeEditor> createState() => _ComicShapeEditorState();
}

class _ComicShapeEditorState extends State<ComicShapeEditor> {
  int? dragging;

  void start(Offset local, double side) {
    if (widget.anchors.isEmpty) return;
    final point = Offset(local.dx / side, local.dy / side);
    var closest = 0;
    var distance = double.infinity;
    for (var i = 0; i < widget.anchors.length; i++) {
      final next = (widget.anchors[i] - point).distance;
      if (next < distance) {
        distance = next;
        closest = i;
      }
    }
    dragging = closest;
  }

  void move(Offset local, double side) {
    final index = dragging;
    if (index == null) return;
    final point = Offset(
      (local.dx / side).clamp(.06, .94).toDouble(),
      (local.dy / side).clamp(.06, .94).toDouble(),
    );
    for (var i = 0; i < widget.anchors.length; i++) {
      if (i != index && (widget.anchors[i] - point).distance < .10) return;
    }
    final next = List<Offset>.from(widget.anchors);
    next[index] = point;
    widget.onChanged(next);
  }

  @override
  Widget build(BuildContext context) {
    const side = 260.0;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text('拖动数字点，改变各画面的拼片形状和大小。所有拼片始终紧密相接。'),
        const SizedBox(height: 10),
        Center(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(16),
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onPanStart: (details) => start(details.localPosition, side),
              onPanUpdate: (details) => move(details.localPosition, side),
              onPanEnd: (_) => dragging = null,
              child: CustomPaint(
                size: const Size.square(side),
                painter: _ShapePainter(widget.anchors),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class _ShapePainter extends CustomPainter {
  _ShapePainter(this.anchors);
  final List<Offset> anchors;

  List<Offset> clip(List<Offset> polygon, Offset site, Offset other) {
    if (polygon.isEmpty) return [];
    final a = other.dx - site.dx;
    final b = other.dy - site.dy;
    final c =
        (other.dx * other.dx +
            other.dy * other.dy -
            site.dx * site.dx -
            site.dy * site.dy) /
        2;
    double value(Offset point) => a * point.dx + b * point.dy - c;
    final result = <Offset>[];
    var previous = polygon.last;
    var previousValue = value(previous);
    for (final current in polygon) {
      final currentValue = value(current);
      if ((currentValue <= 0) != (previousValue <= 0)) {
        final fraction = previousValue / (previousValue - currentValue);
        result.add(previous + (current - previous) * fraction);
      }
      if (currentValue <= 0) result.add(current);
      previous = current;
      previousValue = currentValue;
    }
    return result;
  }

  @override
  void paint(Canvas canvas, Size size) {
    final colors = <Color>[
      const Color(0xffcce8ee),
      const Color(0xfff6d8c8),
      const Color(0xffe7ddf4),
      const Color(0xffd8e8d1),
      const Color(0xfff7e6b5),
      const Color(0xffd2e3f5),
    ];
    for (var i = 0; i < anchors.length; i++) {
      var polygon = <Offset>[
        const Offset(0, 0),
        const Offset(1, 0),
        const Offset(1, 1),
        const Offset(0, 1),
      ];
      for (var j = 0; j < anchors.length; j++) {
        if (i != j) polygon = clip(polygon, anchors[i], anchors[j]);
      }
      if (polygon.isEmpty) continue;
      final path = Path()
        ..moveTo(polygon.first.dx * size.width, polygon.first.dy * size.height);
      for (final point in polygon.skip(1)) {
        path.lineTo(point.dx * size.width, point.dy * size.height);
      }
      path.close();
      canvas.drawPath(path, Paint()..color = colors[i % colors.length]);
      canvas.drawPath(
        path,
        Paint()
          ..color = const Color(0xff30313c)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 3,
      );
    }
    for (var i = 0; i < anchors.length; i++) {
      final center = Offset(
        anchors[i].dx * size.width,
        anchors[i].dy * size.height,
      );
      canvas.drawCircle(center, 16, Paint()..color = const Color(0xff175d70));
      final text = TextPainter(
        text: TextSpan(
          text: '${i + 1}',
          style: const TextStyle(
            color: Colors.white,
            fontSize: 15,
            fontWeight: FontWeight.w700,
          ),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      text.paint(canvas, center - Offset(text.width / 2, text.height / 2));
    }
  }

  @override
  bool shouldRepaint(_ShapePainter oldDelegate) => true;
}
