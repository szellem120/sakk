// Chess Assistant – mobil verzió (iOS / Android PWA + Capacitor)
// Teljesen offline: helyi Stockfish WASM motor, nincs hálózati hívás.
import { Chess } from './chess.js';

const $ = (id) => document.getElementById(id);
const GLYPH = { k: '♚', q: '♛', r: '♜', b: '♝', n: '♞', p: '♟' };
const NAME_HU = { k: 'Király', q: 'Vezér', r: 'Bástya', b: 'Futó', n: 'Huszár', p: 'Gyalog' };
const NAME_EN = { k: 'king', q: 'queen', r: 'rook', b: 'bishop', n: 'knight', p: 'pawn' };
const FILES = 'abcdefgh';
const VALUES = { p: 100, n: 320, b: 330, r: 500, q: 900, k: 0 };

function turnOf(fen) { return fen.split(' ')[1] || 'w'; }
function sqName(sq) { return sq; }
function parseSq(sq) { return { f: FILES.indexOf(sq[0]), r: sq.charCodeAt(1) - 49 }; }
function fmtEval(mate, cp) {
  if (mate !== null && mate !== undefined) return `Matt: ${mate > 0 ? '+' : ''}${mate}`;
  return `${(cp / 100 >= 0 ? '+' : '') + (cp / 100).toFixed(2)}`;
}
function scoreVal(cp, mate) {
  if (mate !== null && mate !== undefined) return (mate > 0 ? 1 : -1) * (10000 - Math.min(Math.abs(mate) * 10, 1000));
  return cp || 0;
}
function classify(loss, isBest) {
  if (loss <= 10) return isBest ? ['Legjobb lépés', '★'] : ['Kiváló lépés', '★'];
  if (loss <= 30) return ['Kiváló lépés', '✓'];
  if (loss <= 60) return ['Jó lépés', '✓'];
  if (loss <= 120) return ['Pontatlan lépés', '?'];
  if (loss <= 250) return ['Hiba', '✕'];
  return ['Nagy hiba', '✕'];
}
function estimateRating(acpl) {
  const pts = [[0,2300],[15,2050],[30,1900],[50,1750],[80,1600],[120,1450],[180,1280],[250,1120],[350,950],[500,800],[800,650]];
  if (acpl <= 0) return pts[0][1];
  for (let i = 0; i < pts.length - 1; i++) {
    const [x1, y1] = pts[i], [x2, y2] = pts[i + 1];
    if (acpl <= x2) return Math.round(y1 + ((acpl - x1) / (x2 - x1)) * (y2 - y1));
  }
  return 650;
}
function ratingCategory(r) {
  if (r < 1000) return 'Kezdő';
  if (r < 1300) return 'Haladó kezdő';
  if (r < 1600) return 'Középhaladó';
  if (r < 1900) return 'Erős amatőr';
  if (r < 2100) return 'Tapasztalt játékos';
  return 'Versenyző szint';
}
function gamePhase(chess) {
  let material = 0;
  for (const row of chess.board()) for (const p of row) if (p && p.type !== 'k') material++;
  if (parseInt(chess.fen().split(' ')[5] || '1', 10) <= 10 && material >= 28) return 'megnyitás';
  if (material <= 12) return 'végjáték';
  return 'középjáték';
}
function coachTip(loss, bestSan, from, to, phase, gaveCheck) {
  let base;
  if (loss <= 30) base = 'Szép munka, ez erős lépés volt.';
  else if (loss <= 60) base = 'Jó lépés, az állásod stabil maradt.';
  else if (loss <= 120) base = `Figyelj: a ${bestSan} (${from}→${to}) még jobb lett volna. Lépés előtt nézd meg az ellenfél fenyegetéseit is.`;
  else if (loss <= 250) base = `Hiba történt. A legerősebb folytatás a ${bestSan} (${from}→${to}) lett volna.`;
  else base = `Ez nagy hiba volt. A ${bestSan} (${from}→${to}) megőrizte volna az állásod. Kritikus helyzetekben lassíts le, és ellenőrizd a figuravédelmeket.`;
  if (loss > 60) {
    const tips = {
      'megnyitás': ' Megnyitási tipp: fejleszd ki a figuráidat, és óvd a királyodat.',
      'középjáték': ' Középjátéki tipp: keress fenyegetéseket és gyenge pontokat.',
      'végjáték': ' Végjátéki tipp: aktivizáld a királyodat, és nyomulj a gyalogokkal.',
    };
    base += tips[phase] || '';
  }
  if (gaveCheck && loss <= 60) base += ' Ellenőrzést adtál, ami jó nyomásgyakorlás lehet.';
  return base;
}

