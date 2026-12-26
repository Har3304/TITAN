# Not built in the authoring environment (no Docker there). See COMPLETION_REPORT.md.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 TITAN_DB_URL=sqlite:////data/titan.db
WORKDIR /app
COPY requirements.lock pyproject.toml alembic.ini ./
COPY backend ./backend
COPY migrations ./migrations
COPY config ./config
RUN pip install --no-cache-dir -r requirements.lock && pip install --no-cache-dir --no-deps -e .
COPY --from=web /web/dist ./frontend/dist
RUN useradd -m titan && mkdir /data && chown titan /data
USER titan
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "titan.main:app", "--host", "0.0.0.0", "--port", "8000"]
