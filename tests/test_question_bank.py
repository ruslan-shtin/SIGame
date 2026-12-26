"""Юнит-тесты для question_bank.py.

Покрытие:
  * I/O (save/load roundtrip, отсутствие файла, кодировка, толерантность
    к рукописным файлам без необязательных полей)
  * запросы (get_theme, has_theme, get_cell)
  * мутации тем (add / rename / remove)
  * мутации вопросов (add_cell / remove_cell)
  * редактирование (edit_cell — частичное, с переездом стоимости)
  * валидация (BankError на всех «плохих» входах)
  * сортировка по стоимости после add_theme / add_cell / edit_cell
  * DEFAULT_PATH и to_state_themes (конвертер BankTheme -> state.Theme)

ВАЖНО про add_theme vs add_cell vs edit_cell:

    add_theme(name, values)   — создаёт тему с placeholder-ячейками
                                (question="", answer=""), стоимости
                                уже заняты.
    edit_cell(theme, value, …) — заполняет/меняет существующую ячейку.
    add_cell(theme, value, …)  — добавляет ячейку С НОВОЙ стоимостью.

Поэтому в фикстурах и тестах, где нужно «заполнить» уже созданные
ячейки, используется edit_cell (add_cell законно откажет на
существующей стоимости).
"""
from __future__ import annotations

