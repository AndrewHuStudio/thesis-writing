from pathlib import Path
p=Path(__file__).resolve().parent
src=(p/'multi.py').read_text(encoding='utf-8-sig')
prefix=src.rsplit("ns=dict(__name__='__main__'",1)[0]
ns={'__name__':'__main__','__file__':str(p/'multi.py')};exec(compile(prefix,'<prepare-multi>','exec'),ns)
base=ns['base']
base=base.replace('M.O=(5.3,5.3)', '''M.O=(5.3,5.3)
old_geomcell=M.geomcell
M.geomcell=lambda c:[round(v,6) for v in old_geomcell(c)]
audit.geomcell=M.geomcell''').replace('v15_branch_55_35.json','v15_dual_56_40.json')
# Multi-stage actual geometry feedback still hard for at least 2 cells per previous recess; no fake external program.
env={'__name__':'__main__','__file__':str(p/'solve.py')};exec(compile(base,'<canonical-dual-shared-coordinate>','exec'),env)
