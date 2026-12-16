"""The step pages of walkthroughs A (spectrometry) and B (counts to C/E)."""
from __future__ import annotations

import shutil
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from ..SimSheet.sim_sheet import is_sim_sheet
from . import steps as st
from .sheets import CalibSheet, ExperimentSheet, Table, TemplateSheet, write_efficiency_case_csv
from .widgets import PAD, CheckList, KeyValueForm, LabeledEntry, PathField, TableEditor, show_image, wrap_label
from .workspace import ensure_data_spectrometry, list_count_outputs, open_path

SPECTRA = [("Spectra", "*.TKA *.tka"), ("All files", "*")]


def seed_value(entry) -> int | None:
    """A seed field: an integer >= 0 makes the Monte-Carlo sampling reproducible; empty means random."""
    text = entry.get()
    try:
        return int(text) if text and int(text) >= 0 else None
    except ValueError:
        return None


def detector_from_name(path: str) -> str:
    """Detector id in a spectrum name 'YYYY_MM_DD_hh_mm_ss_<detector>_<position>_<name>.TKA'."""
    parts = Path(path).name.split("_")
    return parts[6] if len(parts) > 6 else ""


class StepPage(ttk.Frame):
    """A step: description, inputs/options, Run button, results."""

    step = ""
    description = ""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        title = f"{self.step} · {st.TITLES[self.step]}   —   {Path(st.SCRIPTS[self.step]).name}"
        ttk.Label(self, text=title, style="Title.TLabel").pack(anchor="w", **PAD)
        wrap_label(self, self.description).pack(anchor="w", fill="x", **PAD)
        self.opts = ttk.LabelFrame(self, text="Inputs and options")
        self.opts.pack(fill="x", **PAD)
        bar = ttk.Frame(self)
        bar.pack(fill="x", **PAD)
        self.run_button = ttk.Button(bar, text="▶  Run", style="Run.TButton", command=self.run)
        self.run_button.pack(side="left")
        ttk.Button(bar, text="Show command", command=self.show_command).pack(side="left", padx=6)
        ttk.Button(bar, text="Open workspace folder", command=lambda: open_path(self.p.ws)).pack(side="left")
        self.status = ttk.Label(bar, text="")
        self.status.pack(side="left", padx=12)
        self.res = ttk.LabelFrame(self, text="Results")
        self.res.pack(fill="both", expand=True, **PAD)
        self.build_options(self.opts)
        self.build_results(self.res)

    # ------------------------------------------------------------- helpers
    @property
    def p(self):
        return self.app.project

    def bool_var(self, parent, text: str, value: bool = False) -> tk.BooleanVar:
        var = tk.BooleanVar(value=value)
        ttk.Checkbutton(parent, text=text, variable=var).pack(anchor="w", **PAD)
        return var

    def path_field(self, parent, label, kind="file", filetypes=None) -> PathField:
        f = PathField(parent, label, kind=kind, filetypes=filetypes, to_text=self.p_rel,
                      initialdir=lambda: self.p.workspace)
        f.pack(fill="x", **PAD)
        return f

    def p_rel(self, path: str) -> str:
        return self.p.rel(path)

    def exists(self, rel_path: str, what: str) -> bool:
        if not rel_path or not self.p.resolve(rel_path).exists():
            messagebox.showerror("Missing file", f"{what} not found:\n{rel_path or '(empty)'}", parent=self)
            return False
        return True

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    # --------------------------------------------------------- to override
    def build_options(self, frame) -> None: ...

    def build_results(self, frame) -> None: ...

    def refresh(self) -> None:
        """Fill defaults from the project and sheets (called when the page is shown)."""

    def prepare(self) -> bool:
        """Write the files the command needs. Return False to cancel the run."""
        return True

    def command(self) -> st.Command:
        raise NotImplementedError

    def on_result(self, res) -> None: ...

    # ---------------------------------------------------------------- run
    def run(self, on_done=None) -> None:
        if self.app.check_ready() and self.app.calib_tab.maybe_save() and self.app.sim_tab.maybe_save() and self.prepare():
            self.app.run_command(self, self.command(), on_done=on_done)

    def show_command(self) -> None:
        try:
            text = self.command().display(self.p.scripts_dir or "$ZPY/Scripts")
        except Exception as exc:
            text = f"(incomplete inputs: {exc})"
        self.app.show_text(f"{self.step} command (run from {self.p.workspace})", "cd " + self.p.workspace + "\n" + text)


