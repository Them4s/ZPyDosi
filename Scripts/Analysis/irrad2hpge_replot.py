
#python irrad2hpge_replot.py dir=irra2hpge_out/plotdata_mykey [save=mykey_v2] [Exp_only=True] [panels=C/E-1/Renormalized C/E-1]

'''
Redraws the irrad2hpge figure from the folder written by irrad2hpge_21_WIP.py
(irra2hpge_out/plotdata<save_key>/, see irrad2hpge_plotdata.py), without redoing the analysis.
The plotting part is the same as in irrad2hpge_21_WIP.py, the options below allow quick modifications.

Parameters:
    dir       folder of the plot data (mandatory)
    out       output folder (default: dir)
    save      suffix of the output png (default: "replot")
    Exp_only  overrides the value of the analysis run ("" = keep it)
    CoC_mode  overrides the value of the analysis run ("" = keep it)
    panels    "/" separated labels of the panels to draw, in the order given ("" = all, e.g. "C/E-1/Renormalized C/E-1")
    ylim_CE   "/" separated min/max [%] of the C/E panels ("" = automatic, as in the analysis)
    dpi       resolution of the png
    show      plt.show() at the end
'''

from ZPyDosi.Common.GetParam import get_param_vari
from ZPyDosi.Common.utils_general import aff_param, dupx, dup, get_c, get_aff_size, tex
from ZPyDosi.Stats.Stats import cov_to_sig_cor
from ZPyDosi.DosiFunctions.Dictionaries import d_lib
from ZPyDosi.Plots.SubPlots import my_sub6, aff_curve
from ZPyDosi.Plots.MatrixPlots import aff_mat4
from irrad2hpge_plotdata import load_plot_data, to_bool
import matplotlib.pyplot as plt
import numpy as np
import math
import os

import shutil
import matplotlib as mpl
mpl.rcParams["text.usetex"] = shutil.which("latex") is not None

CEA_res={"Cr_in1":[-0.00934572584436333,0.00267993730895877,0,-0.00298527832683637,0.000455430807437374,-0.00977187825815295,0.00259160552341542,-0.0189787152916087,-0.030936165581592],
         "Cr_in2":[0.0243715243493445,0.0367652752822292,0,-0.0122890805760586,-0.0203726706164852,-0.0537385215259754,-0.0719110286426785,-0.0861235023671572,-0.102589379429253],
         "Cr_ni_fe":[-0.00660537866582378, 0.00188177330246653, 0 ,0.0660357404416623,0.000844763802378745,-0.0114928500269135,0.0205485116633168,0.0628413221988766,0.144797518249417], #fe56
         "Cr_ni_fe_IN":[0.0109388861693487,0.00447726864328191, 0 ,0.0745705546622593,0.0135872494197034,0.00606755977457474,0.0406693986550761,0.0718161019964478,0.148045196370383], #fe56
         "Cr_al":[-0.0298080943714809,-0.0126191145300576,0,-0.0180953815208778,-0.0133708340514005,0.0112318153147413,0.0011137378615409,-0.00819988373177727],
         "Fe_in1":[-0.00309677065184244,-0.0182140839384359,0,0.0328807263239319,0.0237151383303822,0.0284145109469243,0.0209933904355992,-0.0219632114954891,-0.00305793727405212],
         "Fe_au":[0.00886489323121986,0.00392189758541828,0,0.0206358175032035,0.00781193998223562,0.0121414963823772,0.0133639050082905,0.00384418154085497,0.00690263926929213],
         "Fe_in2":[-0.026375409737834,-0.00932433489840201,0,0.0298551055247516,0.0366856483916682,0.0316986381987197,0.0487815065295552,0.037610913077428,0.0203800231401374]}
