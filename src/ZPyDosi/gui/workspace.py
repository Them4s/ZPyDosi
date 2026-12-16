"""
Project settings, folder discovery and demo data for the ZPyDosi GUI.

A *workspace* is the folder the scripts run in: they write their outputs
there and resolve the relative paths written in the sheets from there.
The GUI keeps editable copies of the sheets in ``<workspace>/sheets/``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .sheets import ExperimentSheet, Table, make_working_copy

SETTINGS_FILE = Path.home() / ".zpydosi_gui.json"
SHEETS_DIR = "sheets"
PROJECT_FILE = "zpydosi_project.json"


def package_dir() -> Path:
    import ZPyDosi
    return Path(ZPyDosi.__file__).resolve().parent


def repo_root() -> Path | None:
    """Repository root when ZPyDosi is used from a checkout (src layout, e.g. ``pip install -e .``)."""
    root = package_dir().parents[1]
    return root if (root / "Scripts").is_dir() else None


def default_scripts_dir() -> str:
    env = os.environ.get("ZPYDOSI_SCRIPTS")
    if env and Path(env).is_dir():
        return env
    root = repo_root()
    return str(root / "Scripts") if root else ""


def src_dir_for(scripts_dir) -> Path | None:
    """The ``src`` folder next to a ``Scripts`` folder, so scripts import that copy of ZPyDosi."""
    if not scripts_dir:
        return None
    src = Path(scripts_dir).resolve().parent / "src"
    return src if (src / "ZPyDosi").is_dir() else None


def demo_dir(scripts_dir=None) -> Path | None:
    """The repository's ``tests`` folder, used as demo data."""
    base = Path(scripts_dir).resolve().parent if scripts_dir else repo_root()
    tests = base / "tests" if base else None
    return tests if tests and (tests / "test_data").is_dir() else None


@dataclass
class Project:
    workspace: str = ""
    scripts_dir: str = field(default_factory=default_scripts_dir)
    python: str = field(default_factory=lambda: sys.executable)
    # originals (never modified) and working copies (in <workspace>/sheets)
    experiment_original: str = ""
    experiment: str = ""
    dosi_original: str = ""
    dosi: str = ""
    template_original: str = ""
    template: str = ""
    calib_original: str = ""
    calib: str = ""
    cases: list = field(default_factory=list)
    interactive: bool = False

    # --------------------------------------------------------------- storage
    SHEET_KINDS = ("experiment", "dosi", "template", "calib")

    @classmethod
    def from_dict(cls, data: dict, workspace: str = "") -> "Project":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        p = cls(**known)
        if workspace:
            p.workspace = workspace
        for kind in cls.SHEET_KINDS:          # sheet copies are stored relative to the workspace
            v = getattr(p, kind)
            if v and p.workspace and not Path(v).is_absolute():
                setattr(p, kind, str(Path(p.workspace) / v))
        if not p.scripts_dir or not Path(p.scripts_dir).is_dir():
            p.scripts_dir = default_scripts_dir()
        return p

    def to_dict(self) -> dict:
        d = asdict(self)
        for kind in self.SHEET_KINDS:
            if d[kind] and self.workspace:
                d[kind] = self.rel(d[kind])
        return d

    @classmethod
    def load(cls, settings=None) -> "Project":
        """Last used workspace; its own project file (zpydosi_project.json) if it has one."""
        settings = SETTINGS_FILE if settings is None else settings
        try:
            data = json.loads(Path(settings).read_text())
        except (OSError, ValueError):
            data = {}
        ws = data.get("workspace", "")
        if ws and (Path(ws) / PROJECT_FILE).is_file():
            return cls.load_workspace(ws)
        try:
            return cls.from_dict(data)
        except TypeError:
            return cls()

    @classmethod
    def load_workspace(cls, workspace) -> "Project":
        f = Path(workspace) / PROJECT_FILE
        try:
            data = json.loads(f.read_text())
        except (OSError, ValueError):
            data = {}
        try:
            return cls.from_dict(data, str(workspace))
        except TypeError:
            return cls(workspace=str(workspace))

    def save(self, settings=None) -> None:
        settings = SETTINGS_FILE if settings is None else settings
        data = self.to_dict()
        for target in ([Path(self.workspace) / PROJECT_FILE] if self.workspace and self.ws.is_dir() else []) + [Path(settings)]:
            try:
                Path(target).write_text(json.dumps(data, indent=2))
            except OSError:
                pass

    # ---------------------------------------------------------------- paths
    @property
    def ws(self) -> Path:
        return Path(self.workspace)

    def rel(self, path) -> str:
        """Path as written in commands and sheets: relative to the workspace when inside it."""
        if not path:
            return ""
        p = Path(path)
        try:
            return str(p.resolve().relative_to(self.ws.resolve())).replace(os.sep, "/")
        except ValueError:
            return str(p)

    def resolve(self, path) -> Path:
        """A path read from a sheet (relative to the workspace) as an absolute path."""
        p = Path(path)
        return p if p.is_absolute() else self.ws / p

    def check(self) -> list[str]:
        """Problems that prevent running scripts."""
        problems = []
        if not self.workspace or not self.ws.is_dir():
            problems.append("Choose an existing workspace folder.")
        if not self.scripts_dir or not (Path(self.scripts_dir) / "Spectrometry").is_dir():
            problems.append("Choose the ZPyDosi 'Scripts' folder.")
        return problems

    def use_sheet(self, kind: str, original, overwrite: bool = False) -> Path:
        """Register a sheet and make its working copy in <workspace>/sheets."""
        copy = make_working_copy(original, self.ws / SHEETS_DIR, overwrite)
        setattr(self, kind + "_original", str(Path(original).resolve()))
        setattr(self, kind, str(copy))
        return copy

    def reset_sheet(self, kind: str) -> Path:
        original = getattr(self, kind + "_original")
        if not original:
            raise ValueError(f"no original {kind} sheet")
        return self.use_sheet(kind, original, overwrite=True)

    def link_template_to_experiment(self) -> None:
        """Make check10.py (via the experiment sheet) use the template working copy."""
        if not (self.experiment and self.template):
            return
        sheet = ExperimentSheet(self.experiment)
        t = sheet.global_table("Gamma_spec_path")
        if t is None or not t.rows:
            return
        i = t.header.index("path_xls_example")
        t.rows[0][i] = self.rel(self.template)
        sheet.set_global_table("Gamma_spec_path", Table(t.header, t.rows))
        sheet.save(journal=False)      # a path to the workspace copy: not for the original sheet


