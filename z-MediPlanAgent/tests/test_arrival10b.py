"""The same recess is not convertible when facing a designated outdoor use."""

from layout_engine import arrival10b as a
from shapely import box
import pytest


@pytest.mark.parametrize("axis", [0, 1])
def test_entry_front_permission(monkeypatch, axis):
    def transform(r):
        return r if not axis else [r[1], r[0], r[3], r[2]]

    rects = {
        k: transform(q) for k, q in {"H": [6, 0, 11, 12], "N": [0, 12, 9, 20], "S": [0, 0, 6, 6]}.items()
    }
    strip = transform([0, 6, 6, 12])
    entry = dict(a="H", b="@main", axis=axis, point=[6, 9] if not axis else [9, 6])
    pocket = dict(condition="entry", bounds=strip, area_m2=36)
    row = dict(
        plan=dict(boxes=rects, doors=[entry], courts=[]), check=dict(enclosure=dict(other_recesses=[pocket]))
    )
    monkeypatch.setattr(a, "domain", lambda p: box(-5, -5, 25, 25))
    site = a.recess({}, row, designation="unprogrammed")
    assert site and site["face"] == axis
    for name in ("court", "approach", "entry plaza", None):
        assert not a.recess({}, row, designation=name)
    assert not a.recess({}, row, designation="unprogrammed", protected=[box(*strip)])
    row["plan"]["courts"] = [dict(outline=list(box(*strip).exterior.coords))]
    assert not a.recess({}, row, designation="unprogrammed")
    row["plan"]["courts"] = []
    monkeypatch.setattr(a, "domain", lambda p: box(2, 2, 25, 25))
    assert not a.recess({}, row, designation="unprogrammed")
