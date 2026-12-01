@echo off
rem Opens the population model: a closed population under the game's household rules, with its parameters.
cd /d "%~dp0..\.."
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m tools.population_model
) else (
    start "" pythonw -m tools.population_model
)
