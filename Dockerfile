FROM node:24-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY alembic.ini ./
COPY database/ database/
COPY backend/ backend/
COPY scripts/migrate.py scripts/migrate.py
COPY --from=frontend-build /app/frontend/dist frontend/dist
ENV RUN_MIGRATIONS_ON_STARTUP=true
EXPOSE 8080
CMD ["sh", "-c", "if [ \"$RUN_MIGRATIONS_ON_STARTUP\" = \"true\" ]; then python scripts/migrate.py; fi && uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