CEA_sig={"Cr_in1":[0.0290703481552497,0.0295562115858802,0,0.0299323396558536,0.0299035889017618,0.0297763020587175,0.0302095600019647,0.0295055746995122,0.0287985462823433],
         "Cr_in2":[0.00948273682482533,0.00992017741743273,0,0.00968795270167425,0.00980806143269146,0.00962497242534653,0.0123521004182435,0.0101887310022238,0.0103930750593374],
         "Cr_ni_fe":[0.0144455630447856,0.0151736414233803,0,0.0182067079109433,0.0167894552534757,0.0166946081973933,0.0195910195683758,0.021202447971788,0.0219510509398022],  #ni
         "Cr_ni_fe_IN":[0.0147205693350115,0.0151651472246632,0,0.0183109253220601,0.0169522810692127,0.0169535517404204,0.0199277573676463,0.0213095013554508,0.0228344542329394],  #ni
         "Cr_al":[0.023770167806239,0.0236126001979935,0,0.0196620878564281,0.0192938596815701,0.0260368877033947,0.0285117280279561,0.0390084144845742],
         "Fe_in1":[0.0290044102213872,0.0286619688191014,0,0.0305858978184471,0.0305538206097595,0.0309980933492659,0.0309588235427836,0.0292619149879786,0.0293389850731554],
         "Fe_au":[0.00852210982798841,0.00807007325758824,0,0.00973815624141539,0.0085117747297363,0.00873381236710324,0.00849939518110241,0.00924003460620422,0.00796684681140638],
         "Fe_in2":[0.00835754963525716,0.00863478075102601,0,0.00970209608260571,0.00989939535134201,0.0101836196208442,0.0114063755563283,0.0116603832508663,0.0117206076967452]}
do_zoom=True
print()
print("#"*50)

path_dir  = get_param_vari("dir", str)
path_out  = get_param_vari("out", str, path_dir)
save_key  = get_param_vari("save", str, "replot").replace("/","_")
Exp_only_arg  = get_param_vari("Exp_only", str, "")
CoC_mode_arg  = get_param_vari("CoC_mode", str, "")
l_panels_arg  = [p for p in get_param_vari("panels", str, "").split("/") if p != ""]
ylim_CE_arg   = [float(p) for p in get_param_vari("ylim_CE", str, "").split("/") if p != ""]
dpi       = get_param_vari("dpi", int, "400")
do_show   = get_param_vari("show", str, "False")

d = load_plot_data(path_dir)
st = d.settings
is_offset_cst = to_bool(st["is_offset_cst"])
do_remove     = to_bool(st["do_remove"])
No_cov        = to_bool(st["No_cov"])
rr_shape      = to_bool(st["rr_shape"])
plot_CEA      = to_bool(st["plot_CEA"])
use_CEA_Cr_al = to_bool(st["use_CEA_Cr_al"])
n_case        = int(st["n_case"])
puiss_max_plot= float(st["puiss_max_plot"])
Exp_only = to_bool(st["Exp_only"]) if Exp_only_arg == "" else to_bool(Exp_only_arg)
CoC_mode = to_bool(st["CoC_mode"]) if CoC_mode_arg == "" else to_bool(CoC_mode_arg)
l_chi2 = d.l_chi2

if Exp_only and n_case>4:
    fig = plt.figure(1, figsize=(24,24))
    aff_param["ampli"] *=1.5
elif Exp_only:
    fig = plt.figure(1, figsize=(16,9))
    aff_param["ampli"] *=1.5
elif n_case>10:
    fig = plt.figure(1, figsize=(16*4*1.3,9*4*1.3))
    aff_param["ampli"] *=2
else:
    fig = plt.figure(1, figsize=(16*2*1.3,9*1.3))
    aff_param["ampli"] *=2

fig.patch.set_facecolor('white')

l_ax = my_sub6(fig,3,1,0,list_rx=[1,1,1],list_sx=[0.30,0.30],list_ry=[1],auto_y=False,auto_x=False)[:,0] if rr_shape else my_sub6(fig,3,1,0,list_rx=[1,1],list_sx=[0.30,0.30],list_ry=[1],auto_y=False,auto_x=False)[:,0]

