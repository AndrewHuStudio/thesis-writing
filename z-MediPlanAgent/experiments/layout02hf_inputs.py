"""Coordinate firewall. The placement engine consumes only these value records."""
from hashlib import sha256
import json
from pathlib import Path
import sys

from shapely import Polygon
from experiments.layout02hf_audit import table, ACCEPTANCE, read, save, fingerprint, upright

MATCH = {'consultation','examination','treatment','toilet','hall','corridor','registration',
         'staff_support','office','laboratory','storage','sterile_supply','building_services',
         'auxiliary_room','equipment_room','pharmacy_counter','entrance'}
FIELDS = {'id','type','scope','level','area_ratio','area_px2','area_m2','name'}
FILES = ['brief','topology','site','semantics']


def strip(data,site):
    mm = site['mm_px']
    spaces = []
    for s in data['spaces']:
        g = Polygon(s['polygon_px'])
        spaces.append(dict({k:s[k] for k in FIELDS-{'area_px2','area_m2'}},
                           area_px2=round(g.area,6),area_m2=g.area*mm**2/1e6))
    relations = []
    for r in data['relations']:
        record = {k:r[k] for k in ('id','source','target','type')}
        if r['type']=='access':
            record['evidence'] = [o['id'] for o in r.get('openings',[])]
        if r['type']=='entrance':
            record['entrance_type'] = r['entrance_type']
        relations.append(record)
    types = sorted(set(s['type'] for s in spaces))
    mapping = {t:(t if t in MATCH else None) for t in types}
    return dict(brief=dict(instances=sorted(spaces,key=lambda s:sha256(s['id'].encode()).digest()),
                            area_basis='annotated polygon area × square scale',tolerance=.01),
                topology=dict(relations=relations),site=site,semantics=mapping)


def validate(records):
    assert set(records)==set(FILES)
    info = records['brief']['instances']
    assert all(set(s)==FIELDS and s['area_px2']>0 for s in info)
    ids = {s['id'] for s in info}
    assert len(ids)==len(info)
    for e in records['topology']['relations']:
        assert e['target'] in ids
        assert set(e)<=set(['id','source','target','type','evidence','entrance_type'])
        if e['type']!='entrance':
            assert e['source'] in ids
        assert (e['type']=='access')==('evidence' in e)
    allowed = {'version','mm_px','axes','shell','cores','structure','courts',
               'external_voids','anchors','gross_px2','free_px2'}
    assert set(records['site'])==allowed
    assert set(records['site']['cores'])=={s['id'] for s in info if s['level']=='core_block'}
    assert all(set(a)=={'id','target','observed','wall','offset_px'} for a in records['site']['anchors'])
    return fingerprint(records)


def build(root):
    data = read(root/'audit/reference.json')
    site = read(root/'audit/boundary.json')
    records = strip(data,site)
    dst = root/'blind'
    dst.mkdir()
    for k,v in records.items():
        save(dst/f'{k}.json',v)
    table(root/'categories.csv',[dict(annotation=k,layout=v or '',status='exact' if v else 'unmapped',
          count=sum(s['type']==k for s in data['spaces'])) for k,v in records['semantics'].items()])
    table(root/'brief.csv',records['brief']['instances'])
    table(root/'audit/relations.csv',data['relations'])
    table(root/'audit/anchors.csv',site['anchors'])
    save(root/'input_hashes.json',dict(combined=validate(records),hashes={
        p.name:sha256(p.read_bytes()).hexdigest() for p in dst.iterdir()}))


if __name__=='__main__':
    build(ACCEPTANCE/sys.argv[1])
