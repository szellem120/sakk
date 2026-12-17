import 'dart:math';

import 'package:flutter/material.dart';

import 'chess_logic.dart';

class ArrowSpec {
  final int from;
  final int to;
  final Color color;
  const ArrowSpec(this.from, this.to, this.color);
}

const Map<String, String> glyphs = {
  'k': '♚', 'q': '♛', 'r': '♜', 'b': '♝', 'n': '♞', 'p': '♟',
};

class ChessBoard extends StatelessWidget {
  final ChessGame game;
  final bool flipped;
  final int? selected;
  final Move? bestMove;
  final bool showHints;
  final List<ArrowSpec> arrows;
  final ValueChanged<String> onSquareTap;
  final ValueChanged<String>? onSquareLongPress;

  const ChessBoard({
    super.key,
    required this.game,
    required this.flipped,
    required this.selected,
    required this.bestMove,
    required this.showHints,
    required this.arrows,
    required this.onSquareTap,
    this.onSquareLongPress,
  });

  int displayIndex(int displayFile, int displayRank) {
    final f = flipped ? 7 - displayFile : displayFile;
    final r = flipped ? displayRank : 7 - displayRank;
    return r * 8 + f;
  }

  @override
  Widget build(BuildContext context) {
    final legalTargets = <int>{};
    if (selected != null) {
      for (final m in game.legalMovesFrom(selected!)) {
        legalTargets.add(m.to);
      }
    }
    return LayoutBuilder(
      builder: (context, constraints) {
        final size = min(constraints.maxWidth, constraints.maxHeight);
        final cell = size / 8;
        return SizedBox(
          width: size,
          height: size,
          child: Stack(
            children: [
              GridView.builder(
                physics: const NeverScrollableScrollPhysics(),
                gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(crossAxisCount: 8),
                itemCount: 64,
                itemBuilder: (context, index) {
                  final df = index % 8;
                  final dr = index ~/ 8;
                  final sq = displayIndex(df, dr);
                  final f = fileOf(sq), r = rankOf(sq);
                  final piece = game.board[sq];
                  var bg = (f + r) % 2 == 0 ? const Color(0xFFB58863) : const Color(0xFFF0D9B5);
                  if (selected == sq) bg = const Color(0xFFF6E36B);
                  if (showHints && bestMove != null && bestMove!.from == sq) bg = const Color(0xFFA8D879);
                  if (showHints && bestMove != null && bestMove!.to == sq) bg = const Color(0xFF70B94C);
                  return GestureDetector(
                    onTap: () => onSquareTap(sqName(sq)),
                    onLongPress: onSquareLongPress == null ? null : () => onSquareLongPress!(sqName(sq)),
                    child: Container(
                      color: bg,
                      child: Stack(
                        alignment: Alignment.center,
                        children: [
                          if (piece != null)
                            Text(
                              glyphs[piece.type]!,
                              style: TextStyle(
                                fontSize: cell * 0.72,
                                color: piece.white ? Colors.white : const Color(0xFF141414),
                                shadows: piece.white
                                    ? const [Shadow(color: Colors.black, blurRadius: 3)]
                                    : const [Shadow(color: Colors.white24, blurRadius: 2)],
                              ),
                            ),
                          if (legalTargets.contains(sq))
                            Container(
                              width: cell * 0.28,
                              height: cell * 0.28,
                              decoration: const BoxDecoration(color: Color(0xD9276B35), shape: BoxShape.circle),
                            ),
                          if (df == 0)
                            Positioned(
                              top: 2,
                              left: 3,
                              child: Text(
                                '${r + 1}',
                                style: TextStyle(
                                  fontSize: cell * 0.22,
                                  fontWeight: FontWeight.bold,
                                  color: (f + r) % 2 == 0 ? const Color(0xFFF0D9B5) : const Color(0xFFB58863),
                                ),
                              ),
                            ),
                          if (dr == 7)
                            Positioned(
                              bottom: 2,
                              right: 3,
                              child: Text(
                                filesLetters[f],
                                style: TextStyle(
                                  fontSize: cell * 0.22,
                                  fontWeight: FontWeight.bold,
                                  color: (f + r) % 2 == 0 ? const Color(0xFFF0D9B5) : const Color(0xFFB58863),
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  );
                },
              ),
              IgnorePointer(
                child: CustomPaint(
                  size: Size(size, size),
                  painter: _ArrowsPainter(arrows, flipped, cell),
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _ArrowsPainter extends CustomPainter {
  final List<ArrowSpec> arrows;
  final bool flipped;
  final double cell;
  const _ArrowsPainter(this.arrows, this.flipped, this.cell);

  Offset center(int sq) {
    var f = fileOf(sq), r = rankOf(sq);
    if (flipped) {
      f = 7 - f;
    } else {
      r = 7 - r;
    }
    return Offset((f + 0.5) * cell, (r + 0.5) * cell);
  }

  void drawArrow(Canvas canvas, Offset a, Offset b, Color color) {
    final dir = b - a;
    final len = dir.distance == 0 ? 1.0 : dir.distance;
    final unit = Offset(dir.dx / len, dir.dy / len);
    final end = b - unit * cell * 0.32;
    final paint = Paint()
      ..color = color.withValues(alpha: 0.9)
      ..strokeWidth = cell * 0.11
      ..strokeCap = StrokeCap.round;
    canvas.drawLine(a, end, paint);
    final perp = Offset(-unit.dy, unit.dx);
    final tip = b - unit * cell * 0.05;
    final left = tip - unit * cell * 0.34 + perp * cell * 0.17;
    final right = tip - unit * cell * 0.34 - perp * cell * 0.17;
    final path = Path()
      ..moveTo(tip.dx, tip.dy)
      ..lineTo(left.dx, left.dy)
      ..lineTo(right.dx, right.dy)
      ..close();
    canvas.drawPath(path, Paint()..color = color.withValues(alpha: 0.95));
  }

  @override
  void paint(Canvas canvas, Size size) {
    for (final arrow in arrows) {
      drawArrow(canvas, center(arrow.from), center(arrow.to), arrow.color);
    }
  }

  @override
  bool shouldRepaint(covariant _ArrowsPainter old) =>
      old.arrows != arrows || old.flipped != flipped || old.cell != cell;
}
