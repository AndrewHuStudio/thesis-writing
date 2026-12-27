from pathlib import Path
import sys
p=Path(__file__).resolve().parent
src=(p/'pods.py').read_text(encoding='utf8-sig' if False else 'utf-8-sig')
form=sys.argv.pop()
src=src.replace('m.add(sum(occ)>=2);m.add(sum(occ)<=3)', 'm.add(sum(occ)==2);'+('m.add(occ[0]==occ[2]);m.add(occ[1]==occ[3])' if form=='opposite' else 'm.add(occ[0]+occ[2]==1);m.add(occ[1]+occ[3]==1)'))
ns=dict(__name__='__main__',__file__=str(p/'pods.py'));exec(compile(src,'<hub-form-options>','exec'),ns)
