"""Demand CLI: pull | build | serve | status.

python demand.py pull --out <dir>          re-pull TED (free API, no key) into raw JSON pages
python demand.py build --raw <dir>         model the raw pages into data/demand.db
python demand.py serve --port 8085         serve the page and /api/data
python demand.py status                    facts of the current build
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src import db  # noqa: E402


def cmd_pull(args):
    from src import ted_pull

    ted_pull.pull_all(args.out, dry_run=args.dry_run)


def cmd_build(args):
    raw = args.raw or os.environ.get("DEMAND_RAW_DIR")
    if not raw:
        raise SystemExit("give --raw <dir> or set DEMAND_RAW_DIR")
    facts, _ = db.build(raw, args.db)
    print(json.dumps(facts, indent=1, ensure_ascii=False))


def cmd_serve(args):
    from src import server

    server.serve(args.port, args.db, args.host)


def cmd_status(args):
    conn = db.connect(args.db)
    print(json.dumps(db.meta(conn, "facts"), indent=1, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(prog="demand")
    p.add_argument(
        "--db",
        default=None,
        help="path to demand.db (default data/demand.db or $DEMAND_DB)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("pull")
    s.add_argument("--out", required=True)
    s.add_argument(
        "--dry-run",
        action="store_true",
        help="print the queries and page estimate, call nothing",
    )
    s.set_defaults(fn=cmd_pull)
    s = sub.add_parser("build")
    s.add_argument("--raw", default=None)
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("serve")
    s.add_argument(
        "--port", type=int, default=int(os.environ.get("DEMAND_PORT", "8085"))
    )
    s.add_argument("--host", default="127.0.0.1")
    s.set_defaults(fn=cmd_serve)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
