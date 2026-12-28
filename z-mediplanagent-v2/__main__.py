import sys

sys.dont_write_bytecode = True
from app.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
