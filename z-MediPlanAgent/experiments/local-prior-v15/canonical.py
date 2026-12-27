from pathlib import Path
p=Path(__file__).resolve().parent
src=(p/'multi.py').read_text(encoding='utf-8-sig')
# Execute wrapper definitions but not last execution; modify actual source held as base directly.
prefix=src.rsplit("ns=dict(__name__='__main__'",1)[0]
ns={'__name__':'__main__','__file__':str(p/'multi.py')};exec(compile(prefix,'<prepare-multi>','exec'),ns)
base=ns['base']
base=base.replace('M.O=(5.3,5.3)', '''M.O=(5.3,5.3)
old_geomcell=M.geomcell
M.geomcell=lambda c:[round(v,6) for v in old_geomcell(c)]
audit.geomcell=M.geomcell''').replace('v15_branch_55_35.json','v15_branch_68_09.json')
env={'__name__':'__main__','__file__':str(p/'solve.py')};exec(compile(base,'<canonical-shared-coordinate>','exec'),env)
