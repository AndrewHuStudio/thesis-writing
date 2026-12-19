"""Replay a real rejected selection locally, with no model call or stored credentials."""

from core.tools import ToolError
from tools.layout18.agents import choose, study
from tools.layout_geometry.audit import fingerprint
from .batch import BASE, read, write


def main():
    folder = BASE / "v2"
    parent = next(
        p.parent
        for p in folder.glob("*-extension/review-2.json")
        if "unchanged_geometry" in read(p)["issues"]
    )
    origin = folder / read(parent / "resume.json")["parent"]
    intake = read(origin / "input.json")
    published = read(parent / "study-2.json")
    rejection = read(parent / "review-1.json")
    versions = published["sources"]
    state = {
        k: (v, read(parent / f"{k}-{v}.json"))
        for k, v in versions.items()
        if k != "project"
    }
    state["project"] = (versions["project"], intake["client"])
    state["review"] = (1, rejection)
    state["study"] = (2, published)

    def lookup(keys):
        return {k: state[k] for k in keys}

    selected = read(parent / "selection-2.json")
    try:
        choose(selected, lookup)
    except ToolError as e:
        if e.code != "unchanged_geometry":
            raise
        reason = e.code
    else:
        raise ValueError("Rejected entity was accepted")
    new = study({"stitched": True, "decision": published["decision"]}, lookup)
    state["study"] = (2, new)
    old_hashes = {fingerprint(p) for p in published["plans"]}
    novel = []
    for i, p in enumerate(new["plans"], 1):
        if fingerprint(p) not in old_hashes:
            choice = choose({"candidate": i, "decision": "离线核查"}, lookup)
            assert choice["digest"] == fingerprint(p)
            novel.append(i)
    if not novel:
        raise ValueError("Re-exploration yielded no new candidate")
    fields = ("rooms", "doors", "grid", "furniture", "windows")
    old = {fingerprint([p[k] for k in fields]) for p in published["plans"]}
    changed = [
        i
        for i, p in enumerate(new["plans"], 1)
        if fingerprint([p[k] for k in fields]) not in old
    ]
    assert changed
    output = dict(
        kind="offline_replay",
        origin=parent.name,
        blocked=reason,
        novel_geometry=changed,
        allowed=novel,
        study=new,
    )
    write(folder / "replay-return.json", output)
    print(reason, changed, new["method"]["seed"])


if __name__ == "__main__":
    main()
