"""Simulation tab: fill a simulation sheet (ZPyDosi.SimSheet) by pasting results from any Monte-Carlo code.

The sheet replaces the Serpent outputs of an experiment case: 'Use this sheet for the case' writes its path in
sss_path (and sss_path_nduc when it has random samples) of the experiment working copy.
"""
from __future__ import annotations

import shutil
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import numpy as np

from ..SimSheet.sim_sheet import (
    INFO_KEYS, RATE_HEADER, SampleSet, SimData, SimSheetError, big_pos, check_against_case, columns,
    grid_from_columns, is_sim_sheet, parse_table_text, read_sim_sheet, serpent_to_sim_data, to_group_values,
    write_sim_sheet,
)
from .sheets import ExperimentSheet, Table
from .widgets import PAD, KeyValueForm, PathField, ScrollFrame, TableEditor, wrap_label
from .workspace import open_path

ICON = {"ok": "✔", "warn": "⚠", "bad": "✖"}
COLOR = {"ok": "#1b7f3b", "warn": "#9a6700", "bad": "#b00020"}
GREY = "#555"
VALUE_KINDS = {"integrated over the group": "group", "per unit lethargy": "lethargy", "per MeV": "mev"}
SIG_KINDS = ("absolute", "relative", "%")
E_UNITS = {"MeV": 1.0, "keV": 1e-3, "eV": 1e-6}
XLSX = [("Simulation sheet", "*.xlsx"), ("All files", "*")]


def sig_to_abs(values, sig, kind: str):
    sig = np.asarray(sig, float)
    if kind == "relative":
        return sig * np.abs(values)
    if kind == "%":
        return sig / 100 * np.abs(values)
    return sig


class _Options(ttk.Frame):
    """How the pasted numbers are expressed."""

    def __init__(self, parent, energies=True, values=True, sig=True):
        super().__init__(parent)
        self.e_unit = tk.StringVar(value="MeV")
        self.v_kind = tk.StringVar(value=list(VALUE_KINDS)[0])
        self.s_kind = tk.StringVar(value="absolute")
        self.descending = tk.BooleanVar(value=False)
        if energies:
            ttk.Label(self, text="energies in").pack(side="left")
            ttk.Combobox(self, textvariable=self.e_unit, values=list(E_UNITS), width=5, state="readonly").pack(side="left", padx=(2, 10))
        if values:
            ttk.Label(self, text="fluxes").pack(side="left")
            ttk.Combobox(self, textvariable=self.v_kind, values=list(VALUE_KINDS), width=22, state="readonly").pack(side="left", padx=(2, 10))
        if sig:
            ttk.Label(self, text="uncertainties").pack(side="left")
            ttk.Combobox(self, textvariable=self.s_kind, values=SIG_KINDS, width=9, state="readonly").pack(side="left", padx=(2, 10))
        if values:
            ttk.Checkbutton(self, text="listed from high to low energy", variable=self.descending).pack(side="left")

    @property
    def kind(self):
        return VALUE_KINDS[self.v_kind.get()]