// ---------- Beépített tartalék motor (ha a Stockfish WASM nem indul) ----------
const PST = {
  p: [0,0,0,0,0,0,0,0, 5,10,10,-20,-20,10,10,5, 5,-5,-10,0,0,-10,-5,5, 0,0,0,20,20,0,0,0, 5,5,10,25,25,10,5,5, 10,10,20,30,30,20,10,10, 50,50,50,50,50,50,50,50, 0,0,0,0,0,0,0,0],
  n: [-50,-40,-30,-30,-30,-30,-40,-50, -40,-20,0,5,5,0,-20,-40, -30,5,10,15,15,10,5,-30, -30,0,15,20,20,15,0,-30, -30,5,15,20,20,15,5,-30, -30,0,10,15,15,10,0,-30, -40,-20,0,0,0,0,-20,-40, -50,-40,-30,-30,-30,-30,-40,-50],
  k: [0,0,0,0,0,0,0,0, 0,0,0,0,0,0,0,0, 10,10,10,-10,-10,10,10,10, 15,15,5,-15,-15,5,15,15, 20,20,10,-20,-20,10,20,20, 25,25,10,-25,-25,10,25,25, 30,30,10,-30,-30,10,30,30, 0,0,0,0,0,0,0,0],
};
function evalBoard(chess) {
  let score = 0;
  const rows = chess.board();
  for (let r = 0; r < 8; r++) for (let f = 0; f < 8; f++) {
    const p = rows[r][f];
    if (!p) continue;
    const rankIdx = p.color === 'w' ? 7 - r : r;
    const idx = rankIdx * 8 + f;
    const pst = (PST[p.type] || new Array(64).fill(0))[p.color === 'w' ? idx : (7 - rankIdx) * 8 + f];
    const v = VALUES[p.type] + pst;
    score += p.color === 'w' ? v : -v;
  }
  return turnOf(chess.fen()) === 'w' ? score : -score;
}
function negamax(chess, depth, alpha, beta) {
  if (depth === 0 || chess.isGameOver()) {
    if (chess.isCheckmate()) return -100000 - depth;
    if (chess.isDraw() || chess.isStalemate()) return 0;
    return evalBoard(chess);
  }
  let best = -Infinity;
  const moves = chess.moves({ verbose: true }).sort((a, b) => (VALUES[b.captured || 'p'] || 0) - (VALUES[a.captured || 'p'] || 0));
  for (const m of moves) {
    chess.move({ from: m.from, to: m.to, promotion: m.promotion || 'q' });
    const s = -negamax(chess, depth - 1, -beta, -alpha);
    chess.undo();
    if (s > best) best = s;
    if (best > alpha) alpha = best;
    if (alpha >= beta) break;
  }
  return best;
}
function fallbackAnalyse(chess, skill) {
  const moves = chess.moves({ verbose: true });
  if (!moves.length) return null;
  if (skill < 20 && Math.random() < (20 - skill) / 30) {
    const m = moves[Math.floor(Math.random() * moves.length)];
    return { best: { from: m.from, to: m.to, promotion: m.promotion }, pv: [m.san], score: 0 };
  }
  const depth = skill <= 3 ? 1 : skill <= 9 ? 2 : 3;
  let bestScore = -Infinity, bestMove = moves[0];
  for (const m of moves) {
    chess.move({ from: m.from, to: m.to, promotion: m.promotion || 'q' });
    const s = chess.isGameOver() ? (chess.isCheckmate() ? 100000 : 0) : -negamax(chess, depth - 1, -Infinity, Infinity);
    chess.undo();
    if (s > bestScore) { bestScore = s; bestMove = m; }
  }
  return { best: { from: bestMove.from, to: bestMove.to, promotion: bestMove.promotion }, pv: [bestMove.san], score: bestScore };
}

// ---------- Motor kezelés (Stockfish WASM, soros feladatsorral) ----------
const Engine = {
  worker: null, ready: false, fallback: true, chain: Promise.resolve(), skillSet: null,
  init(onReady) {
    try {
      const w = new Worker(new URL('./stockfish-nnue-16-single.js', import.meta.url), { type: 'classic' });
      this.worker = w;
      let done = false;
      const timeout = setTimeout(() => { if (!done) { done = true; this.useFallback(onReady); } }, 8000);
      w.onmessage = (e) => {
        const line = String(e.data).trim();
        if (line === 'readyok' && !done) {
          done = true; clearTimeout(timeout);
          this.ready = true; this.fallback = false;
          onReady(true);
          this._resolveLine(line);
        } else {
          this._resolveLine(line);
        }
      };
      w.onerror = () => { if (!done) { done = true; clearTimeout(timeout); this.useFallback(onReady); } };
      w.postMessage('uci');
      setTimeout(() => { if (!done) w.postMessage('isready'); }, 300);
    } catch (err) {
      this.useFallback(onReady);
    }
  },
  useFallback(onReady) {
    this.ready = true; this.fallback = true;
    if (onReady) onReady(false);
  },
  _lineWaiter: null,
  _resolveLine(line) {
    if (this._lineWaiter) this._lineWaiter(line);
  },
  // Egy UCI elemzés futtatása: {best uci, pv uci[], cp (lépő fél), mate|null}
  analyse(fen, { skill = 20, movetime = 400 } = {}) {
    const task = async () => {
      if (this.fallback || !this.worker) {
        const c = new Chess(fen);
        const r = fallbackAnalyse(c, skill);
        if (!r) return null;
        const tmp = new Chess(fen);
        const pv = [];
        let cur = tmp;
        try {
          const mv = cur.move({ from: r.best.from, to: r.best.to, promotion: r.best.promotion || 'q' });
          pv.push(mv.san);
        } catch (e) { /* ignore */ }
        const mate = Math.abs(r.score) > 90000 ? (r.score > 0 ? 1 : -1) : null;
        return { bestUci: r.best.from + r.best.to + (r.best.promotion || ''), pvUci: [], pvSan: pv, cp: mate ? 0 : r.score, mate };
      }
      return await new Promise((resolve) => {
        let infos = [];
        const delegate = (line) => {
          if (line.startsWith('info') && (line.includes(' score '))) infos.push(line);
          if (line.startsWith('bestmove')) {
            this._lineWaiter = null;
            const uci = line.split(' ')[1];
            let cp = 0, mate = null, pvUci = [];
            const last = infos[infos.length - 1] || '';
            const mCp = last.match(/score cp (-?\d+)/);
            const mMate = last.match(/score mate (-?\d+)/);
            if (mCp) cp = parseInt(mCp[1], 10);
            if (mMate) mate = parseInt(mMate[1], 10);
            const mPv = last.match(/ pv (.+)$/);
            if (mPv) pvUci = mPv[1].trim().split(/\s+/);
            if (uci && uci !== '(none)') pvUci = [uci, ...pvUci.filter((x) => x !== uci)].slice(0, 5);
            resolve(uci && uci !== '(none)' ? { bestUci: uci, pvUci, pvSan: [], cp, mate } : null);
          }
        };
        this._lineWaiter = delegate;
        if (this.skillSet !== skill) {
          this.worker.postMessage(`setoption name Skill Level value ${skill}`);
          this.skillSet = skill;
        }
        this.worker.postMessage(`position fen ${fen}`);
        this.worker.postMessage(`go movetime ${movetime}`);
        setTimeout(() => { if (this._lineWaiter === delegate) { this._lineWaiter = null; resolve(null); } }, movetime + 4000);
      });
    };
    const run = this.chain.then(task, task);
    this.chain = run.then(() => {}, () => {});
    return run;
  },
};

