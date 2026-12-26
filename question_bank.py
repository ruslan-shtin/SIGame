"""Модель базы вопросов и её персистентность.

Формат JSON:
{
  "themes": [
    {
      "name": "Космос",
      "cells": [
        {"value": 100, "question": "...", "answer": "..."}
      ]
    }
  ]
}
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, Optional

# ---- путь по умолчанию к базе ----
DEFAULT_PATH = Path("data/bank.json")

# ---------- Модели ----------

@dataclass
class Cell:
    value: int
    question: str = ""
    answer: str = ""
    cat_in_bag: bool = False
    modifier: Optional[dict] = None
    image: Optional[str] = None


@dataclass
class Theme:
    name: str
    cells: list[Cell] = field(default_factory=list)

    def values(self) -> list[int]:
        return [c.value for c in self.cells]


# ---------- Ошибки ----------

class BankError(ValueError):
    """Любая ошибка валидации банка."""


# ---------- Хранилище ----------

class QuestionBank:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.themes: list[Theme] = []
        self.images_dir: Optional[Path] = None
        self.load()

    # ----- I/O -----

    def load(self) -> None:
        """Прочитать банк с диска.

        Формат JSON:
            {
            "images_dir": "imgs",              # опционально
            "themes": [
                {
                "name": "Космос",
                "cells": [
                    {
                    "value": 100,
                    "question": "...",
                    "answer": "...",
                    "cat_in_bag": false,       # опционально, default False
                    "modifier": {...},         # опционально, default None
                    "image": "pic.png"         # опционально, default None
                    }
                ]
                }
            ]
            }

        Все опциональные поля читаются с дефолтами — старые/рукописные
        банки без новых полей должны открываться без ошибок.

        Если файла нет — банк пустой, images_dir = None.
        Если поле "images_dir" есть и путь относительный — он резолвится
        относительно папки, где лежит сам bank.json.
        """
        if not self.path.exists():
            self.themes = []
            self.images_dir = None
            return

        data = json.loads(self.path.read_text(encoding="utf-8"))

        # --- темы и ячейки ---
        self.themes = [
            Theme(
                name=t["name"],
                cells=[
                    Cell(
                        c["value"],
                        c.get("question", ""),
                        c.get("answer", ""),
                        cat_in_bag=c.get("cat_in_bag", False),
                        modifier=c.get("modifier"),
                        image=c.get("image"),
                    )
                    for c in t.get("cells", [])
                ],
            )
            for t in data.get("themes", [])
        ]

        # --- images_dir ---
        imgs = data.get("images_dir")
        if imgs:
            p = Path(imgs)
            if not p.is_absolute():
                p = (self.path.parent / p).resolve()
            self.images_dir = p
        else:
            self.images_dir = None

    def save(self) -> None:
        payload: Dict[str, Any] = {
            "themes": [
                {"name": t.name, "cells": [asdict(c) for c in t.cells]}
                for t in self.themes
            ]
        }
        if self.images_dir is not None:
            try:
                rel = self.images_dir.resolve().relative_to(
                    self.path.parent.resolve()
                )
                payload["images_dir"] = str(rel).replace("\\", "/")
            except ValueError:
                # images_dir вне папки банка — сохраняем абсолютным
                payload["images_dir"] = str(self.images_dir)

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    # ----- Запросы -----

    def get_theme(self, name: str) -> Theme:
        for t in self.themes:
            if t.name == name:
                return t
        raise BankError(f"Тема {name!r} не найдена")

    def has_theme(self, name: str) -> bool:
        return any(t.name == name for t in self.themes)

    def get_cell(self, theme_name: str, value: int) -> Cell:
        theme = self.get_theme(theme_name)
        for c in theme.cells:
            if c.value == value:
                return c
        raise BankError(f"В теме {theme_name!r} нет вопроса за {value}")

    # ----- Мутации: темы -----

    def add_theme(self, name: str, values: list[int]) -> Theme:
        name = name.strip()
        if not name:
            raise BankError("Название темы не может быть пустым")
        if self.has_theme(name):
            raise BankError(f"Тема {name!r} уже существует")
        if not values:
            raise BankError("Нужно хотя бы одно значение")
        if len(set(values)) != len(values):
            raise BankError("Стоимости не должны повторяться")
        if any(v <= 0 for v in values):
            raise BankError("Стоимости должны быть положительными")
        theme = Theme(name, [Cell(v, "", "") for v in sorted(values)])
        self.themes.append(theme)
        return theme

    def rename_theme(self, old_name: str, new_name: str) -> None:
        new_name = new_name.strip()
        if not new_name:
            raise BankError("Название не может быть пустым")
        theme = self.get_theme(old_name)
        if new_name != old_name and self.has_theme(new_name):
            raise BankError(f"Тема {new_name!r} уже существует")
        theme.name = new_name

    def remove_theme(self, name: str) -> None:
        if not self.has_theme(name):
            raise BankError(f"Тема {name!r} не найдена")
        self.themes = [t for t in self.themes if t.name != name]

    # ----- Мутации: вопросы -----

    def add_cell(self, theme_name: str, value: int,
                 question: str, answer: str) -> Cell:
        if value <= 0:
            raise BankError("Стоимость должна быть положительной")
        theme = self.get_theme(theme_name)
        if any(c.value == value for c in theme.cells):
            raise BankError(
                f"В теме {theme_name!r} уже есть вопрос за {value}. "
                f"Отредактируйте его или выберите другую стоимость."
            )
        cell = Cell(value, question, answer)
        theme.cells.append(cell)
        theme.cells.sort(key=lambda c: c.value)
        return cell

    def remove_cell(self, theme_name: str, value: int) -> None:
        theme = self.get_theme(theme_name)
        if not any(c.value == value for c in theme.cells):
            raise BankError(f"В теме {theme_name!r} нет вопроса за {value}")
        theme.cells = [c for c in theme.cells if c.value != value]

    def edit_cell(self, theme_name: str, value: int, *,
                  new_value: Optional[int] = None,
                  new_question: Optional[str] = None,
                  new_answer: Optional[str] = None,
                  new_cat_in_bag: Optional[bool] = None,
                  new_image: Optional[str] = None) -> Cell:
        """`None` = не трогать поле. Пустая строка — очистить текст."""
        cell = self.get_cell(theme_name, value)
        theme = self.get_theme(theme_name)

        if new_value is not None and new_value != value:
            if new_value <= 0:
                raise BankError("Стоимость должна быть положительной")
            if any(c.value == new_value for c in theme.cells):
                raise BankError(f"В теме уже есть вопрос за {new_value}")
            cell.value = new_value

        if new_question is not None:
            cell.question = new_question
        if new_answer is not None:
            cell.answer = new_answer
        if new_cat_in_bag is not None:
            cell.cat_in_bag = new_cat_in_bag
        if new_image is not None:
            cell.image = new_image or None

        theme.cells.sort(key=lambda c: c.value)
        return cell

    def set_cell_modifier(self, theme_name: str, value: int,
                        modifier: Optional[dict]) -> Cell:
        """Установить/снять модификатор у ячейки.

        modifier = None → снять модификатор
        modifier = dict → установить (обязательно поле 'type')

        Допустимые поля modifier: 'type' (строка), 'amount' (int, для
        plus_points / minus_points / steal_points / give_points).
        Дополнительные поля сохраняются как есть — на случай, если
        появятся новые типы модификаторов.
        """
        cell = self.get_cell(theme_name, value)
        if modifier is not None:
            if not isinstance(modifier, dict):
                raise BankError("modifier должен быть словарём")
            if not modifier.get("type"):
                raise BankError("modifier должен содержать поле 'type'")
        cell.modifier = modifier
        return cell


from state import Theme as StateTheme, Cell as StateCell

def to_state_themes(bank_themes, images_dir=None):
    """BankTheme → state.Theme.

    images_dir — папка с картинками (Path | str | None). Если путь
    в cell.image относительный, он склеивается с images_dir.
    Абсолютные пути и пути без images_dir остаются как есть.
    """
    from state import Theme as StateTheme, Cell as StateCell

    base = Path(images_dir) if images_dir is not None else None

    def _resolve_image(img: Optional[str]) -> Optional[str]:
        if not img:
            return None
        p = Path(img)
        if p.is_absolute():
            return str(p)
        if base is not None:
            return str(base / p)
        return img

    return [
        StateTheme(
            name=t.name,
            cells=[StateCell(
                theme=t.name,
                value=c.value,
                question=c.question,
                answer=c.answer,
                cat_in_bag=getattr(c, "cat_in_bag", False),
                modifier=getattr(c, "modifier", None),
                image=_resolve_image(getattr(c, "image", None)),
            ) for c in t.cells],
        )
        for t in bank_themes
    ]

def load_bank(path: Path = DEFAULT_PATH) -> list[StateTheme]:
    """Читает банк с диска и конвертирует в state.Theme.

    Принимает путь строкой. Путь None сюда не приходит —
    GameCore всегда передаёт state.bank_path, а main.py
    инициализирует его реальным значением.
    """
    bank = QuestionBank(Path(path))
    if not bank.themes:
        raise RuntimeError(f"Банк вопросов пуст: {path}")
    return to_state_themes(bank.themes)