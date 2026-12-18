"""Build the quantitative annex directly from reread and recomputed receipts, including negatives."""

import csv
from .run import ROOT, get
from . import DOC
from .replay import check_history
from .compare import best

DEV = "S D T M N H R L XL XXL".split()
ARMS = ["final", "blind", "paired/standard", "paired/relay", "relay", "courts", "courtyard"]
GROUPS = {
    "final": "标准版开发题",
    "blind": "第一轮独立留出",
    "paired/standard": "第二轮留出 · 标准版",
    "paired/relay": "第二轮留出 · 医护口原型",
    "relay": "医护口原型开发题",
    "courts": "环院双支廊初版",
    "courtyard": "环院双支廊修订版",
}


def dataset():
    check_history()
    data = get(ROOT / "audit.json")
    for sub in ["paired", "relay", "courts", "courtyard"]:
        data.update(get(ROOT / sub / "audit.json"))
    for label, comparison in get(ROOT / "shared-halls/audit.json").items():
        for key in ("plain", "grouped"):
            values = comparison[key]
            data[f"shared-halls/{label}/{key}"] = [values["receipt"]] if "receipt" in values else []
    for k, rows in data.items():
        d = ROOT / k
        assert len(rows) == len(list(d.glob("r??.json")))
        for m in rows:
            r = get(d / ("r%02d.json" % m["revision"]))
            assert (
                m["assessment"] == r["proof"]["assessment_sha256"]
                and m["geometry"] == r["proof"]["geometry_sha256"]
            )
            assert m["flow"] == r["flow_sha256"] and m["service"] == r["proof"]["service_sha256"]
            assert m["equipment_failed"] == 0 and m["fit"] == m["clinics"] == m["extended"]["complete"]
        if k.startswith("revision-"):
            continue
        if k.startswith("shared-halls/"):
            first = get(d / "options.json")["comparison"][:1]
            assert len(rows) == len(first) == len(get(d / "result.json")["issues"])
            assert [m["candidate"] for m in rows] == [m["candidate"] for m in first]
            continue
        assert (
            len(rows)
            == len(get(d / "options.json")["comparison"])
            == len(get(d / "result.json")["issues"])
        )
        if k.startswith("paired/"):
            assert get(d / "input.json") == get(ROOT / "paired/inputs.json")[d.name]
        if k.startswith("blind/"):
            assert get(d / "input.json") == get(ROOT / "blind/inputs.json")[d.name]
    return data


