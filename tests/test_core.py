"""Юнит-тесты для core.py.

Покрытие:
  * каждая фаза (SETUP → BOARD → QUESTION → JUDGING → ANSWER_SHOW → END)
  * каждая команда во всех фазах (happy path + неверная фаза)
  * пропуск вопроса (SkipQuestion)
  * многократный выбор отвечающего после неверных ответов
  * корректная работа с `wrong_responders`
  * ContinueAfterAnswer → BOARD / END
  * валидация (CoreError → state.error)
  * полный ход партии, включая пропуски и повторные попытки
  * ошибки загрузки банка
  * граничные случаи (последняя ячейка, отрицательный счёт, guard'ы в _judge)

Тесты НЕ требуют ни UI, ни файлов — банк подсовывается фабрикой
`bank_loader(...)` (см. ниже) или фикстурой `load_bank`.
"""
from __future__ import annotations

from typing import Callable, List, Optional

import pytest

from commands import (
    AddPlayer, AdjustScore, ContinueAfterAnswer, FinishGame,
    Judge, LoadGame, SaveGame,
    SelectCell, SelectModifierTarget, SelectResponder,
    SkipQuestion, StartGame,
)
from core import CoreError, GameCore
from state import Cell, Phase, Theme


# ======================================================================
#  Фабрики и фикстуры
# ======================================================================

def make_bank(*themes) -> List[Theme]:
    """Фабрика банка.

    Каждая тема — либо:
      * (name, values)
      * (name, values, set_of_cat_values)       — кот в мешке (set)
      * (name, values, {value: modifier_dict})  — модификаторы (dict)
      * (name, values, {'cat_values': ..., 'modifiers': ...})  — оба вместе

    Тип третьего аргумента определяет смысл: set → cat_in_bag,
    dict → модификаторы (или оба поля явно).
    """
    result = []
    for item in themes:
        name = item[0]
        values = item[1]
        cat_values: set = set()
        modifiers: dict = {}

        if len(item) >= 3:
            extra = item[2]
            if isinstance(extra, set):
                cat_values = set(extra)
            elif isinstance(extra, dict):
                if 'cat_values' in extra or 'modifiers' in extra:
                    cat_values = set(extra.get('cat_values', set()))
                    modifiers = extra.get('modifiers', {})
                else:
                    # {value: modifier_dict}
                    modifiers = extra

        cells = [
            Cell(
                theme=name, value=v,
                question=f"Q{v}", answer=f"A{v}",
                cat_in_bag=(v in cat_values),
                modifier=modifiers.get(v),
            )
            for v in values
        ]
        result.append(Theme(name=name, cells=cells))
    return result

def bank_loader(*themes) -> Callable[[Optional[str]], List[Theme]]:
    """Возвращает callable(path=None) -> list[Theme] для GameCore.

    Заменяет локальные ``def bank(path=None): return make_bank(...)``
    в тестах. Одна точка правки при изменении сигнатуры load_bank:
    достаточно поправить эту функцию — все тесты, использующие
    bank_loader, продолжат работать.
    """
    def _load(path: Optional[str] = None) -> List[Theme]:
        return make_bank(*themes)
    return _load


@pytest.fixture
def load_bank():
    """Банк из двух тем: Космос (100, 200, 300) и Лудка (100).

    Возвращает callable(path=None) — как и требует GameCore.
    """
    return bank_loader(
        ("Космос", [100, 200, 300]),
        ("Лудка", [100]),
    )


@pytest.fixture
def core(load_bank):
    """Свежее ядро с банком из фикстуры."""
    return GameCore(load_bank)


@pytest.fixture
def core_with_players(core):
    """Ядро в фазе SETUP с двумя игроками: Аня и Боря."""
    core.apply(AddPlayer("Аня"))
    core.apply(AddPlayer("Боря"))
    return core


@pytest.fixture
def core_in_board(core_with_players):
    """Ядро в фазе BOARD (игра стартовала)."""
    core_with_players.apply(StartGame())
    return core_with_players


@pytest.fixture
def core_in_question(core_in_board):
    """Ядро в фазе QUESTION (выбрана ячейка Космос/100)."""
    core_in_board.apply(SelectCell("Космос", 100))
    return core_in_board


@pytest.fixture
def core_in_judging(core_in_question):
    """Ядро в фазе JUDGING (Аня отвечает на Космос/100)."""
    core_in_question.apply(SelectResponder("Аня"))
    return core_in_question


# ======================================================================
#  Контракт apply()
# ======================================================================

class TestApplyContract:

    def test_apply_returns_state(self, core):
        state = core.apply(AddPlayer("Аня"))
        assert state is core.state

    def test_unknown_command_sets_error(self, core):
        class Weird:
            pass

        state = core.apply(Weird())
        assert state.error is not None
        assert "Неизвестная команда" in state.error

    def test_error_cleared_on_success(self, core):
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Аня"))      # дубликат → ошибка
        assert core.state.error is not None

        core.apply(AddPlayer("Боря"))
        assert core.state.error is None

    def test_error_does_not_break_phase(self, core):
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())           # BOARD
        core.apply(AddPlayer("Боря"))     # ошибка
        assert core.state.error is not None
        assert core.state.phase == Phase.BOARD


# ======================================================================
#  SETUP: add_player
# ======================================================================

class TestAddPlayer:

    def test_add_single_player(self, core):
        core.apply(AddPlayer("Аня"))
        assert "Аня" in core.state.players
        assert core.state.players["Аня"].score == 0

    def test_add_multiple_players(self, core):
        for name in ("Аня", "Боря", "Вася"):
            core.apply(AddPlayer(name))
        assert set(core.state.players) == {"Аня", "Боря", "Вася"}

    def test_duplicate_player_rejected(self, core):
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Аня"))
        assert core.state.error is not None
        assert "уже существует" in core.state.error
        assert len(core.state.players) == 1

    def test_add_player_not_allowed_after_start(self, core_with_players):
        core_with_players.apply(StartGame())
        core_with_players.apply(AddPlayer("Вася"))
        assert core_with_players.state.error is not None
        assert "Вася" not in core_with_players.state.players


# ======================================================================
#  SETUP → BOARD: start_game
# ======================================================================

