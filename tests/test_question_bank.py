"""Юнит-тесты для question_bank.py.

Покрываем:
  - I/O (save/load roundtrip, отсутствие файла, пустой банк)
  - запросы (get_theme, has_theme, get_cell)
  - мутации тем (add/rename/remove)
  - мутации вопросов (add/remove/edit)
  - валидацию (BankError на всех «плохих» входах)
  - сортировку по стоимости после add/edit
  - load_bank / to_state_themes (если реализованы)
"""
from __future__ import annotations

import json
import pytest

from question_bank import BankError, Cell, QuestionBank, Theme


# ==================================================================
#  Фикстуры
# ==================================================================

@pytest.fixture
def bank_path(tmp_path):
    """Путь к несуществующему файлу — банк стартует пустым."""
    return tmp_path / "bank.json"


@pytest.fixture
def bank(bank_path):
    """Пустой QuestionBank."""
    return QuestionBank(bank_path)


@pytest.fixture
def populated(bank):
    """Банк с двумя темами.

    add_theme создаёт ячейки с пустыми вопросами, поэтому заполняем
    их через edit_cell, а не add_cell.
    """
    bank.add_theme("Космос", [100, 200, 300])
    bank.edit_cell("Космос", 100,
                   new_question="Ближайшая звезда", new_answer="Солнце")
    bank.edit_cell("Космос", 200,
                   new_question="Первая собака в космосе", new_answer="Лайка")
    bank.edit_cell("Космос", 300,
                   new_question="Первый человек в космосе", new_answer="Гагарин")

    bank.add_theme("Лудка", [100])
    bank.edit_cell("Лудка", 100,
                   new_question="Угадай число от 1 до 10", new_answer="-")
    return bank


# ==================================================================
#  I/O
# ==================================================================

class TestIO:

    def test_load_creates_empty_bank_if_file_missing(self, bank_path):
        assert not bank_path.exists()
        b = QuestionBank(bank_path)
        assert b.themes == []
        # файл не обязан появиться при загрузке
        assert not bank_path.exists()

    def test_save_creates_parent_dirs(self, tmp_path):
        path = tmp_path / "nested" / "dir" / "bank.json"
        b = QuestionBank(path)
        b.add_theme("Космос", [100])
        b.save()
        assert path.exists()

    def test_save_writes_utf8_and_pretty(self, bank, bank_path):
        bank.add_theme("Космос", [100])
        bank.edit_cell("Космос", 100, new_question="Вопрос", new_answer="Ответ")
        bank.save()

        raw = bank_path.read_text(encoding="utf-8")
        # кириллица не экранируется
        assert "Космос" in raw
        assert "\\u" not in raw
        # отформатировано (indent=2 → переводы строк и отступы)
        assert "\n" in raw

    def test_save_load_roundtrip(self, bank, bank_path):
        bank.add_theme("Космос", [100, 200])
        bank.edit_cell("Космос", 100, new_question="Вопрос 1", new_answer="Ответ 1")
        bank.edit_cell("Космос", 200, new_question="Вопрос 2", new_answer="Ответ 2")
        bank.save()

        loaded = QuestionBank(bank_path)
        assert len(loaded.themes) == 1
        t = loaded.themes[0]
        assert t.name == "Космос"
        assert [(c.value, c.question, c.answer) for c in t.cells] == [
            (100, "Вопрос 1", "Ответ 1"),
            (200, "Вопрос 2", "Ответ 2"),
        ]

    def test_load_tolerates_missing_optional_fields(self, bank_path):
        """Старые/рукописные файлы без question/answer — не должны падать."""
        bank_path.write_text(json.dumps({
            "themes": [{
                "name": "Т",
                "cells": [{"value": 100}],
            }]
        }, ensure_ascii=False), encoding="utf-8")
        b = QuestionBank(bank_path)
        cell = b.themes[0].cells[0]
        assert cell.value == 100
        assert cell.question == ""
        assert cell.answer == ""


# ==================================================================
#  Запросы
# ==================================================================

class TestQueries:

    def test_has_theme_true_and_false(self, populated):
        assert populated.has_theme("Космос")
        assert not populated.has_theme("Нет такой")

    def test_get_theme_returns_same_object(self, populated):
        t = populated.get_theme("Космос")
        assert t is populated.themes[0]

    def test_get_theme_missing_raises(self, populated):
        with pytest.raises(BankError):
            populated.get_theme("Неизвестная")

    def test_get_cell(self, populated):
        c = populated.get_cell("Космос", 200)
        assert c.value == 200
        assert c.question == "Первая собака в космосе"

    def test_get_cell_missing_theme_raises(self, populated):
        with pytest.raises(BankError):
            populated.get_cell("Неизвестная", 100)

    def test_get_cell_missing_value_raises(self, populated):
        with pytest.raises(BankError):
            populated.get_cell("Космос", 999)

    def test_theme_values_helper(self, populated):
        assert populated.get_theme("Космос").values() == [100, 200, 300]


