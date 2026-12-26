"""Реестр модификаторов и их обработчики.

Каждый модификатор — подкласс ModifierHandler. Чтобы добавить новый:

    1. Создать класс-наследник с полем `needs_target` (по умолчанию False).
    2. Реализовать метод `apply(state, modifier_data, responder, target)`,
       который меняет `state.players[...].score` и возвращает строку-
       описание произошедшего (её покажет визуализатор).
    3. Добавить класс в REGISTRY под уникальным именем — тем самым,
       которое указано в JSON в поле `modifier.type`.

Визуализаторы про конкретные типы ничего не знают: они лишь смотрят
на `cell.modifier` (это модификатор?) и на `modifier["type"]`, если
хотят изменить подпись.
"""
from __future__ import annotations

from typing import Any, Dict, Optional


class ModifierHandler:
    """Базовый обработчик. Наследники определяют needs_target и apply."""

    needs_target: bool = False
    label: str = ""                 # ← человекочитаемое название для редактора
    params: tuple = ()              # ← какие параметры принимает

    @classmethod
    def apply(cls, state, modifier_data: Dict[str, Any],
              responder: str, target: Optional[str]) -> str:
        raise NotImplementedError


class PlusToMinusHandler(ModifierHandler):
    """Текущее количество очков игрока умножается на -1."""
    label = "Плюс на минус"
    params = ()
    needs_target = False

    @classmethod
    def apply(cls, state, modifier_data, responder, target):
        player = state.players[responder]
        old = player.score
        player.score = -old
        return f"{responder}: {old} → {player.score}"


class PlusPointsHandler(ModifierHandler):
    """+N баллов игроку (N в modifier_data['amount'])."""
    label = "Плюс N баллов"
    params = ("amount",)
    needs_target = False

    @classmethod
    def apply(cls, state, modifier_data, responder, target):
        amount = int(modifier_data.get("amount", 0))
        player = state.players[responder]
        player.score += amount
        return f"{responder}: +{amount} → {player.score}"


class MinusPointsHandler(ModifierHandler):
    """-N баллов игроку."""
    label = "Минус N баллов"
    params = ("amount",)
    needs_target = False

    @classmethod
    def apply(cls, state, modifier_data, responder, target):
        amount = int(modifier_data.get("amount", 0))
        player = state.players[responder]
        player.score -= amount
        return f"{responder}: -{amount} → {player.score}"


class StealPointsHandler(ModifierHandler):
    """Забери N баллов у другого игрока (у жертвы может уйти в минус)."""
    label = "Забери N баллов у другого игрока"
    params = ("amount",)
    needs_target = True

    @classmethod
    def apply(cls, state, modifier_data, responder, target):
        if target is None:
            raise ValueError("steal_points требует target")
        amount = int(modifier_data.get("amount", 0))
        r = state.players[responder]
        t = state.players[target]
        r.score += amount
        t.score -= amount
        return (f"{responder} забирает {amount} у {target}: "
                f"{responder} → {r.score}, {target} → {t.score}")


class GivePointsHandler(ModifierHandler):
    """Отдай N баллов другому игроку."""
    label = "Отдай N баллов другому игроку"
    params = ("amount",)
    needs_target = True

    @classmethod
    def apply(cls, state, modifier_data, responder, target):
        if target is None:
            raise ValueError("give_points требует target")
        amount = int(modifier_data.get("amount", 0))
        r = state.players[responder]
        t = state.players[target]
        r.score -= amount
        t.score += amount
        return (f"{responder} отдаёт {amount} игроку {target}: "
                f"{responder} → {r.score}, {target} → {t.score}")


class ManualHandler(ModifierHandler):
    """Модификатор без запрограммированной механики.

    Ничего не меняет в state — просто возвращает описание, ведущий
    разбирается сам. Описание берётся из `state.current_cell.question`.
    """
    label = "Ручной (без механики)"
    params = ()
    needs_target = False

    @classmethod
    def apply(cls, state, modifier_data, responder, target):
        cell = state.current_cell
        text = cell.question if cell is not None else modifier_data.get("description", "?")
        return f"Модификатор для {responder}: «{text}». Ведущий решает эффект."


REGISTRY = {
    "plus_to_minus": PlusToMinusHandler,
    "plus_points":   PlusPointsHandler,
    "minus_points":  MinusPointsHandler,
    "steal_points":  StealPointsHandler,
    "give_points":   GivePointsHandler,
    "manual":        ManualHandler,
}


def get_handler(modifier_data: Dict[str, Any]) -> ModifierHandler:
    mtype = modifier_data.get("type")
    if not mtype:
        raise ValueError("В модификаторе отсутствует поле 'type'")
    handler = REGISTRY.get(mtype)
    if handler is None:
        raise ValueError(f"Неизвестный тип модификатора: {mtype!r}")
    return handler


def needs_target(modifier_data: Dict[str, Any]) -> bool:
    return get_handler(modifier_data).needs_target