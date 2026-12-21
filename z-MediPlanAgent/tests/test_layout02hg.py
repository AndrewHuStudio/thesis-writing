"""Tests read preserved full-floor attempts. No extra budget is used."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from collections import Counter
import re
import sqlite3

import pytest
from shapely import LineString,Point,box,union_all
from shapely.geometry import shape

pytest.importorskip('ortools')
from experiments.layout02hf_audit import ACCEPTANCE,read,digest,calibrate
from experiments.layout02hf_organize import Unsupported
from experiments.layout02hf_inputs import strip,validate
from experiments.layout02hg_audit import SAMPLES
from experiments.layout02hg_frame import Frame,infer,directions
from experiments.layout02hg_score import records
from experiments.layout02hg_run import policies,execute
from experiments.layout02hg_review import read_csv
from experiments.layout02hg_traffic import targets


@pytest.fixture(scope='module')
def root():
    folder = ACCEPTANCE/'layout02h-g-20261214'
    if not (folder/'evaluation.json').exists():
        pytest.skip('requires local acceptance trial')
    return folder


@pytest.fixture(scope='module')
def p(root):
    return records(root)


def test_scale_refuses_disagreement():
    assert 51<calibrate(SAMPLES)['mm_px']<53
    with pytest.raises(ValueError):
        calibrate(SAMPLES+[('bad',12000,(0,0),(0,30))])


def test_entry_can_attach_to_vertical_facade():
    from types import SimpleNamespace
    shell = box(0,0,6,9)
    a = directions(SimpleNamespace(shell=shell,anchors={'gate':(6,5),'other':(3,0)}))
    assert [r['outward'] for r in a]==[[1,0],[0,-1]]


def test_no_case_keys_in_generator():
    for k in ['run','frame','bands','links','branches']:
        s = Path('experiments/layout02hg_'+k+'.py').read_text('utf8')
        assert not re.search(r"['\"](?:S\d{3}|R\d{3}|E\d{2})['\"]",s)
        assert '哈尔滨' not in s and 'reference.json' not in s


# Undo only the known path edits for the 2026-12-14 snapshot. Check every other byte.
PATH_EDITS = {
    'experiments/layout02f_archive.py': [('BASE/"../docs/layout"/REPORT', 'BASE/"docs"/REPORT'), ('for p in files+sources}\n    entries["docs/"+REPORT] = report', 'for p in files+sources+[report]}')],
    'experiments/layout02g_cases.py': [("ROOT/'../docs/layout'", "ROOT/'docs'")],
    'experiments/layout02he_verify.py': [('../docs/layout/layout01-02', 'docs')],
    'experiments/layout02hf_audit.py': [('../docs/layout/layout01-02', 'docs')],
    'experiments/layout02hf_score.py': [('../docs/layout/layout01-02', 'docs')],

    'experiments/layout_evidence.py': [
        ('from tools.medigraph import DATASETS\n', ''),
        ('DATA = DATASETS', 'DATA = ROOT.parent / "m-GCN模型/datasets"'),
    ],
    'experiments/phase09_topology.py': [
        ('sys.path.insert(0, str(APP))', 'REPO = APP.parent\nsys.path.insert(0, str(APP))'),
        ('RESEARCH = topology_gcn.MODEL_DIR', "RESEARCH = REPO / 'm-GCN模型'"),
        ('str(topology_gcn.prediction_python())', "str(REPO / '.venv/gcn-win/Scripts/python.exe')"),
    ],
    'experiments/topology04.py': [
        ('"tools/medigraph.py", "tools/topology_gcn.py"', '"tools/topology_gcn.py"'),
    ],
}


def test_first_failure_is_preserved(root,p):
    initial = read(root/'g1.json')
    assert initial['exit']!=0 and initial['freeze']==digest(root/'freeze.json')
    assert initial['firstLog']==digest(root/'g1.log')
    assert 'horizontal projecting edge' in (root/'g1.log').read_text('utf8')
    frozen = read(root/'freeze.json')
    for k, expected in frozen['sources'].items():
        path = Path(k)
        if path.parent == Path('docs') and path.match('Layout02H-F*.md'):
            # Reverse only the two directory levels added to links in the archived reports.
            archived = Path('../docs/layout/layout01-02') / path.name
            original = archived.read_bytes().replace(b'](../../../z-MediPlanAgent/', b'](../')
            original = original.replace(b'](../../../', b'](../../')
            original = original.replace(b'](Layout02H-F.pdf)', b'](../workspace/acceptance/layout02h-f-20261214/Layout02H-F.pdf)')
            assert sha256(original).hexdigest() == expected, k
        elif k in PATH_EDITS:
            original = path.read_bytes()
            for now, then in PATH_EDITS[k]:
                assert original.count(now.encode()) == 1, k
                original = original.replace(now.encode(), then.encode())
            assert sha256(original).hexdigest() == expected, k
        else:
            assert digest(path) == expected, k
    assert initial['inputs']['combined']==validate(p.data)


def test_isolated_database_matches_manifest(root):
    with sqlite3.connect((root/'trial.sqlite3').as_uri()+'?mode=ro',uri=True) as conn:
        hashes = dict(conn.execute('select kind,sha256 from documents'))
    assert len(hashes)==4
    assert all(digest(root/'blind'/f'{k}.json')==v for k,v in hashes.items())


def test_coordinates_are_not_inputs(root,p):
    raw = read(root/'audit/reference.json')
    for s in raw['spaces']:
        if s['level']!='core_block':
            s['polygon_px'] = [[x+17,y+25] for x,y in s['polygon_px']]
    for e in raw['relations']:
        for door in e.get('openings',[]):
            door['position_px']=[0,0]
    assert strip(raw,p.data['site'])==p.data


def test_transfer_distinguishes_graph_families(p):
    assert policies(p.data)['recommendation']=='paired rails'
    earlier = ACCEPTANCE/'layout02h-f-20261214'
    if not (earlier/'blind/site.json').exists():
        pytest.skip('requires 02H-F archive')
    alt = records(earlier)
    assert policies(alt.data)['recommendation']=='projecting arms'
    assert len(infer(alt)['faces'])==9
    assert len(infer(p)['faces'])==11
    assert len(infer(p)['paired'])==2


def test_whole_component_split_has_no_double_assignment(p):
    f = Frame(p.data,policies(p.data)['jobs']['C2'])
    keys={k for k,s in f.spaces.items() if s['type']=='consultation'}
    group=f.select(keys,30000,24000)
    assert group<=keys and 24000<=f.total(group)<=30000
    with pytest.raises(Unsupported):
        f.select(keys,50,100)


def test_budget_closed(root):
    for item in ['B1','C6','C7','B0']:
        with pytest.raises(FileExistsError):
            execute(root,[item])
    rows=read(root/'evaluation.json')
    assert len(rows)==13
    for arm in 'BC':
        assert rows[arm+'1']['n']==164 and rows[arm+'1']['hard']
        assert sum(not r['hard'] for k,r in rows.items() if k.startswith(arm))==5


def test_no_invented_openings(root):
    plan=read(root/'C6/floor.json')
    edges=plan['relations']
    assert len(edges)==197
    assert len(plan['doors'])==131
    assert len({d['id'] for d in plan['doors']})==131
    without=[r for r in edges if r['kind']=='access' and r['evidence']!='located']
    assert Counter(r['evidence'] for r in without)=={'open continuity':45,'conceptual access':17,'opening unresolved':2}
    assert all(w['id'] is None for r in without for w in r['witnesses'])
    assert all(w['purpose']=='service' for r in edges if r['kind']=='service' for w in r['witnesses'])


def test_complete_plans_meet_geometric_contract(root,p):
    for k,r in read(root/'evaluation.json').items():
        if k=='A' or r['hard']:
            continue
        plan=read(root/k/'floor.json')
        cells={t:shape(v) for t,v in plan['rooms_px'].items()}
        assert cells.keys()==p.area.keys()
        assert all(cells[t].equals(v) for t,v in p.cores.items())
        assert all(abs(v.area/p.area[t]-1)<.01 for t,v in cells.items())
        assert abs(sum(v.area for v in cells.values())-union_all(list(cells.values())).area)<.001
        assert all(p.shell.covers(v) for v in cells.values())
        assert r['unchanged']==0
        assert (r['doors'],r['entries'],r['access'],r['service'])==(120,11,181,5)
        for d in plan['doors']:
            seg=LineString([(x*1000/p.mm,y*1000/p.mm) for x,y in d['segment_m']])
            for t in (d['from_id'],d['to_id']):
                assert (cells[t] if t else p.shell).boundary.buffer(.00001).covers(seg)
            if d['purpose']=='exterior':
                assert seg.centroid.distance(Point(p.anchors[d['from_id']]))<.00001


def test_public_approach_and_original_failure_both_retained(root,p):
    paths=read(root/'C6/routes.json')
    assert paths['confirmed_staff'] is None and paths['clean_soiled'] is None
    assert len([t for t in paths['scenarios'] if t['kind']=='entry' and t['verified']])==11
    wishes=[t for t in paths['scenarios'] if t['window']=='R124']
    assert wishes and all(t['stop']=='S042' and 'S041' not in t['route'] for t in wishes)
    assert read(root/'C6/frozen-review/evaluation.json')['hard']==['derived path blocked']
    assert read(root/'prior-screen/C4/evaluation.json')['entry_n']==10
    assert not any(t['verified'] for t in paths['scenarios'] if t['goal']=='S049')


def test_conceptual_interfaces_are_not_confirmed_entrance_paths(root):
    for tag, row in read(root/'evaluation.json').items():
        if row['reference'] or row['hard']:
            continue
        evidence=read_csv(root/tag/'route-evidence.csv')
        assert {r['start'] for r in evidence if r['verified']=='True'
                and r['supported_without_contact']=='False'} == {'S172','S177'}
        assert row['without_concept']=={'entry':9,'patient':35,'public_service':16}


def test_use_unknowns_and_chairs(root):
    tally=read(root/'evaluation.json')['C6']
    assert tally['passed']==38 and len(tally['unknown'])==125 and len(tally['failed'])==10
    assert tally['after_seat_pairs']==19 and not tally['chair_conflicts']
    assert tally['seats']==139 and tally['blocked_pairs']==0
    uses=read(root/'C6/usage.json')
    assert all(uses[t]['passed'] is None for t in ('S078','S124','S036'))
    assert sum(t['passed'] is True for t in uses.values())==38


def test_residual_does_not_include_public_space(root):
    for name in ['B2','C6']:
        r=read(root/'evaluation.json')[name]
        v=read_csv(root/name/'vacancy.csv')
        assert abs(sum(float(t['area_m2']) for t in v)-r['residual_m2'])<1e-5
        assert 0<r['broad_3_m2']<r['residual_m2']<r['hall_m2']
        assert r['under_1_2_m2']>0


def test_historical_failure_record_unchanged(root):
    evidence=read(root/'followup/review.json')
    assert not evidence['access'] and not evidence['missing_edges']
    rooms=read_csv(root/'followup/consultations.csv')
    assert len(rooms)==26
    assert sum(r['under_minimum']=='True' for r in rooms)==15
    assert len(evidence['initial_fails'])==20


def test_local_transfer_can_repack_existing_clinical_bays(root):
    rows=read(root/'followup/frontage-transfer.json')['results']
    assert len(rows)==2
    assert sum(len(row['members']) for row in rows)==12
    assert all(row['max_area_error']<.01 and row['supports_frontage'] for row in rows)


def test_effect_sheets_deduplicate_and_exclude_rejected_plans(root):
    for arm,source in [('F',ACCEPTANCE/'layout02h-f-20261214'),('G',root)]:
        plates=read(root/f'plates-{arm}.json')
        rows=read(source/'evaluation.json')
        complete=[row for row in plates if row['title']=='一层平面']
        expected={v['geometry_sha256'] for k,v in rows.items() if k!='A' and not v['hard']}
        assert len(complete)==len(expected)
        assert {row['geometry'] for row in complete}==expected
        assert all(row['geometry'] in expected for row in plates)
        assert all(row['doors']==(131 if arm=='G' else 101) for row in plates)
        assert read(root/'pdf-qa.json')[arm]['outside']==[]