# ============================================================ walkthrough A
class A1Energy(StepPage):
    step = "A1"
    description = ("Calibrates the spectrometer in energy (channel → keV) from an Eu-152 spectrum: the 121.8 and "
                   "344.3 keV lines are found automatically, then all Eu-152 lines are fitted. Run it once per "
                   "detector, and again after any gain change. Write the coefficients into the sheets used by "
                   "the next steps with the button below the results.")

    def build_options(self, f):
        self.tka = self.path_field(f, "Eu-152 spectrum (.TKA)", filetypes=SPECTRA)
        self.peak_x = self.bool_var(f, "A lead X-ray peak is stronger than the 121.8 keV line (peak_x)")
        self.show = self.bool_var(f, "Show the fit window")

    def build_results(self, f):
        self.result = ttk.Label(f, text="Not run yet.", font=("TkFixedFont", 10))
        self.result.pack(anchor="w", **PAD)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Write a, b into:").pack(side="left")
        self.target = ttk.Combobox(row, width=55, state="readonly")
        self.target.pack(side="left", padx=4)
        self.write_btn = ttk.Button(row, text="Write", command=self.write, state="disabled")
        self.write_btn.pack(side="left")
        self.coeffs = None

    def refresh(self):
        targets = []
        if self.p.template:
            targets += [f"Dosimeter template · nrj_calib_{d}" for d in TemplateSheet(self.p.template).detectors()]
        if self.p.calib:
            cal = CalibSheet(self.p.calib)
            targets += [f"Calibration sheet · case {c}" for c in cal.counting_cases()]
            if not self.tka.get():
                for c in cal.counting_cases():
                    path = cal.counting_case(c)["path_data"]
                    if "Eu152" in path and self.p.resolve(path).is_file():
                        self.tka.set(path)
                        break
        self.target["values"] = targets
        det = detector_from_name(self.tka.get())
        guess = f"Dosimeter template · nrj_calib_{det}"
        if guess in targets:
            self.target.set(guess)
        elif targets and not self.target.get():
            self.target.set(targets[0])

    def prepare(self):
        return self.exists(self.tka.get(), "Spectrum")

    def command(self):
        return st.a1_energy(self.tka.get(), self.peak_x.get(), self.show.get())

    def on_result(self, res):
        cal = st.parse_energy_calibration(res.output)
        self.coeffs = cal.get("linear")
        if not self.coeffs:
            self.result.configure(text="No calibration found in the output (see the log).")
            self.write_btn.configure(state="disabled")
            return
        a, b = self.coeffs
        lines = [f"E[keV] = a·channel + b    a = {a:.10g}   b = {b:.10g}"]
        if "linear_sig" in cal:
            lines.append(f"                          σa = {cal['linear_sig'][0]:.3g}   σb = {cal['linear_sig'][1]:.3g}")
        if "quadratic" in cal:
            lines.append("quadratic fit (not written): a={:.4g} b={:.6g} c={:.4g}".format(*cal["quadratic"]))
        self.result.configure(text="\n".join(lines))
        self.write_btn.configure(state="normal")
        self.refresh()

    def write(self):
        if not self.coeffs or not self.target.get():
            return
        a, b = self.coeffs
        target = self.target.get()
        if target.startswith("Dosimeter template"):
            det = target.split("nrj_calib_")[1]
            sheet = TemplateSheet(self.p.template)
            sheet.set_energy_calibration(det, a, b)
        else:
            case = target.split("case ")[1]
            sheet = CalibSheet(self.p.calib)
            sheet.set_energy_calibration(case, a, b)
        sheet.save()
        self.app.log.append(f"# wrote a={a:.10g}, b={b:.10g} into {self.p.rel(sheet.path)} ({target})", "ok")
        self.app.calib_tab.reload_if_clean()
        self.app.refresh_pages()


class A2Windows(StepPage):
    step = "A2"
    description = ("Defines the peak and background integration windows of a material, using the energy calibration "
                   "of the chosen case. In the plot window, hold a key and click:  Z (or W) select the peak(s) · "
                   "A (or Q) two left background limits · E two right background limits · R reset · Enter validate "
                   "the peak. Closing the window writes 'spectrum_plot_out'; install it as the reference for "
                   "spectrum_counter11.py with the button below. Do this once per material.")

    def build_options(self, f):
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Case (calibration sheet)", width=26).pack(side="left")
        self.case = ttk.Combobox(row, width=30, state="readonly")
        self.case.pack(side="left")
        self.case.bind("<<ComboboxSelected>>", lambda _e: self.load_case())
        ttk.Button(row, text="Save case", command=self.save_case).pack(side="left", padx=4)
        ttk.Button(row, text="New case…", command=self.new_case).pack(side="left")
        self.form = KeyValueForm(f, hints={"labo_ref": "nndc or lnhb", "nrj_formula": "a*x+b (from A1)"})
        self.form.pack(fill="x", **PAD)
        self.show = self.bool_var(f, "Interactive: open the plot window to define the windows", True)

    def build_results(self, f):
        self.dest = ttk.Label(f, text="Not run yet.")
        self.dest.pack(anchor="w", **PAD)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        self.install_btn = ttk.Button(row, text="Install as reference windows", command=self.install, state="disabled")
        self.install_btn.pack(side="left")
        ttk.Button(row, text="Open spectrum_plot_out", command=lambda: open_path(self.p.ws / "spectrum_plot_out")).pack(side="left", padx=4)
        self.destination = None

    def refresh(self):
        if not self.p.calib:
            return
        cases = CalibSheet(self.p.calib).counting_cases()
        self.case["values"] = cases
        if self.case.get() not in cases and cases:
            self.case.set("Eu152_Fu" if "Eu152_Fu" in cases else cases[0])
        self.load_case()

    def load_case(self):
        if self.case.get():
            self.form.load(CalibSheet(self.p.calib).counting_case(self.case.get()))

    def save_case(self):
        sheet = CalibSheet(self.p.calib)
        sheet.set_counting_case(self.case.get(), self.form.values())
        sheet.save()
        self.app.calib_tab.reload_if_clean()
        self.app.log.append(f"# saved case {self.case.get()} in {self.p.rel(self.p.calib)}", "ok")

    def new_case(self):
        name = simpledialog.askstring("New case", "Name of the new measurement case\n(e.g. Co60_Fu):", parent=self)
        if not name:
            return
        sheet = CalibSheet(self.p.calib)
        try:
            sheet.add_counting_case(name.strip(), self.form.values())
        except (KeyError, ValueError) as exc:
            messagebox.showerror("New case", str(exc), parent=self)
            return
        sheet.save()
        self.app.calib_tab.reload_if_clean()
        self.refresh()
        self.case.set(name.strip())
        self.load_case()

    def prepare(self):
        if not self.case.get():
            messagebox.showerror("A2", "Choose a case.", parent=self)
            return False
        self.save_case()
        return self.exists(self.form.values().get("path_data", ""), "Spectrum")

    def command(self):
        return st.a2_windows(self.p.rel(self.p.calib), self.case.get(), self.show.get())

    def on_result(self, res):
        self.destination = st.parse_windows_destination(res.output)
        if self.destination and (self.p.ws / "spectrum_plot_out").is_file():
            self.dest.configure(text=f"Windows written to spectrum_plot_out.\nReference file: {self.destination}")
            self.install_btn.configure(state="normal")
        else:
            self.dest.configure(text="No spectrum_plot_out was written (see the log).")
            self.install_btn.configure(state="disabled")

    def install(self):
        if not self.destination:
            return
        src, dest = self.p.ws / "spectrum_plot_out", self.p.resolve(self.destination)
        msg = f"Move spectrum_plot_out to\n{self.destination}?"
        if dest.exists():
            msg += "\n\nThe current reference is kept as a .bak copy."
        if not messagebox.askyesno("Install windows", msg, parent=self):
            return
        if dest.exists():
            shutil.copyfile(dest, str(dest) + ".bak")
        shutil.move(str(src), str(dest))
        self.app.log.append(f"# installed {dest}", "ok")
        self.install_btn.configure(state="disabled")


