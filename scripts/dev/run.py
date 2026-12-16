"""Local (no Docker) launcher for every HCIS service. Used by the PyCharm run
configurations in .run/ and by scripts/dev/start-local.ps1.

    python scripts/dev/run.py db          # start the portable PostgreSQL (port 55432)
    python scripts/dev/run.py migrate     # alembic upgrade head
    python scripts/dev/run.py seed        # demo accounts, ICD-10 subset, terminology demo
    python scripts/dev/run.py backend     # Flask API on 5000 (with the local viewer gateway)
    python scripts/dev/run.py cdss        # CDSS service on 5001
    python scripts/dev/run.py hl7-listener  # EMR MLLP listener 2576 + outbox retry
    python scripts/dev/run.py hl7-gateway   # RIS/LIS receiving app, MLLP 2575
    python scripts/dev/run.py demo-data   # fill every page with linked demo data (once)
    python scripts/dev/run.py web         # web app (Vite) on 5173
    python scripts/dev/run.py emr         # EMR client (Vite) on 5174
    python scripts/dev/run.py check       # health of every service

Settings come from, in order: the process environment, the repo's ``.env`` (yours,
for example SMTP_*), then ``.local/local.env`` (created once with random secrets).
Everything under .local/ is git-ignored.

Stopping a service (PyCharm's Stop button or Ctrl+C) ends it quietly with
exit code 0: the service shuts down and the launcher waits for it.
"""

from __future__ import annotations

import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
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
        "EMAIL_VERIFICATION_REQUIRED": "false",
        "SEED_ON_START": "false",
        "LOAD_ICD10_ON_START": "false",
        "CORS_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174",
        "FRONTEND_URL": "http://localhost:5173",
        "MAIL_OUTBOX_DIR": str(LOCAL / "outbox"),
        "ORTHANC_URL": "http://127.0.0.1:8042",
        "LOCAL_VIEWER_GATEWAY": "true",
        "CDSS_URL": "http://127.0.0.1:5001",
        "CDSS_OVERLAY_DIR": str(LOCAL / "cdss-overlays"),
        "CDSS_MODEL_CONFIG": str(ROOT / "cdss-service" / "models" / "config.json"),
        "HL7_GATEWAY_HOST": "127.0.0.1",
        "HL7_GATEWAY_PORT": "2575",
        "HL7_LISTEN_PORT": "2576",
        "PG_BIN": str(PG_BIN),
        # Quiet dev console: request lines on stdout, no dev-server banner.
        "HCIS_DEV_CONSOLE": "1",
    }
    env = defaults | read_env(generated) | read_env(ROOT / ".env")
    env = env | {k: v for k, v in os.environ.items() if k in env}
    env.setdefault("ORTHANC_USERNAME", env["ORTHANC_USER"])
    env.setdefault("ORTHANC_PASSWORD", "orthanc")
    (LOCAL / "cdss-overlays").mkdir(exist_ok=True)
    return dict(os.environ) | env


def run(cmd: list[str], cwd: Path, env: dict[str, str]) -> int:
    print("$", " ".join(str(c) for c in cmd), flush=True)
    child = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=env)
    try:
        return child.wait()
    except KeyboardInterrupt:
        # Ctrl+C / Stop reaches the child too; let it shut down by itself.
        try:
            child.wait(timeout=10)
        except (KeyboardInterrupt, subprocess.TimeoutExpired):
            child.kill()
            child.wait()
        print("Stopped.", flush=True)
        return 0


SERVICE_PORTS = {
    "backend": (5000, "Backend API"),
    "cdss": (5001, "CDSS service"),
    "hl7-gateway": (2575, "HL7 RIS/LIS gateway"),
    "hl7-listener": (2576, "HL7 EMR listener"),
    "web": (5173, "Web app"),
    "emr": (5174, "EMR client"),
}


def port_in_use(port: int) -> bool:
    """Vite listens on ::1 only, Flask on 127.0.0.1: check both."""
    for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.5)
                if sock.connect_ex((host, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def already_running(command: str) -> bool:
    """True (with a short note) when the service's port is already taken,
    for example by an earlier start that is still running."""
    if command not in SERVICE_PORTS:
        return False
    port, name = SERVICE_PORTS[command]
    if not port_in_use(port):
        return False
    print(
        f"{name} is already running on port {port}; nothing to start. "
        f"Stop the other copy first to restart it.",
        flush=True,
    )
    return True


def pg_running() -> bool:
    return (
        subprocess.call(
            [str(PG_BIN / "pg_ctl"), "status", "-D", str(LOCAL / "pgdata")],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        == 0
    )


def pg_ready() -> bool:
    return (
        subprocess.call(
            [str(PG_BIN / "pg_isready"), "-h", "127.0.0.1", "-p", str(PG_PORT)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        == 0
    )


def ensure_db(env: dict[str, str], wait: float = 60.0) -> bool:
    """Start PostgreSQL if needed and wait until it accepts connections, so
    nothing connects while it is still "starting up"."""
    if pg_ready():
        return True
    if not pg_running():
        start_db(env)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if pg_ready():
            return True
        time.sleep(0.5)
    print("PostgreSQL is not accepting connections: see .local/postgres.log")
    return False


def wait_for_backend(timeout: float = 30.0) -> bool:
    """PyCharm starts Flask and Vite together. Let Flask bind before browsers reconnect."""
    deadline = time.monotonic() + timeout
    print("Waiting for Backend API (5000)...", flush=True)
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:5000/api/v1/health", timeout=1
            ) as response:
                if response.status == 200:
                    return True
        except OSError:
            pass
        time.sleep(0.25)
    print(
        "Backend API is unavailable. Check the Backend API (5000) run tab.", flush=True
    )
    return False


def vite(app_dir: Path, env: dict[str, str]) -> int:
    """Run Vite with node directly (not npm.cmd), so stopping it does not
    ask "Terminate batch job (Y/N)?" and exits cleanly."""
    node = shutil.which("node")
    script = app_dir / "node_modules" / "vite" / "bin" / "vite.js"
    if not node or not script.exists():
        print(f"Run `npm install` in {app_dir.name}/ first (and install Node.js).")
        return 1
    if app_dir.name == "frontend" and not env.get("VITE_DEV_BACKEND"):
        if not wait_for_backend():
            return 1
    return run([node, script], app_dir, env)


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
    deadline = time.monotonic() + 60
    while not pg_ready() and time.monotonic() < deadline:
        time.sleep(0.5)
    if pg_ready():
        print("PostgreSQL is running.")
        return 0
    print("PostgreSQL failed: see .local/postgres.log")
    return code or 1


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    env = local_env()
    backend = ROOT / "backend"
    if command == "db":
        return 0 if ensure_db(env) else 1
    needs_db = {"migrate", "seed", "migrate-seed", "backend", "hl7-listener"}
    needs_db |= {"simulate", "demo-data"}
    if already_running(command):
        return 0
    if command in needs_db and not ensure_db(env):
        return 1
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
    if command == "demo-data":
        return run([PY, "-m", "flask", "--app", "wsgi", "demo-data"], backend, env)
    if command == "web":
        return vite(ROOT / "frontend", env)
    if command == "emr":
        return vite(ROOT / "emr-client", env)
    if command == "check":
        return check(env)
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:  # stopped before a service started
        print("Stopped.", flush=True)
        sys.exit(0)
