# CDSS fracture detection service (F23). Internal network only, no public port.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    YOLO_CONFIG_DIR=/tmp/ultralytics \
    YOLO_OFFLINE=1 \
    YOLO_VERBOSE=False \
    OMP_NUM_THREADS=2 \
    CDSS_PORT=5001

# libGL/glib are needed by the opencv build that ultralytics pulls in.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# CPU-only torch keeps the image small (no CUDA). Pinned to the torch version
# used to train ortho-det-v1.0 (training ran the CUDA build 2.14.1+cu130; this
# is the CPU build of the same release). pip picks the matching torchvision.
ARG TORCH_SPEC="torch==2.14.1 torchvision"
RUN pip install --index-url https://download.pytorch.org/whl/cpu ${TORCH_SPEC}

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY scripts ./scripts
COPY wsgi.py .

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin cdss \
    && mkdir -p /data/cdss/overlays /app/models /tmp/ultralytics \
    && chown -R cdss:cdss /data/cdss/overlays /tmp/ultralytics
USER cdss

EXPOSE 5001
HEALTHCHECK --interval=15s --timeout=5s --start-period=90s --retries=5 \
    CMD ["python", "-m", "app.healthcheck"]

# One worker = one model in memory. Threads keep /internal/health responsive
# while an inference runs (inference itself is serialized by a lock).
CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 4 --timeout 120 --graceful-timeout 30 --bind 0.0.0.0:${CDSS_PORT} wsgi:app"]
