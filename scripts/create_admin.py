"""Create an organization and its first administrator.

  python scripts/create_admin.py --org "Acme Ltd" --email admin@acme.example
  printf '%s\n' "$PASSWORD" | python scripts/create_admin.py --org "Acme Ltd" --email admin@acme.example --password-stdin
"""
import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.models import SessionLocal, User  # noqa: E402
from app.services import create_organization  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--org", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    args = parser.parse_args()
    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("Password (at least 10 characters): ")
        if getpass.getpass("Repeat the password: ") != password:
            sys.exit("The passwords do not match.")
    if len(password) < 10:
        sys.exit("The password must be at least 10 characters.")
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == args.email)) is not None:
            sys.exit("That email address already has an account.")
        create_organization(db, args.org, args.email, password)
        db.commit()
    print(f"Created organization '{args.org}' with administrator {args.email}.")


if __name__ == "__main__":
    main()
