"""
Simulation sheet: the simulation results needed by walkthrough B, in a layout that does not depend on the
Monte-Carlo code that produced them.

An experiment case normally points at a Serpent output (``sss_path``: prefix of the Serpent files,
``sss_path_nduc``: prefix of the random nuclear-data runs). Both keys can instead point at a simulation sheet,
an ``.xlsx`` workbook with these worksheets (row 1 is the header, data start on row 2):

``info``            key | value | meaning. Keys: ``code``, ``power_per_source_neutron``,
                    ``power_per_source_neutron_sig``, ``keff``, ``keff_sig``, ``notes``.
``reaction_rates``  dosimeter | iso | mt | rr | rr_sig. One row per simulated dosimeter (used by B4).
``spectra``         E_low [MeV] | E_high [MeV] | <dosimeter> | <dosimeter> sig | ... One row per energy group:
                    the flux of each dosimeter integrated over the group (used by B2, nducup14).
``samples_<pos>``   E_low [MeV] | E_high [MeV] | stat_rel_sig | sample_1 | sample_2 | ... One worksheet per
                    position: the group fluxes of each random nuclear-data simulation (used by B3,
                    nducup_nuis4). Column ``sample_k`` must be the same simulation in every worksheet.

Normalisation (the one of ZPyDosi's Serpent post-processing): everything is per source neutron;
rr = N x sum_g sigma_g phi_g, with N the atomic density of the target isotope in at/(barn.cm),
sigma_g in barn and phi_g the group flux; power_per_source_neutron is the power released per source
neutron (J), so that C = rr x P_reactor / power_per_source_neutron. Uncertainties are absolute (1 sigma).

Only the parts a script needs are read, and only the worksheets that exist: a sheet with reaction rates and
no spectra is enough for B4, for instance.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SUFFIXES = (".xlsx", ".xlsm")
INFO_KEYS = {
    "code": "Monte-Carlo code and version, nuclear data library (free text)",
    "power_per_source_neutron": "power released per source neutron [J] (Serpent: TOT_POWER)",
    "power_per_source_neutron_sig": "its absolute uncertainty (1 sigma)",
    "keff": "multiplication factor (optional, information)",
    "keff_sig": "its absolute uncertainty",
    "notes": "free text",
}
RATE_HEADER = ["dosimeter", "iso", "mt", "rr", "rr_sig"]
GRID_HEADER = ["E_low [MeV]", "E_high [MeV]"]
SAMPLE_PREFIX = "samples_"
README = [
    "ZPyDosi simulation sheet",
    "",
    ("Simulation results in a code-independent layout. Point sss_path (and sss_path_nduc) of an experiment case at "
    "this file instead of a Serpent output."),
    "",
    "info: power per source neutron and keff.",
    ("reaction_rates: one row per dosimeter: name as in the dosimeters table, iso (ZAI, e.g. 491150) and mt "
    "(e.g. 11004) as in the dosimeters table, rr and its absolute uncertainty rr_sig (used by B4, irrad2hpge)."),
    ("spectra: one row per energy group (E_low, E_high in MeV); for each dosimeter a column '<name>' with the flux "
    "integrated over the group and a column '<name> sig' (used by B2, nducup14)."),
    ("samples_<position>: one worksheet per position, one column per random nuclear-data simulation (sample_1, "
    "sample_2, ...): group fluxes, same groups in every worksheet (used by B3, nducup_nuis4). sample_k must be "
    "the same simulation in every worksheet. stat_rel_sig (optional) is the mean relative statistical "
    "uncertainty of one simulation (shown on the B3 figure only)."),
    "",
    ("Normalisation: per source neutron. rr = N x sum_g sigma_g x phi_g with N in at/(barn.cm) and sigma in barn; "
    "power_per_source_neutron in J, so that C = rr x P_reactor / power_per_source_neutron."),
    "Uncertainties are absolute, 1 sigma.",
    "",
    ("Positions: sss_path_nduc = '<this file>' uses every samples_ worksheet; '<this file> a/b/c' only those. "
    "Each dosimeter uses the worksheet named after its pos_barre (_3 and _5 are read as _1)."),
]


class SimSheetError(ValueError):
    """A simulation sheet is missing or does not have the expected content."""


def is_sim_sheet(path) -> bool:
    return str(path).lower().endswith(SUFFIXES)


def sim_key(path: str) -> str:
    """Text used in the B-step hash keys: the path, plus a digest of the content for a simulation sheet,
    so that editing the sheet makes the scripts recompute their outputs."""
    if is_sim_sheet(path) and Path(path).is_file():
        h = hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]
        return f"{path}@{h}"
    return path


# =================================================================== data model
@dataclass
class SampleSet:
    values: np.ndarray                      # (n_samples, n_groups)
    stat_rel_sig: np.ndarray | None = None  # (n_groups,)


@dataclass
class SimData:
    info: dict = field(default_factory=lambda: {k: "" for k in INFO_KEYS})
    rates: list = field(default_factory=list)             # rows: [dosimeter, iso, mt, rr, rr_sig] (str or float)
    spectra_grid: np.ndarray | None = None                # group boundaries, ascending, n_groups + 1
    spectra: dict = field(default_factory=dict)           # name -> (values, sig) arrays of n_groups
    samples_grid: np.ndarray | None = None
    samples: dict = field(default_factory=dict)           # position -> SampleSet

    # ------------------------------------------------------------ helpers
    def info_float(self, key: str, default=None):
        v = str(self.info.get(key, "")).strip()
        if v == "":
            if default is None:
                raise SimSheetError(f"info: '{key}' is empty")
            return default
        try:
            return float(v.replace(",", "."))
        except ValueError:
            raise SimSheetError(f"info: '{key}' is not a number: {v!r}") from None

    def rate_row(self, name: str):
        """Row of the reaction_rates table for a dosimeter, or None."""
        for row in self.rates:
            if str(row[0]).strip() == name:
                return row
        short = _short_name(name)
        for row in self.rates:
            if _short_name(str(row[0]).strip()) == short:
                return row
        return None

    def spectrum(self, name: str):
        if name in self.spectra:
            return self.spectra[name]
        short = _short_name(name)
        for k, v in self.spectra.items():
            if _short_name(k) == short:
                return v
        return None

    def n_samples(self) -> int:
        return min((s.values.shape[0] for s in self.samples.values()), default=0)


def _short_name(name: str) -> str:
    """Same name shortening as the Serpent reader of DataIrrad (second field cut to 3 characters)."""
    sp = name.split("-")
    if len(sp) > 1 and len(sp[1]) > 3:
        sp[1] = sp[1][:3]
    return "-".join(sp)


# ===================================================================== numbers
_FORTRAN_EXP = re.compile(r"(?<=[0-9.])[dD](?=[+-]?[0-9])")


def to_float(text) -> float:
    """Number from a cell or a pasted token: accepts a decimal comma and Fortran exponents (1.0D-05)."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text)
    s = str(text).strip().replace("−", "-")
    s = _FORTRAN_EXP.sub("e", s)
    if "," in s and "." not in s:
        s = s.replace(",", ".")
    return float(s)