// ---------- Állapot ----------
let chess = new Chess();
let mode = 'assistant';
let playerColor = 'w';
let selected = null;
let bestMove = null;      // {from,to,promotion}
let arrows = [];          // {from,to,color}
let engineThinking = false;
let epoch = 0;
let creativeUndo = [];
let moveRecords = [];     // {by:'player'|'engine', loss, label, icon}
let pendingCoach = null;
let lastCoaching = null;
let placement = null;     // {type,color} vagy null
let statsSaved = false;

const el = {};
['board','arrows','arrowLines','status','suggestion','suggestionTitle','history','coachLog',
 'colorSel','modeSel','turnSel','skillRange','difficultyLabel','coachChk','hintChk','hintBtn',
 'assessmentBtn','undoBtn','newBtn','refreshBtn','engineStatus','modeNote','creativeTurnRow',
 'placementColorSel','paletteButtons','paletteCard','promoModal','promoButtons','promoCancel',
 'chatForm','chatInput','tabMoves','tabCoach','tabMovesBtn','tabCoachBtn'].forEach((id) => { el[id] = $(id); });

function isFlipped() { return playerColor === 'b'; }
function turnColor() { return turnOf(chess.fen()); }
function invalidate() { epoch++; engineThinking = false; }
function setSuggestion(t) { el.suggestion.textContent = t; }
function appendCoach(t) {
  el.coachLog.textContent += (el.coachLog.textContent ? '\n\n' : '') + t;
  el.coachLog.scrollTop = el.coachLog.scrollHeight;
}
function clearArrows() { arrows = []; }

function displaySquares() {
  const out = [];
  for (let dr = 0; dr < 8; dr++) for (let df = 0; df < 8; df++) {
    const f = isFlipped() ? 7 - df : df;
    const r = isFlipped() ? dr : 7 - dr;
    out.push({ sq: FILES[f] + (r + 1), f, r, df, dr });
  }
  return out;
}
function sqToDisplay(sq) {
  const { f, r } = parseSq(sq);
  return isFlipped() ? { df: 7 - f, dr: r } : { df: f, dr: 7 - r };
}

function renderBoard() {
  const legalTargets = new Set();
  if (selected) for (const m of chess.moves({ square: selected, verbose: true })) legalTargets.add(m.to);
  const showBest = el.hintChk.checked && bestMove;
  el.board.innerHTML = '';
  for (const cell of displaySquares()) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'square ' + (((cell.f + cell.r) % 2 === 0) ? 'dark' : 'light');
    btn.dataset.sq = cell.sq;
    if (cell.sq === selected) btn.classList.add('selected');
    if (showBest && cell.sq === bestMove.from) btn.classList.add('best-from');
    if (showBest && cell.sq === bestMove.to) btn.classList.add('best-to');
    const piece = chess.get(cell.sq);
    if (piece) {
      const span = document.createElement('span');
      span.textContent = GLYPH[piece.type];
      span.className = piece.color === 'w' ? 'piece-w' : 'piece-b';
      btn.appendChild(span);
    }
    if (legalTargets.has(cell.sq)) {
      const dot = document.createElement('span');
      dot.className = 'dot';
      btn.appendChild(dot);
    }
    if (cell.df === 0) {
      const c = document.createElement('span');
      c.className = 'coord-rank'; c.textContent = String(cell.r + 1); btn.appendChild(c);
    }
    if (cell.dr === 7) {
      const c = document.createElement('span');
      c.className = 'coord-file'; c.textContent = FILES[cell.f]; btn.appendChild(c);
    }
    btn.addEventListener('click', () => onSquareTap(cell.sq));
    el.board.appendChild(btn);
  }
  renderArrows();
}

function renderArrows() {
  el.arrowLines.innerHTML = '';
  for (const a of arrows) {
    const f = sqToDisplay(a.from), t = sqToDisplay(a.to);
    const x1 = (f.df + 0.5) * 100, y1 = (f.dr + 0.5) * 100;
    const x2 = (t.df + 0.5) * 100, y2 = (t.dr + 0.5) * 100;
    const dx = x2 - x1, dy = y2 - y1;
    const len = Math.hypot(dx, dy) || 1;
    const shorten = 28;
    const ex = x2 - (dx / len) * shorten, ey = y2 - (dy / len) * shorten;
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('x1', x1); line.setAttribute('y1', y1);
    line.setAttribute('x2', ex); line.setAttribute('y2', ey);
    line.setAttribute('stroke', a.color);
    line.setAttribute('stroke-width', '11');
    line.setAttribute('stroke-linecap', 'round');
    line.setAttribute('opacity', '0.85');
    line.setAttribute('marker-end', `url(#${a.color === '#e0a83c' ? 'arrOrange' : 'arrGreen'})`);
    el.arrowLines.appendChild(line);
  }
}

// ---------- Játékmenet ----------
function resultText() {
  if (chess.isCheckmate()) return `Sakkmatt – ${turnColor() === 'w' ? 'Fekete' : 'Fehér'} nyert.`;
  if (chess.isStalemate()) return 'Patt – döntetlen.';
  if (chess.isInsufficientMaterial()) return 'Döntetlen – elégtelen figuraanyag.';
  if (chess.isThreefoldRepetition()) return 'Döntetlen – ismétlés.';
  if (chess.isDraw()) return 'Döntetlen.';
  return 'A játszma véget ért.';
}

function updateStatus() {
  let t;
  if (chess.isGameOver()) t = resultText();
  else if (engineThinking) t = 'Stockfish gondolkodik…';
  else if (mode === 'creative') t = `Következő: ${el.turnSel.value === 'w' ? 'Fehér' : 'Fekete'} (Creative Mode – szabad szerkesztés)`;
  else if (mode === 'practice') {
    t = turnColor() === playerColor ? 'Te következel.' : 'Az ellenfél következik…';
    if (chess.inCheck()) t += ' Sakkban vagy!';
  } else {
    t = turnColor() === playerColor ? 'Te következel – segíthetsz a Stockfish-szal.' : 'Az ellenfél következik (rögzítsd a lépését).';
    if (chess.inCheck()) t += ' Sakk!';
  }
  el.status.textContent = t;
}