class A3Count(StepPage):
    step = "A3"
    description = ("Counts the net peak areas of one spectrum, using the energy calibration (A1) and the integration "
                   "windows (A2). A dosimeter spectrum uses the dosimeter template (only the case name and spectrum "
                   "path change); a calibration source uses a case of the calibration sheet and also gives the "
                   "detector efficiency at each line (input of A5).")

    def build_options(self, f):
        self.mode = tk.StringVar(value="dosimeter")
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Radiobutton(row, text="Dosimeter spectrum", value="dosimeter", variable=self.mode, command=self._mode).pack(side="left")
        ttk.Radiobutton(row, text="Calibration source", value="source", variable=self.mode, command=self._mode).pack(side="left", padx=12)
        self.dosi_frame = ttk.Frame(f)
        self.spectrum = PathField(self.dosi_frame, "Spectrum (.TKA)", filetypes=SPECTRA, to_text=self.p_rel,
                                  initialdir=lambda: self.p.workspace, on_change=lambda _v: self._update_info())
        self.spectrum.pack(fill="x", **PAD)
        self.info = ttk.Label(self.dosi_frame, foreground="#555")
        self.info.pack(anchor="w", **PAD)
        self.free_gain = LabeledEntry(self.dosi_frame, "free_gain_keV (Li: 50)", "")
        self.free_gain.pack(anchor="w", **PAD)
        self.src_frame = ttk.Frame(f)
        r = ttk.Frame(self.src_frame)
        r.pack(fill="x", **PAD)
        ttk.Label(r, text="Case (calibration sheet)", width=26).pack(side="left")
        self.case = ttk.Combobox(r, width=30, state="readonly")
        self.case.pack(side="left")
        self.case.bind("<<ComboboxSelected>>", lambda _e: self._update_info())
        self.all_sources = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.src_frame, text="Run all sources: every measurement case of the calibration sheet, "
                                             "one after the other (cases whose spectrum is missing are skipped)",
                        variable=self.all_sources, command=self._update_info).pack(anchor="w", **PAD)
        self.src_info = ttk.Label(self.src_frame, foreground="#555")
        self.src_info.pack(anchor="w", **PAD)
        self.common = ttk.Frame(f)
        self.common.pack(fill="x")
        self.plot = self.bool_var(self.common, "Save the fit figure (plot)")
        self.show = self.bool_var(self.common, "Show the fit window (interactive)")
        self.dtc = self.bool_var(self.common, "Dead-time correction (dead_time_corr)", True)
        self.bkg = self.bool_var(self.common, "Subtract the background spectrum (bkg_sub)")
        self.seed = LabeledEntry(self.common, "Random seed (empty: random)", "")
        self.seed.pack(anchor="w", **PAD)
        self._mode()

    def _mode(self):
        self.dosi_frame.pack_forget()
        self.src_frame.pack_forget()
        (self.dosi_frame if self.mode.get() == "dosimeter" else self.src_frame).pack(fill="x", before=self.common)
        self._update_info()

    def build_results(self, f):
        self.table = TableEditor(f, height=8, editable=False)
        self.table.pack(fill="both", expand=True, **PAD)
        self.out = ttk.Label(f, text="")
        self.out.pack(anchor="w", **PAD)
        ttk.Button(f, text="Show figure", command=lambda: show_image(self, self.p.ws / "spectrum_count_out" / (self.case_name() + ".png"))).pack(anchor="w", **PAD)

    def case_name(self) -> str:
        if self.mode.get() == "dosimeter":
            return Path(self.spectrum.get()).stem
        return self.case.get()

    def _update_info(self):
        if self.mode.get() == "dosimeter":
            det = detector_from_name(self.spectrum.get())
            self.info.configure(text=f"case: {self.case_name() or '-'}    detector: {det or '-'}    "
                                     f"template: {self.p.rel(self.p.template) or '(choose it in the Project tab)'}")
            if det == "Li" and not self.free_gain.get():
                self.free_gain.set("50")
        elif self.p.calib and self.all_sources.get():
            self.case.configure(state="disabled")
            cal = CalibSheet(self.p.calib)
            ready = [c for c in cal.counting_cases() if self._spectrum_found(cal, c)]
            self.src_info.configure(text=f"{len(ready)} of {len(cal.counting_cases())} case(s) have their spectrum: "
                                         + (", ".join(ready) or "none")
                                         + "\nEdit the cases in the Calibration sheet tab.")
        elif self.p.calib and self.case.get():
            self.case.configure(state="readonly")
            cal = CalibSheet(self.p.calib)
            data = cal.counting_case(self.case.get())["path_data"]
            src = CalibSheet.source_name(data)
            self.src_info.configure(text=f"spectrum: {data}\n" + (
                f"certified source {src}: efficiencies are written to spectrum_count_out/{self.case.get()}"
                if src in cal.sources() else f"'{src}' is not a certified source (Calibration sheet · Sources): counts only"))

    def _spectrum_found(self, cal: CalibSheet, case: str) -> bool:
        data = cal.counting_case(case)["path_data"].strip()
        return bool(data) and self.p.resolve(data).is_file()

    def _common_options(self) -> dict:
        return dict(plot=self.plot.get() or self.show.get(), interactive=self.show.get(),
                    dead_time_corr=self.dtc.get(), bkg_sub=self.bkg.get(), seed=seed_value(self.seed))

    def run(self, on_done=None) -> None:
        if self.mode.get() == "source" and self.all_sources.get():
            self.run_all_sources(on_done)
        else:
            super().run(on_done)

    def run_all_sources(self, on_done=None) -> None:
        """Count every measurement case of the calibration sheet, one after the other."""
        if not (self.app.check_ready() and self.app.calib_tab.maybe_save() and self.app.sim_tab.maybe_save()):
            return
        if not self.p.calib:
            messagebox.showerror("A3", "Choose the calibration sheet in the Project tab.", parent=self)
            return
        (self.p.ws / "spectrum_count_out").mkdir(exist_ok=True)
        cal = CalibSheet(self.p.calib)
        cases = cal.counting_cases()
        results = {}
        for c in cases:
            if not self._spectrum_found(cal, c):
                results[c] = ("skipped: no spectrum", "", "")
        todo = [c for c in cases if c not in results]
        header = ["case", "source", "result", "peaks", "efficiencies"]

        def show():
            rows, tags = [], []
            for c in cases:
                status, peaks, eff = results.get(c, ("waiting", "", ""))
                rows.append([c, CalibSheet.source_name(cal.counting_case(c)["path_data"]), status, peaks, eff])
                tags.append("good" if status == "done" else "bad" if status.startswith(("failed", "error"))
                            else "warn" if status.startswith("skipped") else "")
            self.table.load(Table(header, rows), tags)

        show()
        if not todo:
            messagebox.showerror("A3", "No measurement case has its spectrum: fix path_data in the Calibration sheet tab.",
                                 parent=self)
            return
        opts = self._common_options()
        self.app.log.append(f"# A3: counting {len(todo)} source(s): {', '.join(todo)}", "ok")

        def handler(case):
            def on_result(res):
                out = self.p.ws / "spectrum_count_out" / case
                status = ("stopped" if res.stopped else f"failed (exit code {res.returncode})" if res.returncode
                          else "error in the output" if res.errors else "done")
                results[case] = (status, str(sum(1 for c in st.parse_counts(res.output) if c.first)),
                                 "written" if out.is_file() else "no (not certified)")
                show()
            return on_result

        def run_from(i, last=None):
            if i >= len(todo) or (last is not None and last.stopped):
                done = sum(1 for s, _, _ in results.values() if s == "done")
                self.out.configure(text=f"{done} source(s) counted, {len(cases) - len(todo)} skipped, "
                                        f"{len(todo) - done} with problems. Next: A4, then A5.")
                self.set_status(f"{done}/{len(todo)} done")
                self.app.log.append(f"# A3: all sources: {done}/{len(todo)} counted", "ok" if done == len(todo) else "err")
                self.app.refresh_pages(only=("A5",))
                if on_done and last is not None:
                    on_done(last)
                return
            case = todo[i]
            self.case.set(case)
            results[case] = ("running…", "", "")
            show()
            self.app.run_command(self, st.a3_count(self.p.rel(self.p.calib), case, **opts),
                                 on_done=lambda res: run_from(i + 1, res), handler=handler(case))

        run_from(0)

    def refresh(self):
        if self.p.template and not self.spectrum.get():
            self.spectrum.set(TemplateSheet(self.p.template).measurement()[1])
        if self.p.calib:
            cases = CalibSheet(self.p.calib).counting_cases()
            self.case["values"] = cases
            if self.case.get() not in cases and cases:
                self.case.set("Eu152_Fu" if "Eu152_Fu" in cases else cases[0])
        self._update_info()

    def prepare(self):
        (self.p.ws / "spectrum_count_out").mkdir(exist_ok=True)
        if self.mode.get() == "dosimeter":
            if not self.p.template:
                messagebox.showerror("A3", "Choose the dosimeter template in the Project tab.", parent=self)
                return False
            if not self.exists(self.spectrum.get(), "Spectrum"):
                return False
            sheet = TemplateSheet(self.p.template)
            sheet.set_measurement(self.case_name(), self.spectrum.get())
            sheet.save()
            return True
        if not self.case.get():
            messagebox.showerror("A3", "Choose a case.", parent=self)
            return False
        return True

    def command(self):
        fg = self.free_gain.get()
        common = self._common_options()
        if self.mode.get() == "dosimeter":
            return st.a3_count(self.p.rel(self.p.template), self.case_name(),
                               free_gain_keV=float(fg) if fg else None, **common)
        return st.a3_count(self.p.rel(self.p.calib), self.case.get(), **common)

    def on_result(self, res):
        peaks = st.parse_counts(res.output)
        rows = [[f"{c.energy:.2f}", f"{c.counts:.6g}", f"{c.sigma:.4g}", f"{c.rel_percent:.3f}",
                 "yes" if c.first else ""] for c in peaks]
        self.table.load(Table(["energy [keV]", "counts", "± counts", "rel. unc. [%]", "used by check10"], rows))
        out = self.p.ws / "spectrum_count_out" / self.case_name()
        self.out.configure(text=f"Efficiencies written to {self.p.rel(out)}" if (self.mode.get() == "source" and out.is_file())
                           else f"{len(peaks)} peak(s) counted.")
        self.app.refresh_pages(only=("A5",))


