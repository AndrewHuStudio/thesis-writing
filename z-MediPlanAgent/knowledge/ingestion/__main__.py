"""Compatibility entry point for foundation ingestion."""

from .text.__main__ import arguments, run


if __name__ == "__main__":
    raise SystemExit(run(arguments()))