function renderHistory() {
  const hist = chess.history({ verbose: true });
  el.history.innerHTML = '';
  hist.forEach((m, i) => {
    const li = document.createElement('li');
    const num = Math.floor(i / 2) + 1;
    let text = m.color === 'w' ? `${num}. ${m.san}` : `${num}... ${m.san}`;
    const rec = moveRecords[i];
    if (rec && rec.icon) text += `  ${rec.icon}`;
    li.textContent = text;
    el.history.appendChild(li);
  });
  el.history.scrollTop = el.history.scrollHeight;
}

function setCreativeTurnAndNormalize() {
  const parts = chess.fen().split(' ');
  parts[1] = el.turnSel.value;
  parts[2] = '-'; parts[3] = '-'; parts[4] = '0'; parts[5] = '1';
  chess.load(parts.join(' '), { skipValidation: true });
}
function prepareForAnalysis() {
  if (mode === 'creative') setCreativeTurnAndNormalize();
}

async function requestAnalysis(forPracticeHint = false) {
  bestMove = null;
  if (mode === 'practice' && !forPracticeHint) { requestHint(); return; }
  if (!Engine.ready) { setSuggestion('Stockfish csatlakoztatása…'); renderBoard(); return; }
  prepareForAnalysis();
  if (mode !== 'creative' && chess.isGameOver()) {
    setSuggestion('A játszma véget ért.'); renderBoard(); updateStatus(); return;
  }
  // Érvényesség: mindkét király a táblán?
  let kings = 0;
  for (const sq of ['a1','b1','c1','d1','e1','f1','g1','h1','a8','b8','c8','d8','e8','f8','g8','h8']) {
    const p = chess.get(sq); if (p && p.type === 'k') kings++;
  }
  if (kings < 2) {
    setSuggestion('AZ ÁLLÁS NEM ELEMZHETŐ.\n\nEllenőrizd, hogy mindkét király a táblán van-e.');
    renderBoard(); return;
  }
  setSuggestion(forPracticeHint ? 'Tipp: Stockfish gondolkodik…' : 'Stockfish elemzi a pozíciót…');
  const myEpoch = epoch, fen = chess.fen();
  const res = await Engine.analyse(fen, { skill: 20, movetime: 400 });
  if (myEpoch !== epoch || chess.fen() !== fen) return;
  if (!res) { setSuggestion('Nem érkezett lépésajánlás.'); renderBoard(); return; }
  showAnalysis(res, forPracticeHint);
}

function showAnalysis(res, hintOnly = false) {
  const from = res.bestUci.slice(0, 2), to = res.bestUci.slice(2, 4);
  const promo = res.bestUci[4] || null;
  bestMove = { from, to, promotion: promo };
  const tmp = new Chess(chess.fen());
  let san = res.bestUci, pieceType = 'p';
  try {
    const m = tmp.move({ from, to, promotion: promo || 'q' });
    san = m.san; pieceType = m.piece;
  } catch (e) { /* ignore */ }
  const prefix = mode === 'creative' ? 'CREATIVE MODE – rekonstruált állás\n\n' : hintOnly ? 'EDZŐ TIPPJE\n\n' : '';
  const promoText = promo ? `\nÁtváltozás: ${NAME_HU[promo]}` : '';
  setSuggestion(
    `${prefix}FIGURA: ${NAME_HU[pieceType]}\n\nINDULÁS: ${from.toUpperCase()}\nCÉL: ${to.toUpperCase()}\n\n` +
    `Sakkjelölés: ${san}${promoText}\n\nÁllásértékelés: ${fmtEval(res.mate, res.cp)}\n\nZöld mező = ajánlott lépés.`);
  renderBoard();
  updateStatus();
}

function requestHint() {
  if (!Engine.ready) { setSuggestion('A Stockfish még nem érhető el.'); return; }
  if (mode === 'practice') {
    if (engineThinking || turnColor() !== playerColor) {
      setSuggestion('Most az ellenfél következik – mindjárt sorra kerülsz.'); return;
    }
    if (chess.isGameOver()) { setSuggestion('A játszma véget ért.'); return; }
    invalidate(); engineThinking = true; updateStatus();
  }
  requestAnalysis(true);
}

function applyMove(moveObj, byEngine = false) {
  let result;
  try { result = chess.move(moveObj); } catch (e) { return null; }
  if (mode === 'practice') {
    moveRecords.push({ by: byEngine ? 'engine' : 'player', loss: null, label: null, icon: '' });
  }
  selected = null;
  clearArrows();
  if (!byEngine) bestMove = null;
  renderBoard(); renderHistory();
  if (mode === 'practice' && !byEngine) {
    afterPlayerMovePractice(result);
  } else if (mode === 'practice' && byEngine) {
    if (chess.isGameOver()) finishPractice();
    else updateStatus();
  } else if (mode !== 'practice') {
    invalidate();
    requestAnalysis();
  }
  updateStatus();
  return result;
}

