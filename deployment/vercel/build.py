"""Apply the checked-in migrations to the connected HCIS cloud database."""
import os
from pathlib import Path

from cloud_database import database_url


def main():
    if os.environ.get("HCIS_MIGRATE_ON_BUILD") != "1":
        print("Hosted database migrations are disabled for this build.")
        return
    connection = database_url(direct=True)
    if not connection:
        raise SystemExit("Connect PostgreSQL before enabling hosted migrations.")
    from alembic import command
    from alembic.config import Config

    os.environ["DATABASE_URL"] = connection
    config = Config(str(Path(__file__).with_name("alembic.ini")))
    try:
        command.upgrade(config, "head")
    except Exception:
        raise SystemExit("HCIS PostgreSQL migration failed. Check the connection and privileges.") from None
    print("HCIS migrations applied.")


if __name__ == "__main__":
    main()

