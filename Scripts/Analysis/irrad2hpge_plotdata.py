
'''
Save / load everything needed to redraw the irrad2hpge figure without redoing the analysis.
Written by irrad2hpge_21_WIP.py, read by irrad2hpge_replot.py.

One folder per run, plain ";" separated csv files:
    settings.csv        key;value  (flags of the analysis run that drive the layout)
    dosi.csv            one row per dosimeter (metadata used for colors, separators and labels)
    chi2.csv            reduced chi2 labels (l_chi2)
    panels.csv          index of the matrix panels, one panel_<set>_<k>.csv per panel (val + covariance)
    monitors.csv        index of the fission chamber monitors, series in monitor_series.csv
    rr_curves.csv       index of the activity curves, series in rr_series.csv
'''

import csv
import os
import numpy as np
from types import SimpleNamespace

DOSI_ATTRS = ["l_name", "l_mat", "l_aaa", "l_mt", "l_NDlib", "l_compo_plate", "l_compo_plate_full_name",
              "l_mat_with_iso", "l_Activ_Energy", "l_case_csv", "l_order", "l_half_time"]

MAX_PTS_CURVE = 20000 # decimation of the activity curves outside the HPGe window (keeps files small)


def _write_rows(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(header)
        w.writerows(rows)

def _read_rows(path):
    with open(path, newline="") as f:
        r = csv.reader(f, delimiter=";")
        header = next(r)
        return header, [row for row in r]

def _decimate(n, i0, i1, max_pts=MAX_PTS_CURVE):
    '''indices kept: everything in [i0,i1[ (filled area) and a stride elsewhere, end points included'''
    if n <= max_pts: return np.arange(n)
    stride = int(np.ceil(n/max_pts))
    idx = np.union1d(np.arange(0, n, stride), np.arange(i0, i1))
    return np.union1d(idx, [n-1])


def save_plot_data(path, settings, data_irrad, keep, relunc_c_all, l_chi2, panel_sets, monitors, rr_curves):
    '''
    settings     : dict of scalars
    data_irrad   : DataIrrad object (full size, before Mega_plot possibly reduces it)
    keep         : bool array, False for dosimeters removed from the reduced arrays ("x" in order)
    relunc_c_all : relative sigma of C, used in CoC mode
    l_chi2       : list of str
    panel_sets   : {set_name: [(v, cov, label, mode, (mini,maxi)), ...]}
    monitors     : [{"case", "c_idx", "c_n", "vlines_h", "t_s", "v", "s"}, ...]
    rr_curves    : [{"name", "halftime", "t_h", "at_Wh", "i0", "i1"}, ...]
    '''
    os.makedirs(path, exist_ok=True)

    _write_rows(os.path.join(path, "settings.csv"), ["key", "value"], [[k, v] for k, v in settings.items()])

    cols = [getattr(data_irrad, a) for a in DOSI_ATTRS]
    rows = [[c[i] for c in cols]+[int(keep[i]), relunc_c_all[i]] for i in range(data_irrad.nb_dosi)]
    _write_rows(os.path.join(path, "dosi.csv"), DOSI_ATTRS+["keep", "relunc_c"], rows)

    _write_rows(os.path.join(path, "chi2.csv"), ["chi2"], [[s] for s in l_chi2])

    rows = []
    for set_name, l_terms in panel_sets.items():
        for k, (v, cov, label, mode, (mini, maxi)) in enumerate(l_terms):
            fname = "panel_%s_%d.csv" % (set_name, k)
            v, cov = np.asarray(v, dtype=float), np.asarray(cov, dtype=float)
            np.savetxt(os.path.join(path, fname), np.column_stack([v, cov]), delimiter=";", fmt="%.10e",
                       header=";".join(["val"]+["cov_%d" % j for j in range(len(v))]), comments="")
            rows += [[set_name, k, label, mode, mini, maxi, len(v), fname]]
    _write_rows(os.path.join(path, "panels.csv"), ["set", "k", "label", "mode", "mini", "maxi", "n", "file"], rows)

    _write_rows(os.path.join(path, "monitors.csv"), ["imoni", "case", "c_idx", "c_n", "vlines_h"],
                [[i, m["case"], m["c_idx"], m["c_n"], "/".join(map(str, m["vlines_h"]))] for i, m in enumerate(monitors)])
    with open(os.path.join(path, "monitor_series.csv"), "w") as f:
        f.write("imoni;t_s;v;s\n")
        for i, m in enumerate(monitors):
            np.savetxt(f, np.column_stack([np.full(len(m["t_s"]), i), m["t_s"], m["v"], m["s"]]),
                       delimiter=";", fmt=["%d", "%.8g", "%.8g", "%.8g"])

    rows = []
    with open(os.path.join(path, "rr_series.csv"), "w") as f:
        f.write("icurve;t_h;at_Wh;in_hpge\n")
        for i, c in enumerate(rr_curves):
            t, at = np.asarray(c["t_h"]), np.asarray(c["at_Wh"])
            idx = _decimate(len(t), c["i0"], c["i1"])
            in_hpge = (idx >= c["i0"]) & (idx < c["i1"])
            np.savetxt(f, np.column_stack([np.full(len(idx), i), t[idx], at[idx], in_hpge]),
                       delimiter=";", fmt=["%d", "%.8g", "%.8g", "%d"])
            rows += [[i, c["name"], c["halftime"]]]
    _write_rows(os.path.join(path, "rr_curves.csv"), ["icurve", "name", "halftime"], rows)
    print("plot data exported in", path)


def to_bool(s):
    return str(s).strip().lower() in ["true", "1", "yes"]

def load_plot_data(path):
    '''returns a SimpleNamespace with settings, dosi (SimpleNamespace of arrays), l_chi2, panel_sets, monitors, rr_curves'''
    d = SimpleNamespace()

    _, rows = _read_rows(os.path.join(path, "settings.csv"))
    d.settings = {k: v for k, v in rows}

    header, rows = _read_rows(os.path.join(path, "dosi.csv"))
    dosi = SimpleNamespace()
    for j, h in enumerate(header):
        setattr(dosi, h, np.array([row[j] for row in rows]))
    dosi.l_half_time = dosi.l_half_time.astype(float)
    dosi.keep = dosi.keep.astype(int).astype(bool)
    dosi.relunc_c = dosi.relunc_c.astype(float)
    dosi.nb_dosi = len(rows)
    d.dosi = dosi

    _, rows = _read_rows(os.path.join(path, "chi2.csv"))
    d.l_chi2 = [row[0] for row in rows]

    _, rows = _read_rows(os.path.join(path, "panels.csv"))
    d.panel_sets = {}
    for set_name, k, label, mode, mini, maxi, n, fname in rows:
        arr = np.loadtxt(os.path.join(path, fname), delimiter=";", skiprows=1, ndmin=2)
        d.panel_sets.setdefault(set_name, []).append((arr[:, 0], arr[:, 1:], label, None if mode in ["", "None"] else mode, (float(mini), float(maxi))))

    _, rows = _read_rows(os.path.join(path, "monitors.csv"))
    series = np.loadtxt(os.path.join(path, "monitor_series.csv"), delimiter=";", skiprows=1, ndmin=2)
    d.monitors = []
    for imoni, case, c_idx, c_n, vlines in rows:
        sub = series[series[:, 0] == int(imoni)]
        d.monitors += [{"case": case, "c_idx": int(c_idx), "c_n": int(c_n),
                        "vlines_h": [float(t) for t in vlines.split("/") if t != ""],
                        "t_s": sub[:, 1], "v": sub[:, 2], "s": sub[:, 3]}]

    _, rows = _read_rows(os.path.join(path, "rr_curves.csv"))
    series = np.loadtxt(os.path.join(path, "rr_series.csv"), delimiter=";", skiprows=1, ndmin=2)
    d.rr_curves = []
    for icurve, name, halftime in rows:
        sub = series[series[:, 0] == int(icurve)]
        d.rr_curves += [{"name": name, "halftime": float(halftime), "t_h": sub[:, 1], "at_Wh": sub[:, 2], "in_hpge": sub[:, 3].astype(bool)}]
    return d