def raw_sheet(data):
    result = []
    for k, group in sorted(data.items()):
        o = get(ROOT / k / "options.json")
        c = get(ROOT / k / "input.json")
        n = sum(r["count"]["value"] for r in c["brief"]["rooms"])
        common = dict(run=k, source=o["source_sha256"], rooms=n, attempts=len(o["journal"]["attempts"]))
        for m in group:
            assert m["rooms"] == n
            row = {
                key: m[key]
                for key in [
                    "revision",
                    "candidate",
                    "instances",
                    "openings",
                    "clinics",
                    "fit",
                    "external_clinics",
                    "court_clinics",
                    "through",
                    "nurses_at_hall",
                    "equipment",
                    "equipment_failed",
                    "windows",
                    "area_error",
                    "shortest_door",
                    "median_m",
                    "longest_m",
                    "traffic_share",
                    "exterior_approach_m",
                    "soiled_clean_m",
                    "occupied",
                    "courts",
                    "court_m2",
                    "cost",
                    "geometry",
                    "assessment",
                    "service",
                    "flow",
                ]
            }
            for sub in ["staff", "logistics", "extended"]:
                row.update({sub + "_" + f: v for f, v in m.get(sub, {}).items()})
            result.append(dict(**common, **row, seats=sum(m["seats"]), status="measured"))
        if not group:
            result.append(dict(**common, status="no_candidate"))
    keys = list(dict.fromkeys(col for r in result for col in r))
    with (DOC / "measurements.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        writer.writerows(result)


def comparison():
    lines = [
        "## 同题对照",
        "",
        "逐项比对原始项目和任务书。移除新增引擎开关后，M、N、H 三题与 06 的三套输入相同，07-A 的来源散列也一致。每题独立按共同代价取最低者。原合格数按各自产物记录，再统一排除设备失败、旅程不全和过小闭孔。N 的 06 有一案因小孔被扣除。06 的失败尝试包括不支持、未生成和原门槛不通过。空白对照保持缺失。",
        "",
        "先按每题前六次精测比较。06 按共廊、穿厅、旁接各取第 1 次，再按相同顺序取第 2 次。07-A 和标准版按日志次序计入失败。这个截点在检查开发题后确定，仅统一外层尝试数，不代表相同算力、运行时间或内部搜索预算。下表再列完整预算。数值以米计，交通为面积百分比，代价越低越好。",
        "",
        "| 预算 | 题 | 引擎 | 尝试 | 原合格 | 共同合格 | 选案 | 普通中位 | 最长 | 扩展中位 | 室外 | 交通 | 代价 |",
        "|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    cmp = get(ROOT / "comparisons.json")
    for horizon in (6, None):
        for case, tables in cmp["cases"].items():
            for name, attempts in tables.items():
                w = best(attempts, horizon)
                row = w["best"]
                prefix = f"| {'前六' if horizon else '全部'} | {case} | {name} | {w['tested']} | {w['raw']} | {w['eligible']} |"
                if not row:
                    lines.append(prefix + " — | — | — | — | — | — | — |")
                    continue
                m = row["metrics"]
                lines.append(
                    prefix
                    + f" {row['id']} | {m['median_m']:.2f} | {m['longest_m']:.2f} | {m['extended']['median_m']:.2f} | {m['exterior_approach_m']:.2f} | {m['traffic_share']:.1%} | {row['cost']:.2f} |"
                )
    lines += [
        "",
        "共同口径沿用 07-A 的研究权重。普通最长 ＋ 0.5 × 普通中位 ＋ 0.65 × 扩展中位 ＋ 120 × 交通面积比 ＋ 1.5 × 室外接近 ＋ 2 × 非院落闭孔面积 ＋ 6 × 失败设备数 ＋ 1.5 × 候诊厅最差长宽比超出 3 的部分 ＋ 1.2 × 未贴外轮廓的诊室数。内院抵扣按同一几何条件重算。原程序对分区方案另有排序，以上仅用于同题比较。员工穿厅和洁污重叠不在这个量表里。",
        "",
        "## 同一委托下的组织差异",
        "",
        "T 的 60 个任务书实例与三个入口不变。04 为双侧臂，07 为单侧臂与一座内院，02 为两院加医护前室和联廊。另列 01 与 02 这对形态相近的方案。按面积质心对齐，在正交旋转和镜像八种变换中取最大交并比，不缩放。门对按两侧实门实例 ID 去序取集合交并比，含交通节点，不能等同图同构判断。",
        "",
        "| T 方案 | 形态交并比 | 室内门对交并比 | 仅一案具备的门对数 |",
        "|---|---:|---:|---:|",
    ]
    for k in ("4-7", "4-2", "7-2", "1-2"):
        v = cmp["diversity"][k]
        lines.append(f"| {k} | {v['iou']:.3f} | {v['doors']:.3f} | {v['different']} |")
    return lines


def common_halls():
    lines = [
        "## 去掉候诊厅科别的补充试验",
        "",
        "同一题先用原席位目标分配，再固定各厅诊室数，减少同科跨厅。两列按此顺序列示。拆分数指普通诊室与初诊不在同一厅的科数。混用数指同时服务多个科的厅数。两者均从分配表统计。行程与穿厅数来自两种分配各自的首位发布图。所有最小席位要求不变，实际试摆座位数可能不同。X 为 T 加入皮肤科及其配套的新委托。",
        "",
        "| 题 | 各厅服务诊室数 | 拆分科数 | 混用厅数 | 普通最长 m | 普通中位 m | 交通 | 员工穿厅 | 实摆座位 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for label, stats in get(ROOT / "shared-halls/audit.json").items():
        a, b = stats["plain"], stats["grouped"]
        assert a["loads"] == b["loads"]
        loads = "、".join(str(n) for n in a["loads"].values())
        first = f"| {label} | {loads} |"
        for key in ("split", "mixed"):
            first += f" {len(a[key])} / {len(b[key])} |"
        x, y = a["receipt"], b["receipt"]
        for key in ("longest_m", "median_m"):
            first += f" {x[key]:.2f} / {y[key]:.2f} |"
        first += f" {x['traffic_share']:.1%} / {y['traffic_share']:.1%} |"
        first += f" {x['staff']['via_wait']} / {y['staff']['via_wait']} |"
        lines.append(first + f" {sum(x['seats'])} / {sum(y['seats'])} |")
    return lines + ["", "本组仅发布首案，共 14 条记录，计入 CSV。D 两案相同。非盲测，各方案的角色目标集合可能不同，员工穿厅数不能当作同终点配对效果。", ""]


def tables(data):
    lines = [
        "# 逐题量化验收",
        "",
        "每行列出该方法在本题按自身排序首位的方案。候选号按合格次序，非发布次序。首位不是所有单项最优。完整读数及每条回执的散列见 [measurements.csv](measurements.csv)。留出场地失败计入分母，两个方法的相同场地只计一次独立抽样。",
        "",
        "清单数为任务书要求的空间总量，含原定候诊厅。总数另含入口、交通与医护前室。尝试仅计精测，0 表示没有组合通过场地初筛。诊室列含初诊，所有列出的诊室均完成家具与普通、扩展行程复核。普通为入口、指定厅、诊室、入口。扩展在就诊前后加挂号和取药。单位均为米。员工穿厅以授权终点为分母，每终点取一条单程，物资列为独立后勤授权的最长单程。洁污列为清洁供给与污物组路径的几何重合长度。",
        "",
    ]
    for arm in ARMS:
        ids = [k.split("/")[-1] for k in data if k.rsplit("/", 1)[0] == arm]
        ids = sorted(ids) if arm.startswith(("blind", "paired")) else [k for k in DEV if k in ids]
        lines.extend(
            [
                "## " + GROUPS[arm],
                "",
                "| 题 | 清单 | 发布/精测 | 案 | 总数 | 诊室 | 内院 | 普通中位 | 最长 | 扩展最长 | 交通 | 员工穿厅 | 物资 | 洁污 |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for i in ids:
            k = arm + "/" + i
            rows = data[k]
            c = get(ROOT / k / "input.json")
            n = sum(r["count"]["value"] for r in c["brief"]["rooms"])
            attempts = get(ROOT / k / "options.json")["journal"]["attempts"]
            prefix = f"| {i} | {n} | {len(rows)}/{len(attempts)} |"
            if not rows:
                lines.append(prefix + " — |" * 11)
                continue
            m = rows[0]
            legs = m["staff"]
            supplies = f"{m['logistics']['longest_m']:.1f}" if m.get("logistics") else "—"
            lines.append(
                prefix
                + f" {m['candidate']} | {m['instances']} | {m['clinics']} | {m['courts']} | {m['median_m']:.2f} | {m['longest_m']:.2f} | {m['extended']['longest_m']:.2f} | {m['traffic_share']:.1%} | {legs['via_wait']}/{legs['count']} | {supplies} | {m['soiled_clean_m']:.2f} |"
            )
        lines.append("")
    lines += common_halls()
    lines += comparison()
    lines += [
        "",
        "## 实门图与 110 张标注的描述性对照",
        "",
        "生成组每题取首位，标注组采用经复核的直接通行图。记录走廊直接连接的诊室数和房间长宽比的四分位数。仅纳入至少直连一间诊室的走廊。厅廊环按未区分权限的物理图计数。不同项目规模与房间标注粒度有差异，不能把观察分布当成设计限值。",
        "",
        "| 样本 | 图数 | 分支图 | 有环图 | 诊室 | 直连厅 | 直连廊 | 廊样本 | 廊接诊室数 Q1 / 中位 / Q3 | 长宽比 Q1 / 中位 / Q3 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for mode, x in get(ROOT / "morphology.json").items():
        loads = " / ".join(f"{e:g}" for e in x["loads"]["q"])
        aspect = " / ".join(f"{e:.2f}" for e in x["aspect"]["q"])
        lines.append(
            f"| {GROUPS.get(mode,'实际标注')} | {x['drawings']} | {x['branch']} | {x['loop']} | {x['clinics']} | {x['links_hall']} | {x['links_corridor']} | {x['loads']['n']} | {loads} | {aspect} |"
        )
    lines += [
        "",
        "标注中 21 个诊室同时直连厅和廊。989 个房间级诊室可计算长宽比。新环院方案减少了每条支廊接诊室数，牺牲了直开候诊厅的机会。各分支全表保存在证据包的 morphology.json。",
    ]
    (DOC / "numbers.md").write_text("\n".join(lines) + "\n", "utf8")


if __name__ == "__main__":
    data = dataset()
    raw_sheet(data)
    tables(data)
    joined = [x for group in data.values() for x in group]
    print(len(joined), len({x["geometry"] for x in joined}), max(x["area_error"] for x in joined))