// ---------- Practice: edző + ellenfél ----------
async function afterPlayerMovePractice(moveResult) {
  if (chess.isGameOver()) { finishPractice(); return; }
  if (!el.coachChk.checked || !Engine.ready) { requestOpponentMove(); return; }
  let record = null;
  for (let i = moveRecords.length - 1; i >= 0; i--) {
    if (moveRecords[i].by === 'player' && moveRecords[i].loss === null) { record = moveRecords[i]; break; }
  }
  pendingCoach = record;
  engineThinking = true;
  setSuggestion('Edző értékeli a lépésedet…');
  updateStatus();
  const myEpoch = epoch;
  const fenBefore = moveResult.before, fenAfter = chess.fen();
  const mover = moveResult.color;
  const [beforeRes, afterRes] = await Promise.all([
    Engine.analyse(fenBefore, { skill: 20, movetime: 400 }),
    Engine.analyse(fenAfter, { skill: 20, movetime: 400 }),
  ]);
  if (myEpoch !== epoch) return;
  engineThinking = false;
  if (!beforeRes || !afterRes) { requestOpponentMove(); return; }
  const bestValue = scoreVal(beforeRes.cp, beforeRes.mate);
  const playedValue = -scoreVal(afterRes.cp, afterRes.mate);
  const loss = Math.max(0, bestValue - playedValue);
  const isBest = beforeRes.bestUci === moveResult.from + moveResult.to + (moveResult.promotion || '');
  const [label, icon] = classify(loss, isBest);
  if (pendingCoach) { pendingCoach.loss = loss; pendingCoach.label = label; pendingCoach.icon = icon; }
  lastCoaching = { playedSan: moveResult.san, bestSan: sanOf(fenBefore, beforeRes.bestUci), bestUci: beforeRes.bestUci, loss, label };
  if (loss >= 100 && beforeRes.bestUci) {
    bestMove = { from: beforeRes.bestUci.slice(0, 2), to: beforeRes.bestUci.slice(2, 4), promotion: beforeRes.bestUci[4] || null };
  } else bestMove = null;
  const bs = lastCoaching.bestSan;
  const tip = coachTip(loss, bs, beforeRes.bestUci.slice(0, 2).toUpperCase(), beforeRes.bestUci.slice(2, 4).toUpperCase(),
                       gamePhase(new Chess(fenAfter)), chess.inCheck() && turnColor() !== mover);
  const moveNo = Math.floor((chess.history().length - 1) / 2) + 1;
  appendCoach(`${moveNo}. ${moveResult.san} — ${label} (kb. ${loss} cp veszteség)\n${tip}`);
  if (loss >= 120) showTab('coach');
  setSuggestion(`EDZŐ VISSZAJELZÉSE\n\n${moveResult.san} — ${label}\n\n${tip}`);
  renderBoard(); renderHistory(); updateStatus();
  if (!chess.isGameOver()) requestOpponentMove();
  else finishPractice();
}

function sanOf(fen, uci) {
  if (!uci) return '?';
  const c = new Chess(fen);
  try { return c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] || 'q' }).san; }
  catch (e) { return uci; }
}

async function requestOpponentMove() {
  if (!Engine.ready || chess.isGameOver()) { engineThinking = false; updateStatus(); return; }
  const skill = parseInt(el.skillRange.value, 10);
  const movetime = skill >= 18 ? 600 : skill >= 10 ? 450 : 300;
  engineThinking = true;
  setSuggestion('Stockfish gondolkodik a következő lépésen…');
  updateStatus();
  const myEpoch = epoch, fen = chess.fen();
  const res = await Engine.analyse(fen, { skill, movetime });
  engineThinking = false;
  if (myEpoch !== epoch) return;
  if (chess.isGameOver()) { finishPractice(); return; }
  if (!res) { setSuggestion('A Stockfish nem adott lépést.'); updateStatus(); return; }
  applyMove({ from: res.bestUci.slice(0, 2), to: res.bestUci.slice(2, 4), promotion: res.bestUci[4] || 'q' }, true);
}

function finishPractice() {
  engineThinking = false;
  setSuggestion(`A JÁTSZMA VÉGET ÉRT\n\n${resultText()}\n\nA készségértékelést lent, az „Edző és értékelés” fülön találod.`);
  updateStatus();
  showAssessment(true);
}

// ---------- Készségértékelés ----------
function loadStats() {
  try { const d = JSON.parse(localStorage.getItem('sakk_stats_v1') || '[]'); return Array.isArray(d) ? d : []; }
  catch (e) { return []; }
}
function saveStats(data) {
  if (statsSaved) return;
  statsSaved = true;
  const h = loadStats();
  h.push({ rating: data.rating, acpl: Math.round(data.acpl * 10) / 10, accuracy: Math.round(data.accuracy), moves: data.moves, result: resultText() });
  try { localStorage.setItem('sakk_stats_v1', JSON.stringify(h)); } catch (e) { /* ignore */ }
}
function computeAssessment() {
  const recs = moveRecords.filter((r) => r.by === 'player' && r.loss !== null);
  if (!recs.length) return null;
  const losses = recs.map((r) => Math.min(r.loss, 1000));
  const acpl = losses.reduce((a, b) => a + b, 0) / losses.length;
  const rating = estimateRating(acpl);
  return {
    moves: recs.length, acpl, rating, category: ratingCategory(rating),
    accuracy: Math.max(5, Math.min(100, 100 - acpl / 3)),
    bestPct: 100 * recs.filter((r) => r.loss <= 10).length / recs.length,
    goodPct: 100 * recs.filter((r) => r.loss <= 60).length / recs.length,
    blunders: recs.filter((r) => r.loss > 250).length,
    mistakes: recs.filter((r) => r.loss > 120 && r.loss <= 250).length,
  };
}
function showAssessment(save = false) {
  const data = computeAssessment();
  if (!data) {
    appendCoach('— KÉSZSÉGFELMÉRÉS —\nMég nincs elég értékelt lépés. Játssz néhány lépést Practice módban (edző bekapcsolva), és itt jelenik meg az összefoglaló.');
    showTab('coach'); return;
  }
  const historyBefore = loadStats();
  const lines = [
    '— KÉSZSÉGFELMÉRÉS —',
    `Értékelt lépések: ${data.moves}`,
    `Átlagos cp-veszteség (ACPL): ${data.acpl.toFixed(1)}`,
    `Pontosság: kb. ${Math.round(data.accuracy)}%`,
    `Legjobb lépések aránya: ${Math.round(data.bestPct)}%`,
    `Jó vagy jobb lépések: ${Math.round(data.goodPct)}%`,
    `Nagy hibák: ${data.blunders}  •  Hibák: ${data.mistakes}`,
    `Becsült játékerő: ~${data.rating} Elo (${data.category})`,
  ];
  if (data.blunders >= 2) lines.push('Fókusz: kevésbé siess kritikus állásokban. Lépés előtt nézd meg, milyen figurákat fenyeget az ellenfél (lógó figurák ellenőrzése).');
  else if (data.mistakes >= 2) lines.push('Fókusz: a pontatlan lépések körül összpontosíts. Nézd meg, melyik lépésed után fordult meg hirtelen az értékelés, és tanuld meg a mintát.');
  else if (data.acpl <= 30) lines.push('Erős játék! Fókuszálj a tervkészítésre és a pozíciós nyomásra.');
  else lines.push('Fókusz: próbálj minden lépés előtt legalább egy ellenfél-fenyegetést és egy saját tervet átgondolni.');
  if (historyBefore.length) {
    const trail = historyBefore.slice(-5).map((g) => g.rating).join(' → ');
    lines.push(`Legutóbbi játékok becsült értéke: ${trail}`);
    lines.push(`Összes befejezett gyakorlójáték: ${historyBefore.length}`);
  }
  lines.forEach(appendCoach);
  showTab('coach');
  if (save && mode === 'practice') saveStats(data);
}

