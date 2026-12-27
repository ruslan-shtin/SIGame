"""Терминальный визуализатор.

Единственная реализация Visualizer, которая работает без GUI:
рисует состояние в stdout, читает команды из stdin и превращает их
в Command-объекты, которые отдаёт контроллеру.

    vis = TerminalVisualizer()
    Controller(core, vis)      # ← вызовет vis.attach_controller(ctrl)
    vis.run()                  # ← запускает цикл ввода-вывода
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from commands import (
    AddPlayer, AdjustScore, ContinueAfterAnswer, FinishGame,
    Judge, LoadGame, Quit, SaveGame,
    SelectBank, SelectCell, SelectModifierTarget, SelectResponder,
    SkipQuestion, StartGame,
)
from state import Cell, GameState, Phase
from visualizers.base import Visualizer

if TYPE_CHECKING:
    from controller import Controller


class TerminalVisualizer(Visualizer):
    """Консольный «экран + клавиатура» для игры."""

    def __init__(self) -> None:
        self.controller: Optional[Controller] = None
        self._state: Optional[GameState] = None

    # ==============================================================
    #  Visualizer
    # ==============================================================

    def attach_controller(self, controller: Controller) -> None:
        self.controller = controller

    def render(self, state: GameState) -> None:
        self._state = state
        self._clear()
        self._draw(state)

    # ==============================================================
    #  Запуск
    # ==============================================================

    def run(self) -> None:
        if self.controller is None:
            raise RuntimeError(
                "TerminalVisualizer.run(): attach_controller() не вызван. "
                "Создайте Controller(core, visualizer) перед запуском."
            )

        self.render(self.controller.core.state)

        while True:
            try:
                line = input(self._prompt(self._state)).strip()
            except (EOFError, KeyboardInterrupt):
                print("\nВыход.")
                return

            cmd = self._parse(line)
            if cmd is None:
                continue
            if isinstance(cmd, Quit):
                return
            self._execute(cmd)

    # ==============================================================
    #  Единая точка отправки команд
    # ==============================================================

    def _execute(self, cmd) -> None:
        """Проверяет привязку контроллера и отправляет команду.

        Единственное место в классе, где происходит обращение
        к `self.controller.execute(...)`. Все остальные методы
        зовут только `_execute` — так Pylance видит сужение
        Optional[Controller] -> Controller в одном месте,
        а не в каждом колбэке отдельно.
        """
        if self.controller is None:
            raise RuntimeError(
                "TerminalVisualizer: attach_controller() не вызван."
            )
        self.controller.execute(cmd)

    # ==============================================================
    #  Отрисовка
    # ==============================================================

    @staticmethod
    def _clear() -> None:
        """Очистить экран ANSI-последовательностью."""
        print("\033[2J\033[H", end="", flush=True)

    def _draw(self, state: GameState) -> None:
        self._draw_header(state)

        if state.phase == Phase.END:
            self._draw_end(state)
            return

        if state.themes:
            self._draw_board(state)

        if state.current_cell is not None:
            self._draw_question(state.current_cell, state)

        if state.info:
            print(f"\n  ℹ  {state.info}")

        if state.error:
            print(f"\n  ⚠  {state.error}")

    def _draw_header(self, state: GameState) -> None:
        print("═" * 60)
        if state.players:
            parts = [f"{p.name}: {p.score}" for p in state.players.values()]
            print("  " + "   │   ".join(parts))
        else:
            print("  (игроков пока нет)")
        print(f"  Фаза: {state.phase.name}")
        if state.phase == Phase.SETUP:
            bank = state.bank_path or "(по умолчанию)"
            print(f"  Банк: {bank}")
        print("═" * 60)

    def _draw_board(self, state: GameState) -> None:
        print()
        for i, theme in enumerate(state.themes, 1):
            parts = []
            for c in theme.cells:
                if c.used:
                    parts.append("  —  ")
                elif c.modifier is not None:
                    parts.append(f"[{c.value}M]")
                elif getattr(c, "cat_in_bag", False):
                    parts.append(f"[{c.value}★]")
                else:
                    parts.append(f"[{c.value}]")
            print(f"  {i}. {theme.name:<18} " + "  ".join(parts))

        print()
        print("  Начислить очки вручную: 'score <игрок> <число>'")
        print("  Например: 'score Аня 500' или 'score Аня -200'")
        print("  Сохранить игру: 'save <путь>'")
        print("  Завершить игру: 'end'")

    def _draw_question(self, cell: Cell, state: GameState) -> None:
        print()
        if state.phase == Phase.QUESTION and cell.modifier is not None:
                print(f"  ┌─ {cell.theme} / {cell.value}   [МОДИФИКАТОР]")
                print(f"  │ {cell.question}")
                print("  │")
                print("  │   Выберите игрока, который получит модификатор.")
                print("  └" + "─" * 50)
                return

        if state.phase == Phase.MODIFIER_TARGET and cell.modifier is not None:
            print(f"  ┌─ {cell.theme} / {cell.value}   [МОДИФИКАТОР]")
            print(f"  │ {cell.question}")
            print(f"  │ Получатель: {state.current_responder}")
            print("  │   Выберите второго игрока (цель модификатора).")
            print("  └" + "─" * 50)
            return

        if state.phase == Phase.CAT_SELECT:
            print(f"  ┌─ {cell.theme} / {cell.value}")
            print("  │")
            print("  │   КОТ В МЕШКЕ!")
            print("  │")
            print("  │   Выберите игрока, которому придётся отвечать.")
            print("  │   Отказаться нельзя!")
            print("  └" + "─" * 50)
            return

        print(f"  ┌─ {cell.theme} / {cell.value}" +
            ("  [КОТ В МЕШКЕ]" if cell.cat_in_bag else ""))
        print(f"  │ Вопрос: {cell.question}")
        if cell.image:
            print(f"  │ Картинка: {cell.image}")
        if state.phase in (Phase.JUDGING, Phase.ANSWER_SHOW):
            print(f"  │ Ответ:  {cell.answer}")
        if state.phase == Phase.JUDGING:
            print(f"  │ Отвечает: {state.current_responder}")
        if state.phase == Phase.ANSWER_SHOW and state.wrong_responders:
            wrong = ", ".join(sorted(state.wrong_responders))
            print(f"  │ Ошиблись: {wrong}")
        print("  └" + "─" * 50)

    def _draw_end(self, state: GameState) -> None:
        print()
        print("  🏁  ИГРА ОКОНЧЕНА\n")
        for p in sorted(state.players.values(), key=lambda x: -x.score):
            print(f"    {p.name:<15} {p.score}")
        winner = max(state.players.values(), key=lambda p: p.score)
        print(f"\n  🏆  Победитель: {winner.name} ({winner.score})")

    # ==============================================================
    #  Подсказка
    # ==============================================================

    def _prompt(self, state: Optional[GameState]) -> str:
        if state is None:
            return "> "
        return {
            Phase.SETUP:           "Имя игрока, 'start' — начать, "
                                "'bank <путь>' — выбрать банк, "
                                "'load <путь>' — загрузить игру, Enter — выйти: ",
            Phase.BOARD:           "Тема и стоимость ('1 200'), "
                                "'save <путь>', 'end', 'score <игрок> <число>': ",
            Phase.QUESTION:        "Кто отвечает / кто получит модификатор "
                                "(номер/имя, 'skip' — пропустить вопрос): ",
            Phase.CAT_SELECT:      "КОТ В МЕШКЕ! Кто отвечает (номер или имя): ",
            Phase.MODIFIER_TARGET: "Цель модификатора (номер или имя): ",
            Phase.JUDGING:         "Ответ верный? (y/n): ",
            Phase.ANSWER_SHOW:     "Enter — далее: ",
            Phase.END:             "Enter — выход: ",
        }.get(state.phase, "> ")

    # ==============================================================
    #  Парсинг ввода: state передаётся аргументом
    # ==============================================================

    def _parse(self, line: str):
        if self._state is None:
            return None
        state = self._state
        phase = state.phase

        if phase == Phase.SETUP:
            return self._parse_setup(line)
        if phase == Phase.BOARD:
            return self._parse_board(line, state)
        if phase in (Phase.QUESTION, Phase.CAT_SELECT):
            return self._parse_question(line, state)
        if phase == Phase.MODIFIER_TARGET:
            return self._parse_modifier_target(line, state)
        if phase == Phase.JUDGING:
            return self._parse_judging(line)
        if phase == Phase.ANSWER_SHOW:
            return self._parse_answer_show(line)
        if phase == Phase.END:
            return Quit()
        return None

    def _parse_setup(self, line: str):
        if not line:
            return Quit()
        low = line.lower()
        if low == "start":
            return StartGame()
        if low.startswith("bank "):
            path = line[5:].strip()
            if not path:
                self._warn("Укажите путь: 'bank <путь>'")
                return None
            return SelectBank(path)
        if low == "bank":
            self._warn("Укажите путь: 'bank <путь>'")
            return None
        if low.startswith("load "):
            path = line[5:].strip()
            if not path:
                self._warn("Укажите путь: 'load <путь>'")
                return None
            return LoadGame(path)
        if low == "load":
            self._warn("Укажите путь: 'load <путь>'")
            return None
        return AddPlayer(line)

    def _parse_board(self, line: str, state: GameState):
        parts = line.split()
        if not parts:
            return None

        # --- Завершение игры досрочно ---
        if parts[0].lower() in ("end", "finish", "endgame", "завершить", "конец"):
            if len(parts) == 1:
                return FinishGame()
            self._warn("Формат: 'end' (без аргументов)")
            return None

        # --- Сохранение игры ---
        if parts[0].lower() == "save":
            if len(parts) < 2:
                self._warn("Формат: 'save <путь>'")
                return None
            path = " ".join(parts[1:])
            return SaveGame(path)

        # --- Команда ручного начисления очков ---
        if parts[0].lower() in ("score", "очки", "баллы"):
            if len(parts) < 3:
                self._warn("Формат: 'score <игрок> <число>'")
                return None
            # Имя игрока — всё, что между командой и последним токеном
            player = " ".join(parts[1:-1])
            try:
                delta = int(parts[-1])
            except ValueError:
                self._warn("Число должно быть целым")
                return None
            return AdjustScore(player, delta)

        # --- Обычный выбор ячейки ---
        if len(parts) != 2:
            self._warn("Формат: '<номер темы> <стоимость>' "
                    "или 'score <игрок> <число>'")
            return None
        try:
            theme_idx = int(parts[0]) - 1
            value = int(parts[1])
        except ValueError:
            self._warn("Номер темы и стоимость должны быть числами")
            return None
        themes = state.themes
        if not (0 <= theme_idx < len(themes)):
            self._warn(f"Нет темы №{theme_idx + 1}")
            return None
        return SelectCell(themes[theme_idx].name, value)

    def _parse_question(self, line: str, state: GameState):
        low = line.lower()
        cell = state.current_cell
        is_modifier = cell is not None and cell.modifier is not None

        # Skip разрешён только в QUESTION, не в CAT_SELECT
        if state.phase == Phase.QUESTION and not is_modifier and low in ("skip", "s", "пропустить", ""):
            return SkipQuestion()
        if is_modifier and low in ("skip", "s", "пропустить", ""):
            self._warn("Нельзя пропустить модификатор — выберите игрока")
            return None

        if not line and state.phase == Phase.CAT_SELECT:
            self._warn("Нужно выбрать игрока — отказаться нельзя")
            return None

        available = [n for n in state.players
                    if n not in state.wrong_responders]

        try:
            idx = int(line) - 1
        except ValueError:
            idx = None

        if idx is not None:
            if 0 <= idx < len(available):
                return SelectResponder(available[idx])
            self._warn(f"Нет доступного игрока №{idx + 1}")
            return None

        if line in available:
            return SelectResponder(line)
        if line in state.wrong_responders:
            self._warn(f"Игрок «{line}» уже отвечал неправильно")
            return None
        self._warn(f"Нет игрока с именем «{line}»")
        return None

    def _parse_modifier_target(self, line: str, state: GameState):
        responder = state.current_responder
        candidates = [n for n in state.players if n != responder]

        if not line:
            return None

        try:
            idx = int(line) - 1
        except ValueError:
            idx = None
        if idx is not None:
            if 0 <= idx < len(candidates):
                return SelectModifierTarget(candidates[idx])
            self._warn(f"Нет игрока №{idx + 1}")
            return None
        if line in candidates:
            return SelectModifierTarget(line)
        if line == responder:
            self._warn("Нельзя выбрать того же игрока")
            return None
        self._warn(f"Нет игрока с именем «{line}»")
        return None

    def _parse_answer_show(self, line: str):
        return ContinueAfterAnswer()

    def _parse_judging(self, line: str):
        low = line.strip().lower()
        if low in ("y", "yes", "д", "да", "1", "+"):
            return Judge(True)
        if low in ("n", "no", "н", "нет", "0", "-"):
            return Judge(False)
        if not low:
            return None
        self._warn("Введите 'y' (верно) или 'n' (неверно)")
        return None

    def _warn(self, msg: str) -> None:
        print(f"  ! {msg}")