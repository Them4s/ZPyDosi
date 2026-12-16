# ZPyDosi tutorial: running the scripts, starting from the tests

This tutorial walks you through the ZPyDosi analysis scripts using the small,
self-contained dataset shipped in `tests/`. Everything below runs on a laptop
in about a minute, without the full PETALE data and without Serpent 2.

By the end you will know:

1. how the repository is organised and how every script takes its inputs;
2. what each file in `tests/` is for;
3. how to run the test suite, and what it actually checks;
4. how to replay each tested script by hand, in order, and read its outputs;
5. how to adapt the same workflow to your own experiment;
6. how to do the same from the graphical interface (section 9).

---

## 1. Repository layout

| Folder | Content |
|---|---|
| `src/ZPyDosi/` | The installable **package**: data loading (`DataIrrad`), spreadsheet readers (`Common`), cross-sections (`XSnFlux`), statistics, plotting and Serpent 2 helpers. Scripts import from it. |
| `Scripts/` | The **analysis scripts**, grouped by topic: `Spectrometry/`, `Analysis/`, `Uncertainties/`, `ModelsnSim/`, `Radioprotection/`, `Misc/`, `BMC/`. They are not part of the package; you run them directly with `python`. |
| `tests/` | **pytest** tests, a reduced dataset (`tests/test_data/`) and the experiment spreadsheet `tests/test_case.xlsx`. |
| `.github/workflows/` | CI: `ruff` lint, then `pytest` on Python 3.9 and 3.14, then a wheel build. |

API documentation (Doxygen): <https://them4s.github.io/ZPyDosi/html/index.html>

---

## 2. Setup

```bash
git clone <repo-url> ZPyDosi
cd ZPyDosi
python -m venv .venv && source .venv/bin/activate
pip install -e .          # editable install: the scripts use the package from src/
pip install pytest
```

> **Always use `pip install -e .` (editable).**
> A plain `pip install .` copies the package into `site-packages`, and the
> scripts will keep using that copy after you change `src/`. A stale copy like
> that makes `tests/test_CoE.py` fail with
> `FileNotFoundError: 'Ratio/8d88ffabf2b0a63016e3c408c2cc58c8'`, even though the
> code in `src/` is correct.
> To check which copy is in use:
> `python -c "import ZPyDosi; print(ZPyDosi.__file__)"` should point to `.../src/ZPyDosi/`.
> The tests themselves are protected: `tests/conftest.py` puts `src/` first on the import path of the tests
> and of the scripts they start.

**Optional: LaTeX.** If a `latex` executable is on your `PATH`, figures use
LaTeX rendering; otherwise matplotlib's default text rendering is used.
Both work.

---

## 3. How every script takes its inputs

All scripts follow the same conventions. Learn them once and you can run any of them.

### 3.1 `key=value` arguments

Arguments are passed as `key=value` pairs, not `--flags`:

```bash
python Scripts/Analysis/check10.py csv_data=tests/test_case.xlsx csv_dosi=tests/test_data/dosi.xlsx lcase=expNi_in2 print=True
```

- Each script prints the parameters it read at start-up (`# csv_data   ...`).
  Check that list first when something looks wrong.
- **Booleans:** `True`, `true`, `yes`, `y`, `t` and `1` mean true. Anything else means false.
- **Lists** are separated by `/`, for example `lcase=expNi_in2/expFe_in2` to process two experiments together.
- **A missing mandatory parameter** prints `ERROR - please, provide parameter: <name>` and stops.
- **Exit code:** a script that stops on an error (an `ERROR - ...` message) exits with code **1**; a
  completed run exits with 0. Shell scripts and CI can therefore test `$?`, and chain steps with `&&`.
- **Reproducible sampling:** `spectrum_counter11.py` (source activity, decay and line intensities) and
  `spectrum_calib2.py` (fit uncertainties) use Monte-Carlo sampling. Add `seed=<integer>` to get the
  same numbers on every run.
- **An unknown or misspelled parameter is silently ignored.** For example,
  `tests/test_CoE.py` passes `t_corr=True` to `irrad2hpge_21_WIP.py`, but the
  script reads `dt_corr`, so the default value is used. Compare the
  parameters echoed at start-up with what you meant to pass.

### 3.2 The working directory is the output directory

Scripts write their results into sub-folders of the **current directory**
(`check_out/`, `Ratio/`, `nducup_out/`, ...). Later scripts look for those
folders in the current directory too. So:

- run the whole chain **from the same folder**;
- paths written *inside* the spreadsheets (for example `test_data/sim_res/input`) are
  resolved **relative to that folder**.

This is why the tests copy `tests/test_data/` into a temporary folder and run
every script from there.

### 3.3 Two spreadsheets describe an experiment

Most analysis scripts take the same three arguments:

| Argument | File (test version) | Content |
|---|---|---|
| `csv_data` | `tests/test_case.xlsx` | The **experiment sheet**: global settings plus one block per experiment ("case"). |
| `csv_dosi` | `tests/test_data/dosi.xlsx` | The **dosimeter sheet**: mass, diameter and self-absorption/geometry corrections of each dosimeter. |
| `lcase` | `expNi_in2` | Which case block(s) of the experiment sheet to load. |

Both are read by `ZPyDosi.DataIrrad.DataIrrad`, which finds values by
**keyword in the first column** and **column header**, not by cell address.
You can add rows, comments and blank lines, but keep the keywords and headers unchanged.

The spectrometry scripts (`spectrum_*.py`) use a different, simpler
spreadsheet passed as `csv=` with a `case=` (see section 6).

---

## 4. The test resources

```
tests/
├── test_import.py          # the package imports
├── test_spectro.py         # spectrometry chain
├── test_CoE.py             # uncertainty propagation + C/E chain
├── test_case.xlsx          # experiment sheet (csv_data)
├── test_data/              # copied to a temporary folder by the tests
│   ├── dosi.xlsx
│   ├── calib_Fu_p13_2020_10
│   ├── spectro_files/
│   ├── power_profile/
│   ├── sim_res/
│   ├── ND_nuis/
│   ├── iaea_data/
│   └── sss_jeff33.xsdata
└── Ratio/, nducup_out/, ndupnuis_out/, irra2hpge_out/, ratioeff_all.png
                            # outputs from an earlier run, kept for reference only
```

### 4.1 `tests/test_case.xlsx`: the experiment sheet

It has a **global part** (rows 1–41) and **one block per experiment**
(here only `expNi_in2`, from row 47).

**Global part**

| Keyword | What it sets | Test value |
|---|---|---|
| `dim_barre` | Dosimeter holders: name, `fct_pos` (formula from position on the holder to position in the core), dimensions | `C` (`x+0.5`), `P*` (`50+x`) |
| `hpge` | Reference HPGe detector and the path of its efficiency calibration | `Fu`, `p13`, `test_data/calib_Fu_p13_2020_10` |
| `Gamma_spec_path` | Template spreadsheet for `spectrum_counter11.py`, and the folder with all the dosimeter spectra | `test_data/spectro_files/input_exemple.xlsx`, `test_data/spectro_files/Dosi_spectra` |
| `XS_path` | Serpent `.xsdata` file (atomic densities) and folder with the IRDFF dosimetry cross-sections | `test_data/sss_jeff33.xsdata`, `test_data/iaea_data` |
| `monitors` | Fission-chamber channels: calibration in counts/J and dead time `tau` | `v1`, `v2` |