def parse_table_text(text: str) -> tuple[list[list[float]], int]:
    """Numbers pasted from a spreadsheet or a text output: rows by line, cells separated by tabs, semicolons,
    commas or spaces. Returns the numeric rows and the number of lines skipped (headers, comments)."""
    lines = [ln for ln in text.replace("\r", "\n").split("\n") if ln.strip()]
    if not lines:
        return [], 0
    if any("\t" in ln for ln in lines):
        split = lambda ln: [c for c in ln.split("\t")]  # noqa: E731
    elif any(";" in ln for ln in lines):
        split = lambda ln: ln.split(";")  # noqa: E731
    elif all("," in ln and " " not in ln.strip() for ln in lines if any(ch.isdigit() for ch in ln)):
        split = lambda ln: ln.split(",")  # noqa: E731
    else:
        split = lambda ln: ln.replace(",", " ").split() if "." in ln else ln.split()  # noqa: E731
    rows, skipped = [], 0
    for ln in lines:
        cells = [c.strip() for c in split(ln)]
        while cells and cells[-1] == "":
            cells.pop()
        try:
            rows.append([to_float(c) if c != "" else math.nan for c in cells])
        except ValueError:
            skipped += 1
    return rows, skipped


def columns(rows: list[list[float]]) -> list[np.ndarray]:
    """Columns of pasted rows (rows of different lengths are padded with NaN)."""
    if not rows:
        return []
    n = max(len(r) for r in rows)
    a = np.full((len(rows), n), np.nan)
    for i, r in enumerate(rows):
        a[i, :len(r)] = r
    return [a[:, j] for j in range(n)]