class TestStartGame:

    def test_start_with_players(self, core_with_players):
        core_with_players.apply(StartGame())
        assert core_with_players.state.phase == Phase.BOARD
        assert len(core_with_players.state.themes) == 2

    def test_cannot_start_without_players(self, core):
        core.apply(StartGame())
        assert core.state.error is not None
        assert "хотя бы один игрок" in core.state.error
        assert core.state.phase == Phase.SETUP

    def test_cannot_start_twice(self, core_in_board):
        core_in_board.apply(StartGame())
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_start_game_loads_themes(self, core_with_players):
        core_with_players.apply(StartGame())
        themes = core_with_players.state.themes
        assert [t.name for t in themes] == ["Космос", "Лудка"]

    def test_start_game_empties_themes_unused(self, core_with_players):
        core_with_players.apply(StartGame())
        for t in core_with_players.state.themes:
            for c in t.cells:
                assert c.used is False


# ======================================================================
#  start_game: ошибки загрузки банка
# ======================================================================

class TestStartGameBankErrors:

    def test_bank_exception_becomes_core_error(self):
        def broken_bank(path=None):
            raise ValueError("битый JSON")

        core = GameCore(broken_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        assert core.state.error is not None
        assert "битый JSON" in core.state.error
        assert core.state.phase == Phase.SETUP

    def test_empty_bank_rejected(self):
        core = GameCore(lambda path=None: [])
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        assert core.state.error is not None
        assert "пуст" in core.state.error
        assert core.state.phase == Phase.SETUP

    def test_missing_file_becomes_core_error(self):
        def missing_bank(path=None):
            raise FileNotFoundError("data/bank.json")

        core = GameCore(missing_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        assert core.state.error is not None
        assert core.state.phase == Phase.SETUP


# ======================================================================
#  BOARD → QUESTION: select_cell
# ======================================================================

class TestSelectCell:

    def test_select_existing_cell(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 100))
        assert core_in_board.state.phase == Phase.QUESTION
        assert core_in_board.state.current_cell is not None
        assert core_in_board.state.current_cell.value == 100
        assert core_in_board.state.current_cell.theme == "Космос"

    def test_cell_marked_as_used(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 200))
        assert core_in_board.state.current_cell.used is True

    def test_select_missing_theme_rejected(self, core_in_board):
        core_in_board.apply(SelectCell("Нет такой", 100))
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_select_missing_value_rejected(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 999))
        assert core_in_board.state.error is not None

    def test_select_used_cell_rejected(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 100))
        core_in_board.apply(SelectResponder("Аня"))
        core_in_board.apply(Judge(True))              # → BOARD
        core_in_board.apply(SelectCell("Космос", 100))
        assert core_in_board.state.error is not None
        assert "уже сыграна" in core_in_board.state.error

    def test_cannot_select_in_setup(self, core_with_players):
        core_with_players.apply(SelectCell("Космос", 100))
        assert core_with_players.state.error is not None
        assert core_with_players.state.phase == Phase.SETUP

    def test_cannot_select_in_question(self, core_in_question):
        core_in_question.apply(SelectCell("Космос", 200))
        assert core_in_question.state.error is not None
        assert core_in_question.state.phase == Phase.QUESTION

    def test_cannot_select_in_judging(self, core_in_judging):
        core_in_judging.apply(SelectCell("Космос", 200))
        assert core_in_judging.state.error is not None

    def test_wrong_responders_empty_on_fresh_cell(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 100))
        assert core_in_board.state.wrong_responders == set()


# ======================================================================
#  QUESTION → JUDGING: select_responder
# ======================================================================

class TestSelectResponder:

    def test_select_responder(self, core_in_question):
        core_in_question.apply(SelectResponder("Аня"))
        assert core_in_question.state.phase == Phase.JUDGING
        assert core_in_question.state.current_responder == "Аня"

    def test_unknown_player_rejected(self, core_in_question):
        core_in_question.apply(SelectResponder("Неизвестный"))
        assert core_in_question.state.error is not None
        assert "нет" in core_in_question.state.error.lower()
        assert core_in_question.state.phase == Phase.QUESTION

    def test_cannot_respond_in_board(self, core_in_board):
        core_in_board.apply(SelectResponder("Аня"))
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_cannot_respond_in_setup(self, core_with_players):
        core_with_players.apply(SelectResponder("Аня"))
        assert core_with_players.state.error is not None

    def test_wrong_responder_cannot_be_selected_again(self, core_in_judging):
        core_in_judging.apply(Judge(False))         # Аня wrong → QUESTION
        core_in_judging.apply(SelectResponder("Аня"))
        assert core_in_judging.state.error is not None
        assert "неправильно" in core_in_judging.state.error.lower()
        assert core_in_judging.state.phase == Phase.QUESTION


# ======================================================================
#  JUDGING → BOARD / QUESTION / ANSWER_SHOW / END
# ======================================================================

