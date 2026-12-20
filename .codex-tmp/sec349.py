from docx import Document
from docx.shared import Pt,Cm
from docx.oxml.ns import qn
d=Document()
s=d.sections[0]
s.page_width=Cm(21)
s.page_height=Cm(29.7)
s.left_margin=s.right_margin=Cm(2.5)
s.top_margin=s.bottom_margin=Cm(2.45)
def para(t,kind=''):
    p=d.add_paragraph()
    fmt=p.paragraph_format
    fmt.space_after=Pt(4 if kind else 0)
    fmt.line_spacing=Pt(18 if kind=='c' else 20)
    if kind=='c':p.alignment=1
    else:fmt.first_line_indent=Pt(24)
    r=p.add_run(t)
    r.font.name='Times New Roman'
    r._element.rPr.rFonts.set(qn('w:eastAsia'),'黑体' if kind=='h' else '宋体')
    r.font.size=Pt(10.5 if kind=='c' else 12)
    r.bold=kind=='h'
para('（3）空间连通关系预测结果与分析','h')
para('测试集的12张平面中，已标注的3,134个空间对包括1,207对直接相通的空间和1,927对不直接相通的空间。三种方法的预测结果如图3-9所示。')
p=d.add_paragraph()
p.alignment=1
p.paragraph_format.space_before=Pt(6)
p.paragraph_format.space_after=Pt(2)
p.add_run().add_picture('w-论文正文/图3-9 三种方法的空间连通关系预测性能对比.png',width=Cm(16))
para('图3-9  三种方法的空间连通关系预测性能对比','c')
para('由图3-9（a）可见，以原始得分0为分类阈值时，Frequency的精确率最高，达到69.18%。GCN的召回率最高，达到93.34%，但其精确率仅为57.31%。与MLP相比，GCN平均多识别出约14对直接相通的空间，但误判为相通的空间对也多出约307对。MLP兼顾了精确率与召回率，F1值最高，为78.15%。')
para('在空间拓扑设计中，设计者往往优先核查得分较高的空间对。由图3-9（b）可见，当召回率首次达到50%时，MLP、GCN和Frequency的平均精确率分别为81.43%、77.38%和71.57%。随着召回率提高至80%左右，三者的精确率逐渐接近。图3-9（c）显示，在假正例率低于10%的区间内，MLP也能识别出更多直接相通的空间对。其AP和ROC-AUC分别为82.90%和88.69%，均居首位。')
para('实际生成拓扑时，未标注的空间对也参与排序。为评价平面拓扑智能体在有限核查条件下可获得的连通信息，下文进一步比较三种方法在候选数量相同时对已知连通关系的覆盖程度。')
d.save('w-论文正文/3.4.4（3）空间连通关系预测结果与分析.docx')
