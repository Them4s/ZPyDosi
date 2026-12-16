# tests of the simulation sheet (ZPyDosi.SimSheet): simulation results in a code-independent layout,
# read by DataIrrad (sss_path) and nducup_nuis4 (sss_path_nduc) instead of the Serpent outputs
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from ZPyDosi.gui.sheets import ExperimentSheet, make_working_copy
from ZPyDosi.SimSheet import read_sim_sheet, samples_for_positions, serpent_to_sim_data, write_sim_sheet
from ZPyDosi.SimSheet.sim_sheet import (SimSheetError, aggregate, check_against_case, columns, grid_from_columns,
                                        parse_table_text, to_group_values)

ROOT = Path(__file__).resolve().parents[1]
TEST_DATA = ROOT / "tests" / "test_data"
CASE = "expNi_in2"
POSITIONS = "all/C/P1_1/P2_1/P3_1/P4_1/P5_1/P6_1/P7_1/P8_1/P9_1/C2/C3".split("/")
SHEET = "sim_expNi_in2.xlsx"


def run_script(cwd, *args):
    return subprocess.run([sys.executable, *map(str, args)], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, "MPLBACKEND": "Agg"})


def experiment_args(csv):
    return [f"csv_data={csv}", f"csv_dosi={TEST_DATA / 'dosi.xlsx'}", f"lcase={CASE}"]


@pytest.fixture(scope="module")
def workdir(tmp_path_factory):
    """test_data copied to a folder, with the Serpent results of expNi_in2 converted to a simulation sheet and a
    copy of test_case.xlsx whose sss_path / sss_path_nduc point at it."""
    wd = tmp_path_factory.mktemp("simsheet")
    (wd / "test_data").symlink_to(TEST_DATA)     # the scripts only read it
    cwd = os.getcwd()
    os.chdir(wd)
    try:
        d = serpent_to_sim_data("test_data/sim_res/input", "test_data/ND_nuis/num", POSITIONS, sample_group_order=4)
    finally:
        os.chdir(cwd)
    write_sim_sheet(wd / SHEET, d)
    exp_copy = make_working_copy(ROOT / "tests" / "test_case.xlsx", wd / "sheets")
    exp = ExperimentSheet(exp_copy)
    values = exp.case_values(CASE)
    values["sss_path"] = SHEET
    values["sss_path_nduc"] = SHEET
    exp.set_case_values(CASE, values)
    exp.save(journal=False)
    return wd


def serpent_detector_count():
    """Number of dosimeters ('idet' lines of 'set mat_matrix_rr') in the reference Serpent input."""
    lines = (TEST_DATA / "sim_res" / "input").read_text(errors="replace").splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip().startswith("set mat_matrix_rr"))
    n = 0
    for ln in lines[start + 1:]:
        if not ln.split() or ln.split()[0] != "idet":
            break
        n += 1
    return n


# ------------------------------------------------------------------ pasting
def test_parse_pasted_numbers():
    rows, skipped = parse_table_text("E\tphi\n1,5\t2,0E-3\n2,5\t3\n")          # spreadsheet, decimal comma
    assert rows == [[1.5, 2e-3], [2.5, 3.0]] and skipped == 1
    assert parse_table_text("1.0D-05  2.5\n3 4\n")[0] == [[1e-5, 2.5], [3.0, 4.0]]   # Fortran exponent, spaces
    assert parse_table_text("1,5;2\n3;4,25\n")[0] == [[1.5, 2.0], [3.0, 4.25]]
    assert parse_table_text("1.5,2\n3,4.25\n")[0] == [[1.5, 2.0], [3.0, 4.25]]
    # grid given from high to low energy, as two columns E_low, E_high
    g = grid_from_columns(columns(parse_table_text("10 20\n1 10\n0.1 1\n")[0]))
    assert list(g) == [0.1, 1, 10, 20]
    with pytest.raises(SimSheetError):
        grid_from_columns(columns(parse_table_text("1 2\n3 4\n")[0]))         # groups not contiguous
    # per unit lethargy -> integrated over the group
    assert np.allclose(to_group_values([1, 1], [1, np.e, np.e ** 3], "lethargy"), [1, 2])
    g2, v2, s2 = aggregate([1, 2, 3, 4, 5], [1, 2, 3, 4], [3, 4, 0, 0], 1)
    assert list(g2) == [1, 3, 5] and list(v2) == [3, 7] and list(s2) == [5, 0]


