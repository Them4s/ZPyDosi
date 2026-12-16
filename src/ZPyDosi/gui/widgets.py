"""Reusable Tk widgets of the ZPyDosi GUI: path fields, editable tables, forms, log, image viewer."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Callable

from .sheets import Table
from .workspace import open_path

PAD = {"padx": 4, "pady": 3}


class PathField(ttk.Frame):
    """Label + entry + Browse button. ``to_text`` converts a chosen absolute path (e.g. relative to the workspace)."""

    def __init__(self, parent, label: str, kind: str = "file", filetypes=None, width: int = 60,
                 to_text: Callable[[str], str] | None = None, initialdir: Callable[[], str] | None = None,
                 on_change: Callable[[str], None] | None = None):
        super().__init__(parent)
        self.kind, self.filetypes = kind, filetypes or [("All files", "*")]
        self.to_text, self.initialdir, self.on_change = to_text, initialdir, on_change
        self.var = tk.StringVar()
        ttk.Label(self, text=label, width=26, anchor="w").grid(row=0, column=0, sticky="w")
        e = ttk.Entry(self, textvariable=self.var, width=width)
        e.grid(row=0, column=1, sticky="ew")
        e.bind("<FocusOut>", lambda _e: self._changed())
        e.bind("<Return>", lambda _e: self._changed())
        ttk.Button(self, text="Browse…", command=self.browse).grid(row=0, column=2, padx=(4, 0))
        self.columnconfigure(1, weight=1)

    def browse(self) -> None:
        init = self.initialdir() if self.initialdir else None
        if self.kind == "dir":
            p = filedialog.askdirectory(initialdir=init, mustexist=True)
        elif self.kind == "save":
            p = filedialog.asksaveasfilename(initialdir=init, filetypes=self.filetypes)
        else:
            p = filedialog.askopenfilename(initialdir=init, filetypes=self.filetypes)
        if p:
            self.set(self.to_text(p) if self.to_text else p)
            self._changed()

    def _changed(self) -> None:
        if self.on_change:
            self.on_change(self.get())

    def get(self) -> str:
        return self.var.get().strip()

    def set(self, value) -> None:
        self.var.set("" if value is None else str(value))


class LabeledEntry(ttk.Frame):
    def __init__(self, parent, label: str, value="", width: int = 12, label_width: int = 26):
        super().__init__(parent)
        self.var = tk.StringVar(value=str(value))
        ttk.Label(self, text=label, width=label_width, anchor="w").pack(side="left")
        ttk.Entry(self, textvariable=self.var, width=width).pack(side="left")

    def get(self) -> str:
        return self.var.get().strip()

    def set(self, value) -> None:
        self.var.set(str(value))


class TableEditor(ttk.Frame):
    """Editable table (double-click a cell to edit). Rows can be added, duplicated, deleted and moved."""

    def __init__(self, parent, height: int = 8, editable: bool = True, on_change: Callable[[], None] | None = None,
                 col_width: int = 110):
        super().__init__(parent)
        self.editable, self.on_change, self.col_width = editable, on_change, col_width
        self.header: list[str] = []
        self.tree = ttk.Treeview(self, show="headings", height=height, selectmode="extended")
        ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.tree.tag_configure("warn", background="#ffe9b3")
        self.tree.tag_configure("bad", background="#ffc9c9")
        self.tree.tag_configure("good", background="#d9f2d9")
        if editable:
            bar = ttk.Frame(self)
            bar.grid(row=2, column=0, columnspan=2, sticky="w", pady=(3, 0))
            for text, cmd in (("Add row", self.add_row), ("Duplicate", self.duplicate_rows),
                              ("Delete", self.delete_rows), ("Up", lambda: self.move(-1)), ("Down", lambda: self.move(1))):
                ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=(0, 4))
            self.tree.bind("<Double-1>", self._edit_cell)
        self._editor: tk.Entry | None = None

    # ----------------------------------------------------------------- data
    def load(self, table: Table | None, tags: list[str] | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        table = table or Table([], [])
        self.header = [h if h else f"(col {i + 2})" for i, h in enumerate(table.header)]
        cols = [f"c{i}" for i in range(len(self.header))]
        self.tree.configure(columns=cols)
        for c, h in zip(cols, self.header):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=max(self.col_width, min(260, 8 * len(h))), stretch=False)
        for i, row in enumerate(table.rows):
            vals = list(row) + [""] * (len(cols) - len(row))
            self.tree.insert("", "end", values=vals, tags=(tags[i],) if tags and tags[i] else ())

    def table(self) -> Table:
        header = [("" if h.startswith("(col ") else h) for h in self.header]
        rows = [list(self.tree.item(i, "values")) for i in self.tree.get_children()]
        rows = [[str(v) for v in r] + [""] * (len(header) - len(r)) for r in rows]
        return Table(header, rows)

    def selected_indices(self) -> list[int]:
        items = self.tree.get_children()
        return [items.index(i) for i in self.tree.selection()]

    # ------------------------------------------------------------- editing
    def _changed(self) -> None:
        if self.on_change:
            self.on_change()

    def add_row(self) -> None:
        self.tree.insert("", "end", values=[""] * len(self.header))
        self._changed()

    def duplicate_rows(self) -> None:
        for item in self.tree.selection():
            idx = self.tree.index(item)
            self.tree.insert("", idx + 1, values=self.tree.item(item, "values"))
        self._changed()

    def delete_rows(self) -> None:
        sel = self.tree.selection()
        if sel and messagebox.askyesno("Delete rows", f"Delete {len(sel)} row(s)?", parent=self):
            self.tree.delete(*sel)
            self._changed()

    def move(self, step: int) -> None:
        sel = list(self.tree.selection())
        if step > 0:
            sel.reverse()
        for item in sel:
            idx = self.tree.index(item)
            self.tree.move(item, "", max(0, idx + step))
        self._changed()

    def _edit_cell(self, event) -> None:
        item = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        if not item or not col:
            return
        ci = int(col[1:]) - 1
        x, y, w, h = self.tree.bbox(item, col)
        value = self.tree.item(item, "values")[ci]
        if self._editor is not None:
            self._editor.destroy()
        e = tk.Entry(self.tree)
        e.insert(0, value)
        e.select_range(0, "end")
        e.place(x=x, y=y, width=max(w, 120), height=h)
        e.focus_set()
        self._editor = e

        def commit(_event=None):
            vals = list(self.tree.item(item, "values"))
            vals += [""] * (len(self.header) - len(vals))
            if vals[ci] != e.get():
                vals[ci] = e.get()
                self.tree.item(item, values=vals)
                self._changed()
            e.destroy()
            self._editor = None

        e.bind("<Return>", commit)
        e.bind("<FocusOut>", commit)
        e.bind("<Escape>", lambda _e: (e.destroy(), setattr(self, "_editor", None)))


class KeyValueForm(ttk.Frame):
    """Simple form: one entry per key."""

    def __init__(self, parent, on_change: Callable[[], None] | None = None, width: int = 70, hints: dict | None = None):
        super().__init__(parent)
        self.on_change, self.width, self.hints = on_change, width, hints or {}
        self.vars: dict[str, tk.StringVar] = {}

    def load(self, values: dict) -> None:
        for w in self.winfo_children():
            w.destroy()
        self.vars = {}
        for r, (k, v) in enumerate(values.items()):
            ttk.Label(self, text=k, anchor="w", width=24).grid(row=r, column=0, sticky="w", **PAD)
            var = tk.StringVar(value=v)
            var.trace_add("write", lambda *_: self.on_change and self.on_change())
            ttk.Entry(self, textvariable=var, width=self.width).grid(row=r, column=1, sticky="ew", **PAD)
            if k in self.hints:
                ttk.Label(self, text=self.hints[k], foreground="#666").grid(row=r, column=2, sticky="w", **PAD)
            self.vars[k] = var
        self.columnconfigure(1, weight=1)

    def values(self) -> dict:
        return {k: v.get() for k, v in self.vars.items()}


class LogView(ttk.Frame):
    """Script output, with errors and warnings highlighted."""

    def __init__(self, parent):
        super().__init__(parent)
        self.text = ScrolledText(self, height=12, wrap="none", font=("TkFixedFont", 9))
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("cmd", foreground="#1f4e9c", font=("TkFixedFont", 9, "bold"))
        self.text.tag_configure("err", foreground="#b00020")
        self.text.tag_configure("warn", foreground="#9a6700")
        self.text.tag_configure("ok", foreground="#1b7f3b", font=("TkFixedFont", 9, "bold"))
        self.text.configure(state="disabled")

    def append(self, line: str, tag: str | None = None) -> None:
        if tag is None:
            s = line.strip()
            if s.startswith(("ERROR", "Error", "Traceback")) or "Error:" in s[:40]:
                tag = "err"
            elif "warning" in s.lower():
                tag = "warn"
        self.text.configure(state="normal")
        self.text.insert("end", line + "\n", (tag,) if tag else ())
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")


class ImageViewer(tk.Toplevel):
    """Shows a PNG scaled to the screen, with a button to open it in the system viewer."""

    def __init__(self, parent, path):
        super().__init__(parent)
        from PIL import Image, ImageTk
        self.title(Path(path).name)
        img = Image.open(path)
        max_w = int(self.winfo_screenwidth() * 0.8)
        max_h = int(self.winfo_screenheight() * 0.8)
        img.thumbnail((max_w, max_h))
        self.photo = ImageTk.PhotoImage(img)
        ttk.Label(self, image=self.photo).pack()
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        ttk.Label(bar, text=str(path), foreground="#666").pack(side="left", padx=4)
        ttk.Button(bar, text="Open in viewer", command=lambda: open_path(path)).pack(side="right", padx=4, pady=4)
        ttk.Button(bar, text="Close", command=self.destroy).pack(side="right", pady=4)


def show_image(parent, path) -> None:
    path = Path(path)
    if not path.is_file():
        messagebox.showinfo("No figure", f"{path} does not exist yet. Run the step first.", parent=parent)
        return
    ImageViewer(parent, path)


def wrap_label(parent, text: str, width: int = 900, **kw) -> ttk.Label:
    return ttk.Label(parent, text=text, wraplength=width, justify="left", **kw)


class ScrollFrame(ttk.Frame):
    """A vertically scrollable frame (``self.inner`` holds the content)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self.inner.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        for seq in ("<Button-4>", "<Button-5>", "<MouseWheel>"):
            self.inner.bind_all(seq, self._wheel, add="+")

    def _wheel(self, event):
        w = self.winfo_containing(event.x_root, event.y_root)
        while w is not None and w is not self:
            if isinstance(w, (ttk.Treeview, tk.Listbox, tk.Text)):
                return
            w = w.master
        if w is None or not self.winfo_ismapped():
            return
        step = -1 if (getattr(event, "num", 0) == 4 or getattr(event, "delta", 0) > 0) else 1
        self.canvas.yview_scroll(step * 2, "units")


