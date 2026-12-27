"""Numeric-noise regression: exact engineering dimensions, not gap forgiveness."""
import pytest
from layout_engine.openings import common
from layout_engine.metric_precision import box, same_axis
from layout_engine.contacts11b import overlap
from layout_engine.traffic_review import touching
from shapely import union_all


def test_equivalent_metric_wall_and_reversed_endpoints():
    a=(0, 0, .1+.2, 5); b=(.3,0,6,5); c=(0,0,.3,5)
    assert common(a,b) == common(c,b) == common(b,a) == (0,.3,0,5)
    assert overlap(a,b)==5
    assert list(touching([a],[b],"E",span=2.4))
    assert union_all([box(*a),box(*b)]).geom_type=="Polygon"


@pytest.mark.parametrize("offset", [.001,-.001])
def test_physical_gap_or_overlap_is_not_a_wall(offset):
    a=(0,0,.3,5);b=(.3+offset,0,6,5)
    assert not same_axis(a[2],b[0])
    assert common(a,b) is None


def test_point_and_short_contacts_are_not_clear_passages():
    assert common((0,0,1,1),(1,1,2,2)) is None
    assert not list(touching([(0,0,1,1)],[(1,0,2,1)],span=2.4))
