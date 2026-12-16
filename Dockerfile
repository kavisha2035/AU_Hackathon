# Stage 1: build the UI
FROM node:20-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: API + UI in one image
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY app ./app
COPY config ./config
RUN pip install ".[ocr]"
COPY --from=ui /ui/dist ./frontend/dist
# case data, OCR cache and the users file live on a mounted volume
VOLUME /app/data
ENV IPO_USERS_FILE=/app/data/users.yaml
EXPOSE 8000
# one worker: login sessions are held in memory
CMD ["uvicorn", "app.api.web:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
