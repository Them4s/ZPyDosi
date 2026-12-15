
#python irrad2hpge_replot_CE.py csv=irra2hpge_out/irrad2hpge_mykey.csv [section=Corrected C/E-1] [ylim=-20/20] [save=v2]

'''
Replots only the normalized C/E-1 and its correlation matrix, from the csv written by export_csv
in irrad2hpge_*.py (irra2hpge_out/irrad2hpge*.csv). Works with old exports, no need to rerun the analysis.

The csv is the text buffer of PrintnSave: lines "key;v1;v2;..." and section headers (lines without ";")
followed by "vec", "sig", "sig rel [%]" (or "vec [%]", "sig [%]", "residual" for C/E sections)
and "cor [%]" + ";..." rows if the matrix is not diagonal.

Parameters:
    csv       path of the irrad2hpge csv (mandatory)
    section   section to plot (default "Corrected C/E-1", i.e. the normalized C/E), e.g. "(C*C2E)/E-1"
    minus1    "auto", "True" or "False": subtract 1 from the values (auto: if the values are around 1)
    ylim      "/" separated min/max [%] ("" = automatic, as in the analysis)
    no_cov    do not draw the correlation matrix
    do_chi    print the reduced chi2 per isotope group under the values
    out       output folder (default: folder of the csv)
    save      suffix of the output png (default: name of the csv)
    dpi, show
'''

from ZPyDosi.Common.GetParam import get_param_vari
from ZPyDosi.Common.utils_general import tex
from ZPyDosi.Plots.MatrixPlots import aff_mat4
import matplotlib.pyplot as plt
import numpy as np
import math
import os

import shutil
import matplotlib as mpl
mpl.rcParams["text.usetex"] = shutil.which("latex") is not None

path_csv  = get_param_vari("csv", str)
section   = get_param_vari("section", str, "Corrected C/E-1")
minus1    = get_param_vari("minus1", str, "auto")
ylim_arg  = [float(p) for p in get_param_vari("ylim", str, "").split("/") if p != ""]
no_cov    = get_param_vari("no_cov", str, "True").lower() == "true"
do_chi    = get_param_vari("do_chi", str, "True").lower() == "true"
path_out  = get_param_vari("out", str, os.path.dirname(os.path.abspath(path_csv)))
save_key  = get_param_vari("save", str, os.path.splitext(os.path.basename(path_csv))[0]+"_CE").replace("/","_")
dpi       = get_param_vari("dpi", int, "300")
do_show   = get_param_vari("show", str, "True").lower() == "true"

SECTION_KEYS = ["vec", "sig", "sig rel [%]", "vec [%]", "sig [%]", "residual", "cor [%]", ""]

def read_irrad2hpge_csv(path):
    '''
    returns (top, sections)
    top      : {key: [list of values, one per occurrence]} for the aff_list lines (l_name, l_iso, ...)
    sections : {header: {key: list of values, "cor [%]": list of rows}}, last occurrence of a header wins
    '''
    top, sections, cur = {}, {}, None
    with open(path) as f:
        for line in f:
            line = line.rstrip("\r\n")
            if line == "": continue
            if ";" not in line:
                cur = sections[line] = {}
                continue
            key, *vals = line.split(";")
            if cur is not None and key in SECTION_KEYS:
                if key == "cor [%]": cur["cor [%]"] = [vals]
                elif key == "":      cur["cor [%]"] += [vals]
                else:                cur[key] = vals
            else:
                top.setdefault(key, []).append(vals)
    return top, sections

top, sections = read_irrad2hpge_csv(path_csv)
if section not in sections:
    print("ERROR - section", section, "not in", path_csv, "- available:", list(sections))
    exit()
sec = sections[section]

if "vec [%]" in sec: # aff_decription_s_v_cov_as_C_over_E: already C/E-1 in %
    v, sig = np.array(sec["vec [%]"], dtype=float)/100, np.array(sec["sig [%]"], dtype=float)/100
    minus1 = "False"
else:
    v, sig = np.array(sec["vec"], dtype=float), np.array(sec["sig"], dtype=float)
