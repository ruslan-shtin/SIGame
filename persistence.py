"""Сериализация и десериализация состояния игры.

Сохраняем всё, что нужно для продолжения партии:
    * игроки + счета
    * темы + ячейки (question, answer, used, cat_in_bag, modifier, image)
    * текущая фаза
    * current_cell (как (theme, value) — а не объект)
    * current_responder
    * wrong_responders
    * bank_path

Не сохраняем: `error`, `info` (это временные сообщения текущего шага).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from state import GameState, Phase, Player, Theme, Cell


SAVE_VERSION = 1


# ======================================================================
#  Сохранение
# ======================================================================

def save_game(state: GameState, path: Path) -> None:
    """Сохранить состояние игры в JSON-файл."""
    payload: Dict[str, Any] = {
        "version": SAVE_VERSION,
        "phase": state.phase.name,
        "players": [
            {"name": p.name, "score": p.score}
            for p in state.players.values()
        ],
        "themes": [
            {
                "name": t.name,
                "cells": [
                    {
                        "theme": c.theme,
                        "value": c.value,
                        "question": c.question,
                        "answer": c.answer,
                        "used": c.used,
                        "cat_in_bag": c.cat_in_bag,
                        "modifier": c.modifier,
                        "image": c.image,
                    }
                    for c in t.cells
                ],
            }
            for t in state.themes
        ],
        "current_cell": (
            {"theme": state.current_cell.theme,
             "value": state.current_cell.value}
            if state.current_cell is not None else None
        ),
        "current_responder": state.current_responder,
        "wrong_responders": sorted(state.wrong_responders),
        "bank_path": state.bank_path,
    }

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# ======================================================================
#  Загрузка
# ======================================================================

def load_game(path: Path) -> GameState:
    """Загрузить состояние игры из JSON-файла.

    Raises:
        ValueError — файл не найден, невалиден, не соответствует схеме.
    """
    path = Path(path)
    if not path.exists():
        raise ValueError(f"Файл не найден: {path}")

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"Некорректный JSON: {e}")

    if not isinstance(data, dict):
        raise ValueError("Файл не является JSON-объектом")

    version = data.get("version", 1)
    if version != SAVE_VERSION:
        raise ValueError(f"Неподдерживаемая версия сохранения: {version}")

    # --- phase ---
    phase_name = data.get("phase")
    if not phase_name:
        raise ValueError("В файле отсутствует поле 'phase'")
    try:
        phase = Phase[phase_name]
    except KeyError:
        raise ValueError(f"Неизвестная фаза: {phase_name}")
    if phase == Phase.SETUP:
        raise ValueError("Нельзя загрузить игру в фазе SETUP")

    # --- players ---
    players_data = data.get("players", [])
    if not isinstance(players_data, list):
        raise ValueError("Поле 'players' должно быть списком")
    players: Dict[str, Player] = {}
    for pd in players_data:
        name = pd.get("name")
        if not name:
            raise ValueError("Игрок без имени")
        if name in players:
            raise ValueError(f"Дубликат игрока: {name!r}")
        players[name] = Player(name, int(pd.get("score", 0)))
    if not players:
        raise ValueError("В файле нет игроков")

    # --- themes ---
    themes_data = data.get("themes", [])
    if not isinstance(themes_data, list) or not themes_data:
        raise ValueError("В файле нет тем")
    themes: List[Theme] = []
    for td in themes_data:
        tname = td.get("name")
        if not tname:
            raise ValueError("Тема без имени")
        cells: List[Cell] = []
        for cd in td.get("cells", []):
            cells.append(Cell(
                theme=cd.get("theme", tname),
                value=int(cd["value"]),
                question=cd.get("question", ""),
                answer=cd.get("answer", ""),
                used=bool(cd.get("used", False)),
                cat_in_bag=bool(cd.get("cat_in_bag", False)),
                modifier=cd.get("modifier"),
                image=cd.get("image"),
            ))
        themes.append(Theme(name=tname, cells=cells))

    # --- current_cell: найти по (theme, value) в themes ---
    current_cell: Optional[Cell] = None
    cc_data = data.get("current_cell")
    if cc_data is not None:
        cc_theme = cc_data.get("theme")
        cc_value = cc_data.get("value")
        found = None
        for t in themes:
            if t.name == cc_theme:
                for c in t.cells:
                    if c.value == cc_value:
                        found = c
                        break
                break
        if found is None:
            raise ValueError(
                f"current_cell ({cc_theme}/{cc_value}) не найдена в темах"
            )
        current_cell = found

    # --- current_responder ---
    current_responder = data.get("current_responder")
    if current_responder is not None and current_responder not in players:
        raise ValueError(
            f"current_responder {current_responder!r} отсутствует среди игроков"
        )

    # --- wrong_responders ---
    wrong_list = data.get("wrong_responders", [])
    if not isinstance(wrong_list, list):
        raise ValueError("Поле 'wrong_responders' должно быть списком")
    wrong_responders = set(wrong_list)
    for w in wrong_responders:
        if w not in players:
            raise ValueError(
                f"wrong_responders: {w!r} отсутствует среди игроков"
            )

    return GameState(
        players=players,
        themes=themes,
        phase=phase,
        current_cell=current_cell,
        current_responder=current_responder,
        wrong_responders=wrong_responders,
        error=None,
        info=None,
        bank_path=data.get("bank_path"),
    )