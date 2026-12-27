"""Continuation correction: apply original clear-span guard in joint CP before any readback."""
from pathlib import Path
import sys,inspect
import joint_phase as J
P=Path(__file__).resolve().parent
# Use the same continuation source, but apply missing original max clear-span rule explicitly.
src=(P/'continuation.py').read_text(encoding='utf-8-sig')
src=src.replace("env=dict(J.__dict__);exec", """src=src.replace('rg={k:[(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b] for k,b in R.items()}','from layout_engine.floor_policy import span_limits,public_spans;span_limits(m,R,public_spans(C));rg={k:[(list(z.proto.domain)[0],list(z.proto.domain)[-1]) for z in b] for k,b in R.items()}')
src=src.replace("id=f'continue_phase{phase}_{seed}'","id=f'continue_phase{phase}_{seed}_span_corrected'")
env=dict(J.__dict__);exec""")
ns=dict(__name__='__main__',__file__=str(P/'continuation.py'));exec(compile(src,'<corrected-continuation>','exec'),ns)
