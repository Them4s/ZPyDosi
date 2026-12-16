# test if the spectro script are still working
import os
import subprocess
import sys
import shutil
from pathlib import Path

import matplotlib as mpl
mpl.rcParams["text.usetex"] = shutil.which("latex") is not None

ROOT = Path(__file__).resolve().parents[1]
TEST_DATA_DIR = Path(__file__).parent / "test_data"

def run_script(tmp_path, *args):
    proc = subprocess.run(
        [sys.executable, *args],
        cwd=tmp_path,  # <-- working directory is temp folder
        env={**os.environ, "MPLBACKEND": "Agg"},  # no plot window (plt.show() would wait for it)
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, (
        f"Command failed: {' '.join(args)}\n"
        f"stdout:\n{proc.stdout}\n"
        f"stderr:\n{proc.stderr}\n"
    )
    return proc

arg_csv="csv_data="+str(ROOT / "tests" / "test_case.xlsx")
ard_dosi="csv_dosi="+str(ROOT / "tests" / "test_data" / "dosi.xlsx")
arg_case=str("lcase=expNi_in2")
# print(arg_csv)
# exit()
def test_my_script(tmp_path):
    dest_data = tmp_path / "test_data"
    shutil.copytree(TEST_DATA_DIR, dest_data)

    run_script(
        tmp_path,
        str(ROOT / "Scripts" / "Analysis" / "check10.py"),
        arg_csv, ard_dosi, arg_case, "print=True"
    )
    
    
    run_script(
        tmp_path,
        str(ROOT / "Scripts" / "Spectrometry" / "spectrum_counter11.py"),
        "csv={}/check_out/input_exemple_2020_10_15_07_55_19_Fu_p13_In-Pni-10-i.xlsx".format(tmp_path),
        "case=2020_10_15_07_55_19_Fu_p13_In-Pni-10-i", "plot=False", "serv=1"
    )
    run_script(
        tmp_path,
        str(ROOT / "Scripts" / "Spectrometry" / "spectrum_nrj2.py"),
        "tka=test_data/spectro_files/calib_spectra/2020_09_29_12_00_00_Fu_p13_Eu152-2020.TKA", "serv=1"
    )
    run_script(
        tmp_path,
        str(ROOT / "Scripts" / "Spectrometry" / "spectrum_plot4.py"),
        "csv={}/test_data/spectro_files/meas_hpge_calib.xlsx".format(tmp_path),
        "case=Eu152_Fu", "serv=1"
    )


def test_efficiency_calibration(tmp_path):
    """Efficiency calibration branch of the spectrometry chain (TUTORIAL.md steps A3b, A4, A5):
    count a calibration source, check true-coincidence summing, fit the efficiency curve,
    then redo the summing check with the fitted curve.
    Scripts may print an ERROR and still exit with code 0, so the expected outputs are checked too."""
    dest_data = tmp_path / "test_data"
    shutil.copytree(TEST_DATA_DIR, dest_data)
    # check_cascade1.py reads data_spectrometry/ from the working folder
    shutil.copytree(dest_data / "spectro_files" / "data_spectrometry", tmp_path / "data_spectrometry")
    # spectrum_counter11.py does not create its output folder
    (tmp_path / "spectrum_count_out").mkdir()
    spectro = ROOT / "Scripts" / "Spectrometry"

    # A3b: count the Eu-152 source -> efficiency at each gamma line
    run_script(
        tmp_path,
        str(spectro / "spectrum_counter11.py"),
        "csv=test_data/spectro_files/meas_hpge_calib.xlsx", "case=Eu152_Fu", "serv=1", "seed=1"
    )
    count_out = tmp_path / "spectrum_count_out" / "Eu152_Fu"
    assert count_out.is_file()
    assert "eff_sig" in count_out.read_text()

    # A4: coincidence-summing check, without a calibration (flat 0.2 % efficiency)
    proc = run_script(tmp_path, str(spectro / "check_cascade1.py"))
    assert "no calibration file <calib_out> found" in proc.stdout
    assert "coinc maxi" in (tmp_path / "check_cascade.txt").read_text()

    # A5: fit the efficiency curve on the Eu-152 points only
    proc = run_script(
        tmp_path,
        str(spectro / "spectrum_calib2.py"),
        "csv=test_data/spectro_files/eff_calib_Eu152_Fu.csv", "case=Fu_p13_Eu152_only", "n_sample=256",
        "seed=1", "serv=1"
    )
    assert "ERROR" not in proc.stdout, proc.stdout
    calib = tmp_path / "spectrum_calib_out" / "calib.txt"
    assert calib.is_file()
    first = calib.read_text()
    assert [line.split()[0] for line in first.splitlines()[:7]] == \
        ["raw_data_e", "raw_data_v", "raw_data_s", "nrj", "eff", "stdv", "stdv_rel"]
    # same seed, same Monte-Carlo sampling: the same curve and uncertainties
    run_script(
        tmp_path,
        str(spectro / "spectrum_calib2.py"),
        "csv=test_data/spectro_files/eff_calib_Eu152_Fu.csv", "case=Fu_p13_Eu152_only", "n_sample=256",
        "seed=1", "serv=1"
    )
    assert calib.read_text() == first

    # A4 again, now with the fitted curve as calib_out
    shutil.copyfile(calib, tmp_path / "calib_out")
    proc = run_script(tmp_path, str(spectro / "check_cascade1.py"))
    assert "no calibration file <calib_out> found" not in proc.stdout
    assert "coinc maxi" in (tmp_path / "check_cascade.txt").read_text()


def test_errors_give_exit_code_1(tmp_path):
    # a missing mandatory parameter
    proc = subprocess.run([sys.executable, str(ROOT / "Scripts" / "Spectrometry" / "ratioeff5.py")],
                          cwd=tmp_path, capture_output=True, text=True, env={**os.environ, "MPLBACKEND": "Agg"})
    assert proc.returncode == 1 and "please, provide parameter: csv_data" in proc.stdout
    # C/E without the files of the previous steps: says which script to run first
    proc = subprocess.run([sys.executable, str(ROOT / "Scripts" / "Analysis" / "irrad2hpge_21_WIP.py"),
                           arg_csv, ard_dosi, arg_case],
                          cwd=tmp_path, capture_output=True, text=True, env={**os.environ, "MPLBACKEND": "Agg"})
    assert proc.returncode == 1 and "Spectrometry/ratioeff5.py" in proc.stdout
