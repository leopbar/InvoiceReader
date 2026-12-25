"""
Creates an admin user, or resets the password of an existing one, from ADMIN_EMAIL and
ADMIN_PASSWORD (backend/.env). The first admin is created automatically when the backend
starts; use this to recover access later.

    docker compose run --rm backend python -m backend.create_admin
"""
import os
import sys

from backend.auth import set_admin
from backend.database import close_pool


def main() -> int:
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if not email or not password:
        print("Set ADMIN_EMAIL and ADMIN_PASSWORD in backend/.env first.")
        return 1
    try:
        user = set_admin(email, password)
    except ValueError as e:
        print(e)
        return 1
    finally:
        close_pool()
    print(f"{user.email} is an admin and can sign in with the password in ADMIN_PASSWORD.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
