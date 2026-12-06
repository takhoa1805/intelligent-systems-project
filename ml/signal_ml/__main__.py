"""Signal Shop recommender pipeline.

Commands
  run                 train a new version, then evaluate it (basket completion)
  train               mine rules, train embeddings, store a new version's artefacts
  evaluate [VERSION]  basket completion on the held-out window vs the popularity baseline
  review [VERSION] [--import | --force]
                      export a blind similar-product review sheet, or import the filled sheet;
                      --force replaces a sheet that already holds judgements
  publish [VERSION]   check the acceptance criteria; mark the version published or rejected
  activate VERSION    serve this published version from the API
  deactivate          serve no learned model (API falls back to the placeholder)
  delete VERSION      remove a non-active version and its artefacts
  list                recent versions with their key metrics
  show [VERSION]      full parameters, dataset and metrics of a version

VERSION defaults to the newest version (e.g. hybrid-v3).
"""
from __future__ import annotations

import argparse
import sys

from . import pipeline, registry
from .db import connect


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="ml", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "train", "deactivate", "list"):
        sub.add_parser(name)
    for name in ("evaluate", "publish", "show"):
        sub.add_parser(name).add_argument("version", nargs="?")
    review = sub.add_parser("review")
    review.add_argument("version", nargs="?")
    mode = review.add_mutually_exclusive_group()
    mode.add_argument("--import", dest="do_import", action="store_true")
    mode.add_argument("--force", action="store_true")
    for name in ("activate", "delete"):
        sub.add_parser(name).add_argument("version")
    args = parser.parse_args(argv)

    if args.command == "run":
        pipeline.evaluate(pipeline.train())
    elif args.command == "train":
        pipeline.train()
    elif args.command == "evaluate":
        pipeline.evaluate(args.version)
    elif args.command == "review":
        if args.do_import:
            pipeline.review_import(args.version)
        else:
            pipeline.review_export(args.version, force=args.force)
    elif args.command == "publish":
        pipeline.publish(args.version)
    else:
        app = connect("APP")
        app.autocommit = True
        if args.command == "activate":
            registry.activate(app, args.version)
            print(f"{args.version} is now served by GET /api/recommendations.")
        elif args.command == "deactivate":
            registry.deactivate(app)
            print("No active version; the API serves the placeholder.")
        elif args.command == "delete":
            registry.delete(app, args.version)
            print(f"Deleted {args.version}.")
        elif args.command == "show":
            print(registry.pretty(registry.get(app, args.version)))
        else:
            rows = registry.listing(app)
            print(f"{'version':<12}{'status':<11}{'active':<8}{'batch':<7}{'created':<18}"
                  f"{'hyb R@K':>9}{'pop R@K':>9}{'rev sim':>9}{'rev cat':>9}")
            for version, status, active, batch, created, hr, pr, rs, rc in rows:
                fmt = lambda x: f"{float(x):.4f}" if x is not None else "-"  # noqa: E731
                print(f"{version:<12}{status:<11}{'yes' if active else '':<8}{batch or '-':<7}"
                      f"{created:%Y-%m-%d %H:%M}  {fmt(hr):>9}{fmt(pr):>9}{fmt(rs):>9}{fmt(rc):>9}")


if __name__ == "__main__":
    main(sys.argv[1:])