class TestJudgeBasics:

    def test_correct_answer_adds_points(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.players["Аня"].score == 100

    def test_wrong_answer_subtracts_points(self, core_in_judging):
        core_in_judging.apply(Judge(False))
        assert core_in_judging.state.players["Аня"].score == -100

    def test_after_correct_judge_returns_to_board(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.phase == Phase.BOARD
        assert core_in_judging.state.current_cell is None
        assert core_in_judging.state.current_responder is None
        assert core_in_judging.state.wrong_responders == set()

    def test_after_wrong_judge_returns_to_question_when_others_remain(
        self, core_in_judging
    ):
        core_in_judging.apply(Judge(False))         # Боря ещё может ответить
        assert core_in_judging.state.phase == Phase.QUESTION
        assert core_in_judging.state.current_cell is not None
        assert core_in_judging.state.current_responder is None
        assert core_in_judging.state.wrong_responders == {"Аня"}

    def test_other_player_score_unchanged(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.players["Боря"].score == 0

    def test_cannot_judge_in_board(self, core_in_board):
        core_in_board.apply(Judge(True))
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_cannot_judge_in_question(self, core_in_question):
        core_in_question.apply(Judge(True))
        assert core_in_question.state.error is not None
        assert core_in_question.state.phase == Phase.QUESTION

    def test_double_judge_correct_does_not_double_score(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        core_in_judging.apply(Judge(True))          # ошибка: фаза BOARD
        assert core_in_judging.state.players["Аня"].score == 100


# ======================================================================
#  Повторные попытки после неправильного ответа
# ======================================================================

class TestMultipleAnswers:

    def test_other_player_can_respond_after_wrong(self, core_in_judging):
        core_in_judging.apply(Judge(False))         # Аня wrong → QUESTION
        core_in_judging.apply(SelectResponder("Боря"))
        assert core_in_judging.state.phase == Phase.JUDGING
        assert core_in_judging.state.current_responder == "Боря"

    def test_correct_second_attempt_returns_to_board(self, core_in_judging):
        core_in_judging.apply(Judge(False))         # Аня -100
        core_in_judging.apply(SelectResponder("Боря"))
        core_in_judging.apply(Judge(True))          # Боря +100 → BOARD
        assert core_in_judging.state.phase == Phase.BOARD
        assert core_in_judging.state.players["Аня"].score == -100
        assert core_in_judging.state.players["Боря"].score == 100
        assert core_in_judging.state.wrong_responders == set()

    def test_all_wrong_goes_to_answer_show(self, core_in_judging):
        core_in_judging.apply(Judge(False))         # Аня wrong
        core_in_judging.apply(SelectResponder("Боря"))
        core_in_judging.apply(Judge(False))         # Боря wrong → все
        assert core_in_judging.state.phase == Phase.ANSWER_SHOW
        assert core_in_judging.state.wrong_responders == {"Аня", "Боря"}
        assert core_in_judging.state.current_cell is not None

    def test_single_player_wrong_goes_to_answer_show(self):
        """Один игрок ошибается — сразу ANSWER_SHOW, без QUESTION."""
        core = GameCore(bank_loader(("Тема", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))                    # Аня -100 → ANSWER_SHOW
        assert core.state.phase == Phase.ANSWER_SHOW
        assert core.state.wrong_responders == {"Аня"}

    def test_wrong_responders_tracked_through_retries(self, core_in_judging):
        core_in_judging.apply(Judge(False))
        assert core_in_judging.state.wrong_responders == {"Аня"}
        core_in_judging.apply(SelectResponder("Боря"))
        core_in_judging.apply(Judge(False))
        assert core_in_judging.state.wrong_responders == {"Аня", "Боря"}


# ======================================================================
#  Пропуск вопроса
# ======================================================================

class TestSkipQuestion:

    def test_skip_goes_to_answer_show(self, core_in_question):
        core_in_question.apply(SkipQuestion())
        assert core_in_question.state.phase == Phase.ANSWER_SHOW
        assert core_in_question.state.current_cell is not None
        assert core_in_question.state.current_responder is None
        assert core_in_question.state.wrong_responders == set()

    def test_skip_outside_question_rejected(self, core_in_board):
        core_in_board.apply(SkipQuestion())
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_skip_in_judging_rejected(self, core_in_judging):
        core_in_judging.apply(SkipQuestion())
        assert core_in_judging.state.error is not None
        assert core_in_judging.state.phase == Phase.JUDGING

    def test_skip_does_not_change_scores(self, core_in_question):
        core_in_question.apply(SkipQuestion())
        for p in core_in_question.state.players.values():
            assert p.score == 0

    def test_skip_after_wrong_preserves_wrong_responders(self, core_in_judging):
        core_in_judging.apply(Judge(False))         # Аня wrong → QUESTION
        assert core_in_judging.state.wrong_responders == {"Аня"}
        core_in_judging.apply(SkipQuestion())       # → ANSWER_SHOW
        assert core_in_judging.state.phase == Phase.ANSWER_SHOW
        assert core_in_judging.state.wrong_responders == {"Аня"}


# ======================================================================
#  ANSWER_SHOW → BOARD / END
# ======================================================================

class TestContinueAfterAnswer:

    def test_continue_from_answer_show_returns_to_board(self, core_in_question):
        core_in_question.apply(SkipQuestion())
        core_in_question.apply(ContinueAfterAnswer())
        assert core_in_question.state.phase == Phase.BOARD
        assert core_in_question.state.current_cell is None
        assert core_in_question.state.current_responder is None
        assert core_in_question.state.wrong_responders == set()

    def test_continue_outside_answer_show_rejected(self, core_in_board):
        core_in_board.apply(ContinueAfterAnswer())
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_continue_in_question_rejected(self, core_in_question):
        core_in_question.apply(ContinueAfterAnswer())
        assert core_in_question.state.error is not None
        assert core_in_question.state.phase == Phase.QUESTION

    def test_continue_clears_wrong_responders(self, core_in_judging):
        core_in_judging.apply(Judge(False))         # Аня wrong
        core_in_judging.apply(SkipQuestion())       # → ANSWER_SHOW
        core_in_judging.apply(ContinueAfterAnswer())  # → BOARD
        assert core_in_judging.state.wrong_responders == set()


# ======================================================================
#  Фаза END
# ======================================================================

class TestEndPhase:

    def test_end_when_all_cells_used_after_correct(self):
        core = GameCore(bank_loader(("Тема", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.END

    def test_end_when_all_cells_used_after_answer_show(self):
        core = GameCore(bank_loader(("Тема", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))                    # → ANSWER_SHOW
        assert core.state.phase == Phase.ANSWER_SHOW
        core.apply(ContinueAfterAnswer())
        assert core.state.phase == Phase.END

    def test_not_end_when_cells_remain(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.phase == Phase.BOARD

    def test_commands_rejected_in_end(self):
        core = GameCore(bank_loader(("Тема", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.END

        for cmd in (
            SelectCell("Тема", 100),
            SelectResponder("Аня"),
            Judge(True),
            SkipQuestion(),
            ContinueAfterAnswer(),
            FinishGame(),
        ):
            core.apply(cmd)
            assert core.state.error is not None
            assert core.state.phase == Phase.END


# ======================================================================
#  Полные партии
# ======================================================================

class TestFullGame:

    def test_full_game_all_correct(self):
        core = GameCore(bank_loader(("Космос", [100, 200])))
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())

        core.apply(SelectCell("Космос", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))                     # +100

        core.apply(SelectCell("Космос", 200))
        core.apply(SelectResponder("Боря"))
        core.apply(Judge(True))                     # +200

        assert core.state.phase == Phase.END
        assert core.state.players["Аня"].score == 100
        assert core.state.players["Боря"].score == 200

    def test_full_game_with_wrong_and_skip(self):
        core = GameCore(bank_loader(("Космос", [100, 200, 300])))
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())

        # 100 → Аня, верно → +100
        core.apply(SelectCell("Космос", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))

        # 200 → Боря, неверно → -200 → QUESTION (Аня ещё может)
        core.apply(SelectCell("Космос", 200))
        core.apply(SelectResponder("Боря"))
        core.apply(Judge(False))
        assert core.state.phase == Phase.QUESTION
        assert core.state.wrong_responders == {"Боря"}

        # Аня пропускает вопрос → ANSWER_SHOW → BOARD
        core.apply(SkipQuestion())
        assert core.state.phase == Phase.ANSWER_SHOW
        core.apply(ContinueAfterAnswer())

        # 300 → Аня, верно → +300
        core.apply(SelectCell("Космос", 300))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))

        assert core.state.phase == Phase.END
        assert core.state.players["Аня"].score == 400
        assert core.state.players["Боря"].score == -200

    def test_full_game_with_retry_correct(self):
        core = GameCore(bank_loader(("Космос", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())

        core.apply(SelectCell("Космос", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))                    # Аня -100 → QUESTION
        core.apply(SelectResponder("Боря"))
        core.apply(Judge(True))                     # Боря +100 → END

        assert core.state.phase == Phase.END
        assert core.state.players["Аня"].score == -100
        assert core.state.players["Боря"].score == 100

    def test_all_cells_used_after_full_game(self):
        core = GameCore(bank_loader(("Космос", [100]), ("Лудка", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())

        for theme in ("Космос", "Лудка"):
            core.apply(SelectCell(theme, 100))
            core.apply(SelectResponder("Аня"))
            core.apply(Judge(True))

        assert core.state.phase == Phase.END
        assert all(c.used for t in core.state.themes for c in t.cells)
        assert core.state.players["Аня"].score == 200

    def test_same_player_can_win_multiple_cells(self, core_in_judging):
        core_in_judging.apply(Judge(True))          # Космос/100 → +100
        core_in_judging.apply(SelectCell("Космос", 200))
        core_in_judging.apply(SelectResponder("Аня"))
        core_in_judging.apply(Judge(True))          # Космос/200 → +200
        assert core_in_judging.state.players["Аня"].score == 300
        assert core_in_judging.state.players["Боря"].score == 0


# ======================================================================
#  Изоляция
# ======================================================================

class TestStateIsolation:

    def test_used_flag_does_not_leak_into_bank(self, load_bank):
        core = GameCore(load_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))

        fresh = load_bank()
        for t in fresh:
            for c in t.cells:
                assert c.used is False

    def test_two_cores_are_independent(self, load_bank):
        c1 = GameCore(load_bank)
        c2 = GameCore(load_bank)

        c1.apply(AddPlayer("Аня"))
        c2.apply(AddPlayer("Боря"))

        assert "Аня" in c1.state.players and "Аня" not in c2.state.players
        assert "Боря" in c2.state.players and "Боря" not in c1.state.players


# ======================================================================
#  Защитные проверки в _judge
# ======================================================================

class TestJudgeGuards:

    def test_judge_with_none_cell_raises_core_error(self, core_in_judging):
        core_in_judging.state.current_cell = None
        state = core_in_judging.apply(Judge(True))
        assert state.error is not None
        assert state.phase == Phase.JUDGING

    def test_judge_with_none_responder_raises_core_error(self, core_in_judging):
        core_in_judging.state.current_responder = None
        state = core_in_judging.apply(Judge(True))
        assert state.error is not None
        assert state.phase == Phase.JUDGING

    def test_judge_with_missing_player_raises_core_error(self, core_in_judging):
        core_in_judging.state.players.pop("Аня")
        state = core_in_judging.apply(Judge(True))
        assert state.error is not None
        assert state.phase == Phase.JUDGING


# ======================================================================
#  Прочее
# ======================================================================

class TestMisc:

    def test_core_error_is_exception(self):
        with pytest.raises(CoreError):
            raise CoreError("тест")

    def test_initial_state_is_setup(self, core):
        assert core.state.phase == Phase.SETUP
        assert core.state.players == {}
        assert core.state.themes == []
        assert core.state.error is None
        assert core.state.wrong_responders == set()

    def test_core_constructor_does_not_call_load_bank(self):
        called = []

        def spy(path=None):
            called.append(True)
            return make_bank(("Тема", [100]))

        GameCore(spy)
        assert called == []

    def test_load_bank_called_once_per_start(self):
        called = []

        def spy(path=None):
            called.append(True)
            return make_bank(("Тема", [100]))

        core = GameCore(spy)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        assert len(called) == 1

# ======================================================================
#  Кот в мешке
# ======================================================================

class TestCatInBag:

    def _core_with_cat(self, theme="Космос", values=(100, 200),
                       cat_values=(200,)):
        """Ядро с банком, где указанная стоимость — кот в мешке."""
        return GameCore(bank_loader(
            (theme, list(values), set(cat_values))
        ))

    def test_select_cat_cell_goes_to_cat_select_phase(self):
        core = self._core_with_cat()
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))          # кот в мешке
        assert core.state.phase == Phase.CAT_SELECT
        cell = core.state.current_cell
        assert cell is not None
        assert cell.value == 200
        assert cell.cat_in_bag is True
        assert core.state.current_responder is None
        assert core.state.wrong_responders == set()

    def test_select_normal_cell_goes_to_question_phase(self):
        core = self._core_with_cat()
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 100))          # обычная
        assert core.state.phase == Phase.QUESTION

    def test_skip_not_allowed_in_cat_select(self):
        core = self._core_with_cat()
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))          # → CAT_SELECT
        core.apply(SkipQuestion())
        assert core.state.error is not None
        assert core.state.phase == Phase.CAT_SELECT    # осталась там же

    def test_select_cell_not_allowed_in_cat_select(self):
        core = self._core_with_cat()
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))
        core.apply(SelectCell("Космос", 100))          # попытка выбрать ещё
        assert core.state.error is not None
        assert core.state.phase == Phase.CAT_SELECT

    def test_select_responder_in_cat_select_goes_to_judging(self):
        core = self._core_with_cat()
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))          # → CAT_SELECT
        core.apply(SelectResponder("Боря"))            # назначаем жертву
        assert core.state.phase == Phase.JUDGING
        assert core.state.current_responder == "Боря"

    def test_unknown_responder_in_cat_select_rejected(self):
        core = self._core_with_cat()
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))
        core.apply(SelectResponder("Вася"))
        assert core.state.error is not None
        assert core.state.phase == Phase.CAT_SELECT

    def test_correct_answer_in_cat_bag_adds_points_and_returns_to_board(self):
        core = self._core_with_cat(values=(100, 200, 300), cat_values=(200,))
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))
        core.apply(SelectResponder("Боря"))
        core.apply(Judge(True))                        # Боря +200
        assert core.state.phase == Phase.BOARD
        assert core.state.players["Боря"].score == 200
        assert core.state.players["Аня"].score == 0
        assert core.state.current_cell is None
        assert core.state.wrong_responders == set()

    def test_wrong_answer_in_cat_bag_subtracts_points_and_returns_to_board(self):
        """В отличие от обычного вопроса — сразу BOARD, без QUESTION для
        остальных игроков."""
        core = self._core_with_cat(values=(100, 200, 300), cat_values=(200,))
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))                       # Аня -200
        assert core.state.phase == Phase.BOARD         # НЕ QUESTION
        assert core.state.players["Аня"].score == -200
        assert core.state.players["Боря"].score == 0
        assert core.state.wrong_responders == set()

    def test_cat_in_bag_last_cell_goes_to_end(self):
        core = GameCore(bank_loader(("Тема", [100], {100})))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        assert core.state.phase == Phase.CAT_SELECT
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.END

    def test_cat_in_bag_wrong_on_last_cell_also_goes_to_end(self):
        core = GameCore(bank_loader(("Тема", [100], {100})))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))
        assert core.state.phase == Phase.END
        assert core.state.players["Аня"].score == -100

    def test_cat_in_bag_responder_can_be_any_player(self):
        """В CAT_SELECT игрок не может быть «уже отвечавшим» — все доступны."""
        core = self._core_with_cat()
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(AddPlayer("Вася"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 200))
        core.apply(SelectResponder("Вася"))
        assert core.state.phase == Phase.JUDGING
        assert core.state.current_responder == "Вася"

    def test_after_cat_in_bag_normal_questions_unchanged(self):
        """После кота в мешке обычная механика остаётся обычной."""
        core = self._core_with_cat(values=(100, 200, 300), cat_values=(100,))
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())

        # кот в мешке 100 → Боря отвечает неверно → -100 → BOARD
        core.apply(SelectCell("Космос", 100))
        core.apply(SelectResponder("Боря"))
        core.apply(Judge(False))
        assert core.state.phase == Phase.BOARD
        assert core.state.players["Боря"].score == -100

        # обычный 200 → Аня неверно → -200 → QUESTION (Боря может)
        core.apply(SelectCell("Космос", 200))
        assert core.state.phase == Phase.QUESTION
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))
        assert core.state.phase == Phase.QUESTION
        assert core.state.wrong_responders == {"Аня"}


