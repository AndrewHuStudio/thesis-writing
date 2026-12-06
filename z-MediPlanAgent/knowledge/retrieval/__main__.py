"""Build and query the local MediPlan Knowledge index."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

from filelock import Timeout

from .api import ApiYi, ModelError
from .index import DEFAULT_DB, DEFAULT_PROCESSED, DEFAULT_VISION, active_manifest, build_index, open_index
from .search import KINDS, MODES, search


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, default=DEFAULT_DB)
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="Update the active index and reuse cached embeddings")
    build.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED)
    build.add_argument("--vision-summary", type=Path, default=DEFAULT_VISION)
    build.add_argument("--batch-size", type=int, default=24)
    build.add_argument("--workers", type=int, default=4)

    commands.add_parser("status", help="Show the active local build")
    find = commands.add_parser("search", help="Return matching passages and evidence")
    find.add_argument("query")
    find.add_argument("--kind", choices=KINDS)
    find.add_argument("--source", help="Inventory path such as standards/example.pdf")
    find.add_argument("--normative", action="store_true", help="Limit to transcribed clauses in pinned editions")
    find.add_argument("--mode", choices=MODES, default="hybrid")
    find.add_argument("--limit", type=int, default=5)
    find.add_argument("--no-rerank", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "build":
            def progress(done, total):
                if done == 0 or done == total or done % (4 * args.batch_size) == 0:
                    print(f"Embedding cache additions: {done}/{total}", file=sys.stderr, flush=True)

            result = build_index(args.index, args.processed, args.vision_summary, ApiYi.from_env(),
                                 batch_size=args.batch_size, workers=args.workers, progress=progress)
        elif args.command == "status":
            with closing(open_index(args.index)) as db:
                result = active_manifest(db)
        else:
            api = None if args.mode == "bm25" else ApiYi.from_env()
            result = search(args.index, args.query, api, kind=args.kind, source=args.source,
                            normative=args.normative, mode=args.mode, limit=args.limit, rerank=not args.no_rerank)
    except (OSError, ValueError, ModelError, sqlite3.Error, Timeout) as error:
        parser.exit(1, f"Retrieval {args.command} failed: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