# --------------------------------------------------------------- the sheet
def test_sheet_round_trip_and_checks(workdir):
    d = read_sim_sheet(workdir / SHEET)
    assert float(d.info["power_per_source_neutron"]) == pytest.approx(1.3246e-11)
    n_det = serpent_detector_count()
    assert len(d.rates) == n_det and d.rates[0][:3] == ["In-Pni-10-i", "491150", "11004"]
    assert len(d.spectra_grid) == 4097 and len(d.spectra) == n_det
    assert list(d.samples) == POSITIONS and d.samples["C"].values.shape == (32, 256)
    v, s, grid = samples_for_positions([(workdir / SHEET, ["C", "P1_1"])])
    assert v.shape == (32, 512) and len(grid) == 257
    exp = ExperimentSheet(workdir / "sheets" / "test_case.xlsx")
    t = exp.case_table(CASE, "dosimeters")
    dos = [(n.strip(), i.strip(), m.strip(), p.strip()) for n, i, m, p in
           zip(t.column("name"), t.column("iso"), t.column("mt"), t.column("pos_barre"))]
    levels = [lvl for lvl, _ in check_against_case(d, dos, need=("rates", "spectra", "samples"))]
    assert levels == ["ok", "ok", "ok"]
    d.rates = d.rates[1:]
    problems = check_against_case(d, dos)
    assert problems[-1][0] == "bad" and "In-Pni-10-i" in problems[-1][1]


def test_dataIrrad_reads_the_sheet_like_serpent(workdir, monkeypatch):
    from ZPyDosi.DataIrrad.DataIrrad import DataIrrad
    monkeypatch.chdir(workdir)
    opts = dict(load_sss_results=True, load_sss_spectrum=True)
    serpent = DataIrrad(str(ROOT / "tests" / "test_case.xlsx"), str(TEST_DATA / "dosi.xlsx"), [CASE], **opts)
    sheet = DataIrrad(str(workdir / "sheets" / "test_case.xlsx"), str(TEST_DATA / "dosi.xlsx"), [CASE], **opts)
    for attr in ("l_c", "l_cs", "l_power_per_src_n", "l_power_per_src_n_s", "l_sss_keff", "l_fe", "m_c"):
        assert np.allclose(getattr(sheet, attr), getattr(serpent, attr), rtol=1e-12, atol=0), attr
    assert np.allclose(sheet.ll_fv, serpent.ll_fv, rtol=1e-12) and np.allclose(sheet.ll_fs, serpent.ll_fs, rtol=1e-12)
    # editing the sheet changes the key of the B2 output, so B2 is recomputed
    key = sheet.get_key_for_ndup()
    backup = workdir / "backup.xlsx"
    shutil.copy2(workdir / SHEET, backup)
    try:
        d = read_sim_sheet(workdir / SHEET)
        d.rates[0][3] *= 1.01
        write_sim_sheet(workdir / SHEET, d)
        assert sheet.get_key_for_ndup() != key
    finally:
        shutil.move(backup, workdir / SHEET)
    assert sheet.get_key_for_ndup() == key


def test_b2_b3_with_the_sheet(workdir, tmp_path):
    csv = workdir / "sheets" / "test_case.xlsx"
    for script, extra in (("nducup14_WIP.py", []), ("nducup_nuis4.py", ["gr_order=0"])):
        proc = run_script(workdir, ROOT / "Scripts" / "Uncertainties" / script, *experiment_args(csv), *extra)
        assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    # B3 from the sheet = B3 from the Serpent runs (same samples, groups merged by 2^4 in both)
    serp = tmp_path / "serpent"
    serp.mkdir()
    (serp / "test_data").symlink_to(TEST_DATA)
    proc = run_script(serp, ROOT / "Scripts" / "Uncertainties" / "nducup_nuis4.py",
                      *experiment_args(ROOT / "tests" / "test_case.xlsx"), "gr_order=4")
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]

    def numbers(folder):
        out = [f for f in (folder / "ndupnuis_out").glob("out_*") if len(f.name) == 36]
        assert len(out) == 1
        lines = [ln.split() for ln in out[0].read_text().splitlines() if ln.strip()]
        return np.array([float(t) for sp in lines for t in sp[1 if sp[0][0].isalpha() else 0:]])
    assert np.allclose(numbers(workdir), numbers(serp), rtol=1e-9, atol=1e-300)


def test_sheet_errors_are_clear(workdir, tmp_path):
    d = read_sim_sheet(workdir / SHEET)
    d.rates = [r for r in d.rates if r[0] != "In-Pni-7-i"]
    d.samples.pop("C")
    write_sim_sheet(tmp_path / "bad.xlsx", d)
    exp_copy = make_working_copy(workdir / "sheets" / "test_case.xlsx", tmp_path / "sheets")
    exp = ExperimentSheet(exp_copy)
    values = exp.case_values(CASE)
    values["sss_path"] = values["sss_path_nduc"] = str(tmp_path / "bad.xlsx")
    exp.set_case_values(CASE, values)
    exp.save(journal=False)
    proc = run_script(workdir, ROOT / "Scripts" / "Uncertainties" / "nducup14_WIP.py", *experiment_args(exp_copy))
    assert proc.returncode == 1 and "reaction_rates: no row for the dosimeter In-Pni-7-i" in proc.stdout
    proc = run_script(workdir, ROOT / "Scripts" / "Uncertainties" / "nducup_nuis4.py", *experiment_args(exp_copy),
                      "gr_order=0")
    assert proc.returncode == 1 and "position C of the dosimeter" in proc.stdout
