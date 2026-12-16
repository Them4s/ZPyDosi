# tests of the graphical interface (ZPyDosi.gui): sheet editing, command building,
# output parsing, a script run through the GUI runner, and a smoke test of the window
import os
import shutil
import sys
from pathlib import Path

import pytest

from ZPyDosi.Common.CsvSeeker import CsvSeeker
from ZPyDosi.gui import steps as st
from ZPyDosi.gui.runner import ScriptRunner
from ZPyDosi.gui.sheets import (CalibSheet, DosiSheet, ExperimentSheet, Table, TemplateSheet,
                                make_working_copy, write_efficiency_case_csv)
from ZPyDosi.gui.workspace import Project, load_demo
from ZPyDosi.gui.writeback import copy_back, pending_edits, shift_formula

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SPECTRO = TESTS / "test_data" / "spectro_files"
CASE = "expNi_in2"


def copy(src, tmp_path):
    return make_working_copy(src, tmp_path / "sheets")


# ------------------------------------------------------------------ sheets
def test_experiment_sheet_round_trip(tmp_path):
    path = copy(TESTS / "test_case.xlsx", tmp_path)
    exp = ExperimentSheet(path)
    assert CASE in exp.cases()
    assert exp.case_values(CASE)["date"] == "2020_10_14"

    table = exp.case_table(CASE, "dosimeters")
    i_count = table.header.index("counts")
    n_rows = len(table.rows)
    table.rows[0][i_count] = "12345"
    table.rows.append(list(table.rows[-1]))      # one more dosimeter
    exp.set_case_table(CASE, "dosimeters", table)
    exp.set_case_values(CASE, {"date": "2020_10_15"})
    exp.save()

    # the scripts read the edited copy as expected
    seeker = CsvSeeker(str(path))
    assert seeker.get(CASE, "date") == "2020_10_15"
    assert len(seeker.get_list(CASE, "dosimeters", "name")) == n_rows + 1
    assert float(seeker.get_list(CASE, "dosimeters", "counts")[0]) == 12345
    # the original is untouched
    assert CsvSeeker(str(TESTS / "test_case.xlsx")).get(CASE, "date") == "2020_10_14"


def test_experiment_duplicate_case(tmp_path):
    exp = ExperimentSheet(copy(TESTS / "test_case.xlsx", tmp_path))
    exp.duplicate_case(CASE, "my_copy")
    exp.save()
    exp = ExperimentSheet(exp.path)
    assert "my_copy" in exp.cases()
    assert exp.case_values("my_copy") == exp.case_values(CASE)
    assert exp.case_table("my_copy", "dosimeters").rows == exp.case_table(CASE, "dosimeters").rows


def test_dosi_sheet_round_trip(tmp_path):
    dosi = DosiSheet(copy(TESTS / "test_data" / "dosi.xlsx", tmp_path))
    table = dosi.dosimeters()
    assert table is not None and len(table.rows) > 0
    new = list(table.rows[0])
    new[0] = "New-dosi"
    dosi.set_dosimeters(Table(table.header, table.rows + [new]))
    dosi.save()
    names = DosiSheet(dosi.path).dosimeters().column("name")
    assert names[-1] == "New-dosi" and len(names) == len(table.rows) + 1


def test_template_and_calib_sheets(tmp_path):
    tpl = TemplateSheet(copy(SPECTRO / "input_exemple.xlsx", tmp_path))
    case, spectrum = tpl.measurement()
    assert case == "2020_10_15_07_55_19_Fu_p13_In-Pni-10-i" and spectrum.endswith(".TKA")
    det = tpl.detectors()[0]
    tpl.set_energy_calibration(det, 4.85, -2.79)
    tpl.set_measurement("other_case", "some/path.TKA")
    tpl.save()
    tpl = TemplateSheet(tpl.path)
    assert tpl.measurement() == ("other_case", "some/path.TKA")

    calib = CalibSheet(copy(SPECTRO / "meas_hpge_calib.xlsx", tmp_path))
    assert "Eu152_Fu" in calib.counting_cases()
    values = calib.counting_case("Eu152_Fu")
    calib.add_counting_case("Eu152_copy", values)
    calib.save()
    assert CalibSheet(calib.path).counting_case("Eu152_copy") == values


