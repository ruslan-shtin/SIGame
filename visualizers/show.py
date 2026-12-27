"""Show-режим: экран ведущего (GUIVisualizer) + экран участников.

Экран участников — второе окно (tk.Toplevel), без кнопок. Он показывает
только то, что должны видеть игроки:
  * BOARD       — таблица «темы-стоимости» без пометок
  * QUESTION    — текст вопроса (+картинка) без ответа;
                  если модификатор — просто «Модификатор»
  * CAT_SELECT  — «Кот в мешке»
  * JUDGING     — вопрос + «Отвечает: ИМЯ»
  * ANSWER_SHOW — вопрос + правильный ответ (+ кто ошибся / правильно ответил);
                  если модификатор — «Модификатор» + суть
  * END         — итоговая таблица
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import tkinter as tk

from state import GameState, Phase
from visualizers.base import Visualizer
from visualizers.gui import GUIVisualizer

try:
    from PIL import Image, ImageTk
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


class ParticipantsWindow:
    """Экран для участников: без кнопок, только показ состояния."""

    BG = "#1a1a2e"
    BG_ACCENT = "#2c3e50"
    FG = "white"
    FG_MUTED = "#95a5a6"
    FG_ERROR = "#e74c3c"
    FG_SUCCESS = "#27ae60"
    FG_WARNING = "#f39c12"
    BLUE = "#3498db"

    def __init__(self, root: tk.Tk) -> None:
        self.win = tk.Toplevel(root)
        self.win.title("Своя игра — экран участников")
        self.win.geometry("1100x800")
        self.win.configure(bg=self.BG)

        # --- Шапка с игроками и счетами (всегда сверху) ---
        self.header = tk.Frame(self.win, bg=self.BG)
        self.header.pack(fill="x", padx=30, pady=(15, 0))

        # --- Основная зона (меняется по фазам) ---
        self.content = tk.Frame(self.win, bg=self.BG)
        self.content.pack(fill="both", expand=True, padx=30, pady=30)

        self._photo_refs: list = []

    def render(self, state: GameState) -> None:
        if not self.win.winfo_exists():
            return

        for w in self.content.winfo_children():
            w.destroy()
        self._photo_refs.clear()

        self._render_header(state)

        phase = state.phase
        if phase == Phase.SETUP:
            self._render_setup(state)
        elif phase == Phase.BOARD:
            self._render_board(state)
        elif phase == Phase.QUESTION:
            self._render_question(state)
        elif phase == Phase.CAT_SELECT:
            self._render_cat_select(state)
        elif phase == Phase.MODIFIER_TARGET:
            self._render_modifier_target(state)
        elif phase == Phase.JUDGING:
            self._render_judging(state)
        elif phase == Phase.ANSWER_SHOW:
            self._render_answer_show(state)
        elif phase == Phase.END:
            self._render_end(state)

    # ---------------- helpers ----------------

    def _big_center(self, text: str, color: Optional[str] = None) -> None:
        tk.Label(self.content, text=text,
                 font=("Arial", 48, "bold"),
                 fg=color or self.FG, bg=self.BG).pack(expand=True)

    def _render_image(self, parent, cell) -> None:
        if not cell.image:
            return
        path = Path(cell.image)
        if not path.exists():
            return
        if not _HAS_PIL:
            tk.Label(parent, text=f"[{path.name}]",
                     fg=self.FG_MUTED, bg=self.BG).pack(pady=5)
            return
        try:
            img = Image.open(path)
            img.thumbnail((700, 500))
            photo = ImageTk.PhotoImage(img)
            tk.Label(parent, image=photo, bg=self.BG).pack(pady=10)
            self._photo_refs.append(photo)
        except Exception as e:
            tk.Label(parent, text=f"[Не удалось открыть {path.name}: {e}]",
                     fg=self.FG_ERROR, bg=self.BG).pack(pady=5)

    def _footer(self, text: str, color: str = FG_ERROR, size: int = 16) -> None:
        tk.Label(self.content, text=text,
                 font=("Arial", size, "bold"),
                 fg=color, bg=self.BG).pack(side="bottom", pady=15)

    # ---------------- рендер по фазам ----------------

    def _render_setup(self, state: GameState) -> None:
        self._big_center("Своя игра")

    def _render_header(self, state: GameState) -> None:
        """Перестроить шапку со счетами игроков.

        Показывается на всех фазах, где есть игроки. Строка с именем
        и счётом — в порядке добавления игроков (`state.players` сохраняет
        порядок вставки). Отрицательные очки подсвечиваются красным.
        """
        for w in self.header.winfo_children():
            w.destroy()

        if not state.players:
            return

        for p in state.players.values():
            color = self.FG_ERROR if p.score < 0 else self.FG
            tk.Label(
                self.header,
                text=f"{p.name}: {p.score}",
                font=("Arial", 16, "bold"),
                fg=color, bg=self.BG_ACCENT,
                padx=15, pady=8,
            ).pack(side="left", padx=5)

    def _render_board(self, state: GameState) -> None:
        tk.Label(self.content, text="Своя игра",
                 font=("Arial", 32, "bold"),
                 fg=self.FG, bg=self.BG).pack(pady=(0, 30))

        board = tk.Frame(self.content, bg=self.BG)
        board.pack(expand=True)

        for row, theme in enumerate(state.themes):
            tk.Label(board, text=theme.name,
                     font=("Arial", 18, "bold"),
                     fg=self.FG, bg=self.BG_ACCENT,
                     padx=15, pady=14, width=16, anchor="w").grid(
                         row=row, column=0, padx=4, pady=4, sticky="we")
            for col, cell in enumerate(theme.cells, start=1):
                if cell.used:
                    tk.Label(board, text="—",
                             font=("Arial", 22, "bold"),
                             fg=self.FG_MUTED, bg=self.BG,
                             width=8, height=2).grid(
                                 row=row, column=col, padx=4, pady=4)
                else:
                    tk.Label(board, text=str(cell.value),
                             font=("Arial", 22, "bold"),
                             fg=self.FG, bg=self.BLUE,
                             width=8, height=2).grid(
                                 row=row, column=col, padx=4, pady=4)

    def _render_question(self, state: GameState) -> None:
        cell = state.current_cell
        if cell is None:
            return

        if cell.modifier is not None:
            self._big_center("Модификатор")
            return

        tk.Label(self.content, text=cell.question,
                 font=("Arial", 26), fg=self.FG, bg=self.BG,
                 wraplength=900, justify="center").pack(pady=20)
        self._render_image(self.content, cell)

        if state.wrong_responders:
            wrong = ", ".join(sorted(state.wrong_responders))
            self._footer(f"Игроки, ответившие неправильно: {wrong}",
                         color=self.FG_ERROR, size=16)

    def _render_cat_select(self, state: GameState) -> None:
        self._big_center("Кот в мешке", color=self.FG_WARNING)

    def _render_modifier_target(self, state: GameState) -> None:
        self._big_center("Модификатор")

    def _render_judging(self, state: GameState) -> None:
        cell = state.current_cell
        if cell is None:
            return

        tk.Label(self.content, text=cell.question,
                 font=("Arial", 26), fg=self.FG, bg=self.BG,
                 wraplength=900, justify="center").pack(pady=20)
        self._render_image(self.content, cell)

        if state.wrong_responders:
            wrong = ", ".join(sorted(state.wrong_responders))
            tk.Label(self.content,
                     text=f"Игроки, ответившие неправильно: {wrong}",
                     font=("Arial", 14), fg=self.FG_ERROR,
                     bg=self.BG).pack(side="bottom", pady=(5, 0))

        if state.current_responder:
            self._footer(f"Отвечает: {state.current_responder}",
                         color=self.BLUE, size=18)

    def _render_answer_show(self, state: GameState) -> None:
        cell = state.current_cell
        if cell is None:
            return

        if cell.modifier is not None:
            tk.Label(self.content, text="Модификатор",
                     font=("Arial", 32, "bold"),
                     fg=self.FG_WARNING, bg=self.BG).pack(pady=(0, 30))
            tk.Label(self.content, text=cell.question,
                     font=("Arial", 24), fg=self.FG, bg=self.BG,
                     wraplength=900, justify="center").pack(expand=True)
            return

        tk.Label(self.content, text=cell.question,
                 font=("Arial", 22), fg=self.FG, bg=self.BG,
                 wraplength=900, justify="center").pack(pady=15)
        self._render_image(self.content, cell)

        tk.Label(self.content, text="Ответ:",
                 font=("Arial", 18), fg=self.FG_WARNING,
                 bg=self.BG).pack(pady=(10, 5))
        tk.Label(self.content, text=cell.answer,
                 font=("Arial", 26, "bold"), fg=self.FG_SUCCESS,
                 bg=self.BG, wraplength=900, justify="center").pack(pady=10)

        if state.wrong_responders:
            wrong = ", ".join(sorted(state.wrong_responders))
            tk.Label(self.content,
                     text=f"Игроки, ответившие неправильно: {wrong}",
                     font=("Arial", 14), fg=self.FG_ERROR,
                     bg=self.BG).pack(side="bottom", pady=(5, 0))

        if state.current_responder:
            self._footer(f"Правильно ответил: {state.current_responder}",
                         color=self.FG_SUCCESS, size=16)

    def _render_end(self, state: GameState) -> None:
        tk.Label(self.content, text="Игра окончена",
                 font=("Arial", 36, "bold"),
                 fg=self.FG, bg=self.BG).pack(pady=(0, 30))

        sorted_players = sorted(state.players.values(), key=lambda p: -p.score)
        for i, p in enumerate(sorted_players, 1):
            color = self.FG_WARNING if i == 1 else self.FG
            font = ("Arial", 22, "bold" if i == 1 else "normal")
            tk.Label(self.content, text=f"{i}. {p.name} — {p.score}",
                     font=font, fg=color, bg=self.BG).pack(pady=5)

        if sorted_players:
            winner = sorted_players[0]
            tk.Label(self.content, text=f"Победитель: {winner.name}",
                     font=("Arial", 24, "bold"),
                     fg=self.FG_WARNING, bg=self.BG).pack(pady=20)


class ShowVisualizer(Visualizer):
    """Show-режим: хост-окно (GUIVisualizer) + экран участников.

    Оба окна обновляются на каждый `render`. У хоста — все обычные
    кнопки GUIVisualizer. У участников — ничего кликабельного.
    """

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.host = GUIVisualizer(root)
        self.participants = ParticipantsWindow(root)
        self.controller = None

    def attach_controller(self, controller) -> None:
        self.controller = controller
        self.host.attach_controller(controller)

    def render(self, state: GameState) -> None:
        self.host.render(state)
        self.participants.render(state)

    def run(self) -> None:
        if self.controller is None:
            raise RuntimeError(
                "ShowVisualizer.run(): attach_controller() не вызван. "
                "Создайте Controller(core, visualizer) перед запуском."
            )
        self.render(self.controller.core.state)
        self.root.mainloop()