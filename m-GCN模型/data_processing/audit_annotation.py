"""Read-only checks for an existing outpatient annotation."""

from collections import Counter
from math import comb, isfinite
import re
from xml.etree import ElementTree

from PIL import Image
from shapely.geometry import Polygon

UNCERTAIN = re.compile('unknown|unconfirmed|unclassified|undetermined|待核|未知|未确认', re.I)
RELATION_TYPES = {'access', 'service', 'shared_wall', 'entrance'}


def image_checks(path, size):
    with Image.open(path) as image:
        actual = image.size
        thumb = image.convert('RGBA').convert('L').resize((17, 16), Image.Resampling.LANCZOS)
    pixels = list(thumb.getdata())
    signature = sum(1 << (y * 16 + x) for y in range(16) for x in range(16)
                    if pixels[y * 17 + x] > pixels[y * 17 + x + 1])
    return actual == size, signature


def valid_point(point, width, height):
    return (isinstance(point, list) and len(point) == 2
            and all(type(value) in (int, float) and isfinite(value) for value in point)
            and 0 <= point[0] <= width and 0 <= point[1] <= height)


def valid_polygon(points, width, height):
    if (not isinstance(points, list) or len(points) < 3
            or not all(valid_point(point, width, height) for point in points)):
        return False
    polygon = Polygon(points)
    return polygon.is_valid and polygon.area > 0


def svg_openings(path):
    with path.open('rb') as stream:
        return Counter(node.attrib['data-opening-id'] for _, node in ElementTree.iterparse(stream, ('start',))
                       if 'data-opening-id' in node.attrib)


def inspect_graph(data, issue):
    width, height = (data['image'][key] for key in ('width', 'height'))
    spaces, relations = data['spaces'], data['relations']
    nodes = Counter(space['id'] for space in spaces)
    relation_ids = Counter(row['id'] for row in relations)
    for geom in ((space['id'], space.get('polygon_px')) for space in spaces):
        if not valid_polygon(geom[1], width, height):
            issue('polygon_invalid', geom[0])
    for identifier, count in nodes.items():
        if count > 1:
            issue('duplicate_node_id', identifier)
    for identifier, count in relation_ids.items():
        if count > 1:
            issue('duplicate_relation_id', identifier)

    seen, relations_by_type = set(), Counter()
    openings, access_pairs, with_opening = Counter(), set(), set()
    cooccurrence = {}
    for row in relations:
        identifier = row['id']
        kind, source, target = (row.get(key) for key in ('type', 'source', 'target'))
        relations_by_type[kind] += 1
        if kind not in RELATION_TYPES:
            issue('unknown_relation_type', identifier, str(kind))
            continue
        if kind == 'entrance':
            if source is not None or target not in nodes:
                issue('invalid_endpoint', identifier, f'{source} → {target}')
            continue
        if source not in nodes or target not in nodes or source == target:
            issue('invalid_endpoint', identifier, f'{source} → {target}')
            continue
        pair = tuple(sorted((source, target)))
        if (kind, pair) in seen:
            issue('duplicate_relation_pair', identifier, '/'.join(pair))
        seen.add((kind, pair))
        cooccurrence.setdefault(pair, set()).add(kind)
        if kind != 'access':
            if row.get('openings'):
                issue('opening_on_non_access', identifier)
            continue
        access_pairs.add(pair)
        for opening in row.get('openings', []):
            opening_id = opening.get('id')
            if not opening_id or opening.get('kind') not in {'door', 'open_passage'} or not valid_point(
                    opening.get('position_px'), width, height):
                issue('invalid_opening', identifier, str(opening_id))
                continue
            openings[opening_id] += 1
            with_opening.add(pair)
    for identifier, count in openings.items():
        if count > 1:
            issue('duplicate_opening_id', identifier)

    connected = {node for pair in access_pairs for node in pair}
    eligible = {s['id'] for s in spaces if s.get('level') != 'landscape'
                and s.get('type') not in {'courtyard', 'landscape'}}
    indoor_pairs = {pair for pair in access_pairs if set(pair) <= eligible}
    indoor_located = indoor_pairs & with_opening
    counts = {
        'nodes': len(spaces), 'usable_node_ids': len(nodes), 'relation_rows': len(relations),
        'pairs': comb(len(nodes), 2), 'recorded_access': len(access_pairs),
        'located_access': len(with_opening), 'unlocated_access': len(access_pairs - with_opening),
        'raw_confirmed_negative': 0, 'unlabeled_pairs': comb(len(nodes), 2) - len(access_pairs),
        'isolated_nodes': len(nodes.keys() - connected), 'valid_openings': sum(openings.values()),
        'no_access_service_pairs': sum('service' in types and 'access' not in types for types in cooccurrence.values()),
        'no_access_shared_wall_pairs': sum('shared_wall' in types and 'access' not in types for types in cooccurrence.values()),
        'indoor_candidate_nodes': len(eligible), 'indoor_candidate_pairs': comb(len(eligible), 2),
        'indoor_recorded_access': len(indoor_pairs), 'indoor_located_access': len(indoor_located),
        'indoor_unlocated_access': len(indoor_pairs - indoor_located),
        'unknown_type_nodes': sum(s.get('type') in (None, '', 'unknown') for s in spaces),
        'uncertain_scope_nodes': sum(not s.get('scope') or bool(UNCERTAIN.search(s['scope'])) for s in spaces),
    }
    return counts, openings, relations_by_type, cooccurrence
