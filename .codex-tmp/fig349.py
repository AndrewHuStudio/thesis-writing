import json;rs=json.load(open('m-GCN模型/experiments/phase09-independent/analysis/results-by-seed.json'));a=rs['20261207']['MLP'];
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
mpl.rcParams.update({'font.family':['Arial','Microsoft YaHei'],'font.size':10,'axes.spines.top':False,'axes.spines.right':False,'axes.edgecolor':'#89939c','axes.linewidth':.7,'axes.labelcolor':'#273746','xtick.color':'#364758','ytick.color':'#364758','xtick.major.size':0,'ytick.major.size':0,'svg.fonttype':'path','pdf.fonttype':42})
fig=plt.figure(figsize=(8.3,5.95))
ax=fig.add_axes([.067,.59,.915,.302])
pr=fig.add_axes([.075,.09,.388,.337])
roc=fig.add_axes([.59,.09,.388,.337])
colors=['#285B91','#008778','#CD582C']
names=list(rs['20261207'])
def setup(ax):
    ax.grid(axis='y',color='#dbe2e8',lw=.6)
    ax.set_axisbelow(True)
    ax.set_ylim(0,1.065)
    ax.set_yticks(np.arange(6)*.2,[str(x) for x in range(0,101,20)])
for a in [ax,pr,roc]:setup(a)
ax.set_ylabel('指标值（%）')
ax.set_xlim(-.51,4.51)
ax.set_xticks(range(5),['精确率','召回率','F1 值','AP','ROC-AUC'])
ax.axvline(2.5,color='#aabaC5',ls='--',lw=.9)
for a,x,y,t in [(ax,.016,.96,'（a）五项评价指标'),(pr,.018,.478,'（b）精确率–召回率曲线'),(roc,.534,.478,'（c）ROC 曲线')]:
    fig.text(x,y,t,size=11.5,weight='bold',color='#162d44',va='center')
for ax2,label,yl in [(pr,'召回率（%）','精确率（%）'),(roc,'假正例率（%）','真正例率（%）')]:
    ax2.set_xlabel(label)
    ax2.set_ylabel(yl)
    ax2.set_xlim(0,1)
    ax2.set_xticks(np.arange(6)*.2,[str(x) for x in range(0,101,20)])
roc.plot([0,1],[0,1],color='#9ba8b5',lw=1,ls='--')
for i,k in enumerate(names):
    b=[d[k]['binary'] for d in rs.values()]
    vals=[np.mean([z[t] for z in b]) for t in ['precision','recall','f1','average_precision','roc_auc']]
    print(k,vals)
    bars=ax.bar(np.arange(5)+.285*(i-1),vals,.24,label=k,color=colors[i])
    ax.bar_label(bars,labels=[f'{v*100:.2f}' for v in vals],padding=2,fontsize=8.8,color='#162d44')
    curves=[z['curve'] for z in b]
    R=np.arange(1,1208)/1207
    P=np.mean([np.array(c['precision'][1:])[np.searchsorted(c['recall'][1:],R)] for c in curves],axis=0)
    assert abs(P.mean()-vals[3])<1e-7
    pr.stairs(P,np.r_[0,R],baseline=None,color=colors[i],lw=1.55)
    X=np.unique(np.concatenate([c['fpr'] for c in curves]))
    def interp(c):
        x,y=map(np.array,(c['fpr'],c['recall']))
        lo=np.searchsorted(x,X)
        hi=np.searchsorted(x,X,side='right')-1
        v=np.interp(X,x,y)
        return np.stack([np.where(x[lo]==X,y[lo],v),np.where(x[hi]==X,y[hi],v)],axis=1).flatten()
    Y=np.mean([interp(c) for c in curves],axis=0)
    assert abs(np.trapz(Y,X.repeat(2))-vals[4])<1e-7
    roc.plot(X.repeat(2),Y,color=colors[i],lw=1.55)
fig.legend(loc='center right',bbox_to_anchor=(.995,.96),frameon=False,ncol=3,handlelength=1.45,handletextpad=.55,columnspacing=1.8)
for ext in ['png','svg','pdf']:fig.savefig('w-论文正文/图3-9 三种方法的空间连通关系预测性能对比.'+ext,dpi=600)
im=Image.open('w-论文正文/图3-9 三种方法的空间连通关系预测性能对比.png')
im.thumbnail((850,650))
im.save('.codex-tmp/check349.png')
