import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:isolate';
import 'dart:math';

import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';

import 'chess_logic.dart';

class EngineResult {
  final String bestUci;
  final List<String> pvUci;
  final int cp; // a lépő fél szemszögéből
  final int? mate;
  const EngineResult(this.bestUci, this.pvUci, this.cp, this.mate);
}

int scoreValue(int cp, int? mate) {
  if (mate != null) {
    final sign = mate > 0 ? 1 : -1;
    return sign * (10000 - min(mate.abs() * 10, 1000));
  }
  return cp;
}

abstract class ChessEngine {
  bool ready = false;
  bool isFallback = false;
  String label = 'Motor indul…';
  Future<void> init();
  Future<EngineResult?> analyse(String fen, {int skill = 20, int movetimeMs = 400});
}

/// Stockfish külső folyamatként (Android / asztali környezet).
/// iOS-en a folyamatindítás nem megengedett, ott a tartalék motor lép.
class StockfishProcessEngine implements ChessEngine {
  @override
  bool ready = false;
  @override
  bool isFallback = false;
  @override
  String label = 'Stockfish csatlakoztatása…';

  Process? _proc;
  final List<String> _pendingLines = [];
  Completer<String>? _lineWaiter;
  int? _skillSet;
  Future<void> _tail = Future.value();

  Future<String> _nextLine() {
    if (_pendingLines.isNotEmpty) return Future.value(_pendingLines.removeAt(0));
    _lineWaiter = Completer<String>();
    return _lineWaiter!.future;
  }

  void _send(String cmd) {
    _proc?.stdin.writeln(cmd);
  }

  Future<String?> _binaryPath() async {
    if (Platform.isAndroid) {
      try {
        final dir = await getApplicationSupportDirectory();
        final target = File('${dir.path}/stockfish');
        if (!await target.exists()) {
          final data = await rootBundle.load('assets/stockfish/stockfish');
          await target.writeAsBytes(data.buffer.asUint8List(), flush: true);
        }
        try {
          await Process.run('chmod', ['+x', target.path]);
        } catch (_) {
          // A chmod nem minden eszközön érhető el; ennek ellenére megpróbáljuk.
        }
        return target.path;
      } catch (_) {
        return null;
      }
    }
    if (Platform.isIOS) return null; // iOS-en nincs folyamatindítás
    // Asztali fejlesztéshez: STOCKFISH_PATH környezeti változó vagy PATH.
    final env = Platform.environment['STOCKFISH_PATH'];
    if (env != null && env.isNotEmpty) return env;
    return 'stockfish';
  }

  @override
  Future<void> init() async {
    final path = await _binaryPath();
    if (path == null) {
      ready = false;
      label = 'Stockfish bináris nem érhető el';
      return;
    }
    try {
      _proc = await Process.start(path, [], mode: ProcessStartMode.normal);
    } catch (_) {
      ready = false;
      label = 'Stockfish nem indult el';
      return;
    }
    _proc!.stdout.transform(utf8.decoder).transform(const LineSplitter()).listen((line) {
      final waiter = _lineWaiter;
      if (waiter != null && !waiter.isCompleted) {
        _lineWaiter = null;
        waiter.complete(line);
      } else {
        _pendingLines.add(line);
      }
    });
    _send('uci');
    // Várunk a 'readyok'-ra időkorláttal.
    final sw = Stopwatch()..start();
    while (sw.elapsedMilliseconds < 8000) {
      final line = await _nextLine().timeout(const Duration(seconds: 8), onTimeout: () => '');
      if (line == 'readyok') break;
      if (line.isEmpty) break;
    }
    _send('isready');
    await _nextLine().timeout(const Duration(seconds: 5), onTimeout: () => 'readyok');
    ready = true;
    label = 'STOCKFISH CSATLAKOZTATVA (helyi motor, offline)';
  }

  @override
  Future<EngineResult?> analyse(String fen, {int skill = 20, int movetimeMs = 400}) {
    final run = _tail.then((_) => _analyseNow(fen, skill: skill, movetimeMs: movetimeMs));
    _tail = run.then((_) {}, onError: (_) {});
    return run;
  }

  Future<EngineResult?> _analyseNow(String fen, {required int skill, required int movetimeMs}) async {
    if (!ready || _proc == null) return null;
    if (_skillSet != skill) {
      _send('setoption name Skill Level value $skill');
      _skillSet = skill;
    }
    _send('position fen $fen');
    _send('go movetime $movetimeMs');
    String? best;
    var cp = 0;
    int? mate;
    var pvUci = <String>[];
    final deadline = DateTime.now().add(Duration(milliseconds: movetimeMs + 5000));
    while (DateTime.now().isBefore(deadline)) {
      final line = await _nextLine().timeout(const Duration(seconds: 6), onTimeout: () => '');
      if (line.startsWith('info') && (line.contains(' score ') || line.contains(' pv '))) {
        final cpMatch = RegExp(r'score cp (-?\d+)').firstMatch(line);
        final mateMatch = RegExp(r'score mate (-?\d+)').firstMatch(line);
        if (cpMatch != null) cp = int.parse(cpMatch.group(1)!);
        if (mateMatch != null) mate = int.parse(mateMatch.group(1)!);
        final pvMatch = RegExp(r' pv (.+)$').firstMatch(line);
        if (pvMatch != null) pvUci = pvMatch.group(1)!.trim().split(RegExp(r'\s+'));
      } else if (line.startsWith('bestmove')) {
        final parts = line.split(RegExp(r'\s+'));
        best = parts.length > 1 ? parts[1] : null;
        break;
      }
      if (line.isEmpty) break;
    }
    if (best == null || best == '(none)') return null;
    if (pvUci.isEmpty || pvUci.first != best) {
      pvUci = [best, ...pvUci.where((x) => x != best)].take(5).toList();
    }
    return EngineResult(best, pvUci, cp, mate);
  }

