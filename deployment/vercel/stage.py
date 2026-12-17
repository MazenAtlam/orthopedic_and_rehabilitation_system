"""Build a clean Vercel source bundle from the canonical HCIS checkout.

Run from any working directory with Python 3.12 and Node.js available.
Install the existing frontend dependencies in each client folder first.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def build_client(root, name, out, base):
    client = root / name
    vite = client / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.is_file():
        raise SystemExit(f"Install the dependencies in {client} before staging.")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Install npm before staging.")
    env = dict(os.environ, VITE_API_BASE_URL="/api/v1", VITE_EMR_API_BASE_URL="/api/v1")
    subprocess.run(
        [npm, "run", "build", "--", "--base", base, "--outDir", str(out)],
        cwd=client,
        env=env,
        check=True,
    )


def copy_backend(root, stage):
    backend = root / "backend"
    sources = ((backend, "app"), (backend, "scripts"), (backend, "migrations"))
    for base, directory in sources:
        for item in (base / directory).rglob("*.py"):
            if "__pycache__" in item.parts:
                continue
            target = stage / item.relative_to(base)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, target)
    shutil.copytree(backend / "app/data", stage / "app/data")
    for name in ("requirements.txt", "alembic.ini"):
        shutil.copyfile(backend / name, stage / name)


def write_build_manifest(template, stage):
    requirements = (stage / "requirements.txt").read_text(encoding="utf8").splitlines()
    dependencies = [line.strip() for line in requirements if line.strip() and not line.lstrip().startswith("#")]
    project = '[project]\nname = "hcis-orthorehab"\nversion = "0.1.0"\nrequires-python = ">=3.12,<3.13"\n'
    project += "dependencies = " + json.dumps(dependencies, indent=2) + "\n\n"
    config = (template / "pyproject.toml").read_text(encoding="utf8")
    (stage / "pyproject.toml").write_text(project + config, encoding="utf8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo-interface", type=Path, help="Public identity file, never the private key")
    parser.add_argument("--stage-parent", type=Path, required=True)
    args = parser.parse_args()
    template = Path(__file__).resolve().parent
    root = template.parent.parent
    args.stage_parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="hcis-", dir=args.stage_parent.resolve()))
    stage = work / "source"
    stage.mkdir()
    copy_backend(root, stage)
    for name in ("server.py", "cloud_database.py", "build.py", "vercel.json"):
        shutil.copyfile(template / name, stage / name)
    if args.demo_interface:
        config_path = stage / "vercel.json"
        config_path.write_text(config_path.read_text().replace("app/data/*.json}", "app/data/*.json,demo_public.json}"))
        identity = json.loads(args.demo_interface.read_text())
        public = bytes.fromhex(identity["public"])
        if len(public) != 32:
            raise ValueError("Invalid public key")
        (stage / "demo_public.json").write_text(json.dumps({"public": public.hex(), "expires": int(identity["expires"])}))
        for name in ("bridge.py", "envelope.py", "jobs.py"):
            shutil.copyfile(root / "deployment/demo" / name, stage / name)
        with (stage / "requirements.txt").open("a", encoding="utf8") as deps:
            deps.write("\ncryptography>=44,<52\n")
    write_build_manifest(template, stage)
    (stage / ".python-version").write_text("3.12\n", encoding="utf8")
    (stage / "pages").mkdir()
    for name, base, page in (("frontend", "/", "clinic"), ("emr-client", "/emr/", "emr")):
        dist = work / page
        build_client(root, name, dist, base)
        shutil.copyfile(dist / "index.html", stage / "pages" / f"{page}.html")
        public = stage / "public"
        if page == "emr":
            public /= "emr"
        for item in dist.rglob("*"):
            if not item.is_file() or item.name in {"index.html", ".gitkeep"}:
                continue
            if item.suffix.lower() not in {".js", ".css", ".svg", ".png", ".jpg", ".jpeg", ".ico", ".webp", ".woff", ".woff2"}:
                raise SystemExit(f"Unexpected client artifact: {item.relative_to(dist)}")
            target = public / item.relative_to(dist)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, target)
    files = {}
    for item in sorted(stage.rglob("*")):
        if item.is_file():
            files[item.relative_to(stage).as_posix()] = hashlib.sha1(item.read_bytes()).hexdigest()
    (work / "manifest.json").write_text(json.dumps(files, indent=2) + "\n", encoding="utf8")
    print(f"HCIS_STAGE={stage}")
    print(f"HCIS_STAGE_FILES={len(files)}")


if __name__ == "__main__":
    main()

