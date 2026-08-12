# -*- coding: utf-8 -*-
import os
import sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import tkinter as tk

from src.config import settings
from src.llm import LLM


def main():
    from src.brain import Brain
    from src.bridge import BotBridge
    from src.ui import App

    root = tk.Tk()
    llm = LLM(settings.model_path, settings.n_gpu_layers, settings.n_ctx, settings.n_threads)
    bridge = BotBridge(on_message=None)
    app = App(root, bridge, llm, brain=None)
    bridge.on_message = app.on_bridge_message
    brain = Brain(llm, bridge, app.log)
    app.brain = brain
    bridge.start()
    brain.start()
    root.mainloop()


if __name__ == "__main__":
    main()