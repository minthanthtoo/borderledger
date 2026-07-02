FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DB_FILE=/data/ledger.db \
    RATES_FILE=/data/rates.json \
    BACKUP_DIR=/data/backups \
    EXPORT_DIR=/data/exports

WORKDIR /app

RUN adduser --disabled-password --gecos "" appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY README.md .
COPY docs ./docs

RUN mkdir -p /data && chown -R appuser:appuser /data /app
USER appuser

VOLUME ["/data"]

HEALTHCHECK --interval=60s --timeout=10s --start-period=20s --retries=3 \
    CMD python -m src.healthcheck

CMD ["python", "-m", "src.bot"]
