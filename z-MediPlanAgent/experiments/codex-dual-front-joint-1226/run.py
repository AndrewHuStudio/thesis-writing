"""Invoke the original registered replay in an isolated directory, with local inputs only."""
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / 'codex-multinode-spine-1226'
run = runpy.run_path(str(OLD / 'replay.py'))['run']
run.__globals__['HERE'] = HERE
run.__globals__['replay'].ACCEPTANCE = HERE.parent
sys.path[:0] = [str(HERE), str(OLD)]


if __name__ == '__main__':
    for n in sys.argv[2:]:
        run(int(n), 'dual', sys.argv[1])
