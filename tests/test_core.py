"""Юнит-тесты для core.py.

Ядро — самая важная часть проекта: именно здесь живут правила игры.
Поэтому тесты покрывают:
  - каждую фазу (SETUP, BOARD, QUESTION, JUDGING, END)
  - каждую команду во всех фазах (happy path + неверная фаза)
  - валидацию (CoreError → state.error)
  - полный ход партии
  - ошибки загрузки банка
  - граничные случаи (последняя ячейка, отрицательный счёт и т. п.)

Тесты НЕ требуют ни UI, ни файлов на диске — банк подсовывается
функцией-заглушкой. Это и есть главный смысл архитектуры:
ядро можно тестировать без единой строчки представления.
"""
from __future__ import annotations

import pytest

from commands import (
    AddPlayer,
    Judge,
    SelectCell,
    SelectResponder,
    StartGame,
)
from core import CoreError, GameCore
from state import Cell, Phase, Theme


# ==================================================================
#  Фикстуры
# ==================================================================

def make_bank(*themes) -> list[Theme]:
    """Фабрика банка. Каждая тема — (name, [values])."""
    result = []
    for name, values in themes:
        cells = [Cell(theme=name, value=v, question=f"Q{v}", answer=f"A{v}")
                 for v in values]
        result.append(Theme(name=name, cells=cells))
    return result


@pytest.fixture
def load_bank():
    """Банк из двух тем: Космос (100, 200, 300) и Лудка (100)."""
    def _load():
        return make_bank(
            ("Космос", [100, 200, 300]),
            ("Лудка", [100]),
        )
    return _load


@pytest.fixture
def core(load_bank):
    """Свежее ядро с банком из фикстуры."""
    return GameCore(load_bank)


@pytest.fixture
def core_with_players(core):
    """Ядро в фазе SETUP с двумя игроками."""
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


# ==================================================================
#  Базовая механика: apply возвращает state
# ==================================================================

class TestApplyContract:

    def test_apply_returns_state(self, core):
        state = core.apply(AddPlayer("Аня"))
        assert state is core.state

    def test_unknown_command_sets_error(self, core):
        class Weird:  # не из commands.py
            pass

        state = core.apply(Weird())
        assert state.error is not None
        assert "Неизвестная команда" in state.error

    def test_error_cleared_on_success(self, core):
        # сначала ошибка
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Аня"))   # дубликат → ошибка
        assert core.state.error is not None

        # следующая команда успешна — ошибка стирается
        core.apply(AddPlayer("Боря"))
        assert core.state.error is None

    def test_error_does_not_break_phase(self, core):
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())        # теперь BOARD
        # попытка добавить игрока в BOARD → ошибка, но фаза остаётся BOARD
        core.apply(AddPlayer("Боря"))
        assert core.state.error is not None
        assert core.state.phase == Phase.BOARD


# ==================================================================
#  Фаза SETUP: add_player
# ==================================================================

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


# ==================================================================
#  Фаза SETUP → BOARD: start_game
# ==================================================================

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
        """Свежий банк → все ячейки used=False."""
        core_with_players.apply(StartGame())
        for t in core_with_players.state.themes:
            for c in t.cells:
                assert c.used is False


# ==================================================================
#  start_game: ошибки загрузки банка
# ==================================================================

