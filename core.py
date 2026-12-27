"""Игровое ядро «Своей игры»."""
from __future__ import annotations

from typing import Optional

from pathlib import Path

from commands import (
    AddPlayer, AdjustScore, ContinueAfterAnswer, FinishGame,
    Judge, LoadGame, SaveGame,
    SelectBank, SelectCell, SelectModifierTarget, SelectResponder,
    SkipQuestion, StartGame,
)
from modifiers import get_handler, needs_target
from persistence import load_game, save_game
from state import GameState, Phase, Player


class CoreError(Exception):
    pass


class GameCore:
    def __init__(self, load_bank, default_bank_path: Optional[str] = None,
                 reveal_answers: bool = False):
        self.state = GameState(bank_path=default_bank_path)
        self._load_bank = load_bank
        self._reveal_answers = reveal_answers
        self._handlers = {
            AddPlayer:           self._add_player,
            StartGame:           self._start_game,
            SelectCell:          self._select_cell,
            SelectModifierTarget: self._select_modifier_target,
            SelectResponder:     self._select_responder,
            Judge:               self._judge,
            SkipQuestion:        self._skip_question,
            ContinueAfterAnswer: self._continue_after_answer,
            SelectBank:          self._select_bank,
            AdjustScore:         self._adjust_score,
            FinishGame:          self._finish_game,
            SaveGame:            self._save_game,
            LoadGame:            self._load_game,
        }

    def apply(self, cmd) -> GameState:
        self.state.error = None
        self.state.info = None
        handler = self._handlers.get(type(cmd))
        if handler is None:
            self.state.error = f"Неизвестная команда: {cmd!r}"
            return self.state
        try:
            handler(cmd)
        except CoreError as e:
            self.state.error = str(e)
        return self.state

    # ---------------- SETUP ----------------

    def _add_player(self, cmd: AddPlayer):
        if self.state.phase != Phase.SETUP:
            raise CoreError("Игроков можно добавлять только до старта")
        if cmd.name in self.state.players:
            raise CoreError(f"Игрок {cmd.name!r} уже существует")
        self.state.players[cmd.name] = Player(cmd.name)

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

    # ---------------- SAVE / LOAD ----------

    def _save_game(self, cmd: SaveGame):
        if self.state.phase != Phase.BOARD:
            raise CoreError("Сохранить игру можно только в фазе выбора вопроса")
        try:
            save_game(self.state, Path(cmd.path))
        except Exception as e:
            raise CoreError(f"Не удалось сохранить игру: {e}")
        self.state.info = f"Игра сохранена: {cmd.path}"


    def _load_game(self, cmd: LoadGame):
        if self.state.phase != Phase.SETUP:
            raise CoreError("Загрузить игру можно только до её начала")
        try:
            loaded = load_game(Path(cmd.path))
        except Exception as e:
            raise CoreError(f"Не удалось загрузить игру: {e}")
        # Полная замена состояния — пользователь получает ровно то,
        # что было сохранено, без «примеси» текущего SETUP.
        self.state = loaded             


    # ---------------- BOARD ----------------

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

        # Кот в мешке важнее модификатора: сначала «жертва», потом модификатор.
        # При cat_in_bag=True + modifier≠None фаза CAT_SELECT, а не QUESTION —
        # модификатор применится после того, как выберут отвечающего.
        if cell.cat_in_bag:
            self.state.phase = Phase.CAT_SELECT
        else:
            self.state.phase = Phase.QUESTION

    def _adjust_score(self, cmd: AdjustScore):
        if self.state.phase != Phase.BOARD:
            raise CoreError("Начислять очки вручную можно только в фазе выбора вопроса")
        if cmd.player not in self.state.players:
            raise CoreError(f"Игрока {cmd.player!r} нет")
        if cmd.delta == 0:
            raise CoreError("Изменение очков не может быть нулевым")
        self.state.players[cmd.player].score += cmd.delta

    def _finish_game(self, cmd: FinishGame):
        if self.state.phase != Phase.BOARD:
            raise CoreError("Завершить игру можно только в фазе выбора вопроса")
        self.state.current_cell = None
        self.state.current_responder = None
        self.state.wrong_responders.clear()
        self.state.info = "Игра завершена досрочно"
        self.state.phase = Phase.END

    # ---------------- QUESTION / CAT_SELECT ----------------

    def _select_responder(self, cmd: SelectResponder):
        if self.state.phase not in (Phase.QUESTION, Phase.CAT_SELECT):
            raise CoreError("Сейчас нет активного вопроса")
        if cmd.player not in self.state.players:
            raise CoreError(f"Игрока {cmd.player!r} нет")

        cell = self.state.current_cell

        # --- Модификатор: responder получает эффект (в любой из фаз
        # QUESTION / CAT_SELECT). При cat_in_bag+modifier мы как раз в
        # CAT_SELECT — и сразу применяем модификатор вместо вопроса. ---
        if cell is not None and cell.modifier is not None:
            try:
                handler = get_handler(cell.modifier)
            except Exception as e:
                raise CoreError(f"Ошибка модификатора: {e}")
            self.state.current_responder = cmd.player
            if handler.needs_target:
                self.state.phase = Phase.MODIFIER_TARGET
            else:
                self._apply_modifier_finish(cell, cmd.player, target=None)
            return

        # --- Обычный вопрос / кот в мешке ---
        if self.state.phase == Phase.QUESTION and \
                cmd.player in self.state.wrong_responders:
            raise CoreError(f"Игрок {cmd.player!r} уже отвечал неправильно")
        self.state.current_responder = cmd.player
        self.state.phase = Phase.JUDGING

    def _skip_question(self, cmd: SkipQuestion):
        # Skip запрещён в CAT_SELECT — там «жертву» уже назначить нельзя пропустить
        if self.state.phase != Phase.QUESTION:
            raise CoreError("Сейчас нельзя пропустить вопрос")
        cell = self.state.current_cell
        if cell is not None and cell.modifier is not None:
            raise CoreError("Нельзя пропустить модификатор — выберите игрока")
        self.state.current_responder = None
        self.state.phase = Phase.ANSWER_SHOW

    def _select_modifier_target(self, cmd: SelectModifierTarget):
        if self.state.phase != Phase.MODIFIER_TARGET:
            raise CoreError("Сейчас не нужно выбирать цель модификатора")
        if cmd.player not in self.state.players:
            raise CoreError(f"Игрока {cmd.player!r} нет")
        if cmd.player == self.state.current_responder:
            raise CoreError("Нельзя выбрать того же игрока")
        cell = self.state.current_cell
        if cell is None or cell.modifier is None:
            raise CoreError("Состояние повреждено: нет активного модификатора")
        self._apply_modifier_finish(cell, self.state.current_responder, cmd.player)


    def _apply_modifier_finish(self, cell, responder, target):
        """Применить модификатор и перейти в BOARD/END."""
        try:
            handler = get_handler(cell.modifier)
            description = handler.apply(self.state, cell.modifier, responder, target)
        except CoreError:
            raise
        except Exception as e:
            raise CoreError(f"Ошибка применения модификатора: {e}")

        self.state.info = description
        if self._reveal_answers:
            self.state.current_responder = None
            self.state.phase = Phase.ANSWER_SHOW
        else:
            self.state.current_cell = None
            self.state.current_responder = None
            self.state.wrong_responders.clear()
            self.state.phase = (Phase.END if self.state.all_cells_used()
                            else Phase.BOARD)

    # ---------------- JUDGING ----------------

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

        delta = cell.value if cmd.correct else -cell.value
        player.score += delta

        # --- Кот в мешке: раунд заканчивается сразу после ответа ---
        if cell.cat_in_bag:
            if self._reveal_answers:
                if cmd.correct:
                    pass # current_cell и current_responder остаются
                else:
                    self.state.wrong_responders.add(responder)
                    self.state.current_responder = None
                self.state.phase = Phase.ANSWER_SHOW
            else:
                self.state.current_cell = None
                self.state.current_responder = None
                self.state.wrong_responders.clear()
                self.state.phase = (Phase.END if self.state.all_cells_used()
                                else Phase.BOARD)
            return

        # --- Обычный вопрос ---
        if cmd.correct:
            if self._reveal_answers:
                self.state.phase = Phase.ANSWER_SHOW
            else:
                self.state.current_cell = None
                self.state.current_responder = None
                self.state.wrong_responders.clear()
                self.state.phase = (Phase.END if self.state.all_cells_used()
                                else Phase.BOARD)
            return

        # Неверный ответ — другие игроки могут попробовать
        self.state.wrong_responders.add(responder)
        self.state.current_responder = None

        remaining = [n for n in self.state.players
                     if n not in self.state.wrong_responders]
        self.state.phase = (Phase.QUESTION if remaining
                            else Phase.ANSWER_SHOW)

    # ---------------- ANSWER_SHOW ----------------

    def _continue_after_answer(self, cmd: ContinueAfterAnswer):
        if self.state.phase != Phase.ANSWER_SHOW:
            raise CoreError("Сейчас нечего продолжать")
        self.state.current_cell = None
        self.state.current_responder = None
        self.state.wrong_responders.clear()
        self.state.phase = (Phase.END if self.state.all_cells_used()
                            else Phase.BOARD)

    # ---------------- search ----------------

    def _find(self, theme, value):
        for t in self.state.themes:
            if t.name == theme:
                for c in t.cells:
                    if c.value == value:
                        return c
        raise CoreError(f"Нет ячейки {theme!r}/{value}")