class A4Cascade(StepPage):
    step = "A4"
    description = ("Lists the calibration lines (Eu-152, Cs-134) that may be distorted by true-coincidence summing. "
                   "spectrum_calib2.py (A5) drops the lines whose estimate exceeds 0.4 %. The estimate uses the "
                   "detector efficiency: run it first without a calibration (flat 0.2 %), fit the curve (A5), then "
                   "run it again with that curve as calib_out.")

    def build_options(self, f):
        self.data = self.path_field(f, "data_spectrometry folder", kind="dir")
        self.calib_mode = tk.StringVar(value="none")
        ttk.Radiobutton(f, text="No calibration (flat 0.2 % efficiency)", value="none", variable=self.calib_mode).pack(anchor="w", **PAD)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Radiobutton(row, text="Efficiency curve:", value="file", variable=self.calib_mode).pack(side="left")
        self.calib_file = PathField(row, "", to_text=self.p_rel, initialdir=lambda: self.p.workspace)
        self.calib_file.pack(side="left", fill="x", expand=True)
        ttk.Button(f, text="Use the last fit (A5: spectrum_calib_out/calib.txt)", command=self.use_last_fit).pack(anchor="w", **PAD)

    def use_last_fit(self):
        self.calib_mode.set("file")
        self.calib_file.set("spectrum_calib_out/calib.txt")

    def build_results(self, f):
        self.only = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="Only lines with a coincidence estimate", variable=self.only, command=self.show_table).pack(anchor="w", **PAD)
        self.table = TableEditor(f, height=10, editable=False, col_width=90)
        self.table.pack(fill="both", expand=True, **PAD)
        self.summary = ttk.Label(f, text="")
        self.summary.pack(anchor="w", **PAD)
        self.lines = []

    def refresh(self):
        if self.p.calib and not self.data.get():
            self.data.set(CalibSheet(self.p.calib).data_folder())

    def prepare(self):
        if not self.exists(self.data.get(), "Isotope data folder"):
            return False
        self.app.log.append("# " + ensure_data_spectrometry(self.p.ws, self.p.resolve(self.data.get())))
        target = self.p.ws / "calib_out"
        if self.calib_mode.get() == "file":
            if not self.exists(self.calib_file.get(), "Efficiency curve"):
                return False
            src = self.p.resolve(self.calib_file.get())
            if src.resolve() != target.resolve():
                shutil.copyfile(src, target)
            self.app.log.append(f"# calib_out = {self.calib_file.get()}")
        elif target.exists():
            shutil.move(str(target), str(target) + ".bak")
            self.app.log.append("# moved the existing calib_out to calib_out.bak (flat efficiency requested)")
        return True

    def command(self):
        return st.a4_cascade()

    def on_result(self, res):
        f = self.p.ws / "check_cascade.txt"
        self.lines = st.parse_cascade(f.read_text()) if f.is_file() else []
        self.show_table()

    def show_table(self):
        lines = [x for x in self.lines if x.coinc_percent is not None or not self.only.get()]
        rows = [[x.isotope, f"{x.energy:g}", f"{x.e1:g} + {x.e2:g}", f"{x.intensity:g}",
                 f"{x.intensity1:g} + {x.intensity2:g}", "" if x.coinc_percent is None else f"{x.coinc_percent:.2f}",
                 "dropped" if x.excluded else ""] for x in lines]
        self.table.load(Table(["isotope", "line [keV]", "= sum of [keV]", "intensity [%]", "intensities [%]",
                               "coinc. max [%]", "in A5"], rows), tags=["bad" if x.excluded else "" for x in lines])
        n = sum(x.excluded for x in self.lines)
        self.summary.configure(text=f"{n} line(s) above 0.4 % will be dropped by A5 (check_cascade.txt).")


