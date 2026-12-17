// Sakk szabálymotor Dartban (mobil verzióhoz, külső csomag nélkül).
// Tábla indexelés: index = rank * 8 + file, rank 0 = 1. sor, file 0 = 'a' sor.

class Piece {
  final String type; // 'p','n','b','r','q','k'
  final bool white;
  const Piece(this.type, this.white);
  @override
  String toString() => white ? type.toUpperCase() : type;
}

class Move {
  final int from;
  final int to;
  final String? promotion; // 'q','r','b','n'
  final bool isEnPassant;
  final bool castleKing;
  final bool castleQueen;
  const Move(this.from, this.to,
      {this.promotion, this.isEnPassant = false, this.castleKing = false, this.castleQueen = false});
  String get uci => '${sqName(from)}${sqName(to)}${promotion ?? ''}';
  @override
  String toString() => uci;
}

const String filesLetters = 'abcdefgh';

String sqName(int sq) => '${filesLetters[sq % 8]}${(sq ~/ 8) + 1}';
int nameToSq(String name) => (name.codeUnitAt(1) - 49) * 8 + (name.codeUnitAt(0) - 97);
int fileOf(int sq) => sq % 8;
int rankOf(int sq) => sq ~/ 8;

class ChessGame {
  List<Piece?> board = List<Piece?>.filled(64, null);
  bool whiteToMove = true;
  Set<String> castling = {};
  int? epSquare;
  int halfmove = 0;
  int fullmove = 1;
  List<String> sanHistory = [];
  Map<String, int> positionCounts = {};

  ChessGame() {
    resetStart();
  }

  void resetStart() {
    loadFen('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1');
  }

  ChessGame.fromFen(String fen) {
    loadFen(fen);
  }

  ChessGame clone() {
    final g = ChessGame.fromFen(fen());
    g.sanHistory = List<String>.from(sanHistory);
    return g;
  }

  Piece? pieceAt(int sq) => board[sq];
  Piece? pieceAtName(String name) => board[nameToSq(name)];

  String fen() {
    final sb = StringBuffer();
    for (int rank = 7; rank >= 0; rank--) {
      int empty = 0;
      for (int file = 0; file < 8; file++) {
        final p = board[rank * 8 + file];
        if (p == null) {
          empty++;
        } else {
          if (empty > 0) sb.write(empty);
          empty = 0;
          sb.write(p.toString());
        }
      }
      if (empty > 0) sb.write(empty);
      if (rank > 0) sb.write('/');
    }
    sb.write(whiteToMove ? ' w ' : ' b ');
    if (castling.isEmpty) {
      sb.write('-');
    } else {
      for (final c in ['K', 'Q', 'k', 'q']) {
        if (castling.contains(c)) sb.write(c);
      }
    }
    sb.write(' ');
    sb.write(epSquare == null ? '-' : sqName(epSquare!));
    sb.write(' $halfmove $fullmove');
    return sb.toString();
  }

  String positionKey() {
    final parts = fen().split(' ');
    return parts.sublist(0, 4).join(' ');
  }

  void loadFen(String fen) {
    board = List<Piece?>.filled(64, null);
    final parts = fen.trim().split(RegExp(r'\s+'));
    final rows = parts[0].split('/');
    for (int i = 0; i < rows.length && i < 8; i++) {
      final rank = 7 - i;
      int file = 0;
      for (final ch in rows[i].split('')) {
        final code = ch.codeUnitAt(0);
        if (code >= 49 && code <= 56) {
          file += code - 48;
        } else {
          final white = ch == ch.toUpperCase();
          board[rank * 8 + file] = Piece(ch.toLowerCase(), white);
          file++;
        }
      }
    }
    whiteToMove = parts.length < 2 || parts[1] != 'b';
    castling = {};
    if (parts.length > 2 && parts[2] != '-') {
      for (final c in parts[2].split('')) castling.add(c);
    }
    epSquare = (parts.length > 3 && parts[3] != '-') ? nameToSq(parts[3]) : null;
    halfmove = parts.length > 4 ? (int.tryParse(parts[4]) ?? 0) : 0;
    fullmove = parts.length > 5 ? (int.tryParse(parts[5]) ?? 1) : 1;
    sanHistory = [];
    positionCounts = {positionKey(): 1};
  }

  int kingSquare(bool white) {
    for (int i = 0; i < 64; i++) {
      final p = board[i];
      if (p != null && p.type == 'k' && p.white == white) return i;
    }
    return -1;
  }

