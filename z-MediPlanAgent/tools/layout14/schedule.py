"""Compare archived programme constraints independently of agent scheduling."""

BRIEF_FIELDS = ("departments", "floors", "pharmacy", "lab", "imaging", "centres", "project")


def brief_issues(approved, adjusted):
    errors = ["changed:" + k for k in BRIEF_FIELDS if approved.get(k) != adjusted.get(k)]
    old, new = approved["schedule"], adjusted["schedule"]
    if len(old) != len(new):
        return errors + ["changed:row_count"]
    for before, after in zip(old, new, strict=True):
        target = after["area"]
        if before | {"area": target} != after:
            errors.append("changed:row:" + before["key"])
        low, high = (before.get(k, before["area"]) for k in ("min_area", "max_area"))
        if not low <= target <= high or (not before.get("adjustable") and target != before["area"]):
            errors.append("changed:area:" + before["key"])
    return errors