class A5Efficiency(StepPage):
    step = "A5"
    description = ("Fits the detector efficiency curve (polynomial in log E) on the efficiency points of the "
                   "calibration sources counted in A3, leaving out uncertain points and the lines flagged in A4. "
                   "The curve (calib.txt) is then used for the experiment: set it as the HPGe calibration of the "
                   "experiment sheet with the button below.")

    def build_options(self, f):
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Start from sheet case", width=26).pack(side="left")
        self.sheet_case = ttk.Combobox(row, width=30, state="readonly")
        self.sheet_case.pack(side="left")
        ttk.Button(row, text="Load", command=self.load_sheet_case).pack(side="left", padx=4)
        self.name = LabeledEntry(f, "Case name", "GUI_efficiency", width=30)
        self.name.pack(anchor="w", **PAD)
        self.order = LabeledEntry(f, "Fit order (coefficients)", "7")
        self.order.pack(anchor="w", **PAD)
        self.cut = LabeledEntry(f, "sigma_cut [%]", "1")
        self.cut.pack(anchor="w", **PAD)
        self.n_sample = LabeledEntry(f, "n_sample", "2048")
        self.n_sample.pack(anchor="w", **PAD)
        self.seed = LabeledEntry(f, "Random seed (empty: random)", "")
        self.seed.pack(anchor="w", **PAD)
        self.cascade = self.bool_var(f, "Drop the lines flagged by A4 (check_cascade)", True)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        left = ttk.Frame(row, width=200)
        left.pack(side="left", anchor="n")
        ttk.Label(left, text="Sources fitted together", width=26).pack(anchor="w")
        bar = ttk.Frame(left)
        bar.pack(anchor="w", pady=4)
        ttk.Button(bar, text="All", width=5, command=lambda: self.sources.check_all(True)).pack(side="left")
        ttk.Button(bar, text="None", width=5, command=lambda: self.sources.check_all(False)).pack(side="left", padx=2)
        ttk.Button(bar, text="Refresh", width=8, command=self.refresh).pack(side="left")
        self.sources = CheckList(row)
        self.sources.pack(side="left", anchor="n")
        self._known_sources: set[str] = set()

    def build_results(self, f):
        self.summary = ttk.Label(f, text="Not run yet.")
        self.summary.pack(anchor="w", **PAD)
        self.table = TableEditor(f, height=7, editable=False)
        self.table.pack(fill="both", expand=True, **PAD)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Button(row, text="Show figure", command=lambda: show_image(self, self.p.ws / "spectrum_calib_out" / "calib.png")).pack(side="left")
        ttk.Button(row, text="Use as calib_out and go to A4", command=self.to_a4).pack(side="left", padx=4)
        ttk.Button(row, text="Save calibration as…", command=self.save_as).pack(side="left")
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Use for HPGe:").pack(side="left")
        self.hpge = ttk.Combobox(row, width=20, state="readonly")
        self.hpge.pack(side="left", padx=4)
        ttk.Button(row, text="Set as calibration in the experiment sheet", command=self.set_in_experiment).pack(side="left")

    def refresh(self):
        # every measurement case of the calibration sheet; those counted by A3 can be fitted together.
        # A newly counted source is ticked; a source the user unticked stays unticked.
        counted = list_count_outputs(self.p.ws) if self.p.workspace else []
        cases = CalibSheet(self.p.calib).counting_cases() if self.p.calib else []
        names = cases + [c for c in counted if c not in cases]
        checked = set(self.sources.checked()) | (set(counted) - self._known_sources)
        self._known_sources |= set(counted)
        self.sources.set_items([(n, n in counted, "" if n in counted else "not counted yet: run A3")
                                for n in names], checked)
        if self.p.calib:
            self.sheet_case["values"] = CalibSheet(self.p.calib).efficiency_cases()
        if self.p.experiment:
            t = ExperimentSheet(self.p.experiment).global_table("hpge")
            self.hpge["values"] = [f"{r[0]} {r[1]}" for r in t.rows] if t else []
            if self.hpge["values"] and not self.hpge.get():
                self.hpge.set(self.hpge["values"][0])

    def load_sheet_case(self):
        case = self.sheet_case.get()
        if not case:
            return
        d = CalibSheet(self.p.calib).efficiency_case(case)
        self.name.set(case)
        self.order.set(d["fit_order"])
        self.cut.set(d["sigma_cut"])
        self.cascade.set(d["check_cascade"])
        self.refresh()
        avail = set(list_count_outputs(self.p.ws))
        self.sources.set_checked(d["sources"])
        missing = sorted(set(d["sources"]) - avail)
        if missing:
            messagebox.showwarning("Missing sources", "Not counted yet (run A3 on them, or leave them out):\n"
                                   + ", ".join(missing), parent=self)

    def csv_path(self) -> Path:
        return self.p.ws / "sheets" / f"efficiency_{self.name.get()}.csv"

    def prepare(self):
        sources = self.sources.checked()
        if not sources:
            messagebox.showerror("A5", "Select at least one counted source (run A3 on a calibration source first).", parent=self)
            return False
        if self.cascade.get() and not (self.p.ws / "check_cascade.txt").is_file():
            messagebox.showerror("A5", "check_cascade.txt is missing: run A4 first, or untick the check_cascade option.", parent=self)
            return False
        try:
            write_efficiency_case_csv(self.csv_path(), self.name.get(), sources, int(self.order.get()),
                                      float(self.cut.get()), self.cascade.get())
        except ValueError as exc:
            messagebox.showerror("A5", f"Invalid number: {exc}", parent=self)
            return False
        return True

    def command(self):
        return st.a5_efficiency(self.p.rel(self.csv_path()), self.name.get(), int(self.n_sample.get() or 2048),
                                seed=seed_value(self.seed))

    def on_result(self, res):
        fit = st.parse_efficiency_fit(res.output)
        txt = "No fit result (see the log)."
        if "chi2" in fit:
            txt = (f"χ² = {fit['chi2']:.3g}    ({fit.get('chi2_fraction_percent', float('nan')):.0f} % of the χ² values "
                   f"expected from the uncertainties are lower)    {len(fit['dropped'])} point(s) dropped:")
        self.summary.configure(text=txt)
        rows = [[f"{e:g}", f"{eff:.4g}", f"{100 * s:.2f}", reason] for e, eff, s, reason in fit["dropped"]]
        self.table.load(Table(["energy [keV]", "efficiency", "stat. unc. [%]", "reason"], rows))

    def to_a4(self):
        page = self.app.pages["A4"]
        page.use_last_fit()
        self.app.show_page("A4")

    def save_as(self):
        src = self.p.ws / "spectrum_calib_out" / "calib.txt"
        if not src.is_file():
            messagebox.showinfo("A5", "Run the fit first.", parent=self)
            return
        dest = filedialog.asksaveasfilename(initialdir=self.p.workspace, initialfile=f"calib_{self.name.get()}.txt", parent=self)
        if dest:
            shutil.copyfile(src, dest)
            self.app.log.append(f"# saved the efficiency curve to {dest}", "ok")

    def set_in_experiment(self):
        if not (self.p.experiment and self.hpge.get()):
            return
        src = self.p.ws / "spectrum_calib_out" / "calib.txt"
        if not src.is_file():
            messagebox.showinfo("A5", "Run the fit first.", parent=self)
            return
        name, pos = self.hpge.get().split()[:2]
        dest = self.p.ws / f"calib_{name}_{pos}_{self.name.get()}"
        shutil.copyfile(src, dest)
        sheet = ExperimentSheet(self.p.experiment)
        t = sheet.global_table("hpge")
        for r in t.rows:
            if r[0] == name and r[1] == pos:
                r[t.header.index("path")] = self.p.rel(dest)
        sheet.set_global_table("hpge", t)
        sheet.save()
        self.app.log.append(f"# experiment sheet: HPGe {name} {pos} now uses {self.p.rel(dest)}", "ok")
        self.app.experiment_tab.load()


