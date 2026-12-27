"""Точка входа игры «Своя игра».

Режимы запуска:

    python main.py                   — терминальный интерфейс, банк по умолчанию
    python main.py gui               — графическое окно, банк по умолчанию
    python main.py path/to/bank.json — терминал, указанный банк
    python main.py gui path/to/bank.json

Внутри сеанса игры (в фазе SETUP) банк можно поменять:
    * в терминале  — командой 'bank <путь>'
    * в GUI        — кнопкой «Выбрать...» в блоке «База вопросов»
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

from core import GameCore
from controller import Controller
from question_bank import DEFAULT_PATH, QuestionBank, to_state_themes


# ======================================================================
#  Загрузка банка
# ======================================================================

def load_bank(path: Optional[str]):
    """Прочитать банк с диска и вернуть list[state.Theme].

    Вызывается ядром при `SelectBank` (для валидации) и при `StartGame`.
    Всегда возвращает НОВЫЕ объекты (used=False), чтобы мутации игры
    не портили банк на диске.

    Исключения намеренно не ловятся — их обработает `GameCore.apply`,
    который обернёт любую ошибку в `CoreError` и положит текст в
    `state.error`. Это даёт визуализатору возможность показать
    сообщение пользователю, а не упасть с трейсбеком.

    Путь None сюда прийти не должен: `main` инициализирует
    `default_bank_path` реальным значением. Но если всё же придёт —
    используем путь по умолчанию, чтобы не падать на пустом месте.
    """
    if path is None:
        path = str(DEFAULT_PATH)

    bank = QuestionBank(Path(path))
    if not bank.themes:
        raise RuntimeError(f"Банк вопросов пуст: {path}")
    return to_state_themes(bank.themes, bank.images_dir)


# ======================================================================
#  Запуск визуализаторов
# ======================================================================

def run_terminal(bank_path: Path) -> None:
    """Запустить игру в терминальном режиме."""
    from visualizers.terminal import TerminalVisualizer

    core = GameCore(load_bank, default_bank_path=str(bank_path))
    vis = TerminalVisualizer()
    Controller(core, vis)      # ← вызовет vis.attach_controller(self)
    vis.run()


def run_gui(bank_path: Path) -> None:
    """Запустить игру в графическом режиме (tkinter)."""
    import tkinter as tk
    from visualizers.gui import GUIVisualizer

    root = tk.Tk()
    core = GameCore(load_bank, default_bank_path=str(bank_path))
    vis = GUIVisualizer(root)
    Controller(core, vis)
    vis.run()


def run_show(bank_path: Path) -> None:
    """Запустить игру в режиме шоу: окно ведущего + экран участников."""
    import tkinter as tk
    from visualizers.show import ShowVisualizer

    root = tk.Tk()
    core = GameCore(
        load_bank,
        default_bank_path=str(bank_path),
        reveal_answers=True,
    )
    vis = ShowVisualizer(root)
    Controller(core, vis)
    vis.run()

# ======================================================================
#  Разбор аргументов командной строки
# ======================================================================

def parse_args(argv: list[str]) -> tuple[str, Path]:
    """Разобрать argv в (mode, bank_path).

    Правила:
      * 'gui'  — режим графического окна
      * 'cli'  — режим терминала (по умолчанию)
      * любой другой аргумент — путь к файлу банка

    Порядок аргументов не важен: `gui path.json` и `path.json gui`
    дадут одинаковый результат.
    """
    mode = "cli"
    bank_path = DEFAULT_PATH

    for arg in argv:
        low = arg.lower()
        if low == "gui":
            mode = "gui"
        elif low == "show":
            mode = "show"
        elif low == "cli":
            mode = "cli"
        else:
            bank_path = Path(arg)

    return mode, bank_path


# ======================================================================
#  main
# ======================================================================

def main(argv: Optional[list[str]] = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    mode, bank_path = parse_args(argv)

    # Проверим, что файл банка существует, ДО запуска визуализатора.
    # Иначе в GUI первым делом появится окно с ошибкой загрузки —
    # а так пользователь увидит её сразу в терминале.
    if not bank_path.exists():
        print(
            f"Файл банка не найден: {bank_path}\n"
            f"Создайте его через bank_editor.py или bank_editor_gui.py,\n"
            f"либо передайте путь к существующему файлу.",
            file=sys.stderr,
        )
        return 1

    try:
        if mode == "gui":
            run_gui(bank_path)
        elif mode == "show":
            run_show(bank_path)
        else:
            run_terminal(bank_path)
    except KeyboardInterrupt:
        print("\nПрервано пользователем.")
        return 130

    return 0


if __name__ == "__main__":
    raise SystemExit(main())