// ---------- Kattintás / érintés a táblán ----------
function onSquareTap(sq) {
  if (mode === 'creative') creativeTap(sq);
  else if (mode === 'practice') practiceTap(sq);
  else normalTap(sq);
}
function normalTap(sq) {
  if (chess.isGameOver()) return;
  const piece = chess.get(sq);
  if (!selected) {
    if (!piece || piece.color !== turnColor()) return;
    selected = sq; renderBoard(); return;
  }
  if (sq === selected) { selected = null; renderBoard(); return; }
  if (piece && piece.color === turnColor()) { selected = sq; renderBoard(); return; }
  const candidates = chess.moves({ square: selected, verbose: true }).filter((m) => m.to === sq);
  if (!candidates.length) { selected = null; renderBoard(); return; }
  if (candidates.length > 1) {
    openPromotion(turnColor(), candidates, (mv) => applyMove(mv, false));
  } else {
    applyMove({ from: candidates[0].from, to: candidates[0].to, promotion: candidates[0].promotion }, false);
  }
}
function practiceTap(sq) {
  if (engineThinking || chess.isGameOver()) return;
  if (turnColor() !== playerColor) return;
  normalTap(sq);
}

// ---------- Creative Mode ----------
function creativeNormalize() {
  const parts = chess.fen().split(' ');
  parts[1] = el.turnSel.value; parts[2] = '-'; parts[3] = '-'; parts[4] = '0'; parts[5] = '1';
  chess.load(parts.join(' '), { skipValidation: true });
}
function saveCreative() { creativeUndo.push(chess.fen()); }
function maybePromoteCreative(sq) {
  const piece = chess.get(sq);
  if (!piece || piece.type !== 'p') { requestAnalysis(); return; }
  const rank = sq.charCodeAt(1) - 49;
  if ((piece.color === 'w' && rank === 7) || (piece.color === 'b' && rank === 0)) {
    openPromotion(piece.color, [{ promotion: 'q' }, { promotion: 'r' }, { promotion: 'b' }, { promotion: 'n' }], (choice) => {
      if (choice) {
        chess.remove(sq);
        chess.put({ type: choice.promotion, color: piece.color }, sq);
        renderBoard();
      }
      requestAnalysis();
    }, true);
  } else requestAnalysis();
}
function placeExtraPiece(sq) {
  const existing = chess.get(sq);
  if (existing && existing.type === 'k') {
    setSuggestion('Királyra nem helyezhetsz figurát – mindkét királynak a táblán kell maradnia.');
    return;
  }
  invalidate(); clearArrows(); saveCreative();
  if (existing) chess.remove(sq);
  chess.put({ type: placement.type, color: placement.color }, sq);
  creativeNormalize();
  selected = null; bestMove = null;
  renderBoard(); renderHistory();
  maybePromoteCreative(sq);
}
function creativeTap(sq) {
  if (placement) { placeExtraPiece(sq); return; }
  const piece = chess.get(sq);
  if (!selected) {
    if (!piece) return;
    selected = sq; renderBoard(); return;
  }
  if (sq === selected) { selected = null; renderBoard(); return; }
  invalidate(); clearArrows(); saveCreative();
  chess.remove(selected);
  if (chess.get(sq)) chess.remove(sq);
  chess.put(piece, sq);
  creativeNormalize();
  selected = null; bestMove = null;
  renderBoard(); renderHistory();
  maybePromoteCreative(sq);
}
function buildPalette() {
  el.paletteButtons.innerHTML = '';
  const isWhite = el.placementColorSel.value === 'w';
  for (const t of ['q', 'r', 'b', 'n', 'p']) {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = `${GLYPH[t]} ${NAME_HU[t]}`;
    b.className = 'palette-btn' + (placement && placement.type === t ? ' active' : '');
    b.disabled = mode !== 'creative';
    b.addEventListener('click', () => {
      const cand = { type: t, color: el.placementColorSel.value };
      placement = (placement && placement.type === t && placement.color === cand.color) ? null : cand;
      buildPalette();
      if (placement) setSuggestion(`Felhelyezés: ${NAME_HU[t]} (${cand.color === 'w' ? 'Fehér' : 'Fekete'})\n\nMost kattints egy táblamezőre a felhelyezéshez.`);
    });
    el.paletteButtons.appendChild(b);
  }
}

// ---------- Gyalogátváltozás ablak ----------
let promoCallback = null;
function openPromotion(color, candidates, cb, allowCancel = false) {
  promoCallback = cb;
  el.promoTitle.textContent = allowCancel
    ? 'A gyalog az utolsó sorba ért. Mivé változzon?'
    : 'Válaszd ki az új figurát:';
  el.promoButtons.innerHTML = '';
  const seen = new Set();
  for (const c of candidates) {
    const pt = c.promotion || 'q';
    if (seen.has(pt)) continue;
    seen.add(pt);
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = `${GLYPH[pt]} ${NAME_HU[pt].toUpperCase()}`;
    b.addEventListener('click', () => {
      closePromotion();
      const cand = candidates.find((x) => (x.promotion || 'q') === pt);
      cb(allowCancel ? { promotion: pt } : { from: cand.from, to: cand.to, promotion: pt });
    });
    el.promoButtons.appendChild(b);
  }
  el.promoCancel.style.display = allowCancel ? '' : 'none';
  el.promoModal.classList.remove('hidden');
}
function closePromotion() { el.promoModal.classList.add('hidden'); promoCallback = null; }
el.promoCancel.addEventListener('click', () => {
  const cb = promoCallback;
  closePromotion();
  if (cb) cb(null);
});