nb = len(v)
cor = np.array(sec["cor [%]"], dtype=float)/100 if "cor [%]" in sec else np.eye(nb)
cor = np.nan_to_num(cor)
cov = cor*np.outer(sig, sig)
do_minus = (abs(np.median(v)) > 0.5) if minus1 == "auto" else (minus1.lower() == "true")
print("subtract 1 from the values:", do_minus)

# metadata: full lists from DataIrrad.aff_description, mapped to the (possibly reduced) section via the names
l_name_full = top["l_name"][0]
l_name = next((l for l in reversed(top["l_name"]) if len(l) == nb), None)
if l_name is None:
    print("ERROR - no l_name of length", nb, "in", path_csv)
    exit()
l_idx  = [l_name_full.index(n) for n in l_name]
l_iso  = [top["l_iso"][0][i] for i in l_idx]
l_mt   = [top["l_mt"][0][i] for i in l_idx]
l_mat  = [n.split("-")[0] for n in l_name]
l_case = [next((t for t in n.split("-")[1:] if t.startswith("P")), "") for n in l_name] # experiment case, e.g. Pss or PssIN
l_mat_with_iso = [r"$^{"+str(int(iso[-4:-1]))+r"}\mathrm{"+m+"}$" for m, iso in zip(l_mat, l_iso)]

dico_color = {"Al":(0.6,0.6,0.6), "Fe":(0.2,0.2,0.2), "In":(0.3,0.3,1), "Ni":(0.8,0.6,0.4), "Au":(0.8,0.8,0.5)}
def get_c_elt(elt):
    if elt in dico_color:
        return dico_color[elt]
    c = np.random.rand(3,)
    dico_color[elt] = c
    return c
mt2tex = {102:r'\gamma', 12102:r'\gamma', 103: r'p',107: r'\alpha', 4: r"n'",11004:r"n'"}

def get_groups(l):
    '''list of (i0, i1) of consecutive equal values'''
    l_cut, i0 = [], 0
    for i in range(1, len(l)+1):
        if i == len(l) or l[i] != l[i0]:
            l_cut += [(i0, i)]
            i0 = i
    return l_cut

# reduced chi2 per isotope and case, as in the analysis (reference dosimeters, sig~0, excluded)
l_chi2 = []
if do_chi:
    ok = sig > 1e-4
    res = v - 1*int(do_minus)
    for i0, i1 in get_groups(list(zip(l_iso, l_case))):
        sub = [i for i in range(i0, i1) if ok[i]]
        if len(sub) == 0: continue
        chis = res[sub].dot(np.linalg.inv(cov[np.ix_(sub, sub)]).dot(res[sub]))
        print("case %s, iso %s, nb dosi %d, chi2=%f, chi2/nu=%f" % (l_case[i0], l_iso[i0], len(sub), chis, chis/len(sub)))
        l_chi2 += [(i0, i1, r"\chi^2_{\nu}="+str(round(chis/len(sub), 1)))]


######## Figure

lx = np.arange(nb)
width = max(8, nb*0.45)
fig = plt.figure(figsize=(width, 4 if no_cov else width*1.6)) # keeps the matrix about square
fig.patch.set_facecolor('white')
if no_cov:
    gs = fig.add_gridspec(2, 1, height_ratios=[1, 0.35], hspace=0.05)
    ax_val, ax_lab = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])
else:
    gs = fig.add_gridspec(3, 1, height_ratios=[1, 0.45, 0.2], hspace=0.05)
    ax_mat, ax_val, ax_lab = fig.add_subplot(gs[0]), fig.add_subplot(gs[1]), fig.add_subplot(gs[2])
    aff_mat4(lx, lx, cor, ax_mat, "horizontal", section, "", "", pad=0.01,
        xlim=None, ylim=None,
        logz=None, logx=False, logy=False, minimaxi=(-1,1.001), midblanc=True, midgreen=False, minblanc=False, nb_leg=4,
        maxblanc=False, centered=False, smooth=None, pcol=False,head_top=True, maskout=False, simple_scale=False)
    ax_mat.set_xticks([])
    ax_mat.set_yticks([])

