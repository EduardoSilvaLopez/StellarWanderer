"""The chart window: the seed and the date at the top, and under them the tree of the universe (see model.py). The
levels open when clicked: entities, their systems, the worlds of a system, the settlements of a world."""

from __future__ import annotations

import time
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import ttk
from typing import Any, Optional

from tools.chart import model
from universe.society.politics.expansion_history import HORIZON, SOL_FOUNDED
from universe.structure.constants import EPOCH

LEGEND = ("Settlements include the portal base, which is none of the classes. Size is the sum of the sizes of the "
          "settlements. Classes by size: Outpost 1-6, Haven 7-12, City 13-18, Metropolis 19-24, Megapolis 25+.")
ERROR_COLOUR = "#b00020"


class ChartWindow:
    def __init__(self, root: tk.Tk) -> None:
        self.root: tk.Tk = root
        root.title("Stellar Wanderer - Chart")
        root.geometry("1700x860")
        self.chart: Optional[model.Chart] = None
        self._rows: dict[str, model.Row] = {}  # the rows of the tree, by item
        self._opened: set[str] = set()  # the items whose children are already in the tree
        self._sorted_by: Optional[tuple[str, bool]] = None  # the column and whether it is descending
        self._build_controls()
        self._build_tree()
        ttk.Label(root, text=LEGEND).pack(side=tk.BOTTOM, anchor=tk.W, padx=8, pady=4)
        root.bind('<Return>', lambda _event: self.show())

    # region Layout
    def _build_controls(self) -> None:
        bar = ttk.Frame(self.root)
        bar.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)
        seeds: list[int] = model.known_seeds()
        self.seed_var = tk.StringVar(value=str(model.default_seed()))
        ttk.Label(bar, text="Seed").pack(side=tk.LEFT)
        ttk.Combobox(bar, textvariable=self.seed_var, values=[str(seed) for seed in seeds], width=10).pack(
            side=tk.LEFT, padx=(4, 16))
        ttk.Label(bar, text="Date (year, month, day)").pack(side=tk.LEFT)
        self.year_var = tk.StringVar(value=str(EPOCH.year))
        self.month_var = tk.StringVar(value=str(EPOCH.month))
        self.day_var = tk.StringVar(value=str(EPOCH.day))
        for variable, low, high, width in ((self.year_var, SOL_FOUNDED.year, HORIZON.year, 5),
                                           (self.month_var, 1, 12, 3), (self.day_var, 1, 31, 3)):
            ttk.Spinbox(bar, textvariable=variable, from_=low, to=high, width=width).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(bar, text="Show", command=self.show).pack(side=tk.LEFT, padx=16)
        self.status = ttk.Label(bar, text="")
        self.status.pack(side=tk.LEFT)

    def _build_tree(self) -> None:
        frame = ttk.Frame(self.root)
        frame.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8)
        keys: list[str] = [column.key for column in model.COLUMNS]
        self.tree = ttk.Treeview(frame, columns=keys, selectmode='browse')
        self.tree.heading('#0', text="Name", command=lambda: self._sort('#0'))
        self.tree.column('#0', width=300, stretch=False)
        for column in model.COLUMNS:
            self.tree.heading(column.key, text=column.heading, command=lambda key=column.key: self._sort(key))
            self.tree.column(column.key, width=column.width, stretch=False, anchor=tk.E if column.numeric else tk.W)
        vertical = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.tree.yview)
        horizontal = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        horizontal.pack(side=tk.BOTTOM, fill=tk.X)
        vertical.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewOpen>>', lambda _event: self._open(self.tree.focus()))
    # endregion

    # region Showing a galaxy
    def _say(self, text: str, error: bool = False) -> None:
        self.status.configure(text=text, foreground=ERROR_COLOUR if error else "")

    def _busy(self, text: str) -> None:
        self._say(text)
        self.root.configure(cursor='watch')
        self.root.update_idletasks()

    def _date(self) -> Optional[datetime]:
        """The date asked for, or None (and the reason in the status) if it is no date or outside the history."""
        try:
            date = datetime(int(self.year_var.get()), int(self.month_var.get()), int(self.day_var.get()))
        except ValueError:
            self._say("That is not a date.", error=True)
            return None
        if not SOL_FOUNDED <= date <= HORIZON:
            self._say(f"The date must be from {model.day(SOL_FOUNDED)} to {model.day(HORIZON)}: the history ends there.",
                      error=True)
            return None
        return date

    def show(self) -> None:
        try:
            seed: int = int(self.seed_var.get())
        except ValueError:
            self._say("The seed must be a whole number.", error=True)
            return
        date: Optional[datetime] = self._date()
        if date is None:
            return
        self._busy(f"Making the galaxy of seed {seed} at {model.day(date)}...")
        started: float = time.perf_counter()
        try:
            self.chart = model.Chart(seed, date)
            self.tree.delete(*self.tree.get_children())
            self._rows.clear()
            self._opened.clear()
            for row in self.chart.entity_rows():
                self._insert('', row)
        except Exception as error:  # the window stays open, whatever the galaxy does
            traceback.print_exc()
            self._say(f"Failed: {error}", error=True)
            return
        finally:
            self.root.configure(cursor='')
        systems: int = len(self.chart.history.all_systems)
        self._say(f"Seed {seed}, {model.day(date)}: {systems:,} systems ({time.perf_counter() - started:.1f} s).")
    # endregion

    # region The tree
    def _insert(self, parent: str, row: model.Row) -> None:
        values: list[str] = [self._text(row.cells.get(column.key)) for column in model.COLUMNS]
        item: str = self.tree.insert(parent, tk.END, text=row.name, values=values)
        self._rows[item] = row
        if row.children is not None:
            self.tree.insert(item, tk.END, text="...")  # a place holder, so that the item can be opened

    @staticmethod
    def _text(value: Any) -> str:
        if value is None:
            return ""
        return f"{value:,}" if isinstance(value, int) else str(value)

    def _open(self, item: str) -> None:
        """Puts under an item what it opens into, the first time it is opened."""
        row: Optional[model.Row] = self._rows.get(item)
        if row is None or row.children is None or item in self._opened:
            return
        self._opened.add(item)
        self._busy(f"Opening {row.name}...")
        try:
            children: list[model.Row] = row.children()
            self.tree.delete(*self.tree.get_children(item))
            for child in children:
                self._insert(item, child)
            if self._sorted_by is not None:
                self._sort_under(item, *self._sorted_by)
        except Exception as error:
            traceback.print_exc()
            self._say(f"Failed to open {row.name}: {error}", error=True)
            return
        finally:
            self.root.configure(cursor='')
        self._say("")

    def _sort(self, key: str) -> None:
        """Sorts every level by a column; the same column again reverses it."""
        descending: bool = self._sorted_by == (key, False)
        self._sorted_by = (key, descending)
        for parent in ['', *self._opened]:
            self._sort_under(parent, key, descending)

    def _sort_under(self, parent: str, key: str, descending: bool) -> None:
        numeric: bool = key != '#0' and next(column for column in model.COLUMNS if column.key == key).numeric
        items: list[str] = [item for item in self.tree.get_children(parent) if item in self._rows]

        def sort_key(item: str) -> tuple[bool, Any]:
            row: model.Row = self._rows[item]
            value: Any = row.name.lower() if key == '#0' else row.cells.get(key)
            return value is None, (value if value is not None else (0 if numeric else ""))

        present: list[str] = [item for item in items if sort_key(item)[0] is False]
        absent: list[str] = [item for item in items if sort_key(item)[0] is True]
        ordered: list[str] = sorted(present, key=sort_key, reverse=descending) + absent  # the empty ones stay last
        for index, item in enumerate(ordered):
            self.tree.move(item, parent, index)
    # endregion


def run() -> None:
    root = tk.Tk()
    ChartWindow(root)
    root.mainloop()
