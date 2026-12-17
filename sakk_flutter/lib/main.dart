import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:path_provider/path_provider.dart';

import 'board_widget.dart';
import 'chess_logic.dart';
import 'coach.dart';
import 'engine.dart';

void main() {
  runApp(const ChessAssistantApp());
}

class ChessAssistantApp extends StatelessWidget {
  const ChessAssistantApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Chess Assistant',
      debugShowCheckedModeBanner: false,
      theme: ThemeData.dark().copyWith(
        scaffoldBackgroundColor: const Color(0xFF20252D),
        cardColor: const Color(0xFF2B323D),
        colorScheme: const ColorScheme.dark(
          primary: Color(0xFFA8D879),
          surface: Color(0xFF2B323D),
        ),
      ),
      home: const HomeScreen(),
    );
  }
}

class MoveRecord {
  final bool byEngine;
  int? loss;
  String? label;
  String icon = '';
  MoveRecord({required this.byEngine});
}

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  ChessGame game = ChessGame();
  String mode = 'assistant'; // assistant | creative | practice
  bool playerWhite = true;
  int? selected;
  Move? bestMove;
  List<ArrowSpec> arrows = [];
  List<ArrowSpec> userArrows = []; // játékos piros támadás-nyilai
  bool showHints = true;
  bool coachEnabled = true;
  int skill = 11;
  bool creativeWhiteTurn = true;
  Piece? placement;
  bool placementWhite = true;
  bool engineThinking = false;
  int epoch = 0;
  List<MoveRecord> records = [];
  List<String> moveFenStack = [];
  List<String> creativeFenStack = [];
  MoveRecord? pendingCoach;
  Map<String, Object?>? lastCoaching;
  bool statsSaved = false;

  final engine = EngineService();
  String engineLabel = 'Motor indul…';
  String suggestion = 'Stockfish csatlakoztatása…';
  String suggestionTitle = 'AJÁNLOTT LÉPÉS';
  List<String> coachLog = [];
  final chatController = TextEditingController();
  final coachScroll = ScrollController();
  List<Map<String, Object?>> statsHistory = [];

  bool get flipped => !playerWhite;
  bool get isCreative => mode == 'creative';
  bool get isPractice => mode == 'practice';

  @override
  void initState() {
    super.initState();
    _initEngine();
    _loadStats();
  }

  @override
  void dispose() {
    engine.dispose();
    chatController.dispose();
    coachScroll.dispose();
    super.dispose();
  }

  Future<void> _initEngine() async {
    await engine.init();
    if (!mounted) return;
    setState(() => engineLabel = engine.label);
    _requestAnalysis();
  }

  Future<File?> _statsFile() async {
    try {
      final dir = await getApplicationDocumentsDirectory();
      return File('${dir.path}/practice_stats.json');
    } catch (_) {
      return null;
    }
  }

  Future<void> _loadStats() async {
    final file = await _statsFile();
    if (file == null) return;
    try {
      if (await file.exists()) {
        final decoded = jsonDecode(await file.readAsString());
        if (decoded is List) {
          statsHistory = decoded.map((e) => Map<String, Object?>.from(e as Map)).toList();
        }
      }
    } catch (_) {
      statsHistory = [];
    }
  }

  Future<void> _saveStats(Map<String, Object?> entry) async {
    statsHistory.add(entry);
    final file = await _statsFile();
    if (file == null) return;
    try {
      await file.writeAsString(jsonEncode(statsHistory));
    } catch (_) {}
  }

  void _setSuggestion(String t) {
    if (mounted) setState(() => suggestion = t);
  }

  void _appendCoach(String t) {
    if (!mounted) return;
    setState(() => coachLog.add(t));
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (coachScroll.hasClients) {
        coachScroll.animateTo(coachScroll.position.maxScrollExtent,
            duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
      }
    });
  }

  void _invalidate() {
    epoch++;
    engineThinking = false;
  }

  String _resultText() {
    if (game.isCheckmate) return 'Sakkmatt – ${game.whiteToMove ? 'Fekete' : 'Fehér'} nyert.';
    if (game.isStalemate) return 'Patt – döntetlen.';
    if (game.isInsufficientMaterial) return 'Döntetlen – elégtelen figuraanyag.';
    if (game.isDraw) return 'Döntetlen.';
    return 'A játszma véget ért.';
  }

  String _statusText() {
    if (game.isGameOver) return _resultText();
    if (engineThinking) return 'Stockfish gondolkodik…';
    if (isCreative) return 'Következő: ${creativeWhiteTurn ? 'Fehér' : 'Fekete'} (Creative Mode – szabad szerkesztés)';
    if (isPractice) {
      var t = game.whiteToMove == playerWhite ? 'Te következel.' : 'Az ellenfél következik…';
      if (game.inCheck(game.whiteToMove)) t += ' Sakkban vagy!';
      return t;
    }
    var t = game.whiteToMove == playerWhite
        ? 'Te következel – segíthetsz a Stockfish-szal.'
        : 'Az ellenfél következik (rögzítsd a lépését).';
    if (game.inCheck(game.whiteToMove)) t += ' Sakk!';
    return t;
  }

  void _prepareForAnalysis() {
    if (isCreative) {
      final parts = game.fen().split(' ');
      parts[1] = creativeWhiteTurn ? 'w' : 'b';
      parts[2] = '-';
      parts[3] = '-';
      parts[4] = '0';
      parts[5] = '1';
      game.loadFen(parts.join(' '));
    }
  }

  bool _hasBothKings() {
    var kings = 0;
    for (final p in game.board) {
      if (p != null && p.type == 'k') kings++;
    }
    return kings >= 2;
  }

  Future<void> _requestAnalysis({bool forPracticeHint = false}) async {
    if (isPractice && !forPracticeHint) {
      _requestHint();
      return;
    }
    setState(() => bestMove = null);
    if (!engine.ready) {
      _setSuggestion('Stockfish csatlakoztatása…');
      return;
    }
    _prepareForAnalysis();
    if (!isCreative && game.isGameOver) {
      _setSuggestion('A játszma véget ért.');
      setState(() {});
      return;
    }
    if (!_hasBothKings()) {
      _setSuggestion('AZ ÁLLÁS NEM ELEMZHETŐ.\n\nEllenőrizd, hogy mindkét király a táblán van-e, és a figurák elhelyezése szabályos állást alkot-e.');
      return;
    }
    _setSuggestion(forPracticeHint ? 'Tipp: Stockfish gondolkodik…' : 'Stockfish elemzi a pozíciót…');
    final myEpoch = epoch;
    final fen = game.fen();
    final res = await engine.analyse(fen, skill: 20, movetimeMs: 400);
    if (!mounted || myEpoch != epoch || game.fen() != fen) return;
    if (res == null) {
      _setSuggestion('Nem érkezett lépésajánlás.');
      return;
    }
    _showAnalysis(res, hintOnly: isPractice);
  }

  void _showAnalysis(EngineResult res, {bool hintOnly = false}) {
    final from = nameToSq(res.bestUci.substring(0, 2));
    final to = nameToSq(res.bestUci.substring(2, 4));
    final promo = res.bestUci.length > 4 ? res.bestUci[4] : null;
    final tmp = ChessGame.fromFen(game.fen());
    String san = res.bestUci;
    String pieceType = 'p';
    pieceType = tmp.pieceAt(from)?.type ?? 'p';
    try {
      san = tmp.makeMove(Move(from, to, promotion: promo));
    } catch (_) {}
    final prefix = isCreative
        ? 'CREATIVE MODE – rekonstruált állás\n\n'
        : hintOnly
            ? 'EDZŐ TIPPJE\n\n'
            : '';
    final promoText = promo != null ? '\nÁtváltozás: ${pieceNamesHu[promo]}' : '';
    setState(() {
      bestMove = Move(from, to, promotion: promo);
      suggestion = '$prefix'
          'FIGURA: ${pieceNamesHu[pieceType]}\n\n'
          'INDULÁS: ${sqName(from).toUpperCase()}\n'
          'CÉL: ${sqName(to).toUpperCase()}\n\n'
          'Sakkjelölés: $san$promoText\n\n'
          'Állásértékelés: ${fmtEval(res.cp, res.mate)}\n\n'
          'Zöld mező = ajánlott lépés.';
    });
  }

  void _requestHint() {
    if (!engine.ready) {
      _setSuggestion('A Stockfish még nem érhető el.');
      return;
    }
    if (isPractice) {
      if (engineThinking || game.whiteToMove != playerWhite) {
        _setSuggestion('Most az ellenfél következik – mindjárt sorra kerülsz.');
        return;
      }
      if (game.isGameOver) {
        _setSuggestion('A játszma véget ért.');
        return;
      }
      _invalidate();
      setState(() => engineThinking = true);
    }
    _requestAnalysis(forPracticeHint: true);
  }

  String? _applyMove(Move m, {bool byEngine = false}) {
    final fenBefore = game.fen();
    String san;
    try {
      san = game.makeMove(m);
    } catch (_) {
      return null;
    }
    moveFenStack.add(fenBefore);
    if (isPractice) {
      records.add(MoveRecord(byEngine: byEngine));
    }
    setState(() {
      selected = null;
      arrows = [];
      userArrows = [];
      if (!byEngine) bestMove = null;
    });
    if (isPractice && !byEngine) {
      _afterPlayerMovePractice(san, m, fenBefore);
    } else if (isPractice && byEngine) {
      if (game.isGameOver) {
        _finishPractice();
      } else {
        setState(() {});
      }
    } else if (!isPractice) {
      _invalidate();
      _requestAnalysis();
    }
    setState(() {});
    return san;
  }

  Future<void> _afterPlayerMovePractice(String playedSan, Move playedMove, String fenBefore) async {
    if (game.isGameOver) {
      _finishPractice();
      return;
    }
    if (!coachEnabled || !engine.ready) {
      _requestOpponentMove();
      return;
    }
    MoveRecord? record;
    for (var i = records.length - 1; i >= 0; i--) {
      if (!records[i].byEngine && records[i].loss == null) {
        record = records[i];
        break;
      }
    }
    pendingCoach = record;
    setState(() => engineThinking = true);
    _setSuggestion('Edző értékeli a lépésedet…');
    final myEpoch = epoch;
    final moverWhite = game.whiteToMove == false; // a lépést az előző fél tette
    final fenAfter = game.fen();
    final beforeRes = await engine.analyse(fenBefore, skill: 20, movetimeMs: 400);
    final afterRes = await engine.analyse(fenAfter, skill: 20, movetimeMs: 400);
    if (!mounted || myEpoch != epoch) return;
    setState(() => engineThinking = false);
    if (beforeRes == null || afterRes == null) {
      _requestOpponentMove();
      return;
    }
    final bestValue = scoreValue(beforeRes.cp, beforeRes.mate);
    final playedValue = -scoreValue(afterRes.cp, afterRes.mate);
    final loss = (bestValue - playedValue).clamp(0, 100000);
    final isBest = beforeRes.bestUci == playedMove.uci;
    final cls = classifyMove(loss, isBest);
    if (pendingCoach != null) {
      pendingCoach!.loss = loss;
      pendingCoach!.label = cls[0];
      pendingCoach!.icon = cls[1];
    }
    pendingCoach = null;
    final bestFrom = beforeRes.bestUci.substring(0, 2);
    final bestTo = beforeRes.bestUci.substring(2, 4);
    final bestSan = _sanOf(fenBefore, beforeRes.bestUci);
    lastCoaching = {
      'playedSan': playedSan,
      'bestSan': bestSan,
      'loss': loss,
      'label': cls[0],
    };
    final gaveCheck = game.inCheck(game.whiteToMove) && game.whiteToMove != moverWhite;
    final tip = coachTip(
      loss,
      bestSan,
      bestFrom.toUpperCase(),
      bestTo.toUpperCase(),
      gamePhase(game),
      gaveCheck,
    );
    final moveNo = (game.sanHistory.length + 1) ~/ 2;
    _appendCoach('$moveNo. $playedSan — ${cls[0]} (kb. $loss cp veszteség)\n$tip');
    setState(() {
      if (loss >= 100) {
        bestMove = Move(nameToSq(bestFrom), nameToSq(bestTo),
            promotion: beforeRes.bestUci.length > 4 ? beforeRes.bestUci[4] : null);
      } else {
        bestMove = null;
      }
      suggestion = 'EDZŐ VISSZAJELZÉSE\n\n$playedSan — ${cls[0]}\n\n$tip';
    });
    if (!game.isGameOver) {
      _requestOpponentMove();
    } else {
      _finishPractice();
    }
  }

  String _sanOf(String fen, String uci) {
    if (uci.length < 4) return '?';
    final c = ChessGame.fromFen(fen);
    try {
      return c.makeMove(Move(nameToSq(uci.substring(0, 2)), nameToSq(uci.substring(2, 4)),
          promotion: uci.length > 4 ? uci[4] : null));
    } catch (_) {
      return uci;
    }
  }

  Future<void> _requestOpponentMove() async {
    if (!engine.ready || game.isGameOver) {
      setState(() => engineThinking = false);
      return;
    }
    final movetime = skill >= 18 ? 600 : (skill >= 10 ? 450 : 300);
    setState(() => engineThinking = true);
    _setSuggestion('Stockfish gondolkodik a következő lépésen…');
    final myEpoch = epoch;
    final fen = game.fen();
    final res = await engine.analyse(fen, skill: skill, movetimeMs: movetime);
    if (!mounted) return;
    setState(() => engineThinking = false);
    if (myEpoch != epoch) return;
    if (game.isGameOver) {
      _finishPractice();
      return;
    }
    if (res == null) {
      _setSuggestion('A Stockfish nem adott lépést.');
      setState(() {});
      return;
    }
    final from = nameToSq(res.bestUci.substring(0, 2));
    final to = nameToSq(res.bestUci.substring(2, 4));
    _applyMove(Move(from, to, promotion: res.bestUci.length > 4 ? res.bestUci[4] : null), byEngine: true);
  }

  void _finishPractice() {
    setState(() => engineThinking = false);
    _setSuggestion('A JÁTSZMA VÉGET ÉRT\n\n${_resultText()}\n\nA készségértékelést lent, az „Edző és értékelés” fülön találod.');
    _showAssessment(save: true);
  }

  // ---------- Készségértékelés ----------
  Map<String, Object?>? _computeAssessment() {
    final recs = records.where((r) => !r.byEngine && r.loss != null).toList();
    if (recs.isEmpty) return null;
    final losses = recs.map((r) => r.loss! > 1000 ? 1000 : r.loss!).toList();
    final acpl = losses.reduce((a, b) => a + b) / losses.length;
    final rating = estimateRating(acpl);
    return {
      'moves': recs.length,
      'acpl': acpl,
      'rating': rating,
      'category': ratingCategory(rating),
      'accuracy': (100 - acpl / 3).clamp(5, 100).toDouble(),
      'bestPct': 100 * recs.where((r) => r.loss! <= 10).length / recs.length,
      'goodPct': 100 * recs.where((r) => r.loss! <= 60).length / recs.length,
      'blunders': recs.where((r) => r.loss! > 250).length,
      'mistakes': recs.where((r) => r.loss! > 120 && r.loss! <= 250).length,
    };
  }

  void _showAssessment({bool save = false}) {
    final data = _computeAssessment();
    if (data == null) {
      _appendCoach('— KÉSZSÉGFELMÉRÉS —\nMég nincs elég értékelt lépés. Játssz néhány lépést Practice módban (edző bekapcsolva), és itt jelenik meg az összefoglaló.');
      _switchToCoachTab();
      return;
    }
    final acpl = data['acpl'] as double;
    final lines = <String>[
      '— KÉSZSÉGFELMÉRÉS —',
      'Értékelt lépések: ${data['moves']}',
      'Átlagos cp-veszteség (ACPL): ${acpl.toStringAsFixed(1)}',
      'Pontosság: kb. ${(data['accuracy'] as double).round()}%',
      'Legjobb lépések aránya: ${(data['bestPct'] as double).round()}%',
      'Jó vagy jobb lépések: ${(data['goodPct'] as double).round()}%',
      'Nagy hibák: ${data['blunders']}  •  Hibák: ${data['mistakes']}',
      'Becsült játékerő: ~${data['rating']} Elo (${data['category']})',
    ];
    if ((data['blunders'] as int) >= 2) {
      lines.add('Fókusz: kevésbé siess kritikus állásokban. Lépés előtt nézd meg, milyen figurákat fenyeget az ellenfél (lógó figurák ellenőrzése).');
    } else if ((data['mistakes'] as int) >= 2) {
      lines.add('Fókusz: a pontatlan lépések körül összpontosíts. Nézd meg, melyik lépésed után fordult meg hirtelen az értékelés, és tanuld meg a mintát.');
    } else if (acpl <= 30) {
      lines.add('Erős játék! Fókuszálj a tervkészítésre és a pozíciós nyomásra.');
    } else {
      lines.add('Fókusz: próbálj minden lépés előtt legalább egy ellenfél-fenyegetést és egy saját tervet átgondolni.');
    }
    if (statsHistory.isNotEmpty) {
      final trail = statsHistory.skip(statsHistory.length > 5 ? statsHistory.length - 5 : 0).map((g) => '${g['rating']}').join(' → ');
      lines.add('Legutóbbi játékok becsült értéke: $trail');
      lines.add('Összes befejezett gyakorlójáték: ${statsHistory.length}');
    }
    for (final line in lines) {
      _appendCoach(line);
    }
    _switchToCoachTab();
    if (save && isPractice && !statsSaved) {
      statsSaved = true;
      _saveStats({
        'rating': data['rating'],
        'acpl': (acpl * 10).round() / 10,
        'accuracy': (data['accuracy'] as double).round(),
        'moves': data['moves'],
        'result': _resultText(),
      });
    }
  }

  void _switchToCoachTab() {
    try {
      DefaultTabController.of(context).animateTo(1);
    } catch (_) {}
  }

  void _toggleAttackArrows(int sq) {
    final piece = game.board[sq];
    if (piece == null) {
      setState(() => userArrows = []);
      return;
    }
    final has = userArrows.any((a) => a.from == sq);
    setState(() {
      if (has) {
        userArrows.removeWhere((a) => a.from == sq);
      } else {
        for (final t in game.attacksFrom(sq)) {
          userArrows.add(ArrowSpec(sq, t, const Color(0xFFE53935)));
        }
      }
    });
  }

  void _clearUserArrows() {
    if (userArrows.isEmpty) return;
    setState(() => userArrows = []);
  }

  // ---------- Kattintás a táblán ----------
  void _onSquareTap(String sqName_) {
    final sq = nameToSq(sqName_);
    if (isCreative) {
      _creativeTap(sq);
    } else if (isPractice) {
      _practiceTap(sq);
    } else {
      _normalTap(sq);
    }
  }

  void _normalTap(int sq) {
    if (game.isGameOver) return;
    final piece = game.board[sq];
    if (selected == null) {
      if (piece == null || piece.white != game.whiteToMove) return;
      setState(() => selected = sq);
      return;
    }
    if (sq == selected) {
      setState(() => selected = null);
      return;
    }
    if (piece != null && piece.white == game.whiteToMove) {
      setState(() => selected = sq);
      return;
    }
    final candidates = game.legalMovesFrom(selected!).where((m) => m.to == sq).toList();
    if (candidates.isEmpty) {
      setState(() => selected = null);
      return;
    }
    if (candidates.length > 1) {
      _openPromotionDialog(game.whiteToMove, candidates.map((c) => c.promotion ?? 'q').toList(), allowCancel: false, onChoice: (pt) {
        if (pt == null) return;
        final m = candidates.firstWhere((c) => (c.promotion ?? 'q') == pt);
        _applyMove(m);
      });
    } else {
      _applyMove(candidates.first);
    }
  }

  void _practiceTap(int sq) {
    if (engineThinking || game.isGameOver) return;
    if (game.whiteToMove != playerWhite) return;
    _normalTap(sq);
  }

  // ---------- Creative Mode ----------
  void _creativeNormalize() {
    final parts = game.fen().split(' ');
    parts[1] = creativeWhiteTurn ? 'w' : 'b';
    parts[2] = '-';
    parts[3] = '-';
    parts[4] = '0';
    parts[5] = '1';
    game.loadFen(parts.join(' '));
    game.clearCastlingAndEp();
  }

  void _maybePromoteCreative(int sq) {
    final piece = game.board[sq];
    if (piece == null || piece.type != 'p') {
      _requestAnalysis();
      return;
    }
    final rank = rankOf(sq);
    if ((piece.white && rank == 7) || (!piece.white && rank == 0)) {
      _openPromotionDialog(piece.white, const ['q', 'r', 'b', 'n'], allowCancel: true, onChoice: (pt) {
        if (pt != null) {
          game.putPieceAt(sq, Piece(pt, piece.white));
          setState(() {});
        }
        _requestAnalysis();
      });
    } else {
      _requestAnalysis();
    }
  }

  void _placeExtraPiece(int sq) {
    final existing = game.board[sq];
    if (existing != null && existing.type == 'k') {
      _setSuggestion('Királyra nem helyezhetsz figurát – mindkét királynak a táblán kell maradnia.');
      return;
    }
    _invalidate();
    creativeFenStack.add(game.fen());
    game.putPieceAt(sq, placement!);
    _creativeNormalize();
    setState(() {
      selected = null;
      bestMove = null;
      arrows = [];
      userArrows = [];
    });
    _maybePromoteCreative(sq);
  }

  void _creativeTap(int sq) {
    if (placement != null) {
      _placeExtraPiece(sq);
      return;
    }
    final piece = game.board[sq];
    if (selected == null) {
      if (piece == null) return;
      setState(() => selected = sq);
      return;
    }
    if (sq == selected) {
      setState(() => selected = null);
      return;
    }
    _invalidate();
    creativeFenStack.add(game.fen());
    final movingPiece = game.board[selected!];
    game.removePieceAt(selected!);
    game.putPieceAt(sq, movingPiece!);
    _creativeNormalize();
    final target = sq;
    setState(() {
      selected = null;
      bestMove = null;
      arrows = [];
      userArrows = [];
    });
    _maybePromoteCreative(target);
  }

  Future<void> _openPromotionDialog(bool white, List<String> options, {required bool allowCancel, required ValueChanged<String?> onChoice}) async {
    final seen = <String>{};
    final unique = <String>[];
    for (final o in options) {
      if (seen.add(o)) unique.add(o);
    }
    final result = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Gyalogátváltozás'),
        content: Text(allowCancel ? 'A gyalog az utolsó sorba ért. Mivé változzon?' : 'Válaszd ki az új figurát:'),
        actions: [
          for (final pt in unique)
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(pt),
              child: Text('${glyphs[pt]} ${pieceNamesHu[pt]!.toUpperCase()}'),
            ),
          if (allowCancel)
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(null),
              child: const Text('Mégse (maradjon gyalog)'),
            ),
        ],
      ),
    );
    onChoice(result);
  }

  // ---------- Visszavonás / új játszma / módváltás ----------
  void _undoMove() {
    if (isCreative) {
      if (creativeFenStack.isEmpty) return;
      _invalidate();
      final fen = creativeFenStack.removeLast();
      game.loadFen(fen);
      creativeWhiteTurn = game.whiteToMove;
      setState(() {
        selected = null;
        bestMove = null;
        arrows = [];
        userArrows = [];
      userArrows = [];
      });
      _requestAnalysis();
      return;
    }
    if (moveFenStack.isEmpty) return;
    _invalidate();
    final histBefore = List<String>.from(game.sanHistory);
    pendingCoach = null;
    statsSaved = false;
    if (isPractice) {
      // A játékos utolsó lépése előtti álláshoz ugrunk: ha az engine
      // már válaszolt, az ő lépését is töröljük; ha még gondolkodik,
      // csak a játékos lépését vesszük vissza.
      if (game.whiteToMove == playerWhite && moveFenStack.isNotEmpty) {
        game.loadFen(moveFenStack.removeLast());
        if (records.isNotEmpty) records.removeLast();
      }
      if (moveFenStack.isNotEmpty) {
        game.loadFen(moveFenStack.removeLast());
        if (records.isNotEmpty) records.removeLast();
      }
    } else {
      game.loadFen(moveFenStack.removeLast());
      if (records.isNotEmpty) records.removeLast();
    }
    game.sanHistory = histBefore.sublist(
        0, moveFenStack.length > histBefore.length ? histBefore.length : moveFenStack.length);
    setState(() {
      selected = null;
      bestMove = null;
      arrows = [];
      userArrows = [];
    });
    if (isPractice) {
      if (!game.isGameOver && game.whiteToMove != playerWhite) {
        // Biztonsági háló: az engine soha nem ragadhat be nálunk.
        _setSuggestion('Lépés visszavonva. A Stockfish lép újra…');
        _requestOpponentMove();
      } else {
        _setSuggestion('Lépés visszavonva. Te következel.');
      }
    } else {
      _requestAnalysis();
    }
  }

  void _newGame() {
    _invalidate();
    game = ChessGame();
    moveFenStack = [];
    creativeFenStack = [];
    records = [];
    pendingCoach = null;
    statsSaved = false;
    creativeWhiteTurn = true;
    setState(() {
      selected = null;
      bestMove = null;
      arrows = [];
      userArrows = [];
    });
    _appendCoach('—— Új játszma ——');
    if (isPractice) {
      if (!playerWhite) {
        _setSuggestion('Feketével játszol. A Stockfish kezdi a játékot…');
        _requestOpponentMove();
      } else {
        _setSuggestion('Új gyakorlójáték. Te lépsz először – sok sikert!');
      }
    } else {
      _requestAnalysis();
    }
  }

  void _onModeChanged(String newMode) {
    _invalidate();
    setState(() {
      mode = newMode;
      selected = null;
      bestMove = null;
      pendingCoach = null;
      creativeFenStack = [];
      moveFenStack = [];
      records = [];
      statsSaved = false;
      arrows = [];
      userArrows = [];
      placement = null;
      suggestionTitle = isPractice ? 'EDZŐ TIPPJE' : 'AJÁNLOTT LÉPÉS';
    });
    if (isCreative) creativeWhiteTurn = game.whiteToMove;
    final label = newMode == 'creative' ? 'Creative Mode' : (newMode == 'practice' ? 'Practice Mode' : 'Asszisztens');
    _appendCoach('—— Mód: $label ——');
    if (isPractice) {
      _setSuggestion('Practice Mode\n\nTe játszol a Stockfish ellen.\nÁllítsd be a nehézséget lent, és lépj bátran!');
      if (!game.isGameOver && game.whiteToMove != playerWhite) {
        _requestOpponentMove();
      }
    } else {
      _requestAnalysis();
    }
  }

  String get _difficultyText {
    const presets = [
      [0, 2, 'Nagyon kezdő (~400 Elo)'],
      [3, 6, 'Kezdő (~800 Elo)'],
      [7, 10, 'Haladó kezdő (~1200 Elo)'],
      [11, 14, 'Középhaladó (~1600 Elo)'],
      [15, 17, 'Erős játékos (~2000 Elo)'],
      [18, 20, 'Mester szint (~2400+ Elo)'],
    ];
    for (final p in presets) {
      if (skill >= (p[0] as int) && skill <= (p[1] as int)) return 'Szint $skill/20 — ${p[2]}';
    }
    return 'Szint $skill/20';
  }

  // ---------- Chat ----------
  Future<void> _askCoach() async {
    final q = chatController.text.trim();
    if (q.isEmpty) return;
    chatController.clear();
    _appendCoach('Te kérdezted: $q');
    if (!engine.ready) {
      _appendCoach('A Stockfish még nem érhető el.');
      return;
    }
    _prepareForAnalysis();
    if (!_hasBothKings()) {
      _appendCoach('Ebben az állásban a Stockfish nem tud elemezni (pl. hiányzó király).');
      return;
    }
    setState(() => engineThinking = true);
    _appendCoach('A Stockfish edző gondolkodik a válaszon…');
    final myEpoch = epoch;
    final fen = game.fen();
    final res = await engine.analyse(fen, skill: 20, movetimeMs: 600);
    if (!mounted) return;
    setState(() => engineThinking = false);
    if (myEpoch != epoch) return;
    if (res == null) {
      _appendCoach('A Stockfish nem adott válaszlépést ehhez az álláshoz.');
      setState(() {});
      return;
    }
    _handleExplain(res, q);
  }

  void _handleExplain(EngineResult res, String question) {
    final q = question.toLowerCase();
    const huWords = ['miért', 'melyik', 'hogyan', 'fenyeget', 'legjobb', 'ajánl', 'ütés', 'sakk', 'lépés', 'az én'];
    const enWords = ['why', 'what', 'how', 'which', 'threat', 'best', 'capture', 'recommend', 'my move'];
    final english = enWords.any((w) => q.contains(w)) && !huWords.any((w) => q.contains(w));
    final names = english ? pieceNamesEn : pieceNamesHu;
    final from = nameToSq(res.bestUci.substring(0, 2));
    final to = nameToSq(res.bestUci.substring(2, 4));
    final promo = res.bestUci.length > 4 ? res.bestUci[4] : null;
    final tmp = ChessGame.fromFen(game.fen());
    var san = res.bestUci;
    var pieceType = 'p';
    String? capturedType;
    var givesCheck = false;
    try {
      capturedType = tmp.board[to]?.type;
      pieceType = tmp.pieceAt(from)?.type ?? 'p';
      san = tmp.makeMove(Move(from, to, promotion: promo));
      givesCheck = tmp.inCheck(tmp.whiteToMove);
    } catch (_) {}
    // PV SAN vonal a temp táblán újraszámolva
    final pvSans = <String>[];
    final pvGame = ChessGame.fromFen(game.fen());
    for (final u in res.pvUci) {
      if (u.length < 4) break;
      try {
        pvSans.add(pvGame.makeMove(Move(nameToSq(u.substring(0, 2)), nameToSq(u.substring(2, 4)),
            promotion: u.length > 4 ? u[4] : null)));
      } catch (_) {
        break;
      }
    }
    if (pvSans.isEmpty) pvSans.add(san);
    final reasons = <String>[];
    if (capturedType != null) {
      final cap = names[capturedType] ?? '?';
      reasons.add(english ? 'it captures a $cap' : 'üt egy ${cap[0].toLowerCase()}${cap.substring(1)} figurát');
    }
    if (givesCheck) {
      reasons.add(english ? 'it gives check, so the enemy king must react' : 'sakkot ad, az ellenfél királyának reagálnia kell');
    }
    if (promo != null) {
      reasons.add(english ? 'it promotes the pawn to a ${names[promo]}' : 'gyalogátváltozás történik: ${names[promo]}');
    }
    if (reasons.isEmpty) {
      reasons.add(english
          ? "it strongly improves the position and your pieces' activity"
          : 'pozíciósan erős, javítja a figuráid aktivitását');
    }
    final lines = <String>[];
    final mineQ = ['my move', 'my last', 'i played', 'az én lépésem', 'saját lépésem', 'mit léptem', 'miért léptem']
        .any((w) => q.contains(w));
    if (mineQ && lastCoaching != null) {
      final c = lastCoaching!;
      lines.add(english
          ? 'About your last move (${c['playedSan']}): it was rated “${c['label']}” (about ${c['loss']} cp loss). The stronger move was ${c['bestSan']}.'
          : 'A ${c['playedSan']} lépésedet így értékeltem: „${c['label']}” (kb. ${c['loss']} cp veszteség). Erősebb lett volna: ${c['bestSan']}.');
    }
    if (english) {
      lines.add('Stockfish coach: I recommend $san (${names[pieceType]} ${sqName(from)}→${sqName(to)}) because ${reasons.join('; ')}.');
      if (pvSans.length > 1) lines.add('Likely continuation: ${pvSans.join(' → ')}.');
      lines.add('Evaluation for the side to move: ${fmtEval(res.cp, res.mate)}.');
      lines.add('The green arrow shows the recommended move; the orange arrow shows the likely reply.');
    } else {
      lines.add('Stockfish edző: Azért ajánlom a(z) $san lépést (${names[pieceType]} ${sqName(from)}→${sqName(to)}), mert ${reasons.join('; ')}.');
      if (pvSans.length > 1) lines.add('Várható folytatás: ${pvSans.join(' → ')}.');
      lines.add('Értékelés a lépő félnek: ${fmtEval(res.cp, res.mate)}.');
      lines.add('A zöld nyíl az ajánlott lépést, a narancssárga a valószínű folytatást mutatja.');
    }
    for (final line in lines) {
      _appendCoach(line);
    }
    setState(() {
      arrows = [ArrowSpec(from, to, const Color(0xFF70B94C))];
      if (res.pvUci.length > 1 && res.pvUci[1].length >= 4) {
        arrows.add(ArrowSpec(
          nameToSq(res.pvUci[1].substring(0, 2)),
          nameToSq(res.pvUci[1].substring(2, 4)),
          const Color(0xFFE0A83C),
        ));
      }
      suggestion = 'EDZŐ VÁLASZA\n\n$san (${sqName(from)}→${sqName(to)})\n\n'
          'Zöld nyíl = ajánlott lépés\nNarancssárga nyíl = folytatás\n\n'
          'A részletes magyarázat az „Edző és értékelés” fülön olvasható.';
    });
  }

  void _onColorChanged(String? v) {
    if (v == null) return;
    final newWhite = v == 'w';
    if (isPractice && game.sanHistory.isNotEmpty) {
      setState(() => playerWhite = newWhite);
      _newGame();
      return;
    }
    setState(() {
      playerWhite = newWhite;
      selected = null;
      bestMove = null;
    });
    if (!isPractice) {
      _invalidate();
      _requestAnalysis();
    }
  }

  String get _modeNote {
    if (isPractice) return 'PRACTICE MODE – Játsz a Stockfish ellen a beállított nehézségen. Az edző minden lépésedet értékeli.';
    if (isCreative) return 'CREATIVE MODE AKTÍV – Kattints egy figurára, majd a célmezőre. Extra figurát a lenti panelből helyezhetsz fel.';
    return 'Asszisztens mód – szabályos sakk-lépések, Stockfish-ajánlással';
  }

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('CHESS ASSISTANT'),
          actions: [
            IconButton(
              icon: const Icon(Icons.refresh),
              tooltip: 'Ajánlás frissítése',
              onPressed: isPractice ? null : () => _requestAnalysis(),
            ),
          ],
        ),
        body: ListView(
          padding: const EdgeInsets.all(12),
          children: [
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Wrap(
                  spacing: 12,
                  runSpacing: 8,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    const Text('Saját szín:'),
                    DropdownButton<String>(
                      value: playerWhite ? 'w' : 'b',
                      items: const [
                        DropdownMenuItem(value: 'w', child: Text('Fehér')),
                        DropdownMenuItem(value: 'b', child: Text('Fekete')),
                      ],
                      onChanged: _onColorChanged,
                    ),
                    const Text('Mód:'),
                    DropdownButton<String>(
                      value: mode,
                      items: const [
                        DropdownMenuItem(value: 'assistant', child: Text('Asszisztens')),
                        DropdownMenuItem(value: 'creative', child: Text('Creative Mode')),
                        DropdownMenuItem(value: 'practice', child: Text('Practice Mode')),
                      ],
                      onChanged: (v) {
                        if (v != null) _onModeChanged(v);
                      },
                    ),
                    ElevatedButton(onPressed: _undoMove, child: const Text('Visszavonás')),
                    ElevatedButton(onPressed: _newGame, child: const Text('Új játszma')),
                    ElevatedButton(
                      onPressed: isPractice ? null : () => _requestAnalysis(),
                      child: const Text('Ajánlás frissítése'),
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: AspectRatio(
                aspectRatio: 1,
                child: ChessBoard(
                  game: game,
                  flipped: flipped,
                  selected: selected,
                  bestMove: bestMove,
                  showHints: showHints,
                  arrows: [...arrows, ...userArrows],
                  onSquareTap: _onSquareTap,
                  onSquareLongPress: (name) => _toggleAttackArrows(nameToSq(name)),
                ),
              ),
            ),
            Text(
              _statusText(),
              style: const TextStyle(color: Color(0xFFA8D879), fontWeight: FontWeight.bold, fontSize: 16),
            ),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(suggestionTitle, style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
                    const SizedBox(height: 8),
                    SizedBox(
                      height: 150,
                      child: SingleChildScrollView(child: Text(suggestion)),
                    ),
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('MÓD BEÁLLÍTÁSOK', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
                    const SizedBox(height: 8),
                    Row(
                      children: [
                        const Text('Következő (Creative):'),
                        const SizedBox(width: 10),
                        DropdownButton<String>(
                          value: creativeWhiteTurn ? 'w' : 'b',
                          items: const [
                            DropdownMenuItem(value: 'w', child: Text('Fehér')),
                            DropdownMenuItem(value: 'b', child: Text('Fekete')),
                          ],
                          onChanged: isCreative
                              ? (v) {
                                  if (v == null) return;
                                  _invalidate();
                                  setState(() {
                                    creativeWhiteTurn = v == 'w';
                                    selected = null;
                                    bestMove = null;
                                    arrows = [];
        userArrows = [];
      userArrows = [];
                                  });
                                  _creativeNormalize();
                                  _requestAnalysis();
                                }
                              : null,
                        ),
                      ],
                    ),
                    const Text('Stockfish nehézségi szint (Practice):'),
                    Slider(
                      value: skill.toDouble(),
                      min: 0,
                      max: 20,
                      divisions: 20,
                      onChanged: isPractice ? (v) => setState(() => skill = v.round()) : null,
                    ),
                    Text(_difficultyText, style: const TextStyle(color: Color(0xFFA8D879), fontWeight: FontWeight.bold)),
                    SwitchListTile(
                      title: const Text('Edzői visszajelzés és tanítás (Practice)'),
                      value: coachEnabled,
                      onChanged: isPractice ? (v) => setState(() => coachEnabled = v) : null,
                    ),
                    SwitchListTile(
                      title: const Text('Zöld lépésajánlás mutatása'),
                      value: showHints,
                      onChanged: (v) => setState(() => showHints = v),
                    ),
                    Wrap(
                      spacing: 8,
                      children: [
                        ElevatedButton(onPressed: isCreative ? null : _requestHint, child: const Text('Tipp kérése')),
                        ElevatedButton(
                          onPressed: isPractice ? () => _showAssessment() : null,
                          child: const Text('Készségértékelés'),
                        ),
                        OutlinedButton(
                          onPressed: _clearUserArrows,
                          child: const Text('Nyilak törlése'),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('EXTRA FIGURA FELHELYEZÉS (Creative)', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
                    const SizedBox(height: 8),
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      crossAxisAlignment: WrapCrossAlignment.center,
                      children: [
                        DropdownButton<String>(
                          value: placementWhite ? 'w' : 'b',
                          items: const [
                            DropdownMenuItem(value: 'w', child: Text('Fehér')),
                            DropdownMenuItem(value: 'b', child: Text('Fekete')),
                          ],
                          onChanged: isCreative
                              ? (v) {
                                  if (v == null) return;
                                  setState(() {
                                    placementWhite = v == 'w';
                                    if (placement != null) {
                                      placement = Piece(placement!.type, placementWhite);
                                    }
                                  });
                                }
                              : null,
                        ),
                        for (final t in const ['q', 'r', 'b', 'n', 'p'])
                          OutlinedButton(
                            style: placement != null && placement!.type == t
                                ? OutlinedButton.styleFrom(backgroundColor: const Color(0xFF3D5A2A))
                                : null,
                            onPressed: isCreative
                                ? () {
                                    final cand = Piece(t, placementWhite);
                                    setState(() {
                                      placement = (placement != null && placement!.type == t && placement!.white == placementWhite) ? null : cand;
                                    });
                                    if (placement != null) {
                                      _setSuggestion('Felhelyezés: ${pieceNamesHu[t]} (${placementWhite ? 'Fehér' : 'Fekete'})\n\nMost kattints egy táblamezőre a felhelyezéshez.');
                                    }
                                  }
                                : null,
                            child: Text('${glyphs[t]} ${pieceNamesHu[t]}'),
                          ),
                      ],
                    ),
                    const SizedBox(height: 4),
                    const Text(
                      'Kattints egy figurára fent, majd a táblán a célmezőre a felhelyezéshez.',
                      style: TextStyle(color: Colors.grey, fontSize: 12),
                    ),
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  children: [
                    const TabBar(
                      tabs: [
                        Tab(text: 'Lépéselőzmény'),
                        Tab(text: 'Edző és értékelés'),
                      ],
                    ),
                    SizedBox(
                      height: 340,
                      child: TabBarView(
                        children: [
                          ListView.builder(
                            itemCount: game.sanHistory.length,
                            itemBuilder: (context, i) {
                              final num = i ~/ 2 + 1;
                              final san = game.sanHistory[i];
                              final text = i % 2 == 0 ? '$num. $san' : '$num... $san';
                              final rec = i < records.length ? records[i] : null;
                              return ListTile(
                                dense: true,
                                title: Text(rec != null && rec.icon.isNotEmpty ? '$text  ${rec.icon}' : text),
                              );
                            },
                          ),
                          Column(
                            children: [
                              Expanded(
                                child: ListView.builder(
                                  controller: coachScroll,
                                  itemCount: coachLog.length,
                                  itemBuilder: (context, i) => Padding(
                                    padding: const EdgeInsets.symmetric(vertical: 4),
                                    child: Text(coachLog[i]),
                                  ),
                                ),
                              ),
                              const SizedBox(height: 6),
                              const Align(
                                alignment: Alignment.centerLeft,
                                child: Text(
                                  'Kérdezz a Stockfish edzőtől – pl. „Miért ezt a lépést ajánlod?”',
                                  style: TextStyle(color: Colors.grey, fontSize: 12),
                                ),
                              ),
                              const SizedBox(height: 6),
                              Row(
                                children: [
                                  Expanded(
                                    child: TextField(
                                      controller: chatController,
                                      decoration: const InputDecoration(
                                        hintText: 'Írj üzenetet a Stockfish edzőnek…',
                                        border: OutlineInputBorder(),
                                      ),
                                      onSubmitted: (_) => _askCoach(),
                                    ),
                                  ),
                                  const SizedBox(width: 8),
                                  ElevatedButton(onPressed: _askCoach, child: const Text('Kérdezz')),
                                ],
                              ),
                            ],
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 8),
            Text(engineLabel, style: const TextStyle(color: Colors.grey, fontSize: 12)),
            const SizedBox(height: 2),
            Text(_modeNote, style: const TextStyle(color: Colors.grey, fontSize: 12)),
          ],
        ),
      ),
    );
  }
}
