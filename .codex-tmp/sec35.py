from docx import Document
from docx.shared import Pt,Cm
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import json;rs=json.load(open('m-GCN模型/experiments/phase09-independent/analysis/results-by-seed.json'));a=rs['20261207']['MLP'];
import json;v=json.load(open('m-GCN模型/experiments/phase09-independent/analysis/summary.json'));
d=Document()
s=d.sections[0]
s.page_width=Cm(21)
s.page_height=Cm(29.7)
s.left_margin=s.right_margin=Cm(2.6)
s.top_margin=s.bottom_margin=Cm(2.5)
def para(t,kind='',new=False):
    p=d.add_paragraph()
    f=p.paragraph_format
    f.page_break_before=new
    f.space_before=Pt(5 if kind else 0)
    f.space_after=Pt(4 if kind else 0)
    f.line_spacing=Pt(19 if kind=='c' else 21)
    if kind=='c':p.alignment=1
    if not kind:f.first_line_indent=Pt(24)
    font(p.add_run(t),10.5 if kind=='c' else 12,kind=='h')
def font(r,size,b=False):
    r.font.name='Times New Roman'
    r.font.size=Pt(size)
    r.bold=b
    r._element.rPr.rFonts.set(qn('w:eastAsia'),'黑体' if b else '宋体')
def table(title,rows,widths):
    para(title,'c')
    t=d.add_table(rows=0,cols=len(widths))
    t.autofit=False
    for c,w in zip(t.columns,widths):c.width=Cm(w)
    for i,row in enumerate(rows):
        for c,x in zip(t.add_row().cells,row):
            p=c.paragraphs[0]
            p.alignment=1
            p.paragraph_format.space_after=Pt(0)
            p.paragraph_format.line_spacing=Pt(21)
            font(p.add_run(x),10.5,i==0)
            bb=OxmlElement('w:tcBorders')
            for key in (['top','bottom'] if not i else ['bottom'] if i==len(rows)-1 else []):
                z=OxmlElement('w:'+key)
                z.set(qn('w:val'),'single')
                z.set(qn('w:sz'),'6' if not i and key=='bottom' else '12')
                bb.append(z)
            c._tc.get_or_add_tcPr().append(bb)