# ==================================================================
#  Мутации тем
# ==================================================================

class TestThemeMutations:

    def test_add_theme_basic(self, bank):
        t = bank.add_theme("История", [100, 200])
        assert t.name == "История"
        assert [c.value for c in t.cells] == [100, 200]
        assert len(bank.themes) == 1

    def test_add_theme_sorts_values(self, bank):
        t = bank.add_theme("X", [300, 100, 200])
        assert t.values() == [100, 200, 300]

    def test_add_theme_accepts_unsorted_duplicates_rejected(self, bank):
        with pytest.raises(BankError):
            bank.add_theme("X", [100, 100])

    def test_add_theme_empty_name_rejected(self, bank):
        with pytest.raises(BankError):
            bank.add_theme("", [100])

    def test_add_theme_whitespace_name_rejected(self, bank):
        with pytest.raises(BankError):
            bank.add_theme("   ", [100])

    def test_add_theme_strips_name(self, bank):
        t = bank.add_theme("  Космос  ", [100])
        assert t.name == "Космос"

    def test_add_theme_duplicate_name_rejected(self, populated):
        with pytest.raises(BankError):
            populated.add_theme("Космос", [100])

    def test_add_theme_empty_values_rejected(self, bank):
        with pytest.raises(BankError):
            bank.add_theme("X", [])

    def test_add_theme_non_positive_values_rejected(self, bank):
        with pytest.raises(BankError):
            bank.add_theme("X", [0, 100])
        with pytest.raises(BankError):
            bank.add_theme("Y", [-100, 100])

    def test_rename_theme(self, populated):
        populated.rename_theme("Космос", "Астрономия")
        assert populated.has_theme("Астрономия")
        assert not populated.has_theme("Космос")

    def test_rename_theme_to_same_name_allowed(self, populated):
        populated.rename_theme("Космос", "Космос")
        assert populated.has_theme("Космос")

    def test_rename_theme_to_existing_rejected(self, populated):
        with pytest.raises(BankError):
            populated.rename_theme("Космос", "Лудка")
        # состояние не должно измениться
        assert populated.has_theme("Космос")
        assert populated.has_theme("Лудка")

    def test_rename_theme_missing_rejected(self, populated):
        with pytest.raises(BankError):
            populated.rename_theme("Нет", "Новая")

    def test_rename_theme_empty_rejected(self, populated):
        with pytest.raises(BankError):
            populated.rename_theme("Космос", "   ")

    def test_remove_theme(self, populated):
        populated.remove_theme("Лудка")
        assert not populated.has_theme("Лудка")
        assert len(populated.themes) == 1

    def test_remove_theme_missing_rejected(self, populated):
        with pytest.raises(BankError):
            populated.remove_theme("Нет")


# ==================================================================
#  Мутации вопросов
# ==================================================================

class TestCellMutations:

    def test_add_cell_basic(self, populated):
        c = populated.add_cell("Космос", 400, "Сколько планет?", "8")
        assert c.value == 400
        assert c.question == "Сколько планет?"
        assert c.answer == "8"

    def test_add_cell_keeps_sorted_order(self, populated):
        populated.add_cell("Космос", 150, "Q", "A")
        assert populated.get_theme("Космос").values() == [100, 150, 200, 300]

    def test_add_cell_duplicate_value_rejected(self, populated):
        with pytest.raises(BankError):
            populated.add_cell("Космос", 100, "Q", "A")

    def test_add_cell_non_positive_value_rejected(self, populated):
        with pytest.raises(BankError):
            populated.add_cell("Космос", 0, "Q", "A")
        with pytest.raises(BankError):
            populated.add_cell("Космос", -100, "Q", "A")

    def test_add_cell_missing_theme_rejected(self, populated):
        with pytest.raises(BankError):
            populated.add_cell("Нет", 100, "Q", "A")

    def test_add_cell_empty_strings_allowed(self, populated):
        """Пустые question/answer — валидное состояние: их заполнят позже."""
        c = populated.add_cell("Космос", 400, "", "")
        assert c.question == ""
        assert c.answer == ""

    def test_remove_cell(self, populated):
        populated.remove_cell("Космос", 200)
        assert populated.get_theme("Космос").values() == [100, 300]

    def test_remove_cell_missing_value_rejected(self, populated):
        with pytest.raises(BankError):
            populated.remove_cell("Космос", 999)

    def test_remove_cell_missing_theme_rejected(self, populated):
        with pytest.raises(BankError):
            populated.remove_cell("Нет", 100)