# dico_color = {"Al":(0.9,0.9,0.9), "Fe":(0.7,0.7,0.7), "In":(0.8,0.85,1), "Ni":(1,0.9,0.68), "Au":(1,1,0.7)}
dico_color = {"Al":(0.6,0.6,0.6), "Fe":(0.2,0.2,0.2), "In":(0.3,0.3,1), "Ni":(0.8,0.6,0.4), "Au":(0.8,0.8,0.5)}
def get_c_elt(elt):
    if elt in dico_color:
        return dico_color[elt]
    c = np.random.rand(3,)
    dico_color[elt] = c
    return c


def reduce_dosi(dosi):
    '''same as DataIrrad._remove_commented(True) on already ordered data: drop the dosimeters with "x" in order'''
    red = type(dosi)()
    for att, val in vars(dosi).items():
        if isinstance(val, np.ndarray) and val.shape == (dosi.nb_dosi,):
            setattr(red, att, val[dosi.keep])
        else:
            setattr(red, att, val)
    red.nb_dosi = int(np.sum(dosi.keep))
    return red

data_full, data_red = d.dosi, reduce_dosi(d.dosi)
data_irrad = data_full
relunc_c_all = data_full.relunc_c
relunc_c = data_red.relunc_c


######## Monitors and activities (l_ax[0], l_ax[1])

for m in d.monitors:
    c = get_c(m["c_idx"], m["c_n"])
    aff_curve(l_ax[0], dupx(m["t_s"])/3600., dup(m["v"]), dup(m["s"]), c, 1., 0.3, label=tex(m["case"]))
    for t in m["vlines_h"]:
        l_ax[0].plot([t,t],[0,puiss_max_plot],c=c, alpha=0.25, zorder=-10)

label_already_done = []
for cu in d.rr_curves:
    c = get_c_elt(cu["name"].split('-')[0])
    lab = tex(cu["name"][:2])
    if lab in label_already_done: lab = None
    else:     label_already_done += [lab]
    l_ax[1].plot(cu["t_h"], cu["at_Wh"], c=c, linewidth=2, label=lab, zorder = -int(cu["halftime"]))
    w = cu["in_hpge"]
    l_ax[1].fill_between(cu["t_h"][w], cu["at_Wh"][w]*0, cu["at_Wh"][w], facecolor=c, alpha=0.5,linewidth=0.0, zorder = 0)

l_ax[1].set_xlim([-1, l_ax[1].get_xlim()[-1]])
l_ax[0].set_xlim([0, l_ax[0].get_xlim()[-1]])

l_ax[0].set_xlabel(r"$\mathrm{Time~[h]}$", size=get_aff_size("s_leg")*0.8)
l_ax[0].set_ylabel(r"$\mathrm{Power~[W]}$", size=get_aff_size("s_leg")*0.8)
l_ax[0].tick_params(axis='both', which='both', labelsize=get_aff_size("s_leg")*0.8)
l_ax[0].set_title(r"$\mathrm{Fission~chamber~monitors}$", fontsize=get_aff_size("s_leg")*0.8)
l_ax[0].legend(loc='best', fontsize=get_aff_size("s_leg")*0.7, ncol=2)

l_ax[1].set_xlabel(r"$\mathrm{Time~[h]}$", size=get_aff_size("s_leg")*0.8)
l_ax[1].set_ylabel(r"$\mathrm{Cumulated~energy~[Wh]}$", size=get_aff_size("s_leg")*0.8)
l_ax[1].tick_params(axis='both', which='both', labelsize=get_aff_size("s_leg")*0.8)
l_ax[1].set_title(r"$\mathrm{Integral~weighted~by~element~decay}$", fontsize=get_aff_size("s_leg")*0.8)
l_ax[1].legend(loc='best', fontsize=get_aff_size("s_leg")*0.7, ncol=2)

