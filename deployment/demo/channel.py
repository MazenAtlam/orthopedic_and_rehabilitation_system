"""Pull only authenticated clinical operations. No inbound public socket."""

from concurrent.futures import ThreadPoolExecutor
import threading
import time
from pathlib import Path
import requests
from jobs import shared
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from envelope import seal, unpack


class Channel:
    def __init__(self, home, url):
        self.home = home
        self.url = url
        self.expiry = int((home / "expires").read_text())
        self.local_key = (home / "demo.key").read_bytes()
        self.sessions = threading.local()
        if not url.startswith(
            ("https://hcis-orthorehab.vercel.app/", "http://127.0.0.1:")
        ):
            raise ValueError("Unexpected application address")
        identity = self.session().get(url, timeout=25, allow_redirects=False).json()
        if identity["expires"] != self.expiry:
            raise ValueError("Unexpected deployment")
        private = X25519PrivateKey.from_private_bytes(
            (home / "channel.key").read_bytes()
        )
        self.key = shared(private, identity["public"])
        self.call("hello")

    def session(self):
        if not hasattr(self.sessions, "http"):
            self.sessions.http = requests.Session()
            self.sessions.http.trust_env = False
            trust = self.home / "windows-trust.pem"
            if trust.is_file():
                self.sessions.http.verify = str(trust)
        return self.sessions.http

    def call(self, op, body=b"", **fields):
        msg = seal(
            self.key, b"worker", dict(op=op, ts=int(time.time()), **fields), body
        )
        response = self.session().post(
            self.url,
            data=msg,
            timeout=105,
            allow_redirects=False,
            headers={"Content-Type": "application/octet-stream"},
        )
        response.raise_for_status()
        return unpack(self.key, b"worker" + msg[:12], response.content)[1]

    def process(self, msg):
        try:
            meta, data = unpack(self.key, b"clinic", msg)
            if abs(time.time() - meta["ts"]) > 60:
                return
            inner = seal(self.local_key, b"clinic", meta, data)
            r = self.session().post(
                "http://127.0.0.1:19197/relay",
                data=inner,
                timeout=95,
                allow_redirects=False,
            )
            status, body = unpack(self.local_key, b"clinic" + inner[:12], r.content)
            if meta.get("op") == "viewer" and len(body) > 50000:
                import gzip

                body = gzip.compress(body, compresslevel=5)
                status["gzip"] = True
            if len(body) > 4300000:
                status, body = {"status": 413, "mime": "text/plain"}, b""
            reply = seal(self.key, b"clinic" + msg[:12], status, body)
            self.call("return", reply, ticket=msg[:12].hex())
            print(meta["op"], status["status"], flush=True)
        except Exception as e:
            print("task error", type(e).__name__, flush=True)

    def run(self):
        active = time.time() + 90
        retry = time.time() + 120
        with ThreadPoolExecutor(max_workers=10) as pool:
            while time.time() < self.expiry and not (self.home / "stop").exists():
                try:
                    if time.time() > retry:
                        pool.submit(self.call, "retry")
                        retry = time.time() + 120
                    data = self.call("fetch")
                    if data:
                        active = time.time() + 30
                    while data:
                        n = int.from_bytes(data[:4], "big")
                        if n <= 0 or len(data) < n + 4:
                            raise ValueError()
                        pool.submit(self.process, data[4 : 4 + n])
                        data = data[4 + n :]
                    time.sleep(0.6 if time.time() < active else 9)
                except Exception as e:
                    print("fetch error", type(e).__name__, flush=True)
                    time.sleep(15)


if __name__ == "__main__":
    import os, sys

    home = Path(os.environ["HCIS_ISOLATED_HOME"])
    channel = Channel(home, sys.argv[1])
    if len(sys.argv) > 2:
        print(channel.call("probe"))
    else:
        channel.run()

