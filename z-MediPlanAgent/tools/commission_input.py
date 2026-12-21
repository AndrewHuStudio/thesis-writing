"""Require an explicit Analyst schedule when only a metric parcel and clinical counts exist."""

from collections import Counter
from dataclasses import replace
from shapely import Polygon, Point

from core.tools import ToolError, object_schema
from layout_engine.site import anchors

TEXT = dict(type="string", minLength=1, maxLength=60)
KEY = TEXT | dict(pattern=r"^[^@$\s]+$")
METRES = dict(type="number", exclusiveMinimum=0)
USES = (
    "consultation",
    "hall",
    "triage",
    "examination",
    "treatment",
    "registration",
    "toilet",
    "service",
    "vertical_core",
    "office",
    "staff_support",
    "sterile_supply",
    "storage",
    "waste_handling",
    "building_services",
    "equipment_room",
    "laboratory",
    "pharmacy",
    "pharmacy_counter",
)
ROOM = object_schema(
    name=TEXT, kind=dict(enum=list(USES)), service=TEXT, area=METRES, cap=METRES, short=METRES
)
TRIP = object_schema(
    id=TEXT,
    role=dict(
        enum=["patient", "staff", "logistics", "waste", "family", "diagnosis", "upper", "main_counter"]
    ),
    stops=dict(type="array", items=TEXT, minItems=2, maxItems=24),
)


def bind(store, tool):
    p = store.read(["project"])["project"][1] or {}
    extra = {}
    if not p.get("rooms"):
        extra["rooms"] = dict(
            type="object", propertyNames=KEY, minProperties=1, maxProperties=120, additionalProperties=ROOM
        )
    if not p.get("trips"):
        extra["trips"] = dict(type="array", minItems=1, maxItems=500, items=TRIP)
    if not extra:
        return tool
    return replace(
        tool,
        parameters=object_schema(**tool.parameters["properties"], **extra),
        description=tool.description
        + " Propose missing room dimensions and ordered trips. @ denotes the assigned entrance.",
    )


def complete(p, args):
    for key in ["rooms", "trips"]:
        if not p.get(key) and args.get(key):
            p[key] = args[key]
    if not p.get("rooms") or not p.get("trips"):
        raise ToolError("missing_obligations", "Need room uses, dimensions and journey demands")
    site = p["layout_site"]
    try:
        boundary = site["boundary"]["polygon"]
        land = Polygon(boundary["exterior"], boundary.get("holes", []))
        if not land.is_valid or not anchors(p):
            raise ValueError("Missing parcel or approach")
        for key, pt in anchors(p).items():
            if not land.buffer(1e-6).covers(Point(pt)):
                raise ValueError("Offsite approach " + key)
        for r in site["buildable_areas"]:
            shape = r["polygon"]
            if not land.buffer(1e-6).covers(Polygon(shape["exterior"], shape.get("holes", []))):
                raise ValueError("Buildable bounds exceed parcel")
    except (ValueError, TypeError, KeyError) as exc:
        raise ToolError("site", str(exc)) from exc
    rooms = p["rooms"]
    ids = set()
    reached = set()
    for t in p["trips"]:
        if (
            t["id"] in ids
            or len(t["stops"]) < 2
            or "@" not in t["stops"]
            or any(k != "@" and k not in rooms for k in t["stops"])
        ):
            raise ToolError("invalid_trip", t["id"])
        ids.add(t["id"])
        if t["role"] == "patient":
            reached.update(t["stops"])
    counts = Counter()
    uses = set()
    for key, r in rooms.items():
        if key.startswith(("$", "@")) or r["short"] <= 0 or not 0 < r["area"] <= r["cap"]:
            raise ToolError("invalid_schedule", key)
        uses.add(r["kind"])
        if r["kind"] == "consultation":
            counts[r["service"]] += 1
            if key not in reached:
                raise ToolError("no_patient_journey", key)
    expected = p.get("scale") or p.get("departments")
    if expected and dict(counts) != expected:
        raise ToolError("clinic_counts", str(expected))
    for flag, required in (("pharmacy", {"pharmacy", "pharmacy_counter"}), ("lab", {"laboratory"})):
        if p.get(flag) and not required <= uses:
            raise ToolError("required_service", flag)
    if p.get("imaging") and not any(
        r["kind"] == "examination" and "影像" in r["service"] for r in rooms.values()
    ):
        raise ToolError("required_service", "imaging")
