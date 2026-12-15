"""Local (no Docker) launcher for every HCIS service. Used by the PyCharm run
configurations in .run/ and by scripts/dev/start-local.ps1.

    python scripts/dev/run.py db          # start the portable PostgreSQL (port 55432)
    python scripts/dev/run.py migrate     # alembic upgrade head
    python scripts/dev/run.py seed        # demo accounts, ICD-10 subset, terminology demo
    python scripts/dev/run.py backend     # Flask API on 5000 (with the local viewer gateway)
    python scripts/dev/run.py cdss        # CDSS service on 5001
    python scripts/dev/run.py hl7-listener  # EMR MLLP listener 2576 + outbox retry
    python scripts/dev/run.py hl7-gateway   # RIS/LIS receiving app, MLLP 2575
    python scripts/dev/run.py check       # health of every service

Settings come from, in order: the process environment, the repo's ``.env`` (yours,
for example SMTP_*), then ``.local/local.env`` (created once with random secrets).
Everything under .local/ is git-ignored.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local"
PY = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
CDSS_PY = (
    ROOT
    / "cdss-service"
    / ".venv"
    / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
)
PG_BIN = LOCAL / "pg-runtime" / "bin"
PG_PORT = 55432


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def local_env() -> dict[str, str]:
    LOCAL.mkdir(exist_ok=True)
    generated = LOCAL / "local.env"
    if not generated.exists():
        generated.write_text(
            "# Generated once for the local run. Never commit.\n"
            f"SECRET_KEY={secrets.token_hex(32)}\n"
            f"JWT_SECRET_KEY={secrets.token_hex(32)}\n"
            f"CDSS_SERVICE_KEY={secrets.token_hex(32)}\n"
            "ORTHANC_USER=orthanc\n"
            "ORTHANC_PASSWORD=orthanc\n",
            encoding="utf-8",
        )
    password = (LOCAL / "db.secret").read_text(encoding="utf-8").strip()
    defaults = {
        "APP_ENV": "development",
        "DATABASE_URL": f"postgresql+psycopg://hcis_user:{password}@127.0.0.1:{PG_PORT}/hcis_db",
        "DEMO_MODE": "1",
        "SEED_ON_START": "false",
        "LOAD_ICD10_ON_START": "false",
        "CORS_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174",
        "FRONTEND_URL": "http://localhost:5173",
        "MAIL_OUTBOX_DIR": str(LOCAL / "outbox"),
        "ORTHANC_URL": "http://127.0.0.1:8042",
        "LOCAL_VIEWER_GATEWAY": "true",
        "CDSS_URL": "http://127.0.0.1:5001",
        "CDSS_OVERLAY_DIR": str(LOCAL / "cdss-overlays"),
        "CDSS_MODEL_PATH": str(ROOT / "cdss-service" / "models" / "model.pt"),
        "CDSS_MODEL_CONFIG": str(ROOT / "cdss-service" / "models" / "config.json"),
        "CDSS_DETECTOR_BACKEND": "ultralytics",
        "CDSS_TORCH_THREADS": "2",
        "HL7_GATEWAY_HOST": "127.0.0.1",
        "HL7_GATEWAY_PORT": "2575",
        "HL7_LISTEN_PORT": "2576",
        "PG_BIN": str(PG_BIN),
    }
    env = defaults | read_env(generated) | read_env(ROOT / ".env")
    env = env | {k: v for k, v in os.environ.items() if k in env}
    env.setdefault("ORTHANC_USERNAME", env["ORTHANC_USER"])
    env.setdefault("ORTHANC_PASSWORD", "orthanc")
    (LOCAL / "cdss-overlays").mkdir(exist_ok=True)
    return dict(os.environ) | env


def run(cmd: list[str], cwd: Path, env: dict[str, str]) -> int:
    print("$", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.call([str(c) for c in cmd], cwd=cwd, env=env)


def pg_running() -> bool:
    return (
        subprocess.call(
            [str(PG_BIN / "pg_ctl"), "status", "-D", str(LOCAL / "pgdata")],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        == 0
    )


def check(env: dict[str, str]) -> int:
    targets = {
        "PostgreSQL": None,
        "Backend API": "http://127.0.0.1:5000/api/v1/health",
        "CDSS service": None,
        "Orthanc": "http://127.0.0.1:8042/system",
        "Web app": "http://localhost:5173/",
        "EMR client": "http://localhost:5174/",
    }
    failed = 0
    for name, url in targets.items():
        if name == "PostgreSQL":
            ok = pg_running()
        elif name == "CDSS service":
            req = urllib.request.Request(
                "http://127.0.0.1:5001/internal/health",
                headers={"X-Service-Key": env.get("CDSS_SERVICE_KEY", "")},
            )
            try:
                ok = urllib.request.urlopen(req, timeout=3).status == 200
            except OSError:
                ok = False
        else:
            req = urllib.request.Request(url)
            if name == "Orthanc":
                import base64

                token = base64.b64encode(
                    f"{env['ORTHANC_USER']}:{env['ORTHANC_PASSWORD']}".encode()
                ).decode()
                req.add_header("Authorization", f"Basic {token}")
            try:
                ok = urllib.request.urlopen(req, timeout=3).status == 200
            except OSError:
                ok = False
        failed += not ok
        print(f"{'OK  ' if ok else 'DOWN'} {name}")
    return 1 if failed else 0


def start_db(env: dict[str, str]) -> int:
    if pg_running():
        print(f"PostgreSQL already running on {PG_PORT}.")
        return 0
    # The server must not inherit this process's console pipes, or callers
    # (PyCharm, shells) wait for it to exit.
    print("Starting PostgreSQL ...", flush=True)
    code = subprocess.call(
        [
            str(c)
            for c in (
                PG_BIN / "pg_ctl",
                "start",
                "-D",
                LOCAL / "pgdata",
                "-l",
                LOCAL / "postgres.log",
                "-o",
                f"-p {PG_PORT} -c listen_addresses=127.0.0.1",
                "-w",
            )
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0),
    )
    print(
        "PostgreSQL is running."
        if pg_running()
        else "PostgreSQL failed: see .local/postgres.log"
    )
    return code


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    env = local_env()
    backend = ROOT / "backend"
    if command == "db":
        return start_db(env)
    if command == "migrate":
        return run([PY, "-m", "alembic", "upgrade", "head"], backend, env)
    if command == "seed":
        code = run([PY, "-m", "flask", "--app", "wsgi", "seed-demo"], backend, env)
        return code or run(
            [PY, "-m", "flask", "--app", "wsgi", "seed-terminology"], backend, env
        )
    if command == "migrate-seed":
        code = run([PY, "-m", "alembic", "upgrade", "head"], backend, env)
        code = code or run(
            [PY, "-m", "flask", "--app", "wsgi", "seed-demo"], backend, env
        )
        return code or run(
            [PY, "-m", "flask", "--app", "wsgi", "seed-terminology"], backend, env
        )
    if command == "backend":
        if not pg_running():  # the database must be up before the API
            start_db(env)
        return run(
            [
                PY,
                "-m",
                "flask",
                "--app",
                "wsgi",
                "run",
                "--port",
                "5000",
                "--host",
                "127.0.0.1",
            ],
            backend,
            env,
        )
    if command == "cdss":
        py = CDSS_PY if CDSS_PY.exists() else PY
        return run(
            [
                py,
                "-m",
                "flask",
                "--app",
                "wsgi",
                "run",
                "--port",
                "5001",
                "--host",
                "127.0.0.1",
            ],
            ROOT / "cdss-service",
            env,
        )
    if command == "hl7-listener":
        return run([PY, "-m", "scripts.hl7_listener"], backend, env)
    if command == "hl7-gateway":
        return run(
            [PY, "-m", "hl7gw", "--db", LOCAL / "hl7gw.sqlite3", "serve"],
            ROOT / "hl7-gateway",
            env,
        )
    if command == "simulate":
        return run(
            [
                PY,
                "-m",
                "flask",
                "--app",
                "wsgi",
                "simulate-hospital",
                "--patients",
                "10",
            ],
            backend,
            env,
        )
    if command == "check":
        return check(env)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