class TestStartGameBankErrors:

    def test_bank_exception_becomes_core_error(self):
        def broken_bank():
            raise ValueError("битый JSON")

        core = GameCore(broken_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())

        assert core.state.error is not None
        assert "битый JSON" in core.state.error
        # фаза не изменилась
        assert core.state.phase == Phase.SETUP

    def test_empty_bank_rejected(self):
        core = GameCore(lambda: [])
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        assert core.state.error is not None
        assert "пуст" in core.state.error
        assert core.state.phase == Phase.SETUP

    def test_missing_file_becomes_core_error(self):
        """load_bank сам бросает FileNotFoundError — ядро ловит и оборачивает."""
        def missing_bank():
            raise FileNotFoundError("data/bank.json")

        core = GameCore(missing_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        assert core.state.error is not None
        assert core.state.phase == Phase.SETUP


# ==================================================================
#  Фаза BOARD: select_cell
# ==================================================================

class TestSelectCell:

    def test_select_existing_cell(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 100))
        assert core_in_board.state.phase == Phase.QUESTION
        assert core_in_board.state.current_cell is not None
        assert core_in_board.state.current_cell.value == 100
        assert core_in_board.state.current_cell.theme == "Космос"

    def test_cell_marked_as_used(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 200))
        cell = core_in_board.state.current_cell
        assert cell.used is True

    def test_select_missing_theme_rejected(self, core_in_board):
        core_in_board.apply(SelectCell("Нет такой", 100))
        assert core_in_board.state.error is not None
        assert core_in_board.state.phase == Phase.BOARD

    def test_select_missing_value_rejected(self, core_in_board):
        core_in_board.apply(SelectCell("Космос", 999))
        assert core_in_board.state.error is not None

    def test_select_used_cell_rejected(self, core_in_board):
        # сыграли 100
        core_in_board.apply(SelectCell("Космос", 100))
        core_in_board.apply(SelectResponder("Аня"))
        core_in_board.apply(Judge(True))
        # пытаемся сыграть ту же ячейку ещё раз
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


# ==================================================================
#  Фаза QUESTION: select_responder
# ==================================================================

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


# ==================================================================
#  Фаза JUDGING: judge
# ==================================================================