def grid_from_columns(cols: list[np.ndarray]) -> np.ndarray:
    """Group boundaries from pasted columns: one column of n+1 boundaries, or two columns E_low, E_high."""
    cols = [c[~np.isnan(c)] for c in cols]
    if len(cols) == 1:
        g = cols[0]
    elif len(cols) >= 2:
        lo, hi = cols[0], cols[1]
        if len(lo) != len(hi):
            raise SimSheetError("energy grid: the two columns do not have the same length")
        check_contiguous(lo, hi)
        g = np.append(lo, hi[-1]) if lo[0] <= lo[-1] else np.append(hi[0], lo)
    else:
        raise SimSheetError("energy grid: nothing to read")
    return normalise_grid(g)[0]


def normalise_grid(g) -> tuple[np.ndarray, bool]:
    """Ascending boundaries; also returns True if the input was descending (values must then be reversed)."""
    g = np.asarray(g, dtype=float)
    if len(g) < 2:
        raise SimSheetError("energy grid: at least two boundaries are needed")
    rev = g[0] > g[-1]
    if rev:
        g = g[::-1]
    if np.any(np.diff(g) <= 0):
        raise SimSheetError("energy grid: the boundaries must be strictly increasing (or decreasing)")
    if g[0] <= 0:
        raise SimSheetError("energy grid: the energies must be > 0 (lethargy)")
    return g, bool(rev)


def check_contiguous(lo, hi) -> None:
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    if len(lo) > 1:
        a, b = (hi[:-1], lo[1:]) if lo[0] < lo[-1] else (lo[:-1], hi[1:])
        if np.any(np.abs(a - b) > 1e-6 * np.maximum(np.abs(a), np.abs(b))):
            raise SimSheetError("energy grid: E_high of a group must equal E_low of the next one")


def lethargy_widths(grid) -> np.ndarray:
    g = np.asarray(grid, float)
    return np.log(g[1:]) - np.log(g[:-1])


def to_group_values(values, grid, kind: str = "group") -> np.ndarray:
    """Convert pasted values to group-integrated values. kind: 'group' (already integrated over the group),
    'lethargy' (per unit lethargy) or 'mev' (per MeV)."""
    v = np.asarray(values, float)
    if kind == "lethargy":
        return v * lethargy_widths(grid)
    if kind == "mev":
        g = np.asarray(grid, float)
        return v * (g[1:] - g[:-1])
    return v


