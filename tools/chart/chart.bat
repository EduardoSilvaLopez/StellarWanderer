@echo off
rem Opens the chart of the universe: a seed and a date, and the tree of entities, systems, worlds and settlements.
cd /d "%~dp0..\.."
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m tools.chart
) else (
    start "" pythonw -m tools.chart
)
