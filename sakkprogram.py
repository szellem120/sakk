
"""Chess Assistant – teljesen offline működik.

Minden funkció (elemzés, Creative Mode, Practice Mode a Stockfish
ellen, edző és készségértékelés) helyi fájlokkal dolgozik: a Stockfish
motort a saját gépeden indítja el, és a program semmilyen hálózati
kapcsolatot nem nyit meg, nem tölt le adatot. Internet nélkül is
korlátlanul használható.
"""

import json
import os
import queue
import threading
import traceback
import tkinter as tk
from tkinter import messagebox, ttk

import chess
import chess.engine


STOCKFISH_LOCATION = (
    r"C:\Users\szent\Downloads"
    r"\stockfish-windows-x86-64-universal\stockfish"
)

ANALYSIS_TIME = 0.4
COACH_TIME = 0.45

STATS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "practice_stats.json")

BG = "#20252d"
PANEL = "#2b323d"
TEXT = "#f1f4f8"
MUTED = "#aeb8c5"
GREEN = "#a8d879"

LIGHT = "#f0d9b5"
DARK = "#b58863"
SELECTED = "#f6e36b"
BEST_FROM = "#a8d879"
BEST_TO = "#70b94c"

WHITE_PIECE = "#ffffff"
BLACK_PIECE = "#171717"

PIECES = {
    "K": "♔", "Q": "♕", "R": "♖",
    "B": "♗", "N": "♘", "P": "♙",
    "k": "♚", "q": "♛", "r": "♜",
    "b": "♝", "n": "♞", "p": "♟"
}

MODE_ASSISTANT = "Asszisztens"
MODE_CREATIVE = "Creative Mode"
MODE_PRACTICE = "Practice Mode"


def score_value(pov_score):
    mate = pov_score.mate()
    if mate is not None:
        sign = 1 if mate > 0 else -1
        return sign * (10000 - min(abs(mate), 1000))
    score = pov_score.score()
    return score if score is not None else 0


def score_info(pov_score):
    mate = pov_score.mate()
    if mate is not None:
        return mate, None
    return None, (pov_score.score() or 0)


def format_eval(mate, cp):
    if mate is not None:
        return f"Matt: {mate:+d}"
    return f"{cp / 100:+.2f}"


def classify_move(cp_loss, is_best):
    if cp_loss <= 10:
        return ("Legjobb lépés", "★") if is_best else ("Kiváló lépés", "★")
    if cp_loss <= 30:
        return "Kiváló lépés", "✓"
    if cp_loss <= 60:
        return "Jó lépés", "✓"
    if cp_loss <= 120:
        return "Pontatlan lépés", "?"
    if cp_loss <= 250:
        return "Hiba", "✕"
    return "Nagy hiba", "✕"


def estimate_rating(acpl):
    points = [
        (0, 2300), (15, 2050), (30, 1900), (50, 1750), (80, 1600),
        (120, 1450), (180, 1280), (250, 1120), (350, 950),
        (500, 800), (800, 650),
    ]
    if acpl <= points[0][0]:
        return points[0][1]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        if acpl <= x2:
            ratio = (acpl - x1) / max(1, (x2 - x1))
            return int(round(y1 + ratio * (y2 - y1)))
    return points[-1][1]


def rating_category(rating):
    if rating < 1000:
        return "Kezdő"
    if rating < 1300:
        return "Haladó kezdő"
    if rating < 1600:
        return "Középhaladó"
    if rating < 1900:
        return "Erős amatőr"
    if rating < 2100:
        return "Tapasztalt játékos"
    return "Versenyző szint"


def accuracy_from_acpl(acpl):
    return max(5.0, min(100.0, 100.0 - acpl / 3.0))


def coach_tip(cp_loss, best_san, best_from, best_to, phase, played_san, gave_check, captured):
    extra = ""
    if gave_check and cp_loss <= 60:
        extra = " Ellenőrzést adtál, ami jó nyomásgyakorlás lehet."
    elif captured and cp_loss <= 60:
        extra = " Ütéssel javítottad az állásodat."
    if cp_loss <= 30:
        base = "Szép munka, ez erős lépés volt."
    elif cp_loss <= 60:
        base = "Jó lépés, az állásod stabil maradt."
    elif cp_loss <= 120:
        base = (f"Figyelj: a {best_san} ({best_from}→{best_to}) még jobb lett volna. "
                "Lépés előtt nézd meg az ellenfél fenyegetéseit is.")
    elif cp_loss <= 250:
        base = (f"Hiba történt. A legerősebb folytatás a {best_san} "
                f"({best_from}→{best_to}) lett volna.")
    else:
        base = (f"Ez nagy hiba volt. A {best_san} ({best_from}→{best_to}) "
                "megőrizte volna az állásodat. Kritikus helyzetekben "
                "lassíts le, és ellenőrizd a figuravédelmeket.")
    phase_tips = {
        "megnyitás": " Megnyitási tipp: fejleszd ki a figuráidat, és óvd a királyodat.",
        "középjáték": " Középjátéki tipp: keress fenyegetéseket és gyenge pontokat.",
        "végjáték": " Végjátéki tipp: aktivizáld a királyodat, és nyomulj a gyalogokkal.",
    }
    if cp_loss > 60:
        base += phase_tips.get(phase, "")
    return base + extra


def game_phase(board):
    material = 0
    for sq in chess.SQUARES:
        piece = board.piece_at(sq)
        if piece is not None and piece.piece_type != chess.KING:
            material += 1
    if board.fullmove_number <= 10 and material >= 28:
        return "megnyitás"
    if material <= 12:
        return "végjáték"
    return "középjáték"


def find_stockfish(location):
    if os.path.isfile(location):
        return location if location.lower().endswith(".exe") else None
    if not os.path.isdir(location):
        return None
    candidates = []
    for root, dirs, files in os.walk(location):
        for filename in files:
            name = filename.lower()
            if name.startswith("stockfish") and name.endswith(".exe"):
                candidates.append(os.path.join(root, filename))
    if not candidates:
        return None
    candidates.sort(
        key=lambda path: (
            "avx2" not in path.lower(),
            "x86-64" not in path.lower(),
            len(path),
        )
    )
    return candidates[0]


class EngineWorker(threading.Thread):
    """A Stockfish kizárólag ebben a szálban fut, így a felület
    elemzés közben sem blokkolódik. Eredményeket egy soron át ad vissza."""

    def __init__(self, location, result_queue):
        super().__init__(daemon=True)
        self.location = location
        self.result_queue = result_queue
        self.task_queue = queue.Queue()

    def submit(self, task):
        self.task_queue.put(task)

    def _send(self, payload):
        self.result_queue.put(payload)

    def run(self):
        engine = None
        try:
            engine_path = find_stockfish(self.location)
            if engine_path is None:
                self._send({
                    "kind": "engine_error", "epoch": -1,
                    "error": "Stockfish EXE fájl nem található:\n" + self.location,
                })
            else:
                engine = chess.engine.SimpleEngine.popen_uci(engine_path)
                self._send({
                    "kind": "engine_ready", "epoch": -1, "path": engine_path,
                })
        except Exception as error:
            self._send({
                "kind": "engine_error", "epoch": -1, "error": str(error),
            })
            engine = None

        while True:
            task = self.task_queue.get()
            if task is None:
                break
            if engine is None:
                self._send({
                    "kind": "error", "epoch": task.get("epoch", -1),
                    "task_kind": task.get("kind"), "error": "A motor nem érhető el.",
                })
                continue
            try:
                handler = getattr(self, "_do_" + task["kind"])
                handler(task, engine)
            except Exception as error:
                self._send({
                    "kind": "error", "epoch": task.get("epoch", -1),
                    "task_kind": task.get("kind"), "error": str(error),
                })

        if engine is not None:
            try:
                engine.quit()
            except Exception:
                pass

    def _do_analyse(self, task, engine):
        board = chess.Board(task["fen"])
        engine.configure({"Skill Level": 20})
        info = engine.analyse(board, chess.engine.Limit(time=task.get("time", ANALYSIS_TIME)))
        pv = info.get("pv", [])
        pov = info["score"].pov(board.turn)
        mate, cp = score_info(pov)
        self._send({
            "kind": "analyse", "epoch": task["epoch"], "fen": task["fen"],
            "best_uci": pv[0].uci() if pv else None,
            "best_san": board.san(pv[0]) if pv else None,
            "mate": mate, "cp": cp, "value": score_value(pov),
            "pv_uci": [m.uci() for m in pv[:5]],
        })

    def _do_coach(self, task, engine):
        before = chess.Board(task["fen_before"])
        after = chess.Board(task["fen_after"])
        engine.configure({"Skill Level": 20})
        limit = chess.engine.Limit(time=task.get("time", COACH_TIME))
        info_before = engine.analyse(before, limit)
        pv = info_before.get("pv", [])
        best_value = score_value(info_before["score"].pov(before.turn))
        info_after = engine.analyse(after, limit)
        played_value = -score_value(info_after["score"].pov(after.turn))
        self._send({
            "kind": "coach", "epoch": task["epoch"],
            "played_uci": task["played_uci"],
            "played_san": task["played_san"],
            "best_uci": pv[0].uci() if pv else None,
            "best_san": before.san(pv[0]) if pv else None,
            "best_from": chess.square_name(pv[0].from_square).upper() if pv else "",
            "best_to": chess.square_name(pv[0].to_square).upper() if pv else "",
            "cp_loss": max(0, best_value - played_value),
            "gave_check": after.is_check(),
        })

    def _do_opponent(self, task, engine):
        board = chess.Board(task["fen"])
        engine.configure({"Skill Level": int(task.get("skill", 20))})
        result = engine.play(board, chess.engine.Limit(time=task.get("time", 0.5)))
        san = board.san(result.move) if result.move else None
        self._send({
            "kind": "opponent", "epoch": task["epoch"],
            "move_uci": result.move.uci() if result.move else None,
            "move_san": san,
        })

    def _do_explain(self, task, engine):
        board = chess.Board(task["fen"])
        engine.configure({"Skill Level": 20})
        info = engine.analyse(board, chess.engine.Limit(time=task.get("time", 0.5)))
        pv = info.get("pv", [])[:5]
        pov = info["score"].pov(board.turn)
        mate, cp = score_info(pov)
        best = pv[0] if pv else None
        pv_sans = []
        tmp = board.copy()
        for mv in pv:
            if mv not in tmp.legal_moves:
                break
            pv_sans.append(tmp.san(mv))
            tmp.push(mv)
        data = {"best_uci": None}
        if best is not None:
            piece = board.piece_at(best.from_square)
            captured = board.piece_at(best.to_square)
            after = board.copy()
            after.push(best)
            data = {
                "best_uci": best.uci(),
                "best_san": board.san(best),
                "best_from": chess.square_name(best.from_square).upper(),
                "best_to": chess.square_name(best.to_square).upper(),
                "piece_type": piece.piece_type if piece else None,
                "captured_type": captured.piece_type if captured else None,
                "gives_check": after.is_check(),
                "promotion_type": best.promotion,
                "pv_uci": [m.uci() for m in pv],
                "pv_san": pv_sans,
            }
        self._send({
            "kind": "explain", "epoch": task["epoch"],
            "question": task.get("question", ""),
            "mate": mate, "cp": cp, **data,
        })


