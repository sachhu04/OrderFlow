FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m app && mkdir /logs && chown app /logs
COPY services services
COPY shared shared
COPY scripts scripts
COPY migrations migrations
COPY alembic.ini .
USER app