# y range as in the analysis, but including the error bars
if ylim_arg:
    ylim = ylim_arg
else:
    ymin_val=min([min(v-1*int(do_minus)-sig)*100,-10])
    ymax_val=max([max(v-1*int(do_minus)+sig)*100+5,10])
    ymin_val2= math.floor(ymin_val/10)*10 if (ymin_val-math.floor(ymin_val/10)*10)<5 else math.floor(ymin_val/10)*10+5
    ymax_val2= math.ceil(ymax_val/10)*10 if (math.ceil(ymax_val/10)*10-ymax_val)<5 else math.ceil(ymax_val/10)*10-5
    ylim = [ymin_val2, ymax_val2]
pos = np.arange(ylim[0], ylim[1], 10).tolist()
if len(pos)<3 : pos=np.arange(ylim[0], ylim[1], 5).tolist()

lw = 5 if nb<60 else 1.5
for idosi in range(nb):
    c = get_c_elt(l_mat[idosi])
    if sig[idosi]*100<0.01:
        ax_val.plot([lx[idosi]],[0],marker="x",c=c)
    else:
        ax_val.errorbar([lx[idosi]], [(v[idosi]-1*int(do_minus))*100], [sig[idosi]*100], c=c, linewidth=lw)

# separators: isotope (and reaction) changes, case changes (thin)
for idosi in range(nb-1):
    xs = (lx[idosi]+lx[idosi+1])/2
    if l_iso[idosi] != l_iso[idosi+1] or l_mt[idosi] != l_mt[idosi+1]:
        lw_sep = 1.5
    elif l_case[idosi] != l_case[idosi+1]:
        lw_sep = 0.8
    else:
        continue
    ax_val.vlines(xs, ylim[0], ylim[1], linestyle="--", color="k", linewidth=lw_sep)
    if not no_cov:
        ax_mat.vlines(xs, -1, nb+1, linestyle="--", color="k", linewidth=lw_sep)
        ax_mat.hlines(xs, -1, nb+1, linestyle="--", color="k", linewidth=lw_sep)

ax_val.plot([-0.5, nb-0.5], [0,0], c="gray", dashes=[5,3], zorder=-10)
ax_val.set_ylim(ylim)
ax_val.set_yticks(pos)
ax_val.set_ylabel(tex(r"Difference [\%]"))
ax_val.set_xticks([])

# labels under the values: element-A (colored), reaction, chi2
for i0, i1 in get_groups(list(zip(l_mat_with_iso, l_mt))):
    xc = 0.5*(i0+i1-1)
    ax_lab.plot([i0-0.3, i1-1+0.3], [0.85, 0.85], c=get_c_elt(l_mat[i0]))
    ax_lab.text(xc, 0.88, l_mat_with_iso[i0], va="bottom", ha="center")
    ax_lab.text(xc, 0.55, tex(mt2tex.get(int(l_mt[i0]), l_mt[i0])), va="bottom", ha="center")
if len(set(l_case)) > 1:
    for i0, i1 in get_groups(l_case):
        ax_lab.text(0.5*(i0+i1-1), 0.38, r"$\mathrm{"+l_case[i0]+"}$", va="bottom", ha="center", size="small")
for i0, i1, txt in l_chi2:
    ax_lab.text(0.5*(i0+i1-1), 0.2, tex(txt), va="bottom", ha="center", size="small")
ax_lab.set_ylim([0, 1.2])
ax_lab.axis('off')

# align the value and label axes on the matrix (its colorbar may have shrunk it)
xlim = [-0.5, nb-0.5]
if not no_cov:
    xlim = ax_mat.get_xlim()
    pm = ax_mat.get_position()
    for ax in [ax_val, ax_lab]:
        p = ax.get_position()
        ax.set_position([pm.x0, p.y0, pm.width, p.height])
ax_val.set_xlim(xlim)
ax_lab.set_xlim(xlim)


os.makedirs(path_out, exist_ok=True)
path_png = os.path.join(path_out, save_key+".png")
print("export png", path_png)
fig.savefig(path_png, bbox_inches='tight', dpi=dpi)
if do_show:
    plt.show()
