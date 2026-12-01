from shapely import set_precision
from shapely.geometry import box


EPS = 1e-7


def clearance_square(point, width):
    x_coord, y_coord = point
    radius = width / 2
    return set_precision(box(x_coord - radius, y_coord - radius, x_coord + radius, y_coord + radius), 1e-8)
