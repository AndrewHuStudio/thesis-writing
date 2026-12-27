import argparse,collections,csv,hashlib,json,pathlib,xml.etree.ElementTree as E
from PIL import Image
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',required=True,type=pathlib.Path);ap.add_argument('--output',required=True,type=pathlib.Path);a=ap.parse_args();root=a.root.resolve();out=a.output.resolve()
 m=read(out/'manifest.json');ds=root/'m-MediGraph/datasets';fm=read(ds/'manifest.json');tax=read(ds/'taxonomy.json');source={s['sample_id']:s for s in fm['samples']};qa=read(out.parent/'full/manifest.json');suggest=read(out.parent/'suggestions/manifest.json')
 assert len(m['samples'])==110 and len(qa['samples'])==110 and len(suggest['samples'])==110
 for s in fm['samples']:
  for f in s['files'].values():assert sha(root/f['path'])==f['sha256']
 for freeze in [out/'source-freeze.json',out.parent/'full/source-freeze.json',out.parent/'suggestions/source-freeze.json']:
  assert all(sha(root/f)==h for f,h in read(freeze).items())
 V={z for z in tax['functional_zones'] if z.startswith('Z')};counts=collections.Counter();gc=collections.Counter();bs=collections.Counter();group_size=collections.Counter()
 for s in m['samples']:
  sid=s['sample_id'];t=out/sid;d=read(t/'integrated.json');o=read(root/source[sid]['files']['annotation']['path'])
  assert all(sha(t/f)==h for f,h in s['files'].items())
  assert len(d['rooms'])==len(o['spaces']) and d['relations']['raw_typed']==o['relations']
  orig={r['id']:r for r in o['spaces']};rs={r['space_id']:r for r in d['rooms']};assert set(orig)==set(rs)
  filtered=d['relations']['training_screen_safe_graph'];ex=set(d['training_screen_summary']['excluded_ids'])
  assert set(filtered['retained_space_ids'])==set(orig)-ex and filtered['reviewed_access_pairs']==d['relations']['reviewed_direct_access']['access']
  assert not any(k in ex for e in d['relations']['reviewed_direct_access']['access'] for k in e)
  for k,n in rs.items():
   assert n['geometry']['polygon_px']==orig[k]['polygon_px'] and n['suggested']['name']
   assert n['suggested']['zone'] in V|{'not_applicable'}
   assert n['training_screen']['status'] in {'include','exclude','uncertain'}
   counts[n['training_screen']['status']]+=1;counts['nodes']+=1
   if n['suggested']['zone']!='not_applicable':bs[n['suggested']['board']]+=1
   x,y=d['floor']['coordinate_system']['width_normalized']['origin_px'];w=d['floor']['coordinate_system']['width_normalized']['reference_length_px'];g=n['width_normalized_geometry']
   assert all(abs(p[0]*w+x-v[0])<1e-7*max(w,1) and abs(p[1]*w+y-v[1])<1e-7*max(w,1) for p,v in zip(g['polygon_width_normalized'],orig[k]['polygon_px']))
  for g in d['candidate_groups']:gc[g['confidence']]+=1;group_size['singleton']+=len(g['member_space_ids'])==1
  assert {k for g in d['candidate_groups'] for k in g['member_space_ids']}=={k for k,n in rs.items() if n['suggested']['zone']!='not_applicable'}
  # Independent TSV, each SVG and PNG readback; real edge endpoints verified again.
  with (t/'rooms.tsv').open(encoding='utf-8-sig') as f:assert len(list(csv.DictReader(f,delimiter='\t')))==len(rs)
  with (t/'region-groups.tsv').open(encoding='utf-8-sig') as f:assert len(list(csv.DictReader(f,delimiter='\t')))==3+14+len(d['observed_regions'])+len(d['candidate_groups'])
  assert all('member_geometry' in q for q in list(d['boards'].values())+list(d['functional_zones'].values())+d['candidate_groups']+d['observed_regions'])
  assert all(q.get('suggested_group_name') for q in d['candidate_groups'])
  for name in ['macro','zones','names','regions','access','screening']:
   doc=E.parse(t/(name+'.svg'));ids={n.get('id'):n for n in doc.getroot().iter() if n.get('id')}
   assert {k[5:] for k in ids if k.startswith('room-')}==set(rs)
   if name=='access':assert {(v.get('data-source'),v.get('data-target')) for k,v in ids.items() if k.startswith('edge-')}=={tuple(e) for e in d['relations']['reviewed_direct_access']['access']}
  with Image.open(t/'overview.png') as im:im.verify()
  counts['access']+=len(d['relations']['reviewed_direct_access']['access']);counts['raw']+=len(d['relations']['raw_typed']);counts['groups']+=len(d['candidate_groups']);counts['regions']+=len(d['observed_regions'])
 assert counts['nodes']==10523 and counts['access']==10494 and counts['raw']==12304 and counts['exclude']==164
 assert counts['include']+counts['uncertain']+counts['exclude']==counts['nodes']
 assert bs.total()==10374
 print('PASS: 110 plans; original hashes / polygons / relationships; 110 TSV+JSON; 660 SVG; 110 PNG; same-scale inversion; safe graph; 14-category and 3-board coverage')
 print('counts',dict(counts),'boards',dict(bs),'candidate group confidence',dict(gc),'singleton',dict(group_size))
if __name__=='__main__':main()

