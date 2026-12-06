"""The population model's window: the parameters of a haven of size 7 and the constants of the household rules on the
left, the chart and the report of its runs on the right (model.py, the isolated mode; full.py, the full one). The runs
go on in a thread, so the window stays live and a run can be stopped."""

from __future__ import annotations

import ast
import base64
import io
import queue
import threading
import tkinter as tk
import traceback
from tkinter import ttk
from typing import Any, List, Optional, Tuple

import pygame

from tools.population_model import full, model

ERROR_COLOUR = "#b00020"
PARAMETERS: List[Tuple[str, str, int, int, int, str]] = [  # label, key, default, lowest, highest, tooltip
    ("Population", 'population', model.ISOLATED_POPULATION, 10, 1_000_000,
     "People at the start, all single, their ages those of a people growing 2% a year."),
    ("Years", 'years', model.ISOLATED_YEARS, 1, 2000, "How long each run lasts."),
    ("Cap (stop at)", 'cap', model.ISOLATED_CAP, 100, 10_000_000,
     "A run stops when the population reaches this, and the report gives the moment. The runs slow down as the "
     "population grows (everybody who looks meets every single of the right looks)."),
    ("Runs", 'runs', model.ISOLATED_RUNS, 1, 6,  # one colour each in the chart
     "How many runs, each with its own seed: their differences are chance. Up to 6."),
    ("First seed", 'seed', 1, 0, 1_000_000_000,
     "The seed of the first run; the next runs take the following seeds. The same seed and values give the same run."),
]
TOOLTIP_DELAY = 400  # milliseconds over a field before its tooltip shows


class Tooltip:
    """A text that shows under a widget while the mouse rests on it."""

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget: tk.Widget = widget
        self.text: str = text
        self.pending: Optional[str] = None
        self.window: Optional[tk.Toplevel] = None
        widget.bind('<Enter>', lambda _event: self._schedule(), add='+')
        widget.bind('<Leave>', lambda _event: self._hide(), add='+')
        widget.bind('<ButtonPress>', lambda _event: self._hide(), add='+')

    def _schedule(self) -> None:
        self._hide()
        self.pending = self.widget.after(TOOLTIP_DELAY, self._show)

    def _show(self) -> None:
        self.pending = None
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry(f"+{self.widget.winfo_rootx() + 10}"
                                f"+{self.widget.winfo_rooty() + self.widget.winfo_height() + 4}")
        tk.Label(self.window, text=self.text, justify=tk.LEFT, wraplength=420, background="#ffffe8",
                 relief=tk.SOLID, borderwidth=1, padx=6, pady=4).pack()

    def _hide(self) -> None:
        if self.pending is not None:
            self.widget.after_cancel(self.pending)
            self.pending = None
        if self.window is not None:
            self.window.destroy()
            self.window = None


class Stopped(Exception):
    """The pilot of the window pressed Stop."""


class PopulationWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root: tk.Tk = root
        root.title("Stellar Wanderer - Population model")
        root.geometry("1560x820")
        self.messages: queue.Queue[Tuple[str, Any]] = queue.Queue()  # from the worker thread
        self.worker: Optional[threading.Thread] = None
        self.stop_asked: bool = False
        self.years: int = model.ISOLATED_YEARS  # of each run going on
        self.collective_house: bool = True  # of the runs going on
        self.full_mode: bool = False  # of the runs going on
        self.chart_picture: Optional[tk.PhotoImage] = None  # kept, or Tk forgets the picture
        self.chart_path: Optional[str] = None
        self._resize_pending: Optional[str] = None
        self._build_controls()
        self._build_results()
        root.bind('<Return>', lambda _event: self.start())
        root.after(100, self._poll)

    # region Layout
    def _build_controls(self) -> None:
        panel = ttk.Frame(self.root)
        panel.pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=6)
        population = ttk.LabelFrame(panel, text="Settlement of size 7")
        population.pack(side=tk.TOP, fill=tk.X)
        self.mode = tk.StringVar(value='isolated')
        for column, (value, text, tip) in enumerate((
                ('isolated', "Isolated", "On its own: nobody comes or goes, a job for all, a school and a university. "
                                         "Only the household rules (couples, births, deaths) act."),
                ('full', "Full", "A haven with the game's own code: it starts with its staff alone and the families "
                                 "of the staff come at size 7; then jobs, students who leave and return, the "
                                 "unemployed who leave, newcomers, quits. Population and cap do not apply: the game "
                                 "gives the people."))):
            button = ttk.Radiobutton(population, text=text, variable=self.mode, value=value, command=self._mode_changed)
            button.grid(row=0, column=column, sticky=tk.W, padx=6, pady=2)
            Tooltip(button, tip)
        self.parameters: dict[str, tk.StringVar] = {}
        self.fields: dict[str, ttk.Spinbox] = {}
        for row, (label, key, default, low, high, tip) in enumerate(PARAMETERS, start=1):
            name = ttk.Label(population, text=label, cursor='question_arrow')
            name.grid(row=row, column=0, sticky=tk.W, padx=6, pady=2)
            variable = tk.StringVar(value=str(default))
            field = ttk.Spinbox(population, textvariable=variable, from_=low, to=high, width=12)
            field.grid(row=row, column=1, sticky=tk.W, padx=6, pady=2)
            Tooltip(name, tip)
            Tooltip(field, tip)
            self.parameters[key] = variable
            self.fields[key] = field

        self.house = tk.BooleanVar(value=True)
        house = ttk.Checkbutton(population, text="Collective house", variable=self.house)
        house.grid(row=len(PARAMETERS) + 1, column=0, columnspan=2, sticky=tk.W, padx=6, pady=2)
        Tooltip(house, "With a collective house (a haven has one) the children raised by the Community stay, as residents. "
                       "Without one (a portal base) they are born elsewhere and are not part of the population.")

        constants = ttk.LabelFrame(panel, text="Constants of the rules (household.py, person.py)")
        constants.pack(side=tk.TOP, fill=tk.X, pady=(10, 0))
        self.constants: dict[str, tk.StringVar] = {}
        for row, (_module, name) in enumerate(model.TUNABLE):
            label = ttk.Label(constants, text=name, cursor='question_arrow')
            label.grid(row=row, column=0, sticky=tk.W, padx=6, pady=2)
            variable = tk.StringVar(value=repr(model.GAME_VALUES[name]))
            field = ttk.Entry(constants, textvariable=variable, width=12)
            field.grid(row=row, column=1, sticky=tk.W, padx=6, pady=2)
            Tooltip(label, model.EXPLANATIONS[name])
            Tooltip(field, model.EXPLANATIONS[name])
            ttk.Label(constants, text=f"game {model.GAME_VALUES[name]!r}", foreground="#666666").grid(
                row=row, column=2, sticky=tk.W, padx=6, pady=2)
            self.constants[name] = variable
        ttk.Button(constants, text="Game values", command=self._game_values).grid(
            row=len(model.TUNABLE), column=0, columnspan=3, sticky=tk.W, padx=6, pady=6)

        buttons = ttk.Frame(panel)
        buttons.pack(side=tk.TOP, fill=tk.X, pady=(12, 0))
        self.run_button = ttk.Button(buttons, text="Run", command=self.start)
        self.run_button.pack(side=tk.LEFT)
        self.stop_button = ttk.Button(buttons, text="Stop", command=self._ask_stop, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=8)
        self.progress = ttk.Progressbar(panel, mode='determinate')
        self.progress.pack(side=tk.TOP, fill=tk.X, pady=(10, 0))
        self.status = ttk.Label(panel, text="", wraplength=360, justify=tk.LEFT)
        self.status.pack(side=tk.TOP, anchor=tk.W, pady=(6, 0))
        ttk.Label(panel, text="Isolated: a settlement of size 7 with a school and a university, a job for all, nobody "
                              "leaves or comes, every child stays (without a house, not the Community's); the runs use "
                              "the seeds from the first seed on, and stop at the cap. Full: the game's own code on a "
                              "haven that starts with its staff alone, then the families come.", wraplength=360,
                  justify=tk.LEFT, foreground="#666666").pack(side=tk.BOTTOM, anchor=tk.W)

    def _build_results(self) -> None:
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8), pady=6)
        self.canvas = tk.Canvas(self.notebook, background="#ffffff", highlightthickness=0)
        self.notebook.add(self.canvas, text="Chart")
        self.canvas.bind('<Configure>', lambda _event: self._resize_later())
        frame = ttk.Frame(self.notebook)
        self.notebook.add(frame, text="Report")
        self.report = tk.Text(frame, font=("Consolas", 10), wrap=tk.NONE, state=tk.DISABLED)
        vertical = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.report.yview)
        horizontal = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=self.report.xview)
        self.report.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        horizontal.pack(side=tk.BOTTOM, fill=tk.X)
        vertical.pack(side=tk.RIGHT, fill=tk.Y)
        self.report.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    # endregion

    # region Running
    def _mode_changed(self) -> None:
        """The full mode takes its people and its end from the game."""
        state = tk.DISABLED if self.mode.get() == 'full' else tk.NORMAL
        for key in ('population', 'cap'):
            self.fields[key].configure(state=state)

    def _game_values(self) -> None:
        for name, variable in self.constants.items():
            variable.set(repr(model.GAME_VALUES[name]))

    def _read(self) -> Optional[dict[str, int]]:
        """The parameters, with the constants set in the rules; None (and the reason shown) if a field is wrong."""
        values: dict[str, int] = {}
        for label, key, _default, low, _high, _tip in PARAMETERS:
            try:
                values[key] = int(self.parameters[key].get().replace(',', '').replace('_', ''))
            except ValueError:
                self._say(f"{label}: not a whole number.", error=True)
                return None
            if values[key] < low:
                self._say(f"{label}: at least {low}.", error=True)
                return None
        values['runs'] = min(values['runs'], PARAMETERS[3][4])
        for name, variable in self.constants.items():
            try:
                value: Any = ast.literal_eval(variable.get())
            except (ValueError, SyntaxError):
                self._say(f"{name}: not a value ({variable.get()!r}).", error=True)
                return None
            if type(value) is not type(model.GAME_VALUES[name]) \
                    and not (isinstance(value, (int, float)) and isinstance(model.GAME_VALUES[name], (int, float))):
                self._say(f"{name}: should be like {model.GAME_VALUES[name]!r}.", error=True)
                return None
            model.set_constant(name, value)
        return values

    def start(self) -> None:
        if self.worker is not None:
            return
        values = self._read()
        if values is None:
            return
        self.stop_asked = False
        self.collective_house = self.house.get()  # read here: the worker thread must not touch Tk
        self.full_mode = self.mode.get() == 'full'
        self.years = values['years']
        self.run_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        self.progress.configure(maximum=values['runs'] * values['years'], value=0)
        self._write((full.header(values['years'], values['runs'], self.house.get()) if self.full_mode
                     else model.header(values['population'], values['years'], values['cap'], values['runs'],
                                       self.house.get())) + "\n")
        self.worker = threading.Thread(target=self._work, args=(values,), daemon=True)
        self.worker.start()

    def _ask_stop(self) -> None:
        self.stop_asked = True
        self._say("Stopping...")

    def _work(self, values: dict[str, int]) -> None:
        """In the worker thread: the runs, each told to the window as it ends."""
        results: List[model.IslandRun] = []
        try:
            for index in range(values['runs']):
                def progress(year: int, size: int, index: int = index) -> None:
                    if self.stop_asked:
                        raise Stopped()
                    self.messages.put(('progress', (index, year, size)))
                if self.full_mode:
                    result = full.run_full(values['seed'] + index, values['years'], progress,
                                           self.collective_house)
                else:
                    result = model.run_isolated(values['seed'] + index, values['population'], values['years'],
                                                values['cap'], progress, self.collective_house)
                results.append(result)
                self.messages.put(('run', result))
            self.messages.put(('done', (results, values['cap'], False)))
        except Stopped:
            self.messages.put(('done', (results, values['cap'], True)))
        except Exception as error:  # the window stays open, whatever the rules do with odd values
            traceback.print_exc()
            self.messages.put(('error', error))

    def _poll(self) -> None:
        """Takes the worker's messages, in the window's thread."""
        last_progress: Optional[Tuple[int, int, int]] = None
        try:
            while True:
                kind, content = self.messages.get_nowait()
                if kind == 'progress':
                    last_progress = content
                elif kind == 'run':
                    self._write("\n" + (full.report_full(content) if self.full_mode
                                        else model.report_isolated(content)) + "\n")
                elif kind == 'done':
                    self._finish(*content)
                elif kind == 'error':
                    self._end()
                    self._say(f"The run failed: {content}", error=True)
        except queue.Empty:
            pass
        if last_progress is not None and self.worker is not None:
            index, year, size = last_progress
            self.progress.configure(value=index * self.years + year)
            self._say(f"Run {index + 1}: year {year}, {size:,} people.")
        self.root.after(100, self._poll)

    def _finish(self, results: List[model.IslandRun], cap: int, stopped: bool) -> None:
        self._end()
        if not results:
            self._say("Stopped before a run ended.")
            return
        model.chart_isolated(results, cap, model.CHART)
        self.chart_path = model.CHART
        self._show_chart()
        self._say(("Stopped: the chart shows the runs that ended. " if stopped else "Done. ")
                  + f"Chart saved in {model.CHART}")

    def _end(self) -> None:
        self.worker = None
        self.run_button.configure(state=tk.NORMAL)
        self.stop_button.configure(state=tk.DISABLED)
    # endregion

    # region Showing
    def _resize_later(self) -> None:
        """Fits the chart to the tab once the resizing pauses."""
        if self._resize_pending is not None:
            self.root.after_cancel(self._resize_pending)
        self._resize_pending = self.root.after(200, self._show_chart)

    def _show_chart(self) -> None:
        self._resize_pending = None
        if self.chart_path is None:
            return
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width < 50 or height < 50:
            return
        image = pygame.image.load(self.chart_path)
        scale = min(width / image.get_width(), height / image.get_height())
        image = pygame.transform.smoothscale(image, (int(image.get_width() * scale), int(image.get_height() * scale)))
        data = io.BytesIO()
        pygame.image.save(image, data, 'chart.png')
        self.chart_picture = tk.PhotoImage(data=base64.b64encode(data.getvalue()))
        self.canvas.delete('all')
        self.canvas.create_image(width // 2, height // 2, image=self.chart_picture)

    def _write(self, text: str) -> None:
        self.report.configure(state=tk.NORMAL)
        self.report.insert(tk.END, text)
        self.report.see(tk.END)
        self.report.configure(state=tk.DISABLED)

    def _say(self, text: str, error: bool = False) -> None:
        self.status.configure(text=text, foreground=ERROR_COLOUR if error else "")
    # endregion


def run() -> None:
    root = tk.Tk()
    PopulationWindow(root)
    root.mainloop()
