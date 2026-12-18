"""Sensitivity of physical staff and soiled transfers to a bounded bypass."""

from tools.layout14.staff import protected

from .batch import BASE, read, write


def main():
    dest = BASE / "staff"
    dest.mkdir(exist_ok=True)
    for name in ["study", "variety"]:
        for row in read(BASE / "runs" / name / "summary.json"):
            if not row["ok"] or not row["label"].endswith("joint-seam"):
                continue
            path = BASE / "runs" / name / row["label"]
            result = protected(read(path / "r01.json"), read(path / "review01.json"))
            if not all(v["column_review"]["ok"] for v in result.values()):
                raise ValueError(row["label"])
            print(row["label"], [(s["before"], s["after"]) for s in result.values()])
            write(dest / (row["label"] + ".json"), result)


if __name__ == "__main__":
    main()
