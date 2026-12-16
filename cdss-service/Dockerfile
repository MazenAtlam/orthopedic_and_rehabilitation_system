# CDSS fracture screening service (F23): OrthoFuzzyNet on PyTorch (CPU). Internal network only, no public port.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=2 \
    CDSS_PORT=5001

WORKDIR /app

COPY requirements.txt .
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch \
    && pip install -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY models/config.json ./models/config.json
COPY wsgi.py .

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin cdss \
    && mkdir -p /data/cdss/overlays \
    && chown -R cdss:cdss /data/cdss/overlays
USER cdss

EXPOSE 5001
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --retries=5 \
    CMD ["python", "-m", "app.healthcheck"]

# One worker = one model in memory. Threads keep /internal/health responsive
# while an inference runs (inference itself is serialized by a lock).
CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 4 --timeout 120 --graceful-timeout 30 --bind 0.0.0.0:${CDSS_PORT} wsgi:app"]
