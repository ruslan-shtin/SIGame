"""CLI-утилита управления базой вопросов."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from question_bank import BankError, QuestionBank, Theme


DEFAULT_PATH = Path("data/bank.json")


class BankEditor:
    def __init__(self, bank: QuestionBank):
        self.bank = bank

    # ---------- Главный цикл ----------

    def run(self) -> None:
        try:
            while True:
                self._print_menu()
                choice = input("> ").strip()
                if choice == "0":
                    print("До свидания.")
                    return
                action = {
                    "1": self.view_questions,
                    "2": self.rename_theme,
                    "3": self.edit_value,
                    "4": self.edit_text,
                    "5": self.add_theme,
                    "6": self.add_question,
                }.get(choice)
                if action is None:
                    print("  Неизвестный пункт меню.")
                    continue
                try:
                    action()
                except BankError as e:
                    print(f"  Ошибка: {e}")
                except (KeyboardInterrupt, EOFError):
                    print()
        except KeyboardInterrupt:
            print("\nПрервано.")

    def _print_menu(self) -> None:
        print(f"""
=== Редактор базы вопросов ({self.bank.path}) ===
  1. Просмотр вопросов
  2. Переименовать тему
  3. Изменить стоимость
  4. Редактировать текст вопроса / ответа
  5. Добавить тему
  6. Добавить вопрос
  0. Выход