def test_calib_sheet_editing(tmp_path):
    shutil.copytree(TESTS / "test_data", tmp_path / "test_data")
    cal = CalibSheet(copy(SPECTRO / "meas_hpge_calib.xlsx", tmp_path))
    resolve = lambda s: tmp_path / s  # noqa: E731
    assert cal.check_counting_case("Eu152_Fu", resolve) == []
    # Co60_Fu: certified source Co60-2020, its spectrum is in the test data
    co60 = cal.counting_case("Co60_Fu")["path_data"]
    assert CalibSheet.source_name(co60) == "Co60-2020"
    assert cal.check_counting_case("Co60_Fu", resolve) == []
    # a source name the counter cannot use is reported
    cal.set_counting_case("Co60_Fu", {"path_data": "x/2020_10_01_12_00_00_Fu_p13_24h_Co60-2020.TKA"})
    assert any("'24h' is not a column" in msg for _, msg in cal.check_counting_case("Co60_Fu", resolve))
    cal.set_counting_case("Co60_Fu", {"path_data": co60})

    cal.add_counting_case("Co60_new", cal.counting_case("Eu152_Fu"))
    cal.add_counting_case("Tmp_a", cal.counting_case("Eu152_Fu"))
    cal.add_counting_case("Tmp_b", cal.counting_case("Eu152_Fu"))
    cal.rename_case("Tmp_a", "Tmp_renamed")
    cal.delete_case("Tmp_b")
    cal.set_efficiency_case("Fu_p13_oct_2020", {"fit_order": 5, "check_cascade": False,
                                                "sources": ["Eu152_Fu", "Co60_new"]})
    cal.add_efficiency_case("my_fit", {"sources": ["Eu152_Fu"]})
    sources = cal.generic_table("source_description")
    sources.rows.append(["X1-2020", "1y", "0.1y", "1kBq", "1", "2020_01_01"])
    cal.set_generic_table("source_description", sources)
    peaks = cal.generic_table("tab_mat2peak")
    cal.set_generic_table("tab_mat2peak", Table(peaks.header + ["X1"], [r + ["X1"] for r in peaks.rows]))
    cal.save()

    seeker = CsvSeeker(str(cal.path))
    assert seeker.get("Co60_new", "path_data") == cal.counting_case("Eu152_Fu")["path_data"]
    assert seeker.get("Tmp_renamed", "labo_ref") == "nndc"
    assert list(seeker.get_list("Fu_p13_oct_2020", "eff_data", "path_list")) == ["Eu152_Fu", "Co60_new"]
    assert int(seeker.get("Fu_p13_oct_2020", "fit_order")) == 5
    assert seeker.get("Fu_p13_oct_2020", "check_cascade") == "False"
    assert list(seeker.get_list("my_fit", "eff_data", "path_list")) == ["Eu152_Fu"]
    assert seeker.get_list("generic", "source_description", "name")[-1] == "X1-2020"
    assert list(seeker.get_list("generic", "tab_mat2peak", "X1")) == ["X1"]
    cal = CalibSheet(cal.path)
    assert "Tmp_b" not in cal.counting_cases() and "Tmp_renamed" in cal.counting_cases()
    assert cal.efficiency_cases() == ["Fu_p13_oct_2020", "my_fit"]
    with pytest.raises(KeyError):
        cal.add_counting_case("Eu152_Fu", {})
    # repeated names are reported
    assert not any("X1" in d for d in cal.duplicates())
    peaks = cal.generic_table("tab_mat2peak")
    cal.set_generic_table("tab_mat2peak", Table(peaks.header + ["X1"], [r + ["X1"] for r in peaks.rows]))
    cal.set_efficiency_case("my_fit", {"sources": ["Eu152_Fu", "Eu152_Fu"]})
    dups = cal.duplicates()
    assert any("'X1' is a column 2 times" in d for d in dups)
    assert any("'Eu152_Fu' is listed 2 times" in d for d in dups)


