"""Vercel entry point for the clinic, standalone EMR and Flask API."""
import os
from pathlib import Path

from flask import Flask, jsonify, send_from_directory
from sqlalchemy.pool import NullPool

from cloud_database import database_url

ROOT = Path(__file__).resolve().parent
database = database_url()

if database:
    from app import create_app

    origins = [
        f"https://{os.environ[key]}"
        for key in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL")
        if os.environ.get(key)
    ]
    app = create_app(
        "production",
        database_url=database,
        SECRET_KEY=os.environ["SECRET_KEY"],
        JWT_SECRET_KEY=os.environ["JWT_SECRET_KEY"],
        FRONTEND_URL=os.environ.get("FRONTEND_URL") or "https://" + os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "hcis-orthorehab.vercel.app"),
        MAIL_OUTBOX_DIR="",
        CORS_ORIGINS=origins or ["https://hcis-orthorehab.vercel.app"],
        SQLALCHEMY_ENGINE_OPTIONS={"poolclass": NullPool},
    )
    if (ROOT / "bridge.py").is_file() and (ROOT / "demo_public.json").is_file():
        from bridge import install

        # The educational demo uses password-only access. Keep the explicit
        # environment setting authoritative for deployments with live mail.
        if "EMAIL_VERIFICATION_REQUIRED" not in os.environ:
            app.config["EMAIL_VERIFICATION_REQUIRED"] = False
        install(app)
else:
    app = Flask(__name__, static_folder=None)

    @app.route("/api/<path:route>", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    @app.get("/healthz")
    def database_setup_required(route=None):
        return jsonify({
            "error": {
                "code": "database_setup_required",
                "message": "The hosted PostgreSQL database has not been connected.",
            },
        }), 503


def clinic(patient_id=None):
    return send_from_directory(ROOT / "pages", "clinic.html")


for path in ("/", "/login", "/register", "/dashboard", "/users", "/appointments",
             "/clinical-emr", "/rehab-plans", "/dicom-viewer", "/billing",
             "/forgot-password", "/reset-password", "/verify-email", "/profile",
             "/access-log", "/patients", "/patients/<patient_id>", "/hl7", "/coding",
             "/operations", "/ris", "/my-record"):
    app.add_url_rule(path, view_func=clinic)


@app.get("/emr")
@app.get("/emr/")
def emr():
    return send_from_directory(ROOT / "pages", "emr.html")

