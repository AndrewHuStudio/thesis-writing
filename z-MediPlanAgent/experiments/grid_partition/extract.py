"""One-way allowlist for a relative-area programme. Never imported by generation."""

from collections import Counter
from hashlib import sha256
import json


from core.workspace import ACCEPTANCE, ROOT


def extract(source, out):
    doc = json.loads(source.read_text(encoding="utf-8"))
    assert doc["floor"]["metric_scale"] is None
    rows = []
    for record in doc["rooms"]:
        raw = record["baseline_semantics"]["raw"]
        rows.append(
            (
                raw["name"],
                raw["type"],
                raw["level"],
                round(record["geometry"]["polygon_area_share_of_sum"], 9),
            )
        )
    assert abs(sum(r[-1] for r in rows) - 1) < 1e-6
    # New identifiers, independent of annotation order, original group and spatial ID.
    count = Counter()
    rooms = {}
    for idx, (name, kind, level, share) in enumerate(sorted(rows), 1):
        count[name] += 1
        rooms[f"R{idx:02}"] = dict(name=name, kind=kind, level=level, share=share)
    out.mkdir(exist_ok=True, parents=True)
    program = out / "program.json"
    program.write_text(json.dumps(rooms, ensure_ascii=False, indent=2), encoding="utf-8")
    proof = dict(
        sample=doc["sample_id"],
        split=doc["partition"],
        unit="relative area only",
        source_digest=sha256(source.read_bytes()).hexdigest(),
        counts=dict(count),
        program_digest=sha256(program.read_bytes()).hexdigest(),
    )
    (out / "provenance.json").write_text(
        json.dumps(proof, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(proof)


if __name__ == "__main__":
    home = ROOT.parent / "p-平面标注与数据处理" / "annotation-qa-v1-20261225"
    extract(home / "integrated" / "110" / "integrated.json", ACCEPTANCE / "grid-partition-1227")
