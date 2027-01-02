"""Validate the sample index and its layers without modifying the dataset."""
import json
from hashlib import sha256
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE.parent / "m-MediGraph" / "datasets"


def read(path):
    return json.loads(path.read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def membership(groups):
    result = {}
    for name, members in groups.items():
        for sid in members:
            require(sid not in result, f"{sid} 重复分配到 {name}")
            result[sid] = name
    return result


def ids(rows, key, label):
    unique = {row[key] for row in rows}
    require(len(unique) == len(rows), f"{label} 存在重复 {key}")
    return unique


def verify_hash(content, expected, path):
    if sha256(content).hexdigest() == expected:
        return
    # Git on Windows may check text out with CRLF instead of LF.
    if path.suffix.lower() in {".json", ".md", ".svg"}:
        lf = content.replace(b"\r\n", b"\n")
        if any(sha256(blob).hexdigest() == expected for blob in (lf, lf.replace(b"\n", b"\r\n"))):
            return
    raise ValueError(f"{path} 与冻结源文件不一致")


def check_layers(sample, annotation):
    sid = sample["sample_id"]
    folder = BASE / sample["data_dir"]

    def layer(name, *fields):
        obj = read(folder / (name + ".json"))
        for key in ("sample_id", *fields):
            require(obj[key] == sample[key], f"{sid} {name} 的 {key} 不一致")
        return obj

    original = ids(annotation["spaces"], "id", sid)
    require(len(original) == sample["space_count"], f"{sid} 原始空间数不一致")
    for name in ("质检", "候选语义", "综合标注"):
        rooms = layer(name, "partition")["rooms"]
        require(ids(rooms, "space_id", sid) == original, f"{sid} {name} 空间不一致")
    geometry = layer("基础几何")["spaces"]
    require(ids(geometry, "id", sid) == original, f"{sid} 基础几何空间不一致")
    observed = layer("观察层级", "partition", "source_group")
    for obj in (observed, layer("设计代理")):
        require(ids(obj["nodes"], "space_id", sid) == original, f"{sid} 层级空间不一致")

    display = layer("显示几何")
    indoor = ids(display["rooms"], "id", sid)
    background = ids(display["preserved_voids"] + display["excluded_external_background"], "id", sid)
    require(indoor.isdisjoint(background) and indoor | background == original, f"{sid} 显示几何空间不一致")
    history = layer("历史组团", "source_group")
    require(ids(history["room_assignments"], "space_id", sid) == indoor, f"{sid} 历史组团空间不一致")

    training = layer("训练资格", "source_group", "outer_fold")
    eligible = ids(training["records"], "space_id", sid)
    excluded = ids(training["excluded_expanded"], "id", sid)
    require(eligible.isdisjoint(excluded) and eligible | excluded == indoor, f"{sid} 筛选范围不一致")
    require(len(eligible) == sample["training_count"], f"{sid} 训练节点数不一致")
    groups = training["primary_organizations"]
    ids(groups, "id", sid)
    assignment = membership({g["id"]: g["member_space_ids"] for g in groups})
    require(assignment == {r["space_id"]: r["primary_organization_id"] for r in training["records"]},
            f"{sid} 主要组团成员不一致")

    court = layer("庭院复核")
    for key, field in (("review", "space_id"), ("patch", "add_space_id")):
        require(all(r["sample_id"] == sid for r in court[key]), f"{sid} 庭院记录跨样本")
        require(ids(court[key], field, sid) <= original, f"{sid} 庭院记录有未知节点")


def validate():
    rows = read(BASE / "样本索引.json")["samples"]
    frozen = read(DATA / "manifest.json")["samples"]
    splits = read(DATA / "splits.json")
    partition = membership(splits["partitions"])
    group = membership(splits["source_groups"])
    require(ids(rows, "sample_id", "索引") == ids(frozen, "sample_id", "冻结清单")
            == set(partition) == set(group), "样本清单与冻结划分不一致")
    by_id = {r["sample_id"]: r for r in frozen}
    for sample in rows:
        sid = sample["sample_id"]
        ref = by_id[sid]
        for field in ("project", "floor", "sample_class"):
            require(sample[field] == ref[field], f"{sid} {field} 不一致")
        require(sample["partition"] == partition[sid] and sample["source_group"] == group[sid],
                f"{sid} 冻结分区或来源组不一致")
        paths = {k: Path(f["path"]).relative_to(BASE.name).as_posix() for k, f in ref["files"].items()}
        require(paths == sample["files"], f"{sid} 原始文件路径不一致")
        annotation = BASE / paths["annotation"]
        require(BASE / sample["data_dir"] == annotation.parent / "加工数据", f"{sid} 加工数据目录不一致")
        for key, path in paths.items():
            verify_hash((BASE / path).read_bytes(), ref["files"][key]["sha256"], Path(path))
        check_layers(sample, read(annotation))
    return len(rows), sum(r["space_count"] for r in rows), sum(r["training_count"] for r in rows)


if __name__ == "__main__":
    count, spaces, training = validate()
    print(f"通过核验：{count} 个样本，{spaces} 个原始空间，{training} 个训练候选节点")