class A6Check(StepPage):
    step = "A6"
    description = ("Counts every dosimeter spectrum of the selected experiment(s) by calling spectrum_counter11.py, "
                   "and compares the result with the counts, times and dead times of the experiment sheet. Rows "
                   "differing by more than 0.5 % are highlighted. You can copy the recounted values into the "
                   "experiment sheet, or re-analyse one spectrum with its fit window.")

    def build_options(self, f):
        self.header = ttk.Label(f, foreground="#555")
        self.header.pack(anchor="w", **PAD)
        self.print_all = self.bool_var(f, "Write a counter input for every spectrum (check_out/, print=True)", True)
        self.plot = self.bool_var(f, "Save the fit figures (plot)")
        self.dtc = self.bool_var(f, "Dead-time correction (dead_time_corr)", True)
        self.bkg = self.bool_var(f, "Subtract the background spectrum (bkg_sub)")

    def build_results(self, f):
        self.table = TableEditor(f, height=12, editable=False, col_width=95)
        self.table.pack(fill="both", expand=True, **PAD)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Button(row, text="Copy recounts to the experiment sheet", command=self.copy_counts).pack(side="left")
        ttk.Button(row, text="Re-analyse the selected spectrum (fit window)", command=self.reanalyse).pack(side="left", padx=4)
        self.rows = []

    def refresh(self):
        self.header.configure(text=self.app.experiment_summary())

    def prepare(self):
        return self.app.experiment_ready()

    def command(self):
        return st.a6_check(self.p.rel(self.p.experiment), self.p.rel(self.p.dosi), self.p.cases,
                           self.print_all.get(), self.plot.get(), self.dtc.get(), self.bkg.get())

    COLS = ["name", "time_g2k", "count_tka", "sig_tka", "count_file", "sig_file", "count_diff_[%]",
            "sig_diff_[%]", "deadtime_diff_[pt]", "delta_time", "pos_calc_vs_reel_[cm]"]

    def on_result(self, res):
        _, self.rows = st.parse_check10_table(res.output)
        tags = []
        for r in self.rows:
            d = r.get("count_diff_[%]", "")
            try:
                tags.append("warn" if abs(float(d)) > 0.5 else "")
            except ValueError:
                tags.append("bad")
        self.table.load(Table(self.COLS, [[r.get(c, "") for c in self.COLS] for r in self.rows]), tags=tags)

    def _dosimeter_rows(self):
        sheet = ExperimentSheet(self.p.experiment)
        out = []
        for case in self.p.cases:
            t = sheet.case_table(case, "dosimeters")
            out += [(case, i, t) for i in range(len(t.rows))]
        return sheet, out

    def copy_counts(self):
        if not self.rows:
            return
        idx = self.table.selected_indices() or list(range(len(self.rows)))
        sheet, drows = self._dosimeter_rows()
        if len(drows) != len(self.rows):
            messagebox.showerror("Copy", "The experiment sheet changed since the check: run A6 again.", parent=self)
            return
        if not messagebox.askyesno("Copy recounts", f"Write count_tka / sig_tka into counts / counts_sig for {len(idx)} "
                                   f"dosimeter row(s) of {self.p.rel(self.p.experiment)}?", parent=self):
            return
        tables = {}
        n = 0
        for i in idx:
            case, k, t = drows[i]
            r = self.rows[i]
            if t.rows[k][t.header.index("name")].strip() != r["name"].strip() or not r.get("count_tka"):
                continue
            t.rows[k][t.header.index("counts")] = r["count_tka"]
            t.rows[k][t.header.index("counts_sig")] = r["sig_tka"]
            tables[case] = t
            n += 1
        for case, t in tables.items():
            sheet.set_case_table(case, "dosimeters", t)
        sheet.save()
        self.app.log.append(f"# copied {n} recount(s) into {self.p.rel(self.p.experiment)}", "ok")
        self.app.experiment_tab.load()

    def reanalyse(self):
        idx = self.table.selected_indices()
        if not idx:
            messagebox.showinfo("Re-analyse", "Select one row first.", parent=self)
            return
        _, drows = self._dosimeter_rows()
        case, k, t = drows[idx[0]]
        row = dict(zip(t.header, t.rows[k]))
        stem = "_".join(row[c].strip() for c in ("y_m_d", "h_m_s", "hpge_id", "hpge_pos", "name"))
        csv = Path("check_out") / f"input_exemple_{stem}.xlsx"
        if not (self.p.ws / csv).is_file():
            messagebox.showinfo("Re-analyse", f"{csv} not found: run A6 with 'Write a counter input for every spectrum'.", parent=self)
            return
        fg = 50 if row["hpge_id"].strip() == "Li" else None
        cmd = st.a3_count(str(csv).replace("\\", "/"), stem, plot=True, interactive=True, free_gain_keV=fg)
        if self.app.check_ready():
            self.app.run_command(self, cmd, handler=lambda res: None)