  Future<void> dispose() async {
    try {
      _send('quit');
      await _proc?.stdin.close();
      _proc?.kill();
    } catch (_) {}
  }
}

// ---------- Beépített tartalék motor (ha nincs Stockfish) ----------

int _evaluate(ChessGame g) {
  const values = {'p': 100, 'n': 320, 'b': 330, 'r': 500, 'q': 900, 'k': 0};
  var score = 0;
  for (int i = 0; i < 64; i++) {
    final p = g.board[i];
    if (p == null) continue;
    var v = values[p.type]!;
    if (p.type == 'p') {
      final adv = p.white ? rankOf(i) : 7 - rankOf(i);
      v += adv * 6;
    }
    if (p.type == 'n') {
      final f = fileOf(i), r = rankOf(i);
      final center = 3 - (f - 3.5).abs() - (3.5 - r).abs();
      v += (center * 4).round();
    }
    score += p.white ? v : -v;
  }
  return g.whiteToMove ? score : -score;
}

int _negamax(ChessGame g, int depth, int alpha, int beta) {
  if (g.isGameOver) {
    if (g.isCheckmate) return -100000 - depth;
    return 0;
  }
  if (depth == 0) return _evaluate(g);
  var best = -1000000000;
  final moves = g.allLegalMoves()
    ..sort((a, b) => 0);
  for (final m in moves) {
    final copy = g.clone();
    copy.applyRaw(m);
    final s = -_negamax(copy, depth - 1, -beta, -alpha);
    if (s > best) best = s;
    if (best > alpha) alpha = best;
    if (alpha >= beta) break;
  }
  return best;
}

Map<String, Object?> _fallbackSearch(Map<String, Object?> args) {
  final fen = args['fen'] as String;
  final skill = args['skill'] as int;
  final game = ChessGame.fromFen(fen);
  final moves = game.allLegalMoves();
  if (moves.isEmpty) return {'best': null};
  final rng = Random();
  if (skill < 20 && rng.nextDouble() < (20 - skill) / 30) {
    final m = moves[rng.nextInt(moves.length)];
    return {'best': m.uci, 'score': 0};
  }
  final depth = skill <= 3 ? 1 : (skill <= 9 ? 2 : 3);
  var bestScore = -1000000000;
  Move? bestMove;
  for (final m in moves) {
    final copy = game.clone();
    copy.applyRaw(m);
    final s = copy.isGameOver ? (copy.isCheckmate ? 100000 : 0) : -_negamax(copy, depth - 1, -1000000000, 1000000000);
    if (s > bestScore) {
      bestScore = s;
      bestMove = m;
    }
  }
  return {'best': bestMove?.uci, 'score': bestScore};
}

class FallbackEngine implements ChessEngine {
  @override
  bool ready = true;
  @override
  bool isFallback = true;
  @override
  String label = 'Beépített tartalék motor aktív';

  @override
  Future<void> init() async {}

  @override
  Future<EngineResult?> analyse(String fen, {int skill = 20, int movetimeMs = 400}) async {
    final res = await Isolate.run(() => _fallbackSearch({'fen': fen, 'skill': skill}));
    final best = res['best'] as String?;
    if (best == null) return null;
    final score = (res['score'] as int?) ?? 0;
    final mate = score.abs() > 90000 ? (score > 0 ? 1 : -1) : null;
    return EngineResult(best, [best], mate != null ? 0 : score, mate);
  }
}

/// Az alkalmazás által használt motor: Stockfish, ha elérhető, különben tartalék.
class EngineService {
  ChessEngine engine = FallbackEngine();
  StockfishProcessEngine? _stockfish;
  bool get ready => engine.ready;
  bool get isFallback => engine.isFallback;
  String get label => engine.label;

  Future<void> init() async {
    final sf = StockfishProcessEngine();
    _stockfish = sf;
    try {
      await sf.init();
    } catch (_) {
      // Fallback marad aktív.
    }
    if (sf.ready) {
      engine = sf;
    } else {
      engine = FallbackEngine();
      engine.label = 'Beépített tartalék motor aktív (Stockfish nem indult el)';
    }
  }

  Future<EngineResult?> analyse(String fen, {int skill = 20, int movetimeMs = 400}) {
    return engine.analyse(fen, skill: skill, movetimeMs: movetimeMs);
  }

  Future<void> dispose() async {
    await _stockfish?.dispose();
  }
}
