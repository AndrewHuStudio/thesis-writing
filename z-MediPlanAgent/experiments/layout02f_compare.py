"""Generate three directly comparable sheets from complete plan layers."""
from argparse import ArgumentParser
from pathlib import Path
from statistics import mean

from experiments.layout02f_sheets import text, rect, TEAL, RED, INK
from experiments.layout02f_run import F,read
from experiments.layout02f import NAMES

ORDER = {23:["street","lobby","court","axis","staff","cross"],
         63:["02B","street","lobby","court","axis","staff","nodes","cross"],
         154:["axis","staff","court","nodes","wings","cross"]}


def comparison(root,n):
    data = [r for r in read(root/"metrics.json") if r["n"]==n]
    cols = len(ORDER[n])//2
    width = 4000/cols
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 4200 2970" '
           'font-family="Microsoft YaHei,sans-serif">',rect(0,0,4200,2970,"white"),
           text(110,126,"MEDIPLAN    /    LAYOUT 02F      +      组织比较",34,TEAL,weight=700),
           text(110,248,f"{n} 实例   ·   同场地，同尺度",78,weight=700),
           text(4075,140,"人工实验场景    /    图形取 2026，数据取五次复验均值",36,INK,"end"),
           text(4075,229,"每组数字依次为走廊面积、患者室内均程、含接驳均程",35,TEAL,"end"),
           rect(110,312,3960,4,TEAL)]
    for i,mode in enumerate(ORDER[n]):
        x = 100+width*(i%cols)
        y = 390+(i//cols)*1160
        old = mode=="02B"
        folder = root/str(n)/("control" if old else "pilot")/mode/("archive" if old else "2026")
        raw = (folder/"plan.svg").read_text(encoding="utf-8")
        layer = raw[raw.index('<g clip-path="url(#map)">'):raw.index('<rect x="3500"')].replace(
                '<g clip-path="url(#map)">','<g>')
        stats = [r for r in data if r["phase"]==("control" if old else "main") and r["mode"]==mode]
        vals = [mean(r[k] for r in stats) for k in ("corridor","patient","patient_outside")]
        count = sum(r["passed"] for r in stats)
        status = "旧版单次" if old else f"{count} / 5"
        out += [text(x+30,y+62,f"{i+1:02}    "+NAMES.get(mode,"02B 原案"),48,weight=700),
                text(x+width-45,y+62,status,41,TEAL if count or old else RED,"end",650),
                f'<svg x="{x+10}" y="{y+98}" width="{width-30}" height="815" viewBox="60 324 3410 2250">',
                layer,'</svg>',text(x+width/2,y+997,"    /    ".join(f"{v:.1f}" for v in vals),45,INK,"middle",600),
                rect(x+30,y+1074,width-70,2,"#a2b9b6")]
    out.append(text(110,2840,"红三角指向外门。分数为通过本轮组合检查的次数，不代表规范合规。房名、开口和路径详见分图。",33))
    out.append(text(4075,2840,"面积 m²     距离 m      /      Y ↑",32,TEAL,"end"))
    out.append("</svg>")
    (root/f"compare-{n}.svg").write_text("".join(out),encoding="utf-8")


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("root",type=Path,nargs="?",default=F)
    for key in ORDER:
        comparison(parser.parse_args().root,key)
