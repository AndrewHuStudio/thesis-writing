"""Build a review index. Keep brief, intent, prediction and physical openings distinct."""

from .batch import BASE, digest, read, write


def cases():
    drawings = read(BASE / "cad/verified.json")
    scrutiny = read(BASE / "refine/tradeoffs.json")
    audit = {
        r["case"]: r
        for r in read(BASE / "analysis.json")["records"]
        if r["batch"] == "showcase"
    }
    for path in sorted((BASE / "showcase/runs").glob("*.json")):
        run = read(path)
        for i, key in enumerate(run["keys"]):
            cad = drawings["showcase/" + key]
            source = BASE / cad["source"]["json"]
            result = read(source)
            if not (
                result["request"] == run["request"]
                and source.stem == key
                and result["ok"]
                and audit[key]["reassessed"]
                and digest(source) == cad["source"]["sha256"]
                and digest(BASE / "cad" / cad["file"]) == cad["sha256"]
            ):
                raise ValueError("Different CAD or design " + key)
            plan = result["plan"]
            exam = result["review"]
            doors = [
                {
                    "id": d["id"],
                    "kind": d["kind"],
                    "spaces": d["spaces"],
                    "role": d.get("role"),
                }
                for d in plan["doors"]
            ]
            decisions = run["trials"]
            index = result.get("index")
            choice = next(
                (t for t in decisions if index is not None and t.get("index") == index),
                {},
            )
            if index is not None and (
                run["selection"][i] != index or choice["digest"] != plan["digest"]
            ):
                raise ValueError("Unlinked selection " + key)
            tentative = result["case"]["inferred"]
            yield (
                key,
                {
                    "status": "alternative" if i else "study_selection",
                    "input": path.relative_to(BASE).as_posix(),
                    "source": cad["source"],
                    "dxf": "cad/" + cad["file"],
                    "site_only": tentative,
                    "assumed_fields": sorted(
                        set(run["approved"]) - set(run["request"])
                    ),
                    "added_entrances": result["organization"].get("proposed", []),
                    "trial": index,
                    "revision": choice.get("decision", run.get("bypass")),
                    "other_search": scrutiny.get(key, {}).get("trigger", []),
                    "actual_access": [d for d in doors if d["kind"] != "window"],
                    "service_only": [d for d in doors if d["kind"] == "window"],
                    "geometry_rechecked": audit[key]["reassessed"],
                    "passed_checks": {
                        k: result[k]["ok"]
                        for k in ("report", "check", "clearance", "review")
                    },
                    "measurements": audit[key],
                    "warnings": exam["warnings"],
                    "responsibility_and_targets": result["feedback"],
                    "reviewer_approval": None,
                },
            )


def build():
    data = dict(cases())
    if len(data) != 24:
        raise ValueError("Missing drawings")
    write(
        BASE / "handoff.json",
        {
            "version": "Layout18/1",
            "relative_to": "layout18/",
            "brief": "input → request 为原委托，approved 为试验锁定的分层任务，推定项未经业主确认。",
            "intent": "input → organization、prediction、trials。分开读取组织意图、模型建议及采纳和退回记录。",
            "physical": "source.json → plan、organization、review.relations。通行端点含外入口，服务窗不供人通过。",
            "audit": "source.json → decisions、report、check、clearance、review.journeys、exposure、model_check。小型沿用紧凑路径。",
            "follow_up": "refine/tradeoffs.json 为首选方案的追加试排。人工读图见 artwork/visual.json。所有路径相对本索引。",
            "unverified": [
                "首层以上平面、垂直运力、结构受力与设备管线",
                "推床转弯、轮椅净空、疏散、消防、感染控制与医疗工艺",
                "实际采光通风、院外遮挡、人流拥堵与导向可读性",
                "推定入口、室外绕行与真实基地条件",
            ],
            "cases": data,
        },
    )


if __name__ == "__main__":
    build()