  bool isSquareAttacked(int sq, bool byWhite) {
    final f = fileOf(sq), r = rankOf(sq);
    // Gyalog támadások (fordítva nézve)
    final pawnRank = byWhite ? r - 1 : r + 1;
    if (pawnRank >= 0 && pawnRank < 8) {
      for (final df in [-1, 1]) {
        final pf = f + df;
        if (pf < 0 || pf > 7) continue;
        final p = board[pawnRank * 8 + pf];
        if (p != null && p.type == 'p' && p.white == byWhite) return true;
      }
    }
    // Huszár
    for (final d in const [[1,2],[2,1],[2,-1],[1,-2],[-1,-2],[-2,-1],[-2,1],[-1,2]]) {
      final nf = f + d[0], nr = r + d[1];
      if (nf < 0 || nf > 7 || nr < 0 || nr > 7) continue;
      final p = board[nr * 8 + nf];
      if (p != null && p.type == 'n' && p.white == byWhite) return true;
    }
    // Király
    for (int df = -1; df <= 1; df++) {
      for (int dr = -1; dr <= 1; dr++) {
        if (df == 0 && dr == 0) continue;
        final nf = f + df, nr = r + dr;
        if (nf < 0 || nf > 7 || nr < 0 || nr > 7) continue;
        final p = board[nr * 8 + nf];
        if (p != null && p.type == 'k' && p.white == byWhite) return true;
      }
    }
    // Egyenes csúszók: bástya / vezér
    for (final d in const [[1,0],[-1,0],[0,1],[0,-1]]) {
      int nf = f + d[0], nr = r + d[1];
      while (nf >= 0 && nf <= 7 && nr >= 0 && nr <= 7) {
        final p = board[nr * 8 + nf];
        if (p != null) {
          if (p.white == byWhite && (p.type == 'r' || p.type == 'q')) return true;
          break;
        }
        nf += d[0]; nr += d[1];
      }
    }
    // Átlós csúszók: futó / vezér
    for (final d in const [[1,1],[1,-1],[-1,1],[-1,-1]]) {
      int nf = f + d[0], nr = r + d[1];
      while (nf >= 0 && nf <= 7 && nr >= 0 && nr <= 7) {
        final p = board[nr * 8 + nf];
        if (p != null) {
          if (p.white == byWhite && (p.type == 'b' || p.type == 'q')) return true;
          break;
        }
        nf += d[0]; nr += d[1];
      }
    }
    return false;
  }

  bool inCheck(bool white) {
    final k = kingSquare(white);
    if (k < 0) return false;
    return isSquareAttacked(k, !white);
  }

  List<Move> pseudoMovesFrom(int from) {
    final piece = board[from];
    if (piece == null) return [];
    final moves = <Move>[];
    final f = fileOf(from), r = rankOf(from);
    void addStep(int nf, int nr) {
      if (nf < 0 || nf > 7 || nr < 0 || nr > 7) return;
      final to = nr * 8 + nf;
      final target = board[to];
      if (target == null || target.white != piece.white) moves.add(Move(from, to));
    }
    void addSlides(List<List<int>> dirs) {
      for (final d in dirs) {
        int nf = f + d[0], nr = r + d[1];
        while (nf >= 0 && nf <= 7 && nr >= 0 && nr <= 7) {
          final to = nr * 8 + nf;
          final target = board[to];
          if (target == null) {
            moves.add(Move(from, to));
          } else {
            if (target.white != piece.white) moves.add(Move(from, to));
            break;
          }
          nf += d[0]; nr += d[1];
        }
      }
    }

    if (piece.type == 'p') {
      final dir = piece.white ? 1 : -1;
      final startRank = piece.white ? 1 : 6;
      final promoRank = piece.white ? 7 : 0;
      void addPawnMove(int to) {
        if (rankOf(to) == promoRank) {
          for (final pt in ['q', 'r', 'b', 'n']) moves.add(Move(from, to, promotion: pt));
        } else {
          moves.add(Move(from, to));
        }
      }
      final oneR = r + dir;
      if (oneR >= 0 && oneR < 8 && board[oneR * 8 + f] == null) {
        addPawnMove(oneR * 8 + f);
        final twoR = r + 2 * dir;
        if (r == startRank && board[twoR * 8 + f] == null) moves.add(Move(from, twoR * 8 + f));
      }
      for (final df in [-1, 1]) {
        final nf = f + df, nr = r + dir;
        if (nf < 0 || nf > 7 || nr < 0 || nr > 7) continue;
        final to = nr * 8 + nf;
        final target = board[to];
        if (target != null && target.white != piece.white) {
          addPawnMove(to);
        } else if (target == null && epSquare == to) {
          moves.add(Move(from, to, isEnPassant: true));
        }
      }
    } else if (piece.type == 'n') {
      for (final d in const [[1,2],[2,1],[2,-1],[1,-2],[-1,-2],[-2,-1],[-2,1],[-1,2]]) addStep(f + d[0], r + d[1]);
    } else if (piece.type == 'k') {
      for (int df = -1; df <= 1; df++) {
        for (int dr = -1; dr <= 1; dr++) {
          if (df == 0 && dr == 0) continue;
          addStep(f + df, r + dr);
        }
      }
      // Sáncolás
      final homeRank = piece.white ? 0 : 7;
      if (r == homeRank && f == 4 && !inCheck(piece.white)) {
        final enemy = !piece.white;
        final ks = piece.white ? 'K' : 'k';
        final qs = piece.white ? 'Q' : 'q';
        if (castling.contains(ks) &&
            board[homeRank * 8 + 5] == null && board[homeRank * 8 + 6] == null &&
            !isSquareAttacked(homeRank * 8 + 5, enemy) &&
            !isSquareAttacked(homeRank * 8 + 6, enemy)) {
          moves.add(Move(from, homeRank * 8 + 6, castleKing: true));
        }
        if (castling.contains(qs) &&
            board[homeRank * 8 + 1] == null && board[homeRank * 8 + 2] == null && board[homeRank * 8 + 3] == null &&
            !isSquareAttacked(homeRank * 8 + 3, enemy) &&
            !isSquareAttacked(homeRank * 8 + 2, enemy)) {
          moves.add(Move(from, homeRank * 8 + 2, castleQueen: true));
        }
      }
    } else if (piece.type == 'b') {
      addSlides(const [[1,1],[1,-1],[-1,1],[-1,-1]]);
    } else if (piece.type == 'r') {
      addSlides(const [[1,0],[-1,0],[0,1],[0,-1]]);
    } else if (piece.type == 'q') {
      addSlides(const [[1,1],[1,-1],[-1,1],[-1,-1],[1,0],[-1,0],[0,1],[0,-1]]);
    }
    return moves;
  }

