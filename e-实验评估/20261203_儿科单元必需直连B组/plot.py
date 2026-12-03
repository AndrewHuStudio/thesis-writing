"""Plot the common first layout and both plans read back from Rhino, in world metres."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from shapely.geometry import Polygon
from shapely.ops import nearest_points

from baseline import CONTROL, HERE, PAIR, read


def world_boxes(report):
    frame = report["boundary"]
    def world(x, y):
        return [o + x * u + y * v for o, u, v in zip(frame["origin"], frame["axis_x"], frame["axis_y"])]
    return {rid: Polygon([world(x + i*w/2, y + j*h/2) for i, j in [(-1,-1),(1,-1),(1,1),(-1,1)]])
            for rid, (x,y,w,h) in report["prediction"]["layout_boxes_local_m"].items()}


def draw():
    font = Path("C:/Windows/Fonts/msyh.ttc")
    if font.exists():
        font_manager.fontManager.addfont(font)
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=str(font)).get_name()
    site = Polygon(read(CONTROL / "input.json")["site"]["boundary"])
    result = read(HERE / "直连对照.json")
    frames = [world_boxes(read(CONTROL / "report.json"))]
    for folder in (CONTROL, HERE / "B"):
        frames.append({rid: Polygon(ring) for rid, ring in read(folder / "readback.json")["rings"].items()})
    colors = {PAIR[0]: "#228477", PAIR[1]: "#c48031", "@corridor": "#d8e3e9"}
    fig, axes = plt.subplots(1, 3, figsize=(12.6, 4.85))
    for ax, title, shapes in zip(axes, ("A、B 相同的首次布局", "A 组 · Rhino 回读", "B 组 · Rhino 回读"), frames):
        ax.set_title(title, loc="left", fontsize=13, pad=8)
        for rid in sorted(shapes, key=lambda key: key in PAIR):
            fill = colors.get(rid, "#edf0f1")
            ax.fill(*shapes[rid].exterior.xy, facecolor=fill, edgecolor="#667279", linewidth=.8,
                    alpha=.85 if rid in PAIR else .75)
        ax.plot(*site.exterior.xy, color="#27373b", lw=1.3)
        p, q = (shapes[rid] for rid in PAIR)
        if p.distance(q) > 0:
            start, end = nearest_points(p, q)
            ax.plot([start.x, end.x], [start.y, end.y], color="#263438", linestyle="--", lw=1.5)
            ax.text((start.x+end.x)/2, (start.y+end.y)/2, f"{p.distance(q):.2f} m",
                    fontsize=9, ha="center", va="center", bbox=dict(facecolor="white", edgecolor="none", pad=1.2))
        else:
            x, y = zip(*result["B"]["rhino"]["direct_door"]["world_endpoints_m"])
            ax.plot(x, y, color="#e62746", lw=4.0, solid_capstyle="butt")
        ax.set(xlim=(-.4, 22.9), ylim=(-.4, 20.4), aspect="equal")
        ax.axis("off")
    fig.suptitle("儿科 1 号诊室与治疗室的必需直连对照", x=.025, y=.98, ha="left", fontsize=17)
    handles = [Patch(color=colors[rid], label=label) for rid, label in zip((*PAIR, "@corridor"),
               ("1 号诊室 · 12 m²", "治疗室 · 20 m²", "走廊"))]
    handles.append(Line2D([0], [0], color="#e62746", lw=4, label="回读的两房直接门洞 · 1.20 m"))
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(.5, .015))
    fig.subplots_adjust(left=.025, right=.975, top=.82, bottom=.15, wspace=.085)
    fig.savefig(HERE / "直连对照.png", dpi=170, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    draw()
