"""Backup and restore for HCIS (B3.6): PostgreSQL dump + Orthanc study archives.

    python -m scripts.backup create  [--out backups]      # writes backups/<timestamp>/
    python -m scripts.backup verify  backups/<timestamp>  # checks the manifest hashes
    python -m scripts.backup restore backups/<timestamp> --database-url ... [--yes]

A backup folder holds:

* ``database.dump``   pg_dump custom format (restorable with pg_restore --clean)
* ``pacs/<id>.zip``   one Orthanc archive per study (GET /studies/<id>/archive)
* ``manifest.json``   sizes, SHA-256 hashes, row counts and the Alembic revision

Restore replaces the target database and re-uploads every archive to Orthanc
(which accepts ZIP files on POST /instances). It asks for confirmation unless
``--yes`` is given. Backups contain patient data: keep them encrypted and out of git.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]


def pg_tool(name: str) -> str:
    """Find pg_dump/pg_restore: PG_BIN, the portable runtime, then PATH."""
    exe = name + (".exe" if os.name == "nt" else "")
    for folder in (os.environ.get("PG_BIN"), ROOT / ".local" / "pg-runtime" / "bin"):
        if folder and (Path(folder) / exe).exists():
            return str(Path(folder) / exe)
    found = shutil.which(name)
    if not found:
        raise SystemExit(
            f"{name} not found: install PostgreSQL client tools or set PG_BIN."
        )
    return found


def libpq_env(database_url: str) -> tuple[dict[str, str], str]:
    """Split a SQLAlchemy URL into libpq environment variables and a database name."""
    parts = urlsplit(database_url.replace("postgresql+psycopg://", "postgresql://"))
    env = dict(os.environ)
    env.update(
        PGHOST=parts.hostname or "127.0.0.1",
        PGPORT=str(parts.port or 5432),
        PGUSER=parts.username or "",
        PGPASSWORD=parts.password or "",
    )
    return env, parts.path.lstrip("/")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Orthanc:
    def __init__(self, url: str, user: str, password: str) -> None:
        self.url = url.rstrip("/")
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    def call(
        self,
        method: str,
        path: str,
        data: bytes | None = None,
        ctype: str | None = None,
    ) -> bytes:
        request = urllib.request.Request(self.url + path, data=data, method=method)
        request.add_header("Authorization", self.auth)
        if ctype:
            request.add_header("Content-Type", ctype)
        with urllib.request.urlopen(
            request, timeout=300
        ) as response:  # noqa: S310 (configured URL)
            return response.read()


def orthanc_from_env() -> Orthanc | None:
    url = os.environ.get("ORTHANC_URL")
    if not url:
        return None
    return Orthanc(
        url, os.environ.get("ORTHANC_USER", ""), os.environ.get("ORTHANC_PASSWORD", "")
    )


def row_counts(database_url: str) -> dict[str, int]:
    from sqlalchemy import create_engine, inspect, text

    engine = create_engine(database_url)
    with engine.connect() as connection:
        tables = inspect(connection).get_table_names()
        counts = {
            t: int(connection.execute(text(f'SELECT count(*) FROM "{t}"')).scalar_one())
            for t in sorted(tables)
        }
        revision = (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if "alembic_version" in tables
            else None
        )
    engine.dispose()
    return {"__revision__": revision, **counts}  # type: ignore[dict-item]


def create(database_url: str, out: Path, orthanc: Orthanc | None) -> Path:
    folder = out / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (folder / "pacs").mkdir(parents=True)
    env, name = libpq_env(database_url)
    dump = folder / "database.dump"
    subprocess.run(
        [pg_tool("pg_dump"), "-Fc", "--no-owner", "-f", str(dump), name],
        env=env,
        check=True,
    )
    files: dict[str, Any] = {
        "database.dump": {"bytes": dump.stat().st_size, "sha256": sha256(dump)}
    }
    studies = []
    if orthanc is not None:
        for study_id in json.loads(orthanc.call("GET", "/studies")):
            archive = folder / "pacs" / f"{study_id}.zip"
            archive.write_bytes(orthanc.call("GET", f"/studies/{study_id}/archive"))
            files[f"pacs/{study_id}.zip"] = {
                "bytes": archive.stat().st_size,
                "sha256": sha256(archive),
            }
            studies.append(study_id)
    counts = row_counts(database_url)
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "alembic_revision": counts.pop("__revision__"),
        "row_counts": counts,
        "pacs_studies": studies,
        "pacs_included": orthanc is not None,
        "files": files,
    }
    (folder / "manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return folder


def verify(folder: Path) -> list[str]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for rel, info in manifest["files"].items():
        path = folder / rel
        if not path.exists():
            problems.append(f"missing {rel}")
        elif sha256(path) != info["sha256"]:
            problems.append(f"hash mismatch {rel}")
    return problems


def restore(folder: Path, database_url: str, orthanc: Orthanc | None) -> dict[str, Any]:
    problems = verify(folder)
    if problems:
        raise SystemExit("Refusing to restore a damaged backup: " + "; ".join(problems))
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    env, name = libpq_env(database_url)
    subprocess.run(
        [
            pg_tool("pg_restore"),
            "--clean",
            "--if-exists",
            "--no-owner",
            "-d",
            name,
            str(folder / "database.dump"),
        ],
        env=env,
        check=True,
    )
    uploaded = 0
    if orthanc is not None and manifest.get("pacs_included"):
        for archive in sorted((folder / "pacs").glob("*.zip")):
            orthanc.call("POST", "/instances", archive.read_bytes(), "application/zip")
            uploaded += 1
    counts = row_counts(database_url)
    counts.pop("__revision__")
    differences = {
        t: (n, counts.get(t))
        for t, n in manifest["row_counts"].items()
        if counts.get(t) != n
    }
    return {
        "restored_from": str(folder),
        "studies_uploaded": uploaded,
        "row_count_differences": differences,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="HCIS backup and restore (B3.6)")
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("create")
    c.add_argument("--out", type=Path, default=ROOT / "backups")
    c.add_argument("--no-pacs", action="store_true")
    v = sub.add_parser("verify")
    v.add_argument("folder", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("folder", type=Path)
    r.add_argument("--no-pacs", action="store_true")
    r.add_argument("--yes", action="store_true")
    for p in (c, r):
        p.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    args = parser.parse_args(argv)

    if args.command == "verify":
        problems = verify(args.folder)
        print("Backup OK" if not problems else "\n".join(problems))
        return 1 if problems else 0
    if not args.database_url:
        parser.error("set DATABASE_URL or pass --database-url")
    orthanc = None if args.no_pacs else orthanc_from_env()
    if args.command == "create":
        folder = create(args.database_url, args.out, orthanc)
        print(f"Backup written to {folder}")
        return 0
    if not args.yes:
        answer = input(
            (
                f"This REPLACES the data in {libpq_env(args.database_url)[1]}. "
                "Type 'restore' to continue: "
            )
        )
        if answer.strip() != "restore":
            print("Cancelled.")
            return 1
    print(json.dumps(restore(args.folder, args.database_url, orthanc), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