class ChessAssistant:
    def __init__(self, root):
        self.root = root
        self.root.title("Chess Assistant")
        self.root.geometry("1450x900")
        self.root.minsize(1050, 720)
        self.root.configure(bg=BG)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass

        self.board = chess.Board()
        self.selected_square = None
        self.best_move = None
        self.engine_ready = False
        self.engine_error_shown = False
        self.engine_thinking = False
        self.epoch = 0
        self.closing = False
        self.stats_saved_this_game = False
        self.move_records = []
        self.pending_coach_record = None
        self.creative_undo_stack = []

        self.mode = tk.StringVar(value=MODE_ASSISTANT)
        self.player_color = tk.StringVar(value="Fehér")
        self.side_to_move = tk.StringVar(value="Fehér")
        self.coach_enabled = tk.BooleanVar(value=True)
        self.skill_level = tk.IntVar(value=11)
        self.difficulty_label = tk.StringVar(value="")
        self.suggestion_title = tk.StringVar(value="AJÁNLOTT LÉPÉS")
        self.show_hints = tk.BooleanVar(value=True)
        self.placement_color = tk.StringVar(value="Fehér")
        self.selected_placement = None  # (figura_típus, szín) vagy None
        self.arrows = []                # (honnan, hová, szín) nyilak a táblán
        self.user_arrows = []           # játékos piros támadás-nyilai
        self.last_coaching = None       # utolsó edzői értékelés adatai
        self.last_chat_question = ""

        self._draw_signature = None
        self._resize_after_id = None
        self._font_cache = {}
        self.square_size = 0
        self.board_size = 0
        self.board_x = 0
        self.board_y = 0

        self.create_interface()

        self.result_queue = queue.Queue()
        self.worker = EngineWorker(STOCKFISH_LOCATION, self.result_queue)
        self.worker.start()

        self.update_difficulty_label()
        self.refresh_mode_controls()
        self.draw_board(force=True)
        self.request_analysis()
        self.update_status()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Control-z>", lambda e: self.undo_move())
        self.root.bind("<Control-n>", lambda e: self.new_game())
        self.root.after(40, self.poll_engine_results)

    @property
    def current_mode(self):
        return self.mode.get()

    @property
    def is_creative(self):
        return self.current_mode == MODE_CREATIVE

    @property
    def is_practice(self):
        return self.current_mode == MODE_PRACTICE

    def player_is_white(self):
        return self.player_color.get() == "Fehér"

    def is_flipped(self):
        return self.player_color.get() == "Fekete"

    def clear_arrows(self):
        self.arrows = []
        self.user_arrows = []

    def invalidate_pending(self):
        self.epoch += 1
        self.engine_thinking = False

    def create_interface(self):
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=22, pady=(15, 8))
        tk.Label(header, text="CHESS ASSISTANT", font=("Arial", 25, "bold"),
                 fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(header, text="Asszisztens • Creative Mode • Practice Mode", font=("Arial", 11),
                 fg=MUTED, bg=BG).pack(anchor="w", pady=(2, 0))

        controls = tk.Frame(self.root, bg=BG)
        controls.pack(fill="x", padx=22, pady=10)

        tk.Label(controls, text="Saját szín:", font=("Arial", 12, "bold"),
                 fg=TEXT, bg=BG).pack(side="left", padx=(0, 8))
        self.color_menu = tk.OptionMenu(controls, self.player_color, "Fehér", "Fekete",
                                        command=self.on_color_changed)
        self.style_menu(self.color_menu, width=9)
        self.color_menu.pack(side="left", padx=(0, 14))

        tk.Label(controls, text="Mód:", font=("Arial", 12, "bold"),
                 fg=TEXT, bg=BG).pack(side="left", padx=(0, 8))
        self.mode_menu = tk.OptionMenu(
            controls, self.mode, MODE_ASSISTANT, MODE_CREATIVE, MODE_PRACTICE,
            command=self.on_mode_changed)
        self.style_menu(self.mode_menu, width=14)
        self.mode_menu.pack(side="left", padx=(0, 14))

        self.create_button(controls, "Visszavonás", self.undo_move)
        self.create_button(controls, "Új játszma", self.new_game)
        self.refresh_button = self.create_button(controls, "Ajánlás frissítése", self.request_analysis)
        self.create_button(controls, "Nyilak törlése", self.clear_user_arrows)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=10)
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        board_panel = tk.Frame(body, bg=BG)
        board_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 20))
        self.canvas = tk.Canvas(board_panel, bg=BG, highlightthickness=0, width=680, height=680)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.on_canvas_configure)
        self.canvas.bind("<Button-1>", self.canvas_clicked)
        self.canvas.bind("<Button-3>", self.right_click)
        self.canvas.bind("<Button-2>", self.middle_click)

        side = tk.Frame(body, bg=PANEL, padx=18, pady=15)
        side.grid(row=0, column=1, sticky="nsew")
        side.grid_columnconfigure(0, weight=1)

        row = 0
        tk.Label(side, textvariable=self.suggestion_title, font=("Arial", 14, "bold"),
                 fg=TEXT, bg=PANEL, anchor="w").grid(row=row, column=0, sticky="ew", pady=(3, 0))
        row += 1
        suggestion_frame = tk.Frame(side, bg=PANEL, height=168)
        suggestion_frame.pack_propagate(False)
        suggestion_frame.grid(row=row, column=0, sticky="ew", pady=(8, 14))
        self.suggestion_label = tk.Label(
            suggestion_frame, text="Stockfish csatlakoztatása…", font=("Arial", 13),
            fg=TEXT, bg=PANEL, justify="left", anchor="nw", wraplength=430)
        self.suggestion_label.pack(fill="both", expand=True)
        row += 1

        tk.Label(side, text="JÁTÉK ÁLLAPOTA", font=("Arial", 14, "bold"),
                 fg=TEXT, bg=PANEL, anchor="w").grid(row=row, column=0, sticky="ew", pady=(3, 0))
        row += 1
        status_frame = tk.Frame(side, bg=PANEL, height=48)
        status_frame.pack_propagate(False)
        status_frame.grid(row=row, column=0, sticky="ew", pady=(8, 14))
        self.status_label = tk.Label(
            status_frame, text="", font=("Arial", 12, "bold"), fg=GREEN,
            bg=PANEL, justify="left", anchor="nw", wraplength=430)
        self.status_label.pack(fill="both", expand=True)
        row += 1

        tk.Label(side, text="MÓD BEÁLLÍTÁSOK", font=("Arial", 14, "bold"),
                 fg=TEXT, bg=PANEL, anchor="w").grid(row=row, column=0, sticky="ew", pady=(3, 0))
        row += 1
        settings = tk.Frame(side, bg=PANEL, height=214)
        settings.pack_propagate(False)
        settings.grid(row=row, column=0, sticky="ew", pady=(8, 14))
        row += 1

        creative_row = tk.Frame(settings, bg=PANEL)
        creative_row.pack(fill="x", pady=(2, 6))
        tk.Label(creative_row, text="Következő (Creative):", font=("Arial", 11, "bold"),
                 fg=TEXT, bg=PANEL).pack(side="left", padx=(0, 8))
        self.turn_menu = tk.OptionMenu(creative_row, self.side_to_move, "Fehér", "Fekete",
                                       command=self.on_turn_changed)
        self.style_menu(self.turn_menu, width=9)
        self.turn_menu.pack(side="left")

        tk.Label(settings, text="Stockfish nehézségi szint (Practice):", font=("Arial", 11, "bold"),
                 fg=TEXT, bg=PANEL).pack(anchor="w", pady=(4, 0))
        self.skill_scale = tk.Scale(
            settings, from_=0, to=20, orient="horizontal", variable=self.skill_level,
            command=lambda v: self.update_difficulty_label(),
            font=("Arial", 10), bg=PANEL, fg=TEXT, troughcolor="#1d232b",
            highlightthickness=0, bd=0, sliderlength=18,
            activebackground=GREEN, showvalue=False)
        self.skill_scale.pack(fill="x")
        self.difficulty_text_label = tk.Label(
            settings, textvariable=self.difficulty_label, font=("Arial", 11, "bold"),
            fg=GREEN, bg=PANEL, anchor="w")
        self.difficulty_text_label.pack(anchor="w", pady=(0, 4))

        self.coach_checkbox = tk.Checkbutton(
            settings, text="Edzői visszajelzés és tanítás (Practice)",
            variable=self.coach_enabled, font=("Arial", 11),
            bg=PANEL, fg=TEXT, selectcolor=PANEL,
            activebackground=PANEL, activeforeground=TEXT)
        self.coach_checkbox.pack(anchor="w", pady=(2, 6))

        self.hint_checkbox = tk.Checkbutton(
            settings, text="Zöld lépésajánlás mutatása",
            variable=self.show_hints, command=self.on_hint_toggled,
            font=("Arial", 11),
            bg=PANEL, fg=TEXT, selectcolor=PANEL,
            activebackground=PANEL, activeforeground=TEXT)
        self.hint_checkbox.pack(anchor="w", pady=(0, 6))

        practice_buttons = tk.Frame(settings, bg=PANEL)
        practice_buttons.pack(anchor="w")
        self.hint_button = self.create_button(practice_buttons, "Tipp kérése", self.request_hint, pack=False)
        self.hint_button.pack(side="left", padx=(0, 5))
        self.assessment_button = self.create_button(
            practice_buttons, "Készségértékelés", self.show_assessment, pack=False)
        self.assessment_button.pack(side="left")

        palette = tk.Frame(side, bg=PANEL, height=96)
        palette.pack_propagate(False)
        palette.grid(row=row, column=0, sticky="ew", pady=(0, 10))
        row += 1
        tk.Label(palette, text="EXTRA FIGURA FELHELYEZÉS (Creative):", font=("Arial", 12, "bold"),
                 fg=TEXT, bg=PANEL, anchor="w").pack(anchor="w")
        palette_row = tk.Frame(palette, bg=PANEL)
        palette_row.pack(anchor="w", pady=(5, 2))
        self.placement_color_menu = tk.OptionMenu(
            palette_row, self.placement_color, "Fehér", "Fekete",
            command=self.on_placement_color_changed)
        self.style_menu(self.placement_color_menu, width=8)
        self.placement_color_menu.pack(side="left", padx=(0, 10))
        self.placement_names = {
            chess.QUEEN: "Vezér", chess.ROOK: "Bástya", chess.BISHOP: "Futó",
            chess.KNIGHT: "Huszár", chess.PAWN: "Gyalog",
        }
        self.placement_buttons = {}
        for ptype in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT, chess.PAWN):
            glyph = PIECES[chess.Piece(ptype, chess.WHITE).symbol()]
            btn = tk.Button(
                palette_row, text=f"{glyph} {self.placement_names[ptype]}",
                command=lambda pt=ptype: self.toggle_placement(pt),
                font=("Arial", 11, "bold"), bg=PANEL, fg=TEXT,
                activebackground="#465365", activeforeground="#ffffff",
                relief="flat", padx=9, pady=6, cursor="hand2")
            btn.pack(side="left", padx=2)
            self.placement_buttons[ptype] = btn
        tk.Label(palette, text="Kattints egy figurára fent, majd a táblán a célmezőre a felhelyezéshez.",
                 font=("Arial", 9), fg=MUTED, bg=PANEL, anchor="w").pack(anchor="w", pady=(2, 0))

        self.notebook = ttk.Notebook(side)
        self.notebook.grid(row=row, column=0, sticky="nsew", pady=(2, 0))
        side.grid_rowconfigure(row, weight=1)
        row += 1

        history_tab = tk.Frame(self.notebook, bg=PANEL)
        self.notebook.add(history_tab, text="Lépéselőzmény")
        scrollbar = tk.Scrollbar(history_tab)
        scrollbar.pack(side="right", fill="y")
        self.history = tk.Listbox(
            history_tab, font=("Consolas", 12), bg="#1d232b", fg=TEXT,
            selectbackground="#426d9b", selectforeground="#ffffff",
            relief="flat", borderwidth=0, yscrollcommand=scrollbar.set)
        self.history.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.history.yview)
        self.history_tab_index = 0

        coach_tab = tk.Frame(self.notebook, bg=PANEL)
        self.notebook.add(coach_tab, text="Edző és értékelés")
        coach_hint_frame = tk.Frame(coach_tab, bg=PANEL)
        coach_hint_frame.pack(side="bottom", fill="x")
        tk.Label(coach_hint_frame,
                 text="Kérdezz a Stockfish edzőtől – pl. „Miért ezt a lépést ajánlod?”",
                 font=("Arial", 9), fg=MUTED, bg=PANEL, anchor="w").pack(anchor="w", padx=2)
        chat_frame = tk.Frame(coach_tab, bg=PANEL)
        chat_frame.pack(side="bottom", fill="x", pady=(3, 4))
        self.chat_entry = tk.Entry(
            chat_frame, font=("Arial", 11), bg="#1d232b", fg=TEXT,
            insertbackground=TEXT, relief="flat")
        self.chat_entry.pack(side="left", fill="x", expand=True, padx=(2, 6), ipady=6)
        self.chat_entry.bind("<Return>", lambda e: self.ask_coach())
        tk.Button(
            chat_frame, text="Kérdezz", command=self.ask_coach,
            font=("Arial", 11, "bold"), bg=PANEL, fg=TEXT,
            activebackground="#465365", activeforeground="#ffffff",
            relief="flat", padx=14, pady=6, cursor="hand2").pack(side="left")
        coach_scroll = tk.Scrollbar(coach_tab)
        coach_scroll.pack(side="right", fill="y")
        self.coach_log = tk.Text(
            coach_tab, font=("Arial", 11), bg="#1d232b", fg=TEXT,
            relief="flat", borderwidth=0, wrap="word", state="disabled",
            yscrollcommand=coach_scroll.set)
        self.coach_log.pack(side="left", fill="both", expand=True)
        coach_scroll.config(command=self.coach_log.yview)
        self.coach_tab_index = 1

        engine_frame = tk.Frame(self.root, bg=BG, height=20)
        engine_frame.pack(fill="x", padx=22, pady=(5, 0))
        engine_frame.pack_propagate(False)
        self.engine_label = tk.Label(
            engine_frame, text="Stockfish: csatlakoztatás…", font=("Arial", 10),
            fg=MUTED, bg=BG, justify="left", anchor="w")
        self.engine_label.pack(fill="both", expand=True)

        mode_frame = tk.Frame(self.root, bg=BG, height=22)
        mode_frame.pack(fill="x", padx=22, pady=(0, 10))
        mode_frame.pack_propagate(False)
        self.mode_label = tk.Label(
            mode_frame, text="Asszisztens mód – szabályos sakk-lépések, Stockfish-ajánlással",
            font=("Arial", 10, "bold"), fg=MUTED, bg=BG, anchor="w")
        self.mode_label.pack(fill="both", expand=True)

    def style_menu(self, menu, width=9):
        menu.config(font=("Arial", 11), width=width, bg=PANEL, fg=TEXT,
                    activebackground="#414b59", activeforeground=TEXT, highlightthickness=0)
        menu["menu"].config(bg=PANEL, fg=TEXT, activebackground="#414b59", activeforeground=TEXT)

    def create_button(self, parent, text, command, pack=True):
        button = tk.Button(
            parent, text=text, command=command, font=("Arial", 11, "bold"),
            bg=PANEL, fg=TEXT, activebackground="#465365", activeforeground="#ffffff",
            relief="flat", padx=16, pady=9, cursor="hand2")
        if pack:
            button.pack(side="left", padx=5)
        return button

    def poll_engine_results(self):
        if self.closing:
            return
        try:
            while True:
                result = self.result_queue.get_nowait()
                try:
                    self.handle_engine_result(result)
                except Exception:
                    # Egy feldolgozási hiba se állítsa le örökre a lekérdezést.
                    traceback.print_exc()
        except queue.Empty:
            pass
        if not self.closing:
            self.root.after(40, self.poll_engine_results)

    def handle_engine_result(self, result):
        kind = result.get("kind")
        if kind == "engine_ready":
            self.engine_ready = True
            self.engine_label.config(text="STOCKFISH CSATLAKOZTATVA: " + result.get("path", ""))
            self.request_analysis()
            return
        if kind == "engine_error":
            self.engine_ready = False
            self.engine_label.config(text="HIBA: Stockfish nem indítható el.")
            if not self.engine_error_shown:
                self.engine_error_shown = True
                messagebox.showerror("Stockfish hiba", result.get("error", ""))
            self.set_suggestion("A Stockfish nem érhető el.\n"
                                "Ellenőrizd a STOCKFISH_LOCATION beállítást a kódban.")
            return
        if result.get("epoch") != self.epoch:
            return
        if kind == "error":
            self.engine_thinking = False
            self.set_suggestion(f"Elemzési hiba:\n{result.get('error', '')}")
            self.update_status()
            return
        if kind == "analyse":
            self.engine_thinking = False
            if result.get("fen") != self.board.fen():
                return
            self.show_analysis(result, hint_only=self.is_practice)
            self.update_status()
            return
        if kind == "coach":
            self.engine_thinking = False
            self.handle_coach_result(result)
            return
        if kind == "explain":
            self.engine_thinking = False
            self.handle_explain_result(result)
            return

        if kind == "opponent":
            self.engine_thinking = False
            self.handle_opponent_result(result)
            return

    def set_suggestion(self, text):
        self.suggestion_label.config(text=text)

    def prepare_board_for_analysis(self):
        if self.is_creative:
            self.board.turn = chess.WHITE if self.side_to_move.get() == "Fehér" else chess.BLACK
            self.board.clear_stack()

    def request_analysis(self):
        self.best_move = None
        if self.is_practice:
            self.request_hint()
            return
        if not self.engine_ready:
            self.set_suggestion("Stockfish csatlakoztatása…")
            self.draw_board()
            return
        self.prepare_board_for_analysis()
        if not self.is_creative and self.board.is_game_over():
            self.set_suggestion("A játszma véget ért.")
            self.draw_board()
            self.update_status()
            return
        if not self.board.is_valid():
            self.set_suggestion("AZ ÁLLÁS NEM ELEMZHETŐ.\n\n"
                                "Ellenőrizd, hogy mindkét király a táblán van-e, "
                                "és a figurák elhelyezése szabályos állást alkot-e.")
            self.draw_board()
            return
        self.set_suggestion("Stockfish elemzi a pozíciót…")
        self.worker.submit({
            "kind": "analyse", "epoch": self.epoch,
            "fen": self.board.fen(), "time": ANALYSIS_TIME,
        })
        self.draw_board()

    def request_hint(self):
        if not self.engine_ready:
            self.set_suggestion("A Stockfish még nem érhető el.")
            return
        if self.is_practice:
            if self.engine_thinking or self.board.turn != (chess.WHITE if self.player_is_white() else chess.BLACK):
                self.set_suggestion("Most az ellenfél következik – mindjárt sorra kerülsz.")
                return
            if self.board.is_game_over():
                self.set_suggestion("A játszma véget ért.")
                return
            self.invalidate_pending()
            self.engine_thinking = True
            self.update_status()
        self.set_suggestion("Tipp: Stockfish gondolkodik…")
        self.worker.submit({
            "kind": "analyse", "epoch": self.epoch,
            "fen": self.board.fen(), "time": ANALYSIS_TIME,
        })

    def show_analysis(self, result, hint_only=False):
        if not result.get("best_uci"):
            self.set_suggestion("Nem érkezett lépésajánlás.")
            return
        move = chess.Move.from_uci(result["best_uci"])
        self.best_move = move
        piece = self.board.piece_at(move.from_square)
        piece_name = chess.piece_name(piece.piece_type).capitalize() if piece else "Figura"
        start = chess.square_name(move.from_square).upper()
        target = chess.square_name(move.to_square).upper()
        evaluation = format_eval(result.get("mate"), result.get("cp") or 0)
        prefix = ""
        if self.is_creative:
            prefix = "CREATIVE MODE – rekonstruált állás\n\n"
        elif hint_only:
            prefix = "EDZŐ TIPPJE\n\n"
        promotion = ""
        if move.promotion:
            promotion = "\nÁtváltozás: " + chess.piece_name(move.promotion).capitalize()
        self.set_suggestion(
            f"{prefix}"
            f"FIGURA: {piece_name}\n\n"
            f"INDULÁS: {start}\n"
            f"CÉL: {target}\n\n"
            f"Sakkjelölés: {result.get('best_san') or ''}{promotion}\n\n"
            f"Állásértékelés: {evaluation}\n\n"
            "Zöld mező = ajánlott lépés."
        )
        self.draw_board()

    def request_opponent_move(self):
        if not self.engine_ready or self.board.is_game_over():
            self.engine_thinking = False
            self.update_status()
            return
        skill = self.skill_level.get()
        opp_time = 0.6 if skill >= 18 else (0.45 if skill >= 10 else 0.3)
        self.engine_thinking = True
        self.set_suggestion("Stockfish gondolkodik a következő lépésen…")
        self.update_status()
        self.worker.submit({
            "kind": "opponent", "epoch": self.epoch,
            "fen": self.board.fen(), "skill": skill, "time": opp_time,
        })

    def handle_opponent_result(self, result):
        if self.board.is_game_over():
            self.finish_practice_game()
            return
        if not result.get("move_uci"):
            self.set_suggestion("A Stockfish nem adott lépést.")
            self.update_status()
            return
        move = chess.Move.from_uci(result["move_uci"])
        self.apply_move(move, by_engine=True)

    def handle_coach_result(self, result):
        loss = int(result.get("cp_loss", 0))
        is_best = result.get("played_uci") == result.get("best_uci")
        label, icon = classify_move(loss, is_best)
        self.last_coaching = {
            "played_san": result.get("played_san"),
            "best_san": result.get("best_san"),
            "loss": loss, "label": label,
        }
        record = self.pending_coach_record
        self.pending_coach_record = None
        if record is not None:
            record["loss"] = loss
            record["label"] = label
            record["icon"] = icon
            self.refresh_history()
        if loss >= 100 and result.get("best_uci"):
            self.best_move = chess.Move.from_uci(result["best_uci"])
        else:
            self.best_move = None
        phase = game_phase(self.board)
        tip = coach_tip(
            loss, result.get("best_san") or "?", result.get("best_from", ""),
            result.get("best_to", ""), phase, result.get("played_san") or "",
            bool(result.get("gave_check")), False,
        )
        move_no = self.board.fullmove_number
        self.append_coach(f"{move_no}. {result.get('played_san', '')} — {label} "
                          f"(kb. {loss} cp veszteség)\n{tip}")
        if loss >= 120:
            self.notebook.select(self.coach_tab_index)
        self.set_suggestion(
            f"EDZŐ VISSZAJELZÉSE\n\n{result.get('played_san', '')} — {label}\n\n{tip}"
        )
        self.draw_board()
        self.update_status()
        if not self.board.is_game_over():
            self.request_opponent_move()
        else:
            self.finish_practice_game()

    def ask_coach(self):
        if not hasattr(self, "chat_entry"):
            return
        question = self.chat_entry.get().strip()
        if not question:
            return
        self.chat_entry.delete(0, tk.END)
        self.append_coach(f"Te kérdezted: {question}")
        if not self.engine_ready:
            self.append_coach("A Stockfish még nem érhető el.")
            return
        self.prepare_board_for_analysis()
        if not self.board.is_valid():
            self.append_coach("Ebben az állásban a Stockfish nem tud elemezni (pl. hiányzó király).")
            return
        self.last_chat_question = question
        self.engine_thinking = True
        self.update_status()
        self.append_coach("A Stockfish edző gondolkodik a válaszon…")
        self.worker.submit({
            "kind": "explain", "epoch": self.epoch,
            "fen": self.board.fen(), "question": question, "time": 0.5,
        })

    def handle_explain_result(self, result):
        self.engine_thinking = False
        if not result.get("best_uci"):
            self.append_coach("A Stockfish nem adott válaszlépést ehhez az álláshoz.")
            self.update_status()
            return
        question = (result.get("question") or "").lower()
        hu_words = ["miért", "melyik", "hogyan", "fenyeget", "legjobb", "ajánl", "ütés", "sakk", "lépés", "az én"]
        en_words = ["why", "what", "how", "which", "threat", "best", "capture", "recommend", "my move"]
        english = any(w in question for w in en_words) and not any(w in question for w in hu_words)
        names_hu = {chess.QUEEN: "Vezér", chess.ROOK: "Bástya", chess.BISHOP: "Futó",
                    chess.KNIGHT: "Huszár", chess.PAWN: "Gyalog", chess.KING: "Király"}
        names_en = {chess.QUEEN: "queen", chess.ROOK: "rook", chess.BISHOP: "bishop",
                    chess.KNIGHT: "knight", chess.PAWN: "pawn", chess.KING: "king"}
        names = names_en if english else names_hu
        piece_name = names.get(result.get("piece_type"), "")
        best_san = result.get("best_san") or ""
        frm = result.get("best_from", "")
        to = result.get("best_to", "")
        evaluation = format_eval(result.get("mate"), result.get("cp") or 0)
        pv_uci = result.get("pv_uci") or []
        pv_line = " → ".join(result.get("pv_san") or [])
        # Nyilak: zöld = legjobb lépés, narancssárga = valószínű folytatás
        self.arrows = []
        best_move = chess.Move.from_uci(result["best_uci"])
        self.arrows.append((best_move.from_square, best_move.to_square, "#70b94c"))
        if len(pv_uci) > 1:
            nxt = chess.Move.from_uci(pv_uci[1])
            self.arrows.append((nxt.from_square, nxt.to_square, "#e0a83c"))
        reasons = []
        if result.get("captured_type"):
            cap = names.get(result["captured_type"], "?")
            if english:
                reasons.append(f"it captures a {cap}")
            else:
                cap_hu = cap[:1].lower() + cap[1:]
                reasons.append(f"üt egy {cap_hu} figurát")
        if result.get("gives_check"):
            reasons.append("it gives check, so the enemy king must react" if english
                           else "sakkot ad, az ellenfél királyának reagálnia kell")
        if result.get("promotion_type"):
            prom = names.get(result["promotion_type"], "?")
            reasons.append(f"it promotes the pawn to a {prom}" if english
                           else f"gyalogátváltozás történik: {prom}")
        if not reasons:
            reasons.append("it strongly improves the position and your pieces' activity" if english
                           else "pozíciósan erős, javítja a figuráid aktivitását")
        lines = []
        mine_q = any(w in question for w in ["my move", "my last", "i played", "az én lépésem",
                                             "saját lépésem", "mit léptem", "miért léptem"])
        if mine_q and self.last_coaching:
            c = self.last_coaching
            if english:
                lines.append(f"A saját lépésedről ({c['played_san']}): „{c['label']}” volt, kb. {c['loss']} cp veszteséggel. "
                             f"Az erősebb lépés a {c['best_san']} lett volna.")
            else:
                lines.append(f"A {c['played_san']} lépésedet így értékeltem: „{c['label']}” "
                             f"(kb. {c['loss']} cp veszteség). Erősebb lett volna: {c['best_san']}.")
        if english:
            lines.append(f"Stockfish coach: I recommend {best_san} ({piece_name} {frm}→{to}) because "
                         + "; ".join(reasons) + ".")
            if pv_line:
                lines.append(f"Likely continuation: {pv_line}.")
            lines.append(f"Evaluation for the side to move: {evaluation}.")
            lines.append("The green arrow shows the recommended move; the orange arrow shows the likely reply.")
        else:
            lines.append(f"Stockfish edző: Azért ajánlom a(z) {best_san} lépést ({piece_name} {frm}→{to}), mert "
                         + "; ".join(reasons) + ".")
            if pv_line:
                lines.append(f"Várható folytatás: {pv_line}.")
            lines.append(f"Értékelés a lépő félnek: {evaluation}.")
            lines.append("A zöld nyíl az ajánlott lépést, a narancssárga a valószínű folytatást mutatja.")
        for line in lines:
            self.append_coach(line)
        self.set_suggestion(
            f"EDZŐ VÁLASZA\n\n{best_san} ({frm}→{to})\n\n"
            "Zöld nyíl = ajánlott lépés\nNarancssárga nyíl = folytatás\n\n"
            "A részletes magyarázat az „Edző és értékelés” fülön olvasható.")
        self.draw_board(force=True)
        self.update_status()

    def after_player_move_practice(self, fen_before, played_uci, played_san):
        if self.board.is_game_over():
            self.finish_practice_game()
            return
        if self.coach_enabled.get() and self.engine_ready:
            record = None
            for rec in reversed(self.move_records):
                if rec["by"] == "player" and rec["loss"] is None:
                    record = rec
                    break
            self.pending_coach_record = record
            self.engine_thinking = True
            self.set_suggestion("Edző értékeli a lépésedet…")
            self.update_status()
            self.worker.submit({
                "kind": "coach", "epoch": self.epoch,
                "fen_before": fen_before, "fen_after": self.board.fen(),
                "played_uci": played_uci, "played_san": played_san,
                "time": COACH_TIME,
            })
        else:
            self.request_opponent_move()

    def finish_practice_game(self):
        self.engine_thinking = False
        result_text = self.result_text()
        self.set_suggestion(f"A JÁTSZMA VÉGET ÉRT\n\n{result_text}\n\n"
                            "A készségértékelést lent, az „Edző és értékelés” fülön találod.")
        self.update_status()
        self.show_assessment(save=True, announce=True)

    def evaluated_records(self):
        return [r for r in self.move_records if r.get("by") == "player" and r.get("loss") is not None]

    def compute_assessment(self):
        records = self.evaluated_records()
        if not records:
            return None
        losses = [min(r["loss"], 1000) for r in records]
        acpl = sum(losses) / len(losses)
        rating = estimate_rating(acpl)
        best_count = sum(1 for r in records if r["loss"] <= 10)
        good_count = sum(1 for r in records if r["loss"] <= 60)
        blunders = sum(1 for r in records if r["loss"] > 250)
        mistakes = sum(1 for r in records if 120 < r["loss"] <= 250)
        return {
            "moves": len(records), "acpl": acpl, "rating": rating,
            "category": rating_category(rating),
            "accuracy": accuracy_from_acpl(acpl),
            "best_pct": 100.0 * best_count / len(records),
            "good_pct": 100.0 * good_count / len(records),
            "blunders": blunders, "mistakes": mistakes,
        }

    def assessment_lines(self, data, saved_history=None):
        lines = [
            "— KÉSZSÉGFELMÉRÉS —",
            f"Értékelt lépések: {data['moves']}",
            f"Átlagos cp-veszteség (ACPL): {data['acpl']:.1f}",
            f"Pontosság: kb. {data['accuracy']:.0f}%",
            f"Legjobb lépések aránya: {data['best_pct']:.0f}%",
            f"Jó vagy jobb lépések: {data['good_pct']:.0f}%",
            f"Nagy hibák: {data['blunders']}  •  Hibák: {data['mistakes']}",
            f"Becsült játékerő: ~{data['rating']} Elo ({data['category']})",
        ]
        if data["blunders"] >= 2:
            lines.append("Fókusz: kevésbé siess kritikus állásokban. Lépés előtt nézd meg, "
                         "milyen figurákat fenyeget az ellenfél (lógó figurák ellenőrzése).")
        elif data["mistakes"] >= 2:
            lines.append("Fókusz: a pontatlan lépések körül összpontosíts. Nézd meg, melyik "
                         "lépésed után fordult meg hirtelen az értékelés, és tanuld meg a mintát.")
        elif data["acpl"] <= 30:
            lines.append("Erős játék! Fókuszálj a tervkészítésre és a pozíciós nyomásra.")
        else:
            lines.append("Fókusz: próbálj minden lépés előtt legalább egy ellenfél-fenyegetést "
                         "és egy saját tervet átgondolni.")
        history = saved_history if saved_history is not None else self.load_stats()
        if history:
            recent = history[-5:]
            trail = " → ".join(str(g.get("rating", "?")) for g in recent)
            lines.append(f"Legutóbbi játékok becsült értéke: {trail}")
            lines.append(f"Összes befejezett gyakorlójáték: {len(history)}")
        return lines

    def show_assessment(self, save=False, announce=False):
        data = self.compute_assessment()
        if data is None:
            self.append_coach("— KÉSZSÉGFELMÉRÉS —\nMég nincs elég értékelt lépés. "
                               "Játssz néhány lépést Practice módban (edző bekapcsolva), "
                               "és itt jelenik meg az összefoglaló.")
            self.notebook.select(self.coach_tab_index)
            return
        history_before = self.load_stats()
        lines = self.assessment_lines(data, saved_history=history_before)
        for line in lines:
            self.append_coach(line)
        self.notebook.select(self.coach_tab_index)
        if save and self.is_practice:
            self.save_stats(data)

    def load_stats(self):
        try:
            with open(STATS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def save_stats(self, data):
        if self.stats_saved_this_game:
            return
        self.stats_saved_this_game = True
        history = self.load_stats()
        history.append({
            "rating": data["rating"], "acpl": round(data["acpl"], 1),
            "accuracy": round(data["accuracy"], 1), "moves": data["moves"],
            "result": self.result_text(),
        })
        try:
            with open(STATS_FILE, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=1)
        except Exception:
            pass

    def append_coach(self, text):
        if not hasattr(self, "coach_log"):
            return
        self.coach_log.config(state="normal")
        self.coach_log.insert(tk.END, text + "\n\n")
        self.coach_log.config(state="disabled")
        self.coach_log.see(tk.END)

    def result_text(self):
        if self.board.is_checkmate():
            winner = "Fehér" if self.board.turn == chess.BLACK else "Fekete"
            return f"Sakkmatt – {winner} nyert."
        if self.board.is_stalemate():
            return "Patt – döntetlen."
        if self.board.is_insufficient_material():
            return "Döntetlen – elégtelen figuraanyag."
        if self.board.is_seventyfive_moves():
            return "Döntetlen – 75 lépés."
        if self.board.is_fivefold_repetition():
            return "Döntetlen – ismétlés."
        if self.board.can_claim_draw():
            return "Döntetlen (igényelhető)."
        return "A játszma véget ért."

    def on_mode_changed(self, value=None):
        self.invalidate_pending()
        self.selected_square = None
        self.best_move = None
        self.pending_coach_record = None
        self.creative_undo_stack.clear()
        self.move_records = []
        self.stats_saved_this_game = False
        self.clear_arrows()
        self.selected_placement = None
        if self.is_creative:
            self.side_to_move.set("Fehér" if self.board.turn == chess.WHITE else "Fekete")
        self.refresh_mode_controls()
        self.append_coach(f"—— Mód: {self.current_mode} ——")
        if self.is_practice:
            self.set_suggestion("Practice Mode\n\nTe játszol a Stockfish ellen.\n"
                                "Állítsd be a nehézséget lent, és lépj bátran!")
            if not self.board.is_game_over() and self.board.turn != (chess.WHITE if self.player_is_white() else chess.BLACK):
                self.request_opponent_move()
        else:
            self.request_analysis()
        self.draw_board(force=True)
        self.update_status()

    def refresh_mode_controls(self):
        practice = self.is_practice
        creative = self.is_creative
        self.turn_menu.configure(state="normal" if creative else "disabled")
        skill_state = "normal" if practice else "disabled"
        self.skill_scale.configure(state=skill_state)
        self.coach_checkbox.configure(state=skill_state)
        self.assessment_button.configure(state="normal" if practice else "disabled")
        self.hint_button.configure(state="disabled" if creative else "normal")
        self.refresh_button.configure(state="disabled" if practice else "normal")
        palette_state = "normal" if creative else "disabled"
        if hasattr(self, "placement_buttons"):
            for btn in self.placement_buttons.values():
                btn.configure(state=palette_state)
            self.placement_color_menu.configure(state=palette_state)
        if not creative:
            self.selected_placement = None
            self.refresh_placement_buttons()
        if practice:
            self.suggestion_title.set("EDZŐ TIPPJE")
            self.mode_label.config(
                text="PRACTICE MODE – Játsz a Stockfish ellen a beállított nehézségen. "
                     "Az edző minden lépésedet értékeli.",
                fg=GREEN)
        elif creative:
            self.suggestion_title.set("AJÁNLOTT LÉPÉS")
            self.mode_label.config(
                text="CREATIVE MODE AKTÍV – Kattints egy figurára, majd a célmezőre. "
                     "Jobb kattintás: támadás-nyilak. Középső kattintás: figura törlése.",
                fg=GREEN)
        else:
            self.suggestion_title.set("AJÁNLOTT LÉPÉS")
            self.mode_label.config(
                text="Asszisztens mód – szabályos sakk-lépések, Stockfish-ajánlással",
                fg=MUTED)

    def on_hint_toggled(self):
        # Azonnal újrarajzoljuk: kikapcsolva a zöld mezők eltűnnek.
        self.draw_board(force=True)

    def update_difficulty_label(self):
        skill = self.skill_level.get()
        presets = [
            (0, 2, "Nagyon kezdő (~400 Elo)"),
            (3, 6, "Kezdő (~800 Elo)"),
            (7, 10, "Haladó kezdő (~1200 Elo)"),
            (11, 14, "Középhaladó (~1600 Elo)"),
            (15, 17, "Erős játékos (~2000 Elo)"),
            (18, 20, "Mester szint (~2400+ Elo)"),
        ]
        text = next(label for lo, hi, label in presets if lo <= skill <= hi)
        self.difficulty_label.set(f"Szint {skill}/20 — {text}")

    def on_color_changed(self, value=None):
        self.selected_square = None
        if self.is_practice and self.board.move_stack:
            self.new_game()
            return
        self.best_move = None
        self.draw_board(force=True)
        if not self.is_practice:
            self.invalidate_pending()
            self.request_analysis()

    def refresh_placement_buttons(self):
        if not hasattr(self, "placement_buttons"):
            return
        for ptype, btn in self.placement_buttons.items():
            selected = self.selected_placement is not None and self.selected_placement[0] == ptype
            btn.configure(bg="#3d5a2a" if selected else PANEL)

    def on_placement_color_changed(self, value=None):
        is_white = self.placement_color.get() == "Fehér"
        if self.selected_placement is not None:
            self.selected_placement = (self.selected_placement[0], is_white)
        for ptype, btn in self.placement_buttons.items():
            glyph = PIECES[chess.Piece(ptype, chess.WHITE if is_white else chess.BLACK).symbol()]
            btn.configure(text=f"{glyph} {self.placement_names[ptype]}")
        self.refresh_placement_buttons()

    def toggle_placement(self, piece_type):
        is_white = self.placement_color.get() == "Fehér"
        candidate = (piece_type, is_white)
        if self.selected_placement == candidate:
            self.selected_placement = None
        else:
            self.selected_placement = candidate
        self.refresh_placement_buttons()
        if self.selected_placement is not None:
            color_name = "Fehér" if is_white else "Fekete"
            self.set_suggestion(f"Felhelyezés: {self.placement_names[piece_type]} ({color_name})\n\n"
                                "Most kattints egy táblamezőre a felhelyezéshez.")

    def place_extra_piece(self, square):
        piece_type, is_white = self.selected_placement
        existing = self.board.piece_at(square)
        if existing is not None and existing.piece_type == chess.KING:
            self.set_suggestion("Királyra nem helyezhetsz figurát – mindkét királynak a táblán kell maradnia.")
            return
        self.invalidate_pending()
        self.clear_arrows()
        self.save_creative_position()
        self.board.set_piece_at(square, chess.Piece(piece_type, is_white))
        self.board.castling_rights = chess.BB_EMPTY
        self.board.ep_square = None
        self.board.halfmove_clock = 0
        self.board.clear_stack()
        self.selected_square = None
        self.best_move = None
        self.draw_board(force=True)
        self.maybe_promote_creative(square)

    def maybe_promote_creative(self, square):
        piece = self.board.piece_at(square)
        if piece is None or piece.piece_type != chess.PAWN:
            self.request_analysis()
            return
        rank = chess.square_rank(square)
        if (piece.color == chess.WHITE and rank == 7) or (piece.color == chess.BLACK and rank == 0):
            self.choose_promotion_piece(piece.color, lambda ptype: self._finish_creative_promotion(square, ptype))
        else:
            self.request_analysis()

    def _finish_creative_promotion(self, square, piece_type):
        if piece_type is not None:
            piece = self.board.piece_at(square)
            if piece is not None:
                self.board.set_piece_at(square, chess.Piece(piece_type, piece.color))
                self.draw_board(force=True)
        self.request_analysis()

    def choose_promotion_piece(self, color, callback):
        window = tk.Toplevel(self.root)
        window.title("Gyalogátváltozás")
        window.geometry("480x175")
        window.resizable(False, False)
        window.transient(self.root)
        window.grab_set()
        window.configure(bg=PANEL)
        tk.Label(window, text="A gyalog az utolsó sorba ért. Mivé változzon?",
                 font=("Arial", 14, "bold"), bg=PANEL, fg=TEXT).pack(pady=14)
        frame = tk.Frame(window, bg=PANEL)
        frame.pack()
        names = {chess.QUEEN: "VEZÉR", chess.ROOK: "BÁSTYA", chess.BISHOP: "FUTÓ", chess.KNIGHT: "HUSZÁR"}
        done = {"value": False}

        def finish(ptype):
            if done["value"]:
                return
            done["value"] = True
            window.destroy()
            callback(ptype)

        for ptype, name in names.items():
            glyph = PIECES[chess.Piece(ptype, color).symbol()]
            tk.Button(frame, text=f"{glyph} {name}",
                      command=lambda pt=ptype: finish(pt),
                      font=("Arial", 11, "bold"), padx=10, pady=8).pack(side="left", padx=4)
        tk.Button(window, text="Mégse (maradjon gyalog)",
                  command=lambda: finish(None),
                  font=("Arial", 10), padx=10, pady=6).pack(pady=10)
        window.protocol("WM_DELETE_WINDOW", lambda: finish(None))

    def save_creative_position(self):
        self.creative_undo_stack.append(self.board.copy(stack=False))

    def on_turn_changed(self, value=None):
        if not self.is_creative:
            return
        self.invalidate_pending()
        self.board.turn = chess.WHITE if self.side_to_move.get() == "Fehér" else chess.BLACK
        self.board.clear_stack()
        self.selected_square = None
        self.best_move = None
        self.draw_board(force=True)
        self.request_analysis()

    def creative_move_piece(self, source, target):
        piece = self.board.piece_at(source)
        if piece is None:
            return
        self.invalidate_pending()
        self.save_creative_position()
        self.board.remove_piece_at(source)
        self.board.set_piece_at(target, piece)
        self.board.castling_rights = chess.BB_EMPTY
        self.board.ep_square = None
        self.board.halfmove_clock = 0
        self.board.clear_stack()
        self.selected_square = None
        self.best_move = None
        self.clear_arrows()
        self.draw_board(force=True)
        self.maybe_promote_creative(target)

    def creative_remove_piece(self, square):
        piece = self.board.piece_at(square)
        if piece is None:
            return
        if piece.piece_type == chess.KING:
            messagebox.showinfo(
                "Király nem törölhető",
                "A Stockfish elemzéséhez mindkét királynak a táblán kell maradnia.")
            return
        self.invalidate_pending()
        self.save_creative_position()
        self.board.remove_piece_at(square)
        self.board.castling_rights = chess.BB_EMPTY
        self.board.ep_square = None
        self.board.clear_stack()
        self.selected_square = None
        self.best_move = None
        self.clear_arrows()
        self.draw_board(force=True)
        self.request_analysis()

    def display_to_square(self, col, row):
        if self.is_flipped():
            file_index, rank_index = 7 - col, row
        else:
            file_index, rank_index = col, 7 - row
        return chess.square(file_index, rank_index)

    def square_to_display(self, square):
        file_index = chess.square_file(square)
        rank_index = chess.square_rank(square)
        if self.is_flipped():
            return 7 - file_index, rank_index
        return file_index, 7 - rank_index

    def on_canvas_configure(self, event=None):
        if self._resize_after_id is not None:
            try:
                self.root.after_cancel(self._resize_after_id)
            except tk.TclError:
                pass
        self._resize_after_id = self.root.after(20, self._flush_resize)

    def _flush_resize(self):
        self._resize_after_id = None
        self.draw_board()

    def piece_font(self, square_size):
        size = max(20, int(square_size * 0.68))
        if size not in self._font_cache:
            self._font_cache[size] = ("Segoe UI Symbol", size)
        return self._font_cache[size]

    def draw_board(self, event=None, force=False):
        if not hasattr(self, "canvas"):
            return
        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()
        if width < 100 or height < 100:
            return
        size = min(width, height) - 30
        square_size = size / 8
        board_x = (width - size) / 2
        board_y = (height - size) / 2
        best_uci = self.best_move.uci() if self.best_move else ""
        signature = (
            self.board.fen(), self.selected_square, best_uci,
            self.is_flipped(), int(size), self.current_mode, tuple(self.arrows), tuple(self.user_arrows),
        )
        if not force and signature == self._draw_signature:
            return
        self._draw_signature = signature
        self.board_size = size
        self.square_size = square_size
        self.board_x = board_x
        self.board_y = board_y
        canvas = self.canvas
        canvas.delete("all")
        font = self.piece_font(square_size)
        for row in range(8):
            for col in range(8):
                square = self.display_to_square(col, row)
                x1 = board_x + col * square_size
                y1 = board_y + row * square_size
                x2 = x1 + square_size
                y2 = y1 + square_size
                color = LIGHT if (row + col) % 2 == 0 else DARK
                if square == self.selected_square:
                    color = SELECTED
                if self.best_move is not None and self.show_hints.get():
                    if square == self.best_move.from_square:
                        color = BEST_FROM
                    elif square == self.best_move.to_square:
                        color = BEST_TO
                canvas.create_rectangle(x1, y1, x2, y2, fill=color, outline=color)
                coord_color = DARK if color == LIGHT else LIGHT
                if col == 0:
                    canvas.create_text(x1 + 5, y1 + 5, text=str(chess.square_rank(square) + 1),
                                       anchor="nw", font=("Arial", 10, "bold"), fill=coord_color)
                if row == 7:
                    canvas.create_text(x2 - 5, y2 - 5, text=chr(97 + chess.square_file(square)),
                                       anchor="se", font=("Arial", 10, "bold"), fill=coord_color)
                piece = self.board.piece_at(square)
                if piece is not None:
                    symbol = PIECES[piece.symbol()]
                    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                    piece_color = WHITE_PIECE if piece.color == chess.WHITE else BLACK_PIECE
                    if piece.color == chess.WHITE:
                        canvas.create_text(cx + 1, cy + 2, text=symbol, font=font, fill="#333333")
                    canvas.create_text(cx, cy, text=symbol, font=font, fill=piece_color)
        for arrow_from, arrow_to in self.user_arrows:
            fc, fr = self.square_to_display(arrow_from)
            tc, tr = self.square_to_display(arrow_to)
            ax1 = board_x + (fc + 0.5) * square_size
            ay1 = board_y + (fr + 0.5) * square_size
            ax2 = board_x + (tc + 0.5) * square_size
            ay2 = board_y + (tr + 0.5) * square_size
            dx, dy = ax2 - ax1, ay2 - ay1
            length = (dx * dx + dy * dy) ** 0.5 or 1.0
            shorten = square_size * 0.30
            ex = ax2 - dx / length * shorten
            ey = ay2 - dy / length * shorten
            canvas.create_line(
                ax1, ay1, ex, ey, fill="#e53935",
                width=max(3, int(square_size * 0.09)),
                arrow="last",
                arrowshape=(int(square_size * 0.38), int(square_size * 0.55), int(square_size * 0.20)),
            )

        for arrow_from, arrow_to, arrow_color in self.arrows:
            fc, fr = self.square_to_display(arrow_from)
            tc, tr = self.square_to_display(arrow_to)
            ax1 = board_x + (fc + 0.5) * square_size
            ay1 = board_y + (fr + 0.5) * square_size
            ax2 = board_x + (tc + 0.5) * square_size
            ay2 = board_y + (tr + 0.5) * square_size
            dx, dy = ax2 - ax1, ay2 - ay1
            length = (dx * dx + dy * dy) ** 0.5 or 1.0
            shorten = square_size * 0.30
            ex = ax2 - dx / length * shorten
            ey = ay2 - dy / length * shorten
            canvas.create_line(
                ax1, ay1, ex, ey, fill=arrow_color,
                width=max(3, int(square_size * 0.10)),
                arrow="last",
                arrowshape=(int(square_size * 0.38), int(square_size * 0.55), int(square_size * 0.20)),
            )

        if self.selected_square is not None and not self.is_creative:
            for move in self.board.legal_moves:
                if move.from_square == self.selected_square:
                    col, row = self.square_to_display(move.to_square)
                    cx = board_x + (col + 0.5) * square_size
                    cy = board_y + (row + 0.5) * square_size
                    canvas.create_oval(cx - 7, cy - 7, cx + 7, cy + 7, fill="#276b35", outline="")

    def square_from_event(self, event):
        if self.square_size <= 0:
            return None
        col = int((event.x - self.board_x) / self.square_size)
        row = int((event.y - self.board_y) / self.square_size)
        if not (0 <= col < 8 and 0 <= row < 8):
            return None
        return self.display_to_square(col, row)

    def canvas_clicked(self, event):
        square = self.square_from_event(event)
        if square is None:
            return
        if self.is_creative:
            self.creative_clicked(square)
        elif self.is_practice:
            self.practice_clicked(square)
        else:
            self.normal_clicked(square)

    def creative_clicked(self, square):
        if self.selected_placement is not None:
            self.place_extra_piece(square)
            return
        piece = self.board.piece_at(square)
        if self.selected_square is None:
            if piece is None:
                return
            self.selected_square = square
            self.draw_board()
            return
        if square == self.selected_square:
            self.selected_square = None
            self.draw_board()
            return
        self.creative_move_piece(self.selected_square, square)

    def practice_clicked(self, square):
        if self.engine_thinking or self.board.is_game_over():
            return
        if self.board.turn != (chess.WHITE if self.player_is_white() else chess.BLACK):
            return
        self.normal_clicked(square)

    def normal_clicked(self, square):
        if self.board.is_game_over():
            return
        piece = self.board.piece_at(square)
        if self.selected_square is None:
            if piece is None or piece.color != self.board.turn:
                return
            self.selected_square = square
            self.draw_board()
            return
        if square == self.selected_square:
            self.selected_square = None
            self.draw_board()
            return
        if piece is not None and piece.color == self.board.turn:
            self.selected_square = square
            self.draw_board()
            return
        possible = [
            m for m in self.board.legal_moves
            if m.from_square == self.selected_square and m.to_square == square
        ]
        if not possible:
            self.selected_square = None
            self.draw_board()
            return
        if len(possible) > 1:
            self.choose_promotion(possible)
        else:
            self.apply_move(possible[0], by_engine=False)

    def clear_user_arrows(self):
        self.user_arrows = []
        self.draw_board(force=True)

    def toggle_attack_arrows(self, square):
        piece = self.board.piece_at(square)
        if piece is None:
            # Üres mezőre jobb kattintás: minden piros nyíl törlése.
            self.user_arrows = []
            self.draw_board(force=True)
            return
        existing = [a for a in self.user_arrows if a[0] == square]
        if existing:
            self.user_arrows = [a for a in self.user_arrows if a[0] != square]
        else:
            for target in sorted(self.board.attacks(square)):
                self.user_arrows.append((square, target))
        self.draw_board(force=True)

    def right_click(self, event):
        square = self.square_from_event(event)
        if square is not None:
            self.toggle_attack_arrows(square)

    def middle_click(self, event):
        # Creative módban a középső kattintás törli a figurát
        # (a jobb kattintás mostantól a támadás-nyilaké).
        if not self.is_creative:
            return
        square = self.square_from_event(event)
        if square is not None:
            self.creative_remove_piece(square)

    def choose_promotion(self, moves):
        window = tk.Toplevel(self.root)
        window.title("Gyalogátváltozás")
        window.geometry("430x160")
        window.resizable(False, False)
        window.transient(self.root)
        window.grab_set()
        window.configure(bg=PANEL)
        tk.Label(window, text="Válaszd ki az új figurát:", font=("Arial", 14, "bold"),
                 bg=PANEL, fg=TEXT).pack(pady=15)
        frame = tk.Frame(window, bg=PANEL)
        frame.pack()
        names = {
            chess.QUEEN: "VEZÉR", chess.ROOK: "BÁSTYA",
            chess.BISHOP: "FUTÓ", chess.KNIGHT: "HUSZÁR",
        }
        for move in moves:
            def choose(selected=move):
                window.destroy()
                self.apply_move(selected, by_engine=False)
            tk.Button(frame, text=names[move.promotion], command=choose,
                      font=("Arial", 11, "bold"), padx=10, pady=8).pack(side="left", padx=4)

        def cancel():
            window.destroy()
            self.selected_square = None
            self.draw_board()

        window.protocol("WM_DELETE_WINDOW", cancel)

    def apply_move(self, move, by_engine=False):
        if move not in self.board.legal_moves:
            return
        fen_before = self.board.fen()
        played_san = self.board.san(move)
        move_number = self.board.fullmove_number
        is_white = self.board.turn
        self.board.push(move)
        entry = f"{move_number}. {played_san}" if is_white else f"{move_number}... {played_san}"
        self.history.insert(tk.END, entry)
        self.history.see(tk.END)
        if self.is_practice:
            self.move_records.append({
                "by": "engine" if by_engine else "player",
                "loss": None, "label": None, "icon": "",
            })
        self.selected_square = None
        self.clear_arrows()
        if not by_engine:
            self.best_move = None
        self.draw_board()
        if self.is_practice and not by_engine:
            self.after_player_move_practice(fen_before, move.uci(), played_san)
        elif self.is_practice and by_engine:
            if self.board.is_game_over():
                self.finish_practice_game()
            else:
                self.update_status()
        elif not self.is_practice:
            self.invalidate_pending()
            self.request_analysis()
        self.update_status()

    def undo_move(self):
        if self.is_creative:
            if not self.creative_undo_stack:
                return
            self.invalidate_pending()
            self.board = self.creative_undo_stack.pop()
            self.side_to_move.set("Fehér" if self.board.turn == chess.WHITE else "Fekete")
            self.clear_arrows()
            self.selected_square = None
            self.best_move = None
            self.draw_board(force=True)
            self.request_analysis()
            self.update_status()
            return
        if not self.board.move_stack:
            return
        self.invalidate_pending()
        self.pending_coach_record = None
        self.stats_saved_this_game = False
        if self.is_practice:
            player_turn = chess.WHITE if self.player_is_white() else chess.BLACK
            # Helyes visszavonás: a játékos UTOLSÓ lépése előtti álláshoz
            # ugrunk. Ha az engine már válaszolt, az ő lépését is
            # töröljük; ha még gondolkodik, csak a játékos lépését.
            if self.board.turn == player_turn and self.board.move_stack:
                self.board.pop()
                if self.move_records:
                    self.move_records.pop()
            if self.board.move_stack:
                self.board.pop()
                if self.move_records:
                    self.move_records.pop()
        else:
            self.board.pop()
            if self.move_records:
                self.move_records.pop()
        self.selected_square = None
        self.best_move = None
        self.clear_arrows()
        self.refresh_history()
        self.draw_board(force=True)
        if self.is_practice:
            if not self.board.is_game_over() and self.board.turn != player_turn:
                # Biztonsági háló: az engine soha nem ragadhat be nálunk.
                self.set_suggestion("Lépés visszavonva. A Stockfish lép újra…")
                self.request_opponent_move()
            else:
                self.set_suggestion("Lépés visszavonva. Te következel.")
        else:
            self.request_analysis()
        self.update_status()

    def refresh_history(self):
        self.history.delete(0, tk.END)
        temp = chess.Board()
        for i, move in enumerate(self.board.move_stack):
            number = temp.fullmove_number
            is_white = temp.turn
            notation = temp.san(move)
            temp.push(move)
            entry = f"{number}. {notation}" if is_white else f"{number}... {notation}"
            if i < len(self.move_records) and self.move_records[i].get("icon"):
                entry += f"  {self.move_records[i]['icon']}"
            self.history.insert(tk.END, entry)
        self.history.see(tk.END)

    def new_game(self):
        self.invalidate_pending()
        self.board = chess.Board()
        self.selected_square = None
        self.best_move = None
        self.pending_coach_record = None
        self.creative_undo_stack.clear()
        self.move_records = []
        self.stats_saved_this_game = False
        self.history.delete(0, tk.END)
        self.clear_arrows()
        self.side_to_move.set("Fehér")
        self.append_coach("—— Új játszma ——")
        self.draw_board(force=True)
        if self.is_practice:
            if not self.player_is_white():
                self.set_suggestion("Feketével játszol. A Stockfish kezdi a játékot…")
                self.request_opponent_move()
            else:
                self.set_suggestion("Új gyakorlójáték. Te lépsz először – sok sikert!")
        else:
            self.request_analysis()
        self.update_status()

    def update_status(self):
        if not hasattr(self, "status_label"):
            return
        if self.board.is_game_over():
            text = self.result_text()
        elif self.engine_thinking:
            text = "Stockfish gondolkodik…"
        elif self.is_creative:
            text = f"Következő: {self.side_to_move.get()} (Creative Mode – szabad szerkesztés)"
        elif self.is_practice:
            mine = self.board.turn == (chess.WHITE if self.player_is_white() else chess.BLACK)
            text = "Te következel." if mine else "Az ellenfél következik…"
            if self.board.is_check():
                text += " Sakkban vagy!"
        else:
            mine = self.board.turn == (chess.WHITE if self.player_is_white() else chess.BLACK)
            text = "Te következel – segíthetsz a Stockfish-sel." if mine else "Az ellenfél következik (rögzítsd a lépését)."
            if self.board.is_check():
                text += " Sakk!"
        self.status_label.config(text=text)

    def close(self):
        self.closing = True
        self.epoch += 1
        try:
            self.worker.submit(None)
        except Exception:
            pass
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = ChessAssistant(root)
    root.mainloop()
