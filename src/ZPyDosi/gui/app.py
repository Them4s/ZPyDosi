"""
ZPyDosi graphical interface: run walkthrough A (spectrometry) and walkthrough B
(counts to C/E) of TUTORIAL.md without the terminal.

Start it with ``zpydosi-gui`` (after ``pip install -e .``) or ``python -m ZPyDosi.gui``.
"""
from __future__ import annotations

import queue
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import steps as st
from .calib_tab import CalibTab
from .experiment_tab import ExperimentTab
from .pages import PAGES_A, PAGES_B
from .runner import ScriptRunner
from .sim_tab import SimTab
from .sheets import ExperimentSheet
from .widgets import PAD, LogView, PathField, ScrollFrame, wrap_label
from .workspace import Project, demo_dir, load_demo, open_path, repo_root, src_dir_for
from .writeback import copy_back, pending_edits

STATUS_ICON = {"running": "⏳", "ok": "✔", "warning": "⚠", "failed": "✘", "": ""}


# ================================================================ project tab
class ProjectTab(ScrollFrame):
    SHEETS = (
        ("experiment", "Experiment sheet (csv_data)", "e.g. test_case.xlsx: irradiation, simulations, HPGe counts"),
        ("dosi", "Dosimeter sheet (csv_dosi)", "e.g. dosi.xlsx: masses, diameters, self-absorption"),
        ("template", "Dosimeter template", "e.g. input_exemple.xlsx: backgrounds and energy calibrations per HPGe"),
        ("calib", "Calibration sheet", "e.g. meas_hpge_calib.xlsx: sources and calibration measurements"),
    )

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        f = self.inner
        box = ttk.LabelFrame(f, text="Folders")
        box.pack(fill="x", **PAD)
        wrap_label(box, "The workspace is the folder the scripts run in: their outputs are written there, and the "
                        "relative paths written in the sheets start from there. Its sheets/ sub-folder holds the "
                        "working copies the GUI edits.", foreground="#555").pack(anchor="w", **PAD)
        self.workspace = PathField(box, "Workspace", kind="dir", on_change=self.set_workspace)
        self.workspace.pack(fill="x", **PAD)
        self.scripts = PathField(box, "ZPyDosi Scripts folder", kind="dir", on_change=self.set_scripts)
        self.scripts.pack(fill="x", **PAD)
        row = ttk.Frame(box)
        row.pack(fill="x", **PAD)
        ttk.Label(row, text="Python", width=26).pack(side="left")
        self.python = tk.StringVar()
        e = ttk.Entry(row, textvariable=self.python, width=60)
        e.pack(side="left", fill="x", expand=True)
        e.bind("<FocusOut>", lambda _e: self.set_python())
        ttk.Button(box, text="Open workspace folder", command=lambda: open_path(self.app.project.ws)).pack(anchor="w", **PAD)

        box = ttk.LabelFrame(f, text="Demo")
        box.pack(fill="x", **PAD)
        wrap_label(box, "Copies the repository test data (tests/test_data) into the workspace and uses the four "
                        "test sheets, with the experiment expNi_in2. Every step of walkthroughs A and B then runs "
                        "as in TUTORIAL.md.", foreground="#555").pack(anchor="w", **PAD)
        ttk.Button(box, text="Load the demo data into the workspace", command=self.demo).pack(anchor="w", **PAD)

        box = ttk.LabelFrame(f, text="Sheets (originals are never modified)")
        box.pack(fill="x", **PAD)
        self.sheet_fields: dict[str, PathField] = {}
        self.copy_labels: dict[str, ttk.Label] = {}
        for kind, label, hint in self.SHEETS:
            fr = ttk.Frame(box)
            fr.pack(fill="x", pady=(6, 0))
            pf = PathField(fr, label, filetypes=[("Spreadsheets", "*.xlsx *.csv"), ("All files", "*")],
                           initialdir=lambda: self.app.project.workspace,
                           on_change=lambda v, k=kind: self.set_sheet(k, v))
            pf.pack(fill="x", padx=4)
            sub = ttk.Frame(fr)
            sub.pack(fill="x", padx=4)
            ttk.Label(sub, text=hint, foreground="#666", width=60).pack(side="left", padx=(170, 0))
            ttk.Button(sub, text="Open copy", command=lambda k=kind: self.open_copy(k)).pack(side="right")
            ttk.Button(sub, text="Reset copy from original", command=lambda k=kind: self.reset(k)).pack(side="right", padx=4)
            ttk.Button(sub, text="Copy edits to original…", command=lambda k=kind: self.copy_back(k)).pack(side="right")
            lab = ttk.Label(fr, text="", foreground="#1f4e9c")
            lab.pack(anchor="w", padx=(174, 0))
            self.sheet_fields[kind], self.copy_labels[kind] = pf, lab
        ttk.Button(box, text="Make check10 (A6) use this dosimeter template (path_xls_example)",
                   command=self.link_template).pack(anchor="w", **PAD)

        box = ttk.LabelFrame(f, text="Experiment(s) to analyse")
        box.pack(fill="x", **PAD)
        wrap_label(box, "Select one or more cases of the experiment sheet (lcase). Steps A6 and B1–B4 use them.",
                   foreground="#555").pack(anchor="w", **PAD)
        self.cases = tk.Listbox(box, selectmode="multiple", height=5, exportselection=False)
        self.cases.pack(fill="x", **PAD)
        self.cases.bind("<<ListboxSelect>>", lambda _e: self.set_cases())

    # ---------------------------------------------------------------- state
    def load(self):
        p = self.app.project
        self.workspace.set(p.workspace)
        self.scripts.set(p.scripts_dir)
        self.python.set(p.python)
        for kind, _label, _hint in self.SHEETS:
            self.sheet_fields[kind].set(getattr(p, kind + "_original"))
        self.refresh_copy_labels()
        self.load_cases()

    def refresh_copy_labels(self):
        p = self.app.project
        for kind, _label, _hint in self.SHEETS:
            copy = getattr(p, kind)
            text = "no working copy yet"
            if copy:
                n = pending_edits(copy)["n_edits"] if Path(copy).is_file() else 0
                text = f"working copy: {p.rel(copy)}" + (f"   ·   {n} saved edit(s) not in the original" if n else "")
            self.copy_labels[kind].configure(text=text)

    def load_cases(self):
        p = self.app.project
        self.cases.delete(0, "end")
        if not p.experiment or not Path(p.experiment).is_file():
            return
        for c in ExperimentSheet(p.experiment).cases():
            self.cases.insert("end", c)
            if c in p.cases:
                self.cases.selection_set("end")

    def set_workspace(self, value):
        if not value or value == self.app.project.workspace:
            return
        if not Path(value).is_dir():
            messagebox.showerror("Workspace", f"Not a folder: {value}", parent=self)
            return
        self.app.change_workspace(value)

    def set_scripts(self, value):
        self.app.project.scripts_dir = value
        self.app.project_changed()

    def set_python(self):
        self.app.project.python = self.python.get().strip() or sys.executable
        self.app.project_changed()

    def set_sheet(self, kind, value):
        p = self.app.project
        if not value or value == getattr(p, kind + "_original"):
            return
        if not p.workspace:
            messagebox.showerror("Sheets", "Choose the workspace first.", parent=self)
            return
        if not Path(value).is_file():
            messagebox.showerror("Sheets", f"File not found: {value}", parent=self)
            return
        dest = p.ws / "sheets" / Path(value).name
        overwrite = False
        if dest.exists() and Path(value).resolve() != dest.resolve():
            overwrite = messagebox.askyesno("Working copy exists", f"{p.rel(dest)} already exists.\n\nReplace it with "
                                            "a fresh copy of the original? (No keeps your edited copy.)", parent=self)
        p.use_sheet(kind, value, overwrite)
        if kind == "experiment" and not p.cases:
            p.cases = ExperimentSheet(p.experiment).cases()[:1]
        self.app.project_changed()

    def reset(self, kind):
        p = self.app.project
        if not getattr(p, kind + "_original"):
            return
        if messagebox.askyesno("Reset", f"Replace {p.rel(getattr(p, kind))} by a fresh copy of the original? "
                               "Your edits in the copy are lost.", parent=self):
            p.reset_sheet(kind)
            self.app.project_changed()

    def copy_back(self, kind):
        """Replay the edits saved in the working copy on the original sheet (formulas kept, backup first)."""
        p = self.app.project
        copy = getattr(p, kind)
        if not copy:
            return
        tab = self.app.calib_tab if kind == "calib" else self.app.experiment_tab
        if kind in ("experiment", "dosi", "calib") and not tab.maybe_save():
            return
        info = pending_edits(copy)
        if not info["n_edits"]:
            messagebox.showinfo("Copy edits to original", "No saved edits to copy: the original already has them.",
                                parent=self)
            return
        original = info["original"]
        problems = list(info["problems"])
        if any("open in Excel" in s for s in problems):
            messagebox.showerror("Copy edits to original", "\n".join(problems), parent=self)
            return
        root = repo_root()
        if root and (root / "tests") in Path(original).resolve().parents:
            problems.append("this original belongs to the ZPyDosi test data: the tests use it")
        msg = (f"Copy the {info['n_edits']} edit(s) saved in {p.rel(copy)} to the original:\n{original}\n\n"
               f"A backup of the original is made first ({Path(original).stem}.backup-<date>{Path(original).suffix}). "
               "Formulas are kept, except in the cells you edited.")
        if problems:
            msg += "\n\nCheck first:\n• " + "\n• ".join(problems)
        if not messagebox.askyesno("Copy edits to original", msg + "\n\nContinue?", parent=self,
                                   icon="warning" if problems else "question"):
            return
        try:
            res = copy_back(copy, force=True)
        except Exception as exc:
            messagebox.showerror("Copy edits to original", f"Nothing was changed:\n{exc}", parent=self)
            return
        self.app.log.append(f"# copied {res.n_edits} edit(s) to {res.original} (backup: {res.backup.name})", "ok")
        for w in res.warnings:
            self.app.log.append("# " + w, "warn")
        messagebox.showinfo("Copy edits to original", f"Done. Backup: {res.backup}" +
                            ("\n\n" + "\n\n".join(res.warnings) if res.warnings else ""), parent=self)
        self.refresh_copy_labels()

    def open_copy(self, kind):
        path = getattr(self.app.project, kind)
        if path:
            open_path(path)

    def link_template(self):
        p = self.app.project
        if not (p.experiment and p.template):
            messagebox.showinfo("Template", "Choose the experiment sheet and the dosimeter template first.", parent=self)
            return
        p.link_template_to_experiment()
        self.app.log.append(f"# experiment sheet: path_xls_example = {p.rel(p.template)}", "ok")
        self.app.project_changed()

    def set_cases(self):
        self.app.project.cases = [self.cases.get(i) for i in self.cases.curselection()]
        self.app.project_changed(reload_sheets=False)

    def demo(self):
        p = self.app.project
        if not p.workspace or not p.ws.is_dir():
            messagebox.showerror("Demo", "Choose an existing workspace folder first.", parent=self)
            return
        if demo_dir(p.scripts_dir) is None:
            messagebox.showerror("Demo", "The repository 'tests' folder was not found next to the Scripts folder.", parent=self)
            return
        overwrite = False
        if (p.ws / "test_data").exists():
            overwrite = messagebox.askyesno("Demo", "test_data already exists in the workspace. Replace it with a "
                                            "fresh copy? (No keeps it.)", parent=self)
        try:
            for m in load_demo(p, overwrite):
                self.app.log.append("# " + m, "ok")
        except Exception as exc:
            messagebox.showerror("Demo", str(exc), parent=self)
            return
        self.app.project_changed()


