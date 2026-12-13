"""Additional matched total solve budget. Never overwrite primary B."""
import sys
from experiments.layout02g_cases import read, save, ACCEPTANCE
from experiments.layout02g_repair import evaluate
from experiments.layout02g_embed import solve


def compare(root):
    prior=read(root/'stats.json')['train']['types']
    for p in sorted(root.glob('*/*/comparison.json')):
        d=read(p.parent/'program.json')
        steps=read(p)['trials']
        limit=sum(s['limit'] for s in steps.values())
        dest=p.parent/'long.json'
        if dest.exists():
            raise FileExistsError(dest)
        rec=solve(d,prior,limit=limit)
        save(dest,rec|dict(metrics=evaluate(d,rec,prior,False)))
        print(p.parts[-3:],limit,rec['status'],flush=True)


if __name__=='__main__':
    compare(ACCEPTANCE/sys.argv[1])