# ======================================================================
#  Ручное начисление очков (AdjustScore)
# ======================================================================

class TestAdjustScore:

    def test_adjust_adds_points(self, core_in_board):
        core_in_board.apply(AdjustScore("Аня", 500))
        assert core_in_board.state.players["Аня"].score == 500
        assert core_in_board.state.phase == Phase.BOARD       # фаза не меняется

    def test_adjust_subtracts_points(self, core_in_board):
        core_in_board.apply(AdjustScore("Аня", -300))
        assert core_in_board.state.players["Аня"].score == -300

    def test_adjust_does_not_change_other_players(self, core_in_board):
        core_in_board.apply(AdjustScore("Аня", 500))
        assert core_in_board.state.players["Боря"].score == 0

    def test_adjust_unknown_player_rejected(self, core_in_board):
        core_in_board.apply(AdjustScore("Вася", 100))
        assert core_in_board.state.error is not None
        assert "нет" in core_in_board.state.error.lower()
        # состояние не изменилось
        assert core_in_board.state.phase == Phase.BOARD

    def test_adjust_zero_rejected(self, core_in_board):
        core_in_board.apply(AdjustScore("Аня", 0))
        assert core_in_board.state.error is not None
        assert core_in_board.state.players["Аня"].score == 0

    def test_adjust_not_allowed_in_setup(self, core_with_players):
        core_with_players.apply(AdjustScore("Аня", 100))
        assert core_with_players.state.error is not None
        assert core_with_players.state.phase == Phase.SETUP
        assert core_with_players.state.players["Аня"].score == 0

    def test_adjust_not_allowed_in_question(self, core_in_question):
        core_in_question.apply(AdjustScore("Аня", 100))
        assert core_in_question.state.error is not None
        assert core_in_question.state.phase == Phase.QUESTION

    def test_adjust_not_allowed_in_judging(self, core_in_judging):
        core_in_judging.apply(AdjustScore("Аня", 100))
        assert core_in_judging.state.error is not None
        assert core_in_judging.state.phase == Phase.JUDGING

    def test_adjust_not_allowed_in_answer_show(self, core_in_question):
        core_in_question.apply(SkipQuestion())
        assert core_in_question.state.phase == Phase.ANSWER_SHOW
        core_in_question.apply(AdjustScore("Аня", 100))
        assert core_in_question.state.error is not None
        assert core_in_question.state.phase == Phase.ANSWER_SHOW

    def test_adjust_not_allowed_in_end(self):
        core = GameCore(bank_loader(("Тема", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.END

        core.apply(AdjustScore("Аня", 100))
        assert core.state.error is not None
        assert core.state.phase == Phase.END

    def test_multiple_adjustments_accumulate(self, core_in_board):
        core_in_board.apply(AdjustScore("Аня", 100))
        core_in_board.apply(AdjustScore("Аня", 200))
        core_in_board.apply(AdjustScore("Аня", -50))
        assert core_in_board.state.players["Аня"].score == 250

    def test_adjust_preserves_question_points(self, core_in_board):
        """Ручное начисление не мешает обычной игре: очки суммируются."""
        core_in_board.apply(AdjustScore("Аня", 1000))     # ручное +1000
        core_in_board.apply(SelectCell("Космос", 100))
        core_in_board.apply(SelectResponder("Аня"))
        core_in_board.apply(Judge(True))                  # обычный +100

        assert core_in_board.state.players["Аня"].score == 1100


# ======================================================================
#  Модификаторы
# ======================================================================

class TestModifiers:

    def _core_with(self, modifier_dict):
        """Один игрок, одна ячейка с модификатором."""
        return GameCore(bank_loader(
            ("Тема", [100], {100: modifier_dict})
        ))

    def test_select_modifier_cell_goes_to_question(self):
        core = self._core_with({"type": "plus_points", "amount": 1000})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        assert core.state.phase == Phase.QUESTION
        cell = core.state.current_cell
        assert cell is not None                        # ← сужение
        assert cell.modifier is not None

    def test_skip_not_allowed_for_modifier(self):
        core = self._core_with({"type": "plus_to_minus"})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SkipQuestion())
        assert core.state.error is not None
        assert core.state.phase == Phase.QUESTION

    def test_plus_to_minus(self):
        core = self._core_with({"type": "plus_to_minus"})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(AdjustScore("Аня", 500))          # сначала +500
        # переходим в BOARD и выбираем модификатор
        # (но AdjustScore работает только в BOARD — можно звать до SelectCell)
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.players["Аня"].score == -500
        assert core.state.phase == Phase.END          # последняя ячейка

    def test_plus_points(self):
        core = self._core_with({"type": "plus_points", "amount": 1000})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.players["Аня"].score == 1000
        assert core.state.phase == Phase.END
        assert core.state.info is not None

    def test_minus_points(self):
        core = self._core_with({"type": "minus_points", "amount": 777})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.players["Аня"].score == -777

    def test_steal_requires_target(self):
        core = self._core_with({"type": "steal_points", "amount": 321})
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.phase == Phase.MODIFIER_TARGET
        assert core.state.players["Аня"].score == 0  # ещё не применилось
        assert core.state.players["Боря"].score == 0

    def test_steal_transfers_points(self):
        core = self._core_with({"type": "steal_points", "amount": 321})
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(SelectModifierTarget("Боря"))
        assert core.state.players["Аня"].score == 321
        assert core.state.players["Боря"].score == -321
        assert core.state.phase == Phase.END

    def test_steal_cannot_target_self(self):
        core = self._core_with({"type": "steal_points", "amount": 321})
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(SelectModifierTarget("Аня"))
        assert core.state.error is not None
        assert core.state.phase == Phase.MODIFIER_TARGET

    def test_give_transfers_points(self):
        core = self._core_with({"type": "give_points", "amount": 200})
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(SelectModifierTarget("Боря"))
        assert core.state.players["Аня"].score == -200
        assert core.state.players["Боря"].score == 200

    def test_manual_modifier_leaves_scores(self):
        core = self._core_with({"type": "manual"})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.players["Аня"].score == 0
        assert core.state.phase == Phase.END
        assert core.state.info is not None
        assert "Модификатор" in core.state.info

    def test_unknown_modifier_type_becomes_core_error(self):
        core = self._core_with({"type": "nonexistent"})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.error is not None
        # ошибка — но state остаётся в QUESTION (модификатор не применён)
        assert core.state.phase == Phase.QUESTION

    def test_modifier_does_not_allow_skip_after_wrong_context(self):
        """Проверка: ошибка в соседнем вопросе не должна влиять на модификатор."""
        # модификатор на 100, обычный вопрос на 200
        core = GameCore(bank_loader(
            ("Тема", [100, 200], {100: {"type": "plus_points", "amount": 100}})
        ))
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())

        # сначала обычный вопрос с ошибкой
        core.apply(SelectCell("Тема", 200))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))                       # Аня -200 → QUESTION
        core.apply(SkipQuestion())                     # → ANSWER_SHOW
        core.apply(ContinueAfterAnswer())              # → BOARD

        # теперь модификатор
        core.apply(SelectCell("Тема", 100))
        assert core.state.phase == Phase.QUESTION
        assert core.state.wrong_responders == set()
        core.apply(SelectResponder("Аня"))
        assert core.state.players["Аня"].score == -100  # -200 + 100