def aggregate(grid, values, sig=None, order: int = 0):
    """Merge groups 2**order by 2**order (sum; uncertainties in quadrature). values: (..., n_groups)."""
    if not order:
        return np.asarray(grid), np.asarray(values), (None if sig is None else np.asarray(sig))
    k = 2 ** int(order)
    v = np.asarray(values, float)
    n = v.shape[-1]
    if n % k:
        raise SimSheetError(f"gr_order={order}: the {n} energy groups cannot be merged {k} by {k}")
    g = np.asarray(grid, float)[::k]
    v = v.reshape(v.shape[:-1] + (n // k, k)).sum(-1)
    if sig is not None:
        s = np.asarray(sig, float)
        sig = np.sqrt((s.reshape(s.shape[:-1] + (n // k, k)) ** 2).sum(-1))
    return g, v, sig


# =================================================================== reading
def _open(path, read_only=True):
    import openpyxl
    p = Path(path)
    if not p.is_file():
        raise SimSheetError(f"simulation sheet not found: {p.resolve()}")
    try:
        return openpyxl.load_workbook(p, read_only=read_only, data_only=True)
    except Exception as exc:
        raise SimSheetError(f"cannot read the simulation sheet {p}: {exc}") from None


def _rows(ws):
    for row in ws.iter_rows(values_only=True):
        row = list(row)
        while row and (row[-1] is None or str(row[-1]).strip() == ""):
            row.pop()
        yield row


def _grid_table(ws, what: str):
    """Header and float matrix of a worksheet whose two first columns are E_low, E_high."""
    rows = list(_rows(ws))
    if not rows:
        return [], None, np.zeros((0, 0))
    header = [("" if h is None else str(h).strip()) for h in rows[0]]
    data = [r for r in rows[1:] if r and any(c is not None and str(c).strip() != "" for c in r)]
    if not data:
        return header, None, np.zeros((0, max(0, len(header) - 2)))
    ncol = len(header)
    a = np.full((len(data), ncol), np.nan)
    for i, r in enumerate(data):
        for j, c in enumerate(r[:ncol]):
            if c is None or str(c).strip() == "":
                continue
            try:
                a[i, j] = to_float(c)
            except ValueError:
                raise SimSheetError(f"{what}: row {i + 2}, column {j + 1} is not a number: {c!r}") from None
    if np.isnan(a[:, :2]).any():
        raise SimSheetError(f"{what}: E_low / E_high missing in some rows")
    lo, hi = a[:, 0], a[:, 1]
    check_contiguous(lo, hi)
    rev = lo[0] > lo[-1]
    if rev:
        a = a[::-1]
        lo, hi = a[:, 0], a[:, 1]
    grid, _ = normalise_grid(np.append(lo, hi[-1]))
    return header, grid, a[:, 2:]


def read_sim_sheet(path, parts=("info", "rates", "spectra", "samples"), positions=None) -> SimData:
    """Read a simulation sheet. parts: which worksheets to read; positions: only these samples_ worksheets."""
    wb = _open(path)
    d = SimData()
    try:
        names = wb.sheetnames
        if "info" in parts and "info" in names:
            for r in list(_rows(wb["info"]))[1:]:
                if r and r[0] is not None and str(r[0]).strip():
                    d.info[str(r[0]).strip()] = "" if len(r) < 2 or r[1] is None else str(r[1]).strip()
        if "rates" in parts and "reaction_rates" in names:
            for r in list(_rows(wb["reaction_rates"]))[1:]:
                if r and r[0] is not None and str(r[0]).strip():
                    r = list(r) + [None] * (5 - len(r))
                    d.rates.append([str(r[0]).strip(), _code(r[1]), _code(r[2]),
                                    "" if r[3] is None else r[3], "" if r[4] is None else r[4]])
        if "spectra" in parts and "spectra" in names:
            header, grid, a = _grid_table(wb["spectra"], "spectra")
            d.spectra_grid = grid
            cols = header[2:]
            for j, h in enumerate(cols):
                if not h or h.endswith(" sig"):
                    continue
                v = a[:, j]
                js = cols.index(h + " sig") if (h + " sig") in cols else None
                s = a[:, js] if js is not None else np.zeros_like(v)
                d.spectra[h] = (np.nan_to_num(v), np.nan_to_num(s))
        if "samples" in parts:
            for name in names:
                if not name.startswith(SAMPLE_PREFIX):
                    continue
                pos = name[len(SAMPLE_PREFIX):]
                if positions is not None and pos not in positions:
                    continue
                header, grid, a = _grid_table(wb[name], name)
                if grid is None:
                    continue
                if d.samples_grid is None:
                    d.samples_grid = grid
                elif len(grid) != len(d.samples_grid) or not np.allclose(grid, d.samples_grid, rtol=1e-6):
                    raise SimSheetError(f"{name}: not the same energy groups as the other samples_ worksheets")
                cols = header[2:]
                stat = None
                if "stat_rel_sig" in cols:
                    stat = np.nan_to_num(a[:, cols.index("stat_rel_sig")])
                idx = [j for j, h in enumerate(cols) if h != "stat_rel_sig" and h != ""]
                vals = a[:, idx].T
                if np.isnan(vals).any():
                    raise SimSheetError(f"{name}: empty cells in the sample columns")
                d.samples[pos] = SampleSet(vals, stat)
    finally:
        wb.close()
    return d


def sample_positions(path) -> list[str]:
    """Positions (samples_ worksheets) of a simulation sheet, in workbook order."""
    wb = _open(path)
    try:
        return [n[len(SAMPLE_PREFIX):] for n in wb.sheetnames if n.startswith(SAMPLE_PREFIX)]
    finally:
        wb.close()


def samples_for_positions(path_positions, group_order: int = 0):
    """Samples of several (path, [positions]) blocks, concatenated position after position, as nducup_nuis4
    expects them. Returns (ll_v: n_samples x n_total, l_srel: n_total, grid)."""
    blocks_v, blocks_s, grid, n = [], [], None, None
    for path, positions in path_positions:
        d = read_sim_sheet(path, parts=("samples",), positions=set(positions))
        for pos in positions:
            if pos not in d.samples:
                raise SimSheetError(f"{path}: no worksheet {SAMPLE_PREFIX}{pos} "
                                    f"(positions available: {', '.join(d.samples) or 'none'})")
            s = d.samples[pos]
            mean = s.values.mean(axis=0)
            stat = s.stat_rel_sig if s.stat_rel_sig is not None else np.zeros(s.values.shape[1])
            g, v, sig = aggregate(d.samples_grid, s.values, stat * mean, group_order)
            with np.errstate(divide="ignore", invalid="ignore"):
                srel = np.nan_to_num(sig / v.mean(axis=0))
            if grid is None:
                grid = g
            elif len(g) != len(grid) or not np.allclose(g, grid, rtol=1e-6):
                raise SimSheetError(f"{path}: the samples do not use the same energy groups in every sheet")
            if n is None:
                n = v.shape[0]
            elif v.shape[0] != n:
                raise SimSheetError(f"{path} {SAMPLE_PREFIX}{pos}: {v.shape[0]} samples, other positions have {n}")
            blocks_v.append(v)
            blocks_s.append(srel)
    if n is None or n < 2:
        raise SimSheetError("at least two random samples are needed")
    return np.concatenate(blocks_v, axis=1), np.concatenate(blocks_s), grid


# =================================================================== writing
def write_sim_sheet(path, d: SimData) -> Path:
    """Write a simulation sheet (all worksheets are rewritten)."""
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    bold = Font(bold=True)
    ws = wb.active
    ws.title = "README"
    for line in README:
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 150

    ws = wb.create_sheet("info")
    ws.append(["key", "value", "meaning"])
    keys = list(INFO_KEYS) + [k for k in d.info if k not in INFO_KEYS]
    for k in keys:
        ws.append([k, _cell(d.info.get(k, "")), INFO_KEYS.get(k, "")])
    ws.column_dimensions["A"].width = 32
    ws.column_dimensions["B"].width = 28
    ws.column_dimensions["C"].width = 70

    ws = wb.create_sheet("reaction_rates")
    ws.append(RATE_HEADER)
    for r in d.rates:
        r = (list(r) + [""] * 5)[:5]
        ws.append([str(r[0]), _code(r[1]), _code(r[2]), _cell(r[3]), _cell(r[4])])
    ws.column_dimensions["A"].width = 26

    if d.spectra_grid is not None or d.spectra:
        ws = wb.create_sheet("spectra")
        names = list(d.spectra)
        ws.append(GRID_HEADER + sum(([n, n + " sig"] for n in names), []))
        g = d.spectra_grid
        n = 0 if g is None else len(g) - 1
        for i in range(n):
            row = [float(g[i]), float(g[i + 1])]
            for name in names:
                v, s = d.spectra[name]
                row += [float(v[i]), float(s[i])]
            ws.append(row)

    for pos, s in d.samples.items():
        ws = wb.create_sheet(SAMPLE_PREFIX + pos)
        ns = s.values.shape[0]
        ws.append(GRID_HEADER + ["stat_rel_sig"] + [f"sample_{k + 1}" for k in range(ns)])
        g = d.samples_grid
        for i in range(len(g) - 1):
            stat = "" if s.stat_rel_sig is None else float(s.stat_rel_sig[i])
            ws.append([float(g[i]), float(g[i + 1]), stat] + [float(x) for x in s.values[:, i]])
    for w in wb.worksheets[1:]:
        for c in w[1]:
            c.font = bold
        w.freeze_panes = "A2"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def _code(v) -> str:
    """iso / mt identifiers are kept as text (491150, 11004, 102)."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    s = str(v).strip()
    return s[:-2] if s.endswith(".0") and s[:-2].isdigit() else s


def _cell(v):
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, str):
        t = v.strip()
        if t and re.fullmatch(r"[-+]?(\d+[.,]?\d*|[.,]\d+)([eEdD][-+]?\d+)?", t):
            return to_float(t)
        return t
    return v


# ================================================================ checks
def check_against_case(d: SimData, dosimeters: list[tuple[str, str, str, str]], need=("rates",)) -> list[tuple[str, str]]:
    """Problems of a simulation sheet for the dosimeters of a case.
    dosimeters: (name, iso, mt, position). need: 'rates', 'spectra', 'samples'.
    Returns (level, message) with level 'ok', 'warn' or 'bad'."""
    out = []
    if "rates" in need:
        for key in ("power_per_source_neutron", "power_per_source_neutron_sig"):
            try:
                v = d.info_float(key)
                if key == "power_per_source_neutron" and v <= 0:
                    out.append(("bad", f"info: {key} must be > 0"))
            except SimSheetError as exc:
                out.append(("bad", str(exc)))
        missing = []
        for name, iso, mt, _pos in dosimeters:
            row = d.rate_row(name)
            if row is None:
                missing.append(name)
                continue
            for j, label in ((3, "rr"), (4, "rr_sig")):
                try:
                    to_float(row[j])
                except (ValueError, TypeError):
                    out.append(("bad", f"reaction_rates: {label} of {name} is not a number"))
            for j, label, want in ((1, "iso", iso), (2, "mt", mt)):
                have = _code(row[j])
                if have and want and have != _code(want):
                    out.append(("bad", f"reaction_rates: {label} of {name} is {have}, the dosimeters table says {want}"))
        if missing:
            out.append(("bad", "reaction_rates: no row for " + ", ".join(missing)))
        elif dosimeters:
            out.append(("ok", f"reaction rates: the {len(dosimeters)} dosimeter(s) of the case are present"))
    if "spectra" in need:
        if d.spectra_grid is None:
            out.append(("warn", "spectra: no energy grid (needed by B2)"))
        else:
            missing = [n for n, *_ in dosimeters if d.spectrum(n) is None]
            if missing:
                out.append(("warn", "spectra: no spectrum for " + ", ".join(missing) + " (needed by B2)"))
            else:
                out.append(("ok", (f"spectra: {len(d.spectra_grid) - 1} groups, "
                                  f"{d.spectra_grid[0]:.3g}–{d.spectra_grid[-1]:.3g} MeV")))
    if "samples" in need:
        if not d.samples:
            out.append(("warn", "random samples: none (needed by B3)"))
        else:
            pos_needed = sorted({big_pos(p) for *_x, p in dosimeters})
            missing = [p for p in pos_needed if p not in d.samples]
            counts = {s.values.shape[0] for s in d.samples.values()}
            if missing:
                out.append(("warn", "random samples: no worksheet for position(s) " + ", ".join(missing)))
            if len(counts) > 1:
                out.append(("bad", "random samples: the positions do not have the same number of samples"))
            if not missing and len(counts) == 1:
                out.append(("ok", (f"random samples: {counts.pop()} samples × {len(d.samples)} position(s), "
                                  f"{len(d.samples_grid) - 1} groups")))
    return out


def big_pos(pos: str) -> str:
    """Position worksheet used by a dosimeter (nducup_nuis4 Big_dosi=True: _3 and _5 read as _1)."""
    return str(pos).replace("_3", "_1").replace("_5", "_1")


# ====================================================== import from Serpent
def _uniform_grid(n: int) -> np.ndarray:
    e1, e2 = 1e-10, 20.0
    return 10 ** (((np.log10(e2) - np.log10(e1)) * np.array(range(n + 1)) * 1.0 / n) + np.log10(e1))


def _serpent_detectors(input_file) -> list[tuple[str, str, str]]:
    lines = Path(input_file).read_text(errors="replace").splitlines()
    i = next((k for k, ln in enumerate(lines) if "mat_matrix_rr" in ln and not ln.strip().startswith("%")), None)
    if i is None:
        raise SimSheetError(f"{input_file}: no 'set mat_matrix_rr' block")
    out = []
    for ln in lines[i + 1:]:
        sp = ln.split()
        if len(sp) < 4 or sp[0] != "idet":
            break
        out.append((sp[1].replace("mat_dosi_", ""), sp[2], sp[3]))
    return out


def _perspectra(path):
    with open(path) as f:
        dim = [int(s) for s in f.readline().split()]
        data = np.array([float(s) for s in f.read().split()]).reshape(dim)
    return data


def serpent_to_sim_data(sss_path: str, nduc_path: str | None = None, positions: list[str] | None = None,
                        sample_group_order: int = 0, spectra: bool = True) -> SimData:
    """Build a simulation sheet from ZPyDosi's Serpent outputs (sss_path, sss_path_nduc).
    sample_group_order merges the groups of the random samples 2**n by 2**n (smaller file)."""
    from ..Serpent2_utils.sss2_utils import get_sss_res
    d = SimData()
    of = Path(sss_path + "_mat_sss_2_of")
    if not Path(sss_path).is_file() or not of.is_dir():
        raise SimSheetError(f"Serpent output not found: {sss_path} and {of}")
    d.info["code"] = "Serpent 2 (imported from " + sss_path + ")"
    p = get_sss_res(sss_path + "_res.m", "TOT_POWER")
    d.info["power_per_source_neutron"] = repr(float(p[0]))
    d.info["power_per_source_neutron_sig"] = repr(float(p[1]))
    try:
        k = (of / "keff_perspectra").read_text().split("\n")[1].split()[0]
        ks = (of / "keff_perspectra_sig").read_text().split("\n")[1].split()[0]
        d.info["keff"], d.info["keff_sig"] = k, ks
    except (OSError, IndexError):
        pass
    dets = _serpent_detectors(sss_path)
    rr = (of / "rr_vec").read_text().splitlines()
    rs = (of / "rr_vec_sig").read_text().splitlines()
    for i, (name, iso, mt) in enumerate(dets):
        d.rates.append([name, iso, mt, float(rr[1 + i].split()[0]), float(rs[1 + i].split()[0])])
    if spectra:
        v = _perspectra(of / "perspectra")
        s = _perspectra(of / "perspectra_sig")
        nb = v.shape[-1]
        d.spectra_grid = _uniform_grid(nb)
        for i, (name, _iso, _mt) in enumerate(dets):
            d.spectra[name] = (v[i + 1, 0, :].copy(), s[i + 1, 0, :].copy())
    if nduc_path:
        from ..XSnFlux.Aggregate import aggregate_spectrum
        vals, rels = [], []
        k = 1
        while Path(f"{nduc_path}{k}/input_mat_sss_2_of/perspectra").is_file():
            f = f"{nduc_path}{k}/input_mat_sss_2_of/perspectra"
            v = _perspectra(f)[:, 0, :]
            s = _perspectra(f + "_sig")[:, 0, :]
            if sample_group_order:
                v = aggregate_spectrum(v, sample_group_order)
                s = aggregate_spectrum(s, sample_group_order, True)
            vals.append(v)
            with np.errstate(divide="ignore", invalid="ignore"):
                rels.append(np.nan_to_num(s / v))
            k += 1
        if not vals:
            raise SimSheetError(f"no random-sampling results: {nduc_path}1/input_mat_sss_2_of/perspectra not found")
        vals = np.array(vals)          # (n_samples, n_pos, n_groups)
        rels = np.array(rels).mean(axis=0)
        npos = vals.shape[1]
        positions = positions or [f"pos{i}" for i in range(npos)]
        if len(positions) != npos:
            raise SimSheetError(f"{len(positions)} position names given, the Serpent outputs have {npos} positions")
        d.samples_grid = _uniform_grid(vals.shape[2])
        for i, pos in enumerate(positions):
            d.samples[pos] = SampleSet(vals[:, i, :].copy(), rels[i].copy())
    return d
