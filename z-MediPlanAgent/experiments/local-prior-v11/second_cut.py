"""Second no-residual cut generated from actual residual, same structural phase."""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent
src=(P/'corrected_continuation.py').read_text(encoding='utf-8-sig')
src=src.replace("src=(P/'continuation.py').read_text(encoding='utf-8-sig')","src=(P/'continuation.py').read_text(encoding='utf-8-sig'); src=src.replace(\"parent=read(P/f'joint_phase{phase}_{old_seed}.json')\",\"parent=read(P/'continue_phase1_46_span_corrected.json')\")")
src=src.replace("id=f'continue_phase{phase}_{seed}_span_corrected'","id=f'continue_phase{phase}_{seed}_second_cut'")
src=src.replace("env=dict(J.__dict__);exec\"\"\")","src=src.replace('radius_dm=25,index_radius=1,seconds=100','radius_dm=18,index_radius=1,seconds=100')\nenv=dict(J.__dict__);exec\"\"\")")
ns=dict(__name__='__main__',__file__=str(P/'corrected_continuation.py'));exec(compile(src,'<second-cut>','exec'),ns)
