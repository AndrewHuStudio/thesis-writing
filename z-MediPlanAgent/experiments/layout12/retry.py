"""One identical extra search allowance for every exhausted task. No edits to original scores."""

from concurrent.futures import ProcessPoolExecutor

from tools.layout12.generate import trials

from .bench import FORMS, OUT, dump, read


def retry(case_path):
    case = read(case_path / "input.json")
    folder = OUT / "retry" / (case_path.parent.name + "-" + case_path.name)
    folder.mkdir()
    journal = []
    for seed in (1, 4, 5, 7):
        for params, plan, report in trials(case, FORMS, seed):
            row = {"params": params, "ok": report["ok"], "issues": report["issues"]}
            journal.append(row)
            dump(folder / f"trial{len(journal):02}.json", {"plan": plan, "report": report})
            dump(folder / "journal.json", journal)
            if report["ok"]:
                return folder.name, len(journal), True
    return folder.name, len(journal), False


def run():
    folder = OUT / "retry"
    folder.mkdir()
    cases = [
        file.parent
        for b in ("open", "off", "model", "blind", "historic", "heldout")
        for file in sorted((OUT / "runs" / b).glob("*/result.json"))
        if not read(file)["ok"]
    ]
    with ProcessPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(retry, cases))
    dump(folder / "summary.json", results)
    print(results)


if __name__ == "__main__":
    run()