""")

    # ---------- Вспомогательные ----------

    def _pick_theme(self) -> Theme | None:
        if not self.bank.themes:
            print("  В базе нет тем. Сначала добавьте тему (пункт 5).")
            return None
        print("\n  Тема:")
        for i, t in enumerate(self.bank.themes, 1):
            count = len(t.cells)
            mark = "—" if count == 0 else f"{count} вопр."
            print(f"    {i}. {t.name}  ({mark})")
        line = input("  Номер темы (Enter — отмена): ").strip()
        if not line:
            return None
        try:
            return self.bank.themes[int(line) - 1]
        except (ValueError, IndexError):
            print("  Нет такой темы.")
            return None

    @staticmethod
    def _print_theme(theme: Theme) -> None:
        print(f"\n=== {theme.name} ===")
        if not theme.cells:
            print("  (нет вопросов)")
            return
        for c in theme.cells:
            q = c.question or "(пусто)"
            a = c.answer or "(пусто)"
            print(f"\n  [{c.value}] {q}")
            print(f"        Ответ: {a}")

    @staticmethod
    def _read_int(prompt: str) -> int | None:
        raw = input(prompt).strip()
        try:
            return int(raw)
        except ValueError:
            print("  Нужно целое число.")
            return None

    def _save_and(self, msg: str) -> None:
        self.bank.save()
        print(f"  ✓ {msg}. Сохранено.")

    # ---------- 1. Просмотр ----------

    def view_questions(self) -> None:
        if not self.bank.themes:
            print("  База пуста.")
            return
        print("\n  Темы:")
        for i, t in enumerate(self.bank.themes, 1):
            print(f"    {i}. {t.name}  ({len(t.cells)} вопр.)")
        line = input(
            "  Номер темы для подробного просмотра "
            "(Enter — показать все, q — отмена): "
        ).strip()

        if line == "q":
            return
        if not line:
            for t in self.bank.themes:
                self._print_theme(t)
            return
        try:
            theme = self.bank.themes[int(line) - 1]
        except (ValueError, IndexError):
            print("  Нет такой темы.")
            return
        self._print_theme(theme)

    # ---------- 2. Переименование темы ----------

    def rename_theme(self) -> None:
        theme = self._pick_theme()
        if theme is None:
            return
        new_name = input(f"  Новое имя для {theme.name!r}: ").strip()
        if not new_name:
            print("  Отмена.")
            return
        old = theme.name
        self.bank.rename_theme(old, new_name)
        self._save_and(f"Тема {old!r} → {new_name!r}")

    # ---------- 3. Изменение стоимости ----------

    def edit_value(self) -> None:
        theme = self._pick_theme()
        if theme is None or not theme.cells:
            print("  В теме нет вопросов.")
            return

        print(f"\n  Вопросы темы {theme.name!r}:")
        for c in theme.cells:
            short = (c.question[:60] + "…") if len(c.question) > 60 else c.question
            print(f"    [{c.value}] {short or '(без текста)'}")

        old_value = self._read_int("  Стоимость, которую меняем: ")
        if old_value is None:
            return
        new_value = self._read_int("  Новая стоимость: ")
        if new_value is None:
            return

        self.bank.edit_cell(theme.name, old_value, new_value=new_value)
        self._save_and(f"{theme.name} / {old_value} → {new_value}")

    # ---------- 4. Редактирование текста ----------

    def edit_text(self) -> None:
        theme = self._pick_theme()
        if theme is None or not theme.cells:
            print("  В теме нет вопросов.")
            return

        print(f"\n  Вопросы темы {theme.name!r}:")
        for c in theme.cells:
            short = (c.question[:60] + "…") if len(c.question) > 60 else c.question
            print(f"    [{c.value}] {short or '(без текста)'}")

        value = self._read_int("  Стоимость вопроса: ")
        if value is None:
            return
        cell = self.bank.get_cell(theme.name, value)

        print(f"\n  Текущий вопрос: {cell.question or '(пусто)'}")
        print(f"  Текущий ответ:  {cell.answer or '(пусто)'}")
        print("  (Enter — оставить без изменений, '-' — очистить)")

        new_q = input("  Новый текст вопроса: ").strip()
        new_a = input("  Новый текст ответа:  ").strip()

        kwargs = {}
        if new_q == "-":
            kwargs["new_question"] = ""
        elif new_q:
            kwargs["new_question"] = new_q
        if new_a == "-":
            kwargs["new_answer"] = ""
        elif new_a:
            kwargs["new_answer"] = new_a

        if not kwargs:
            print("  Изменений нет.")
            return

        self.bank.edit_cell(theme.name, value, **kwargs)
        self._save_and(f"{theme.name} / {value}")

    # ---------- 5. Добавление темы ----------

    def add_theme(self) -> None:
        name = input("  Название новой темы: ").strip()
        if not name:
            print("  Отмена.")
            return

        raw = input(
            "  Стоимости через запятую или пробел "
            "(Enter — 100 200 300 400 500): "
        ).strip()
        if raw:
            try:
                values = [int(v) for v in re.split(r"[,\s]+", raw) if v]
            except ValueError:
                print("  Некорректный список стоимостей.")
                return
        else:
            values = [100, 200, 300, 400, 500]

        self.bank.add_theme(name, values)
        self._save_and(f"Тема {name!r} с вопросами {sorted(values)}")

    # ---------- 6. Добавление вопроса ----------

    def add_question(self) -> None:
        theme = self._pick_theme()
        if theme is None:
            return
        print(f"  Тема {theme.name!r}. Существующие стоимости: "
              f"{theme.values() or '—'}")

        value = self._read_int("  Стоимость нового вопроса: ")
        if value is None:
            return
        q = input("  Текст вопроса: ").strip()
        a = input("  Текст ответа:  ").strip()

        self.bank.add_cell(theme.name, value, q, a)
        self._save_and(f"{theme.name} / {value}")


# ---------- Точка входа ----------

def _print_bank(bank: QuestionBank) -> None:
    """Неинтерактивный режим: вывести всю базу в stdout."""
    if not bank.themes:
        print("(пусто)")
        return
    for t in bank.themes:
        print(f"=== {t.name} ===")
        for c in t.cells:
            print(f"  [{c.value}] {c.question or '(пусто)'}")
            print(f"        Ответ: {c.answer or '(пусто)'}")


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]

    # --view [path] — неинтерактивный просмотр (удобно для grep и пайпов)
    if "--view" in argv:
        i = argv.index("--view")
        path = Path(argv[i + 1]) if i + 1 < len(argv) else DEFAULT_PATH
        _print_bank(QuestionBank(path))
        return 0

    path = Path(argv[0]) if argv else DEFAULT_PATH
    bank = QuestionBank(path)
    BankEditor(bank).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())