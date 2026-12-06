"""Opens the population model's window, or with arguments runs a mode in the console.

From the project root:
    python -m tools.population_model            the window (or double-click population_model.bat)
    python -m tools.population_model world [--birth-rate R]   the whole population: growth, Family share, couples
    python -m tools.population_model calibrate                the birth rate that gives GROWTH
    python -m tools.population_model isolated [--population N] [--years Y] [--cap C] [--runs R] [--seed S]
                                              [--collective-house yes|no] [--set NAME=VALUE] [--chart PATH]
                                              a settlement of size 7 on its own (school, university, work for all,
                                              nobody comes or goes), as the window runs it (default: with a house)
    python -m tools.population_model full [--years Y] [--runs R] [--seed S] [--collective-house yes|no]
                                          [--set NAME=VALUE] [--chart PATH]
                                          a haven with the game's own staffing and residents code (jobs, students,
                                          newcomers, everything): its staff alone, then the families come at size 7
"""

import os
import sys

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import main  # noqa: E402,F401  (first: it loads the packages in the order the game does)

if len(sys.argv) > 1:
    from tools.population_model.model import main_command  # noqa: E402
    main_command()
else:
    from tools.population_model.window import run  # noqa: E402
    run()
