"""Plot calibrated pixel positions on the original ND4 digital counts."""
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mars005_review import raw,idx,pts,grid,keep,fit,pos,labels,out

p,_=fit(grid[keep],pts[idx])
b=labels.index('B')
error=1000*abs(p[b]-pos[b])
assert 80<error<82
fig,axs=plt.subplots(1,2,figsize=(14,7),gridspec_kw={'width_ratios':[1.75,1]})
fig.patch.set_facecolor('#101922')
fig.subplots_adjust(left=.035,right=.965,top=.80,bottom=.18,wspace=.045)
def text(x,y,s,size=11,color='#c9dae6'):
    fig.text(x,y,s,color=color,fontsize=size)
text(.035,.907,'CYDONIA   /   ¿Dónde cae el punto B?',23,'white')
text(.035,.85,'Mars Express    ·    HRSC ND4    /    Órbita 3253    /    22 JUL 2006    /    12,5 m por píxel    /    Norte arriba')
# Coordinates relative to DA4 (535,3665), using the ND4 and DA4 projection offsets.
for ax in axs:
    ax.imshow(raw[1400:2160,2140:3300],extent=(-.025,14.475,.025,9.525),
              cmap='gray',vmin=30,vmax=168,interpolation='nearest')
    ax.set_axis_off()
    ax.set_aspect('equal')
a,z=axs
a.set(xlim=(.35,14.45),ylim=(.65,8.65))
for seq in [[5,4,2,3,1,0,2],[3,0]]:
    a.plot(p[seq].real,p[seq].imag,'--',color='#ffcd65',lw=1)
a.scatter(pts[idx].real,pts[idx].imag,s=150,facecolors='none',edgecolors='#55f4f5',lw=1.6)
for k in 'PGEAD':
    t=pos[labels.index(k)]
    a.text(t.real,t.imag+.4,k,ha='center',color='white',bbox=dict(fc='#101922',ec='none',pad=2))
for ax in axs:
    ax.scatter(p[b].real,p[b].imag,s=160,color='#ffca50',marker='+',lw=2)
    ax.scatter(pos[b].real,pos[b].imag,s=160,facecolors='none',edgecolors='white',lw=1.4)
a.text(pos[b].real,pos[b].imag+.43,'B',color='#ffdf8e',ha='center',weight='bold')
z.set(xlim=(13.05,14.25),ylim=(2.05,3.25))
for ax,x,y,l,label in [(a,.8,1,2,'2 km'),(z,13.1,2.12,.2,'200 m')]:
    ax.plot([x,x+l],[y,y],color='white',lw=2)
    ax.text(x,y+.042*l,label,color='white',va='bottom')
z.text(13.11,3.13,f'B   /   {error:.0f} m de diferencia',color='white',bbox=dict(fc='#101922',ec='none'))
text(.035,.126,'○   Cinco detecciones asociadas a P, G, E, A y D',12,'#55f4f5')
text(.445,.126,'+   B calculado',12,'#ffcd65')
text(.665,.126,'○   B histórico, referencia visual',12,'white')
text(.035,.068,'Prueba retrospectiva de la grilla √2. El detector de brillo no seleccionó B.    ·    ESA / DLR / FU Berlin    ·    ArcheoScope MARS-005')
for ext in ['png','pdf']:
    fig.savefig(out/('punto-b.'+ext),dpi=210)