class CheckList(ttk.Frame):
    """A list of check boxes. Items can be disabled, with a note next to them."""

    def __init__(self, parent):
        super().__init__(parent)
        self.vars: dict[str, tk.BooleanVar] = {}
        self.enabled: dict[str, bool] = {}

    def set_items(self, items: list[tuple[str, bool, str]], checked: set[str]) -> None:
        """items: (name, enabled, note). Enabled items in ``checked`` are ticked."""
        for w in self.winfo_children():
            w.destroy()
        self.vars, self.enabled = {}, {}
        for r, (name, enabled, note) in enumerate(items):
            var = tk.BooleanVar(value=enabled and name in checked)
            ttk.Checkbutton(self, text=name, variable=var, state="normal" if enabled else "disabled").grid(
                row=r, column=0, sticky="w", padx=(0, 12))
            if note:
                ttk.Label(self, text=note, foreground="#666").grid(row=r, column=1, sticky="w")
            self.vars[name], self.enabled[name] = var, enabled

    def checked(self) -> list[str]:
        return [n for n, v in self.vars.items() if v.get() and self.enabled[n]]

    def set_checked(self, names) -> None:
        names = set(names)
        for n, v in self.vars.items():
            v.set(self.enabled[n] and n in names)

    def check_all(self, value: bool = True) -> None:
        for n, v in self.vars.items():
            v.set(value and self.enabled[n])
