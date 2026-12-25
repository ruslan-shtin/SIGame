# tests/test_controller.py
from core import GameCore
from commands import AddPlayer, StartGame
from controller import Controller
from state import Phase, Theme, Cell

from visualizers.base import Visualizer


class FakeVisualizer(Visualizer):
    def __init__(self):
        self.states = []

    def render(self, state):
        self.states.append(state)


def fake_bank(path=None):
    return [Theme("Космос", [Cell("Космос", 100, "?", "!")])]


def test_controller_propagates_state():
    vis = FakeVisualizer()
    core = GameCore(fake_bank)
    Controller(core, vis)

    assert vis.states == []                       # render ещё не звался

    ctrl = Controller(core, vis)                  # пересоздали, чтобы получить ссылку
    ctrl.execute(AddPlayer("Аня"))
    assert len(vis.states) == 1
    assert "Аня" in vis.states[-1].players

    ctrl.execute(StartGame())
    assert vis.states[-1].phase == Phase.BOARD