def load_demo(project: Project, overwrite: bool = False) -> list[str]:
    """Copy the repository test data into the workspace and use the test sheets.

    Returns a list of messages describing what was done.
    """
    tests = demo_dir(project.scripts_dir)
    if tests is None:
        raise FileNotFoundError("The repository 'tests' folder was not found next to the Scripts folder.")
    msgs = []
    dest = project.ws / "test_data"
    if dest.exists() and not overwrite:
        msgs.append(f"{dest} already exists: kept as is.")
    else:
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(tests / "test_data", dest)
        msgs.append(f"Copied the test data to {dest}.")
    project.use_sheet("experiment", tests / "test_case.xlsx", overwrite=True)
    project.use_sheet("dosi", tests / "test_data" / "dosi.xlsx", overwrite=True)
    project.use_sheet("template", tests / "test_data" / "spectro_files" / "input_exemple.xlsx", overwrite=True)
    project.use_sheet("calib", tests / "test_data" / "spectro_files" / "meas_hpge_calib.xlsx", overwrite=True)
    project.link_template_to_experiment()
    project.cases = ExperimentSheet(project.experiment).cases()[:1]
    msgs.append("Working copies of the four test sheets are in " + str(project.ws / SHEETS_DIR) + ".")
    return msgs


def ensure_data_spectrometry(workspace, folder) -> str:
    """check_cascade1.py reads ``data_spectrometry/`` in the working folder: link (or copy) it there."""
    target = Path(workspace) / "data_spectrometry"
    folder = Path(folder)
    if not folder.is_dir():
        raise FileNotFoundError(f"isotope data folder not found: {folder}")
    if target.exists() or target.is_symlink():
        if target.resolve() == folder.resolve():
            return f"{target} already points to {folder}."
        return f"{target} already exists and is used as is (it is not {folder})."
    try:
        target.symlink_to(folder.resolve(), target_is_directory=True)
        return f"Linked {target} -> {folder}."
    except OSError:
        shutil.copytree(folder, target)
        return f"Copied {folder} to {target}."


def open_path(path) -> bool:
    """Open a file or folder with the system viewer. Returns False if no viewer was found."""
    path = str(path)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: F821  (Windows only)
            return True
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
            return True
        for opener in ("xdg-open", "wslview", "gio"):
            if shutil.which(opener):
                args = [opener, "open", path] if opener == "gio" else [opener, path]
                subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True
    except OSError:
        return False
    return False


def list_count_outputs(workspace) -> list[str]:
    """Source cases counted by A3 (files in spectrum_count_out/, without the png)."""
    folder = Path(workspace) / "spectrum_count_out"
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix != ".png")