# ======================================================================
#  Кот в мешке + модификатор одновременно
# ======================================================================

class TestCatWithModifier:

    def _core(self, modifier, cat=True):
        """Один игрок, одна ячейка с cat_in_bag и модификатором."""
        return GameCore(bank_loader((
            "Тема", [100],
            {
                'cat_values': {100} if cat else set(),
                'modifiers': {100: modifier},
            },
        )))

    def test_cat_and_modifier_goes_to_cat_select(self):
        """При cat_in_bag=True + modifier фаза — CAT_SELECT, а не QUESTION."""
        core = self._core({"type": "plus_points", "amount": 500})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        assert core.state.phase == Phase.CAT_SELECT

    def test_cat_and_modifier_no_skip(self):
        """Пропустить кота с модификатором нельзя."""
        core = self._core({"type": "plus_points", "amount": 500})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SkipQuestion())
        assert core.state.error is not None
        assert core.state.phase == Phase.CAT_SELECT

    def test_cat_and_modifier_applies_after_responder(self):
        """Выбрали отвечающего в CAT_SELECT → модификатор применился сразу."""
        core = self._core({"type": "plus_points", "amount": 500})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        # Никакой фазы JUDGING — сразу BOARD/END и модификатор применён
        assert core.state.phase == Phase.END     # одна ячейка в банке
        assert core.state.players["Аня"].score == 500
        assert core.state.info is not None

    def test_cat_and_modifier_with_target(self):
        """steal_points под котом: сначала отвечающий, потом цель."""
        core = self._core({"type": "steal_points", "amount": 321})
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        assert core.state.phase == Phase.CAT_SELECT
        core.apply(SelectResponder("Аня"))
        assert core.state.phase == Phase.MODIFIER_TARGET
        core.apply(SelectModifierTarget("Боря"))
        assert core.state.phase == Phase.END
        assert core.state.players["Аня"].score == 321
        assert core.state.players["Боря"].score == -321

    def test_cat_and_modifier_no_question_shown(self):
        """В фазе CAT_SELECT с модификатором текст вопроса не показывается —
        игроки не знают, что в мешке."""
        core = self._core({"type": "plus_to_minus"})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        # current_cell есть, но фаза CAT_SELECT — визуализатор покажет
        # только «КОТ В МЕШКЕ», без cell.question
        assert core.state.phase == Phase.CAT_SELECT
        assert core.state.current_cell is not None
        assert core.state.current_cell.modifier is not None

    def test_cat_and_modifier_wrong_not_applied_before_responder(self):
        """До выбора отвечающего счёт не меняется."""
        core = self._core({"type": "plus_to_minus"})
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(AdjustScore("Аня", 400))
        core.apply(SelectCell("Тема", 100))
        assert core.state.phase == Phase.CAT_SELECT
        assert core.state.players["Аня"].score == 400     # не инвертирован
        core.apply(SelectResponder("Аня"))
        assert core.state.players["Аня"].score == -400


