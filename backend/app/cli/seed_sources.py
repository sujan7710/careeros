"""Idempotent production-safe CLI to seed the curated CAREEROS source registry.

Usage (inside backend Docker container):
    python -m app.cli.seed_sources
    python -m app.cli.seed_sources --dry-run
"""

import argparse
import json

from app.database.session import SessionLocal
from app.services.source_seed import preview_source_seed, seed_sources


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Idempotently initialize curated CAREEROS sources without overwriting existing rows."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect which sources would be created vs kept without writing to the database.",
    )
    parser.add_argument(
        "--include-verified-private",
        action="store_true",
        help="Also seed the curated live-verified public Greenhouse/Lever/Ashby boards (opt-in).",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        result = (
            preview_source_seed(db, include_verified_private=args.include_verified_private)
            if args.dry_run
            else seed_sources(db, include_verified_private=args.include_verified_private)
        )

    mode = "DRY_RUN" if args.dry_run else "APPLIED"
    print(f"Source seed ({mode}): {json.dumps(result, sort_keys=True)}")


if __name__ == "__main__":
    main()

