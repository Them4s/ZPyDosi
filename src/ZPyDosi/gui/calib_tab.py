"""Calibration tab: edit the working copy of the spectrometry calibration sheet (meas_hpge_calib.xlsx)."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

from .sheets import CalibSheet, Table
from .widgets import PAD, LabeledEntry, PathField, ScrollFrame, TableEditor, wrap_label
from .workspace import open_path

SPECTRA = [("Spectra", "*.TKA *.tka"), ("All files", "*")]
ICON = {"ok": "✔", "warn": "⚠", "bad": "✖"}
COLOR = {"ok": "#1b7f3b", "warn": "#9a6700", "bad": "#b00020"}
GREY = "#555"


def _level(problems) -> str:
    levels = {lvl for lvl, _ in problems}
    return "bad" if "bad" in levels else ("warn" if "warn" in levels else "ok")


class _CaseList(ttk.Frame):
    """Case list (Treeview) with New / Duplicate / Rename / Delete buttons."""

    def __init__(self, parent, columns, widths, on_select, on_new, on_duplicate, on_rename, on_delete, height=18):
        super().__init__(parent)
        self.tree = ttk.Treeview(self, columns=[c for c, _ in columns], show="headings", height=height,
                                 selectmode="browse")
        for (c, title), w in zip(columns, widths):
            self.tree.heading(c, text=title)
            self.tree.column(c, width=w, stretch=c == columns[0][0])
        ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        bar = ttk.Frame(self)
        bar.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))
        for text, cmd in (("New…", on_new), ("Duplicate…", on_duplicate), ("Rename…", on_rename), ("Delete", on_delete)):
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=(0, 4))
        self.tree.tag_configure("bad", foreground=COLOR["bad"])
        self.tree.tag_configure("warn", foreground=COLOR["warn"])
        self.tree.bind("<<TreeviewSelect>>", lambda _e: on_select())

    def fill(self, rows: list[tuple[str, tuple, str]]) -> None:
        """rows: (case, values, tag)."""
        self.tree.delete(*self.tree.get_children())
        for case, values, tag in rows:
            self.tree.insert("", "end", iid=case, values=values, tags=(tag,) if tag else ())

    def selected(self) -> str:
        sel = self.tree.selection()
        return sel[0] if sel else ""

    def select(self, case: str) -> None:
        if case and self.tree.exists(case):
            self.tree.selection_set(case)
            self.tree.see(case)


class CalibTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.cal: CalibSheet | None = None
        self.dirty = False
        self._loading = False
        self.meas_case = ""       # case shown in the measurement form
        self.eff_case = ""        # case shown in the efficiency form

        top = ttk.Frame(self)
        top.pack(fill="x", **PAD)
        self.path_label = ttk.Label(top, text="", foreground=GREY)
        self.path_label.pack(side="left")
        self.dirty_label = ttk.Label(top, text="", foreground=COLOR["warn"])
        self.dirty_label.pack(side="left", padx=10)
        ttk.Button(top, text="Open file", command=lambda: self.p.calib and open_path(self.p.calib)).pack(side="right")
        ttk.Button(top, text="Reload", command=self.reload).pack(side="right", padx=4)
        ttk.Button(top, text="Save", style="Run.TButton", command=self.save).pack(side="right")
        self.dup_label = ttk.Label(self, text="", foreground=COLOR["warn"], justify="left")
        self.dup_label.pack(anchor="w", padx=4)
        wrap_label(self, "Edits are made in the working copy of the calibration sheet (Project tab), never in the "
                         "original. Paths are relative to the workspace. Nothing is written to the file until you "
                         "click Save.", foreground=GREY).pack(anchor="w", **PAD)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, **PAD)
        self._build_measurements(nb)
        self._build_efficiency(nb)
        self._build_sources(nb)
        self._build_materials(nb)

    @property
    def p(self):
        return self.app.project

    def _changed(self, *_):
        if self._loading:
            return
        self.dirty = True
        self.dirty_label.configure(text="● unsaved changes")
        self._show_duplicates()

    def _show_duplicates(self):
        dups = self.cal.duplicates() if self.cal else []
        self.dup_label.configure(text="\n".join("⚠ " + d for d in dups))

    def _resolve(self, path: str) -> Path:
        return self.p.resolve(path)

    # ============================================================ measurements
    def _build_measurements(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="Source measurements")
        wrap_label(f, "One case per spectrum counted with spectrum_counter11.py (A3). The counter takes the source "
                      "name from the spectrum file name (YYYY_MM_DD_hh_mm_ss_<HPGe>_<pos>_<source>.TKA): if that "
                      "name is in the Sources table, it also computes the detector efficiency (input of A5).",
                   foreground=GREY).pack(anchor="w", **PAD)
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        self.meas_list = _CaseList(body, [("case", "case"), ("source", "source"), ("check", "")], [170, 120, 30],
                                   self._meas_select, self.meas_new, self.meas_duplicate, self.meas_rename,
                                   self.meas_delete)
        self.meas_list.pack(side="left", fill="y", **PAD)
        sf = ScrollFrame(body)
        sf.pack(side="left", fill="both", expand=True)
        r = sf.inner
        self.meas_title = ttk.Label(r, text="", style="Bold.TLabel")
        self.meas_title.pack(anchor="w", **PAD)
        self.m_data = PathField(r, "Spectrum (path_data)", filetypes=SPECTRA, to_text=self.p_rel,
                                initialdir=lambda: self.p.workspace)
        self.m_bkg = PathField(r, "Background (path_bkg)", filetypes=SPECTRA, to_text=self.p_rel,
                               initialdir=lambda: self.p.workspace)
        for w in (self.m_data, self.m_bkg):
            w.pack(fill="x", **PAD)
        row = ttk.Frame(r)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Nuclear data (labo_ref)", width=26, anchor="w").pack(side="left")
        self.m_labo = tk.StringVar()
        ttk.Combobox(row, textvariable=self.m_labo, values=("nndc", "lnhb"), width=10).pack(side="left")
        row = ttk.Frame(r)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Energy calibration (nrj_calib)", width=26, anchor="w").pack(side="left")
        self.m_formula = tk.StringVar()
        ttk.Combobox(row, textvariable=self.m_formula, values=("a*x+b", "a*x**2+b*x+c"), width=14).pack(side="left")
        ttk.Label(row, text="  from A1 (written there by its Write button)", foreground=GREY).pack(side="left")
        self.m_a = LabeledEntry(r, "      a", width=22)
        self.m_b = LabeledEntry(r, "      b", width=22)
        self.m_c = LabeledEntry(r, "      c (quadratic only)", width=22)
        for w in (self.m_a, self.m_b, self.m_c):
            w.pack(anchor="w", padx=4, pady=1)
        for var in (self.m_data.var, self.m_bkg.var, self.m_labo, self.m_formula, self.m_a.var, self.m_b.var, self.m_c.var):
            var.trace_add("write", self._meas_edited)

        box = ttk.LabelFrame(r, text="What spectrum_counter11.py will use")
        box.pack(fill="x", **PAD)
        self.m_derived = ttk.Label(box, text="", font=("TkFixedFont", 9), justify="left")
        self.m_derived.pack(anchor="w", **PAD)
        self.m_checks = ttk.Frame(box)
        self.m_checks.pack(fill="x", **PAD)
        row = ttk.Frame(r)
        row.pack(fill="x", **PAD)
        ttk.Button(row, text="Count this source (A3)", command=self.count_in_a3).pack(side="left")
        ttk.Button(row, text="Energy calibration (A1)", command=lambda: self._goto("A1")).pack(side="left", padx=4)
        ttk.Button(row, text="Integration windows (A2)", command=lambda: self._goto("A2")).pack(side="left")

    def p_rel(self, path: str) -> str:
        return self.p.rel(path)

    def _meas_form_values(self) -> dict:
        return {"labo_ref": self.m_labo.get().strip(), "path_bkg": self.m_bkg.get(), "path_data": self.m_data.get(),
                "nrj_formula": self.m_formula.get().strip(), "nrj_a": self.m_a.get(), "nrj_b": self.m_b.get(),
                "nrj_c": self.m_c.get()}

    def _meas_select(self):
        case = self.meas_list.selected()
        if not case or case == self.meas_case or not self.cal:
            return
        self.meas_case = case
        v = self.cal.counting_case(case)
        self._loading = True
        try:
            self.meas_title.configure(text=f"Case {case}")
            self.m_data.set(v["path_data"])
            self.m_bkg.set(v["path_bkg"])
            self.m_labo.set(v["labo_ref"])
            self.m_formula.set(v["nrj_formula"])
            self.m_a.set(v["nrj_a"])
            self.m_b.set(v["nrj_b"])
            self.m_c.set(v["nrj_c"])
        finally:
            self._loading = False
        self._meas_checks()

    def _meas_edited(self, *_):
        if self._loading or not (self.cal and self.meas_case):
            return
        self.cal.set_counting_case(self.meas_case, self._meas_form_values())
        self._changed()
        self._meas_checks()

    def _meas_row(self, case: str) -> tuple[str, tuple, str]:
        v = self.cal.counting_case(case)
        lvl = _level(self.cal.check_counting_case(case, self._resolve))
        return case, (case, CalibSheet.source_name(v["path_data"]), ICON[lvl]), "" if lvl == "ok" else lvl

    def _meas_checks(self):
        for w in self.m_checks.winfo_children():
            w.destroy()
        case = self.meas_case
        if not (self.cal and case):
            self.m_derived.configure(text="")
            return
        v = self.cal.counting_case(case)
        name = CalibSheet.source_name(v["path_data"])
        mat = CalibSheet.source_material(name)
        peaks = self.cal.generic_table("tab_mat2peak")
        key = peaks.column(mat)[0] if peaks and mat in peaks.header and peaks.rows else "?"
        certified = name in self.cal.sources()
        self.m_derived.configure(text=(
            f"source name   {name or '-'}   ({'certified: efficiencies computed' if certified else 'not in Sources: counts only'})\n"
            f"material      {mat or '-'}\n"
            f"windows file  {self.cal.data_folder()}/spectrum_plot_out_{key}_{v['labo_ref'].strip()}\n"
            f"output        spectrum_count_out/{case}"))
        problems = self.cal.check_counting_case(case, self._resolve)
        if not problems:
            ttk.Label(self.m_checks, text="✔ ready to count", foreground=COLOR["ok"]).pack(anchor="w")
        for lvl, msg in problems:
            ttk.Label(self.m_checks, text=f"{ICON[lvl]} {msg}", foreground=COLOR[lvl]).pack(anchor="w")
        if self.meas_list.tree.exists(case):
            _, values, tag = self._meas_row(case)
            self.meas_list.tree.item(case, values=values, tags=(tag,) if tag else ())

    def _fill_meas(self, select: str = ""):
        self.meas_list.fill([self._meas_row(c) for c in self.cal.counting_cases()] if self.cal else [])
        self.meas_case = ""
        cases = self.cal.counting_cases() if self.cal else []
        target = select if select in cases else (cases[0] if cases else "")
        if not target:
            self._loading = True
            for w in (self.m_data, self.m_bkg, self.m_a, self.m_b, self.m_c):
                w.set("")
            self._loading = False
            self._meas_checks()
        self.meas_list.select(target)
        self._meas_select()

    def _ask_name(self, title: str, prompt: str, initial: str = "") -> str:
        name = simpledialog.askstring(title, prompt, initialvalue=initial, parent=self)
        return name.strip() if name else ""

    def _apply(self, action, title: str) -> bool:
        try:
            action()
        except (KeyError, ValueError) as exc:
            messagebox.showerror(title, str(exc).strip("'\""), parent=self)
            return False
        self._changed()
        return True

    def meas_new(self):
        if not self.cal:
            return
        name = self._ask_name("New measurement", "Name of the new case (e.g. Co60_Fu):")
        if name and self._apply(lambda: self.cal.add_counting_case(name, {}), "New measurement"):
            self._fill_meas(name)

    def meas_duplicate(self):
        case = self.meas_list.selected()
        if not (self.cal and case):
            return
        name = self._ask_name("Duplicate", f"Name of the copy of {case}:", case + "_2")
        if name and self._apply(lambda: self.cal.add_counting_case(name, self.cal.counting_case(case)), "Duplicate"):
            self._fill_meas(name)

    def meas_rename(self):
        case = self.meas_list.selected()
        if not (self.cal and case):
            return
        name = self._ask_name("Rename", f"New name of {case}:", case)
        if name and name != case and self._apply(lambda: self.cal.rename_case(case, name), "Rename"):
            self._rename_in_efficiency(case, name)
            self._fill_meas(name)

    def meas_delete(self):
        case = self.meas_list.selected()
        if not (self.cal and case):
            return
        users = [e for e in self.cal.efficiency_cases() if case in self.cal.efficiency_case(e)["sources"]]
        extra = f"\n\nIt is listed in the efficiency fit(s): {', '.join(users)}." if users else ""
        if messagebox.askyesno("Delete", f"Delete the measurement case {case}?{extra}", parent=self) and \
                self._apply(lambda: self.cal.delete_case(case), "Delete"):
            self._fill_meas()

    def _rename_in_efficiency(self, old: str, new: str):
        for e in self.cal.efficiency_cases():
            src = self.cal.efficiency_case(e)["sources"]
            if old in src:
                self.cal.set_efficiency_case(e, {"sources": [new if s == old else s for s in src]})
        self._fill_eff(self.eff_case)

    def _goto(self, step: str):
        if not self.maybe_save():
            return
        self.app.show_page(step)

    def count_in_a3(self):
        case = self.meas_case
        if not case or not self.maybe_save():
            return
        page = self.app.pages["A3"]
        page.mode.set("source")
        page.all_sources.set(False)
        page.refresh()
        page.case.set(case)
        page._mode()
        self.app.show_page("A3")

    # ============================================================ efficiency
    def _build_efficiency(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="Efficiency fits")
        wrap_label(f, "Settings of the efficiency curve fitted by spectrum_calib2.py (A5) on the efficiencies of the "
                      "listed measurement cases. A5 can start from one of these cases (Start from sheet case).",
                   foreground=GREY).pack(anchor="w", **PAD)
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        self.eff_list = _CaseList(body, [("case", "case"), ("n", "sources")], [190, 70],
                                  self._eff_select, self.eff_new, self.eff_duplicate, self.eff_rename, self.eff_delete)
        self.eff_list.pack(side="left", fill="y", **PAD)
        r = ttk.Frame(body)
        r.pack(side="left", fill="both", expand=True, **PAD)
        self.eff_title = ttk.Label(r, text="", style="Bold.TLabel")
        self.eff_title.pack(anchor="w", **PAD)
        self.e_order = LabeledEntry(r, "Fit order (coefficients)", "7")
        self.e_cut = LabeledEntry(r, "sigma_cut [%]", "1")
        for w in (self.e_order, self.e_cut):
            w.pack(anchor="w", **PAD)
        self.e_cascade = tk.BooleanVar(value=True)
        ttk.Checkbutton(r, text="Drop the lines flagged by A4 (check_cascade)", variable=self.e_cascade).pack(anchor="w", **PAD)
        ttk.Label(r, text="Measurement cases used (eff_data / path_list): click to select or unselect").pack(anchor="w", **PAD)
        row = ttk.Frame(r)
        row.pack(fill="both", expand=True, **PAD)
        self.e_sources = tk.Listbox(row, selectmode="multiple", height=12, exportselection=False, width=40)
        self.e_sources.pack(side="left", fill="y")
        sb = ttk.Scrollbar(row, orient="vertical", command=self.e_sources.yview)
        sb.pack(side="left", fill="y")
        self.e_sources.configure(yscrollcommand=sb.set)
        self.e_note = ttk.Label(row, text="", foreground=GREY, justify="left", wraplength=380)
        self.e_note.pack(side="left", anchor="n", padx=8)
        ttk.Button(r, text="Fit this case (A5)", command=self.fit_in_a5).pack(anchor="w", **PAD)
        for var in (self.e_order.var, self.e_cut.var, self.e_cascade):
            var.trace_add("write", self._eff_edited)
        self.e_sources.bind("<<ListboxSelect>>", self._eff_edited)

    def _eff_select(self):
        case = self.eff_list.selected()
        if not case or case == self.eff_case or not self.cal:
            return
        self.eff_case = case
        d = self.cal.efficiency_case(case)
        self._loading = True
        try:
            self.eff_title.configure(text=f"Efficiency fit {case}")
            self.e_order.set(d["fit_order"])
            self.e_cut.set(d["sigma_cut"])
            self.e_cascade.set(d["check_cascade"])
            names = self.cal.counting_cases()
            extra = [s for s in d["sources"] if s not in names]
            self.e_sources.delete(0, "end")
            for n in names + extra:
                self.e_sources.insert("end", n)
            for i, n in enumerate(names + extra):
                if n in d["sources"]:
                    self.e_sources.selection_set(i)
            dup = sorted({s for s in d["sources"] if d["sources"].count(s) > 1})
            notes = []
            if extra:
                notes.append("✖ not a measurement case of this sheet: " + ", ".join(extra))
            if dup:
                notes.append("listed twice in the sheet (kept once): " + ", ".join(dup))
            notes.append("A5 needs spectrum_count_out/<case> for every selected case: count them with A3 "
                         "(Run all sources).")
            self.e_note.configure(text="\n\n".join(notes))
        finally:
            self._loading = False

    def _eff_values(self) -> dict:
        return {"fit_order": self.e_order.get(), "sigma_cut": self.e_cut.get(), "check_cascade": self.e_cascade.get(),
                "sources": [self.e_sources.get(i) for i in self.e_sources.curselection()]}

    def _eff_edited(self, *_):
        if self._loading or not (self.cal and self.eff_case):
            return
        values = self._eff_values()
        self.cal.set_efficiency_case(self.eff_case, values)
        self._changed()
        if self.eff_list.tree.exists(self.eff_case):
            self.eff_list.tree.item(self.eff_case, values=(self.eff_case, len(values["sources"])))

    def _fill_eff(self, select: str = ""):
        cases = self.cal.efficiency_cases() if self.cal else []
        self.eff_list.fill([(c, (c, len(self.cal.efficiency_case(c)["sources"])), "") for c in cases])
        self.eff_case = ""
        self.eff_list.select(select if select in cases else (cases[0] if cases else ""))
        self._eff_select()

    def eff_new(self):
        if not self.cal:
            return
        name = self._ask_name("New efficiency fit", "Name of the new fit (e.g. Fu_p13_2025):")
        if name and self._apply(lambda: self.cal.add_efficiency_case(name, {"sources": []}), "New efficiency fit"):
            self._fill_eff(name)

    def eff_duplicate(self):
        case = self.eff_list.selected()
        if not (self.cal and case):
            return
        name = self._ask_name("Duplicate", f"Name of the copy of {case}:", case + "_2")
        if name and self._apply(lambda: self.cal.add_efficiency_case(name, self.cal.efficiency_case(case)), "Duplicate"):
            self._fill_eff(name)

    def eff_rename(self):
        case = self.eff_list.selected()
        if not (self.cal and case):
            return
        name = self._ask_name("Rename", f"New name of {case}:", case)
        if name and name != case and self._apply(lambda: self.cal.rename_case(case, name), "Rename"):
            self._fill_eff(name)

    def eff_delete(self):
        case = self.eff_list.selected()
        if self.cal and case and messagebox.askyesno("Delete", f"Delete the efficiency fit {case}?", parent=self) \
                and self._apply(lambda: self.cal.delete_case(case), "Delete"):
            self._fill_eff()

    def fit_in_a5(self):
        case = self.eff_case
        if not case or not self.maybe_save():
            return
        page = self.app.pages["A5"]
        self.app.show_page("A5")
        page.refresh()
        page.sheet_case.set(case)
        page.load_sheet_case()

    # =============================================================== sources
    def _build_sources(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="Sources")
        wrap_label(f, "Certified calibration sources (source_description). 'name' must match the end of the spectrum "
                      "file names (e.g. ..._Fu_p13_Eu152-2020.TKA → Eu152-2020); its first part (Eu152) is the "
                      "material. Formats: period and period_sig with a unit (13.522y, 312.19d, 15h); activity with a "
                      "unit (45.4kBq, 1.36uCu); activity_sig [%] in percent; date of the activity YYYY_MM_DD. "
                      "Double-click a cell to edit it.", foreground=GREY).pack(anchor="w", **PAD)
        self.sources_table = TableEditor(f, height=16, col_width=100,
                                         on_change=lambda: self._table_edited("source_description", self.sources_table))
        self.sources_table.pack(fill="both", expand=True, **PAD)

    # ============================================================= materials
    def _build_materials(self, nb):
        sf = ScrollFrame(nb)
        nb.add(sf, text="Materials and nuclear data")
        f = sf.inner
        self.data_folder = PathField(f, "Nuclear data folder", kind="dir", to_text=self.p_rel,
                                     initialdir=lambda: self.p.workspace)
        self.data_folder.pack(fill="x", **PAD)
        self.data_folder.var.trace_add("write", self._data_folder_edited)
        wrap_label(f, "Generic path_data: holds the line data (<isotope>_<labo_ref>) and the integration windows "
                      "(spectrum_plot_out_<material>_<labo_ref>, written by A2).", foreground=GREY).pack(anchor="w", **PAD)
        self.data_files = ttk.Label(f, text="", foreground=GREY, justify="left", wraplength=1000)
        self.data_files.pack(anchor="w", **PAD)
        bar = ttk.Frame(f)
        bar.pack(fill="x", **PAD)
        ttk.Button(bar, text="Add material…", command=self.add_material).pack(side="left")
        ttk.Button(bar, text="Remove material…", command=self.remove_material).pack(side="left", padx=4)
        ttk.Label(f, text="tab_mat2peak: integration windows used by A3 for each material", style="Bold.TLabel").pack(anchor="w", padx=4)
        wrap_label(f, "One column per material (the first part of the source name). The first value is the name of "
                      "its windows file: spectrum_plot_out_<value>_<labo_ref>.", foreground=GREY).pack(anchor="w", padx=4)
        self.mat2peak = TableEditor(f, height=2, col_width=70,
                                    on_change=lambda: self._table_edited("tab_mat2peak", self.mat2peak))
        self.mat2peak.pack(fill="x", **PAD)
        ttk.Label(f, text="tab_mat2iso: isotopes whose lines A2 shows for each material", style="Bold.TLabel").pack(anchor="w", padx=4, pady=(8, 0))
        wrap_label(f, "One isotope per row, files <isotope>_<labo_ref> of the data folder. The scripts stop reading "
                      "at the first row whose first column is empty: keep the first column the longest.",
                   foreground=GREY).pack(anchor="w", padx=4)
        self.mat2iso = TableEditor(f, height=4, col_width=70,
                                   on_change=lambda: self._table_edited("tab_mat2iso", self.mat2iso))
        self.mat2iso.pack(fill="x", **PAD)

    def _table_edited(self, name: str, editor: TableEditor):
        if self._loading or not self.cal:
            return
        try:
            self.cal.set_generic_table(name, editor.table())
        except (KeyError, ValueError) as exc:
            messagebox.showerror("Calibration sheet", str(exc), parent=self)
            return
        self._changed()
        self._refresh_checks()

    def _refresh_checks(self):
        """Sources or materials changed: recheck every measurement case."""
        for case in self.cal.counting_cases():
            if self.meas_list.tree.exists(case):
                _, values, tag = self._meas_row(case)
                self.meas_list.tree.item(case, values=values, tags=(tag,) if tag else ())
        self._meas_checks()

    def _data_folder_edited(self, *_):
        if self._loading or not self.cal:
            return
        self.cal.set_data_folder(self.data_folder.get())
        self._changed()
        self._list_data_files()
        self._refresh_checks()

    def _list_data_files(self):
        folder = self._resolve(self.data_folder.get()) if self.data_folder.get() else None
        if not folder or not folder.is_dir():
            self.data_files.configure(text="✖ folder not found", foreground=COLOR["bad"])
            return
        windows = sorted(p.name[len("spectrum_plot_out_"):] for p in folder.glob("spectrum_plot_out_*"))
        self.data_files.configure(foreground=GREY, text="Integration windows available: " + (", ".join(windows) or "none"))

    def _materials(self) -> list[str]:
        return [h for h in self.mat2peak.table().header if h]

    def add_material(self):
        name = self._ask_name("Add material", "Material (first part of the source name, e.g. Co60 or In):")
        if not name:
            return
        if name in self._materials():
            messagebox.showerror("Add material", f"{name} is already a column.", parent=self)
            return
        windows = self._ask_name("Add material", f"Windows file of {name}: spectrum_plot_out_<value>_<labo_ref>.\n"
                                                 "Value:", name) or name
        for ed, first in ((self.mat2peak, windows), (self.mat2iso, name)):
            t = ed.table()
            rows = t.rows or [[]]
            t = Table(t.header + [name], [r + [first if i == 0 else ""] for i, r in enumerate(rows)])
            ed.load(t)
        self._table_edited("tab_mat2peak", self.mat2peak)
        self._table_edited("tab_mat2iso", self.mat2iso)

    def remove_material(self):
        name = self._ask_name("Remove material", "Material to remove from both tables:")
        if not name:
            return
        for ed in (self.mat2peak, self.mat2iso):
            t = ed.table()
            if name in t.header:
                i = t.header.index(name)
                ed.load(Table(t.header[:i] + t.header[i + 1:], [r[:i] + r[i + 1:] for r in t.rows]))
        self._table_edited("tab_mat2peak", self.mat2peak)
        self._table_edited("tab_mat2iso", self.mat2iso)

    # ================================================================ load/save
    def load(self):
        self.cal = CalibSheet(self.p.calib) if self.p.calib else None
        self.path_label.configure(text=f"Calibration sheet: {self.p.rel(self.p.calib) or '(choose it in the Project tab)'}")
        self._loading = True
        try:
            if self.cal:
                self.sources_table.load(self.cal.generic_table("source_description"))
                self.mat2peak.load(self.cal.generic_table("tab_mat2peak"))
                self.mat2iso.load(self.cal.generic_table("tab_mat2iso"))
                self.data_folder.set(self.cal.data_folder())
        finally:
            self._loading = False
        keep_m, keep_e = self.meas_case, self.eff_case
        self._fill_meas(keep_m)
        self._fill_eff(keep_e)
        if self.cal:
            self._list_data_files()
        self._show_duplicates()
        self.dirty = False
        self.dirty_label.configure(text="")

    def reload(self):
        if self.dirty and not messagebox.askyesno("Reload", "Discard the unsaved changes?", parent=self):
            return
        self.load()

    def save(self):
        if not self.cal:
            return
        try:
            self.cal.save()
        except OSError as exc:
            messagebox.showerror("Save", f"Could not save the calibration sheet:\n{exc}", parent=self)
            return
        self.app.log.append(f"# saved {self.p.rel(self.p.calib)}", "ok")
        self.load()
        self.app.refresh_pages(only=("A1", "A2", "A3", "A4", "A5"))

    def maybe_save(self) -> bool:
        """Before a run or when leaving: offer to save unsaved edits. Returns False if the user cancels."""
        if not self.dirty:
            return True
        ans = messagebox.askyesnocancel("Unsaved changes", "The calibration sheet has unsaved changes.\n\n"
                                        "Yes: save them · No: discard them · Cancel: go back", parent=self)
        if ans is None:
            return False
        if ans:
            self.save()
        else:
            self.load()
        return True

    def reload_if_clean(self):
        """A page wrote the sheet: show its new content (unless there are unsaved edits here)."""
        if not self.dirty:
            try:
                self.load()
            except Exception as exc:  # a broken sheet must not break the GUI
                self.app.log.append(f"# could not read the calibration sheet: {exc}", "err")
