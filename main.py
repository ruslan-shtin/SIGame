import sys
import tkinter as tk

from core import GameCore
from controller import Controller
from question_bank import load_bank
from visualizers.terminal import TerminalVisualizer
from visualizers.gui import GUIVisualizer

def run_terminal():
    core = GameCore(load_bank)
    vis  = TerminalVisualizer()
    # ctrl = Controller(core, vis)
    # vis.attach_controller(ctrl)          # визуализатору нужен контроллер для команд
    Controller(core, vis)
    vis.run()

def run_gui():
    root = tk.Tk()
    core = GameCore(load_bank)
    vis  = GUIVisualizer(root)
    Controller(core, vis)
    vis.run()

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "cli"
    (run_gui if mode == "gui" else run_terminal)()