// ---------- Visszavonás / új játszma / módváltás ----------
function undoMove() {
  if (mode === 'creative') {
    if (!creativeUndo.length) return;
    invalidate();
    chess.load(creativeUndo.pop(), { skipValidation: true });
    el.turnSel.value = turnColor();
    selected = null; bestMove = null; clearArrows();
    renderBoard(); renderHistory(); requestAnalysis(); updateStatus();
    return;
  }
  if (!chess.history().length) return;
  invalidate();
  pendingCoach = null; statsSaved = false;
  if (mode === 'practice') {
    if (turnColor() !== playerColor) { chess.undo(); moveRecords.pop(); }
    if (chess.history().length && turnColor() === playerColor) { chess.undo(); moveRecords.pop(); }
  } else {
    chess.undo(); moveRecords.pop();
  }
  selected = null; bestMove = null; clearArrows();
  renderBoard(); renderHistory();
  if (mode === 'practice') setSuggestion('Lépés visszavonva. Te következel.');
  else requestAnalysis();
  updateStatus();
}

function newGame() {
  invalidate();
  chess = new Chess();
  selected = null; bestMove = null; pendingCoach = null;
  creativeUndo = []; moveRecords = []; statsSaved = false;
  clearArrows();
  el.turnSel.value = 'w';
  appendCoach('—— Új játszma ——');
  renderBoard(); renderHistory();
  if (mode === 'practice') {
    if (playerColor !== 'w') {
      setSuggestion('Feketével játszol. A Stockfish kezdi a játékot…');
      requestOpponentMove();
    } else setSuggestion('Új gyakorlójáték. Te lépsz először – sok sikert!');
  } else requestAnalysis();
  updateStatus();
}

function refreshModeControls() {
  const practice = mode === 'practice';
  const creative = mode === 'creative';
  el.turnSel.disabled = !creative;
  el.skillRange.disabled = !practice;
  el.coachChk.disabled = !practice;
  el.assessmentBtn.disabled = !practice;
  el.hintBtn.disabled = creative;
  el.refreshBtn.disabled = practice;
  if (!creative) { placement = null; }
  buildPalette();
  if (practice) {
    el.suggestionTitle.textContent = 'EDZŐ TIPPJE';
    el.modeNote.textContent = 'PRACTICE MODE – Játsz a Stockfish ellen a beállított nehézségen. Az edző minden lépésedet értékeli.';
  } else if (creative) {
    el.suggestionTitle.textContent = 'AJÁNLOTT LÉPÉS';
    el.modeNote.textContent = 'CREATIVE MODE AKTÍV – Kattints egy figurára, majd a célmezőre. Extra figurát a lenti panelből helyezhetsz fel, jobb oldalon nincs törlés – a felhelyezés felülírja a mezőt.';
  } else {
    el.suggestionTitle.textContent = 'AJÁNLOTT LÉPÉS';
    el.modeNote.textContent = 'Asszisztens mód – szabályos sakk-lépések, Stockfish-ajánlással';
  }
}

function onModeChanged() {
  mode = el.modeSel.value;
  invalidate();
  selected = null; bestMove = null; pendingCoach = null;
  creativeUndo = []; moveRecords = []; statsSaved = false;
  clearArrows(); placement = null;
  if (mode === 'creative') el.turnSel.value = turnColor();
  refreshModeControls();
  appendCoach(`—— Mód: ${el.modeSel.options[el.modeSel.selectedIndex].text} ——`);
  if (mode === 'practice') {
    setSuggestion('Practice Mode\n\nTe játszol a Stockfish ellen.\nÁllítsd be a nehézséget lent, és lépj bátran!');
    if (!chess.isGameOver() && turnColor() !== playerColor) requestOpponentMove();
  } else requestAnalysis();
  renderBoard(); renderHistory(); updateStatus();
}

function difficultyText() {
  const s = parseInt(el.skillRange.value, 10);
  const presets = [
    [0, 2, 'Nagyon kezdő (~400 Elo)'], [3, 6, 'Kezdő (~800 Elo)'],
    [7, 10, 'Haladó kezdő (~1200 Elo)'], [11, 14, 'Középhaladó (~1600 Elo)'],
    [15, 17, 'Erős játékos (~2000 Elo)'], [18, 20, 'Mester szint (~2400+ Elo)'],
  ];
  const label = presets.find(([lo, hi]) => s >= lo && s <= hi)[2];
  el.difficultyLabel.textContent = `Szint ${s}/20 — ${label}`;
}

// ---------- Chat: kérdezz-felelek nyilakkal ----------
async function askCoach() {
  const q = el.chatInput.value.trim();
  if (!q) return;
  el.chatInput.value = '';
  appendCoach(`Te kérdezted: ${q}`);
  if (!Engine.ready) { appendCoach('A Stockfish még nem érhető el.'); return; }
  prepareForAnalysis();
  let kings = 0;
  for (const row of chess.board()) for (const p of row) if (p && p.type === 'k') kings++;
  if (kings < 2) { appendCoach('Ebben az állásban a Stockfish nem tud elemezni (pl. hiányzó király).'); return; }
  engineThinking = true; updateStatus();
  appendCoach('A Stockfish edző gondolkodik a válaszon…');
  const myEpoch = epoch, fen = chess.fen();
  const res = await Engine.analyse(fen, { skill: 20, movetime: 600 });
  engineThinking = false;
  if (myEpoch !== epoch) { updateStatus(); return; }
  if (!res || !res.bestUci) { appendCoach('A Stockfish nem adott válaszlépést ehhez az álláshoz.'); updateStatus(); return; }
  handleExplain(res, q);
}

