"""Same seven spaces in the 80-room pharmacy conflict. No exterior travel drawn."""
from pathlib import Path
import json
import sys
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from layout_engine.fit_detail import cuts

ink = "#223743"
muted = "#506875"
failed = "#ae3628"
blue = "#176aa0"
green = "#117764"
window = "#a66a11"
units = 41
im = Image.new("RGB", (1820, 865), "white")
canvas = ImageDraw.Draw(im)


def label(x, y, value, size, color=ink, heavy=False, anchor="mm"):
    font = ImageFont.truetype("C:/Windows/Fonts/msyh" + ("bd" if heavy else "") + ".ttc", size)
    canvas.text((x, y), value, font=font, anchor=anchor, fill=color)


def panel(cx, plan, left):
    boxes = plan["boxes"]
    ox = cx - units*(min(b[0] for b in boxes.values()) + max(b[2] for b in boxes.values()))/2
    oy = 461 + units*(min(b[1] for b in boxes.values()) + max(b[3] for b in boxes.values()))/2

    def xy(x, y):
        return round(ox+x*units), round(oy-y*units)

    names = {"WRX": "候药区", "BK_LOG": "补给廊", "_dispense": "药事工作廊",
             "RX01": "取药", "RX02": "取药等候", "RX03": "调剂", "RX04": "药库"}
    for key, (x, y, u, v) in boxes.items():
        fill = "#dceef8" if key in ("WRX", "RX02") else (
            "#d8f0e9" if key in ("BK_LOG", "_dispense") else "#f4f3ee")
        canvas.rectangle([xy(x,v), xy(u,y)], fill=fill, outline=ink, width=3)
        tx, ty = xy((x+u)/2,(y+v)/2)
        label(tx, ty, names[key], 21, ink, True)
    for door in plan["doors"]:
        axis = door["axis"]
        x,y = xy(*door["point"])
        a = round(door["width"] * units / 2)
        line = [(x, y-a), (x, y+a)] if axis==0 else [(x-a, y), (x+a, y)]
        color = window if door["kind"] == "window" else (
            blue if "patient" in door["roles"] else green)
        canvas.line(line,fill="white",width=10)
        canvas.line(line,fill=color,width=6)
        if door["id"] == "L12/BK_LOG":
            canvas.ellipse((x-12,y-12,x+12,y+12),fill=green)
            canvas.line([(x,y+12),(x,y+95),(x+64,y+95)],fill=green,width=2)
            label(x+70,y+95,"L12",19,green,True,"lm")
    if left:
        x1,y = xy(boxes["WRX"][2],max(r[3] for r in boxes.values()))
        x2 = xy(boxes["BK_LOG"][0],0)[0]
        assert x2-x1 == 12*units
        y -= 26
        canvas.line([(x1,y),(x2,y)],fill=failed,width=2)
        for x in (x1,x2):
            canvas.line([(x,y-7),(x,y+9)],fill=failed,width=3)
        label((x1+x2)/2, y-19, "12.0 m", 22,failed,True)


def render(data):
    label(58,51,"80 房任务   /   药事组团局部",34,ink,True,"lm")
    label(1760,51,"实际通行未通过   ·   非整层",27,failed,True,"rm")
    canvas.line([(56,96),(1764,96)],fill="#b4c5cf",width=2)
    canvas.line([(910,120),(910,750)],fill="#cfdce2",width=2)
    label(450,140,"原候选 1    两侧无法共墙",28,failed,True)
    label(450,182,"仅为定位冲突，左图暂撤必选门 L12",22,muted)
    label(1365,140,"替换候选 2    三处接入同时成立",28,green,True)
    label(1365,182,"核实 8 处开口，基准柱网无解",22,muted)
    old = data["single_omission"]["L12/BK_LOG"]
    removed = dict(relations=[e for e in data["relations"] if e["id"] != "L12/BK_LOG"])
    panel(450, old | dict(doors=cuts(removed, old)), True)
    panel(1365, data["local_geometry"]["plan"], False)
    canvas.line([(56,769),(1764,769)],fill="#b4c5cf",width=2)
    for x,col,txt in ((65,blue,"患者及医护"), (354,green,"受控门"), (570,window,"传递窗，禁止通行")):
        canvas.line([(x,813),(x+46,813)],fill=col,width=7)
        label(x+62,813,txt,22,muted,False,"lm")
    canvas.line([(1454,815),(1454+units*5,815)],fill=ink,width=4)
    for x in (1454,1454+units*5):
        canvas.line([(x,805),(x,824)],fill=ink,width=3)
    label(1679,813,"5 m",21,ink,False,"lm")


if __name__ == "__main__":
    stem = sys.argv[1]
    render(json.loads((HERE/(stem+".json")).read_bytes()))
    path = HERE / (stem+".png")
    if path.exists():
        raise FileExistsError(path)
    im.save(path)
    print(path.name, im.size)