# ==================================================================
#  Редактирование
# ==================================================================

class TestEditCell:

    def test_edit_question_only(self, populated):
        cell = populated.edit_cell("Космос", 100, new_question="Новый вопрос")
        assert cell.question == "Новый вопрос"
        assert cell.answer == "Солнце"          # не тронуто
        assert cell.value == 100                # не тронуто

    def test_edit_answer_only(self, populated):
        cell = populated.edit_cell("Космос", 100, new_answer="Новый ответ")
        assert cell.answer == "Новый ответ"
        assert cell.question == "Ближайшая звезда"

    def test_edit_value_only(self, populated):
        cell = populated.edit_cell("Космос", 100, new_value=150)
        assert cell.value == 150
        # значение отсортировано
        assert populated.get_theme("Космос").values() == [150, 200, 300]

    def test_edit_value_to_same_is_noop(self, populated):
        cell = populated.edit_cell("Космос", 100, new_value=100)
        assert cell.value == 100
        assert populated.get_theme("Космос").values() == [100, 200, 300]

    def test_edit_value_to_existing_rejected(self, populated):
        with pytest.raises(BankError):
            populated.edit_cell("Космос", 100, new_value=200)
        # ничего не изменилось
        assert populated.get_cell("Космос", 100).value == 100
        assert populated.get_cell("Космос", 200).value == 200

    def test_edit_value_to_non_positive_rejected(self, populated):
        with pytest.raises(BankError):
            populated.edit_cell("Космос", 100, new_value=0)

    def test_edit_clear_question_with_empty_string(self, populated):
        """Пустая строка = очистить (в отличие от None = не трогать)."""
        cell = populated.edit_cell("Космос", 100, new_question="")
        assert cell.question == ""

    def test_edit_no_args_is_noop(self, populated):
        cell = populated.edit_cell("Космос", 100)
        assert cell.question == "Ближайшая звезда"
        assert cell.answer == "Солнце"

    def test_edit_missing_cell_rejected(self, populated):
        with pytest.raises(BankError):
            populated.edit_cell("Космос", 999, new_question="Q")

    def test_edit_missing_theme_rejected(self, populated):
        with pytest.raises(BankError):
            populated.edit_cell("Нет", 100, new_question="Q")

    def test_edit_all_fields_at_once(self, populated):
        cell = populated.edit_cell(
            "Космос", 100,
            new_value=150,
            new_question="Q2",
            new_answer="A2",
        )
        assert (cell.value, cell.question, cell.answer) == (150, "Q2", "A2")


# ==================================================================
#  Интеграция с игрой: load_bank / to_state_themes
# ==================================================================

class TestLoadBank:
    """Тесты конвертера в state.Theme (если реализован).

    Пропускаются, если в question_bank нет этих функций — чтобы
    тесты не падали на проектах без конвертера.
    """

    def test_load_bank_returns_state_themes(self, bank_path):
        pytest.importorskip("question_bank", reason="нет модуля")
        from question_bank import load_bank  # noqa: F401

        b = QuestionBank(bank_path)
        b.add_theme("Космос", [100])
        b.edit_cell("Космос", 100, new_question="Q", new_answer="A")
        b.save()

        themes = load_bank(bank_path)
        assert len(themes) == 1
        t = themes[0]
        assert t.name == "Космос"
        assert len(t.cells) == 1
        c = t.cells[0]
        assert c.value == 100
        assert c.question == "Q"
        assert c.answer == "A"
        # ключевая проверка контракта: used существует и False
        assert c.used is False

    def test_to_state_themes_returns_new_objects(self, populated):
        from question_bank import to_state_themes

        original = populated.themes
        converted = to_state_themes(original)

        # объекты новые — мутация в игре не портит банк
        assert converted[0] is not original[0]
        assert converted[0].cells[0] is not original[0].cells[0]

        # used=False у всех
        for t in converted:
            for c in t.cells:
                assert c.used is False

        # мутация converted не влияет на original
        converted[0].cells[0].used = True
        assert original[0].cells[0].value == 100   # банк-ячейка не имеет used