  void applyRaw(Move m) {
    final piece = board[m.from]!;
    final captured = m.isEnPassant ? board[rankOf(m.from) * 8 + fileOf(m.to)] : board[m.to];
    board[m.from] = null;
    if (m.isEnPassant) board[rankOf(m.from) * 8 + fileOf(m.to)] = null;
    board[m.to] = m.promotion != null ? Piece(m.promotion!, piece.white) : piece;
    if (m.castleKing) {
      final home = rankOf(m.from);
      board[home * 8 + 5] = board[home * 8 + 7];
      board[home * 8 + 7] = null;
    }
    if (m.castleQueen) {
      final home = rankOf(m.from);
      board[home * 8 + 3] = board[home * 8 + 0];
      board[home * 8 + 0] = null;
    }
    if (piece.type == 'k') {
      castling.remove(piece.white ? 'K' : 'k');
      castling.remove(piece.white ? 'Q' : 'q');
    }
    void rookGone(int sq) {
      const map = {0: 'Q', 7: 'K', 56: 'q', 63: 'k'};
      final key = map[sq];
      if (key != null) castling.remove(key);
    }
    rookGone(m.from);
    rookGone(m.to);
    if (captured != null && captured.type == 'p') halfmove = 0;
    if (piece.type == 'p' || captured != null) {
      halfmove = 0;
    } else {
      halfmove++;
    }
    epSquare = null;
    if (piece.type == 'p' && (m.to - m.from).abs() == 16) {
      epSquare = (m.from + m.to) ~/ 2;
    }
    if (!whiteToMove) fullmove++;
    whiteToMove = !whiteToMove;
    sanHistory.add('');
    final key = positionKey();
    positionCounts[key] = (positionCounts[key] ?? 0) + 1;
  }

  List<Move> legalMovesFrom(int from) {
    final piece = board[from];
    if (piece == null) return [];
    return pseudoMovesFrom(from).where((m) {
      final copy = clone();
      copy.applyRaw(m);
      return !copy.inCheck(piece.white);
    }).toList();
  }

  List<Move> allLegalMoves() {
    final res = <Move>[];
    for (int i = 0; i < 64; i++) {
      final p = board[i];
      if (p != null && p.white == whiteToMove) res.addAll(legalMovesFrom(i));
    }
    return res;
  }

  bool get isCheckmate => inCheck(whiteToMove) && allLegalMoves().isEmpty;
  bool get isStalemate => !inCheck(whiteToMove) && allLegalMoves().isEmpty;

  bool get isInsufficientMaterial {
    final pieces = <Piece>[];
    for (final p in board) {
      if (p != null && p.type != 'k') pieces.add(p);
    }
    if (pieces.any((p) => p.type == 'p' || p.type == 'r' || p.type == 'q')) return false;
    if (pieces.length <= 1) return true;
    if (pieces.every((p) => p.type == 'b')) {
      final colors = <int>{};
      for (int i = 0; i < 64; i++) {
        final p = board[i];
        if (p != null && p.type == 'b') colors.add((fileOf(i) + rankOf(i)) % 2);
      }
      return colors.length <= 1;
    }
    return false;
  }

