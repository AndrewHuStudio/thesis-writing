"""Frozen Phase 05-B rule set for an undirected, unweighted message graph."""

from collections import Counter, defaultdict
from itertools import combinations, product
from typing import NamedTuple


VERSION = '05-B.1'
FAMILIES = ('local', 'business', 'circulation')
MISSING = {'unknown', 'not_applicable'}
BACKGROUND = {'courtyard', 'landscape'}
DEDICATED = {'outpatient', 'emergency', 'preventive_health', 'inpatient'}
SHARED_PUBLIC = 'shared_public_service'
SHARED_MEDICAL = 'shared_medical_technical'
INFECTIOUS = 'infectious_outpatient'

RECEPTION = {'registration', 'triage'}
CLINICAL = {'consultation', 'examination', 'treatment', 'imaging', 'rehabilitation',
            'observation', 'resuscitation', 'operating_room', 'ward', 'isolation'}
CARE_SUPPORT = {'nurse_station', 'patient_preparation', 'medication_preparation',
                'equipment_room', 'auxiliary_room', 'storage'}
BACKBONE = {'corridor', 'entrance', 'vertical_core', 'vestibule', 'hall'}
ZONE_INTERFACE = {'corridor', 'entrance', 'vestibule', 'hall', 'registration', 'triage'}
PUBLIC_ZONES = {'Z01', 'Z02', 'Z03', 'Z04', 'Z05', 'Z06', 'Z08', 'Z09', 'Z10', 'Z11', 'Z12'}
LIVED_ZONES = {'Z01', 'Z02', 'Z03', 'Z04', 'Z06', 'Z07', 'Z08', 'Z09', 'Z10'}
HUB_TYPES = {'hall', 'corridor', 'entrance', 'vestibule', 'vertical_core', 'nurse_station',
             'registration', 'triage', 'pharmacy_counter', 'pharmacy', 'building_control'}


class Space(NamedTuple):
    type: str
    level: str
    known: str
    scope: str
    functional_zone: str


class PairRule(NamedTuple):
    name: str
    left_zones: set[str]
    left_types: set[str]
    right_zones: set[str]
    right_types: set[str]
    shared: str | None = None
    shared_clients: frozenset[str] = frozenset()


# Rows are in priority order within each family. Orientation here expresses the
# workflow roles only. The emitted edge is undirected.
LOCAL = (
    PairRule('reception_waiting', LIVED_ZONES, RECEPTION, LIVED_ZONES, {'hall'}),
    PairRule('waiting_care', LIVED_ZONES, {'hall'}, LIVED_ZONES, CLINICAL),
    PairRule('clinical_support', LIVED_ZONES, CLINICAL, LIVED_ZONES, CARE_SUPPORT),
    PairRule('procedure_recovery', {'Z06', 'Z10'}, {'operating_room', 'resuscitation'},
             {'Z06', 'Z10'}, {'observation'}),
    PairRule('sterile_support', {'Z10'}, {'operating_room'}, {'Z10'}, {'sterile_supply'}),
    PairRule('laboratory_support', {'Z03'}, {'laboratory'}, {'Z03'}, {'equipment_room', 'storage', 'service_work_area'}),
    PairRule('pharmacy_workflow', {'Z05'}, {'pharmacy'}, {'Z05'},
             {'pharmacy_counter', 'medication_preparation', 'storage', 'service_work_area'}),
    PairRule('staff_workflow', {'Z11'}, {'office'}, {'Z11'}, {'conference', 'education', 'staff_support'}),
    PairRule('logistics_support', {'Z12'}, {'hospital_logistics'}, {'Z12'}, {'storage', 'service_work_area'}),
    PairRule('building_support', {'Z13'}, {'building_control'}, {'Z13'}, {'building_services'}),
)
BUSINESS = (
    PairRule('public_intake', {'Z02', 'Z04', 'Z08'}, {'hall', 'consultation', 'examination', 'treatment'},
             {'Z01'}, {'hall', 'registration', 'triage'}, SHARED_PUBLIC, frozenset({'outpatient', 'preventive_health'})),
    PairRule('diagnostic_referral', {'Z02', 'Z06', 'Z08', 'Z09'},
             {'consultation', 'examination', 'triage', 'resuscitation', 'ward', 'nurse_station'},
             {'Z03'}, {'imaging', 'laboratory', 'examination'}, SHARED_MEDICAL, frozenset(DEDICATED)),
    PairRule('treatment_referral', {'Z02', 'Z06', 'Z08'}, {'consultation', 'examination', 'resuscitation'},
             {'Z04'}, {'treatment', 'rehabilitation', 'observation'}, SHARED_MEDICAL, frozenset(DEDICATED)),
    PairRule('medication_service', {'Z01', 'Z02'}, {'registration', 'hall', 'consultation'},
             {'Z05'}, {'pharmacy_counter', 'pharmacy'}, SHARED_MEDICAL, frozenset({'outpatient'})),
    PairRule('clinical_staff', {'Z02', 'Z04', 'Z06', 'Z08', 'Z09'}, {'nurse_station', 'consultation', 'treatment'},
             {'Z11'}, {'office', 'staff_support'}),
)
CIRCULATION = ('zone_corridor', 'zone_core_interface', 'backbone', 'zone_interface', 'scoped_corridor')
RULE_FAMILY = {rule.name: 'local' for rule in LOCAL} | {rule.name: 'business' for rule in BUSINESS}
RULE_FAMILY.update(dict.fromkeys(CIRCULATION, 'circulation'))
RULE_ORDER = {rule: order for order, rule in enumerate(RULE_FAMILY)}
# Regular/confirmed-hub endpoint caps, counted separately per family.
DEGREE_CAPS = {'local': (12, 24), 'business': (6, 16), 'circulation': (6, 32)}
BACKBONE_CAP = 64


