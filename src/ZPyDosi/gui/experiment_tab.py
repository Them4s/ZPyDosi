"""Experiment tab: edit the working copies of the experiment sheet and of the dosimeter sheet."""
from __future__ import annotations

from tkinter import messagebox, simpledialog, ttk

from .sheets import DosiSheet, ExperimentSheet
from .widgets import PAD, KeyValueForm, ScrollFrame, TableEditor, wrap_label
from .workspace import open_path

HINTS = {
    "data_other": "block with the global settings",
    "compo_plate": "plate material",
    "date": "YYYY_MM_DD",
    "time_start_irrad": "hh_mm_ss",
    "time_stop_irrad": "hh_mm_ss",
    "monitor_path": "fission-chamber history (.TKA)",
    "sss_path": "Serpent output prefix, or a simulation sheet .xlsx (Simulation tab)",
    "sss_path_nduc": "random-ND runs prefix + space + positions a/b/c, or a simulation sheet .xlsx",
    "sss_path_up_pos": "position runs prefix, space, positions",
}


class ExperimentTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.dirty_exp = False
        self.dirty_dosi = False
        self.exp: ExperimentSheet | None = None
        self.dosi: DosiSheet | None = None

        top = ttk.Frame(self)
        top.pack(fill="x", **PAD)
        self.path_label = ttk.Label(top, text="", foreground="#555")
        self.path_label.pack(side="left")
        ttk.Button(top, text="Open file", command=lambda: self.p.experiment and open_path(self.p.experiment)).pack(side="right")
        ttk.Button(top, text="Reload", command=self.reload).pack(side="right", padx=4)
        ttk.Button(top, text="Save", style="Run.TButton", command=self.save).pack(side="right")

        row = ttk.Frame(self)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Case to edit").pack(side="left")
        self.case = ttk.Combobox(row, width=30, state="readonly")
        self.case.pack(side="left", padx=4)
        self.case.bind("<<ComboboxSelected>>", lambda _e: self.change_case())
        ttk.Button(row, text="New case from this one…", command=self.new_case).pack(side="left")
        wrap_label(self, "Edits are made in the working copy of the sheet (Project tab), never in the original. "
                         "Double-click a table cell to edit it. Formulas of the original sheet are kept as their values.",
                   foreground="#555").pack(anchor="w", **PAD)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, **PAD)
        # case values + small tables
        sf = ScrollFrame(nb)
        nb.add(sf, text="Case")
        f = sf.inner
        self.form = KeyValueForm(f, on_change=self._exp_changed, hints=HINTS)
        self.form.pack(fill="x", **PAD)
        self.small_tables = ttk.Frame(f)
        self.small_tables.pack(fill="both", expand=True)
        self.small_editors: dict[str, TableEditor] = {}
        # dosimeters
        f = ttk.Frame(nb)
        nb.add(f, text="Dosimeters (HPGe measurements)")
        wrap_label(f, "One row per HPGe count. The spectrum file is found from y_m_d, h_m_s, hpge_id, hpge_pos and "
                      "name. 'order': x = left out of the C/E, otherwise the name of the normalisation dosimeter.",
                   foreground="#555").pack(anchor="w", **PAD)
        self.dosimeters = TableEditor(f, height=16, on_change=self._exp_changed, col_width=90)
        self.dosimeters.pack(fill="both", expand=True, **PAD)
        # global tables
        sf = ScrollFrame(nb)
        nb.add(sf, text="Global settings")
        f = sf.inner
        self.global_editors: dict[str, TableEditor] = {}
        for name in ExperimentSheet.GLOBAL_TABLES:
            ttk.Label(f, text=name, style="Bold.TLabel").pack(anchor="w", padx=4)
            ed = TableEditor(f, height=3, on_change=self._exp_changed)
            ed.pack(fill="x", **PAD)
            self.global_editors[name] = ed
        # dosimeter sheet
        f = ttk.Frame(nb)
        nb.add(f, text="Dosimeter sheet")
        bar = ttk.Frame(f)
        bar.pack(fill="x", **PAD)
        self.dosi_label = ttk.Label(bar, foreground="#555")
        self.dosi_label.pack(side="left")
        ttk.Button(bar, text="Save dosimeter sheet", style="Run.TButton", command=self.save_dosi).pack(side="right")
        ttk.Label(f, text="auto_abs_et_geom (self-absorption and geometry corrections)", style="Bold.TLabel").pack(anchor="w", padx=4)
        self.corrections = TableEditor(f, height=5, on_change=self._dosi_changed)
        self.corrections.pack(fill="x", **PAD)
        ttk.Label(f, text="Dosimeters (name, diameter, weight, correction key)", style="Bold.TLabel").pack(anchor="w", padx=4)
        self.dosi_table = TableEditor(f, height=10, on_change=self._dosi_changed)
        self.dosi_table.pack(fill="both", expand=True, **PAD)

    @property
    def p(self):
        return self.app.project

    def _exp_changed(self):
        self.dirty_exp = True

    def _dosi_changed(self):
        self.dirty_dosi = True

    # ------------------------------------------------------------------ load
    def load(self):
        self.dirty_exp = self.dirty_dosi = False
        self.exp = ExperimentSheet(self.p.experiment) if self.p.experiment else None
        self.dosi = DosiSheet(self.p.dosi) if self.p.dosi else None
        self.path_label.configure(text=f"Experiment sheet: {self.p.rel(self.p.experiment) or '(choose it in the Project tab)'}")
        self.dosi_label.configure(text=f"Dosimeter sheet: {self.p.rel(self.p.dosi) or '(choose it in the Project tab)'}")
        if self.exp:
            cases = self.exp.cases()
            self.case["values"] = cases
            if self.case.get() not in cases:
                self.case.set(self.p.cases[0] if self.p.cases and self.p.cases[0] in cases else (cases[0] if cases else ""))
            for name, ed in self.global_editors.items():
                ed.load(self.exp.global_table(name))
            self._load_case()
        if self.dosi:
            self.corrections.load(self.dosi.corrections())
            self.dosi_table.load(self.dosi.dosimeters())
        self.dirty_exp = self.dirty_dosi = False

    def _load_case(self):
        for w in self.small_tables.winfo_children():
            w.destroy()
        self.small_editors = {}
        case = self.case.get()
        if not (self.exp and case):
            return
        keys, tables = self.exp.case_layout(case)
        self.form.load(self.exp.case_values(case))
        for name in tables:
            if name == "dosimeters":
                continue
            ttk.Label(self.small_tables, text=name, style="Bold.TLabel").pack(anchor="w", padx=4)
            ed = TableEditor(self.small_tables, height=2, editable=False, on_change=self._exp_changed)
            ed.tree.bind("<Double-1>", ed._edit_cell)
            ed.pack(fill="x", **PAD)
            ed.load(self.exp.case_table(case, name))
            self.small_editors[name] = ed
        self.dosimeters.load(self.exp.case_table(case, "dosimeters"))

    def change_case(self):
        if self.dirty_exp and messagebox.askyesno("Unsaved changes", "Save the changes of the current case first?", parent=self):
            self.save(reload=False)
        self.dirty_exp = False
        self._load_case()

    def reload(self):
        if (self.dirty_exp or self.dirty_dosi) and not messagebox.askyesno(
                "Reload", "Discard the unsaved changes?", parent=self):
            return
        self.load()

    # ------------------------------------------------------------------ save
    def save(self, reload: bool = True):
        if not self.exp:
            return
        case = self.case.get()
        self.exp.set_case_values(case, self.form.values())
        for name, ed in self.small_editors.items():
            self.exp.set_case_table(case, name, ed.table())
        self.exp.set_case_table(case, "dosimeters", self.dosimeters.table())
        for name, ed in self.global_editors.items():
            t = ed.table()
            if t.header:
                self.exp.set_global_table(name, t)
        self.exp.save()
        self.dirty_exp = False
        self.app.log.append(f"# saved {self.p.rel(self.p.experiment)}", "ok")
        if reload:
            self.load()

    def save_dosi(self):
        if not self.dosi:
            return
        self.dosi.set_corrections(self.corrections.table())
        self.dosi.set_dosimeters(self.dosi_table.table())
        self.dosi.save()
        self.dirty_dosi = False
        self.app.log.append(f"# saved {self.p.rel(self.p.dosi)}", "ok")

    def maybe_save(self) -> bool:
        """Before a run: offer to save unsaved edits. Returns False if the user cancels."""
        if not (self.dirty_exp or self.dirty_dosi):
            return True
        ans = messagebox.askyesnocancel("Unsaved changes", "The experiment or dosimeter sheet has unsaved changes. "
                                        "Save them before running?", parent=self)
        if ans is None:
            return False
        if ans:
            if self.dirty_exp:
                self.save()
            if self.dirty_dosi:
                self.save_dosi()
        return True

    def new_case(self):
        if not self.exp or not self.case.get():
            return
        name = simpledialog.askstring("New case", f"Name of the new case (a copy of {self.case.get()}):", parent=self)
        if not name:
            return
        if self.dirty_exp:
            self.save(reload=False)
        try:
            self.exp.duplicate_case(self.case.get(), name.strip())
        except KeyError as exc:
            messagebox.showerror("New case", str(exc), parent=self)
            return
        self.exp.save()
        self.app.log.append(f"# new case {name.strip()} in {self.p.rel(self.p.experiment)}", "ok")
        self.load()
        self.case.set(name.strip())
        self._load_case()
        self.app.project_tab.load_cases()
