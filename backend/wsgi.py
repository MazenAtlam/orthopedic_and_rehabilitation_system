"""Entry point used by Flask CLI and gunicorn: ``wsgi:app``."""

import logging
import os
import sys

from app import create_app

app = create_app()

if os.environ.get("HCIS_DEV_CONSOLE") == "1":
    # Local run (scripts/dev/run.py): request lines go to stdout, so IDE
    # consoles do not colour every request as an error, and the "development
    # server" banner (expected here) is left out. Real errors still show.
    _handler = logging.StreamHandler(sys.stdout)
    _handler.addFilter(lambda record: "development server" not in record.getMessage())
    _werkzeug = logging.getLogger("werkzeug")
    _werkzeug.addHandler(_handler)
    _werkzeug.setLevel(logging.INFO)
    _werkzeug.propagate = False
