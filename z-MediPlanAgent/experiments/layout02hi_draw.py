"""Read only reviewed, eligible floors. Crop marks are viewports, not generation inputs."""
import sys
from experiments.layout02hf_audit import ACCEPTANCE,read,save
from experiments.layout02hh_draw import Sheets


class Album(Sheets):
    def text(self,x,y,value,*args,**kwargs):
        return super().text(x,y,value.replace('02H-H','02H-I'),*args,**kwargs)


def draw(root):
    scores=read(root/'evaluation.json')
    chosen=read(root/'selection.json')['C']['selected']
    book=Album(root,root,'I','深圳大学学府医院')
    sections=[('急诊入口与内院',(694,98,1622,729)),
              ('儿科入口与诊疗区',(1532,99,2505,861)),
              ('中央医疗街与两侧门厅',(700,735,2495,1290)),
              ('影像诊疗区与药房',(695,1075,2070,2150)),
              ('体检中心与门诊诊疗区',(1080,1050,2504,2065)),
              ('双入口与庭院接驳',(1735,1190,2504,1690))]
    eligible=[k for k,v in scores.items() if not v['reference'] and not v['hard']]
    seen=set()
    for key in [chosen,*eligible]:
        if key in seen or key not in eligible:
            continue
        same=[j for j in eligible if scores[j]['geometry_sha256']==scores[key]['geometry_sha256']]
        seen.update(same)
        alias=' · '.join(same)
        book.sheet(key,alias)
        for name,region in sections:
            book.sheet(key,alias,region,name)
    book.save()
    save(root/'sheets.json',book.record)
    print(book.i,max(len(t['small']) for t in book.record))


if __name__=='__main__':
    draw(ACCEPTANCE/sys.argv[1])
