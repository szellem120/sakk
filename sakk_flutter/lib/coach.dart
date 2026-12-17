import 'chess_logic.dart';

List<String> classifyMove(int loss, bool isBest) {
  if (loss <= 10) return isBest ? const ['Legjobb lépés', '★'] : const ['Kiváló lépés', '★'];
  if (loss <= 30) return const ['Kiváló lépés', '✓'];
  if (loss <= 60) return const ['Jó lépés', '✓'];
  if (loss <= 120) return const ['Pontatlan lépés', '?'];
  if (loss <= 250) return const ['Hiba', '✕'];
  return const ['Nagy hiba', '✕'];
}

int estimateRating(double acpl) {
  const pts = [
    [0, 2300], [15, 2050], [30, 1900], [50, 1750], [80, 1600],
    [120, 1450], [180, 1280], [250, 1120], [350, 950], [500, 800], [800, 650],
  ];
  if (acpl <= 0) return pts[0][1];
  for (var i = 0; i < pts.length - 1; i++) {
    final x1 = pts[i][0], y1 = pts[i][1], x2 = pts[i + 1][0], y2 = pts[i + 1][1];
    if (acpl <= x2) return (y1 + (acpl - x1) / (x2 - x1) * (y2 - y1)).round();
  }
  return 650;
}

String ratingCategory(int rating) {
  if (rating < 1000) return 'Kezdő';
  if (rating < 1300) return 'Haladó kezdő';
  if (rating < 1600) return 'Középhaladó';
  if (rating < 1900) return 'Erős amatőr';
  if (rating < 2100) return 'Tapasztalt játékos';
  return 'Versenyző szint';
}

String gamePhase(ChessGame game) {
  var material = 0;
  for (final p in game.board) {
    if (p != null && p.type != 'k') material++;
  }
  if (game.fullmove <= 10 && material >= 28) return 'megnyitás';
  if (material <= 12) return 'végjáték';
  return 'középjáték';
}

String coachTip(int loss, String bestSan, String from, String to, String phase, bool gaveCheck) {
  final String base;
  if (loss <= 30) {
    base = 'Szép munka, ez erős lépés volt.';
  } else if (loss <= 60) {
    base = 'Jó lépés, az állásod stabil maradt.';
  } else if (loss <= 120) {
    base = 'Figyelj: a $bestSan ($from→$to) még jobb lett volna. Lépés előtt nézd meg az ellenfél fenyegetéseit is.';
  } else if (loss <= 250) {
    base = 'Hiba történt. A legerősebb folytatás a $bestSan ($from→$to) lett volna.';
  } else {
    base = 'Ez nagy hiba volt. A $bestSan ($from→$to) megőrizte volna az állásod. Kritikus helyzetekben lassíts le, és ellenőrizd a figuravédelmeket.';
  }
  var out = base;
  if (loss > 60) {
    const tips = {
      'megnyitás': ' Megnyitási tipp: fejleszd ki a figuráidat, és óvd a királyodat.',
      'középjáték': ' Középjátéki tipp: keress fenyegetéseket és gyenge pontokat.',
      'végjáték': ' Végjátéki tipp: aktivizáld a királyodat, és nyomulj a gyalogokkal.',
    };
    out += tips[phase] ?? '';
  }
  if (gaveCheck && loss <= 60) out += ' Ellenőrzést adtál, ami jó nyomásgyakorlás lehet.';
  return out;
}

String fmtEval(int cp, int? mate) {
  if (mate != null) return 'Matt: ${mate > 0 ? '+' : ''}$mate';
  final v = cp / 100;
  return '${v >= 0 ? '+' : ''}${v.toStringAsFixed(2)}';
}

const Map<String, String> pieceNamesHu = {
  'k': 'Király', 'q': 'Vezér', 'r': 'Bástya', 'b': 'Futó', 'n': 'Huszár', 'p': 'Gyalog',
};
const Map<String, String> pieceNamesEn = {
  'k': 'king', 'q': 'queen', 'r': 'rook', 'b': 'bishop', 'n': 'knight', 'p': 'pawn',
};