import json
from pathlib import Path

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
    """Банк с двумя темами:

       Космос: 100 «Ближайшая звезда» / «Солнце»
               200 «Первая собака в космосе» / «Лайка»
               300 «Первый человек в космосе» / «Гагарин»
       Лудка : 100 «Угадай число от 1 до 10» / «-»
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

    def test_loads_existing_file_in_init(self, bank_path):
        bank_path.write_text(json.dumps({
            "themes": [{
                "name": "Т",
                "cells": [{"value": 100, "question": "Q", "answer": "A"}],
            }]
        }, ensure_ascii=False), encoding="utf-8")
        b = QuestionBank(bank_path)
        assert len(b.themes) == 1
        assert b.themes[0].name == "Т"
        assert b.themes[0].cells[0].question == "Q"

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
        assert "Космос" in raw
        assert "\\u" not in raw
        assert "\n" in raw

    def test_save_load_roundtrip(self, bank, bank_path):
        bank.add_theme("Космос", [100, 200])
        bank.edit_cell("Космос", 100,
                       new_question="Вопрос 1", new_answer="Ответ 1")
        bank.edit_cell("Космос", 200,
                       new_question="Вопрос 2", new_answer="Ответ 2")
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
        """Рукописный файл без question/answer — не должен падать."""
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

    def test_load_default_cat_in_bag_is_false(self, bank_path):
        """Старые банки без поля cat_in_bag должны читаться как cat_in_bag=False."""
        bank_path.write_text(json.dumps({
            "themes": [{"name": "Т", "cells": [
                {"value": 100, "question": "Q", "answer": "A"},
            ]}]
        }, ensure_ascii=False), encoding="utf-8")
        b = QuestionBank(bank_path)
        assert b.themes[0].cells[0].cat_in_bag is False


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

    def test_add_theme_creates_placeholder_cells(self, bank):
        t = bank.add_theme("Тема", [100, 200])
        assert len(t.cells) == 2
        for c in t.cells:
            assert c.question == ""
            assert c.answer == ""

    def test_add_theme_sorts_values(self, bank):
        t = bank.add_theme("X", [300, 100, 200])
        assert t.values() == [100, 200, 300]

    def test_add_theme_duplicate_values_rejected(self, bank):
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
#  Мутации вопросов: add_cell (только новые стоимости) и remove_cell
# ==================================================================

class TestCellMutations:

    def test_add_cell_basic_new_value(self, populated):
        """add_cell добавляет ячейку с новой стоимостью 400."""
        c = populated.add_cell("Космос", 400, "Сколько планет?", "8")
        assert c.value == 400
        assert c.question == "Сколько планет?"
        assert c.answer == "8"

    def test_add_cell_keeps_sorted_order(self, populated):
        populated.add_cell("Космос", 150, "Q", "A")
        assert populated.get_theme("Космос").values() == [100, 150, 200, 300]

    def test_add_cell_duplicate_value_rejected(self, populated):
        """100 уже занят (add_theme создал placeholder) — add_cell откажет."""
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
#  Редактирование: edit_cell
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

    def test_edit_cell_fills_placeholder(self, bank):
        """add_theme создал placeholder → edit_cell его заполняет."""
        bank.add_theme("Тема", [100])
        cell = bank.edit_cell("Тема", 100, new_question="Q", new_answer="A")
        assert cell.question == "Q"
        assert cell.answer == "A"
        assert cell.value == 100


# ==================================================================
#  to_state_themes — конвертер BankTheme -> state.Theme
# ==================================================================

class TestToStateThemes:

    def test_returns_state_themes(self, populated):
        from question_bank import to_state_themes
        from state import Theme as StateTheme, Cell as StateCell

        result = to_state_themes(populated.themes)
        assert len(result) == 2
        assert all(isinstance(t, StateTheme) for t in result)
        assert all(isinstance(c, StateCell)
                   for t in result for c in t.cells)

    def test_cells_have_used_false(self, populated):
        from question_bank import to_state_themes

        result = to_state_themes(populated.themes)
        for t in result:
            for c in t.cells:
                assert c.used is False

    def test_cell_fields_preserved(self, populated):
        from question_bank import to_state_themes

        result = to_state_themes(populated.themes)
        cosmos = next(t for t in result if t.name == "Космос")
        cell_100 = next(c for c in cosmos.cells if c.value == 100)
        assert cell_100.theme == "Космос"
        assert cell_100.question == "Ближайшая звезда"
        assert cell_100.answer == "Солнце"

    def test_returns_new_objects(self, populated):
        from question_bank import to_state_themes

        original = populated.themes
        converted = to_state_themes(original)

        assert converted[0] is not original[0]
        assert converted[0].cells[0] is not original[0].cells[0]

    def test_mutations_do_not_affect_bank(self, populated):
        """Мутация state.Cell не должна менять банк-ячейку."""
        from question_bank import to_state_themes

        converted = to_state_themes(populated.themes)
        converted[0].cells[0].used = True
        converted[0].cells[0].question = "изменено"

        original_cell = populated.get_cell("Космос", 100)
        assert original_cell.question == "Ближайшая звезда"
        # у bank-ячейки нет поля used
        assert not hasattr(original_cell, "used")

    def test_cat_in_bag_preserved(self, bank):
        bank.add_theme("Тема", [100, 200])
        # 100 делаем котом в мешке через edit_cell
        bank.edit_cell("Тема", 100, new_cat_in_bag=True)

        from question_bank import to_state_themes
        result = to_state_themes(bank.themes)
        cells = {c.value: c for c in result[0].cells}
        assert cells[100].cat_in_bag is True
        assert cells[200].cat_in_bag is False


# ==================================================================
#  DEFAULT_PATH
# ==================================================================

class TestDefaultPath:

    def test_default_path_is_data_bank_json(self):
        from question_bank import DEFAULT_PATH
        assert DEFAULT_PATH == Path("data/bank.json")

    def test_default_path_is_path_instance(self):
        from question_bank import DEFAULT_PATH
        assert isinstance(DEFAULT_PATH, Path)


# ==================================================================
#  Картинки
# ==================================================================

class TestImages:

    def test_load_reads_images_dir(self, tmp_path):
        bank_file = tmp_path / "bank.json"
        bank_file.write_text(json.dumps({
            "images_dir": "imgs",
            "themes": [{
                "name": "Т",
                "cells": [{"value": 100, "question": "Q", "answer": "A",
                           "image": "pic.png"}]
            }]
        }, ensure_ascii=False), encoding="utf-8")

        b = QuestionBank(bank_file)
        assert b.images_dir == (tmp_path / "imgs").resolve()
        assert b.themes[0].cells[0].image == "pic.png"

    def test_save_roundtrip_images_dir(self, tmp_path):
        bank_file = tmp_path / "bank.json"
        b = QuestionBank(bank_file)
        b.images_dir = (tmp_path / "imgs").resolve()
        b.add_theme("Т", [100])
        b.edit_cell("Т", 100, new_image="pic.png")
        b.save()

        raw = json.loads(bank_file.read_text(encoding="utf-8"))
        assert raw["images_dir"] == "imgs"
        assert raw["themes"][0]["cells"][0]["image"] == "pic.png"

    def test_to_state_themes_prefixes_relative_image(self):
        from question_bank import to_state_themes
        from question_bank import Theme, Cell

        themes = [Theme("Т", [Cell(100, "Q", "A", image="pic.png")])]
        result = to_state_themes(themes, images_dir="/some/dir/imgs")
        assert result[0].cells[0].image == "/some/dir/imgs/pic.png"

    def test_to_state_themes_keeps_absolute(self):
        from question_bank import to_state_themes
        from question_bank import Theme, Cell

        themes = [Theme("Т", [Cell(100, "Q", "A", image="/abs/pic.png")])]
        result = to_state_themes(themes, images_dir="/some/dir/imgs")
        assert result[0].cells[0].image == "/abs/pic.png"

    def test_edit_cell_clear_image(self, populated):
        populated.edit_cell("Космос", 100, new_image="pic.png")
        assert populated.get_cell("Космос", 100).image == "pic.png"
        populated.edit_cell("Космос", 100, new_image="")
        assert populated.get_cell("Космос", 100).image is None

# ==================================================================
#  Прочее
# ==================================================================

class TestMisc:

    def test_bank_error_is_value_error(self):
        """BankError наследуется от ValueError — удобно для except."""
        with pytest.raises(ValueError):
            raise BankError("тест")

    def test_bank_error_is_exception(self):
        with pytest.raises(BankError):
            raise BankError("тест")

    def test_theme_values_returns_list(self, populated):
        result = populated.get_theme("Космос").values()
        assert isinstance(result, list)
        assert result == [100, 200, 300]

    def test_empty_bank_has_no_themes(self, bank):
        assert bank.themes == []

    def test_theme_field_default_cells(self):
        """Theme() без cells — пустой список, не shared default."""
        t1 = Theme("A")
        t2 = Theme("B")
        t1.cells.append(Cell(100, "q", "a"))
        assert t2.cells == []    # не общий список


