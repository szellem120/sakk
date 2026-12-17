
import os
import tkinter as tk
from tkinter import messagebox

import chess
import chess.engine


# ============================================================
# BEÁLLÍTÁSOK
# ============================================================

STOCKFISH_LOCATION = (
    r"C:\Users\szent\Downloads"
    r"\stockfish-windows-x86-64-universal\stockfish"
)

ENGINE_TIME = 0.5

BG = "#20252d"
PANEL = "#2b323d"
TEXT = "#f1f4f8"
MUTED = "#aeb8c5"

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


# ============================================================
# STOCKFISH MEGKERESÉSE
# ============================================================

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
            len(path)
        )
    )

    return candidates[0]


# ============================================================
# FŐ PROGRAM
# ============================================================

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
        self.engine = None
        self.engine_path = None

        self.selected_square = None
        self.best_move = None

        self.square_size = 0
        self.board_size = 0
        self.board_x = 0
        self.board_y = 0

        self.free_mode = tk.BooleanVar(value=False)
        self.player_color = tk.StringVar(value="Fehér")
        self.side_to_move = tk.StringVar(value="Fehér")

        self.free_undo_stack = []

        self.create_interface()
        self.connect_engine()

        self.draw_board()
        self.update_suggestion()

        self.root.protocol("WM_DELETE_WINDOW", self.close)

    # ========================================================
    # FELÜLET
    # ========================================================

    def create_interface(self):

        # felső fejléc

        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=22, pady=(15, 8))

        tk.Label(
            header,
            text="CHESS ASSISTANT",
            font=("Arial", 25, "bold"),
            fg=TEXT,
            bg=BG
        ).pack(anchor="w")

        tk.Label(
            header,
            text="Chess",
            font=("Arial", 11),
            fg=MUTED,
            bg=BG
        ).pack(anchor="w", pady=(2, 0))

        # Vezérlősor

        controls = tk.Frame(self.root, bg=BG)
        controls.pack(fill="x", padx=22, pady=10)

        tk.Label(
            controls,
            text="Saját szín:",
            font=("Arial", 12, "bold"),
            fg=TEXT,
            bg=BG
        ).pack(side="left", padx=(0, 8))

        color_menu = tk.OptionMenu(
            controls,
            self.player_color,
            "Fehér",
            "Fekete",
            command=self.on_color_changed
        )

        self.style_menu(color_menu)
        color_menu.pack(side="left", padx=(0, 12))

        self.create_button(
            controls, "Visszavonás", self.undo_move
        )

        self.create_button(
            controls, "Új játszma", self.new_game
        )

        self.create_button(
            controls, "Ajánlás frissítése", self.update_suggestion
        )

        # Free Mode kapcsoló

        self.free_checkbox = tk.Checkbutton(
            controls,
            text="FREE MODE",
            variable=self.free_mode,
            command=self.toggle_free_mode,
            font=("Arial", 11, "bold"),
            bg=BG,
            fg="#a8d879",
            selectcolor=PANEL,
            activebackground=BG,
            activeforeground="#a8d879"
        )
        self.free_checkbox.pack(side="left", padx=15)

        # Free Mode-ban következő játékos

        tk.Label(
            controls,
            text="Következő:",
            font=("Arial", 11, "bold"),
            fg=TEXT,
            bg=BG
        ).pack(side="left", padx=(10, 5))

        self.turn_menu = tk.OptionMenu(
            controls,
            self.side_to_move,
            "Fehér",
            "Fekete",
            command=self.on_turn_changed
        )

        self.style_menu(self.turn_menu)
        self.turn_menu.pack(side="left")

        # Központi tartalom

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=22, pady=10)

        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        # Sakktábla

        board_panel = tk.Frame(body, bg=BG)
        board_panel.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(0, 20)
        )

        self.canvas = tk.Canvas(
            board_panel,
            bg=BG,
            highlightthickness=0,
            width=680,
            height=680
        )

        self.canvas.pack(fill="both", expand=True)

        self.canvas.bind("<Configure>", self.draw_board)
        self.canvas.bind("<Button-1>", self.canvas_clicked)
        self.canvas.bind("<Button-3>", self.right_click)

        # Jobb oldali panel

        side = tk.Frame(
            body,
            bg=PANEL,
            padx=18,
            pady=15
        )

        side.grid(row=0, column=1, sticky="nsew")

        side.grid_columnconfigure(0, weight=1)
        side.grid_rowconfigure(5, weight=1)

        self.create_section_title(side, "AJÁNLOTT LÉPÉS", 0)

        self.suggestion_label = tk.Label(
            side,
            text="Elemzés folyamatban...",
            font=("Arial", 13),
            fg=TEXT,
            bg=PANEL,
            justify="left",
            anchor="nw",
            wraplength=420
        )

        self.suggestion_label.grid(
            row=1,
            column=0,
            sticky="ew",
            pady=(8, 18)
        )

        self.create_section_title(side, "JÁTÉK ÁLLAPOTA", 2)

        self.status_label = tk.Label(
            side,
            text="",
            font=("Arial", 12, "bold"),
            fg="#a8d879",
            bg=PANEL,
            justify="left",
            anchor="w"
        )

        self.status_label.grid(
            row=3,
            column=0,
            sticky="ew",
            pady=(8, 18)
        )

        self.create_section_title(side, "LÉPÉSELŐZMÉNY", 4)

        history_frame = tk.Frame(side, bg=PANEL)
        history_frame.grid(
            row=5,
            column=0,
            sticky="nsew"
        )

        scrollbar = tk.Scrollbar(history_frame)
        scrollbar.pack(side="right", fill="y")

        self.history = tk.Listbox(
            history_frame,
            font=("Consolas", 12),
            bg="#1d232b",
            fg=TEXT,
            selectbackground="#426d9b",
            selectforeground="#ffffff",
            relief="flat",
            borderwidth=0,
            yscrollcommand=scrollbar.set
        )

        self.history.pack(
            side="left",
            fill="both",
            expand=True
        )

        scrollbar.config(command=self.history.yview)

        # Alsó állapotsor

        self.engine_label = tk.Label(
            self.root,
            text="Stockfish: keresés...",
            font=("Arial", 10),
            fg=MUTED,
            bg=BG,
            justify="left",
            anchor="w",
            wraplength=1400
        )

        self.engine_label.pack(
            fill="x",
            padx=22,
            pady=(5, 5)
        )

        self.mode_label = tk.Label(
            self.root,
            text="Normál játékmód",
            font=("Arial", 10, "bold"),
            fg=MUTED,
            bg=BG,
            anchor="w"
        )

        self.mode_label.pack(
            fill="x",
            padx=22,
            pady=(0, 10)
        )

        self.turn_menu.configure(state="disabled")

    def style_menu(self, menu):

        menu.config(
            font=("Arial", 11),
            width=9,
            bg=PANEL,
            fg=TEXT,
            activebackground="#414b59",
            activeforeground=TEXT,
            highlightthickness=0
        )

        menu["menu"].config(
            bg=PANEL,
            fg=TEXT,
            activebackground="#414b59",
            activeforeground=TEXT
        )

    def create_button(self, parent, text, command):

        tk.Button(
            parent,
            text=text,
            command=command,
            font=("Arial", 11, "bold"),
            bg=PANEL,
            fg=TEXT,
            activebackground="#465365",
            activeforeground="#ffffff",
            relief="flat",
            padx=16,
            pady=9,
            cursor="hand2"
        ).pack(side="left", padx=5)

    def create_section_title(self, parent, text, row):

        tk.Label(
            parent,
            text=text,
            font=("Arial", 14, "bold"),
            fg=TEXT,
            bg=PANEL,
            anchor="w"
        ).grid(
            row=row,
            column=0,
            sticky="ew",
            pady=(3, 0)
        )

    # ========================================================
    # STOCKFISH
    # ========================================================

    def connect_engine(self):

        self.engine_path = find_stockfish(STOCKFISH_LOCATION)

        if self.engine_path is None:

            self.engine_label.config(
                text="HIBA: Stockfish EXE fájl nem található."
            )

            messagebox.showerror(
                "Stockfish hiba",
                "Nem található Stockfish EXE fájl ebben a mappában:\n\n"
                + STOCKFISH_LOCATION
            )
            return

        try:

            self.engine = chess.engine.SimpleEngine.popen_uci(
                self.engine_path
            )

            self.engine_label.config(
                text="STOCKFISH CSATLAKOZTATVA: "
                + self.engine_path
            )

        except Exception as error:

            self.engine = None

            self.engine_label.config(
                text="Stockfish indítási hiba."
            )

            messagebox.showerror(
                "Stockfish indítási hiba",
                str(error)
            )

    # ========================================================
    # NÉZET IRÁNYA
    # ========================================================

    def is_flipped(self):
        return self.player_color.get() == "Fekete"

    def display_to_square(self, col, row):

        if self.is_flipped():
            file_index = 7 - col
            rank_index = row
        else:
            file_index = col
            rank_index = 7 - row

        return chess.square(file_index, rank_index)

    def square_to_display(self, square):

        file_index = chess.square_file(square)
        rank_index = chess.square_rank(square)

        if self.is_flipped():
            col = 7 - file_index
            row = rank_index
        else:
            col = file_index
            row = 7 - rank_index

        return col, row

    def on_color_changed(self, value=None):

        self.selected_square = None
        self.draw_board()
        self.update_suggestion()

    # ========================================================
    # FREE MODE
    # ========================================================

    def toggle_free_mode(self):

        self.selected_square = None
        self.best_move = None
        self.free_undo_stack.clear()

        if self.free_mode.get():

            self.side_to_move.set(
                "Fehér" if self.board.turn == chess.WHITE else "Fekete"
            )

            self.turn_menu.configure(state="normal")

            self.mode_label.config(
                text=(
                    "FREE MODE AKTÍV – "
                    "Kattints egy figurára, majd a célmezőre. "
                    "Jobb kattintás: figura törlése."
                ),
                fg="#a8d879"
            )

        else:

            self.turn_menu.configure(state="disabled")

            self.mode_label.config(
                text="Normál játékmód – szabályos sakk-lépések",
                fg=MUTED
            )

        self.draw_board()
        self.update_suggestion()

    def save_free_position(self):

        snapshot = self.board.copy(stack=False)
        self.free_undo_stack.append(snapshot)

    def on_turn_changed(self, value=None):

        if not self.free_mode.get():
            return

        self.board.turn = (
            chess.WHITE
            if self.side_to_move.get() == "Fehér"
            else chess.BLACK
        )

        self.board.clear_stack()
        self.selected_square = None
        self.best_move = None

        self.draw_board()
        self.update_suggestion()

    def free_move_piece(self, source, target):

        piece = self.board.piece_at(source)

        if piece is None:
            return

        self.save_free_position()

        # A célmezőn lévő figurát lecseréljük.
        # Ez lehetővé teszi korábbi ütések rekonstruálását.

        self.board.remove_piece_at(source)
        self.board.set_piece_at(target, piece)

        # A szabad állásszerkesztés nem őrzi meg
        # a korábbi sáncolási és en passant lehetőségeket.

        self.board.castling_rights = chess.BB_EMPTY
        self.board.ep_square = None
        self.board.halfmove_clock = 0
        self.board.clear_stack()

        self.selected_square = None
        self.best_move = None

        self.draw_board()
        self.update_suggestion()

    def free_remove_piece(self, square):

        piece = self.board.piece_at(square)

        if piece is None:
            return

        # A királyokat nem töröljük, mert Stockfish
        # csak mindkét király megléte esetén tud elemezni.

        if piece.piece_type == chess.KING:
            messagebox.showinfo(
                "Király nem törölhető",
                "A Stockfish elemzéséhez mindkét királynak "
                "a táblán kell maradnia."
            )
            return

        self.save_free_position()

        self.board.remove_piece_at(square)
        self.board.castling_rights = chess.BB_EMPTY
        self.board.ep_square = None
        self.board.clear_stack()

        self.selected_square = None
        self.best_move = None

        self.draw_board()
        self.update_suggestion()

    # ========================================================
    # SAKKTÁBLA RAJZOLÁSA
    # ========================================================

    def draw_board(self, event=None):

        if not hasattr(self, "canvas"):
            return

        width = self.canvas.winfo_width()
        height = self.canvas.winfo_height()

        if width < 100 or height < 100:
            return

        size = min(width, height) - 30

        self.board_size = size
        self.square_size = size / 8

        self.board_x = (width - size) / 2
        self.board_y = (height - size) / 2

        self.canvas.delete("all")

        for row in range(8):

            for col in range(8):

                square = self.display_to_square(col, row)

                x1 = self.board_x + col * self.square_size
                y1 = self.board_y + row * self.square_size

                x2 = x1 + self.square_size
                y2 = y1 + self.square_size

                color = LIGHT if (row + col) % 2 == 0 else DARK

                if square == self.selected_square:
                    color = SELECTED

                if self.best_move is not None:

                    if square == self.best_move.from_square:
                        color = BEST_FROM

                    elif square == self.best_move.to_square:
                        color = BEST_TO

                self.canvas.create_rectangle(
                    x1, y1, x2, y2,
                    fill=color,
                    outline=color
                )

                # Koordináták

                if col == 0:

                    rank = chess.square_rank(square)

                    self.canvas.create_text(
                        x1 + 5,
                        y1 + 5,
                        text=str(rank + 1),
                        anchor="nw",
                        font=("Arial", 10, "bold"),
                        fill=DARK if color == LIGHT else LIGHT
                    )

                if row == 7:

                    file_index = chess.square_file(square)

                    self.canvas.create_text(
                        x2 - 5,
                        y2 - 5,
                        text=chr(97 + file_index),
                        anchor="se",
                        font=("Arial", 10, "bold"),
                        fill=DARK if color == LIGHT else LIGHT
                    )

                # Figura

                piece = self.board.piece_at(square)

                if piece is not None:

                    symbol = PIECES[piece.symbol()]

                    piece_color = (
                        WHITE_PIECE
                        if piece.color == chess.WHITE
                        else BLACK_PIECE
                    )

                    center_x = (x1 + x2) / 2
                    center_y = (y1 + y2) / 2

                    font_size = max(
                        20,
                        int(self.square_size * 0.68)
                    )

                    if piece.color == chess.WHITE:

                        self.canvas.create_text(
                            center_x + 1,
                            center_y + 2,
                            text=symbol,
                            font=("Segoe UI Symbol", font_size),
                            fill="#333333"
                        )

                    self.canvas.create_text(
                        center_x,
                        center_y,
                        text=symbol,
                        font=("Segoe UI Symbol", font_size),
                        fill=piece_color
                    )

        # Normál módban lehetséges célmezők

        if (
            self.selected_square is not None
            and not self.free_mode.get()
        ):

            for move in self.board.legal_moves:

                if move.from_square == self.selected_square:

                    col, row = self.square_to_display(move.to_square)

                    cx = self.board_x + (col + 0.5) * self.square_size
                    cy = self.board_y + (row + 0.5) * self.square_size

                    self.canvas.create_oval(
                        cx - 7,
                        cy - 7,
                        cx + 7,
                        cy + 7,
                        fill="#276b35",
                        outline=""
                    )

    # ========================================================
    # KATTINTÁS A TÁBLÁN
    # ========================================================

    def canvas_clicked(self, event):

        if self.square_size <= 0:
            return

        col = int(
            (event.x - self.board_x) / self.square_size
        )

        row = int(
            (event.y - self.board_y) / self.square_size
        )

        if not (0 <= col < 8 and 0 <= row < 8):
            return

        square = self.display_to_square(col, row)

        if self.free_mode.get():
            self.free_mode_clicked(square)
        else:
            self.normal_mode_clicked(square)

    def free_mode_clicked(self, square):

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

        # Bármelyik szín bármelyik figurája áthelyezhető.

        self.free_move_piece(
            self.selected_square,
            square
        )

    def normal_mode_clicked(self, square):

        if self.board.is_game_over():
            return

        piece = self.board.piece_at(square)

        if self.selected_square is None:

            if piece is None:
                return

            if piece.color != self.board.turn:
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

        possible_moves = [
            move for move in self.board.legal_moves
            if move.from_square == self.selected_square
            and move.to_square == square
        ]

        if not possible_moves:

            self.selected_square = None
            self.draw_board()
            return

        if len(possible_moves) > 1:
            self.choose_promotion(possible_moves)
        else:
            self.make_move(possible_moves[0])

    def right_click(self, event):

        if not self.free_mode.get():
            return

        if self.square_size <= 0:
            return

        col = int(
            (event.x - self.board_x) / self.square_size
        )

        row = int(
            (event.y - self.board_y) / self.square_size
        )

        if not (0 <= col < 8 and 0 <= row < 8):
            return

        square = self.display_to_square(col, row)

        self.free_remove_piece(square)

    # ========================================================
    # GYALOGÁTVÁLTOZÁS
    # ========================================================

    def choose_promotion(self, moves):

        window = tk.Toplevel(self.root)
        window.title("Gyalogátváltozás")
        window.geometry("430x160")
        window.resizable(False, False)
        window.transient(self.root)
        window.grab_set()
        window.configure(bg=PANEL)

        tk.Label(
            window,
            text="Válaszd ki az új figurát:",
            font=("Arial", 14, "bold"),
            bg=PANEL,
            fg=TEXT
        ).pack(pady=15)

        frame = tk.Frame(window, bg=PANEL)
        frame.pack()

        names = {
            chess.QUEEN: "VEZÉR",
            chess.ROOK: "BÁSTYA",
            chess.BISHOP: "FUTÓ",
            chess.KNIGHT: "HUSZÁR"
        }

        for move in moves:

            def choose(selected=move):
                window.destroy()
                self.make_move(selected)

            tk.Button(
                frame,
                text=names[move.promotion],
                command=choose,
                font=("Arial", 11, "bold"),
                padx=10,
                pady=8
            ).pack(side="left", padx=4)

        def cancel():

            window.destroy()
            self.selected_square = None
            self.draw_board()

        window.protocol("WM_DELETE_WINDOW", cancel)

    # ========================================================
    # NORMÁL LÉPÉS
    # ========================================================

    def make_move(self, move):

        if move not in self.board.legal_moves:
            return

        move_number = self.board.fullmove_number
        is_white = self.board.turn

        notation = self.board.san(move)

        self.board.push(move)

        if is_white:
            entry = f"{move_number}. {notation}"
        else:
            entry = f"{move_number}... {notation}"

        self.history.insert(tk.END, entry)
        self.history.see(tk.END)

        self.selected_square = None
        self.best_move = None

        self.draw_board()
        self.update_suggestion()

    # ========================================================
    # STOCKFISH ELEMZÉS
    # ========================================================

    def update_suggestion(self):

        self.best_move = None

        if self.engine is None:

            self.suggestion_label.config(
                text="A Stockfish nem érhető el."
            )

            self.draw_board()
            return

        # Free Mode: a beállított oldal következik.

        if self.free_mode.get():

            self.board.turn = (
                chess.WHITE
                if self.side_to_move.get() == "Fehér"
                else chess.BLACK
            )

            self.board.clear_stack()

        else:

            if self.board.is_game_over():

                self.suggestion_label.config(
                    text="A játszma véget ért."
                )

                self.draw_board()
                return

            player_is_white = self.player_color.get() == "Fehér"

            if self.board.turn != player_is_white:

                self.suggestion_label.config(
                    text=(
                        "AZ ELLENFÉL KÖVETKEZIK\n\n"
                        "Rögzítsd az ellenfél lépését "
                        "a sakktáblán."
                    )
                )

                self.draw_board()
                return

        # Stockfish csak érvényes sakkállást tud elemezni.

        if not self.board.is_valid():

            self.suggestion_label.config(
                text=(
                    "AZ ÁLLÁS NEM ELEMZHETŐ.\n\n"
                    "Ellenőrizd, hogy mindkét király a táblán van-e, "
                    "és a figurák elhelyezése szabályos állást alkot-e."
                )
            )

            self.draw_board()
            return

        self.suggestion_label.config(
            text="Stockfish elemzi a pozíciót..."
        )

        self.root.update_idletasks()

        try:

            analysis = self.engine.analyse(
                self.board,
                chess.engine.Limit(time=ENGINE_TIME)
            )

            variation = analysis.get("pv", [])

            if not variation:

                self.suggestion_label.config(
                    text="Nem érkezett lépésajánlás."
                )

                self.draw_board()
                return

            self.best_move = variation[0]

            move = self.best_move
            piece = self.board.piece_at(move.from_square)

            piece_name = chess.piece_name(
                piece.piece_type
            ).capitalize()

            start = chess.square_name(move.from_square).upper()
            target = chess.square_name(move.to_square).upper()

            notation = self.board.san(move)

            score = analysis["score"].pov(self.board.turn)

            if score.is_mate():
                evaluation = f"Matt: {score.mate()}"
            else:
                evaluation = f"{score.score() / 100:+.2f}"

            promotion = ""

            if move.promotion:

                promotion = (
                    "\nÁtváltozás: "
                    + chess.piece_name(move.promotion).capitalize()
                )

            mode_text = (
                "FREE MODE – rekonstruált állás\n\n"
                if self.free_mode.get()
                else ""
            )

            self.suggestion_label.config(
                text=(
                    f"{mode_text}"
                    f"FIGURA: {piece_name}\n\n"
                    f"INDULÁS: {start}\n"
                    f"CÉL: {target}\n\n"
                    f"Sakkjelölés: {notation}"
                    f"{promotion}\n\n"
                    f"Állásértékelés: {evaluation}\n\n"
                    "Zöld mező = ajánlott lépés."
                )
            )

        except Exception as error:

            self.best_move = None

            self.suggestion_label.config(
                text=f"Elemzési hiba:\n{error}"
            )

        self.draw_board()

    # ========================================================
    # VISSZAVONÁS
    # ========================================================

    def undo_move(self):

        if self.free_mode.get():

            if not self.free_undo_stack:
                return

            self.board = self.free_undo_stack.pop()

            self.side_to_move.set(
                "Fehér" if self.board.turn == chess.WHITE else "Fekete"
            )

            self.selected_square = None
            self.best_move = None

            self.draw_board()
            self.update_suggestion()
            return

        if not self.board.move_stack:
            return

        self.board.pop()

        self.selected_square = None
        self.best_move = None

        self.refresh_history()
        self.draw_board()
        self.update_suggestion()

    # ========================================================
    # LÉPÉSELŐZMÉNY
    # ========================================================

    def refresh_history(self):

        self.history.delete(0, tk.END)

        temp = chess.Board()

        for move in self.board.move_stack:

            number = temp.fullmove_number
            is_white = temp.turn
            notation = temp.san(move)

            temp.push(move)

            if is_white:
                entry = f"{number}. {notation}"
            else:
                entry = f"{number}... {notation}"

            self.history.insert(tk.END, entry)

        self.history.see(tk.END)

    # ========================================================
    # ÚJ JÁTSZMA
    # ========================================================

    def new_game(self):

        self.board = chess.Board()

        self.selected_square = None
        self.best_move = None

        self.free_undo_stack.clear()
        self.history.delete(0, tk.END)

        self.side_to_move.set("Fehér")

        self.draw_board()
        self.update_suggestion()

    # ========================================================
    # BEZÁRÁS
    # ========================================================

    def close(self):

        if self.engine is not None:

            try:
                self.engine.quit()
            except Exception:
                pass

        self.root.destroy()


# ============================================================
# INDÍTÁS
# ============================================================

if __name__ == "__main__":

    root = tk.Tk()
    app = ChessAssistant(root)
    root.mainloop()