# ======================================================================
#  Досрочное завершение игры (FinishGame)
# ======================================================================

class TestFinishGame:

    def test_finish_in_board_goes_to_end(self, core_in_board):
        core_in_board.apply(FinishGame())
        assert core_in_board.state.phase == Phase.END
        assert core_in_board.state.current_cell is None
        assert core_in_board.state.current_responder is None
        assert core_in_board.state.wrong_responders == set()
        assert core_in_board.state.info is not None
        assert "завершен" in core_in_board.state.info.lower()

    def test_finish_preserves_scores(self, core_in_board):
        """Счёт игроков сохраняется как есть — определяет победителя."""
        core_in_board.apply(AdjustScore("Аня", 500))
        core_in_board.apply(AdjustScore("Боря", -200))
        core_in_board.apply(FinishGame())
        assert core_in_board.state.players["Аня"].score == 500
        assert core_in_board.state.players["Боря"].score == -200

    def test_finish_does_not_mark_cells_as_used(self, core_in_board):
        """Неиспользованные ячейки остаются неиспользованными —
        игра остановлена, а не «сыграна до конца»."""
        core_in_board.apply(FinishGame())
        for t in core_in_board.state.themes:
            for c in t.cells:
                assert c.used is False

    def test_finish_after_some_questions_played(self, core_in_board):
        """Сыграли один вопрос — потом завершили игру."""
        core_in_board.apply(SelectCell("Космос", 100))
        core_in_board.apply(SelectResponder("Аня"))
        core_in_board.apply(Judge(True))              # → BOARD, Аня +100
        assert core_in_board.state.phase == Phase.BOARD

        core_in_board.apply(FinishGame())
        assert core_in_board.state.phase == Phase.END
        assert core_in_board.state.players["Аня"].score == 100
        # использованная ячейка осталась used=True, остальные — False
        cosmos = next(t for t in core_in_board.state.themes
                      if t.name == "Космос")
        cell_100 = next(c for c in cosmos.cells if c.value == 100)
        cell_200 = next(c for c in cosmos.cells if c.value == 200)
        assert cell_100.used is True
        assert cell_200.used is False

    def test_finish_not_allowed_in_setup(self, core_with_players):
        core_with_players.apply(FinishGame())
        assert core_with_players.state.error is not None
        assert core_with_players.state.phase == Phase.SETUP

    def test_finish_not_allowed_in_question(self, core_in_question):
        core_in_question.apply(FinishGame())
        assert core_in_question.state.error is not None
        assert core_in_question.state.phase == Phase.QUESTION

    def test_finish_not_allowed_in_judging(self, core_in_judging):
        core_in_judging.apply(FinishGame())
        assert core_in_judging.state.error is not None
        assert core_in_judging.state.phase == Phase.JUDGING

    def test_finish_not_allowed_in_end(self):
        core = GameCore(bank_loader(("Тема", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.END

        core.apply(FinishGame())
        assert core.state.error is not None
        assert core.state.phase == Phase.END

    def test_commands_rejected_after_finish(self, core_in_board):
        """После FinishGame — фаза END, все команды отклоняются."""
        core_in_board.apply(FinishGame())
        assert core_in_board.state.phase == Phase.END

        for cmd in (
            SelectCell("Космос", 100),
            SelectResponder("Аня"),
            Judge(True),
            SkipQuestion(),
            ContinueAfterAnswer(),
            AdjustScore("Аня", 100),
        ):
            core_in_board.apply(cmd)
            assert core_in_board.state.error is not None
            assert core_in_board.state.phase == Phase.END


# ======================================================================
#  Сохранение и загрузка игры
# ======================================================================

class TestSaveLoad:

    def test_save_in_board_creates_file(self, core_in_board, tmp_path):
        save_file = tmp_path / "save.json"
        core_in_board.apply(SaveGame(str(save_file)))
        assert save_file.exists()
        assert core_in_board.state.phase == Phase.BOARD
        assert core_in_board.state.info is not None
        assert "сохранена" in core_in_board.state.info.lower()

    def test_save_not_allowed_in_setup(self, core_with_players, tmp_path):
        save_file = tmp_path / "save.json"
        core_with_players.apply(SaveGame(str(save_file)))
        assert core_with_players.state.error is not None
        assert not save_file.exists()
        assert core_with_players.state.phase == Phase.SETUP

    def test_save_not_allowed_in_question(self, core_in_question, tmp_path):
        save_file = tmp_path / "save.json"
        core_in_question.apply(SaveGame(str(save_file)))
        assert core_in_question.state.error is not None
        assert not save_file.exists()

    def test_save_not_allowed_in_judging(self, core_in_judging, tmp_path):
        save_file = tmp_path / "save.json"
        core_in_judging.apply(SaveGame(str(save_file)))
        assert core_in_judging.state.error is not None
        assert not save_file.exists()

    def test_load_restores_state(self, core_in_board, tmp_path):
        save_file = tmp_path / "save.json"
        core_in_board.apply(AdjustScore("Аня", 500))
        core_in_board.apply(SaveGame(str(save_file)))

        new_core = GameCore(bank_loader(("Пустая", [100])))
        new_core.apply(LoadGame(str(save_file)))

        assert new_core.state.phase == Phase.BOARD
        assert new_core.state.players["Аня"].score == 500
        assert new_core.state.players["Боря"].score == 0
        assert len(new_core.state.themes) == 2  # Космос и Лудка

    def test_load_preserves_used_cells(self, core_in_board, tmp_path):
        core_in_board.apply(SelectCell("Космос", 100))
        core_in_board.apply(SelectResponder("Аня"))
        core_in_board.apply(Judge(True))

        save_file = tmp_path / "save.json"
        core_in_board.apply(SaveGame(str(save_file)))

        new_core = GameCore(bank_loader(("Пустая", [100])))
        new_core.apply(LoadGame(str(save_file)))

        cosmos = next(t for t in new_core.state.themes if t.name == "Космос")
        cell_100 = next(c for c in cosmos.cells if c.value == 100)
        cell_200 = next(c for c in cosmos.cells if c.value == 200)
        assert cell_100.used is True
        assert cell_200.used is False

    def test_load_preserves_modifiers_and_cat(self, tmp_path):
        core = GameCore(bank_loader(
            ("Тема", [100, 200], {
                'cat_values': {200},
                'modifiers': {100: {"type": "plus_points", "amount": 500}},
            })
        ))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())

        save_file = tmp_path / "save.json"
        core.apply(SaveGame(str(save_file)))

        new_core = GameCore(bank_loader(("Пустая", [100])))
        new_core.apply(LoadGame(str(save_file)))

        theme = new_core.state.themes[0]
        c100 = next(c for c in theme.cells if c.value == 100)
        c200 = next(c for c in theme.cells if c.value == 200)
        assert c100.modifier == {"type": "plus_points", "amount": 500}
        assert c200.cat_in_bag is True

    def test_load_preserves_image_paths(self, tmp_path):
        core = GameCore(bank_loader(("Тема", [100])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.state.themes[0].cells[0].image = "/abs/path/pic.png"

        save_file = tmp_path / "save.json"
        core.apply(SaveGame(str(save_file)))

        new_core = GameCore(bank_loader(("Пустая", [100])))
        new_core.apply(LoadGame(str(save_file)))
        assert new_core.state.themes[0].cells[0].image == "/abs/path/pic.png"

    def test_load_not_allowed_in_board(self, core_in_board, tmp_path):
        save_file = tmp_path / "save.json"
        core_in_board.apply(LoadGame(str(save_file)))
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_load_missing_file_becomes_core_error(self, core_with_players, tmp_path):
        core_with_players.apply(LoadGame(str(tmp_path / "nonexistent.json")))
        assert core_with_players.state.error is not None
        assert core_with_players.state.phase == Phase.SETUP

    def test_load_corrupt_json_becomes_core_error(self, core_with_players, tmp_path):
        save_file = tmp_path / "bad.json"
        save_file.write_text("{not valid json", encoding="utf-8")
        core_with_players.apply(LoadGame(str(save_file)))
        assert core_with_players.state.error is not None
        assert core_with_players.state.phase == Phase.SETUP

    def test_load_invalid_phase_rejected(self, core_with_players, tmp_path):
        import json
        save_file = tmp_path / "bad_phase.json"
        save_file.write_text(json.dumps({
            "version": 1,
            "phase": "NONEXISTENT",
            "players": [{"name": "Аня", "score": 0}],
            "themes": [{"name": "Т", "cells": [
                {"theme": "Т", "value": 100, "question": "", "answer": "",
                 "used": False, "cat_in_bag": False, "modifier": None, "image": None}
            ]}],
        }), encoding="utf-8")
        core_with_players.apply(LoadGame(str(save_file)))
        assert core_with_players.state.error is not None
        assert core_with_players.state.phase == Phase.SETUP

    def test_load_setup_phase_rejected(self, core_with_players, tmp_path):
        import json
        save_file = tmp_path / "setup_phase.json"
        save_file.write_text(json.dumps({
            "version": 1,
            "phase": "SETUP",
            "players": [{"name": "Аня", "score": 0}],
            "themes": [{"name": "Т", "cells": [
                {"theme": "Т", "value": 100, "question": "", "answer": "",
                 "used": False, "cat_in_bag": False, "modifier": None, "image": None}
            ]}],
        }), encoding="utf-8")
        core_with_players.apply(LoadGame(str(save_file)))
        assert core_with_players.state.error is not None
        assert core_with_players.state.phase == Phase.SETUP


# ======================================================================
#  reveal_answers=True (шоу-режим)
# ======================================================================

class TestRevealAnswers:
    """Проверка нового поведения при reveal_answers=True."""

    def _core(self, *themes):
        return GameCore(bank_loader(*themes), reveal_answers=True)

    def test_correct_answer_goes_to_answer_show(self):
        core = self._core(("Тема", [100, 200]))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.ANSWER_SHOW
        assert core.state.current_cell is not None
        assert core.state.current_responder == "Аня"
        assert core.state.players["Аня"].score == 100

        core.apply(ContinueAfterAnswer())
        assert core.state.phase == Phase.BOARD
        assert core.state.current_cell is None
        assert core.state.current_responder is None

    def test_cat_correct_goes_to_answer_show(self):
        core = self._core(("Тема", [100], {100}))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.ANSWER_SHOW
        assert core.state.current_responder == "Аня"
        assert core.state.players["Аня"].score == 100

    def test_cat_wrong_goes_to_answer_show(self):
        core = self._core(("Тема", [100], {100}))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))
        assert core.state.phase == Phase.ANSWER_SHOW
        assert core.state.wrong_responders == {"Аня"}
        assert core.state.current_responder is None
        assert core.state.players["Аня"].score == -100

    def test_modifier_goes_to_answer_show(self):
        core = self._core(("Тема", [100], {100: {"type": "plus_points", "amount": 500}}))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.phase == Phase.ANSWER_SHOW
        assert core.state.players["Аня"].score == 500
        assert core.state.current_cell is not None
        assert core.state.current_responder is None

    def test_modifier_with_target_goes_to_answer_show(self):
        core = self._core(
            ("Тема", [100], {100: {"type": "steal_points", "amount": 321}})
        )
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        assert core.state.phase == Phase.MODIFIER_TARGET
        core.apply(SelectModifierTarget("Боря"))
        assert core.state.phase == Phase.ANSWER_SHOW
        assert core.state.players["Аня"].score == 321
        assert core.state.players["Боря"].score == -321

    def test_all_wrong_still_goes_to_answer_show(self):
        """All-wrong идёт в ANSWER_SHOW независимо от флага."""
        core = self._core(("Тема", [100]))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(False))
        assert core.state.phase == Phase.ANSWER_SHOW
        assert core.state.wrong_responders == {"Аня"}

    def test_skip_still_goes_to_answer_show(self):
        core = self._core(("Тема", [100]))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SkipQuestion())
        assert core.state.phase == Phase.ANSWER_SHOW

    def test_default_reveal_false_keeps_old_flow(self):
        """Без флага поведение как раньше (совместимость gui/cli)."""
        core = GameCore(bank_loader(("Тема", [100, 200])))
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.BOARD   # без ANSWER_SHOW