  bool get isDraw =>
      isStalemate || isInsufficientMaterial || halfmove >= 100 || (positionCounts[positionKey()] ?? 0) >= 3;
  bool get isGameOver => isCheckmate || isDraw;

  String sanFor(Move m, List<Move> legal) {
    final piece = board[m.from]!;
    final captured = board[m.to] != null || m.isEnPassant;
    String s;
    if (m.castleKing) {
      s = 'O-O';
    } else if (m.castleQueen) {
      s = 'O-O-O';
    } else if (piece.type == 'p') {
      s = captured ? '${filesLetters[fileOf(m.from)]}x${sqName(m.to)}' : sqName(m.to);
      if (m.promotion != null) s += '=${m.promotion!.toUpperCase()}';
    } else {
      final letter = piece.type == 'n' ? 'N' : piece.type.toUpperCase();
      final others = legal.where((o) =>
          o.from != m.from && o.to == m.to && board[o.from]?.type == piece.type).toList();
      var dis = '';
      if (others.isNotEmpty) {
        final sameFile = others.any((o) => fileOf(o.from) == fileOf(m.from));
        final sameRank = others.any((o) => rankOf(o.from) == rankOf(m.from));
        if (!sameFile) {
          dis = filesLetters[fileOf(m.from)];
        } else if (!sameRank) {
          dis = '${rankOf(m.from) + 1}';
        } else {
          dis = sqName(m.from);
        }
      }
      s = '$letter$dis${captured ? 'x' : ''}${sqName(m.to)}';
    }
    final copy = clone();
    copy.applyRaw(m);
    final oppCheck = copy.inCheck(copy.whiteToMove);
    if (oppCheck) s += copy.allLegalMoves().isEmpty ? '#' : '+';
    return s;
  }

  /// Lépés végrehajtása SAN visszaadással.
  String makeMove(Move m) {
    final legal = allLegalMoves();
    final san = sanFor(m, legal);
    applyRaw(m);
    sanHistory[sanHistory.length - 1] = san;
    return san;
  }

  /// Az adott mezőn álló figura támadásai (piros nyilakhoz).
  List<int> attacksFrom(int sq) {
    final piece = board[sq];
    if (piece == null) return [];
    final result = <int>[];
    final f = fileOf(sq), r = rankOf(sq);
    void addTarget(int nf, int nr) {
      if (nf < 0 || nf > 7 || nr < 0 || nr > 7) return;
      final to = nr * 8 + nf;
      final target = board[to];
      if (target == null || target.white != piece.white) result.add(to);
    }
    if (piece.type == 'p') {
      final dir = piece.white ? 1 : -1;
      for (final df in [-1, 1]) {
        final nf = f + df, nr = r + dir;
        if (nf < 0 || nf > 7 || nr < 0 || nr > 7) continue;
        final to = nr * 8 + nf;
        final target = board[to];
        if ((target != null && target.white != piece.white) || epSquare == to) result.add(to);
      }
    } else if (piece.type == 'n') {
      for (final d in const [[1,2],[2,1],[2,-1],[1,-2],[-1,-2],[-2,-1],[-2,1],[-1,2]]) addTarget(f + d[0], r + d[1]);
    } else if (piece.type == 'k') {
      for (int df = -1; df <= 1; df++) {
        for (int dr = -1; dr <= 1; dr++) {
          if (df == 0 && dr == 0) continue;
          addTarget(f + df, r + dr);
        }
      }
    } else {
      final dirs = <List<int>>[];
      if (piece.type == 'b' || piece.type == 'q') dirs.addAll(const [[1,1],[1,-1],[-1,1],[-1,-1]]);
      if (piece.type == 'r' || piece.type == 'q') dirs.addAll(const [[1,0],[-1,0],[0,1],[0,-1]]);
      for (final d in dirs) {
        int nf = f + d[0], nr = r + d[1];
        while (nf >= 0 && nf <= 7 && nr >= 0 && nr <= 7) {
          final target = board[nr * 8 + nf];
          if (target == null) {
            result.add(nr * 8 + nf);
          } else {
            if (target.white != piece.white) result.add(nr * 8 + nf);
            break;
          }
          nf += d[0];
          nr += d[1];
        }
      }
    }
    return result;
  }

  // Creative szerkesztéshez
  void putPieceAt(int sq, Piece piece) {
    board[sq] = piece;
  }
  void removePieceAt(int sq) {
    board[sq] = null;
  }
  void clearCastlingAndEp() {
    castling = {};
    epSquare = null;
    sanHistory = [];
    positionCounts = {positionKey(): 1};
  }
}
