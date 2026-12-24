"""Абстрактный визуализатор — контракт представления.

Визуализатор получает готовый снимок `GameState` от контроллера
после каждой команды и отрисовывает его. Всё остальное — как
именно рисовать, откуда брать ввод, нужен ли собственный цикл —
дело конкретных реализаций: `TerminalVisualizer`,
`GUIVisualizer`, будущих «лог-визуализаторов» и т. п.

Ключевое правило: `render` не мутирует `state`. Если визуализатору
нужно что-то изменить в мире, он обращается к контроллеру и шлёт
новую команду.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from state import GameState

if TYPE_CHECKING:
    from controller import Controller

__all__ = ["Visualizer"]


class Visualizer(ABC):
    """Единственный контракт, который должен выполнить любой UI.

    Наследование обязательно (для type-checker'а и для явности):
    контроллер типизирован как `Visualizer`, так что `FakeVisualizer`
    в тестах либо наследуется от этого класса, либо объявляется
    duck-typed с подавлением типа.
    """

    @abstractmethod
    def render(self, state: GameState) -> None:
        """Отрисовать текущее состояние игры.

        Вызывается контроллером после каждой команды (`core.apply`).
        Визуализатор получает **уже изменённый** state — мутировать
        его не должен. Если визуализатору нужно что-то сделать в
        ответ на событие (перерисовать доску, показать ошибку,
        перейти в другую «страницу»), он решает это сам, глядя на
        `state.phase` / `state.error` / `state.current_cell`.

        Для визуализатора «только вывод» (лог, буфер для тестов)
        реализация может быть в одну строку:

            def render(self, state):
                self.log.append(dump(state))
        """
        ...

    def attach_controller(self, controller: Controller) -> None:
        """Опциональная привязка контроллера — по умолчанию no-op.

        Визуализаторам, которые сами читают ввод (терминал, GUI),
        нужен обратный указатель, чтобы из обработчиков ввода
        вызывать `controller.execute(cmd)`:

            class TerminalVisualizer(Visualizer):
                def attach_controller(self, controller):
                    self.controller = controller

        Визуализаторам «только вывод» (лог, буфер для тестов)
        контроллер не нужен — для них этот метод ничего не делает.

        Контроллер вызывает `attach_controller(self)` в своём
        `__init__`, поэтому подкласс, не переопределивший метод,
        просто получит no-op (а не `AttributeError`).
        """