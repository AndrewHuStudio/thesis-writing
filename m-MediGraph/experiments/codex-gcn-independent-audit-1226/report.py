"""Render the fixed audit results with tables read directly from the receipts."""
from pathlib import Path
import json
import statistics

HERE = Path(__file__).resolve().parent


def load(name):
    return json.loads((HERE/name).read_text(encoding="utf8"))


data = load("run01/metrics.json")
topo = load("topology.json")
path = load("path_audit.json")
diag = load("mechanism.json")
models = data["models"]
seedlist = load("run01/manifest.json")["seeds"]


def table(header, rows):
    return "\n".join(["| " + " | ".join(map(str, row)) + " |"
                      for row in [header, ["---"] + ["---:"]*(len(header)-1), *rows]])


def pct(x):
    return f"{x:.2%}"


def interval(r):
    return f"{r['delta']*100:+.3f} [{r['ci95'][0]*100:+.3f}, {r['ci95'][1]*100:+.3f}]"


def outcomes(scope):
    rows = []
    for arm, model in models.items():
        result = model[scope]["mean"]
        known = result["known"]
        row = [arm] + [pct(result[k]["recall"]) for k in ("1", "4", "8")]
        row += [pct(known[k]) for k in ("threshold_precision", "threshold_f1", "average_precision")]
        row += [pct(result[k]["node_coverage"]) for k in ("1", "4", "8")]
        rows.append(row + [pct(result["4"]["unknown_share"])])
    return table(["模型", "1N 召回", "4N 召回", "8N 召回", "P", "F1", "AP",
                  "1N 覆盖", "4N 覆盖", "8N 覆盖", "4N 未判定"], rows)


def intervals():
    rows = []
    for contrast in ("PairGCN-ContextMLP", "PairGCN-Off", "PairGCN-NoTraffic", "ContextMLP-BaseMLP",
                     "BaseMLP-Stage1", "PairGCN-BaseMLP", "PairGCN-Frequency", "PairGCN-QueryPath",
                     "PairGCN-PathMLP", "PairGCN-SoftMLP", "TypedGCN-MatchedMLP", "PathMLP-NoPathMLP",
                     "QueryPath-PathMLP", "SoftGCN-SoftMLP"):
        results = data["paired"][contrast]["all"]
        rows.append([contrast.replace("-", " − ")] + [interval(results[k]["recall"]) for k in ("1", "4", "8")])
    return table(["前者减后者", "1N", "4N", "8N"], rows)


def stability():
    rows = []
    for arm in ("ContextMLP", "PairGCN", "Off", "PathMLP", "QueryPath", "SoftMLP"):
        m = models[arm]["all"]
        rows.append([arm] + [f"{m['seeds'][str(k)]['4']['recall']:.3%}" for k in seedlist]
                    + [pct(x) for x in m["fold4N"].values()])
    return table(["模型", *seedlist, *[f"折{i}" for i in range(5)]], rows)


def channels():
    rows = []
    for key, name in [("room", "房间"), ("room_dept", "房间＋字面科室"),
                      ("specific_without_circ", "再加角色，去掉全图交通桶"),
                      ("specific_dept_role", "房间＋科室＋全部角色"),
                      ("zone_board", "分区、板块及虚节点协作"), ("all", "所有关系合并归一")]:
        c = path["full"]["channels"][key]
        rows.append([name, c["positive"]["reachable"]]
                    + [pct(c[t]["reachable_per_pair"]) for t in ("positive", "reviewed_negative", "unknown")]
                    + [c["positive"]["strong"], path["large_ge100"]["channels"][key]["positive"]["strong"]])
    return table(["通道", "可达正边", "正边可达率", "复核无直连可达率", "未判定可达率",
                  "强路径正边", "大图强路径正边"], rows)


def policies():
    rows = []
    for arm in ("QueryPath", "ContextMLP", "PairGCN"):
        for key, name in (("global", "全局"), ("typed_RRF", "分型 RRF"), ("covered_quota", "覆盖配额")):
            result = topo["models"][arm][key]
            rows.append([arm, name] + [pct(result[g][k]) for g in ("all", "large")
                                       for k in ("recall", "node_coverage", "hit_node_coverage")]
                        + [pct(result["all"]["categories"]["public_interface"]["share"])])
    return table(["模型", "分配", "召回", "覆盖", "命中节点覆盖", "大图召回", "大图覆盖",
                  "大图命中节点覆盖", "公共接面占比"], rows)


def changes():
    rows = []
    for c, v in diag["all"]["changes"].items():
        rows.append([c.replace("-", " − "), pct(v["turnover"]), f"{v['mean_abs_logit']:.3f}"]
                    + [f"{v[k]:.2f}" for k in ("gained", "lost", "reachable_delta", "unreachable_delta")])
    return table(["前者相对后者", "换位比例", "平均绝对分差", "新增真边", "挤出真边",
                  "H 可达净增", "H 不可达净增"], rows)


def epochs():
    records = [r for k in range(5) for r in load(f"run01/fold{k}/results.json").values() if "history" in r]
    rows = []
    for arm in ("BaseMLP", "ContextMLP", "PairGCN"):
        runs = [r for r in records if r["trained_arm"] == arm]
        assert len(runs) == 15 and all(r["parameters"] == 27654 for r in runs)
        assert all(r["readback_reverse_unlabeled_max_delta"] == 0 for r in runs)
        values = [[r["history"][j] for r in runs] for j in (0, -1)]
        rows.append([arm, sum(r["best_epoch"] == 1 for r in runs)]
                    + [f"{statistics.mean(r['val_bce'] for r in v):.4f}" for v in values]
                    + [pct(statistics.mean(r["validation_budget"]["recall"] for r in v)) for v in values])
    return table(["模型", "首轮入选次数 / 15", "第1轮验证 BCE", "第15轮验证 BCE",
                  "第1轮验证 1N", "第15轮验证 1N"], rows)


def render():
    report = (HERE/"report_text.md.in").read_text(encoding="utf8")
    fields = {"full": outcomes("all"), "large": outcomes("large"), "intervals": intervals(),
              "seeds": stability(), "channels": channels(), "policies": policies(),
              "changes": changes(), "epochs": epochs()}
    for key, text in fields.items():
        assert report.count("{{"+key+"}}") == 1
        report = report.replace("{{"+key+"}}", text)
    return report


if __name__ == "__main__":
    assert load("baseline_replay.json")["totals"]["max_abs_delta"] == max(data["old_max_errors"].values()) == 0
    assert diag["exact_unlabeled_replays"] == 1650 and len(topo["graphs"]) == 110
    assert len(load("offline_check.json")["cases"]) == 22
    assert load("tie_audit.json")["all"]["replaced"] == 8891
    report = render()
    target = HERE/"REPORT.md"
    if target.exists():
        assert target.read_text(encoding="utf8") == report
    else:
        with target.open("x", encoding="utf8") as out:
            out.write(report)
    print("Verified report", len(report), "characters")
