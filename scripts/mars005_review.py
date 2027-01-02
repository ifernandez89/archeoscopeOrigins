"""Recheck grid fit from rounded MARS-005B coordinates and the actual 35 HRSC detections."""
import json
from pathlib import Path
import numpy as np
from scipy import ndimage as nd
from scipy.stats import beta
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

base=Path('benchmarks/mars005')
out=base/'review'
out.mkdir(exist_ok=True)
data=json.loads((base/'mars005b_mounds.json').read_text())
regions=json.loads((base/'mars005c_comparative.json').read_text())['regions']
labels='DBEAGPO'
m=data['mounds_hrsc_12m']
pos=np.array([complex(m[k]['da4_j']-535,3665-m[k]['da4_i'])*.05 for k in labels])
grid=np.array([3,4,2,4,2,0,1])+1j*np.sqrt(2)*np.array([0,0,1,1,2,2,3.5])
def fit(x,y):
    a=np.vdot(x-x.mean(),y-y.mean())/np.vdot(x-x.mean(),x-x.mean())
    pred=y.mean()+a*(grid-x.mean())
    return pred,abs(a)
def evaluate(x,y):
    pred,s=fit(x,y)
    residual=abs(pred[:len(y)]-y)
    return np.sqrt(np.mean(residual**2)),s

raw=np.fromfile(base.parent/'mars002/nd4.bin','uint8').reshape(3500,6344)
area=raw[1400:2160:2,2140:3300:2].astype(float)
dog=nd.gaussian_filter(area,3)-nd.gaussian_filter(area,12)
i,j=np.where((dog==nd.maximum_filter(dog,18))&(dog>=np.percentile(dog,98.5)))
pts=(j+1j*(380-i))*.025
assert len(pts)==35
nearest=abs(pos[:,None]-pts).min(axis=1)*1000
best={6:(np.inf,),7:(np.inf,)}
for i,u in enumerate(pts):
    for j,v in enumerate(pts):
        if not 2<=abs(u-v)<=8: continue
        pred=u+(grid-grid[2])*(v-u)/2
        choice=[i,j]
        for k in [0,1,4,5,6]:
            d=abs(pts-pred[k])
            d[choice]=np.inf
            choice.append(int(d.argmin()))
        y=pts[np.array(choice)[[2,3,0,1,4,5,6]]]
        for n in (6,7):
            rms,s=evaluate(grid[:n],y[:n])
            if rms/s<best[n][0]:
                best[n]=(float(rms/s),float(rms*1000),list(map(float,abs(y[:n]-pos[:n])*1000)))
results={'nearest_detection_m':dict(zip(labels,nearest.tolist())),'auto_best_rel_rms_m_offsets':best}
keep=nearest<100
idx=abs(pos[keep,None]-pts).argmin(axis=1)
assert len(set(idx))==5
predict,_=fit(grid[keep],pts[idx])
results['five_matched_predict_m']={k:float(abs(predict[i]-pos[i])*1000) for i,k in enumerate(labels) if not keep[i]}
print(results['five_matched_predict_m'])
for n in (6,7):
    rms,s=evaluate(grid[:n],pos[:n])
    loo=[]
    for k in range(n):
        mask=np.arange(n)!=k
        pred,_=fit(grid[:n][mask],pos[:n][mask])
        loo.append(float(abs(pred[k]-pos[k])*1000))
    results[str(n)]={'rms_m':float(rms*1000),'unit_m':float(s*1000),'omitted_m':dict(zip(labels,loo))}
    assert abs(rms*1000-(129 if n==6 else 197.9))<.5
results['mc35_95pct_interval_one_hit']=list(beta.ppf([.025,.975],[1,2],[300,299])*100)
results['mc35_upper95_zero_hits']=float(100*(1-.05**(1/300)))
(out/'checks.json').write_text(json.dumps(results,indent=2))
print(results)