m=v['means']
def pct(x):return f'{x:.2%}'
para('在实际设计中，平面拓扑智能体需要从同一张平面的全部空间对中选出少量关系，供设计者核查。为模拟这一过程，本文进一步统计固定候选数量下的已知连通关系召回率。设一张平面含有 N 个空间，按预测得分由高到低排列全部无序空间对，取前 N 对作为候选。若末位有多个空间对同分，则将剩余名额平均分配给这些空间对。')
para('将各张平面入选的已知连通关系数相加，除以测试集的已知连通关系总数，得到微平均召回率。另按建筑案例来源分别计算召回率，再对各来源取算术平均，得到来源宏平均召回率。前者反映全部已知关系的覆盖程度，后者赋予每个来源相同的权重。未标注的空间对参与排序，单独统计其占用的候选名额。')
para('（3）已标注空间对的分类与排序结果','h')
para('测试集的12张平面共形成92,838个候选空间对。其中，1,207对已确认直接相通，1,927对已确认不直接相通，其余89,704对的连通状态尚未确定。表3-10仅统计前两类共3,134个空间对。')
table('表3-10  三种方法在已标注空间对上的预测结果',[['预测方法','精确率','召回率','F1值','AP','ROC-AUC']]+[[k]+[pct(sum(r[k]['binary'][x] for r in rs.values())/3) for x in ['precision','recall','f1','average_precision','roc_auc']] for k in m],[3.2,2.5,2.5,2.3,2.3,3])
para('以原始得分0为界，GCN识别出93.34%的已知连通关系，召回率最高。但在1,927个已知不直接相通的空间对中，GCN平均将约844对判为相通，Frequency仅误判475对。两者的精确率相差11.87个百分点。若将超过阈值的关系全部写入拓扑图，GCN较高的召回率也会带来更多需要剔除的连接。')
para('MLP的F1值比Frequency高0.57个百分点，AP则高出17.85个百分点。两种方法在固定阈值下的综合表现接近，但在已标注的空间对中，MLP更能将直接相通的空间对排在前列。加入尚未判明连通状态的空间对后，这一排序优势能否保留，还取决于哪些关系占据了有限的候选名额。')
para('（4）候选数量对连通关系召回率的影响','h',True)
para('每张平面选取前 N 对时，12张测试平面共提供1,151个候选名额。Frequency平均命中约190对已知连通关系，MLP和GCN分别命中约145对和101对。此时，Frequency在全部已知连通关系中覆盖的比例最高，而按建筑来源等权计算时，MLP的召回率最高（表3-11）。')
table('表3-11  每张平面选取前 N 对时的候选关系评价结果',[['预测方法','微平均召回率','来源宏平均召回率','已标注对精确率','未标注对占比']]+[[k]+list(map(pct,[a['budgets']['1']['recall'],a['source_macro_recall'],a['budgets']['1']['precision'],a['budgets']['1']['unknown_share']])) for k,a in m.items()],[2.6,3,3.8,3.4,3])
para('以MLP为例，入选空间对中有81.84%的连通状态尚未确定。表中69.15%的精确率仅针对其余可核查的空间对，不能据此推算整份候选清单中有多少关系可以直接采用。同理，未标注的候选也不能一概视为误判。')
p=d.add_paragraph()
p.alignment=1
p.add_run().add_picture('m-GCN模型/docs/figures/gcn-09-independent-budgets.png',width=Cm(15.7))
para('图3-9  不同候选数量下的已知关系召回率、已标注对精确率与未标注对占比','c')
para('如图3-9所示，候选数量从0.5N增至10N，三种方法的已知关系召回率均随之提高，Frequency在六档取值下均排在首位。将名额从 N 增至2N，Frequency的召回率由15.73%升至25.48%。继续增至10N，召回率达到56.88%，仍有四成以上的已知连通关系未被选中。仅靠延长候选清单，难以补全一张平面的通行关系。')
para('在相同的输入特征和解码方式下，GCN在 N 个名额内的微平均召回率比MLP低3.65个百分点。按建筑来源配对重采样，差值的95%分位区间为−6.02至−1.43个百分点。在本组样本和先验图构建方式下，引入邻域信息未能提高候选关系的整体覆盖率。')
para('（5）不同平面类型与空间用途组合的预测差异','h',True)
para('A类医院整层平面仅占测试集的5张，却包含889对已知连通关系，占全部已知正例的73.65%。因此，整层平面上的预测结果对微平均召回率影响较大。分类型统计可见，Frequency在A类平面上领先，MLP则在B类和C类平面上取得较高的召回率（表3-12）。')
keys=['A','B','C','same_zone','known_cross_zone','missing_zone']
table('表3-12  每张平面选取前 N 对时各类平面及功能分区关系的已知正例召回率',[['分组','已知正例数','Frequency','MLP','GCN']]+[[label,str(m['GCN']['strata'][k]['positive'])]+[pct(a['strata'][k]['recall']) for a in m.values()] for label,k in zip(['A类  医院整层平面','B类  独立门诊及诊疗组团','C类  小型诊所及局部空间','同一功能分区','不同功能分区','功能分区信息缺失'],keys)],[5.4,2.6,2.8,2.5,2.5])
para('进一步按空间用途组合核查发现，有142对已知连通关系涉及用途未明确的空间与走廊。Frequency对这组关系的召回率为60.50%，MLP仅为6.64%。保持原有排名和入选名单不变，单独统计其余1,065对已知连通关系，Frequency与MLP的召回率分别为9.76%和12.71%。可见，Frequency的总体领先与这组关系密切相关。这里缺失的是空间用途，两个空间是否直通已有明确标注。')
para('从功能分区看，Frequency对同一分区内的关系召回率最高，MLP对跨分区关系的召回率达到34.14%。在功能分区信息缺失的429对已知连通关系中，GCN居首，召回率为14.98%。这一结果为考察邻域信息的补充作用提供了线索。由于各组的空间用途和样本构成不同，尚不能将差异归因于图卷积对缺失信息的补偿。')
para('（6）预测结果在空间拓扑设计中的应用','h')
para('以患者从入口前往诊室为例，设计要求中的“可到达”允许患者经过走廊和候诊空间。模型预测的却是两个空间能否直接相通。即使入口与诊室的得分较高，平面拓扑智能体仍需核对两者之间是否允许直通。若任务书要求患者经候诊区进入诊室，智能体还需逐间检查诊室与候诊区的联系，补查候选清单遗漏的必要连接。')
para('据此，第四章将模型输出作为待核查的空间对，保留两端的空间编号、预测方法与得分。智能体依据任务书确认必要连接和禁止直通的关系，再对其余候选进行取舍。GCN可为分区信息不完整的空间提供补充建议，其实际作用还需通过相同设计任务下的拓扑方案对照加以检验。')
d.save('w-论文正文/空间连通关系预测实验与结果分析（续稿）.docx')
