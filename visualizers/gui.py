"""Графический визуализатор (tkinter).

Единственное окно, содержимое которого **полностью перестраивается**
на каждый `render(state)`. Это самая простая и надёжная модель для
небольшой игры: не нужно вручную синхронизировать отдельные виджеты
с полями `GameState` — рисуем с нуля то, что пришло.

Три зоны окна:
    ┌─ header (счёт игроков + текущая фаза) ───────┐
    ├─ content (зависит от фазы) ──────────────────┤
    └─ status (текст ошибки) ──────────────────────┘
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path

try:
    from PIL import Image, ImageTk
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False

from commands import (
    AddPlayer, AdjustScore, ContinueAfterAnswer, FinishGame,
    Judge, LoadGame, SaveGame,
    SelectBank, SelectCell, SelectModifierTarget, SelectResponder,
    SkipQuestion, StartGame,
)
from state import GameState, Phase
from visualizers.base import Visualizer

if TYPE_CHECKING:
    from controller import Controller

class GUIVisualizer(Visualizer):
    """Окно tkinter для игры."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.controller: Optional[Controller] = None

        # Ссылки на StringVar-ы текущих полей ввода.
        # Живут на self, чтобы после перерисовки можно было
        # восстановить введённое пользователем значение,
        # если предыдущая команда завершилась ошибкой.
        self._name_var: Optional[tk.StringVar] = None
        self._responder_var: Optional[tk.StringVar] = None
        self._adjust_player_var: Optional[tk.StringVar] = None
        self._adjust_delta_var: Optional[tk.StringVar] = None
        self._photo_refs: list = []

        self.root.title("Своя игра")
        self.root.geometry("1000x720")
        self.root.minsize(800, 600)

        # --- верхняя полоса: счёт + фаза ---
        self.header = tk.Frame(self.root, bg="#2c3e50")
        self.header.pack(fill="x")

        # --- центральная зона: содержимое фазы ---
        self.content = tk.Frame(self.root)
        self.content.pack(fill="both", expand=True, padx=10, pady=10)

        # --- нижняя строка: ошибки ---
        self.status_var = tk.StringVar(value="")
        tk.Label(
            self.root, textvariable=self.status_var,
            anchor="w", bg="#ecf0f1", fg="#c0392b",
            padx=10, pady=4,
        ).pack(fill="x", side="bottom")

    def _execute(self, cmd) -> None:
        """Проверяет, что контроллер привязан, и отправляет команду."""
        if self.controller is None:
            raise RuntimeError(
                "GUIVisualizer: attach_controller() не вызван. "
                "Создайте Controller(core, visualizer) перед запуском."
            )
        self.controller.execute(cmd)

    # ==============================================================
    #  Visualizer
    # ==============================================================

    def attach_controller(self, controller: Controller) -> None:
        self.controller = controller

    def render(self, state: GameState) -> None:
        self._render_header(state)
        self._render_content(state)
        if state.error:
            self.status_var.set(f"⚠  {state.error}")
        elif state.info:
            self.status_var.set(f"ℹ  {state.info}")
        else:
            self.status_var.set("")

    # ==============================================================
    #  Header
    # ==============================================================

    def _render_header(self, state: GameState) -> None:
        for w in self.header.winfo_children():
            w.destroy()

        if state.players:
            for p in state.players.values():
                tk.Label(
                    self.header,
                    text=f"{p.name}: {p.score}",
                    font=("Arial", 14, "bold"),
                    fg="white", bg="#2c3e50",
                    padx=15, pady=8,
                ).pack(side="left")
        else:
            tk.Label(
                self.header, text="Игроков пока нет",
                fg="white", bg="#2c3e50", padx=15, pady=8,
            ).pack(side="left")

        tk.Label(
            self.header, text=f"Фаза: {state.phase.name}",
            fg="#bdc3c7", bg="#2c3e50", padx=15, pady=8,
        ).pack(side="right")

    # ==============================================================
    #  Content (диспетчер по фазе)
    # ==============================================================

    def _render_content(self, state: GameState) -> None:
        # Клавиши 1-5 снимаются при каждой смене фазы.
        # Их заново привяжет _build_question_ui, если игроков < 6.
        self._unbind_number_keys()
        self._photo_refs.clear()      # старые картинки уничтожены — ссылки можно отпустить

        for w in self.content.winfo_children():
            w.destroy()

        if state.phase == Phase.SETUP:
            self._build_setup_ui(state)
        elif state.phase == Phase.BOARD:
            self._build_board_ui(state)
        elif state.phase == Phase.QUESTION:
            self._build_question_ui(state)
        elif state.phase == Phase.CAT_SELECT:
            self._build_cat_select_ui(state)
        elif state.phase == Phase.MODIFIER_TARGET:
            self._build_modifier_target_ui(state)
        elif state.phase == Phase.JUDGING:
            self._build_judging_ui(state)
        elif state.phase == Phase.ANSWER_SHOW:
            self._build_answer_show_ui(state)
        elif state.phase == Phase.END:
            self._build_end_ui(state)

    def _render_image(self, parent, cell) -> None:
        """Показать картинку из cell.image (если задана) в родителе `parent`."""
        if not cell.image:
            return
        path = Path(cell.image)
        if not path.exists():
            tk.Label(parent,
                    text=f"[Картинка не найдена: {path}]",
                    fg="#c0392b").pack(pady=5)
            return
        if not _HAS_PIL:
            tk.Label(parent,
                    text=f"[Картинка: {path.name}]  "
                        f"(установите Pillow для показа)",
                    fg="#7f8c8d").pack(pady=5)
            return
        try:
            img = Image.open(path)
            img.thumbnail((500, 400))
            photo = ImageTk.PhotoImage(img)
            lbl = tk.Label(parent, image=photo, bg="white",
                        relief="solid", borderwidth=1)
            lbl.pack(pady=5)
            self._photo_refs.append(photo)   # держим ссылку, чтобы Tk не удалил
        except Exception as e:
            tk.Label(parent,
                    text=f"[Не удалось открыть {path.name}: {e}]",
                    fg="#c0392b").pack(pady=5)

    # ==============================================================
    #  SETUP — набор игроков
    # ==============================================================

    def _build_setup_ui(self, state: GameState) -> None:
        tk.Label(self.content, text="Добавление игроков",
                font=("Arial", 18, "bold")).pack(pady=10)

        # --- База вопросов ---
        bank_frame = tk.LabelFrame(self.content, text="База вопросов",
                                padx=10, pady=6)
        bank_frame.pack(fill="x", pady=(0, 15), padx=20)

        bank_text = state.bank_path or "(по умолчанию)"
        tk.Label(bank_frame, text=bank_text,
                font=("Arial", 11),
                fg="#27ae60" if state.bank_path else "#7f8c8d",
                wraplength=600, justify="left").pack(
                    side="left", expand=True, anchor="w")

        tk.Button(bank_frame, text="Выбрать...", font=("Arial", 11),
                command=self._choose_bank).pack(side="right")

        tk.Button(bank_frame, text="Загрузить игру…",
            font=("Arial", 11),
            command=self._choose_load_game).pack(side="right", padx=4)

        # --- Ввод имени игрока ---
        frame = tk.Frame(self.content)
        frame.pack(pady=10)

        initial = ""
        if state.error and self._name_var is not None:
            initial = self._name_var.get()

        self._name_var = tk.StringVar(value=initial)
        entry = tk.Entry(frame, textvariable=self._name_var,
                        width=30, font=("Arial", 14))
        entry.pack(side="left", padx=5)
        entry.focus_set()
        entry.bind("<Return>", lambda e: self._add_player())

        tk.Button(frame, text="Добавить", font=("Arial", 12),
                command=self._add_player).pack(side="left", padx=5)

        if state.players:
            tk.Label(self.content, text="Уже добавлены:",
                    font=("Arial", 12)).pack(pady=(20, 5))
            tk.Label(self.content,
                    text=", ".join(state.players.keys()),
                    font=("Arial", 14, "bold")).pack()

        start_btn = tk.Button(self.content, text="▶ Начать игру",
                            font=("Arial", 14, "bold"),
                            bg="#27ae60", fg="white",
                            padx=20, pady=10,
                            command=lambda: self._execute(StartGame()))
        start_btn.pack(pady=30)
        if not state.players:
            start_btn.config(state="disabled")

    def _add_player(self) -> None:
        if self._name_var is None:
            return
        name = self._name_var.get().strip()
        if name:
            self._execute(AddPlayer(name))

    def _choose_bank(self) -> None:
        """Открыть диалог выбора файла и отправить SelectBank в ядро."""
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            title="Выберите файл базы вопросов",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
        )
        if path:
            self._execute(SelectBank(path))
    # ==============================================================
    #  BOARD — сетка тем
    # ==============================================================

    def _build_board_ui(self, state: GameState) -> None:
        board = tk.Frame(self.content)
        board.pack(expand=True)

        for row, theme in enumerate(state.themes):
            # первая колонка — название темы
            tk.Label(
                board, text=theme.name,
                font=("Arial", 14, "bold"),
                bg="#3498db", fg="white",
                padx=15, pady=10,
                width=15, anchor="w",
            ).grid(row=row, column=0, padx=3, pady=3, sticky="we")

            # дальше — ячейки этой темы: 100, 200, 300, ...
            for col, cell in enumerate(theme.cells, start=1):
                used = cell.used
                text = str(cell.value) if not used else "—"
                if not used:
                    if cell.modifier is not None:
                        text = f"{cell.value}M"
                    elif cell.cat_in_bag:
                        text = f"{cell.value} ★"
                tk.Button(
                    board,
                    text=text,
                    font=("Arial", 16, "bold"),
                    width=10, height=3,
                    state="disabled" if used else "normal",
                    bg="#f39c12" if not used else "#bdc3c7",
                    fg="white" if not used else "#7f8c8d",
                    activebackground="#e67e22",
                    command=(lambda t=theme.name, v=cell.value:
                            self._execute(SelectCell(t, v))),
                ).grid(row=row, column=col, padx=3, pady=3)
        
        # --- Панель ручного начисления очков ---
        if state.players:
            self._build_adjust_frame(state)

        # --- Кнопки сохранения и завершения ---
        btn_row = tk.Frame(self.content)
        btn_row.pack(pady=(10, 0))

        tk.Button(
            btn_row, text="Сохранить игру",
            font=("Arial", 11, "bold"),
            bg="#27ae60", fg="white", activebackground="#1e8449",
            padx=15, pady=6,
            command=self._choose_save_game,
        ).pack(side="left", padx=5)

        tk.Button(
            btn_row, text="Завершить игру",
            font=("Arial", 11, "bold"),
            bg="#c0392b", fg="white", activebackground="#922b21",
            padx=15, pady=6,
            command=self._confirm_finish,
        ).pack(side="left", padx=5)

    def _confirm_finish(self) -> None:
        """Спросить подтверждение и завершить игру досрочно."""
        if messagebox.askyesno(
            "Завершить игру?",
            "Завершить игру досрочно?\n"
            "Будут показаны итоговые результаты.",
            parent=self.root,
        ):
            self._execute(FinishGame())

    def _choose_load_game(self) -> None:
        """Открыть диалог выбора файла и загрузить игру."""
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Загрузить игру",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
        )
        if path:
            self._execute(LoadGame(path))


    def _choose_save_game(self) -> None:
        """Открыть диалог сохранения и сохранить игру."""
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Сохранить игру",
            defaultextension=".json",
            initialfile="save.json",
            filetypes=[("JSON", "*.json"), ("Все файлы", "*.*")],
        )
        if path:
            self._execute(SaveGame(path))

    def _build_adjust_frame(self, state: GameState) -> None:
        """Панель «Начислить очки вручную» в фазе BOARD."""
        adjust = tk.LabelFrame(
            self.content, text="Начислить очки вручную",
            padx=10, pady=8,
        )
        adjust.pack(fill="x", pady=(15, 0), padx=10)

        # --- переменные формы (переживают перерисовку) ---
        if self._adjust_player_var is None:
            self._adjust_player_var = tk.StringVar()
        if self._adjust_delta_var is None:
            self._adjust_delta_var = tk.StringVar(value="100")

        # если выбранный ранее игрок исчез (или не выбран) — ставим первого
        players_list = list(state.players.keys())
        if self._adjust_player_var.get() not in players_list:
            self._adjust_player_var.set(players_list[0])

        tk.Label(adjust, text="Добавить игроку",
                font=("Arial", 11)).pack(side="left", padx=(0, 4))

        ttk.Combobox(
            adjust, textvariable=self._adjust_player_var,
            values=players_list, state="readonly", width=18,
            font=("Arial", 11),
        ).pack(side="left", padx=4)

        ttk.Entry(
            adjust, textvariable=self._adjust_delta_var, width=8,
            font=("Arial", 11),
        ).pack(side="left", padx=4)

        tk.Label(adjust, text="очков",
                font=("Arial", 11)).pack(side="left", padx=(0, 6))

        tk.Button(
            adjust, text="Применить",
            font=("Arial", 11, "bold"),
            command=self._apply_adjust,
        ).pack(side="left", padx=4)

        tk.Label(
            adjust,
            text="(положительное — начислить, отрицательное — списать)",
            font=("Arial", 9), fg="#7f8c8d",
        ).pack(side="left", padx=10)


    def _apply_adjust(self) -> None:
        """Обработчик кнопки «Применить» в панели ручного начисления."""
        if self._adjust_player_var is None or self._adjust_delta_var is None:
            return
        name = self._adjust_player_var.get()
        if not name:
            return
        try:
            delta = int(self._adjust_delta_var.get())
        except ValueError:
            messagebox.showerror(
                "Ошибка", "Число очков должно быть целым (например 100 или -50)"
            )
            return
        if delta == 0:
            messagebox.showerror("Ошибка", "Изменение очков не может быть нулевым")
            return
        self._execute(AdjustScore(name, delta))

    # ==============================================================
    #  QUESTION — показ вопроса, выбор отвечающего
    # ==============================================================

    def _build_question_ui(self, state: GameState) -> None:
        cell = state.current_cell
        if cell is None:
            return

        # --- Модификатор ---
        if cell.modifier is not None:
            self._build_modifier_responder_ui(state, cell)
            return

        # --- Обычный вопрос ---
        tk.Label(self.content, text=f"{cell.theme} — {cell.value}",
                font=("Arial", 16, "bold")).pack(pady=(0, 10))

        q_frame = tk.LabelFrame(self.content, text="Вопрос", padx=10, pady=10)
        q_frame.pack(fill="x", pady=5)
        tk.Label(q_frame, text=cell.question, font=("Arial", 18),
                wraplength=800, justify="center").pack()
        self._render_image(q_frame, cell)

        if state.wrong_responders:
            wrong = ", ".join(sorted(state.wrong_responders))
            tk.Label(self.content,
                    text=f"Уже отвечали неправильно: {wrong}",
                    fg="#c0392b", font=("Arial", 11)).pack(pady=(10, 0))

        available = [n for n in state.players
                    if n not in state.wrong_responders]
        if not available:
            return

        tk.Label(self.content, text="Кто отвечает?",
                font=("Arial", 12)).pack(pady=(20, 5))

        if len(state.players) < 6:
            # --- иконки-кнопки; номер = позиция в state.players, не меняется ---
            players_frame = tk.Frame(self.content)
            players_frame.pack(pady=10)

            numbered: list[tuple[int, str]] = []
            for i, name in enumerate(state.players, start=1):
                is_wrong = name in state.wrong_responders
                tk.Button(
                    players_frame,
                    text=f"[{i}] ● {name}",
                    font=("Arial", 12, "bold"),
                    width=16, height=2,
                    bg="#bdc3c7" if is_wrong else "#3498db",
                    fg="#7f8c8d" if is_wrong else "white",
                    activebackground="#2980b9",
                    state="disabled" if is_wrong else "normal",
                    command=lambda n=name: self._execute(SelectResponder(n)),
                ).pack(side="left", padx=4)
                if not is_wrong:
                    numbered.append((i, name))

            tk.Label(self.content,
                    text="Клавиши 1–5: номер игрока в списке",
                    fg="#7f8c8d", font=("Arial", 10)).pack()

            self._bind_number_keys(numbered)

        else:
            # --- выпадающий список для 6+ игроков ---
            initial = ""
            if state.error and self._responder_var is not None:
                initial = self._responder_var.get()
            if initial not in available:
                initial = available[0]
            self._responder_var = tk.StringVar(value=initial)

            ttk.Combobox(self.content, textvariable=self._responder_var,
                        values=available, state="readonly",
                        font=("Arial", 12), width=30).pack(pady=5)

            tk.Button(self.content, text="Ответить",
                    font=("Arial", 12, "bold"),
                    command=self._submit_responder).pack(pady=5)

        tk.Button(self.content, text="Пропустить", font=("Arial", 12),
                command=lambda: self._execute(SkipQuestion())
                ).pack(pady=10)

    def _build_modifier_responder_ui(self, state: GameState, cell) -> None:
        tk.Label(self.content, text=f"{cell.theme} — {cell.value}   МОДИФИКАТОР",
                font=("Arial", 16, "bold"), fg="#8e44ad").pack(pady=(0, 10))

        q_frame = tk.LabelFrame(self.content, text="Модификатор", padx=10, pady=10)
        q_frame.pack(fill="x", pady=5)
        tk.Label(q_frame, text=cell.question, font=("Arial", 18),
                wraplength=800, justify="center").pack()

        tk.Label(self.content, text="Кто получит модификатор?",
                font=("Arial", 12)).pack(pady=(20, 5))

        available = list(state.players)   # все игроки, ошибок ещё нет

        if len(state.players) < 6:
            players_frame = tk.Frame(self.content)
            players_frame.pack(pady=10)
            numbered = []
            for i, name in enumerate(available, start=1):
                tk.Button(
                    players_frame, text=f"[{i}] ● {name}",
                    font=("Arial", 12, "bold"), width=16, height=2,
                    bg="#8e44ad", fg="white", activebackground="#6c3483",
                    command=lambda n=name: self._execute(SelectResponder(n)),
                ).pack(side="left", padx=4)
                numbered.append((i, name))
            self._bind_number_keys(numbered)
        else:
            if self._responder_var is None:
                self._responder_var = tk.StringVar()
            var = self._responder_var                          # ← добавить
            if var.get() not in available:
                var.set(available[0])
            ttk.Combobox(self.content, textvariable=var,
                        values=available, state="readonly",
                        font=("Arial", 12), width=30).pack(pady=5)
            tk.Button(self.content, text="Получит модификатор",
                    font=("Arial", 12, "bold"),
                    command=lambda v=var: self._execute(       # ← захват v
                        SelectResponder(v.get()))
                    ).pack(pady=5)
        # Кнопки «Пропустить» здесь нет — пропустить модификатор нельзя.

    def _build_modifier_target_ui(self, state: GameState) -> None:
        cell = state.current_cell
        if cell is None or cell.modifier is None:
            return

        tk.Label(self.content, text=f"{cell.theme} — {cell.value}   МОДИФИКАТОР",
                font=("Arial", 16, "bold"), fg="#8e44ad").pack(pady=(0, 10))

        q_frame = tk.LabelFrame(self.content, text="Модификатор", padx=10, pady=10)
        q_frame.pack(fill="x", pady=5)
        tk.Label(q_frame, text=cell.question, font=("Arial", 16),
                wraplength=800, justify="center").pack()

        tk.Label(self.content,
                text=f"Получатель: {state.current_responder}",
                font=("Arial", 14, "bold"), fg="#3498db").pack(pady=10)

        tk.Label(self.content,
                text="Выберите второго игрока (цель модификатора):",
                font=("Arial", 12)).pack(pady=(10, 5))

        candidates = [n for n in state.players if n != state.current_responder]

        if len(state.players) < 6:
            players_frame = tk.Frame(self.content)
            players_frame.pack(pady=10)
            for name in candidates:
                tk.Button(
                    players_frame, text=f"● {name}",
                    font=("Arial", 12, "bold"), width=14, height=2,
                    bg="#e67e22", fg="white", activebackground="#d35400",
                    command=lambda n=name: self._execute(SelectModifierTarget(n)),
                ).pack(side="left", padx=4)
        else:
            if self._responder_var is None:
                self._responder_var = tk.StringVar()
            var = self._responder_var                          # ← локальная, тип StringVar
            if var.get() not in candidates:
                var.set(candidates[0])
            ttk.Combobox(self.content, textvariable=var,
                        values=candidates, state="readonly",
                        font=("Arial", 12), width=30).pack(pady=5)
            tk.Button(self.content, text="Выбрать цель",
                    font=("Arial", 12, "bold"),
                    command=lambda v=var: self._execute(       # ← захват локальной
                        SelectModifierTarget(v.get()))
                    ).pack(pady=5)

    def _build_answer_show_ui(self, state: GameState) -> None:
        cell = state.current_cell
        if cell is None:
            return

        is_modifier = cell.modifier is not None

        title = f"{cell.theme} — {cell.value}"
        if is_modifier:
            title += "   МОДИФИКАТОР"
        tk.Label(self.content, text=title,
                font=("Arial", 16, "bold")).pack(pady=(0, 10))

        q_label = "Модификатор" if is_modifier else "Вопрос"
        q_frame = tk.LabelFrame(self.content, text=q_label, padx=10, pady=10)
        q_frame.pack(fill="x", pady=5)
        tk.Label(q_frame, text=cell.question, font=("Arial", 16),
                wraplength=800, justify="center").pack()
        self._render_image(q_frame, cell)

        if not is_modifier and cell.answer:
            a_frame = tk.LabelFrame(self.content, text="Правильный ответ",
                                    padx=10, pady=10)
            a_frame.pack(fill="x", pady=5)
            tk.Label(a_frame, text=cell.answer, font=("Arial", 16, "bold"),
                    fg="#27ae60", wraplength=800, justify="center").pack()

        if state.wrong_responders:
            wrong = ", ".join(sorted(state.wrong_responders))
            tk.Label(self.content, text=f"Ошиблись: {wrong}",
                    fg="#c0392b", font=("Arial", 12)).pack(pady=5)

        if state.current_responder:
            tk.Label(self.content,
                    text=f"Правильно ответил: {state.current_responder}",
                    fg="#27ae60", font=("Arial", 12, "bold")).pack(pady=5)
        elif not is_modifier and not state.wrong_responders:
            tk.Label(self.content, text="Никто не попытался ответить",
                    fg="#7f8c8d", font=("Arial", 12)).pack(pady=10)

        tk.Button(self.content, text="Продолжить",
                font=("Arial", 14, "bold"), bg="#3498db", fg="white",
                padx=20, pady=10,
                command=lambda: self._execute(ContinueAfterAnswer())
                ).pack(pady=10)

    def _build_cat_select_ui(self, state: GameState) -> None:
        """Панель «кот в мешке»: назначаем «жертву» до объявления вопроса."""
        cell = state.current_cell
        if cell is None:
            return

        tk.Label(self.content, text="КОТ В МЕШКЕ",
                font=("Arial", 22, "bold"),
                fg="#e67e22").pack(pady=(0, 10))

        tk.Label(self.content, text=f"{cell.theme} — {cell.value}",
                font=("Arial", 16, "bold")).pack(pady=5)

        tk.Label(self.content,
                text="Выберите игрока, которому придётся отвечать.\n"
                    "Отказаться нельзя!",
                font=("Arial", 12), fg="#7f8c8d",
                justify="center").pack(pady=10)

        all_players = list(state.players)   # все игроки — жертва ещё не выбрана

        if len(state.players) < 6:
            players_frame = tk.Frame(self.content)
            players_frame.pack(pady=10)

            numbered: list[tuple[int, str]] = []
            for i, name in enumerate(all_players, start=1):
                tk.Button(
                    players_frame,
                    text=f"[{i}] ● {name}",
                    font=("Arial", 12, "bold"),
                    width=16, height=2,
                    bg="#e67e22", fg="white",
                    activebackground="#d35400",
                    command=lambda n=name: self._execute(SelectResponder(n)),
                ).pack(side="left", padx=4)
                numbered.append((i, name))

            tk.Label(self.content,
                    text="Клавиши 1–5: номер игрока в списке",
                    fg="#7f8c8d", font=("Arial", 10)).pack()

            self._bind_number_keys(numbered)

        else:
            if self._responder_var is None:
                self._responder_var = tk.StringVar()
            var = self._responder_var                          # ← добавить
            if var.get() not in all_players:
                var.set(all_players[0])
            ttk.Combobox(self.content, textvariable=var,
                        values=all_players, state="readonly",
                        font=("Arial", 12), width=30).pack(pady=5)
            tk.Button(self.content, text="Назначить",
                    font=("Arial", 12, "bold"),
                    command=lambda v=var: self._execute(       # ← захват v
                        SelectResponder(v.get()))
                    ).pack(pady=5)

    def _submit_responder(self) -> None:
        if self._responder_var is None:
            return
        name = self._responder_var.get()
        if name:
            self._execute(SelectResponder(name))


    def _unbind_number_keys(self) -> None:
        """Снять биндинги клавиш 1-5 (вызывается в начале каждой перерисовки)."""
        for i in range(1, 6):
            self.root.unbind_all(f"<Key-{i}>")


    def _bind_number_keys(self, numbered: list[tuple[int, str]]) -> None:
        """Привязать клавиши к игрокам по ИХ ПЕРВОНАЧАЛЬНЫМ номерам.

        `numbered` — список (номер, имя), где `номер` = позиция игрока
        в `state.players` (1-based). Клавиши для ошибившихся игроков
        в список не попадают → они не привязаны и ничего не делают.
        """
        for num, name in numbered:
            if num > 5:
                continue   # страховка; при len(players) < 6 этого не бывает
            self.root.bind_all(
                f"<Key-{num}>",
                lambda e, n=name: self._execute(SelectResponder(n)),
            )
    # ==============================================================
    #  JUDGING — вердикт
    # ==============================================================

    def _build_judging_ui(self, state: GameState) -> None:
        cell = state.current_cell
        if cell is None:
            return

        title = f"{cell.theme} — {cell.value}"
        if cell.cat_in_bag:
            title += "  [КОТ В МЕШКЕ]"
        tk.Label(self.content, text=title,
                font=("Arial", 16, "bold")).pack(pady=(0, 10))

        # tk.Label(
        #     self.content,
        #     text=f"{cell.theme} — {cell.value}",
        #     font=("Arial", 16, "bold"),
        # ).pack(pady=(0, 10))

        q_frame = tk.LabelFrame(self.content, text="Вопрос", padx=10, pady=10)
        q_frame.pack(fill="x", pady=5)
        tk.Label(
            q_frame, text=cell.question,
            font=("Arial", 16), wraplength=800,
            justify="center",
        ).pack()
        self._render_image(q_frame, cell)

        a_frame = tk.LabelFrame(
            self.content, text="Правильный ответ",
            padx=10, pady=10,
        )
        a_frame.pack(fill="x", pady=5)
        tk.Label(
            a_frame, text=cell.answer,
            font=("Arial", 16, "bold"), fg="#27ae60",
            wraplength=800, justify="center",
        ).pack()

        tk.Label(
            self.content,
            text=f"Отвечает: {state.current_responder}",
            font=("Arial", 14, "bold"), fg="#3498db",
        ).pack(pady=10)

        btn_frame = tk.Frame(self.content)
        btn_frame.pack(pady=10)

        tk.Button(
            btn_frame, text="✔ Верно",
            font=("Arial", 14, "bold"),
            bg="#27ae60", fg="white",
            padx=20, pady=10,
            command=lambda: self._execute(Judge(True)),
        ).pack(side="left", padx=10)

        tk.Button(
            btn_frame, text="✘ Неверно",
            font=("Arial", 14, "bold"),
            bg="#c0392b", fg="white",
            padx=20, pady=10,
            command=lambda: self._execute(Judge(False)),
        ).pack(side="left", padx=10)

    # ==============================================================
    #  END — финал
    # ==============================================================

    def _build_end_ui(self, state: GameState) -> None:
        tk.Label(
            self.content, text="🏁 Игра окончена",
            font=("Arial", 24, "bold"),
        ).pack(pady=20)

        sorted_players = sorted(
            state.players.values(), key=lambda p: -p.score,
        )

        for i, p in enumerate(sorted_players, 1):
            bg = "#f1c40f" if i == 1 else "#ecf0f1"
            font = ("Arial", 16, "bold" if i == 1 else "normal")
            tk.Label(
                self.content,
                text=f"{i}. {p.name} — {p.score}",
                font=font, bg=bg,
                padx=20, pady=8, width=40,
            ).pack(pady=3)

        if sorted_players:
            winner = sorted_players[0]
            tk.Label(
                self.content,
                text=f"🏆 Победитель: {winner.name}",
                font=("Arial", 20, "bold"),
                fg="#f39c12",
            ).pack(pady=20)

        tk.Button(
            self.content, text="Закрыть",
            font=("Arial", 12),
            command=self.root.destroy,
        ).pack(pady=10)

    # ==============================================================
    #  run
    # ==============================================================

    def run(self) -> None:
        if self.controller is None:
            raise RuntimeError(
                "GUIVisualizer.run(): attach_controller() не вызван."
            )
        self.render(self.controller.core.state)
        self.root.mainloop()