ink='#162941'
teal='#007b77'
red='#ba471f'
gray='#597085'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'text.color':ink,'axes.labelcolor':gray,'xtick.color':gray,'ytick.color':ink,'axes.spines.top':False,'axes.spines.left':False,'axes.spines.right':False,'axes.edgecolor':'#c7d0d8'})
fig=plt.figure(figsize=(13,10),facecolor='white')
fig.text(.065,.952,'Cydonia   /   ¿Qué predice la grilla √2?',size=23,weight='bold')
fig.text(.065,.916,'MARS-005B    ·    Mars Express, órbita 3253    /    HRSC 12,5 m por píxel    /    Norte arriba',color=gray,size=12)
ax=fig.add_axes([.065,.345,.87,.54])
ax.imshow(area,cmap='gray',extent=[0,14.5,0,9.5],vmin=np.percentile(area,1),vmax=np.percentile(area,99),aspect='equal')
ax.scatter(pts.real,pts.imag,edgecolors='#62ffff',facecolors='none',s=108,lw=1.3)
pr,_=fit(grid[:6],pos[:6])
for seq in [[5,4,2,3,1,0,2],[3,0],[4,6,5]]:
    line=pr[seq]
    ax.plot(line.real,line.imag,'--' if 6 in seq else '-',color='#ffd567',lw=1.6)
ax.scatter(pr.real,pr.imag,c='#ffd567',marker='+',s=145,lw=2)
ax.scatter(pos.real,pos.imag,s=27,c='white',edgecolor=ink)
for k,p in zip(labels,pos):
    ax.text(p.real,p.imag+.41,k,ha='center',va='center',weight='bold',color='white',bbox=dict(boxstyle='round,pad=.18',fc=ink,ec='none'))
ax.set(xlabel='Distancia horizontal (km)',ylabel='Distancia vertical (km)')
ax.text(.02,.025,'○  Detector automático      •  Centro visual      +  Grilla ajustada sin O',transform=ax.transAxes,color='white',bbox=dict(fc=ink,ec='none',pad=5))
ax=fig.add_axes([.09,.085,.45,.164])
ax.set_title('Error al ocultar un punto y ajustar los otros seis',loc='left',pad=10,weight='bold',fontsize=11)
errs=results['7']['omitted_m']
keys=sorted(errs,key=errs.get)
bars=ax.bar(keys,[errs[k] for k in keys],color=[red if k in 'PO' else teal for k in keys],width=.65)
ax.bar_label(bars,fmt='%.0f m',padding=3)
ax.set_ylim(0,730)
ax.set_yticks([])
fig.text(.59,.224,'El ajuste depende de los puntos elegidos',weight='bold',size=12)
fig.text(.59,.175,'El detector recupera 5 de 7 centros a menos de 100 m.\nPara B y O, el candidato más cercano está a más de 1,3 km.',linespacing=1.5)
fig.text(.59,.104,'Error relativo con seis puntos\n5,15 % con etiquetas históricas   /   15,99 % en la búsqueda\nautomática sobre 35 detecciones.',linespacing=1.5,color=gray)
fig.savefig(out/'grilla.png',dpi=165)
fig.savefig(out/'grilla.pdf')
fig,axes=plt.subplots(1,2,figsize=(12,5.7))
fig.subplots_adjust(left=.215,right=.94,bottom=.235,top=.71,wspace=.28)
fig.text(.045,.89,'Cydonia frente a seis regiones marcianas',size=21,weight='bold')
fig.text(.045,.816,'MARS-005C    /    MOLA, 463 m por píxel    ·    Menor error indica mayor simetría bilateral.',size=11,color=gray)
regions.sort(key=lambda r:r['symmetry']['median_sym_2km'])
for ax,key,title in zip(axes,['median_sym_2km','best_sym_2km'],['Error mediano de los relieves','Menor error individual']):
    ax.set_title(title,loc='left',weight='bold',pad=12)
    for i,a in enumerate(regions):
        x=a['symmetry'][key]
        color=red if a['is_target'] else teal
        ax.hlines(i,0,x,color='#cfdee1',lw=4)
        ax.scatter(x,i,color=color,s=65)
        ax.text(x+.003,i,f'{x:.4f}'.replace('.',','),va='center',color=color)
    ax.set_yticks(range(7),[a['label'].replace(' (Objetivo)','')+'  ·  '+str(a['symmetry']['n_peaks_ge150m']) for a in regions] if ax==axes[0] else ['']*7)
    ax.set_ylim(6.6,-.6)
    ax.set_xlim(0,.105 if ax==axes[0] else .06)
    ax.tick_params(axis='y',length=0)
fig.text(.045,.075,'La cifra junto a cada región indica el número de picos. Las ventanas tienen entre 6 y 75 picos, lo que afecta a los extremos.\nEste análisis regional no evalúa la grilla de montículos a escala HRSC.',color=gray,linespacing=1.5)
fig.savefig(out/'regiones.png',dpi=165)
fig.savefig(out/'regiones.pdf')
