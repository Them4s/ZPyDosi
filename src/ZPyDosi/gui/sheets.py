"""
Read and edit the ZPyDosi spreadsheets (experiment sheet, dosimeter sheet,
dosimeter-spectrum template, spectrometry calibration sheet).

The scripts find values by keyword in the first column (see
``ZPyDosi.Common.CsvSeeker``), never by cell address. This module follows the
same rules, so the GUI can edit any sheet laid out like the test sheets:

* a **case** (block) starts with a row whose first cell is the case name;
* a **key/value row** has the key in column A and the value in column B;
* a **keyed table** has its name in column A and its column headers in B, C, ...
  of the same row; its data rows have an empty column A and a non-empty column B;
* a **name table** (dosimeter sheet) has ``name`` in column A of the header row;
  its data rows carry the dosimeter name in column A.

The scripts read the sheets with ``openpyxl`` and ``data_only=True`` (cached
values of formulas), so the sheets are loaded and saved the same way: a formula
is replaced by its value in the saved copy. The GUI only ever saves copies.

Every change saved to a working copy (cell edits, inserted and deleted rows) is
also recorded in a journal next to it (``<copy>.edits.json``). ``writeback``
replays that journal on the original workbook, so the edits can be copied back
without losing the original formulas.
"""
from __future__ import annotations

import collections
import difflib
import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import openpyxl

_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*([eE][+-]?\d+)?|\.\d+([eE][+-]?\d+)?)$")


