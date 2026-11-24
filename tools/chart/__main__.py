"""Opens the chart window. Run from the project root: `python -m tools.chart` (or double-click chart.bat)."""

import os
import sys

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from tools.chart.window import run  # noqa: E402

run()