if rr_shape: l_ax[2].set_xlabel(r"$\mathrm{Position~[cm]}$", size=get_aff_size("s_leg")*0.8)
if rr_shape: l_ax[2].set_ylabel(r"$\mathrm{Reaction~rate~[a.u.]}$", size=get_aff_size("s_leg")*0.8)
if rr_shape: l_ax[2].tick_params(axis='both', which='both', labelsize=get_aff_size("s_leg")*0.8)
if rr_shape: l_ax[2].set_title(r"$\mathrm{Reaction~rate~shape}$", fontsize=get_aff_size("s_leg")*0.8)

l_ax[0].set_ylim([0, puiss_max_plot])
l_ax[1].set_ylim([0,l_ax[1].get_ylim()[1]])


######## Matrices and values (l_ax2)

def select_panels(l_terms):
    if not l_panels_arg: return l_terms
    d_label = {p[2]: p for p in l_terms}
    for lab in l_panels_arg:
        if lab not in d_label:
            print("ERROR - unknown panel", lab, "- available:", list(d_label))
            exit()
    return [d_label[lab] for lab in l_panels_arg]

def Mega_plot(l_terms_a_aff):
    global data_irrad
    if Exp_only and n_case>4:
        l_ax2 = my_sub6(fig,2,1,1,list_rx=[0.3]*(len(l_terms_a_aff)-2)+[2,2],list_sx=[0.34]*(len(l_terms_a_aff)-3)+[0.6,0.4],list_ry=[0.8,0.3, 0.14],auto_y=False,auto_x=False,mh=-0.22)
    elif Exp_only:
        l_ax2 = my_sub6(fig,2,1,1,list_rx=[0.8]*(len(l_terms_a_aff)-2)+[1,1],list_sx=[0.34]*(len(l_terms_a_aff)-3)+[0.6,0.4],list_ry=[0.8,0.3, 0.14],auto_y=False,auto_x=False,mh=-0.22)
    elif n_case>10:
        l_ax2 = my_sub6(fig,2,1,1,list_rx=[1]*(len(l_terms_a_aff)-1)+[2],list_sx=[0.34]*(len(l_terms_a_aff)-2)+[0.4],list_ry=[0.8,0.3, 0.14],auto_y=False,auto_x=False,mh=-0.22)
    else:
        l_ax2 = my_sub6(fig,2,1,1,list_rx=[1]*len(l_terms_a_aff),list_sx=[0.34]*(len(l_terms_a_aff)-1),list_ry=[0.8,0.3, 0.14],auto_y=False,auto_x=False,mh=-0.22)
    for imat, (v,cov,blabla, mode, minimaxi) in enumerate(l_terms_a_aff):
        data_irrad = data_full if len(v)==data_full.nb_dosi else data_red # reduced arrays: dosimeters with "x" in order removed
        l_cut_ND=[]
        lx = np.arange(len(cov))
        sig, cor = cov_to_sig_cor(cov)
        mini,maxi = minimaxi
        if maxi == 1: maxi = 1.001
        aff_mat4(lx, lx, cor, l_ax2[imat][0], "horizontal", blabla, "", "", pad=0.01,
            xlim=None, ylim=None,
            logz=None, logx=False, logy=False, minimaxi=(mini,maxi), midblanc=True if mini==-1 else False, midgreen=False, minblanc=True if blabla=="ND_{dosi}" else False, nb_leg=4,
            maxblanc=False, centered=False, smooth=None, pcol=False,head_top=True, maskout=False, simple_scale=False)

        def separators(idosi, ylim):
            if idosi < (len(v)-1):
                if (data_irrad.l_aaa[idosi] != data_irrad.l_aaa[idosi+1]):
                    l_ax2[imat][1].vlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",ymin=ylim[0],ymax=ylim[1])
                    l_ax2[imat][0].vlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",ymin=[-1],ymax=[len(v)+1])
                    l_ax2[imat][0].hlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",xmin=[-1],xmax=[len(v)+1])
                if (data_irrad.l_NDlib[idosi] != data_irrad.l_NDlib[idosi+1]):
                    l_ax2[imat][1].vlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",ymin=ylim[0],ymax=ylim[1])
                    l_ax2[imat][0].vlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",ymin=[-1],ymax=[len(v)+1])
                    l_ax2[imat][0].hlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",xmin=[-1],xmax=[len(v)+1])
                    l_cut_ND.append((lx[idosi]+lx[idosi+1])/2)
                if (data_irrad.l_compo_plate[idosi] != data_irrad.l_compo_plate[idosi+1]) and (data_irrad.l_compo_plate[idosi+1]!="Ni"):
                    l_ax2[imat][1].vlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",ymin=ylim[0],ymax=ylim[1],linewidth=1)
                    l_ax2[imat][0].vlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",ymin=[-1],ymax=[len(v)+1],linewidth=1)
                    l_ax2[imat][0].hlines((lx[idosi]+lx[idosi+1])/2,linestyle="--",color="k",xmin=[-1],xmax=[len(v)+1],linewidth=1)

        if blabla=="ND_{dosi}": blabla=r"ND$_{dosi}$"
        if blabla=="ND_{XS}": blabla=r"ND$_{XS}$"
        l_ax2[imat][2].set_title(blabla, size=get_aff_size("s_xylabel")-8,y=1.0,pad=-6)
        if mode == 'sig':
            if max((sig/v)*100)>1:
                ylim, l_pos = [0,10], [2,4,6,8,10]
            else:
                ylim, l_pos = [0,1], [0.2,0.4,0.6,0.8,1]
            l_ax2[imat][1].set_ylim(ylim)
            for idosi in range(data_irrad.nb_dosi):
                l_ax2[imat][1].plot([idosi], [(sig[idosi]/v[idosi])*100],'o', c=get_c_elt(data_irrad.l_mat[idosi]))
                separators(idosi, ylim)
            l_ax2[imat][1].set_ylabel(tex(r"\sigma_{rel} [\%]"), size=get_aff_size("s_xylabel")-8)
            l_ax2[imat][1].set_ylim(ylim)
            l_ax2[imat][1].set_yticks(l_pos)
            l_ax2[imat][2].axis('off')
            l_ax2[imat][2].set_ylim([0, 1])

        elif "Activity" in blabla or "Reaction rates" in blabla:
            ymin_val=min([min(v),-10])
            ymax_val=max([max(v)+5,10])
            ymin_val2= math.floor(ymin_val/10)*10 if (ymin_val-math.floor(ymin_val/10)*10)<5 else math.floor(ymin_val/10)*10+5
            ymax_val2= math.ceil(ymax_val/10)*10 if (math.ceil(ymax_val/10)*10-ymax_val)<5 else math.ceil(ymax_val/10)*10-5
            ylim =[ymin_val2, ymax_val2]
            l_iref=[]
            ax3=l_ax2[imat][1].twinx()
            for idosi in range(len(v)):
                lw=2 if n_case<10 else 1.5
                key_cea=data_irrad.l_case_csv[idosi][3:]
                if sig[idosi]<0.01: l_iref+=[idosi]
                if use_CEA_Cr_al and (idosi >= 9)and (idosi<17): #very special temporary case for al dosi with Cr
                    l_ax2[imat][1].errorbar([lx[idosi]], [[CEA_res["Cr_al"][idosi-9]]], [sig[idosi]],c=get_c_elt(data_irrad.l_mat[idosi]),linewidth=lw, alpha=1-0.8*float(CoC_mode))
                else:
                    ax3.plot([idosi], [(sig[idosi]/v[idosi])*100],'o', c=get_c_elt(data_irrad.l_mat[idosi]),alpha=0.5)
                    l_ax2[imat][1].errorbar([lx[idosi]], [v[idosi]], [sig[idosi]],c=get_c_elt(data_irrad.l_mat[idosi]),marker="x",markersize=8,linewidth=4, alpha=1-0.8*float(CoC_mode))
                if (plot_CEA) and (key_cea in CEA_res.keys()) and  (idosi<9):
                    l_ax2[imat][1].errorbar([lx[idosi]+0.4], [CEA_res[key_cea][idosi]], [CEA_sig[key_cea][idosi]],c="g",marker=".",alpha=0.8)
                if (plot_CEA) and (key_cea in CEA_res.keys()) and (idosi>8)and (idosi<18):
                    l_ax2[imat][1].errorbar([lx[idosi]+0.4], [CEA_res[key_cea][idosi-9]], [CEA_sig[key_cea][idosi-9]],c="g",marker=".",alpha=0.8)
                if (plot_CEA) and (key_cea in CEA_res.keys()) and (idosi >= 18)and (idosi<27) and (key_cea+"_IN" in CEA_res.keys()):
                    l_ax2[imat][1].errorbar([lx[idosi]+0.4], [CEA_res[key_cea+"_IN"][idosi-18]], [CEA_sig[key_cea+"_IN"][idosi-18]],c="g",marker=".",alpha=0.8)
                separators(idosi, ylim)
            for iref in l_iref:
                l_ax2[imat][1].plot([lx[iref]],[0],marker="x",c=get_c_elt(data_irrad.l_mat[iref]))
            ax3.set_ylabel(tex(r"\sigma_{rel} [\%]"), size=get_aff_size("s_xylabel"))
            if max((sig/v)*100)>1:
                ax3.set_ylim([0,4])
                l_pos = [1,2,3,4]
            else:
                ax3.set_ylim([0,1])
                l_pos = [0.2,0.4,0.6,0.8,1]
            ax3.set_yticks(l_pos)
            ax3.tick_params(labelsize=get_aff_size("s_xylabel")-8)
            if "Activity" in blabla:
                l_ax2[imat][1].set_ylabel(tex("Activity [Bq]"), size=get_aff_size("s_xylabel")-8)
            else:
                l_ax2[imat][1].set_ylabel(tex("RR [at/s]"), size=get_aff_size("s_xylabel")-8)
            l_ax2[imat][2].set_ylim([0, 1])
            l_ax2[imat][1].set_yscale("log")

        elif "val and sig" in mode:
            do_minus= not (( "already" in mode ) and (is_offset_cst)) # to avoid the -1 if already normalized
            if ylim_CE_arg:
                ymin_val2, ymax_val2 = ylim_CE_arg
            else:
                ymin_val=min([min(v-1*int(do_minus))*100,-10])
                ymax_val=max([max(v-1*int(do_minus))*100+5,10])
                ymin_val2= math.floor(ymin_val/10)*10 if (ymin_val-math.floor(ymin_val/10)*10)<5 else math.floor(ymin_val/10)*10+5
                ymax_val2= math.ceil(ymax_val/10)*10 if (math.ceil(ymax_val/10)*10-ymax_val)<5 else math.ceil(ymax_val/10)*10-5
            ylim, pos =[ymin_val2, ymax_val2], np.arange(ymin_val2,ymax_val2,10).tolist()     #Key: graph_lim , Modification of the graph ylim as some In-i C/E are not visible
            if len(pos)<3 : pos=np.arange(ymin_val2,ymax_val2,5).tolist()
            l_iref=[]
            for idosi in range(len(v)):
                lw=5 if n_case<10 else 1.5
                key_cea=data_irrad.l_case_csv[idosi][3:]
                if sig[idosi]*100<0.01: l_iref+=[idosi]
                if use_CEA_Cr_al and (idosi >= 9)and (idosi<17): #very special temporary case for al dosi with Cr
                    l_ax2[imat][1].errorbar([lx[idosi]], [[CEA_res["Cr_al"][idosi-9]*100]], [sig[idosi]*100],c=get_c_elt(data_irrad.l_mat[idosi]),linewidth=lw, alpha=1-0.8*float(CoC_mode))
                else:
                    l_ax2[imat][1].errorbar([lx[idosi]], [(v[idosi]-1*int(do_minus))*100], [sig[idosi]*100],c=get_c_elt(data_irrad.l_mat[idosi]),linewidth=lw, alpha=1-0.8*float(CoC_mode))
                if CoC_mode:
                    relunc = relunc_c if "Renormalized" in blabla else relunc_c_all
                    l_ax2[imat][1].errorbar([lx[idosi]], [(v[idosi]-1*int(do_minus))*100], [relunc[idosi]*100],c=get_c_elt(data_irrad.l_mat[idosi]),linewidth=lw, alpha=1)
                if (plot_CEA) and (key_cea in CEA_res.keys()) and  (idosi<9):
                    l_ax2[imat][1].errorbar([lx[idosi]+0.4], [CEA_res[key_cea][idosi]*100], [CEA_sig[key_cea][idosi]*100],c="g",marker=".",alpha=0.8)
                if (plot_CEA) and (key_cea in CEA_res.keys()) and (idosi>8)and (idosi<18):
                    l_ax2[imat][1].errorbar([lx[idosi]+0.4], [CEA_res[key_cea][idosi-9]*100], [CEA_sig[key_cea][idosi-9]*100],c="g",marker=".",alpha=0.8)
                if (plot_CEA) and (key_cea in CEA_res.keys()) and (idosi >= 18)and (idosi<27) and (key_cea+"_IN" in CEA_res.keys()):
                    l_ax2[imat][1].errorbar([lx[idosi]+0.4], [CEA_res[key_cea+"_IN"][idosi-18]*100], [CEA_sig[key_cea+"_IN"][idosi-18]*100],c="g",marker=".",alpha=0.8)
                separators(idosi, ylim)
            for iref in l_iref:
                l_ax2[imat][1].plot([lx[iref]],[0],marker="x",c=get_c_elt(data_irrad.l_mat[iref]))
            l_ax2[imat][1].set_ylabel(tex(r"Difference [\%]"), size=get_aff_size("s_xylabel")-8)
            l_ax2[imat][2].set_ylim([0, 1])
            l_ax2[imat][1].set_ylim(ylim)
            l_ax2[imat][1].set_yticks(pos)
            l_ax2[imat][1].plot(l_ax2[imat][0].get_xlim(),[0,0], c="gray",dashes=[5,3], zorder=-10)

        def aff(i0, i1, l, pos, fct_txt, fct_c, aff_if_alone=True, is_long=False,centring="center",large_txt=False, larger=False):
            l_cut = []
            size = get_aff_size("s_tick")*0.65
            if "chi" in l[0] or large_txt: size*=0.8
            if larger: size=get_aff_size("s_tick")
            dec = 0.3
            i0_save = i0
            for i in np.arange(i0,i1):
                if l[i] != l[i0]:
                    if (not is_long) or (i-i0>5):
                        if centring =="left":
                            posi=i0
                            tpos="left"
                        elif centring=="right":
                            posi=i-0.5
                            tpos="right"
                        else:
                            posi=0.5*(i0+i)-0.5
                            tpos="center"
                        l_ax2[imat][2].text(posi,pos-0.02, tex(fct_txt(i0)), va="bottom", ha=tpos, size=size)
                        l_ax2[imat][2].plot([i0-dec,i-1+dec],[pos,pos],c=fct_c(i0))
                    l_cut += [(i0,i)]
                    i0 = i
            if i0!=i0_save or aff_if_alone:
                if centring =="left":
                    posi=i0-1
                    tpos="left"
                elif centring=="right":
                    posi=i-0.5
                    tpos="right"
                else:
                    posi=0.5*(i0+i)-0.5
                    tpos="center"
                if (not is_long) or (i-i0>5):
                    l_ax2[imat][2].text(posi+1,pos-0.02, tex(fct_txt(i0)), va="bottom", ha=tpos, size=size)
                    l_ax2[imat][2].plot([i0-dec,i+1-1+dec],[pos,pos],c=fct_c(i0))
                l_cut += [(i0,i+1)]
            else:
                l_cut += [(i0,i+1)]
            return l_cut

        l_cut = aff(0, data_irrad.nb_dosi, data_irrad.l_mat_with_iso, 0.33, lambda i: data_irrad.l_mat_with_iso[i],  lambda i:get_c_elt(data_irrad.l_mat[i]), larger=False)
        for i0,i1 in l_cut:
            mt2tex = {102:r'\gamma', 12102:r'\gamma', 103: r'p',107: r'\alpha', 4: r"n'",11004:r"n'"}
            aff(i0,i1, data_irrad.l_mt, 0.05,  lambda i: mt2tex[int(data_irrad.l_mt[i])],  lambda i:(0,0,0), larger=False)
        l_lib = [d_lib[lib] if lib in d_lib else lib for lib in data_irrad.l_NDlib]
        l_lib2 = list(data_irrad.l_compo_plate_full_name)
        pdown = 1 if len(np.unique(l_lib2))>1 else 0
        if len(l_lib2) <80:
            if not Exp_only: aff(0,len(l_lib2), l_lib2, -0.5, lambda i: l_lib2[i],  lambda i:(0,0,0), False, True,centring="center", large_txt=True)
        if not Exp_only: aff(0,len(l_lib), l_lib, -0.4 - 0.6*int(pdown), lambda i: l_lib[i],  lambda i:(0,0,0), False, True,centring="left")
        if not Exp_only: aff(0,len(data_irrad.l_Activ_Energy), data_irrad.l_Activ_Energy, -2.1, lambda i: data_irrad.l_Activ_Energy[i],  lambda i:(0,0,0), True, True,centring="right")
        if len(l_chi2)==len(v) and not Exp_only:
            if len(l_chi2) <80: aff(0,len(l_chi2), l_chi2, -0.7, lambda i: l_chi2[i],  lambda i:(0,0,0), True, True,centring="left")
        l_ax2[imat][2].axis('off')

        l_ax2[imat][0].set_xticks([])
        l_ax2[imat][0].set_yticks([])
        l_ax2[imat][1].set_xticks([])
        l_ax2[imat][2].set_xticks([])

        l_ax2[imat][1].set_xlim(l_ax2[imat][0].get_xlim())
        l_ax2[imat][2].set_xlim(l_ax2[imat][0].get_xlim())
        if No_cov:l_ax2[imat][0].remove()

