"""Free work nodes after re-estimating public landings with all clinical cells counted."""
from functools import partial
from outreach import outward, projected

experiment = partial(projected, outreach=True, projection=partial(outward, reprice=True))
