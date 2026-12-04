import 'package:flutter/material.dart';

import '../theme/palette.dart';

/// Sardar's mark, as on the web (TeaLeafMark in web/src/components/icons.tsx): a tea leaf on a pine tile.
class TeaLeafMark extends StatelessWidget {
  const TeaLeafMark({super.key, this.size = 34});

  final double size;

  @override
  Widget build(BuildContext context) {
    return ExcludeSemantics(
      child: Container(
        width: size,
        height: size,
        alignment: Alignment.center,
        decoration: BoxDecoration(color: Brand.pine, borderRadius: BorderRadius.circular(size * 0.32)),
        child: CustomPaint(size: Size.square(size * 0.58), painter: _LeafPainter()),
      ),
    );
  }
}

class _LeafPainter extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 32); // the web's SVG paths use a 32 by 32 box
    final leaf = Path()
      ..moveTo(6, 26)
      ..cubicTo(6, 13, 14, 5, 27, 5)
      ..cubicTo(27, 18, 19, 26, 6, 26)
      ..close();
    canvas.drawPath(leaf, Paint()..color = Brand.bud);
    final vein = Path()
      ..moveTo(6, 26)
      ..cubicTo(11, 19, 16, 14, 23, 9);
    canvas.drawPath(
      vein,
      Paint()
        ..color = Brand.pine
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.8
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}
