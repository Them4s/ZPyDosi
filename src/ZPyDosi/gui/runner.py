"""
Run a ZPyDosi script in the workspace folder and stream its output.

The scripts write their results in the current folder, so every command runs
with ``cwd=workspace``. Without an interactive window, matplotlib is forced to
the non-interactive ``Agg`` backend so that ``plt.show()`` returns at once.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .steps import Command, find_errors


@dataclass
class RunResult:
    returncode: int
    output: str
    errors: list[str]
    stopped: bool = False

    @property
    def ok(self) -> bool:
        """Exit code 0 and no ERROR line (scripts may print ERROR and still exit with 0)."""
        return self.returncode == 0 and not self.errors and not self.stopped


def script_env(interactive: bool, src_dir: Path | None = None) -> dict:
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    if not interactive:
        env["MPLBACKEND"] = "Agg"
    elif env.get("MPLBACKEND", "").lower() == "agg":
        env.pop("MPLBACKEND")
    if src_dir is not None:     # make sure the scripts import this copy of ZPyDosi
        env["PYTHONPATH"] = os.pathsep.join([str(src_dir)] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p])
    return env


class ScriptRunner:
    """Runs one command at a time in a background thread."""

    def __init__(self, python: str | None = None, scripts_dir=None, src_dir=None):
        self.python = python or sys.executable
        self.scripts_dir = Path(scripts_dir) if scripts_dir else None
        self.src_dir = Path(src_dir) if src_dir else None
        self._proc: subprocess.Popen | None = None
        self._stopped = False

    @property
    def busy(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def _popen(self, cmd: Command, workspace) -> subprocess.Popen:
        if self.scripts_dir is None:
            raise RuntimeError("Scripts folder is not set")
        script = self.scripts_dir / cmd.script
        if not script.is_file():
            raise FileNotFoundError(f"script not found: {script}")
        return subprocess.Popen(
            cmd.argv(self.python, self.scripts_dir), cwd=str(workspace),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            text=True, bufsize=1, encoding="utf-8", errors="replace",
            env=script_env(cmd.interactive, self.src_dir))

    def run(self, cmd: Command, workspace, on_line: Callable[[str], None] | None = None) -> RunResult:
        """Run and wait (used by the background thread and by the tests)."""
        self._stopped = False
        self._proc = self._popen(cmd, workspace)
        lines = []
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            lines.append(line)
            if on_line:
                on_line(line.rstrip("\n"))
        rc = self._proc.wait()
        self._proc = None
        out = "".join(lines)
        return RunResult(rc, out, find_errors(out), self._stopped)

    def start(self, cmd: Command, workspace, on_line: Callable[[str], None],
              on_done: Callable[[RunResult], None]) -> threading.Thread:
        """Run in a thread. Callbacks run in that thread: the GUI passes them through a queue."""
        def target():
            try:
                res = self.run(cmd, workspace, on_line)
            except Exception as exc:  # report launch problems as a failed run
                res = RunResult(-1, str(exc), [str(exc)])
            on_done(res)
        t = threading.Thread(target=target, daemon=True)
        t.start()
        return t

    def stop(self) -> None:
        if self.busy:
            self._stopped = True
            self._proc.terminate()
