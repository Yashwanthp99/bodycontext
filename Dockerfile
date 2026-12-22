FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt
COPY bodycontext ./bodycontext
# Config, OAuth client and secrets are mounted by Cloud Run from Secret Manager; nothing private is baked in.
CMD exec uvicorn bodycontext.web:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'
