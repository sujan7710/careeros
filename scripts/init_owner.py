"""Safe CLI script to initialize the single owner account (never hardcodes credentials)."""

import getpass
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import SessionLocal  # noqa: E402
from app.services.auth_service import AuthService  # noqa: E402


def main() -> None:
    email = os.environ.get("CAREEROS_OWNER_EMAIL") or input("Owner email: ").strip()
    username = os.environ.get("CAREEROS_OWNER_USERNAME") or (
        input("Owner username (optional, press Enter to skip): ").strip() or None
    )
    password = os.environ.get("CAREEROS_OWNER_PASSWORD") or getpass.getpass(
        "Owner password (min 12 chars, upper/lower/digit/symbol): "
    )

    with SessionLocal() as db:
        svc = AuthService(db)
        user = svc.initialize_owner(email=email, username=username, password=password)
        print(f"Owner account initialized successfully: id={user.id}, email={user.email}")


if __name__ == "__main__":
    main()