def test_efficiency_case_csv(tmp_path):
    path = write_efficiency_case_csv(tmp_path / "eff.csv", "my_fit", ["Eu152_Fu", "Co60_Fu"], fit_order=5)
    seeker = CsvSeeker(str(path))
    assert int(seeker.get("my_fit", "fit_order")) == 5
    assert list(seeker.get_list("my_fit", "eff_data", "path_list")) == ["Eu152_Fu", "Co60_Fu"]
    assert seeker.get("my_fit", "check_cascade") == "True"


# ---------------------------------------------------------- commands, parsing
def test_command_builders():
    cmd = st.a3_count("in.xlsx", "c1", free_gain_keV=50)
    assert cmd.script.endswith("spectrum_counter11.py")
    assert "serv=1" in cmd.args and "free_gain_keV=50" in cmd.args
    assert "serv=1" not in st.a2_windows("c.xlsx", "c1", interactive=True).args
    cmd = st.b4_ce("e.xlsx", "d.xlsx", ["a", "b"])
    assert "lcase=a/b" in cmd.args
    argv = cmd.argv("python", "/x/Scripts")
    assert argv[1] == str(Path("/x/Scripts") / cmd.script)
    for step in st.SCRIPTS:
        assert (ROOT / "Scripts" / st.SCRIPTS[step]).is_file(), step


def test_parsers():
    text = ("a*x+b 4.849283585 -2.788364666\nsig : a*x+b 2.1e-04 1.9e-01\n"
            "a*x**2+b*x+c 1.2e-06 4.847 -2.21\n")
    cal = st.parse_energy_calibration(text)
    assert cal["linear"] == pytest.approx((4.849283585, -2.788364666))
    assert len(cal["quadratic"]) == 3

    counts = st.parse_counts("energy 3.3624e+02 counts 8.5295e+04 +- 2.9395e+02 (3.4463e-01%)\n"
                             "energy 3.3624e+02 counts 8.5397e+04 +- 2.9770e+02 (3.4861e-01%)\n")
    assert [c.first for c in counts] == [True, False]
    assert counts[0].counts == pytest.approx(85295)
    assert st.find_errors("ok\nERROR no file\nTraceback (most recent call last):\n") == [
        "ERROR no file", "Traceback (most recent call last):"]


# --------------------------------------------------------------- runner, demo
def test_demo_workspace_and_runner(tmp_path):
    project = Project(workspace=str(tmp_path), scripts_dir=str(ROOT / "Scripts"), python=sys.executable)
    load_demo(project)
    assert (tmp_path / "test_data" / "dosi.xlsx").is_file()
    assert project.cases and Path(project.experiment).parent == tmp_path / "sheets"
    project.save(settings=tmp_path / "settings.json")
    again = Project.load_workspace(tmp_path)
    assert again.rel(again.experiment) == project.rel(project.experiment)

    tka = "test_data/spectro_files/calib_spectra/2020_09_29_12_00_00_Fu_p13_Eu152-2020.TKA"
    runner = ScriptRunner(sys.executable, str(ROOT / "Scripts"), ROOT / "src")
    result = runner.run(st.a1_energy(tka), tmp_path)
    assert result.ok, result.output
    a, b = st.parse_energy_calibration(result.output)["linear"]
    assert a == pytest.approx(4.8493, abs=1e-3) and b == pytest.approx(-2.788, abs=1e-2)

    # every run leaves a log: command, status, checksums of its inputs, output
    log = result.log.read_text()
    assert result.log.parent == tmp_path / "logs"
    assert "status      ok" in log and "sha256=" in log and Path(tka).name in log and "a*x+b" in log
    assert "\tA1\tok\t" in (tmp_path / "logs" / "runs.tsv").read_text()
    failed = runner.run(st.Command("B1", []), tmp_path)        # missing parameters: exit code 1, logged
    assert failed.returncode == 1 and "failed (exit code 1)" in failed.log.read_text()


# ------------------------------------------------------- copy back to originals
def test_shift_formula():
    assert shift_formula("=F4/E4*100", "S", True, 3, 2, False) == "=F6/E6*100"      # 2 rows inserted before row 3
    assert shift_formula("=F4/E4*100", "S", True, 5, 1, False) == "=F4/E4*100"      # inserted below: unchanged
    assert shift_formula("=SUM($A$2:A10)", "S", True, 5, 2, True) == "=SUM($A$2:A8)"  # rows 5-6 deleted
    assert shift_formula("=SUM(A5:A6)", "S", True, 5, 2, True) == "=SUM(#REF!)"
    assert shift_formula("=S!B7*2", "S", False, 3, 1, False) == "=S!B8*2"           # from another sheet
    assert shift_formula("=Other!B7*2", "S", False, 3, 1, False) == "=Other!B7*2"
    assert shift_formula("=2.531*10^(-7)", "S", True, 1, 5, False) == "=2.531*10^(-7)"


