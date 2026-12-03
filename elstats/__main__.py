"""Command line entry point.

    python -m elstats refresh                   # after a gameday: fetch new games, rebuild, summarise
    python -m elstats sync                      # current season + 3 past ones
    python -m elstats sync --seasons current    # just this season (gameday refresh)
    python -m elstats sync --seasons 2025 --rounds 10 11
    python -m elstats build --seasons E2024     # rebuild tables from cached raw JSON
    python -m elstats report --round 14         # round report from the local tables (no network)
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

from . import pipeline as P
from . import report as R
from .client import Client


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="elstats", description="EuroLeague data pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, help_ in (("sync", "fetch missing data, then build tables"),
                        ("fetch", "fetch missing raw data only"),
                        ("build", "build tables from the raw cache only")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("--seasons", nargs="*",
                       help="season codes (E2025), years (2025) or 'current'; "
                            "default: current season plus --history past seasons")
        p.add_argument("--history", type=int, default=3, help="past seasons in the default set")
        if name != "build":
            p.add_argument("--rounds", nargs="*", type=int, help="only these rounds")
            p.add_argument("--force", action="store_true", help="re-download even if cached")
            p.add_argument("--workers", type=int, default=3)
    p = sub.add_parser("refresh", help="gameday refresh of one season (default: current) with a summary")
    p.add_argument("--season", help="season code or year; default: current season")
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--no-report", action="store_true", help="skip writing the round report")
    p = sub.add_parser("report", help="write the round report (default: latest complete round)")
    p.add_argument("--season", help="season code or year; default: newest season on disk")
    p.add_argument("--round", type=int, help="regular-season round; default: latest complete one")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(message)s")
    if args.cmd == "report":
        season = _season_code(args.season) if args.season else None
        print(f"Report: {R.build_report(season, args.round)}")
        return 0
    client = Client()
    if args.cmd == "refresh":
        season = P.resolve_seasons(client, [args.season], 0)[0] if args.season else None
        text, failed = P.refresh(client, season, args.workers)
        print(text)
        if not args.no_report:
            season = season or R.available_seasons()[-1]  # refresh just built the current season
            if R.latest_complete_round(season) is None:
                print("\nNo complete round yet, so no report.")
            else:
                print(f"\nRound report: {R.build_report(season)}")
        return 1 if failed else 0
    seasons = P.resolve_seasons(client, args.seasons, args.history)
    report = []
    for s in seasons:
        row = {"season": s}
        if args.cmd in ("sync", "fetch"):
            row.update(P.fetch_season(client, s, set(args.rounds or []) or None,
                                      args.force, args.workers))
        if args.cmd in ("sync", "build"):
            row["rows"] = P.build_season(s)
        report.append(row)
    json.dump(report, sys.stdout, indent=2)
    print()
    return 1 if any(r.get("feeds_failed") for r in report) else 0


def _season_code(spec: str) -> str:
    return spec if spec.upper().startswith("E") else f"E{spec}"


if __name__ == "__main__":
    raise SystemExit(main())
