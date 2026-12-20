"""Rebuild a pinned, independently measured site-XY scene from formal V2 publications."""

from tools.layout18.formal import BRIEF_KEY, LAYOUT_KEY, ORG, PROJECT, REPORT, STUDY, verified_scene
from tools.layout_geometry.audit import fingerprint
from tools.reviewer.floor import build_report
from tools.reviewer.recheck import comparison, coverage, feedback, shared_distance


def pinned(store, key, revision):
    record = store.read_revision(key, revision)
    if not record:
        raise ValueError(f"Missing {key} r{revision}")
    value, _, references = record
    if key in (LAYOUT_KEY, REPORT, STUDY, ORG) and (
        not references or value.get("sources") != {ref["key"]: ref["revision"] for ref in references}
    ):
        raise ValueError(f"Unbound {key} r{revision}")
    return value


def handoff_snapshot(store, report_revision=None):
    historical = report_revision is not None
    if not historical:
        rev, current, stale = store.describe([REPORT])[REPORT]
        if not current or stale:
            raise ValueError("Missing or stale current review")
        report_revision = rev
    report = pinned(store, REPORT, report_revision)
    sources = report["sources"]
    if set(sources) != {PROJECT, BRIEF_KEY, ORG, LAYOUT_KEY}:
        raise ValueError("This scene export requires a Layout18 review")
    state = {k: (v, pinned(store, k, v)) for k, v in sources.items()}

    def read(keys):
        return {k: state[k] for k in keys}

    floor = state[LAYOUT_KEY][1]
    if (floor.get("schema_version") != 2 or floor["sources"] | {LAYOUT_KEY: sources[LAYOUT_KEY]} != sources
            or state[BRIEF_KEY][1]["project_revision"] != sources[PROJECT]
            or state[ORG][1]["sources"] != {k: sources[k] for k in (PROJECT, BRIEF_KEY)}):
        raise ValueError("Inconsistent ground floor dependencies")
    binding = floor["delivery"]
    study_rev = binding["study_revision"]
    study = pinned(store, STUDY, study_rev)
    i = binding["candidate"] - 1
    if (study["sources"] != floor["sources"] or not 0 <= i < len(study["plans"])
            or study["plans"][i] != floor["plan"] or study["method"]["cases"][i] != floor["case"]
            or study["method"]["resolved"][i] != floor["organization"]):
        raise ValueError("The floor does not match its measured study")
    scene = verified_scene(read, floor, sources[LAYOUT_KEY])
    if (scene["sceneId"] != report["sceneId"]
            or fingerprint(build_report({"floor_revision": sources[LAYOUT_KEY]}, read)) != fingerprint(report)):
        raise ValueError("Stored review differs from independently measured paths")
    previous = store.published_history(REPORT, LAYOUT_KEY, sources[LAYOUT_KEY])
    change = None
    if previous:
        revision, before = previous[0]
        change = comparison(before, report) | {"beforeReport": revision}
    versions = sources | {REPORT: report_revision}
    if not historical:
        for key, (rev, _, stale) in store.describe(list(versions)).items():
            if rev != versions[key] or stale:
                raise ValueError("Project changed during export. Recheck the current report")
    analysis = {k: report[k] for k in ("not_evaluated", "skipped", "unverified", "indoor", "method",
                                       "contacts", "service", "frequency")}
    analysis["coverage"] = coverage(report)
    analysis["shared_m"] = shared_distance(report)
    analysis["journeys"] = {r["id"]: dict(outdoorM=r["outdoorM"], detourRatio=r["detourRatio"])
                            for r in report["routes"]}
    ref = dict(key=REPORT, revision=report_revision)
    return dict(schema="mediplan.ground/1", historical=historical, versions=versions | {STUDY: study_rev},
                project=state[PROJECT][1], brief=state[BRIEF_KEY][1], organization=state[ORG][1],
                floor=floor, candidates=study["comparison"], scene=scene, analysis=analysis,
                feedback=list(feedback(report, ref)), comparison=change)
