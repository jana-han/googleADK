FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY cafe_agent ./cafe_agent
COPY web ./web

# Cloud Run sets $PORT. The API key comes from the environment (use Secret Manager).
CMD exec uvicorn web.app:app --host 0.0.0.0 --port ${PORT}
