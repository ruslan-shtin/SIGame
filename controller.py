"""Контроллер — единственный мост между UI и ядром.

Задача одна: принять команду от визуализатора, прогнать через ядро,
отдать обновлённое состояние обратно визуализатору на отрисовку.

Никакой игровой логики, никаких проверок — всё это в `core.py`.
"""
from __future__ import annotations

from core import GameCore
from visualizers.base import Visualizer


class Controller:
    def __init__(self, core: GameCore, visualizer: Visualizer):
        self.core = core
        self.visualizer = visualizer

        # Визуализатору нужен обратный указатель, чтобы из своих
        # обработчиков ввода (кнопка/строка) вызывать self.controller.execute(cmd).
        # Делаем это здесь, чтобы main.py не помнил про attach.
        attach = getattr(visualizer, "attach_controller", None)
        if callable(attach):
            attach(self)

    def execute(self, cmd) -> None:
        """Применить команду и показать результат."""
        state = self.core.apply(cmd)
        self.visualizer.render(state)