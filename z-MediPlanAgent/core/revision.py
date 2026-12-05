"""Compare independent observations across distinct source revisions."""


def compare_revisions(current, previous):
    """Observations carry a revision, a set of issue IDs and a comparable count."""
    if not previous:
        return None
    prior = previous[0]
    before, after = prior["issues"], current["issues"]
    if not before and not after:
        status = "verified"
    elif not after:
        status = "resolved"
    elif after == before and current["details"] < prior["details"]:
        status = "improved"
    elif after == before and current["details"] == prior["details"]:
        consecutive = 0
        for observation in previous:
            if observation["issues"] != after or observation["details"] != current["details"]:
                break
            consecutive += 1
        status = "stalled" if consecutive >= 2 else "unchanged"
    else:
        status = "changed"
    return {"before": prior["ref"], "after": current["ref"], "status": status,
            "before_issue_count": prior["count"], "after_issue_count": current["count"],
            "resolved_issue_ids": sorted(before - after) if status == "resolved" else []}
