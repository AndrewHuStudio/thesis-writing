"""Alternative corrected adaptive continuation: allow real external shape to vary; no invented courtyard."""
from pathlib import Path
import sys
P=Path(__file__).resolve().parent
src=(P/'corrected_continuation.py').read_text(encoding='utf-8-sig')
src=src.replace("src=src.replace(\"id=f'continue_phase{phase}_{seed}'\",\"id=f'continue_phase{phase}_{seed}_span_corrected'\")","src=src.replace(\"id=f'continue_phase{phase}_{seed}'\",\"id=f'continue_phase{phase}_{seed}_adaptive_span_corrected'\")")
# Undo fixed-cell source transform and use exact outside reachability again.
src=src.replace("env=dict(J.__dict__);exec\"\"\")","env=dict(J.__dict__);exec\"\"\")")
# Load corrected wrapper, but its inner continuation source has two fixed-mask substitutions disabled.
src=src.replace("src=(P/'continuation.py').read_text(encoding='utf-8-sig')","src=(P/'continuation.py').read_text(encoding='utf-8-sig'); src='\\n'.join(l for l in src.splitlines() if not (l.startswith('src=src.replace') and ('src=src[:x]+block+src[y:]' in l or 'categories=[[i,j' in l)))")
ns=dict(__name__='__main__',__file__=str(P/'corrected_continuation.py'));exec(compile(src,'<corrected-adaptive-continuation>','exec'),ns)