# =========================================================== walkthrough tab
class WalkthroughTab(ttk.Frame):
    def __init__(self, parent, app, page_classes, intro: str, run_all: bool = False):
        super().__init__(parent)
        self.app = app
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", **PAD)
        wrap_label(left, intro, width=230, foreground="#555").pack(anchor="w", pady=(0, 6))
        self.list = ttk.Treeview(left, columns=("status",), show="tree headings", height=len(page_classes), selectmode="browse")
        self.list.heading("#0", text="Step")
        self.list.heading("status", text="")
        self.list.column("#0", width=200)
        self.list.column("status", width=34, anchor="center")
        self.list.pack(anchor="w")
        self.list.bind("<<TreeviewSelect>>", lambda _e: self._select())
        if run_all:
            self.run_all_btn = ttk.Button(left, text="▶  Run all steps in order", command=self.run_all)
            self.run_all_btn.pack(anchor="w", pady=8)
        self.container = ScrollFrame(self)
        self.container.pack(side="left", fill="both", expand=True)
        self.pages = {}
        for cls in page_classes:
            page = cls(self.container.inner, app)
            page.grid(row=0, column=0, sticky="nsew")
            page.grid_remove()
            self.pages[cls.step] = page
            self.list.insert("", "end", iid=cls.step, text=f"{cls.step}  {st.TITLES[cls.step]}", values=("",))
        self.container.inner.columnconfigure(0, weight=1)
        self.list.selection_set(page_classes[0].step)

    def _select(self):
        sel = self.list.selection()
        if sel:
            page = self.pages[sel[0]]
            for other in self.pages.values():
                if other is not page:
                    other.grid_remove()
            page.grid()
            try:
                page.refresh()
            except Exception as exc:  # a broken sheet must not break the GUI
                self.app.log.append(f"# could not read the sheets for {sel[0]}: {exc}", "err")
            self.container.canvas.yview_moveto(0)

    def set_status(self, step: str, status: str):
        if self.list.exists(step):
            self.list.set(step, "status", STATUS_ICON.get(status, ""))

    def run_all(self):
        steps = list(self.pages)

        def run_from(i):
            if i >= len(steps):
                self.app.log.append("# all steps done", "ok")
                return
            self.list.selection_set(steps[i])
            self.pages[steps[i]].run(on_done=lambda res: run_from(i + 1) if res.ok else
                                     self.app.log.append(f"# stopped: {steps[i]} did not succeed", "err"))
        run_from(0)