Rows 14–41 also contain a commented list of commands: the normal order in
which the scripts are run on a real experiment.

**Case block `expNi_in2`**

| Keyword | Meaning |
|---|---|
| `data_other` | Name of the block with the global settings (here `data`) |
| `compo_plate` | Material of the PETALE plate (`Ni`) |
| `date`, `time_start_irrad`, `time_stop_irrad` | Irradiation window |
| `monitor_path` | Fission-chamber history recorded during the irradiation (`test_data/power_profile/*.TKA`) |
| `sss_path` | Reference Serpent 2 simulation (prefix of `input_det0.m`, `input_res.m`, ...), or a **simulation sheet** `.xlsx` (end of section 7, *Simulation sheet*) |
| `sss_path_nduc` | Prefix of the perturbed (random nuclear data) simulations, followed by the list of tally positions, separated by `/`; or a simulation sheet `.xlsx` (positions optional) |
| `sss_path_up_pos` | Same for position perturbations (`dummy` here: not tested) |
| `water_lvl`, `Control_rod_height`, `temperature` | Reactor state |
| `dosimeters` | **One row per HPGe measurement** (see below) |

The `dosimeters` table is the heart of the sheet. Each row is one counting of one dosimeter:

| Column | Meaning | Example |
|---|---|---|
| `name` | Dosimeter ID (prefix = material) | `In-Pni-3-i` |
| `iso`, `mt` | Target ZAI and reaction (ENDF MT) | `491150`, `11004` = ¹¹⁵In(n,n')¹¹⁵ᵐIn |
| `pos_barre`, `pos [cm]`, `pos_reel [cm]` | Holder, position on it, resulting core position | `P3_1`, `0`, `50` |
| `y_m_d`, `h_m_s`, `time_in_hpge` | Start and duration of the HPGe count | `2020_10_15`, `09_58_29`, `5116s` |
| `hpge_id`, `hpge_pos` | Detector (`Fu`, `Ho`, `Li`, `Zm`) and counting position (`p13`, `pgrd`) | `Fu`, `pgrd` |
| `counts`, `counts_sig`, `dead_time` | Net peak area, its uncertainty, dead-time fraction | `98301.8`, `315.7`, `0.000516` |
| `order` | `x` = exclude from the C/E; otherwise the name of the **normalisation dosimeter** | `In-Pni-3-i` |

The spectrum file of each row is found by building its name from the columns:
`<y_m_d>_<h_m_s>_<hpge_id>_<hpge_pos>_<name>.TKA`.

In this test case:

- `In-Pni-1` … `In-Pni-9` are counted once each, on different detectors at position `pgrd`.
- `In-Pni-10` is counted **five times**: once on the reference `Fu/p13` and once on each detector at `pgrd`.
  These repeated counts are what `ratioeff5.py` uses to transfer the efficiency calibration from `Fu/p13` to the other detectors.
- Two gold dosimeters (`Au-Pni-in-rc/rp`) give the ¹⁹⁷Au(n,γ) reaction.

### 4.2 `tests/test_data/dosi.xlsx`: the dosimeter sheet

- `auto_abs_et_geom` table: self-absorption and geometry correction factors
  (`val`, `sig`) per dosimeter type and gamma energy, computed relative to the
  `Fu_p13` geometry. Example: `In_PX_L1` at 336.241 keV gives 0.971.
- Per-dosimeter table: `name`, `diameter [cm]`, `weight` (g), and `ratio_eff`, which
  links each dosimeter to a row of the correction table.

### 4.3 `tests/test_data/`: the data files

| Path | Format | Used by | Content |
|---|---|---|---|
| `spectro_files/Dosi_spectra/Pni-In-i/` | `.TKA` (+ `.CNF`, `.CNF.txt`) | `check10`, `spectrum_counter11` | HPGe spectra of the dosimeters. **TKA:** line 1 = live time, line 2 = real time (s), then one count per channel. |
| `spectro_files/background_spectra/` | `.TKA` | `spectrum_counter11` | Background spectra of each detector |
| `spectro_files/calib_spectra/` | `.TKA` | `spectrum_nrj2`, `spectrum_plot4`, `spectrum_counter11` | Eu-152 calibration source spectrum on `Fu/p13` |
| `spectro_files/data_spectrometry/` | text | `spectrum_counter11`, `spectrum_plot4`, `check_cascade1` | `<Iso>_lnhb` / `<Iso>_nndc`: gamma lines and intensities (LNHB or NNDC). `<Iso>_coinc`: lines emitted in coincidence (for the summing check). `spectrum_plot_out_<Mat>_<lab>`: peak and background **integration windows** for each material. |
| `spectro_files/input_exemple.xlsx` | xlsx | `spectrum_counter11`, `check10` | Input spreadsheet for counting a **dosimeter** spectrum: energy calibration and background path for each detector, and one measurement block to fill in (step A3a). `check10` uses it as a template. |
| `spectro_files/eff_calib_Eu152_Fu.csv` | csv | `spectrum_calib2` | Efficiency-calibration case with the Eu-152 source only (step A5) |
| `spectro_files/meas_hpge_calib.xlsx` | xlsx | `spectrum_*` | Spectrometry spreadsheet: README, source certificates, one block per calibration measurement (e.g. `Eu152_Fu`) and the efficiency-fit block `Fu_p13_oct_2020` |
| `calib_Fu_p13_2020_10` | text | `DataIrrad` (`load_hpge_eff`) | Efficiency calibration of `Fu/p13`: measured points, fitted curve and correlations. It is a `calib.txt` produced by `spectrum_calib2.py` (step A5). |
| `power_profile/*.TKA` | `.TKA` | `DataIrrad` (monitors) | Fission-chamber counts over time = power history of the irradiation |
| `sim_res/` | Serpent 2 outputs | `nducup14`, `irrad2hpge` | Reference simulation: `input_det0.m` (detector tallies, spectra), `input_res.m`, `input_mat_sss_2_of/` (reaction rates and spectra per position, as matrices) |
| `ND_nuis/num1 … num32/` | Serpent 2 outputs | `nducup_nuis4` | 32 simulations with **randomly sampled core nuclear data**, used to estimate the core cross-section uncertainty |
| `iaea_data/` | text | `nducup14` | IRDFF dosimetry cross-sections: `<Reac>_xs` (values), `_sig` (uncertainties), `_cor` (correlation matrices) |
| `sss_jeff33.xsdata` | text | `DataIrrad` | Serpent cross-section directory, used to get atomic masses and densities |

---

## 5. Running the tests

From the repository root:

```bash
pytest -q
```

Expected result: `23 passed` in about 3 minutes (`22 passed, 1 skipped` when tkinter or a display is missing: the GUI window test is then skipped).

Each test copies `tests/test_data/` into a fresh temporary folder (pytest's
`tmp_path`), runs the scripts there with `subprocess`, and checks that **each
script exits with return code 0** (a script that stops on an error exits with 1).

| Test | Scripts, in order | What it covers |
|---|---|---|
| `test_import.py` | – | The package imports |
| `test_spectro.py` | `test_my_script`: `check10` → `spectrum_counter11` → `spectrum_nrj2` → `spectrum_plot4`<br>`test_efficiency_calibration`: `spectrum_counter11` (Eu-152 source) → `check_cascade1` → `spectrum_calib2` (twice with the same `seed`: same curve) → `check_cascade1`<br>`test_errors_give_exit_code_1`: `ratioeff5` without arguments, `irrad2hpge_21_WIP` without the B1–B3 files | Spectrum analysis: consistency check, peak counting, energy calibration, peak windows; efficiency calibration (sections A3b–A5); error exit codes and messages |
| `test_CoE.py` | `ratioeff5` → `nducup14_WIP` → `nducup_nuis4` → `irrad2hpge_21_WIP` | Efficiency transfer, nuclear-data uncertainty propagation, final C/E with covariance |
| `test_simsheet.py` | `nducup14_WIP`, `nducup_nuis4` (Serpent outputs and simulation sheet) | The simulation sheet (end of section 7, *Simulation sheet*): pasting numbers, converting the Serpent test results to a sheet, reading it back; `DataIrrad` and B3 give the same results from the sheet as from the Serpent files; clear errors for a missing dosimeter or position |
| `test_gui.py` | `spectrum_nrj2` (through the GUI runner) | The graphical interface: sheet editing read back with `CsvSeeker`, command building, output parsing, run logs, copying edits back to an original with its formulas, and a window smoke test (skipped without tkinter or a display) |

Useful options:

```bash
pytest -q tests/test_spectro.py               # only one test file
pytest -q --basetemp=/tmp/zpy                 # keep the outputs in /tmp/zpy/test_my_script0/ to inspect them
pytest -q --junitxml=junit.xml                # what CI runs
```

> **What "passed" means:** a test passes if the script returns exit code 0, that is, if it
> neither crashed nor stopped on an `ERROR` (which exits with 1). It does not mean
> "the numbers are right". When you change the physics, compare the
> outputs with the reference copies kept in `tests/` (for example `tests/irra2hpge_out/irrad2hpge.csv`).

---

## 6. Walkthrough A: the spectrometry chain (`test_spectro.py`)

The spectrometry scripts build on each other. After the peak counting, the chain splits in two:
calibration **sources** go to the efficiency calibration, and **dosimeters** go to the experiment check.

```mermaid
flowchart LR
    A1["A1 spectrum_nrj2.py<br/>energy calibration"] -->|nrj_calib a, b| A2["A2 spectrum_plot4.py<br/>integration windows"]
    A2 -->|spectrum_plot_out_&lt;Mat&gt;| A3["A3 spectrum_counter11.py<br/>counts in each window"]
    A3 -->|"sources:<br/>spectrum_count_out/&lt;case&gt;"| A5["A5 spectrum_calib2.py<br/>efficiency curve"]
    A4["A4 check_cascade1.py<br/>coincidence-summing check"] -->|check_cascade.txt| A5
    A5 -.->|"calib_out (optional,<br/>2nd iteration)"| A4
    A5 -->|"calib.txt → hpge path<br/>in the experiment sheet"| B["Walkthrough B<br/>(irrad2hpge)"]
    A3 -->|"dosimeters:<br/>called for every spectrum"| A6["A6 check10.py<br/>counts for all spectra"]
```

1. `spectrum_nrj2.py` calibrates the spectrometer in energy (channel → keV).
2. `spectrum_plot4.py` uses that calibration to define the peak and background **integration windows**.
3. `spectrum_counter11.py` uses the calibration and the windows to compute the **counts** in each window of one spectrum.
   For a calibration source, it also turns the counts into an **efficiency** at each gamma energy.
4. `check_cascade1.py` lists the calibration lines that may be distorted by **true-coincidence summing**.
5. `spectrum_calib2.py` fits the **efficiency curve** of the detector on all the source points, leaving out the lines flagged in step 4.
   The experiment sheet then points to this curve, and `irrad2hpge_21_WIP.py` uses it (walkthrough B).
6. `check10.py` calls `spectrum_counter11.py` on **every dosimeter spectrum** of an experiment and checks the results against the spreadsheet.

How often each step is run:

| Step | When |
|---|---|
| A1 | Once per detector, and after any gain change |
| A2 | Once per material (and per isotope data source, LNHB or NNDC) |
| A3 | For every spectrum: dosimeters (A3a) and calibration sources (A3b) |
| A4–A5 | For each efficiency calibration campaign of a detector and counting position |
| A6 (with A3 inside) | For every experiment |

> `test_spectro.py` covers every step. `test_my_script` runs A1, A2, A3a and A6 in a different order (check10 first),
> because check10 also writes the input files the test then passes to `spectrum_counter11.py`.
> `test_efficiency_calibration` runs A3b, A4 and A5, then A4 again with the fitted curve.
> The test data already contains calibrations, windows and an efficiency curve, so every step can run on its own.

Set up a working folder the way the test does:

```bash
export ZPY=$PWD                      # repository root
mkdir -p ~/zpy_work && cd ~/zpy_work
cp -r $ZPY/tests/test_data .
CASE="csv_data=$ZPY/tests/test_case.xlsx csv_dosi=$ZPY/tests/test_data/dosi.xlsx"
```

From now on, run everything from `~/zpy_work`.

### Step A1: `spectrum_nrj2.py`, energy calibration from an Eu-152 spectrum

```bash
python $ZPY/Scripts/Spectrometry/spectrum_nrj2.py \
    tka=test_data/spectro_files/calib_spectra/2020_09_29_12_00_00_Fu_p13_Eu152-2020.TKA serv=1
```

It finds the 121.8 keV and 344.3 keV lines automatically, then fits all Eu-152 lines and prints:

```
a*x+b 4.84928358501753109522e+00  -2.78836466573655217260e+00
a*x**2+b*x+c 1.20487e-06  4.84732e+00  -2.20962e+00
```

Copy the coefficients into the `nrj_calib` row of your spectrometry
spreadsheet (`nrj_calib_<detector>` in `input_exemple.xlsx`, `nrj_calib` in each block of `meas_hpge_calib.xlsx`).
Here they match the `nrj_calib_Fu` row of `input_exemple.xlsx`.
Use `peak_x=True` if a lead X-ray peak is stronger than the 121.8 keV line.
`serv=1` turns off interactive windows (needed on a server or in CI).
Do this once per detector, and again after any gain change.

### Step A2: `spectrum_plot4.py`, define the peak integration windows

```bash
python $ZPY/Scripts/Spectrometry/spectrum_plot4.py \
    csv=test_data/spectro_files/meas_hpge_calib.xlsx case=Eu152_Fu serv=1
```

Using the energy calibration from A1 (the `nrj_calib` row of the case), it plots the spectrum with the expected lines of each isotope (from `tab_mat2iso`).
In interactive mode (without `serv=1`) you click on the plot to define the windows:

| Key held + click | Action |
|---|---|
| `Z` (or `W`) | Select the peak(s) to integrate together |
| `A` (or `Q`) | Two left limits of the background region |
| `E` | Two right limits of the background region |
| `R` | Reset |
| `Enter` | Validate this peak |

Closing the window writes `spectrum_plot_out` in the current folder. To make it the reference, move it as the script suggests:

```bash
mv spectrum_plot_out test_data/spectro_files/data_spectrometry/spectrum_plot_out_Eu152_nndc
```

Do this **once per material**; `spectrum_counter11.py` then reuses the windows for every spectrum of that material.

### Step A3: `spectrum_counter11.py`, count the peaks of one spectrum

`spectrum_counter11.py` reads the spectrum, the background of the same detector, the energy calibration from A1
(`nrj_calib`) and the integration windows from A2 (`data_spectrometry/spectrum_plot_out_<Mat>_<lab>`).
For each gamma line it prints the net counts:

```
energy      3.3624e+02     counts      8.5295e+04     +- 2.9395e+02      (3.4463e-01%)
```

Options: `serv=1` turns off interactive windows (remove it and set `plot=True` to look at the fit);
`dead_time_corr`, `bkg_sub` and `free_gain_keV` change the background and gain treatment.

It works in **two modes**, chosen from the spectrum file name:

| Spectrum of… | Input spreadsheet | Output |
|---|---|---|
| a **dosimeter** (name not in `source_description`) | `input_exemple.xlsx` | Counts printed only, nothing written |
| a **calibration source** (e.g. `Eu152-2020`, listed in `source_description`) | `meas_hpge_calib.xlsx` | `spectrum_count_out/<case>` (counts **and efficiency** per energy) and `<case>.png` |

#### A3a: a dosimeter spectrum, with `input_exemple.xlsx`

`test_data/spectro_files/input_exemple.xlsx` is the input spreadsheet for dosimeter spectra. Its
`MEASUREMENT` part holds one measurement block. The settings for every detector are already filled in:
the background spectrum (`path_bkg_<detector>`) and the energy calibration (`nrj_calib_<detector>`, from A1).
The script picks the detector from the spectrum file name.

As shipped, the block points to an indium dosimeter counted on `Fu/p13`, so you can run it directly:

```bash
python $ZPY/Scripts/Spectrometry/spectrum_counter11.py \
    csv=test_data/spectro_files/input_exemple.xlsx case=2020_10_15_07_55_19_Fu_p13_In-Pni-10-i serv=1
```

It prints `calibration src mode False`, then the counts of each indium line. The 336.2 keV line, the one used for
¹¹⁵In(n,n')¹¹⁵ᵐIn, gives `8.5295e+04 +- 2.9395e+02`. That is the `count_tka` value `check10.py` reports for this spectrum in A6.

**To count another spectrum**, change two cells (in a copy of the file):

| Cell | Content | Value as shipped |
|---|---|---|
| `A40`, the line under `#### MEASUREMENT` | Case name = spectrum file name without `.TKA`; pass the same value as `case=` | `2020_10_15_07_55_19_Fu_p13_In-Pni-10-i` |
| `B43`, the `path_data` row | Path to the spectrum, relative to the working folder | `test_data/spectro_files/Dosi_spectra/Pni-In-i/2020_10_15_07_55_19_Fu_p13_In-Pni-10-i.TKA` |

For example, for the `In-Pni-3-i` dosimeter counted on `Fu/pgrd`, with Python instead of a spreadsheet program:

```bash
python - <<'EOF'
import openpyxl
wb = openpyxl.load_workbook("test_data/spectro_files/input_exemple.xlsx")
ws = wb.worksheets[0]
ws["A40"] = "2020_10_15_09_58_29_Fu_pgrd_In-Pni-3-i"
ws["B43"] = "test_data/spectro_files/Dosi_spectra/Pni-In-i/2020_10_15_09_58_29_Fu_pgrd_In-Pni-3-i.TKA"
wb.save("my_input.xlsx")
EOF
python $ZPY/Scripts/Spectrometry/spectrum_counter11.py \
    csv=my_input.xlsx case=2020_10_15_09_58_29_Fu_pgrd_In-Pni-3-i serv=1
```

For a spectrum from the `Li` detector, whose gain drifts, add `free_gain_keV=50` (`check10.py` does this automatically).

This manual edit is what `check10.py` (A6) automates. For each spectrum of an experiment, it fills in these two cells
of the template given in the experiment sheet (`Gamma_spec_path` → `path_xls_example`), then calls `spectrum_counter11.py`.

#### A3b: a calibration source, with `meas_hpge_calib.xlsx`

```bash
python $ZPY/Scripts/Spectrometry/spectrum_counter11.py \
    csv=test_data/spectro_files/meas_hpge_calib.xlsx case=Eu152_Fu serv=1 seed=1
```

`seed=1` fixes the Monte-Carlo sampling of the source data (activity, decay, line intensities), so the
efficiencies, and the curve of A5, are the same on every run. Without it they change slightly from run to run.

The spectrum name contains `Eu152-2020`, which is listed in `source_description` (certified activity and reference date).
The script therefore also computes the **efficiency** at each line and writes it:

```bash
head -4 spectrum_count_out/Eu152_Fu
# nrj      ratio   ...  coups            ...  eff          eff_sig      ...
# 121.782  0.2853  ...  6097867.19       ...  4.72865e-03  2.66082e-05  ...
```

For a real calibration, run this for **every source** of the campaign (Eu-152, Co-60, Mn-54, Cs-137, …):
each one has its own block in the spectrometry sheet and gives one `spectrum_count_out/<case>` file.
These files are the input of A5. The test data has two sources; count the second one the same way:

```bash
python $ZPY/Scripts/Spectrometry/spectrum_counter11.py \
    csv=test_data/spectro_files/meas_hpge_calib.xlsx case=Co60_Fu serv=1 seed=1
```

### Step A4: `check_cascade1.py`, flag lines affected by coincidence summing

When two gammas of the same decay cascade reach the detector together, they are counted as one event
at the sum energy. This **true-coincidence summing** removes counts from the individual lines and
adds counts to the line at the sum energy, which biases the efficiency. The effect is strongest
in close geometries and for multi-line sources such as Eu-152 and Cs-134.

The script takes **no arguments**. It reads files at fixed paths **relative to the current folder**:

| File | Content |
|---|---|
| `data_spectrometry/Eu152_nndc`, `data_spectrometry/Cs134_nndc` | Gamma lines and intensities (the two sources are hard-coded in the script) |
| `data_spectrometry/<Iso>_coinc` | For each line, the lines emitted in coincidence with it |
| `data_spectrometry/spectrum_plot_out_<Iso>_nndc` | The lines actually integrated (from A2): only those are reported |
| `calib_out` (optional) | An existing efficiency curve. Without it, a flat 0.2 % efficiency is assumed. |

In the test data `data_spectrometry/` is inside `test_data/spectro_files/`, so make a link to it first:

```bash
ln -s test_data/spectro_files/data_spectrometry data_spectrometry
python $ZPY/Scripts/Spectrometry/check_cascade1.py
```

**Output:** `check_cascade.txt`, one line per line that could be a sum of two other lines of the same isotope:

```
Eu152  367.7891 = 121.7817 + 244.6974 + 1.310  // 0.86 vs 28.53 + 7.55   coinc maxi: 0.50%
```

Read it as: the 367.8 keV line (intensity 0.86 %) is at the sum energy of the 121.8 and 244.7 keV lines
(28.53 % and 7.55 %), 1.31 keV apart. These two lines are emitted in coincidence, and summing could
add up to **0.50 %** to the 367.8 keV peak. `spectrum_calib2.py` drops the lines where this
`coinc maxi` value is above **0.4 %**.

Because the estimate depends on the efficiency, the usual procedure is iterative: run A4 without
`calib_out`, fit the curve (A5), copy it to `calib_out`, then run A4 and A5 again:

```bash
cp spectrum_calib_out/calib.txt calib_out
python $ZPY/Scripts/Spectrometry/check_cascade1.py
```

On the test data, the second iteration flags more Eu-152 lines (for example 1212.9 keV: 1.04 % instead of 0.41 %).

### Step A5: `spectrum_calib2.py`, fit the efficiency curve

```bash
python $ZPY/Scripts/Spectrometry/spectrum_calib2.py csv=<spectrometry sheet> case=Fu_p13_oct_2020
```

The `case` is an efficiency-calibration block of the spectrometry sheet (`meas_hpge_calib.xlsx`):

| Keyword | Meaning | Test value |
|---|---|---|
| `fit_order` | Number of coefficients of the polynomial in log10(E) | `7` |
| `sigma_cut [%]` | Points with a larger statistical uncertainty are dropped | `1` |
| `check_cascade` | Drop the lines flagged in `check_cascade.txt` (A4). If `True`, that file must exist. | `True` |
| `eff_data` / `path_list` | The source cases to fit, read from `spectrum_count_out/<case>` (A3) | `Eu152_Fu`, `Co60_Fu`, … |

The script:

1. reads the efficiency points of every source and drops the unusable ones. Each dropped point is
   printed as a `pop2` line, with the `check_cascade.txt` line if that is the reason;
2. fits the polynomial on all sources together. The covariance includes the statistical
   uncertainty of each peak, and the activity uncertainty of each source, which is common to all lines of that source;
3. prints the χ² of the fit and how it compares with the χ² expected from the uncertainties;
4. samples the fit parameters (`n_sample`, default 2048) to compute the correlation matrix of the efficiency between energies
   (`seed=<integer>` makes this sampling reproducible; `serv=1` saves the figure without opening a window).

**Outputs:** in `spectrum_calib_out/`:

- `calib.txt`: measured points (`raw_data_*`), efficiency curve (`nrj`, `eff`, `stdv`, `stdv_rel`, by default every 3 keV, set with `dnrj_out`) and its correlation matrix (`corr`);
- `calib.png`: efficiency with residuals, and the correlation matrix.

**Using the result:** copy `calib.txt` next to your data (for example `test_data/calib_Fu_p13_2020_10`, which
has this format), and enter its path in the `hpge` row of the experiment sheet. `irrad2hpge_21_WIP.py`
reads it there (walkthrough B, step B4).

**Trying it on the test data.** In the test sheet, `Fu_p13_oct_2020` uses the two sources counted in A3b,
`Eu152_Fu` and `Co60_Fu`:

```bash
python $ZPY/Scripts/Spectrometry/spectrum_calib2.py \
    csv=test_data/spectro_files/meas_hpge_calib.xlsx case=Fu_p13_oct_2020 seed=1 serv=1
```

This uses `spectrum_count_out/Eu152_Fu`, `spectrum_count_out/Co60_Fu` (A3b) and `check_cascade.txt` (A4).
Expected output, with `seed=1` in A3b and here: 13 Eu-152 lines are dropped (8 for coincidence summing,
5 for statistics), the two Co-60 lines (1173 and 1332 keV) are kept, and the fit gives `chi2 13.7`, with
31 % of the χ² values expected from the uncertainties being lower.

The test suite uses a smaller case with only `Eu152_Fu`, written as a `;`-separated CSV file (the scripts
read `.csv` sheets as well as `.xlsx`), `test_data/spectro_files/eff_calib_Eu152_Fu.csv`:

```
Fu_p13_Eu152_only;;
fit_order;7;
sigma_cut [%];1;
check_cascade;True;
eff_data;path_list;
;Eu152_Fu;
```

> In a `.csv` sheet, end every line with `;`. Otherwise the last value of the line keeps its line break,
> and `True` is read as false.

### Step A6: `check10.py`, get the counts of every spectrum of an experiment

```bash
python $ZPY/Scripts/Analysis/check10.py $CASE lcase=expNi_in2 print=True
```

For every row of the `dosimeters` table, it:

1. finds the matching `.TKA` file in the `spectra_folder`;
2. compares the measurement time and dead time in the spreadsheet with those in the TKA file;
3. **counts the peak** by calling `spectrum_counter11.py` (A3) on the spectrum, and compares the result with the `counts` column;
4. checks that the core position computed from `fct_pos` matches `pos_reel`.

It ends with a summary table:

```
name         mat  time_g2k  count_tka  sig_tka  count_file   sig_file  count_diff_[%]  ... deadtime_csv  deadtime_tka ...
In-Pni-10-i  In   7232.0s   85295.0    293.95   85290.91     293.92    0.0                 0.000712      0.000691
...
In-Pni-7-i   In   82429.0s  47716.0    233.6    47410.13     226.64    0.64                0.000164      0.000170
```

How to read it:

- `count_tka`/`sig_tka` are the counts from `spectrum_counter11.py`; `count_file`/`sig_file` are the spreadsheet values.
  You can copy `count_tka` into the `counts` column of a new experiment.
- `count_diff_[%]` is the difference between the two.
  Above 0.5 % (here `In-Pni-7-i`, a 23 h count), the command to re-analyse that spectrum interactively is printed.
- `deadtime_diff_[pt]` and `delta_time` are only filled when the values disagree.
- The `Warning` block before the table lists background regions that do not look flat ("not that of a step").
  These are warnings for the analyst; they do not stop the script.

**Outputs:** `check_out/input_exemple.xlsx` and, with `print=True`, one
`check_out/input_exemple_<spectrum>.xlsx` per spectrum. Each one is `input_exemple.xlsx` with the two cells already filled in,
like `my_input.xlsx` in A3a, so you can use it to re-analyse a single dosimeter spectrum (for example with `plot=True`):

```bash
python $ZPY/Scripts/Spectrometry/spectrum_counter11.py \
    csv=check_out/input_exemple_2020_10_15_07_55_19_Fu_p13_In-Pni-10-i.xlsx \
    case=2020_10_15_07_55_19_Fu_p13_In-Pni-10-i plot=False serv=1
```

---

## 7. Walkthrough B: from counts to C/E (`test_CoE.py`)

This chain compares measured reaction rates (E) with Serpent 2 calculated rates (C),
and propagates all uncertainties and correlations. Stay in `~/zpy_work`. The order matters, because each step
writes a file the next steps read:

```mermaid
flowchart LR
    X[(test_case.xlsx<br/>dosi.xlsx)] --> R[ratioeff5.py]
    X --> N[nducup14_WIP.py]
    X --> U[nducup_nuis4.py]
    R -->|Ratio/&lt;md5&gt;| I[irrad2hpge_21_WIP.py]
    N -->|nducup_out/out_&lt;md5&gt;| I
    U -->|ndupnuis_out/out_&lt;md5&gt;| I
    S[(sim_res/<br/>Serpent reference)] --> N
    S --> I
    P[(ND_nuis/num1..32<br/>random core ND)] --> U
    D[(iaea_data/<br/>IRDFF)] --> N
    I --> O[irra2hpge_out/<br/>C/E csv + plots]
```

**About the `<md5>` file names.** Intermediate files are named with a hash of
the dosimeter names, materials and simulation paths, computed by the
`DataIrrad.get_key_for_*()` methods. If you change the dosimeter list or a
path in the spreadsheet, the hash changes and the later scripts stop finding
the old file. That is intended: it prevents mixing stale results.
Rerun the earlier steps.

### Step B1: `ratioeff5.py`, efficiency transfer between detectors

```bash
python $ZPY/Scripts/Spectrometry/ratioeff5.py $CASE lcase=expNi_in2 plot=False
```

Only `Fu/p13` has a full efficiency calibration. `In-Pni-10-i` was counted
on `Fu/p13` **and** on each detector at `pgrd`. After decay correction, the ratio of the
two activities is the ratio of the efficiencies of the two set-ups. The script computes these ratios and their
covariance, using Monte-Carlo sampling.

**Output:** `Ratio/<md5>`, a dictionary such as
`{'491150_11004_Fu': 33.06, '491150_11004_Ho': 25.14, '491150_11004_Li': 20.67, '491150_11004_Zm': 23.64, ...}`
plus covariance entries. Set `plot=True` to get `ratioeff_all.png`.

### Step B2: `nducup14_WIP.py`, dosimetry cross-section uncertainty

```bash
python $ZPY/Scripts/Uncertainties/nducup14_WIP.py $CASE lcase=expNi_in2
```

It takes the neutron spectrum at each dosimeter (from `sim_res`) and the IRDFF
covariance of each reaction (from `iaea_data`), and propagates them to a relative
uncertainty and correlation matrix on the calculated reaction rates. Run time: about 10 s.

**Outputs:** `nducup_out/out_<md5>` (table read by `irrad2hpge`), `nducup_out/img.png`, `nducup_out/hist/expNi_in2.png`.
Options: `gr_order=N` groups 2^N energy bins together to save RAM; `do_rm=True` drops the rows marked `x`.

### Step B3: `nducup_nuis4.py`, core nuclear-data uncertainty

```bash
python $ZPY/Scripts/Uncertainties/nducup_nuis4.py $CASE lcase=expNi_in2 gr_order=4
```

It reads the 32 random-sampling simulations `ND_nuis/num1 … num32` (paths from
`sss_path_nduc`) and computes the spread and correlation of the reaction rates at
each tally position. This is the uncertainty coming from the reactor model's own
nuclear data. It reads `num1`, `num2`, … until a number is missing, so you can add samples
without editing anything. Run time: about 15 s with `gr_order=4`.

**Outputs:** `ndupnuis_out/out_<md5>` and `out_<md5>_TMC`, `out_ll_rr`, `img.png`, `corr_zoom.png`.
If the output already exists, the script prints `nducup_nuis data already exist` and stops. Pass `redo=True` to recompute.

### Step B4: `irrad2hpge_21_WIP.py`, the final C/E

```bash
python $ZPY/Scripts/Analysis/irrad2hpge_21_WIP.py $CASE lcase=expNi_in2 \
    dt_corr=True load_nuis=True load_pos=False which_norm=Custom \
    Exp_only=False CoC_mode=False No_cov=False
```

It combines everything:

- **E:** counts → activity (dead-time, decay, efficiency × `Ratio`, self-absorption from `dosi.xlsx`, power history from the monitors) → reaction rate per atom;
- **C:** Serpent reaction rates from `sim_res`;
- **uncertainty:** counting statistics, efficiency, the `nducup_out` and `ndupnuis_out` covariances (and `up_pos_out` if `load_pos=True`).

Main options:

| Option | Values | Effect |
|---|---|---|
| `which_norm` | `None`, `Center`, `Ref`, `Custom` | Normalisation of C/E. `Custom` divides each dosimeter by the one named in its `order` column. The reference itself appears as a cross at 0. |
| `load_nuis` / `load_pos` | bool | Include the core-ND / position uncertainties. `load_pos=True` needs `up_pos_out/` from `up_pos_2_WIP.py`, which is not in the test data. |
| `Exp_only` | bool | Plot the experimental values only |
| `CoC_mode` | bool | Calculation-to-calculation comparison |
| `No_cov` | bool | Hide the correlation matrix panel |
| `save` | string | Suffix added to the output file names, so runs do not overwrite each other |

The terminal shows χ² before and after normalisation, then the `Corrected C/E-1`
vector with its uncertainties and correlation matrix (in %).

**Outputs:** in `irra2hpge_out/`:

- `irrad2hpge.csv`: one column per dosimeter; rows give mass, HPGe, times, counts, activities, C, E, C/E and uncertainties;
- `irrad2hpge.png`: full figure;
- `irrad2hpge_zoom.png`: C/E−1 in % with χ²ᵥ (top) and the correlation matrix (bottom);
- `irrad2hpge_paper_zoom.png`: version for publication.

For the test case, the indium points lie between about −4 % and +2 % with χ²ᵥ ≈ 9.7. The matrix shows how
strongly the dosimeters are correlated through the shared efficiency and nuclear data.

### Simulation sheet: results from another Monte-Carlo code

B2, B3 and B4 normally read the Serpent outputs post-processed by ZPyDosi (`sss_path`, `sss_path_nduc`). If your
results come from another code, or another version of Serpent, write them in a **simulation sheet**: an `.xlsx`
workbook with a fixed layout, independent of the code. Point `sss_path` (and `sss_path_nduc`) of the case at
it; nothing else changes. The GUI fills it by pasting (section 9.2, **Simulation sheet** tab).

| Worksheet | Columns (row 1 = header) | Used by |
|---|---|---|
| `info` | key, value: `code`, `power_per_source_neutron` and `power_per_source_neutron_sig`, `keff` and `keff_sig` (optional), `notes` | B4 |
| `reaction_rates` | `dosimeter`, `iso`, `mt`, `rr`, `rr_sig`: one row per dosimeter, names, iso and mt as in the `dosimeters` table | B4 |
| `spectra` | `E_low [MeV]`, `E_high [MeV]`, then `<dosimeter>` and `<dosimeter> sig` for each dosimeter: one row per energy group, the flux integrated over the group | B2 |
| `samples_<position>` | `E_low [MeV]`, `E_high [MeV]`, `stat_rel_sig` (optional), `sample_1`, `sample_2`, …: the group fluxes of each random nuclear-data simulation | B3 |

- **Normalisation** (the one of the Serpent post-processing): per source neutron. `rr = N·Σ_g σ_g·φ_g`, with `N`
  the atomic density of the target isotope in at/(barn·cm), `σ_g` in barn and `φ_g` the group flux;
  `power_per_source_neutron` in J per source neutron, so that C = rr × P_reactor / power_per_source_neutron.
  Uncertainties are absolute, at 1σ. B4 prints `check vs ndup_rr [%]`: the reaction rates recomputed by B2 from
  your spectra and IRDFF, compared with your `rr`. A few % or more means the spectra and the reaction rates are
  not normalised the same way.
- **Energy groups**: any group structure, the same for all the dosimeters of `spectra` (and for all the
  `samples_` worksheets). The `gr_order` option of B2/B3 merges them 2ⁿ by 2ⁿ; use `gr_order=0` to keep them.
- **Random samples**: column `sample_k` must be the same simulation in every `samples_` worksheet: the correlations
  between positions come from there. Each dosimeter uses the worksheet named after its `pos_barre` (`_3` and
  `_5` are read as `_1`). `sss_path_nduc = sheet.xlsx` uses all the worksheets, `sheet.xlsx C/P1_1` only those.
- Only what a step needs must be there: `info` and `reaction_rates` are enough for B4 (with B2/B3 run otherwise).
- When the sheet is edited, the hash keys of B2/B3 change, so their outputs are recomputed.

**Trying it on the test data.** Convert the Serpent test results to a sheet, point a copy of the experiment
sheet at it, and run walkthrough B as in section 7 (B3 with `gr_order=0`: the samples are already merged 2⁴ by 2⁴):

```python
from ZPyDosi.SimSheet import serpent_to_sim_data, write_sim_sheet
pos = "all/C/P1_1/P2_1/P3_1/P4_1/P5_1/P6_1/P7_1/P8_1/P9_1/C2/C3".split("/")
d = serpent_to_sim_data("test_data/sim_res/input", "test_data/ND_nuis/num", pos, sample_group_order=4)
write_sim_sheet("sim_expNi_in2.xlsx", d)
```

B3 then gives the same result as from the Serpent files (to 10⁻¹⁵), and B2 the same reaction rates; the B2
uncertainties and the C/E vary in the last digits, as between two runs on the Serpent files (both scripts sample
at random). In the GUI: **Simulation sheet** tab → **Import from Serpent outputs…** → **Use this sheet for the case**.

---

## 8. Applying the workflow to your own experiment

1. **Spectra:** put all the `.TKA` files in one folder and name them
   `YYYY_MM_DD_hh_mm_ss_<HPGe>_<pos>_<dosimeter>.TKA`.
2. **Experiment sheet:** copy `tests/test_case.xlsx`. Update the global part (paths, monitors, reference HPGe),
   then add a case block (copy `expNi_in2`, rename it, fill in the `dosimeters` table). The `counts` columns can
   come from `check10.py` itself.
3. **Dosimeter sheet:** add your dosimeters (mass, diameter) and their self-absorption factors to `dosi.xlsx`.
4. **New material or detector?** Run `spectrum_nrj2.py` (energy calibration) and `spectrum_plot4.py`
   (integration windows), then the efficiency calibration: `spectrum_counter11.py` on each calibration source,
   `check_cascade1.py` and `spectrum_calib2.py` (steps A3–A5). Put the path of the resulting `calib.txt` in the `hpge` row.
5. **Check:** `check10.py ... print=True`. Fix any spectrum with `count_diff` > 0.5 %.
6. **Simulations:** generate and run the Serpent models (`Scripts/ModelsnSim/`: `petale_28_WIP.py`,
   `barre11.py`, `generate_input_pos_unc.py`, `run_multi_sim.py`), then point `sss_path`, `sss_path_nduc` and
   `sss_path_up_pos` at the results. With another Monte-Carlo code (or another Serpent post-processing), put
   the results in a simulation sheet instead (end of section 7, *Simulation sheet*).
7. **C/E:** run `ratioeff5` → `nducup14_WIP` → `nducup_nuis4` (→ `up_pos_2_WIP`) → `irrad2hpge_21_WIP`,
   from one working folder. To analyse several experiments together, join them with `/` in `lcase`.

---

## 9. The graphical interface (`zpydosi-gui`)

For simple cases, walkthroughs A and B can be run from a window instead of the terminal.
The GUI edits the sheets through forms and runs the same scripts with the same arguments.
Each step's command is shown in the log, so you can still copy it to a terminal.

### 9.1 Starting it

```bash
pip install -e .                 # installs the zpydosi-gui command
zpydosi-gui                      # or: zpydosi-gui /path/to/workspace, or: python -m ZPyDosi.gui
```

Tkinter ships with Python on Windows and macOS. On Debian/Ubuntu (WSL included), install it once with
`sudo apt install python3-tk`. That package also lets matplotlib open the interactive windows used by A2.

### 9.2 Tabs

| Tab | What you do there |
|---|---|
| **Project** | Choose the **workspace**: the folder the scripts run in, where their outputs go, and where the relative paths of the sheets start. Choose the four sheets: experiment (`csv_data`), dosimeters (`csv_dosi`), dosimeter template (`input_exemple.xlsx`) and calibration sheet (`meas_hpge_calib.xlsx`). Pick the case(s) to analyse. **Load the demo data into the workspace** copies `tests/test_data/` and the four test sheets into the workspace. |
| **Experiment sheets** | Forms for one case of the experiment sheet (dates, paths, small tables), its `dosimeters` table, the global settings (`hpge`, `Gamma_spec_path`, `monitors`, …) and the dosimeter sheet. **New case from this one…** duplicates a case. |
| **Calibration sheet** | The calibration sheet, in four sub-tabs. **Source measurements**: the cases counted by A3 (spectrum, background, `labo_ref`, energy calibration); each case is checked as the counter will read it (source name taken from the file name, certified or not, material, integration-windows file) and marked ✔, ⚠ or ✖. **Efficiency fits**: the cases of A5 (fit order, `sigma_cut`, `check_cascade`, measurement cases used). **Sources**: `source_description` (certified activities). **Materials and nuclear data**: the data folder, `tab_mat2peak` and `tab_mat2iso`, with **Add material…**. New, duplicate, rename and delete work on both kinds of case. Edits go into the working copy only when you click **Save**. A warning line lists **duplicates** (two cases or sources with the same name, a material listed twice in `tab_mat2peak`/`tab_mat2iso`, a source listed twice in `eff_data`): the scripts would silently use only one of them. |
| **Simulation sheet** | The simulation results of a case in the code-independent layout of section 7 (*Simulation sheet*). **New sheet for this case…** starts one with the dosimeters of the case; **Import from Serpent outputs…** converts the case's Serpent results; **Use this sheet for the case** writes its path in `sss_path` (and `sss_path_nduc`) of the experiment working copy (the previous values are written in the log). Sub-tabs: **Mean values (B4)** (power, keff, reaction-rate table), **Spectra (B2)**, **Random samples (B3)**, and **Checks** against the dosimeters of the case. Copy the numbers from your code's output or a spreadsheet and click **Paste** (or load a text file): tabs, semicolons, commas or spaces, decimal commas and `1.0D-05` are read; choose whether the energies are in MeV, keV or eV, the fluxes integrated over the group, per unit lethargy or per MeV, the uncertainties absolute, relative or in %, and tick *listed from high to low energy* if needed. **Save** keeps the previous file as `<name>.previous.xlsx`. |
| **A · Spectrometry** | Steps A1–A6, one page each: inputs, **Run**, and the parsed results (fit coefficients, count tables, dropped lines, check table with differences above 0.5 % highlighted). Buttons write the results back where the next step needs them: A1 writes `a`, `b` into the template or the calibration sheet; A5 writes `calib.txt` into the `hpge` row; A6 copies the recounted values into the `dosimeters` table. |
| **B · Counts → C/E** | Steps B1–B4 with their options. **Run all steps in order** chains them. B4 shows the C/E-1 table and opens the figures. |

The output panel at the bottom shows the script output as it runs. **Stop** kills the running script.
A3 and A5 have a **Random seed** field: leave it empty for random sampling, or give an integer to get the
same numbers on every run (the `seed=` option of section 3.1).

**Run logs.** Every run writes `<workspace>/logs/<date-time>_<step>_<script>.log` and adds one line to
`<workspace>/logs/runs.tsv` (date, step, status, exit code, log file). A log holds the command, the ZPyDosi
version (git commit, and whether `src/` had uncommitted changes), the Python version, every input file named
in the arguments with its size, date and SHA-256, the HPGe calibration files used, the error lines and the
full output. The **Run logs** button opens the folder. Keep these files with your results: they say exactly
which data and which code produced them.

### 9.3 Working copies

The GUI **never modifies the sheets you choose**. It copies each one into `<workspace>/sheets/` and edits
only that copy; **Reset copy from original** in the Project tab replaces the copy with a fresh one.
The copies keep the **values** of formulas, not the formulas themselves (openpyxl cannot recompute them),
because the scripts read those values.

**Copying edits back to the original.** Each save also records the edits (changed cells, inserted and
deleted rows) in a journal next to the copy, `<copy>.edits.json`. The Project tab shows, for each sheet,
"N saved edit(s) not in the original", and **Copy edits to original…** replays them on the original:

1. it refuses while the original is open in Excel (lock file `~$<name>.xlsx`), or if the original changed
   since the copy was made (the journal stores its SHA-256);
2. it saves a backup, `<name>.backup-<date-time>.xlsx`, next to the original;
3. it applies the edits to the original **with its formulas**: only the cells you edited are replaced, and
   formulas below an inserted or deleted row are shifted the way Excel does it;
4. it marks the workbook for recalculation. **Open it once in Excel (or LibreOffice) and save it** before
   running a script on it directly: until then the formula cells have no stored value.

The GUI warns before copying back into the repository's `tests/` folder, since the tests rely on those files.

The workspace settings are saved in `<workspace>/zpydosi_project.json`, and the last workspace in
`~/.zpydosi_gui.json`.

### 9.4 Replaying the walkthroughs with the GUI

1. In **Project**, choose an empty workspace folder, then click **Load the demo data into the workspace**.
2. **A · Spectrometry**: run A1, then A3 (dosimeter spectrum): you get the numbers of sections A1 and A3a.
   For the efficiency calibration, run A3 on the calibration sources (tick **Run all sources** to count every
   measurement case of the calibration sheet: `Eu152_Fu` and `Co60_Fu` in the demo), then A4, A5 (every counted source is ticked and fitted together; untick the ones to leave out) and A4 again
   with **Use the last fit**. A6 gives the check10 table, where `In-Pni-7-i` is highlighted.
3. **B · Counts → C/E**: **Run all steps in order**. B4 shows the C/E-1 values of section 7.

A2 opens matplotlib windows: it needs a display and python3-tk.

---

## 10. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `ERROR - DataIrrad - missing ... in the current folder` | A prerequisite step (B1–B3) was not run **in this folder**, or the spreadsheet changed since it was run (new hash). The message gives the command to run. |
| Behaviour does not match the code in `src/` | The package is not installed in editable mode. See section 2. |
| Efficiencies or calibration differ slightly between runs | Monte-Carlo sampling. Add `seed=<integer>` to `spectrum_counter11.py` and `spectrum_calib2.py` (GUI: **Random seed**). |
| `ERROR - please, provide parameter: X` | Missing mandatory `X=...` argument. |
| An option seems to have no effect | Check its spelling against the parameters printed at start-up. Unknown keys are ignored. |
| `Error - no TKA file - ...` in `check10` | The name built from the `dosimeters` row does not match any file in `spectra_folder`. Check date, time, detector, position and name (including spaces). |
| Script waits forever / opens windows on a server | Add `serv=1` (spectrometry scripts, `spectrum_calib2`, `ratioeff5`) or `plot=False`, or set `MPLBACKEND=Agg`. |
| High memory use in `nducup*` | Increase `gr_order`. |
| `ERROR - check_cascade.txt file does not exist` in `spectrum_calib2` | Run `check_cascade1.py` (A4) in the same folder, or set `check_cascade` to `False` in the calibration block. |
| `FileNotFoundError: data_spectrometry/...` in `check_cascade1` | It reads `data_spectrometry/` in the **current** folder; link or copy it there (see A4). |
| `ERROR - DataIrrad - ... reaction_rates: no row for the dosimeter X` (or `spectra: no spectrum ...`, `position P of the dosimeter X is not among the positions ...`) | The simulation sheet of the case lacks that dosimeter or position. The **Checks** sub-tab of the Simulation sheet tab lists what is missing. |
| `spectrum_calib2` stops on a missing `spectrum_count_out/<source>` | Run `spectrum_counter11.py` (A3) for every source listed in `eff_data`. |

---

## 11. Reference: the other scripts

Not covered by the tests; same `key=value` conventions. `_WIP` = work in progress.

| Script | Purpose | Main parameters |
|---|---|---|
| **Spectrometry** | | |
| `counts_to_activity.py` | Specific activity at SCRAM; comparisons with other labs | `csv_data`, `csv_dosi`, `lcase`, `CEA`, `LBA` |
| **Analysis** | | |
| `history.py` | Irradiation / power history | `csv_data`, `csv_dosi`, `lcase` |
| `expected_act17.py`, `optim14.py` | Plan irradiations and counting times (expected activities) | `csv_data`, `csv_dosi`, `lcase` |
| `power_calib_1.py` | Calibrate the fission chambers | `csv_data`, `csv_dosi`, `case`, `moni` |
| `monitors_ratio.py` | Ratio between monitor channels | `eff_count` |
| `sim_merge2.py` | Merge several Serpent runs (inverse-variance weighting) | `csv_data`, `lcase`, `IVW`, `gr_order` |
| `comp_rr_cea.py`, `decale1.py` | Comparisons between experiments / with CEA results | `csv_data`, `csv_dosi`, `lcase` |
| `reactivity_worth_WIP.py` | Reactivity worth of the plates from control-rod heights | `csv_data`, `csv_dosi`, `lcase` |
| `cnf.py` | Read Canberra `.CNF` files (GENIE2000) | – |
| `the_big_conversion3.py`, `the_little_conversion.py`, `data_spectre.py` | Data conversion utilities | – |
| **Uncertainties** | | |
| `up_pos_2_WIP.py` | Positional uncertainty from perturbed-geometry simulations → `up_pos_out/` | `csv_data`, `csv_dosi`, `lcase`, `gr_order` |
| `reaction_rate_projector_up_pos.py` | Project spectra on reaction rates for the position study | `input`, `path_xsdata`, `path_irdff_folder` |
| **ModelsnSim** (Serpent 2 inputs) | | |
| `petale_28_WIP.py` | Generate the PETALE geometry with the dosimeters | `csv_data`, `csv_dosi`, `case` |
| `barre11.py` | Generate the dosimeter-holder block for the CROCUS input | `csv_data`, `csv_dosi`, `case` |
| `generate_input_pos_unc.py`, `run_multi_sim.py` | Generate / run sets of perturbed simulations | `num`, `start_num`, `run_name`, `omp_num` |
| `irdff2Serpent.py`, `add_XS.py`, `rename_XS.py`, `IRDFFcor_GenFile.py` | Cross-section library handling | `path` |
| **Radioprotection** | | |
| `DoseRateCalc.py`, `radioprotection4.py`, `berthold2.py` | Dose-rate estimates from irradiation history | – |
| **Misc / BMC** | Quick plots (`fast_plot*.py`, `spectrum_plotter.py`, `XS_plotter.py`…) and Bayesian Monte-Carlo adjustment (`BMC/`, *not ready for general use*) | – |
