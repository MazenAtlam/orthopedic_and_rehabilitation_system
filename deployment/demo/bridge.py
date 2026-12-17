"""Vercel adapters. No direct routes to PACS, CDSS or raw TCP ports."""

from datetime import datetime, timezone
import json
from jobs import setup
import time
from flask import Response, request
from app.auth.viewer import is_request_allowed
from app.errors import ApiError
from app.extensions import db, limiter
from app.hl7 import outbox
from app.services.pacs import OrthancClient
from envelope import seal, unpack


def install(app):
    key, public, expiry, jobs, handle = setup(app)

    def remote(operation, payload=b"", **options):
        if len(payload) > 4250000:
            raise ApiError(
                413, "file_size", "Use a smaller DICOM instance on the demo."
            )
        if time.time() >= expiry:
            raise ApiError(503, "offline", "Demo gateway expired.")
        try:
            meta, result = jobs(operation, payload, **options)
        except Exception:
            raise ApiError(503, "offline", "Demo gateway is offline.") from None
        status = meta["status"]
        if status >= 400:
            raise ApiError(
                status,
                "service_error",
                "The demo service could not process the request.",
            )
        return meta, result

    class PACS(OrthancClient):
        def request(
            self,
            method,
            path,
            *,
            data=None,
            content_type=None,
            accept="application/json"
        ):
            return remote("pacs", data or b"", path=path, method=method, accept=accept)[
                1
            ]

    def predict(scan_id, orthanc_id, path):
        result = json.loads(
            remote(
                "cdss",
                json.dumps(dict(scan_id=scan_id, orthanc_id=orthanc_id)).encode(),
                path=path,
            )[1]
        )
        if result.get("scan_id") != scan_id:
            raise ApiError(502, "bad_result", "Unexpected scan identifier.")
        result.pop("overlay_path", None)
        return result

    def deliver(raw):
        try:
            return remote("message", raw.encode())[1].decode()
        except ApiError:
            raise ConnectionError("MLLP gateway offline") from None

    app.extensions["pacs_client"] = PACS("http://unused.invalid", "", "", 60)
    app.extensions["demo_predict"] = predict
    app.extensions["demo_preview"] = lambda study: remote("preview", study=study)[1]
    app.extensions["demo_png"] = lambda name: remote("overlay", name=name)[1]
    app.extensions["demo_mllp"] = deliver
    app.config["DEMO_INTERFACE_START"] = datetime.fromtimestamp(
        expiry - 86400, timezone.utc
    )
    app.config.update(HL7_GATEWAY_HOST="demo-bridge", HL7_GATEWAY_PORT=2575)

    @app.get("/ohif/<path:rest>")
    @app.get("/ohif/", defaults={"rest": ""})
    @app.get("/dicom-web/<path:rest>")
    @limiter.exempt
    def demo_view(rest):
        path = request.full_path if request.query_string else request.path
        if not is_request_allowed(path, dict(request.cookies)):
            return Response(status=403)
        meta, body = remote(
            "viewer", path=path, accept=request.headers.get("Accept", "*/*")
        )
        if meta.get("gzip"):
            import gzip

            if "gzip" not in request.headers.get("Accept-Encoding", ""):
                body = gzip.decompress(body)
                meta["gzip"] = False
        return Response(
            body,
            status=meta["status"],
            content_type=meta["mime"],
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                **({"Content-Encoding": "gzip"} if meta.get("gzip") else {}),
            },
        )

    @app.get("/api/demo-interface")
    def demo_identity():
        return {"public": public, "expires": expiry}, 200, {"Cache-Control": "no-store"}

    @app.post("/api/demo-interface")
    @limiter.exempt
    def demo_interface():
        if (
            time.time() >= expiry
            or not request.content_length
            or request.content_length > 4400000
        ):
            return Response(status=403)
        data = request.get_data()
        try:
            meta, raw = unpack(key, b"worker", data)
            if abs(time.time() - meta["ts"]) > 60:
                raise ValueError()
        except Exception:
            return Response(status=403)
        if meta["op"] in ("hello", "fetch", "return"):
            _, result = handle(meta, raw)
        elif meta["op"] == "inbound":
            result = outbox.handle_inbound(db.session(), raw.decode()).encode()
        elif meta["op"] == "retry":
            result = str(outbox.dispatch_pending(db.session(), limit=5)).encode()
        elif meta["op"] == "diagnose":
            # Signed test operations only. No patient or clinical database access.
            from app.services.pacs import inspect_dicom
            from app.services.cdss_client import analyze_study

            summary = inspect_dicom(raw)
            if summary.modality != "DX":
                return Response(status=422)
            pacs = app.extensions["pacs_client"]
            study = pacs.store_instance(raw)
            analysis = analyze_study(99000001, study)
            png = app.extensions["demo_png"](
                "99000001_" + analysis["model_version"] + ".png"
            )
            result = json.dumps(
                dict(
                    preview=app.extensions["demo_preview"](study).startswith(
                        b"\x89PNG"
                    ),
                    model=analysis["model_version"],
                    overlay=png.startswith(b"\x89PNG"),
                    ohif=b"html"
                    in remote("viewer", path="/ohif/", accept="text/html")[1].lower(),
                    dicom=bool(pacs.study_instance_ids(study)),
                    mllp="MSA|AR" in deliver("probe"),
                )
            ).encode()
        elif meta["op"] == "probe":
            result = remote("probe")[1]
        else:
            return Response(status=403)
        return Response(
            seal(key, b"worker" + data[:12], {"status": 200}, result),
            content_type="application/octet-stream",
        )