# ======================================================================== app
class App(tk.Tk):
    def __init__(self, project: Project | None = None):
        super().__init__()
        self.title("ZPyDosi")
        self.geometry("1350x900")
        self._style()
        self.project = project or Project.load()
        self.queue: queue.Queue = queue.Queue()
        self.runner = ScriptRunner()
        self.pages = {}

        paned = ttk.PanedWindow(self, orient="vertical")
        paned.pack(fill="both", expand=True)
        self.nb = ttk.Notebook(paned)
        paned.add(self.nb, weight=4)

        bottom = ttk.Frame(paned)
        paned.add(bottom, weight=1)
        bar = ttk.Frame(bottom)
        bar.pack(fill="x", **PAD)
        self.state_label = ttk.Label(bar, text="Ready.", style="Bold.TLabel")
        self.state_label.pack(side="left")
        ttk.Button(bar, text="Clear log", command=lambda: self.log.clear()).pack(side="right")
        self.stop_btn = ttk.Button(bar, text="■ Stop", command=self.runner.stop, state="disabled")
        self.stop_btn.pack(side="right", padx=4)
        ttk.Button(bar, text="Run logs", command=self.open_logs).pack(side="right")
        self.log = LogView(bottom)
        self.log.pack(fill="both", expand=True, padx=4, pady=(0, 4))

        self.project_tab = ProjectTab(self.nb, self)
        self.nb.add(self.project_tab, text="  Project  ")
        self.experiment_tab = ExperimentTab(self.nb, self)
        self.nb.add(self.experiment_tab, text="  Experiment sheets  ")
        self.calib_tab = CalibTab(self.nb, self)
        self.nb.add(self.calib_tab, text="  Calibration sheet  ")
        self.sim_tab = SimTab(self.nb, self)
        self.nb.add(self.sim_tab, text="  Simulation sheet  ")
        self.tab_a = WalkthroughTab(self.nb, self, PAGES_A,
                                    "Walkthrough A — spectrometry. A1–A2 once per detector / material; A3–A5 for "
                                    "the efficiency calibration; A6 for every experiment.")
        self.nb.add(self.tab_a, text="  A · Spectrometry  ")
        self.tab_b = WalkthroughTab(self.nb, self, PAGES_B,
                                    "Walkthrough B — from counts to C/E. Run in order, from the same workspace: "
                                    "each step writes files the next ones read.", run_all=True)
        self.nb.add(self.tab_b, text="  B · Counts → C/E  ")
        self.pages.update(self.tab_a.pages)
        self.pages.update(self.tab_b.pages)
        self.nb.bind("<<NotebookTabChanged>>", lambda _e: self._tab_changed())

        self.project_tab.load()
        self._load_sheets()
        if not self.project.workspace:
            self.log.append("# Start: choose a workspace folder in the Project tab, then 'Load the demo data' "
                            "or choose your own sheets.")
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(50, self._poll)

    def _style(self):
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("TkDefaultFont", 13, "bold"))
        style.configure("Bold.TLabel", font=("TkDefaultFont", 10, "bold"))
        style.configure("Run.TButton", font=("TkDefaultFont", 10, "bold"))
        style.configure("Treeview", rowheight=22)

    # ---------------------------------------------------------- project
    def project_changed(self, reload_sheets: bool = True):
        self.project.save()
        self.project_tab.load()
        if reload_sheets:
            self._load_sheets()
        self.refresh_pages()

    def change_workspace(self, folder):
        old = self.project
        self.project = Project.load_workspace(folder)
        if not self.project.scripts_dir:
            self.project.scripts_dir = old.scripts_dir
        self.log.append(f"# workspace: {folder}")
        self.project_changed()

    def _load_sheets(self):
        try:
            self.experiment_tab.load()
        except Exception as exc:
            self.log.append(f"# could not read the experiment sheets: {exc}", "err")
        try:
            self.calib_tab.load()
        except Exception as exc:
            self.log.append(f"# could not read the calibration sheet: {exc}", "err")
        try:
            self.sim_tab.load()
        except Exception as exc:
            self.log.append(f"# could not read the simulation sheet: {exc}", "err")

    def refresh_pages(self, only=None):
        for step, page in self.pages.items():
            if only and step not in only:
                continue
            try:
                page.refresh()
            except Exception as exc:
                self.log.append(f"# could not read the sheets for {step}: {exc}", "err")

    def _tab_changed(self):
        tab = self.nb.nametowidget(self.nb.select())
        if tab is self.project_tab:
            self.project_tab.refresh_copy_labels()
        if isinstance(tab, WalkthroughTab):
            tab._select()

    def show_page(self, step: str):
        tab = self.tab_a if step in self.tab_a.pages else self.tab_b
        self.nb.select(tab)
        tab.list.selection_set(step)

    def experiment_summary(self) -> str:
        p = self.project
        return (f"Experiment sheet: {p.rel(p.experiment) or '-'}    dosimeter sheet: {p.rel(p.dosi) or '-'}    "
                f"case(s): {'/'.join(p.cases) or '-'}   (change them in the Project tab)")

    def experiment_ready(self) -> bool:
        p = self.project
        if not (p.experiment and p.dosi and p.cases):
            messagebox.showerror("Experiment", "Choose the experiment sheet, the dosimeter sheet and at least one "
                                 "case in the Project tab.", parent=self)
            return False
        return self.experiment_tab.maybe_save()

    def check_ready(self) -> bool:
        problems = self.project.check()
        if problems:
            messagebox.showerror("Project", "\n".join(problems), parent=self)
            self.nb.select(self.project_tab)
            return False
        if self.runner.busy:
            messagebox.showinfo("Busy", "A script is already running.", parent=self)
            return False
        return True

    # -------------------------------------------------------------- run
    def run_command(self, page, cmd: st.Command, on_done=None, handler=None):
        p = self.project
        self.runner.python = p.python or sys.executable
        self.runner.scripts_dir = Path(p.scripts_dir)
        self.runner.src_dir = src_dir_for(p.scripts_dir)
        self.log.append("")
        self.log.append(f"$ cd {p.workspace}", "cmd")
        self.log.append("$ " + cmd.display(p.scripts_dir), "cmd")
        self.state_label.configure(text=f"Running {cmd.step} ({Path(cmd.script).name})…")
        self.stop_btn.configure(state="normal")
        self._set_status(cmd.step, "running")
        page.set_status("running…")
        self.runner.start(cmd, p.ws,
                          on_line=lambda line: self.queue.put(("line", line)),
                          on_done=lambda res: self.queue.put(("done", page, cmd, res, on_done, handler)))

    def _set_status(self, step, status):
        for tab in (self.tab_a, self.tab_b):
            tab.set_status(step, status)

    def _poll(self):
        try:
            while True:
                item = self.queue.get_nowait()
                if item[0] == "line":
                    self.log.append(item[1])
                else:
                    self._done(*item[1:])
        except queue.Empty:
            pass
        self.after(50, self._poll)

    def _done(self, page, cmd, res, on_done, handler):
        self.stop_btn.configure(state="disabled")
        if res.stopped:
            status, text = "failed", "stopped"
        elif res.returncode != 0:
            status, text = "failed", f"failed (exit code {res.returncode})"
        elif res.errors:
            status, text = "warning", "finished, but the output contains errors"
        else:
            status, text = "ok", "done"
        self._set_status(cmd.step, status)
        page.set_status(f"{STATUS_ICON[status]} {text}")
        self.state_label.configure(text=f"{cmd.step}: {text}.")
        self.log.append(f"# {cmd.step}: {text}", "ok" if status == "ok" else "err")
        if res.log is not None:
            self.log.append(f"# log: {self.project.rel(str(res.log))}")
        try:
            (handler or page.on_result)(res)
        except Exception as exc:
            self.log.append(f"# could not read the results of {cmd.step}: {exc}", "err")
        if on_done:
            on_done(res)

    # ------------------------------------------------------------ misc
    def show_text(self, title: str, text: str):
        w = tk.Toplevel(self)
        w.title(title)
        t = ScrolledText(w, width=110, height=8, wrap="word", font=("TkFixedFont", 9))
        t.insert("1.0", text)
        t.pack(fill="both", expand=True)
        ttk.Button(w, text="Copy to clipboard", command=lambda: (self.clipboard_clear(), self.clipboard_append(text))).pack(pady=4)

    def open_logs(self):
        folder = self.project.ws / "logs"
        folder.mkdir(exist_ok=True)
        open_path(folder)

    def on_close(self):
        if self.runner.busy and not messagebox.askyesno("Quit", "A script is running. Stop it and quit?", parent=self):
            return
        self.runner.stop()
        if not (self.experiment_tab.maybe_save() and self.calib_tab.maybe_save() and self.sim_tab.maybe_save()):
            return
        self.project.save()
        self.destroy()


def main(argv=None) -> None:
    """Entry point of the ``zpydosi-gui`` command. Optional argument: a workspace folder."""
    argv = sys.argv[1:] if argv is None else argv
    project = Project.load_workspace(argv[0]) if argv else None
    App(project).mainloop()


if __name__ == "__main__":
    main()