def applicable_zone(space):
    return space.functional_zone not in MISSING


def confirmed_use(space):
    return space.known == 'confirmed' and space.type not in MISSING


def same_scope(a, b):
    return a.scope == b.scope and a.scope not in MISSING


def eligible(space):
    return (space.type not in BACKGROUND and space.level != 'landscape'
            and space.scope != 'not_applicable' and space.functional_zone != 'not_applicable')


def scope_agrees(a, b):
    return same_scope(a, b) or 'unknown' in (a.scope, b.scope)


def orientation_matches(a, b, rule):
    return (a.functional_zone in rule.left_zones and a.type in rule.left_types
            and b.functional_zone in rule.right_zones and b.type in rule.right_types)


def business_match(a, b, rule):
    if not orientation_matches(a, b, rule):
        return False
    return ((same_scope(a, b) and a.scope in DEDICATED)
            or (a.scope in rule.shared_clients and b.scope == rule.shared))


def backbone(space):
    return (confirmed_use(space) and space.functional_zone == 'Z14' and space.type in BACKBONE
            and (space.level != 'core_block' or space.type == 'vertical_core'))


def zone_interface(a, b):
    if not (backbone(a) and confirmed_use(b) and b.functional_zone in PUBLIC_ZONES
            and b.type in ZONE_INTERFACE and b.level != 'core_block'):
        return False
    if b.scope == 'unknown':
        return a.scope == SHARED_PUBLIC and b.functional_zone == 'Z01'
    return same_scope(a, b) or (a.scope == SHARED_PUBLIC and b.scope != 'emergency')


def corridor_target(a, b):
    return (a.type == 'corridor' and confirmed_use(a) and a.level != 'core_block'
            and b.type not in {'corridor', 'vertical_core'} and b.level != 'core_block')


def circulation_match(a, b, same_zone):
    if same_zone and a.functional_zone != 'Z14' and scope_agrees(a, b):
        for anchor, target in ((a, b), (b, a)):
            if corridor_target(anchor, target) and (confirmed_use(target) or same_scope(anchor, target)):
                return 'zone_corridor'
            if (anchor.type == 'vertical_core' and confirmed_use(anchor) and confirmed_use(target)
                    and target.type in {'corridor', 'entrance', 'vestibule'} and target.level != 'core_block'):
                return 'zone_core_interface'
    if backbone(a) and backbone(b) and a.type != b.type and scope_agrees(a, b):
        return 'backbone'
    if zone_interface(a, b) or zone_interface(b, a):
        return 'zone_interface'
    if ('unknown' in (a.functional_zone, b.functional_zone) and same_scope(a, b) and a.scope in DEDICATED
            and a.functional_zone != 'Z14' and b.functional_zone != 'Z14' and confirmed_use(a) and confirmed_use(b)
            and (corridor_target(a, b) or corridor_target(b, a))):
        return 'scoped_corridor'
    return None


def matching_rule(a, b):
    if not (eligible(a) and eligible(b)):
        return None
    same_zone = applicable_zone(a) and a.functional_zone == b.functional_zone
    if (INFECTIOUS in (a.scope, b.scope) or 'Z07' in (a.functional_zone, b.functional_zone)) and not (
            same_zone and a.functional_zone == 'Z07' and a.scope == b.scope == INFECTIOUS):
        return None
    if confirmed_use(a) and confirmed_use(b) and 'core_block' not in (a.level, b.level):
        if same_zone and scope_agrees(a, b) and a.type != b.type:
            for rule in LOCAL:
                if orientation_matches(a, b, rule) or orientation_matches(b, a, rule):
                    return rule.name
        if applicable_zone(a) and applicable_zone(b) and not same_zone:
            for rule in BUSINESS:
                if business_match(a, b, rule) or business_match(b, a, rule):
                    return rule.name
    return circulation_match(a, b, same_zone)


def degree_cap(space, family):
    if family == 'circulation' and backbone(space):
        return BACKBONE_CAP
    regular, hub = DEGREE_CAPS[family]
    return hub if confirmed_use(space) and space.type in HUB_TYPES else regular


def build_edges(spaces):
    """Greedily admit entire semantic-group pairs, preserving exchangeability."""
    groups = defaultdict(list)
    for index, space in enumerate(spaces):
        if eligible(space):
            groups[space].append(index)

    candidates = []
    for a, b in combinations(sorted(groups), 2):
        rule = matching_rule(a, b)
        if rule is not None:
            pair_count = len(groups[a]) * len(groups[b])
            candidates.append((RULE_ORDER[rule], not same_scope(a, b), pair_count, a, b, rule))

    edges, truncated = [], Counter()
    degrees = defaultdict(Counter)
    for _, _, pair_count, a, b, rule in sorted(candidates):
        family = RULE_FAMILY[rule]
        degree = degrees[family]
        if degree[a] + len(groups[b]) > degree_cap(a, family) or degree[b] + len(groups[a]) > degree_cap(b, family):
            truncated[family] += pair_count
            continue
        degree[a] += len(groups[b])
        degree[b] += len(groups[a])
        edges.extend((min(i, j), max(i, j), rule) for i, j in product(groups[a], groups[b]))
    return sorted(edges), {family: truncated[family] for family in FAMILIES}