class SimTab(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.d: SimData | None = None
        self.path: Path | None = None
        self.dirty = False
        self._loading = False

        top = ttk.Frame(self)
        top.pack(fill="x", **PAD)
        ttk.Label(top, text="Experiment case").pack(side="left")
        self.case = ttk.Combobox(top, width=28, state="readonly")
        self.case.pack(side="left", padx=4)
        self.case.bind("<<ComboboxSelected>>", lambda _e: self.case_changed())
        self.case_label = ttk.Label(top, text="", foreground=GREY)
        self.case_label.pack(side="left", padx=8)

        row = ttk.Frame(self)
        row.pack(fill="x", **PAD)
        self.file = PathField(row, "Simulation sheet", filetypes=XLSX, initialdir=lambda: self.p.workspace,
                              on_change=self.open_sheet)
        self.file.pack(side="left", fill="x", expand=True)
        row = ttk.Frame(self)
        row.pack(fill="x", **PAD)
        ttk.Button(row, text="New sheet for this case…", command=self.new_sheet).pack(side="left")
        ttk.Button(row, text="Import from Serpent outputs…", command=self.import_serpent).pack(side="left", padx=4)
        ttk.Button(row, text="Use this sheet for the case", command=self.link_to_case).pack(side="left")
        self.dirty_label = ttk.Label(row, text="", foreground=COLOR["warn"])
        self.dirty_label.pack(side="left", padx=10)
        ttk.Button(row, text="Open file", command=lambda: self.path and open_path(self.path)).pack(side="right")
        ttk.Button(row, text="Reload", command=self.reload).pack(side="right", padx=4)
        ttk.Button(row, text="Save", style="Run.TButton", command=self.save).pack(side="right")
        wrap_label(self, "A simulation sheet holds the simulation results of one case in a layout that does not depend "
                         "on the Monte-Carlo code: copy the numbers from your code's output (or from a spreadsheet) "
                         "and paste them here. Normalisation: per source neutron, rr = N·Σ σ_g φ_g with N in "
                         "at/(barn·cm), σ in barn; uncertainties at 1σ. B4 needs the mean values, B2 the spectra, "
                         "B3 the random samples. The README worksheet of the file explains the layout.",
                   foreground=GREY).pack(anchor="w", **PAD)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, **PAD)
        self._build_mean()
        self._build_spectra()
        self._build_samples()
        self._build_checks()
        self.nb.bind("<<NotebookTabChanged>>", lambda _e: self.refresh_checks())

    @property
    def p(self):
        return self.app.project

    # ================================================================ build
    def _build_mean(self):
        sf = ScrollFrame(self.nb)
        self.nb.add(sf, text="Mean values (B4)")
        f = sf.inner
        ttk.Label(f, text="Simulation", style="Bold.TLabel").pack(anchor="w", padx=4)
        self.info = KeyValueForm(f, on_change=self._changed, width=40, hints=INFO_KEYS)
        self.info.pack(fill="x", **PAD)
        ttk.Label(f, text="Reaction rates (one row per dosimeter of the case)", style="Bold.TLabel").pack(anchor="w", padx=4)
        wrap_label(f, "Paste: 5 columns (dosimeter, iso, mt, rr, rr_sig) add or replace rows by name; 3 columns "
                      "(dosimeter, rr, rr_sig) fill existing rows by name; 1 or 2 columns (rr [, rr_sig]) fill the "
                      "rows in order from the first selected row.", foreground=GREY).pack(anchor="w", **PAD)
        bar = ttk.Frame(f)
        bar.pack(fill="x", **PAD)
        ttk.Button(bar, text="Add the dosimeters of the case", command=self.add_case_dosimeters).pack(side="left")
        ttk.Button(bar, text="Paste", command=self.paste_rates).pack(side="left", padx=4)
        self.rate_opts = _Options(bar, energies=False, values=False)
        self.rate_opts.pack(side="left", padx=10)
        self.rates = TableEditor(f, height=14, on_change=self._changed)
        self.rates.pack(fill="both", expand=True, **PAD)

    def _build_spectra(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Spectra (B2)")
        wrap_label(f, "One neutron spectrum per dosimeter, all on the same energy groups. First paste the group "
                      "boundaries (one column of n+1 energies, or two columns E_low, E_high), then select one or "
                      "more dosimeters and paste their spectra: one column per dosimeter (values), or two "
                      "(value, uncertainty). Use 'Load from text file' for long outputs.", foreground=GREY).pack(anchor="w", **PAD)
        self.spec_opts = _Options(f)
        self.spec_opts.pack(anchor="w", **PAD)
        bar = ttk.Frame(f)
        bar.pack(fill="x", **PAD)
        ttk.Button(bar, text="Paste energy grid", command=lambda: self.set_grid("spectra", self._clipboard())).pack(side="left")
        ttk.Button(bar, text="Energy grid from text file…", command=lambda: self.set_grid("spectra", self._file_text())).pack(side="left", padx=4)
        self.spec_grid_label = ttk.Label(bar, text="", foreground=GREY)
        self.spec_grid_label.pack(side="left", padx=8)
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        self.spec_list = ttk.Treeview(body, columns=("name", "status"), show="headings", height=16, selectmode="extended")
        self.spec_list.heading("name", text="dosimeter")
        self.spec_list.heading("status", text="spectrum")
        self.spec_list.column("name", width=200)
        self.spec_list.column("status", width=200)
        self.spec_list.pack(side="left", fill="y", **PAD)
        side = ttk.Frame(body)
        side.pack(side="left", fill="y", **PAD)
        for text, cmd in (("Paste spectra into the selected dosimeters", lambda: self.paste_spectra(self._clipboard())),
                          ("Load them from a text file…", lambda: self.paste_spectra(self._file_text())),
                          ("Plot the selected spectra", self.plot_spectra),
                          ("Remove the selected spectra", self.remove_spectra)):
            ttk.Button(side, text=text, command=cmd).pack(fill="x", pady=2)

    def _build_samples(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Random samples (B3)")
        wrap_label(f, "Results of N simulations with randomly sampled nuclear data (TMC): for each position, the "
                      "group fluxes of every simulation, one column per simulation. Column k must be the same "
                      "simulation at every position (the correlations between positions come from there). Each "
                      "dosimeter uses the position named after its pos_barre (_3 and _5 read as _1).",
                   foreground=GREY).pack(anchor="w", **PAD)
        self.samp_opts = _Options(f, sig=False)
        self.samp_opts.pack(anchor="w", **PAD)
        bar = ttk.Frame(f)
        bar.pack(fill="x", **PAD)
        ttk.Button(bar, text="Paste energy grid", command=lambda: self.set_grid("samples", self._clipboard())).pack(side="left")
        ttk.Button(bar, text="Energy grid from text file…", command=lambda: self.set_grid("samples", self._file_text())).pack(side="left", padx=4)
        ttk.Button(bar, text="Same grid as the spectra", command=self.samples_grid_from_spectra).pack(side="left")
        self.samp_grid_label = ttk.Label(bar, text="", foreground=GREY)
        self.samp_grid_label.pack(side="left", padx=8)
        self.pos_hint = ttk.Label(f, text="", foreground=GREY)
        self.pos_hint.pack(anchor="w", **PAD)
        body = ttk.Frame(f)
        body.pack(fill="both", expand=True)
        self.pos_list = ttk.Treeview(body, columns=("pos", "n"), show="headings", height=14, selectmode="browse")
        self.pos_list.heading("pos", text="position")
        self.pos_list.heading("n", text="samples")
        self.pos_list.column("pos", width=140)
        self.pos_list.column("n", width=90)
        self.pos_list.pack(side="left", fill="y", **PAD)
        side = ttk.Frame(body)
        side.pack(side="left", fill="y", **PAD)
        self.append = tk.BooleanVar(value=False)
        for text, cmd in (("Add positions…", self.add_positions),
                          ("Add the positions of the case", self.add_case_positions),
                          ("Rename position…", self.rename_position),
                          ("Remove position", self.remove_position)):
            ttk.Button(side, text=text, command=cmd).pack(fill="x", pady=2)
        side = ttk.Frame(body)
        side.pack(side="left", fill="y", padx=12, pady=3)
        ttk.Checkbutton(side, text="add the pasted columns as new samples\n(otherwise they replace the samples)",
                        variable=self.append).pack(anchor="w")
        for text, cmd in (("Paste samples (one column each)", lambda: self.paste_samples(self._clipboard())),
                          ("Load samples from a text file…", lambda: self.paste_samples(self._file_text())),
                          ("Paste statistical uncertainty (1 column, relative)", self.paste_stat),
                          ("Plot the samples of the position", self.plot_samples)):
            ttk.Button(side, text=text, command=cmd).pack(fill="x", pady=2)

    def _build_checks(self):
        f = ttk.Frame(self.nb)
        self.nb.add(f, text="Checks")
        wrap_label(f, "The sheet compared with the dosimeters of the selected case (what B2, B3 and B4 will need).",
                   foreground=GREY).pack(anchor="w", **PAD)
        self.checks = tk.Text(f, height=20, wrap="word", font=("TkDefaultFont", 10))
        for lvl, c in COLOR.items():
            self.checks.tag_configure(lvl, foreground=c)
        self.checks.pack(fill="both", expand=True, **PAD)

    # ============================================================ helpers
    def _changed(self, *_):
        if self._loading:
            return
        self.dirty = True
        self.dirty_label.configure(text="● unsaved changes")

    def _exp(self) -> ExperimentSheet | None:
        return self.app.experiment_tab.exp

    def case_dosimeters(self) -> list[tuple[str, str, str, str]]:
        exp, case = self._exp(), self.case.get()
        if not (exp and case):
            return []
        t = exp.case_table(case, "dosimeters")
        if not t or "name" not in t.header:
            return []
        col = {h: [str(c).strip() for c in t.column(h)] for h in ("name", "iso", "mt", "pos_barre") if h in t.header}
        out, seen = [], set()
        for i, name in enumerate(col["name"]):
            if name and name not in seen:
                seen.add(name)
                out.append((name, *(col[h][i] if h in col else "" for h in ("iso", "mt", "pos_barre"))))
        return out

    def _clipboard(self) -> str:
        try:
            return self.clipboard_get()
        except tk.TclError:
            messagebox.showinfo("Paste", "The clipboard is empty: copy the numbers first.", parent=self)
            return ""

    def _file_text(self) -> str:
        path = filedialog.askopenfilename(parent=self, initialdir=self.p.workspace or None,
                                          filetypes=[("Text", "*.txt *.dat *.csv *.out *.m"), ("All files", "*")])
        return Path(path).read_text(errors="replace") if path else ""

    def _parse(self, text: str):
        rows, skipped = parse_table_text(text)
        if skipped:
            self.app.log.append(f"# paste: {skipped} non-numeric line(s) skipped")
        return rows

    def _need_sheet(self) -> bool:
        if self.d is None:
            messagebox.showinfo("Simulation sheet", "Open a simulation sheet, or create one with 'New sheet for "
                                "this case…'.", parent=self)
            return False
        return True

    def _error(self, exc):
        messagebox.showerror("Simulation sheet", str(exc), parent=self)

    # =============================================================== load
    def load(self):
        """Called when the sheets of the project are (re)loaded."""
        exp = self._exp()
        cases = exp.cases() if exp else []
        self.case["values"] = cases
        if self.case.get() not in cases:
            self.case.set(self.p.cases[0] if self.p.cases and self.p.cases[0] in cases else (cases[0] if cases else ""))
        self.case_changed(ask=False)

    def case_values(self) -> dict:
        exp, case = self._exp(), self.case.get()
        return exp.case_values(case) if exp and case else {}

    def case_changed(self, ask=True):
        v = self.case_values()
        sss, nduc = v.get("sss_path", ""), v.get("sss_path_nduc", "")
        self.case_label.configure(text=f"sss_path: {sss or '-'}    sss_path_nduc: {' '.join(nduc.split()) or '-'}")
        if is_sim_sheet(sss) and self.p.resolve(sss).is_file():
            path = self.p.resolve(sss)
            if path != self.path:
                if ask and not self.maybe_save():
                    return
                self.file.set(self.p.rel(path))
                self._open(path)
        self._show_positions_hint()
        self.refresh_checks()

    def open_sheet(self, value):
        if not value:
            return
        path = self.p.resolve(value)
        if path == self.path:
            return
        if not self.maybe_save():
            return
        self._open(path)

    def _open(self, path: Path):
        try:
            self.d = read_sim_sheet(path)
        except SimSheetError as exc:
            self._error(exc)
            return
        self.path = path
        self._show()

    def reload(self):
        if self.path and (not self.dirty or messagebox.askyesno("Reload", "Discard the unsaved changes?", parent=self)):
            self._open(self.path)

    def _show(self):
        self._loading = True
        d = self.d
        self.info.load({k: str(d.info.get(k, "")) for k in list(INFO_KEYS) + [k for k in d.info if k not in INFO_KEYS]})
        self.rates.load(Table(RATE_HEADER, [[_txt(c) for c in r] for r in d.rates]))
        self._show_spectra()
        self._show_samples()
        self._loading = False
        self.dirty = False
        self.dirty_label.configure(text="")
        self.refresh_checks()

    def _show_spectra(self):
        d = self.d
        g = d.spectra_grid
        self.spec_grid_label.configure(text="no energy grid yet" if g is None else
                                       f"{len(g) - 1} groups, {g[0]:.4g} – {g[-1]:.4g} MeV")
        self.spec_list.delete(*self.spec_list.get_children())
        names = [n for n, *_ in self.case_dosimeters()]
        names += [n for n in d.spectra if n not in names]
        for n in names:
            s = d.spectrum(n)
            self.spec_list.insert("", "end", iid=n, values=(n, "✔ present" if s is not None else "–"))

    def _show_samples(self):
        d = self.d
        g = d.samples_grid
        self.samp_grid_label.configure(text="no energy grid yet" if g is None else
                                       f"{len(g) - 1} groups, {g[0]:.4g} – {g[-1]:.4g} MeV")
        sel = self.pos_list.selection()
        self.pos_list.delete(*self.pos_list.get_children())
        for pos, s in d.samples.items():
            self.pos_list.insert("", "end", iid=pos, values=(pos, s.values.shape[0]))
        if sel and self.pos_list.exists(sel[0]):
            self.pos_list.selection_set(sel[0])
        self._show_positions_hint()

    def _show_positions_hint(self):
        pos = sorted({big_pos(p) for *_x, p in self.case_dosimeters() if p})
        self.pos_hint.configure(text="Positions used by the dosimeters of the case: " + (", ".join(pos) or "-"))

    # =============================================================== save
    def _collect(self):
        d = self.d
        d.info = self.info.values()
        rows = []
        for r in self.rates.table().rows:
            if any(str(c).strip() for c in r):
                rows.append([str(c).strip() for c in r])
        d.rates = rows

    def save(self) -> bool:
        if self.d is None or self.path is None:
            return True
        self._collect()
        try:
            if self.path.is_file():
                shutil.copy2(self.path, self.path.with_name(self.path.stem + ".previous.xlsx"))
            write_sim_sheet(self.path, self.d)
        except Exception as exc:
            self._error(f"Could not save {self.path}: {exc}")
            return False
        self.dirty = False
        self.dirty_label.configure(text="")
        self.app.log.append(f"# saved {self.p.rel(self.path)} (previous version: "
                            f"{self.path.stem}.previous.xlsx)", "ok")
        self.refresh_checks()
        return True

    def maybe_save(self) -> bool:
        if not self.dirty:
            return True
        ans = messagebox.askyesnocancel("Unsaved changes", "The simulation sheet has unsaved changes. Save them?",
                                        parent=self)
        if ans is None:
            return False
        if ans:
            return self.save()
        self.dirty = False
        self.dirty_label.configure(text="")
        return True

    # ======================================================== new / import
    def _ask_new_path(self, default_name: str) -> Path | None:
        folder = self.p.ws / "simulations"
        folder.mkdir(parents=True, exist_ok=True)
        path = filedialog.asksaveasfilename(parent=self, initialdir=str(folder), initialfile=default_name,
                                            defaultextension=".xlsx", filetypes=XLSX)
        return Path(path) if path else None

    def new_sheet(self):
        if not self.maybe_save():
            return
        case = self.case.get() or "simulation"
        path = self._ask_new_path(f"sim_{case}.xlsx")
        if not path:
            return
        d = SimData()
        d.rates = [[n, iso, mt, "", ""] for n, iso, mt, _p in self.case_dosimeters()]
        write_sim_sheet(path, d)
        self.file.set(self.p.rel(path))
        self._open(path)
        self.app.log.append(f"# new simulation sheet {self.p.rel(path)} with the {len(d.rates)} dosimeter(s) of {case}", "ok")

    def import_serpent(self):
        if not self.maybe_save():
            return
        v = self.case_values()
        sss = v.get("sss_path", "")
        nduc = v.get("sss_path_nduc", "").split()
        if is_sim_sheet(sss):
            messagebox.showinfo("Import", "The case already uses a simulation sheet (sss_path). Import needs the "
                                "Serpent output prefix in sss_path.", parent=self)
            return
        prefix = simpledialog.askstring("Import from Serpent", "Serpent output prefix (sss_path):", initialvalue=sss,
                                        parent=self)
        if not prefix:
            return
        samples = None
        if len(nduc) == 2 and not is_sim_sheet(nduc[0]):
            if messagebox.askyesno("Import", f"Also import the random-sampling runs {nduc[0]}1, {nduc[0]}2, … "
                                   f"(positions {nduc[1]})?", parent=self):
                order = simpledialog.askinteger(
                    "Import", "Merge the energy groups of the samples 2^n by 2^n to keep the file small "
                    "(n = 0 keeps every group; run B3 with gr_order=0 on the result):",
                    initialvalue=4, minvalue=0, maxvalue=10, parent=self)
                if order is None:
                    return
                samples = (nduc[0], nduc[1].split("/"), order)
        path = self._ask_new_path(f"sim_{self.case.get() or 'serpent'}.xlsx")
        if not path:
            return
        self.config(cursor="watch")
        self.update_idletasks()
        try:
            old = Path.cwd()
            import os
            os.chdir(self.p.ws)
            try:
                d = serpent_to_sim_data(prefix, *(samples if samples else (None, None, 0)))
            finally:
                os.chdir(old)
            write_sim_sheet(path, d)
        except (SimSheetError, OSError, ValueError, IndexError) as exc:
            self._error(f"Import failed: {exc}")
            return
        finally:
            self.config(cursor="")
        self.file.set(self.p.rel(path))
        self._open(path)
        self.app.log.append(f"# imported {prefix} into {self.p.rel(path)}", "ok")

    def link_to_case(self):
        exp, case = self._exp(), self.case.get()
        if not (exp and case and self.path):
            messagebox.showinfo("Use this sheet", "Choose a case and a simulation sheet first.", parent=self)
            return
        if not (self.save() and self.app.experiment_tab.maybe_save()):
            return
        exp = self._exp()
        values = exp.case_values(case)
        rel = self.p.rel(self.path)
        old = {k: values.get(k, "") for k in ("sss_path", "sss_path_nduc")}
        msg = f"In the experiment working copy, case {case}:\n\nsss_path = {rel}"
        new = {"sss_path": rel}
        if self.d.samples:
            new["sss_path_nduc"] = rel
            msg += f"\nsss_path_nduc = {rel}"
        if "sss_path_nduc" in new and "sss_path_nduc" not in values:
            msg += "\n(the case has no sss_path_nduc row: add it in the Experiment tab)"
            new.pop("sss_path_nduc")
        if not messagebox.askyesno("Use this sheet", msg + "\n\nPrevious values are written in the log.", parent=self):
            return
        values.update(new)
        exp.set_case_values(case, values)
        exp.save()
        self.app.log.append(f"# {case}: previous sss_path = {old['sss_path']!r}, sss_path_nduc = {old['sss_path_nduc']!r}")
        self.app.log.append(f"# {case}: now " + ", ".join(f"{k} = {v}" for k, v in new.items()), "ok")
        self.app.experiment_tab.load()
        self.case_changed(ask=False)
        self.app.refresh_pages()

    # ====================================================== reaction rates
    def add_case_dosimeters(self):
        if not self._need_sheet():
            return
        t = self.rates.table()
        have = {r[0] for r in t.rows}
        added = [[n, iso, mt, "", ""] for n, iso, mt, _p in self.case_dosimeters() if n not in have]
        if added:
            self.rates.load(Table(RATE_HEADER, t.rows + added))
            self._changed()
        self.app.log.append(f"# {len(added)} dosimeter row(s) added")

    def paste_rates(self):
        if not self._need_sheet():
            return
        text = self._clipboard()
        lines = [ln for ln in text.replace("\r", "\n").split("\n") if ln.strip()]
        if not lines:
            return
        sep = "\t" if any("\t" in ln for ln in lines) else (";" if any(";" in ln for ln in lines) else None)
        cells = [[c.strip() for c in (ln.split(sep) if sep else ln.split())] for ln in lines]
        t = self.rates.table()
        rows = [list(r) for r in t.rows]
        kind = self.rate_opts.s_kind.get()
        from ..SimSheet.sim_sheet import to_float

        def num(c):
            return to_float(c)

        def sig(v, s):
            return float(sig_to_abs(np.array([v]), np.array([s]), kind)[0])

        n_done, skipped = 0, 0
        ncol = max(len(c) for c in cells)
        try:
            if ncol >= 5:
                for c in cells:
                    try:
                        v, s = num(c[3]), num(c[4])
                    except (ValueError, IndexError):
                        skipped += 1
                        continue
                    new = [c[0], c[1], c[2], repr(v), repr(sig(v, s))]
                    idx = next((i for i, r in enumerate(rows) if r[0] == c[0]), None)
                    if idx is None:
                        rows.append(new)
                    else:
                        rows[idx] = new
                    n_done += 1
            elif ncol == 3:
                for c in cells:
                    try:
                        v, s = num(c[1]), num(c[2])
                    except (ValueError, IndexError):
                        skipped += 1
                        continue
                    idx = next((i for i, r in enumerate(rows) if r[0] == c[0]), None)
                    if idx is None:
                        rows.append([c[0], "", "", repr(v), repr(sig(v, s))])
                    else:
                        rows[idx][3:5] = [repr(v), repr(sig(v, s))]
                    n_done += 1
            else:
                sel = self.rates.selected_indices()
                start = min(sel) if sel else 0
                vals = []
                for c in cells:
                    try:
                        vals.append([num(x) for x in c])
                    except ValueError:
                        skipped += 1
                if start + len(vals) > len(rows):
                    raise SimSheetError(f"{len(vals)} values pasted from row {start + 1}, the table has {len(rows)} rows: "
                                        "add the dosimeters first")
                for k, c in enumerate(vals):
                    rows[start + k][3] = repr(c[0])
                    if len(c) > 1:
                        rows[start + k][4] = repr(sig(c[0], c[1]))
                    n_done += 1
        except SimSheetError as exc:
            self._error(exc)
            return
        self.rates.load(Table(RATE_HEADER, rows))
        self._changed()
        self.app.log.append(f"# reaction rates: {n_done} row(s) pasted" + (f", {skipped} line(s) skipped" if skipped else ""))

    # ============================================================ spectra
    def set_grid(self, which: str, text: str):
        if not (text and self._need_sheet()):
            return
        opts = self.spec_opts if which == "spectra" else self.samp_opts
        try:
            cols = columns(self._parse(text))
            raw = [c[~np.isnan(c)] for c in cols]
            descending = bool(len(raw[0]) > 1 and raw[0][0] > raw[0][-1])
            grid = grid_from_columns(cols) * E_UNITS[opts.e_unit.get()]
        except (SimSheetError, IndexError) as exc:
            self._error(exc)
            return
        d = self.d
        current = d.spectra if which == "spectra" else d.samples
        old = d.spectra_grid if which == "spectra" else d.samples_grid
        if current and old is not None and len(old) != len(grid):
            if not messagebox.askyesno("Energy grid", f"The new grid has {len(grid) - 1} groups, the existing data "
                                       f"{len(old) - 1}: remove the existing data?", parent=self):
                return
            current.clear()
        if which == "spectra":
            d.spectra_grid = grid
            self._show_spectra()
        else:
            d.samples_grid = grid
            self._show_samples()
        opts.descending.set(descending)
        self._changed()
        self.app.log.append(f"# {which}: energy grid of {len(grid) - 1} groups"
                            + (" (given from high to low energy)" if descending else ""))

    def _values_from_columns(self, cols, grid, opts):
        """Pasted columns -> group-integrated values in ascending energy order."""
        n = len(grid) - 1
        out = []
        for c in cols:
            c = c[~np.isnan(c)]
            if len(c) != n:
                raise SimSheetError(f"a pasted column has {len(c)} numbers, the energy grid has {n} groups")
            if opts.descending.get():
                c = c[::-1]
            out.append(c)
        return out

    def paste_spectra(self, text: str):
        if not (text and self._need_sheet()):
            return
        d = self.d
        if d.spectra_grid is None:
            messagebox.showinfo("Spectra", "Paste the energy grid first.", parent=self)
            return
        names = list(self.spec_list.selection())
        if not names:
            messagebox.showinfo("Spectra", "Select the dosimeter(s) in the list first (in the order of the pasted "
                                "columns).", parent=self)
            return
        names.sort(key=lambda n: self.spec_list.index(n))
        try:
            cols = self._values_from_columns(columns(self._parse(text)), d.spectra_grid, self.spec_opts)
            if len(cols) == len(names):
                pairs = [(c, np.zeros_like(c)) for c in cols]
            elif len(cols) == 2 * len(names):
                pairs = [(cols[2 * i], cols[2 * i + 1]) for i in range(len(names))]
            else:
                raise SimSheetError(f"{len(cols)} column(s) pasted for {len(names)} dosimeter(s): give one column per "
                                    "dosimeter, or two (value, uncertainty)")
            for name, (v, s) in zip(names, pairs):
                s = sig_to_abs(v, s, self.spec_opts.s_kind.get())
                k = self.spec_opts.kind
                d.spectra[name] = (to_group_values(v, d.spectra_grid, k), to_group_values(s, d.spectra_grid, k))
        except SimSheetError as exc:
            self._error(exc)
            return
        self._show_spectra()
        self._changed()
        self.app.log.append(f"# spectra pasted for {', '.join(names)}")

    def remove_spectra(self):
        names = [n for n in self.spec_list.selection() if self.d and n in self.d.spectra]
        if names and messagebox.askyesno("Spectra", f"Remove the spectra of {', '.join(names)}?", parent=self):
            for n in names:
                del self.d.spectra[n]
            self._show_spectra()
            self._changed()

    def plot_spectra(self):
        if not self.d or self.d.spectra_grid is None:
            return
        g = self.d.spectra_grid
        du = np.log(g[1:]) - np.log(g[:-1])
        curves = [(n, self.d.spectrum(n)) for n in self.spec_list.selection()]
        curves = [(n, s) for n, s in curves if s is not None] or list(self.d.spectra.items())[:10]
        _plot(self, "Spectra (flux per unit lethargy)", g, [(n, v / du) for n, (v, _s) in curves],
              "flux per unit lethargy")

    # ============================================================ samples
    def _selected_pos(self):
        sel = self.pos_list.selection()
        if not sel:
            messagebox.showinfo("Random samples", "Select a position first.", parent=self)
            return None
        return sel[0]

    def add_positions(self):
        if not self._need_sheet():
            return
        text = simpledialog.askstring("Positions", "Position name(s), separated by '/' (e.g. P1_1/P2_1/C):", parent=self)
        if text:
            self._add_positions([p.strip() for p in text.split("/") if p.strip()])

    def add_case_positions(self):
        if self._need_sheet():
            self._add_positions(sorted({big_pos(p) for *_x, p in self.case_dosimeters() if p}))

    def _add_positions(self, names):
        d = self.d
        bad = [p for p in names if any(ch in p for ch in "[]:*?/\\") or len(p) > 23]
        if bad:
            self._error("Invalid position name(s) (max 23 characters, no []:*?/\\): " + ", ".join(bad))
            return
        n = d.n_samples()
        ng = 0 if d.samples_grid is None else len(d.samples_grid) - 1
        for p in names:
            if p not in d.samples:
                d.samples[p] = SampleSet(np.zeros((n, ng)) if n else np.zeros((0, ng)))
        self._show_samples()
        self._changed()

    def rename_position(self):
        pos = self._selected_pos()
        if not pos:
            return
        new = simpledialog.askstring("Rename", f"New name for {pos}:", initialvalue=pos, parent=self)
        if new and new != pos and new not in self.d.samples:
            self.d.samples = {(new if k == pos else k): v for k, v in self.d.samples.items()}
            self._show_samples()
            self._changed()

    def remove_position(self):
        pos = self._selected_pos()
        if pos and messagebox.askyesno("Remove", f"Remove the position {pos} and its samples?", parent=self):
            del self.d.samples[pos]
            self._show_samples()
            self._changed()

    def samples_grid_from_spectra(self):
        if self._need_sheet() and self.d.spectra_grid is not None:
            if self.d.samples and self.d.samples_grid is not None and len(self.d.samples_grid) != len(self.d.spectra_grid):
                if not messagebox.askyesno("Energy grid", "Different number of groups: remove the existing samples?", parent=self):
                    return
                self.d.samples = {p: SampleSet(np.zeros((0, len(self.d.spectra_grid) - 1))) for p in self.d.samples}
            self.d.samples_grid = self.d.spectra_grid.copy()
            self._show_samples()
            self._changed()

    def paste_samples(self, text: str):
        if not text:
            return
        pos = self._selected_pos()
        if not pos:
            return
        d = self.d
        if d.samples_grid is None:
            messagebox.showinfo("Random samples", "Paste the energy grid first.", parent=self)
            return
        try:
            cols = self._values_from_columns(columns(self._parse(text)), d.samples_grid, self.samp_opts)
            if not cols:
                raise SimSheetError("nothing to read")
            new = np.array([to_group_values(c, d.samples_grid, self.samp_opts.kind) for c in cols])
        except SimSheetError as exc:
            self._error(exc)
            return
        old = d.samples[pos]
        if self.append.get() and old.values.size:
            vals = np.vstack([old.values, new])
        else:
            vals = new
        d.samples[pos] = SampleSet(vals, old.stat_rel_sig)
        self._show_samples()
        self._changed()
        self.app.log.append(f"# {pos}: {new.shape[0]} sample(s) pasted, {vals.shape[0]} in total")

    def paste_stat(self):
        pos = self._selected_pos()
        if not pos or self.d.samples_grid is None:
            return
        try:
            cols = self._values_from_columns(columns(self._parse(self._clipboard())), self.d.samples_grid, self.samp_opts)
        except SimSheetError as exc:
            self._error(exc)
            return
        if cols:
            self.d.samples[pos].stat_rel_sig = cols[0]
            self._changed()

    def plot_samples(self):
        pos = self._selected_pos()
        if not pos:
            return
        s, g = self.d.samples[pos], self.d.samples_grid
        if not s.values.size:
            return
        du = np.log(g[1:]) - np.log(g[:-1])
        curves = [(f"sample_{k + 1}", v / du) for k, v in enumerate(s.values[:50])]
        _plot(self, f"Random samples at {pos}", g, curves, "flux per unit lethargy", legend=False,
              extra=("mean", s.values.mean(axis=0) / du))

    # ============================================================= checks
    def refresh_checks(self):
        self.checks.configure(state="normal")
        self.checks.delete("1.0", "end")
        if self.d is None:
            self.checks.insert("end", "No simulation sheet open.")
        else:
            if self.dirty:
                self._collect()
            dos = self.case_dosimeters()
            self.checks.insert("end", f"Case {self.case.get() or '-'}: {len(dos)} dosimeter(s)\n\n")
            for lvl, msg in check_against_case(self.d, dos, need=("rates", "spectra", "samples")):
                self.checks.insert("end", f"{ICON[lvl]} {msg}\n", lvl)
            v = self.case_values()
            if self.path and self.p.rel(self.path) != v.get("sss_path", "").strip():
                self.checks.insert("end", "\n⚠ the case does not use this sheet yet: click 'Use this sheet for the case'\n", "warn")
        self.checks.configure(state="disabled")


def _txt(v) -> str:
    if isinstance(v, float):
        return repr(v)
    return "" if v is None else str(v)


def _plot(parent, title, grid, curves, ylabel, legend=True, extra=None):
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    from matplotlib.figure import Figure
    w = tk.Toplevel(parent)
    w.title(title)
    fig = Figure(figsize=(8, 5), dpi=100)
    ax = fig.add_subplot(111)
    for name, v in curves:
        ax.stairs(v, grid, label=name, linewidth=0.8, alpha=0.6 if extra else 1)
    if extra:
        ax.stairs(extra[1], grid, label=extra[0], color="k", linewidth=1.5)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Energy [MeV]")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    if legend or extra:
        ax.legend(fontsize=7)
    fig.tight_layout()
    canvas = FigureCanvasTkAgg(fig, master=w)
    canvas.draw()
    NavigationToolbar2Tk(canvas, w)
    canvas.get_tk_widget().pack(fill="both", expand=True)
