import dartwork_mpl as dm, matplotlib.pyplot as plt
from pathlib import Path
OUT=Path(__file__).parent
dm.style.use("scientific"); plt.rcParams["font.family"]=["Noto Sans CJK KR","DejaVu Sans"]; plt.rcParams["axes.unicode_minus"]=False
TEAL,VIOLET,INK,GREY,ORANGE="tw.teal600","tw.violet600","oc.gray8","oc.gray5","tw.orange600"
# label, literature segments [(lo,hi,kind)], typical, archive (p10,p50,p90) or None, current or None
R=[("공기 코일",None),
 ("실외 코일 · 증발 (난방)",[(4.0,6.6,"m")],5.0,(3.5,5.0,6.8),4.8),
 ("실외 코일 · 응축 (냉방)",[(2.2,6.4,"m")],4.5,(3.9,6.0,8.4),None),
 ("실내 코일 · 증발 (냉방, 습코일)",[(7.7,10.6,"m")],9.0,(7.5,9.1,10.1),None),
 ("실내 코일 · 응축 (난방)",[(6.0,15.7,"m")],9.0,(9.6,14.0,18.3),6.25),
 ("냉매–액체",None),
 ("판형 응축기",[(1.95,5.1,"m"),(2.0,7.7,"m"),(7.2,7.2,"g")],None,(2.4,5.0,6.4),4.0),
 ("판형 증발기",[(1.7,11.2,"m"),(7.2,7.2,"g")],7.2,(4.1,6.0,6.7),None),
 ("이중관 응축기",[(3.6,4.4,"g")],None,(5.1,8.1,12.5),None),
 ("이중관 증발기",[(5.1,7.2,"g")],None,(3.6,5.2,7.6),None),
 ("저탕조 코일 (펌프 없음)",None),
 ("감싸기형 (가열 끝 무렵)",[(9.0,15.4,"m")],10.0,None,None),
 ("침수형, 큰 코일",[(3.2,11.8,"m")],None,None,None),
 ("침수형, 소형 묶음",[(14.0,22.3,"m")],None,None,None)]
fig,ax=plt.subplots(figsize=dm.figsize("17cm","11cm"))
y=0; ticks=[]; labels=[]
for row in R:
    if row[1] is None and len(row)==2:
        y-=0.35; ax.text(-0.3,y,row[0],fontsize=dm.fs(-0.5),fontweight="bold",color=INK,ha="left",va="center",transform=ax.get_yaxis_transform()); y-=0.75; continue
    lab,segs,typ,arc,cur=row
    off=[-0.12,0.0,0.12][:len(segs)] if len(segs)>1 else [0.0]
    for (lo,hi,k),o in zip(segs,off):
        c=TEAL if k=="m" else VIOLET
        if hi>lo: ax.plot([lo,hi],[y+o]*2,color=c,lw=4.5,alpha=0.55,solid_capstyle="butt")
        else: ax.plot([lo],[y+o],"s",color=c,ms=5)
    if typ is not None: ax.plot([typ],[y],"o",color=INK,ms=5.5,mfc="white",mew=1.4,zorder=5)
    if arc: ax.plot([arc[0],arc[2]],[y-0.3]*2,color=GREY,lw=1.2); ax.plot([arc[1]],[y-0.3],"|",color=GREY,ms=8,mew=1.6)
    if cur is not None: ax.plot([cur],[y],"D",color=ORANGE,ms=5.5,zorder=6)
    ticks.append(y); labels.append(lab); y-=1
ax.set_yticks(ticks); ax.set_yticklabels(labels,fontsize=dm.fs(-1)); ax.tick_params(axis="y",length=0)
ax.set_xlim(0,23); ax.set_xlabel("냉매–유체 대수평균 온도차, LMTD [K]  (저탕조: 응축온도 − 탱크 온도)")
ax.grid(axis="x",color="oc.gray2",lw=0.6); ax.set_axisbelow(True)
from matplotlib.lines import Line2D
h=[Line2D([],[],color=TEAL,lw=4.5,alpha=0.55,label="문헌: 측정값과 측정에서 유도한 값"),
   Line2D([],[],color=VIOLET,lw=4.5,alpha=0.55,marker="s",ms=5,label="문헌: 제조사 관례·정격표"),
   Line2D([],[],ls="",marker="o",mfc="white",mec=INK,mew=1.4,ms=5.5,label="문헌 대표값 (조사 판단)"),
   Line2D([],[],color=GREY,lw=1.2,marker="|",ms=8,label="TMHP 아카이브 10–50–90 %"),
   Line2D([],[],ls="",marker="D",color=ORANGE,ms=5.5,label="현재 TMHP 기본값 (9 kW 기기 정격점)")]
ax.legend(handles=h,loc="upper right",fontsize=dm.fs(-1.8),frameon=True)
dm.simple_layout(fig,margin=dm.pt(4)); fig.savefig(OUT/"fig_hx_dt_evidence.png",dpi=220)