def test_copy_back_keeps_formulas(tmp_path):
    import openpyxl
    original = tmp_path / "orig" / "dosi.xlsx"
    original.parent.mkdir()
    shutil.copyfile(TESTS / "test_data" / "dosi.xlsx", original)
    formulas = {c.coordinate: c.value for row in openpyxl.load_workbook(original).worksheets[0].iter_rows()
                for c in row if isinstance(c.value, str) and c.value.startswith("=")}
    assert formulas["K4"] == "=F4/E4*100"
    work = make_working_copy(original, tmp_path / "sheets")
    assert pending_edits(work)["n_edits"] == 0
    dosi = DosiSheet(work)
    t = dosi.dosimeters()
    t.rows[0][t.header.index("weight")] = "0.12345"
    t.rows.append(["New-dosi"] + t.rows[-1][1:])
    dosi.set_dosimeters(t)
    dosi.save()
    # corrections table: one row more, inserted above the dosimeter table (shifts the rows below)
    corr = dosi.corrections()
    corr.rows.insert(0, list(corr.rows[0]))
    dosi.set_corrections(corr)
    dosi.save()
    info = pending_edits(work)
    assert info["n_edits"] > 0 and info["problems"] == []

    res = copy_back(work)
    assert res.backup.is_file() and res.warnings          # formulas: open once in Excel before direct use
    ws = openpyxl.load_workbook(original).worksheets[0]
    after = {c.coordinate: c.value for row in ws.iter_rows() for c in row
             if isinstance(c.value, str) and c.value.startswith("=")}
    assert len(after) == len(formulas)                     # every formula kept ...
    assert "=F5/E5*100" in after.values() and "=F4/E4*100" not in after.values()   # ... and shifted by the new row
    values = DosiSheet(original).dosimeters()               # data_only: formulas have no value yet, plain cells do
    assert values.rows[0][values.header.index("weight")] == "0.12345"
    assert values.column("name")[-1] == "New-dosi"
    assert pending_edits(work)["n_edits"] == 0              # journal emptied
    # the original changed elsewhere since the copy: refused unless forced
    DosiSheet(work).save()
    shutil.copyfile(res.backup, original)
    assert any("modified" in s for s in pending_edits(work)["problems"])


def test_template_link_is_not_copied_back(tmp_path):
    project = Project(workspace=str(tmp_path), scripts_dir=str(ROOT / "Scripts"), python=sys.executable)
    load_demo(project)
    assert pending_edits(project.experiment)["n_edits"] == 0  # the workspace path written by the GUI stays local


# ------------------------------------------------------------------- window
def test_gui_smoke(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    import ZPyDosi.gui.workspace as ws
    monkeypatch.setattr(ws, "SETTINGS_FILE", tmp_path / "settings.json")  # keep the user's settings
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        pytest.skip("no display")
    try:
        tk.Tk().destroy()
    except tk.TclError as exc:
        pytest.skip(f"Tk cannot start: {exc}")
    from ZPyDosi.gui.app import App

    project = Project(workspace=str(tmp_path), scripts_dir=str(ROOT / "Scripts"), python=sys.executable)
    load_demo(project)
    app = App(project)
    try:
        app.project_changed()
        app.update()
        for step in ("A1", "A3", "A5", "A6", "B1", "B3", "B4"):
            app.show_page(step)
            app.update()
        assert st.TITLES["A1"]
        app.nb.select(app.sim_tab)       # the demo case uses Serpent outputs: no simulation sheet open
        app.update()
        assert app.sim_tab.case.get() == CASE
        assert "No simulation sheet" in app.sim_tab.checks.get("1.0", "end")
        assert app.pages["B3"].gr.get() == "4"
    finally:
        app.destroy()
    shutil.rmtree(tmp_path / "test_data", ignore_errors=True)
