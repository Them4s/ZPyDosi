"""
Commands and output parsers for the steps of the tutorial (TUTORIAL.md).

Walkthrough A (spectrometry):  A1 spectrum_nrj2, A2 spectrum_plot4,
A3 spectrum_counter11, A4 check_cascade1, A5 spectrum_calib2, A6 check10.
Walkthrough B (counts to C/E): B1 ratioeff5, B2 nducup14_WIP,
B3 nducup_nuis4, B4 irrad2hpge_21_WIP.

Each builder returns a :class:`Command`: the script (relative to the
``Scripts/`` folder) and its ``key=value`` arguments. Nothing here imports
tkinter, so it can be tested without a display.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

SCRIPTS = {
    "A1": "Spectrometry/spectrum_nrj2.py",
    "A2": "Spectrometry/spectrum_plot4.py",
    "A3": "Spectrometry/spectrum_counter11.py",
    "A4": "Spectrometry/check_cascade1.py",
    "A5": "Spectrometry/spectrum_calib2.py",
    "A6": "Analysis/check10.py",
    "B1": "Spectrometry/ratioeff5.py",
    "B2": "Uncertainties/nducup14_WIP.py",
    "B3": "Uncertainties/nducup_nuis4.py",
    "B4": "Analysis/irrad2hpge_21_WIP.py",
}

TITLES = {
    "A1": "Energy calibration",
    "A2": "Integration windows",
    "A3": "Count peaks",
    "A4": "Coincidence summing",
    "A5": "Efficiency curve",
    "A6": "Check experiment",
    "B1": "Efficiency ratios",
    "B2": "Dosimetry ND uncertainty",
    "B3": "Core ND uncertainty",
    "B4": "C/E",
}

# folders / files each step writes in the workspace (shown and cleaned by the GUI)
OUTPUTS = {
    "A2": ["spectrum_plot_out"],
    "A3": ["spectrum_count_out"],
    "A4": ["check_cascade.txt"],
    "A5": ["spectrum_calib_out"],
    "A6": ["check_out"],
    "B1": ["Ratio", "ratioeff_all.png"],
    "B2": ["nducup_out"],
    "B3": ["ndupnuis_out"],
    "B4": ["irra2hpge_out"],
}


@dataclass
class Command:
    step: str
    args: list[str] = field(default_factory=list)
    interactive: bool = False      # False: matplotlib runs headless (MPLBACKEND=Agg)

    @property
    def script(self) -> str:
        return SCRIPTS[self.step]

    def argv(self, python: str, scripts_dir) -> list[str]:
        return [python, str(Path(scripts_dir) / self.script)] + self.args

    def display(self, scripts_dir="$ZPY/Scripts") -> str:
        return " ".join(["python", f"{scripts_dir}/{self.script}"] + [_quote(a) for a in self.args])


def _quote(a: str) -> str:
    return f'"{a}"' if " " in a else a


def _b(v: bool) -> str:
    return "True" if v else "False"


def _experiment_args(csv_data, csv_dosi, cases) -> list[str]:
    if isinstance(cases, str):
        cases = [cases]
    return [f"csv_data={csv_data}", f"csv_dosi={csv_dosi}", "lcase=" + "/".join(cases)]


# =================================================================== builders
def a1_energy(tka: str, peak_x: bool = False, interactive: bool = False) -> Command:
    args = [f"tka={tka}"]
    if peak_x:
        args.append("peak_x=True")
    if not interactive:
        args.append("serv=1")
    return Command("A1", args, interactive)


def a2_windows(csv: str, case: str, interactive: bool = True) -> Command:
    args = [f"csv={csv}", f"case={case}"]
    if not interactive:
        args.append("serv=1")
    return Command("A2", args, interactive)


def a3_count(csv: str, case: str, plot: bool = False, interactive: bool = False,
             dead_time_corr: bool = True, bkg_sub: bool = False, free_gain_keV: float | None = None,
             seed: int | None = None) -> Command:
    args = [f"csv={csv}", f"case={case}", f"plot={_b(plot)}"]
    if seed is not None:
        args.append(f"seed={int(seed)}")
    if not dead_time_corr:
        args.append("dead_time_corr=False")
    if bkg_sub:
        args += ["bkg_sub=True", "bkg_peak=False"]
    if free_gain_keV:
        args.append(f"free_gain_keV={free_gain_keV:g}")
    if not interactive:
        args.append("serv=1")
    return Command("A3", args, interactive)


def a4_cascade() -> Command:
    return Command("A4", [], False)


def a5_efficiency(csv: str, case: str, n_sample: int = 2048, sig_src_to_zero: bool = False,
                  seed: int | None = None) -> Command:
    args = [f"csv={csv}", f"case={case}", f"n_sample={int(n_sample)}"]
    if sig_src_to_zero:
        args.append("sig_src_to_zero=True")
    if seed is not None:
        args.append(f"seed={int(seed)}")
    args.append("serv=1")
    return Command("A5", args, False)


def a6_check(csv_data, csv_dosi, cases, print_all: bool = True, plot: bool = False,
             dead_time_corr: bool = True, bkg_sub: bool = False, interactive: bool = False) -> Command:
    args = _experiment_args(csv_data, csv_dosi, cases) + [f"print={_b(print_all)}", f"plot={_b(plot)}"]
    if not dead_time_corr:
        args.append("dead_time_corr=False")
    if bkg_sub:
        args.append("bkg_sub=True")
    return Command("A6", args, interactive)


def b1_ratio(csv_data, csv_dosi, cases, plot: bool = True) -> Command:
    return Command("B1", _experiment_args(csv_data, csv_dosi, cases) + [f"plot={_b(plot)}", "serv=1"], False)


def b2_nducup(csv_data, csv_dosi, cases, gr_order: int = 0, do_rm: bool = False, save: str = "") -> Command:
    args = _experiment_args(csv_data, csv_dosi, cases) + [f"gr_order={int(gr_order)}"]
    if do_rm:
        args.append("do_rm=True")
    if save:
        args.append(f"save={save}")
    return Command("B2", args, False)


def b3_nuis(csv_data, csv_dosi, cases, gr_order: int = 4, redo: bool = False,
            do_rm: bool = False, big_dosi: bool = True) -> Command:
    args = _experiment_args(csv_data, csv_dosi, cases) + [f"gr_order={int(gr_order)}"]
    if redo:
        args.append("redo=True")
    if do_rm:
        args.append("do_rm=True")
    if not big_dosi:
        args.append("Big_dosi=False")
    return Command("B3", args, False)


NORMALISATIONS = ("None", "Center", "Ref", "Custom")


def b4_ce(csv_data, csv_dosi, cases, dt_corr: bool = True, load_nuis: bool = True, load_pos: bool = False,
          which_norm: str = "Custom", exp_only: bool = False, coc_mode: bool = False,
          no_cov: bool = False, save: str = "") -> Command:
    if which_norm not in NORMALISATIONS:
        raise ValueError(f"which_norm must be one of {NORMALISATIONS}")
    args = _experiment_args(csv_data, csv_dosi, cases) + [
        f"dt_corr={_b(dt_corr)}", f"load_nuis={_b(load_nuis)}", f"load_pos={_b(load_pos)}",
        f"which_norm={which_norm}", f"Exp_only={_b(exp_only)}", f"CoC_mode={_b(coc_mode)}",
        f"No_cov={_b(no_cov)}"]
    if save:
        args.append(f"save={save}")
    return Command("B4", args, False)


# ==================================================================== parsers
_FLOAT = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def find_errors(text: str) -> list[str]:
    """Lines reporting an error. Several scripts print ERROR and still exit with code 0."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(("ERROR", "Error -", "Traceback")) or "Error:" in s[:40]:
            out.append(s)
    return out


