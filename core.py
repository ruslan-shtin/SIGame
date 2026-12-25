from state import GameState, Phase, Player
from commands import (
    AddPlayer, StartGame, SelectCell, SelectResponder,
    Judge, SkipQuestion, ContinueAfterAnswer, SelectBank,
)

from typing import Optional


class CoreError(Exception):
    pass


class GameCore:
    def __init__(self, load_bank, default_bank_path: Optional[str] = None):
        self.state = GameState(bank_path=default_bank_path)
        self._load_bank = load_bank    # callable(path: str | None) -> list[Theme]
        self._handlers = {
            AddPlayer:           self._add_player,
            StartGame:           self._start_game,
            SelectCell:          self._select_cell,
            SelectResponder:     self._select_responder,
            Judge:               self._judge,
            SkipQuestion:        self._skip_question,
            ContinueAfterAnswer: self._continue_after_answer,
            SelectBank:          self._select_bank,
        }

    def apply(self, cmd) -> GameState:
        """Применить команду. Возвращает новое состояние.
        Неверную команду не бросает — кладёт текст в state.error."""
        self.state.error = None
        handler = self._handlers.get(type(cmd))
        if handler is None:
            self.state.error = f"Неизвестная команда: {cmd!r}"
            return self.state
        try:
            handler(cmd)
        except CoreError as e:
            self.state.error = str(e)
        return self.state

    # ---- обработчики ----

    def _add_player(self, cmd: AddPlayer):
        if self.state.phase != Phase.SETUP:
            raise CoreError("Игроков можно добавлять только до старта")
        if cmd.name in self.state.players:
            raise CoreError(f"Игрок {cmd.name!r} уже существует")
        self.state.players[cmd.name] = Player(cmd.name)

    def _select_bank(self, cmd: SelectBank):
        if self.state.phase != Phase.SETUP:
            raise CoreError("Менять банк можно только до старта игры")
        try:
            themes = self._load_bank(cmd.path)
        except CoreError:
            raise
        except Exception as e:
            raise CoreError(f"Не удалось загрузить банк {cmd.path}: {e}")
        if not themes:
            raise CoreError(f"Банк {cmd.path} пуст")
        self.state.bank_path = cmd.path

    def _start_game(self, cmd: StartGame):
        if self.state.phase != Phase.SETUP:
            raise CoreError("Игра уже идёт")
        if not self.state.players:
            raise CoreError("Нужен хотя бы один игрок")
        try:
            themes = self._load_bank(self.state.bank_path)
        except CoreError:
            raise
        except Exception as e:
            raise CoreError(f"Не удалось загрузить банк: {e}")
        if not themes:
            raise CoreError("Банк вопросов пуст")
        self.state.themes = themes
        self.state.phase = Phase.BOARD

    def _select_cell(self, cmd: SelectCell):
        if self.state.phase != Phase.BOARD:
            raise CoreError("Сейчас нельзя выбирать ячейку")
        cell = self._find(cmd.theme, cmd.value)
        if cell.used:
            raise CoreError("Эта ячейка уже сыграна")
        cell.used = True
        self.state.current_cell = cell
        self.state.current_responder = None
        self.state.wrong_responders.clear()
        self.state.phase = Phase.QUESTION

    def _select_responder(self, cmd: SelectResponder):
        if self.state.phase != Phase.QUESTION:
            raise CoreError("Сейчас нет активного вопроса")
        if cmd.player not in self.state.players:
            raise CoreError(f"Игрока {cmd.player!r} нет")
        if cmd.player in self.state.wrong_responders:
            raise CoreError(f"Игрок {cmd.player!r} уже отвечал неправильно")
        self.state.current_responder = cmd.player
        self.state.phase = Phase.JUDGING

    # ---- QUESTION → ANSWER_SHOW (пропуск) ----

    def _skip_question(self, cmd: SkipQuestion):
        if self.state.phase != Phase.QUESTION:
            raise CoreError("Сейчас нельзя пропустить вопрос")
        self.state.current_responder = None
        self.state.phase = Phase.ANSWER_SHOW

    # ---- JUDGING → BOARD / END / QUESTION / ANSWER_SHOW ----

    def _judge(self, cmd: Judge):
        if self.state.phase != Phase.JUDGING:
            raise CoreError("Сейчас некому засчитывать ответ")

        cell = self.state.current_cell
        responder = self.state.current_responder
        if cell is None or responder is None:
            raise CoreError("Состояние повреждено: нет активного вопроса или отвечающего")

        player = self.state.players.get(responder)
        if player is None:
            raise CoreError(f"Игрок {responder!r} не найден")

        if cmd.correct:
            player.score += cell.value
            self.state.current_cell = None
            self.state.current_responder = None
            self.state.wrong_responders.clear()
            self.state.phase = (Phase.END if self.state.all_cells_used()
                                else Phase.BOARD)
            return

        # Ответ неверный
        player.score -= cell.value
        self.state.wrong_responders.add(responder)
        self.state.current_responder = None

        remaining = [n for n in self.state.players
                     if n not in self.state.wrong_responders]
        if remaining:
            self.state.phase = Phase.QUESTION      # выбор следующего
        else:
            self.state.phase = Phase.ANSWER_SHOW   # все ошиблись

    # ---- ANSWER_SHOW → BOARD / END ----

    def _continue_after_answer(self, cmd: ContinueAfterAnswer):
        if self.state.phase != Phase.ANSWER_SHOW:
            raise CoreError("Сейчас нечего продолжать")
        self.state.current_cell = None
        self.state.current_responder = None
        self.state.wrong_responders.clear()
        self.state.phase = (Phase.END if self.state.all_cells_used()
                            else Phase.BOARD)

    # ---- поиск ячейки ----

    def _find(self, theme, value):
        for t in self.state.themes:
            if t.name == theme:
                for c in t.cells:
                    if c.value == value:
                        return c
        raise CoreError(f"Нет ячейки {theme!r}/{value}")