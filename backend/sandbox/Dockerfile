FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN pip install --no-cache-dir "httpx>=0.28.0" "pytest>=8.3.0" \
    && groupadd -g 10001 sandboxuser \
    && useradd -u 10001 -g sandboxuser -m -s /usr/sbin/nologin sandboxuser \
    && mkdir -p /workspace \
    && chown sandboxuser:sandboxuser /workspace

WORKDIR /workspace
USER 10001:10001

CMD ["python", "/workspace/sandbox_harness.py"]