class TestJudge:

    def test_correct_answer_adds_points(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.players["Аня"].score == 100

    def test_wrong_answer_subtracts_points(self, core_in_judging):
        core_in_judging.apply(Judge(False))
        assert core_in_judging.state.players["Аня"].score == -100

    def test_after_judge_state_returns_to_board(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.phase == Phase.BOARD
        assert core_in_judging.state.current_cell is None
        assert core_in_judging.state.current_responder is None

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

    def test_double_judge_does_not_double_score(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        # фаза уже BOARD, повторный Judge → ошибка, счёт не меняется
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.players["Аня"].score == 100


# ==================================================================
#  Фаза END: последняя ячейка
# ==================================================================

class TestEndPhase:

    def test_end_when_all_cells_used(self):
        """Банк из одной ячейки → после её судейства сразу END."""
        def tiny_bank():
            return make_bank(("Тема", [100]))

        core = GameCore(tiny_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))

        assert core.state.phase == Phase.END

    def test_not_end_when_cells_remain(self, core_in_judging):
        core_in_judging.apply(Judge(True))
        assert core_in_judging.state.phase == Phase.BOARD  # остались 200, 300, Лудка/100

    def test_commands_rejected_in_end(self):
        def tiny_bank():
            return make_bank(("Тема", [100]))

        core = GameCore(tiny_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Тема", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))
        assert core.state.phase == Phase.END

        # в END ни одна команда не принимается
        for cmd in (SelectCell("Тема", 100), SelectResponder("Аня"), Judge(True)):
            core.apply(cmd)
            assert core.state.error is not None
            assert core.state.phase == Phase.END


# ==================================================================
#  Полный ход партии
# ==================================================================

class TestFullGame:

    def test_full_game_one_theme(self):
        """Сыграем весь банк из одной темы (3 ячейки)."""
        def bank():
            return make_bank(("Космос", [100, 200, 300]))

        core = GameCore(bank)
        core.apply(AddPlayer("Аня"))
        core.apply(AddPlayer("Боря"))
        core.apply(StartGame())

        # 100 → Аня, верно → +100
        core.apply(SelectCell("Космос", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))

        # 200 → Боря, неверно → -200
        core.apply(SelectCell("Космос", 200))
        core.apply(SelectResponder("Боря"))
        core.apply(Judge(False))

        # 300 → Аня, верно → +300
        core.apply(SelectCell("Космос", 300))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))

        assert core.state.phase == Phase.END
        assert core.state.players["Аня"].score == 400   # 100 + 300
        assert core.state.players["Боря"].score == -200

    def test_all_cells_used_after_full_game(self):
        def bank():
            return make_bank(("Космос", [100]), ("Лудка", [100]))

        core = GameCore(bank)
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
        """Один и тот же игрок отвечает на несколько вопросов подряд."""
        core_in_judging.apply(Judge(True))                       # Космос/100 → +100
        core_in_judging.apply(SelectCell("Космос", 200))
        core_in_judging.apply(SelectResponder("Аня"))
        core_in_judging.apply(Judge(True))                       # Космос/200 → +200

        assert core_in_judging.state.players["Аня"].score == 300
        assert core_in_judging.state.players["Боря"].score == 0


# ==================================================================
#  Изоляция между партиями (важно для конвертера банка)
# ==================================================================

class TestStateIsolation:

    def test_used_flag_does_not_leak_into_bank(self, load_bank):
        """`used` живёт в state.Cell, но не должно влиять на новые загрузки."""
        core = GameCore(load_bank)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        core.apply(SelectCell("Космос", 100))
        core.apply(SelectResponder("Аня"))
        core.apply(Judge(True))

        # если load_bank возвращает новые объекты — свежая загрузка чистая
        fresh = load_bank()
        for t in fresh:
            for c in t.cells:
                assert c.used is False

    def test_two_cores_are_independent(self, load_bank):
        """Два экземпляра GameCore не делят состояние."""
        c1 = GameCore(load_bank)
        c2 = GameCore(load_bank)

        c1.apply(AddPlayer("Аня"))
        c2.apply(AddPlayer("Боря"))

        assert "Аня" in c1.state.players and "Аня" not in c2.state.players
        assert "Боря" in c2.state.players and "Боря" not in c1.state.players


# ==================================================================
#  Защитные проверки в _judge (см. правку в ответе про _judge)
# ==================================================================

class TestJudgeGuards:

    def test_judge_with_none_cell_raises_core_error_not_attribute_error(
        self, core_in_judging
    ):
        """Если состояние повреждено (current_cell=None в фазе JUDGING) —
        должно быть CoreError, а не AttributeError."""
        core_in_judging.state.current_cell = None
        state = core_in_judging.apply(Judge(True))
        # ошибка попала в state, а не вылетела исключением
        assert state.error is not None
        assert state.phase == Phase.JUDGING  # ничего не сломалось

    def test_judge_with_none_responder_raises_core_error(self, core_in_judging):
        core_in_judging.state.current_responder = None
        state = core_in_judging.apply(Judge(True))
        assert state.error is not None
        assert state.phase == Phase.JUDGING

    def test_judge_with_missing_player_raises_core_error(self, core_in_judging):
        """Если игрока удалили из state.players, но он «отвечает» — CoreError."""
        core_in_judging.state.players.pop("Аня")
        state = core_in_judging.apply(Judge(True))
        assert state.error is not None
        assert state.phase == Phase.JUDGING


# ==================================================================
#  Прочее
# ==================================================================

class TestMisc:

    def test_core_error_is_exception(self):
        """CoreError наследуется от Exception (нужно для except CoreError)."""
        with pytest.raises(CoreError):
            raise CoreError("тест")

    def test_initial_state_is_setup(self, core):
        assert core.state.phase == Phase.SETUP
        assert core.state.players == {}
        assert core.state.themes == []
        assert core.state.error is None

    def test_core_constructor_does_not_call_load_bank(self):
        """load_bank вызывается только в StartGame, не в __init__."""
        called = []

        def spy():
            called.append(True)
            return make_bank(("Тема", [100]))

        GameCore(spy)
        assert called == []   # ещё не звали

    def test_load_bank_called_once_per_start(self):
        called = []

        def spy():
            called.append(True)
            return make_bank(("Тема", [100]))

        core = GameCore(spy)
        core.apply(AddPlayer("Аня"))
        core.apply(StartGame())
        assert len(called) == 1