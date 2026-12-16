"""Copy the edits of a working copy back to its original sheet, keeping the original formulas.

The working copies hold values only (the scripts read cached values), so copying
a working copy over its original would replace every formula by its value.
Instead, the edits recorded in the copy's journal (see ``sheets.record_edits``)
are replayed on the original workbook, loaded with its formulas:

* an edited cell gets its new value (a formula is replaced only if that cell was edited);
* inserted and deleted rows shift the formula references below them, as Excel does
  (references to deleted cells become ``#REF!``).

openpyxl cannot compute formulas: the saved original asks Excel/LibreOffice to
recalculate when it is opened. Until it has been opened and saved there once, its
formula cells have no stored result, which is what the scripts read: keep using
the working copy with the scripts in the meantime.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import openpyxl
from openpyxl.formula.tokenizer import Token, Tokenizer

from .sheets import file_sha256, read_journal, write_journal

_CELL = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)(\d+)$")
_ROWS = re.compile(r"^(\$?)(\d+)$")


class OriginalChanged(Exception):
    """The original file changed since the working copy was made (edited elsewhere)."""


@dataclass
class CopyBackResult:
    original: Path
    backup: Path
    n_edits: int
    warnings: list = field(default_factory=list)


# ----------------------------------------------------------- reference shift
def _shift_row(row: int, at: int, n: int, delete: bool) -> int | None:
    """New 1-based row of a reference after inserting (n rows before ``at``) or deleting (n rows from ``at``)."""
    if not delete:
        return row + n if row >= at else row
    if row >= at + n:
        return row - n
    return None if row >= at else row


def _shift_part(part: str, at: int, n: int, delete: bool, end: bool | None) -> str | None:
    m = _CELL.match(part)
    if m:
        row = int(m.group(4))
        if delete and end is not None and at <= row < at + n:
            new = at if not end else at - 1      # a range end inside the deleted rows shrinks the range
        else:
            new = _shift_row(row, at, n, delete)
        return None if new is None or new < 1 else f"{m.group(1)}{m.group(2)}{m.group(3)}{new}"
    m = _ROWS.match(part)
    if m:
        row = int(m.group(2))
        if delete and end is not None and at <= row < at + n:
            new = at if not end else at - 1
        else:
            new = _shift_row(row, at, n, delete)
        return None if new is None or new < 1 else f"{m.group(1)}{new}"
    return part                                   # a whole column (A:A) or a name: unchanged


def shift_reference(ref: str, sheet: str, own_sheet: bool, at: int, n: int, delete: bool) -> str:
    """Shift a reference (A1, $A$1:B4, 3:5, Sheet!A1, 'My sheet'!A1:B2) pointing to ``sheet``.

    ``own_sheet``: the formula is in ``sheet`` itself (references without a sheet name point there).
    """
    prefix, body = "", ref
    if "!" in ref:
        prefix, body = ref.rsplit("!", 1)
        if prefix.strip("'") != sheet:
            return ref
        prefix += "!"
    elif not own_sheet:
        return ref
    parts = body.split(":")
    if len(parts) == 1:
        new = _shift_part(parts[0], at, n, delete, None)
        return prefix + new if new is not None else "#REF!"
    a = _shift_part(parts[0], at, n, delete, False)
    b = _shift_part(parts[1], at, n, delete, True)
    if a is None or b is None:
        return "#REF!"
    ra, rb = (_row_of(a), _row_of(b))
    if ra is not None and rb is not None and rb < ra:
        return "#REF!"
    return prefix + a + ":" + b


def _row_of(part: str) -> int | None:
    m = _CELL.match(part) or _ROWS.match(part)
    return int(m.groups()[-1]) if m else None


def shift_formula(formula: str, sheet: str, own_sheet: bool, at: int, n: int, delete: bool) -> str:
    tok = Tokenizer(formula)
    changed = False
    for t in tok.items:
        if t.type == Token.OPERAND and t.subtype == Token.RANGE:
            new = shift_reference(t.value, sheet, own_sheet, at, n, delete)
            if new != t.value:
                t.value, changed = new, True
    return "=" + "".join(t.value for t in tok.items) if changed else formula


def _shift_formulas(wb, ws, at: int, n: int, delete: bool) -> None:
    for other in wb.worksheets:
        own = other is ws
        for row in other.iter_rows():
            for cell in row:
                v = cell.value
                if isinstance(v, str) and v.startswith("="):
                    cell.value = shift_formula(v, ws.title, own, at, n, delete)


def apply_ops(wb, ops: list) -> None:
    """Replay journal operations (0-based rows/columns) on the first worksheet of a workbook."""
    ws = wb.worksheets[0]
    for op in ops:
        kind = op[0]
        if kind == "set":
            _, row, col, value = op
            ws.cell(row + 1, col + 1).value = value
        elif kind in ("insert", "delete"):
            _, row, n = op
            _shift_formulas(wb, ws, row + 1, n, kind == "delete")
            (ws.insert_rows if kind == "insert" else ws.delete_rows)(row + 1, n)
        else:
            raise ValueError(f"unknown edit {kind!r}")


# ------------------------------------------------------------------- public
def pending_edits(copy) -> dict:
    """What copying back would do: number of edits, original path, problems to confirm."""
    j = read_journal(copy)
    if j is None:
        return {"n_edits": 0, "original": None, "problems": ["no edit journal for this copy"]}
    problems = []
    original = Path(j["original"])
    if not original.is_file():
        problems.append(f"the original no longer exists: {original}")
    elif file_sha256(original) != j["original_sha256"]:
        problems.append("the original was modified after this working copy was made (in Excel?): "
                        "copying back would replay the GUI edits on top of those changes")
    if not j.get("complete", True):
        problems.append("this working copy was made before the GUI recorded its edits: "
                        "only the edits saved since then can be copied back")
    lock = original.with_name("~$" + original.name)
    if lock.exists():
        problems.append(f"the original seems to be open in Excel ({lock.name} exists): close it first")
    return {"n_edits": len(j["ops"]), "original": original, "problems": problems}


def copy_back(copy, force: bool = False) -> CopyBackResult:
    """Replay the recorded edits of a working copy on its original (after a timestamped backup)."""
    j = read_journal(copy)
    if j is None:
        raise FileNotFoundError(f"no edit journal for {copy}")
    original = Path(j["original"])
    if not force and file_sha256(original) != j["original_sha256"]:
        raise OriginalChanged(str(original))
    ops = j["ops"]
    wb = openpyxl.load_workbook(original)                      # with the formulas
    apply_ops(wb, ops)
    wb.calculation.fullCalcOnLoad = True                       # recompute the formulas when opened
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = original.with_name(f"{original.stem}.backup-{stamp}{original.suffix}")
    shutil.copy2(original, backup)
    wb.save(original)
    warnings = []
    if any(isinstance(c.value, str) and c.value.startswith("=")
           for ws in wb.worksheets for row in ws.iter_rows() for c in row):
        warnings.append("open and save the original once in Excel or LibreOffice before using it directly with "
                        "the scripts: they read the stored results of the formulas, which openpyxl cannot compute")
    if any(isinstance(c.value, str) and "#REF!" in c.value
           for ws in wb.worksheets for row in ws.iter_rows() for c in row):
        warnings.append("some formulas referred to deleted rows and now contain #REF!")
    j["history"].append({"date": datetime.now().isoformat(timespec="seconds"), "n_edits": len(ops),
                         "backup": str(backup)})
    j["ops"] = []
    j["original_sha256"] = file_sha256(original)
    write_journal(copy, j)
    return CopyBackResult(original, backup, len(ops), warnings)