def parse_energy_calibration(text: str) -> dict:
    """spectrum_nrj2.py: linear (a, b) and quadratic (a, b, c) channel→energy fits."""
    out = {}
    m = re.search(rf"^a\*x\+b\s+({_FLOAT})\s+({_FLOAT})", text, re.MULTILINE)
    if m:
        out["linear"] = (float(m.group(1)), float(m.group(2)))
    m = re.search(rf"^sig : a\*x\+b\s+({_FLOAT})\s+({_FLOAT})", text, re.MULTILINE)
    if m:
        out["linear_sig"] = (float(m.group(1)), float(m.group(2)))
    m = re.search(rf"^a\*x\*\*2\+b\*x\+c\s+({_FLOAT})\s+({_FLOAT})\s+({_FLOAT})", text, re.MULTILINE)
    if m:
        out["quadratic"] = tuple(float(m.group(i)) for i in (1, 2, 3))
    return out


@dataclass
class PeakCount:
    energy: float
    counts: float
    sigma: float
    rel_percent: float
    first: bool          # first value printed for this energy (the one check10.py reads)


def parse_counts(text: str) -> list[PeakCount]:
    """spectrum_counter11.py: 'energy E counts N +- S (R%)' lines."""
    out, seen = [], set()
    pat = re.compile(rf"^energy\s+({_FLOAT})\s+counts\s+({_FLOAT})\s+\+-\s+({_FLOAT})\s+\(({_FLOAT})%\)")
    for line in text.splitlines():
        m = pat.match(line.strip())
        if m:
            e = float(m.group(1))
            key = round(e, 1)
            out.append(PeakCount(e, float(m.group(2)), float(m.group(3)), float(m.group(4)), key not in seen))
            seen.add(key)
    return out


def parse_windows_destination(text: str) -> str | None:
    """spectrum_plot4.py: where to move spectrum_plot_out to make it the reference."""
    m = re.search(r"^# mv spectrum_plot_out (\S+)", text, re.MULTILINE)
    return m.group(1) if m else None