function handleExplain(res, question) {
  const q = question.toLowerCase();
  const huWords = ['miért', 'melyik', 'hogyan', 'fenyeget', 'legjobb', 'ajánl', 'ütés', 'sakk', 'lépés', 'az én'];
  const enWords = ['why', 'what', 'how', 'which', 'threat', 'best', 'capture', 'recommend', 'my move'];
  const english = enWords.some((w) => q.includes(w)) && !huWords.some((w) => q.includes(w));
  const names = english ? NAME_EN : NAME_HU;
  const from = res.bestUci.slice(0, 2), to = res.bestUci.slice(2, 4), promo = res.bestUci[4] || null;
  const tmp = new Chess(chess.fen());
  let san = res.bestUci, pieceType = 'p', capturedType = null, givesCheck = false;
  try {
    const before = tmp.get(to);
    if (before) capturedType = before.type;
    const m = tmp.move({ from, to, promotion: promo || 'q' });
    san = m.san; pieceType = m.piece;
    givesCheck = tmp.inCheck();
  } catch (e) { /* ignore */ }
  const pvSan = (res.pvSan && res.pvSan.length) ? res.pvSan : [san];
  // Nyilak
  arrows = [{ from, to, color: '#70b94c' }];
  if (res.pvUci && res.pvUci.length > 1) {
    arrows.push({ from: res.pvUci[1].slice(0, 2), to: res.pvUci[1].slice(2, 4), color: '#e0a83c' });
  }
  const reasons = [];
  if (capturedType) {
    const cap = names[capturedType] || '?';
    reasons.push(english ? `it captures a ${cap}` : `üt egy ${cap.charAt(0).toLowerCase() + cap.slice(1)} figurát`);
  }
  if (givesCheck) reasons.push(english ? 'it gives check, so the enemy king must react' : 'sakkot ad, az ellenfél királyának reagálnia kell');
  if (promo) reasons.push(english ? `it promotes the pawn to a ${names[promo]}` : `gyalogátváltozás történik: ${names[promo]}`);
  if (!reasons.length) reasons.push(english ? "it strongly improves the position and your pieces' activity" : 'pozíciósan erős, javítja a figuráid aktivitását');
  const lines = [];
  const mineQ = ['my move', 'my last', 'i played', 'az én lépésem', 'saját lépésem', 'mit léptem', 'miért léptem'].some((w) => q.includes(w));
  if (mineQ && lastCoaching) {
    const c = lastCoaching;
    lines.push(english
      ? `About your last move (${c.playedSan}): it was rated “${c.label}” (about ${c.loss} cp loss). The stronger move was ${c.bestSan}.`
      : `A ${c.playedSan} lépésedet így értékeltem: „${c.label}” (kb. ${c.loss} cp veszteség). Erősebb lett volna: ${c.bestSan}.`);
  }
  if (english) {
    lines.push(`Stockfish coach: I recommend ${san} (${names[pieceType]} ${from}→${to}) because ${reasons.join('; ')}.`);
    if (pvSan.length > 1) lines.push(`Likely continuation: ${pvSan.join(' → ')}.`);
    lines.push(`Evaluation for the side to move: ${fmtEval(res.mate, res.cp)}.`);
    lines.push('The green arrow shows the recommended move; the orange arrow shows the likely reply.');
  } else {
    lines.push(`Stockfish edző: Azért ajánlom a(z) ${san} lépést (${names[pieceType]} ${from}→${to}), mert ${reasons.join('; ')}.`);
    if (pvSan.length > 1) lines.push(`Várható folytatás: ${pvSan.join(' → ')}.`);
    lines.push(`Értékelés a lépő félnek: ${fmtEval(res.mate, res.cp)}.`);
    lines.push('A zöld nyíl az ajánlott lépést, a narancssárga a valószínű folytatást mutatja.');
  }
  lines.forEach(appendCoach);
  setSuggestion(`EDZŐ VÁLASZA\n\n${san} (${from}→${to})\n\nZöld nyíl = ajánlott lépés\nNarancssárga nyíl = folytatás\n\nA részletes magyarázat az „Edző és értékelés” fülön olvasható.`);
  renderBoard(); updateStatus();
}

// ---------- Fülek ----------
function showTab(which) {
  const moves = which === 'moves';
  el.tabMoves.classList.toggle('hidden', !moves);
  el.tabCoach.classList.toggle('hidden', moves);
  el.tabMovesBtn.classList.toggle('active', moves);
  el.tabCoachBtn.classList.toggle('active', !moves);
}

// ---------- Események és indítás ----------
el.colorSel.addEventListener('change', () => {
  playerColor = el.colorSel.value;
  selected = null; bestMove = null;
  if (mode === 'practice' && chess.history().length) { newGame(); return; }
  renderBoard();
  if (mode !== 'practice') { invalidate(); requestAnalysis(); }
});
el.modeSel.addEventListener('change', onModeChanged);
el.turnSel.addEventListener('change', () => {
  if (mode !== 'creative') return;
  invalidate();
  creativeNormalize();
  selected = null; bestMove = null; clearArrows();
  renderBoard(); requestAnalysis(); updateStatus();
});
el.skillRange.addEventListener('input', difficultyText);
el.hintChk.addEventListener('change', () => renderBoard());
el.hintBtn.addEventListener('click', () => requestHint());
el.assessmentBtn.addEventListener('click', () => showAssessment(false));
el.undoBtn.addEventListener('click', undoMove);
el.newBtn.addEventListener('click', newGame);
el.refreshBtn.addEventListener('click', () => requestAnalysis());
el.placementColorSel.addEventListener('change', () => {
  if (placement) placement.color = el.placementColorSel.value;
  buildPalette();
});
el.tabMovesBtn.addEventListener('click', () => showTab('moves'));
el.tabCoachBtn.addEventListener('click', () => showTab('coach'));
el.chatForm.addEventListener('submit', (e) => { e.preventDefault(); askCoach(); });

difficultyText();
refreshModeControls();
renderBoard(); renderHistory(); updateStatus();

Engine.init((ok) => {
  el.engineStatus.textContent = ok
    ? 'STOCKFISH CSATLAKOZTATVA (helyi motor, offline)'
    : 'Beépített tartalék motor aktív (Stockfish nem indult el)';
  requestAnalysis();
});

if ('serviceWorker' in navigator && location.protocol.startsWith('http')) {
  navigator.serviceWorker.register('service-worker.js').catch(() => {});
}
