"""Idempotent CLI script to seed curated sources into the CAREEROS database."""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.services.source_seed import seed_sources  # noqa: E402


def main() -> None:
    with SessionLocal() as db:
        result = seed_sources(db)
    print(
        f"Source seeding complete: created={result['created']}, "
        f"existing={result['existing']}, total_specs={result['total_specs']}"
    )


if __name__ == "__main__":
    main()

