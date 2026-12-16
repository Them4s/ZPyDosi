# Make the tests, and the scripts they start with subprocess, use the package in src/:
# an older non-editable install of ZPyDosi in the environment would otherwise be tested instead.
import os
import sys
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[1] / "src")

sys.path.insert(0, SRC)
os.environ["PYTHONPATH"] = os.pathsep.join([SRC] + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p])