if Exp_only:
    Mega_plot(select_panels(d.panel_sets["exp"]))
    save_key+="Exp" if save_key=="" else "_Exp"
    plt.subplots_adjust(wspace=0.4,hspace=2.4)
else:
    Mega_plot(select_panels(d.panel_sets["main"]))

if CoC_mode:
    save_key+="CoC" if save_key=="" else "_CoC"


######## Save

os.makedirs(path_out, exist_ok=True)
if save_key != "":
    save_key = "_"+save_key
path_png = os.path.join(path_out, "irrad2hpge"+save_key+".png")
print ("export png", path_png)
fig.savefig(path_png, bbox_inches=('tight'), dpi=dpi)

# crops of the C/E panels, pixel values tuned for the default layout at dpi=400
if CoC_mode or not Exp_only:
    from PIL import Image
    im=Image.open(path_png)
    width,height=im.size
    if CoC_mode:
        im.crop((width-1.5*1548-10, height-2563-24, width-1, height-int(15/26*2563)-1)).save(path_png.replace(".png","_zoom.png"))
    else:
        if do_zoom:
            im.crop((width-1.5*1548-10, height-2563+40, width-1, height-1)).save(path_png.replace(".png","_zoom.png"))
        im.crop((width-2*1548+17, height-2563-100, width-1548-10, height-1)).save(path_png.replace(".png","_paper_zoom.png"))

if to_bool(do_show):
    plt.show()
