"""Feasibility localization: same new structure-guided candidate, shared-cell solver alone.
Not a structural pass and not a replacement for joint attempt."""
from pathlib import Path
import sys,inspect
import joint_phase as J
src=inspect.getsource(J.run)
src=src.replace("id=f'joint_phase{phase}_{seed}'","id=f'cell_only_phase{phase}_{seed}'")
src=src.replace("src=src.replace(\"active.update(k for k in raw if G['nodes'][k]['group'] in ('public','back'))\",\"active.update(raw)\")","")
src=src.replace("m,R,I,L,cats,doors,shell,per,active,ax=runbuild(cfg)","m,R,I,L,cats,doors,shell,per,active,ax=base_build(cfg);m._supports={};m._on={};m._core={}")
src=src.replace("scope='variable support coverage, all rooms/lines adjustable, exact shared cells and exterior reachability, support-on-wall, actual adjacent span, real column net area and door clearance, 3m/2.4m protected continuous strips, 0.6m seat reserve each side, same 46 room+14 spaces'","scope='localization ablation cell-only, structural support disabled, original clinical graph retained; no strict structure/width pass'")
env=dict(J.__dict__);exec(compile(src,'<cell-only-phase>','exec'),env)
if __name__=='__main__':env['run'](int(sys.argv[1]),int(sys.argv[2]))
