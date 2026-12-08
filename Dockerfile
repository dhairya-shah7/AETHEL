FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AETHEL_DB_PATH=/app/verde_cloud/data/aethel_ledger.db

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY verde_cloud ./verde_cloud

EXPOSE 8000

CMD ["sh", "-c", "uvicorn verde_cloud.server:app --host 0.0.0.0 --port ${PORT:-8000}"]
