"""Small, consistent report windows used by the CutCaption workbench."""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..release.tables import save_csv


class Report:
    def __init__(self, parent, title, geometry="940x620"):
        self.window = tk.Toplevel(parent)
        self.window.title(title)
        self.window.geometry(geometry)
        self.window.minsize(580, 370)
        self.window.transient(parent)
        self.filters = ttk.Frame(self.window, padding=(12, 10))
        self.filters.pack(fill="x")
        self.summary = tk.StringVar(self.window)
        ttk.Label(self.window, textvariable=self.summary, padding=(12, 0, 12, 8)).pack(fill="x")
        self.data = ttk.Frame(self.window, padding=(12, 0, 12, 0))
        self.data.pack(fill="both", expand=True)
        self.tools = ttk.Frame(self.window, padding=12)
        self.tools.pack(fill="x")
        self.status = tk.StringVar(self.window)
        self.close_button = self.button("Close", self.window.destroy)
        ttk.Label(self.tools, textvariable=self.status, wraplength=320).pack(side="left")

    def button(self, name, command):
        button = ttk.Button(self.tools, text=name, command=command)
        button.pack(side="right", padx=(4, 0))
        return button

    def message(self, error):
        self.status.set(str(error))

    def save(self, name, contents):
        path = filedialog.asksaveasfilename(
            parent=self.window, initialfile=name, defaultextension=".csv", filetypes=[("CSV", "*.csv")],
        )
        if path:
            try:
                save_csv(path, contents)
            except OSError as error:
                messagebox.showerror("Report was not saved", str(error), parent=self.window)
            else:
                self.status.set("Table saved.")


class Table:
    def __init__(self, parent, columns, *, height=12, select=None, activate=None):
        self.rows = ()
        holder = ttk.Frame(parent)
        holder.pack(fill="both", expand=True)
        keys = [str(i) for i in range(len(columns))]
        self.tree = ttk.Treeview(holder, columns=keys, show="headings", height=height, selectmode="browse")
        bar = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)
        horizontal = ttk.Scrollbar(holder, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=bar.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        for key, (label, width) in zip(keys, columns, strict=True):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, minwidth=max(44, width // 2))
        if select:
            self.tree.bind("<<TreeviewSelect>>", lambda _: select(self.selection()))
        if activate:
            self.tree.bind("<Double-1>", lambda _: activate())
            self.tree.bind("<Return>", lambda _: activate())

    def replace(self, rows, display):
        self.rows = tuple(rows)
        items = self.tree.get_children()
        if items:
            self.tree.delete(*items)
        for i, row in enumerate(self.rows):
            self.tree.insert("", "end", iid=str(i), values=display(row))

    def selection(self):
        selected = self.tree.selection()
        if selected:
            index = int(selected[0])
            return self.rows[index] if index < len(self.rows) else None
        return None


def subsection(parent):
    row = ttk.Frame(parent)
    row.pack(fill="x", pady=(0, 6))
    return row


def select(parent, text, choices, changed, width=21):
    ttk.Label(parent, text=text).pack(side="left", padx=(0, 5))
    box = ttk.Combobox(parent, values=choices, width=width, state="readonly")
    if choices:
        box.current(0)
    box.pack(side="left", padx=(0, 12))
    box.bind("<<ComboboxSelected>>", lambda _: changed())
    return box


def entry(parent, text, *, value="", width=18):
    ttk.Label(parent, text=text).pack(side="left", padx=(0, 5))
    field = tk.StringVar(parent, value=value)
    widget = ttk.Entry(parent, textvariable=field, width=width)
    widget.pack(side="left", padx=(0, 10))
    return field


def note(parent, height=5):
    box = tk.Text(parent, wrap="word", height=height, state="disabled", padx=8, pady=5)
    box.pack(fill="x", pady=(8, 0))
    return box


def describe(box, text):
    box.configure(state="normal")
    box.delete("1.0", "end")
    box.insert("1.0", text)
    box.configure(state="disabled")