# ============================================================ walkthrough B
class ExperimentStep(StepPage):
    def build_options(self, f):
        self.header = ttk.Label(f, foreground="#555")
        self.header.pack(anchor="w", **PAD)
        self.build_step_options(f)

    def build_step_options(self, f) -> None: ...

    def refresh(self):
        self.header.configure(text=self.app.experiment_summary())

    def prepare(self):
        return self.app.experiment_ready()

    def args(self):
        return self.p.rel(self.p.experiment), self.p.rel(self.p.dosi), self.p.cases


class B1Ratio(ExperimentStep):
    step = "B1"
    description = ("Transfers the efficiency calibration of the reference HPGe position to the other detectors: a "
                   "dosimeter counted on both (the '…-10-…' one) gives, after decay correction, the ratio of the two "
                   "efficiencies. Writes Ratio/<hash>, read by B4.")

    def build_step_options(self, f):
        self.plot = self.bool_var(f, "Save the figure ratioeff_all.png (plot)", True)

    def build_results(self, f):
        self.table = TableEditor(f, height=6, editable=False)
        self.table.pack(fill="both", expand=True, **PAD)
        ttk.Button(f, text="Show figure", command=lambda: show_image(self, self.p.ws / "ratioeff_all.png")).pack(anchor="w", **PAD)

    def command(self):
        return st.b1_ratio(*self.args(), plot=self.plot.get())

    def on_result(self, res):
        rows = [[k, f"{v:.6g}", f"{s:.3g}", f"{100 * s / v:.3f}" if v else ""] for k, v, s in st.parse_ratios(res.output)]
        self.table.load(Table(["iso_mt_detector", "efficiency ratio", "σ", "σ [%]"], rows))


class B2Dosimetry(ExperimentStep):
    step = "B2"
    description = ("Propagates the IRDFF dosimetry cross-section covariances through the simulated neutron spectra "
                   "at each dosimeter: uncertainty and correlation of the calculated reaction rates. Writes "
                   "nducup_out/out_<hash>, read by B4.")

    def build_step_options(self, f):
        self.gr = LabeledEntry(f, "gr_order (group 2^n bins, saves RAM)", "0")
        self.gr.pack(anchor="w", **PAD)
        self.rm = self.bool_var(f, "Drop the dosimeters marked 'x' in the order column (do_rm)")
        self.save = LabeledEntry(f, "save (figure name suffix)", "", width=20)
        self.save.pack(anchor="w", **PAD)

    def build_results(self, f):
        self.out = ttk.Label(f, text="Not run yet.")
        self.out.pack(anchor="w", **PAD)
        ttk.Button(f, text="Show figure", command=lambda: show_image(self, self.p.ws / "nducup_out" / "img.png")).pack(anchor="w", **PAD)

    def command(self):
        return st.b2_nducup(*self.args(), gr_order=int(self.gr.get() or 0), do_rm=self.rm.get(), save=self.save.get())

    def on_result(self, res):
        line = next((x for x in res.output.splitlines() if x.startswith("write res in")), "")
        self.out.configure(text=line.replace("write res in", "Written:") or "No output file reported (see the log).")


