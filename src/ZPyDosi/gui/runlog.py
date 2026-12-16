"""Run logs: one file per script run in ``<workspace>/logs/``, plus an index ``runs.tsv``.

A log records what is needed to trace a result back to its inputs: the command,
the time, the exit status, the ZPyDosi version (git commit, uncommitted changes),
the Python used, a SHA-256 checksum of every input file named on the command
line (sheets, spectra, case files) and of the HPGe efficiency calibrations the
experiment sheet points to, then the full output of the script.
"""
from __future__ import annotations

import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from .sheets import file_sha256

LOG_DIR = "logs"
INDEX = "runs.tsv"


def _git(repo: Path, *args: str) -> str:
    try:
        out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def zpydosi_version(scripts_dir) -> str:
    """Package version, and the git commit of the scripts' repository (with '+changes' if it has uncommitted edits)."""
    try:
        from .. import __version__ as version
    except ImportError:
        version = "?"
    repo = Path(scripts_dir).resolve().parent if scripts_dir else None
    commit = _git(repo, "rev-parse", "--short=12", "HEAD") if repo else ""
    if not commit:
        return f"{version} (not a git checkout)"
    dirty = _git(repo, "status", "--porcelain", "--untracked-files=no")
    return f"{version}, git {commit}{' +uncommitted changes' if dirty else ''} ({repo})"


def input_files(args: list[str], workspace: Path) -> list[Path]:
    """Existing files named by key=value arguments (relative paths start from the workspace)."""
    out = []
    for a in args:
        if "=" not in a:
            continue
        value = a.split("=", 1)[1]
        p = Path(value) if Path(value).is_absolute() else workspace / value
        if value and p.is_file() and p not in out:
            out.append(p)
    return out


def calibration_files(args: list[str], workspace: Path) -> list[Path]:
    """HPGe efficiency calibrations used by an experiment (hpge table of the csv_data sheet)."""
    data = next((a.split("=", 1)[1] for a in args if a.startswith("csv_data=")), "")
    if not data:
        return []
    try:
        from .sheets import ExperimentSheet
        p = Path(data) if Path(data).is_absolute() else workspace / data
        t = ExperimentSheet(p).global_table("hpge")
        paths = t.column("path") if t and "path" in t.header else []
    except Exception:
        return []
    out = []
    for s in paths:
        f = Path(s) if Path(s).is_absolute() else workspace / s
        if s and f.is_file() and f not in out:
            out.append(f)
    return out


def _describe(f: Path, workspace: Path) -> str:
    try:
        shown = f.relative_to(workspace)
    except ValueError:
        shown = f
    st = f.stat()
    return f"  {shown}  sha256={file_sha256(f)}  {st.st_size} bytes  modified {datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M:%S}"


def write_run_log(workspace, cmd, argv: list[str], returncode: int, output: str, errors: list[str],
                  stopped: bool, started: datetime, ended: datetime, scripts_dir=None) -> Path:
    """Write the log of one run and add a line to the index. Returns the log path."""
    workspace = Path(workspace)
    folder = workspace / LOG_DIR
    folder.mkdir(exist_ok=True)
    status = "stopped" if stopped else (f"failed (exit code {returncode})" if returncode else
                                        ("finished with ERROR lines" if errors else "ok"))
    name = f"{started:%Y%m%d-%H%M%S}_{cmd.step}_{Path(cmd.script).stem}.log"
    path = folder / name
    n = 1
    while path.exists():                          # two runs in the same second
        path = folder / name.replace(".log", f"_{n}.log")
        n += 1
    inputs = input_files(cmd.args, workspace)
    calibs = [c for c in calibration_files(cmd.args, workspace) if c not in inputs]
    lines = [
        f"step        {cmd.step}  ({cmd.script})",
        f"status      {status}",
        f"started     {started.isoformat(timespec='seconds')}",
        f"ended       {ended.isoformat(timespec='seconds')}  ({(ended - started).total_seconds():.1f} s)",
        f"workspace   {workspace}",
        f"command     {' '.join(argv)}",
        f"zpydosi     {zpydosi_version(scripts_dir)}",
        f"python      {argv[0] if argv else sys.executable}  ({platform.python_version()} of the GUI; {platform.platform()})",
        "input files (named on the command line)",
        *(_describe(f, workspace) for f in inputs),
    ]
    if calibs:
        lines += ["HPGe efficiency calibrations (hpge table of the experiment sheet)",
                  *(_describe(f, workspace) for f in calibs)]
    if errors:
        lines += ["error lines", *("  " + e for e in errors)]
    lines += ["", "=" * 30 + " output " + "=" * 30, output]
    path.write_text("\n".join(lines), encoding="utf-8")
    index = folder / INDEX
    new = not index.exists()
    with open(index, "a", encoding="utf-8") as f:
        if new:
            f.write("started\tstep\tstatus\tduration_s\tlog\tcommand\n")
        f.write(f"{started.isoformat(timespec='seconds')}\t{cmd.step}\t{status}\t"
                f"{(ended - started).total_seconds():.1f}\t{path.name}\t{cmd.display()}\n")
    return path