def parse_check10_table(text: str) -> tuple[list[str], list[dict]]:
    """check10.py summary table, split on the header's column positions (cells may be empty)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("name ") and "count_diff_[%]" in line:
            header_line = line
            break
    else:
        return [], []
    names = header_line.split()
    starts = [m.start() for m in re.finditer(r"\S+", header_line)]
    rows = []
    for line in lines[i + 1:]:
        if not line.strip():
            break
        cells = {}
        for k, name in enumerate(names):
            end = starts[k + 1] if k + 1 < len(starts) else None
            cells[name] = line[starts[k]:end].strip() if starts[k] < len(line) else ""
        rows.append(cells)
    return names, rows


@dataclass
class SumLine:
    isotope: str
    energy: float
    e1: float
    e2: float
    delta: float
    intensity: float
    intensity1: float
    intensity2: float
    coinc_percent: float | None
    remark: str

    @property
    def excluded(self) -> bool:
        """spectrum_calib2.py drops the line when the coincidence estimate exceeds 0.4 %."""
        return self.coinc_percent is not None and self.coinc_percent > 0.4


def parse_cascade(text: str) -> list[SumLine]:
    """check_cascade.txt lines: 'Iso E = E1 + E2 + dE // I vs I1 + I2 coinc maxi: X% ...'."""
    pat = re.compile(
        rf"^(\S+)\s+({_FLOAT})\s+=\s+({_FLOAT})\s+\+\s+({_FLOAT})\s+\+\s+({_FLOAT})\s+//\s+"
        rf"({_FLOAT})\s+vs\s+({_FLOAT})\s+\+\s+({_FLOAT})\s*(?:coinc maxi:\s+({_FLOAT})%)?\s*(.*)$")
    out = []
    for line in text.splitlines():
        m = pat.match(line.strip())
        if m:
            g = m.groups()
            out.append(SumLine(g[0], *map(float, g[1:8]), float(g[8]) if g[8] else None, g[9].strip()))
    return out


def parse_efficiency_fit(text: str) -> dict:
    """spectrum_calib2.py: chi2, fit parameters and the points that were dropped."""
    out = {"dropped": []}
    m = re.search(rf"^chi2\s+({_FLOAT})", text, re.MULTILINE)
    if m:
        out["chi2"] = float(m.group(1))
    m = re.search(r"best_p =\s+\[([^\]]*)\]", text)
    if m:
        out["parameters"] = [float(v) for v in m.group(1).split(",") if v.strip()]
    m = re.search(rf"chi2 contains\s+({_FLOAT})\s*%", text)
    if m:
        out["chi2_fraction_percent"] = float(m.group(1))
    for line in text.splitlines():
        m = re.match(rf"^\s+pop2\s+({_FLOAT})\s+({_FLOAT})\s+({_FLOAT})\s*(.*)$", line)
        if m:
            reason = "coincidence summing" if "coinc" in m.group(4) else "statistics / negative"
            out["dropped"].append((float(m.group(1)), float(m.group(2)), float(m.group(3)), reason))
    return out


def parse_ratios(text: str) -> list[tuple[str, float, float]]:
    """ratioeff5.py printed dict → [(iso_mt_detector, ratio, sigma)]."""
    vals = dict(re.findall(rf"'([^']+)': (?:np\.float64\()?({_FLOAT}|nan)\)?", text))
    out = []
    for key, v in vals.items():
        parts = key.split("_")
        if len(parts) == 3:
            var = float(vals.get(f"{key}_{key}", "nan"))
            out.append((key, float(v), var ** 0.5 if var == var and var >= 0 else float("nan")))
    return out


def read_ce_csv(path) -> dict:
    """irrad2hpge.csv → C/E-1 per dosimeter.

    Uses the 'Corrected C/E-1' block (normalised results) when present, else
    the '(C*C2E)/E-1' block. Values are returned in %.
    """
    rows = [line.rstrip("\n").split(";") for line in open(path, encoding="utf-8", errors="replace")]
    names_rows = [(i, r[1:]) for i, r in enumerate(rows) if r and r[0] == "l_name"]

    def block(title: str, scale: float):
        idx = next((i for i, r in enumerate(rows) if r and r[0] == title), None)
        if idx is None:
            return None
        before = [n for i, n in names_rows if i < idx]
        names = before[-1] if before else []
        vec = sig = None
        for r in rows[idx + 1: idx + 6]:
            if r and r[0].startswith("vec"):
                vec = [float(v) * scale for v in r[1:] if v != ""]
            elif r and r[0].startswith("sig") and "rel" not in r[0]:
                sig = [float(v) * scale for v in r[1:] if v != ""]
        if vec is None:
            return None
        return {"title": title, "names": names[:len(vec)], "ce_minus_1_percent": vec,
                "sigma_percent": sig or [float("nan")] * len(vec)}

    return block("Corrected C/E-1", 100.0) or block("(C*C2E)/E-1", 1.0) or {}


def parse_chi2_summary(text: str) -> list[str]:
    """irrad2hpge: the chi2 lines after 'Chi2 after corrections' (or before, if absent)."""
    lines = text.splitlines()
    for marker in ("Chi2 after corrections", "Chi2 before corrections"):
        if marker in text:
            i = next(k for k, line in enumerate(lines) if marker in line)
            out = []
            for line in lines[i + 1:i + 12]:
                if line.startswith("#") or "C/E" in line:
                    break
                if "chi2" in line.lower():
                    out.append(line.strip())
            return out
    return []
