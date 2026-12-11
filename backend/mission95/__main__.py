"""Run the server (python -m mission95), import/export B2MML or load JSON from the command line.

    python -m mission95                                  start the server
    python -m mission95 import [--dry-run] FILE...       import B2MML XML files or zip archives together
    python -m mission95 export DIRECTORY                 write the B2MML documents of every model area
    python -m mission95 load [--dry-run] FILE...         load JSON files of objects ({"collection": [...]})
"""

import argparse
import os
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(prog="mission95", description=__doc__.strip().splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    imp = sub.add_parser("import", help="import B2MML files (all together, or not at all)")
    imp.add_argument("files", nargs="+", type=Path)
    imp.add_argument("--dry-run", action="store_true", help="check and report, store nothing")
    exp = sub.add_parser("export", help="export every model area as B2MML")
    exp.add_argument("directory", type=Path)
    load = sub.add_parser("load", help="load JSON files of objects (all together, or not at all)")
    load.add_argument("files", nargs="+", type=Path)
    load.add_argument("--dry-run", action="store_true", help="check, store nothing")
    args = parser.parse_args()

    from .app import create_app

    if args.command is None:
        import uvicorn
        uvicorn.run(create_app(), host=os.environ.get("MISSION95_HOST", "127.0.0.1"),
                    port=int(os.environ.get("MISSION95_PORT", "3010")))
        return

    from . import b2mml
    from .loader import load_documents
    from .repo import ApiError

    engine = create_app(static_dir="no-such-dir").state.engine      # also creates the tables
    with engine.connect() as conn:
        tx = conn.begin()
        if args.command == "export":
            args.directory.mkdir(parents=True, exist_ok=True)
            for area in b2mml.DOCUMENTS:
                for name, data in b2mml.export_files(conn, area):
                    (args.directory / name).parent.mkdir(parents=True, exist_ok=True)
                    (args.directory / name).write_bytes(data)
                    print(f"wrote {args.directory / name}")
            tx.rollback()
            return
        if args.command == "load":
            try:
                report = load_documents(conn, [(f.name, f.read_bytes()) for f in args.files], "cli")
            except ApiError as e:
                tx.rollback()
                raise SystemExit(e.message + (": " + "; ".join(e.details) if e.details else ""))
            tx.rollback() if args.dry_run else tx.commit()
            for key in ("created", "replaced"):
                for name, n in report[key].items():
                    print(f"{key:>9}  {n:4}  {name}")
            print(f"{report['objects']} objects" + (" checked; nothing stored (dry run)" if args.dry_run else " loaded"))
            return
        try:
            report = b2mml.import_documents(conn, [(f.name, f.read_bytes()) for f in args.files], "cli")
        except ApiError as e:
            tx.rollback()
            raise SystemExit(f"{e.message}: " + "; ".join(e.details or []))
        tx.rollback() if args.dry_run else tx.commit()
    for key in ("created", "updated", "unchanged"):
        for name, n in report[key].items():
            print(f"{key:>9}  {n:4}  {name}")
    for w in report["warnings"]:
        print("warning:", w)
    print(f"{report['objects']} objects" + (" checked; nothing stored (dry run)" if args.dry_run else " imported"))


if __name__ == "__main__":
    main()
