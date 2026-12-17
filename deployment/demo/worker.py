import base64, json, os, re, secrets, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import unquote, urlsplit
from flask import Flask, request, Response
import requests
from waitress import serve
from envelope import seal, unpack

root = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(root / "backend"), str(root / "hl7-gateway")]
from hl7gw.app import Gateway, Listener
from hl7gw.store import Store
from app.hl7.mllp import MllpServer, send
from app.services.cdss_client import fetch_orthanc_preview

home = Path(os.environ["HCIS_ISOLATED_HOME"]).resolve()
key = (home / "demo.key").read_bytes()
expiry = int((home / "expires").read_text())
pacs_pw = secrets.token_hex(32)
cdss_key = secrets.token_hex(32)
app = Flask(__name__, static_folder=None)
app.config.update(
    MAX_CONTENT_LENGTH=6 * 1024 * 1024,
    ORTHANC_USER="bridge",
    ORTHANC_PASSWORD=pacs_pw,
    ORTHANC_URL="http://127.0.0.1:18442",
)
seen = {}
lock = threading.Lock()
http = requests.Session()
http.trust_env = False
clinic = "https://hcis-orthorehab.vercel.app/api/demo-interface"


def local(host, path, method="GET", payload=None, accept="*/*"):
    pacs = host == "pacs"
    base = app.config["ORTHANC_URL"] if pacs else "http://127.0.0.1:15091"
    headers = {
        "Accept": accept,
        "Content-Type": "application/dicom" if pacs else "application/json",
    }
    if not pacs:
        headers["X-Service-Key"] = cdss_key
    response = http.request(
        method,
        base + path,
        data=payload,
        headers=headers,
        auth=("bridge", pacs_pw) if pacs else None,
        allow_redirects=False,
        timeout=85,
    )
    return (
        response.status_code,
        response.headers.get("Content-Type", "application/octet-stream"),
        response.content,
    )


def execute(meta, data):
    op = meta["op"]
    path = meta.get("path", "")
    if op == "probe":
        assert (
            local("pacs", "/system")[0] == 200
            and local("cdss", "/internal/health")[0] == 200
        )
        reply = send("127.0.0.1", 12575, "probe", timeout=3)
        assert "MSA|AR" in reply
        return 200, "application/json", b'{"pacs":true,"cdss":true,"mllp":true}'
    if op == "pacs":
        if meta["method"] == "POST" and path == "/instances":
            return local("pacs", path, "POST", data, "application/json")
        if meta["method"] == "GET" and re.fullmatch(
            r"/(studies\?expand|studies/[a-f0-9-]+/instances|instances/[a-f0-9-]+/file)",
            path,
        ):
            return local("pacs", path, accept=meta["accept"])
    if op == "viewer" and path.startswith(("/ohif/", "/dicom-web/")):
        clean = unquote(urlsplit(path).path)
        if ".." not in clean and "\\" not in clean and "%" not in clean:
            return local("pacs", path, accept=meta["accept"])
    if op == "preview" and re.fullmatch("[a-f0-9-]+", meta["study"]):
        return 200, "image/png", fetch_orthanc_preview(meta["study"])
    if op == "cdss" and path in ("/internal/analyze", "/internal/explain"):
        return local("cdss", path, "POST", data, "application/json")
    if op == "overlay" and re.fullmatch(r"[0-9]+_[A-Za-z0-9._-]+\.png", meta["name"]):
        target = home / "overlays" / meta["name"]
        if target.is_file():
            return 200, "image/png", target.read_bytes()
        return 404, "text/plain", b""
    if op == "message" and len(data) < 200000:
        return (
            200,
            "text/plain",
            send("127.0.0.1", 12575, data.decode(), timeout=5).encode(),
        )
    return 403, "text/plain", b""


@app.post("/relay")
def relay():
    packet = request.get_data()
    try:
        meta, payload = unpack(key, b"clinic", packet)
        now = time.time()
        if now > expiry or abs(now - meta["ts"]) > 60:
            raise ValueError()
        with lock:
            for n in [k for k, v in seen.items() if v < now]:
                del seen[n]
            if packet[:12] in seen:
                raise ValueError()
            seen[packet[:12]] = now + 130
    except Exception:
        return Response(status=403)
    try:
        code, mime, body = execute(meta, payload)
    except Exception as exc:
        print("service error", meta["op"], type(exc).__name__, flush=True)
        code, mime, body = 503, "text/plain", b""
    return Response(
        seal(key, b"clinic" + packet[:12], dict(status=code, mime=mime), body),
        content_type="application/octet-stream",
    )


def inbound(raw):
    if time.time() >= expiry or not (home / "online").exists():
        raise ConnectionError("Not active")
    from channel import Channel

    return Channel(home, clinic).call("inbound", raw.encode()).decode()


def main():
    install = Path(os.environ["ProgramFiles"]) / "Orthanc Server"
    conf = dict(
        Name="Isolated HCIS demo",
        StorageDirectory=str(home / "pacs"),
        HttpPort=18442,
        RemoteAccessAllowed=False,
        AuthenticationEnabled=True,
        RegisteredUsers={"bridge": pacs_pw},
        DicomServerEnabled=False,
        Plugins=[
            str(install / "Plugins" / lib)
            for lib in ["libOrthancOHIF-Windows64.dll", "OrthancDicomWeb.dll"]
        ],
        OHIF={"DataSource": "dicom-web"},
        DicomWeb={"Enable": True, "Root": "/dicom-web/"},
    )
    config = home / "orthanc.json"
    config.write_text(json.dumps(conf))
    folder = root / "cdss-service"
    env = dict(
        os.environ,
        ORTHANC_URL=app.config["ORTHANC_URL"],
        ORTHANC_USERNAME="bridge",
        ORTHANC_PASSWORD=pacs_pw,
        CDSS_SERVICE_KEY=cdss_key,
        CDSS_MODEL_CONFIG=str(folder / "models/config.json"),
        CDSS_OVERLAY_DIR=str(home / "overlays"),
    )
    env.pop("PYTHONPATH", None)
    workers = []
    try:
        for cmd, cwd, e in [
            ([install / "Orthanc.exe", config], home, os.environ),
            (
                [
                    Path(os.environ["CDSS_PY"]),
                    "-m",
                    "flask",
                    "--app",
                    "wsgi",
                    "run",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "15091",
                ],
                folder,
                env,
            ),
        ]:
            workers.append(
                subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=e,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    stdout=subprocess.DEVNULL,
                    stderr=open(home / (cwd.name + ".log"), "ab"),
                )
            )
        Listener(Gateway(Store(home / "gw.sqlite3")), "127.0.0.1", 12575).start()
        MllpServer("127.0.0.1", 12576, inbound).start()
        threading.Thread(
            target=lambda: serve(
                app,
                host="127.0.0.1",
                port=19197,
                threads=8,
                channel_timeout=120,
                max_request_body_size=6500000,
            ),
            daemon=True,
        ).start()
        while time.time() < expiry and not (home / "stop").exists():
            if any(p.poll() is not None for p in workers):
                raise RuntimeError("Service exited")
            time.sleep(30)
    finally:
        for p in workers:
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