class B3Core(ExperimentStep):
    step = "B3"
    description = ("Estimates the uncertainty due to the core nuclear data from the simulations with randomly "
                   "sampled data (sss_path_nduc: Serpent runs num1, num2, … read until one is missing, or the "
                   "samples_ worksheets of a simulation sheet). With a simulation sheet whose groups are already "
                   "merged, use gr_order=0. Writes "
                   "ndupnuis_out/out_<hash>, read by B4. An existing result is reused unless 'redo' is ticked.")

    def build_step_options(self, f):
        self.gr = LabeledEntry(f, "gr_order (group 2^n bins, saves RAM)", "4")
        self.gr.pack(anchor="w", **PAD)
        self.gr_note = ttk.Label(f, text="", foreground="#9a6700")
        self.gr_note.pack(anchor="w", **PAD)
        self._uses_sheet = None
        self.redo = self.bool_var(f, "Recompute even if the result exists (redo)")
        self.rm = self.bool_var(f, "Drop the dosimeters marked 'x' in the order column (do_rm)")
        self.big = self.bool_var(f, "Big_dosi (positions P*_3 / P*_5 share the tally of P*_1)", True)

    def build_results(self, f):
        self.out = ttk.Label(f, text="Not run yet.")
        self.out.pack(anchor="w", **PAD)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Button(row, text="Show figure", command=lambda: show_image(self, self.p.ws / "ndupnuis_out" / "img.png")).pack(side="left")
        ttk.Button(row, text="Show correlation zoom", command=lambda: show_image(self, self.p.ws / "ndupnuis_out" / "corr_zoom.png")).pack(side="left", padx=4)

    def refresh(self):
        super().refresh()
        exp = self.app.experiment_tab.exp
        uses = False
        if exp:
            cases = set(exp.cases())
            uses = any(is_sim_sheet((exp.case_values(c).get("sss_path_nduc", "").split() or [""])[0])
                       for c in self.p.cases if c in cases)
        if uses != self._uses_sheet:     # only when it changes, to keep the user's own choice
            self.gr.set("0" if uses else "4")
            self._uses_sheet = uses
        self.gr_note.configure(text="The case uses a simulation sheet: its energy groups are used as they are "
                                    "(gr_order=0) unless you merge them further." if uses else "")

    def command(self):
        return st.b3_nuis(*self.args(), gr_order=int(self.gr.get() or 0), redo=self.redo.get(),
                          do_rm=self.rm.get(), big_dosi=self.big.get())

    def on_result(self, res):
        if "already exist" in res.output:
            self.out.configure(text="The result already existed and was reused (tick 'redo' to recompute).")
        else:
            self.out.configure(text="Computed and saved in ndupnuis_out/.")


class B4CE(ExperimentStep):
    step = "B4"
    description = ("Computes the measured reaction rates (counts → activity with dead time, decay, efficiency × "
                   "ratio (B1), self-absorption, power history), compares them with the simulation (Serpent outputs or simulation sheet: C/E) and "
                   "propagates all uncertainties and correlations (B2, B3). Results in irra2hpge_out/.")

    def build_step_options(self, f):
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Normalisation (which_norm)", width=26).pack(side="left")
        self.norm = ttk.Combobox(row, values=st.NORMALISATIONS, width=12, state="readonly")
        self.norm.set("Custom")
        self.norm.pack(side="left")
        ttk.Label(row, text="Custom: each dosimeter is divided by the one named in its 'order' column",
                  foreground="#666").pack(side="left", padx=6)
        self.dt = self.bool_var(f, "Dead-time correction (dt_corr)", True)
        self.nuis = self.bool_var(f, "Include the core nuclear-data uncertainty, B3 (load_nuis)", True)
        self.pos = self.bool_var(f, "Include the position uncertainty, needs up_pos_out/ (load_pos)", False)
        self.exp_only = self.bool_var(f, "Plot the experimental values only (Exp_only)")
        self.coc = self.bool_var(f, "Calculation-to-calculation comparison (CoC_mode)")
        self.no_cov = self.bool_var(f, "Hide the correlation matrix (No_cov)")
        self.save = LabeledEntry(f, "save (output name suffix)", "", width=20)
        self.save.pack(anchor="w", **PAD)

    def build_results(self, f):
        self.chi = ttk.Label(f, text="Not run yet.", font=("TkFixedFont", 9))
        self.chi.pack(anchor="w", **PAD)
        self.table = TableEditor(f, height=10, editable=False)
        self.table.pack(fill="both", expand=True, **PAD)
        row = ttk.Frame(f)
        row.pack(fill="x", **PAD)
        for text, name in (("C/E and correlations", "_zoom"), ("Full figure", ""), ("Paper figure", "_paper_zoom")):
            ttk.Button(row, text=text, command=lambda n=name: show_image(
                self, self.p.ws / "irra2hpge_out" / f"irrad2hpge{self.suffix()}{n}.png")).pack(side="left", padx=(0, 4))
        ttk.Button(row, text="Open the csv", command=lambda: open_path(self.p.ws / "irra2hpge_out" / f"irrad2hpge{self.suffix()}.csv")).pack(side="left")

    def suffix(self) -> str:
        return self.save.get().replace("/", "_")

    def command(self):
        return st.b4_ce(*self.args(), dt_corr=self.dt.get(), load_nuis=self.nuis.get(), load_pos=self.pos.get(),
                        which_norm=self.norm.get(), exp_only=self.exp_only.get(), coc_mode=self.coc.get(),
                        no_cov=self.no_cov.get(), save=self.save.get())

    def prepare(self):
        if not super().prepare():
            return False
        missing = [n for n, ok in (("B1 (Ratio/)", (self.p.ws / "Ratio").is_dir()),
                                   ("B2 (nducup_out/)", (self.p.ws / "nducup_out").is_dir()),
                                   ("B3 (ndupnuis_out/)", (self.p.ws / "ndupnuis_out").is_dir() or not self.nuis.get()))
                   if not ok]
        if missing:
            return messagebox.askyesno("B4", "Results of " + ", ".join(missing) + " are missing in the workspace. "
                                       "B4 will probably fail. Run it anyway?", parent=self)
        return True

    def on_result(self, res):
        self.chi.configure(text="\n".join(st.parse_chi2_summary(res.output)) or "No χ² found (see the log).")
        csv = self.p.ws / "irra2hpge_out" / f"irrad2hpge{self.suffix()}.csv"
        if not csv.is_file():
            csv = self.p.ws / "irra2hpge_out" / "irrad2hpge.csv"
        ce = st.read_ce_csv(csv) if csv.is_file() else {}
        if not ce:
            self.table.load(Table([], []))
            return
        rows, tags = [], []
        for n, v, s in zip(ce["names"], ce["ce_minus_1_percent"], ce["sigma_percent"]):
            rows.append([n, f"{v:+.2f}", f"{s:.2f}", f"{v / s:+.1f}" if s else ""])
            tags.append("warn" if s and abs(v / s) > 2 else "")
        self.table.load(Table(["dosimeter", f"{ce['title']} [%]", "σ [%]", "(C/E-1)/σ"], rows), tags=tags)


PAGES_A = [A1Energy, A2Windows, A3Count, A4Cascade, A5Efficiency, A6Check]
PAGES_B = [B1Ratio, B2Dosimetry, B3Core, B4CE]
