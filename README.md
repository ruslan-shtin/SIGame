# SIGame

Локальная «Своя игра» на Python: консольный, графический (GUI ведущего) и show-режим
(экран участников), JSON-база вопросов, встроенные редакторы.

[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/downloads/)

---

## О проекте

**SIGame** — расширяемый движок для локальной игры в «Свою игру» на Python.
Проект построен вокруг чёткого разделения слоёв `visualizer → controller → core`:
игровая логика полностью независима от интерфейса, что позволяет добавлять новые
визуализаторы (терминал, `tkinter`-GUI, show-режим с экраном участников, в
перспективе — web) без изменения ядра.

Проект создан как учебный: демонстрирует архитектурное разделение ответственности,
юнит-тестирование ядра и базовый UX для настольной игры.

**Чего проект НЕ делает:**
- ❌ Сетевая игра (только локальная).
- ❌ Звук и анимации.
- ❌ Таймеры на вопрос (пока в планах).

---

## Возможности

- 🖥️ **Три интерфейса**: `terminal` (консоль), `gui` (`tkinter`-окно ведущего),
  `show` (окно ведущего + экран участников без кнопок).
- 📦 **Загрузка банка из JSON**. Выбор банка — позиционным аргументом CLI и в
  фазе SETUP: команда `bank <путь>` в терминале, кнопка «Выбрать…» в GUI.
- ✏️ **Два редактора банка**: консольный (`bank_editor.py`) и графический
  (`bank_editor_gui.py`).
- 🎯 **Кот в мешке** — вопрос без показа текста до выбора отвечающего.
- 🧩 **Модификаторы**: `plus_to_minus`, `plus_points`, `minus_points`,
  `steal_points`, `give_points`, `manual`. Расширяются через реестр.
- 🖼️ **Вопросы с картинками** — путь к изображению относительно `images_dir`.
- ⚖️ **Ручное начисление очков** ведущим в фазе BOARD.
- 🏁 **Досрочное завершение игры** ведущим с переходом к финальной таблице.
- 💾 **Сохранение и загрузка партии** в JSON-файл.
- 🧪 **Юнит-тесты** для ядра, контроллера и модели банка (`tests/`, ~130 тестов).
- 🧩 **Расширяемая архитектура**: `core` не зависит от `visualizer`.

---

## Требования

- **Python** 3.8 или выше.
- **`tkinter`** — входит в стандартную библиотеку, но на Linux может требовать
  отдельной установки:
```bash
# Debian / Ubuntu
sudo apt install python3-tk
# Fedora
sudo dnf install python3-tkinter
# Arch
sudo pacman -S tk
```

## Режимы запуска
```bash
python3 main.py                      # терминал, банк по умолчанию (data/bank.json)
python3 main.py gui                  # GUI ведущего
python3 main.py show                 # шоу-режим
```

## Редактор базы вопросов
```bash
python3 bank_editor.py                    # data/bank.json
python3 bank_editor.py path/to/bank.json  # другой файл
python3 bank_editor.py --view             # распечатать банк и выйти
python3 bank_editor.py --view path/to/bank.json

python3 bank_editor_gui.py
python3 bank_editor_gui.py path/to/bank.json
```

## Формат базы вопросов (JSON)
```json
{
  "images_dir": "imgs",
  "themes": [
    {
      "name": "Космос",
      "cells": [
        {
          "value": 100,
          "question": "Ближайшая к Земле звезда",
          "answer": "Солнце",
          "cat_in_bag": false,
          "modifier": null,
          "image": null
        },
        {
          "value": 200,
          "question": "Первая собака, побывавшая в космосе",
          "answer": "Лайка",
          "cat_in_bag": true
        },
        {
          "value": 300,
          "question": "Плюс 1000 баллов",
          "answer": "",
          "modifier": {"type": "plus_points", "amount": 1000}
        }
      ]
    },
    {
      "name": "Фигуры",
      "cells": [
        {
          "value": 100,
          "question": "Назовите фигуру",
          "answer": "Треугольник",
          "image": "triangle.jpg"
        }
      ]
    }
  ]
}
```

## Архитектура
```text
SIGame/
├── main.py                  # точка входа игры
├── core.py                  # игровое ядро (GameCore, конечный автомат)
├── state.py                 # GameState, Phase, Player, Cell, Theme
├── commands.py              # команды пользователя (dataclass'ы)
├── controller.py            # Controller: core + visualizer
├── modifiers.py             # реестр модификаторов
├── persistence.py           # save_game / load_game
├── question_bank.py         # QuestionBank: модель + JSON I/O
├── bank_editor.py           # консольный редактор банка
├── bank_editor_gui.py       # графический редактор банка
├── visualizers/
│   ├── base.py              # Visualizer (ABC)
│   ├── terminal.py          # TerminalVisualizer
│   ├── gui.py               # GUIVisualizer
│   └── show.py              # ShowVisualizer (хост + экран участников)
├── data/
│   ├── bank.json            # база вопросов по умолчанию
│   └── imgs/                # картинки
├── tests/
│   ├── test_core.py         # ядро, модификаторы, кот, save/load, show
│   ├── test_controller.py   # контроллер
│   └── test_question_bank.py# модель банка + картинки
└── README.md
```

## Слои и зависимости
```text
        ┌──────────────────────────────┐
        │  visualizers/                │  ← представление
        │  terminal, gui, show         │
        └──────────────┬───────────────┘
                       │ render(state), execute(cmd)
                       ▼
        ┌──────────────────────────────┐
        │  controller.py               │  ← стык UI и ядра (≈ 15 строк)
        └──────────────┬───────────────┘
                       │ apply(cmd) -> state
                       ▼
        ┌──────────────────────────────┐
        │  core.py                     │  ← правила игры
        │  state, commands, modifiers, │
        │  persistence                 │
        └──────────────────────────────┘
```

## Тесты
 ```bash
python3 -m pytest                    # всё
python3 -m pytest -v                 # подробно
python3 -m pytest tests/test_core.py # только ядро
python3 -m pytest --lf               # только упавшие в прошлый раз
 ```