def cell_to_text(value) -> str:
    """Display a cell value the way the scripts read it (integral floats without ``.0``)."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def text_to_cell(text: str):
    """Convert text typed in the GUI back to a cell value.

    Empty text clears the cell. Plain numbers are stored as numbers, except
    those with a leading zero (``"007"``), which are kept as text.
    """
    text = text.strip()
    if text == "":
        return None
    if _NUMBER.match(text) and not re.match(r"^[+-]?0\d", text):
        try:
            if re.match(r"^[+-]?\d+$", text):
                return int(text)
            return float(text)
        except ValueError:
            pass
    return text


class Table:
    """A table read from a sheet: header names and rows of text."""

    def __init__(self, header: list[str], rows: list[list[str]]):
        self.header = header
        self.rows = rows

    def column(self, name: str) -> list[str]:
        i = self.header.index(name)
        return [r[i] if i < len(r) else "" for r in self.rows]

    def __repr__(self):
        return f"Table({self.header}, {len(self.rows)} rows)"


class Sheet:
    """First worksheet of an xlsx file, with keyword-based access (0-based row/col)."""

    def __init__(self, path):
        self.path = Path(path)
        self.workbook = openpyxl.load_workbook(self.path, data_only=True)
        self._ops: list[list] = []            # edits not saved yet (see record_edits)
        self.ws = self.workbook.worksheets[0]

    # -------------------------------------------------------------- raw cells
    @property
    def nrows(self) -> int:
        return self.ws.max_row

    @property
    def ncols(self) -> int:
        return min(200, self.ws.max_column)

    def get(self, row: int, col: int) -> str:
        return cell_to_text(self.ws.cell(row + 1, col + 1).value)

    def set(self, row: int, col: int, value) -> None:
        if isinstance(value, str):
            value = text_to_cell(value)
        elif hasattr(value, "item"):          # numpy scalar
            value = value.item()
        cell = self.ws.cell(row + 1, col + 1)
        if cell_to_text(cell.value).strip() == cell_to_text(value).strip():
            return                            # unchanged: keep the original value (and its type)
        cell.value = value
        self._ops.append(["set", row, col, value])

    def _insert_rows(self, row: int, n: int) -> None:
        """Insert n empty rows before row (0-based)."""
        if n > 0:
            self.ws.insert_rows(row + 1, n)
            self._ops.append(["insert", row, n])

    def _delete_rows(self, row: int, n: int) -> None:
        """Delete n rows starting at row (0-based)."""
        if n > 0:
            self.ws.delete_rows(row + 1, n)
            self._ops.append(["delete", row, n])

    def row_values(self, row: int) -> list[str]:
        vals = [self.get(row, c) for c in range(self.ncols)]
        while vals and vals[-1] == "":
            vals.pop()
        return vals

    def save(self, path=None, journal: bool = True) -> Path:
        """Save; the edits go to the journal of a working copy unless ``journal`` is False
        (GUI plumbing that must not be copied back to the original, e.g. a path to the workspace)."""
        path = Path(path) if path else self.path
        if not journal and any(op[0] != "set" for op in self._ops):
            raise ValueError("rows inserted or deleted: these edits must be journaled")
        self.workbook.save(path)
        if journal and path == self.path and self._ops:
            record_edits(path, self._ops)
        self._ops = []
        self.path = path
        return path

    # ---------------------------------------------------------------- search
    def find_row(self, key: str, start: int = 0, stop: int | None = None, col: int = 0) -> int | None:
        stop = self.nrows if stop is None else stop
        for r in range(start, stop):
            if self.get(r, col).strip() == key:
                return r
        return None

    def first_col(self, row: int) -> str:
        return self.get(row, 0).strip()

    def _is_table_data_row(self, row: int) -> bool:
        return row < self.nrows and self.first_col(row) == "" and self.get(row, 1).strip() != ""

    # ------------------------------------------------------------ key / value
    def get_value(self, key: str, start: int = 0, stop: int | None = None, col: int = 1) -> str | None:
        r = self.find_row(key, start, stop)
        return None if r is None else self.get(r, col)

    def set_value(self, key: str, value, start: int = 0, stop: int | None = None, col: int = 1) -> None:
        r = self.find_row(key, start, stop)
        if r is None:
            raise KeyError(f"'{key}' not found in {self.path.name}")
        self.set(r, col, value)

    # ----------------------------------------------------------- keyed tables
    def keyed_table_rows(self, header_row: int) -> list[int]:
        rows, r = [], header_row + 1
        while self._is_table_data_row(r):
            rows.append(r)
            r += 1
        return rows

    def read_keyed_table(self, key: str, start: int = 0, stop: int | None = None) -> Table | None:
        h = self.find_row(key, start, stop)
        if h is None:
            return None
        header = self.row_values(h)[1:]
        n = len(header)
        rows = []
        for r in self.keyed_table_rows(h):
            vals = [self.get(r, c) for c in range(1, n + 1)]
            rows.append(vals)
        return Table(header, rows)

    def write_keyed_table(self, key: str, table: Table, start: int = 0, stop: int | None = None) -> None:
        """Replace the data rows of a keyed table (rows are inserted or deleted as needed)."""
        h = self.find_row(key, start, stop)
        if h is None:
            raise KeyError(f"table '{key}' not found in {self.path.name}")
        old = self.keyed_table_rows(h)
        self._write_rows(old, table.rows, first_col=1, end=h + 1 + len(old))

    # ------------------------------------------------------------ name table
    def read_name_table(self) -> Table | None:
        """Dosimeter sheet table: header row starts with 'name'.

        Like the scripts (``deep=True``), every non-empty row below the header,
        down to the end of the sheet, is a data row.
        """
        h = self.find_row("name")
        if h is None:
            return None
        header = self.row_values(h)
        rows = []
        for r in range(h + 1, self.nrows):
            if self.first_col(r) != "":
                rows.append([self.get(r, c) for c in range(len(header))])
        return Table(header, rows)

    def write_name_table(self, table: Table) -> None:
        """Write the table rows over the data rows below the 'name' header, in place.

        Rows are matched in order; extra rows are appended at the end of the sheet,
        surplus rows are deleted. Unchanged cells (and their formulas) are kept.
        """
        h = self.find_row("name")
        if h is None:
            raise KeyError(f"'name' table not found in {self.path.name}")
        old = [r for r in range(h + 1, self.nrows) if self.first_col(r) != ""]
        self._write_rows(old, table.rows, first_col=0, end=(old[-1] + 1) if old else h + 1)

    # --------------------------------------------------------------- helpers
    def _write_rows(self, positions: list[int], rows: list[list], first_col: int, end: int) -> None:
        """Write table rows over the data rows at ``positions``, changing as little as possible.

        Old and new rows are compared like lines of text: unchanged rows are not
        touched, a new row is an inserted sheet row, a removed row a deleted sheet
        row, an edited row changes only its edited cells. Formulas of the original
        sheet then follow their rows when the edits are copied back (writeback).
        ``end``: where rows are added after the last data row.
        """
        width = max([len(r) for r in rows] + [0])

        def key(vals):
            vals = [cell_to_text(v).strip() if not isinstance(v, str) else v.strip() for v in vals]
            return tuple(vals + [""] * (width - len(vals)))

        old = [key([self.get(r, c) for c in range(first_col, first_col + width)]) for r in positions]
        new = [key(r) for r in rows]

        def write(r, vals):
            if first_col == 1:
                self.set(r, 0, None)
            for c, v in enumerate(vals):
                self.set(r, first_col + c, v)

        ops = difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes()
        for tag, i1, i2, j1, j2 in reversed(ops):           # from the bottom: positions above stay valid
            if tag == "equal":
                continue
            common = min(i2 - i1, j2 - j1)
            for k in range(common):
                write(positions[i1 + k], rows[j1 + k])
            if j2 - j1 > common:                              # rows to add, before old row i2
                at = positions[i2] if i2 < len(positions) else (positions[-1] + 1 if positions else end)
                self._insert_rows(at, j2 - j1 - common)
                for k in range(j2 - j1 - common):
                    write(at + k, rows[j1 + common + k])
            for k in reversed(range(i1 + common, i2)):        # rows to remove
                self._delete_rows(positions[k], 1)



# ============================================================ experiment sheet
class ExperimentSheet(Sheet):
    """Experiment sheet (``csv_data``): a global block ``data`` and one block per case."""

    GLOBAL_TABLES = ("hpge", "Gamma_spec_path", "XS_path", "monitors", "dim_barre")

    def cases(self) -> list[str]:
        """Case names: rows directly followed by a ``data_other`` row."""
        out = []
        for r in range(self.nrows - 1):
            if self.first_col(r) and self.first_col(r + 1) == "data_other":
                out.append(self.first_col(r))
        return out

    def block(self, case: str) -> tuple[int, int]:
        """Row range [start, stop) of a case block, up to the next case or the end."""
        start = self.find_row(case)
        if start is None:
            raise KeyError(f"case '{case}' not found in {self.path.name}")
        case_rows = [self.find_row(c) for c in self.cases()]
        later = [r for r in case_rows if r is not None and r > start]
        return start, (min(later) if later else self.nrows)

    def global_block(self) -> tuple[int, int]:
        start = self.find_row(self.global_name()) or 0
        case_rows = [self.find_row(c) for c in self.cases()]
        later = [r for r in case_rows if r is not None and r > start]
        return start, (min(later) if later else self.nrows)

    def global_name(self) -> str:
        cases = self.cases()
        if cases:
            other = self.get_value("data_other", *self.block(cases[0]))
            if other:
                return other
        return "data"

    def case_layout(self, case: str) -> tuple[list[str], list[str]]:
        """Split a case block into key/value keys and table names."""
        start, stop = self.block(case)
        keys, tables = [], []
        for r in range(start + 1, stop):
            k = self.first_col(r)
            if not k or k.startswith("#"):
                continue
            if self._is_table_data_row(r + 1):
                tables.append(k)
            else:
                keys.append(k)
        return keys, tables

    def case_values(self, case: str) -> dict[str, str]:
        start, stop = self.block(case)
        keys, _ = self.case_layout(case)
        return {k: self.get_value(k, start, stop) or "" for k in keys}

    def set_case_values(self, case: str, values: dict[str, str]) -> None:
        start, stop = self.block(case)
        for k, v in values.items():
            self.set_value(k, v, start, stop)

    def case_table(self, case: str, name: str) -> Table | None:
        return self.read_keyed_table(name, *self.block(case))

    def set_case_table(self, case: str, name: str, table: Table) -> None:
        self.write_keyed_table(name, table, *self.block(case))

    def global_table(self, name: str) -> Table | None:
        return self.read_keyed_table(name, *self.global_block())

    def set_global_table(self, name: str, table: Table) -> None:
        self.write_keyed_table(name, table, *self.global_block())

    def duplicate_case(self, case: str, new_case: str) -> None:
        """Copy a case block, under a new name, to the end of the sheet (start of a new experiment)."""
        if new_case in self.cases():
            raise KeyError(f"case '{new_case}' already exists")
        start, stop = self.block(case)
        while stop > start + 1 and not any(self.row_values(stop - 1)):
            stop -= 1                      # do not copy trailing empty rows
        dest = self.nrows + 1              # leave one empty row
        for i, r in enumerate(range(start, stop)):
            for c in range(self.ncols):
                v = self.ws.cell(r + 1, c + 1).value
                if v is not None:
                    self.ws.cell(dest + i + 1, c + 1).value = v
        self.set(dest, 0, new_case)

    def global_path(self, table: str, column: str) -> str:
        t = self.global_table(table)
        return t.column(column)[0] if t and t.rows else ""


# ============================================================= dosimeter sheet
class DosiSheet(Sheet):
    """Dosimeter sheet (``csv_dosi``): ``auto_abs_et_geom`` table and the ``name`` table."""

    def corrections(self) -> Table | None:
        return self.read_keyed_table("auto_abs_et_geom")

    def set_corrections(self, table: Table) -> None:
        self.write_keyed_table("auto_abs_et_geom", table)

    def dosimeters(self) -> Table | None:
        return self.read_name_table()

    def set_dosimeters(self, table: Table) -> None:
        self.write_name_table(table)


# ================================================== spectrometry: template
_MEASUREMENT = "MEASUREMENT"


class TemplateSheet(Sheet):
    """Dosimeter-spectrum template (``input_exemple.xlsx``) used by spectrum_counter11.py."""

    def measurement_row(self) -> int:
        for r in range(self.nrows):
            v = self.first_col(r)
            if v.startswith("#") and _MEASUREMENT in v:
                return r
        raise KeyError(f"no '#### MEASUREMENT' row in {self.path.name}")

    def measurement(self) -> tuple[str, str]:
        """(case name, spectrum path) of the measurement block."""
        m = self.measurement_row()
        return self.get(m + 1, 0), self.get_value("path_data", m + 1) or ""

    def set_measurement(self, case: str, spectrum_path: str) -> None:
        m = self.measurement_row()
        self.set(m + 1, 0, case)
        self.set_value("path_data", spectrum_path, m + 1)

    def detectors(self) -> list[str]:
        m = self.measurement_row()
        return [self.first_col(r)[len("nrj_calib_"):] for r in range(m, self.nrows)
                if self.first_col(r).startswith("nrj_calib_")]

    def detector_settings(self, det: str) -> dict[str, str]:
        m = self.measurement_row()
        r = self.find_row("nrj_calib_" + det, m)
        return {
            "path_bkg": self.get_value("path_bkg_" + det, m) or "",
            "nrj_formula": self.get(r, 1) if r is not None else "",
            "nrj_a": self.get(r, 2) if r is not None else "",
            "nrj_b": self.get(r, 3) if r is not None else "",
        }

    def set_energy_calibration(self, det: str, a: float, b: float) -> None:
        m = self.measurement_row()
        r = self.find_row("nrj_calib_" + det, m)
        if r is None:
            raise KeyError(f"no nrj_calib_{det} row in {self.path.name}")
        self.set(r, 1, "a*x+b")
        self.set(r, 2, a)
        self.set(r, 3, b)

    def set_background(self, det: str, path: str) -> None:
        self.set_value("path_bkg_" + det, path, self.measurement_row())

    def data_folder(self) -> str:
        return self.get_value("path_data") or ""


# =========================================== spectrometry: calibration sheet
class CalibSheet(Sheet):
    """Spectrometry calibration sheet (``meas_hpge_calib.xlsx``).

    Layout: a ``generic`` block (``path_data`` = isotope data folder, the tables
    ``tab_mat2iso``, ``tab_mat2peak`` and ``source_description``), then
    measurement cases (name, ``labo_ref``, ``path_bkg``, ``path_data``,
    ``nrj_calib``) and efficiency cases (name, ``fit_order``, ``sigma_cut [%]``,
    ``check_cascade``, ``eff_data`` table).
    """

    GENERIC = "generic"
    COUNT_KEYS = ("labo_ref", "path_bkg", "path_data", "nrj_calib")
    COUNT_FIELDS = ("labo_ref", "path_bkg", "path_data", "nrj_formula", "nrj_a", "nrj_b", "nrj_c")
    GENERIC_TABLES = ("source_description", "tab_mat2peak", "tab_mat2iso")

    # ------------------------------------------------------------- generic
    def _generic_start(self) -> int:
        r = self.find_row(self.GENERIC)
        return 0 if r is None else r

    def data_folder(self) -> str:
        return self.get_value("path_data", self._generic_start()) or ""

    def set_data_folder(self, path: str) -> None:
        self.set_value("path_data", path, self._generic_start())

    def generic_table(self, name: str) -> Table | None:
        return self.read_keyed_table(name, self._generic_start())

    def set_generic_table(self, name: str, table: Table) -> None:
        """Write a generic table, header included (columns can be added or removed)."""
        start = self._generic_start()
        h = self.find_row(name, start)
        if h is None:
            raise KeyError(f"table '{name}' not found in {self.path.name}")
        width = max([len(self.row_values(r)) for r in [h] + self.keyed_table_rows(h)] + [1])
        new_width = len(table.header) + 1
        for c, title in enumerate(table.header):
            self.set(h, c + 1, title)
        self.write_keyed_table(name, table, start)
        for r in [h] + self.keyed_table_rows(h):      # the table may have become narrower
            for c in range(new_width, width):
                self.set(r, c, None)

    def sources(self) -> list[str]:
        """Source names of the ``source_description`` table (certified activities)."""
        t = self.generic_table("source_description")
        return t.column("name") if t else []

    # --------------------------------------------------------------- cases
    def _cases_followed_by(self, key: str) -> list[str]:
        out = []
        for r in range(self.nrows - 1):
            name = self.first_col(r)
            if name and not name.startswith("#") and self.first_col(r + 1) == key:
                out.append(name)
        return out

    def counting_cases(self) -> list[str]:
        """Measurement cases (a name row followed by ``labo_ref``)."""
        return self._cases_followed_by("labo_ref")

    def efficiency_cases(self) -> list[str]:
        """Efficiency-calibration cases (a name row followed by ``fit_order``)."""
        return self._cases_followed_by("fit_order")

    def _case_row(self, case: str) -> int:
        r = self.find_row(case)
        if r is None:
            raise KeyError(f"case '{case}' not found in {self.path.name}")
        return r

    def _case_range(self, case: str) -> tuple[int, int]:
        r = self._case_row(case)
        return r, min(r + 1 + len(self.COUNT_KEYS) + 1, self.nrows)

    def _case_end(self, case: str) -> int:
        """Last row (inclusive) of a measurement or efficiency case."""
        start = self._case_row(case)
        if self.first_col(start + 1) == "fit_order":
            h = self.find_row("eff_data", start, min(start + 10, self.nrows))
            if h is not None:
                rows = self.keyed_table_rows(h)
                return rows[-1] if rows else h
        end = start
        for r in range(start + 1, min(start + 1 + len(self.COUNT_KEYS) + 1, self.nrows)):
            if self.first_col(r) in self.COUNT_KEYS:
                end = r
        return end

    def counting_case(self, case: str) -> dict[str, str]:
        start, stop = self._case_range(case)
        out = {k: self.get_value(k, start, stop) or "" for k in ("labo_ref", "path_bkg", "path_data")}
        r = self.find_row("nrj_calib", start, stop)
        for col, k in ((1, "nrj_formula"), (2, "nrj_a"), (3, "nrj_b"), (4, "nrj_c")):
            out[k] = self.get(r, col) if r is not None else ""
        return out

    def set_counting_case(self, case: str, values: dict[str, str]) -> None:
        start, stop = self._case_range(case)
        for k in ("labo_ref", "path_bkg", "path_data"):
            if k in values:
                self.set_value(k, values[k], start, stop)
        r = self.find_row("nrj_calib", start, stop)
        if r is not None:
            for col, k in ((1, "nrj_formula"), (2, "nrj_a"), (3, "nrj_b"), (4, "nrj_c")):
                if k in values:
                    self.set(r, col, values[k])

    def _check_new_name(self, case: str) -> None:
        if not case or case.startswith("#") or " " in case:
            raise ValueError(f"invalid case name '{case}' (no spaces, must not start with #)")
        if self.find_row(case) is not None:
            raise KeyError(f"'{case}' already exists in {self.path.name}")

    def _append_rows(self, rows: list[list]) -> None:
        r = self.nrows + 1   # leave one empty row
        for i, vals in enumerate(rows):
            for c, v in enumerate(vals):
                self.set(r + i, c, v)

    def add_counting_case(self, case: str, values: dict[str, str]) -> None:
        """Append a new measurement case at the end of the sheet."""
        self._check_new_name(case)
        nrj = ["nrj_calib", values.get("nrj_formula", "a*x+b"), values.get("nrj_a", ""), values.get("nrj_b", "")]
        if values.get("nrj_c", ""):
            nrj.append(values["nrj_c"])
        self._append_rows([
            [case],
            ["labo_ref", values.get("labo_ref", "nndc")],
            ["path_bkg", values.get("path_bkg", "")],
            ["path_data", values.get("path_data", "")],
            nrj,
        ])

    def set_energy_calibration(self, case: str, a: float, b: float) -> None:
        self.set_counting_case(case, {"nrj_formula": "a*x+b", "nrj_a": a, "nrj_b": b, "nrj_c": None})

    def efficiency_case(self, case: str) -> dict:
        """Settings of an efficiency-calibration case (fit_order, sigma_cut, check_cascade, sources)."""
        start = self._case_row(case)
        stop = min(start + 8, self.nrows)
        t = self.read_keyed_table("eff_data", start)
        return {
            "fit_order": self.get_value("fit_order", start, stop) or "7",
            "sigma_cut": self.get_value("sigma_cut [%]", start, stop) or "1",
            "check_cascade": (self.get_value("check_cascade", start, stop) or "").lower() in ("true", "yes", "y", "t", "1"),
            "sources": t.column("path_list") if t else [],
        }

    def set_efficiency_case(self, case: str, values: dict) -> None:
        start = self._case_row(case)
        stop = min(start + 8, self.nrows)
        for key, k in (("fit_order", "fit_order"), ("sigma_cut [%]", "sigma_cut")):
            if k in values:
                self.set_value(key, str(values[k]), start, stop)
        if "check_cascade" in values:
            self.set_value("check_cascade", "True" if values["check_cascade"] else "False", start, stop)
        if "sources" in values:
            self.write_keyed_table("eff_data", Table(["path_list"], [[s] for s in values["sources"] if s]), start)

    def add_efficiency_case(self, case: str, values: dict) -> None:
        self._check_new_name(case)
        self._append_rows([
            [case],
            ["fit_order", int(values.get("fit_order", 7))],
            ["sigma_cut [%]", float(values.get("sigma_cut", 1))],
            ["check_cascade", "True" if values.get("check_cascade", True) else "False"],
            ["eff_data", "path_list"],
        ] + [["", s] for s in values.get("sources", []) if s])

    def rename_case(self, case: str, new: str) -> None:
        r = self._case_row(case)
        self._check_new_name(new)
        self.set(r, 0, new)

    def delete_case(self, case: str) -> None:
        """Remove the rows of a measurement or efficiency case (comment rows above it are kept)."""
        start, end = self._case_row(case), self._case_end(case)
        self._delete_rows(start, end - start + 1)

    # ---------------------------------------------------------------- checks
    def duplicates(self) -> list[str]:
        """Repeated names the scripts would silently ignore (they read the first one) or count twice."""
        out = []
        for name, n in collections.Counter(self.counting_cases() + self.efficiency_cases()).items():
            if n > 1:
                out.append(f"case '{name}' is defined {n} times: the scripts use the first one")
        for name, n in collections.Counter(s for s in self.sources() if s).items():
            if n > 1:
                out.append(f"source '{name}' is listed {n} times in source_description: the scripts use the first one")
        for table in ("tab_mat2peak", "tab_mat2iso"):
            t = self.generic_table(table)
            for name, n in collections.Counter(h for h in (t.header if t else []) if h).items():
                if n > 1:
                    out.append(f"material '{name}' is a column {n} times in {table}: the scripts use the first one")
        for case in self.efficiency_cases():
            for name, n in collections.Counter(self.efficiency_case(case)["sources"]).items():
                if n > 1:
                    out.append(f"'{name}' is listed {n} times in the efficiency fit '{case}': its points count {n} times")
        return out

    @staticmethod
    def source_name(path_data: str) -> str:
        """Source name the counter derives from the spectrum name (fields after date, time, detector, position)."""
        return "_".join(path_data.split("/")[-1].split("_")[8:]).replace(".TKA", "")

    @staticmethod
    def source_material(name: str) -> str:
        return name.replace("_", "-").split("-")[0]

    def check_counting_case(self, case: str, resolve) -> list[tuple[str, str]]:
        """What spectrum_counter11.py needs for this case: list of (level, message), level 'bad' or 'warn'.

        ``resolve`` turns a path of the sheet into a Path (relative paths start from the workspace).
        """
        v = self.counting_case(case)
        out = []
        data = v["path_data"].strip()
        if not data:
            out.append(("bad", "path_data (spectrum) is empty"))
        elif not resolve(data).is_file():
            out.append(("bad", f"spectrum not found: {data}"))
        bkg = v["path_bkg"].strip()
        if bkg and not resolve(bkg).is_file():
            out.append(("bad", f"background not found: {bkg}"))
        if not (v["nrj_a"] and v["nrj_b"]):
            out.append(("bad", "nrj_calib has no coefficients (run A1)"))
        name = self.source_name(data)
        if data and len(Path(data).name.split("_")) < 9:
            out.append(("bad", "spectrum name is not YYYY_MM_DD_hh_mm_ss_<HPGe>_<pos>_<source>.TKA"))
        elif data and name not in self.sources():
            out.append(("warn", f"'{name}' is not in source_description: counts only, no efficiency"))
        mat = self.source_material(name)
        peaks = self.generic_table("tab_mat2peak")
        if data and (peaks is None or mat not in peaks.header):
            out.append(("bad", f"material '{mat}' is not a column of tab_mat2peak"))
        elif data:
            key = peaks.column(mat)[0] if peaks.rows else ""
            windows = f"{self.data_folder()}/spectrum_plot_out_{key}_{v['labo_ref'].strip()}"
            if not resolve(windows).is_file():
                out.append(("bad", f"integration windows not found: {windows} (run A2)"))
        return out


# ============================================== efficiency case (CSV, by GUI)
def write_efficiency_case_csv(path, case: str, sources: list[str], fit_order: int = 7,
                              sigma_cut: float = 1.0, check_cascade: bool = True) -> Path:
    """Write an efficiency-calibration case read by spectrum_calib2.py.

    Every line ends with ';': otherwise the last value keeps its line break
    and e.g. ``True`` is read as false by the scripts.
    """
    lines = [
        f"{case};;",
        f"fit_order;{int(fit_order)};",
        f"sigma_cut [%];{sigma_cut:g};",
        f"check_cascade;{'True' if check_cascade else 'False'};",
        "eff_data;path_list;",
    ] + [f";{s};" for s in sources]
    path = Path(path)
    path.write_text("\n".join(lines) + "\n")
    return path


def make_working_copy(original, folder, overwrite: bool = False) -> Path:
    """Copy a sheet into the workspace ``sheets/`` folder (originals are never edited).

    A new copy starts an empty edit journal. A copy made before the journals
    existed gets one marked incomplete: its earlier edits cannot be copied back.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / Path(original).name
    if Path(original).resolve() == dest.resolve():
        return dest
    if overwrite or not dest.exists():
        shutil.copyfile(original, dest)
        start_journal(dest, original, complete=True)
    elif read_journal(dest) is None:
        start_journal(dest, original, complete=False)
    return dest


# ===================================================================== journal
JOURNAL_SUFFIX = ".edits.json"


def journal_path(copy) -> Path:
    copy = Path(copy)
    return copy.with_name(copy.name + JOURNAL_SUFFIX)


def file_sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def start_journal(copy, original, complete: bool = True) -> None:
    data = {"original": str(Path(original).resolve()), "original_sha256": file_sha256(original),
            "created": datetime.now().isoformat(timespec="seconds"), "complete": complete,
            "ops": [], "history": []}
    journal_path(copy).write_text(json.dumps(data, indent=1))


def read_journal(copy) -> dict | None:
    try:
        return json.loads(journal_path(copy).read_text())
    except (OSError, ValueError):
        return None


def write_journal(copy, data: dict) -> None:
    journal_path(copy).write_text(json.dumps(data, indent=1))


def record_edits(copy, ops: list) -> None:
    """Append saved edits to the journal of a working copy (no journal: not a working copy, nothing to do)."""
    data = read_journal(copy)
    if data is None:
        return
    data["ops"].extend(ops)
    write_journal(copy, data)
